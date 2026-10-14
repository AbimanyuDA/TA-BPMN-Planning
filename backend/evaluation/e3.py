"""E3: how good are the plans? Compared with what implementing each scenario really changed.

Ground truth per scenario is the set of files changed when the scenario was implemented for real
on a branch of the target project (`git diff --name-only`, recorded with `e3-truth`). Each
pipeline variant runs several times per scenario, since plans vary between runs:
- single-shot: retrieval and one model call for every layer (plain RAG);
- no-review: the full pipeline without the model's review (deterministic checks stay);
- full: the pipeline as the app runs it.
"""

import json
import statistics
import subprocess
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agents.planner.graph import Variant
from app.plans.models import Plan, PlanRequest
from evaluation.bpmn_edit import BpmnEdit
from evaluation.metrics import compare
from evaluation.scenarios import SCENARIOS
from evaluation.wiring import Services

VARIANTS: tuple[Variant, ...] = ("single-shot", "no-review", "full")


@dataclass(frozen=True)
class E3Scenario:
    id: str  # an E1 scenario id: its BPMN edit is the change to plan for
    expected_files: frozenset[str]
    source: str


def load_truth(path: Path) -> list[E3Scenario]:
    data = json.loads(path.read_text())
    return [
        E3Scenario(s["id"], frozenset(s.get("expected_files", [])), s.get("source", ""))
        for s in data["scenarios"]
    ]


def record_truth(path: Path, scenario: str, repo: Path, branch: str, base: str) -> list[str]:
    """Stores the files a branch changed against its base as the scenario's ground truth. Only
    reads the repository."""
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", f"{base}...{branch}"],
        capture_output=True,
        text=True,
        check=True,
    )
    files = sorted(line for line in result.stdout.splitlines() if line.strip())
    data = json.loads(path.read_text()) if path.exists() else {"scenarios": []}
    entries = [s for s in data["scenarios"] if s["id"] != scenario]
    entries.append(
        {"id": scenario, "expected_files": files, "source": f"{repo.name}:{base}...{branch}"}
    )
    data["scenarios"] = sorted(entries, key=lambda s: s["id"])
    path.write_text(json.dumps(data, indent=2) + "\n")
    return files


def plan_metrics(plan: Plan, expected: frozenset[str], seconds: float) -> dict[str, Any]:
    planned = {s.target.path for s in plan.steps}
    files = compare(expected, planned)
    dropped = Counter(d.what for d in plan.validation.dropped)
    kept = len(plan.steps)
    coverage = Counter(c.status for c in plan.checklist_coverage)
    return {
        "files": files.as_dict(),
        "steps": kept,
        "dropped": dict(dropped),
        "hallucination_rate": round(dropped["step"] / (kept + dropped["step"]), 4)
        if kept + dropped["step"]
        else None,
        "coverage": dict(coverage),
        "status": plan.status,
        "tokens": plan.run.input_tokens + plan.run.output_tokens,
        "calls": plan.run.calls,
        "seconds": round(seconds, 1),
        "planned_files": sorted(planned),
    }


async def run(
    services: Services,
    process_id: str,
    scenarios: Sequence[E3Scenario],
    variants: Sequence[Variant],
    repeats: int,
) -> dict[str, Any]:
    by_id = {s.id: s for s in SCENARIOS}
    process = await services.processes.get(process_id)
    baseline = await services.processes.xml(process_id, "baseline")
    previous_draft = await services.processes.xml(process_id, "draft") if process.draft else None
    runs: list[dict[str, Any]] = []
    try:
        for scenario in scenarios:
            if not scenario.expected_files:
                continue
            edit = BpmnEdit(baseline, process.bpmn_process_id)
            by_id[scenario.id].edit(edit)
            await services.processes.save_draft(process_id, edit.xml().decode())
            prepared = await services.plans.prepare(process_id, PlanRequest())
            for variant in variants:
                for attempt in range(1, repeats + 1):
                    started = time.monotonic()
                    plan = await services.plans.execute(prepared, lambda *_: None, variant=variant)
                    metrics = plan_metrics(
                        plan, scenario.expected_files, time.monotonic() - started
                    )
                    runs.append(
                        {"scenario": scenario.id, "variant": variant, "attempt": attempt, **metrics}
                    )
                    print(
                        f"{scenario.id} {variant} #{attempt}: "
                        f"F1 {metrics['files']['f1']} in {metrics['seconds']} s",
                        flush=True,
                    )
    finally:
        if previous_draft is not None:
            await services.processes.save_draft(process_id, previous_draft)
        else:
            await services.processes.discard_draft(process_id)
    return {"runs": runs, "summary": summarise(runs)}


def summarise(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for variant in dict.fromkeys(r["variant"] for r in runs):
        mine = [r for r in runs if r["variant"] == variant]

        def stats(values: list[float]) -> dict[str, float | None]:
            if not values:
                return {"mean": None, "sd": None}
            sd = statistics.stdev(values) if len(values) > 1 else 0.0
            return {"mean": round(statistics.fmean(values), 4), "sd": round(sd, 4)}

        rows.append(
            {
                "variant": variant,
                "runs": len(mine),
                "file_precision": stats(
                    [r["files"]["precision"] for r in mine if r["files"]["precision"] is not None]
                ),
                "file_recall": stats(
                    [r["files"]["recall"] for r in mine if r["files"]["recall"] is not None]
                ),
                "file_f1": stats([r["files"]["f1"] for r in mine if r["files"]["f1"] is not None]),
                "hallucination_rate": stats(
                    [r["hallucination_rate"] for r in mine if r["hallucination_rate"] is not None]
                ),
                "missing_items": stats([r["coverage"].get("missing", 0) for r in mine]),
                "tokens": stats([r["tokens"] for r in mine]),
                "seconds": stats([r["seconds"] for r in mine]),
            }
        )
    return rows
