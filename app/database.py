"""SQLite 数据库连接与表结构管理。

设计要点
--------
* 单文件 SQLite 数据库（data/parking.db），无需额外服务；
* 使用 :class:`Database` 单例封装连接，内部加可重入锁，允许识别线程查询；
* `init_schema()` 幂等建表，并写入默认管理员、默认车位与默认参数。
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence

from .config import DB_PATH, DEFAULT_SETTINGS
from .security import hash_password, make_salt
from .utils import now_str

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    salt          TEXT    NOT NULL,
    real_name     TEXT    NOT NULL DEFAULT '',
    role          TEXT    NOT NULL DEFAULT 'operator' CHECK (role IN ('admin','operator')),
    phone         TEXT    NOT NULL DEFAULT '',
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL,
    last_login    TEXT
);

CREATE TABLE IF NOT EXISTS parking_spaces (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT    NOT NULL UNIQUE,
    zone          TEXT    NOT NULL DEFAULT 'A',
    space_type    TEXT    NOT NULL DEFAULT 'standard',
    status        TEXT    NOT NULL DEFAULT 'free' CHECK (status IN ('free','occupied','disabled')),
    current_plate TEXT,
    note          TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS vehicles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_no     TEXT    NOT NULL UNIQUE,
    plate_color  TEXT    NOT NULL DEFAULT 'blue',
    vehicle_type TEXT    NOT NULL DEFAULT 'small',
    owner_name   TEXT    NOT NULL DEFAULT '',
    owner_phone  TEXT    NOT NULL DEFAULT '',
    brand        TEXT    NOT NULL DEFAULT '',
    remark       TEXT    NOT NULL DEFAULT '',
    created_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS parking_records (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_no         TEXT    NOT NULL,
    vehicle_type     TEXT    NOT NULL DEFAULT 'small',
    space_code       TEXT,
    entry_time       TEXT    NOT NULL,
    exit_time        TEXT,
    duration_minutes INTEGER,
    fee              REAL    NOT NULL DEFAULT 0,
    status           TEXT    NOT NULL DEFAULT 'in' CHECK (status IN ('in','out')),
    entry_operator   TEXT    NOT NULL DEFAULT '',
    exit_operator    TEXT    NOT NULL DEFAULT '',
    entry_image      TEXT,
    exit_image       TEXT,
    is_member        INTEGER NOT NULL DEFAULT 0,
    remark           TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_records_plate ON parking_records(plate_no);
CREATE INDEX IF NOT EXISTS idx_records_status ON parking_records(status);
CREATE INDEX IF NOT EXISTS idx_records_entry ON parking_records(entry_time);

CREATE TABLE IF NOT EXISTS blacklist (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_no   TEXT NOT NULL UNIQUE,
    reason     TEXT NOT NULL DEFAULT '',
    level      TEXT NOT NULL DEFAULT 'warning',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS members (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_no   TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL DEFAULT '',
    phone      TEXT NOT NULL DEFAULT '',
    level      TEXT NOT NULL DEFAULT '普通会员',
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    discount   REAL NOT NULL DEFAULT 0.8,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS operation_logs (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    action   TEXT NOT NULL,
    detail   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_logs_ts ON operation_logs(ts);
"""

DEFAULT_SPACES_PER_ZONE = 20


