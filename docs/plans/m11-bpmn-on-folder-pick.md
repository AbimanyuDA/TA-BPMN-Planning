# M11: finding the BPMN when the folder is picked

Asked for after running the app on Simple-Cuti: a new project only checked its folder, and the
BPMN files were looked for later, one process at a time, in "Add process". The user wants to see
right away whether the folder holds BPMN, and to upload it when it does not.

Decisions (2026-11-30):

- the processes found are listed as a checklist on the new project form, all ticked; the ones
  left ticked are registered together with the project;
- the upload is always there, and becomes the main action when the folder holds no BPMN;
- an uploaded file is kept in the database only, as "Add process" already does. The planner still
  never writes to the project folder.

## Changes

- **Scan before the project exists.** `GET /api/v1/fs/bpmn-files?path=<absolute folder>`, behind
  the same loopback guard as the folder browser. The folder goes through `resolve_project_root`,
  so the scan refuses exactly what creating the project would refuse (missing folder, a file, the
  home folder or a disk root). The walk itself is `find_bpmn_files`, unchanged.
- **Level on every process found.** `BpmnProcessInfo.level` is `detect_level(path, id)`, the rule
  that registering the process already applies, so the form shows the L0–L3 a process will get.
  `GET /projects/{id}/bpmn-files` gains the field too.
- **New project form.** A "BPMN processes" section under the folder field. It scans the folder
  400 ms after the path stops changing (only absolute paths), lists every process as a checkbox,
  lists files that cannot be used with the reason, and takes one or more `.bpmn` uploads. Changing
  the folder ticks everything again; uploads stay.
- **Registering.** After the project is created, the ticked processes are added one by one
  through the existing `POST /projects/{id}/processes`. The project page opens either way; if some
  failed, it shows which and why, and "Add process" is there to retry them.

## Not in scope

- Writing uploaded files into the repository.
- Watching the folder for BPMN added later; "Add process" still scans on demand.

## Tests

- Backend unit (`test_fs_api.py`): processes with their level, empty folder, folder too broad,
  missing folder, remote client refused.
- Frontend (`NewProjectPage.test.tsx`): processes found are ticked and registered after the
  project; unticked ones are not; no BPMN found puts the upload first and uploaded processes are
  registered as uploads; a failed registration still opens the project and is reported there.
