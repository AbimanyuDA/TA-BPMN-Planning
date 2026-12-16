# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:05 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti baru khusus untuk atasan (role manager) yang melibatkan blok percabangan paralel: penunjukan atasan pengganti dan verifikasi cuti oleh HRD sebelum permintaan dapat ditinjau. Rencana mencakup penambahan migrasi skema basis data, penyesuaian domain dan application service, penambahan endpoint API delegate dan verify-hrd, serta implementasi UI baru dan pengujian di seluruh lapisan.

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

- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti harus dilakukan sebelum permintaan cuti dapat diproses oleh verifikator HRD, atau keduanya benar-benar independen hingga merge gateway?
- **Perlu dikonfirmasi**: Apakah verifikasi cuti atasan oleh HRD dapat menghasilkan penolakan langsung (rejection) atau hanya bertindak sebagai verifikasi persetujuan/pemberian catatan sebelum dilanjutkan ke peninjauan cuti?
- **Perlu dikonfirmasi**: Bagaimana koordinasi status bersama antara 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' sebelum permintaan cuti berpindah ke status siap ditinjau di LV-002?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4 | - | S14, S15 |
| Tunjuk atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S13 | S14, S15, S16, S17, S18 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S15, S16, S17, S19, S20 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S12, S13 | S15, S16, S17, S19, S21 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S10, S12 | S16, S17, S18, S19, S21 |

## Langkah per lapisan

### Database

#### S1. Migrasikan skema basis data untuk alur cuti atasan, role HRD, dan status sinkronisasi paralel

**CREATE** `backend/migrations/000003_manager_leave_flow.up.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Buat migrasi skrip up baru (000003_manager_leave_flow.up.sql) untuk memperbarui constraint dan skema tabel employees serta leave_requests: 1. Ubah CHECK constraint role pada tabel employees agar mencakup nilai 'hrd'. 2. Tambahkan akun seed demo untuk role 'hrd'. 3. Tambahkan kolom replacement_manager_id (FK ke employees), hrd_id (FK ke employees), hrd_note (VARCHAR(300)), dan hrd_verified_at (TIMESTAMPTZ) pada tabel leave_requests. 4. Perbarui CHECK constraint status pada leave_requests dengan status baru: 'SUBMITTED_MANAGER' (saat atasan mengajukan dan masuk blok paralel) dan 'READY_FOR_REVIEW' (saat kedua cabang paralel telah selesai disinkronkan sebelum 'Tinjau permintaan cuti'). 5. Tambahkan constraint pengecekan bahwa replacement_manager_id tidak boleh sama dengan employee_id.

**Alasan:** Sesuai perubahan C2, C3, C4, C5, dan C6 serta aturan migrasi proyek (migrasi baru melanjutkan 000002), penambahan role HRD, kolom pengganti atasan dan verifikasi HRD beserta status penunggu sinkronisasi paralel memerlukan pembaruan skema DDL yang diwadahi dalam satu migrasi terstruktur.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd');

ALTER TABLE leave_requests
    ADD COLUMN replacement_manager_id TEXT REFERENCES employees(id),
    ADD COLUMN hrd_id TEXT REFERENCES employees(id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_verified_at TIMESTAMPTZ;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'SUBMITTED_MANAGER', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD CONSTRAINT chk_replacement_not_self
    CHECK (replacement_manager_id IS NULL OR replacement_manager_id <> employee_id);

ALTER TABLE leave_requests ADD CONSTRAINT chk_hrd_note_length
    CHECK (char_length(hrd_note) <= 300);
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' valid untuk disimpan di tabel employees.
- Kolom replacement_manager_id, hrd_id, hrd_note, dan hrd_verified_at tersedia pada tabel leave_requests.
- Constraint status menerima 'SUBMITTED_MANAGER' dan 'READY_FOR_REVIEW'.
- Constraint chk_replacement_not_self menolak nilai replacement_manager_id yang identik dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk perubahan skema cuti atasan dan role HRD

**CREATE** `backend/migrations/000003_manager_leave_flow.down.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menyediakan skrip rollback (down migration) yang menghapus kolom baru, mengembalikan CHECK constraint status dan role ke versi sebelumnya (hanya employee dan manager), serta menghapus user demo HRD.

**Alasan:** Setiap file migrasi up memerlukan pasangan down migration agar skema basis data dapat dikembalikan secara bersih saat pengujian atau rollback.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS chk_hrd_note_length;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS chk_replacement_not_self;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_manager_id,
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_at;

DELETE FROM employees WHERE id = 'e-hrd';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi kembali ke kondisi skema migrasi 000002.
- Kolom dan constraint baru pada leave_requests berhasil dibersihkan.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store Postgres dengan method penunjukan pengganti, verifikasi HRD, dan evaluasi sinkronisasi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Tambahkan method persistensi pada struct Store: 1. AssignReplacement(ctx, reqID, actorID, replacementID, trace): Mengupdate replacement_manager_id pada record leave_requests yang berstatus 'SUBMITTED_MANAGER' jika actorID adalah pemohon dan replacementID != actorID. Jika verifikasi HRD (hrd_verified_at IS NOT NULL) sudah ada, transisikan status menjadi 'READY_FOR_REVIEW'; jika belum, pertahankan 'SUBMITTED_MANAGER'. Simpan audit event ke leave_events. 2. VerifyHRD(ctx, reqID, hrdID, note, trace): Mengupdate hrd_id, hrd_note, hrd_verified_at pada record leave_requests yang berstatus 'SUBMITTED_MANAGER'. Jika replacement_manager_id sudah terisi (NOT NULL), transisikan status ke 'READY_FOR_REVIEW'; jika belum, pertahankan 'SUBMITTED_MANAGER'. Simpan audit event ke leave_events. 3. Sesuaikan query SaveDecision agar memperbolehkan status 'SUBMITTED' (karyawan biasa) atau 'READY_FOR_REVIEW' (atasan yang telah menyelesaikan blok paralel).

