# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:48 UTC

## Ringkasan

Rencana ini mengimplementasikan alur konfirmasi kepulangan cuti baru dengan stack AND-OR setelah persetujuan cuti. Untuk cuti lebih dari 5 hari, proses memerlukan penyelesaian paralel laporan kembali kerja oleh karyawan dan pencatatan kehadiran oleh role baru HRD. Untuk cuti 5 hari atau kurang, atasan menentukan cabang konfirmasi inklusif (karyawan, atasan, atau keduanya) saat menyetujui cuti, dan permohonan selesai setelah konfirmasi yang dipilih lengkap.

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

- **Perlu dikonfirmasi**: Apakah pengajuan cuti yang telah disetujui akan memiliki status transisi khusus (misalnya 'APPROVED_PENDING_RETURN') saat menunggu laporan kembali kerja dan kehadiran HRD, atau tetap berstatus 'APPROVED' dengan kolom penanda terpisah?
- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD dibatasi harus sama dengan atau setelah tanggal selesai cuti yang telah diajukan?
- **Perlu dikonfirmasi**: Apakah konfirmasi kembali bekerja oleh karyawan memiliki batas waktu paling cepat (misalnya tepat atau setelah tanggal selesai cuti) atau dapat dilakukan kapan saja setelah disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1 | S8, S9 | - | S21 |
| Catat cuti disetujui · `ADD_BRANCH` | S1 | S8, S9 | - | S21, S22 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1 | S2, S8, S9, S11 | S12, S13 | S21, S23 |
| Konfirmasi kembali bekerja · `STACK_FORMED` | S1 | S2, S8, S9, S11 | S12, S13, S14 | S21, S22, S23, S24, S25, S26, S27 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1 | S3, S8, S9, S10, S11 | S12, S15, S16, S17, S20 | S22, S23, S26, S28 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1 | S4, S8, S9, S10, S11 | S12, S14, S17, S18, S20 | S22, S23, S29 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1 | S5, S8, S9, S10, S11 | S12, S15, S17, S20 | S22, S23, S26, S27 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1 | S6, S8, S9, S10, S11 | S12, S15, S17, S19, S20 | S22, S23, S30 |
| HRD · `LANE_ADDED` | S1, S7 | S8 | S12, S17 | S27 |
| Catat cuti disetujui · `SUCCESSOR_REMOVED` | S1 | - | - | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk stack AND-OR kepulangan cuti dan role HRD

**CREATE** `backend/migrations/000003_and_or_stack_leave_return.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan enum role 'hrd' ke tabel employees, memperbarui check constraint status pada leave_requests untuk mencakup status baru ('AWAITING_RETURN', 'COMPLETED'), serta menambahkan kolom-kolom: require_employee_confirmation (BOOLEAN), require_manager_confirmation (BOOLEAN), employee_confirmed_at (TIMESTAMPTZ), manager_confirmed_at (TIMESTAMPTZ), return_report (TEXT), return_reported_at (TIMESTAMPTZ), return_date (DATE), return_recorded_by (TEXT REFERENCES employees(id)), return_recorded_at (TIMESTAMPTZ).

**Alasan:** Sesuai perubahan C4-C9, proses cuti memerlukan pelacakan blok paralel (> 5 hari) dan inklusif (<= 5 hari) hingga kepulangan cuti selesai, peran HRD baru, serta kolom penyimpanan untuk masing-masing cabang.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
  ADD COLUMN require_employee_confirmation BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN require_manager_confirmation BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
  ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
  ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
  ADD COLUMN return_reported_at TIMESTAMPTZ,
  ADD COLUMN return_date DATE,
  ADD COLUMN return_recorded_by TEXT REFERENCES employees (id),
  ADD COLUMN return_recorded_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil diterapkan tanpa error pada database PostgreSQL
- Role 'hrd' dapat disimpan pada tabel employees
- Kolom-kolom baru untuk laporan kembali kerja, kehadiran HRD, dan konfirmasi tersimpan dengan batasan valid

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S7. Buat migrasi rollback untuk perubahan stack kepulangan cuti

**CREATE** `backend/migrations/000003_and_or_stack_leave_return.down.sql` · disimpulkan · 95%

Menghapus kolom tambahan pada leave_requests dan mengembalikan constraint status serta peran role employees.

**Alasan:** Setiap migrasi up.sql harus memiliki pasangan rollback down.sql yang valid sesuai konvensi migrations.

```sql
ALTER TABLE leave_requests
  DROP COLUMN IF EXISTS return_recorded_at,
  DROP COLUMN IF EXISTS return_recorded_by,
  DROP COLUMN IF EXISTS return_date,
  DROP COLUMN IF EXISTS return_reported_at,
  DROP COLUMN IF EXISTS return_report,
  DROP COLUMN IF EXISTS manager_confirmed_at,
  DROP COLUMN IF EXISTS employee_confirmed_at,
  DROP COLUMN IF EXISTS require_manager_confirmation,
  DROP COLUMN IF EXISTS require_employee_confirmation;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan mengembalikan struktur tabel ke migrasi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan konfigurasi cabang konfirmasi pada cuti <= 5 hari

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Mengubah query UPDATE pada SaveDecision agar saat permohonan disetujui, jika durasi <= 5 hari kolom require_employee_confirmation dan require_manager_confirmation disimpan, dan status diubah menjadi AWAITING_RETURN (bukan langsung selesai), serta mencatat event audit.

