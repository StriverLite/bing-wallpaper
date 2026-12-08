"""领域模型：显示器与壁纸条目。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Monitor:
    name: str
    width: int
    height: int

    @property
    def valid(self) -> bool:
        return bool(self.name) and self.width > 0 and self.height > 0


@dataclass
class WallpaperItem:
    date: str
    title: str = ""
    copyright: str = ""
    copyrightlink: str = ""
    market: str = "zh-CN"
    bing_date: str = ""
    source: str = ""
    directory: str = ""
    # monitor 名称 -> {"day": 日间图路径, "night": 夜间图路径}
    monitors: dict[str, dict[str, str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "title": self.title,
            "copyright": self.copyright,
            "copyrightlink": self.copyrightlink,
            "market": self.market,
            "bing_date": self.bing_date,
            "source": self.source,
            "directory": self.directory,
            "monitors": self.monitors,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WallpaperItem":
        return cls(
            date=str(data.get("date", "")),
            title=str(data.get("title", "")),
            copyright=str(data.get("copyright", "")),
            copyrightlink=str(data.get("copyrightlink", "")),
            market=str(data.get("market", "zh-CN")),
            bing_date=str(data.get("bing_date", "")),
            source=str(data.get("source", "")),
            directory=str(data.get("directory", "")),
            monitors=dict(data.get("monitors") or {}),
        )

    def primary_file(self, dark: bool = False) -> str:
        """取第一台显示器对应的图片，用于缩略图或兜底。"""
        for files in self.monitors.values():
            path = files.get("night" if dark else "day") or files.get("day", "")
            if path:
                return path
        return self.source
