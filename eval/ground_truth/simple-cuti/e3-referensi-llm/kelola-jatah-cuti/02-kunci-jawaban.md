# Kunci jawaban (Jalur B)

Disusun dari diff implementasi di repo `Simple-Cuti-eval`, **sebelum plan planner dibaca**. Commit
ini dikunci di repo itu (lihat README) supaya urutannya bisa dibuktikan.

- **Implementor:** Claude (Anthropic), model claude-opus-5-5, lewat Claude Code; planner memakai Gemini
- **Sumber:** Simple-Cuti-eval: git diff bpmn-baru..skenario-a, skenario-a..skenario-b, skenario-b..skenario-c
- **Aturan poin:** Satu poin = satu perubahan perilaku atau satu artefak di satu layer (layer planner: ui, style, api, usecase, db, state, test). inti = dituntut langsung oleh BPMN; pendukung = keputusan implementasi yang tetap perlu agar perubahan benar atau rapi.

## Skenario A: L3 Tetapkan jatah tahunan (JATAH-L3-TETAPKAN)

Commit `skenario-a`. 14 poin (12 inti, 2 pendukung).

| # | Layer | Jenis | Poin perubahan | Bukti di kode |
|---|---|---|---|---|
| A1 | db | inti | Tabel jatah cuti: satu baris per karyawan per tahun, jumlah hari 0-30 | backend/migrations/000003_leave_quotas.up.sql (leave_quotas) |
| A2 | db | inti | Tabel riwayat perubahan jatah (nilai lama, nilai baru, pelaku, waktu) | 000003_leave_quotas.up.sql (leave_quota_events) |
| A3 | db | inti | Peran HRD ada di data karyawan (role 'hr' diizinkan, pengguna HRD demo) | 000003_leave_quotas.up.sql (employees_role_check, e-sari) |
| A4 | state | inti | Hanya HRD yang boleh menetapkan jatah; selain HRD ditolak | domain/quota.go NewQuotas, ErrNotHR |
| A5 | state | inti | Jumlah jatah harus 0 sampai 30 hari; di luar itu HRD diminta memperbaiki, tidak ada yang tersimpan | domain/quota.go ErrInvalidQuota; application/quota.go |
| A6 | usecase | inti | Simpan jatah tahun berjalan; menyimpan ulang mengganti jatah lama tahun yang sama (upsert) | application/quota.go SetQuotas; postgres/quota.go saveQuota ON CONFLICT |
| A7 | usecase | inti | Setiap jatah yang baru atau berubah dicatat ke riwayat, dalam transaksi yang sama dengan penyimpanan | postgres/quota.go saveQuota (trace L3T-LOG) |
| A8 | api | inti | Endpoint membuka pengaturan jatah: daftar karyawan dengan jatah tahun ini (khusus HRD) | GET /api/v1/leave-quotas |
| A9 | api | inti | Endpoint menyimpan jatah, dengan kode galat untuk bukan HRD (403) dan jumlah salah (422) | PUT /api/v1/leave-quotas; handler.go NOT_HR, INVALID_QUOTA |
| A10 | ui | inti | Layar HRD untuk mengisi jatah tiap karyawan tahun ini | frontend/features/leave/quota-settings.tsx |
| A11 | ui | inti | HRD melihat hasil penyimpanan, dan pesan bila jumlah salah atau bukan HRD | quota-settings.tsx (role=status, role=alert) |
| A12 | ui | pendukung | Halaman mengenali peran HRD (pilihan 'Masuk sebagai', tampilan per peran) | leave-workspace.tsx, status.ts ROLE_LABEL, lib/api.ts Role |
| A13 | style | pendukung | Gaya tampilan layar jatah | leave.css .leave-quota |
| A14 | test | inti | Tes aturan HRD dan rentang jumlah, simpan ulang beserta riwayat, endpoint, dan layar | domain/quota_test.go, application/quota_test.go, postgres/quota_test.go, http/quota_test.go, quota-settings.test.tsx |

## Skenario B: L3 Lihat sisa cuti (JATAH-L3-LIHAT-SISA)

Commit `skenario-b`. 9 poin (6 inti, 3 pendukung).

