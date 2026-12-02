// Shapes from docs/api-contract.md. Keep both in sync.

export const LAYERS = [
  "ui",
  "style",
  "api",
  "usecase",
  "db",
  "state",
  "test",
  "docs",
  "config",
] as const;
export type Layer = (typeof LAYERS)[number];

export interface LayerRule {
  glob: string;
  layer: Layer;
}

export interface Project {
  id: string;
  name: string;
  root_path: string;
  layer_rules: LayerRule[];
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  root_path: string;
  layer_rules?: LayerRule[];
}

export interface ProjectUpdate {
  name?: string;
  layer_rules?: LayerRule[];
}

export interface DirectoryEntry {
  name: string;
  path: string;
  markers: string[];
}

export interface DirectoryListing {
  path: string;
  parent: string | null;
  entries: DirectoryEntry[];
  shortcuts: { name: string; path: string }[];
  truncated: boolean;
}

export interface Health {
  status: "ok" | "degraded";
  neo4j: "up" | "down" | "auth_failed";
}

// Processes and diffs (M2)

export type VersionKind = "baseline" | "draft";

export interface BpmnProcessInfo {
  id: string;
  name: string;
  /** The level the process gets when registered, read from its folder, file name or id. */
  level: number | null;
}

export interface BpmnFile {
  path: string;
  processes: BpmnProcessInfo[];
  error: string | null;
}

export interface ProcessVersion {
  id: string;
  kind: VersionKind;
  xml_hash: string;
  created_at: string;
  updated_at: string;
}

export interface Process {
  id: string;
  project_id: string;
  bpmn_process_id: string;
  name: string;
  source_path: string | null;
  created_at: string;
  baseline: ProcessVersion;
  draft: ProcessVersion | null;
  level: number | null; // 0 landscape … 3 action
}

export interface CallLink {
  from_process: string;
  element_id: string;
  element_name: string;
  called_element: string;
  to_process: string | null; // null: no registered process defines it yet
}

export interface ProcessMap {
  processes: Process[];
  links: CallLink[];
}

export interface ProcessCreate {
  source_path?: string;
  xml?: string;
  file_name?: string;
  bpmn_process_id: string;
  name?: string;
}

export type ChecklistLayer = "ui" | "style" | "api" | "usecase" | "db" | "state" | "test";

export interface ChecklistItem {
  id: string;
  layer: ChecklistLayer;
  text: string;
}

export type ChangeCategory = "node" | "relation" | "data" | "actor" | "composite";

/** A BPMN change as a plan keeps it; `details` holds only what is needed to draw a decision. */
export interface PlanBpmn {
  before: string | null;
  after: string | null;
}

export interface PlanChange {
  id: string;
  type: string;
  summary: string;
  needs_human: boolean;
  /** BPMN ids of the element before and after; missing for plans made before they were kept. */
  old_key?: string | null;
  new_key?: string | null;
  details?: Record<string, unknown>;
}

export interface Change {
  id: string;
  type: string;
  category: ChangeCategory;
  summary: string;
  old_key: string | null;
  new_key: string | null;
  details: Record<string, unknown>;
  needs_human: boolean;
  parts: string[];
  covered_by: string | null;
  checklist: ChecklistItem[];
}

export interface MatchPair {
  old_key: string;
  new_key: string;
  method: "confirmed" | "id" | "name" | "semantic" | "structure";
  score: number | null;
}

export interface AmbiguousPair {
  old_key: string;
  new_key: string;
  old_name: string;
  new_name: string;
  score: number;
  basis: "name" | "place";
}

export interface GatewayRule {
  element_id: string;
  element_type: string;
  category: "structural" | "stack" | "review";
  rule_id: string | null;
  rule_name: string;
  paired_with: string | null;
  change_pattern: "skip" | "redo" | null;
  stack: string | null;
  needs_human_review: boolean;
  rationale: string;
  citation: string;
}

export interface DiffResult {
  matching: {
    pairs: MatchPair[];
    ambiguous: AmbiguousPair[];
    unmatched_old: string[];
    unmatched_new: string[];
    warnings: string[];
  };
  changes: Change[];
  relations: GatewayRule[];
  warnings: string[];
}

export interface DiffRequest {
  to_xml: string;
  confirmed: Record<string, string>;
  rejected: [string, string][];
  /** Overrides STACK_HANDLING for this diff only: "generic" is the ablation without τ handling. */
  stack_handling?: "full" | "generic";
}

// Code index and search (M3)

export type JobStatus = "queued" | "running" | "done" | "failed" | "cancelled";

export interface Job {
  id: string;
  kind: string;
  project_id: string;
  status: JobStatus;
  stage: string;
  progress: number;
  message: string;
  created_at: string;
  finished_at: string | null;
  error: string | null;
  result: Record<string, unknown>;
}

