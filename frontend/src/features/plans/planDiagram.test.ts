import { describe, expect, it } from "vitest";
import type { PlanChange, PlanStep } from "@/lib/api/types";
import { bpmnIds, changesAt, elementsOf, legendCounts, planMarkers, stepsServing } from "./planDiagram";

const change = (type: string, rest: Partial<PlanChange> = {}): PlanChange => ({
  id: `${type}:${rest.new_key ?? rest.old_key ?? "x"}`,
  type,
  summary: type,
  needs_human: false,
  ...rest,
});

// The AND-OR draft of the τ case study against the Simple-Cuti baseline.
const BEFORE = new Set(["LV-002", "GW-LV-DECISION", "LV-003", "LV-004", "LV-OLD"]);
const AFTER = new Set(["LV-002", "GW-LV-DECISION", "GW-LV-SETUJU-SPLIT", "GW-LV-TOLAK-SPLIT", "LV-003", "LV-004", "LV-019"]);
const ids = { before: BEFORE, after: AFTER };

const branch = change("ADD_BRANCH", { old_key: "LV-002", new_key: "LV-002", details: { to: "tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT" } });
const decision = change("ADD_DECISION", { new_key: "tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT", details: { gateway: "GW-LV-TOLAK-SPLIT" } });
const moved = change("MOVE_TASK", { old_key: "LV-003", new_key: "LV-003" });
const stack = change("STACK_FORMED", {
  new_key: "tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT",
  details: { outer: "GW-LV-DECISION", inner: ["GW-LV-SETUJU-SPLIT", "GW-LV-TOLAK-SPLIT"] },
});
const added = change("ACTIVITY_ADDED", { new_key: "LV-019" });
const removed = change("ACTIVITY_REMOVED", { old_key: "LV-OLD" });
const CHANGES = [branch, decision, moved, stack, added, removed];

describe("elementsOf", () => {
  it("points a new branch at the gateways it runs between, not at the task before the choice", () => {
    expect(elementsOf(branch)).toEqual(["GW-LV-DECISION", "GW-LV-SETUJU-SPLIT"]);
  });

  it("uses the gateway of a decision and the gateways of a stack", () => {
    expect(elementsOf(decision)).toEqual(["GW-LV-TOLAK-SPLIT"]);
    expect(elementsOf(stack)).toEqual(["GW-LV-DECISION", "GW-LV-SETUJU-SPLIT", "GW-LV-TOLAK-SPLIT"]);
  });

  it("uses the element itself otherwise, and nothing for an old plan without keys", () => {
    expect(elementsOf(added)).toEqual(["LV-019"]);
    expect(elementsOf(removed)).toEqual(["LV-OLD"]);
    expect(elementsOf(change("ACTIVITY_RENAMED"))).toEqual([]);
  });
});

describe("planMarkers", () => {
  const markers = planMarkers(CHANGES, ids);

  it("colours what the before diagram lacks as new and the rest as changed, after the edit", () => {
    expect(markers.after["LV-019"]).toEqual(["added"]);
    expect(markers.after["GW-LV-SETUJU-SPLIT"]).toEqual(["added"]);
    expect(markers.after["GW-LV-TOLAK-SPLIT"]).toEqual(["added"]);
    expect(markers.after["GW-LV-DECISION"]).toEqual(["changed"]);
    expect(markers.after["LV-003"]).toEqual(["changed"]);
    expect(markers.after["LV-002"]).toBeUndefined();
  });

  it("colours what is gone as removed and what changed as changed, before the edit", () => {
    expect(markers.before["LV-OLD"]).toEqual(["removed"]);
    expect(markers.before["LV-003"]).toEqual(["changed"]);
    expect(markers.before["GW-LV-DECISION"]).toEqual(["changed"]);
    expect(markers.before["LV-019"]).toBeUndefined();
  });

  it("counts each colour once per element", () => {
    expect(legendCounts(markers.after)).toEqual({ added: 3, changed: 2, removed: 0 });
    expect(legendCounts(markers.before)).toEqual({ added: 0, changed: 2, removed: 1 });
  });
});

describe("changesAt", () => {
  it("lists the changes at one element on one side", () => {
    expect(changesAt(CHANGES, "after", "GW-LV-DECISION", ids).map((c) => c.type)).toEqual(["ADD_BRANCH", "STACK_FORMED"]);
    expect(changesAt(CHANGES, "before", "LV-OLD", ids).map((c) => c.type)).toEqual(["ACTIVITY_REMOVED"]);
    expect(changesAt(CHANGES, "after", "LV-OLD", ids)).toEqual([]);
  });
});

describe("stepsServing", () => {
  const step = (id: string, change_ids: string[]) => ({ id, change_ids }) as PlanStep;

  it("keeps the plan's order and each step once", () => {
    const steps = [step("S1", [stack.id, added.id]), step("S2", ["other"]), step("S3", [added.id])];
    expect(stepsServing(steps, [added.id, stack.id]).map((s) => s.id)).toEqual(["S1", "S3"]);
  });
});

describe("bpmnIds", () => {
  it("reads the ids of the process's shapes and flows", () => {
    const xml = `<?xml version="1.0"?>
      <bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">
        <bpmn:process id="P"><bpmn:task id="T1"/><bpmn:sequenceFlow id="F1" sourceRef="T1" targetRef="T1"/></bpmn:process>
      </bpmn:definitions>`;
    expect([...bpmnIds(xml)].sort()).toEqual(["F1", "P", "T1"]);
  });
});
