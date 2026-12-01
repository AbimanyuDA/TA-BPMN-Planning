import { describe, expect, it } from "vitest";
import type { CallLink, Process, ProcessMap } from "@/lib/api/types";
import { buildTree } from "./processTree";

const p = (id: string, level: number | null, name = id) => ({ id, level, name }) as Process;
const link = (from: string, to: string | null, element = `${from}>${to}`, called = to ?? "X"): CallLink => ({
  from_process: from,
  element_id: element,
  element_name: element,
  called_element: called,
  to_process: to,
});

describe("buildTree", () => {
  it("hangs every process under the one that calls it, from L0 down", () => {
    const map: ProcessMap = {
      processes: [p("l3a", 3), p("l1", 1), p("l0", 0), p("l2", 2), p("l3b", 3)],
      links: [link("l0", "l1"), link("l1", "l2"), link("l2", "l3a"), link("l2", "l3b")],
    };

    const tree = buildTree(map);

    expect(tree.roots.map((n) => n.process?.id)).toEqual(["l0"]);
    const l2 = tree.roots[0]?.children[0]?.children[0];
    expect(l2?.process?.id).toBe("l2");
    expect(l2?.children.map((c) => c.process?.id)).toEqual(["l3a", "l3b"]);
    expect(tree.unlinked).toEqual([]);
  });

  it("shows calls to processes that do not exist yet, and processes nobody calls", () => {
    const tree = buildTree({
      processes: [p("l0", 0), p("orphan", 3), p("old", null)],
      links: [link("l0", null, "Lembur", "LEMBUR-L1")],
    });

    expect(tree.roots[0]?.children[0]).toMatchObject({ process: null, link: { called_element: "LEMBUR-L1" } });
    expect(tree.unlinked.map((x) => x.id)).toEqual(["orphan", "old"]);
  });

  it("stops at a process already on the path instead of looping", () => {
    const tree = buildTree({ processes: [p("a", 0), p("b", 1)], links: [link("a", "b"), link("b", "a")] });

    const b = tree.roots[0]?.children[0];
    expect(b?.children[0]).toMatchObject({ process: { id: "a" }, cycle: true, children: [] });
  });
});
