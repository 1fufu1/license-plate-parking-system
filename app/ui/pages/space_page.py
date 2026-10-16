"""车位状态管理页面：车位网格、分区筛选、容量维护。"""
from __future__ import annotations

from typing import Dict, List

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from ...config import SPACE_DISABLED, SPACE_FREE, SPACE_OCCUPIED
from ...dao import SpaceDAO
from ...models import ParkingSpace
from ..widgets import (
    Card, DataTable, StatCard, ask_confirm, hint, section_title,
    show_error, show_info, show_warning,
)

STATUS_COLORS = {
    SPACE_FREE: ("#dcfce7", "#15803d"),
    SPACE_OCCUPIED: ("#fee2e2", "#b91c1c"),
    SPACE_DISABLED: ("#e5e7eb", "#6b7280"),
}

GRID_COLUMNS = 10


class SpacePage(QWidget):
    title = "车位状态管理"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.parking = window.parking
        self.context = window.context
        self.spaces: List[ParkingSpace] = []
        self.buttons: Dict[str, QPushButton] = {}
        self._build()

    # ================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("车位状态管理")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("初始化车位数量；车辆入场自动占用车位，出场自动释放")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_total = StatCard("车位总数", "0", "个", "#2563eb", "🅿")
        self.card_free = StatCard("空闲车位", "0", "个", "#16a34a", "✅")
        self.card_used = StatCard("已占用", "0", "个", "#dc2626", "🚗")
        self.card_disabled = StatCard("已停用", "0", "个", "#6b7280", "⛔")
        self.card_rate = StatCard("占用率", "0", "%", "#7c3aed", "📊")
        for card in (self.card_total, self.card_free, self.card_used,
                     self.card_disabled, self.card_rate):
            cards.addWidget(card)
        root.addLayout(cards)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_grid_card(), 3)
        body.addWidget(self._build_tool_card(), 2)
        root.addLayout(body, 1)

    # ---------------------------------------------------------------- 网格
    def _build_grid_card(self) -> QWidget:
        card = Card()
        bar = QHBoxLayout()
        bar.addWidget(section_title("车位平面图"))
        bar.addStretch(1)
        bar.addWidget(QLabel("分区"))
        self.zone_combo = QComboBox()
        self.zone_combo.addItem("全部", "")
        self.zone_combo.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.zone_combo)

        legend = QLabel("🟩 空闲   🟥 占用   ⬜ 停用")
        legend.setObjectName("Hint")
        bar.addWidget(legend)
        card.add_layout(bar)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)
        card.add(scroll)
        return card

    # ---------------------------------------------------------------- 工具
    def _build_tool_card(self) -> QWidget:
        card = Card()
        card.add(section_title("车位维护"))

        row = QHBoxLayout()
        row.addWidget(QLabel("车位编号"))
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("如 A-021")
        row.addWidget(self.code_edit, 1)
        card.add_layout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("分区"))
        self.new_zone_edit = QLineEdit("A")
        self.new_zone_edit.setMaximumWidth(70)
        row2.addWidget(self.new_zone_edit)
        add_button = QPushButton("添加车位")
        add_button.setObjectName("Primary")
        add_button.clicked.connect(self.add_space)
        row2.addWidget(add_button)
        row2.addStretch(1)
        card.add_layout(row2)

        row3 = QHBoxLayout()
        self.selected_label = QLabel("未选中车位")
        self.selected_label.setObjectName("Hint")
        row3.addWidget(self.selected_label)
        row3.addStretch(1)
        card.add_layout(row3)

        row4 = QHBoxLayout()
        self.toggle_button = QPushButton("停用/启用")
        self.toggle_button.clicked.connect(self.toggle_space)
        row4.addWidget(self.toggle_button)
        self.delete_button = QPushButton("删除车位")
        self.delete_button.setObjectName("Danger")
        self.delete_button.clicked.connect(self.delete_space)
        row4.addWidget(self.delete_button)
        card.add_layout(row4)

        row5 = QHBoxLayout()
        sync = QPushButton("同步车位状态")
        sync.clicked.connect(self.sync_spaces)
        row5.addWidget(sync)
        rebuild = QPushButton("重建全部车位")
        rebuild.clicked.connect(self.rebuild_spaces)
        row5.addWidget(rebuild)
        card.add_layout(row5)

        card.add(section_title("车位列表"))
        self.table = DataTable(["车位", "分区", "状态", "当前车辆", "备注"])
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        card.add(self.table)
        card.add(hint("点击左侧网格中的车位也可选中；停用车位不参与自动分配"))
        return card

    # ================================================================
    def refresh(self) -> None:
        zones = ["全部"] + SpaceDAO.zones(self.db)
        current = self.zone_combo.currentText()
        self.zone_combo.blockSignals(True)
        self.zone_combo.clear()
        self.zone_combo.addItem("全部", "")
        for zone in SpaceDAO.zones(self.db):
            self.zone_combo.addItem(zone, zone)
        index = self.zone_combo.findText(current)
        self.zone_combo.setCurrentIndex(index if index >= 0 else 0)
        self.zone_combo.blockSignals(False)
        self.reload()

    def reload(self) -> None:
        zone = self.zone_combo.currentData() or ""
        self.spaces = SpaceDAO.list_all(zone=zone, db=self.db)
        counts = SpaceDAO.counts(self.db)
        self.card_total.set_value(counts["total"])
        self.card_free.set_value(counts[SPACE_FREE])
        self.card_used.set_value(counts[SPACE_OCCUPIED])
        self.card_disabled.set_value(counts[SPACE_DISABLED])
        rate = counts[SPACE_OCCUPIED] / counts["total"] * 100 if counts["total"] else 0
        self.card_rate.set_value(f"{rate:.1f}")
        self._render_grid()
        self.table.set_rows([[s.code, s.zone, s.status_label, s.current_plate or "-", s.note]
                             for s in self.spaces],
                            [STATUS_COLORS.get(s.status, ("", ""))[1] for s in self.spaces])
        self.table.fit_columns([90, 60, 80, 120, 120])

    def _render_grid(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.buttons.clear()
        for index, space in enumerate(self.spaces):
            button = QPushButton(space.code)
            button.setFixedSize(66, 44)
            button.setToolTip(f"{space.code}\n状态：{space.status_label}\n"
                              f"车辆：{space.current_plate or '-'}")
            background, foreground = STATUS_COLORS.get(space.status, ("#f3f4f6", "#374151"))
            button.setStyleSheet(
                f"QPushButton{{background:{background};color:{foreground};"
                f"border:1px solid {foreground}33;border-radius:8px;font-size:11px;}}"
                f"QPushButton:hover{{border:2px solid {foreground};}}")
            button.clicked.connect(lambda _, code=space.code: self.select_space(code))
            self.grid.addWidget(button, index // GRID_COLUMNS, index % GRID_COLUMNS)
            self.buttons[space.code] = button
        self.grid.setRowStretch(self.grid.rowCount(), 1)

    # ================================================================
    def select_space(self, code: str) -> None:
        for row, space in enumerate(self.spaces):
            if space.code == code:
                self.table.selectRow(row)
                break

    def _on_row_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.spaces):
            self.selected_label.setText("未选中车位")
            return
        space = self.spaces[row]
        self.selected_label.setText(
            f"已选中：{space.code}（{space.status_label}）"
            + (f" 车辆：{space.current_plate}" if space.current_plate else ""))
        self.code_edit.setText(space.code)

    def _selected_space(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.spaces):
            show_warning(self, "请先选择一个车位")
            return None
        return self.spaces[row]

    # ================================================================
    def add_space(self) -> None:
        if not self.context.require_admin(self):
            return
        code = self.code_edit.text().strip().upper()
        if not code:
            show_warning(self, "请输入车位编号")
            return
        if SpaceDAO.get(code, self.db):
            show_warning(self, f"车位 {code} 已存在")
            return
        zone = (self.new_zone_edit.text().strip().upper() or code.split("-")[0] or "A")
        SpaceDAO.create(code, zone=zone, db=self.db)
        self.db.log("新增车位", code, self.context.operator_name)
        self.code_edit.clear()
        self.window.refresh_status()
        self.refresh()
        show_info(self, f"车位 {code} 已添加")

    def toggle_space(self) -> None:
        if not self.context.require_admin(self):
            return
        space = self._selected_space()
        if not space:
            return
        if space.status == SPACE_DISABLED:
            SpaceDAO.set_status(space.code, SPACE_FREE, self.db)
            self.db.log("启用停车位", space.code, self.context.operator_name)
        else:
            if space.status == SPACE_OCCUPIED and not ask_confirm(
                    self, f"车位 {space.code} 当前有车辆 {space.current_plate}，仍要停用吗？"):
                return
            SpaceDAO.set_status(space.code, SPACE_DISABLED, self.db)
            self.db.log("停用车位", space.code, self.context.operator_name)
        self.window.refresh_status()
        self.refresh()

    def delete_space(self) -> None:
        if not self.context.require_admin(self):
            return
        space = self._selected_space()
        if not space:
            return
        if not ask_confirm(self, f"确认删除车位 {space.code} 吗？"):
            return
        SpaceDAO.delete(space.code, self.db)
        self.db.log("删除车位", space.code, self.context.operator_name)
        self.window.refresh_status()
        self.refresh()

    def sync_spaces(self) -> None:
        count = self.parking.sync_spaces()
        self.refresh()
        show_info(self, f"车位状态已同步，当前在场车辆 {count} 辆")

    def rebuild_spaces(self) -> None:
        if not self.context.require_admin(self):
            return
        counts = SpaceDAO.counts(self.db)
        if counts[SPACE_OCCUPIED] > 0:
            show_warning(self, "还有车辆在场，不能重建车位。请先办理出场。")
            return
        total = self.db.get_int("total_spaces", 60)
        if not ask_confirm(self, f"将删除全部车位并按总数 {total} 重建，确认继续吗？"):
            return
        SpaceDAO.rebuild(total, self.db)
        self.db.log("重建车位", f"总数 {total}", self.context.operator_name)
        self.window.refresh_status()
        self.refresh()
        show_info(self, f"已按 {total} 个车位重建")
