"""The app's services, built the way the API builds them, for experiments that run in-process."""

from collections.abc import Callable
from dataclasses import dataclass

from app.agents.planner.graph import Models
from app.core.config import Settings
from app.core.keyed_locks import KeyedLocks
from app.diff.matcher import MatchSettings
from app.embedding.fastembed_embedder import FastEmbedEmbedder
from app.graphstore.code import Neo4jCodeRepository
from app.graphstore.driver import GraphStore
from app.graphstore.mapping import Neo4jMappingRepository
from app.graphstore.plans import Neo4jPlanRepository
from app.graphstore.processes import Neo4jProcessRepository
from app.graphstore.projects import Neo4jProjectRepository
from app.graphstore.targets import Neo4jCodeLookup
from app.jobs.runner import JobRunner
from app.llm.registry import LLMRegistry
from app.mapping.service import MappingService
from app.plans.evidence import Inventory
from app.plans.service import IndexReader, PlanService, PlanSettings
from app.processes.service import ProcessService
from app.projects.service import ProjectService


@dataclass(frozen=True)
class Services:
    processes: ProcessService
    plans: PlanService
    # The parts the plans made without the graph use directly (evaluation/e3s_plain.py).
    mapping: MappingService
    code: Neo4jCodeRepository
    reader: IndexReader
    models: Callable[[], Models]


def inventory(files: dict[str, str]) -> dict[str, list[str]]:
    """The folders per layer with their latest file names, as the planner lists them."""
    known = Inventory(files, frozenset())
    layers = sorted(set(files.values()))
    out: dict[str, list[str]] = {}
    for layer in layers:
        folders = []
        for folder in known.folders(layer):
            latest = known.latest_files(folder)
            folders.append(f"{folder} (latest: {', '.join(latest)})" if latest else folder)
        out[layer] = folders
    return out


def build(settings: Settings, graph: GraphStore) -> Services:
    projects = ProjectService(Neo4jProjectRepository(graph))
    sbert = FastEmbedEmbedder(settings.embedding_model, cache_dir=settings.model_cache_dir)
    code_embedder = FastEmbedEmbedder(
        settings.code_embedding_model, cache_dir=settings.model_cache_dir
    )
    processes = ProcessService(
        projects,
        Neo4jProcessRepository(graph),
        sbert,
        MatchSettings(
            settings.match_threshold, settings.match_ambiguous_from, settings.stack_handling
        ),
    )
    mapping = MappingService(
        processes, Neo4jMappingRepository(graph), Neo4jCodeLookup(graph), KeyedLocks()
    )
    llms = LLMRegistry(settings)
    code = Neo4jCodeRepository(graph)

    def models() -> Models:
        return Models(
            analyst=llms.get("planner"), planner=llms.get("planner"), reviewer=llms.get("reviewer")
        )

    plans = PlanService(
        processes,
        mapping,
        code,
        code_embedder,
        Neo4jPlanRepository(graph),
        JobRunner(),
        PlanSettings(language=settings.plan_language, token_budget=settings.plan_token_budget),
        models,
    )
    return Services(processes, plans, mapping, code, IndexReader(code, code_embedder), models)
