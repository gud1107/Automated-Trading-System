"""SQLite 기반 거래/신호/기회비용 로그. 통계 사이트(향후 웹 대시보드)의 데이터 소스."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    side TEXT NOT NULL,           -- BUY / SELL
    qty INTEGER NOT NULL,
    price REAL,
    order_no TEXT,
    reason TEXT,
    mode TEXT NOT NULL            -- demo / real
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    signal TEXT NOT NULL,
    reason TEXT,
    price_ref REAL
);

-- "매수각이었지만 못 산 종목": 신호는 났지만 리스크 제한(최대 보유수, 일일손실한도,
-- 예수금 부족 등)에 걸려 실제 주문으로 이어지지 못한 기회를 기록해 전략 튜닝에 사용.
CREATE TABLE IF NOT EXISTS missed_opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    reason_missed TEXT NOT NULL,
    price_ref REAL
);
"""


@contextmanager
def get_conn(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA)


def log_trade(
    db_path: Path, *, code: str, name: str, side: str, qty: int,
    price: float | None, order_no: str | None, reason: str, mode: str,
) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO trades (ts, code, name, side, qty, price, order_no, reason, mode) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), code, name, side, qty, price, order_no, reason, mode),
        )


def log_signal(db_path: Path, *, code: str, name: str, signal: str, reason: str, price_ref: float) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO signals (ts, code, name, signal, reason, price_ref) VALUES (?, ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), code, name, signal, reason, price_ref),
        )


def log_missed_opportunity(db_path: Path, *, code: str, name: str, reason_missed: str, price_ref: float) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO missed_opportunities (ts, code, name, reason_missed, price_ref) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), code, name, reason_missed, price_ref),
        )
