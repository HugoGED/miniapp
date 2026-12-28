# Failure log

What broke while adding sample rows and conflict reporting (2026-12-29).

## 1. A price of 100 was stored as 1.00

- **What happened:** loading the price `"1E+2"` (exactly 100) stored `1.00`.
  There was no error, and all 94 tests passed. The bug was already on `main`.
- **How it was found:** by loading the same price in two spellings after the
  tests were green. `1E+2` and `100` were reported as a conflict.
- **Cause:** the model accepts scientific notation, but DuckDB 1.5.6 reads a
  Python `Decimal` with a positive exponent incorrectly.
- **Fix:** `ingest.py` writes the price out to the cent before sending it to
  DuckDB. A test that failed before the fix now covers it.
- **Lesson:** using `Decimal` everywhere does not prove amounts stay exact.
  Test the value that comes back from the database, with unusual input.

## 2. Eight new sample rows broke 11 test cases

- **What happened:** valid new rows in `data/sample_retail_events.jsonl` made 11
  test cases fail in four files. The plan expected this.
- **Cause:** those tests check exact counts, IDs and totals from the sample file.
- **Fix:** the expected values were updated. The new totals were worked out
  separately, not copied from the failing test output.
- **Lesson:** a shared sample file is part of the tests. Copying the new output
  into a failing test would hide a real bug.

## Near miss: tests in a worktree can run the wrong code

- **What could have happened:** using the main folder's `.venv` inside the new
  worktree imported `alt_data` from the main folder. Tests would have checked
  the old code.
- **Cause:** `pip install -e .` points to one fixed folder.
- **Prevention:** the worktree got its own `.venv`, and `alt_data.__file__` was
  checked before any work started.
- **Lesson:** a worktree separates files, not the Python environment.
