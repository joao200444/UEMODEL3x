import base64
import io

from .loader import object_key
from .scene import MAIN_TEXTURES

VIEW_SIDE = 2048
MATERIAL_SIDE = 1024
MAX_TEXTURES = 40
TEXTURE_CLASSES = {"Texture2D", "Sprite"}


def to_png(image, side):
    frame = image.convert("RGBA")
    if max(frame.size) > side:
        frame.thumbnail((side, side))
    out = io.BytesIO()
    frame.save(out, "PNG")
    return out.getvalue()


def data_url(png):
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def texture_image(reader):
    return reader.read().image


def pick_texture(loaded, material):
    pairs = list(material.m_SavedProperties.m_TexEnvs)
    named = {name: env for name, env in pairs}
    ordered = [named[name] for name in MAIN_TEXTURES if name in named] + [env for _, env in pairs]
    for env in ordered:
        found = loaded.resolve(env.m_Texture)
        if found is not None and found.type.name == "Texture2D":
            return found
    return None


class TextureBank:
    def __init__(self):
        self.images = {}
        self.failed = set()

    def encode(self, reader):
        key = f"tex:{object_key(reader)[1]}"
        if key in self.images or key in self.failed:
            return key if key in self.images else None
        if len(self.images) >= MAX_TEXTURES:
            return None
        try:
            self.images[key] = data_url(to_png(texture_image(reader), MATERIAL_SIDE))
        except Exception:
            self.failed.add(key)
            return None
        return key

    def section(self, loaded, material_reader, mesh_name, slot):
        label = f"{mesh_name or 'Mesh'}_{slot}"
        row = {"name": label, "path": "", "textures": {}}
        if material_reader is None or material_reader.type.name != "Material":
            return row
        try:
            material = material_reader.read()
            row["name"] = material.m_Name or label
            texture = pick_texture(loaded, material)
        except Exception:
            return row
        key = self.encode(texture) if texture is not None else None
        if key:
            row["textures"] = {"diffuse": key}
        return row


def texture_payload(reader):
    tex = reader.read()
    image = tex.image
    png = to_png(image, VIEW_SIDE)
    fmt = getattr(tex, "m_TextureFormat", "")
    return {
        "src": data_url(png),
        "width": min(image.width, VIEW_SIDE),
        "height": min(image.height, VIEW_SIDE),
        "source_width": image.width,
        "source_height": image.height,
        "format": getattr(fmt, "name", str(fmt)),
        "mips": getattr(tex, "m_MipCount", 1) or 1,
        "srgb": bool(getattr(tex, "m_ColorSpace", 1)),
    }


def texture_png(reader):
    return to_png(texture_image(reader), 1 << 14)
