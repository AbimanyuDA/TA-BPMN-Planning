import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { EvalReference } from "@/lib/api/evaluation";
import type { ProjectPlanItem } from "@/lib/api/types";
import { renderRoutes } from "@/test/render";
import { server } from "@/test/setup";
import { PlanEvaluation, ProjectPlanEvaluation } from "./PlanEvaluation";

const reference: EvalReference = {
  report_id: "kelola-jatah-cuti",
  report_title: "Kelola jatah cuti",
  scenario_id: "A",
  scenario_process: "L3 Tetapkan jatah tahunan",
  plan_id: "plan-v3",
  plan_version: 3,
  process_id: "proc-tetapkan",
  scores: {
    points: 14,
    covered: 10,
    partial: 3,
    missed: 1,
    recall_lenient: 82.1,
    recall_strict: 71.4,
    steps: 11,
    correct_steps: 11,
    false_positives: 0,
    precision: 100,
    f1_lenient: 90.2,
    f1_strict: 83.3,
  },
};

function serve(items: EvalReference[]) {
  server.use(http.get("/api/v1/projects/p1/eval-references", () => HttpResponse.json({ items })));
}

function renderPlan(planId: string, version: number, processId = "proc-tetapkan") {
  return renderRoutes(
    [{ path: "/", element: <PlanEvaluation projectId="p1" planId={planId} processId={processId} version={version} /> }],
    "/",
  );
}

describe("PlanEvaluation", () => {
  it("shows the scores on the version that was evaluated, with a link to its scenario", async () => {
    serve([reference]);
    renderPlan("plan-v3", 3);

    expect(await screen.findByText("Recall 82,1% · Precision 100% · F1 90,2%")).toBeInTheDocument();
    expect(screen.getByText(/Versi ini dievaluasi: Kelola jatah cuti, skenario A/)).toBeInTheDocument();
    expect(screen.getByText(/Tidak ikut di Markdown/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lihat rincian" })).toHaveAttribute(
      "href",
      "/projects/p1/eval/kelola-jatah-cuti#skenario-A",
    );
  });

  it("says a newer version of the process is not evaluated, without its scores", async () => {
    serve([reference]);
    renderPlan("plan-v4", 4);

    expect(await screen.findByText(/menilai v3 proses ini. Versi ini \(v4\) belum dievaluasi/)).toBeInTheDocument();
    expect(screen.queryByText(/Recall 82,1%/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lihat evaluasi v3" })).toBeInTheDocument();
  });

  it("shows nothing for a process no evaluation looked at", async () => {
    serve([reference]);
    const { container } = renderPlan("plan-x", 1, "proc-other");

    await screen.findByText((_, element) => element === container);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("ProjectPlanEvaluation", () => {
  const item = (over: Partial<ProjectPlanItem>): ProjectPlanItem => ({
    process_id: "proc-tetapkan",
    process_name: "Tetapkan jatah tahunan",
    bpmn_process_id: "JATAH-L3-TETAPKAN",
    level: 3,
    outcome: "reused",
    plan_id: "plan-v3",
    version: 3,
    steps: 11,
    message: null,
    ...over,
  });

  it("gives the scores when the project plan uses the evaluated version", async () => {
    serve([reference]);
    renderRoutes([{ path: "/", element: <ProjectPlanEvaluation projectId="p1" items={[item({})]} /> }], "/");

    expect(await screen.findByText("Recall 82,1% · Precision 100% · F1 90,2%")).toBeInTheDocument();
    expect(screen.getByText(/v3, versi yang dipakai project plan ini/)).toBeInTheDocument();
  });

  it("says when the project plan uses a version that was not evaluated", async () => {
    serve([reference]);
    renderRoutes(
      [{ path: "/", element: <ProjectPlanEvaluation projectId="p1" items={[item({ plan_id: "plan-v4", version: 4, outcome: "planned" })]} /> }],
      "/",
    );

    expect(await screen.findByText(/menilai v3; project plan ini memakai v4, yang belum dievaluasi/)).toBeInTheDocument();
    expect(screen.queryByText(/Recall 82,1%/)).not.toBeInTheDocument();
  });
});
