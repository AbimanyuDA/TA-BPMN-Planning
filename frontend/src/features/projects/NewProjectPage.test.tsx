import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { renderRoutes } from "@/test/render";
import { NewProjectPage } from "./NewProjectPage";
import { ProcessImportNotice } from "./ProcessImportNotice";

const project = {
  id: "p1",
  name: "Simple-ERP",
  root_path: "/Users/abi/Project/Simple-ERP",
  layer_rules: [],
  created_at: "2026-10-14T04:00:00Z",
  updated_at: "2026-10-14T04:00:00Z",
};

const FOLDER = "/Users/abi/Project/Simple-ERP";

const CUTI_XML = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D1">
  <bpmn:process id="CUTI-L1" name="Pengajuan cuti"><bpmn:startEvent id="S" /></bpmn:process>
</bpmn:definitions>`;

function renderPage() {
  return renderRoutes(
    [
      { path: "/projects/new", element: <NewProjectPage /> },
      {
        path: "/projects/:projectId",
        element: (
          <>
            <p>Project page</p>
            <ProcessImportNotice />
          </>
        ),
      },
    ],
    "/projects/new",
  );
}

/** The folder scan answers with these files; returns the bodies the page registers as processes. */
function serveFolder(items: unknown[], addProcess?: (body: unknown) => Response) {
  const added: unknown[] = [];
  server.use(
    http.get("/api/v1/fs/bpmn-files", () => HttpResponse.json({ items })),
    http.post("/api/v1/projects", () => HttpResponse.json(project, { status: 201 })),
    http.post("/api/v1/projects/p1/processes", async ({ request }) => {
      const body = await request.json();
      added.push(body);
      return addProcess?.(body) ?? HttpResponse.json({ id: `proc${added.length}` }, { status: 201 });
    }),
  );
  return added;
}

/** Create waits for the folder scan, as a user would see it do. */
async function clickCreate(user: ReturnType<typeof userEvent.setup>) {
  const button = screen.getByRole("button", { name: /create project/i });
  await waitFor(() => expect(button).toBeEnabled());
  await user.click(button);
}

beforeEach(() => {
  server.use(http.get("/api/v1/fs/bpmn-files", () => HttpResponse.json({ items: [] })));
});

describe("NewProjectPage BPMN processes", () => {
  it("ticks every process found in the folder and registers the ticked ones with the project", async () => {
    const added = serveFolder([
      {
        path: "docs/bpmn/level-1/l1-pengajuan.bpmn",
        processes: [{ id: "CUTI-L1", name: "Pengajuan cuti", level: 1 }],
        error: null,
      },
      {
        path: "docs/bpmn/level-2/l2-permintaan.bpmn",
        processes: [{ id: "REQ-L2", name: "Permintaan cuti", level: 2 }],
        error: null,
      },
      { path: "docs/old.bpmn", processes: [], error: "No BPMN process in this file." },
    ]);
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "ERP");
    await user.type(screen.getByLabelText(/project folder/i), FOLDER);

    const first = await screen.findByRole("checkbox", { name: /pengajuan cuti/i });
    const second = screen.getByRole("checkbox", { name: /permintaan cuti/i });
    expect(first).toBeChecked();
    expect(second).toBeChecked();
    expect(screen.getByText("No BPMN process in this file.", { exact: false })).toBeInTheDocument();

    await user.click(second);
    await user.click(screen.getByRole("button", { name: /create project/i }));

    expect(await screen.findByText("Project page")).toBeInTheDocument();
    expect(added).toEqual([{ source_path: "docs/bpmn/level-1/l1-pengajuan.bpmn", bpmn_process_id: "CUTI-L1" }]);
  });

  it("puts the upload first when the folder has no BPMN, and registers what was uploaded", async () => {
    const added = serveFolder([]);
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "ERP");
    await user.type(screen.getByLabelText(/project folder/i), FOLDER);

    expect(await screen.findByText(/no \.bpmn files in this folder/i)).toBeInTheDocument();
    const file = new File([CUTI_XML], "pengajuan.bpmn", { type: "application/xml" });
    await user.upload(screen.getByLabelText(/upload \.bpmn files/i), file);

    expect(await screen.findByRole("checkbox", { name: /pengajuan cuti/i })).toBeChecked();
    await user.click(screen.getByRole("button", { name: /create project/i }));

    expect(await screen.findByText("Project page")).toBeInTheDocument();
    expect(added).toEqual([{ xml: CUTI_XML, file_name: "pengajuan.bpmn", bpmn_process_id: "CUTI-L1" }]);
  });

  it("says so when an uploaded file has no process in it", async () => {
    serveFolder([]);
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project folder/i), FOLDER);
    await screen.findByText(/no \.bpmn files in this folder/i);
    await user.upload(
      screen.getByLabelText(/upload \.bpmn files/i),
      new File(["<notes/>"], "notes.bpmn", { type: "application/xml" }),
    );

    expect(await screen.findByText(/notes\.bpmn has no bpmn process in it/i)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("opens the project even when a process could not be added, and says which one", async () => {
    serveFolder(
      [
        {
          path: "docs/l1.bpmn",
          processes: [{ id: "CUTI-L1", name: "Pengajuan cuti", level: 1 }],
          error: null,
        },
      ],
      () =>
        HttpResponse.json(
          { error: { code: "BPMN_INVALID", message: "The process has no start event.", details: {} } },
          { status: 422 },
        ),
    );
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText(/project name/i), "ERP");
    await user.type(screen.getByLabelText(/project folder/i), FOLDER);
    await screen.findByRole("checkbox", { name: /pengajuan cuti/i });
    await user.click(screen.getByRole("button", { name: /create project/i }));

    expect(await screen.findByText("Project page")).toBeInTheDocument();
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent(/1 process could not be added/i);
    expect(notice).toHaveTextContent("Pengajuan cuti");
    expect(notice).toHaveTextContent("The process has no start event.");
  });
});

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
    await clickCreate(user);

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
    await clickCreate(user);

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
    await clickCreate(user);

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
