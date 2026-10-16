"""登录窗口。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from ..config import APP_NAME, APP_VERSION, RESOURCE_DIR
from ..services.auth import AuthError
from .widgets import show_error, show_info


def _logo_pixmap(size: int) -> QPixmap:
    path = RESOURCE_DIR / "logo.png"
    pix = QPixmap(str(path))
    if pix.isNull():
        return QPixmap()
    return pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class LoginDialog(QDialog):
    """账号密码登录，成功后被主窗口 accept。"""

    MAX_ATTEMPTS = 5

    def __init__(self, context, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.context = context
        self.attempts = 0
        self.setWindowTitle(f"登录 - {APP_NAME}")
        self.setObjectName("LoginDialog")
        self.setFixedSize(432, 540)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build()

    # ------------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ------- 品牌横幅 -------
        banner = QWidget()
        banner.setObjectName("LoginBanner")
        banner.setAttribute(Qt.WA_StyledBackground, True)
        banner.setFixedHeight(168)
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(24, 22, 24, 22)
        banner_layout.setSpacing(8)

        logo_row = QHBoxLayout()
        logo_row.setSpacing(14)
        pix = _logo_pixmap(64)
        if not pix.isNull():
            icon = QLabel()
            icon.setPixmap(pix)
            icon.setFixedSize(64, 64)
            logo_row.addWidget(icon)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel("车牌识别与停车场管理系统")
        title.setObjectName("BannerTitle")
        text_col.addWidget(title)
        subtitle = QLabel("智能车牌识别 · 一站式停车运营管理")
        subtitle.setObjectName("BannerSub")
        text_col.addWidget(subtitle)
        logo_row.addLayout(text_col)
        logo_row.addStretch(1)
        banner_layout.addLayout(logo_row)
        banner_layout.addStretch(1)
        version = QLabel(f"Parking Management System  ·  v{APP_VERSION}")
        version.setObjectName("BannerVersion")
        banner_layout.addWidget(version)
        root.addWidget(banner)

        # ------- 表单卡片 -------
        body = QVBoxLayout()
        body.setContentsMargins(26, 22, 26, 16)
        body.setSpacing(0)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        form = QVBoxLayout(card)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(9)

        form.addWidget(self._field_label("账号"))
        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("请输入账号")
        self.username_edit.setMinimumHeight(40)
        self.username_edit.setText("admin")
        form.addWidget(self.username_edit)

        form.addWidget(self._field_label("密码"))
        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("请输入密码")
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setMinimumHeight(40)
        self.password_edit.setText("admin123")
        form.addWidget(self.password_edit)

        row = QHBoxLayout()
        self.show_password = QCheckBox("显示密码")
        self.show_password.stateChanged.connect(self._toggle_password)
        row.addWidget(self.show_password)
        row.addStretch(1)
        tip = QPushButton("默认账号")
        tip.setObjectName("Link")
        tip.setCursor(Qt.PointingHandCursor)
        tip.clicked.connect(self._show_default_accounts)
        row.addWidget(tip)
        form.addLayout(row)

        self.login_button = QPushButton("登  录")
        self.login_button.setObjectName("Primary")
        self.login_button.setMinimumHeight(42)
        self.login_button.setCursor(Qt.PointingHandCursor)
        self.login_button.clicked.connect(self.do_login)
        form.addWidget(self.login_button)

        self.message = QLabel("")
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setObjectName("StatusError")
        self.message.setMinimumHeight(20)
        form.addWidget(self.message)

        body.addWidget(card)
        body.addStretch(1)

        footer = QLabel("企业项目实训 · 车牌识别与停车场管理系统")
        footer.setAlignment(Qt.AlignCenter)
        footer.setObjectName("PageSubtitle")
        body.addWidget(footer)
        root.addLayout(body, 1)

        self.password_edit.returnPressed.connect(self.do_login)
        self.username_edit.returnPressed.connect(lambda: self.password_edit.setFocus())
        QTimer.singleShot(80, self.password_edit.setFocus)

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        return label

    # ------------------------------------------------------------
    def _toggle_password(self, state: int) -> None:
        self.password_edit.setEchoMode(QLineEdit.Normal if state else QLineEdit.Password)

    def _show_default_accounts(self) -> None:
        show_info(self,
                  "默认账号：\n\n"
                  "管理员：admin / admin123（拥有全部权限）\n"
                  "操作员：operator / 123456（不能删除、修改记录与用户）\n\n"
                  "首次运行可用 init_db.py 重置数据。",
                  "默认账号")

    # ------------------------------------------------------------
    def do_login(self) -> None:
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        try:
            user = self.context.auth.login(username, password)
        except AuthError as exc:
            self.attempts += 1
            self.message.setText(str(exc))
            self.password_edit.selectAll()
            self.password_edit.setFocus()
            if self.attempts >= self.MAX_ATTEMPTS:
                show_error(self, "连续登录失败次数过多，程序将退出")
                self.reject()
            return
        except Exception as exc:  # pragma: no cover
            show_error(self, f"登录失败：{exc}")
            return

        self.context.operator_name = user.real_name or user.username
        self.accept()
