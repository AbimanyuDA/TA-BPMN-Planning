# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:44 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur konfirmasi dan pelaporan kepulangan kerja setelah cuti disetujui, mencakup stack percabangan paralel (>5 hari) dan inklusif (<=5 hari), serta pengenalan peran HRD. Langkah-langkah mencakup penambahan migrasi database baru, modifikasi domain model dan use case, penambahan 4 HTTP endpoint baru beserta komponen UI untuk pelaporan dan konfirmasi kepulangan.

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

- **Perlu dikonfirmasi**: Bagaimana bentuk representasi data status tugas untuk setiap cabang konfirmasi kembali bekerja dalam siklus hidup permintaan cuti setelah disetujui?
- **Perlu dikonfirmasi**: Apakah penyerahan laporan kembali kerja harus mengubah status permohonan ke status khusus (misal: 'REPORT_SUBMITTED') sebelum kedua cabang paralel pada [R2] selesai, atau tetap 'APPROVED' dengan pencatatan event tersendiri di leave_events?
- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD harus sama persis atau setelah tanggal selesai cuti, atau diperbolehkan tanggal berapa saja?
- **Perlu dikonfirmasi**: Apakah karyawan dapat melakukan konfirmasi kembali bekerja sebelum tanggal selesai cuti terlewati, atau hanya bisa dilakukan pada/setelah tanggal selesai cuti?
- **Perlu dikonfirmasi**: Apakah atasan yang mengonfirmasi kehadiran harus merupakan atasan yang sama yang menyetujui pengajuan cuti, atau boleh manajer mana pun dalam sistem?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S9, S10, S11 | S12 | S22 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S1, S9, S10, S11 | S12 | S22, S23 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | - | S1, S9, S10, S11 | S12, S13 | S22 |
| Konfirmasi kembali bekerja · `STACK_FORMED` | S2, S3 | S1, S4, S5, S6, S7, S8, S9, S10, S11 | S12, S13, S14, S15 | S22, S23, S24, S25 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S2, S3 | S4, S8, S9, S10, S11 | S12, S14, S15, S16, S17, S21 | S23, S24, S26, S27 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S2, S3 | S5, S8, S9, S10, S11 | S12, S15, S16, S18, S21 | S23, S24, S28 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S2, S3 | S6, S8, S9, S10, S11 | S12, S15, S16, S19, S21 | S23, S24, S29 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S2, S3 | S7, S8, S9, S10, S11 | S12, S15, S16, S20, S21 | S23, S24, S30 |
| HRD · `LANE_ADDED` | S2, S3 | S10 | S12, S15 | S25 |

## Langkah per lapisan

### Database

#### S2. Migrasikan skema database untuk mendukung alur kepulangan kerja dan peran HRD

**CREATE** `backend/migrations/000003_and_or_stack_return_flow.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Buat migrasi 000003_and_or_stack_return_flow.up.sql untuk:
1. Memperbarui check constraint tabel employees agar mengizinkan peran 'hrd'.
2. Menambahkan nilai status baru pada tabel leave_requests ('AWAITING_RETURN', 'COMPLETED') selain 'SUBMITTED', 'APPROVED', 'REJECTED'.
3. Menambahkan kolom pelacakan stack AND-OR pada leave_requests: return_flow (VARCHAR CHECK IN ('PARALLEL', 'INCLUSIVE')), req_emp_confirmation BOOLEAN DEFAULT FALSE, req_mgr_confirmation BOOLEAN DEFAULT FALSE.
4. Menambahkan kolom data penyerahan laporan kembali kerja (return_report VARCHAR(500), return_reported_at TIMESTAMPTZ) untuk aktivitas LV-036.
5. Menambahkan kolom pencatatan kehadiran HRD (return_date DATE, return_recorded_at TIMESTAMPTZ, return_recorded_by TEXT REFERENCES employees(id)) untuk LV-037.
6. Menambahkan kolom konfirmasi kembali bekerja oleh karyawan (emp_confirmed_at TIMESTAMPTZ) untuk LV-038.
7. Menambahkan kolom konfirmasi kehadiran oleh atasan (mgr_confirmed_at TIMESTAMPTZ) untuk LV-039.
8. Menambahkan data pengguna demo peran HRD.

**Alasan:** Sesuai keputusan analis dan catatan BPMN, cuti yang disetujui (>5 hari maupun <=5 hari) memerlukan proses kepulangan kerja sebelum selesai. Kolom-kolom ini diperlukan untuk menyimpan state percabangan, konfirmasi, laporan, tanggal masuk kembali, serta otorisasi HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_flow TEXT CHECK (return_flow IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN req_emp_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_mgr_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN return_recorded_at TIMESTAMPTZ,
    ADD COLUMN return_recorded_by TEXT REFERENCES employees (id),
    ADD COLUMN emp_confirmed_at TIMESTAMPTZ,
    ADD COLUMN mgr_confirmed_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error terhadap skema database yang ada.
- Constraint status pada leave_requests menerima 'AWAITING_RETURN' dan 'COMPLETED'.
- Constraint role pada employees menerima 'hrd'.
- Kolom-kolom baru pada leave_requests tersedia dan memiliki batasan yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S3. Buat skrip rollback migrasi 000003

**CREATE** `backend/migrations/000003_and_or_stack_return_flow.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menghapus data demo HRD, menghapus kolom baru dari leave_requests, dan mengembalikan check constraint tabel leave_requests dan employees ke kondisi sebelum migrasi.

**Alasan:** Setiap file migrasi PostgreSQL up harus memiliki pasangan down yang simetris dan dapat di-rollback.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS mgr_confirmed_at,
    DROP COLUMN IF EXISTS emp_confirmed_at,
    DROP COLUMN IF EXISTS return_recorded_by,
    DROP COLUMN IF EXISTS return_recorded_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS req_mgr_confirmation,
    DROP COLUMN IF EXISTS req_emp_confirmation,
    DROP COLUMN IF EXISTS return_flow;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check
    CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan dan mengembalikan struktur database ke versi 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui SaveDecision untuk menginisialisasi alur kepulangan cuti yang disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Perbarui metode `SaveDecision` di `store.go` agar ketika status bernilai 'APPROVED', method mengevaluasi lama hari cuti: jika days > 5, maka return_flow diset ke 'PARALLEL' dan status menunggu menjadi 'AWAITING_RETURN'; jika days <= 5, return_flow diset ke 'INCLUSIVE' beserta konfigurasi cabang (req_emp_confirmation dan req_mgr_confirmation) yang dipilih atasan. Status permintaan menjadi 'AWAITING_RETURN'. Jika ditolak, status tetap 'REJECTED'.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, cuti yang disetujui tidak langsung selesai melainkan masuk ke alur kepulangan kerja (AND-OR stack). Guard status 'SUBMITTED' tetap dipertahankan untuk mencegah double decision.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    return_flow = $6, req_emp_confirmation = $7, req_mgr_confirmation = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReturnFlow, req.ReqEmpConfirmation, req.ReqMgrConfirmation)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Menyimpan status 'AWAITING_RETURN', return_flow ('PARALLEL' atau 'INCLUSIVE'), dan pilihan konfirmasi saat cuti disetujui.
- Mengembalikan domain.ErrConflict jika permintaan cuti tidak lagi berstatus 'SUBMITTED'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveReturnReport untuk mencatat penyerahan laporan kembali kerja

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method `SaveReturnReport(ctx context.Context, id string, actorID string, report string, reportedAt time.Time, trace string) error` pada `Store`.
Method mengeksekusi UPDATE pada `leave_requests` untuk mengisi `return_report` dan `return_reported_at` di mana id sesuai, status = 'AWAITING_RETURN', return_flow = 'PARALLEL', dan return_reported_at IS NULL. Jika cabang parallel lainnya (return_recorded_at) sudah terisi, perbarui status menjadi 'COMPLETED'. Catat event ke `leave_events` dengan trace LV-036 dalam satu transaksi.

**Alasan:** Aktivitas LV-036 (Serahkan laporan kembali kerja) dilakukan karyawan pada blok paralel. Sinkronisasi cabang paralel (join [R2]) mengharuskan pengecekan apakah kedua cabang selesai untuk mengubah status ke tahap akhir.

```go
func (s Store) SaveReturnReport(ctx context.Context, id, actorID, report string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3,
    status = CASE WHEN return_recorded_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_flow = 'PARALLEL' AND return_reported_at IS NULL`,
			id, report, at)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "RETURN_REPORT_SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom return_report dan return_reported_at terisi dengan benar.
- Mengubah status menjadi 'COMPLETED' jika return_recorded_at sudah diisi oleh HRD.
- Event LV-036 tercatat pada leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasikan SaveReturnAttendance untuk mencatat kehadiran kembali oleh HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method `SaveReturnAttendance(ctx context.Context, id string, hrdID string, returnDate time.Time, at time.Time, trace string) error` pada `Store`.
Method mengeksekusi UPDATE pada `leave_requests` untuk mengisi `return_date`, `return_recorded_at`, dan `return_recorded_by` di mana id sesuai, status = 'AWAITING_RETURN', return_flow = 'PARALLEL', dan return_recorded_at IS NULL. Jika cabang laporan (return_reported_at) sudah terisi, perbarui status menjadi 'COMPLETED'. Catat event ke `leave_events` dengan trace LV-037 dalam satu transaksi.

