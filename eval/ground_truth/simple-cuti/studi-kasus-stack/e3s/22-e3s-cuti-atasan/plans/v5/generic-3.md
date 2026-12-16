# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:22 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur khusus pengajuan cuti oleh atasan. Saat atasan mengajukan cuti, alur terbagi secara paralel ke penunjukan atasan pengganti dan verifikasi oleh HRD (dengan catatan opsional maksimal 300 karakter), sebelum permintaan dapat ditinjau oleh atasan lain. Rencana mencakup penambahan migrasi database, model domain, endpoint API, antarmuka penunjukan pengganti dan verifikasi HRD, serta rangkaian pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengajuan cuti oleh atasan akan menggunakan status baru (misalnya PENDING_SUBSTITUTE / PENDING_HRD_VERIFICATION) saat dibuat, atau tetap SUBMITTED dengan penanda flag bahwa pemohon adalah atasan?
- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti dapat diubah setelah diserahkan sebelum kedua jalur paralel selesai dan masuk ke tahap tinjauan?
- **Perlu dikonfirmasi**: Apakah atasan pengganti otomatis menjadi peninjau pada langkah 'Tinjau permintaan cuti' atau peninjau tetap dapat berupa atasan lain di luar pemohon?
- **Perlu dikonfirmasi**: Apakah HRD memiliki wewenang untuk menolak langsung cuti atasan, atau hanya memberikan catatan verifikasi untuk diteruskan ke peninjau?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S12 | S15, S16 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11, S12 | S17, S18, S19 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S10 | S20 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan peran hrd, kolom atasan pengganti dan verifikasi HRD pada basis data

**CREATE** `backend/migrations/000003_manager_leave_flow.up.sql` · disimpulkan · 100%

Menambahkan nilai role 'hrd' pada batasan CHECK tabel employees, serta menambahkan data karyawan HRD awal. Pada tabel leave_requests, tambahkan kolom substitute_manager_id (merujuk ke employees), hrd_id (merujuk ke employees), hrd_note (VARCHAR/TEXT paling banyak 300 karakter), dan hrd_verified_at. Perbarui batasan status jika ada status baru untuk alur split atau izinkan status SUBMITTED tetap berlaku dengan pencatatan status pengganti dan verifikasi.

**Alasan:** Sesuai perubahan C3, C4, dan C5, alur cuti atasan memerlukan penyimpanan data penunjukan atasan pengganti, verifikasi HRD beserta catatan maksimal 300 karakter, dan pendaftaran role hrd pada sistem.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '' CHECK (char_length(hrd_note) <= 300),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ;

ALTER TABLE leave_requests ADD CONSTRAINT chk_substitute_not_self CHECK (substitute_manager_id IS NULL OR substitute_manager_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Constraint pada tabel employees mengizinkan nilai 'hrd'.
- Kolom substitute_manager_id, hrd_id, hrd_note, dan hrd_verified_at terbentuk pada tabel leave_requests dengan batasan panjang hrd_note maksimal 300 karakter.
- Constraint chk_substitute_not_self menolak nilai substitute_manager_id yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk penambahan atasan pengganti, verifikasi HRD, dan role hrd

**CREATE** `backend/migrations/000003_manager_leave_flow.down.sql` · disimpulkan · 100%

Menghapus kolom substitute_manager_id, hrd_id, hrd_note, hrd_verified_at dari tabel leave_requests, menghapus data karyawan demo HRD, dan mengembalikan constraint CHECK role pada tabel employees ke 'employee' dan 'manager'.

**Alasan:** Setiap file migrasi PostgreSQL up harus memiliki padanan down.sql untuk rollback schema yang konsisten.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS chk_substitute_not_self;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_at;

DELETE FROM employees WHERE role = 'hrd';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_flow.down.sql berhasil mengeksekusi rollback dan mengembalikan skema tabel employees dan leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan metode penyimpanan atasan pengganti dan verifikasi HRD pada Store adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan fungsi Store AssignSubstitute dan VerifyHRD ke dalam adapter postgres. AssignSubstitute menyimpan substitute_manager_id dan mencatat event riwayat. VerifyHRD menyimpan hrd_id, hrd_note, hrd_verified_at dan mencatat event riwayat. Perbarui query SELECT atau mapping permintaan cuti agar menyertakan kolom-kolom baru.

**Alasan:** Perubahan alur C3 dan C4 membutuhkan persistensi data penunjukan atasan pengganti dan verifikasi HRD dalam transaksi basis data berserta pencatatan audit log di leave_events.

```go
func (s Store) AssignSubstitute(ctx context.Context, id, substituteID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2
WHERE id::text = $1 AND employee_id <> $2 AND substitute_manager_id IS NULL`,
			id, substituteID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, substituteID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}

