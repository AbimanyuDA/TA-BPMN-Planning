# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:12 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti baru untuk peran atasan dengan percabangan XOR-AND stack. Jika pemohon adalah atasan, alur bercabang paralel ke penunjukan atasan pengganti dan verifikasi HRD (lane baru) sebelum masuk ke tahap peninjauan. Rencana mencakup pembaruan migrasi database, model domain, usecase/service backend, endpoint API, antarmuka frontend, dan pengujian menyeluruh.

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

- **Perlu dikonfirmasi**: Apakah atasan pengganti yang ditunjuk harus menyetujui penunjukan tersebut sebelum permintaan cuti dapat ditinjau, atau cukup ditunjuk saja oleh atasan yang mengajukan?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak pengajuan secara langsung atau hanya berupa konfirmasi kelayakan dengan catatan?
- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti harus diselesaikan sebelum peninjauan cuti (LV-002) dapat diproses oleh atasan lain?
- **Perlu dikonfirmasi**: Apakah HRD memiliki opsi untuk menolak langsung cuti atasan pada tahap verifikasi, atau apakah HRD hanya mencatat catatan/rekomendasi dan melanjutkan alur ke persetujuan paralel?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16 |
| Tunjuk atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10 | S15, S16, S17 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7 | S8, S9, S11, S12, S14 | S18, S19, S20 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7 | S8, S9, S12, S13, S14 | S21, S22 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S8, S10 | S23 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema database untuk peran HRD, penunjukan pengganti, verifikasi HRD, dan status alur paralel cuti atasan

**CREATE** `backend/migrations/000003_manager_leave_stack.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan peran 'hrd' pada tabel employees, menambah data demo akun HRD, serta memperbarui tabel leave_requests dengan status baru ('AWAITING_PARALLEL', 'SUBMITTED', 'APPROVED', 'REJECTED'), kolom penunjukan pengganti (delegate_id merujuk ke employees.id), kolom verifikasi HRD (hrd_verified_by, hrd_note dengan batas 300 karakter, hrd_verified_at), dan constraint pengecekan bahwa delegate bukan pemohon sendiri.

**Alasan:** Sesuai keputusan analis C3, C4, C5, dan C6, penambahan alur paralel atasan membutuhkan peran HRD pada database, penyimpanan delegasi atasan lain (bukan dirinya sendiri), catatan verifikasi HRD maks 300 karakter, dan status alur proses.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_PARALLEL', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_verified_at TIMESTAMPTZ;

ALTER TABLE leave_requests ADD CONSTRAINT chk_hrd_note_len CHECK (char_length(hrd_note) <= 300);
ALTER TABLE leave_requests ADD CONSTRAINT chk_delegate_not_self CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_stack.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Role 'hrd' valid untuk disimpan di tabel employees dan akun demo Siti tersimpan.
- Status 'AWAITING_PARALLEL' valid pada tabel leave_requests.
- Penolakan DB terjadi jika delegate_id sama dengan employee_id atau hrd_note melebihi 300 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk skema alur paralel cuti atasan dan peran HRD

**CREATE** `backend/migrations/000003_manager_leave_stack.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menghapus kolom delegate_id, hrd_verified_by, hrd_note, hrd_verified_at dari leave_requests, mengembalikan check constraint status dan role ke versi sebelumnya, serta menghapus data demo karyawan HRD.

**Alasan:** Menjaga konsistensi migrasi naik dan turun pada perkakas migrasi database sesuai konvensi migration di folder backend/migrations.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_delegate_not_self,
    DROP CONSTRAINT IF EXISTS chk_hrd_note_len,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_by,
    DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_stack.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui implementasi store Postgres untuk mendukung Create, SaveDelegate, dan SaveHRDVerification dengan sinkronisasi XOR-AND stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 92%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Perbarui pemindaian kolom baru pada query store. Buat metode SaveDelegate untuk menyimpan delegate_id (hanya jika pemohon berstatus AWAITING_PARALLEL dan belum memiliki delegate_id). Buat metode SaveHRDVerification untuk menyimpan hrd_verified_by, hrd_note, dan hrd_verified_at. Pada masing-masing method, jika kedua cabang paralel kini telah terisi (delegate_id IS NOT NULL dan hrd_verified_by IS NOT NULL), transisikan status permintaan ke 'SUBMITTED' agar dapat masuk ke tahap peninjauan.

**Alasan:** Mengimplementasikan sinkronisasi parallel join [R2] secara atomik dalam transaksi Postgres, sehingga permintaan cuti hanya berstatus 'SUBMITTED' (siap ditinjau) setelah kedua cabang selesai.

