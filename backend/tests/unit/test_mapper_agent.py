from datetime import UTC, datetime
from itertools import count
from typing import Any

import pytest

from app.agents.mapper.candidates import (
    PER_LAYER,
    Candidate,
    TaskContext,
    merge_candidates,
    task_context,
)
from app.agents.mapper.graph import MapperAgent
from app.agents.mapper.prompts import MapperAnswer, NotApplicable, Pick, messages, user_prompt
from app.bpmn.activity_graph import build_activity_graph
from app.bpmn.parser import parse_bpmn
from app.core.layers import Layer
from app.mapping.models import Location, Target
from tests.bpmn_builder import bpmn
from tests.fakes import ScriptedLLM

TASK = TaskContext(
    id="PUR-PR-002",
    name="Submit purchase request",
    type="userTask",
    lane="Operator",
    process="Procure-to-Pay",
    before=("Create purchase request",),
    after=("Review purchase request",),
)


def candidate(
    ref: str, layer: Layer, score: float, *, cites: bool = False, why: str = ""
) -> Candidate:
    kind = "route" if ref.startswith("POST ") else "table" if "::" not in ref else "symbol"
    return Candidate(
        layer=layer,
        target=Target(kind=kind, ref=ref),  # type: ignore[arg-type]
        location=Location(path="backend/x.go", start_line=1, end_line=5),
        excerpt="func Submit() {}",
        signals=(why or f"found {ref}",),
        score=score,
        cites_task=cites,
    )


ROUTE = candidate("POST /purchase-requests/{}/{}", Layer.API, 0.95, cites=True)
SERVICE = candidate("backend/app/service.go::SubmitPurchaseRequest", Layer.USECASE, 0.81)
CREATE = candidate("backend/app/service.go::CreatePurchaseRequest", Layer.USECASE, 0.4)
TABLE = candidate("purchase_requests", Layer.DB, 0.7)


class FixedSource:
    def __init__(self, candidates: list[Candidate]) -> None:
        self.candidates = merge_candidates(candidates)
        self.asked: list[str] = []

    async def gather(self, snapshot_id: str, task: TaskContext) -> list[Candidate]:
        self.asked.append(task.id)
        return self.candidates


def agent(source: FixedSource, llm: Any) -> MapperAgent:
    ids = count(1)
    return MapperAgent(
        source,
        llm,
        process_id="proc-1",
        snapshot_id="snap-1",
        clock=lambda: datetime(2026, 10, 14, tzinfo=UTC),
        new_id=lambda: f"l{next(ids)}",
    )


def test_candidates_are_merged_per_target_and_numbered() -> None:
    merged = merge_candidates(
        [ROUTE, SERVICE, candidate(SERVICE.target.ref, Layer.USECASE, 0.5, why="search #1")]
    )

    assert [c.key for c in merged] == ["c1", "c2"]
    service = next(c for c in merged if c.target == SERVICE.target)
    assert service.score == pytest.approx(0.86)
    assert set(service.signals) == {f"found {SERVICE.target.ref}", "search #1"}


def test_candidates_are_capped_per_layer_and_unmapped_layers_dropped() -> None:
    many = [candidate(f"ui/screen.tsx::Screen{i}", Layer.UI, i / 10) for i in range(10)]
    docs = candidate("docs/mapping.md::Purchasing", Layer.DOCS, 1.0)

    merged = merge_candidates([*many, docs])

    assert len(merged) == PER_LAYER and {c.layer for c in merged} == {Layer.UI}
    assert merged[0].target.ref == "ui/screen.tsx::Screen9"


def test_prompt_shows_the_task_neighbours_and_candidates() -> None:
    text = user_prompt(TASK, merge_candidates([ROUTE, SERVICE]))

    assert 'Step: PUR-PR-002 "Submit purchase request" (userTask, lane Operator)' in text
    assert "Comes after: Create purchase request" in text
    assert "[c1] route POST /purchase-requests/{}/{} (backend/x.go:1-5)" in text
    assert "## usecase" in text and "func Submit() {}" in text