export interface IndexStats {
  files: number;
  symbols: number;
  chunks: number;
  reused_vectors: number;
  by_layer: Partial<Record<Layer, number>>;
  by_language: Record<string, number>;
  by_parse_mode: Record<string, number>;
  skipped: Record<string, number>;
  truncated: boolean;
  redacted_secrets?: number;
  warnings?: string[];
  links: Record<string, number>;
}

export interface Snapshot {
  id: string;
  project_id: string;
  status: string;
  created_at: string;
  finished_at: string | null;
  embedding_model: string;
  stats: IndexStats;
}

export interface IndexStatus {
  snapshot: Snapshot | null;
  job: Job | null;
}

export interface SearchHit {
  chunk_id: string;
  symbol_id: string;
  path: string;
  symbol: string;
  kind: string;
  layer: Layer;
  start_line: number;
  end_line: number;
  snippet: string;
  score: number;
  fulltext_rank: number | null;
  vector_rank: number | null;
}

export interface SearchResponse {
  hits: SearchHit[];
  warnings: string[];
}

// --- baseline mapping -----------------------------------------------------------------------

/** The layers mapped per task, in display order. */
export const MAPPED_LAYERS = ["ui", "style", "api", "usecase", "db", "state", "test"] as const;
export type MappedLayer = (typeof MAPPED_LAYERS)[number];

export type TargetKind = "symbol" | "route" | "table" | "file";
export type LinkStatus = "suggested" | "confirmed" | "rejected";
export type LinkSource = "manual" | "agent" | "trace" | "import";
export type LayerState = "confirmed" | "not_applicable" | "suggested" | "missing";

export interface Target {
  kind: TargetKind;
  ref: string;
}

export interface CodeLocation {
  path: string;
  start_line: number;
  end_line: number;
  symbol: string | null;
  layer: string | null;
}

export interface TraceLink {
  id: string;
  activity_id: string;
  layer: MappedLayer;
  target: Target;
  status: LinkStatus;
  source: LinkSource;
  confidence: number | null;
  reason: string;
  location: CodeLocation | null;
  stale: boolean;
  updated_at: string;
}

export interface Exemption {
  status: "suggested" | "confirmed";
  source: LinkSource;
  reason: string;
  updated_at: string;
}

export interface LayerMapping {
  layer: MappedLayer;
  state: LayerState;
  links: TraceLink[];
  exemption: Exemption | null;
}

export interface MappedActivity {
  id: string;
  name: string;
  type: string;
  lane: string | null;
  layers: LayerMapping[];
  decided: number;
}

export interface MappingSummary {
  activities: number;
  decided: number;
  total: number;
  suggested: number;
  stale: number;
}

export interface Mapping {
  process_id: string;
  snapshot_id: string | null;
  indexed_at: string | null;
  activities: MappedActivity[];
  orphans: TraceLink[];
  summary: MappingSummary;
  job: Job | null;
  model: string | null;
}

export interface LinkCreate {
  activity_id: string;
  layer: MappedLayer;
  target: Target;
  reason?: string;
}

export interface LinkUpdate {
  status?: LinkStatus;
  target?: Target;
  reason?: string;
}

export interface TargetOption {
  target: Target;
  layer: string;
  location: CodeLocation;
}

export interface ImportResult {
  links: number;
  exemptions: number;
  skipped_activities: string[];
}

export interface MapperResult {
  tasks: number;
  mapped: number;
  suggested_links: number;
  suggested_exemptions: number;
  invalid_picks: number;
  checked_by_model: boolean;
  model: string | null;
  usage: { calls: number; input_tokens: number; output_tokens: number };
  failures: { activity_id: string; error: string }[];
}

export interface LlmRole {
  role: "fast" | "planner" | "reviewer";
  setting: string;
  model: string;
  provider: string;
  ready: boolean;
  problem: string | null;
}

export interface LlmCheck {
  roles: { role: string; model: string; ok: boolean; message: string }[];
}

// --- change plans ---------------------------------------------------------------------------

export const PLAN_LAYER_ORDER = ["db", "state", "usecase", "api", "ui", "style", "test"] as const;
export type PlanLayer = (typeof PLAN_LAYER_ORDER)[number];
export type PlanAction = "CREATE" | "MODIFY" | "DELETE";
export type Trust = "confirmed_baseline" | "suggested" | "inferred";
export type CoverageStatus = "addressed" | "not_applicable" | "missing";
export type Severity = "high" | "medium" | "low";

export interface PlanEvidence {
  id: string;
  path: string;
  start_line: number;
  end_line: number;
  quote: string;
  kind: "baseline" | "suggested" | "graph" | "search" | "exemplar";
  symbol: string | null;
  layer: string | null;
}

