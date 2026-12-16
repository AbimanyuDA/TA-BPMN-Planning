import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { GraphComparison, ModeMetric } from "@/lib/api/graphCompare";
import type { Prf, Stat } from "@/lib/api/stackEval";
import { renderRoutes } from "@/test/render";
import { server } from "@/test/setup";
import { GraphCompareCard } from "./GraphCompareCard";
import { GraphComparePage } from "./GraphComparePage";
import { outcome } from "./graphText";

const none: Prf = { tp: 0, fp: 0, fn: 16, precision: null, recall: 0, f1: null };
const all: Prf = { tp: 16, fp: 0, fn: 0, precision: 1, recall: 1, f1: 1 };
const stat = (mean: number): Stat => ({ mean, sd: 0.1, n: 25 });
const metric = (name: string, means: [number, number, number, number], p: [number, number, number]): ModeMetric => ({
  metric: name,
  modes: { full: stat(means[0]), generic: stat(means[1]), text: stat(means[2]), elements: stat(means[3]) },
  p: { generic: p[0], text: p[1], elements: p[2] },
});

const comparison: GraphComparison = {
  detection: {
    scenarios: 15,
    changes: 16,
    representations: [
      { name: "text", graph: false, score: none, items: 2729, score_new_ids: none, items_new_ids: 10335 },
      { name: "elements", graph: false, score: none, items: 66, score_new_ids: none, items_new_ids: 797 },
      { name: "graph_generic", graph: true, score: none, items: 72, score_new_ids: none, items_new_ids: 75 },
      { name: "graph_tau", graph: true, score: all, items: 88, score_new_ids: { ...all, fp: 2 }, items_new_ids: 93 },
    ],
  },
  plans: [
    {
      iteration: "v3",
      part: "all",
      cost: { full: { tokens: 87214, seconds: 113.5 }, text: { tokens: 55835, seconds: 19.1 } },
      judge: "judge-model",
      plans_per_mode: { full: 25, generic: 25, text: 25, elements: 25 },
      metrics: [
        metric("recall_stack", [0.838, 0.571, 0.5, 0.419], [0.0001, 0.00001, 0.00001]),
        metric("f1", [0.766, 0.643, 0.701, 0.648], [0.0007, 0.021, 0.0008]),
        metric("precision", [0.966, 0.985, 1, 1], [0.117, 0.002, 0.002]),
      ],
      scenarios: [
        { id: "12-e3s-kalender-tim", title: "Kalender tim (XOR-AND)", held_out: false, metrics: [metric("f1", [0.681, 0.528, 0.725, 0.685], [0.1, 0.1, 0.9])] },
      ],
    },
    {
      iteration: "v4",
      part: "held_out",
      cost: {},
      judge: "judge-model",
      plans_per_mode: { full: 10, generic: 10, text: 10, elements: 10 },
      metrics: [metric("f1", [0.513, 0.336, 0.577, 0.4], [0.307, 0.733, 0.307])],
      scenarios: [
        { id: "17-e3s-cuti-mendadak", title: "Cuti mendadak (XOR-AND)", held_out: true, metrics: [metric("f1", [0.241, 0.236, 0.432, 0.205], [0.9, 0.01, 0.4])] },
      ],
    },
    {
      iteration: "v4",
      part: "development",
      judge: "judge-model",
      plans_per_mode: { full: 5, generic: 5, text: 5, elements: 5 },
      cost: {},
      metrics: [metric("f1", [0.9, 0.8, 0.8, 0.8], [0.01, 0.01, 0.01])],
      scenarios: [],
    },
  ],
};

