import { expect, test, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

const fixturesDir = fileURLToPath(new URL("./fixtures", import.meta.url));
const sampleRepo = `${fixturesDir}/sample-repo`;
const WIDTHS = [1440, 1024, 768, 390] as const;

async function screenshotAtWidths(page: Page, name: string) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    // Let the resize and any breakpoint transition finish before capturing.
    await page.waitForFunction((w) => window.innerWidth === w, width);
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
    await page.screenshot({
      path: `test-results/screens/${name}-${width}.png`,
      fullPage: true,
      animations: "disabled",
    });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("register, rename and delete a project", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
  await screenshotAtWidths(page, "projects-empty");

  await page.getByRole("main").getByRole("link", { name: "New project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "New project" })).toBeVisible();

  // Open the browser at the fixtures folder and pick the sample repository from the list.
  await page.getByLabel("Project folder").fill(fixturesDir);
  await page.getByRole("button", { name: "Browse" }).click();
  const dialog = page.getByRole("dialog", { name: "Choose project folder" });
  await dialog.getByRole("button", { name: /sample-repo/ }).click();
  await expect(dialog.getByText(sampleRepo)).toBeVisible();
  await dialog.getByRole("button", { name: "Use this folder" }).click();

  await expect(page.getByLabel("Project folder")).toHaveValue(sampleRepo);
  await expect(page.getByLabel("Project name")).toHaveValue("sample-repo");
  await screenshotAtWidths(page, "new-project");
  await page.getByRole("button", { name: "Create project" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "sample-repo" })).toBeVisible();
  await expect(page.getByText(sampleRepo)).toBeVisible();

  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Project name").fill("Sample shop");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sample shop" })).toBeVisible();
  await screenshotAtWidths(page, "project-detail");

  await page.getByRole("link", { name: "Projects" }).first().click();
  await expect(page.getByRole("link", { name: "Sample shop" })).toBeVisible();
  await screenshotAtWidths(page, "projects-list");

  await page.getByRole("link", { name: "Sample shop" }).click();
  await page.getByRole("button", { name: "Delete project" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project" }).click();
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
});

test("registering the same folder twice links to the existing project", async ({ page }) => {
  for (const attempt of [1, 2]) {
    await page.goto("/projects/new");
    await page.getByLabel("Project name").fill(`Attempt ${attempt}`);
    await page.getByLabel("Project folder").fill(sampleRepo);
    await page.getByRole("button", { name: "Create project" }).click();
  }

  await expect(page.getByText(/already registered as project 'Attempt 1'/)).toBeVisible();
  await page.getByRole("link", { name: "Open existing project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Attempt 1" })).toBeVisible();
});
