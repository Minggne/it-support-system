"""MODULE 8 - Services & Startup Management."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QSplitter, QTabWidget, QTextBrowser,
                               QVBoxLayout, QWidget)
import html

from app.core.utils import truncate
from app.diagnostics import services as svc
from app.ui.pages.base import BasePage
from app.ui.theme import status_color
from app.ui.widgets.common import DataTable, ProgressPanel, ResultsView, button, confirm_action, open_path
from app.windows import service_manager


class ServicesPage(BasePage):
    key, icon, title, nav_title = "services", "⚙", "Services & Startup", "Services & Startup"
    subtitle = "Windows Services, dịch vụ quan trọng, ứng dụng khởi động cùng Windows và Scheduled Tasks"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("⟳  Làm mới", "Primary", self.refresh))
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_services(), "Windows Services")
        self.critical = ResultsView(show_module=False)
        self.tabs.addTab(self.critical, "Dịch vụ quan trọng")
        self.startup = DataTable(["Tên", "Trạng thái", "Publisher", "Lệnh", "Vị trí", "Người dùng"])
        self.tabs.addTab(self.startup, "Startup Applications")
        tw = QWidget()
        tl = QVBoxLayout(tw)
        tl.setContentsMargins(0, 6, 0, 0)
        self.include_ms = QCheckBox("Bao gồm task của Microsoft")
        self.include_ms.toggled.connect(lambda _: self.load_tasks())
        self.tasks_table = DataTable(["Tên task", "Thư mục", "Trạng thái", "Publisher", "Hành động", "Lần chạy cuối",
                                      "Kết quả", "Lần chạy tới", "Tác giả"])
        self.tasks_table.add_tool(self.include_ms)
        tl.addWidget(self.tasks_table)
        self.tabs.addTab(tw, "Scheduled Tasks")
        self.root.addWidget(self.tabs, 1)
        self._services = []
        self._tasks_loaded = False
        self.tabs.currentChanged.connect(self._tab_changed)

    def _build_services(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        self.filter = QComboBox()
        self.filter.addItems(["Tất cả", "Đang chạy", "Đã dừng", "Automatic nhưng đang dừng", "Disabled"])
        self.filter.currentIndexChanged.connect(lambda _: self._render_services())
        split = QSplitter(Qt.Orientation.Horizontal)
        self.svc_table = DataTable(["Tên dịch vụ", "Tên hiển thị", "Trạng thái", "Startup Type", "Tài khoản", "PID", "Đường dẫn"],
                                   placeholder="Tìm dịch vụ...", key_column=0)
        self.svc_table.add_tool(QLabel("Lọc:"))
        self.svc_table.add_tool(self.filter)
        self.svc_table.selection_changed.connect(self._show_service)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.svc_detail = QTextBrowser()
        rl.addWidget(self.svc_detail, 1)
        row = QHBoxLayout()
        row.addWidget(button("▶ Start", slot=lambda: self._control("start")))
        row.addWidget(button("■ Stop", "Danger", lambda: self._control("stop")))
        row.addWidget(button("⟳ Restart", slot=lambda: self._control("restart")))
        row.addWidget(button("📂", slot=self._open_service_path, tooltip="Mở vị trí tệp thực thi"))
        rl.addLayout(row)
        note = QLabel("Thay đổi trạng thái dịch vụ yêu cầu quyền Administrator và xác nhận.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        rl.addWidget(note)
        split.addWidget(self.svc_table)
        split.addWidget(right)
        split.setSizes([800, 330])
        lay.addWidget(split, 1)
        return w

    def on_first_show(self):
        self.refresh()

    def refresh(self):
        self.progress.start("Đang đọc danh sách dịch vụ và ứng dụng khởi động...")
        self.submit(svc.list_services, on_done=self._on_services,
                    on_error=lambda e: self.progress.finish(f"Lỗi đọc dịch vụ: {e}"))
        self.submit(svc.list_startup_apps, on_done=self._on_startup, on_error=lambda e: self.notify(f"Startup apps: {e}", "warning"))
        if self._tasks_loaded:
            self.load_tasks()

    def _tab_changed(self, idx):
        if idx == 3 and not self._tasks_loaded:
            self.load_tasks()

    def _on_services(self, rows):
        self._services = rows
        self._render_services()
        self.critical.set_results(svc.check_critical_services(rows))
        self.progress.finish(f"{len(rows)} dịch vụ")

    def _render_services(self):
        f = self.filter.currentIndex()
        rows = self._services
        if f == 1:
            rows = [s for s in rows if s.get("State") == "Running"]
        elif f == 2:
            rows = [s for s in rows if s.get("State") == "Stopped"]
        elif f == 3:
            rows = [s for s in rows if s.get("State") != "Running" and s.get("StartMode") == "Auto"]
        elif f == 4:
            rows = [s for s in rows if s.get("StartMode") == "Disabled"]
        colors = [status_color("Pass") if s.get("State") == "Running" else
                  status_color("Failed") if s.get("StartMode") == "Auto" else None for s in rows]
        self.svc_table.set_rows([[s.get("Name"), s.get("DisplayName"), s.get("State"),
                                  f"{s.get('StartMode')}{' (Delayed)' if s.get('DelayedAutoStart') else ''}",
                                  s.get("StartName"), s.get("ProcessId") or "", s.get("PathName")] for s in rows],
                                data=rows, cell_colors=[{2: c} if c else None for c in colors])

    def _show_service(self):
        s = self.svc_table.current_data()
        if not s:
            return
        e = html.escape
        base = (f"<h3>{e(str(s.get('DisplayName')))}</h3><p><b>Tên:</b> {e(str(s.get('Name')))}<br>"
                f"<b>Trạng thái:</b> {e(str(s.get('State')))} · <b>Startup:</b> {e(str(s.get('StartMode')))}<br>"
                f"<b>Tài khoản:</b> {e(str(s.get('StartName')))}<br><b>Đường dẫn:</b> {e(str(s.get('PathName')))}</p>"
                f"<p>{e(str(s.get('Description') or ''))}</p>")
        self.svc_detail.setHtml(base + "<p><i>Đang tải dependencies...</i></p>")
        name = s.get("Name")

        def show(deps):
            cur = self.svc_table.current_data()
            if not cur or cur.get("Name") != name:
                return
            dep = "".join(f"<li>{e(x)}</li>" for x in deps["DependsOn"]) or "<li>(không có)</li>"
            rev = "".join(f"<li>{e(x)}</li>" for x in deps["Dependents"]) or "<li>(không có)</li>"
            self.svc_detail.setHtml(base + f"<p><b>Phụ thuộc vào:</b></p><ul>{dep}</ul><p><b>Dịch vụ phụ thuộc:</b></p><ul>{rev}</ul>")

        self.submit(service_manager.get_dependencies, name, on_done=show,
                    on_error=lambda err: self.svc_detail.setHtml(base + f"<p>Không đọc được dependencies: {e(err)}</p>"))

    def _open_service_path(self):
        s = self.svc_table.current_data()
        if s:
            exe = svc.extract_exe(s.get("PathName"))
            if exe:
                open_path(exe, select=True)

    def _control(self, action):
        s = self.svc_table.current_data()
        if not s:
            self.notify("Hãy chọn một dịch vụ", "warning")
            return
        if not self.ctx.is_admin:
            self.notify("Thao tác này cần quyền Administrator. Hãy chạy lại ứng dụng với quyền Admin.", "warning")
            return
        labels = {"start": "Khởi động", "stop": "Dừng", "restart": "Khởi động lại"}
        critical = s.get("Name") in svc.CRITICAL_SERVICES
        if not confirm_action(self, f"{labels[action]} dịch vụ {s.get('DisplayName')}",
                              f"Thực hiện '{action}' cho dịch vụ {s.get('Name')}.", "Administrator",
                              ("Đây là dịch vụ QUAN TRỌNG của Windows - dừng có thể ảnh hưởng mạng/bảo mật/hệ thống. " if critical else "")
                              + "Các dịch vụ phụ thuộc cũng có thể bị dừng theo.", danger=action != "start" or critical):
            return
        self.progress.start(f"Đang {labels[action].lower()} {s.get('Name')}...")
        self.submit(service_manager.control_service, s.get("Name"), action,
                    on_done=lambda st: (self.notify(f"{s.get('Name')}: {st}", "success"), self.refresh()),
                    on_error=lambda e: (self.progress.finish("Thất bại"), self.error(f"Không thực hiện được: {e}")))

    def _on_startup(self, rows):
        self.startup.set_rows([[r.get("Name"), r.get("State"), r.get("Publisher"), r.get("Command"), r.get("Location"),
                                r.get("User")] for r in rows], data=rows,
                              colors=[None if r.get("State") == "Enabled" else "#94a3b8" for r in rows])

    def load_tasks(self):
        self._tasks_loaded = True
        self.progress.start("Đang đọc Scheduled Tasks...")
        self.submit(svc.list_scheduled_tasks, self.include_ms.isChecked(), on_done=self._on_tasks,
                    on_error=lambda e: self.progress.finish(f"Lỗi: {e}"))

    def _on_tasks(self, rows):
        self.tasks_table.set_rows([[r.get("TaskName"), r.get("TaskPath"), r.get("State"), r.get("Publisher"),
                                    truncate(r.get("Actions"), 120), r.get("LastRun"), r.get("LastResult"), r.get("NextRun"),
                                    r.get("Author")] for r in rows], data=rows,
                                  colors=["#94a3b8" if r.get("State") == "Disabled" else None for r in rows])
        self.progress.finish(f"{len(rows)} scheduled task")