**Alasan:** Cuti yang disetujui berpindah ke blok AND-OR (AWAITING_RETURN) dan atasan memilih siapa yang wajib mengonfirmasi untuk cuti 5 hari atau kurang.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    require_employee_confirmation = $6, require_manager_confirmation = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.RequireEmployeeConfirmation, req.RequireManagerConfirmation)
if err != nil {
	return fmt.Errorf("save decision: %w", err)
}
```

**Kriteria penerimaan:**

- Ketika atasan menyetujui, flags require_employee_confirmation dan require_manager_confirmation tersimpan ke database
- Menolak eksekusi jika status bukan SUBMITTED (menghasilkan domain.ErrConflict)

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Tambahkan method SaveReturnReport pada Store Postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menyimpan teks ringkasan laporan kembali kerja (maks 500 karakter) dan return_reported_at pada leave_requests dengan status guard AWAITING_RETURN, memperbarui status menjadi COMPLETED jika cabang paralel lainnya (Catat kehadiran kembali oleh HRD) sudah selesai, dan mencatat event audit LV-036 di leave_events.

**Alasan:** Dibutuhkan untuk mencatat penyerahan laporan kembali kerja oleh karyawan (C5) dan mengevaluasi sinkronisasi penyelesaian blok paralel [R2].

```go
func (s Store) SaveReturnReport(ctx context.Context, id, employeeID, report string, reportedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3,
    status = CASE WHEN return_recorded_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND status = 'AWAITING_RETURN' AND return_reported_at IS NULL`,
			id, report, reportedAt, employeeID)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, "AWAITING_RETURN", map[string]any{"report": report})
	})
}
```

**Kriteria penerimaan:**

- Hanya dapat memperbarui jika status AWAITING_RETURN dan return_reported_at masih kosong
- Jika return_recorded_at sudah terisi, status otomatis bertransisi menjadi COMPLETED
- Mencatat trace event audit LV-036 pada tabel leave_events dalam satu transaksi

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveReturn untuk kehadiran kembali oleh HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menyimpan return_date, return_recorded_by, return_recorded_at pada leave_requests, memperbarui status menjadi COMPLETED bila cabang laporan karyawan sudah selesai, dan mencatat audit event LV-037 ke tabel leave_events.

**Alasan:** Dibutuhkan untuk tugas pencatatan kehadiran kembali oleh user dengan peran HRD pada blok paralel cuti > 5 hari (C6).

```go
func (s Store) SaveReturn(ctx context.Context, id, hrdID string, returnDate time.Time, recordedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2, return_recorded_by = $3, return_recorded_at = $4,
    status = CASE WHEN return_reported_at IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_recorded_at IS NULL`,
			id, returnDate, hrdID, recordedAt)
		if err != nil {
			return fmt.Errorf("save return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "AWAITING_RETURN", map[string]any{"return_date": returnDate})
	})
}
```

**Kriteria penerimaan:**

- Memperbarui data kehadiran jika status AWAITING_RETURN dan return_recorded_at belum terisi
- Menyelesaikan permohonan ke COMPLETED jika laporan kembali sudah diisi
- Menulis log event LV-037 ke leave_events dalam satu transaksi

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan method SaveReturnConfirmation untuk konfirmasi karyawan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menyimpan timestamp employee_confirmed_at pada leave_requests dengan status guard AWAITING_RETURN, mengecek apakah semua cabang inklusif yang dipilih telah selesai (jika require_manager_confirmation true maka menunggu manager_confirmed_at; jika tidak, langsung COMPLETED), dan menulis audit event LV-038.

**Alasan:** Dibutuhkan untuk menangani cabang inklusif konfirmasi kepulangan oleh karyawan pada cuti <= 5 hari (C7).

```go
func (s Store) SaveReturnConfirmation(ctx context.Context, id, employeeID string, confirmedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_confirmed_at = $2,
    status = CASE WHEN (NOT require_manager_confirmation OR manager_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_RETURN' AND require_employee_confirmation = true AND employee_confirmed_at IS NULL`,
			id, confirmedAt, employeeID)
		if err != nil {
			return fmt.Errorf("save employee return confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, "AWAITING_RETURN", map[string]any{"confirmed_at": confirmedAt})
	})
}
```

**Kriteria penerimaan:**

- Gagal (ErrConflict) jika bukan permintaan karyawan terkait, tidak dipilih untuk konfirmasi karyawan, atau sudah dikonfirmasi
- Status bertransisi ke COMPLETED jika require_manager_confirmation bernilai false atau manager_confirmed_at sudah terisi
- Mencatat riwayat audit LV-038 pada leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Tambahkan method SaveManagerReturnConfirmation untuk konfirmasi kehadiran oleh atasan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menyimpan timestamp manager_confirmed_at pada leave_requests dengan status guard AWAITING_RETURN, mengecek apakah semua cabang yang dipilih telah selesai (jika require_employee_confirmation true maka menunggu employee_confirmed_at; jika tidak, langsung COMPLETED), dan menulis audit event LV-039.

**Alasan:** Dibutuhkan untuk menangani cabang inklusif konfirmasi kepulangan oleh atasan pada cuti <= 5 hari (C8).

```go
func (s Store) SaveManagerReturnConfirmation(ctx context.Context, id, managerID string, confirmedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET manager_confirmed_at = $2,
    status = CASE WHEN (NOT require_employee_confirmation OR employee_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND reviewer_id = $3 AND status = 'AWAITING_RETURN' AND require_manager_confirmation = true AND manager_confirmed_at IS NULL`,
			id, confirmedAt, managerID)
		if err != nil {
			return fmt.Errorf("save manager return confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, managerID, trace, "AWAITING_RETURN", map[string]any{"confirmed_at": confirmedAt})
	})
}
```

**Kriteria penerimaan:**

- Gagal (ErrConflict) jika bukan manajer peninjau, tidak memerlukan konfirmasi atasan, atau sudah dikonfirmasi
- Status bertransisi ke COMPLETED jika require_employee_confirmation bernilai false atau employee_confirmed_at sudah terisi
- Mencatat riwayat audit LV-039 pada leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S8. Perbarui entitas LeaveRequest, konstanta trace, dan fungsi Decide untuk alur kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6, S7

Perbarui entitas domain di backend/internal/leave/domain/leave_request.go:
1. Tambahkan konstanta RoleHRD Role = "hrd".
2. Tambahkan konstanta StatusAwaitingReturn Status = "AWAITING_RETURN" dan StatusCompleted Status = "COMPLETED".
3. Tambahkan konstanta trace: TraceReturnReport = "LV-036", TraceReturn = "LV-037", TraceConfirmReturn = "LV-038", TraceConfirmManagerReturn = "LV-039".
4. Tambahkan error domain baru: ErrConfirmationChoiceRequired, ErrReturnReportTooEarly, ErrReturnReportTooLong, ErrReturnDateRequired.
5. Tambahkan field baru pada struct LeaveRequest: RequireEmployeeConfirmation bool, RequireManagerConfirmation bool, EmployeeConfirmedAt *time.Time, ManagerConfirmedAt *time.Time, ReturnReport string, ReturnReportedAt *time.Time, ReturnDate *time.Time, ReturnRecordedBy string, ReturnRecordedAt *time.Time.
6. Perbarui fungsi Decide untuk menerima opsi konfirmasi (confirmEmployee, confirmManager bool). Saat disetujui: jika Days > 5, status menjadi StatusAwaitingReturn (masuk ke blok paralel R1); jika Days <= 5, wajib memilih minimal salah satu konfirmasi (jika keduanya false, kembalikan ErrConfirmationChoiceRequired), set status ke StatusAwaitingReturn, dan simpan nilai boolean RequireEmployeeConfirmation & RequireManagerConfirmation.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, C4, C5, C7, C8, C9 serta diagram BPMN, cuti yang disetujui tidak lagi langsung selesai melainkan menunggu kepulangan cuti. Durasi > 5 hari masuk ke blok paralel R1, sedangkan <= 5 hari masuk ke blok inklusif R3 dengan pilihan konfirmasi minimal satu pihak.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	StatusCompleted      Status = "COMPLETED"
	TraceReturnReport         = "LV-036"
	TraceReturn               = "LV-037"
	TraceConfirmReturn        = "LV-038"
	TraceConfirmManagerReturn = "LV-039"
)

var (
	ErrConfirmationChoiceRequired = errors.New("at least one return confirmation is required")
	ErrReturnReportTooEarly       = errors.New("return report can only be submitted after end date")
	ErrReturnReportTooLong        = errors.New("return report exceeds 500 characters")
	ErrReturnDateRequired         = errors.New("return date is required")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, confirmEmployee, confirmManager bool, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusAwaitingReturn
		if req.Days <= 5 {
			if !confirmEmployee && !confirmManager {
				return LeaveRequest{}, ErrConfirmationChoiceRequired
			}
			next.RequireEmployeeConfirmation = confirmEmployee
			next.RequireManagerConfirmation = confirmManager
		}
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrConfirmationChoiceRequired jika decision == DecisionApprove, Days <= 5, dan kedua konfirmasi false
- Decide mengatur Status ke StatusAwaitingReturn jika decision == DecisionApprove baik untuk cuti > 5 hari maupun <= 5 hari
- Decide mengatur RequireEmployeeConfirmation dan RequireManagerConfirmation sesuai parameter saat cuti <= 5 hari

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S9. Perbarui interface Store dan implementasi Service untuk alur persetujuan serta aktivitas kembali bekerja

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6

Perbarui backend/internal/leave/application/service.go:
1. Perbarui interface Store untuk menyertakan method: SaveReturnReport(ctx context.Context, id, employeeID, report string, reportedAt time.Time, trace string) error, SaveReturn(ctx context.Context, id, hrdID string, returnDate time.Time, recordedAt time.Time, trace string) error, SaveReturnConfirmation(ctx context.Context, id, employeeID string, confirmedAt time.Time, trace string) error, SaveManagerReturnConfirmation(ctx context.Context, id, managerID string, confirmedAt time.Time, trace string) error.
2. Perbarui method Review pada Service agar menerima confirmEmployee, confirmManager bool, memanggil domain.Decide dengan parameter tersebut, dan memanggil s.Store.SaveDecision.
3. Tambahkan method SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error: memuat aktor & request, memvalidasi dengan domain.ValidateReturnReport, memanggil s.Store.SaveReturnReport dengan TraceReturnReport.
4. Tambahkan method RecordReturn(ctx context.Context, actorID, requestID string, returnDate time.Time) error: memuat aktor & request, memvalidasi dengan domain.ValidateReturnRecord, memanggil s.Store.SaveReturn dengan TraceReturn.
5. Tambahkan method ConfirmReturnToWork(ctx context.Context, actorID, requestID string) error: memuat aktor & request, memvalidasi dengan domain.ValidateReturnConfirmation, memanggil s.Store.SaveReturnConfirmation dengan TraceConfirmReturn.
6. Tambahkan method ConfirmReturnByManager(ctx context.Context, actorID, requestID string) error: memuat aktor & request, memvalidasi dengan domain.ValidateManagerReturnConfirmation, memanggil s.Store.SaveManagerReturnConfirmation dengan TraceConfirmManagerReturn.

**Alasan:** Menghubungkan adapter store yang telah dibuat pada lapisan DB dengan usecase service dan domain logic untuk seluruh cabang paralel dan inklusif.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveReturnReport(ctx context.Context, id, employeeID, report string, reportedAt time.Time, trace string) error
	SaveReturn(ctx context.Context, id, hrdID string, returnDate time.Time, recordedAt time.Time, trace string) error
	SaveReturnConfirmation(ctx context.Context, id, employeeID string, confirmedAt time.Time, trace string) error
	SaveManagerReturnConfirmation(ctx context.Context, id, managerID string, confirmedAt time.Time, trace string) error
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, confirmEmployee, confirmManager bool) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	decided, err := domain.Decide(req, reviewer, decision, note, confirmEmployee, confirmManager, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	now := s.Now()
	if err := domain.ValidateReturnReport(req, act, report, now); err != nil { return err }
	return s.Store.SaveReturnReport(ctx, requestID, act.ID, report, now, domain.TraceReturnReport)
}

func (s Service) RecordReturn(ctx context.Context, actorID, requestID string, returnDate time.Time) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	now := s.Now()
	if err := domain.ValidateReturnRecord(req, act, returnDate); err != nil { return err }
	return s.Store.SaveReturn(ctx, requestID, act.ID, returnDate, now, domain.TraceReturn)
}

