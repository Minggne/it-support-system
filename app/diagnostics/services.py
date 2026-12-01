"""MODULE 8 - Windows Services, Startup Applications và Scheduled Tasks."""
from __future__ import annotations

import functools
import os
import re

from app.core.models import CheckResult, Status
from app.windows import service_manager
from app.windows.powershell_runner import IS_WINDOWS, run_ps_json
from app.windows.registry import HKCU, HKLM, read_all_values

MODULE = "Dịch vụ"

CRITICAL_SERVICES = {
    "RpcSs": "Remote Procedure Call (RPC)", "EventLog": "Windows Event Log", "Winmgmt": "Windows Management Instrumentation",
    "Dhcp": "DHCP Client", "Dnscache": "DNS Client", "nsi": "Network Store Interface", "LanmanWorkstation": "Workstation",
    "BFE": "Base Filtering Engine", "mpssvc": "Windows Defender Firewall", "WinDefend": "Microsoft Defender Antivirus",
    "SecurityHealthService": "Windows Security Service", "wscsvc": "Security Center", "wuauserv": "Windows Update",
    "BITS": "Background Intelligent Transfer Service", "CryptSvc": "Cryptographic Services", "W32Time": "Windows Time",
    "Schedule": "Task Scheduler", "ProfSvc": "User Profile Service", "PlugPlay": "Plug and Play",
    "AudioSrv": "Windows Audio", "Spooler": "Print Spooler",
}
MUST_NOT_DISABLE = {"wuauserv", "mpssvc", "WinDefend", "BFE", "EventLog", "RpcSs", "Winmgmt", "Dnscache", "Dhcp"}


def list_services(progress_cb=None, cancel_event=None) -> list[dict]:
    return service_manager.list_services(cancel_event=cancel_event)


def check_critical_services(services: list[dict]) -> list[CheckResult]:
    by_name = {str(s.get("Name", "")).lower(): s for s in services}
    results = []
    for name, label in CRITICAL_SERVICES.items():
        s = by_name.get(name.lower())
        title = f"{label} ({name})"
        if not s:
            results.append(CheckResult(MODULE, title, Status.UNKNOWN, "Không tìm thấy dịch vụ trên máy này"))
            continue
        state, mode = s.get("State"), str(s.get("StartMode") or "")
        ev = f"State={state}, StartMode={mode}, Account={s.get('StartName')}\n{s.get('PathName') or ''}"
        if state == "Running":
            results.append(CheckResult(MODULE, title, Status.PASS, "Đang chạy", ev))
        elif mode.lower() == "disabled":
            status = Status.FAILED if name in MUST_NOT_DISABLE else Status.WARNING
            results.append(CheckResult(MODULE, title, status, "Dịch vụ bị vô hiệu hóa", ev,
                                       f"Mở services.msc, đặt Startup Type của '{label}' về Automatic/Manual nếu không có chủ đích."))
        elif mode.lower() == "auto":
            results.append(CheckResult(MODULE, title, Status.FAILED, "Startup Automatic nhưng đang dừng", ev,
                                       f"Khởi động dịch vụ '{label}' và kiểm tra Event Log (ID 7000-7034) nếu không khởi động được."))
        else:
            results.append(CheckResult(MODULE, title, Status.PASS, f"{state} - Manual (khởi động khi cần)", ev))
    return results


def extract_exe(command: str) -> str:
    cmd = os.path.expandvars(str(command or "").strip())
    if not cmd:
        return ""
    if cmd.startswith('"'):
        return cmd[1:].split('"', 1)[0]
    m = re.match(r"(.+?\.(?:exe|bat|cmd|com|lnk|vbs|ps1|dll))\b", cmd, re.IGNORECASE)
    return m.group(1) if m else cmd.split(" ")[0]


@functools.lru_cache(maxsize=1024)
def get_file_publisher(path: str) -> str:
    if not IS_WINDOWS or not path or not os.path.isfile(path):
        return ""
    try:
        import win32api  # type: ignore
        trans = win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation")
        if not trans:
            return ""
        lang, codepage = trans[0]
        key = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\CompanyName"
        return str(win32api.GetFileVersionInfo(path, key) or "")
    except Exception:  # noqa: BLE001
        return ""


def _startup_approved() -> dict:
    """Đọc trạng thái Enabled/Disabled của Task Manager > Startup apps."""
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
    result = {}
    for hive in (HKCU, HKLM):
        for sub in ("Run", "Run32", "StartupFolder"):
            for name, val in read_all_values(hive, f"{base}\\{sub}").items():
                if isinstance(val, (bytes, bytearray)) and val:
                    result[name.lower()] = "Disabled" if val[0] % 2 == 1 else "Enabled"
    return result


def list_startup_apps(progress_cb=None, cancel_event=None) -> list[dict]:
    rows = run_ps_json("Get-CimInstance Win32_StartupCommand | Select-Object Name, Command, Location, User",
                       timeout=60, cancel_event=cancel_event, as_list=True)
    approved = _startup_approved()
    for r in rows:
        exe = extract_exe(r.get("Command"))
        r["Executable"] = exe
        r["Publisher"] = get_file_publisher(exe)
        name = str(r.get("Name") or "").lower()
        cmd = str(r.get("Command") or "").lower()
        r["State"] = approved.get(name) or approved.get(name + ".lnk") or approved.get(cmd) or "Enabled"
    return rows


def list_scheduled_tasks(include_microsoft: bool = False, progress_cb=None, cancel_event=None) -> list[dict]:
    flt = "$true" if include_microsoft else "$_.TaskPath -notlike '\\Microsoft\\*'"
    script = (
        "Get-ScheduledTask | Where-Object { " + flt + " } | ForEach-Object {\n"
        "  $i = $_ | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue\n"
        "  $exec = @($_.Actions | Where-Object { $_.Execute } | ForEach-Object { ($_.Execute + ' ' + $_.Arguments).Trim() })\n"
        "  [pscustomobject]@{ TaskName = $_.TaskName; TaskPath = $_.TaskPath; State = \"$($_.State)\"; Author = $_.Author\n"
        "    Actions = ($exec -join ' | ')\n"
        "    LastRun = $(if ($i -and $i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToString('yyyy-MM-dd HH:mm') })\n"
        "    NextRun = $(if ($i -and $i.NextRunTime) { $i.NextRunTime.ToString('yyyy-MM-dd HH:mm') })\n"
        "    LastResult = $(if ($i) { '0x{0:X}' -f $i.LastTaskResult }) }\n"
        "}"
    )
    rows = run_ps_json(script, timeout=180, cancel_event=cancel_event, as_list=True)
    for r in rows:
        exe = extract_exe(str(r.get("Actions") or "").split(" | ")[0])
        r["Executable"] = exe
        r["Publisher"] = get_file_publisher(exe)
    return rows
