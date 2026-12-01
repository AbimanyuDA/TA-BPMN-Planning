# E3 dengan implementasi referensi dari LLM: Kelola jatah cuti

Evaluasi yang disarankan asisten dosen: plan dari planner dibandingkan dengan perubahan kode yang
benar-benar dibuat untuk fitur yang sama. Karena tidak ada implementasi buatan tim, implementasinya
dibuat oleh LLM lain (Jalur B), diverifikasi sampai jalan dan lulus tes, lalu poin-poin
perubahannya dijadikan kunci jawaban.

## Hasil

Perubahan yang dinilai adalah rancangan "Kelola jatah cuti" yang sudah digambar sebagai draft di
planner. Tiga proses berdampak ke kode; perubahan di L0, L1 dan L2 "Jatah cuti tahunan" hanya
memanggil subproses, jadi tidak ada kodenya.

| Skenario | Proses | Poin | Recall | Recall ketat | Precision | F1 | F1 ketat | Recall inti |
|---|---|---|---|---|---|---|---|---|
| A | L3 Tetapkan jatah tahunan | 14 | 82,1% | 71,4% | 100% (11/11) | 90,2% | 83,3% | 79,2% |
| B | L3 Lihat sisa cuti | 9 | 77,8% | 66,7% | 85,7% (6/7) | 81,6% | 75,0% | 83,3% |
| C | L2 Permintaan cuti | 10 | 65,0% | 50,0% | 100% (6/6) | 78,8% | 66,7% | 85,7% |
| **Total** | | **33** | **75,8%** | **63,6%** | **95,8% (23/24)** | **84,6%** | **76,5%** | **82,0%** |

- **Recall** = poin kunci yang ada di plan ÷ semua poin kunci. Versi biasa (*longgar*) menghitung
  "sebagian" sebagai 0,5; versi *ketat* hanya menghitung yang tercakup penuh.
- **Precision** = langkah plan yang benar (cocok dengan kunci, atau wajar) ÷ semua langkah plan.
- **F1** = 2 · P · R / (P + R), dihitung dari rasio yang belum dibulatkan.
- Dalam hitungan: 21 poin tercakup (TP), 8 sebagian, 4 terlewat (FN), dan 1 langkah plan tidak
  perlu (FP).
- Recall dihitung per poin kunci, sedangkan precision per langkah plan. Satuannya berbeda karena
  plan tidak bisa dipecah menjadi poin yang persis sama dengan kunci.
- **Poin inti** = yang dituntut langsung oleh BPMN (25 poin). Poin *pendukung* (8) adalah keputusan
  implementasi seperti gaya CSS, sisa tidak negatif, kunci baris untuk pengajuan bersamaan, dan
  penyesuaian tes lama.

### Recall per layer

| Layer | Poin | Recall | Recall ketat |
|---|---|---|---|
| db | 6 | 58,3% | 33,3% |
| state | 5 | 100% | 100% |
| usecase | 5 | 100% | 100% |
| api | 4 | 62,5% | 50,0% |
| ui | 7 | 92,9% | 85,7% |
| style | 2 | 50,0% | 50,0% |
| test | 4 | 37,5% | 0% |

Aturan bisnis (state, usecase) dan tampilan (ui) hampir selalu tercakup. Yang lemah adalah tes
(tidak satu pun tercakup penuh), data (peran HRD di tabel, sumber jatah per tahun), dan API (endpoint
baca jatah, pemetaan galat).

Rincian per poin dan per langkah ada di [03-pencocokan.md](03-pencocokan.md). Halaman yang sama
bisa dibuka di planner, lewat kartu "Evaluasi E3" di halaman proyek Simple Cuti.

### Yang terlewat

Satu poin inti tidak ada sama sekali: **A8**, yaitu cara HRD melihat jatah yang sudah tersimpan
(tidak ada endpoint baca, dan form tidak menampilkan nilai saat ini). Tiga poin pendukung juga tidak
ada:

- **B8:** CSS untuk kartu sisa cuti.
- **C5:** pengajuan bersamaan yang bisa memakai sisa cuti yang sama.
- **C10:** tes lama yang akan gagal karena pengajuan tanpa jatah kini ditolak otomatis.

Poin yang hanya tercakup sebagian kebanyakan soal tes (plan hanya menulis tes di service) dan soal
data:

- peran HRD hanya ditambahkan di kode, belum di constraint tabel;
- plan B membaca jatah dari kolom yang tidak ada.

### Temuan di luar skor

Hal-hal ini tidak masuk ke angka di atas, tetapi penting untuk pembahasan:

1. **Plan antarproses tidak konsisten.** Plan A membuat tabel `leave_allowances`. Plan B tidak
   memakainya, melainkan membaca `employees.annual_leave_allowance` dan `emp.Quota`. Plan C
   memanggil `LeaveBalance(ctx, id, year)` yang mengembalikan `int`, padahal plan B mendefinisikan
   `LeaveBalance(ctx, actorID)` yang mengembalikan struct. Setiap proses direncanakan sendiri, dan
   project plan hanya mengumpulkannya.
