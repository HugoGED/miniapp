"""Claude Code PreToolUse hook: block edits to files that may hold secrets."""

import json
import sys
from fnmatch import fnmatchcase
from pathlib import PureWindowsPath

PROTECTED = (".env", ".env.*", "secrets.*")


def main() -> int:
    tool_input = json.load(sys.stdin)["tool_input"]
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    # PureWindowsPath accepts both / and \. Windows file names ignore case.
    name = PureWindowsPath(path).name.lower()
    if any(fnmatchcase(name, pattern) for pattern in PROTECTED):
        print(
            f"Blocked: {path} is a protected file ({', '.join(PROTECTED)}). "
            "Claude must not change it; ask the user to edit it by hand.",
            file=sys.stderr,
        )
        return 2  # Exit code 2 tells Claude Code to block the tool call.
    return 0


if __name__ == "__main__":
    sys.exit(main())
