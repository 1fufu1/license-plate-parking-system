"""车辆进出管理页面：入场登记、出场结算、在场车辆列表。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from ...config import VEHICLE_TYPES
from ...dao import RecordDAO
from ...recognition.plate_utils import is_valid_plate, normalize_plate
from ...services.parking import (
    BlacklistHitError, DuplicateEntryError, ParkingError, ParkingFullError,
    VehicleNotInParkError,
)
from ...utils import human_duration, money
from ..widgets import (
    Card, DataTable, StatCard, ask_confirm, hint, section_title,
    show_error, show_info, show_warning,
)


class InOutPage(QWidget):
    title = "车辆进出管理"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.parking = window.parking
        self.context = window.context
        self._build()

    # ================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("车辆进出管理")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("入场自动分配车位并记录时间；出场自动计算停车时长与费用")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_in_park = StatCard("当前在场车辆", "0", "辆", "#2563eb", "🚗")
        self.card_today_in = StatCard("今日入场", "0", "车次", "#16a34a", "⬇")
        self.card_today_out = StatCard("今日出场", "0", "车次", "#d97706", "⬆")
        self.card_free = StatCard("剩余车位", "0", "个", "#7c3aed", "🅿")
        self.card_revenue = StatCard("今日收入", "0", "元", "#dc2626", "¥")
        for card in (self.card_in_park, self.card_today_in, self.card_today_out,
                     self.card_free, self.card_revenue):
            cards.addWidget(card)
        root.addLayout(cards)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        mid.addWidget(self._build_entry_card(), 1)
        mid.addWidget(self._build_exit_card(), 1)
        root.addLayout(mid)

        root.addWidget(self._build_list_card(), 1)

    # ---------------------------------------------------------------- 入场
    def _build_entry_card(self) -> QWidget:
        card = Card()
        card.add(section_title("① 入场登记"))
        card.add(hint("识别到车牌后自动填入；也可手动输入车牌回车快速入场"))

        row = QHBoxLayout()
        self.entry_plate = QLineEdit()
        self.entry_plate.setObjectName("PlateInput")
        self.entry_plate.setPlaceholderText("请输入车牌号，如 京A12345")
        self.entry_plate.setMaxLength(10)
        self.entry_plate.returnPressed.connect(self.do_enter)
        row.addWidget(self.entry_plate, 1)
        card.add_layout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("车辆类型"))
        self.entry_type = QComboBox()
        for key, label in VEHICLE_TYPES.items():
            self.entry_type.addItem(label, key)
        row2.addWidget(self.entry_type)
        row2.addWidget(QLabel("备注"))
        self.entry_remark = QLineEdit()
        self.entry_remark.setPlaceholderText("选填")
        row2.addWidget(self.entry_remark, 1)
        card.add_layout(row2)

        self.entry_hint = hint("")
        card.add(self.entry_hint)

        buttons = QHBoxLayout()
        self.entry_button = QPushButton("确认入场")
        self.entry_button.setObjectName("Primary")
        self.entry_button.setMinimumHeight(38)
        self.entry_button.clicked.connect(self.do_enter)
        buttons.addWidget(self.entry_button)

        self.force_button = QPushButton("管理员手工放行")
        self.force_button.clicked.connect(self.do_force_enter)
        buttons.addWidget(self.force_button)
        buttons.addStretch(1)
        card.add_layout(buttons)

        self.entry_plate.textChanged.connect(self._update_entry_hint)
        return card

    # ---------------------------------------------------------------- 出场
    def _build_exit_card(self) -> QWidget:
        card = Card()
        card.add(section_title("② 出场结算"))
        card.add(hint("输入车牌后点击「查询」可预览停车时长与费用"))

        row = QHBoxLayout()
        self.exit_plate = QLineEdit()
        self.exit_plate.setObjectName("PlateInput")
        self.exit_plate.setPlaceholderText("请输入出场车牌号")
        self.exit_plate.setMaxLength(10)
        self.exit_plate.returnPressed.connect(self.query_exit)
        row.addWidget(self.exit_plate, 1)
        self.query_button = QPushButton("查询")
        self.query_button.clicked.connect(self.query_exit)
        row.addWidget(self.query_button)
        card.add_layout(row)

        self.exit_info = QPlainTextEdit()
        self.exit_info.setReadOnly(True)
        self.exit_info.setMinimumHeight(120)
        self.exit_info.setPlaceholderText("查询后显示入场时间、车位、停车时长与预估费用")
        card.add(self.exit_info)

        buttons = QHBoxLayout()
        self.exit_button = QPushButton("确认出场并结算")
        self.exit_button.setObjectName("Success")
        self.exit_button.setMinimumHeight(38)
        self.exit_button.clicked.connect(self.do_exit)
        buttons.addWidget(self.exit_button)
        buttons.addStretch(1)
        card.add_layout(buttons)
        return card

    # ---------------------------------------------------------------- 列表
    def _build_list_card(self) -> QWidget:
        card = Card()
        bar = QHBoxLayout()
        bar.addWidget(section_title("当前在场车辆"))
        bar.addStretch(1)
        self.list_filter = QLineEdit()
        self.list_filter.setPlaceholderText("按车牌筛选")
        self.list_filter.setMaximumWidth(180)
        self.list_filter.textChanged.connect(self.reload_list)
        bar.addWidget(self.list_filter)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.reload_list)
        bar.addWidget(refresh)

        export = QPushButton("导出在场清单")
        export.clicked.connect(self.export_in_park)
        bar.addWidget(export)
        card.add_layout(bar)

        self.table = DataTable(["车牌号", "车辆类型", "车位", "入场时间", "已停时长", "预估费用", "操作员", "会员"])
        self.table.doubleClicked.connect(self._fill_from_table)
        card.add(self.table)

        self.list_hint = hint("双击某一行可把车牌填入上方输入框")
        card.add(self.list_hint)
        return card

    # ================================================================ 数据刷新
    def refresh(self) -> None:
        summary = self.window.stats.summary()
        self.card_in_park.set_value(summary["in_park"], "辆")
        self.card_today_in.set_value(summary["today_in"], "车次")
        self.card_today_out.set_value(summary["today_out"], "车次")
        self.card_free.set_value(summary["free"], "个")
        self.card_revenue.set_value(f"{summary['today_revenue']:.2f}", "元")
        self.reload_list()
        self._update_entry_hint()

    def reload_list(self) -> None:
        keyword = normalize_plate(self.list_filter.text())
        records = RecordDAO.list_records(status="in", db=self.db)
        if keyword:
            records = [r for r in records if keyword in r.plate_no]
        rows = []
        for rec in records:
            preview = self.parking.preview_fee(rec.plate_no)
            rows.append([
                rec.plate_no, rec.vehicle_type_label, rec.space_code or "-", rec.entry_time,
                human_duration(preview.minutes) if preview else "-",
                money(preview.amount) if preview else "-",
                rec.entry_operator or "-", "是" if rec.is_member else "否",
            ])
        self.table.set_rows(rows)
        self.table.fit_columns([120, 90, 80, 170, 110, 100, 90, 60])
        self.list_hint.setText(f"当前在场 {len(rows)} 辆；双击某一行可把车牌填入上方输入框")

    # ================================================================ 入场
    def _update_entry_hint(self) -> None:
        plate = normalize_plate(self.entry_plate.text())
        if not plate:
            counts = self.parking.capacity()
            self.entry_hint.setText(f"剩余车位 {counts['free']} / {counts['total']}")
            return
        parts = []
        reason = self.parking.check_blacklist(plate)
        if reason:
            parts.append(f"⚠ 黑名单车辆：{reason}")
        if self.parking.plate_in_park(plate):
            parts.append("该车已在场内，不能重复入场")
        if not is_valid_plate(plate):
            parts.append("车牌格式不标准，请核对")
        self.entry_hint.setText("；".join(parts) or "可以入场")

    def do_enter(self) -> None:
        plate = normalize_plate(self.entry_plate.text())
        if not plate:
            show_warning(self, "请输入车牌号")
            return
        if not is_valid_plate(plate) and not ask_confirm(
                self, f"'{plate}' 不是标准车牌格式，仍要登记入场吗？"):
            return
        try:
            result = self.parking.enter(
                plate, vehicle_type=self.entry_type.currentData(),
                operator=self.context.operator_name,
                remark=self.entry_remark.text().strip())
        except BlacklistHitError as exc:
            show_warning(self, str(exc), "黑名单预警")
            return
        except ParkingFullError as exc:
            show_warning(self, str(exc), "车位已满")
            return
        except (DuplicateEntryError, ParkingError) as exc:
            show_warning(self, str(exc))
            return

        self.entry_plate.clear()
        self.entry_remark.clear()
        self.window.refresh_status()
        self.window.notify_data_changed()
        self.refresh()
        show_info(self,
                  f"入场成功\n车牌：{result.record.plate_no}\n"
                  f"车位：{result.space.code if result.space else '未分配'}\n"
                  f"时间：{result.record.entry_time}", "入场登记")

    def do_force_enter(self) -> None:
        if not self.context.require_admin(self):
            return
        plate = normalize_plate(self.entry_plate.text())
        if not plate:
            show_warning(self, "请输入车牌号")
            return
        if not ask_confirm(self, f"确认由管理员手工放行 {plate} 吗？"):
            return
        try:
            result = self.parking.force_enter(
                plate, operator=self.context.operator_name, reason="管理员手工放行")
        except ParkingError as exc:
            show_error(self, str(exc))
            return
        self.entry_plate.clear()
        self.window.refresh_status()
        self.window.notify_data_changed()
        self.refresh()
        show_info(self, f"{result.record.plate_no} 已手工放行", "手工放行")

    # ================================================================ 出场
    def query_exit(self) -> None:
        plate = normalize_plate(self.exit_plate.text())
        if not plate:
            show_warning(self, "请输入要查询的车牌号")
            return
        record = self.parking.plate_in_park(plate)
        if record is None:
            self.exit_info.setPlainText(f"未找到 {plate} 的在场记录。\n请确认车牌是否正确，或该车已出场。")
            return
        preview = self.parking.preview_fee(plate)
        lines = [
            f"车牌号：{record.plate_no}",
            f"车辆类型：{record.vehicle_type_label}",
            f"车位：{record.space_code or '未分配'}",
            f"入场时间：{record.entry_time}",
            f"入场操作员：{record.entry_operator or '-'}",
        ]
        if preview:
            lines += [
                f"已停时长：{preview.duration_text}",
                f"计费时长：{preview.billed_hours} 小时（不满 1 小时按 1 小时计）",
                f"费率：{money(preview.rate)}/小时",
                f"预估费用：{money(preview.amount)}",
                f"计费说明：{preview.detail}",
            ]
        self.exit_info.setPlainText("\n".join(lines))

    def do_exit(self) -> None:
        plate = normalize_plate(self.exit_plate.text())
        if not plate:
            show_warning(self, "请输入出场车牌号")
            return
        if not ask_confirm(self, f"确认办理 {plate} 出场并结算费用？"):
            return
        try:
            result = self.parking.exit(plate, operator=self.context.operator_name)
        except VehicleNotInParkError as exc:
            show_warning(self, str(exc))
            return
        except ParkingError as exc:
            show_error(self, str(exc))
            return
        billing = result.billing
        self.exit_plate.clear()
        self.exit_info.clear()
        self.window.refresh_status()
        self.window.notify_data_changed()
        self.refresh()
        show_info(self,
                  f"出场结算完成\n\n车牌：{result.record.plate_no}\n"
                  f"停车时长：{billing.duration_text}\n"
                  f"应收：{money(billing.amount)}\n"
                  f"计费：{billing.detail}", "出场结算")

    # ================================================================ 其它
    def _fill_from_table(self) -> None:
        values = self.table.current_row_values()
        if not values:
            return
        self.entry_plate.setText(values[0])
        self.exit_plate.setText(values[0])
        self.query_exit()

    def export_in_park(self) -> None:
        from ...services.export import export_records

        records = RecordDAO.list_records(status="in", db=self.db)
        if not records:
            show_warning(self, "当前没有在场车辆")
            return
        try:
            path = export_records(records)
        except Exception as exc:
            show_error(self, f"导出失败：{exc}")
            return
        show_info(self, f"已导出到：\n{path}", "导出成功")
