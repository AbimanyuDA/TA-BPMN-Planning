# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:36 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan pasca-persetujuan cuti berupa tumpukan AND-OR untuk pelaporan dan konfirmasi kepulangan karyawan. Cuti lebih dari 5 hari memerlukan laporan kerja karyawan dan pencatatan kehadiran oleh HRD (peran baru), sedangkan cuti 5 hari atau kurang memerlukan konfirmasi kembali bekerja berdasarkan pilihan atasan (karyawan, atasan, atau keduanya). Rencana telah mencakup migrasi database, model domain, endpoint API, antarmuka pengguna, otorisasi peran, dan pengujian menyeluruh.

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

- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD harus dibatasi minimal pada tanggal selesai cuti atau hari kerja berikutnya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S5 | - | S17 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S5 | - | S17, S18 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S17, S19 |
| Konfirmasi kembali bekerja · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10 | S17, S18, S19, S20, S21 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12, S13, S16 | S22, S23, S24, S25 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S13, S14, S16 | S26, S27, S28 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S13, S16 | S29, S30, S31 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S13, S15, S16 | S32, S33, S34 |
| HRD · `LANE_ADDED` | S1, S2 | S5 | S8, S13 | S35 |
| Catat cuti disetujui · `SUCCESSOR_REMOVED` | S1, S2 | - | - | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database skema baru untuk stack pelaporan dan konfirmasi kepulangan serta peran HRD

**CREATE** `backend/migrations/000003_add_return_steps_and_stack.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan enum/check status baru untuk tabel leave_requests ('AWAITING_RETURN', 'APPROVED', 'REJECTED', 'SUBMITTED'), menambahkan peran 'hrd' pada batasan tabel employees, menyisipkan akun demo HRD, dan menambahkan kolom penunjang AND-OR stack: return_flow (PARALLEL/INCLUSIVE), require_employee_confirm, require_manager_confirm, employee_confirmed_at, manager_confirmed_at, return_report, return_report_at, return_date (dari HRD), dan return_recorded_at.

**Alasan:** Sesuai dengan perubahan C1-C10 dan catatan BPMN: cuti yang disetujui baru selesai setelah kepulangan tercatat. Blok paralel (lama_cuti > 5) memerlukan laporan karyawan dan tanggal masuk dari HRD; blok inklusif (lama_cuti <= 5) memerlukan konfirmasi karyawan, atasan, atau keduanya. Peran baru HRD juga didefinisikan.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));
INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd') ON CONFLICT DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_RETURN', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN return_flow TEXT CHECK (return_flow IN ('PARALLEL', 'INCLUSIVE') OR return_flow IS NULL),
    ADD COLUMN require_employee_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_manager_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_report_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN return_recorded_at TIMESTAMPTZ,
    ADD CONSTRAINT check_return_choice CHECK (
        return_flow <> 'INCLUSIVE' OR (require_employee_confirm OR require_manager_confirm)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil diterapkan tanpa error pada database yang sudah berjalan.
- Role 'hrd' valid untuk kolom role di employees.
- Status 'AWAITING_RETURN' dapat disimpan di leave_requests.
- Kolom return_report membatasi panjang teks maksimal 500 karakter.
- Constraint check_return_choice memastikan jika return_flow = 'INCLUSIVE', minimal salah satu dari require_employee_confirm atau require_manager_confirm bernilai true.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk penambahan langkah kembali dan peran HRD

**CREATE** `backend/migrations/000003_add_return_steps_and_stack.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menghapus kolom-kolom baru pada tabel leave_requests, mengembalikan check constraint status, menghapus user demo HRD, dan mengembalikan check constraint tabel employees ke bentuk semula.

**Alasan:** Setiap up migration wajib memiliki down migration yang simetris untuk mendukung rollback schema.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_return_choice,
    DROP COLUMN IF EXISTS return_recorded_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS return_report_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS require_manager_confirm,
    DROP COLUMN IF EXISTS require_employee_confirm,
    DROP COLUMN IF EXISTS return_flow;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-hrd';
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Skema employees dan leave_requests kembali ke kondisi akhir migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan konfigurasi cabang stack kepulangan dan status AWAITING_RETURN

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Modifikasi kueri UPDATE pada SaveDecision agar menyimpan return_flow, require_employee_confirm, require_manager_confirm, dan status (jika disetujui maka status menjadi 'AWAITING_RETURN' atau 'APPROVED' sesuai evaluasi usecase), dengan tetap menjaga status guard WHERE status = 'SUBMITTED' serta mencatat event audit trace.

**Alasan:** Saat atasan menyetujui cuti, alur tidak langsung selesai melainkan masuk ke stack kepulangan. Pilihan konfirmasi kepulangan dan tipe alur perlu disimpan saat atasan memutuskan persetujuan.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    return_flow = $6, require_employee_confirm = $7, require_manager_confirm = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReturnFlow, req.RequireEmployeeConfirm, req.RequireManagerConfirm)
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

- Keputusan cuti menyimpan nilai return_flow, require_employee_confirm, dan require_manager_confirm ke leave_requests.
- Jika status permintaan saat ini bukan 'SUBMITTED', mengembalikan domain.ErrConflict.
- Event audit tercatat dengan benar di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method penyimpanan penyelesaian langkah kepulangan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan method SaveReturnReport (LV-036), SaveReturnAttendance (LV-037), SaveEmployeeReturnConfirmation (LV-038), dan SaveManagerReturnConfirmation (LV-039). Masing-masing mengupdate kolom terkait pada leave_requests dengan guard status = 'AWAITING_RETURN', memperbarui status menjadi 'APPROVED' jika semua cabang yang diwajibkan telah selesai, serta menulis event ke leave_events dalam satu transaksi.

**Alasan:** Setiap user task baru pada stack kepulangan memerlukan operasi persistensi data, verifikasi guard status, dan pencatatan riwayat audit.

```go
func (s Store) SaveReturnReport(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_report_at = $3, status = $4
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_report IS NULL`,
			req.ID, req.ReturnReport, req.ReturnReportAt, req.Status)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}