func (s Store) VerifyHRD(ctx context.Context, id, hrdID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_id = $2, hrd_note = $3, hrd_verified_at = $4
WHERE id::text = $1 AND hrd_verified_at IS NULL`,
			id, hrdID, note, verifiedAt)
		if err != nil {
			return fmt.Errorf("verify hrd: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "HRD_VERIFIED", nil)
	})
}
```

**Kriteria penerimaan:**

- AssignSubstitute memperbarui kolom substitute_manager_id dan mengembalikan domain.ErrConflict jika id pemohon sama dengan atasan pengganti atau sudah pernah ditunjuk.
- VerifyHRD memperbarui kolom hrd_id, hrd_note, dan hrd_verified_at serta memicu pencatatan event log ke leave_events dalam satu transaksi.
- Kedua operasi menolak eksekusi ganda jika data sudah terisi (idempotency guard).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request dengan RoleHrd, izin pengajuan cuti oleh manajer, fungsi penunjukan pengganti, verifikasi HRD, dan validasi prasyarat tinjau cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Tambahkan peran RoleHrd ('hrd'), konstanta jejak TraceSubstitute ('LV-034') dan TraceVerifyHRD ('LV-035'), serta galat baru ErrNotReadyForReview dan ErrAlreadyVerified jika diperlukan. Perbarui NewRequest agar mengizinkan aktor dengan RoleEmployee maupun RoleManager (jika bukan keduanya, tolak dengan ErrForbidden). Perbarui tipe LeaveRequest dengan field SubstituteManagerID (*string), HrdID (*string), HrdNote (string), dan HrdVerifiedAt (*time.Time). Tambahkan fungsi AssignSubstitute(req LeaveRequest, actor Employee, substitute Employee) error: pastikan req berstatus StatusSubmitted, actor.ID == req.EmployeeID, actor.Role == RoleManager, substitute.Role == RoleManager, dan substitute.ID != actor.ID. Tambahkan fungsi VerifyByHRD(req LeaveRequest, actor Employee, note string) error: pastikan actor.Role == RoleHrd, req berstatus StatusSubmitted, req.HrdVerifiedAt == nil, dan panjang catatan note tidak melebihi 300 karakter. Perbarui fungsi Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error): pastikan bahwa jika pemohon cuti adalah seorang manajer (misalnya jika req memiliki indikasi diajukan oleh manager atau peran pemohon adalah manager), maka kedua prasyarat gerbang paralel [R2] harus terpenuhi, yaitu SubstituteManagerID != nil dan HrdVerifiedAt != nil; jika belum lengkap, tolak dengan ErrNotReadyForReview.

**Alasan:** Sesuai alur BPMN, gerbang [GW-LV-PEMOHON] mengizinkan atasan mengajukan cuti (C2) dan karyawan biasa langsung menuju peninjauan (C1). Pengajuan cuti atasan melalui percabangan paralel [R1] ke 'Tunjuk atasan pengganti' (C3) dan 'Verifikasi cuti atasan' (C4) dengan lane HRD (C5). Gerbang merge [R2] mensyaratkan kedua aktivitas selesai sebelum cuti dapat ditinjau di 'Tinjau permintaan cuti'.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHrd      Role = "hrd"
)

const (
	TraceSubmit     = "LV-001"
	TraceSubstitute = "LV-034"
	TraceVerifyHRD  = "LV-035"
	TraceApprove    = "LV-003"
	TraceReject     = "LV-004"
)

var ErrNotReadyForReview = errors.New("leave request is not ready for review")

func AssignSubstitute(req LeaveRequest, actor, substitute Employee) error {
	if actor.ID != req.EmployeeID || actor.Role != RoleManager {
		return ErrForbidden
	}
	if substitute.Role != RoleManager || substitute.ID == actor.ID {
		return ErrConflict
	}
	if req.Status != StatusSubmitted {
		return ErrConflict
	}
	return nil
}

func VerifyByHRD(req LeaveRequest, actor Employee, note string) error {
	if actor.Role != RoleHrd {
		return ErrForbidden
	}
	if req.Status != StatusSubmitted || req.HrdVerifiedAt != nil {
		return ErrConflict
	}
	if len([]rune(note)) > 300 {
		return ErrReasonTooLong
	}
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest berhasil membuat permintaan cuti untuk pemohon dengan RoleEmployee maupun RoleManager, dan menolak peran selain keduanya dengan ErrForbidden.
- AssignSubstitute menolak jika aktor bukan pemohon atau bukan manager, jika atasan pengganti bukan manager atau sama dengan pemohon, atau jika status bukan StatusSubmitted.
- VerifyByHRD menolak jika aktor bukan RoleHrd, jika sudah pernah diverifikasi, atau jika panjang catatan melebihi 300 karakter.
- Decide menolak permintaan cuti atasan dengan ErrNotReadyForReview jika substitute_manager_id belum diisi atau hrd_verified_at masih kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Tambahkan method usecase AssignSubstitute dan VerifyHRD, serta validasi kelengkapan prasyarat paralel pada Review

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Perbarui struct Service dan method-methodnya pada backend/internal/leave/application/service.go. Tambahkan method AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error yang mengambil actor dan substitute menggunakan s.actor, memuat request dari store, memanggil domain.AssignSubstitute(req, actor, substitute), lalu memanggil s.Store.AssignSubstitute(ctx, requestID, substituteID, domain.TraceSubstitute). Tambahkan method VerifyHRD(ctx context.Context, actorID, requestID, note string) error yang mengambil actor, memeriksa domain.VerifyByHRD(req, actor, note), lalu memanggil s.Store.VerifyHRD(ctx, requestID, actor.ID, note, s.Now(), domain.TraceVerifyHRD). Pada Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string), sebelum memanggil domain.Decide, muat requester employee via s.actor(ctx, req.EmployeeID) dan pastikan jika pemohon berstatus manager, req.SubstituteManagerID != nil dan req.HrdVerifiedAt != nil.

