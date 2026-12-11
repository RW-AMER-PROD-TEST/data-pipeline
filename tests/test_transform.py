import datetime
from pathlib import Path

import pytest

from pipeline.config import Settings
from pipeline.extract import extract
from pipeline.transform import parse_row, transform

FIXTURES = Path(__file__).parent / "fixtures"
DAY = datetime.date(2026, 12, 1)


def run_transform():
    return transform(extract(FIXTURES, DAY), Settings().currencies)


def make_row(**overrides):
    row = {
        "order_id": "O-9001",
        "customer_id": "C-1",
        "status": "paid",
        "currency": "USD",
        "amount": "10.00",
        "updated_at": "2026-12-01T10:00:00Z",
    }
    row.update(overrides)
    return row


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


# --- INR support (change 261212-af7e21) ---


def test_r1_allowlist_contains_inr_and_existing_currencies():
    """R1: INR is on the same footing as USD, EUR and GBP in the hardcoded allowlist."""
    currencies = Settings().currencies
    assert isinstance(currencies, frozenset)
    assert currencies == frozenset({"USD", "EUR", "GBP", "INR"})


def test_r1_inr_order_is_kept_with_amount_cents():
    """R1: row with currency INR and amount 1499.50 is kept, currency INR, amount_cents 149950."""
    order = parse_row(make_row(currency="INR", amount="1499.50"), Settings().currencies)
    assert order.currency == "INR"
    assert order.amount_cents == 149950


def test_r1_inr_order_is_kept_by_transform():
    """R1: transform keeps the INR order and does not reject it."""
    result = transform([make_row(currency="INR", amount="1499.50")], Settings().currencies)
    assert result.rejects == []
    assert len(result.orders) == 1
    assert result.orders[0].currency == "INR"
    assert result.orders[0].amount_cents == 149950


def test_r2_lowercase_inr_is_stored_upper_case():
    """R2: currency inr is accepted and stored as INR."""
    order = parse_row(make_row(currency="inr"), Settings().currencies)
    assert order.currency == "INR"


def test_r2_upper_casing_applies_to_all_codes():
    """R2: upper-casing applies to all currency codes, not only INR."""
    currencies = Settings().currencies
    assert parse_row(make_row(currency="usd"), currencies).currency == "USD"
    assert parse_row(make_row(currency="Eur"), currencies).currency == "EUR"
    assert parse_row(make_row(currency="gbp"), currencies).currency == "GBP"
    assert parse_row(make_row(currency="iNr"), currencies).currency == "INR"


def test_r3_jpy_is_rejected_with_message():
    """R3: currency JPY is rejected with the message unsupported currency 'JPY'."""
    with pytest.raises(ValueError) as excinfo:
        parse_row(make_row(currency="JPY"), Settings().currencies)
    assert str(excinfo.value) == "unsupported currency 'JPY'"


def test_r3_jpy_lands_in_transform_rejects():
    """R3: transform records the JPY row in rejects with the unsupported currency reason."""
    row = make_row(currency="JPY")
    result = transform([row], Settings().currencies)
    assert result.orders == []
    assert result.rejects == [(row, "unsupported currency 'JPY'")]


def test_r4_whitespace_around_inr_is_trimmed_by_parse_row():
    """R4: currency ' inr ' (surrounding spaces) is accepted and stored as INR."""
    order = parse_row(make_row(currency=" inr "), Settings().currencies)
    assert order.currency == "INR"


def test_r4_whitespace_around_inr_is_trimmed_by_transform():
    """R4: transform accepts ' inr ' and stores the bare upper-case code INR."""
    result = transform([make_row(currency=" inr ", amount="1499.50")], Settings().currencies)
    assert result.rejects == []
    assert [o.currency for o in result.orders] == ["INR"]
    assert result.orders[0].amount_cents == 149950


@pytest.mark.parametrize("raw", [" INR", "INR ", "\tINR\t", "  usd  ", " Eur "])
def test_r4_surrounding_whitespace_is_trimmed_for_allowed_codes(raw):
    """R4: surrounding whitespace is trimmed before the check and the stored value is the bare code."""
    order = parse_row(make_row(currency=raw), Settings().currencies)
    assert order.currency == raw.strip().upper()


@pytest.mark.parametrize("value", ["Rs", "\u20b9"])
def test_r5_non_iso_values_are_rejected(value):
    """R5: Rs and the rupee sign are rejected with the unsupported currency reason and the value."""
    with pytest.raises(ValueError) as excinfo:
        parse_row(make_row(currency=value), Settings().currencies)
    message = str(excinfo.value)
    assert message.startswith("unsupported currency")
    assert message == f"unsupported currency {value!r}"


@pytest.mark.parametrize("value", ["Rs", "\u20b9"])
def test_r5_non_iso_values_land_in_transform_rejects(value):
    """R5: transform quarantines non-ISO currency values using the existing reason only."""
    row = make_row(currency=value)
    result = transform([row], Settings().currencies)
    assert result.orders == []
    assert result.rejects == [(row, f"unsupported currency {value!r}")]


def test_r6_lowercase_jpy_message_shows_typed_value():
    """R6: currency jpy is rejected with the message unsupported currency 'jpy'."""
    with pytest.raises(ValueError) as excinfo:
        parse_row(make_row(currency="jpy"), Settings().currencies)
    assert str(excinfo.value) == "unsupported currency 'jpy'"


def test_r6_lowercase_jpy_in_transform_rejects():
    """R6: transform reason for jpy keeps the value as typed."""
    row = make_row(currency="jpy")
    result = transform([row], Settings().currencies)
    assert result.rejects == [(row, "unsupported currency 'jpy'")]


@pytest.mark.parametrize("code", ["USD", "EUR", "GBP"])
def test_r7_existing_currencies_are_unchanged(code):
    """R7: USD, EUR and GBP are accepted and stored as before."""
    order = parse_row(make_row(currency=code), Settings().currencies)
    assert order.currency == code
    assert order.amount_cents == 1000
    assert order.status == "paid"
    assert order.order_id == "O-9001"


def test_r7_existing_currencies_pass_through_transform_without_rejects():
    """R7: a batch of USD, EUR and GBP rows is kept in full with no rejects."""
    rows = [
        make_row(order_id="O-1", currency="USD"),
        make_row(order_id="O-2", currency="EUR"),
        make_row(order_id="O-3", currency="GBP"),
    ]
    result = transform(rows, Settings().currencies)
    assert result.rejects == []
    assert [(o.order_id, o.currency) for o in result.orders] == [
        ("O-1", "USD"),
        ("O-2", "EUR"),
        ("O-3", "GBP"),
    ]


def test_r7_fixture_outcome_is_unchanged():
    """R7: the shared fixture still yields the same orders, rejects and ratio."""
    result = run_transform()
    assert len(result.orders) == 10
    assert len(result.rejects) == 4
    assert result.reject_ratio == 4 / 15


@pytest.mark.parametrize("code", ["USD", "EUR", "GBP", "INR"])
def test_r8_amount_cents_is_amount_times_100(code):
    """R8: amount 1499.50 gives amount_cents 149950 for existing currencies and INR alike."""
    order = parse_row(make_row(currency=code, amount="1499.50"), Settings().currencies)
    assert order.amount_cents == 149950
    assert isinstance(order.amount_cents, int)
