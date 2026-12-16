import type { ComparedPart, ComparedPlans, GraphComparison } from "@/lib/api/graphCompare";
import { SIGNIFICANCE } from "./graphText";

/** Two held-out scenarios with five plans each, as fixed in the analysis plan. */
const HELD_OUT_PLANS = 10;

export type Verdict = "better" | "higher" | "equal" | "lower" | "worse";

/** "Better" and "worse" need p below 0.05; the other words only describe the means. */
export function verdict(full: number, text: number, p: number | null): Verdict {
  if (full === text) return "equal";
  const proven = p !== null && p < SIGNIFICANCE;
  if (full > text) return proven ? "better" : "higher";
  return proven ? "worse" : "lower";
}

export interface PlanResult {
  iteration: string;
  part: ComparedPart;
  plans: number;
  full: number;
  text: number;
  p: number | null;
  verdict: Verdict;
  /** Full mode divided by text; null when the usage was not stored. */
  tokenRatio: number | null;
  timeRatio: number | null;
}

export interface Conclusion {
  reading: { changes: number; graphFound: number; textFound: number; graphItems: number; textItems: number } | null;
  main: PlanResult | null;
  earlier: PlanResult[];
}

function planResult(group: ComparedPlans): PlanResult | null {
  const f1 = group.metrics.find((m) => m.metric === "f1");
  const full = f1?.modes.full.mean ?? null;
  const text = f1?.modes.text.mean ?? null;
  if (!f1 || full === null || text === null) return null;
  const { full: own, text: other } = group.cost;
  return {
    iteration: group.iteration,
    part: group.part,
    plans: group.plans_per_mode.full,
    full,
    text,
    p: f1.p.text,
    verdict: verdict(full, text, f1.p.text),
    tokenRatio: own && other?.tokens ? own.tokens / other.tokens : null,
    timeRatio: own && other?.seconds ? own.seconds / other.seconds : null,
  };
}

/** Judging takes a while, so a held-out group counts only once every mode has all its plans. */
function counts(group: ComparedPlans): boolean {
  if (group.part === "development") return false;
  return group.part === "all" || Object.values(group.plans_per_mode).every((n) => n >= HELD_OUT_PLANS);
}

/** What the comparison shows so far. The API lists iterations from old to new. */
export function conclude({ detection, plans }: GraphComparison): Conclusion {
  const tau = detection.representations.find((r) => r.name === "graph_tau");
  const text = detection.representations.find((r) => r.name === "text");
  const results = plans.filter(counts).map(planResult).filter((r) => r !== null);
  const main = results.filter((r) => r.part === "held_out").at(-1) ?? null;
  return {
    reading:
      tau && text
        ? { changes: detection.changes, graphFound: tau.score.tp, textFound: text.score.tp, graphItems: tau.items, textItems: text.items }
        : null,
    main,
    earlier: results.filter((r) => r !== main),
  };
}
