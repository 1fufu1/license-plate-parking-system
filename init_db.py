"""初始化/重置数据库，可选生成演示数据。

用法：
    python init_db.py              # 仅建表并写入默认账号、车位、参数
    python init_db.py --demo       # 建表并生成演示数据
    python init_db.py --reset      # 清空数据后重建
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from app.config import DB_PATH  # noqa: E402
from app.database import Database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化停车场管理系统数据库")
    parser.add_argument("--demo", action="store_true", help="生成演示数据")
    parser.add_argument("--reset", action="store_true", help="清空并重建所有数据")
    parser.add_argument("--days", type=int, default=20, help="演示数据覆盖天数")
    args = parser.parse_args()

    db = Database(DB_PATH)
    db.init_schema()
    if args.reset:
        db.reset()
        print("已清空并重建全部数据")

    if args.demo:
        from app.demo_data import generate_demo_data

        print(generate_demo_data(db, days=args.days))

    count = db.scalar("SELECT COUNT(*) FROM parking_spaces", default=0)
    users = db.scalar("SELECT COUNT(*) FROM users", default=0)
    records = db.scalar("SELECT COUNT(*) FROM parking_records", default=0)
    print(f"数据库位置：{DB_PATH}")
    print(f"账号 {users} 个，车位 {count} 个，停车记录 {records} 条")
    print("默认账号：admin / admin123（管理员），operator / 123456（操作员）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
