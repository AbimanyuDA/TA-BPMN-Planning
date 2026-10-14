import { describe, expect, it } from "vitest";
import type { Job } from "@/lib/api/types";
import { isRunning, newerJob } from "./jobState";

function job(overrides: Partial<Job>): Job {
  return {
    id: "j1",
    kind: "index",
    project_id: "p1",
    status: "running",
    stage: "parsing",
    progress: 0.2,
    message: "",
    created_at: "2026-10-14T10:00:00Z",
    finished_at: null,
    error: null,
    result: {},
    ...overrides,
  };
}

describe("newerJob", () => {
  it("prefers the server's refetch once it has moved past the live copy", () => {
    const live = job({ progress: 0.4 });
    const fetched = job({ status: "done", progress: 1, stage: "done" });

    expect(newerJob(live, fetched)).toBe(fetched);
  });

  it("keeps the live copy while it is ahead of a slower refetch", () => {
    const live = job({ progress: 0.6 });
    const fetched = job({ progress: 0.3 });

    expect(newerJob(live, fetched)).toBe(live);
  });

  it("ignores a live copy of another job", () => {
    const fetched = job({ id: "j2" });

    expect(newerJob(job({ progress: 0.9 }), fetched)).toBe(fetched);
    expect(newerJob(null, fetched)).toBe(fetched);
    expect(newerJob(job({}), null)).toBeNull();
  });
});

describe("isRunning", () => {
  it("is true only for queued and running jobs", () => {
    expect(isRunning(job({ status: "queued" }))).toBe(true);
    expect(isRunning(job({ status: "done" }))).toBe(false);
    expect(isRunning(null)).toBe(false);
  });
});
