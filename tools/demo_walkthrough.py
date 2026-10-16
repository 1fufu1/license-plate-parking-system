# -*- coding: utf-8 -*-
"""命令行演示脚本：不需要打开界面即可看到完整业务效果。

用于课堂演示前的自检，或在没有图形环境时展示系统能力。

    python tools/demo_walkthrough.py            # 识别样例图 + 进出场 + 统计
    python tools/demo_walkthrough.py opencv     # 指定识别引擎
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import APP_NAME, APP_VERSION  # noqa: E402
from app.dao import MemberDAO, RecordDAO, SpaceDAO  # noqa: E402
from app.database import get_db  # noqa: E402
from app.imageio import imread  # noqa: E402
from app.recognition.factory import available_engines, get_engine  # noqa: E402
from app.services.parking import (  # noqa: E402
    BlacklistHitError, ParkingError, ParkingFullError,
)
from app.services.statistics import StatsService  # noqa: E402
from app.utils import human_duration  # noqa: E402


def rule(title: str) -> None:
    print("\n" + "=" * 74)
    print(f"  {title}")
    print("=" * 74)


def section(title: str) -> None:
    print(f"\n--- {title} " + "-" * max(0, 66 - len(title)))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    engine_key = sys.argv[1] if len(sys.argv) > 1 else "auto"
    db = get_db()
    from app.services.auth import AuthService
    from app.services.parking import ParkingService

    auth = AuthService(db)
    user = auth.login("admin", "admin123")
    parking = ParkingService(db)

    rule(f"{APP_NAME} v{APP_VERSION} —— 命令行演示")
    print(f"  登录用户：{user.real_name}（{user.role_label}）")
    counts = parking.capacity()
    print(f"  车位情况：总数 {counts['total']}，空闲 {counts['free']}，已占用 {counts['occupied']}")

    # ---------------------------------------------------------------- 引擎
    section("可用识别引擎")
    for key, display, ok, note in available_engines():
        print(f"  [{'✔' if ok else '✘'}] {display:<28} {key:<10} {note[:40]}")

    # ---------------------------------------------------------------- 识别
    section("车牌识别（对 app/resources/samples 中的样例图实测）")
    engine = get_engine(engine_key, 0.6, use_cache=False)
    print(f"  使用引擎：{engine.display_name}")
    samples = sorted((ROOT / "app" / "resources" / "samples").glob("*_scene.jpg"))[:6]
    if not samples:
        print("  （未找到样例图，可先运行 python tools/gen_plate_samples.py）")
    for path in samples:
        image = imread(path)
        if image is None:
            continue
        start = time.perf_counter()
        result = engine.recognize(image, draw=False)
        cost = (time.perf_counter() - start) * 1000
        expected = path.name.split("_")[0]
        flag = "✓" if result.plate_no == expected else "×"
        print(f"  {flag} {path.name:<26} 期望 {expected:<10} 识别 "
              f"{result.plate_no or '(未识别)':<10} 置信度 {result.confidence:.0%}  {cost:.0f} ms")

    # ---------------------------------------------------------------- 入场
    section("入场登记：识别车牌 → 分配空闲车位 → 记录入场时间")
    plate = "京A12345"
    existing = parking.plate_in_park(plate)
    if existing:
        print(f"  {plate} 已在场内（{existing.entry_time}，车位 {existing.space_code}），先办理出场")
        parking.exit(plate, operator="admin")
    MemberDAO.delete(plate, db)
    try:
        entry = parking.enter(plate, vehicle_type="small", operator="admin",
                              entry_time="2026-10-14 09:00:00")
        print(f"  车牌号　：{entry.record.plate_no}")
        print(f"  车辆类型：{entry.record.vehicle_type_label}")
        print(f"  分配车位：{entry.space.code if entry.space else '无'}")
        print(f"  入场时间：{entry.record.entry_time}")
        after = parking.capacity()
        print(f"  车位变化：空闲 {counts['free']} → {after['free']}（剩余车位 -1）")
    except ParkingFullError as exc:
        print(f"  ✘ {exc}（停车场已满，禁止入场）")
        return 1
    except BlacklistHitError as exc:
        print(f"  ✘ 黑名单预警：{exc}")
        return 1

    # ---------------------------------------------------------------- 出场
    section("出场结算：调取入场记录 → 计算时长与费用 → 释放车位")
    exit_time = "2026-10-14 11:30:00"
    result = parking.exit(plate, operator="admin", exit_time=exit_time)
    billing = result.billing
    print(f"  车牌号　：{result.record.plate_no}")
    print(f"  入场时间：{result.record.entry_time}")
    print(f"  出场时间：{result.record.exit_time}")
    print(f"  停车时长：{billing.duration_text}（{billing.minutes} 分钟）")
    print(f"  计费说明：{billing.detail}")
    print(f"  应收金额：￥{billing.amount:.2f}")
    released = parking.capacity()
    print(f"  车位变化：空闲 {after['free']} → {released['free']}（剩余车位 +1）")

    # ---------------------------------------------------------------- 会员
    section("会员折扣：登记会员后同一时长再次计费")
    MemberDAO.save(plate, name="张三", phone="13800000000", start_date="2026-01-01",
                   end_date="2026-12-31", level="金卡会员", discount=0.8, db=db)
    parking.enter(plate, vehicle_type="small", operator="admin", entry_time="2026-10-14 09:00:00")
    member_exit = parking.exit(plate, operator="admin", exit_time=exit_time)
    print(f"  会员：{member_exit.member.name}（{member_exit.member.level}，"
          f"{member_exit.member.discount * 10:.1f} 折）")
    print(f"  原价 ￥{member_exit.billing.original_amount:.2f} → "
          f"实收 ￥{member_exit.billing.amount:.2f}")
    MemberDAO.delete(plate, db)

    # ---------------------------------------------------------------- 统计
    section("运营统计")
    stats = StatsService(db).summary()
    for label, key in (("累计停车记录", "total_records"), ("累计收入(元)", "total_revenue"),
                       ("今日入场(车次)", "today_in"), ("当前在场(辆)", "in_park"),
                       ("空闲车位(个)", "free"), ("车位占用率(%)", "occupancy"),
                       ("会员数量", "members"), ("黑名单车辆", "blacklist")):
        print(f"  {label:<16}{stats[key]}")
    print("\n  最近 7 天收入：")
    for day, amount, count in StatsService(db).daily_revenue(7):
        bar = "█" * min(40, int(amount / 20))
        print(f"    {day}  ￥{amount:>8.2f}  {count:>2} 车次  {bar}")

    rule("演示结束")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
