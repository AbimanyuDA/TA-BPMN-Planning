# M6: revising a plan through chat, versions and compare

Goal: a person reads a plan, asks about it or asks for a change in plain words, and gets either an
answer grounded in the plan or a new version that keeps what was fine and changes what was asked.
Every version stays, and any two can be compared step by step.

Done when:
- a question about a plan is answered with the steps it relies on, and no new version is made;
- a request such as "use a soft delete instead of deleting the row" makes version n+1 with
  `parent_version` n, re-plans only the layers the request touches, and keeps the other steps;
- the request is kept as a constraint and holds for every later revision of that plan;
- a revision is refused, with a clear reason, when the draft has changed since the plan was made;
- the plan page shows the thread, the job's progress, and a compare view (steps added, removed,
  changed) between any two versions.

## Flow

```
message (user)        stored at once, then a job starts (kind plan:{process_id}, so a revision
                      and a new plan never run at the same time)
classify (MODEL_FAST) question or revise; for a revise, the constraint in the user's words made
                      precise, and the layers it touches
question              answer (MODEL_PLANNER) from the plan's steps, their evidence and the
                      constraints; cites step ids, which are checked against the plan
revise                prepare as for a new plan (same decisions on ambiguous pairs and gateways),
                      gather evidence again, then the planner graph without the analyst:
                        plan  (only the groups that hold the touched layers; each sees its
                               previous steps, the constraints and the evidence)
                        keep  (the other groups' steps go in unchanged, as drafts)
                        assemble -> review -> plan again once on high findings, as in M5
                      -> Plan v(n+1), parent_version n
reply (assistant)     the answer, or what the new version changed; a failure is a reply too
```

The analyst is not run again: its decisions are already in the plan as checklist coverage, and
items it marked not applicable keep their reasons. This keeps a revision cheap and keeps the
untouched layers exactly as they were. Steps carried over are validated again like new ones, since
the index may have been refreshed in between; their evidence is re-read from the index by place.

Steps are renumbered by every assembly, so versions are compared by what a step does, not by id:
the key is (layer, action, path, symbol). Same key with a different title, description, sketch or
acceptance criteria is "changed".

The spec (§8.3) suggested LangGraph's SQLite checkpointer for the thread. The thread is stored in
Neo4j instead, next to the plans it is about: one store to back up, and deleting a process removes
its thread with it. Nothing in the thread needs to resume a half-finished graph.

## Data

- `Plan` gains `request` (the decisions the plan was made with, so a revision can repeat them),
  `constraints` (the user's revision constraints so far) and `revision` (the message, the
  constraint and the layers that produced this version). `user_constraints` lists gateway notes and
  constraints, as before.
- `(:Process)-[:HAS_PLAN_MESSAGE]->(:PlanMessage {id, process_id, plan_id, created_at, json})`.
  A message names the plan version it was about; an assistant reply names the version it made.

## API

- `POST /plans/{id}/messages` with `{content}` (1 to 2000 characters): `202 {message, job}`;
  `503 LLM_NOT_CONFIGURED`; `409 JOB_ALREADY_RUNNING`.
- `GET /plans/{id}/messages`: the process's thread, oldest first, and the latest plan job.
- `GET /plans/{id}/compare/{other_id}`: steps added, removed and changed from `id` to `other_id`,
  and the constraints added. `409 PLAN_MISMATCH` for plans of different processes.

## UI

- Plan page: a revision panel beside the tabs (below them on narrow screens). The thread shows
  which version each message was about; an answer links to the steps it cites; a reply that made a
  version links to it. Progress shows inline while the job runs.
- A **Compare** tab: pick the other version (the parent by default); steps grouped by layer as
  added, removed or changed, a changed step with its fields and a line diff of its sketch.

## Tests

- Compare (pure): added, removed, changed, unchanged; renumbered steps match by key.
- Classifier and answer prompts and parsing; invented step ids dropped from answers.
- Revision graph with scripted models: only the touched groups are called; kept steps survive
  assembly; the constraint reaches the planner and reviewer prompts; budget and failure paths.
- Service: draft changed refuses a revise; a failure is stored as a reply; versions and parents.
- API against neo4j-test: post a question, post a revise, thread order, compare, process delete
  removes the thread.
- E2E: ask, revise, see the new version, compare it with its parent.

## What the first real runs changed

Revising Simple-ERP's plan with Gemini ("requests submitted before the release may be approved
directly; only new ones must pass Check budget") showed two gaps:

- **The classifier narrowed the request.** Its constraint kept "old requests may skip the check"
  and dropped "only new ones must pass it", and the next version let every request skip the
  check (the reviewer flagged it). The classifier is now told to keep every condition and limit,
  and the planner and reviewer see the newest request in the user's own words next to the
  constraint. The repeated run planned a legacy flag column, its migration and an `Approve` rule
  that tells old and new requests apart.
- **Checklist items with the change in front** ("INSERT_TASK:PUR-PR-004 db.schema") were dropped
  by the validator; the item is now read as the last word.

A revision that replans three of four groups took about 2.5 minutes and 50k to 60k tokens.
