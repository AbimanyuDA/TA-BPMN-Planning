# API contract

Base path `/api/v1`. JSON in and out. Times are ISO 8601 in UTC.
`frontend/src/lib/api/types.ts` mirrors these shapes; change both in the same commit.

## Errors

Every error response has the same body:

```json
{ "error": { "code": "PROJECT_NOT_FOUND", "message": "Project 4f… does not exist. …", "details": {} } }
```

`message` is written for the person using the app: what went wrong, where, and what to do next.
`code` is stable and safe to branch on. Codes used so far:

| Status | Code | When |
|---|---|---|
| 403 | `HOST_NOT_ALLOWED` | `Host` header is not 127.0.0.1, localhost or ::1 (blocks DNS rebinding) |
| 403 | `ORIGIN_NOT_ALLOWED` | a write, or any folder listing, sent from an origin not in `CORS_ORIGINS` |
| 403 | `LOCAL_ONLY` | folder browser called from another machine |
| 403 | `FOLDER_NOT_READABLE` | folder browser cannot list a folder |
| 404 | `NOT_FOUND` | unknown route |
| 404 | `PROJECT_NOT_FOUND` | project id does not exist |
| 404 | `FOLDER_NOT_FOUND` | folder browser path does not exist |
| 409 | `PROJECT_EXISTS` | folder already registered; `details.project_id` names the existing project |
| 422 | `INVALID_INPUT` | body failed validation; `details.fields` is `[{ field, message }]`, e.g. `body.name` |
| 422 | `PATH_NOT_ABSOLUTE`, `FOLDER_NOT_FOUND`, `NOT_A_FOLDER`, `FOLDER_NOT_READABLE`, `PATH_NOT_USABLE` | project `root_path` problems (`PATH_NOT_USABLE`: the OS refused it, e.g. name too long) |
| 503 | `NEO4J_UNAVAILABLE`, `NEO4J_AUTH_FAILED` | graph database down or credentials wrong |
| 500 | `INTERNAL_ERROR` | anything unexpected; details stay in the server log |

## Health

`GET /health` → `200`, even when Neo4j is down, so the UI can say what is wrong.

```json
{ "status": "ok", "neo4j": "up" }
{ "status": "degraded", "neo4j": "down" }
{ "status": "degraded", "neo4j": "auth_failed" }
```

## Projects

```ts
Project = {
  id: string, name: string, root_path: string,
  layer_rules: { glob: string, layer: Layer }[],
  created_at: string, updated_at: string
}
Layer = "ui" | "style" | "api" | "usecase" | "db" | "state" | "test" | "docs" | "config"
```

| Method | Path | Body | Success |
|---|---|---|---|
| GET | `/projects` | | `200 { items: Project[] }`, newest first |
| POST | `/projects` | `{ name, root_path, layer_rules? }` | `201 Project` |
| GET | `/projects/{id}` | | `200 Project` |
| PATCH | `/projects/{id}` | `{ name?, layer_rules? }`, at least one | `200 Project` |
| DELETE | `/projects/{id}` | | `204`; the folder on disk is not touched |

Rules: `name` is 1–80 characters after trimming. `root_path` must be absolute, exist, be a folder and
be readable; it is stored normalised and resolved (symlinks followed) and cannot be changed later. One
project per folder, also when two paths differ only in letter case on a case-insensitive disk. A
`glob` is relative to the project root and may not contain `..`. Unknown fields are rejected.

## Folder browser

`GET /fs/directories?path=<absolute path>` — loopback clients only. Without `path`, lists the home
folder.

```ts
{
  path: string, parent: string | null,
  entries: { name: string, path: string, markers: string[] }[],
  shortcuts: { name: string, path: string }[],
  truncated: boolean
}
```

`entries` are visible child folders, sorted case-insensitively, at most 2,000. `markers` lists which of
`.git`, `package.json`, `go.mod`, `pyproject.toml`, `composer.json`, `pom.xml`, `Cargo.toml` the
folder contains. `shortcuts` are Home plus Desktop, Documents and Downloads when they exist.

`GET /fs/bpmn-files?path=<absolute path>` — loopback clients only. The `.bpmn` files in a folder that
is about to become a project, as `200 { items: BpmnFile[] }` (see Processes). The folder is checked
the way `POST /projects` checks it, with the same error codes (`FOLDER_NOT_FOUND`, `NOT_A_FOLDER`,
`FOLDER_TOO_BROAD`, ...), so the home folder or a disk root is never walked. The new project form
uses it to list the processes it will register with the project.

## Processes

A process is one BPMN process (one pool) that the project implements. When it is registered, its BPMN
becomes the **baseline**. Edits are saved as a single **draft**. Diffs always compare against the
baseline.

