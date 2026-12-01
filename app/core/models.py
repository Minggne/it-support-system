"""Mô hình dữ liệu dùng chung cho toàn bộ ứng dụng."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum


class Status(str, Enum):
    PASS = "Pass"
    WARNING = "Warning"
    FAILED = "Failed"
    UNKNOWN = "Unknown"

    @classmethod
    def from_value(cls, value) -> "Status":
        if isinstance(value, Status):
            return value
        for s in cls:
            if str(value).lower() == s.value.lower():
                return s
        return cls.UNKNOWN


SEVERITY_ORDER = {Status.FAILED: 0, Status.WARNING: 1, Status.UNKNOWN: 2, Status.PASS: 3}


class CancelledError(Exception):
    """Tác vụ bị người dùng hủy."""


def check_cancel(cancel_event) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Tác vụ đã bị hủy")


@dataclass
class CheckResult:
    module: str
    name: str
    status: Status
    message: str = ""
    evidence: str = ""
    recommendation: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CheckResult":
        return cls(
            module=d.get("module", ""),
            name=d.get("name", ""),
            status=Status.from_value(d.get("status")),
            message=d.get("message") or "",
            evidence=d.get("evidence") or "",
            recommendation=d.get("recommendation") or "",
            timestamp=d.get("timestamp") or datetime.now().isoformat(timespec="seconds"),
        )


def summarize(results: list[CheckResult]) -> dict:
    counts = {s.value: 0 for s in Status}
    for r in results:
        counts[r.status.value] += 1
    return counts


def overall_status(results: list[CheckResult]) -> Status:
    if not results:
        return Status.UNKNOWN
    statuses = {r.status for r in results}
    if Status.FAILED in statuses:
        return Status.FAILED
    if Status.WARNING in statuses:
        return Status.WARNING
    if statuses == {Status.UNKNOWN}:
        return Status.UNKNOWN
    return Status.PASS


def sort_by_severity(results: list[CheckResult]) -> list[CheckResult]:
    return sorted(results, key=lambda r: SEVERITY_ORDER.get(r.status, 9))
