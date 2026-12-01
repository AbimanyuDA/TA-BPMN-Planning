"""Local research profile: one completion point in every control-flow scope."""

from lxml import etree

from app.bpmn.gateway_policy import validate_gateway_policy

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"


def validate_finish_scope(process: etree._Element) -> None:
    scopes = [process, *process.iter(f"{{{BPMN}}}subProcess")]
    for scope in scopes:
        ends = scope.findall(f"{{{BPMN}}}endEvent")
        scope_id = scope.get("id", "<unnamed>")
        if len(ends) != 1:
            raise ValueError(f"{scope_id}: standardized scope requires exactly one end event")
        end_id = ends[0].get("id", "")
        flows = scope.findall(f"{{{BPMN}}}sequenceFlow")
        nodes = {
            node.get("id", ""): node
            for node in scope
            if isinstance(node.tag, str)
            and etree.QName(node).namespace == BPMN
            and (
                etree.QName(node).localname in {"task", "callActivity", "subProcess"}
                or etree.QName(node).localname.endswith(("Task", "Gateway", "Event"))
            )
        }
        links: dict[str, list[str]] = {ident: [] for ident in nodes}
        reverse: dict[str, list[str]] = {ident: [] for ident in nodes}
        for flow in flows:
            source, target = flow.get("sourceRef", ""), flow.get("targetRef", "")
            if source not in nodes or target not in nodes:
                raise ValueError(f"{scope_id}: dangling flow reference")
            links[source].append(target)
            reverse[target].append(source)
        incoming = [flow for flow in flows if flow.get("targetRef") == end_id]
        if len(incoming) != 1:
            raise ValueError(f"{scope_id}: end requires one incoming flow; use an explicit join")
        if any(flow.get("sourceRef") == end_id for flow in flows):
            raise ValueError(f"{scope_id}: end event cannot have outgoing flow")
        for ident, node in nodes.items():
            kind = etree.QName(node).localname
            if len(reverse[ident]) > 1 and not kind.endswith("Gateway"):
                raise ValueError(f"{scope_id}: {ident} requires an explicit join")
            if not links[ident] and ident != end_id:
                raise ValueError(f"{scope_id}: dangling activity {ident}")

        def reachable(seeds: list[str], graph: dict[str, list[str]]) -> set[str]:
            seen: set[str] = set()
            pending = list(seeds)
            while pending:
                ident = pending.pop()
                if ident not in seen:
                    seen.add(ident)
                    pending.extend(graph[ident])
            return seen

        starts = [ident for ident, node in nodes.items() if node.tag == f"{{{BPMN}}}startEvent"]
        if reachable(starts, links) != set(nodes) or reachable([end_id], reverse) != set(nodes):
            raise ValueError(f"{scope_id}: unreachable activity or path cannot reach end")
        for ident, node in nodes.items():
            kind = etree.QName(node).localname
            if (
                kind.endswith("Gateway")
                and (
                    node.get("gatewayDirection") == "Converging"
                    or (len(reverse[ident]) > 1 and len(links[ident]) == 1)
                )
                and (
                    node.get("default")
                    or any(
                        flow.find(f"{{{BPMN}}}conditionExpression") is not None
                        for flow in flows
                        if flow.get("sourceRef") == node.get("id")
                    )
                )
            ):
                raise ValueError(f"{scope_id}: join outgoing flow must be unconditional")

    errors = validate_gateway_policy(etree.tostring(process))
    if errors:
        raise ValueError("; ".join(errors))