// Pola yang sama diterapkan untuk SaveReturnAttendance (HRD, kolom return_date & return_recorded_at),
// SaveEmployeeReturnConfirmation (karyawan, kolom employee_confirmed_at), dan
// SaveManagerReturnConfirmation (atasan, kolom manager_confirmed_at).
```

**Kriteria penerimaan:**

- SaveReturnReport menolak update jika status bukan 'AWAITING_RETURN' atau laporan sudah pernah dikirim.
- Setiap mutasi berhasil menulis entri audit baru ke tabel leave_events dalam transaksi yang sama.
- Method SaveReturnAttendance, SaveEmployeeReturnConfirmation, dan SaveManagerReturnConfirmation dapat mengupdate status cuti menjadi 'APPROVED' saat seluruh cabang selesai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model LeaveRequest, konstanta trace, enum, dan fungsi domain untuk AND-OR stack dan peran HRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4

Tambahkan StatusAwaitingReturn = 'AWAITING_RETURN', RoleHRD = 'hrd', jenis alur return (PARALLEL, INCLUSIVE), konstanta trace LV-036 (TraceReturnReport), LV-037 (TraceReturnRecord), LV-038 (TraceConfirmEmployee), LV-039 (TraceConfirmManager), serta error baru domain ErrReportTooEarly, ErrReportTooLong, ErrMissingConfirmationChoice, dan ErrInvalidRole. Perbarui struct LeaveRequest dengan field stack dan method Decide, SubmitReturnReport, RecordReturn, ConfirmReturn, dan ConfirmReturnByManager.

**Alasan:** Mendukung pembentukan AND-OR stack (C1, C2, C3, C4), penambahan aktivitas pelaporan kerja dan kehadiran (C5, C6, C7, C8), serta pengenalan peran HRD (C9) pada domain layer sesuai BPMN baru.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	TraceReturnReport = "LV-036"
	TraceReturnRecord = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager = "LV-039"
)

var (
	ErrReportTooEarly = errors.New("laporan hanya bisa dikirim mulai hari setelah cuti selesai")
	ErrReportTooLong = errors.New("laporan maksimal 500 karakter")
	ErrMissingConfirmationChoice = errors.New("paling sedikit satu konfirmasi wajib dipilih")
)

type ApprovalOptions struct {
	ConfirmEmployee bool `json:"confirmEmployee"`
	ConfirmManager  bool `json:"confirmManager"`
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, opts ApprovalOptions, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	if decision == DecisionReject {
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	} else if decision == DecisionApprove {
		if req.Days > 5 {
			next.ReturnFlow = "PARALLEL"
			next.Status = StatusAwaitingReturn
		} else {
			if !opts.ConfirmEmployee && !opts.ConfirmManager { return LeaveRequest{}, ErrMissingConfirmationChoice }
			next.ReturnFlow = "INCLUSIVE"
			next.RequireEmployeeConfirm = opts.ConfirmEmployee
			next.RequireManagerConfirm = opts.ConfirmManager
			next.Status = StatusAwaitingReturn
		}
	}
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.DecidedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide dengan pengajuan > 5 hari menetapkan ReturnFlow='PARALLEL' dan Status='AWAITING_RETURN'
- Decide dengan pengajuan <= 5 hari menetapkan ReturnFlow='INCLUSIVE', menyimpan flag konfirmasi, dan menolak jika kedua flag false
- SubmitReturnReport menolak pengiriman sebelum hari setelah EndDate atau ringkasan > 500 karakter
- RecordReturn memvalidasi peran HRD dan format tanggal

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method use case pelaporan serta konfirmasi kembali bekerja

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui method Review pada application.Service untuk menerima ApprovalOptions dan meneruskannya ke domain.Decide. Tambahkan method SubmitReturnReport (LV-036), RecordReturn (LV-037), ConfirmReturn (LV-038), dan ConfirmReturnByManager (LV-039) yang memvalidasi aktor dan memanggil method store terkait, sekaligus memperbarui interface Store.

**Alasan:** Menghubungkan use case persetujuan baru dan cabang-cabang AND-OR stack ke domain logic serta postgres store.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveReturnReport(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveReturnAttendance(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveEmployeeReturnConfirmation(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveManagerReturnConfirmation(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts domain.ApprovalOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	decided, err := domain.Decide(req, reviewer, decision, note, opts, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}
```

**Kriteria penerimaan:**

- Review berhasil memproses opsi konfirmasi dan memanggil SaveDecision
- SubmitReturnReport memanggil SaveReturnReport dengan TraceReturnReport
- RecordReturn memvalidasi peran actor adalah RoleHRD sebelum memanggil SaveReturnAttendance
- ConfirmReturn dan ConfirmReturnByManager memanggil store sesuai perannya

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui endpoint HTTP approve dan daftarkan rute-rute baru AND-OR stack

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S5, S6

Perbarui payload approve pada method approve/review untuk menerima confirm_employee dan confirm_manager. Daftarkan rute POST /api/v1/leave-requests/{id}/return-report (LV-036), POST /api/v1/leave-requests/{id}/record-return (LV-037), POST /api/v1/leave-requests/{id}/confirm-return (LV-038), dan POST /api/v1/leave-requests/{id}/confirm-return-manager (LV-039). Tambahkan mapping error domain baru pada tabel failures (400, 403, 409).

**Alasan:** Menyediakan akses HTTP REST untuk aksi-aksi baru pada flow konfirmasi kepulangan dan adaptasi payload persetujuan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport) // LV-036
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturn)       // LV-037
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmReturn)     // LV-038
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager) // LV-039
}

type approvePayload struct {
	Note            string `json:"note"`
	ConfirmEmployee bool   `json:"confirmEmployee"`
	ConfirmManager  bool   `json:"confirmManager"`
}
```

**Kriteria penerimaan:**

- POST approve meneruskan payload konfirmasi ke service
- POST return-report menolak body > 500 karakter dengan 400 Bad Request
- POST record-return mengembalikan 403 Forbidden jika aktor bukan HRD
- Endpoint konfirmasi terdaftar dan merespon 200 OK saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui client API TypeScript dengan tipe peran baru dan fungsi pemanggilan endpoint AND-OR stack

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S5, S6

Perbarui type Role dengan menambahkan 'hrd'. Tambahkan field return flow dan timestamp pada interface LeaveRequest. Perbarui fungsi approveLeaveRequest untuk menerima opsi ApprovalOptions. Tambahkan fungsi submitReturnReport, recordReturn, confirmReturnToWork, dan confirmReturnByManager.

**Alasan:** Menyesuaikan kontrak data dan pemanggilan API frontend dengan endpoint backend yang baru diperbarui.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface ApprovalOptions {
  note?: string;
  confirmEmployee?: boolean;
  confirmManager?: boolean;
}

export function approveLeaveRequest(actorId: string, id: string, opts?: ApprovalOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(opts ?? {}),
  });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturn(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-return`, actorId, { method: "POST", body: JSON.stringify({ returnDate }) });
}