| # | Layer | Jenis | Poin perubahan | Bukti di kode |
|---|---|---|---|---|
| B1 | state | inti | Rumus sisa = jatah tahun ini - cuti disetujui - cuti menunggu; tanpa jatah sisa 0 | domain/balance.go NewBalance |
| B2 | state | pendukung | Sisa tidak pernah negatif (misalnya jatah diturunkan setelah cuti disetujui) | domain/balance.go max(..., 0) |
| B3 | db | inti | Query pemakaian: jatah tahun itu dan jumlah hari disetujui/menunggu per karyawan per tahun | postgres/quota.go Usage |
| B4 | usecase | inti | Use case menghitung sisa cuti tahun berjalan untuk karyawan yang membuka halaman (hanya karyawan) | application/balance.go Balance |
| B5 | api | inti | Endpoint sisa cuti karyawan | GET /api/v1/leave-balance |
| B6 | ui | inti | Tampilan sisa cuti di halaman karyawan, termasuk keadaan jatah belum ditetapkan | frontend/features/leave/leave-balance.tsx |
| B7 | ui | pendukung | Sisa cuti dimuat saat halaman dibuka dan dihitung ulang setelah mengajukan | leave-workspace.tsx reload + getLeaveBalance |
| B8 | style | pendukung | Gaya kartu sisa cuti | leave.css .leave-balance |
| B9 | test | inti | Tes rumus (termasuk tanpa jatah), query per tahun, endpoint, dan tampilan | domain/balance_test.go, application/quota_test.go, postgres/quota_test.go, http/quota_test.go, leave-balance.test.tsx |

## Skenario C: L2 Permintaan cuti (CUTI-L2-PERMINTAAN)

Commit `skenario-c`. 10 poin (7 inti, 3 pendukung).

| # | Layer | Jenis | Poin perubahan | Bukti di kode |
|---|---|---|---|---|
| C1 | state | inti | Keputusan 'Sisa cuti cukup?': jumlah hari <= sisa lanjut ke tinjauan atasan, selain itu ditolak otomatis | domain/balance_check.go CheckBalance |
| C2 | usecase | inti | Saat pengajuan, sisa cuti dihitung untuk tahun tanggal mulai (cuti yang masih menunggu ikut dihitung) | application/service.go Submit |
| C3 | usecase | inti | Tolak otomatis: pengajuan tetap disimpan, langsung berstatus Ditolak dengan catatan 'Sisa cuti tidak cukup', tanpa peninjau | domain/balance_check.go; postgres/store.go Create |
| C4 | db | pendukung | Jejak proses: event pengajuan lalu event tolak otomatis (LV-006) tercatat di log | postgres/store.go Create, insertEvent |
| C5 | db | pendukung | Dua pengajuan bersamaan tidak boleh memakai sisa yang sama (baca sisa dan simpan dalam satu transaksi, baris karyawan dikunci) | postgres/store.go Create (FOR UPDATE) |
| C6 | api | inti | Respons pengajuan bisa berupa permintaan yang sudah Ditolak beserta catatannya | POST /api/v1/leave-requests; http/quota_test.go |
| C7 | ui | inti | Formulir menampilkan sisa cuti tahun ini sebelum karyawan mengajukan | leave-request-form.tsx remaining |
| C8 | ui | inti | Karyawan diberi tahu bila pengajuannya ditolak otomatis; pengajuan itu muncul di 'Permintaan saya' | leave-request-form.tsx autoRejected; leave-list.tsx (reviewNote) |
| C9 | test | inti | Tes keputusan cukup/tidak cukup (termasuk batas sama dengan sisa dan tanpa jatah), penyimpanan tolak otomatis, dan formulir | domain/balance_check_test.go, application/balance_check_test.go, postgres/balance_check_test.go, http/quota_test.go, leave-request-form.test.tsx |
| C10 | test | pendukung | Tes lama disesuaikan: data uji butuh jatah, karena tanpa jatah setiap pengajuan kini ditolak otomatis | service_test.go, handler_test.go (WithQuotas) |

**Total: 33 poin (25 inti, 8 pendukung).**
