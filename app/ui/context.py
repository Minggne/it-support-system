"""Ngữ cảnh ứng dụng được chia sẻ giữa các trang."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QObject, Signal


class AppEvents(QObject):
    scan_completed = Signal(object)
    theme_changed = Signal(str)
    pinned_changed = Signal(int)


@dataclass
class AppContext:
    settings: object
    db: object
    tasks: object
    scans: object
    metrics: object
    events: AppEvents
    notify: Callable = print
    navigate: Callable = lambda key: None
    is_admin: bool = False
    pinned_events: list = field(default_factory=list)
