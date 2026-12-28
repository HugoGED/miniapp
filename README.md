# miniapp

Small practice pipeline: loads mock retail events (JSONL) into DuckDB and
summarizes them. Prices are `Decimal` from input to query result.

## Setup

Needs Python 3.12+. Commands are for Windows PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e . --group dev
```

## Use

```powershell
python -m alt_data.ingest data/sample_retail_events.jsonl data/retail.duckdb
python -m alt_data.query data/retail.duckdb summary
python -m alt_data.query data/retail.duckdb events --store store-01
```

A repeated `event_id` is never stored twice: the first row is kept. Exact repeats
are counted as duplicates; repeats with different data are listed as conflicts.

## Ask Claude about the data

`.mcp.json` registers `retail-db`, a read-only MCP server with two tools:
`describe_tables` and `run_query`. Load some data first, start Claude Code in
this folder, and approve the server when asked. The paths in `.mcp.json` are for
Windows; on macOS or Linux, change the command to `.venv/bin/python`.

## Checks

```powershell
pytest
mypy .
ruff check .
ruff format --check .
```
