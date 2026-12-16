import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { MetricCompare, Prf, RunDetail, StackReport, Stat } from "@/lib/api/stackEval";
import { renderRoutes } from "@/test/render";
import { server } from "@/test/setup";
import { StackEvalCard } from "./StackEvalCard";
import { StackEvalPage } from "./StackEvalPage";
import { formatP, formatRatio } from "./stackText";

const prf = (tp: number, fp: number, fn: number): Prf => {
  const precision = tp + fp ? tp / (tp + fp) : null;
  const recall = tp + fn ? tp / (tp + fn) : null;
  const f1 = precision !== null && recall !== null && precision + recall ? (2 * precision * recall) / (precision + recall) : null;
  return { tp, fp, fn, precision, recall, f1 };
};
const stat = (mean: number, sd = 0.1, n = 15): Stat => ({ mean, sd, n });
const metric = (name: string, full: number, generic: number, p: number | null): MetricCompare => ({
  metric: name,
  full: stat(full),
  generic: stat(generic),
  p,
});

const report: StackReport = {
  case: {
    process: "CUTI-L2-PERMINTAAN",
    taus_by_kind: { "XOR-OR": 2, "AND-OR": 4, "XOR-AND": 2 },
    scenarios: [
      {
        id: "01-dokumen-wajib-semua",
        title: "Cuti khusus wajib melampirkan ketiga dokumen",
        changes: [{ type: "STACK_TYPE_CHANGED", gateway: "GW-LV-JENIS", stack: "XOR-OR", from_kind: "XOR-OR", to_kind: "XOR-AND" }],
        taus: 8,
        in_e3s: false,
      },
      { id: "11-ganti-nama-saja", title: "Verifikasi oleh HRD hanya diganti nama", changes: [], taus: 8, in_e3s: false },
      {
        id: "12-e3s-kalender-tim",
        title: "E3-S XOR-AND: kalender tim",
        changes: [{ type: "STACK_FORMED", gateway: "GW-LV-DECISION", stack: "XOR-AND", from_kind: null, to_kind: null }],
        taus: 2,
        in_e3s: true,
      },
    ],
  },
  e1s: {
    models: 16,
    taus: 101,
    levels: {
      full: { tau: prf(101, 0, 0), label: prf(101, 0, 0), partner: prf(100, 0, 0) },
      generic: { tau: prf(101, 0, 0), label: prf(0, 0, 101), partner: prf(0, 0, 100) },
    },
    per_stack: {
      full: { "XOR-OR": prf(24, 0, 0), "AND-OR": prf(56, 0, 0), "XOR-AND": prf(21, 0, 0) },
      generic: { "XOR-OR": prf(0, 0, 24), "AND-OR": prf(0, 0, 56), "XOR-AND": prf(0, 0, 21) },
    },
  },
  e2s: {
    summary: { full: prf(16, 0, 0), generic: prf(0, 0, 16) },
    per_type: { full: { STACK_TYPE_CHANGED: prf(2, 0, 0) }, generic: { STACK_TYPE_CHANGED: prf(0, 0, 2) } },
    per_stack: { full: { "XOR-OR": prf(5, 0, 0) }, generic: { "XOR-OR": prf(0, 0, 5) } },
    scenarios: [
      {
        id: "01-dokumen-wajib-semua",
        expected: 1,
        full_found: 1,
        full_correct: 1,
        generic_found: 0,
        generic_reports: { CONDITION_CHANGED: 3, RELATION_TYPE_CHANGED: 6 },
      },
      { id: "11-ganti-nama-saja", expected: 0, full_found: 0, full_correct: 0, generic_found: 0, generic_reports: { ACTIVITY_RENAMED: 1 } },
    ],
  },
  e3s: {
    iterations: [
      {
        id: "v5",
        part: "held_out",
        judge: "google_genai:gemini-3.8-flash",
        plans_per_mode: { full: 10, generic: 10 },
        metrics: [metric("recall_stack", 0.693, 0.102, 0.00055), metric("f1", 0.905, 0.684, 0.0002)],
        layers: [],
        scenarios: [
          {
            id: "19-e3s-persiapan-berangkat",
            title: "E3-S XOR-OR: persiapan berangkat",
            stack: "XOR-OR",
            task: "",
            points: 12,
            stack_points: 3,
            core_points: 9,
            metrics: [metric("f1", 0.9, 0.7, 0.01)],
            runs: [],
          },
          {
            id: "20-e3s-tindak-penolakan",
            title: "E3-S XOR-AND: tindak penolakan",
            stack: "XOR-AND",
            task: "",
            points: 12,
            stack_points: 3,
            core_points: 9,
            metrics: [metric("f1", 0.91, 0.67, 0.01)],
            runs: [],
          },
        ],
      },
      {
        id: "v2",
        part: "all",
        judge: "google_genai:gemini-3.8-flash",
        plans_per_mode: { full: 15, generic: 15 },
        metrics: [
          metric("recall_stack", 0.7706, 0.2997, 0.0000067),
          metric("f1", 0.6477, 0.4346, 0.00026),
          metric("recall", 0.5089, 0.2841, 0.00016),
          metric("precision", 0.9451, 0.9659, 0.67),
          metric("recall_core", 0.6209, 0.3199, 0.00008),
          metric("recall_strict", 0.37, 0.127, 0.0003),
          metric("f1_strict", 0.511, 0.217, 0.0002),
        ],
        layers: [{ layer: "state", points: 9, full: stat(0.69), generic: stat(0.12) }],
        scenarios: [
          {
            id: "12-e3s-kalender-tim",
            title: "E3-S XOR-AND: kalender tim",
            stack: "XOR-AND",
            task: "Setelah disetujui, catat dan tandai di kalender tim.",
            points: 13,
            stack_points: 3,
            core_points: 8,
            metrics: [metric("f1", 0.577, 0.44, 0.03), metric("recall_stack", 0.9, 0.467, 0.01)],
            runs: [
              {
                run: "full-1",
                mode: "full",
                attempt: 1,
                recall: 0.538,
                recall_strict: 0.46,
                precision: 1,
                f1: 0.7,
                recall_stack: 1,
                recall_core: 0.75,
                steps: 8,
                verdicts: { sesuai: 6, wajar: 2, tidak_perlu: 0, keliru: 0 },
              },
            ],
          },
        ],
      },
      {
        id: "v1",
        part: "all",
        judge: "google_genai:gemini-3.8-flash",
        plans_per_mode: { full: 9, generic: 9 },
        metrics: [metric("recall_stack", 0.438, 0.29, 0.064), metric("f1", 0.476, 0.44, 0.5)],
        layers: [],
        scenarios: [],
      },
    ],
  },
};

