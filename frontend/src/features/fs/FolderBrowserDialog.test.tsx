import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { server } from "@/test/setup";
import { FolderBrowserDialog } from "./FolderBrowserDialog";

const listings: Record<string, object> = {
  "/Users/abi": {
    path: "/Users/abi",
    parent: "/Users",
    entries: [{ name: "Project", path: "/Users/abi/Project", markers: [] }],
    shortcuts: [{ name: "Home", path: "/Users/abi" }],
    truncated: false,
  },
  "/Users/abi/Project": {
    path: "/Users/abi/Project",
    parent: "/Users/abi",
    entries: [
      { name: "Locked", path: "/Users/abi/Project/Locked", markers: [] },
      { name: "erp", path: "/Users/abi/Project/erp", markers: [".git"] },
    ],
    shortcuts: [{ name: "Home", path: "/Users/abi" }],
    truncated: false,
  },
};

function serveListings() {
  server.use(
    http.get("/api/v1/fs/directories", ({ request }) => {
      const path = new URL(request.url).searchParams.get("path") ?? "/Users/abi";
      const listing = listings[path];
      if (listing) return HttpResponse.json(listing);
      return HttpResponse.json(
        { error: { code: "FOLDER_NOT_READABLE", message: `The backend cannot read ${path}.`, details: {} } },
        { status: 403 },
      );
    }),
  );
}

function renderDialog(onSelect = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FolderBrowserDialog open onClose={vi.fn()} onSelect={onSelect} />
    </QueryClientProvider>,
  );
  return { onSelect, dialog: screen.getByRole("dialog", { name: "Choose project folder" }) };
}

describe("FolderBrowserDialog", () => {
  it("walks into folders, marks project roots and returns the chosen path", async () => {
    serveListings();
    const user = userEvent.setup();
    const { dialog, onSelect } = renderDialog();

    await user.click(await within(dialog).findByRole("button", { name: /^Project$/ }));
    expect(await within(dialog).findByText(".git")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /Use this folder/ }));

    expect(onSelect).toHaveBeenCalledWith("/Users/abi/Project");
  });

  it("keeps a way out when a folder can't be opened", async () => {
    serveListings();
    const user = userEvent.setup();
    const { dialog } = renderDialog();

    await user.click(await within(dialog).findByRole("button", { name: /^Project$/ }));
    await user.click(await within(dialog).findByRole("button", { name: /^Locked$/ }));

    expect(await within(dialog).findByText(/cannot read \/Users\/abi\/Project\/Locked/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Use this folder" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: /^Home$/ })).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Up one level" }));
    expect(await within(dialog).findByRole("button", { name: /^erp/ })).toBeInTheDocument();
  });
});
