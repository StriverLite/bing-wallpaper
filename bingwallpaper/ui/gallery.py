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

from ..controller import BingWallpaperController
from ..i18n import tr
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
    return value or tr("status.unknown_date")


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
        self.btn_apply = QPushButton()
        self.btn_delete = QPushButton()
        self.btn_folder = QPushButton()
        self.btn_close = QPushButton()
        self.btn_apply.clicked.connect(self._apply_selected)
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_apply)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        layout.addLayout(row)

        self.retranslate()
        self.controller.item_changed.connect(self._on_item_changed)
        self.refresh()

    def retranslate(self) -> None:
        self.setWindowTitle(tr("gallery.title", app=tr("app.name")))
        self.btn_apply.setText(tr("gallery.apply"))
        self.btn_delete.setText(tr("gallery.delete"))
        self.btn_folder.setText(tr("gallery.folder"))
        self.btn_close.setText(tr("gallery.close"))
        for button in (
            self.btn_apply,
            self.btn_delete,
            self.btn_folder,
            self.btn_close,
        ):
            button.setMinimumWidth(0)
            button.setMinimumWidth(button.sizeHint().width())
        if self.list.count():
            self.refresh()
        else:
            self.status.setText(tr("gallery.empty"))

    def refresh(self) -> None:
        self.list.clear()
        metrics = QFontMetrics(self.list.font())
        items = self.controller.history.items()
        for item in items:
            preview = item.primary_file(dark=False) or item.source
            if not preview or not Path(preview).exists():
                continue
            title = elide(item.title or tr("app.name"), metrics, LABEL_WIDTH)
            entry = QListWidgetItem(
                _thumbnail(preview), f"{_human_date(item.date)} · {title}"
            )
            entry.setData(Qt.UserRole, item.to_dict())
            entry.setToolTip(item.copyright or item.title)
            entry.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(entry)

        count = self.list.count()
        if count:
            self.status.setText(tr("gallery.count", count=count))
        else:
            self.status.setText(tr("gallery.empty"))
        self.btn_apply.setEnabled(count > 0)
        self.btn_delete.setEnabled(count > 0)

    def _on_item_changed(self, _item) -> None:
        if self.isVisible():
            self.refresh()

    def _selected_item(self) -> WallpaperItem | None:
        current = self.list.currentItem()
        if current is None:
            QMessageBox.information(
                self, tr("app.name"), tr("gallery.select")
            )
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
            tr("app.name"),
            tr("gallery.confirm_delete", date=_human_date(item.date)),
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
