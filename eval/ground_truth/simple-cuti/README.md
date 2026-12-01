# Ground truth: Simple Cuti

Aplikasi uji dengan satu domain, di `/Users/abimanyudans/Project/Simple-Cuti`. BPMN-nya ada di
repo itu per level (`docs/bpmn/`, L0 sampai L3). Semua yang menjadi jawaban disimpan di sini, di
luar repo aplikasi, supaya tidak ikut ter-index dan terbaca agent.

| File | Isi |
|---|---|
| `mapping.json` | 68 link dan 5 pengecualian untuk 5 task L2 (`CUTI-L2-PERMINTAAN`) × 7 layer, dalam format ekspor planner |
| `PROCESS-MAPPING.md` | Isi `mapping.json` sebagai tabel per task |
| `skenario-04-kelola-jatah-cuti/` | Rancangan subproses baru "Kelola jatah cuti": L0 dengan pilihan XOR, L1, L2, dan dua L3. Di planner menjadi draft L0 dan empat proses baru (`new`) |
| `skenario-03-aturan-di-note/` | L2 versi baru: cek sisa cuti digambar sebagai keputusan, aturannya di note |
| `studi-kasus-stack/` | L2 "Permintaan cuti" dengan ketiga stack (XOR-OR, AND-OR, XOR-AND), 15 skenario perubahan, kunci untuk E1-S dan E2-S, dan E3-S per stack (`e3s/`). Ditulis oleh `buat.py` |
| `e3-referensi-llm/` | E3: plan dibandingkan dengan implementasi referensi buatan LLM, satu subfolder per evaluasi (kunci jawaban, pencocokan, recall/precision/F1). Tampil di planner pada kartu Evaluasi E3 halaman proyek |
| `skenario-01-…`, `skenario-02-…`, `uji-hapus-event-hasil/` | Uji pada model lama satu file (`LV-L2-001`, sebelum konvensi level); disimpan sebagai riwayat dan pembanding sebelum/sesudah M7 |

## Cara mapping ini dibuat

Dari membaca kode Simple-Cuti, bukan dari keluaran planner. Setiap target (`kind` + `ref`) dicek
ada di index planner untuk proyek "Simple Cuti" sebelum file ditulis, dan file lolos validasi
`MappingFile` planner. Berbeda dengan `simple-erp-p2p.json`, ketujuh layer diisi, karena di
aplikasi sekecil ini setiap komponen jelas milik task mana:

- **api**: route dan handler-nya;
- **usecase**: method service dan aturan domain yang dipanggilnya;
- **db**: method store yang menulis atau membaca, dan tabelnya;
- **state**: fungsi domain yang menentukan transisi status;
- **ui / style**: komponen, fungsi client yang dipanggilnya, dan file CSS-nya. LV-003 dan LV-004
  adalah serviceTask, jadi ui dan style dicatat "tidak berlaku" beserta alasannya;
- **test**: tes yang gagal bila perilaku task itu rusak.

Aturan layer proyek di planner (`leavetest/**` → test, `status.ts` → ui, `vitest.*` → config)
memperbaiki tiga tebakan heuristik yang salah; tanpa aturan itu layer state berisi fake store tes.

## Cara memakainya

1. Buka proses "Pengajuan cuti" di planner, halaman Baseline mapping, jalankan **Suggest with
   agent**, lalu bandingkan usulan agent dengan `PROCESS-MAPPING.md`. Atau ukur dengan E2:

       uv run python -m evaluation e2 --project <id Simple Cuti> --process <id Pengajuan cuti> --with-model

2. Untuk menguji planner tanpa dipengaruhi kualitas mapping, import `mapping.json` di halaman
   Baseline mapping (semua link langsung berstatus confirmed), lalu jalankan skenario 01.
