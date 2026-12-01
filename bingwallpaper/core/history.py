"""历史壁纸仓库：JSON 持久化 + 过期目录清理。"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path
from typing import Any

from ..constants import HISTORY_FILE
from ..models import WallpaperItem

LOCK = threading.RLock()


class HistoryRepository:
    def __init__(self, path: Path = HISTORY_FILE):
        self.path = path

    def load(self) -> dict[str, Any]:
        with LOCK:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("items"), list):
                    data.setdefault("current", "")
                    return data
            except (OSError, ValueError):
                pass
            return {"items": [], "current": ""}

    def save(self, data: dict[str, Any]) -> None:
        with LOCK:
            items = data.get("items", [])
            items.sort(key=lambda item: item.get("date", ""), reverse=True)
            data["items"] = items
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            temporary.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            temporary.replace(self.path)

    def items(self) -> list[WallpaperItem]:
        return [WallpaperItem.from_dict(raw) for raw in self.load()["items"]]

    def current(self) -> WallpaperItem | None:
        data = self.load()
        current = data.get("current")
        for raw in data["items"]:
            if raw.get("date") == current:
                return WallpaperItem.from_dict(raw)
        return None

    def set_current(self, date: str) -> None:
        with LOCK:
            data = self.load()
            data["current"] = date
            self.save(data)

    def upsert(self, item: WallpaperItem, keep_days: int, save_dir: Path) -> None:
        with LOCK:
            data = self.load()
            items = [old for old in data["items"] if old.get("date") != item.date]
            items.append(item.to_dict())
            items.sort(key=lambda raw: raw.get("date", ""), reverse=True)
            keep = max(1, int(keep_days))
            removed = items[keep:]
            data["items"] = items[:keep]
            data["current"] = item.date
            self.save(data)
        for raw in removed:
            self._remove_directory(raw, save_dir)

    def remove(self, date: str, save_dir: Path) -> None:
        with LOCK:
            data = self.load()
            removed = [raw for raw in data["items"] if raw.get("date") == date]
            data["items"] = [raw for raw in data["items"] if raw.get("date") != date]
            if data.get("current") == date:
                data["current"] = data["items"][0]["date"] if data["items"] else ""
            self.save(data)
        for raw in removed:
            self._remove_directory(raw, save_dir)

    @staticmethod
    def _remove_directory(raw: dict[str, Any], save_dir: Path) -> None:
        directory = Path(raw.get("directory", ""))
        try:
            if (
                directory.is_dir()
                and directory.name == str(raw.get("date", ""))
                and directory.parent.resolve() == Path(save_dir).resolve()
            ):
                shutil.rmtree(directory, ignore_errors=True)
        except OSError:
            pass
