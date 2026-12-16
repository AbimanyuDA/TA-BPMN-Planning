import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Change, DiffRequest, DiffResult } from "@/lib/api/types";
import { server } from "@/test/setup";
import { AblationDialog } from "./AblationDialog";

function change(id: string, checklist: [string, string][] = []): Change {
  return {
    id,
    type: id.split(":")[0] ?? id,
    category: "composite",
    summary: `summary of ${id}`,
    old_key: null,
    new_key: null,
    details: {},
    needs_human: false,
    parts: [],
    covered_by: null,
    checklist: checklist.map(([item, text]) => ({ id: item, layer: "state", text })),
  };
}

const result = (changes: Change[]): DiffResult => ({
  matching: { pairs: [], ambiguous: [], unmatched_old: [], unmatched_new: [], warnings: [] },
  changes,
  relations: [],
  warnings: [],
});

describe("AblationDialog", () => {
  it("diffs the same XML without τ handling and lists what the planner would not get", async () => {
    let sent: DiffRequest | null = null;
    server.use(
      http.post("/api/v1/processes/p1/diff", async ({ request }) => {
        sent = (await request.json()) as DiffRequest;
        return HttpResponse.json(result([change("ADD_BRANCH:x1")]));
      }),
    );
    const full = result([change("STACK_FORMED:tau", [["state.sync_all", "Status complete only when every branch is done"]]), change("ADD_BRANCH:x1")]);

    render(
      <QueryClientProvider client={new QueryClient()}>
        <AblationDialog processId="p1" xml="<xml/>" decisions={{ confirmed: {}, rejected: [] }} full={full} onClose={() => {}} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Checklist items the planner would not get (1)")).toBeInTheDocument();
    expect(screen.getByText("Status complete only when every branch is done")).toBeInTheDocument();
    expect(screen.getByText("summary of STACK_FORMED:tau")).toBeInTheDocument();
    expect(screen.getByText(/Both report the other 1 change the same way/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Without τ handling (generic mode)" })).toBeInTheDocument();
    expect(screen.queryByText(/ablation/i)).not.toBeInTheDocument();
    expect(sent).toMatchObject({ to_xml: "<xml/>", stack_handling: "generic" });
  });
});
