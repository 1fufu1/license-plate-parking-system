"""通用界面组件与消息框封装。"""
from __future__ import annotations

from typing import List, Optional, Sequence

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (
    QAbstractItemView, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

# 主题色（与 style.qss 保持一致）
ACCENT = "#2563eb"
SUCCESS = "#16a34a"
WARNING = "#d97706"
DANGER = "#dc2626"
PURPLE = "#7c3aed"
CYAN = "#0891b2"
SLATE = "#64748b"


def apply_shadow(widget: QWidget, blur: int = 16, alpha: int = 20,
                 dy: int = 3) -> None:
    """给控件加一层柔和投影，提升卡片层次感。"""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(15, 23, 42, alpha))
    widget.setGraphicsEffect(effect)


# ------------------------------------------------------------------ 卡片
class Card(QFrame):
    """白色圆角卡片容器。"""

    def __init__(self, parent: Optional[QWidget] = None, padding: int = 18,
                 shadow: bool = True, spacing: int = 12) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(spacing)
        if shadow:
            apply_shadow(self)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget) -> QWidget:
        self._layout.addWidget(widget)
        return widget

    def add_layout(self, layout) -> None:
        self._layout.addLayout(layout)

    def add_title(self, text: str, hint_text: str = "") -> QWidget:
        """在卡片顶部放置「标题 +（可选）说明」的头部区域。"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        title = section_title(text)
        layout.addWidget(title)
        if hint_text:
            note = QLabel(hint_text)
            note.setObjectName("SectionHint")
            layout.addWidget(note)
        layout.addStretch(1)
        self._layout.addWidget(row)
        return row

    def __getattr__(self, name: str):
        """把 addStretch / addSpacing / addWidget 等方法透明代理给内部布局。"""
        try:
            layout = object.__getattribute__(self, "_layout")
        except AttributeError:
            raise AttributeError(name) from None
        return getattr(layout, name)


class StatCard(Card):
    """指标卡片：左侧色条 + 标题 + 大号数值 + 单位 + 可选副标题。"""

    def __init__(self, title: str, value: str = "0", unit: str = "",
                 color: str = ACCENT, icon: str = "", caption: str = "",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=16, spacing=6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(112)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.icon_label = QLabel(icon)
        self.icon_label.setStyleSheet(
            f"font-size:13px; color:#ffffff; background:{color};"
            f"border-radius:9px; padding:3px 7px;")
        top.addWidget(self.icon_label)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("StatTitle")
        top.addWidget(self.title_label)
        top.addStretch(1)
        self.body().addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(5)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.value_label.setStyleSheet(f"color:{color};")
        row.addWidget(self.value_label)
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("StatTitle")
        self.unit_label.setAlignment(Qt.AlignBottom)
        row.addWidget(self.unit_label)
        row.addStretch(1)
        self.body().addLayout(row)

        self.caption_label = QLabel(caption)
        self.caption_label.setObjectName("StatCaption")
        self.caption_label.setVisible(bool(caption))
        self.body().addWidget(self.caption_label)
        self.body().addStretch(1)

    def set_value(self, value, unit: Optional[str] = None,
                  caption: Optional[str] = None) -> None:
        self.value_label.setText(str(value))
        if unit is not None:
            self.unit_label.setText(unit)
        if caption is not None:
            self.caption_label.setText(caption)
            self.caption_label.setVisible(bool(caption))


# ------------------------------------------------------------------ 基础零件
def section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label


def hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Hint")
    label.setWordWrap(True)
    return label


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.HLine)
    line.setFixedHeight(1)
    return line


def tag(text: str, tone: str = "muted") -> QLabel:
    """状态胶囊标签：tone 取 ok / warn / error / info / muted。"""
    label = QLabel(text)
    label.setObjectName("Tag")
    label.setProperty("tone", tone)
    label.setAlignment(Qt.AlignCenter)
    return label


def set_tag_tone(label: QLabel, text: str, tone: str) -> None:
    label.setText(text)
    label.setProperty("tone", tone)
    label.style().unpolish(label)
    label.style().polish(label)


def page_header(title: str, subtitle: str = "") -> QWidget:
    """页面标题区（标题 + 副标题），返回容器，可用 layout().addStretch 追加右侧内容。"""
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    left = QVBoxLayout()
    left.setSpacing(3)
    title_label = QLabel(title)
    title_label.setObjectName("PageTitle")
    left.addWidget(title_label)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("PageSubtitle")
        left.addWidget(sub)
    layout.addLayout(left)
    layout.addStretch(1)
    return box


def tile_button(text: str, icon: str = "") -> QPushButton:
    """工作台上的快捷入口磁贴。"""
    button = QPushButton(f"{icon}\n{text}" if icon else text)
    button.setObjectName("Tile")
    button.setCursor(Qt.PointingHandCursor)
    button.setMinimumHeight(74)
    return button


# ------------------------------------------------------------------ 表格
class DataTable(QTableWidget):
    """只读数据表格（支持空数据占位提示）。"""

    def __init__(self, columns: Sequence[str], parent: Optional[QWidget] = None,
                 stretch_last: bool = True, empty_text: str = "暂无数据") -> None:
        super().__init__(0, len(columns), parent)
        self._columns = list(columns)
        self._empty_text = empty_text
        self.setHorizontalHeaderLabels(self._columns)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(stretch_last)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setHighlightSections(False)
        self.verticalHeader().setDefaultSectionSize(34)
        self.setMinimumHeight(200)

    def set_rows(self, rows: Sequence[Sequence[object]],
                 row_colors: Optional[Sequence[Optional[str]]] = None) -> None:
        self.setUpdatesEnabled(False)
        try:
            if not rows:
                self._show_empty()
                return
            self.setRowCount(len(rows))
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    text = "" if value is None else str(value)
                    item = QTableWidgetItem(text)
                    item.setToolTip(text)
                    if c == 0:
                        item.setTextAlignment(Qt.AlignCenter)
                    if row_colors and row_colors[r]:
                        item.setForeground(QColor(row_colors[r]))
                    self.setItem(r, c, item)
            self.clearSelection()
        finally:
            self.setUpdatesEnabled(True)

    def _show_empty(self) -> None:
        """没有数据时显示一行居中的占位提示。"""
        self.clearContents()
        self.setRowCount(1)
        item = QTableWidgetItem(self._empty_text)
        item.setTextAlignment(Qt.AlignCenter)
        item.setForeground(QColor("#b6c2d1"))
        item.setFlags(Qt.NoItemFlags)
        self.setItem(0, 0, item)
        if self.columnCount() > 1:
            self.setSpan(0, 0, 1, self.columnCount())

    def current_key(self, column: int = 0) -> Optional[str]:
        row = self.currentRow()
        if row < 0:
            return None
        item = self.item(row, column)
        return item.text() if item else None

    def current_row_values(self) -> Optional[List[str]]:
        row = self.currentRow()
        if row < 0:
            return None
        out = []
        for c in range(self.columnCount()):
            item = self.item(row, c)
            out.append(item.text() if item else "")
        return out

    def fit_columns(self, widths: Sequence[int]) -> None:
        for i, width in enumerate(widths):
            if i < self.columnCount():
                self.setColumnWidth(i, width)


# ------------------------------------------------------------------ 消息框
def _box(parent, icon, title: str, text: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.Ok)
    box.button(QMessageBox.Ok).setText("确定")
    box.exec_()


def show_info(parent, text: str, title: str = "提示") -> None:
    _box(parent, QMessageBox.Information, title, text)


def show_warning(parent, text: str, title: str = "警告") -> None:
    _box(parent, QMessageBox.Warning, title, text)


def show_error(parent, text: str, title: str = "错误") -> None:
    _box(parent, QMessageBox.Critical, title, text)


def ask_confirm(parent, text: str, title: str = "请确认") -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.button(QMessageBox.Yes).setText("确定")
    box.button(QMessageBox.No).setText("取消")
    box.setDefaultButton(QMessageBox.No)
    return box.exec_() == QMessageBox.Yes


def bold_item_color() -> QColor:
    return QColor("#111827")


def make_font(size: int = 13, bold: bool = False) -> QFont:
    font = QFont("Microsoft YaHei UI")
    font.setPointSize(size)
    font.setBold(bold)
    return font


# ------------------------------------------------------------------ 页面基类
class BasePage(QWidget):
    """所有功能页面的基类，统一提供标题与刷新接口。"""

    title = "页面"
    subtitle = ""

    def __init__(self, window, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.auth = window.auth
        self.parking = window.parking
        self.stats = window.stats
        self.context = window.context
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 18, 22, 18)
        self.root.setSpacing(14)
        self.header = self._build_header()
        self.root.addWidget(self.header)
        self.build()

    def _build_header(self) -> QWidget:
        box = page_header(self.title, self.subtitle)
        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(8)
        box.layout().addLayout(self.header_actions)
        return box

    def build(self) -> None:  # pragma: no cover - 由子类实现
        pass

    def refresh(self) -> None:
        """页面被切换到前台时调用。"""
        return None
