"""Cross-layer checks that need no model: values the code would write that the database refuses.

A new BPMN step usually brings a new status. When a table limits a column with
`CHECK (status IN ('DRAFT', 'SUBMITTED', ...))`, writing a new value fails at runtime unless a
migration widens the constraint. Models miss this easily; a regex over the DDL and the sketches
does not.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.plans.models import Evidence, Finding, Step

_CHECK_IN = re.compile(r"CHECK\s*\(\s*(\w+)\s+IN\s*\(([^)]{0,2000})\)", re.IGNORECASE)
_TABLE = re.compile(
    r"(?:CREATE|ALTER)\s+TABLE\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?(\w+)", re.IGNORECASE
)
_QUOTED = re.compile(r"'([^']*)'")


@dataclass(frozen=True)
class Allowed:
    table: str | None
    column: str
    values: frozenset[str]
    where: str  # path:line of the constraint


def allowed_values(evidence: Iterable[Evidence]) -> list[Allowed]:
    found: dict[tuple[str | None, str], Allowed] = {}
    for e in evidence:
        for match in _CHECK_IN.finditer(e.quote):
            tables = _TABLE.findall(e.quote[: match.start()])
            line = e.start_line + e.quote.count("\n", 0, match.start())
            key = (tables[-1] if tables else None, match.group(1).lower())
            found[key] = Allowed(
                table=key[0],
                column=key[1],
                values=frozenset(_QUOTED.findall(match.group(2))),
                where=f"{e.path}:{line}",
            )
    return list(found.values())


def unknown_values(steps: Sequence[Step], allowed: Sequence[Allowed]) -> list[Finding]:
    """A high finding for each value a sketch writes to a constrained column that no constraint
    allows and no migration step in the plan adds."""
    migrations = " ".join(
        s.code_sketch.content
        for s in steps
        if s.layer == "db" and s.target.path.endswith(".sql") and s.code_sketch
    )
    findings: list[Finding] = []
    reported: set[tuple[str, str]] = set()
    for column in {a.column for a in allowed}:
        permitted = {v for a in allowed if a.column == column for v in a.values}
        assignment = re.compile(
            rf"\b{re.escape(column)}\b\s*(?:=|:=|:)\s*[\"'`]([A-Z][A-Z0-9_]{{1,60}})[\"'`]",
            re.IGNORECASE,
        )
        for step in steps:
            if not step.code_sketch or step.target.path.endswith(".sql"):
                continue
            for value in assignment.findall(step.code_sketch.content):
                if value in permitted or f"'{value}'" in migrations or (column, value) in reported:
                    continue
                reported.add((column, value))
                limits = [a for a in allowed if a.column == column]
                where = ", ".join(f"{a.table or '?'}.{a.column} ({a.where})" for a in limits)
                findings.append(
                    Finding(
                        severity="high",
                        message=(
                            f"{step.id} writes {column} = '{value}', which the CHECK constraint on "
                            f"{where} does not allow. Add a migration that widens the constraint "
                            "(and its down migration)."
                        ),
                        step_ids=(step.id,),
                        layer="db",
                    )
                )
    return findings
