import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import duckdb
from pydantic import ValidationError

from alt_data.models import RetailEvent

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS retail_events (
    event_id   VARCHAR PRIMARY KEY,
    event_time TIMESTAMPTZ NOT NULL,
    store_id   VARCHAR NOT NULL,
    sku        VARCHAR NOT NULL,
    quantity   BIGINT NOT NULL,
    price      DECIMAL(12, 2) NOT NULL,
    currency   VARCHAR NOT NULL
)
"""

# Returns no row when the event_id is already stored.
INSERT_EVENT = """
INSERT INTO retail_events
    (event_id, event_time, store_id, sku, quantity, price, currency)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (event_id) DO NOTHING
RETURNING event_id
"""


@dataclass(frozen=True)
class IngestResult:
    inserted: int
    duplicates: int
    bad_rows: list[str]


def describe(error: ValidationError) -> str:
    return "; ".join(
        ": ".join([*map(str, detail["loc"]), detail["msg"]])
        for detail in error.errors()
    )


def ingest(source: Path, database: Path) -> IngestResult:
    inserted = 0
    duplicates = 0
    bad_rows: list[str] = []

    # Open the source first so a missing file does not leave an empty database.
    with (
        source.open(encoding="utf-8") as lines,
        duckdb.connect(str(database)) as connection,
    ):
        connection.execute(CREATE_TABLE)
        # If anything below raises, closing the connection rolls the load back.
        connection.begin()
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                event = RetailEvent.model_validate_json(line)
            except ValidationError as error:
                bad_rows.append(f"line {number}: {describe(error)}")
                continue
            row = connection.execute(
                INSERT_EVENT,
                [
                    event.event_id,
                    event.event_time,
                    event.store_id,
                    event.sku,
                    event.quantity,
                    event.price,
                    event.currency,
                ],
            ).fetchone()
            if row is None:
                duplicates += 1
            else:
                inserted += 1
        connection.commit()

    return IngestResult(inserted, duplicates, bad_rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load retail events into DuckDB.")
    parser.add_argument("source", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args(argv)

    result = ingest(args.source, args.database)
    print(
        f"inserted: {result.inserted}, duplicates: {result.duplicates}, "
        f"bad rows: {len(result.bad_rows)}"
    )
    for bad_row in result.bad_rows:
        print(bad_row, file=sys.stderr)
    return 1 if result.bad_rows else 0


if __name__ == "__main__":
    sys.exit(main())
