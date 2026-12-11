import os
import threading
from collections import Counter
from pathlib import Path

from .compression import OODLE
from .crypto import KeyError_, normalize_guid, parse_key
from .entry import ContainerError, KeyRequired
from .iostore import IoStoreFile
from .pak import PakFile
from ..unity import container as unity_container

CONTAINER_SUFFIXES = {".pak": PakFile, ".utoc": IoStoreFile}
LIST_LIMIT = 6000
COMPANION_EXTS = {"uexp", "ubulk", "uptnl"}
PACKAGE_HEADERS = ("uasset", "umap")
ENGINES = ("auto", "unreal", "unity")


class FolderNode:
    __slots__ = ("dirs", "files")

    def __init__(self):
        self.dirs = set()
        self.files = []


def parent_of(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


class Library:
    def __init__(self, settings, events):
        self._settings = settings
        self._events = events
        self._lock = threading.RLock()
        self.root = ""
        self.containers = {}
        self.failures = {}
        self.mounted = set()
        self.files = {}
        self.tree = {"": FolderNode()}
        self.problems = {}
        self.engine = "unreal"

    def scan(self, folder, engine="auto"):
        base = Path(folder)
        if not base.is_dir():
            raise ValueError("pasta inexistente")
        if engine not in ENGINES:
            raise ValueError("motor desconhecido")
        found, failures = ({}, {}) if engine == "unity" else self._scan_unreal(base)
        if engine == "unity" or (engine == "auto" and not found and not failures and unity_container.detect(base)):
            engine = "unity"
            found = {str(base): unity_container.UnityFolder(base)}
        elif engine == "auto":
            engine = "unreal"
        with self._lock:
            self._clear_files()
            self.root = str(base)
            self.engine = engine
            self.containers = found
            self.failures = failures
            self.problems = {}
        if engine == "unreal":
            OODLE.configure(self._settings.get("oodle_path"), str(base))
        label = "Unity" if engine == "unity" else "Unreal"
        self._events.push("info", f"{label}: {len(found)} pacotes encontrados em {base}")
        return self.describe()

    def _scan_unreal(self, base):
        found = {}
        failures = {}
        for path in sorted(base.rglob("*")):
            factory = CONTAINER_SUFFIXES.get(path.suffix.lower())
            if factory is None or not path.is_file():
                continue
            try:
                found[str(path)] = factory(path)
            except (ContainerError, OSError, EOFError, ValueError) as exc:
                failures[str(path)] = str(exc)
        return found, failures

    def _clear_files(self):
        self.mounted = set()
        self.files = {}
        self.tree = {"": FolderNode()}

    def unmount_all(self):
        with self._lock:
            self._clear_files()
            self.problems = {}

    def _keys_for(self, container):
        parsed = []
        for item in self._settings.get("keys"):
            try:
                parsed.append((normalize_guid(item.get("guid", "")), parse_key(item.get("key", ""))))
            except KeyError_:
                continue
        preferred = [key for guid, key in parsed if guid == container.guid]
        rest = [key for guid, key in parsed if guid != container.guid]
        ordered = []
        for key in preferred + rest:
            if key not in ordered:
                ordered.append(key)
        return ordered

    def mount(self, paths, job=None):
        targets = [self.containers[p] for p in paths if p in self.containers]
        targets.sort(key=lambda item: (item.name.lower().endswith("_p.pak"), item.name.lower()))
        if job:
            job.set_total(len(targets))
        loaded = 0
        for container in targets:
            if job and job.stopped:
                break
            if job:
                job.advance(container.name, 0)
            try:
                container.load(self._keys_for(container))
            except ContainerError as exc:
                self.problems[container.path] = str(exc)
                self._events.push("error", str(exc))
            except (OSError, EOFError, ValueError) as exc:
                self.problems[container.path] = str(exc)
                self._events.push("error", f"{container.name}: {exc}")
            else:
                self.problems.pop(container.path, None)
                self._register(container)
                loaded += 1
                self._events.push("info", f"{container.name}: {len(container.entries)} arquivos")
            if job:
                job.advance(container.name, 1)
        return {"mounted": loaded, "failed": len(targets) - loaded, "files": len(self.files)}

    def _register(self, container):
        with self._lock:
            self.mounted.add(container.path)
            for entry in container.entries:
                self.files[entry.path] = entry
                folder = parent_of(entry.path)
                self._ensure_folder(folder).files.append(entry)

    def _ensure_folder(self, folder):
        node = self.tree.get(folder)
        if node is not None:
            return node
        node = FolderNode()
        self.tree[folder] = node
        parent = parent_of(folder)
        if folder:
            self._ensure_folder(parent).dirs.add(folder.rsplit("/", 1)[-1])
        return node

    def describe(self):
        rows = []
        for path, container in self.containers.items():
            rows.append(self._row(path, container))
        for path, message in self.failures.items():
            rows.append({
                "path": path, "name": os.path.basename(path), "rel": self._relative(path),
                "kind": os.path.splitext(path)[1].lstrip(".").lower(), "version": "-", "encrypted": False,
                "guid": "", "size": 0, "mounted": False, "files": 0, "error": message,
            })
        rows.sort(key=lambda row: row["rel"].lower())
        return rows

    def _relative(self, path):
        try:
            return os.path.relpath(path, self.root)
        except ValueError:
            return path

    def _row(self, path, container):
        size = 0
        if container.kind == "unity":
            return self._unity_row(path, container)
        try:
            size = os.path.getsize(path)
            if container.kind == "utoc":
                ucas = path[:-5] + ".ucas"
                size = os.path.getsize(ucas) if os.path.exists(ucas) else size
        except OSError:
            size = 0
        return {
            "path": path,
            "name": container.name,
            "rel": self._relative(path),
            "kind": container.kind,
            "version": container.version,
            "encrypted": container.encrypted,
            "guid": container.guid,
            "size": size,
            "mounted": path in self.mounted,
            "files": len(container.entries) if path in self.mounted else 0,
            "error": self.problems.get(path, ""),
        }

    def _unity_row(self, path, container):
        return {
            "path": path, "name": container.name, "rel": self._relative(path), "kind": "unity", "version": container.version,
            "encrypted": False, "guid": "", "size": container.total_size, "mounted": path in self.mounted,
            "files": len(container.entries) if path in self.mounted else 0, "error": self.problems.get(path, ""),
        }

    def list_dir(self, folder):
        node = self.tree.get(folder)
        if node is None:
            return {"dirs": [], "files": [], "truncated": False}
        dirs = []
        for name in sorted(node.dirs, key=str.lower):
            child = f"{folder}/{name}" if folder else name
            sub = self.tree.get(child)
            dirs.append({"name": name, "path": child, "expandable": bool(sub and sub.dirs)})
        ordered = sorted((item for item in node.files if self.header_for(item.path) is None), key=lambda item: item.name.lower())
        files = [
            {"name": item.name, "path": item.path, "size": item.size, "ext": item.ext, "container": item.container.name}
            for item in ordered[:LIST_LIMIT]
        ]
        return {"dirs": dirs, "files": files, "truncated": len(ordered) > LIST_LIMIT, "total": len(ordered)}

    def search(self, query, exts, limit):
        tokens = [token for token in query.lower().split() if token]
        wanted = {ext.lower().lstrip(".") for ext in exts if ext}
        results = []
        for path, entry in self.files.items():
            lowered = path.lower()
            if tokens and not all(token in lowered for token in tokens):
                continue
            if wanted and entry.ext not in wanted:
                continue
            results.append(entry)
            if len(results) >= limit:
                break
        return [
            {"name": item.name, "path": item.path, "size": item.size, "ext": item.ext, "container": item.container.name}
            for item in results
        ]

    def header_for(self, path):
        stem, _, ext = path.rpartition(".")
        if ext.lower() not in COMPANION_EXTS:
            return None
        for header in PACKAGE_HEADERS:
            if f"{stem}.{header}" in self.files:
                return f"{stem}.{header}"
        return None

    def entry(self, path):
        found = self.files.get(path)
        if found is None:
            raise ValueError("arquivo nao encontrado nos pacotes montados")
        return found

    def read(self, path):
        found = self.entry(path)
        try:
            return found.container.read(found)
        except KeyRequired as exc:
            raise ValueError(str(exc))

    def folder_files(self, folder):
        prefix = folder.rstrip("/") + "/" if folder else ""
        return [entry for path, entry in self.files.items() if path.startswith(prefix)]

    def stats(self):
        exts = Counter()
        total = 0
        for entry in self.files.values():
            exts[entry.ext or "(sem extensao)"] += 1
            total += entry.size
        return {
            "containers": len(self.containers) + len(self.failures),
            "mounted": len(self.mounted),
            "files": len(self.files),
            "bytes": total,
            "encrypted": sum(1 for item in self.containers.values() if item.encrypted),
            "locked": len(self.problems),
            "top": [{"ext": ext, "count": count} for ext, count in exts.most_common(8)],
            "root": self.root,
            "engine": self.engine,
            "oodle": OODLE.path,
        }
