"""Điểm khởi chạy ứng dụng Windows IT Support & Diagnostics."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.logger import setup_logging  # noqa: E402
from app.core.settings import APP_NAME, APP_TITLE, Settings, data_dir  # noqa: E402
from app.database.db import Database  # noqa: E402


def main() -> int:
    setup_logging()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.Desktop")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))

    from app.ui.main_window import MainWindow

    settings = Settings()
    db = Database(data_dir() / "diagnostics.db")
    window = MainWindow(settings, db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
