# E3-S: kualitas plan per stack, metode lengkap dibanding ablation

Tiga skenario, masing-masing menambahkan **satu** stack ke L2 Simple-Cuti asli:

| Skenario | Stack | Perubahan |
|---|---|---|
| `12-e3s-kalender-tim` | XOR-AND | Cuti yang disetujui dicatat **dan** ditandai di kalender tim |
| `13-e3s-dokumen-cuti-khusus` | XOR-OR | Cuti khusus melampirkan satu atau lebih dokumen; cuti tahunan melihat jadwal tim |
| `14-e3s-cuti-panjang-singkat` | AND-OR | Cuti panjang: verifikasi HRD **dan** pengganti; cuti singkat: kabari rekan dan/atau titipkan pekerjaan |

Dua skenario lagi, 15 dan 16, adalah **skenario uji**. Keduanya dibuat setelah aturan dampak
direvisi dari plan iterasi 2 (`docs/plans/m22-checklist-leaks.md`), tidak pernah dibaca saat
revisi itu, dan kuncinya dikunci sebelum plan pertamanya dibuat:

| Skenario | Stack | Perubahan |
|---|---|---|
| `15-e3s-serah-terima` | XOR-AND (blok campuran) | Cuti yang disetujui baru final setelah karyawan mengisi rencana serah terima |
| `16-e3s-pengganti-atau-catatan` | XOR-OR (atasan, τ hanya di sisi pembuka) | Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya |

Skenario 12 sampai 14 menjadi data pengembangan sejak iterasi 3, karena aturan dampaknya direvisi
dengan melihat plan skenario itu.

Di iterasi 4 (`docs/plans/m24-rantai-frontend.md`) aturan dampak direvisi lagi dengan melihat plan
skenario 12 sampai 16, jadi kelimanya kini data pengembangan. Dua skenario uji baru dibuat setelah
revisi itu, dan kuncinya dikunci sebelum plan pertamanya:

| Skenario | Stack | Perubahan |
|---|---|---|
| `17-e3s-cuti-mendadak` | XOR-AND (karyawan, sebelum tinjauan) | Cuti yang mulai kurang dari 3 hari lagi baru ditinjau setelah karyawan menulis alasan **dan** menunjuk rekan cadangan |
| `18-e3s-tindak-lanjut-keputusan` | AND-OR (di kedua cabang keputusan) | Disetujui: kontak darurat dikonfirmasi; ditolak: penolakan dicatat dan atasan boleh mengusulkan tanggal lain |

Klaim generalisasi iterasi 4 bersandar pada skenario 17 dan 18.

Di iterasi 5 (`docs/plans/m25-konteks-alur.md`) planner direvisi dengan melihat plan skenario 12
sampai 18, jadi ketujuhnya kini data pengembangan. Setelah aturannya dibekukan
(`eval/results/beku-planner-15.sha256`), dua skenario uji baru dibuat dan kuncinya dikunci sebelum
plan pertamanya:

| Skenario | Stack | Perubahan |
|---|---|---|
| `19-e3s-persiapan-berangkat` | XOR-OR (karyawan, setelah persetujuan) | Cuti 5 hari atau lebih baru final setelah persiapan yang dipilih karyawan selesai: mengembalikan barang, mengalihkan surel, atau keduanya |
| `20-e3s-tindak-penolakan` | XOR-AND (tiga cabang, sistem, atasan, dan karyawan) | Penolakan dicatat, atasan menjadwalkan pembicaraan, **dan** karyawan menanggapi |

Klaim generalisasi iterasi 5 bersandar pada skenario 19 dan 20.