**Alasan:** Sesuai alur XOR-AND stack (C3, C4, C5), kedua cabang paralel 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' dieksekusi secara independen dan mencatat data masing-masing. Ketika cabang terakhir selesai, status dokumen berubah menjadi 'READY_FOR_REVIEW' agar siap ditinjau pada 'Tinjau permintaan cuti'.

```go
func (s Store) AssignReplacement(ctx context.Context, id, actorID, replacementID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var newStatus string
		err := tx.QueryRow(ctx, `
			UPDATE leave_requests
			SET replacement_manager_id = $2,
			    status = CASE WHEN hrd_verified_at IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END
			WHERE id::text = $1 AND employee_id = $3 AND status = 'SUBMITTED_MANAGER'
			RETURNING status`, id, replacementID, actorID).Scan(&newStatus)
		if errors.Is(err, pgx.ErrNoRows) { return domain.ErrConflict }
		if err != nil { return fmt.Errorf("assign replacement: %w", err) }
		return event(ctx, tx, id, actorID, trace, newStatus, nil)
	})
}

func (s Store) VerifyHRD(ctx context.Context, id, hrdID, note, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var newStatus string
		err := tx.QueryRow(ctx, `
			UPDATE leave_requests
			SET hrd_id = $2, hrd_note = $3, hrd_verified_at = $4,
			    status = CASE WHEN replacement_manager_id IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END
			WHERE id::text = $1 AND status = 'SUBMITTED_MANAGER'
			RETURNING status`, id, hrdID, note, verifiedAt).Scan(&newStatus)
		if errors.Is(err, pgx.ErrNoRows) { return domain.ErrConflict }
		if err != nil { return fmt.Errorf("verify hrd: %w", err) }
		return event(ctx, tx, id, hrdID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- AssignReplacement menolak eksekusi (ErrConflict) jika pemohon mencoba menunjuk dirinya sendiri atau jika status bukan SUBMITTED_MANAGER.
- VerifyHRD menyimpan catatan hingga 300 karakter dan mencatat verifikasi HRD.
- Ketika kedua tugas (AssignReplacement dan VerifyHRD) selesai, status record otomatis berpindah menjadi READY_FOR_REVIEW.
- Event audit baru berhasil dicatat pada leave_events untuk setiap langkah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request dengan tipe Role HRD, Status SUBMITTED_MANAGER dan READY_FOR_REVIEW, serta konstanta Trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui model domain: 1. Tambahkan RoleHRD = "hrd" pada enum Role. 2. Tambahkan StatusSubmittedManager = "SUBMITTED_MANAGER" dan StatusReadyForReview = "READY_FOR_REVIEW" pada enum Status. 3. Tambahkan konstanta trace elemen BPMN untuk TraceDelegate = "LV-005" dan TraceVerifyHRD = "LV-006" (serta error domain terkait seperti ErrSelfReplacement, ErrHRDNoteTooLong). 4. Perbarui struct LeaveRequest agar memuat ReplacementManagerID (*string), HRDID (*string), HRDNote (string), dan HRDVerifiedAt (*time.Time). 5. Perbarui fungsi NewRequest: izinkan pemohon berstatus RoleEmployee atau RoleManager; jika pemohon adalah RoleManager, status awal request adalah StatusSubmittedManager; jika RoleEmployee, status adalah StatusSubmitted.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C3, pengajuan cuti kini dapat dilakukan oleh atasan (RoleManager). Jika pemohon adalah atasan, request masuk status paralel SUBMITTED_MANAGER. Role HRD juga diperlukan untuk lane baru (C6).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusSubmittedManager Status = "SUBMITTED_MANAGER"
	StatusReadyForReview   Status = "READY_FOR_REVIEW"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const (
	TraceSubmit    = "LV-001"
	TraceDelegate  = "LV-005"
	TraceVerifyHRD = "LV-006"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
)

var (
	ErrSelfReplacement = errors.New("replacement manager cannot be self")
	ErrHRDNoteTooLong  = errors.New("hrd note exceeds 300 characters")
)
```

**Kriteria penerimaan:**

- NewRequest berhasil dibuat saat employee.Role adalah RoleEmployee (status SUBMITTED) maupun RoleManager (status SUBMITTED_MANAGER).
- NewRequest mengembalikan ErrForbidden jika employee.Role adalah RoleHRD atau peran lain yang tidak diizinkan.
- Struct LeaveRequest memuat field replacement_manager_id, hrd_id, hrd_note, dan hrd_verified_at.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan method AssignDelegate dan VerifyHRD serta perbarui Review pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3

1. Perbarui interface Store di application/service.go agar memuat AssignReplacement(ctx, reqID, actorID, replacementID, trace string) error dan VerifyHRD(ctx, reqID, hrdID, note, trace string, verifiedAt time.Time) error. 2. Implementasikan method AssignDelegate(ctx context.Context, actorID, requestID, replacementID string) error: validasi actor adalah manager pemohon, replacementID != actorID, dan panggil Store.AssignReplacement. 3. Implementasikan method VerifyHRD(ctx context.Context, actorID, requestID, note string) error: pastikan actor ber-role RoleHRD, validasi panjang note <= 300 karakter, dan panggil Store.VerifyHRD. 4. Perbarui method Review: cegah review jika status bukan SUBMITTED atau READY_FOR_REVIEW (menolak proses jika blok paralel atasan belum selesai).

**Alasan:** Menerapkan logika alur usecase untuk kedua cabang blok paralel (C3, C4, C5) dan penjagaan sebelum 'Tinjau permintaan cuti' agar menunggu status READY_FOR_REVIEW jika pemohon adalah atasan.

```go
func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, replacementID string) error {
	if actorID == replacementID {
		return domain.ErrSelfReplacement
	}
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	return s.Store.AssignReplacement(ctx, requestID, actorID, replacementID, domain.TraceDelegate)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if hr.Role != domain.RoleHRD { return domain.ErrForbidden }
	if len([]rune(note)) > 300 { return domain.ErrHRDNoteTooLong }
	return s.Store.VerifyHRD(ctx, requestID, actorID, strings.TrimSpace(note), domain.TraceVerifyHRD, s.Now())
}
```

