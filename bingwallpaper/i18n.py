"""轻量语言包：locale/<语言>.json 扁平键值，方便开源后直接新增翻译。

默认跟随系统语言；设置里可指定。缺少的键按 英文 -> 中文 -> 键名 回退。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QLocale

LOCALE_DIRS = (
    Path(__file__).with_name("locale"),
    Path(__file__).resolve().parent.parent / "locale",
    # Nuitka 编译后 __file__ 为相对路径，以可执行文件所在目录兜底
    Path(sys.argv[0]).resolve().parent / "locale",
)
SOURCE_LANGUAGE = "zh_CN"
FALLBACK_LANGUAGE = "en_US"

# (配置值, 语言自称)；配置值 auto 表示跟随系统
LANGUAGE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("auto", "auto"),
    ("zh_CN", "简体中文"),
    ("en_US", "English"),
    ("ja_JP", "日本語"),
    ("de_DE", "Deutsch"),
    ("fr_FR", "Français"),
    ("es_ES", "Español"),
)

_CATALOGS: dict[str, dict[str, str]] = {}


def _load_catalogs() -> None:
    if _CATALOGS:
        return
    for directory in LOCALE_DIRS:
        for path in sorted(directory.glob("*.json")):
            if path.stem in _CATALOGS:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                _CATALOGS[path.stem] = {
                    str(key): str(value) for key, value in data.items()
                }


def available_languages() -> tuple[str, ...]:
    _load_catalogs()
    return tuple(_CATALOGS)


def resolve(language: str) -> str:
    """把 auto 或任意语言标记解析成本包实际提供的语言。"""
    _load_catalogs()
    candidate = (language or "auto").strip()
    if candidate != "auto":
        normalized = candidate.replace("-", "_")
        if normalized in _CATALOGS:
            return normalized
        prefix = normalized.split("_")[0].lower()
        for code in _CATALOGS:
            if code.split("_")[0].lower() == prefix:
                return code
    system = QLocale.system().name().replace("-", "_")
    if system in _CATALOGS:
        return system
    prefix = system.split("_")[0].lower()
    for code in _CATALOGS:
        if code.split("_")[0].lower() == prefix:
            return code
    return FALLBACK_LANGUAGE if FALLBACK_LANGUAGE in _CATALOGS else SOURCE_LANGUAGE


_current = SOURCE_LANGUAGE


def load(language: str) -> str:
    global _current
    _current = resolve(language)
    return _current


def current() -> str:
    return _current


def tr(key: str, **kwargs) -> str:
    _load_catalogs()
    text = _CATALOGS.get(_current, {}).get(key)
    if text is None:
        text = _CATALOGS.get(FALLBACK_LANGUAGE, {}).get(key)
    if text is None:
        text = _CATALOGS.get(SOURCE_LANGUAGE, {}).get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text
