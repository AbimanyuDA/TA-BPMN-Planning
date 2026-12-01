import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderRoutes } from "@/test/render";
import { server } from "@/test/setup";
import { ImplementerNotes } from "./ImplementerNotes";
import { PlanBar } from "./PlanBar";

describe("ImplementerNotes", () => {
  it("is folded and plain: no warning, no way back to the BPMN", async () => {
    const user = userEvent.setup();
    renderRoutes(
      [
        {
          path: "/",
          element: (
            <ImplementerNotes
              notes={[{ kind: "unclear_gateway", text: "Gateway G1 has no single reading.", processId: null }]}
              groups={[{ processId: "p2", name: "Lihat sisa cuti", notes: [{ kind: "question", text: "Count pending leave?", processId: null }] }]}
            />
          ),
        },
      ],
      "/",
    );

    const summary = screen.getByText("Notes for the implementer");
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.queryByText("Gateway G1 has no single reading.")).not.toBeVisible();
    await user.click(summary);

    expect(screen.getByText("Gateway G1 has no single reading.")).toBeVisible();
    expect(screen.getByText("Unclear gateway")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lihat sisa cuti" })).toHaveAttribute("href", "/processes/p2");
    expect(screen.queryByText(/revise the bpmn/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows nothing when there is nothing to note", () => {
    const { container } = renderRoutes([{ path: "/", element: <ImplementerNotes notes={[]} /> }], "/");

    expect(container).toBeEmptyDOMElement();
  });
});

describe("PlanBar", () => {
  it("lets the plan be made with undecided pairs and says how they are planned", async () => {
    let sent: unknown;
    server.use(
      http.get("/api/v1/processes/proc/plans", () => HttpResponse.json({ items: [], job: null })),
      http.post("/api/v1/processes/proc/plans", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ id: "job1", kind: "plan:proc", status: "queued", stage: "queued", progress: 0, message: "", result: null, error: null }, { status: 202 });
      }),
    );
    const user = userEvent.setup();
    renderRoutes(
      [{ path: "/", element: <PlanBar processId="proc" draftSaved undecided={2} decisions={{ confirmed: {}, rejected: [] }} /> }],
      "/",
    );

    expect(screen.getByText(/2 highlighted pairs are undecided: the plan treats them as separate tasks/)).toBeInTheDocument();
    const generate = screen.getByRole("button", { name: "Generate plan" });
    expect(generate).toBeEnabled();
    await user.click(generate);

    await expect.poll(() => sent).toEqual({ confirmed: {}, rejected: [] });
  });

  it("still needs a saved draft", () => {
    server.use(http.get("/api/v1/processes/proc/plans", () => HttpResponse.json({ items: [], job: null })));
    renderRoutes(
      [{ path: "/", element: <PlanBar processId="proc" draftSaved={false} undecided={0} decisions={{ confirmed: {}, rejected: [] }} /> }],
      "/",
    );

    expect(screen.getByRole("button", { name: "Generate plan" })).toBeDisabled();
  });
});