**Kriteria penerimaan:**

- AssignDelegate menolak jika actorID == replacementID dengan ErrSelfReplacement.
- AssignDelegate menolak jika actor bukan RoleManager.
- VerifyHRD menolak jika actor bukan RoleHRD dengan ErrForbidden.
- VerifyHRD menolak note dengan panjang > 300 karakter dengan ErrHRDNoteTooLong.
- Review menolak permintaan jika status pengajuan cuti masih SUBMITTED_MANAGER.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Tambahkan endpoint HTTP penunjukan atasan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S4, S5

1. Daftarkan dua rute baru pada Handler.Register: `POST /api/v1/leave-requests/{id}/delegate` dan `POST /api/v1/leave-requests/{id}/verify-hrd`. 2. Buat struct delegateInput { ReplacementID string `json:"replacement_id"` } dan struct verifyHRDInput { Note string `json:"note"` }. 3. Implementasikan handler method delegate(w, r) yang membaca PathValue("id"), mendecode delegateInput, memanggil Service.AssignDelegate, dan membalas StatusOK. 4. Implementasikan handler method verifyHRD(w, r) yang membaca PathValue("id"), mendecode verifyHRDInput, memanggil Service.VerifyHRD, dan membalas StatusOK. 5. Tangani mapping error domain baru (ErrSelfReplacement -> 400 Bad Request, ErrHRDNoteTooLong -> 400 Bad Request, ErrForbidden -> 403 Forbidden, ErrConflict -> 409 Conflict) pada fungsi fail.

**Alasan:** Menyediakan API HTTP untuk menyelesaikan tugas 'Tunjuk atasan pengganti' (C4) dan 'Verifikasi cuti atasan' (C5) sesuai kontrak rest API proyek.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type delegateInput struct { ReplacementID string `json:"replacement_id"` }
type verifyHRDInput struct { Note string `json:"note"` }

