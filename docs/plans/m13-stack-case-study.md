# M13: case study with stacked branching

Step 4 of `docs/metode-invisible-non-prime.md` §10. Simple-Cuti has no invisible task at all, so
the stack labels, the stack changes and their checklists (steps 1 to 3) cannot be seen in the app
or measured. This adds one process model that holds all three stacks, a set of changes to it, and
the answer key for each, written from the BPMN's meaning and not from the planner's output.

## The model

`CUTI-L2-PERMINTAAN`, the same process id as Simple-Cuti's L2, so it can be opened as a draft of
the real process. Each stack is one level deep, and there is no skip and no gateway-to-gateway
connector in it, so what is measured is the stacks alone (spec §8).

| Stack | Outer XOR | Blocks |
|---|---|---|
| XOR-OR | "Jenis cuti?" | annual: check the balance; special: one or more documents (OR) |
| AND-OR | "Lebih dari 5 hari?" | long: HR check and a stand-in, both (AND); short: tell the team and/or hand over work (OR) |
| XOR-AND | "Cuti disetujui?" (`GW-LV-DECISION`) | approved: record it and mark the team calendar, both (AND); rejected: record the rejection |

## Scenarios

Twelve, each a baseline and a draft:

- Simple-Cuti's own L2 to the model (three stacks formed);
- per stack: type changed, branch added or removed, dissolved by a task put in front of the
  block, combined into or split out of AND-OR;
- a rename inside a block, where no stack change is right.

## Files

`eval/ground_truth/simple-cuti/studi-kasus-stack/`:

- `buat.py` writes every BPMN (with diagram layout, so each opens in the editor) and
  `kunci.json`, from one description of the model and the edits. Standard library only.
- `kunci.json` is the answer key:
  - per model, its stacks (kind, outer gateways, block gateways), for E1-S;
  - per scenario, the expected stack changes as (change type, outer gateway), for E2-S.
- `README.md` explains the model and each scenario in words.

## Checks

- Every file parses with the planner's parser.
- Each gateway pair in the key exists in its model.
- A sanity run of the planner's diff over the scenarios. This is not the experiment, which is
  step 5, but it shows whether the model and the key agree with the code before anything is
  measured.
