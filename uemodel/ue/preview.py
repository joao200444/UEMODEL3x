import base64
import io
import json

from . import uasset

TEXT_EXTS = {
    "ini", "json", "txt", "xml", "csv", "uplugin", "uproject", "locmeta", "html", "htm", "js", "lua",
    "cfg", "log", "md", "yaml", "yml", "usf", "ush", "glsl", "hlsl", "py", "bat", "cmd", "toml",
    "properties", "tsv", "uasset_json", "manifest", "archive", "css", "svg", "usda",
}
IMAGE_EXTS = {"png", "jpg", "jpeg", "bmp", "gif", "webp", "tga", "dds", "ico"}
AUDIO_TYPES = {"wav": "audio/wav", "ogg": "audio/ogg", "mp3": "audio/mpeg", "flac": "audio/flac"}
PACKAGE_EXTS = {"uasset", "umap"}
HEX_PREVIEW_BYTES = 8192
IMAGE_MAX_SIDE = 2048
SNIFF_BYTES = 4096


def hex_dump(data, limit):
    lines = []
    chunk = bytes(data[:limit])
    for offset in range(0, len(chunk), 16):
        row = chunk[offset:offset + 16]
        left = " ".join(f"{byte:02x}" for byte in row)
        right = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in row)
        lines.append(f"{offset:08x}  {left:<47}  {right}")
    if len(data) > limit:
        lines.append(f"... {len(data) - limit} bytes omitidos")
    return "\n".join(lines)


def looks_textual(data):
    sample = bytes(data[:SNIFF_BYTES])
    if not sample or b"\0" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def decode_text(data, limit):
    raw = bytes(data)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    clipped = len(text) > limit
    return text[:limit], clipped


def image_payload(data):
    from PIL import Image

    image = Image.open(io.BytesIO(bytes(data)))
    width, height = image.size
    frame = image.convert("RGBA")
    if max(frame.size) > IMAGE_MAX_SIDE:
        frame.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))
    out = io.BytesIO()
    frame.save(out, "PNG")
    return {
        "src": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii"),
        "width": width,
        "height": height,
        "format": image.format or "",
    }


def build(entry, data, text_limit):
    ext = entry.ext
    base = {"ext": ext, "size": len(data), "hex": hex_dump(data, HEX_PREVIEW_BYTES)}
    if ext in IMAGE_EXTS:
        try:
            return {**base, "kind": "image", **image_payload(data)}
        except Exception as exc:
            return {**base, "kind": "hex", "note": f"imagem nao decodificada: {exc}"}
    if ext in AUDIO_TYPES:
        src = f"data:{AUDIO_TYPES[ext]};base64," + base64.b64encode(bytes(data)).decode("ascii")
        return {**base, "kind": "audio", "src": src}
    if ext in PACKAGE_EXTS:
        info = uasset.summary(data)
        if info:
            return {**base, "kind": "package", "info": info}
        return {**base, "kind": "hex", "note": "pacote em formato zen ou nao reconhecido"}
    if ext in TEXT_EXTS or looks_textual(data):
        text, clipped = decode_text(data, text_limit)
        if ext == "json" and not clipped:
            try:
                text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            except ValueError:
                pass
        return {**base, "kind": "text", "text": text, "clipped": clipped, "lang": ext}
    return {**base, "kind": "hex"}
