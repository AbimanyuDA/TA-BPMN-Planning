import { request } from "./client";

export type StackMode = "full" | "generic";
export type StackIteration = "v5" | "v4" | "v3" | "v2" | "v1";
/** held_out: scenarios locked before the iteration was frozen and never used to revise it.
 * extra: a later test of the frozen iteration on new activities, reported on its own. */
export type IterationPart = "all" | "held_out" | "extra" | "development";

/** True positives, false positives and false negatives; a rate with nothing to measure is null. */
export interface Prf {
  tp: number;
  fp: number;
  fn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
}

export interface StackChange {
  type: string;
  gateway: string;
  /** The kind of stack at that gateway in the case study. */
  stack: string | null;
  from_kind: string | null;
  to_kind: string | null;
}

export interface CaseScenario {
  id: string;
  title: string;
  changes: StackChange[];
  taus: number;
  in_e3s: boolean;
}

export interface CaseStudy {
  process: string;
  taus_by_kind: Record<string, number>;
  scenarios: CaseScenario[];
}

export type E1sLevel = "tau" | "label" | "partner";
export const E1S_LEVELS: E1sLevel[] = ["tau", "label", "partner"];

export interface E1s {
  models: number;
  taus: number;
  levels: Record<StackMode, Record<E1sLevel, Prf>>;
  per_stack: Record<StackMode, Record<string, Prf>>;
}

export interface E2sScenario {
  id: string;
  expected: number;
  full_found: number;
  full_correct: number;
  generic_found: number;
  generic_reports: Record<string, number>;
}

export interface E2s {
  summary: Record<StackMode, Prf>;
  per_type: Record<StackMode, Record<string, Prf>>;
  per_stack: Record<StackMode, Record<string, Prf>>;
  scenarios: E2sScenario[];
}

/** Mean and standard deviation of a ratio from 0 to 1, over n plans. */
export interface Stat {
  mean: number | null;
  sd: number | null;
  n: number;
}

export interface MetricCompare {
  metric: string;
  full: Stat;
  generic: Stat;
  /** Mann-Whitney U, two-sided. */
  p: number | null;
}

export interface LayerCompare {
  layer: string;
  points: number;
  full: Stat;
  generic: Stat;
}

export interface RunScore {
  run: string;
  mode: StackMode;
  attempt: number;
  recall: number | null;
  recall_strict: number | null;
  precision: number | null;
  f1: number | null;
  recall_stack: number | null;
  recall_core: number | null;
  steps: number;
  verdicts: Record<string, number>;
}

export interface ScenarioQuality {
  id: string;
  title: string;
  stack: string | null;
  task: string;
  points: number;
  stack_points: number;
  core_points: number;
  metrics: MetricCompare[];
  runs: RunScore[];
}

export interface IterationQuality {
  id: StackIteration;
  part: IterationPart;
  judge: string;
  plans_per_mode: Partial<Record<StackMode, number>>;
  metrics: MetricCompare[];
  layers: LayerCompare[];
  scenarios: ScenarioQuality[];
}

export interface StackReport {
  case: CaseStudy;
  e1s: E1s;
  e2s: E2s;
  e3s: { iterations: IterationQuality[] };
}

export interface RunPoint {
  id: string;
  layer: string;
  kind: string;
  stack: boolean;
  text: string;
  evidence: string;
  /** 1 covered, 0.5 partly, 0 missed. */
  score: number;
  steps: string[];
  reason: string;
}

export interface RunStep {
  id: string;
  layer: string;
  title: string;
  verdict: string;
  points: string[];
  reason: string;
}

export interface RunDetail {
  iteration: StackIteration;
  scenario: string;
  run: string;
  judge: string;
  points: RunPoint[];
  steps: RunStep[];
}

const enc = encodeURIComponent;

/** E1-S, E2-S and E3-S for this project's stack case study; 404 when it has none. */
export function getStackReport(projectId: string): Promise<StackReport> {
  return request<StackReport>(`/projects/${enc(projectId)}/stack-eval`);
}

/** One judged E3-S plan, with the judge's reason for every key point and step. */
export function getStackRun(projectId: string, iteration: StackIteration, scenario: string, run: string): Promise<RunDetail> {
  return request<RunDetail>(`/projects/${enc(projectId)}/stack-eval/runs/${iteration}/${enc(scenario)}/${enc(run)}`);
}
