"""显示器枚举：优先解析 xrandr，保证拿到物理连接名与原生分辨率。

不使用 Display1 的 Monitors 属性：PySide6 没有 QList<QDBusObjectPath> 的转换器。
"""

from __future__ import annotations

import re
import shutil
import subprocess

from ..models import Monitor

_GEOMETRY = re.compile(r"^(\d+)(?:/\d+)?x(\d+)(?:/\d+)?")


class MonitorService:
    def __init__(self):
        pass

    def list_enabled(self) -> list[Monitor]:
        monitors, _primary = self._detect()
        if monitors:
            return monitors
        return self._from_qt_screens()

    def primary_name(self) -> str:
        monitors, primary = self._detect()
        if primary:
            return primary
        if monitors:
            return monitors[0].name
        screens = self._from_qt_screens()
        return screens[0].name if screens else ""

    def _detect(self) -> tuple[list[Monitor], str]:
        return self._from_xrandr()

    @staticmethod
    def _from_xrandr() -> tuple[list[Monitor], str]:
        if shutil.which("xrandr") is None:
            return [], ""
        try:
            output = subprocess.run(
                ["xrandr", "--listmonitors"],
                capture_output=True,
                text=True,
                timeout=3,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return [], ""
        monitors: list[Monitor] = []
        primary = ""
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 4:
                continue
            flags, geometry, name = parts[1], parts[2], parts[-1]
            match = _GEOMETRY.match(geometry)
            if not match:
                continue
            monitors.append(
                Monitor(
                    name=name,
                    width=int(match.group(1)),
                    height=int(match.group(2)),
                )
            )
            if "*" in flags:
                primary = name
        return monitors, primary

    @staticmethod
    def _from_qt_screens() -> list[Monitor]:
        try:
            from PySide6.QtGui import QGuiApplication

            return [
                Monitor(
                    name=screen.name(),
                    width=screen.geometry().width(),
                    height=screen.geometry().height(),
                )
                for screen in QGuiApplication.screens()
            ]
        except Exception:
            return []
