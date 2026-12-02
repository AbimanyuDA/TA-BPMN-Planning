import { request } from "./client";
import type { ChecklistLayer } from "./types";

export type StackKind = "XOR-AND" | "XOR-OR" | "AND-OR";
export type StackBlock = "parallel" | "chosen";

export interface StackGateway {
  id: string;
  name: string;
  type: string;
}

/** One invisible non-prime task: the two gateways it stands between and the flows joining them. */
export interface StackTau {
  key: string;
  side: "SPLIT" | "JOIN";
  source: string;
  target: string;
  flows: string[];
}

export interface StackBranch {
  id: string;
  name: string;
  block: StackBlock;
}

export interface StackObligation {
  id: string;
  layer: ChecklistLayer;
  text: string;
}

export interface StackInfo {
  id: string;
  kind: StackKind;
  outer: StackGateway;
  inner: StackGateway[];
  joins: StackGateway[];
  taus: StackTau[];
  branches: StackBranch[];
  system_block: boolean;
  parent: string | null;
  /** What the code has to keep true for this stack: the checklist the planner gets for it. */
  obligations: StackObligation[];
}

export interface StackOverview {
  handling: "full" | "generic";
  stacks: StackInfo[];
  taus: number;
  counts: Record<string, number>;
}

/** The stacks of the given XML, which may be an edit that is not saved yet. */
export function getStacks(processId: string, xml: string, signal?: AbortSignal): Promise<StackOverview> {
  return request<StackOverview>(`/processes/${encodeURIComponent(processId)}/stacks`, { method: "POST", json: { xml }, signal });
}
