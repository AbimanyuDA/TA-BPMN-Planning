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
BpmnFile = { path: string, processes: { id, name }[], error: string | null }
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
| POST | `/processes/{id}/diff` | `{ to_xml, confirmed?: {old: new}, rejected?: [old, new][] }` | `200 DiffResult`; nothing is stored |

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

Deleting a project also deletes its index.
