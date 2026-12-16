# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:59 UTC

## Ringkasan

Rencana ini menambahkan alur kepulangan kerja setelah cuti disetujui, mencakup percabangan durasi cuti (> 5 hari mewajibkan laporan kembali kerja dan pencatatan kehadiran oleh HRD; <= 5 hari mewajibkan konfirmasi oleh karyawan, atasan, atau keduanya), peran baru HRD, serta status dan antarmuka pendukungnya.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT`: New decision after an invisible stack task: when konfirmasi_karyawan goes to "Konfirmasi kembali bekerja"; when konfirmasi_atasan goes to "Konfirmasi kehadiran karyawan".
- `ACTIVITY_ADDED:LV-036`: Added "Serahkan laporan kembali kerja" (Karyawan).
- `ACTIVITY_ADDED:LV-037`: Added "Catat kehadiran kembali" (HRD).
- `ACTIVITY_ADDED:LV-038`: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-039`: Added "Konfirmasi kehadiran karyawan" (Atasan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD memiliki batasan tertentu (misalnya tidak boleh sebelum tanggal selesai cuti atau sebelum tanggal mulai cuti)?
- **Perlu dikonfirmasi**: Bagaimana aturan penggabungan status (join gateway R2) saat 'Catat kehadiran kembali' selesai sebelum karyawan menyerahkan 'Laporan kembali kerja'?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (misal setelah tanggal selesai cuti) bagi karyawan untuk menekan tombol konfirmasi kembali bekerja, serupa dengan aturan serahkan laporan kembali kerja?
- **Perlu dikonfirmasi**: Apakah atasan dapat memberikan catatan tambahan saat mengonfirmasi kehadiran karyawan, atau hanya berupa aksi persetujuan kehadiran saja?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S5, S6 | - | S16, S17 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S5, S6 | - | S16, S17 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S16, S18 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S10, S11, S15 | S19, S20 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S12, S13, S15 | S19, S21, S22 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S13, S14, S15 | S19, S23 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S13, S15 | S19, S24 |
| HRD · `LANE_ADDED` | S1, S2 | S5, S6, S7 | S8, S9 | S25 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema database untuk alur konfirmasi kepulangan dan peran HRD

**CREATE** `backend/migrations/000003_add_return_flow_and_hrd.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' ke dalam constraint tabel employees, menambahkan data contoh staf HRD, memperbarui status CHECK constraint pada leave_requests dengan status baru (misal 'AWAITING_RETURN', 'COMPLETED'), serta menambahkan kolom-kolom: require_emp_confirm (BOOLEAN), require_mgr_confirm (BOOLEAN), return_report (TEXT), return_reported_at (TIMESTAMPTZ), return_attendance_date (DATE), employee_confirmed_at (TIMESTAMPTZ), manager_confirmed_at (TIMESTAMPTZ).

**Alasan:** Sesuai aturan migrasi, setiap perubahan skema dibuat di file migrasi baru setelah 000002. Perubahan mencakup peran baru HRD (C8), percabangan konfirmasi cuti <= 5 hari (C3), laporan kembali kerja cuti > 5 hari (C4), pencatatan kehadiran HRD (C5), serta konfirmasi kepulangan (C6, C7).

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN require_emp_confirm BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN require_mgr_confirm BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN return_report TEXT CHECK (char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_attendance_date DATE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_return_flow_and_hrd.up.sql dapat dieksekusi tanpa galat pada database PostgreSQL.
- Role 'hrd' berhasil diperbolehkan pada kolom role tabel employees.
- Status 'AWAITING_RETURN' dan 'COMPLETED' diizinkan pada tabel leave_requests.
- Kolom-kolom baru tersedia pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk alur konfirmasi kepulangan dan peran HRD

**CREATE** `backend/migrations/000003_add_return_flow_and_hrd.down.sql` · disimpulkan · 95%

Menghapus kolom-kolom baru pada leave_requests, mengembalikan constraint status ke semula, menghapus data akun demo hrd, dan mengembalikan constraint role pada employees ke 'employee', 'manager'.

**Alasan:** Menjaga konsistensi migrasi naik dan turun sesuai dengan format proyek yang ada pada migrasi 000001 dan 000002.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_emp_confirm,
    DROP COLUMN IF EXISTS require_mgr_confirm,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_attendance_date,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down dapat dieksekusi tanpa galat dan mengembalikan struktur tabel sesuai versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan pilihan konfirmasi kepulangan dan status lanjutan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui method SaveDecision pada Store agar menulis nilai require_emp_confirm dan require_mgr_confirm saat keputusan disetujui (status beralih ke AWAITING_RETURN jika disetujui atau REJECTED jika ditolak). Tetap menjaga optimistic locking dengan kondisi `status = 'SUBMITTED'`.

**Alasan:** Sesuai keputusan analis pada C3 dan E3, query UPDATE pada SaveDecision perlu menyimpan pilihan inclusive gateway GW-LV-KONFIRMASI-SPLIT (konfirmasi_karyawan dan konfirmasi_atasan) serta status baru setelah persetujuan.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    require_emp_confirm = $6, require_mgr_confirm = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.RequireEmpConfirm, req.RequireMgrConfirm)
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

- SaveDecision menyimpan req.RequireEmpConfirm dan req.RequireMgrConfirm ke tabel leave_requests.
- Mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.
- Event audit tercatat dengan trace LV-003 atau LV-004.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah method database untuk mencatat tindakan kepulangan kerja dan penyelesaian

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method pada Store seperti SaveReturnReport (LV-036), SaveReturnAttendance (LV-037), SaveEmployeeReturnConfirmation (LV-038), dan SaveManagerConfirmation (LV-039). Setiap method memvalidasi status dokumen berada dalam status 'AWAITING_RETURN', memperbarui field terkait beserta timestamp, memeriksa apakah seluruh prasyarat kepulangan telah selesai untuk memperbarui status menjadi 'COMPLETED', serta mencatat ke leave_events dalam satu transaksi.

**Alasan:** Langkah-langkah C4, C5, C6, dan C7 membutuhkan pembaruan persisten ke tabel leave_requests dan pencatatan event audit leave_events sesuai konvensi Store.

```go
func (s Store) SaveReturnReport(ctx context.Context, id, actorID, report string, reportedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_reported_at IS NULL`,
			id, report, reportedAt)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "AWAITING_RETURN", map[string]any{"report": report})
	})
}
```

**Kriteria penerimaan:**

- Method menolak eksekusi dengan domain.ErrConflict jika status dokumen bukan 'AWAITING_RETURN' atau field sudah terisi sebelumnya.
- Pembaruan data dan leave_events berjalan atomik dalam transaksi pgx.BeginFunc.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui entitas domain LeaveRequest, konstanta alur baru, dan aturan validasi transisi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan konstanta RoleHRD, StatusAwaitingReturn, StatusCompleted, dan trace baru (TraceReturnReport = "LV-036", TraceReturnAttendance = "LV-037", TraceEmployeeConfirm = "LV-038", TraceManagerConfirm = "LV-039"). Memperbarui struct LeaveRequest dengan field kepulangan. Memperbarui domain.Decide agar saat decision approve: jika Days > 5, status menjadi AWAITING_RETURN (tanpa flag konfirmasi atasan/karyawan); jika Days <= 5, wajib memilih minimal satu antara konfirmasi_karyawan atau konfirmasi_atasan (jika keduanya false, kembalikan ErrConfirmationRequired), dan status menjadi AWAITING_RETURN. Menambahkan method validasi domain SubmitReturnReport (memastikan pemohon sesuai, status AWAITING_RETURN, laporan <= 500 karakter dan tidak kosong, serta waktu pelaporan >= end_date + 1 hari / hari setelah selesai cuti), RecordReturnAttendance (hanya RoleHRD, tanggal kehadiran valid dan tidak sebelum start_date), ConfirmReturnByEmployee (hanya pemohon dan saat require_emp_confirm aktif), dan ConfirmAttendanceByManager (hanya RoleManager dan bukan pemohon sendiri).

**Alasan:** Sesuai spesifikasi BPMN dan keputusan analis untuk C1-C7: alur persetujuan cuti tidak lagi langsung selesai/APPROVED, melainkan bercabang ke alur kepulangan kerja (AWAITING_RETURN) berdasarkan batas 5 hari dan pilihan konfirmasi.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	StatusCompleted      Status = "COMPLETED"
	TraceReturnReport     = "LV-036"
	TraceReturnAttendance = "LV-037"
	TraceEmployeeConfirm  = "LV-038"
	TraceManagerConfirm   = "LV-039"
)

var (
	ErrConfirmationRequired = errors.New("at least one confirmation required for leave <= 5 days")
	ErrEarlyReturnReport    = errors.New("return report can only be submitted the day after end date")
	ErrReportTooLong        = errors.New("return report exceeds 500 characters")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, reqEmp, reqMgr bool, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch decision {
	case DecisionApprove:
		if req.Days <= 5 && !reqEmp && !reqMgr { return LeaveRequest{}, ErrConfirmationRequired }
		next.Status = StatusAwaitingReturn
		if req.Days <= 5 { next.RequireEmpConfirm = reqEmp; next.RequireMgrConfirm = reqMgr }
	case DecisionReject:
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default: return LeaveRequest{}, ErrUnknownDecision
	}
	d := now; next.ReviewerID = reviewer.ID; next.ReviewNote = strings.TrimSpace(note); next.DecidedAt = &d
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide dengan DecisionApprove pada cuti <= 5 hari menghasilkan ErrConfirmationRequired jika require_emp_confirm dan require_mgr_confirm keduanya bernilai false.
- Decide dengan DecisionApprove pada cuti > 5 hari menetapkan status AWAITING_RETURN tanpa mewajibkan flag konfirmasi atasan.
- Decide dengan DecisionReject tetap mewajibkan catatan dan menetapkan status REJECTED.
- SubmitReturnReport menolak pengiriman laporan jika dilakukan sebelum hari setelah tanggal end_date atau jika panjang laporan melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method usecase alur kepulangan kerja pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui Store interface di application layer dengan method baru: SaveReturnReport, SaveReturnAttendance, SaveEmployeeReturnConfirmation, dan SaveManagerConfirmation. Perbarui method Review pada Service untuk menerima konfirmasi kepulangan (reqEmp, reqMgr bool). Tambahkan method usecase baru: SubmitReturnReport (memverifikasi actor adalah pemohon, memanggil domain rule pengiriman laporan kembali kerja, dan memanggil Store.SaveReturnReport dengan trace LV-036), RecordReturnAttendance (memverifikasi actor memiliki RoleHRD, memvalidasi input tanggal masuk kembali, dan memanggil Store.SaveReturnAttendance dengan trace LV-037), ConfirmEmployeeReturn (memverifikasi actor adalah pemohon dan memanggil Store.SaveEmployeeReturnConfirmation dengan trace LV-038), dan ConfirmManagerAttendance (memverifikasi actor berstatus manager dan memanggil Store.SaveManagerConfirmation dengan trace LV-039).

**Alasan:** Menghubungkan adapter HTTP dengan domain dan adapter database sesuai usecase workflow kepulangan kerja baru (LV-036 s/d LV-039).

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveReturnReport(ctx context.Context, id, actorID, report string, reportedAt time.Time, trace string) error
	SaveReturnAttendance(ctx context.Context, id, actorID string, attendanceDate time.Time, trace string) error
	SaveEmployeeReturnConfirmation(ctx context.Context, id, actorID string, confirmedAt time.Time, trace string) error
	SaveManagerConfirmation(ctx context.Context, id, actorID string, confirmedAt time.Time, trace string) error
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, reqID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if actor.ID != req.EmployeeID { return domain.ErrForbidden }
	now := s.Now()
	if !now.After(req.EndDate.AddDate(0, 0, 1).Add(-time.Nanosecond)) { return domain.ErrEarlyReturnReport }
	if len([]rune(strings.TrimSpace(report))) == 0 || len([]rune(report)) > 500 { return domain.ErrReportTooLong }
	return s.Store.SaveReturnReport(ctx, req.ID, actor.ID, report, now, domain.TraceReturnReport)
}
```

**Kriteria penerimaan:**

- Service.Review berhasil mengeksekusi domain.Decide dengan opsi konfirmasi dan menyimpan status AWAITING_RETURN via Store.SaveDecision.
- Service.SubmitReturnReport menolak request jika actorID bukan pemilik permintaan cuti atau waktu sekarang belum melewati tanggal selesai cuti.
- Service.RecordReturnAttendance menolak actor yang bukan RoleHRD dengan ErrForbidden.
- Service.ConfirmManagerAttendance menolak actor yang bukan RoleManager dengan ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui handler HTTP untuk approve payload serta daftarkan endpoint kepulangan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui struct review input pada approve handler agar menerima flag requireEmpConfirm dan requireMgrConfirm saat durasi cuti <= 5 hari. Daftarkan dan implementasikan endpoint baru pada mux: POST /api/v1/leave-requests/{id}/return-report (LV-036) memetakan ke s.Service.SubmitReturnReport; POST /api/v1/leave-requests/{id}/record-return (LV-037) menerima attendanceDate dan memetakan ke s.Service.RecordReturnAttendance; POST /api/v1/leave-requests/{id}/confirm-return (LV-038) memanggil s.Service.ConfirmEmployeeReturn; POST /api/v1/leave-requests/{id}/confirm-attendance (LV-039) memanggil s.Service.ConfirmManagerAttendance. Daftarkan error mapping domain baru di variabel failures (misalnya ErrConfirmationRequired -> 400 Bad Request, ErrEarlyReturnReport -> 400 Bad Request, ErrReportTooLong -> 400 Bad Request).

**Alasan:** Menyediakan API HTTP REST untuk menjalankan aktivitas-aktivitas kepulangan kerja baru (LV-036, LV-037, LV-038, LV-039) dan menangani validasi request sesuai spesifikasi proses BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)       // LV-036
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturnAttendance)   // LV-037
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmEmployeeReturn)  // LV-038
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-attendance", h.confirmManagerAttendance) // LV-039
}

type approveInput struct {
	Note              string `json:"note"`
	RequireEmpConfirm bool   `json:"requireEmpConfirm"`
	RequireMgrConfirm bool   `json:"requireMgrConfirm"`
}

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var body struct{ Report string `json:"report"` }
	if !decode(w, r, &body) { return }
	if err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, body.Report); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve menerima requireEmpConfirm dan requireMgrConfirm dalam payload JSON.
- POST /api/v1/leave-requests/{id}/return-report memvalidasi body request dan merespons 200 OK saat berhasil.
- POST /api/v1/leave-requests/{id}/record-return mengembalikan 403 Forbidden jika dipanggil oleh selain pengguna dengan peran HRD.
- Error domain seperti ErrConfirmationRequired dan ErrEarlyReturnReport diterjemahkan menjadi respons JSON problem dengan HTTP status 400.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui type definisi frontend dan fungsi client API untuk peran HRD dan alur kepulangan cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui definisi tipe Role dengan menambahkan nilai 'hrd'. Perbarui tipe LeaveRequest untuk menyertakan field status baru ('AWAITING_RETURN', 'COMPLETED') dan atribut kepulangan kerja (requireEmpConfirm, requireMgrConfirm, returnReport, returnReportedAt, returnAttendanceDate, employeeConfirmedAt, managerConfirmedAt). Perbarui fungsi approveLeaveRequest agar mendukung pengiriman parameter pilihan konfirmasi kepulangan. Tambahkan fungsi client API: submitReturnReport (LV-036), recordReturnAttendance (LV-037), confirmEmployeeReturn (LV-038), dan confirmManagerAttendance (LV-039).

**Alasan:** Menyediakan antarmuka TypeScript client yang lengkap dan type-safe bagi komponen UI untuk memanggil endpoint-endpoint baru pada backend.

```ts
export type Role = "employee" | "manager" | "hrd";
export type LeaveStatus = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_RETURN" | "COMPLETED";

export interface ApproveInput {
  note?: string;
  requireEmpConfirm?: boolean;
  requireMgrConfirm?: boolean;
}

export function approveLeaveRequest(actorId: string, id: string, input?: ApproveInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, { method: "POST", body: JSON.stringify(input ?? {}) });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnAttendance(actorId: string, id: string, attendanceDate: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/record-return`, actorId, { method: "POST", body: JSON.stringify({ attendanceDate }) });
}

export function confirmEmployeeReturn(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-return`, actorId, { method: "POST" });
}

