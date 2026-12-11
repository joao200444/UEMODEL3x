import os
from pathlib import Path

from ..ue.entry import ContainerError, Entry

MARKER_FILES = ("globalgamemanagers", "data.unity3d")
ASSET_SUFFIXES = {".unity3d", ".bundle", ".assetbundle", ".assets"}
SERIALIZED_NAMES = ("globalgamemanagers", "mainData")
SCAN_LIMIT = 400000


def is_unity_root(base):
    base = Path(base)
    if any((base / name).exists() for name in MARKER_FILES):
        return True
    for child in base.iterdir() if base.is_dir() else []:
        if child.is_dir() and child.name.endswith("_Data") and any((child / name).exists() for name in MARKER_FILES):
            return True
    return False


def has_unity_files(base):
    seen = 0
    for _, _, names in os.walk(base):
        for name in names:
            seen += 1
            if Path(name).suffix.lower() in ASSET_SUFFIXES:
                return True
        if seen > SCAN_LIMIT:
            break
    return False


def detect(base):
    base = Path(base)
    return base.is_dir() and (is_unity_root(base) or has_unity_files(base))


class UnityFolder:
    kind = "unity"
    version = "Unity"
    encrypted = False
    guid = ""

    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_dir():
            raise ContainerError("pasta Unity inexistente")
        self.path = str(self.root)
        self.name = self.root.name or self.path
        self.entries = []
        self.total_size = 0

    def load(self, keys):
        entries = []
        total = 0
        for folder, _, names in os.walk(self.root):
            for name in names:
                full = os.path.join(folder, name)
                try:
                    size = os.path.getsize(full)
                except OSError:
                    continue
                relative = os.path.relpath(full, self.root).replace("\\", "/")
                entries.append(Entry(relative, size, size, self, full))
                total += size
        entries.sort(key=lambda item: item.path.lower())
        self.entries = entries
        self.total_size = total

    def read(self, entry):
        with open(entry.meta, "rb") as handle:
            return handle.read()

    def disk_path(self, entry):
        return entry.meta
