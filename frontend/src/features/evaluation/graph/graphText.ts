import type { ComparedPart, CompareMode } from "@/lib/api/graphCompare";

const PART: Record<ComparedPart, string> = {
  all: "",
  held_out: ", skenario uji",
  extra: ", uji tambahan",
  development: ", skenario pengembangan",
};

export const graphText = {
  title: "Dengan graf dan tanpa graf",
  description: "Apakah graf aktivitas memang diperlukan? Perubahan BPMN yang sama dibaca lewat graf dan tanpa graf, lalu hasilnya dibandingkan.",
  loading: "Menghitung perbandingan",
  loadFailed: "Perbandingan tidak dapat dimuat",
  withGraph: "Dengan graf",
  withoutGraph: "Tanpa graf",
  conclusion: {
    title: "Kesimpulan",
    summary: {
      better: "Metode graf berlabel τ unggul di kedua tahap: perubahan stack pada BPMN terbaca, dan plan-nya terbukti lebih baik daripada plan dari teks XML.",
      higher: "Graf unggul untuk membaca perubahan BPMN. Kualitas plan-nya juga lebih tinggi daripada teks XML, tetapi belum terbukti secara statistik.",
      equal: "Graf unggul untuk membaca perubahan BPMN. Kualitas plan-nya sama dengan plan dari teks XML.",
      lower: "Graf unggul untuk membaca perubahan BPMN, tetapi plan-nya belum lebih baik daripada plan dari teks XML.",
      worse: "Graf unggul untuk membaca perubahan BPMN, tetapi plan-nya terbukti lebih rendah daripada plan dari teks XML.",
    },
    noPlans: "Graf unggul untuk membaca perubahan BPMN. Kualitas plan pada skenario uji belum selesai dinilai.",
    reading: "Membaca perubahan",
    readsBetter: "Graf lebih baik",
    readsSame: "Tidak ada keunggulan",
    found: (graph: number, text: number, changes: number) => `Graf dengan label τ menemukan ${graph} dari ${changes} perubahan stack, teks XML ${text}.`,
    items: (graph: string, text: string) => `Yang perlu diperiksa orang: ${graph} butir dari graf, ${text} butir dari teks XML.`,
    quality: "Kualitas plan",
    verdict: {
      better: "Terbukti lebih baik",
      higher: "Lebih tinggi, belum terbukti",
      equal: "Sama",
      lower: "Lebih rendah, tidak signifikan",
      worse: "Terbukti lebih rendah",
    },
    f1: (full: string, text: string, p: string) => `F1 metode lengkap ${full}, teks XML ${text} (p ${p}).`,
    basis: (iteration: string, plans: number) => `Dasarnya skenario uji iterasi ${iteration}, ${plans} plan per mode.`,
    earlier: (iteration: string, part: ComparedPart, f1: string, verdict: string) =>
      `Iterasi ${iteration}${PART[part]}: ${f1} ${part === "all" ? "Belum bisa jadi bukti, karena sebagian skenarionya ikut dipakai menyusun aturan planner." : `${verdict}.`}`,
    cost: "Biaya membuat plan",
    dearer: "Graf lebih mahal",
    cheaper: "Graf tidak lebih mahal",
    ratio: (tokens: string, time: string) => `Satu plan metode lengkap memakai ${tokens} kali token dan ${time} kali waktu plan dari teks XML.`,
    rule: "Disebut terbukti hanya jika selisih rata-rata F1 pada skenario uji punya p di bawah 0,05 (Mann-Whitney U dua sisi). Teks XML dipakai sebagai pembanding utama karena paling kuat di antara mode lain pada iterasi v3 dan v4.",
  },
  setup: {
    title: "Yang dibandingkan",
    same: "Keempatnya memakai model bahasa, proyek, indeks kode, dan skenario yang sama. Penilai tidak diberi tahu plan mana berasal dari mode mana.",
  },
  detection: {
    title: "Tahap 1: membaca perubahan BPMN",
    how: (scenarios: number, changes: number) =>
      `${scenarios} skenario berisi ${changes} perubahan stack. Dihitung berapa yang dinyatakan oleh tiap cara baca, dan berapa banyak butir yang harus diperiksa orang.`,
    table: "Perubahan stack yang ditemukan",
    representation: "Cara baca",
    found: "Ditemukan",
    items: "Butir dilaporkan",
    newIds: "Setelah semua ID diganti",
    itemsNewIds: "Butir setelah ID diganti",
    falseFinds: (n: number) => `${n} temuan keliru`,
    note: "ID diganti untuk meniru diagram yang digambar ulang atau diekspor dari editor lain. Perbandingan teks dan daftar elemen memang tidak punya konsep stack, jadi angka 0 berasal dari cara bacanya, bukan dari kesalahan model.",
  },
  plans: {
    title: (iteration: string, part: ComparedPart) => `Tahap 2: kualitas plan, iterasi ${iteration}${PART[part]}`,
    table: (iteration: string, part: ComparedPart) => `Kualitas plan, iterasi ${iteration}${PART[part]}`,
    development: "Aturan planner iterasi ini disusun dengan melihat skenario di bawah, jadi angkanya tidak menunjukkan hasil untuk perubahan baru.",
    tokens: "Token per plan",
    seconds: "Waktu per plan",
    inSeconds: (n: string) => `${n} detik`,
    how: (perMode: number, scenarios: number, judge: string) => `${perMode} plan per mode dari ${scenarios} skenario. Penilai: ${judge}.`,
    metric: "Metrik",
    p: (p: string) => `p ${p}`,
    hint: "Rata-rata ± simpangan baku. Label di bawah angka membandingkan mode lengkap dengan mode di kolom itu (Mann-Whitney U dua sisi, batas 0,05).",
    scenarios: "F1 per skenario",
    heldOut: "Skenario uji",
    heldOutHint: "Skenario uji: kuncinya dikunci sebelum plan pertama dibuat, dan aturan planner tidak disusun dari skenario itu.",
  },
  limits: {
    title: "Batas perbandingan",
    items: [
      "Penilainya model yang sama dengan penulis plan. Penulisnya sama di keempat mode, jadi perbandingan antar mode tetap setara, tetapi nilai mutlaknya bisa terlalu tinggi.",
      "Mode lengkap bukan hanya graf. Daftar perubahan, checklist, analis, dan peninjau ikut bekerja di atas graf itu. Selisih di tahap 2 adalah selisih seluruh metode, bukan graf saja.",
      "Tiap iterasi dihitung sendiri karena aturan planner dan skenarionya berbeda.",
      "Skenario uji tiap iterasi hanya dua, masing-masing lima plan per mode, jadi hasilnya mudah bergeser oleh satu skenario.",
    ],
  },
  card: {
    hint: "Plan dari graf aktivitas dibanding plan yang ditulis langsung dari teks XML atau daftar elemen BPMN.",
    f1: (iteration: string, part: ComparedPart, full: string, text: string, elements: string) =>
      `${iteration}${PART[part]}: F1 ${full} dengan graf, ${text} dari teks XML, ${elements} dari daftar elemen`,
  },
} as const;