class Database:
    """轻量 SQLite 封装（单连接 + 线程锁）。"""

    def __init__(self, path: Path | str = DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------ 连接
    @property
    def conn(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is None:
                self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA foreign_keys=ON")
            return self._conn

    def close(self) -> None:
        """关闭连接，并把 WAL 内容合并回主库（避免残留 .db-wal 文件）。"""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    pass
                self._conn.close()
                self._conn = None

    # ------------------------------------------------------------ 基本操作
    def query(self, sql: str, params: Sequence[Any] = ()) -> List[sqlite3.Row]:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            try:
                return cur.fetchall()
            finally:
                cur.close()

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        row = self.query_one(sql, params)
        if row is None:
            return default
        value = row[0]
        return default if value is None else value

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            try:
                self.conn.commit()
                return cur.lastrowid
            finally:
                cur.close()

    def execute_many(self, sql: str, seq: Iterable[Sequence[Any]]) -> None:
        with self._lock:
            self.conn.executemany(sql, [tuple(p) for p in seq])
            self.conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """事务上下文：with db.transaction() as conn: ..."""
        with self._lock:
            conn = self.conn
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    # ------------------------------------------------------------ 初始化
    def init_schema(self) -> None:
        with self._lock:
            self.conn.executescript(SCHEMA_SQL)
            self.conn.commit()
        self.seed_defaults()

    def is_empty(self) -> bool:
        try:
            return int(self.scalar("SELECT COUNT(*) FROM parking_records", default=0)) == 0
        except sqlite3.Error:
            return True

    def seed_defaults(self) -> None:
        """写入缺省参数、默认账号与车位（已存在时不重复写入）。"""
        stamp = now_str()
        with self.transaction() as conn:
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
                    "ON CONFLICT(key) DO NOTHING",
                    (key, value, stamp),
                )
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count == 0:
                for username, password, name, role in (
                    ("admin", "admin123", "系统管理员", "admin"),
                    ("operator", "123456", "前台操作员", "operator"),
                ):
                    salt = make_salt()
                    conn.execute(
                        "INSERT INTO users(username, password_hash, salt, real_name, role, created_at)"
                        " VALUES(?,?,?,?,?,?)",
                        (username, hash_password(password, salt), salt, name, role, stamp),
                    )
            spaces = conn.execute("SELECT COUNT(*) FROM parking_spaces").fetchone()[0]
            if spaces == 0:
                self._create_spaces_in(conn, int(DEFAULT_SETTINGS["total_spaces"]))

    @staticmethod
    def _create_spaces_in(conn: sqlite3.Connection, total: int) -> None:
        zones = ["A", "B", "C", "D", "E"]
        per_zone = max(1, (total + len(zones) - 1) // len(zones))
        inserted = 0
        for zone_index, zone in enumerate(zones):
            for num in range(1, per_zone + 1):
                if inserted >= total:
                    return
                code = f"{zone}-{num:03d}"
                conn.execute(
                    "INSERT OR IGNORE INTO parking_spaces(code, zone, status) VALUES(?,?, 'free')",
                    (code, zone),
                )
                inserted += 1

    # ------------------------------------------------------------ 参数
    def get_setting(self, key: str, default: Optional[str] = None) -> str:
        row = self.query_one("SELECT value FROM settings WHERE key=?", (key,))
        if row is None:
            if default is not None:
                return default
            return DEFAULT_SETTINGS.get(key, "")
        return str(row["value"])

    def get_int(self, key: str, default: int = 0) -> int:
        from .utils import to_int

        return to_int(self.get_setting(key, str(default)), default)

    def get_float(self, key: str, default: float = 0.0) -> float:
        from .utils import to_float

        return to_float(self.get_setting(key, str(default)), default)

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, str(value), now_str()),
        )

    def all_settings(self) -> Dict[str, str]:
        rows = self.query("SELECT key, value FROM settings ORDER BY key")
        merged = dict(DEFAULT_SETTINGS)
        merged.update({r["key"]: r["value"] for r in rows})
        return merged

    # ------------------------------------------------------------ 日志
    def log(self, action: str, detail: str = "", username: str = "") -> None:
        self.execute(
            "INSERT INTO operation_logs(ts, username, action, detail) VALUES(?,?,?,?)",
            (now_str(), username, action, detail),
        )

    # ------------------------------------------------------------ 维护
    def reset(self, *, recreate_spaces: bool = True) -> None:
        """清空业务数据（保留表结构），重新写入默认值。"""
        tables = (
            "parking_records", "blacklist", "members", "vehicles",
            "operation_logs", "parking_spaces", "users", "settings",
        )
        with self.transaction() as conn:
            for table in tables:
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence WHERE name IN (%s)"
                         % ",".join("?" * len(tables)), tables)
        self.seed_defaults()


# ------------------------------------------------------------------ 全局单例
_db: Optional[Database] = None


def get_db(path: Path | str | None = None) -> Database:
    """获取全局数据库对象（首次调用时建表）。"""
    global _db
    if _db is None or (path is not None and Path(path) != _db.path):
        _db = Database(path or DB_PATH)
        _db.init_schema()
    return _db


def set_db(database: Database) -> None:
    """替换全局数据库对象（测试时使用内存库）。"""
    global _db
    _db = database
