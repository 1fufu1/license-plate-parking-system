"""界面运行上下文：把数据库、业务服务、当前登录用户打包传递。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..database import Database
from ..models import User
from ..recognition.base import BasePlateEngine
from ..services.auth import AuthService
from ..services.parking import ParkingService
from ..services.statistics import StatsService


@dataclass
class AppContext:
    db: Database
    auth: AuthService
    parking: ParkingService
    stats: StatsService
    engine: Optional[BasePlateEngine] = None
    operator_name: str = ""

    @classmethod
    def create(cls, db: Database) -> "AppContext":
        auth = AuthService(db)
        return cls(db=db, auth=auth, parking=ParkingService(db), stats=StatsService(db))

    @property
    def user(self) -> Optional[User]:
        return self.auth.current_user

    @property
    def is_admin(self) -> bool:
        return self.auth.is_admin

    def require_admin(self, parent=None) -> bool:
        """非管理员时弹窗提示并返回 False。"""
        if self.is_admin:
            return True
        from .widgets import show_warning

        show_warning(parent, "该功能仅管理员可用，请使用管理员账号登录")
        return False
