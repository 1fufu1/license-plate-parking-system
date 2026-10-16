"""停车记录查询与管理页面。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional

from PyQt5.QtCore import QDateTime, Qt
from PyQt5.QtWidgets import (
    QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from ...config import VEHICLE_TYPES
from ...dao import RecordDAO
from ...models import ParkingRecord
from ...recognition.plate_utils import normalize_plate
from ...services.export import export_records
from ...utils import human_duration, money, now_str
from ..widgets import (
    Card, DataTable, ask_confirm, hint, section_title, show_error, show_info, show_warning,
)


class RecordEditDialog(QDialog):
    """管理员修改停车记录。"""

    def __init__(self, record: ParkingRecord, parent=None) -> None:
        super().__init__(parent)
        self.record = record
        self.setWindowTitle(f"修改记录 #{record.id}")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.plate_edit = QLineEdit(record.plate_no)
        form.addRow("车牌号", self.plate_edit)

        self.type_combo = QComboBox()
        for key, label in VEHICLE_TYPES.items():
            self.type_combo.addItem(label, key)
        index = self.type_combo.findData(record.vehicle_type)
        if index >= 0:
            self.type_combo.setCurrentIndex(index)
        form.addRow("车辆类型", self.type_combo)

        self.space_edit = QLineEdit(record.space_code or "")
        form.addRow("车位", self.space_edit)

        self.entry_edit = QLineEdit(record.entry_time)
        form.addRow("入场时间", self.entry_edit)

        self.exit_edit = QLineEdit(record.exit_time or "")
        form.addRow("出场时间", self.exit_edit)

        self.fee_spin = QDoubleSpinBox()
        self.fee_spin.setRange(0, 100000)
        self.fee_spin.setDecimals(2)
        self.fee_spin.setValue(record.fee)
        form.addRow("费用(元)", self.fee_spin)

        self.remark_edit = QLineEdit(record.remark)
        form.addRow("备注", self.remark_edit)
        layout.addLayout(form)
        layout.addWidget(QLabel("时间格式：YYYY-MM-DD HH:MM:SS（留空表示未出场）"))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> dict:
        return {
            "plate_no": normalize_plate(self.plate_edit.text()),
            "vehicle_type": self.type_combo.currentData(),
            "space_code": self.space_edit.text().strip() or None,
            "entry_time": self.entry_edit.text().strip(),
            "exit_time": self.exit_edit.text().strip() or None,
            "fee": float(self.fee_spin.value()),
            "remark": self.remark_edit.text().strip(),
        }


class RecordsPage(QWidget):
    title = "停车记录查询"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.context = window.context
        self.records: List[ParkingRecord] = []
        self._build()

    # ================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("停车记录查询")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("按车牌号、时间段、状态与车型组合筛选，支持修改、删除与报表导出")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        root.addWidget(self._build_filter())

        card = Card()
        bar = QHBoxLayout()
        bar.addWidget(section_title("查询结果"))
        self.summary_label = QLabel("共 0 条记录")
        self.summary_label.setObjectName("Hint")
        bar.addWidget(self.summary_label)
        bar.addStretch(1)
        card.add_layout(bar)

        self.table = DataTable(["ID", "车牌号", "车辆类型", "车位", "入场时间", "出场时间",
                                "时长", "费用(元)", "状态", "会员", "操作员", "备注"])
        self.table.doubleClicked.connect(self.show_detail)
        card.add(self.table)
        card.add(hint("双击一行可查看完整详情；选中一行后可修改或删除（管理员）"))
        root.addWidget(card, 1)

    def _build_filter(self) -> QWidget:
        card = Card(padding=14)
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("车牌号"))
        self.plate_edit = QLineEdit()
        self.plate_edit.setPlaceholderText("支持模糊查询，如 京A")
        self.plate_edit.setMaximumWidth(150)
        self.plate_edit.returnPressed.connect(self.do_query)
        row1.addWidget(self.plate_edit)

        row1.addWidget(QLabel("状态"))
        self.status_combo = QComboBox()
        self.status_combo.addItem("全部", "")
        self.status_combo.addItem("在场", "in")
        self.status_combo.addItem("已出场", "out")
        row1.addWidget(self.status_combo)

        row1.addWidget(QLabel("车型"))
        self.type_combo = QComboBox()
        self.type_combo.addItem("全部", "")
        for key, label in VEHICLE_TYPES.items():
            self.type_combo.addItem(label, key)
        row1.addWidget(self.type_combo)

        row1.addWidget(QLabel("入场时间从"))
        self.start_edit = QDateTimeEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.start_edit.setDateTime(QDateTime.fromString(
            (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d 00:00"), "yyyy-MM-dd HH:mm"))
        row1.addWidget(self.start_edit)

        row1.addWidget(QLabel("到"))
        self.end_edit = QDateTimeEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.end_edit.setDateTime(QDateTime.fromString(
            (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 23:59"), "yyyy-MM-dd HH:mm"))
        row1.addWidget(self.end_edit)
        row1.addStretch(1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.query_button = QPushButton("查询")
        self.query_button.setObjectName("Primary")
        self.query_button.clicked.connect(self.do_query)
        row2.addWidget(self.query_button)

        reset = QPushButton("重置条件")
        reset.clicked.connect(self.reset_filter)
        row2.addWidget(reset)
        row2.addStretch(1)

        self.export_excel = QPushButton("导出 Excel")
        self.export_excel.clicked.connect(lambda: self.do_export("xlsx"))
        row2.addWidget(self.export_excel)

        self.export_csv = QPushButton("导出 CSV")
        self.export_csv.clicked.connect(lambda: self.do_export("csv"))
        row2.addWidget(self.export_csv)

        self.edit_button = QPushButton("修改记录")
        self.edit_button.clicked.connect(self.edit_record)
        row2.addWidget(self.edit_button)

        self.delete_button = QPushButton("删除记录")
        self.delete_button.setObjectName("Danger")
        self.delete_button.clicked.connect(self.delete_record)
        row2.addWidget(self.delete_button)

        card.add_layout(row1)
        card.add_layout(row2)
        return card

    # ================================================================
    def refresh(self) -> None:
        self.do_query()

    def reset_filter(self) -> None:
        self.plate_edit.clear()
        self.status_combo.setCurrentIndex(0)
        self.type_combo.setCurrentIndex(0)
        self.start_edit.setDateTime(QDateTime.fromString(
            (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d 00:00"), "yyyy-MM-dd HH:mm"))
        self.end_edit.setDateTime(QDateTime.fromString(
            (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 23:59"), "yyyy-MM-dd HH:mm"))
        self.do_query()

    def search_plate(self, plate: str) -> None:
        """供顶栏「车牌速查」调用：按车牌过滤并立即查询。"""
        self.plate_edit.setText(plate)
        self.status_combo.setCurrentIndex(0)
        self.type_combo.setCurrentIndex(0)
        self.do_query()

    def do_query(self) -> None:
        start = self.start_edit.dateTime().toString("yyyy-MM-dd HH:mm:ss")
        end = self.end_edit.dateTime().toString("yyyy-MM-dd HH:mm:ss")
        self.records = RecordDAO.list_records(
            plate=self.plate_edit.text().strip(),
            start=start, end=end,
            status=self.status_combo.currentData(),
            vehicle_type=self.type_combo.currentData(),
            db=self.db,
        )
        rows = []
        for rec in self.records:
            rows.append([
                rec.id, rec.plate_no, rec.vehicle_type_label, rec.space_code or "-",
                rec.entry_time, rec.exit_time or "—",
                human_duration(rec.duration_minutes) if rec.duration_minutes is not None else "—",
                f"{rec.fee:.2f}", rec.status_label, "是" if rec.is_member else "否",
                rec.exit_operator or rec.entry_operator or "-", rec.remark,
            ])
        self.table.set_rows(rows)
        self.table.fit_columns([50, 110, 90, 80, 160, 160, 90, 90, 70, 60, 90, 140])
        total_fee = sum(r.fee for r in self.records)
        self.summary_label.setText(
            f"共 {len(self.records)} 条记录，合计费用 {money(total_fee)}")

    # ================================================================
    def _selected(self) -> Optional[ParkingRecord]:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.records):
            show_warning(self, "请先在表格中选择一条记录")
            return None
        return self.records[row]

    def show_detail(self) -> None:
        rec = self._selected()
        if not rec:
            return
        extra = ""
        if rec.duration_minutes is not None:
            extra = f"\n停车时长：{human_duration(rec.duration_minutes)}（{rec.duration_minutes} 分钟）"
        show_info(self,
                  f"记录编号：{rec.id}\n车牌号：{rec.plate_no}\n车辆类型：{rec.vehicle_type_label}\n"
                  f"车位：{rec.space_code or '-'}\n入场时间：{rec.entry_time}\n"
                  f"出场时间：{rec.exit_time or '尚未出场'}{extra}\n"
                  f"费用：{money(rec.fee)}\n状态：{rec.status_label}\n"
                  f"会员：{'是' if rec.is_member else '否'}\n"
                  f"入场操作员：{rec.entry_operator or '-'}\n出场操作员：{rec.exit_operator or '-'}\n"
                  f"备注：{rec.remark or '-'}", "记录详情")

    def edit_record(self) -> None:
        if not self.context.require_admin(self):
            return
        rec = self._selected()
        if not rec:
            return
        dialog = RecordEditDialog(rec, self)
        if dialog.exec_() != QDialog.Accepted:
            return
        values = dialog.values()
        if not values["plate_no"]:
            show_warning(self, "车牌号不能为空")
            return
        RecordDAO.update(rec.id, self.db, **values)
        self.db.log("修改记录", f"修改记录 #{rec.id}：{values}", self.context.operator_name)
        self.window.notify_data_changed()
        self.do_query()
        show_info(self, "记录已更新")

    def delete_record(self) -> None:
        if not self.context.require_admin(self):
            return
        rec = self._selected()
        if not rec:
            return
        if not ask_confirm(self, f"确认删除记录 #{rec.id}（{rec.plate_no}）吗？\n删除后不可恢复。"):
            return
        RecordDAO.delete(rec.id, self.db)
        self.db.log("删除记录", f"删除记录 #{rec.id} {rec.plate_no}", self.context.operator_name)
        self.window.notify_data_changed()
        self.do_query()
        show_info(self, "记录已删除")

    def do_export(self, fmt: str) -> None:
        if not self.records:
            show_warning(self, "没有可导出的数据")
            return
        try:
            path = export_records(self.records, fmt=fmt)
        except Exception as exc:
            show_error(self, f"导出失败：{exc}")
            return
        show_info(self, f"已导出 {len(self.records)} 条记录到：\n{path}", "导出成功")
