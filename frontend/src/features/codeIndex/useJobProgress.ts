import { useEffect, useRef, useState } from "react";
import { watchJob } from "@/lib/api/codeIndex";
import type { Job } from "@/lib/api/types";
import { isRunning, newerJob } from "@/lib/jobs/jobState";

/**
 * The job as fresh as we know it: pushed over SSE while it runs, merged with the last status fetch
 * (which keeps polling as a fallback). `onSettled` runs when the stream reports the end or fails.
 */
export function useJobProgress(initial: Job | null, onSettled: () => void): Job | null {
  const [live, setLive] = useState<Job | null>(null);
  const settled = useRef(onSettled);
  const runningId = isRunning(initial) && initial ? initial.id : null;

  useEffect(() => {
    settled.current = onSettled;
  });

  useEffect(() => {
    if (!runningId) return;
    return watchJob(
      runningId,
      (update) => {
        setLive(update);
        if (!isRunning(update)) settled.current();
      },
      () => settled.current(),
    );
  }, [runningId]);

  return newerJob(live, initial);
}
