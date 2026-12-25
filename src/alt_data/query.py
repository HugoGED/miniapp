import argparse
import sys
from collections.abc import Iterable, Sequence
from dataclasses import astuple, dataclass, fields
from decimal import Decimal
from pathlib import Path

import duckdb

from alt_data.models import RetailEvent

# Grouping by currency keeps amounts in different currencies from being added.
SUMMARIZE_BY_STORE = """
SELECT store_id, currency, COUNT(*), SUM(quantity), SUM(price * quantity)
FROM retail_events
GROUP BY store_id, currency
ORDER BY store_id, currency
"""

# event_time is returned as text because fetching TIMESTAMPTZ requires pytz.
LIST_EVENTS = """
SELECT event_id,
       strftime(event_time AT TIME ZONE 'UTC', '%Y-%m-%dT%H:%M:%S.%fZ'),
       store_id, sku, quantity, price, currency
FROM retail_events
WHERE $store_id::VARCHAR IS NULL OR store_id = $store_id
ORDER BY retail_events.event_time, event_id
"""
EVENT_COLUMNS = (
    "event_id",
    "event_time",
    "store_id",
    "sku",
    "quantity",
    "price",
    "currency",
)


@dataclass(frozen=True)
class StoreSummary:
    store_id: str
    currency: str
    events: int
    units: int
    revenue: Decimal


def summarize_by_store(database: Path) -> list[StoreSummary]:
    with duckdb.connect(str(database), read_only=True) as connection:
        rows = connection.execute(SUMMARIZE_BY_STORE).fetchall()
    return [StoreSummary(*row) for row in rows]


def list_events(database: Path, store_id: str | None = None) -> list[RetailEvent]:
    with duckdb.connect(str(database), read_only=True) as connection:
        rows = connection.execute(LIST_EVENTS, {"store_id": store_id}).fetchall()
    return [
        RetailEvent.model_validate(dict(zip(EVENT_COLUMNS, row, strict=True)))
        for row in rows
    ]


def print_table(header: Iterable[str], rows: Sequence[Iterable[object]]) -> None:
    print(*header, sep="\t")
    for row in rows:
        print(*row, sep="\t")
    if not rows:
        print("no matching events", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read retail events from DuckDB.")
    parser.add_argument("database", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("summary", help="sales per store and currency")
    events_parser = commands.add_parser("events", help="saved events, oldest first")
    events_parser.add_argument("--store", help="only show this store_id")
    args = parser.parse_args(argv)

    try:
        if args.command == "summary":
            summaries = summarize_by_store(args.database)
            print_table(
                [field.name for field in fields(StoreSummary)],
                [astuple(summary) for summary in summaries],
            )
        else:
            events = list_events(args.database, args.store)
            print_table(
                EVENT_COLUMNS,
                [event.model_dump(mode="json").values() for event in events],
            )
    except duckdb.Error as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
