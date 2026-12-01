# Hasil E3-S (1 Des 2026)

Metode lengkap dibanding ablation, pada tiga skenario satu stack. Penilainya
`google_genai:gemini-3.8-flash`, yang tidak tahu mode setiap plan. Evaluasi dijalankan dua kali:

- **v1**: aturan dampak stack seperti rancangan awal. 3 run per mode per skenario.
- **v2**: setelah revisi aturan dampak yang dipicu temuan v1 (dokumen metode bagian 6). 5 run per
  mode per skenario.

Penanganan stack mati di mode ablation, jadi revisi tidak mengubah ablation. Run ablation 1–3
dipakai di kedua iterasi, ditambah run 4–5 di v2.

Angka lengkap: `eval/results/e3s-v1-20261130-174359.json` (v1) dan
`eval/results/e3s-20261130-182156.json` (v2). Plan dan penilaian v1 ada di `*/plans/v1/` dan
`*/penilaian/v1/`.

## v2: hasil akhir (15 plan per mode)

| Metrik | Lengkap | Ablation | Mann-Whitney p |
|---|---|---|---|
| Recall (longgar) | 0,509 ± 0,164 | 0,284 ± 0,067 | 0,0002 |
| Recall (ketat) | 0,370 ± 0,167 | 0,127 ± 0,074 | 0,0003 |
| Precision | 0,945 ± 0,109 | 0,966 ± 0,089 | 0,67 (tidak berbeda) |
| F1 (longgar) | 0,648 ± 0,151 | 0,435 ± 0,082 | 0,0003 |
| F1 (ketat) | 0,511 ± 0,179 | 0,217 ± 0,119 | |
| **Recall butir stack** | **0,771 ± 0,170** | **0,300 ± 0,164** | **0,00001** |
| Recall butir inti | 0,621 ± 0,202 | 0,320 ± 0,081 | 0,0001 |

Recall per layer, lengkap dibanding ablation:

| db | state | usecase | api | ui | style | test |
|---|---|---|---|---|---|---|
| 0,74 vs 0,36 | 0,69 vs 0,12 | 0,69 vs 0,57 | 0,35 vs 0,13 | 0,32 vs 0,20 | 0,03 vs 0,07 | 0,40 vs 0,14 |

Per skenario:

| Skenario | F1 lengkap | F1 ablation | Recall stack lengkap | Recall stack ablation |
|---|---|---|---|---|
| XOR-AND (kalender tim) | 0,577 | 0,440 | 0,900 | 0,467 |
| XOR-OR (dokumen cuti khusus) | 0,550 | 0,365 | 0,657 | 0,314 |
| AND-OR (cuti panjang/singkat) | 0,816 | 0,500 | 0,754 | 0,118 |

## Dari v1 ke v2

| Metrik (metode lengkap) | v1 | v2 |
|---|---|---|
| Recall | 0,332 | 0,509 |
| F1 | 0,476 | 0,648 |
| Recall butir stack | 0,438 | 0,771 |
| Precision | 0,871 | 0,945 |
| F1 XOR-AND | 0,308 (kalah dari ablation) | 0,577 (menang) |

Temuan v1 dan revisinya:

1. **Planner membuang butir sinkronisasi.** Di v1 planner boleh menjawab "tidak berlaku" untuk
   `state.sync_all`, dan beberapa kali melakukannya. Akibatnya sinkronisasi yang menjadi inti
   stack tidak direncanakan. Revisi: butir sinkronisasi setiap stack menjadi wajib. Planner harus
   menulis langkahnya; kalau tidak, butir itu tercatat belum ditangani dan masuk ke reviewer.
2. **Checklist XOR-AND mengandaikan cabang dikerjakan orang.** Di skenario kalender tim, kedua
   cabang adalah tugas sistem. Butir progres, aksi, dan endpoint per cabang mendorong langkah
   semu, sehingga precision di skenario ini turun ke 0,63. Revisi: varian untuk blok tugas sistem,
   yaitu semua hasil cabang disimpan bersama dalam satu transaksi.
3. **Butir stack generik.** Revisi: butir state dan test menyebut cabang yang dimaksud. Di AND-OR,
   setiap butir menyebut cabang bloknya sendiri.

Ketiga revisi diturunkan dari makna stack (dokumen metode bagian 6), bukan dari isi kunci. Contoh
butir revisinya: "hasil setiap cabang disimpan bersama", bukan "buat tabel kalender".

## Bacaan

1. **Metode lengkap menang jelas dan signifikan** di recall, F1, dan terutama recall butir stack
   (0,77 vs 0,30, p < 0,0001), tanpa mengorbankan precision.
2. **Selisih terbesar ada di state** (0,69 vs 0,12), yaitu tempat sinkronisasi stack berada.
   Tanpa label stack, plan hampir tidak pernah merencanakan status yang menunggu blok selesai.
3. **AND-OR paling diuntungkan** (F1 0,82 vs 0,50; recall stack 0,75 vs 0,12). Stack ini yang
   paling sulit dibaca tanpa labelnya, karena satu XOR punya dua blok dengan aturan
   sinkronisasi berbeda.
4. **Yang masih rendah di kedua mode: ui, api, dan style.** Contohnya, di skenario kalender tim
   plan membuat tabel dan transaksi kalender, tetapi tidak membuat endpoint dan tampilan
   kalender. Kekurangan ini ada di planner secara umum, bukan di penanganan stack.

## Ancaman validitas

Lihat `README.md`. Tambahan:

- **Revisi dan pengujian memakai skenario yang sama.** Karena itu hasil v1 ikut dilaporkan, dan
  revisi dibatasi pada aturan yang diturunkan dari makna stack. Pengujian pada skenario baru
  akan memperkuat klaim ini.
- Penilai cukup sering memberi nilai 0,5. Recall ketat (hanya nilai 1) lebih rendah, tetapi
  selisih antar-mode tetap besar (0,37 vs 0,13).
