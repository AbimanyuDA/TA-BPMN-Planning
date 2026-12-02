import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { overview, xorAnd } from "./fixtures";
import { TauPanel } from "./TauPanel";

describe("TauPanel", () => {
  it("lists every stack with its rule, its branches and what the code must keep true", () => {
    render(<TauPanel stacks={{ overview, loading: false, error: null }} focused={null} onFocus={() => {}} />);

    expect(screen.getByRole("heading", { name: "Invisible non-prime tasks (τ)" })).toBeInTheDocument();
    expect(screen.getByText("1 stack · 2 τ")).toBeInTheDocument();
    const card = screen.getByText("τ XOR-AND").closest("li") as HTMLElement;
    expect(within(card).getByText("τ XOR-AND")).toBeInTheDocument();
    expect(within(card).getByText("Lebih dari 5 hari?")).toBeInTheDocument();
    expect(within(card).getByText("A choice leads straight into a parallel block.")).toBeInTheDocument();
    expect(within(card).getByText("Verifikasi HRD, Setujui atasan")).toBeInTheDocument();
    expect(within(card).getByText("What the code must keep true (2)")).toBeInTheDocument();
    expect(within(card).getByText(/complete only when every branch is done/)).toBeInTheDocument();
  });

  it("puts a stack in focus on the diagram", async () => {
    const onFocus = vi.fn();
    render(<TauPanel stacks={{ overview, loading: false, error: null }} focused={null} onFocus={onFocus} />);

    await userEvent.click(screen.getByRole("button", { name: "Show on the diagram: τ XOR-AND x1" }));

    expect(onFocus).toHaveBeenCalledWith(xorAnd);
  });

  it("says when a diagram has no τ and when τ handling is off", () => {
    const { rerender } = render(
      <TauPanel stacks={{ overview: { ...overview, stacks: [], taus: 0, counts: {} }, loading: false, error: null }} focused={null} onFocus={() => {}} />,
    );
    expect(screen.getByText(/This diagram has no τ/)).toBeInTheDocument();

    rerender(<TauPanel stacks={{ overview: { handling: "generic", stacks: [], taus: 0, counts: {} }, loading: false, error: null }} focused={null} onFocus={() => {}} />);
    expect(screen.getByText(/τ handling is switched off/)).toBeInTheDocument();
  });
});
