"""车辆进出场业务：车位分配、容量控制、黑名单校验、费用结算。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..config import RECORD_IN, VEHICLE_NEW_ENERGY, VEHICLE_SMALL, VEHICLE_TYPES
from ..dao import (
    BlacklistDAO, MemberDAO, RecordDAO, SpaceDAO, VehicleDAO,
)
from ..database import Database, get_db
from ..models import BillingResult, Member, ParkingRecord, ParkingSpace
from ..recognition.plate_utils import fix_common_errors, is_valid_plate, normalize_plate
from ..utils import now_str
from .billing import BillingRule, compute_fee


class ParkingError(Exception):
    """业务异常：车牌非法、车位已满、车辆不在场等。"""


class InvalidPlateError(ParkingError):
    pass


class ParkingFullError(ParkingError):
    pass


class DuplicateEntryError(ParkingError):
    pass


class VehicleNotInParkError(ParkingError):
    pass


class BlacklistHitError(ParkingError):
    def __init__(self, message: str, plate_no: str, reason: str = "") -> None:
        super().__init__(message)
        self.plate_no = plate_no
        self.reason = reason


@dataclass
class EntryResult:
    record: ParkingRecord
    space: Optional[ParkingSpace]
    member: Optional[Member] = None
    blacklist_reason: str = ""


@dataclass
class ExitResult:
    record: ParkingRecord
    billing: BillingResult
    member: Optional[Member] = None


def _clean_plate(plate_no: str) -> str:
    plate = normalize_plate(plate_no)
    if not is_valid_plate(plate):
        fixed = fix_common_errors(plate)
        if is_valid_plate(fixed):
            plate = fixed
    if not plate:
        raise InvalidPlateError("车牌号为空")
    return plate


def classify_vehicle_type(plate_no: str, plate_color: str = "") -> str:
    """根据车牌颜色/长度推断车辆类型。"""
    from ..recognition.plate_utils import is_new_energy

    plate = normalize_plate(plate_no)
    if is_new_energy(plate) or plate_color == "green":
        return VEHICLE_NEW_ENERGY
    if plate_color == "yellow":
        return "large"
    return VEHICLE_SMALL


class ParkingService:
    """停车场业务核心。所有界面操作都通过本类完成。"""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or get_db()

    # ------------------------------------------------------------ 查询
    def capacity(self) -> dict:
        return SpaceDAO.counts(self.db)

    def is_full(self) -> bool:
        return SpaceDAO.counts(self.db).get("free", 0) <= 0

    def plate_in_park(self, plate_no: str) -> Optional[ParkingRecord]:
        return RecordDAO.get_open(plate_no, self.db)

    def check_blacklist(self, plate_no: str) -> Optional[str]:
        entry = BlacklistDAO.get(plate_no, self.db)
        if entry:
            return entry.reason or "该车辆已被列入黑名单"
        return None

    # ------------------------------------------------------------ 入场
    def enter(self, plate_no: str, *, vehicle_type: Optional[str] = None,
              operator: str = "", image_path: Optional[str] = None,
              override_blacklist: bool = False,
              entry_time: Optional[str] = None) -> EntryResult:
        plate = _clean_plate(plate_no)
        if vehicle_type not in VEHICLE_TYPES:
            vehicle_type = classify_vehicle_type(plate)

        blacklist_reason = self.check_blacklist(plate)
        if blacklist_reason and not override_blacklist:
            raise BlacklistHitError(
                f"黑名单车辆：{plate}\n原因：{blacklist_reason}", plate, blacklist_reason)

        if RecordDAO.get_open(plate, self.db):
            raise DuplicateEntryError(f"车辆 {plate} 已在场内，不能重复入场")

        counts = self.capacity()
        if counts.get("free", 0) <= 0:
            raise ParkingFullError("停车场已满，禁止入场")

        space = SpaceDAO.allocate_free(plate, self.db)
        # 没有空闲车位时不再入场
        if space is None:
            raise ParkingFullError("停车场已满，禁止入场")

        member = MemberDAO.get_active(plate, self.db)
        record_id = RecordDAO.create_entry(
            plate, vehicle_type=vehicle_type, space_code=space.code,
            entry_time=entry_time or now_str(), operator=operator,
            entry_image=image_path, is_member=bool(member), db=self.db,
        )
        VehicleDAO.upsert(plate, vehicle_type=vehicle_type, db=self.db)
        self.db.log("入场", f"{plate} 入场，分配车位 {space.code}", operator)
        record = RecordDAO.get(record_id, self.db)
        assert record is not None
        return EntryResult(record=record, space=space, member=member,
                           blacklist_reason=blacklist_reason or "")

    # ------------------------------------------------------------ 出场
    def exit(self, plate_no: str, *, operator: str = "",
             image_path: Optional[str] = None, exit_time: Optional[str] = None,
             rule: Optional[BillingRule] = None) -> ExitResult:
        plate = _clean_plate(plate_no)
        record = RecordDAO.get_open(plate, self.db)
        if record is None:
            raise VehicleNotInParkError(f"未找到 {plate} 的在场记录，无法结算出场")

        moment = exit_time or now_str()
        member = MemberDAO.get_active(plate, self.db)
        billing = compute_fee(
            record.entry_time, moment, record.vehicle_type,
            rule=rule or BillingRule.from_db(self.db),
            is_member=bool(member),
            member_discount=(member.discount if member else None),
            db=self.db,
        )
        RecordDAO.close(
            record.id, exit_time=moment, minutes=billing.minutes, fee=billing.amount,
            operator=operator, exit_image=image_path, db=self.db,
        )
        SpaceDAO.release(record.space_code, self.db)
        self.db.log(
            "出场",
            f"{plate} 出场，时长 {billing.minutes} 分钟，费用 ￥{billing.amount:.2f}",
            operator,
        )
        updated = RecordDAO.get(record.id, self.db)
        assert updated is not None
        return ExitResult(record=updated, billing=billing, member=member)

    # ------------------------------------------------------------ 预估
    def preview_fee(self, plate_no: str, until: Optional[str] = None) -> Optional[BillingResult]:
        record = RecordDAO.get_open(plate_no, self.db)
        if record is None:
            return None
        member = MemberDAO.get_active(plate_no, self.db)
        return compute_fee(record.entry_time, until or now_str(), record.vehicle_type,
                           rule=BillingRule.from_db(self.db), is_member=bool(member),
                           member_discount=(member.discount if member else None), db=self.db)

    # ------------------------------------------------------------ 手工放行
    def force_enter(self, plate_no: str, space_code: Optional[str] = None,
                    operator: str = "", reason: str = "",
                    image_path: Optional[str] = None) -> EntryResult:
        """管理员手工放行：忽略黑名单与容量限制。"""
        plate = _clean_plate(plate_no)
        if RecordDAO.get_open(plate, self.db):
            raise DuplicateEntryError(f"车辆 {plate} 已在场内")
        space = SpaceDAO.get(space_code, self.db) if space_code else None
        if space is None:
            space = SpaceDAO.allocate_free(plate, self.db)
        else:
            SpaceDAO.occupy(space.code, plate, self.db)
        if space is None:
            # 无空闲车位，仍然登记（人工指定无车位）
            pass
        member = MemberDAO.get_active(plate, self.db)
        record_id = RecordDAO.create_entry(
            plate, vehicle_type=classify_vehicle_type(plate),
            space_code=space.code if space else None, operator=operator,
            entry_image=image_path, is_member=bool(member),
            remark=f"手工放行：{reason}" if reason else "手工放行", db=self.db,
        )
        VehicleDAO.upsert(plate, db=self.db)
        self.db.log("手工入场", f"{plate} 放行，原因：{reason}", operator)
        record = RecordDAO.get(record_id, self.db)
        assert record is not None
        return EntryResult(record=record, space=space, member=member)

    # ------------------------------------------------------------ 维护
    def sync_spaces(self) -> int:
        """根据在场记录重建车位占用状态，返回在场车辆数。"""
        plates = RecordDAO.plates_in_park(self.db)
        spaces = SpaceDAO.list_all(db=self.db)
        plate_set = set(plates)
        with self.db.transaction() as conn:
            for sp in spaces:
                if sp.current_plate and sp.current_plate not in plate_set:
                    conn.execute(
                        "UPDATE parking_spaces SET status='free', current_plate=NULL WHERE code=?",
                        (sp.code,))
        fixed = 0
        for plate in plates:
            if SpaceDAO.find_by_plate(plate, self.db) is None:
                space = SpaceDAO.allocate_free(plate, self.db)
                if space:
                    conn = self.db.query_one(
                        "SELECT id FROM parking_records WHERE plate_no=? AND status=?",
                        (plate, RECORD_IN))
                    if conn:
                        self.db.execute("UPDATE parking_records SET space_code=? WHERE id=?",
                                        (space.code, conn["id"]))
                    fixed += 1
        if fixed:
            self.db.log("同步车位", f"补齐 {fixed} 辆车的车位分配")
        return len(plates)

    def daily_summary(self) -> dict:
        from .statistics import StatsService

        return StatsService(self.db).summary()
