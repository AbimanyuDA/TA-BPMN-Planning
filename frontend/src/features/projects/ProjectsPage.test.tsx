import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { renderRoutes } from "@/test/render";
import { ProjectsPage } from "./ProjectsPage";

const renderPage = () => renderRoutes([{ path: "/", element: <ProjectsPage /> }], "/");

describe("ProjectsPage", () => {
  it("points to new project when the list is empty", async () => {
    server.use(http.get("/api/v1/projects", () => HttpResponse.json({ items: [] })));
    renderPage();

    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New project" })).toHaveAttribute("href", "/projects/new");
  });

  it("lists projects with a link and the shortened folder", async () => {
    server.use(
      http.get("/api/v1/projects", () =>
        HttpResponse.json({
          items: [
            {
              id: "p1",
              name: "Simple ERP",
              root_path: "/Users/abi/Project/Simple-ERP",
              layer_rules: [],
              created_at: "2026-10-14T04:00:00Z",
              updated_at: "2026-10-14T04:00:00Z",
            },
          ],
        }),
      ),
    );
    renderPage();

    expect(await screen.findByRole("link", { name: "Simple ERP" })).toHaveAttribute("href", "/projects/p1");
    expect(screen.getByText("~/Project/Simple-ERP")).toBeInTheDocument();
    expect(screen.getByText("1 project")).toBeInTheDocument();
  });

  it("explains a backend error and offers a retry", async () => {
    server.use(
      http.get("/api/v1/projects", () =>
        HttpResponse.json(
          {
            error: {
              code: "NEO4J_UNAVAILABLE",
              message: "Neo4j is not reachable at bolt://127.0.0.1:7687.",
              details: {},
            },
          },
          { status: 503 },
        ),
      ),
    );
    renderPage();

    expect(await screen.findByText(/neo4j is not reachable/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
