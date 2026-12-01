from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# The .env file sits at the repository root so docker compose and the backend share it.
REPO_ROOT = Path(__file__).resolve().parents[3]


ThinkingLevel = Literal["minimal", "low", "medium", "high", "default"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_name: str = "BPMN Change Planner"
    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("")
    cors_origins: str = "http://127.0.0.1:5180,http://localhost:5180"
    embedding_model: str = "sentence-transformers/paraphrase-MiniLM-L6-v2"
    code_embedding_model: str = "jinaai/jina-embeddings-v2-base-code"
    model_cache_dir: Path = REPO_ROOT / "data" / "models"
    # Answer keys and E3 evaluations, one folder per project (app/reports/llm_reference.py). Kept in
    # this repository, never in the project's, so the planner never indexes them.
    eval_root: Path = REPO_ROOT / "eval" / "ground_truth"
    match_threshold: float = 0.85
    match_ambiguous_from: float = 0.65
    # "generic" turns stack handling off, for the ablation in E3-S only; keep "full" otherwise.
    stack_handling: Literal["full", "generic"] = "full"
    # Language models, as provider:model. Keys are read from .env only and never sent anywhere
    # except the provider they belong to.
    model_fast: str = "google_genai:gemini-3.5-flash-lite"
    model_planner: str = "google_genai:gemini-3.8-flash"
    model_reviewer: str = "google_genai:gemini-3.8-flash"
    google_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_timeout_seconds: float = 300.0  # planning calls write long code sketches
    llm_max_attempts: int = 2
    # How long Gemini may think before answering, per role. Its thinking is billed as output
    # tokens, and filling in a structured answer needs little of it. "default" leaves it to Gemini.
    thinking_fast: ThinkingLevel = "minimal"
    thinking_planner: ThinkingLevel = "low"
    thinking_reviewer: ThinkingLevel = "low"
    # Change plans: language of the prose (code stays English) and tokens one run may use.
    plan_language: str = "id"
    plan_token_budget: int = 600_000

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
