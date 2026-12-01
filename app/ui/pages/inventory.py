"""MODULE 10 - Hardware & Software Inventory."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QSplitter, QTabWidget, QVBoxLayout, QWidget

from app.core.settings import reports_dir
from app.diagnostics import inventory as inv
from app.diagnostics.system import get_basic_info
from app.ui.pages.base import BasePage
from app.ui.widgets.common import Card, DataTable, ProgressPanel, SectionTitle, button, confirm_action

SW_COLUMNS = ["Name", "Version", "Publisher", "InstallDate", "Size", "Scope", "InstallLocation", "UninstallString"]
HW_COLUMNS = ["Category", "Item", "Detail"]


class InventoryPage(BasePage):
    key, icon, title, nav_title = "inventory", "📦", "Kiểm kê phần cứng & phần mềm", "Hardware & Software Inventory"
    subtitle = "Danh sách phần cứng, phần mềm đã cài, xuất CSV/JSON và lưu lịch sử kiểm kê"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("💾  Lưu snapshot", slot=self.save_snapshot))
        self.header.add_action(button("⬇  CSV", slot=lambda: self.export("csv")))
        self.header.add_action(button("⬇  JSON", slot=lambda: self.export("json")))
        self.header.add_action(button("⟳  Làm mới", "Primary", self.refresh))
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        self.tabs = QTabWidget()
        self.hw = DataTable(["Danh mục", "Thành phần", "Chi tiết"], placeholder="Tìm phần cứng...")
        self.sw = DataTable(["Tên ứng dụng", "Phiên bản", "Nhà phát hành", "Ngày cài", "Dung lượng", "Phạm vi", "Vị trí cài đặt"],
                            placeholder="Tìm theo tên, phiên bản, nhà phát hành...")
        self.tabs.addTab(self.hw, "Hardware Inventory")
        self.tabs.addTab(self.sw, "Installed Software")
        self.tabs.addTab(self._build_history(), "Lịch sử kiểm kê")
        self.root.addWidget(self.tabs, 1)
        self._hw, self._sw = [], []

    def _build_history(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        c1 = Card()
        c1.lay.addWidget(SectionTitle("Snapshot phần mềm đã lưu"))
        self.snaps = DataTable(["ID", "Thời gian", "Máy tính", "Ghi chú"], searchable=False)
        c1.lay.addWidget(self.snaps)
        row = QHBoxLayout()
        row.addWidget(button("So sánh với hiện tại", "Primary", self.compare_snapshot))
        row.addWidget(button("Xóa", slot=self.delete_snapshot))
        row.addStretch(1)
        c1.lay.addLayout(row)
        c2 = Card()
        c2.lay.addWidget(SectionTitle("Thay đổi phần mềm"))
        self.diff_info = QLabel("Chọn một snapshot và nhấn 'So sánh với hiện tại'.")
        self.diff_info.setObjectName("Muted")
        c2.lay.addWidget(self.diff_info)
        self.diff = DataTable(["Thay đổi", "Ứng dụng", "Phiên bản cũ", "Phiên bản mới"])
        c2.lay.addWidget(self.diff)
        split.addWidget(c1)
        split.addWidget(c2)
        split.setSizes([380, 700])
        lay.addWidget(split, 1)
        return w

    def on_first_show(self):
        self.refresh()
        self.load_snapshots()

    def refresh(self):
        self.progress.start("Đang kiểm kê phần mềm và phần cứng...")
        self.submit(inv.get_installed_software, on_done=self._on_sw, on_error=lambda e: self.error(f"Phần mềm: {e}"))
        h = self.submit(inv.get_hardware_inventory, cancellable=True, on_progress=self.progress.update, on_done=self._on_hw,
                        on_error=lambda e: self.progress.finish(f"Lỗi: {e}"))
        self.progress.set_handle(h)

    def _on_sw(self, rows):
        self._sw = rows
        self.sw.set_rows([[r["Name"], r["Version"], r["Publisher"], r["InstallDate"], (inv.software_size_text(r), r.get("Size") or 0),
                           r["Scope"], r["InstallLocation"]] for r in rows], data=rows)

    def _on_hw(self, rows):
        self._hw = rows
        self.hw.set_rows([[r["Category"], r["Item"], r["Detail"]] for r in rows])
        self.progress.finish(f"{len(rows)} mục phần cứng · {len(self._sw)} phần mềm")

    def export(self, fmt):
        is_sw = self.tabs.currentIndex() != 0
        rows, cols = (self._sw, SW_COLUMNS) if is_sw else (self._hw, HW_COLUMNS)
        if not rows:
            self.notify("Chưa có dữ liệu để xuất", "warning")
            return
        name = f"{'software' if is_sw else 'hardware'}_inventory_{get_basic_info()['computer']}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(self, "Xuất dữ liệu", str(reports_dir() / name),
                                              "CSV (*.csv)" if fmt == "csv" else "JSON (*.json)")
        if path:
            inv.export_rows(rows, path, cols)
            self.notify(f"Đã xuất {len(rows)} dòng: {path}", "success")

    def save_snapshot(self):
        if not self._sw:
            self.notify("Chưa có dữ liệu phần mềm", "warning")
            return
        computer = get_basic_info()["computer"]
        self.ctx.db.save_snapshot("software", self._sw, computer, f"{len(self._sw)} ứng dụng")
        if self._hw:
            self.ctx.db.save_snapshot("hardware", self._hw, computer, f"{len(self._hw)} mục")
        self.load_snapshots()
        self.notify("Đã lưu snapshot kiểm kê vào lịch sử", "success")

    def load_snapshots(self):
        snaps = self.ctx.db.list_snapshots("software")
        self.snaps.set_rows([[s["id"], s["created_at"].replace("T", " "), s["computer"], s["note"]] for s in snaps], data=snaps)

    def compare_snapshot(self):
        s = self.snaps.current_data()
        if not s or not self._sw:
            self.notify("Chọn một snapshot (và chờ tải danh sách phần mềm hiện tại)", "warning")
            return
        old = self.ctx.db.get_snapshot(s["id"]) or []
        rows = inv.diff_software(old, self._sw)
        colors = {"Mới cài": "#22c55e", "Đã gỡ": "#ef4444", "Đổi phiên bản": "#f59e0b"}
        self.diff.set_rows([[r["Change"], r["Name"], r["Old"], r["New"]] for r in rows],
                           cell_colors=[{0: colors[r["Change"]]} for r in rows])
        self.diff_info.setText(f"So với snapshot #{s['id']} ({s['created_at'].replace('T', ' ')}): {len(rows)} thay đổi")

    def delete_snapshot(self):
        s = self.snaps.current_data()
        if s and confirm_action(self, f"Xóa snapshot #{s['id']}", "Snapshot sẽ bị xóa khỏi lịch sử.", "", "Không thể hoàn tác."):
            self.ctx.db.delete_snapshot(s["id"])
            self.load_snapshots()
