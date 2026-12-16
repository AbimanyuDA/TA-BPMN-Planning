# M27: a plan Markdown a developer can read in one sitting

Status: built. The renderer follows this layout with the changes listed under *As built* at the end.

## Why

The single-plan Markdown (`GET /api/v1/plans/{id}/markdown`) is what a person reads before
writing the code. Today it is hard to read. Measured on the 60 full-mode plans of iteration 5
(`eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/*/plans/v5/full-*.md`):

| What | Median | Range |
|---|---|---|
| Lines per plan | 1,184 | 471 to 2,004 |
| Lines per step | 56 | |
| Lines of code sketch per plan | 529 (about 45% of the file) | 148 to 990 |
| Lines of checklist coverage | 47 | 22 to 81 |

What makes it hard, seen in scenario 19, run 1 (`19-e3s-persiapan-berangkat/plans/v5/full-1.md`):

1. **Nothing gives the whole picture.** The first thing after the BPMN changes is 21 steps of
   about 50 lines each. The build order, files and dependencies only show up step by step.
2. **The same question is asked several times.** "When does the employee choose the preparation
   branches" appears twice under *Catatan untuk implementer*, three times under *Asumsi* and once
   under *Risiko*. These are three sections about one thing: what the planner did not settle.
3. **BPMN changes are written in internal English.** The lines read
   `` `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained
   the outcome "Tidak" leading to an invisible skip path``, in a plan whose language is `id`.
4. **The change map names rows badly.** Two rows both read "Catat cuti disetujui · `ADD_BRANCH`",
   and the new XOR-OR stack is named "Kembalikan barang inventaris" because that is the first
   quoted name in its summary.
5. **Internal detail sits next to what the developer needs.** Trust and confidence
   (`disimpulkan · 100%`), evidence tags (`graph`, `exemplar`), the validator's dropped symbols
   and the run line are useful for checking the planner, not for building the change.
6. **Checklist coverage repeats the full change key on every line**, so 47 lines carry 8 distinct
   changes.

## What stays fixed

- **Plan content.** Nothing here changes the planner, its prompts, the impact rules or the
  judge. The judge reads the plan JSON, not the Markdown (`evaluation/e3s_judge.py`), and
  `app/plans/markdown.py` is not in `eval/results/beku-planner-15.sha256`. Every reported number
  stays as it is.
- **The Markdown files already saved under `eval/`.** They are records of the runs and are not
  regenerated.
- **The per-layer export** (`export.zip`, format `bpmn-change-plan/service-v1`). Programs read
  it, so it keeps its contract. This milestone changes only the single-plan Markdown, which
  people read.
- **No data is dropped.** Everything in the current file is still there. It is moved down or
  folded, not deleted.

## The new layout

Three parts, in the order a developer needs them:

1. **Overview** (one screen): what changes, what to confirm first, the BPMN changes with their
   steps, and the build order as one table.
2. **Steps**: one short card per step. Code sketches and evidence are folded.
3. **Appendix**, folded: checklist coverage, assumptions, risks, validator, run details.

Scenario 19, run 1, in the new layout (shortened):

````markdown
# Rencana perubahan: Permintaan cuti

Versi 0 · mode lengkap · 21 langkah di 19 file · dibuat 10 Desember 2026

## Ringkasan

Rencana ini menambahkan alur persiapan cuti jika cuti yang disetujui berdurasi 5 hari atau
lebih. …

## Konfirmasi dulu sebelum menulis kode

1. Kapan karyawan memilih persiapan (kembalikan inventaris, alihkan surel): saat mengajukan
   cuti, atau setelah cuti disetujui?
2. Apakah selama persiapan permintaan memakai status baru, atau tetap APPROVED dengan tanda
   persiapan belum selesai?
3. Apakah pengalihan surel memakai integrasi sistem surel, atau hanya mencatat karyawan tujuan?

Rencana ini memakai bacaan terbaik planner untuk setiap pertanyaan. Asumsinya ada di Lampiran.

## Perubahan BPMN

| # | Perubahan | Elemen | Langkah |
|---|---|---|---|
| B1 | Keputusan baru "Cuti 5 hari atau lebih?" setelah "Catat cuti disetujui" | GW-LV-BERANGKAT | S1–S3, S6, S16, S17 |
| B2 | Tumpukan XOR–OR baru: cuti panjang masuk blok pilihan "Kembalikan barang inventaris" dan/atau "Alihkan surel kantor" | τ GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT | S1–S10, S16, S18–S21 |
| B3 | Aktivitas baru "Kembalikan barang inventaris" (Karyawan) | LV-027 | S1, S2, S4, S6–S13, S15, S17, S19, S20 |
| B4 | Aktivitas baru "Alihkan surel kantor" (Karyawan) | LV-028 | S1, S2, S5–S11, S13–S15, S17, S19, S21 |
| B5 | "Catat cuti disetujui" tidak lagi langsung ke "Lihat keputusan cuti" | LV-003 → LV-007 | – |

## Urutan kerja

| Langkah | Lapisan | Aksi | File | Setelah |
|---|---|---|---|---|
| S1 | database | buat | `backend/migrations/000003_add_preparation_tasks.up.sql` | – |
| S2 | database | buat | `backend/migrations/000003_add_preparation_tasks.down.sql` | – |
| S3 | backend | ubah | `backend/internal/leave/adapter/postgres/store.go` | – |
| … | | | | |
| S21 | tests | buat | `frontend/features/leave/leave-forward-email-form.test.tsx` | S15 |

## Langkah

### Database

#### S1 · Perluas status leave_requests dan tambahkan kolom persiapan cuti

`backend/migrations/000003_add_preparation_tasks.up.sql` · buat baru · untuk B2, B3, B4

Menambahkan migrasi yang memperluas CHECK status agar mencakup `AWAITING_PREPARATIONS`, dan
menambahkan kolom `needs_inventory_return`, `needs_email_forwarding`,
`inventory_returned_items` (maks. 200 karakter), serta `forwarded_to_employee_id`.

**Alasan:** cuti 5 hari atau lebih yang disetujui berpindah ke status persiapan, sedangkan
skema awal hanya mengenal SUBMITTED, APPROVED, dan REJECTED.

**Selesai bila:**
- Migrasi berjalan tanpa galat, dan baris berstatus `AWAITING_PREPARATIONS` dapat disimpan.
- Teks barang inventaris lebih dari 200 karakter ditolak.

<details><summary>Sketsa kode (SQL, 8 baris) dan bukti</summary>

```sql
ALTER TABLE leave_requests
    …
