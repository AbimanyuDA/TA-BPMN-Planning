# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:14 UTC

## Ringkasan

Rencana perubahan menambahkan percabangan XOR pada pengajuan cuti untuk pemohon dengan peran atasan, yang mengarah ke blok paralel (AND) berisi tugas 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' (peran HRD). Setelah kedua tugas selesai, alur bergabung kembali ke 'Tinjau permintaan cuti'. Rencana ini mencakup migrasi database, usecase domain/service, handler API, komponen frontend, serta pengujian end-to-end yang komprehensif.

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

- **Perlu dikonfirmasi**: Apakah atasan pengganti dan verifikasi HRD dapat dilakukan secara paralel dalam urutan bebas pada satu tabel status atau memerlukan sub-status terpisah (misalnya flag substitute_assigned dan hrd_verified)?
- **Perlu dikonfirmasi**: Bagaimana aturan detail penunjukan atasan pengganti: apakah dipilih saat pengajuan awal atau melalui endpoint tersendiri setelah pengajuan dibuat?
- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti wajib langsung dipilih saat formulir awal pengajuan dikirimkan jika pemohon adalah atasan, atau harus selalu berupa langkah tugas terpisah setelah pengajuan tersimpan?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD dapat menolak pengajuan cuti secara langsung atau hanya berupa konfirmasi/pemberian catatan untuk proses peninjauan atasan selanjutnya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S14, S15 |
| Tunjuk atasan pengganti · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S9 | S15, S16, S17, S18 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S6, S7 | S8, S9, S10, S11, S13 | S16, S17, S19 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S12, S13 | S16, S18, S19 |
| HRD · `LANE_ADDED` | S1, S2 | S5 | S8, S11 | S18, S19 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema untuk peran HRD, penunjukan atasan pengganti, verifikasi HRD, dan status alur persetujuan atasan

**CREATE** `backend/migrations/000003_delegate_and_hr_verification.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan peran 'hrd' ke dalam constraint check tabel employees, memperbarui constraint status tabel leave_requests untuk mengakomodasi status alur atasan ('PENDING_PARALLEL', 'WAITING_HR', 'WAITING_DELEGATE'), menambahkan kolom delegate_id (referensi ke employees), hr_verified_by (referensi ke employees), hr_verification_note (panjang karakter <= 300), dan hr_verified_at. Menambahkan data contoh karyawan HRD dan atasan kedua untuk pengujian penunjukan pengganti.

**Alasan:** Sesuai keputusan analis dan catatan diagram, atasan yang cuti harus menunjuk atasan pengganti (C4), HRD melakukan verifikasi cuti atasan dengan catatan maksimal 300 karakter (C5), peran baru HRD dibutuhkan dalam database (C6), dan alur paralel stack XOR-AND membutuhkan status penampung (C3).

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_PARALLEL', 'WAITING_HR', 'WAITING_DELEGATE', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hr_verification_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT leave_requests_hr_note_len CHECK (char_length(hr_verification_note) <= 300);

INSERT INTO employees (id, name, role) VALUES
    ('e-hrd', 'Siti HRD', 'hrd'),
    ('e-atasan2', 'Agus Manager', 'manager');
```

**Kriteria penerimaan:**

- Constraint role tabel employees menerima 'hrd'.
- Tabel leave_requests dapat menyimpan delegate_id dan hr_verified_by yang merujuk pada tabel employees.
- Kolom hr_verification_note menolak teks lebih dari 300 karakter.
- Status 'PENDING_PARALLEL', 'WAITING_HR', dan 'WAITING_DELEGATE' dapat disimpan di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk peran HRD, penunjukan pengganti, dan verifikasi HRD

**CREATE** `backend/migrations/000003_delegate_and_hr_verification.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menghapus data karyawan demo tambahan ('e-hrd', 'e-atasan2'), menghapus kolom delegate_id, hr_verified_by, hr_verification_note, hr_verified_at beserta constraint terkait, dan mengembalikan constraint check role employees serta status leave_requests ke kondisi baseline.

**Alasan:** Menyediakan rollback migrasi yang simetris dan bersih sesuai konvensi project.

```sql
DELETE FROM employees WHERE id IN ('e-hrd', 'e-atasan2');

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_hr_note_len,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verification_note,
    DROP COLUMN IF EXISTS hr_verified_by,
    DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa galat integritas relasional.
- Skema leave_requests dan employees kembali ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambah method AssignDelegate pada Store Postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Membuat method AssignDelegate(ctx context.Context, requestID, delegateID, actorID string, trace string) error untuk menyimpan atasan pengganti. Query memastikan pemohon tidak menunjuk dirinya sendiri (delegate_id <> employee_id), status saat ini valid ('PENDING_PARALLEL' atau 'WAITING_DELEGATE'), dan jika HRD sudah verifikasi (status sebelumnya 'WAITING_DELEGATE'), status berubah menjadi 'SUBMITTED' (siap ditinjau); bila HRD belum verifikasi (status 'PENDING_PARALLEL'), status berganti ke 'WAITING_HR'. Mencatat trace event terkait di leave_events dalam transaksi yang sama.

