from typing import Any, LiteralString

from fastapi import FastAPI
from fastapi.testclient import TestClient
from neo4j import EagerResult
from pydantic import SecretStr

from app.core.config import Settings
from app.graphstore.driver import Neo4jStatus


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "neo4j_uri": "bolt://127.0.0.1:7688",
        "neo4j_user": "neo4j",
        "neo4j_password": SecretStr("test-password"),
        "cors_origins": "http://127.0.0.1:5180",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


class FakeGraphStore:
    """Stands in for Neo4j in unit tests that only need status/close."""

    def __init__(self, *, status: Neo4jStatus = "up") -> None:
        self._status = status
        self.closed = False

    async def status(self) -> Neo4jStatus:
        return self._status

    async def read(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def write(self, query: LiteralString, **params: Any) -> EagerResult:
        raise AssertionError("unit tests must not query the graph")

    async def write_transaction(self, work: Any) -> Any:
        raise AssertionError("unit tests must not query the graph")

    async def close(self) -> None:
        self.closed = True


def local_client(app: FastAPI, peer: str = "127.0.0.1") -> TestClient:
    """A TestClient that looks like the browser on this machine: loopback Host and peer."""
    return TestClient(app, base_url="http://127.0.0.1:8100", client=(peer, 50000))


class WordEmbedder:
    """A deterministic stand-in for a code embedding model: a hashed bag of words. Texts that share
    words are close, which is all the search tests need."""

    model_id = "fake-words"
    DIM = 64

    def embed(self, texts: Any) -> Any:
        import hashlib

        import numpy as np

        from app.indexing.terms import search_terms

        rows = []
        for text in texts:
            vector = np.zeros(self.DIM, dtype=np.float32)
            for word in search_terms(text).split():
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.DIM] += 1.0
            norm = float(np.linalg.norm(vector)) or 1.0
            rows.append(vector / norm)
        return np.stack(rows)


class ScriptedLLM:
    """A language model that answers from a script: a list of replies used in order, or a function
    of the schema and the messages. Every call is recorded for assertions."""

    model_id = "fake:scripted"

    def __init__(self, script: Any) -> None:
        self._script = script
        self.calls: list[list[Any]] = []

    async def structured(self, schema: Any, messages: Any) -> Any:
        from app.llm.base import Reply, Usage

        self.calls.append(list(messages))
        if callable(self._script):
            value = self._script(schema, list(messages))
        else:
            value = self._script.pop(0)
        if isinstance(value, Exception):
            raise value
        return Reply(
            value=value, usage=Usage(calls=1, input_tokens=120, output_tokens=30), attempts=1
        )
