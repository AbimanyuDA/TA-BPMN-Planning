import type { MarkerKind } from "@/features/processes/BpmnCanvas";
import type { PlanChange, PlanStep } from "@/lib/api/types";

export type Side = "before" | "after";
export type Markers = Record<string, MarkerKind[]>;
export interface DiagramIds {
  before: Set<string>;
  after: Set<string>;
}

/** Changes whose element is gone from the new diagram; they are drawn on the old one. */
const REMOVALS = new Set(["ACTIVITY_REMOVED", "REMOVE_TASK_WITH_REWIRE", "REMOVE_DECISION"]);
const BRANCHES = new Set(["ADD_BRANCH", "REMOVE_BRANCH"]);

const isId = (value: unknown): value is string => typeof value === "string" && value !== "";

/** "tau:A>B" names the τ between gateways A and B; anything else names one element. */
function gatewaysOf(key: unknown): string[] {
  if (!isId(key)) return [];
  if (!key.startsWith("tau:")) return key.includes(">") ? [] : [key];
  return key.slice(4).split(">").filter(isId);
}

/** The BPMN elements a change is about, as the reader would point at them on the diagram. */
export function elementsOf(change: PlanChange): string[] {
  const details = change.details ?? {};
  let found: string[];
  if (BRANCHES.has(change.type)) {
    // The key is the task before the choice; the branch itself is what is new or gone.
    found = gatewaysOf(details.to ?? details.to_old);
  } else if (change.type === "ADD_DECISION" || change.type === "REMOVE_DECISION") {
    found = [details.gateway].filter(isId);
  } else if (change.type.startsWith("STACK_")) {
    found = [details.outer, ...[details.inner].flat()].filter(isId);
  } else if (change.type === "NOTE_CHANGED" && isId(details.element)) {
    found = [details.element];
  } else {
    found = gatewaysOf(change.new_key ?? change.old_key);
  }
  return [...new Set(found)];
}

/** The diagram a change is drawn on: removals on the old one, everything else on the new one. */
export function diagramSide(change: PlanChange): Side {
  return REMOVALS.has(change.type) ? "before" : "after";
}

/** Markers for both diagrams. After: new where the old diagram lacks the element, changed
 * otherwise. Before: removed for what is gone, changed for what the edit touched. */
export function planMarkers(changes: PlanChange[], ids: DiagramIds): Record<Side, Markers> {
  const marks: Record<Side, Map<string, MarkerKind>> = { before: new Map(), after: new Map() };
  const rank: Record<string, number> = { changed: 0, removed: 1, added: 2 };
  const put = (side: Side, id: string, kind: MarkerKind) => {
    const current = marks[side].get(id);
    if (!current || (rank[kind] ?? 0) > (rank[current] ?? 0)) marks[side].set(id, kind);
  };

  for (const change of changes) {
    for (const id of elementsOf(change)) {
      if (diagramSide(change) === "before") {
        if (ids.before.has(id)) put("before", id, "removed");
        continue;
      }
      if (ids.after.has(id)) put("after", id, ids.before.has(id) ? "changed" : "added");
      if (ids.before.has(id)) put("before", id, "changed");
    }
  }
  const asMarkers = (map: Map<string, MarkerKind>): Markers =>
    Object.fromEntries([...map].map(([id, kind]) => [id, [kind]]));
  return { before: asMarkers(marks.before), after: asMarkers(marks.after) };
}

export function legendCounts(markers: Markers): { added: number; changed: number; removed: number } {
  const kinds = Object.values(markers).flat();
  const count = (kind: MarkerKind) => kinds.filter((k) => k === kind).length;
  return { added: count("added"), changed: count("changed"), removed: count("removed") };
}

/** The changes at one element of one diagram. */
export function changesAt(changes: PlanChange[], side: Side, id: string, ids: DiagramIds): PlanChange[] {
  if (!ids[side].has(id)) return [];
  return changes.filter((change) => {
    if (!elementsOf(change).includes(id)) return false;
    return side === "before" || diagramSide(change) === "after";
  });
}

/** The steps that serve any of the changes, in the plan's order. */
export function stepsServing(steps: PlanStep[], changeIds: string[]): PlanStep[] {
  const wanted = new Set(changeIds);
  return steps.filter((step) => step.change_ids.some((id) => wanted.has(id)));
}

/** Every element of the BPMN's processes, the processes included, with its name. */
export function bpmnNames(xml: string): Map<string, string> {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const names = new Map<string, string>();
  for (const process of Array.from(doc.getElementsByTagNameNS("*", "process"))) {
    for (const element of [process, ...Array.from(process.getElementsByTagName("*"))]) {
      if (element.id) names.set(element.id, element.getAttribute("name") ?? "");
    }
  }
  return names;
}

export function bpmnIds(xml: string): Set<string> {
  return new Set(bpmnNames(xml).keys());
}