const project = { id: "p1", name: "Simple Cuti", root_path: "/x/Simple-Cuti", layer_rules: [], created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" };

function renderPage() {
  server.use(
    http.get("/api/v1/projects/p1", () => HttpResponse.json(project)),
    http.get("/api/v1/projects/p1/graph-comparison", () => HttpResponse.json(comparison)),
  );
  return renderRoutes([{ path: "/projects/:projectId/eval-graph", element: <GraphComparePage /> }], "/projects/p1/eval-graph");
}

describe("GraphComparePage", () => {
  it("opens with a conclusion that also says where the graph did not win", async () => {
    renderPage();

    const heading = await screen.findByRole("heading", { name: "Kesimpulan" });
    const card = heading.closest("section") as HTMLElement;
    expect(card).toHaveTextContent("plan-nya belum lebih baik daripada plan dari teks XML");
    expect(card).toHaveTextContent("menemukan 16 dari 16 perubahan stack, teks XML 0");
    expect(card).toHaveTextContent("F1 metode lengkap 0,51, teks XML 0,58");
    expect(within(card).getByText("Lebih rendah, tidak signifikan")).toBeInTheDocument();
    expect(card).toHaveTextContent("Iterasi v3: F1 metode lengkap 0,77, teks XML 0,70");
    // v3 pools scenarios its rules were revised on, so a low p there proves nothing about new changes.
    expect(card).toHaveTextContent("sebagian skenarionya ikut dipakai menyusun aturan planner");
    expect(card).not.toHaveTextContent("Terbukti lebih baik");
  });

  it("shows which representation states the stack changes and how much it reports", async () => {
    renderPage();

    const table = await screen.findByRole("table", { name: "Perubahan stack yang ditemukan" });
    const text = within(table).getByRole("row", { name: /Teks XML/ });
    expect(text).toHaveTextContent("Tanpa graf");
    expect(text).toHaveTextContent("0/16");
    expect(text).toHaveTextContent("10.335");
    expect(within(table).getByRole("row", { name: /Graf dengan label τ/ })).toHaveTextContent("16/16");
  });

  it("compares the plans of all four modes, per iteration", async () => {
    renderPage();

    const v3 = await screen.findByRole("table", { name: "Kualitas plan, iterasi v3" });
    const f1 = within(v3).getByRole("row", { name: /^F1/ });
    for (const value of ["0,77", "0,64", "0,70", "0,65"]) expect(f1).toHaveTextContent(value);
    expect(within(f1).getAllByText("lengkap unggul")).toHaveLength(3);
    expect(within(v3).getByRole("row", { name: /^Precision/ })).toHaveTextContent("lengkap lebih rendah");
  });

  it("shows what a plan costs next to how good it is", async () => {
    renderPage();

    const v3 = await screen.findByRole("table", { name: "Kualitas plan, iterasi v3" });
    const tokens = within(v3).getByRole("row", { name: /^Token per plan/ });
    expect(tokens).toHaveTextContent("87.214");
    expect(tokens).toHaveTextContent("55.835");
    expect(within(v3).getByRole("row", { name: /^Waktu per plan/ })).toHaveTextContent("114 detik");
  });

  it("says when the rules were revised on the scenarios shown", async () => {
    renderPage();

    await screen.findByRole("table", { name: "Kualitas plan, iterasi v4, skenario pengembangan" });
    expect(screen.getAllByText(/disusun dengan melihat skenario di bawah/)).toHaveLength(1);
  });

  it("does not hide the held-out scenarios where the graph did not win", async () => {
    renderPage();

    const v4 = await screen.findByRole("table", { name: "Kualitas plan, iterasi v4, skenario uji" });
    expect(within(within(v4).getByRole("row", { name: /^F1/ })).getAllByText("tidak signifikan")).toHaveLength(3);
    const scenario = screen.getByRole("article", { name: "Cuti mendadak (XOR-AND)" });
    expect(scenario).toHaveTextContent("Skenario uji");
    expect(scenario).toHaveTextContent("0,24");
    expect(scenario).toHaveTextContent("0,43");
  });
});

describe("GraphCompareCard", () => {
  it("links to the page with the F1 of every iteration", async () => {
    server.use(http.get("/api/v1/projects/p1/graph-comparison", () => HttpResponse.json(comparison)));
    renderRoutes([{ path: "/projects/:projectId", element: <GraphCompareCard projectId="p1" /> }], "/projects/p1");

    const link = await screen.findByRole("link", { name: /Dengan graf dan tanpa graf/ });
    expect(link).toHaveAttribute("href", "/projects/p1/eval-graph");
    expect(link).toHaveTextContent("v3: F1 0,77 dengan graf, 0,70 dari teks XML, 0,65 dari daftar elemen");
    expect(link).toHaveTextContent("v4, skenario uji: F1 0,51 dengan graf, 0,58 dari teks XML, 0,40 dari daftar elemen");
  });

  it("stays hidden when the project has no case study", async () => {
    let asked = false;
    server.use(
      http.get("/api/v1/projects/p1/graph-comparison", () => {
        asked = true;
        return HttpResponse.json({ error: { code: "STACK_EVAL_MISSING", message: "None.", details: {} } }, { status: 404 });
      }),
    );
    renderRoutes([{ path: "/projects/:projectId", element: <GraphCompareCard projectId="p1" /> }], "/projects/p1");

    await waitFor(() => expect(asked).toBe(true));
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});

describe("outcome", () => {
  it("names a winner only below p 0.05", () => {
    expect(outcome(0.8, 0.5, 0.01)).toBe("better");
    expect(outcome(0.5, 0.8, 0.01)).toBe("worse");
    expect(outcome(0.8, 0.5, 0.05)).toBe("same");
    expect(outcome(0.8, 0.5, null)).toBeNull();
  });
});