func (h Handler) delegate(w http.ResponseWriter, r *http.Request) {
	var in delegateInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.ReplacementID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/delegate mengembalikan HTTP 200 saat berhasil.
- POST /api/v1/leave-requests/{id}/delegate mengembalikan HTTP 400 jika replacement_id sama dengan actor.
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan HTTP 200 saat HRD mengirim verifikasi valid.
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan HTTP 403 jika aktor bukan HRD.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui model frontend Role/LeaveRequest dan tambahkan fungsi API client assignDelegate serta verifyHRDLeaveRequest

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S4, S5

1. Perbarui tipe `Role` dengan menambahkan 'hrd' (`export type Role = "employee" | "manager" | "hrd";`). 2. Perbarui tipe `LeaveStatus` dengan menambahkan 'SUBMITTED_MANAGER' dan 'READY_FOR_REVIEW'. 3. Tambahkan properti opsional replacement_manager_id, hrd_id, hrd_note, dan hrd_verified_at pada interface `LeaveRequest`. 4. Tambahkan fungsi client `assignDelegate(actorId: string, id: string, replacementId: string): Promise<void>`. 5. Tambahkan fungsi client `verifyHRDLeaveRequest(actorId: string, id: string, note: string): Promise<void>`.

**Alasan:** Menyediakan fungsi client HTTP untuk layar frontend dalam berinteraksi dengan langkah-langkah baru dan memperluas tipe model identitas/status agar mengenali peran HRD dan status sinkronisasi paralel.

```tsx
export type Role = "employee" | "manager" | "hrd";

export type LeaveStatus = "SUBMITTED" | "SUBMITTED_MANAGER" | "READY_FOR_REVIEW" | "APPROVED" | "REJECTED";

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  replacement_manager_id?: string | null;
  hrd_id?: string | null;
  hrd_note?: string;
  hrd_verified_at?: string | null;
  created_at: string;
}

/** LV-005 Tunjuk atasan pengganti */
export function assignDelegate(actorId: string, id: string, replacementId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ replacement_id: replacementId }),
  });
}

/** LV-006 Verifikasi cuti atasan oleh HRD */
export function verifyHRDLeaveRequest(actorId: string, id: string, note: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd', 'employee', dan 'manager'.
- assignDelegate mengirimkan POST request ke `/leave-requests/${id}/delegate` dengan payload replacement_id.
- verifyHRDLeaveRequest mengirimkan POST request ke `/leave-requests/${id}/verify-hrd` dengan payload note.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan label status SUBMITTED_MANAGER dan READY_FOR_REVIEW pada pemetaan status cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S6, S7

Perbarui pemetaan `STATUS_LABEL` di `frontend/features/leave/status.ts` agar mencakup status baru dari backend dan alur BPMN: 'SUBMITTED_MANAGER' ('Menunggu Verifikasi & Pengganti') dan 'READY_FOR_REVIEW' ('Menunggu Persetujuan').

**Alasan:** Sesuai perubahan C3, C4, dan C5, cuti atasan memasuki status paralel SUBMITTED_MANAGER sebelum berganti menjadi READY_FOR_REVIEW saat kedua cabang selesai. Label status ini dibutuhkan oleh LeaveList dan komponen UI lainnya.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  SUBMITTED_MANAGER: "Menunggu Verifikasi & Pengganti",
  READY_FOR_REVIEW: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memetakan SUBMITTED_MANAGER ke 'Menunggu Verifikasi & Pengganti'
- STATUS_LABEL memetakan READY_FOR_REVIEW ke 'Menunggu Persetujuan'
- Tidak terjadi TypeScript error saat mengakses STATUS_LABEL dengan tipe LeaveStatus baru

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Tampilkan progres cabang paralel dan detail atasan pengganti pada tabel cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S6, S7

Perbarui komponen `LeaveList` di `frontend/features/leave/leave-list.tsx`: 1. Tambahkan kolom tabel atau rincian progres status paralel ('Pengganti: Sudah/Belum' dan 'HRD: Sudah/Belum') ketika cuti berstatus 'SUBMITTED_MANAGER' atau 'READY_FOR_REVIEW'. 2. Tampilkan informasi ID/nama atasan pengganti jika telah ditunjuk (`replacement_manager_id`) dan catatan HRD (`hrd_note`).

**Alasan:** Sesuai C3 (ui.progress) dan C4 (ui.status_label), pengguna perlu melihat cabang paralel mana yang sudah selesai atau masih terbuka serta atasan pengganti yang ditunjuk.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employee_name}</td>}
                      <td>{formatRange(r.start_date, r.end_date)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                          {STATUS_LABEL[r.status]}
                        </span>
                        {r.status === "SUBMITTED_MANAGER" && (
                          <div className="leave-progress-tags">
                            <small>Pengganti: {r.replacement_manager_id ? "✓" : "✕"}</small>
                            <br />
                            <small>HRD: {r.hrd_verified_at ? "✓" : "✕"}</small>
                          </div>
                        )}
                      </td>
                      <td className="leave-muted">
                        {r.review_note || r.hrd_note || "—"}
                        {r.replacement_manager_id && (
                          <div><small>Pengganti: {r.replacement_manager_id}</small></div>
                        )}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Kolom status menampilkan tag/indikator checklist cabang pengganti dan verifikasi HRD pada status SUBMITTED_MANAGER
- Kolom catatan menampilkan catatan HRD atau review_note serta atasan pengganti jika ada
- Format data sesuai properti LeaveRequest (snake_case dari API)

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui LeaveWorkspace untuk navigasi HRD, form penunjukan pengganti, panel verifikasi, dan panel review

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` di `frontend/features/leave/leave-workspace.tsx`: 1. Tambahkan pengecekan role `hrd` (`const isHrd = actor?.role === 'hrd';`). 2. Tampilkan komponen `LeaveVerifyPanel` jika pengguna yang aktif adalah HRD. 3. Tampilkan komponen `LeaveDelegateForm` jika pengguna yang aktif adalah manajer. 4. Sesuaikan `LeaveReviewPanel` agar memfilter permintaan berstatus 'READY_FOR_REVIEW' (selain 'SUBMITTED' bagi karyawan biasa) dan mencegah atasan meninjau cutinya sendiri (`r.employee_id !== actorId`).

**Alasan:** Sesuai keputusan lane HRD (C6), penunjukan atasan pengganti (C4), pemantauan progres (C3), dan verifikasi cuti atasan (C5) pada workspace utama.

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const manager = actor?.role === "manager";
      const hrd = actor?.role === "hrd";

      return (
        <main className="leave-page">
          {/* ... Header & Actor selector ... */}
          <div className="leave-grid">
            <div className="leave-grid__sidebar">
              {!hrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
              {manager && (
                <LeaveDelegateForm
                  actorId={actorId}
                  requests={requests}
                  managers={employees.filter((e) => e.role === "manager")}
                  onDelegated={reload}
                />
              )}
            </div>
            <div className="leave-grid__main">
              {hrd && <LeaveVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />}
              {manager && (
                <LeaveReviewPanel
                  actorId={actorId}
                  requests={requests.filter((r) => (r.status === "SUBMITTED" || r.status === "READY_FOR_REVIEW") && r.employee_id !== actorId)}
                  onDecided={reload}
                />
              )}
              <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager || hrd} />
            </div>
          </div>
        </main>
      );
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel verifikasi cuti atasan
- Aktor dengan peran 'manager' melihat formulir penunjukan pengganti untuk permohonan miliknya yang belum memiliki pengganti
- Panel review hanya menampilkan permohonan berstatus 'SUBMITTED' atau 'READY_FOR_REVIEW' yang bukan milik manajer yang sedang login
- Setelah penunjukan pengganti atau verifikasi dilakukan, daftar cuti dimuat ulang secara reaktif

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat komponen formulir penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-delegate-form.tsx` · `LeaveDelegateForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `LeaveDelegateForm` di `frontend/features/leave/leave-delegate-form.tsx`. Formulir ini memungkinkan atasan pemohon cuti yang memiliki permohonan berstatus 'SUBMITTED_MANAGER' tanpa pengganti (`replacement_manager_id` kosong) untuk memilih atasan pengganti dari daftar karyawan ber-role 'manager' selain dirinya sendiri (`actorId !== m.id`). Memanggil fungsi API `assignDelegate` dan callback `onDelegated`.

**Alasan:** Memenuhi task C4 'Tunjuk atasan pengganti' (LV-005) di mana atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignDelegate, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveDelegateFormProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onDelegated: () => void;
}

