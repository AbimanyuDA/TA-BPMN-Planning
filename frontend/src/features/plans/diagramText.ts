/** Words for the plan's Diagram tab: the BPMN before and after, with the changes coloured. */
export const diagramText = {
  views: { after: "After", before: "Before" },
  viewsLabel: "Which BPMN to show",
  canvas: { after: "BPMN after the edit", before: "BPMN before the edit" },
  intro:
    "The BPMN this plan was made from. Coloured elements are where the edit is; click one to see what changed there and which steps handle it.",
  legend: { added: "New", changed: "Changed", removed: "Removed", tau: "τ stack" },
  legendLabel: "Colours on the diagram",
  removedOnBefore: (n: number) => `${n} removed ${n === 1 ? "element shows" : "elements show"} on Before.`,
  pick: "Click a coloured element to see what changed there and which steps handle it.",
  unnamed: "Unnamed element",
  nothingHere: "Nothing in this plan changes this element.",
  changesHere: "What changed here",
  steps: "Plan steps",
  noSteps: "No step serves these changes.",
  all: "Every change in this plan",
  noElement: "not on the diagram",
  notKept:
    "This plan was made before the BPMN was kept with it, and the process has changed since, so its diagram cannot be drawn.",
  afterMissing: "The draft this plan was made from has changed since, so only Before can be drawn.",
  loading: "Loading the BPMN…",
  failed: "Could not load the BPMN of this plan",
};