```ts
Process = {
  id: string, project_id: string, bpmn_process_id: string, name: string,
  source_path: string | null,          // file in the repo, or the uploaded file's name
  created_at: string,
  baseline: ProcessVersion, draft: ProcessVersion | null
}
ProcessVersion = { id, kind: "baseline" | "draft", xml_hash, created_at, updated_at }
BpmnFile = { path: string, processes: { id, name, level: 0..3 | null }[], error: string | null }
// level: what the process gets when registered, read from its folder, file name or id
```

| Method | Path | Body | Success |
|---|---|---|---|
| GET | `/projects/{id}/bpmn-files` | | `200 { items: BpmnFile[] }` — `.bpmn` files under the project, dependency/build folders skipped |
| GET | `/projects/{id}/processes` | | `200 { items: Process[] }` |
| POST | `/projects/{id}/processes` | `{ source_path, bpmn_process_id, name? }` or `{ xml, file_name?, bpmn_process_id, name? }` | `201 Process` |
| GET | `/processes/{id}` | | `200 Process` |
| DELETE | `/processes/{id}` | | `204` |
| GET | `/processes/{id}/xml?version=baseline\|draft` | | `200 { xml }` |
| GET | `/processes/{id}/graph?version=…` | | `200 { activity_graph, gateway_rules, warnings }` |
| PUT | `/processes/{id}/draft` | `{ xml }` | `200 Process` |
| DELETE | `/processes/{id}/draft` | | `200 Process` (draft removed) |
| POST | `/processes/{id}/diff` | `{ to_xml, confirmed?: {old: new}, rejected?: [old, new][], stack_handling?: "full" \| "generic" }` | `200 DiffResult`; nothing is stored. `stack_handling` overrides the setting for this diff only (the ablation) |
| POST | `/processes/{id}/stacks` | `{ xml }` | `200 { handling, stacks, taus, counts }`: the invisible non-prime tasks (τ) of the given XML, each with its gateways, flows, branches per block and obligations |

Errors: `PROCESS_EXISTS` (409, `details.process_id`), `PROCESS_NOT_IN_FILE` (422, `details.available`),
`PATH_OUTSIDE_PROJECT`, `FILE_NOT_FOUND`, `FILE_NOT_READABLE`, and the BPMN codes `BPMN_INVALID_XML`,
`BPMN_NOT_BPMN`, `BPMN_DTD_NOT_ALLOWED` and `BPMN_TOO_LARGE` (all 422). `PROCESS_NOT_FOUND` and
`VERSION_NOT_FOUND` are 404.

### Diff result

```ts
DiffResult = {
  matching: {
    pairs: { old_key, new_key, method: "confirmed" | "id" | "name" | "semantic", score }[],
    ambiguous: { old_key, new_key, old_name, new_name, score }[],   // a person decides
    unmatched_old: string[], unmatched_new: string[], warnings: string[]
  },
  changes: Change[],          // composites first, then node, actor, relation, data
  relations: GatewayRule[],   // rule base applied to the new version
  warnings: string[]
}
Change = {
  id, type, category: "composite" | "node" | "actor" | "relation" | "data",
  summary: string, old_key, new_key, details: object,
  needs_human: boolean,
  parts: string[],            // composite: atomic change ids it explains
  covered_by: string | null,  // atomic: the composite that explains it
  checklist: { id, layer: "ui"|"style"|"api"|"usecase"|"db"|"state"|"test", text }[]
}
GatewayRule = {
  element_id, element_type, category: "structural" | "stack" | "review",
  rule_id: "R1".."R10" | null, rule_name, paired_with, change_pattern: "skip" | "redo" | null,
  stack: string | null, needs_human_review: boolean, rationale, citation
}
```

Keys are BPMN element ids. Invisible tasks have keys of the form `tau:<gateway>>` + `<gateway>` (for
example `tau:GW-A>GW-B`), or `tau:<gateway>` for a gateway that both joins and splits.

## Code index and search

Indexing runs as a background job. Each run writes a new snapshot of the project's code and
replaces the previous snapshot only when it completes, so a failed or stopped run leaves the last
index in use.

```ts
Job = {
  id, kind: "index", project_id,
  status: "queued" | "running" | "done" | "failed" | "cancelled",
  stage: "queued" | "scanning" | "parsing" | "linking" | "embedding" | "saving" | "done" | ...,
  progress: number,            // 0..1 over the whole job
  message: string, created_at, finished_at | null, error | null,
  result: { snapshot_id, stats } // when done
}
Snapshot = { id, project_id, status: "ready", created_at, finished_at, embedding_model, stats: IndexStats }
IndexStats = {
  files, symbols, chunks, reused_vectors,
  by_layer: { [layer]: number }, by_language: { [language]: number }, by_parse_mode: { AST, TEXT },
  skipped: { [reason]: number },   // e.g. secret, gitignored, binary, too large
  truncated: boolean,
  redacted_secrets: number,        // credential values replaced before anything was stored
  warnings: string[],              // e.g. truncation, files that fell back to plain text
  links: { routes, requests, tables, table_uses, style_uses, trace_mentions, imports, calls }
}
SearchHit = {
  chunk_id, symbol_id, path, symbol, kind, layer, start_line, end_line,
  snippet: string,                 // first 30 lines of the chunk
  score: number,                   // reciprocal rank fusion, k = 60
  fulltext_rank: number | null, vector_rank: number | null
}
```

