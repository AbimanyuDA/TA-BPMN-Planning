# M8: BPMN levels, notes as rules, plans by service

Asked for after M7, with the supervisor's conventions in mind.

## What and why

- **Levels.** A project's BPMN is decomposed L0 landscape, L1 business process, L2 lifecycle,
  L3 action (TA-BPMN profile §3, Simple-ERP's `bpm-haqi`). Each level gets its own page so all
  diagrams of a level can be reviewed side by side, and a change on any level, L3 included, is
  planned the same way.
- **Notes.** The supervisor's rule: special rules ("reject automatically when the request exceeds
  the remaining leave") go in BPMN notes (text annotations), in plain words. Notes are visible
  and editable in the editor, which the JSON contract never was. The agents read them as the
  business's own words; nobody has to learn a syntax.
- **Plans by service.** A developer reads a plan as "what changes in the frontend, the backend,
  the database, the tests", with the BPMN task each step comes from.

## Changes

- `processes/levels.py`: level from a `level-N` folder, an `lN-` file name or an `-LN-` process
  id, in that order; `level` on `ProcessCreate` overrides it; `PATCH /processes/{id}` moves a
  process to another level or none. Stored on the Process node.
- `bpmn/notes.py`: text annotations joined by an association (either direction, inside the pool
  or in the collaboration) belong to their task or gateway; notes on flows, lanes or joined to
  nothing belong to the process. `Element.notes`, `Activity.notes`, `BpmnProcess.notes`,
  `ActivityGraph.notes`.
- `diff/notes.py`: `NOTE_CHANGED` when a task's, gateway's or the process's notes change (by
  text, so moving a note is no change). Added/removed steps and new decisions carry their notes.
  Checklist: rule, validation, feedback, data, test.
- Prompts `planner/9`: notes under each task involved, process notes at the top, before/after for
  a changed note; the analyst reads notes as a business analyst would and asks when unclear.
- Frontend: project page groups processes by level; `/projects/:id/levels/:level` shows each
  diagram (read-only, notes included) with its status, a level menu and "Edit and plan"; change
  cards show notes and note edits; the plan's Steps tab groups by Frontend · Backend · Database ·
  Tests (from the path, then the layer) with file counts and a "From the BPMN" line per step; the
  overview lists what changes where; the plan header shows the process and its level.

- Process map: call activities keep their `calledElement`; `GET /projects/{id}/process-map`
  returns each registered process and its call links, resolved by process id (a missing target
  is `to_process: null`). The level page's first tab, **Map**, draws the tree L0 → L1 → L2 → L3
  with the calling task on every branch, flags calls to processes nobody added yet, and lists
  processes no higher level calls.

## Folder and id convention

```
docs/bpmn/level-0/l0-<app>.bpmn                              <APP>-L0-PETA   one landscape for the app
docs/bpmn/<L0 subprocess name>/level-<n>/l<n>-<process name>.bpmn   <CODE>-L<n>-<NAME>
```

The level comes from the `level-N` folder, the hierarchy from call activities (`calledElement` =
the child's process id). File and folder names are for people; ids are what links levels.

## Simple-Cuti

`docs/bpmn/level-0/` and `docs/bpmn/pengajuan-cuti/` (named after the L0 subprocess): L0 → L1 (`CUTI-L1-PENGAJUAN`) → L2 (`CUTI-L2-PERMINTAAN`) → three L3 actions, all
following the supervisor's rules (one end, explicit joins, no empty intermediate events, an
activity between any two gateways), rules in notes. L3 follows the three routes step by step but
in business words, with lanes for who acts (Karyawan / Atasan / Sistem, never "Backend", SEM-03);
status codes, routes and trace ids stay in the mapping, not the diagram, so a CEO can read every
level. Scenario 03 (`eval/ground_truth/simple-cuti/skenario-03-aturan-di-note/`)
is scenario 02 drawn that way.

Planned against the answer key, the first version of scenario 03 met 8 of 9 required items with
nothing forbidden, but spent eight open questions and two steps on a filler task I had put
between two gateways ("Kirim respons keputusan ke atasan"), and read a note placed on the wrong
task. The planner follows the diagram faithfully: every task needs a real counterpart, and a note
belongs on the task it describes. The scenario now uses the existing "Lihat keputusan cuti" there.
The analyst prompt (`planner/10`) also stopped asking for decisions that are already drawn.

## Checks

Unit tests for level detection, note parsing (direction, collaboration, flows, loose notes),
note diffs, prompts, service grouping, level grouping; API tests for level storage and PATCH.
All six Simple-Cuti diagrams and scenario 03 pass the parser, gateway policy and finish policy.
