import base64
import functools
import os
import re
import subprocess
import traceback
from pathlib import Path, PurePosixPath

from .. import NAME, VERSION
from ..ue import assets, formats, preview
from ..ue.package import PackageError
from ..ue.crypto import KeyError_, normalize_guid, parse_key
from ..ue.compression import CompressionError, OODLE
from ..ue.entry import ContainerError
from ..unity.views import UnityAssets

SEARCH_LIMIT = 3000
BYTES_PER_MB = 1024 * 1024
UNSAFE_PART = re.compile(r'[<>:"|?*\x00-\x1f]')


def guarded(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            result = method(self, *args, **kwargs)
        except (ValueError, ContainerError, CompressionError, KeyError_, OSError, PackageError, EOFError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            self._core.events.push("error", f"{method.__name__}: {exc!r}")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
        if isinstance(result, dict) and "ok" not in result:
            result["ok"] = True
        return result

    return wrapper


def safe_target(base, virtual):
    parts = [part for part in PurePosixPath(virtual).parts if part not in ("", ".", "..", "/")]
    cleaned = [UNSAFE_PART.sub("_", part) for part in parts]
    if not cleaned:
        raise ValueError("caminho vazio")
    target = Path(base).joinpath(*cleaned)
    resolved = target.resolve()
    if Path(base).resolve() not in resolved.parents:
        raise ValueError("caminho fora da pasta de exportacao")
    return target


class Api:
    def __init__(self, core):
        self._core = core
        self._window = None
        self._packages = assets.PackageCache(core.library)
        self._unity = UnityAssets(core.library)

    def bind(self, window):
        self._window = window

    @guarded
    def open_viewer(self, path):
        import webview
        from urllib.parse import quote

        title = PurePosixPath(str(path)).name or "Visualizador"
        base = (self._window.get_current_url() or "").split("?")[0].split("#")[0]
        url = f"{base}?viewer={quote(str(path), safe='')}"
        webview.create_window(
            f"{title} - {NAME}",
            url=url,
            js_api=self,
            width=1000,
            height=680,
            min_size=(560, 420),
            background_color="#050508",
        )
        return {"ok": True}

    @guarded
    def state(self):
        stats = self._core.library.stats()
        return {"name": NAME, "version": VERSION, "stats": stats, "keys": len(self._core.settings.get("keys"))}

    @guarded
    def settings_get(self):
        return {"settings": self._core.settings.snapshot()}

    @guarded
    def settings_set(self, values):
        updated = self._core.settings.update(values)
        OODLE.configure(updated["oodle_path"], self._core.library.root)
        return {"settings": updated}

    @guarded
    def pick_folder(self, title):
        import webview

        if self._window is None:
            raise ValueError("janela indisponivel")
        chosen = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if not chosen:
            return {"path": ""}
        return {"path": chosen[0]}

    @guarded
    def game_scan(self, folder, engine="auto"):
        self._unity.clear()
        self._packages.clear()
        rows = self._core.library.scan(folder, engine)
        self._core.settings.update({"game_dir": folder, "engine": self._core.library.engine})
        return {"containers": rows}

    @guarded
    def containers_list(self):
        return {"containers": self._core.library.describe()}

    @guarded
    def containers_mount(self, paths):
        library = self._core.library
        targets = list(paths) if paths else list(library.containers.keys())

        def work(job):
            return library.mount(targets, job)

        return {"job": self._core.jobs.start("Montar pacotes", work)}

    @guarded
    def containers_unmount(self):
        self._core.library.unmount_all()
        self._packages.clear()
        self._unity.clear()
        return {"containers": self._core.library.describe()}

    @guarded
    def job_status(self, job_id):
        return {"job": self._core.jobs.status(job_id)}

    @guarded
    def job_stop(self, job_id):
        self._core.jobs.stop(job_id)
        return {}

    @guarded
    def keys_get(self):
        return {"keys": self._core.settings.get("keys")}

    @guarded
    def keys_add(self, label, guid, key):
        parse_key(key)
        item = {"label": (label or "").strip(), "guid": normalize_guid(guid), "key": key.strip()}
        keys = [existing for existing in self._core.settings.get("keys") if existing["key"].lower() != item["key"].lower() or existing["guid"] != item["guid"]]
        keys.append(item)
        self._core.settings.update({"keys": keys})
        return {"keys": keys}

    @guarded
    def keys_remove(self, index):
        keys = list(self._core.settings.get("keys"))
        if not 0 <= index < len(keys):
            raise ValueError("chave inexistente")
        del keys[index]
        self._core.settings.update({"keys": keys})
        return {"keys": keys}

    @guarded
    def tree_list(self, folder):
        return self._core.library.list_dir(folder or "")

    @guarded
    def file_search(self, query, exts, limit):
        cap = min(int(limit or SEARCH_LIMIT), SEARCH_LIMIT)
        return {"results": self._core.library.search(query or "", exts or [], cap)}

    @guarded
    def file_preview(self, path):
        library = self._core.library
        path = library.header_for(path) or path
        entry = library.entry(path)
        unity = self._unity_preview(path, entry)
        if unity is not None:
            return unity
        limit_bytes = self._core.settings.get("preview_limit_mb") * BYTES_PER_MB
        if entry.size > limit_bytes:
            return {"preview": {"kind": "big", "size": entry.size, "ext": entry.ext, "hex": ""}, "path": path}
        data = library.read(path)
        text_limit = self._core.settings.get("text_limit_kb") * 1024
        payload = preview.build(entry, data, text_limit)
        if entry.ext in preview.PACKAGE_EXTS:
            payload["asset"] = assets.describe(self._packages, path)
            if payload["asset"] and payload["kind"] != "package":
                payload["kind"] = "package"
                payload.pop("note", None)
        return {"preview": payload, "path": path, "container": entry.container.name}

    def _unity_preview(self, path, entry):
        if not self._unity.owns(path):
            return None
        try:
            asset = self._unity.describe(path)
        except Exception as exc:
            self._core.events.push("error", f"{entry.name}: {exc}")
            return None
        with open(entry.meta, "rb") as handle:
            head = handle.read(preview.HEX_PREVIEW_BYTES)
        payload = {"kind": "package", "ext": entry.ext, "size": entry.size, "hex": preview.hex_dump(head, preview.HEX_PREVIEW_BYTES), "asset": asset}
        return {"preview": payload, "path": path, "container": entry.container.name}

    @guarded
    def asset_view(self, path, index):
        if self._unity.owns(path):
            return self._unity.view(path, index)
        return assets.export_view(self._packages.get(path), int(index), self._packages)

    @guarded
    def asset_properties(self, path, index):
        if self._unity.owns(path):
            return {"data": self._unity.properties(path, index)}
        return {"data": assets.export_properties(self._packages.get(path), int(index))}

    @guarded
    def asset_export(self, path, fmt, index):
        stem = PurePosixPath(path).stem
        base = self._core.settings.get("export_dir")
        index = int(index)
        if self._unity.owns(path):
            raw, ext = self._unity.export(path, fmt, index, stem)
            return self._write_export(base, str(PurePosixPath(path).with_suffix("")) + f"_{index}." + ext, raw)
        package = self._packages.get(path)
        if fmt == "glb":
            raw, ext = formats.build_glb(package, index, stem), "glb"
        elif fmt == "fbx":
            raw, ext = formats.build_fbx(package, index, stem, self._packages), "fbx"
        elif fmt == "obj":
            raw, ext = formats.build_obj(package, index, stem), "obj"
        elif fmt == "png":
            raw, ext = formats.build_png(package, index), "png"
        elif fmt == "json":
            raw, ext = formats.build_json(package), "json"
        else:
            raise ValueError("formato desconhecido")
        return self._write_export(base, str(PurePosixPath(path).with_suffix("." + ext)), raw)

    def _write_export(self, base, virtual, raw):
        target = safe_target(base, virtual)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        self._core.events.push("info", f"exportado {target}")
        return {"file": str(target), "size": len(raw)}

    @guarded
    def save_screenshot(self, name, data_url):
        header, _, payload = data_url.partition(",")
        if not header.startswith("data:image/png"):
            raise ValueError("imagem invalida")
        base = self._core.settings.get("export_dir")
        target = safe_target(base, "Screenshots/" + (PurePosixPath(name).stem or "captura") + ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(payload))
        return {"file": str(target)}

    @guarded
    def export_paths(self, files, folders):
        library = self._core.library
        base = self._core.settings.get("export_dir")
        selected = {}
        for path in files or []:
            selected[path] = library.entry(path)
        for folder in folders or []:
            for entry in library.folder_files(folder):
                selected[entry.path] = entry

        def work(job):
            job.set_total(len(selected))
            failed = 0
            for path, entry in selected.items():
                if job.stopped:
                    break
                try:
                    target = safe_target(base, path)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(library.read(path))
                except (OSError, ValueError, ContainerError, CompressionError) as exc:
                    failed += 1
                    self._core.events.push("error", f"{path}: {exc}")
                job.advance(entry.name)
            return {"exported": job.done - failed, "failed": failed, "folder": base}

        return {"job": self._core.jobs.start("Exportar arquivos", work), "count": len(selected)}

    @guarded
    def open_folder(self, kind):
        settings = self._core.settings
        target = settings.get("export_dir") if kind == "exports" else settings.get("game_dir")
        if not target or not os.path.isdir(target):
            raise ValueError("pasta indisponivel")
        subprocess.Popen(["explorer", os.path.normpath(target)])
        return {}

    @guarded
    def events_since(self, cursor):
        items, last = self._core.events.since(cursor)
        return {"items": items, "last": last}

    @guarded
    def events_clear(self):
        self._core.events.clear()
        return {}
