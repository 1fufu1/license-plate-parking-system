"""数据访问层（DAO）：所有 SQL 都集中在本模块，界面层不直接写 SQL。"""
from __future__ import annotations

import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .config import (
    RECORD_IN, RECORD_OUT, SPACE_DISABLED, SPACE_FREE, SPACE_OCCUPIED,
)
from .database import Database, get_db
from .models import BlacklistEntry, Member, ParkingRecord, ParkingSpace, User
from .recognition.plate_utils import normalize_plate
from .security import hash_password, make_salt
from .utils import now_str, parse_dt, to_float


def _db(db: Optional[Database] = None) -> Database:
    return db or get_db()


# ====================================================================== 用户
class UserDAO:
    @staticmethod
    def get_raw(username: str, db: Optional[Database] = None) -> Optional[sqlite3.Row]:
        return _db(db).query_one("SELECT * FROM users WHERE username=?", (username,))

    @staticmethod
    def get_by_username(username: str, db: Optional[Database] = None) -> Optional[User]:
        row = UserDAO.get_raw(username, db)
        return User.from_row(row) if row else None

    @staticmethod
    def get(user_id: int, db: Optional[Database] = None) -> Optional[User]:
        row = _db(db).query_one("SELECT * FROM users WHERE id=?", (user_id,))
        return User.from_row(row) if row else None

    @staticmethod
    def list_all(keyword: str = "", db: Optional[Database] = None) -> List[User]:
        sql = "SELECT * FROM users"
        params: List[Any] = []
        if keyword:
            sql += " WHERE username LIKE ? OR real_name LIKE ?"
            params += [f"%{keyword}%", f"%{keyword}%"]
        sql += " ORDER BY id"
        return [User.from_row(r) for r in _db(db).query(sql, params)]

    @staticmethod
    def create(username: str, password: str, real_name: str = "", role: str = "operator",
               phone: str = "", db: Optional[Database] = None) -> int:
        salt = make_salt()
        return _db(db).execute(
            "INSERT INTO users(username, password_hash, salt, real_name, role, phone, enabled, created_at)"
            " VALUES(?,?,?,?,?,?,1,?)",
            (username, hash_password(password, salt), salt, real_name, role, phone, now_str()),
        )

    @staticmethod
    def update(user_id: int, *, real_name: str, role: str, phone: str, enabled: bool,
               db: Optional[Database] = None) -> None:
        _db(db).execute(
            "UPDATE users SET real_name=?, role=?, phone=?, enabled=? WHERE id=?",
            (real_name, role, phone, 1 if enabled else 0, user_id),
        )

    @staticmethod
    def change_password(user_id: int, password: str, db: Optional[Database] = None) -> None:
        salt = make_salt()
        _db(db).execute(
            "UPDATE users SET password_hash=?, salt=? WHERE id=?",
            (hash_password(password, salt), salt, user_id),
        )

    @staticmethod
    def touch_login(user_id: int, db: Optional[Database] = None) -> None:
        _db(db).execute("UPDATE users SET last_login=? WHERE id=?", (now_str(), user_id))

    @staticmethod
    def delete(user_id: int, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM users WHERE id=?", (user_id,))

    @staticmethod
    def count_admin(db: Optional[Database] = None) -> int:
        return int(_db(db).scalar(
            "SELECT COUNT(*) FROM users WHERE role='admin' AND enabled=1", default=0))


# ====================================================================== 车位
class SpaceDAO:
    @staticmethod
    def list_all(zone: str = "", status: str = "", keyword: str = "",
                 db: Optional[Database] = None) -> List[ParkingSpace]:
        sql = "SELECT * FROM parking_spaces WHERE 1=1"
        params: List[Any] = []
        if zone:
            sql += " AND zone=?"
            params.append(zone)
        if status:
            sql += " AND status=?"
            params.append(status)
        if keyword:
            sql += " AND (code LIKE ? OR IFNULL(current_plate,'') LIKE ?)"
            params += [f"%{keyword}%", f"%{keyword}%"]
        sql += " ORDER BY zone, code"
        return [ParkingSpace.from_row(r) for r in _db(db).query(sql, params)]

    @staticmethod
    def get(code: str, db: Optional[Database] = None) -> Optional[ParkingSpace]:
        row = _db(db).query_one("SELECT * FROM parking_spaces WHERE code=?", (code,))
        return ParkingSpace.from_row(row) if row else None

    @staticmethod
    def find_by_plate(plate_no: str, db: Optional[Database] = None) -> Optional[ParkingSpace]:
        row = _db(db).query_one(
            "SELECT * FROM parking_spaces WHERE current_plate=?", (normalize_plate(plate_no),))
        return ParkingSpace.from_row(row) if row else None

    @staticmethod
    def counts(db: Optional[Database] = None) -> Dict[str, int]:
        rows = _db(db).query("SELECT status, COUNT(*) AS n FROM parking_spaces GROUP BY status")
        result = {"total": 0, SPACE_FREE: 0, SPACE_OCCUPIED: 0, SPACE_DISABLED: 0}
        for row in rows:
            result[row["status"]] = int(row["n"])
            result["total"] += int(row["n"])
        return result

    @staticmethod
    def allocate_free(plate_no: str, db: Optional[Database] = None) -> Optional[ParkingSpace]:
        """为车辆分配一个空闲车位（按编号顺序），并置为占用。"""
        plate = normalize_plate(plate_no)
        conn = _db(db)
        with conn.transaction() as c:
            row = c.execute(
                "SELECT * FROM parking_spaces WHERE status=? ORDER BY zone, code LIMIT 1",
                (SPACE_FREE,),
            ).fetchone()
            if row is None:
                return None
            c.execute(
                "UPDATE parking_spaces SET status=?, current_plate=? WHERE id=?",
                (SPACE_OCCUPIED, plate, row["id"]),
            )
            data = dict(row)
            data["status"] = SPACE_OCCUPIED
            data["current_plate"] = plate
        return ParkingSpace.from_row(data)

    @staticmethod
    def occupy(code: str, plate_no: str, db: Optional[Database] = None) -> bool:
        cur = _db(db).execute(
            "UPDATE parking_spaces SET status=?, current_plate=? WHERE code=? AND status<>?",
            (SPACE_OCCUPIED, normalize_plate(plate_no), code, SPACE_DISABLED),
        )
        return True

    @staticmethod
    def release(code: Optional[str], db: Optional[Database] = None) -> None:
        if not code:
            return
        _db(db).execute(
            "UPDATE parking_spaces SET status=?, current_plate=NULL WHERE code=? AND status<>?",
            (SPACE_FREE, code, SPACE_DISABLED),
        )

    @staticmethod
    def set_status(code: str, status: str, db: Optional[Database] = None) -> None:
        plate = None if status != SPACE_OCCUPIED else None
        _db(db).execute(
            "UPDATE parking_spaces SET status=?, current_plate=IFNULL(?, current_plate) WHERE code=?",
            (status, plate, code),
        )

    @staticmethod
    def create(code: str, zone: str = "A", space_type: str = "standard",
               note: str = "", db: Optional[Database] = None) -> int:
        return _db(db).execute(
            "INSERT INTO parking_spaces(code, zone, space_type, status, note) VALUES(?,?,?,?,?)",
            (code, zone, space_type, SPACE_FREE, note),
        )

    @staticmethod
    def delete(code: str, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM parking_spaces WHERE code=?", (code,))

    @staticmethod
    def zones(db: Optional[Database] = None) -> List[str]:
        return [r["zone"] for r in _db(db).query(
            "SELECT DISTINCT zone FROM parking_spaces ORDER BY zone")]

    @staticmethod
    def rebuild(total: int, db: Optional[Database] = None) -> None:
        """按给定总数重建车位（仅在没有任何在场车辆时允许）。"""
        conn = _db(db)
        with conn.transaction() as c:
            c.execute("DELETE FROM parking_spaces")
            Database._create_spaces_in(c, max(1, int(total)))


# ====================================================================== 车辆
class VehicleDAO:
    @staticmethod
    def get(plate_no: str, db: Optional[Database] = None) -> Optional[sqlite3.Row]:
        return _db(db).query_one("SELECT * FROM vehicles WHERE plate_no=?",
                                 (normalize_plate(plate_no),))

    @staticmethod
    def upsert(plate_no: str, *, vehicle_type: str = "small", plate_color: str = "blue",
               owner_name: str = "", owner_phone: str = "", brand: str = "",
               remark: str = "", db: Optional[Database] = None) -> None:
        _db(db).execute(
            "INSERT INTO vehicles(plate_no, plate_color, vehicle_type, owner_name, owner_phone,"
            " brand, remark, created_at) VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(plate_no) DO UPDATE SET"
            " vehicle_type=excluded.vehicle_type, plate_color=excluded.plate_color,"
            " owner_name=CASE WHEN excluded.owner_name='' THEN vehicles.owner_name ELSE excluded.owner_name END,"
            " owner_phone=CASE WHEN excluded.owner_phone='' THEN vehicles.owner_phone ELSE excluded.owner_phone END,"
            " brand=CASE WHEN excluded.brand='' THEN vehicles.brand ELSE excluded.brand END,"
            " remark=CASE WHEN excluded.remark='' THEN vehicles.remark ELSE excluded.remark END",
            (normalize_plate(plate_no), plate_color, vehicle_type, owner_name, owner_phone,
             brand, remark, now_str()),
        )

    @staticmethod
    def list_all(keyword: str = "", db: Optional[Database] = None) -> List[sqlite3.Row]:
        sql = "SELECT * FROM vehicles"
        params: List[Any] = []
        if keyword:
            sql += " WHERE plate_no LIKE ? OR owner_name LIKE ? OR owner_phone LIKE ?"
            params += [f"%{keyword}%"] * 3
        sql += " ORDER BY plate_no"
        return _db(db).query(sql, params)

    @staticmethod
    def count(db: Optional[Database] = None) -> int:
        return int(_db(db).scalar("SELECT COUNT(*) FROM vehicles", default=0))

    @staticmethod
    def delete(plate_no: str, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM vehicles WHERE plate_no=?", (normalize_plate(plate_no),))


# ====================================================================== 停车记录
class RecordDAO:
    @staticmethod
    def create_entry(plate_no: str, *, vehicle_type: str = "small", space_code: Optional[str] = None,
                     entry_time: Optional[str] = None, operator: str = "",
                     entry_image: Optional[str] = None, is_member: bool = False,
                     remark: str = "", db: Optional[Database] = None) -> int:
        return _db(db).execute(
            "INSERT INTO parking_records(plate_no, vehicle_type, space_code, entry_time, status,"
            " entry_operator, entry_image, is_member, remark)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (normalize_plate(plate_no), vehicle_type, space_code, entry_time or now_str(),
             RECORD_IN, operator, entry_image, 1 if is_member else 0, remark),
        )

    @staticmethod
    def get(record_id: int, db: Optional[Database] = None) -> Optional[ParkingRecord]:
        row = _db(db).query_one("SELECT * FROM parking_records WHERE id=?", (record_id,))
        return ParkingRecord.from_row(row) if row else None

    @staticmethod
    def get_open(plate_no: str, db: Optional[Database] = None) -> Optional[ParkingRecord]:
        row = _db(db).query_one(
            "SELECT * FROM parking_records WHERE plate_no=? AND status=? ORDER BY entry_time DESC LIMIT 1",
            (normalize_plate(plate_no), RECORD_IN),
        )
        return ParkingRecord.from_row(row) if row else None

    @staticmethod
    def close(record_id: int, *, exit_time: str, minutes: int, fee: float,
              operator: str = "", exit_image: Optional[str] = None,
              remark: Optional[str] = None, db: Optional[Database] = None) -> None:
        conn = _db(db)
        if remark is None:
            conn.execute(
                "UPDATE parking_records SET exit_time=?, duration_minutes=?, fee=?, status=?,"
                " exit_operator=?, exit_image=? WHERE id=?",
                (exit_time, minutes, fee, RECORD_OUT, operator, exit_image, record_id),
            )
        else:
            conn.execute(
                "UPDATE parking_records SET exit_time=?, duration_minutes=?, fee=?, status=?,"
                " exit_operator=?, exit_image=?, remark=? WHERE id=?",
                (exit_time, minutes, fee, RECORD_OUT, operator, exit_image, remark, record_id),
            )

    @staticmethod
    def update(record_id: int, db: Optional[Database] = None, **fields: Any) -> None:
        allowed = {
            "plate_no", "vehicle_type", "space_code", "entry_time", "exit_time",
            "duration_minutes", "fee", "status", "entry_operator", "exit_operator", "remark",
        }
        sets = {k: v for k, v in fields.items() if k in allowed}
        if not sets:
            return
        cols = ", ".join(f"{k}=?" for k in sets)
        _db(db).execute(f"UPDATE parking_records SET {cols} WHERE id=?",
                        list(sets.values()) + [record_id])

    @staticmethod
    def list_records(*, plate: str = "", start: str = "", end: str = "", status: str = "",
                     vehicle_type: str = "", min_fee: Optional[float] = None,
                     max_fee: Optional[float] = None, limit: Optional[int] = None,
                     order: str = "DESC", db: Optional[Database] = None) -> List[ParkingRecord]:
        sql = "SELECT * FROM parking_records WHERE 1=1"
        params: List[Any] = []
        if plate:
            sql += " AND plate_no LIKE ?"
            params.append(f"%{normalize_plate(plate) or plate}%")
        if start:
            sql += " AND entry_time >= ?"
            params.append(start)
        if end:
            sql += " AND entry_time <= ?"
            params.append(end)
        if status:
            sql += " AND status=?"
            params.append(status)
        if vehicle_type:
            sql += " AND vehicle_type=?"
            params.append(vehicle_type)
        if min_fee is not None:
            sql += " AND fee >= ?"
            params.append(min_fee)
        if max_fee is not None:
            sql += " AND fee <= ?"
            params.append(max_fee)
        sql += f" ORDER BY entry_time {('DESC' if order.upper() == 'DESC' else 'ASC')}, id DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        return [ParkingRecord.from_row(r) for r in _db(db).query(sql, params)]

    @staticmethod
    def delete(record_id: int, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM parking_records WHERE id=?", (record_id,))

    @staticmethod
    def count(status: str = "", db: Optional[Database] = None) -> int:
        if status:
            return int(_db(db).scalar(
                "SELECT COUNT(*) FROM parking_records WHERE status=?", (status,), default=0))
        return int(_db(db).scalar("SELECT COUNT(*) FROM parking_records", default=0))

    @staticmethod
    def plates_in_park(db: Optional[Database] = None) -> List[str]:
        return [r["plate_no"] for r in _db(db).query(
            "SELECT plate_no FROM parking_records WHERE status=? ORDER BY entry_time", (RECORD_IN,))]


# ====================================================================== 黑名单
class BlacklistDAO:
    @staticmethod
    def get(plate_no: str, db: Optional[Database] = None) -> Optional[BlacklistEntry]:
        row = _db(db).query_one("SELECT * FROM blacklist WHERE plate_no=?",
                                (normalize_plate(plate_no),))
        return BlacklistEntry.from_row(row) if row else None

    @staticmethod
    def list_all(keyword: str = "", db: Optional[Database] = None) -> List[BlacklistEntry]:
        sql = "SELECT * FROM blacklist"
        params: List[Any] = []
        if keyword:
            sql += " WHERE plate_no LIKE ? OR reason LIKE ?"
            params += [f"%{keyword}%"] * 2
        sql += " ORDER BY created_at DESC"
        return [BlacklistEntry.from_row(r) for r in _db(db).query(sql, params)]

    @staticmethod
    def add(plate_no: str, reason: str = "", level: str = "warning",
            created_by: str = "", db: Optional[Database] = None) -> int:
        return _db(db).execute(
            "INSERT INTO blacklist(plate_no, reason, level, created_by, created_at) VALUES(?,?,?,?,?)"
            " ON CONFLICT(plate_no) DO UPDATE SET reason=excluded.reason, level=excluded.level",
            (normalize_plate(plate_no), reason, level, created_by, now_str()),
        )

    @staticmethod
    def delete(plate_no: str, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM blacklist WHERE plate_no=?", (normalize_plate(plate_no),))

    @staticmethod
    def count(db: Optional[Database] = None) -> int:
        return int(_db(db).scalar("SELECT COUNT(*) FROM blacklist", default=0))


# ====================================================================== 会员
class MemberDAO:
    @staticmethod
    def get(plate_no: str, db: Optional[Database] = None) -> Optional[Member]:
        row = _db(db).query_one("SELECT * FROM members WHERE plate_no=?",
                                (normalize_plate(plate_no),))
        return Member.from_row(row) if row else None

    @staticmethod
    def get_active(plate_no: str, db: Optional[Database] = None) -> Optional[Member]:
        member = MemberDAO.get(plate_no, db)
        if member and member.is_active():
            return member
        return None

    @staticmethod
    def list_all(keyword: str = "", db: Optional[Database] = None) -> List[Member]:
        sql = "SELECT * FROM members"
        params: List[Any] = []
        if keyword:
            sql += " WHERE plate_no LIKE ? OR name LIKE ? OR phone LIKE ?"
            params += [f"%{keyword}%"] * 3
        sql += " ORDER BY end_date DESC"
        return [Member.from_row(r) for r in _db(db).query(sql, params)]

    @staticmethod
    def save(plate_no: str, *, name: str, phone: str, start_date: str, end_date: str,
             level: str = "普通会员", discount: float = 0.8,
             db: Optional[Database] = None) -> int:
        return _db(db).execute(
            "INSERT INTO members(plate_no, name, phone, level, start_date, end_date, discount, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(plate_no) DO UPDATE SET name=excluded.name, phone=excluded.phone,"
            " level=excluded.level, start_date=excluded.start_date, end_date=excluded.end_date,"
            " discount=excluded.discount",
            (normalize_plate(plate_no), name, phone, level, start_date, end_date,
             float(discount), now_str()),
        )

    @staticmethod
    def delete(plate_no: str, db: Optional[Database] = None) -> None:
        _db(db).execute("DELETE FROM members WHERE plate_no=?", (normalize_plate(plate_no),))

    @staticmethod
    def count(db: Optional[Database] = None) -> int:
        return int(_db(db).scalar("SELECT COUNT(*) FROM members", default=0))
