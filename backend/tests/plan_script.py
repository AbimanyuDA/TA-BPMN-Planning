"""A scripted planning model for tests and the browser e2e backend. It plans only with what its
prompt shows: the evidence ids and paths listed there, so its output passes the validator the way
a well-behaved model's would."""

import re
from typing import Any

from app.agents.planner.answers import (
    AnalystAnswer,
    DraftStep,
    ImpactItem,
    PlannerAnswer,
    ReviewAnswer,
)

_EVIDENCE = re.compile(r"^\[(E\d+)\] (\w+) · (\w+) · ([^:]+):(\d+)-(\d+)", re.M)
_CHANGE = re.compile(r"^- (C\d+) \(", re.M)
_ANALYST_CHANGE = re.compile(r"^Change (C\d+) ", re.M)
_FOLDERS = re.compile(r"^- (\w+): (.+)$", re.M)


def answer(schema: Any, messages: list[Any]) -> Any:
    prompt = messages[-1].content
    evidence = _EVIDENCE.findall(prompt)
    if schema is AnalystAnswer:
        return AnalystAnswer(
            items=[
                ImpactItem(
                    layer=layer, action="MODIFY", path=path, reason="Extend it.", evidence=[eid]
                )  # type: ignore[arg-type]
                for eid, _, layer, path, _, _ in evidence
                if layer in ("api", "ui", "db", "usecase", "state", "style", "test")
            ][:4],
            assumptions=["The budget limit is configured per company."],
        )
    if schema is PlannerAnswer:
        layers = messages[0].content.split("layers (")[1].split(")")[0].split(", ")
        changes = _CHANGE.findall(prompt) or ["C1"]
        steps = []
        for eid, _, layer, path, _, _ in evidence:
            if layer in layers and not any(s.path == path for s in steps):
                steps.append(_step(changes[0], layer, "MODIFY", path, [eid]))
        if "db" in layers:
            folders = dict(_FOLDERS.findall(prompt))
            folder = (folders.get("db") or "backend/migrations").split(" (latest")[0].strip()
            steps.append(
                _step(changes[0], "db", "CREATE", f"{folder}/000099_budget_check.up.sql", [])
            )
        return PlannerAnswer(steps=steps, risks=["Existing requests have no budget status."])
    return ReviewAnswer(
        summary="Langkah untuk menambah pemeriksaan anggaran.", passed_checks=["XOR"]
    )


def _step(change: str, layer: str, action: str, path: str, evidence: list[str]) -> DraftStep:
    return DraftStep(
        change_ids=[change],
        layer=layer,  # type: ignore[arg-type]
        action=action,  # type: ignore[arg-type]
        path=path,
        title=f"{action.title()} {path.rsplit('/', 1)[-1]} for the budget check",
        description="Add the budget check.",
        rationale="The new task sits between submit and review.",
        evidence=evidence,
        code_language="sql" if path.endswith(".sql") else "go",
        code_sketch="-- sketch" if path.endswith(".sql") else "// sketch",
        acceptance_criteria=["A request over budget cannot be reviewed."],
        checklist_items=[],
        confidence=0.7,
    )
