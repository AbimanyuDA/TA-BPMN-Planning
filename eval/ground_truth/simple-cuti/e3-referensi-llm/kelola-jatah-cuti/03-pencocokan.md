# Pencocokan plan dengan kunci jawaban

Penilai: Claude (claude-opus-5-5), model yang sama dengan implementor; perlu dicek ulang manusia (lihat README, ancaman validitas).

Nilai: 1 = tercakup (maksud sama walau nama/file/cara beda), 0,5 = sebagian (bagian penting
terlewat), 0 = terlewat. Recall longgar menghitung 0,5; recall ketat hanya yang bernilai 1.
Precision = langkah plan yang sesuai atau wajar ÷ semua langkah. F1 = 2·P·R / (P + R).

**Total:** recall 75.8% (longgar) / 63.6% (ketat), precision 95.8%, F1 84.6% / 76.5%.

## Skenario A: L3 Tetapkan jatah tahunan (JATAH-L3-TETAPKAN)

Plan `a0de2dcc7a0243b2a8eb8926895b65e8` versi 3, 11 langkah. Recall 82.1% / 71.4%, precision 100.0%, F1 90.2% / 83.3%.

| # | Layer | Jenis | Poin kunci | Nilai | Langkah plan | Catatan |
|---|---|---|---|---|---|---|
| A1 | db | inti | Tabel jatah cuti: satu baris per karyawan per tahun, jumlah hari 0-30 | ✅ 1 | S1 | Tabel leave_allowances, UNIQUE (employee_id, year), CHECK 0-30. |
| A2 | db | inti | Tabel riwayat perubahan jatah (nilai lama, nilai baru, pelaku, waktu) | ✅ 1 | S1 | Tabel leave_allowance_history (days, changed_by, created_at). Nilai lama tidak disimpan, tetapi riwayat bisa dibaca berurutan. |
| A3 | db | inti | Peran HRD ada di data karyawan (role 'hr' diizinkan, pengguna HRD demo) | ◐ 0,5 | S4 | RoleHRD hanya di konstanta domain. Perubahan CHECK constraint employees hanya muncul sebagai risiko; checklist db.roles ditandai 'tidak berlaku' dengan alasan keliru (peran HRD belum ada). Tidak ada pengguna HRD. |
| A4 | state | inti | Hanya HRD yang boleh menetapkan jatah; selain HRD ditolak | ✅ 1 | S4, S5 | Cek actor.Role != RoleHRD -> ErrNotHRD. |
| A5 | state | inti | Jumlah jatah harus 0 sampai 30 hari; di luar itu HRD diminta memperbaiki, tidak ada yang tersimpan | ✅ 1 | S5, S8 | Cek 0-30 di service dan di form. |
| A6 | usecase | inti | Simpan jatah tahun berjalan; menyimpan ulang mengganti jatah lama tahun yang sama (upsert) | ✅ 1 | S3, S5 | Upsert ON CONFLICT (employee_id, year). Tahun dipilih HRD lewat input, padahal BPMN menyebut 'tahun ini'. |
| A7 | usecase | inti | Setiap jatah yang baru atau berubah dicatat ke riwayat, dalam transaksi yang sama dengan penyimpanan | ✅ 1 | S3 | Riwayat ditulis di transaksi yang sama (setiap simpan, bukan hanya yang berubah). |
| A8 | api | inti | Endpoint membuka pengaturan jatah: daftar karyawan dengan jatah tahun ini (khusus HRD) | ❌ 0 | – | Tidak ada endpoint untuk membaca jatah yang sudah ada; form tidak menampilkan jatah saat ini. |
| A9 | api | inti | Endpoint menyimpan jatah, dengan kode galat untuk bukan HRD (403) dan jumlah salah (422) | ◐ 0,5 | S6 | POST /api/v1/annual-quotas ada. Pemetaan galat baru ke 403/422 hanya ditulis sebagai kriteria penerimaan; tidak ada langkah yang menambahkannya ke daftar failures, sehingga sketsanya akan menjawab 500. |
| A10 | ui | inti | Layar HRD untuk mengisi jatah tiap karyawan tahun ini | ✅ 1 | S8, S9 | Form HRD (satu karyawan per simpan, bukan semua sekaligus). |
| A11 | ui | inti | HRD melihat hasil penyimpanan, dan pesan bila jumlah salah atau bukan HRD | ✅ 1 | S8, S9, S10 | Ringkasan hasil simpan dan pesan galat direncanakan dalam deskripsi; sketsa form belum memanggil API. |
| A12 | ui | pendukung | Halaman mengenali peran HRD (pilihan 'Masuk sebagai', tampilan per peran) | ✅ 1 | S9 | Workspace mengecek isHrd dan menampilkan form. |
| A13 | style | pendukung | Gaya tampilan layar jatah | ✅ 1 | S10 | Kelas .leave-allowance*. |
| A14 | test | inti | Tes aturan HRD dan rentang jumlah, simpan ulang beserta riwayat, endpoint, dan layar | ◐ 0,5 | S11 | Hanya tes service untuk peran dan rentang. Tidak ada tes simpan ulang/riwayat, endpoint, atau layar. |

