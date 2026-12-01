from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.bpmn.activity_graph import build_activity_graph, without_stack_labels
from app.bpmn.model import BpmnProcess
from app.bpmn.relations import GatewayRule, classify_relations
from app.diff.atomic import atomic_changes
from app.diff.changes import Change
from app.diff.composite import with_composites
from app.diff.decisions import with_decisions
from app.diff.matcher import Matching, MatchSettings, match_activities
from app.diff.notes import gateway_and_process_notes
from app.diff.similarity import NameScorer
from app.diff.stack_changes import stack_changes
from app.diff.subprocess_links import without_subprocess_links
from app.embedding.base import Embedder
from app.rules.templates import with_checklists

_CATEGORY_ORDER = {"composite": 0, "node": 1, "actor": 2, "relation": 3, "data": 4}


@dataclass(frozen=True)
class DiffResult:
    matching: Matching
    changes: tuple[Change, ...]
    relations: tuple[GatewayRule, ...]  # rule base applied to the new version
    warnings: tuple[str, ...]


def diff_processes(
    old: BpmnProcess,
    new: BpmnProcess,
    embedder: Embedder | None,
    settings: MatchSettings,
    *,
    confirmed: Mapping[str, str] | None = None,
    rejected: Iterable[tuple[str, str]] = (),
    scorer: NameScorer | None = None,
) -> DiffResult:
    old_graph, new_graph = build_activity_graph(old), build_activity_graph(new)
    if settings.stack_handling == "generic":
        old_graph, new_graph = without_stack_labels(old_graph), without_stack_labels(new_graph)
    matching = match_activities(
        old_graph,
        new_graph,
        embedder,
        settings,
        confirmed=confirmed,
        rejected=rejected,
        scorer=scorer,
    )
    relations = classify_relations(new)
    review = frozenset(r.element_id for r in relations if r.needs_human_review)

    changes = atomic_changes(old_graph, new_graph, old, new, matching, review)
    changes += gateway_and_process_notes(old, new)
    changes = with_composites(changes, old_graph, new_graph, matching)
    changes = with_decisions(changes, old, new, old_graph, new_graph, matching)
    changes += stack_changes(old_graph, new_graph, matching)
    changes = without_subprocess_links(with_checklists(changes), old_graph, new_graph)
    changes.sort(key=lambda c: (_CATEGORY_ORDER[c.category], c.type, c.id))
    return DiffResult(
        matching=matching,
        changes=tuple(changes),
        relations=tuple(relations),
        warnings=tuple(old_graph.warnings + new_graph.warnings + matching.warnings),
    )
