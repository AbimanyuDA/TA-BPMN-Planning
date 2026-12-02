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
| `tests/unit/test_tau_case_study.py` | Studi kasus τ: keempat draft cocok dengan kuncinya, draft XOR-AND dan XOR-OR mendapat kewajiban berbeda, ablation tidak melihat stack |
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

Hasil E1-S, E2-S, dan E3-S juga bisa dilihat di aplikasi. Buka proyek **Simple Cuti (evaluasi
stack)**, lalu klik kartu **Evaluasi invisible task (τ)**. Angkanya dihitung ulang setiap kali halaman dibuka,
dan setiap plan E3-S bisa dibuka untuk melihat nilai serta alasan penilai per butir dan per
langkah.

Hasil dan bacaannya: `eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/hasil.md`. Alasan
setiap penilaian ada di folder `penilaian/` tiap skenario, dan sebaiknya dicek sebagian secara
manual.

## C. Mencoba di aplikasi

Cara ini untuk melihat sendiri, atau untuk demo ke dosen, apa yang dilakukan metode pada satu
perubahan BPMN.

### C1. Studi kasus τ (mulai dari sini)

Proyek **Simple Cuti (studi kasus τ)** khusus untuk τ dan sudah berisi plan untuk setiap draft
(`eval/ground_truth/simple-cuti/studi-kasus-tau/README.md`). Keempat draft menambah task yang
sama, **Tandai di kalender tim**, di cabang Disetujui. Yang berbeda hanya cara menyambungnya:

| Plan | Draft | Bentuk | Perubahan τ | Butir sinkronisasi |
|---|---|---|---|---|
| v1 | `1-xor-and` | Blok AND: dicatat dan ditandai | New τ stack XOR-AND | `state.sync_all` |
| v2 | `2-xor-or` | Blok OR: ditandai hanya kalau karyawan mengizinkan | New τ stack XOR-OR | `state.sync_chosen` |
| v3 | `3-and-or` | v1 ditambah blok OR di cabang Ditolak | New τ stack AND-OR | keduanya, ditambah `state.which_block` |
| v4 | `4-kontrol` | Dicatat lalu ditandai, berurutan | tidak ada | tidak ada |

1. Buka proyek **Simple Cuti (studi kasus τ)**, lalu proses **Permintaan cuti**, lalu daftar plan.
2. Buka plan v1, tab **Diagram**. Kanvas menunjukkan BPMN sesudah perubahan: hijau untuk elemen
   baru, kuning untuk yang berubah, ungu untuk gateway τ. Pilihan **Before** menunjukkan BPMN
   sebelum perubahan, dengan elemen yang dihapus berwarna merah. Klik elemen berwarna, atau salah
   satu perubahan di daftar di bawah kanvas, untuk melihat perubahan di elemen itu dan langkah plan
   yang menanganinya.
3. Masih di plan v1, buka tab **τ trace**. Di sana terlihat τ di BPMN, artinya, butir yang wajib
   dijaga kode, dan langkah plan yang mengerjakannya.
4. Buka plan v2 dan bandingkan. BPMN-nya hanya berbeda di tipe gateway, tetapi butir yang wajib
   dijaga dan langkah plan-nya berbeda.
5. Buka plan v4. Plan ini tidak punya tab **τ trace**, karena BPMN-nya tidak punya τ.
6. Untuk mengedit diagramnya, buka proses, klik **Open BPMN file**, lalu pilih file draft di folder
   studi kasus. Panel **Invisible tasks (τ)** menunjukkan τ-nya, dan **Compare without τ
   handling** di tab **Changes** menunjukkan apa yang hilang tanpa penanganan τ. Setelah selesai,
   klik **Discard draft**.

Draft yang tersimpan di proses itu adalah `1-xor-and`, jadi panel τ langsung menampilkan stack
XOR-AND-nya. Kalau ingin membuat ulang plan sebuah draft, buka file draft itu, **Save draft**, lalu
**Generate plan**.

### C2. Draft lain dari studi kasus stack

1. Buka http://localhost:5180, pilih proyek **Simple Cuti (evaluasi stack)**, lalu proses
   **Permintaan cuti**.
2. Lihat tab **Invisible tasks (τ)** di panel kanan. Tab ini terbuka lebih dulu bila proses belum
   punya draft, dan berisi semua τ di diagram yang sedang diedit:
   - jenis setiap τ dan aturan yang dibawanya;
   - cabang setiap blok;
   - butir yang wajib dijaga kode (**What the code must keep true**).

   Di kanvas, τ ditandai garis putus-putus ungu dengan badge, misalnya `τ AND-OR`. Tombol bidik
   pada sebuah kartu memusatkan kanvas ke stack itu. Baseline proses ini belum punya τ, jadi
   untuk melihatnya buka dulu model stack di langkah 3.
3. Klik **Open BPMN file** dan pilih salah satu draft, misalnya:
   - `eval/ground_truth/simple-cuti/studi-kasus-stack/14-e3s-cuti-panjang-singkat/l2-permintaan-cuti.bpmn`
     (AND-OR);
   - `.../12-e3s-kalender-tim/l2-permintaan-cuti.bpmn` (XOR-AND);
   - `.../model/l2-permintaan-cuti-stack.bpmn` (ketiga stack sekaligus).
4. Buka tab **Changes**. Perubahan τ ada paling atas, di bawah judul **Invisible task (τ)
   changes**, dengan label seperti **New τ stack** atau **τ stack type**. Setiap kartu menunjukkan:
   - jenis τ sebelum dan sesudah;
   - cabang tiap blok;
   - daftar **What the plan must cover** (checklist τ).

   Tombol **Compare without τ handling** menjalankan diff yang sama dengan ablation, lalu
   menampilkan perubahan dan butir checklist yang hilang tanpa penanganan τ.
5. Klik **Save draft**, lalu **Generate plan**. Tunggu sekitar satu menit.
6. Di halaman plan, buka tab **τ trace**. Untuk setiap perubahan τ, tab ini menampilkan:
   - τ sumbernya, misalnya `τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT`;
   - artinya bagi sebuah kasus;
   - tabel butir yang wajib dijaga kode, beserta status cakupannya dan langkah plan yang
     mengerjakannya (berikut file-nya).

   Butir sinkronisasi (`state.sync_all`, `state.sync_chosen`) harus **Addressed**. Butir ini wajib,
   jadi tidak bisa dijawab "tidak berlaku".
7. Selesai mencoba, klik **Discard draft** supaya proses kembali ke baseline.

Untuk membandingkan plan, bukan hanya diff, dengan ablation, tambahkan `STACK_HANDLING=generic`
ke `.env`, restart backend, lalu ulangi langkah 3 sampai 6. Tab τ di panel kanan akan memberi tahu
bahwa penanganan τ sedang mati, dan plan tidak punya checklist τ. Hapus baris itu lagi setelah
selesai.

Tip: jangan mencoba di proyek evaluasi ketika `e3s` sedang berjalan, karena eksperimen memakai
draft proses yang sama.
