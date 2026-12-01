"""MODULE 3 - Theo dõi hiệu năng hệ thống và tiến trình."""
from __future__ import annotations

import os
import time

import psutil

from app.core.utils import safe_float
from app.windows.powershell_runner import IS_WINDOWS, run_ps


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def system_drive() -> str:
    return (os.environ.get("SystemDrive", "C:") + "\\") if IS_WINDOWS else "/"


class PerformanceSampler:
    """Lấy mẫu tài nguyên hệ thống; tốc độ Disk/Network tính theo delta giữa 2 lần gọi."""

    def __init__(self):
        psutil.cpu_percent(None)
        psutil.cpu_percent(None, percpu=True)
        self._disk = _safe(psutil.disk_io_counters)
        self._net = _safe(psutil.net_io_counters)
        self._t = time.monotonic()
        self.drive = system_drive()

    def sample(self) -> dict:
        now = time.monotonic()
        dt = max(now - self._t, 1e-3)
        vm = psutil.virtual_memory()
        du = _safe(lambda: psutil.disk_usage(self.drive))
        d = _safe(psutil.disk_io_counters)
        n = _safe(psutil.net_io_counters)
        rd = wr = sent = recv = 0.0
        if d and self._disk:
            rd = max(0.0, (d.read_bytes - self._disk.read_bytes) / dt)
            wr = max(0.0, (d.write_bytes - self._disk.write_bytes) / dt)
        if n and self._net:
            sent = max(0.0, (n.bytes_sent - self._net.bytes_sent) / dt)
            recv = max(0.0, (n.bytes_recv - self._net.bytes_recv) / dt)
        self._disk, self._net, self._t = d, n, now
        swap = _safe(psutil.swap_memory)
        return {
            "time": time.time(),
            "cpu": psutil.cpu_percent(None),
            "per_cpu": psutil.cpu_percent(None, percpu=True),
            "ram": vm.percent, "ram_used": vm.used, "ram_total": vm.total, "ram_available": vm.available,
            "swap": swap.percent if swap else 0.0,
            "disk": du.percent if du else 0.0, "disk_used": du.used if du else 0, "disk_total": du.total if du else 0,
            "disk_read": rd, "disk_write": wr, "net_sent": sent, "net_recv": recv,
            "proc_count": len(psutil.pids()),
        }


def list_processes() -> list[dict]:
    """Danh sách tiến trình. psutil cache đối tượng Process nên cpu_percent so với lần gọi trước."""
    ncpu = psutil.cpu_count() or 1
    rows = []
    for p in psutil.process_iter(["pid", "name", "username", "memory_info", "status", "num_threads", "exe"]):
        info = p.info
        if info.get("pid") == 0:
            continue
        try:
            cpu = p.cpu_percent(None) / ncpu
        except psutil.Error:
            cpu = 0.0
        mem = info["memory_info"].rss if info.get("memory_info") else 0
        rows.append({
            "pid": info.get("pid"), "name": info.get("name") or "", "cpu": round(cpu, 1),
            "memory": mem, "threads": info.get("num_threads") or 0, "status": info.get("status") or "",
            "user": info.get("username") or "", "exe": info.get("exe") or "",
        })
    return rows


def flag_abnormal(rows: list[dict], cpu_warn: float, mem_warn_mb: float) -> list[dict]:
    for r in rows:
        reasons = []
        if r["cpu"] >= cpu_warn:
            reasons.append(f"CPU {r['cpu']:.0f}%")
        if r["memory"] >= mem_warn_mb * 1024 * 1024:
            reasons.append(f"RAM {r['memory'] / 1048576:.0f} MB")
        r["abnormal"] = ", ".join(reasons)
    return rows


def sample_processes(interval: float = 1.0) -> list[dict]:
    """Lấy 2 mẫu cách nhau để có số liệu CPU chính xác (dùng trong scan)."""
    list_processes()
    time.sleep(interval)
    return list_processes()


def kill_process(pid: int) -> str:
    p = psutil.Process(int(pid))
    name = p.name()
    p.terminate()
    try:
        p.wait(timeout=5)
    except psutil.TimeoutExpired:
        p.kill()
    return name


def get_gpu_usage():
    """Tổng % sử dụng engine 3D của GPU qua Performance Counter (None nếu không hỗ trợ)."""
    if not IS_WINDOWS:
        return None
    script = ("$s = (Get-Counter '\\GPU Engine(*engtype_3D)\\Utilization Percentage' -ErrorAction Stop).CounterSamples; "
              "[math]::Round((($s | Measure-Object -Property CookedValue -Sum).Sum), 1)")
    try:
        out = run_ps(script, timeout=20).strip().replace(",", ".")
        v = safe_float(out)
        return None if v is None else min(100.0, v)
    except Exception:  # noqa: BLE001
        return None
