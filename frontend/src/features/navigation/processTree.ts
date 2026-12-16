import type { CallLink, Process } from "@/lib/api/types";

export interface ProcessNode {
  process: Process;
  children: ProcessNode[];
}

const UNLEVELLED = 99;

function byLevelThenName(a: Process, b: Process): number {
  return (a.level ?? UNLEVELLED) - (b.level ?? UNLEVELLED) || a.name.localeCompare(b.name);
}

/** The project's processes as the call activities nest them: a process nobody calls is a root;
 * its children are the processes it calls, in the order its call activities were listed. A process
 * called from two places appears under both; a cycle stops at the first repeat. */
export function buildProcessTree(processes: Process[], links: CallLink[]): ProcessNode[] {
  const byId = new Map(processes.map((p) => [p.id, p]));
  const calls = new Map<string, string[]>();
  const called = new Set<string>();
  for (const link of links) {
    if (!link.to_process || !byId.has(link.from_process) || !byId.has(link.to_process)) continue;
    const list = calls.get(link.from_process) ?? [];
    if (!list.includes(link.to_process)) calls.set(link.from_process, [...list, link.to_process]);
    if (link.to_process !== link.from_process) called.add(link.to_process);
  }

  function grow(process: Process, seen: ReadonlySet<string>): ProcessNode {
    const path = new Set(seen).add(process.id);
    const children = (calls.get(process.id) ?? [])
      .filter((id) => !path.has(id))
      .map((id) => grow(byId.get(id) as Process, path));
    return { process, children };
  }

  let roots = processes.filter((p) => !called.has(p.id));
  // Every process is called by another (a pure cycle): start from the highest level instead.
  if (roots.length === 0 && processes.length > 0) roots = [[...processes].sort(byLevelThenName)[0] as Process];
  return [...roots].sort(byLevelThenName).map((p) => grow(p, new Set()));
}

/** Ids of the processes above `id` in the tree, top first; empty when it is a root or absent. */
export function ancestorsOf(tree: ProcessNode[], id: string): string[] {
  for (const node of tree) {
    if (node.process.id === id) return [];
    const below = ancestorsOf(node.children, id);
    if (below.length > 0 || node.children.some((c) => c.process.id === id)) return [node.process.id, ...below];
  }
  return [];
}

/** The process whose call activity starts `id`, the natural "back" from it; null for a root. */
export function callerOf(processes: Process[], links: CallLink[], id: string): Process | null {
  const link = links.find((l) => l.to_process === id && l.from_process !== id);
  return (link && processes.find((p) => p.id === link.from_process)) || null;
}
