"""Chạy lệnh hệ thống và PowerShell một cách an toàn (ẩn cửa sổ, có timeout, có hủy)."""
from __future__ import annotations

import base64
import json
import locale
import logging
import os
import queue
import struct
import subprocess
import sys
import threading
import time

from app.core.models import CancelledError

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000


class CommandError(Exception):
    pass


class PowerShellError(CommandError):
    pass


def _decode(data: bytes) -> str:
    """Giải mã output: tự nhận UTF-16 (sfc), UTF-8, sau đó OEM code page."""
    if not data:
        return ""
    if data.count(b"\x00") > len(data) // 4:
        return data.decode("utf-16-le", errors="replace").replace("\x00", "")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    enc = "oem" if IS_WINDOWS else (locale.getpreferredencoding(False) or "latin-1")
    try:
        return data.decode(enc, errors="replace")
    except LookupError:
        return data.decode("latin-1", errors="replace")


def _popen_kwargs() -> dict:
    kw: dict = {}
    if IS_WINDOWS:
        kw["creationflags"] = CREATE_NO_WINDOW
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kw["startupinfo"] = si
    return kw


def system32_path(exe: str) -> str:
    """Đường dẫn tới công cụ trong System32 (xử lý Python 32-bit trên Windows 64-bit)."""
    if not IS_WINDOWS:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    is_32bit_python = struct.calcsize("P") == 4
    folder = "Sysnative" if is_32bit_python and os.environ.get("PROCESSOR_ARCHITEW6432") else "System32"
    path = os.path.join(root, folder, exe)
    return path if os.path.exists(path) else exe


def run_command(args: list[str], timeout: float = 120, cancel_event=None) -> tuple[int, str, str]:
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, **_popen_kwargs())
    except FileNotFoundError as exc:
        raise CommandError(f"Không tìm thấy lệnh: {args[0]}") from exc
    start = time.monotonic()
    while True:
        try:
            out, err = proc.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                proc.communicate()
                raise CancelledError("Tác vụ đã bị hủy")
            if timeout and time.monotonic() - start > timeout:
                proc.kill()
                proc.communicate()
                raise CommandError(f"Hết thời gian chờ ({int(timeout)}s): {args[0]}")
    return proc.returncode, _decode(out).replace("\r", ""), _decode(err).replace("\r", "")


def run_command_stream(args: list[str], on_line, timeout: float = 900, cancel_event=None) -> int:
    """Chạy lệnh và gửi từng dòng output qua callback on_line."""
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, **_popen_kwargs())
    except FileNotFoundError as exc:
        raise CommandError(f"Không tìm thấy lệnh: {args[0]}") from exc
    q: queue.Queue = queue.Queue()

    def reader():
        for raw in iter(proc.stdout.readline, b""):
            q.put(raw)
        q.put(None)

    threading.Thread(target=reader, daemon=True).start()
    start = time.monotonic()
    while True:
        if cancel_event is not None and cancel_event.is_set():
            proc.kill()
            raise CancelledError("Tác vụ đã bị hủy")
        if timeout and time.monotonic() - start > timeout:
            proc.kill()
            raise CommandError(f"Hết thời gian chờ ({int(timeout)}s)")
        try:
            raw = q.get(timeout=0.2)
        except queue.Empty:
            continue
        if raw is None:
            break
        line = _decode(raw).rstrip("\r\n").replace("\r", "")
        if line.strip():
            on_line(line)
    return proc.wait()


def run_ps(script: str, timeout: float = 90, cancel_event=None) -> str:
    """Chạy script PowerShell (dùng -EncodedCommand để tránh lỗi trích dẫn)."""
    if not IS_WINDOWS:
        raise PowerShellError("PowerShell chỉ khả dụng trên Windows")
    prefix = ("$ProgressPreference='SilentlyContinue';"
              "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;\n")
    encoded = base64.b64encode((prefix + script).encode("utf-16-le")).decode("ascii")
    args = [system32_path(r"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded]
    code, out, err = run_command(args, timeout=timeout, cancel_event=cancel_event)
    out = out.lstrip("\ufeff")
    if code != 0 and not out.strip():
        msg = (err or "").strip()
        # Rút gọn thông báo lỗi PowerShell nhiều dòng
        first = msg.splitlines()[0] if msg else f"PowerShell exit code {code}"
        raise PowerShellError(first[:500])
    if err.strip():
        log.debug("PowerShell stderr: %s", err.strip()[:500])
    return out


def run_ps_json(script: str, timeout: float = 90, cancel_event=None, as_list: bool = False):
    wrapped = "& {\n" + script + "\n} | ConvertTo-Json -Depth 5 -Compress"
    out = run_ps(wrapped, timeout=timeout, cancel_event=cancel_event).strip()
    if not out:
        return [] if as_list else None
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        raise PowerShellError(f"Không phân tích được JSON từ PowerShell: {exc}") from exc
    if as_list:
        if data is None:
            return []
        if not isinstance(data, list):
            data = [data]
    return data
