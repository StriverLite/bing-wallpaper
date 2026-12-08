"""设置窗口：固定宽度，切换语言后就地更新全部文案。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..constants import MARKETS
from ..controller import BingWallpaperController
from ..core import autostart
from ..i18n import LANGUAGE_OPTIONS, tr
from .icon import app_icon
from .widgets import ElidedLabel

DIALOG_WIDTH = 580
PATH_FIELD_WIDTH = 330


class SettingsDialog(QDialog):
    def __init__(self, controller: BingWallpaperController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowIcon(app_icon())
        self.setModal(False)
        # 普通窗口类型，Deepin 任务栏才会出现条目，避免被其他窗口盖住后找不到
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowCloseButtonHint
        )

        self._labels: dict[str, QLabel] = {}

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_language = QComboBox()
        self.cmb_language.setFixedWidth(200)
        for code, _name in LANGUAGE_OPTIONS:
            self.cmb_language.addItem("", code)
        index = self.cmb_language.findData(
            str(controller.config.get("language", "auto"))
        )
        if index >= 0:
            self.cmb_language.setCurrentIndex(index)
        self._add_row(form, "settings.language_label", self.cmb_language)

        self.chk_auto = QCheckBox()
        self.chk_auto.setChecked(bool(controller.config.get("auto_daily", True)))
        self._add_row(form, "settings.auto_label", self.chk_auto)

        self.chk_autostart = QCheckBox()
        self.chk_autostart.setChecked(autostart.is_enabled())
        self._add_row(form, "settings.autostart_label", self.chk_autostart)

        self.chk_all_monitors = QCheckBox()
        self.chk_all_monitors.setChecked(
            bool(controller.config.get("all_monitors", True))
        )
        self._add_row(form, "settings.monitors_label", self.chk_all_monitors)

        self.chk_night = QCheckBox()
        self.chk_night.setChecked(bool(controller.config.get("night_mode", True)))
        self._add_row(form, "settings.night_label", self.chk_night)

        self.cmb_market = QComboBox()
        self.cmb_market.setFixedWidth(200)
        for _label, code in MARKETS:
            self.cmb_market.addItem("", code)
        index = self.cmb_market.findData(controller.config.market)
        if index >= 0:
            self.cmb_market.setCurrentIndex(index)
        self._add_row(form, "settings.market_label", self.cmb_market)

        directory_row = QWidget()
        directory_layout = QHBoxLayout(directory_row)
        directory_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_dir = QLineEdit(str(controller.config.save_dir))
        self.edit_dir.setFixedWidth(PATH_FIELD_WIDTH)
        self.edit_dir.setToolTip(str(controller.config.save_dir))
        self.edit_dir.textChanged.connect(self._sync_dir_tooltip)
        self.btn_browse = QPushButton()
        self.btn_browse.setFixedWidth(88)
        self.btn_browse.clicked.connect(self._choose_directory)
        directory_layout.addWidget(self.edit_dir)
        directory_layout.addWidget(self.btn_browse)
        self._add_row(form, "settings.dir_label", directory_row)

        self.spin_keep = QSpinBox()
        self.spin_keep.setRange(1, 365)
        self.spin_keep.setFixedWidth(120)
        self.spin_keep.setValue(controller.config.keep_days)
        self._add_row(form, "settings.keep_label", self.spin_keep)

        self.chk_notify = QCheckBox()
        self.chk_notify.setChecked(bool(controller.config.get("notify", True)))
        self._add_row(form, "settings.notify_label", self.chk_notify)

        layout.addLayout(form)

        self.language_hint = ElidedLabel("")
        self.language_hint.setStyleSheet("color: palette(mid);")
        layout.addWidget(self.language_hint)

        self.hint = ElidedLabel("")
        self.hint.setStyleSheet("color: palette(mid);")
        layout.addWidget(self.hint)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        self.buttons.accepted.connect(self._on_accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.retranslate()
        self._apply_size()

    def _add_row(self, form: QFormLayout, key: str, widget: QWidget) -> None:
        label = QLabel()
        label.setBuddy(widget)
        self._labels[key] = label
        form.addRow(label, widget)

    def retranslate(self) -> None:
        self.setWindowTitle(tr("settings.title", app=tr("app.name")))
        for key, label in self._labels.items():
            label.setText(tr(key))
        self.chk_auto.setText(tr("settings.auto_daily"))
        self.chk_autostart.setText(tr("settings.autostart"))
        self.chk_all_monitors.setText(tr("settings.all_monitors"))
        self.chk_night.setText(tr("settings.night"))
        self.chk_notify.setText(tr("settings.notify"))
        self.btn_browse.setText(tr("settings.browse"))
        self.spin_keep.setSuffix(tr("settings.keep_suffix"))
        for index, (key, _code) in enumerate(MARKETS):
            self.cmb_market.setItemText(index, tr(key))
        for index, (code, name) in enumerate(LANGUAGE_OPTIONS):
            self.cmb_language.setItemText(
                index, tr("settings.language_auto") if code == "auto" else name
            )
        self.language_hint.setText(tr("settings.language_hint"))
        self.hint.setText(tr("settings.hint"))
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("settings.ok"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("settings.cancel"))
        if self.isVisible():
            self._apply_size()

    def _apply_size(self) -> None:
        self.setFixedWidth(DIALOG_WIDTH)
        self.layout().activate()
        self.adjustSize()
        self.setFixedHeight(self.height())

    def _sync_dir_tooltip(self, text: str) -> None:
        self.edit_dir.setToolTip(text)

    def _choose_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            tr("settings.choose_dir"),
            self.edit_dir.text() or str(Path.home()),
        )
        if chosen:
            self.edit_dir.setText(chosen)

    def _on_accept(self) -> None:
        directory_text = self.edit_dir.text().strip()
        if not directory_text:
            QMessageBox.warning(
                self, tr("app.name"), tr("error.empty_save_dir")
            )
            return
        directory = Path(directory_text).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(
                self, tr("app.name"), tr("error.create_dir", error=exc)
            )
            return

        values = {
            "auto_daily": self.chk_auto.isChecked(),
            "autostart": self.chk_autostart.isChecked(),
            "all_monitors": self.chk_all_monitors.isChecked(),
            "night_mode": self.chk_night.isChecked(),
            "market": self.cmb_market.currentData(),
            "save_dir": str(directory.resolve()),
            "keep_days": self.spin_keep.value(),
            "notify": self.chk_notify.isChecked(),
            "language": self.cmb_language.currentData(),
        }
        self.controller.save_settings(values)
        self.accept()
