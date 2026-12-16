import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { PageHeader } from "./PageHeader";

describe("PageHeader", () => {
  it("offers a way back to the parent, with the context above the title", () => {
    render(
      <MemoryRouter>
        <PageHeader back={{ label: "Permintaan cuti", to: "/processes/p1" }} context="L2 · Lifecycle" title="Change plan v2" />
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: /Back to Permintaan cuti/ })).toHaveAttribute("href", "/processes/p1");
    expect(screen.getByText("L2 · Lifecycle")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Change plan v2" })).toBeInTheDocument();
  });

  it("has no back link on a top-level page", () => {
    render(
      <MemoryRouter>
        <PageHeader title="Projects" />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
