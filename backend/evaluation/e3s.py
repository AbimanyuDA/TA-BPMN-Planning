"""E3-S: plans for the one-stack scenarios, with the full method and with the ablation.

For each scenario of eval/ground_truth/simple-cuti/studi-kasus-stack/e3s the draft BPMN is saved
on the evaluation project's L2 process, then the planner runs a few times in each
stack handling mode. Every plan is written next to the scenario's answer key, as JSON and as the
Markdown a person reads, so it can be judged against the key afterwards.

A run whose plan file already exists is skipped, so an interrupted run carries on where it
stopped. The process's draft is put back as it was at the end.
"""

import hashlib
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.diff.matcher import StackHandling
from app.graphstore.driver import GraphStore
from app.plans.markdown import render
from app.plans.models import PlanRequest
from evaluation import stacks, wiring
from evaluation.runlock import exclusive

ROOT = stacks.KEY / "e3s"
SCENARIOS = ("12-e3s-kalender-tim", "13-e3s-dokumen-cuti-khusus", "14-e3s-cuti-panjang-singkat")
# Not looked at while the impact rules were revised (docs/plans/m22-checklist-leaks.md); their keys
# were locked before their first plan. Their drafts live in their own folders, so E1-S and E2-S
# keep the stack case study's models. Iteration 4 (docs/plans/m24-rantai-frontend.md) revised the
# rules looking at 15 and 16 too, so they became development data and 17 and 18 took their place.
# Iteration 5 (docs/plans/m25-konteks-alur.md) did the same to 17 and 18; 19 and 20 were made after
# its rules were frozen.
HELD_OUT_V3 = ("15-e3s-serah-terima", "16-e3s-pengganti-atau-catatan")
HELD_OUT_V4 = ("17-e3s-cuti-mendadak", "18-e3s-tindak-lanjut-keputusan")
HELD_OUT = ("19-e3s-persiapan-berangkat", "20-e3s-tindak-penolakan")
HELD_OUT_BY_ITERATION = {"v3": HELD_OUT_V3, "v4": HELD_OUT_V4, "v5": HELD_OUT}
# An extra test of the frozen iteration 5 on activities none of 12 to 20 has
# (docs/plans/m26-uji-tambahan.md). Reported apart from 19 and 20, never as development data.
HELD_OUT_EXTRA = ("21-e3s-peninjau-pengganti", "22-e3s-cuti-atasan", "23-e3s-kembali-kerja")
EXTRA_BY_ITERATION = {"v5": HELD_OUT_EXTRA}
ALL = SCENARIOS + HELD_OUT_V3 + HELD_OUT_V4 + HELD_OUT + HELD_OUT_EXTRA
DRAFT = "l2-permintaan-cuti.bpmn"


class DraftMismatch(RuntimeError):
    """A plan was made from a draft other than its scenario's."""


def check_draft(scenario: str, bpmn_to_hash: str) -> None:
    """Refuses a plan whose draft is not the scenario's, so a swapped draft cannot slip into the
    results unnoticed."""
    wanted = hashlib.sha256(_draft(scenario).encode()).hexdigest()
    if bpmn_to_hash != wanted:
        raise DraftMismatch(
            f"{scenario}: the plan was made from draft {bpmn_to_hash[:12]}, not {wanted[:12]}"
        )


def plan_path(scenario: str, mode: StackHandling, attempt: int, iteration: str = "") -> Path:
    """Plans of the current iteration sit in plans/; a later one gets its own folder, so the plans
    an earlier one was judged on stay as they were."""
    return ROOT / scenario / "plans" / iteration / f"{mode}-{attempt}.json"


def _draft(scenario: str) -> str:
    own = ROOT / scenario / DRAFT
    if own.exists():
        return own.read_text(encoding="utf-8")
    key = json.loads((stacks.KEY / "kunci.json").read_text(encoding="utf-8"))
    entry = next(s for s in key["skenario"] if s["id"] == scenario)
    return (stacks.KEY / str(entry["draft"])).read_text(encoding="utf-8")


async def run(
    settings: Settings,
    graph: GraphStore,
    process_id: str,
    scenarios: Sequence[str],
    modes: Sequence[StackHandling],
    repeats: int,
    iteration: str = "",
) -> list[dict[str, Any]]:
    built = {
        mode: wiring.build(settings.model_copy(update={"stack_handling": mode}), graph)
        for mode in modes
    }
    any_services = next(iter(built.values()))
    with exclusive(process_id):
        return await _run(any_services, built, process_id, scenarios, modes, repeats, iteration)


async def _run(
    any_services: wiring.Services,
    built: dict[StackHandling, wiring.Services],
    process_id: str,
    scenarios: Sequence[str],
    modes: Sequence[StackHandling],
    repeats: int,
    iteration: str,
) -> list[dict[str, Any]]:
    process = await any_services.processes.get(process_id)
    previous = await any_services.processes.xml(process_id, "draft") if process.draft else None
    done: list[dict[str, Any]] = []
    try:
        for scenario in scenarios:
            for mode in modes:
                services = built[mode]
                prepared = None
                for attempt in range(1, repeats + 1):
                    path = plan_path(scenario, mode, attempt, iteration)
                    if path.exists():
                        continue
                    if prepared is None:
                        await any_services.processes.save_draft(process_id, _draft(scenario))
                        prepared = await services.plans.prepare(process_id, PlanRequest())
                    started = time.monotonic()
                    plan = await services.plans.execute(prepared, lambda *_: None)
                    seconds = round(time.monotonic() - started, 1)
                    check_draft(scenario, plan.bpmn_to_hash)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(plan.model_dump_json(indent=1) + "\n", encoding="utf-8")
                    path.with_suffix(".md").write_text(render(plan, process.name), encoding="utf-8")
                    row = {
                        "scenario": scenario,
                        "mode": mode,
                        "attempt": attempt,
                        "plan_id": plan.id,
                        "steps": len(plan.steps),
                        "status": plan.status,
                        "tokens": plan.run.input_tokens + plan.run.output_tokens,
                        "seconds": seconds,
                    }
                    done.append(row)
                    print(json.dumps(row), flush=True)
    finally:
        if previous is not None:
            await any_services.processes.save_draft(process_id, previous)
        else:
            await any_services.processes.discard_draft(process_id)
    return done
