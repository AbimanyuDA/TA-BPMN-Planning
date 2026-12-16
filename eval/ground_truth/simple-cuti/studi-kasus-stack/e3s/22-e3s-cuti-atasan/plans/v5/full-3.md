# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:09 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan pengajuan cuti untuk pemohon dengan peran atasan, yang mengarah ke blok paralel beranggotakan dua tugas: penunjukan atasan pengganti dan verifikasi oleh HRD. Rencana ini mencakup penambahan peran HRD, migrasi skema database baru, penanganan transisi status paralel hingga konvergensi siap tinjau, endpoint API, antarmuka penunjukan atasan pengganti dan verifikasi HRD, serta pengujian menyeluruh di backend dan frontend.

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

- **Perlu dikonfirmasi**: Apakah pengajuan cuti oleh atasan menggunakan status awal terpisah (misalnya PENDING_VERIFICATION) atau tetap SUBMITTED dengan menunggu penyelesaian kedua tugas paralel (tunjuk atasan pengganti dan verifikasi cuti atasan)?
- **Perlu dikonfirmasi**: Apakah atasan pengganti yang ditunjuk harus memberikan konfirmasi/persetujuan tersendiri sebelum cabang 'Tunjuk atasan pengganti' dinyatakan selesai?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD memiliki opsi penolakan langsung pada tahap paralel, ataukah hanya berupa catatan verifikasi sebelum masuk ke 'Tinjau permintaan cuti'?
- **Perlu dikonfirmasi**: Apakah atasan pengganti wajib ditunjuk secara langsung saat pengajuan dibuat, atau dapat ditunjuk belakangan sebelum masuk ke tahap peninjauan cuti?
- **Perlu dikonfirmasi**: Apakah seorang atasan pengganti harus memberikan konfirmasi kesediaan sebelum proses peninjauan cuti dilanjutkan?
- **Perlu dikonfirmasi**: Apakah verifikasi cuti atasan oleh HRD dapat melakukan penolakan langsung (rejection) atau semata-mata verifikasi konfirmasi kelayakan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16, S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16, S17 |
| Tunjuk atasan pengganti · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S9 | S15, S16, S17, S18, S19, S20 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S14 | S16, S17, S18, S19 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S12, S13, S14 | S16, S17, S18, S20 |
| HRD · `LANE_ADDED` | S1, S2 | S5 | S8, S9 | S21 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk mendukung peran HRD, atasan pengganti, verifikasi HRD, dan status stack paralel

**CREATE** `backend/migrations/000003_parallel_approval_stack.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menambahkan migrasi skema `000003_parallel_approval_stack.up.sql` yang memperbarui batasan enum role pada tabel `employees` agar mencakup 'hrd' dan menyisipkan data contoh akun HRD. Mengubah batasan status pada `leave_requests` untuk mendukung status paralel seperti 'AWAITING_PARALLEL' dan 'AWAITING_REVIEW'. Menambahkan kolom `substitute_manager_id` (merujuk ke `employees(id)`), `hr_verifier_id` (merujuk ke `employees(id)`), `hr_verified_at` (TIMESTAMPTZ), dan `hr_note` (VARCHAR(300)) pada tabel `leave_requests` beserta batasan validasi panjang karakter.

**Alasan:** Sesuai keputusan analis dan aturan diagram: C6 menambahkan lane HRD (db.roles), C4 menambahkan user task penunjukan atasan pengganti (db.schema), C5 menambahkan verifikasi HRD dengan catatan maksimal 300 karakter (db.schema), dan C3 membutuhkan pelacakan status paralel (state.sync_all). Penomoran migrasi mengikuti urutan setelah `000002_demo_employees.up.sql`.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_hr_note_check CHECK (char_length(hr_note) <= 300);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_PARALLEL', 'AWAITING_REVIEW', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa galat pada database PostgreSQL.
- Role 'hrd' valid saat diinput pada tabel employees.
- Kolom substitute_manager_id, hr_verifier_id, hr_verified_at, dan hr_note tersedia pada leave_requests.
- Penyimpanan hr_note yang lebih dari 300 karakter ditolak oleh database constraint.
- Status 'AWAITING_PARALLEL' dan 'AWAITING_REVIEW' dapat disimpan pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi down skema database pembersihan fitur stack paralel dan HRD

**CREATE** `backend/migrations/000003_parallel_approval_stack.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Menyediakan rollback script yang memulihkan skema tabel `leave_requests` dan `employees` seperti pada migrasi sebelumnya (menghapus kolom-kolom baru, mengembalikan constraint status dan role, serta menghapus data seed akun HRD).

**Alasan:** Setiap file migrasi PostgreSQL harus memiliki pasangan `.down.sql` yang simetris untuk mendukung proses rollback pada lingkungan pengujian dan deployment.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_hr_note_check;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS substitute_manager_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan mengembalikan tabel employees serta leave_requests ke kondisi semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan method AssignSubstitute pada PostgreSQL Store untuk menyimpan penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan fungsi `AssignSubstitute(ctx context.Context, reqID, substituteID, actorID string, trace string) error` pada postgres `Store`. Method mengeksekusi UPDATE pada tabel `leave_requests` untuk mengisi `substitute_manager_id`, mengecek bahwa status saat ini berada di penantian paralel (`AWAITING_PARALLEL`), dan memeriksa apakah kedua cabang paralel sudah selesai untuk memindahkan status ke `AWAITING_REVIEW`. Perubahan disimpan bersama entri baru di tabel `leave_events` dalam satu transaksi database.

