import { describe, expect, it } from "vitest";
import type { Change, DiffResult, GatewayRule } from "@/lib/api/types";
import { markersFor, topLevel } from "./markers";

function change(partial: Partial<Change>): Change {
  return {
    id: "c",
    type: "ACTIVITY_RENAMED",
    category: "node",
    summary: "",
    old_key: null,
    new_key: null,
    details: {},
    needs_human: false,
    parts: [],
    covered_by: null,
    checklist: [],
    ...partial,
  };
}

function diff(changes: Change[], relations: Partial<GatewayRule>[] = []): DiffResult {
  return {
    matching: { pairs: [], ambiguous: [], unmatched_old: [], unmatched_new: [], warnings: [] },
    changes,
    relations: relations as GatewayRule[],
    warnings: [],
  };
}

describe("markersFor", () => {
  it("marks inserted steps as added, not also as changed", () => {
    const result = markersFor(
      diff([
        change({ id: "a", type: "ACTIVITY_ADDED", new_key: "MGR" }),
        change({ id: "i", type: "INSERT_TASK", new_key: "MGR" }),
        change({ id: "r", type: "SUCCESSOR_ADDED", new_key: "MGR", details: { gateway: "GW-1" } }),
      ]),
    );

    expect(result).toEqual({ MGR: ["added"], "GW-1": ["changed"] });
  });

  it("skips removed steps and invisible tasks, and flags decisions", () => {
    const result = markersFor(
      diff(
        [
          change({ type: "ACTIVITY_REMOVED", old_key: "OLD" }),
          change({ type: "SUCCESSOR_ADDED", new_key: "tau:x>y" }),
          change({ type: "ACTIVITY_ADDED", new_key: "NEW", needs_human: true }),
        ],
        [{ element_id: "GW-AND", needs_human_review: true }],
      ),
    );

    expect(result).toEqual({ NEW: ["added", "review"], "GW-AND": ["review"] });
  });
});

describe("markersFor with decisions", () => {
  it("marks a new decision's gateway as added and leaves the step before it alone", () => {
    const result = markersFor(
      diff([
        change({ id: "d", type: "ADD_DECISION", category: "composite", new_key: "CHECK", details: { gateway: "GW-NEW" } }),
        change({ id: "x", type: "REMOVE_DECISION", category: "composite", new_key: "CHECK", details: { gateway: "GW-OLD" } }),
      ]),
    );

    expect(result).toEqual({ "GW-NEW": ["added"] });
  });
});

describe("topLevel", () => {
  it("hides changes that a composite already explains", () => {
    const changes = [change({ id: "c1", covered_by: "x" }), change({ id: "c2" })];

    expect(topLevel(changes).map((c) => c.id)).toEqual(["c2"]);
  });
});
