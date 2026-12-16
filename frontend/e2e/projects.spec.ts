import { expect, test, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

const fixturesDir = fileURLToPath(new URL("./fixtures", import.meta.url));
const sampleRepo = `${fixturesDir}/sample-repo`;
const shopRepo = `${fixturesDir}/shop`;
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
  await expect(page.getByText("No .bpmn files in this folder")).toBeVisible();
  await screenshotAtWidths(page, "new-project");
  await page.getByRole("button", { name: "Create project" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "sample-repo" })).toBeVisible();
  await expect(page.getByText(sampleRepo)).toBeVisible();

  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Project name").fill("Sample shop");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sample shop" })).toBeVisible();
  await screenshotAtWidths(page, "project-detail");

  await page.getByRole("link", { name: "Back to All projects" }).click();
  // The sidebar lists the projects too; the card on the page is the one under test.
  const main = page.getByRole("main");
  await expect(main.getByRole("link", { name: "Sample shop" })).toBeVisible();
  await screenshotAtWidths(page, "projects-list");

  await main.getByRole("link", { name: "Sample shop" }).click();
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

test("closing a dialog returns focus to the button that opened it", async ({ page }) => {
  await page.goto("/projects/new");
  await page.getByLabel("Project name").fill("Focus check");
  await page.getByLabel("Project folder").fill(`${fixturesDir}/focus-repo`);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Focus check" })).toBeVisible();

  const rename = page.getByRole("button", { name: "Rename" });
  await rename.click();
  await expect(page.getByLabel("Project name")).toBeFocused();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).last().click();
  await expect(rename).toBeFocused();

  await page.getByRole("button", { name: "Delete project" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("processes found in the folder are added with the project", async ({ page }) => {
  await page.goto("/projects/new");
  await page.getByLabel("Project name").fill("Shop with BPMN");
  await page.getByLabel("Project folder").fill(shopRepo);

  const found = page.getByRole("checkbox", { name: "Mini ERP" });
  await expect(found).toBeChecked();
  await expect(page.getByText("docs/bpmn/l2-procure-to-pay.bpmn · P2P-L2-001")).toBeVisible();
  await screenshotAtWidths(page, "new-project-bpmn-found");
  await page.getByRole("button", { name: "Create project" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Shop with BPMN" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: /Mini ERP/ })).toBeVisible();

  await page.getByRole("button", { name: "Delete project" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("mobile navigation drawer stays out of reach until opened", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");

  // Closed drawer is inert: the first Tab lands on the menu button, not inside the drawer.
  const menu = page.getByRole("button", { name: "Open navigation" });
  await expect(page.locator("aside")).toHaveAttribute("inert", "");
  await page.keyboard.press("Tab");
  await expect(menu).toBeFocused();

  await menu.click();
  const drawer = page.getByRole("dialog", { name: "Main navigation" });
  await expect(drawer).toBeVisible();
  await expect(page.getByRole("button", { name: "Close navigation" })).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await expect(menu).toBeFocused();
});
