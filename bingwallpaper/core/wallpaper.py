"""DDE 壁纸与深浅色主题适配层。

只暴露语义化方法，UI 与业务层不直接接触 DBus。
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QObject, Signal, SLOT, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage

from ..models import Monitor

SERVICE = "org.deepin.dde.Appearance1"
PATH = "/org/deepin/dde/Appearance1"
IFACE = "org.deepin.dde.Appearance1"


def _unwrap(value):
    return value.value() if hasattr(value, "value") else value


def _normalize(uri: str) -> str:
    """把 file:// URI 归一成本地路径，便于比较 DDE 回读结果。"""
    text = str(uri or "").strip()
    if text.startswith("file://"):
        text = unquote(text[len("file://") :])
    return text


class WallpaperService(QObject):
    theme_changed = Signal(bool)

    def __init__(self, bus: QDBusConnection | None = None, parent=None):
        super().__init__(parent)
        self._bus = bus or QDBusConnection.sessionBus()
        self._interface = QDBusInterface(SERVICE, PATH, IFACE, self._bus)
        self._dark = self.is_dark()
        self._bus.connect(
            SERVICE,
            PATH,
            IFACE,
            "Changed",
            "ss",
            self,
            SLOT("on_changed(QString,QString)"),
        )

    @property
    def available(self) -> bool:
        return self._interface.isValid()

    def is_dark(self) -> bool:
        if not self._interface.isValid():
            return False
        theme = str(_unwrap(self._interface.property("GtkTheme")) or "")
        return "dark" in theme.lower()

    def poll_theme(self) -> None:
        dark = self.is_dark()
        if dark != self._dark:
            self._dark = dark
            self.theme_changed.emit(dark)

    def apply(self, mapping: dict[str, str]) -> None:
        """mapping: 显示器物理名 -> 图片路径或 file:// URI。"""
        errors: list[str] = []
        for monitor, target in mapping.items():
            uri = target if target.startswith("file://") else Path(target).resolve().as_uri()
            reply = self._interface.call("SetMonitorBackground", monitor, uri)
            if reply.type() == QDBusMessage.ErrorMessage:
                errors.append(f"{monitor}: {reply.errorMessage()}")
        if errors:
            raise RuntimeError("; ".join(errors))

    def mismatched(self, mapping: dict[str, str]) -> list[str]:
        """回读实际壁纸，返回没真正生效的显示器（DDE 可能静默忽略未就绪的屏幕）。"""
        pending: list[str] = []
        for monitor, target in mapping.items():
            reply = self._interface.call(
                "GetCurrentWorkspaceBackgroundForMonitor", monitor
            )
            if reply.type() == QDBusMessage.ErrorMessage or not reply.arguments():
                continue
            actual = _normalize(_unwrap(reply.arguments()[0]))
            if actual and actual != _normalize(target):
                pending.append(monitor)
        return pending

    def capture(self, monitors: list[Monitor]) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for monitor in monitors:
            reply = self._interface.call(
                "GetCurrentWorkspaceBackgroundForMonitor", monitor.name
            )
            if reply.type() != QDBusMessage.ErrorMessage and reply.arguments():
                snapshot[monitor.name] = str(reply.arguments()[0])
        return snapshot

    def restore(self, snapshot: dict[str, str]) -> None:
        """snapshot 的键必须是物理连接名；旧的逻辑名记录会被跳过。"""
        errors: list[str] = []
        for monitor, uri in snapshot.items():
            if not monitor or "&&" in monitor or not uri:
                continue
            reply = self._interface.call("SetMonitorBackground", monitor, uri)
            if reply.type() == QDBusMessage.ErrorMessage:
                errors.append(f"{monitor}: {reply.errorMessage()}")
        if errors:
            raise RuntimeError("; ".join(errors))

    @Slot(str, str)
    def on_changed(self, key, _value) -> None:
        if "theme" in str(key).lower():
            self.poll_theme()
