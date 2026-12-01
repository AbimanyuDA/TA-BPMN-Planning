"""Local acyclic structured-gateway policy; not a universal BPMN validator.

Token abstraction: tasks are atomic, XOR chooses any outgoing flow (conditions
are nondeterministic), AND forks/joins atomically. Subprocesses are checked as
separate scopes and treated as atomic in their parent. Standard subprocess loops
are abstracted as eventually exiting; this is not a termination proof. State
bounds fail closed.
"""

import argparse
import json
from collections import deque
from pathlib import Path
from typing import Any, cast

from lxml import etree as E

B = "http://www.omg.org/spec/BPMN/20100524/MODEL"
Q = f"{{{B}}}"
GATEWAYS = {"exclusiveGateway", "parallelGateway"}
TASKS = {
    "task",
    "userTask",
    "serviceTask",
    "manualTask",
    "scriptTask",
    "businessRuleTask",
    "sendTask",
    "receiveTask",
    "callActivity",
    "subProcess",
}
EVENTS = {"startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent"}
IGNORE = {
    "sequenceFlow",
    "incoming",
    "outgoing",
    "laneSet",
    "documentation",
    "extensionElements",
    "association",
    "textAnnotation",
    "dataObject",
    "dataObjectReference",
    "dataStoreReference",
    "property",
    "ioSpecification",
    "artifact",
    "standardLoopCharacteristics",
    "multiInstanceLoopCharacteristics",
}


def _kind(element: E._Element) -> str:
    return E.QName(element).localname