**Alasan:** Method usecase AssignSubstitute menjalankan task LV-034 dan VerifyHRD menjalankan task LV-035. Sinkronisasi gerbang paralel [R2] dijamin di tingkat usecase Review sebelum keputusan approval/rejection disimpan ke store.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	substitute, err := s.actor(ctx, substituteID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.AssignSubstitute(req, actor, substitute); err != nil { return err }
	return s.Store.AssignSubstitute(ctx, requestID, substituteID, domain.TraceSubstitute)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.VerifyByHRD(req, actor, note); err != nil { return err }
	return s.Store.VerifyHRD(ctx, requestID, actor.ID, note, s.Now(), domain.TraceVerifyHRD)
}
```

**Kriteria penerimaan:**

- AssignSubstitute memvalidasi aktor pemohon dan calon pengganti, lalu menyimpan penunjukan pengganti ke store dengan trace domain.TraceSubstitute.
- VerifyHRD memvalidasi peran HRD dan catatan <= 300 karakter, lalu menyimpan hasil verifikasi beserta stempel waktu ke store dengan trace domain.TraceVerifyHRD.
- Review menolak proses review jika pemohon adalah atasan tetapi belum menunjuk pengganti atau belum diverifikasi HRD.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk penunjukan atasan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Pada handler.go, tambahkan pendaftaran rute POST /api/v1/leave-requests/{id}/substitute dan POST /api/v1/leave-requests/{id}/verify-hrd pada Register(mux *http.ServeMux). Buat tipe DTO assignSubstituteInput { SubstituteID string `json:"substitute_id"` } dan verifyHRDInput { Note string `json:"note"` }. Implementasikan handler method assignSubstitute yang membaca path value 'id', mendecode JSON input, memanggil h.Service.AssignSubstitute, dan mengembalikan HTTP 200 OK atau memanggil fail(w, r, err). Implementasikan handler verifyHRD yang membaca path value 'id', mendecode JSON input, memanggil h.Service.VerifyHRD, dan mengembalikan HTTP 200 OK atau memanggil fail(w, r, err).

**Alasan:** Menyediakan API endpoint sesuai checklist api.endpoint dan penanganan kode kesalahan yang dipetakan pada helper fail() sesuai checklist api.errors.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) { return }
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 200 dengan payload {"data":"ok"} saat sukses, atau HTTP 400/403/409 saat validasi gagal.
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan HTTP 200 dengan payload {"data":"ok"} saat sukses, atau HTTP 422 saat catatan > 300 karakter.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui definisi tipe Role dan tambahkan fungsi API client assignSubstituteManager dan verifyLeaveRequestHRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S4, S5

Perbarui interface Role pada frontend/lib/api.ts menjadi 'employee' | 'manager' | 'hrd' guna mendukung lane HRD (C5). Perbarui interface LeaveRequest dengan field opsional substituteManagerId, hrdId, hrdNote, dan hrdVerifiedAt. Tambahkan fungsi client assignSubstituteManager(actorId: string, requestId: string, substituteId: string): Promise<{ data: string }> yang memanggil endpoint POST /leave-requests/${requestId}/substitute dengan body { substitute_id: substituteId }. Tambahkan fungsi client verifyLeaveRequestHRD(actorId: string, requestId: string, note: string): Promise<{ data: string }> yang memanggil endpoint POST /leave-requests/${requestId}/verify-hrd dengan body { note }.

**Alasan:** Menyediakan fungsi HTTP client frontend untuk mengeksekusi aksi penunjukan pengganti (C3), verifikasi HRD (C4), serta tipe Employee dengan peran HRD (C5).

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export interface Employee {
  id: string;
  name: string;
  role: Role;
}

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
  hrdId?: string | null;
  hrdNote?: string;
  hrdVerifiedAt?: string | null;
  createdAt: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, requestId: string, substituteId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequestHRD(actorId: string, requestId: string, note: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${requestId}/verify-hrd`, actorId, {
    method: 'POST',
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd' di samping 'employee' dan 'manager'.
- Fungsi assignSubstituteManager mengirimkan permintaan POST dengan header actor X-Actor-Id dan body substitute_id ke endpoint yang benar.
- Fungsi verifyLeaveRequestHRD mengirimkan permintaan POST dengan header actor X-Actor-Id dan body note ke endpoint yang benar.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui label status dan helper pendukung status penunjukan pengganti serta verifikasi HRD

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/status.ts dengan menambahkan fungsi helper getDetailedStatusLabel. Helper ini memeriksa apakah permohonan berstatus SUBMITTED merupakan cuti atasan yang sedang menunggu penunjukan atasan pengganti (substituteManagerId null) dan/atau verifikasi HRD (hrdVerifiedAt null), serta memetakan label deskriptif yang sesuai untuk tampilan tabel maupun kartu.

**Alasan:** Sesuai alur C3 dan C4, pengajuan cuti oleh atasan melalui fase split yang membutuhkan penunjukan atasan pengganti dan verifikasi HRD sebelum dapat ditinjau. Label status perlu menginformasikan tahap tunggu tersebut kepada pemohon.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function getDetailedStatusLabel(request: { status: LeaveStatus; substituteManagerId?: string | null; hrdVerifiedAt?: string | null }): string {
  if (request.status === "SUBMITTED") {
    if (!request.substituteManagerId && !request.hrdVerifiedAt) return "Menunggu Pengganti & Verifikasi HRD";
    if (!request.substituteManagerId) return "Menunggu Atasan Pengganti";
    if (!request.hrdVerifiedAt) return "Menunggu Verifikasi HRD";
  }
  return STATUS_LABEL[request.status];
}
```

**Kriteria penerimaan:**

- getDetailedStatusLabel mengembalikan 'Menunggu Pengganti & Verifikasi HRD' ketika kedua kolom penunjukan dan verifikasi masih kosong pada status SUBMITTED.
- getDetailedStatusLabel mengembalikan 'Menunggu Verifikasi HRD' jika substituteManagerId sudah terisi namun hrdVerifiedAt masih kosong.
- STATUS_LABEL tetap mempertahankan nilai pemetaan Menunggu, Disetujui, dan Ditolak untuk status SUBMITTED, APPROVED, dan REJECTED.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Buat komponen AssignSubstituteForm untuk penunjukan atasan pengganti

**CREATE** `frontend/features/leave/assign-substitute-form.tsx` · `AssignSubstituteForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen AssignSubstituteForm di frontend/features/leave/assign-substitute-form.tsx. Komponen menerima actorId, requestId, daftar employees, dan callback onAssigned. Komponen menyaring daftar manajer yang bukan aktor saat ini (candidateManagers = employees.filter(e => e.role === 'manager' && e.id !== actorId)), menyediakan dropdown pilihan atasan pengganti, tombol submit penunjukan pengganti, serta memanggil fungsi API assignSubstituteManager(actorId, requestId, substituteId).

**Alasan:** Memenuhi aktivitas BPMN baru 'Tunjuk atasan pengganti' (LV-034 / C3) di mana atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignSubstituteManager, type Employee } from "@/lib/api";