| Method | Path | Success |
|---|---|---|
| POST | `/projects/{id}/index` | `202 Job`; `409 CONFLICT` with `details.job_id` if one is already running |
| GET | `/projects/{id}/index` | `200 { snapshot: Snapshot \| null, job: Job \| null }` (latest job) |
| GET | `/projects/{id}/search?q=&layer=&k=` | `200 { hits: SearchHit[], warnings: string[] }`; `409 INDEX_MISSING` before the first index |
| GET | `/jobs/{id}` | `200 Job`; `404 JOB_NOT_FOUND` (jobs are kept in memory until restart) |
| GET | `/jobs/{id}/events` | `text/event-stream`, one `data: Job` per change until the job ends |
| POST | `/jobs/{id}/cancel` | `202`; the job stops at its next progress report |

An index run fails, keeping the previous snapshot, with `ROOT_MISSING` when the folder is gone and
`NOTHING_TO_INDEX` when it yields no files. Deleting a project stops its jobs and deletes its index.

## Baseline mapping

Links between the baseline's tasks and the code that implements them, per layer (`ui`, `style`,
`api`, `usecase`, `db`, `state`, `test`). A link names its target by a reference that survives
re-indexing; it is resolved against the current snapshot on every read.

```ts
Target = { kind: "symbol", ref: "path/to/file.go::Name" }
       | { kind: "route", ref: "POST /orders/{}/submit" }   // normalised like the index does
       | { kind: "table", ref: "orders" } | { kind: "file", ref: "path/to/file" }
TraceLink = {
  id, activity_id, layer, target: Target,
  status: "suggested" | "confirmed" | "rejected",
  source: "manual" | "agent" | "trace" | "import",
  confidence: number | null, reason: string,
  location: { path, start_line, end_line, symbol, layer } | null,
  stale: boolean,                  // indexed, but the target is no longer there
  updated_at
}
Exemption = { status: "suggested" | "confirmed", source, reason, updated_at }   // "not applicable"
Mapping = {
  process_id, snapshot_id | null, indexed_at | null,
  activities: [{ id, name, type, lane, decided, layers: [{ layer, state, links: TraceLink[], exemption }] }],
  orphans: TraceLink[],            // links to tasks the baseline no longer has
  summary: { activities, decided, total, suggested, stale },
  job: Job | null,                 // the latest suggestion job
  model: string | null             // the model that checks suggestions, null when none is set up
}
```

`state` per layer is `confirmed` (a confirmed link), `not_applicable` (a confirmed exemption),
`suggested` (only suggestions) or `missing`.

| Method | Path | Success |
|---|---|---|
| GET | `/processes/{id}/mapping` | `200 Mapping` |
| POST | `/processes/{id}/mapping/links` | `201 TraceLink` (confirmed, manual); `404 ACTIVITY_NOT_FOUND`, `422 TARGET_NOT_FOUND`, `409 INDEX_MISSING` |
| PATCH | `/processes/{id}/mapping/links/{link_id}` | `200 TraceLink`; body `{ status?, target?, reason? }`; a new target makes the link manual; `409 LINK_EXISTS` |
| DELETE | `/processes/{id}/mapping/links/{link_id}` | `204` |
| POST | `/processes/{id}/mapping/not-applicable` | `201`; body `{ activity_id, layer, reason }` |
| DELETE | `/processes/{id}/mapping/not-applicable/{activity_id}/{layer}` | `204`; `404 EXEMPTION_NOT_FOUND` |
| POST | `/processes/{id}/mapping/suggest` | `202 Job` (kind `mapping:{process_id}`); body `{ activity_ids: string[] \| null }` |
| GET | `/processes/{id}/mapping/export` | `200` the mapping file (`format: "bpmn-change-planner/mapping"`, `version: 1`) |
| POST | `/processes/{id}/mapping/import` | `200 { links, exemptions, skipped_activities }`; `422 LAYER_NOT_MAPPED` |
| GET | `/projects/{id}/targets?q=&layer=&limit=` | `200 { items: [{ target, layer, location }] }` from the current index |

A suggestion job never touches a confirmed, rejected or hand-made link, and a rejected suggestion
does not come back. Its result is
`{ tasks, mapped, suggested_links, suggested_exemptions, candidates, invalid_picks, checked_by_model, model, prompt, usage: { calls, input_tokens, output_tokens }, failures }`.

