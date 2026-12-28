import json
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from alt_data.ingest import CREATE_TABLE, IngestResult, ingest, main

SAMPLE_FILE = Path(__file__).parents[1] / "data" / "sample_retail_events.jsonl"


# event_time is cast to text because fetching TIMESTAMPTZ requires pytz.
STORED_ROWS = "SELECT * REPLACE (event_time::VARCHAR AS event_time) FROM retail_events"


def event_line(**changes: object) -> str:
    event: dict[str, object] = {
        "event_id": "evt-001",
        "event_time": "2026-12-01T09:15:00Z",
        "store_id": "store-01",
        "sku": "SKU-1001",
        "quantity": 2,
        "price": "19.99",
        "currency": "USD",
    }
    return json.dumps({**event, **changes})


def write_source(tmp_path: Path, *lines: str) -> Path:
    source = tmp_path / "events.jsonl"
    source.write_text("\n".join(lines), encoding="utf-8")
    return source


def fetch_all(database: Path, query: str) -> list[tuple[object, ...]]:
    with duckdb.connect(str(database), read_only=True) as connection:
        return connection.execute(query).fetchall()


def test_sample_file_loads_exactly_and_can_be_reloaded(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"

    assert ingest(SAMPLE_FILE, database) == IngestResult(12, 1, [], [])
    assert ingest(SAMPLE_FILE, database) == IngestResult(0, 13, [], [])

    total = fetch_all(database, "SELECT SUM(price * quantity) FROM retail_events")
    assert total == [(Decimal("863.29"),)]


def test_stored_values_match_the_source(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    # 10:15 at +01:00 is 09:15 UTC.
    source = write_source(tmp_path, event_line(event_time="2026-12-01T10:15:00+01:00"))
    ingest(source, database)

    rows = fetch_all(
        database,
        """
        SELECT event_id, event_time = TIMESTAMPTZ '2026-12-01 09:15:00+00',
               store_id, sku, quantity, price, currency
        FROM retail_events
        """,
    )
    expected = ("evt-001", True, "store-01", "SKU-1001", 2, Decimal("19.99"), "USD")
    assert rows == [expected]


@pytest.mark.parametrize(
    "changes",
    [
        {"event_time": "2026-12-01T09:16:00Z"},
        {"store_id": "store-02"},
        {"sku": "SKU-1002"},
        {"quantity": 3},
        {"price": "5.00"},
        {"currency": "EUR"},
    ],
)
def test_conflicting_duplicate_is_reported_and_keeps_the_first_row(
    tmp_path: Path, changes: dict[str, object]
) -> None:
    database = tmp_path / "retail.duckdb"
    ingest(write_source(tmp_path, event_line()), database)
    before = fetch_all(database, STORED_ROWS)

    # The first row was stored by an earlier load.
    result = ingest(write_source(tmp_path, "", event_line(**changes)), database)

    conflict = "line 2: event_id 'evt-001' is already stored with different data"
    assert result == IngestResult(0, 0, [conflict], [])
    assert fetch_all(database, STORED_ROWS) == before


def test_conflict_within_one_file_is_reported(tmp_path: Path) -> None:
    source = write_source(
        tmp_path, event_line(), event_line(), event_line(price="5.00")
    )
    result = ingest(source, tmp_path / "retail.duckdb")

    assert (result.inserted, result.duplicates) == (1, 1)
    assert [conflict.split(":")[0] for conflict in result.conflicts] == ["line 3"]


def test_same_values_written_differently_are_not_a_conflict(tmp_path: Path) -> None:
    source = write_source(
        tmp_path,
        event_line(price="19.90"),
        event_line(price="19.9", event_time="2026-12-01T10:15:00+01:00"),
    )
    result = ingest(source, tmp_path / "retail.duckdb")
    assert result == IngestResult(1, 1, [], [])


def test_price_in_scientific_notation_is_stored_exactly(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    source = write_source(tmp_path, event_line(price="1E+2"), event_line(price="100"))

    assert ingest(source, database) == IngestResult(1, 1, [], [])
    assert fetch_all(database, "SELECT price FROM retail_events") == [(Decimal(100),)]


def test_bad_rows_are_reported_and_good_rows_are_kept(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    source = write_source(
        tmp_path,
        event_line(event_id="good-1"),
        "{not json",
        "",
        event_line(event_id="bad-price", price=19.99),
        '{"event_id": "missing-fields"}',
        event_line(event_id="good-2"),
    )

    result = ingest(source, database)

    assert (result.inserted, result.duplicates) == (2, 0)
    assert len(result.bad_rows) == 3
    assert result.bad_rows[0].startswith("line 2: Invalid JSON")
    assert result.bad_rows[1].startswith("line 4: price: ")
    assert result.bad_rows[2].startswith("line 5: event_time: Field required")
    ids = fetch_all(database, "SELECT event_id FROM retail_events ORDER BY event_id")
    assert ids == [("good-1",), ("good-2",)]


def test_huge_quantity_is_a_bad_row_and_does_not_stop_the_load(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    source = write_source(
        tmp_path,
        event_line(event_id="huge", quantity=10**30),
        event_line(event_id="good"),
    )

    result = ingest(source, database)

    assert result.inserted == 1
    assert len(result.bad_rows) == 1
    assert result.bad_rows[0].startswith("line 1: quantity: ")
    assert fetch_all(database, "SELECT event_id FROM retail_events") == [("good",)]


def test_empty_file_creates_an_empty_table(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    assert ingest(write_source(tmp_path), database) == IngestResult(0, 0, [], [])
    assert fetch_all(database, "SELECT * FROM retail_events") == []


def test_missing_source_does_not_create_a_database(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    with pytest.raises(FileNotFoundError):
        ingest(tmp_path / "missing.jsonl", database)
    assert not database.exists()


def test_unexpected_error_rolls_back_the_whole_load(tmp_path: Path) -> None:
    database = tmp_path / "retail.duckdb"
    # A stricter existing table makes the second insert fail inside DuckDB.
    strict_table = CREATE_TABLE.replace(
        "quantity   BIGINT NOT NULL", "quantity BIGINT CHECK (quantity < 10)"
    )
    assert strict_table != CREATE_TABLE
    with duckdb.connect(str(database)) as connection:
        connection.execute(strict_table)
    source = write_source(
        tmp_path, event_line(), event_line(event_id="evt-002", quantity=10)
    )

    with pytest.raises(duckdb.ConstraintException):
        ingest(source, database)
    assert fetch_all(database, "SELECT * FROM retail_events") == []


@pytest.mark.parametrize(("price", "exit_code"), [("19.99", 0), (19.99, 1)])
def test_exit_code_reports_bad_rows(
    tmp_path: Path, price: object, exit_code: int
) -> None:
    source = write_source(tmp_path, event_line(price=price))
    assert main([str(source), str(tmp_path / "retail.duckdb")]) == exit_code


def test_conflicts_are_printed_and_do_not_fail_the_load(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_source(tmp_path, event_line(), event_line(price="5.00"))

    assert main([str(source), str(tmp_path / "retail.duckdb")]) == 0

    output = capsys.readouterr()
    assert output.out == "inserted: 1, duplicates: 0, conflicts: 1, bad rows: 0\n"
    assert output.err == (
        "line 2: event_id 'evt-001' is already stored with different data\n"
    )
