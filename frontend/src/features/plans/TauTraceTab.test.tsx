import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Plan, PlanStep } from "@/lib/api/types";
import { renderRoutes } from "@/test/render";
import { TauTrace } from "./TauTraceTab";

const step = (id: string, layer: PlanStep["layer"], path: string): PlanStep => ({
  id,
  change_ids: ["STACK_FORMED:tau:x1>g1"],
  layer,
  action: "MODIFY",
  target: { path, symbol: null },
  title: `Keep the block together (${id})`,
  description: "",
  rationale: "",
  evidence: [],
  code_sketch: null,
  depends_on: [],
  acceptance_criteria: [],
  confidence: 0.8,
  trust: "inferred",
  checklist_items: [],
});

const plan = {
  changes: [
    {
      id: "STACK_FORMED:tau:x1>g1",
      type: "STACK_FORMED",
      summary: "New XOR-AND stack: a choice now leads straight into a parallel block.",
      needs_human: false,
      details: { stack: "XOR-AND", outer: "x1", inner: "g1", parallel_branches: ["Verifikasi HRD", "Setujui atasan"] },
    },
  ],
  steps: [step("S1", "state", "backend/internal/leave/domain/leave.go")],
  checklist_coverage: [
    { change_id: "STACK_FORMED:tau:x1>g1", item_id: "state.sync_all", layer: "state", text: "Complete only when every branch is done", status: "addressed", step_ids: ["S1"], reason: null },
    { change_id: "STACK_FORMED:tau:x1>g1", item_id: "test.branches", layer: "test", text: "Tests for each branch", status: "missing", step_ids: [], reason: null },
  ],
} as unknown as Plan;

describe("TauTrace", () => {
  it("follows the τ from the BPMN to the steps that keep its rule", async () => {
    renderRoutes([{ path: "/plans/:id", element: <TauTrace plan={plan} projectId="p1" /> }], "/plans/v1");

    const entry = await screen.findByRole("article");
    expect(within(entry).getByText("τ XOR-AND x1 → g1")).toBeInTheDocument();
    expect(within(entry).getByText("A choice leads straight into a parallel block.")).toBeInTheDocument();
    expect(within(entry).getByText("Every branch runs: Verifikasi HRD, Setujui atasan")).toBeInTheDocument();
    const rows = within(entry).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Complete only when every branch is done");
    expect(rows[0]).toHaveTextContent("Addressed");
    expect(within(rows[0] as HTMLElement).getByRole("link", { name: "S1" })).toHaveAttribute("href", "/plans/v1?tab=steps#step-S1");
    expect(rows[1]).toHaveTextContent("Missing");
    expect(screen.getByRole("link", { name: /compares to planning without τ handling/ })).toHaveAttribute("href", "/projects/p1/eval-stack");
  });
});
