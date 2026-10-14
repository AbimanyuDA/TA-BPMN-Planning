import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.keyed_locks import KeyedLocks
from app.core.request_guard import make_request_guard
from app.embedding.base import Embedder
from app.embedding.fastembed_embedder import FastEmbedEmbedder
from app.graphstore.driver import GraphStore, Neo4jGraphStore
from app.jobs.runner import JobRunner
from app.llm.base import LLM, Role
from app.llm.registry import LLMRegistry


def create_app(
    settings: Settings | None = None,
    graph: GraphStore | None = None,
    embedder: Embedder | None = None,
    code_embedder: Embedder | None = None,
    llms: Mapping[Role, LLM] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    # No-op when uvicorn or pytest already configured the root logger.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = graph or Neo4jGraphStore.from_settings(settings)
        app.state.settings = settings
        app.state.graph = store
        app.state.diff_locks = KeyedLocks()
        app.state.mapping_locks = KeyedLocks()
        app.state.llms = LLMRegistry(settings, overrides=llms)
        app.state.jobs = JobRunner()
        app.state.code_embedder = code_embedder or FastEmbedEmbedder(
            settings.code_embedding_model, cache_dir=settings.model_cache_dir
        )
        # The model loads on the first diff, not at startup.
        app.state.embedder = embedder or FastEmbedEmbedder(
            settings.embedding_model, cache_dir=settings.model_cache_dir
        )
        try:
            yield
        finally:
            await app.state.jobs.shutdown()
            await store.close()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Added last so it runs first, before CORS and routing.
    app.middleware("http")(make_request_guard(settings.cors_origin_list))
    install_error_handlers(app)
    app.include_router(api_router)
    return app
