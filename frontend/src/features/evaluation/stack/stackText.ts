import type { IterationPart, IterationQuality, Prf, StackMode, Stat } from "@/lib/api/stackEval";

/** Text for the stack evaluation, in Indonesian like the E3 page and the thesis. */
export const stackText = {
  crumb: "Evaluasi invisible task (τ)",
  title: "Evaluasi invisible non-prime task",
  description:
    "E1-S, E2-S, dan E3-S: mode lengkap dibandingkan dengan mode generik pada studi kasus stack XOR-AND, XOR-OR, dan AND-OR.",
  loading: "Menghitung hasil evaluasi",
  loadFailed: "Hasil evaluasi stack tidak dapat dimuat",
  setup: {
    title: "Apa yang dievaluasi",
    process: (process: string) =>
      `Satu proses: L2 "Permintaan cuti" (${process}) dari Simple-Cuti. Proses aslinya tidak punya invisible task, jadi dibuat model studi kasus yang berisi ketiga jenis stack.`,
    modes:
      "Setiap eksperimen dijalankan dua kali. Mode lengkap: τ diberi jenis stack, sisi, dan pasangannya, lalu perubahan stack dan checklist-nya ikut ke plan. Mode generik: semua τ dianggap generik, tanpa jenis stack. Penanganan lain sama, jadi selisihnya berasal dari penanganan stack saja.",
    split: "Hasil dipilah per jenis stack, per jenis perubahan, dan per skenario, bukan per proses.",
    order: "E1-S dan E2-S mengukur apakah sistem membaca stack dengan benar. E3-S mengukur apakah plan perubahannya jadi lebih baik.",
  },
  summary: {
    label: "Ringkasan",
    e1s: { name: "E1-S", question: "τ dikenali jenis dan sisinya", ablation: (n: number, total: number) => `Mode generik: ${n} dari ${total}` },
    e2s: { name: "E2-S", question: "Perubahan stack terdeteksi", ablation: (n: number, total: number) => `Mode generik: ${n} dari ${total}` },
    e3s: {
      name: "E3-S",
      question: "Recall butir stack di plan, iterasi 5 pada skenario uji",
      ablation: (value: string, p: string) => `Mode generik: ${value} · p ${p}`,
    },
    of: (n: number, total: number) => `${n} dari ${total}`,
  },
  case: {
    title: "Studi kasus",
    stacksTitle: "Tiga stack di model studi kasus",
    stack: "Stack",
    where: "Letaknya",
    meaning: "Maknanya",
    taus: "τ",
    scenariosTitle: "Skenario perubahan",
    scenariosHint:
      "Setiap skenario berisi BPMN lama dan BPMN baru. Kunci jawabannya ditulis tangan dari makna BPMN sebelum hasil sistem dilihat. Skenario 12–14 juga dipakai di E3-S.",
    scenario: "Skenario",
    expected: "Perubahan stack yang benar",
    used: "Dipakai di",
    control: "Tidak ada (kontrol)",
  },
  e1s: {
    title: "E1-S: apakah τ dikenali?",
    how: (models: number, taus: number) =>
      `${models} file BPMN (model asli, model studi kasus, dan BPMN baru tiap skenario) berisi ${taus} τ non-prime. Setiap τ dicek di tiga tingkat: ditemukan, jenis dan sisinya benar, dan pasangan SPLIT–JOIN-nya benar.`,
    perStack: "E1-S per jenis stack",
    perLevel: "E1-S per tingkat",
    level: "Tingkat",
    levels: { tau: "τ ditemukan", label: "Jenis dan sisi benar", partner: "Pasangan benar" } as Record<string, string>,
    reading:
      "Mode generik menemukan semua τ, tetapi tidak tahu jenisnya. Kunci dan kode ditulis oleh orang yang sama, jadi angka 1,00 menunjukkan keduanya konsisten; manfaat metodenya diukur di E3-S.",
  },
  e2s: {
    title: "E2-S: apakah perubahan stack terdeteksi?",
    how: (pairs: number, changes: number) =>
      `${pairs} pasang BPMN lama dan baru, berisi ${changes} perubahan stack yang benar. Perubahan dicocokkan sebagai (jenis perubahan, gateway XOR luar, dari, ke).`,
    perType: "E2-S per jenis perubahan",
    perScenario: "E2-S per skenario",
    type: "Jenis perubahan",
    expected: "Diharapkan",
    fullFound: "Lengkap menemukan",
    instead: "Mode generik melaporkan sebagai gantinya",
    reading:
      "Mode generik tidak pernah melaporkan perubahan stack. Ia hanya melihat jejaknya: task atau cabang ditambah dan dihapus, relasi berubah. Skenario 11 adalah kontrol: tidak boleh ada perubahan stack.",
  },
  e3s: {
    title: "E3-S: apakah plan-nya lebih baik?",
    how: [
      "Sembilan skenario dari L2 Permintaan cuti yang asli. Skenario 12–14 dipakai sejak iterasi 1, satu per jenis stack. Skenario 15–20 ditambahkan bertahap untuk menguji iterasi berikutnya.",
      "Setiap skenario diimplementasikan sungguhan di kode Simple-Cuti sampai tesnya lulus. Dari implementasi itu disusun butir kunci: apa yang harus direncanakan. Butir yang ada karena makna stack-nya diberi tanda stack.",
      "Planner membuat plan 5 kali dengan mode lengkap dan 5 kali dengan mode generik per skenario.",
      "Model penilai menilai setiap plan terhadap butir kunci tanpa tahu mode plan itu: butir bernilai 1, 0,5, atau 0, dan setiap langkah plan dinilai sesuai, wajar, tidak perlu, atau keliru.",
      "Mulai iterasi 4, setiap iterasi diuji pada dua skenario baru yang kuncinya dikunci sebelum planner iterasi itu dibekukan. Aturan tidak diperbaiki berdasarkan skenario itu. Hasil utamanya adalah iterasi 5 pada skenario 19 dan 20.",
    ],
    pickTitle: "Iterasi yang ditampilkan",
    iterationLabel: (iteration: Pick<IterationQuality, "id" | "part">) =>
      `Iterasi ${iteration.id.slice(1)} · ${PART_LABEL[iteration.part]}`,
    finalTag: "hasil utama",
    metricsTitle: "E3-S mode lengkap dibanding mode generik",
    plans: (full: number, generic: number) => `${full} plan mode lengkap, ${generic} plan mode generik`,
    judge: (judge: string) => `Penilai: ${judge}`,
    metric: "Metrik",
    diff: "Selisih",
    p: "p",
    significant: "signifikan",
    notDifferent: "tidak berbeda",
    pHint: "Uji Mann-Whitney U dua sisi antara plan mode lengkap dan plan mode generik. p < 0,05 berarti selisihnya bukan kebetulan.",
    layersTitle: "Recall per layer",
    layersHint: "Di layer mana perbedaannya terjadi. Sinkronisasi stack ada di layer state.",
    points: (n: number) => `${n} butir`,
    scenariosTitle: "Per skenario",
    keyPoints: (points: number, stack: number, core: number) => `${points} butir kunci · ${stack} butir stack · ${core} butir inti`,
    task: "Tugas yang diberikan ke implementor",
    runs: "Setiap plan",
    runsHint: "Klik satu plan untuk melihat nilai dan alasan penilai per butir dan per langkah.",
    runLabel: (mode: StackMode, attempt: number) => `${MODE_LABEL[mode]} #${attempt}`,
    runSummary: (f1: string, stack: string, steps: number) => `F1 ${f1} · stack ${stack} · ${steps} langkah`,
    iterationsTitle: "Riwayat iterasi E3-S",
    iterationsHint:
      "Setiap baris dihitung ulang dari penilaian iterasinya. Iterasi 1–3 diperbaiki pada skenario yang sama dengan tempat ia dinilai. Baris skenario uji iterasi 4 dan 5 menunjukkan apakah perbaikannya berlaku pada skenario yang belum pernah dilihat.",
    iteration: "Iterasi",
    scenarioIds: "Skenario",
    pF1: "p F1",
    threatsTitle: "Ancaman validitas",
    threats: [
      "Implementasi referensi dan kuncinya ditulis oleh satu model. Kunci itu bisa condong ke satu cara implementasi. Penilainya model lain dari penulis kunci, tetapi sama dengan model penulis plan.",
      "Iterasi 1–3 dinilai pada skenario tempat aturannya diperbaiki, jadi angkanya cenderung optimistis. Iterasi sebelumnya tetap dilaporkan.",
      "Lima plan per mode per skenario dan dua skenario uji per iterasi masih sedikit; simpangan baku dan nilai p ikut dilaporkan.",
      "Semua skenario berasal dari satu aplikasi, dan skenario uji iterasi 5 tidak memuat stack AND-OR.",
    ],
  },
  run: {
    loading: "Memuat penilaian",
    loadFailed: "Penilaian tidak dapat dimuat",
    points: "Butir kunci",
    steps: "Langkah plan",
    stack: "stack",
    planSteps: (steps: string[]) => (steps.length ? `Langkah ${steps.join(", ")}` : "Tidak ada langkah"),
    pointsOf: (points: string[]) => (points.length ? `Butir ${points.join(", ")}` : "Tidak ada butir"),
  },
  card: {
    title: "Evaluasi invisible task (τ)",
    hint: "E1-S, E2-S, dan E3-S untuk invisible non-prime task: mode lengkap dibanding mode generik.",
    metrics: (full: string, generic: string) => `Recall butir stack ${full} vs ${generic}`,
    detection: (labelled: number, taus: number, found: number, changes: number) =>
      `τ dikenali ${labelled}/${taus} · perubahan stack ${found}/${changes}`,
  },
  source:
    "Dihitung ulang setiap halaman dibuka dari eval/ground_truth/simple-cuti/studi-kasus-stack/: E1-S dan E2-S menjalankan kode eksperimen, E3-S membaca penilaian di folder penilaian/.",
} as const;

