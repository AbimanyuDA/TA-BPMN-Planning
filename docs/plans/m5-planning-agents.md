# M5: planning agents, the Plan, and the plan view

Goal: from a saved draft of a process, produce a change plan that a developer (or a later code
generation step) can follow file by file. Every step points at real code or at a new file that
fits the project's structure, and every claim is backed by an excerpt from the index.

Done when:
- for a scenario on Simple-ERP (inserting a task into P2P), "Generate plan" produces steps per
  layer with code sketches, and the validator has rejected nothing it should have kept;
- every checklist item of every change is addressed by a step or marked not applicable with a
  reason, or listed as missing;
- a path or symbol the model made up never reaches the stored plan, and is counted;
- the plan can be read in the UI (overview, steps by layer, agent trace) and exported as Markdown
  and JSON;
- runs without a model are refused with a clear message.

## Pipeline

```
gate (deterministic)      draft saved; ambiguous activity pairs decided; every non-free-choice
                          gateway that a change touches has a note on how it should behave
context (deterministic)   per top-level change: affected baseline tasks and their neighbours,
                          their trace links (confirmed first, suggested marked), excerpts of that
                          code from the index, exemplars per checklist item (hybrid search)
analyst      x changes    MODEL_FAST: per checklist item, which code to change, create or delete,
                          citing evidence ids only; or why the item does not apply
planner      x 4 groups   MODEL_PLANNER: ui+style, api+usecase, db+state, test; turns the
                          analyst's items into steps with code sketches that follow the exemplars
integrate (deterministic) ids in layer order db, state, usecase, api, ui, style, test;
                          depends_on within each change; checklist coverage
validate (deterministic)  existing targets exist (file, and symbol when named); new files do not
                          exist yet and sit in a folder the layer already uses; evidence ids are
                          real; depends_on is acyclic; every change has a step or a reason.
                          Invalid steps are dropped and counted.
review                    MODEL_REVIEWER: BPMN semantics (an XOR is exactly one branch),
                          cross-layer consistency, permissions for new actors, edge cases;
                          writes the summary. High findings send the affected groups back to
                          the planner once.
finalize                  store Plan JSON, render Markdown
```

This is the spec's §8.1 with one deliberate change: the analyst and planner do not call tools in
a loop. The context step gathers their evidence up front, as the Agent Mapper does. Runs are then
reproducible, bounded in cost, and every excerpt the model sees is one the validator can check.
The thesis states this choice.

The model only cites evidence by id (`E3`), as the mapper cites candidates. Evidence is therefore
always a real excerpt with real line numbers, and an invented id is dropped and counted.

Plan prose is written in the language set by `PLAN_LANGUAGE` (default `id`); code and identifiers
stay in English.

## Data

- `(:Process)-[:HAS_PLAN]->(:Plan {id, process_id, version, status, json, created_at})`. A plan is
  immutable; a new run makes a new version. M6 adds revisions with `parent_version`.
- The Plan schema follows spec §8.2. Additions: `status: complete | partial` (partial when the
  token budget ran out or a group failed), `validation.dropped` (what the validator removed and
  why), and `run.trace` (one entry per node: duration, tokens, a short summary).
- `PLAN_LANGUAGE`, `PLAN_TOKEN_BUDGET` (default 600k tokens per run) in settings.

## API

- `POST /processes/{id}/plans` with `{confirmed, rejected, gateway_notes}`: `202 Job` (kind
  `plan:{process_id}`); `409 PLAN_BLOCKED` with the open decisions; `409 NO_DRAFT`;
  `503 LLM_NOT_CONFIGURED`.
- `GET /processes/{id}/plans`: versions (id, version, status, created_at, counts) and the latest
  job.
- `GET /plans/{id}`: the Plan. `GET /plans/{id}/markdown`: the rendered Markdown.

## UI

- Process workspace: "Generate plan" next to "Save draft". It is enabled once the draft is saved
  and every ambiguous pair is decided. A dialog asks for notes on flagged gateways; progress
  shows inline; when done, the plan opens.
- Plan page `/plans/:planId`: version picker, then tabs:
  - **Overview:** summary, changes, coverage, open questions, risks, review findings, validator
    notes.
  - **Steps:** grouped by layer; each card shows target, action, rationale, evidence excerpts,
    code sketch and acceptance criteria.
  - **Agent trace:** what each node did, with tokens and time.
- Export: Markdown and JSON.

## Tests

- Context: affected tasks and neighbours for inserted, removed and changed tasks; links ordered
  by trust; stale links left out.
- Integrate and validate (pure, most of the logic): ordering, depends_on, coverage, every
  validator rule including dropping a made-up path, a made-up symbol and a made-up evidence id.
- Graph with scripted models: the happy path; a review finding sending a group back once; a
  budget stop gives `partial`; a group failure gives `partial` with the others kept.
- Markdown rendering: a stable snapshot of a small plan.
- API: the gate (no draft, undecided pair, gateway without a note), and a run with a scripted model
  against neo4j-test.
- E2E: generate a plan from the workspace with the scripted model, then read it and export it.
- A real run on Simple-ERP with Gemini, checked by hand, before calling M5 done.

## What the first real runs changed

Runs on Simple-ERP with Gemini (inserting "Check budget" into P2P) showed three gaps, each closed
with something deterministic rather than a longer prompt:

- **The database refused the plan.** The first plans added a `BUDGET_CHECKED` status in code
  only, but `purchase_requests.status` has a `CHECK (status IN (...))` constraint. Evidence now
  includes the tables the linked code reaches (through calls, up to three hops) with their
  `CREATE TABLE` and every `ALTER TABLE` migration. `app/plans/contracts.py` then flags any value
  a sketch writes to such a column without a migration step that allows it, and sends the
  db+state group back once. The next run planned migration `000010_...` with its down file.
- **Required items were waved off.** The analyst once marked the screen of a user task "not
  applicable". For inserted or added tasks, a user task's screen, endpoint and transition, and a
  service task's automation and transition, cannot be excused. Items still missing after
  planning go back to their group once, like high review findings.
- **Timeouts.** Planner calls with thinking and long sketches took up to 160 s; the call timeout
  is now 300 s (`LLM_TIMEOUT_SECONDS`).

Plans vary between runs because Gemini 3 runs at its default temperature, as Google advises.
Evaluation (E3) therefore repeats each scenario and reports the spread.
