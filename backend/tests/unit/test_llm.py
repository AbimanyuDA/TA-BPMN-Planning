from typing import Any, ClassVar

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel, SecretStr

from app.llm.adapter import ChatModelLLM
from app.llm.base import LLMFailed, LLMNotConfigured, Message, Usage
from app.llm.registry import LLMRegistry, parse_model_spec
from tests.fakes import make_settings


class Answer(BaseModel):
    text: str


class StubChatModel:
    """Plays back `with_structured_output(..., include_raw=True)` results in order."""

    def __init__(self, outputs: list[dict[str, Any] | Exception]) -> None:
        self.outputs = outputs
        self.seen: list[list[Any]] = []

    def with_structured_output(self, schema: Any, *, include_raw: bool) -> "StubChatModel":
        assert include_raw
        return self

    async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
        self.seen.append(list(messages))
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


def raw(tokens_in: int = 10, tokens_out: int = 5, content: str = "{}") -> AIMessage:
    return AIMessage(
        content=content,
        usage_metadata={
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
        },
    )


MESSAGES = [Message("system", "Answer briefly."), Message("user", "Hello")]


async def test_structured_reply_carries_value_and_usage() -> None:
    model = StubChatModel([{"raw": raw(), "parsed": Answer(text="hi"), "parsing_error": None}])
    llm = ChatModelLLM(model, "google_genai:gemini-test", max_attempts=2)  # type: ignore[arg-type]

    reply = await llm.structured(Answer, MESSAGES)

    assert reply.value == Answer(text="hi")
    assert reply.usage == Usage(calls=1, input_tokens=10, output_tokens=5)
    assert reply.attempts == 1


async def test_invalid_output_is_retried_with_the_parser_error() -> None:
    model = StubChatModel(
        [
            {"raw": raw(content="not json"), "parsed": None, "parsing_error": ValueError("bad")},
            {"raw": raw(7, 3), "parsed": Answer(text="ok"), "parsing_error": None},
        ]
    )
    llm = ChatModelLLM(model, "m", max_attempts=2)  # type: ignore[arg-type]

    reply = await llm.structured(Answer, MESSAGES)

    assert reply.value.text == "ok"
    assert reply.attempts == 2
    assert reply.usage == Usage(calls=2, input_tokens=17, output_tokens=8)
    retry = model.seen[1]
    assert "bad" in retry[-1].content and retry[-2].content == "not json"


async def test_gives_up_after_the_last_attempt() -> None:
    bad = {"raw": raw(), "parsed": None, "parsing_error": ValueError("bad")}
    llm = ChatModelLLM(StubChatModel([bad, bad]), "m", max_attempts=2)  # type: ignore[arg-type]

    with pytest.raises(LLMFailed, match="2 attempts"):
        await llm.structured(Answer, MESSAGES)


async def test_provider_errors_never_echo_the_key() -> None:
    error = RuntimeError("403 for key sk-secret-123: permission denied")
    llm = ChatModelLLM(
        StubChatModel([error]),
        "m",
        max_attempts=2,
        secrets=("sk-secret-123",),  # type: ignore[arg-type]
    )

    with pytest.raises(LLMFailed) as caught:
        await llm.structured(Answer, MESSAGES)

    assert "sk-secret-123" not in caught.value.message
    assert "permission denied" in caught.value.message


def test_model_spec_needs_provider_and_model() -> None:
    assert parse_model_spec("google_genai:gemini-3.8-flash") == ("google_genai", "gemini-3.8-flash")
    with pytest.raises(ValueError, match="provider:model"):
        parse_model_spec("gemini-3.8-flash")


def test_status_reports_a_missing_key_without_revealing_keys() -> None:
    registry = LLMRegistry(make_settings(google_api_key=None))

    fast = next(s for s in registry.status() if s.role == "fast")

    assert fast.provider == "google_genai" and not fast.ready
    assert "GOOGLE_API_KEY" in (fast.problem or "")
    with pytest.raises(LLMNotConfigured, match="GOOGLE_API_KEY"):
        registry.get("fast")
    assert registry.available("fast") is None


def test_configured_role_builds_once_and_passes_the_key() -> None:
    built: list[tuple[str, str, dict[str, Any]]] = []

    def build(provider: str, model: str, **kwargs: Any) -> Any:
        built.append((provider, model, kwargs))
        return StubChatModel([])

    registry = LLMRegistry(
        make_settings(google_api_key=SecretStr("g-key"), model_fast="google_genai:gemini-x"),
        build=build,
    )

    first, second = registry.get("fast"), registry.get("fast")

    assert first is second and first.model_id == "google_genai:gemini-x"
    assert built == [
        (
            "google_genai",
            "gemini-x",
            {
                "google_api_key": "g-key",
                "timeout": 300.0,
                "max_retries": 2,
                "thinking_level": "minimal",
            },
        )
    ]
    assert all(s.ready for s in registry.status() if s.provider == "google_genai")


@pytest.mark.parametrize(
    ("role", "setting", "expected"),
    [
        ("fast", {}, "minimal"),
        ("planner", {}, "low"),
        ("reviewer", {}, "low"),
        ("planner", {"thinking_planner": "high"}, "high"),
        ("planner", {"thinking_planner": "default"}, None),
    ],
)
def test_gemini_thinking_is_set_per_role(
    role: str, setting: dict[str, Any], expected: str | None
) -> None:
    # Gemini bills its thinking as output tokens; structured answers need little of it.
    built: list[dict[str, Any]] = []

    def build(provider: str, model: str, **kwargs: Any) -> Any:
        built.append(kwargs)
        return StubChatModel([])

    registry = LLMRegistry(make_settings(google_api_key=SecretStr("k"), **setting), build=build)
    registry.get(role)  # type: ignore[arg-type]

    assert built[0].get("thinking_level") == expected


def test_other_providers_get_no_gemini_thinking_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.llm.registry.find_spec", lambda name: object())  # as if installed
    built: list[dict[str, Any]] = []

    def build(provider: str, model: str, **kwargs: Any) -> Any:
        built.append(kwargs)
        return StubChatModel([])

    LLMRegistry(make_settings(model_fast="ollama:llama3"), build=build).get("fast")

    assert "thinking_level" not in built[0]


async def test_thinking_tokens_are_counted_apart() -> None:
    from app.llm.adapter import _usage_of

    class Raw:
        usage_metadata: ClassVar[dict[str, object]] = {
            "input_tokens": 100,
            "output_tokens": 900,
            "output_token_details": {"reasoning": 700},
        }

    usage = _usage_of(Raw())

    assert (usage.output_tokens, usage.thinking_tokens) == (900, 700)


def test_unknown_provider_is_reported() -> None:
    registry = LLMRegistry(make_settings(model_reviewer="acme:large"))

    reviewer = next(s for s in registry.status() if s.role == "reviewer")

    assert not reviewer.ready and "acme" in (reviewer.problem or "")


def test_injected_models_override_settings() -> None:
    llm = ChatModelLLM(StubChatModel([]), "fake:scripted", max_attempts=1)  # type: ignore[arg-type]
    registry = LLMRegistry(make_settings(google_api_key=None), overrides={"fast": llm})

    assert registry.get("fast") is llm
    assert next(s for s in registry.status() if s.role == "fast").ready
