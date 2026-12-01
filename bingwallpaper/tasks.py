"""后台任务线程：与具体业务解耦。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal


class TaskThread(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, task: Callable[[], object], parent=None):
        super().__init__(parent)
        self._task = task

    def run(self) -> None:  # pragma: no cover - Qt 线程入口
        try:
            self.done.emit(self._task())
        except Exception as exc:  # 由控制器统一转为用户提示
            self.failed.emit(str(exc))
