export const PLAN_STEP_KEYS = ["context", "analysing", "planning", "checking", "fixing", "saving"] as const;

export type PlanStepKey = (typeof PLAN_STEP_KEYS)[number];
export type PlanStepState = "done" | "current" | "pending" | "skipped";

export interface PlanStep {
  key: PlanStepKey;
  state: PlanStepState;
}

// Same as the start of FIX_BAND in backend/app/agents/planner/graph.py: a check or review above
// this belongs to the second round, after the planner fixed what the first review found.
const SECOND_ROUND_FROM = 0.7;

function currentStep(stage: string, progress: number): PlanStepKey | null {
  switch (stage) {
    case "queued":
    case "context":
    case "classifying":
      return "context";
    case "analysing":
    case "planning":
    case "fixing":
    case "saving":
      return stage;
    case "validating":
    case "reviewing":
      return progress >= SECOND_ROUND_FROM ? "fixing" : "checking";
    default:
      return null;
  }
}

/**
 * The plan run as a fixed list of steps, from the job's stage and progress. `sawFixing` tells a
 * second round that ran apart from one that never had to; the job alone cannot say so once it
 * has moved on to saving.
 */
export function planSteps(stage: string, progress: number, sawFixing: boolean): PlanStep[] | null {
  const current = currentStep(stage, progress);
  if (current === null) return null;
  const at = PLAN_STEP_KEYS.indexOf(current);
  return PLAN_STEP_KEYS.map((key, index) => {
    if (index === at) return { key, state: "current" };
    if (index > at) return { key, state: "pending" };
    if (key === "fixing" && !sawFixing) return { key, state: "skipped" };
    return { key, state: "done" };
  });
}

export function formatElapsed(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}
