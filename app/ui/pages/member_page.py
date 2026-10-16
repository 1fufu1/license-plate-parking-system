"""会员管理页面：会员车牌、有效期与折扣。"""
from __future__ import annotations

from datetime import date, timedelta

from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import (
    QComboBox, QDateEdit, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from ...dao import MemberDAO
from ...models import Member
from ...recognition.plate_utils import is_valid_plate, normalize_plate
from ..widgets import (
    Card, DataTable, ask_confirm, hint, section_title, show_info, show_warning,
)

LEVELS = ["普通会员", "银卡会员", "金卡会员", "VIP会员"]


class MemberPage(QWidget):
    title = "会员管理"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.context = window.context
        self.members: list[Member] = []
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("会员管理")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("登记会员车牌与有效期，有效会员出场时自动享受折扣")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        form = Card(padding=14)
        row = QHBoxLayout()
        row.addWidget(QLabel("车牌号"))
        self.plate_edit = QLineEdit()
        self.plate_edit.setObjectName("PlateInput")
        self.plate_edit.setMaxLength(10)
        self.plate_edit.setPlaceholderText("如 京A12345")
        row.addWidget(self.plate_edit, 1)

        row.addWidget(QLabel("姓名"))
        self.name_edit = QLineEdit()
        self.name_edit.setMaximumWidth(110)
        row.addWidget(self.name_edit)

        row.addWidget(QLabel("电话"))
        self.phone_edit = QLineEdit()
        self.phone_edit.setMaximumWidth(140)
        row.addWidget(self.phone_edit)

        row.addWidget(QLabel("等级"))
        self.level_combo = QComboBox()
        self.level_combo.addItems(LEVELS)
        row.addWidget(self.level_combo)

        row.addWidget(QLabel("折扣"))
        self.discount_spin = QDoubleSpinBox()
        self.discount_spin.setRange(0.1, 1.0)
        self.discount_spin.setSingleStep(0.05)
        self.discount_spin.setDecimals(2)
        self.discount_spin.setValue(0.8)
        row.addWidget(self.discount_spin)
        form.add_layout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("生效日期"))
        self.start_edit = QDateEdit(QDate.currentDate())
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd")
        row2.addWidget(self.start_edit)

        row2.addWidget(QLabel("到期日期"))
        self.end_edit = QDateEdit(QDate.currentDate().addYears(1))
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd")
        row2.addWidget(self.end_edit)

        row2.addStretch(1)
        save_button = QPushButton("保存会员")
        save_button.setObjectName("Primary")
        save_button.clicked.connect(self.save_member)
        row2.addWidget(save_button)

        delete_button = QPushButton("删除会员")
        delete_button.setObjectName("Danger")
        delete_button.clicked.connect(self.delete_member)
        row2.addWidget(delete_button)
        form.add_layout(row2)
        root.addWidget(form)

        card = Card()
        bar = QHBoxLayout()
        bar.addWidget(section_title("会员列表"))
        self.count_label = QLabel("共 0 位会员")
        self.count_label.setObjectName("Hint")
        bar.addWidget(self.count_label)
        bar.addStretch(1)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索车牌 / 姓名 / 电话")
        self.search_edit.setMaximumWidth(200)
        self.search_edit.textChanged.connect(self.reload)
        bar.addWidget(self.search_edit)
        card.add_layout(bar)

        self.table = DataTable(["车牌号", "姓名", "电话", "等级", "生效日期", "到期日期",
                                "折扣", "状态"])
        self.table.doubleClicked.connect(self._fill_form)
        card.add(self.table)
        card.add(hint("双击一行可把会员信息填入上方表单进行修改"))
        root.addWidget(card, 1)

    # ================================================================
    def refresh(self) -> None:
        self.reload()

    def reload(self) -> None:
        keyword = self.search_edit.text().strip() if hasattr(self, "search_edit") else ""
        self.members = MemberDAO.list_all(keyword, self.db)
        rows, colors = [], []
        for m in self.members:
            rows.append([m.plate_no, m.name or "-", m.phone or "-", m.level,
                         m.start_date, m.end_date, f"{m.discount * 10:.1f} 折", m.status_label])
            colors.append("#dc2626" if not m.is_active() else None)
        self.table.set_rows(rows, colors)
        self.table.fit_columns([120, 100, 130, 100, 110, 110, 80, 80])
        active = sum(1 for m in self.members if m.is_active())
        self.count_label.setText(f"共 {len(self.members)} 位会员，其中有效 {active} 位")

    # ================================================================
    def save_member(self) -> None:
        plate = normalize_plate(self.plate_edit.text())
        if not plate:
            show_warning(self, "请输入车牌号")
            return
        if not is_valid_plate(plate) and not ask_confirm(
                self, f"'{plate}' 不是标准车牌格式，仍要保存吗？"):
            return
        start = self.start_edit.date().toString("yyyy-MM-dd")
        end = self.end_edit.date().toString("yyyy-MM-dd")
        if end < start:
            show_warning(self, "到期日期不能早于生效日期")
            return
        MemberDAO.save(plate, name=self.name_edit.text().strip(),
                       phone=self.phone_edit.text().strip(),
                       start_date=start, end_date=end,
                       level=self.level_combo.currentText(),
                       discount=float(self.discount_spin.value()), db=self.db)
        self.db.log("保存会员", f"{plate} {start}~{end}", self.context.operator_name)
        self.plate_edit.clear()
        self.name_edit.clear()
        self.phone_edit.clear()
        self.reload()
        show_info(self, f"会员 {plate} 已保存")

    def delete_member(self) -> None:
        if not self.context.require_admin(self):
            return
        plate = normalize_plate(self.plate_edit.text())
        if not plate:
            row = self.table.currentRow()
            if row < 0:
                show_warning(self, "请先选择或输入要删除的会员车牌")
                return
            plate = self.table.item(row, 0).text()
        if not ask_confirm(self, f"确认删除会员 {plate} 吗？"):
            return
        MemberDAO.delete(plate, self.db)
        self.db.log("删除会员", plate, self.context.operator_name)
        self.reload()
        show_info(self, f"会员 {plate} 已删除")

    def _fill_form(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.members):
            return
        member = self.members[row]
        self.plate_edit.setText(member.plate_no)
        self.name_edit.setText(member.name)
        self.phone_edit.setText(member.phone)
        index = self.level_combo.findText(member.level)
        if index >= 0:
            self.level_combo.setCurrentIndex(index)
        self.discount_spin.setValue(member.discount)
        self.start_edit.setDate(QDate.fromString(member.start_date, "yyyy-MM-dd"))
        self.end_edit.setDate(QDate.fromString(member.end_date, "yyyy-MM-dd"))
