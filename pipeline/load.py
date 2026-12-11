import datetime
import sqlite3
from pathlib import Path

from pipeline.transform import Order

SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_orders (
    order_id     TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL,
    status       TEXT NOT NULL,
    currency     TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    updated_at   TEXT NOT NULL,
    load_date    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_fact_orders_load_date ON fact_orders (load_date);

CREATE TABLE IF NOT EXISTS load_runs (
    load_date   TEXT PRIMARY KEY,
    row_count   INTEGER NOT NULL,
    rejects     INTEGER NOT NULL,
    finished_at TEXT NOT NULL
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def load(conn: sqlite3.Connection, day: datetime.date, orders: list[Order], rejects: int) -> int:
    """Replace everything loaded for `day` in one transaction.

    Delete-then-insert makes reruns idempotent. An order that changed on a
    later day is upserted, so it moves to that day's partition.
    """
    load_date = day.isoformat()
    with conn:
        conn.execute("DELETE FROM fact_orders WHERE load_date = ?", (load_date,))
        conn.executemany(
            """
            INSERT INTO fact_orders (order_id, customer_id, status, currency, amount_cents, updated_at, load_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET
                customer_id = excluded.customer_id,
                status = excluded.status,
                currency = excluded.currency,
                amount_cents = excluded.amount_cents,
                updated_at = excluded.updated_at,
                load_date = excluded.load_date
            WHERE excluded.updated_at >= fact_orders.updated_at
            """,
            [
                (o.order_id, o.customer_id, o.status, o.currency, o.amount_cents, o.updated_at.isoformat(), load_date)
                for o in orders
            ],
        )
        conn.execute(
            "INSERT OR REPLACE INTO load_runs (load_date, row_count, rejects, finished_at) VALUES (?, ?, ?, ?)",
            (load_date, len(orders), rejects, datetime.datetime.now(datetime.timezone.utc).isoformat()),
        )
    return len(orders)


def last_loaded_day(conn: sqlite3.Connection) -> datetime.date | None:
    row = conn.execute("SELECT MAX(load_date) FROM load_runs").fetchone()
    return datetime.date.fromisoformat(row[0]) if row and row[0] else None