const run: RunDetail = {
  iteration: "v2",
  scenario: "12-e3s-kalender-tim",
  run: "full-1",
  judge: "google_genai:gemini-3.8-flash",
  points: [
    {
      id: "K2",
      layer: "state",
      kind: "inti",
      stack: true,
      text: "Persetujuan dan tanda kalender ditulis dalam satu transaksi",
      evidence: "store.go",
      score: 1,
      steps: ["S1"],
      reason: "S1 menulis keduanya dalam satu transaksi.",
    },
    { id: "K9", layer: "ui", kind: "inti", stack: false, text: "Halaman kalender tim", evidence: "Calendar.tsx", score: 0, steps: [], reason: "Tidak ada langkah UI." },
  ],
  steps: [{ id: "S1", layer: "db", title: "Simpan persetujuan dan kalender secara atomik", verdict: "sesuai", points: ["K2"], reason: "Tepat." }],
};

const project = {
  id: "p1",
  name: "Simple Cuti (evaluasi stack)",
  root_path: "/Users/abi/Project/Simple-Cuti-stack",
  layer_rules: [],
  created_at: "2026-11-10T13:01:37Z",
  updated_at: "2026-11-10T13:01:37Z",
};

function renderPage() {
  server.use(
    http.get("/api/v1/projects/p1", () => HttpResponse.json(project)),
    http.get("/api/v1/projects/p1/stack-eval", () => HttpResponse.json(report)),
    http.get("/api/v1/projects/p1/stack-eval/runs/v2/12-e3s-kalender-tim/full-1", () => HttpResponse.json(run)),
  );
  return renderRoutes([{ path: "/projects/:projectId/eval-stack", element: <StackEvalPage /> }], "/projects/p1/eval-stack");
}

