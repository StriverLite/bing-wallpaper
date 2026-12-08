"""托盘控制：把 SNI 菜单事件转成业务意图，不包含业务逻辑。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics

from ..controller import BingWallpaperController
from ..core import autostart
from ..i18n import tr
from .sni import (
    ITEM_AUTOSTART,
    ITEM_CHANGE,
    ITEM_GALLERY,
    ITEM_NEXT,
    ITEM_PREV,
    ITEM_QUIT,
    ITEM_RESTORE,
    ITEM_SETTINGS,
    MenuModel,
    SniBridge,
    SniTray,
)

TITLE_MAX_WIDTH = 300


class TrayController(QObject):
    change_requested = Signal()
    navigate_requested = Signal(int)
    gallery_requested = Signal()
    settings_requested = Signal()
    restore_requested = Signal()
    quit_requested = Signal()
    autostart_requested = Signal(bool)

    def __init__(self, controller: BingWallpaperController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self._autostart_checked = autostart.is_enabled()

        self.model = MenuModel()
        self.bridge = SniBridge()
        self.sni = SniTray(self.model, self.bridge)

        self.model.update(
            autostart=self._autostart_checked,
            can_previous=controller.can_previous,
            can_next=controller.can_next,
            has_original=bool(controller.config.get("original_wallpapers")),
        )

        self.bridge.menu_event.connect(self._on_menu_event)
        self.bridge.activated.connect(lambda: self.gallery_requested.emit())
        controller.busy_changed.connect(self.set_busy)
        controller.status_changed.connect(self.update_status)
        controller.navigation_changed.connect(self.set_navigation)

        self.sni.start()

    def show(self) -> None:
        # SNI 由 dde-shell 托管，无需显式显示
        return None

    def hide(self) -> None:
        self.sni.stop()

    def update_status(self, status: str) -> None:
        metrics = QFontMetrics(QFont())
        text = status or tr("app.name")
        # 固定像素宽度省略，避免菜单宽度随标题长度变化
        elided = metrics.elidedText(text, Qt.ElideRight, TITLE_MAX_WIDTH)
        self.model.update(
            status=elided,
            can_previous=self.controller.can_previous,
            can_next=self.controller.can_next,
            has_original=bool(self.controller.config.get("original_wallpapers")),
        )
        self.sni.notify_layout_changed()

    def retranslate(self) -> None:
        """语言切换后刷新菜单文案与 SNI 标题/提示。"""
        self.model.invalidate()
        self.sni.notify_metadata_changed()
        self.sni.notify_layout_changed()

    def set_navigation(self, can_previous: bool, can_next: bool) -> None:
        self.model.update(can_previous=can_previous, can_next=can_next)
        self.sni.notify_layout_changed()

    def set_busy(self, busy: bool) -> None:
        self.model.update(busy=busy)
        self.sni.notify_layout_changed()

    def set_autostart_checked(self, checked: bool) -> None:
        self._autostart_checked = checked
        self.model.update(autostart=checked)
        self.sni.notify_layout_changed()

    def notify(self, message: str, warning: bool = False) -> None:
        if not warning and not self.controller.config.get("notify", True):
            return
        self.sni.notify(tr("app.name"), message)

    def _on_menu_event(self, item_id: int, event: str) -> None:
        if event != "clicked":
            return
        if item_id == ITEM_CHANGE:
            self.change_requested.emit()
        elif item_id == ITEM_PREV:
            self.navigate_requested.emit(1)
        elif item_id == ITEM_NEXT:
            self.navigate_requested.emit(-1)
        elif item_id == ITEM_GALLERY:
            self.gallery_requested.emit()
        elif item_id == ITEM_RESTORE:
            self.restore_requested.emit()
        elif item_id == ITEM_AUTOSTART:
            self.autostart_requested.emit(not self._autostart_checked)
        elif item_id == ITEM_SETTINGS:
            self.settings_requested.emit()
        elif item_id == ITEM_QUIT:
            self.quit_requested.emit()
