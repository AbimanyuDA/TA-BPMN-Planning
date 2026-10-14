import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { watchJob } from "@/lib/api/codeIndex";
import { queryKeys } from "@/lib/api/queries";
import type { Job } from "@/lib/api/types";

const RUNNING = new Set(["queued", "running"]);

/** The job as the server last reported it, kept live over SSE while it runs. */
export function useJobProgress(projectId: string, initial: Job | null): Job | null {
  const client = useQueryClient();
  const [live, setLive] = useState<Job | null>(null);
  const job = live && initial && live.id === initial.id ? live : initial;
  const runningId = initial && RUNNING.has(initial.status) ? initial.id : null;

  useEffect(() => {
    if (!runningId) return;
    return watchJob(
      runningId,
      (update) => {
        setLive(update);
        if (!RUNNING.has(update.status)) void client.invalidateQueries({ queryKey: queryKeys.index(projectId) });
      },
      () => void client.invalidateQueries({ queryKey: queryKeys.index(projectId) }),
    );
  }, [runningId, projectId, client]);

  return job;
}
