"""布局稳定性小工具：运行期文本一律省略显示，不参与尺寸计算。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    """单行省略标签：高度固定，宽度策略 Ignored，完整文本放 tooltip。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self.setFixedHeight(self.fontMetrics().height() + 2)
        self.setTextFormat(Qt.PlainText)
        self.setText(text)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self._refresh()

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        available = max(0, self.width() - 2)
        elided = self.fontMetrics().elidedText(
            self._full_text, Qt.ElideRight, available
        )
        super().setText(elided)


def elide(text: str, font_metrics, width: int) -> str:
    return font_metrics.elidedText(text or "", Qt.ElideRight, max(0, width))
