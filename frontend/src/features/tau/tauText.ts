import type { StackBlock, StackKind } from "@/lib/api/stacks";

/** Words for the invisible non-prime task (τ) wherever it shows: the workspace, the changes, the plan. */
export const tauText = {
  kind: {
    "XOR-AND": {
      rule: "A choice leads straight into a parallel block.",
      meaning: "A case that takes this path has to finish every branch of the block before it goes on.",
    },
    "XOR-OR": {
      rule: "A choice leads straight into a multi-choice block.",
      meaning: "A case that takes this path picks one or more branches, and the merge waits for exactly those.",
    },
    "AND-OR": {
      rule: "A choice between a parallel block and a multi-choice block.",
      meaning: "One path needs every branch, the other only the chosen ones, so each case has to remember which block it is in.",
    },
  } satisfies Record<StackKind, { rule: string; meaning: string }>,
  block: { parallel: "Every branch runs", chosen: "Branches picked per case" } satisfies Record<StackBlock, string>,
  stages: ["Recognise each τ in the diagram", "Detect what the edit does to it", "Turn it into plan steps"],

  panel: {
    tab: "Invisible tasks (τ)",
    title: "Invisible non-prime tasks (τ)",
    intro:
      "Where a choice leads straight into an AND or OR gateway, the BPMN holds a task with no name and no shape: τ. It carries a rule the code has to keep. The planner finds every τ, follows what your edit does to it, and turns that into plan steps.",
    counts: (stacks: number, taus: number) => `${stacks} ${stacks === 1 ? "stack" : "stacks"} · ${taus} τ`,
    none: "This diagram has no τ: no choice leads straight into an AND or OR gateway.",
    off: "τ handling is switched off (STACK_HANDLING=generic), the generic mode of the evaluation. The planner reads every τ as a plain connector.",
    choice: "Choice",
    block: "Block",
    merge: "Merge",
    taus: "τ on the flows",
    split: "split side",
    join: "join side",
    obligations: "What the code must keep true",
    showOnDiagram: "Show on the diagram",
    inside: (id: string) => `Sits inside the stack at ${id}`,
    system: "Only the system works in this block, so the code that runs it keeps it together.",
    loading: "Finding the invisible tasks…",
    failed: "Could not read the invisible tasks",
  },

  changes: {
    heading: "Invisible task (τ) changes",
    others: "Other changes",
    before: "Before",
    now: "Now",
    added: "Branches added",
    removed: "Branches removed",
    compare: "Compare without τ handling",
  },

  ablation: {
    title: "The same edit without τ handling",
    intro:
      "The generic mode of the evaluation: the same diff with every τ read as a plain connector, so stacks are not recognised. Everything else stays the same.",
    full: "With τ handling",
    generic: "Without τ handling (generic mode)",
    onlyFull: "Changes only the full method reports",
    onlyGeneric: "Changes only the generic mode reports",
    lost: "Checklist items the planner would not get",
    shared: (n: number) => `Both report the other ${n} ${n === 1 ? "change" : "changes"} the same way.`,
    nothing: "Nothing.",
    noDifference: "This edit touches no τ, so both report the same changes.",
    evaluation: "Measured over 15 scenarios and 30 plans on the stack evaluation page.",
    loading: "Running the diff without τ handling…",
    failed: "The diff without τ handling failed",
  },

  trace: {
    title: "From invisible task to plan",
    intro:
      "Each τ change in this plan, followed from the BPMN to the code: what the τ means, what the code must keep true because of it, and the steps that do it.",
    source: "τ in the BPMN",
    meaning: "What it means",
    obligation: "What the code must keep true",
    status: "Covered",
    steps: "Plan steps",
    noStep: "No step",
    otherSteps: "Other steps for this change",
    branches: (block: string, names: string[]) => `${block}: ${names.join(", ")}`,
    evaluation: "How this compares to planning without τ handling",
    none: "This plan has no τ change.",
  },
};
