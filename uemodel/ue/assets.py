import base64
import math
import threading
from collections import OrderedDict

import numpy as np

from . import animation, blueprint, materials, mesh, properties, texture
from .package import Package, PackageError

MESH_PARSERS = {"StaticMesh": mesh.parse_static, "SkeletalMesh": mesh.parse_skeletal}
TEXTURE_CLASSES = {"Texture2D"}
SKELETON_CLASSES = {"Skeleton"}
ANIMATION_CLASSES = {"AnimSequence"}
BLUEPRINT_CLASSES = {"BlueprintGeneratedClass"}
REFERENCE_CLASSES = ("SkeletalMesh", "StaticMesh", "Skeleton", "AnimSequence", "Texture2D")
REFERENCE_LIMIT = 200
MAX_VERTICES = 4_000_000
MAX_JSON_DEPTH = 24
CACHE_SIZE = 6
VIEW_SIDE = 2048
READ_ERRORS = (PackageError, EOFError, ValueError, IndexError, KeyError, OverflowError)


class PackageCache:
    def __init__(self, library, size=CACHE_SIZE):
        self._library = library
        self._size = size
        self._items = OrderedDict()
        self._lock = threading.Lock()
        self._game_paths = None
        self.materials = materials.MaterialResolver(self)

    def get(self, path):
        with self._lock:
            found = self._items.get(path)
            if found is not None:
                self._items.move_to_end(path)
                return found
        package = self._load(path)
        with self._lock:
            self._items[path] = package
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return package

    def clear(self):
        with self._lock:
            self._items.clear()
            self._game_paths = None

    def lookup(self, game_path):
        with self._lock:
            index = self._game_paths
        if index is None:
            index = build_game_index(self._library.files)
            with self._lock:
                self._game_paths = index
        return index.get(game_path.lower())

    def _load(self, path):
        library = self._library
        base = path.rsplit(".", 1)[0]
        uexp_path = base + ".uexp"
        ubulk_path = base + ".ubulk"
        uexp = library.read(uexp_path) if uexp_path in library.files else None

        def bulk_source():
            return library.read(ubulk_path) if ubulk_path in library.files else None

        return Package(path, library.read(path), uexp, bulk_source)


def game_key(path):
    parts = path.rsplit(".", 1)[0].split("/")
    if "Content" not in parts:
        return None
    at = parts.index("Content")
    if parts[0] == "Engine":
        root = "/Engine"
    elif "Plugins" in parts[:at]:
        root = "/" + parts[at - 1]
    else:
        root = "/Game"
    return (root + "/" + "/".join(parts[at + 1:])).lower()


def build_game_index(files):
    index = {}
    for path, entry in files.items():
        if entry.ext != "uasset":
            continue
        key = game_key(path)
        if key:
            index[key] = path
    return index


def encode(array, dtype):
    return base64.b64encode(np.ascontiguousarray(array, dtype=dtype).tobytes()).decode("ascii")


def mesh_data(package, export):
    parser = MESH_PARSERS.get(package.class_of(export))
    if parser is None:
        raise PackageError("objeto nao e uma malha")
    data = parser(package, export)
    if len(data.positions) > MAX_VERTICES:
        raise PackageError("malha grande demais para visualizar")
    return data


