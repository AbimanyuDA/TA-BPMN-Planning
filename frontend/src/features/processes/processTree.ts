import type { CallLink, Process, ProcessMap } from "@/lib/api/types";

export interface TreeNode {
  process: Process | null; // null: the call names a process nobody registered yet
  link: CallLink | null; // how the parent reaches it; null for a root
  children: TreeNode[];
  cycle: boolean; // already higher up on this path; not expanded again
}

export interface ProcessTree {
  roots: TreeNode[]; // the L0 processes: the top of the decomposition by definition
  unlinked: Process[]; // processes below L0 (or without a level) that no diagram calls
}

const byLevelThenName = (a: Process, b: Process) =>
  (a.level ?? 9) - (b.level ?? 9) || a.name.localeCompare(b.name);

/** The decomposition as a tree: each process under the call activity that runs it. */
export function buildTree(map: ProcessMap): ProcessTree {
  const byId = new Map(map.processes.map((p) => [p.id, p]));
  const called = new Set(map.links.map((l) => l.to_process).filter((id): id is string => id !== null));
  const linksFrom = (id: string) => map.links.filter((l) => l.from_process === id);

  const grow = (process: Process, link: CallLink | null, path: Set<string>): TreeNode => ({
    process,
    link,
    cycle: false,
    children: linksFrom(process.id).map((child) => {
      const target = child.to_process ? byId.get(child.to_process) ?? null : null;
      if (target === null) return { process: null, link: child, children: [], cycle: false };
      if (path.has(target.id)) return { process: target, link: child, children: [], cycle: true };
      return grow(target, child, new Set([...path, target.id]));
    }),
  });

  const sorted = [...map.processes].sort(byLevelThenName);
  return {
    roots: sorted.filter((p) => p.level === 0).map((p) => grow(p, null, new Set([p.id]))),
    unlinked: sorted.filter((p) => p.level !== 0 && !called.has(p.id)),
  };
}
