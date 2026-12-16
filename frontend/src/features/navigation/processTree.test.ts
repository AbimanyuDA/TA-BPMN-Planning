import { describe, expect, it } from "vitest";
import type { CallLink, Process } from "@/lib/api/types";
import { ancestorsOf, buildProcessTree, callerOf } from "./processTree";

const proc = (id: string, name: string, level: number | null) => ({ id, name, level }) as Process;
const link = (from: string, to: string | null, element = `${from}-${to}`) =>
  ({ from_process: from, to_process: to, element_id: element, element_name: element, called_element: to ?? "X" }) as CallLink;

const L0 = proc("l0", "Peta domain", 0);
const L1 = proc("l1", "Pengajuan cuti", 1);
const L2 = proc("l2", "Permintaan cuti", 2);
const A = proc("a", "Ajukan", 3);
const S = proc("s", "Setujui", 3);
const LOOSE = proc("x", "Kelola jatah", null);

describe("buildProcessTree", () => {
  it("nests processes along their call activities, in the order they are called", () => {
    const tree = buildProcessTree([S, A, L2, L1, L0], [link("l0", "l1"), link("l1", "l2"), link("l2", "a"), link("l2", "s")]);

    expect(tree.map((n) => n.process.id)).toEqual(["l0"]);
    const l2 = tree[0]?.children[0]?.children[0];
    expect(l2?.process.id).toBe("l2");
    expect(l2?.children.map((n) => n.process.id)).toEqual(["a", "s"]);
  });

  it("puts uncalled processes at the root, by level then name, and skips links to nothing", () => {
    const tree = buildProcessTree([LOOSE, L2, L1], [link("l1", null)]);

    expect(tree.map((n) => n.process.id)).toEqual(["l1", "l2", "x"]);
  });

  it("does not loop on a cycle", () => {
    const tree = buildProcessTree([L1, L2], [link("l1", "l2"), link("l2", "l1")]);

    expect(tree.length).toBe(1);
    expect(tree[0]?.children[0]?.children).toEqual([]);
  });
});

describe("ancestorsOf and callerOf", () => {
  const links = [link("l0", "l1"), link("l1", "l2"), link("l2", "a")];

  it("lists the processes above one, top first", () => {
    const tree = buildProcessTree([L0, L1, L2, A], links);
    expect(ancestorsOf(tree, "a")).toEqual(["l0", "l1", "l2"]);
    expect(ancestorsOf(tree, "nope")).toEqual([]);
  });

  it("finds the process that calls one", () => {
    expect(callerOf([L0, L1, L2, A], links, "l2")?.name).toBe("Pengajuan cuti");
    expect(callerOf([L0, L1, L2, A], links, "l0")).toBeNull();
  });
});
