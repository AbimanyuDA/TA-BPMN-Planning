import { describe, expect, it } from "vitest";
import type { PlanStep } from "@/lib/api/types";
import { groupByService, serviceOf } from "./services";

function step(path: string, layer: PlanStep["layer"], action: PlanStep["action"] = "MODIFY", id = "S1"): PlanStep {
  return {
    id,
    change_ids: [],
    layer,
    action,
    target: { path, symbol: null },
    title: "",
    description: "",
    rationale: "",
    evidence: [],
    code_sketch: null,
    depends_on: [],
    acceptance_criteria: [],
    confidence: 0.8,
    trust: "confirmed_baseline",
    checklist_items: [],
  };
}

describe("serviceOf", () => {
  it.each([
    ["frontend/features/leave/leave-request-form.tsx", "ui", "frontend"],
    ["frontend/lib/api.ts", "api", "frontend"],
    ["web/src/app.css", "style", "frontend"],
    ["backend/internal/leave/application/service.go", "usecase", "backend"],
    ["backend/internal/leave/adapter/postgres/store.go", "db", "backend"],
    ["backend/migrations/000003_leave_balances.up.sql", "db", "database"],
    ["db/schema.sql", "db", "database"],
    ["backend/internal/leave/domain/leave_request_test.go", "test", "tests"],
    ["frontend/features/leave/leave-request-form.test.tsx", "ui", "tests"],
    ["e2e/leave.spec.ts", "test", "tests"],
    ["src/components/Form.tsx", "ui", "frontend"],
    ["src/handlers/leave.py", "api", "backend"],
    ["README.md", "usecase", "backend"],
  ] as const)("%s is %s → %s", (path, layer, service) => {
    expect(serviceOf(step(path, layer))).toBe(service);
  });
});

describe("groupByService", () => {
  it("keeps the order frontend, backend, database, tests and counts files", () => {
    const groups = groupByService([
      step("backend/migrations/000003_x.up.sql", "db", "CREATE", "S1"),
      step("frontend/lib/api.ts", "api", "MODIFY", "S2"),
      step("frontend/features/a.tsx", "ui", "MODIFY", "S3"),
      step("frontend/features/a.tsx", "style", "MODIFY", "S4"),
      step("backend/x_test.go", "test", "CREATE", "S5"),
    ]);

    expect(groups.map((g) => g.service)).toEqual(["frontend", "database", "tests"]);
    expect(groups[0]).toMatchObject({ created: 0, changed: 2, removed: 0 });
    expect(groups[0]?.steps.map((s) => s.id)).toEqual(["S2", "S3", "S4"]);
    expect(groups[1]).toMatchObject({ created: 1, changed: 0 });
  });
});
