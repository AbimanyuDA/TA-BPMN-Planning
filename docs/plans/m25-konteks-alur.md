# M25: the planner reads the flow, the notes and the code it has to change (iteration 5)

Iteration 4 added the frontend chain to the checklists. F1 on scenarios 12 to 16 stayed the same
(0.766 to 0.767), and on the held-out scenarios 17 and 18 the full method (0.513) was not better
than a model reading the XML diff (0.577, p = 0.73). This milestone starts from why.

## What went wrong in iteration 4

Found by rendering the real prompts of scenarios 12 to 18 with a recording model (no API) and by
reading the judge's reason for every lost key point.

1. **Notes on an added XOR decision are dropped.** `ADD_BRANCH` keeps them in
   `details["decision"]["notes"]` and `change_lines` never prints those. In scenario 17 the rule
   that decides the choice appears in no prompt of the full method. The XML diff contains it.
2. **The reviewer reads no notes.** It reports limits the business wrote as invented rules.
3. **The analyst rules out work the change needs.** The small model answers "existing styles are
   enough" or "not implemented yet": `style.screen` 57 of 70, `ui.status_label` 56 of 70,
   `test.ui` 46 of 115, `ui.progress` 19 of 20.
4. **No agent sees the flow.** The graph finds the changes, but the planner only gets their
   summaries, so it cannot tell what happens before and after a new step.
5. **High findings without a layer are ignored**, so nobody fixes them.
6. **Files are missing from the evidence**: the status labels, the test double of the store, the
   client's tests. The baselines get every mapping link; the full method gets those of the
   affected tasks only.
7. **Half points for missing detail**: who may act, limits, the status guard, the trace event.

## Changes

| | Change | Modes |
|---|---|---|
| A | Print the notes of a decision | full, generic |
| B | The flow of the new version, from the activity graph, for analyst, planner and reviewer. The meaning of each τ is shown in full mode only | full, generic |
| C | Rules for reading the flow: who waits for whom, and who evaluates a condition | full, generic |
| D | More checklist items that cannot be ruled out, when the project has that layer | full, generic; stack items full only |
| E | The analyst uses the planner model | full, generic |
| F | The reviewer reads notes and flow; a finding without a layer goes to the layers of its steps | full, generic |
| G | Evidence: every mapping link of the process, and files beside the cited ones | all four |
| H | A step names permission, limits, guard, event and refusal | all four |
| I | The layer groups are written one after the other, each reading the steps before it | all four |
| J | A system step asks where its result is stored (`db.result`) | full, generic |
| K | The plan has to make every step name and note true; a history entry is not enough | all four |

I and J came from the first two pilot plans (`pilot-v5a`, stopped there and not judged). In scenario
13 the database group called the new status `PENDING_ATTACHMENTS` and the use case group
`WAITING_ATTACHMENTS`; the endpoints and their tests differed too, because the four groups were
written at the same time. In scenario 12 nothing asked where the system step keeps its result.

K came from `pilot-v5b` (one plan per scenario, mean F1 0.807 against 0.695 in v4). Scenario 12 fell
to 0.375: its note says a calendar shows approved leave to everyone, and the plan only logged that
the calendar was marked.

G, H, I and K are not about the graph, so the baselines get them too. Otherwise the comparison would
measure prompt work instead of the representation.

The rules are general. None names a task, file, status or field of a scenario.

## Order of work

1. Tests first, then A to K. `PROMPT_VERSION` becomes `planner/15`.
2. Render the prompts again without API: every note, the flow and the missing files must arrive.
3. Pilot on 12 to 18 only, kept apart from the final plans. These seven are development data now:
   the failures of 17 and 18 were read for this milestone.
4. Freeze the rules. Then write scenarios 19 and 20 with their reference implementation, and lock
   their keys with a git tag before the first plan.
5. Run all four modes on 12 to 20, five plans each, one run at a time. Report 19 and 20 apart.

Every result is reported, whichever way it goes. The claim about new changes rests on 19 and 20.

## Pilots and freeze

| Pilot | Plans | Result |
|---|---|---|
| `pilot-v5a` | 12 and 13, one each | stopped, not judged; led to I and J |
| `pilot-v5b` | 12 to 18, one each | mean F1 0.807 (v4: 0.695); 12 fell to 0.375; led to K |
| `pilot-v5c` | 12, 13, 16, 17, two each | 12: 0.54 and 0.96; 13: 0.87, 0.90; 16: 0.90, 0.84; 17: 0.93, 0.89 |

Scenario 12 still varies a lot: one of its two plans builds no way to read the calendar. It was left
so, because another rule for it would fit the development scenarios and nothing else.

The rules were frozen on 10 December 2026, 16.28 WIB, before scenarios 19 and 20 were written. The SHA-256 of every
file that shapes a plan or its score is in `eval/results/beku-planner-15.sha256` (list hash
`5a81ed987446f5a6`). Pilot plans are not part of any v5 score.

