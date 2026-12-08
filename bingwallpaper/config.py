"""配置读写：只依赖标准库，便于独立测试。"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from .constants import CONFIG_FILE, CONFIG_HOME

LOCK = threading.RLock()


def _pictures_dir() -> Path:
    """按 XDG 用户目录配置解析图片目录。"""
    user_dirs = CONFIG_HOME / "user-dirs.dirs"
    try:
        for line in user_dirs.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("XDG_PICTURES_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                value = value.replace("$HOME", str(Path.home()))
                return Path(value)
    except OSError:
        pass
    return Path.home() / "Pictures"


def default_config() -> dict[str, Any]:
    return {
        "market": "zh-CN",
        "language": "auto",
        "auto_daily": True,
        "all_monitors": True,
        "night_mode": True,
        "save_dir": str(_pictures_dir() / "BingWallpaper"),
        "keep_days": 30,
        "notify": True,
        "last_check_date": "",
        "last_api_date": "",
        "last_applied_date": "",
        "last_bing_date": "",
        "manual_hold_date": "",
        "pending_daily_refresh": "",
        "original_wallpapers": "",
        "archive_dates": "",
        "active": False,
    }


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class Config:
    def __init__(self, path: Path = CONFIG_FILE):
        self.path = path
        self.data = default_config()
        self.load()

    def load(self) -> None:
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except (OSError, ValueError):
            pass
        self.data["save_dir"] = str(Path(self.data["save_dir"]).expanduser())

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def update(self, values: dict[str, Any]) -> None:
        self.data.update(values)

    def save(self) -> None:
        with LOCK:
            _atomic_write(self.path, json.dumps(self.data, ensure_ascii=False, indent=2))

    @property
    def save_dir(self) -> Path:
        return Path(self.data["save_dir"])

    @property
    def market(self) -> str:
        return str(self.data.get("market", "zh-CN"))

    @property
    def keep_days(self) -> int:
        return max(1, int(self.data.get("keep_days", 30)))

    def ensure_save_dir(self) -> Path:
        directory = self.save_dir
        directory.mkdir(parents=True, exist_ok=True)
        return directory


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
