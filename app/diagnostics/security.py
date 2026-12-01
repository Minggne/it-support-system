"""MODULE 6 - Kiểm tra trạng thái bảo mật Windows."""
from __future__ import annotations

from app.core.models import CheckResult, Status, check_cancel
from app.core.permissions import is_admin
from app.core.utils import safe_int
from app.windows.powershell_runner import IS_WINDOWS, run_command, run_ps_json
from app.windows.registry import HKLM, key_exists, read_value

MODULE = "Bảo mật"
NEED_ADMIN = "Chạy ứng dụng với quyền Administrator để đọc thông tin này."


def _unknown(name, exc, rec=""):
    return CheckResult(MODULE, name, Status.UNKNOWN, f"Không đọc được: {exc}", "", rec)


def decode_product_state(state) -> dict:
    h = f"{safe_int(state, 0):06x}"
    return {"enabled": h[2:4] in ("10", "11"), "up_to_date": h[4:6] == "00", "hex": h}


def get_av_products() -> list[dict]:
    if not IS_WINDOWS:
        return []
    rows = run_ps_json("Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction Stop | "
                       "Select-Object displayName, productState, pathToSignedProductExe", timeout=30, as_list=True)
    out = []
    for r in rows:
        st = decode_product_state(r.get("productState"))
        out.append({"name": r.get("displayName") or "", "enabled": st["enabled"], "up_to_date": st["up_to_date"],
                    "path": r.get("pathToSignedProductExe") or ""})
    return out


def check_defender() -> CheckResult:
    name = "Windows Defender / Antivirus"
    try:
        av = get_av_products()
    except Exception:  # noqa: BLE001
        av = []
    third = [p for p in av if "defender" not in p["name"].lower() and p["enabled"]]
    av_ev = "\n".join(f"Security Center: {p['name']} - {'Bật' if p['enabled'] else 'Tắt'}, "
                      f"{'đã cập nhật' if p['up_to_date'] else 'chưa cập nhật'}" for p in av)
    try:
        d = run_ps_json("Get-MpComputerStatus | Select-Object AMServiceEnabled, AntivirusEnabled, RealTimeProtectionEnabled, "
                        "BehaviorMonitorEnabled, IsTamperProtected, AntivirusSignatureAge, QuickScanAge, AMRunningMode, "
                        "@{n='SignatureUpdated';e={ if ($_.AntivirusSignatureLastUpdated) { $_.AntivirusSignatureLastUpdated.ToString('yyyy-MM-dd HH:mm') } }}",
                        timeout=45)
    except Exception as exc:  # noqa: BLE001
        d, err = None, str(exc)
    else:
        err = ""
    if d:
        ev = "\n".join(f"{k}: {v}" for k, v in d.items()) + ("\n" + av_ev if av_ev else "")
        rtp = bool(d.get("RealTimeProtectionEnabled")) and bool(d.get("AntivirusEnabled"))
        sig_age = safe_int(d.get("AntivirusSignatureAge"), 0)
        if rtp:
            if sig_age > 7:
                return CheckResult(MODULE, name, Status.WARNING, f"Defender bật nhưng định nghĩa virus đã cũ {sig_age} ngày", ev,
                                   "Cập nhật signature: Windows Security > Virus & threat protection > Check for updates.")
            return CheckResult(MODULE, name, Status.PASS, "Microsoft Defender đang bảo vệ thời gian thực", ev)
        if third:
            return CheckResult(MODULE, name, Status.PASS,
                               f"Defender ở chế độ {d.get('AMRunningMode') or 'thụ động'}; đang dùng {', '.join(p['name'] for p in third)}", ev)
        return CheckResult(MODULE, name, Status.FAILED, "Real-time Protection đang TẮT và không có antivirus khác", ev,
                           "Bật Real-time protection trong Windows Security hoặc cài đặt phần mềm antivirus hợp lệ.")
    if third:
        return CheckResult(MODULE, name, Status.PASS, f"Đang dùng {', '.join(p['name'] for p in third)}", av_ev)
    return _unknown(name, err or "không có dữ liệu")


def check_firewall() -> CheckResult:
    name = "Windows Firewall"
    try:
        rows = run_ps_json("Get-NetFirewallProfile | Select-Object Name, @{n='Enabled';e={\"$($_.Enabled)\"}}, "
                           "@{n='DefaultInboundAction';e={\"$($_.DefaultInboundAction)\"}}", timeout=30, as_list=True)
    except Exception as exc:  # noqa: BLE001
        return _unknown(name, exc)
    ev = "\n".join(f"{r['Name']}: {'Bật' if r['Enabled'] == 'True' else 'Tắt'} (Inbound: {r.get('DefaultInboundAction')})" for r in rows)
    off = [r["Name"] for r in rows if r.get("Enabled") != "True"]
    if not rows:
        return _unknown(name, "không có dữ liệu")
    if not off:
        return CheckResult(MODULE, name, Status.PASS, "Tất cả profile (Domain/Private/Public) đang bật", ev)
    if len(off) == len(rows):
        return CheckResult(MODULE, name, Status.FAILED, "Firewall đang tắt trên tất cả profile", ev,
                           "Bật lại Windows Firewall: Windows Security > Firewall & network protection.")
    return CheckResult(MODULE, name, Status.WARNING, f"Firewall tắt ở profile: {', '.join(off)}", ev,
                       "Bật Firewall cho các profile còn tắt, đặc biệt là Public.")


