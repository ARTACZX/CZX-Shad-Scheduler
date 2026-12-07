"""Local JSON configuration (UTF-8). Contains NO authentication secrets."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_HISTORY = 200
FINGERPRINT_TTL = 60 * 60 * 24 * 400  # prune very old fingerprints


def data_dir() -> Path:
    return Path(os.environ.get("CZX_DATA_DIR") or PROJECT_ROOT / "data")


def default_config() -> Dict[str, Any]:
    return {
        "version": 1,
        "selected_group": None,
        "settings": {"persian_shaping": True, "colors": True},
        "scheduled_history": [],
        "fingerprints": {},
    }


class Config:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_dir() / "config.json"
        self.data: Dict[str, Any] = default_config()
        self.load_warning: Optional[str] = None

    # ---------- persistence ----------
    def load(self) -> "Config":
        self.data = default_config()
        self.load_warning = None
        if not self.path.exists():
            return self
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("root is not an object")
        except (OSError, ValueError) as exc:
            self.load_warning = f"فایل تنظیمات خراب بود و نادیده گرفته شد ({type(exc).__name__})."
            return self
        base = default_config()
        for key, value in loaded.items():
            if key == "settings" and isinstance(value, dict):
                base["settings"].update(value)
            else:
                base[key] = value
        self.data = base
        return self

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    # ---------- group ----------
    @property
    def selected_group(self) -> Optional[Dict[str, Any]]:
        g = self.data.get("selected_group")
        if isinstance(g, dict) and g.get("guid"):
            return g
        return None

    def set_group(self, title: str, guid: str, can_send: bool = True) -> None:
        self.data["selected_group"] = {"title": title, "guid": guid, "can_send": can_send}
        self.save()

    def clear_group(self) -> None:
        self.data["selected_group"] = None
        self.save()

    # ---------- settings ----------
    def get_setting(self, key: str, default: Any = None) -> Any:
        return self.data.get("settings", {}).get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        self.data.setdefault("settings", {})[key] = value
        self.save()

    # ---------- history & duplicate protection ----------
    @property
    def history(self) -> List[Dict[str, Any]]:
        h = self.data.get("scheduled_history")
        return h if isinstance(h, list) else []

    def add_history(self, entry: Dict[str, Any]) -> None:
        hist = self.history
        hist.append(entry)
        self.data["scheduled_history"] = hist[-MAX_HISTORY:]
        self.save()

    def clear_history(self) -> None:
        self.data["scheduled_history"] = []
        self.data["fingerprints"] = {}
        self.save()

    def has_fingerprint(self, fp: str, now: Optional[float] = None) -> bool:
        entry = self.data.get("fingerprints", {}).get(fp)
        if not isinstance(entry, dict):
            return False
        return float(entry.get("when_ts", 0)) > (now if now is not None else time.time())

    def add_fingerprint(self, fp: str, when_ts: float) -> None:
        fps = self.data.setdefault("fingerprints", {})
        now = time.time()
        for key in [k for k, v in fps.items()
                    if not isinstance(v, dict) or float(v.get("when_ts", 0)) < now - FINGERPRINT_TTL]:
            del fps[key]
        fps[fp] = {"when_ts": when_ts, "created": now}
        self.save()