2. **Sketsa kode tidak saling cocok di dalam satu plan.** Contohnya, A-S5 memanggil
   `SaveAnnualQuota` padahal A-S3 membuat `SaveAllowance`. Tidak ada plan yang memperbarui interface
   `Store` atau store tiruan `leavetest`, padahal ketiga plan menulis tes yang memakai method baru di
   store tiruan itu.
3. **Ada aturan yang menyimpang dari BPMN.** Plan A membiarkan HRD memilih tahun (BPMN: "tahun
   ini"). Plan B menghitung tahun dari `CreatedAt`, sedangkan plan C memakai tanggal mulai, sesuai
   note L2.
4. **Checklist mendorong langkah semu.** B-S2 hanya ada untuk memenuhi `state.transition` pada
   proses yang hanya membaca data. Plan A memuat 7 temuan reviewer berlevel *high* tentang
   `state.transition` yang tidak relevan untuk data master jatah.
5. **Ada juga yang tertangkap dengan baik.** Plan C menemukan CHECK constraint
   `status <> 'REJECTED' OR review_note <> ''` yang akan dilanggar insert lama, menguji batas
   "hari = sisa", dan menandai risiko cuti lintas tahun.

## Cara kerjanya

```
Simple-Cuti (baseline, sama dengan yang di-index planner)
   ├─ Jalur A: draft BPMN di planner → plan per proses (Gemini)
   └─ Jalur B: BPMN yang sama + teks tugas → implementasi (Claude) → diff → kunci jawaban
                                         ↓
                   pencocokan per poin (maksud, bukan kata) → skor
```

1. **Titik awal.** Simple-Cuti disalin ke `/Users/abimanyudans/Project/Simple-Cuti-eval`, supaya
   folder yang di-index planner tidak berubah. Kode tidak berubah sejak index 11 Nov 2026 13:28
   (file kode terakhir diubah 10 Nov 19:59). Commit `baseline`.
2. **Input yang setara.** Draft BPMN dari planner dimasukkan ke `docs/bpmn/` (commit `bpmn-baru`).
   Teks tugas untuk LLM ([01-tugas.md](01-tugas.md)) hanya berisi ringkasan diff planner dan note
   diagram, tanpa isi plan.
3. **Implementasi.** Satu commit per skenario, berurutan karena saling bergantung: `skenario-a`,
   `skenario-b`, `skenario-c`. Ada 35 file berubah. Diverifikasi dengan:
   - `go vet` dan `go test` (termasuk tes store ke PostgreSQL 17 sementara);
   - `tsc`, `vitest` (17 tes), dan `next build`;
   - menjalankan aplikasi dan mencoba alurnya lewat API dan browser.

   Tes untuk pengajuan bersamaan sengaja dibuat gagal ketika kunci baris dilepas, untuk memastikan
   tes itu benar-benar menguji kuncinya.
4. **Kunci jawaban.** Poin disusun dari diff tiap commit ([02-kunci-jawaban.md](02-kunci-jawaban.md),
   sumber [kunci.json](kunci.json)), lalu di-commit di repo evaluasi (tag `kunci-dikunci`,
   `dda8365`, 30 Nov 2026 17:48:46) **sebelum plan dibuka**.
5. **Pencocokan.** Plan terbaru tiap proses (A v3, B v2, C v2; semuanya dibuat setelah draft
   terakhirnya) dibaca dan dicocokkan ([pencocokan.json](pencocokan.json)).
   [hitung.py](../hitung.py) menghitung skornya ke [hasil.json](hasil.json).

Aturan satu poin: satu perubahan perilaku atau satu artefak di satu layer planner (ui, style, api,
usecase, db, state, test). Poin dinilai cocok kalau maksudnya sama, walaupun nama tabel, nama
fungsi, atau caranya berbeda. Misalnya, `leave_allowances` di plan dihitung cocok dengan
`leave_quotas` di implementasi.

## Ancaman validitas

- **Implementor dan penilai adalah model yang sama (Claude).** Ini bisa membuat poin kunci condong
  ke cara Claude menyelesaikan masalah, dan penilaiannya condong ke kunci itu. Sebelum angka ini
  masuk laporan, cek [03-pencocokan.md](03-pencocokan.md) sendiri, setidaknya poin yang bernilai
  0,5 dan 0, lalu catat berapa yang kamu setujui. Lebih baik lagi kalau model lain (misalnya GPT)
  menilai tanpa melihat nilai yang sudah ada.
- **Implementor sempat melihat satu checklist planner** (untuk keputusan "Sisa cuti cukup?") saat
  diff BPMN diambil, sebelum implementasi dimulai. Pengaruhnya kecil, tetapi tetap ada.
- **Satu implementasi hanyalah satu kemungkinan yang benar.** Poin pendukung seperti kunci baris
  atau CSS adalah pilihan implementor; karena itu skor poin inti dilaporkan terpisah.
- **Satu fitur, satu kali run planner.** Plan bisa berbeda tiap run. Untuk laporan, ulangi
  pembuatan plan beberapa kali (E3 mendukung `--repeats`) atau tambahkan fitur lain, lalu
  laporkan rata-rata dan sebarannya.

## Mengulang untuk fitur atau proyek lain

Lihat [README di folder induk](../README.md).