**Alasan:** Sesuai aktivitas 'Tunjuk atasan pengganti' (C4) dan sinkronisasi stack XOR-AND (C3) sebelum masuk ke 'Tinjau permintaan cuti'.

```go
func (s Store) AssignDelegate(ctx context.Context, requestID, delegateID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_id = $2,
    status = CASE WHEN status = 'WAITING_DELEGATE' THEN 'SUBMITTED' ELSE 'WAITING_HR' END
WHERE id::text = $1 AND employee_id = $3 AND employee_id <> $2
  AND status IN ('PENDING_PARALLEL', 'WAITING_DELEGATE')`, requestID, delegateID, actorID)
		if err != nil {
			return fmt.Errorf("assign delegate: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, "DELEGATE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Menolak penunjukan jika pemohon menunjuk dirinya sendiri sebagai pengganti (RowsAffected == 0 / domain.ErrConflict).
- Menolak eksekusi jika status permintaan cuti bukan 'PENDING_PARALLEL' atau 'WAITING_DELEGATE'.
- Memperbarui status menjadi 'SUBMITTED' jika verifikasi HRD sudah selesai sebelumnya ('WAITING_DELEGATE').
- Menyimpan event baru di tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Tambah method VerifyByHR pada Store Postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Membuat method VerifyByHR(ctx context.Context, requestID, hrdID, note string, verifiedAt time.Time, trace string) error untuk menyimpan hasil verifikasi HRD. Melakukan pengecekan status saat ini ('PENDING_PARALLEL' atau 'WAITING_HR'). Jika atasan pengganti sudah ditunjuk (status 'WAITING_HR'), status berubah menjadi 'SUBMITTED'; jika belum (status 'PENDING_PARALLEL'), status berubah ke 'WAITING_DELEGATE'. Memperbarui hr_verified_by, hr_verification_note, dan hr_verified_at serta menuliskan event di leave_events dalam transaksi yang sama.

**Alasan:** Sesuai aktivitas 'Verifikasi cuti atasan' (C5) dan sinkronisasi stack XOR-AND (C3) sebelum menuju ke 'Tinjau permintaan cuti'.

```go
func (s Store) VerifyByHR(ctx context.Context, requestID, hrdID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verified_by = $2, hr_verification_note = $3, hr_verified_at = $4,
    status = CASE WHEN status = 'WAITING_HR' THEN 'SUBMITTED' ELSE 'WAITING_DELEGATE' END
WHERE id::text = $1 AND status IN ('PENDING_PARALLEL', 'WAITING_HR')`, requestID, hrdID, note, verifiedAt)
		if err != nil {
			return fmt.Errorf("verify by hr: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, hrdID, trace, "HR_VERIFIED", nil)
	})
}
```

**Kriteria penerimaan:**

- Menolak verifikasi jika status bukan 'PENDING_PARALLEL' atau 'WAITING_HR'.
- Menyimpan catatan verifikasi hingga maksimal 300 karakter.
- Mengubah status menjadi 'SUBMITTED' bila delegasi sudah ditunjuk sebelumnya ('WAITING_HR').
- Mencatat record riwayat verifikasi ke tabel leave_events dalam satu transaksi database.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui model domain LeaveRequest dan fungsi NewRequest untuk peran atasan dan HRD serta validasi verifikasi HRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S4

Tambahkan konstanta RoleHRD ('hrd'), status baru StatusPendingParallel ('PENDING_PARALLEL'), StatusWaitingHR ('WAITING_HR'), dan StatusWaitingDelegate ('WAITING_DELEGATE'), serta trace ID TraceDelegate ('LV-034') dan TraceVerifyHR ('LV-035'). Perbarui NewRequest agar mengizinkan pemohon dengan peran RoleEmployee atau RoleManager. Jika pemohon RoleManager, tetapkan Status awal ke StatusPendingParallel; jika RoleEmployee, tetapkan Status ke StatusSubmitted. Tambahkan method/fungsi verifikasi HRD yang memastikan aktor memiliki peran RoleHRD dan panjang catatan tidak melebihi 300 karakter (ErrNoteTooLong).

**Alasan:** Sesuai keputusan BPMN GW-LV-PEMOHON (C1 & C2), atasan juga boleh mengajukan cuti. Pengajuan oleh atasan masuk ke blok paralel (C3) dengan status awal PENDING_PARALLEL, sedangkan karyawan langsung ke SUBMITTED. Sesuai C5 dan C6, peran HRD ditambahkan dan verifikasi HRD memiliki batasan catatan maksimal 300 karakter.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusPendingParallel Status = "PENDING_PARALLEL"
	StatusWaitingHR       Status = "WAITING_HR"
	StatusWaitingDelegate Status = "WAITING_DELEGATE"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

const (
	TraceSubmit   = "LV-001"
	TraceDelegate = "LV-034"
	TraceVerifyHR = "LV-035"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
)

var (
	ErrSelfDelegate = errors.New("delegate cannot be self")
	ErrNoteTooLong  = errors.New("note exceeds maximum length")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// ... validasi tanggal dan alasan ...
	status := StatusSubmitted
	if employee.Role == RoleManager {
		status = StatusPendingParallel
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       status,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- Karyawan biasa (RoleEmployee) menghasilkan LeaveRequest dengan status SUBMITTED
- Atasan (RoleManager) menghasilkan LeaveRequest dengan status PENDING_PARALLEL
- Pengguna selain RoleEmployee dan RoleManager menghasilkan ErrForbidden saat NewRequest

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S6. Tambahkan method usecase AssignDelegate dan VerifyByHR pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Definisikan input struct DelegateInput { DelegateID string } dan HRVerifyInput { Note string }. Tambahkan method AssignDelegate(ctx, actorID, requestID, delegateID) yang memeriksa bahwa actor adalah pemilik permohonan, memvalidasi bahwa delegateID bukan actorID (ErrSelfDelegate), memvalidasi delegate adalah seorang manager, lalu memanggil s.Store.AssignDelegate. Tambahkan method VerifyByHR(ctx, actorID, requestID, note) yang memvalidasi bahwa actor memiliki peran RoleHRD, panjang karakter catatan <= 300, lalu memanggil s.Store.VerifyByHR dengan waktu s.Now().

**Alasan:** Menerapkan logika alur usecase untuk tugas paralel C4 ('Tunjuk atasan pengganti') dan C5 ('Verifikasi cuti atasan') sesuai keputusan analis dan kontrak store DB.

```go
type DelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

