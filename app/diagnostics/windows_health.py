"""MODULE 7 - Tình trạng Windows và chẩn đoán sự cố (crash/BSOD)."""
from __future__ import annotations

import glob
import os
import re
from collections import Counter
from datetime import date, datetime

from app.core.models import CheckResult, Status, check_cancel
from app.core.utils import human_bytes, parse_ps_date, safe_int
from app.diagnostics.system import get_windows_version
from app.windows.eventlog_client import query_events
from app.windows.powershell_runner import IS_WINDOWS, run_ps_json
from app.windows.registry import HKLM, key_exists, read_value

MODULE = "Windows Health"

# Ngày hết hỗ trợ của các bản Windows 11 Home/Pro (Enterprise/Education thường dài hơn 12 tháng).
# Cần cập nhật bảng này khi Microsoft công bố phiên bản mới.
WIN11_HOME_PRO_EOS = {22000: date(2023, 10, 10), 22621: date(2024, 10, 8), 22631: date(2025, 11, 11),
                      26100: date(2026, 10, 13), 26200: date(2027, 10, 12)}
WIN10_EOS = date(2025, 10, 14)

EVENT_HINTS = {
    41: "Kernel-Power: máy mất nguồn/tắt đột ngột. Kiểm tra nguồn điện, PSU, pin, nhiệt độ và driver.",
    6008: "Hệ thống tắt không đúng cách. Kiểm tra sự kiện 41/1001 cùng thời điểm.",
    1001: "BugCheck/BSOD hoặc báo cáo WER. Phân tích file dump (WinDbg), cập nhật driver/BIOS, kiểm tra RAM.",
    1000: "Ứng dụng bị crash. Cập nhật/cài lại ứng dụng, kiểm tra module lỗi trong mô tả.",
    1002: "Ứng dụng bị treo (Not Responding). Kiểm tra tài nguyên, add-in, cập nhật ứng dụng.",
    7000: "Dịch vụ không khởi động được. Kiểm tra đường dẫn, tài khoản chạy dịch vụ và dependency.",
    7001: "Dịch vụ phụ thuộc không khởi động được.",
    7009: "Dịch vụ không phản hồi kịp khi khởi động (timeout).",
    7023: "Dịch vụ dừng do lỗi.",
    7031: "Dịch vụ bị dừng bất ngờ và đã được khởi động lại.",
    7034: "Dịch vụ bị dừng bất ngờ.",
    10016: "Lỗi quyền DCOM - thường vô hại, có thể bỏ qua.",
    129: "Ổ đĩa/controller bị reset (timeout). Kiểm tra cáp, driver storage, firmware SSD.",
    153: "Thao tác IO bị thử lại. Có thể là dấu hiệu ổ đĩa hoặc cáp có vấn đề.",
    7: "Bad block trên ổ đĩa. Sao lưu dữ liệu và kiểm tra ổ đĩa.",
    11: "Lỗi controller ổ đĩa. Kiểm tra cáp/driver.",
    51: "Lỗi khi ghi trang bộ nhớ ra đĩa. Kiểm tra sức khỏe ổ đĩa.",
    55: "Cấu trúc filesystem bị lỗi. Chạy chkdsk /scan.",
    4101: "Display driver ngừng phản hồi và đã khôi phục (TDR). Cập nhật driver GPU.",
    1014: "Phân giải DNS hết thời gian chờ. Kiểm tra DNS server.",
    219: "Không tải được driver. Kiểm tra thiết bị trong Device Manager.",
    1530: "Registry của profile người dùng bị giữ bởi ứng dụng khác - thường vô hại.",
    5719: "Không liên lạc được Domain Controller.",
    20: "Cài đặt Windows Update thất bại. Xem mã lỗi và chạy Windows Update Troubleshooter.",
    16: "Windows Update gặp lỗi.",
}


def hint_for(event_id, provider: str = "") -> str:
    eid = safe_int(event_id)
    if eid == 1001 and provider and "bugcheck" not in provider.lower() and "systemerror" not in provider.lower():
        return "Báo cáo Windows Error Reporting. Xem chi tiết để biết ứng dụng/thành phần bị lỗi."
    return EVENT_HINTS.get(eid, "Tra cứu Event ID và Source trên Microsoft Learn; đối chiếu các sự kiện cùng thời điểm.")