## Skenario B: L3 Lihat sisa cuti (JATAH-L3-LIHAT-SISA)

Plan `40d59b935aa242239c51c62eab5e7ef2` versi 2, 7 langkah. Recall 77.8% / 66.7%, precision 85.7%, F1 81.6% / 75.0%.

| # | Layer | Jenis | Poin kunci | Nilai | Langkah plan | Catatan |
|---|---|---|---|---|---|---|
| B1 | state | inti | Rumus sisa = jatah tahun ini - cuti disetujui - cuti menunggu; tanpa jatah sisa 0 | ✅ 1 | S3 | Jatah - disetujui - menunggu, tanpa jatah 0. |
| B2 | state | pendukung | Sisa tidak pernah negatif (misalnya jatah diturunkan setelah cuti disetujui) | ✅ 1 | S2, S3 | Sisa negatif dijadikan 0. |
| B3 | db | inti | Query pemakaian: jatah tahun itu dan jumlah hari disetujui/menunggu per karyawan per tahun | ◐ 0,5 | S1 | Pemakaian per tahun tanggal mulai benar, tetapi jatah dibaca dari kolom employees.annual_leave_allowance yang tidak ada dan tidak per tahun; tidak memakai tabel dari plan A. |
| B4 | usecase | inti | Use case menghitung sisa cuti tahun berjalan untuk karyawan yang membuka halaman (hanya karyawan) | ✅ 1 | S3 | Use case tahun berjalan. Tidak membatasi ke karyawan; tahun dihitung dari CreatedAt, bukan tanggal mulai. |
| B5 | api | inti | Endpoint sisa cuti karyawan | ✅ 1 | S4 | GET /api/v1/leave-balance. |
| B6 | ui | inti | Tampilan sisa cuti di halaman karyawan, termasuk keadaan jatah belum ditetapkan | ✅ 1 | S6 | Kartu sisa cuti; tanpa jatah tampil 0. |
| B7 | ui | pendukung | Sisa cuti dimuat saat halaman dibuka dan dihitung ulang setelah mengajukan | ✅ 1 | S6 | Nilai diturunkan dari daftar permintaan sehingga ikut berubah setelah mengajukan. Sketsa menghitung di frontend dari actor.leaveQuota yang tidak ada dan tidak memakai endpoint S4/S5 (reviewer menandai medium). |
| B8 | style | pendukung | Gaya kartu sisa cuti | ❌ 0 | – | style.screen ditandai 'tidak berlaku', padahal S6 memakai kelas baru .leave-balance-count tanpa CSS. |
| B9 | test | inti | Tes rumus (termasuk tanpa jatah), query per tahun, endpoint, dan tampilan | ◐ 0,5 | S7 | Tes service untuk rumus dan tanpa jatah. Tidak ada tes query, endpoint, atau tampilan. |

## Skenario C: L2 Permintaan cuti (CUTI-L2-PERMINTAAN)

Plan `6cf7a4f0c1bb4bbbb3918798dd10f9d9` versi 2, 6 langkah. Recall 65.0% / 50.0%, precision 100.0%, F1 78.8% / 66.7%.