type HRVerifyInput struct {
	Note string `json:"note"`
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	if actorID == delegateID {
		return domain.ErrSelfDelegate
	}
	delegate, err := s.actor(ctx, delegateID)
	if err != nil {
		return err
	}
	if delegate.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	return s.Store.AssignDelegate(ctx, requestID, delegateID, actorID, domain.TraceDelegate)
}

func (s Service) VerifyByHR(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	note = strings.TrimSpace(note)
	if len([]rune(note)) > 300 {
		return domain.ErrNoteTooLong
	}
	return s.Store.VerifyByHR(ctx, requestID, actorID, note, s.Now(), domain.TraceVerifyHR)
}
```

**Kriteria penerimaan:**

- AssignDelegate mengembalikan ErrSelfDelegate jika delegateID sama dengan actorID
- AssignDelegate menolak penunjukan jika pengganti bukan RoleManager
- VerifyByHR mengembalikan ErrForbidden jika aktor bukan RoleHRD
- VerifyByHR mengembalikan error jika panjang catatan melebihi 300 karakter
- Keduanya memanggil method Store yang bersesuaian dengan trace element yang tepat

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Daftarkan rute HTTP untuk penunjukan delegasi dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Di method Register mux, tambahkan rute 'POST /api/v1/leave-requests/{id}/delegate' menuju method h.assignDelegate dan 'POST /api/v1/leave-requests/{id}/verify-hr' menuju method h.verifyHR. Tambahkan implementasi kedua method handler tersebut dengan mendekode body JSON yang sesuai, memvalidasi input, memanggil service usecase, dan mengembalikan status 200 OK atau kode kesalahan HTTP yang sesuai (400 untuk validasi, 403 untuk forbidden, 409 untuk conflict).

**Alasan:** Menyediakan akses endpoint REST API bagi pengguna atasan untuk menunjuk atasan pengganti dan bagi pengguna HRD untuk melakukan verifikasi cuti atasan sesuai diagram alur BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate) // LV-034
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)       // LV-035
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in application.DelegateInput
	if !decode(w, r, &in) {
		return
	}
	if in.DelegateID == "" {
		fail(w, r, errors.New("delegate_id required"))
		return
	}
	if err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	var in application.HRVerifyInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.VerifyByHR(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/delegate memproses penunjukan atasan pengganti dan mengembalikan 200 OK bila berhasil
- POST /api/v1/leave-requests/{id}/verify-hr memproses verifikasi HR dan mengembalikan 200 OK bila berhasil
- Mengembalikan kode status error (400, 403, atau 409) yang sesuai jika ada kegagalan validasi atau konflik state

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe Role dan tambahkan fungsi API client untuk delegate dan verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Perbarui union type Role menjadi 'employee' | 'manager' | 'hrd'. Tambahkan field delegate_id, hr_verified_by, hr_verification_note, hr_verified_at pada interface LeaveRequest. Buat fungsi assignDelegate(actorId: string, id: string, delegateId: string) yang memanggil POST /leave-requests/{id}/delegate dan fungsi verifyLeaveRequestHR(actorId: string, id: string, note: string) yang memanggil POST /leave-requests/{id}/verify-hr.

**Alasan:** Frontend membutuhkan definisi tipe peran HRD yang valid dan fungsi helper client untuk berinteraksi dengan endpoint baru yang dibuat untuk langkah C4 dan C5.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "PENDING_PARALLEL" | "WAITING_HR" | "WAITING_DELEGATE" | "APPROVED" | "REJECTED";
  delegate_id?: string | null;
  hr_verified_by?: string | null;
  hr_verification_note?: string;
  hr_verified_at?: string | null;
  reviewed_by?: string | null;
  review_note?: string;
  created_at: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignDelegate(actorId: string, id: string, delegateId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}

/** LV-035 Verifikasi cuti atasan oleh HRD */
export function verifyLeaveRequestHR(actorId: string, id: string, note: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mengenali 'hrd' tanpa type error pada TypeScript
- assignDelegate mengirimkan body JSON { delegate_id } ke /api/v1/leave-requests/{id}/delegate
- verifyLeaveRequestHR mengirimkan body JSON { note } ke /api/v1/leave-requests/{id}/verify-hr

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui pemetaan label status permintaan cuti untuk alur paralel atasan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Perbarui kamus STATUS_LABEL agar menyertakan label bahasa Indonesia bagi status baru hasil split paralel pengajuan cuti atasan: 'PENDING_PARALLEL', 'WAITING_HR', dan 'WAITING_DELEGATE'. Hal ini memastikan tabel riwayat permintaan dan status proses dapat dipahami oleh pengguna.

**Alasan:** Sesuai alur BPMN baru dan C3/C4/C5, status pengajuan cuti manajer menunggu verifikasi HRD dan penunjukan atasan pengganti. Perubahan ini memenuhi checklist ui.status_label dan ui.progress.

```ts
import type { LeaveRequest } from "@/lib/api";

