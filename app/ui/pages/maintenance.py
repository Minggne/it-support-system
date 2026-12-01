"""MODULE 11 - Maintenance Toolbox."""
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSplitter, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

from app.core.utils import human_bytes
from app.diagnostics import storage
from app.diagnostics.maintenance import ACTIONS, ACTIONS_BY_KEY, open_target, run_action
from app.ui.pages.base import BasePage
from app.ui.widgets.common import Card, ConsoleOutput, ProgressPanel, SectionTitle, button, confirm_action


class ActionCard(Card):
    def __init__(self, action, on_run):
        super().__init__(spacing=5)
        self.setMinimumWidth(260)
        t = SectionTitle(f"{action.icon}  {action.name}")
        d = QLabel(action.description)
        d.setWordWrap(True)
        p = QLabel(f"🔐 {action.permission}")
        p.setObjectName("Muted")
        p.setWordWrap(True)
        self.lay.addWidget(t)
        self.lay.addWidget(d)
        self.lay.addWidget(p)
        self.lay.addStretch(1)
        label = "Mở" if action.kind == "open" else "Thực hiện"
        self.lay.addWidget(button(label, "Primary" if not action.danger else "", lambda: on_run(action.key)))


class MaintenancePage(BasePage):
    key, icon, title, nav_title = "maintenance", "🧰", "Maintenance Toolbox", "Maintenance Toolbox"
    subtitle = "Công cụ bảo trì - mỗi thao tác đều hiển thị quyền, tác động và yêu cầu xác nhận"

    def __init__(self, ctx):
        super().__init__(ctx)
        if not ctx.is_admin:
            note = QLabel("ℹ SFC/DISM và một số thao tác yêu cầu quyền Administrator. Dùng nút 'Chạy với quyền Admin' trên thanh tiêu đề.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            self.root.addWidget(note)
        split = QSplitter(Qt.Orientation.Vertical)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setSpacing(10)
        grid.setContentsMargins(0, 0, 6, 0)
        for i, a in enumerate(ACTIONS):
            grid.addWidget(ActionCard(a, self.trigger), i // 4, i % 4)
        scroll.setWidget(holder)
        split.addWidget(scroll)
        out = Card()
        head = QHBoxLayout()
        head.addWidget(SectionTitle("Kết quả thực thi"))
        head.addStretch(1)
        head.addWidget(button("Xóa", slot=lambda: self.console.clear()))
        out.lay.addLayout(head)
        self.progress = ProgressPanel()
        out.lay.addWidget(self.progress)
        self.console = ConsoleOutput()
        out.lay.addWidget(self.console, 1)
        split.addWidget(out)
        split.setSizes([420, 260])
        self.root.addWidget(split, 1)

    def trigger(self, key: str):
        a = ACTIONS_BY_KEY[key]
        if a.kind == "open":
            try:
                open_target(a.target)
                self.console.write(f"Đã mở {a.name} ({a.target})")
            except Exception as exc:  # noqa: BLE001
                self.error(f"Không mở được {a.name}: {exc}")
            return
        if key == "network_check":
            self.ctx.navigate("network").run_workflow()
            return
        if key == "recheck":
            self.ctx.navigate("reports").start_scan("quick")
            return
        if key == "clean_temp":
            self._clean_temp()
            return
        if self.progress.busy:
            self.notify("Đang có thao tác bảo trì chạy, hãy chờ hoặc hủy", "warning")
            return
        if a.requires_admin and not self.ctx.is_admin:
            self.notify(f"'{a.name}' yêu cầu quyền Administrator. Hãy chạy lại ứng dụng với quyền Admin.", "warning")
            return
        if not confirm_action(self, a.name, a.description, a.permission, a.impact, a.danger):
            return
        self.console.write(f"\n=== {a.name} ===")
        h = self.submit(run_action, a, cancellable=True,
                        on_progress=lambda p, t: self.console.write(t) if p < 0 else None,
                        on_done=lambda r: self._done(a, r), on_error=lambda e: self._failed(a, e))
        self.progress.start(f"Đang chạy {a.name}...", h)

    def _done(self, a, r):
        ok = r["code"] == 0
        self.progress.finish(f"{a.name}: {'thành công' if ok else 'mã thoát ' + str(r['code'])}")
        self.notify(f"{a.name} hoàn tất" + ("" if ok else f" (mã {r['code']}) - xem chi tiết bên dưới"),
                    "success" if ok else "warning")

    def _failed(self, a, e):
        self.console.write(f"Lỗi: {e}")
        self.progress.finish(f"{a.name}: {e}")

    def _clean_temp(self):
        a = ACTIONS_BY_KEY["clean_temp"]
        self.console.write("\n=== Quét Temporary Files ===")

        def scanned(rows):
            self.progress.finish("Đã quét")
            total = sum(r["old_size"] for r in rows)
            for r in rows:
                self.console.write(f"  {r['path']}: {r['old_files']} tệp cũ ({human_bytes(r['old_size'])})")
            if not confirm_action(self, a.name, f"{a.description}\nCó thể giải phóng khoảng {human_bytes(total)}.",
                                  a.permission, a.impact, True):
                return
            h2 = self.submit(storage.clean_temp, 24, cancellable=True,
                             on_progress=lambda p, t: self.console.write(t),
                             on_done=lambda r: (self.console.write(f"→ Đã xóa {r['deleted']} tệp, giải phóng {human_bytes(r['freed'])}, "
                                                                   f"bỏ qua {r['errors']} tệp"), self.progress.finish("Dọn dẹp xong"),
                                                self.notify(f"Đã giải phóng {human_bytes(r['freed'])}", "success")),
                             on_error=lambda e: self.progress.finish(f"Dừng: {e}"))
            self.progress.start("Đang dọn dẹp...", h2)

        h = self.submit(storage.scan_temp, 24, cancellable=True, on_done=scanned, on_error=lambda e: self.progress.finish(e))
        self.progress.start("Đang quét tệp tạm...", h)