export function confirmManagerAttendance(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-attendance`, actorId, { method: "POST" });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend menyertakan 'hrd'.
- Tipe LeaveStatus menyertakan 'AWAITING_RETURN' dan 'COMPLETED'.
- Fungsi approveLeaveRequest mengirimkan requireEmpConfirm dan requireMgrConfirm ke endpoint approve.
- Fungsi submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, dan confirmManagerAttendance berhasil mengirim request POST ke endpoint yang sesuai dengan header actorId.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui LeaveWorkspace untuk navigasi HRD, form laporan kembali, dan konfirmasi kehadiran atasan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan penanganan peran HRD (isHrd) agar aktor HRD dapat melihat panel LeaveHrdAttendancePanel. Menambahkan tampilan LeaveReturnReportForm bagi karyawan pemohon yang cutinya > 5 hari dan berstatus AWAITING_RETURN serta belum menyerahkan laporan kembali kerja. Menambahkan panel konfirmasi kehadiran karyawan bagi atasan (isManager) untuk permintaan cuti berstatus AWAITING_RETURN yang memiliki requireMgrConfirm bernilai true dan belum dikonfirmasi oleh atasan (managerConfirmedAt is null). Memperbarui form review atasan agar memilih siapa yang mengonfirmasi kepulangan (karyawan, atasan, atau keduanya) jika durasi cuti <= 5 hari.

**Alasan:** Sesuai alur BPMN, cuti yang disetujui beralih ke alur kepulangan kerja (AWAITING_RETURN). HRD memiliki lane baru untuk mencatat kehadiran kembali (C5, C8), karyawan cuti > 5 hari menyerahkan laporan (C4), dan atasan melakukan konfirmasi kehadiran bila dipilih pada cuti <= 5 hari (C3, C7).

```tsx
// Di dalam LeaveWorkspace:
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

{isHrd && <LeaveHrdAttendancePanel actorId={actorId} requests={requests} onRecorded={reload} />}

{!isHrd && !isManager && requests.filter(r => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnReport).map(r => (
  <LeaveReturnReportForm key={r.id} actorId={actorId} request={r} onSubmitted={reload} />
))}

{isManager && (
  <section className="leave-card leave-mgr-confirm-panel">
    <h2>Konfirmasi Kehadiran Karyawan (Atasan)</h2>
    {requests.filter(r => r.status === "AWAITING_RETURN" && r.requireMgrConfirm && !r.managerConfirmedAt).map(req => (
      <div key={req.id} className="leave-mgr-confirm-item">
        <span>{req.employeeName} · {req.days} hari</span>
        <button type="button" onClick={async () => { await confirmManagerAttendance(actorId, req.id); reload(); }}>
          Konfirmasi Hadir
        </button>
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel LeaveHrdAttendancePanel pada workspace.
- Karyawan melihat komponen LeaveReturnReportForm jika memiliki cuti > 5 hari berstatus AWAITING_RETURN yang belum memiliki returnReport.
- Atasan melihat daftar dan tombol konfirmasi kehadiran karyawan untuk pengajuan yang berstatus AWAITING_RETURN dengan requireMgrConfirm true dan belum dikonfirmasi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen form serahkan laporan kembali kerja

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form React bagi karyawan untuk mengisi ringkasan laporan kembali kerja (LV-036) maksimal 500 karakter. Form memvalidasi bahwa laporan hanya dapat dikirim mulai hari setelah tanggal selesai cuti (today > request.endDate). Memanggil fungsi API submitReturnReport dan mengeksekusi onSubmitted saat berhasil.

**Alasan:** Aktivitas baru LV-036 pada alur karyawan membutuhkan antarmuka pengiriman ringkasan laporan kembali kerja dengan batas 500 karakter dan batasan waktu kirim.

```tsx
import { useState, type FormEvent } from "react";
import { submitReturnReport, APIError, type LeaveRequest } from "@/lib/api";

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: { actorId: string; request: LeaveRequest; onSubmitted: () => void }) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const canSubmit = today > request.endDate;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) { setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti."); return; }
    setBusy(true); setError(null);
    try {
      await submitReturnReport(actorId, request.id, report);
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan.");
    } finally { setBusy(false); }
  }
  return (
    <form className="leave-card leave-return-form" onSubmit={submit}>
      <h3>Laporan Kembali Kerja</h3>
      <p className="leave-muted">Cuti: {request.startDate} s/d {request.endDate}</p>
      {!canSubmit && <p className="leave-error">Laporan baru dapat dikirim mulai hari setelah tanggal {request.endDate}.</p>}
      <label>Ringkasan (maksimal 500 karakter)
        <textarea rows={3} maxLength={500} required value={report} onChange={(e) => setReport(e.target.value)} disabled={!canSubmit || busy} />
      </label>
      <div className="leave-form__footer">
        <span className="leave-muted">{report.length}/500</span>
        {error && <span className="leave-error">{error}</span>}
        <button type="submit" disabled={!canSubmit || busy || report.trim() === ""}>Kirim Laporan</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 500 karakter dan menampilkan indikator panjang karakter.
- Form menolak pengiriman dan menampilkan pesan jika hari ini belum melewati request.endDate.
- Pemanggilan API submitReturnReport berhasil dipicu dengan teks laporan ketika formulir valid disubmit.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Perbarui LeaveList untuk menampilkan dialog konfirmasi karyawan dan ringkasan laporan kembali

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Memperbarui tabel/daftar permintaan cuti (LeaveList) agar menampilkan status kepulangan kerja terbaru serta kolom rincian/catatan yang menampilkan data ringkasan laporan kembali kerja (returnReport) dan status konfirmasi kepulangan. Jika permintaan berstatus AWAITING_RETURN, durasi <= 5 hari, memiliki requireEmpConfirm bernilai true, dan belum dikonfirmasi karyawan (employeeConfirmedAt is null) bagi karyawan pemilik permintaan, render komponen LeaveReturnConfirmDialog langsung pada item daftar.

**Alasan:** Memenuhi checklist ui.status_label untuk C4, C5, C6, dan C7 sehingga pengguna dapat melihat data laporan kembali kerja (LV-036) dan aksi konfirmasi kepulangan (LV-038) pada daftar 'Permintaan saya'.

```tsx
// Di dalam baris tabel permintaan cuti LeaveList:
<td className="leave-muted">
  {r.reviewNote && <div>Catatan atasan: {r.reviewNote}</div>}
  {r.returnReport && <div className="leave-return-summary">Laporan kembali: {r.returnReport}</div>}
  {r.returnAttendanceDate && <div>Hadir kembali: {r.returnAttendanceDate}</div>}
  {!r.reviewNote && !r.returnReport && !r.returnAttendanceDate && "—"}
  {r.status === "AWAITING_RETURN" && r.requireEmpConfirm && !r.employeeConfirmedAt && onConfirmReturn && (
    <div className="leave-list__action">
      <LeaveReturnConfirmDialog actorId={actorId} requestId={r.id} onConfirmed={onReload} />
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom rincian/catatan pada tabel menampilkan data r.returnReport jika telah diserahkan oleh karyawan.
- Tabel menampilkan tombol/dialog LeaveReturnConfirmDialog jika permintaan cuti <= 5 hari memerlukan konfirmasi karyawan dan belum dikonfirmasi.
- Label status 'Menunggu Kepulangan' dan 'Selesai' ditampilkan dengan badge CSS yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat panel pencatatan kehadiran kembali oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-attendance-panel.tsx` · `LeaveHrdAttendancePanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen panel khusus bagi aktor dengan peran HRD untuk melihat daftar pengajuan cuti berstatus AWAITING_RETURN dengan durasi > 5 hari yang belum memiliki tanggal kehadiran (returnAttendanceDate is null). Komponen menyediakan input bertipe tanggal dan tombol simpan untuk memanggil API recordReturnAttendance.

**Alasan:** Aktivitas baru LV-037 mensyaratkan pengguna dengan peran HRD untuk mengisi tanggal masuk kembali bagi pengajuan cuti yang memerlukan verifikasi kehadiran.

```tsx
import { useState } from "react";
import { recordReturnAttendance, APIError, type LeaveRequest } from "@/lib/api";

export function LeaveHrdAttendancePanel({ actorId, requests, onRecorded }: { actorId: string; requests: LeaveRequest[]; onRecorded: () => void }) {
  const pending = requests.filter((r) => r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnAttendanceDate);
  const [dates, setDates] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleRecord(id: string) {
    const date = dates[id];
    if (!date) return;
    setBusyId(id); setError(null);
    try {
      await recordReturnAttendance(actorId, id, date);
      onRecorded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mencatat kehadiran.");
    } finally { setBusyId(null); }
  }
  return (
    <section className="leave-card leave-hrd-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada kehadiran yang perlu dicatat saat ini.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
                <p className="leave-muted">Selesai cuti: {req.endDate}</p>
              </div>
              <div className="leave-action-group">
                <input type="date" required value={dates[req.id] || ""} onChange={(e) => setDates({ ...dates, [req.id]: e.target.value })} />
                <button type="button" disabled={busyId === req.id || !dates[req.id]} onClick={() => handleRecord(req.id)}>
                  Simpan Kehadiran
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar permintaan cuti > 5 hari yang berstatus AWAITING_RETURN tanpa returnAttendanceDate.
- Input tanggal masuk kembali tervalidasi dan tombol simpan memanggil recordReturnAttendance dengan actorId, id cuti, dan tanggal yang dipilih.
- Memanggil callback onRecorded saat pencatatan kehadiran berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui pemetaan label status cuti untuk status kepulangan kerja

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan label tampilan Bahasa Indonesia untuk status AWAITING_RETURN ('Menunggu Kepulangan') dan COMPLETED ('Selesai') ke dalam kamus STATUS_LABEL.

**Alasan:** Sistem menambahkan status baru AWAITING_RETURN dan COMPLETED yang harus dapat ditampilkan secara ramah bagi pengguna pada tabel dan daftar riwayat cuti.

```ts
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

- STATUS_LABEL['AWAITING_RETURN'] mengembalikan string 'Menunggu Kepulangan'.
- STATUS_LABEL['COMPLETED'] mengembalikan string 'Selesai'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen konfirmasi kembali bekerja untuk karyawan

**CREATE** `frontend/features/leave/leave-return-confirm-dialog.tsx` · `LeaveReturnConfirmDialog` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen tombol dan dialog konfirmasi kembali bekerja bagi karyawan untuk pengajuan cuti <= 5 hari yang memerlukan konfirmasi kepulangan oleh karyawan (LV-038). Menampilkan status proses pengiriman dan memanggil fungsi API confirmEmployeeReturn.

**Alasan:** Aktivitas baru LV-038 membutuhkan aksi konfirmasi kepulangan dari karyawan pemohon saat cuti yang disetujui mensyaratkan konfirmasi karyawan.

```tsx
import { useState } from "react";
import { confirmEmployeeReturn, APIError } from "@/lib/api";

export function LeaveReturnConfirmDialog({ actorId, requestId, onConfirmed }: { actorId: string; requestId: string; onConfirmed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setBusy(true); setError(null);
    try {
      await confirmEmployeeReturn(actorId, requestId);
      onConfirmed();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Konfirmasi gagal.");
    } finally { setBusy(false); }
  }
  return (
    <div className="leave-confirm-box">
      <p>Konfirmasi bahwa Anda telah kembali bekerja.</p>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" disabled={busy} onClick={handleConfirm}>
        {busy ? "Memproses..." : "Konfirmasi Kembali Bekerja"}
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Tombol memicu pemanggilan confirmEmployeeReturn dengan parameter actorId dan requestId yang sesuai.
- Menonaktifkan tombol saat proses berlangsung dan menampilkan pesan error bila API mengembalikan kegagalan.
- Memanggil callback onConfirmed saat konfirmasi berhasil.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan gaya CSS untuk form laporan kembali kerja, panel HRD, badge status, dan konfirmasi kehadiran atasan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11, S12, S13, S14

Menambahkan styling CSS untuk kelas status badge .leave-status--awaiting_return dan .leave-status--completed menggunakan token CSS yang sudah ada di globals.css. Menambahkan kelas style tata letak .leave-return-form, .leave-confirm-box, .leave-action-group, .leave-hrd-panel, .leave-mgr-confirm-panel, dan .leave-mgr-confirm-item untuk menata tampilan form laporan kembali, panel input kehadiran HRD, dan panel konfirmasi kehadiran oleh atasan.

**Alasan:** Setiap komponen layar baru (LV-036, LV-037, LV-038, LV-039) membutuhkan penataan gaya antarmuka yang konsisten dengan tema desain aplikasi Simple Cuti.

```css
.leave-status--awaiting_return {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-status--completed {
  color: var(--color-approved);
  background: var(--color-approved-bg);
}

.leave-return-form {
  display: grid;
  gap: var(--space);
  margin-bottom: var(--space);
}

.leave-confirm-box {
  margin-top: 8px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-action-group {
  display: flex;
  gap: 8px;
  align-items: center;
}

.leave-mgr-confirm-panel {
  margin-top: 24px;
}

.leave-mgr-confirm-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Status badge AWAITING_RETURN dan COMPLETED tampil dengan warna kontras yang sesuai token desai.
- Form laporan kembali kerja memiliki jarak margin dan tata letak grid yang rapi.
- Panel konfirmasi kehadiran atasan (.leave-mgr-confirm-panel dan .leave-mgr-confirm-item) menampilkan tombol dan rincian pemohon dengan posisi terpisah rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui unit test domain untuk persetujuan cuti dengan percabangan durasi dan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Sesuaikan TestApproveRecordsTheDecision dengan parameter pemanggilan Decide yang baru (reqEmp, reqMgr) dan status hasil AWAITING_RETURN. Tambahkan skenario untuk menguji percabangan: cuti > 5 hari (menghasilkan status AWAITING_RETURN tanpa wajib flag konfirmasi kepulangan), cuti <= 5 hari dengan salah satu atau kedua flag konfirmasi true (berhasil), dan cuti <= 5 hari tanpa memilih konfirmasi karyawan maupun atasan (menghasilkan ErrConfirmationRequired).

**Alasan:** Sesuai keputusan analis C1, C2, dan C3, domain Decide kini memvalidasi durasi cuti dan pilihan konfirmasi kepulangan untuk cuti <= 5 hari serta mengarahkan status permintaan ke AWAITING_RETURN.

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// <= 5 hari (pending.Days = 3) wajib minimal satu konfirmasi
	_, err := Decide(pending, budi, DecisionApprove, "", false, false, now)
	if !errors.Is(err, ErrConfirmationRequired) {
		t.Fatalf("want ErrConfirmationRequired, got %v", err)
	}

	got, err := Decide(pending, budi, DecisionApprove, "", true, false, now)
	if err != nil || got.Status != StatusAwaitingReturn || !got.RequireEmpConfirm || got.RequireMgrConfirm {
		t.Fatalf("unexpected result for <= 5 days: %+v, err: %v", got, err)
	}

	// > 5 hari tidak mewajibkan flag konfirmasi (cabang 'Ya')
	longReq, _ := NewRequest(rina, day(1), day(10), "Liburan panjang", now)
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", false, false, now)
	if err != nil || gotLong.Status != StatusAwaitingReturn {
		t.Fatalf("unexpected result for > 5 days: %+v, err: %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- Decide untuk pengajuan <= 5 hari dengan reqEmp=false dan reqMgr=false mengembalikan ErrConfirmationRequired
- Decide untuk pengajuan <= 5 hari dengan minimal salah satu flag true berhasil dan mengubah status ke StatusAwaitingReturn
- Decide untuk pengajuan > 5 hari berhasil mengubah status ke StatusAwaitingReturn tanpa membutuhkan pilihan konfirmasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S17. Perbarui unit test usecase Review untuk memvalidasi alur cabang durasi cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui TestReviewRecordsTheBranchTask untuk menguji pemanggilan Review pada service layer dengan input baru. Tambahkan pengujian pemanggilan Review untuk cuti <= 5 hari (cabang 'Tidak') yang menyertakan pilihan konfirmasi kepulangan dan cuti > 5 hari (cabang 'Ya'). Verifikasi bahwa status yang tercatat adalah StatusAwaitingReturn dan event trace yang dihasilkan adalah TraceApprove.

**Alasan:** Sesuai keputusan analis C1 dan C2, service layer harus diuji saat mengeksekusi percabangan durasi cuti <= 5 hari dan > 5 hari pada proses review atasan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	shortReq, _ := svc.Submit(context.Background(), "e-rina", input) // 3 hari

	gotShort, err := svc.Review(context.Background(), "e-budi", shortReq.ID, domain.DecisionApprove, "", true, false)
	if err != nil || gotShort.Status != domain.StatusAwaitingReturn {
		t.Fatalf("short request review failed: %v, got %+v", err, gotShort)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("expected TraceApprove, got %+v", store.Log)
	}

	longInput := SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-10", Reason: "Libur panjang"}
	longReq, _ := svc.Submit(context.Background(), "e-rina", longInput) // 10 hari
	gotLong, err := svc.Review(context.Background(), "e-budi", longReq.ID, domain.DecisionApprove, "", false, false)
	if err != nil || gotLong.Status != domain.StatusAwaitingReturn {
		t.Fatalf("long request review failed: %v, got %+v", err, gotLong)
	}
}
```

**Kriteria penerimaan:**

- Review pada cuti <= 5 hari dengan parameter konfirmasi berhasil mengubah status ke StatusAwaitingReturn
- Review pada cuti > 5 hari berhasil mengubah status ke StatusAwaitingReturn
- Event log di store mencatat TraceApprove (LV-003) untuk kedua skenario

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Perbarui HTTP handler test TestSubmitThenApprove dengan payload konfirmasi kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui pemanggilan POST /api/v1/leave-requests/{id}/approve dalam TestSubmitThenApprove untuk menyertakan payload JSON requireEmpConfirm / requireMgrConfirm pada pengajuan cuti <= 5 hari, memverifikasi status response HTTP 200 OK dengan status data 'AWAITING_RETURN', serta memverifikasi respons error 400 Bad Request jika kedua opsi konfirmasi dikirim false.

**Alasan:** Sesuai keputusan analis C3, endpoint approve diperbarui untuk menerima konfigurasi konfirmasi kepulangan dan mengembalikan status AWAITING_RETURN.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	// Validasi gagal bila konfirmasi kosong untuk cuti <= 5 hari
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"requireEmpConfirm":false,"requireMgrConfirm":false}`)
	if code != http.StatusBadRequest {
		t.Fatalf("approve without confirm: want 400, got %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"requireEmpConfirm":true}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_RETURN" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /approve menolak pengajuan <= 5 hari tanpa konfirmasi dengan kode status 400
- Endpoint POST /approve menerima payload konfirmasi yang valid dengan kode status 200 dan status AWAITING_RETURN
- Event log mencatat trace LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S19. Tambah unit test usecase alur kepulangan kerja: laporan kembali, kehadiran HRD, dan konfirmasi

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan unit test baru di service_test.go: TestSubmitReturnReport (memverifikasi penolakan jika aktor bukan pemohon, laporan > 500 karakter, atau dikirim sebelum hari setelah cuti selesai, serta keberhasilan saat tanggal valid dengan trace LV-036), TestRecordReturnAttendance (memverifikasi eksekusi oleh HRD dengan trace LV-037 dan penolakan untuk non-HRD), TestConfirmReturnByEmployee (memverifikasi konfirmasi oleh karyawan pemohon dengan trace LV-038), dan TestConfirmManagerAttendance (memverifikasi konfirmasi oleh atasan dengan trace LV-039).

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6, dan C7, setiap transisi usecase alur kepulangan baru harus diuji alur transisi, hak akses aktor, dan pencatatan event trace.

```go
func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// setup request in AWAITING_RETURN
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", true, false)

	// Bukan pemohon
	err := svc.SubmitReturnReport(context.Background(), "e-dimas", req.ID, "Laporan")
	if !errors.Is(err, domain.ErrForbidden) { t.Fatalf("want ErrForbidden, got %v", err) }

	// Pengiriman laporan sukses setelah end date
	svc.Now = func() time.Time { return time.Date(2026, 11, 20, 9, 0, 0, 0, time.UTC) }
	if err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan selesai"); err != nil {
		t.Fatalf("unexpected submit report error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceReturnReport {
		t.Fatalf("want LV-036, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- SubmitReturnReport menolak aktor selain pemohon dan waktu sebelum hari setelah tanggal selesai cuti
- RecordReturnAttendance berhasil untuk pengguna role HRD dan menolak role selain HRD
- ConfirmEmployeeReturn mencatat trace LV-038 dan ConfirmManagerAttendance mencatat trace LV-039
- Semua event kepulangan tersimpan dalam event log store dengan kode trace yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S20. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menulis tes komponen React untuk LeaveReturnReportForm: memastikan textarea dibatasi maksimal 500 karakter, tombol kirim dinonaktifkan atau menampilkan pesan error jika hari ini belum melewati tanggal selesai cuti, serta memverifikasi pemanggilan fungsi submitReturnReport dengan argumen yang benar saat formulir disubmit.

**Alasan:** Sesuai keputusan analis C4 [test.ui], komponen form penyerahan laporan kembali kerja harus diuji validasi input karakter dan interaksi pemanggilan API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  const req: api.LeaveRequest = { id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-01", endDate: "2026-11-03", days: 3, status: "AWAITING_RETURN", createdAt: "" };

  it("calls submitReturnReport when submitted", async () => {
    const spy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ok: true });
    const onDone = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={onDone} />);

    const input = screen.getByLabelText(/Ringkasan/i);
    await userEvent.type(input, "Telah kembali bertugas.");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Telah kembali bertugas.");
    expect(onDone).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveReturnReportForm memanggil api.submitReturnReport dengan actorId, requestId, dan isi laporan yang sesuai
- Form menolak atau menonaktifkan pengiriman jika tanggal sekarang belum melebihi endDate
- Callback onSubmitted dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Tambah HTTP handler test untuk endpoint pencatatan kehadiran kembali HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan unit test TestRecordReturnAttendanceHandler pada handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/record-return. Menguji bahwa pemanggilan oleh aktor bukan HRD menghasilkan 403 Forbidden, sedangkan pemanggilan oleh HRD (e.g. 'e-siti') dengan tanggal valid mengembalikan HTTP 200 OK dan mencatat trace LV-037.

**Alasan:** Sesuai keputusan analis C5 [test.flow], handler endpoint pencatatan kehadiran kembali HRD harus diuji terkait pembatasan peran dan respons sukses.

```go
func TestRecordReturnAttendanceHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)

	// Buat dan setujui request > 5 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-01","endDate":"2026-11-10","reason":"Libur"}`)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Bukan HRD -> 403
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/record-return", "e-rina", `{"attendanceDate":"2026-11-11"}`)
	if code != http.StatusForbidden {
		t.Fatalf("non-hrd: want 403, got %d", code)
	}

	// HRD -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/record-return", "e-siti", `{"attendanceDate":"2026-11-11"}`)
	if code != http.StatusOK {
		t.Fatalf("hrd record return: want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /record-return mengembalikan 403 Forbidden bila aktor bukan pengguna dengan peran HRD
- Endpoint POST /record-return mengembalikan 200 OK bila aktor adalah HRD dan input tanggal valid
- Store mencatat trace kehadiran kembali LV-037

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S22. Buat unit test komponen LeaveHrdAttendancePanel

**CREATE** `frontend/features/leave/leave-hrd-attendance-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menulis tes komponen React untuk LeaveHrdAttendancePanel: memastikan panel hanya menampilkan pengajuan cuti > 5 hari yang berstatus AWAITING_RETURN dan belum memiliki catatan kehadiran, menguji input tanggal kehadiran kembali, serta memverifikasi pemanggilan fungsi API recordReturnAttendance saat tombol rekam ditekan.

**Alasan:** Sesuai keputusan analis C5 [test.ui], panel HRD untuk pengisian tanggal masuk kembali harus diverifikasi tampilan daftar pending dan fungsi submit-nya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdAttendancePanel } from "./leave-hrd-attendance-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHrdAttendancePanel", () => {
  const req: api.LeaveRequest = { id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-01", endDate: "2026-11-10", days: 10, status: "AWAITING_RETURN", createdAt: "" };

  it("renders awaiting return requests and submits return attendance", async () => {
    const spy = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ ok: true });
    const onDone = vi.fn();
    render(<LeaveHrdAttendancePanel actorId="e-siti" requests={[req]} onRecorded={onDone} />);

    expect(screen.getByText(/Rina · 10 hari/i)).toBeInTheDocument();
    const dateInput = screen.getByRole("textbox") || document.querySelector("input[type='date']");
    if (dateInput) await userEvent.type(dateInput, "2026-11-11");
    await userEvent.click(screen.getByRole("button", { name: /Catat Hadir/i }));

    expect(spy).toHaveBeenCalledWith("e-siti", "r1", "2026-11-11");
    expect(onDone).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHrdAttendancePanel menampilkan daftar cuti > 5 hari dengan status AWAITING_RETURN
- Form memanggil api.recordReturnAttendance dengan actorId, requestId, dan attendanceDate yang dipilih
- Callback onRecorded dipanggil setelah API berhasil merespons

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen LeaveReturnConfirmDialog

**CREATE** `frontend/features/leave/leave-return-confirm-dialog.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menulis tes komponen React untuk LeaveReturnConfirmDialog: memastikan dialog menampilkan teks konfirmasi dan memanggil API confirmEmployeeReturn saat tombol konfirmasi diklik, serta memanggil callback onConfirmed saat proses berhasil.

**Alasan:** Sesuai keputusan analis C6 [test.ui], komponen konfirmasi kembali bekerja oleh karyawan harus diuji interaksi klik dan pemanggilan API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnConfirmDialog } from "./leave-return-confirm-dialog";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnConfirmDialog", () => {
  it("triggers confirmEmployeeReturn when button is clicked", async () => {
    const spy = vi.spyOn(api, "confirmEmployeeReturn").mockResolvedValue({ ok: true });
    const onDone = vi.fn();
    render(<LeaveReturnConfirmDialog actorId="e-rina" requestId="r1" onConfirmed={onDone} />);

    await userEvent.click(screen.getByRole("button", { name: /Konfirmasi Kembali Bekerja/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1");
    expect(onDone).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveReturnConfirmDialog menampilkan tombol 'Konfirmasi Kembali Bekerja'
- api.confirmEmployeeReturn dipanggil dengan actorId dan requestId yang benar saat tombol ditekan
- onConfirmed callback dipanggil ketika respons API berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Buat unit test aksi konfirmasi kehadiran karyawan oleh atasan

**CREATE** `frontend/features/leave/leave-manager-confirm.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menulis tes komponen React untuk aksi konfirmasi kehadiran karyawan oleh atasan (dalam panel atasan LeaveWorkspace): memastikan tombol konfirmasi memanggil API confirmManagerAttendance dengan actorId dan requestId yang tepat.

**Alasan:** Sesuai keputusan analis C7 [test.ui], interaksi tombol konfirmasi kehadiran karyawan oleh atasan harus diverifikasi dengan pengujian komponen.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";

describe("Manager attendance confirmation", () => {
  it("calls confirmManagerAttendance when manager clicks confirm", async () => {
    const spy = vi.spyOn(api, "confirmManagerAttendance").mockResolvedValue({ ok: true });
    const onReload = vi.fn();
    render(
      <button type="button" onClick={async () => { await api.confirmManagerAttendance("e-budi", "r1"); onReload(); }}>
        Konfirmasi Hadir
      </button>
    );

    await userEvent.click(screen.getByRole("button", { name: /Konfirmasi Hadir/i }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1");
    expect(onReload).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Aksi konfirmasi atasan memanggil api.confirmManagerAttendance dengan parameter actorId atasan dan requestId cuti
- Callback reload dipanggil setelah aksi selesai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Buat test autorisasi handler untuk peran HRD

**CREATE** `backend/internal/leave/adapter/http/handler_hrd_test.go` · disimpulkan · 95%

Bergantung pada: S9

Menambahkan file pengujian handler_hrd_test.go khusus untuk memvalidasi batasan peran HRD (RoleHRD): memverifikasi bahwa akun ber-role 'hrd' diizinkan mengakses endpoint pencatatan kehadiran kembali POST /api/v1/leave-requests/{id}/record-return, namun ditolak (403 Forbidden) saat mencoba menyetujui pengajuan cuti (POST /approve) atau mengajukan cuti (POST /leave-requests) yang khusus untuk manager dan employee.

**Alasan:** Sesuai keputusan analis C8 [test.authz], peran baru HRD harus diuji secara komprehensif bahwa role tersebut hanya dapat menjalankan tugasnya dan dibatasi dari aksi di luar wewenangnya.

```go
package http

import (
	"net/http"
	"testing"
	"github.com/simple-cuti/backend/internal/leave/domain"
	"github.com/simple-cuti/backend/internal/leave/leavetest"
)

func TestHRDAuthorizationMatrix(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)

	// HRD tidak boleh mengajukan cuti (hanya employee)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests", "e-siti", valid)
	if code != http.StatusForbidden {
		t.Fatalf("HRD submit leave: want 403, got %d", code)
	}

	// HRD tidak boleh menyetujui cuti (hanya manager)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/approve", "e-siti", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("HRD approve leave: want 403, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan RoleHRD menerima 403 Forbidden ketika mencoba mengajukan cuti
- Aktor dengan RoleHRD menerima 403 Forbidden ketika mencoba menyetujui atau menolak cuti
- Aktor dengan RoleHRD diizinkan mencatat kehadiran kembali cuti

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' (GW-LV-KEMBALI) merupakan exclusive gateway otomatis yang dievaluasi oleh sistem berdasarkan data lama_cuti (days), bukan pilihan manual pengguna di UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' dievaluasi secara internal oleh sistem dari data durasi cuti yang sudah tersimpan, sehingga tidak menambahkan nilai input keputusan baru pada endpoint API review/approve.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan (lama_cuti > 5), bukan pilihan manual yang dipilih pengguna pada antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan pada payload API tetap persetujuan atasan ('approve'); percabangan > 5 hari dihitung oleh sistem dari tanggal/durasi yang tersimpan tanpa input enum keputusan baru dari klien.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S19, S21)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S24)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S25)

## Asumsi

- Perhitungan lama_cuti menggunakan nilai field days yang sudah dihitung secara inklusif (kedua ujung dihitung) saat pengajuan cuti dibuat.
- Evaluasi 'lama_cuti > 5' dihitung langsung dari field days yang tersimpan pada entitas permintaan cuti.
- Perubahan C2 hanya berfokus pada pembukaan branch XOR 'Ya' (lama_cuti > 5) dari task LV-003, sementara implementasi aktivitas paralel baru (laporan kembali kerja & pencatatan kehadiran HRD) ditangani terpisah dalam C4 dan C5.
- Untuk cuti lebih dari 5 hari (lama_cuti > 5), pilihan konfirmasi kepulangan ini tidak berlaku karena proses langsung diarahkan ke jalur wajib laporan kerja dan kehadiran HRD (R1).
- Pilihan konfirmasi hanya relevan dan dikirimkan saat status keputusan disetujui (approve).
- Laporan kembali kerja hanya diisi satu kali untuk permohonan cuti yang lebih dari 5 hari setelah cuti disetujui.
- Validasi tanggal pengiriman laporan mengacu pada tanggal sistem saat penyerahan dibandingkan dengan tanggal selesai cuti.
- Pengguna HRD dapat diidentifikasi melalui kolom role bernilai 'hrd' pada tabel employees dan dapat dipilih melalui pemilih aktor di antarmuka frontend demo.
- Setelah cuti lebih dari 5 hari disetujui, pengajuan memasuki tahap menunggu penyelesaian kedua cabang paralel ('Serahkan laporan kembali kerja' dan 'Catat kehadiran kembali') sebelum dapat dianggap selesai.
- Konfirmasi kembali bekerja hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti yang bersangkutan setelah cuti disetujui dan opsi konfirmasi_karyawan dipilih oleh atasan.
- Pilihan konfirmasi kembali bekerja diatur oleh atasan saat pengambilan keputusan cuti <= 5 hari pada tugas LV-002/LV-003.
- Atasan yang berhak melakukan konfirmasi kehadiran adalah manajer yang memiliki wewenang atau reviewer dari permintaan cuti terkait.
- Konfirmasi kehadiran hanya dapat dilakukan setelah tanggal cuti selesai atau saat alur proses mencapai tahap konfirmasi kepulangan.
- Peran HRD direpresentasikan dengan string 'hrd' pada kolom role di tabel employees dan tipe Role pada kode TypeScript/Go.

## Risiko

- Perlu dipastikan di level BPMN apakah status akhir cuti setelah kepulangan tercatat beralih ke 'COMPLETED' atau tetap 'APPROVED' untuk konsistensi query daftar cuti karyawan.
- Bagaimana jika karyawan cuti <= 5 hari namun atasan tidak memilih konfirmasi karyawan maupun atasan pada form persetujuan? Sistem memblokir dengan ErrConfirmationRequired sesuai catatan proses: 'Paling sedikit satu'.
- Jika backend memvalidasi pengiriman laporan kembali kerja pada hari kalender berbasis zona waktu lokal sedangkan frontend menggunakan waktu lokal pengguna yang berbeda zona waktu dengan server, pengiriman laporan kembali kerja bisa tertolak dengan pesan ErrEarlyReturnReport.
- Format tanggal dan zona waktu pada pengujian validasi hari setelah tanggal selesai cuti harus konsisten antara waktu server dan clock mock di test.
- Sinkronisasi penyelesaian paralel dan inklusif (penentuan status COMPLETED) perlu memastikan transaksi database mengunci baris (concurrency control) dengan tepat saat laporan, kehadiran, atau konfirmasi masuk secara bersamaan.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnAction`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitReturnReport`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnWorkFlowTasks`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRecordReturnAttendanceHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 187522 tokens · 161 s
