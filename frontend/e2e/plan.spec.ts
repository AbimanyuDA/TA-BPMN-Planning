import { expect, test } from "@playwright/test";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const fixtureRepo = fileURLToPath(new URL("../../backend/tests/fixtures/repo", import.meta.url));
const p2pPath = fileURLToPath(new URL("../../backend/tests/fixtures/bpmn/simple-erp/l2-procure-to-pay.bpmn", import.meta.url));

/** "Check budget" between "Submit purchase request" and "Review purchase request". */
function withBudgetCheck(xml: string): string {
  return xml
    .replace(
      '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-002" targetRef="PUR-PR-003" />',
      '<bpmn:sequenceFlow id="FLOW-P2P-003" sourceRef="PUR-PR-002" targetRef="PUR-PR-004" />' +
        '<bpmn:sequenceFlow id="FLOW-P2P-003B" sourceRef="PUR-PR-004" targetRef="PUR-PR-003" />',
    )
    .replace('<bpmn:userTask id="PUR-PR-003"', '<bpmn:userTask id="PUR-PR-004" name="Check budget" />\n    <bpmn:userTask id="PUR-PR-003"');
}

test("generate a plan for a saved draft and read it", async ({ page }) => {
  test.setTimeout(240_000);
  const root = join(realpathSync(mkdtempSync(join(tmpdir(), "plan-e2e-"))), "erp");
  cpSync(fixtureRepo, root, { recursive: true });
  mkdirSync(join(root, "docs", "bpmn"), { recursive: true });
  const p2p = readFileSync(p2pPath, "utf8");
  cpSync(p2pPath, join(root, "docs", "bpmn", "p2p.bpmn"));
  const api = page.request;

  const project = await (await api.post("/api/v1/projects", { data: { name: "Plan ERP", root_path: root } })).json();
  try {
    const index = await (await api.post(`/api/v1/projects/${project.id}/index`)).json();
    await expect
      .poll(async () => (await (await api.get(`/api/v1/jobs/${index.id}`)).json()).status, { timeout: 150_000 })
      .toBe("done");
    const process = await (
      await api.post(`/api/v1/projects/${project.id}/processes`, {
        data: { source_path: "docs/bpmn/p2p.bpmn", bpmn_process_id: "P2P-L2-001" },
      })
    ).json();
    await api.post(`/api/v1/processes/${process.id}/mapping/links`, {
      data: { activity_id: "PUR-PR-002", layer: "api", target: { kind: "route", ref: "POST /purchase-requests/{}/{}" } },
    });
    expect((await api.put(`/api/v1/processes/${process.id}/draft`, { data: { xml: withBudgetCheck(p2p) } })).ok()).toBe(true);

    await page.goto(`/processes/${process.id}`);
    await expect(page.getByText(/Inserted "Check budget"/)).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "Generate plan" }).click();
    await expect(page.getByText("Plan version 1 is ready.")).toBeVisible({ timeout: 60_000 });
    await page.getByRole("link", { name: "Open plan" }).click();

    await expect(page.getByRole("heading", { level: 1, name: "Change plan v1" })).toBeVisible();
    await expect(page.getByText("Complete", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Checklist coverage" })).toBeVisible();

    await expect(page.getByRole("heading", { name: "What changes where" })).toBeVisible();
    await page.getByRole("tab", { name: "Steps by service" }).click();
    await expect(page).toHaveURL(/tab=steps/);
    // Steps are grouped by the part of the system they change; the handler is backend code.
    const backend = page.getByRole("region", { name: "Backend" });
    await expect(backend.getByText("backend/internal/purchasing/adapter/http/handler.go").first()).toBeVisible();
    await expect(page.getByText("From a confirmed link").first()).toBeVisible();
    await page.getByRole("tab", { name: "Agent trace" }).click();
    await expect(page.getByRole("cell", { name: "review" })).toBeVisible();

    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Markdown" }).click();
    expect((await download).suggestedFilename()).toBe("plan-v1.md");

    await page.getByRole("tab", { name: "Steps" }).click();
    await page.setViewportSize({ width: 1440, height: 1200 });
    await page.screenshot({ path: "test-results/screens/plan-1440.png", fullPage: true, animations: "disabled" });
    await page.setViewportSize({ width: 390, height: 900 });
    await page.screenshot({ path: "test-results/screens/plan-390.png", fullPage: true, animations: "disabled" });
    await page.setViewportSize({ width: 1440, height: 1200 });

    // A question is answered from the plan and links to the step it relies on.
    const message = page.getByRole("textbox", { name: "Message about this plan" });
    await message.fill("Kenapa ada migrasi baru?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText("Langkah S1 menangani hal itu.")).toBeVisible({ timeout: 60_000 });
    await expect(message).toHaveValue("");

    // A change request makes version 2; the reply links to it and to the comparison.
    await message.fill("Tolak pengajuan bila anggaran habis");
    await message.press("ControlOrMeta+Enter");
    await expect(page.getByText("Made version 2")).toBeVisible({ timeout: 60_000 });
    await page.getByRole("link", { name: "Compare" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Change plan v2" })).toBeVisible();
    await expect(page).toHaveURL(/tab=compare/);
    await expect(page.getByText("From v1 to v2")).toBeVisible();
    await expect(page.getByText("Tolak pengajuan bila anggaran habis", { exact: true }).first()).toBeVisible();
    const changed = page.getByRole("region", { name: "API" }).getByRole("article").first();
    await expect(changed.getByText("Changed", { exact: true })).toBeVisible();
    await changed.getByText("What changed: description").click();
    await expect(changed.getByText(/Add the budget check\. Tolak pengajuan bila anggaran habis/)).toBeVisible();
    await expect(page.getByText("Revised from v1")).toBeVisible();

    await page.screenshot({ path: "test-results/screens/plan-compare-1440.png", fullPage: true, animations: "disabled" });
    await page.setViewportSize({ width: 390, height: 900 });
    await page.screenshot({ path: "test-results/screens/plan-compare-390.png", fullPage: true, animations: "disabled" });
  } finally {
    await api.delete(`/api/v1/projects/${project.id}`);
    rmSync(root, { recursive: true, force: true });
  }
});
