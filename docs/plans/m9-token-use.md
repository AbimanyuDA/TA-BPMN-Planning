# M9: spending fewer model tokens per plan

Asked for after the Simple-Cuti runs, where one plan cost 35–87k input and 34–75k output tokens.

## Where the tokens went

From the run traces of scenarios A, 02 and 03 (`run.trace`, per node):

| Agent | Calls | Input | Output |
|---|---|---|---|
| analyst (one call per change) | 1–9 | 8–52k | 1–5k |
| planner (four layer groups, plus a fix round) | 6–7 | 21–45k | 29–62k |
| reviewer (twice when a fix round runs) | 2 | 5–8k | 5–11k |

Output dominates, and output is the expensive side of the price list. Most of it is the planner's
code sketches, and the fix round rewrites a whole layer group (up to 22k output tokens in one
call) for one finding. Gemini 3 thinks before answering by default and bills that as output too;
nothing set how much it may think.

## Changes

- **Thinking per role** (`THINKING_FAST`, `THINKING_PLANNER`, `THINKING_REVIEWER`): minimal for the
  analyst, low for planner and reviewer, `default` to leave it to Gemini. Passed as
  `thinking_level` to Gemini only.
- **Thinking counted apart**: `Usage.thinking_tokens` from `output_token_details.reasoning`,
  carried into every trace entry and the run; the Agent trace tab shows it.
- **No call for a bare event**: an added, removed, inserted or moved event without a note gets its
  checklist marked not applicable without asking the analyst (it would answer the same every time).
  A note on the event still sends it to the analyst.
- **Short sketches** (`planner/11`): at most about 30 lines, a repeated pattern shown once.
- **No second run for the same input**: a plan records a fingerprint of its baseline and draft
  hashes, code snapshot, mapping states and links, decisions, gateway notes, prompt version,
  models, language and budget. Asking again with all of that unchanged returns `PLAN_UNCHANGED`
  (409) with the earlier plan; the page offers to open it, or to make it again on purpose
  (`force: true`).

## Not done, and why

- Rewriting only the changed steps in the fix round would cut the largest single cost, but needs
  steps to keep ids across rounds and a merge; left for later.
- A hard output cap per call risks cutting a JSON answer in half, which fails the whole call and
  costs more.
- One analyst call for several changes would save repeated context, but mixes their reasoning;
  measure first.

## Checks

Unit tests for thinking settings per role and provider, thinking-token accounting, the skipped
analyst call, prompt rules; an API test that a second identical request spends nothing, a changed
mapping plans again, and `force` plans again.
