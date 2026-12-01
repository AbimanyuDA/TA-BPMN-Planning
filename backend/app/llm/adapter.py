import logging
from collections.abc import Sequence
from typing import Any, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from app.llm.base import LLMFailed, Message, Reply, Usage

logger = logging.getLogger(__name__)
ERROR_CHARS = 300


class ChatModelLLM:
    """A LangChain chat model behind the `LLM` interface.

    Structured output uses the provider's native JSON mode. When the reply still does not fit the
    schema, the model sees its own answer and the parser's complaint and gets one more try; network
    retries are left to the provider client (`max_retries`).
    """

    def __init__(
        self,
        model: BaseChatModel,
        model_id: str,
        *,
        max_attempts: int,
        secrets: Sequence[str] = (),
    ) -> None:
        self._model = model
        self._model_id = model_id
        self._max_attempts = max(1, max_attempts)
        self._secrets = tuple(s for s in secrets if s)

    @property
    def model_id(self) -> str:
        return self._model_id

    async def structured[T: BaseModel](
        self, schema: type[T], messages: Sequence[Message]
    ) -> Reply[T]:
        runnable = self._model.with_structured_output(schema, include_raw=True)
        conversation: list[BaseMessage] = [_to_langchain(m) for m in messages]
        usage = Usage()
        problem = ""
        for attempt in range(1, self._max_attempts + 1):
            try:
                output = cast(dict[str, Any], await runnable.ainvoke(conversation))
            except Exception as exc:
                logger.warning("%s call failed: %s", self._model_id, type(exc).__name__)
                raise LLMFailed(
                    f"{self._model_id} did not answer: {self._clean(str(exc))}",
                    usage=usage,
                    details={"model": self._model_id},
                ) from None
            raw = output.get("raw")
            usage = usage + _usage_of(raw)
            parsed = output.get("parsed")
            if isinstance(parsed, schema) and output.get("parsing_error") is None:
                return Reply(value=parsed, usage=usage, attempts=attempt)
            problem = self._clean(str(output.get("parsing_error") or "empty reply"))
            conversation = [
                *conversation,
                AIMessage(content=_text_of(raw)),
                HumanMessage(
                    content=f"That reply did not match the required JSON schema: {problem}. "
                    "Answer again with JSON that matches the schema exactly."
                ),
            ]
        raise LLMFailed(
            f"{self._model_id} gave no valid answer in {self._max_attempts} attempts: {problem}",
            usage=usage,
            details={"model": self._model_id},
        )

    def _clean(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        text = " ".join(text.split())
        return text if len(text) <= ERROR_CHARS else text[: ERROR_CHARS - 1] + "…"


def _to_langchain(message: Message) -> BaseMessage:
    if message.role == "system":
        return SystemMessage(content=message.content)
    return HumanMessage(content=message.content)


def _usage_of(raw: object) -> Usage:
    metadata = getattr(raw, "usage_metadata", None) or {}
    details = metadata.get("output_token_details") or {}
    return Usage(
        calls=1,
        input_tokens=int(metadata.get("input_tokens", 0)),
        output_tokens=int(metadata.get("output_tokens", 0)),
        thinking_tokens=int(details.get("reasoning", 0) or 0),
    )


def _text_of(raw: object) -> str:
    content = getattr(raw, "content", "")
    return content if isinstance(content, str) else str(content)
