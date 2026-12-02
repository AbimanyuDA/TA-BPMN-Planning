import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Change, DiffResult } from "@/lib/api/types";
import { ChangesPanel } from "./ChangesPanel";

function change(id: string, type: string, summary: string, details: Record<string, unknown> = {}): Change {
  return { id, type, category: "composite", summary, old_key: null, new_key: null, details, needs_human: false, parts: [], covered_by: null, checklist: [] };
}

const diff: DiffResult = {
  matching: { pairs: [], ambiguous: [], unmatched_old: [], unmatched_new: [], warnings: [] },
  changes: [
    change("ACTIVITY_RENAMED:A", "ACTIVITY_RENAMED", "Renamed a step"),
    change("STACK_TYPE_CHANGED:tau:x1>g1", "STACK_TYPE_CHANGED", "The XOR-OR stack became XOR-AND: its block is now a parallel block.", {
      stack: "XOR-AND",
      from: "XOR-OR",
      to: "XOR-AND",
      outer: "x1",
      inner: "g1",
      parallel_branches: ["Surat dokter", "Akta"],
      chosen_branches: [],
    }),
  ],
  relations: [],
  warnings: [],
};

describe("ChangesPanel", () => {
  it("lists τ changes first, under their own heading, with the kind before and after", () => {
    render(<ChangesPanel diff={diff} comparing={false} error={null} onDecide={() => {}} onShow={() => {}} />);

    const [tau, others] = screen.getAllByRole("heading", { level: 3 });
    expect(tau).toHaveTextContent("Invisible task (τ) changes · 1");
    expect(others).toHaveTextContent("Other changes · 1");
    const card = screen.getByText(/stack became XOR-AND/).closest("li") as HTMLElement;
    expect(within(card).getByText("τ stack type")).toBeInTheDocument();
    expect(within(card).getByText("τ XOR-OR")).toBeInTheDocument();
    expect(within(card).getByText("τ XOR-AND")).toBeInTheDocument();
    expect(within(card).getByText("Surat dokter, Akta")).toBeInTheDocument();
  });

  it("offers the same diff without τ handling", async () => {
    const onCompare = vi.fn();
    render(<ChangesPanel diff={diff} comparing={false} error={null} onDecide={() => {}} onShow={() => {}} onCompare={onCompare} />);

    await userEvent.click(screen.getByRole("button", { name: "Compare without τ handling" }));

    expect(onCompare).toHaveBeenCalled();
  });
});
