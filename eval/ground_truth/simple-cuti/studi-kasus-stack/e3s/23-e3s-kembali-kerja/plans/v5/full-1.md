# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:31 UTC

## Ringkasan

Rencana perubahan ini menambahkan penanganan alur kepulangan kerja setelah cuti disetujui melalui stack AND-OR. Untuk cuti lebih dari 5 hari, sistem menjalankan blok paralel yang mewajibkan penyerahan laporan kembali kerja oleh karyawan dan pencatatan kehadiran oleh peran baru HRD. Untuk cuti 5 hari atau kurang, sistem menjalankan blok inklusif dengan opsi konfirmasi kepulangan oleh karyawan, kehadiran oleh atasan, atau keduanya sesuai pilihan atasan saat persetujuan. Rencana mencakup migrasi database, pembaruan domain model, endpoint HTTP baru, komponen frontend, serta pengujian komprehensif di seluruh layer.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT`: New decision after an invisible AND-OR stack task (split side): when konfirmasi_karyawan goes to "Konfirmasi kembali bekerja"; when konfirmasi_atasan goes to "Konfirmasi kehadiran karyawan".
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Konfirmasi kembali bekerja", "Konfirmasi kehadiran karyawan", "Serahkan laporan kembali kerja", "Catat kehadiran kembali"). · τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT
- `ACTIVITY_ADDED:LV-036`: Added "Serahkan laporan kembali kerja" (Karyawan).
- `ACTIVITY_ADDED:LV-037`: Added "Catat kehadiran kembali" (HRD).
- `ACTIVITY_ADDED:LV-038`: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-039`: Added "Konfirmasi kehadiran karyawan" (Atasan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diinput oleh HRD dibatasi harus sama dengan atau setelah tanggal selesai cuti, atau diperbolehkan tanggal berapa saja?
- **Perlu dikonfirmasi**: Apakah konfirmasi kembali bekerja oleh karyawan memiliki batas waktu atau syarat tanggal tertentu (misalnya baru dapat diklik pada/setelah tanggal selesai cuti)?
- **Perlu dikonfirmasi**: Kapan batas waktu atau tanggal paling awal bagi atasan untuk mengonfirmasi kehadiran karyawan: apakah harus setelah end_date cuti atau bisa kapan saja setelah cuti disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S1, S9 | - | S22 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S1, S9 | - | S22 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | - | S1, S9, S10, S11 | S12, S13 | S22, S23 |
| Konfirmasi kembali bekerja · `STACK_FORMED` | S2, S3 | S1, S4, S9, S10, S11 | S12, S13, S14 | S22, S23, S24, S25, S26 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S9, S10, S11 | S12, S14, S15, S16, S21 | S23, S25, S27 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S2, S3 | S4, S6, S9, S10, S11 | S12, S14, S16, S17, S21 | S23, S25, S28 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S2, S3 | S4, S7, S9, S10, S11 | S12, S16, S18, S19, S21 | S23, S24, S25, S29 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S2, S3 | S4, S8, S9, S10, S11 | S12, S16, S19, S20, S21 | S23, S25, S30 |
| HRD · `LANE_ADDED` | S2, S3 | S9 | S12, S16 | S31 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi skema tabel untuk penanganan stack AND-OR kepulangan dan peran HRD

**CREATE** `backend/migrations/000003_add_stack_and_return_tracking.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan peran 'hrd' ke constraint tabel employees, menambahkan kolom pelacakan stack kepulangan (return_block_type, require_employee_confirmation, require_manager_confirmation, employee_confirmed_at, manager_confirmed_at, return_report, return_report_submitted_at, return_date, returned_at) serta memperluas enum status pada tabel leave_requests untuk mengakomodasi status 'WAITING_RETURN' dan status selesai 'COMPLETED'/'APPROVED'. Menambahkan pula data demo karyawan dengan peran 'hrd'.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, C8, dan C9, skema baru membutuhkan penyimpanan status intermediate penantian kepulangan kerja, pilihan cabang konfirmasi atasan/karyawan, pelaporan ringkasan kembali kerja (maks 500 karakter), pencatatan kehadiran HRD, serta peran baru HRD di tabel employees.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'WAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_block_type TEXT CHECK (return_block_type IN ('PARALLEL', 'INCLUSIVE') OR return_block_type IS NULL),
    ADD COLUMN require_employee_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_manager_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_report_submitted_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN returned_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_add_stack_and_return_tracking.up.sql dapat dieksekusi tanpa error.
- Constraint check role pada employees mengizinkan nilai 'hrd'.
- Constraint check status pada leave_requests mengizinkan 'WAITING_RETURN' dan 'COMPLETED'.
- Field return_report membatasi panjang karakter hingga maksimal 500 karakter.
- Data user demo Siti dengan role 'hrd' tersimpan di tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S3. Buat migrasi rollback untuk stack kepulangan dan peran HRD

**CREATE** `backend/migrations/000003_add_stack_and_return_tracking.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menghapus data karyawan demo HRD, menghapus kolom tambahan terkait alur pelacakan kepulangan pada leave_requests, dan mengembalikan check constraint role employees serta status leave_requests ke kondisi awal.

**Alasan:** Setiap file up migration harus memiliki down migration yang dapat membatalkan perubahan skema secara bersih.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS return_block_type,
    DROP COLUMN IF EXISTS require_employee_confirmation,
    DROP COLUMN IF EXISTS require_manager_confirmation,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_report_submitted_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS returned_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_stack_and_return_tracking.down.sql dapat dieksekusi tanpa error dan mengembalikan skema ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui SaveDecision untuk menyimpan konfigurasi cabang AND-OR stack dan status WAITING_RETURN

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Memodifikasi query UPDATE pada SaveDecision agar saat permohonan cuti disetujui, jika hari cuti > 5 maka return_block_type diset 'PARALLEL' dengan status 'WAITING_RETURN'; jika <= 5 hari maka return_block_type diset 'INCLUSIVE' beserta flag require_employee_confirmation dan require_manager_confirmation dengan status 'WAITING_RETURN'. Jika ditolak, status tetap 'REJECTED'.

**Alasan:** Cuti yang disetujui tidak langsung selesai melainkan masuk ke tahap kepulangan (WAITING_RETURN) sesuai BPMN, dan pilihan cabang inklusif atau paralel harus tersimpan secara persisten.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    return_block_type = $6, require_employee_confirmation = $7, require_manager_confirmation = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`,
    req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
    req.ReturnBlockType, req.RequireEmployeeConfirmation, req.RequireManagerConfirmation)
if err != nil {
    return fmt.Errorf("save decision: %w", err)
}
if tag.RowsAffected() == 0 {
    return domain.ErrConflict
}
```

**Kriteria penerimaan:**

- SaveDecision mengupdate status menjadi WAITING_RETURN ketika disetujui.
- SaveDecision menyimpan return_block_type serta flag konfirmasi jika INCLUSIVE.
- Mempertahankan guard status 'SUBMITTED' dan mengembalikan domain.ErrConflict jika sudah diproses sebelumnya.
- Mencatat event ke leave_events dengan trace LV-003 atau LV-004.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi scan dan query selectRequest untuk membaca kolom stack dan kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan mapping kolom baru (return_block_type, require_employee_confirmation, require_manager_confirmation, employee_confirmed_at, manager_confirmed_at, return_report, return_report_submitted_at, return_date, returned_at) pada konstanta selectRequest dan fungsi helper scan() di store.go.

**Alasan:** Semua query pembacaan permohonan cuti (seperti GetByID dan Requests) memerlukan kolom-kolom baru agar domain entity LeaveRequest dapat memvalidasi state kepulangan kerja.

```go
// selectRequest disesuaikan dengan menambahkan kolom baru:
// r.return_block_type, r.require_employee_confirmation, r.require_manager_confirmation,
// r.employee_confirmed_at, r.manager_confirmed_at, r.return_report, r.return_report_submitted_at, r.return_date, r.returned_at

func scan(row pgx.CollectableRow) (domain.LeaveRequest, error) {
	var req domain.LeaveRequest
	err := row.Scan(
		&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days,
		&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewerName, &req.ReviewNote,
		&req.CreatedAt, &req.DecidedAt,
		&req.ReturnBlockType, &req.RequireEmployeeConfirmation, &req.RequireManagerConfirmation,
		&req.EmployeeConfirmedAt, &req.ManagerConfirmedAt, &req.ReturnReport,
		&req.ReturnReportSubmittedAt, &req.ReturnDate, &req.ReturnedAt,
	)
	return req, err
}
```

**Kriteria penerimaan:**

- Fungsi scan memetakan seluruh kolom baru tanpa runtime error scan.
- Pemanggilan Store.Requests dan pembacaan request mengembalikan data field stack dan return secara akurat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)

