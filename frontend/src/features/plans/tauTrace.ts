import { PLAN_LAYER_ORDER, type Plan, type PlanChange, type PlanCoverage, type PlanStep } from "@/lib/api/types";

export interface TauTraceItem {
  coverage: PlanCoverage;
  steps: PlanStep[];
}

export interface TauTraceEntry {
  change: PlanChange;
  kind: string;
  from: string | null;
  source: string | null;
  parallel: string[];
  chosen: string[];
  items: TauTraceItem[];
  /** Steps for the change that meet no particular checklist item. */
  otherSteps: PlanStep[];
}

const names = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);
const text = (value: unknown): string | null => (typeof value === "string" && value ? value : null);

/** Same as backend/app/plans/stack_source.py: `τ <kind> <outer> → <inner>`, one per task. */
export function stackSource(change: PlanChange): string | null {
  if (!change.type.startsWith("STACK_")) return null;
  const details = change.details ?? {};
  const kind = text(details.to) ?? text(details.stack);
  const outer = text(details.outer);
  const inners = Array.isArray(details.inner) ? names(details.inner) : [text(details.inner)].filter((x): x is string => x !== null);
  if (!kind || !outer || inners.length === 0) return null;
  return inners.map((inner) => `τ ${kind} ${outer} → ${inner}`).join(", ");
}

/** Each τ change of a plan, followed to what the code must keep true and the steps that do it. */
export function tauTrace(plan: Plan): TauTraceEntry[] {
  const steps = new Map(plan.steps.map((s) => [s.id, s]));
  const order = (layer: string) => PLAN_LAYER_ORDER.indexOf(layer as (typeof PLAN_LAYER_ORDER)[number]);
  return plan.changes
    .filter((change) => change.type.startsWith("STACK_"))
    .map((change) => {
      const details = change.details ?? {};
      const items = plan.checklist_coverage
        .filter((c) => c.change_id === change.id)
        .sort((a, b) => order(a.layer) - order(b.layer))
        .map((coverage) => ({
          coverage,
          steps: coverage.step_ids.map((id) => steps.get(id)).filter((s): s is PlanStep => s !== undefined),
        }));
      const used = new Set(items.flatMap((i) => i.coverage.step_ids));
      return {
        change,
        kind: text(details.to) ?? text(details.stack) ?? "",
        from: text(details.from),
        source: stackSource(change),
        parallel: names(details.parallel_branches),
        chosen: names(details.chosen_branches),
        items,
        otherSteps: plan.steps.filter((s) => s.change_ids.includes(change.id) && !used.has(s.id)),
      };
    });
}