```go
func (s Store) SaveDelegate(ctx context.Context, reqID string, delegateID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var empID string
		var hrdBy *string
		err := tx.QueryRow(ctx, `SELECT employee_id, hrd_verified_by FROM leave_requests WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND delegate_id IS NULL FOR UPDATE`, reqID).Scan(&empID, &hrdBy)
		if err != nil { return domain.ErrConflict }
		if empID == delegateID { return domain.ErrSelfDelegation }
		nextStatus := domain.StatusAwaitingParallel
		if hrdBy != nil { nextStatus = domain.StatusSubmitted }
		_, err = tx.Exec(ctx, `UPDATE leave_requests SET delegate_id = $2, status = $3 WHERE id::text = $1`, reqID, delegateID, nextStatus)
		if err != nil { return err }
		return event(ctx, tx, reqID, empID, trace, string(nextStatus), nil)
	})
}

func (s Store) SaveHRDVerification(ctx context.Context, reqID string, hrdID string, note string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var delID *string
		err := tx.QueryRow(ctx, `SELECT delegate_id FROM leave_requests WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND hrd_verified_by IS NULL FOR UPDATE`, reqID).Scan(&delID)
		if err != nil { return domain.ErrConflict }
		nextStatus := domain.StatusAwaitingParallel
		if delID != nil { nextStatus = domain.StatusSubmitted }
		_, err = tx.Exec(ctx, `UPDATE leave_requests SET hrd_verified_by = $2, hrd_note = $3, hrd_verified_at = NOW(), status = $4 WHERE id::text = $1`, reqID, hrdID, note, nextStatus)
		if err != nil { return err }
		return event(ctx, tx, reqID, hrdID, trace, string(nextStatus), nil)
	})
}
```

**Kriteria penerimaan:**

- SaveDelegate gagal jika pemohon mencoba menunjuk dirinya sendiri.
- SaveDelegate dan SaveHRDVerification dapat dieksekusi secara independen pada permintaan berstatus AWAITING_PARALLEL.
- Jika kedua cabang telah terpenuhi, status permintaan diperbarui menjadi SUBMITTED dan event tercatat di leave_events.
- Upaya kedua kali untuk mengeksekusi SaveDelegate atau SaveHRDVerification yang sudah dilakukan mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui definisi tipe Role, Status, konstanta Trace, dan struct domain LeaveRequest untuk mendukung alur paralel atasan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD ('hrd'), StatusAwaitingParallel ('AWAITING_PARALLEL'), konstanta trace untuk tugas baru (TraceDelegate = 'LV-00X-DEL', TraceVerifyHRD = 'LV-00X-HRD'), serta menambahkan field DelegateID, HRDVerifiedBy, HRDNote, dan HRDVerifiedAt pada struct LeaveRequest. Juga mendefinisikan error baru ErrSelfDelegation, ErrHRDNoteTooLong, dan ErrBranchAlreadyCompleted.

**Alasan:** Mendukung status tunggu percabangan paralel serta data yang ditangkap pada aktivitas 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' sebelum bertransisi ke 'Tinjau permintaan cuti' (StatusSubmitted).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusAwaitingParallel Status = "AWAITING_PARALLEL"
	StatusSubmitted        Status = "SUBMITTED"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

var (
	ErrSelfDelegation         = errors.New("cannot delegate to self")
	ErrHRDNoteTooLong         = errors.New("hrd note exceeds 300 characters")
	ErrBranchAlreadyCompleted = errors.New("branch already completed")
)

type LeaveRequest struct {
	ID            string
	EmployeeID    string
	EmployeeName  string
	StartDate     time.Time
	EndDate       time.Time
	Days          int
	Reason        string
	Status        Status
	DelegateID    *string
	HRDVerifiedBy *string
	HRDNote       string
	HRDVerifiedAt *time.Time
	ReviewerID    *string
	ReviewNote    string
	CreatedAt     time.Time
	DecidedAt     *time.Time
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd' dan StatusAwaitingParallel bernilai 'AWAITING_PARALLEL'.
- Struct LeaveRequest memuat field DelegateID, HRDVerifiedBy, HRDNote, HRDVerifiedAt.
- Error domain ErrSelfDelegation dan ErrHRDNoteTooLong didefinisikan dengan benar.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui pembuatan permintaan cuti dan evaluasi guard percabangan peran pemohon

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S4

Perbarui fungsi NewRequest agar menerima pemohon dengan peran RoleEmployee maupun RoleManager. Jika pemohon memiliki peran RoleManager, status awal diset ke StatusAwaitingParallel; sedangkan jika pemohon adalah RoleEmployee, status awal diset ke StatusSubmitted. Selain itu, perbarui fungsi validasi review (CanReview / Decide) untuk memastikan permintaan dengan status StatusAwaitingParallel belum dapat ditinjau dan menolak peninjauan oleh pemohon sendiri.

**Alasan:** Sesuai keputusan XOR 'Pemohon seorang atasan?', atasan boleh mengajukan cuti dan langsung masuk ke jalur paralel (StatusAwaitingParallel), sedangkan karyawan biasa langsung masuk ke StatusSubmitted untuk ditinjau.

```go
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
	initialStatus := StatusSubmitted
	if employee.Role == RoleManager {
		initialStatus = StatusAwaitingParallel
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       initialStatus,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusAwaitingParallel ketika employee.Role bernilai RoleManager
- NewRequest menghasilkan status StatusSubmitted ketika employee.Role bernilai RoleEmployee
- NewRequest mengembalikan ErrForbidden jika employee.Role bukan RoleEmployee atau RoleManager

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Tambahkan usecase AssignDelegate dan VerifyByHRD pada Application Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S4

Tambahkan method AssignDelegate dan VerifyByHRD pada struct Service. AssignDelegate memeriksa bahwa aktor adalah pemohon permintaan cuti (atasan) dan calon delegasi memiliki peran RoleManager serta bukan diri sendiri. VerifyByHRD memastikan bahwa aktor memiliki peran RoleHRD dan panjang catatan HRD tidak melebihi 300 karakter. Masing-masing fungsi kemudian mendelegasikan pembaruan data ke store (SaveDelegate dan SaveHRDVerification) dengan konstanta trace yang relevan.

**Alasan:** Masing-masing cabang paralel dari XOR-AND stack (Tunjuk atasan pengganti dan Verifikasi cuti atasan) diselesaikan secara independen melalui use case masing-masing.

```go
func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	delegate, err := s.actor(ctx, delegateID)
	if err != nil { return err }
	if delegate.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	if actor.ID == delegate.ID {
		return domain.ErrSelfDelegation
	}
	return s.Store.SaveDelegate(ctx, requestID, delegate.ID, "LV-034")
}

