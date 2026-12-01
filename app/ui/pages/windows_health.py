"""MODULE 7 - Windows Health & Crash Diagnostics."""
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSpinBox, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from app.core.utils import human_bytes, truncate
from app.diagnostics import windows_health as wh
from app.ui.pages.base import BasePage
from app.ui.theme import status_color
from app.ui.widgets.common import DataTable, ProgressPanel, ResultsView, button, open_path


class WindowsHealthPage(BasePage):
    key, icon, title, nav_title = "health", "💥", "Windows Health & Crash", "Windows Health"
    subtitle = "Phiên bản, Windows Update, Pending Restart, Application Crash/Hang, BSOD, Crash Dump"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.days = QSpinBox()
        self.days.setRange(1, 90)
        self.days.setValue(int(ctx.settings.get("event_days")))
        self.days.setSuffix(" ngày")
        self.header.add_action(QLabel("Phân tích trong:"))
        self.header.add_action(self.days)
        self.header.add_action(button("🛠  SFC / DISM", slot=lambda: self.ctx.navigate("maintenance")))
        self.header.add_action(button("▶  Kiểm tra", "Primary", self.run_checks))
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        split = QSplitter(Qt.Orientation.Vertical)
        self.results = ResultsView(show_module=False)
        split.addWidget(self.results)
        self.tabs = QTabWidget()
        ev = QWidget()
        el = QHBoxLayout(ev)
        el.setContentsMargins(0, 6, 0, 0)
        self.events = DataTable(["Thời gian", "Loại", "Event ID", "Nguồn", "Ứng dụng", "Mô tả"])
        self.events.selection_changed.connect(self._show_event)
        self.event_detail = QTextBrowser()
        es = QSplitter(Qt.Orientation.Horizontal)
        es.addWidget(self.events)
        es.addWidget(self.event_detail)
        es.setSizes([700, 350])
        el.addWidget(es)
        self.tabs.addTab(ev, "Sự cố gần đây")
        self.dumps = DataTable(["Tệp", "Loại", "Kích thước", "Thời gian"])
        self.dumps.activated.connect(lambda p: p and open_path(p, select=True))
        self.tabs.addTab(self.dumps, "Crash Dump Files")
        self.hotfixes = DataTable(["HotFix ID", "Mô tả", "Ngày cài", "Cài bởi"])
        self.tabs.addTab(self.hotfixes, "Bản cập nhật đã cài")
        pend = QWidget()
        pl = QVBoxLayout(pend)
        pl.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tìm bản cập nhật chưa cài qua Windows Update Agent (có thể mất vài phút)."))
        row.addStretch(1)
        row.addWidget(button("🔍  Tìm bản cập nhật", slot=self.find_updates))
        pl.addLayout(row)
        self.pending_progress = ProgressPanel()
        pl.addWidget(self.pending_progress)
        self.pending = DataTable(["Tiêu đề", "KB", "Mức độ", "Dung lượng", "Cần khởi động lại"])
        pl.addWidget(self.pending, 1)
        self.tabs.addTab(pend, "Cập nhật đang chờ")
        split.addWidget(self.tabs)
        split.setSizes([360, 320])
        self.root.addWidget(split, 1)

    def on_first_show(self):
        self.run_checks()

    def run_checks(self):
        if self.progress.busy:
            return
        days = self.days.value()
        h = self.submit(wh.run_health_checks, days, self.ctx.settings.get("update_warn_days"), cancellable=True,
                        on_progress=self.progress.update, on_done=self._done,
                        on_error=lambda e: self.progress.finish(f"Dừng: {e}"))
        self.progress.start("Đang kiểm tra tình trạng Windows...", h)

    def _done(self, data):
        self.results.set_results(data["results"])
        ev = data["events"]
        self.events.set_rows([[e.get("Time"), e.get("Category"), e.get("Id"), e.get("ProviderName"), e.get("App"),
                               truncate(e.get("Message"), 140)] for e in ev], data=ev,
                             colors=[status_color("Failed") if "BugCheck" in e.get("Category", "") else None for e in ev])
        self.dumps.set_rows([[d["path"], d["type"], (human_bytes(d["size"]), d["size"]), d["modified"]] for d in data["dumps"]],
                            data=[d["path"] for d in data["dumps"]])
        self.hotfixes.set_rows([[h.get("HotFixID"), h.get("Description"), h.get("InstalledOn"), h.get("InstalledBy")]
                                for h in data["hotfixes"]])
        self.progress.finish(f"Hoàn tất · {len(ev)} sự kiện sự cố trong {self.days.value()} ngày")

    def _show_event(self):
        e = self.events.current_data()
        if not e:
            return
        esc = html.escape
        self.event_detail.setHtml(
            f"<h3>{esc(e.get('Category', ''))} — Event {e.get('Id')}</h3>"
            f"<p><b>Thời gian:</b> {esc(e.get('Time', ''))}<br><b>Nguồn:</b> {esc(str(e.get('ProviderName')))}<br>"
            f"<b>Log:</b> {esc(str(e.get('LogName')))}</p>"
            f"<p><b>Hướng xử lý:</b> {esc(e.get('Hint', ''))}</p>"
            f"<pre style='white-space:pre-wrap'>{esc(str(e.get('Message') or ''))}</pre>")

    def find_updates(self):
        if self.pending_progress.busy:
            return
        h = self.submit(wh.check_pending_updates, cancellable=True, on_progress=self.pending_progress.update,
                        on_done=self._updates, on_error=lambda e: self.pending_progress.finish(f"Lỗi: {e}"))
        self.pending_progress.start("Đang tìm bản cập nhật...", h)

    def _updates(self, rows):
        self.pending.set_rows([[r.get("Title"), r.get("KB"), r.get("Severity"), (human_bytes(r.get("Size")), r.get("Size") or 0),
                                r.get("Reboot")] for r in rows])
        self.pending_progress.finish(f"Có {len(rows)} bản cập nhật chưa cài" if rows else "Máy đã cập nhật đầy đủ", 0)
