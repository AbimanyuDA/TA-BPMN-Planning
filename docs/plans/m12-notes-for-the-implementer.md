# M12: notes for the implementer instead of "needs your attention"

Asked for after reading project plan v4 of Simple-Cuti (30 Nov 2026). The planner's output is the
plan in Markdown; turning it into code is someone else's job. Making the user settle every open
point in the BPMN before a plan can exist is more than this work covers, and it is not where the
research is (planning, and processing invisible prime tasks).

So nothing stops a plan any more, and nothing on screen asks the user to fix the BPMN first.
What the planner could not settle is written into the Markdown as notes for whoever builds the
change, who checks with the user where it matters.

## Changes

- **No blocking decisions.**
  - An ambiguous pair (is "X" the same task as "Y"?) is planned the way the diff leaves it:
    unmatched, so the old task is removed and the new one added.
  - A gateway with no single reading is planned with the planner's reading.
  - Each becomes a plan notice (`unclear_match`, `unclear_gateway`) instead of `PLAN_BLOCKED`.
    Confirming a pair or writing a gateway note in the editor still works and is still used; it
    is no longer required.
- **Generate plan** is enabled once the draft is saved, whatever pairs are undecided.
- **One notes section** (`app/plans/implementer_notes.py`) gathers, in this order:
  1. the unclear match and gateway notices;
  2. conflicts between plans;
  3. unresolved high review findings;
  4. checklist items no step covers;
  5. open questions;
  6. the call-link notices.

  Both Markdown exports render it: the single plan (`markdown.py`) and the per-service export
  (`handoff.py`, README and each service file). Open questions and high findings are no longer
  repeated in sections of their own.
- **UI.** The "Needs your attention" panels on the plan and project plan pages go. A plain,
  folded "Notes for the implementer" list shows the same notes, so they can still be read without
  downloading the Markdown. It has no warning colours and no "Revise the BPMN" button.

## Tests

- Planning a draft with an ambiguous pair or an unanswered gateway gives a plan with the matching
  notice, not `PLAN_BLOCKED`.
- The notes section: order, no echo of a missing item as a finding, open questions and high
  findings only once in the document.
- The per-service export uses the new heading and intro.
- Frontend: no attention panel; notes folded and plain; Generate plan not held back by undecided
  pairs.
