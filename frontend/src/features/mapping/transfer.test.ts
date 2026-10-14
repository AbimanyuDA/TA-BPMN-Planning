import { describe, expect, it } from "vitest";
import { exportFileName, parseMappingFile } from "./transfer";

describe("parseMappingFile", () => {
  it("accepts an export and refuses anything else", () => {
    const file = JSON.stringify({ format: "bpmn-change-planner/mapping", version: 1, links: [] });

    expect(parseMappingFile(file)).toEqual({ format: "bpmn-change-planner/mapping", version: 1, links: [] });
    expect(parseMappingFile("{not json")).toBeNull();
    expect(parseMappingFile(JSON.stringify({ links: [] }))).toBeNull();
    expect(parseMappingFile(JSON.stringify([1, 2]))).toBeNull();
  });
});

describe("exportFileName", () => {
  it("is a safe, readable file name", () => {
    expect(exportFileName("Procure-to-Pay / L2")).toBe("procure-to-pay-l2.mapping.json");
    expect(exportFileName("  ")).toBe("process.mapping.json");
  });
});