Hasilnya (10 plan per mode): F1 metode lengkap 0,905, generik 0,684, teks XML 0,629, daftar elemen
0,482. Metode lengkap lebih baik daripada teks XML (p = 0,0007), dengan 1,8 kali token dan 1,7 kali
waktu. Rinciannya di `docs/plans/m25-konteks-alur.md`.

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
README-tugas-umum.md   bagian teks tugas yang sama untuk semua skenario
buat_uji_baru.py       penulis BPMN skenario 15 sampai 20 (dari L2 asli, memakai ../buat.py)
```

Skenario 15 sampai 20 menyimpan BPMN drafnya sendiri (`l2-permintaan-cuti.bpmn`) di foldernya, bukan
di kunci studi kasus stack, supaya E1-S dan E2-S tetap memakai 16 model yang sama.

Implementasi referensi ada di repo `Simple-Cuti-stack-eval`, satu branch per skenario: `e3s/xor-and`,
`e3s/xor-or`, dan `e3s/and-or`. Setiap skenario punya tag `e3s-<stack>-bpmn` (BPMN baru) dan
`e3s-<stack>-impl` (implementasi). Kunci butir dikunci di tag `e3s-kunci-dikunci` sebelum plan
pertama dibuat. Skenario uji ada di branch `e3s/serah-terima` dan `e3s/pengganti-atau-catatan`
dengan tag `e3s-<nama>-bpmn` dan `e3s-<nama>-impl`, dan kuncinya dikunci di tag
`e3s-kunci-uji-dikunci` (3 Desember 2026, 19.16), sebelum plan pertamanya. Skenario uji iterasi 4
ada di branch `e3s/cuti-mendadak` dan `e3s/tindak-lanjut-keputusan` dengan pola tag yang sama, dan
kuncinya dikunci di tag `e3s-kunci-uji2-dikunci` (8 Desember 2026), sebelum plan pertamanya.
Skenario uji iterasi 5 ada di branch `e3s/persiapan-berangkat` dan `e3s/tindak-penolakan`, dengan
kunci di tag `e3s-kunci-uji3-dikunci` (10 Desember 2026, 16.39).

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
| Uji XOR-AND (15) | 19 | 11 | 7 |
| Uji XOR-OR (16) | 20 | 10 | 9 |
| Uji XOR-AND (17) | 20 | 13 | 7 |
| Uji AND-OR (18) | 23 | 16 | 10 |
| Uji XOR-OR (19) | 20 | 13 | 7 |
| Uji XOR-AND (20) | 20 | 13 | 6 |

## Penilaian

Rubriknya sama dengan `e3-referensi-llm`: butir kunci bernilai 1, 0,5, atau 0, dan langkah plan
dinilai sesuai, wajar, tidak perlu, atau keliru. Bedanya, penilainya **model lain** (model reviewer
planner, Gemini), bukan Claude yang menulis implementasi dan kunci. Penilai hanya melihat kunci dan
langkah plan, tanpa mode, τ sumber, atau detail run, jadi penilaiannya buta mode. Alasan setiap
penilaian tersimpan di `penilaian/` untuk dicek manusia.

Di iterasi 5, penilai dan planner memakai model yang sama (`gemini-3.8-flash`). Keempat mode dinilai
oleh model itu, jadi perbandingan antarmode tetap setara, tetapi skornya bisa lebih longgar daripada
penilaian manusia atau model lain.

## Menjalankan ulang

    uv run python -m evaluation e3s --process <id L2 di proyek evaluasi stack>
    uv run python -m evaluation e3s-judge
    uv run python -m evaluation e3s-score

Iterasi berikutnya memakai `--iteration v3` (atau `v4`, `v5`) di ketiga perintah. Untuk skenario
uji, tambahkan `--scenarios` dengan nama skenarionya (15 dan 16 untuk iterasi 3, 17 dan 18 untuk
iterasi 4, 19 dan 20 untuk iterasi 5), dan `--name uji` di `e3s-score`.

Ketiganya melewati pekerjaan yang hasilnya sudah ada. Hapus file di `plans/` atau `penilaian/`
untuk mengulang satu run.

## Ancaman validitas

- Untuk skenario uji, penulis implementasi dan kunci adalah model yang juga merevisi aturan
  dampaknya (sejak iterasi 4 juga merancang BPMN skenario ujinya), jadi kunci bisa condong ke butir yang kini ada di checklist. Pengamannya: kunci
  ditulis dari diff dengan aturan poin yang sama seperti 12 sampai 14, dikunci sebelum plan
  pertama, dan dinilai oleh Gemini, bukan penulis kunci, tanpa tahu modenya.
- Implementasi referensi dan kuncinya ditulis oleh satu model (Claude). Penilainya model lain,
  tetapi kunci bisa tetap condong ke satu cara implementasi. Skor butir inti dilaporkan terpisah.
- Satu implementasi hanyalah satu kemungkinan yang benar.
- Lima run per mode per skenario masih sedikit, dan skenario uji tiap iterasi hanya dua. Simpangan baku dan uji
  Mann-Whitney ikut dilaporkan.
