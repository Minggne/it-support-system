"""Đọc Windows Event Log bằng Get-WinEvent."""
from __future__ import annotations

from app.core.utils import ps_quote
from app.windows.powershell_runner import run_ps_json

LEVEL_NAMES = {0: "Information", 1: "Critical", 2: "Error", 3: "Warning", 4: "Information", 5: "Verbose"}

_SELECT = (
    "Select-Object @{n='Time';e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}}, Id, Level, "
    "ProviderName, LogName, RecordId, MachineName, "
    "@{n='Message';e={ if ($_.Message) { $_.Message } else { '(Không có mô tả cho sự kiện ' + $_.Id + ')' } }}"
)


def query_events(log_name: str = "System", levels: list[int] | None = None, hours: float = 24,
                 event_ids: list[int] | None = None, provider: str | None = None,
                 max_events: int = 300, timeout: float = 120, cancel_event=None) -> list[dict]:
    parts = [f"LogName={ps_quote(log_name)}"]
    if hours:
        parts.append(f"StartTime=(Get-Date).AddHours(-{float(hours)})")
    if levels:
        lv = sorted(set(int(x) for x in levels))
        if 4 in lv and 0 not in lv:
            lv.insert(0, 0)
        parts.append("Level=@(" + ",".join(str(x) for x in lv) + ")")
    if event_ids:
        parts.append("Id=@(" + ",".join(str(int(x)) for x in event_ids) + ")")
    if provider:
        parts.append(f"ProviderName={ps_quote(provider)}")
    script = (
        "$f = @{" + "; ".join(parts) + "}\n"
        "try { Get-WinEvent -FilterHashtable $f -MaxEvents " + str(int(max_events)) + " -ErrorAction Stop | "
        + _SELECT + " } catch { if ($_.FullyQualifiedErrorId -notmatch 'NoMatchingEventsFound') { throw } }"
    )
    rows = run_ps_json(script, timeout=timeout, cancel_event=cancel_event, as_list=True)
    for r in rows:
        r["LevelName"] = LEVEL_NAMES.get(r.get("Level") or 0, str(r.get("Level")))
    return rows


def count_by_level(hours: float = 24, logs=("System", "Application"), timeout: float = 90,
                   cancel_event=None) -> dict:
    log_list = ",".join(ps_quote(x) for x in logs)
    script = (
        "$since=(Get-Date).AddHours(-" + str(float(hours)) + "); $r=@{}\n"
        "foreach ($log in @(" + log_list + ")) { try { "
        "Get-WinEvent -FilterHashtable @{LogName=$log; Level=1,2,3; StartTime=$since} -MaxEvents 5000 -ErrorAction Stop | "
        "ForEach-Object { $k=[string]$_.Level; $r[$k] = 1 + [int]$r[$k] } } catch {} }\n"
        "[pscustomobject]@{ Critical=[int]$r['1']; Error=[int]$r['2']; Warning=[int]$r['3'] }"
    )
    data = run_ps_json(script, timeout=timeout, cancel_event=cancel_event) or {}
    return {"Critical": data.get("Critical", 0), "Error": data.get("Error", 0), "Warning": data.get("Warning", 0)}
