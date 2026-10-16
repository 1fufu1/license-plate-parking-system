"""停车计费规则。

默认规则（可通过系统参数调整）：

* 小型车 2 元/小时，大型车 4 元/小时，新能源车 2 元/小时；
* 停车时长 = 出场时间 - 入场时间；
* **不满 1 小时按 1 小时计费**（即向上取整）；
* 会员按等级折扣计价；
* 可选的免费时长与 24 小时封顶。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Optional

from ..config import VEHICLE_NEW_ENERGY, VEHICLE_SMALL, VEHICLE_TYPES
from ..database import Database, get_db
from ..models import BillingResult
from ..utils import minutes_between, parse_dt


@dataclass
class BillingRule:
    rates: Dict[str, float] = field(default_factory=lambda: {
        VEHICLE_SMALL: 2.0, "large": 4.0, VEHICLE_NEW_ENERGY: 2.0})
    free_minutes: int = 0
    daily_caps: Dict[str, float] = field(default_factory=dict)
    member_discount: float = 1.0

    @classmethod
    def from_db(cls, db: Optional[Database] = None) -> "BillingRule":
        conn = db or get_db()
        rates = {
            VEHICLE_SMALL: conn.get_float("rate_small", 2.0),
            "large": conn.get_float("rate_large", 4.0),
            VEHICLE_NEW_ENERGY: conn.get_float("rate_new_energy", 2.0),
        }
        caps = {
            VEHICLE_SMALL: conn.get_float("daily_cap_small", 0.0),
            "large": conn.get_float("daily_cap_large", 0.0),
            VEHICLE_NEW_ENERGY: conn.get_float("daily_cap_new_energy", 0.0),
        }
        return cls(
            rates=rates,
            free_minutes=conn.get_int("free_minutes", 0),
            daily_caps=caps,
            member_discount=conn.get_float("member_discount", 1.0),
        )

    def rate_of(self, vehicle_type: str) -> float:
        return float(self.rates.get(vehicle_type, self.rates.get(VEHICLE_SMALL, 2.0)))

    def cap_of(self, vehicle_type: str) -> float:
        return float(self.daily_caps.get(vehicle_type, 0.0) or 0.0)


def ceil_hours(minutes: int) -> int:
    """不满 1 小时按 1 小时计：向上取整。0 分钟计 0 小时。"""
    if minutes <= 0:
        return 0
    return int(math.ceil(minutes / 60.0))


def compute_fee(entry_time: str, exit_time: str, vehicle_type: str = VEHICLE_SMALL, *,
                rule: Optional[BillingRule] = None, is_member: bool = False,
                member_discount: Optional[float] = None,
                db: Optional[Database] = None) -> BillingResult:
    """计算停车费用。"""
    rule = rule or BillingRule.from_db(db)
    minutes = minutes_between(entry_time, exit_time)
    rate = rule.rate_of(vehicle_type)
    result = BillingResult(
        minutes=minutes, rate=rate, free_minutes=rule.free_minutes, is_member=is_member,
    )

    if minutes <= 0:
        result.detail = "入场时间晚于出场时间或时长为 0，未产生费用"
        return result

    if minutes <= rule.free_minutes:
        result.billed_hours = 0
        result.detail = f"停车 {minutes} 分钟，未超过免费时长 {rule.free_minutes} 分钟，免费"
        return result

    hours = ceil_hours(minutes)
    original = hours * rate
    detail_parts = [f"停车 {minutes} 分钟，不满 1 小时按 1 小时计，计 {hours} 小时",
                    f"{hours} 小时 × ￥{rate:.2f}/小时 = ￥{original:.2f}"]

    cap = rule.cap_of(vehicle_type)
    if cap > 0:
        days = max(1, int(math.ceil(minutes / (60 * 24.0))))
        capped = days * cap
        if original > capped:
            detail_parts.append(f"按 24 小时封顶 ￥{cap:.2f} × {days} 天 = ￥{capped:.2f}")
            original = capped

    discount = 1.0
    if is_member:
        discount = float(member_discount if member_discount is not None else rule.member_discount)
        discount = min(max(discount, 0.0), 1.0)
        if discount < 1.0:
            detail_parts.append(f"会员折扣 {discount * 10:.1f} 折")

    amount = round(original * discount, 2)
    result.billed_hours = hours
    result.original_amount = round(original, 2)
    result.discount = discount
    result.amount = amount
    if discount < 1.0:
        detail_parts.append(f"实收 ￥{amount:.2f}")
    result.detail = "，".join(detail_parts)
    return result


def estimate_fee(entry_time: str, vehicle_type: str = VEHICLE_SMALL,
                 until: Optional[str] = None, **kwargs) -> BillingResult:
    """预估费用（用于出场前的实时预估），until 为空表示当前时刻。"""
    from ..utils import now_str

    return compute_fee(entry_time, until or now_str(), vehicle_type, **kwargs)