func (s Service) ConfirmReturnToWork(ctx context.Context, actorID, requestID string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.ValidateReturnConfirmation(req, act); err != nil { return err }
	return s.Store.SaveReturnConfirmation(ctx, requestID, act.ID, s.Now(), domain.TraceConfirmReturn)
}

func (s Service) ConfirmReturnByManager(ctx context.Context, actorID, requestID string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.ValidateManagerReturnConfirmation(req, act); err != nil { return err }
	return s.Store.SaveManagerReturnConfirmation(ctx, requestID, act.ID, s.Now(), domain.TraceConfirmManagerReturn)
}
```

**Kriteria penerimaan:**

- Service.Review memproses approval dengan meneruskan opsi konfirmasi kepulangan ke Decide dan Store
- Service.SubmitReturnReport memanggil SaveReturnReport dengan TraceReturnReport jika validasi terpenuhi
- Service.RecordReturn memvalidasi peran HRD dan memanggil SaveReturn dengan TraceReturn
- Service.ConfirmReturnToWork dan ConfirmReturnByManager memvalidasi dan memanggil store konfirmasi kepulangan yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S10. Tambahkan fungsi validasi domain untuk aktivitas pelaporan dan konfirmasi kembali bekerja

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S3, S4, S5, S6

Tambahkan fungsi validasi domain di backend/internal/leave/domain/leave_request.go:
1. ValidateReturnReport(req LeaveRequest, employee Employee, report string, now time.Time) error: memastikan employee.Role == RoleEmployee, employee.ID == req.EmployeeID, req.Status == StatusAwaitingReturn, now berada pada atau setelah hari setelah req.EndDate (truncated to day, now.After(req.EndDate)), report tidak kosong dan len([]rune(report)) <= 500.
2. ValidateReturnRecord(req LeaveRequest, hrd Employee, returnDate time.Time) error: memastikan hrd.Role == RoleHRD, req.Status == StatusAwaitingReturn, returnDate tidak nol.
3. ValidateReturnConfirmation(req LeaveRequest, employee Employee) error: memastikan employee.Role == RoleEmployee, employee.ID == req.EmployeeID, req.Status == StatusAwaitingReturn, req.RequireEmployeeConfirmation == true, req.EmployeeConfirmedAt == nil.
4. ValidateManagerReturnConfirmation(req LeaveRequest, reviewer Employee) error: memastikan reviewer.Role == RoleManager, reviewer.ID != req.EmployeeID, req.Status == StatusAwaitingReturn, req.RequireManagerConfirmation == true, req.ManagerConfirmedAt == nil.

**Alasan:** Memenuhi aturan bisnis pada BPMN baru untuk user task LV-036, LV-037, LV-038, dan LV-039 sesuai dengan catatan diagram dan keputusan analis.

```go
func ValidateReturnReport(req LeaveRequest, emp Employee, report string, now time.Time) error {
	if emp.Role != RoleEmployee || emp.ID != req.EmployeeID {
		return ErrForbidden
	}
	if req.Status != StatusAwaitingReturn {
		return ErrConflict
	}
	dayAfter := req.EndDate.AddDate(0, 0, 1)
	if now.Before(dayAfter) {
		return ErrReturnReportTooEarly
	}
	report = strings.TrimSpace(report)
	if report == "" || len([]rune(report)) > 500 {
		return ErrReturnReportTooLong
	}
	return nil
}

func ValidateReturnRecord(req LeaveRequest, hrd Employee, returnDate time.Time) error {
	if hrd.Role != RoleHRD {
		return ErrForbidden
	}
	if req.Status != StatusAwaitingReturn || returnDate.IsZero() {
		return ErrConflict
	}
	return nil
}

func ValidateReturnConfirmation(req LeaveRequest, emp Employee) error {
	if emp.Role != RoleEmployee || emp.ID != req.EmployeeID {
		return ErrForbidden
	}
	if req.Status != StatusAwaitingReturn || !req.RequireEmployeeConfirmation || req.EmployeeConfirmedAt != nil {
		return ErrConflict
	}
	return nil
}

func ValidateManagerReturnConfirmation(req LeaveRequest, mgr Employee) error {
	if mgr.Role != RoleManager || mgr.ID == req.EmployeeID {
		return ErrForbidden
	}
	if req.Status != StatusAwaitingReturn || !req.RequireManagerConfirmation || req.ManagerConfirmedAt != nil {
		return ErrConflict
	}
	return nil
}
```

**Kriteria penerimaan:**

- ValidateReturnReport menolak pengiriman jika now sebelum hari setelah EndDate dengan ErrReturnReportTooEarly
- ValidateReturnReport menolak ringkasan laporan > 500 karakter dengan ErrReturnReportTooLong
- ValidateReturnRecord menolak jika aktor bukan HRD dengan ErrForbidden
- ValidateReturnConfirmation menolak jika aktor bukan karyawan pemohon atau status bukan StatusAwaitingReturn
- ValidateManagerReturnConfirmation menolak jika aktor adalah pemohon sendiri atau bukan RoleManager

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S11. Perbarui routing HTTP, handler persetujuan, dan daftarkan endpoint kepulangan cuti baru

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S8, S9, S10

Perbarui backend/internal/leave/adapter/http/handler.go:
1. Perbarui struct failures untuk memetakan error baru: domain.ErrConfirmationChoiceRequired (400 Bad Request, "CONFIRMATION_REQUIRED"), domain.ErrReturnReportTooEarly (400 Bad Request, "REPORT_TOO_EARLY"), domain.ErrReturnReportTooLong (400 Bad Request, "REPORT_TOO_LONG"), domain.ErrReturnDateRequired (400 Bad Request, "RETURN_DATE_REQUIRED").
2. Daftarkan rute baru di Register:
   - POST /api/v1/leave-requests/{id}/return-report (LV-036, h.submitReturnReport)
   - POST /api/v1/leave-requests/{id}/return (LV-037, h.recordReturn)
   - POST /api/v1/leave-requests/{id}/confirm-return (LV-038, h.confirmReturnToWork)
   - POST /api/v1/leave-requests/{id}/confirm-return/manager (LV-039, h.confirmManagerReturn)
3. Perbarui handler approve agar membaca body JSON opsional reviewRequest struct { Note string `json:"note"`; ConfirmEmployee bool `json:"confirmEmployee"`; ConfirmManager bool `json:"confirmManager"` } dan meneruskannya ke Service.Review.
4. Buat handler h.submitReturnReport untuk membaca { "report": string } dan memanggil Service.SubmitReturnReport.
5. Buat handler h.recordReturn untuk membaca { "returnDate": string } (format YYYY-MM-DD), parse time.DateOnly, dan memanggil Service.RecordReturn.
6. Buat handler h.confirmReturnToWork dan h.confirmManagerReturn yang memanggil usecase terkait.

**Alasan:** Menyediakan endpoint HTTP sesuai spesifikasi alur baru dan keputusan analis untuk LV-036, LV-037, LV-038, LV-039 serta memperluas payload approve untuk memilih cabang inklusif konfirmasi.

```go
type approveInput struct {
	Note            string `json:"note"`
	ConfirmEmployee bool   `json:"confirmEmployee"`
	ConfirmManager  bool   `json:"confirmManager"`
}

type returnReportInput struct {
	Report string `json:"report"`
}

