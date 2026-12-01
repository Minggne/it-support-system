"""Đọc Windows Registry (trả về giá trị mặc định khi không chạy trên Windows)."""
from __future__ import annotations

import sys

IS_WINDOWS = sys.platform == "win32"
KEY_WOW64_64KEY = 0x0100
KEY_WOW64_32KEY = 0x0200

if IS_WINDOWS:
    import winreg

    HKLM = winreg.HKEY_LOCAL_MACHINE
    HKCU = winreg.HKEY_CURRENT_USER
else:  # pragma: no cover - chỉ để import được trên hệ khác
    winreg = None
    HKLM = "HKLM"
    HKCU = "HKCU"


def read_value(hive, path: str, name: str, default=None, view: int = 0):
    if not IS_WINDOWS:
        return default
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value
    except OSError:
        return default


def key_exists(hive, path: str, view: int = 0) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view):
            return True
    except OSError:
        return False


def iter_subkeys(hive, path: str, view: int = 0):
    if not IS_WINDOWS:
        return
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(key, i)
                except OSError:
                    break
                i += 1
    except OSError:
        return


def read_all_values(hive, path: str, view: int = 0) -> dict:
    result: dict = {}
    if not IS_WINDOWS:
        return result
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                result[name] = value
                i += 1
    except OSError:
        pass
    return result
