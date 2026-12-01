# Skenario 02: aturan sisa cuti digambar di BPMN

Versi skenario 01 yang aturannya tidak lagi tersembunyi di kontrak. Di skenario 01, "Periksa sisa
cuti" hanya satu kotak, dan kontraknya bisa dibaca dua cara: pengajuan ditolak saat dikirim, atau
tersimpan lalu ditolak. Di sini BPMN memutuskannya:

```
[Ajukan permintaan cuti] → [LV-005 Periksa sisa cuti] → <Sisa cuti cukup?>
   ├ Cukup: days <= remainingDays → [Tinjau permintaan cuti] → <Cuti disetujui?> → … → (Cuti diputuskan atasan) ┐
   └ Tidak cukup (default)        → [LV-006 Tolak pengajuan otomatis] → (Cuti ditolak otomatis) ───────────────┴→ <gabung> → selesai
```

Pengajuan tersimpan dulu (LV-001, SUBMITTED), lalu sistem menolaknya bila sisa cuti tidak cukup
(LV-006: REJECTED, catatan "Sisa cuti tidak cukup", tanpa peninjau). Permintaan itu tidak pernah
sampai ke atasan.

Lolos parser dan pemeriksa profil planner. Diff (sejak M7) melaporkan: `ADD_DECISION` "Sisa cuti
cukup?" dengan kedua cabangnya, `INSERT_TASK` LV-005, `ACTIVITY_ADDED` LV-006 "pada cabang Tidak
cukup", dan dua event hasil.

## Plan yang benar

| Layer | Harus | File |
|---|---|---|
| db | Tabel jatah cuti per karyawan per tahun dengan isi awal | baru: `backend/migrations/000003_leave_balances.up.sql` dan `.down.sql` |
| db | `leave_events.actor_id` boleh kosong untuk keputusan sistem (atau ada aktor sistem yang jelas), di migrasi baru yang sama | idem |
| db | Membaca sisa cuti (jatah dikurangi APPROVED dan SUBMITTED tahun itu) dengan baris jatah dikunci, di transaksi pengajuan | `backend/internal/leave/adapter/postgres/store.go` |
| state / usecase | Transisi baru SUBMITTED → REJECTED oleh sistem dengan catatan tetap; trace `LV-006` | `backend/internal/leave/domain/leave_request.go` |
| usecase | `Submit`: simpan, periksa sisa (LV-005), lalu tolak otomatis (LV-006) bila tidak cukup | `backend/internal/leave/application/service.go` |
| api | Route untuk membaca sisa cuti aktor; respons pengajuan memuat status akhirnya | `backend/internal/leave/adapter/http/handler.go` |
| ui | Formulir menampilkan sisa cuti; setelah mengirim, pesan bila langsung ditolak | `frontend/features/leave/leave-request-form.tsx`, `frontend/lib/api.ts` |
| test | Domain, service (cukup / tidak cukup, event LV-001 lalu LV-006), handler, store, formulir | tes yang sudah ada, `leavetest/store.go` |

**Tidak boleh:** mengubah migrasi 000001/000002; status baru; mengubah handler approve/reject,
`SaveDecision` untuk keputusan atasan, atau `LeaveReviewPanel` (panel itu sudah hanya menampilkan
SUBMITTED); mengembalikan error 422 alih-alih menyimpan lalu menolak, karena BPMN menggambar
penolakan sebagai hasil proses.
