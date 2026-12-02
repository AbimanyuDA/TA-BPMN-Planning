# Studi kasus τ: satu task, empat cara menyambungnya

Studi kasus kecil untuk melihat, langsung di aplikasi, bahwa planner membedakan jenis invisible
non-prime task (τ). Untuk pengukuran E1-S sampai E3-S, pakai studi kasus stack
(`../studi-kasus-stack`). Folder ini khusus untuk demo dan pemahaman.

## Isinya

Baseline-nya L2 "Permintaan cuti" Simple-Cuti apa adanya (`baseline/`, sama persis dengan file di
repo Simple-Cuti). Baseline ini tidak punya τ:

> Ajukan → Tinjau → **Cuti disetujui?** → Catat cuti disetujui / Catat penolakan → Lihat keputusan

Keempat draft menambah satu task sistem yang sama, **Tandai di kalender tim**, di cabang
Disetujui. Bedanya hanya cara task itu disambungkan dengan "Catat cuti disetujui":

| Draft | Bentuknya | τ | Perubahan stack yang benar | Yang wajib dijaga kode |
|---|---|---|---|---|
| `1-xor-and` | Blok AND: dicatat **dan** ditandai, selalu keduanya | 2 | `STACK_FORMED` XOR-AND | `state.sync_all`: hasil kedua cabang disimpan bersama dalam satu transaksi |
| `2-xor-or` | Blok OR: selalu dicatat, ditandai **hanya kalau** karyawan mengizinkan | 2 | `STACK_FORMED` XOR-OR | `state.sync_chosen`: catat cabang yang dipilih, tunggu cabang itu saja |
| `3-and-or` | Draft 1, ditambah blok OR di cabang Ditolak: penolakan selalu dicatat, atasan boleh menyarankan tanggal lain | 4 | `STACK_FORMED` AND-OR | Keduanya, ditambah `state.which_block`: permintaan sedang di blok mana |
| `4-kontrol` | Dicatat **lalu** ditandai, berurutan, tanpa gateway | 0 | tidak ada | Tidak ada butir τ |

Cara membacanya:

- **Draft 1 dan 2** punya task dan alur yang sama persis, hanya tipe gateway-nya yang berbeda.
  Kalau planner hanya melihat task, keduanya akan sama. Planner membedakannya lewat τ, sehingga
  checklist-nya berbeda.
- **Draft 4** punya task yang sama tanpa τ. Di sini planner tidak boleh mengarang stack.
- **Draft 3** menunjukkan jenis gabungan, AND-OR.
- **Tanpa penanganan τ (ablation)**, tidak satu pun draft punya perubahan stack. Draft 1 dan 2
  juga kehilangan checklist yang membedakannya.

Kedua blok di draft 1 dan 2 dikerjakan sistem ("Catat cuti disetujui" adalah call activity), jadi
checklist-nya memakai varian sistem. Blok penolakan di draft 3 berisi task atasan, sehingga
stack AND-OR-nya memakai checklist lengkap.

## File

- `buat.py`: menulis keempat draft dan `kunci.json`. Model dan tata letaknya dipinjam dari
  `../studi-kasus-stack/buat.py`.
- `kunci.json`: kunci jawaban yang ditulis tangan dari makna BPMN, bukan dari keluaran planner.
  Isinya τ per draft (pasangan gateway, jenis, sisi), stack beserta cabang per blok, perubahan stack
  terhadap baseline, dan butir checklist-nya.
- `backend/tests/unit/test_tau_case_study.py` mencocokkan sistem dengan kunci ini.

```sh
python3 buat.py                                          # menulis ulang draft dan kunci
cd ../../../../backend && uv run pytest tests/unit/test_tau_case_study.py -q
```

## Di aplikasi

Proyek **Simple Cuti (studi kasus τ)** memakai salinan Simple-Cuti tersendiri
(`Simple-Cuti-tau`, di sebelah folder `Simple-Cuti`), dengan layer rules dan mapping yang sama dengan
proyek "Simple Cuti". Proses "Permintaan cuti" di proyek itu punya satu plan untuk setiap draft:

| Plan | Draft | Perubahan τ | Butir τ | Langkah | Isi langkah yang khas |
|---|---|---|---|---|---|
| v1 | `1-xor-and` | XOR-AND | 4, `state.sync_all` addressed | 7 | Status cuti dan entri kalender tim disimpan dalam satu transaksi |
| v2 | `2-xor-or` | XOR-OR | 3, `state.sync_chosen` addressed | 10 | Kolom preferensi kalender, aturan memilih cabang, tes kombinasi cabang |
| v3 | `3-and-or` | AND-OR | 13, ketiga butir sinkronisasi addressed | 12 | Status blok yang sedang berjalan, endpoint penolakan dengan saran tanggal |
| v4 | `4-kontrol` | tidak ada | 0, tanpa tab τ trace | 3 | Task kalender disisipkan setelah pencatatan, tanpa sinkronisasi |

Plan dibuat oleh model bahasa, jadi isi langkahnya bisa berbeda kalau dibuat ulang. Jenis perubahan
τ dan butir checklist-nya tidak berubah, karena keduanya berasal dari BPMN. Draft yang tersimpan di
proses itu adalah `1-xor-and`.

Langkah mencobanya ada di `docs/panduan-pengujian-stack.md` bagian C.
