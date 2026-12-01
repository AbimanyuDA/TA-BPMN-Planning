import { describe, expect, it } from "vitest";
import type { PlanStep } from "@/lib/api/types";
import { changesFromPlans } from "./planChanges";

function step(path: string, action: PlanStep["action"], title: string): PlanStep {
  return {
    id: "S",
    change_ids: [],
    layer: "usecase",
    action,
    target: { path, symbol: null },
    title,
    description: "d",
    rationale: "",
    evidence: [],
    code_sketch: { language: "go", content: "// x" },
    depends_on: [],
    acceptance_criteria: [],
    confidence: 0.8,
    trust: "inferred",
    checklist_items: [],
  };
}

describe("changesFromPlans", () => {
  it("gives one entry per file with every step, named by process when there are several", () => {
    const changes = changesFromPlans([
      { process: "Permintaan cuti", steps: [step("backend/service.go", "MODIFY", "Check the balance")] },
      {
        process: "Lihat sisa cuti",
        steps: [step("backend/service.go", "MODIFY", "Count what is left"), step("backend/m.sql", "CREATE", "Table")],
      },
    ]);

    const service = changes.find((c) => c.path === "backend/service.go");
    expect(service?.steps.map((s) => [s.title, s.process])).toEqual([
      ["Check the balance", "Permintaan cuti"],
      ["Count what is left", "Lihat sisa cuti"],
    ]);
    expect(changes.find((c) => c.path === "backend/m.sql")?.action).toBe("CREATE");
  });

  it("calls a file new when any plan creates it", () => {
    const changes = changesFromPlans([
      { steps: [step("a.ts", "MODIFY", "x")] },
      { steps: [step("a.ts", "CREATE", "y")] },
    ]);
    expect(changes[0]?.action).toBe("CREATE");
  });
});
