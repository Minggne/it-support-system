"""Kiểm tra và yêu cầu quyền Administrator."""
from __future__ import annotations

import logging
import sys

from app.core.settings import app_base_dir, is_frozen

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"


def is_admin() -> bool:
    if not IS_WINDOWS:
        try:
            import os
            return os.geteuid() == 0
        except AttributeError:
            return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def relaunch_as_admin() -> bool:
    """Khởi động lại ứng dụng với quyền Admin (hiện hộp thoại UAC)."""
    if not IS_WINDOWS:
        return False
    import ctypes
    if is_frozen():
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in sys.argv[1:])
    else:
        exe = sys.executable
        params = "-m app.main"
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(app_base_dir()), 1)
    log.info("ShellExecute runas rc=%s", rc)
    return rc > 32
