import { describe, expect, it } from "vitest";
import { formatElapsed, planSteps } from "./planSteps";

const states = (stage: string, progress: number, sawFixing = false) =>
  planSteps(stage, progress, sawFixing)?.map((s) => `${s.key}:${s.state}`);

describe("planSteps", () => {
  it("marks earlier steps done and later ones pending", () => {
    expect(states("planning", 0.3)).toEqual([
      "context:done",
      "analysing:done",
      "planning:current",
      "checking:pending",
      "fixing:pending",
      "saving:pending",
    ]);
  });

  it("puts the first check and review in one step", () => {
    expect(states("validating", 0.6)?.[3]).toBe("checking:current");
    expect(states("reviewing", 0.65)?.[3]).toBe("checking:current");
  });

  it("counts the check after a second round as part of fixing", () => {
    expect(states("reviewing", 0.9, true)?.slice(3, 5)).toEqual(["checking:done", "fixing:current"]);
  });

  it("shows fixing as skipped when the review found nothing", () => {
    expect(states("saving", 0.97)?.slice(4)).toEqual(["fixing:skipped", "saving:current"]);
    expect(states("saving", 0.97, true)?.slice(4)).toEqual(["fixing:done", "saving:current"]);
  });

  it("starts a revision at the first step", () => {
    expect(states("classifying", 0.05)?.[0]).toBe("context:current");
  });

  it("has no steps for a stage it does not know", () => {
    expect(planSteps("answering", 0.3, false)).toBeNull();
  });
});

describe("formatElapsed", () => {
  it("writes minutes and seconds", () => {
    expect(formatElapsed(0)).toBe("0:00");
    expect(formatElapsed(65.9)).toBe("1:05");
    expect(formatElapsed(3600)).toBe("60:00");
    expect(formatElapsed(-4)).toBe("0:00");
  });
});
