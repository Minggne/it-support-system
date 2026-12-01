"""Quản lý cấu hình ứng dụng (lưu dạng JSON)."""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path

APP_NAME = "WinITSupport"
APP_TITLE = "Windows IT Support & Diagnostics"
APP_VERSION = "1.0.0"

log = logging.getLogger(__name__)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_base_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    if is_frozen():
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME
    else:
        base = app_base_dir() / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base


def reports_dir() -> Path:
    base = (data_dir() / "reports") if is_frozen() else (app_base_dir() / "reports")
    base.mkdir(parents=True, exist_ok=True)
    return base


DEFAULTS: dict = {
    "theme": "dark",
    "refresh_interval_ms": 2000,
    "process_refresh_ms": 3000,
    "history_points": 120,
    # Ngưỡng cảnh báo
    "cpu_warn": 85,
    "ram_warn": 85,
    "disk_warn": 85,
    "disk_fail": 95,
    "proc_cpu_warn": 50,
    "proc_mem_warn_mb": 2048,
    "uptime_warn_days": 14,
    "update_warn_days": 45,
    # Mạng
    "ping_target": "8.8.8.8",
    "dns_test_host": "www.microsoft.com",
    "server_host": "",
    "server_port": 443,
    # Event log
    "event_days": 7,
}


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "settings.json"
        self._lock = threading.RLock()
        self._data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data.update(loaded)
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Không đọc được settings: %s", exc)

    def save(self) -> None:
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
            except OSError as exc:
                log.error("Không lưu được settings: %s", exc)

    def get(self, key: str, default=None):
        with self._lock:
            if key in self._data:
                return self._data[key]
            return DEFAULTS.get(key, default)

    def set(self, key: str, value, save: bool = True) -> None:
        with self._lock:
            self._data[key] = value
        if save:
            self.save()

    def thresholds(self) -> dict:
        keys = ["cpu_warn", "ram_warn", "disk_warn", "disk_fail", "proc_cpu_warn",
                "proc_mem_warn_mb", "uptime_warn_days", "update_warn_days"]
        return {k: self.get(k) for k in keys}
