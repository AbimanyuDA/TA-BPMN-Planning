# M19: a plan page that reads like a tool, not a template

## Why

Looking at plan v2 of the τ case study, the user found the Diagram tab untidy and the page as a
whole generic. What was actually wrong:

- **The diagram is the one saved with the plan.** v2 was planned from the draft written by
  `studi-kasus-tau/buat.py`. The layout the user tidied on the canvas went into the draft later,
  and became plan v5. The tab is right to show the old picture, but nothing on the page says so.
- **The canvas did not show where it starts and ends.** The view used the editor's "readable"
  fit (never below 60 %, starting at the top left), so in a 720 px column the diagram was cut off
  on the right and bottom without a hint. The canvas was white on a white page, with no frame,
  no zoom buttons and no way to see the whole process.
- **τ badges kept their full size** while the diagram was scaled down, so they covered flows.
- **The main tabs were pills.** The lab kit says page tabs are 16 px text with a 3 px brand
  underline; pills are for small toggles such as After / Before.
- **The plan facts were a row of loose fragments** ("Complete 10 steps for 5 changes 15
  addressed · 3 not applicable · 0 missing 2 Dec 2026, 21:13 …") with no labels.
- **Below the canvas,** a dashed hint box with an icon, a detail card, and a list of tag +
  long sentence, each in its own card, with no tie to the canvas.

## What

Diagram tab:

- One framed viewer: a toolbar (After / Before, legend, zoom out, zoom in, fit, full screen),
  the canvas on gray-25 so the white pool stands out, and an inspector strip under it that
  shows the selected element or, when none is selected, one line on how to select.
- The view fits the whole diagram on load and on "Fit"; zoom buttons step by 20 %.
- Full screen uses the browser's Fullscreen API on the frame and fits again after the change.
- A caption above the frame: the diagram is the one saved with the plan on <date>, and later
  edits to the draft do not change it.
- The change list becomes a table: kind, element, what changed. A row is a button that selects
  the element; the row of the selected element is highlighted.
- τ badges scale down with the diagram, to 80 % at most.

Plan page:

- Main tabs use a new `Tabs` component (underline, kit style), sharing the keyboard handling
  with `SegmentedTabs`.
- The plan facts become a labelled strip: Status, Steps, Checklist, Made, Process.

Out of scope: the layout inside stored plans (they keep the BPMN they were made from) and the
wording of change summaries, which the diff module writes.

## Tests

- `BpmnCanvas` keeps its contract; the stand-in in the tab test gains the new handle methods.
- Tab: toolbar has zoom and fit buttons; the caption names the saved date; the change table
  selects an element and marks its row; existing cases keep passing.
- `Tabs`: arrow keys move and select, the selected tab has `aria-selected`.
- e2e `plan.spec.ts` still finds tabs by role and name.
