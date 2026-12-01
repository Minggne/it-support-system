"""Điều phối Quick System Check và Full System Diagnostics."""
from __future__ import annotations

import logging
from datetime import datetime

import psutil

from app.core.models import CancelledError, CheckResult, Status, check_cancel
from app.diagnostics import event_logs, network, performance, security, services, storage, windows_health
from app.diagnostics.system import get_basic_info
from app.windows.powershell_runner import CommandError

log = logging.getLogger(__name__)


class ScanManager:
    def __init__(self, settings, db):
        self.settings = settings
        self.db = db

    # ------------------------------------------------------------ Bước kiểm tra
    def _resources(self, cancel_event) -> list[CheckResult]:
        s = self.settings
        cpu = psutil.cpu_percent(interval=1)
        vm = psutil.virtual_memory()
        basic = get_basic_info()
        out = []
        out.append(CheckResult("Hiệu năng", "CPU Usage", Status.WARNING if cpu >= s.get("cpu_warn") else Status.PASS,
                               f"CPU đang sử dụng {cpu:.0f}%", f"Ngưỡng cảnh báo: {s.get('cpu_warn')}%",
                               "Kiểm tra tiến trình chiếm CPU trong trang Performance." if cpu >= s.get("cpu_warn") else ""))
        out.append(CheckResult("Hiệu năng", "RAM Usage", Status.WARNING if vm.percent >= s.get("ram_warn") else Status.PASS,
                               f"RAM đang sử dụng {vm.percent:.0f}%",
                               f"Đã dùng {vm.used / 1073741824:.1f}/{vm.total / 1073741824:.1f} GB, ngưỡng {s.get('ram_warn')}%",
                               "Đóng ứng dụng không cần thiết hoặc nâng cấp RAM." if vm.percent >= s.get("ram_warn") else ""))
        days = basic["uptime_seconds"] / 86400
        warn = days >= s.get("uptime_warn_days")
        out.append(CheckResult("Hệ thống", "System Uptime", Status.WARNING if warn else Status.PASS,
                               f"Đã hoạt động {basic['uptime']}", f"Khởi động lúc {basic['boot_time']}",
                               "Khởi động lại máy định kỳ để áp dụng cập nhật và giải phóng tài nguyên." if warn else ""))
        return out

    def _processes(self, cancel_event) -> list[CheckResult]:
        s = self.settings
        rows = performance.flag_abnormal(performance.sample_processes(1.0), s.get("proc_cpu_warn"), s.get("proc_mem_warn_mb"))
        bad = [r for r in rows if r["abnormal"]]
        if not bad:
            return [CheckResult("Hiệu năng", "Tiến trình bất thường", Status.PASS, "Không có tiến trình vượt ngưỡng")]
        ev = "\n".join(f"{r['name']} (PID {r['pid']}): {r['abnormal']}" for r in bad[:15])
        return [CheckResult("Hiệu năng", "Tiến trình bất thường", Status.WARNING, f"{len(bad)} tiến trình vượt ngưỡng", ev,
                            "Xem tab Performance, kiểm tra/khởi động lại ứng dụng tương ứng.")]

    def _disk_space(self, cancel_event) -> list[CheckResult]:
        data = {"drives": storage.get_logical_drives()}
        return storage.storage_checks(data, self.settings.get("disk_warn"), self.settings.get("disk_fail"))

    def _storage_full(self, cancel_event) -> list[CheckResult]:
        data = storage.collect_storage(cancel_event=cancel_event)
        return storage.storage_checks(data, self.settings.get("disk_warn"), self.settings.get("disk_fail"))

    def _network_quick(self, cancel_event) -> list[CheckResult]:
        out = []
        d = network.dns_lookup(self.settings.get("dns_test_host"))
        out.append(CheckResult("Mạng", "DNS Resolution", Status.PASS if d["ok"] else Status.FAILED,
                               f"{d['host']} → {', '.join(d['addresses'][:2])} ({d['ms']} ms)" if d["ok"] else f"Không phân giải được {d['host']}",
                               d.get("error", ""), "" if d["ok"] else "Flush DNS và kiểm tra DNS server."))
        inet = network.internet_check()
        ev = "\n".join(f"{p['host']}:{p['port']} → {'OK' if p['ok'] else p.get('error')}" for p in inet["probes"])
        out.append(CheckResult("Mạng", "Internet Connectivity", Status.PASS if inet["ok"] else Status.FAILED,
                               f"Có kết nối Internet ({inet['latency']} ms)" if inet["ok"] else "Không có kết nối Internet", ev,
                               "" if inet["ok"] else "Chạy quy trình chẩn đoán mạng để xác định nguyên nhân."))
        return out

    def _network_full(self, cancel_event) -> list[CheckResult]:
        s = self.settings
        return network.run_network_workflow(s.get("server_host"), s.get("server_port"), s.get("ping_target"),
                                            s.get("dns_test_host"), cancel_event=cancel_event)

    def _security_quick(self, cancel_event) -> list[CheckResult]:
        return [security.check_defender(), security.check_firewall()]

    def _security_full(self, cancel_event) -> list[CheckResult]:
        return security.run_security_checks(cancel_event=cancel_event)

    def _health_quick(self, cancel_event) -> list[CheckResult]:
        return [windows_health.check_os_version(), windows_health.check_pending_restart()]

    def _health_full(self, cancel_event) -> list[CheckResult]:
        return windows_health.run_health_checks(self.settings.get("event_days"), self.settings.get("update_warn_days"),
                                                cancel_event=cancel_event)["results"]

    def _services(self, cancel_event) -> list[CheckResult]:
        return services.check_critical_services(services.list_services(cancel_event=cancel_event))

    def _events(self, cancel_event) -> list[CheckResult]:
        return event_logs.event_summary_check(24)

    def steps(self, kind: str):
        if kind == "quick":
            return [("Tài nguyên hệ thống", self._resources), ("Dung lượng ổ đĩa", self._disk_space),
                    ("Kết nối mạng", self._network_quick), ("Bảo mật cơ bản", self._security_quick),
                    ("Tình trạng Windows", self._health_quick)]
        return [("Tài nguyên hệ thống", self._resources), ("Tiến trình", self._processes),
                ("Lưu trữ & sức khỏe ổ đĩa", self._storage_full), ("Chẩn đoán mạng", self._network_full),
                ("Bảo mật", self._security_full), ("Windows Health & Crash", self._health_full),
                ("Dịch vụ quan trọng", self._services), ("Event Log", self._events)]

    # ------------------------------------------------------------ Chạy
    def run_scan(self, kind: str = "quick", extra_results=None, progress_cb=None, cancel_event=None) -> dict:
        steps = self.steps(kind)
        started = datetime.now()
        results: list[CheckResult] = []
        for i, (label, fn) in enumerate(steps):
            check_cancel(cancel_event)
            if progress_cb:
                progress_cb(int(i * 100 / len(steps)), f"[{i + 1}/{len(steps)}] {label}...")
            try:
                results.extend(fn(cancel_event) or [])
            except CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, CommandError):
                    log.warning("Bước '%s' lỗi: %s", label, exc)
                else:
                    log.exception("Bước '%s' lỗi", label)
                results.append(CheckResult(label, f"Lỗi khi kiểm tra {label}", Status.UNKNOWN, str(exc)))
        if extra_results:
            results.extend(extra_results)
        check_cancel(cancel_event)
        basic = get_basic_info()
        meta = {k: basic[k] for k in ("user", "domain", "os", "build", "arch", "boot_time", "uptime")}
        scan_id = self.db.save_scan(kind, started, datetime.now(), results, basic["computer"], meta)
        if progress_cb:
            progress_cb(100, "Hoàn tất")
        return self.db.get_scan(scan_id)
