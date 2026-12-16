import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { renderRoutes } from "@/test/render";
import { ProjectNav } from "./ProjectNav";

const proc = (id: string, name: string, level: number) => ({ id, name, level, project_id: "pr1", bpmn_process_id: id });
const plan = (id: string, version: number) => ({
  id,
  version,
  parent_version: null,
  status: "complete",
  created_at: `2026-12-02T14:${10 + version}:00Z`,
  steps: 3,
  changes: 2,
  missing: 0,
});

function show(path: string, current: { processId?: string; planId?: string }) {
  server.use(
    http.get("/api/v1/projects", () =>
      HttpResponse.json({
        items: [
          { id: "pr1", name: "Simple Cuti (studi kasus τ)" },
          { id: "pr2", name: "Simple Cuti" },
        ],
      }),
    ),
    http.get("/api/v1/projects/pr1/process-map", () =>
      HttpResponse.json({
        processes: [proc("l0", "Peta domain", 0), proc("l1", "Pengajuan cuti", 1), proc("l2", "Permintaan cuti", 2), proc("a", "Ajukan permintaan cuti", 3)],
        links: [
          { from_process: "l0", to_process: "l1", element_id: "e1", element_name: "", called_element: "" },
          { from_process: "l1", to_process: "l2", element_id: "e2", element_name: "", called_element: "" },
          { from_process: "l2", to_process: "a", element_id: "e3", element_name: "", called_element: "" },
        ],
      }),
    ),
    http.get("/api/v1/processes/l2/plans", () => HttpResponse.json({ items: [plan("v2id", 2), plan("v1id", 1)], job: null })),
    http.get("/api/v1/processes/a/plans", () => HttpResponse.json({ items: [plan("a1", 1)], job: null })),
    http.get("/api/v1/processes/:id/plans", () => HttpResponse.json({ items: [], job: null })),
    http.get("/api/v1/projects/pr1/project-plans", () => HttpResponse.json({ items: [], job: null })),
  );
  renderRoutes([{ path: "*", element: <ProjectNav projectId="pr1" {...current} /> }], path);
}

describe("ProjectNav", () => {
  it("opens the tree down to the current process and lists its plans", async () => {
    show("/plans/v2id", { processId: "l2", planId: "v2id" });

    const tree = await screen.findByRole("list", { name: "Processes" });
    const current = await within(tree).findByRole("link", { name: /Permintaan cuti/ });
    expect(current).toHaveAttribute("href", "/processes/l2");
    expect(within(tree).getByRole("link", { name: /Peta domain/ })).toBeInTheDocument();
    expect(within(tree).getByRole("link", { name: /Pengajuan cuti/ })).toBeInTheDocument();

    const v2 = await within(tree).findByRole("link", { name: /v2/ });
    expect(v2).toHaveAttribute("href", "/plans/v2id");
    expect(v2).toHaveAttribute("aria-current", "page");
    expect(within(tree).getByRole("link", { name: /v1/ })).toHaveAttribute("href", "/plans/v1id");
    // The L3 below the open process is listed, but folded: its plans are not.
    expect(within(tree).getByRole("link", { name: /Ajukan permintaan cuti/ })).toHaveAttribute("href", "/processes/a");
    expect(within(tree).queryAllByRole("link", { name: /^v1/ })).toHaveLength(1);
  });

  it("unfolds a process on request", async () => {
    show("/processes/l2", { processId: "l2" });

    const tree = await screen.findByRole("list", { name: "Processes" });
    await userEvent.click(await within(tree).findByRole("button", { name: "Show inside Ajukan permintaan cuti" }));

    await waitFor(() => expect(within(tree).getAllByRole("link", { name: /^v1/ }).map((a) => a.getAttribute("href"))).toContain("/plans/a1"));
    await userEvent.click(within(tree).getByRole("button", { name: "Hide inside Permintaan cuti" }));
    expect(within(tree).queryByRole("link", { name: /Ajukan permintaan cuti/ })).not.toBeInTheDocument();
  });

  it("links the project's pages and the way out to every project", async () => {
    show("/projects/pr1", {});

    expect(await screen.findByRole("link", { name: "Overview" })).toHaveAttribute("href", "/projects/pr1");
    expect(screen.getByRole("link", { name: "Process map" })).toHaveAttribute("href", "/projects/pr1/levels/map");
    expect(screen.getByRole("link", { name: "Code" })).toHaveAttribute("href", "/projects/pr1/code");
    expect(await screen.findByRole("button", { name: /Simple Cuti \(studi kasus τ\)/ })).toHaveAttribute("aria-expanded", "false");
  });
});
