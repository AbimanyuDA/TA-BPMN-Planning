import { describe, expect, it } from "vitest";
import type { Change, DiffResult } from "@/lib/api/types";
import { compareAblation } from "./ablation";

function change(id: string, checklist: string[] = [], covered_by: string | null = null): Change {
  return {
    id,
    type: id.split(":")[0] ?? id,
    category: "composite",
    summary: id,
    old_key: null,
    new_key: null,
    details: {},
    needs_human: false,
    parts: [],
    covered_by,
    checklist: checklist.map((item) => ({ id: item, layer: "state", text: item })),
  };
}

function diff(changes: Change[]): DiffResult {
  return {
    matching: { pairs: [], ambiguous: [], unmatched_old: [], unmatched_new: [], warnings: [] },
    changes,
    relations: [],
    warnings: [],
  };
}

describe("compareAblation", () => {
  it("splits what only one side reports from what both report", () => {
    const full = diff([change("STACK_TYPE_CHANGED:tau", ["state.sync_all", "state.migrate"]), change("ADD_BRANCH:x1")]);
    const generic = diff([change("ADD_BRANCH:x1"), change("RELATION_TYPE_CHANGED:g1")]);

    const result = compareAblation(full, generic);

    expect(result.onlyFull.map((c) => c.id)).toEqual(["STACK_TYPE_CHANGED:tau"]);
    expect(result.onlyGeneric.map((c) => c.id)).toEqual(["RELATION_TYPE_CHANGED:g1"]);
    expect(result.shared).toBe(1);
    expect(result.lost.map((l) => l.item.id)).toEqual(["state.sync_all", "state.migrate"]);
  });

  it("only compares the changes a reader sees, not the parts a composite explains", () => {
    const full = diff([change("STACK_FORMED:tau"), change("EDGE_ADDED:a", [], "STACK_FORMED:tau")]);
    const generic = diff([change("EDGE_ADDED:a")]);

    const result = compareAblation(full, generic);

    expect(result.onlyGeneric.map((c) => c.id)).toEqual(["EDGE_ADDED:a"]);
    expect(result.shared).toBe(0);
  });
});
