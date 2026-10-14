import { expect, test, type APIRequestContext } from "@playwright/test";
import { cpSync, mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const fixtureRepo = fileURLToPath(new URL("../../backend/tests/fixtures/repo", import.meta.url));
const p2p = fileURLToPath(new URL("../../backend/tests/fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn", import.meta.url));

/** A fresh copy of the fixture repository with the P2P diagram inside it. */
function makeRepo(): string {
  const root = join(realpathSync(mkdtempSync(join(tmpdir(), "mapping-e2e-"))), "erp");
  cpSync(fixtureRepo, root, { recursive: true });
  mkdirSync(join(root, "docs", "bpmn"), { recursive: true });
  cpSync(p2p, join(root, "docs", "bpmn", "p2p.bpmn"));
  return root;
}

async function setUp(api: APIRequestContext, root: string): Promise<{ projectId: string; processId: string }> {
  const project = await (await api.post("/api/v1/projects", { data: { name: "Mapping ERP", root_path: root } })).json();
  const job = await (await api.post(`/api/v1/projects/${project.id}/index`)).json();
  await expect
    .poll(async () => (await (await api.get(`/api/v1/jobs/${job.id}`)).json()).status, { timeout: 150_000 })
    .toBe("done");
  const process = await (
    await api.post(`/api/v1/projects/${project.id}/processes`, {
      data: { source_path: "docs/bpmn/p2p.bpmn", bpmn_process_id: "P2P-L2-001" },
    })
  ).json();
  return { projectId: project.id, processId: process.id };
}

test("map tasks to code with the agent's suggestions and by hand", async ({ page }) => {
  test.setTimeout(240_000); // indexing may load the code embedding model
  const root = makeRepo();
  const { projectId, processId } = await setUp(page.request, root);

  try {
    await page.goto(`/processes/${processId}`);
    await page.getByRole("link", { name: "Baseline mapping" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Baseline mapping" })).toBeVisible();
    await expect(page.getByText("0 of 91").first()).toBeVisible();
    await expect(page.getByText("Suggestions are checked by fake:scripted")).toBeVisible();

    // The agent, for one task.
    await page.getByRole("navigation", { name: "Tasks" }).getByRole("button", { name: /Submit purchase request/ }).click();
    await expect(page.getByRole("heading", { level: 2, name: "Submit purchase request" })).toBeVisible();
    await page.getByRole("button", { name: "Suggest for this task" }).click();
    await expect(page.getByText(/new suggestions? for 1 task/)).toBeVisible({ timeout: 60_000 });

    const api = page.getByRole("region", { name: "API" });
    const route = api.getByRole("listitem").filter({ hasText: "POST /purchase-requests/{}/{}" });
    await expect(route).toContainText("suggested by the agent");
    await route.getByRole("button", { name: "Confirm" }).click();
    await expect(api.getByText("Linked", { exact: true })).toBeVisible();

    // A decision without code.
    const style = page.getByRole("region", { name: "Style" });
    await style.getByRole("button", { name: "Not applicable" }).click();
    const reasonDialog = page.getByRole("dialog");
    await reasonDialog.getByLabel("Why").fill("Submitting reuses the request form's styles");
    await reasonDialog.getByRole("button", { name: "Mark as not applicable" }).click();
    await expect(style.getByText("Submitting reuses the request form's styles")).toBeVisible();

    // A link by hand, found through the index.
    const state = page.getByRole("region", { name: "State" });
    await state.getByRole("button", { name: "Link code" }).click();
    const linkDialog = page.getByRole("dialog");
    await linkDialog.getByLabel("Find a function, route, table or file").fill("CanTransition");
    await linkDialog.getByRole("radio").first().check();
    await linkDialog.getByRole("button", { name: "Link", exact: true }).click();
    await expect(state.getByText("CanTransition")).toBeVisible();
    await expect(state.getByText("added by hand")).toBeVisible();

    await expect(page.getByText("3 decided")).toBeVisible();

    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export" }).click();
    expect((await download).suggestedFilename()).toMatch(/\.mapping\.json$/);

    await page.setViewportSize({ width: 1440, height: 1200 });
    await page.screenshot({ path: "test-results/screens/mapping-1440.png", fullPage: true, animations: "disabled" });
    await page.setViewportSize({ width: 390, height: 900 });
    await page.screenshot({ path: "test-results/screens/mapping-390.png", fullPage: true, animations: "disabled" });
  } finally {
    await page.request.delete(`/api/v1/projects/${projectId}`);
    rmSync(root, { recursive: true, force: true });
  }
});
