import type { StackInfo, StackOverview } from "@/lib/api/stacks";

/** Long leave needs HR and the manager both: one XOR-AND stack over two τ. */
export const xorAnd: StackInfo = {
  id: "tau:x1>g1",
  kind: "XOR-AND",
  outer: { id: "x1", name: "Lebih dari 5 hari?", type: "XOR" },
  inner: [{ id: "g1", name: "", type: "AND" }],
  joins: [
    { id: "g2", name: "", type: "AND" },
    { id: "x2", name: "", type: "XOR" },
  ],
  taus: [
    { key: "tau:x1>g1", side: "SPLIT", source: "x1", target: "g1", flows: ["F_x1_g1"] },
    { key: "tau:g2>x2", side: "JOIN", source: "g2", target: "x2", flows: ["F_g2_x2"] },
  ],
  branches: [
    { id: "HR", name: "Verifikasi HRD", block: "parallel" },
    { id: "MG", name: "Setujui atasan", block: "parallel" },
  ],
  system_block: false,
  parent: null,
  obligations: [
    { id: "state.sync_all", layer: "state", text: "Status that is complete only when every branch is done (Verifikasi HRD, Setujui atasan)" },
    { id: "ui.progress", layer: "ui", text: "Progress of each branch" },
  ],
};

export const overview: StackOverview = { handling: "full", stacks: [xorAnd], taus: 2, counts: { "XOR-AND": 1 } };