interface ModeText {
  label: string;
  graph: boolean;
  input: string;
}

export const MODE: Record<CompareMode, ModeText> = {
  full: { label: "Lengkap", graph: true, input: "Graf aktivitas dengan τ yang diberi label jenis stack. Ini metode tugas akhir." },
  generic: { label: "Generik", graph: true, input: "Graf yang sama, tetapi τ tidak diberi jenis stack." },
  text: { label: "Teks XML", graph: false, input: "Selisih baris file BPMN lama dan baru, seperti git diff." },
  elements: { label: "Daftar elemen", graph: false, input: "Elemen BPMN yang ditambah, dihapus, atau berubah, tanpa alur penghubungnya." },
};

export const REPRESENTATION_LABEL: Record<string, string> = {
  text: "Teks XML",
  elements: "Daftar elemen",
  graph_generic: "Graf tanpa label τ",
  graph_tau: "Graf dengan label τ",
};

export const SIGNIFICANCE = 0.05;
export type Outcome = "better" | "worse" | "same";
export const OUTCOME_LABEL: Record<Outcome, string> = {
  better: "lengkap unggul",
  worse: "lengkap lebih rendah",
  same: "tidak signifikan",
};

/** How full mode did against another mode; null when there was nothing to test. */
export function outcome(full: number | null, other: number | null, p: number | null): Outcome | null {
  if (p === null || full === null || other === null) return null;
  if (p >= SIGNIFICANCE) return "same";
  return full > other ? "better" : "worse";
}

const count = new Intl.NumberFormat("id-ID");
export const formatCount = (n: number): string => count.format(n);

const times = new Intl.NumberFormat("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
export const formatTimes = (n: number): string => times.format(n);
