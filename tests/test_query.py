import json
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from alt_data.ingest import ingest
from alt_data.query import StoreSummary, list_events, main, summarize_by_store

SAMPLE_FILE = Path(__file__).parents[1] / "data" / "sample_retail_events.jsonl"
SUMMARY_HEADER = "store_id\tcurrency\tevents\tunits\trevenue\n"


def make_database(tmp_path: Path, *events: dict[str, object]) -> Path:
    defaults: dict[str, object] = {
        "event_time": "2026-12-01T09:15:00Z",
        "store_id": "store-01",
        "sku": "SKU-1001",
        "quantity": 1,
        "price": "1.00",
        "currency": "USD",
    }
    source = tmp_path / "events.jsonl"
    source.write_text(
        "\n".join(json.dumps({**defaults, **event}) for event in events),
        encoding="utf-8",
    )
    database = tmp_path / "retail.duckdb"
    assert ingest(source, database).inserted == len(events)
    return database


def test_sample_summary(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    ingest(SAMPLE_FILE, database)
    assert summarize_by_store(database) == [
        StoreSummary("store-01", "USD", 5, 15, Decimal("374.05")),
        StoreSummary("store-02", "USD", 4, 14, Decimal("362.19")),
        StoreSummary("store-03", "USD", 3, 23, Decimal("127.05")),
    ]


def test_currencies_never_share_a_row_or_total(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = make_database(
        tmp_path,
        {"event_id": "a", "price": "10.00", "currency": "USD"},
        {"event_id": "b", "price": "500", "currency": "JPY", "quantity": 2},
        {"event_id": "c", "price": "5.00", "currency": "USD"},
    )
    assert summarize_by_store(database) == [
        StoreSummary("store-01", "JPY", 1, 2, Decimal(1000)),
        StoreSummary("store-01", "USD", 2, 2, Decimal("15.00")),
    ]

    # The full output is compared so that a grand total could not slip in.
    assert main([str(database), "summary"]) == 0
    assert capsys.readouterr().out == (
        SUMMARY_HEADER
        + "store-01\tJPY\t1\t2\t1000.00\n"
        + "store-01\tUSD\t2\t2\t15.00\n"
    )


def test_revenue_is_an_exact_decimal(tmp_path: Path) -> None:
    database = make_database(
        tmp_path,
        {"event_id": "a", "price": "0.10", "quantity": 3},
        {"event_id": "b", "price": "0.20"},
    )
    [summary] = summarize_by_store(database)
    assert isinstance(summary.revenue, Decimal)
    assert summary.revenue == Decimal("0.50")


def test_order_does_not_depend_on_insert_order(tmp_path: Path) -> None:
    late = "2026-12-01T12:00:00Z"
    database = make_database(
        tmp_path,
        {"event_id": "d", "store_id": "store-02", "event_time": late},
        {"event_id": "c", "store_id": "store-01", "currency": "USD"},
        {"event_id": "a", "store_id": "store-02", "event_time": late},
        {"event_id": "b", "store_id": "store-01", "currency": "JPY"},
    )
    assert [event.event_id for event in list_events(database)] == ["b", "c", "a", "d"]
    assert [(s.store_id, s.currency) for s in summarize_by_store(database)] == [
        ("store-01", "JPY"),
        ("store-01", "USD"),
        ("store-02", "USD"),
    ]


def test_events_match_the_source_and_filter_by_store(tmp_path: Path) -> None:
    database = make_database(
        tmp_path,
        {"event_id": "a", "event_time": "2026-12-01T10:15:00.123456+01:00"},
        {"event_id": "b", "store_id": "store-02"},
    )
    [event] = list_events(database, "store-01")
    assert event.model_dump(mode="json") == {
        "event_id": "a",
        "event_time": "2026-12-01T09:15:00.123456Z",
        "store_id": "store-01",
        "sku": "SKU-1001",
        "quantity": 1,
        "price": "1.00",
        "currency": "USD",
    }


@pytest.mark.parametrize("store_id", ["unknown", "", "x' OR '1'='1"])
def test_unmatched_store_returns_nothing(tmp_path: Path, store_id: str) -> None:
    database = make_database(tmp_path, {"event_id": "a"})
    assert list_events(database, store_id) == []


def test_empty_table_is_an_empty_result(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = make_database(tmp_path)
    assert summarize_by_store(database) == []
    assert list_events(database) == []

    assert main([str(database), "summary"]) == 0
    output = capsys.readouterr()
    assert output.out == SUMMARY_HEADER
    assert output.err == "no matching events\n"


def test_unknown_database_is_an_error_and_is_not_created(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "missing.duckdb"
    with pytest.raises(duckdb.IOException):
        summarize_by_store(database)
    with pytest.raises(duckdb.IOException):
        list_events(database)

    assert main([str(database), "summary"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "database does not exist" in output.err
    assert not database.exists()


def test_database_without_the_table_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "other.duckdb"
    duckdb.connect(str(database)).close()
    with pytest.raises(duckdb.CatalogException):
        summarize_by_store(database)

    assert main([str(database), "events"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "retail_events does not exist" in output.err


def test_events_command_passes_the_store_filter(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = make_database(
        tmp_path, {"event_id": "a"}, {"event_id": "b", "store_id": "store-02"}
    )
    assert main([str(database), "events", "--store", "store-02"]) == 0
    assert capsys.readouterr().out == (
        "event_id\tevent_time\tstore_id\tsku\tquantity\tprice\tcurrency\n"
        "b\t2026-12-01T09:15:00Z\tstore-02\tSKU-1001\t1\t1.00\tUSD\n"
    )
