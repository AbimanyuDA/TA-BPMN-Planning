import type { Change, DiffResult } from "@/lib/api/types";
import type { MarkerKind } from "./BpmnCanvas";

const ADDED_TYPES = new Set(["ACTIVITY_ADDED", "INSERT_TASK"]);
const REMOVED_TYPES = new Set(["ACTIVITY_REMOVED", "REMOVE_TASK_WITH_REWIRE"]);

/** Canvas markers for the new diagram: what was added, what changed, what needs a decision. */
export function markersFor(diff: DiffResult): Record<string, MarkerKind[]> {
  const marks = new Map<string, Set<MarkerKind>>();
  const mark = (id: unknown, kind: MarkerKind) => {
    if (typeof id !== "string" || !id || id.startsWith("tau:")) return;
    const kinds = marks.get(id) ?? new Set<MarkerKind>();
    kinds.add(kind);
    marks.set(id, kinds);
  };

  for (const change of diff.changes) {
    if (REMOVED_TYPES.has(change.type) || change.type === "REMOVE_DECISION") continue;
    if (change.type === "ADD_DECISION") {
      // The new thing is the gateway; the step in front of it has its own change if it is new.
      mark(change.details.gateway, "added");
      continue;
    }
    mark(change.new_key, ADDED_TYPES.has(change.type) ? "added" : "changed");
    if (change.type === "NOTE_CHANGED") mark(change.details.element, "changed"); // gateway notes have no key
    mark(change.details.gateway, "changed");
    if (change.type.startsWith("STACK_") && change.type !== "STACK_DISSOLVED") {
      // A τ has no shape; its stack shows at the choice and the block's gateways.
      mark(change.details.outer, "changed");
      for (const inner of [change.details.inner].flat()) mark(inner, "changed");
    }
    if (change.needs_human) mark(change.new_key, "review");
  }
  for (const rule of diff.relations) {
    if (rule.needs_human_review) mark(rule.element_id, "review");
  }

  return Object.fromEntries(
    [...marks].map(([id, kinds]) => [id, kinds.has("added") ? [...kinds].filter((k) => k !== "changed") : [...kinds]]),
  );
}

/** Changes a reader should see first: composites, and atomic changes no composite explains. */
export function topLevel(changes: Change[]): Change[] {
  return changes.filter((change) => change.covered_by === null);
}