def check_os_version() -> CheckResult:
    v = get_windows_version()
    name = "Phiên bản Windows"
    ev = f"{v['product']} {v['display_version']} (Build {v['full_build']}, {v['edition']})"
    if not IS_WINDOWS:
        return CheckResult(MODULE, name, Status.UNKNOWN, "Không phải Windows", ev)
    build = v["build"]
    today = date.today()
    if build < 22000:
        if today > WIN10_EOS:
            return CheckResult(MODULE, name, Status.WARNING, "Windows 10 đã hết hỗ trợ chính thức (14/10/2025)", ev,
                               "Nâng cấp lên Windows 11 hoặc đăng ký Extended Security Updates (ESU).")
        return CheckResult(MODULE, name, Status.PASS, ev)
    eos = WIN11_HOME_PRO_EOS.get(build)
    if eos and today > eos:
        return CheckResult(MODULE, name, Status.WARNING, f"Phiên bản {v['display_version']} đã hết hỗ trợ (Home/Pro: {eos})", ev,
                           "Cập nhật lên phiên bản Windows 11 mới nhất qua Windows Update.")
    return CheckResult(MODULE, name, Status.PASS, f"{v['product']} {v['display_version']} đang được hỗ trợ", ev)


def get_update_info(cancel_event=None) -> dict:
    script = r"""
$hf = @(Get-HotFix | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 20 HotFixID, Description, InstalledBy, @{n='InstalledOn';e={$_.InstalledOn.ToString('yyyy-MM-dd')}})
$au = $null
try { $r = (New-Object -ComObject Microsoft.Update.AutoUpdate).Results; $au = [pscustomobject]@{ LastSearch = $(if ($r.LastSearchSuccessDate) { $r.LastSearchSuccessDate.ToString('yyyy-MM-dd HH:mm') }); LastInstall = $(if ($r.LastInstallationSuccessDate) { $r.LastInstallationSuccessDate.ToString('yyyy-MM-dd HH:mm') }) } } catch {}
$svc = Get-CimInstance Win32_Service -Filter "Name='wuauserv'" | Select-Object State, StartMode
[pscustomobject]@{ HotFixes = $hf; AutoUpdate = $au; Service = $svc }
"""
    return run_ps_json(script, timeout=90, cancel_event=cancel_event) or {}


def check_updates(info: dict, warn_days: int = 45) -> list[CheckResult]:
    results = []
    hotfixes = info.get("HotFixes") or []
    if isinstance(hotfixes, dict):
        hotfixes = [hotfixes]
    au = info.get("AutoUpdate") or {}
    dates = [parse_ps_date(h.get("InstalledOn")) for h in hotfixes]
    dates += [parse_ps_date(au.get("LastInstall"))]
    dates = [d for d in dates if d]
    ev = f"Lần tìm kiếm cập nhật thành công: {au.get('LastSearch') or 'N/A'}\nLần cài đặt thành công: {au.get('LastInstall') or 'N/A'}\n"
    ev += "\n".join(f"{h.get('HotFixID')} ({h.get('Description')}) - {h.get('InstalledOn')}" for h in hotfixes[:8])
    if dates:
        last = max(dates)
        age = (datetime.now() - last).days
        if age > warn_days:
            results.append(CheckResult(MODULE, "Windows Update Status", Status.WARNING,
                                       f"Lần cập nhật gần nhất cách đây {age} ngày ({last:%Y-%m-%d})", ev,
                                       "Mở Windows Update và cài đặt các bản cập nhật mới nhất."))
        else:
            results.append(CheckResult(MODULE, "Windows Update Status", Status.PASS,
                                       f"Cập nhật gần nhất: {last:%Y-%m-%d} ({age} ngày trước)", ev))
    else:
        results.append(CheckResult(MODULE, "Windows Update Status", Status.UNKNOWN, "Không xác định được lịch sử cập nhật", ev))
    svc = info.get("Service") or {}
    if str(svc.get("StartMode", "")).lower() == "disabled":
        results.append(CheckResult(MODULE, "Windows Update Service", Status.FAILED, "Dịch vụ Windows Update bị vô hiệu hóa",
                                   str(svc), "Đặt Startup Type của 'wuauserv' về Manual và khởi động lại dịch vụ."))
    elif svc:
        results.append(CheckResult(MODULE, "Windows Update Service", Status.PASS, f"wuauserv: {svc.get('State')} / {svc.get('StartMode')}"))
    return results


def check_pending_updates(progress_cb=None, cancel_event=None) -> list[dict]:
    """Tìm bản cập nhật chưa cài (có thể mất vài phút)."""
    script = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$r = $s.CreateUpdateSearcher().Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
