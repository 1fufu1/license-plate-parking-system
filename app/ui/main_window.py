"""主窗口：侧边导航 + 顶栏 + 功能页 + 状态栏。"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QAction, QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QStackedWidget, QStatusBar,
    QVBoxLayout, QWidget,
)

from ..config import APP_NAME, APP_VERSION
from ..dao import MemberDAO, RecordDAO, SpaceDAO
from ..recognition.plate_utils import is_valid_plate, normalize_plate
from ..recognition.factory import get_engine
from ..utils import human_duration, money, now_str
from .pages.blacklist_page import BlacklistPage
from .pages.dashboard_page import DashboardPage
from .pages.inout_page import InOutPage
from .pages.member_page import MemberPage
from .pages.recognition_page import RecognitionPage
from .pages.records_page import RecordsPage
from .pages.settings_page import SettingsPage
from .pages.space_page import SpacePage
from .pages.statistics_page import StatisticsPage
from .pages.user_page import UserPage
from .widgets import show_info, show_warning

# (key, 图标, 名称, 页面类, 是否仅管理员, 分组)
PAGE_SPECS: List[Tuple[str, str, str, type, bool, str]] = [
    ("dashboard", "🏠", "工作台", DashboardPage, False, "总览"),
    ("recognition", "🔍", "车牌识别", RecognitionPage, False, "业务办理"),
    ("inout", "🚗", "车辆进出", InOutPage, False, "业务办理"),
    ("records", "📋", "停车记录", RecordsPage, False, "数据管理"),
    ("space", "🅿", "车位管理", SpacePage, False, "数据管理"),
    ("blacklist", "⛔", "黑名单", BlacklistPage, False, "数据管理"),
    ("member", "💳", "会员管理", MemberPage, False, "数据管理"),
    ("statistics", "📊", "统计报表", StatisticsPage, False, "数据管理"),
    ("users", "👤", "用户权限", UserPage, True, "系统"),
    ("settings", "⚙", "系统设置", SettingsPage, True, "系统"),
]

USAGE_TEXT = """一、登录
默认管理员 admin / admin123，普通操作员 operator / 123456。

二、工作台
一屏查看在场车辆、今日进出场、今日收入、车位占用率与最近记录，
右侧「快捷操作」可直达各功能页；顶栏搜索框输入车牌可快速查询车辆状态。

三、车牌识别
1. 图片识别：点击「打开图片」选择车辆照片，系统自动定位并识别车牌号；
2. 摄像头识别：切换到「摄像头实时识别」，选择摄像头后点击「开始识别」；
3. 右侧会显示识别结果、置信度、耗时与候选车牌；未识别到时会给出提示；
4. 识别结果可人工修正，然后直接点击「确认入场」或「确认出场」。

四、车辆进出
· 入场：识别车牌 → 分配空闲车位 → 记录入场时间；车位已满会提示「停车场已满，禁止入场」；
· 出场：识别车牌 → 调取入场记录 → 按「不满 1 小时按 1 小时」计算时长与费用 → 生成出场记录；
· 黑名单车辆入场会弹窗预警，管理员核实后可手工放行。

五、计费规则
小型车 2 元/小时，大型车 4 元/小时，新能源车 2 元/小时；会员按折扣计价。
费率、免费时长、封顶金额与会员折扣都可在「系统设置」中修改。

六、数据查询
「停车记录」页支持按车牌、时间段、状态与车型组合查询，可导出 Excel/CSV；
管理员还可以修改与删除记录。

