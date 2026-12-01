"""Các hàm tiện ích định dạng và chuyển đổi dữ liệu."""
from __future__ import annotations

import re
from datetime import datetime

_DATE_RE = re.compile(r"/Date\((-?\d+)")


def human_bytes(n, digits: int = 1) -> str:
    if n is None or n == "":
        return "N/A"
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    for unit in units:
        if abs(n) < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.{digits}f} {unit}"
        n /= 1024
    return str(n)


def fmt_duration(seconds) -> str:
    seconds = int(max(0, seconds or 0))
    d, r = divmod(seconds, 86400)
    h, r = divmod(r, 3600)
    m, _ = divmod(r, 60)
    parts = []
    if d:
        parts.append(f"{d} ngày")
    if h or d:
        parts.append(f"{h} giờ")
    parts.append(f"{m} phút")
    return " ".join(parts)


def parse_ps_date(value):
    """Chuyển các định dạng ngày PowerShell/WMI/ISO về datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, dict):
        value = value.get("value") or value.get("DateTime")
        if value is None:
            return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value)
        except (OSError, OverflowError, ValueError):
            return None
    text = str(value).strip()
    m = _DATE_RE.search(text)
    if m:
        try:
            return datetime.fromtimestamp(int(m.group(1)) / 1000)
        except (OSError, OverflowError, ValueError):
            return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y%m%d", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def fmt_date(value, fmt: str = "%Y-%m-%d %H:%M") -> str:
    d = parse_ps_date(value)
    if d:
        return d.strftime(fmt)
    return "" if value in (None, "") else str(value)


def prefix_to_mask(prefix) -> str:
    try:
        p = int(prefix)
    except (TypeError, ValueError):
        return ""
    p = max(0, min(32, p))
    mask = (0xFFFFFFFF << (32 - p)) & 0xFFFFFFFF if p else 0
    return ".".join(str((mask >> s) & 255) for s in (24, 16, 8, 0))


def as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def join_list(value, sep: str = ", ") -> str:
    return sep.join(str(x) for x in as_list(value) if x not in (None, ""))


def ps_quote(value) -> str:
    """Đặt chuỗi trong nháy đơn an toàn cho PowerShell."""
    return "'" + str(value).replace("'", "''") + "'"


def safe_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def truncate(text, length: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= length else text[: length - 1] + "…"