export const MODE_LABEL: Record<StackMode, string> = { full: "Lengkap", generic: "Generik" };

export const PART_LABEL: Record<IterationPart, string> = {
  held_out: "skenario uji",
  extra: "uji tambahan",
  development: "skenario pengembangan",
  all: "semua skenario",
};

export const METRIC_LABEL: Record<string, string> = {
  recall_stack: "Recall butir stack",
  f1: "F1",
  recall: "Recall",
  precision: "Precision",
  recall_core: "Recall butir inti",
  recall_strict: "Recall ketat",
  f1_strict: "F1 ketat",
};

export const CHANGE_LABEL: Record<string, string> = {
  STACK_FORMED: "Stack terbentuk",
  STACK_TYPE_CHANGED: "Jenis stack berubah",
  STACK_DISSOLVED: "Stack hilang",
  STACK_BRANCH_ADDED: "Cabang ditambah",
  STACK_BRANCH_REMOVED: "Cabang dihapus",
  STACK_COMBINED: "Stack digabung",
};

export const VERDICT_LABEL: Record<string, string> = {
  sesuai: "Sesuai kunci",
  wajar: "Wajar",
  tidak_perlu: "Tidak perlu",
  keliru: "Keliru",
};

export const SCORE_LABEL: Record<string, string> = { "1": "Tercakup", "0.5": "Sebagian", "0": "Terlewat" };

