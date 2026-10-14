import type { Job } from "@/lib/api/types";

const TERMINAL = new Set(["done", "failed", "cancelled"]);

export function isRunning(job: Job | null | undefined): boolean {
  return Boolean(job && !TERMINAL.has(job.status));
}

/**
 * The fresher of two copies of a job: the one pushed over SSE and the one from the last status
 * fetch. A finished job beats a running one, and otherwise the one further along wins, so a
 * dropped stream or a slow refetch never freezes or rewinds the progress bar.
 */
export function newerJob(live: Job | null, fetched: Job | null): Job | null {
  if (!fetched) return null;
  if (!live || live.id !== fetched.id) return fetched;
  if (TERMINAL.has(fetched.status)) return fetched;
  if (TERMINAL.has(live.status)) return live;
  return live.progress > fetched.progress ? live : fetched;
}
