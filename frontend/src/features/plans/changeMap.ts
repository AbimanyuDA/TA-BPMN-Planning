import type { PlanChange, PlanStep } from "@/lib/api/types";
import { SERVICE_ORDER, serviceOf, type Service } from "./services";

export interface ChangeRow {
  change: PlanChange;
  name: string;
  steps: string[][]; // step ids, one list per column
}

export interface ChangeMap {
  columns: Service[];
  rows: ChangeRow[];
}

const QUOTED = /"([^"]+)"/;

/**
 * Which steps build each BPMN change, one column per layer: the other view of a plan grouped by
 * layer. A step that serves several changes is cited in each of their rows. Changes no step cites
 * are left out. The Markdown export uses the same rule (backend/app/plans/change_map.py).
 */
export function changeMap(plan: { changes: PlanChange[]; steps: PlanStep[] }): ChangeMap {
  const layerOf = new Map(plan.steps.map((s) => [s.id, serviceOf(s)]));
  const used = new Set(layerOf.values());
  const columns = SERVICE_ORDER.filter((c) => used.has(c));
  const rows = plan.changes.flatMap((change) => {
    const cited = plan.steps.filter((s) => s.change_ids.includes(change.id)).map((s) => s.id);
    if (cited.length === 0) return [];
    const steps = columns.map((c) => cited.filter((id) => layerOf.get(id) === c));
    return [{ change, name: changeName(change.summary), steps }];
  });
  return { columns, rows };
}

/** The element a change is about is the first quoted name in its summary. */
export function changeName(summary: string): string {
  return QUOTED.exec(summary)?.[1] ?? summary;
}
