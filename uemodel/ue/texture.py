import io
import struct
from dataclasses import dataclass

import numpy as np
from PIL import Image

from . import bulk, properties
from .package import PackageError

DDS_MAGIC = b"DDS "
FOURCC = {"PF_DXT1": b"DXT1", "PF_DXT3": b"DXT3", "PF_DXT5": b"DXT5", "PF_BC4": b"ATI1", "PF_BC5": b"ATI2"}
DXGI = {"PF_BC7": 98, "PF_BC6H": 95}
BLOCK_BYTES = {"PF_DXT1": 8, "PF_BC4": 8, "PF_DXT3": 16, "PF_DXT5": 16, "PF_BC5": 16, "PF_BC7": 16, "PF_BC6H": 16}
RAW_BYTES = {"PF_B8G8R8A8": 4, "PF_R8G8B8A8": 4, "PF_A8R8G8B8": 4, "PF_G8": 1, "PF_FloatRGBA": 8, "PF_G16": 2, "PF_R8G8": 2}
MAX_SIDE = 4096


@dataclass
class Mip:
    width: int
    height: int
    data: object


@dataclass
class TextureData:
    width: int
    height: int
    pixel_format: str
    mips: list
    srgb: bool
    properties: dict


def parse(package, export):
    values = properties.load_export(package, export)
    reader = properties.object_reader(package, export)
    reader.skip(4)
    reader.skip(2)
    reader.skip(2)
    cooked = reader.i32()
    if not cooked:
        raise PackageError("textura sem dados cozidos")
    reader.i32()
    reader.i32()
    reader.skip(8)
    width = reader.i32()
    height = reader.i32()
    packed = reader.i32()
    pixel_format = reader.fstring()
    if packed & 0x40000000:
        reader.skip(8)
    reader.i32()
    mips = []
    for _ in range(reader.i32()):
        reader.i32()
        data = bulk.read(package, reader)
        mip_w = reader.i32()
        mip_h = reader.i32()
        reader.i32()
        mips.append(Mip(mip_w, mip_h, data))
    return TextureData(width, height, pixel_format, mips, bool(values.get("SRGB", True)), values)


def _dds(width, height, pixel_format, data):
    fourcc = FOURCC.get(pixel_format)
    dx10 = pixel_format in DXGI
    code = b"DX10" if dx10 else fourcc
    header = struct.pack("<7I44x", 124, 0x81007, height, width, len(data), 0, 1)
    pixel = struct.pack("<II4s5I", 32, 4, code, 0, 0, 0, 0, 0)
    caps = struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    extra = struct.pack("<5I", DXGI[pixel_format], 3, 0, 1, 0) if dx10 else b""
    return DDS_MAGIC + header + pixel + caps + extra + bytes(data)


def _decode_bytes(width, height, pixel_format, raw):
    if pixel_format in BLOCK_BYTES:
        blocks = ((width + 3) // 4) * ((height + 3) // 4)
        need = blocks * BLOCK_BYTES[pixel_format]
        if len(raw) < need:
            raise PackageError("dados da mip incompletos")
        image = Image.open(io.BytesIO(_dds(width, height, pixel_format, raw[:need])))
        image.load()
        return image
    if pixel_format in ("PF_B8G8R8A8", "PF_A8R8G8B8"):
        return Image.frombuffer("RGBA", (width, height), bytes(raw[:width * height * 4]), "raw", "BGRA", 0, 1)
    if pixel_format == "PF_R8G8B8A8":
        return Image.frombuffer("RGBA", (width, height), bytes(raw[:width * height * 4]), "raw", "RGBA", 0, 1)
    if pixel_format == "PF_G8":
        return Image.frombuffer("L", (width, height), bytes(raw[:width * height]), "raw", "L", 0, 1)
    if pixel_format == "PF_G16":
        array = np.frombuffer(bytes(raw[:width * height * 2]), dtype="<u2").reshape(height, width)
        return Image.fromarray((array >> 8).astype(np.uint8), "L")
    if pixel_format == "PF_FloatRGBA":
        array = np.frombuffer(bytes(raw[:width * height * 8]), dtype="<f2").reshape(height, width, 4).astype(np.float32)
        return Image.fromarray((np.clip(array, 0, 1) * 255).astype(np.uint8), "RGBA")
    raise PackageError(f"formato de pixel nao suportado: {pixel_format}")


def _restore_normal(image):
    array = np.asarray(image.convert("RGB")).astype(np.float32) / 255.0
    x = array[..., 0] * 2 - 1
    y = array[..., 1] * 2 - 1
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    array[..., 2] = z * 0.5 + 0.5
    return Image.fromarray((array * 255).astype(np.uint8), "RGB")


def best_mip(package, texture, max_side=MAX_SIDE):
    for mip in texture.mips:
        if mip.width > max_side or mip.height > max_side:
            continue
        raw = mip.data.data(package)
        if raw:
            return mip, raw
    for mip in reversed(texture.mips):
        raw = mip.data.data(package)
        if raw:
            return mip, raw
    raise PackageError("textura sem mips disponiveis")


def to_image(package, texture, max_side=MAX_SIDE):
    mip, raw = best_mip(package, texture, max_side)
    image = _decode_bytes(mip.width, mip.height, texture.pixel_format, raw)
    if texture.pixel_format == "PF_BC5":
        image = _restore_normal(image)
    return image


def to_png_bytes(image, max_side=None):
    frame = image.convert("RGBA") if image.mode not in ("RGB", "RGBA", "L") else image
    if max_side and max(frame.size) > max_side:
        frame = frame.copy()
        frame.thumbnail((max_side, max_side))
    out = io.BytesIO()
    frame.save(out, "PNG")
    return out.getvalue()
