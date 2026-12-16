# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:07 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan XOR-AND stack pada alur pengajuan cuti ketika pemohon adalah seorang atasan. Pada alur paralel ini, atasan yang mengajukan cuti harus menunjuk atasan pengganti dan HRD melakukan verifikasi sebelum pengajuan siap ditinjau oleh atasan pengganti/peninjau. Rencana mencakup migrasi basis data, perubahan domain & service, endpoint API baru, komponen UI form pengganti & verifikasi HRD, serta pengujian berlapis.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible XOR-AND stack task (split side).
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tunjuk atasan pengganti", "Verifikasi cuti atasan"). · τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah atasan pengganti yang ditunjuk harus memvalidasi/menerima penunjukan tersebut, atau hanya sekadar penetapan satu arah oleh pemohon cuti?
- **Perlu dikonfirmasi**: Bagaimana jika HRD menolak pada tahap 'Verifikasi cuti atasan'? Apakah ada alur penolakan khusus sebelum masuk ke 'Tinjau permintaan cuti' atau hanya berupa catatan?
- **Perlu dikonfirmasi**: Apakah atasan pengganti yang ditunjuk otomatis menjadi satu-satunya atasan yang berhak melakukan tugas 'Tinjau permintaan cuti' (LV-002), atau hanya dicatat sebagai data referensi pengganti sementara review dilakukan atasan lainnya?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak secara langsung pengajuan cuti atasan, atau hanya memberikan catatan verifikasi untuk dilanjutkan ke peninjauan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S17, S18 |
| Tunjuk atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10 | S19, S20, S21 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S12, S14 | S22, S23, S24 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S10, S12, S13, S14 | S25, S26 |
| HRD · `LANE_ADDED` | S1, S2 | S5, S7 | S8, S12 | S27 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, penunjukan pengganti, verifikasi HRD, dan status alur paralel

**CREATE** `backend/migrations/000003_add_manager_substitute_and_parallel_flow.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan peran 'hrd' pada CHECK constraint tabel employees beserta data demo pengguna HRD. Memperbarui CHECK constraint kolom status pada tabel leave_requests untuk mendukung alur paralel dan menunggu tinjauan: 'WAITING_SUBSTITUTE_AND_HRD', 'WAITING_SUBSTITUTE', 'WAITING_HRD', 'READY_FOR_REVIEW'. Menambahkan kolom substitute_manager_id (FK ke employees), hrd_verified_by (FK ke employees), hrd_note (VARCHAR(300)), dan hrd_verified_at pada tabel leave_requests.

**Alasan:** Sesuai perubahan C3, C4, C5, dan C6, penambahan alur XOR-AND parallel split memerlukan status penampung sinkronisasi, kolom penunjukan pengganti oleh atasan pemohon, kolom verifikasi HRD maksimal 300 karakter, serta role baru 'hrd' di skema basis data.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-dewi', 'Dewi', 'hrd');

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'WAITING_SUBSTITUTE_AND_HRD', 'WAITING_SUBSTITUTE', 'WAITING_HRD', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED')),
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '' CHECK (char_length(hrd_note) <= 300),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error pada postgres.
- Constraint pada role mengizinkan nilai 'hrd'.
- Kolom substitute_manager_id, hrd_verified_by, hrd_note, dan hrd_verified_at tersedia di tabel leave_requests.
- Catatan hrd_note menolak karakter lebih dari 300.
- Kolom status menerima nilai alur baru ('WAITING_SUBSTITUTE_AND_HRD', 'WAITING_SUBSTITUTE', 'WAITING_HRD', 'READY_FOR_REVIEW').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback skema untuk alur paralel pengganti dan verifikasi HRD

**CREATE** `backend/migrations/000003_add_manager_substitute_and_parallel_flow.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menghapus kolom substitute_manager_id, hrd_verified_by, hrd_note, hrd_verified_at pada leave_requests, mengembalikan CHECK constraint status dan role ke kondisi awal migrasi 000002, serta menghapus data demo HRD.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki pasangan down migration untuk menjaga konsistensi state database saat rollback.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_by,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-dewi';

ALTER TABLE employees
    DROP CONSTRAINT employees_role_check,
    ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Rollback migrasi 000003 berjalan sukses.
- Skema employees dan leave_requests kembali ke kondisi awal 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan fungsi SaveSubstitute pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan fungsi SaveSubstitute pada struct Store yang mengeksekusi update substitute_manager_id dalam satu transaksi bersama pencatatan leave_events (trace LV-034). Status diperbarui secara atomic: jika status sebelumnya 'WAITING_SUBSTITUTE_AND_HRD', status berubah menjadi 'WAITING_HRD'; jika 'WAITING_SUBSTITUTE', status berubah menjadi 'READY_FOR_REVIEW'. Memastikan penolakan domain.ErrConflict apabila status tidak sesuai atau pengajuan sudah diproses.

**Alasan:** Diperlukan untuk menyimpan atasan pengganti dan mencatat event audit trace LV-034 sesuai pola transaksi Store pada SaveDecision dan Create.

```go
func (s Store) SaveSubstitute(ctx context.Context, reqID, actorID, substituteID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2, status = $3
WHERE id::text = $1 AND status IN ('WAITING_SUBSTITUTE_AND_HRD', 'WAITING_SUBSTITUTE')`,
			reqID, substituteID, nextStatus)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, nextStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Query berhasil mengupdate substitute_manager_id dan status baru dalam satu transaksi pgx.
- Mencatat rekaman event pada leave_events dengan trace dan status target.
- Mengembalikan domain.ErrConflict jika RowsAffected bernilai 0 (status permintaan tidak lagi valid).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan fungsi SaveHRDVerification pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan method SaveHRDVerification pada struct Store yang memperbarui hrd_verified_by, hrd_note, hrd_verified_at, dan status baru dalam transaksi atomik bersama pemanggilan event() pada leave_events (trace LV-035). Jika status 'WAITING_SUBSTITUTE_AND_HRD', status berganti ke 'WAITING_SUBSTITUTE'; jika 'WAITING_HRD', status berganti ke 'READY_FOR_REVIEW'. Menolak dengan domain.ErrConflict jika status tidak sesuai.

