"""XDG 登录自启项：仅在用户显式开启时写入。"""

from __future__ import annotations

import sys
from pathlib import Path

from ..constants import APP_ID, AUTOSTART_FILE
from ..i18n import tr


def is_enabled() -> bool:
    return AUTOSTART_FILE.is_file()


def _launch_command() -> str:
    entry = Path(sys.argv[0]).resolve()
    if entry.suffix == ".py" or entry.name.startswith("python"):
        return f'"{sys.executable}" "{entry}" --autostart'
    return f'"{entry}" --autostart'


def enable() -> None:
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={tr('app.name')}\n"
        f"Comment={tr('app.comment')}\n"
        f"Exec={_launch_command()}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        f"X-Deepin-AppID={APP_ID}\n"
    )
    temporary = AUTOSTART_FILE.with_suffix(".desktop.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(AUTOSTART_FILE)


def disable() -> None:
    try:
        AUTOSTART_FILE.unlink()
    except OSError:
        pass


def set_enabled(enabled: bool) -> None:
    if enabled:
        enable()
    else:
        disable()