## Language models

Models are configured per role in `.env` as `provider:model` (`MODEL_FAST`, `MODEL_PLANNER`,
`MODEL_REVIEWER`); keys are read from `.env` only and never returned.

| Method | Path | Success |
|---|---|---|
| GET | `/llm/status` | `200 { roles: [{ role, setting, model, provider, ready, problem }] }` |
| POST | `/llm/check` | `200 { roles: [{ role, model, ok, message }] }`, one tiny call per distinct model |

## Change plans

A plan is made for the process's saved draft, as a background job. It is immutable; every run
makes a new version, and so does every revision (see below).

```ts
PlanRequest = {
  confirmed: { [old_key]: new_key },     // the match decisions from the changes panel
  rejected: [old_key, new_key][],
  gateway_notes: { [gateway_id]: string } // how unclear gateways should behave
}
Plan = {
  id, process_id, version, status: "complete" | "partial", snapshot_id, language, summary,
  changes: [{ id, type, summary, needs_human }],
  steps: [{
    id, change_ids, layer, action: "CREATE" | "MODIFY" | "DELETE",
    target: { path, symbol | null }, title, description, rationale,
    evidence: [{ id, path, start_line, end_line, quote, kind, symbol, layer }],
    code_sketch: { language, content } | null,
    depends_on, acceptance_criteria, confidence, trust, checklist_items
  }],
  checklist_coverage: [{ change_id, item_id, layer, text, status, step_ids, reason }],
  review: { findings: [{ severity, message, step_ids, layer }], passed_checks },
  validation: { dropped: [{ what, reason, detail }], notes },   // what the validator removed
  assumptions, open_questions, risks, user_constraints,
  run: { models, prompt_version, input_tokens, output_tokens, calls, latency_ms, trace },
  created_at,
  parent_version: number | null,       // the version a revision was made from
  request: PlanRequest | null,         // the decisions the plan was made with
  constraints: string[],               // the user's revision constraints so far
  revision: { message, constraint, layers } | null
}
```

| Method | Path | Success |
|---|---|---|
| POST | `/processes/{id}/plans` | `202 Job` (kind `plan:{process_id}`); `409 NO_DRAFT`, `409 NO_CHANGES`, `409 INDEX_MISSING`, `409 PLAN_BLOCKED` with `details.blockers: [{ kind, id, message }]`, `503 LLM_NOT_CONFIGURED` |
| GET | `/processes/{id}/plans` | `200 { items: [{ id, version, parent_version, status, created_at, steps, changes, missing }], job }` |
| GET | `/plans/{id}` | `200 Plan`; `404 PLAN_NOT_FOUND` |
| GET | `/plans/{id}/bpmn` | `200 { before, after }`: the baseline and draft XML the plan was made from, kept when the plan was saved. A plan saved before they were kept gets the process's current baseline or draft while its hash still matches, otherwise `null`; `404 PLAN_NOT_FOUND` |
| GET | `/plans/{id}/markdown` | `200 text/markdown`, the plan rendered from its JSON |

### Revision thread

A message about a plan is either a question, answered from the plan, or a request for a change,
which makes the next version. Either way it runs as a job of kind `plan:{process_id}`, so it never
overlaps a plan being made. The thread belongs to the process and spans all its versions.

```ts
PlanMessage = {
  id, process_id, plan_id, plan_version,   // the version the message was about
  role: "user" | "assistant", content, created_at,
  intent: "question" | "revise" | null,
  status: "ok" | "failed",                 // a failed reply holds the error as its content
  step_ids: string[],                      // steps of plan_id an answer relies on
  created_plan_id, created_version,        // the version a revise made
  delta: { added, removed, changed } | null
}
PlanComparison = {
  from_plan_id, from_version, to_plan_id, to_version,
  added: Step[], removed: Step[],
  changed: [{ before: Step, after: Step, fields: string[] }],
  unchanged: number, constraints_added: string[]
}
```

Steps are compared by layer, action, path and symbol, since ids are numbered again in every
version.

| Method | Path | Success |
|---|---|---|
| POST | `/plans/{id}/messages` | body `{ content }` (1 to 2000 characters): `202 { message: PlanMessage, job: Job }`; `404 PLAN_NOT_FOUND`, `409 JOB_ALREADY_RUNNING`, `503 LLM_NOT_CONFIGURED`. The job fails with `DRAFT_CHANGED` when a revise is asked after the draft changed. Job result: `{ message_id, intent, plan_id, version }` (plan fields null for a question) |
| GET | `/plans/{id}/messages` | `200 { items: PlanMessage[], job }`, oldest first |
| GET | `/plans/{id}/compare/{other_id}` | `200 PlanComparison` from `id` to `other_id`; `409 PLAN_MISMATCH` for plans of different processes |
