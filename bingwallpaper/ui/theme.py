"""主题：用 Fusion + 自定义调色板跟随系统深浅色，避免混用系统 Qt 插件。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

DARK = {
    "window": "#2b2b2b",
    "window_text": "#f0f0f0",
    "base": "#1e1e1e",
    "alternate": "#262626",
    "text": "#f0f0f0",
    "button": "#323232",
    "button_text": "#f0f0f0",
    "highlight": "#0081ff",
    "highlighted_text": "#ffffff",
    "tooltip_base": "#2b2b2b",
    "tooltip_text": "#f0f0f0",
    "placeholder": "#9a9a9a",
    "disabled": "#6f6f6f",
    "link": "#4da3ff",
}


def apply_theme(app: QApplication, dark: bool) -> None:
    app.setStyle("Fusion")
    if not dark:
        app.setPalette(app.style().standardPalette())
        app.setStyleSheet("")
        return

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(DARK["window"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(DARK["window_text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(DARK["base"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(DARK["alternate"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(DARK["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(DARK["button"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(DARK["button_text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#ff6b6b"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(DARK["highlight"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(DARK["highlighted_text"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(DARK["tooltip_base"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(DARK["tooltip_text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(DARK["placeholder"]))
    palette.setColor(QPalette.ColorRole.Link, QColor(DARK["link"]))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(DARK["disabled"]))
    app.setPalette(palette)
    app.setStyleSheet(
        "QToolTip { color: #f0f0f0; background-color: #2b2b2b; border: 1px solid #4a4a4a; }"
    )
