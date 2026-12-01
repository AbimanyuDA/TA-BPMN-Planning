"""Which model plays which role, read from settings. A role whose provider package or key is
missing is reported, not fatal: everything that does not need a model keeps working.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any

from langchain.chat_models import init_chat_model

from app.core.config import Settings
from app.llm.adapter import ChatModelLLM
from app.llm.base import LLM, ROLES, LLMNotConfigured, Role


@dataclass(frozen=True)
class Provider:
    package: str
    key_setting: str | None  # field on Settings
    key_env: str | None  # what the user writes in .env
    key_kwarg: str | None  # how the LangChain class takes it


PROVIDERS: dict[str, Provider] = {
    "google_genai": Provider(
        "langchain_google_genai", "google_api_key", "GOOGLE_API_KEY", "google_api_key"
    ),
    "anthropic": Provider(
        "langchain_anthropic", "anthropic_api_key", "ANTHROPIC_API_KEY", "api_key"
    ),
    "openai": Provider("langchain_openai", "openai_api_key", "OPENAI_API_KEY", "api_key"),
    "ollama": Provider("langchain_ollama", None, None, None),
}
_ROLE_SETTING: dict[Role, str] = {
    "fast": "model_fast",
    "planner": "model_planner",
    "reviewer": "model_reviewer",
}


@dataclass(frozen=True)
class RoleStatus:
    role: Role
    setting: str
    model: str
    provider: str
    ready: bool
    problem: str | None = None


Build = Callable[..., Any]


def parse_model_spec(spec: str) -> tuple[str, str]:
    provider, sep, model = spec.strip().partition(":")
    if not sep or not provider or not model:
        raise ValueError(
            f"'{spec}' should be provider:model, for example google_genai:gemini-3.8-flash"
        )
    return provider, model


def _init(provider: str, model: str, **kwargs: Any) -> Any:
    return init_chat_model(model, model_provider=provider, **kwargs)


class LLMRegistry:
    def __init__(
        self,
        settings: Settings,
        *,
        build: Build = _init,
        overrides: Mapping[Role, LLM] | None = None,
    ) -> None:
        self._settings = settings
        self._build = build
        self._overrides = dict(overrides or {})
        self._built: dict[Role, LLM] = {}

    def status(self) -> list[RoleStatus]:
        return [self._status(role) for role in ROLES]

    def available(self, role: Role) -> LLM | None:
        try:
            return self.get(role)
        except LLMNotConfigured:
            return None

    def get(self, role: Role) -> LLM:
        if role in self._overrides:
            return self._overrides[role]
        if role in self._built:
            return self._built[role]
        status = self._status(role)
        if not status.ready:
            raise LLMNotConfigured(
                f"No language model is set up for the {role} role: {status.problem}",
                details={"role": role},
            )
        provider, model = parse_model_spec(status.model)
        spec = PROVIDERS[provider]
        kwargs: dict[str, Any] = {
            "timeout": self._settings.llm_timeout_seconds,
            "max_retries": 2,
        }
        key = self._key(spec)
        if spec.key_kwarg and key:
            kwargs[spec.key_kwarg] = key
        if provider == "ollama":
            kwargs["base_url"] = self._settings.ollama_base_url
        thinking = getattr(self._settings, f"thinking_{role}")
        if provider == "google_genai" and thinking != "default":
            kwargs["thinking_level"] = thinking
        llm = ChatModelLLM(
            self._build(provider, model, **kwargs),
            status.model,
            max_attempts=self._settings.llm_max_attempts,
            secrets=(key,) if key else (),
        )
        self._built[role] = llm
        return llm

    def _status(self, role: Role) -> RoleStatus:
        setting = _ROLE_SETTING[role]
        spec_text = str(getattr(self._settings, setting))
        if role in self._overrides:
            return RoleStatus(role, setting.upper(), self._overrides[role].model_id, "", True)
        try:
            provider, _ = parse_model_spec(spec_text)
        except ValueError as exc:
            return RoleStatus(role, setting.upper(), spec_text, "", False, str(exc))
        spec = PROVIDERS.get(provider)
        if spec is None:
            known = ", ".join(PROVIDERS)
            problem = f"provider '{provider}' is not supported (use one of {known})"
        elif find_spec(spec.package) is None:
            problem = f"the {spec.package} package is not installed (uv add {spec.package})"
        elif spec.key_env and not self._key(spec):
            problem = f"{spec.key_env} is not set in .env"
        else:
            problem = None
        return RoleStatus(role, setting.upper(), spec_text, provider, problem is None, problem)

    def _key(self, spec: Provider) -> str | None:
        if spec.key_setting is None:
            return None
        secret = getattr(self._settings, spec.key_setting)
        return secret.get_secret_value() if secret else None
