import type { MarkerKind } from "@/features/processes/BpmnCanvas";
import type { StackOverview } from "@/lib/api/stacks";

type Markers = Record<string, MarkerKind[]>;

export interface TauMarks {
  markers: Markers;
  /** Labels drawn on the flows the τ sit on, keyed by flow id. */
  badges: Record<string, string>;
}

/** Every τ on the canvas: its gateways and flows in the τ colour; the stack in focus outlined with its branches. */
export function tauMarkers(overview: StackOverview | undefined, focused: string | null): TauMarks {
  const markers: Markers = {};
  const badges: Record<string, string> = {};
  const add = (id: string, kind: MarkerKind) => {
    const kinds = markers[id] ?? [];
    if (!kinds.includes(kind)) markers[id] = [...kinds, kind];
  };

  for (const stack of overview?.stacks ?? []) {
    const gateways = [stack.outer, ...stack.inner, ...stack.joins].map((g) => g.id);
    const flows = stack.taus.flatMap((tau) => tau.flows);
    for (const id of [...gateways, ...flows]) add(id, "tau");
    for (const tau of stack.taus) {
      for (const flow of tau.flows) badges[flow] = tau.side === "SPLIT" ? `τ ${stack.kind}` : "τ";
    }
    if (stack.id === focused) {
      for (const id of [...gateways, ...flows, ...stack.branches.map((b) => b.id)]) add(id, "selected");
    }
  }
  return { markers, badges };
}

export function mergeMarkers(first: Markers, second: Markers): Markers {
  const merged: Markers = { ...first };
  for (const [id, kinds] of Object.entries(second)) {
    merged[id] = [...new Set([...(merged[id] ?? []), ...kinds])];
  }
  return merged;
}
