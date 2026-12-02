# M16: invisible non-prime task (τ) in the workflow

## Why

The method has three parts (docs/metode-invisible-non-prime.md §1): recognise τ, detect what
happened to it, and turn that into plan items. All three run in the backend, but the pages hardly
show them. Specifically:

- the canvas never marks τ (`markers.ts` skips `tau:` keys);
- nothing lists the τ a process already has;
- stack changes sit among ~30 other change types, with labels like "New stack";
- the path from τ to checklist to plan step is spread over two pages;
- the ablation can only be seen by editing `.env`.

A reader, the supervisor included, cannot see where the thesis is in the app.

## What

1. **τ panel in the process workspace.** The aside gets two tabs: Changes and Invisible tasks (τ).
   The τ tab lists every stack in the diagram as it is being edited. Each entry shows:
   - its kind, its gateways and the branches of each block;
   - what it means for a case;
   - what the code has to keep true. This is the STACK_FORMED checklist for that stack, the
     obligation the τ carries even when nothing changes.

   The canvas marks every τ with a badge on the flow it sits on and a colour on its gateways.
   Clicking an entry focuses it.
2. **Stack changes first.** In the Changes tab, stack changes are listed first, under their own
   heading. Each card shows the kind before and after, and the branches per block. The canvas
   marks the gateways of a changed stack.
3. **τ trace in the plan.** A plan with stack changes gets a "τ trace" tab with one block per
   stack change, shown as a chain:

   > τ in the BPMN → what it means → what the code must keep true (checklist item and its
   > coverage) → the plan steps that do it (layer, file)

   The tab links to the stack evaluation page.
4. **Compare without τ handling.** A dialog in the Changes tab diffs the same draft again with
   `stack_handling: "generic"`. It shows:
   - the changes only the full method reports;
   - the changes only the ablation reports;
   - the checklist items that are lost without τ handling.

   No `.env` change or restart is needed.
5. **Words.** The UI names stack changes and stacks as τ ("New τ stack"), so the term in the
   thesis title is on the screen.

## Backend

- `app/diff/stack_changes.py`: `_units` becomes the public `stack_units`, so the overview and the
  changes see the same stacks.
- New `app/bpmn/stack_overview.py`: `stack_overview(process, handling) -> StackOverview`. For
  each stack it gives:
  - its gateways (outer, inner, joins), with names;
  - the τ keys and the BPMN flows they sit on;
  - its branches, per block;
  - system_block and parent;
  - obligations: `checklist_for` of the STACK_FORMED change, which is the same text the planner
    gets.

  With `handling == "generic"` the list is empty and `handling` says so.
- `POST /processes/{id}/stacks` with `{xml}` returns the overview of the given XML, so unsaved
  edits show at once.
- `DiffRequest.stack_handling: "full" | "generic" | None` overrides the setting for one diff.
- `ChangeRef.of` also keeps `parallel_branches`, `chosen_branches` and `system_block` for stack
  changes, so the trace can name the branches.

## Frontend

- `lib/api/stacks.ts`, plus `useStacks` (debounced like the live diff).
- `features/tau/`:
  - `tauText.ts`: meaning per kind, labels;
  - `TauPanel.tsx`;
  - `tauMarkers.ts` (canvas classes and badges);
  - `StackChangeDetail.tsx`;
  - `AblationDialog.tsx` with `ablation.ts` (pure compare).
- `features/plans/TauTrace.tsx` with `tauTrace.ts` (pure), plus the new tab in `PlanPage.tsx`.
- `BpmnCanvas` gets a `badges` prop that uses bpmn-js overlays.
- A τ colour token (`--color-tau*`), used for every τ on every page.

## Tests

- Backend:
  - overview of each kind (XOR-AND, XOR-OR, AND-OR), with flows, joins, branches per block and
    obligations;
  - nested parent;
  - generic handling;
  - the studi-kasus model gives three stacks, one of each kind, over 8 τ;
  - API: stacks endpoint;
  - diff override reports no stack change with generic.
- Frontend:
  - `tauTrace` and `ablation` (pure);
  - `tauMarkers`;
  - TauPanel rendering;
  - the plan tab, which only appears for plans with stack changes;
  - ChangesPanel ordering.
