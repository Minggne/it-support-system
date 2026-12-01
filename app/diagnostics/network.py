"""MODULE 4 - Chẩn đoán mạng."""
from __future__ import annotations

import ipaddress
import re
import socket
import time

import psutil

from app.core.models import CheckResult, Status, check_cancel
from app.core.utils import as_list, join_list, prefix_to_mask
from app.windows.powershell_runner import IS_WINDOWS, run_command, run_command_stream, run_ps_json
from app.windows.registry import HKCU, read_value

MODULE = "Mạng"

_PS_ADAPTERS = r"""
Get-NetAdapter | ForEach-Object {
  $a = $_
  $ip = Get-NetIPConfiguration -InterfaceIndex $a.ifIndex -ErrorAction SilentlyContinue
  $if4 = Get-NetIPInterface -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue
  [pscustomobject]@{
    Name = $a.Name; Description = $a.InterfaceDescription; Status = "$($a.Status)"; MAC = $a.MacAddress
    LinkSpeed = "$($a.LinkSpeed)"; MediaType = "$($a.PhysicalMediaType)"; Virtual = [bool]$a.Virtual
    IPv4 = @($ip.IPv4Address | ForEach-Object { $_.IPAddress })
    Prefix = @($ip.IPv4Address | ForEach-Object { $_.PrefixLength })
    IPv6 = @(@($ip.IPv6Address) + @($ip.IPv6LinkLocalAddress) | Where-Object { $_ } | ForEach-Object { $_.IPAddress })
    Gateway = @($ip.IPv4DefaultGateway | ForEach-Object { $_.NextHop })
    DNS = @($ip.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | ForEach-Object { $_.ServerAddresses })
    DHCP = "$($if4.Dhcp)"
  }
}
"""


# ----------------------------------------------------------------- Thông tin
def _adapters_psutil() -> list[dict]:
    stats = psutil.net_if_stats()
    result = []
    for name, addrs in psutil.net_if_addrs().items():
        st = stats.get(name)
        ipv4 = [a for a in addrs if a.family == socket.AF_INET]
        result.append({
            "Name": name, "Description": "", "Status": "Up" if st and st.isup else "Down",
            "MAC": join_list([a.address for a in addrs if a.family == psutil.AF_LINK]),
            "LinkSpeed": f"{st.speed} Mbps" if st and st.speed else "", "MediaType": "", "Virtual": False,
            "IPv4": [a.address for a in ipv4], "Subnet": [a.netmask for a in ipv4 if a.netmask],
            "IPv6": [a.address.split("%")[0] for a in addrs if a.family == socket.AF_INET6],
            "Gateway": [], "DNS": [], "DHCP": "",
        })
    return result


def get_adapters(cancel_event=None) -> list[dict]:
    if not IS_WINDOWS:
        return _adapters_psutil()
    try:
        rows = run_ps_json(_PS_ADAPTERS, timeout=60, cancel_event=cancel_event, as_list=True)
    except Exception:  # noqa: BLE001
        return _adapters_psutil()
    for r in rows:
        for k in ("IPv4", "Prefix", "IPv6", "Gateway", "DNS"):
            r[k] = as_list(r.get(k))
        r["Subnet"] = [prefix_to_mask(p) for p in r["Prefix"]]
    return rows


