import { describe, expect, it } from "vitest";
import type { Change } from "@/lib/api/types";
import { decisionOf } from "./decision";

const DECISION = {
  gateway: "GW-LV-BALANCE",
  name: "Sisa cuti cukup?",
  type: "XOR",
  after: "LV-005",
  after_name: "Periksa sisa cuti",
  branches: [
    { to: "LV-002", to_name: "Tinjau permintaan cuti", label: "Cukup", condition: "days <= remainingDays", default: false },
    { to: "LV-006", to_name: "Tolak pengajuan otomatis", label: "Tidak cukup", condition: null, default: true },
  ],
};

function change(partial: Partial<Change>): Change {
  return {
    id: "c",
    type: "ADD_DECISION",
    category: "composite",
    summary: "",
    old_key: null,
    new_key: "LV-005",
    details: {},
    needs_human: false,
    parts: [],
    covered_by: null,
    checklist: [],
    ...partial,
  };
}

describe("decisionOf", () => {
  it("reads a new decision with every branch", () => {
    const view = decisionOf(change({ details: DECISION }));

    expect(view).toEqual({
      gateway: "GW-LV-BALANCE",
      question: "Sisa cuti cukup?",
      after: "Periksa sisa cuti",
      branches: [
        { to: "LV-002", toName: "Tinjau permintaan cuti", label: "Cukup", condition: "days <= remainingDays", isDefault: false, isNew: false },
        { to: "LV-006", toName: "Tolak pengajuan otomatis", label: "Tidak cukup", condition: null, isDefault: true, isNew: false },
      ],
    });
  });

  it("marks the branch an ADD_BRANCH change is about", () => {
    const view = decisionOf(change({ type: "ADD_BRANCH", details: { to: "LV-006", decision: DECISION } }));

    expect(view?.branches.map((b) => b.isNew)).toEqual([false, true]);
  });

  it("is null for changes without a decision, and for malformed details", () => {
    expect(decisionOf(change({ type: "INSERT_TASK", details: { after: "A" } }))).toBeNull();
    expect(decisionOf(change({ details: { name: "x", branches: "not a list" } }))).toBeNull();
    expect(decisionOf(change({ details: { name: "x", branches: [{ label: "y" }] } }))?.branches).toEqual([]);
  });
});
