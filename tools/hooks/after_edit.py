"""Claude Code PostToolUse hook: after an edit, say what must be regenerated."""

from __future__ import annotations

import json
import sys

SIM = ("/src/msp/world/", "/src/msp/features/", "/src/msp/training/", "/src/msp/llm/", "/src/msp/lab/", "/configs/")


def main() -> int:
    path = (json.load(sys.stdin).get("tool_input") or {}).get("file_path", "")
    if "/contracts/" in path or "/src/msp/platform/" in path:
        print(
            "Contracts or the renderer changed: run `uv run msp validate && uv run msp render` and commit dags/, "
            "alerts/ and sql/trino/ with the change."
        )
    elif any(w in path for w in SIM):
        print(
            "Simulation code or settings changed: run `uv run pytest -q` and `uv run msp dev`; if the hash moved, "
            "run `uv run msp readme` and commit results/dev.json, README.md and docs/charts with the change."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
