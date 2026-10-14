import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";

// The backend's fixture repository: a small Go + TSX + SQL + CSS project.
const repo = fileURLToPath(new URL("../../backend/tests/fixtures/repo", import.meta.url));

test("index a project and search its code", async ({ page }) => {
  test.setTimeout(180_000); // first run may load the code embedding model

  await page.goto("/projects/new");
  await page.getByLabel("Project name").fill("Fixture ERP");
  await page.getByLabel("Project folder").fill(repo);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Fixture ERP" })).toBeVisible();

  await expect(page.getByText("Not indexed yet")).toBeVisible();
  await expect(page.getByLabel("Search for")).toBeDisabled();
  await page.getByRole("button", { name: "Index code" }).click();
  await expect(page.getByText(/^Indexed /)).toBeVisible({ timeout: 150_000 });

  const links = page.getByText("Links found").locator("..");
  await expect(links.getByText("API routes")).toBeVisible();
  await expect(page.getByRole("figure").getByText("Files per layer")).toBeVisible();

  await page.getByLabel("Search for").fill("submit purchase request");
  await page.getByRole("button", { name: "Search" }).click();
  const results = page.getByRole("listitem").filter({ hasText: "SubmitPurchaseRequest" });
  await expect(results.first()).toBeVisible();

  await page.getByLabel("Layer").selectOption("ui");
  await page.getByRole("button", { name: "Search" }).click();
  const hits = page.getByRole("list", { name: "Search results" }).getByRole("listitem");
  await expect(hits.filter({ hasNotText: "UI" })).toHaveCount(0);
  const panel = hits.filter({ hasText: "PurchaseRequestPanel" }).first();
  await expect(panel.locator("pre")).toContainText("export function PurchaseRequestPanel");

  await page.setViewportSize({ width: 1440, height: 1400 });
  await page.screenshot({ path: "test-results/screens/code-index-1440.png", fullPage: true, animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 900 });
  await page.screenshot({ path: "test-results/screens/code-index-390.png", fullPage: true, animations: "disabled" });
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.getByRole("button", { name: "Delete project" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project" }).click();
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
});