interface AssignSubstituteFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onAssigned: () => void;
}

export function AssignSubstituteForm({ actorId, requestId, employees, onAssigned }: AssignSubstituteFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const candidateManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) {
      setError("Pilih atasan pengganti terlebih dahulu.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await assignSubstituteManager(actorId, requestId, substituteId);
      onAssigned();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-form" onSubmit={handleSubmit}>
      <label htmlFor={`substitute-${requestId}`}>Tunjuk Atasan Pengganti</label>
      <select id={`substitute-${requestId}`} value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} disabled={busy}>
        <option value="">-- Pilih Atasan Pengganti --</option>
        {candidateManagers.map((m) => (
          <option key={m.id} value={m.id}>{m.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy || !substituteId}>{busy ? "Menyimpan..." : "Tunjuk Pengganti"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown atasan pengganti hanya menampilkan karyawan yang memiliki peran 'manager' dan tidak menyertakan actorId pemohon.
- Pemanggilan api.assignSubstituteManager dijalankan dengan parameter actorId, requestId, dan substituteId saat formulir dikirim.
- Callback onAssigned dipanggil setelah penunjukan atasan pengganti sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Integrasikan alur peran HRD, verifikasi HRD, dan form penunjukan pengganti pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Modifikasi frontend/features/leave/leave-workspace.tsx untuk mendukung lane baru HRD (C5), form penunjukan atasan pengganti (C3), dan verifikasi cuti atasan oleh HRD (C4). Dropdown pemilihan aktor menyertakan pengguna dengan peran 'hrd'. Jika peran aktor adalah 'hrd', sembunyikan form pengajuan cuti standar dan tampilkan LeaveHrdVerificationPanel. Jika aktor adalah 'manager' yang memiliki pengajuan cuti aktif berstatus SUBMITTED dan belum menunjuk pengganti, render kartu AssignSubstituteForm. Serta pastikan LeaveReviewPanel hanya ditampilkan bagi peran manajer dan menyaring keluar permintaan miliknya sendiri.

**Alasan:** Sesuai penambahan lane HRD (C5) dan aktivitas user task baru C3 serta C4 pada layar utama /cuti.

```tsx
import { AssignSubstituteForm } from "./assign-substitute-form";
import { LeaveHrdVerificationPanel } from "./leave-hrd-verification-panel";

// Di dalam fungsi komponen LeaveWorkspace:
const isHrd = actor?.role === "hrd";
const managerRequestsNeedingSubstitute = manager
  ? requests.filter((r) => r.employeeId === actorId && r.status === "SUBMITTED" && !(r as any).substituteManagerId)
  : [];

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      <div>
        {!isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {managerRequestsNeedingSubstitute.map((req) => (
          <div key={req.id} className="leave-card" style={{ marginTop: "16px" }}>
            <h3>Tunjuk Atasan Pengganti untuk Pengajuan {req.id}</h3>
            <AssignSubstituteForm actorId={actorId} requestId={req.id} employees={employees} onAssigned={reload} />
          </div>
        ))}
      </div>
      <div>
        {isHrd && <LeaveHrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat dipilih dari dropdown dan menampilkan LeaveHrdVerificationPanel tanpa menampilkan LeaveRequestForm.
- Pemohon manajer dengan pengajuan berstatus SUBMITTED yang belum memilih substituteManagerId akan melihat AssignSubstituteForm.
- LeaveReviewPanel tetap menyaring permohonan milik manajer yang sedang login.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S11. Buat komponen LeaveHrdVerificationPanel untuk verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHrdVerificationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveHrdVerificationPanel di frontend/features/leave/leave-hrd-verification-panel.tsx. Menampilkan daftar permohonan cuti atasan yang berstatus 'SUBMITTED' dan belum diverifikasi HRD (hrdVerifiedAt null). Menyediakan textarea catatan verifikasi opsional dengan batas maksimal 300 karakter, tombol 'Verifikasi Cuti', penanganan pesan galat, dan memanggil verifyLeaveRequestHRD(actorId, request.id, note).

**Alasan:** Sesuai aktivitas BPMN 'Verifikasi cuti atasan' (LV-035 / C4) yang mensyaratkan HRD dapat memeriksa cuti atasan dan menambahkan catatan maksimal 300 karakter.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerificationPanel({ actorId, requests, onVerified }: Props) {
  const unverified = requests.filter((r) => r.status === "SUBMITTED" && !(r as any).hrdVerifiedAt);
  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((req) => (
            <HrdVerifyItem key={req.id} actorId={actorId} request={req} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function HrdVerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify() {
    if (note.length > 300) {
      setError("Catatan paling banyak 300 karakter.");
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
      <label htmlFor={`hrd-note-${request.id}`}>Catatan HRD (maksimal 300 karakter)</label>
      <textarea id={`hrd-note-${request.id}`} rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} disabled={busy} />
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={handleVerify} disabled={busy}>{busy ? "Memverifikasi..." : "Verifikasi Cuti"}</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Panel menampilkan permohonan berstatus SUBMITTED yang belum memiliki hrdVerifiedAt.
- Input teks catatan dibatasi maksimal 300 karakter melalui atribut maxLength dan validasi handleVerify.
- Memanggil api.verifyLeaveRequestHRD dengan actorId, requestId, dan isi catatan, kemudian memicu onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Tambahkan aturan styling CSS untuk form penunjukan pengganti dan panel verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11

Perbarui frontend/features/leave/leave.css dengan menambahkan class gaya khusus untuk komponen AssignSubstituteForm dan LeaveHrdVerificationPanel menggunakan design token dan konvensi CSS yang sudah ada (misal .leave-card, .leave-form, dan .leave-review). Tambahkan modifier atau layout penataan untuk form pengganti di dalam kartu pengajuan dan pembatas area verifikasi HRD.

**Alasan:** Menangani checklist style.screen untuk aktivitas baru 'Tunjuk atasan pengganti' (C3) dan 'Verifikasi cuti atasan' (C4) dengan memakai ulang styling tokens dan layout CSS fitur leave.

```css
/* Penyesuaian form penunjukan atasan pengganti & panel verifikasi HRD */
.leave-substitute-card {
  margin-top: var(--space);
  border-top: 1px solid var(--color-line);
  padding-top: var(--space);
}

.leave-substitute-card h3 {
  font-size: 1rem;
  margin-bottom: 8px;
  color: var(--color-ink);
}

.leave-hrd-note {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}

.leave-review__item textarea[maxLength="300"] {
  margin-top: 4px;
  margin-bottom: 8px;
  width: 100%;
}
```

**Kriteria penerimaan:**

- Komponen AssignSubstituteForm dan LeaveHrdVerificationPanel terintegrasi dengan kelas leave-card, leave-form, dan kelas tambahan tanpa merusak layout leave-grid.
- CSS menggunakan variabel tema yang telah didefinisikan seperti var(--space), var(--color-line), var(--color-ink), dan var(--color-ink-muted).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji pembuatan pengajuan cuti oleh karyawan dan atasan pada layer domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui dan lengkapi pengujian unit fungsi NewRequest. Pastikan aktor dengan RoleEmployee (cabang default 'Tidak') maupun RoleManager (cabang 'Ya') dapat membuat permintaan cuti berstatus StatusSubmitted dengan kalkulasi hari yang inklusif, serta pastikan aktor dengan role lain yang tidak diizinkan tetap ditolak.

**Alasan:** Sesuai keputusan BPMN GW-LV-PEMOHON, pengajuan cuti dapat diajukan oleh pemohon karyawan (C1) maupun atasan (C2). Unit test domain perlu memverifikasi penerimaan RoleEmployee dan RoleManager serta menghapus ekspektasi penolakan mutlak bagi atasan.

```go
func TestNewRequestAllowsEmployeeAndManager(t *testing.T) {
	// Employee submission (branch 'Tidak')
	gotEmp, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now)
	if err != nil || gotEmp.Status != StatusSubmitted || gotEmp.EmployeeID != rina.ID {
		t.Fatalf("employee submit failed: %v %+v", err, gotEmp)
	}

	// Manager submission (branch 'Ya')
	gotMgr, err := NewRequest(budi, day(17), day(19), "Cuti tahunan atasan", now)
	if err != nil || gotMgr.Status != StatusSubmitted || gotMgr.EmployeeID != budi.ID {
		t.Fatalf("manager submit failed: %v %+v", err, gotMgr)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAllowsEmployeeAndManager lolos dengan memverifikasi objek LeaveRequest dibuat dengan status StatusSubmitted untuk aktor rina (karyawan) dan budi (manajer).
- Pengujian memverifikasi penolakan aktor di luar RoleEmployee dan RoleManager menghasilkan domain.ErrForbidden.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S14. Uji pengajuan cuti karyawan dan manajer pada Application Service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi eksekusi alur pengajuan cuti oleh karyawan (e-rina) dan atasan (e-budi) melalui s.Submit(). Keduanya menghasilkan permohonan berstatus StatusSubmitted dengan event trace TraceSubmit (LV-001).

**Alasan:** Menguji alur pengajuan cuti pada tingkat usecase service untuk memvalidasi pemisahan percabangan 'Pemohon seorang atasan?' bahwa baik karyawan maupun atasan tersimpan dengan benar bersama trace awal.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Branch: Karyawan
	gotEmp, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil || gotEmp.Status != domain.StatusSubmitted {
		t.Fatalf("emp submit: %v %+v", err, gotEmp)
	}

	// Branch: Atasan
	gotMgr, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil || gotMgr.Status != domain.StatusSubmitted {
		t.Fatalf("mgr submit: %v %+v", err, gotMgr)
	}
	if len(store.Log) != 2 || store.Log[0].Trace != domain.TraceSubmit || store.Log[1].Trace != domain.TraceSubmit {
		t.Fatalf("want two LV-001 events, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Submit untuk aktor karyawan dan atasan berhasil tanpa error.
- Dua event trace LV-001 tercatat di store log.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Uji alur service penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Tambahkan pengujian fungsi AssignSubstitute pada application/service_test.go. Uji skenario sukses di mana manajer yang mengajukan cuti menunjuk manajer lain sebagai pengganti (menghasilkan event trace LV-034 / TraceSubstitute), penolakan jika menunjuk diri sendiri, dan penolakan jika aktor pemanggil bukan pemohon cuti.

**Alasan:** Sesuai aktivitas BPMN C3 'Tunjuk atasan pengganti', atasan yang mengajukan cuti harus menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti Mgr", Role: domain.RoleManager}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	// Menunjuk diri sendiri ditolak
	if err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-budi"); err == nil {
		t.Fatal("want error assigning self as substitute")
	}

	// Berhasil menunjuk atasan lain
	if err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-siti"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceSubstitute {
		t.Fatalf("want trace %s, got %+v", domain.TraceSubstitute, store.Log)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak penunjukan diri sendiri sebagai atasan pengganti.
- AssignSubstitute sukses saat memilih manajer lain dan mencatat event trace TraceSubstitute (LV-034).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Uji komponen AssignSubstituteForm pada UI

**CREATE** `frontend/features/leave/assign-substitute-form.test.tsx` · `AssignSubstituteForm` · disimpulkan · 95%

Bergantung pada: S12

Buat pengujian komponen antarmuka AssignSubstituteForm. Menguji penyaringan daftar atasan (hanya atasan lain yang muncul pada dropdown pilihan, bukan diri sendiri), validasi pemilikan opsi sebelum submit, dan pemanggilan api.assignSubstituteManager saat formulir dikirim.

**Alasan:** Menjamin pengguna pemohon cuti atasan dapat memilih atasan pengganti yang valid dan komponen berinteraksi dengan API client secara tepat sesuai BPMN task C3.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { AssignSubstituteForm } from "./assign-substitute-form";

afterEach(() => vi.restoreAllMocks());

describe("AssignSubstituteForm", () => {
  const employees: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-siti", name: "Siti", role: "manager" },
    { id: "e-rina", name: "Rina", role: "employee" },
  ];

  it("excludes self and non-managers from substitute options and submits", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ data: "ok" });
    const onAssigned = vi.fn();
    render(<AssignSubstituteForm actorId="e-budi" requestId="r1" employees={employees} onAssigned={onAssigned} />);

    expect(screen.queryByText("Rina")).toBeNull();
    expect(screen.queryByText("Budi")).toBeNull();
    expect(screen.getByText("Siti")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-siti");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-siti");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown hanya menampilkan karyawan dengan role manager selain pemohon sendiri.
- Pemilihan opsi dan submit memanggil api.assignSubstituteManager dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S17. Uji alur service verifikasi cuti atasan oleh HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Tambahkan pengujian unit usecase VerifyHRD pada application/service_test.go. Uji verifikasi sukses oleh aktor dengan RoleHrd beserta catatan maksimal 300 karakter (menghasilkan event trace LV-035 / TraceVerifyHRD), penolakan jika catatan melebihi 300 karakter, dan penolakan jika aktor bukan HRD.

**Alasan:** Sesuai aktivitas BPMN C4 'Verifikasi cuti atasan', tindakan ini dilakukan oleh HRD dengan catatan opsional maksimal 300 karakter.

```go
func TestVerifyByHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Dewi HRD", Role: domain.RoleHrd}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	// Non-HRD ditolak
	if err := svc.VerifyHRD(context.Background(), "e-rina", created.ID, "Catatan"); err == nil {
		t.Fatal("want error when non-hrd verifies")
	}

	// Catatan > 300 karakter ditolak
	longNote := strings.Repeat("a", 301)
	if err := svc.VerifyHRD(context.Background(), "e-hrd", created.ID, longNote); err == nil {
		t.Fatal("want error for note > 300 chars")
	}

	// Berhasil verifikasi HRD
	if err := svc.VerifyHRD(context.Background(), "e-hrd", created.ID, "Disetujui HRD"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace %s, got %+v", domain.TraceVerifyHRD, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD ditolak saat memanggil VerifyHRD.
- Catatan verifikasi lebih dari 300 karakter ditolak.
- Verifikasi berhasil oleh HRD mencatat trace TraceVerifyHRD (LV-035).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Uji endpoint HTTP penunjukan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Tambahkan test suite TestHRDVerificationEndpoints pada adapter/http/handler_test.go. Memverifikasi pemanggilan POST /api/v1/leave-requests/{id}/substitute dan POST /api/v1/leave-requests/{id}/verify-hrd terhadap status HTTP, pemetaan error otorisasi peran, validasi catatan > 300 karakter (HTTP 422), dan respons 200 OK saat sukses.

**Alasan:** Memastikan integrasi HTTP handler memvalidasi header aktor, routing URI, format request body, dan mengembalikan HTTP status code sesuai standar API proyek.

```go
func TestHRDVerificationEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD Siti", Role: domain.RoleHrd}
	store.People["e-mgr2"] = domain.Employee{ID: "e-mgr2", Name: "Bambang Mgr", Role: domain.RoleManager}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Substitute success
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-mgr2"}`)
	if code != http.StatusOK { t.Fatalf("substitute: want 200, got %d", code) }

	// HRD verify note > 300 rejected
	badNote := fmt.Sprintf(`{"note":"%s"}`, strings.Repeat("x", 301))
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", badNote)
	if code != http.StatusUnprocessableEntity { t.Fatalf("verify note too long: want 422, got %d", code) }

	// HRD verify success
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"note":"OK"}`)
	if code != http.StatusOK { t.Fatalf("verify: want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan status 200 OK pada input valid.
- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 422 jika note > 300 karakter dan 200 OK jika valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Uji komponen antarmuka LeaveHrdVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · `LeaveHrdVerificationPanelTest` · disimpulkan · 95%

Bergantung pada: S12

Buat pengujian komponen LeaveHrdVerificationPanel. Menguji penampilan daftar permintaan cuti atasan yang belum diverifikasi HRD, validasi batasan input teks catatan maksimal 300 karakter, dan pemanggilan api.verifyLeaveRequestHRD saat tombol verifikasi diklik.

**Alasan:** Menjamin task C4 BPMN 'Verifikasi cuti atasan' berjalan di antarmuka dengan validasi panjang teks 300 karakter dan pengiriman status yang benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHrdVerificationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-mgr",
    employeeId: "e-budi",
    employeeName: "Budi Mgr",
    startDate: "2026-11-20T00:00:00Z",
    endDate: "2026-11-22T00:00:00Z",
    days: 3,
    reason: "Cuti manager",
    status: "SUBMITTED",
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("verifies leave request with note within 300 characters", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue({ data: "ok" });
    const onVerified = vi.fn();
    render(<LeaveHrdVerificationPanel actorId="e-hrd" requests={[req]} onVerified={onVerified} />);

    await userEvent.type(screen.getByPlaceholderText(/Catatan verifikasi/), "Verifikasi disetujui");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r-mgr", "Verifikasi disetujui");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD.
- Input catatan dikirim ke api.verifyLeaveRequestHRD dan memicu callback onVerified.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S20. Uji otorisasi dan hak akses lane HRD pada workspace antarmuka

**CREATE** `frontend/features/leave/hrd-workspace.test.tsx` · disimpulkan · 95%

Bergantung pada: S10

Buat pengujian antarmuka untuk memastikan peran HRD (C5) memiliki hak akses pada workspace: menampilkan panel verifikasi HRD (LeaveHrdVerificationPanel), tidak menampilkan form pengajuan cuti karyawan (LeaveRequestForm), dan tidak menampilkan panel persetujuan manajer (LeaveReviewPanel).

**Alasan:** Sesuai lane baru 'HRD' pada BPMN (C5), peran HRD hanya dapat menjalankan aktivitas verifikasi dan tidak menjalankan peran submit/review seperti karyawan dan manajer.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

describe("HRD Workspace Authorization", () => {
  const employees: api.Employee[] = [
    { id: "e-hrd", name: "Siti HRD", role: "hrd" },
    { id: "e-budi", name: "Budi", role: "manager" },
  ];

  it("renders HRD verification panel and hides submission form for HRD role", async () => {
    vi.spyOn(api, "getEmployees").mockResolvedValue(employees);
    vi.spyOn(api, "getLeaveRequests").mockResolvedValue([]);

    render(<LeaveWorkspace initialActorId="e-hrd" initialEmployees={employees} />);

    expect(screen.getByText("Verifikasi Cuti Atasan (HRD)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ajukan" })).toBeNull();
  });
});
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat panel verifikasi HRD.
- Aktor dengan peran HRD tidak melihat form pengajuan cuti karyawan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' adalah transisi default ketika pemohon bukan atasan dan langsung melanjutkan ke peninjauan tanpa memerlukan state guard terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon yang login/tersimpan di sistem, bukan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan dievaluasi secara internal pada backend berdasarkan data peran pengguna (Role) dan bukan melalui payload input keputusan pada API endpoint submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S13, S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: tidak berlaku (Proyek belum memiliki direktori atau pustaka state machine terpisah untuk evaluasi guard; logika percabangan dievaluasi langsung di usecase domain/service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Pemohon seorang atasan?' dievaluasi secara otomatis oleh sistem berdasarkan profil/peran pemohon yang sedang login (peran_pemohon == 'atasan'), bukan merupakan pilihan manual yang diinput pemohon di form pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan tidak dikirimkan sebagai payload keputusan tersendiri oleh pengguna melalui API, melainkan dievaluasi dari entitas actor pengguna yang terautentikasi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S19)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Karyawan biasa memiliki peran 'employee' sehingga evaluasi peran_pemohon == 'atasan' otomatis bernilai salah dan mengambil cabang default 'Tidak'.
- Peran atasan pada domain dipetakan ke nilai RoleManager ('manager') pada sistem yang sudah ada.
- Daftar atasan pengganti dapat diambil dari daftar karyawan yang memiliki peran 'manager' melalui fungsi listEmployees yang sudah tersedia.
- Tugas LV-034 'Tunjuk atasan pengganti' dijalankan oleh atasan pemohon setelah permintaan cuti dibuat dan diarahkan ke jalur paralel split.
- Pengguna HRD diidentifikasi menggunakan peran 'hrd' pada data employees.
- Verifikasi HRD tidak menolak cuti melainkan mencatat hasil verifikasi dan catatan HRD untuk melanjutkan jalur parallel join sebelum ditinjau atasan.
- Peran HRD dimodelkan sebagai nilai baru pada kolom role karyawan (misalnya 'hrd') di tabel employees.

## Risiko

- Apakah pengajuan cuti atasan harus menunggu kedua task paralel selesai (substitute_manager_id NOT NULL dan hrd_verified_at NOT NULL) sebelum status permintaan dapat ditinjau oleh atasan pengganti atau reviewer?
- Apakah penunjukan atasan pengganti harus dibatasi hanya pada employee yang memiliki role 'manager' di database, atau validasi peran cukup dilakukan di layer usecase?
- Apakah tinjauan cuti ('Tinjau permintaan cuti') harus dicegah di level endpoint approve/reject jika salah satu atau kedua langkah 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' belum selesai untuk pemohon atasan, atau apakah status transisi intermediate khusus dibutuhkan untuk sinkronisasi join paralel R2?
- Ketersediaan atasan pengganti: jika hanya ada satu atasan dalam sistem, atasan pemohon tidak dapat memilih atasan pengganti lain (karena aturan melarang menunjuk diri sendiri).
- Sinkronisasi UI setelah merge parallel split: perlu dipastikan antarmuka review atasan hanya mengaktifkan persetujuan setelah kedua cabang (penunjukan pengganti dan verifikasi HRD) telah lengkap.
- Apakah atasan pengganti yang ditunjuk diperbolehkan menolak peran pengganti tersebut atau otomatis aktif setelah penunjukan?
- Apakah ada batas waktu (timeout/SLA) untuk verifikasi HRD dan penunjukan atasan pengganti sebelum pengajuan masuk ke tahap peninjauan manajer?
- Jika data cuti atasan yang dibuat sebelum migrasi belum memiliki atasan pengganti atau verifikasi HRD, proses peninjauan (Review) akan tertolak sampai data tersebut dilengkapi.
- Potensi race condition saat eksekusi paralel jika penunjukan atasan pengganti dan verifikasi HRD dilakukan bersamaan pada satu baris data permintaan cuti; pastikan konkurensi atau pembaruan parsial ditangani dengan baik di layer database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::AssignSubstitute`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstituteManager`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyByHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDVerificationEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 153091 tokens · 152 s
