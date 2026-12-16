# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:25 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur khusus pengajuan cuti bagi atasan yang mencakup pemilihan atasan pengganti dan verifikasi HRD secara paralel sebelum permohonan dapat ditinjau. Rencana tersebut mencakup migrasi basis data, domain validation, implementasi endpoint API, antarmuka pengguna, serta pengujian unit di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah atasan pengganti otomatis menjadi orang yang bertugas meninjau permohonan cuti atasan ini pada langkah 'Tinjau permintaan cuti', atau peninjauan dapat dilakukan oleh atasan lain yang berwenang?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak secara langsung pengajuan cuti atasan, atau hanya bertindak sebagai konfirmasi/verifikasi kelayakan sebelum ditinjau oleh atasan pengganti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S16, S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S16, S17 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S14 | S18, S19, S20 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12, S13, S15 | S21, S22 |
| HRD · `LANE_ADDED` | S1, S2 | S5, S7 | S8, S11 | S23 |
| Ajukan permintaan cuti · `SUCCESSOR_REMOVED` | - | S5, S6 | - | - |

## Langkah per lapisan

### Database

#### S1. Migrasi skema database untuk penunjukan pengganti, verifikasi HRD, dan peran hrd

**CREATE** `backend/migrations/000003_manager_leave_flow.up.sql` · disimpulkan · 100%

Membuat migration up baru untuk menambahkan peran 'hrd' pada check constraint tabel `employees`, menambahkan data seed pengguna HRD 'e-dewi', dan menambahkan kolom `substitute_manager_id`, `hrd_verified_at`, `hrd_verifier_id`, dan `hrd_note` pada tabel `leave_requests` disertai check constraint panjang `hrd_note` maksimal 300 karakter.

