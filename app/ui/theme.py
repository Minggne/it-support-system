"""Giao diện Light / Dark Mode bằng Qt Style Sheet."""
from string import Template

STATUS_COLORS = {
    "Pass": "#22c55e", "Warning": "#f59e0b", "Failed": "#ef4444", "Unknown": "#94a3b8",
    "Critical": "#dc2626", "Error": "#ef4444", "Information": "#3b82f6", "Verbose": "#94a3b8",
}
CHART_COLORS = ["#3b82f6", "#a855f7", "#22c55e", "#f59e0b", "#06b6d4", "#ec4899"]

PALETTES = {
    "dark": dict(bg="#0f172a", surface="#1e293b", card="#162032", border="#2a3a52", text="#e2e8f0", muted="#94a3b8",
                 accent="#3b82f6", accent_hover="#2563eb", sidebar="#0b1222", input="#0f1a2c", hover="#22314a",
                 selection="#1d4ed8", sel_text="#ffffff", header="#1a2639", alt="#1a2537"),
    "light": dict(bg="#f1f5f9", surface="#f8fafc", card="#ffffff", border="#e2e8f0", text="#0f172a", muted="#64748b",
                  accent="#2563eb", accent_hover="#1d4ed8", sidebar="#ffffff", input="#ffffff", hover="#e8eefc",
                  selection="#bfdbfe", sel_text="#0f172a", header="#f8fafc", alt="#f8fafc"),
}

QSS = Template("""
QWidget { color: $text; font-family: "Segoe UI", "Inter", Arial, sans-serif; font-size: 10pt; }
QMainWindow, QDialog, QMessageBox, #Content, QStackedWidget { background: $bg; }
QLabel { background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
#SideBox { background: $sidebar; border-right: 1px solid $border; }
#Brand { font-size: 12.5pt; font-weight: 700; padding: 18px 16px 10px 18px; }
#BrandSub { color: $muted; padding: 0 18px 10px 18px; font-size: 8.5pt; }
#Sidebar { background: $sidebar; border: none; outline: 0; padding: 4px 10px; }
#Sidebar::item { padding: 9px 10px; border-radius: 8px; margin: 1px 0; color: $muted; }
#Sidebar::item:hover { background: $hover; color: $text; }
#Sidebar::item:selected { background: $accent; color: #ffffff; }
#TopBar { background: $card; border-bottom: 1px solid $border; }
#TopTitle { font-size: 11pt; font-weight: 600; }
#Card { background: $card; border: 1px solid $border; border-radius: 10px; }
#PageTitle { font-size: 17pt; font-weight: 700; }
#Subtitle, #Muted, #CardTitle { color: $muted; }
#CardTitle { font-size: 9pt; font-weight: 600; }
#CardValue { font-size: 15pt; font-weight: 700; }
#SectionTitle { font-size: 11pt; font-weight: 600; }
QPushButton, QToolButton { background: $surface; border: 1px solid $border; border-radius: 7px; padding: 6px 14px; }
QPushButton:hover, QToolButton:hover { background: $hover; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $muted; background: $bg; }
QPushButton#Primary { background: $accent; color: #ffffff; border: 1px solid $accent; font-weight: 600; }
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Primary:disabled { background: $border; border-color: $border; color: $muted; }
QPushButton#Danger { background: #dc2626; color: #ffffff; border: 1px solid #dc2626; font-weight: 600; }
QPushButton#Danger:hover { background: #b91c1c; }
QPushButton#Quick { text-align: left; padding: 10px 14px; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QTextBrowser {
    background: $input; border: 1px solid $border; border-radius: 6px; padding: 5px; selection-background-color: $accent; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid $accent; }
QAbstractSpinBox { padding-right: 20px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { subcontrol-origin: border; width: 18px; border: none;
    border-left: 1px solid $border; background: transparent; }
QAbstractSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 6px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 6px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: $hover; }
QAbstractSpinBox::up-arrow { image: url("$arrow_up"); width: 9px; height: 9px; }
QAbstractSpinBox::down-arrow { image: url("$arrow_down"); width: 9px; height: 9px; }
QComboBox { padding-right: 22px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 20px; border: none; }
QComboBox::down-arrow { image: url("$arrow_down"); width: 10px; height: 10px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border; selection-background-color: $accent; }
QTableView, QTreeWidget, QListWidget#Plain {
    background: $card; alternate-background-color: $alt; border: 1px solid $border; border-radius: 8px;
    gridline-color: $border; selection-background-color: $selection; selection-color: $sel_text; }
QTableView::item, QTreeWidget::item { padding: 2px 4px; }
QHeaderView { background: transparent; }
QHeaderView::section { background: $header; color: $muted; border: none; border-bottom: 1px solid $border;
    border-right: 1px solid $border; padding: 6px; font-weight: 600; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; padding: 8px 16px; color: $muted; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $accent; }
QTabBar::tab:hover { color: $text; }
QProgressBar { background: $surface; border: 1px solid $border; border-radius: 5px; min-height: 10px; max-height: 14px;
    text-align: center; color: $text; font-size: 8pt; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }
QGroupBox { border: 1px solid $border; border-radius: 8px; margin-top: 14px; padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: $muted; }
QSplitter::handle { background: transparent; }
QCheckBox { spacing: 6px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $border; border-radius: 5px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: $border; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 4px; }
QStatusBar { background: $card; color: $muted; border-top: 1px solid $border; }
QMenu { background: $card; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: $hover; }
""")


_ARROW_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10">'
              '<path d="{d}" fill="none" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def _arrow_files(theme: str, color: str) -> dict:
    """Ghi icon mũi tên SVG theo màu theme (QSS cần đường dẫn tệp)."""
    from app.core.settings import data_dir
    folder = data_dir() / "theme"
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, d in (("arrow_up", "M2 6.5 L5 3.5 L8 6.5"), ("arrow_down", "M2 3.5 L5 6.5 L8 3.5")):
        path = folder / f"{name}_{theme}.svg"
        path.write_text(_ARROW_SVG.format(d=d, c=color), encoding="utf-8")
        out[name] = path.as_posix()
    return out


def build_stylesheet(theme: str) -> str:
    pal = dict(PALETTES.get(theme, PALETTES["dark"]))
    pal.update(_arrow_files(theme, pal["muted"]))
    return QSS.substitute(pal)


def palette(theme: str) -> dict:
    return PALETTES.get(theme, PALETTES["dark"])


def status_color(status) -> str:
    key = getattr(status, "value", status)
    return STATUS_COLORS.get(str(key), "#94a3b8")


def rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{int(alpha * 255)})"
