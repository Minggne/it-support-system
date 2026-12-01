"""MODULE 9 - Phân tích Windows Event Logs."""
from __future__ import annotations

from collections import OrderedDict

from app.core.models import CheckResult, Status
from app.core.utils import truncate
from app.diagnostics.windows_health import hint_for
from app.windows.eventlog_client import count_by_level, query_events

MODULE = "Event Log"
LEVEL_CODES = {"Critical": 1, "Error": 2, "Warning": 3, "Information": 4}


def search_events(log_name="System", levels=None, hours=24, event_ids=None, provider=None, keyword="",
                  max_events=300, progress_cb=None, cancel_event=None) -> list[dict]:
    if progress_cb:
        progress_cb(-1, f"Đang đọc {log_name} log...")
    rows = query_events(log_name, levels=levels, hours=hours, event_ids=event_ids, provider=provider or None,
                        max_events=max_events, cancel_event=cancel_event)
    if keyword:
        kw = keyword.lower()
        rows = [r for r in rows if kw in str(r.get("Message", "")).lower() or kw in str(r.get("ProviderName", "")).lower()]
    for r in rows:
        r["Hint"] = hint_for(r.get("Id"), r.get("ProviderName") or "")
    return rows


def group_events(events: list[dict]) -> list[dict]:
    groups: "OrderedDict[tuple, dict]" = OrderedDict()
    for e in events:
        key = (e.get("ProviderName"), e.get("Id"), e.get("LevelName"))
        g = groups.get(key)
        if g is None:
            groups[key] = {"provider": key[0], "id": key[1], "level": key[2], "count": 1,
                           "first": e.get("Time"), "last": e.get("Time"), "sample": e}
        else:
            g["count"] += 1
            t = e.get("Time") or ""
            g["first"] = min(g["first"] or t, t)
            g["last"] = max(g["last"] or t, t)
    return sorted(groups.values(), key=lambda g: g["count"], reverse=True)


def summary_counts(hours: float = 24) -> dict:
    return count_by_level(hours)


def event_summary_check(hours: float = 24) -> list[CheckResult]:
    counts = count_by_level(hours)
    ev = f"Critical: {counts['Critical']}, Error: {counts['Error']}, Warning: {counts['Warning']} (System + Application, {hours:g} giờ)"
    if counts["Critical"] > 0:
        status = Status.FAILED if counts["Critical"] >= 3 else Status.WARNING
        return [CheckResult(MODULE, "Sự kiện nghiêm trọng", status, f"{counts['Critical']} sự kiện Critical", ev,
                            "Mở Event Log Explorer, lọc mức Critical để xem chi tiết.")]
    if counts["Error"] > 50:
        return [CheckResult(MODULE, "Sự kiện lỗi", Status.WARNING, f"{counts['Error']} sự kiện Error trong {hours:g} giờ", ev,
                            "Nhóm các sự kiện tương tự trong Event Log Explorer để tìm nguồn lỗi lặp lại.")]
    return [CheckResult(MODULE, "Tổng quan Event Log", Status.PASS, "Không có sự kiện nghiêm trọng bất thường", ev)]


def events_to_results(events: list[dict]) -> list[CheckResult]:
    """Chuyển các sự kiện được ghim thành CheckResult để đưa vào báo cáo."""
    out = []
    for e in events:
        lvl = e.get("LevelName")
        status = {"Critical": Status.FAILED, "Error": Status.FAILED, "Warning": Status.WARNING}.get(lvl, Status.PASS)
        out.append(CheckResult(MODULE, f"[{e.get('Id')}] {e.get('ProviderName')} @ {e.get('Time')}", status,
                               truncate(e.get("Message"), 200), str(e.get("Message") or ""), e.get("Hint") or ""))
    return out
