import re
import struct
import threading
from collections import OrderedDict
from pathlib import Path

import UnityPy

BUNDLE_MAGICS = (b"UnityFS", b"UnityWeb", b"UnityRaw", b"UnityArchive")
SNIFF_BYTES = 256
CACHE_SIZE = 4
NAME_LIMIT = 6000
SERIALIZED_NAME = re.compile(r"^(globalgamemanagers|mainData|level\d+|.*\.(assets|bundle|unity3d|assetbundle))$", re.IGNORECASE)
NAMED_TYPES = {
    "Mesh", "Texture2D", "Sprite", "TextAsset", "Material", "AudioClip", "GameObject", "AnimationClip",
    "Shader", "MonoBehaviour", "AnimatorController", "Font", "VideoClip", "Cubemap", "Texture2DArray",
}


def bundle_offset(head):
    found = [head.find(magic) for magic in BUNDLE_MAGICS if head.find(magic) >= 0]
    return min(found) if found else None


def read_head(path):
    with open(path, "rb") as handle:
        return handle.read(SNIFF_BYTES)


def is_asset_file(path):
    name = Path(path).name
    if not SERIALIZED_NAME.match(name):
        return False
    if name.lower().endswith((".assets", "globalgamemanagers")) or name.lower().startswith(("level", "maindata")):
        return True
    return bundle_offset(read_head(path)) is not None


def engine_version(head, offset):
    try:
        start = head.index(b"\0", offset) + 1 + 4
        player_end = head.index(b"\0", start)
        engine_end = head.index(b"\0", player_end + 1)
        return head[player_end + 1:engine_end].decode("ascii")
    except (ValueError, UnicodeDecodeError):
        return ""


def apply_version(version):
    if version and re.match(r"^\d+\.\d+\.\d+", version):
        UnityPy.config.FALLBACK_UNITY_VERSION = version


def load_env(path):
    head = read_head(path)
    offset = bundle_offset(head)
    if offset is None:
        return UnityPy.load(str(path))
    apply_version(engine_version(head, offset))
    with open(path, "rb") as handle:
        data = handle.read()
    return UnityPy.load(data[offset:])


def object_name(reader):
    if reader.type.name not in NAMED_TYPES:
        return ""
    try:
        peek = getattr(reader, "peek_name", None)
        return (peek() if peek else reader.read().m_Name) or ""
    except Exception:
        return ""


def object_key(reader):
    return (id(reader.assets_file), reader.path_id)


class Loaded:
    def __init__(self, path):
        self.path = str(path)
        self.env = load_env(path)
        self.objects = list(self.env.objects)
        self._names = {}

    def name_of(self, position):
        if position not in self._names:
            self._names[position] = object_name(self.objects[position])
        return self._names[position]

    def resolve(self, pptr):
        if pptr is None or not getattr(pptr, "path_id", 0):
            return None
        try:
            return pptr.deref()
        except Exception:
            return None

    def rows(self):
        rows = []
        for position, reader in enumerate(self.objects[:NAME_LIMIT]):
            name = self.name_of(position) or f"{reader.type.name}_{reader.path_id}"
            rows.append({"index": position, "name": name, "class": reader.type.name, "size": reader.byte_size, "outer": ""})
        return rows


class LoadedCache:
    def __init__(self, size=CACHE_SIZE):
        self._size = size
        self._items = OrderedDict()
        self._lock = threading.Lock()

    def get(self, path):
        key = str(path)
        with self._lock:
            found = self._items.get(key)
            if found is not None:
                self._items.move_to_end(key)
                return found
        loaded = Loaded(key)
        with self._lock:
            self._items[key] = loaded
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return loaded

    def clear(self):
        with self._lock:
            self._items.clear()
