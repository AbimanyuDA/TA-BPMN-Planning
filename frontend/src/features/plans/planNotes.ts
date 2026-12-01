import type { Plan, PlanNoticeKind } from "@/lib/api/types";

export type NoteKind = "finding" | "missing" | "question" | PlanNoticeKind;

export interface ImplementerNote {
  kind: NoteKind;
  text: string;
  /** The other process a notice is about, to link to it. */
  processId: string | null;
}

// The same order as the Markdown (backend app/plans/implementer_notes.py): what may change the
// code most comes first, context last.
const ORDER: NoteKind[] = [
  "unclear_match",
  "unclear_gateway",
  "conflict",
  "finding",
  "missing",
  "question",
  "early_design",
  "no_longer_called",
  "not_called",
  "outside_app",
  "detailed_elsewhere",
];

type Source = Pick<Plan, "notices" | "open_questions" | "review" | "checklist_coverage"> & Partial<Pick<Plan, "changes">>;

/** What the planner did not settle in one plan, as written into its Markdown for the implementer:
 * undecided matches and gateways, high review findings, checklist items no step covers, open
 * questions, and the notices about other processes. Nothing here has to be fixed before planning. */
export function notesOf(plan: Source): ImplementerNote[] {
  const missing = plan.checklist_coverage.filter((c) => c.status === "missing");
  // The planner's own feedback for its fix round repeats each missing item as a finding.
  const echoes = new Set(missing.map((c) => `Nothing addresses ${c.item_id} (${c.text}) for ${c.change_id}. Add the step.`));
  const summaries = new Map((plan.changes ?? []).map((c) => [c.id, c.summary]));
  const byText = new Map<string, string[]>();
  for (const c of missing) {
    const change = summaries.get(c.change_id) ?? c.change_id;
    const list = byText.get(c.text) ?? [];
    if (!list.includes(change)) byText.set(c.text, [...list, change]);
  }
  const notes: ImplementerNote[] = [
    ...plan.review.findings
      .filter((f) => f.severity === "high" && !echoes.has(f.message))
      .map((f) => ({ kind: "finding" as const, text: f.message, processId: null })),
    ...[...byText.entries()].map(([text, changes]) => ({
      kind: "missing" as const,
      text: `${text} (for: ${changes.join("; ")})`,
      processId: null,
    })),
    ...plan.open_questions.map((q) => ({ kind: "question" as const, text: q, processId: null })),
    ...(plan.notices ?? []).map((n) => ({ kind: n.kind, text: n.message, processId: n.process_id })),
  ];
  return sortNotes(notes);
}

export function sortNotes(notes: ImplementerNote[]): ImplementerNote[] {
  return [...notes].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
}
