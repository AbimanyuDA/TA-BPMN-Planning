# M7: decisions in the diff, and no invented rules

Found while testing with Simple-Cuti (one process, answer key in `eval/ground_truth/simple-cuti/`).

## Problem

1. A new exclusive gateway is invisible to the diff when the step in front of it is new as well.
   Relation changes are only computed between activities present in both versions, so in
   "Periksa sisa cuti → ⟨Sisa cuti cukup?⟩ → Tinjau / Tolak otomatis" the decision, its condition
   (`days <= remainingDays`) and its default never reach the planner. The task on the new branch
   is reported as a bare "Added step".
2. When the diagram leaves a rule out, the agents fill it in themselves (a status, a check, a
   threshold) instead of saying it is missing.

## Changes

- `diff/decisions.py`: compare split gateways by BPMN id. A split that is new is `ADD_DECISION`,
  one that is gone is `REMOVE_DECISION`, with the gateway name, the step before it and one entry
  per branch (label, condition, default, first step). `ADD_BRANCH` / `REMOVE_BRANCH` composites
  of that gateway fold into it. Added or removed steps that are the first step of a branch say
  which branch in their summary and details.
- Checklists for both types in `rules/impact_templates.py`.
- Prompts (`planner/7`): rules come only from the BPMN and the business contracts; anything else
  the code would need goes to open questions, worded as what the BPMN should say.
- Changes panel: a decision card shows the question and its branches as a small list (condition
  or "otherwise" → first step), and the gateway is marked on the canvas.

## Checks

- Unit tests for detection, folding, branch summaries, checklists, prompt rules; frontend tests
  for the decision card and markers.
- E1 on the existing scenarios: no change where the matcher pairs the steps (see results).
- Simple-Cuti scenario 02 planned against the answer key.

## Also changed while testing

- Each analyst now sees the other changes of the same edit (`planner/8`). Analysed alone, the
  inserted "Periksa sisa cuti" looked unexplained and the analyst asked for a decision that was the
  next change.
- An added none event gets the outcome checklist, like a removed one: no code to raise it unless
  code already does.
- A use case or database step may answer a state checklist item (`plans/assemble.py`). Simple-Cuti
  keeps its status rules in the domain package and in CHECK constraints and has no state files, so
  correct guards were dropped and the reviewer asked for them again.
- Decisions are only new when no counterpart exists: same id, same question (normalised name), a
  step in front of it that had a split of the same type, or the same branch targets. Without this,
  redrawn diagrams reported every gateway as new.

## Results

- E1: identical to the 14 Oct run except `ids-regenerated-reworded` with the exact and
  Jaro-Winkler matchers, where one scenario (add-branch) now also reports the new decision whose surrounding steps the matcher
  cannot pair: change precision 0.0529 → 0.0526 (exact), 0.2075 → 0.2062 (Jaro-Winkler),
  0.2806 → 0.2786 (exact + person). Recall unchanged.
- Simple-Cuti, checked against the answer key (`eval/ground_truth/simple-cuti/`):

| Edit | Before M7 | After |
|---|---|---|
| Insert LV-005 + remove the two outcome events | 13 steps, 4 forbidden (edit migration 000001, drop REJECTED, drop reject styles), 2 required missing | 6 steps, 0 forbidden, removed events not applicable with the right reason |
| Scenario 02 (rule drawn as a decision) | – | 11 steps, 0 forbidden, 9 of 9 required; stores then rejects (LV-006) as drawn, not a 422 |
