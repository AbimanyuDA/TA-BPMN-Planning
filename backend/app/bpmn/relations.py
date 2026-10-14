"""Deterministic rule base for gateways (decision D9: the LLM never decides control flow).

Each gateway gets a rule from the Workflow Patterns (R1-R10, van der Aalst et al. 2003) or, when it
touches another gateway, a stack signature in the sense of GAITN (Sungkono et al. 2023). AND and OR
structures without a clean partner are non-free-choice (Desel & Esparza 1995): they are flagged
for a person to decide and are never guessed.
"""

from collections import deque
from dataclasses import dataclass, replace
from typing import Literal

from app.bpmn.activity_graph import back_edges
from app.bpmn.model import BpmnProcess, Element

WORKFLOW_PATTERNS = "van der Aalst, ter Hofstede, Kiepuszewski & Barros (2003), Workflow Patterns"
RULES: dict[str, tuple[str, str]] = {
    "R1": ("Sequence", f"{WORKFLOW_PATTERNS}, WP1"),
    "R2": ("Exclusive choice", f"{WORKFLOW_PATTERNS}, WP4"),
    "R3": ("Simple merge", f"{WORKFLOW_PATTERNS}, WP5"),
    "R4": ("Parallel split", f"{WORKFLOW_PATTERNS}, WP2"),
    "R5": ("Synchronization", f"{WORKFLOW_PATTERNS}, WP3"),
    "R6": ("Multi-choice", f"{WORKFLOW_PATTERNS}, WP6"),
    "R7": ("Synchronizing merge", f"{WORKFLOW_PATTERNS}, WP7; Dijkman, Dumas & Ouyang (2008)"),
    "R8": ("Arbitrary cycle", f"{WORKFLOW_PATTERNS}, WP10"),
    "R9": ("Deferred choice", f"{WORKFLOW_PATTERNS}, WP16"),
    "R10": ("Boundary event (interrupting path)", "Dijkman, Dumas & Ouyang (2008)"),
}
GAITN = "Sungkono, Sarno, Onggo & Haykal (2023), GAITN, JKSU-CIS 35"
NON_FREE_CHOICE = "Desel & Esparza (1995), Free Choice Petri Nets"


@dataclass(frozen=True)
class GatewayRule:
    element_id: str
    element_type: str
    category: Literal["structural", "stack", "review"]
    rule_id: str | None
    rule_name: str
    paired_with: str | None
    change_pattern: Literal["skip", "redo"] | None
    stack: str | None
    needs_human_review: bool
    rationale: str
    citation: str


def classify_relations(process: BpmnProcess) -> list[GatewayRule]:
    return _Classifier(process).run()


