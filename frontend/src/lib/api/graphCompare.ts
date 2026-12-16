import { request } from "./client";
import type { Prf, Stat } from "./stackEval";

/** Full and generic plans come from the graph; text and elements plans were written without it. */
export type CompareMode = "full" | "generic" | "text" | "elements";
export type Baseline = Exclude<CompareMode, "full">;
export const COMPARE_MODES: CompareMode[] = ["full", "generic", "text", "elements"];

export interface Representation {
  name: string;
  graph: boolean;
  score: Prf;
  /** Lines or changes a reader has to go through. */
  items: number;
  /** The same drafts with every id regenerated. */
  score_new_ids: Prf;
  items_new_ids: number;
}

export interface ModeMetric {
  metric: string;
  modes: Record<CompareMode, Stat>;
  /** Full mode against each other mode, Mann-Whitney U, two-sided. */
  p: Record<Baseline, number | null>;
}

export interface ComparedScenario {
  id: string;
  title: string;
  held_out: boolean;
  metrics: ModeMetric[];
}

/** Held-out scenarios are kept apart from the ones the planner rules were revised on. The extra test
 * is a later held-out test of the same frozen iteration, reported on its own. */
export type ComparedPart = "all" | "held_out" | "extra" | "development";

/** Mean per plan; tokens read and written together. */
export interface PlanCost {
  tokens: number;
  seconds: number;
}

export interface ComparedPlans {
  iteration: string;
  part: ComparedPart;
  judge: string;
  plans_per_mode: Record<CompareMode, number>;
  cost: Partial<Record<CompareMode, PlanCost>>;
  metrics: ModeMetric[];
  scenarios: ComparedScenario[];
}

export interface GraphComparison {
  detection: { scenarios: number; changes: number; representations: Representation[] };
  plans: ComparedPlans[];
}

/** With the graph against without it; 404 when the project has no case study. */
export function getGraphComparison(projectId: string): Promise<GraphComparison> {
  return request<GraphComparison>(`/projects/${encodeURIComponent(projectId)}/graph-comparison`);
}
