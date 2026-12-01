# M10: planning the whole project, and saying what cannot be planned

Asked for after the first plan of a process on L3 and the L0 redraw:

- the agents must not invent: every step comes from the BPMN, the mapping or the code, and when
  something does not add up the plan says so plainly, so the user can fix the BPMN;
- a new subprocess on L0 with nothing below it yet is fine: the plan shows it as an early design
  with no code steps;
- planning one process stays, and the whole project can be planned too;
- the baseline is the system as it runs today, not the design;
- plan history has to be findable.

## Changes

- **New processes.** `ProcessCreate.new`: the BPMN given is the draft, and the baseline is a
  skeleton of its start and end, so the plan sees every task as added. Used for processes that
  exist only as a design (Simple-Cuti's "Kelola jatah cuti").
- **Call activities point, they do not run.** Adding, inserting or removing a call activity has no
  code of its own: its code is in the process it calls. Its checklist is empty, no analyst call
  is made, and the plan carries a notice instead:
  - the called process is registered: "detailed in <process> (L<n>)";
  - it is not: "early design: <name> is not detailed on a lower level yet; no code steps".
- **Rewiring subprocesses is not code either.** A relation change whose activities are only call
  activities and start or end events (a new choice between two subprocesses on L0, a subprocess
  moved before another) gets an empty checklist too (`diff/subprocess_links.py`). Found on the
  real L0: the new branch to "Kelola jatah cuti" folds the call activity into an `ADD_BRANCH`,
  which carried the full checklist for a decision (status, screen, endpoint, tests).
- **Notices come from the call activities themselves**, baseline against draft, not from the
  change list, so a call activity folded into a branch still gets its notice.
- **No call for a group with nothing to do.** A layer group whose layers have no checklist item
  left gets no planner call. A change set made only of call activities and events costs nothing.
- **Notices on the plan** (`Plan.notices`): kind, element, message, deterministic. The plan page
  puts them with the open questions, the reviewer's unresolved high findings and the items that
  are still missing under one "Needs your attention" panel, with a way back to the editor.
- **Whole project** (`POST /projects/{id}/project-plans`, one job): every process that has a draft,
  from L0 down, is planned the usual way; a process whose plan would be unchanged reuses its
  latest plan (no tokens); a process with open decisions or no changes is listed with the reason.
  The project plan stores which plan answers each process, plus cross-level notices from the
  process map (calls to processes nobody added, processes nothing calls). Nothing in the project
  plan is written by a model; it adds no new claims.
- **The map with drafts.** `GET /projects/{id}/process-map?version=draft` reads each draft where
  there is one; the Map tab switches between "With drafts" (default) and "Today". With the
  baseline as today's system, the redesign is only visible this way.
- **History.** `GET /projects/{id}/plans` lists every plan of every process; the project page shows
  it next to the project plans, and the plan page keeps its version menu.

## Simple-Cuti data

The repo's `docs/bpmn` holds only what the app does today: L0 with "Pengajuan cuti" alone and the
`pengajuan-cuti/` folder. The "Kelola jatah cuti" design (L0 with the choice, L1, L2, two L3) moves
to `eval/ground_truth/simple-cuti/skenario-04-kelola-jatah-cuti/`, outside the index, and is
loaded into the planner as drafts: L0's draft is the new L0, the four new processes are added with
`new`.

## Result on Simple-Cuti

L0 planned against today's baseline: two changes (the new branch, the merge), 0 model calls,
0 tokens, no steps, one notice: "Kelola jatah cuti" calls the L1 process of that name and is planned
there. Before this milestone the same diff would have sent both changes to the analyst and all four
layer groups to the planner.

## After the first "Plan all changes"

The first project run (5 processes, 245k input and 51k output tokens) showed what planning each
process alone does:

- every new process planned its own HRD role, and four plans took migration number `000003`;
- L1 planned screens for "Umumkan jatah ke karyawan", a manual task whose note says it happens
  outside the app;
- new processes, planned against a start-and-end skeleton, asked about their start and end moving
  into lanes and about the start-to-end flow going away.

Fixes:

- **Manual tasks have no code** (BPMN: done without any application). Their changes get no
  checklist, and the plan says "outside the app; make it a user task if it is done in the app".
- **Relations among non-app work** (call activities, manual tasks, events only) get no checklist,
  nor does an event moving to another lane.
- **Lanes:** a lane for an actor another process already has (or the system lane) is not a new
  role (`plans/actors.py`); a new lane whose actor in this process only calls subprocesses, works
  by hand or marks events gets no checklist, since the role belongs where the actor uses the app.
- **One run, one picture:** the project run plans the most detailed level first and tells each
  next process what the earlier ones create and change (prompt `planner/12`, part of the
  fingerprint), and afterwards flags the same file created twice or one migration number used by
  several plans as a conflict (`plans/coordination.py`), first in "Needs your attention".
- **Checklists are in the fingerprint**, since they now depend on the rest of the project.

## Code as it is and as it would be

- `GET /projects/{id}/files` and `GET /projects/{id}/files/content?path=` serve the indexed tree and
  a file's text, rebuilt from the index (secrets redacted; only indexed files).
- One explorer, used three times: "Browse the code" on the project (today), a **Files** tab on a
  plan, and the project plan's "What changes where". It switches between Today and After the plan
  (new files added, changed and removed ones marked, nothing written), filters by service, can
  show only what changes, and shows a file's current text with the plan's steps for it.
- The project plan groups its open points per process, folded, with counts per kind.

## Markdown per service, for whoever builds it

Asked for so a second project (a teammate's) can turn plans into code. A plan or a whole project
plan exports as one Markdown file or as a zip of `README.md` plus `database.md`, `backend.md`,
`frontend.md`, `tests.md` in build order (`plans/handoff.py`, `plans/services.py`, the same rule as
the web pages). The format is a contract: `docs/plan-markdown-format.md` (`bpmn-change-plan/service-v1`).
Every step id is `<BPMN process id>/<step id>`, unique across the export; open points are listed
once each, and a missing checklist item is listed with the BPMN changes it is missing for instead
of once per change plus once more as a review finding. The single-plan Markdown groups its steps
by service too.

## Not done

- Detecting a call activity that points to another process (`calledElement` changed only).
- A model-written summary across processes: it would be one more place to invent.
