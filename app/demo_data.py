"""生成演示数据：用于课堂演示与统计图表展示。"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .dao import BlacklistDAO, MemberDAO, RecordDAO, SpaceDAO, VehicleDAO
from .database import Database, get_db
from .recognition.plate_utils import normalize_plate
from .utils import fmt_dt

PROVINCES = "京津冀沪粤苏浙川鲁豫鄂湘闽皖"
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
DEMO_MODELS = ["大众朗逸", "丰田卡罗拉", "本田雅阁", "比亚迪汉", "特斯拉 Model 3",
               "五菱宏光", "奥迪 A6L", "别克君威", "吉利星越", "长安 CS75"]
OWNERS = ["张伟", "王芳", "李强", "刘敏", "陈杰", "杨洋", "赵磊", "周静", "吴涛", "郑爽"]


def random_plate(new_energy: bool = False) -> str:
    head = random.choice(PROVINCES)
    letter = random.choice(LETTERS)
    digits = "".join(random.choice("0123456789") for _ in range(5))
    if new_energy:
        return f"{head}{letter}D{digits}"
    return f"{head}{letter}{digits}"


def generate_demo_data(db: Database | None = None, *, days: int = 20,
                       per_day: int = 8, seed: int = 2026) -> str:
    """生成最近 N 天的停车记录、车辆档案、会员与黑名单。

    返回一段可直接展示给用户的说明文本。
    """
    conn = db or get_db()
    random.seed(seed)
    now = datetime.now().replace(microsecond=0)

    # ---- 会员
    members = 0
    for _ in range(6):
        plate = random_plate()
        start = (now - timedelta(days=random.randint(30, 120))).date()
        end = start + timedelta(days=random.choice([180, 365]))
        MemberDAO.save(plate, name=random.choice(OWNERS), phone=f"13{random.randint(100000000, 999999999)}",
                       start_date=start.strftime("%Y-%m-%d"), end_date=end.strftime("%Y-%m-%d"),
                       level=random.choice(["普通会员", "银卡会员", "金卡会员", "VIP会员"]),
                       discount=random.choice([0.9, 0.85, 0.8, 0.7]), db=conn)
        members += 1

    # ---- 黑名单
    blacklist_plates = []
    for _ in range(3):
        plate = random_plate()
        BlacklistDAO.add(plate, reason=random.choice(["多次逃费", "恶意占位", "损坏道闸设备"]),
                         level="warning", created_by="admin", db=conn)
        blacklist_plates.append(plate)

    # ---- 车辆档案
    for _ in range(25):
        plate = random_plate(new_energy=random.random() < 0.25)
        VehicleDAO.upsert(plate, vehicle_type="new_energy" if len(plate) == 8 else "small",
                          owner_name=random.choice(OWNERS),
                          owner_phone=f"13{random.randint(100000000, 999999999)}",
                          brand=random.choice(DEMO_MODELS), db=conn)

    # ---- 历史停车记录
    total_records = 0
    total_fee = 0.0
    for day_offset in range(days, 0, -1):
        day = now - timedelta(days=day_offset)
        for _ in range(random.randint(max(1, per_day - 4), per_day + 4)):
            plate = random_plate(new_energy=random.random() < 0.2)
            entry = day.replace(hour=random.randint(6, 21), minute=random.randint(0, 59),
                                second=random.randint(0, 59))
            minutes = random.choice([15, 35, 50, 75, 110, 150, 200, 320, 480, 900])
            exit_time = entry + timedelta(minutes=minutes)
            if exit_time > now:
                exit_time = now
                minutes = max(1, int((exit_time - entry).total_seconds() // 60))
            vehicle_type = "new_energy" if len(plate) == 8 else (
                "large" if random.random() < 0.15 else "small")
            space = SpaceDAO.list_all(db=conn)
            space_code = random.choice(space).code if space else None
            fee_rate = 2.0 if vehicle_type != "large" else 4.0
            hours = max(1, -(-minutes // 60))
            fee = hours * fee_rate
            record_id = RecordDAO.create_entry(
                plate, vehicle_type=vehicle_type, space_code=space_code,
                entry_time=fmt_dt(entry), operator=random.choice(["admin", "operator"]),
                is_member=random.random() < 0.25, db=conn)
            RecordDAO.close(record_id, exit_time=fmt_dt(exit_time), minutes=minutes,
                            fee=round(fee, 2), operator=random.choice(["admin", "operator"]),
                            db=conn)
            total_records += 1
            total_fee += fee

    # ---- 当前在场车辆（占用车位）
    in_park = 0
    for _ in range(random.randint(3, 6)):
        plate = random_plate()
        entry = now - timedelta(minutes=random.randint(20, 400))
        space = SpaceDAO.allocate_free(plate, conn)
        vehicle_type = "new_energy" if len(plate) == 8 else "small"
        RecordDAO.create_entry(plate, vehicle_type=vehicle_type,
                               space_code=space.code if space else None,
                               entry_time=fmt_dt(entry), operator="operator", db=conn)
        in_park += 1

    conn.log("生成演示数据", f"{total_records} 条历史记录", "admin")
    return (f"演示数据生成完成：\n\n"
            f"· 历史停车记录：{total_records} 条（最近 {days} 天），累计收入 ￥{total_fee:.2f}\n"
            f"· 当前在场车辆：{in_park} 辆\n"
            f"· 会员：{members} 位\n"
            f"· 黑名单：{len(blacklist_plates)} 辆\n"
            f"· 车辆档案：25 条")
