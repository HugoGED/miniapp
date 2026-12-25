# miniapp

Small pipeline that loads mock retail events (JSONL) into DuckDB.

## Stack
Python 3.12+, DuckDB, Pydantic v2, pytest, mypy, ruff.

## Rules
- Use `Decimal` for money, never `float`. Store it as `DECIMAL` in DuckDB.
- Validate all input with Pydantic v2 models before it reaches the database.
- Use parameterized SQL. Never build queries from values with f-strings or concatenation.
- Never hardcode credentials.
- Keep code simple: no abstraction, option or dependency until something needs it.

## Checks
Write a failing test first, then the fix. Work is done when all of these pass:

    pytest
    mypy .
    ruff check .
    ruff format --check .

## Git
- Run all checks before committing. Commit to `main`.
- Never commit databases, credentials or `.env` files. The repo is public.
