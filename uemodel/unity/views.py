import base64
import json
import math

from ..ue import formats
from ..ue.assets import encode
from ..ue import fbx
from .loader import LoadedCache, is_asset_file
from .scene import build_model, component_of, transform_of
from .textures import TEXTURE_CLASSES, TextureBank, pick_texture, texture_payload, texture_png

MODEL_CLASSES = {"Mesh", "GameObject"}
VIEWABLE = ["Mesh", "GameObject", "Texture2D", "Sprite", "Material", "TextAsset", "AudioClip"]
PRIMARY_SCAN_LIMIT = 3000
LIST_LIMIT = 400
EXPORT_LIST_LIMIT = 100000
STRING_LIMIT = 20000
BYTES_PREVIEW = 64
MAX_DEPTH = 24
TEXT_PREVIEW_LIMIT = 200000
AUDIO_LIMIT = 32 * 1024 * 1024


def trim(value, limit, depth=0):
    if depth > MAX_DEPTH:
        return "..."
    if isinstance(value, dict):
        return {str(key): trim(item, limit, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        items = [trim(item, limit, depth + 1) for item in value[:limit]]
        if len(value) > limit:
            items.append(f"... mais {len(value) - limit} itens")
        return items
    if isinstance(value, (bytes, bytearray)):
        head = bytes(value[:BYTES_PREVIEW]).hex()
        return head + (f"... ({len(value)} bytes)" if len(value) > BYTES_PREVIEW else "")
    if isinstance(value, str):
        return value[:STRING_LIMIT]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def model_payload(model, bank):
    positions = model["positions"]
    indices = model["indices"]
    low = positions.min(axis=0)
    high = positions.max(axis=0)
    return {
        "kind": "static",
        "images": bank.images,
        "vertices": int(len(positions)),
        "triangles": int(len(indices) // 3),
        "lods": 1,
        "uv_sets": 1,
        "min": [float(v) for v in low],
        "max": [float(v) for v in high],
        "positions": encode(positions, "<f4"),
        "normals": encode(model["normals"], "<f4"),
        "uvs": encode(model["uv"], "<f4"),
        "indices": encode(indices, "<u4"),
        "sections": model["sections"],
        "bones": [],
    }


def root_of(loaded, go_reader):
    current = go_reader
    for _ in range(64):
        transform = transform_of(loaded, current.read())
        father = loaded.resolve(transform.read().m_Father) if transform is not None else None
        owner = loaded.resolve(father.read().m_GameObject) if father is not None else None
        if owner is None:
            break
        current = owner
    return current


def has_renderer(loaded, go):
    return component_of(loaded, go, {"MeshFilter", "SkinnedMeshRenderer"}) is not None


def primary_candidates(loaded):
    found = []
    for reader in loaded.objects[:PRIMARY_SCAN_LIMIT]:
        if reader.type.name != "GameObject":
            continue
        try:
            if has_renderer(loaded, reader.read()):
                found.append(loaded.objects.index(root_of(loaded, reader)))
                break
        except Exception:
            continue
    for wanted in ("Mesh", "Texture2D", "Sprite", "TextAsset", "AudioClip"):
        found.extend(position for position, reader in enumerate(loaded.objects) if reader.type.name == wanted)
        if len(found) > 8:
            break
    return found[:8]


def text_payload(reader):
    asset = reader.read()
    script = asset.m_Script
    raw = script.encode("utf-8", "surrogateescape") if isinstance(script, str) else bytes(script)
    return {"text": raw[:TEXT_PREVIEW_LIMIT].decode("utf-8", errors="replace"), "clipped": len(raw) > TEXT_PREVIEW_LIMIT}


def audio_payload(reader):
    clip = reader.read()
    samples = clip.samples
    if not samples:
        raise ValueError("audio sem amostras decodificaveis")
    name, raw = next(iter(samples.items()))
    if len(raw) > AUDIO_LIMIT:
        raise ValueError("audio grande demais para visualizar")
    return {"src": "data:audio/wav;base64," + base64.b64encode(bytes(raw)).decode("ascii"), "name": name}


class UnityAssets:
    def __init__(self, library):
        self._library = library
        self._cache = LoadedCache()

    def clear(self):
        self._cache.clear()

    def disk_path(self, path):
        entry = self._library.files.get(path)
        if entry is None or getattr(entry.container, "kind", "") != "unity":
            return None
        return str(entry.meta)

    def owns(self, path):
        disk = self.disk_path(path)
        return disk is not None and is_asset_file(disk)

    def loaded(self, path):
        disk = self.disk_path(path)
        if disk is None:
            raise ValueError("arquivo Unity nao encontrado")
        return self._cache.get(disk)

    def describe(self, path):
        loaded = self._cache.get(self.disk_path(path))
        result = {"exports": loaded.rows(), "primary": -1, "view": None, "error": "", "refs": [], "viewable": VIEWABLE}
        for candidate in primary_candidates(loaded):
            try:
                result["view"] = self.view(path, candidate)
            except Exception as exc:
                result["error"] = str(exc)
                continue
            result.update(primary=candidate, error="")
            break
        return result

    def reader(self, loaded, index):
        if not 0 <= index < len(loaded.objects):
            raise ValueError("objeto inexistente")
        return loaded.objects[index]

    def model(self, loaded, reader):
        bank = TextureBank()
        if reader.type.name == "Mesh":
            model = build_model(loaded, bank, mesh_reader=reader)
        else:
            model = build_model(loaded, bank, go_reader=reader)
        if model is None:
            raise ValueError("sem malha visivel neste objeto")
        return model, bank

    def view(self, path, index):
        loaded = self.loaded(path)
        reader = self.reader(loaded, int(index))
        cls = reader.type.name
        if cls in MODEL_CLASSES:
            model, bank = self.model(loaded, reader)
            return {"type": "mesh", "mesh": model_payload(model, bank)}
        if cls in TEXTURE_CLASSES:
            return {"type": "texture", "texture": texture_payload(reader)}
        if cls == "Material":
            texture = pick_texture(loaded, reader.read())
            if texture is None:
                raise ValueError("material sem textura principal")
            return {"type": "texture", "texture": texture_payload(texture)}
        if cls == "TextAsset":
            return {"type": "text", "text": text_payload(reader)}
        if cls == "AudioClip":
            return {"type": "audio", "audio": audio_payload(reader)}
        raise ValueError(f"sem visualizacao para {cls}")

    def properties(self, path, index, limit=LIST_LIMIT):
        loaded = self.loaded(path)
        reader = self.reader(loaded, int(index))
        tree = reader.read_typetree()
        name = loaded.name_of(int(index)) or f"{reader.type.name}_{reader.path_id}"
        return {
            "name": name,
            "class": reader.type.name,
            "super": "",
            "outer": "",
            "size": reader.byte_size,
            "properties": trim(tree, limit),
        }

    def export(self, path, fmt, index, stem):
        loaded = self.loaded(path)
        reader = self.reader(loaded, int(index))
        if fmt == "json":
            data = self.properties(path, index, EXPORT_LIST_LIMIT)["properties"]
            return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"), "json"
        if fmt == "png":
            return self.export_png(loaded, reader), "png"
        if fmt in ("glb", "obj", "fbx"):
            return self.export_model(loaded, reader, fmt, stem), fmt
        if fmt == "txt":
            return self.export_text(reader), "txt"
        if fmt == "wav":
            return self.export_audio(reader), "wav"
        raise ValueError("formato desconhecido")

    def export_png(self, loaded, reader):
        if reader.type.name == "Material":
            reader = pick_texture(loaded, reader.read())
        if reader is None or reader.type.name not in TEXTURE_CLASSES:
            raise ValueError("objeto nao e uma textura")
        return texture_png(reader)

    def export_model(self, loaded, reader, fmt, stem):
        model, bank = self.model(loaded, reader)
        args = (stem, model["positions"], model["normals"], model["uv"], model["indices"], model["sections"])
        if fmt == "glb":
            return formats.glb_from(*args)
        if fmt == "obj":
            return formats.obj_from(*args)
        images = bank.images
        return formats.fbx_from(*args, [], fbx.decoded_loader(lambda key: images.get(key)))

    def export_text(self, reader):
        script = reader.read().m_Script
        return script.encode("utf-8", "surrogateescape") if isinstance(script, str) else bytes(script)

    def export_audio(self, reader):
        samples = reader.read().samples
        if not samples:
            raise ValueError("audio sem amostras decodificaveis")
        return bytes(next(iter(samples.values())))
