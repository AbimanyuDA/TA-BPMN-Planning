import { describe, expect, it } from "vitest";
import { lineDiff } from "./lineDiff";

describe("lineDiff", () => {
  it("keeps common lines and marks what was removed and added", () => {
    const before = "func A() {\n\treturn nil\n}";
    const after = "func A() {\n\tcheckBudget()\n\treturn nil\n}";

    expect(lineDiff(before, after)).toEqual([
      { kind: "same", text: "func A() {" },
      { kind: "added", text: "\tcheckBudget()" },
      { kind: "same", text: "\treturn nil" },
      { kind: "same", text: "}" },
    ]);
  });

  it("shows a replaced line as removed, then added", () => {
    expect(lineDiff("a\nb\nc", "a\nx\nc")).toEqual([
      { kind: "same", text: "a" },
      { kind: "removed", text: "b" },
      { kind: "added", text: "x" },
      { kind: "same", text: "c" },
    ]);
  });

  it("handles empty sides", () => {
    expect(lineDiff("", "a")).toEqual([{ kind: "added", text: "a" }]);
    expect(lineDiff("a", "")).toEqual([{ kind: "removed", text: "a" }]);
    expect(lineDiff("", "")).toEqual([]);
  });

  it("falls back to whole blocks when the texts are too long to compare line by line", () => {
    const before = Array.from({ length: 3000 }, (_, i) => `old ${i}`).join("\n");
    const after = Array.from({ length: 3000 }, (_, i) => `new ${i}`).join("\n");

    const result = lineDiff(before, after);

    expect(result).toHaveLength(6000);
    expect(result[0]).toEqual({ kind: "removed", text: "old 0" });
    expect(result[5999]).toEqual({ kind: "added", text: "new 2999" });
  });
});
