"""The app's services, built the way the API builds them, for experiments that run in-process."""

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
from app.plans.service import PlanService, PlanSettings
from app.processes.service import ProcessService
from app.projects.service import ProjectService


@dataclass(frozen=True)
class Services:
    processes: ProcessService
    plans: PlanService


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
    plans = PlanService(
        processes,
        mapping,
        Neo4jCodeRepository(graph),
        code_embedder,
        Neo4jPlanRepository(graph),
        JobRunner(),
        PlanSettings(language=settings.plan_language, token_budget=settings.plan_token_budget),
        lambda: Models(
            analyst=llms.get("fast"), planner=llms.get("planner"), reviewer=llms.get("reviewer")
        ),
    )
    return Services(processes, plans)
