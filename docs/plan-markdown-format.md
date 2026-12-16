# Plan Markdown per layer: the format

The planner exports a plan as Markdown split by layer (database, backend, frontend, tests), so
that a person or a program can build each part of the change. This page is the contract for any
program that reads these files. Format id: `bpmn-change-plan/service-v1`.

The layers were first called services, and the machine-read names keep that word: the format
id, the `service:` key in the front matter and the file names. Only the text people read says
layer. These are layers of one application, not business services.

## Where to get it

| What | Endpoint | Page |
|---|---|---|
| One process plan, one file | `GET /api/v1/plans/{id}/markdown` | plan page → Markdown |
| One process plan, per layer | `GET /api/v1/plans/{id}/export.zip` | plan page → Per layer (.zip) |
| Whole project, one file | `GET /api/v1/project-plans/{id}/markdown` | project plan page → Markdown |
| Whole project, per layer | `GET /api/v1/project-plans/{id}/export.zip` | project plan page → Per layer (.zip) |

## The zip

```
README.md      what the plan is, the order to build in, the notes for the implementer, one line per layer
database.md    only the layers that have steps get a file
backend.md
frontend.md
tests.md
```

Layers are decided from each file's path first and its layer second, the same rule the web
pages use: migrations and `.sql` files are `database`, test files are `tests`, then the top
folder (`frontend/`, `web/`, `client/` … or `backend/`, `server/`, `api/` …), then the layer
(`ui` and `style` are frontend, everything else backend). Files are listed in build order:
**database → backend → frontend → tests**.

## A layer file

````markdown
---
format: "bpmn-change-plan/service-v1"
service: "backend"
project: "Simple Cuti"
source: "Project plan v2"
created: "2026-11-11T13:47:00+00:00"
language: "id"
files:
  - path: "backend/internal/leave/application/service.go"
    action: "modify"
    steps: ["JATAH-L3-TETAPKAN/S3", "CUTI-L2-PERMINTAAN/S2"]
---

# Backend: Simple Cuti

…one paragraph: where it comes from, how many files, what to read first…

## Catatan untuk implementer   (only when something applies to this layer)

…one sentence: the planner did not settle these; confirm with the user where needed…

- **Gateway belum jelas**: Tetapkan jatah tahunan: Gateway GW-1 tidak punya satu bacaan …
- **Perlu dikonfirmasi**: Lihat sisa cuti: …

## File

### 1. `backend/internal/leave/application/service.go` · ubah

#### JATAH-L3-TETAPKAN/S3 · Simpan jatah tahun ini

- Proses: Tetapkan jatah tahunan (L3)
- Dari BPMN: Added "Simpan jatah tahun ini" (Sistem).
- Layer: usecase · Simbol: `Service.SetAnnualAllowance`
- Bergantung pada: JATAH-L3-TETAPKAN/S1

…description…

**Alasan:** …

```go
…code sketch…
```

**Kriteria selesai:**

- …

**Bukti:** `path:12-30` (baseline)
````

Rules a reader can rely on:

- The front matter is YAML whose values are JSON strings or lists; `files` lists every file in
  the body, in the same order, with `action` one of `create`, `modify`, `delete`.
- Every file is a level-3 heading `### n. \`path\` · action`; every step under it is a level-4
  heading `#### <step id> · <title>`. A step id is `<BPMN process id>/<step id>` and is unique
  across the whole export, so `Bergantung pada` (depends on) may point into another layer file.
- A `Dari BPMN` line for a change to stacked branching ends with the invisible non-prime task it
  comes from, after a `·`: `τ <stack> <outer XOR gateway> → <block gateway>`, two of them,
  comma-separated, for an AND-OR stack. Example: `- Dari BPMN: New XOR-AND stack: … · τ XOR-AND
  GW-LV-DECISION → GW-LV-SETUJU-SPLIT`.
- Model-written text never starts a line with Markdown structure (`#`, `>`, `-`, `|`, a number and
  a dot): such a line is escaped with a backslash. Code sketches are fenced with a fence longer
  than any backtick run inside them.
- Labels follow the plan language (`id` or `en`); the structure does not.
- A code sketch shows the shape of the change, at most about 30 lines, not the final code.
- Nothing stops a plan from being made. What the planner did not settle is planned with its best
  reading and written under "Catatan untuk implementer" ("Notes for the implementer"): in
  `README.md` for the whole export, in each layer file for the processes that touch it, and in
  the single-plan Markdown right after the BPMN changes. Each line is `- **<kind>**: <process>:
  <text>`, in this order:

  | Kind (id / en) | What it says |
  |---|---|
  | Pencocokan belum pasti / Uncertain match | Two tasks may be one; the plan treats them as two |
  | Gateway belum jelas / Unclear gateway | A gateway with no single reading; the plan uses the planner's |
  | Konflik antar-plan / Conflict between plans | Two plans claim the same thing (a migration number, a file) |
  | Temuan review / Review finding | A high finding the review could not close |
  | Belum ada langkahnya / No step yet | A checklist item no step covers |
  | Perlu dikonfirmasi / To confirm | An open question from the planner |
  | Rancangan awal, Tidak dipanggil (lagi), Di luar aplikasi / Early design, (No longer) called, Outside the app | Context from the call links between levels |
  | Direncanakan di proses lain / Planned elsewhere | Only in the single-plan Markdown; the export holds that plan |

  A person or program building the change reads these first and checks with the user where a
  business rule or unclear behaviour is involved. The section reads "Tidak ada catatan." / "No
  notes." when it is empty (in the README and the single-plan Markdown).

## The single-plan Markdown

`GET /api/v1/plans/{id}/markdown` is one file: summary, BPMN changes, notes for the implementer,
then two views of the same steps.

- **Peta perubahan ke langkah / Steps for each BPMN change**: a table, one row per BPMN change
  that has steps and one column per layer that has steps, in build order. A row is named by the
  first quoted name in the change summary, then the change type in code; a cell lists step ids,
  or `-`. A step that serves several changes is listed in each of their rows. Changes without a
  step are not in the table; the change list and the checklist coverage show them. The section
  is left out when the plan has no steps. A `|` in a name is escaped as `\|`.
- **Langkah per lapisan / Steps by layer**: every step once, under `### <layer>`, each a level-4
  heading `#### <step id>. <title>`.
