"""MODULE 5 - Kiểm tra ổ đĩa và dung lượng lưu trữ."""
from __future__ import annotations

import heapq
import os
import stat
import time
from pathlib import Path

import psutil

from app.core.models import CheckResult, Status, check_cancel
from app.core.utils import human_bytes, safe_int
from app.windows.powershell_runner import IS_WINDOWS, run_ps_json

MODULE = "Lưu trữ"


def get_logical_drives() -> list[dict]:
    rows = []
    for p in psutil.disk_partitions(all=False):
        if IS_WINDOWS and "cdrom" in p.opts.lower():
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except (PermissionError, OSError):
            continue
        rows.append({"mount": p.mountpoint, "device": p.device, "fstype": p.fstype, "opts": p.opts,
                     "total": u.total, "used": u.used, "free": u.free, "percent": u.percent})
    return rows


def get_physical_disks(cancel_event=None) -> list[dict]:
    if not IS_WINDOWS:
        return []
    script = ("Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, SerialNumber, Size, "
              "@{n='MediaType';e={\"$($_.MediaType)\"}}, @{n='BusType';e={\"$($_.BusType)\"}}, "
              "@{n='HealthStatus';e={\"$($_.HealthStatus)\"}}, "
              "@{n='OperationalStatus';e={($_.OperationalStatus | ForEach-Object { \"$_\" }) -join ', '}}")
    try:
        return run_ps_json(script, timeout=60, cancel_event=cancel_event, as_list=True)
    except Exception:  # noqa: BLE001
        script = "Get-CimInstance Win32_DiskDrive | Select-Object @{n='FriendlyName';e={$_.Model}}, SerialNumber, Size, @{n='MediaType';e={$_.MediaType}}, @{n='BusType';e={$_.InterfaceType}}, @{n='HealthStatus';e={$_.Status}}"
        return run_ps_json(script, timeout=60, cancel_event=cancel_event, as_list=True)


def get_volumes(cancel_event=None) -> list[dict]:
    if not IS_WINDOWS:
        return []
    script = ("Get-Volume | Where-Object { $_.DriveLetter } | Select-Object DriveLetter, FileSystemLabel, FileSystem, "
              "@{n='DriveType';e={\"$($_.DriveType)\"}}, @{n='HealthStatus';e={\"$($_.HealthStatus)\"}}, "
              "@{n='OperationalStatus';e={\"$($_.OperationalStatus)\"}}, Size, SizeRemaining")
    return run_ps_json(script, timeout=60, cancel_event=cancel_event, as_list=True)


def get_smart(cancel_event=None) -> list[dict]:
    """Thông tin độ tin cậy (SMART) - cần quyền Admin và thiết bị hỗ trợ."""
    if not IS_WINDOWS:
        return []
    script = r"""
Get-PhysicalDisk | ForEach-Object {
  $d = $_
  $r = $d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
  [pscustomobject]@{ Disk = $d.FriendlyName; Temperature = $r.Temperature; TemperatureMax = $r.TemperatureMax
    Wear = $r.Wear; PowerOnHours = $r.PowerOnHours; ReadErrorsTotal = $r.ReadErrorsTotal
    ReadErrorsUncorrected = $r.ReadErrorsUncorrected; WriteErrorsTotal = $r.WriteErrorsTotal
    WriteErrorsUncorrected = $r.WriteErrorsUncorrected; StartStopCycleCount = $r.StartStopCycleCount }
}
"""
    rows = run_ps_json(script, timeout=60, cancel_event=cancel_event, as_list=True)
    try:
        fp = run_ps_json("Get-CimInstance -Namespace root\\wmi -ClassName MSStorageDriver_FailurePredictStatus "
                         "-ErrorAction Stop | Select-Object InstanceName, PredictFailure, Reason",
                         timeout=30, as_list=True)
    except Exception:  # noqa: BLE001
        fp = []
    for r in rows:
        r["PredictFailure"] = None
    if fp:
        any_fail = any(x.get("PredictFailure") for x in fp)
        for r in rows:
            r["PredictFailure"] = any_fail
    return rows