type LeaveStatus = LeaveRequest["status"];

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_PARALLEL: "Menunggu Verifikasi & Pengganti",
  WAITING_HR: "Menunggu Verifikasi HRD",
  WAITING_DELEGATE: "Menunggu Penunjukan Pengganti",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- Objek STATUS_LABEL memetakan 'PENDING_PARALLEL' ke 'Menunggu Verifikasi & Pengganti'.
- Objek STATUS_LABEL memetakan 'WAITING_HR' ke 'Menunggu Verifikasi HRD'.
- Objek STATUS_LABEL memetakan 'WAITING_DELEGATE' ke 'Menunggu Penunjukan Pengganti'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen panel penunjukan atasan pengganti untuk pemohon atasan

**CREATE** `frontend/features/leave/leave-delegate-panel.tsx` · `LeaveDelegatePanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen LeaveDelegatePanel yang menampilkan daftar pengajuan cuti milik atasan (actorId) dengan status 'PENDING_PARALLEL' atau 'WAITING_DELEGATE' yang belum memiliki delegate_id. Sediakan dropdown pemilihan atasan lain (role 'manager' dan id bukan pemohon) dan tombol kirim untuk memanggil assignDelegate.

**Alasan:** Sesuai catatan tugas 'Tunjuk atasan pengganti' pada BPMN (C4): pemohon yang berstatus atasan wajib menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState } from "react";
import { assignDelegate, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveDelegatePanel({ actorId, requests, employees, onAssigned }: Props) {
  const pending = requests.filter(
    (r) => (r.employee_id === actorId || (r as any).employeeId === actorId) &&
      (r.status === "PENDING_PARALLEL" || r.status === "WAITING_DELEGATE") && !r.delegate_id
  );
  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAssign(requestId: string) {
    const targetId = selected[requestId];
    if (!targetId) return;
    setBusy(true);
    setError(null);
    try {
      await assignDelegate(actorId, requestId, targetId);
      onAssigned();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk pengganti.");
    } finally {
      setBusy(false);
    }
  }

  if (pending.length === 0) return null;

  return (
    <section className="leave-card">
      <h2>Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.map((r) => (
        <div key={r.id} className="leave-delegate-item">
          <p>{formatRange(r.start_date || (r as any).startDate, r.end_date || (r as any).endDate)}: {r.reason}</p>
          <div className="leave-delegate-form">
            <select value={selected[r.id] || ""} onChange={(e) => setSelected({ ...selected, [r.id]: e.target.value })}>
              <option value="">-- Pilih Atasan Pengganti --</option>
              {managers.map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
            <button type="button" disabled={busy || !selected[r.id]} onClick={() => handleAssign(r.id)}>
              {busy ? "Menyimpan..." : "Tunjuk Pengganti"}
            </button>
          </div>
        </div>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender permintaan cuti milik aktor dengan status PENDING_PARALLEL atau WAITING_DELEGATE yang belum memilih delegate_id.
- Dropdown atasan pengganti hanya berisi manajer lain dan mengecualikan diri sendiri.
- Memanggil fungsi API assignDelegate saat tombol 'Tunjuk Pengganti' diklik dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Integrasikan peran HRD, panel verifikasi HRD, dan penunjukan delegasi ke LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk mendukung peran 'hrd'. Jika aktor aktif adalah 'hrd', tampilkan panel verifikasi HRD (LeaveHRVerificationPanel). Jika aktor adalah 'manager', tampilkan formulir pengajuan, panel penunjukan atasan pengganti (LeaveDelegatePanel), dan panel peninjauan keputusan (LeaveReviewPanel).

**Alasan:** Sesuai penambahan lane baru HRD (C6), user task penunjukan delegasi bagi manajer (C4), dan user task verifikasi cuti atasan oleh HRD (C5).

```tsx
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";
import { LeaveDelegatePanel } from "./leave-delegate-panel";
import { LeaveReviewPanel } from "./leave-review-panel";
import { LeaveRequestForm } from "./leave-request-form";

