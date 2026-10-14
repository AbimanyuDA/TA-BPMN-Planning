import os
from pathlib import Path

MAX_SHOWN = 160


def shown(raw: str) -> str:
    """A path as it should appear in an error message: long input is cut, not echoed whole."""
    return raw if len(raw) <= MAX_SHOWN else f"{raw[:MAX_SHOWN]}…"


def normalized_absolute(raw: str) -> Path | None:
    """Collapses `.` and `..` lexically; None when the path is not absolute."""
    if not os.path.isabs(raw):
        return None
    return Path(os.path.normpath(raw))
