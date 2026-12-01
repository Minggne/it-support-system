"""MODULE 6 - Security Status."""
from PySide6.QtWidgets import QLabel

from app.diagnostics import security
from app.ui.pages.base import BasePage
from app.ui.widgets.common import ProgressPanel, ResultsView, button


class SecurityPage(BasePage):
    key, icon, title, nav_title = "security", "🛡", "Trạng thái bảo mật", "Security Status"
    subtitle = "Defender, Firewall, Secure Boot, TPM, BitLocker, UAC, Remote Desktop"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header.add_action(button("Mở Windows Security", slot=lambda: self.ctx.navigate("maintenance").trigger("open_security")))
        self.header.add_action(button("▶  Kiểm tra bảo mật", "Primary", self.run_checks))
        if not ctx.is_admin:
            note = QLabel("ℹ Một số thông tin (TPM, BitLocker chi tiết) cần quyền Administrator. "
                          "Dùng nút 'Chạy với quyền Admin' trên thanh tiêu đề.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            self.root.addWidget(note)
        self.progress = ProgressPanel()
        self.root.addWidget(self.progress)
        self.results = ResultsView(show_module=False)
        self.root.addWidget(self.results, 1)

    def on_first_show(self):
        if not self.progress.busy and not self.results.results():
            self.run_checks()

    def run_checks(self):
        if self.progress.busy:
            return
        h = self.submit(security.run_security_checks, cancellable=True, on_progress=self.progress.update,
                        on_done=self._done, on_error=lambda e: self.progress.finish(f"Dừng: {e}"))
        self.progress.start("Đang kiểm tra bảo mật...", h)

    def _done(self, results):
        self.results.set_results(results)
        bad = [r for r in results if r.status.value in ("Failed", "Warning")]
        self.progress.finish(f"Hoàn tất · {len(bad)} mục cần chú ý")
        if any(r.status.value == "Failed" for r in results):
            self.notify("Phát hiện tính năng bảo mật đang bị vô hiệu hóa!", "error")
