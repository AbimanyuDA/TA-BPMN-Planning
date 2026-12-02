import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { MarkerKind } from "@/features/processes/BpmnCanvas";
import type { Plan, PlanStep } from "@/lib/api/types";
import { server } from "@/test/setup";
import { PlanDiagramTab } from "./PlanDiagramTab";

// bpmn-js needs a real browser; the stand-in draws each marked element as a button.
vi.mock("@/features/processes/BpmnCanvas", async () => {
  const { forwardRef } = await import("react");
  return {
    BpmnCanvas: forwardRef(function Canvas(props: {
      label: string;
      markers?: Record<string, MarkerKind[]>;
      onElementClick?: (id: string) => void;
    }) {
      return (
        <ul aria-label={props.label}>
          {Object.entries(props.markers ?? {}).map(([id, kinds]) => (
            <li key={id}>
              <button type="button" onClick={() => props.onElementClick?.(id)}>
                {id}: {kinds.join(" ")}
              </button>
            </li>
          ))}
        </ul>
      );
    }),
  };
});

const xml = (tasks: [string, string][]) => `<?xml version="1.0"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">
  <bpmn:process id="P">${tasks.map(([id, name]) => `<bpmn:task id="${id}" name="${name}"/>`).join("")}</bpmn:process>
</bpmn:definitions>`;

const BEFORE = xml([["LV-003", "Catat cuti disetujui"], ["LV-OLD", "Kirim email"]]);
const AFTER = xml([["LV-003", "Catat cuti disetujui"], ["LV-019", "Tandai di kalender tim"]]);

const step = (id: string, change_ids: string[], title: string) =>
  ({ id, change_ids, title, target: { path: `backend/${id}.go`, symbol: null } }) as unknown as PlanStep;

const plan = {
  id: "plan1",
  process_id: "p1",
  changes: [
    { id: "ACTIVITY_ADDED:LV-019", type: "ACTIVITY_ADDED", summary: "Added 'Tandai di kalender tim'", needs_human: false, new_key: "LV-019", old_key: null },
    { id: "ACTIVITY_REMOVED:LV-OLD", type: "ACTIVITY_REMOVED", summary: "Removed 'Kirim email'", needs_human: false, new_key: null, old_key: "LV-OLD" },
  ],
  steps: [step("S1", ["ACTIVITY_ADDED:LV-019"], "Buat tabel kalender tim"), step("S2", ["ACTIVITY_REMOVED:LV-OLD"], "Hapus pengiriman email")],
} as unknown as Plan;

function show(bpmn: { before: string | null; after: string | null }) {
  server.use(
    http.get("/api/v1/plans/plan1/bpmn", () => HttpResponse.json(bpmn)),
    http.post("/api/v1/processes/p1/stacks", () => HttpResponse.json({ handling: "full", stacks: [], taus: 0, counts: {} })),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlanDiagramTab plan={plan} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("PlanDiagramTab", () => {
  it("opens on the diagram after the edit, with the new element coloured and a legend", async () => {
    show({ before: BEFORE, after: AFTER });

    const canvas = await screen.findByRole("list", { name: "BPMN after the edit" });
    expect(within(canvas).getByRole("button", { name: "LV-019: added" })).toBeInTheDocument();
    expect(screen.getByText("New · 1")).toBeInTheDocument();
    expect(screen.getByText(/1 removed element shows on Before/)).toBeInTheDocument();
  });

  it("shows what changed at a clicked element and the steps that handle it", async () => {
    show({ before: BEFORE, after: AFTER });

    await userEvent.click(await screen.findByRole("button", { name: "LV-019: added" }));

    const detail = screen.getByRole("region", { name: "Tandai di kalender tim" });
    expect(within(detail).getByText("Added 'Tandai di kalender tim'")).toBeInTheDocument();
    expect(within(detail).getByRole("link", { name: "S1" })).toHaveAttribute("href", "/?tab=steps#step-S1");
    expect(within(detail).queryByText("Hapus pengiriman email")).not.toBeInTheDocument();
  });

  it("draws what was removed on the diagram before the edit", async () => {
    show({ before: BEFORE, after: AFTER });

    await userEvent.click(await screen.findByRole("tab", { name: "Before" }));

    const canvas = await screen.findByRole("list", { name: "BPMN before the edit" });
    expect(within(canvas).getByRole("button", { name: "LV-OLD: removed" })).toBeInTheDocument();
    expect(screen.getByText("Removed · 1")).toBeInTheDocument();
  });

  it("a change in the list takes the reader to its element", async () => {
    show({ before: BEFORE, after: AFTER });

    await userEvent.click(await screen.findByRole("button", { name: /Removed 'Kirim email'/ }));

    expect(await screen.findByRole("list", { name: "BPMN before the edit" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Kirim email" })).toBeInTheDocument();
  });

  it("says so when the plan's diagram was not kept", async () => {
    show({ before: null, after: null });

    expect(await screen.findByText(/made before the BPMN was kept with it/)).toBeInTheDocument();
  });
});
