"""运行时绘制应用图标，避免依赖外部资源路径。

与 assets/bing-wallpaper.svg 保持同一造型：圆角底板 + 照片卡片 + 山景。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

_ICON: QIcon | None = None


def app_icon() -> QIcon:
    global _ICON
    if _ICON is None:
        _ICON = QIcon(_render(256))
    return _ICON


def _render(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 256.0, size / 256.0)

    base = QLinearGradient(48, 20, 215, 236)
    base.setColorAt(0.0, QColor("#46A2FF"))
    base.setColorAt(0.55, QColor("#1276E8"))
    base.setColorAt(1.0, QColor("#0A4AA8"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(base))
    painter.drawRoundedRect(QRectF(8, 8, 240, 240), 60, 60)

    gloss = QRadialGradient(QPointF(75, 42), 160)
    gloss.setColorAt(0.0, QColor(255, 255, 255, 76))
    gloss.setColorAt(0.55, QColor(255, 255, 255, 15))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(QBrush(gloss))
    painter.drawRoundedRect(QRectF(8, 8, 240, 240), 60, 60)

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QColor(255, 255, 255, 51))
    painter.drawRoundedRect(QRectF(9, 9, 238, 238), 59, 59)

    card = QRectF(52, 66, 152, 124)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(4, 41, 90, 90))
    painter.drawRoundedRect(card.translated(0, 6), 14, 14)

    path = QPainterPath()
    path.addRoundedRect(card, 14, 14)
    painter.save()
    painter.setClipPath(path)

    sky = QLinearGradient(128, 66, 128, 165)
    sky.setColorAt(0.0, QColor("#8CCBFF"))
    sky.setColorAt(0.52, QColor("#CFE9FF"))
    sky.setColorAt(1.0, QColor("#FFE3B8"))
    painter.setBrush(QBrush(sky))
    painter.drawRect(card)

    glow = QRadialGradient(QPointF(176, 104), 26)
    glow.setColorAt(0.0, QColor(255, 224, 138, 140))
    glow.setColorAt(0.55, QColor(255, 212, 106, 51))
    glow.setColorAt(1.0, QColor(255, 212, 106, 0))
    painter.setBrush(QBrush(glow))
    painter.drawEllipse(QPointF(176, 104), 26, 26)

    sun = QRadialGradient(QPointF(171, 99), 21)
    sun.setColorAt(0.0, QColor("#FFF8DA"))
    sun.setColorAt(0.58, QColor("#FFD46A"))
    sun.setColorAt(1.0, QColor("#FFAE3C"))
    painter.setBrush(QBrush(sun))
    painter.drawEllipse(QPointF(176, 104), 15, 15)

    far = QLinearGradient(128, 120, 128, 190)
    far.setColorAt(0.0, QColor("#A8D8F2"))
    far.setColorAt(1.0, QColor("#7CB9DC"))
    painter.setBrush(QBrush(far))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(52, 190),
                QPointF(52, 166),
                QPointF(89, 119),
                QPointF(108, 145),
                QPointF(131, 122),
                QPointF(175, 168),
                QPointF(204, 168),
                QPointF(204, 190),
            ]
        )
    )

    near = QLinearGradient(128, 148, 128, 190)
    near.setColorAt(0.0, QColor("#3F94BE"))
    near.setColorAt(1.0, QColor("#256C93"))
    painter.setBrush(QBrush(near))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(52, 190),
                QPointF(52, 176),
                QPointF(75, 157),
                QPointF(98, 174),
                QPointF(119, 150),
                QPointF(144, 176),
                QPointF(166, 161),
                QPointF(192, 182),
                QPointF(204, 176),
                QPointF(204, 190),
            ]
        )
    )

    fore = QLinearGradient(128, 172, 128, 190)
    fore.setColorAt(0.0, QColor("#1B5B7A"))
    fore.setColorAt(1.0, QColor("#0E3B52"))
    painter.setBrush(QBrush(fore))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(52, 190),
                QPointF(52, 181),
                QPointF(92, 171),
                QPointF(129, 180),
                QPointF(166, 173),
                QPointF(204, 177),
                QPointF(204, 190),
            ]
        )
    )

    sheen = QLinearGradient(128, 66, 128, 150)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 87))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(QBrush(sheen))
    painter.drawRect(QRectF(52, 66, 152, 84))

    painter.restore()
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QColor(255, 255, 255, 158))
    painter.drawRoundedRect(card, 14, 14)
    painter.end()
    return pixmap
