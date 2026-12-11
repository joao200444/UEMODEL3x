import json
import threading

from ..paths import DATA, EXPORTS

DEFAULTS = {
    "game_dir": "",
    "engine": "auto",
    "export_dir": str(EXPORTS),
    "oodle_path": "",
    "keys": [],
    "preview_limit_mb": 64,
    "text_limit_kb": 512,
}


class Settings:
    def __init__(self):
        self._file = DATA / "settings.json"
        self._lock = threading.Lock()
        self._values = dict(DEFAULTS)
        self._load()

    def _load(self):
        if not self._file.exists():
            return
        try:
            stored = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(stored, dict):
            self._values = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}

    def _save(self):
        DATA.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(self._values, indent=2, ensure_ascii=False), encoding="utf-8")

    def get(self, name):
        with self._lock:
            return self._values[name]

    def snapshot(self):
        with self._lock:
            return json.loads(json.dumps(self._values))

    def update(self, values):
        with self._lock:
            merged = {**self._values, **{k: v for k, v in values.items() if k in DEFAULTS}}
            self._values = merged
            self._save()
            return json.loads(json.dumps(merged))
