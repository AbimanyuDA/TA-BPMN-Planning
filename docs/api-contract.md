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
