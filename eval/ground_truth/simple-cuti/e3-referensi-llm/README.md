# E3 dengan implementasi referensi dari LLM: Simple Cuti

Setiap subfolder adalah satu evaluasi: plan dari planner dibandingkan dengan perubahan kode yang
dibuat LLM untuk fitur yang sama. Planner menampilkan semuanya di halaman proyek Simple Cuti,
pada kartu **Evaluasi E3**.

| Evaluasi | Recall | Precision | F1 |
|---|---|---|---|
| [kelola-jatah-cuti](kelola-jatah-cuti/README.md) | 75,8% (ketat 63,6%) | 95,8% | 84,6% (ketat 76,5%) |

## Susunan folder

```
eval/ground_truth/
└── <proyek>/                    nama folder proyek, huruf kecil: Simple-Cuti -> simple-cuti
    └── e3-referensi-llm/
        ├── hitung.py            menghitung skor semua evaluasi di bawahnya
        └── <evaluasi>/          huruf kecil, angka, tanda hubung
            ├── laporan.json     judul, deskripsi, tanggal, repo implementasi
            ├── kunci.json       poin perubahan dari diff implementasi
            ├── pencocokan.json  nilai tiap poin, penilaian tiap langkah plan, temuan
            └── ...              README, teks tugas, hasil hitung
```

Planner menemukan evaluasi sebuah proyek dari nama folder proyeknya, jadi proyek baru tidak perlu
diatur di mana pun. **Folder ini harus tetap di repo planner, jangan di repo proyek.** Planner
meng-index repo proyek, dan kunci jawaban di sana akan ikut terbaca oleh agent yang sedang dinilai.

## Metrik

- **Recall** = poin kunci yang ada di plan ÷ semua poin kunci. Versi *longgar* menghitung nilai
  0,5 ("sebagian"); versi *ketat* hanya menghitung nilai 1.
- **Precision** = langkah plan yang dinilai `sesuai` atau `wajar` ÷ semua langkah plan.
- **F1** = 2 · P · R / (P + R), dari rasio yang belum dibulatkan, versi longgar dan ketat.
- **Recall per layer** dan **recall poin inti** memakai rumus recall yang sama pada sebagian poin.

Recall dihitung per poin kunci dan precision per langkah plan, jadi satuannya berbeda. Ini perlu
disebut di laporan.

Halaman di planner menghitung ulang skor setiap kali dibuka (`app/reports/llm_reference.py`).
`hitung.py` memakai rumus yang sama untuk menulis `hasil.json` dan `03-pencocokan.md`.

## Menambah evaluasi

1. Buat repo evaluasi dari salinan proyek (jangan mengubah folder yang di-index planner), commit
   titik awalnya, lalu masukkan draft BPMN dari planner.
2. Tulis teks tugas untuk LLM dari diff BPMN planner saja, tanpa isi plan.
3. Minta LLM mengimplementasikan, satu commit per proses, lalu verifikasi sampai tes lulus dan
   fiturnya jalan.
4. Susun `kunci.json` dari diff, lalu commit **sebelum** membuka plan.
5. Buat `laporan.json`, isi `pencocokan.json` setelah membaca plan, lalu jalankan
   `python3 hitung.py <evaluasi>`.
6. Buka halaman proyek di planner. Evaluasi baru langsung muncul di kartu Evaluasi E3.

Untuk proyek lain (misalnya Simple-ERP), buat `eval/ground_truth/simple-erp/e3-referensi-llm/`
dengan susunan yang sama, dan salin `hitung.py` ke sana.
