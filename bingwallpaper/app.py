"""应用装配与进程入口。"""

from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import QLibraryInfo, Qt, QTimer, QTranslator
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import i18n
from .config import Config
from .constants import APP_ID, APP_NAME, APP_VERSION, LOG_FILE
from .controller import BingWallpaperController
from .core import autostart
from .core.history import HistoryRepository
from .core.monitors import MonitorService
from .core.wallpaper import WallpaperService
from .i18n import tr
from .ui.gallery import GalleryDialog
from .ui.icon import app_icon
from .ui.settings import SettingsDialog
from .ui.theme import apply_theme
from .ui.tray import TrayController


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def _instance_name() -> str:
    return f"{APP_ID}-{os.getuid()}"


def _notify_running_instance(name: str, message: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(300):
        return False
    socket.write(message.encode("utf-8"))
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


class Application:
    def __init__(self, qt_app: QApplication, config: Config):
        self.qt_app = qt_app
        self.config = config
        self.history = HistoryRepository()
        self.monitors = MonitorService()
        self.wallpaper = WallpaperService()
        self.controller = BingWallpaperController(
            self.config, self.monitors, self.wallpaper, self.history
        )
        apply_theme(qt_app, self.wallpaper.is_dark())
        self.wallpaper.theme_changed.connect(
            lambda dark: apply_theme(self.qt_app, dark)
        )
        self.tray = TrayController(self.controller)
        self.settings_dialog: SettingsDialog | None = None
        self.gallery_dialog: GalleryDialog | None = None

        self.tray.change_requested.connect(self.controller.change_now)
        self.tray.navigate_requested.connect(self.controller.navigate)
        self.tray.gallery_requested.connect(self.open_gallery)
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.restore_requested.connect(self.controller.restore_original)
        self.tray.autostart_requested.connect(self._set_autostart)
        self.tray.quit_requested.connect(self.quit)
        self.controller.notify_requested.connect(self.tray.notify)

        self.tray.set_autostart_checked(autostart.is_enabled())
        self.tray.update_status(self._status_text())
        self.tray.show()

        self.server = QLocalServer(qt_app)
        server_name = _instance_name()
        QLocalServer.removeServer(server_name)
        self.server.listen(server_name)
        self.server.newConnection.connect(self._on_new_connection)

        QTimer.singleShot(0, self._start)

    def _set_autostart(self, enabled: bool) -> None:
        self.controller.set_autostart(enabled)
        self.tray.set_autostart_checked(enabled)

    def _start(self) -> None:
        try:
            self.controller.start(auto="--no-auto" not in sys.argv)
        except Exception:
            logging.getLogger(APP_ID).exception("启动检查失败")

    def _status_text(self) -> str:
        item = self.controller.current
        if item is None:
            return tr("status.none")
        title = item.title or tr("status.today")
        date = item.date
        date_text = f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else date
        return f"{date_text} · {title}"

    def _on_new_connection(self) -> None:
        while self.server.hasPendingConnections():
            connection = self.server.nextPendingConnection()
            connection.waitForReadyRead(200)
            payload = bytes(connection.readAll())
            if b"gallery" in payload:
                self.open_gallery()
            else:
                self.open_settings()
            connection.disconnectFromServer()

    def open_settings(self) -> None:
        if self.settings_dialog is not None and self.settings_dialog.isVisible():
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(self.controller)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.accepted.connect(self._on_settings_accepted)
        dialog.destroyed.connect(lambda: setattr(self, "settings_dialog", None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.settings_dialog = dialog

    def _on_settings_accepted(self) -> None:
        self.tray.set_autostart_checked(autostart.is_enabled())
        self._apply_language()

    def _apply_language(self) -> None:
        """语言变更后立即刷新所有已存在的界面与托盘文案。"""
        before = i18n.current()
        after = i18n.load(str(self.config.get("language", "auto")))
        if after == before:
            return
        self.qt_app.setApplicationDisplayName(tr("app.name"))
        self.tray.retranslate()
        self.tray.update_status(self._status_text())
        if self.settings_dialog is not None:
            self.settings_dialog.retranslate()
        if self.gallery_dialog is not None:
            self.gallery_dialog.retranslate()

    def open_gallery(self) -> None:
        if self.gallery_dialog is not None and self.gallery_dialog.isVisible():
            self.gallery_dialog.refresh()
            self.gallery_dialog.raise_()
            self.gallery_dialog.activateWindow()
            return
        dialog = GalleryDialog(self.controller)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.destroyed.connect(lambda: setattr(self, "gallery_dialog", None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.gallery_dialog = dialog

    def quit(self) -> None:
        self.tray.hide()
        self.controller.shutdown()
        self.qt_app.quit()


def main() -> int:
    _configure_logging()
    config = Config()
    i18n.load(str(config.get("language", "auto")))
    logging.getLogger(APP_ID).info("启动 %s %s", APP_NAME, APP_VERSION)

    application = QApplication(sys.argv)
    application.setApplicationName(APP_ID)
    application.setApplicationDisplayName(tr("app.name"))
    application.setApplicationVersion(APP_VERSION)
    application.setDesktopFileName(APP_ID)
    application.setWindowIcon(app_icon())
    application.setQuitOnLastWindowClosed(False)

    translators = []
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for name in (
        f"qtbase_{i18n.current()}",
        f"qt_{i18n.current()}",
    ):
        translator = QTranslator(application)
        if translator.load(name, translations_path):
            application.installTranslator(translator)
            translators.append(translator)
    application._translators = translators

    message = "gallery" if "--gallery" in sys.argv else "settings"
    if _notify_running_instance(_instance_name(), message):
        return 0

    app = Application(application, config)
    application._bing_wallpaper = app  # 防止被回收
    return application.exec_()


if __name__ == "__main__":
    sys.exit(main())
