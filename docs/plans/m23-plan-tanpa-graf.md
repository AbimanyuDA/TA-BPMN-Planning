# M23: plans made without the graph

Goal: answer "why a graph, are the plans really better?" at the level of the plan, not only at
the level of change detection. The detection side is already measured (R1 to R4 in
`evaluation/representations.py`): neither the XML text nor the element list can state a stack
change. What is missing is the plan a model writes when it reads the BPMN change without the
graph.

## The two baselines

Both use the same planner model, the same project, the same code index and the same E3-S
scenarios as full and generic mode. Neither sees the scenario's task text; full mode does not
see it either.

- **text (R1)**: the unified diff of the baseline and draft BPMN XML, as a version control tool
  shows it.
- **elements (R2)**: the flow nodes compared by id (added, removed, renamed, type or lane
  changed) with the notes joined to them and the process's own notes. No flows, as in R2.

What they lose against full mode: the activity graph, τ and its labels, the change list, the
checklist, the analyst, the review, and the per-change evidence (it follows the affected tasks
through the graph).

What they keep, so they are not a straw man:
- code evidence: every mapping link of the process (the code that implements each task today),
  the tables that code touches, and per layer the best hybrid search hits for the names in the
  diff;
- the folders per layer and the latest file names in them, as the planner gets;
- the planner's rules for steps (exact paths, new migration, no invented rules), one call per
  layer group as the planner makes them.

So the comparison is the whole method against a model that reads the BPMN change directly with
plain RAG. It does not separate the graph from the checklist; R1 to R4 already isolate the
representation at the detection level, and full against generic isolates τ.

## Implementation

- `backend/evaluation/e3s_plain.py`: pure parts (XML diff, element diff, search terms, prompt,
  answer to plan JSON) and the async run, which saves each scenario's draft on the L2 process,
  reads the baseline and draft back, and writes `plans/<iteration>/{text,elements}-<n>.json` and
  `.md` next to the full and generic plans. Existing files are skipped; the draft is restored.
- The plan JSON holds the fields the judge reads (id, layer, action, target, title, description,
  acceptance criteria) plus the run's tokens and seconds.
- `e3s_judge.score`: Mann-Whitney and Cliff's delta of full mode against every other mode, not
  only generic.
- CLI: `e3s-plain --process <id> --representations text elements --repeats 5 --iteration v3`.
- Tests first: the diffs, the terms, the prompt (no task text, no checklist), the answer to plan
  conversion, the comparisons in `score`.

## Run

Scenarios 12 to 14 and the held-out 15 and 16, 5 runs per representation, iteration v3, judged by
the same judge with the same key. Results go to `eval/results/e3s-tanpa-graf-v3-*.json`.

## Book

A new subsection beside the representation comparison: one table with full, generic, R1 and R2
on recall, strict recall, stack recall, precision and F1, the tests against full mode, and the
token cost. Item counts in the representation table are written in scientific notation
(1,7 × 10²), as in the supervisor's paper on invisible tasks.

## In the app

Page `projects/:id/eval-graph` ("Dengan graf dan tanpa graf"), linked from a card on the project
page and on the stack evaluation page. `GET /projects/{id}/graph-comparison` computes it on every
read (`app/reports/graph_compare.py`): R1 to R4 at the detection level, then full, generic, text and
elements plans per iteration. An iteration lists only scenarios judged in all four modes: 12 to 16
for v3, the held-out 17 and 18 for v4. Tests check the page's numbers against `eval/results/`.
