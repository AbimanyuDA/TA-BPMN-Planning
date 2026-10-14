from datetime import UTC, datetime
from typing import Any

import pytest

from app.agents.reviser.answers import Classification, PlanAnswer
from app.agents.reviser.graph import ReviserAgent, ReviserModels, Turn
from app.llm.base import LLMFailed
from app.plans.models import PlanMessage
from tests.fakes import ScriptedLLM
from tests.plan_builders import make_plan, make_step

PLAN = make_plan(
    (
        make_step("S1", "db", "backend/migrations/000010_budget.up.sql", action="CREATE"),
        make_step("S2", "api", "backend/internal/purchasing/handler.go"),
    ),
    constraints=("Pakai soft delete.",),
)


def turn(message: str, history: tuple[PlanMessage, ...] = ()) -> Turn:
    return Turn(process="Procure-to-Pay", plan=PLAN, message=message, history=history)


def said(role: str, content: str) -> PlanMessage:
    return PlanMessage(
        id=content,
        process_id="proc-1",
        plan_id=PLAN.id,
        plan_version=1,
        role=role,
        content=content,
        created_at=datetime(2026, 10, 15, tzinfo=UTC),
    )


class Revisions:
    def __init__(self) -> None:
        self.asked: list[Classification] = []

    async def __call__(self, classification: Classification) -> Any:
        self.asked.append(classification)
        return make_plan(id="plan-2", version=2, parent_version=1)


def agent(replies: list[Any], revisions: Revisions | None = None) -> tuple[ReviserAgent, Any]:
    llm = ScriptedLLM(replies)
    return (
        ReviserAgent(
            turn("Kenapa perlu migrasi baru?"),
            ReviserModels(classifier=llm, answerer=llm),
            revisions or Revisions(),
            lambda *_: None,
        ),
        llm,
    )


async def test_a_question_is_answered_from_the_plan_and_changes_nothing() -> None:
    revisions = Revisions()
    reviser, llm = agent(
        [
            Classification(intent="question"),
            PlanAnswer(
                answer="Kolom status punya CHECK, jadi S1 menambah nilainya.", step_ids=["S1", "S9"]
            ),
        ],
        revisions,
    )

    outcome = await reviser.run()

    assert outcome.intent == "question"
    assert outcome.answer.startswith("Kolom status")
    assert outcome.step_ids == ("S1",)  # S9 is not in the plan
    assert outcome.plan is None and revisions.asked == []
    answer_prompt = llm.calls[1][-1].content
    assert "000010_budget.up.sql" in answer_prompt and "func A() {}" in answer_prompt


async def test_a_change_request_makes_a_revision_with_its_constraint_and_layers() -> None:
    revisions = Revisions()
    reviser, _ = agent(
        [
            Classification(
                intent="revise",
                constraint="Tolak pengajuan bila anggaran habis.",
                layers=["usecase", "api"],
            )
        ],
        revisions,
    )

    outcome = await reviser.run()

    assert outcome.intent == "revise" and outcome.plan is not None
    assert outcome.plan.version == 2
    assert revisions.asked[0].layers == ["usecase", "api"]
    assert outcome.constraint == "Tolak pengajuan bila anggaran habis."


async def test_a_revise_without_a_constraint_uses_the_message_itself() -> None:
    revisions = Revisions()
    reviser, _ = agent([Classification(intent="revise", constraint="  ")], revisions)

    outcome = await reviser.run()

    assert outcome.constraint == "Kenapa perlu migrasi baru?"
    assert revisions.asked[0].constraint == "Kenapa perlu migrasi baru?"


async def test_the_classifier_sees_the_steps_the_constraints_and_the_recent_thread() -> None:
    llm = ScriptedLLM([Classification(intent="question"), PlanAnswer(answer="Ya.")])
    history = tuple(said("user", f"pesan {i}") for i in range(10))
    reviser = ReviserAgent(
        turn("Ubah jadi soft delete", history),
        ReviserModels(classifier=llm, answerer=llm),
        Revisions(),
        lambda *_: None,
    )

    await reviser.run()

    prompt = llm.calls[0][-1].content
    assert "[S2] api MODIFY backend/internal/purchasing/handler.go" in prompt
    assert "Pakai soft delete." in prompt
    assert "pesan 9" in prompt and "pesan 3" not in prompt  # only the last few messages
    assert "Ubah jadi soft delete" in prompt


async def test_a_model_failure_is_raised_for_the_caller_to_report() -> None:
    reviser, _ = agent([LLMFailed("quota exceeded")])

    with pytest.raises(LLMFailed):
        await reviser.run()