## Analysis of 19 and 20, fixed before their first plan

Written on 10 December 2026, after the keys were locked (tag `e3s-kunci-uji3-dikunci`, 16.39 WIB) and
before any plan of 19 or 20 existed.

- **Main question:** is F1 of full mode higher than F1 of plans written from the XML text? Five plans
  per scenario and mode, so 10 against 10, Mann-Whitney U, two-sided, 0.05, with Cliff's delta. Text
  is the comparison because it was the strongest baseline in v3 and v4.
- **Also reported:** full against elements and against generic, with Holm's correction over the
  three p-values; recall of core points and of stack points; every scenario on its own.
- **Wording:** "better" only if the mean is higher and the main test is below 0.05. A higher mean
  without that is "higher, not proven". A lower mean is reported as lower.
- **Cost:** tokens and seconds per plan for each mode, next to the number of changes a reader has to
  go through in E2-S. A better plan that costs more is reported as both.
- **Plans:** all that finish are judged once and counted. Only a run that ended without a plan is
  repeated, and the number of repeats is reported.
- 12 to 18 are development data. Their v5 scores show what the rules reach on changes they were
  revised on, and are never pooled with 19 and 20.

## Known limits

- Planner and judge are the same model (`gemini-3.8-flash`), and the keys come from a reference
  implementation written by another model. Both belong under threats to validity.
- All scenarios change one process of one application.

## Run log

- 10 December 2026: the laptop slept from 19.40 to 20.19 WIB during the run on 12 to 18. One model
  call was cut off, so plan 5 of scenario 18 in full mode ended as partial. It is judged and counted
  like the others, as the rule above says. No plan of 19 or 20 existed yet.
- The laptop also slept from 18.53 to 19.09, 21.21 to 22.01 and 23.07 to 00.17 WIB. All 140
  plans of 12 to 18 finished, and no plan without the graph lost a layer group. Plan 4 of scenario 14
  in elements mode took 397 seconds, probably because of the sleep, so its time is not typical.
- 11 December 2026: the run on 19 and 20 took from 00.57 to 02.31 WIB. The laptop did not sleep. All 40
  plans are complete, none was repeated, and the frozen files were unchanged afterwards.

## Results

Held-out scenarios 19 and 20, 10 plans per mode (`eval/results/e3s-uji-v5-20261210-193052.json`):

| | Full | Generic | Text | Elements |
|---|---|---|---|---|
| F1 | 0.905 ± 0.081 | 0.684 ± 0.051 | 0.629 ± 0.209 | 0.482 ± 0.254 |
| Recall | 0.838 | 0.522 | 0.490 | 0.362 |
| Precision | 0.996 | 0.994 | 0.902 | 0.758 |
| Recall, core points | 0.827 | 0.485 | 0.450 | 0.292 |
| Recall, stack points | 0.693 | 0.102 | 0.123 | 0.050 |
| F1, scenario 19 | 0.906 | 0.663 | 0.494 | 0.244 |
| F1, scenario 20 | 0.905 | 0.704 | 0.765 | 0.720 |
| Tokens per plan | 136,779 | 124,313 | 76,183 | 38,597 |
| Seconds per plan | 163 | 151 | 96 | 82 |

**Main question: yes, the full method is better than plans from the XML text** (p = 0.0007, Cliff's
delta 0.91). It is also better than generic and elements (p = 0.0006 each after Holm, delta 0.99). On
its own, scenario 19 gives p = 0.012 and scenario 20 p = 0.046 against text, with 5 plans each.

It costs 1.8 times the tokens and 1.7 times the time of a text plan. In E2-S a reader goes through 88
items from the labelled graph and 2,729 from the XML text.

Development scenarios 12 to 18, 35 plans per mode
(`eval/results/e3s-pengembangan-v5-20261210-175735.json`): F1 full 0.873, generic 0.778, text 0.689,
elements 0.637. Scenario 12 is still weak (full 0.669, generic 0.772), and in 15 and 16 full and text
are level.

Looked at after the results, so not part of the fixed analysis:

- The graph without τ labels is not shown to be better than the text on 19 and 20 (0.684 against
  0.629, p = 0.60). The gain needs the labels and the stack checklist that depends on them.
- In scenario 19, two of the five text plans and all five elements plans put the preparation into the
  leave request form, before the approval. Without those two text plans the text mean is
  0.725 and full is still higher (p = 0.002).
- The weakest full plans (19 plan 4, 20 plans 4 and 5) add no waiting status, so the block has nothing
  to close. This is the main thing left to improve. It needs new held-out scenarios, because 19 and
  20 have now been read.

The full method differs from text in more than the graph: the change list, checklist, analyst and
reviewer work on top of it. The result is about the whole method.
