import { request } from "./client";

/** 1 covered, 0.5 partly covered, 0 missed. */
export type PointScore = 0 | 0.5 | 1;
export type StepJudgement = "sesuai" | "wajar" | "tidak_perlu" | "keliru";
export type PointKind = "inti" | "pendukung";

/** Recall over the answer key's points; lenient counts a partly covered point as half. */
export interface Recall {
  points: number;
  covered: number;
  partial: number;
  missed: number;
  recall_lenient: number;
  recall_strict: number;
}

/** Recall over the key's points, precision over the plan's steps, and their F1. */
export interface Scores extends Recall {
  steps: number;
  correct_steps: number;
  false_positives: number;
  precision: number;
  f1_lenient: number;
  f1_strict: number;
}

export interface LayerRecall extends Recall {
  layer: string;
}

export interface ReportPoint {
  id: string;
  layer: string;
  kind: PointKind;
  text: string;
  evidence: string;
  score: PointScore;
  plan_steps: string[];
  note: string;
}

export interface ReportStep {
  step: string;
  judgement: StepJudgement;
  points: string[];
  note: string;
}

export interface ReportScenario {
  id: string;
  process: string;
  commit: string;
  plan: { id: string; version: number; steps: number };
  scores: Scores;
  core: Recall;
  points: ReportPoint[];
  steps: ReportStep[];
}

export interface EvalReport {
  id: string;
  title: string;
  description: string;
  date: string;
  implementation_repo: string;
  implementor: string;
  judge: string;
  point_rule: string;
  scores: Scores;
  core: Recall;
  layers: LayerRecall[];
  scenarios: ReportScenario[];
  findings: { title: string; body: string }[];
  threats: string[];
}

export interface EvalReportSummary {
  id: string;
  title: string;
  description: string;
  date: string;
  scores: Scores | null;
  /** Why the report cannot be read, when it cannot. */
  problem: string | null;
}

const enc = encodeURIComponent;

/** E3 evaluations kept for this project under eval/ground_truth/<project folder>/. */
export async function listEvalReports(projectId: string): Promise<EvalReportSummary[]> {
  return (await request<{ items: EvalReportSummary[] }>(`/projects/${enc(projectId)}/eval-reports`)).items;
}

/** One evaluation, scored by the backend from its files on every call. */
export function getEvalReport(projectId: string, reportId: string): Promise<EvalReport> {
  return request<EvalReport>(`/projects/${enc(projectId)}/eval-reports/${enc(reportId)}`);
}

/** One evaluated plan version: which evaluation and scenario judged it, and the scores. */
export interface EvalReference {
  report_id: string;
  report_title: string;
  scenario_id: string;
  scenario_process: string;
  plan_id: string;
  plan_version: number;
  /** null when the evaluated plan is no longer stored. */
  process_id: string | null;
  scores: Scores;
}

/** Every plan version of the project that an evaluation judged. */
export async function listEvalReferences(projectId: string): Promise<EvalReference[]> {
  return (await request<{ items: EvalReference[] }>(`/projects/${enc(projectId)}/eval-references`)).items;
}
