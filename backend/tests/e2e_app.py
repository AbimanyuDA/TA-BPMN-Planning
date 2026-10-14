"""The backend that the browser tests run against: the real app, with a scripted language model
in every role, so mapping and planning run without a key or network.

    uv run uvicorn tests.e2e_app:create --factory
"""

import re
from typing import Any

from fastapi import FastAPI

from app.agents.mapper.prompts import MapperAnswer, Pick
from app.main import create_app
from tests.fakes import ScriptedLLM
from tests.plan_script import answer as plan_answer

# Candidates found through the task's own id or the code graph around it, never mere search hits.
_STRONG = re.compile(
    r"^\[(c\d+)\] .*\n    found because: .*(?:cites|call chain|route served)", re.M
)


def _answer(schema: Any, messages: list[Any]) -> Any:
    if schema is not MapperAnswer:
        return plan_answer(schema, messages)
    picks = [
        Pick(candidate=key, confidence=0.9, reason="Tied to the task in the code graph.")
        for key in _STRONG.findall(messages[-1].content)
    ]
    return MapperAnswer(picks=picks)


def create() -> FastAPI:
    llm = ScriptedLLM(_answer)
    return create_app(llms={"fast": llm, "planner": llm, "reviewer": llm})
