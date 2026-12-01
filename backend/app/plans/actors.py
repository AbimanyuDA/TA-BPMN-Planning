"""Lanes are actors (SEM-03). A lane added to one process for an actor that another process of the
project already has (Karyawan, Atasan) is not a new role in the system, and the system lane is the
app itself. Asking for a role there made every newly drawn process plan its own role migration."""

from collections.abc import Iterable
from dataclasses import replace

from app.diff.changes import Change

SYSTEM_LANES = frozenset({"sistem", "system", "aplikasi", "app", "application"})


def norm(name: str) -> str:
    return " ".join(name.lower().split())


def with_known_actors(changes: Iterable[Change], known: set[str]) -> tuple[Change, ...]:
    return tuple(
        replace(change, checklist=(), details={**change.details, "known_actor": True})
        if change.type == "LANE_ADDED"
        and (norm(str(change.details.get("lane", ""))) in known | SYSTEM_LANES)
        else change
        for change in changes
    )
