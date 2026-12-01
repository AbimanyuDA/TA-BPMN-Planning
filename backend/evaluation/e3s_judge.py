"""E3-S judging and scoring: each plan against the key points of its scenario's reference
implementation, with the rubric of eval/ground_truth/simple-cuti/e3-referensi-llm.

The judge is a different model from the one that wrote the reference implementation and the key
(Claude wrote those; the judge is the app's reviewer model). It sees the key points and the plan's
steps only: no mode, no source task, no run details. So it cannot tell the full method from the
ablation. Every judgement is stored, with the judge's reasons, for a person to check.

Scores, per plan, then averaged per scenario and mode:
- recall: key points covered / all key points; lenient counts 0.5 for "partly", strict only 1;
- precision: steps judged "sesuai" or "wajar" / all steps;
- F1 from the unrounded ratios, lenient and strict;
- recall of the stack points (the ones the stack's meaning asks for), of the core points, per layer.
"""

import json
import statistics
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.llm.base import LLM, Message
from evaluation.e3s import ROOT, SCENARIOS

LAYERS = ("db", "state", "usecase", "api", "ui", "style", "test")
CORRECT = {"sesuai", "wajar"}
SCORE = {"1": 1.0, "0.5": 0.5, "0": 0.0}

SYSTEM = """\
You judge a software change plan against an answer key. The key lists the points a reference
implementation of the same BPMN change really needed, each in one layer (db, state, usecase, api,
ui, style, test). The plan is a list of steps, each aimed at one file.

Score every key point:
- "1": a step plans a change with the same intent, even with another name, file or approach;
- "0.5": a step touches it but misses an important part of it;
- "0": no step plans it.
A point counts only through steps. A step's text that merely mentions the point, or a claim that
something is not needed, does not cover it.

Label every step:
- "sesuai": it matches one or more key points;
- "wajar": it is in no key point but is correct and reasonable for this change;
- "tidak_perlu": a duplicate, or not needed for this change;
- "keliru": wrong, contradicts the BPMN, or invents behaviour.

Judge intent, not wording. Give a short reason for each verdict, in Indonesian. Use the ids as
given.
"""


class PointScore(BaseModel):
    id: str
    score: Literal["1", "0.5", "0"]
    steps: list[str] = Field(default_factory=list, description="ids of the steps that cover it")
    reason: str


class StepVerdict(BaseModel):
    id: str
    verdict: Literal["sesuai", "wajar", "tidak_perlu", "keliru"]
    points: list[str] = Field(default_factory=list, description="ids of the key points it matches")
    reason: str


class Judgement(BaseModel):
    points: list[PointScore]
    steps: list[StepVerdict]


def _key_points(scenario: str) -> list[dict[str, Any]]:
    key = json.loads((ROOT / scenario / "kunci.json").read_text(encoding="utf-8"))
    return [p for s in key["skenario"] for p in s["poin"]]


def _task(scenario: str) -> str:
    text = (ROOT / scenario / "01-tugas.md").read_text(encoding="utf-8")
    return text.split("---", 1)[-1].strip()


def _clip(text: str, limit: int = 700) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def messages(scenario: str, plan: dict[str, Any]) -> list[Message]:
    points = "\n".join(f"- {p['id']} [{p['layer']}] {p['poin']}" for p in _key_points(scenario))
    steps = []
    for s in plan["steps"]:
        target = s["target"]["path"] + (
            f" · {s['target']['symbol']}" if s["target"].get("symbol") else ""
        )
        criteria = "; ".join(s.get("acceptance_criteria") or [])
        steps.append(
            f"- {s['id']} [{s['layer']}] {s['action']} {target}\n"
            f"  Title: {_clip(s['title'], 200)}\n"
            f"  Description: {_clip(s['description'])}\n"
            + (f"  Acceptance: {_clip(criteria, 400)}\n" if criteria else "")
        )
    user = (
        f"The BPMN change:\n{_task(scenario)}\n\n"
        f"Key points:\n{points}\n\n"
        f"Plan steps:\n{''.join(steps) or '(none)'}\n"
        "Score every key point and label every step."
    )
    return [Message("system", SYSTEM), Message("user", user)]


def _complete(judgement: Judgement, point_ids: list[str], step_ids: list[str]) -> bool:
    return {p.id for p in judgement.points} >= set(point_ids) and {
        s.id for s in judgement.steps
    } >= set(step_ids)


def judgement_path(plan_path: Path) -> Path:
    return plan_path.parent.parent / "penilaian" / plan_path.name


