import datetime
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

VALID_STATUSES = {"placed", "paid", "shipped", "cancelled", "refunded"}


@dataclass(frozen=True)
class Order:
    order_id: str
    customer_id: str
    status: str
    currency: str
    amount_cents: int
    updated_at: datetime.datetime
    order_date: datetime.date


@dataclass
class TransformResult:
    orders: list[Order] = field(default_factory=list)
    rejects: list[tuple[dict, str]] = field(default_factory=list)
    duplicates_dropped: int = 0

    @property
    def reject_ratio(self) -> float:
        total = len(self.orders) + len(self.rejects) + self.duplicates_dropped
        return len(self.rejects) / total if total else 0.0


def parse_row(row: dict, currencies: frozenset[str]) -> Order:
    if not row["order_id"]:
        raise ValueError("missing order_id")
    if not row["customer_id"]:
        raise ValueError("missing customer_id")
    status = row["status"].lower()
    if status not in VALID_STATUSES:
        raise ValueError(f"unknown status {row['status']!r}")
    currency = row["currency"].strip().upper()
    if currency not in currencies:
        raise ValueError(f"unsupported currency {row['currency']!r}")
    try:
        amount = Decimal(row["amount"])
    except InvalidOperation:
        raise ValueError(f"bad amount {row['amount']!r}")
    if amount < 0:
        raise ValueError("negative amount")
    try:
        updated_at = datetime.datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"bad updated_at {row['updated_at']!r}")
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=datetime.timezone.utc)
    updated_at = updated_at.astimezone(datetime.timezone.utc)
    return Order(
        order_id=row["order_id"],
        customer_id=row["customer_id"],
        status=status,
        currency=currency,
        amount_cents=int((amount * 100).quantize(Decimal("1"))),
        updated_at=updated_at,
        order_date=updated_at.date(),
    )


def transform(rows: list[dict], currencies: frozenset[str]) -> TransformResult:
    """Validate rows, then keep only the latest version of each order."""
    result = TransformResult()
    latest: dict[str, Order] = {}
    for row in rows:
        try:
            order = parse_row(row, currencies)
        except ValueError as exc:
            result.rejects.append((row, str(exc)))
            continue
        current = latest.get(order.order_id)
        if current is not None:
            result.duplicates_dropped += 1
            if order.updated_at <= current.updated_at:
                continue
        latest[order.order_id] = order
    result.orders = sorted(latest.values(), key=lambda o: o.order_id)
    return result
