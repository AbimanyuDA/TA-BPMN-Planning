# M22: checklist leaks found in the E3-S plans

Goal: close the places where a plan loses a checklist item that the change needs, in ways that
hold for any project and not only for the three E3-S scenarios. Then measure how high the judge
can score at all, and run E3-S again.

## What the 15 full-mode plans show (iteration 2, planner/12)

1. **"Not applicable" because the code does not exist yet.** 45 of 223 "not applicable" answers
   in full mode (36 of 182 in generic mode) give as the reason that the screen, field or test
   "belum ada" or "belum ditambahkan", which is the reason to create it. In AND-OR every run
   rules out `ui.choice`, `api.choice` and `usecase.complete_each` this way (P16 0.3, P14 0.7).
   The reviewer never sees these reasons, only items with no answer at all.
2. **`state.sync_chosen` says "record", not "status".** XOR-AND asks for a status that waits;
   XOR-OR asks for a record of the branches chosen. All five XOR-OR runs answer it with the
   migration that creates the attachments table, and three keep the status SUBMITTED (D3). The
   item also folds two patterns into one: multi-choice (keep the choice) and synchronising merge
   (wait for it).
3. **Nothing asks the step after the block to wait.** D4, review refused while documents are
   missing, scores 0 in four of five runs. Every join implies it, for XOR-AND as well.
4. **State items have no home when the project keeps status rules in domain code.** Simple Cuti
   has no state folder, so state items reach only the db+state planner and get answered with
   migrations: 2 state steps in 15 plans. The use case planner, which holds the domain file with
   the status rules, never sees them.
5. **Only state and test items name the block's branches.** `ui.choice` does not say which
   branches to offer, and plans offer one of two (P16).
6. **Old tests of the path through the new block.** Nothing asks for them (P22).

## Changes

1. Analyst prompt: "not applicable" means the change needs nothing of that kind; code the change
   needs and the project lacks is code to create, never a reason. The reviewer gets the ruled-out
   items with their reasons and reports a reason of that kind as high, for the item's layer.
2. XOR-OR (people): `state.record_chosen` keeps which branches were chosen; `state.sync_chosen`
   becomes the status that waits until every chosen branch is done.
3. New `usecase.after_block` for XOR-AND and XOR-OR blocks people work in: the step after the
   block refuses to start while a branch of it is open. The system variants already ask for one
   transaction.
4. With no state folder in the project, the use case planner also gets the state items and the
   analyst's decisions on them, for the status rules and guards in domain code.
5. Every stack item names the branches it is about. For blocks people work in, `ui.choice`,
   `api.choice` and `usecase.after_block` cannot be ruled out.
6. `test.existing` on a formed stack: existing tests of the path that now runs through the block.

Prompt version planner/13. Item ids already in use stay.

## Then

- B: score a plan written straight from each reference implementation, to see the judge's
  ceiling.
- E3-S iteration 3 on the same three scenarios, reported as development data.
- New scenarios, keys locked before the first plan, for the claim.

## Results so far (3 December 2026)

- Changes 1 to 6 in, with tests: 683 unit and 85 integration tests pass. The τ case study key
  (`studi-kasus-tau/kunci.json`) lists the new items, as the method spec §6 now does.
- Judge ceiling (`e3s-ceiling`, `eval/results/e3s-batas-20261203-115717.json`): the oracle plan
  scores 1.000 on recall, strict recall, precision and stack recall in all three scenarios, three
  judgements each. The oracle's steps reuse the key's wording, so this is an upper bound; it shows
  the judge does not hold plans below 0.9 by itself.
- No step description in iteration 2 reaches the judge's 700-character clip (median about 210).
  The judge does not see code sketches, in either mode; left as it is so iteration 3 stays
  comparable with iteration 2.

## Held-out scenarios (chosen before any iteration 3 result was seen)

Both start from the original L2, like 12 to 14, and differ from them in variant, place or actor.
Neither was read while the checklist changes above were made.