$r.Updates | ForEach-Object { [pscustomobject]@{ Title = $_.Title; KB = ($_.KBArticleIDs -join ','); Severity = $_.MsrcSeverity; Size = $_.MaxDownloadSize; Reboot = $_.RebootRequired } }
"""
    if progress_cb:
        progress_cb(-1, "Đang tìm kiếm bản cập nhật (có thể mất vài phút)...")
    return run_ps_json(script, timeout=600, cancel_event=cancel_event, as_list=True)


def check_pending_restart() -> CheckResult:
    reasons = []
    if key_exists(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"):
        reasons.append("Component Based Servicing: RebootPending")
    if key_exists(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"):
        reasons.append("Windows Update: RebootRequired")
    pfro = read_value(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager", "PendingFileRenameOperations")
    if pfro:
        reasons.append("PendingFileRenameOperations")
    active = read_value(HKLM, r"SYSTEM\CurrentControlSet\Control\ComputerName\ActiveComputerName", "ComputerName")
    pending = read_value(HKLM, r"SYSTEM\CurrentControlSet\Control\ComputerName\ComputerName", "ComputerName")
    if active and pending and active != pending:
        reasons.append(f"Đổi tên máy: {active} → {pending}")
    if not IS_WINDOWS:
        return CheckResult(MODULE, "Pending Restart", Status.UNKNOWN, "Không phải Windows")
    if any("RebootPending" in r or "RebootRequired" in r or "Đổi tên" in r for r in reasons):
        return CheckResult(MODULE, "Pending Restart", Status.WARNING, "Máy đang chờ khởi động lại", "\n".join(reasons),
                           "Lưu công việc và khởi động lại máy để hoàn tất cập nhật/cài đặt.")
    if reasons:
        return CheckResult(MODULE, "Pending Restart", Status.PASS, "Chỉ có thao tác đổi tên tệp đang chờ (thường do trình cài đặt)",
                           "\n".join(reasons))
    return CheckResult(MODULE, "Pending Restart", Status.PASS, "Không có yêu cầu khởi động lại")


def get_crash_events(days: int = 7, cancel_event=None) -> list[dict]:
    hours = days * 24
    events = []
    events += query_events("System", hours=hours, event_ids=[41, 6008, 1001], max_events=200, cancel_event=cancel_event)
    check_cancel(cancel_event)
    events += query_events("Application", hours=hours, event_ids=[1000, 1002], max_events=300, cancel_event=cancel_event)
    for e in events:
        pid = str(e.get("ProviderName") or "")
        eid = e.get("Id")
        if eid == 41:
            e["Category"] = "Kernel-Power (mất nguồn)"
        elif eid == 6008:
            e["Category"] = "Tắt máy bất thường"
        elif eid == 1001 and ("bugcheck" in pid.lower() or "systemerrorreporting" in pid.lower()):
            e["Category"] = "Blue Screen / BugCheck"
        elif eid == 1001:
            e["Category"] = "Windows Error Reporting"
        elif eid == 1000:
            e["Category"] = "Application Crash"
        elif eid == 1002:
            e["Category"] = "Application Hang"
        else:
            e["Category"] = "Khác"
        e["Hint"] = hint_for(eid, pid)
        m = re.search(r":\s*([^,\r\n:]+?\.exe)", str(e.get("Message") or ""), re.IGNORECASE)
        e["App"] = m.group(1).strip() if m else ""
    events.sort(key=lambda x: x.get("Time") or "", reverse=True)
    return events


def list_crash_dumps() -> list[dict]:
    if not IS_WINDOWS:
        return []
    root = os.environ.get("SystemRoot", r"C:\Windows")
    patterns = [os.path.join(root, "Minidump", "*.dmp"), os.path.join(root, "MEMORY.DMP"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "CrashDumps", "*.dmp")]
    rows = []
    for pat in patterns:
        for path in glob.glob(pat):
            try:
                st = os.stat(path)
                rows.append({"path": path, "size": st.st_size,
                             "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                             "type": "Kernel" if "Minidump" in path or path.upper().endswith("MEMORY.DMP") else "Application"})
            except OSError:
                continue
    rows.sort(key=lambda r: r["modified"], reverse=True)
    return rows


def crash_checks(events: list[dict], dumps: list[dict], days: int, events_ok: bool = True) -> list[CheckResult]:
    if not events_ok:
        results = [CheckResult(MODULE, name, Status.UNKNOWN, "Không đọc được Event Log để đánh giá")
                   for name in ("Blue Screen / BugCheck", "Tắt máy đột ngột", "Application Crash", "Application Hang")]
        return results + _dump_check(dumps)
    results = []
    cats = Counter(e["Category"] for e in events)

    def ev_of(cat):
        return "\n".join(f"{e['Time']} [{e['Id']}] {e.get('App') or e.get('ProviderName')}" for e in events if e["Category"] == cat)[:3000]

    bsod = cats.get("Blue Screen / BugCheck", 0)
    results.append(CheckResult(MODULE, "Blue Screen / BugCheck", Status.FAILED if bsod else Status.PASS,
                               f"{bsod} lần BSOD trong {days} ngày" if bsod else f"Không có BSOD trong {days} ngày",
                               ev_of("Blue Screen / BugCheck"), EVENT_HINTS[1001] if bsod else ""))
    kp = cats.get("Kernel-Power (mất nguồn)", 0) + cats.get("Tắt máy bất thường", 0)
    results.append(CheckResult(MODULE, "Tắt máy đột ngột", Status.WARNING if kp else Status.PASS,
                               f"{kp} lần tắt máy bất thường" if kp else "Không phát hiện",
                               (ev_of("Kernel-Power (mất nguồn)") + "\n" + ev_of("Tắt máy bất thường")).strip(),
                               EVENT_HINTS[41] if kp else ""))
    for cat, eid, limit in (("Application Crash", 1000, 5), ("Application Hang", 1002, 5)):
        n = cats.get(cat, 0)
        apps = Counter(e.get("App") or "?" for e in events if e["Category"] == cat).most_common(5)
        msg = f"{n} sự kiện" + (f" - nhiều nhất: {', '.join(f'{a} ({c})' for a, c in apps)}" if apps else "")
        status = Status.WARNING if n >= limit else Status.PASS
        results.append(CheckResult(MODULE, cat, status, msg if n else "Không phát hiện", ev_of(cat),
                                   EVENT_HINTS[eid] if n else ""))
    return results + _dump_check(dumps)


def _dump_check(dumps: list[dict]) -> list[CheckResult]:
    results = []
    kernel_dumps = [d for d in dumps if d["type"] == "Kernel"]
    if kernel_dumps:
        results.append(CheckResult(MODULE, "Crash Dump Files", Status.WARNING,
                                   f"{len(kernel_dumps)} kernel dump, mới nhất {kernel_dumps[0]['modified']}",
                                   "\n".join(f"{d['path']} ({human_bytes(d['size'])}) - {d['modified']}" for d in dumps[:15]),
                                   "Phân tích bằng WinDbg (!analyze -v) để xác định driver gây lỗi."))
    else:
        results.append(CheckResult(MODULE, "Crash Dump Files", Status.PASS, f"Không có kernel dump ({len(dumps)} app dump)"))
    return results


def run_health_checks(days: int = 7, update_warn_days: int = 45, progress_cb=None, cancel_event=None) -> dict:
    results: list[CheckResult] = []
    data = {"events": [], "dumps": [], "hotfixes": []}

    def step(p, t):
        check_cancel(cancel_event)
        if progress_cb:
            progress_cb(p, t)

    step(5, "Kiểm tra phiên bản Windows...")
    results.append(check_os_version())
    step(15, "Kiểm tra Windows Update...")
    try:
        info = get_update_info(cancel_event)
        data["hotfixes"] = info.get("HotFixes") or []
        if isinstance(data["hotfixes"], dict):
            data["hotfixes"] = [data["hotfixes"]]
        results += check_updates(info, update_warn_days)
    except Exception as exc:  # noqa: BLE001
        results.append(CheckResult(MODULE, "Windows Update Status", Status.UNKNOWN, str(exc)))
    step(35, "Kiểm tra Pending Restart...")
    results.append(check_pending_restart())
    step(50, "Phân tích crash/hang/BSOD trong Event Log...")
    events_ok = True
    try:
        data["events"] = get_crash_events(days, cancel_event)
    except Exception as exc:  # noqa: BLE001
        if exc.__class__.__name__ == "CancelledError":
            raise
        events_ok = False
        results.append(CheckResult(MODULE, "Đọc Event Log", Status.UNKNOWN, str(exc)))
    step(85, "Kiểm tra Crash Dump...")
    data["dumps"] = list_crash_dumps()
    results += crash_checks(data["events"], data["dumps"], days, events_ok)
    data["results"] = results
    if progress_cb:
        progress_cb(100, "Hoàn tất")
    return data
