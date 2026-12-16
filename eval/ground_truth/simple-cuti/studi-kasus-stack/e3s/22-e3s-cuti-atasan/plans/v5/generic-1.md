# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:17 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur pengajuan cuti bagi atasan yang memerlukan penunjukan atasan pengganti dan verifikasi oleh peran baru HRD sebelum masuk ke tahap peninjauan akhir. Rencana mencakup penambahan migrasi database, model domain, endpoint API HTTP, logika service, komponen UI, styling, dan unit testing yang menyeluruh.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti wajib dilakukan langsung saat membuat permintaan cuti atau dapat disusulkan selama proses verifikasi berlangsung?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak secara langsung pengajuan cuti atasan, atau hanya memberikan catatan verifikasi untuk diteruskan ke peninjauan cuti?
- **Perlu dikonfirmasi**: Bagaimana jika pengguna HRD tidak mengisi catatan sama sekali, apakah verifikasi tetap dianggap sah tanpa catatan (karena catatan bersifat opsional/boleh diisi)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S12 | S15, S16 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S11, S12 | S17, S18, S19 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7, S10 | S20 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema database untuk alur pengajuan cuti atasan dan verifikasi HRD

**CREATE** `backend/migrations/000003_manager_leave_flow.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada batasan tabel employees, menambahkan kolom substitute_manager_id, hrd_verified_by, hrd_verified_at, dan hrd_note pada tabel leave_requests, serta memperluas CHECK constraint status dengan nilai status baru 'WAITING_SUBSTITUTE_AND_HRD', 'WAITING_HRD', 'WAITING_SUBSTITUTE' (atau status prasyarat sebelum SUBMITTED) dan batasan panjang hrd_note paling banyak 300 karakter. Ditambahkan pula data contoh akun HRD.

**Alasan:** Sesuai perubahan C3, C4, dan C5, saat pemohon adalah atasan dibutuhkan pencatatan penunjukan atasan pengganti dan verifikasi HRD (maks 300 karakter). Role HRD baru juga perlu didukung pada tabel employees.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'WAITING_SUBSTITUTE_AND_HRD', 'WAITING_HRD', 'WAITING_SUBSTITUTE', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_manager_id IS NULL OR substitute_manager_id <> employee_id),
    ADD CONSTRAINT check_hrd_note_len CHECK (char_length(hrd_note) <= 300);

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Kolom substitute_manager_id, hrd_verified_by, hrd_verified_at, dan hrd_note berhasil ditambahkan ke tabel leave_requests.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Panjang karakter hrd_note dibatasi maksimal 300 karakter.
- Constraint mencegah pemohon menunjuk dirinya sendiri sebagai substitute_manager_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk alur pengajuan cuti atasan dan verifikasi HRD

**CREATE** `backend/migrations/000003_manager_leave_flow.down.sql` · disimpulkan · 95%

Menghapus akun percontohan HRD, kolom substitute_manager_id, hrd_verified_by, hrd_verified_at, hrd_note beserta constraint-nya, serta mengembalikan CHECK constraint status dan role ke versi baseline.

**Alasan:** Menyediakan skrip rollback yang konsisten untuk migrasi 000003_manager_leave_flow.up.sql.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hrd_note_len,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verified_by,
    DROP COLUMN IF EXISTS substitute_manager_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Skrip migrasi rollback berjalan sukses dan mengembalikan skema leave_requests dan employees ke kondisi sebelum migrasi 000003.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store Postgres untuk mendukung penetapan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan metode `AssignSubstitute(ctx context.Context, reqID, substituteID, actorID string, nextStatus string, trace string) error` dan `VerifyByHRD(ctx context.Context, reqID, hrdID, note string, nextStatus string, trace string) error` ke struct Store serta memperbarui pemindaian kolom baru pada query data pengajuan cuti.

**Alasan:** Operasi database untuk langkah 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' membutuhkan pembaruan atomik status dan pencatatan event ke tabel leave_events.

```go
func (s Store) AssignSubstitute(ctx context.Context, id, substituteID, actorID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2, status = $3
WHERE id::text = $1 AND employee_id = $4 AND substitute_manager_id IS NULL`,
			id, substituteID, nextStatus, actorID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, nextStatus, map[string]string{"substitute_id": substituteID})
	})
}

func (s Store) VerifyHRD(ctx context.Context, id, hrdID, note, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verified_by = $2, hrd_note = $3, hrd_verified_at = NOW(), status = $4
WHERE id::text = $1 AND hrd_verified_by IS NULL`,
			id, hrdID, note, nextStatus)
		if err != nil {
			return fmt.Errorf("verify hrd: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, nextStatus, map[string]string{"hrd_note": note})
	})
}
```

**Kriteria penerimaan:**

- Store.AssignSubstitute memperbarui substitute_manager_id dan status dalam transaksi bersama leave_events.
- Store.VerifyHRD memperbarui hrd_verified_by, hrd_note, hrd_verified_at, dan status dalam transaksi bersama leave_events.
- Mengembalikan domain.ErrConflict jika baris sudah diperbarui sebelumnya.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui aturan domain pengajuan cuti, penunjukan atasan pengganti, dan verifikasi HRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui domain leave_request: (1) Menambahkan RoleHRD ('hrd') dan status baru ('WAITING_SUBSTITUTE_AND_HRD', 'WAITING_HRD', 'WAITING_SUBSTITUTE'); (2) Menambahkan TraceSubstitute ('LV-034') dan TraceVerifyHRD ('LV-035'); (3) Pada NewRequest, izinkan peran karyawan (RoleEmployee) dan atasan (RoleManager). Jika pemohon RoleManager, status awal menjadi StatusWaitingSubstituteAndHRD, sedangkan jika pemohon RoleEmployee langsung StatusSubmitted; (4) Menambahkan fungsi AssignSubstitute(req LeaveRequest, actor Employee, substitute Employee) (LeaveRequest, error) yang memastikan aktor adalah pemohon cuti, aktor berstatus RoleManager, pengganti berstatus RoleManager, pengganti bukan diri sendiri, dan status transisi berubah sesuai kondisi verifikasi HRD; (5) Menambahkan fungsi VerifyHRD(req LeaveRequest, actor Employee, note string, now time.Time) (LeaveRequest, error) yang memastikan aktor berperan RoleHRD, note tidak melebihi 300 karakter, dan status transisi berubah sesuai kondisi penunjukan pengganti.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5 untuk menangani logika alur baru ketika atasan mengajukan cuti, percabangan pemohon, batasan penunjukan atasan pengganti (LV-034), batasan verifikasi HRD maks 300 karakter (LV-035), dan peran HRD.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted                Status = "SUBMITTED"
	StatusWaitingSubstituteAndHRD  Status = "WAITING_SUBSTITUTE_AND_HRD"
	StatusWaitingHRD               Status = "WAITING_HRD"
	StatusWaitingSubstitute        Status = "WAITING_SUBSTITUTE"
	StatusApproved                 Status = "APPROVED"
	StatusRejected                 Status = "REJECTED"
)

const (
	TraceSubmit     = "LV-001"
	TraceSubstitute = "LV-034"
	TraceVerifyHRD  = "LV-035"
	TraceApprove    = "LV-003"
	TraceReject     = "LV-004"
)

var (
	ErrInvalidSubstitute = errors.New("invalid substitute manager")
	ErrHRDNoteTooLong    = errors.New("hrd note too long")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	initialStatus := StatusSubmitted
	if employee.Role == RoleManager {
		initialStatus = StatusWaitingSubstituteAndHRD
	}
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: initialStatus, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menerima pemohon dengan RoleEmployee dan menghasilkan status SUBMITTED.
- NewRequest menerima pemohon dengan RoleManager dan menghasilkan status WAITING_SUBSTITUTE_AND_HRD.
- NewRequest menolak pemohon dengan RoleHRD atau peran selain employee/manager dengan ErrForbidden.
- AssignSubstitute menolak jika pengganti adalah pemohon itu sendiri atau jika pengganti bukan RoleManager.
- VerifyHRD menolak jika aktor bukan RoleHRD atau catatan melebihi 300 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan method AssignSubstitute dan VerifyHRD pada application service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) dan VerifyHRD(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) pada struct Service. Method memvalidasi aktor dan entitas terkait melalui repository/store, memanggil domain logic terkait, menentukan status berikutnya, dan memanggil metode Store.AssignSubstitute / Store.VerifyHRD dengan trace yang sesuai.

**Alasan:** Sesuai keputusan usecase C3 dan C4 untuk mengorkestrasi logika penunjukan atasan pengganti dan verifikasi HRD pada application layer.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	substitute, err := s.actor(ctx, substituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, substitute)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.AssignSubstitute(ctx, req.ID, substitute.ID, actor.ID, string(updated.Status), domain.TraceSubstitute); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.VerifyHRD(req, actor, note, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.VerifyHRD(ctx, req.ID, actor.ID, note, string(updated.Status), domain.TraceVerifyHRD); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- AssignSubstitute sukses memperbarui data saat aktor adalah pemohon, berstatus manager, dan substitute adalah manager lain.
- VerifyHRD sukses memperbarui catatan verifikasi saat aktor memiliki role hrd.
- Mengembalikan domain error jika validasi gagal atau data tidak ditemukan.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Tambahkan endpoint HTTP POST untuk penunjukan atasan pengganti dan verifikasi HRD serta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Di handler.go: (1) Daftarkan rute 'POST /api/v1/leave-requests/{id}/substitute' mengarah ke h.assignSubstitute; (2) Daftarkan rute 'POST /api/v1/leave-requests/{id}/verify-hrd' mengarah ke h.verifyHRD; (3) Buat struct assignSubstituteInput { SubstituteID string `json:"substituteId"` } dan verifyHRDInput { Note string `json:"note"` }; (4) Implementasikan method assignSubstitute dan verifyHRD; (5) Tambahkan penanganan error domain.ErrInvalidSubstitute dan domain.ErrHRDNoteTooLong pada fungsi fail() dengan kode HTTP 422 Unprocessable Entity (INVALID_SUBSTITUTE dan INVALID_HRD_NOTE).

**Alasan:** Sesuai keputusan analis api.endpoint dan api.errors untuk aktivitas C3 (LV-034) dan C4 (LV-035).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute) // LV-034
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)       // LV-035
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 OK dengan data permintaan cuti terbarukan saat input valid.
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK saat aktor HRD memverifikasi.
- Error domain.ErrInvalidSubstitute menghasilkan respons HTTP 422 dengan kode 'INVALID_SUBSTITUTE'.
- Catatan verifikasi lebih dari 300 karakter menghasilkan respons HTTP 422 dengan kode 'INVALID_HRD_NOTE'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe Role dan tambahkan fungsi klien API untuk penunjukan pengganti dan verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Di frontend/lib/api.ts: (1) Perbarui union type Role menjadi `'employee' | 'manager' | 'hrd'`; (2) Tambahkan interface AssignSubstituteInput { substituteId: string } dan VerifyHRDInput { note?: string }; (3) Tambahkan fungsi assignSubstituteManager(actorId: string, requestId: string, input: AssignSubstituteInput): Promise<LeaveRequest> yang memanggil POST `/leave-requests/${requestId}/substitute`; (4) Tambahkan fungsi verifyLeaveRequestHRD(actorId: string, requestId: string, input: VerifyHRDInput): Promise<LeaveRequest> yang memanggil POST `/leave-requests/${requestId}/verify-hrd`.

**Alasan:** Sesuai keputusan analis api.client dan api.authz untuk mendukung interaksi UI dengan endpoint LV-034 dan LV-035.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface AssignSubstituteInput {
  substituteId: string;
}

export interface VerifyHRDInput {
  note?: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, requestId: string, input: AssignSubstituteInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-035 Verifikasi cuti atasan oleh HRD */
export function verifyLeaveRequestHRD(actorId: string, requestId: string, input: VerifyHRDInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Role mendukung tipe 'hrd'.
- assignSubstituteManager mengirim request POST ke /api/v1/leave-requests/{id}/substitute dengan payload substituteId dan header X-Actor-Id.
- verifyLeaveRequestHRD mengirim request POST ke /api/v1/leave-requests/{id}/verify-hrd dengan payload note dan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui pemetaan label status permintaan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perluas record STATUS_LABEL dengan status baru yang dihasilkan oleh alur cuti atasan: WAITING_SUBSTITUTE_AND_HRD ('Menunggu Pengganti & HRD'), WAITING_HRD ('Menunggu HRD'), dan WAITING_SUBSTITUTE ('Menunggu Pengganti').

**Alasan:** Sesuai perubahan C3 dan C4 serta migrasi status baru, status penunjukan atasan pengganti dan verifikasi HRD harus dapat ditampilkan dengan label yang mudah dipahami pada tabel dan komponen antarmuka pengguna.

```tsx
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  WAITING_SUBSTITUTE_AND_HRD: "Menunggu Pengganti & HRD",
  WAITING_HRD: "Menunggu HRD",
  WAITING_SUBSTITUTE: "Menunggu Pengganti",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri untuk WAITING_SUBSTITUTE_AND_HRD, WAITING_HRD, dan WAITING_SUBSTITUTE