func (s Service) VerifyByHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	if len([]rune(note)) > 300 {
		return domain.ErrHRDNoteTooLong
	}
	return s.Store.SaveHRDVerification(ctx, requestID, actor.ID, strings.TrimSpace(note), "LV-035")
}
```

**Kriteria penerimaan:**

- AssignDelegate menolak jika delegateID sama dengan actorID dengan domain.ErrSelfDelegation
- AssignDelegate menolak jika delegate bukan RoleManager dengan domain.ErrForbidden
- VerifyByHRD menolak jika aktor bukan RoleHRD dengan domain.ErrForbidden
- VerifyByHRD menolak jika panjang note melebihi 300 karakter dengan domain.ErrHRDNoteTooLong

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Daftarkan endpoint HTTP POST untuk assign delegate dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Perbarui Handler.Register untuk mendaftarkan route POST /api/v1/leave-requests/{id}/delegate dan POST /api/v1/leave-requests/{id}/verify-hrd. Tambahkan method assignDelegate untuk mem-parse body JSON { "delegate_id": string } dan memanggil h.Service.AssignDelegate. Tambahkan method verifyHRD untuk mem-parse { "note": string } dan memanggil h.Service.VerifyHRD. Berikan penanganan error HTTP yang sesuai (400 untuk validasi, 403 untuk forbidden, 409 untuk conflict).

**Alasan:** Masing-masing tugas paralel memerlukan endpoint API tersendiri sesuai checklist api.parallel dan api.endpoint.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in struct { DelegateID string `json:"delegate_id"` }
	if !decode(w, r, &in) { return }
	err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in struct { Note string `json:"note"` }
	if !decode(w, r, &in) { return }
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/delegate berhasil dieksekusi dan mengembalikan status 200
- POST /api/v1/leave-requests/{id}/verify-hrd berhasil dieksekusi dan mengembalikan status 200
- Error dari service dipetakan ke response HTTP status code yang tepat melalui helper fail

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface klien frontend dengan tipe peran HRD dan fungsi API cabang paralel

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Perbarui type Role untuk menyertakan 'hrd'. Tambahkan field delegate_id, hrd_verified_by, hrd_note, dan hrd_verified_at pada interface LeaveRequest. Tambahkan fungsi client API assignDelegate dan verifyLeaveRequestHRD yang memanggil endpoint HTTP masing-masing.

**Alasan:** Klien frontend membutuhkan tipe data Role yang lengkap serta fungsi pemanggil API untuk melakukan penunjukan atasan pengganti dan verifikasi HRD.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "AWAITING_PARALLEL" | "APPROVED" | "REJECTED";
  delegate_id?: string | null;
  hrd_verified_by?: string | null;
  hrd_note?: string;
  hrd_verified_at?: string | null;
  reviewer_id?: string | null;
  review_note?: string;
  created_at: string;
  decided_at?: string | null;
}

export function assignDelegate(actorId: string, id: string, delegateId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}

export function verifyLeaveRequestHRD(actorId: string, id: string, note: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'
- assignDelegate mengirimkan POST ke /api/v1/leave-requests/{id}/delegate dengan header X-Actor-Id
- verifyLeaveRequestHRD mengirimkan POST ke /api/v1/leave-requests/{id}/verify-hrd dengan payload note

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui pemetaan label status dan helper status cabang paralel

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Perbarui kamus STATUS_LABEL untuk menyertakan status baru 'AWAITING_PARALLEL' dengan label 'Menunggu Paralel'. Tambahkan helper pendukung untuk membaca status cabang paralel (apakah penunjukan atasan pengganti sudah selesai atau verifikasi HRD sudah selesai) guna mendukung penanda status dan label progres di tabel dan panel.

**Alasan:** Sesuai kebutuhan alur stack XOR-AND C3, C4, dan C5, serta checklist ui.status_label pada aktivitas penunjukan delegasi dan verifikasi HRD, status pengajuan cuti atasan yang menunggu penyelesaian kedua cabang paralel membutuhkan label dan status pelacak yang jelas.

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  AWAITING_PARALLEL: "Menunggu Paralel",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function getParallelBranchStatus(req: LeaveRequest) {
  return {
    delegateDone: Boolean(req.delegate_id),
    hrdDone: Boolean(req.hrd_verified_by),
  };
}
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_PARALLEL'] mengembalikan string 'Menunggu Paralel'.
- STATUS_LABEL untuk SUBMITTED, APPROVED, dan REJECTED tetap tidak berubah.
- Helper status cabang paralel mengembalikan boolean status pengisian atasan pengganti dan verifikasi HRD secara akurat.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Integrasikan lane HRD, navigasi aktor, dan progres cabang paralel pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Perbarui komponen LeaveWorkspace untuk mendukung peran 'hrd' pada penentuan aktor dan navigasi alur. Jika pengguna aktif adalah HRD, tampilkan LeaveHrdVerificationPanel dan sembunyikan form pengajuan cuti serta peninjauan atasan. Jika pengguna adalah manajer dengan pengajuan paralel yang belum selesai, tampilkan LeaveDelegatePanel. Tampilkan indikator progres cabang paralel bagi pengajuan yang berstatus AWAITING_PARALLEL.

**Alasan:** Memenuhi checklist ui.progress untuk menampilkan status penyelesaian cabang paralel dan ui.navigation untuk navigasi lane HRD baru.

```tsx
  const isManager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  return (
    <main className="leave-page">
      <header className="leave-header">
        {/* header and actor selector */}
      </header>
      <div className="leave-grid">
        {!isHRD && (
          <div className="leave-sidebar">
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
            {isManager && (
              <LeaveDelegatePanel actorId={actorId} requests={requests} employees={employees} onDelegated={reload} />
            )}
          </div>
        )}
        <div className="leave-content">
          {isHRD && (
            <LeaveHrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
          )}
          {isManager && (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          )}
          <LeaveList title="Daftar Permintaan Cuti" requests={requests} showEmployee={isManager || isHRD} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat LeaveHrdVerificationPanel dan tidak melihat formulir LeaveRequestForm atau LeaveReviewPanel.
- Aktor manajer dengan cuti berstatus AWAITING_PARALLEL dan belum menunjuk pengganti melihat LeaveDelegatePanel.
- Pemanggilan callback reload memperbarui daftar permintaan secara reaktif setelah delegasi atau verifikasi dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat komponen panel penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-delegate-panel.tsx` · `LeaveDelegatePanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen formulir/panel LeaveDelegatePanel khusus bagi atasan pemohon untuk memilih atasan lain sebagai pengganti. Daftar opsi pengganti hanya memuat karyawan dengan role 'manager' selain dirinya sendiri. Mengirim payload delegate_id ke endpoint assignDelegate saat disubmit.

**Alasan:** Memenuhi aktivitas C4 (Tunjuk atasan pengganti) dan checklist ui.screen dengan memastikan atasan tidak dapat mendelegasikan kepada diri sendiri.

```tsx
"use client";
import { useState } from "react";
import { assignDelegate, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveDelegatePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onDelegated: () => void;
}

export function LeaveDelegatePanel({ actorId, requests, employees, onDelegated }: LeaveDelegatePanelProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_PARALLEL" && r.employee_id === actorId && !r.delegate_id);
  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleAssign(requestId: string) {
    const delegateId = selected[requestId];
    if (!delegateId) { setError("Pilih atasan pengganti terlebih dahulu."); return; }
    setBusy(true); setError(null);
    try {
      await assignDelegate(actorId, requestId, delegateId);
      onDelegated();
    } catch (e: any) { setError(e.message || "Gagal menunjuk atasan pengganti."); }
    finally { setBusy(false); }
  }

  if (pending.length === 0) return null;
  return (
    <section className="leave-card">
      <h2>Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-delegate-list">
        {pending.map((req) => (
          <li key={req.id} className="leave-delegate-item">
            <p>{formatRange(req.start_date, req.end_date)} · {req.days} hari - {req.reason}</p>
            <select value={selected[req.id] || ""} onChange={(e) => setSelected({ ...selected, [req.id]: e.target.value })}>
              <option value="">-- Pilih Atasan Pengganti --</option>
              {managers.map((m) => (<option key={m.id} value={m.id}>{m.name}</option>))}
            </select>
            <button type="button" disabled={busy} onClick={() => handleAssign(req.id)}>Tunjuk Pengganti</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Dropdown atasan pengganti hanya memuat karyawan berstatus manager dan mengecualikan aktor yang sedang login.
- Komponen tidak tampil jika tidak ada permintaan cuti milik aktor yang berstatus AWAITING_PARALLEL dan belum memiliki delegate_id.
- Menampilkan pesan galat jika tombol diklik tanpa memilih pengganti.
- Memanggil assignDelegate dengan requestId dan delegateId yang dipilih lalu memanggil callback onDelegated.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui tabel daftar cuti untuk menampilkan status delegasi pengganti dan verifikasi HRD

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui komponen tabel LeaveList dengan menambahkan kolom status cabang paralel (Pengganti & Verifikasi HRD) atau badge status cabang untuk setiap baris pengajuan cuti, serta menampilkan catatan HRD jika ada.

**Alasan:** Menangani checklist ui.status_label untuk aktivitas C4 dan C5 agar pengguna dapat melihat status data penunjukan pengganti dan verifikasi HRD secara transparan pada tabel daftar cuti.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Pengganti</th>
    <th scope="col">Verifikasi HRD</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employee_name}</td>}
      <td>{formatRange(r.start_date, r.end_date)}</td>
      <td>{r.days}</td>
      <td>{r.delegate_id ? "Ditunjuk" : (r.status === "AWAITING_PARALLEL" ? "Menunggu" : "—")}</td>
      <td>{r.hrd_verified_by ? "Terverifikasi" : (r.status === "AWAITING_PARALLEL" ? "Menunggu" : "—")}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td className="leave-muted">{r.review_note || r.hrd_note || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel menampilkan kolom 'Pengganti' dan 'Verifikasi HRD'.
- Untuk status AWAITING_PARALLEL, kolom menunjukkan apakah delegasi telah 'Ditunjuk'/'Menunggu' dan HRD 'Terverifikasi'/'Menunggu'.
- Catatan verifikasi HRD ditampilkan pada kolom catatan jika catatan peninjauan atasan belum ada.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat komponen panel verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHrdVerificationPanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen LeaveHrdVerificationPanel untuk lane HRD. Menampilkan seluruh permintaan cuti atasan yang berstatus AWAITING_PARALLEL dan belum diverifikasi HRD (hrd_verified_by masih kosong). Menyediakan input textarea catatan HRD dengan batasan maksimal 300 karakter dan tombol verifikasi yang memanggil verifyLeaveRequestHRD.

**Alasan:** Memenuhi aktivitas C5 (Verifikasi cuti atasan) dan checklist ui.screen dengan batasan catatan maksimal 300 karakter sesuai catatan diagram.

```tsx
"use client";
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerificationPanel({ actorId, requests, onVerified }: LeaveHrdVerificationPanelProps) {
  const unverified = requests.filter((r) => r.status === "AWAITING_PARALLEL" && !r.hrd_verified_by);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) { setError("Catatan HRD maksimal 300 karakter."); return; }
    setBusy(true); setError(null);
    try {
      await verifyLeaveRequestHRD(actorId, requestId, note);
      onVerified();
    } catch (e: any) { setError(e.message || "Gagal memverifikasi permintaan."); }
    finally { setBusy(false); }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang menunggu verifikasi.</p>
      ) : (
        <ul className="leave-hrd-list">
          {unverified.map((req) => (
            <li key={req.id} className="leave-hrd-item">
              <div>
                <strong>{req.employee_name}</strong> · {formatRange(req.start_date, req.end_date)} ({req.days} hari)
                <p className="leave-muted">Alasan: {req.reason}</p>
              </div>
              <textarea rows={2} maxLength={300} placeholder="Catatan HRD (maks 300 karakter)" value={notes[req.id] || ""} onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })} />
              <button type="button" disabled={busy} onClick={() => handleVerify(req.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar pengajuan cuti yang berstatus AWAITING_PARALLEL dan belum diverifikasi HRD.
- Input catatan HRD memiliki atribut maxLength={300} dan menolak pengiriman catatan jika melebihi 300 karakter.
- Tombol verifikasi memanggil verifyLeaveRequestHRD dengan parameter actorId, requestId, dan catatan, kemudian memicu onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan aturan CSS styling untuk panel penunjukan pengganti, panel HRD, dan badge status paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S11, S12, S13

Menambahkan aturan style CSS untuk penanda status .leave-status--awaiting_parallel menggunakan token warna yang ada (--color-pending, --color-pending-bg), serta class layout untuk daftar dan item panel penunjukan delegasi (.leave-delegate-list, .leave-delegate-item) dan panel verifikasi HRD (.leave-hrd-list, .leave-hrd-item).

**Alasan:** Menangani checklist style.screen untuk aktivitas C4 dan C5 agar tampilan formulir dan daftar konsisten dengan token desain di globals.css dan struktur leave.css.

```css
.leave-status--awaiting_parallel {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-delegate-list,
.leave-hrd-list {
  list-style: none;
  padding: 0;
  margin: var(--space) 0 0;
  display: grid;
  gap: var(--space);
}

.leave-delegate-item,
.leave-hrd-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-delegate-item select,
.leave-hrd-item textarea {
  width: 100%;
}
```

**Kriteria penerimaan:**

- Kelas .leave-status--awaiting_parallel memiliki styling warna teks dan latar yang kontras sesuai token --color-pending.
- Panel penunjukan pengganti dan panel verifikasi HRD memiliki tata letak flex-column yang rapi dengan padding, border, dan border-radius sesuai token --radius.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Perbarui unit test NewRequest untuk mencakup percabangan peran employee dan manager

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Perbarui pengujian TestNewRequestCountsDaysInclusive dan tambahkan kasus uji baru untuk memastikan bahwa pengajuan cuti oleh karyawan biasa menghasilkan status SUBMITTED (cabang 'Tidak'), sedangkan pengajuan oleh atasan (manager) menghasilkan status AWAITING_PARALLEL (cabang 'Ya'). Hapus atau perbarui TestOnlyEmployeesSubmit yang sebelumnya melarang manager mengajukan cuti.

**Alasan:** Sesuai keputusan BPMN (C1 dan C2), atasan sekarang diperbolehkan mengajukan cuti, yang memicu status awal paralel AWAITING_PARALLEL alih-alih ditolak dengan ErrForbidden.

```go
func TestNewRequestByManagerStartsInAwaitingParallel(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusAwaitingParallel || got.EmployeeID != budi.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestNewRequestByHRDIsForbidden(t *testing.T) {
	siti := Employee{ID: "e-siti", Name: "Siti HRD", Role: RoleHRD}
	if _, err := NewRequest(siti, day(17), day(19), "Libur", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HRD applicant, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan RoleEmployee menghasilkan StatusSubmitted
- NewRequest dengan RoleManager menghasilkan StatusAwaitingParallel
- NewRequest dengan RoleHRD mengembalikan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S16. Uji usecase pengajuan cuti untuk pemohon karyawan dan manager pada service test

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Perbarui TestSubmitStoresTheRequestWithItsTrace dan tambahkan pengujian sinkronisasi alur stack: verifikasi bahwa pengajuan oleh 'e-rina' (employee) menghasilkan permintaan dengan status SUBMITTED, sedangkan pengajuan oleh 'e-budi' (manager) menghasilkan status AWAITING_PARALLEL. Verifikasi pula bahwa permintaan cuti manajer yang berstatus AWAITING_PARALLEL baru bertransisi ke SUBMITTED setelah kedua tugas paralel (penunjukan delegasi dan verifikasi HRD) diselesaikan.

**Alasan:** Memverifikasi cabang 'Tidak' (karyawan langsung ditinjau) dan cabang 'Ya' (atasan masuk ke stack paralel dan menunggu kedua cabang selesai sebelum siap ditinjau).

```go
func TestSubmitByManagerAwaitsParallel(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusAwaitingParallel {
		t.Fatalf("want status AWAITING_PARALLEL, got %s", got.Status)
	}
}

func TestParallelBranchesConvergenceToSubmitted(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	_ = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-agus")
	r1, _ := store.Request(context.Background(), req.ID)
	if r1.Status != domain.StatusAwaitingParallel {
		t.Fatalf("want still AWAITING_PARALLEL after 1 branch, got %s", r1.Status)
	}

	_ = svc.VerifyByHRD(context.Background(), "e-siti", req.ID, "Catatan HRD valid")
	r2, _ := store.Request(context.Background(), req.ID)
	if r2.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED after both branches, got %s", r2.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti oleh manajer menghasilkan status awal StatusAwaitingParallel
- Penyelesaian salah satu cabang mempertahankan status StatusAwaitingParallel
- Penyelesaian kedua cabang (delegasi dan verifikasi HRD) mengubah status menjadi StatusSubmitted

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S17. Perbarui unit test LeaveRequestForm untuk mendukung pengajuan oleh atasan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9, S10

Perbarui pengujian LeaveRequestForm agar memverifikasi formulir dapat disubmit oleh aktor dengan ID manajer ('e-budi') dan payload pemanggilan API submitLeaveRequest sesuai dengan data tanggal serta alasan yang diisi.

**Alasan:** Memastikan antarmuka formulir pengajuan cuti bekerja secara konsisten baik untuk aktor karyawan maupun aktor atasan (C3).

```tsx
it("submits the form successfully when actor is a manager", async () => {
  const created = { id: "r-mgr-1", status: "AWAITING_PARALLEL" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-budi" onSubmitted={onSubmitted} />);

  await fill("2026-11-20", "2026-11-22", "Urusan keluarga");

  expect(submit).toHaveBeenCalledWith("e-budi", {
    startDate: "2026-11-20",
    endDate: "2026-11-22",
    reason: "Urusan keluarga",
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian formulir memverifikasi pemanggilan submitLeaveRequest dengan ID aktor atasan 'e-budi'
- Callback onSubmitted dipanggil dengan objek permintaan cuti yang berstatus AWAITING_PARALLEL

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S18. Uji endpoint HTTP penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan pengujian HTTP handler untuk rute POST /api/v1/leave-requests/{id}/delegate. Uji kasus sukses saat aktor atasan menunjuk atasan lain, kasus penolakan saat menunjuk diri sendiri (400 atau error delegasi), kasus penolakan jika calon delegasi bukan manajer (403), serta penolakan jika permintaan tidak ditemukan atau bukan berstatus AWAITING_PARALLEL.

**Alasan:** Sesuai C4 dan aturan diagram bahwa atasan yang cuti menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```go
func TestAssignDelegateEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Menunjuk diri sendiri harus ditolak
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-budi"}`)
	if code != http.StatusBadRequest && code != http.StatusConflict {
		t.Fatalf("self-delegation want error code, got %d", code)
	}

	// Menunjuk manajer lain sukses
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-agus"}`)
	if code != http.StatusOK {
		t.Fatalf("valid delegate assign want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST ke endpoint delegate dengan delegate_id sama dengan actor mengembalikan status error (400/409)
- POST ke endpoint delegate dengan delegate_id karyawan non-manager mengembalikan 403 Forbidden
- POST ke endpoint delegate dengan delegate_id manager lain yang valid mengembalikan 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Uji service usecase penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test untuk method AssignDelegate pada Service. Uji skenario berhasil menunjuk manager lain, skenario gagal jika calon delegasi adalah aktor sendiri (ErrSelfDelegation), skenario gagal jika calon delegasi bukan manager (ErrForbidden), dan pencatatan trace LV-034.

**Alasan:** Memastikan logika bisnis domain penunjukan atasan pengganti dieksekusi dengan benar sesuai aturan BPMN (C4).

```go
func TestAssignDelegateRules(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Delegate to self rejected
	err := svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}

	// Delegate to non-manager rejected
	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-rina")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Delegate to valid manager succeeds
	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-agus")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignDelegate mengembalikan ErrSelfDelegation saat delegateID sama dengan actorID
- AssignDelegate mengembalikan ErrForbidden saat delegate bukan RoleManager
- AssignDelegate berhasil menyimpan delegate_id saat valid

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Buat komponen test untuk LeaveDelegatePanel

**CREATE** `frontend/features/leave/leave-delegate-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Buat pengujian komponen LeaveDelegatePanel untuk menguji tampilan daftar cuti atasan yang membutuhkan pengganti (hanya menampilkan milik aktor sendiri yang berstatus AWAITING_PARALLEL dan belum memiliki delegate_id), pilihan dropdown atasan pengganti yang mengecualikan aktor sendiri, serta pengiriman API assignDelegate saat tombol submit diklik.

**Alasan:** Memverifikasi antarmuka penunjukan pengganti sesuai kebutuhan BPMN C4 dan komponen UI LeaveDelegatePanel.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegatePanel } from "./leave-delegate-panel";

const pendingReq: api.LeaveRequest = {
  id: "r-1", employee_id: "e-budi", employee_name: "Budi", start_date: "2026-11-17", end_date: "2026-11-19",
  days: 3, reason: "Liburan", status: "AWAITING_PARALLEL", created_at: "2026-11-10"
};
const employees: api.Employee[] = [
  { id: "e-budi", name: "Budi", role: "manager" },
  { id: "e-agus", name: "Agus", role: "manager" },
  { id: "e-rina", name: "Rina", role: "employee" },
];

describe("LeaveDelegatePanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders only other managers in dropdown and assigns delegate", async () => {
    const assignSpy = vi.spyOn(api, "assignDelegate").mockResolvedValue({ ok: true });
    const onDelegated = vi.fn();
    render(<LeaveDelegatePanel actorId="e-budi" requests={[pendingReq]} employees={employees} onDelegated={onDelegated} />);

    expect(screen.getByText(/Tunjuk Atasan Pengganti/i)).toBeInTheDocument();
    const select = screen.getByRole("combobox");
    expect(screen.queryByText("Budi")).not.toBeInTheDocument();
    expect(screen.getByText("Agus")).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-agus");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Pengganti/i }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-1", "e-agus");
    expect(onDelegated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender item cuti atasan dengan status AWAITING_PARALLEL milik aktor
- Dropdown pilihan pengganti hanya memuat atasan lain dan tidak memuat nama aktor
- Menekan tombol tunjuk pengganti memanggil fungsi API assignDelegate dengan parameter yang tepat

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Uji usecase verifikasi cuti atasan oleh HRD pada service test

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test untuk VerifyByHRD pada service_test.go. Uji bahwa hanya pengguna dengan RoleHRD yang diizinkan (non-HRD mengembalikan domain.ErrForbidden), catatan lebih dari 300 karakter ditolak dengan domain.ErrHRDNoteTooLong, catatan valid (<= 300 karakter atau kosong) tersimpan, serta trace LV-035 tercatat.

**Alasan:** Sesuai batasan BPMN C5: dilakukan oleh pengguna HRD dan catatan maksimal 300 karakter.

```go
func TestVerifyByHRDRules(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Non-HRD rejected
	err := svc.VerifyByHRD(context.Background(), "e-rina", req.ID, "Catatan")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Catatan > 300 karakter ditolak
	longNote := strings.Repeat("a", 301)
	err = svc.VerifyByHRD(context.Background(), "e-siti", req.ID, longNote)
	if !errors.Is(err, domain.ErrHRDNoteTooLong) {
		t.Fatalf("want ErrHRDNoteTooLong, got %v", err)
	}

	// HRD dengan catatan valid berhasil
	err = svc.VerifyByHRD(context.Background(), "e-siti", req.ID, "Terverifikasi")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- VerifyByHRD mengembalikan ErrForbidden untuk aktor bukan HRD
- VerifyByHRD mengembalikan ErrHRDNoteTooLong untuk catatan lebih dari 300 karakter
- VerifyByHRD berhasil untuk peran HRD dan catatan <= 300 karakter

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat komponen test untuk LeaveHrdVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · `LeaveHrdVerificationPanelTest` · disimpulkan · 95%

Bergantung pada: S14

Buat pengujian komponen LeaveHrdVerificationPanel untuk memastikan daftar menampilkan permintaan cuti berstatus AWAITING_PARALLEL yang belum diverifikasi HRD (hrd_verified_by bernilai null/undefined), membatasi atau menolak input catatan lebih dari 300 karakter, dan memanggil fungsi API verifyLeaveRequestHRD saat tombol Verifikasi diklik.

**Alasan:** Sesuai keputusan arsitektur C5 untuk komponen verifikasi HRD pada frontend.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdVerificationPanel } from "./leave-hrd-verification-panel";

const reqAwaiting: api.LeaveRequest = {
  id: "r-1", employee_id: "e-budi", employee_name: "Budi", start_date: "2026-11-17", end_date: "2026-11-19",
  days: 3, reason: "Libur", status: "AWAITING_PARALLEL", created_at: "2026-11-10"
};

describe("LeaveHrdVerificationPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders unverified requests and submits verification with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue({ ok: true });
    const onVerified = vi.fn();
    render(<LeaveHrdVerificationPanel actorId="e-siti" requests={[reqAwaiting]} onVerified={onVerified} />);

    expect(screen.getByText(/Verifikasi Cuti Atasan/i)).toBeInTheDocument();
    const textarea = screen.getByPlaceholderText(/Tulis catatan HRD/i);
    await userEvent.type(textarea, "Disetujui secara operasional");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-siti", "r-1", "Disetujui secara operasional");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan permintaan cuti berstatus AWAITING_PARALLEL yang belum diverifikasi
- Pengguna dapat mengisi catatan HRD dan mengeklik tombol verifikasi
- verifyLeaveRequestHRD dipanggil dengan actorId, requestId, dan isi catatan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat uji otorisasi UI untuk lane peran HRD

**CREATE** `frontend/features/leave/leave-hrd-authz.test.tsx` · disimpulkan · 95%

Bergantung pada: S10

Buat pengujian komponen tingkat integrasi/workspace untuk memverifikasi otorisasi peran HRD: saat aktor adalah HRD ('e-siti'), antarmuka menampilkan LeaveHrdVerificationPanel, menyembunyikan form pengajuan cuti (LeaveRequestForm), menyembunyikan panel penunjukan delegasi (LeaveDelegatePanel), dan menyembunyikan panel review atasan (LeaveReviewPanel).

**Alasan:** Sesuai C6 (penambahan lane HRD) untuk menjamin peran baru hanya dapat mengakses aksi dan panel yang menjadi haknya.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LeaveWorkspace } from "./leave-workspace";
import type { Employee, LeaveRequest } from "@/lib/api";

const employees: Employee[] = [
  { id: "e-siti", name: "Siti HRD", role: "hrd" },
  { id: "e-budi", name: "Budi", role: "manager" },
];
const requests: LeaveRequest[] = [];

describe("HRD Authorization in LeaveWorkspace", () => {
  it("renders HRD panel and excludes manager review and submission forms for HRD actor", () => {
    render(<LeaveWorkspace initialActorId="e-siti" initialEmployees={employees} initialRequests={requests} />);

    expect(screen.getByText(/Verifikasi Cuti Atasan \(HRD\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/Ajukan Cuti/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Tinjau Permintaan/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Tunjuk Atasan Pengganti/i)).not.toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Aktor dengan role HRD melihat komponen LeaveHrdVerificationPanel
- Aktor dengan role HRD tidak melihat LeaveRequestForm, LeaveReviewPanel, dan LeaveDelegatePanel

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' adalah jalur default untuk karyawan reguler (bukan atasan) yang langsung mengalir ke peninjauan tanpa memerlukan kondisi guard tambahan pada sistem status selain peran karyawan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi secara otomatis oleh sistem berdasarkan profil/peran pemohon yang tersimpan dan bukan berupa opsi input manual oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan dilakukan secara otomatis oleh sistem berdasarkan data akun pemohon, bukan melalui payload API pilihan keputusan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: tidak berlaku (Pengecekan apakah pemohon seorang atasan (peran_pemohon == 'atasan') dievaluasi langsung oleh sistem berdasarkan peran pemohon yang tersimpan tanpa input penjaga eksplisit tersendiri.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis dari peran pengguna (RoleManager) yang sedang aktif, bukan berupa pilihan formulir yang diinput manual oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Endpoint pengajuan cuti tidak memerlukan field keputusan terpisah dari pengguna karena penentuan peran pemohon dilakukan secara internal melalui profil pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.progress`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)

## Asumsi

- Pengguna dengan peran 'employee' otomatis mengikuti cabang 'Tidak' saat mengajukan cuti dan permintaannya langsung berstatus SUBMITTED untuk ditinjau atasan.
- Peran 'atasan' pada BPMN dipetakan ke konstanta RoleManager ('manager') yang sudah ada pada kode domain.
- Bentuk transisi state awal untuk cabang Ya (apakah langsung masuk status khusus verifikasi paralel atau tetap 'SUBMITTED' dengan flag pengajuan atasan) akan dikoordinasikan dengan implementasi stack paralel C3/C4/C5.
- Peran HRD akan ditambahkan ke sistem karyawan (employees table / Role) untuk mendukung penugasan tugas 'Verifikasi cuti atasan'.
- Jika pemohon adalah karyawan biasa (bukan atasan), pengajuan langsung siap ditinjau tanpa melalui blok paralel.
- Atasan pengganti dipilih dari daftar karyawan yang memiliki peran 'manager' dan bukan ID aktor pemohon.
- Tugas ini dilakukan oleh pemohon yang memiliki peran atasan setelah mengajukan cuti.
- Aktor HRD memiliki atribut peran 'hrd' dalam data karyawan.
- Verifikasi cuti atasan oleh HRD berupa persetujuan dengan catatan opsional maksimal 300 karakter yang melengkapi syarat paralel stack sebelum atasan peninjau dapat meninjau permintaan.
- Peran HRD diimplementasikan dengan kode identifier 'hrd' pada kolom role tabel employees.
- Autentikasi pada prototipe tetap mengandalkan dropdown pemilihan pengguna (aktor) tanpa sistem login penuh.

## Risiko

- Apakah atasan pengganti wajib memiliki peran manager yang aktif, atau dapat mendelegasikan kepada karyawan dengan kriteria jabatan tertentu?
- Bagaimana jika verifikasi HRD menolak pengajuan sebelum atasan pengganti ditunjuk? Pada BPMN diagram saat ini 'Verifikasi cuti atasan' tidak memiliki percabangan penolakan (hanya mencatat verifikasi dan catatan hingga 300 karakter).
- Jika terdapat keterlambatan sinkronisasi data delegasi atasan lain dan verifikasi HRD, status pengajuan tetap berada di AWAITING_PARALLEL hingga kedua cabang selesai.
- Perlu dipastikan daftar karyawan dari listEmployees memuat data akun berprofil HRD agar dropdown aktor pada antarmuka dapat dipilih saat demo/pengujian.
- Apakah atasan pengganti yang telah ditunjuk (delegate_id) memiliki kewenangan khusus tambahan di BPMN untuk menyetujui permintaan cuti atau sekadar dicatat sebagai informasi operasional?
- Perlu memastikan sinkronisasi konkurensi pada store database saat kedua cabang paralel (SaveDelegate dan SaveHRDVerification) selesai secara bersamaan agar transisi status ke SUBMITTED terjadi secara atomik tanpa race condition.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignDelegate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignDelegate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyByHRD`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 149506 tokens · 156 s
