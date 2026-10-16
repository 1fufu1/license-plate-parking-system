"""黑名单管理页面：识别到黑名单车辆会弹窗预警并阻止入场。"""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from ...dao import BlacklistDAO
from ...recognition.plate_utils import is_valid_plate, normalize_plate
from ..widgets import (
    Card, DataTable, ask_confirm, hint, section_title, show_info, show_warning,
)

LEVEL_LABELS = {"warning": "一般预警", "danger": "严重（禁止入场）"}


class BlacklistPage(QWidget):
    title = "黑名单管理"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.context = window.context
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("黑名单管理")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("黑名单车辆入场时自动弹窗预警；管理员核实后可手工放行")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        form = Card(padding=14)
        row = QHBoxLayout()
        row.addWidget(QLabel("车牌号"))
        self.plate_edit = QLineEdit()
        self.plate_edit.setObjectName("PlateInput")
        self.plate_edit.setPlaceholderText("如 京A12345")
        self.plate_edit.setMaxLength(10)
        row.addWidget(self.plate_edit, 1)

        row.addWidget(QLabel("预警等级"))
        self.level_combo = QComboBox()
        for key, label in LEVEL_LABELS.items():
            self.level_combo.addItem(label, key)
        row.addWidget(self.level_combo)

        row.addWidget(QLabel("加入原因"))
        self.reason_edit = QLineEdit()
        self.reason_edit.setPlaceholderText("如：多次逃费 / 长期占位")
        row.addWidget(self.reason_edit, 2)

        add_button = QPushButton("加入黑名单")
        add_button.setObjectName("Primary")
        add_button.clicked.connect(self.add_entry)
        row.addWidget(add_button)

        remove_button = QPushButton("移出黑名单")
        remove_button.setObjectName("Danger")
        remove_button.clicked.connect(self.remove_entry)
        row.addWidget(remove_button)
        form.add_layout(row)
        root.addWidget(form)

        card = Card()
        bar = QHBoxLayout()
        bar.addWidget(section_title("黑名单列表"))
        bar.addStretch(1)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索车牌或原因")
        self.search_edit.setMaximumWidth(200)
        self.search_edit.textChanged.connect(self.reload)
        bar.addWidget(self.search_edit)
        card.add_layout(bar)

        self.table = DataTable(["车牌号", "预警等级", "原因", "登记人", "登记时间"])
        card.add(self.table)
        card.add(hint("提示：黑名单车辆识别后会在识别页与进出管理页给出醒目警告"))
        root.addWidget(card, 1)

    # ================================================================
    def refresh(self) -> None:
        self.reload()

    def reload(self) -> None:
        keyword = self.search_edit.text().strip() if hasattr(self, "search_edit") else ""
        entries = BlacklistDAO.list_all(keyword, self.db)
        rows = [[e.plate_no, LEVEL_LABELS.get(e.level, e.level), e.reason or "-",
                 e.created_by or "-", e.created_at] for e in entries]
        self.table.set_rows(rows)
        self.table.fit_columns([120, 130, 240, 100, 170])

    def add_entry(self) -> None:
        plate = normalize_plate(self.plate_edit.text())
        if not plate:
            show_warning(self, "请输入车牌号")
            return
        if not is_valid_plate(plate) and not ask_confirm(
                self, f"'{plate}' 不是标准车牌格式，仍要加入黑名单吗？"):
            return
        BlacklistDAO.add(plate, reason=self.reason_edit.text().strip(),
                         level=self.level_combo.currentData(),
                         created_by=self.context.operator_name, db=self.db)
        self.db.log("加入黑名单", plate, self.context.operator_name)
        self.plate_edit.clear()
        self.reason_edit.clear()
        self.reload()
        show_info(self, f"{plate} 已加入黑名单")

    def remove_entry(self) -> None:
        if not self.context.require_admin(self):
            return
        row = self.table.currentRow()
        if row < 0:
            show_warning(self, "请先在列表中选择一条记录")
            return
        plate = self.table.item(row, 0).text()
        if not ask_confirm(self, f"确认把 {plate} 移出黑名单吗？"):
            return
        BlacklistDAO.delete(plate, self.db)
        self.db.log("移出黑名单", plate, self.context.operator_name)
        self.reload()
        show_info(self, f"{plate} 已移出黑名单")
