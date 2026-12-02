import { topLevel } from "@/features/processes/markers";
import type { Change, ChecklistItem, DiffResult } from "@/lib/api/types";

export interface AblationCompare {
  onlyFull: Change[];
  onlyGeneric: Change[];
  /** Changes both report the same way. */
  shared: number;
  /** What the planner gets only with τ handling: the checklists of the changes only it reports. */
  lost: { change: Change; item: ChecklistItem }[];
}

/** The full method's diff against the ablation's for the same edit, as a reader sees them. */
export function compareAblation(full: DiffResult, generic: DiffResult): AblationCompare {
  const fullChanges = topLevel(full.changes);
  const genericChanges = topLevel(generic.changes);
  const fullIds = new Set(fullChanges.map((c) => c.id));
  const genericIds = new Set(genericChanges.map((c) => c.id));
  const onlyFull = fullChanges.filter((c) => !genericIds.has(c.id));
  return {
    onlyFull,
    onlyGeneric: genericChanges.filter((c) => !fullIds.has(c.id)),
    shared: fullChanges.length - onlyFull.length,
    lost: onlyFull.flatMap((change) => change.checklist.map((item) => ({ change, item }))),
  };
}
