import datetime
import sqlite3


class VerificationFailed(Exception):
    pass


def verify(conn: sqlite3.Connection, day: datetime.date, expected_rows: int) -> None:
    load_date = day.isoformat()
    (actual,) = conn.execute("SELECT COUNT(*) FROM fact_orders WHERE load_date = ?", (load_date,)).fetchone()
    if actual > expected_rows:
        raise VerificationFailed(f"{load_date}: {actual} rows in warehouse, expected at most {expected_rows}")
    (run,) = conn.execute("SELECT COUNT(*) FROM load_runs WHERE load_date = ?", (load_date,)).fetchone()
    if run != 1:
        raise VerificationFailed(f"{load_date}: no load_runs entry")
    (bad,) = conn.execute(
        "SELECT COUNT(*) FROM fact_orders WHERE load_date = ? AND (customer_id = '' OR amount_cents < 0)",
        (load_date,),
    ).fetchone()
    if bad:
        raise VerificationFailed(f"{load_date}: {bad} rows failed integrity checks")
