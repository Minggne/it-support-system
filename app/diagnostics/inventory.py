"""MODULE 10 - Kiểm kê phần cứng và phần mềm."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from app.core.utils import human_bytes, safe_int
from app.diagnostics.system import collect_system_info
from app.windows.powershell_runner import IS_WINDOWS, run_ps_json
from app.windows.registry import HKCU, HKLM, KEY_WOW64_32KEY, KEY_WOW64_64KEY, iter_subkeys, read_all_values

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

_PS_EXTRA = r"""
$mon = @(Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorID -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{
    Manufacturer = (($_.ManufacturerName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) -join '')
    Name = (($_.UserFriendlyName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) -join '')
    Serial = (($_.SerialNumberID | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) -join '') } })
$nic = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Select-Object Name, InterfaceDescription, MacAddress, @{n='LinkSpeed';e={"$($_.LinkSpeed)"}})
$bat = @(Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object Name, EstimatedChargeRemaining, BatteryStatus)
$snd = @(Get-CimInstance Win32_SoundDevice -ErrorAction SilentlyContinue | Select-Object Name, Manufacturer)
[pscustomobject]@{ Monitors = $mon; NICs = $nic; Batteries = $bat; Sound = $snd }
"""


def _fmt_install_date(v) -> str:
    s = str(v or "")
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return s


def get_installed_software(progress_cb=None, cancel_event=None) -> list[dict]:
    sources = [(HKLM, KEY_WOW64_64KEY, "Máy (64-bit)"), (HKLM, KEY_WOW64_32KEY, "Máy (32-bit)"), (HKCU, 0, "Người dùng")]
    seen, rows = set(), []
    for hive, view, scope in sources:
        for sub in iter_subkeys(hive, UNINSTALL, view):
            v = read_all_values(hive, f"{UNINSTALL}\\{sub}", view)
            name = str(v.get("DisplayName") or "").strip()
            if not name or v.get("SystemComponent") == 1 or v.get("ParentKeyName"):
                continue
            version = str(v.get("DisplayVersion") or "").strip()
            key = (name.lower(), version)
            if key in seen:
                continue
            seen.add(key)
            size_kb = safe_int(v.get("EstimatedSize"))
            rows.append({
                "Name": name, "Version": version, "Publisher": str(v.get("Publisher") or "").strip(),
                "InstallDate": _fmt_install_date(v.get("InstallDate")), "Size": size_kb * 1024 if size_kb else None,
                "Scope": scope, "InstallLocation": str(v.get("InstallLocation") or ""),
                "UninstallString": str(v.get("UninstallString") or ""),
            })
    rows.sort(key=lambda r: r["Name"].lower())
    return rows


def get_hardware_inventory(progress_cb=None, cancel_event=None) -> list[dict]:
    if progress_cb:
        progress_cb(10, "Thu thập thông tin hệ thống...")
    rows = []
    for section, pairs in collect_system_info(cancel_event=cancel_event).items():
        for k, v in pairs:
            rows.append({"Category": section, "Item": k, "Detail": v})
    if IS_WINDOWS:
        if progress_cb:
            progress_cb(60, "Thu thập màn hình, card mạng, pin...")
        try:
            extra = run_ps_json(_PS_EXTRA, timeout=60, cancel_event=cancel_event) or {}
        except Exception as exc:  # noqa: BLE001
            extra = {}
            rows.append({"Category": "Ghi chú", "Item": "Lỗi thu thập bổ sung", "Detail": str(exc)})

        def items(key):
            v = extra.get(key) or []
            return [v] if isinstance(v, dict) else v

        for m in items("Monitors"):
            rows.append({"Category": "Màn hình", "Item": m.get("Name") or "Monitor",
                         "Detail": f"{m.get('Manufacturer', '')} · SN {m.get('Serial', '')}"})
        for n in items("NICs"):
            rows.append({"Category": "Card mạng vật lý", "Item": n.get("Name"),
                         "Detail": f"{n.get('InterfaceDescription')} · MAC {n.get('MacAddress')} · {n.get('LinkSpeed')}"})
        for b in items("Batteries"):
            rows.append({"Category": "Pin", "Item": b.get("Name") or "Battery",
                         "Detail": f"Còn {b.get('EstimatedChargeRemaining')}% · Status {b.get('BatteryStatus')}"})
        for s in items("Sound"):
            rows.append({"Category": "Âm thanh", "Item": s.get("Name"), "Detail": s.get("Manufacturer") or ""})
    if progress_cb:
        progress_cb(100, "Hoàn tất")
    return rows


def export_rows(rows: list[dict], path: str, columns: list[str] | None = None) -> str:
    p = Path(path)
    columns = columns or (list(rows[0].keys()) if rows else [])
    if p.suffix.lower() == ".json":
        p.write_text(json.dumps(rows, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    else:
        with p.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    return str(p)


def diff_software(old: list[dict], new: list[dict]) -> list[dict]:
    o = {r["Name"]: r for r in old}
    n = {r["Name"]: r for r in new}
    out = []
    for name in sorted(set(o) | set(n), key=str.lower):
        if name not in o:
            out.append({"Change": "Mới cài", "Name": name, "Old": "", "New": n[name].get("Version", "")})
        elif name not in n:
            out.append({"Change": "Đã gỡ", "Name": name, "Old": o[name].get("Version", ""), "New": ""})
        elif o[name].get("Version") != n[name].get("Version"):
            out.append({"Change": "Đổi phiên bản", "Name": name, "Old": o[name].get("Version", ""), "New": n[name].get("Version", "")})
    return out


def software_size_text(r: dict) -> str:
    return human_bytes(r.get("Size")) if r.get("Size") else ""
