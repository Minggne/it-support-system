"""MODULE 9 - Event Log Explorer."""
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QSplitter,
                               QTabWidget, QTextBrowser)

from app.core.utils import truncate
from app.diagnostics import event_logs as el
from app.ui.pages.base import BasePage
from app.ui.theme import status_color
from app.ui.widgets.common import Card, DataTable, ProgressPanel, button

TIME_RANGES = [("1 giờ qua", 1), ("24 giờ qua", 24), ("7 ngày qua", 168), ("30 ngày qua", 720), ("Tất cả", 0)]


class EventLogPage(BasePage):
    key, icon, title, nav_title = "events", "📜", "Event Log Explorer", "Event Log Explorer"
    subtitle = "Đọc, lọc, nhóm và phân tích Windows Event Logs"

    def __init__(self, ctx):
        super().__init__(ctx)
        f = Card()
        g = QGridLayout()
        self.log = QComboBox()
        self.log.setEditable(True)
        self.log.addItems(["System", "Application", "Security", "Setup",
                           "Microsoft-Windows-Windows Defender/Operational"])
        self.time = QComboBox()
        for label, _h in TIME_RANGES:
            self.time.addItem(label)
        self.time.setCurrentIndex(1)
        self.levels = {}
        lv_row = QHBoxLayout()
        for name, checked in (("Critical", True), ("Error", True), ("Warning", True), ("Information", False)):
            cb = QCheckBox(name)
            cb.setChecked(checked)
            self.levels[name] = cb
            lv_row.addWidget(cb)
        lv_row.addStretch(1)
        self.ids = QLineEdit()
        self.ids.setPlaceholderText("VD: 41, 1000, 7031")
        self.source = QLineEdit()
        self.source.setPlaceholderText("VD: Microsoft-Windows-Kernel-Power")
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("Tìm trong nội dung lỗi...")
        self.keyword.returnPressed.connect(self.search)
        self.max = QSpinBox()
        self.max.setRange(10, 5000)
        self.max.setValue(300)
        g.addWidget(QLabel("Log:"), 0, 0)
        g.addWidget(self.log, 0, 1)
        g.addWidget(QLabel("Thời gian:"), 0, 2)
        g.addWidget(self.time, 0, 3)
        g.addWidget(QLabel("Mức độ:"), 0, 4)
        g.addLayout(lv_row, 0, 5)
        g.addWidget(QLabel("Event ID:"), 1, 0)
        g.addWidget(self.ids, 1, 1)
        g.addWidget(QLabel("Event Source:"), 1, 2)
        g.addWidget(self.source, 1, 3)
        g.addWidget(QLabel("Nội dung:"), 1, 4)
        g.addWidget(self.keyword, 1, 5)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        g.setColumnStretch(5, 2)
        f.lay.addLayout(g)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tối đa:"))
        row.addWidget(self.max)
        self.pinned_label = QLabel("")
        self.pinned_label.setObjectName("Muted")
        row.addWidget(self.pinned_label, 1)
        row.addWidget(button("📌  Đưa vào báo cáo", slot=self.pin_selected,
                             tooltip="Các sự kiện được ghim sẽ đưa vào lần chạy Quick/Full Check kế tiếp"))
        row.addWidget(button("Bỏ ghim tất cả", slot=self.clear_pins))
        row.addWidget(button("🔍  Tìm kiếm", "Primary", self.search))
        f.lay.addLayout(row)
        self.root.addWidget(f)
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tabs = QTabWidget()
        self.table = DataTable(["Thời gian", "Mức độ", "Event ID", "Nguồn", "Nội dung"], placeholder="Lọc nhanh kết quả...")
        self.table.selection_changed.connect(lambda: self._show(self.table.current_data()))
        self.groups = DataTable(["Số lần", "Mức độ", "Event ID", "Nguồn", "Lần đầu", "Lần cuối", "Nội dung mẫu"])
        self.groups.selection_changed.connect(lambda: self._show((self.groups.current_data() or {}).get("sample")))
        self.tabs.addTab(self.table, "Danh sách sự kiện")
        self.tabs.addTab(self.groups, "Nhóm sự kiện tương tự")
        split.addWidget(self.tabs)
        self.detail = QTextBrowser()
        split.addWidget(self.detail)
        split.setSizes([420, 200])
        self.root.addWidget(split, 1)
        self._update_pins()

    def on_first_show(self):
        self.search()

    def _params(self):
        ids = []
        for part in self.ids.text().replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                ids.append(int(part))
        levels = [el.LEVEL_CODES[n] for n, cb in self.levels.items() if cb.isChecked()]
        return dict(log_name=self.log.currentText().strip() or "System", levels=levels or None,
                    hours=TIME_RANGES[self.time.currentIndex()][1], event_ids=ids or None,
                    provider=self.source.text().strip() or None, keyword=self.keyword.text().strip(),
                    max_events=self.max.value())

    def search(self):
        if self.progress.busy:
            return
        p = self._params()
        h = self.submit(el.search_events, cancellable=True, on_progress=self.progress.update, on_done=self._loaded,
                        on_error=lambda e: self.progress.finish(f"Lỗi: {e}"), **p)
        self.progress.start(f"Đang đọc {p['log_name']}...", h)

    def _loaded(self, rows):
        self.table.set_rows([[r.get("Time"), r.get("LevelName"), r.get("Id"), r.get("ProviderName"),
                              truncate(r.get("Message"), 180)] for r in rows], data=rows,
                            cell_colors=[{1: status_color(r.get("LevelName"))} for r in rows])
        groups = el.group_events(rows)
        self.groups.set_rows([[g["count"], g["level"], g["id"], g["provider"], g["first"], g["last"],
                               truncate(g["sample"].get("Message"), 150)] for g in groups], data=groups,
                             cell_colors=[{1: status_color(g["level"])} for g in groups])
        self.progress.finish(f"{len(rows)} sự kiện · {len(groups)} nhóm")
        if rows:
            self.table.view.selectRow(0)

    def _show(self, e):
        if not e:
            return
        esc = html.escape
        self.detail.setHtml(
            f"<h3 style='margin:0'>Event {e.get('Id')} — {esc(str(e.get('ProviderName')))}</h3>"
            f"<p><b style='color:{status_color(e.get('LevelName'))}'>{esc(str(e.get('LevelName')))}</b> · {esc(str(e.get('Time')))}"
            f" · Log: {esc(str(e.get('LogName')))} · Record #{e.get('RecordId')} · {esc(str(e.get('MachineName')))}</p>"
            f"<p><b>Gợi ý xử lý:</b> {esc(e.get('Hint', ''))}</p>"
            f"<pre style='white-space:pre-wrap'>{esc(str(e.get('Message') or ''))}</pre>")

    def pin_selected(self):
        items = self.table.selected_data() if self.tabs.currentIndex() == 0 else \
            [g["sample"] for g in self.groups.selected_data() if g]
        items = [i for i in items if i]
        if not items:
            self.notify("Hãy chọn sự kiện cần đưa vào báo cáo", "warning")
            return
        existing = {(p.get("LogName"), p.get("RecordId")) for p in self.ctx.pinned_events}
        new = [i for i in items if (i.get("LogName"), i.get("RecordId")) not in existing]
        self.ctx.pinned_events.extend(new)
        self._update_pins()
        self.notify(f"Đã ghim {len(new)} sự kiện vào báo cáo kế tiếp", "success")

    def clear_pins(self):
        self.ctx.pinned_events.clear()
        self._update_pins()

    def _update_pins(self):
        n = len(self.ctx.pinned_events)
        self.pinned_label.setText(f"📌 {n} sự kiện đã ghim cho báo cáo" if n else "")
        self.ctx.events.pinned_changed.emit(n)
