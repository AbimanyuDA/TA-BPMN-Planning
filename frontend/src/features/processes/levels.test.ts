import { describe, expect, it } from "vitest";
import type { Process } from "@/lib/api/types";
import { byLevel, parseLevel } from "./levels";

const process = (id: string, level: number | null) => ({ id, level }) as Process;

describe("byLevel", () => {
  it("puts every process under its level, in order, and the rest under none", () => {
    const groups = byLevel([process("a", 3), process("b", 0), process("c", null), process("d", 3)]);

    expect(groups.map((g) => [g.level, g.processes.map((p) => p.id)])).toEqual([
      [0, ["b"]],
      [1, []],
      [2, []],
      [3, ["a", "d"]],
      [null, ["c"]],
    ]);
  });
});

describe("parseLevel", () => {
  it.each([
    ["0", 0],
    ["3", 3],
    ["none", null],
    ["4", undefined],
    ["x", undefined],
  ])("%s → %s", (raw, level) => {
    expect(parseLevel(raw)).toBe(level);
  });
});
