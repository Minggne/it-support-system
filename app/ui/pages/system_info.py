"""MODULE 2 - System Information."""
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from app.diagnostics.system import collect_system_info
from app.ui.pages.base import BasePage
from app.ui.widgets.common import ProgressPanel, button


class SystemInfoPage(BasePage):
    key, icon, title, nav_title = "system", "🖥", "Thông tin hệ thống", "System Information"
    subtitle = "Phần cứng, hệ điều hành, BIOS, GPU, ổ đĩa và thời gian hoạt động"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("📋  Sao chép", slot=self.copy))
        self.header.add_action(button("⟳  Làm mới", "Primary", self.refresh))
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Thuộc tính", "Giá trị"])
        self.tree.setColumnWidth(0, 280)
        self.tree.setAlternatingRowColors(True)
        self.root.addWidget(self.tree, 1)
        self._sections = {}

    def on_first_show(self):
        self.refresh()

    def refresh(self):
        h = self.submit(collect_system_info, cancellable=True, on_done=self._loaded, on_progress=self.progress.update,
                        on_error=self._failed)
        self.progress.start("Đang thu thập thông tin hệ thống...", h)

    def _failed(self, msg):
        self.progress.finish(f"Lỗi: {msg}")
        self.error(f"Không thu thập được thông tin hệ thống: {msg}")

    def _loaded(self, sections):
        self._sections = sections
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        for name, pairs in sections.items():
            top = QTreeWidgetItem([name])
            top.setFont(0, bold)
            self.tree.addTopLevelItem(top)
            for k, v in pairs:
                QTreeWidgetItem(top, [k, v])
        self.tree.expandAll()
        self.progress.finish("Đã thu thập thông tin hệ thống")

    def copy(self):
        lines = []
        for name, pairs in self._sections.items():
            lines.append(f"[{name}]")
            lines += [f"  {k}: {v}" for k, v in pairs]
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.notify("Đã sao chép thông tin hệ thống vào clipboard", "success")
