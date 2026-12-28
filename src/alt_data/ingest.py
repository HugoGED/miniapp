import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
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

# Takes the same values as INSERT_EVENT. DuckDB compares them, so 19.9 equals
# 19.90 and the same moment in another time zone is equal.
FIND_SAME_EVENT = """
SELECT 1
FROM retail_events
WHERE event_id = ? AND event_time = ? AND store_id = ? AND sku = ?
  AND quantity = ? AND price = ? AND currency = ?
"""


@dataclass(frozen=True)
class IngestResult:
    inserted: int
    duplicates: int
    conflicts: list[str]
    bad_rows: list[str]


def describe(error: ValidationError) -> str:
    return "; ".join(
        ": ".join([*map(str, detail["loc"]), detail["msg"]])
        for detail in error.errors()
    )


def ingest(source: Path, database: Path) -> IngestResult:
    inserted = 0
    duplicates = 0
    conflicts: list[str] = []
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
            values = [
                event.event_id,
                event.event_time,
                event.store_id,
                event.sku,
                event.quantity,
                # DuckDB would store Decimal("1E+2") as 1.00, so write out the cents.
                event.price.quantize(Decimal("0.01")),
                event.currency,
            ]
            if connection.execute(INSERT_EVENT, values).fetchone():
                inserted += 1
            elif connection.execute(FIND_SAME_EVENT, values).fetchone():
                duplicates += 1
            else:
                conflicts.append(
                    f"line {number}: event_id {event.event_id!r} "
                    "is already stored with different data"
                )
        connection.commit()

    return IngestResult(inserted, duplicates, conflicts, bad_rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load retail events into DuckDB.")
    parser.add_argument("source", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args(argv)

    result = ingest(args.source, args.database)
    print(
        f"inserted: {result.inserted}, duplicates: {result.duplicates}, "
        f"conflicts: {len(result.conflicts)}, bad rows: {len(result.bad_rows)}"
    )
    for message in result.conflicts + result.bad_rows:
        print(message, file=sys.stderr)
    return 1 if result.bad_rows else 0


if __name__ == "__main__":
    sys.exit(main())
