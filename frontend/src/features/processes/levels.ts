import type { Process } from "@/lib/api/types";

export const LEVELS = [0, 1, 2, 3] as const;

export interface LevelGroup {
  level: number | null; // null: processes nobody put on a level
  processes: Process[];
}

/** L0 to L3 always, so an empty level still shows; processes without a level come last. */
export function byLevel(processes: Process[]): LevelGroup[] {
  return [
    ...LEVELS.map((level) => ({ level, processes: processes.filter((p) => p.level === level) })),
    { level: null, processes: processes.filter((p) => p.level === null || p.level === undefined) },
  ];
}

/** The level in a URL: "0" to "3", or "none"; anything else is not a level page. */
export function parseLevel(raw: string | undefined): number | null | undefined {
  if (raw === "none") return null;
  const level = Number(raw);
  return Number.isInteger(level) && (LEVELS as readonly number[]).includes(level) ? level : undefined;
}

export const levelPath = (projectId: string, level: number | null) =>
  `/projects/${projectId}/levels/${level === null ? "none" : level}`;