- Setiap label status merender teks bahasa Indonesia yang tepat di tabel daftar pengajuan cuti

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Buat komponen formulir penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveSubstituteForm yang menampilkan daftar permintaan cuti milik atasan pemohon yang masih berstatus WAITING_SUBSTITUTE_AND_HRD atau WAITING_SUBSTITUTE (substituteManagerId masih kosong). Komponen menyediakan dropdown daftar atasan lain (role == 'manager' dan id != pemohon) untuk dipilih dan tombol kirim yang memanggil assignSubstituteManager.

**Alasan:** Memenuhi aktivitas baru 'Tunjuk atasan pengganti' (C3, LV-034) di mana pemohon berstatus atasan wajib menunjuk atasan lain sebagai pengganti dirinya.

```tsx
import { useState } from "react";
import { assignSubstituteManager, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveSubstituteFormProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function LeaveSubstituteForm({ actorId, requests, managers, onAssigned }: LeaveSubstituteFormProps) {
  const pending = requests.filter(
    (r) => r.employeeId === actorId && (r.status === "WAITING_SUBSTITUTE_AND_HRD" || r.status === "WAITING_SUBSTITUTE") && !r.substituteManagerId
  );
  const availableManagers = managers.filter((m) => m.id !== actorId && m.role === "manager");
  const [selectedReq, setSelectedReq] = useState("");
  const [substituteId, setSubstituteId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (pending.length === 0) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const reqId = selectedReq || pending[0]?.id;
    if (!reqId || !substituteId) {
      setError("Pilih permintaan dan atasan pengganti.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await assignSubstituteManager(actorId, reqId, { substituteId });
      setSubstituteId("");
      onAssigned(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk atasan pengganti.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="leave-card leave-substitute-form">
      <h2>Tunjuk Atasan Pengganti</h2>
      <form onSubmit={handleSubmit}>
        <label htmlFor="substitute-req-select">Permintaan Cuti</label>
        <select id="substitute-req-select" value={selectedReq || pending[0]?.id} onChange={(e) => setSelectedReq(e.target.value)}>
          {pending.map((r) => (
            <option key={r.id} value={r.id}>{r.days} hari ({r.reason})</option>
          ))}
        </select>
        <label htmlFor="substitute-select">Atasan Pengganti</label>
        <select id="substitute-select" required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">-- Pilih Atasan --</option>
          {availableManagers.map((m) => (
            <option key={m.id} value={m.id}>{m.name}</option>
          ))}
        </select>
        {error && <p className="leave-error">{error}</p>}
        <button type="submit" disabled={submitting || availableManagers.length === 0}>
          {submitting ? "Menyimpan..." : "Tunjuk Pengganti"}
        </button>
      </form>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen tidak tampil jika tidak ada permohonan milik manajer pemohon yang belum memiliki pengganti
- Pilihan atasan pengganti mengecualikan akun aktor pemohon
- Menekan tombol submit memanggil assignSubstituteManager dan callback onAssigned dipanggil setelah berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui alur tampilan workspace untuk peran HRD dan formulir penunjukan pengganti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Memodifikasi komponen LeaveWorkspace untuk: (1) Mengenali peran aktor 'hrd' selain 'manager' dan 'employee'; (2) Menampilkan LeaveSubstituteForm bagi atasan yang perlu menunjuk pengganti; (3) Menampilkan LeaveHRDVerificationPanel dan menyesuaikan judul daftar bagi aktor HRD; (4) Mengatur hak akses formulir pengajuan cuti (hanya karyawan dan atasan) dan review panel (hanya atasan peninjau).

**Alasan:** Memenuhi perubahan penambahan jalur/lane peran HRD (C5) dan integrasi alur penunjukan pengganti (C3) pada antarmuka utama pengguna.

```tsx
import { LeaveSubstituteForm } from "./leave-substitute-form";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

