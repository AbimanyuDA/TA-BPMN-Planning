import type { PointKind, PointScore, StepJudgement } from "@/lib/api/evaluation";

/** Text for the evaluation card and page. In Indonesian, like the reports they show; the rest of
 * the planner stays in English (messages/en.ts). */
export const evalText = {
  card: {
    title: "Evaluasi E3",
    hint: "Plan dibandingkan dengan implementasi referensi buatan LLM.",
    empty: (slug: string) =>
      `Belum ada evaluasi untuk proyek ini. Tambahkan folder di eval/ground_truth/${slug}/e3-referensi-llm/<nama-evaluasi>/ berisi kunci.json dan pencocokan.json.`,
    loadFailed: "Daftar evaluasi tidak dapat dimuat",
    broken: "Tidak dapat dibaca",
    metrics: (recall: string, precision: string, f1: string) => `Recall ${recall} · Precision ${precision} · F1 ${f1}`,
  },
  onPlan: {
    title: "Evaluasi E3",
    hint: "Skor dari evaluasi riset, bukan bagian dari plan. Tidak ikut di Markdown.",
    evaluated: (report: string, scenario: string) => `Versi ini dievaluasi: ${report}, skenario ${scenario}.`,
    otherVersion: (report: string, scenario: string, version: number, current: number) =>
      `${report}, skenario ${scenario}, menilai v${version} proses ini. Versi ini (v${current}) belum dievaluasi, jadi skornya tidak berlaku di sini.`,
    metrics: (recall: string, precision: string, f1: string) => `Recall ${recall} · Precision ${precision} · F1 ${f1}`,
    open: "Lihat rincian",
    openVersion: (version: number) => `Lihat evaluasi v${version}`,
    projectIntro: "Plan proses mana di project plan ini yang pernah dievaluasi.",
    projectSame: (version: number) => `v${version}, versi yang dipakai project plan ini`,
    projectOther: (evaluated: number, used: number | null) =>
      used === null
        ? `menilai v${evaluated}; proses ini tidak punya plan di project plan ini`
        : `menilai v${evaluated}; project plan ini memakai v${used}, yang belum dievaluasi`,
  },
  crumb: "Evaluasi",
  titlePrefix: "Evaluasi E3",
  temporary: "Halaman sementara",
  loading: "Memuat hasil evaluasi",
  loadFailed: "Hasil evaluasi tidak dapat dimuat",
  tiles: {
    recall: "Recall",
    precision: "Precision",
    f1: "F1",
    recallHint: (score: string, total: number, strict: string) =>
      `${score} dari ${total} poin kunci ada di plan. Ketat (tanpa "sebagian"): ${strict}`,
    precisionHint: (correct: number, total: number) => `${correct} dari ${total} langkah plan memang perlu`,
    f1Hint: (strict: string) => `Gabungan recall dan precision. Ketat: ${strict}`,
  },
  reading: {
    title: "Cara membaca angka",
    recall: "Recall: dari semua perubahan yang dibutuhkan (poin kunci), berapa yang direncanakan plan.",
    precision: "Precision: dari semua langkah plan, berapa yang memang perlu dan benar.",
    f1: "F1 = 2 · P · R / (P + R). Tinggi hanya kalau keduanya tinggi.",
    counts: (tp: number, partial: number, fn: number, fp: number) =>
      `Poin tercakup (TP) ${tp}, sebagian ${partial}, terlewat (FN) ${fn}; langkah plan yang tidak perlu atau keliru (FP) ${fp}.`,
    lenient: 'Longgar menghitung poin "sebagian" sebagai 0,5; ketat hanya menghitung yang tercakup penuh.',
    units: "Recall dihitung per poin kunci, precision per langkah plan, jadi satuannya berbeda. Sebutkan ini di laporan.",
  },
  overview: {
    title: "Per skenario",
    scenario: "Skenario",
    spread: "Sebaran poin",
    recall: "Recall",
    recallStrict: "Recall ketat",
    precision: "Precision",
    f1: "F1",
    core: "Recall inti",
    spreadLabel: (covered: number, partial: number, missed: number) =>
      `${covered} tercakup, ${partial} sebagian, ${missed} terlewat`,
    points: (n: number) => `${n} poin`,
  },
  layers: {
    title: "Recall per layer",
    hint: "Di layer mana plan paling sering melewatkan perubahan.",
    points: (n: number) => (n === 1 ? "1 poin" : `${n} poin`),
  },
  scenario: {
    heading: (id: string, process: string) => `Skenario ${id} · ${process}`,
    openPlan: (version: number) => `Buka plan v${version}`,
    summary: (recall: string, precision: string, f1: string, steps: number, commit: string) =>
      `Recall ${recall} · Precision ${precision} · F1 ${f1} · plan ${steps} langkah · implementasi di commit ${commit}`,
    filterLabel: "Saring poin",
    filters: { all: "Semua", covered: "Tercakup", partial: "Sebagian", missed: "Terlewat" },
    planSteps: "Langkah plan",
    noSteps: "–",
    evidence: "Di implementasi",
    empty: "Tidak ada poin dengan nilai ini.",
    stepsTitle: "Precision: penilaian langkah plan",
    stepsHint: "Setiap langkah plan: cocok dengan kunci, wajar walau tidak ada di kunci, atau tidak perlu.",
  },
  findings: "Temuan di luar skor",
  threats: "Ancaman validitas",
  source: {
    title: "Tentang data ini",
    implementor: "Implementor referensi",
    judge: "Penilai",
    rule: "Aturan satu poin",
    repo: "Repo implementasi",
    files: (slug: string, id: string) =>
      `Dibaca dari eval/ground_truth/${slug}/e3-referensi-llm/${id}/. Skor dihitung ulang setiap halaman dibuka, jadi mengubah nilai di pencocokan.json langsung terlihat di sini.`,
  },
} as const;

export const SCORE_LABEL: Record<PointScore, string> = { 1: "Tercakup", 0.5: "Sebagian", 0: "Terlewat" };
export const KIND_LABEL: Record<PointKind, string> = { inti: "inti", pendukung: "pendukung" };
export const JUDGEMENT_LABEL: Record<StepJudgement, string> = {
  sesuai: "Sesuai kunci",
  wajar: "Wajar",
  tidak_perlu: "Tidak perlu",
  keliru: "Keliru",
};

const numberFormat = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });

/** 75.8 -> "75,8%" */
export function formatPercent(value: number): string {
  return `${numberFormat.format(value)}%`;
}

/** 20.5 -> "20,5" */
export function formatScore(value: number): string {
  return numberFormat.format(value);
}

/** The folder under eval/ground_truth for a project, as the backend derives it. */
export function projectSlug(rootPath: string): string {
  const name = rootPath.replace(/[/\\]+$/, "").split(/[/\\]/).at(-1) ?? "";
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}
