"""The backend that the browser tests run against: the real app, with a scripted language model
in the fast role, so the "checked by a model" path is exercised without a key or network.

    uv run uvicorn tests.e2e_app:create --factory
"""

import re
from typing import Any

from fastapi import FastAPI

from app.agents.mapper.prompts import MapperAnswer, Pick
from app.main import create_app
from tests.fakes import ScriptedLLM

# Candidates found through the task's own id or the code graph around it, never mere search hits.
_STRONG = re.compile(
    r"^\[(c\d+)\] .*\n    found because: .*(?:cites|call chain|route served)", re.M
)


def _answer(schema: Any, messages: list[Any]) -> MapperAnswer:
    picks = [
        Pick(candidate=key, confidence=0.9, reason="Tied to the task in the code graph.")
        for key in _STRONG.findall(messages[-1].content)
    ]
    return MapperAnswer(picks=picks)


def create() -> FastAPI:
    return create_app(llms={"fast": ScriptedLLM(_answer)})