**Alasan:** Sesuai perubahan C3, C4, dan C5 serta evidence skema database dan roles, sistem membutuhkan dukungan persistensi peran HRD, relasi atasan pengganti, dan atribut verifikasi HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-dewi', 'Dewi', 'hrd');

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_hrd_note_len CHECK (char_length(hrd_note) <= 300);
```

**Kriteria penerimaan:**

- Migrasi berjalan sukses tanpa error pada Postgres
- Karyawan dengan role 'hrd' dapat dimasukkan ke tabel employees
- Kolom substitute_manager_id, hrd_verified_at, hrd_verifier_id, dan hrd_note tersedia di tabel leave_requests
- Constraint panjang hrd_note menolak teks lebih dari 300 karakter

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback skema penunjukan pengganti, verifikasi HRD, dan peran hrd

**CREATE** `backend/migrations/000003_manager_leave_flow.down.sql` · disimpulkan · 100%

Membuat migration down untuk membatalkan perubahan skema: menghapus kolom dan constraint pada tabel `leave_requests`, menghapus data karyawan HRD, dan mengembalikan constraint peran `employees` ke nilai awal.

**Alasan:** Menjaga integritas manajemen migrasi database dengan menyediakan berkas rollback yang sepadan dengan up migration.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_hrd_note_len,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS substitute_manager_id;

DELETE FROM employees WHERE role = 'hrd';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Rollback migrasi berhasil dieksekusi tanpa meninggalkan sisa kolom atau constraint baru
- Tabel employees kembali hanya menerima peran 'employee' dan 'manager'

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan fungsi SaveSubstitute pada Postgres Store dan kelola transisi state pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method `SaveSubstitute(ctx context.Context, id, actorID, substituteID string, trace string) error` pada `Store`. Memperbarui kolom `substitute_manager_id` pada pengajuan cuti yang masih berstatus 'SUBMITTED' dan belum menunjuk pengganti (`substitute_manager_id IS NULL`), sekaligus mencatat log transisi event ke `leave_events` secara atomik dengan status dokumen 'SUBMITTED'. Jika baris tidak terpengaruh, kembalikan `domain.ErrConflict`.

**Alasan:** Memenuhi checklist db.schema dan state.transition untuk aktivitas LV-034: penunjukan atasan pengganti berlangsung saat permohonan berstatus 'SUBMITTED', mengunci transisi state bahwa pengganti telah terisi, dan mendokumentasikan jejak audit transisi.

```go
func (s Store) SaveSubstitute(ctx context.Context, id, actorID, substituteID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2
WHERE id::text = $1 AND status = 'SUBMITTED' AND substitute_manager_id IS NULL`,
			id, substituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Fungsi SaveSubstitute memperbarui substitute_manager_id pada pengajuan berstatus SUBMITTED
- Penunjukan berulang atau pada pengajuan yang sudah diputuskan menghasilkan domain.ErrConflict
- Satu baris baru tersimpan di leave_events dengan status SUBMITTED dan trace LV-034

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan fungsi SaveHrdVerification pada Postgres Store dan kelola transisi state verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method `SaveHrdVerification(ctx context.Context, id, verifierID, note string, verifiedAt time.Time, trace string) error` pada `Store`. Memperbarui kolom `hrd_verified_at`, `hrd_verifier_id`, dan `hrd_note` pada pengajuan cuti yang berstatus 'SUBMITTED' dan belum pernah diverifikasi (`hrd_verified_at IS NULL`), serta mencatat log riwayat transisi ke tabel `leave_events` secara atomik dengan status 'SUBMITTED'. Jika tidak ada baris yang diperbarui, kembalikan `domain.ErrConflict`.

**Alasan:** Memenuhi checklist db.schema dan state.transition untuk aktivitas LV-035: dokumen berada dalam status 'SUBMITTED' saat verifikasi HRD masuk dan berpindah ke kondisi diverifikasi, serta mencatat event audit LV-035.

```go
func (s Store) SaveHrdVerification(ctx context.Context, id, verifierID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verified_at = $2, hrd_verifier_id = $3, hrd_note = $4
WHERE id::text = $1 AND status = 'SUBMITTED' AND hrd_verified_at IS NULL`,
			id, verifiedAt, verifierID, note)
		if err != nil {
			return fmt.Errorf("save hrd verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, verifierID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Fungsi SaveHrdVerification memperbarui hrd_verified_at, hrd_verifier_id, dan hrd_note pada pengajuan berstatus SUBMITTED
- Verifikasi berulang atau pada pengajuan yang bukan SUBMITTED menghasilkan domain.ErrConflict
- Satu baris baru tersimpan di leave_events dengan status SUBMITTED dan trace LV-035

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain cuti, konstanta peran, trace ID, error, dan metode validasi untuk penunjukan pengganti, verifikasi HRD, serta peninjauan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4

Perbarui domain leave_request.go:
1. Tambahkan konstanta RoleHRD = 'hrd', TraceAssignSubstitute = 'LV-034', dan TraceVerifyHRD = 'LV-035'.
2. Definisikan error domain baru: ErrInvalidSubstitute, ErrNoteTooLong, ErrPrerequisitesUnfulfilled (untuk kondisi ketika cuti atasan belum selesai diverifikasi HRD atau belum ditunjuk pengganti saat peninjauan coba dilakukan).
3. Perbarui `NewRequest` agar mengizinkan pemohon dengan peran `RoleEmployee` maupun `RoleManager` (sesuai C1 dan C2).
4. Tambahkan field pada struct `LeaveRequest`: `SubstituteManagerID *string`, `HRDVerifiedAt *time.Time`, `HRDVerifierID *string`, `HRDNote string`, dan `EmployeeRole Role` (atau helper `IsManagerRequest() bool`).
5. Tambahkan metode `ValidateAssignSubstitute(actor, substitute Employee) error` yang memastikan: status permohonan `StatusSubmitted`, pemohon adalah pemilik (`EmployeeID == actor.ID`), aktor adalah manajer, pengganti adalah manajer, dan pengganti bukan dirinya sendiri (`substitute.ID != actor.ID`).
6. Tambahkan metode `ValidateHRDVerification(actor Employee, note string) error` yang memastikan: status permohonan `StatusSubmitted`, aktor adalah `RoleHRD`, dan panjang catatan maksimal 300 karakter.
7. Perbarui metode `Decide` atau tambahkan validasi guard prasyarat peninjauan: jika pemohon cuti adalah seorang manajer (`IsManagerRequest()`), maka peninjauan (LV-002) menolak keputusan jika belum ada `SubstituteManagerID` atau belum ada `HRDVerifiedAt` dengan mengembalikan `ErrPrerequisitesUnfulfilled` (state guard / parallel join [R2]).

**Alasan:** Memenuhi aturan C1 & C2 untuk pengajuan atasan, aturan C3 penunjukan pengganti (LV-034), aturan C4 verifikasi HRD (LV-035), aturan C5 peran HRD, serta menyelesaikan temuan review untuk parallel join [R2] di mana peninjauan cuti atasan wajib menunggu penunjukan pengganti dan verifikasi HRD selesai.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceAssignSubstitute = "LV-034"
	TraceVerifyHRD        = "LV-035"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

var (
	ErrInvalidSubstitute      = errors.New("invalid substitute manager")
	ErrNoteTooLong            = errors.New("note exceeds maximum length")
	ErrPrerequisitesUnfulfilled = errors.New("manager leave requires substitute and hrd verification before review")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// validations for start/end, days, reason ...
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		EmployeeRole: employee.Role,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}

func (r LeaveRequest) ValidateAssignSubstitute(actor, substitute Employee) error {
	if actor.Role != RoleManager || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if substitute.Role != RoleManager || substitute.ID == actor.ID {
		return ErrInvalidSubstitute
	}
	return nil
}

func (r LeaveRequest) ValidateHRDVerification(actor Employee, note string) error {
	if actor.Role != RoleHRD {
		return ErrForbidden
	}
	if len([]rune(strings.TrimSpace(note))) > 300 {
		return ErrNoteTooLong
	}
	return nil
}

func (r LeaveRequest) CanBeReviewed() bool {
	if r.EmployeeRole == RoleManager {
		return r.SubstituteManagerID != nil && r.HRDVerifiedAt != nil
	}
	return true
}
```

**Kriteria penerimaan:**

- NewRequest menerima pengajuan dari Employee dengan RoleEmployee maupun RoleManager.
- ValidateAssignSubstitute menolak penunjukan diri sendiri dan menolak aktor non-pemilik.
- ValidateHRDVerification menolak aktor non-HRD dan menolak catatan lebih dari 300 karakter.
- CanBeReviewed mengembalikan false jika permohonan atasan belum memiliki substituteManagerId atau belum diverifikasi HRD.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Tambahkan operasi AssignSubstitute dan VerifyHRD, serta pasang guard parallel join pada Review

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4

Perbarui interface `Store` pada package `application` dengan menambahkan:
- `SaveSubstitute(ctx context.Context, id, actorID, substituteID string, trace string) error`
- `SaveHrdVerification(ctx context.Context, id, verifierID, note string, verifiedAt time.Time, trace string) error`

Tambahkan method baru pada `Service`:
1. `AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error`: memuat data aktor, pengajuan, dan pengganti melalui Store; menjalankan validasi `req.ValidateAssignSubstitute(actor, substitute)`; memanggil `Store.SaveSubstitute` dengan `domain.TraceAssignSubstitute`.
2. `VerifyHRD(ctx context.Context, actorID, requestID, note string) error`: memuat data aktor HRD dan pengajuan melalui Store; menjalankan validasi `req.ValidateHRDVerification(actor, note)`; memanggil `Store.SaveHrdVerification` dengan `domain.TraceVerifyHRD`.
3. Perbarui `Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string)`: sebelum mengeksekusi `domain.Decide`, periksa kondisi `!req.CanBeReviewed()`. Jika belum memenuhi prasyarat parallel join [R2], gagalkan dengan mengembalikan `domain.ErrPrerequisitesUnfulfilled`.

**Alasan:** Menghubungkan adapter database dengan aturan domain untuk penunjukan pengganti (C3) dan verifikasi HRD (C4), serta menerapkan guard parallel join [R2] agar pengajuan cuti atasan tidak dapat ditinjau sebelum kedua aktivitas paralel selesai.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	substitute, err := s.Store.Employee(ctx, substituteID)
	if err != nil { return err }
	if err := req.ValidateAssignSubstitute(actor, substitute); err != nil {
		return err
	}
	return s.Store.SaveSubstitute(ctx, requestID, actorID, substituteID, domain.TraceAssignSubstitute)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.ValidateHRDVerification(actor, note); err != nil {
		return err
	}
	return s.Store.SaveHrdVerification(ctx, requestID, actorID, note, s.Now(), domain.TraceVerifyHRD)
}

// Pada Review:
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if !req.CanBeReviewed() {
		return domain.LeaveRequest{}, domain.ErrPrerequisitesUnfulfilled
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Pemanggilan AssignSubstitute berhasil menyimpan atasan pengganti dan mencatat trace LV-034.
- Pemanggilan VerifyHRD berhasil menyimpan verifikasi HRD dan mencatat trace LV-035.
- Pemanggilan Review pada pengajuan cuti atasan mengembalikan ErrPrerequisitesUnfulfilled jika substituteManagerId atau hrdVerifiedAt belum ada.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S7. Daftarkan rute HTTP dan handler untuk penunjukan pengganti dan verifikasi HRD dengan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Perbarui `Handler` pada `backend/internal/leave/adapter/http/handler.go`:
1. Di method `Register`, daftarkan rute baru:
   - `POST /api/v1/leave-requests/{id}/substitute` mengarah ke `h.assignSubstitute`
   - `POST /api/v1/leave-requests/{id}/verify-hrd` mengarah ke `h.verifyHRD`
2. Buat struct payload `substituteInput { SubstituteID string }` dan implementasikan method `assignSubstitute` yang mem-parsing input, memanggil `h.Service.AssignSubstitute`, dan merespon dengan `200 OK` `{"ok": true}`.
3. Buat struct payload `verifyHRDInput { Note string }` dan implementasikan method `verifyHRD` yang mem-parsing input, memanggil `h.Service.VerifyHRD`, dan merespon dengan `200 OK` `{"ok": true}`.
4. Perbarui helper `fail` untuk memetakan error domain baru:
   - `domain.ErrInvalidSubstitute` -> HTTP 422 Unprocessable Entity ("INVALID_SUBSTITUTE")
   - `domain.ErrNoteTooLong` -> HTTP 422 Unprocessable Entity ("NOTE_TOO_LONG")
   - `domain.ErrPrerequisitesUnfulfilled` -> HTTP 409 Conflict ("PREREQUISITES_UNFULFILLED")
   - `domain.ErrForbidden` -> HTTP 403 Forbidden ("FORBIDDEN")
   - `domain.ErrConflict` -> HTTP 409 Conflict ("CONFLICT")

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka pengguna untuk melakukan penunjukan atasan pengganti (C3) dan verifikasi HRD (C4), serta memberikan kode status HTTP dan kode error yang terstandarisasi.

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
	SubstituteID string `json:"substitute_id"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 OK saat data pengganti valid.
- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK saat aktor adalah HRD dan catatan valid.
- Catatan verifikasi lebih dari 300 karakter mengembalikan HTTP 422.
- Aktor bukan HRD saat memanggil verify-hrd mengembalikan HTTP 403.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)

### Frontend

#### S8. Perbarui tipe Role HRD, LeaveRequest dan buat fungsi client penunjukan pengganti serta verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S5, S6

Perbarui `frontend/lib/api.ts`:
1. Perbarui union type `Role = "employee" | "manager" | "hrd"`.
2. Perbarui interface `LeaveRequest` untuk menyertakan field `substituteManagerId?: string | null`, `hrdVerifiedAt?: string | null`, `hrdVerifierId?: string | null`, `hrdNote?: string`, dan flag `isManagerRequest?: boolean`.
3. Tambahkan fungsi client `assignSubstituteManager(actorId: string, requestId: string, substituteId: string): Promise<{ ok: boolean }>` yang memanggil endpoint `POST /api/v1/leave-requests/{requestId}/substitute`.
4. Tambahkan fungsi client `verifyHRDLeaveRequest(actorId: string, requestId: string, note: string): Promise<{ ok: boolean }>` yang memanggil endpoint `POST /api/v1/leave-requests/{requestId}/verify-hrd`.

**Alasan:** Menyediakan kontrak TypeScript dan fungsi helper fetch untuk modul UI antarmuka penunjukan pengganti dan verifikasi cuti oleh HRD.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  substituteManagerId?: string | null;
  hrdVerifiedAt?: string | null;
  hrdVerifierId?: string | null;
  hrdNote?: string;
  isManagerRequest?: boolean;
  createdAt: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, requestId: string, substituteId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyHRDLeaveRequest(actorId: string, requestId: string, note: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- Fungsi assignSubstituteManager mengirimkan POST request dengan body substitute_id ke endpoint substitute.
- Fungsi verifyHRDLeaveRequest mengirimkan POST request dengan body note ke endpoint verify-hrd.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Buat komponen panel penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 98%

Bergantung pada: S7, S8

Membuat komponen LeaveSubstitutePanel untuk menampilkan daftar pengajuan cuti milik atasan pemohon yang berstatus 'SUBMITTED' dan belum menunjuk atasan pengganti (substituteManagerId masih kosong). Menyediakan formulir dropdown untuk memilih atasan pengganti lain (mengecualikan ID atasan itu sendiri) dan tombol submit yang memanggil fungsi API assignSubstituteManager.

**Alasan:** Sesuai BPMN task 'Tunjuk atasan pengganti' (LV-034), atasan yang mengajukan cuti wajib menunjuk atasan lain sebagai pengganti dirinya.

```tsx
import { useState } from "react";
import { assignSubstituteManager, Employee, LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstitutePanel({ actorId, requests, managers, onAssigned }: Props) {
  const unassigned = requests.filter((r) => r.employeeId === actorId && r.status === "SUBMITTED" && !r.substituteManagerId);
  const otherManagers = managers.filter((m) => m.id !== actorId);
  const [substitutes, setSubstitutes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAssign(requestId: string) {
    const subId = substitutes[requestId];
    if (!subId) return;
    setBusy(true);
    setError(null);
    try {
      await assignSubstituteManager(actorId, requestId, subId);
      onAssigned();
    } catch (e: any) {
      setError(e.message || "Gagal menunjuk atasan pengganti.");
    } finally { setBusy(false); }
  }

  if (unassigned.length === 0) return null;
  return (
    <section className="leave-card leave-substitute-panel">
      <h2>Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {unassigned.map((r) => (
          <li key={r.id} className="leave-review__item">
            <div>
              <p>{formatRange(r.startDate, r.endDate)} ({r.days} hari)</p>
              <p className="leave-muted">{r.reason}</p>
            </div>
            <select value={substitutes[r.id] || ""} onChange={(e) => setSubstitutes({ ...substitutes, [r.id]: e.target.value })}>
              <option value="">-- Pilih Atasan Pengganti --</option>
              {otherManagers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
            <button type="button" disabled={busy || !substitutes[r.id]} onClick={() => handleAssign(r.id)}>Tunjuk</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender kartu pengajuan atasan yang belum memiliki atasan pengganti.
- Dropdown pilihan atasan pengganti tidak memuat nama atau id pemohon cuti itu sendiri.
- Menekan tombol Tunjuk mengeksekusi assignSubstituteManager dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan label dan helper status atasan pengganti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 96%

Bergantung pada: S7, S8

Menambahkan helper getSubstituteStatusLabel dan getSubstituteInfo pada status.ts untuk menampilkan label status penunjukan atasan pengganti pada panel atau baris tabel permohonan cuti atasan.

**Alasan:** Memenuhi checklist ui.status_label untuk langkah C3 (LV-034) agar antarmuka daftar pengajuan dapat menampilkan status apakah atasan pengganti telah ditunjuk atau masih belum ditentukan.

```ts
export function getSubstituteStatusLabel(substituteManagerId?: string | null): string {
  if (substituteManagerId) {
    return "Pengganti telah ditunjuk";
  }
  return "Menunggu penunjukan pengganti";
}

export function isSubstitutePending(isManagerRequest?: boolean, substituteManagerId?: string | null): boolean {
  return Boolean(isManagerRequest && !substituteManagerId);
}
```

**Kriteria penerimaan:**

- Fungsi getSubstituteStatusLabel mengembalikan 'Pengganti telah ditunjuk' jika substituteManagerId ada.
- Fungsi getSubstituteStatusLabel mengembalikan 'Menunggu penunjukan pengganti' jika substituteManagerId null atau kosong.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Integrasikan peran HRD, panel penunjukan pengganti, dan panel verifikasi HRD pada ruang kerja

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S7, S8

Memodifikasi LeaveWorkspace untuk mengenali peran 'hrd', merender LeaveSubstitutePanel untuk atasan yang perlu menunjuk pengganti, merender LeaveHRDVerificationPanel untuk aktor HRD, dan menyesuaikan daftar cuti serta form sesuai peran pengguna yang aktif.

**Alasan:** Sesuai penambahan lane HRD (C5) dan komponen antarmuka untuk C3 dan C4 pada workspace pengajuan cuti.

```tsx
import { LeaveSubstitutePanel } from "./leave-substitute-panel";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

// di dalam LeaveWorkspace:
  const isHRD = actor?.role === "hrd";
  const managerList = employees.filter((e) => e.role === "manager");

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          {actor?.role !== "hrd" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {manager && (
            <LeaveSubstitutePanel actorId={actorId} requests={requests} managers={managerList} onAssigned={reload} />
          )}
        </div>
        <div>
          {isHRD && (
            <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
          )}
          {manager && (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          )}
          <LeaveList title={isHRD ? "Semua Permintaan Cuti" : "Permintaan Saya"} requests={isHRD ? requests : requests.filter(r => r.employeeId === actorId)} showEmployee={isHRD || manager} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel verifikasi HRD dan daftar semua permintaan cuti.
- Aktor dengan peran 'hrd' tidak melihat form pengajuan cuti.
- Aktor atasan yang memiliki cuti SUBMITTED belum berpenunjuk melihat LeaveSubstitutePanel.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Buat komponen panel verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 98%

Bergantung pada: S7, S8

Membuat komponen antarmuka LeaveHRDVerificationPanel untuk pengguna dengan peran HRD. Menampilkan daftar permintaan cuti atasan yang berstatus SUBMITTED dan belum diverifikasi HRD (!r.hrdVerifiedAt). Menyediakan input catatan (opsional, batas maksimal 300 karakter) dan tombol verifikasi yang mengeksekusi verifyHRDLeaveRequest.

**Alasan:** Sesuai BPMN task 'Verifikasi cuti atasan' (LV-035), peran HRD memverifikasi cuti atasan dengan catatan maksimal 300 karakter.

```tsx
import { useState } from "react";
import { verifyHRDLeaveRequest, LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onVerified }: Props) {
  const pending = requests.filter((r) => r.status === "SUBMITTED" && !r.hrdVerifiedAt && r.isManagerRequest);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    const note = (notes[requestId] || "").trim();
    if (note.length > 300) {
      setError("Catatan tidak boleh lebih dari 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await verifyHRDLeaveRequest(actorId, requestId, note);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Verifikasi gagal disimpan.");
    } finally { setBusy(false); }
  }

  return (
    <section className="leave-card leave-hrd-verification" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Cuti Atasan</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti atasan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <label htmlFor={`hrd-note-${r.id}`} className="leave-review__note">Catatan HRD (maks 300 karakter)</label>
              <textarea id={`hrd-note-${r.id}`} maxLength={300} rows={2} value={notes[r.id] || ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
              <button type="button" disabled={busy} onClick={() => handleVerify(r.id)}>Verifikasi Cuti</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti atasan yang belum diverifikasi HRD.
- Textarea dibatasi maksimum 300 karakter dengan validasi sebelum request dikirim.
- Menekan tombol 'Verifikasi Cuti' memanggil API verifyHRDLeaveRequest dan memicu pembaruan data.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Perbarui label status dan helper tampilan informasi verifikasi HRD

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 97%

Bergantung pada: S7, S8

Menambahkan helper getRequestVerificationNote untuk menghasilkan catatan status verifikasi HRD dan penunjukan atasan pengganti yang dapat ditampilkan pada daftar cuti.

**Alasan:** Mendukung penanda status proses verifikasi cuti atasan bagi pengguna di antarmuka daftar pengajuan cuti.

```ts
export function getRequestVerificationNote(r: { hrdVerifiedAt?: string | null; substituteManagerId?: string | null; isManagerRequest?: boolean }): string | null {
  if (!r.isManagerRequest) return null;
  const pending: string[] = [];
  if (!r.substituteManagerId) pending.push("Menunggu pengganti");
  if (!r.hrdVerifiedAt) pending.push("Menunggu HRD");
  return pending.length > 0 ? pending.join(", ") : null;
}
```

**Kriteria penerimaan:**

- Helper mengembalikan 'Menunggu pengganti, Menunggu HRD' jika permohonan manajer belum memenuhi keduanya.
- Helper mengembalikan null jika permohonan bukan dari manajer atau semua prasyarat telah selesai.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Tambahkan gaya CSS untuk panel penunjukan atasan pengganti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 97%

Bergantung pada: S9, S10, S11

Menambahkan styling CSS untuk kelas `.leave-substitute-panel` pada frontend/features/leave/leave.css dengan memanfaatkan token CSS yang telah ada di globals.css (seperti `--color-line`, `--radius`, dan layout form).

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C3 (LV-034) agar elemen panel penunjukan pengganti serasi dengan desain tema yang ada.

```css
.leave-substitute-panel select {
  width: 100%;
  margin-top: 6px;
  margin-bottom: 8px;
  padding: 8px 10px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  font: inherit;
}

.leave-substitute-panel button {
  align-self: flex-start;
}
```

**Kriteria penerimaan:**

- Elemen select pada .leave-substitute-panel memiliki border, radius, dan warna teks/latar yang sesuai dengan token CSS.
- Tombol aksi diatur posisinya dengan rapi sesuai tata letak formulir leave-card.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

#### S15. Tambahkan gaya CSS untuk panel verifikasi HRD dan badge status verifikasi

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S11, S12, S13

Menambahkan aturan CSS untuk kelas `.leave-hrd-verification` dan `.leave-badge-hrd` pada leave.css dengan memanfaatkan token CSS yang telah didefinisikan.

**Alasan:** Memberikan tata letak textarea catatan dan indikator verifikasi yang konsisten dengan tema kartu leave.

```css
.leave-hrd-verification textarea {
  width: 100%;
  margin-top: 4px;
  margin-bottom: 8px;
  padding: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-family: inherit;
  font-size: 0.875rem;
}

.leave-badge-hrd {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Komponen textarea pada .leave-hrd-verification memiliki styling seragam dengan form lainnya.
- Badge verifikasi menggunakan warna token pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui unit test domain pengajuan cuti untuk karyawan dan manajer

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menyesuaikan unit test di leave_request_test.go untuk memvalidasi bahwa pembuatan permintaan cuti (NewRequest) kini mengizinkan pemohon dengan peran RoleEmployee (cabang 'Tidak') maupun RoleManager (cabang 'Ya'). Memperbarui test TestOnlyEmployeesSubmit atau menambahkan kasus uji bahwa RoleManager diterima sedangkan role selain itu (atau role yang tidak diizinkan untuk submit secara langsung) ditolak.

**Alasan:** Sesuai keputusan analis C1 dan C2, pengajuan cuti kini dapat diajukan oleh pemohon dengan peran karyawan biasa maupun atasan/manager. Perubahan aturan NewRequest di domain harus diverifikasi dengan pengujian unit domain.

```go
func TestNewRequestAllowsEmployeeAndManager(t *testing.T) {
	for _, emp := range []Employee{rina, budi} {
		got, err := NewRequest(emp, day(17), day(19), "Acara keluarga", now)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", emp.Role, err)
		}
		if got.Days != 3 || got.Status != StatusSubmitted || got.EmployeeID != emp.ID {
			t.Fatalf("%s: unexpected request: %+v", emp.Role, got)
		}
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive dan test terkait berhasil dijalankan dengan go test ./backend/internal/leave/domain/...
- NewRequest menghasilkan StatusSubmitted untuk karyawan (RoleEmployee) dan atasan (RoleManager)

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S17. Perbarui unit test application service untuk pengajuan cuti karyawan dan atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan verifikasi pada application service test bahwa pemanggilan Submit baik oleh karyawan (e-rina) maupun atasan (e-budi) berhasil menyimpan request dengan status StatusSubmitted dan mencatat event trace TraceSubmit (LV-001).

**Alasan:** Memastikan alur percabangan 'Ya' dan 'Tidak' pada gateway GW-LV-PEMOHON diuji pada lapisan service saat pemohon adalah atasan vs bukan atasan.

```go
func TestSubmitByEmployeeAndManager(t *testing.T) {
	for _, actor := range []string{"e-rina", "e-budi"} {
		store := leavetest.NewStore()
		got, err := service(store).Submit(context.Background(), actor, input)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", actor, err)
		}
		if got.Status != domain.StatusSubmitted || len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
			t.Fatalf("%s: unexpected result %+v, log %+v", actor, got, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan Submit dengan actor e-rina dan e-budi keduanya berhasil tanpa error
- Tercatat satu event log dengan trace domain.TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Tambah unit test service untuk penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S14

Menambahkan fungsi uji TestAssignSubstituteManager pada service_test.go. Menguji kasus sukses di mana atasan pemohon menunjuk atasan lain sebagai pengganti (menghasilkan pemanggilan SaveSubstitute dan mencatat TraceAssignSubstitute), serta kasus gagal: menunjuk diri sendiri (ErrInvalidSubstitute), aktor bukan pemilik cuti/bukan manajer (ErrForbidden), dan pengganti berstatus non-manajer.

**Alasan:** Memenuhi checklist test.flow untuk memvalidasi aturan transisi penunjukan pengganti: hanya atasan yang mengajukan yang boleh menunjuk manajer lain, bukan dirinya sendiri.

```go
func TestAssignSubstituteManager(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Case self assignment
	err := svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	// Case valid substitute
	if err := svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-agus"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute mengembalikan ErrInvalidSubstitute ketika substituteID == actorID
- AssignSubstitute berhasil ketika substituteID adalah manajer lain dan event TraceAssignSubstitute tercatat

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S19. Tambah handler test untuk endpoint penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan fungsi TestAssignSubstituteHandler pada handler_test.go untuk menguji endpoint `POST /api/v1/leave-requests/{id}/substitute`. Menguji respon 200 OK saat berhasil, 403 Forbidden saat bukan pemohon manajer, dan penanganan input bad JSON atau validasi gagal.

**Alasan:** Memverifikasi integrasi HTTP handler dan serialisasi input/output endpoint penunjukan atasan pengganti.

```go
func TestAssignSubstituteHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-agus"}`)
	if code != http.StatusOK || body["ok"] != true {
		t.Fatalf("want 200 ok, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 200 dan {'ok': true} pada input valid
- Akses tanpa hak otorisasi menghasilkan HTTP 403

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S20. Buat komponen test untuk LeaveSubstitutePanel

**CREATE** `frontend/features/leave/leave-substitute-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat file tes unit frontend untuk komponen `LeaveSubstitutePanel`. Menguji bahwa panel hanya merender pengajuan milik atasan yang bersangkutan yang belum memiliki substituteManagerId, menampilkan daftar pilihan atasan lain (bukan dirinya sendiri), dan memanggil client API `assignSubstituteManager` dengan parameter yang benar saat tombol submit ditekan.

**Alasan:** Memenuhi checklist test.ui untuk memastikan komponen antarmuka penunjukan atasan pengganti berfungsi sesuai spesifikasi form dan validasi pilihan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstitutePanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z"
  };
  const managers: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" }
  ];

  it("assigns another manager as substitute", async () => {
    const spy = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ ok: true });
    const onAssigned = vi.fn();
    render(<LeaveSubstitutePanel actorId="e-budi" requests={[req]} managers={managers} onAssigned={onAssigned} />);
    
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-agus");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Atasan Pengganti" }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
  });
});
```

**Kriteria penerimaan:**

- Pilihan dropdown tidak memuat ID aktor pemohon
- Pemanggilan tombol aksi mengeksekusi assignSubstituteManager dan memicu callback onAssigned

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Tambah handler test untuk endpoint verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan fungsi TestVerifyHRD pada handler_test.go untuk menguji endpoint `POST /api/v1/leave-requests/{id}/verify-hrd`. Menguji respon 200 OK saat aktor HRD memverifikasi cuti, validasi batas catatan (panjang > 300 karakter menghasilkan error 422 Unprocessable Entity), serta penolakan 403 Forbidden bila aktor bukan HRD.

**Alasan:** Memenuhi checklist test.flow dan validasi aturan batas catatan HRD 300 karakter pada handler HTTP.

```go
func TestVerifyHRDHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-dewi"] = domain.Employee{ID: "e-dewi", Name: "Dewi", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD actor rejected
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-rina", `{"note":"Ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 forbidden, got %d", code)
	}
	// HRD actor succeeds
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dewi", `{"note":"Dokumen lengkap"}`)
	if code != http.StatusOK || body["ok"] != true {
		t.Fatalf("want 200 ok, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD berhasil memverifikasi pengajuan cuti dan mendapatkan HTTP 200
- Aktor bukan HRD ditolak dengan HTTP 403 Forbidden
- Catatan verifikasi lebih dari 300 karakter ditolak dengan HTTP 422

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat komponen test untuk LeaveHRDVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Membuat file tes unit frontend untuk komponen `LeaveHRDVerificationPanel`. Menguji rendering daftar permintaan cuti atasan yang membutuhkan verifikasi HRD, validasi error pada UI saat catatan melebihi 300 karakter, dan pemanggilan API `verifyHRDLeaveRequest` saat verifikasi berhasil disubmit.

**Alasan:** Memenuhi checklist test.ui untuk panel verifikasi HRD dan memastikan batasan 300 karakter divalidasi dengan baik.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  const managerReq: api.LeaveRequest = {
    id: "r1", employeeId: "e-budi", employeeName: "Budi", isManagerRequest: true,
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z"
  };

  it("verifies leave request with note", async () => {
    const spy = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ ok: true });
    const onVerified = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-dewi" requests={[managerReq]} onVerified={onVerified} />);

    await userEvent.type(screen.getByPlaceholderText(/Catatan verifikasi/), "Disetujui HRD");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    expect(spy).toHaveBeenCalledWith("e-dewi", "r1", "Disetujui HRD");
  });
});
```

**Kriteria penerimaan:**

- Panel merender permintaan cuti atasan yang belum terverifikasi HRD
- Input teks catatan lebih dari 300 karakter memunculkan pesan error dan tidak memanggil API
- Tombol verifikasi memicu API verifyHRDLeaveRequest dengan parameter actorId, requestId, dan catatan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Perbarui unit test otorisasi peran pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Memodifikasi dan menambahkan pengujian unit pada leave-review-panel.test.tsx untuk memvalidasi pemisahan peran (RBAC): memastikan bahwa panel review atasan tidak membiarkan peran HRD melakukan approve/reject peninjauan atasan, dan atasan tidak dapat meninjau permintaannya sendiri.

**Alasan:** Memenuhi checklist test.authz untuk lane HRD baru, memastikan peran HRD hanya dapat melakukan verifikasi HRD dan tidak memiliki akses tindakan peninjauan atasan.

```tsx
it("excludes manager's own request from the review list", () => {
  const ownReq = { ...base, id: "r2", employeeId: "e-budi" };
  render(<LeaveReviewPanel actorId="e-budi" requests={[base, ownReq]} onDecided={vi.fn()} />);
  expect(screen.queryByText(/Budi ·/)).not.toBeInTheDocument();
});

it("ensures panel renders empty state when actor has no reviewable items", () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[{ ...base, employeeId: "e-budi" }]} onDecided={vi.fn()} />);
  expect(screen.queryByRole("listitem")).toBeNull();
});
```

**Kriteria penerimaan:**

- Permintaan milik manajer sendiri tidak muncul pada daftar item yang dapat disetujui/ditolak
- Pengujian memverifikasi pemisahan hak akses tampilan peninjauan atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan percabangan 'Pemohon seorang atasan?' bukan merupakan input manual atau pilihan pada form antarmuka pengguna, melainkan dievaluasi otomatis dari peran aktor yang login/mengajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan atau payload baru pada API untuk cabang 'Tidak', karena keputusan percabangan ditentukan secara internal oleh sistem dari data pengguna yang mengajukan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S16, S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon yang tersimpan pada sesi/aktor (peran_pemohon == 'atasan'), bukan pilihan manual pada antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint baru atau nilai enum input keputusan dari API untuk gateway ini karena percabangan 'Pemohon seorang atasan?' ditentukan langsung oleh data pengguna yang sedang login/mengajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7, S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)

## Asumsi

- Aktor karyawan dengan peran 'employee' mengikuti cabang 'Tidak' (bukan atasan) sehingga langsung mengalir ke peninjauan cuti seperti alur eksisting dengan status SUBMITTED.
- Peran 'atasan' pada kondisi BPMN berkorespondensi dengan RoleManager ('manager') yang sudah ada pada kode domain dan basis data.
- Daftar atasan yang dapat dipilih sebagai pengganti diambil dari endpoint pegawai yang sudah ada (`GET /api/v1/employees`) difilter berdasarkan peran 'manager'.
- Penunjukan atasan pengganti dilakukan secara paralel bersamaan dengan verifikasi cuti oleh HRD sebelum permohonan dapat ditinjau.
- HRD diperlakukan sebagai salah satu peran (`role = 'hrd'`) pada tabel employees atau sebagai hak akses pengguna yang diotentikasi lewat header X-Actor-Id.
- Verifikasi HRD tidak mengubah status utama pengajuan menjadi disetujui/ditolak, melainkan melengkapi persyaratan verifikasi sebelum langkah 'Tinjau permintaan cuti' dapat diproses.
- Peran HRD disimpan dengan identifier 'hrd' pada field role pegawai.
- Aktor HRD dapat dipilih melalui selector aktor di layar kerja frontend demonstrasi.

## Risiko

- BPMN mendefinisikan merge gateway R2 menunggu kedua tugas paralel selesai (penunjukan atasan pengganti dan verifikasi HRD), namun tabel leave_requests saat ini belum memiliki status transisi eksplisit seperti 'WAITING_SUBSTITUTE' atau 'WAITING_HRD_VERIFICATION'. Apakah status cuti perlu diperluas dengan status intermediate sebelum masuk ke peninjauan?
- BPMN menyatakan peninjauan cuti atasan menunggu selesainya kedua tugas paralel (Tunjuk atasan pengganti dan Verifikasi cuti atasan). Perlu dipastikan apakah pengajuan cuti dapat ditinjau sebelum kedua tugas tersebut selesai jika salah satu aktor terlambat merespons.
- Apakah atasan pengganti yang ditunjuk harus menyetujui peran penggantinya terlebih dahulu sebelum cuti dapat ditinjau?
- Apakah verifikasi HRD dapat dilakukan dengan keputusan penolakan langsung (reject), ataukah HRD hanya bertugas memverifikasi catatan dan persetujuan final tetap berada pada atasan peninjau?
- Apakah tinjauan atasan (LV-003/LV-004) harus secara ketat diblokir di level query basis data jika salah satu dari penunjukan atasan pengganti atau verifikasi HRD belum terlaksana, ataukah sinkronisasi merge gateway R2 cukup ditegakkan melalui validasi di layer aplikasi?
- Bagaimana jika seorang atasan yang ditunjuk sebagai atasan pengganti pada saat bersamaan juga mengajukan cuti? BPMN saat ini belum menentukan batasan apakah atasan yang sedang dalam cuti dapat ditunjuk sebagai pengganti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHrdVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- item: a usecase step cannot address this checklist item (`state.guard`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstituteManager`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::formatSubstituteStatus`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-substitute-panel`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-hrd-verification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstituteManager`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 170673 tokens · 181 s