**Alasan:** Sesuai tugas LV-034 'Tunjuk atasan pengganti' dan keputusan analis C4 db.schema, data atasan pengganti harus disimpan ke tabel `leave_requests` dan mencatat event riwayat sesuai konvensi Store.

```go
func (s Store) AssignSubstitute(ctx context.Context, reqID, substituteID, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2,
    status = CASE WHEN hr_verified_at IS NOT NULL THEN 'AWAITING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND substitute_manager_id IS NULL`,
			reqID, substituteID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Penunjukan atasan pengganti berhasil mengupdate substitute_manager_id pada record leave_requests dengan status AWAITING_PARALLEL.
- Jika hr_verified_at sudah terisi, status otomatis bertransisi menjadi AWAITING_REVIEW.
- Satu baris riwayat event dengan status 'SUBSTITUTE_ASSIGNED' tercatat di tabel leave_events.
- Mengembalikan domain.ErrConflict jika id tidak ditemukan atau permintaan tidak berstatus AWAITING_PARALLEL.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Tambahkan method SaveVerification pada PostgreSQL Store untuk menyimpan catatan dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan fungsi `SaveVerification(ctx context.Context, reqID, hrdID, hrNote string, verifiedAt time.Time, trace string) error` pada `Store`. Method memperbarui kolom `hr_verifier_id`, `hr_verified_at`, dan `hr_note` pada `leave_requests` yang berstatus `AWAITING_PARALLEL`. Jika `substitute_manager_id` sudah ada (cabang paralel penunjukan atasan selesai), status diperbarui menjadi `AWAITING_REVIEW`. Record disimpan bersama penulisan entri ke tabel `leave_events` dalam satu transaksi database.

**Alasan:** Sesuai keputusan analis pada C5 (SaveVerification) dan kebutuhan mencatat event LV-035 ke tabel `leave_events` serta menyinkronkan penyelesaian blok XOR-AND paralel.

