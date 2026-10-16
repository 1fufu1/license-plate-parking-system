"""业务流程集成测试：登录 → 入场 → 车位占用 → 出场结算 → 黑名单/满位。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.dao import BlacklistDAO, MemberDAO, RecordDAO, SpaceDAO  # noqa: E402
from app.database import Database  # noqa: E402
from app.services.auth import AuthError, AuthService  # noqa: E402
from app.services.parking import (  # noqa: E402
    BlacklistHitError, DuplicateEntryError, ParkingFullError, ParkingService,
    VehicleNotInParkError,
)


def _fresh_db(space_count: int = 2) -> Database:
    tmp = Path(tempfile.mkdtemp(prefix="parking_test_")) / "test.db"
    db = Database(tmp)
    db.init_schema()
    SpaceDAO.rebuild(space_count, db)
    return db


def test_login_success_and_failure():
    db = _fresh_db()
    auth = AuthService(db)
    user = auth.login("admin", "admin123")
    assert user.username == "admin" and user.is_admin
    try:
        auth.login("admin", "wrong-password")
    except AuthError as exc:
        assert "密码" in str(exc)
    else:
        raise AssertionError("错误密码应抛出 AuthError")
    try:
        auth.login("nobody", "x")
    except AuthError:
        pass
    else:
        raise AssertionError("不存在账号应抛出 AuthError")


def test_enter_assigns_space():
    db = _fresh_db(3)
    service = ParkingService(db)
    before = SpaceDAO.counts(db)
    result = service.enter("京A12345", operator="admin")
    after = SpaceDAO.counts(db)
    assert after["free"] == before["free"] - 1
    assert after["occupied"] == before["occupied"] + 1
    assert result.space is not None
    space = SpaceDAO.get(result.space.code, db)
    assert space.status == "occupied" and space.current_plate == "京A12345"
    assert result.record.status == "in" and result.record.space_code == result.space.code


def test_duplicate_entry_rejected():
    db = _fresh_db(3)
    service = ParkingService(db)
    service.enter("京A12345")
    try:
        service.enter("京A12345")
    except DuplicateEntryError:
        pass
    else:
        raise AssertionError("重复入场应被拒绝")
    assert SpaceDAO.counts(db)["occupied"] == 1


def test_parking_full():
    db = _fresh_db(1)
    service = ParkingService(db)
    service.enter("京A00001")
    try:
        service.enter("京A00002")
    except ParkingFullError as exc:
        assert "已满" in str(exc)
    else:
        raise AssertionError("车位已满时应抛出 ParkingFullError")


def test_exit_billing_and_release():
    db = _fresh_db(3)
    service = ParkingService(db)
    service.enter("沪B88888", entry_time="2026-03-01 08:00:00")
    result = service.exit("沪B88888", exit_time="2026-03-01 09:30:00", operator="operator")
    assert result.billing.minutes == 90
    assert result.billing.billed_hours == 2
    assert result.billing.amount == 4.0
    assert result.record.status == "out" and result.record.fee == 4.0
    assert SpaceDAO.counts(db)["occupied"] == 0
    assert SpaceDAO.find_by_plate("沪B88888", db) is None
    # 出场后可以再次入场
    service.enter("沪B88888")
    assert RecordDAO.get_open("沪B88888", db) is not None


def test_exit_without_entry():
    db = _fresh_db(3)
    service = ParkingService(db)
    try:
        service.exit("京A99999")
    except VehicleNotInParkError:
        pass
    else:
        raise AssertionError("无入场记录应抛出 VehicleNotInParkError")


def test_member_discount_applies():
    db = _fresh_db(3)
    MemberDAO.save("京A12345", name="张三", phone="13800000000",
                   start_date="2026-01-01", end_date="2026-12-31", discount=0.5, db=db)
    service = ParkingService(db)
    service.enter("京A12345", entry_time="2026-03-01 08:00:00")
    result = service.exit("京A12345", exit_time="2026-03-01 10:00:00")
    assert result.member is not None
    assert result.billing.amount == 2.0  # 2 小时 × 2 元 × 0.5


def test_blacklist_blocks_entry():
    db = _fresh_db(3)
    BlacklistDAO.add("京A66666", reason="多次逃费", db=db)
    service = ParkingService(db)
    try:
        service.enter("京A66666")
    except BlacklistHitError as exc:
        assert "多次逃费" in str(exc)
    else:
        raise AssertionError("黑名单车辆应被拦截")
    # 管理员手工放行
    result = service.force_enter("京A66666", operator="admin", reason="已核实")
    assert result.record.plate_no == "京A66666"


def test_invalid_plate_rejected():
    db = _fresh_db(3)
    service = ParkingService(db)
    try:
        service.enter("")
    except Exception as exc:
        assert "车牌" in str(exc)
    else:
        raise AssertionError("空车牌应被拒绝")


def test_sync_spaces_repairs_state():
    db = _fresh_db(3)
    service = ParkingService(db)
    service.enter("京A11111")
    space = SpaceDAO.find_by_plate("京A11111", db)
    SpaceDAO.release(space.code, db)          # 人为制造不一致
    assert SpaceDAO.find_by_plate("京A11111", db) is None
    service.sync_spaces()
    assert SpaceDAO.find_by_plate("京A11111", db) is not None


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _runner import collect

    failed = 0
    for name, fn in collect(sys.modules[__name__]):
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:
            failed += 1
            print(f"[FAIL] {name}: {exc}")
    raise SystemExit(1 if failed else 0)
