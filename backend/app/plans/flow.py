"""The new version of the process as text, in flow order, for the planning agents.

The changes say what is different; only the flow says what happens before and after, who does it
and what a step waits for. It is read from the activity graph, so a gateway appears as the
relation it stands for. What an invisible non-prime task means is written only when the stacks
are handled ("full"): without that, it is a step with no code like any other invisible one
(docs/metode-invisible-non-prime.md §8).
"""

from collections.abc import Collection, Iterator
from typing import Literal

from app.bpmn.activity_graph import (
    Activity,
    ActivityGraph,
    Relation,
    Stack,
    build_activity_graph,
    without_stack_labels,
)
from app.bpmn.model import BpmnProcess
from app.diff.describe import task_type

_SPLIT = {
    "XOR": "exclusive choice{name}: exactly one of",
    "AND": "parallel split{name}: all of",
    "OR": "inclusive choice{name}: one or more of",
}
_JOIN = {
    "XOR": "after any one of {sources} is done",
    "AND": "after all of {sources} are done",
    "OR": "after every chosen one of {sources} is done",
}
_STACK_MEANING = {
    "XOR-AND": "the choice leads into a parallel block: once a case enters it, every branch has "
    "to finish before the case moves on",
    "XOR-OR": "the choice leads into an inclusive block: one or more branches are chosen, and the "
    "case moves on when every chosen one has finished",
    "AND-OR": "the choice is between a parallel block, where every branch has to finish, and an "
    "inclusive block, where only the chosen ones do; the case has to know which block it is in",
}
_BLOCK = {"AND": "parallel", "OR": "inclusive"}


def flow_lines(
    process: BpmnProcess, new_keys: Collection[str], handling: Literal["full", "generic"]
) -> tuple[str, ...]:
    graph = build_activity_graph(process)
    if handling == "generic":
        graph = without_stack_labels(graph)
    order = _in_flow_order(graph)
    names = _names(graph, order)
    return tuple(
        line
        for key in order
        for line in _activity_lines(graph.activity(key), graph, process, names, new_keys)
    )


def _activity_lines(
    activity: Activity,
    graph: ActivityGraph,
    process: BpmnProcess,
    names: dict[str, str],
    new_keys: Collection[str],
) -> Iterator[str]:
    yield f"- {names[activity.key]} ({_about(activity, process, new_keys)})"
    yield from (f'    note: "{note}"' for note in activity.notes)
    joins: dict[tuple[str | None, str], list[Relation]] = {}
    for relation in graph.incoming(activity.key):
        if relation.role == "JOIN":
            joins.setdefault((relation.gateway, relation.type), []).append(relation)
    for (gateway, kind), relations in joins.items():
        sources = ", ".join(names[r.source] for r in relations)
        yield f"    starts {_JOIN[kind].format(sources=sources)}"
        yield from _gateway_notes(process, gateway)
    splits: dict[tuple[str | None, str], list[Relation]] = {}
    for relation in graph.outgoing(activity.key):
        if relation.role == "SPLIT":
            splits.setdefault((relation.gateway, relation.type), []).append(relation)
        else:
            yield f"    then -> {names[relation.target]}"
    for (gateway, kind), relations in splits.items():
        title = process.element(gateway).name if gateway and process.has(gateway) else ""
        yield "    then " + _SPLIT[kind].format(name=f' "{title}"' if title else "")
        yield from _gateway_notes(process, gateway)
        for relation in relations:
            yield f"      {_branch(relation)}-> {names[relation.target]}"


def _branch(relation: Relation) -> str:
    label = f'"{relation.label}" ' if relation.label else ""
    return label + (f"when {relation.condition} " if relation.condition else "")


def _gateway_notes(process: BpmnProcess, gateway: str | None) -> Iterator[str]:
    if gateway and process.has(gateway):
        yield from (f'    note: "{note}"' for note in process.element(gateway).notes)


def _about(activity: Activity, process: BpmnProcess, new_keys: Collection[str]) -> str:
    if activity.kind == "invisible":
        if activity.stack is None:
            return "routing only, no code of its own"
        return _stack(activity.stack, process)
    kind = task_type(activity.type) if activity.kind == "task" else "event"
    parts = [activity.lane, kind, "NEW" if activity.key in new_keys else None]
    return ", ".join(p for p in parts if p)


def _stack(stack: Stack, process: BpmnProcess) -> str:
    inner = process.element(stack.inner).gateway_type if process.has(stack.inner) else None
    block = _BLOCK.get(inner or "", "")
    if stack.side == "JOIN":
        return f"end of the {block} block of the {stack.kind} stack"
    return f"start of the {block} block of a {stack.kind} stack: {_STACK_MEANING[stack.kind]}"


def _names(graph: ActivityGraph, order: list[str]) -> dict[str, str]:
    invisible = [key for key in order if graph.activity(key).kind == "invisible"]
    numbered = {key: f"[R{n}]" for n, key in enumerate(invisible, start=1)}
    return {key: numbered.get(key) or f'"{graph.activity(key).name or key}"' for key in order}


def _in_flow_order(graph: ActivityGraph) -> list[str]:
    """Every step after the ones that lead to it; a loop is entered once, where it starts."""
    done: list[str] = []
    seen: set[str] = set()
    keys = [a.key for a in graph.activities]
    starts = [k for k in keys if not graph.predecessors(k)]
    # The list is turned around at the end, so what comes last is visited first: steps no start
    # reaches (a loop on its own) go after the rest only if the starts are already seen.
    for key in [*reversed(starts), *keys]:
        _visit(graph, key, seen, done)
    return done[::-1]


def _visit(graph: ActivityGraph, start: str, seen: set[str], done: list[str]) -> None:
    if start in seen:
        return
    seen.add(start)
    stack = [(start, iter(reversed(graph.successors(start))))]
    while stack:
        key, successors = stack[-1]
        following = next((s for s in successors if s not in seen), None)
        if following is None:
            done.append(key)
            stack.pop()
        else:
            seen.add(following)
            stack.append((following, iter(reversed(graph.successors(following)))))