```

Bukti: `backend/migrations/000001_leave_requests.up.sql:9-23`

</details>

…

## Lampiran

<details><summary>Cakupan daftar periksa: 43 ditangani, 4 tidak berlaku, 0 belum</summary>

| Perubahan | Ditangani | Tidak berlaku |
|---|---|---|
| B2 tumpukan XOR–OR | `state.record_chosen` S1 S3 S6 · `state.sync_chosen` S4 S5 S6 · … | – |
| … | | |

Alasan tidak berlaku:
- B1 `ui.decision`: keputusan "Cuti 5 hari atau lebih?" dihitung sistem dari lama cuti, bukan
  dipilih pengguna.
- …

</details>

<details><summary>Asumsi (9) dan risiko (8)</summary> … </details>

<details><summary>Catatan pemeriksaan otomatis</summary>
Simbol yang dibuang validator, keyakinan per langkah, dan eksekusi: 13 panggilan, 144.369 token,
149 detik.
</details>
````

## Rules for each part

**Header line.** Version, mode, number of steps, number of distinct files, date in the plan
language. No UTC clock time.

**Konfirmasi dulu** (built as *Perhatikan sebelum menulis kode*). Replaces *Catatan untuk
implementer* and the top of *Risiko*. It lists the
planner's open questions and the implementer notes (unclear gateway, uncertain match, conflict,
review finding, step missing, the call-link notes) in the existing order of kinds. Near-duplicates
are merged by a plain rule: lowercase, drop stop words, and keep only the first of two lines whose
word sets overlap by 0.6 or more (Jaccard). The rule only removes repeats; it never rewrites a
line. When the list is empty it reads "Tidak ada yang perlu dikonfirmasi." Assumptions and risks
move to the appendix, because they say what the plan already chose.

**Perubahan BPMN.** One row per change, numbered B1, B2, … in the order the changes come. The
text comes from Indonesian (or English, for `en`) templates per change type, filled from
`change.details` and the element names, in `markdown.py` only. A type without a template falls
back to the stored summary. Internal keys (`ADD_BRANCH:LV-003>tau:…`) are not shown; the
*Elemen* column gives the BPMN id or the τ. Changes that only rewire flow inside something already
listed (an `ADD_BRANCH` into a new stack, for example) are folded into the row of that stack. The
*Langkah* column lists step ids, with ranges (`S1–S10`) for runs of three or more. This table
replaces *Peta perubahan ke langkah*.

**Urutan kerja.** One row per step in build order (database → backend → frontend → tests),
using the same layer rule as the export. *Setelah* is `depends_on`. A file touched by several
steps appears on each of their rows.

**Step card.** Heading `#### <id> · <title>`. One line with file, action in words (`buat baru`,
`ubah`, `hapus`) and the B numbers it serves. The τ line becomes "untuk B2" because B2 already
names the τ. Then the description, the reason, and *Selesai bila* (the acceptance criteria).
The code sketch and the evidence go into one `<details>` block whose summary says the language and
the number of lines. Trust and confidence are shown only when confidence is below 0.7, as
"Perlu dicek: keyakinan planner 60%"; otherwise they go to the appendix.

