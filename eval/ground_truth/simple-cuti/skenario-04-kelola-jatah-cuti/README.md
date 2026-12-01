# Skenario 04: subproses baru "Kelola jatah cuti"

Rancangan fitur yang belum ada di Simple-Cuti: HRD menetapkan jatah cuti tahunan tiap karyawan,
karyawan melihat sisa cutinya. Disimpan di sini, di luar repo aplikasi, supaya index kode tidak
pernah membacanya sebagai fitur yang sudah ada.

| File | Proses | Di planner |
|---|---|---|
| `level-0/l0-simple-cuti.bpmn` | SIMPLECUTI-L0-PETA | draft L0; baseline-nya L0 di repo (hanya "Pengajuan cuti") |
| `kelola-jatah-cuti/level-1/l1-kelola-jatah-cuti.bpmn` | JATAH-L1-KELOLA | proses baru (`new`) |
| `kelola-jatah-cuti/level-2/l2-jatah-cuti-tahunan.bpmn` | JATAH-L2-TAHUNAN | proses baru (`new`) |
| `kelola-jatah-cuti/level-3/l3-tetapkan-jatah-tahunan.bpmn` | JATAH-L3-TETAPKAN | proses baru, baseline start dan end saja |
| `kelola-jatah-cuti/level-3/l3-lihat-sisa-cuti.bpmn` | JATAH-L3-LIHAT-SISA | proses baru (`new`) |

Yang diharapkan:

- **L0**: dua perubahan (cabang baru ke "Kelola jatah cuti", join), tanpa langkah kode dan tanpa
  panggilan model, dengan catatan bahwa "Kelola jatah cuti" direncanakan di prosesnya sendiri.
  Sudah diuji: 0 panggilan, 0 token.
- **L1 dan L2**: task manual di luar aplikasi ("Umumkan jatah ke karyawan") ditandai tidak berlaku
  karena note-nya; call activity ke L3 tidak menghasilkan langkah.
- **L3 Tetapkan jatah tahunan**: peran HRD, tabel jatah dan riwayatnya, layar pengaturan, tes. Tidak
  boleh mengubah migration yang sudah ada.

"Plan all changes" di halaman proyek merencanakan semuanya sekaligus, L0 lebih dulu.
