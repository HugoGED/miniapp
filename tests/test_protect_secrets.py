import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[1] / ".claude" / "hooks" / "protect_secrets.py"


def run_hook(tool_input: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps({"tool_name": "Edit", "tool_input": tool_input}),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "secrets.json",
        "C:\\project\\.env",
        "/project/config/secrets.yaml",
        ".ENV",
    ],
)
def test_protected_file_is_blocked_with_a_clear_message(path: str) -> None:
    result = run_hook({"file_path": path})
    assert result.returncode == 2
    assert "Blocked" in result.stderr
    assert path in result.stderr


def test_protected_notebook_is_blocked() -> None:
    assert run_hook({"notebook_path": "secrets.ipynb"}).returncode == 2


@pytest.mark.parametrize(
    "path", ["src/alt_data/ingest.py", "environment.py", "my_secrets.py", ".envrc"]
)
def test_other_files_are_allowed(path: str) -> None:
    result = run_hook({"file_path": path})
    assert (result.returncode, result.stderr) == (0, "")
