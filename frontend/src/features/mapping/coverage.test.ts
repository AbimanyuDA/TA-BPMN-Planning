import { describe, expect, it } from "vitest";
import type { LayerMapping, LayerState, MappedActivity } from "@/lib/api/types";
import { MAPPED_LAYERS } from "@/lib/api/types";
import { coverageOf, firstOpenTask, markersForCoverage } from "./coverage";

function activity(id: string, states: LayerState[]): MappedActivity {
  const layers: LayerMapping[] = MAPPED_LAYERS.map((layer, i) => ({
    layer,
    state: states[i] ?? "missing",
    links: [],
    exemption: null,
  }));
  return {
    id,
    name: id,
    type: "userTask",
    lane: null,
    layers,
    decided: layers.filter((l) => l.state === "confirmed" || l.state === "not_applicable").length,
  };
}

const done = activity("A", ["confirmed", "not_applicable", "confirmed", "confirmed", "confirmed", "not_applicable", "confirmed"]);
const partial = activity("B", ["confirmed", "suggested"]);
const suggestedOnly = activity("C", ["suggested"]);
const empty = activity("D", []);

describe("coverageOf", () => {
  it("is complete only when every layer is decided", () => {
    expect(coverageOf(done)).toBe("complete");
    expect(coverageOf(partial)).toBe("partial");
    expect(coverageOf(suggestedOnly)).toBe("partial");
    expect(coverageOf(empty)).toBe("none");
  });
});

describe("markersForCoverage", () => {
  it("marks each task by coverage and the selected one on top", () => {
    expect(markersForCoverage([done, partial, empty], "B")).toEqual({
      A: ["mapped"],
      B: ["partial", "selected"],
      D: ["unmapped"],
    });
  });
});

describe("firstOpenTask", () => {
  it("picks the first task that still needs a decision", () => {
    expect(firstOpenTask([done, partial, empty])).toBe("B");
    expect(firstOpenTask([done])).toBe("A");
    expect(firstOpenTask([])).toBeNull();
  });
});
