"""Bộ lấy mẫu tài nguyên dùng chung (Dashboard, Performance, Status bar)."""
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from app.diagnostics.performance import PerformanceSampler


class MetricsHub(QObject):
    updated = Signal(dict)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.sampler = PerformanceSampler()
        self.history: deque = deque(maxlen=int(settings.get("history_points")))
        self.last: dict | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(int(settings.get("refresh_interval_ms")))
        self.timer.timeout.connect(self._tick)

    def start(self):
        self._tick()
        self.timer.start()

    def stop(self):
        self.timer.stop()

    def set_interval(self, ms: int):
        self.timer.setInterval(int(ms))

    def _tick(self):
        try:
            s = self.sampler.sample()
        except Exception:  # noqa: BLE001
            return
        self.last = s
        self.history.append(s)
        self.updated.emit(s)
