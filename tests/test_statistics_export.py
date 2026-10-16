"""统计与报表导出测试。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.dao import SpaceDAO  # noqa: E402
from app.database import Database  # noqa: E402
from app.services.export import export_records_csv, export_records_excel  # noqa: E402
from app.services.parking import ParkingService  # noqa: E402
from app.services.statistics import StatsService  # noqa: E402


def _db_with_data():
    tmp = Path(tempfile.mkdtemp(prefix="parking_stat_"))
    db = Database(tmp / "stat.db")
    db.init_schema()
    SpaceDAO.rebuild(10, db)
    service = ParkingService(db)
    for plate, entry, exit_ in (
        ("京A10001", "2026-03-01 08:00:00", "2026-03-01 09:00:00"),
        ("京A10002", "2026-03-01 09:00:00", "2026-03-01 12:30:00"),
        ("沪B20001", "2026-03-02 08:00:00", "2026-03-02 08:30:00"),
    ):
        service.enter(plate, entry_time=entry)
        service.exit(plate, exit_time=exit_)
    service.enter("粤C30001", entry_time="2026-03-03 10:00:00")  # 仍在场
    return db, tmp


def test_summary_numbers():
    db, _ = _db_with_data()
    summary = StatsService(db).summary()
    assert summary["total_records"] == 4
    assert summary["in_park"] == 1
    assert summary["occupied"] == 1
    assert summary["free"] == 9
    assert summary["total_revenue"] == 2.0 + 8.0 + 2.0


def test_daily_revenue_length():
    db, _ = _db_with_data()
    data = StatsService(db).daily_revenue(7)
    assert len(data) == 7
    assert all(len(row) == 3 for row in data)


def test_distributions_and_top():
    db, _ = _db_with_data()
    stats = StatsService(db)
    dist = stats.vehicle_type_distribution()
    assert dist.get("小型车", 0) >= 4
    assert sum(stats.duration_distribution().values()) == 3
    top = stats.top_plates(5)
    assert top and top[0][1] >= 1


def test_export_csv_and_excel():
    db, tmp = _db_with_data()
    from app.dao import RecordDAO

    records = RecordDAO.list_records(db=db)
    csv_path = export_records_csv(records, tmp / "records.csv")
    assert csv_path.exists() and csv_path.stat().st_size > 0
    content = csv_path.read_text(encoding="utf-8-sig")
    assert "车牌号" in content and "京A10001" in content
    xlsx_path = export_records_excel(records, tmp / "records.xlsx")
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 0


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
