# E3-S: kualitas plan per stack, metode lengkap dibanding ablation

Tiga skenario, masing-masing menambahkan **satu** stack ke L2 Simple-Cuti asli:

| Skenario | Stack | Perubahan |
|---|---|---|
| `12-e3s-kalender-tim` | XOR-AND | Cuti yang disetujui dicatat **dan** ditandai di kalender tim |
| `13-e3s-dokumen-cuti-khusus` | XOR-OR | Cuti khusus melampirkan satu atau lebih dokumen; cuti tahunan melihat jadwal tim |
| `14-e3s-cuti-panjang-singkat` | AND-OR | Cuti panjang: verifikasi HRD **dan** pengganti; cuti singkat: kabari rekan dan/atau titipkan pekerjaan |

Setiap plan dibandingkan dengan implementasi referensinya. Planner dijalankan 5 kali per mode (v2;
v1 memakai 3 kali, hasilnya di subfolder `v1/`):

- **full**: metode TA (label stack, perubahan stack, checklist stack, τ sumber);
- **generic**: ablation, semua τ menjadi stack generik tanpa jenis.

Penanganan lain sama di kedua mode, jadi selisihnya hanya berasal dari penanganan stack.

## Isi folder

```
<skenario>/
├── 01-tugas.md        teks tugas untuk implementor, dari BPMN baru saja
├── kunci.json         butir penting dari diff implementasi referensi
├── plans/             plan per run: <mode>-<n>.json dan .md; v1/ untuk iterasi pertama
└── penilaian/         penilaian per plan: <mode>-<n>.json; v1/ untuk iterasi pertama
README-tugas-umum.md   bagian teks tugas yang sama untuk ketiga skenario
```

Implementasi referensi ada di repo `Simple-Cuti-stack-eval`, satu branch per skenario: `e3s/xor-and`,
`e3s/xor-or`, dan `e3s/and-or`. Setiap skenario punya tag `e3s-<stack>-bpmn` (BPMN baru) dan
`e3s-<stack>-impl` (implementasi). Kunci butir dikunci di tag `e3s-kunci-dikunci` sebelum plan
pertama dibuat.

Planner berjalan di proyek terpisah, "Simple Cuti (evaluasi stack)", yang meng-index salinan bersih
Simple-Cuti (`Simple-Cuti-stack`). Mapping baseline L2-nya diimpor dari `../../mapping.json`, jadi
kualitas plan tidak dipengaruhi kualitas mapping.

## Kunci

Format kuncinya sama dengan `e3-referensi-llm`, ditambah satu tanda per butir: `stack: true`
untuk butir yang ada karena makna stack-nya, bukan karena task-nya. Contohnya sinkronisasi blok,
aturan pilihan, dan blok mana yang berjalan. Dari tanda ini dihitung **recall butir stack**, yaitu
bagian yang paling diharapkan berbeda antara metode lengkap dan ablation.

| Skenario | Butir | Inti | Stack |
|---|---|---|---|
| XOR-AND | 13 | 8 | 3 |
| XOR-OR | 20 | 15 | 7 |
| AND-OR | 23 | 17 | 11 |

## Penilaian

Rubriknya sama dengan `e3-referensi-llm`: butir kunci bernilai 1, 0,5, atau 0, dan langkah plan
dinilai sesuai, wajar, tidak perlu, atau keliru. Bedanya, penilainya **model lain** (model reviewer
planner, Gemini), bukan Claude yang menulis implementasi dan kunci. Penilai hanya melihat kunci dan
langkah plan, tanpa mode, τ sumber, atau detail run, jadi penilaiannya buta mode. Alasan setiap
penilaian tersimpan di `penilaian/` untuk dicek manusia.

## Menjalankan ulang

    uv run python -m evaluation e3s --process <id L2 di proyek evaluasi stack>
    uv run python -m evaluation e3s-judge
    uv run python -m evaluation e3s-score

Ketiganya melewati pekerjaan yang hasilnya sudah ada. Hapus file di `plans/` atau `penilaian/`
untuk mengulang satu run.

## Ancaman validitas

- Implementasi referensi dan kuncinya ditulis oleh satu model (Claude). Penilainya model lain,
  tetapi kunci bisa tetap condong ke satu cara implementasi. Skor butir inti dilaporkan terpisah.
- Satu implementasi hanyalah satu kemungkinan yang benar.
- Lima run per mode per skenario (15 plan per mode) masih sedikit. Simpangan baku dan uji
  Mann-Whitney ikut dilaporkan.