export function LeaveDelegateForm({ actorId, requests, managers, onDelegated }: LeaveDelegateFormProps) {
  const unassigned = requests.filter(
    (r) => r.employee_id === actorId && r.status === "SUBMITTED_MANAGER" && !r.replacement_manager_id
  );
  const [selectedReq, setSelectedReq] = useState(unassigned[0]?.id ?? "");
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const eligibleManagers = managers.filter((m) => m.id !== actorId && m.role === "manager");

  if (unassigned.length === 0) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!selectedReq || !delegateId) return;
    setBusy(true);
    try {
      await assignDelegate(actorId, selectedReq, delegateId);
      onDelegated();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Permintaan Cuti
        <select value={selectedReq} onChange={(e) => setSelectedReq(e.target.value)} required>
          {unassigned.map((r) => (
            <option key={r.id} value={r.id}>{r.start_date} s/d {r.end_date} ({r.reason})</option>
          ))}
        </select>
      </label>
      <label>
        Atasan Pengganti
        <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} required>
          <option value="">-- Pilih Atasan Pengganti --</option>
          {eligibleManagers.map((m) => (
            <option key={m.id} value={m.id}>{m.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={busy || !delegateId}>Simpan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar pengajuan cuti milik atasan yang masih belum memiliki pengganti
- Pilihan atasan pengganti hanya memuat manajer lain dan mengecualikan akun actorId sendiri
- Memanggil API assignDelegate saat form disubmit dan memicu reload data

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen panel verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-verify-panel.tsx` · `LeaveVerifyPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `LeaveVerifyPanel` di `frontend/features/leave/leave-verify-panel.tsx` untuk lane HRD. Menampilkan permohonan cuti atasan berstatus 'SUBMITTED_MANAGER' yang belum diverifikasi HRD (`hrd_verified_at` bernilai null). Menyediakan input catatan (maksimal 300 karakter) dan tombol verifikasi yang memanggil fungsi API `verifyHRDLeaveRequest`.

**Alasan:** Sesuai spesifikasi C5 dan C6, pengguna berperan HRD melakukan verifikasi cuti atasan dengan catatan opsional maksimal 300 karakter.

```tsx
import { useState } from "react";
import { verifyHRDLeaveRequest, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveVerifyPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveVerifyPanel({ actorId, requests, onVerified }: LeaveVerifyPanelProps) {
  const unverified = requests.filter(
    (r) => r.status === "SUBMITTED_MANAGER" && !r.hrd_verified_at
  );
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setError(null);
    setBusyId(id);
    try {
      await verifyHRDLeaveRequest(actorId, id, notes[id] || "");
      onVerified();
    } catch (err: any) {
      setError(err?.message || "Verifikasi HRD gagal.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan cuti atasan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{req.employee_name} · {req.days} hari</p>
                <p className="leave-muted">{formatRange(req.start_date, req.end_date)}</p>
                <p>{req.reason}</p>
              </div>
              <label className="leave-review__note">
                Catatan HRD (maks 300 karakter)
                <textarea
                  rows={2}
                  maxLength={300}
                  value={notes[req.id] || ""}
                  onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
                />
              </label>
              <button type="button" disabled={busyId === req.id} onClick={() => handleVerify(req.id)}>
                Verifikasi Permintaan
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti atasan yang belum diverifikasi oleh HRD (hrd_verified_at kosong)
- Input catatan HRD dibatasi maksimal 300 karakter
- Memanggil verifyHRDLeaveRequest saat tombol verifikasi ditekan dan memicu onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Tambahkan gaya styling untuk indikator status paralel dan formulir penunjukan pengganti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S8, S9, S10, S11, S12

Perbarui `frontend/features/leave/leave.css` dengan menambahkan kelas CSS baru untuk status 'SUBMITTED_MANAGER' dan 'READY_FOR_REVIEW', indikator progres tag cabang paralel (`.leave-progress-tags`), serta styling tata letak sidebar dan error text pada formulir delegasi/verifikasi.

**Alasan:** Sesuai checklist style.screen dan ui.status_label untuk memvisualisasikan status baru dan progres sinkronisasi paralel dengan memanfaatkan variabel tema yang ada.

```css
.leave-status--submitted_manager {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--ready_for_review {
  background: #e6f0fa;
  color: #1a56db;
}

.leave-progress-tags {
  margin-top: 4px;
  font-size: 0.75rem;
  line-height: 1.2;
  color: var(--color-ink-muted);
}

.leave-grid__sidebar,
.leave-grid__main {
  display: flex;
  flex-direction: column;
  gap: 24px;
}
```

**Kriteria penerimaan:**

- Badge status SUBMITTED_MANAGER dan READY_FOR_REVIEW memiliki styling warna yang kontras dan jelas
- Tag progres cabang paralel terlihat rapi di bawah label status
- Layout sidebar menampung LeaveRequestForm dan LeaveDelegateForm tanpa overflow

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Perbarui unit test NewRequest untuk mendukung peran Atasan dan status awal SUBMITTED_MANAGER

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Perbarui fungsi test pada backend/internal/leave/domain/leave_request_test.go: 1. Hapus atau sesuaikan TestOnlyEmployeesSubmit karena peran manager kini diizinkan mengajukan cuti. 2. Tambahkan test case bahwa pemohon berstatus RoleManager menghasilkan StatusSubmittedManager (LV-001 cabang 'Ya'). 3. Pastikan pemohon berstatus RoleEmployee tetap menghasilkan StatusSubmitted (LV-001 cabang 'Tidak').

**Alasan:** Sesuai keputusan BPMN pada gateway GW-LV-PEMOHON (C1, C2), pemohon dengan peran atasan diarahkan ke cabang 'Ya' dengan status SUBMITTED_MANAGER, sedangkan karyawan biasa ke 'Tidak' dengan status SUBMITTED.

```go
func TestNewRequestAllowsManagerAndSetsSubmittedManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusSubmittedManager || got.EmployeeID != budi.ID {
		t.Fatalf("want status %s, got %+v", StatusSubmittedManager, got)
	}
}

func TestNewRequestEmployeeSetsSubmitted(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil || got.Status != StatusSubmitted {
		t.Fatalf("want status %s, got %+v", StatusSubmitted, got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAllowsManagerAndSetsSubmittedManager lulus dan memverifikasi status SUBMITTED_MANAGER untuk RoleManager
- TestNewRequestEmployeeSetsSubmitted lulus dan memverifikasi status SUBMITTED untuk RoleEmployee

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S15. Tambahkan pengujian Service untuk cabang pengajuan, delegasi pengganti, verifikasi HRD, dan evaluasi join stack paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 97%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Perbarui backend/internal/leave/application/service_test.go: 1. Uji pengajuan cuti oleh karyawan biasa langsung menghasilkan StatusSubmitted dan dapat direview. 2. Uji pengajuan cuti oleh atasan menghasilkan StatusSubmittedManager. 3. Uji AssignDelegate: sukses menunjuk atasan lain (trace LV-005), gagal jika menunjuk diri sendiri (ErrSelfReplacement), dan gagal jika bukan peran manajer (ErrForbidden). 4. Uji VerifyHRD: sukses verifikasi oleh HRD (trace LV-006), gagal jika bukan peran HRD (ErrForbidden), dan gagal jika catatan melebihi 300 karakter (ErrHRDNoteTooLong). 5. Uji skenario sinkronisasi paralel (C3): selama salah satu cabang belum selesai, status tetap SUBMITTED_MANAGER dan Review ditolak; ketika kedua cabang selesai, status menjadi READY_FOR_REVIEW dan Review diizinkan.

**Alasan:** Memenuhi pengujian seluruh cabang alur baru XOR-AND stack (C1, C2, C3, C4, C5) pada level application service.

```go
func TestManagerLeaveParallelSyncAndReview(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-mgr2"] = domain.Employee{ID: "e-mgr2", Name: "Mgr 2", Role: domain.RoleManager}
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	svc := service(store)

	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil || req.Status != domain.StatusSubmittedManager {
		t.Fatalf("submit manager failed: %v", err)
	}

	// Review ditolak saat blok paralel belum selesai
	_, err = svc.Review(context.Background(), "e-mgr2", req.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict before join, got %v", err)
	}

	_ = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-mgr2")
	_ = svc.VerifyHRD(context.Background(), "e-hrd", req.ID, "Catatan HRD valid")

	decided, err := svc.Review(context.Background(), "e-mgr2", req.ID, domain.DecisionApprove, "")
	if err != nil || decided.Status != domain.StatusApproved {
		t.Fatalf("review failed after join completed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestSubmit membedakan status pengajuan antara karyawan biasa dan atasan
- AssignDelegate menolak penunjukan diri sendiri dengan ErrSelfReplacement
- VerifyHRD menolak catatan > 300 karakter dengan ErrHRDNoteTooLong dan menolak non-HRD
- Review menolak cuti atasan sebelum kedua cabang (delegasi dan verifikasi HRD) selesai

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Perbarui mock in-memory store leavetest untuk mendukung penunjukan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Perbarui struct Store pada leavetest: 1. Tambahkan data pengguna demo HRD ('e-hrd') pada fungsi NewStore. 2. Implementasikan method AssignReplacement(ctx, reqID, actorID, replacementID, trace string) error. 3. Implementasikan method VerifyHRD(ctx, reqID, hrdID, note, trace string, verifiedAt time.Time) error. 4. Pastikan status beralih ke READY_FOR_REVIEW saat kedua cabang (pengganti dan HRD) telah selesai.

**Alasan:** Testing unit service dan handler membutuhkan implementasi mock Store leavetest yang mematuhi signature interface Store yang baru untuk cabang paralel.

```go
func (s *Store) AssignReplacement(_ context.Context, id, actorID, replacementID, trace string) error {
	r, ok := s.Saved[id]
	if !ok || r.Status != domain.StatusSubmittedManager {
		return domain.ErrConflict
	}
	r.ReplacementManagerID = &replacementID
	if r.HRDVerifiedAt != nil {
		r.Status = domain.StatusReadyForReview
	}
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) VerifyHRD(_ context.Context, id, hrdID, note, trace string, verifiedAt time.Time) error {
	r, ok := s.Saved[id]
	if !ok || r.Status != domain.StatusSubmittedManager {
		return domain.ErrConflict
	}
	r.HRDID = &hrdID
	r.HRDNote = note
	r.HRDVerifiedAt = &verifiedAt
	if r.ReplacementManagerID != nil {
		r.Status = domain.StatusReadyForReview
	}
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Method AssignReplacement dan VerifyHRD terdefinisi pada *leavetest.Store dan mencatat event trace ke s.Log
- Status berubah menjadi READY_FOR_REVIEW hanya jika replacement_manager_id dan hrd_verified_at sama-sama terisi

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Buat pengujian komponen LeaveWorkspace untuk layar pengajuan blok paralel dan role HRD

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · `LeaveWorkspaceTest` · disimpulkan · 96%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Buat pengujian komponen LeaveWorkspace pada frontend/features/leave/leave-workspace.test.tsx: 1. Uji ketika login sebagai HRD: hanya panel verifikasi HRD (LeaveVerifyPanel) dan daftar cuti yang ditampilkan, sedangkan form pengajuan cuti dan review manajer disembunyikan. 2. Uji ketika login sebagai Manager dengan cuti aktif berstatus SUBMITTED_MANAGER: komponen LeaveDelegateForm ditampilkan untuk memilih atasan pengganti. 3. Uji integrasi tampilan status paralel dan data yang dikirimkan pada masing-masing sub-layar blok paralel.

**Alasan:** Menjawab temuan review terkait pengujian UI (checklist item test.ui) untuk layar utama LeaveWorkspace yang berubah saat stack paralel XOR-AND terbentuk.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

describe("LeaveWorkspace", () => {
  const employees: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-hrd", name: "Siti HRD", role: "hrd" },
  ];
  const requests: api.LeaveRequest[] = [{
    id: "r-1", employee_id: "e-budi", employee_name: "Budi",
    start_date: "2026-11-20", end_date: "2026-11-22", days: 3,
    reason: "Liburan", status: "SUBMITTED_MANAGER", created_at: "2026-11-10",
  }];

  it("renders HRD verify panel and hides submission form for HRD role", () => {
    render(<LeaveWorkspace initialActorId="e-hrd" initialEmployees={employees} initialRequests={requests} />);
    expect(screen.getByText(/Verifikasi Cuti Atasan \(HRD\)/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ajukan" })).not.toBeInTheDocument();
  });

  it("renders delegate form for manager with pending submitted_manager request", () => {
    render(<LeaveWorkspace initialActorId="e-budi" initialEmployees={employees} initialRequests={requests} />);
    expect(screen.getByText(/Tunjuk Atasan Pengganti/i)).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- LeaveWorkspace merender LeaveVerifyPanel untuk role HRD dan tidak menampilkan form pengajuan
- LeaveWorkspace merender LeaveDelegateForm untuk manager yang memiliki permohonan berstatus SUBMITTED_MANAGER
- Tampilan daftar permintaan memuat indikator status SUBMITTED_MANAGER

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S18. Perbarui unit test LeaveReviewPanel untuk menyaring status READY_FOR_REVIEW dan melarang review cuti sendiri

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S13

Perbarui frontend/features/leave/leave-review-panel.test.tsx: 1. Uji bahwa permohonan dengan status READY_FOR_REVIEW ditampilkan dan dapat ditinjau oleh atasan lain. 2. Uji bahwa permohonan berstatus SUBMITTED_MANAGER (yang masih dalam blok paralel) tidak ditampilkan. 3. Uji bahwa permohonan milik manajer yang bersangkutan (actorId === employee_id) disaring keluar dan tidak muncul dalam daftar review.

**Alasan:** Sesuai aturan bisnis baru pada gateway merge [R2] dan user task 'Tinjau permintaan cuti', atasan hanya boleh meninjau cuti setelah blok paralel selesai (READY_FOR_REVIEW) dan tidak boleh meninjau cutinya sendiri.

```tsx
it("shows READY_FOR_REVIEW from other managers but ignores SUBMITTED_MANAGER or own request", () => {
  const requests: api.LeaveRequest[] = [
    { ...base, id: "r-ready", employee_id: "e-budi", status: "READY_FOR_REVIEW" },
    { ...base, id: "r-parallel", employee_id: "e-budi", status: "SUBMITTED_MANAGER" },
    { ...base, id: "r-own", employee_id: "e-manager2", status: "READY_FOR_REVIEW" },
  ];
  render(<LeaveReviewPanel actorId="e-manager2" requests={requests} onDecided={vi.fn()} />);

  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(screen.getByText(/Budi/)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Daftar review menampilkan cuti berstatus READY_FOR_REVIEW
- Daftar review tidak memuat permohonan cuti berstatus SUBMITTED_MANAGER
- Daftar review mengecualikan permohonan milik pengguna yang sedang aktif (actorId)

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Tambahkan pengujian HTTP handler endpoint delegate dan verify-hrd

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 96%

Bergantung pada: S13

Perbarui backend/internal/leave/adapter/http/handler_test.go dengan menambahkan pengujian untuk endpoint POST /api/v1/leave-requests/{id}/delegate dan POST /api/v1/leave-requests/{id}/verify-hrd: 1. Verifikasi status 200 OK untuk kasus sukses. 2. Verifikasi status 400 Bad Request untuk kasus self-replacement dan catatan HRD > 300 karakter. 3. Verifikasi status 403 Forbidden bila aktor bukan manager (pada delegate) atau bukan HRD (pada verify-hrd). 4. Verifikasi status 409 Conflict bila request tidak berstatus SUBMITTED_MANAGER.

**Alasan:** Memverifikasi kontrak antarmuka HTTP dan pemetaan error domain ke status respons HTTP sesuai alur C4 dan C5.

```go
func TestDelegateAndVerifyHRDEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-mgr2"] = domain.Employee{ID: "e-mgr2", Name: "Mgr 2", Role: domain.RoleManager}
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD", Role: domain.RoleHRD}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"replacement_id":"e-budi"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for self replacement, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"replacement_id":"e-mgr2"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate: %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{"note":"ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"note":"Disetujui HRD"}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /delegate mengembalikan 400 jika replacement_id sama dengan actor
- Endpoint POST /verify-hrd mengembalikan 403 jika actor bukan HRD
- Kedua endpoint mengembalikan 200 OK ketika input dan izin valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S20. Buat unit test komponen LeaveDelegateForm

**CREATE** `frontend/features/leave/leave-delegate-form.test.tsx` · `LeaveDelegateFormTest` · disimpulkan · 97%

Bergantung pada: S13

Buat file pengujian frontend/features/leave/leave-delegate-form.test.tsx menggunakan Vitest dan React Testing Library: 1. Uji dropdown formulir hanya menampilkan permintaan cuti pemohon yang berstatus SUBMITTED_MANAGER tanpa pengganti. 2. Uji dropdown pilihan atasan pengganti mengecualikan akun pemohon itu sendiri (actorId !== m.id). 3. Uji interaksi pemilihan dan submit memanggil fungsi API assignDelegate dengan argumen yang benar dan memicu onDelegated.

**Alasan:** Memenuhi pengujian komponen UI untuk task 'Tunjuk atasan pengganti' (C4) sesuai ketentuan bahwa atasan tidak boleh menunjuk dirinya sendiri.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegateForm } from "./leave-delegate-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegateForm", () => {
  const unassignedReq: api.LeaveRequest = {
    id: "r-1", employee_id: "e-budi", employee_name: "Budi",
    start_date: "2026-11-20", end_date: "2026-11-22", days: 3,
    reason: "Liburan", status: "SUBMITTED_MANAGER", created_at: "2026-11-10",
  };
  const managers: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-siti", name: "Siti", role: "manager" },
  ];

  it("excludes the actor from eligible delegate options and submits", async () => {
    const assign = vi.spyOn(api, "assignDelegate").mockResolvedValue({ data: "ok" });
    const onDelegated = vi.fn();
    render(<LeaveDelegateForm actorId="e-budi" requests={[unassignedReq]} managers={managers} onDelegated={onDelegated} />);

    const options = screen.getAllByRole("option");
    expect(options.some(o => o.textContent?.includes("Budi"))).toBe(false);
    await userEvent.selectOptions(screen.getByLabelText("Atasan Pengganti"), "e-siti");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Atasan Pengganti|Tunjuk Pengganti/i }));

    expect(assign).toHaveBeenCalledWith("e-budi", "r-1", "e-siti");
    expect(onDelegated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan atasan pengganti tidak memuat akun pemohon aktif
- Pemanggilan assignDelegate mengirim parameter actorId, requestId, dan delegateId yang dipilih
- Callback onDelegated dipanggil setelah submit berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Buat unit test komponen LeaveVerifyPanel untuk role HRD

**CREATE** `frontend/features/leave/leave-verify-panel.test.tsx` · `LeaveVerifyPanelTest` · disimpulkan · 97%

Bergantung pada: S13

Buat file pengujian frontend/features/leave/leave-verify-panel.test.tsx: 1. Uji tampilan daftar permohonan berstatus SUBMITTED_MANAGER yang belum diverifikasi HRD. 2. Uji pengisian teks catatan dan pemanggilan verifyHRDLeaveRequest saat tombol verifikasi diklik. 3. Uji penanganan batas panjang catatan (maks 300 karakter). 4. Uji tampilan kondisi kosong saat tidak ada permintaan.

**Alasan:** Memenuhi pengujian komponen UI untuk task 'Verifikasi cuti atasan' oleh HRD (C5, C6).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveVerifyPanel } from "./leave-verify-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveVerifyPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-10", employee_id: "e-budi", employee_name: "Budi",
    start_date: "2026-11-20", end_date: "2026-11-22", days: 3,
    reason: "Cuti tahunan", status: "SUBMITTED_MANAGER", created_at: "2026-11-10",
  };

  it("verifies leave request with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ data: "ok" });
    const onVerified = vi.fn();
    render(<LeaveVerifyPanel actorId="e-hrd" requests={[req]} onVerified={onVerified} />);

    const noteInput = screen.getByLabelText(/Catatan HRD/i);
    await userEvent.type(noteInput, "Verifikasi disetujui");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r-10", "Verifikasi disetujui");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen LeaveVerifyPanel menampilkan detail permohonan cuti atasan
- verifyHRDLeaveRequest dipanggil dengan actorId, id request, dan catatan yang diinput
- Callback onVerified dipanggil setelah verifikasi selesai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan peran pemohon pada data yang tersimpan (karyawan biasa), sehingga tidak memerlukan guard status tambahan untuk percabangan default ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan percabangan 'Pemohon seorang atasan?' dievaluasi otomatis dari peran pengguna/pemohon dan bukan input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Endpoint pengajuan cuti tidak menerima payload keputusan manual untuk percabangan ini karena peran ditentukan langsung dari data sesi/identitas pemohon.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan profil/peran pemohon (peran_pemohon == 'atasan'), bukan pilihan manual pada form UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Endpoint API pengajuan cuti tidak menerima input pilihan keputusan karena branching ditentukan dari data otentikasi/peran pemohon di sisi backend.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.progress`: ditangani (S9, S10)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S14, S15, S16, S17, S18)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.existing`: ditangani (S14, S18)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S15, S16, S19, S20)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S17, S20)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S8, S12)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S15, S16, S19, S21)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S17, S21)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S17, S18, S19, S21)

## Asumsi

- Pemohon dengan peran 'employee' otomatis mengikuti cabang 'Tidak' dan langsung diarahkan ke peninjauan cuti (SUBMITTED) tanpa melalui proses penunjukan pengganti atau verifikasi HRD.
- Peran atasan pada backend diwakili oleh domain.RoleManager ('manager').
- Peran atasan di database dan kode dipetakan ke role 'manager'.
- Status pengajuan cuti yang diajukan oleh atasan baru akan siap ditinjau di 'Tinjau permintaan cuti' setelah penunjukan pengganti dan verifikasi HRD selesai.
- Daftar atasan yang dapat dipilih sebagai pengganti diambil dari daftar karyawan dengan role 'manager' dari endpoint karyawan yang sudah ada.
- Peran baru HRD ditambahkan ke daftar peran yang valid di database dan domain backend.
- Tugas verifikasi oleh HRD hanya berlaku untuk cuti yang diajukan oleh pemohon dengan peran atasan (manager), sesuai jalur XOR-AND stack pada diagram proses.
- Catatan verifikasi HRD bersifat opsional namun dibatasi maksimal 300 karakter.
- Peran baru disimpan dengan identifier 'hrd' pada kolom role tabel employees.
- Aplikasi demo menggunakan header X-Actor-Id untuk penentuan identitas dan hak akses role.

## Risiko

- Apakah atasan pengganti yang ditunjuk boleh meninjau permintaan cuti tersebut, atau peninjauan harus dilakukan oleh atasan lain yang berwenang di atasnya?
- Apakah penolakan oleh HRD dimungkinkan pada task 'Verifikasi cuti atasan', mengingat pada pemodelan BPMN verifikasi HRD saat ini tidak memiliki percabangan penolakan (hanya mengisi catatan opsional maksimal 300 karakter)?
- Apakah atasan pengganti yang ditunjuk harus memiliki departemen atau tingkat wewenang yang sama dengan atasan pemohon, ataukah cukup sembarang pengguna dengan role manager?
- Apakah penolakan oleh HRD diperbolehkan saat verifikasi cuti atasan, ataukah langkah 'Verifikasi cuti atasan' murni bersifat peninjauan/pemberian catatan tanpa opsi reject terpisah dari peninjauan manajer?
- Apakah atasan pengganti yang ditunjuk wajib memberikan konfirmasi/persetujuan khusus sebelum cuti atasan pemohon dapat disetujui, ataukah penunjukan cukup satu arah dari atasan pemohon?
- Jika permohonan cuti atasan ditolak oleh HRD selama tahap verifikasi, apakah HRD dapat membatalkan/menolak pengajuan langsung atau hanya memberikan catatan verifikasi?
- Apakah atasan pengganti yang ditunjuk harus memiliki departemen atau tingkat hierarki yang sama dengan atasan pemohon? Saat ini sistem hanya memvalidasi bahwa pengguna berperan 'manager' dan bukan pemohon itu sendiri.
- Apakah ada batas waktu (SLA) untuk cabang verifikasi HRD dan penunjukan atasan pengganti sebelum pengajuan dibatalkan secara otomatis jika salah satu cabang tidak kunjung diselesaikan?
- Penanganan race condition pada penyelesaian simultan cabang paralel: pembaruan status menjadi 'READY_FOR_REVIEW' saat kedua cabang selesai harus dijamin bersifat atomik atau terisolasi dengan baik pada database/store.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignDelegate`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignDelegateEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 152697 tokens · 156 s