def _scope(scope: E._Element, bound: int, report: dict[str, Any]) -> list[str]:
    sid = scope.get("id") or "<unnamed>"
    errors = []
    report.update(
        {
            "id": sid,
            "pairs": [],
            "token_states": 0,
            "token_result": "not explored",
            "assumptions": [],
        }
    )

    def error(msg: str) -> None:
        errors.append(f"{sid}: {msg}")

    nodes, flows = {}, []
    for child in scope:
        if not isinstance(child.tag, str) or E.QName(child).namespace != B:
            continue
        kind = _kind(child)
        if kind == "sequenceFlow":
            flows.append(child)
            continue
        if kind in IGNORE:
            continue
        ident = child.get("id")
        if not ident or ident in nodes:
            error(f"{kind} has missing or duplicate node id {ident}")
            continue
        nodes[ident] = child
        if kind not in GATEWAYS | TASKS | EVENTS:
            error(f"{ident} ({kind}): unsupported node type")
        if kind == "intermediateCatchEvent":
            error(f"{ident}: intermediate catch events are unsupported")
        if kind == "subProcess" and child.get("triggeredByEvent", "false").lower() in (
            "true",
            "1",
        ):
            error(f"{ident}: event subprocesses are unsupported")
        if kind in EVENTS and any(
            isinstance(c.tag, str)
            and (_kind(c).endswith("EventDefinition") or _kind(c) == "eventDefinitionRef")
            for c in child
        ):
            error(f"{ident} ({kind}): only none events are supported")
        loop = child.find(Q + "standardLoopCharacteristics")
        if loop is not None:
            report["assumptions"].append(
                f"{ident}: standard loop eventually exits; termination not proven"
            )
            condition = loop.find(Q + "loopCondition")
            if (
                kind != "subProcess"
                or condition is None
                or not "".join(condition.itertext()).strip()
            ):
                error(f"{ident}: standard loop requires a subprocess and nonempty loopCondition")
        if child.find(Q + "multiInstanceLoopCharacteristics") is not None:
            error(f"{ident}: multi-instance loops are unsupported")
    inc: dict[str, list[tuple[str, str]]] = {n: [] for n in nodes}
    out: dict[str, list[tuple[str, str]]] = {n: [] for n in nodes}
    flowids = set()
    for f in flows:
        fid, a, b = f.get("id"), f.get("sourceRef"), f.get("targetRef")
        if not fid or fid in flowids:
            error(f"sequenceFlow missing or duplicate id {fid}")
            continue
        flowids.add(fid)
        if a not in nodes or b not in nodes:
            error(f"flow {fid} has unknown endpoint")
            continue
        out[a].append((fid, b))
        inc[b].append((fid, a))
        if _kind(nodes[a]).endswith("Gateway") and _kind(nodes[b]).endswith("Gateway"):
            error(
                f"{fid}: direct gateway-to-gateway flow requires an activity "
                "or explicit outcome between gateways"
            )
        conditions = f.findall(Q + "conditionExpression")
        if len(conditions) > 1 or any(not "".join(c.itertext()).strip() for c in conditions):
            error(f"flow {fid} has malformed condition")
        if conditions and (_kind(nodes[a]) != "exclusiveGateway" or len(out.get(a, [])) < 1):
            error(f"flow {fid} has unsupported condition source")
    starts = [n for n in nodes if _kind(nodes[n]) == "startEvent"]
    ends = [n for n in nodes if _kind(nodes[n]) == "endEvent"]
    if len(starts) != 1:
        error(f"expected exactly one startEvent, found {len(starts)}")
    if len(ends) != 1:
        error(f"expected exactly one endEvent, found {len(ends)}")
    splits, joins = [], []
    for n, el in nodes.items():
        kind = _kind(el)
        i, o = len(inc[n]), len(out[n])
        if kind in GATEWAYS:
            direction = el.get("gatewayDirection", "Unspecified")
            expected = (
                "Diverging" if i == 1 and o >= 2 else "Converging" if i >= 2 and o == 1 else None
            )
            if direction not in ("Unspecified", expected):
                error(f"{n}: gatewayDirection conflicts with degree")
            if i == 1 and o >= 2:
                splits.append(n)
            elif i >= 2 and o == 1:
                joins.append(n)
            else:
                error(f"{n} ({kind}): gateway must be a pure split or join")
        elif kind == "startEvent":
            if i != 0 or o != 1:
                error(f"{n}: start must have zero incoming and one outgoing")
        elif kind == "endEvent":
            if i != 1 or o != 0:
                error(f"{n}: end must have one incoming and zero outgoing")
        elif i != 1 or o != 1:
            error(f"{n} ({kind}): must have one incoming and one outgoing")
        for fid, _ in out[n]:
            flow = next(f for f in flows if f.get("id") == fid)
            if flow.find(Q + "conditionExpression") is not None and not (
                kind == "exclusiveGateway" and n in splits
            ):
                error(f"{fid}: condition requires an exclusive split")
        default = el.get("default")
        if n in splits and kind == "exclusiveGateway":
            if not default:
                error(f"{n}: exclusive split requires one default flow")
            for fid, _ in out[n]:
                flow = next(f for f in flows if f.get("id") == fid)
                if fid != default and flow.find(Q + "conditionExpression") is None:
                    error(f"{fid}: non-default flow requires a condition")
        if default and (
            kind != "exclusiveGateway" or n not in splits or default not in [f for f, _ in out[n]]
        ):
            error(f"{n}: invalid default flow {default}")
        if default:
            default_flow = next((flow for flow in flows if flow.get("id") == default), None)
            if (
                default_flow is not None
                and default_flow.find(Q + "conditionExpression") is not None
            ):
                error(f"{n}: default flow has condition")
    if errors:
        return errors
    # Topological order establishes termination and lets us calculate dominance.
    degree = {n: len(inc[n]) for n in nodes}
    queue = deque(n for n in nodes if degree[n] == 0)
    order = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for _, v in out[n]:
            degree[v] -= 1
            if degree[v] == 0:
                queue.append(v)
    if len(order) != len(nodes):
        return [*errors, f"{sid}: cycles/loops unsupported"]
    start, end = starts[0], ends[0]
    dom: dict[str, set[str]] = {}
    post: dict[str, set[str]] = {}
    for n in order:
        pred = [dom[p] for _, p in inc[n]]
        dom[n] = {n} | (set.intersection(*pred) if pred else set())
    for n in reversed(order):
        succ = [post[v] for _, v in out[n]]
        post[n] = {n} | (set.intersection(*succ) if succ else set())
    if any(start not in dom[n] or end not in post[n] for n in nodes):
        error("all nodes must be reachable from start and reach end")
    paired = set()
    for s in splits:
        candidates = [j for j in joins if j in post[s] and s in dom[j]]
        # First common postdominator join, even if its type is wrong.
        candidates.sort(key=lambda j: order.index(j))
        if not candidates:
            error(f"{s} ({_kind(nodes[s])}): unpaired split")
            continue
        j = candidates[0]
        if j in paired:
            error(f"{s}: join {j} is shared")
        paired.add(j)
        report["pairs"].append({"split": s, "join": j, "type": _kind(nodes[s])})
        if _kind(nodes[s]) != _kind(nodes[j]):
            error(f"{s}: split type does not match join {j}")
        regions = []
        for _, first in out[s]:
            seen, todo = set(), [first]
            while todo:
                n = todo.pop()
                if n == j or n in seen:
                    continue
                seen.add(n)
                todo.extend(v for _, v in out[n])
            regions.append(seen)
        for idx, region in enumerate(regions):
            if any(region & other for other in regions[:idx]):
                error(f"{s}: branches merge before join {j}")
                break
            if any(
                any(p != s and p not in region for _, p in inc[n])
                or any(v != j and v not in region for _, v in out[n])
                for n in region
            ):
                error(f"{s}: branch crosses region boundary before join {j}")
                break
    for j in joins:
        if j not in paired:
            error(f"{j} ({_kind(nodes[j])}): unpaired join")
    if errors:
        return errors
    # Markings are multisets of sequence-flow IDs; multiple enabled transitions
    # are explored in all orders. Duplicates are errors, never normalized away.
    initial = tuple(f for f, _ in out[start])
    pending = [initial]
    markings_seen: set[tuple[str, ...]] = set()
    completed = False
    while pending:
        marking = tuple(sorted(pending.pop()))
        if marking in markings_seen:
            continue
        markings_seen.add(marking)
        if len(markings_seen) > bound:
            error(f"token exploration inconclusive: state bound {bound} exceeded")
            break
        if len(set(marking)) != len(marking):
            error("duplicate tokens on a flow")
            break
        enabled = []
        for n, node in nodes.items():
            if n == start:
                continue
            incoming = [f for f, _ in inc[n]]
            if _kind(node) == "parallelGateway" and n in joins:
                if all(f in marking for f in incoming):
                    enabled.append((n, incoming))
            else:
                enabled.extend((n, [f]) for f in incoming if f in marking)
        if not enabled:
            error("token deadlock or path never completed")
            break
        for n, consumed in enabled:
            rest = list(marking)
            for consumed_flow in consumed:
                rest.remove(consumed_flow)
            if n == end:
                if rest:
                    error("end reached with leftover tokens")
                else:
                    completed = True
                continue
            outgoing = [f for f, _ in out[n]]
            choices = (
                [[f] for f in outgoing]
                if n in splits and _kind(nodes[n]) == "exclusiveGateway"
                else [outgoing]
            )
            pending.extend(tuple(rest + choice) for choice in choices)
    if not completed and not errors:
        error("no completed token path")
    report["token_states"] = len(markings_seen)
    report["token_result"] = "failed" if errors else "passed"
    return errors