#### S5. Tambahkan method SaveReturnReport untuk penyerahan laporan kembali kerja

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi SaveReturnReport pada Store Postgres untuk mengupdate return_report dan return_report_submitted_at. Jika seluruh cabang paralel selesai (misal returned_at sudah terisi dari HRD), status permintaan cuti diubah menjadi 'COMPLETED'. Menulis trace event LV-036 ke leave_events dalam satu transaksi.

**Alasan:** Mendukung user task LV-036 'Serahkan laporan kembali kerja' oleh Karyawan dalam blok paralel stack R1-R2.

```go
func (s Store) SaveReturnReport(ctx context.Context, reqID string, employeeID string, report string, submittedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_report_submitted_at = $3,
    status = CASE WHEN returned_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND status = 'WAITING_RETURN' AND return_report_submitted_at IS NULL`,
			reqID, report, submittedAt, employeeID)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, employeeID, trace, "REPORT_SUBMITTED", map[string]string{"report": report})
	})
}
```

**Kriteria penerimaan:**

- SaveReturnReport menolak update jika status bukan WAITING_RETURN atau laporan sudah pernah dikirim.
- SaveReturnReport mengubah status ke COMPLETED jika returned_at sudah terisi.
- Event LV-036 tercatat di leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Tambahkan method RecordReturnAttendance untuk pencatatan kehadiran kembali oleh HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi RecordReturnAttendance pada Store Postgres untuk menyimpan return_date dan returned_at oleh HRD. Jika seluruh cabang paralel selesai (misal return_report_submitted_at sudah terisi), status diubah menjadi 'COMPLETED'. Menyimpan event trace LV-037 ke tabel leave_events.

**Alasan:** Mendukung user task LV-037 'Catat kehadiran kembali' oleh HRD dalam blok paralel stack R1-R2.

```go
func (s Store) RecordReturnAttendance(ctx context.Context, reqID string, hrdID string, returnDate time.Time, now time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2, returned_at = $3,
    status = CASE WHEN return_report_submitted_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'WAITING_RETURN' AND returned_at IS NULL`,
			reqID, returnDate, now)
		if err != nil {
			return fmt.Errorf("record return attendance: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, hrdID, trace, "ATTENDANCE_RECORDED", map[string]any{"return_date": returnDate})
	})
}
```

**Kriteria penerimaan:**

- RecordReturnAttendance berhasil mencatat return_date dan returned_at.
- Mengembalikan domain.ErrConflict jika status bukan WAITING_RETURN atau kehadiran sudah dicatat.
- Mengubah status menjadi COMPLETED jika return_report_submitted_at sudah ada.
- Audit event LV-037 disimpan di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S7. Tambahkan method ConfirmEmployeeReturn untuk konfirmasi kepulangan oleh karyawan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method ConfirmEmployeeReturn pada Store Postgres untuk mengupdate employee_confirmed_at. Memeriksa sinkronisasi cabang inklusif: jika cabang konfirmasi atasan tidak diwajibkan atau sudah dikonfirmasi (manager_confirmed_at IS NOT NULL), ubah status menjadi 'COMPLETED'. Menyimpan event trace LV-038 ke leave_events.

**Alasan:** Mendukung user task LV-038 'Konfirmasi kembali bekerja' pada blok inklusif R3-R4.

```go
func (s Store) ConfirmEmployeeReturn(ctx context.Context, reqID string, employeeID string, now time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_confirmed_at = $2,
    status = CASE WHEN (require_manager_confirmation = FALSE OR manager_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'WAITING_RETURN' AND require_employee_confirmation = TRUE AND employee_confirmed_at IS NULL`,
			reqID, now, employeeID)
		if err != nil {
			return fmt.Errorf("confirm employee return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, employeeID, trace, "EMPLOYEE_CONFIRMED", nil)
	})
}
```

**Kriteria penerimaan:**

- ConfirmEmployeeReturn berhasil mencatat employee_confirmed_at.
- Mengembalikan domain.ErrConflict jika require_employee_confirmation bernilai false atau sudah pernah dikonfirmasi.
- Mengubah status menjadi COMPLETED bila cabang terpilih lainnya sudah selesai.
- Event LV-038 tersimpan di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S8. Tambahkan method SaveManagerConfirmation untuk konfirmasi kehadiran oleh atasan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveManagerConfirmation pada Store Postgres untuk mengupdate manager_confirmed_at. Memeriksa sinkronisasi cabang inklusif: jika cabang konfirmasi karyawan tidak diwajibkan atau sudah dikonfirmasi (employee_confirmed_at IS NOT NULL), ubah status menjadi 'COMPLETED'. Menyimpan event trace LV-039 ke leave_events.

**Alasan:** Mendukung user task LV-039 'Konfirmasi kehadiran karyawan' oleh Atasan pada blok inklusif R3-R4.

```go
func (s Store) SaveManagerConfirmation(ctx context.Context, reqID string, managerID string, now time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET manager_confirmed_at = $2,
    status = CASE WHEN (require_employee_confirmation = FALSE OR employee_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND reviewer_id = $3 AND status = 'WAITING_RETURN' AND require_manager_confirmation = TRUE AND manager_confirmed_at IS NULL`,
			reqID, now, managerID)
		if err != nil {
			return fmt.Errorf("save manager confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, managerID, trace, "MANAGER_CONFIRMED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveManagerConfirmation mengupdate manager_confirmed_at untuk reviewer_id yang sesuai.
- Mengembalikan domain.ErrConflict jika require_manager_confirmation bernilai false atau sudah dikonfirmasi.
- Mengubah status menjadi COMPLETED bila cabang terpilih lainnya sudah selesai.
- Event LV-039 dicatat ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S9. Perbarui model LeaveRequest, peran, status, trace, dan logika domain kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6, S7, S8

Tambahkan konstanta RoleHrd ('hrd'), StatusWaitingReturn ('WAITING_RETURN'), StatusCompleted ('COMPLETED'), TraceReturnReport ('LV-036'), TraceReturnAttendance ('LV-037'), TraceConfirmEmployee ('LV-038'), TraceConfirmManager ('LV-039'). Tambahkan konstanta tipe ReturnBlockType ('PARALLEL', 'INCLUSIVE'). Tambahkan kolom-kolom baru pada struct LeaveRequest (ReturnBlockType, RequireEmployeeConfirmation, RequireManagerConfirmation, EmployeeConfirmedAt, ManagerConfirmedAt, ReturnReport, ReturnReportSubmittedAt, ReturnDate, ReturnedAt). Tambahkan error domain baru (ErrInvalidInclusiveChoice, ErrReturnReportTooEarly, ErrReturnReportTooLong, ErrReturnReportRequired, ErrAlreadyReported, ErrAlreadyConfirmed, ErrAlreadyRecorded). Modifikasi fungsi Decide agar menerima parameter konfirmasi dan menetapkan status 'WAITING_RETURN' serta return_block_type sesuai durasi cuti (> 5 hari paralel, <= 5 hari inklusif dengan validasi minimal satu pilihan). Tambahkan domain method SubmitReturnReport, RecordReturnAttendance, ConfirmEmployeeReturn, dan ConfirmManagerReturn.

**Alasan:** Mendukung alur baru kepulangan AND-OR stack setelah persetujuan cuti (LV-003): cabang paralel untuk cuti > 5 hari dan cabang inklusif untuk cuti <= 5 hari, serta validasi hak akses dan batas waktu tiap tugas kepulangan.

```go
const (
	RoleHrd Role = "hrd"
	StatusWaitingReturn Status = "WAITING_RETURN"
	StatusCompleted     Status = "COMPLETED"
	TraceReturnReport     = "LV-036"
	TraceReturnAttendance = "LV-037"
	TraceConfirmEmployee  = "LV-038"
	TraceConfirmManager   = "LV-039"
)

type ReturnBlockType string
const (
	BlockParallel  ReturnBlockType = "PARALLEL"
	BlockInclusive ReturnBlockType = "INCLUSIVE"
)

var (
	ErrInvalidInclusiveChoice = errors.New("at least one confirmation required")
	ErrReturnReportTooEarly   = errors.New("report can only be submitted after end date")
	ErrReturnReportTooLong    = errors.New("report max 500 characters")
	ErrReturnReportRequired   = errors.New("report summary is required")
	ErrAlreadyConfirmed       = errors.New("already confirmed")
	ErrAlreadyRecorded        = errors.New("attendance already recorded")
)
```

**Kriteria penerimaan:**

- Status SUBMITTED yang disetujui berpindah ke WAITING_RETURN, bukan APPROVED langsung.
- Cuti dengan Days > 5 mendapatkan ReturnBlockType = 'PARALLEL'.
- Cuti dengan Days <= 5 mendapatkan ReturnBlockType = 'INCLUSIVE' dan menolak jika require_employee_confirmation dan require_manager_confirmation keduanya false.
- SubmitReturnReport menolak laporan yang dikirim sebelum hari setelah tanggal selesai cuti atau melebihi 500 karakter.
- ConfirmManagerReturn menolak konfirmasi jika reviewer bukan atasan yang menyetujui atau pemohon itu sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S10. Perbarui interface Store dan tambahkan method usecase kepulangan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6, S7, S8

Perbarui interface Store pada layer application dengan method-method baru: SaveReturnReport, RecordReturnAttendance, ConfirmEmployeeReturn, dan SaveManagerConfirmation. Modifikasi method Service.Review untuk menerima struct pilihan konfirmasi (ReviewInput / ApproveOptions). Perbarui Service.List agar aktor dengan RoleHrd dapat melihat semua daftar pengajuan cuti sama seperti RoleManager. Tambahkan method usecase baru pada Service: SubmitReturnReport (memeriksa aktor pemohon, memanggil domain SubmitReturnReport, menyimpan ke store dengan TraceReturnReport), RecordReturnAttendance (memeriksa aktor HRD, memvalidasi tanggal masuk kembali, menyimpan ke store dengan TraceReturnAttendance), ConfirmReturnByEmployee (memeriksa aktor pemohon, memvalidasi domain, menyimpan ke store dengan TraceConfirmEmployee), dan ConfirmReturnByManager (memeriksa aktor manajer, memvalidasi domain, menyimpan ke store dengan TraceConfirmManager).

**Alasan:** Service bertindak sebagai orkestrator usecase bisnis antara adapter HTTP dan Store database untuk seluruh aksi kepulangan baru (LV-036, LV-037, LV-038, LV-039).

```go
type ApproveOptions struct {
	ConfirmEmployee bool `json:"konfirmasi_karyawan"`
	ConfirmManager  bool `json:"konfirmasi_atasan"`
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, reqID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if err := req.CanSubmitReport(actor, s.Now(), report); err != nil { return err }
	return s.Store.SaveReturnReport(ctx, reqID, actor.ID, report, s.Now(), domain.TraceReturnReport)
}

func (s Service) RecordReturnAttendance(ctx context.Context, actorID, reqID string, returnDate time.Time) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHrd { return domain.ErrForbidden }
	return s.Store.RecordReturnAttendance(ctx, reqID, actor.ID, returnDate, s.Now(), domain.TraceReturnAttendance)
}
```

**Kriteria penerimaan:**

- Service.Review berhasil meneruskan pilihan konfirmasi ke domain Decide dan menyimpannya melalui Store.
- Service.SubmitReturnReport menolak pengajuan jika aktor bukan pemilik cuti.
- Service.RecordReturnAttendance menolak pengajuan jika aktor bukan HRD (ErrForbidden).
- Aktor HRD dapat memanggil Service.List untuk melihat seluruh daftar pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S11. Daftarkan rute HTTP baru dan mapping error untuk aksi kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui Handler.Register pada mux untuk mendaftarkan endpoint: POST /api/v1/leave-requests/{id}/return-report (submitReturnReport), POST /api/v1/leave-requests/{id}/return-attendance (recordReturnAttendance), POST /api/v1/leave-requests/{id}/confirm-return (confirmReturnEmployee), POST /api/v1/leave-requests/{id}/confirm-return-manager (confirmReturnManager). Perbarui Handler.approve agar dapat mendecode body JSON yang memuat pilihan konfirmasi (konfirmasi_karyawan, konfirmasi_atasan) dan meneruskannya ke Service.Review. Implementasikan handler masing-masing endpoint dengan validasi input payload dan header X-Actor-Id. Tambahkan mapping error domain baru pada slice failures: ErrInvalidInclusiveChoice (400 INVALID_CHOICE), ErrReturnReportTooEarly (400 REPORT_TOO_EARLY), ErrReturnReportTooLong (400 REPORT_TOO_LONG), ErrReturnReportRequired (400 REPORT_REQUIRED), ErrAlreadyConfirmed (409 ALREADY_CONFIRMED), ErrAlreadyRecorded (409 ALREADY_RECORDED).

**Alasan:** Menyediakan API HTTP REST untuk antarmuka pengguna sesuai spesifikasi BPMN dan kontrak kesalahan aplikasi.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-attendance", h.recordReturnAttendance)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmReturnEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager)
}

type ApprovePayload struct {
	KonfirmasiKaryawan bool `json:"konfirmasi_karyawan"`
	KonfirmasiAtasan   bool `json:"konfirmasi_atasan"`
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests/{id}/approve menerima body JSON opsional konfirmasi_karyawan dan konfirmasi_atasan.
- Request POST /api/v1/leave-requests/{id}/return-report memvalidasi body JSON dan mengembalikan status 200/204.
- Request POST /api/v1/leave-requests/{id}/return-attendance memvalidasi format tanggal YYYY-MM-DD dan mengembalikan 403 jika aktor bukan HRD.
- Semua error domain terkait kepulangan dipetakan ke kode HTTP dan kode problem yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S12. Perbarui type Role, model LeaveRequest, dan fungsi API client frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui union type Role menjadi 'employee' | 'manager' | 'hrd'. Perbarui interface LeaveRequest dengan field-field baru: return_block_type, require_employee_confirmation, require_manager_confirmation, employee_confirmed_at, manager_confirmed_at, return_report, return_report_submitted_at, return_date, returned_at. Perbarui fungsi approveLeaveRequest agar menerima parameter opsional options?: { konfirmasi_karyawan?: boolean; konfirmasi_atasan?: boolean }. Tambahkan fungsi API client baru: submitReturnReport(actorId: string, id: string, report: string), recordReturnAttendance(actorId: string, id: string, returnDate: string), confirmEmployeeReturn(actorId: string, id: string), dan confirmManagerReturn(actorId: string, id: string).

**Alasan:** Menyelaraskan kontrak API klien TypeScript dengan endpoint backend terbaru dan mendukung penanganan tipe peran HRD serta alur kepulangan.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface ApproveOptions {
  konfirmasi_karyawan?: boolean;
  konfirmasi_atasan?: boolean;
}

export function approveLeaveRequest(actorId: string, id: string, options?: ApproveOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(options ?? {}),
  });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/return-attendance`, actorId, { method: "POST", body: JSON.stringify({ return_date: returnDate }) });
}