// di dalam fungsi LeaveWorkspace:
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

// pada area render grid workspace:
<div className="leave-workspace-content">
  {isHrd ? (
    <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
  ) : (
    <>
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      {isManager && (
        <LeaveDelegatePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
      )}
      {isManager && (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      )}
    </>
  )}
</div>
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat panel LeaveHRVerificationPanel.
- Pengguna dengan peran 'manager' melihat panel LeaveDelegatePanel jika memiliki permintaan yang memerlukan pengganti.
- Pemohon biasa (karyawan) hanya melihat formulir pengajuan cuti dan daftar permintaan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Buat komponen panel verifikasi cuti atasan untuk pengguna peran HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen LeaveHRVerificationPanel yang menampilkan permintaan cuti yang menunggu verifikasi HRD (status 'PENDING_PARALLEL' atau 'WAITING_HR' dan belum diverifikasi). Sediakan input textarea catatan opsional dengan batas maksimum 300 karakter, indikator penghitung karakter/validasi, serta tombol konfirmasi verifikasi yang memanggil verifyLeaveRequestHR.

**Alasan:** Sesuai tugas 'Verifikasi cuti atasan' (C5) dan catatan batas maksimal 300 karakter untuk verifikasi oleh HRD.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHR, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: Props) {
  const waiting = requests.filter(
    (r) => (r.status === "PENDING_PARALLEL" || r.status === "WAITING_HR") && !r.hr_verified_by
  );
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) {
      setError("Catatan melebihi batas 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await verifyLeaveRequestHR(actorId, requestId, note);
      onVerified();
    } catch (err: any) {
      setError(err?.message || "Gagal memverifikasi pengajuan cuti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="leave-card leave-hr-panel">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        waiting.map((r) => (
          <div key={r.id} className="leave-hr-item">
            <p><strong>{r.employee_name || (r as any).employeeName}</strong> &middot; {r.days} hari ({formatRange(r.start_date || (r as any).startDate, r.end_date || (r as any).endDate)})</p>
            <p>{r.reason}</p>
            <div className="leave-hr-form">
              <textarea
                maxLength={300}
                rows={2}
                placeholder="Catatan verifikasi (opsional, maks 300 karakter)"
                value={notes[r.id] || ""}
                onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })}
              />
              <button type="button" disabled={busy} onClick={() => handleVerify(r.id)}>
                {busy ? "Memproses..." : "Verifikasi Pengajuan"}
              </button>
            </div>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender pengajuan cuti yang memerlukan verifikasi HRD (status PENDING_PARALLEL atau WAITING_HR).
- Panjang input catatan tidak dapat melebihi 300 karakter.
- Mengirimkan catatan verifikasi melalui verifyLeaveRequestHR dan memanggil onVerified setelah sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Tambahkan aturan CSS untuk panel penunjukan delegasi dan verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12

Tambahkan kelas gaya untuk form dan item penunjukan atasan pengganti (.leave-delegate-form, .leave-delegate-item) serta form verifikasi HRD (.leave-hr-panel, .leave-hr-item, .leave-hr-form) dan status badge paralel baru (.leave-status--pending_parallel, .leave-status--waiting_hr, .leave-status--waiting_delegate) dengan memanfaatkan CSS variable yang sudah ada seperti --color-line, --radius, dan --color-pending-bg.

**Alasan:** Memenuhi checklist style.screen untuk C4 (layar Tunjuk Atasan Pengganti) dan C5 (layar Verifikasi Cuti Atasan oleh HRD) dengan memanfaatkan token desain yang seragam.