def _usable_ipv4(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (a.is_loopback or a.is_link_local or a.is_unspecified)


def active_adapters(adapters: list[dict]) -> list[dict]:
    return [a for a in adapters if str(a.get("Status")).lower() == "up"
            and not str(a.get("Name", "")).lower().startswith(("loopback", "lo"))]


def get_wifi_info() -> list[tuple[str, str]]:
    if not IS_WINDOWS:
        return []
    try:
        _, out, _ = run_command(["netsh", "wlan", "show", "interfaces"], timeout=15)
    except Exception as exc:  # noqa: BLE001
        return [("Lỗi", str(exc))]
    rows = []
    for line in out.splitlines():
        if line.startswith("    ") and ":" in line:
            k, v = line.split(":", 1)
            rows.append((k.strip(), v.strip()))
    if not rows and out.strip():
        rows.append(("Thông tin", " ".join(out.split())[:300]))
    return rows


def get_proxy_config() -> list[tuple[str, str]]:
    path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    rows = [
        ("Proxy người dùng (WinINet)", "Bật" if read_value(HKCU, path, "ProxyEnable", 0) else "Tắt"),
        ("Proxy Server", read_value(HKCU, path, "ProxyServer", "") or "—"),
        ("Bypass list", read_value(HKCU, path, "ProxyOverride", "") or "—"),
        ("Auto Config URL (PAC)", read_value(HKCU, path, "AutoConfigURL", "") or "—"),
    ]
    if IS_WINDOWS:
        try:
            _, out, _ = run_command(["netsh", "winhttp", "show", "proxy"], timeout=15)
            rows.append(("WinHTTP Proxy", " ".join(out.split())[:300]))
        except Exception as exc:  # noqa: BLE001
            rows.append(("WinHTTP Proxy", f"Lỗi: {exc}"))
    import os
    for env in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY"):
        if os.environ.get(env):
            rows.append((f"Biến môi trường {env}", os.environ[env]))
    return rows


def get_routes(cancel_event=None) -> list[dict]:
    if IS_WINDOWS:
        script = ("Get-NetRoute -AddressFamily IPv4 -PolicyStore ActiveStore | Sort-Object RouteMetric | "
                  "Select-Object DestinationPrefix, NextHop, RouteMetric, InterfaceAlias, InterfaceMetric")
        return run_ps_json(script, timeout=30, cancel_event=cancel_event, as_list=True)
    try:
        _, out, _ = run_command(["ip", "route"], timeout=10)
        return [{"DestinationPrefix": ln.split()[0], "NextHop": ln, "RouteMetric": "", "InterfaceAlias": "",
                 "InterfaceMetric": ""} for ln in out.splitlines() if ln.strip()]
    except Exception:  # noqa: BLE001
        return []


# ----------------------------------------------------------------- Kiểm tra
def parse_ping_output(output: str, count: int) -> dict:
    times, received = [], 0
    for line in output.splitlines():
        if "TTL=" in line.upper():
            received += 1
            m = re.search(r"[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", line, re.IGNORECASE)
            if m:
                times.append(float(m.group(1).replace(",", ".")))
    count = max(count, 1)
    received = min(received, count)
    return {
        "sent": count, "received": received, "loss": round((count - received) * 100 / count, 1),
        "min": min(times) if times else None, "max": max(times) if times else None,
        "avg": round(sum(times) / len(times), 1) if times else None, "ok": received > 0,
    }


def ping(host: str, count: int = 4, timeout_ms: int = 1000, on_line=None, cancel_event=None) -> dict:
    if IS_WINDOWS:
        args = ["ping", "-n", str(count), "-w", str(timeout_ms), host]
    else:
        args = ["ping", "-c", str(count), "-W", str(max(1, timeout_ms // 1000)), host]
    lines: list[str] = []

    def collect(line):
        lines.append(line)
        if on_line:
            on_line(line)

    try:
        run_command_stream(args, collect, timeout=count * (timeout_ms / 1000 + 1) + 15, cancel_event=cancel_event)
    except Exception as exc:  # noqa: BLE001
        if exc.__class__.__name__ == "CancelledError":
            raise
        r = parse_ping_output("", count)
        r["error"] = str(exc)
        return r
    r = parse_ping_output("\n".join(lines), count)
    r["host"] = host
    return r


def dns_lookup(host: str) -> dict:
    t = time.perf_counter()
    try:
        infos = socket.getaddrinfo(host, None)
        addrs = sorted({i[4][0] for i in infos})
        return {"ok": True, "host": host, "addresses": addrs, "ms": round((time.perf_counter() - t) * 1000, 1)}
    except OSError as exc:
        return {"ok": False, "host": host, "addresses": [], "error": str(exc),
                "ms": round((time.perf_counter() - t) * 1000, 1)}


def tcp_check(host: str, port: int, timeout: float = 3.0) -> dict:
    t = time.perf_counter()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return {"ok": True, "host": host, "port": int(port), "ms": round((time.perf_counter() - t) * 1000, 1)}
    except OSError as exc:
        return {"ok": False, "host": host, "port": int(port), "error": str(exc) or type(exc).__name__}


def traceroute(host: str, on_line, max_hops: int = 30, cancel_event=None) -> int:
    if IS_WINDOWS:
        args = ["tracert", "-d", "-h", str(max_hops), "-w", "1000", host]
    else:
        args = ["traceroute", "-n", "-m", str(max_hops), "-w", "1", host]
    return run_command_stream(args, on_line, timeout=max_hops * 8 + 30, cancel_event=cancel_event)


def internet_check() -> dict:
    probes = [tcp_check("1.1.1.1", 443), tcp_check("8.8.8.8", 53), tcp_check("www.msftconnecttest.com", 80)]
    ok = [p for p in probes if p["ok"]]
    return {"ok": bool(ok), "probes": probes, "latency": min((p["ms"] for p in ok), default=None)}


def quick_connectivity() -> dict:
    """Kiểm tra nhanh cho Dashboard (chỉ dùng psutil + socket)."""
    stats = psutil.net_if_stats()
    active = []
    for name, addrs in psutil.net_if_addrs().items():
        st = stats.get(name)
        if not st or not st.isup:
            continue
        ips = [a.address for a in addrs if a.family == socket.AF_INET and _usable_ipv4(a.address)]
        if ips:
            active.append((name, ips[0]))
    inet = tcp_check("1.1.1.1", 443, timeout=2.5)
    if not inet["ok"]:
        inet = tcp_check("8.8.8.8", 53, timeout=2.5)
    return {"adapters": active, "internet": inet["ok"], "latency": inet.get("ms")}


def get_gateways(adapters: list[dict]) -> list[str]:
    gws = []
    for a in active_adapters(adapters):
        gws += [g for g in a.get("Gateway", []) if g and g != "0.0.0.0"]
    return list(dict.fromkeys(gws))


# ----------------------------------------------------------------- Workflow
def run_network_workflow(target_host: str = "", target_port: int = 443, ping_target: str = "8.8.8.8",
                         dns_host: str = "www.microsoft.com", progress_cb=None, cancel_event=None) -> list[CheckResult]:
    results: list[CheckResult] = []

    def step(pct, text):
        check_cancel(cancel_event)
        if progress_cb:
            progress_cb(pct, text)

    # 1. Network Adapter
    step(5, "Bước 1/6: Kiểm tra Network Adapter")
    adapters = get_adapters(cancel_event)
    active = active_adapters(adapters)
    if active:
        ev = "\n".join(f"{a['Name']} ({a.get('Description', '')}) - {a.get('LinkSpeed', '')}" for a in active)
        results.append(CheckResult(MODULE, "1. Network Adapter", Status.PASS,
                                   f"{len(active)} card mạng đang hoạt động", ev))
    else:
        results.append(CheckResult(MODULE, "1. Network Adapter", Status.FAILED, "Không có card mạng nào đang hoạt động",
                                   "\n".join(f"{a['Name']}: {a.get('Status')}" for a in adapters),
                                   "Kiểm tra cáp mạng / bật Wi-Fi, tắt chế độ máy bay, kiểm tra driver trong Device Manager."))

    # 2. IP Configuration
    step(20, "Bước 2/6: Kiểm tra cấu hình IP")
    ips = [(a["Name"], ip) for a in active for ip in a.get("IPv4", [])]
    good = [(n, ip) for n, ip in ips if _usable_ipv4(ip)]
    apipa = [(n, ip) for n, ip in ips if ip.startswith("169.254.")]
    ev = "\n".join(f"{a['Name']}: IP {join_list(a.get('IPv4'))} / {join_list(a.get('Subnet'))}, "
                   f"GW {join_list(a.get('Gateway'))}, DNS {join_list(a.get('DNS'))}, DHCP {a.get('DHCP', '')}"
                   for a in active)
    if good:
        results.append(CheckResult(MODULE, "2. IP Configuration", Status.PASS,
                                   "Địa chỉ IPv4: " + ", ".join(ip for _, ip in good), ev))
    elif apipa:
        results.append(CheckResult(MODULE, "2. IP Configuration", Status.FAILED,
                                   "Chỉ có địa chỉ APIPA 169.254.x.x - không nhận được IP từ DHCP", ev,
                                   "Chạy 'ipconfig /release' rồi 'ipconfig /renew'; kiểm tra router/DHCP server."))
    else:
        results.append(CheckResult(MODULE, "2. IP Configuration", Status.FAILED, "Không có địa chỉ IPv4 hợp lệ", ev,
                                   "Kiểm tra kết nối vật lý và cấu hình IP (DHCP hoặc IP tĩnh)."))

    # 3. Default Gateway
    step(35, "Bước 3/6: Kiểm tra Default Gateway")
    gws = get_gateways(adapters)
    if not gws:
        results.append(CheckResult(MODULE, "3. Default Gateway", Status.FAILED if IS_WINDOWS else Status.UNKNOWN,
                                   "Không tìm thấy Default Gateway", "",
                                   "Kiểm tra cấu hình DHCP hoặc khai báo Default Gateway thủ công."))
    else:
        p = ping(gws[0], count=3, cancel_event=cancel_event)
        ev = f"Gateway {gws[0]}: nhận {p['received']}/{p['sent']}, loss {p['loss']}%, avg {p['avg']} ms"
        if p["received"] == p["sent"]:
            results.append(CheckResult(MODULE, "3. Default Gateway", Status.PASS, f"Gateway {gws[0]} phản hồi", ev))
        elif p["received"] > 0:
            results.append(CheckResult(MODULE, "3. Default Gateway", Status.WARNING,
                                       f"Mất gói tới gateway ({p['loss']}%)", ev,
                                       "Kiểm tra chất lượng Wi-Fi/cáp, nhiễu sóng hoặc tải trên router."))
        else:
            results.append(CheckResult(MODULE, "3. Default Gateway", Status.FAILED, f"Gateway {gws[0]} không phản hồi ping", ev,
                                       "Kiểm tra router/switch. Lưu ý: một số gateway chặn ICMP."))

    # 4. DNS
    step(55, "Bước 4/6: Kiểm tra phân giải DNS")
    d = dns_lookup(dns_host)
    if d["ok"]:
        status = Status.WARNING if d["ms"] > 500 else Status.PASS
        results.append(CheckResult(MODULE, "4. DNS Resolution", status, f"{dns_host} → {', '.join(d['addresses'][:3])} ({d['ms']} ms)",
                                   join_list(d["addresses"]), "DNS phản hồi chậm, cân nhắc đổi DNS server." if status == Status.WARNING else ""))
    else:
        results.append(CheckResult(MODULE, "4. DNS Resolution", Status.FAILED, f"Không phân giải được {dns_host}", d.get("error", ""),
                                   "Flush DNS (ipconfig /flushdns), kiểm tra DNS server hoặc thử DNS 1.1.1.1 / 8.8.8.8."))

    # 5. Internet
    step(70, "Bước 5/6: Kiểm tra kết nối Internet")
    inet = internet_check()
    p = ping(ping_target, count=4, cancel_event=cancel_event)
    ev = "\n".join(f"TCP {x['host']}:{x['port']} → {'OK ' + str(x['ms']) + ' ms' if x['ok'] else x.get('error')}"
                   for x in inet["probes"])
    ev += f"\nPing {ping_target}: loss {p['loss']}%, avg {p['avg']} ms"
    if inet["ok"] and p["ok"]:
        lat = p["avg"] or inet["latency"] or 0
        if lat > 150 or p["loss"] > 0:
            results.append(CheckResult(MODULE, "5. Internet Connectivity", Status.WARNING,
                                       f"Có Internet nhưng độ trễ {lat} ms / mất gói {p['loss']}%", ev,
                                       "Kiểm tra băng thông, ứng dụng đang tải nặng hoặc liên hệ nhà mạng."))
        else:
            results.append(CheckResult(MODULE, "5. Internet Connectivity", Status.PASS, f"Kết nối Internet tốt ({lat} ms)", ev))
    elif inet["ok"]:
        results.append(CheckResult(MODULE, "5. Internet Connectivity", Status.WARNING,
                                   "TCP tới Internet OK nhưng ping bị chặn", ev, "Có thể firewall/mạng chặn ICMP - thường không ảnh hưởng."))
    else:
        results.append(CheckResult(MODULE, "5. Internet Connectivity", Status.FAILED, "Không kết nối được Internet", ev,
                                   "Kiểm tra gateway, proxy, firewall hoặc kết nối của nhà mạng."))

    # 6. Server/Port
    step(85, "Bước 6/6: Kiểm tra kết nối Server / TCP Port")
    if target_host:
        t = tcp_check(target_host, int(target_port), timeout=5)
        if t["ok"]:
            results.append(CheckResult(MODULE, "6. Server & TCP Port", Status.PASS, f"{target_host}:{target_port} mở ({t['ms']} ms)"))
        else:
            results.append(CheckResult(MODULE, "6. Server & TCP Port", Status.FAILED, f"Không kết nối được {target_host}:{target_port}",
                                       t.get("error", ""), "Kiểm tra dịch vụ trên server, firewall hai đầu hoặc VPN."))
    else:
        results.append(CheckResult(MODULE, "6. Server & TCP Port", Status.UNKNOWN, "Chưa cấu hình server cần kiểm tra",
                                   "", "Nhập Server/Port trong tab Quy trình chẩn đoán để kiểm tra."))
    if progress_cb:
        progress_cb(100, "Hoàn tất")
    return results
