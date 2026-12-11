import datetime
from pathlib import Path

from pipeline.config import Settings
from pipeline.extract import extract
from pipeline.transform import transform

FIXTURES = Path(__file__).parent / "fixtures"
DAY = datetime.date(2026, 12, 1)


def run_transform():
    return transform(extract(FIXTURES, DAY), Settings().currencies)


def test_rejects_bad_rows_with_reasons():
    reasons = sorted(reason for _, reason in run_transform().rejects)
    assert reasons == [
        "bad amount 'abc'",
        "missing customer_id",
        "unknown status 'lost'",
        "unsupported currency 'JPY'",
    ]


def test_keeps_latest_version_of_duplicate():
    result = run_transform()
    o1001 = next(o for o in result.orders if o.order_id == "O-1001")
    assert o1001.status == "paid"
    assert result.duplicates_dropped == 1


def test_normalises_amount_currency_and_timezone():
    orders = {o.order_id: o for o in run_transform().orders}
    assert orders["O-1002"].currency == "EUR"
    assert orders["O-1003"].amount_cents == 550
    assert orders["O-1003"].updated_at.hour == 9


def test_reject_ratio():
    result = run_transform()
    assert len(result.orders) == 10
    assert result.reject_ratio == 4 / 15
