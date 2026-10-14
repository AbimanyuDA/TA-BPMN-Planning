# M4 — LLM providers, Agent Mapper and the baseline mapping

Goal: build the 1:1 baseline between a process's BPMN activities and the code that implements them,
filled in by hand, by the Agent Mapper, or both, and confirmed by a person. The planner in M5 starts
from this baseline.

Done when:
- Simple-ERP's P2P process can be mapped from the UI, where "Suggest" proposes links per layer with
  the evidence that backs each one, and every link can be confirmed, rejected, edited or added by
  hand;
- a re-index marks links whose code disappeared as stale;
- the Agent Mapper can be measured against `Simple-ERP/docs/PROCESS-MAPPING.md` (experiment E2);
- with no API key configured, everything except the LLM step still works.

## Decisions taken while preparing

- **Provider:** Gemini first, as the user chose. The defaults are `google_genai:gemini-3.8-flash` for
  planner and reviewer and `google_genai:gemini-3.5-flash-lite` for the fast role, the two models
  Google's model page recommends for new projects (checked 2026-10-14). Model ids live only in
  `.env`. Calls go through LangChain's `init_chat_model`, so `anthropic:`, `openai:` and `ollama:`
  work once their package and key are present.
- **Our own LLM seam:** agents call a small `LLM` interface (`structured(schema, messages)`), not
  LangChain directly. The real adapter wraps the chat model, with timeouts, one retry on invalid
  structured output (the model sees the parser's complaint) and token accounting. Temperature is
  left at the provider default, because Google advises against lowering it for Gemini 3. Tests use
  a scripted model from `tests/fakes.py`, so they are deterministic and free.
- **Mapping storage:** `(:Process)-[:HAS_TRACE_LINK]->(:TraceLink)`, independent of index
  snapshots. A link names its target by a stable reference (`symbol: path::name`,
  `route: METHOD /path`, `table: name`, `file: path`), so it survives re-indexing. Links are
  resolved against the current snapshot whenever the mapping is read, and a link whose target is
  gone shows as stale; nothing has to run after indexing. A "layer does not apply" decision is a
  separate `(:LayerExemption)` with a reason, which can be suggested or confirmed.
- **Agent Mapper, per activity, as a LangGraph graph:**
  1. *candidates* (no LLM). Gather symbols that mention the activity's BPMN id, hybrid-search hits
     per layer for the activity's name, lane and data, and graph neighbours of strong candidates
     (route → handler → use case → repository → table, screen → route, screen → style, tests
     citing the id). The list is capped per layer.
  2. *verify* (LLM, fast role). The model sees the activity, its neighbours in the process and the
     candidates with short excerpts. It may only pick candidate ids from that list, giving a reason
     and a confidence per pick, or say a layer has no match. Picks outside the list are dropped
     and counted, so hallucination can be measured.
  3. The graph returns the picks; the job stores them as `suggested` links with their reasons
     (`merge_suggestions`). Confirmed, rejected and hand-made links are never overwritten, and a
     rejected suggestion does not come back.

  Without an LLM, the run stops after step 1. Only candidates backed by the activity's own trace id
  are suggested, at confidence 0.5, and a note says the LLM step was skipped.
- **Jobs:** "Suggest" for one activity or for all runs as a job (kind `mapping`), with progress over
  the same SSE stream as indexing.

## Backend

```
app/llm/base.py, registry.py, adapter.py   provider seam, usage accounting
app/mapping/               models, changes (merge rules), view (coverage), service, transfer (JSON)
app/agents/mapper/         candidates, retrieval (Neo4j), prompts (versioned), graph, service
app/graphstore/mapping.py  links and exemptions
app/graphstore/targets.py  resolving references against the current snapshot, autocomplete
app/api/v1/{mapping,llm}.py
```

Endpoints:

- `GET /processes/{id}/mapping`: activities with their links per layer and coverage, plus the
  snapshot the links were checked against.
- `POST /processes/{id}/mapping/links` adds a manual link; `PATCH` confirms, rejects or edits one;
  `DELETE` removes it.
- `POST /processes/{id}/mapping/not-applicable` and its `DELETE`.
- `POST /processes/{id}/mapping/suggest` takes optional `activity_keys` and returns a Job.
- `GET /processes/{id}/mapping/export` and `POST .../import`, in versioned JSON.
- `GET /projects/{id}/targets?q=&layer=` autocompletes symbols, routes, tables and files for manual
  links, from the current snapshot.
- `GET /llm/status` lists the configured model per role and whether its key is present. Keys are
  never returned.
- `POST /llm/check` makes one tiny call per role.

## Frontend

A "Baseline mapping" page per process, linked from the process workspace.

- **Top:** the baseline diagram (viewer), where each activity is coloured by coverage. Clicking an
  activity selects it.
- **Left:** the activity list with coverage, filterable to "needs attention".
- **Right:** the selected activity's seven layers. Each layer shows its links as chips with status,
  confidence and source; the evidence (path, lines, excerpt and the agent's reason) is visible on
  open. Each layer has Confirm, Reject, "Not applicable" with a reason, and "Add link" with
  autocomplete.
- **Header:** "Suggest for all" with live progress, "Suggest for this step", and Import/Export.
- A banner says when no LLM is configured, and what still works without one.

Settings also gain an LLM section showing the provider and model per role and a "Check connection"
button.

## Tests

- **LLM adapter:** usage accounting, retry on invalid structured output, missing key reported as a
  clear error.
- **Candidates on the fixture repo:** the trace id finds the handler; graph expansion reaches the
  use case, repository and table; the caps are respected.
- **Mapper graph with the fake LLM:** a pick outside the list is dropped and counted; no LLM means
  trace-id candidates only; human decisions are never overwritten.
- **Mapping service:** stable references survive a re-index; a removed symbol becomes stale;
  import/export round-trips.
- **API:** happy path, validation, permission to edit only one's own project data.
- **E2E:** map one activity by hand, run suggest with a scripted model (the e2e backend starts
  from a test entry point that injects it), confirm a suggestion, and check coverage.
