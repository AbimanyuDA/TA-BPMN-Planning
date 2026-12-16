import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { EvalReport, Recall, Scores } from "@/lib/api/evaluation";
import { renderRoutes } from "@/test/render";
import { server } from "@/test/setup";
import { EvaluationPage } from "./EvaluationPage";
import { EvaluationsCard } from "./EvaluationsCard";
import { projectSlug } from "./text";

const recall = (points: number, covered: number, partial: number, missed: number, lenient: number, strict: number): Recall => ({
  points,
  covered,
  partial,
  missed,
  recall_lenient: lenient,
  recall_strict: strict,
});

const scores = (r: Recall, steps: number, correct: number, precision: number, f1: number, f1Strict: number): Scores => ({
  ...r,
  steps,
  correct_steps: correct,
  false_positives: steps - correct,
  precision,
  f1_lenient: f1,
  f1_strict: f1Strict,
});

const total = scores(recall(33, 21, 8, 4, 75.8, 63.6), 24, 23, 95.8, 84.6, 76.5);

const report: EvalReport = {
  id: "kelola-jatah-cuti",
  title: "Kelola jatah cuti",
  description: "Plan dibandingkan dengan implementasi LLM.",
  date: "2026-11-30",
  implementation_repo: "Simple-Cuti-eval",
  implementor: "Claude",
  judge: "Claude, perlu dicek manusia",
  point_rule: "Satu poin satu perubahan",
  scores: total,
  core: recall(25, 17, 7, 1, 82, 68),
  layers: [
    { layer: "db", ...recall(6, 2, 3, 1, 58.3, 33.3) },
    { layer: "test", ...recall(4, 0, 3, 1, 37.5, 0) },
  ],
  scenarios: [
    {
      id: "A",
      process: "L3 Tetapkan jatah tahunan",
      commit: "skenario-a",
      plan: { id: "plan-a", version: 3, steps: 11 },
      scores: scores(recall(3, 1, 1, 1, 50, 33.3), 1, 1, 100, 66.7, 50),
      core: recall(3, 1, 1, 1, 50, 33.3),
      points: [
        { id: "A1", layer: "db", kind: "inti", text: "Tabel jatah cuti", evidence: "000003.up.sql", score: 1, plan_steps: ["S1"], note: "ok" },
        { id: "A3", layer: "db", kind: "inti", text: "Peran HRD", evidence: "000003.up.sql", score: 0.5, plan_steps: ["S4"], note: "separuh" },
        { id: "A8", layer: "api", kind: "inti", text: "Endpoint baca jatah", evidence: "GET", score: 0, plan_steps: [], note: "tidak ada" },
      ],
      steps: [{ step: "S1", judgement: "sesuai", points: ["A1"], note: "" }],
    },
  ],
  findings: [{ title: "Plan antarproses tidak konsisten", body: "Tabel berbeda." }],
  threats: ["Implementor dan penilai model yang sama."],
};

const project = {
  id: "p1",
  name: "Simple Cuti",
  root_path: "/Users/abi/Project/Simple-Cuti",
  layer_rules: [],
  created_at: "2026-11-10T13:01:37Z",
  updated_at: "2026-11-10T13:01:37Z",
};

function renderPage() {
  server.use(
    http.get("/api/v1/projects/p1", () => HttpResponse.json(project)),
    http.get("/api/v1/projects/p1/eval-reports/kelola-jatah-cuti", () => HttpResponse.json(report)),
  );
  return renderRoutes([{ path: "/projects/:projectId/eval/:reportId", element: <EvaluationPage /> }], "/projects/p1/eval/kelola-jatah-cuti");
}

