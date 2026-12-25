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

## Checks

```powershell
pytest
mypy .
ruff check .
ruff format --check .
```