七、其它
「车位管理」可查看车位平面图、停用/启用与重建车位；
「统计报表」提供收入趋势、车流、车型与时长分布图，可导出运营报表。"""


class MainWindow(QMainWindow):
    def __init__(self, context) -> None:
        super().__init__()
        self.context = context
        self.db = context.db
        self.auth = context.auth
        self.parking = context.parking
        self.stats = context.stats
        self.relogin_requested = False
        self.pages: Dict[str, QWidget] = {}

        user = context.user
        self.setWindowTitle(
            f"{APP_NAME}  v{APP_VERSION}  -  {user.real_name or user.username}"
            f"（{user.role_label}）")
        # 按屏幕可用区域自适应：高 DPI 缩放（如 200%）后逻辑分辨率可能只有
        # 1280×720，若写死 1220×760 会使窗口比屏幕还大，逼布局压缩子控件。
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        max_w = avail.width() if avail else 1460
        max_h = avail.height() if avail else 920
        self.resize(min(1460, max_w), min(920, max_h))
        self.setMinimumSize(min(1220, max_w), min(760, max_h))
        self._build_menu()
        self._build_body()
        self._build_status()
        self.reload_engine_from_settings()
        self.switch_page("dashboard")

        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick)
        self._clock.start(1000)
        self._tick()

    # ================================================================ 菜单
    def _build_menu(self) -> None:
        menubar = self.menuBar()
        system = menubar.addMenu("系统(&S)")

        home = QAction("回到工作台", self)
        home.setShortcut("Ctrl+H")
        home.triggered.connect(lambda: self.switch_page("dashboard"))
        system.addAction(home)

        switch = QAction("切换账号", self)
        switch.triggered.connect(self.switch_account)
        system.addAction(switch)

        refresh = QAction("刷新当前页面", self)
        refresh.setShortcut("F5")
        refresh.triggered.connect(self.notify_data_changed)
        system.addAction(refresh)

        system.addSeparator()
        quit_action = QAction("退出系统", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        system.addAction(quit_action)

        help_menu = menubar.addMenu("帮助(&H)")
        usage = QAction("使用说明", self)
        usage.triggered.connect(self.show_usage)
        help_menu.addAction(usage)
        about = QAction("关于", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    # ================================================================ 主体
    def _build_body(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget()
        layout.addWidget(self._build_sidebar())

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self._build_topbar())

        # 功能页放进滚动区：窗口可用高度不足时只出现滚动条，
        # 不会再把输入框等控件压扁（文字被裁切成横条）。
        self.page_scroll = QScrollArea()
        self.page_scroll.setObjectName("PageScroll")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.NoFrame)
        self.page_scroll.setWidget(self.stack)
        right_layout.addWidget(self.page_scroll, 1)
        layout.addWidget(right, 1)
        self.setCentralWidget(root)

    # ---------------------------------------------------------------- 侧边栏
    def _build_sidebar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("Sidebar")
        bar.setFixedWidth(216)
        bar.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        from ..config import RESOURCE_DIR
        from PyQt5.QtGui import QPixmap

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(20, 20, 16, 2)
        logo_row.setSpacing(12)
        pix = QPixmap(str(RESOURCE_DIR / "logo.png"))
        if not pix.isNull():
            icon = QLabel()
            icon.setPixmap(pix.scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            icon.setFixedSize(34, 34)
            logo_row.addWidget(icon)
        logo_col = QVBoxLayout()
        logo_col.setSpacing(0)
        logo = QLabel("智慧停车场")
        logo.setObjectName("Logo")
        logo.setStyleSheet("padding:0;")
        logo_col.addWidget(logo)
        sub = QLabel(f"{APP_NAME}")
        sub.setObjectName("LogoSub")
        sub.setStyleSheet("padding:0;")
        logo_col.addWidget(sub)
        logo_row.addLayout(logo_col)
        logo_row.addStretch(1)
        layout.addLayout(logo_row)
        layout.addSpacing(12)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        is_admin = self.context.is_admin
        self.nav_buttons: Dict[str, QPushButton] = {}
        current_group = ""
        for key, icon, label, page_class, admin_only, group in PAGE_SPECS:
            if admin_only and not is_admin:
                continue
            if group != current_group:
                current_group = group
                group_label = QLabel(group)
                group_label.setObjectName("NavGroup")
                layout.addWidget(group_label)
            button = QPushButton(f"{icon}   {label}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, k=key: self.switch_page(k))
            layout.addWidget(button)
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            page = page_class(self)
            self.pages[key] = page
            self.stack.addWidget(page)

        layout.addStretch(1)
        layout.addWidget(self._build_user_card())
        logout = QPushButton("⏻   退出登录")
        logout.setObjectName("NavButton")
        logout.setCursor(Qt.PointingHandCursor)
        logout.clicked.connect(self.switch_account)
        layout.addWidget(logout)
        layout.addSpacing(12)
        return bar

    def _build_user_card(self) -> QWidget:
        user = self.context.user
        name = user.real_name or user.username
        card = QWidget()
        card.setObjectName("UserCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        avatar = QLabel(name[:1])
        avatar.setObjectName("Avatar")
        avatar.setFixedSize(36, 36)
        avatar.setAlignment(Qt.AlignCenter)
        layout.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(1)
        name_label = QLabel(name)
        name_label.setObjectName("UserName")
        info.addWidget(name_label)
        role_label = QLabel(f"{user.role_label} · {user.username}")
        role_label.setObjectName("UserRole")
        info.addWidget(role_label)
        layout.addLayout(info)
        layout.addStretch(1)
        return card

    # ---------------------------------------------------------------- 顶栏
    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        bar.setFixedHeight(58)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(22, 8, 22, 8)
        layout.setSpacing(14)

        self.breadcrumb = QLabel("首页 / 工作台")
        self.breadcrumb.setObjectName("Breadcrumb")
        layout.addWidget(self.breadcrumb)
        layout.addStretch(1)

        self.top_info = QLabel("")
        self.top_info.setObjectName("Hint")
        layout.addWidget(self.top_info)

        self.quick_search = QLineEdit()
        self.quick_search.setObjectName("QuickSearch")
        self.quick_search.setPlaceholderText("🔍  输入车牌快速查询…")
        self.quick_search.setClearButtonEnabled(True)
        self.quick_search.setToolTip("输入完整或部分车牌后按回车，可查询该车状态并跳转到停车记录")
        self.quick_search.returnPressed.connect(self.quick_lookup)
        layout.addWidget(self.quick_search)
        return bar

    def _build_status(self) -> None:
        status = QStatusBar()
        self.setStatusBar(status)
        self.status_space = QLabel("车位：-")
        self.status_inpark = QLabel("在场：-")
        self.status_engine = QLabel("识别引擎：-")
        self.status_time = QLabel("")
        for widget in (self.status_space, self.status_inpark, self.status_engine):
            widget.setStyleSheet("padding:0 12px;color:#7c8899;")
            status.addPermanentWidget(widget)
        self.status_time.setStyleSheet("padding:0 12px;color:#7c8899;")
        status.addPermanentWidget(self.status_time)
        status.showMessage("就绪")

    # ================================================================ 行为
    def _tick(self) -> None:
        self.status_time.setText(now_str())
        self.refresh_status()

    def refresh_status(self) -> None:
        counts = SpaceDAO.counts(self.db)
        summary = self.stats.summary()
        self.status_space.setText(f"车位：空闲 {counts['free']} / 共 {counts['total']}")
        self.status_inpark.setText(f"在场：{summary['in_park']} 辆")
        engine = self.context.engine
        self.status_engine.setText(f"识别引擎：{engine.display_name if engine else '-'}")
        self.top_info.setText(
            f"今日入场 {summary['today_in']} 车次　|　今日出场 {summary['today_out']} 车次　|　"
            f"今日收入 {money(summary['today_revenue'])}")

    def notify_data_changed(self) -> None:
        """任一页面改动数据后调用，刷新当前页面与状态栏。"""
        try:
            current = self.stack.currentWidget()
            if hasattr(current, "refresh"):
                current.refresh()
        except Exception:
            pass
        self.refresh_status()

    def switch_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        self.page_scroll.verticalScrollBar().setValue(0)  # 切页回到顶部
        button = self.nav_buttons.get(key)
        if button is not None:
            button.setChecked(True)
        label = getattr(page, "title", key)
        self.breadcrumb.setText(f"首页 / {label}")
        try:
            if hasattr(page, "refresh"):
                page.refresh()
        except Exception as exc:  # pragma: no cover
            self.statusBar().showMessage(f"页面刷新出错：{exc}", 5000)
        self.refresh_status()

    # ================================================================ 车牌速查
    def quick_lookup(self) -> None:
        plate = normalize_plate(self.quick_search.text())
        if not plate:
            return
        record = self.parking.plate_in_park(plate)
        member = MemberDAO.get_active(plate, self.db)
        blacklist = self.parking.check_blacklist(plate)
        history = RecordDAO.list_records(plate=plate, db=self.db, limit=5)

        lines = [f"车牌号：{plate}"]
        if record:
            preview = self.parking.preview_fee(plate)
            lines.append(f"状态：🟢 当前在场")
            lines.append(f"车位：{record.space_code or '未分配'}")
            lines.append(f"入场时间：{record.entry_time}")
            if preview:
                lines.append(f"已停时长：{preview.duration_text}，预估费用 {money(preview.amount)}")
        else:
            lines.append("状态：⚪ 不在场内")
        lines.append(f"会员：{'是（' + member.level + '，' + f'{member.discount * 10:.1f} 折' + '）' if member else '否'}")
        if blacklist:
            lines.append(f"⚠ 黑名单：{blacklist}")
        if history:
            lines.append("")
            lines.append(f"最近 {len(history)} 条记录：")
            for rec in history:
                when = rec.exit_time or "在场"
                lines.append(f"　{rec.entry_time} → {when}　{rec.space_code or '-'}　"
                             f"{'￥%.2f' % rec.fee if rec.exit_time else '-'}")
        show_info(self, "\n".join(lines), "车辆速查")

        # 同时把车牌带到停车记录页并查询，方便看完整历史
        records_page = self.pages.get("records")
        if records_page is not None and hasattr(records_page, "search_plate"):
            records_page.search_plate(plate)
            self.switch_page("records")

    def show_usage(self) -> None:
        show_info(self, USAGE_TEXT, "使用说明")

    def show_about(self) -> None:
        show_info(self,
                  f"{APP_NAME}\n版本：{APP_VERSION}\n\n"
                  "技术栈：Python 3 + PyQt5 + OpenCV + SQLite\n"
                  "识别的车牌引擎：HyperLPR3 / OpenCV 传统视觉 / 演示引擎\n\n"
                  "《企业项目实训》课程作业", "关于")

    def reload_engine_from_settings(self) -> None:
        key = self.db.get_setting("recognize_engine", "auto")
        threshold = self.db.get_float("confidence_threshold", 0.6)
        self.context.engine = get_engine(key, threshold)
        page = self.pages.get("recognition")
        if page is not None and hasattr(page, "_sync_engine"):
            index = page.engine_combo.findData(key) if hasattr(page, "engine_combo") else -1
            if index >= 0:
                page.engine_combo.blockSignals(True)
                page.engine_combo.setCurrentIndex(index)
                page.engine_combo.blockSignals(False)
            page._sync_engine()
        self.refresh_status()

    # ================================================================ 账号
    def switch_account(self) -> None:
        self.relogin_requested = True
        self.close()

    def closeEvent(self, event):  # noqa: N802
        page = self.pages.get("recognition")
        if page is not None and hasattr(page, "close_camera"):
            try:
                page.close_camera()
            except Exception:
                pass
        super().closeEvent(event)