| # | Layer | Jenis | Poin kunci | Nilai | Langkah plan | Catatan |
|---|---|---|---|---|---|---|
| C1 | state | inti | Keputusan 'Sisa cuti cukup?': jumlah hari <= sisa lanjut ke tinjauan atasan, selain itu ditolak otomatis | ✅ 1 | S3 | req.Days > bal -> REJECTED, selain itu SUBMITTED. |
| C2 | usecase | inti | Saat pengajuan, sisa cuti dihitung untuk tahun tanggal mulai (cuti yang masih menunggu ikut dihitung) | ✅ 1 | S3 | LeaveBalance(..., start.Year()), menunggu ikut dihitung lewat plan B. |
| C3 | usecase | inti | Tolak otomatis: pengajuan tetap disimpan, langsung berstatus Ditolak dengan catatan 'Sisa cuti tidak cukup', tanpa peninjau | ✅ 1 | S1, S3 | Tetap disimpan, REJECTED, catatan 'Sisa cuti tidak cukup'. Plan menangkap CHECK constraint review_note yang akan dilanggar insert lama. |
| C4 | db | pendukung | Jejak proses: event pengajuan lalu event tolak otomatis (LV-006) tercatat di log | ◐ 0,5 | S2, S3 | Trace LV-006 didefinisikan, tetapi penolakan otomatis hanya menulis event LV-006; event pengajuan LV-001 hilang. |
| C5 | db | pendukung | Dua pengajuan bersamaan tidak boleh memakai sisa yang sama (baca sisa dan simpan dalam satu transaksi, baris karyawan dikunci) | ❌ 0 | – | Hanya asumsi 'transaksional di dalam Submit'; rancangan membaca sisa dan menyimpan dalam dua panggilan terpisah. |
| C6 | api | inti | Respons pengajuan bisa berupa permintaan yang sudah Ditolak beserta catatannya | ✅ 1 | S4 | 201 dengan status REJECTED atau SUBMITTED (handler lama sudah begitu; langkahnya verifikasi). |
| C7 | ui | inti | Formulir menampilkan sisa cuti tahun ini sebelum karyawan mengajukan | ✅ 1 | S5 | Sisa cuti tampil di dekat form, dimuat ulang setelah mengajukan. |
| C8 | ui | inti | Karyawan diberi tahu bila pengajuannya ditolak otomatis; pengajuan itu muncul di 'Permintaan saya' | ◐ 0,5 | – | Muncul di 'Permintaan saya' lewat daftar yang sudah ada (checklist ui.status). Pesan langsung setelah mengajukan tidak direncanakan; hanya muncul sebagai risiko notifikasi. |
| C9 | test | inti | Tes keputusan cukup/tidak cukup (termasuk batas sama dengan sisa dan tanpa jatah), penyimpanan tolak otomatis, dan formulir | ◐ 0,5 | S6 | Tes cabang cukup/tidak cukup, batas sama dengan sisa, dan tanpa jatah. Tidak ada tes penyimpanan atau formulir. |
| C10 | test | pendukung | Tes lama disesuaikan: data uji butuh jatah, karena tanpa jatah setiap pengajuan kini ditolak otomatis | ❌ 0 | – | Tidak disadari bahwa tes lama (TestSubmitThenApprove dan lainnya) akan gagal karena pengajuan tanpa jatah kini ditolak otomatis. |

## Recall per layer

| Layer | Poin | Tercakup | Sebagian | Terlewat | Recall longgar | Recall ketat |
|---|---|---|---|---|---|---|
| db | 6 | 2 | 3 | 1 | 58.3% | 33.3% |
| state | 5 | 5 | 0 | 0 | 100.0% | 100.0% |
| usecase | 5 | 5 | 0 | 0 | 100.0% | 100.0% |
| api | 4 | 2 | 1 | 1 | 62.5% | 50.0% |
| ui | 7 | 6 | 1 | 0 | 92.9% | 85.7% |
| style | 2 | 1 | 0 | 1 | 50.0% | 50.0% |
| test | 4 | 0 | 3 | 1 | 37.5% | 0.0% |

## Precision: penilaian langkah plan

| Plan | Langkah | Kelas | Poin kunci | Catatan |
|---|---|---|---|---|
| A | S1 | sesuai | A1, A2 |  |
| A | S2 | wajar | – | Migrasi down; implementasi juga membuatnya, tetapi tidak dijadikan poin. |
| A | S3 | sesuai | A6, A7 |  |
| A | S4 | sesuai | A3, A4, A5 |  |
| A | S5 | sesuai | A4, A5, A6 | Memanggil Store.SaveAnnualQuota, padahal S3 membuat SaveAllowance; interface Store tidak diperbarui. |
| A | S6 | sesuai | A9 |  |
| A | S7 | sesuai | A10 |  |
| A | S8 | sesuai | A10, A5, A11 |  |
| A | S9 | sesuai | A11, A12 |  |
| A | S10 | sesuai | A13 |  |
| A | S11 | sesuai | A14 | Memakai SetAnnualAllowance dan aktor e-hrd yang tidak didefinisikan di langkah lain. |
| B | S1 | sesuai | B3 | Kolom jatah yang dibaca tidak ada. |
| B | S2 | tidak_perlu | B2 | Pembungkus read-only yang dibuat untuk memenuhi checklist state.transition; logikanya sudah ada di S3. |
| B | S3 | sesuai | B1, B2, B4 |  |
| B | S4 | sesuai | B5 |  |
| B | S5 | sesuai | B6 |  |
| B | S6 | sesuai | B6, B7 | Menghitung ulang di frontend, tidak memakai endpoint. |
| B | S7 | sesuai | B9 |  |
| C | S1 | sesuai | C3, C4 |  |
| C | S2 | sesuai | C4 |  |
| C | S3 | sesuai | C1, C2, C3 | Memanggil LeaveBalance(ctx, id, year) -> int, berbeda dengan tanda tangan di plan B. |
| C | S4 | sesuai | C6 | Tidak butuh perubahan kode. |
| C | S5 | sesuai | C7 |  |
| C | S6 | sesuai | C9 |  |