def normalized_streams(data):
    count = len(data.positions)
    normals = data.normals if len(data.normals) == count else np.zeros((count, 3), dtype=np.float32)
    uv = data.uvs[0] if data.uvs and len(data.uvs[0]) == count else np.zeros((count, 2), dtype=np.float32)
    indices = np.minimum(data.indices[: len(data.indices) // 3 * 3], max(count - 1, 0)).astype(np.uint32)
    return normals.astype(np.float32), uv.astype(np.float32), indices


def material_label(package, data, slot):
    if 0 <= slot < len(data.materials):
        item = data.materials[slot]
        ref = item.get("ref") or 0
        return {"name": item.get("name") or f"Material {slot}", "path": package.ref_path(ref) if ref else ""}
    return {"name": f"Material {slot}", "path": ""}


def section_rows(package, data, total):
    rows = []
    for section in data.sections:
        first = max(0, min(section.first_index, total))
        count = max(0, min(section.triangles * 3, total - first))
        if count:
            label = material_label(package, data, section.material_index)
            rows.append({"material": section.material_index, "first": first, "count": count, **label})
    if not rows and total:
        rows.append({"material": 0, "first": 0, "count": total, "name": "Material 0", "path": ""})
    return rows


def mesh_bones(data):
    return [{"name": bone["name"], "parent": bone["parent"], "position": bone["position"]} for bone in data.bones]


def attach_materials(cache, sections):
    urls = {}
    for section in sections:
        slots = cache.materials.resolve(section.get("path", ""))
        tex = {}
        for slot in ("diffuse", "normal", "specular", "emissive"):
            path = slots.get(slot)
            if path and path not in urls:
                urls[path] = cache.materials.image(path)
            if path and urls.get(path):
                tex[slot] = path
        section["textures"] = tex
        section["color"] = slots.get("color")
    return {path: url for path, url in urls.items() if url}


def mesh_payload(package, export, cache=None):
    data = mesh_data(package, export)
    normals, uv, indices = normalized_streams(data)
    positions = data.positions.astype(np.float32)
    low = positions.min(axis=0) if len(positions) else np.zeros(3)
    high = positions.max(axis=0) if len(positions) else np.zeros(3)
    rows = section_rows(package, data, len(indices))
    images = attach_materials(cache, rows) if cache is not None else {}
    return {
        "kind": data.kind,
        "images": images,
        "vertices": int(len(positions)),
        "triangles": int(len(indices) // 3),
        "lods": data.lod_count,
        "uv_sets": len(data.uvs),
        "min": [float(v) for v in low],
        "max": [float(v) for v in high],
        "positions": encode(positions, "<f4"),
        "normals": encode(normals, "<f4"),
        "uvs": encode(uv, "<f4"),
        "indices": encode(indices, "<u4"),
        "sections": rows,
        "bones": [{"name": bone["name"], "parent": bone["parent"], "position": bone["position"]} for bone in data.bones],
    }


def skeleton_payload(package, export, motion=None):
    infos, pose = animation.skeleton_pose(package, export)
    bones = mesh.world_bones(infos, pose)
    if not bones:
        raise PackageError("esqueleto vazio")
    points = np.array([bone["position"] for bone in bones], dtype=np.float64)
    low = points.min(axis=0) - 1.0
    high = points.max(axis=0) + 1.0
    empty = np.zeros(0, dtype=np.float32)
    return {
        "kind": "skeleton",
        "animation": motion,
        "vertices": 0,
        "triangles": 0,
        "lods": 0,
        "uv_sets": 0,
        "min": [float(v) for v in low],
        "max": [float(v) for v in high],
        "positions": encode(empty, "<f4"),
        "normals": encode(empty, "<f4"),
        "uvs": encode(empty, "<f4"),
        "indices": encode(empty.astype(np.uint32), "<u4"),
        "sections": [],
        "bones": bones,
    }


def animation_payload(package, export, cache):
    anim, values = animation.decode(package, export)
    ref = values.get("Skeleton")
    name = package.import_package(ref.index) if isinstance(ref, properties.Ref) and ref.index < 0 else ""
    target = cache.lookup(name) if cache is not None and name else None
    if target is None:
        raise PackageError("esqueleto da animacao nao encontrado")
    skeleton = cache.get(target)
    skeleton_export = next((item for item in skeleton.exports if skeleton.class_of(item) in SKELETON_CLASSES), None)
    if skeleton_export is None:
        raise PackageError("esqueleto invalido")
    infos, pose = animation.skeleton_pose(skeleton, skeleton_export)
    frames = animation.sample_indices(anim.frames)
    positions = animation.bone_world_frames(infos, pose, anim, frames)
    span = max(anim.frames - 1, 1)
    motion = {
        "frames": len(frames),
        "length": anim.length,
        "fps": (anim.frames - 1) / anim.length if anim.length > 0 else 30.0,
        "bones": len(infos),
        "positions": encode(positions, "<f4"),
        "times": [frame / span * anim.length for frame in frames],
    }
    return skeleton_payload(skeleton, skeleton_export, motion)


def blueprint_payload(package, cache):
    parts = blueprint.parts(cache, package.path, lambda owner, export: mesh_payload(owner, export, cache))
    images = {}
    for part in parts:
        images.update(part["mesh"].get("images", {}))
    return {"parts": parts, "images": images}


def texture_payload(package, export):
    tex = texture.parse(package, export)
    image = texture.to_image(package, tex, VIEW_SIDE)
    png = texture.to_png_bytes(image)
    return {
        "src": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
        "width": image.width,
        "height": image.height,
        "source_width": tex.width,
        "source_height": tex.height,
        "format": tex.pixel_format,
        "mips": len(tex.mips),
        "srgb": tex.srgb,
    }


def jsonable(package, value, depth=0):
    if depth > MAX_JSON_DEPTH:
        return "..."
    if isinstance(value, properties.Ref):
        if value.index == 0:
            return None
        return {"$ref": package.ref_path(value.index) or package.ref_name(value.index), "index": value.index}
    if isinstance(value, properties.Enum):
        return f"{value.kind}::{value.value}" if value.kind else value.value
    if isinstance(value, dict):
        return {str(key): jsonable(package, item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(package, item, depth + 1) for item in value]
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex()
    return value


def export_rows(package):
    rows = []
    for item in package.exports:
        rows.append({
            "index": item.index,
            "name": item.name,
            "class": package.class_of(item),
            "size": item.size,
            "outer": package.ref_name(item.outer) if item.outer else "",
        })
    return rows


def pick_primary(package):
    for item in package.exports:
        cls = package.class_of(item)
        if cls in MESH_PARSERS or cls in TEXTURE_CLASSES or cls in SKELETON_CLASSES or cls in ANIMATION_CLASSES or cls in BLUEPRINT_CLASSES:
            return item.index
    return -1


def export_properties(package, index):
    if not 0 <= index < len(package.exports):
        raise PackageError("objeto inexistente")
    item = package.exports[index]
    values = properties.load_export(package, item)
    return {
        "name": item.name,
        "class": package.class_of(item),
        "super": package.ref_name(item.super_index) if item.super_index else "",
        "outer": package.ref_name(item.outer) if item.outer else "",
        "size": item.size,
        "properties": jsonable(package, values),
    }


def export_view(package, index, cache=None):
    if not 0 <= index < len(package.exports):
        raise PackageError("objeto inexistente")
    item = package.exports[index]
    cls = package.class_of(item)
    if cls in MESH_PARSERS:
        return {"type": "mesh", "mesh": mesh_payload(package, item, cache)}
    if cls in TEXTURE_CLASSES:
        return {"type": "texture", "texture": texture_payload(package, item)}
    if cls in SKELETON_CLASSES:
        return {"type": "mesh", "mesh": skeleton_payload(package, item)}
    if cls in ANIMATION_CLASSES:
        return {"type": "mesh", "mesh": animation_payload(package, item, cache)}
    if cls in BLUEPRINT_CLASSES and cache is not None:
        return {"type": "mesh", "mesh": blueprint_payload(package, cache)}
    raise PackageError(f"sem visualizacao para {cls}")


def references(cache, package, own_path):
    found = []
    seen = {own_path}
    for position, item in enumerate(package.imports):
        if item.class_name not in REFERENCE_CLASSES:
            continue
        name = package.import_package(-(position + 1))
        if not name or name.startswith("/Script/"):
            continue
        target = cache.lookup(name)
        if target is None or target in seen:
            continue
        seen.add(target)
        found.append({"path": target, "class": item.class_name, "name": item.name})
        if len(found) >= REFERENCE_LIMIT:
            break
    order = {name: rank for rank, name in enumerate(REFERENCE_CLASSES)}
    found.sort(key=lambda row: order[row["class"]])
    return prefer_material_slots(cache, package, own_path, found)


def prefer_material_slots(cache, package, own_path, found):
    if not any(package.class_of(item) in materials.MATERIAL_CLASSES for item in package.exports):
        return found
    key = game_key(own_path)
    chosen = cache.materials.resolve(key) if key else {}
    leading = []
    for slot in ("diffuse", "normal", "specular", "emissive"):
        target = chosen.get(slot)
        row = next((item for item in found if item["path"] == target), None)
        if row is not None and row not in leading:
            leading.append({**row, "name": f"{slot}: {row['name']}"})
    taken = {item["path"] for item in leading}
    return leading + [item for item in found if item["path"] not in taken]


def describe(cache, path):
    try:
        package = cache.get(path)
    except READ_ERRORS:
        return None
    primary = pick_primary(package)
    result = {"exports": export_rows(package), "primary": primary, "view": None, "error": "", "refs": references(cache, package, path)}
    if primary >= 0:
        try:
            result["view"] = export_view(package, primary, cache)
        except READ_ERRORS as exc:
            result["error"] = str(exc)
    return result


def document(package):
    items = []
    for item in package.exports:
        values = properties.load_export(package, item)
        items.append({"name": item.name, "class": package.class_of(item), "properties": jsonable(package, values)})
    return items
