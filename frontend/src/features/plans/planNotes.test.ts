import { describe, expect, it } from "vitest";
import type { Plan } from "@/lib/api/types";
import { notesOf } from "./planNotes";

function plan(over: Partial<Plan>): Pick<Plan, "notices" | "open_questions" | "review" | "checklist_coverage"> {
  return {
    notices: [],
    open_questions: [],
    review: { findings: [], passed_checks: [] },
    checklist_coverage: [],
    ...over,
  };
}

describe("notesOf", () => {
  it("is empty for a plan with nothing open", () => {
    expect(notesOf(plan({}))).toEqual([]);
  });

  it("puts what may change the code most first and context last", () => {
    const items = notesOf(
      plan({
        notices: [
          { kind: "detailed_elsewhere", message: "Planned in Pengajuan cuti.", element: "L0-01", process_id: "p1" },
          { kind: "early_design", message: "Pengajuan lembur is a design.", element: "L0-03", process_id: null },
        ],
        open_questions: ["Who may approve?"],
        review: {
          findings: [
            { severity: "high", message: "The allowance table is missing.", step_ids: [], layer: "db" },
            { severity: "low", message: "Naming.", step_ids: [], layer: null },
          ],
          passed_checks: [],
        },
        checklist_coverage: [
          { change_id: "C1", item_id: "db.schema", layer: "db", text: "Columns for the data", status: "missing", step_ids: [], reason: null },
          { change_id: "C1", item_id: "ui.screen", layer: "ui", text: "Screen", status: "addressed", step_ids: ["S1"], reason: null },
        ],
      }),
    );

    expect(items.map((i) => [i.kind, i.text])).toEqual([
      ["finding", "The allowance table is missing."],
      ["missing", "Columns for the data (for: C1)"],
      ["question", "Who may approve?"],
      ["early_design", "Pengajuan lembur is a design."],
      ["detailed_elsewhere", "Planned in Pengajuan cuti."],
    ]);
  });

  it("reads plans stored before notices existed", () => {
    expect(notesOf({ ...plan({}), notices: undefined })).toEqual([]);
  });
});

describe("notesOf without repeats", () => {
  it("drops findings that only repeat a missing item and lists each missing item once", () => {
    const missing = (change_id: string) => ({
      change_id,
      item_id: "state.transition",
      layer: "state" as const,
      text: "Status",
      status: "missing" as const,
      step_ids: [],
      reason: null,
    });
    const items = notesOf({
      ...plan({
        review: {
          findings: [
            { severity: "high", message: "Nothing addresses state.transition (Status) for A. Add the step.", step_ids: [], layer: "state" },
            { severity: "high", message: "The allowance table is missing.", step_ids: [], layer: "db" },
          ],
          passed_checks: [],
        },
        checklist_coverage: [missing("A"), missing("B")],
      }),
      changes: [
        { id: "A", type: "ACTIVITY_ADDED", summary: 'Added "Isi jatah"', needs_human: false, details: {} },
        { id: "B", type: "ACTIVITY_ADDED", summary: 'Added "Simpan"', needs_human: false, details: {} },
      ],
    });

    expect(items.map((i) => [i.kind, i.text])).toEqual([
      ["finding", "The allowance table is missing."],
      ["missing", 'Status (for: Added "Isi jatah"; Added "Simpan")'],
    ]);
  });
});

describe("notesOf with undecided points", () => {
  it("puts an uncertain match and an unclear gateway before everything else", () => {
    const notes = notesOf(
      plan({
        notices: [
          { kind: "detailed_elsewhere", message: "Planned in Pengajuan cuti.", element: "L0-01", process_id: "p1" },
          { kind: "unclear_gateway", message: "Gateway G1 has no single reading.", element: "G1", process_id: null },
          { kind: "unclear_match", message: 'Is "Send" the same task as "Submit"?', element: "B2", process_id: null },
        ],
        open_questions: ["Who may approve?"],
      }),
    );

    expect(notes.map((n) => n.kind)).toEqual(["unclear_match", "unclear_gateway", "question", "detailed_elsewhere"]);
  });
});
