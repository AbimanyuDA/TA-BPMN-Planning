# Panduan pengujian: invisible non-prime task (stack)

Ada tiga cara menguji, dengan tujuan yang berbeda:

| | Cara | Menjawab | Lama |
|---|---|---|---|
| A | Tes otomatis kode | Apakah programnya benar? | Beberapa detik |
| B | Eksperimen E1-S, E2-S, E3-S | Seberapa bagus metodenya? Angka untuk buku | Detik (E1-S, E2-S), 30-45 menit (E3-S) |
| C | Mencoba di aplikasi | Seperti apa hasilnya bagi pengguna? Untuk demo | 5 menit per skenario |

Semua perintah dijalankan dari folder `backend/`, kecuali disebut lain.

## Persiapan

```sh
docker compose up -d neo4j                  # database planner
cd backend && uv run uvicorn app.main:create_app --factory --port 8100
cd frontend && pnpm dev                     # http://localhost:5180
```

## A. Tes otomatis

```sh
uv run pytest tests/unit -q -m "not model"  # 600+ tes, tanpa jaringan
uv run ruff check . && uv run mypy          # gaya kode dan tipe
```

Tes yang khusus untuk metode TA ini:

| File | Yang dites |
|---|---|
| `tests/unit/test_stack_labels.py` | Pengenalan τ: XOR-AND, XOR-OR, AND-OR, sisi SPLIT dan JOIN, pasangan, stack bersarang |
| `tests/unit/test_stack_changes.py` | Enam jenis perubahan stack dan checklist-nya, termasuk butir wajib dan varian blok tugas sistem |
| `tests/unit/test_stack_source.py` | Plan menyebut τ sumber setiap perubahan stack |
| `tests/unit/test_stack_ablation.py` | Mode ablation hanya mematikan penanganan stack |
| `tests/unit/test_eval_stacks.py`, `test_eval_e3s.py` | Cara E1-S, E2-S, dan E3-S menghitung skor |

Hasil yang benar: semua `passed`, tidak ada `failed`.

## B. Eksperimen

### E1-S: apakah τ dikenali dengan benar

```sh
uv run python -m evaluation e1s
```

Membaca 15 model BPMN di `eval/ground_truth/simple-cuti/studi-kasus-stack/`, lalu membandingkan
τ yang ditemukan sistem dengan kunci jawaban (`kunci.json`) di tiga tingkat:

1. τ ditemukan (pasangan gateway-nya);
2. jenis dan sisinya benar;
3. pasangan SPLIT dan JOIN-nya benar.

Eksperimen dijalankan dua kali: sistem lengkap (`full`) dan ablation (`generic`, semua τ dianggap
stack generik). Cara membaca hasilnya: ablation menemukan semua τ (recall 1,0) tetapi tidak tahu
jenisnya (recall 0). Sistem lengkap tahu keduanya.

### E2-S: apakah perubahan stack terdeteksi

```sh
uv run python -m evaluation e2s
```

Membandingkan 15 pasang baseline dan draft dengan perubahan yang benar di kunci, misalnya "blok AND
menjadi OR" (`STACK_TYPE_CHANGED`). Tabel terakhir menunjukkan apa yang dilaporkan ablation
sebagai gantinya. Tabel ini bagus untuk contoh di buku, karena ablation hanya melihat jejaknya
(task ditambah atau dihapus, cabang ditambah atau dihapus), bukan perubahan strukturnya.

### E3-S: apakah plan-nya bagus

Ini eksperimen utama. Pertanyaannya: kalau plan dikerjakan programmer, seberapa dekat hasilnya
dengan implementasi yang benar?

```sh
uv run python -m evaluation e3s --process <id proses L2 di proyek "Simple Cuti (evaluasi stack)">
uv run python -m evaluation e3s-judge       # menilai plan baru
uv run python -m evaluation e3s-score       # menghitung skor
```

Alurnya:

1. **Skenario.** Tiga perubahan, masing-masing satu stack: kalender tim (XOR-AND), dokumen cuti
   khusus (XOR-OR), dan cuti panjang/singkat (AND-OR).
2. **Implementasi referensi.** Setiap skenario diimplementasikan sungguhan di repo
   `Simple-Cuti-stack-eval`, sampai semua tesnya lulus. Ini hanya alat ukur, bukan bagian
   produk TA.
3. **Kunci.** Dari diff implementasi itu disusun butir penting, misalnya "persetujuan dan tanda
   kalender ditulis dalam satu transaksi". Butir yang ada karena makna stack-nya diberi tanda
   `stack`. Kunci dikunci sebelum plan pertama dibuat (tag git `e3s-kunci-dikunci`).
4. **Plan.** Planner membuat plan untuk setiap skenario, 5 kali dengan metode lengkap dan 5 kali
   dengan ablation.
5. **Penilaian.** Model lain (Gemini) menilai setiap plan terhadap kunci, tanpa tahu mode plan
   itu. Butir kunci bernilai 1, 0,5, atau 0. Setiap langkah plan dinilai sesuai, wajar, tidak
   perlu, atau keliru.
6. **Skor.**
   - recall: berapa butir kunci yang tercakup;
   - precision: berapa langkah plan yang benar;
   - F1;
   - recall butir stack: angka terpenting untuk TA ini.

Hasil dan bacaannya: `eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/hasil.md`. Alasan
setiap penilaian ada di folder `penilaian/` tiap skenario, dan sebaiknya dicek sebagian secara
manual.

## C. Mencoba di aplikasi

Cara ini untuk melihat sendiri, atau untuk demo ke dosen, apa yang dilakukan metode pada satu
perubahan BPMN.

1. Buka http://localhost:5180, pilih proyek **Simple Cuti (evaluasi stack)**, lalu proses
   **Permintaan cuti**.
2. Klik **Open BPMN file** dan pilih salah satu draft, misalnya:
   - `eval/ground_truth/simple-cuti/studi-kasus-stack/14-e3s-cuti-panjang-singkat/l2-permintaan-cuti.bpmn`
     (AND-OR);
   - `.../12-e3s-kalender-tim/l2-permintaan-cuti.bpmn` (XOR-AND);
   - `.../model/l2-permintaan-cuti-stack.bpmn` (ketiga stack sekaligus).
3. Lihat panel **Changes** di kanan. Perubahan stack muncul dengan label **New stack**, ringkasan
   yang menyebut jenis stack dan cabangnya, dan daftar **What the plan must cover** (checklist
   stack).
4. Klik **Save draft**, lalu **Generate plan**. Tunggu sekitar satu menit.
5. Di halaman plan, periksa:
   - daftar perubahan BPMN: perubahan stack diakhiri τ sumbernya, misalnya
     `τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT`;
   - langkah plan: langkah untuk perubahan stack punya baris **Sumber: τ …**;
   - cakupan checklist: butir sinkronisasi stack (`state.sync_all`, `state.sync_chosen`) harus
     **ditangani**. Butir ini wajib, jadi tidak bisa dijawab "tidak berlaku".
6. Selesai mencoba, klik **Discard draft** supaya proses kembali ke baseline.

Untuk melihat perbedaan dengan ablation di aplikasi, tambahkan `STACK_HANDLING=generic` ke `.env`,
restart backend, lalu ulangi langkah 2 sampai 5. Panel Changes tidak lagi menampilkan perubahan
stack, dan plan tidak punya checklist stack. Hapus baris itu lagi setelah selesai.

Tip: jangan mencoba di proyek evaluasi ketika `e3s` sedang berjalan, karena eksperimen memakai
draft proses yang sama.
