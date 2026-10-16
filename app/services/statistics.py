"""数据统计：收入、车流、车位利用率、车型与时长分布。"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List, Optional, Tuple

from ..config import RECORD_IN, VEHICLE_TYPES
from ..database import Database, get_db
from ..utils import today_str


class StatsService:
    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or get_db()

    # ------------------------------------------------------------ 概览
    def summary(self) -> Dict[str, object]:
        db = self.db
        today = today_str()
        space_total = int(db.scalar("SELECT COUNT(*) FROM parking_spaces", default=0))
        free = int(db.scalar(
            "SELECT COUNT(*) FROM parking_spaces WHERE status='free'", default=0))
        occupied = int(db.scalar(
            "SELECT COUNT(*) FROM parking_spaces WHERE status='occupied'", default=0))
        in_park = int(db.scalar(
            "SELECT COUNT(*) FROM parking_records WHERE status=?", (RECORD_IN,), default=0))
        today_in = int(db.scalar(
            "SELECT COUNT(*) FROM parking_records WHERE substr(entry_time,1,10)=?", (today,), default=0))
        today_out = int(db.scalar(
            "SELECT COUNT(*) FROM parking_records WHERE status='out' AND substr(exit_time,1,10)=?",
            (today,), default=0))
        today_revenue = float(db.scalar(
            "SELECT IFNULL(SUM(fee),0) FROM parking_records WHERE status='out'"
            " AND substr(exit_time,1,10)=?", (today,), default=0.0))
        total_revenue = float(db.scalar(
            "SELECT IFNULL(SUM(fee),0) FROM parking_records WHERE status='out'", default=0.0))
        total_records = int(db.scalar("SELECT COUNT(*) FROM parking_records", default=0))
        avg_fee = float(db.scalar(
            "SELECT IFNULL(AVG(fee),0) FROM parking_records WHERE status='out'", default=0.0))
        avg_minutes = float(db.scalar(
            "SELECT IFNULL(AVG(duration_minutes),0) FROM parking_records WHERE status='out'",
            default=0.0))
        members = int(db.scalar("SELECT COUNT(*) FROM members", default=0))
        blacklist = int(db.scalar("SELECT COUNT(*) FROM blacklist", default=0))
        occupancy = (occupied / space_total * 100.0) if space_total else 0.0
        return {
            "space_total": space_total, "free": free, "occupied": occupied,
            "in_park": in_park, "today_in": today_in, "today_out": today_out,
            "today_revenue": round(today_revenue, 2), "total_revenue": round(total_revenue, 2),
            "total_records": total_records, "avg_fee": round(avg_fee, 2),
            "avg_minutes": int(avg_minutes), "members": members, "blacklist": blacklist,
            "occupancy": round(occupancy, 1),
        }

    # ------------------------------------------------------------ 趋势
    def daily_revenue(self, days: int = 7) -> List[Tuple[str, float, int]]:
        """最近 N 天的（日期, 收入, 出场车次）。"""
        today = _dt.date.today()
        rows = self.db.query(
            "SELECT substr(exit_time,1,10) AS d, IFNULL(SUM(fee),0) AS amount, COUNT(*) AS n"
            " FROM parking_records WHERE status='out' AND exit_time IS NOT NULL"
            " GROUP BY d")
        table = {r["d"]: (float(r["amount"]), int(r["n"])) for r in rows}
        out: List[Tuple[str, float, int]] = []
        for i in range(days - 1, -1, -1):
            day = (today - _dt.timedelta(days=i)).strftime("%Y-%m-%d")
            amount, n = table.get(day, (0.0, 0))
            out.append((day, round(amount, 2), n))
        return out

    def daily_flow(self, days: int = 7) -> List[Tuple[str, int, int]]:
        """最近 N 天的（日期, 入场车次, 出场车次）。"""
        today = _dt.date.today()
        ins = {r["d"]: int(r["n"]) for r in self.db.query(
            "SELECT substr(entry_time,1,10) AS d, COUNT(*) AS n FROM parking_records GROUP BY d")}
        outs = {r["d"]: int(r["n"]) for r in self.db.query(
            "SELECT substr(exit_time,1,10) AS d, COUNT(*) AS n FROM parking_records"
            " WHERE exit_time IS NOT NULL GROUP BY d")}
        out: List[Tuple[str, int, int]] = []
        for i in range(days - 1, -1, -1):
            day = (today - _dt.timedelta(days=i)).strftime("%Y-%m-%d")
            out.append((day, ins.get(day, 0), outs.get(day, 0)))
        return out

    def hourly_flow(self, day: str = "") -> List[Tuple[int, int, int]]:
        """某天 0~23 点的（小时, 入场, 出场）。"""
        day = day or today_str()
        ins = {int(r["h"]): int(r["n"]) for r in self.db.query(
            "SELECT substr(entry_time,12,2) AS h, COUNT(*) AS n FROM parking_records"
            " WHERE substr(entry_time,1,10)=? GROUP BY h", (day,))}
        outs = {int(r["h"]): int(r["n"]) for r in self.db.query(
            "SELECT substr(exit_time,12,2) AS h, COUNT(*) AS n FROM parking_records"
            " WHERE status='out' AND substr(exit_time,1,10)=? GROUP BY h", (day,))}
        return [(h, ins.get(h, 0), outs.get(h, 0)) for h in range(24)]

    def vehicle_type_distribution(self) -> Dict[str, int]:
        rows = self.db.query(
            "SELECT vehicle_type, COUNT(*) AS n FROM parking_records GROUP BY vehicle_type")
        data = {label: 0 for label in VEHICLE_TYPES.values()}
        for row in rows:
            label = VEHICLE_TYPES.get(row["vehicle_type"], row["vehicle_type"])
            data[label] = data.get(label, 0) + int(row["n"])
        return data

    def duration_distribution(self) -> Dict[str, int]:
        """按时长分档统计出场车次。"""
        buckets = [("1小时以内", 0, 60), ("1-3小时", 60, 180), ("3-6小时", 180, 360),
                   ("6-12小时", 360, 720), ("12小时以上", 720, 10 ** 9)]
        data: Dict[str, int] = {name: 0 for name, _, _ in buckets}
        rows = self.db.query(
            "SELECT duration_minutes AS m FROM parking_records"
            " WHERE status='out' AND duration_minutes IS NOT NULL")
        for row in rows:
            minutes = int(row["m"] or 0)
            for name, low, high in buckets:
                if low <= minutes < high:
                    data[name] += 1
                    break
        return data

    def revenue_by_type(self) -> Dict[str, float]:
        rows = self.db.query(
            "SELECT vehicle_type, IFNULL(SUM(fee),0) AS amount FROM parking_records"
            " WHERE status='out' GROUP BY vehicle_type")
        data = {label: 0.0 for label in VEHICLE_TYPES.values()}
        for row in rows:
            label = VEHICLE_TYPES.get(row["vehicle_type"], row["vehicle_type"])
            data[label] = round(float(row["amount"]), 2)
        return data

    def top_plates(self, limit: int = 10) -> List[Tuple[str, int, float]]:
        rows = self.db.query(
            "SELECT plate_no, COUNT(*) AS n, IFNULL(SUM(fee),0) AS amount"
            " FROM parking_records GROUP BY plate_no ORDER BY n DESC, amount DESC LIMIT ?",
            (int(limit),))
        return [(r["plate_no"], int(r["n"]), round(float(r["amount"]), 2)) for r in rows]

    def space_usage_by_zone(self) -> Dict[str, Tuple[int, int]]:
        rows = self.db.query(
            "SELECT zone, COUNT(*) AS total,"
            " SUM(CASE WHEN status='occupied' THEN 1 ELSE 0 END) AS used"
            " FROM parking_spaces GROUP BY zone ORDER BY zone")
        return {r["zone"]: (int(r["total"]), int(r["used"] or 0)) for r in rows}

    def recent_logs(self, limit: int = 100) -> List[Tuple[str, str, str, str]]:
        rows = self.db.query(
            "SELECT ts, username, action, detail FROM operation_logs ORDER BY id DESC LIMIT ?",
            (int(limit),))
        return [(r["ts"], r["username"], r["action"], r["detail"]) for r in rows]
