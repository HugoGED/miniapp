from pathlib import Path

import duckdb
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from alt_data.ingest import ingest
from alt_data.mcp_server import create_server

SAMPLE_FILE = Path(__file__).parents[1] / "data" / "sample_retail_events.jsonl"

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "retail.duckdb"
    ingest(SAMPLE_FILE, path)
    return path


async def call(database: Path, tool: str, **arguments: object) -> CallToolResult:
    async with Client(create_server(database), raise_exceptions=True) as client:
        return await client.call_tool(tool, arguments)


async def error_text(database: Path, sql: str) -> str:
    result = await call(database, "run_query", sql=sql)
    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


async def test_describe_tables(database: Path) -> None:
    result = await call(database, "describe_tables")
    assert not result.is_error
    assert result.structured_content == {
        "columns": ["table_name", "column_name", "data_type"],
        "rows": [
            ["retail_events", "event_id", "VARCHAR"],
            ["retail_events", "event_time", "TIMESTAMP WITH TIME ZONE"],
            ["retail_events", "store_id", "VARCHAR"],
            ["retail_events", "sku", "VARCHAR"],
            ["retail_events", "quantity", "BIGINT"],
            ["retail_events", "price", "DECIMAL(12,2)"],
            ["retail_events", "currency", "VARCHAR"],
        ],
        "truncated": False,
    }


async def test_values_are_exact_text_in_utc(database: Path) -> None:
    result = await call(
        database,
        "run_query",
        sql="""
            SELECT event_time, price * quantity AS total, NULL AS nothing
            FROM retail_events WHERE event_id = 'evt-003'
        """,
    )
    assert result.structured_content == {
        "columns": ["event_time", "total", "nothing"],
        "rows": [["2026-12-01 10:05:00+00", "0.30", None]],
        "truncated": False,
    }


@pytest.mark.parametrize(("count", "truncated"), [(200, False), (201, True)])
async def test_row_limit(database: Path, count: int, truncated: bool) -> None:
    result = await call(
        database, "run_query", sql=f"SELECT * FROM range({count}) ORDER BY 1"
    )
    assert result.structured_content is not None
    assert result.structured_content["rows"] == [[str(n)] for n in range(200)]
    assert result.structured_content["truncated"] is truncated


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE retail_events",
        "DELETE FROM retail_events",
        "SELECT 1; DROP TABLE retail_events",
        "SELECT 1; SELECT 2",
        "SET enable_external_access = true",
        "ATTACH 'other.duckdb'",
        "",
    ],
)
async def test_only_a_single_select_is_allowed(database: Path, sql: str) -> None:
    assert "exactly one SELECT" in await error_text(database, sql)
    with duckdb.connect(str(database), read_only=True) as connection:
        rows = connection.execute("SELECT COUNT(*) FROM retail_events").fetchall()
    assert rows == [(12,)]


async def test_a_select_cannot_read_other_files(database: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("hidden-value", encoding="utf-8")
    message = await error_text(database, f"SELECT * FROM read_text('{secret}')")
    assert "disabled by configuration" in message
    assert "hidden-value" not in message


async def test_sql_mistakes_are_explained(database: Path) -> None:
    assert "no_such_column" in await error_text(
        database, "SELECT no_such_column FROM retail_events"
    )
    assert "syntax error" in await error_text(database, "SELEC 1")


async def test_missing_database_is_an_error_and_is_not_created(tmp_path: Path) -> None:
    missing = tmp_path / "missing.duckdb"
    assert "does not exist" in await error_text(missing, "SELECT 1")
    assert not missing.exists()


async def test_loader_can_write_between_calls(database: Path, tmp_path: Path) -> None:
    async with Client(create_server(database), raise_exceptions=True) as client:
        await client.call_tool("run_query", {"sql": "SELECT 1"})
        assert ingest(SAMPLE_FILE, database).duplicates == 13
