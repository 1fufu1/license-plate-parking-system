"""工作台首页：一屏看清停车场当前运营状态与常用入口。"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from ...dao import RecordDAO, SpaceDAO
from ...utils import human_duration, money, now_str, today_str
from ..widgets import (
    ACCENT, CYAN, DANGER, PURPLE, SUCCESS, WARNING,
    Card, DataTable, StatCard, divider, hint, section_title,
)
from .statistics_page import MATPLOTLIB_OK, ChartCard


class DashboardPage(QWidget):
    """运营概览首页。"""

    title = "工作台"
    subtitle = ""

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.stats = window.stats
        self.parking = window.parking
        self.context = window.context
        self._build()

    # ================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)

        # ------------------------------------------------ 顶部问候条
        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(3)
        self.greeting = QLabel("工作台")
        self.greeting.setObjectName("PageTitle")
        left.addWidget(self.greeting)
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("PageSubtitle")
        left.addWidget(self.sub_label)
        top_layout.addLayout(left)
        top_layout.addStretch(1)

        refresh = QPushButton("刷新数据")
        refresh.setObjectName("Primary")
        refresh.setCursor(Qt.PointingHandCursor)
        refresh.clicked.connect(self.refresh)
        top_layout.addWidget(refresh)
        root.addWidget(top)

        # ------------------------------------------------ 指标卡
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_inpark = StatCard("当前在场", "0", "辆", ACCENT, "🚗", "实时在场车辆")
        self.card_today_in = StatCard("今日入场", "0", "车次", SUCCESS, "⬇", "今日累计入场")
        self.card_today_out = StatCard("今日出场", "0", "车次", WARNING, "⬆", "今日累计出场")
        self.card_revenue = StatCard("今日收入", "0", "元", DANGER, "¥", "今日出场结算")
        self.card_free = StatCard("剩余车位", "0", "个", PURPLE, "🅿", "空闲可停")
        self.card_occupancy = StatCard("车位占用率", "0", "%", CYAN, "📊", "已占用 / 总数")
        for card in (self.card_inpark, self.card_today_in, self.card_today_out,
                     self.card_revenue, self.card_free, self.card_occupancy):
            cards.addWidget(card)
        root.addLayout(cards)

        # ------------------------------------------------ 中部：车流图 + 右侧
        middle = QHBoxLayout()
        middle.setSpacing(12)

        self.flow_card = ChartCard("今日 24 小时车流（入场 / 出场）")
        middle.addWidget(self.flow_card, 4)
        middle.addWidget(self._build_usage_card(), 3)
        middle.addWidget(self._build_quick_card(), 3)
        root.addLayout(middle, 3)

        # ------------------------------------------------ 下部：最近记录 + 日志
        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        records_card = Card()
        records_card.add_title("最近停车记录", "最新 6 条")
        self.records_table = DataTable(
            ["车牌号", "类型", "车位", "入场时间", "出场时间", "费用"], empty_text="还没有停车记录")
        self.records_table.doubleClicked.connect(lambda: self.window.switch_page("records"))
        records_card.add(self.records_table)
        bottom.addWidget(records_card, 3)

        log_card = Card()
        log_card.add_title("最近操作", "最新 6 条")
        self.log_table = DataTable(["时间", "操作员", "操作"], empty_text="暂无操作日志")
        log_card.add(self.log_table)
        bottom.addWidget(log_card, 2)
        root.addLayout(bottom, 2)

    # ---------------------------------------------------------------- 子卡片
    def _build_usage_card(self) -> Card:
        card = Card()
        card.add_title("车位使用情况")
        row = QHBoxLayout()
        self.usage_value = QLabel("0%")
        self.usage_value.setStyleSheet(
            f"font-size:30px; font-weight:bold; color:{ACCENT};")
        row.addWidget(self.usage_value)
        self.usage_note = QLabel("")
        self.usage_note.setObjectName("Hint")
        self.usage_note.setAlignment(Qt.AlignBottom)
        row.addWidget(self.usage_note)
        row.addStretch(1)
        card.add_layout(row)

        self.usage_bar = QProgressBar()
        self.usage_bar.setRange(0, 100)
        self.usage_bar.setTextVisible(False)
        self.usage_bar.setFixedHeight(10)
        card.add(self.usage_bar)

        card.add(divider())
        zone_title = QLabel("各分区使用情况")
        zone_title.setObjectName("SectionHint")
        card.add(zone_title)

        self.zone_box = QVBoxLayout()
        self.zone_box.setSpacing(7)
        card.add_layout(self.zone_box)
        card.addStretch(1)
        return card

    def _build_quick_card(self) -> Card:
        card = Card()
        card.add_title("快捷操作")
        grid = QGridLayout()
        grid.setSpacing(10)
        actions = [
            ("车牌识别", "🔍", "recognition"),
            ("车辆进出", "🚗", "inout"),
            ("停车记录", "📋", "records"),
            ("车位管理", "🅿", "space"),
            ("黑名单", "⛔", "blacklist"),
            ("会员管理", "💳", "member"),
        ]
        for index, (label, icon, key) in enumerate(actions):
            button = QPushButton(f"{icon}\n{label}")
            button.setObjectName("Tile")
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(66)
            button.clicked.connect(lambda _, k=key: self.window.switch_page(k))
            grid.addWidget(button, index // 3, index % 3)
        card.add_layout(grid)
        card.add(hint("提示：在顶栏输入车牌可快速查询车辆状态"))
        return card

    # ================================================================
    def refresh(self) -> None:
        summary = self.stats.summary()
        user = self.context.user
        name = (user.real_name or user.username) if user else "操作员"
        hour = int(now_str()[11:13])
        period = "上午好" if hour < 12 else ("下午好" if hour < 18 else "晚上好")
        self.greeting.setText(f"{period}，{name}")
        self.sub_label.setText(
            f"今天是 {today_str()}　·　"
            f"实时在场 {summary['in_park']} 辆，空闲车位 {summary['free']} 个，"
            f"今日收入 {money(summary['today_revenue'])}")

        self.card_inpark.set_value(summary["in_park"], "辆",
                                   f"其中会员车辆 {self._member_in_park()} 辆")
        self.card_today_in.set_value(summary["today_in"], "车次")
        self.card_today_out.set_value(summary["today_out"], "车次")
        self.card_revenue.set_value(f"{summary['today_revenue']:.2f}", "元",
                                    f"平均单车 {money(summary['avg_fee'])}")
        self.card_free.set_value(summary["free"], "个",
                                 f"共 {summary['space_total']} 个车位")
        self.card_occupancy.set_value(f"{summary['occupancy']:.1f}", "%")

        self.usage_value.setText(f"{summary['occupancy']:.1f}%")
        self.usage_note.setText(
            f"已占用 {summary['occupied']} / 共 {summary['space_total']} 个")
        self.usage_bar.setValue(int(round(summary["occupancy"])))
        self._render_zones()

        self._render_flow_chart()
        self._render_records()
        self._render_logs()

    # ---------------------------------------------------------------- 数据
    def _member_in_park(self) -> int:
        rows = RecordDAO.list_records(status="in", db=self.db)
        return sum(1 for r in rows if r.is_member)

    def _render_zones(self) -> None:
        while self.zone_box.count():
            item = self.zone_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        usage = self.stats.space_usage_by_zone()
        for zone, (total, used) in usage.items():
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            label = QLabel(f"{zone} 区")
            label.setObjectName("Hint")
            label.setFixedWidth(44)
            layout.addWidget(label)
            bar = QProgressBar()
            bar.setRange(0, max(1, total))
            bar.setValue(used)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            layout.addWidget(bar, 1)
            count = QLabel(f"{used}/{total}")
            count.setObjectName("Hint")
            count.setFixedWidth(56)
            count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            layout.addWidget(count)
            self.zone_box.addWidget(row)

    def _render_flow_chart(self) -> None:
        if not MATPLOTLIB_OK:
            return
        axis = self.flow_card.clear()
        if axis is None:
            return
        data = self.stats.hourly_flow(today_str())
        hours = [h for h, _, _ in data]
        ins = [i for _, i, _ in data]
        outs = [o for _, _, o in data]
        axis.bar([h - 0.2 for h in hours], ins, width=0.4, label="入场", color="#2563eb")
        axis.bar([h + 0.2 for h in hours], outs, width=0.4, label="出场", color="#f59e0b")
        axis.set_xticks(range(0, 24, 2))
        axis.set_xlabel("小时", fontsize=9)
        axis.set_ylabel("车次", fontsize=9)
        axis.tick_params(labelsize=8)
        axis.legend(fontsize=9, frameon=False)
        axis.grid(axis="y", linestyle="--", alpha=0.25)
        for spine in ("top", "right"):
            axis.spines[spine].set_visible(False)
        self.flow_card.canvas.draw_idle()

    def _render_records(self) -> None:
        records = RecordDAO.list_records(limit=6, db=self.db)
        rows, colors = [], []
        for rec in records:
            rows.append([
                rec.plate_no, rec.vehicle_type_label, rec.space_code or "-",
                rec.entry_time[5:16], (rec.exit_time[5:16] if rec.exit_time else "在场"),
                money(rec.fee) if rec.exit_time else "-",
            ])
            colors.append(None if rec.exit_time else SUCCESS)
        self.records_table.set_rows(rows, colors)
        self.records_table.fit_columns([100, 70, 70, 110, 110, 80])

    def _render_logs(self) -> None:
        logs = self.stats.recent_logs(6)
        rows = [[ts[5:16], username or "-", action] for ts, username, action, _ in logs]
        self.log_table.set_rows(rows)
        self.log_table.fit_columns([110, 80, 80])
