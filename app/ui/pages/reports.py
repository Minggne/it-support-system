"""MODULE 12 - Report Generation & History."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QSplitter, QVBoxLayout

from app.core.models import Status
from app.core.settings import reports_dir
from app.diagnostics.event_logs import events_to_results
from app.reports import report_generator as rg
from app.ui.pages.base import BasePage
from app.ui.theme import status_color
from app.ui.widgets.common import Card, DataTable, ProgressPanel, ResultsView, SectionTitle, button, confirm_action, open_path

CHANGE_COLORS = {"Xấu đi": "#ef4444", "Cải thiện": "#22c55e", "Mới": "#3b82f6", "Không còn": "#94a3b8", "Không đổi": None}


class CompareDialog(QDialog):
    def __init__(self, parent, old, new, rows):
        super().__init__(parent)
        self.setWindowTitle(f"So sánh lần kiểm tra #{old['id']} → #{new['id']}")
        self.resize(1050, 600)
        lay = QVBoxLayout(self)
        worse = sum(1 for r in rows if r["change"] == "Xấu đi")
        better = sum(1 for r in rows if r["change"] == "Cải thiện")
        lay.addWidget(QLabel(f"#{old['id']} ({old['started_at']}) → #{new['id']} ({new['started_at']}) · "
                             f"Xấu đi: {worse} · Cải thiện: {better}"))
        t = DataTable(["Thay đổi", "Module", "Kiểm tra", "Trước", "Sau", "Kết quả mới"])
        t.set_rows([[r["change"], r["module"], r["name"], r["old"], r["new"], r["new_msg"] or r["old_msg"]] for r in rows],
                   cell_colors=[{0: CHANGE_COLORS[r["change"]], 3: status_color(r["old"]), 4: status_color(r["new"])}
                                if CHANGE_COLORS[r["change"]] else {3: status_color(r["old"]), 4: status_color(r["new"])} for r in rows])
        lay.addWidget(t, 1)
        lay.addWidget(button("Đóng", slot=self.accept), 0, Qt.AlignmentFlag.AlignRight)


class ReportsPage(BasePage):
    key, icon, title, nav_title = "reports", "📑", "Báo cáo & lịch sử", "Reports & History"
    subtitle = "Quick Check / Full Diagnostics, lịch sử kiểm tra, xuất HTML/JSON/CSV và so sánh"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("📂  Thư mục báo cáo", slot=lambda: open_path(str(reports_dir()))))
        self.header.add_action(button("🩺  Full System Diagnostics", slot=lambda: self.start_scan("full")))
        self.header.add_action(button("⚡  Quick System Check", "Primary", lambda: self.start_scan("quick")))
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = Card()
        left.lay.addWidget(SectionTitle("Lịch sử kiểm tra"))
        self.history = DataTable(["ID", "Loại", "Thời gian", "Tổng thể", "Pass", "Warn", "Fail", "Unk"],
                                 placeholder="Tìm theo ngày, loại, nội dung lỗi...")
        self.history.search.textChanged.disconnect()
        self.history.search.textChanged.connect(lambda _: self.load_history())
        self.history.selection_changed.connect(self._show_selected)
        left.lay.addWidget(self.history, 1)
        row = QHBoxLayout()
        row.addWidget(button("So sánh 2 lần", slot=self.compare, tooltip="Chọn 2 dòng (Ctrl+Click) để so sánh"))
        row.addWidget(button("Xóa", slot=self.delete))
        row.addStretch(1)
        left.lay.addLayout(row)
        right = Card()
        head = QHBoxLayout()
        self.detail_title = SectionTitle("Chọn một lần kiểm tra")
        head.addWidget(self.detail_title)
        head.addStretch(1)
        for fmt in ("html", "json", "csv"):
            head.addWidget(button(f"⬇ {fmt.upper()}", slot=lambda _=False, f=fmt: self.export(f)))
        right.lay.addLayout(head)
        self.results = ResultsView()
        right.lay.addWidget(self.results, 1)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([430, 800])
        self.root.addWidget(split, 1)
        self._scan = None

    def on_first_show(self):
        self.load_history()

    def load_history(self):
        scans = self.ctx.db.list_scans(self.history.search.text().strip())
        names = {"quick": "Quick", "full": "Full"}
        self.history.set_rows([[s["id"], names.get(s["scan_type"], s["scan_type"]), s["started_at"].replace("T", " "),
                                s["overall"], s["pass_count"], s["warning_count"], s["failed_count"], s["unknown_count"]]
                               for s in scans], data=scans, cell_colors=[{3: status_color(s["overall"])} for s in scans],
                              bold_columns=(3,))

    def start_scan(self, kind: str):
        if self.progress.busy:
            self.notify("Một lần kiểm tra đang chạy", "warning")
            return
        extra = events_to_results(self.ctx.pinned_events) if self.ctx.pinned_events else None
        label = "Quick System Check" if kind == "quick" else "Full System Diagnostics"
        h = self.submit(self.ctx.scans.run_scan, kind, extra_results=extra, cancellable=True, name=label,
                        on_progress=self.progress.update, on_done=self._scan_done,
                        on_error=lambda e: (self.progress.finish(f"{label}: {e}"), self.notify(f"{label}: {e}", "warning")))
        self.progress.start(f"Đang chạy {label}...", h)
        self.notify(f"Bắt đầu {label}", "info")

    def _scan_done(self, scan):
        self.progress.finish(f"Hoàn tất #{scan['id']}: {scan['overall']}")
        if self.ctx.pinned_events:
            self.ctx.pinned_events.clear()
            self.ctx.events.pinned_changed.emit(0)
        self.load_history()
        self.history.view.selectRow(0)
        self._display(scan)
        self.ctx.events.scan_completed.emit(scan)
        level = {"Pass": "success", "Warning": "warning", "Failed": "error"}.get(scan["overall"], "info")
        self.notify(f"Kiểm tra #{scan['id']} hoàn tất: {scan['overall']} (Failed {scan['failed_count']}, "
                    f"Warning {scan['warning_count']})", level)

    def _show_selected(self):
        s = self.history.current_data()
        if s:
            self._display(self.ctx.db.get_scan(s["id"]))

    def _display(self, scan):
        if not scan:
            return
        self._scan = scan
        kind = rg.SCAN_TYPES.get(scan["scan_type"], scan["scan_type"])
        self.detail_title.setText(f"#{scan['id']} · {kind} · {scan['started_at'].replace('T', ' ')} · {scan['computer']}")
        self.results.set_results(scan["results"])

    def export(self, fmt):
        if not self._scan:
            self.notify("Hãy chọn một lần kiểm tra để xuất", "warning")
            return
        filters = {"html": "HTML (*.html)", "json": "JSON (*.json)", "csv": "CSV (*.csv)"}
        path, _ = QFileDialog.getSaveFileName(self, "Xuất báo cáo", str(reports_dir() / rg.default_filename(self._scan, fmt)),
                                              filters[fmt])
        if not path:
            return
        try:
            rg.export_scan(self._scan, path)
        except OSError as exc:
            self.error(f"Không xuất được báo cáo: {exc}")
            return
        self.notify(f"Đã xuất báo cáo: {path}", "success")
        if fmt == "html":
            open_path(path)

    def compare(self):
        sel = [s for s in self.history.selected_data() if s]
        if len(sel) != 2:
            self.notify("Hãy chọn đúng 2 lần kiểm tra (giữ Ctrl để chọn nhiều)", "warning")
            return
        a, b = sorted(sel, key=lambda s: s["id"])
        old, new = self.ctx.db.get_scan(a["id"]), self.ctx.db.get_scan(b["id"])
        CompareDialog(self, old, new, rg.compare_scans(old, new)).exec()

    def delete(self):
        sel = [s for s in self.history.selected_data() if s]
        if sel and confirm_action(self, f"Xóa {len(sel)} lần kiểm tra", "Kết quả sẽ bị xóa khỏi lịch sử.", "", "Không thể hoàn tác."):
            for s in sel:
                self.ctx.db.delete_scan(s["id"])
            self._scan = None
            self.results.set_results([])
            self.load_history()


__all__ = ["ReportsPage", "Status"]