export function confirmEmployeeReturn(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/confirm-return`, actorId, { method: "POST", body: "{}" });
}

export function confirmManagerReturn(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/confirm-return-manager`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan string 'hrd'.
- approveLeaveRequest dapat mengirimkan konfirmasi_karyawan dan konfirmasi_atasan dalam body JSON.
- Fungsi-fungsi baru submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, dan confirmManagerReturn berhasil memanggil path endpoint yang tepat dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S13. Tambahkan opsi pemilihan konfirmasi kepulangan pada persetujuan cuti <= 5 hari

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Menambahkan checkbox pilihan konfirmasi kepulangan ('Konfirmasi oleh karyawan' dan 'Konfirmasi oleh atasan') pada ReviewItem ketika durasi cuti permintaan <= 5 hari. Saat atasan menyetujui, pastikan minimal salah satu tercentang, lalu kirimkan payload konfirmasi_karyawan dan konfirmasi_atasan ke approveLeaveRequest.

**Alasan:** Sesuai catatan C3 dan C4, saat cuti disetujui untuk durasi <= 5 hari, atasan memilih siapa yang mengonfirmasi kepulangan: karyawan, atasan, atau keduanya (minimal satu).

```tsx
const isShortLeave = request.days <= 5;
const [confirmEmp, setConfirmEmp] = useState(true);
const [confirmMgr, setConfirmMgr] = useState(false);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "approve" && isShortLeave && !confirmEmp && !confirmMgr) {
    setError("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
    return;
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, isShortLeave ? { konfirmasi_karyawan: confirmEmp, konfirmasi_atasan: confirmMgr } : undefined)
      : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Checkbox konfirmasi karyawan dan atasan hanya tampil pada cuti <= 5 hari
- Persetujuan ditolak di form jika durasi <= 5 hari dan kedua checkbox tidak dicentang
- Memanggil approveLeaveRequest dengan objek ApproveOptions yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)

#### S14. Tampilkan progres cabang kepulangan dan detail laporan/kehadiran pada tabel cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Memperbarui LeaveList untuk menampilkan indikator kemajuan penyelesaian blok kepulangan bagi pengajuan berstatus WAITING_RETURN dan COMPLETED. Menampilkan status laporan kembali kerja (laporan terserahkan beserta ringkasannya jika ada), pencatatan kehadiran dari HRD (tanggal masuk kembali), serta status konfirmasi karyawan dan atasan.

**Alasan:** Memenuhi C4 (ui.progress), C5 (ui.status_label), dan C6 (ui.status_label) agar pengguna dan HRD dapat memantau status penyelesaian masing-masing cabang kepulangan dan data laporan/kehadiran.

```tsx
function renderReturnProgress(r: LeaveRequest) {
  if (r.return_block_type === "PARALLEL") {
    const rep = r.return_report_submitted_at ? "Laporan diserahkan" : "Menunggu laporan";
    const att = r.returned_at ? `Masuk: ${r.return_date}` : "Menunggu kehadiran HRD";
    return <span className="leave-substatus">{rep} · {att}</span>;
  }
  if (r.return_block_type === "INCLUSIVE") {
    const emp = r.require_employee_confirmation ? (r.employee_confirmed_at ? "Karyawan: OK" : "Karyawan: Menunggu") : null;
    const mgr = r.require_manager_confirmation ? (r.manager_confirmed_at ? "Atasan: OK" : "Atasan: Menunggu") : null;
    return <span className="leave-substatus">{[emp, mgr].filter(Boolean).join(" · ")}</span>;
  }
  return null;
}
```

**Kriteria penerimaan:**

- Kolom Status atau kolom tambahan menampilkan substatus kemajuan cabang kepulangan
- Menampilkan status penyerahan laporan dan tanggal kembali HRD pada cuti paralel (> 5 hari)
- Menampilkan status konfirmasi masing-masing pihak pada cuti inklusif (<= 5 hari)

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen form penyerahan laporan kembali kerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat komponen form bagi karyawan untuk menyerahkan laporan ringkasan kembali kerja pada permintaan cuti > 5 hari (status WAITING_RETURN, return_block_type PARALLEL, return_report_submitted_at null). Menyediakan input textarea dengan batasan maksimal 500 karakter dan memvalidasi bahwa laporan baru dapat dikirim mulai hari setelah tanggal selesai cuti.

**Alasan:** Sesuai aktivitas C5 'Serahkan laporan kembali kerja' (LV-036) yang mensyaratkan ringkasan maks 500 karakter dan baru dapat dikirim setelah tanggal selesai cuti.

```tsx
"use client";
import { useState, type FormEvent } from "react";
import { submitReturnReport, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: () => void;
}

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const isTooEarly = today <= request.endDate;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (isTooEarly) {
      setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti.");
      return;
    }
    setLoading(true);
    try {
      await submitReturnReport(actorId, request.id, report);
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan.");
    } finally {
      setLoading(false);
    }
  }
  return (
    <form className="leave-card leave-return-form" onSubmit={handleSubmit}>
      <h3>Serahkan Laporan Kembali Kerja</h3>
      <textarea maxLength={500} required value={report} onChange={(e) => setReport(e.target.value)} disabled={isTooEarly} placeholder="Ringkasan kegiatan cuti (maks 500 karakter)" />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={loading || isTooEarly}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menonaktifkan submit dan menampilkan pesan jika hari ini belum melewati tanggal selesai cuti
- Textarea dibatasi 500 karakter
- Memanggil submitReturnReport dan callback onSubmitted ketika pengiriman sukses

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Integrasikan seluruh panel tugas alur kepulangan dan navigasi peran HRD di workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S11, S12

Menyesuaikan logika pemilihan peran aktor agar mengenali peran 'hrd', merender LeaveReturnAttendancePanel untuk aktor HRD, menampilkan LeaveReturnReportForm dan LeaveReturnConfirmationPanel untuk karyawan, serta menampilkan ManagerReturnConfirmationPanel untuk manajer.

**Alasan:** Memenuhi integrasi UI untuk aktivitas C5, C6, C7, C8, serta penambahan lane baru HRD pada C9.

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      <div className="leave-sidebar">
        {!isHrd && !isManager && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {!isHrd && requests.filter(r => r.employeeId === actorId && r.status === "WAITING_RETURN" && r.return_block_type === "PARALLEL" && !r.return_report_submitted_at).map(r => (
          <LeaveReturnReportForm key={r.id} actorId={actorId} request={r} onSubmitted={reload} />
        ))}
        {!isHrd && <LeaveReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
        {isManager && <ManagerReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
        {isHrd && <LeaveReturnAttendancePanel actorId={actorId} requests={requests} onRecorded={reload} />}
      </div>
      <LeaveList title={isHrd ? "Semua Permintaan Cuti (HRD)" : isManager ? "Daftar Permintaan" : "Permintaan Saya"} requests={requests} showEmployee={isManager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor HRD dapat dipilih di dropdown aktor
- Panel tugas HRD muncul ketika aktor HRD dipilih
- Panel form laporan dan panel konfirmasi karyawan/atasan muncul sesuai kondisi status dan peran

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S17. Buat komponen panel pencatatan kehadiran kembali karyawan untuk peran HRD

**CREATE** `frontend/features/leave/leave-return-attendance-panel.tsx` · `LeaveReturnAttendancePanel` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat komponen antarmuka bagi HRD untuk melihat daftar permohonan cuti > 5 hari yang menunggu pencatatan kehadiran (status WAITING_RETURN, return_block_type PARALLEL, returned_at null) dan menginput tanggal masuk kembali untuk memanggil recordReturnAttendance.

**Alasan:** Sesuai aktivitas C6 'Catat kehadiran kembali' (LV-037) yang dilakukan oleh aktor dengan lane HRD.

```tsx
"use client";
import { useState } from "react";
import { recordReturnAttendance, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onRecorded: () => void;
}

export function LeaveReturnAttendancePanel({ actorId, requests, onRecorded }: Props) {
  const pending = requests.filter((r) => r.status === "WAITING_RETURN" && r.return_block_type === "PARALLEL" && !r.returned_at);
  const [dates, setDates] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function handleRecord(id: string) {
    const d = dates[id] || new Date().toISOString().slice(0, 10);
    try {
      await recordReturnAttendance(actorId, id, d);
      onRecorded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mencatat kehadiran.");
    }
  }
  return (
    <section className="leave-card leave-attendance-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? <p className="leave-muted">Tidak ada kehadiran yang perlu dicatat.</p> : (
        <ul className="leave-attendance-list">
          {pending.map((r) => (
            <li key={r.id} className="leave-attendance-item">
              <div><strong>{r.employeeName}</strong> · Cuti s/d {r.endDate}</div>
              <input type="date" value={dates[r.id] || ""} onChange={(e) => setDates({ ...dates, [r.id]: e.target.value })} required />
              <button type="button" onClick={() => handleRecord(r.id)}>Catat Masuk</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti > 5 hari yang menunggu pencatatan kehadiran HRD
- Menyediakan pemilih tanggal masuk kembali dan tombol simpan per pengajuan
- Memanggil recordReturnAttendance dengan ID permintaan dan tanggal yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Buat komponen panel konfirmasi kembali bekerja untuk pemohon cuti

**CREATE** `frontend/features/leave/leave-return-confirmation-panel.tsx` · `LeaveReturnConfirmationPanel` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat antarmuka bagi karyawan untuk mengonfirmasi bahwa ia telah kembali bekerja setelah cuti durasi <= 5 hari jika cabang konfirmasi karyawan diaktifkan oleh atasan (require_employee_confirmation = true dan employee_confirmed_at null).

**Alasan:** Sesuai aktivitas C7 'Konfirmasi kembali bekerja' (LV-038) pada alur inclusive split.

```tsx
"use client";
import { useState } from "react";
import { confirmEmployeeReturn, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onConfirmed: () => void;
}

export function LeaveReturnConfirmationPanel({ actorId, requests, onConfirmed }: Props) {
  const pending = requests.filter((r) => r.employeeId === actorId && r.status === "WAITING_RETURN" && r.require_employee_confirmation && !r.employee_confirmed_at);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm(id: string) {
    try {
      await confirmEmployeeReturn(actorId, id);
      onConfirmed();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengonfirmasi kepulangan.");
    }
  }
  if (pending.length === 0) return null;
  return (
    <section className="leave-card leave-confirm-panel">
      <h2>Konfirmasi Kembali Bekerja</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-confirm-list">
        {pending.map((r) => (
          <li key={r.id} className="leave-confirm-item">
            <span>Cuti selesai: {r.endDate}</span>
            <button type="button" onClick={() => handleConfirm(r.id)}>Saya Sudah Kembali Bekerja</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya tampil bila karyawan memiliki pengajuan cuti yang memerlukan konfirmasi kepulangan karyawan
- Memanggil confirmEmployeeReturn ketika tombol diklik dan memperbarui daftar melalui onConfirmed

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S19. Perbarui pemetaan label status permintaan cuti dengan status kepulangan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S11, S12

Menambahkan label representasi dalam bahasa Indonesia untuk status 'WAITING_RETURN' ('Menunggu Kepulangan') dan 'COMPLETED' ('Selesai') pada kamus STATUS_LABEL.

**Alasan:** Sesuai kebutuhan status_label pada C7 dan C8 agar pengguna memahami status baru pengajuan cuti yang telah disetujui namun masih dalam proses konfirmasi/laporan kepulangan.

```typescript
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  WAITING_RETURN: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri untuk WAITING_RETURN dan COMPLETED
- Menghasilkan teks 'Menunggu Kepulangan' dan 'Selesai' di tabel

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S20. Buat komponen panel konfirmasi kehadiran karyawan untuk atasan

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.tsx` · `ManagerReturnConfirmationPanel` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat antarmuka bagi atasan/manajer untuk mengonfirmasi kehadiran bawahan pada cuti <= 5 hari yang mensyaratkan konfirmasi kehadiran oleh atasan (require_manager_confirmation = true dan manager_confirmed_at null).

**Alasan:** Sesuai aktivitas C8 'Konfirmasi kehadiran karyawan' (LV-039) pada cabang atasan.

```tsx
"use client";
import { useState } from "react";
import { confirmManagerReturn, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onConfirmed: () => void;
}

export function ManagerReturnConfirmationPanel({ actorId, requests, onConfirmed }: Props) {
  const pending = requests.filter((r) => r.reviewerId === actorId && r.status === "WAITING_RETURN" && r.require_manager_confirmation && !r.manager_confirmed_at);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm(id: string) {
    try {
      await confirmManagerReturn(actorId, id);
      onConfirmed();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal konfirmasi kehadiran.");
    }
  }
  if (pending.length === 0) return null;
  return (
    <section className="leave-card leave-confirm-panel">
      <h2>Konfirmasi Kehadiran Karyawan (Atasan)</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-confirm-list">
        {pending.map((r) => (
          <li key={r.id} className="leave-confirm-item">
            <span>{r.employeeName} · Selesai cuti: {r.endDate}</span>
            <button type="button" onClick={() => handleConfirm(r.id)}>Konfirmasi Hadir</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan pengajuan yang direview oleh atasan tersebut yang menunggu konfirmasi kehadiran atasan
- Memanggil confirmManagerReturn saat tombol ditekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S21. Tambahkan aturan gaya CSS untuk form laporan, panel kehadiran HRD, dan panel konfirmasi kepulangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S14, S15, S16, S17, S18, S19, S20

Menambahkan styling untuk form laporan kembali kerja (.leave-return-form), panel pencatatan kehadiran HRD (.leave-attendance-panel, .leave-attendance-list, .leave-attendance-item), panel konfirmasi kepulangan (.leave-confirm-panel, .leave-confirm-list, .leave-confirm-item), dan indikator substatus (.leave-substatus) memanfaatkan token warna dan radius dari globals.css.

**Alasan:** Menyediakan tampilan visual yang terpadu untuk antarmuka baru C5, C6, C7, dan C8 sesuai desain sistem aplikasi.

```css
.leave-return-form, .leave-attendance-panel, .leave-confirm-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 16px;
}
.leave-return-form textarea {
  width: 100%;
  min-height: 80px;
  padding: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
}
.leave-substatus {
  display: block;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
.leave-attendance-list, .leave-confirm-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.leave-attendance-item, .leave-confirm-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Styling terpasang untuk .leave-return-form, .leave-attendance-panel, .leave-confirm-panel, dan .leave-substatus
- Form dan panel responsive dan konsisten dengan token global

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S22. Uji logika domain persetujuan cuti untuk percabangan durasi dan kombinasi gateway inklusif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14

Perbarui TestApproveRecordsTheDecision dan tambahkan pengujian untuk: (1) Cuti dengan durasi > 5 hari diarahkan ke return_block_type 'PARALLEL' dan status 'WAITING_RETURN'; (2) Cuti durasi <= 5 hari diarahkan ke return_block_type 'INCLUSIVE' dan status 'WAITING_RETURN'; (3) Cuti durasi <= 5 hari wajib memilih minimal satu opsi konfirmasi (ErrInvalidInclusiveChoice jika konfirmasi_karyawan dan konfirmasi_atasan keduanya false); (4) Pilihan kombinasi satu opsi (hanya karyawan / hanya atasan) maupun keduanya tersimpan secara tepat pada struct domain.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, gateway GW-LV-KEMBALI membagi alur persetujuan cuti berdasarkan durasi (> 5 hari paralel, <= 5 hari inklusif dengan pilihan konfirmasi kepulangan).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	opts := ApproveOptions{ConfirmEmployee: true, ConfirmManager: false}
	got, err := Decide(pending, budi, DecisionApprove, "", now, opts)
	if err != nil || got.Status != StatusWaitingReturn || got.ReturnBlockType != BlockInclusive {
		t.Fatalf("<= 5 days: got status %v block %v, err: %v", got.Status, got.ReturnBlockType, err)
	}
	if !got.RequireEmployeeConfirmation || got.RequireManagerConfirmation {
		t.Fatalf("unexpected flags: %+v", got)
	}

	_, err = Decide(pending, budi, DecisionApprove, "", now, ApproveOptions{})
	if !errors.Is(err, ErrInvalidInclusiveChoice) {
		t.Fatalf("want ErrInvalidInclusiveChoice, got %v", err)
	}

	longReq, _ := NewRequest(rina, day(10), day(15), "Libur 6 hari", now)
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", now, ApproveOptions{})
	if err != nil || gotLong.Status != StatusWaitingReturn || gotLong.ReturnBlockType != BlockParallel {
		t.Fatalf("> 5 days: got status %v block %v, err: %v", gotLong.Status, gotLong.ReturnBlockType, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi cuti <= 5 hari menghasilkan ReturnBlockType BlockInclusive dan status StatusWaitingReturn
- Pengujian memverifikasi cuti > 5 hari menghasilkan ReturnBlockType BlockParallel dan status StatusWaitingReturn
- Pengujian memastikan Decide mengembalikan ErrInvalidInclusiveChoice ketika kedua opsi konfirmasi bernilai false pada cuti <= 5 hari

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S23. Perbarui pengujian handler HTTP untuk persetujuan cuti dan tambahkan pengujian endpoint kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S21

Perbarui TestSubmitThenApprove agar request POST approve menyertakan payload konfirmasi kepulangan dan memverifikasi status 'WAITING_RETURN'. Tambahkan sub-test/pengujian baru untuk endpoint POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return-attendance, POST /api/v1/leave-requests/{id}/confirm-return, dan POST /api/v1/leave-requests/{id}/confirm-return-manager yang memverifikasi kode status HTTP dan format respons yang dikembalikan.

**Alasan:** Handler endpoint persetujuan cuti kini menerima body JSON opsi konfirmasi, dan sistem menambahkan empat endpoint baru untuk setiap user task cabang kepulangan.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"konfirmasi_karyawan": true, "konfirmasi_atasan": false}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "WAITING_RETURN" {
		t.Fatalf("approve: %d %v", code, body)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("confirm return: got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload konfirmasi_karyawan dan konfirmasi_atasan serta merespons status WAITING_RETURN
- Endpoint konfirmasi kepulangan karyawan mengembalikan HTTP 200 saat dipanggil oleh pemohon yang sah
- Endpoint laporan kembali kerja mengembalikan HTTP 400 jika teks laporan melebihi 500 karakter

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S24. Perbarui pengujian Postgres Store untuk status WAITING_RETURN dan operasi cabang kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S21

Perbarui TestCreateDecideAndTrace agar ekspektasi status pengajuan setelah persetujuan adalah StatusWaitingReturn. Tambahkan test case TestStoreConfirmEmployeeReturn untuk memverifikasi pemanggilan method store ConfirmEmployeeReturn, pencatatan event trace LV-038 ke tabel leave_events, serta pengujian bahwa jika seluruh syarat kepulangan terpenuhi status berubah menjadi COMPLETED.

**Alasan:** Memastikan integritas penyimpanan transaksi DB, constraint kolom baru, serta penulisan audit trace kepulangan ke leave_events berjalan tanpa regresi.

```go
func TestStoreConfirmEmployeeReturn(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	// req disiapkan pada status WAITING_RETURN dengan require_employee_confirmation = true
	err := store.ConfirmEmployeeReturn(ctx, reqID, "e-rina", time.Now(), domain.TraceConfirmEmployee)
	if err != nil {
		t.Fatalf("ConfirmEmployeeReturn error: %v", err)
	}
	updated, _ := store.Request(ctx, reqID)
	if updated.EmployeeConfirmedAt == nil {
		t.Fatal("expected EmployeeConfirmedAt to be set")
	}
}
```

**Kriteria penerimaan:**

- TestCreateDecideAndTrace berhasil memverifikasi transisi status ke WAITING_RETURN
- ConfirmEmployeeReturn memperbarui kolom employee_confirmed_at dan menulis event trace LV-038 ke tabel leave_events
- Permintaan yang sudah dikonfirmasi mengembalikan ErrConflict jika dicoba konfirmasi ulang

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S25. Perbarui pengujian service review dan tambahkan alur usecase penyerahan laporan serta konfirmasi kepulangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S21

Perbarui TestReviewRecordsTheBranchTask agar persetujuan menghasilkan status WAITING_RETURN dan mencatat trace LV-003. Tambahkan unit test Service: (1) TestSubmitReturnReport memverifikasi penolakan sebelum tanggal cuti selesai, pembatasan 500 karakter, dan pencatatan trace LV-036; (2) TestRecordReturnAttendance memverifikasi hanya aktor HRD yang diizinkan dan mencatat trace LV-037; (3) TestConfirmEmployeeReturn memverifikasi hanya karyawan pemohon yang dapat mengonfirmasi kepulangan dan mencatat trace LV-038; (4) TestConfirmManagerReturn memverifikasi hanya atasan peninjau yang dapat mengonfirmasi kehadiran dan mencatat trace LV-039.

**Alasan:** Setiap usecase baru pada layer aplikasi harus diuji otorisasi perannya, aturan domain bisnisnya, serta pencatatan audit log ke store.

```go
func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// reqID adalah pengajuan berstatus WAITING_RETURN dengan tanggal selesai kemarin
	err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", "Laporan selesai kegiatan.")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 1 || store.Log[len(store.Log)-1].Trace != domain.TraceReturnReport {
		t.Fatalf("expected trace %s, got %+v", domain.TraceReturnReport, store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status WAITING_RETURN setelah approval
- SubmitReturnReport menolak pengajuan laporan jika dilakukan sebelum hari setelah tanggal selesai cuti atau melebihi 500 karakter
- RecordReturnAttendance mengembalikan ErrForbidden jika aktor bukan berposisi RoleHrd
- Setiap usecase kepulangan mencatat trace audit event yang sesuai (LV-036, LV-037, LV-038, LV-039)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S26. Buat pengujian komponen UI terintegrasi untuk alur stack AND-OR kepulangan

**CREATE** `frontend/features/leave/leave-stack-flow.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14

Buat pengujian terintegrasi komponen workspace/review panel terkait stack AND-OR: (1) Uji form review menyajikan checkbox konfirmasi untuk cuti <= 5 hari dan mengirim pilihan ke API persetujuan; (2) Uji tampilan layar workspace untuk blok paralel (> 5 hari) yang menampilkan form laporan untuk karyawan dan panel kehadiran untuk HRD; (3) Uji tampilan layar workspace untuk blok inklusif (<= 5 hari) yang menampilkan panel konfirmasi karyawan dan/atau panel konfirmasi manajer sesuai konfigurasi cabang; (4) Uji data yang dikirim dan perubahan tampilan status pada tabel pengajuan (WAITING_RETURN hingga COMPLETED).

**Alasan:** Menangani checklist test.ui untuk STACK_FORMED (GW-LV-KEMBALI) guna memverifikasi seluruh komponen UI di kedua blok (paralel dan inklusif) berinteraksi dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReviewPanel } from "./leave-review-panel";

afterEach(() => vi.restoreAllMocks());

describe("AND-OR Stack UI Flow", () => {
  const shortReq: api.LeaveRequest = {
    id: "r-short", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19",
    days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10"
  };

  it("renders confirmation checkboxes for short leaves and sends selected choices on approval", async () => {
    const approveSpy = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...shortReq, status: "WAITING_RETURN" });
    render(<LeaveReviewPanel actorId="e-budi" requests={[shortReq]} onDecided={vi.fn()} />);

    const empCheckbox = screen.getByLabelText(/Konfirmasi oleh karyawan/i);
    expect(empCheckbox).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approveSpy).toHaveBeenCalledWith("e-budi", "r-short", expect.objectContaining({ konfirmasi_karyawan: true }));
  });
});
```

**Kriteria penerimaan:**

- Komponen review panel menampilkan opsi konfirmasi kepulangan jika durasi cuti <= 5 hari
- Pengujian memverifikasi payload pilihan konfirmasi terkirim ke fungsi approveLeaveRequest
- Pengujian memvalidasi visualisasi substatus dan panel yang muncul di layar sesuai blok stack yang aktif

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S27. Buat pengujian komponen UI LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S21

Implementasikan test untuk LeaveReturnReportForm dengan RTL dan Vitest: (1) Form merender textarea dan tombol submit; (2) Tombol kirim dinonaktifkan atau memunculkan error validasi jika tanggal hari ini belum melewati tanggal selesai cuti; (3) Memverifikasi pemanggilan fungsi API submitReturnReport dengan argumen yang benar ketika form disubmit; (4) Menampilkan pesan galat jika API mengembalikan kegagalan.

**Alasan:** Memastikan komponen form laporan kembali kerja milik Karyawan berfungsi sesuai batasan bisnis (maksimal 500 karakter, hanya setelah tanggal cuti selesai).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  const pastReq: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-01-01", endDate: "2026-01-05",
    days: 6, reason: "Liburan", status: "WAITING_RETURN", createdAt: "2026-01-01",
    return_block_type: "PARALLEL", require_employee_confirmation: false, require_manager_confirmation: false
  };

  it("submits the report summary when valid", async () => {
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue();
    const onSubmitted = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={pastReq} onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByPlaceholderText(/Ringkasan kegiatan cuti/), "Semua tugas telah diselesaikan.");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Laporan" }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Semua tugas telah diselesaikan.");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender form penyerahan laporan untuk pengajuan yang sesuai
- Pengiriman form berhasil memanggil API submitReturnReport dan memicu callback onSubmitted
- Validasi tanggal tampil jika pengiriman dicoba sebelum hari setelah tanggal selesai cuti

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S28. Buat pengujian komponen UI LeaveReturnAttendancePanel untuk peran HRD

**CREATE** `frontend/features/leave/leave-return-attendance-panel.test.tsx` · `LeaveReturnAttendancePanelTest` · disimpulkan · 100%

Bergantung pada: S21

Implementasikan test untuk LeaveReturnAttendancePanel menggunakan Vitest: (1) Menampilkan daftar karyawan yang menunggu pencatatan kehadiran (status WAITING_RETURN, return_block_type PARALLEL, returned_at null); (2) Memverifikasi input tanggal masuk kembali dan interaksi klik tombol 'Catat Masuk' memanggil recordReturnAttendance dengan parameter yang benar; (3) Memverifikasi pemanggilan callback onRecorded.

**Alasan:** Memastikan panel pencatatan kehadiran kembali untuk peran HRD dapat memfilter data dengan benar dan mengirim input tanggal kehadiran ke API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnAttendancePanel } from "./leave-return-attendance-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnAttendancePanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-01-01", endDate: "2026-01-07",
    days: 7, reason: "Cuti", status: "WAITING_RETURN", createdAt: "2026-01-01",
    return_block_type: "PARALLEL", require_employee_confirmation: false, require_manager_confirmation: false
  };

  it("records attendance on button click", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue();
    const onRecorded = vi.fn();
    render(<LeaveReturnAttendancePanel actorId="e-siti" requests={[req]} onRecorded={onRecorded} />);

    await userEvent.click(screen.getByRole("button", { name: "Catat Masuk" }));
    expect(recordSpy).toHaveBeenCalledWith("e-siti", "r1", expect.any(String));
    expect(onRecorded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan baris pengajuan cuti yang memerlukan pencatatan kehadiran HRD
- Klik tombol 'Catat Masuk' memanggil recordReturnAttendance dengan ID dan tanggal yang dipilih
- Callback onRecorded dipanggil setelah API sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S29. Buat pengujian komponen UI LeaveReturnConfirmationPanel

**CREATE** `frontend/features/leave/leave-return-confirmation-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S21

Implementasikan test untuk LeaveReturnConfirmationPanel: (1) Memverifikasi panel hanya menampilkan permohonan milik aktor yang bersangkutan yang membutuhkan konfirmasi (require_employee_confirmation = true dan belum dikonfirmasi); (2) Memverifikasi penekanan tombol konfirmasi memanggil confirmEmployeeReturn; (3) Memverifikasi callback onConfirmed dipanggil setelah aksi berhasil.

**Alasan:** Memastikan interaksi konfirmasi kembali bekerja oleh karyawan bekerja sebagaimana mestinya pada alur inklusif.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnConfirmationPanel } from "./leave-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnConfirmationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-01-01", endDate: "2026-01-03",
    days: 3, reason: "Cuti", status: "WAITING_RETURN", createdAt: "2026-01-01",
    return_block_type: "INCLUSIVE", require_employee_confirmation: true, require_manager_confirmation: false
  };

  it("confirms return when button is clicked", async () => {
    const confirmSpy = vi.spyOn(api, "confirmEmployeeReturn").mockResolvedValue();
    const onConfirmed = vi.fn();
    render(<LeaveReturnConfirmationPanel actorId="e-rina" requests={[req]} onConfirmed={onConfirmed} />);

    await userEvent.click(screen.getByRole("button", { name: "Saya Sudah Kembali Bekerja" }));
    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender daftar cuti yang membutuhkan konfirmasi karyawan
- Pemanggilan API confirmEmployeeReturn dieksekusi saat tombol diklik
- Komponen merender null jika tidak ada pengajuan yang membutuhkan konfirmasi aktor

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S30. Buat pengujian komponen UI ManagerReturnConfirmationPanel

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.test.tsx` · `ManagerReturnConfirmationPanelTest` · disimpulkan · 100%

Bergantung pada: S21

Implementasikan test untuk ManagerReturnConfirmationPanel: (1) Memverifikasi panel hanya menampilkan permohonan yang ditinjau oleh manajer yang membutuhkan konfirmasi (require_manager_confirmation = true dan belum dikonfirmasi); (2) Memverifikasi tombol 'Konfirmasi Hadir' memanggil API confirmManagerReturn; (3) Memverifikasi pemanggilan callback onConfirmed.

**Alasan:** Memastikan panel konfirmasi kehadiran oleh atasan menampilkan data bawahan dan memanggil endpoint yang tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ManagerReturnConfirmationPanel } from "./manager-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

describe("ManagerReturnConfirmationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina", reviewerId: "e-budi", startDate: "2026-01-01", endDate: "2026-01-03",
    days: 3, reason: "Cuti", status: "WAITING_RETURN", createdAt: "2026-01-01",
    return_block_type: "INCLUSIVE", require_employee_confirmation: false, require_manager_confirmation: true
  };

  it("calls confirmManagerReturn when clicked", async () => {
    const confirmSpy = vi.spyOn(api, "confirmManagerReturn").mockResolvedValue();
    const onConfirmed = vi.fn();
    render(<ManagerReturnConfirmationPanel actorId="e-budi" requests={[req]} onConfirmed={onConfirmed} />);

    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Hadir" }));
    expect(confirmSpy).toHaveBeenCalledWith("e-budi", "r1");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender data pengajuan cuti yang memerlukan verifikasi kehadiran dari atasan
- Aksi klik tombol memicu pemanggilan confirmManagerReturn dengan ID aktor manajer dan ID cuti
- Callback onConfirmed dijalankan setelah pemanggilan sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S31. Buat pengujian autorisasi peran HRD pada endpoint HTTP

**CREATE** `backend/internal/leave/adapter/http/authz_test.go` · disimpulkan · 100%

Bergantung pada: S16

Implementasikan test autorisasi untuk peran HRD (e-siti) pada endpoint HTTP: (1) Memverifikasi aktor HRD dapat memanggil GET /api/v1/leave-requests dan melihat seluruh data permohonan sama seperti manajer; (2) Memverifikasi HRD diizinkan memanggil POST /api/v1/leave-requests/{id}/return-attendance; (3) Memverifikasi HRD dilarang (HTTP 403 Forbidden) saat mencoba memanggil endpoint persetujuan/penolakan cuti atau pengajuan cuti.

**Alasan:** Sesuai perubahan C9 (LANE_ADDED 'HRD'), peran baru harus memiliki pengujian autorisasi yang memverifikasi izin atas tugasnya serta pembatasan dari tugas peran lain.

```go
package http_test

import (
	"net/http"
	"testing"
	"github.com/simple-cuti/backend/internal/leave/domain"
	"github.com/simple-cuti/backend/internal/leave/leavetest"
)

func TestHRDAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHrd}
	h := server(store)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/return-attendance", "e-siti", `{"return_date":"2026-11-20"}`)
	if code == http.StatusForbidden {
		t.Fatalf("HRD should be allowed to record return attendance, got 403")
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/return-attendance", "e-rina", `{"return_date":"2026-11-20"}`)
	if code != http.StatusForbidden {
		t.Fatalf("Employee should get 403 on return-attendance, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aktor HRD dapat mengakses endpoint GET /api/v1/leave-requests dan melihat semua cuti
- Aktor HRD diizinkan mengakses POST /api/v1/leave-requests/{id}/return-attendance
- Aktor non-HRD (misal karyawan biasa) menerima status HTTP 403 Forbidden pada endpoint return-attendance

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Lebih dari 5 hari?' (Ya vs Tidak) adalah XOR gateway otomatis yang dihitung oleh sistem berdasarkan rentang hari cuti yang sudah tersimpan, bukan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Keputusan yang dikirim oleh pengguna pada API review tetap 'approve' atau 'reject'; cabang 'Tidak' merupakan percabangan sistem internal setelah 'Catat cuti disetujui' berdasarkan nilai lama_cuti.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S22)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S1, S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Ya' pada gateway 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti (> 5 hari), bukan merupakan pilihan manual oleh pengguna di antarmuka UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Cabang 'Ya' ditentukan secara internal oleh sistem berdasarkan durasi cuti terhitung, sehingga tidak memerlukan penambahan parameter input keputusan baru pada payload API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S22)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S13)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S11)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S22, S23)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_all`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.guard`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.complete_each`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.parallel`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.progress`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.after_block`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.client`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.branches`: ditangani (S22, S23, S25)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.ui`: ditangani (S26)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_chosen`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.choose`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.choice`: ditangani (S11, S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.choice`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.combinations`: ditangani (S22)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.which_block`: ditangani (S1, S2, S4, S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.blocks`: ditangani (S22, S26)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.existing`: ditangani (S23, S24, S25)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S5, S9)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S2, S3, S4, S5)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S23, S25, S27)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S6, S9)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S2, S3, S4, S6)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S23, S25, S28)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S28)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S7, S9)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S2, S3, S4, S7)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S19)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S23, S24, S25, S29)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S16, S20)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S2, S3, S4, S8)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S19)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S23, S25, S30)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S30)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2, S3)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S16)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S31)

## Asumsi

- Perhitungan lama_cuti tetap menggunakan selisih hari inklusif (kedua ujung dihitung) sesuai data field days pada LeaveRequest.
- Evaluasi 'lama_cuti > 5' dihitung dari atribut req.Days yang telah divalidasi dan disimpan saat pengajuan cuti dibuat.
- Pilihan konfirmasi kepulangan hanya relevan dan diminta ketika cuti yang disetujui berdurasi 5 hari atau kurang (lama_cuti <= 5).
- Diasumsikan bahwa penentuan durasi cuti > 5 hari dihitung berdasarkan selisih tanggal inklusif (kedua ujung dihitung) sesuai data days pada LeaveRequest.
- Cuti dianggap > 5 hari saat memasuki cabang paralel di mana tugas LV-036 diwajibkan.
- Form penyerahan laporan kembali kerja hanya dapat diisi dan dikirim mulai hari setelah tanggal selesai cuti (endDate + 1 hari).
- Peran pengguna baru 'hrd' ditambahkan ke dalam database tabel employees sebagai bagian dari dukungan penambahan lane HRD.
- Tugas 'Catat kehadiran kembali' hanya berlaku untuk pengajuan cuti yang disetujui dengan lama_cuti > 5 hari, berjalan secara paralel bersamaan dengan penyerahan laporan kembali kerja.
- Konfirmasi kembali bekerja hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti setelah status cuti disetujui dan cabang konfirmasi karyawan dipilih oleh atasan.
- Data pemilihan konfirmasi kepulangan disimpan bersama entitas permintaan cuti di basis data.
- Aktor dengan peran Atasan (manager) yang menyetujui atau atasan dari pemohon berhak mengonfirmasi kehadiran karyawan pada cuti 5 hari atau kurang jika cabang konfirmasi_atasan dipilih.
- Peran pengguna disimpan dalam tabel employees dengan kolom role bertipe string/enum, sesuai dengan skema migrasi awal.

## Risiko

- Jika atasan menyetujui permohonan cuti <= 5 hari tetapi tidak memilih minimal satu dari opsi konfirmasi (karyawan atau atasan), apakah sistem harus menolak keputusan di tingkat database constraint atau usecase validasi?
- Apakah status akhir setelah semua langkah kepulangan selesai dinamakan 'COMPLETED' atau tetap 'APPROVED'? Skema mengasumsikan 'WAITING_RETURN' selama proses kepulangan dan 'COMPLETED' setelah sinkronisasi selesai.
- Bagaimana aturan penanganan batas waktu jika karyawan tidak pernah menyerahkan laporan kembali kerja atau HRD terlambat mencatat kehadiran kembali setelah cuti berakhir? Perlu konfirmasi apakah diperlukan eskalasi atau auto-complete pada BPMN.
- Perlu dipastikan apakah karyawan yang sedang mengambil cuti dapat mengakses form penyerahan laporan jika mereka login sebelum tanggal cuti berakhir (UI saat ini mendisabel submit hingga hari setelah endDate sesuai catatan BPMN).
- BPMN menyebutkan pemilihan konfirmasi oleh atasan paling sedikit satu, perlu konsistensi antara validasi UI frontend dengan error domain dari backend.
- Apakah ada batas toleransi hari keterlambatan bagi karyawan dalam menyerahkan laporan kembali kerja sebelum permohonan ditutup otomatis?
- Apakah atasan yang berbeda dengan atasan awal yang menyetujui cuti diizinkan melakukan konfirmasi kehadiran karyawan jika atasan awal berhalangan?
- Pengujian unit frontend mengasumsikan waktu lokal yang konsisten saat memvalidasi perbandingan tanggal (isTooEarly), sehingga tes perlu memastikan mock waktu atau format tanggal berbasis YYYY-MM-DD standar UTC.
- Penentuan kondisi 'mulai hari setelah tanggal selesai cuti' untuk penyerahan laporan bergantung pada zona waktu server dan tanggal lokal karyawan, yang perlu dipastikan konsisten antara validasi domain backend dan form frontend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnReport`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::RecordReturnAttendance`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::ConfirmEmployeeReturn`)
- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveManagerConfirmation`)
- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 249909 tokens · 254 s
