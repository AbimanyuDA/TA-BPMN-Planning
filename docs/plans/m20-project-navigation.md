# M20: navigate a project from the sidebar, go back from any page

## Why

The sidebar held "New project" and one link, Projects. To reach a plan the user went
Projects → project → process → plan through cards on each page, and the only way back was the
breadcrumb above the title, which grew to four or five links. There was no back button, and no
place that showed where the page sits in the project.

The user chose (2026-12-03): the sidebar shows the open project as a tree, and a back link with a
short context line replaces the breadcrumb.

## What

Sidebar:

- Outside a project (project list, new project): "New project" and the list of projects.
- Inside a project, which is found from the route (project, process, plan, project plan, code,
  evaluation pages):
  - a project switcher at the top: a button with the project's name and folder that opens a
    panel of every project (the open one checked), "All projects" and "New project". It replaced
    a native select, whose menu is drawn by the OS and cannot follow the kit. Arrow keys move
    through the panel, Esc closes it and returns focus;
  - links: Overview, Process map, Code;
  - Processes: a tree that follows the call activities (L0 → L1 → L2 → L3). Processes no other
    process calls are roots, ordered by level and name. Each process links to its workspace and can
    be opened to show its children and its plans, newest first. At most five plans are shown,
    then "Show all".
  - Project plans, newest first, when there are any.
  - The open process and its ancestors are expanded; the open process and the open plan are
    marked as current.

Page header:

- `crumbs` is replaced by `back` ("← Permintaan cuti") and an optional `context` line above the
  title (such as "L2 · Lifecycle · Simple Cuti (studi kasus τ)").
- Back targets: project → all projects; process → the process that calls it, else the project;
  mapping → its process; plan → its process; project plan, code, evaluations, process map →
  the project.

## Code

- `features/navigation/processTree.ts` (pure): `buildProcessTree`, `ancestorsOf`, `callerOf`.
- `features/navigation/useNavContext.ts`: the project, process and plan of the current route.
- `features/navigation/ProjectNav.tsx`, `ProcessTreeNav.tsx`, `WorkspaceNav.tsx`.
- `components/layout/PageHeader.tsx`: `back` and `context` props.

## Tests

- `processTree`: roots and children from links, order, a cycle does not loop, ancestors, caller.
- `ProjectNav`: the tree expands to the open process, its plans link to their pages, the current
  plan is marked, "All projects" links home.
- `PageHeader`: the back link names and targets the parent.
