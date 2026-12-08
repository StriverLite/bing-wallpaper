"""图片处理：按显示器原生分辨率裁剪，并生成夜间版本。

Qt 的 QImage/QPainter 可在工作线程使用；QPixmap 不可跨线程，故这里完全不碰 QPixmap。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from ..i18n import tr
from ..models import Monitor

# 夜色：先整体压暗并偏冷，再叠一层低透明度深蓝，避免纯黑死区
NIGHT_MULTIPLY = QColor(126, 138, 170)
NIGHT_VEIL = QColor(12, 24, 58, 38)
JPEG_QUALITY = 92


class ImageBuilder:
    def __init__(self, source_path: Path):
        self.source_path = Path(source_path)
        self._source = QImage(str(self.source_path))
        if self._source.isNull():
            raise RuntimeError(
                tr("error.image_read", path=self.source_path)
            )

    def build(self, monitor: Monitor, directory: Path, with_night: bool) -> dict[str, str]:
        if not monitor.valid:
            raise RuntimeError(tr("error.invalid_monitor"))
        directory.mkdir(parents=True, exist_ok=True)
        day_image = self._crop_for(monitor)
        day_path = directory / f"{monitor.name}.jpg"
        if not day_image.save(str(day_path), "JPEG", JPEG_QUALITY):
            raise RuntimeError(tr("error.write_day", path=day_path))

        files = {"day": str(day_path)}
        if with_night:
            night_path = directory / f"{monitor.name}_night.jpg"
            night_image = self._night(day_image)
            if not night_image.save(str(night_path), "JPEG", JPEG_QUALITY):
                raise RuntimeError(tr("error.write_night", path=night_path))
            files["night"] = str(night_path)
        return files

    def _crop_for(self, monitor: Monitor) -> QImage:
        width, height = monitor.width, monitor.height
        scaled = self._source.scaled(
            width,
            height,
            Qt.KeepAspectRatioByExpanding,
            Qt.SmoothTransformation,
        )
        left = max(0, (scaled.width() - width) // 2)
        top = max(0, (scaled.height() - height) // 2)
        return scaled.copy(left, top, width, height)

    @staticmethod
    def _night(day_image: QImage) -> QImage:
        night = day_image.convertToFormat(QImage.Format_ARGB32)
        painter = QPainter(night)
        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
        painter.fillRect(night.rect(), NIGHT_MULTIPLY)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.fillRect(night.rect(), NIGHT_VEIL)
        painter.end()
        return night
