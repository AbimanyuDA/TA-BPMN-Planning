import { describe, expect, it } from "vitest";
import { mergeMarkers, tauMarkers } from "./tauMarkers";
import { overview, xorAnd } from "./fixtures";

describe("tauMarkers", () => {
  it("marks every gateway of a stack and the flows its τ sit on", () => {
    const { markers } = tauMarkers(overview, null);

    for (const id of ["x1", "g1", "g2", "x2", "F_x1_g1", "F_g2_x2"]) expect(markers[id]).toEqual(["tau"]);
    expect(markers.HR).toBeUndefined();
  });

  it("puts a badge naming the kind on the split side and a plain τ on the join side", () => {
    const { badges } = tauMarkers(overview, null);

    expect(badges).toEqual({ F_x1_g1: "τ XOR-AND", F_g2_x2: "τ" });
  });

  it("outlines the whole block of the stack in focus", () => {
    const { markers } = tauMarkers(overview, xorAnd.id);

    expect(markers.x1).toEqual(["tau", "selected"]);
    expect(markers.HR).toEqual(["selected"]);
  });

  it("marks nothing when τ handling is off", () => {
    expect(tauMarkers({ ...overview, handling: "generic", stacks: [] }, null)).toEqual({ markers: {}, badges: {} });
  });
});

describe("mergeMarkers", () => {
  it("keeps the kinds of both sets without repeating one", () => {
    expect(mergeMarkers({ a: ["changed"], b: ["tau"] }, { a: ["tau"], b: ["tau"] })).toEqual({ a: ["changed", "tau"], b: ["tau"] });
  });
});
