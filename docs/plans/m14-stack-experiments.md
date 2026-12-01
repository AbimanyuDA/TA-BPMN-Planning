# M14: stack experiments and the ablation

Step 5 of `docs/metode-invisible-non-prime.md` §10, on the case study of M13.

## Ablation

`MatchSettings.stack_handling`, from `STACK_HANDLING` in the environment, default `full`:

- `full`: the method of this thesis;
- `generic`: every τ between two gateways is a generic stack task, with no kind, no partner, no
  stack change and no stack checklist (`without_stack_labels` in `bpmn/activity_graph.py`).

Prime tasks, NFC and every other change are handled the same in both, so a difference comes from
stack handling alone. `generic` is for experiments only.

## E1-S and E2-S

`uv run python -m evaluation e1s` and `e2s` (`evaluation/stacks.py`). They need no network and no
database, and score both modes against `kunci.json`:

- E1-S, per model: τ found (its two gateways), kind and side, and partner; then per stack.
- E2-S, per scenario: stack changes as (type, outer XOR, from, to); then per change type and per
  stack. For each scenario it also lists what the ablation reports instead.

The full system scores 1.0 everywhere. The key and the code have one author, so that only says
they agree. The contrast with the ablation is what the experiment shows:

- the ablation finds every τ but cannot say what it is;
- it reports no change to the structure, only its traces: tasks added or removed, branches,
  moves.

## Fixed along the way

An AND split turned into OR, or back, was reported as `SERIALIZE` or `PARALLELIZE`, which tells
the plan the steps now run in order or in parallel. OR branches can still run side by side; what
changes is which must run. It is now a relation type change (`composite.py`,
`_or_split_on_other_side`). E1 on Simple-ERP is unchanged.

## E3-S

Plan quality against reference implementations, full against ablation. Details and how to run it
again: `eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/README.md`.

- Three scenarios, one stack each, added to Simple-Cuti's own L2 (scenarios 12 to 14 of the case
  study, which are also E2-S scenarios).
- A reference implementation per scenario in `Simple-Cuti-stack-eval`, one branch each, every
  test passing. The key points were committed (tag `e3s-kunci-dikunci`) before the first plan.
- The planner runs in its own project on a clean copy of Simple-Cuti, with the L2 mapping
  imported, three times per mode and scenario (`evaluation/e3s.py`).
- The judge is the app's reviewer model, not the model that wrote the reference, and it is not
  told the mode (`evaluation/e3s_judge.py`). Scores follow the rubric of `e3-referensi-llm`, plus
  recall of the stack points.

Two bugs came out of the first trial run and are fixed:

- The planner prompt read any `branches` detail as a decision's branch records, so a plan for a
  stack change, or for PARALLELIZE, failed. Branches are now read as records only when they are.
- An unnamed decision was summarised as "New decision a decision after …".

Results (1 Dec 2026, `e3s/hasil.md`):

- v1, the impact rules as first designed, 3 runs per mode: the full method raises recall of the
  stack points from 0.29 to 0.44 (p = 0.064). It is worse in XOR-AND, where the checklist asks for
  per-branch progress that two system tasks do not need, and the planner may rule out the
  synchronisation item.
- v2, after three revisions derived from the stacks' meaning (required synchronisation items, a
  variant for blocks of system tasks, branch names in the items), 5 runs per mode: recall of the
  stack points 0.77 vs 0.30, F1 0.65 vs 0.44, both p < 0.001, with the same precision. The full
  method wins in all three scenarios.
