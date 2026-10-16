"""通用小工具：时间格式化、路径、校验。"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Optional

from .config import DATE_FMT, DATETIME_FMT


def now() -> _dt.datetime:
    return _dt.datetime.now().replace(microsecond=0)


def now_str() -> str:
    return now().strftime(DATETIME_FMT)


def today_str() -> str:
    return now().strftime(DATE_FMT)


def fmt_dt(value: Optional[_dt.datetime]) -> Optional[str]:
    return value.strftime(DATETIME_FMT) if value else None


def parse_dt(text: Optional[str]) -> Optional[_dt.datetime]:
    """解析数据库中的时间字符串，兼容多种写法。"""
    if not text:
        return None
    if isinstance(text, _dt.datetime):
        return text
    text = str(text).strip()
    for fmt in (DATETIME_FMT, "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", DATE_FMT):
        try:
            return _dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return _dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def minutes_between(start: Optional[str], end: Optional[str]) -> int:
    """两个时间字符串之间的分钟数（向上取整，至少 0）。"""
    a, b = parse_dt(start), parse_dt(end)
    if not a or not b:
        return 0
    seconds = (b - a).total_seconds()
    if seconds <= 0:
        return 0
    return int(math.ceil(seconds / 60.0))


def human_duration(minutes: int) -> str:
    """分钟 -> 「2小时15分钟」。"""
    minutes = max(0, int(minutes))
    if minutes < 60:
        return f"{minutes}分钟"
    days, rest = divmod(minutes, 60 * 24)
    hours, mins = divmod(rest, 60)
    parts = []
    if days:
        parts.append(f"{days}天")
    if hours:
        parts.append(f"{hours}小时")
    if mins:
        parts.append(f"{mins}分钟")
    return "".join(parts) or "0分钟"


def money(value: float) -> str:
    return f"￥{value:.2f}"


def to_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def to_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def truthy(value, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on", "y")