```go
func (s Store) SaveVerification(ctx context.Context, reqID, hrdID, hrNote string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verifier_id = $2, hr_verified_at = $3, hr_note = $4,
    status = CASE WHEN substitute_manager_id IS NOT NULL THEN 'AWAITING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND hr_verified_at IS NULL`,
			reqID, hrdID, verifiedAt, hrNote)
		if err != nil {
			return fmt.Errorf("save verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, hrdID, trace, "HR_VERIFIED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveVerification berhasil memperbarui kolom hr_verifier_id, hr_verified_at, dan hr_note pada leave_requests.
- Jika substitute_manager_id sudah terisi, status otomatis berubah menjadi AWAITING_REVIEW.
- Entri event HR_VERIFIED dicatat pada tabel leave_events.
- Mengembalikan domain.ErrConflict jika status permintaan bukan AWAITING_PARALLEL atau verifikasi sudah dilakukan sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui domain leave_request untuk mendukung pemohon atasan, status blok paralel, dan verifikasi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan konstanta RoleHRD ('hrd'), StatusAwaitingParallel ('AWAITING_PARALLEL'), StatusAwaitingReview ('AWAITING_REVIEW'), TraceSubstitute ('LV-034'), dan TraceVerify ('LV-035'). Memperbarui fungsi `NewRequest` agar mengizinkan aktor dengan peran `RoleManager` selain `RoleEmployee`. Jika pemohon adalah atasan (`RoleManager`), inisialisasi status menjadi `StatusAwaitingParallel`; jika karyawan biasa (`RoleEmployee`), inisialisasi menjadi `StatusSubmitted`. Menambahkan method `VerifyByHR(verifier Employee, note string)` yang memeriksa bahwa `verifier.Role == RoleHRD`, panjang catatan tidak melebihi 300 karakter, dan request berada di status `StatusAwaitingParallel`. Memperbarui fungsi `Decide` agar memvalidasi bahwa permintaan yang berasal dari atasan harus sudah berada di `StatusAwaitingReview` (kedua cabang paralel selesai) sebelum dapat ditinjau dan menolak peninjauan oleh pemohon itu sendiri.

**Alasan:** Sesuai keputusan analis pada C1, C2, C3, C4, C5, dan C6, BPMN mengizinkan atasan mengajukan cuti yang masuk ke blok paralel penunjukan pengganti dan verifikasi HRD. Peninjauan cuti (LV-002) menolak diproses sebelum seluruh cabang paralel selesai.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingParallel Status = "AWAITING_PARALLEL"
	StatusAwaitingReview   Status = "AWAITING_REVIEW"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const (
	TraceSubmit     = "LV-001"
	TraceSubstitute = "LV-034"
	TraceVerify     = "LV-035"
	TraceApprove    = "LV-003"
	TraceReject     = "LV-004"
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// ... validasi tanggal dan reason ...
	initStatus := StatusSubmitted
	if employee.Role == RoleManager {
		initStatus = StatusAwaitingParallel
	}
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: initStatus, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- Aktor dengan peran RoleManager dapat memanggil NewRequest tanpa mendapatkan ErrForbidden.
- Permintaan cuti yang diajukan oleh manager menghasilkan status awal StatusAwaitingParallel.
- Permintaan cuti yang diajukan oleh employee menghasilkan status awal StatusSubmitted.
- Fungsi VerifyByHR mengembalikan error jika verifier bukan RoleHRD atau note > 300 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Tambahkan method use case AssignSubstitute dan Verify pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan method `AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error` pada `Service`. Method ini memeriksa bahwa aktor adalah pemohon permintaan cuti, aktor memiliki peran `RoleManager`, atasan pengganti bukan dirinya sendiri (`actorID != substituteID`), dan pengguna target `substituteID` adalah pengguna dengan peran `RoleManager`. Jika lolos, simpan melalui `s.Store.AssignSubstitute(ctx, requestID, substituteID, actorID, domain.TraceSubstitute)`. Menambahkan method `Verify(ctx context.Context, actorID, requestID, note string) error` yang memastikan aktor berstatus `RoleHRD`, catatan <= 300 karakter, kemudian memanggil `s.Store.SaveVerification(ctx, requestID, actorID, note, s.Now(), domain.TraceVerify)`.

**Alasan:** Memenuhi checklist usecase.complete_each dan usecase.handler untuk menyelesaikan masing-masing cabang paralel (LV-034 dan LV-035) serta mencatat event masing-masing.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager || actorID == substituteID {
		return domain.ErrInvalidSubstitute
	}
	substitute, err := s.actor(ctx, substituteID)
	if err != nil || substitute.Role != domain.RoleManager {
		return domain.ErrInvalidSubstitute
	}
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actorID || req.Status != domain.StatusAwaitingParallel {
		return domain.ErrForbidden
	}
	return s.Store.AssignSubstitute(ctx, reqID, substituteID, actorID, domain.TraceSubstitute)
}

func (s Service) Verify(ctx context.Context, actorID, reqID, note string) error {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if hr.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	if len([]rune(note)) > 300 {
		return domain.ErrHRNoteTooLong
	}
	return s.Store.SaveVerification(ctx, reqID, actorID, note, s.Now(), domain.TraceVerify)
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak jika actorID sama dengan substituteID dengan ErrInvalidSubstitute.
- AssignSubstitute menolak jika pemohon bukan penunjuk atau status bukan AWAITING_PARALLEL.
- Verify menolak jika aktor bukan berstatus role 'hrd' atau note melebihi 300 karakter.
- Method memanggil Store.AssignSubstitute dan Store.SaveVerification dengan trace element BPMN yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Daftarkan endpoint HTTP untuk penunjukan atasan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Menambahkan rute HTTP baru pada `Register(mux *http.ServeMux)`: `POST /api/v1/leave-requests/{id}/substitute` yang ditangani oleh handler `assignSubstitute` dan `POST /api/v1/leave-requests/{id}/verify` yang ditangani oleh handler `verify`. Handler `assignSubstitute` menerima payload JSON `{"substituteId": string}` dan memanggil use case `Service.AssignSubstitute`. Handler `verify` menerima payload JSON `{"note": string}` dan memanggil use case `Service.Verify`. Memperbarui fungsi `fail(w, r, err)` untuk memetakan error domain baru (`ErrInvalidSubstitute` ke HTTP 422 dengan kode error `"INVALID_SUBSTITUTE"`, dan `ErrHRNoteTooLong` ke HTTP 422 dengan kode `"HR_NOTE_TOO_LONG"`).

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 untuk menyediakan endpoint cabang paralel serta memetakan pesan error validasi ke format API standar proyek.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verify)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }
type verifyInput struct { Note string `json:"note"` }

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	var in verifyInput
	if !decode(w, r, &in) { return }
	if err := h.Service.Verify(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 200 saat berhasil dan HTTP 422 INVALID_SUBSTITUTE jika input tidak valid.
- Endpoint POST /api/v1/leave-requests/{id}/verify mengembalikan HTTP 200 saat berhasil dan HTTP 422 HR_NOTE_TOO_LONG jika catatan > 300 karakter.
- Endpoint menolak request tanpa actor valid dengan HTTP 403 FORBIDDEN.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui klien frontend API untuk mendukung peran HRD, atasan pengganti, dan verifikasi cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S5, S6

Memperbarui tipe `Role` pada `frontend/lib/api.ts` agar mencakup peran `'hrd'` (`export type Role = 'employee' | 'manager' | 'hrd'`). Menambahkan field opsional `substituteManagerId?: string`, `hrVerifierId?: string`, `hrVerifiedAt?: string`, dan `hrNote?: string` pada tipe `LeaveRequest`. Menambahkan fungsi client `assignSubstituteManager(actorId: string, id: string, substituteId: string): Promise<{ ok: boolean }>` untuk memanggil `POST /api/v1/leave-requests/${id}/substitute` dan `verifyLeaveRequest(actorId: string, id: string, note?: string): Promise<{ ok: boolean }>` untuk memanggil `POST /api/v1/leave-requests/${id}/verify`.

**Alasan:** Menyediakan fungsi client HTTP dan pembaruan tipe TypeScript bagi layer antarmuka agar dapat berinteraksi dengan API alur persetujuan paralel.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "AWAITING_PARALLEL" | "AWAITING_REVIEW" | "APPROVED" | "REJECTED";
  substituteManagerId?: string | null;
  hrVerifierId?: string | null;
  hrVerifiedAt?: string | null;
  hrNote?: string;
  createdAt: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, id: string, substituteId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequest(actorId: string, id: string, note = ""): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/verify`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role menerima nilai 'hrd'.
- Fungsi assignSubstituteManager mengirimkan HTTP POST dengan body { substituteId } ke /api/v1/leave-requests/{id}/substitute.
- Fungsi verifyLeaveRequest mengirimkan HTTP POST dengan body { note } ke /api/v1/leave-requests/{id}/verify.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui LeaveWorkspace untuk navigasi HRD, progres cabang paralel, dan integrasi panel baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S7, S8

Memperbarui LeaveWorkspace untuk: (1) mendeteksi peran HRD (`actor?.role === 'hrd'`) dan manager; (2) menampilkan panel verifikasi HRD (`LeaveHRVerificationPanel`) saat peran aktif adalah HRD; (3) menampilkan indikator progres cabang paralel (status penunjukan atasan pengganti dan verifikasi HRD) pada permintaan milik atasan yang sedang login; (4) merender `LeaveSubstituteForm` apabila pemohon adalah atasan dan pengajuannya sedang berstatus `AWAITING_PARALLEL` tanpa atasan pengganti; (5) memperbarui kriteria `LeaveReviewPanel` agar memproses permintaan berstatus `SUBMITTED` (karyawan biasa) atau `AWAITING_REVIEW` (atasan yang telah menyelesaikan kedua cabang paralel).

**Alasan:** Sesuai keputusan analis C3 [ui.progress], C4 [ui.screen], C5 [ui.screen], dan C6 [ui.navigation] untuk mengakomodasi alur stack paralel XOR-AND dan peran lane HRD.

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const isManager = actor?.role === "manager";
      const isHRD = actor?.role === "hrd";
      const managers = employees.filter((e) => e.role === "manager");

      // Menampilkan form penunjukan pengganti jika pengajuan atasan sedang AWAITING_PARALLEL
      const myPendingParallel = requests.find(
        (r) => r.employeeId === actorId && r.status === "AWAITING_PARALLEL" && !r.substituteManagerId
      );

      // Reviewable: SUBMITTED (karyawan) atau AWAITING_REVIEW (atasan yg sudah lolos paralel)
      const reviewableRequests = requests.filter(
        (r) => (r.status === "SUBMITTED" || r.status === "AWAITING_REVIEW") && r.employeeId !== actorId
      );

      return (
        <main className="leave-page">
          {/* header & selektor peran */}
          {isHRD && <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
          {isManager && myPendingParallel && (
            <section className="leave-card">
              <h2>Tunjuk Atasan Pengganti</h2>
              <LeaveSubstituteForm actorId={actorId} request={myPendingParallel} managers={managers} onAssigned={reload} />
            </section>
          )}
          {isManager && <LeaveReviewPanel actorId={actorId} requests={reviewableRequests} onDecided={reload} />}
          {/* LeaveList dengan progres cabang paralel */}
        </main>
      );
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat melihat dan berinteraksi dengan LeaveHRVerificationPanel
- Aktor manager yang memiliki permohonan cuti aktif pada tahap paralel melihat form penunjukan atasan pengganti
- Permintaan yang berstatus AWAITING_REVIEW muncul pada daftar peninjauan manager lain, sedangkan status AWAITING_PARALLEL tidak muncul di panel review

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen LeaveSubstituteForm untuk penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form bagi pemohon cuti yang berperan sebagai atasan (manager) untuk memilih atasan lain sebagai pengganti dirinya selama cuti. Menyaring daftar atasan agar tidak menyertakan pemohon sendiri, dan memanggil fungsi `assignSubstituteManager` dari `lib/api.ts` saat dikirimkan.

**Alasan:** Sesuai keputusan analis C4 [ui.screen] untuk aktivitas baru 'Tunjuk atasan pengganti' (LV-034), di mana atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignSubstituteManager, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveSubstituteFormProps {
  actorId: string;
  request: LeaveRequest;
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstituteForm({ actorId, request, managers, onAssigned }: LeaveSubstituteFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const eligibleManagers = managers.filter((m) => m.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) { setError("Pilih atasan pengganti."); return; }
    setLoading(true);
    try {
      await assignSubstituteManager(actorId, request.id, substituteId);
      onAssigned();
    } catch { setError("Gagal menunjuk atasan pengganti."); }
    finally { setLoading(false); }
  }

  return (
    <form className="leave-substitute-form" onSubmit={submit}>
      <label htmlFor={`sub-${request.id}`}>Atasan Pengganti</label>
      <select id={`sub-${request.id}`} value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
        <option value="">-- Pilih Atasan --</option>
        {eligibleManagers.map((m) => (<option key={m.id} value={m.id}>{m.name}</option>))}
      </select>
      <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Tunjuk Pengganti"}</button>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan daftar atasan selain aktor pemohon yang sedang login
- Form mengirimkan ID atasan pengganti ke backend melalui API `assignSubstituteManager`
- Setelah berhasil ditunjuk, callback onAssigned dipanggil untuk memicu refresh data

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveList untuk menampilkan info atasan pengganti dan catatan HRD

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan rincian informasi atasan pengganti (`substituteManagerId`) dan catatan/status verifikasi HRD pada tabel daftar permintaan cuti jika informasi tersebut tersedia.

**Alasan:** Sesuai keputusan analis C4 [ui.status_label] agar pengguna dan pengaju cuti dapat melihat tindak lanjut serta atasan pengganti yang ditunjuk.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                        {r.substituteManagerId && <small className="leave-substitute-tag"><br />Pengganti: {r.substituteManagerId}</small>}
                      </td>
                      <td className="leave-muted">
                        {r.reviewNote ? r.reviewNote : r.hrNote ? `HR: ${r.hrNote}` : "—"}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Tabel daftar menampilkan atasan pengganti pada kolom status bila kolom tersebut terisi
- Catatan verifikasi HRD ditampilkan jika belum ada catatan peninjauan dari atasan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Perbarui pemetaan label status untuk status paralel dan peninjauan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Menambahkan entri status baru ke pemetaan STATUS_LABEL yaitu AWAITING_PARALLEL ("Menunggu Verifikasi & Pengganti") dan AWAITING_REVIEW ("Menunggu Persetujuan"), sehingga komponen daftar dan kartu dapat menampilkan label status Bahasa Indonesia yang informatif.

**Alasan:** Sesuai keputusan analis C5 [ui.status_label] dan perubahan skema/domain yang menambahkan status AWAITING_PARALLEL serta AWAITING_REVIEW.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_PARALLEL: "Menunggu Verifikasi & Pengganti",
  AWAITING_REVIEW: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki key 'AWAITING_PARALLEL' dan 'AWAITING_REVIEW'
- TypeScript tidak menghasilkan error pengetikan saat nilai status baru dirender menggunakan STATUS_LABEL

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat komponen LeaveHRVerificationPanel untuk tugas verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen panel khusus bagi aktor dengan peran HRD untuk menampilkan daftar pengajuan cuti berstatus AWAITING_PARALLEL yang belum diverifikasi HRD (`!hrVerifiedAt`). Menyediakan input catatan (opsional, maks 300 karakter) dan tombol 'Verifikasi Cuti' yang memanggil API `verifyLeaveRequest`.

**Alasan:** Sesuai keputusan analis C5 [ui.screen] untuk aktivitas baru 'Verifikasi cuti atasan' (LV-035) yang dilakukan oleh pengguna berstatus HRD dengan batas catatan maksimal 300 karakter.

```tsx
import { useState } from "react";
import { verifyLeaveRequest, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: LeaveHRVerificationPanelProps) {
  const unverified = requests.filter((r) => r.status === "AWAITING_PARALLEL" && !r.hrVerifiedAt);
  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((req) => (<HRItem key={req.id} actorId={actorId} request={req} onVerified={onVerified} />))}
        </ul>
      )}
    </section>
  );
}

function HRItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify() {
    if (note.length > 300) { setError("Catatan maksimal 300 karakter."); return; }
    setLoading(true);
    try {
      await verifyLeaveRequest(actorId, request.id, note);
      onVerified();
    } catch { setError("Gagal memverifikasi cuti."); }
    finally { setLoading(false); }
  }

  return (
    <li className="leave-review__item">
      <p><strong>{request.employeeName}</strong> · {request.days} hari ({formatRange(request.startDate, request.endDate)})</p>
      <p>{request.reason}</p>
      <textarea placeholder="Catatan HRD (maks 300 karakter)" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      <button type="button" onClick={handleVerify} disabled={loading}>{loading ? "Memproses..." : "Verifikasi Cuti"}</button>
      {error && <p className="leave-error">{error}</p>}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Panel menampilkan daftar cuti atasan berstatus AWAITING_PARALLEL yang belum diverifikasi oleh HRD
- Input teks catatan dibatasi maksimal 300 karakter
- Menekan tombol verifikasi memanggil `verifyLeaveRequest` dan mengeksekusi `onVerified`

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S14. Tambahkan gaya tampilan untuk status paralel, form penunjukan pengganti, dan panel HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11, S12, S13

Menambahkan styling CSS untuk badge status `leave-status--awaiting_parallel` dan `leave-status--awaiting_review`, kelas form `.leave-substitute-form`, serta rincian badge `.leave-substitute-tag` agar serasi dengan sistem desain warna dan kartu pada komponen cuti.

**Alasan:** Sesuai keputusan analis C4 [style.screen] dan C5 [style.screen] guna memastikan konsistensi visual pada antarmuka penunjukan atasan pengganti dan status progres paralel.

```css
.leave-status--awaiting_parallel {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--awaiting_review {
  background-color: #e2e8f0;
  color: #334155;
}

.leave-substitute-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.leave-substitute-form select {
  padding: 8px;
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-substitute-tag {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  display: block;
}
```

**Kriteria penerimaan:**

- Status badge untuk AWAITING_PARALLEL dan AWAITING_REVIEW memiliki gaya warna yang jelas dan kontras
- Form penunjukan pengganti tersusun rapi dengan spasi standar

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Perbarui unit test domain leave_request untuk pemohon atasan dan inisialisasi status

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S9

Perbarui TestNewRequestCountsDaysInclusive dan hapus penolakan manager pada TestOnlyEmployeesSubmit dengan menggantinya menjadi TestNewRequestAllowsManager. Verifikasi bahwa pembuatan permohonan cuti oleh RoleEmployee menghasilkan status StatusSubmitted (cabang default 'Tidak'), sedangkan pembuatan oleh RoleManager menghasilkan status StatusAwaitingParallel (cabang 'Ya').

**Alasan:** Sesuai keputusan analis dan perubahan C1 & C2, atasan sekarang diperbolehkan mengajukan cuti. Pengajuan oleh karyawan langsung berstatus SUBMITTED (menuju peninjauan langsung via R3), sedangkan atasan berstatus AWAITING_PARALLEL untuk memasuki blok paralel.

```go
func TestNewRequestAllowsManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusAwaitingParallel {
		t.Fatalf("want status %s, got %s", StatusAwaitingParallel, got.Status)
	}
	if got.EmployeeID != budi.ID {
		t.Fatalf("want employee ID %s, got %s", budi.ID, got.EmployeeID)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan karyawan menghasilkan status SUBMITTED
- NewRequest dengan atasan (RoleManager) berhasil dan menghasilkan status AWAITING_PARALLEL
- NewRequest dengan peran selain Employee atau Manager mengembalikan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S16. Perbarui in-memory test store dengan data akun HRD dan method simulasi paralel

**MODIFY** `backend/internal/leave/leavetest/store.go` · `NewStore` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S14

Perbarui `NewStore()` di paket leavetest agar menyertakan akun seed HRD ('e-siti', RoleHRD) dan manajer tambahan untuk pengujian atasan pengganti. Tambahkan implementasi method mock `AssignSubstitute(ctx context.Context, reqID, substituteID, actorID, trace string) error` dan `SaveVerification(ctx context.Context, reqID, hrdID, hrNote string, verifiedAt time.Time, trace string) error` yang memperbarui status ke `StatusAwaitingReview` saat kedua cabang paralel terpenuhi serta mencatat event ke Log.

**Alasan:** Unit test use case service dan HTTP handler bergantung pada leavetest.Store. Dukungan peran HRD, method penunjukan atasan pengganti, dan verifikasi HRD diperlukan agar pengujian usecase dan adapter HTTP berjalan.

```go
func (s *Store) AssignSubstitute(_ context.Context, reqID, substituteID, actorID, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok { return domain.ErrNotFound }
	if r.Status != domain.StatusAwaitingParallel || r.SubstituteManagerID != nil { return domain.ErrConflict }
	r.SubstituteManagerID = &substituteID
	if r.HRVerifiedAt != nil { r.Status = domain.StatusAwaitingReview }
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) SaveVerification(_ context.Context, reqID, hrdID, hrNote string, verifiedAt time.Time, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok { return domain.ErrNotFound }
	if r.Status != domain.StatusAwaitingParallel || r.HRVerifiedAt != nil { return domain.ErrConflict }
	r.HRVerifierID = &hrdID; r.HRVerifiedAt = &verifiedAt; r.HRNote = hrNote
	if r.SubstituteManagerID != nil { r.Status = domain.StatusAwaitingReview }
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Store leavetest menyediakan data pegawai Siti dengan peran RoleHRD
- AssignSubstitute mencatat trace LV-034 dan memperbarui status ke AWAITING_REVIEW jika HR telah terverifikasi
- SaveVerification mencatat trace LV-035 dan memperbarui status ke AWAITING_REVIEW jika substitute manager telah ditunjuk

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Tambah unit test pengujian Service untuk pengajuan atasan, penunjukan pengganti, dan verifikasi HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 96%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S14

Tambahkan pengujian Service mencakup: (1) TestSubmitByManagerBranch memverifikasi pengajuan oleh RoleManager menghasilkan status AWAITING_PARALLEL dan event LV-001; (2) TestAssignSubstitute memvalidasi penunjukan atasan pengganti (menolak jika aktor menunjuk diri sendiri atau menunjuk non-manajer); (3) TestVerifyHRValidation memvalidasi verifikasi HRD (menolak aktor non-HRD dan catatan > 300 karakter); (4) TestParallelConvergence memverifikasi bahwa status berpindah ke AWAITING_REVIEW setelah kedua cabang paralel selesai dan siap ditinjau.

**Alasan:** Sesuai keputusan analis pada C1, C2, C3, C4, C5, alur paralel (XOR-AND stack) dan aturan bisnis verifikasi HRD serta penunjukan atasan pengganti harus teruji di level use case.

```go
func TestAssignSubstituteRejectsSelf(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-budi")
	if !errors.Is(err, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}

func TestVerifyHRRejectsLongNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)
	longNote := string(make([]rune, 301))

	err := svc.Verify(context.Background(), "e-siti", created.ID, longNote)
	if !errors.Is(err, domain.ErrHRNoteTooLong) {
		t.Fatalf("want ErrHRNoteTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai pengganti ditolak dengan ErrInvalidSubstitute
- Penunjukan non-manajer sebagai pengganti ditolak dengan ErrInvalidSubstitute
- Verifikasi HRD oleh pengguna selain RoleHRD ditolak dengan ErrForbidden
- Catatan verifikasi lebih dari 300 karakter ditolak dengan ErrHRNoteTooLong
- Setelah penunjukan pengganti dan verifikasi HR selesai, permintaan dapat disetujui melalui Review

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Perbarui unit test HTTP handler untuk endpoint penunjukan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S14

Perbarui TestErrorsMapToStatusAndCode untuk mencabut kasus 'manager submits' yang sebelumnya dilarang. Tambahkan TestAssignSubstituteEndpoint untuk menguji rute POST /api/v1/leave-requests/{id}/substitute dan TestHRVerificationEndpoint untuk rute POST /api/v1/leave-requests/{id}/verify, memeriksa pemetaan kode error HTTP 422 untuk INVALID_SUBSTITUTE dan HR_NOTE_TOO_LONG.

**Alasan:** Memastikan adapter HTTP meneruskan request dengan benar ke use case service dan menangani mapping status HTTP serta respons error sesuai kontrak API yang disepakati.

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Substitute self -> 422 INVALID_SUBSTITUTE
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-budi"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_SUBSTITUTE" {
		t.Fatalf("want 422 INVALID_SUBSTITUTE, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests oleh manager mengembalikan status HTTP 201 Created
- POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 422 jika pengganti tidak valid
- POST /api/v1/leave-requests/{id}/verify mengembalikan HTTP 422 jika catatan HRD melebihi 300 karakter
- POST /api/v1/leave-requests/{id}/verify mengembalikan HTTP 200 OK jika valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Buat unit test komponen LeaveSubstituteForm

**CREATE** `frontend/features/leave/leave-substitute-form.test.tsx` · `LeaveSubstituteFormTest` · disimpulkan · 97%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S14

Buat test suite Vitest untuk komponen LeaveSubstituteForm. Menguji bahwa daftar atasan pengganti yang ditampilkan tidak menyertakan pemohon sendiri, memvalidasi pesan kesalahan jika disubmit tanpa memilih pengganti, dan memastikan fungsi API `assignSubstituteManager` dipanggil dengan parameter yang benar saat form dikirimkan.

**Alasan:** Sesuai keputusan analis pada C4 dan checklist test.ui, komponen UI penunjukan atasan pengganti harus diuji perilakunya saat menampilkan opsi dan saat mengirim data.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteForm } from "./leave-substitute-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstituteForm", () => {
  const managers = [
    { id: "e-budi", name: "Budi", role: "manager" as const },
    { id: "e-agus", name: "Agus", role: "manager" as const },
  ];
  const req = { id: "r1", employeeId: "e-budi" } as api.LeaveRequest;

  it("filters out the current manager from substitute options", () => {
    render(<LeaveSubstituteForm actorId="e-budi" request={req} managers={managers} onAssigned={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Budi" })).toBeNull();
    expect(screen.getByRole("option", { name: "Agus" })).toBeInTheDocument();
  });

  it("calls assignSubstituteManager API on submit", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ ok: true });
    const onAssigned = vi.fn();
    render(<LeaveSubstituteForm actorId="e-budi" request={req} managers={managers} onAssigned={onAssigned} />);

    await userEvent.selectOptions(screen.getByLabelText("Atasan Pengganti"), "e-agus");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan atasan tidak menampilkan atasan pemohon sendiri
- Form memanggil API assignSubstituteManager dengan ID pemohon, ID cuti, dan ID pengganti terpilih
- Callback onAssigned dipanggil setelah penunjukan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S20. Buat unit test komponen LeaveHRVerificationPanel

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · `LeaveHRVerificationPanelTest` · disimpulkan · 96%

Sumber: τ XOR-AND GW-LV-PEMOHON → GW-LV-SIAP-SPLIT

Bergantung pada: S14

Buat unit test Vitest untuk LeaveHRVerificationPanel. Menguji bahwa panel hanya menampilkan daftar pengajuan berstatus AWAITING_PARALLEL yang belum diverifikasi HRD, menguji validasi panjang catatan tidak melebihi 300 karakter, dan memverifikasi pemanggilan fungsi `verifyLeaveRequest` ketika tombol verifikasi diklik.

**Alasan:** Sesuai keputusan analis pada C5 dan checklist test.ui, antarmuka verifikasi HRD harus diuji kelayakan tampilan item dan aksi pengiriman data catatannya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRVerificationPanel", () => {
  const pendingReq: api.LeaveRequest = {
    id: "r-mgr",
    employeeId: "e-budi",
    employeeName: "Budi",
    startDate: "2026-11-20T00:00:00Z",
    endDate: "2026-11-22T00:00:00Z",
    days: 3,
    reason: "Urusan keluarga",
    status: "AWAITING_PARALLEL",
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("renders unverified requests and submits verification", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequest").mockResolvedValue({ ok: true });
    const onVerified = vi.fn();
    render(<LeaveHRVerificationPanel actorId="e-siti" requests={[pendingReq]} onVerified={onVerified} />);

    expect(screen.getByText(/Budi/)).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText(/Catatan HRD/), "Dokumen lengkap");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));

    expect(verifySpy).toHaveBeenCalledWith("e-siti", "r-mgr", "Dokumen lengkap");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Hanya permintaan berstatus AWAITING_PARALLEL dan belum diverifikasi yang tampil di panel
- Menampilkan pesan kosong jika tidak ada permintaan menunggu verifikasi HRD
- Tombol Verifikasi Cuti memicu pemanggilan verifyLeaveRequest dengan catatan yang diisi

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Perbarui unit test untuk otorisasi peninjauan dan peran baru

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui test suite LeaveReviewPanel untuk memverifikasi bahwa daftar peninjauan tidak menampilkan permohonan berstatus AWAITING_PARALLEL yang belum selesai paralelnya, dan hanya menerima status SUBMITTED atau AWAITING_REVIEW.

**Alasan:** Sesuai keputusan analis pada C6 dan checklist test.authz, perlu dipastikan batas kewenangan antara peran atasan (peninjauan) dan status permohonan dalam alur pengajuan cuti.

```tsx
it("does not list requests that are still in awaiting parallel state", () => {
  const parallelReq: api.LeaveRequest = {
    ...base,
    id: "r-par",
    status: "AWAITING_PARALLEL",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[parallelReq]} onDecided={vi.fn()} />);
  expect(screen.queryByRole("listitem")).toBeNull();
});
```

**Kriteria penerimaan:**

- Permintaan yang berstatus AWAITING_PARALLEL tidak dirender dalam daftar review panel
- Permintaan berstatus AWAITING_REVIEW milik orang lain dapat dirender dan disetujui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis dari data peran pengguna yang tersimpan di sistem, bukan berupa opsi input yang dipilih pengguna di layar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan dilakukan secara internal berdasarkan peran pemohon, sehingga API tidak menerima payload parameter keputusan baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S15, S16, S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan dilakukan secara otomatis oleh sistem berdasarkan profil atau peran pengguna yang sedang login/mengajukan cuti, bukan melalui input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Percabangan ini merupakan gateway eksklusif otomatis di sistem berdasarkan peran pemohon yang ada dalam sesi/token/data pengguna, bukan payload keputusan terpisah pada API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S15, S16, S17)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S15, S16, S17)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.ui`: ditangani (S19, S20)
- `STACK_FORMED:tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.existing`: ditangani (S15, S17, S18)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S16, S17, S18)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S9, S13)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S16, S17, S18, S20)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S20)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S21)