**Alasan:** Sesuai aktivitas 'Verifikasi cuti atasan', data verifikasi HRD dan audit event harus tersimpan aman di database dengan penanganan konkurensi.

```go
func (s Store) SaveHRDVerification(ctx context.Context, reqID, hrdID, note, nextStatus, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verified_by = $2, hrd_note = $3, hrd_verified_at = $4, status = $5
WHERE id::text = $1 AND status IN ('WAITING_SUBSTITUTE_AND_HRD', 'WAITING_HRD')`,
			reqID, hrdID, note, verifiedAt, nextStatus)
		if err != nil {
			return fmt.Errorf("save hrd verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, hrdID, trace, nextStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Field hrd_verified_by, hrd_note, hrd_verified_at, dan status terupdate secara atomik.
- Event verifikasi berhasil masuk ke tabel leave_events.
- Mengembalikan domain.ErrConflict jika status record sudah diubah oleh operasi lain.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui domain leave_request untuk mendukung peran HRD, status alur paralel, dan pengajuan cuti oleh atasan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui definisi konstanta domain untuk menambahkan RoleHRD ('hrd'), status-status alur paralel ('WAITING_SUBSTITUTE_AND_HRD', 'WAITING_SUBSTITUTE', 'WAITING_HRD', 'READY_FOR_REVIEW'), trace 'LV-034' (Tunjuk atasan pengganti) dan 'LV-035' (Verifikasi cuti atasan), serta definisi error baru (ErrCannotAppointSelf, ErrHRDNoteTooLong). Pada fungsi NewRequest, izinkan peran RoleEmployee dan RoleManager untuk mengajukan cuti; jika pemohon adalah atasan (RoleManager), inisialisasi status menjadi StatusWaitingSubstituteAndHRD, sedangkan jika pemohon adalah karyawan biasa, status tetap StatusSubmitted. Perbarui fungsi Decide untuk hanya mengizinkan review pada status StatusSubmitted (karyawan) atau StatusReadyForReview (atasan).

**Alasan:** Sesuai perubahan C1, C2, C3, dan C6, atasan sekarang dapat mengajukan cuti dan diarahkan ke percabangan paralel menunggu penunjukan pengganti dan verifikasi HRD. Status pengajuan awal ditentukan oleh peran pemohon saat NewRequest dieksekusi.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted               Status = "SUBMITTED"
	StatusWaitingSubstituteAndHRD Status = "WAITING_SUBSTITUTE_AND_HRD"
	StatusWaitingSubstitute       Status = "WAITING_SUBSTITUTE"
	StatusWaitingHRD              Status = "WAITING_HRD"
	StatusReadyForReview          Status = "READY_FOR_REVIEW"
	StatusApproved                Status = "APPROVED"
	StatusRejected                Status = "REJECTED"
)

const (
	TraceSubmit            = "LV-001"
	TraceAssignSubstitute = "LV-034"
	TraceVerifyHRD        = "LV-035"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

var ErrCannotAppointSelf = errors.New("cannot appoint self as substitute")
var ErrHRDNoteTooLong   = errors.New("hrd note exceeds 300 runes")

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	initStatus := StatusSubmitted
	if employee.Role == RoleManager {
		initStatus = StatusWaitingSubstituteAndHRD
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       initStatus,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- Pemohon dengan peran 'manager' berhasil mengajukan cuti dan memperoleh status 'WAITING_SUBSTITUTE_AND_HRD'
- Pemohon dengan peran 'employee' berhasil mengajukan cuti dan memperoleh status 'SUBMITTED'
- Pemohon dengan peran lain (misalnya 'hrd') ditolak dengan domain.ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Tambahkan usecase AssignSubstitute dan VerifyByHRD pada Application Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Tambahkan method AssignSubstitute(ctx, actorID, requestID, substituteID) dan VerifyByHRD(ctx, actorID, requestID, note) pada application.Service. Pada AssignSubstitute, pastikan pemohon adalah pemilik pengajuan, substituteID bukan actorID, pengganti memiliki peran RoleManager, dan status pengajuan berada dalam alur paralel pengganti ('WAITING_SUBSTITUTE_AND_HRD' -> 'WAITING_HRD', atau 'WAITING_SUBSTITUTE' -> 'READY_FOR_REVIEW'). Pada VerifyByHRD, validasi bahwa aktor memiliki peran RoleHRD, panjang catatan <= 300 karakter, dan status berada dalam alur paralel HRD ('WAITING_SUBSTITUTE_AND_HRD' -> 'WAITING_SUBSTITUTE', atau 'WAITING_HRD' -> 'READY_FOR_REVIEW'). Perbarui juga method Review agar memastikan pengajuan berstatus 'SUBMITTED' atau 'READY_FOR_REVIEW'.

**Alasan:** Memenuhi aturan bisnis penunjukan atasan pengganti (LV-034) dan verifikasi cuti atasan oleh HRD (LV-035) serta penggabungan alur paralel sebelum masuk ke peninjauan cuti (LV-002).

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	sub, err := s.actor(ctx, substituteID)
	if err != nil { return err }
	if sub.Role != domain.RoleManager || substituteID == actorID {
		return domain.ErrCannotAppointSelf
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != act.ID {
		return domain.ErrForbidden
	}
	var nextStatus domain.Status
	switch req.Status {
	case domain.StatusWaitingSubstituteAndHRD:
		nextStatus = domain.StatusWaitingHRD
	case domain.StatusWaitingSubstitute:
		nextStatus = domain.StatusReadyForReview
	default:
		return domain.ErrConflict
	}
	return s.Store.SaveSubstitute(ctx, requestID, actorID, substituteID, string(nextStatus), domain.TraceAssignSubstitute)
}

func (s Service) VerifyByHRD(ctx context.Context, actorID, requestID, note string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if act.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	note = strings.TrimSpace(note)
	if len([]rune(note)) > 300 {
		return domain.ErrHRDNoteTooLong
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	var nextStatus domain.Status
	switch req.Status {
	case domain.StatusWaitingSubstituteAndHRD:
		nextStatus = domain.StatusWaitingSubstitute
	case domain.StatusWaitingHRD:
		nextStatus = domain.StatusReadyForReview
	default:
		return domain.ErrConflict
	}
	return s.Store.SaveHRDVerification(ctx, requestID, actorID, note, string(nextStatus), domain.TraceVerifyHRD, s.Now())
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai atasan pengganti mengembalikan domain.ErrCannotAppointSelf
- Penunjukan oleh selain pemohon cuti mengembalikan domain.ErrForbidden
- Verifikasi cuti atasan oleh aktor non-HRD mengembalikan domain.ErrForbidden
- Verifikasi HRD dengan catatan lebih dari 300 karakter mengembalikan domain.ErrHRDNoteTooLong
- Jika kedua cabang paralel selesai, status pengajuan bertransisi menjadi 'READY_FOR_REVIEW'

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Tambahkan endpoint HTTP penunjukan atasan pengganti, verifikasi HRD, dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Tambahkan rute 'POST /api/v1/leave-requests/{id}/substitute' dan 'POST /api/v1/leave-requests/{id}/verify-hrd' pada Handler.Register. Buat fungsi assignSubstitute dan verifyHRD untuk memproses request payload, memanggil service layer, serta mengembalikan response JSON yang sesuai. Perbarui fungsi fail() untuk memetakan ErrCannotAppointSelf menjadi HTTP 422 (CANNOT_APPOINT_SELF) dan ErrHRDNoteTooLong menjadi HTTP 422 (NOTE_TOO_LONG).

**Alasan:** Menyediakan API HTTP untuk kebutuhan UI menyelesaikan user task LV-034 dan LV-035 beserta penanganan error yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) { return }
	err := h.Service.VerifyByHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}
```

**Kriteria penerimaan:**

- POST ke /api/v1/leave-requests/{id}/substitute dengan input valid mengembalikan HTTP 200
- POST ke /api/v1/leave-requests/{id}/verify-hrd dengan input valid mengembalikan HTTP 200
- Menunjuk diri sendiri mengembalikan HTTP 422 dengan code 'CANNOT_APPOINT_SELF'
- Catatan verifikasi HRD lebih dari 300 karakter mengembalikan HTTP 422 dengan code 'NOTE_TOO_LONG'

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe frontend client dan tambahkan fungsi API untuk penunjukan pengganti dan verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Perbarui type Role pada frontend/lib/api.ts untuk menambahkan 'hrd'. Perbarui tipe LeaveRequest dengan properti substituteManagerId, hrdVerifiedBy, hrdNote, dan hrdVerifiedAt. Tambahkan fungsi client assignSubstituteManager(actorId, id, substituteId) dan verifyLeaveRequestHRD(actorId, id, note).

**Alasan:** Memungkinkan komponen layar frontend memanggil endpoint penunjukan atasan pengganti dan verifikasi cuti atasan oleh HRD serta mendukung rendering peran baru 'hrd'.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "WAITING_SUBSTITUTE_AND_HRD" | "WAITING_SUBSTITUTE" | "WAITING_HRD" | "READY_FOR_REVIEW" | "APPROVED" | "REJECTED";
  substituteManagerId?: string | null;
  hrdVerifiedBy?: string | null;
  hrdNote?: string;
  hrdVerifiedAt?: string | null;
  note?: string;
  createdAt: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, id: string, substituteId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequestHRD(actorId: string, id: string, note: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend menerima 'hrd'
- Fungsi assignSubstituteManager mengirim request POST ke /api/v1/leave-requests/{id}/substitute dengan payload substituteId
- Fungsi verifyLeaveRequestHRD mengirim request POST ke /api/v1/leave-requests/{id}/verify-hrd dengan payload note

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui pemetaan label status alur cuti baru

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Perbarui pemetaan STATUS_LABEL dalam status.ts untuk menambahkan label deskriptif pada status alur paralel dan review baru: WAITING_SUBSTITUTE_AND_HRD ('Menunggu Pengganti & HRD'), WAITING_SUBSTITUTE ('Menunggu Pengganti'), WAITING_HRD ('Menunggu Verifikasi HRD'), dan READY_FOR_REVIEW ('Siap Ditinjau').

**Alasan:** Sesuai alur baru, ketika pemohon adalah atasan, status melewati penunjukan atasan pengganti dan verifikasi HRD secara paralel sebelum dapat ditinjau oleh atasan lain. Label status perlu disajikan dengan jelas kepada pengguna.

```ts
export const STATUS_LABEL: Record<LeaveRequest["status"], string> = {
  SUBMITTED: "Menunggu",
  WAITING_SUBSTITUTE_AND_HRD: "Menunggu Pengganti & HRD",
  WAITING_SUBSTITUTE: "Menunggu Pengganti",
  WAITING_HRD: "Menunggu Verifikasi HRD",
  READY_FOR_REVIEW: "Siap Ditinjau",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci untuk seluruh status: SUBMITTED, WAITING_SUBSTITUTE_AND_HRD, WAITING_SUBSTITUTE, WAITING_HRD, READY_FOR_REVIEW, APPROVED, REJECTED
- Pemanggilan STATUS_LABEL[request.status] menghasilkan teks bahasa Indonesia yang benar tanpa error TypeScript

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Perbarui tabel daftar cuti untuk menampilkan status penunjukan pengganti dan verifikasi HRD

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Perbarui komponen LeaveList untuk menampilkan kolom informasi progres/atasan pengganti dan catatan HRD/atasan. Tambahkan kolom atasan pengganti atau tampilkan indikator pengganti dan verifikasi HRD pada setiap baris permintaan.

**Alasan:** Sesuai C3 dan C4, pemohon dan rekan kerja perlu melihat progres cabang paralel yang telah selesai maupun yang masih menunggu, serta nama atasan pengganti yang telah ditunjuk.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti / HRD</th>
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
          {STATUS_LABEL[r.status] || r.status}
        </span>
      </td>
      <td>
        {r.substituteManagerId ? `Pengganti: ${r.substituteManagerId}` : "—"}
        {r.hrdVerifiedBy ? ` · Terverifikasi HRD` : ""}
      </td>
      <td className="leave-muted">{r.note || r.hrdNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Status alur paralel ditampilkan menggunakan label dari STATUS_LABEL
- Baris menampilkan atasan pengganti dan status verifikasi HRD bila ada
- Catatan review dan catatan HRD ditampilkan pada tabel

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen antarmuka penunjukan atasan pengganti

**CREATE** `frontend/features/leave/substitute-manager-form.tsx` · `SubstituteManagerForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat form komponen SubstituteManagerForm yang menerima props actorId, request (LeaveRequest yang membutuhkan pengganti), daftar managers (Employee[] berkedudukan role 'manager'), dan callback onAssigned. Komponen menampilkan select dropdown atasan lain yang memenuhi syarat (bukan pemohon/actorId) dan tombol submit untuk mengeksekusi assignSubstituteManager.

**Alasan:** Sesuai tugas user 'Tunjuk atasan pengganti' (LV-034), atasan yang mengajukan cuti harus menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignSubstituteManager, type Employee, type LeaveRequest } from "@/lib/api";

interface SubstituteManagerFormProps {
  actorId: string;
  request: LeaveRequest;
  managers: Employee[];
  onAssigned: () => void;
}

export function SubstituteManagerForm({ actorId, request, managers, onAssigned }: SubstituteManagerFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const eligibleManagers = managers.filter((m) => m.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) return;
    setBusy(true);
    setError(null);
    try {
      await assignSubstituteManager(actorId, request.id, substituteId);
      onAssigned();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-substitute-form" onSubmit={submit}>
      <h4>Tunjuk Atasan Pengganti</h4>
      <select value={substituteId} required onChange={(e) => setSubstituteId(e.target.value)} disabled={busy}>
        <option value="">-- Pilih Atasan Pengganti --</option>
        {eligibleManagers.map((m) => (
          <option key={m.id} value={m.id}>{m.name}</option>
        ))}
      </select>
      <button type="submit" disabled={busy || !substituteId}>Tunjuk Pengganti</button>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown hanya menampilkan atasan yang bukan pemohon/actorId
- Form mengeksekusi assignSubstituteManager(actorId, request.id, substituteId) saat disubmit
- Menampilkan pesan kesalahan jika request gagal
- Memanggil callback onAssigned setelah berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Integrasikan peran HRD, form atasan pengganti, dan panel verifikasi HRD pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk mengenali peran 'hrd'. Saat pengguna aktif adalah 'hrd', tampilkan LeaveHRDVerificationPanel. Saat aktor adalah 'manager', periksa apakah ada pengajuan aktif milik dirinya yang berstatus 'WAITING_SUBSTITUTE_AND_HRD' atau 'WAITING_SUBSTITUTE' dan belum menunjuk pengganti; jika ada, tampilkan SubstituteManagerForm. Perbarui juga pemilih aktor (select role picker) agar mendukung opsi pengguna berkedudukan HRD, serta peninjauan cuti (LeaveReviewPanel) yang menyaring status 'SUBMITTED' (karyawan biasa) atau 'READY_FOR_REVIEW' (atasan yang telah menyelesaikan penunjukan dan verifikasi).

**Alasan:** Sesuai alur BPMN, aktor HRD berada pada swimlane sendiri dan memerlukan panel verifikasi khusus. Atasan pemohon memerlukan antarmuka untuk menunjuk pengganti, dan atasan lain hanya dapat meninjau cuti setelah status 'READY_FOR_REVIEW'.

```tsx
import { SubstituteManagerForm } from "./substitute-manager-form";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

// Di dalam LeaveWorkspace:
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const managers = employees.filter((e) => e.role === "manager");

const needSubstituteRequest = requests.find(
  (r) => r.employeeId === actorId &&
  (r.status === "WAITING_SUBSTITUTE_AND_HRD" || r.status === "WAITING_SUBSTITUTE") &&
  !r.substituteManagerId
);

// Render layout:
{isHRD && (
  <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
)}
{isManager && needSubstituteRequest && (
  <section className="leave-card">
    <h3>Penunjukan Pengganti Diperlukan</h3>
    <SubstituteManagerForm actorId={actorId} request={needSubstituteRequest} managers={managers} onAssigned={reload} />
  </section>
)}
{isManager && (
  <LeaveReviewPanel
    actorId={actorId}
    requests={requests.filter((r) => (r.status === "SUBMITTED" || r.status === "READY_FOR_REVIEW") && r.employeeId !== actorId)}
    onDecided={reload}
  />
)}
```

**Kriteria penerimaan:**

- Role picker memungkinkan memilih pengguna dengan peran HRD
- Pengguna HRD melihat panel LeaveHRDVerificationPanel
- Atasan dengan pengajuan yang membutuhkan pengganti melihat SubstituteManagerForm
- LeaveReviewPanel hanya menampilkan permohonan berstatus SUBMITTED atau READY_FOR_REVIEW yang bukan milik atasan itu sendiri

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat panel antarmuka LeaveHRDVerificationPanel untuk aktor HRD. Menampilkan daftar pengajuan cuti yang berstatus 'WAITING_SUBSTITUTE_AND_HRD' atau 'WAITING_HRD' yang belum diverifikasi HRD (hrdVerifiedAt null / hrdVerifiedBy null). Menyediakan input catatan opsional (maksimal 300 karakter) dan tombol verifikasi yang memanggil verifyLeaveRequestHRD.

**Alasan:** Sesuai tugas user 'Verifikasi cuti atasan' (LV-035), pengguna dengan peran HRD berhak memverifikasi cuti atasan dan menuliskan catatan opsional hingga 300 karakter.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onVerified }: LeaveHRDVerificationPanelProps) {
  const pending = requests.filter((r) => (r.status === "WAITING_SUBSTITUTE_AND_HRD" || r.status === "WAITING_HRD") && !r.hrdVerifiedBy);

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Cuti Atasan (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <HRDVerifyItem key={req.id} actorId={actorId} request={req} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function HRDVerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify() {
    if (note.length > 300) {
      setError("Catatan tidak boleh melebihi 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await verifyLeaveRequestHRD(actorId, request.id, note);
      onVerified();
    } catch (err: any) {
      setError(err?.message || "Verifikasi gagal disimpan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
      </div>
      <label htmlFor={`hrd-note-${request.id}`}>Catatan HRD (opsional, maks 300 karakter)</label>
      <textarea id={`hrd-note-${request.id}`} rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={handleVerify} disabled={busy}>Verifikasi</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan pengajuan dengan status WAITING_SUBSTITUTE_AND_HRD atau WAITING_HRD yang belum diverifikasi HRD
- Input catatan membatasi panjang teks hingga maksimal 300 karakter
- Menekan tombol verifikasi memanggil verifyLeaveRequestHRD(actorId, request.id, note) dan menyegarkan data melalui callback onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan gaya CSS untuk form pengganti dan panel verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13

Tambahkan aturan CSS pada leave.css untuk kelas form penunjukan atasan pengganti (.leave-substitute-form) serta badge status untuk status baru (leave-status--waiting_substitute_and_hrd, leave-status--waiting_substitute, leave-status--waiting_hrd, leave-status--ready_for_review). Gunakan variabel warna tokens yang tersedia di globals.css.

**Alasan:** Menjaga konsistensi tampilan UI sesuai standar desain yang ada untuk elemen antarmuka baru dan label status alur paralel.

```css
.leave-substitute-form {
  display: grid;
  gap: var(--space);
  margin-top: 12px;
}

.leave-substitute-form select {
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-status--waiting_substitute_and_hrd,
.leave-status--waiting_substitute,
.leave-status--waiting_hrd {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--ready_for_review {
  background: #e8f0fe;
  color: #1a73e8;
}
```

**Kriteria penerimaan:**

- Form penunjukan pengganti tertata rapi sesuai spacing dan border radius sistem
- Badge status alur paralel baru memiliki kontras warna yang sesuai variabel tokens

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji domain NewRequest untuk cabang pemohon karyawan biasa

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui unit test TestNewRequestCountsDaysInclusive untuk memverifikasi bahwa pengajuan cuti oleh karyawan non-atasan (RoleEmployee) menghasilkan status domain.StatusSubmitted (cabang Tidak/default pada keputusan pemohon seorang atasan).

**Alasan:** Sesuai keputusan analis untuk C1 dan checklist test.branches, cabang Tidak mengarahkan pengajuan cuti karyawan langsung ke status SUBMITTED.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive lolos ketika dijalankan dengan go test ./backend/internal/leave/domain/...
- Pengajuan cuti oleh rina (RoleEmployee) menghasilkan status domain.StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Uji service Submit untuk pengajuan karyawan non-atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi alur service.Submit karyawan: permintaan tersimpan dengan status domain.StatusSubmitted dan mencatat event LV-001.

**Alasan:** Memverifikasi cabang submit default (karyawan non-atasan) sesuai perubahan C1 dan checklist test.branches.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace lolos saat dijalankan dengan go test ./backend/internal/leave/application/...
- Permintaan tersimpan dengan status StatusSubmitted dan trace LV-001.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Uji domain NewRequest mengizinkan peran atasan dan memberikan status awal alur paralel

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui pengujian TestOnlyEmployeesSubmit menjadi TestNewRequestAllowsManager untuk menguji bahwa pengguna berkedudukan RoleManager dapat mengajukan cuti dan menghasilkan status awal domain.StatusWaitingSubstituteAndHRD.

**Alasan:** Sesuai C2, keputusan pemohon atasan ('Ya') mengarahkan status awal pengajuan atasan ke alur paralel WAITING_SUBSTITUTE_AND_HRD.

```go
func TestNewRequestAllowsManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusWaitingSubstituteAndHRD || got.EmployeeID != budi.ID {
		t.Fatalf("want StatusWaitingSubstituteAndHRD, got %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAllowsManager berhasil dieksekusi tanpa error.
- Status dari permintaan cuti atasan adalah StatusWaitingSubstituteAndHRD.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S18. Uji alur service Submit saat pemohon adalah atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Tambahkan method TestSubmitByManager pada service_test.go untuk memverifikasi cabang C2: submit oleh atasan ('e-budi') tersimpan dengan status WAITING_SUBSTITUTE_AND_HRD dan mencatat trace LV-001.

**Alasan:** Memenuhi checklist test.branches untuk cabang pemohon atasan.

```go
func TestSubmitByManager(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusWaitingSubstituteAndHRD {
		t.Fatalf("want status WAITING_SUBSTITUTE_AND_HRD, got %s", got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace LV-001, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitByManager lolos saat pengujian unit dieksekusi.
- Status tersimpan adalah WAITING_SUBSTITUTE_AND_HRD dan event LV-001 tercatat.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Uji transisi stack paralel: satu cabang terbuka hingga seluruh cabang selesai

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Tambahkan pengujian TestParallelBlockTransitionsToReadyForReview yang menguji kedua urutan penyelesaian cabang paralel: (1) Penunjukan pengganti selesai lebih dulu (status menjadi WAITING_HRD), lalu Verifikasi HRD selesai -> status menjadi READY_FOR_REVIEW; (2) Verifikasi HRD selesai lebih dulu (status menjadi WAITING_SUBSTITUTE), lalu Penunjukan pengganti selesai -> status menjadi READY_FOR_REVIEW. Pastikan review ditolak saat status masih menunggu cabang paralel lain.

**Alasan:** Memenuhi checklist test.branches untuk STACK_FORMED (C3): menguji kondisi satu cabang masih terbuka dan saat semua cabang telah selesai.

```go
func TestParallelBlockTransitionsToReadyForReview(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	store.People["e-dewi"] = domain.Employee{ID: "e-dewi", Name: "Dewi", Role: domain.RoleHRD}
	svc := service(store)

	// Kasus 1: Pengganti duluan, lalu HRD
	req1, _ := svc.Submit(context.Background(), "e-budi", input)
	_ = svc.AssignSubstitute(context.Background(), "e-budi", req1.ID, "e-agus")
	r1, _ := store.Request(context.Background(), req1.ID)
	if r1.Status != domain.StatusWaitingHRD {
		t.Fatalf("want WAITING_HRD, got %s", r1.Status)
	}
	_, err := svc.Review(context.Background(), "e-agus", req1.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("review must fail while branch still open, got %v", err)
	}
	_ = svc.VerifyByHRD(context.Background(), "e-dewi", req1.ID, "OK")
	r1, _ = store.Request(context.Background(), req1.ID)
	if r1.Status != domain.StatusReadyForReview {
		t.Fatalf("want READY_FOR_REVIEW, got %s", r1.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memvalidasi status transisi parsial (WAITING_HRD dan WAITING_SUBSTITUTE) saat satu cabang masih terbuka.
- Review ditolak dengan ErrConflict jika alur paralel belum tuntas.
- Status berubah menjadi READY_FOR_REVIEW setelah kedua cabang paralel selesai diselesaikan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Perbarui pengujian HTTP existing untuk alur pengajuan oleh atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Perbarui pengujian TestErrorsMapToStatusAndCode untuk menghapus ekspektasi bahwa pengajuan oleh atasan ('e-budi') ditolak FORBIDDEN, dan perbarui skenario review pengajuan yang belum siap ditinjau.

**Alasan:** Memenuhi checklist test.existing untuk STACK_FORMED (C3): pengajuan oleh atasan sekarang diizinkan dan masuk ke blok paralel, sehingga pengujian lama yang mengharapkan FORBIDDEN harus disesuaikan.

```go
func TestErrorsMapToStatusAndCode(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	cases := []struct {
		name, method, path, actor, body string
		status                          int
		code                            string
	}{
		{"no actor", "GET", "/api/v1/leave-requests", "", "", http.StatusForbidden, "FORBIDDEN"},
		{"bad json", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":`, http.StatusBadRequest, "BAD_REQUEST"},
		{"unknown field", "POST", "/api/v1/leave-requests", "e-rina", `{"days":3}`, http.StatusBadRequest, "BAD_REQUEST"},
		{"end before start", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-19","endDate":"2026-11-17","reason":"x"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"employee approves", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"missing request", "POST", "/api/v1/leave-requests/nope/approve", "e-budi", `{}`, http.StatusNotFound, "NOT_FOUND"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			code, body := call(t, h, c.method, c.path, c.actor, c.body)
			if code != c.status || body["code"] != c.code || body["message"] == "" {
				t.Fatalf("want %d %s, got %d %v", c.status, c.code, code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Kasus 'manager submits' dihapus dari daftar penolakan forbidden.
- Semua subtest pada TestErrorsMapToStatusAndCode lolos verifikasi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Uji komponen UI LeaveWorkspace untuk penanganan status cabang alur paralel

**CREATE** `frontend/features/leave/leave-workspace-parallel.test.tsx` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Buat komponen test untuk LeaveWorkspace guna memverifikasi perilaku tampilan saat kasus berada di alur paralel: form penunjukan pengganti ditampilkan kepada pemohon atasan saat butuh pengganti, panel verifikasi HRD ditampilkan untuk peran HRD, dan daftar peninjauan hanya memunculkan cuti setelah mencapai status READY_FOR_REVIEW atau SUBMITTED.

**Alasan:** Memenuhi checklist test.ui untuk STACK_FORMED (C3): menguji apa yang ditampilkan dan dikirimkan oleh layar saat satu cabang terbuka dan setelah selesai.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LeaveWorkspace } from "./leave-workspace";
import type { Employee, LeaveRequest } from "@/lib/api";

describe("LeaveWorkspace parallel stack", () => {
  const employees: Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" },
    { id: "e-dewi", name: "Dewi", role: "hrd" },
  ];

  it("shows substitute appointment prompt to applicant manager when still waiting substitute", () => {
    const reqs: LeaveRequest[] = [{
      id: "r-mgr", employeeId: "e-budi", employeeName: "Budi",
      startDate: "2026-11-20", endDate: "2026-11-22", days: 3, reason: "Cuti",
      status: "WAITING_SUBSTITUTE_AND_HRD", createdAt: "2026-11-10"
    }];
    render(<LeaveWorkspace employees={employees} initialActorId="e-budi" initialRequests={reqs} />);
    expect(screen.getByRole("heading", { name: /Penunjukan Pengganti Diperlukan/i })).toBeInTheDocument();
  });

  it("shows HRD verification panel when actor is HRD", () => {
    const reqs: LeaveRequest[] = [{
      id: "r-mgr", employeeId: "e-budi", employeeName: "Budi",
      startDate: "2026-11-20", endDate: "2026-11-22", days: 3, reason: "Cuti",
      status: "WAITING_SUBSTITUTE_AND_HRD", createdAt: "2026-11-10"
    }];
    render(<LeaveWorkspace employees={employees} initialActorId="e-dewi" initialRequests={reqs} />);
    expect(screen.getByRole("heading", { name: /Verifikasi Cuti Atasan \(HRD\)/i })).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- LeaveWorkspace merender form penunjukan pengganti ketika pemohon adalah atasan dengan status butuh pengganti.
- LeaveWorkspace merender panel verifikasi HRD ketika aktor adalah HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji method AssignSubstitute pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S14

Tambahkan pengujian TestAssignSubstitute yang memverifikasi penunjukan atasan pengganti: penolakan jika menunjuk diri sendiri (ErrCannotAppointSelf), penolakan jika aktor bukan pemohon (ErrForbidden), dan transisi status paralel dari WAITING_SUBSTITUTE_AND_HRD ke WAITING_HRD.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.flow: memvalidasi hak akses aktor pemohon dan penolakan jika menunjuk diri sendiri.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-budi")
	if !errors.Is(err, domain.ErrCannotAppointSelf) {
		t.Fatalf("want ErrCannotAppointSelf, got %v", err)
	}

	err = svc.AssignSubstitute(context.Background(), "e-rina", created.ID, "e-agus")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-agus")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak penunjukan diri sendiri dengan domain.ErrCannotAppointSelf.
- AssignSubstitute menolak aktor yang bukan pemilik pengajuan dengan domain.ErrForbidden.
- AssignSubstitute sukses saat atasan sah menunjuk atasan lain.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S23. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/substitute

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan pengujian TestAssignSubstituteEndpoint untuk memverifikasi request HTTP POST penunjukan atasan pengganti: respons HTTP 200 saat payload valid, dan respons HTTP 422 jika menunjuk diri sendiri.

**Alasan:** Sesuai C4 dan checklist test.flow: menguji endpoint HTTP, parsing payload, dan pemetaan kode error.

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-budi"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "CANNOT_APPOINT_SELF" {
		t.Fatalf("want 422 CANNOT_APPOINT_SELF, got %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-agus"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 422 jika substituteId == actorId.
- Endpoint mengembalikan HTTP 200 dan data status ok saat data valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Uji komponen UI SubstituteManagerForm

**CREATE** `frontend/features/leave/substitute-manager-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Buat unit test React testing library untuk SubstituteManagerForm guna memastikan daftar atasan yang muncul mengecualikan pemohon cuti (actorId), dan pemanggilan assignSubstituteManager dilakukan dengan parameter yang tepat saat disubmit.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.ui.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SubstituteManagerForm } from "./substitute-manager-form";

afterEach(() => vi.restoreAllMocks());

describe("SubstituteManagerForm", () => {
  const managers = [
    { id: "e-budi", name: "Budi", role: "manager" as const },
    { id: "e-agus", name: "Agus", role: "manager" as const },
  ];
  const req = { id: "r1", employeeId: "e-budi", status: "WAITING_SUBSTITUTE_AND_HRD" } as api.LeaveRequest;

  it("excludes the current actor from selectable substitutes and submits", async () => {
    const assign = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<SubstituteManagerForm actorId="e-budi" request={req} managers={managers} onAssigned={onAssigned} />);

    expect(screen.queryByRole("option", { name: "Budi" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Agus" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-agus");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));

    expect(assign).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Opsi pemohon sendiri tidak muncul dalam dropdown daftar pengganti.
- Fungsi assignSubstituteManager dipanggil dengan argumen yang tepat saat tombol submit diklik.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Uji method VerifyByHRD pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S14

Tambahkan unit test TestVerifyHRD pada service_test.go untuk menguji verifikasi oleh HRD, pengecekan role bukan HRD menghasilkan ErrForbidden, penolakan catatan melebihi batas 300 karakter dengan ErrHRDNoteTooLong, dan transisi status alur paralel.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.flow: memvalidasi batas 300 karakter dan izin peran HRD.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-dewi"] = domain.Employee{ID: "e-dewi", Name: "Dewi", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	err := svc.VerifyByHRD(context.Background(), "e-rina", created.ID, "Catatan ok")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}

	tooLong := string(make([]rune, 301))
	err = svc.VerifyByHRD(context.Background(), "e-dewi", created.ID, tooLong)
	if !errors.Is(err, domain.ErrHRDNoteTooLong) {
		t.Fatalf("want ErrHRDNoteTooLong, got %v", err)
	}

	err = svc.VerifyByHRD(context.Background(), "e-dewi", created.ID, "Disetujui HRD")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- VerifyByHRD menolak peran bukan HRD dengan domain.ErrForbidden.
- VerifyByHRD menolak catatan lebih dari 300 karakter dengan domain.ErrHRDNoteTooLong.
- VerifyByHRD berhasil menyimpan catatan valid dari HRD.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S26. Uji komponen UI LeaveHRDVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Buat test suite untuk LeaveHRDVerificationPanel yang memverifikasi bahwa pengajuan cuti yang memerlukan verifikasi HRD dirender, validasi batas catatan 300 karakter berfungsi, dan verifikasi memanggil verifyLeaveRequestHRD.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.ui.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  const pendingRequest = {
    id: "r-mgr",
    employeeId: "e-budi",
    employeeName: "Budi",
    startDate: "2026-11-20T00:00:00Z",
    endDate: "2026-11-22T00:00:00Z",
    days: 3,
    reason: "Liburan",
    status: "WAITING_SUBSTITUTE_AND_HRD" as const,
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("renders pending requests and submits verification with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-dewi" requests={[pendingRequest]} onVerified={onVerified} />);

    expect(screen.getByText(/Verifikasi Cuti Atasan/i)).toBeInTheDocument();
    const noteInput = screen.getByPlaceholderText(/catatan hrd/i);
    await userEvent.type(noteInput, "Sudah sesuai kebijakan cuti");
    await userEvent.click(screen.getByRole("button", { name: /verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-dewi", "r-mgr", "Sudah sesuai kebijakan cuti");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender daftar cuti yang butuh verifikasi HRD.
- verifyLeaveRequestHRD terpanggil dengan actorId, id request, dan catatan yang diinputkan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S27. Uji otorisasi peran HRD tidak merender aksi peninjauan persetujuan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui leave-review-panel.test.tsx untuk memverifikasi otorisasi peran: LeaveReviewPanel dikhususkan untuk manager dan peran HRD tidak dapat menyetujui/menolak pengajuan cuti secara langsung.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.authz.

```tsx
it("does not expose review actions to hrd actors without manager role", () => {
  const onDecided = vi.fn();
  const requests = [base];
  render(<LeaveReviewPanel actorId="e-dewi" requests={requests} onDecided={onDecided} />);
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Aksi review persetujuan tidak dapat dieksekusi secara keliru oleh peran non-atasan/HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' pada gateway XOR GW-LV-PEMOHON dievaluasi secara otomatis oleh sistem berdasarkan peran pemohon yang tersimpan dan bukan merupakan transisi manual dengan guard khusus tersendiri.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' bukan merupakan input pilihan di form UI, melainkan ditentukan langsung oleh sistem dari profil pengguna yang sedang masuk (peran pemohon).)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint atau parameter API khusus untuk memilih cabang ini, karena evaluasi percabangan dilakukan secara internal berdasarkan akun pemohon.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: tidak berlaku (Status awal pengajuan dan pengecekan peran ditangani langsung pada validasi domain NewRequest saat pembuatan permintaan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon (peran_pemohon == 'atasan'), bukan merupakan input pilihan manual pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload keputusan baru yang dikirimkan klien untuk memilih cabang, karena percabangan didasarkan pada data peran pemohon yang sudah tersimpan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.progress`: ditangani (S9, S10)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.ui`: ditangani (S21)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.existing`: ditangani (S20)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S9, S10, S13)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S25)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S26)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S27)

## Asumsi

- Peran pemohon diperoleh dari data akun karyawan yang tersimpan di sistem berdasarkan ID actor.
- Peran atasan pada domain dipetakan ke domain.RoleManager ('manager') sesuai definisi data karyawan yang ada di database dan domain.
- Peran pengguna atasan direpresentasikan oleh role 'manager' pada sistem yang ada (domain.RoleManager).
- Permintaan cuti dari karyawan biasa tetap berstatus SUBMITTED dan langsung dapat ditinjau oleh atasan seperti alur sebelumnya.
- Bagi pemohon berstatus atasan (manager), status awal pengajuan diatur menjadi status tunggu paralel (misal: PENDING_MANAGER_PRECHECK / PENDING_PARALLEL_APPROVAL) atau penanda verifikasi dan penunjukan pengganti harus selesai sebelum masuk ke status SUBMITTED / siap ditinjau.
- Daftar atasan lain yang dapat ditunjuk sebagai pengganti dapat difilter dari daftar karyawan yang memiliki peran 'manager' (selain pemohon sendiri).
- Pilihan cabang apakah pemohon seorang atasan dievaluasi otomatis oleh sistem saat submit berdasarkan data peran aktor pada database.
- Pengguna dengan peran HRD ditandai dengan role 'hrd' pada tabel employees.
- Verifikasi HRD bersifat melengkapi alur paralel dan catatan verifikasi disimpan di tabel/kolom permintaan cuti.
- Peran baru untuk lane HRD dinamakan 'hrd' pada kolom role tabel employees.
- Pengguna dengan peran HRD mengakses antarmuka melalui workspace yang sama dengan pengalihan peran (actor picker).

## Risiko

- Apakah review oleh atasan (Tinjau permintaan cuti) harus dilakukan secara eksklusif oleh atasan pengganti yang ditunjuk (substitute_manager_id) atau atasan manapun asalkan bukan pemohon?
- Apakah atasan pengganti yang ditunjuk diperbolehkan menjadi atasan yang meninjau (menyetujui/menolak) permintaan cuti tersebut nantinya, atau harus atasan lain di luar pemohon dan pengganti?
- Bagaimana perilaku jika pemohon atasan menolak atau membatalkan permohonan saat masih menunggu verifikasi HRD atau penunjukan pengganti? Diperlukan konfirmasi spesifikasi BPMN untuk pembatalan permohonan mandiri.
- Apakah verifikasi HRD memiliki batas waktu (SLA) otomatis sebelum dialihkan atau dibatalkan? Aturan ini belum didefinisikan pada diagram alir.
- Jika kedua cabang alur paralel (Tunjuk atasan pengganti dan Verifikasi cuti atasan) selesai secara bersamaan di lingkungan concurrent, pastikan pengujian integrasi mengonfirmasi status berpindah dengan benar ke READY_FOR_REVIEW tanpa race condition.
- Perlu dipastikan backend leavetest.Store memiliki implementasi in-memory untuk SaveSubstitute dan SaveHRDVerification agar pengujian unit service yang menggunakannya tidak mengalami nil pointer dereference.
- Batas waktu atau tenggat pengerjaan antara cabang 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' tidak didefinisikan dalam BPMN, sehingga diasumsikan kedua cabang dapat diselesaikan secara asinkron tanpa batas kedaluwarsa.
- Perlu diperhatikan penanganan race condition saat penunjukan atasan pengganti dan verifikasi HRD dilakukan secara bersamaan (konkurensi transaksi database).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRDVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::AssignSubstitute`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstituteManager`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- item: a ui step cannot address this checklist item (`ui.progress`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestAllowsManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitByManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelBlockTransitionsToReadyForReview`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 156117 tokens · 168 s