describe("StackEvalPage", () => {
  it("explains the setup and leads with the three experiments", async () => {
    renderPage();

    expect(await screen.findByRole("heading", { level: 1, name: /Evaluasi invisible non-prime task/ })).toBeInTheDocument();
    expect(await screen.findByText(/CUTI-L2-PERMINTAAN/)).toBeInTheDocument();
    const headline = screen.getByRole("region", { name: "Ringkasan" });
    expect(within(headline).getByText("101 dari 101")).toBeInTheDocument();
    expect(within(headline).getByText("16 dari 16")).toBeInTheDocument();
    expect(within(headline).getByText("0,69")).toBeInTheDocument();
  });

  it("lists the case study scenarios with their expected stack change", async () => {
    renderPage();

    const table = await screen.findByRole("table", { name: "Skenario perubahan" });
    const row = within(table).getByRole("row", { name: /01-dokumen-wajib-semua/ });
    expect(row).toHaveTextContent("Jenis stack berubah");
    expect(row).toHaveTextContent("XOR-OR → XOR-AND");
    expect(within(table).getByRole("row", { name: /11-ganti-nama-saja/ })).toHaveTextContent("Tidak ada (kontrol)");
  });

  it("shows E1-S per stack and E2-S with what the ablation reports instead", async () => {
    renderPage();

    const e1s = await screen.findByRole("table", { name: "E1-S per jenis stack" });
    expect(within(e1s).getByRole("row", { name: /AND-OR/ })).toHaveTextContent("56/56");
    const e2s = screen.getByRole("table", { name: "E2-S per skenario" });
    expect(within(e2s).getByRole("row", { name: /01-dokumen-wajib-semua/ })).toHaveTextContent("RELATION_TYPE_CHANGED (6)");
  });

  it("leads E3-S with the final iteration on its held-out scenarios", async () => {
    renderPage();

    const metrics = await screen.findByRole("table", { name: "E3-S mode lengkap dibanding mode generik" });
    const stackRow = within(metrics).getByRole("row", { name: /Recall butir stack/ });
    expect(stackRow).toHaveTextContent("0,69");
    expect(stackRow).toHaveTextContent("0,10");
    expect(screen.getByRole("button", { name: "Iterasi 5 · skenario uji" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("heading", { name: "E3-S XOR-AND: tindak penolakan" })).toBeInTheDocument();
    const history = screen.getByRole("table", { name: "Riwayat iterasi E3-S" });
    const final = within(history).getByRole("row", { name: /Iterasi 5 · skenario uji/ });
    expect(final).toHaveTextContent("19, 20");
    expect(final).toHaveTextContent("0,91");
    expect(final).toHaveTextContent("0,68");
    expect(within(history).getByRole("row", { name: /Iterasi 1 · semua skenario/ })).toHaveTextContent("0,48");
  });

  it("shows an earlier iteration with its p values when picked", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Iterasi 2 · semua skenario" }));

    const metrics = screen.getByRole("table", { name: "E3-S mode lengkap dibanding mode generik" });
    const stackRow = within(metrics).getByRole("row", { name: /Recall butir stack/ });
    expect(stackRow).toHaveTextContent("0,77");
    expect(stackRow).toHaveTextContent("< 0,001");
    expect(within(metrics).getByRole("row", { name: /^Precision/ })).toHaveTextContent("tidak berbeda");
    expect(screen.getByRole("heading", { name: "E3-S XOR-AND: kalender tim" })).toBeInTheDocument();
  });

  it("opens one run with the judge's reasons", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Iterasi 2 · semua skenario" }));
    await user.click(await screen.findByRole("button", { name: /Lengkap #1/ }));

    expect(await screen.findByText("S1 menulis keduanya dalam satu transaksi.")).toBeInTheDocument();
    expect(screen.getByText("Simpan persetujuan dan kalender secara atomik")).toBeInTheDocument();
    expect(screen.getByText("Tidak ada langkah UI.")).toBeInTheDocument();
  });
});

describe("StackEvalCard", () => {
  it("links to the page with the headline numbers", async () => {
    server.use(http.get("/api/v1/projects/p1/stack-eval", () => HttpResponse.json(report)));
    renderRoutes([{ path: "/projects/:projectId", element: <StackEvalCard projectId="p1" /> }], "/projects/p1");

    const link = await screen.findByRole("link", { name: /Evaluasi invisible task/ });
    expect(link).toHaveAttribute("href", "/projects/p1/eval-stack");
    expect(link).toHaveTextContent("Recall butir stack 0,69 vs 0,10");
  });

  it("stays hidden when the project has no case study", async () => {
    let asked = false;
    server.use(
      http.get("/api/v1/projects/p1/stack-eval", () => {
        asked = true;
        return HttpResponse.json({ error: { code: "STACK_EVAL_MISSING", message: "No stack case study.", details: {} } }, { status: 404 });
      }),
    );
    renderRoutes([{ path: "/projects/:projectId", element: <StackEvalCard projectId="p1" /> }], "/projects/p1");

    await waitFor(() => expect(asked).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByRole("heading", { name: "Evaluasi invisible task (τ)" })).not.toBeInTheDocument();
  });
});

describe("number formats", () => {
  it("writes ratios and p the Indonesian way", () => {
    expect(formatRatio(0.7706)).toBe("0,77");
    expect(formatRatio(null)).toBe("–");
    expect(formatP(0.0000067)).toBe("< 0,001");
    expect(formatP(0.0026)).toBe("0,003");
    expect(formatP(null)).toBe("–");
  });
});