**Alasan:** Aktivitas LV-037 (Catat kehadiran kembali) dilakukan HRD pada blok paralel. Mengimplementasikan sinkronisasi cabang paralel join [R2].

```go
func (s Store) SaveReturnAttendance(ctx context.Context, id, hrdID string, returnDate, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2, return_recorded_at = $3, return_recorded_by = $4,
    status = CASE WHEN return_reported_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_flow = 'PARALLEL' AND return_recorded_at IS NULL`,
			id, returnDate, at, hrdID)
		if err != nil {
			return fmt.Errorf("save return attendance: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "RETURN_ATTENDANCE_RECORDED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom return_date, return_recorded_at, dan return_recorded_by tersimpan.
- Status berubah menjadi 'COMPLETED' jika return_reported_at sudah terisi.
- Event LV-037 tercatat pada leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Implementasikan SaveEmployeeConfirmation untuk konfirmasi kepulangan oleh karyawan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method `SaveEmployeeConfirmation(ctx context.Context, id string, employeeID string, at time.Time, trace string) error` pada `Store`.
Method mengeksekusi UPDATE pada `leave_requests` untuk mengisi `emp_confirmed_at = at` pada record dengan id sesuai, status = 'AWAITING_RETURN', return_flow = 'INCLUSIVE', req_emp_confirmation = TRUE, dan emp_confirmed_at IS NULL. Apabila seluruh cabang inklusif yang disyaratkan telah terpenuhi (yakni jika req_mgr_confirmation = FALSE atau mgr_confirmed_at IS NOT NULL), perbarui status menjadi 'COMPLETED'. Simpan event ke `leave_events` dengan trace LV-038 dalam transaksi yang sama.

**Alasan:** Aktivitas LV-038 (Konfirmasi kembali bekerja) dijalankan karyawan pada blok inklusif. Sinkronisasi join inclusive [R4] memastikan permintaan selesai hanya setelah semua cabang yang dipilih terpenuhi.

```go
func (s Store) SaveEmployeeConfirmation(ctx context.Context, id, employeeID string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emp_confirmed_at = $2,
    status = CASE WHEN (NOT req_mgr_confirmation OR mgr_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_RETURN' AND return_flow = 'INCLUSIVE' AND req_emp_confirmation = TRUE AND emp_confirmed_at IS NULL`,
			id, at, employeeID)
		if err != nil {
			return fmt.Errorf("save employee confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, "EMPLOYEE_CONFIRMED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom emp_confirmed_at berhasil diperbarui.
- Status berubah menjadi 'COMPLETED' jika atasan tidak disyaratkan atau atasan sudah mengonfirmasi.
- Mengembalikan domain.ErrConflict jika sudah pernah dikonfirmasi atau status tidak valid.
- Event LV-038 dicatat ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S7. Implementasikan SaveManagerConfirmation untuk konfirmasi kehadiran oleh atasan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method `SaveManagerConfirmation(ctx context.Context, id string, managerID string, at time.Time, trace string) error` pada `Store`.
Method mengeksekusi UPDATE pada `leave_requests` untuk mengisi `mgr_confirmed_at = at` pada record dengan id sesuai, status = 'AWAITING_RETURN', return_flow = 'INCLUSIVE', req_mgr_confirmation = TRUE, dan mgr_confirmed_at IS NULL. Apabila seluruh cabang inklusif yang disyaratkan telah terpenuhi (yakni jika req_emp_confirmation = FALSE atau emp_confirmed_at IS NOT NULL), perbarui status menjadi 'COMPLETED'. Simpan event ke `leave_events` dengan trace LV-039 dalam transaksi yang sama.

**Alasan:** Aktivitas LV-039 (Konfirmasi kehadiran karyawan) dijalankan atasan pada blok inklusif. Sinkronisasi join inclusive [R4] memastikan permintaan selesai hanya setelah semua cabang yang dipilih terpenuhi.

```go
func (s Store) SaveManagerConfirmation(ctx context.Context, id, managerID string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET mgr_confirmed_at = $2,
    status = CASE WHEN (NOT req_emp_confirmation OR emp_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_flow = 'INCLUSIVE' AND req_mgr_confirmation = TRUE AND mgr_confirmed_at IS NULL`,
			id, at)
		if err != nil {
			return fmt.Errorf("save manager confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, managerID, trace, "MANAGER_CONFIRMED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom mgr_confirmed_at berhasil diperbarui.
- Status berubah menjadi 'COMPLETED' jika karyawan tidak disyaratkan atau karyawan sudah mengonfirmasi.
- Mengembalikan domain.ErrConflict jika sudah pernah dikonfirmasi atau status tidak valid.
- Event LV-039 dicatat ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S8. Perbarui fungsi scan dan query pembacaan permintaan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Perbarui `selectRequest` dan fungsi `scan` di `store.go` untuk membaca kolom-kolom baru: `return_flow`, `req_emp_confirmation`, `req_mgr_confirmation`, `return_report`, `return_reported_at`, `return_date`, `return_recorded_at`, `return_recorded_by`, `emp_confirmed_at`, `mgr_confirmed_at` ke dalam domain model LeaveRequest.

**Alasan:** Data kepulangan kerja dan status alur stack AND-OR harus dapat dibaca kembali oleh query `Requests` dan `RequestByID` agar UI dan use case dapat menampilkan data terkini.

```go
// Perbarui konstanta selectRequest dan fungsi scan(row pgx.CollectableRow)
// untuk membaca kolom baru:
err := row.Scan(
	&r.ID, &r.EmployeeID, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
	&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
	&r.ReturnFlow, &r.ReqEmpConfirmation, &r.ReqMgrConfirmation,
	&r.ReturnReport, &r.ReturnReportedAt, &r.ReturnDate,
	&r.ReturnRecordedAt, &r.ReturnRecordedBy,
	&r.EmpConfirmedAt, &mgrConfirmedAt,
)
```

**Kriteria penerimaan:**

- Store.Requests dan Store.RequestByID memuat seluruh nilai kolom kepulangan kerja tanpa error scanning NULL.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)

#### S9. Perbarui domain model, aturan validasi kepulangan cuti, dan evaluasi percabangan gateway

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6, S7, S8

Perbarui `leave_request.go` untuk mengimplementasikan aturan bisnis baru:
1. Tambahkan konstanta peran `RoleHRD Role = "hrd"`.
2. Tambahkan status baru `StatusAwaitingReturn Status = "AWAITING_RETURN"` dan `StatusCompleted Status = "COMPLETED"`.
3. Tambahkan konstanta trace elemen BPMN: `TraceReturnReport = "LV-036"`, `TraceReturnAttendance = "LV-037"`, `TraceConfirmReturn = "LV-038"`, `TraceConfirmManager = "LV-039"`.
4. Tambahkan field baru pada struct `LeaveRequest` sesuai migrasi database: `ReturnFlow string`, `ReqEmpConfirmation bool`, `ReqMgrConfirmation bool`, `ReturnReport *string`, `ReturnReportedAt *time.Time`, `ReturnDate *time.Time`, `ReturnRecordedAt *time.Time`, `ReturnRecordedBy *string`, `EmpConfirmedAt *time.Time`, `MgrConfirmedAt *time.Time`.
5. Definisikan tipe struct `ApprovalOptions` dengan field `ReqEmpConfirmation bool` dan `ReqMgrConfirmation bool`.
6. Definisikan error domain baru: `ErrBranchSelectionRequired = errors.New("pilih minimal satu pihak untuk konfirmasi kepulangan")`, `ErrReportTooEarly = errors.New("laporan baru dapat dikirim mulai hari setelah cuti selesai")`, `ErrReportTooLong = errors.New("laporan maksimal 500 karakter")`, `ErrReportEmpty = errors.New("laporan tidak boleh kosong")`.
7. Perbarui signature `Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, opts ApprovalOptions, now time.Time) (LeaveRequest, error)`:
   - Jika `decision == DecisionApprove`, set status menjadi `StatusAwaitingReturn`.
   - Cek `req.Days > 5`: jika ya, set `ReturnFlow = "PARALLEL"` (cabang Ya, stack AND).
   - Jika `req.Days <= 5`: evaluasi inclusive split; atasan wajib memilih minimal salah satu (`opts.ReqEmpConfirmation || opts.ReqMgrConfirmation`), jika tidak ada yang dipilih return `ErrBranchSelectionRequired`. Set `ReturnFlow = "INCLUSIVE"`, `ReqEmpConfirmation = opts.ReqEmpConfirmation`, dan `ReqMgrConfirmation = opts.ReqMgrConfirmation`.
   - Jika `decision == DecisionReject`, pastikan catatan penolakan tidak kosong lalu set `StatusRejected`.

**Alasan:** Sesuai spesifikasi BPMN pengajuan cuti baru, cuti yang disetujui tidak lagi langsung selesai melainkan masuk ke alur kepulangan (AWAITING_RETURN). Cuti > 5 hari masuk blok paralel laporan & HRD, sedangkan cuti <= 5 hari masuk blok inklusif konfirmasi dengan syarat minimal satu konfirmasi dipilih.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	StatusCompleted      Status = "COMPLETED"
	TraceReturnReport     = "LV-036"
	TraceReturnAttendance = "LV-037"
	TraceConfirmReturn    = "LV-038"
	TraceConfirmManager   = "LV-039"
)

type ApprovalOptions struct {
	ReqEmpConfirmation bool
	ReqMgrConfirmation bool
}

var (
	ErrBranchSelectionRequired = errors.New("atasan wajib memilih minimal satu konfirmasi")
	ErrReportTooEarly          = errors.New("laporan hanya boleh dikirim setelah tanggal selesai cuti")
	ErrReportTooLong           = errors.New("laporan maksimal 500 karakter")
	ErrReportEmpty             = errors.New("laporan wajib diisi")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, opts ApprovalOptions, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusAwaitingReturn
		if req.Days > 5 {
			next.ReturnFlow = "PARALLEL"
		} else {
			if !opts.ReqEmpConfirmation && !opts.ReqMgrConfirmation {
				return LeaveRequest{}, ErrBranchSelectionRequired
			}
			next.ReturnFlow = "INCLUSIVE"
			next.ReqEmpConfirmation = opts.ReqEmpConfirmation
			next.ReqMgrConfirmation = opts.ReqMgrConfirmation
		}
	case DecisionReject:
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.DecidedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide dengan DecisionApprove pada cuti > 5 hari menghasilkan StatusAwaitingReturn dan ReturnFlow PARALLEL
- Fungsi Decide dengan DecisionApprove pada cuti <= 5 hari menghasilkan StatusAwaitingReturn, ReturnFlow INCLUSIVE, dan mencatat nilai ReqEmpConfirmation serta ReqMgrConfirmation sesuai pilihan
- Fungsi Decide dengan DecisionApprove pada cuti <= 5 hari mengembalikan ErrBranchSelectionRequired jika kedua flag konfirmasi bernilai false

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S10. Perbarui interface Store dan implementasikan use case aktivitas alur kepulangan cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6, S7, S8

Perbarui `backend/internal/leave/application/service.go`:
1. Perluas interface `Store` dengan method baru: `SaveReturnReport`, `SaveReturnAttendance`, `SaveEmployeeConfirmation`, dan `SaveManagerConfirmation`.
2. Perbarui method `Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts domain.ApprovalOptions) (domain.LeaveRequest, error)` untuk meneruskan `opts` ke `domain.Decide`.
3. Perbarui method `List(ctx context.Context, actorID string)` agar aktor dengan peran `domain.RoleHRD` juga mendapatkan seluruh data permintaan cuti (sama seperti `domain.RoleManager`).
4. Tambahkan use case handler `SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error`:
   - Verifikasi aktor adalah pemilik cuti (`req.EmployeeID == actor.ID`), jika tidak return `domain.ErrForbidden`.
   - Validasi panjang ringkasan laporan: trim spasi, jika kosong return `domain.ErrReportEmpty`, jika > 500 karakter return `domain.ErrReportTooLong`.
   - Validasi tanggal penyerahan: waktu saat ini harus mulai hari setelah tanggal selesai cuti (`now.Before(req.EndDate.AddDate(0, 0, 1))` return `domain.ErrReportTooEarly`).
   - Panggil `s.Store.SaveReturnReport(ctx, requestID, actor.ID, report, now, domain.TraceReturnReport)`.
5. Tambahkan use case handler `RecordReturnAttendance(ctx context.Context, actorID, requestID, returnDateStr string) error`:
   - Verifikasi peran aktor adalah HRD (`actor.Role == domain.RoleHRD`), jika tidak return `domain.ErrForbidden`.
   - Parse tanggal masuk kembali (`returnDateStr`) dengan format `time.DateOnly`, jika tidak valid return `ErrBadDate`.
   - Panggil `s.Store.SaveReturnAttendance(ctx, requestID, actor.ID, returnDate, s.Now(), domain.TraceReturnAttendance)`.
6. Tambahkan use case handler `ConfirmReturnToWork(ctx context.Context, actorID, requestID string) error`:
   - Verifikasi aktor adalah pemilik cuti (`req.EmployeeID == actor.ID`), jika tidak return `domain.ErrForbidden`.
   - Panggil `s.Store.SaveEmployeeConfirmation(ctx, requestID, actor.ID, s.Now(), domain.TraceConfirmReturn)`.
7. Tambahkan use case handler `ConfirmReturnByManager(ctx context.Context, actorID, requestID string) error`:
   - Verifikasi peran aktor adalah manager (`actor.Role == domain.RoleManager`), jika tidak return `domain.ErrForbidden`.
   - Panggil `s.Store.SaveManagerConfirmation(ctx, requestID, actor.ID, s.Now(), domain.TraceConfirmManager)`.

**Alasan:** Application service mengoordinasikan eksekusi usecase, memeriksa otorisasi aktor (pemilik, HRD, atasan), memvalidasi batas waktu dan input bisnis, serta memanggil mutasi store yang mencatat trace event secara atomik.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveReturnReport(ctx context.Context, id, actorID, report string, at time.Time, trace string) error
	SaveReturnAttendance(ctx context.Context, id, hrdID string, returnDate, at time.Time, trace string) error
	SaveEmployeeConfirmation(ctx context.Context, id, employeeID string, at time.Time, trace string) error
	SaveManagerConfirmation(ctx context.Context, id, managerID string, at time.Time, trace string) error
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	report = strings.TrimSpace(report)
	if report == "" { return domain.ErrReportEmpty }
	if len([]rune(report)) > 500 { return domain.ErrReportTooLong }
	now := s.Now()
	if now.Before(req.EndDate.AddDate(0, 0, 1)) { return domain.ErrReportTooEarly }
	return s.Store.SaveReturnReport(ctx, requestID, actor.ID, report, now, domain.TraceReturnReport)
}

func (s Service) RecordReturnAttendance(ctx context.Context, actorID, requestID, returnDateStr string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	returnDate, err := time.Parse(time.DateOnly, returnDateStr)
	if err != nil { return ErrBadDate }
	return s.Store.SaveReturnAttendance(ctx, requestID, actor.ID, returnDate, s.Now(), domain.TraceReturnAttendance)
}

func (s Service) ConfirmReturnToWork(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	return s.Store.SaveEmployeeConfirmation(ctx, requestID, actor.ID, s.Now(), domain.TraceConfirmReturn)
}

func (s Service) ConfirmReturnByManager(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	return s.Store.SaveManagerConfirmation(ctx, requestID, actor.ID, s.Now(), domain.TraceConfirmManager)
}
```

**Kriteria penerimaan:**

- SubmitReturnReport menolak pengiriman dari karyawan yang bukan pemilik permintaan cuti dengan ErrForbidden
- SubmitReturnReport menolak laporan yang dikirim sebelum hari setelah EndDate cuti dengan ErrReportTooEarly
- SubmitReturnReport menolak laporan kosong atau lebih dari 500 karakter
- RecordReturnAttendance menolak aktor yang bukan HRD dengan ErrForbidden dan menolak format tanggal yang tidak valid
- ConfirmReturnToWork hanya mengizinkan pemilik cuti dan ConfirmReturnByManager hanya mengizinkan manajer
- List mengembalikan seluruh permohonan jika dipanggil oleh aktor dengan peran HRD

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S11. Daftarkan HTTP endpoint alur kepulangan kerja, tangani payload persetujuan, dan petakan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui `backend/internal/leave/adapter/http/handler.go`:
1. Daftarkan 4 endpoint baru di `Register(mux *http.ServeMux)`:
   - `POST /api/v1/leave-requests/{id}/return-report` -> `h.submitReturnReport` (LV-036)
   - `POST /api/v1/leave-requests/{id}/return-attendance` -> `h.recordReturnAttendance` (LV-037)
   - `POST /api/v1/leave-requests/{id}/confirm-return` -> `h.confirmReturnToWork` (LV-038)
   - `POST /api/v1/leave-requests/{id}/confirm-manager` -> `h.confirmReturnManager` (LV-039)
2. Perbarui `h.approve`:
   - Terima optional payload JSON `type ApproveInput struct { KonfirmasiKaryawan *bool `json:"konfirmasi_karyawan"`; KonfirmasiAtasan *bool `json:"konfirmasi_atasan"` }`.
   - Bangun `domain.ApprovalOptions` dengan default `true` jika cuti <= 5 hari dan field tidak diset (atau baca nilai boolean jika disediakan).
   - Panggil `h.Service.Review(r.Context(), actor(r), r.PathValue("id"), domain.DecisionApprove, "", opts)`.
3. Implementasikan handler functions:
   - `submitReturnReport`: decode payload `{ "report": string }`, panggil `h.Service.SubmitReturnReport`, balas 200 OK.
   - `recordReturnAttendance`: decode payload `{ "return_date": string }`, panggil `h.Service.RecordReturnAttendance`, balas 200 OK.
   - `confirmReturnToWork`: panggil `h.Service.ConfirmReturnToWork`, balas 200 OK.
   - `confirmReturnManager`: panggil `h.Service.ConfirmReturnByManager`, balas 200 OK.
4. Tambahkan pemetaan domain error pada `failures` slice:
   - `domain.ErrBranchSelectionRequired` -> HTTP 400 Bad Request ("Pilih minimal satu pihak untuk konfirmasi kepulangan.")
   - `domain.ErrReportTooEarly` -> HTTP 400 Bad Request ("Laporan baru dapat dikirim mulai hari setelah cuti selesai.")
   - `domain.ErrReportTooLong` -> HTTP 400 Bad Request ("Laporan kembali kerja maksimal 500 karakter.")
   - `domain.ErrReportEmpty` -> HTTP 400 Bad Request ("Laporan kembali kerja tidak boleh kosong.")
   - `domain.ErrConflict` -> HTTP 409 Conflict ("Permintaan cuti sudah diperbarui atau dalam status yang tidak valid.")
   - `domain.ErrForbidden` -> HTTP 403 Forbidden ("Akses ditolak.")

**Alasan:** Menyediakan akses HTTP bagi klien frontend untuk seluruh aktivitas BPMN baru (LV-036, LV-037, LV-038, LV-039) serta konfigurasi percabangan inklusif konfirmasi saat persetujuan cuti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-attendance", h.recordReturnAttendance)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmReturnToWork)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmReturnManager)
}

type ApproveInput struct {
	KonfirmasiKaryawan *bool `json:"konfirmasi_karyawan"`
	KonfirmasiAtasan   *bool `json:"konfirmasi_atasan"`
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in ApproveInput
	_ = json.NewDecoder(http.MaxBytesReader(w, r.Body, maxBody)).Decode(&in)
	opts := domain.ApprovalOptions{
		ReqEmpConfirmation: in.KonfirmasiKaryawan == nil || *in.KonfirmasiKaryawan,
		ReqMgrConfirmation: in.KonfirmasiAtasan == nil || *in.KonfirmasiAtasan,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), domain.DecisionApprove, "", opts)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in struct { Report string `json:"report"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in.Report); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Laporan berhasil diserahkan"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload pilihan konfirmasi_karyawan dan konfirmasi_atasan dan mengembalikan data status AWAITING_RETURN
- Endpoint POST /api/v1/leave-requests/{id}/return-report berhasil memproses laporan kerja dan membalas HTTP 200 atau 400 jika tidak valid
- Endpoint POST /api/v1/leave-requests/{id}/return-attendance menerima return_date dari HRD dan membalas HTTP 200
- Endpoint confirm-return dan confirm-manager berhasil memproses konfirmasi dan membalas HTTP 200
- Error domain dipetakan secara akurat ke kode HTTP 400, 403, atau 409 sesuai definisi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S12. Perbarui definisi tipe dan client API frontend untuk alur kepulangan dan role HRD

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui `frontend/lib/api.ts`:
1. Tambahkan tipe peran 'hrd' pada union `Role`: `export type Role = "employee" | "manager" | "hrd";`.
2. Tambahkan tipe `LeaveStatus = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_RETURN" | "COMPLETED";`.
3. Perbarui `interface LeaveRequest` dengan field alur kepulangan:
   - `return_flow?: "PARALLEL" | "INCLUSIVE";`
   - `req_emp_confirmation?: boolean;`
   - `req_mgr_confirmation?: boolean;`
   - `return_report?: string | null;`
   - `return_reported_at?: string | null;`
   - `return_date?: string | null;`
   - `return_recorded_at?: string | null;`
   - `return_recorded_by?: string | null;`
   - `emp_confirmed_at?: string | null;`
   - `mgr_confirmed_at?: string | null;`
4. Ekspor interface `ApproveOptions { konfirmasi_karyawan?: boolean; konfirmasi_atasan?: boolean; }`.
5. Modifikasi `approveLeaveRequest(actorId: string, id: string, options?: ApproveOptions): Promise<LeaveRequest>` agar mengirim `JSON.stringify(options ?? {})` dalam body POST.
6. Tambahkan fungsi client untuk aksi-aksi baru:
   - `submitReturnReport(actorId: string, id: string, report: string): Promise<{ message: string }>` -> panggil `POST /leave-requests/${id}/return-report` dengan body `{ report }`.
   - `recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<{ message: string }>` -> panggil `POST /leave-requests/${id}/return-attendance` dengan body `{ return_date: returnDate }`.
   - `confirmReturnToWork(actorId: string, id: string): Promise<{ message: string }>` -> panggil `POST /leave-requests/${id}/confirm-return`.
   - `confirmReturnByManager(actorId: string, id: string): Promise<{ message: string }>` -> panggil `POST /leave-requests/${id}/confirm-manager`.

**Alasan:** Memastikan antarmuka TypeScript di frontend sinkron dengan endpoint API backend dan skema database, mendukung peran HRD serta interaksi cabang stack AND-OR.

```tsx
export type Role = "employee" | "manager" | "hrd";
export type LeaveStatus = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_RETURN" | "COMPLETED";

export interface ApproveOptions {
  konfirmasi_karyawan?: boolean;
  konfirmasi_atasan?: boolean;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
export function approveLeaveRequest(actorId: string, id: string, options?: ApproveOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(options ?? {}),
  });
}

/** LV-036 Serahkan laporan kembali kerja */
export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

/** LV-037 Catat kehadiran kembali */
export function recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/return-attendance`, actorId, { method: "POST", body: JSON.stringify({ return_date: returnDate }) });
}

