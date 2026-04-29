import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "wallet.db")


def _conn() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH, check_same_thread=False)


@contextmanager
def get_db() -> Any:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = _conn()
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with get_db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT,
                home_ccy TEXT NOT NULL,
                dest_ccy TEXT NOT NULL,
                rate REAL NOT NULL,
                balance_home REAL NOT NULL,
                balance_dest REAL NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(telegram_id)
            );
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trip_id INTEGER NOT NULL,
                amount_dest REAL NOT NULL,
                amount_home REAL NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (trip_id) REFERENCES trips(id)
            );
            CREATE INDEX IF NOT EXISTS idx_trips_user ON trips (user_id);
            CREATE INDEX IF NOT EXISTS idx_exp_trip ON expenses (trip_id);
            """
        )


def ensure_user(telegram_id: int) -> None:
    with get_db() as c:
        c.execute(
            "INSERT OR IGNORE INTO users (telegram_id) VALUES (?)", (telegram_id,)
        )


def set_active_trip(telegram_id: int, trip_id: int) -> bool:
    with get_db() as c:
        cur = c.execute("SELECT 1 FROM trips WHERE id = ? AND user_id = ?", (trip_id, telegram_id))
        if not cur.fetchone():
            return False
        c.execute("UPDATE trips SET is_active = 0 WHERE user_id = ?", (telegram_id,))
        c.execute(
            "UPDATE trips SET is_active = 1 WHERE id = ? AND user_id = ?",
            (trip_id, telegram_id),
        )
        return True


def add_trip(
    telegram_id: int,
    title: str,
    home_ccy: str,
    dest_ccy: str,
    rate: float,
    balance_home: float,
    balance_dest: float,
) -> int:
    ensure_user(telegram_id)
    with get_db() as c:
        c.execute("UPDATE trips SET is_active = 0 WHERE user_id = ?", (telegram_id,))
        now = datetime.now(timezone.utc).isoformat()
        cur = c.execute(
            """
            INSERT INTO trips (user_id, title, home_ccy, dest_ccy, rate, balance_home, balance_dest, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (telegram_id, title, home_ccy, dest_ccy, rate, balance_home, balance_dest, now),
        )
        return int(cur.lastrowid)


def get_active_trip(telegram_id: int) -> Optional[dict]:
    with get_db() as c:
        r = c.execute(
            """
            SELECT * FROM trips
            WHERE user_id = ? AND is_active = 1
            LIMIT 1
            """,
            (telegram_id,),
        ).fetchone()
        if not r:
            return None
        return dict(r)


def list_trips(telegram_id: int) -> list[dict]:
    with get_db() as c:
        rows = c.execute(
            "SELECT * FROM trips WHERE user_id = ? ORDER BY id DESC", (telegram_id,)
        ).fetchall()
        return [dict(x) for x in rows]


def get_trip(telegram_id: int, trip_id: int) -> Optional[dict]:
    with get_db() as c:
        r = c.execute(
            "SELECT * FROM trips WHERE id = ? AND user_id = ?",
            (trip_id, telegram_id),
        ).fetchone()
        return dict(r) if r else None


def update_trip_rate(telegram_id: int, trip_id: int, new_rate: float) -> bool:
    """Синхрон: balance_home = balance_dest * new_rate."""
    t = get_trip(telegram_id, trip_id)
    if not t:
        return False
    with get_db() as c:
        bh = t["balance_dest"] * new_rate
        c.execute(
            "UPDATE trips SET rate = ?, balance_home = ? WHERE id = ? AND user_id = ?",
            (new_rate, bh, trip_id, telegram_id),
        )
    return True


def apply_expense(telegram_id: int, trip_id: int, amount_dest: float) -> bool:
    t = get_trip(telegram_id, trip_id)
    if not t:
        return False
    amount_home = amount_dest * float(t["rate"])
    nh = t["balance_home"] - amount_home
    nd = t["balance_dest"] - amount_dest
    if nd < -1e-6 or nh < -1e-6:
        return False
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as c:
        c.execute(
            "UPDATE trips SET balance_home = ?, balance_dest = ? WHERE id = ? AND user_id = ?",
            (nh, nd, trip_id, telegram_id),
        )
        c.execute(
            """
            INSERT INTO expenses (trip_id, amount_dest, amount_home, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (trip_id, amount_dest, amount_home, now),
        )
    return True


def get_expense_history(telegram_id: int, trip_id: int, limit: int = 30) -> list[dict]:
    t = get_trip(telegram_id, trip_id)
    if not t:
        return []
    with get_db() as c:
        rows = c.execute(
            """
            SELECT * FROM expenses WHERE trip_id = ? ORDER BY id DESC LIMIT ?
            """,
            (trip_id, limit),
        ).fetchall()
        return [dict(x) for x in rows]
