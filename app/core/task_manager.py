"""Chạy tác vụ nền bằng QThreadPool để không làm treo giao diện.

Mỗi tác vụ trả về TaskHandle (QObject sống ở main thread). Tín hiệu từ worker
được chuyển về main thread qua QueuedConnection rồi mới gọi callback.
"""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from app.core.models import CancelledError

log = logging.getLogger(__name__)
CANCELLED = "__CANCELLED__"


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, str)


class _Runnable(QRunnable):
    def __init__(self, fn, args, kwargs, signals: _Signals, cancel_event, cancellable: bool, name: str):
        super().__init__()
        self.setAutoDelete(True)
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals, self.cancel_event, self.cancellable, self.name = signals, cancel_event, cancellable, name

    def run(self):
        try:
            if self.cancellable:
                sig = self.signals

                def progress_cb(pct=-1, text=""):
                    sig.progress.emit(int(pct), str(text))

                self.kwargs["progress_cb"] = progress_cb
                self.kwargs["cancel_event"] = self.cancel_event
            result = self.fn(*self.args, **self.kwargs)
            if self.cancel_event.is_set() and result is None:
                self.signals.failed.emit(CANCELLED)
            else:
                self.signals.done.emit(result)
        except CancelledError:
            self.signals.failed.emit(CANCELLED)
        except Exception as exc:  # noqa: BLE001
            if exc.__class__.__name__ in ("CommandError", "PowerShellError"):
                log.warning("Tác vụ '%s' lỗi: %s", self.name, exc)
            else:
                log.exception("Tác vụ '%s' lỗi", self.name)
            self.signals.failed.emit(f"{exc}" or type(exc).__name__)


class TaskHandle(QObject):
    def __init__(self, manager: "TaskManager", name, on_done, on_error, on_progress):
        super().__init__(manager)
        self._manager = manager
        self.name = name
        self._on_done, self._on_error, self._on_progress = on_done, on_error, on_progress
        self.cancel_event = threading.Event()
        self.running = True
        self.signals = _Signals(self)
        self.signals.done.connect(self._handle_done)
        self.signals.failed.connect(self._handle_failed)
        self.signals.progress.connect(self._handle_progress)

    def cancel(self):
        self.cancel_event.set()

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    @Slot(object)
    def _handle_done(self, result):
        self.running = False
        self._manager._finished(self)
        if self._on_done:
            try:
                self._on_done(result)
            except Exception:  # noqa: BLE001
                log.exception("Lỗi trong callback on_done của '%s'", self.name)

    @Slot(str)
    def _handle_failed(self, message):
        self.running = False
        self._manager._finished(self)
        msg = "Tác vụ đã bị hủy" if message == CANCELLED else message
        if self._on_error:
            try:
                self._on_error(msg)
            except Exception:  # noqa: BLE001
                log.exception("Lỗi trong callback on_error của '%s'", self.name)
        elif message != CANCELLED:
            self._manager.unhandled_error.emit(f"{self.name}: {msg}" if self.name else msg)

    @Slot(int, str)
    def _handle_progress(self, pct, text):
        if self._on_progress:
            try:
                self._on_progress(pct, text)
            except Exception:  # noqa: BLE001
                log.exception("Lỗi trong callback on_progress")


class TaskManager(QObject):
    busy_changed = Signal(int)
    unhandled_error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(8, self.pool.maxThreadCount()))
        self._active: set[TaskHandle] = set()

    def submit(self, fn, *args, on_done=None, on_error=None, on_progress=None,
               cancellable=False, name="", **kwargs) -> TaskHandle:
        handle = TaskHandle(self, name or getattr(fn, "__name__", "task"), on_done, on_error, on_progress)
        self._active.add(handle)
        runnable = _Runnable(fn, args, dict(kwargs), handle.signals, handle.cancel_event, cancellable, handle.name)
        self.pool.start(runnable)
        self.busy_changed.emit(len(self._active))
        return handle

    def _finished(self, handle: TaskHandle):
        self._active.discard(handle)
        self.busy_changed.emit(len(self._active))
        handle.deleteLater()

    @property
    def active_count(self) -> int:
        return len(self._active)

    def cancel_all(self):
        for h in list(self._active):
            h.cancel()

    def shutdown(self, timeout_ms=2000):
        self.cancel_all()
        self.pool.waitForDone(timeout_ms)
