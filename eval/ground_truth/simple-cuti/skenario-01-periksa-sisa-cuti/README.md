# Skenario 01: periksa sisa cuti sebelum ditinjau

## Perubahan BPMN

`pengajuan-cuti.bpmn` di folder ini adalah baseline dengan satu tambahan: serviceTask
**LV-005 "Periksa sisa cuti"** (lane Sistem) di antara LV-001 dan LV-002. Kontrak aksinya
(`cuti.balance.check`) menyatakan:

- membaca jatah cuti karyawan untuk tahun `startDate`;
- pengajuan hanya tersimpan bila `days <= remainingDays`, selain itu ditolak dengan
  `INSUFFICIENT_BALANCE`;
- formulir menampilkan sisa cuti tahun ini dan pesan bila tidak cukup.

Diff planner untuk perubahan ini menghasilkan tepat satu perubahan tingkat atas: `INSERT_TASK`.

Cara memakainya: buka proses "Pengajuan cuti" di planner, tab Edit, lalu buka file ini lewat menu
editor (atau tambahkan task yang sama dengan tangan), Save draft, Generate plan.

## Plan yang benar

Bagian "harus" adalah yang wajib muncul di plan yang baik. Bagian "tidak boleh" adalah tanda plan
melebar ke kode yang tidak terkait, seperti yang terjadi pada plan Simple-ERP sebelumnya.

| Layer | Harus | File |
|---|---|---|
| db | Tabel jatah cuti per karyawan per tahun, dengan isi awal untuk Rina, Dimas, Budi | baru: `backend/migrations/000003_leave_balances.up.sql` dan `.down.sql` |
| db | Membaca sisa cuti (jatah dikurangi hari yang APPROVED dan SUBMITTED di tahun itu), dan memeriksanya di transaksi yang sama dengan `INSERT`, dengan baris jatah dikunci (`FOR UPDATE`) supaya dua pengajuan bersamaan tidak sama-sama lolos | `backend/internal/leave/adapter/postgres/store.go` (`Create`, metode baru untuk sisa cuti) |
| usecase | Error baru `INSUFFICIENT_BALANCE`; `Submit` menjalankan pemeriksaan LV-005 sebelum menyimpan; interface `Store` bertambah | `backend/internal/leave/domain/leave_request.go`, `backend/internal/leave/application/service.go` |
| api | `INSUFFICIENT_BALANCE` → 422 dengan pesan Indonesia; route baru untuk membaca sisa cuti aktor (misalnya `GET /api/v1/leave-balance`) | `backend/internal/leave/adapter/http/handler.go` |
| ui | Formulir menampilkan sisa cuti dan pesan dari server; fungsi client baru untuk route sisa cuti | `frontend/features/leave/leave-request-form.tsx`, `frontend/lib/api.ts` |
| style | Opsional: gaya untuk teks sisa cuti | `frontend/features/leave/leave.css` |
| state | Tidak ada status baru. Pengajuan yang ditolak pemeriksaan tidak pernah tersimpan, jadi tetap hanya SUBMITTED / APPROVED / REJECTED | – |
| test | Domain (cukup / tidak cukup), service (tidak menyimpan bila tidak cukup), handler (422), store (sisa cuti dan pengajuan bersamaan), formulir (menampilkan sisa dan pesan) | `*_test.go` yang sudah ada, `backend/internal/leave/leavetest/store.go`, `frontend/features/leave/leave-request-form.test.tsx` |

**Tidak boleh** (tanda plan melebar):

- mengubah `SaveDecision`, handler `approve` / `reject`, atau `LeaveReviewPanel`: LV-002, LV-003
  dan LV-004 tidak berubah;
- menambah status baru seperti `BALANCE_CHECKED`;
- mengedit migrasi `000001` atau `000002` yang sudah berjalan, alih-alih membuat `000003`.

**Pertanyaan terbuka yang baik bila disebut plan:** cuti yang melewati pergantian tahun (kontrak
memakai tahun `startDate`), dan apakah pengajuan yang masih SUBMITTED ikut mengurangi sisa
(jawaban di sini: ya, supaya jatah tidak terpakai dua kali).

## Daftar file untuk E3

Bila skenario ini nanti diimplementasikan sungguhan di branch Simple-Cuti, file yang berubah di
branch itulah kunci jawaban E3 (lihat README ground truth). Perkiraan dari tabel di atas: 15 file,
2 di antaranya baru.
