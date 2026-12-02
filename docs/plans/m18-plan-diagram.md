# M18: the BPMN before and after, on the plan page

## Why

A plan lists its BPMN changes as text ("Inserted 'Tandai di kalender tim' between ..."). A reader
has to rebuild the picture in their head before they can check whether the steps fit the change.
The supervisor asked for the picture itself: the diagram before and after, with the new and
changed parts coloured, so one can see where the change is and follow it to the steps.

The plan cannot draw this today. It keeps only the hashes of the two BPMN versions, and the draft
is overwritten each time it is saved, so an older plan no longer has its "after".

## What

A **Diagram** tab on the plan page, right after Overview.

- Two views of one canvas: **After** (the draft the plan was made for) and **Before** (the
  baseline). After opens first.
- Colours, the same as in the process workspace:
  - green: new (a task added or inserted, a new decision);
  - amber: changed (renamed, moved, another lane or type, a gateway whose branches or stack
    changed);
  - red, on Before only: removed (a task or decision that is gone);
  - purple: the gateways of a τ stack that formed or changed, with the τ badges on their flows.
- A legend with the count of each colour, and a note when Before has removed elements.
- Clicking a coloured element lists the changes at that element and the plan steps that serve
  them, each linking to the step. Clicking an uncoloured element says nothing changed there.
- Below the canvas, every change of the plan. Clicking one selects its element and centres the
  canvas on it.

## Backend

- When a plan is saved (a new plan, a project-run plan or a revision), the baseline and draft XML
  are stored on the plan node, but only if their hashes still match the plan's. They are kept
  out of the plan JSON so the plan stays small.
- `GET /plans/{id}/bpmn` returns `{before, after}`. For a plan made before this change, the
  process's current baseline or draft is returned when its hash matches the plan's. Otherwise the
  value is null and the page says the diagram was not kept.
- `ChangeRef` keeps `old_key` and `new_key`, the BPMN ids of the element before and after, so the
  page can colour them. Old plans have neither. For those, the page uses the ids it can still
  read from the details (gateway, element, outer and inner gateways).

## Frontend

- `features/plans/planDiagram.ts` (pure):
  - `planMarkers(changes)` gives the markers for After and for Before;
  - `changesAt(changes, side, id)` gives the changes at one element;
  - `stepsServing(plan, changeIds)` gives the steps that serve those changes.
- `features/plans/PlanDiagramTab.tsx`: the canvas in view mode, the Before/After switch, the
  legend, the selected element's changes and steps, and the change list.
- `BpmnCanvas` gets a `removed` marker. τ badges come from `tauMarkers` over `getStacks`, as in
  the process workspace.

## Tests

- Backend:
  - `ChangeRef.of` keeps both keys;
  - integration: a plan's BPMN is returned after the draft has changed again;
  - an old plan falls back to the current version when the hash matches, and gets null when it
    does not.
- Frontend:
  - `planDiagram` (pure): added, changed, removed and stack markers, changes at an element, and
    the steps that serve them;
  - the tab renders the legend, switches views, shows a clicked element's changes and steps, and
    says so when the diagram was not kept.