**Lampiran.** Each part folded with `<details>`. Coverage is one row per change, with item ids
and step ids side by side, and the reasons for "tidak berlaku" listed under the table. The
summary line gives the three counts, so the reader sees "0 belum" without opening it.

## Out of scope, noted for later

These would make the plan shorter still, but they change what the planner writes. They need
the planner unfrozen and a new evaluation round, so not before the defence:

- A length limit per step (description at most two sentences, at most three acceptance
  criteria, sketch at most 15 lines).
- Asking the reviewer to merge open questions, assumptions and risks into one list.
- Reasons that cite checklist codes such as "C2, C4" without saying what they are.

## Steps

1. `app/plans/markdown.py` and `tests/unit/test_plan_markdown.py` have uncommitted edits from
   other work. Start only after those are committed, so the two changes don't mix.
2. Tests first, on the scenario 19 run 1 plan as a fixture: header counts, one row per change
   with no internal key, repeats removed from *Konfirmasi dulu*, every step present once in
   *Urutan kerja* and once as a card, every sketch inside `<details>`, appendix counts equal to
   the coverage data.
3. Change the renderer. Keep `render()` and its signature, because `evaluation/e3s.py` and
   `e3s_plain.py` import it.
4. Update the *single-plan Markdown* section of `docs/plan-markdown-format.md`.
5. Check the file in the plan page's Markdown preview, in VS Code and on GitHub, since
   `<details>` must fold in all three.

## Done when

- The scenario 19 run 1 plan shows its overview (summary, questions, BPMN changes, build order)
  in under 70 lines, and the whole file shows under 450 lines with the folds closed.
- A question asked several times in the old file appears once.
- No internal change key appears outside the appendix.
- The per-layer export and every evaluation number are unchanged.

## As built

Where the build differs from the rules above, and why:

- **Notes heading.** *Perhatikan sebelum menulis kode* / *Read before writing code*, not
  *Konfirmasi dulu*: most notes are things to keep in mind, and only some need the user. The
  intro says when to check with the user. Empty: "Tidak ada yang perlu diperhatikan."
- **Step source kept.** Each card keeps its `Sumber: τ …` line next to "untuk B…". The abstract
  says every step names the τ it comes from, so the card says it directly.
- **No folding of changes.** Every change keeps its own B row, `ADD_BRANCH` into a new stack
  included. Folding would hide which change a step serves.
- **Coverage.** One row per checklist item (change B number, item, status, steps or the reason),
  not one row per change.
- **Header.** Keeps the plan status (`lengkap` / `sebagian`), since "mode" is not stored.
- **Change text.** The templates live in `app/plans/change_text.py`, not in `markdown.py`, and
  work from the stored summary sentence. Every one of the 1,894 summaries in the evaluation
  plans (11 change types) is translated; anything unknown falls back to the English sentence.
- **Peta perubahan removed.** `app/plans/change_map.py` had no other caller and went with it.

Measured on the 60 v5 full plans (scenarios 12 to 23, five runs each):

| | Scenario 19 run 1 | Median of 60 | Largest |
|---|---|---|---|
| Overview lines (header to build order) | 55 | 54 | 79 |
| Lines visible with folds closed | 439 | 437 | 729 |
| Lines in the file | 1,250 | 1,262 | |

Scenario 19 run 1 meets both targets. The file as a whole is not shorter, because nothing is
dropped; the reader sees less of it at once. Repeats are removed only when the word overlap is
0.6 or more. In scenario 19 the two questions about when the employee picks the preparation
branch overlap less than that, so both stay. Merging them needs the planner change listed under
*Out of scope*. The assumptions and risks that repeated the questions are now in the appendix.

