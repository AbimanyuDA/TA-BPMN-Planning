"""The seam between agents and language models. Agents ask for a reply that fits a pydantic schema
and never see which provider answered; tests swap in a scripted model.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

from app.core.errors import ServiceUnavailable

Role = Literal["fast", "planner", "reviewer"]
ROLES: tuple[Role, ...] = ("fast", "planner", "reviewer")


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user"]
    content: str


@dataclass(frozen=True)
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0  # the part of output_tokens the model spent thinking (Gemini)

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.calls + other.calls,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.thinking_tokens + other.thinking_tokens,
        )


@dataclass(frozen=True)
class Reply[T: BaseModel]:
    value: T
    usage: Usage
    attempts: int


class LLM(Protocol):
    @property
    def model_id(self) -> str: ...

    async def structured[T: BaseModel](
        self, schema: type[T], messages: Sequence[Message]
    ) -> Reply[T]: ...


class LLMNotConfigured(ServiceUnavailable):
    code = "LLM_NOT_CONFIGURED"


class LLMFailed(ServiceUnavailable):
    code = "LLM_FAILED"

    def __init__(
        self,
        message: str,
        *,
        usage: Usage | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, details=details)
        # Tokens spent before the failure (an invalid first answer still costs); budgets count them.
        self.usage = usage or Usage()
