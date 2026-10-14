# M2 — BPMN to graph to diff

Goal: register a BPMN process for a project, edit it in the browser, and see, as you edit, the list of
changes against the baseline, each with the layers the planner will have to address. Nothing in this
milestone calls an LLM.

Done when: the P2P process of Simple-ERP can be added to its project, a task inserted in the editor
shows up as `INSERT_TASK` with its checklist, a renamed task is matched by SBERT (or flagged as
ambiguous), and an unknown stacked structure is flagged for a human instead of guessed.

## Decisions taken while preparing

- **SBERT model:** `paraphrase-MiniLM-L6-v2`, the best performer in the GSS paper (Table 5, 0.908).
  Run through fastembed on ONNX, so no PyTorch. The model is downloaded once and cached.
- **Thresholds:** the paper gives no threshold. Defaults `θ = 0.85` (match) and `θ_low = 0.65`
  (ambiguous, ask the user), to be calibrated in E1. Spike result worth recording: "Approve purchase
  request" vs "Review purchase request" scores 0.754. These are different tasks, so a single cut-off
  would merge them. That is the case for the human-confirmed grey zone.
- **What SBERT compares:** activity names only, as in the paper. Lane and task type are compared
  after matching and show up as separate changes.
- **Invisible tasks:** inserted on every gateway→gateway flow, and in the middle of a gateway that
  both joins and splits. Kind: `skip` (split straight to its own join), `redo` (the flow closes a
  cycle) or `stack` (anything else, the non-prime case). Keys are derived from the gateway IDs, so
  they are stable across versions.
- **Boundary events** become edges with `via = "boundary"`. They are kept out of the relation
  comparison and reported as `EXCEPTION_PATH_ADDED/REMOVED`.

## Backend

```
app/bpmn/model.py          frozen dataclasses: Element, Flow, Lane, BpmnProcess, BpmnDocument
app/bpmn/parser.py         lxml without entities or network, size limit, collaboration, lanes,
                           subprocess flattening, boundary events, data associations, message flows
app/bpmn/activity_graph.py BpmnProcess -> ActivityGraph (nodes + REL edges, invisible tasks)
app/bpmn/relations.py      gateway classification R1–R10, stack signatures, needs_human_review
app/embedding/             Embedder protocol + FastEmbedEmbedder (lazy, cached)
app/diff/matcher.py        id -> normalised name -> SBERT + Hungarian, ambiguous pairs
app/diff/differ.py         atomic changes, then composite patterns
app/rules/impact_templates.yaml + templates.py   change type -> layer checklist
app/processes/             models, service (discover .bpmn in a project, add process, versions)
app/graphstore/processes.py  Process, ProcessVersion, Activity, REL in Neo4j
app/api/v1/processes.py
```

Endpoints:
- `GET /projects/{id}/bpmn-files` lists `.bpmn` files in the project folder.
- `GET/POST /projects/{id}/processes` lists processes, or adds one from a file in the repo or from
  uploaded XML.
- `GET /processes/{id}` returns the process with its baseline and draft versions.
- `PUT /processes/{id}/draft` saves the editor XML.
- `GET /processes/{id}/versions/{vid}/graph` returns the activity graph and relations.
- `POST /processes/{id}/diff` takes `{ to_xml, confirmed_matches? }` and returns
  `{ matching, changes, relations, warnings }`. It runs against the baseline and stores nothing.

## Frontend

- **Project page:** a "Processes" card lists processes and has an "Add process" button. The add
  dialog lists the BPMN files found in the repo, with a pool picker when the file has several.
- **Process page (change workspace):** bpmn-js modeler on the left and a 360 px panel on the right.
  - Edits are diffed live (debounced). Changes, ambiguous matches with confirm/reject, and structure
    warnings are listed.
  - Markers on the canvas: added (success), changed (warning), needs review (error).
  - Save draft. A baseline tab shows the read-only baseline.

## Tests

- **Parser:** the six Simple-ERP files plus hand-written edge cases (lanes, subprocess, boundary,
  collaboration with several pools, unknown elements, XXE attempt, oversize).
- **Activity graph:** the paper's examples (JUTI 2026 Table 2 behavioural and structural variants;
  §2.3 AND/XOR and OR traces) and the skip, redo and stack cases.
- **Diff:** one old/new pair per atomic and composite change type, built from the P2P process.
- **Matcher:** a fake embedder for determinism, plus one integration test with the real model
  (marked `model`, skipped when the model isn't cached).
- **E2E:** add the P2P process, insert a task in the editor, and see `INSERT_TASK` in the panel.