## Asumsi

- Peran pemohon diperiksa langsung dari profil/data aktor (RoleEmployee vs atasan/RoleManager) saat pengajuan dibuat.
- Cabang 'Tidak' melanjutkan alur langsung ke tahap peninjauan cuti seperti alur baseline (status SUBMITTED).
- Peran atasan pada domain dimodelkan oleh RoleManager ('manager') yang memetakan 'peran_pemohon == atasan'.
- Jika pemohon adalah karyawan biasa, permintaan langsung berada pada status SUBMITTED dan dapat langsung ditinjau oleh atasan seperti alur baseline.
- Peran HRD ('hrd') akan ditambahkan pada data karyawan/pengguna untuk memfasilitasi verifikasi cuti atasan.
- Daftar atasan yang dapat dipilih sebagai atasan pengganti diperoleh dari daftar karyawan dengan role 'manager'.
- Penunjukan atasan pengganti hanya dapat dilakukan oleh atasan yang bersangkutan untuk permintaan cutinya sendiri.
- Aktor HRD diidentifikasi melalui role 'hrd' pada data employees.
- Verifikasi HRD tidak menolak cuti melainkan menyetujui tahap verifikasi administratif dengan catatan opsional maksimal 300 karakter sebelum berlanjut ke peninjauan atasan.
- Peran baru HRD direpresentasikan dengan kode 'hrd' pada data pengguna/karyawan.

