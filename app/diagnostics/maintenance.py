"""MODULE 11 - Các thao tác bảo trì (mỗi thao tác đều cần xác nhận trước khi chạy)."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field

from app.windows.powershell_runner import IS_WINDOWS, CommandError, run_command, run_command_stream, system32_path


@dataclass
class MaintenanceAction:
    key: str
    name: str
    icon: str
    description: str
    permission: str
    impact: str
    kind: str = "command"            # command | open | internal
    command: list[str] = field(default_factory=list)
    target: str = ""
    requires_admin: bool = False
    stream: bool = True
    timeout: int = 900
    danger: bool = False


ACTIONS: list[MaintenanceAction] = [
    MaintenanceAction("flush_dns", "Flush DNS Cache", "🧹", "Xóa bộ nhớ đệm phân giải DNS (ipconfig /flushdns).",
                      "Người dùng thường", "Các tên miền sẽ được phân giải lại ở lần truy cập tới. Không ảnh hưởng dữ liệu.",
                      command=["ipconfig", "/flushdns"], timeout=60),
    MaintenanceAction("network_check", "Kiểm tra kết nối mạng", "🌐", "Chạy quy trình chẩn đoán mạng 6 bước.",
                      "Người dùng thường", "Chỉ đọc - gửi ping/DNS/TCP thử nghiệm.", kind="internal"),
    MaintenanceAction("open_ncpa", "Network Connections", "🔌", "Mở cửa sổ Network Connections (ncpa.cpl).",
                      "Người dùng thường", "Chỉ mở công cụ của Windows.", kind="open", target="ncpa.cpl"),
    MaintenanceAction("open_devmgmt", "Device Manager", "🧩", "Mở Device Manager để kiểm tra thiết bị và driver.",
                      "Người dùng thường (thay đổi driver cần Admin)", "Chỉ mở công cụ của Windows.", kind="open", target="devmgmt.msc"),
    MaintenanceAction("open_wu", "Windows Update", "🔄", "Mở trang Windows Update trong Settings.",
                      "Người dùng thường", "Chỉ mở công cụ của Windows.", kind="open", target="ms-settings:windowsupdate"),
    MaintenanceAction("open_security", "Windows Security", "🛡", "Mở ứng dụng Windows Security.",
                      "Người dùng thường", "Chỉ mở công cụ của Windows.", kind="open", target="windowsdefender:"),
    MaintenanceAction("open_services", "Services Management", "⚙", "Mở công cụ quản lý dịch vụ (services.msc).",
                      "Người dùng thường (thay đổi cần Admin)", "Chỉ mở công cụ của Windows.", kind="open", target="services.msc"),
    MaintenanceAction("open_diskmgmt", "Disk Management", "💽", "Mở Disk Management (diskmgmt.msc).",
                      "Administrator (Windows sẽ hiện UAC)", "Chỉ mở công cụ. Thao tác phân vùng có thể gây mất dữ liệu.",
                      kind="open", target="diskmgmt.msc"),
    MaintenanceAction("sfc_verify", "SFC - Kiểm tra (verifyonly)", "🔍",
                      "Kiểm tra tính toàn vẹn tệp hệ thống, KHÔNG sửa (sfc /verifyonly). Mất 5-15 phút.",
                      "Administrator", "Chỉ đọc. Tốn CPU/Disk trong lúc chạy.",
                      command=["sfc.exe", "/verifyonly"], requires_admin=True, stream=False, timeout=3600),
    MaintenanceAction("sfc_scannow", "SFC - Quét và sửa (scannow)", "🛠",
                      "Quét và tự động thay thế tệp hệ thống bị hỏng (sfc /scannow).",
                      "Administrator", "Có thể thay thế tệp hệ thống. Nên khởi động lại sau khi hoàn tất.",
                      command=["sfc.exe", "/scannow"], requires_admin=True, stream=False, timeout=3600, danger=True),
    MaintenanceAction("dism_check", "DISM - CheckHealth", "🩺", "Kiểm tra nhanh cờ hỏng của Windows image.",
                      "Administrator", "Chỉ đọc, chạy nhanh (< 1 phút).",
                      command=["dism.exe", "/Online", "/Cleanup-Image", "/CheckHealth"], requires_admin=True, timeout=600),
    MaintenanceAction("dism_scan", "DISM - ScanHealth", "🔬", "Quét sâu Windows component store (5-20 phút).",
                      "Administrator", "Chỉ đọc. Tốn CPU/Disk trong lúc chạy.",
                      command=["dism.exe", "/Online", "/Cleanup-Image", "/ScanHealth"], requires_admin=True, timeout=3600),
    MaintenanceAction("dism_restore", "DISM - RestoreHealth", "♻",
                      "Sửa Windows image bằng tệp tải từ Windows Update.",
                      "Administrator + Internet", "Thay đổi component store, tải dữ liệu từ Internet. Có thể mất 10-30 phút.",
                      command=["dism.exe", "/Online", "/Cleanup-Image", "/RestoreHealth"], requires_admin=True, timeout=5400, danger=True),
    MaintenanceAction("clean_temp", "Dọn dẹp Temporary Files", "🗑",
                      "Xóa tệp tạm cũ hơn 24 giờ trong %TEMP% và C:\\Windows\\Temp.",
                      "Người dùng thường (Windows\\Temp cần Admin)", "Xóa vĩnh viễn tệp tạm. Tệp đang được dùng sẽ được bỏ qua.",
                      kind="internal", danger=True),
    MaintenanceAction("recheck", "Kiểm tra lại hệ thống", "✅", "Chạy Quick System Check sau khi bảo trì.",
                      "Người dùng thường", "Chỉ đọc, kết quả được lưu vào lịch sử.", kind="internal"),
]

ACTIONS_BY_KEY = {a.key: a for a in ACTIONS}


def open_target(target: str) -> None:
    if IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", target])  # noqa: S603,S607


def run_action(action: MaintenanceAction, progress_cb=None, cancel_event=None) -> dict:
    if not IS_WINDOWS:
        raise CommandError("Thao tác này chỉ hỗ trợ trên Windows")
    args = list(action.command)
    args[0] = system32_path(args[0])

    def emit(line):
        if progress_cb:
            progress_cb(-1, line)

    emit("> " + " ".join(action.command))
    if action.stream:
        code = run_command_stream(args, emit, timeout=action.timeout, cancel_event=cancel_event)
        output = ""
    else:
        emit("Đang chạy, vui lòng chờ (không có output trực tiếp cho lệnh này)...")
        code, out, err = run_command(args, timeout=action.timeout, cancel_event=cancel_event)
        output = (out or "") + (err or "")
        for line in output.splitlines():
            if line.strip():
                emit(line.strip())
    emit(f"Hoàn tất với mã thoát {code}")
    return {"code": code, "output": output}