def collect_storage(progress_cb=None, cancel_event=None) -> dict:
    data = {"drives": get_logical_drives(), "physical": [], "volumes": [], "smart": [], "errors": []}
    steps = [("physical", get_physical_disks, "Ổ đĩa vật lý"), ("volumes", get_volumes, "Volume / Filesystem"),
             ("smart", get_smart, "SMART")]
    for i, (key, fn, label) in enumerate(steps):
        check_cancel(cancel_event)
        if progress_cb:
            progress_cb(int((i + 1) * 100 / (len(steps) + 1)), f"Đang đọc {label}...")
        try:
            data[key] = fn(cancel_event)
        except Exception as exc:  # noqa: BLE001
            data["errors"].append(f"{label}: {exc}")
    return data


def storage_checks(data: dict, disk_warn: float = 85, disk_fail: float = 95) -> list[CheckResult]:
    results = []
    for d in data.get("drives", []):
        pct = d["percent"]
        ev = f"Tổng {human_bytes(d['total'])}, đã dùng {human_bytes(d['used'])}, trống {human_bytes(d['free'])}"
        name = f"Dung lượng {d['mount']}"
        if pct >= disk_fail:
            results.append(CheckResult(MODULE, name, Status.FAILED, f"Ổ đĩa gần đầy ({pct:.0f}%)", ev,
                                       "Dọn Temporary Files, gỡ phần mềm không dùng, chạy Disk Cleanup / Storage Sense."))
        elif pct >= disk_warn:
            results.append(CheckResult(MODULE, name, Status.WARNING, f"Ổ đĩa sắp đầy ({pct:.0f}%)", ev,
                                       "Dọn dẹp tệp tạm và tìm thư mục chiếm nhiều dung lượng."))
        else:
            results.append(CheckResult(MODULE, name, Status.PASS, f"Đã dùng {pct:.0f}%", ev))
    for p in data.get("physical", []):
        health = str(p.get("HealthStatus") or "").lower()
        name = f"Sức khỏe ổ {p.get('FriendlyName')}"
        ev = f"Health: {p.get('HealthStatus')}, Operational: {p.get('OperationalStatus')}, {p.get('MediaType')}/{p.get('BusType')}"
        if health in ("healthy", "ok", "0"):
            results.append(CheckResult(MODULE, name, Status.PASS, "Healthy", ev))
        elif health in ("warning", "1", "pred fail"):
            results.append(CheckResult(MODULE, name, Status.WARNING, f"Trạng thái {p.get('HealthStatus')}", ev,
                                       "Sao lưu dữ liệu ngay và theo dõi ổ đĩa, cân nhắc thay thế."))
        elif health:
            results.append(CheckResult(MODULE, name, Status.FAILED, f"Trạng thái {p.get('HealthStatus')}", ev,
                                       "Sao lưu dữ liệu ngay lập tức và thay ổ đĩa."))
    for v in data.get("volumes", []):
        health = str(v.get("HealthStatus") or "").lower()
        if health and health not in ("healthy", "0"):
            results.append(CheckResult(MODULE, f"Filesystem {v.get('DriveLetter')}:", Status.WARNING,
                                       f"Volume {v.get('HealthStatus')} ({v.get('FileSystem')})", str(v),
                                       f"Chạy 'chkdsk {v.get('DriveLetter')}: /scan' với quyền Admin."))
    for s in data.get("smart", []):
        name = f"SMART {s.get('Disk')}"
        issues = []
        if safe_int(s.get("ReadErrorsUncorrected"), 0) or safe_int(s.get("WriteErrorsUncorrected"), 0):
            issues.append("có lỗi đọc/ghi không sửa được")
        if s.get("PredictFailure"):
            issues.append("SMART dự đoán hỏng")
        wear = safe_int(s.get("Wear"))
        if wear is not None and wear >= 80:
            issues.append(f"mức hao mòn {wear}%")
        temp = safe_int(s.get("Temperature"))
        if temp and temp >= 60:
            issues.append(f"nhiệt độ {temp}°C")
        ev = ", ".join(f"{k}={v}" for k, v in s.items() if v not in (None, "") and k != "Disk")
        if not ev:
            continue  # thiết bị không cung cấp số liệu
        if issues:
            critical = any("không sửa được" in i or "dự đoán" in i for i in issues)
            status = Status.FAILED if critical else Status.WARNING
            results.append(CheckResult(MODULE, name, status, "; ".join(issues), ev, "Sao lưu dữ liệu, kiểm tra/thay ổ đĩa."))
        else:
            results.append(CheckResult(MODULE, name, Status.PASS, "Không phát hiện bất thường", ev))
    for err in data.get("errors", []):
        results.append(CheckResult(MODULE, "Thu thập dữ liệu ổ đĩa", Status.UNKNOWN, err, "",
                                   "Một số thông tin (SMART) cần chạy ứng dụng với quyền Administrator."))
    return results


