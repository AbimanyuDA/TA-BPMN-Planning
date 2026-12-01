import { describe, expect, it } from "vitest";
import { choicesFromFolder, choicesFromUpload, isAbsoluteFolder, withUploads } from "./bpmnChoices";

describe("bpmnChoices", () => {
  it("keys found processes by folder, so the same file in another folder is a different choice", () => {
    const files = [{ path: "docs/a.bpmn", processes: [{ id: "P", name: "A", level: 1 }], error: null }];

    const here = choicesFromFolder("/repo/one", files);
    const there = choicesFromFolder("/repo/two", files);

    expect(here[0]?.key).not.toBe(there[0]?.key);
    expect(here[0]?.request).toEqual({ source_path: "docs/a.bpmn", bpmn_process_id: "P" });
    expect(here[0]?.level).toBe(1);
  });

  it("replaces an earlier upload of the same file and keeps the others", () => {
    const first = choicesFromUpload("a.bpmn", "<old/>", [{ id: "P", name: "Old" }]);
    const other = choicesFromUpload("b.bpmn", "<b/>", [{ id: "Q", name: "B" }]);
    const again = choicesFromUpload("a.bpmn", "<new/>", [{ id: "P", name: "New" }]);

    const result = withUploads(withUploads(first, other), again);

    expect(result.map((choice) => choice.label)).toEqual(["B", "New"]);
  });

  it.each([
    ["/Users/abi/repo", true],
    ["C:\\work\\repo", true],
    ["repo", false],
    ["~/repo", false],
    ["", false],
  ])("treats %j as absolute: %s", (path, expected) => {
    expect(isAbsoluteFolder(path)).toBe(expected);
  });
});
