"""MODULE 4 - Network Diagnostics."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QSplitter,
                               QTabWidget, QVBoxLayout, QWidget)

from app.core.utils import join_list
from app.diagnostics import network as net
from app.ui.pages.base import BasePage
from app.ui.widgets.common import (Card, ConsoleOutput, DataTable, KeyValueTable, ProgressPanel, ResultsView,
                                   SectionTitle, button)


class NetworkPage(BasePage):
    key, icon, title, nav_title = "network", "🌐", "Chẩn đoán mạng", "Network Diagnostics"
    subtitle = "Thông tin adapter, kiểm tra kết nối và quy trình chẩn đoán từng bước"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_info(), "Thông tin mạng")
        self.tabs.addTab(self._build_tools(), "Công cụ kiểm tra")
        self.tabs.addTab(self._build_workflow(), "Quy trình chẩn đoán")
        self.root.addWidget(self.tabs, 1)

    # ---------------------------------------------------------------- Tab 1
    def _build_info(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        self.info_progress = ProgressPanel()
        bar.addWidget(self.info_progress, 1)
        bar.addWidget(button("⟳  Làm mới", "Primary", self.refresh_info))
        lay.addLayout(bar)
        split = QSplitter(Qt.Orientation.Vertical)
        c1 = Card()
        c1.lay.addWidget(SectionTitle("Network Adapters"))
        self.adapters = DataTable(["Tên", "Mô tả", "Trạng thái", "MAC", "IPv4", "Subnet Mask", "Default Gateway", "DNS Server",
                                   "DHCP", "Tốc độ", "IPv6"])
        c1.lay.addWidget(self.adapters)
        split.addWidget(c1)
        lower = QSplitter(Qt.Orientation.Horizontal)
        c2 = Card()
        c2.lay.addWidget(SectionTitle("Wi-Fi"))
        self.wifi = KeyValueTable()
        c2.lay.addWidget(self.wifi)
        c3 = Card()
        c3.lay.addWidget(SectionTitle("Proxy Configuration"))
        self.proxy = KeyValueTable()
        c3.lay.addWidget(self.proxy)
        c4 = Card()
        c4.lay.addWidget(SectionTitle("Routing Table (IPv4)"))
        self.routes = DataTable(["Destination", "Next Hop", "Metric", "Interface", "If Metric"])
        c4.lay.addWidget(self.routes)
        for c in (c2, c3, c4):
            lower.addWidget(c)
        split.addWidget(lower)
        split.setSizes([300, 320])
        lay.addWidget(split, 1)
        return w

    def refresh_info(self):
        self.info_progress.start("Đang đọc cấu hình mạng...")
        self.submit(net.get_adapters, on_done=self._on_adapters, on_error=self._info_err)
        self.submit(net.get_wifi_info, on_done=lambda rows: self.wifi.set_pairs(rows or [("Trạng thái", "Không có Wi-Fi")]))
        self.submit(net.get_proxy_config, on_done=self.proxy.set_pairs)
        self.submit(net.get_routes, on_done=lambda rows: self.routes.set_rows(
            [[r.get("DestinationPrefix"), r.get("NextHop"), r.get("RouteMetric"), r.get("InterfaceAlias"),
              r.get("InterfaceMetric")] for r in rows]), on_error=lambda e: self.notify(f"Routing table: {e}", "warning"))

    def _info_err(self, e):
        self.info_progress.finish(f"Lỗi: {e}")

    def _on_adapters(self, rows):
        self.adapters_data = rows
        self.adapters.set_rows(
            [[a.get("Name"), a.get("Description"), a.get("Status"), a.get("MAC"), join_list(a.get("IPv4")),
              join_list(a.get("Subnet")), join_list(a.get("Gateway")), join_list(a.get("DNS")), a.get("DHCP"),
              a.get("LinkSpeed"), join_list(a.get("IPv6"))] for a in rows],
            colors=[None if str(a.get("Status")).lower() == "up" else "#94a3b8" for a in rows])
        self.info_progress.finish(f"{len(rows)} adapter")

    # ---------------------------------------------------------------- Tab 2
    def _build_tools(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        card = Card()
        form = QGridLayout()
        self.t_host = QLineEdit(self.ctx.settings.get("ping_target"))
        self.t_host.setPlaceholderText("Hostname hoặc IP, ví dụ: google.com")
        self.t_port = QSpinBox()
        self.t_port.setRange(1, 65535)
        self.t_port.setValue(443)
        self.t_count = QSpinBox()
        self.t_count.setRange(1, 100)
        self.t_count.setValue(4)
        form.addWidget(QLabel("Host:"), 0, 0)
        form.addWidget(self.t_host, 0, 1)
        form.addWidget(QLabel("Port:"), 0, 2)
        form.addWidget(self.t_port, 0, 3)
        form.addWidget(QLabel("Số gói ping:"), 0, 4)
        form.addWidget(self.t_count, 0, 5)
        form.setColumnStretch(1, 1)
        card.lay.addLayout(form)
        btns = QHBoxLayout()
        for text, slot in (("Ping", self.tool_ping), ("DNS Lookup", self.tool_dns), ("TCP Port", self.tool_tcp),
                           ("Traceroute", self.tool_trace), ("Gateway Test", self.tool_gateway),
                           ("Internet Test", self.tool_internet)):
            btns.addWidget(button(text, slot=slot))
        btns.addStretch(1)
        btns.addWidget(button("Xóa màn hình", slot=lambda: self.console.clear()))
        card.lay.addLayout(btns)
        self.tool_progress = ProgressPanel()
        card.lay.addWidget(self.tool_progress)
        lay.addWidget(card)
        self.console = ConsoleOutput()
        lay.addWidget(self.console, 1)
        return w

    def _host(self):
        h = self.t_host.text().strip()
        if not h:
            self.notify("Hãy nhập host cần kiểm tra", "warning")
        return h

    def _run_tool(self, label, fn, on_done):
        if self.tool_progress.busy:
            self.notify("Đang có một kiểm tra chạy, hãy chờ hoặc hủy", "warning")
            return
        self.console.write(f"\n=== {label} ===")
        h = self.submit(fn, cancellable=True, on_progress=lambda p, t: self.console.write(t) if p < 0 else None,
                        on_done=lambda r: (on_done(r), self.tool_progress.finish(f"{label}: xong")),
                        on_error=lambda e: (self.console.write(f"Lỗi: {e}"), self.tool_progress.finish(e)))
        self.tool_progress.start(f"Đang chạy {label}...", h)

    def tool_ping(self):
        host, count = self._host(), self.t_count.value()
        if host:
            self._run_tool(f"Ping {host}", lambda progress_cb=None, cancel_event=None: net.ping(
                host, count, on_line=lambda line: progress_cb(-1, line), cancel_event=cancel_event),
                lambda r: self.console.write(f"→ Gửi {r['sent']}, nhận {r['received']}, mất gói {r['loss']}%, "
                                             f"min/avg/max = {r['min']}/{r['avg']}/{r['max']} ms" + (f"\n{r['error']}" if r.get("error") else "")))

    def tool_dns(self):
        host = self._host()
        if host:
            self._run_tool(f"DNS Lookup {host}", lambda progress_cb=None, cancel_event=None: net.dns_lookup(host),
                           lambda r: self.console.write(f"→ {', '.join(r['addresses'])} ({r['ms']} ms)" if r["ok"]
                                                        else f"→ Thất bại: {r.get('error')}"))

    def tool_tcp(self):
        host, port = self._host(), self.t_port.value()
        if host:
            self._run_tool(f"TCP {host}:{port}", lambda progress_cb=None, cancel_event=None: net.tcp_check(host, port, 5),
                           lambda r: self.console.write(f"→ Port {port} MỞ ({r['ms']} ms)" if r["ok"]
                                                        else f"→ Không kết nối được: {r.get('error')}"))

    def tool_trace(self):
        host = self._host()
        if host:
            self._run_tool(f"Traceroute {host}", lambda progress_cb=None, cancel_event=None: net.traceroute(
                host, lambda line: progress_cb(-1, line), cancel_event=cancel_event),
                lambda code: self.console.write(f"→ Kết thúc (mã {code})"))

    def tool_gateway(self):
        def job(progress_cb=None, cancel_event=None):
            gws = net.get_gateways(net.get_adapters(cancel_event))
            if not gws:
                return None
            progress_cb(-1, f"Gateway: {', '.join(gws)}")
            return net.ping(gws[0], 4, on_line=lambda line: progress_cb(-1, line), cancel_event=cancel_event)
        self._run_tool("Gateway Connectivity", job, lambda r: self.console.write(
            "→ Không tìm thấy Default Gateway" if not r else f"→ Nhận {r['received']}/{r['sent']}, avg {r['avg']} ms"))

    def tool_internet(self):
        def show(r):
            for p in r["probes"]:
                self.console.write(f"  TCP {p['host']}:{p['port']} → {'OK ' + str(p['ms']) + ' ms' if p['ok'] else p.get('error')}")
            self.console.write("→ Có kết nối Internet" if r["ok"] else "→ KHÔNG có kết nối Internet")
        self._run_tool("Internet Connectivity", lambda progress_cb=None, cancel_event=None: net.internet_check(), show)

    # ---------------------------------------------------------------- Tab 3
    def _build_workflow(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        card = Card()
        desc = QLabel("Quy trình: 1) Network Adapter → 2) IP Configuration → 3) Default Gateway → 4) DNS Resolution → "
                      "5) Internet Connectivity → 6) Server & TCP Port")
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        card.lay.addWidget(desc)
        row = QHBoxLayout()
        form = QFormLayout()
        self.w_host = QLineEdit(self.ctx.settings.get("server_host"))
        self.w_host.setPlaceholderText("(tùy chọn) server nội bộ, ví dụ: fileserver.company.local")
        self.w_port = QSpinBox()
        self.w_port.setRange(1, 65535)
        self.w_port.setValue(int(self.ctx.settings.get("server_port")))
        self.w_ping = QLineEdit(self.ctx.settings.get("ping_target"))
        self.w_dns = QLineEdit(self.ctx.settings.get("dns_test_host"))
        form.addRow("Server cần kiểm tra:", self.w_host)
        form.addRow("TCP Port:", self.w_port)
        form.addRow("Ping target (Internet):", self.w_ping)
        form.addRow("Tên miền kiểm tra DNS:", self.w_dns)
        row.addLayout(form, 1)
        row.addWidget(button("▶  Chạy chẩn đoán", "Primary", self.run_workflow), 0, Qt.AlignmentFlag.AlignBottom)
        card.lay.addLayout(row)
        self.wf_progress = ProgressPanel()
        card.lay.addWidget(self.wf_progress)
        lay.addWidget(card)
        self.wf_results = ResultsView(show_module=False)
        lay.addWidget(self.wf_results, 1)
        return w

    def run_workflow(self):
        self.tabs.setCurrentIndex(2)
        if self.wf_progress.busy:
            return
        s = self.ctx.settings
        s.set("server_host", self.w_host.text().strip(), save=False)
        s.set("server_port", self.w_port.value(), save=False)
        s.set("ping_target", self.w_ping.text().strip() or "8.8.8.8", save=False)
        s.set("dns_test_host", self.w_dns.text().strip() or "www.microsoft.com")
        h = self.submit(net.run_network_workflow, s.get("server_host"), s.get("server_port"), s.get("ping_target"),
                        s.get("dns_test_host"), cancellable=True, on_progress=self.wf_progress.update,
                        on_done=self._wf_done, on_error=lambda e: self.wf_progress.finish(f"Dừng: {e}"))
        self.wf_progress.start("Đang chẩn đoán mạng...", h)

    def _wf_done(self, results):
        self.wf_results.set_results(results)
        failed = [r for r in results if r.status.value == "Failed"]
        self.wf_progress.finish("Hoàn tất chẩn đoán mạng")
        if failed:
            self.notify(f"Chẩn đoán mạng: lỗi tại '{failed[0].name}' - {failed[0].message}", "error")
        else:
            self.notify("Chẩn đoán mạng hoàn tất", "success")

    def on_first_show(self):
        self.refresh_info()
