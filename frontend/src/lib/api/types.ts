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

export interface BpmnFile {
  path: string;
  processes: { id: string; name: string }[];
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
  method: "confirmed" | "id" | "name" | "semantic";
  score: number | null;
}

export interface AmbiguousPair {
  old_key: string;
  new_key: string;
  old_name: string;
  new_name: string;
  score: number;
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
