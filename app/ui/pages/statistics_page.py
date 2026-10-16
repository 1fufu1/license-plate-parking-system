"""数据统计与可视化页面（Matplotlib 图表）。"""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ...services.export import export_summary_report
from ...utils import human_duration, money
from ..widgets import Card, StatCard, hint, section_title, show_error, show_info, show_warning

# 中文字体设置，避免图表中文显示为方块
try:
    import matplotlib

    matplotlib.use("Qt5Agg")
    from matplotlib import rcParams

    rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure

    MATPLOTLIB_OK = True
except Exception:  # pragma: no cover
    MATPLOTLIB_OK = False


class ChartCard(Card):
    """包含一个 Matplotlib 画布的卡片。"""

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.add(section_title(title))
        if MATPLOTLIB_OK:
            self.figure = Figure(figsize=(4, 3), dpi=100, tight_layout=True)
            self.canvas = FigureCanvas(self.figure)
            self.canvas.setMinimumHeight(240)
            self.add(self.canvas)
        else:
            self.figure = None
            self.canvas = None
            self.add(QLabel("未安装 matplotlib，无法显示图表"))

    def clear(self):
        if self.figure is not None:
            self.figure.clear()
            return self.figure.add_subplot(111)
        return None

    def draw(self) -> None:
        if self.canvas is not None:
            self.canvas.draw()


class StatisticsPage(QWidget):
    title = "数据统计与可视化"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.stats = window.stats
        self.context = window.context
        self._build()

    # ================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        title = QLabel("数据统计与可视化")
        title.setObjectName("PageTitle")
        left.addWidget(title)
        sub = QLabel("收入趋势、车流分布、车型与时长分析，可导出运营报表")
        sub.setObjectName("PageSubtitle")
        left.addWidget(sub)
        head.addLayout(left)
        head.addStretch(1)
        head.addWidget(QLabel("统计天数"))
        self.days_combo = QComboBox()
        for days in (7, 15, 30, 90):
            self.days_combo.addItem(f"最近 {days} 天", days)
        self.days_combo.currentIndexChanged.connect(self.refresh)
        head.addWidget(self.days_combo)
        refresh_button = QPushButton("刷新数据")
        refresh_button.setObjectName("Primary")
        refresh_button.clicked.connect(self.refresh)
        head.addWidget(refresh_button)
        export_button = QPushButton("导出运营报表")
        export_button.clicked.connect(self.export_report)
        head.addWidget(export_button)
        root.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_records = StatCard("累计停车记录", "0", "条", "#2563eb", "📋")
        self.card_revenue = StatCard("累计收入", "0", "元", "#dc2626", "¥")
        self.card_today = StatCard("今日收入", "0", "元", "#16a34a", "📈")
        self.card_avg = StatCard("平均单车", "0", "元", "#7c3aed", "🚗")
        self.card_duration = StatCard("平均时长", "0", "", "#d97706", "⏱")
        for card in (self.card_records, self.card_revenue, self.card_today,
                     self.card_avg, self.card_duration):
            cards.addWidget(card)
        root.addLayout(cards)

        grid1 = QHBoxLayout()
        grid1.setSpacing(12)
        self.revenue_card = ChartCard("每日收入趋势（元）")
        self.flow_card = ChartCard("每日车流（入场 / 出场）")
        grid1.addWidget(self.revenue_card)
        grid1.addWidget(self.flow_card)
        root.addLayout(grid1, 1)

        grid2 = QHBoxLayout()
        grid2.setSpacing(12)
        self.type_card = ChartCard("车型分布")
        self.duration_card = ChartCard("停车时长分布")
        grid2.addWidget(self.type_card)
        grid2.addWidget(self.duration_card)
        root.addLayout(grid2, 1)

        self.footer_hint = hint("")
        root.addWidget(self.footer_hint)

    # ================================================================
    def refresh(self) -> None:
        days = self.days_combo.currentData() or 7
        summary = self.stats.summary()
        self.card_records.set_value(summary["total_records"])
        self.card_revenue.set_value(f"{summary['total_revenue']:.2f}")
        self.card_today.set_value(f"{summary['today_revenue']:.2f}")
        self.card_avg.set_value(f"{summary['avg_fee']:.2f}")
        self.card_duration.set_value(human_duration(summary["avg_minutes"]))
        self.footer_hint.setText(
            f"车位占用率 {summary['occupancy']}%（{summary['occupied']}/{summary['space_total']}），"
            f"会员 {summary['members']} 位，黑名单 {summary['blacklist']} 辆，"
            f"当前在场 {summary['in_park']} 辆")

        if not MATPLOTLIB_OK:
            return

        # ---- 收入趋势
        ax = self.revenue_card.clear()
        if ax is not None:
            data = self.stats.daily_revenue(days)
            labels = [d[5:] for d, _, _ in data]
            amounts = [amount for _, amount, _ in data]
            ax.bar(labels, amounts, color="#2563eb", alpha=0.85)
            ax.plot(labels, amounts, color="#f59e0b", marker="o", linewidth=1.5)
            ax.set_ylabel("收入(元)")
            ax.tick_params(axis="x", rotation=45, labelsize=8)
            ax.grid(axis="y", linestyle="--", alpha=0.3)
            self.revenue_card.draw()

        # ---- 车流
        ax = self.flow_card.clear()
        if ax is not None:
            data = self.stats.daily_flow(days)
            labels = [d[5:] for d, _, _ in data]
            ins = [i for _, i, _ in data]
            outs = [o for _, _, o in data]
            width = 0.4
            positions = range(len(labels))
            ax.bar([p - width / 2 for p in positions], ins, width, label="入场", color="#16a34a")
            ax.bar([p + width / 2 for p in positions], outs, width, label="出场", color="#dc2626")
            ax.set_xticks(list(positions))
            ax.set_xticklabels(labels, rotation=45, fontsize=8)
            ax.set_ylabel("车次")
            ax.legend(fontsize=9)
            ax.grid(axis="y", linestyle="--", alpha=0.3)
            self.flow_card.draw()

        # ---- 车型分布
        ax = self.type_card.clear()
        if ax is not None:
            data = self.stats.vehicle_type_distribution()
            data = {k: v for k, v in data.items() if v > 0}
            if data:
                ax.pie(list(data.values()), labels=list(data.keys()), autopct="%1.1f%%",
                       startangle=90, colors=["#2563eb", "#f59e0b", "#16a34a", "#a855f7"])
            else:
                ax.text(0.5, 0.5, "暂无数据", ha="center", va="center")
                ax.axis("off")
            self.type_card.draw()

        # ---- 时长分布
        ax = self.duration_card.clear()
        if ax is not None:
            data = self.stats.duration_distribution()
            labels = list(data.keys())
            values = list(data.values())
            ax.barh(labels, values, color="#7c3aed", alpha=0.85)
            ax.set_xlabel("车次")
            ax.grid(axis="x", linestyle="--", alpha=0.3)
            self.duration_card.draw()

    # ================================================================
    def export_report(self) -> None:
        try:
            path = export_summary_report(self.db, days=self.days_combo.currentData() or 7)
        except Exception as exc:
            show_error(self, f"导出失败：{exc}")
            return
        show_info(self, f"运营报表已导出到：\n{path}", "导出成功")