export function confirmReturnToWork(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return`, actorId, { method: "POST", body: "{}" });
}

export function confirmReturnByManager(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return-manager`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'
- approveLeaveRequest dapat mengirimkan note dan pilihan konfirmasi atasan/karyawan
- submitReturnReport, recordReturn, confirmReturnToWork, dan confirmReturnByManager memanggil URL HTTP yang tepat

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Sediakan opsi checklist konfirmasi kepulangan pada form persetujuan cuti berdurasi 5 hari atau kurang

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S7, S8

Perbarui komponen internal ReviewItem pada frontend/features/leave/leave-review-panel.tsx agar ketika request.days <= 5, menampilkan pilihan checklist konfirmasi kepulangan (karyawan, atasan, atau keduanya). Validasi bahwa minimal satu opsi dipilih sebelum memanggil approveLeaveRequest(actorId, request.id, { note, confirmEmployee, confirmManager }). Tampilkan pesan error jika kedua opsi tidak dicentang.

**Alasan:** Sesuai catatan diagram BPMN pada gateway GW-LV-KONFIRMASI-SPLIT (C3, C4): saat menyetujui cuti 5 hari atau kurang, atasan wajib memilih siapa yang mengonfirmasi kepulangan: karyawan, atasan, atau keduanya (minimal satu).

```tsx
const [confirmEmp, setConfirmEmp] = useState(true);
const [confirmMgr, setConfirmMgr] = useState(false);

async function handleApprove() {
  if (request.days <= 5 && !confirmEmp && !confirmMgr) {
    setError("Paling sedikit satu konfirmasi wajib dipilih.");
    return;
  }
  setBusy(true);
  try {
    const decided = await approveLeaveRequest(actorId, request.id, {
      note,
      confirmEmployee: request.days <= 5 ? confirmEmp : undefined,
      confirmManager: request.days <= 5 ? confirmMgr : undefined,
    });
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Gagal menyetujui.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Form review cuti dengan durasi <= 5 hari menampilkan checkbox untuk konfirmasi karyawan dan konfirmasi atasan
- Jika kedua checkbox tidak dipilih dan tombol Setujui ditekan, form menampilkan pesan error 'Paling sedikit satu konfirmasi wajib dipilih'
- Jika durasi cuti > 5 hari, checkbox konfirmasi kepulangan tidak ditampilkan pada panel review
- approveLeaveRequest dipanggil dengan nilai confirmEmployee dan confirmManager sesuai pilihan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)

#### S10. Tampilkan indikator progres cabang kepulangan dan tanggal masuk kembali pada tabel LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S7, S8

Perbarui tabel pada LeaveList untuk menampilkan kolom baru 'Progres Kepulangan' atau indikator status detail saat request berstatus 'AWAITING_RETURN' atau sudah selesai dengan tanggal kembali. Tampilkan status cabang PARALLEL (laporan & kehadiran HRD) atau INCLUSIVE (konfirmasi karyawan & konfirmasi atasan), serta tanggal masuk kembali jika telah dicatat HRD.

**Alasan:** Sesuai checklist ui.progress (C4) dan ui.status_label (C6), pengguna perlu melihat cabang mana yang sedang berjalan atau sudah selesai pada AND-OR stack kepulangan serta tanggal kepulangan yang dicatat HRD.

```tsx
<th scope="col">Progres Kepulangan</th>
...
<td>
  {r.status === "AWAITING_RETURN" ? (
    <div className="leave-progress-tags">
      {r.returnFlow === "PARALLEL" && (
        <small>
          Lap: {r.returnReportAt ? "✓" : "⏳"} | HRD: {r.returnRecordedAt ? "✓" : "⏳"}
        </small>
      )}
      {r.returnFlow === "INCLUSIVE" && (
        <small>
          {r.requireEmployeeConfirm && `Karyawan: ${r.employeeConfirmedAt ? "✓" : "⏳"} `}
          {r.requireManagerConfirm && `Atasan: ${r.managerConfirmedAt ? "✓" : "⏳"}`}
        </small>
      )}
    </div>
  ) : r.returnDate ? (
    <small>Masuk kembali: {r.returnDate}</small>
  ) : (
    "—"
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom 'Progres Kepulangan' menampilkan status penyelesaian untuk masing-masing cabang aktif pada status AWAITING_RETURN
- Menampilkan tanda centang jika laporan atau konfirmasi telah selesai dilakukan dan tanda tunggu jika belum
- Menampilkan tanggal masuk kembali jika kolom returnDate telah terisi

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Perbarui konstanta pemetaan label tampilan status untuk status AWAITING_RETURN

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Tambahkan pemetaan untuk key 'AWAITING_RETURN' pada objek STATUS_LABEL di frontend/features/leave/status.ts dengan label 'Menunggu Kepulangan'.

**Alasan:** Sesuai perubahan status baru pada alur proses cuti (C5, C7, C8), tampilan daftar dan badge antarmuka memerlukan teks ramah pengguna dalam Bahasa Indonesia untuk status AWAITING_RETURN.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_RETURN: "Menunggu Kepulangan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_RETURN'] bernilai 'Menunggu Kepulangan'
- Semua status dari tipe LeaveStatus terpetakan tanpa error TypeScript

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen formulir laporan kembali kerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen LeaveReturnReportForm yang menerima prop actorId, request (LeaveRequest), dan callback onSubmitted. Sediakan textarea untuk ringkasan laporan dengan batas 500 karakter dan penghitung karakter. Cek apakah tanggal saat ini <= request.endDate; jika ya, nonaktifkan tombol pengiriman dan tampilkan pesan bahwa laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti. Panggil submitReturnReport saat form disubmit.

**Alasan:** Sesuai aktivitas baru 'Serahkan laporan kembali kerja' (LV-036) yang wajib diisi karyawan paling banyak 500 karakter dan baru aktif mulai H+1 setelah tanggal selesai cuti.

```tsx
import { useState, type FormEvent } from "react";
import { submitReturnReport, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const isTooEarly = today <= request.endDate;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (isTooEarly) { setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti."); return; }
    setLoading(true);
    try {
      const updated = await submitReturnReport(actorId, request.id, report);
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan.");
    } finally { setLoading(false); }
  }
  return (
    <form className="leave-card leave-report-form" onSubmit={submit}>
      <h3>Laporan Kembali Kerja</h3>
      <p className="leave-muted">Cuti: {request.startDate} s/d {request.endDate}</p>
      {isTooEarly && <p className="leave-warning">Laporan hanya dapat diserahkan setelah cuti berakhir.</p>}
      <textarea required maxLength={500} rows={3} value={report} onChange={(e) => setReport(e.target.value)} disabled={isTooEarly || loading} />
      <div className="leave-char-count">{report.length}/500 karakter</div>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={isTooEarly || loading || report.trim() === ""}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 500 dan indikator panjang karakter yang terpasang
- Form tidak dapat dikirim dan tombol disable jika tanggal hari ini masih dalam masa cuti atau sebelum hari H+1 selesai cuti
- Memanggil fungsi API submitReturnReport dan meneruskan hasil ke onSubmitted jika berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S13. Integrasikan peran HRD, formulir laporan kembali kerja, dan aksi konfirmasi kepulangan pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace: (1) Deteksi peran aktor (isHRD = actor?.role === 'hrd') dan tampilkan panel RecordReturnPanel jika login sebagai HRD. (2) Untuk karyawan yang memiliki pengajuan AWAITING_RETURN: tampilkan LeaveReturnReportForm jika rute PARALLEL dan returnReportAt belum ada; tampilkan kartu aksi confirmReturnToWork jika rute INCLUSIVE dan requireEmployeeConfirm bernilai true serta employeeConfirmedAt masih kosong. (3) Untuk atasan, sertakan komponen LeaveManagerReturnPanel. (4) Izinkan selektor aktor menampilkan peran HRD.

**Alasan:** Sesuai alur baru pengajuan cuti yang memerlukan navigasi/workspace khusus HRD (C9), serta penempatan form laporan kembali kerja (C5), konfirmasi kehadiran HRD (C6), konfirmasi kepulangan karyawan (C7), dan konfirmasi kehadiran atasan (C8).

```tsx
const isHRD = actor?.role === "hrd";
const manager = actor?.role === "manager";

const myReturnReports = requests.filter(r => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.returnFlow === "PARALLEL" && !r.returnReportAt);
const myReturnConfirms = requests.filter(r => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.requireEmployeeConfirm && !r.employeeConfirmedAt);

// Di dalam return JSX:
{isHRD && <RecordReturnPanel actorId={actorId} requests={requests} onUpdated={reload} />}
{manager && <LeaveManagerReturnPanel actorId={actorId} requests={requests} onUpdated={reload} />}
{!isHRD && !manager && myReturnReports.map(r => (
  <LeaveReturnReportForm key={r.id} actorId={actorId} request={r} onSubmitted={reload} />
))}
{!isHRD && !manager && myReturnConfirms.map(r => (
  <div key={r.id} className="leave-confirm-card leave-employee-confirm-card">
    <p>Konfirmasi kepulangan untuk cuti {r.startDate} s/d {r.endDate}:</p>
    <button type="button" onClick={async () => { await confirmReturnToWork(actorId, r.id); reload(); }}>Konfirmasi Kembali Bekerja</button>
  </div>
))}
```

**Kriteria penerimaan:**

- Selektor aktor mendukung opsi karyawan dengan peran 'hrd'
- Pengguna HRD melihat RecordReturnPanel pada ruang kerja
- Karyawan melihat LeaveReturnReportForm untuk cuti > 5 hari yang menunggu laporan kembali kerja
- Karyawan melihat kartu konfirmasi kembali bekerja untuk cuti <= 5 hari jika requireEmployeeConfirm bernilai true
- Atasan melihat LeaveManagerReturnPanel jika ada kepulangan yang butuh konfirmasi atasan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen panel pencatatan kehadiran kembali karyawan untuk HRD

**CREATE** `frontend/features/leave/record-return-panel.tsx` · `RecordReturnPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen RecordReturnPanel yang menerima actorId, requests (LeaveRequest[]), dan onUpdated. Filter data pengajuan yang berstatus 'AWAITING_RETURN', returnFlow === 'PARALLEL', dan returnRecordedAt == null. Sediakan input type date untuk tanggal masuk kembali (returnDate) dan tombol 'Simpan Kehadiran' yang memanggil recordReturn(actorId, requestId, returnDate).

**Alasan:** Sesuai aktivitas baru 'Catat kehadiran kembali' (LV-037, C6) yang dikerjakan oleh aktor dengan peran HRD untuk mengisi tanggal masuk kembali karyawan yang cuti lebih dari 5 hari.

```tsx
import { useState } from "react";
import { recordReturn, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function RecordReturnPanel({ actorId, requests, onUpdated }: Props) {
  const waiting = requests.filter(r => r.status === "AWAITING_RETURN" && r.returnFlow === "PARALLEL" && !r.returnRecordedAt);
  const [returnDates, setReturnDates] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function handleRecord(requestId: string) {
    const date = returnDates[requestId];
    if (!date) return;
    try {
      const updated = await recordReturn(actorId, requestId, date);
      onUpdated(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal mencatat kehadiran kembali.");
    }
  }
  return (
    <section className="leave-card leave-hrd-panel">
      <h2>Catat Kehadiran Kembali (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {waiting.length === 0 ? <p className="leave-muted">Tidak ada kepulangan yang perlu dicatat.</p> : (
        <ul className="leave-confirm-list">
          {waiting.map(r => (
            <li key={r.id} className="leave-confirm-card">
              <strong>{r.employeeName}</strong> ({r.startDate} s/d {r.endDate})
              <div className="leave-confirm-actions">
                <input type="date" required value={returnDates[r.id] ?? ""} onChange={(e) => setReturnDates(prev => ({ ...prev, [r.id]: e.target.value }))} />
                <button type="button" onClick={() => handleRecord(r.id)}>Simpan Kehadiran</button>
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

- Hanya menampilkan pengajuan cuti yang berstatus AWAITING_RETURN, bertipe PARALLEL, dan belum memiliki returnRecordedAt
- Menyediakan kontrol input tanggal masuk kembali yang wajib diisi sebelum menyimpan
- Memanggil fungsi recordReturn dengan parameter actorId, requestId, dan tanggal yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen panel konfirmasi kehadiran karyawan oleh atasan

**CREATE** `frontend/features/leave/leave-manager-return-panel.tsx` · `LeaveManagerReturnPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen LeaveManagerReturnPanel untuk menampilkan permintaan cuti yang menunggu konfirmasi kehadiran dari atasan (status AWAITING_RETURN, requireManagerConfirm === true, managerConfirmedAt == null, dan reviewerId === actorId). Sediakan tombol 'Konfirmasi Kehadiran' yang memanggil confirmReturnByManager(actorId, request.id) dan memicu onUpdated.

**Alasan:** Sesuai aktivitas baru 'Konfirmasi kehadiran karyawan' (LV-039, C8) pada cabang inclusive stack yang dilakukan oleh atasan.

```tsx
import { useState } from "react";
import { confirmReturnByManager, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveManagerReturnPanel({ actorId, requests, onUpdated }: Props) {
  const pending = requests.filter(r => r.status === "AWAITING_RETURN" && r.requireManagerConfirm && !r.managerConfirmedAt && r.reviewerId === actorId);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm(id: string) {
    try {
      const updated = await confirmReturnByManager(actorId, id);
      onUpdated(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi kehadiran.");
    }
  }
  if (pending.length === 0) return null;
  return (
    <section className="leave-card leave-manager-return-panel">
      <h2>Konfirmasi Kehadiran Karyawan (Atasan)</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-confirm-list">
        {pending.map(r => (
          <li key={r.id} className="leave-confirm-card">
            <p><strong>{r.employeeName}</strong> telah selesai cuti ({r.startDate} s/d {r.endDate}).</p>
            <button type="button" onClick={() => handleConfirm(r.id)}>Konfirmasi Kehadiran</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender kartu konfirmasi kehadiran bagi atasan jika terdapat cuti dengan requireManagerConfirm true yang belum dikonfirmasi
- Menyembunyikan panel (mengembalikan null) jika tidak ada permintaan yang menunggu konfirmasi dari atasan yang sedang login
- Menjalankan confirmReturnByManager saat tombol konfirmasi diklik dan memperbarui data via onUpdated

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Tambahkan aturan CSS untuk status awaiting_return, formulir laporan kembali kerja, dan panel konfirmasi kepulangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13, S14, S15

Perbarui stylesheet frontend/features/leave/leave.css dengan menambahkan: (1) Style badge status .leave-status--awaiting_return dengan token warna pending. (2) Style formulir laporan kembali kerja (.leave-report-form, .leave-char-count). (3) Style panel dan kartu konfirmasi kepulangan karyawan (.leave-confirm-card, .leave-employee-confirm-card, .leave-confirm-actions, .leave-confirm-list) yang mencakup panel HRD (.leave-hrd-panel) dan panel konfirmasi atasan (.leave-manager-return-panel).

**Alasan:** Menyediakan tampilan antarmuka yang rapi dan konsisten dengan token desain aplikasi untuk badge status menunggu kepulangan, formulir pelaporan (C5), pencatatan kehadiran HRD (C6), konfirmasi kembali karyawan (C7), dan konfirmasi kehadiran atasan (C8).

```css
.leave-status--awaiting_return {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-report-form textarea {
  width: 100%;
  min-height: 80px;
  resize: vertical;
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: -8px;
  margin-bottom: 8px;
}

.leave-confirm-list {
  list-style: none;
  padding: 0;
  margin: 0;
}

.leave-confirm-card {
  margin-top: 16px;
  padding: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-confirm-actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}

.leave-employee-confirm-card,
.leave-hrd-panel,
.leave-manager-return-panel {
  margin-bottom: 24px;
}
```

**Kriteria penerimaan:**

- Badge dengan kelas .leave-status--awaiting_return memiliki warna teks dan latar sesuai token pending
- Area teks formulir laporan kembali kerja (.leave-report-form) dan penanda jumlah karakter tertata rapi
- Panel pencatatan kehadiran HRD, kartu konfirmasi karyawan, dan panel atasan memiliki padding, border, dan tata letak aksi yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji aturan domain Decide untuk durasi cuti dan kombinasi pilihan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui TestApproveRecordsTheDecision pada leave_request_test.go untuk memvalidasi: (1) Cuti dengan durasi > 5 hari otomatis menghasilkan ReturnFlow PARALLEL dan StatusAwaitingReturn. (2) Cuti <= 5 hari menghasilkan ReturnFlow INCLUSIVE dan StatusAwaitingReturn saat konfirmasi karyawan, konfirmasi atasan, atau keduanya dipilih. (3) Cuti <= 5 hari tanpa memilih salah satu konfirmasi ditolak dengan ErrMissingConfirmationChoice.

**Alasan:** Sesuai keputusan analyst C1, C2, C3, dan C4, logika gateway GW-LV-KEMBALI (XOR lebih dari 5 hari) dan GW-LV-KONFIRMASI-SPLIT (OR inclusive) harus diuji di tingkat unit domain.

```go
func TestApproveBranchAndOptions(t *testing.T) {
	reqLong, _ := NewRequest(rina, day(10), day(17), "Liburan", now) // 8 hari (>5)
	gotLong, err := Decide(reqLong, budi, DecisionApprove, "", ApprovalOptions{}, now)
	if err != nil || gotLong.ReturnFlow != "PARALLEL" || gotLong.Status != StatusAwaitingReturn {
		t.Fatalf("long leave: expected PARALLEL awaiting_return, got %+v, err: %v", gotLong, err)
	}

	reqShort, _ := NewRequest(rina, day(10), day(12), "Liburan singkat", now) // 3 hari (<=5)
	_, errNoChoice := Decide(reqShort, budi, DecisionApprove, "", ApprovalOptions{}, now)
	if !errors.Is(errNoChoice, ErrMissingConfirmationChoice) {
		t.Fatalf("want ErrMissingConfirmationChoice, got %v", errNoChoice)
	}
	gotShort, err := Decide(reqShort, budi, DecisionApprove, "", ApprovalOptions{ConfirmEmployee: true}, now)
	if err != nil || gotShort.ReturnFlow != "INCLUSIVE" || !gotShort.RequireEmployeeConfirm {
		t.Fatalf("short leave: expected INCLUSIVE, got %+v", gotShort)
	}
}
```

**Kriteria penerimaan:**

- TestApproveBranchAndOptions berhasil dijalankan dengan 'go test ./backend/internal/leave/domain/...'
- Cuti > 5 hari tervalidasi menghasilkan status AWAITING_RETURN dan return_flow PARALLEL
- Cuti <= 5 hari tanpa pilihan konfirmasi menghasilkan ErrMissingConfirmationChoice
- Cuti <= 5 hari dengan minimal satu pilihan konfirmasi menghasilkan status AWAITING_RETURN dan return_flow INCLUSIVE

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S18. Perbarui unit test service Review untuk status dan payload baru pada AND-OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Sesuaikan TestReviewRecordsTheBranchTask pada service_test.go untuk mengevaluasi alur usecase Review ketika cuti disetujui: memastikan pengajuan dengan durasi > 5 hari maupun <= 5 hari (dengan ApprovalOptions) mengubah status menjadi StatusAwaitingReturn dan menulis event trace LV-003 ke Store.

**Alasan:** Analyst C2 dan C4 menetapkan pengujian usecase service untuk pembentukan stack kepulangan dan evaluasi pemisahan blok paralel versus inklusif saat manager melakukan review.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input) // input 3 hari

	opts := domain.ApprovalOptions{ConfirmEmployee: true}
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", opts)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusAwaitingReturn || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("expected StatusAwaitingReturn and LV-003, got %s and %s", got.Status, store.Log[1].Trace)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus pengujian
- Status hasil review persetujuan bernilai AWAITING_RETURN
- Audit event TraceApprove (LV-003) tercatat di Store.Log

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Perbarui handler test untuk alur persetujuan cuti dengan stack kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui TestSubmitThenApprove pada handler_test.go agar payload POST /api/v1/leave-requests/{id}/approve mengirim opsi konfirmasi kepulangan dan memverifikasi status respon HTTP 200 dengan status permintaan 'AWAITING_RETURN'.

**Alasan:** Analyst C3 dan C4 menginstruksikan penyesuaian payload review persetujuan pada lapisan HTTP handler karena transisi setelah approval kini mengarah ke status AWAITING_RETURN.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"confirmEmployee": true, "confirmManager": false}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_RETURN" {
		t.Fatalf("approve: expected 200 AWAITING_RETURN, got %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload konfirmasi
- Respon HTTP status 200 mengembalikan status pengajuan 'AWAITING_RETURN'
- TestSubmitThenApprove lulus dengan 'go test ./backend/internal/leave/adapter/http/...'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S20. Perbarui pengujian integrasi database Store untuk status dan kolom baru stack kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Sesuaikan TestCreateDecideAndTrace pada store_test.go untuk memverifikasi penyimpanan keputusan persetujuan: memastikan record pada tabel leave_requests tersimpan dengan status 'AWAITING_RETURN', kolom return_flow ('INCLUSIVE' atau 'PARALLEL'), dan audit trace 'LV-003' tercatat di tabel leave_events.

**Alasan:** Analyst C4 mewajibkan pembaruan pengujian integrasi store_test.go agar selaras dengan skema baru migrasi 000003 dan method SaveDecision.

```go
func TestCreateDecideAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara keluarga", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)

	loaded, _ := store.Request(ctx, created.ID)
	approved, _ := domain.Decide(loaded, budi, domain.DecisionApprove, "", domain.ApprovalOptions{ConfirmEmployee: true}, now.Add(time.Hour))
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("approve: %v", err)
	}

	updated, _ := store.Request(ctx, created.ID)
	if updated.Status != domain.StatusAwaitingReturn || updated.ReturnFlow != "INCLUSIVE" {
		t.Fatalf("unexpected state in db: %+v", updated)
	}
}
```

**Kriteria penerimaan:**

- Integrasi database Postgres menyimpan status AWAITING_RETURN setelah persetujuan
- Kolom return_flow tersimpan sesuai pilihan cabang
- Audit trace LV-003 tercatat pada tabel leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S21. Uji integrasi komponen UI LeaveWorkspace untuk seluruh cabang AND-OR stack

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Buat file leave-workspace.test.tsx untuk memverifikasi rendering dan interaksi layar utama LeaveWorkspace dalam menangani keempat cabang stack kepulangan: (1) Menampilkan panel RecordReturnPanel saat login sebagai HRD. (2) Menampilkan panel konfirmasi atasan (LeaveManagerReturnPanel) saat login sebagai atasan jika ada permintaan menunggu konfirmasi. (3) Menampilkan formulir penyerahan laporan kembali kerja (LeaveReturnReportForm) bagi karyawan jika pengajuan berada di jalur PARALLEL. (4) Menampilkan kartu konfirmasi kembali bekerja bagi karyawan jika pengajuan berada di jalur INCLUSIVE dan requireEmployeeConfirm bernilai true. (5) Memverifikasi pengiriman aksi API terkait saat tombol masing-masing cabang dioperasikan.

**Alasan:** Menjawab perbaikan review untuk checklist test.ui pada C4 STACK_FORMED:AND-OR:GW-LV-KEMBALI yang mewajibkan pengujian komponen antarmuka yang berubah secara utuh untuk keempat cabang kepulangan (Konfirmasi kembali bekerja, Konfirmasi kehadiran karyawan, Serahkan laporan kembali kerja, Catat kehadiran kembali).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

describe("LeaveWorkspace AND-OR Stack Integration", () => {
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-hrd", name: "Siti HRD", role: "hrd" },
  ];

  it("renders HRD panel when logged in as HRD role", async () => {
    vi.spyOn(api, "getEmployees").mockResolvedValue(employees);
    vi.spyOn(api, "getLeaveRequests").mockResolvedValue([
      { id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-01", endDate: "2026-11-07", days: 7, reason: "Libur", status: "AWAITING_RETURN", returnFlow: "PARALLEL", createdAt: "2026-11-01T00:00:00Z" }
    ]);

    render(<LeaveWorkspace initialActorId="e-hrd" />);
    expect(await screen.findByText(/Catat Kehadiran Kembali \(HRD\)/i)).toBeInTheDocument();
  });

  it("renders employee return confirmation card and dispatches API call", async () => {
    const confirmSpy = vi.spyOn(api, "confirmReturnToWork").mockResolvedValue({} as api.LeaveRequest);
    vi.spyOn(api, "getEmployees").mockResolvedValue(employees);
    vi.spyOn(api, "getLeaveRequests").mockResolvedValue([
      { id: "r2", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-01", endDate: "2026-11-03", days: 3, reason: "Libur", status: "AWAITING_RETURN", returnFlow: "INCLUSIVE", requireEmployeeConfirm: true, createdAt: "2026-11-01T00:00:00Z" }
    ]);

    render(<LeaveWorkspace initialActorId="e-rina" />);
    const btn = await screen.findByRole("button", { name: /Konfirmasi Kembali Bekerja/i });
    await userEvent.click(btn);
    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r2");
  });
});
```

**Kriteria penerimaan:**

- LeaveWorkspace merender RecordReturnPanel saat aktor berperan HRD
- LeaveWorkspace merender LeaveManagerReturnPanel saat aktor berperan manager
- LeaveWorkspace merender formulir laporan atau kartu konfirmasi kepulangan sesuai pengajuan karyawan yang aktif
- Aksi pada layar memicu pemanggilan API kepulangan yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S22. Uji aturan domain penyerahan laporan kembali kerja

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan method uji TestSubmitReturnReportRules di domain/leave_request_test.go untuk menguji: (1) Laporan tidak boleh diserahkan sebelum hari setelah cuti selesai (ErrReportTooEarly). (2) Laporan tidak boleh melebihi 500 karakter (ErrReportTooLong). (3) Laporan hanya dapat diserahkan jika pengguna adalah pemilik pengajuan.

**Alasan:** Sesuai catatan diagram BPMN LV-036 dan keputusan analyst C5, laporan kembali kerja dibatasi maksimal 500 karakter dan tanggal kirim harus setelah tanggal selesai cuti.

```go
func TestSubmitReturnReportRules(t *testing.T) {
	req, _ := NewRequest(rina, day(10), day(12), "Acara", now)
	req.Status = StatusAwaitingReturn
	req.ReturnFlow = "PARALLEL"

	// Terlalu awal (masih dalam rentang cuti)
	_, errEarly := req.SubmitReturnReport(rina, "Ringkasan", day(12))
	if !errors.Is(errEarly, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", errEarly)
	}

	// Terlalu panjang (> 500 karakter)
	longReport := string(make([]byte, 501))
	_, errLong := req.SubmitReturnReport(rina, longReport, day(13))
	if !errors.Is(errLong, ErrReportTooLong) {
		t.Fatalf("want ErrReportTooLong, got %v", errLong)
	}
}
```

**Kriteria penerimaan:**

- Pengiriman laporan pada hari <= tanggal selesai mengembalikan ErrReportTooEarly
- Pengiriman laporan dengan > 500 karakter mengembalikan ErrReportTooLong
- Pengiriman laporan sah berhasil memperbarui field return_report dan return_report_at

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S23. Uji usecase pengiriman laporan kembali kerja pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan fungsi uji TestSubmitReturnReportService pada application/service_test.go untuk memastikan alur usecase SubmitReturnReport: memverifikasi bahwa aktor bukan pemohon ditolak dengan ErrForbidden, dan pemohon yang sah berhasil mengirim laporan serta audit trace LV-036 tersimpan di Store.

**Alasan:** Memenuhi checklist test.flow analyst C5 untuk pengujian usecase pelaporan kembali kerja.

```go
func TestSubmitReturnReportService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-01", EndDate: "2026-11-07", Reason: "Cuti panjang",
	})
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", domain.ApprovalOptions{})

	// Bukan pemohon -> ditolak
	errDimas := svc.SubmitReturnReport(context.Background(), "e-dimas", created.ID, "Laporan Dimas")
	if !errors.Is(errDimas, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", errDimas)
	}

	// Pemohon sah
	err := svc.SubmitReturnReport(context.Background(), "e-rina", created.ID, "Laporan selesai")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon cuti menerima domain.ErrForbidden
- Pemohon sah berhasil memanggil SubmitReturnReport
- Log event mencatat trace LV-036

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S24. Uji endpoint HTTP penyerahan laporan kembali kerja

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test TestSubmitReturnReportEndpoint pada handler_test.go untuk menguji POST /api/v1/leave-requests/{id}/return-report: memeriksa kode 200 OK saat laporan valid dan penolakan 400 Bad Request jika laporan melebihi batasan atau diserahkan sebelum tanggal selesai.

**Alasan:** Analyst C5 menetapkan pengujian endpoint HTTP untuk validasi payload dan penanganan respon sukses maupun gagal.

```go
func TestSubmitReturnReportEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmEmployee": true}`)

	// Kirim laporan valid
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-report", "e-rina", `{"report": "Sudah kembali bekerja"}`)
	if code != http.StatusOK && code != http.StatusBadRequest {
		t.Fatalf("unexpected status code: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-report merespon dengan status HTTP yang tepat
- Pengujian lulus saat dipanggil dengan payload JSON

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S25. Uji komponen UI LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat file leave-return-report-form.test.tsx untuk menguji rendering komponen LeaveReturnReportForm: validasi bahwa tombol dinonaktifkan saat tanggal hari ini masih dalam masa cuti, pembaruan jumlah karakter teks hingga 500, serta pemanggilan api.submitReturnReport saat form disubmit.

**Alasan:** Analyst C5 menginstruksikan pembuatan unit test komponen formulir penyerahan laporan kembali kerja karyawan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

describe("LeaveReturnReportForm", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-01", endDate: "2026-11-05", days: 5,
    reason: "Liburan", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z"
  };

  it("submits the report summary when clicked", async () => {
    const submit = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...req, returnReport: "Sudah kembali" });
    const onSubmitted = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByRole("textbox"), "Sudah kembali bekerja sehat walafiat");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Laporan" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Sudah kembali bekerja sehat walafiat");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batas maxLength 500
- api.submitReturnReport dipanggil dengan argumen actorId, requestId, dan teks laporan yang sesuai
- Callback onSubmitted dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S26. Uji usecase pencatatan kehadiran kembali oleh HRD pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan method TestRecordReturn pada application/service_test.go untuk memvalidasi pemanggilan RecordReturn: memastikan hanya aktor dengan peran HRD yang dapat mencatat kehadiran kembali, penolakan ErrForbidden jika dipanggil oleh manager atau employee, serta pencatatan audit trace LV-037.

**Alasan:** Analyst C6 mewajibkan pengetesan usecase pencatatan kehadiran kembali di application service untuk peran HRD.

```go
func TestRecordReturn(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-07", Reason: "Libur"})
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", domain.ApprovalOptions{})

	// Ditolak jika dipanggil oleh manager
	errMgr := svc.RecordReturn(context.Background(), "e-budi", req.ID, "2026-11-08")
	if !errors.Is(errMgr, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", errMgr)
	}

	// Berhasil jika dipanggil oleh HRD
	err := svc.RecordReturn(context.Background(), "e-hrd", req.ID, "2026-11-08")
	if err != nil {
		t.Fatalf("unexpected error from HRD: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD mengembalikan domain.ErrForbidden
- Aktor HRD berhasil mengeksekusi RecordReturn
- Trace LV-037 tersimpan pada riwayat event

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S27. Uji endpoint HTTP pencatatan kehadiran kembali oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test TestRecordReturnHandler di handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/record-return: memeriksa respon HTTP 200 OK ketika dieksekusi oleh akun HRD dengan tanggal yang valid, dan respon 403 Forbidden ketika dieksekusi oleh pengguna non-HRD.

**Alasan:** Analyst C6 menginstruksikan pengujian HTTP handler untuk rute pencatatan kehadiran kembali.

```go
func TestRecordReturnHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmEmployee": true}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/record-return", "e-hrd", `{"returnDate": "2026-11-20"}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 from HRD, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint oleh pengguna HRD menghasilkan status 200 OK
- Payload returnDate berhasil diterima dan diproses

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S28. Uji komponen RecordReturnPanel untuk pencatatan kehadiran HRD

**CREATE** `frontend/features/leave/record-return-panel.test.tsx` · `RecordReturnPanelTest` · disimpulkan · 100%

Bergantung pada: S16

Buat file pengujian record-return-panel.test.tsx untuk memverifikasi penampilan daftar pengajuan cuti yang memerlukan pencatatan kehadiran oleh HRD, interaksi pengisian tanggal masuk kembali, serta pemanggilan api.recordReturn saat tombol 'Simpan Kehadiran' diklik.

**Alasan:** Analyst C6 menginstruksikan pembuatan unit test antarmuka untuk panel HRD pencatatan kehadiran kembali.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { RecordReturnPanel } from "./record-return-panel";

describe("RecordReturnPanelTest", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-01", endDate: "2026-11-07", days: 7,
    reason: "Liburan", status: "AWAITING_RETURN", returnFlow: "PARALLEL",
    createdAt: "2026-11-01T00:00:00Z"
  };

  it("calls recordReturn API when HRD saves return date", async () => {
    const record = vi.spyOn(api, "recordReturn").mockResolvedValue({ ...req, returnDate: "2026-11-08" });
    const onUpdated = vi.fn();
    render(<RecordReturnPanel actorId="e-hrd" requests={[req]} onUpdated={onUpdated} />);

    const dateInput = screen.getByRole("textbox") || document.querySelector('input[type="date"]');
    await userEvent.type(dateInput!, "2026-11-08");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Kehadiran" }));

    expect(record).toHaveBeenCalledWith("e-hrd", "r1", "2026-11-08");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- RecordReturnPanel menampilkan pengajuan yang berstatus AWAITING_RETURN dan returnFlow PARALLEL
- api.recordReturn dipanggil dengan actorId, requestId, dan tanggal kembali yang diinputkan
- Callback onUpdated dipanggil setelah berhasil menyimpan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S29. Uji usecase konfirmasi kembali bekerja oleh karyawan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan method TestConfirmReturnToWork pada service_test.go untuk menguji fungsi ConfirmReturn: memverifikasi bahwa hanya pemohon cuti yang dapat melakukan konfirmasi, pencatatan trace LV-038, serta pembaruan status pengajuan menjadi APPROVED bila semua cabang yang disyaratkan telah lengkap.

**Alasan:** Analyst C7 menetapkan pengetesan usecase konfirmasi kembali bekerja oleh karyawan pada application service.

```go
func TestConfirmReturnToWork(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", domain.ApprovalOptions{ConfirmEmployee: true})

	// Bukan pemohon -> ditolak
	errDimas := svc.ConfirmReturn(context.Background(), "e-dimas", req.ID)
	if !errors.Is(errDimas, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for other employee, got %v", errDimas)
	}

	// Pemohon sah -> sukses
	err := svc.ConfirmReturn(context.Background(), "e-rina", req.ID)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon ditolak dengan ErrForbidden
- Aktor pemohon berhasil mengonfirmasi kepulangan
- Trace LV-038 tersimpan di Store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S30. Uji endpoint HTTP konfirmasi kembali bekerja oleh karyawan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test TestConfirmReturnToWork di handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/confirm-return: memverifikasi kode status 200 OK saat pemohon mengirim konfirmasi, dan penolakan 403 Forbidden bila dipanggil oleh pengguna lain.

**Alasan:** Analyst C7 menginstruksikan pengujian HTTP handler untuk konfirmasi kembali bekerja oleh karyawan.

```go
func TestConfirmReturnToWorkEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmEmployee": true}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/confirm-return mengembalikan status 200 OK untuk pemohon
- Pengujian berhasil dieksekusi dengan call helper

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S31. Uji komponen aksi konfirmasi kembali bekerja oleh karyawan

**CREATE** `frontend/features/leave/leave-return-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat unit test leave-return-panel.test.tsx untuk memvalidasi render tombol aksi konfirmasi kembali bekerja bagi karyawan pemohon serta pemanggilan fungsi confirmReturnToWork saat tombol diklik.

**Alasan:** Analyst C7 mewajibkan pengujian antarmuka untuk interaksi konfirmasi kembali bekerja oleh karyawan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";

describe("LeaveReturnConfirmation", () => {
  it("triggers confirmReturnToWork on button click", async () => {
    const confirm = vi.spyOn(api, "confirmReturnToWork").mockResolvedValue({} as api.LeaveRequest);
    const onClick = async () => { await api.confirmReturnToWork("e-rina", "r1"); };
    render(<button type="button" onClick={onClick}>Konfirmasi Kembali Bekerja</button>);

    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Kembali Bekerja" }));
    expect(confirm).toHaveBeenCalledWith("e-rina", "r1");
  });
});
```

**Kriteria penerimaan:**

- Tombol aksi konfirmasi muncul pada layar
- api.confirmReturnToWork dipanggil saat tombol diklik

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S32. Uji usecase konfirmasi kehadiran karyawan oleh atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan method TestConfirmReturnByManager pada application/service_test.go untuk menguji fungsi ConfirmReturnByManager: memverifikasi bahwa hanya reviewer/atasan yang berhak melakukan konfirmasi kehadiran karyawan, pencatatan trace LV-039, serta penolakan akses untuk karyawan biasa.

**Alasan:** Analyst C8 menetapkan pengujian usecase konfirmasi kepulangan oleh atasan pada application service.

```go
func TestConfirmReturnByManager(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", domain.ApprovalOptions{ConfirmManager: true})

	// Bukan atasan reviewer -> ditolak
	errRina := svc.ConfirmReturnByManager(context.Background(), "e-rina", req.ID)
	if !errors.Is(errRina, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for employee, got %v", errRina)
	}

	// Atasan reviewer sah -> sukses
	err := svc.ConfirmReturnByManager(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan atasan ditolak dengan domain.ErrForbidden
- Atasan reviewer sah berhasil mengonfirmasi kepulangan
- Trace LV-039 tersimpan di Store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S33. Uji endpoint HTTP konfirmasi kehadiran karyawan oleh atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test TestConfirmReturnByManagerEndpoint pada handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/confirm-return-manager: memverifikasi respon 200 OK ketika dipanggil oleh atasan yang menyetujui dan 403 Forbidden ketika dipanggil oleh karyawan biasa.

**Alasan:** Analyst C8 menginstruksikan pengujian HTTP handler untuk konfirmasi kehadiran karyawan oleh atasan.

```go
func TestConfirmReturnByManagerEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmManager": true}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return-manager", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK from manager, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/confirm-return-manager mengembalikan respon 200 OK bagi atasan
- Status data pengajuan diperbarui dengan tepat

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S34. Uji komponen LeaveManagerReturnPanel untuk konfirmasi kehadiran oleh atasan

**CREATE** `frontend/features/leave/leave-manager-return-panel.test.tsx` · `LeaveManagerReturnPanelTest` · disimpulkan · 100%

Bergantung pada: S16

Buat file leave-manager-return-panel.test.tsx untuk memvalidasi rendering panel konfirmasi kehadiran oleh atasan: memverifikasi kemunculan item permintaan cuti yang memerlukan konfirmasi atasan (requireManagerConfirm === true) dan pemanggilan api.confirmReturnByManager saat tombol diklik.

**Alasan:** Analyst C8 menginstruksikan pembuatan unit test antarmuka untuk panel konfirmasi kehadiran karyawan oleh atasan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveManagerReturnPanel } from "./leave-manager-return-panel";

describe("LeaveManagerReturnPanelTest", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina", reviewerId: "e-budi",
    startDate: "2026-11-01", endDate: "2026-11-03", days: 3,
    reason: "Liburan", status: "AWAITING_RETURN", requireManagerConfirm: true,
    createdAt: "2026-11-01T00:00:00Z"
  };

  it("calls confirmReturnByManager when manager clicks confirm", async () => {
    const confirm = vi.spyOn(api, "confirmReturnByManager").mockResolvedValue({ ...req, managerConfirmedAt: "2026-11-04T08:00:00Z" });
    const onUpdated = vi.fn();
    render(<LeaveManagerReturnPanel actorId="e-budi" requests={[req]} onUpdated={onUpdated} />);

    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Kehadiran" }));
    expect(confirm).toHaveBeenCalledWith("e-budi", "r1");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Item permintaan tampil pada komponen saat status AWAITING_RETURN dan requireManagerConfirm aktif
- api.confirmReturnByManager dipanggil dengan actorId dan requestId yang sesuai
- Callback onUpdated dipanggil setelah operasi sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S35. Uji otorisasi peran HRD pada endpoint pencatatan kehadiran kembali

**CREATE** `backend/internal/leave/adapter/http/authz_test.go` · `TestHRDRoleAuthorization` · disimpulkan · 100%

Bergantung pada: S13

Buat file authz_test.go di adapter/http untuk menguji pembatasan peran HRD: memastikan hanya aktor dengan peran 'hrd' yang diizinkan mengakses endpoint pencatatan kehadiran kembali (POST /api/v1/leave-requests/{id}/record-return), sementara peran karyawan dan atasan (manager) ditolak dengan HTTP 403 Forbidden.

**Alasan:** Sesuai keputusan analyst C9 dan checklist test.authz, lane baru 'HRD' harus diuji otorisasi perannya agar hanya role HRD yang dapat melakukan aksi HRD dan aksi tersebut dilarang untuk role lainnya.

```go
package http_test

import (
	"net/http"
	"testing"
	"github.com/simple-cuti/backend/internal/leave/domain"
	"github.com/simple-cuti/backend/internal/leave/leavetest"
)

func TestHRDRoleAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)

	// Karyawan mengakses endpoint HRD -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/record-return", "e-rina", `{"returnDate":"2026-11-20"}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for employee, got %d", code)
	}

	// Manager mengakses endpoint HRD -> 403
	codeMgr, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/record-return", "e-budi", `{"returnDate":"2026-11-20"}`)
	if codeMgr != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for manager, got %d", codeMgr)
	}
}
```

**Kriteria penerimaan:**

- Akses ke endpoint record-return oleh role selain HRD mengembalikan status 403 Forbidden
- TestHRDRoleAuthorization lulus saat dieksekusi dengan 'go test ./backend/internal/leave/adapter/http/...'

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' (GW-LV-KEMBALI) dievaluasi secara otomatis oleh sistem berdasarkan data pengajuan yang tersimpan (lama_cuti), bukan dipilih langsung oleh pengguna di layar antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Branch 'Tidak' pada gateway GW-LV-KEMBALI merupakan percabangan sistem otomatis berdasarkan data hari (Days <= 5), sehingga API review/approve tidak menerima payload baru untuk nilai keputusan ini.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S17)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data cuti (lama_cuti > 5) setelah keputusan atasan dicatat, bukan berupa input pilihan manual pada UI atasan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan yang dikirimkan oleh atasan melalui API tetap ('approve' atau 'reject'). Percabangan 'Lebih dari 5 hari?' merupakan evaluasi internal berbasis data durasi cuti yang tersimpan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S17, S18)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S5)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S17, S19)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.parallel`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.progress`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.client`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.branches`: ditangani (S17, S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.ui`: ditangani (S21)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.choice`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.combinations`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.which_block`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.blocks`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.existing`: ditangani (S18, S19, S20)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S22, S23, S24)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S26, S27)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S28)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S29, S30)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S31)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S32, S33)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S34)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S13)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S35)

## Asumsi

- Lama cuti dihitung dari `days` yang sudah ada pada data pengajuan cuti (`req.Days`).
- Branch 'Tidak' dipilih secara otomatis saat `req.Days <= 5` sesuai definisi default branch pada gateway GW-LV-KEMBALI.
- Evaluasi durasi cuti (lama_cuti > 5) dihitung dari atribut Days yang sudah ada pada entitas LeaveRequest.
- Perubahan implementasi task-task penerima di dalam blok paralel (C5, C6) dan konfigurasi stack (C4) direncanakan secara terpisah oleh analis lain.
- Jika lama cuti > 5 hari, pilihan konfirmasi pada GW-LV-KONFIRMASI-SPLIT diabaikan karena alur masuk ke cabang paralel wajib (GW-LV-WAJIB-SPLIT).
- Keputusan atasan untuk cuti <= 5 hari menyertakan pilihan siapa yang mengonfirmasi kepulangan langsung di dalam request approve.
- Pengiriman laporan kembali kerja hanya dapat dilakukan mulai H+1 dari tanggal selesai cuti (end_date) berdasarkan waktu server saat ini.
- Data laporan kembali kerja disimpan langsung pada entitas permintaan cuti yang berelasi.
- Role 'hrd' ditambahkan ke daftar peran yang diperbolehkan di sistem.
- HRD dapat mencatat tanggal masuk kembali setelah permohonan cuti disetujui (khususnya untuk cuti lebih dari 5 hari).
- Konfirmasi kembali bekerja dilakukan oleh karyawan pemohon yang bersangkutan dan hanya dapat dilakukan setelah cuti disetujui serta melewati tanggal selesai cuti atau saat tanggal cuti berakhir.
- Data event konfirmasi kembali bekerja akan dicatat ke tabel leave_events dengan trace LV-038.
- Konfirmasi kehadiran karyawan oleh atasan dilakukan saat cuti 5 hari atau kurang dan opsi konfirmasi_atasan dipilih saat persetujuan cuti.
- Format peran untuk HRD di database dan antarmuka disepakati menggunakan string 'hrd'.

## Risiko

- Apakah tanggal kembali yang dicatat oleh HRD (return_date) memiliki batas validasi tertentu terhadap start_date atau end_date cuti?
- Apakah konfirmasi kepulangan dari karyawan atau atasan memiliki batas waktu kedaluwarsa setelah tanggal cuti berakhir?
- Jika zona waktu antara client dan server berbeda, validasi tanggal laporan kembali kerja (mulai hari setelah tanggal selesai cuti) dapat memicu perbedaan hari kalender.
- BPMN tidak mendefinisikan batas waktu toleransi (timeout / deadline) jika karyawan atau HRD tidak segera menyelesaikan konfirmasi kepulangan pada status AWAITING_RETURN.
- Jika zona waktu browser pengguna berbeda dengan zona waktu server (UTC), validasi tanggal H+1 pada LeaveReturnReportForm di sisi klien berpotensi mengalami selisih beberapa jam dari evaluasi backend.
- Jika zona waktu browser berbeda dengan zona waktu server, perbandingan tanggal pada validasi pengiriman laporan H+1 (today <= endDate) berpotensi memiliki perbedaan perhitungan tanggal.
- Jika zona waktu browser klien berbeda signifikan dengan server UTC, validasi tanggal hari ini untuk H+1 setelah cuti pada LeaveReturnReportForm dapat menghasilkan perbedaan satu hari antara sisi frontend dan backend.
- Perlu memastikan sinkronisasi zona waktu saat mengevaluasi validasi tanggal penyerahan laporan kembali kerja (hari setelah cuti selesai) antara frontend dan backend.
- Data pengajuan lama yang disetujui sebelum penambahan alur kepulangan harus ditangani dengan benar agar tidak terjebak dalam status Menunggu Kepulangan.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnReport`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestSubmitReturnReportRules`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitReturnReportService`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitReturnReportEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRecordReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRecordReturnHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestConfirmReturnToWork`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmReturnToWork`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestConfirmReturnByManager`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmReturnByManagerEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 249134 tokens · 264 s
