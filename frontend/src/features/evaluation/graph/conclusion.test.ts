import { describe, expect, it } from "vitest";
import type { ComparedPlans, ComparedPart, GraphComparison, Representation } from "@/lib/api/graphCompare";
import { conclude, verdict } from "./conclusion";

const stat = (mean: number) => ({ mean, sd: 0.1, n: 10 });

function group(iteration: string, part: ComparedPart, full: number, text: number, p: number, plans = 10): ComparedPlans {
  return {
    iteration,
    part,
    judge: "judge-model",
    plans_per_mode: { full: plans, generic: plans, text: plans, elements: plans },
    cost: { full: { tokens: 120000, seconds: 80 }, text: { tokens: 60000, seconds: 20 } },
    metrics: [{ metric: "f1", modes: { full: stat(full), generic: stat(0.3), text: stat(text), elements: stat(0.4) }, p: { generic: 0.1, text: p, elements: 0.1 } }],
    scenarios: [],
  };
}

const found = (name: string, tp: number, items: number): Representation => {
  const score = { tp, fp: 0, fn: 16 - tp, precision: null, recall: tp / 16, f1: null };
  return { name, graph: name.startsWith("graph"), score, items, score_new_ids: score, items_new_ids: items };
};
const comparison = (...plans: ComparedPlans[]): GraphComparison => ({
  detection: { scenarios: 15, changes: 16, representations: [found("text", 0, 2729), found("elements", 0, 66), found("graph_generic", 0, 72), found("graph_tau", 16, 88)] },
  plans,
});

describe("verdict", () => {
  it("calls the graph better only with a higher mean and p below 0.05", () => {
    expect(verdict(0.8, 0.6, 0.01)).toBe("better");
    expect(verdict(0.8, 0.6, 0.05)).toBe("higher");
    expect(verdict(0.5, 0.6, 0.7)).toBe("lower");
    expect(verdict(0.5, 0.6, 0.01)).toBe("worse");
    expect(verdict(0.6, 0.6, 1)).toBe("equal");
  });
});

describe("conclude", () => {
  it("rests on the newest held-out scenarios, never on development ones", () => {
    const result = conclude(comparison(group("v4", "held_out", 0.51, 0.58, 0.73), group("v5", "development", 0.9, 0.6, 0.001)));
    expect(result.main).toMatchObject({ iteration: "v4", verdict: "lower" });
  });

  it("takes the next iteration once all its held-out plans are judged", () => {
    const v4 = group("v4", "held_out", 0.51, 0.58, 0.73);
    expect(conclude(comparison(v4, group("v5", "held_out", 0.9, 0.6, 0.01, 5))).main?.iteration).toBe("v4");
    expect(conclude(comparison(v4, group("v5", "held_out", 0.9, 0.6, 0.01))).main).toMatchObject({ iteration: "v5", verdict: "better" });
  });

  it("keeps the earlier iterations next to the main result", () => {
    const result = conclude(comparison(group("v3", "all", 0.77, 0.7, 0.02, 25), group("v4", "held_out", 0.51, 0.58, 0.73), group("v5", "held_out", 0.9, 0.6, 0.01)));
    expect(result.earlier.map((r) => [r.iteration, r.verdict])).toEqual([["v3", "better"], ["v4", "lower"]]);
  });

  it("says how many times more a plan costs with the graph", () => {
    expect(conclude(comparison(group("v4", "held_out", 0.51, 0.58, 0.73))).main).toMatchObject({ tokenRatio: 2, timeRatio: 4 });
  });

  it("reports the extra test next to the main result, never in its place", () => {
    const result = conclude(comparison(group("v5", "held_out", 0.905, 0.629, 0.0007), group("v5", "extra", 0.92, 0.848, 0.1, 15)));
    expect(result.main).toMatchObject({ iteration: "v5", part: "held_out", verdict: "better" });
    expect(result.earlier.map((r) => [r.iteration, r.part, r.verdict])).toEqual([["v5", "extra", "higher"]]);
  });

  it("has no plan result without held-out scenarios", () => {
    expect(conclude(comparison(group("v5", "development", 0.9, 0.6, 0.01))).main).toBeNull();
  });
});
