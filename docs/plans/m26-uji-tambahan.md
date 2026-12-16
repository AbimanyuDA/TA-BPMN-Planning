# M26: a second held-out test of the frozen iteration 5 planner

## Why

Iteration 5 was better than the XML text on scenarios 19 and 20 (F1 0.905 against 0.629, p =
0.0007), but that rests on two scenarios, and neither has an AND-OR stack. This test asks the same
question on three new changes, one per stack kind, with nothing in the planner changed.

## What stays fixed

- The planner, impact rules, judge and scoring are the files listed in
  `eval/results/beku-planner-15.sha256`. Checked on 14 December 2026: all 40 files match. They are
  checked again right before the first plan, and the result goes in the run log.
- Model `gemini-3.8-flash` for planning and judging, five plans per mode and scenario, the four
  modes of iteration 5 (full, generic, text, elements), plans under `plans/v5/`.
- No rule, prompt or checklist is changed because of anything seen in 21 to 23. If something looks
  wrong it is written down here, not fixed.

## The three scenarios

All start from the original L2 "Permintaan cuti", like 12 to 20, and are written by
`e3s/buat_uji_baru.py`. None of the activities appears in 12 to 20.

| Scenario | Stack | Change |
|---|---|---|
| `21-e3s-peninjau-pengganti` | XOR-OR | When the manager is unavailable, the request is reviewed by a substitute manager, HR, or both, instead of the usual review |
| `22-e3s-cuti-atasan` | XOR-AND | A manager may request leave; before review the manager names a substitute and HR verifies the leave, both required |
| `23-e3s-kembali-kerja` | AND-OR | After approval, leave over 5 days needs a return report and an HR attendance record; shorter leave is confirmed by the employee, the manager, or both |

Each gets a reference implementation on `~/Project/Simple-Cuti-stack-eval` (branch `e3s/<name>`,
tags `e3s-<name>-bpmn` and `e3s-<name>-impl`), its key is written from the diff with the same point
rules as 12 to 20, and all three keys are locked at tag `e3s-kunci-uji4-dikunci` before the first
plan of any of them.

## Analysis, fixed before the first plan

- **Main question:** is F1 of full mode higher than F1 of plans written from the XML text, on 21 to
  23 together? 15 plans against 15, Mann-Whitney U, two-sided, 0.05, with Cliff's delta.
- **Also reported:** full against generic and against elements, with Holm's correction over the
  three p-values; recall of core points and of stack points; each scenario on its own; tokens and
  seconds per plan.
- **Secondary:** 19 to 23 pooled (25 plans per mode), the same tests. Reported after the main
  question, never in its place.
- **Wording:** "better" only if the mean is higher and the main test is below 0.05. A higher mean
  without that is "higher, not proven". A lower mean is reported as lower. Every result is reported,
  whichever way it goes.
- **Plans:** all that finish are judged once and counted. Only a run that ended without a plan is
  repeated, and the number of repeats is reported.

## Known limits

- The same model (Claude) designs the scenarios, writes the reference implementation and the key.
  The judge is another model, but the same one as the planner.
- Still one process of one application.

## Run log

- **14 Dec 2026, reference implementations.** All three built and tested with a throwaway
  Postgres 17 (Go tests including the Postgres ones, frontend typecheck and vitest), each also run
  end to end through the API, and 22 and 23 in the browser.
  - 21 `e3s-peninjau-pengganti-impl` = `5918fc2`, 22 `e3s-cuti-atasan-impl` = `34f5925`,
    23 `e3s-kembali-kerja-impl` = `6603e96`.
  - While writing 23 a race was found in 21 and 22: two branches saved at the same moment each saw
    the other still open, so the block never closed (22 stuck in PREPARING, 21 stuck in
    SUBMITTED with every branch approved). Both were fixed with a test that reproduces it, in a
    follow-up commit on the branch, and the `-impl` tags were moved to it. This happened before
    any key was written and before any plan; the tags were never shared (the repo has no remote).
- **14 Dec 2026 12:35:37 +0700, keys locked.** `e3s-kunci-uji4-dikunci` = `8dafba2` on branch
  `e3s/kunci`. 21: 20 points (14 core, 8 stack); 22: 21 points (15 core, 7 stack); 23: 24 points
  (19 core, 10 stack). No plan of 21 to 23 existed at that time.
- **14 Dec 2026 12:37, full and generic plans.** Frozen planner checked first (40 of 40 hashes
  match). 30 plans, 5 per mode per scenario, all finished on the first try, none repeated. Mean
  per plan: full 199,969 tokens and 180.0 s, generic 174,365 tokens and 159.2 s.
- **14 Dec 2026, text and elements plans.** 30 plans, 5 per mode per scenario, no failed group,
  none repeated. Mean per plan: text 85,296 tokens and 78.6 s, elements 42,641 tokens and 80.7 s.
- **14 Dec 2026, judged and scored.** 60 of 60 plans judged once, none repeated. Result file
  `eval/results/e3s-uji-tambahan-v5-20261214-075926.json`.
  - Main question, F1 full against text on 21 to 23: 0.920 against 0.848, p = 0.101, Cliff's
    delta 0.36. Higher, not proven.
  - F1 full against generic 0.909: p = 0.228 (Holm 0.228), delta 0.26. Against elements 0.828:
    p = 0.0036 (Holm 0.011), delta 0.63, better.
  - Recall of stack points: full 0.827, generic 0.741, text 0.680, elements 0.539. Core points:
    0.850, 0.819, 0.743, 0.689.
  - Per scenario F1 (full / generic / text / elements): 21 0.835 / 0.900 / 0.785 / 0.794,
    22 0.967 / 0.884 / 0.825 / 0.772, 23 0.959 / 0.942 / 0.936 / 0.918. In 21 generic is
    higher than full.
  - The plans without the graph did much better here than on 19 and 20 (text 0.848 against
    0.629), so the gap shrank.
  - Secondary, 19 to 23 pooled (25 per mode): F1 full 0.914, generic 0.819, text 0.761,
    elements 0.690. Full against text p = 0.0005 (Holm 0.001), delta 0.57; against generic
    p = 0.0017, delta 0.52; against elements p < 0.0001, delta 0.75. Recall of stack points
    0.773 / 0.485 / 0.457 / 0.343.
  - The website shows 21 to 23 as their own part ("uji tambahan") with the same numbers.
- **15 Dec 2026, book.** Results written into the thesis book (Bab 1, 3, 4, 5, abstract, appendix
  A and C), including the non-significant main test. Book tables come from
  `evidence/skrip/uji_baru.py`; in its per-plan means scenario 21 full F1 rounds to 0.834.