# ----------------------------------------------------------- Phân tích dung lượng
def _is_link(entry, st) -> bool:
    if entry.is_symlink():
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(IS_WINDOWS and attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def find_large_items(root: str, top_n: int = 30, depth: int = 3, progress_cb=None, cancel_event=None) -> dict:
    root_path = Path(root)
    root_depth = len(root_path.parts)
    files_heap: list[tuple[int, str]] = []
    dir_sizes: dict[str, int] = {}
    stack = [str(root_path)]
    count = errors = 0
    last = time.monotonic()
    while stack:
        check_cancel(cancel_event)
        current = stack.pop()
        try:
            it = os.scandir(current)
        except OSError:
            errors += 1
            continue
        with it:
            for entry in it:
                try:
                    st = entry.stat(follow_symlinks=False)
                    if _is_link(entry, st):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                        continue
                    size = st.st_size
                except OSError:
                    errors += 1
                    continue
                count += 1
                if len(files_heap) < top_n:
                    heapq.heappush(files_heap, (size, entry.path))
                elif size > files_heap[0][0]:
                    heapq.heapreplace(files_heap, (size, entry.path))
                parent = Path(entry.path).parent
                parts = parent.parts
                for lvl in range(root_depth + 1, min(len(parts), root_depth + depth) + 1):
                    key = str(Path(*parts[:lvl]))
                    dir_sizes[key] = dir_sizes.get(key, 0) + size
        if progress_cb and time.monotonic() - last > 0.5:
            last = time.monotonic()
            progress_cb(-1, f"Đã quét {count:,} tệp... ({current[:80]})")
    files = sorted(files_heap, reverse=True)
    folders = heapq.nlargest(top_n, dir_sizes.items(), key=lambda x: x[1])
    return {"files": [(p, s) for s, p in files], "folders": folders, "scanned": count, "errors": errors}


# ----------------------------------------------------------- Temporary Files
def temp_locations() -> list[str]:
    locs = []
    for env in ("TEMP", "TMP"):
        v = os.environ.get(env)
        if v and v not in locs:
            locs.append(v)
    if IS_WINDOWS:
        win_temp = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp")
        locs.append(win_temp)
    elif "/tmp" not in locs:
        locs.append("/tmp")
    return [p for p in dict.fromkeys(locs) if os.path.isdir(p)]


def _iter_files(root: str):
    for dirpath, _dirs, files in os.walk(root, onerror=lambda e: None):
        for f in files:
            yield os.path.join(dirpath, f)


def scan_temp(min_age_hours: float = 24, progress_cb=None, cancel_event=None) -> list[dict]:
    cutoff = time.time() - min_age_hours * 3600
    result = []
    for loc in temp_locations():
        total = count = old_size = old_count = 0
        for path in _iter_files(loc):
            check_cancel(cancel_event)
            try:
                st = os.stat(path)
            except OSError:
                continue
            total += st.st_size
            count += 1
            if st.st_mtime < cutoff:
                old_size += st.st_size
                old_count += 1
        result.append({"path": loc, "files": count, "size": total, "old_files": old_count, "old_size": old_size})
    return result


def clean_temp(min_age_hours: float = 24, progress_cb=None, cancel_event=None) -> dict:
    """Xóa tệp tạm cũ hơn min_age_hours; bỏ qua tệp đang được sử dụng."""
    cutoff = time.time() - min_age_hours * 3600
    deleted = freed = errors = 0
    for loc in temp_locations():
        for path in list(_iter_files(loc)):
            check_cancel(cancel_event)
            try:
                st = os.stat(path)
                if st.st_mtime >= cutoff:
                    continue
                os.remove(path)
                deleted += 1
                freed += st.st_size
                if progress_cb and deleted % 200 == 0:
                    progress_cb(-1, f"Đã xóa {deleted} tệp ({human_bytes(freed)})")
            except OSError:
                errors += 1
        for dirpath, _dirs, _files in sorted(os.walk(loc), key=lambda x: len(x[0]), reverse=True):
            if dirpath == loc:
                continue
            try:
                os.rmdir(dirpath)
            except OSError:
                pass
    return {"deleted": deleted, "freed": freed, "errors": errors}
