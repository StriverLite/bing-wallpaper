"""历史图库：固定网格，标题省略显示，不随文本撑开窗口。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..constants import APP_NAME
from ..controller import BingWallpaperController
from ..models import WallpaperItem
from .icon import app_icon
from .widgets import ElidedLabel, elide

THUMB_WIDTH = 240
THUMB_HEIGHT = 135
GRID_WIDTH = 268
GRID_HEIGHT = 196
LABEL_WIDTH = 250


def _human_date(value: str) -> str:
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return value or "未知日期"


def _thumbnail(path: str) -> QIcon:
    pixmap = QPixmap(path)
    if pixmap.isNull():
        blank = QPixmap(THUMB_WIDTH, THUMB_HEIGHT)
        blank.fill(Qt.darkGray)
        return QIcon(blank)
    scaled = pixmap.scaled(
        THUMB_WIDTH,
        THUMB_HEIGHT,
        Qt.KeepAspectRatioByExpanding,
        Qt.SmoothTransformation,
    )
    left = max(0, (scaled.width() - THUMB_WIDTH) // 2)
    top = max(0, (scaled.height() - THUMB_HEIGHT) // 2)
    return QIcon(scaled.copy(left, top, THUMB_WIDTH, THUMB_HEIGHT))


class GalleryDialog(QDialog):
    def __init__(self, controller: BingWallpaperController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle(f"{APP_NAME}图库")
        self.setWindowIcon(app_icon())
        # 普通窗口类型，Deepin 任务栏才会出现条目
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowCloseButtonHint
        )
        self.setFixedSize(920, 600)

        layout = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(THUMB_WIDTH, THUMB_HEIGHT))
        self.list.setGridSize(QSize(GRID_WIDTH, GRID_HEIGHT))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setSpacing(8)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.itemDoubleClicked.connect(lambda _item: self._apply_selected())
        layout.addWidget(self.list, 1)

        self.status = ElidedLabel("")
        layout.addWidget(self.status)

        row = QHBoxLayout()
        self.btn_apply = QPushButton("应用为壁纸")
        self.btn_delete = QPushButton("删除")
        self.btn_folder = QPushButton("打开文件夹")
        btn_close = QPushButton("关闭")
        for button in (self.btn_apply, self.btn_delete, self.btn_folder, btn_close):
            button.setMinimumWidth(button.sizeHint().width())
        self.btn_apply.clicked.connect(self._apply_selected)
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_folder.clicked.connect(self._open_folder)
        btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_apply)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        row.addWidget(btn_close)
        layout.addLayout(row)

        self.controller.item_changed.connect(self._on_item_changed)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        metrics = QFontMetrics(self.list.font())
        items = self.controller.history.items()
        for item in items:
            preview = item.primary_file(dark=False) or item.source
            if not preview or not Path(preview).exists():
                continue
            title = elide(item.title or "必应壁纸", metrics, LABEL_WIDTH)
            entry = QListWidgetItem(
                _thumbnail(preview), f"{_human_date(item.date)} · {title}"
            )
            entry.setData(Qt.UserRole, item.to_dict())
            entry.setToolTip(item.copyright or item.title)
            entry.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(entry)

        count = self.list.count()
        self.status.setText(f"共 {count} 张壁纸" if count else "暂无历史壁纸，请先更换一次壁纸。")
        self.btn_apply.setEnabled(count > 0)
        self.btn_delete.setEnabled(count > 0)

    def _on_item_changed(self, _item) -> None:
        if self.isVisible():
            self.refresh()

    def _selected_item(self) -> WallpaperItem | None:
        current = self.list.currentItem()
        if current is None:
            QMessageBox.information(self, APP_NAME, "请先选择一张壁纸。")
            return None
        return WallpaperItem.from_dict(current.data(Qt.UserRole))

    def _apply_selected(self) -> None:
        item = self._selected_item()
        if item is not None:
            self.controller.apply_history_item(item)

    def _delete_selected(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            APP_NAME,
            f"确定删除 {_human_date(item.date)} 的壁纸吗？\n对应文件目录也会一并删除。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.controller.delete_history_item(item)
        self.refresh()

    def _open_folder(self) -> None:
        directory = self.controller.config.save_dir
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))
