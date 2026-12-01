"""MODULE 1 - Overview Dashboard."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from app.core.models import Status, sort_by_severity
from app.core.utils import human_bytes
from app.diagnostics import event_logs, network
from app.diagnostics.system import get_basic_info
from app.ui.pages.base import BasePage
from app.ui.theme import CHART_COLORS, status_color
from app.ui.widgets.common import (Card, DataTable, ResourceCard, SectionTitle, StatCard, StatusBadge, TimeSeriesChart,
                                   button)


class DashboardPage(BasePage):
    key, icon, title, nav_title = "dashboard", "📊", "Tổng quan hệ thống", "Overview Dashboard"
    subtitle = "Tình trạng hoạt động hiện tại của máy tính"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("⟳  Làm mới", slot=self.refresh))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(12)
        scroll.setWidget(body)
        self.root.addWidget(scroll, 1)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.c_pc = StatCard("Máy tính")
        self.c_os = StatCard("Windows")
        self.c_uptime = StatCard("System Uptime")
        self.c_net = StatCard("Kết nối mạng")
        self.c_overall = StatCard("Trạng thái tổng thể", "Chưa kiểm tra", "Chạy Quick Check để đánh giá")
        self.c_alerts = StatCard("Cảnh báo & lỗi (24h)", "…", "System + Application log")
        for i, c in enumerate([self.c_pc, self.c_os, self.c_uptime, self.c_net, self.c_overall, self.c_alerts]):
            grid.addWidget(c, i // 3, i % 3)
        lay.addLayout(grid)

        res = QHBoxLayout()
        res.setSpacing(12)
        self.r_cpu, self.r_ram, self.r_disk = ResourceCard("CPU"), ResourceCard("RAM"), ResourceCard("Ổ hệ thống")
        for r in (self.r_cpu, self.r_ram, self.r_disk):
            res.addWidget(r)
        lay.addLayout(res)

        self.chart = TimeSeriesChart("Biến động tài nguyên (%)", [("CPU", CHART_COLORS[0]), ("RAM", CHART_COLORS[1])],
                                     maxlen=int(ctx.settings.get("history_points")), height=170)
        lay.addWidget(self.chart)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        recent = Card()
        head = QHBoxLayout()
        head.addWidget(SectionTitle("Sự kiện chẩn đoán gần đây"))
        head.addStretch(1)
        self.recent_badge = StatusBadge(Status.UNKNOWN, "—")
        head.addWidget(self.recent_badge)
        recent.lay.addLayout(head)
        self.recent_info = QLabel("")
        self.recent_info.setObjectName("Muted")
        recent.lay.addWidget(self.recent_info)
        self.recent = DataTable(["Trạng thái", "Module", "Kiểm tra", "Kết quả"], searchable=False)
        self.recent.setMinimumHeight(220)
        recent.lay.addWidget(self.recent)
        bottom.addWidget(recent, 3)

        quick = Card()
        quick.lay.addWidget(SectionTitle("Thao tác kiểm tra nhanh"))
        actions = [
            ("⚡  Quick System Check", "Primary", lambda: self.ctx.navigate("reports").start_scan("quick")),
            ("🩺  Full System Diagnostics", "", lambda: self.ctx.navigate("reports").start_scan("full")),
            ("🌐  Chẩn đoán mạng", "", lambda: self.ctx.navigate("network").run_workflow()),
            ("🛡  Kiểm tra bảo mật", "", lambda: self.ctx.navigate("security").run_checks()),
            ("💥  Kiểm tra lỗi Windows", "", lambda: self.ctx.navigate("health").run_checks()),
            ("🧹  Flush DNS Cache", "", lambda: self.ctx.navigate("maintenance").trigger("flush_dns")),
        ]
        for text, kind, slot in actions:
            b = button(text, kind, slot)
            if not kind:
                b.setObjectName("Quick")
            quick.lay.addWidget(b)
        quick.lay.addStretch(1)
        bottom.addWidget(quick, 1)
        lay.addLayout(bottom)

        ctx.metrics.updated.connect(self._on_metrics)
        ctx.events.scan_completed.connect(lambda _scan: self.load_recent())
        self.net_timer = QTimer(self)
        self.net_timer.setInterval(30000)
        self.net_timer.timeout.connect(self._check_network)

    def on_first_show(self):
        self.chart.set_history([(s["cpu"], s["ram"]) for s in self.ctx.metrics.history])
        self.refresh()
        self.net_timer.start()

    def refresh(self):
        self.submit(get_basic_info, on_done=self._on_basic)
        self._check_network()
        self.submit(event_logs.summary_counts, 24, on_done=self._on_counts,
                    on_error=lambda e: self.c_alerts.set_value("N/A", f"Không đọc được Event Log: {e[:80]}"))
        self.load_recent()

    def _on_basic(self, b):
        user = f"{b['domain']}\\{b['user']}" if b["domain"] else b["user"]
        self.c_pc.set_value(b["computer"], f"Người dùng: {user}")
        self.c_os.set_value(b["os"], f"Build {b['build']} · {b['arch']}")
        self.c_uptime.set_value(b["uptime"], f"Khởi động lúc {b['boot_time']}")

    def _check_network(self):
        self.submit(network.quick_connectivity, on_done=self._on_net)

    def _on_net(self, n):
        names = ", ".join(f"{a} ({ip})" for a, ip in n["adapters"][:2]) or "Không có adapter hoạt động"
        if n["internet"]:
            self.c_net.set_value("Đã kết nối", f"{names}\nInternet OK · {n['latency']} ms", status_color(Status.PASS))
        elif n["adapters"]:
            self.c_net.set_value("Không có Internet", names, status_color(Status.WARNING))
        else:
            self.c_net.set_value("Mất kết nối", names, status_color(Status.FAILED))

    def _on_counts(self, c):
        total = c["Critical"] + c["Error"]
        color = status_color(Status.FAILED if c["Critical"] else Status.WARNING if total else Status.PASS)
        self.c_alerts.set_value(f"{c['Critical']} / {c['Error']} / {c['Warning']}", "Critical / Error / Warning", color)

    def load_recent(self):
        scan = self.ctx.db.latest_scan()
        if not scan:
            self.recent_info.setText("Chưa có lần kiểm tra nào. Nhấn 'Quick System Check' để bắt đầu.")
            return
        overall = Status.from_value(scan["overall"])
        self.c_overall.set_value(overall.value, f"Lần kiểm tra #{scan['id']} · {scan['started_at'].replace('T', ' ')}",
                                 status_color(overall))
        self.recent_badge.set_status(overall)
        self.recent_info.setText(f"#{scan['id']} {scan['scan_type']} · Pass {scan['pass_count']} · Warning {scan['warning_count']}"
                                 f" · Failed {scan['failed_count']} · Unknown {scan['unknown_count']}")
        results = sort_by_severity(scan["results"])
        self.recent.set_rows([[r.status.value, r.module, r.name, r.message] for r in results],
                             cell_colors=[{0: status_color(r.status)} for r in results], bold_columns=(0,))

    def _on_metrics(self, s):
        t = self.ctx.settings
        self.r_cpu.set(s["cpu"], f"{len(s['per_cpu'])} luồng · {s['proc_count']} tiến trình", t.get("cpu_warn"), 95)
        self.r_ram.set(s["ram"], f"{human_bytes(s['ram_used'])} / {human_bytes(s['ram_total'])}", t.get("ram_warn"), 95)
        self.r_disk.set(s["disk"], f"Trống {human_bytes(s['disk_total'] - s['disk_used'])} / {human_bytes(s['disk_total'])}",
                        t.get("disk_warn"), t.get("disk_fail"))
        self.chart.append((s["cpu"], s["ram"]), f"CPU {s['cpu']:.0f}% · RAM {s['ram']:.0f}%")