/** The three stacks of the case study model (eval/.../studi-kasus-stack/README.md). */
export const CASE_STACKS = [
  {
    kind: "XOR-OR",
    where: 'Setelah "Jenis cuti?"',
    meaning: "Cuti khusus melampirkan satu atau lebih dokumen: surat dokter, surat keterangan, undangan acara.",
  },
  {
    kind: "AND-OR",
    where: 'Setelah "Lebih dari 5 hari?"',
    meaning: "Cuti panjang: verifikasi HRD dan penunjukan pengganti, keduanya wajib. Cuti singkat: kabari rekan dan/atau titipkan pekerjaan.",
  },
  {
    kind: "XOR-AND",
    where: 'Setelah "Cuti disetujui?"',
    meaning: "Cuti yang disetujui dicatat dan ditandai di kalender tim, keduanya wajib. Penolakan cukup dicatat.",
  },
] as const;

const ratio = new Intl.NumberFormat("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pFormat = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 3 });

/** 0.7706 -> "0,77"; a missing ratio is a dash. */
export function formatRatio(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : ratio.format(value);
}

/** 0.0000067 -> "< 0,001", 0.0026 -> "0,003". */
export function formatP(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  return value < 0.001 ? "< 0,001" : pFormat.format(value);
}

/** "0,77 ± 0,17" */
export function formatStat(stat: Stat): string {
  return stat.mean === null ? "–" : `${ratio.format(stat.mean)} ± ${ratio.format(stat.sd ?? 0)}`;
}

/** Found out of expected: "56/56". */
export function formatHits(score: Prf): string {
  return `${score.tp}/${score.tp + score.fn}`;
}
