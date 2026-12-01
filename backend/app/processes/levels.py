"""Decomposition level of a process: L0 landscape, L1 business process, L2 lifecycle, L3 action.

The levels are the project's convention (TA-BPMN profile §3), not part of BPMN itself, so they are
read from how the files are organised: a `level-N` folder, a file name starting with `lN-`, or a
process id with an `-LN-` part (Simple-ERP's `P2P-L2-001`). The first that applies wins, and a
person can always set the level by hand.
"""

import re

LEVELS = (0, 1, 2, 3)
_FOLDER = re.compile(r"^level[-_ ]?([0-9])(?:$|[-_ ])", re.IGNORECASE)
_FILE = re.compile(r"^l([0-9])[-_]", re.IGNORECASE)
_PROCESS_ID = re.compile(r"(?:^|[-_])L([0-9])(?:$|[-_])")


def detect_level(source_path: str | None, bpmn_process_id: str) -> int | None:
    parts = (source_path or "").replace("\\", "/").split("/")
    for folder in reversed(parts[:-1]):
        if found := _FOLDER.match(folder):
            return _valid(found.group(1))
    if parts[-1] and (found := _FILE.match(parts[-1])):
        return _valid(found.group(1))
    if found := _PROCESS_ID.search(bpmn_process_id):
        return _valid(found.group(1))
    return None


def _valid(digit: str) -> int | None:
    level = int(digit)
    return level if level in LEVELS else None
