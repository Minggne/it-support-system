"""MODULE 2 - Thu thập thông tin phần cứng và hệ điều hành."""
from __future__ import annotations

import getpass
import os
import platform
import socket
import time
from datetime import datetime

import psutil

from app.core.utils import fmt_duration, human_bytes, safe_int
from app.windows.powershell_runner import IS_WINDOWS, run_ps_json
from app.windows.registry import HKLM, read_value

_CV = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"

_PS_SYSTEM = r"""
$cs = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$bios = Get-CimInstance Win32_BIOS
$bb = Get-CimInstance Win32_BaseBoard
$gpu = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, AdapterRAM, VideoModeDescription)
$disk = @(Get-CimInstance Win32_DiskDrive | Select-Object Model, Size, InterfaceType, MediaType, SerialNumber)
$ram = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer, Capacity, Speed, PartNumber, DeviceLocator)
[pscustomobject]@{
  Manufacturer = $cs.Manufacturer; Model = $cs.Model; Domain = $cs.Domain; SystemType = $cs.SystemType
  PartOfDomain = $cs.PartOfDomain
  OSCaption = $os.Caption; OSVersion = $os.Version; OSArch = $os.OSArchitecture
  InstallDate = $(if ($os.InstallDate) { $os.InstallDate.ToString('yyyy-MM-dd') })
  CPUName = ("$($cpu.Name)").Trim(); CPUCores = $cpu.NumberOfCores; CPULogical = $cpu.NumberOfLogicalProcessors
  CPUMaxClock = $cpu.MaxClockSpeed; CPUSocket = $cpu.SocketDesignation
  BIOSVendor = $bios.Manufacturer; BIOSVersion = $bios.SMBIOSBIOSVersion
  BIOSDate = $(if ($bios.ReleaseDate) { $bios.ReleaseDate.ToString('yyyy-MM-dd') })
  SerialNumber = $bios.SerialNumber
  BoardManufacturer = $bb.Manufacturer; BoardProduct = $bb.Product; BoardSerial = $bb.SerialNumber
  GPUs = $gpu; Disks = $disk; RAMModules = $ram
}
"""


def get_windows_version() -> dict:
    if IS_WINDOWS:
        build = read_value(HKLM, _CV, "CurrentBuildNumber") or read_value(HKLM, _CV, "CurrentBuild") or "0"
        ubr = read_value(HKLM, _CV, "UBR")
        product = read_value(HKLM, _CV, "ProductName", "Windows") or "Windows"
        display = read_value(HKLM, _CV, "DisplayVersion") or read_value(HKLM, _CV, "ReleaseId") or ""
        edition = read_value(HKLM, _CV, "EditionID", "") or ""
        b = safe_int(build, 0)
        if b >= 22000:  # ProductName vẫn ghi "Windows 10" trên Windows 11
            product = product.replace("Windows 10", "Windows 11")
        return {"product": product, "edition": edition, "display_version": display, "build": b,
                "ubr": ubr, "full_build": f"{build}.{ubr}" if ubr is not None else str(build)}
    return {"product": f"{platform.system()} {platform.release()}", "edition": "",
            "display_version": "", "build": 0, "ubr": None, "full_build": platform.version()}


def get_basic_info() -> dict:
    boot = psutil.boot_time()
    uptime = time.time() - boot
    ver = get_windows_version()
    return {
        "computer": socket.gethostname() or platform.node(),
        "user": getpass.getuser(),
        "domain": os.environ.get("USERDOMAIN", ""),
        "os": f"{ver['product']} {ver['display_version']}".strip(),
        "build": ver["full_build"],
        "arch": platform.machine(),
        "boot_time": datetime.fromtimestamp(boot).strftime("%Y-%m-%d %H:%M:%S"),
        "uptime_seconds": uptime,
        "uptime": fmt_duration(uptime),
        "version": ver,
    }