async def judge(llm: LLM, scenarios: tuple[str, ...] = SCENARIOS) -> list[Path]:
    """Judges every plan that has no judgement yet. A reply that leaves out a point or a step is
    asked for again once, then reported."""
    written: list[Path] = []
    for scenario in scenarios:
        point_ids = [p["id"] for p in _key_points(scenario)]
        for plan_path in sorted((ROOT / scenario / "plans").glob("*.json")):
            out = judgement_path(plan_path)
            if out.exists():
                continue
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            step_ids = [s["id"] for s in plan["steps"]]
            for attempt in (1, 2):
                reply = await llm.structured(Judgement, messages(scenario, plan))
                if _complete(reply.value, point_ids, step_ids):
                    break
                if attempt == 2:
                    raise RuntimeError(f"{plan_path}: the judge left out points or steps twice")
            out.parent.mkdir(parents=True, exist_ok=True)
            record = {
                "penilai": llm.model_id,
                "plan": plan_path.name,
                "tokens": reply.usage.input_tokens + reply.usage.output_tokens,
                **reply.value.model_dump(),
            }
            out.write_text(
                json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            written.append(out)
            print(f"{scenario}/{plan_path.name} judged", flush=True)
    return written


# --- scoring ------------------------------------------------------------------------------------


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _f1(p: float | None, r: float | None) -> float | None:
    if p is None or r is None:
        return None
    return 2 * p * r / (p + r) if p + r else 0.0


def plan_scores(points: list[dict[str, Any]], judgement: dict[str, Any]) -> dict[str, Any]:
    score = {p["id"]: SCORE[p["score"]] for p in judgement["points"]}

    def recall(subset: list[dict[str, Any]], strict: bool) -> float | None:
        values = [score.get(p["id"], 0.0) for p in subset]
        if strict:
            values = [1.0 if v == 1.0 else 0.0 for v in values]
        return _ratio(sum(values), len(values))

    steps = judgement["steps"]
    precision = _ratio(sum(1 for s in steps if s["verdict"] in CORRECT), len(steps))
    lenient, strict = recall(points, False), recall(points, True)
    return {
        "recall": lenient,
        "recall_strict": strict,
        "precision": precision,
        "f1": _f1(precision, lenient),
        "f1_strict": _f1(precision, strict),
        "recall_stack": recall([p for p in points if p.get("stack")], False),
        "recall_core": recall([p for p in points if p["jenis"] == "inti"], False),
        "recall_layer": {
            layer: recall([p for p in points if p["layer"] == layer], False) for layer in LAYERS
        },
        "steps": len(steps),
        "verdicts": {
            v: sum(1 for s in steps if s["verdict"] == v)
            for v in ("sesuai", "wajar", "tidak_perlu", "keliru")
        },
    }


def _stats(values: list[float | None]) -> dict[str, float | None]:
    present = [v for v in values if v is not None]
    if not present:
        return {"mean": None, "sd": None, "n": 0}
    sd = statistics.stdev(present) if len(present) > 1 else 0.0
    return {"mean": round(statistics.fmean(present), 4), "sd": round(sd, 4), "n": len(present)}


METRICS = ("recall", "recall_strict", "precision", "f1", "f1_strict", "recall_stack", "recall_core")


def score(scenarios: tuple[str, ...] = SCENARIOS) -> dict[str, Any]:
    plans: list[dict[str, Any]] = []
    for scenario in scenarios:
        points = _key_points(scenario)
        for path in sorted((ROOT / scenario / "penilaian").glob("*.json")):
            mode, attempt = path.stem.rsplit("-", 1)
            judgement = json.loads(path.read_text(encoding="utf-8"))
            plans.append(
                {
                    "scenario": scenario,
                    "mode": mode,
                    "attempt": int(attempt),
                    **plan_scores(points, judgement),
                }
            )

    def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {m: _stats([r[m] for r in rows]) for m in METRICS}
        out["recall_layer"] = {
            layer: _stats([r["recall_layer"][layer] for r in rows]) for layer in LAYERS
        }
        out["steps"] = _stats([r["steps"] for r in rows])
        out["plans"] = len(rows)
        return out

    modes = sorted({p["mode"] for p in plans})
    return {
        "plans": plans,
        "per_mode": {m: summary([p for p in plans if p["mode"] == m]) for m in modes},
        "per_scenario": {
            s: {
                m: summary([p for p in plans if p["scenario"] == s and p["mode"] == m])
                for m in modes
            }
            for s in scenarios
        },
    }