export interface PlanStep {
  id: string;
  change_ids: string[];
  layer: PlanLayer;
  action: PlanAction;
  target: { path: string; symbol: string | null };
  title: string;
  description: string;
  rationale: string;
  evidence: PlanEvidence[];
  code_sketch: { language: string; content: string } | null;
  depends_on: string[];
  acceptance_criteria: string[];
  confidence: number;
  trust: Trust;
  checklist_items: string[];
}

export interface PlanCoverage {
  change_id: string;
  item_id: string;
  layer: PlanLayer;
  text: string;
  status: CoverageStatus;
  step_ids: string[];
  reason: string | null;
}

export interface PlanFinding {
  severity: Severity;
  message: string;
  step_ids: string[];
  layer: PlanLayer | null;
}

export interface PlanTraceEntry {
  node: string;
  summary: string;
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  thinking_tokens?: number; // part of output_tokens; absent on plans made before it was counted
  calls: number;
}

export interface Plan {
  id: string;
  process_id: string;
  version: number;
  parent_version: number | null;
  status: "complete" | "partial";
  snapshot_id: string;
  language: string;
  summary: string;
  changes: PlanChange[];
  assumptions: string[];
  open_questions: string[];
  /** Stated without a model: where a call activity's code is planned, or that it is only a design. */
  notices?: PlanNotice[];
  risks: string[];
  user_constraints: string[];
  steps: PlanStep[];
  checklist_coverage: PlanCoverage[];
  review: { findings: PlanFinding[]; passed_checks: string[] };
  validation: { dropped: { what: string; reason: string; detail: string }[]; notes: string[] };
  run: {
    models: Record<string, string>;
    prompt_version: string;
    input_tokens: number;
    output_tokens: number;
    thinking_tokens?: number;
    calls: number;
    latency_ms: number;
    trace: PlanTraceEntry[];
  };
  created_at: string;
  request: PlanRequest | null;
  /** The user's revision constraints so far, the newest last. */
  constraints: string[];
  revision: { message: string; constraint: string; layers: PlanLayer[] } | null;
}

export interface PlanListItem {
  id: string;
  version: number;
  parent_version: number | null;
  status: "complete" | "partial";
  created_at: string;
  steps: number;
  changes: number;
  missing: number;
}


export interface PlanRequest {
  confirmed: Record<string, string>;
  rejected: [string, string][];
  /** How an unclear gateway should behave, when someone said so; left out, the plan notes it. */
  gateway_notes?: Record<string, string>;
  force?: boolean; // make it again although nothing changed since the last plan
}

// --- revision thread ------------------------------------------------------------------------

export interface PlanMessage {
  id: string;
  process_id: string;
  /** The version the message was about. */
  plan_id: string;
  plan_version: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  intent: "question" | "revise" | null;
  status: "ok" | "failed";
  step_ids: string[];
  created_plan_id: string | null;
  created_version: number | null;
  delta: { added: number; removed: number; changed: number } | null;
}

export interface PlanThread {
  items: PlanMessage[];
  job: Job | null;
}

export interface ChangedStep {
  before: PlanStep;
  after: PlanStep;
  fields: string[];
}

export interface PlanComparison {
  from_plan_id: string;
  from_version: number;
  to_plan_id: string;
  to_version: number;
  added: PlanStep[];
  removed: PlanStep[];
  changed: ChangedStep[];
  unchanged: number;
  constraints_added: string[];
}

export type PlanNoticeKind =
  | "unclear_match"
  | "unclear_gateway"
  | "conflict"
  | "early_design"
  | "detailed_elsewhere"
  | "no_longer_called"
  | "not_called"
  | "outside_app";

export interface PlanNotice {
  kind: PlanNoticeKind;
  message: string;
  element: string | null;
  process_id: string | null;
}

export type ProjectPlanOutcome = "planned" | "reused" | "no_draft" | "no_changes" | "blocked" | "failed";

export interface ProjectPlanItem {
  process_id: string;
  process_name: string;
  bpmn_process_id: string;
  level: number | null;
  outcome: ProjectPlanOutcome;
  plan_id: string | null;
  version: number | null;
  steps: number;
  message: string | null;
}

export interface ProjectPlan {
  id: string;
  project_id: string;
  version: number;
  created_at: string;
  items: ProjectPlanItem[];
  notices: PlanNotice[];
}

export interface ProjectPlanListItem {
  id: string;
  version: number;
  created_at: string;
  planned: number;
  reused: number;
  skipped: number;
}

export interface PlanHistoryItem extends PlanListItem {
  process_id: string;
  process_name: string;
  level: number | null;
}

export interface IndexedFile {
  path: string;
  layer: string;
}

export interface FileTree {
  snapshot_id: string | null;
  files: IndexedFile[];
}

export interface FileText {
  path: string;
  layer: string;
  lines: [number, string][];
  truncated: boolean;
}
