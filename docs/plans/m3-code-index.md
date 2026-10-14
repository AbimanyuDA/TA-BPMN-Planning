# M3 — Code index and hybrid search

Goal: index a project folder into Neo4j as files, symbols and chunks with layers and cross-layer
links, and search it with BM25 + vectors. This is the evidence base the agents in M4 and M5 query
through tools; nothing here calls an LLM.

Done when: Simple-ERP indexes from the UI with live progress, its overview shows counts per layer
and language, "approve purchase request" finds the purchasing handler, use case and screen, and
`POST /purchase-requests/{id}/{action}` is linked to both its Go handler and the TSX panel that
calls it.

## Decisions taken while preparing

- **Parsing:** `tree-sitter-language-pack` 1.22, whose `process()` returns named functions,
  methods, classes, SQL tables and imports for every language it ships. Top-level named items
  become symbols (anonymous arrow functions inside a component are not). CSS gets its own chunker on
  the raw tree-sitter tree (rule sets grouped up to about 60 lines). Markdown is split by heading,
  OpenAPI by operation. Anything else falls back to line windows (`parse_mode = TEXT`).
- **Code embeddings:** `jinaai/jina-embeddings-v2-base-code` (768 dimensions, trained for
  natural-language-to-code search, ONNX through fastembed). Activity matching keeps the paper's
  SBERT model. Re-indexing reuses the vector of any chunk whose text hash is unchanged.
- **Layers:** path and file-type rules (test, style, db, api, usecase, state, ui, docs, config, in
  that order of precedence). Project layer rules from M1 win over them.
- **Links between layers**, each carrying a `confidence`:
  - *Routes.* Route registrations are found in Go (chi, net/http), FastAPI and Express. Frontend
    string and template literals that look like paths are normalised (`${x}` and `{id}` become
    `{}`, `/api/v1` is stripped) and linked only when they match a registered route.
  - *Tables.* SQL tables come from migrations; table names in SQL strings link code to tables with
    READS or WRITES.
  - *Styles.* `className` tokens are linked to CSS selectors.
  - *Trace IDs.* IDs shaped like Simple-ERP's (`PUR-PR-003`) and every element id of the project's
    registered processes become `MENTIONS_TRACE`.
  - *Imports and calls.* Relative TS and Go imports become IMPORTS between files. A call to a
    name defined exactly once in the repo becomes CALLS.
- **Never indexed:** `.gitignore`d paths, dependency and build folders, binaries, files over 1 MB,
  and secrets (`.env*` except `.env.example`, keys, certificates, files containing a private key or
  a token-like assignment).
- **Snapshots:** each index run writes a new snapshot and removes the previous one only after it
  succeeds, so a failed run leaves the last good index in place.
- **Jobs:** in-process background jobs with progress over Server-Sent Events, and they can be
  cancelled. Persisting job history is M4.

## Backend

```
app/indexing/scanner.py     walk + .gitignore (pathspec) + secret and size filters
app/indexing/layers.py      layer rules
app/indexing/chunker.py     tree-sitter symbols/chunks per language, CSS, Markdown, OpenAPI, windows
app/indexing/links.py       routes, requests, tables, styles, trace ids, imports, calls
app/indexing/pipeline.py    scan -> parse -> link -> embed (reusing vectors) -> write, with progress
app/jobs/                   Job model, in-memory runner, SSE stream
app/graphstore/code.py      snapshot writes in batches, stats, full-text and vector search
app/search/hybrid.py        RRF (k = 60) over full-text and vector ranks, optional layer filter
app/api/v1/{index,jobs,search}.py
```

Endpoints:
- `POST /projects/{id}/index` starts a job and returns 202 with the job.
- `GET /projects/{id}/index` returns the current snapshot with its stats and any running job.
- `GET /jobs/{id}`, `GET /jobs/{id}/events` (SSE) and `POST /jobs/{id}/cancel`.
- `GET /projects/{id}/search?q=&layer=&k=` returns hits with path, symbol, lines, layer, snippet,
  RRF score and the full-text and vector ranks.

## Frontend

A "Code index" card on the project page:
- status (not indexed, indexing with a progress bar and stage, indexed at…, failed with the reason);
- Index and Re-index buttons;
- counts per layer and per language;
- the number of routes, tables and cross-layer links found.

Below it, a search box with a layer filter. Results show the path, symbol, lines, layer tag and a
code excerpt.

## Tests

- **Fixture repo** `backend/tests/fixtures/repo/`: a miniature of Simple-ERP's shape, with a Go
  handler and use case, a migration, a TSX panel calling the API, CSS, OpenAPI, a test, a `.env`
  and a `node_modules` folder that must be skipped.
- **Unit tests:** scanner filters, layer rules, chunker per language, each link extractor, RRF.
- **Integration tests** against `neo4j-test`: index the fixture with a fake embedder, then search
  through full-text, vector and hybrid; a re-index reuses vectors; a failed run keeps the old
  snapshot.
- **E2E:** index the fixture from the UI and search it.