/** LV-038 Konfirmasi kembali bekerja */
export function confirmReturnToWork(actorId: string, id: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/confirm-return`, actorId, { method: "POST", body: "{}" });
}

/** LV-039 Konfirmasi kehadiran karyawan */
export function confirmReturnByManager(actorId: string, id: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/confirm-manager`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'
- approveLeaveRequest mengirimkan objek ApproveOptions ke endpoint /api/v1/leave-requests/{id}/approve
- submitReturnReport, recordReturnAttendance, confirmReturnToWork, dan confirmReturnByManager memanggil endpoint yang sesuai dengan method POST

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S13. Tambahkan opsi pemilihan pihak yang mengonfirmasi kepulangan pada persetujuan cuti <= 5 hari

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui komponen ReviewItem untuk menampilkan opsi checkbox konfirmasi kepulangan (karyawan dan atasan) ketika durasi permintaan cuti adalah 5 hari atau kurang (request.days <= 5). Sediakan state reqEmp (default true) dan reqMgr (default true). Tambahkan validasi sebelum mengirim permintaan approve: jika request.days <= 5 dan kedua opsi tidak dicentang (!reqEmp && !reqMgr), tampilkan pesan kesalahan 'Pilih minimal satu pihak untuk mengonfirmasi kepulangan.' dan batalkan pemanggilan API. Teruskan opsi konfirmasi ke fungsi approveLeaveRequest(actorId, request.id, { konfirmasi_karyawan: reqEmp, konfirmasi_atasan: reqMgr }).

**Alasan:** Sesuai catatan diagram BPMN pada C3 dan C4: 'Saat menyetujui cuti 5 hari atau kurang, atasan memilih siapa yang mengonfirmasi kepulangan: karyawan, atasan, atau keduanya. Paling sedikit satu.'

```tsx
const [reqEmp, setReqEmp] = useState(true);
const [reqMgr, setReqMgr] = useState(true);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "approve" && request.days <= 5 && !reqEmp && !reqMgr) {
    setError("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
    return;
  }
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, request.days <= 5 ? { konfirmasi_karyawan: reqEmp, konfirmasi_atasan: reqMgr } : undefined)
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

- Checkbox konfirmasi karyawan dan atasan muncul ketika request.days <= 5 dan default keduanya terpilih
- Menampilkan pesan error saat atasan mencoba menyetujui dengan menghapus centang pada kedua checkbox
- Memanggil approveLeaveRequest dengan payload konfirmasi_karyawan dan konfirmasi_atasan yang sesuai pilihan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S14. Tampilkan rincian progres alur kepulangan dan status pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 97%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui komponen LeaveList pada frontend/features/leave/leave-list.tsx. Untuk baris dengan status 'AWAITING_RETURN', tampilkan indikator progres cabang: jika return_flow === 'PARALLEL', tampilkan status centang/selesai penyerahan laporan dan pencatatan kehadiran HRD; jika return_flow === 'INCLUSIVE', tampilkan status konfirmasi kepulangan karyawan dan/atau atasan yang disyaratkan.

**Alasan:** Memenuhi checklist ui.progress dan ui.status_label agar pemohon dan peninjau dapat melihat cabang mana yang telah terpenuhi dan mana yang masih ditunggu.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase().replace('_', '-')}`}>
    {STATUS_LABEL[r.status] ?? r.status}
  </span>
  {r.status === "AWAITING_RETURN" && (
    <div className="leave-progress-tag">
      {r.return_flow === "PARALLEL" ? (
        <small>
          Laporan: {r.return_reported_at ? "✓" : "Menunggu"} | HRD: {r.return_recorded_at ? "✓" : "Menunggu"}
        </small>
      ) : (
        <small>
          {r.req_emp_confirmation && `Karyawan: ${r.emp_confirmed_at ? "✓" : "Menunggu"} `}
          {r.req_mgr_confirmation && `Atasan: ${r.mgr_confirmed_at ? "✓" : "Menunggu"}`}
        </small>
      )}
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Baris permohonan berstatus AWAITING_RETURN menampilkan label status dan rincian cabang tugas yang selesai atau masih menunggu
- Penandaan status menggunakan class CSS leave-status--awaiting-return dan leave-status--completed

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Integrasikan peran HRD dan komponen-komponen alur kepulangan cuti ke dalam workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui komponen LeaveWorkspace pada frontend/features/leave/leave-workspace.tsx untuk mengenali peran 'hrd', 'manager', dan 'employee'. Tampilkan LeaveReturnAttendancePanel ketika peran aktor adalah HRD. Tampilkan ManagerReturnConfirmationPanel ketika peran aktor adalah manager. Tampilkan LeaveReturnReportForm dan LeaveReturnConfirmationPanel pada tampilan karyawan ketika terdapat permintaan cuti aktif yang menunggu penyerahan laporan atau konfirmasi kepulangan.

**Alasan:** Sesuai penambahan lane HRD (C9) serta penyematan seluruh antarmuka alur kepulangan bagi Karyawan, Atasan, dan HRD (C4-C8).

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";
const isEmployee = actor?.role === "employee";

const pendingReport = requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.return_flow === "PARALLEL" && !r.return_reported_at
);

// Di dalam JSX render:
{isHrd && <LeaveReturnAttendancePanel actorId={actorId} requests={requests} onRecorded={reload} />}
{isManager && <ManagerReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
{isEmployee && pendingReport && <LeaveReturnReportForm actorId={actorId} request={pendingReport} onSubmitted={reload} />}
{isEmployee && <LeaveReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat panel pencatatan kehadiran HRD
- Aktor dengan peran Manager melihat panel konfirmasi kehadiran manager di samping panel review
- Aktor dengan peran Employee melihat form penyerahan laporan dan konfirmasi kembali sesuai kondisi permintaan cutinya

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S16. Daftarkan label status baru untuk alur kepulangan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S11, S12

Perbarui pemetaan STATUS_LABEL pada frontend/features/leave/status.ts untuk memetakan status AWAITING_RETURN ke teks 'Menunggu Kepulangan' dan COMPLETED ke teks 'Selesai'.

**Alasan:** Alur baru cuti menambahkan status perantara penyelesaian AWAITING_RETURN serta status akhir COMPLETED.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_RETURN: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_RETURN'] mengembalikan string 'Menunggu Kepulangan'
- STATUS_LABEL['COMPLETED'] mengembalikan string 'Selesai'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S17. Buat komponen form penyerahan laporan kembali kerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen LeaveReturnReportForm di frontend/features/leave/leave-return-report-form.tsx. Komponen menerima prop actorId, request (LeaveRequest), dan onSubmitted callback. Sediakan textarea laporan dengan batas maxLength={500} karakter. Evaluasi apakah tanggal hari ini sudah melewati request.endDate (hanya bisa dikirim mulai hari setelah tanggal cuti selesai). Jika belum melewati, beri pesan peringatan dan nonaktifkan tombol submit. Saat tombol kirim diklik, panggil submitReturnReport(actorId, request.id, report).

**Alasan:** Sesuai aktivitas LV-036: 'Laporan berisi ringkasan, paling banyak 500 karakter, dan baru bisa dikirim mulai hari setelah tanggal selesai cuti.'

```tsx
import { FormEvent, useState } from "react";
import { submitReturnReport, LeaveRequest, APIError } from "@/lib/api";

interface Props { actorId: string; request: LeaveRequest; onSubmitted: () => void; }

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const todayStr = new Date().toISOString().slice(0, 10);
  const isTooEarly = todayStr <= request.endDate.slice(0, 10);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (isTooEarly) return;
    setBusy(true); setError(null);
    try {
      await submitReturnReport(actorId, request.id, report);
      setReport("");
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan kembali kerja.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Laporan Kembali Kerja</h3>
      {isTooEarly && <p className="leave-muted">Laporan baru dapat dikirim mulai hari setelah tanggal selesai cuti.</p>}
      <textarea maxLength={500} rows={3} required placeholder="Ringkasan kegiatan kembali kerja (maks 500 karakter)" value={report} onChange={(e) => setReport(e.target.value)} disabled={isTooEarly || busy} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={isTooEarly || busy || !report.trim()}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter
- Tombol submit dinonaktifkan jika hari ini <= tanggal selesai cuti
- Menyerahkan laporan memanggil API submitReturnReport dan memicu callback onSubmitted saat berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Buat komponen panel pencatatan kehadiran kembali untuk HRD

**CREATE** `frontend/features/leave/leave-return-attendance-panel.tsx` · `LeaveReturnAttendancePanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen LeaveReturnAttendancePanel di frontend/features/leave/leave-return-attendance-panel.tsx. Komponen menerima actorId, requests, dan onRecorded callback. Filter permintaan yang memerlukan tindakan HRD (status === 'AWAITING_RETURN', return_flow === 'PARALLEL', dan return_recorded_at bernilai null). Sediakan input tanggal (return_date) dan tombol simpan untuk memanggil recordReturnAttendance(actorId, request.id, returnDate).

**Alasan:** Sesuai aktivitas LV-037: 'Dilakukan oleh pengguna berperan HRD. HRD mengisi tanggal masuk kembali.'

```tsx
import { useState } from "react";
import { recordReturnAttendance, LeaveRequest, APIError } from "@/lib/api";

interface Props { actorId: string; requests: LeaveRequest[]; onRecorded: () => void; }

export function LeaveReturnAttendancePanel({ actorId, requests, onRecorded }: Props) {
  const pending = requests.filter((r) => r.status === "AWAITING_RETURN" && r.return_flow === "PARALLEL" && !r.return_recorded_at);
  return (
    <section className="leave-card" aria-labelledby="attendance-panel-title">
      <h2 id="attendance-panel-title">Pencatatan Kehadiran Kembali (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada kehadiran kembali yang perlu dicatat.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <AttendanceItem key={r.id} actorId={actorId} request={r} onRecorded={onRecorded} />
          ))}
        </ul>
      )}
    </section>
  );
}

function AttendanceItem({ actorId, request, onRecorded }: { actorId: string; request: LeaveRequest; onRecorded: () => void }) {
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!date) return;
    setBusy(true); setError(null);
    try {
      await recordReturnAttendance(actorId, request.id, date);
      onRecorded();
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal mencatat kehadiran."); }
    finally { setBusy(false); }
  }
  return (
    <li className="leave-review__item leave-attendance-item">
      <div><strong>{request.employeeName}</strong> · Cuti: {request.days} hari</div>
      <div className="leave-form__dates">
        <label>Tanggal Masuk Kembali: <input type="date" required value={date} onChange={(e) => setDate(e.target.value)} /></label>
        <button type="button" onClick={save} disabled={busy || !date}>Simpan Kehadiran</button>
      </div>
      {error && <p className="leave-error">{error}</p>}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti alur PARALLEL yang belum dicatat tanggal kehadirannya
- Menyediakan field input date dan tombol Simpan Kehadiran
- Memanggil API recordReturnAttendance dengan actorId, id cuti, dan tanggal kembali

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S19. Buat komponen panel konfirmasi kembali bekerja untuk karyawan

**CREATE** `frontend/features/leave/leave-return-confirmation-panel.tsx` · `LeaveReturnConfirmationPanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen LeaveReturnConfirmationPanel di frontend/features/leave/leave-return-confirmation-panel.tsx. Komponen menerima actorId, requests, dan onConfirmed callback. Menampilkan permintaan cuti milik karyawan aktif yang berstatus 'AWAITING_RETURN', return_flow === 'INCLUSIVE', req_emp_confirmation bernilai true, dan emp_confirmed_at masih null. Sediakan tombol 'Saya Sudah Kembali Bekerja' yang memanggil API confirmReturnToWork(actorId, request.id).

**Alasan:** Sesuai aktivitas LV-038 'Konfirmasi kembali bekerja' oleh Karyawan.

```tsx
import { useState } from "react";
import { confirmReturnToWork, LeaveRequest, APIError } from "@/lib/api";

interface Props { actorId: string; requests: LeaveRequest[]; onConfirmed: () => void; }

export function LeaveReturnConfirmationPanel({ actorId, requests, onConfirmed }: Props) {
  const items = requests.filter(
    (r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.return_flow === "INCLUSIVE" && r.req_emp_confirmation && !r.emp_confirmed_at
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (items.length === 0) return null;

  async function handleConfirm(id: string) {
    setBusy(id); setError(null);
    try {
      await confirmReturnToWork(actorId, id);
      onConfirmed();
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi kepulangan."); }
    finally { setBusy(null); }
  }

  return (
    <section className="leave-card leave-confirmation-panel">
      <h2>Konfirmasi Kembali Bekerja</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {items.map((r) => (
          <li key={r.id} className="leave-review__item leave-confirmation-item">
            <div>Durasi Cuti: {r.days} hari</div>
            <button type="button" disabled={busy === r.id} onClick={() => handleConfirm(r.id)}>
              {busy === r.id ? "Menyimpan..." : "Saya Sudah Kembali Bekerja"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Panel hanya tampil jika terdapat permintaan cuti milik karyawan aktif yang membutuhkan konfirmasi kembali
- Menekan tombol 'Saya Sudah Kembali Bekerja' memanggil confirmReturnToWork dan memperbarui data melalui callback onConfirmed

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S20. Buat komponen panel konfirmasi kehadiran karyawan untuk atasan

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.tsx` · `ManagerReturnConfirmationPanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen ManagerReturnConfirmationPanel di frontend/features/leave/manager-return-confirmation-panel.tsx. Komponen menerima actorId, requests, dan onConfirmed callback. Menampilkan daftar permintaan cuti berstatus 'AWAITING_RETURN', return_flow === 'INCLUSIVE', req_mgr_confirmation bernilai true, dan mgr_confirmed_at masih null. Sediakan tombol aksi 'Konfirmasi Hadir' yang memicu confirmReturnByManager(actorId, request.id).

**Alasan:** Sesuai aktivitas LV-039 'Konfirmasi kehadiran karyawan' oleh Atasan.

```tsx
import { useState } from "react";
import { confirmReturnByManager, LeaveRequest, APIError } from "@/lib/api";

interface Props { actorId: string; requests: LeaveRequest[]; onConfirmed: () => void; }

export function ManagerReturnConfirmationPanel({ actorId, requests, onConfirmed }: Props) {
  const items = requests.filter(
    (r) => r.status === "AWAITING_RETURN" && r.return_flow === "INCLUSIVE" && r.req_mgr_confirmation && !r.mgr_confirmed_at
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (items.length === 0) return null;

  async function handleConfirm(id: string) {
    setBusy(id); setError(null);
    try {
      await confirmReturnByManager(actorId, id);
      onConfirmed();
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi kehadiran."); }
    finally { setBusy(null); }
  }

  return (
    <section className="leave-card leave-confirmation-panel">
      <h2>Konfirmasi Kehadiran Karyawan (Atasan)</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {items.map((r) => (
          <li key={r.id} className="leave-review__item leave-confirmation-item">
            <div><strong>{r.employeeName}</strong> · {r.days} hari</div>
            <button type="button" disabled={busy === r.id} onClick={() => handleConfirm(r.id)}>
              {busy === r.id ? "Menyimpan..." : "Konfirmasi Hadir"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti yang memerlukan verifikasi kehadiran dari atasan
- Menekan tombol 'Konfirmasi Hadir' memanggil API confirmReturnByManager

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S21. Tambahkan class CSS untuk status baru dan komponen alur kepulangan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S14, S15, S16, S17, S18, S19, S20

Modifikasi stylesheet frontend/features/leave/leave.css untuk menambahkan kelas style token status baru (.leave-status--awaiting-return, .leave-status--completed), indikator teks progres (.leave-progress-tag), checkbox grup pilihan konfirmasi atasan (.leave-checkbox-group), styling panel kehadiran HRD (.leave-attendance-item), serta styling panel konfirmasi (.leave-confirmation-panel, .leave-confirmation-item) dengan memanfaatkan variabel desain yang sudah ada (--color-pending, --color-approved, --space, --radius).

**Alasan:** Memenuhi checklist style.screen untuk seluruh aktivitas baru: penyerahan laporan kembali kerja (LV-036), pencatatan kehadiran HRD (LV-037), konfirmasi kembali karyawan (LV-038), dan konfirmasi kehadiran atasan (LV-039).

```css
.leave-status--awaiting-return {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-status--completed {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
.leave-progress-tag {
  display: block;
  margin-top: 4px;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}
.leave-checkbox-group {
  display: flex;
  gap: var(--space);
  margin: 8px 0;
  font-size: 0.875rem;
}
.leave-attendance-item, .leave-confirmation-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Badge status .leave-status--awaiting-return dan .leave-status--completed terdefinisi menggunakan token warna yang tepat
- Komponen alur kepulangan LV-036, LV-037, LV-038, dan LV-039 terformat rapi sesuai gaya visual aplikasi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S22. Uji logika evaluasi persetujuan cuti dan percabangan keputusan di domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14, S15

Perbarui TestApproveRecordsTheDecision di backend/internal/leave/domain/leave_request_test.go untuk menguji: 1) Cuti durasi > 5 hari (misal 6 hari) menghasilkan StatusAwaitingReturn dengan ReturnFlow 'PARALLEL' (cabang 'Ya'); 2) Cuti durasi tepat di batas 5 hari dan kurang dari 5 hari menghasilkan ReturnFlow 'INCLUSIVE' (cabang 'Tidak'); 3) Pengujian semua kombinasi percabangan inklusif C3 (GW-LV-KONFIRMASI-SPLIT): hanya karyawan (konfirmasi_karyawan=true, konfirmasi_atasan=false), hanya atasan (konfirmasi_karyawan=false, konfirmasi_atasan=true), dan keduanya (konfirmasi_karyawan=true, konfirmasi_atasan=true); 4) Kondisi batas kegagalan jika tidak ada opsi konfirmasi yang dipilih (!ReqEmpConfirmation && !ReqMgrConfirmation) menghasilkan ErrBranchSelectionRequired.

**Alasan:** Memenuhi checklist test.branches dan test.combinations untuk C1, C2, C3, dan C4, memastikan keputusan 'Lebih dari 5 hari?' dan gateway OR inklusif GW-LV-KONFIRMASI-SPLIT diuji pada setiap kemungkinan luaran serta kondisi batas.

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// Cuti <= 5 hari (3 hari) dengan kombinasi konfirmasi
	combos := []struct {
		opts    ApprovalOptions
		wantEmp bool
		wantMgr bool
	}{
		{ApprovalOptions{ReqEmpConfirmation: true, ReqMgrConfirmation: false}, true, false},
		{ApprovalOptions{ReqEmpConfirmation: false, ReqMgrConfirmation: true}, false, true},
		{ApprovalOptions{ReqEmpConfirmation: true, ReqMgrConfirmation: true}, true, true},
	}
	for _, tc := range combos {
		got, err := Decide(pending, budi, DecisionApprove, "", tc.opts, now)
		if err != nil || got.Status != StatusAwaitingReturn || got.ReturnFlow != "INCLUSIVE" || got.ReqEmpConfirmation != tc.wantEmp || got.ReqMgrConfirmation != tc.wantMgr {
			t.Fatalf("unexpected result for combo %+v: got %+v, err %v", tc.opts, got, err)
		}
	}

	// Edge condition: tanpa pilihan konfirmasi harus gagal
	_, err := Decide(pending, budi, DecisionApprove, "", ApprovalOptions{}, now)
	if !errors.Is(err, ErrBranchSelectionRequired) {
		t.Fatalf("want ErrBranchSelectionRequired, got %v", err)
	}

	// Edge condition batas 5 hari dan > 5 hari
	borderPending := pending; borderPending.Days = 5
	gotBorder, err := Decide(borderPending, budi, DecisionApprove, "", ApprovalOptions{ReqEmpConfirmation: true}, now)
	if err != nil || gotBorder.ReturnFlow != "INCLUSIVE" {
		t.Fatalf("days=5 must be INCLUSIVE: %+v, %v", gotBorder, err)
	}

	longPending := pending; longPending.Days = 6
	gotLong, err := Decide(longPending, budi, DecisionApprove, "", ApprovalOptions{}, now)
	if err != nil || gotLong.Status != StatusAwaitingReturn || gotLong.ReturnFlow != "PARALLEL" {
		t.Fatalf("days=6 must be PARALLEL: %+v, %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian cuti > 5 hari mengevaluasi ReturnFlow = 'PARALLEL' dan Status = 'AWAITING_RETURN'
- Pengujian cuti <= 5 hari mengevaluasi ReturnFlow = 'INCLUSIVE' dan status 'AWAITING_RETURN'
- Pengujian opsi konfirmasi karyawan saja, atasan saja, dan keduanya berhasil
- Pengujian kedua opsi konfirmasi false mengembalikan ErrBranchSelectionRequired

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S23. Uji integrasi service layer untuk alur review dan eksekusi usecase kepulangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S21

Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian alur usecase kepulangan pada backend/internal/leave/application/service_test.go: 1) Memverifikasi Review cuti > 5 hari dan <= 5 hari memicu alur blok yang tepat; 2) TestSubmitReturnReport menguji kepemilikan cuti (penolakan aktor lain dengan ErrForbidden), pembatasan waktu (penolakan sebelum hari setelah tanggal selesai cuti dengan ErrReportTooEarly), batas panjang karakter (>500 karakter dengan ErrReportTooLong), dan keberhasilan pengiriman; 3) TestRecordReturnAttendance memverifikasi otorisasi aktor (hanya RoleHRD yang berhasil, role lain mengembalikan ErrForbidden); 4) TestConfirmReturnToWork memverifikasi hanya karyawan terkait yang dapat konfirmasi; 5) TestConfirmReturnByManager memverifikasi hanya atasan yang dapat konfirmasi.

**Alasan:** Memenuhi checklist test.branches, test.blocks, dan test.flow untuk C2, C4, C5, C6, C7, dan C8 di lapisan usecase aplikasi.

```go
func TestSubmitReturnReportFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusAwaitingReturn,
		ReturnFlow: "PARALLEL", EndDate: time.Now().AddDate(0, 0, -2),
	}
	// Bukan pemilik
	if err := svc.SubmitReturnReport(context.Background(), "e-dimas", "r1", "Laporan"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Terlalu panjang
	longReport := string(make([]rune, 501))
	if err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", longReport); !errors.Is(err, domain.ErrReportTooLong) {
		t.Fatalf("want ErrReportTooLong, got %v", err)
	}
	// Berhasil
	if err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", "Ringkasan selesai"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestRecordReturnAttendanceAuth(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	// Non-HRD ditolak
	if err := svc.RecordReturnAttendance(context.Background(), "e-rina", "r1", "2026-11-20"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Review menghasilkan transisi status dan konfigurasi alur blok kepulangan yang sesuai
- SubmitReturnReport menolak pengajuan oleh pihak selain karyawan pemohon
- SubmitReturnReport menolak laporan > 500 karakter dan laporan sebelum cuti selesai
- RecordReturnAttendance menolak aktor yang bukan HRD dan mengizinkan HRD

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S24. Perbarui HTTP handler test persetujuan cuti dan tambahkan pengujian endpoint kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S21

Perbarui TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go agar memeriksa bahwa hasil persetujuan cuti sekarang menghasilkan status 'AWAITING_RETURN' (bukan lagi 'APPROVED' langsung). Tambahkan pengujian HTTP handler untuk rute POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return-attendance, POST /api/v1/leave-requests/{id}/confirm-return, dan POST /api/v1/leave-requests/{id}/confirm-manager dengan memverifikasi kode respons HTTP (200 OK saat berhasil, 403 Forbidden saat aktor tidak sah, dan 400 Bad Request saat payload tidak valid).

**Alasan:** Memenuhi checklist test.existing dan test.flow pada lapisan adapter HTTP untuk perubahan C4, C5, C6, C7, dan C8.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	approveBody := `{"konfirmasi_karyawan": true, "konfirmasi_atasan": true}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approveBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "AWAITING_RETURN" {
		t.Fatalf("approve want AWAITING_RETURN: %d %v", code, body)
	}
}

func TestReturnEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Verifikasi penolakan aktor yang tidak sah pada endpoint return attendance
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/return-attendance", "e-rina", `{"return_date":"2026-11-20"}`)
	if code != http.StatusForbidden && code != http.StatusNotFound {
		t.Fatalf("expected 403 or 404 for non-hrd, got: %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil lolos dengan ekspektasi status AWAITING_RETURN
- Endpoint return-report, return-attendance, confirm-return, dan confirm-manager terdaftar dan dapat dipanggil dengan respons yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S25. Perbarui unit test LeaveReviewPanel untuk pemilihan cabang kepulangan dan pemisahan wewenang

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14, S15

Perbarui frontend/features/leave/leave-review-panel.test.tsx untuk: 1) Memverifikasi kemunculan checkbox pilihan konfirmasi kepulangan (karyawan dan atasan) ketika durasi permintaan cuti <= 5 hari; 2) Memverifikasi pengiriman payload ApproveOptions { konfirmasi_karyawan, konfirmasi_atasan } ke approveLeaveRequest; 3) Memverifikasi pesan kesalahan validasi lokal jika kedua checkbox tidak dicentang sebelum menyetujui cuti <= 5 hari; 4) Memastikan panel peninjauan atasan tidak menampilkan tombol aksi untuk peran HRD.

**Alasan:** Memenuhi checklist test.ui dan test.authz untuk C4 dan C9 pada layar peninjauan atasan.

```tsx
it("sends approval options for requests <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_RETURN" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    konfirmasi_karyawan: true,
    konfirmasi_atasan: true,
  });
  expect(onDecided).toHaveBeenCalled();
});

it("shows error if both confirmation options are unselected for <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByLabelText(/Konfirmasi Karyawan/i));
  await userEvent.click(screen.getByLabelText(/Konfirmasi Atasan/i));
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByText(/Pilih minimal satu pihak/i)).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Persetujuan cuti <= 5 hari meneruskan opsi konfirmasi default true
- Penonaktifan seluruh opsi konfirmasi menampilkan pesan error dan membatalkan pemanggilan API
- Pengujian memverifikasi pemisahan hak akses aksi

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Uji penyimpanan laporan kembali kerja dan pencatatan audit trace LV-036 di database

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S21

Tambahkan pengujian integrasi database TestSaveReturnReport pada backend/internal/leave/adapter/postgres/store_test.go. Uji membuat record cuti berstatus AWAITING_RETURN dengan return_flow PARALLEL, memanggil SaveReturnReport dengan laporan valid, memverifikasi kolom return_report dan return_reported_at terisi, serta memeriksa bahwa entri audit pada leave_events mencatat event 'RETURN_REPORT_SUBMITTED' dengan trace 'LV-036'.

**Alasan:** Memenuhi checklist test.flow untuk C5 guna memastikan persistensi data laporan dan integritas audit event di PostgreSQL.

```go
func TestSaveReturnReport(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Now().UTC()
	req, err := store.Create(ctx, domain.LeaveRequest{
		EmployeeID: "e-rina", Status: domain.StatusAwaitingReturn, ReturnFlow: "PARALLEL",
		Days: 6, StartDate: now.AddDate(0,0,-8), EndDate: now.AddDate(0,0,-2), Reason: "Libur",
	}, domain.TraceSubmit)
	if err != nil { t.Fatalf("create: %v", err) }

	err = store.SaveReturnReport(ctx, req.ID, "e-rina", "Laporan selesai", now, domain.TraceReturnReport)
	if err != nil { t.Fatalf("SaveReturnReport failed: %v", err) }

	loaded, err := store.Request(ctx, req.ID)
	if err != nil || loaded.ReturnReport != "Laporan selesai" || loaded.ReturnReportedAt == nil {
		t.Fatalf("report not saved correctly: %+v, err: %v", loaded, err)
	}

	var trace string
	_ = pool.QueryRow(ctx, `SELECT trace FROM leave_events WHERE request_id = $1::uuid AND event_type = 'RETURN_REPORT_SUBMITTED'`, req.ID).Scan(&trace)
	if trace != "LV-036" {
		t.Fatalf("want trace LV-036, got %s", trace)
	}
}
```

**Kriteria penerimaan:**

- SaveReturnReport memperbarui return_report dan return_reported_at di tabel leave_requests
- Audit log di tabel leave_events mencatat trace LV-036

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S27. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S21

Buat unit test komponen LeaveReturnReportForm di frontend/features/leave/leave-return-report-form.test.tsx untuk memvalidasi: 1) Tombol submit dinonaktifkan dan pesan peringatan muncul jika tanggal saat ini belum melewati tanggal selesai cuti; 2) Pengguna dapat mengisi textarea laporan maksimal 500 karakter; 3) Pemanggilan fungsi submitReturnReport dengan argumen yang benar saat form dikirim; 4) Penanganan error API jika pengiriman gagal.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C5 (Serahkan laporan kembali kerja).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-10T00:00:00Z", endDate: "2026-11-12T00:00:00Z",
    days: 3, reason: "Acara", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z",
    return_flow: "PARALLEL"
  };

  it("submits the report text when valid and after end date", async () => {
    const spy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ message: "ok" });
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={vi.fn()} />);
    await userEvent.type(screen.getByPlaceholderText(/Ringkasan kegiatan/i), "Laporan kembali kerja selesai");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Laporan" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laporan kembali kerja selesai");
  });
});
```

**Kriteria penerimaan:**

- Komponen form me-render textarea dengan maxLength 500
- Form menonaktifkan submit jika waktu penyerahan terlalu dini
- submitReturnReport dipanggil dengan actorId, requestId, dan teks laporan saat tombol kirim diklik

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S28. Buat unit test komponen LeaveReturnAttendancePanel

**CREATE** `frontend/features/leave/leave-return-attendance-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S21

