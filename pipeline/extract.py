import csv
import datetime
from pathlib import Path

ORDER_COLUMNS = ["order_id", "customer_id", "status", "currency", "amount", "updated_at"]


class SourceMissing(Exception):
    pass


def source_path(raw_dir: Path, day: datetime.date) -> Path:
    return raw_dir / "orders" / f"{day.isoformat()}.csv"


def extract(raw_dir: Path, day: datetime.date) -> list[dict]:
    """Read the raw orders export for one day. Rows come back as plain strings."""
    path = source_path(raw_dir, day)
    if not path.exists():
        raise SourceMissing(str(path))
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = set(ORDER_COLUMNS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        return [{col: (row[col] or "").strip() for col in ORDER_COLUMNS} for row in reader]