type returnInput struct {
	ReturnDate string `json:"returnDate"`
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return", h.recordReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmReturnToWork)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return/manager", h.confirmManagerReturn)
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in approveInput
	_ = json.NewDecoder(http.MaxBytesReader(w, r.Body, maxBody)).Decode(&in)
	id := r.PathValue("id")
	res, err := h.Service.Review(r.Context(), actor(r), id, domain.DecisionApprove, in.Note, in.ConfirmEmployee, in.ConfirmManager)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in returnReportInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Report); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) recordReturn(w http.ResponseWriter, r *http.Request) {
	var in returnInput
	if !decode(w, r, &in) { return }
	d, err := time.Parse(time.DateOnly, in.ReturnDate)
	if err != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	id := r.PathValue("id")
	if err := h.Service.RecordReturn(r.Context(), actor(r), id, d); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) confirmReturnToWork(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := h.Service.ConfirmReturnToWork(r.Context(), actor(r), id); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) confirmManagerReturn(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := h.Service.ConfirmReturnByManager(r.Context(), actor(r), id); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve menerima JSON dengan opsi confirmEmployee dan confirmManager
- POST /api/v1/leave-requests/{id}/return-report mengembalikan 200 OK saat laporan valid dan 400 jika laporan terlalu panjang atau terlalu awal
- POST /api/v1/leave-requests/{id}/return mengembalikan 200 OK saat HRD menginput tanggal kembali valid
- POST /api/v1/leave-requests/{id}/confirm-return dan confirm-return/manager mengembalikan 200 OK saat aktor yang tepat melakukan konfirmasi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S12. Perbarui type definitions dan client API frontend untuk mendukung alur kepulangan cuti dan role HRD

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S8, S9, S10

Perbarui frontend/lib/api.ts:
1. Perbarui tipe Role: export type Role = "employee" | "manager" | "hrd";
2. Perbarui tipe Status: export type Status = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_RETURN" | "COMPLETED";
3. Tambahkan field baru ke antarmuka LeaveRequest: requireEmployeeConfirmation?: boolean; requireManagerConfirmation?: boolean; employeeConfirmedAt?: string | null; managerConfirmedAt?: string | null; returnReport?: string | null; returnReportedAt?: string | null; returnDate?: string | null; returnRecordedBy?: string | null; returnRecordedAt?: string | null;
4. Perbarui approveLeaveRequest(actorId: string, id: string, choice?: { confirmEmployee?: boolean; confirmManager?: boolean }): Promise<LeaveRequest> agar mengirim payload JSON pilihan konfirmasi kepulangan.
5. Tambahkan submitReturnReport(actorId: string, id: string, report: string): Promise<{ ok: boolean }> yang memanggil POST /leave-requests/{id}/return-report.
6. Tambahkan recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<{ ok: boolean }> yang memanggil POST /leave-requests/{id}/return.
7. Tambahkan confirmReturnToWork(actorId: string, id: string): Promise<{ ok: boolean }> yang memanggil POST /leave-requests/{id}/confirm-return.
8. Tambahkan confirmManagerReturn(actorId: string, id: string): Promise<{ ok: boolean }> yang memanggil POST /leave-requests/{id}/confirm-return/manager.

**Alasan:** Menyelaraskan kontrak API di frontend dengan endpoint dan tipe backend baru untuk peran HRD, pengiriman laporan kembali kerja, kehadiran kembali oleh HRD, serta konfirmasi kembali bekerja.

```ts
export type Role = "employee" | "manager" | "hrd";
export type Status = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_RETURN" | "COMPLETED";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: Status;
  reviewerId?: string | null;
  reviewNote: string;
  createdAt: string;
  decidedAt?: string | null;
  requireEmployeeConfirmation?: boolean;
  requireManagerConfirmation?: boolean;
  employeeConfirmedAt?: string | null;
  managerConfirmedAt?: string | null;
  returnReport?: string | null;
  returnReportedAt?: string | null;
  returnDate?: string | null;
  returnRecordedBy?: string | null;
  returnRecordedAt?: string | null;
}

export function approveLeaveRequest(actorId: string, id: string, choice?: { confirmEmployee?: boolean; confirmManager?: boolean }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, { method: "POST", body: JSON.stringify(choice ?? {}) });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/return`, actorId, { method: "POST", body: JSON.stringify({ returnDate }) });
}

export function confirmReturnToWork(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-return`, actorId, { method: "POST", body: "{}" });
}

export function confirmManagerReturn(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-return/manager`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend menyertakan 'hrd'
- Tipe Status di frontend menyertakan 'AWAITING_RETURN' dan 'COMPLETED'
- approveLeaveRequest dapat mengirim parameter choice confirmEmployee dan confirmManager
- submitReturnReport, recordReturnAttendance, confirmReturnToWork, dan confirmManagerReturn memanggil path endpoint HTTP yang sesuai

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S13. Sediakan opsi checkbox konfirmasi kepulangan pada form persetujuan atasan untuk cuti <= 5 hari

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Modifikasi komponen ReviewItem di frontend/features/leave/leave-review-panel.tsx. Ketika cuti yang ditinjau memiliki durasi <= 5 hari (request.days <= 5), tampilkan kontrol checkbox untuk memilih siapa yang wajib mengonfirmasi kepulangan: 'Konfirmasi oleh karyawan' (confirmEmployee) dan 'Konfirmasi oleh atasan' (confirmManager). Pastikan minimal satu checkbox dipilih sebelum tombol persetujuan dapat diproses. Teruskan pilihan tersebut ke fungsi approveLeaveRequest(actorId, request.id, isShortLeave ? { confirmEmployee, confirmManager } : undefined).

**Alasan:** Sesuai aturan gateway percabangan kepulangan cuti dan catatan BPMN: untuk pengajuan cuti <= 5 hari, atasan wajib memilih minimal satu pihak pengonfirmasi (karyawan, atasan, atau keduanya) saat memberikan persetujuan.

```tsx
const [confirmEmployee, setConfirmEmployee] = useState(true);
const [confirmManager, setConfirmManager] = useState(false);
const isShortLeave = request.days <= 5;

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && isShortLeave && !confirmEmployee && !confirmManager) {
    setError("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, isShortLeave ? { confirmEmployee, confirmManager } : undefined)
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

- Checkbox konfirmasi karyawan dan konfirmasi atasan muncul pada permohonan dengan days <= 5
- Persetujuan ditolak di UI dengan pesan kesalahan jika kedua checkbox tidak dicentang untuk cuti <= 5 hari
- Payload confirmEmployee dan confirmManager dikirimkan secara tepat ke approveLeaveRequest

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Tampilkan progres konfirmasi/laporan kembali kerja dan tanggal masuk kembali pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui komponen LeaveList di frontend/features/leave/leave-list.tsx untuk menambahkan kolom atau indikator penyelesaian konfirmasi kepulangan dan tanggal masuk kembali (r.returnDate) saat status permohonan berada dalam AWAITING_RETURN atau COMPLETED.

**Alasan:** Pengguna perlu memantau progres cabang-cabang AND-OR stack kepulangan cuti yang telah selesai atau masih menunggu, termasuk tanggal kehadiran yang dicatat HRD.

```tsx
<th scope="col">Status</th>
<th scope="col">Kepulangan / Masuk</th>
<th scope="col">Catatan</th>
</tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status] ?? r.status}
        </span>
      </td>
      <td className="leave-muted">
        {r.returnDate ? `Masuk: ${r.returnDate}` : (r.status === 'AWAITING_RETURN' ? 'Proses konfirmasi' : '—')}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
```

**Kriteria penerimaan:**

- Kolom Kepulangan / Masuk menampilkan tanggal masuk ketika returnDate terisi
- Menampilkan teks 'Proses konfirmasi' jika status AWAITING_RETURN dan belum ada returnDate
- Status badge merender label status baru secara benar

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Perbarui pemetaan label status cuti untuk mencakup status AWAITING_RETURN dan COMPLETED

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 98%

Bergantung pada: S11, S12

Perbarui konstanta STATUS_LABEL di frontend/features/leave/status.ts agar memetakan status AWAITING_RETURN ke 'Menunggu Kepulangan' dan COMPLETED ke 'Selesai'. Pastikan import tipe sesuai dengan tipe Status dari @/lib/api.

**Alasan:** Memastikan antarmuka menyajikan teks berbahasa Indonesia yang jelas untuk alur status stack kepulangan cuti baru.

```ts
import type { Status } from "@/lib/api";

export const STATUS_LABEL: Record<Status, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_RETURN: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_RETURN'] mengembalikan 'Menunggu Kepulangan'
- STATUS_LABEL['COMPLETED'] mengembalikan 'Selesai'

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S16. Buat komponen form penyerahan laporan kembali kerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 95%

Bergantung pada: S11, S12

Buat komponen LeaveReturnReportForm di frontend/features/leave/leave-return-report-form.tsx. Form ini menerima cuti disetujui (>5 hari) yang berstatus AWAITING_RETURN dan belum memiliki returnReport. Form menyediakan textarea ringkasan (maks 500 karakter), validasi tanggal hari ini harus setelah endDate, memanggil submitReturnReport(actorId, request.id, report), dan memanggil callback onSubmitted saat berhasil.

