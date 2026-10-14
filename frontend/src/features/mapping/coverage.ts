import type { MarkerKind } from "@/features/processes/BpmnCanvas";
import type { MappedActivity } from "@/lib/api/types";

export type Coverage = "complete" | "partial" | "none";

/** Complete when every layer is decided (linked and confirmed, or marked not applicable). */
export function coverageOf(activity: MappedActivity): Coverage {
  if (activity.decided === activity.layers.length) return "complete";
  return activity.layers.some((l) => l.state !== "missing") ? "partial" : "none";
}

const MARKER: Record<Coverage, MarkerKind> = { complete: "mapped", partial: "partial", none: "unmapped" };

export function markersForCoverage(
  activities: MappedActivity[],
  selectedId: string | null,
): Record<string, MarkerKind[]> {
  return Object.fromEntries(
    activities.map((a) => [a.id, a.id === selectedId ? [MARKER[coverageOf(a)], "selected"] : [MARKER[coverageOf(a)]]]),
  );
}

/** Where to start: the first task with an open layer, or else the first task. */
export function firstOpenTask(activities: MappedActivity[]): string | null {
  return (activities.find((a) => coverageOf(a) !== "complete") ?? activities[0])?.id ?? null;
}