## Risiko

- Apakah atasan yang ditunjuk sebagai pengganti harus memiliki departemen atau tingkat jabatan yang sama dengan pemohon, ataukah cukup setiap pengguna yang memiliki role 'manager' selain dirinya sendiri?
- Apakah penolakan cuti oleh atasan di tahap akhir memerlukan atasan pengganti yang telah ditunjuk atau atasan asli pemohon yang bertindak sebagai reviewer?
- Diagram BPMN tidak menyebutkan apakah atasan pengganti yang ditunjuk harus memberikan persetujuan atau konfirmasi tersendiri sebelum review dilakukan, atau penunjukan langsung dianggap sah saat pemohon menyimpannya.
- BPMN tidak mengatur batas waktu penyelesaian cabang paralel, sehingga pengajuan cuti atasan berpotensi tertahan di status AWAITING_PARALLEL jika salah satu cabang belum diisi.
- Apakah pengguna dengan peran HRD juga diperbolehkan mengajukan cuti, dan jika ya, siapa atasan atau pihak yang meninjau cuti HRD tersebut?
- Jika urutan penyelesaian antara cabang 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' terjadi bersamaan secara konkurensi di database, pastikan optimis locking atau baris update atomic mencegah race condition saat mengubah status menjadi AWAITING_REVIEW.
- Kondisi perlombaan (race condition) saat cabang penunjukan atasan pengganti dan verifikasi HRD diselesaikan secara bersamaan; pastikan transaksi database dan pemeriksaan konvergensi status menangani concurrency dengan aman.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::AssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::AssignSubstitute`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstituteManager`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestAllowsManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelStackFlow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestEndpointsParallelStack`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 121555 tokens · 121 s
