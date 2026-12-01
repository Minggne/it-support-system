"""Cửa sổ chính: Sidebar Navigation, Top Bar, Notification Area, Status Indicators."""
from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QSize, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QPushButton, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from app.core.metrics import MetricsHub
from app.core.permissions import is_admin, relaunch_as_admin
from app.core.scan_manager import ScanManager
from app.core.settings import APP_TITLE, APP_VERSION
from app.core.task_manager import TaskManager
from app.ui.context import AppContext, AppEvents
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.event_logs import EventLogPage
from app.ui.pages.inventory import InventoryPage
from app.ui.pages.maintenance import MaintenancePage
from app.ui.pages.network import NetworkPage
from app.ui.pages.performance import PerformancePage
from app.ui.pages.reports import ReportsPage
from app.ui.pages.security import SecurityPage
from app.ui.pages.services import ServicesPage
from app.ui.pages.storage import StoragePage
from app.ui.pages.system_info import SystemInfoPage
from app.ui.pages.windows_health import WindowsHealthPage
from app.ui.theme import build_stylesheet, palette, rgba
from app.ui.widgets.common import StatusBadge

log = logging.getLogger(__name__)

PAGES = [DashboardPage, SystemInfoPage, PerformancePage, NetworkPage, StoragePage, SecurityPage, WindowsHealthPage,
         ServicesPage, EventLogPage, InventoryPage, MaintenancePage, ReportsPage]

LEVEL_STYLE = {"info": ("#3b82f6", "ℹ"), "success": ("#22c55e", "✔"), "warning": ("#f59e0b", "⚠"), "error": ("#ef4444", "✖")}


class NotificationBar(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("Notice")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        self.icon = QLabel()
        self.label = QLabel()
        self.label.setWordWrap(True)
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.clicked.connect(self.hide)
        lay.addWidget(self.icon)
        lay.addWidget(self.label, 1)
        lay.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, message: str, level: str = "info"):
        color, icon = LEVEL_STYLE.get(level, LEVEL_STYLE["info"])
        self.setStyleSheet(f"#Notice{{background:{rgba(color, 0.12)};border:1px solid {color};border-radius:8px;}}"
                           f"#Notice QLabel{{color:palette(text);}}")
        self.icon.setText(icon)
        self.icon.setStyleSheet(f"color:{color};font-weight:700;font-size:12pt;")
        self.label.setText(message)
        self.show()
        self.timer.start(9000 if level in ("error", "warning") else 5000)