def check_secure_boot() -> CheckResult:
    name = "Secure Boot"
    path = r"SYSTEM\CurrentControlSet\Control\SecureBoot\State"
    if not IS_WINDOWS:
        return _unknown(name, "không phải Windows")
    if not key_exists(HKLM, path):
        return CheckResult(MODULE, name, Status.WARNING, "Không hỗ trợ (có thể đang dùng Legacy BIOS)", "",
                           "Chuyển sang UEFI và bật Secure Boot trong BIOS/UEFI (cần thiết cho Windows 11).")
    v = read_value(HKLM, path, "UEFISecureBootEnabled")
    if v == 1:
        return CheckResult(MODULE, name, Status.PASS, "Secure Boot đang bật", "UEFISecureBootEnabled = 1")
    return CheckResult(MODULE, name, Status.WARNING, "Secure Boot đang tắt", f"UEFISecureBootEnabled = {v}",
                       "Bật Secure Boot trong cài đặt UEFI firmware.")


def check_tpm(admin: bool) -> CheckResult:
    name = "TPM"
    if not IS_WINDOWS:
        return _unknown(name, "không phải Windows")
    if admin:
        try:
            d = run_ps_json("Get-Tpm | Select-Object TpmPresent, TpmReady, TpmEnabled, TpmActivated, ManufacturerIdTxt, ManufacturerVersion", timeout=30)
            ev = "\n".join(f"{k}: {v}" for k, v in (d or {}).items())
            if d and d.get("TpmPresent") and d.get("TpmReady"):
                return CheckResult(MODULE, name, Status.PASS, "TPM có sẵn và sẵn sàng", ev)
            if d and d.get("TpmPresent"):
                return CheckResult(MODULE, name, Status.WARNING, "TPM có nhưng chưa sẵn sàng", ev, "Khởi tạo TPM qua tpm.msc hoặc bật trong UEFI.")
            return CheckResult(MODULE, name, Status.WARNING, "Không phát hiện TPM", ev, "Bật TPM/PTT/fTPM trong UEFI.")
        except Exception:  # noqa: BLE001
            pass
    try:
        _, out, _ = run_command(["tpmtool", "getdeviceinformation"], timeout=30)
        info = {}
        for line in out.splitlines():
            line = line.strip().lstrip("-")
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip()] = v.strip()
        present = next((v for k, v in info.items() if "present" in k.lower()), None)
        version = next((v for k, v in info.items() if "version" in k.lower()), "")
        ev = "\n".join(f"{k}: {v}" for k, v in info.items())
        if present and present.lower() == "true":
            status = Status.PASS if version.startswith("2") else Status.WARNING
            return CheckResult(MODULE, name, status, f"TPM {version} có sẵn", ev,
                               "" if status == Status.PASS else "Windows 11 yêu cầu TPM 2.0.")
        if present:
            return CheckResult(MODULE, name, Status.WARNING, "Không phát hiện TPM", ev, "Bật TPM/PTT/fTPM trong UEFI.")
    except Exception:  # noqa: BLE001
        pass
    return CheckResult(MODULE, name, Status.UNKNOWN, "Không đọc được trạng thái TPM", "", NEED_ADMIN)


BITLOCKER_SHELL = {1: "Bật", 2: "Tắt", 3: "Đang mã hóa", 4: "Đang giải mã", 5: "Tạm dừng", 6: "Bật (đã khóa)"}


