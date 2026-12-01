"""The invisible non-prime task a stack change comes from, as the plan cites it.

Each step for a stack change can then be traced back to the two BPMN gateways that form the stack
(docs/metode-invisible-non-prime.md §6). The source is read from the change alone, so the same
plan always cites the same tasks.
"""

from app.plans.models import ChangeRef


def stack_source(change: ChangeRef) -> str | None:
    """`τ XOR-AND <outer> → <inner>`, one per task: two for AND-OR, which has a task for each of
    its blocks. The stack is the one the structure ends up as; for a dissolved stack, the one
    that was there."""
    if not change.type.startswith("STACK_"):
        return None
    details = change.details
    kind = details.get("to") or details.get("stack")
    outer, inner = details.get("outer"), details.get("inner")
    if not (kind and outer and inner):
        return None  # a plan made before stack changes were kept
    inners = inner if isinstance(inner, list) else [inner]
    return ", ".join(f"τ {kind} {outer} → {gateway}" for gateway in inners)