- **15-e3s-serah-terima (XOR-AND, mixed block).** On "Disetujui" a parallel block runs "Catat
  cuti disetujui" (system, exists) and the new user task "Isi rencana serah terima" (employee).
  The decision reaches "Lihat keputusan cuti" only when both are done. Note on the new task: the
  plan names who takes over and which work is handed over.
- **16-e3s-pengganti-atau-catatan (XOR-OR, manager).** On "Disetujui" an inclusive block runs
  "Tunjuk pengganti tugas" and/or "Tulis catatan untuk tim" (both manager), then "Catat cuti
  disetujui". Note: approving needs at least one of the two.

Each gets the same protocol as 12 to 14: a task text from the BPMN only, a reference
implementation on its own branch of Simple-Cuti-stack-eval with tags for the BPMN and the
implementation, key points from that diff, and the keys locked in a tag before the first plan.
The draft BPMN lives in the scenario folder, not in the stack case study key, so E1-S and E2-S
keep their 16 models.

### Held-out preparation (3 December 2026)

- Drafts written by `e3s/buat_uji_baru.py`. The backend reads both as one formed stack: 15 as
  XOR-AND with `system_block` false (one user task in the block), 16 as XOR-OR with a τ on the
  split side only. No design change was needed.
- Reference implementations on `e3s/serah-terima` and `e3s/pengganti-atau-catatan`, Go tests
  (Postgres included) and frontend tests, typecheck and build passing. 15: status
  AWAITING_HANDOVER, `leave_handovers`, LV-020 endpoint and panel. 16: substitute and team note
  carried by the approval, at least one, stored with LV-003 in one transaction.
- Keys from the diffs, same point rules as 12 to 14: 15 has 19 points (11 core, 7 stack), 16 has
  20 (10 core, 9 stack). Locked in `e3s-kunci-uji-dikunci` at 19:16, before any plan.
- E2-S scenario 05 is also about a handover plan, but on the stack model and for recognition only;
  no E3-S plan or rule revision used it.

## Results (3 December 2026, planner/13)

Development scenarios 12 to 14, iteration 3 (`eval/results/e3s-v3-20261203-125753.json`), 15
plans per mode, full vs ablation:

| Metric | Iteration 2 | Iteration 3 |
|---|---|---|
| Stack recall | 0.768 / 0.300 | 0.815 / 0.426 (p 0.00007, δ 0.85) |
| Recall | 0.51 / 0.28 | 0.611 / 0.421 |
| Precision | 0.945 / 0.966 | 0.955 / 0.981 (p 0.10) |
| F1 | 0.647 / 0.435 | 0.738 / 0.583 (p 0.0005) |

Stack recall per scenario, full: 12 1.00, 13 0.67, 14 0.77. What is still lost on 13 and 14 is
mostly a different design that the single reference does not credit (documents uploaded with the
submission, so no review guard: D4 is 0 in all runs; columns instead of a step table: P2, P3),
small details (duplicate documents, D5/D18; the long-leave note on the form, P16), and old tests
(P22 0.30).

Held-out scenarios 15 and 16 (`eval/results/e3s-uji-v3-20261203-134048.json`), 10 plans per mode:

| Metric | Full | Ablation |
|---|---|---|
| Stack recall | 0.872 | 0.787 (p 0.033, δ 0.57) |
| Recall | 0.692 | 0.586 (p 0.031) |
| Precision | 0.982 | 0.991 (p 1.0) |
| F1 | 0.808 | 0.735 (p 0.031) |

Stack recall per scenario, full / ablation: 15 0.90 / 0.79, 16 0.84 / 0.79. The full method still
wins, by less than on the development scenarios: both held-out blocks are small and named plainly
in the task text, and the generic changes of planner/13 (no ruling out for missing code, old
tests) help the ablation as well. The ablation's clearest loss is R13 (the employee sees the leave
is not final yet): 0.0 against 0.7.