class _Classifier:
    def __init__(self, process: BpmnProcess) -> None:
        self._p = process
        self._gateways = [e for e in process.elements if e.kind == "gateway"]
        self._back = back_edges(process)
        # Reachability and join pairing are only needed for AND/OR splits, so both are computed
        # on demand and cached; XOR-only diagrams never pay for them.
        self._reach_cache: dict[str, frozenset[str]] = {}
        self._join_cache: dict[str, str | None] = {}

    def run(self) -> list[GatewayRule]:
        rules = [self._gateway(g) for g in self._gateways]
        rules += [_boundary(e) for e in self._p.elements if e.attached_to]
        return rules

    def _gateway(self, gateway: Element) -> GatewayRule:
        ins, outs = self._p.incoming(gateway.id), self._p.outgoing(gateway.id)
        stack = self._stack_signature(gateway)
        if len(outs) > 1:
            rule = self._split(gateway)
        elif len(ins) > 1:
            rule = self._join(gateway)
        else:
            rule = _rule(
                gateway, "R1", rationale="One flow in and one out: the gateway routes nothing."
            )
        if stack and not rule.needs_human_review:
            return replace(
                rule, category="stack", stack=stack, citation=f"{rule.citation}; {GAITN}"
            )
        return rule

    def _split(self, gateway: Element) -> GatewayRule:
        if gateway.gateway_type == "XOR":
            rule_id = "R9" if gateway.type == "eventBasedGateway" else "R2"
            return _rule(
                gateway,
                rule_id,
                change_pattern=self._xor_pattern(gateway),
                rationale="Exactly one outgoing branch is taken; branches may end separately "
                "(implicit merge).",
            )
        join = self._find_join(gateway)
        if join is None:
            return _review(
                gateway,
                f"No {gateway.gateway_type} join is reached by every branch and fed only by "
                "them, so how the branches synchronise is ambiguous (non-free-choice).",
            )
        rule_id = "R4" if gateway.gateway_type == "AND" else "R6"
        return _rule(
            gateway, rule_id, paired_with=join, rationale=f"Branches synchronise at {join}."
        )

    def _join(self, gateway: Element) -> GatewayRule:
        if gateway.gateway_type == "XOR":
            looping = any(f.id in self._back for f in self._p.incoming(gateway.id))
            return _rule(
                gateway,
                "R8" if looping else "R3",
                rationale="A flow comes back here, so the steps after it can repeat."
                if looping
                else "Continues as soon as any one branch arrives.",
            )
        split = next(
            (
                s.id
                for s in self._gateways
                if s.gateway_type == gateway.gateway_type and self._find_join(s) == gateway.id
            ),
            None,
        )
        if split is None:
            return _review(
                gateway,
                f"This {gateway.gateway_type} join is not the partner of any split: some of its "
                "inputs come from outside one split's branches (non-free-choice).",
            )
        rule_id = "R5" if gateway.gateway_type == "AND" else "R7"
        return _rule(
            gateway,
            rule_id,
            paired_with=split,
            rationale=f"Waits for the branches started at {split}.",
        )

    def _xor_pattern(self, gateway: Element) -> Literal["skip", "redo"] | None:
        outs = self._p.outgoing(gateway.id)
        if any(f.id in self._back for f in outs):
            return "redo"
        for flow in outs:
            target = self._p.element(flow.target)
            if (
                target.kind == "gateway"
                and target.gateway_type == "XOR"
                and len(self._p.incoming(target.id)) > 1
            ):
                return "skip"
        return None

    def _find_join(self, split: Element) -> str | None:
        if split.id not in self._join_cache:
            self._join_cache[split.id] = self._search_join(split)
        return self._join_cache[split.id]

    def _search_join(self, split: Element) -> str | None:
        if split.gateway_type == "XOR" or len(self._p.outgoing(split.id)) < 2:
            return None
        branches = [f.target for f in self._p.outgoing(split.id)]
        candidates = [
            g.id
            for g in self._gateways
            if g.id != split.id
            and g.gateway_type == split.gateway_type
            and len(self._p.incoming(g.id)) > 1
            and all(g.id == b or g.id in self._reach(b) for b in branches)
            and all(self._from_branch(f.source, split.id, branches) for f in self._p.incoming(g.id))
        ]
        if not candidates:
            return None
        distance = self._distances(split.id)
        return min(candidates, key=lambda g: (distance.get(g, 1 << 30), g))

    def _from_branch(self, source: str, split: str, branches: list[str]) -> bool:
        return source == split or any(source == b or source in self._reach(b) for b in branches)

    def _stack_signature(self, gateway: Element) -> str | None:
        for flow in self._p.outgoing(gateway.id):
            target = self._p.element(flow.target)
            if target.kind == "gateway":
                return f"{gateway.gateway_type}>{target.gateway_type}"
        for flow in self._p.incoming(gateway.id):
            source = self._p.element(flow.source)
            if source.kind == "gateway":
                return f"{source.gateway_type}>{gateway.gateway_type}"
        return None

    def _reach(self, start: str) -> frozenset[str]:
        if start not in self._reach_cache:
            self._reach_cache[start] = self._reachable(start)
        return self._reach_cache[start]

    def _reachable(self, start: str) -> frozenset[str]:
        seen: set[str] = set()
        queue = deque(f.target for f in self._p.outgoing(start))
        while queue:
            node = queue.popleft()
            if node not in seen:
                seen.add(node)
                queue.extend(f.target for f in self._p.outgoing(node))
        return frozenset(seen)

    def _distances(self, start: str) -> dict[str, int]:
        distance = {start: 0}
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for flow in self._p.outgoing(node):
                if flow.target not in distance:
                    distance[flow.target] = distance[node] + 1
                    queue.append(flow.target)
        return distance


def _rule(
    element: Element,
    rule_id: str,
    *,
    rationale: str,
    paired_with: str | None = None,
    change_pattern: Literal["skip", "redo"] | None = None,
) -> GatewayRule:
    name, citation = RULES[rule_id]
    return GatewayRule(
        element_id=element.id,
        element_type=element.type,
        category="structural",
        rule_id=rule_id,
        rule_name=name,
        paired_with=paired_with,
        change_pattern=change_pattern,
        stack=None,
        needs_human_review=False,
        rationale=rationale,
        citation=citation,
    )


def _review(element: Element, rationale: str) -> GatewayRule:
    return GatewayRule(
        element_id=element.id,
        element_type=element.type,
        category="review",
        rule_id=None,
        rule_name="Needs a decision",
        paired_with=None,
        change_pattern=None,
        stack=None,
        needs_human_review=True,
        rationale=f"{rationale} The planner will not guess here; confirm the intended behaviour.",
        citation=NON_FREE_CHOICE,
    )


def _boundary(element: Element) -> GatewayRule:
    return _rule(
        element, "R10", rationale=f"Interrupts {element.attached_to} and takes another path."
    )
