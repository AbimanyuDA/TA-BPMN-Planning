import type { PlanStep } from "@/lib/api/types";
import type { FileChange } from "./CodeExplorer";

interface Source {
  /** Set on pages that combine the plans of several processes. */
  process?: string;
  steps: PlanStep[];
}

/** What one or more plans do to each file: the strongest action (create, then remove, then
 * change) and every step on it, in plan order. */
export function changesFromPlans(sources: Source[]): FileChange[] {
  const byPath = new Map<string, FileChange>();
  for (const source of sources) {
    for (const step of source.steps) {
      const known = byPath.get(step.target.path);
      const action = strongest(known?.action, step.action);
      byPath.set(step.target.path, {
        path: step.target.path,
        action,
        layer: known?.layer ?? step.layer,
        steps: [
          ...(known?.steps ?? []),
          {
            title: step.title,
            description: step.description,
            sketch: step.code_sketch,
            ...(source.process ? { process: source.process } : {}),
          },
        ],
      });
    }
  }
  return [...byPath.values()];
}

const RANK: Record<PlanStep["action"], number> = { CREATE: 3, DELETE: 2, MODIFY: 1 };

function strongest(a: PlanStep["action"] | undefined, b: PlanStep["action"]): PlanStep["action"] {
  return a && RANK[a] >= RANK[b] ? a : b;
}
