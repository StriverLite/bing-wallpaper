"""StatusNotifierItem 托盘后端。

Qt6 的 QSystemTrayIcon 在 X11 下不注册 SNI，dde-shell 不会显示；
这里用 dbus-next 直接实现 SNI + DBusMenu，完全符合 Deepin 托盘的托管方式。
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from typing import Any

from dbus_next import PropertyAccess, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, dbus_property, method, signal
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ..constants import APP_ID
from ..i18n import tr
from .icon import app_icon

LOGGER = logging.getLogger(APP_ID)

ITEM_TITLE = 1
ITEM_CHANGE = 3
ITEM_PREV = 4
ITEM_NEXT = 5
ITEM_GALLERY = 6
ITEM_RESTORE = 7
ITEM_AUTOSTART = 9
ITEM_SETTINGS = 10
ITEM_QUIT = 12


def _icon_pixmap() -> list[list[Any]]:
    """SNI IconPixmap 要求 ARGB32 网络字节序。"""
    pixmap = app_icon().pixmap(64, 64)
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    payload = bytearray()
    for y in range(height):
        for x in range(width):
            color = image.pixelColor(x, y)
            payload.extend(
                (color.alpha(), color.red(), color.green(), color.blue())
            )
    return [[width, height, bytes(payload)]]


class MenuModel:
    """菜单状态的线程安全快照，主线程写、DBus 线程读。"""

    def __init__(self):
        self._lock = threading.RLock()
        self._revision = 1
        self._status = tr("tray.loading")
        self._busy = False
        self._autostart = False
        self._can_previous = False
        self._can_next = False
        self._has_original = False

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def invalidate(self) -> None:
        """文案整体变化（如切换语言）时强制刷新布局。"""
        with self._lock:
            self._revision += 1

    def update(
        self,
        *,
        status: str | None = None,
        busy: bool | None = None,
        autostart: bool | None = None,
        can_previous: bool | None = None,
        can_next: bool | None = None,
        has_original: bool | None = None,
    ) -> bool:
        with self._lock:
            changed = False
            for name, value in (
                ("_status", status),
                ("_busy", busy),
                ("_autostart", autostart),
                ("_can_previous", can_previous),
                ("_can_next", can_next),
                ("_has_original", has_original),
            ):
                if value is not None and getattr(self, name) != value:
                    setattr(self, name, value)
                    changed = True
            if changed:
                self._revision += 1
            return changed

    def snapshot(self) -> tuple[int, list[Any]]:
        with self._lock:
            children = [
                self._item(ITEM_TITLE, label=self._status, enabled=False),
                self._separator(2),
                self._item(ITEM_CHANGE, label=tr("tray.change"), enabled=not self._busy),
                self._item(
                    ITEM_PREV,
                    label=tr("tray.prev"),
                    enabled=self._can_previous and not self._busy,
                ),
                self._item(
                    ITEM_NEXT,
                    label=tr("tray.next"),
                    enabled=self._can_next and not self._busy,
                ),
                self._item(ITEM_GALLERY, label=tr("tray.gallery"), enabled=True),
                self._item(
                    ITEM_RESTORE,
                    label=tr("tray.restore"),
                    enabled=self._has_original and not self._busy,
                ),
                self._separator(8),
                self._item(
                    ITEM_AUTOSTART,
                    label=tr("tray.autostart"),
                    enabled=True,
                    toggle=self._autostart,
                ),
                self._item(ITEM_SETTINGS, label=tr("tray.settings"), enabled=True),
                self._separator(11),
                self._item(ITEM_QUIT, label=tr("tray.quit"), enabled=True),
            ]
            return self._revision, self._node(
                0, {"children-display": Variant("s", "submenu")}, children
            )

    @staticmethod
    def _node(item_id: int, props: dict[str, Variant], children: list[list[Any]]):
        return [
            item_id,
            props,
            [Variant("(ia{sv}av)", child) for child in children],
        ]

    def _item(
        self,
        item_id: int,
        *,
        label: str,
        enabled: bool,
        toggle: bool | None = None,
    ) -> list[Any]:
        props = {
            "label": Variant("s", label),
            "enabled": Variant("b", enabled),
            "visible": Variant("b", True),
        }
        if toggle is not None:
            props["toggle-type"] = Variant("s", "checkmark")
            props["toggle-state"] = Variant("i", 1 if toggle else 0)
        return self._node(item_id, props, [])

    def _separator(self, item_id: int) -> list[Any]:
        return self._node(
            item_id,
            {"type": Variant("s", "separator"), "visible": Variant("b", True)},
            [],
        )


class SniBridge(QObject):
    menu_event = Signal(int, str)
    activated = Signal()


class SniInterface(ServiceInterface):
    def __init__(self, model: MenuModel, bridge: SniBridge):
        super().__init__("org.kde.StatusNotifierItem")
        self._model = model
        self._bridge = bridge
        self._icon = _icon_pixmap()

    @dbus_property(access=PropertyAccess.READ)
    def Category(self) -> "s":
        return "ApplicationStatus"

    @dbus_property(access=PropertyAccess.READ)
    def Id(self) -> "s":
        return APP_ID

    @dbus_property(access=PropertyAccess.READ)
    def Title(self) -> "s":
        return tr("app.name")

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s":
        return "Active"

    @dbus_property(access=PropertyAccess.READ)
    def WindowId(self) -> "i":
        return 0

    @dbus_property(access=PropertyAccess.READ)
    def IconName(self) -> "s":
        return APP_ID

    @dbus_property(access=PropertyAccess.READ)
    def IconThemePath(self) -> "as":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def IconPixmap(self) -> "a(iiay)":
        return self._icon

    @dbus_property(access=PropertyAccess.READ)
    def OverlayIconName(self) -> "s":
        return ""

    @dbus_property(access=PropertyAccess.READ)
    def OverlayIconPixmap(self) -> "a(iiay)":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def AttentionIconName(self) -> "s":
        return ""

    @dbus_property(access=PropertyAccess.READ)
    def AttentionIconPixmap(self) -> "a(iiay)":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def AttentionMovieName(self) -> "s":
        return ""

    @dbus_property(access=PropertyAccess.READ)
    def ToolTip(self) -> "(sa(iiay)ss)":
        return ["", [], tr("app.name"), self._model.status]

    @dbus_property(access=PropertyAccess.READ)
    def ItemIsMenu(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Menu(self) -> "o":
        return "/MenuBar"

    @method()
    def Activate(self, x: "i", y: "i"):
        self._bridge.activated.emit()

    @method()
    def SecondaryActivate(self, x: "i", y: "i"):
        self._bridge.activated.emit()

    @method()
    def ContextMenu(self, x: "i", y: "i"):
        return None

    @method()
    def Scroll(self, delta: "i", orientation: "s"):
        return None

    @signal()
    def NewTitle(self) -> "s":
        return tr("app.name")

    @signal()
    def NewIcon(self) -> "":
        return None

    @signal()
    def NewToolTip(self) -> "":
        return None

    @signal()
    def NewStatus(self, status: "s") -> "s":
        return status


class DBusMenuInterface(ServiceInterface):
    def __init__(self, model: MenuModel, bridge: SniBridge):
        super().__init__("com.canonical.dbusmenu")
        self._model = model
        self._bridge = bridge

    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> "u":
        return 3

    @dbus_property(access=PropertyAccess.READ)
    def TextDirection(self) -> "s":
        return "ltr"

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s":
        return "normal"

    @dbus_property(access=PropertyAccess.READ)
    def IconThemePath(self) -> "as":
        return []

    @method()
    def GetLayout(self, parent_id: "i", recursion_depth: "i", names: "as") -> "u(ia{sv}av)":
        revision, root = self._model.snapshot()
        return [revision, root]

    @method()
    def GetGroupProperties(self, ids: "ai", names: "as") -> "a(ia{sv})":
        _revision, root = self._model.snapshot()
        wanted = set(int(value) for value in ids) if ids else None
        result: list[Any] = []
        stack = [root]
        while stack:
            node = stack.pop()
            item_id, props, children = node
            if wanted is None or int(item_id) in wanted:
                result.append([int(item_id), props])
            stack.extend(child.value for child in children)
        return result

    @method()
    def GetProperty(self, item_id: "i", name: "s") -> "v":
        _revision, root = self._model.snapshot()
        stack = [root]
        while stack:
            node = stack.pop()
            current_id, props, children = node
            if int(current_id) == int(item_id) and name in props:
                return props[name]
            stack.extend(child.value for child in children)
        return Variant("s", "")

    @method()
    def Event(self, item_id: "i", event_id: "s", data: "v", timestamp: "u"):
        self._bridge.menu_event.emit(int(item_id), str(event_id))

    @method()
    def AboutToShow(self, item_id: "i") -> "b":
        return False

    @method()
    def AboutToShowGroup(self, ids: "ai") -> "(aiai)":
        return [[], []]

    @signal()
    def LayoutUpdated(self, revision: "u", parent: "i") -> "ui":
        return [revision, parent]

    @signal()
    def ItemsPropertiesUpdated(self, updated: "a(ia{sv})", removed: "a(ias)") -> "a(ia{sv})a(ias)":
        return [updated, removed]


class SniTray:
    """在独立线程运行 asyncio + D-Bus，主线程仅通过信号交互。"""

    def __init__(self, model: MenuModel, bridge: SniBridge):
        self._model = model
        self._bridge = bridge
        self._loop: asyncio.AbstractEventLoop | None = None
        self._bus: MessageBus | None = None
        self._menu_interface: DBusMenuInterface | None = None
        self._sni_interface: SniInterface | None = None
        self._thread = threading.Thread(target=self._thread_main, daemon=True)
        self._service_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)

    def notify_layout_changed(self) -> None:
        loop = self._loop
        if loop is None:
            return

        def emit() -> None:
            if self._menu_interface is not None:
                self._menu_interface.LayoutUpdated(self._model.revision, 0)

        loop.call_soon_threadsafe(emit)

    def notify_metadata_changed(self) -> None:
        """语言切换后刷新 SNI 标题与工具提示。"""
        loop = self._loop
        if loop is None:
            return

        def emit() -> None:
            sni = self._sni_interface
            if sni is not None:
                sni.NewTitle(tr("app.name"))
                sni.NewToolTip()

        loop.call_soon_threadsafe(emit)

    def notify(self, summary: str, body: str, timeout: int = 6000) -> None:
        loop = self._loop
        bus = self._bus
        if loop is None or bus is None:
            return

        def schedule() -> None:
            asyncio.ensure_future(
                self._send_notification(bus, summary, body, timeout)
            )

        loop.call_soon_threadsafe(schedule)

    @staticmethod
    async def _send_notification(
        bus: MessageBus, summary: str, body: str, timeout: int
    ) -> None:
        try:
            introspection = await bus.introspect(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
            )
            proxy = bus.get_proxy_object(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                introspection,
            )
            notifications = proxy.get_interface("org.freedesktop.Notifications")
            await notifications.call_notify(
                tr("app.name"), 0, "", summary, body, [], {}, timeout
            )
        except Exception:
            LOGGER.exception("发送通知失败")

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._setup())
            loop.run_forever()
        except Exception:
            LOGGER.exception("SNI 托盘启动失败")
        finally:
            loop.close()

    async def _setup(self) -> None:
        self._loop = asyncio.get_running_loop()
        bus = await MessageBus().connect()
        self._bus = bus
        sni = SniInterface(self._model, self._bridge)
        menu = DBusMenuInterface(self._model, self._bridge)
        self._sni_interface = sni
        self._menu_interface = menu
        bus.export("/StatusNotifierItem", sni)
        bus.export("/MenuBar", menu)
        await bus.request_name(self._service_name)

        try:
            introspection = await bus.introspect(
                "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher"
            )
            proxy = bus.get_proxy_object(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                introspection,
            )
            watcher = proxy.get_interface("org.kde.StatusNotifierWatcher")
            await watcher.call_register_status_notifier_item(self._service_name)
            LOGGER.info("SNI 托盘已注册: %s", self._service_name)
        except Exception:
            LOGGER.exception("注册 StatusNotifierItem 失败")
