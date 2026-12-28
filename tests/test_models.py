from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from alt_data.models import RetailEvent

SAMPLE_FILE = Path(__file__).parents[1] / "data" / "sample_retail_events.jsonl"

VALID_EVENT: dict[str, object] = {
    "event_id": "evt-001",
    "event_time": "2026-12-01T09:15:00Z",
    "store_id": "store-01",
    "sku": "SKU-1001",
    "quantity": 2,
    "price": "19.99",
    "currency": "USD",
}


def load_sample() -> list[RetailEvent]:
    lines = SAMPLE_FILE.read_text(encoding="utf-8").splitlines()
    return [RetailEvent.model_validate_json(line) for line in lines]


def assert_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as error:
        RetailEvent.model_validate({**VALID_EVENT, field: value})
    assert [e["loc"] for e in error.value.errors()] == [(field,)]


def test_sample_rows_all_validate_including_the_duplicate() -> None:
    ids = [event.event_id for event in load_sample()]
    first_ids = ["evt-001", "evt-002", "evt-003", "evt-002", "evt-004"]
    assert ids == first_ids + [f"evt-{number:03}" for number in range(5, 13)]


def test_line_total_is_exact() -> None:
    event = load_sample()[2]
    assert event.price * event.quantity == Decimal("0.30")


@pytest.mark.parametrize("price", ["19.99", Decimal("19.99"), "0.00"])
def test_exact_price_is_accepted(price: str | Decimal) -> None:
    event = RetailEvent.model_validate({**VALID_EVENT, "price": price})
    assert isinstance(event.price, Decimal)
    assert event.price == Decimal(price)


@pytest.mark.parametrize(
    "price",
    [
        19.99,
        20,
        True,
        "abc",
        "",
        "NaN",
        "Infinity",
        "-1.00",
        "19.999",
        "12345678901.00",
    ],
)
def test_bad_price_is_rejected(price: object) -> None:
    assert_rejected("price", price)


def test_json_number_price_is_rejected() -> None:
    line = SAMPLE_FILE.read_text(encoding="utf-8").splitlines()[0]
    unquoted = line.replace('"19.99"', "19.99")
    assert unquoted != line
    with pytest.raises(ValidationError, match="price must be a string or Decimal"):
        RetailEvent.model_validate_json(unquoted)


def test_largest_quantity_is_accepted() -> None:
    event = RetailEvent.model_validate({**VALID_EVENT, "quantity": 1_000_000})
    assert event.quantity == 1_000_000


@pytest.mark.parametrize("quantity", [0, -1, 1_000_001, "2", 1.5, True])
def test_bad_quantity_is_rejected(quantity: object) -> None:
    assert_rejected("quantity", quantity)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("event_id", ""),
        ("event_id", "   "),
        ("store_id", ""),
        ("sku", ""),
        ("event_time", "2026-12-01T09:15:00"),
        ("currency", "usd"),
        ("currency", "USDX"),
        ("unknown_field", "x"),
    ],
)
def test_other_bad_fields_are_rejected(field: str, value: object) -> None:
    assert_rejected(field, value)


@pytest.mark.parametrize("field", list(VALID_EVENT))
def test_missing_field_is_rejected(field: str) -> None:
    event = {key: value for key, value in VALID_EVENT.items() if key != field}
    with pytest.raises(ValidationError, match="Field required"):
        RetailEvent.model_validate(event)
