"""登录认证与权限控制。"""
from __future__ import annotations

from typing import Optional, Tuple

from ..config import ROLE_ADMIN
from ..dao import UserDAO
from ..database import Database
from ..models import User
from ..security import verify_password


class AuthError(Exception):
    pass


class AuthService:
    """负责账号密码校验与当前登录用户状态。"""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db
        self.current_user: Optional[User] = None

    # ------------------------------------------------------------ 登录
    def login(self, username: str, password: str) -> User:
        username = (username or "").strip()
        if not username or not password:
            raise AuthError("请输入账号和密码")
        row = UserDAO.get_raw(username, self.db)
        if row is None:
            raise AuthError("账号不存在")
        if not int(row["enabled"]):
            raise AuthError("该账号已被停用，请联系管理员")
        if not verify_password(password, row["salt"], row["password_hash"]):
            raise AuthError("密码错误，请重新输入")
        user = User.from_row(row)
        UserDAO.touch_login(user.id, self.db)
        if self.db:
            self.db.log("登录", f"用户 {username} 登录系统", username)
        self.current_user = user
        return user

    def logout(self) -> None:
        self.current_user = None

    # ------------------------------------------------------------ 权限
    @property
    def is_admin(self) -> bool:
        return bool(self.current_user and self.current_user.role == ROLE_ADMIN)

    def require_admin(self) -> None:
        if not self.is_admin:
            raise AuthError("该操作需要管理员权限，请使用管理员账号登录")

    def check(self, admin_only: bool) -> Tuple[bool, str]:
        """返回 (是否允许, 提示信息)，供界面直接使用。"""
        if admin_only and not self.is_admin:
            return False, "该操作需要管理员权限"
        return True, ""
