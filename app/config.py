"""全局配置：路径、业务常量与默认参数。

所有可调业务参数（费率、免费时长、总车位等）集中在此，
并支持通过数据库 settings 表在运行期覆盖（见 app/database.py）。
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "车牌识别与停车场管理系统"
APP_VERSION = "1.0.0"
ORG_NAME = "企业项目实训"

# ---------------------------------------------------------------- 路径
BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
RESOURCE_DIR = APP_DIR / "resources"
SAMPLE_DIR = RESOURCE_DIR / "samples"
DATA_DIR = BASE_DIR / "data"
EXPORT_DIR = BASE_DIR / "exports"
LOG_DIR = BASE_DIR / "logs"
DB_PATH = DATA_DIR / "parking.db"

for _d in (DATA_DIR, EXPORT_DIR, LOG_DIR, SAMPLE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- 枚举字典
ROLE_ADMIN = "admin"
ROLE_OPERATOR = "operator"
ROLE_LABELS = {ROLE_ADMIN: "管理员", ROLE_OPERATOR: "普通操作员"}

VEHICLE_SMALL = "small"
VEHICLE_LARGE = "large"
VEHICLE_NEW_ENERGY = "new_energy"
VEHICLE_TYPES = {
    VEHICLE_SMALL: "小型车",
    VEHICLE_LARGE: "大型车",
    VEHICLE_NEW_ENERGY: "新能源车",
}

SPACE_FREE = "free"
SPACE_OCCUPIED = "occupied"
SPACE_DISABLED = "disabled"
SPACE_STATUS_LABELS = {
    SPACE_FREE: "空闲",
    SPACE_OCCUPIED: "已占用",
    SPACE_DISABLED: "停用",
}

RECORD_IN = "in"
RECORD_OUT = "out"
RECORD_STATUS_LABELS = {RECORD_IN: "在场", RECORD_OUT: "已出场"}

# ---------------------------------------------------------------- 默认业务参数
DEFAULT_SETTINGS = {
    # 计费（元/小时）
    "rate_small": "2.0",
    "rate_large": "4.0",
    "rate_new_energy": "2.0",
    # 免费时长（分钟）：不超过该时长不计费
    "free_minutes": "0",
    # 24 小时封顶（元），0 表示不封顶
    "daily_cap_small": "0",
    "daily_cap_large": "0",
    "daily_cap_new_energy": "0",
    # 会员折扣（0~1，1 表示不打折）
    "member_discount": "0.8",
    # 车位
    "total_spaces": "60",
    "zone_count": "3",
    # 识别
    "recognize_engine": "auto",
    "recognize_interval_ms": "350",
    "confidence_threshold": "0.60",
    # 系统
    "allow_manual_entry": "1",
    "blacklist_alert": "1",
}

SETTING_LABELS = {
    "rate_small": "小型车费率(元/小时)",
    "rate_large": "大型车费率(元/小时)",
    "rate_new_energy": "新能源车费率(元/小时)",
    "free_minutes": "免费时长(分钟)",
    "daily_cap_small": "小型车24小时封顶(元,0为不封顶)",
    "daily_cap_large": "大型车24小时封顶(元,0为不封顶)",
    "daily_cap_new_energy": "新能源车24小时封顶(元,0为不封顶)",
    "member_discount": "会员折扣(0~1)",
    "total_spaces": "车位总数",
    "zone_count": "分区数量",
    "recognize_engine": "识别引擎(auto/hyperlpr/opencv/simulated)",
    "recognize_interval_ms": "摄像头识别间隔(毫秒)",
    "confidence_threshold": "置信度阈值",
    "allow_manual_entry": "允许人工录入(1/0)",
    "blacklist_alert": "黑名单弹窗预警(1/0)",
}

DATETIME_FMT = "%Y-%m-%d %H:%M:%S"
DATE_FMT = "%Y-%m-%d"


def app_icon_path() -> Path:
    """返回应用图标路径（不存在时返回空 Path）。"""
    for name in ("logo.ico", "logo.png"):
        p = RESOURCE_DIR / name
        if p.exists():
            return p
    return Path()


def is_windows() -> bool:
    return sys.platform.startswith("win")
