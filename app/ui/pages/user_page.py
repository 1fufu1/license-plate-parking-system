"""用户（账号）管理页面：仅管理员可用。"""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from ...config import ROLE_ADMIN, ROLE_LABELS, ROLE_OPERATOR
from ...dao import UserDAO
from ..widgets import (
    Card, DataTable, ask_confirm, hint, section_title, show_info, show_warning,
)


class UserPage(QWidget):
    title = "用户与权限管理"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.context = window.context
        self.users = []
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("用户与权限管理")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("区分管理员与普通操作员：操作员不能删除/修改记录、不能管理用户与车位")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        form = Card(padding=14)
        row = QHBoxLayout()
        row.addWidget(QLabel("账号"))
        self.username_edit = QLineEdit()
        self.username_edit.setMaximumWidth(130)
        row.addWidget(self.username_edit)

        row.addWidget(QLabel("姓名"))
        self.name_edit = QLineEdit()
        self.name_edit.setMaximumWidth(120)
        row.addWidget(self.name_edit)

        row.addWidget(QLabel("电话"))
        self.phone_edit = QLineEdit()
        self.phone_edit.setMaximumWidth(130)
        row.addWidget(self.phone_edit)

        row.addWidget(QLabel("角色"))
        self.role_combo = QComboBox()
        self.role_combo.addItem(ROLE_LABELS[ROLE_OPERATOR], ROLE_OPERATOR)
        self.role_combo.addItem(ROLE_LABELS[ROLE_ADMIN], ROLE_ADMIN)
        row.addWidget(self.role_combo)

        self.enabled_box = QCheckBox("启用")
        self.enabled_box.setChecked(True)
        row.addWidget(self.enabled_box)
        row.addStretch(1)
        form.add_layout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("密码"))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("新增用户必填；修改时留空表示不改")
        self.password_edit.setMaximumWidth(280)
        row2.addWidget(self.password_edit)

        add_button = QPushButton("新增用户")
        add_button.setObjectName("Primary")
        add_button.clicked.connect(self.add_user)
        row2.addWidget(add_button)

        update_button = QPushButton("保存修改")
        update_button.clicked.connect(self.update_user)
        row2.addWidget(update_button)

        reset_button = QPushButton("重置密码")
        reset_button.clicked.connect(self.reset_password)
        row2.addWidget(reset_button)

        delete_button = QPushButton("删除用户")
        delete_button.setObjectName("Danger")
        delete_button.clicked.connect(self.delete_user)
        row2.addWidget(delete_button)
        row2.addStretch(1)
        form.add_layout(row2)
        root.addWidget(form)

        card = Card()
        card.add(section_title("账号列表"))
        self.table = DataTable(["ID", "账号", "姓名", "角色", "电话", "状态", "创建时间", "最近登录"])
        self.table.itemSelectionChanged.connect(self._on_select)
        card.add(self.table)
        card.add(hint("选中一行后会自动填入上方表单；admin 账号不可删除"))
        root.addWidget(card, 1)

    # ================================================================
    def refresh(self) -> None:
        self.users = UserDAO.list_all(db=self.db)
        rows = []
        for user in self.users:
            rows.append([user.id, user.username, user.real_name or "-", user.role_label,
                         user.phone or "-", "启用" if user.enabled else "停用",
                         user.created_at, user.last_login or "-"])
        self.table.set_rows(rows)
        self.table.fit_columns([50, 110, 110, 100, 120, 70, 160, 160])

    def _on_select(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.users):
            return
        user = self.users[row]
        self.username_edit.setText(user.username)
        self.name_edit.setText(user.real_name)
        self.phone_edit.setText(user.phone)
        index = self.role_combo.findData(user.role)
        if index >= 0:
            self.role_combo.setCurrentIndex(index)
        self.enabled_box.setChecked(user.enabled)
        self.password_edit.clear()

    def _selected_user(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.users):
            show_warning(self, "请先在列表中选择一个账号")
            return None
        return self.users[row]

    # ================================================================
    def add_user(self) -> None:
        if not self.context.require_admin(self):
            return
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if not username:
            show_warning(self, "请输入账号")
            return
        if len(password) < 6:
            show_warning(self, "密码长度至少 6 位")
            return
        if UserDAO.get_raw(username, self.db):
            show_warning(self, f"账号 {username} 已存在")
            return
        UserDAO.create(username, password, self.name_edit.text().strip(),
                       self.role_combo.currentData(), self.phone_edit.text().strip(), self.db)
        self.db.log("新增用户", username, self.context.operator_name)
        self.refresh()
        show_info(self, f"账号 {username} 已创建")

    def update_user(self) -> None:
        if not self.context.require_admin(self):
            return
        user = self._selected_user()
        if not user:
            return
        if user.role == ROLE_ADMIN and self.role_combo.currentData() != ROLE_ADMIN \
                and UserDAO.count_admin(self.db) <= 1:
            show_warning(self, "系统至少需要保留一个启用状态的管理员账号")
            return
        if user.username == self.context.user.username and not self.enabled_box.isChecked():
            show_warning(self, "不能停用当前登录的账号")
            return
        UserDAO.update(user.id, real_name=self.name_edit.text().strip(),
                       role=self.role_combo.currentData(),
                       phone=self.phone_edit.text().strip(),
                       enabled=self.enabled_box.isChecked(), db=self.db)
        if self.password_edit.text():
            UserDAO.change_password(user.id, self.password_edit.text(), self.db)
        self.db.log("修改用户", user.username, self.context.operator_name)
        self.refresh()
        show_info(self, "账号信息已更新")

    def reset_password(self) -> None:
        if not self.context.require_admin(self):
            return
        user = self._selected_user()
        if not user:
            return
        password = self.password_edit.text() or "123456"
        if not ask_confirm(self, f"将 {user.username} 的密码重置为「{password}」？"):
            return
        UserDAO.change_password(user.id, password, self.db)
        self.db.log("重置密码", user.username, self.context.operator_name)
        show_info(self, f"{user.username} 的密码已重置为：{password}")

    def delete_user(self) -> None:
        if not self.context.require_admin(self):
            return
        user = self._selected_user()
        if not user:
            return
        if user.username == "admin":
            show_warning(self, "内置 admin 账号不可删除")
            return
        if user.id == (self.context.user.id if self.context.user else None):
            show_warning(self, "不能删除当前登录的账号")
            return
        if not ask_confirm(self, f"确认删除账号 {user.username} 吗？"):
            return
        UserDAO.delete(user.id, self.db)
        self.db.log("删除用户", user.username, self.context.operator_name)
        self.refresh()
        show_info(self, "账号已删除")
