import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DecisionBranches } from "./DecisionBranches";
import type { DecisionView } from "./decision";

const decision: DecisionView = {
  gateway: "GW-LV-BALANCE",
  question: "Sisa cuti cukup?",
  after: "Periksa sisa cuti",
  branches: [
    { to: "LV-002", toName: "Tinjau permintaan cuti", label: "Cukup", condition: "days <= remainingDays", isDefault: false, isNew: false },
    { to: "LV-006", toName: "Tolak pengajuan otomatis", label: "Tidak cukup", condition: null, isDefault: true, isNew: true },
  ],
};

describe("DecisionBranches", () => {
  it("shows the question, where it sits, and one row per outcome", () => {
    render(<DecisionBranches decision={decision} />);

    expect(screen.getByText("Sisa cuti cukup?")).toBeInTheDocument();
    expect(screen.getByText("after Periksa sisa cuti")).toBeInTheDocument();
    const rows = within(screen.getByRole("list", { name: "Outcomes" })).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("CukupTinjau permintaan cutiIf days <= remainingDays");
    expect(rows[1]).toHaveTextContent("Tidak cukupTolak pengajuan otomatisOtherwise");
  });

  it("names the branch a change is about", () => {
    render(<DecisionBranches decision={decision} branchChange="added" />);

    const rows = screen.getAllByRole("listitem");
    expect(rows[1]).toHaveTextContent("new");
    expect(rows[0]).not.toHaveTextContent("new");
  });
});