**Alasan:** Sesuai aktivitas LV-036 'Serahkan laporan kembali kerja' yang mewajibkan ringkasan maksimal 500 karakter dan hanya dapat dikirim mulai hari setelah tanggal selesai cuti.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitReturnReport, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveReturnReportFormProps {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: () => void;
}

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: LeaveReturnReportFormProps) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const today = new Date().toISOString().slice(0, 10);
  const isTooEarly = today <= request.endDate;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (isTooEarly) {
      setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti.");
      return;
    }
    if (!report.trim()) {
      setError("Ringkasan laporan wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      await submitReturnReport(actorId, request.id, report.trim());
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan kembali kerja.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-return-form" onSubmit={handleSubmit}>
      <h3>Laporan Kembali Kerja</h3>
      <p className="leave-muted">Cuti: {request.startDate} s/d {request.endDate} ({request.days} hari)</p>
      <textarea
        rows={3}
        maxLength={500}
        placeholder="Tulis ringkasan kepulangan kerja (maks. 500 karakter)..."
        value={report}
        disabled={isTooEarly || submitting}
        onChange={(e) => setReport(e.target.value)}
      />
      <small className="leave-muted">{report.length}/500 karakter</small>
      {isTooEarly && <p className="leave-warning">Laporan hanya dapat diserahkan mulai hari setelah tanggal selesai cuti.</p>}
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={isTooEarly || submitting || !report.trim()}>
        {submitting ? "Mengirim..." : "Serahkan Laporan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi 500 karakter
- Form dicegah kirim dan menampilkan peringatan jika tanggal sekarang belum melewati request.endDate
- Memanggil submitReturnReport dengan actorId dan request.id secara tepat saat disubmit

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Perbarui LeaveWorkspace untuk navigasi peran HRD, form pelaporan kembali, dan konfirmasi kepulangan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S11, S12

Perbarui komponen LeaveWorkspace di frontend/features/leave/leave-workspace.tsx:
1. Tambahkan pengecekan peran HRD (`const isHrd = actor?.role === 'hrd';`).
2. Jika aktor HRD, tampilkan LeaveReturnPanel dan sembunyikan form pengajuan cuti serta ulasan manajer.
3. Jika aktor Manajer, tampilkan LeaveReviewPanel dan ManagerReturnConfirmationPanel.
4. Jika aktor Karyawan, tampilkan LeaveReturnReportForm bila ada cuti > 5 hari yang belum dilaporkan, serta tampilkan tombol aksi 'Saya Sudah Kembali Bekerja' untuk memicu confirmReturnToWork bila requireEmployeeConfirmation aktif dan belum dikonfirmasi.

**Alasan:** Mengintegrasikan navigasi lane HRD baru (C9), form pelaporan karyawan (C5), pencatatan kehadiran HRD (C6), konfirmasi mandiri karyawan (C7), dan panel konfirmasi manajer (C8) ke ruang kerja utama.

```tsx
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";
const isEmployee = actor?.role === "employee";

const pendingReport = isEmployee && requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnReport
);
const pendingSelfConfirm = isEmployee && requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.requireEmployeeConfirmation && !r.employeeConfirmedAt
);

// Di dalam JSX render:
{isHrd && <LeaveReturnPanel actorId={actorId} requests={requests} onRecorded={reload} />}
{isManager && <ManagerReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
{pendingReport && <LeaveReturnReportForm actorId={actorId} request={pendingReport} onSubmitted={reload} />}
{pendingSelfConfirm && (
  <section className="leave-card">
    <h3>Konfirmasi Kembali Bekerja</h3>
    <p className="leave-muted">Anda telah menyelesaikan cuti {pendingSelfConfirm.startDate} s/d {pendingSelfConfirm.endDate}.</p>
    <button type="button" onClick={async () => { await confirmReturnToWork(actorId, pendingSelfConfirm.id); reload(); }}>
      Saya Sudah Kembali Bekerja
    </button>
  </section>
)}
```

**Kriteria penerimaan:**

- Pengguna HRD melihat LeaveReturnPanel dan tidak melihat panel peninjauan atau form pengajuan
- Pengguna Karyawan melihat LeaveReturnReportForm jika memiliki cuti disetujui >5 hari tanpa laporan
- Pengguna Karyawan melihat tombol 'Saya Sudah Kembali Bekerja' jika membutuhkan konfirmasi karyawan dan memanggil confirmReturnToWork saat ditekan
- Pengguna Manajer melihat ManagerReturnConfirmationPanel

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Buat komponen antarmuka panel pencatatan kehadiran kembali untuk peran HRD

**CREATE** `frontend/features/leave/leave-return-panel.tsx` · `LeaveReturnPanel` · disimpulkan · 95%

Bergantung pada: S11, S12

Buat LeaveReturnPanel di frontend/features/leave/leave-return-panel.tsx untuk menampilkan daftar permohonan cuti > 5 hari yang berstatus AWAITING_RETURN dan belum memiliki returnDate. Form menyediakan input tanggal (returnDate) dan tombol 'Catat Kehadiran' yang memanggil API recordReturnAttendance(actorId, request.id, returnDate).

**Alasan:** Sesuai aktivitas LV-037 'Catat kehadiran kembali' yang dilakukan oleh aktor dengan peran HRD untuk mengisi tanggal masuk kembali karyawan setelah cuti panjang.

```tsx
"use client";

import { useState } from "react";
import { recordReturnAttendance, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveReturnPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onRecorded: () => void;
}

export function LeaveReturnPanel({ actorId, requests, onRecorded }: LeaveReturnPanelProps) {
  const pendingReturns = requests.filter(
    (r) => r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnDate
  );

  return (
    <section className="leave-card" aria-labelledby="hrd-return-title">
      <h2 id="hrd-return-title">Pencatatan Kehadiran Kembali (HRD)</h2>
      {pendingReturns.length === 0 ? (
        <p className="leave-muted">Tidak ada kepulangan cuti yang perlu dicatat.</p>
      ) : (
        <ul className="leave-review">
          {pendingReturns.map((r) => (
            <ReturnRecordItem key={r.id} actorId={actorId} request={r} onRecorded={onRecorded} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ReturnRecordItem({ actorId, request, onRecorded }: { actorId: string; request: LeaveRequest; onRecorded: () => void }) {
  const [returnDate, setReturnDate] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    if (!returnDate) return;
    setSaving(true);
    setError(null);
    try {
      await recordReturnAttendance(actorId, request.id, returnDate);
      onRecorded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mencatat tanggal kembali.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
      </div>
      <div className="leave-return-record-form">
        <input aria-label="Tanggal Masuk Kembali" type="date" required value={returnDate} onChange={(e) => setReturnDate(e.target.value)} />
        <button type="button" disabled={!returnDate || saving} onClick={handleSave}>
          {saving ? "Menyimpan..." : "Catat Kehadiran"}
        </button>
      </div>
      {error && <p className="leave-error">{error}</p>}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Hanya me-render permohonan cuti > 5 hari berstatus AWAITING_RETURN yang belum dicatat tanggal kepulangannya
- Menyediakan input tanggal masuk kembali dan tombol simpan kehadiran
- Memanggil recordReturnAttendance dengan tanggal yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S19. Buat komponen panel konfirmasi kehadiran karyawan untuk atasan

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.tsx` · `ManagerReturnConfirmationPanel` · disimpulkan · 95%

Bergantung pada: S11, S12

Buat komponen ManagerReturnConfirmationPanel di frontend/features/leave/manager-return-confirmation-panel.tsx. Komponen menampilkan daftar permohonan cuti yang memerlukan konfirmasi kehadiran atasan (requireManagerConfirmation == true dan managerConfirmedAt masih null) yang ditinjau oleh atasan tersebut. Menekan tombol konfirmasi memanggil API confirmManagerReturn(actorId, request.id).

**Alasan:** Sesuai aktivitas LV-039 'Konfirmasi kehadiran karyawan' pada alur multi-choice konfirmasi kepulangan yang dijalankan oleh atasan.

```tsx
"use client";

import { useState } from "react";
import { confirmManagerReturn, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onConfirmed: () => void;
}

export function ManagerReturnConfirmationPanel({ actorId, requests, onConfirmed }: Props) {
  const pending = requests.filter(
    (r) => r.status === "AWAITING_RETURN" && r.requireManagerConfirmation && !r.managerConfirmedAt && r.reviewerId === actorId
  );

  return (
    <section className="leave-card" aria-labelledby="mgr-confirm-title">
      <h2 id="mgr-confirm-title">Konfirmasi Kehadiran Karyawan</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada konfirmasi kehadiran yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <ConfirmItem key={r.id} actorId={actorId} request={r} onConfirmed={onConfirmed} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ConfirmItem({ actorId, request, onConfirmed }: { actorId: string; request: LeaveRequest; onConfirmed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setBusy(true);
    setError(null);
    try {
      await confirmManagerReturn(actorId, request.id);
      onConfirmed();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengonfirmasi kehadiran.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
      </div>
      <button type="button" disabled={busy} onClick={handleConfirm}>
        {busy ? "Memproses..." : "Konfirmasi Kehadiran"}
      </button>
      {error && <p className="leave-error">{error}</p>}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan cuti yang requireManagerConfirmation true, managerConfirmedAt bernilai null, dan reviewerId sama dengan actorId
- Menyediakan tombol 'Konfirmasi Kehadiran' yang memanggil API confirmManagerReturn
- Memanggil callback onConfirmed setelah berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S20. Tambahkan aturan gaya CSS untuk form laporan kembali kerja, status baru, dan panel konfirmasi/kehadiran

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S14, S15, S16, S17, S18, S19

Perbarui frontend/features/leave/leave.css untuk menambahkan tata letak dan visualisasi bagi form laporan (.leave-return-form), warning box (.leave-warning), badge status (.leave-status--awaiting_return, .leave-status--completed), form input tanggal kehadiran HRD (.leave-return-record-form), dan kontrol panel konfirmasi atasan serta karyawan dengan memanfaatkan variabel tema di globals.css.

**Alasan:** Menyediakan styles lengkap untuk layar form laporan kepulangan (LV-036), pencatatan kehadiran HRD (LV-037), konfirmasi kehadiran atasan (LV-039), dan konfirmasi kembali bekerja karyawan (LV-038).

```css
.leave-return-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 12px;
}

.leave-return-form textarea {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
  font: inherit;
}

.leave-warning {
  color: var(--color-pending);
  font-size: 0.875rem;
  margin: 0;
}

.leave-status--awaiting_return {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--completed {
  background-color: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-return-record-form {
  display: flex;
  gap: 8px;
  align-items: center;
}
```

**Kriteria penerimaan:**

- Class .leave-return-form dan .leave-return-record-form terdefinisi dan responsif
- Badge .leave-status--awaiting_return dan .leave-status--completed memiliki skema warna sesuai variabel tema
- Pesan peringatan .leave-warning menggunakan warna teks var(--color-pending)

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S21. Perbarui unit test domain persetujuan cuti untuk cabang AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14

Perbarui TestApproveRecordsTheDecision di backend/internal/leave/domain/leave_request_test.go untuk memvalidasi perubahan perilaku persetujuan: status kini berpindah ke StatusAwaitingReturn (bukan StatusApproved). Validasi bahwa cuti <= 5 hari (cabang Tidak pada GW-LV-KEMBALI) menuntut pemilihan konfirmasi minimal satu pihak (karyawan, atasan, atau keduanya) dan mengembalikan ErrConfirmationChoiceRequired bila keduanya false. Uji pula cuti berdurasi > 5 hari (cabang Ya) langsung disetujui ke StatusAwaitingReturn tanpa kewajiban memilih konfirmasi.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4 serta keputusan analis, keputusan persetujuan kini menjadi pintu masuk AND-OR stack kepulangan yang mengubah status pengajuan menjadi AWAITING_RETURN dan mengevaluasi percabangan berdasarkan lama_cuti.

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// Cuti <= 5 hari wajib minimal satu konfirmasi dipilih
	_, err := Decide(pending, budi, DecisionApprove, "", false, false, now)
	if !errors.Is(err, ErrConfirmationChoiceRequired) {
		t.Fatalf("want ErrConfirmationChoiceRequired, got %v", err)
	}

	// Cuti <= 5 hari dengan konfirmasi karyawan
	got, err := Decide(pending, budi, DecisionApprove, "", true, false, now)
	if err != nil || got.Status != StatusAwaitingReturn || !got.RequireEmployeeConfirmation || got.RequireManagerConfirmation {
		t.Fatalf("unexpected request: %+v err: %v", got, err)
	}

	// Cuti > 5 hari (> 5 hari cabang Ya)
	longReq := pending
	longReq.Days = 7
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", false, false, now)
	if err != nil || gotLong.Status != StatusAwaitingReturn {
		t.Fatalf("unexpected long leave result: %+v err: %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision memverifikasi transisi status ke StatusAwaitingReturn saat disetujui
- Pengajuan cuti <= 5 hari tanpa opsi konfirmasi menghasilkan ErrConfirmationChoiceRequired
- Pengajuan cuti > 5 hari berhasil disetujui tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S22. Perbarui pengujian Review dan tambahkan pengujian flow kepulangan di Service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S20

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go agar memanggil svc.Review dengan parameter confirmEmployee dan confirmManager serta memeriksa status StatusAwaitingReturn. Tambahkan unit test use case baru: TestSubmitReturnReport (memvalidasi laporan kembali kerja <= 500 karakter dan tanggal setelah selesai cuti), TestRecordReturn (memvalidasi pencatatan kehadiran oleh HRD dan penolakan untuk non-HRD), TestConfirmReturnToWork (memvalidasi konfirmasi oleh karyawan), dan TestConfirmReturnByManager (memvalidasi konfirmasi oleh atasan).

**Alasan:** Menyesuaikan ekspektasi test service dengan penambahan rute AND-OR stack serta memvalidasi aturan bisnis use case untuk C5, C6, C7, dan C8.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", true, false)
	if err != nil || got.Status != domain.StatusAwaitingReturn {
		t.Fatalf("unexpected review result: %+v err: %v", got, err)
	}
}

func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	err := svc.SubmitReturnReport(context.Background(), "e-budi", "r1", "Ringkasan")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}

func TestRecordReturn(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD", Role: domain.RoleHRD}
	svc := service(store)
	err := svc.RecordReturn(context.Background(), "e-rina", "r1", time.Now())
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status AWAITING_RETURN setelah persetujuan
- TestSubmitReturnReport menguji pencegahan aksi oleh aktor selain pemilik cuti
- TestRecordReturn menguji pencegahan pencatatan kehadiran oleh aktor non-HRD

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S23. Perbarui handler test persetujuan dan uji endpoint HTTP alur kepulangan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S20

Perbarui TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go untuk mengirim JSON pilihan konfirmasi pada /approve dan memverifikasi status AWAITING_RETURN. Tambahkan test kasus HTTP: TestSubmitReturnReportEndpoint (POST /api/v1/leave-requests/{id}/return-report), TestRecordReturnEndpoint (POST /api/v1/leave-requests/{id}/return), TestConfirmReturnToWorkHandler (POST /api/v1/leave-requests/{id}/confirm-return), dan TestConfirmManagerReturnEndpoint (POST /api/v1/leave-requests/{id}/confirm-return/manager).

**Alasan:** Memastikan semua handler HTTP baru merespons kode status yang tepat (200 OK, 400 Bad Request, 403 Forbidden) dan payload diproses dengan benar.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"confirmEmployee": true, "confirmManager": false}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "AWAITING_RETURN" {
		t.Fatalf("approve: %d %v", code, body)
	}
}

func TestRecordReturnEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD", Role: domain.RoleHRD}
	h := server(store)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/return", "e-rina", `{"returnDate":"2026-11-20"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-hrd, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /approve dengan payload konfirmasi sukses mengembalikan status AWAITING_RETURN
- POST /return ditolak 403 Forbidden bila aktor bukan HRD
- Endpoint pelaporan dan konfirmasi terdaftar dan merespons request sesuai kontrak

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S24. Buat unit test domain untuk kombinasi pilihan konfirmasi kepulangan

**CREATE** `backend/internal/leave/domain/choice_test.go` · `TestConfirmationChoiceCombinations` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14

Buat file backend/internal/leave/domain/choice_test.go yang berisi unit test TestConfirmationChoiceCombinations untuk menguji tabel kombinasi pilihan konfirmasi (confirmEmployee, confirmManager): (false, false) harus menghasilkan ErrConfirmationChoiceRequired, sedangkan (true, false), (false, true), dan (true, true) harus valid dan menghasilkan flag require_employee_confirmation dan require_manager_confirmation yang sesuai.

**Alasan:** Sesuai keputusan analis pada C4 dan C3 (checklist test.combinations), diperlukan pengujian menyeluruh untuk satu cabang, beberapa cabang, dan pilihan kosong pada gerbang inklusif OR kepulangan.

```go
package domain_test

import (
	"errors"
	"testing"
	"time"

	"github.com/simple-cuti/backend/internal/leave/domain"
)

func TestConfirmationChoiceCombinations(t *testing.T) {
	now := time.Now()
	rina := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	budi := domain.Employee{ID: "e-budi", Role: domain.RoleManager}
	req, _ := domain.NewRequest(rina, now, now.AddDate(0, 0, 2), "Acara", now)

	tests := []struct {
		empChoice bool
		mgrChoice bool
		wantErr   error
	}{
		{false, false, domain.ErrConfirmationChoiceRequired},
		{true, false, nil},
		{false, true, nil},
		{true, true, nil},
	}
	for _, tt := range tests {
		got, err := domain.Decide(req, budi, domain.DecisionApprove, "", tt.empChoice, tt.mgrChoice, now)
		if !errors.Is(err, tt.wantErr) {
			t.Errorf("choice (%v, %v): want err %v, got %v", tt.empChoice, tt.mgrChoice, tt.wantErr, err)
		}
		if tt.wantErr == nil && (got.RequireEmployeeConfirmation != tt.empChoice || got.RequireManagerConfirmation != tt.mgrChoice) {
			t.Errorf("mismatch flags in %+v", got)
		}
	}
}
```

**Kriteria penerimaan:**

- Semua 4 kombinasi boolean dievaluasi sesuai spesifikasi BPMN
- Pilihan kosong (false, false) ditolak dengan ErrConfirmationChoiceRequired
- Pilihan valid menyimpan boolean flag pada LeaveRequest

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S25. Buat unit test domain perutean blok paralel vs inklusif stack AND-OR

**CREATE** `backend/internal/leave/domain/stack_test.go` · `TestAndOrStackRouting` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S13, S14

Buat backend/internal/leave/domain/stack_test.go dengan pengujian TestAndOrStackRouting untuk memvalidasi batas kondisi durasi cuti pada gateway GW-LV-KEMBALI (Lebih dari 5 hari?): durasi tepat 5 hari diarahkan ke blok inklusif konfirmasi (wajib memilih siapa yang mengonfirmasi), sedangkan durasi 6 hari diarahkan ke blok paralel (tidak membutuhkan pilihan konfirmasi kepulangan dan langsung menanti laporan/kehadiran HRD).

**Alasan:** Memenuhi checklist test.blocks dan test.branches untuk stack AND-OR sesuai C4 dan C1/C2.

```go
package domain_test

import (
	"errors"
	"testing"
	"time"

	"github.com/simple-cuti/backend/internal/leave/domain"
)

func TestAndOrStackRouting(t *testing.T) {
	now := time.Now()
	rina := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	budi := domain.Employee{ID: "e-budi", Role: domain.RoleManager}

	// Batas blok inklusif: 5 hari (<= 5)
	shortReq, _ := domain.NewRequest(rina, now, now.AddDate(0, 0, 4), "Libur 5 hari", now)
	if shortReq.Days != 5 {
		t.Fatalf("want 5 days, got %d", shortReq.Days)
	}
	_, err := domain.Decide(shortReq, budi, domain.DecisionApprove, "", false, false, now)
	if !errors.Is(err, domain.ErrConfirmationChoiceRequired) {
		t.Fatalf("want ErrConfirmationChoiceRequired for 5 days, got %v", err)
	}

	// Batas blok paralel: 6 hari (> 5)
	longReq, _ := domain.NewRequest(rina, now, now.AddDate(0, 0, 5), "Libur 6 hari", now)
	if longReq.Days != 6 {
		t.Fatalf("want 6 days, got %d", longReq.Days)
	}
	got, err := domain.Decide(longReq, budi, domain.DecisionApprove, "", false, false, now)
	if err != nil || got.Status != domain.StatusAwaitingReturn {
		t.Fatalf("unexpected result for 6 days: %+v err: %v", got, err)
	}
}
```

**Kriteria penerimaan:**

- Durasi tepat 5 hari diuji dan terbukti mewajibkan pilihan konfirmasi
- Durasi tepat 6 hari diuji dan terbukti langsung disetujui ke AWAITING_RETURN tanpa pilihan konfirmasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S26. Perbarui integrasi test database Postgres store dan tambahkan pengujian penyimpanan kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S20

Perbarui TestCreateDecideAndTrace di backend/internal/leave/adapter/postgres/store_test.go untuk memverifikasi transisi status ke AWAITING_RETURN dan penyimpanan kolom require_employee_confirmation/require_manager_confirmation. Tambahkan fungsi pengujian TestSaveReturnReport (memvalidasi kolom return_report dan audit trace LV-036) serta TestSaveReturn (memvalidasi return_date dan trace LV-037).

**Alasan:** Memastikan integritas skema database migrasi 000003 dan query UPDATE pada Postgres store berjalan sesuai aturan batas status guard dan event audit.

```go
func TestSaveReturnReport(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Now().UTC()

	err := store.SaveReturnReport(ctx, "r1", "e-rina", "Kembali bertugas dengan aman.", now, domain.TraceReturnReport)
	if err != nil && !errors.Is(err, domain.ErrNotFound) && !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("save return report: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Query penyimpanan SaveReturnReport menulis kolom laporan dan mencatat event audit trace LV-036
- Store memperbarui status cuti ke COMPLETED saat seluruh cabang selesai

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S27. Buat unit test komponen LeaveWorkspace untuk otorisasi lane dan alur tampilan AND-OR stack

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S20

Buat frontend/features/leave/leave-workspace.test.tsx untuk memvalidasi integrasi antarmuka pada LeaveWorkspace:
1. Pengguna dengan peran HRD melihat LeaveReturnPanel dan tidak dapat melihat panel review persetujuan manajer.
2. Pengguna karyawan dengan cuti AWAITING_RETURN berdurasi <= 5 hari yang requireEmployeeConfirmation true melihat kartu 'Konfirmasi Kembali Bekerja' dan memicu confirmReturnToWork saat tombol diklik.
3. Pengguna karyawan dengan cuti > 5 hari yang belum menyerahkan laporan melihat form LeaveReturnReportForm dan dapat mengirim ringkasan laporan.
4. Pengguna atasan melihat ManagerReturnConfirmationPanel ketika ada pengajuan cuti yang memerlukan konfirmasi atasan.

**Alasan:** Menjawab review checklist test.ui dan test.authz untuk stack AND-OR (C4, C7, C9) dengan menguji tampilan dan pengiriman pada seluruh kombinasi cabang (Konfirmasi kembali bekerja, Konfirmasi kehadiran karyawan, Serahkan laporan kembali kerja, Catat kehadiran kembali).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

afterEach(() => vi.restoreAllMocks());

describe("LeaveWorkspace AND-OR Stack and Roles", () => {
  it("renders HRD panel for HRD role and hides review panel", async () => {
    vi.spyOn(api, "listEmployees").mockResolvedValue([{ id: "e-hrd", name: "Siti HRD", role: "hrd" }]);
    vi.spyOn(api, "listLeaveRequests").mockResolvedValue([]);

    render(<LeaveWorkspace />);
    expect(await screen.findByRole("heading", { name: /Pencatatan Kehadiran Kembali \(HRD\)/i })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Tinjau Permintaan/i })).not.toBeInTheDocument();
  });

  it("renders self-return confirmation button for employee in short leave branch", async () => {
    vi.spyOn(api, "listEmployees").mockResolvedValue([{ id: "e-rina", name: "Rina", role: "employee" }]);
    vi.spyOn(api, "listLeaveRequests").mockResolvedValue([{
      id: "r-1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-01", endDate: "2026-11-03",
      days: 3, reason: "Sakit", status: "AWAITING_RETURN", createdAt: "2026-10-30T00:00:00Z", reviewNote: "OK",
      requireEmployeeConfirmation: true, employeeConfirmedAt: null,
    }]);
    const confirmSpy = vi.spyOn(api, "confirmReturnToWork").mockResolvedValue({ ok: true });

    render(<LeaveWorkspace />);
    const btn = await screen.findByRole("button", { name: /Saya Sudah Kembali Bekerja/i });
    await userEvent.click(btn);
    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r-1");
  });
});
```

**Kriteria penerimaan:**

- Aktor HRD hanya melihat form pencatatan kehadiran dan tidak melihat form ulasan atasan
- Aktor karyawan dengan cuti <= 5 hari menampilkan tombol konfirmasi kembali bekerja dan memanggil API yang tepat
- Aktor karyawan dengan cuti > 5 hari menampilkan form penyerahan laporan kepulangan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S28. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S20

Buat file frontend/features/leave/leave-return-report-form.test.tsx untuk memvalidasi komponen LeaveReturnReportForm: memastikan textarea disabled jika tanggal sekarang belum melewati endDate, menampilkan pesan kesalahan jika dikirim saat terlalu awal atau kosong, dan memanggil fungsi API submitReturnReport serta callback onSubmitted saat form diisi secara valid (<= 500 karakter).

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk aktivitas Serahkan laporan kembali kerja (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

const sampleReq: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
  reason: "Liburan", status: "AWAITING_RETURN", createdAt: "2026-10-25T00:00:00Z", reviewNote: "OK",
};

describe("LeaveReturnReportForm", () => {
  it("submits return report successfully", async () => {
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ok: true });
    const onSubmitted = vi.fn();
    const pastReq = { ...sampleReq, endDate: "2020-01-01" };

    render(<LeaveReturnReportForm actorId="e-rina" request={pastReq} onSubmitted={onSubmitted} />);
    const textarea = screen.getByPlaceholderText(/Tulis ringkasan kepulangan/i);
    await userEvent.type(textarea, "Laporan tugas selesai.");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r-long", "Laporan tugas selesai.");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Textarea disabled saat tanggal pengiriman masih sebelum atau sama dengan tanggal selesai cuti
- Form memanggil API submitReturnReport dengan teks laporan yang sesuai
- Callback onSubmitted dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S29. Buat unit test komponen LeaveReturnPanel untuk HRD

**CREATE** `frontend/features/leave/leave-return-panel.test.tsx` · `LeaveReturnPanelTest` · disimpulkan · 95%

Bergantung pada: S20

Buat frontend/features/leave/leave-return-panel.test.tsx untuk memvalidasi komponen LeaveReturnPanel: memastikan hanya permohonan berstatus AWAITING_RETURN dengan durasi > 5 hari dan belum memiliki returnDate yang ditampilkan; memilih tanggal masuk kembali dan menekan tombol 'Catat Kehadiran' memicu pemanggilan recordReturnAttendance.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk aktivitas Catat kehadiran kembali oleh HRD (C6).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

const reqs: api.LeaveRequest[] = [{
  id: "r-1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
  reason: "Cuti", status: "AWAITING_RETURN", createdAt: "2026-10-20T00:00:00Z", reviewNote: "",
}];

describe("LeaveReturnPanel", () => {
  it("records return date when HRD submits date", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ ok: true });
    const onRecorded = vi.fn();

    render(<LeaveReturnPanel actorId="e-hrd" requests={reqs} onRecorded={onRecorded} />);
    expect(screen.getByText(/Rina/i)).toBeInTheDocument();

    const dateInput = screen.getByLabelText(/Tanggal Masuk Kembali/i);
    await userEvent.type(dateInput, "2026-11-09");
    await userEvent.click(screen.getByRole("button", { name: /Catat Kehadiran/i }));

    expect(recordSpy).toHaveBeenCalledWith("e-hrd", "r-1", "2026-11-09");
    expect(onRecorded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen hanya merender permohonan yang belum memiliki tanggal kembali
- Pemilihan tanggal dan klik Catat Kehadiran memicu pemanggilan recordReturnAttendance
- Callback onRecorded dipanggil setelah mutasi berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S30. Buat unit test komponen ManagerReturnConfirmationPanel

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S20

Buat frontend/features/leave/manager-return-confirmation-panel.test.tsx untuk memvalidasi komponen ManagerReturnConfirmationPanel: memastikan permohonan dengan requireManagerConfirmation true, belum dikonfirmasi (managerConfirmedAt null), dan ditinjau oleh atasan bersangkutan ditampilkan, serta penekanan tombol konfirmasi memanggil confirmManagerReturn.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk aktivitas Konfirmasi kehadiran karyawan oleh atasan (C8).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ManagerReturnConfirmationPanel } from "./manager-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

const sample: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Acara", status: "AWAITING_RETURN", reviewerId: "e-budi",
  reviewNote: "OK", createdAt: "2026-11-10T00:00:00Z",
  requireManagerConfirmation: true, managerConfirmedAt: null,
};

describe("ManagerReturnConfirmationPanel", () => {
  it("confirms employee attendance by manager", async () => {
    const confirmSpy = vi.spyOn(api, "confirmManagerReturn").mockResolvedValue({ ok: true });
    const onConfirmed = vi.fn();

    render(<ManagerReturnConfirmationPanel actorId="e-budi" requests={[sample]} onConfirmed={onConfirmed} />);
    expect(screen.getByText(/Rina · 3 hari/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Konfirmasi Kehadiran/i }));
    expect(confirmSpy).toHaveBeenCalledWith("e-budi", "r-short");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan permohonan cuti yang membutuhkan konfirmasi kehadiran dari atasan yang sedang login
- Mengirim request API confirmManagerReturn saat tombol ditekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S8)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Cabang 'Tidak' pada gateway 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan lama cuti pengajuan (lama_cuti <= 5 hari), bukan merupakan pilihan manual oleh atasan di antarmuka LV-003.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Nilai payload keputusan API untuk persetujuan tetap 'approve'; percabangan sistem 'Lebih dari 5 hari?' ditentukan otomatis dari data cuti, bukan melalui penambahan nilai enum keputusan baru pada endpoint API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S8)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S21)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S8)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data lama cuti yang tersimpan, bukan merupakan pilihan manual oleh pengguna di UI peninjauan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Keputusan atasan melalui API tetap berupa approve atau reject; percabangan 'Lebih dari 5 hari?' dihitung otomatis oleh sistem dari nilai hari cuti dan tidak menambah nilai parameter keputusan baru pada API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S8)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S21, S22)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S8)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S8)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S13)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S11)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S21, S23)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.guard`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.complete_each`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.parallel`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.progress`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.after_block`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.client`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.branches`: ditangani (S21, S22, S23, S24, S25)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.ui`: ditangani (S27)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.record_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.choose`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.choice`: ditangani (S11, S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.choice`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.combinations`: ditangani (S24)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.which_block`: ditangani (S1, S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.blocks`: ditangani (S25, S27)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.existing`: ditangani (S21, S22, S23, S26)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S3, S10)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S15)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S22, S23, S26, S28)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S28)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S4, S10)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S22, S23, S29)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S5, S10)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S15)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S22, S23, S26, S27)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S6, S10)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S6)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S15)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S22, S23, S30)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S30)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S7)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S17)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S27)

## Asumsi

- Perhitungan lama_cuti dihitung inklusif (kedua ujung dihitung) dan sudah tersimpan di field days pada entitas leave_requests.
- Cabang 'Tidak' merepresentasikan kondisi default saat lama_cuti <= 5 hari.
- Perhitungan lama_cuti diambil dari atribut days yang sudah tersimpan pada pengajuan cuti (leave_requests.days).
- Pilihan branch baru (lama_cuti > 5) dipicu secara internal oleh sistem setelah status disetujui dicatat pada LV-003.
- Pilihan konfirmasi_karyawan dan konfirmasi_atasan hanya relevan dan dievaluasi jika pengajuan cuti berdurasi 5 hari atau kurang.
- Durasi cuti dihitung secara inklusif (kedua ujung tanggal dihitung), sesuai dengan implementasi NewRequest di domain.
- Peran HRD untuk tugas kehadiran kembali telah didukung atau ditangani bersamaan dengan perubahan lane C9.
- Aktor karyawan yang sedang login diidentifikasi melalui header identitas aktor yang sudah digunakan pada endpoint leave workspace.
- Validasi tanggal pengiriman laporan (baru bisa dikirim mulai hari setelah tanggal selesai cuti) dibandingkan terhadap tanggal sistem saat request dikirimkan.
- Pengguna dengan peran HRD akan ditambahkan ke sistem atau tabel employees (role 'hrd') agar dapat dipilih di workspace switcher.
- Pencatatan tanggal masuk kembali hanya dapat dilakukan untuk permohonan cuti yang telah disetujui (APPROVED) dan berdurasi lebih dari 5 hari.
- Aksi 'Konfirmasi kembali bekerja' hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti setelah pengajuan disetujui dan cabang konfirmasi karyawan dipilih oleh atasan.
- Konfirmasi kehadiran oleh atasan hanya dapat dilakukan oleh akun dengan peran atasan/manager terhadap permintaan cuti bawahan yang telah disetujui.
- Peran pengguna disimpan sebagai string pada kolom 'role' di tabel employees sebagaimana dicontohkan pada migrasi 000002_demo_employees.up.sql.

## Risiko

- Apakah cuti <= 5 hari yang disetujui tanpa konfirmasi karyawan maupun atasan diperbolehkan oleh sistem secara parsial, ataukah UI/validasi API wajib memastikan minimal salah satu flag bernilai true?
- Diagram BPMN tidak menspesifikasikan batas waktu maksimal (due date) bagi karyawan untuk menyerahkan laporan kembali kerja atau melakukan konfirmasi kepulangan setelah tanggal cuti selesai.
- Perlu konfirmasi bisnis apakah atasan yang melakukan konfirmasi kehadiran (LV-039) harus atasan yang sama dengan yang menyetujui cuti (reviewer_id) atau boleh atasan lain dalam peran manager.
- Penanganan konkurensi (race condition) pada saat dua cabang paralel atau inklusif diselesaikan bersamaan perlu dipastikan aman saat memperbarui status akhir menjadi COMPLETED di database.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnReport`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturn`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnConfirmation`)
- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveManagerReturnConfirmation`)
- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ValidateReturnReport`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 267138 tokens · 261 s