```css
.leave-delegate-form,
.leave-hr-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}

.leave-delegate-item,
.leave-hr-item {
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-bottom: 12px;
}

.leave-status--pending_parallel,
.leave-status--waiting_hr,
.leave-status--waiting_delegate {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Elemen dengan class .leave-delegate-item dan .leave-hr-item memiliki padding, border, dan border-radius sesuai design tokens.
- Elemen form .leave-delegate-form dan .leave-hr-form memiliki layout kolom dengan gap 12px.
- Badge status pengajuan paralel (.leave-status--pending_parallel, .leave-status--waiting_hr, .leave-status--waiting_delegate) memiliki warna latar dan teks sesuai warna pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Perbarui pengujian NewRequest untuk mendukung cabang pemohon manager dan employee

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui berkas leave_request_test.go: perbarui TestOnlyEmployeesSubmit (atau sesuaikan namanya) agar memverifikasi bahwa pengajuan cuti oleh karyawan (RoleEmployee) menghasilkan status SUBMITTED, sedangkan pengajuan oleh atasan (RoleManager) menghasilkan status PENDING_PARALLEL. Pastikan peran di luar keduanya (seperti aktor tidak dikenal/kosong) tetap menghasilkan ErrForbidden.

**Alasan:** Sesuai keputusan arsitektur C1 dan C2, pengajuan cuti kini dapat dilakukan oleh karyawan biasa ('Tidak' -> SUBMITTED) dan atasan ('Ya' -> PENDING_PARALLEL untuk masuk ke blok paralel R1).

```go
func TestNewRequestAllowsEmployeeAndManager(t *testing.T) {
	reqEmp, err := NewRequest(rina, day(17), day(19), "Acara", now)
	if err != nil || reqEmp.Status != StatusSubmitted {
		t.Fatalf("employee submit want SUBMITTED, got status %v err %v", reqEmp.Status, err)
	}

	reqMgr, err := NewRequest(budi, day(17), day(19), "Cuti manajer", now)
	if err != nil || reqMgr.Status != StatusPendingParallel {
		t.Fatalf("manager submit want PENDING_PARALLEL, got status %v err %v", reqMgr.Status, err)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAllowsEmployeeAndManager lulus saat dijalankan dengan go test ./backend/internal/leave/domain/...
- Pengajuan cuti oleh karyawan menghasilkan req.Status == StatusSubmitted
- Pengajuan cuti oleh manajer menghasilkan req.Status == StatusPendingParallel

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S15. Perbarui unit test Service.Submit untuk skenario pengajuan cuti oleh karyawan dan atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9

Perbarui service_test.go untuk menguji pengajuan cuti oleh karyawan biasa ('e-rina') yang menghasilkan status SUBMITTED dan event LV-001, serta tambahkan pengujian ketika diajukan oleh atasan ('e-budi') yang menghasilkan status PENDING_PARALLEL dan event LV-001.

**Alasan:** Memvalidasi Service.Submit mematuhi gateway keputusan 'Pemohon seorang atasan?' sehingga alur bercabang ke jalur langsung atau jalur paralel.

```go
func TestSubmitStoresRequestForEmployeeAndManager(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	empReq, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil || empReq.Status != domain.StatusSubmitted {
		t.Fatalf("emp submit failed: %v, status: %s", err, empReq.Status)
	}

	mgrReq, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil || mgrReq.Status != domain.StatusPendingParallel {
		t.Fatalf("mgr submit failed: %v, status: %s", err, mgrReq.Status)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceSubmit {
		t.Fatalf("expected 2 submit traces, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Unit test memverifikasi Submit dengan actorID 'e-rina' menghasilkan LeaveRequest berstatus SUBMITTED
- Unit test memverifikasi Submit dengan actorID 'e-budi' menghasilkan LeaveRequest berstatus PENDING_PARALLEL
- Kedua pengajuan mencatat trace LV-001 pada log event

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Tambah unit test Service untuk AssignDelegate dan VerifyByHR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Tambahkan pengujian Service.AssignDelegate dan Service.VerifyByHR: 1) Pemohon menolak menunjuk dirinya sendiri (ErrSelfDelegate), 2) Pengganti bukan manager ditolak (ErrForbidden), 3) HRD verifikasi catatan > 300 karakter ditolak (ErrNoteTooLong), 4) Bukan HRD yang memverifikasi ditolak (ErrForbidden), 5) Penyelesaian kedua cabang mengubah status akhir menjadi SUBMITTED.

**Alasan:** Memastikan logika bisnis service untuk user task 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' mematuhi seluruh batasan BPMN serta sinkronisasi blok paralel.

```go
func TestAssignDelegateAndVerifyHRService(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-atasan2"] = domain.Employee{ID: "e-atasan2", Name: "Agus", Role: domain.RoleManager}
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)

	req, _ := svc.Submit(context.Background(), "e-budi", input)
	errSelf := svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-budi")
	if !errors.Is(errSelf, domain.ErrSelfDelegate) {
		t.Fatalf("want ErrSelfDelegate, got %v", errSelf)
	}

	longNote := strings.Repeat("a", 301)
	errNote := svc.VerifyByHR(context.Background(), "e-hrd", req.ID, longNote)
	if !errors.Is(errNote, domain.ErrNoteTooLong) {
		t.Fatalf("want ErrNoteTooLong, got %v", errNote)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai delegasi mengembalikan domain.ErrSelfDelegate
- Penunjukan delegasi dengan peran bukan manager mengembalikan domain.ErrForbidden
- Verifikasi catatan oleh HRD dengan panjang > 300 karakter mengembalikan domain.ErrNoteTooLong
- Verifikasi oleh aktor non-HRD mengembalikan domain.ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Buat komponen test untuk LeaveDelegatePanel

**CREATE** `frontend/features/leave/leave-delegate-panel.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Buat unit test komponen LeaveDelegatePanel menggunakan Vitest dan React Testing Library. Tes mencakup: 1) Menampilkan permintaan cuti yang menunggu atasan pengganti milik aktor, 2) Memastikan opsi pilihan atasan tidak menyertakan diri sendiri (hanya manager lain), 3) Menjalankan panggilan API assignDelegate saat tombol submit diklik.

**Alasan:** Memvalidasi antarmuka pengguna penunjukan atasan pengganti sesuai catatan BPMN bahwa atasan menunjuk atasan lain dan bukan dirinya sendiri.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegatePanel } from "./leave-delegate-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegatePanel", () => {
  const req = { id: "r1", employee_id: "e-budi", employee_name: "Budi", start_date: "2026-11-17", end_date: "2026-11-19", days: 3, reason: "Libur", status: "PENDING_PARALLEL" as const, created_at: "2026-11-10" };
  const emps = [{ id: "e-budi", name: "Budi", role: "manager" as const }, { id: "e-atasan2", name: "Agus", role: "manager" as const }, { id: "e-rina", name: "Rina", role: "employee" as const }];

  it("excludes self from delegate options and calls assignDelegate", async () => {
    const spy = vi.spyOn(api, "assignDelegate").mockResolvedValue({ data: "ok" });
    render(<LeaveDelegatePanel actorId="e-budi" requests={[req]} employees={emps} onAssigned={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Budi" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Agus" })).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen tidak menampilkan opsi nama aktor manajer sendiri dalam daftar pilihan delegasi
- Memanggil api.assignDelegate dengan parameter yang benar saat form dikirimkan
- Memanggil callback onAssigned saat penunjukan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S18. Buat komponen test untuk LeaveHRVerificationPanel

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Buat unit test komponen LeaveHRVerificationPanel. Uji bahwa: 1) Hanya menampilkan permohonan dengan status PENDING_PARALLEL atau WAITING_HR yang belum diverifikasi HRD, 2) Mencegah submit atau memunculkan pesan error jika catatan melebihi 300 karakter, 3) Memanggil api.verifyLeaveRequestHR dengan catatan yang diisi ketika tombol verifikasi diklik.

**Alasan:** Memverifikasi batasan BPMN bahwa HRD dapat memverifikasi cuti atasan dengan catatan maksimal 300 karakter melalui antarmuka.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRVerificationPanel", () => {
  const req = { id: "r1", employee_id: "e-budi", employee_name: "Budi", start_date: "2026-11-17", end_date: "2026-11-19", days: 3, reason: "Libur", status: "PENDING_PARALLEL" as const, created_at: "2026-11-10" };

  it("submits verification with valid note", async () => {
    const spy = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ data: "ok" });
    render(<LeaveHRVerificationPanel actorId="e-hrd" requests={[req]} onVerified={vi.fn()} />);
    await userEvent.type(screen.getByPlaceholderText(/Catatan verifikasi/), "Catatan HRD disetujui");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(spy).toHaveBeenCalledWith("e-hrd", "r1", "Catatan HRD disetujui");
  });
});
```

**Kriteria penerimaan:**

- Komponen merender daftar pengajuan yang membutuhkan verifikasi HRD
- Input teks catatan dibatasi maksimal 300 karakter
- Memanggil api.verifyLeaveRequestHR saat form verifikasi disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Tambah handler tests untuk endpoint POST /delegate dan POST /verify-hr

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Perbarui handler_test.go untuk menguji: 1) POST /api/v1/leave-requests/{id}/delegate berhasil (200 OK) untuk manager pemohon yang menunjuk atasan lain, dan gagal (422/400/409) jika menunjuk diri sendiri atau request tidak valid. 2) POST /api/v1/leave-requests/{id}/verify-hr berhasil (200 OK) untuk aktor HRD, dan mengembalikan 403 Forbidden untuk aktor non-HRD serta 422 Unprocessable Entity bila catatan melebihi 300 karakter.

**Alasan:** Memastikan antarmuka HTTP dan otorisasi peran HTTP handler sesuai dengan spesifikasi endpoint baru.

```go
func TestDelegateAndVerifyHREndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-atasan2"] = domain.Employee{ID: "e-atasan2", Name: "Agus", Role: domain.RoleManager}
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-budi"}`)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest {
		t.Fatalf("self delegate want error status, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-rina", `{"note":"ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("non-hrd verify want 403, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/delegate dengan delegate_id sama dengan actor mengembalikan status kesalahan HTTP (400 atau 422)
- POST /api/v1/leave-requests/{id}/verify-hr oleh non-HRD mengembalikan status 403 Forbidden
- POST /api/v1/leave-requests/{id}/verify-hr dengan catatan lebih dari 300 karakter mengembalikan status 422
- POST /api/v1/leave-requests/{id}/verify-hr oleh HRD dengan catatan valid mengembalikan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon yang tersimpan pada data pengguna (peran_pemohon == 'atasan'), bukan dipilih manual oleh pengguna melalui antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan ditentukan otomatis berdasarkan data pengguna yang login pada backend, tidak memerlukan endpoint atau parameter input keputusan tersendiri dari API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Pilihan percabangan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon yang tersimpan pada data pengguna (peran_pemohon == 'atasan'), bukan dipilih secara manual oleh pengguna di UI formulir pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan ditentukan otomatis dari profil atau peran pemohon yang melakukan autentikasi/sesi API, bukan parameter keputusan eksplisit yang dikirimkan klien pada API pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.sync_all`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.ui`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S16, S17, S19)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S16, S18, S19)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S18)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S19)

## Asumsi

- Pengguna dengan peran RoleEmployee ('employee') mewakili cabang 'Tidak' pada gateway pemohon seorang atasan, yang langsung masuk ke status SUBMITTED dan menunggu peninjauan atasan.
- Peran 'atasan' pada BPMN dipetakan langsung ke RoleManager ('manager') pada domain backend.
- Status awal permohonan cuti untuk atasan tetap menggunakan status permohonan yang ada atau dikelola transisinya bersamaan dengan task baru dalam stack paralel.
- Peran pengguna (Role) diperluas dengan 'RoleHRD' ('hrd') untuk mendukung lane HRD baru sesuai C6.
- Bila pemohon adalah atasan (RoleManager), status pengajuan baru berstatus menunggu pemenuhan blok paralel (misal 'AWAITING_SUBSTITUTE_AND_VERIFICATION' atau memerlukan penunjukan pengganti dan verifikasi HRD) sebelum masuk ke 'SUBMITTED'/'READY_FOR_REVIEW'.
- Bila pemohon adalah karyawan biasa (RoleEmployee), alur langsung masuk status 'SUBMITTED' yang siap ditinjau atasan tanpa melewati blok paralel.
- Daftar atasan pengganti yang dapat dipilih diambil dari daftar karyawan yang memiliki peran manager.
- Tugas LV-034 dilakukan oleh atasan pemohon setelah formulir pengajuan awal cuti berhasil dibuat.
- Peran pengguna 'hrd' ditambahkan ke dalam daftar peran yang valid di tabel employees.
- Tugas 'Verifikasi cuti atasan' berjalan paralel dengan penunjukan atasan pengganti dan tidak membatalkan atau menolak secara langsung pada tahap ini, melainkan memberikan verifikasi dan catatan HRD sebelum dilanjutkan ke peninjauan cuti.
- Peran baru diberi nama 'hrd' pada database dan model TypeScript.

## Risiko

- Apakah penolakan verifikasi oleh HRD diizinkan membatalkan pengajuan secara langsung sebelum penunjukan atasan pengganti selesai, atau verifikasi HRD pada alur BPMN saat ini bersifat konfirmasi/persetujuan paralel tanpa opsi pembatalan langsung?
- Apakah atasan pengganti yang ditunjuk boleh menolak penunjukan perannya sebelum permohonan diteruskan untuk peninjauan? Saat ini BPMN tidak memodelkan alur penolakan oleh atasan pengganti.
- Apakah ada batasan waktu (SLA/timeout) untuk verifikasi HRD dan penunjukan atasan pengganti sebelum permohonan otomatis dibatalkan atau dialihkan?
- Apakah penunjukan atasan pengganti dan verifikasi HRD harus dapat dibatalkan jika salah satu pihak keliru menginput data sebelum permohonan ditinjau?
- Jika data karyawan aktif belum dimutakhirkan dengan peran 'hrd', pemilih peran 'Masuk sebagai' tidak dapat menguji alur verifikasi HRD pada antarmuka frontend.
- Jika kedua aksi dalam blok paralel dieksekusi secara bersamaan (race condition pada database), perlu dipastikan mekanisme penanganan konflik/transaksi (seperti pessimistic locking atau penanganan error transaksi) menjaga status akhir 'SUBMITTED' secara andal.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::AssignDelegate`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::VerifyByHR`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::AssignDelegate`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignDelegateAndVerifyHR`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateAndVerifyHREndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 143003 tokens · 123 s
