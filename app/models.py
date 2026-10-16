"""领域实体（dataclass），用于在界面与业务层之间传递数据。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .config import RECORD_IN, SPACE_FREE
from .utils import to_float, to_int, truthy


@dataclass
class User:
    id: Optional[int] = None
    username: str = ""
    real_name: str = ""
    role: str = "operator"
    phone: str = ""
    enabled: bool = True
    created_at: str = ""
    last_login: Optional[str] = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def role_label(self) -> str:
        from .config import ROLE_LABELS

        return ROLE_LABELS.get(self.role, self.role)

    @classmethod
    def from_row(cls, row: Any) -> "User":
        return cls(
            id=row["id"], username=row["username"], real_name=row["real_name"] or "",
            role=row["role"], phone=row["phone"] or "", enabled=truthy(row["enabled"], True),
            created_at=row["created_at"] or "", last_login=row["last_login"],
        )


@dataclass
class ParkingSpace:
    id: Optional[int] = None
    code: str = ""
    zone: str = "A"
    space_type: str = "standard"
    status: str = SPACE_FREE
    current_plate: Optional[str] = None
    note: str = ""

    @property
    def status_label(self) -> str:
        from .config import SPACE_STATUS_LABELS

        return SPACE_STATUS_LABELS.get(self.status, self.status)

    @classmethod
    def from_row(cls, row: Any) -> "ParkingSpace":
        return cls(
            id=row["id"], code=row["code"], zone=row["zone"], space_type=row["space_type"],
            status=row["status"], current_plate=row["current_plate"], note=row["note"] or "",
        )


@dataclass
class ParkingRecord:
    id: Optional[int] = None
    plate_no: str = ""
    vehicle_type: str = "small"
    space_code: Optional[str] = None
    entry_time: str = ""
    exit_time: Optional[str] = None
    duration_minutes: Optional[int] = None
    fee: float = 0.0
    status: str = RECORD_IN
    entry_operator: str = ""
    exit_operator: str = ""
    entry_image: Optional[str] = None
    exit_image: Optional[str] = None
    is_member: bool = False
    remark: str = ""

    @property
    def vehicle_type_label(self) -> str:
        from .config import VEHICLE_TYPES

        return VEHICLE_TYPES.get(self.vehicle_type, self.vehicle_type)

    @property
    def status_label(self) -> str:
        from .config import RECORD_STATUS_LABELS

        return RECORD_STATUS_LABELS.get(self.status, self.status)

    @classmethod
    def from_row(cls, row: Any) -> "ParkingRecord":
        return cls(
            id=row["id"], plate_no=row["plate_no"], vehicle_type=row["vehicle_type"],
            space_code=row["space_code"], entry_time=row["entry_time"], exit_time=row["exit_time"],
            duration_minutes=row["duration_minutes"], fee=to_float(row["fee"]),
            status=row["status"], entry_operator=row["entry_operator"] or "",
            exit_operator=row["exit_operator"] or "", entry_image=row["entry_image"],
            exit_image=row["exit_image"], is_member=truthy(row["is_member"]),
            remark=row["remark"] or "",
        )


@dataclass
class BlacklistEntry:
    id: Optional[int] = None
    plate_no: str = ""
    reason: str = ""
    level: str = "warning"
    created_by: str = ""
    created_at: str = ""

    @classmethod
    def from_row(cls, row: Any) -> "BlacklistEntry":
        return cls(
            id=row["id"], plate_no=row["plate_no"], reason=row["reason"] or "",
            level=row["level"], created_by=row["created_by"] or "", created_at=row["created_at"] or "",
        )


@dataclass
class Member:
    id: Optional[int] = None
    plate_no: str = ""
    name: str = ""
    phone: str = ""
    level: str = "普通会员"
    start_date: str = ""
    end_date: str = ""
    discount: float = 0.8
    created_at: str = ""

    def is_active(self, on_date: Optional[str] = None) -> bool:
        from .utils import today_str

        day = (on_date or today_str())[:10]
        return self.start_date[:10] <= day <= self.end_date[:10]

    @property
    def status_label(self) -> str:
        return "有效" if self.is_active() else "已过期"

    @classmethod
    def from_row(cls, row: Any) -> "Member":
        return cls(
            id=row["id"], plate_no=row["plate_no"], name=row["name"] or "",
            phone=row["phone"] or "", level=row["level"] or "普通会员",
            start_date=row["start_date"] or "", end_date=row["end_date"] or "",
            discount=to_float(row["discount"], 0.8), created_at=row["created_at"] or "",
        )


@dataclass
class BillingResult:
    """一次出场计费的结果明细。"""

    minutes: int = 0
    billed_hours: int = 0
    rate: float = 0.0
    amount: float = 0.0            # 折后应付
    original_amount: float = 0.0   # 折前金额
    discount: float = 1.0
    free_minutes: int = 0
    is_member: bool = False
    detail: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def duration_text(self) -> str:
        from .utils import human_duration

        return human_duration(self.minutes)
