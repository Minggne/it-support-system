"""Các thành phần giao diện dùng chung: Card, Badge, Table, Results, Chart, Console..."""
from __future__ import annotations

import html
import os
import subprocess
import sys
from collections import deque

from PySide6.QtCore import QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QTableView, QTextBrowser,
                               QVBoxLayout, QWidget)

from app.core.models import CheckResult, Status, sort_by_severity, summarize
from app.ui.theme import rgba, status_color

SORT_ROLE = Qt.ItemDataRole.UserRole + 1
DATA_ROLE = Qt.ItemDataRole.UserRole + 2


def button(text: str, kind: str = "", slot=None, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if slot:
        b.clicked.connect(slot)
    if tooltip:
        b.setToolTip(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class Card(QFrame):
    def __init__(self, parent=None, margins: int = 14, spacing: int = 8):
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(margins, margins, margins, margins)
        self.lay.setSpacing(spacing)


class SectionTitle(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("SectionTitle")


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("PageTitle")
        col.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("Subtitle")
            col.addWidget(s)
        lay.addLayout(col)
        lay.addStretch(1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_action(self, widget):
        self.actions.addWidget(widget)
        return widget


class StatCard(Card):
    def __init__(self, title: str, value: str = "—", subtitle: str = ""):
        super().__init__(margins=14, spacing=4)
        self.t = QLabel(title.upper())
        self.t.setObjectName("CardTitle")
        self.v = QLabel(value)
        self.v.setObjectName("CardValue")
        self.v.setWordWrap(True)
        self.s = QLabel(subtitle)
        self.s.setObjectName("Muted")
        self.s.setWordWrap(True)
        for w in (self.t, self.v, self.s):
            self.lay.addWidget(w)
        self.lay.addStretch(1)

    def set_value(self, value, subtitle=None, color: str | None = None):
        self.v.setText(str(value))
        self.v.setStyleSheet(f"color:{color};" if color else "")
        if subtitle is not None:
            self.s.setText(str(subtitle))


class ResourceCard(Card):
    def __init__(self, title: str):
        super().__init__(spacing=6)
        top = QHBoxLayout()
        t = QLabel(title.upper())
        t.setObjectName("CardTitle")
        self.value = QLabel("—")
        self.value.setObjectName("CardValue")
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(self.value)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.detail = QLabel("")
        self.detail.setObjectName("Muted")
        self.lay.addLayout(top)
        self.lay.addWidget(self.bar)
        self.lay.addWidget(self.detail)
        self._color = None

    def set(self, pct: float, detail: str = "", warn: float = 85, fail: float = 95):
        color = "#ef4444" if pct >= fail else "#f59e0b" if pct >= warn else "#22c55e"
        self.bar.setValue(int(pct))
        self.value.setText(f"{pct:.0f}%")
        self.detail.setText(detail)
        if color != self._color:
            self._color = color
            self.bar.setStyleSheet(f"QProgressBar::chunk{{background:{color};border-radius:4px;}}")


class StatusBadge(QLabel):
    def __init__(self, status=None, text: str | None = None):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if status is not None:
            self.set_status(status, text)

    def set_status(self, status, text: str | None = None):
        s = getattr(status, "value", status)
        c = status_color(s)
        self.setText(text or str(s))
        self.setStyleSheet(f"background:{rgba(c, 0.15)}; color:{c}; border:1px solid {c}; border-radius:9px;"
                           f"padding:2px 10px; font-weight:600;")


class ProgressPanel(QWidget):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("")
        self.label.setObjectName("Muted")
        self.bar = QProgressBar()
        self.bar.setFixedWidth(220)
        self.bar.setTextVisible(False)
        self.cancel_btn = button("Hủy", slot=self._cancel)
        lay.addWidget(self.bar)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.cancel_btn)
        self._handle = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self.hide()

    def start(self, text: str, handle=None):
        self._hide_timer.stop()
        self._handle = handle
        self.bar.setRange(0, 0)
        self.label.setText(text)
        self.cancel_btn.setVisible(handle is not None)
        self.cancel_btn.setEnabled(True)
        self.show()

    def set_handle(self, handle):
        self._handle = handle
        self.cancel_btn.setVisible(handle is not None)

    def update(self, pct: int, text: str = ""):  # noqa: A003 - giữ tên đơn giản
        if pct >= 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(pct)
        if text:
            self.label.setText(text)

    def finish(self, text: str = "Hoàn tất", hide_after_ms: int = 5000):
        self._handle = None
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.label.setText(text)
        self.cancel_btn.hide()
        if hide_after_ms:
            self._hide_timer.start(hide_after_ms)

    def _cancel(self):
        if self._handle is not None:
            self._handle.cancel()
            self.label.setText("Đang hủy...")
            self.cancel_btn.setEnabled(False)

    @property
    def busy(self) -> bool:
        return self._handle is not None and getattr(self._handle, "running", False)


class _Proxy(QSortFilterProxyModel):
    pass


class DataTable(QWidget):
    """Bảng dữ liệu có tìm kiếm, sắp xếp, gắn dữ liệu gốc vào từng dòng."""
    selection_changed = Signal()
    activated = Signal(object)

    def __init__(self, headers=(), searchable: bool = True, placeholder: str = "Tìm kiếm...", key_column=None,
                 stretch_last: bool = True, parent=None):
        super().__init__(parent)
        self.key_column = key_column
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.model = QStandardItemModel(0, len(headers), self)
        self.model.setHorizontalHeaderLabels(list(headers))
        self.proxy = _Proxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setSortRole(SORT_ROLE)
        self.toolbar = QHBoxLayout()
        self.toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        if searchable:
            self.toolbar.addWidget(self.search, 1)
            self.toolbar.addWidget(self.count_label)
            lay.addLayout(self.toolbar)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.view.setSortingEnabled(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setAlternatingRowColors(True)
        self.view.setWordWrap(False)
        self.view.setShowGrid(False)
        self.view.verticalHeader().setVisible(False)
        self.view.verticalHeader().setDefaultSectionSize(28)
        hh = self.view.horizontalHeader()
        hh.setStretchLastSection(stretch_last)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setHighlightSections(False)
        self.view.selectionModel().selectionChanged.connect(lambda *_: self.selection_changed.emit())
        self.view.doubleClicked.connect(lambda idx: self.activated.emit(self.data_at_row(idx.row())))
        lay.addWidget(self.view, 1)
        self._sized = False

    def add_tool(self, widget):
        self.toolbar.insertWidget(max(0, self.toolbar.count() - 1), widget)
        return widget

    def set_headers(self, headers):
        self.model.setColumnCount(len(headers))
        self.model.setHorizontalHeaderLabels(list(headers))
        self._sized = False

    @staticmethod
    def _display(v) -> str:
        if isinstance(v, tuple):
            v = v[0]
        if v is None:
            return ""
        if isinstance(v, bool):
            return "Có" if v else "Không"
        if isinstance(v, float):
            return f"{v:.1f}"
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return str(v)

    @staticmethod
    def _sortkey(v):
        if isinstance(v, tuple):
            v = v[1]
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, (int, float)):
            return float(v)
        return "" if v is None else str(v).lower()

    def set_rows(self, rows, data=None, colors=None, cell_colors=None, bold_columns=()):
        keys = self.selected_keys() if self.key_column is not None else []
        self.proxy.setDynamicSortFilter(False)
        self.model.removeRows(0, self.model.rowCount())
        bold = QFont()
        bold.setBold(True)
        for i, row in enumerate(rows):
            items = []
            for c, v in enumerate(row):
                text = self._display(v)
                it = QStandardItem(text)
                it.setData(self._sortkey(v), SORT_ROLE)
                it.setEditable(False)
                if len(text) > 60:
                    it.setToolTip(text[:1500])
                if c in bold_columns:
                    it.setFont(bold)
                items.append(it)
            if data is not None and items:
                items[0].setData(data[i], DATA_ROLE)
            if colors and colors[i]:
                brush = QBrush(QColor(colors[i]))
                for it in items:
                    it.setForeground(brush)
            if cell_colors and cell_colors[i]:
                for c, color in cell_colors[i].items():
                    if c < len(items):
                        items[c].setForeground(QBrush(QColor(color)))
            self.model.appendRow(items)
        self.proxy.setDynamicSortFilter(True)
        self.proxy.invalidate()
        if keys:
            self._restore_selection(keys)
        self._update_count()
        if not self._sized and rows:
            self._sized = True
            self.view.resizeColumnsToContents()
            for c in range(self.model.columnCount()):
                if self.view.columnWidth(c) > 380:
                    self.view.setColumnWidth(c, 380)

    def clear(self):
        self.model.removeRows(0, self.model.rowCount())
        self._update_count()

    def _filter(self, text):
        self.proxy.setFilterFixedString(text)
        self._update_count()

    def _update_count(self):
        total, shown = self.model.rowCount(), self.proxy.rowCount()
        self.count_label.setText(f"{shown}/{total} dòng" if shown != total else f"{total} dòng")

    def data_at_row(self, proxy_row: int):
        src = self.proxy.mapToSource(self.proxy.index(proxy_row, 0))
        item = self.model.item(src.row(), 0)
        return item.data(DATA_ROLE) if item else None

    def selected_rows(self) -> list[int]:
        return sorted({i.row() for i in self.view.selectionModel().selectedRows()})

    def selected_data(self) -> list:
        return [self.data_at_row(r) for r in self.selected_rows()]

    def current_data(self):
        rows = self.selected_rows()
        return self.data_at_row(rows[0]) if rows else None

    def selected_keys(self) -> list[str]:
        out = []
        for r in self.selected_rows():
            idx = self.proxy.index(r, self.key_column)
            out.append(str(idx.data()))
        return out

    def _restore_selection(self, keys):
        sel = self.view.selectionModel()
        for r in range(self.proxy.rowCount()):
            if str(self.proxy.index(r, self.key_column).data()) in keys:
                sel.select(self.proxy.index(r, 0), sel.SelectionFlag.Select | sel.SelectionFlag.Rows)

    def visible_rows(self) -> list[list[str]]:
        return [[str(self.proxy.index(r, c).data() or "") for c in range(self.proxy.columnCount())]
                for r in range(self.proxy.rowCount())]

    def headers(self) -> list[str]:
        return [str(self.model.headerData(c, Qt.Orientation.Horizontal)) for c in range(self.model.columnCount())]


class KeyValueTable(DataTable):
    def __init__(self, searchable=False, parent=None):
        super().__init__(["Thuộc tính", "Giá trị"], searchable=searchable, parent=parent)

    def set_pairs(self, pairs):
        self.set_rows([[k, v] for k, v in pairs], bold_columns=(0,))


class ResultsView(QWidget):
    """Hiển thị kết quả kiểm tra Pass/Warning/Failed/Unknown kèm panel chi tiết."""

    def __init__(self, show_module: bool = True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.badges = {}
        row = QHBoxLayout()
        for s in Status:
            b = StatusBadge(s, f"{s.value}: 0")
            self.badges[s] = b
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        headers = ["Trạng thái", "Module", "Kiểm tra", "Kết quả", "Hướng xử lý"]
        self.show_module = show_module
        if not show_module:
            headers.remove("Module")
        self.table = DataTable(headers, searchable=False)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.table)
        split.addWidget(self.detail)
        split.setSizes([380, 170])
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        self.table.selection_changed.connect(self._show_detail)
        self._results: list[CheckResult] = []

    def set_results(self, results: list[CheckResult]):
        self._results = sort_by_severity(results)
        rows, colors = [], []
        for r in self._results:
            row = [r.status.value, r.module, r.name, r.message, r.recommendation]
            if not self.show_module:
                row.pop(1)
            rows.append(row)
            colors.append({0: status_color(r.status)})
        self.table.set_rows(rows, data=self._results, cell_colors=colors, bold_columns=(0,))
        counts = summarize(results)
        for s, b in self.badges.items():
            b.set_status(s, f"{s.value}: {counts[s.value]}")
        if self._results:
            self.table.view.selectRow(0)
        else:
            self.detail.clear()

    def results(self) -> list[CheckResult]:
        return list(self._results)

    def _show_detail(self):
        r = self.table.current_data()
        if not r:
            return
        c = status_color(r.status)
        e = html.escape
        parts = [f"<h3 style='margin:0'>{e(r.name)}</h3>",
                 f"<p><b style='color:{c}'>{r.status.value}</b> · {e(r.module)} · {e(r.timestamp)}</p>",
                 f"<p><b>Kết quả:</b> {e(r.message)}</p>"]
        if r.evidence:
            parts.append(f"<p><b>Bằng chứng:</b></p><pre style='white-space:pre-wrap'>{e(r.evidence)}</pre>")
        if r.recommendation:
            parts.append(f"<p><b>Hướng xử lý đề xuất:</b> {e(r.recommendation)}</p>")
        self.detail.setHtml("".join(parts))


class ConsoleOutput(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(20000)
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPointSize(9)
        self.setFont(f)

    def write(self, text: str):
        self.appendPlainText(str(text).rstrip("\n"))
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())


class TimeSeriesChart(Card):
    """Biểu đồ đường theo thời gian (pyqtgraph; tự fallback nếu thiếu thư viện)."""

    def __init__(self, title: str, series, y_range=(0, 100), auto_range: bool = False, maxlen: int = 120, height: int = 150):
        super().__init__(margins=12, spacing=4)
        top = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        self.value_label = QLabel("")
        self.value_label.setObjectName("Muted")
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(self.value_label)
        self.lay.addLayout(top)
        self._data = [deque(maxlen=maxlen) for _ in series]
        self.curves = []
        try:
            import pyqtgraph as pg
            pg.setConfigOptions(antialias=True)
            self.plot = pg.PlotWidget()
            self.plot.setBackground(None)
            self.plot.setStyleSheet("background: transparent; border: none;")
            self.plot.showGrid(x=False, y=True, alpha=0.15)
            self.plot.setMenuEnabled(False)
            self.plot.setMouseEnabled(x=False, y=False)
            self.plot.hideButtons()
            self.plot.getAxis("bottom").setStyle(showValues=False)
            self.plot.setMinimumHeight(height)
            if not auto_range:
                self.plot.setYRange(*y_range, padding=0.02)
            if len(series) > 1:
                self.plot.addLegend(offset=(6, 4))
            for name, color in series:
                qc = QColor(color)
                qc.setAlpha(45)
                kwargs = dict(fillLevel=0, brush=qc) if len(series) == 1 else {}
                self.curves.append(self.plot.plot(pen=pg.mkPen(color, width=2), name=name, **kwargs))
            self.lay.addWidget(self.plot, 1)
        except Exception:  # noqa: BLE001
            self.plot = None
            lbl = QLabel("Cài đặt 'pyqtgraph' để hiển thị biểu đồ.")
            lbl.setObjectName("Muted")
            lbl.setMinimumHeight(height)
            self.lay.addWidget(lbl, 1)

    def append(self, values, label: str | None = None):
        for d, v in zip(self._data, values):
            d.append(float(v or 0))
        if self.plot is not None:
            for c, d in zip(self.curves, self._data):
                c.setData(list(d))
        if label is not None:
            self.value_label.setText(label)

    def set_history(self, rows):
        for d in self._data:
            d.clear()
        for values in rows:
            for d, v in zip(self._data, values):
                d.append(float(v or 0))
        if self.plot is not None:
            for c, d in zip(self.curves, self._data):
                c.setData(list(d))


def confirm_action(parent, title: str, description: str, permission: str = "", impact: str = "", danger: bool = False) -> bool:
    e = html.escape
    box = QMessageBox(parent)
    box.setWindowTitle("Xác nhận thao tác")
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    box.setText(f"<b>{e(title)}</b>")
    info = f"<p>{e(description)}</p>"
    if permission:
        info += f"<p><b>Quyền yêu cầu:</b> {e(permission)}</p>"
    if impact:
        info += f"<p><b>Tác động dự kiến:</b> {e(impact)}</p>"
    info += "<p>Bạn có muốn tiếp tục?</p>"
    box.setInformativeText(info)
    yes = box.addButton("Tiếp tục", QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton("Hủy", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    box.exec()
    return box.clickedButton() is yes


def show_error(parent, title: str, message: str):
    QMessageBox.critical(parent, title, message)


def open_path(path: str, select: bool = False):
    if sys.platform == "win32":
        if select:
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')  # noqa: S603
        else:
            os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) if select else path])  # noqa: S603,S607