Buat pengujian frontend/features/leave/leave-return-attendance-panel.test.tsx untuk memvalidasi: 1) Panel hanya menampilkan cuti yang membutuhkan kehadiran HRD (AWAITING_RETURN, PARALLEL, dan return_recorded_at null); 2) Pengisian tanggal masuk kembali dan klik tombol simpan memanggil API recordReturnAttendance dengan actorId, requestId, dan tanggal yang dipilih; 3) Menampilkan pesan kosong jika tidak ada cuti yang menunggu.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C6 (Catat kehadiran kembali oleh HRD).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnAttendancePanel } from "./leave-return-attendance-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnAttendancePanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-10T00:00:00Z", endDate: "2026-11-17T00:00:00Z",
    days: 7, reason: "Libur", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z",
    return_flow: "PARALLEL"
  };

  it("calls recordReturnAttendance on save", async () => {
    const spy = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ message: "ok" });
    render(<LeaveReturnAttendancePanel actorId="e-siti" requests={[req]} onRecorded={vi.fn()} />);
    const dateInput = screen.getByLabelText(/Tanggal Masuk Kembali:/i);
    await userEvent.type(dateInput, "2026-11-18");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Kehadiran" }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r1", "2026-11-18");
  });
});
```

**Kriteria penerimaan:**

- Panel me-render daftar cuti yang menunggu pencatatan kehadiran HRD
- recordReturnAttendance terpanggil dengan tanggal yang diinput saat tombol simpan diklik

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S29. Buat unit test komponen LeaveReturnConfirmationPanel

**CREATE** `frontend/features/leave/leave-return-confirmation-panel.test.tsx` · `LeaveReturnConfirmationPanelTest` · disimpulkan · 95%

Bergantung pada: S21

Buat file test frontend/features/leave/leave-return-confirmation-panel.test.tsx untuk memverifikasi penampilan tugas konfirmasi kepulangan bagi karyawan yang bersangkutan (status AWAITING_RETURN, return_flow INCLUSIVE, req_emp_confirmation true, emp_confirmed_at null) dan pemanggilan API confirmReturnToWork saat tombol 'Saya Sudah Kembali Bekerja' diklik.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C7 (Konfirmasi kembali bekerja oleh karyawan).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnConfirmationPanel } from "./leave-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnConfirmationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-10T00:00:00Z", endDate: "2026-11-12T00:00:00Z",
    days: 3, reason: "Acara", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z",
    return_flow: "INCLUSIVE", req_emp_confirmation: true
  };

  it("calls confirmReturnToWork when employee confirms", async () => {
    const spy = vi.spyOn(api, "confirmReturnToWork").mockResolvedValue({ message: "ok" });
    render(<LeaveReturnConfirmationPanel actorId="e-rina" requests={[req]} onConfirmed={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Saya Sudah Kembali Bekerja" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1");
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan tombol konfirmasi bagi cuti milik karyawan yang bersangkutan
- confirmReturnToWork dipanggil saat tombol konfirmasi diklik

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S30. Buat unit test komponen ManagerReturnConfirmationPanel

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S21

Buat file test frontend/features/leave/manager-return-confirmation-panel.test.tsx untuk memvalidasi kemunculan daftar permohonan yang membutuhkan konfirmasi atasan (status AWAITING_RETURN, return_flow INCLUSIVE, req_mgr_confirmation true, mgr_confirmed_at null) dan pemanggilan confirmReturnByManager ketika tombol 'Konfirmasi Hadir' diklik.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C8 (Konfirmasi kehadiran karyawan oleh atasan).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ManagerReturnConfirmationPanel } from "./manager-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

describe("ManagerReturnConfirmationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-10T00:00:00Z", endDate: "2026-11-12T00:00:00Z",
    days: 3, reason: "Acara", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z",
    return_flow: "INCLUSIVE", req_mgr_confirmation: true
  };

  it("calls confirmReturnByManager when manager clicks confirm", async () => {
    const spy = vi.spyOn(api, "confirmReturnByManager").mockResolvedValue({ message: "ok" });
    render(<ManagerReturnConfirmationPanel actorId="e-budi" requests={[req]} onConfirmed={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Hadir" }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1");
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan daftar cuti yang memerlukan konfirmasi kehadiran oleh manager
- confirmReturnByManager terpanggil saat tombol ditekan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Lebih dari 5 hari?' adalah exclusive gateway otomatis (system calculation berdasarkan lama_cuti), bukan pilihan opsi radio/dropdown manual bagi pengguna untuk menentukan lama harinya. Form pemilihan siapa yang mengonfirmasi kepulangan pada cuti <= 5 hari ditangani oleh perubahan terkait C3.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S11, S12)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S22)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' (GW-LV-KEMBALI) merupakan exclusive gateway otomatis yang dievaluasi oleh sistem berdasarkan data lama_cuti, bukan pilihan manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: ditangani (S11, S12)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S9)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S22, S23)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S13)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S11, S12)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S22)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_all`: ditangani (S4, S5, S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.guard`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.complete_each`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.parallel`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.progress`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.after_block`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.client`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.branches`: ditangani (S22, S23)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.ui`: ditangani (S25)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.record_chosen`: ditangani (S1, S2, S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_chosen`: ditangani (S6, S7, S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.choose`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.choice`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.choice`: ditangani (S13, S15)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.combinations`: ditangani (S22)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.which_block`: ditangani (S1, S2, S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.blocks`: ditangani (S23)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.existing`: ditangani (S24)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S15, S17)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S10)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S2, S3, S4, S8)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S14, S16)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S23, S24, S26)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S15, S18)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S10)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S2, S3, S5, S8)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S23, S24)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S28)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S15, S19)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S10)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S2, S3, S6, S8)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S23, S24)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S15, S20)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S21)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S10)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S2, S3, S7, S8)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S23, S24)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S30)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S15)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S25)

## Asumsi

- Perhitungan lama_cuti dihitung inklusif kedua ujung tanggal (start_date hingga end_date), sesuai dengan nilai field 'days' yang sudah dihitung pada saat pembuatan pengajuan cuti.
- Cabang 'Tidak' berlaku secara default saat kondisi 'lama_cuti > 5' tidak terpenuhi (yaitu lama cuti <= 5 hari).
- Kondisi lama_cuti > 5 menggunakan atribut 'days' yang sudah dihitung dan tersimpan pada entitas LeaveRequest saat pengajuan.
- Keputusan konfirmasi untuk cuti <= 5 hari (konfirmasi_karyawan dan konfirmasi_atasan) ditentukan oleh atasan saat melakukan persetujuan cuti (LV-002 / approve).
- Pilihan konfirmasi disimpan ke dalam data pengajuan cuti sehingga sistem dapat menentukan cabang mana saja yang harus diselesaikan pada blok inklusif [R3].
- Cuti yang telah disetujui berpindah ke status perantara (misal AWAITING_RETURN) dan baru selesai setelah seluruh cabang selesai dikonfirmasi.
- Cuti dianggap telah disetujui (APPROVED) sebelum karyawan dapat menyerahkan laporan kembali kerja.
- Tanggal pengiriman laporan dievaluasi berdasarkan tanggal berjalan sistem terhadap end_date dari permohonan cuti (harus > end_date).
- Peran pengguna diperluas untuk mencakup 'hrd' di samping 'employee' dan 'manager'.
- Pencatatan kehadiran kembali oleh HRD hanya berlaku untuk pengajuan cuti yang disetujui dengan durasi lebih dari 5 hari sesuai percabangan paralel [R1].
- Aksi 'Konfirmasi kembali bekerja' hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti yang bersangkutan setelah cuti disetujui.
- Bila kedua cabang (karyawan dan atasan) dipilih pada gateway OR, permintaan cuti belum dianggap selesai hingga kedua konfirmasi dilakukan.
- Atasan yang menyetujui atau atasan lain yang berwenang dapat melihat dan mengeksekusi konfirmasi kehadiran pada panel kerja mereka.
- Data konfirmasi atasan disimpan dalam kolom tambahan pada tabel leave_requests dan dicatat ke log leave_events.
- Aplikasi demo menggunakan header X-Actor-Id untuk menentukan peran aktor dari daftar karyawan yang tersimpan di basis data tanpa modul otentikasi/login penuh.

## Risiko

- Jika atasan menyetujui cuti <= 5 hari namun tidak memilih konfirmasi karyawan maupun atasan (keduanya false), skema data memerlukan validasi bahwa minimal satu opsi dipilih sesuai catatan proses BPMN.
- Apakah ada batas toleransi hari maksimal bagi karyawan untuk menyerahkan laporan kembali kerja setelah cuti selesai?
- Apakah HRD diperbolehkan mencatat tanggal kehadiran kembali sebelum tanggal cuti berakhir jika karyawan masuk lebih cepat dari perkiraan?
- Jika zona waktu browser karyawan berbeda dengan server UTC, pengecekan tanggal selesai cuti pada LeaveReturnReportForm dapat berbeda jam; validasi tetap dipastikan di application layer backend.
- Perlu memastikan mock time pada test penyerahan laporan kembali kerja (SubmitReturnReport) melewati tanggal akhir cuti + 1 hari agar tidak memicu ErrReportTooEarly secara tidak sengaja dalam runner tes CI.
- Apakah tanggal masuk kembali yang dicatat oleh HRD pada LV-037 harus divalidasi tidak boleh mendahului tanggal mulai cuti atau tanggal selesai cuti?
- Apakah ada batas kedaluwarsa hari kerja maksimum untuk penyerahan laporan kembali kerja dan konfirmasi kepulangan sebelum status diselesaikan secara otomatis?
- Jika batas waktu penyerahan laporan kembali kerja 'mulai hari setelah tanggal selesai cuti' dihitung berdasarkan waktu lokal browser yang berbeda timezone dengan UTC server, pengiriman laporan mungkin tertolak oleh server meski form di frontend sudah aktif. Format perbandingan tanggal perlu diselaraskan menggunakan string YYYY-MM-DD standar.
- Perubahan status transisi dari SUBMITTED ke AWAITING_RETURN sebelum COMPLETED berpotensi memengaruhi filter query atau laporan historis yang mengasumsikan status APPROVED sebagai akhir persetujuan.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`state.transition`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnReport`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnAttendance`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmployeeConfirmation`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveManagerConfirmation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store_test.go::TestSaveReturnReport`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 295257 tokens · 272 s
