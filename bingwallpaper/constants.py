"""必应壁纸 — 全局常量与 XDG 路径。"""

from __future__ import annotations

import os
from pathlib import Path

APP_ID = "com.striverlite.bingwallpaper"
APP_NAME = "必应壁纸"
APP_VERSION = "2.0.0"

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
CONFIG_DIR = CONFIG_HOME / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"
DATA_DIR = DATA_HOME / APP_ID
HISTORY_FILE = DATA_DIR / "history.json"
AUTOSTART_FILE = CONFIG_HOME / "autostart" / f"{APP_ID}.desktop"
LOG_FILE = Path("/tmp") / f"{APP_ID}.log"

MARKETS: tuple[tuple[str, str], ...] = (
    ("中国", "zh-CN"),
    ("美国", "en-US"),
    ("日本", "ja-JP"),
    ("英国", "en-GB"),
    ("德国", "de-DE"),
    ("法国", "fr-FR"),
    ("澳大利亚", "en-AU"),
    ("加拿大", "en-CA"),
    ("印度", "en-IN"),
)
