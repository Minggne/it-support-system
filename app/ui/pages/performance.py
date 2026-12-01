"""MODULE 3 - Performance Monitoring."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QSpinBox, QSplitter,
                               QVBoxLayout, QWidget)

from app.core.utils import human_bytes
from app.diagnostics import performance as perf
from app.ui.pages.base import BasePage
from app.ui.theme import CHART_COLORS
from app.ui.widgets.common import Card, DataTable, SectionTitle, TimeSeriesChart, button, confirm_action, open_path


class PerformancePage(BasePage):
    key, icon, title, nav_title = "performance", "📈", "Theo dõi hiệu năng", "Performance Monitoring"
    subtitle = "CPU, RAM, Disk, Network, GPU và tiến trình theo thời gian thực"

    def __init__(self, ctx):
        super().__init__(ctx)
        maxlen = int(ctx.settings.get("history_points"))
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.ch_cpu = TimeSeriesChart("CPU (%)", [("CPU", CHART_COLORS[0])], maxlen=maxlen, height=110)
        self.ch_ram = TimeSeriesChart("RAM (%)", [("RAM", CHART_COLORS[1])], maxlen=maxlen, height=110)
        self.ch_disk = TimeSeriesChart("Disk I/O (MB/s)", [("Đọc", CHART_COLORS[2]), ("Ghi", CHART_COLORS[3])],
                                       auto_range=True, maxlen=maxlen, height=110)
        self.ch_net = TimeSeriesChart("Network (KB/s)", [("Gửi", CHART_COLORS[4]), ("Nhận", CHART_COLORS[5])],
                                      auto_range=True, maxlen=maxlen, height=110)
        for i, c in enumerate((self.ch_cpu, self.ch_ram, self.ch_disk, self.ch_net)):
            grid.addWidget(c, i // 2, i % 2)
        tl.addLayout(grid)

        info = QHBoxLayout()
        self.gpu_label = QLabel("GPU: đang đo...")
        self.gpu_label.setObjectName("Muted")
        self.alert_label = QLabel("")
        info.addWidget(self.gpu_label)
        info.addSpacing(20)
        info.addWidget(self.alert_label, 1)
        tl.addLayout(info)

        grp = QGroupBox("Ngưỡng cảnh báo")
        gl = QHBoxLayout(grp)
        self.spins = {}
        for key, label, mx, suffix in (("cpu_warn", "CPU hệ thống", 100, "%"), ("ram_warn", "RAM hệ thống", 100, "%"),
                                       ("proc_cpu_warn", "CPU / tiến trình", 100, "%"),
                                       ("proc_mem_warn_mb", "RAM / tiến trình", 65536, " MB")):
            sp = QSpinBox()
            sp.setRange(1, mx)
            sp.setSuffix(suffix)
            sp.setValue(int(ctx.settings.get(key)))
            self.spins[key] = sp
            gl.addWidget(QLabel(label))
            gl.addWidget(sp)
            gl.addSpacing(10)
        gl.addStretch(1)
        gl.addWidget(button("Lưu ngưỡng", "Primary", self.save_thresholds))
        tl.addWidget(grp)
        split.addWidget(top)

        card = Card()
        head = QHBoxLayout()
        head.addWidget(SectionTitle("Tiến trình"))
        head.addStretch(1)
        self.only_abnormal = QCheckBox("Chỉ hiện tiến trình bất thường")
        self.only_abnormal.toggled.connect(lambda _: self.refresh_processes(force=True))
        head.addWidget(self.only_abnormal)
        head.addWidget(button("📂  Mở vị trí", slot=self.open_location))
        head.addWidget(button("⛔  Kết thúc tiến trình", "Danger", self.kill_selected))
        card.lay.addLayout(head)
        self.table = DataTable(["PID", "Tên tiến trình", "CPU %", "RAM", "Luồng", "Trạng thái", "Người dùng", "Bất thường",
                                "Đường dẫn"], placeholder="Tìm theo tên, PID, người dùng...", key_column=0)
        card.lay.addWidget(self.table, 1)
        split.addWidget(card)
        split.setSizes([430, 420])
        self.root.addWidget(split, 1)

        self._busy = False
        self._cpu_alert = self._ram_alert = False
        self.proc_timer = QTimer(self)
        self.proc_timer.setInterval(int(ctx.settings.get("process_refresh_ms")))
        self.proc_timer.timeout.connect(self.refresh_processes)
        self.gpu_timer = QTimer(self)
        self.gpu_timer.setInterval(6000)
        self.gpu_timer.timeout.connect(self.refresh_gpu)
        ctx.metrics.updated.connect(self._on_metrics)

    def on_first_show(self):
        hist = list(self.ctx.metrics.history)
        self.ch_cpu.set_history([(s["cpu"],) for s in hist])
        self.ch_ram.set_history([(s["ram"],) for s in hist])
        self.ch_disk.set_history([(s["disk_read"] / 1048576, s["disk_write"] / 1048576) for s in hist])
        self.ch_net.set_history([(s["net_sent"] / 1024, s["net_recv"] / 1024) for s in hist])

    def on_show(self):
        self.refresh_processes(force=True)
        self.refresh_gpu()
        self.proc_timer.start()
        self.gpu_timer.start()

    def on_hide(self):
        self.proc_timer.stop()
        self.gpu_timer.stop()

    def _on_metrics(self, s):
        self._check_alerts(s)
        if not self.isVisible():
            return
        self.ch_cpu.append((s["cpu"],), f"{s['cpu']:.0f}%")
        self.ch_ram.append((s["ram"],), f"{s['ram']:.0f}% · {human_bytes(s['ram_used'])}/{human_bytes(s['ram_total'])}")
        self.ch_disk.append((s["disk_read"] / 1048576, s["disk_write"] / 1048576),
                            f"R {human_bytes(s['disk_read'])}/s · W {human_bytes(s['disk_write'])}/s")
        self.ch_net.append((s["net_sent"] / 1024, s["net_recv"] / 1024),
                           f"↑ {human_bytes(s['net_sent'])}/s · ↓ {human_bytes(s['net_recv'])}/s")

    def _check_alerts(self, s):
        t = self.ctx.settings
        cpu_hi, ram_hi = s["cpu"] >= t.get("cpu_warn"), s["ram"] >= t.get("ram_warn")
        if cpu_hi and not self._cpu_alert:
            self.notify(f"CPU vượt ngưỡng cảnh báo: {s['cpu']:.0f}% (ngưỡng {t.get('cpu_warn')}%)", "warning")
        if ram_hi and not self._ram_alert:
            self.notify(f"RAM vượt ngưỡng cảnh báo: {s['ram']:.0f}% (ngưỡng {t.get('ram_warn')}%)", "warning")
        self._cpu_alert, self._ram_alert = cpu_hi, ram_hi
        msgs = []
        if cpu_hi:
            msgs.append(f"⚠ CPU {s['cpu']:.0f}%")
        if ram_hi:
            msgs.append(f"⚠ RAM {s['ram']:.0f}%")
        self.alert_label.setText("   ".join(msgs))
        self.alert_label.setStyleSheet("color:#f59e0b;font-weight:600;" if msgs else "")

    def refresh_gpu(self):
        self.submit(perf.get_gpu_usage, on_done=lambda v: self.gpu_label.setText(
            "GPU: không hỗ trợ đo trên thiết bị này" if v is None else f"GPU (3D engine): {v:.0f}%"))

    def refresh_processes(self, force=False):
        if self._busy and not force:
            return
        self._busy = True
        self.submit(perf.list_processes, on_done=self._loaded, on_error=lambda e: setattr(self, "_busy", False))

    def _loaded(self, rows):
        self._busy = False
        t = self.ctx.settings
        perf.flag_abnormal(rows, t.get("proc_cpu_warn"), t.get("proc_mem_warn_mb"))
        if self.only_abnormal.isChecked():
            rows = [r for r in rows if r["abnormal"]]
        table_rows = [[r["pid"], r["name"], r["cpu"], (human_bytes(r["memory"]), r["memory"]), r["threads"], r["status"],
                       r["user"], r["abnormal"], r["exe"]] for r in rows]
        colors = ["#f59e0b" if r["abnormal"] else None for r in rows]
        self.table.set_rows(table_rows, data=rows, colors=colors)

    def save_thresholds(self):
        for k, sp in self.spins.items():
            self.ctx.settings.set(k, sp.value(), save=False)
        self.ctx.settings.save()
        self.notify("Đã lưu ngưỡng cảnh báo", "success")
        self.refresh_processes(force=True)

    def open_location(self):
        r = self.table.current_data()
        if r and r.get("exe"):
            open_path(r["exe"], select=True)
        else:
            self.notify("Không xác định được đường dẫn (cần quyền cao hơn hoặc tiến trình hệ thống)", "warning")

    def kill_selected(self):
        r = self.table.current_data()
        if not r:
            self.notify("Hãy chọn một tiến trình", "warning")
            return
        if not confirm_action(self, f"Kết thúc tiến trình {r['name']} (PID {r['pid']})",
                              "Tiến trình sẽ bị buộc dừng. Dữ liệu chưa lưu của ứng dụng có thể bị mất.",
                              "Người dùng sở hữu tiến trình hoặc Administrator",
                              "Ứng dụng bị đóng ngay lập tức; dừng tiến trình hệ thống có thể làm Windows mất ổn định.", danger=True):
            return
        self.submit(perf.kill_process, r["pid"], on_done=lambda n: (self.notify(f"Đã kết thúc {n}", "success"),
                                                                     self.refresh_processes(force=True)),
                    on_error=lambda e: self.error(f"Không kết thúc được tiến trình: {e}"))