def collect_system_info(progress_cb=None, cancel_event=None) -> dict[str, list[tuple[str, str]]]:
    basic = get_basic_info()
    ver = basic["version"]
    mem = psutil.virtual_memory()
    freq = None
    try:
        f = psutil.cpu_freq()
        freq = f"{f.max or f.current:.0f} MHz" if f else None
    except Exception:  # noqa: BLE001
        pass
    user = f"{basic['domain']}\\{basic['user']}" if basic["domain"] else basic["user"]
    sections: dict[str, list[tuple[str, str]]] = {
        "Máy tính": [("Computer Name", basic["computer"]), ("Người dùng đăng nhập", user)],
        "Hệ điều hành": [
            ("Phiên bản", ver["product"]), ("Edition", ver["edition"]),
            ("Version", ver["display_version"]), ("Build", ver["full_build"]),
            ("Kiến trúc", basic["arch"]), ("Thời điểm khởi động", basic["boot_time"]),
            ("System Uptime", basic["uptime"]),
        ],
        "CPU": [("Model", platform.processor()), ("Kiến trúc", basic["arch"]),
                ("Số nhân vật lý", psutil.cpu_count(logical=False)), ("Số luồng", psutil.cpu_count()),
                ("Xung nhịp", freq)],
        "Bộ nhớ (RAM)": [("Tổng dung lượng", human_bytes(mem.total)),
                         ("Khả dụng", human_bytes(mem.available)), ("Đang sử dụng", f"{mem.percent:.0f}%")],
    }
    if progress_cb:
        progress_cb(30, "Đang truy vấn WMI/CIM...")
    data, error = None, None
    if IS_WINDOWS:
        try:
            data = run_ps_json(_PS_SYSTEM, timeout=90, cancel_event=cancel_event)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
    if data:
        sections["Máy tính"] += [
            ("Nhà sản xuất", data.get("Manufacturer")), ("Model", data.get("Model")),
            ("Serial Number", data.get("SerialNumber")), ("Loại hệ thống", data.get("SystemType")),
            ("Domain" if data.get("PartOfDomain") else "Workgroup", data.get("Domain")),
        ]
        sections["Hệ điều hành"].insert(0, ("Caption", data.get("OSCaption")))
        sections["Hệ điều hành"].append(("Ngày cài đặt", data.get("InstallDate")))
        clock = data.get("CPUMaxClock")
        sections["CPU"] = [
            ("Model", data.get("CPUName")), ("Kiến trúc", data.get("OSArch") or basic["arch"]),
            ("Số nhân (Core)", data.get("CPUCores")), ("Số luồng (Logical)", data.get("CPULogical")),
            ("Xung nhịp tối đa", f"{clock} MHz" if clock else None), ("Socket", data.get("CPUSocket")),
        ]
        modules = data.get("RAMModules") or []
        if isinstance(modules, dict):
            modules = [modules]
        for m in modules:
            sections["Bộ nhớ (RAM)"].append((
                f"Khe {m.get('DeviceLocator') or '?'}",
                f"{human_bytes(m.get('Capacity'))} · {m.get('Speed') or '?'} MHz · "
                f"{(m.get('Manufacturer') or '').strip()} {(m.get('PartNumber') or '').strip()}".strip(),
            ))
        sections["Bo mạch chủ & BIOS"] = [
            ("Nhà sản xuất bo mạch", data.get("BoardManufacturer")), ("Model bo mạch", data.get("BoardProduct")),
            ("Serial bo mạch", data.get("BoardSerial")), ("BIOS Vendor", data.get("BIOSVendor")),
            ("BIOS Version", data.get("BIOSVersion")), ("BIOS Release Date", data.get("BIOSDate")),
        ]
        gpus = data.get("GPUs") or []
        if isinstance(gpus, dict):
            gpus = [gpus]
        sections["GPU"] = [(g.get("Name") or "GPU",
                            f"Driver {g.get('DriverVersion') or '?'} · VRAM ~{human_bytes(g.get('AdapterRAM'))} · "
                            f"{g.get('VideoModeDescription') or ''}") for g in gpus]
        disks = data.get("Disks") or []
        if isinstance(disks, dict):
            disks = [disks]
        sections["Ổ đĩa vật lý"] = [(d.get("Model") or "Disk",
                                     f"{human_bytes(d.get('Size'))} · {d.get('InterfaceType') or ''} · "
                                     f"SN {(d.get('SerialNumber') or '').strip()}") for d in disks]
    parts = []
    for p in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(p.mountpoint)
            parts.append((p.mountpoint, f"{p.fstype} · {human_bytes(u.total)} · trống {human_bytes(u.free)}"))
        except (PermissionError, OSError):
            parts.append((p.mountpoint, f"{p.fstype} · không truy cập được"))
    sections["Phân vùng (Logical Drive)"] = parts
    if error:
        sections["Ghi chú"] = [("Lỗi truy vấn WMI", error)]
    if progress_cb:
        progress_cb(100, "Hoàn tất")
    # Chuẩn hóa giá trị về chuỗi
    return {k: [(a, "" if b is None else str(b)) for a, b in v] for k, v in sections.items()}
