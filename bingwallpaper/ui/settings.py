"""设置窗口：固定宽度，所有运行期文本不参与尺寸计算。"""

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
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..constants import APP_NAME, MARKETS
from ..controller import BingWallpaperController
from ..core import autostart
from .icon import app_icon
from .widgets import ElidedLabel

DIALOG_WIDTH = 580
PATH_FIELD_WIDTH = 360


class SettingsDialog(QDialog):
    def __init__(self, controller: BingWallpaperController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle(f"{APP_NAME}设置")
        self.setWindowIcon(app_icon())
        self.setModal(False)
        # 普通窗口类型，Deepin 任务栏才会出现条目，避免被其他窗口盖住后找不到
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowCloseButtonHint
        )

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.chk_auto = QCheckBox("每天自动更换壁纸")
        self.chk_auto.setChecked(bool(controller.config.get("auto_daily", True)))
        form.addRow("自动更新", self.chk_auto)

        self.chk_autostart = QCheckBox("登录系统后自动运行")
        self.chk_autostart.setChecked(autostart.is_enabled())
        form.addRow("开机启动", self.chk_autostart)

        self.chk_all_monitors = QCheckBox("同时应用到所有显示器")
        self.chk_all_monitors.setChecked(bool(controller.config.get("all_monitors", True)))
        form.addRow("多显示器", self.chk_all_monitors)

        self.chk_night = QCheckBox("深色模式时使用夜间版本")
        self.chk_night.setChecked(bool(controller.config.get("night_mode", True)))
        form.addRow("夜间壁纸", self.chk_night)

        self.cmb_market = QComboBox()
        self.cmb_market.setFixedWidth(200)
        for label, code in MARKETS:
            self.cmb_market.addItem(label, code)
        index = self.cmb_market.findData(controller.config.market)
        if index >= 0:
            self.cmb_market.setCurrentIndex(index)
        form.addRow("图片来源地区", self.cmb_market)

        directory_row = QWidget()
        directory_layout = QHBoxLayout(directory_row)
        directory_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_dir = QLineEdit(str(controller.config.save_dir))
        self.edit_dir.setFixedWidth(PATH_FIELD_WIDTH)
        self.edit_dir.setToolTip(str(controller.config.save_dir))
        self.edit_dir.textChanged.connect(self._sync_dir_tooltip)
        browse = QPushButton("浏览…")
        browse.setFixedWidth(88)
        browse.clicked.connect(self._choose_directory)
        directory_layout.addWidget(self.edit_dir)
        directory_layout.addWidget(browse)
        form.addRow("壁纸保存位置", directory_row)

        self.spin_keep = QSpinBox()
        self.spin_keep.setRange(1, 365)
        self.spin_keep.setSuffix(" 张")
        self.spin_keep.setFixedWidth(120)
        self.spin_keep.setValue(controller.config.keep_days)
        form.addRow("保留最近", self.spin_keep)

        self.chk_notify = QCheckBox("更换壁纸时显示通知")
        self.chk_notify.setChecked(bool(controller.config.get("notify", True)))
        form.addRow("通知", self.chk_notify)

        layout.addLayout(form)

        hint = ElidedLabel(
            "壁纸按每台显示器的原生分辨率裁剪；夜间版本由本地生成，不额外下载。"
        )
        hint.setStyleSheet("color: palette(mid);")
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.setFixedWidth(DIALOG_WIDTH)
        layout.activate()
        self.adjustSize()
        self.setFixedHeight(self.height())

    def _sync_dir_tooltip(self, text: str) -> None:
        self.edit_dir.setToolTip(text)

    def _choose_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "选择壁纸保存位置", self.edit_dir.text() or str(Path.home())
        )
        if chosen:
            self.edit_dir.setText(chosen)

    def _on_accept(self) -> None:
        directory_text = self.edit_dir.text().strip()
        if not directory_text:
            QMessageBox.warning(self, APP_NAME, "请填写壁纸保存位置。")
            return
        directory = Path(directory_text).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"无法创建保存目录：{exc}")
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
        }
        self.controller.save_settings(values)
        self.accept()
