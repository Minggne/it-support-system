"""MODULE 5 - Storage & Disk Health."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QSplitter, QTabWidget,
                               QVBoxLayout, QWidget)

from app.core.utils import human_bytes
from app.diagnostics import storage
from app.diagnostics.performance import system_drive
from app.ui.pages.base import BasePage
from app.ui.widgets.common import (Card, DataTable, ProgressPanel, ResultsView, SectionTitle, button, confirm_action,
                                   open_path)


class StoragePage(BasePage):
    key, icon, title, nav_title = "storage", "💽", "Lưu trữ & sức khỏe ổ đĩa", "Storage & Disk Health"
    subtitle = "Dung lượng, Physical Disk, Filesystem, SMART, phân tích dung lượng và dọn dẹp tệp tạm"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_health(), "Ổ đĩa & sức khỏe")
        self.tabs.addTab(self._build_analyzer(), "Phân tích dung lượng")
        self.tabs.addTab(self._build_cleanup(), "Dọn dẹp tệp tạm")
        self.root.addWidget(self.tabs, 1)

    def _build_health(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        self.h_progress = ProgressPanel()
        bar.addWidget(self.h_progress, 1)
        bar.addWidget(button("⟳  Kiểm tra ổ đĩa", "Primary", self.refresh))
        lay.addLayout(bar)
        split = QSplitter(Qt.Orientation.Vertical)
        top = QSplitter(Qt.Orientation.Horizontal)
        c1 = Card()
        c1.lay.addWidget(SectionTitle("Logical Drives"))
        self.drives = DataTable(["Ổ", "Filesystem", "Tổng", "Đã dùng", "Còn trống", "% dùng"], searchable=False)
        c1.lay.addWidget(self.drives)
        c2 = Card()
        c2.lay.addWidget(SectionTitle("Physical Disks"))
        self.physical = DataTable(["Tên", "Loại", "Bus", "Dung lượng", "Health", "Operational", "Serial"], searchable=False)
        c2.lay.addWidget(self.physical)
        top.addWidget(c1)
        top.addWidget(c2)
        split.addWidget(top)
        mid = QSplitter(Qt.Orientation.Horizontal)
        c3 = Card()
        c3.lay.addWidget(SectionTitle("Volumes / Filesystem"))
        self.volumes = DataTable(["Ổ", "Nhãn", "Filesystem", "Loại", "Health", "Trạng thái", "Kích thước", "Còn trống"], searchable=False)
        c3.lay.addWidget(self.volumes)
        c4 = Card()
        c4.lay.addWidget(SectionTitle("SMART / Reliability (cần Admin)"))
        self.smart = DataTable(["Ổ", "Nhiệt độ", "Max", "Wear %", "Giờ hoạt động", "Lỗi đọc", "Lỗi đọc không sửa",
                                "Lỗi ghi", "Lỗi ghi không sửa"], searchable=False)
        c4.lay.addWidget(self.smart)
        mid.addWidget(c3)
        mid.addWidget(c4)
        split.addWidget(mid)
        c5 = Card()
        c5.lay.addWidget(SectionTitle("Kết quả kiểm tra"))
        self.results = ResultsView(show_module=False)
        c5.lay.addWidget(self.results)
        split.addWidget(c5)
        split.setSizes([180, 180, 300])
        lay.addWidget(split, 1)
        return w

    def refresh(self):
        h = self.submit(storage.collect_storage, cancellable=True, on_progress=self.h_progress.update,
                        on_done=self._loaded, on_error=lambda e: self.h_progress.finish(f"Lỗi: {e}"))
        self.h_progress.start("Đang kiểm tra ổ đĩa...", h)

    def _loaded(self, data):
        t = self.ctx.settings
        self.drives.set_rows([[d["mount"], d["fstype"], (human_bytes(d["total"]), d["total"]), (human_bytes(d["used"]), d["used"]),
                               (human_bytes(d["free"]), d["free"]), d["percent"]] for d in data["drives"]],
                             colors=["#ef4444" if d["percent"] >= t.get("disk_fail") else "#f59e0b" if d["percent"] >= t.get("disk_warn")
                                     else None for d in data["drives"]])
        self.physical.set_rows([[p.get("FriendlyName"), p.get("MediaType"), p.get("BusType"), (human_bytes(p.get("Size")), p.get("Size") or 0),
                                 p.get("HealthStatus"), p.get("OperationalStatus"), (p.get("SerialNumber") or "").strip()]
                                for p in data["physical"]])
        self.volumes.set_rows([[f"{v.get('DriveLetter')}:", v.get("FileSystemLabel"), v.get("FileSystem"), v.get("DriveType"),
                                v.get("HealthStatus"), v.get("OperationalStatus"), (human_bytes(v.get("Size")), v.get("Size") or 0),
                                (human_bytes(v.get("SizeRemaining")), v.get("SizeRemaining") or 0)] for v in data["volumes"]])
        self.smart.set_rows([[s.get("Disk"), s.get("Temperature"), s.get("TemperatureMax"), s.get("Wear"), s.get("PowerOnHours"),
                              s.get("ReadErrorsTotal"), s.get("ReadErrorsUncorrected"), s.get("WriteErrorsTotal"),
                              s.get("WriteErrorsUncorrected")] for s in data["smart"]])
        self.results.set_results(storage.storage_checks(data, t.get("disk_warn"), t.get("disk_fail")))
        self.h_progress.finish("Đã kiểm tra ổ đĩa")

    # ------------------------------------------------------------ Analyzer
    def _build_analyzer(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        card = Card()
        row = QHBoxLayout()
        self.a_path = QLineEdit(os.path.expanduser("~"))
        row.addWidget(QLabel("Thư mục:"))
        row.addWidget(self.a_path, 1)
        row.addWidget(button("Chọn...", slot=self._browse))
        row.addWidget(button(f"Ổ hệ thống ({system_drive()})", slot=lambda: self.a_path.setText(system_drive())))
        self.a_top = QSpinBox()
        self.a_top.setRange(10, 500)
        self.a_top.setValue(50)
        row.addWidget(QLabel("Top:"))
        row.addWidget(self.a_top)
        row.addWidget(button("🔎  Phân tích", "Primary", self.analyze))
        card.lay.addLayout(row)
        self.a_progress = ProgressPanel()
        card.lay.addWidget(self.a_progress)
        lay.addWidget(card)
        split = QSplitter(Qt.Orientation.Horizontal)
        c1 = Card()
        c1.lay.addWidget(SectionTitle("Thư mục chiếm nhiều dung lượng"))
        self.a_folders = DataTable(["Thư mục", "Kích thước"])
        self.a_folders.activated.connect(lambda p: p and open_path(p))
        c1.lay.addWidget(self.a_folders)
        c2 = Card()
        c2.lay.addWidget(SectionTitle("Tệp lớn nhất"))
        self.a_files = DataTable(["Tệp", "Kích thước"])
        self.a_files.activated.connect(lambda p: p and open_path(p, select=True))
        c2.lay.addWidget(self.a_files)
        split.addWidget(c1)
        split.addWidget(c2)
        lay.addWidget(split, 1)
        hint = QLabel("Nhấp đúp để mở thư mục / hiển thị tệp trong Explorer.")
        hint.setObjectName("Muted")
        lay.addWidget(hint)
        return w

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục", self.a_path.text())
        if d:
            self.a_path.setText(d)

    def analyze(self):
        path = self.a_path.text().strip()
        if not os.path.isdir(path):
            self.notify("Thư mục không tồn tại", "warning")
            return
        if self.a_progress.busy:
            return
        h = self.submit(storage.find_large_items, path, self.a_top.value(), cancellable=True,
                        on_progress=self.a_progress.update, on_done=self._analyzed,
                        on_error=lambda e: self.a_progress.finish(f"Dừng: {e}"))
        self.a_progress.start(f"Đang quét {path}...", h)

    def _analyzed(self, r):
        self.a_folders.set_rows([[p, (human_bytes(s), s)] for p, s in r["folders"]], data=[p for p, _ in r["folders"]])
        self.a_files.set_rows([[p, (human_bytes(s), s)] for p, s in r["files"]], data=[p for p, _ in r["files"]])
        self.a_progress.finish(f"Đã quét {r['scanned']:,} tệp ({r['errors']} mục không truy cập được)", 0)

    # ------------------------------------------------------------ Cleanup
    def _build_cleanup(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        card = Card()
        desc = QLabel("Chỉ xóa tệp tạm cũ hơn số giờ chỉ định. Tệp đang được ứng dụng sử dụng sẽ tự động bỏ qua. "
                      "Xóa C:\\Windows\\Temp đầy đủ cần quyền Administrator.")
        desc.setWordWrap(True)
        desc.setObjectName("Muted")
        card.lay.addWidget(desc)
        row = QHBoxLayout()
        self.c_age = QSpinBox()
        self.c_age.setRange(0, 24 * 30)
        self.c_age.setValue(24)
        self.c_age.setSuffix(" giờ")
        row.addWidget(QLabel("Chỉ xóa tệp cũ hơn:"))
        row.addWidget(self.c_age)
        row.addStretch(1)
        row.addWidget(button("🔎  Quét tệp tạm", slot=self.scan_temp))
        row.addWidget(button("🗑  Dọn dẹp", "Danger", self.clean_temp))
        card.lay.addLayout(row)
        self.c_progress = ProgressPanel()
        card.lay.addWidget(self.c_progress)
        lay.addWidget(card)
        self.c_table = DataTable(["Vị trí", "Số tệp", "Tổng dung lượng", "Tệp đủ điều kiện xóa", "Dung lượng giải phóng"], searchable=False)
        lay.addWidget(self.c_table, 1)
        self.c_result = QLabel("")
        lay.addWidget(self.c_result)
        return w

    def scan_temp(self, then_clean=False):
        h = self.submit(storage.scan_temp, self.c_age.value(), cancellable=True,
                        on_done=lambda rows: self._scanned(rows, then_clean),
                        on_error=lambda e: self.c_progress.finish(f"Lỗi: {e}"))
        self.c_progress.start("Đang quét tệp tạm...", h)

    def _scanned(self, rows, then_clean=False):
        self.c_table.set_rows([[r["path"], r["files"], (human_bytes(r["size"]), r["size"]), r["old_files"],
                                (human_bytes(r["old_size"]), r["old_size"])] for r in rows])
        total = sum(r["old_size"] for r in rows)
        self.c_progress.finish(f"Có thể giải phóng khoảng {human_bytes(total)}")
        self._temp_scan = rows
        if then_clean:
            self._confirm_clean(rows)

    def clean_temp(self):
        self.tabs.setCurrentIndex(2)
        self.scan_temp(then_clean=True)

    def _confirm_clean(self, rows):
        total = sum(r["old_size"] for r in rows)
        count = sum(r["old_files"] for r in rows)
        if not confirm_action(self, "Dọn dẹp Temporary Files",
                              f"Xóa {count:,} tệp ({human_bytes(total)}) cũ hơn {self.c_age.value()} giờ tại: "
                              + "; ".join(r["path"] for r in rows),
                              "Người dùng thường (Windows\\Temp cần Administrator)",
                              "Tệp bị xóa vĩnh viễn (không vào Recycle Bin). Không ảnh hưởng tài liệu cá nhân.", danger=True):
            return
        h = self.submit(storage.clean_temp, self.c_age.value(), cancellable=True, on_progress=self.c_progress.update,
                        on_done=self._cleaned, on_error=lambda e: self.c_progress.finish(f"Dừng: {e}"))
        self.c_progress.start("Đang dọn dẹp...", h)

    def _cleaned(self, r):
        msg = f"Đã xóa {r['deleted']:,} tệp, giải phóng {human_bytes(r['freed'])} ({r['errors']} tệp đang dùng/không có quyền)"
        self.c_result.setText(msg)
        self.c_progress.finish("Dọn dẹp hoàn tất")
        self.notify(msg, "success")
        self.scan_temp()

    def on_first_show(self):
        self.refresh()
