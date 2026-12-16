import { expect, test, type Locator, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

const shop = fileURLToPath(new URL("./fixtures/shop", import.meta.url));
const WIDTHS = [1440, 1024, 390] as const;

/** Clicks the middle of a diagram element the way a user would; SVG hit areas fail Playwright's
 *  actionability checks. */
async function clickShape(page: Page, shape: Locator) {
  const box = await shape.boundingBox();
  if (!box) throw new Error("shape is not on screen");
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
}

test("editing a process shows the changes against the baseline", async ({ page }) => {
  test.setTimeout(90_000); // the SBERT model loads on the first diff

  await page.goto("/projects/new");
  await page.getByLabel("Project name").fill("Shop");
  await page.getByLabel("Project folder").fill(shop);
  // The folder's process is ticked for the new project; untick it to add it through the dialog.
  const found = page.getByRole("checkbox", { name: "Mini ERP" });
  await expect(found).toBeChecked();
  await found.uncheck();
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Shop" })).toBeVisible();
  await expect(page.getByText("No process yet")).toBeVisible();

  await page.getByRole("button", { name: "Add process" }).click();
  const dialog = page.getByRole("dialog", { name: "Add process" });
  await dialog.getByText("docs/bpmn/l2-procure-to-pay.bpmn · P2P-L2-001").click();
  await dialog.getByRole("button", { name: "Add process" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Mini ERP" })).toBeVisible();
  const editor = page.getByRole("region", { name: "BPMN editor" });
  await expect(editor.locator('[data-element-id="PUR-PR-002"]')).toBeVisible();
  await expect(page.getByText(/No changes from the baseline yet/)).toBeVisible({ timeout: 60_000 });

  // Append a task to "Submit purchase request" with the bpmn-js context pad.
  await clickShape(page, editor.locator('[data-element-id="PUR-PR-002"]'));
  await page.locator('.djs-context-pad [data-action="append.append-task"]').click();
  await page.keyboard.type("Notify requester");
  await clickShape(page, editor.locator('[data-element-id="PUR-CLOSE-001"]'));

  const panel = page.getByRole("region", { name: "Changes" });
  await expect(panel.getByText('Added "Notify requester" (Operator).')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await expect(editor.locator(".cp-added")).toHaveCount(1);

  await panel.getByText('Added "Notify requester" (Operator).').click();
  await expect(panel.getByText("What the plan must cover")).toBeVisible();

  // Switching to the baseline and back keeps the unsaved edit in the editor.
  await page.getByRole("tab", { name: "Baseline" }).click();
  await expect(page.getByRole("region", { name: "Baseline diagram, read only" })).toBeVisible();
  await page.getByRole("tab", { name: "Baseline" }).press("ArrowLeft");
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveAttribute("aria-selected", "true");
  await expect(editor.locator(".cp-added")).toHaveCount(1);
  await expect(editor.getByText("Notify requester")).toBeVisible();

  // "Show on diagram" from the baseline tab brings the editor back.
  await page.getByRole("tab", { name: "Baseline" }).click();
  await panel.getByRole("button", { name: "Show on diagram" }).first().click();
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveAttribute("aria-selected", "true");

  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForFunction((w) => window.innerWidth === w, width);
    // Viewport only: the editor's height follows the viewport, so a full-page capture would stretch it.
    await page.screenshot({ path: `test-results/screens/process-${width}.png`, animations: "disabled" });
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText(/^Draft saved/)).toBeVisible();

  await page.getByRole("link", { name: "Back to Shop" }).click();
  await expect(page.getByText("Draft in progress")).toBeVisible();

  // Clean up: deleting the project takes its process and draft with it.
  await page.getByRole("button", { name: "Delete project" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project" }).click();
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
});
