# M1 — Foundation

Goal: a running app where a user can register a project folder and see it listed. Everything later
(BPMN, indexing, agents) plugs into what this milestone sets up: the repo layout, Neo4j, the error
format, the app shell and the design system in code.

Done when: `docker compose up -d neo4j`, backend and frontend start with the commands in the README,
a project can be created through the folder browser, renamed and deleted, and all checks pass.

## Versions (checked 2026-10-14)

| Backend | | Frontend | |
|---|---|---|---|
| Python | 3.12 (via uv) | Node | 22 |
| fastapi | 0.143 | vite | 8.3 |
| uvicorn | 0.54 | react / react-dom | 19.3 |
| neo4j (driver) | 6.4 | typescript | 6.0 — typescript-eslint does not support 7.x yet |
| pydantic / pydantic-settings | 2.14 / 2.15 | tailwindcss + @tailwindcss/vite | 4.3 |
| pytest / pytest-cov | 9.1 / 7.1 | react-router | 8.4 |
| ruff / mypy | 0.17 / 2.4 | @tanstack/react-query | 5.104 |
| Neo4j server | `neo4j:2026.09-community` | vitest / msw / @playwright/test | 5.0 / 3.0 / 1.64 |

## Repo layout after M1

```
backend/
  pyproject.toml
  app/
    main.py                 create_app(), lifespan opens/closes the Neo4j driver
    core/config.py          Settings from env
    core/errors.py          AppError + handlers -> {"error": {code, message, details}}
    core/local_only.py      dependency rejecting non-loopback clients
    graphstore/driver.py    driver factory, ping
    graphstore/schema.py    constraints, applied at startup (idempotent)
    graphstore/projects.py  ProjectRepository (all project Cypher)
    projects/models.py      Project, ProjectCreate, ProjectUpdate, LayerRule, Layer
    projects/service.py     path validation, create/list/get/update/delete
    fs/browser.py           list_directories(), project-root markers, shortcuts
    api/v1/{router,health,projects,fs}.py
  tests/                    unit (no Neo4j) + integration (neo4j-test container)
frontend/
  src/
    app/                    router, providers, AppLayout
    components/ui/          ported primitives from the lab design kit
    components/layout/      AppHeader, Sidebar, PageHeader, Breadcrumb, LogoMark
    features/projects/      pages + components for the projects feature
    features/fs/            FolderBrowserDialog
    lib/api/                client, errors, projects, fs, health
    lib/config.ts           APP_NAME, API base URL
    messages/en.ts          all UI text
    styles/global.css       Tailwind theme = tokens-petrol.css, nothing else
  e2e/                      Playwright
docker-compose.yml          neo4j (dev) + neo4j-test (profile "test", separate port and volume)
docs/api-contract.md
```

## Steps

Each step is test-first where there is logic to test, and ends with a commit.

1. **Tooling.** uv project with ruff/mypy/pytest config; `docker-compose.yml` with `neo4j` (7474/7687)
   and `neo4j-test` (7688, tmpfs, profile `test`); `.env.example`; README skeleton.
2. **Config, errors, health.** `Settings` (Neo4j URI/user/password, CORS origin, bind host). `AppError`
   subclasses: `NotFound`, `Conflict`, `InvalidInput`, `Forbidden`, `ServiceUnavailable`. Handlers for
   `AppError`, `RequestValidationError` (field paths in `details`) and unexpected exceptions (logged,
   generic message). `GET /api/v1/health` returns `{status, neo4j: "up"|"down"}` — 200 even when Neo4j
   is down so the UI can show a banner instead of failing.
3. **Graph store.** Driver created in lifespan; constraints `Project.id` unique and
   `Project.root_path` unique. Integration tests run against `neo4j-test` and wipe the database per test.
4. **Projects.** Rules:
   - `name` 1–80 chars, trimmed.
   - `root_path` absolute, resolved (symlinks followed once), must exist, be a directory and be readable.
     Same folder twice → 409 with the existing project's id in `details`.
   - `layer_rules`: list of `{glob, layer}`; layer ∈ ui, style, api, usecase, db, state, test, docs,
     config; glob non-empty, relative, no `..`.
   - `root_path` cannot be changed after creation (a different folder is a different project).
   - Delete removes only the tool's data, never the folder.
   - Endpoints: `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}`.
5. **Folder browser.** `GET /fs/directories?path=` (local clients only). Empty path → home. Returns
   the folder, its parent, child folders (hidden ones skipped, sorted case-insensitively), and for each
   child the project markers found (`.git`, `package.json`, `go.mod`, `pyproject.toml`, `composer.json`,
   `pom.xml`, `Cargo.toml`). Shortcuts: Home, Desktop, Documents, Downloads, when they exist. Unreadable
   folder → 403 `FOLDER_NOT_READABLE`; missing → 404.
6. **Frontend scaffold.** Vite + React + TS strict, Tailwind theme ported from the lab kit, fonts
   self-hosted with `@fontsource` (no CDN), React Router, TanStack Query, ESLint, Vitest, Playwright.
7. **UI primitives.** Port Button, Icon, Input, Field, Card, Alert, Status, Tag, Table, Dialog and `cn`
   from the lab frontend, adapted to React Router links.
8. **App shell.** Brand header (logo mark + app name, 60 px), gray-25 sidebar (264 px) with
   "New project" and "Projects", breadcrumb + H2 page header. Sidebar collapses to a menu button
   below 1024 px. Backend/Neo4j down → error alert at the top of the content area.
9. **API client.** `request()` parses the error envelope into `ApiError {status, code, message, details}`;
   network failure becomes `ApiError` with code `NETWORK`. Tested with msw.
10. **Pages.** Projects list (table, empty state that points to "New project", loading and error
    states), New project (name, folder field + Browse dialog, optional layer rules), Project detail
    (path, created date, rename inline, delete with confirm dialog).
11. **E2E.** Playwright starts the backend against `neo4j-test` and the Vite dev server; creates a project
    through the folder browser, renames it, deletes it. Screenshots at 1440, 1024, 768 and 390.
12. **Docs.** `docs/api-contract.md` for every M1 endpoint; README with setup in under ten commands.

## Checks before calling M1 done

- backend: `uv run ruff check`, `uv run ruff format --check`, `uv run mypy app`, `uv run pytest --cov`
  (≥ 80 %)
- frontend: `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm e2e`
- manual: run the app, create a project for `~/Project/Simple-ERP`, look at it at 1440 and 390 px
  next to `Screen-02-Dashboard.png`
