import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { renderRoutes } from "@/test/render";
import { NewProjectPage } from "./NewProjectPage";

const project = {
  id: "p1",
  name: "Simple-ERP",
  root_path: "/Users/abi/Project/Simple-ERP",
  layer_rules: [],
  created_at: "2026-10-14T04:00:00Z",
  updated_at: "2026-10-14T04:00:00Z",
};

function renderPage() {
  return renderRoutes(
    [
      { path: "/projects/new", element: <NewProjectPage /> },
      { path: "/projects/:projectId", element: <p>Project page</p> },
    ],
    "/projects/new",
  );
}

describe("NewProjectPage", () => {
  it("creates a project and opens it", async () => {
    let body: unknown;
    server.use(
      http.post("/api/v1/projects", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(project, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "  Simple ERP ");
    await user.type(screen.getByLabelText(/project folder/i), "/Users/abi/Project/Simple-ERP");
    await user.click(screen.getByRole("button", { name: /add rule/i }));
    await user.type(screen.getByLabelText(/path pattern 1/i), "backend/internal/*/usecase/**");
    await user.selectOptions(screen.getByLabelText(/layer 1/i), "usecase");
    await user.click(screen.getByRole("button", { name: /create project/i }));

    expect(await screen.findByText("Project page")).toBeInTheDocument();
    expect(body).toEqual({
      name: "Simple ERP",
      root_path: "/Users/abi/Project/Simple-ERP",
      layer_rules: [{ glob: "backend/internal/*/usecase/**", layer: "usecase" }],
    });
  });

  it("shows a folder error under the folder field", async () => {
    server.use(
      http.post("/api/v1/projects", () =>
        HttpResponse.json(
          { error: { code: "FOLDER_NOT_FOUND", message: "No folder exists at /nope.", details: {} } },
          { status: 422 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "Ghost");
    await user.type(screen.getByLabelText(/project folder/i), "/nope");
    await user.click(screen.getByRole("button", { name: /create project/i }));

    const folder = screen.getByLabelText(/project folder/i);
    expect(await screen.findByText("No folder exists at /nope.")).toBeInTheDocument();
    expect(folder).toHaveAttribute("aria-invalid", "true");
  });

  it("offers the existing project when the folder is already registered", async () => {
    server.use(
      http.post("/api/v1/projects", () =>
        HttpResponse.json(
          {
            error: {
              code: "PROJECT_EXISTS",
              message: "This folder is already registered as project 'ERP'.",
              details: { project_id: "p9" },
            },
          },
          { status: 409 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "ERP");
    await user.type(screen.getByLabelText(/project folder/i), "/Users/abi/erp");
    await user.click(screen.getByRole("button", { name: /create project/i }));

    const link = await screen.findByRole("link", { name: /open existing project/i });
    expect(link).toHaveAttribute("href", "/projects/p9");
  });

  it("fills folder and name from the folder browser", async () => {
    server.use(
      http.get("/api/v1/fs/directories", ({ request }) => {
        const path = new URL(request.url).searchParams.get("path");
        if (path === "/Users/abi/Project") {
          return HttpResponse.json({
            path: "/Users/abi/Project",
            parent: "/Users/abi",
            entries: [],
            shortcuts: [{ name: "Home", path: "/Users/abi" }],
            truncated: false,
          });
        }
        return HttpResponse.json({
          path: "/Users/abi",
          parent: "/Users",
          entries: [{ name: "Project", path: "/Users/abi/Project", markers: [".git"] }],
          shortcuts: [{ name: "Home", path: "/Users/abi" }],
          truncated: false,
        });
      }),
    );
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("button", { name: /browse/i }));
    const dialog = await screen.findByRole("dialog", { name: /choose project folder/i });
    await user.click(await within(dialog).findByRole("button", { name: /^project/i }));
    await within(dialog).findByText("No subfolders here.");
    await user.click(within(dialog).getByRole("button", { name: /use this folder/i }));

    expect(screen.getByLabelText(/project folder/i)).toHaveValue("/Users/abi/Project");
    expect(screen.getByLabelText(/project name/i)).toHaveValue("Project");
  });
});
