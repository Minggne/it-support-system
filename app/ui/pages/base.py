from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.ui.widgets.common import PageHeader


class BasePage(QWidget):
    key = ""
    title = ""
    nav_title = ""
    subtitle = ""
    icon = ""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._first = True
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(24, 18, 24, 18)
        self.root.setSpacing(12)
        self.header = PageHeader(self.title, self.subtitle)
        self.root.addWidget(self.header)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._first:
            self._first = False
            QTimer.singleShot(60, self.on_first_show)
        self.on_show()

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.on_hide()

    def on_first_show(self):
        pass

    def on_show(self):
        pass

    def on_hide(self):
        pass

    def submit(self, fn, *args, **kwargs):
        return self.ctx.tasks.submit(fn, *args, **kwargs)

    def notify(self, message: str, level: str = "info"):
        self.ctx.notify(message, level)

    def error(self, message: str):
        self.ctx.notify(message, "error")