class MainWindow(QMainWindow):
    def __init__(self, settings, db):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(f"{APP_TITLE} v{APP_VERSION}")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self._history: list[tuple[str, str, str]] = []

        self.tasks = TaskManager(self)
        self.metrics = MetricsHub(settings, self)
        self.events = AppEvents(self)
        admin = is_admin()
        self.ctx = AppContext(settings=settings, db=db, tasks=self.tasks, scans=ScanManager(settings, db),
                              metrics=self.metrics, events=self.events, notify=self.notify, navigate=self.navigate,
                              is_admin=admin)
        self.tasks.unhandled_error.connect(lambda m: self.notify(m, "error"))

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- Sidebar
        side = QWidget()
        side.setObjectName("SideBox")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 10)
        sl.setSpacing(0)
        brand = QLabel("🛠  IT Support Toolkit")
        brand.setObjectName("Brand")
        sub = QLabel("Windows Diagnostics Desktop")
        sub.setObjectName("BrandSub")
        sl.addWidget(brand)
        sl.addWidget(sub)
        self.nav = QListWidget()
        self.nav.setObjectName("Sidebar")
        for cls in PAGES:
            item = QListWidgetItem(f"{cls.icon}   {cls.nav_title or cls.title}")
            item.setSizeHint(QSize(220, 40))
            self.nav.addItem(item)
        sl.addWidget(self.nav, 1)
        ver = QLabel(f"   v{APP_VERSION} · {'Administrator' if admin else 'Standard user'}")
        ver.setObjectName("Muted")
        sl.addWidget(ver)
        root.addWidget(side)

        # ---------------- Right side
        right = QWidget()
        right.setObjectName("Content")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        top = QFrame()
        top.setObjectName("TopBar")
        top.setFixedHeight(56)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(20, 8, 16, 8)
        tl.setSpacing(10)
        self.top_title = QLabel()
        self.top_title.setObjectName("TopTitle")
        tl.addWidget(self.top_title)
        tl.addStretch(1)
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(90)
        self.busy_bar.setTextVisible(False)
        self.busy_bar.hide()
        self.busy_label = QLabel()
        self.busy_label.setObjectName("Muted")
        tl.addWidget(self.busy_bar)
        tl.addWidget(self.busy_label)
        self.admin_badge = StatusBadge("Pass" if admin else "Warning", "Administrator" if admin else "Standard User")
        tl.addWidget(self.admin_badge)
        if not admin:
            b = QPushButton("🔐 Chạy với quyền Admin")
            b.clicked.connect(self._relaunch_admin)
            tl.addWidget(b)
        self.bell = QToolButton()
        self.bell.setText("🔔")
        self.bell.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.bell_menu = QMenu(self)
        self.bell.setMenu(self.bell_menu)
        self._rebuild_bell()
        tl.addWidget(self.bell)
        self.theme_btn = QPushButton()
        self.theme_btn.clicked.connect(self.toggle_theme)
        tl.addWidget(self.theme_btn)
        rl.addWidget(top)

        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(24, 10, 24, 0)
        self.notice = NotificationBar()
        hl.addWidget(self.notice)
        rl.addWidget(holder)
        holder.setVisible(True)

        self.stack = QStackedWidget()
        self.pages = {}
        for cls in PAGES:
            page = cls(self.ctx)
            self.pages[cls.key] = page
            self.stack.addWidget(page)
        rl.addWidget(self.stack, 1)
        root.addWidget(right, 1)
        self.setCentralWidget(central)

        # ---------------- Status bar
        sb = self.statusBar()
        self.sb_res = QLabel()
        self.sb_tasks = QLabel()
        self.sb_clock = QLabel()
        sb.addPermanentWidget(self.sb_tasks)
        sb.addPermanentWidget(self.sb_res)
        sb.addPermanentWidget(self.sb_clock)
        self.clock = QTimer(self)
        self.clock.timeout.connect(lambda: self.sb_clock.setText(datetime.now().strftime("  %H:%M:%S  ")))
        self.clock.start(1000)

        self.nav.currentRowChanged.connect(self._on_nav)
        self.tasks.busy_changed.connect(self._on_busy)
        self.metrics.updated.connect(self._on_metrics)
        self.apply_theme(settings.get("theme"))
        self.nav.setCurrentRow(0)
        self.metrics.start()

    # ------------------------------------------------------------ Navigation
    def _on_nav(self, row: int):
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        cls = PAGES[row]
        self.top_title.setText(f"{cls.icon}  {cls.title}")

    def navigate(self, key: str):
        keys = list(self.pages)
        if key in keys:
            self.nav.setCurrentRow(keys.index(key))
        return self.pages.get(key)

    # ------------------------------------------------------------ Notifications
    def notify(self, message: str, level: str = "info"):
        getattr(log, "error" if level == "error" else "warning" if level == "warning" else "info")(message)
        self.notice.show_message(message, level)
        self._history.insert(0, (datetime.now().strftime("%H:%M:%S"), level, message))
        del self._history[50:]
        self._rebuild_bell()

    def _rebuild_bell(self):
        self.bell_menu.clear()
        if not self._history:
            act = self.bell_menu.addAction("Chưa có thông báo")
            act.setEnabled(False)
            return
        for t, level, msg in self._history[:20]:
            icon = LEVEL_STYLE.get(level, LEVEL_STYLE["info"])[1]
            text = msg if len(msg) < 110 else msg[:107] + "…"
            self.bell_menu.addAction(f"{icon} [{t}] {text}")
        self.bell_menu.addSeparator()
        self.bell_menu.addAction("Xóa thông báo", self._clear_history)
        warn = sum(1 for _, lv, _m in self._history if lv in ("warning", "error"))
        self.bell.setText(f"🔔 {warn}" if warn else "🔔")

    def _clear_history(self):
        self._history.clear()
        self._rebuild_bell()

    # ------------------------------------------------------------ Status
    def _on_busy(self, n: int):
        self.busy_bar.setVisible(n > 0)
        self.busy_label.setText(f"{n} tác vụ" if n else "")
        self.sb_tasks.setText(f"  ⏳ {n} tác vụ nền  " if n else "")

    def _on_metrics(self, s: dict):
        self.sb_res.setText(f"  CPU {s['cpu']:.0f}%   RAM {s['ram']:.0f}%   Disk {s['disk']:.0f}%  ")

    # ------------------------------------------------------------ Theme / Admin
    def apply_theme(self, theme: str):
        theme = theme if theme in ("dark", "light") else "dark"
        QApplication.instance().setStyleSheet(build_stylesheet(theme))
        self.settings.set("theme", theme)
        self.theme_btn.setText("☀ Light" if theme == "dark" else "🌙 Dark")
        try:
            import pyqtgraph as pg
            pg.setConfigOption("foreground", palette(theme)["muted"])
        except Exception:  # noqa: BLE001
            pass
        self.events.theme_changed.emit(theme)

    def toggle_theme(self):
        self.apply_theme("light" if self.settings.get("theme") == "dark" else "dark")

    def _relaunch_admin(self):
        if QMessageBox.question(self, "Chạy với quyền Administrator",
                                "Ứng dụng sẽ khởi động lại với quyền Administrator (Windows hiển thị UAC). Tiếp tục?") \
                != QMessageBox.StandardButton.Yes:
            return
        if relaunch_as_admin():
            self.close()
        else:
            self.notify("Không thể khởi động với quyền Admin (đã hủy UAC hoặc không hỗ trợ)", "warning")

    def closeEvent(self, event):  # noqa: N802
        self.metrics.stop()
        self.tasks.shutdown(2000)
        super().closeEvent(event)
