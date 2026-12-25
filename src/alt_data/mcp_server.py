import argparse
from pathlib import Path

import duckdb
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

MAX_ROWS = 200

DESCRIBE_TABLES = """
SELECT table_name, column_name, data_type
FROM duckdb_columns()
WHERE NOT internal
ORDER BY table_name, column_index
"""


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[str | None]]
    truncated: bool


def select(database: Path, sql: str) -> QueryResult:
    try:
        statements = duckdb.extract_statements(sql)
        if [s.type for s in statements] != [duckdb.StatementType.SELECT]:
            raise ToolError("Send exactly one SELECT statement.")

        # Read-only does not stop a query from reading other files on this
        # computer, so external access is disabled as well.
        with duckdb.connect(
            str(database), read_only=True, config={"enable_external_access": "false"}
        ) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            connection.execute("SET lock_configuration = true")
            relation = connection.sql(sql).limit(MAX_ROWS + 1)
            # Text keeps DECIMAL values exact; JSON numbers would become floats.
            rows = relation.project("CAST(COLUMNS(*) AS VARCHAR)").fetchall()
            columns = relation.columns
    except duckdb.Error as error:
        raise ToolError(str(error)) from error

    return QueryResult(
        columns=columns,
        rows=[list(row) for row in rows[:MAX_ROWS]],
        truncated=len(rows) > MAX_ROWS,
    )


def create_server(database: Path) -> MCPServer:
    server = MCPServer("retail-db")

    @server.tool()
    def describe_tables() -> QueryResult:
        """List every table and column in the retail database, with data types."""
        return select(database, DESCRIBE_TABLES)

    @server.tool()
    def run_query(sql: str) -> QueryResult:
        """Run one read-only DuckDB SELECT. Returns at most 200 rows, as text.

        Prices are DECIMAL: do not cast them to DOUBLE or FLOAT. Never add
        amounts in different currencies; group by currency instead.
        """
        return select(database, sql)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve a DuckDB file over MCP.")
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    create_server(args.database).run()


if __name__ == "__main__":
    main()
