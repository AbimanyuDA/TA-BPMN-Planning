"""Writes an experiment's results as JSON (for analysis) and a Markdown table (for the thesis)."""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import REPO_ROOT

RESULTS = REPO_ROOT / "eval" / "results"


def save(experiment: str, data: dict[str, Any], table: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    meta = {"experiment": experiment, "created_at": stamp, "commit": _commit()}
    json_path = RESULTS / f"{experiment}-{stamp}.json"
    json_path.write_text(json.dumps({**meta, **data}, indent=2, default=str) + "\n")
    (RESULTS / f"{experiment}-{stamp}.md").write_text(
        f"# {experiment.upper()} results\n\n{stamp} UTC, commit {meta['commit']}\n\n{table}\n"
    )
    return json_path


def markdown_table(headers: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