describe("EvaluationPage", () => {
  it("leads with recall, precision and F1, then scenarios and layers", async () => {
    renderPage();

    expect(await screen.findByRole("heading", { name: "Evaluasi E3: Kelola jatah cuti" })).toBeInTheDocument();
    expect(screen.getByText("75,8%")).toBeInTheDocument();
    expect(screen.getByText("84,6%")).toBeInTheDocument();
    expect(screen.getByText(/Ketat: 76,5%/)).toBeInTheDocument();
    expect(screen.getByText(/FN\) 4; langkah plan yang tidak perlu atau keliru \(FP\) 1/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recall per layer" })).toBeInTheDocument();
    expect(screen.getByText("37,5%")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "A · L3 Tetapkan jatah tahunan" })).toHaveAttribute("href", "#skenario-A");
    expect(screen.getByRole("link", { name: /buka plan v3/i })).toHaveAttribute("href", "/plans/plan-a");
    expect(await screen.findByRole("link", { name: "Back to Simple Cuti" })).toHaveAttribute("href", "/projects/p1");
    expect(screen.getByText(/eval\/ground_truth\/simple-cuti\/e3-referensi-llm\/kelola-jatah-cuti/)).toBeInTheDocument();
  });

  it("filters a scenario's points by score", async () => {
    const user = userEvent.setup();
    renderPage();

    const filters = await screen.findByRole("tablist", { name: "Saring poin" });
    await user.click(within(filters).getByRole("tab", { name: "Terlewat (1)" }));

    const panel = screen.getByRole("tabpanel");
    expect(within(panel).getByText("Endpoint baca jatah")).toBeInTheDocument();
    expect(within(panel).queryByText("Tabel jatah cuti")).not.toBeInTheDocument();
  });

  it("says why the report could not be loaded", async () => {
    server.use(
      http.get("/api/v1/projects/p1", () => HttpResponse.json(project)),
      http.get("/api/v1/projects/p1/eval-reports/kelola-jatah-cuti", () =>
        HttpResponse.json({ error: { code: "EVAL_REPORT_MISSING", message: "No evaluation report at /x.", details: {} } }, { status: 404 }),
      ),
    );
    renderRoutes([{ path: "/projects/:projectId/eval/:reportId", element: <EvaluationPage /> }], "/projects/p1/eval/kelola-jatah-cuti");

    expect(await screen.findByText("No evaluation report at /x.")).toBeInTheDocument();
  });
});

describe("EvaluationsCard", () => {
  it("lists the project's evaluations with their scores, and one that cannot be read", async () => {
    server.use(
      http.get("/api/v1/projects/p1/eval-reports", () =>
        HttpResponse.json({
          items: [
            { id: "kelola-jatah-cuti", title: "Kelola jatah cuti", description: "", date: "2026-11-30", scores: total, problem: null },
            { id: "rusak", title: "rusak", description: "", date: "", scores: null, problem: "pencocokan.json has no score for B1." },
          ],
        }),
      ),
    );
    renderRoutes([{ path: "/projects/:projectId", element: <EvaluationsCard projectId="p1" rootPath={project.root_path} /> }], "/projects/p1");

    const link = await screen.findByRole("link", { name: /Kelola jatah cuti/ });
    expect(link).toHaveAttribute("href", "/projects/p1/eval/kelola-jatah-cuti");
    expect(link).toHaveTextContent("Recall 75,8% · Precision 95,8% · F1 84,6%");
    expect(screen.getByText(/pencocokan.json has no score for B1/)).toBeInTheDocument();
  });

  it("tells where to put the first evaluation", async () => {
    server.use(http.get("/api/v1/projects/p1/eval-reports", () => HttpResponse.json({ items: [] })));
    renderRoutes([{ path: "/projects/:projectId", element: <EvaluationsCard projectId="p1" rootPath="/Users/abi/Project/Simple ERP" /> }], "/projects/p1");

    expect(await screen.findByText(/eval\/ground_truth\/simple-erp\/e3-referensi-llm/)).toBeInTheDocument();
  });
});

describe("projectSlug", () => {
  it("matches the backend: the folder name in lower case", () => {
    expect(projectSlug("/Users/abi/Project/Simple-Cuti")).toBe("simple-cuti");
    expect(projectSlug("/Users/abi/Project/Simple ERP/")).toBe("simple-erp");
  });
});