def analyze_gateway_policy(raw: bytes, bound: int = 100000) -> dict[str, Any]:
    report: dict[str, Any] = {
        "errors": [],
        "scopes": [],
        "assumptions": [
            "Atomic tasks; XOR conditions are nondeterministic; AND forks and joins atomically.",
            "Standard-loop subprocesses are assumed eventually to exit; termination is not proven.",
        ],
    }
    if bound <= 0:
        report["errors"].append("token state bound must be positive")
        return report
    try:
        if b"<!DOCTYPE" in raw.upper():
            raise ValueError("DOCTYPE is not allowed")
        root = E.fromstring(raw, E.XMLParser(resolve_entities=False, no_network=True))
    except (E.XMLSyntaxError, ValueError, TypeError) as exc:
        report["errors"].append(str(exc))
        return report
    ids = set()
    for element in root.iter():
        ident = element.get("id")
        if ident:
            if ident in ids:
                report["errors"].append(f"duplicate XML id: {ident}")
            ids.add(ident)
    scopes = root.xpath("//b:process | //b:subProcess", namespaces={"b": B})
    if not root.xpath("//b:process", namespaces={"b": B}):
        report["errors"].append("document has no BPMN process")
    for scope in scopes:
        scope_report: dict[str, Any] = {}
        errors = _scope(scope, bound, scope_report)
        scope_report["errors"] = errors
        report["scopes"].append(scope_report)
        report["errors"].extend(errors)
    return report


def validate_gateway_policy(raw: bytes, bound: int = 100000) -> list[str]:
    return cast(list[str], analyze_gateway_policy(raw, bound)["errors"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--bound", type=int, default=100000)
    args = parser.parse_args()
    files = []
    for path in map(Path, args.paths):
        files.extend(sorted(path.rglob("*.bpmn")) if path.is_dir() else [path])
    report = {str(p): analyze_gateway_policy(p.read_bytes(), args.bound) for p in files}
    print(json.dumps(report, indent=2))
    return int(not files or any(item["errors"] for item in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())
