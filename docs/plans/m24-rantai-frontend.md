# M24: the frontend chain, then two new held-out scenarios

Goal: raise recall in the api, ui and test layers with rules that hold for any web project, then
measure on scenarios no rule was revised against.

## What the iteration 3 plans show (planner/13, full mode, scenarios 12 to 16)

Precision is 0.966; recall (0.643) holds F1 back. By layer: db 0.83, state 0.76, usecase 0.71,
style 0.70, ui 0.58, test 0.55, api 0.49. The points missed most follow one pattern: the plan
reaches the backend and stops before the screen.

1. **Frontend client.** Only 7 of the 15 development plans touch `frontend/lib/api.ts`; K9 scores
   0 in every run. The index puts the client in the api layer, where the planner writes handlers.
2. **Component tests.** 6 of 15 plans have one, against 15 of 15 with backend tests. K13, R19 and
   G20 score 0 in every run, P23 0.1.
3. **Reading the new data.** Nothing asks for the response fields or read endpoint a screen needs
   to show what a step stored: K7 0, R11 0.4, G12 0.3, D11 0.4.
4. **Error codes.** Every new rule brings an error the screen has to show; D12, P15, R10 and G11
   average about 0.5.
5. **Status labels.** A new status has to be named wherever lists and panels show the status:
   D16 0.2, P18 0.4, R13 0.7.

None of these is about the stack itself; each applies to any step a person performs or sees.

## Changes

`app/rules/impact_templates.py`:
- user step: `api.client`, `api.errors`, `ui.status_label`, `test.ui`;
- service step: `api.read`, `api.client`, `test.ui`;
- stacks people work in (XOR-AND, XOR-OR, and so AND-OR): `api.client`, `test.ui`;
- stacks only the system works in: `api.read`, `ui.result`, `test.ui`.

No item becomes required: a project without a frontend can still answer "not applicable".

## Measure

1. Iteration 4 (planner/14) on scenarios 12 to 16, full and generic, 5 runs each. 15 and 16 were
   looked at to find the pattern above, so from here on they are development data.
2. Two new held-out scenarios, 17 and 18, built like 15 and 16: a stack kind each, a reference
   implementation on Simple-Cuti-stack-eval, the task text, and the key locked with a git tag
   before the first plan. No rule changes after that tag.
3. Full, generic, text and elements on 17 and 18, 5 runs each, judged with the same judge.

Status (8 December 2026):

- 17 `e3s-cuti-mendadak`: XOR-AND before the review (urgent reason and backup colleague).
  Reference on branch `e3s/cuti-mendadak`, tags `-bpmn` and `-impl`; key 20 points, 13 core,
  7 stack.
- 18 `e3s-tindak-lanjut-keputusan`: AND on the approve branch (emergency contact) and OR on the
  reject branch (suggested dates). Branch `e3s/tindak-lanjut-keputusan`; key 23 points, 16 core,
  10 stack.
- Both keys locked in tag `e3s-kunci-uji2-dikunci` on `e3s/kunci` before any plan of 17 or 18.
  `e3s.HELD_OUT` now names 17 and 18; 15 and 16 stay as `HELD_OUT_V3`.

Incident, 9 December 2026: the first v4 attempt ran the development and held-out scenarios as two
runs at once on the same evaluation process. Each run saves its scenario's draft on that process
and the planner reads it again when a plan starts, so the runs swapped drafts under each other.
12 generic plans carried another scenario's draft hash, and the others cannot be shown clean
because the draft is read again per plan. All v4 plans and judgements were set aside and made
again in one sequential run. Guards added so it cannot happen again:

- `evaluation/runlock.py`: an flock per process; a second run on the same process stops at once.
- `e3s.check_draft`: every plan's `bpmn_to_hash` must be the hash of its scenario's draft.
- `e3s_plain` takes the draft text from the scenario folder instead of the shared process.

The v3 runs were sequential (file times do not overlap), so the v3 results stand.

## Book

Iteration 4 replaces iteration 3 in the plan-quality tables, with iterations 1 to 3 kept as the
history; the held-out results come from 17 and 18 only.