def check_bitlocker(admin: bool) -> CheckResult:
    name = "BitLocker (ổ hệ thống)"
    if not IS_WINDOWS:
        return _unknown(name, "không phải Windows")
    import os
    sysdrive = os.environ.get("SystemDrive", "C:")
    if admin:
        try:
            rows = run_ps_json("Get-BitLockerVolume | Select-Object MountPoint, @{n='VolumeStatus';e={\"$($_.VolumeStatus)\"}}, "
                               "@{n='ProtectionStatus';e={\"$($_.ProtectionStatus)\"}}, EncryptionPercentage", timeout=45, as_list=True)
            ev = "\n".join(f"{r['MountPoint']}: {r['VolumeStatus']}, Protection {r['ProtectionStatus']}, {r.get('EncryptionPercentage')}%" for r in rows)
            sysrow = next((r for r in rows if str(r.get("MountPoint", "")).upper().startswith(sysdrive.upper())), None)
            if sysrow and sysrow.get("ProtectionStatus") == "On":
                return CheckResult(MODULE, name, Status.PASS, f"{sysdrive} đã được mã hóa và bảo vệ", ev)
            if sysrow:
                return CheckResult(MODULE, name, Status.WARNING, f"{sysdrive}: {sysrow.get('VolumeStatus')}, Protection {sysrow.get('ProtectionStatus')}", ev,
                                   "Bật BitLocker/Device Encryption để bảo vệ dữ liệu khi mất máy (sao lưu Recovery Key).")
        except Exception:  # noqa: BLE001
            pass
    try:
        rows = run_ps_json("$sh = New-Object -ComObject Shell.Application\n"
                           "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { [pscustomobject]@{ "
                           "MountPoint = $_.DeviceID; Protection = $sh.NameSpace($_.DeviceID + '\\').Self.ExtendedProperty('System.Volume.BitLockerProtection') } }",
                           timeout=45, as_list=True)
    except Exception as exc:  # noqa: BLE001
        return _unknown(name, exc, NEED_ADMIN)
    ev = "\n".join(f"{r['MountPoint']}: {BITLOCKER_SHELL.get(safe_int(r.get('Protection')), 'Không hỗ trợ / không xác định')}" for r in rows)
    sysrow = next((r for r in rows if str(r.get("MountPoint", "")).upper() == sysdrive.upper()), None)
    val = safe_int(sysrow.get("Protection")) if sysrow else None
    if val in (1, 3, 6):
        return CheckResult(MODULE, name, Status.PASS, f"{sysdrive}: {BITLOCKER_SHELL[val]}", ev)
    if val in (2, 4, 5):
        return CheckResult(MODULE, name, Status.WARNING, f"{sysdrive}: BitLocker {BITLOCKER_SHELL[val]}", ev,
                           "Bật BitLocker/Device Encryption (Windows Home có thể chỉ hỗ trợ Device Encryption).")
    return CheckResult(MODULE, name, Status.UNKNOWN, "Không xác định được trạng thái BitLocker", ev, NEED_ADMIN)


def check_uac() -> CheckResult:
    name = "User Account Control (UAC)"
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    lua = read_value(HKLM, path, "EnableLUA")
    consent = read_value(HKLM, path, "ConsentPromptBehaviorAdmin")
    secure = read_value(HKLM, path, "PromptOnSecureDesktop")
    ev = f"EnableLUA={lua}, ConsentPromptBehaviorAdmin={consent}, PromptOnSecureDesktop={secure}"
    if lua is None:
        return _unknown(name, "không đọc được registry")
    if lua == 0:
        return CheckResult(MODULE, name, Status.FAILED, "UAC đang bị vô hiệu hóa", ev, "Bật lại UAC (EnableLUA=1) và khởi động lại máy.")
    if consent == 0:
        return CheckResult(MODULE, name, Status.WARNING, "UAC không hỏi xác nhận khi nâng quyền", ev,
                           "Đặt mức UAC về mặc định trong Control Panel > User Account Control Settings.")
    return CheckResult(MODULE, name, Status.PASS, "UAC đang bật", ev)


def check_rdp() -> CheckResult:
    name = "Remote Desktop"
    deny = read_value(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections")
    nla = read_value(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp", "UserAuthentication")
    ev = f"fDenyTSConnections={deny}, UserAuthentication(NLA)={nla}"
    if deny is None:
        return _unknown(name, "không đọc được registry")
    if deny == 1:
        return CheckResult(MODULE, name, Status.PASS, "Remote Desktop đang tắt", ev)
    if nla == 0:
        return CheckResult(MODULE, name, Status.WARNING, "RDP bật nhưng không yêu cầu NLA", ev,
                           "Bật Network Level Authentication hoặc tắt RDP nếu không cần thiết.")
    return CheckResult(MODULE, name, Status.PASS, "RDP đang bật (có NLA) - đảm bảo đây là chủ đích", ev)


def run_security_checks(progress_cb=None, cancel_event=None) -> list[CheckResult]:
    admin = is_admin()
    checks = [("Defender / Antivirus", check_defender), ("Firewall", check_firewall), ("Secure Boot", check_secure_boot),
              ("TPM", lambda: check_tpm(admin)), ("BitLocker", lambda: check_bitlocker(admin)),
              ("UAC", check_uac), ("Remote Desktop", check_rdp)]
    results = []
    for i, (label, fn) in enumerate(checks):
        check_cancel(cancel_event)
        if progress_cb:
            progress_cb(int(i * 100 / len(checks)), f"Đang kiểm tra {label}...")
        try:
            results.append(fn())
        except Exception as exc:  # noqa: BLE001
            results.append(_unknown(label, exc))
    if progress_cb:
        progress_cb(100, "Hoàn tất")
    return results
