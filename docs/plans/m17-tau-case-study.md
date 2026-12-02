# M17: a small τ case study with its own project

## Why

The stack case study (`eval/ground_truth/simple-cuti/studi-kasus-stack`) is built for E1-S and
E2-S. It has one large model with three stacks and fifteen scenarios, most of them measured
against that model rather than against Simple-Cuti as it is. That is right for the evaluation, but
hard to follow in a demo: the project "Simple Cuti (evaluasi stack)" mixes several stacks, and
nobody can tell from the screen which plan answers which question.

The demo needs one question that a reader can check by eye: does the planner tell the kinds of
invisible non-prime task (τ) apart, and does each kind lead to a different plan?

## What

One baseline and four drafts, all on L2 "Permintaan cuti" of Simple-Cuti. The baseline is the L2
as it is, with no τ. Every draft adds the same service task, "Tandai di kalender tim", to the
approved branch. Only the way it is joined to "Catat cuti disetujui" differs.

| Draft | Change after "Cuti disetujui?" | τ | Stack change |
|---|---|---|---|
| 1 XOR-AND | AND block: record the leave and mark the calendar, always both | 2 | `STACK_FORMED` XOR-AND |
| 2 XOR-OR | OR block: record always, mark the calendar only if the employee agrees | 2 | `STACK_FORMED` XOR-OR |
| 3 AND-OR | draft 1, plus an OR block on the rejected branch: record the rejection, and the manager may suggest other dates | 4 | `STACK_FORMED` AND-OR |
| 4 control | record, then mark the calendar, in sequence | 0 | none |

Reading the drafts against each other:

- 1 and 2 differ only in the gateway type, so they show that the kind of τ decides the checklist:
  `state.sync_all` (every branch) against `state.sync_chosen` (the chosen ones).
- 4 has the same tasks without τ, so it shows that the planner does not invent a stack.
- 3 shows the combined kind and `state.which_block`.
- Without τ handling (ablation) none of the four has a stack change, and 1 and 2 lose their
  different checklists.

## Where

- `eval/ground_truth/simple-cuti/studi-kasus-tau/`: `buat.py`, the four drafts, `kunci.json`, and
  a README. The answer key is written by hand from the BPMN. `buat.py` reuses the model and layout
  code of the stack case study, so both draw the same baseline.
- A new project in the app, "Simple Cuti (studi kasus τ)", on a fresh copy of Simple-Cuti
  (`Simple-Cuti-tau`), with the same layer rules and mapping as "Simple Cuti". For each draft, the
  draft is saved and planned in turn, so the plan list holds one plan per draft.
- `docs/panduan-pengujian-stack.md` gets a short section on how to walk through it.

## Tests

`backend/tests/unit/test_tau_case_study.py` reads `kunci.json` and, for every draft:

- the τ count and the stack kinds in the draft (stack overview);
- the stack changes of the diff against the baseline;
- the checklist ids the stack change gets;
- that the ablation reports no stack change.

It also checks that drafts 1 and 2 have the same tasks and flows and differ only in the gateway
type.
