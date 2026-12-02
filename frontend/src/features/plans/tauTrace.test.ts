import { describe, expect, it } from "vitest";
import type { Plan, PlanChange, PlanCoverage, PlanStep } from "@/lib/api/types";
import scenario14 from "../../../../eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/14-e3s-cuti-panjang-singkat/plans/full-1.json?raw";
import { stackSource, tauTrace } from "./tauTrace";

const stackChange: PlanChange = {
  id: "STACK_TYPE_CHANGED:tau:x1>g1",
  type: "STACK_TYPE_CHANGED",
  summary: "The XOR-AND stack became XOR-OR",
  needs_human: false,
  details: { stack: "XOR-OR", from: "XOR-AND", to: "XOR-OR", outer: "x1", inner: "g1", chosen_branches: ["HR", "MG"], parallel_branches: [] },
};
const other: PlanChange = { id: "ACTIVITY_RENAMED:A", type: "ACTIVITY_RENAMED", summary: "Renamed", needs_human: false };

function step(id: string, change_ids: string[], layer: PlanStep["layer"] = "state"): PlanStep {
  return {
    id,
    change_ids,
    layer,
    action: "MODIFY",
    target: { path: `backend/${id}.go`, symbol: null },
    title: `Step ${id}`,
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

function coverage(item_id: string, layer: PlanCoverage["layer"], status: PlanCoverage["status"], step_ids: string[]): PlanCoverage {
  return { change_id: stackChange.id, item_id, layer, text: item_id, status, step_ids, reason: null };
}

const plan = {
  changes: [other, stackChange],
  steps: [step("S1", [stackChange.id]), step("S2", [stackChange.id], "test"), step("S3", [stackChange.id], "ui"), step("S4", [other.id])],
  checklist_coverage: [
    coverage("test.combinations", "test", "addressed", ["S2"]),
    coverage("state.sync_chosen", "state", "addressed", ["S1"]),
    coverage("state.migrate", "state", "missing", []),
  ],
} as unknown as Plan;

describe("tauTrace", () => {
  it("follows each τ change to its obligations and the steps that meet them, in build order", () => {
    const [entry, ...rest] = tauTrace(plan);

    expect(rest).toEqual([]);
    expect(entry?.change.id).toBe(stackChange.id);
    expect(entry?.kind).toBe("XOR-OR");
    expect(entry?.from).toBe("XOR-AND");
    expect(entry?.chosen).toEqual(["HR", "MG"]);
    expect(entry?.items.map((i) => [i.coverage.item_id, i.steps.map((s) => s.id)])).toEqual([
      ["state.sync_chosen", ["S1"]],
      ["state.migrate", []],
      ["test.combinations", ["S2"]],
    ]);
    expect(entry?.otherSteps.map((s) => s.id)).toEqual(["S3"]);
  });

  it("is empty for a plan without τ changes", () => {
    expect(tauTrace({ ...plan, changes: [other] })).toEqual([]);
  });
});

describe("stackSource", () => {
  it("names the τ the change comes from, as the exported plan does", () => {
    expect(stackSource(stackChange)).toBe("τ XOR-OR x1 → g1");
    expect(stackSource({ ...stackChange, details: { stack: "AND-OR", outer: "x1", inner: ["a1", "o1"] } })).toBe("τ AND-OR x1 → a1, τ AND-OR x1 → o1");
    expect(stackSource(other)).toBeNull();
  });
});

describe("tauTrace on a real E3-S plan", () => {
  it("finds the AND-OR stack of scenario 14 and the steps behind each item", () => {
    const real = JSON.parse(scenario14) as Plan;

    const [entry, ...rest] = tauTrace(real);

    expect(rest).toEqual([]);
    expect(entry?.change.type).toBe("STACK_FORMED");
    expect(entry?.kind).toBe("AND-OR");
    expect(entry?.source).toMatch(/^τ AND-OR /);
    expect(entry?.items.length).toBeGreaterThan(0);
    expect(entry?.items.some((i) => i.coverage.item_id === "state.sync_all" && i.steps.length > 0)).toBe(true);
  });
});
