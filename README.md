# BPMN Change Planner

Final project (Tugas Akhir), IIM Lab, ITS Surabaya.

Given a website repository and a BPMN process whose tasks map one-to-one to the site's features, the
planner turns an edit to the BPMN into a change plan for every layer of the code: UI, styles, API, use
cases, database, state transitions and tests. The plan is the end product for now; generating the code
from it is later work.

The PR standardization pilot adds typed business action contracts carried in BPMN XML extensions.
Contracts remain available through graph reduction, semantic diff, mapping context and planning.
One-to-one means one action identity per business contract; implementation files and functions may
be shared. See [the interchange profile and limits](backend/app/bpmn/CONTRACT_PROFILE.md).

How it gets there, in short: the BPMN is reduced to an activity graph (following Sungkono et al.), the
old and new graphs are diffed with deterministic rules, and only then do LLM agents search the indexed
code for evidence and write the plan. The full design is in [docs/design.md](docs/design.md).

## Status

| Milestone | Scope | State |
|---|---|---|
| M1 | Projects, folder browser, app shell, Neo4j | done |
| M2 | BPMN → activity graph, diff, impact rules, editor with live diff | done |
| M3 | Code indexing, cross-layer links, hybrid search | done |
| M4 | LLM providers, mapping agent, baseline mapping UI | done |
| M5 | Planning agents and plan view | done |
| M6 | Plan revision chat, version compare, evaluation harness (E1–E3) | done; E3 awaits implementation branches |

## Requirements

Docker, [uv](https://docs.astral.sh/uv/), Node 22 and pnpm.

## Run it

```sh
cp .env.example .env                 # then set NEO4J_PASSWORD
docker compose up -d neo4j
cd backend && uv sync && uv run uvicorn app.main:create_app --factory --port 8100
cd frontend && pnpm install && pnpm dev     # in a second terminal
```

Open http://127.0.0.1:5180. The API's interactive docs are at http://127.0.0.1:8100/docs.

Two local models are downloaded on first use into `data/models`, after which everything runs
offline: SBERT `paraphrase-MiniLM-L6-v2` (about 90 MB) for matching BPMN activities, and
`jina-embeddings-v2-base-code` (about 640 MB) for code search. Indexing Simple-ERP for the first
time takes about two and a half minutes on a laptop CPU; re-indexing reuses unchanged vectors.

Code parsers (tree-sitter grammars) are also fetched on first use. To have them all in place
before going offline, run `uv run python -m app.indexing.grammars` in `backend/` once. An index
run that cannot get a parser says so and indexes those files as plain text.

The Agent Mapper uses Google Gemini by default. Put your key in `.env` as `GOOGLE_API_KEY` and
restart the backend; without a key, everything except the model check still works, and
suggestions only include code that cites a task's BPMN id. Models are set per role
(`MODEL_FAST`, `MODEL_PLANNER`, `MODEL_REVIEWER`) as `provider:model`; Anthropic, OpenAI and
Ollama work too once their LangChain package is installed.

Both servers listen on 127.0.0.1 only. The backend can list folders on this machine, so it must not be
reachable from the network.

## Checks

```sh
docker compose --profile test up -d neo4j-test     # throwaway database for tests

cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest --cov
# -m "not model" skips the tests that load the real SBERT model

cd frontend
pnpm lint && pnpm typecheck && pnpm test && pnpm build && pnpm e2e
```

`pnpm e2e` starts its own backend on port 8101 against `neo4j-test` and Vite on 5181, so it can run
while the dev servers are up. Screenshots at 1440, 1024, 768 and 390 px land in
`frontend/test-results/screens/`.

## Evaluation

Three experiments for the thesis, run from `backend/` against the dev database. Results are
written to `eval/results/` as JSON and Markdown (not committed: they depend on the machine and,
for E2 and E3, on the model). The ground truth is in [eval/ground_truth/](eval/ground_truth/).

```sh
uv run python -m evaluation e1                       # change detection and activity matching
uv run python -m evaluation e2 --project <id> --process <id>               # retrieval only
uv run python -m evaluation e2 --project <id> --process <id> --with-model  # plus the Agent Mapper
uv run python -m evaluation e3 --process <id> --variants full,no-review,single-shot --repeats 3
```

E1 needs nothing but the BPMN fixtures. E2 needs the project indexed. E3 needs the process
mapped and, per scenario, the files a real implementation changed (see the ground truth README);
E2 with a model and E3 call the configured LLM and spend tokens.

## Layout

```
backend/    FastAPI app (app/) and tests (unit/ without Neo4j, integration/ against neo4j-test)
frontend/   Vite + React app; UI built from the lab design kit (Petrol)
docs/       design.md, api-contract.md, plans/ (one plan per milestone)
```
