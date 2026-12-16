import { describe, expect, it } from "vitest";
import type { PlanChange, PlanStep } from "@/lib/api/types";
import { changeMap, changeName } from "./changeMap";

function step(id: string, path: string, layer: PlanStep["layer"], changeIds: string[]): PlanStep {
  return {
    id,
    change_ids: changeIds,
    layer,
    action: "MODIFY",
    target: { path, symbol: null },
    title: "",
    description: "",
    rationale: "",
    evidence: [],
    code_sketch: null,
    depends_on: [],
    acceptance_criteria: [],
    confidence: 0.8,
    trust: "inferred",
    checklist_items: [],
  };
}

function change(id: string, summary: string): PlanChange {
  return { id, type: id.slice(0, id.indexOf(":")), summary, needs_human: false };
}

const FORM = change("ACTIVITY_ADDED:FORM", 'Added "Isi jatah tiap karyawan" (HRD).');
const LOG = change("ACTIVITY_ADDED:LOG", 'Added "Catat riwayat" (Sistem).');
const LANE = change("LANE_ADDED:HRD", 'New lane "HRD".');

describe("changeMap", () => {
  it("has a row per change with steps and a column per layer with steps", () => {
    const result = changeMap({
      changes: [FORM, LANE, LOG],
      steps: [
        step("S1", "backend/migrations/000003_quota.up.sql", "db", [FORM.id, LOG.id]),
        step("S2", "backend/internal/leave/application/service.go", "usecase", [FORM.id]),
        step("S3", "frontend/features/leave/form.tsx", "ui", [FORM.id]),
      ],
    });

    expect(result.columns).toEqual(["frontend", "backend", "database"]);
    expect(result.rows.map((r) => [r.change.id, r.name, r.steps])).toEqual([
      [FORM.id, "Isi jatah tiap karyawan", [["S3"], ["S2"], ["S1"]]],
      [LOG.id, "Catat riwayat", [[], [], ["S1"]]],
    ]);
  });

  it("is empty for a plan without steps", () => {
    expect(changeMap({ changes: [FORM], steps: [] })).toEqual({ columns: [], rows: [] });
  });
});

describe("changeName", () => {
  it("takes the first quoted name, or the whole summary", () => {
    expect(changeName('New decision "Boleh disimpan?" after "Periksa"')).toBe("Boleh disimpan?");
    expect(changeName("Lanes reordered")).toBe("Lanes reordered");
  });
});
