import type { Change, PlanChange } from "@/lib/api/types";

export interface DecisionBranch {
  to: string;
  toName: string;
  label: string | null;
  condition: string | null;
  isDefault: boolean;
  isNew: boolean; // the branch an ADD_BRANCH / REMOVE_BRANCH change is about
}

export interface DecisionView {
  gateway: string;
  question: string;
  after: string | null;
  branches: DecisionBranch[];
}

const DECISION_TYPES = new Set(["ADD_DECISION", "REMOVE_DECISION"]);
const BRANCH_TYPES = new Set(["ADD_BRANCH", "REMOVE_BRANCH"]);

const text = (value: unknown): string | null => (typeof value === "string" && value !== "" ? value : null);
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/**
 * The decision a change describes, if any: a new or removed decision, or a branch added to or
 * removed from a decision (the backend sends the whole decision along). Details come from the
 * API untyped, so anything malformed is left out rather than shown wrong.
 */
export function decisionOf(change: Pick<Change | PlanChange, "type" | "details">): DecisionView | null {
  const details = change.details ?? {};
  const source = DECISION_TYPES.has(change.type)
    ? details
    : BRANCH_TYPES.has(change.type)
      ? details.decision
      : null;
  if (!isRecord(source) || !Array.isArray(source.branches)) return null;
  const highlighted = text(details.to) ?? text(details.to_old);
  const branches = source.branches.filter(isRecord).flatMap((branch): DecisionBranch[] => {
    const to = text(branch.to);
    if (to === null) return [];
    return [
      {
        to,
        toName: text(branch.to_name) ?? to,
        label: text(branch.label),
        condition: text(branch.condition),
        isDefault: branch.default === true,
        isNew: BRANCH_TYPES.has(change.type) && to === highlighted,
      },
    ];
  });
  return {
    gateway: text(source.gateway) ?? "",
    question: text(source.name) ?? "",
    after: text(source.after_name),
    branches,
  };
}