async def test_model_picks_become_suggestions_with_reasons() -> None:
    source = FixedSource([ROUTE, SERVICE, CREATE, TABLE])
    keys = {c.target.ref: c.key for c in source.candidates}
    llm = ScriptedLLM(
        [
            MapperAnswer(
                picks=[
                    Pick(candidate=keys[ROUTE.target.ref], confidence=0.95, reason="cites the id"),
                    Pick(
                        candidate=keys[SERVICE.target.ref],
                        confidence=0.9,
                        reason="moves to SUBMITTED",
                    ),
                    Pick(candidate=keys[CREATE.target.ref], confidence=0.3, reason="other step"),
                ],
                not_applicable=[NotApplicable(layer=Layer.STYLE, reason="no new screen")],
            )
        ]
    )

    result = await agent(source, llm).run(TASK)

    assert {link.target for link in result.links} == {ROUTE.target, SERVICE.target}
    assert all(link.status == "suggested" and link.source == "agent" for link in result.links)
    assert [e.layer for e in result.exemptions] == [Layer.STYLE]
    assert result.checked_by_model and result.usage.calls == 1


async def test_made_up_candidate_ids_are_dropped_and_counted() -> None:
    source = FixedSource([ROUTE])
    llm = ScriptedLLM(
        [
            MapperAnswer(
                picks=[
                    Pick(candidate="c1", confidence=0.9, reason="ok"),
                    Pick(candidate="c42", confidence=0.9, reason="invented"),
                    Pick(candidate="backend/fake.go::Nope", confidence=0.9, reason="invented"),
                ]
            )
        ]
    )

    result = await agent(source, llm).run(TASK)

    assert len(result.links) == 1 and result.invalid_picks == 2


async def test_not_applicable_is_ignored_where_the_model_also_picked_code() -> None:
    source = FixedSource([ROUTE])
    llm = ScriptedLLM(
        [
            MapperAnswer(
                picks=[Pick(candidate="c1", confidence=0.9, reason="ok")],
                not_applicable=[
                    NotApplicable(layer=Layer.API, reason="contradiction"),
                    NotApplicable(layer=Layer.DOCS, reason="not a mapped layer"),
                ],
            )
        ]
    )

    result = await agent(source, llm).run(TASK)

    assert result.exemptions == ()


async def test_without_a_model_only_code_citing_the_task_is_suggested() -> None:
    result = await agent(FixedSource([ROUTE, SERVICE]), None).run(TASK)

    assert [link.target for link in result.links] == [ROUTE.target]
    link = result.links[0]
    assert (link.source, link.confidence) == ("trace", 0.5)
    assert "no language model" in link.reason and not result.checked_by_model


async def test_no_candidates_means_no_model_call() -> None:
    llm = ScriptedLLM([])

    result = await agent(FixedSource([]), llm).run(TASK)

    assert result.links == () and llm.calls == []


def test_task_context_names_neighbours_through_gateways() -> None:
    xml = bpmn(
        [
            ("s", "startEvent", "Start"),
            ("A", "userTask", "Create request"),
            ("g", "exclusiveGateway", "Complete?"),
            ("B", "userTask", "Submit request"),
            ("C", "userTask", "Fix request"),
            ("e", "endEvent", "End"),
        ],
        [("s", "A"), ("A", "g"), ("g", "B", "ok"), ("g", "C", "not ok"), ("B", "e"), ("C", "e")],
    )
    graph = build_activity_graph(parse_bpmn(xml).processes[0])

    context = task_context(graph, "A", "P2P")

    assert context.before == ("Start",)
    assert set(context.after) == {"Submit request", "Fix request"}


def test_prompt_shows_shared_code_once() -> None:
    route = candidate("POST /purchase-requests/{}/{}", Layer.API, 0.9)
    handler = candidate("backend/x.go::prAction", Layer.API, 0.8)

    text = user_prompt(TASK, merge_candidates([route, handler]))

    assert text.count("func Submit() {}") == 1
    assert "(same code as c1)" in text


def test_messages_to_the_model_are_redacted() -> None:
    leaky = candidate("backend/db.go::Open", Layer.DB, 0.9)
    leaky = Candidate(**{**leaky.__dict__, "excerpt": 'dsn := "postgres://erp:hunter2@db/erp"'})

    text = messages(TASK, merge_candidates([leaky]))[-1].content

    assert "hunter2" not in text
