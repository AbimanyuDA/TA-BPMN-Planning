import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { renderRoutes } from "@/test/render";
import { ProjectSwitcher } from "./ProjectSwitcher";

function show() {
  server.use(
    http.get("/api/v1/projects", () =>
      HttpResponse.json({
        items: [
          { id: "pr1", name: "Simple Cuti (studi kasus τ)", root_path: "/Users/abi/Project/Simple-Cuti-tau" },
          { id: "pr2", name: "Simple Cuti", root_path: "/Users/abi/Project/Simple-Cuti" },
        ],
      }),
    ),
  );
  renderRoutes(
    [
      { path: "/projects/pr1", element: <ProjectSwitcher projectId="pr1" /> },
      { path: "/projects/pr2", element: <p>Second project</p> },
    ],
    "/projects/pr1",
  );
}

describe("ProjectSwitcher", () => {
  it("names the open project and its folder", async () => {
    show();
    const button = await screen.findByRole("button", { name: /Simple Cuti \(studi kasus τ\)/ });
    expect(button).toHaveTextContent("~/Project/Simple-Cuti-tau");
    expect(button).toHaveAttribute("aria-expanded", "false");
  });

  it("lists every project with the open one marked, and moves to another", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: /Simple Cuti \(studi kasus τ\)/ }));

    expect(screen.getByRole("link", { name: /Simple Cuti \(studi kasus τ\)/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /All projects/ })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: /New project/ })).toHaveAttribute("href", "/projects/new");

    await userEvent.click(screen.getByRole("link", { name: /^Simple Cuti\s*~/ }));
    expect(await screen.findByText("Second project")).toBeInTheDocument();
  });

  it("closes on Escape and gives focus back to the button", async () => {
    show();
    const button = await screen.findByRole("button", { name: /Simple Cuti \(studi kasus τ\)/ });
    await userEvent.click(button);
    expect(screen.getByRole("link", { name: /All projects/ })).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("link", { name: /All projects/ })).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });
});