// di dalam LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* header dan dropdown masuk sebagai */}
      <div className="leave-grid">
        <div>
          {!isHRD && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {isManager && (
            <LeaveSubstituteForm
              actorId={actorId}
              requests={requests}
              managers={employees.filter((e) => e.role === "manager")}
              onAssigned={reload}
            />
          )}
        </div>
        <div>
          {isHRD && (
            <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
          )}
          {isManager && (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          )}
          <LeaveList
            title={isHRD ? "Semua Permintaan Cuti Atasan" : isManager ? "Daftar Permintaan Cuti" : "Permintaan Saya"}
            requests={requests}
            showEmployee={isManager || isHRD}
          />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat panel verifikasi HRD dan tidak menampilkan form pengajuan cuti
- Aktor 'manager' melihat panel tinjau cuti serta form penunjukan atasan pengganti jika memiliki permohonan yang menunggu pengganti
- Aksi submit pengganti dan verifikasi HRD memicu pemuatan ulang data daftar cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen panel verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen antarmuka LeaveHRDVerificationPanel khusus peran HRD untuk menampilkan daftar pengajuan cuti yang memerlukan verifikasi (status WAITING_SUBSTITUTE_AND_HRD atau WAITING_HRD), menyediakan textarea input catatan (maksimal 300 karakter), dan tombol verifikasi yang memanggil fungsi verifyLeaveRequestHRD.

**Alasan:** Memenuhi aktivitas baru 'Verifikasi cuti atasan' (C4, LV-035) di mana staf HRD dapat menuliskan catatan maksimal 300 karakter dan memverifikasi pengajuan cuti atasan.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (updated: LeaveRequest) => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onVerified }: LeaveHRDVerificationPanelProps) {
  const pending = requests.filter(
    (r) => (r.status === "WAITING_SUBSTITUTE_AND_HRD" || r.status === "WAITING_HRD") && !r.hrdVerifiedBy
  );

  return (
    <section className="leave-card leave-hrd-verification" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Cuti Atasan</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan cuti yang menunggu verifikasi HRD.</p>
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

function HRDVerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: (r: LeaveRequest) => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify() {
    if (note.length > 300) {
      setError("Catatan HRD maksimal 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await verifyLeaveRequestHRD(actorId, request.id, { note });
      onVerified(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memverifikasi cuti.");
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
      <label className="leave-review__note">
        Catatan HRD (maksimal 300 karakter)
        <textarea rows={2} maxLength={300} placeholder="Catatan verifikasi..." value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" className="leave-btn-primary" disabled={busy} onClick={handleVerify}>
        {busy ? "Memverifikasi..." : "Verifikasi"}
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Hanya permintaan berstatus WAITING_SUBSTITUTE_AND_HRD atau WAITING_HRD yang belum diverifikasi HRD yang muncul di daftar
- Panjang karakter textarea catatan HRD dibatasi maksimal 300 karakter
- Menekan tombol verifikasi memanggil verifyLeaveRequestHRD dan memicu callback onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Tambahkan aturan gaya CSS untuk form penunjukan atasan pengganti dan panel verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11

Menambahkan aturan style CSS pada leave.css untuk komponen form penunjukan pengganti (.leave-substitute-form), panel verifikasi HRD (.leave-hrd-verification), badge status baru (.leave-status--waiting_substitute_and_hrd, .leave-status--waiting_hrd, .leave-status--waiting_substitute), dan tombol aksi .leave-btn-primary dengan memanfaatkan token desain yang tersedia.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C3 (LV-034 penunjukan pengganti) dan C4 (LV-035 verifikasi HRD) agar tampilan komponen seragam dengan pola kartu dan form Simple Cuti.

```css
.leave-substitute-form,
.leave-hrd-verification {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-substitute-form form {
  display: grid;
  gap: 12px;
}

.leave-status--waiting_substitute_and_hrd,
.leave-status--waiting_hrd,
.leave-status--waiting_substitute {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-btn-primary {
  background: var(--color-accent);
  color: var(--color-surface);
  border: none;
  border-radius: var(--radius);
  padding: 8px 16px;
  cursor: pointer;
  font-weight: 600;
}

.leave-btn-primary:hover {
  background: var(--color-accent-hover);
}
```

**Kriteria penerimaan:**

- Form .leave-substitute-form dan panel .leave-hrd-verification tertata rapi sesuai grid dan spacing desain aplikasi
- Badge status baru memakai variabel warna pending (--color-pending dan --color-pending-bg)
- Tombol .leave-btn-primary menggunakan token --color-accent dan --radius

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui unit test pengajuan cuti domain untuk peran karyawan dan atasan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Perbarui pengujian domain NewRequest: hapus penolakan TestOnlyEmployeesSubmit (karena manajer kini diizinkan mengajukan cuti), sesuaikan ekspektasi TestNewRequestCountsDaysInclusive untuk karyawan biasa (RoleEmployee menghasilkan status SUBMITTED), serta tambahkan kasus uji TestNewRequestAllowsManager untuk memastikan pengajuan oleh RoleManager menghasilkan status WAITING_SUBSTITUTE_AND_HRD.

**Alasan:** Sesuai keputusan percabangan C1 dan C2 pada BPMN 'Pemohon seorang atasan?', karyawan biasa langsung berstatus SUBMITTED, sedangkan atasan (manager) beralih ke status WAITING_SUBSTITUTE_AND_HRD.

```go
func TestNewRequestAllowsManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusWaitingSubstituteAndHRD || got.EmployeeID != budi.ID {
		t.Fatalf("want status WAITING_SUBSTITUTE_AND_HRD, got %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive berhasil memastikan karyawan biasa menghasilkan status SUBMITTED
- TestNewRequestAllowsManager memastikan pengajuan oleh atasan menghasilkan status StatusWaitingSubstituteAndHRD dan tidak mengembalikan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S14. Tambahkan unit test service Submit untuk pengajuan cuti oleh atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Perbarui suite pengujian application service dengan menambahkan TestSubmitByManager untuk memverifikasi bahwa pengajuan cuti oleh atasan ('e-budi') tersimpan dengan status WAITING_SUBSTITUTE_AND_HRD dan menghasilkan event trace submit LV-001.

**Alasan:** Memastikan layer service mengimplementasikan percabangan C2 di mana pemohon berstatus manager berhasil mengajukan cuti tanpa kesalahan otorisasi.

```go
func TestSubmitByManager(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusWaitingSubstituteAndHRD {
		t.Fatalf("want WAITING_SUBSTITUTE_AND_HRD, got %s", got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestSubmitByManager berhasil dan memvalidasi status WAITING_SUBSTITUTE_AND_HRD serta trace LV-001 tersimpan di store

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Tambahkan unit test service AssignSubstitute

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S12

Tambahkan fungsi uji TestAssignSubstitute pada application service untuk menguji skenario penunjukan atasan pengganti: (1) pemohon menunjuk atasan lain yang sah sehingga status beralih ke WAITING_HRD dan event trace LV-034 tercatat; (2) penolakan jika pemohon menunjuk dirinya sendiri; (3) penolakan jika pengganti bukan manajer; (4) penolakan jika aktor bukan pemohon pengajuan cuti.

**Alasan:** Memvalidasi aturan bisnis aktivitas C3 'Tunjuk atasan pengganti' dan penanganan izin serta status perantara.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	// Sukses menunjuk atasan lain
	updated, err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-agus")
	if err != nil || updated.Status != domain.StatusWaitingHRD {
		t.Fatalf("assign substitute failed: %v, status: %s", err, updated.Status)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceSubstitute {
		t.Fatalf("want trace LV-034, got %+v", store.Log)
	}

	// Ditolak: menunjuk diri sendiri
	_, errSelf := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-budi")
	if !errors.Is(errSelf, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", errSelf)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan atasan lain yang valid memperbarui status ke WAITING_HRD dan mencatat trace LV-034
- Penunjukan diri sendiri mengembalikan domain.ErrInvalidSubstitute

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Buat unit test komponen LeaveSubstituteForm

**CREATE** `frontend/features/leave/leave-substitute-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Buat pengujian komponen LeaveSubstituteForm dengan React Testing Library dan Vitest untuk menguji: (1) daftar manajer lain ditampilkan dalam pilihan dan pemohon sendiri tidak masuk pilihan; (2) tombol kirim memanggil API assignSubstituteManager dengan parameter yang benar; (3) komponen tidak merender formulir jika tidak ada pengajuan yang membutuhkan pengganti.

**Alasan:** Memvalidasi perilaku antarmuka formulir penunjukan pengganti sesuai aturan BPMN C3.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteForm } from "./leave-substitute-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstituteForm", () => {
  const req: api.LeaveRequest = {
    id: "r-mgr", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Cuti", status: "WAITING_SUBSTITUTE_AND_HRD",
    createdAt: "2026-11-10T09:00:00Z"
  };
  const managers: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" }
  ];

  it("calls assignSubstituteManager when selecting substitute and submitting", async () => {
    const spy = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ ...req, substituteManagerId: "e-agus" });
    const onAssigned = vi.fn();
    render(<LeaveSubstituteForm actorId="e-budi" requests={[req]} managers={managers} onAssigned={onAssigned} />);

    const select = screen.getByLabelText(/Atasan Pengganti/i);
    await userEvent.selectOptions(select, "e-agus");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk/i }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r-mgr", { substituteId: "e-agus" });
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveSubstituteForm hanya menampilkan manajer pengganti selain aktor pemohon
- Formulir memicu API assignSubstituteManager dengan actorId, requestId, dan substituteId yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S17. Tambahkan unit test service VerifyHRD

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S12

Tambahkan fungsi uji TestVerifyHRD pada application service untuk memverifikasi proses verifikasi cuti atasan oleh HRD: (1) aktor berstatus HRD berhasil memverifikasi dan status bertransisi sesuai kondisi (WAITING_SUBSTITUTE jika belum ada pengganti, atau SUBMITTED jika pengganti sudah ada); (2) penolakan jika aktor bukan HRD; (3) penolakan jika catatan HRD melebihi 300 karakter.

**Alasan:** Memverifikasi integritas aktivitas baru C4 'Verifikasi cuti atasan' sesuai batasan aktor HRD dan panjang catatan maksimal.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	// Sukses verifikasi oleh HRD
	updated, err := svc.VerifyHRD(context.Background(), "e-siti", created.ID, "Catatan verifikasi disetujui")
	if err != nil || updated.Status != domain.StatusWaitingSubstitute {
		t.Fatalf("verify hrd failed: %v, status: %s", err, updated.Status)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace LV-035, got %+v", store.Log)
	}

	// Tolak jika aktor bukan HRD
	_, errNotHRD := svc.VerifyHRD(context.Background(), "e-rina", created.ID, "ok")
	if !errors.Is(errNotHRD, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", errNotHRD)
	}
}
```

**Kriteria penerimaan:**

- Verifikasi cuti oleh HRD berhasil mencatat trace LV-035 dan mengubah status menjadi WAITING_SUBSTITUTE
- Aktor bukan HRD ditolak dengan ErrForbidden
- Catatan verifikasi lebih dari 300 karakter ditolak dengan ErrHRDNoteTooLong

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Tambahkan pengujian endpoint HTTP VerifyHRD dan penyesuaian TestErrorsMapToStatusAndCode

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui handler_test.go: (1) Sesuaikan test case di TestErrorsMapToStatusAndCode dengan menghapus kasus 'manager submits' yang lama (karena manager kini diizinkan) dan menambahkan kasus error untuk aktor non-HRD pada POST /api/v1/leave-requests/{id}/verify-hrd; (2) Tambahkan fungsi TestVerifyHRDHandler untuk menguji alur sukses POST /api/v1/leave-requests/{id}/verify-hrd dengan status 200 OK serta validasi batas catatan > 300 karakter menghasilkan 422 INVALID_HRD_NOTE.

**Alasan:** Memastikan integrasi HTTP endpoint C4 menangani otentikasi peran HRD, parsing payload, dan pemetaan error domain secara benar.

```go
func TestVerifyHRDHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{"note":"Dokumen lengkap"}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: want 200, got %d %v", code, res)
	}

	tooLongNote := strings.Repeat("a", 301)
	codeErr, resErr := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{"note":"`+tooLongNote+`"}`)
	if codeErr != http.StatusUnprocessableEntity || resErr["code"] != "INVALID_HRD_NOTE" {
		t.Fatalf("want 422 INVALID_HRD_NOTE, got %d %v", codeErr, resErr)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK saat dipanggil oleh HRD dengan note valid
- Endpoint mengembalikan 403 FORBIDDEN bila dipanggil oleh non-HRD
- Endpoint mengembalikan 422 INVALID_HRD_NOTE jika catatan melebihi 300 karakter

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Buat unit test komponen LeaveHRDVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · `LeaveHRDVerificationPanelTest` · disimpulkan · 100%

Bergantung pada: S12

Buat pengujian komponen LeaveHRDVerificationPanel dengan React Testing Library dan Vitest untuk menguji: (1) hanya pengajuan berstatus WAITING_SUBSTITUTE_AND_HRD atau WAITING_HRD yang ditampilkan; (2) textarea memvalidasi catatan maksimal 300 karakter; (3) penekanan tombol verifikasi memanggil fungsi verifyLeaveRequestHRD dengan id pengajuan dan isi catatan.

**Alasan:** Memvalidasi antarmuka verifikasi cuti atasan oleh HRD sesuai batasan BPMN C4.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-1", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Cuti tahunan", status: "WAITING_SUBSTITUTE_AND_HRD",
    createdAt: "2026-11-10T09:00:00Z"
  };

  it("verifies leave request by calling verifyLeaveRequestHRD", async () => {
    const spy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue({ ...req, hrdVerifiedBy: "e-siti" });
    const onVerified = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);

    const noteInput = screen.getByPlaceholderText(/Catatan verifikasi/i);
    await userEvent.type(noteInput, "Catatan HRD valid");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(spy).toHaveBeenCalledWith("e-siti", "r-1", { note: "Catatan HRD valid" });
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel verifikasi HRD merender daftar pengajuan yang membutuhkan verifikasi
- Pemanggilan verifyLeaveRequestHRD terkirim dengan actorId, requestId, dan catatan yang diinput

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S20. Perbarui unit test LeaveReviewPanel untuk pemisahan peran HRD dan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perbarui pengujian pada leave-review-panel.test.tsx untuk memverifikasi bahwa peninjauan cuti (persetujuan/penolakan) hanya memproses pengajuan yang telah berstatus SUBMITTED (menunggu tinjauan atasan), dan bukan status perantara seperti WAITING_SUBSTITUTE_AND_HRD, serta memvalidasi hak akses peran.

**Alasan:** Memastikan pemisahan peran dan alur tanggung jawab antara lane HRD dan atasan peninjau sesuai perubahan C5.

```tsx
it("ignores requests that are still waiting for substitute or HRD verification", () => {
  const requests = [
    base,
    { ...base, id: "r-waiting", status: "WAITING_SUBSTITUTE_AND_HRD" as const },
    { ...base, id: "r-waiting-hrd", status: "WAITING_HRD" as const }
  ];
  render(<LeaveReviewPanel actorId="e-budi" requests={requests} onDecided={vi.fn()} />);

  // Hanya r1 yang berstatus SUBMITTED yang dapat ditinjau
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Pengujian memastikan LeaveReviewPanel hanya menampilkan pengajuan dengan status SUBMITTED dan mengabaikan status menunggu pengganti atau HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' langsung mengarah ke status peninjauan yang sudah ada (SUBMITTED) tanpa memerlukan guard status transisi baru pada state machine terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan profil/peran pemohon (peran_pemohon), bukan pilihan input manual pada UI form pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan ditentukan berdasarkan atribut peran pemohon yang sudah tersimpan di sistem, bukan input payload keputusan terpisah dari API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S13, S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: tidak berlaku (Guard alur cabang diimplementasikan langsung pada logika validasi domain pemohon, tidak memerlukan berkas state machine terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem dari data/peran pemohon (peran_pemohon == 'atasan'), bukan pilihan manual di antarmuka formulir pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Percabangan ini bergantung pada identitas/peran akun pemohon yang mengajukan cuti, bukan nilai payload keputusan baru di endpoint API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S19)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6, S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Pengguna dengan peran selain atasan ('employee') secara otomatis mengambil jalur cabang 'Tidak' saat mengajukan cuti dan langsung masuk ke status SUBMITTED untuk ditinjau atasan.
- Peran atasan di database/domain diwakili oleh RoleManager ('manager') sesuai skema yang ada pada backend/migrations/000001_leave_requests.up.sql dan domain/leave_request.go.
- Status awal permintaan untuk cuti atasan tetap SUBMITTED atau diatur oleh tugas paralel berikutnya yang direncanakan pada perubahan C3 dan C4.
- Daftar atasan pengganti yang dapat dipilih diambil dari daftar karyawan yang memiliki peran 'manager'.
- Penunjukan atasan pengganti dilakukan setelah permintaan cuti atasan berhasil dibuat pada sistem.
- Peran baru 'hrd' ditambahkan ke dalam referensi tabel employees atau dikenali sebagai role yang valid dalam sistem.
- Langkah verifikasi cuti atasan oleh HRD berjalan secara paralel dengan penunjukan atasan pengganti dan tidak membatalkan atau menolak permintaan cuti secara sepihak, melainkan melengkapi catatan verifikasi sebelum masuk ke langkah peninjauan cuti (R2).
- Peran HRD direpresentasikan dengan identifier 'hrd' pada kolom role tabel employees dan skema frontend/backend.

## Risiko

- Apakah atasan pengganti yang ditunjuk harus memiliki role 'manager' secara validasi referensial di database atau cukup divalidasi pada usecase?
- Apakah verifikasi HRD dapat menolak permohonan secara langsung atau hanya sebatas memberikan catatan verifikasi sebelum diteruskan ke peninjauan atasan?
- Apakah atasan peninjau pada tahap 'Tinjau permintaan cuti' untuk permohonan cuti seorang atasan harus merupakan atasan pengganti yang telah ditunjuk pada langkah LV-034 atau boleh sembarang atasan lain yang bukan pemohon?
- Jika kedua aksi 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' selesai secara bersamaan dalam kondisi konkurensi tinggi, perlu dipastikan tidak terjadi race condition pada transisi status akhir menuju SUBMITTED.
- Bagaimana jika atasan yang ditunjuk sebagai pengganti menolak penunjukan tersebut? Diagram BPMN saat ini tidak menyediakan jalur pembatalan atau penolakan delegasi pengganti.
- Kondisi race condition saat penunjukan pengganti dan verifikasi HRD dilakukan secara bersamaan (konkurensi paralel) perlu dipastikan ditangani secara atomik di database atau level store saat mengubah status akhir ke SUBMITTED.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::AssignSubstitute`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-substitute-form, .leave-hrd-verification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitByManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 135672 tokens · 154 s
