# M12: plans read by layer, with a change map

## Why

The plan groups steps into database, backend, frontend and tests, and every page called these
groups "services". Readers took that to mean business services (a leave service, an allowance
service) and expected each group to hold its own frontend and backend. They are layers of one
application, in build order. Grouping by business service gives nothing on the case study:
Simple-Cuti has one module (`internal/leave`, `features/leave`), so every step would land in one
group. Grouping by BPMN task repeats steps: one use-case step often serves most of a process
(S5 of "Tetapkan jatah tahunan" cites nine changes).

## What changes

1. **Wording.** What people read says layer, not service: the Markdown heading
   ("Langkah per lapisan" / "Steps by layer"), the zip README intro and table header, the plan
   tab, the export button and the code browser filter. Machine-read names stay as they are:
   the format id `bpmn-change-plan/service-v1`, the `service:` key in the front matter, the
   file names `database.md` and so on, and the code identifiers.
2. **Change map.** Above the steps, a table with one row per BPMN change that has steps and one
   column per layer, each cell listing the step ids. A row is named by the element's quoted name
   in the change summary, followed by the change type. Changes with no step are left out: the
   change list and the checklist coverage already show them. In the single-plan Markdown it is a
   section of its own before the steps; on the plan page it opens the Steps tab and each id links
   to its step.

The zip README keeps its change list as it is; its per-process sections do not get the table yet.

## Tests

- `test_change_map.py`: rows only for cited changes, columns only for layers with steps, step
  order kept, names taken from the summary.
- `test_plan_markdown.py`: the section sits before the steps, cells escape `|`, no section when
  there are no steps.
- `changeMap.test.ts`: the same rule on the web side.
- e2e: the tab is found by its new name.
