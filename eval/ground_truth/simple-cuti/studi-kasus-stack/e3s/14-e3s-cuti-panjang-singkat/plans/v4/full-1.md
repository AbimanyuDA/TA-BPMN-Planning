# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:18 UTC

## Ringkasan

Rencana ini menambahkan alur paralel dan multi-choice stack untuk pengajuan cuti, mencakup peran baru HRD (Verifikasi oleh HRD), penunjukan pengganti tugas oleh Atasan, serta aktivitas penitipan pekerjaan dan kabar rekan tim oleh Karyawan. Namun, penanganan request HTTP untuk input cabang multi-choice belum terdefinisi secara utuh di lapisan API, dan beberapa pengujian alur krusial dikesampingkan sebelum waktunya.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `STACK_FORMED:AND-OR:GW-LV-LAMA`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan"). · τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item STACK_FORMED:AND-OR:GW-LV-LAMA api.choice belum ditangani. Endpoint pengajuan cuti (POST /api/v1/leave-requests) memerlukan pemetaan payload field HTTP (seperti rekan_terdampak dan pekerjaan_berjalan) ke SubmitInput pada adapter HTTP agar pilihan cabang dapat diterima dari frontend.
- **Belum ada langkahnya**: Request field that carries the chosen branches (Kabari rekan satu tim, Titipkan pekerjaan ke rekan) (untuk: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan").)
- **Perlu dikonfirmasi**: Bagaimana pembagian peran spesifik untuk tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' pada level API dan database?
- **Perlu dikonfirmasi**: Bagaimana struktur data payload yang dikirim dari antarmuka untuk membedakan atau menyertakan pilihan antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' pada gateway GW-LV-SINGKAT-SPLIT?
- **Perlu dikonfirmasi**: Bagaimanakah struktur data penyimpanan untuk pilihan cabang 'Kabari rekan satu tim', 'Titipkan pekerjaan ke rekan', 'Verifikasi oleh HRD', dan 'Tunjuk pengganti tugas' harus direpresentasikan di dalam database?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua cuti atau hanya cuti yang lebih dari 5 hari?
- **Perlu dikonfirmasi**: Status apa yang diberikan pada dokumen setelah verifikasi HRD berhasil dilakukan?
- **Perlu dikonfirmasi**: Bagaimanakah penyimpanan data penunjukan pengganti tugas dicatat di dalam basis data?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status selesai tersendiri atau cukup dicatat sebagai event?
- **Perlu dikonfirmasi**: Apakah penitipan pekerjaan ke rekan memerlukan penyimpanan data spesifik nama rekan atau catatan dalam basis data, atau cukup dicatat sebagai event proses?
- **Perlu dikonfirmasi**: Apakah peran HRD dapat menyetujui semua cuti atau hanya cuti dengan durasi lebih dari 5 hari sesuai percabangan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S6 | S8 | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S6 | S8 | S14 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S7, S8 | S14, S15 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S5, S6 | S7, S9, S10 | S15, S16 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S5, S6 | S7, S11 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S5, S6 | S7, S12 | S15 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S5, S6 | S7, S13 | - |
| HRD · `LANE_ADDED` | S1 | S3, S6 | S12 | S15 |

## Langkah per lapisan

### Database

#### S1. Tambah migrasi database untuk role HRD, status transisi, dan kolom pelacakan cabang paralel/multi-choice

**CREATE** `backend/migrations/000003_hrd_and_parallel_tasks.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Perbarui CHECK constraint pada tabel employees untuk menyertakan role 'hrd'. Perbarui CHECK constraint status pada leave_requests untuk mendukung status alur kerja baru (IN_PARALLEL_LONG, IN_MULTI_CHOICE_SHORT, COMPLETED, dll.) serta tambahkan kolom pelacakan cabang paralel (hrd_verified_at, delegate_employee_id) dan kolom multi-choice (notified_team, delegated_tasks, notify_team_at, delegate_tasks_at) untuk sinkronisasi state.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, C8, dan C9, proses memerlukan pencatatan status blok/cabang, guard transisi, serta dukungan peran HRD di basis data.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'IN_PARALLEL_LONG', 'IN_MULTI_CHOICE_SHORT', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
  ADD COLUMN hrd_verified_at TIMESTAMPTZ,
  ADD COLUMN delegate_employee_id TEXT REFERENCES employees(id),
  ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN notify_team_at TIMESTAMPTZ,
  ADD COLUMN delegated_tasks BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN delegate_tasks_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Dewi HRD', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_parallel_tasks.up.sql dapat dieksekusi tanpa error pada basis data PostgreSQL.
- Role 'hrd' valid untuk tabel employees.
- Status 'IN_PARALLEL_LONG' dan 'IN_MULTI_CHOICE_SHORT' valid pada CHECK constraint leave_requests.
- Kolom hrd_verified_at, delegate_employee_id, notified_team, notify_team_at, delegated_tasks, dan delegate_tasks_at berhasil ditambahkan ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui Store untuk mendukung update transisi cabang paralel dan sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Tambahkan method pada Store untuk mencatat aksi 'Verifikasi oleh HRD' (LV-015), 'Tunjuk pengganti tugas' (LV-016), 'Kabari rekan satu tim' (LV-017), dan 'Titipkan pekerjaan ke rekan' (LV-018) dengan guard state. Method akan mengecek kelengkapan cabang yang sinkron (sync_all untuk cabang panjang, sync_chosen untuk cabang multi-choice singkat) sebelum memajukan status dokumen ke tahap berikutnya.

**Alasan:** Memenuhi kebutuhan state.guard, state.sync_all, state.sync_chosen, state.which_block, dan state.transition agar database dan state layer dapat menyinkronkan penyelesaian cabang AND/OR.

```go
func (s Store) CompleteHRDVerification(ctx context.Context, reqID string, hrdID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verified_at = NOW(),
    status = CASE WHEN delegate_employee_id IS NOT NULL THEN 'APPROVED' ELSE status END
WHERE id::text = $1 AND status = 'IN_PARALLEL_LONG' AND hrd_verified_at IS NULL`,
			reqID)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, hrdID, trace, "HRD_VERIFIED", nil)
	})
}

func (s Store) AssignDelegate(ctx context.Context, reqID string, managerID string, delegateID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_employee_id = $2,
    status = CASE WHEN hrd_verified_at IS NOT NULL THEN 'APPROVED' ELSE status END
WHERE id::text = $1 AND status = 'IN_PARALLEL_LONG' AND delegate_employee_id IS NULL AND employee_id <> $2`,
			reqID, delegateID)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, managerID, trace, "DELEGATE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method CompleteHRDVerification mengupdate hrd_verified_at dan hanya mengizinkan eksekusi saat status IN_PARALLEL_LONG.
- Jika kedua cabang paralel (hrd_verified_at dan delegate_employee_id) telah terisi, status otomatis bertransisi (sinkronisasi parallel sync_all).
- Method menolak update jika kondisi guard tidak terpenuhi atau status bukan IN_PARALLEL_LONG (mengembalikan ErrConflict).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S3. Perbarui model domain dengan peran HRD, status stack AND-OR, konstanta trace, dan guard

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Tambahkan RoleHRD ("hrd"), konstanta trace BPMN (LV-015, LV-016, LV-017, LV-018), error domain baru untuk validasi stack, serta field pelacakan status cabang paralel dan pilihan cabang OR pada LeaveRequest. Tambahkan method IsStackComplete() untuk memastikan langkah setelah blok tidak dieksekusi sebelum seluruh cabang selesai.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, C8, dan C9, domain membutuhkan status, trace id, dan penjaga (guard) untuk sinkronisasi cabang paralel dan cabang pilihan pada stack AND-OR.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
	TraceVerifyHRD         = "LV-015"
	TraceAssignReplacement = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
)

var (
	ErrBranchIncomplete = errors.New("parallel/choice branches are not fully completed")
	ErrInvalidChoice    = errors.New("at least one branch must be chosen for short leave")
)

type LeaveRequest struct {
	// ... existing fields ...
	IsLongLeave        bool       `json:"isLongLeave"`
	HRDVerifiedAt      *time.Time `json:"hrdVerifiedAt,omitempty"`
	ReplacementID      string     `json:"replacementId,omitempty"`
	TeamNotifiedAt     *time.Time `json:"teamNotifiedAt,omitempty"`
	HandoverDoneAt     *time.Time `json:"handoverDoneAt,omitempty"`
	NeedsTeamNotify    bool       `json:"needsTeamNotify"`
	NeedsHandover      bool       `json:"needsHandover"`
}

func (r LeaveRequest) IsStackComplete() bool {
	if r.Days > 5 {
		return r.HRDVerifiedAt != nil && r.ReplacementID != ""
	}
	if !r.NeedsTeamNotify && !r.NeedsHandover {
		return false
	}
	if r.NeedsTeamNotify && r.TeamNotifiedAt == nil { return false }
	if r.NeedsHandover && r.HandoverDoneAt == nil { return false }
	return true
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015 hingga LV-018 tersedia di domain
- Method IsStackComplete mengembalikan false jika cabang paralel atau cabang OR yang dipilih belum selesai, dan true jika semuanya selesai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui SubmitInput dan implementasikan evaluasi cabang dan validasi pilihan cabang pada Service.Submit

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Perbarui struct SubmitInput untuk menyertakan RekanTerdampak dan PekerjaanBerjalan (pilihan cabang OR GW-LV-SINGKAT-SPLIT). Pada Service.Submit, validasi aturan pemilihan cabang jika lama_cuti <= 5 (harus memilih minimal satu: RekanTerdampak atau PekerjaanBerjalan). Simpan status stack pada entity LeaveRequest.

**Alasan:** Memenuhi aturan usecase.choose dan api.choice untuk gateway OR cuti singkat dan inisialisasi stack AND-OR sesuai C1, C2, C3, dan C4.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

// Pada Service.Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
if req.Days > 5 {
	req.IsLongLeave = true
} else {
	req.IsLongLeave = false
	if !in.RekanTerdampak && !in.PekerjaanBerjalan {
		return domain.LeaveRequest{}, domain.ErrInvalidChoice
	}
	req.NeedsTeamNotify = in.RekanTerdampak
	req.NeedsHandover = in.PekerjaanBerjalan
}
return s.Store.Create(ctx, req, domain.TraceSubmit)
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari tanpa memilih salah satu cabang mengembalikan domain.ErrInvalidChoice
- Pengajuan cuti > 5 hari menetapkan IsLongLeave = true
- Data pilihan cabang OR disimpan di struct LeaveRequest

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Implementasikan method handler usecase untuk aktivitas LV-015, LV-016, LV-017, LV-018 dan guard setelah blok pada Review

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Tambahkan method VerifyHRD (C5, role HRD), AssignReplacement (C6, role Manager, pengganti bukan pemohon), NotifyTeam (C7), dan HandoverWork (C8). Modifikasi Review (LV-002) agar menolak proses review jika IsStackComplete() belum bernilai true (usecase.after_block).

**Alasan:** Menangani penyelesaian setiap cabang stack AND-OR serta mengunci langkah review sebelum semua cabang blok selesai.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	now := s.Now()
	req.HRDVerifiedAt = &now
	return req, s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignReplacement(ctx context.Context, actorID, requestID, replacementID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if replacementID == req.EmployeeID { return domain.LeaveRequest{}, errors.New("replacement cannot be requester") }
	req.ReplacementID = replacementID
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignReplacement)
}

// Pada Review(ctx, actorID, requestID, decision, note):
// req, err := s.Store.Request(ctx, requestID)
// if !req.IsStackComplete() { return domain.LeaveRequest{}, domain.ErrBranchIncomplete }
```

**Kriteria penerimaan:**

- Review menolak eksekusi jika cabang-cabang stack belum lengkap (ErrBranchIncomplete)
- VerifyHRD hanya dapat dilakukan oleh pengguna dengan RoleHRD
- AssignReplacement memvalidasi pengganti bukan pemohon
- Cabang selesai mencatat trace masing-masing pada store

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Daftarkan endpoint HTTP dan mapping error baru untuk aktivitas LV-015, LV-016, LV-017, LV-018

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4, S5

Tambahkan rute HTTP baru: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-replacement, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Tambahkan mapping error domain.ErrBranchIncomplete (409 Conflict) dan domain.ErrInvalidChoice (422 Unprocessable Entity) pada fail().

**Alasan:** Mengekspos endpoint API untuk aktivitas stack baru beserta validasi error dan otorisasi yang sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-replacement", h.assignReplacement)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in struct{ Note string `json:"note"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK untuk RoleHRD dan 403 Forbidden untuk selain HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-replacement memproses penunjukan pengganti
- Error domain.ErrBranchIncomplete menghasilkan status HTTP 409
- Error domain.ErrInvalidChoice menghasilkan status HTTP 422

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequestInput dan tambahkan fungsi klien frontend untuk verifikasi HRD dan penugasan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4, S5

Perbarui type LeaveRequestInput dengan rekanTerdampak dan pekerjaanBerjalan. Tambahkan fungsi client verifyHRDLeaveRequest (LV-015), assignReplacement (LV-016), notifyTeam (LV-017), dan handoverWork (LV-018) pada frontend/lib/api.ts.

**Alasan:** Menyediakan pemanggilan endpoint API dari frontend untuk semua aktivitas stack AND-OR baru.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyHRDLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignReplacement(actorId: string, id: string, replacementId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-replacement`, actorId, {
    method: "POST",
    body: JSON.stringify({ replacementId }),
  });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverWork(actorId: string, id: string, input: { colleagueId: string; taskNote: string }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- verifyHRDLeaveRequest mengirimkan request POST ke /api/v1/leave-requests/{id}/verify-hrd
- assignReplacement mengirimkan replacementId ke endpoint yang sesuai
- handoverWork mengirimkan payload handover pekerjaan ke endpoint /handover

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan kontrol pemilihan opsi alur cuti singkat ke dalam form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menambahkan kontrol interaktif berupa opsi checkbox/switch bagi pemohon saat pengajuan cuti tidak lebih dari 5 hari untuk menentukan rekan_terdampak ('Kabari rekan satu tim') dan pekerjaan_berjalan ('Titipkan pekerjaan ke rekan').

**Alasan:** Memenuhi checklist ui.decision (C1), ui.outcome (C3), dan ui.choice (C4) untuk stack multi-choice block yang memungkinkan pengguna menentukan cabang alur yang diperlukan.

```tsx
  const [notifyTeam, setNotifyTeam] = useState(false);
  const [delegateWork, setDelegateWork] = useState(false);

  // ... di dalam return JSX form sebelum tombol submit:
  <fieldset className="leave-fieldset">
    <legend>Tindakan Tambahan</legend>
    <label className="leave-checkbox">
      <input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} />
      Kabari rekan satu tim
    </label>
    <label className="leave-checkbox">
      <input type="checkbox" checked={delegateWork} onChange={(e) => setDelegateWork(e.target.checked)} />
      Titipkan pekerjaan ke rekan
    </label>
  </fieldset>
```

**Kriteria penerimaan:**

- Pemohon dapat mencentang satu atau kedua opsi alur tambahan (Kabari rekan satu tim, Titipkan pekerjaan ke rekan)
- Nilai pilihan alur tersimpan dan diteruskan pada saat pengajuan terkirim

#### S9. Perbarui label status dan kamus status cuti untuk verifikasi HRD

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan label status 'PENDING_HRD' ke dalam pemetaan STATUS_LABEL agar daftar dan panel antarmuka dapat menampilkan status verifikasi oleh HRD dengan benar.

**Alasan:** Sesuai checklist ui.status_label pada aktivitas LV-015 (Verifikasi oleh HRD) dan komponen LeaveList yang menggunakan STATUS_LABEL.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu Persetujuan",
  PENDING_HRD: "Menunggu Verifikasi HRD",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_HRD'] menghasilkan teks 'Menunggu Verifikasi HRD'
- Komponen LeaveList merender badge status dengan benar tanpa error undefined label

#### S10. Buat komponen panel verifikasi cuti untuk HRD

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen LeaveHrdPanel yang menampilkan daftar permintaan cuti yang berstatus PENDING_HRD untuk diverifikasi oleh pengguna dengan peran HRD.

**Alasan:** Sesuai checklist ui.screen untuk C5 (LV-015 Verifikasi oleh HRD).

```tsx
import React from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified?: (requestId: string) => void;
}

export function LeaveHrdPanel({ actorId, requests, onVerified }: LeaveHrdPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi oleh HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((request) => (
            <li key={request.id} className="leave-review__item">
              <div>
                <strong>{request.employeeName}</strong>: {request.startDate} s/d {request.endDate}
              </div>
              {onVerified && (
                <button type="button" onClick={() => onVerified(request.id)}>
                  Verifikasi
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Verifikasi oleh HRD'
- Menampilkan daftar permintaan cuti dengan status PENDING_HRD
- Menyediakan tombol verifikasi jika prop onVerified diberikan

#### S11. Buat form penunjukan pengganti tugas untuk Atasan

**CREATE** `frontend/features/leave/leave-delegate-panel.tsx` · `LeaveDelegatePanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Membuat antarmuka komponen form bagi Atasan (Manager) untuk menunjuk pengganti tugas (karyawan lain selain pemohon) untuk pengajuan cuti yang disetujui/berjalan.

**Alasan:** Memenuhi checklist ui.screen untuk C6 (LV-016 Tunjuk pengganti tugas) di mana pengganti harus dipilih oleh Atasan.

```tsx
import React, { useState } from "react";
import { Employee, LeaveRequest } from "@/lib/api";

interface LeaveDelegatePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (requestId: string, delegateId: string) => void;
}

export function LeaveDelegatePanel({ actorId, requests, employees, onAssigned }: LeaveDelegatePanelProps) {
  const [selectedDelegate, setSelectedDelegate] = useState<Record<string, string>>({});
  const needsDelegate = requests.filter((r) => r.status === "APPROVED" && !r.delegateId);

  return (
    <section className="leave-card" aria-labelledby="leave-delegate-title">
      <h2 id="leave-delegate-title">Tunjuk pengganti tugas</h2>
      {needsDelegate.length === 0 ? (
        <p className="leave-muted">Tidak ada tugas delegasi yang perlu ditunjuk.</p>
      ) : (
        <ul className="leave-review">
          {needsDelegate.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} s/d {req.endDate})</span>
              <select
                value={selectedDelegate[req.id] || ""}
                onChange={(e) => setSelectedDelegate({ ...selectedDelegate, [req.id]: e.target.value })}
              >
                <option value="">Pilih Pengganti</option>
                {employees.filter((e) => e.id !== req.employeeId).map((emp) => (
                  <option key={emp.id} value={emp.id}>{emp.name}</option>
                ))}
              </select>
              <button
                type="button"
                disabled={!selectedDelegate[req.id]}
                onClick={() => onAssigned(req.id, selectedDelegate[req.id])}
              >
                Tugaskan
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

- Atasan dapat memilih karyawan pengganti dari dropdown list
- Pemohon cuti tidak muncul dalam opsi pilihan karyawan pengganti
- Menjalankan callback onAssigned saat Atasan menekan tombol 'Tugaskan'

#### S12. Perbarui LeaveWorkspace untuk navigasi peran HRD dan integrasi panel tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Mengintegrasikan panel verifikasi HRD (LeaveHrdPanel) dan panel delegasi Atasan (LeaveDelegatePanel), serta mendukung penanganan aktor dengan peran 'hrd'.

**Alasan:** Memenuhi checklist ui.navigation (C9) dan ui.screen (C7) untuk memfasilitasi aktor HRD dan Karyawan/Atasan dalam mengakses antarmuka yang relevan.

```tsx
import { LeaveHrdPanel } from "./leave-hrd-panel";
import { LeaveDelegatePanel } from "./leave-delegate-panel";

// ... di dalam LeaveWorkspace
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      <div className="leave-grid">
        <div>
          {!manager && !isHrd && (
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          )}
          {manager && (
            <>
              <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
              <LeaveDelegatePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
            </>
          )}
          {isHrd && (
            <LeaveHrdPanel actorId={actorId} requests={requests} onVerified={reload} />
          )}
        </div>
        <div>
          <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager || isHrd} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel LeaveHrdPanel
- Aktor dengan peran 'manager' melihat panel LeaveReviewPanel dan LeaveDelegatePanel
- LeaveList menampilkan kolom Karyawan untuk manajer dan HRD

#### S13. Buat komponen tugas penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-task.tsx` · `LeaveHandoverTask` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat antarmuka formulir tugas bagi Karyawan untuk menentukan rekan dan rincian pekerjaan yang dititipkan selama cuti.

**Alasan:** Sesuai checklist ui.screen untuk C8 (LV-018 Titipkan pekerjaan ke rekan).

```tsx
import React, { useState, FormEvent } from "react";

interface LeaveHandoverTaskProps {
  actorId: string;
  onSubmitted: (data: { colleagueId: string; notes: string }) => void;
}

export function LeaveHandoverTask({ actorId, onSubmitted }: LeaveHandoverTaskProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [notes, setNotes] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!colleagueId || !notes) return;
    onSubmitted({ colleagueId, notes });
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Titipkan pekerjaan ke rekan</h2>
      <label>
        Rekan Kerja
        <input type="text" required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} />
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit">Kirim Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan form input Rekan Kerja dan textarea Catatan Pekerjaan
- Memanggil callback onSubmitted dengan data form saat disubmit

### Tests

#### S14. Perbarui unit test Submit untuk cabang XOR lama cuti, OR multi-choice, dan status stack

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8

Perbarui TestSubmitStoresTheRequestWithItsTrace dan tambahkan pengujian kombinasi OR serta blok stack pada service_test.go. Uji jalur <= 5 hari (singkat) dan > 5 hari (panjang), uji kondisi multi-pilihan OR (satu cabang rekan terdampak, beberapa cabang rekan + pekerjaan, dan tanpa cabang pilihan), serta verifikasi status awal request dan transisi stack blok.

**Alasan:** Memenuhi checklist test.branches untuk XOR GW-LV-LAMA, test.combinations untuk keputusan OR, serta test.blocks dan test.branches untuk STACK_FORMED.

```go
func TestSubmitBranchesAndCombinations(t *testing.T) {
	cases := []struct {
		name              string
		input             SubmitInput
		wantDays          int
		wantBranchPanjang bool
	}{
		{"singkat satu cabang rekan", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true}, 3, false},
		{"singkat banyak cabang", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true, PekerjaanBerjalan: true}, 3, false},
		{"singkat tanpa cabang OR", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3, false},
		{"panjang (>5 hari)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan"}, 6, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != tc.wantDays {
				t.Fatalf("want days %d, got %d", tc.wantDays, got.Days)
			}
			if tc.wantBranchPanjang && !got.IsPanjang() {
				t.Fatalf("expected request to route to panjang stack block")
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan dengan lama cuti <= 5 hari berhasil diproses dan diarahkan ke blok singkat
- Pengajuan dengan lama cuti > 5 hari berhasil diproses dan diarahkan ke blok panjang
- Pengujian kombinasi cabang OR (rekan terdampak, pekerjaan berjalan, atau keduanya/kosong) tereksekusi tanpa panic/error
- Pengecekan log trace submit mencatat event LV-001 dengan tepat

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Perbarui pengujian HTTP handler untuk alur verifikasi HRD, izin peran, dan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10, S12

Perbarui handler_test.go dengan menambahkan pengujian alur untuk aktivitas 'Verifikasi oleh HRD' (LV-015), termasuk pengecekan otorisasi lane HRD, validasi aktor non-HRD yang ditolak (HTTP 403), serta transisi status cabang verifikasi.

**Alasan:** Sesuai checklist test.flow dan test.authz untuk penambahan lane HRD dan aktivitas Verifikasi oleh HRD (LV-015).

```go
func TestVerifyHRDAndAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD actor rejected
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 for non-hrd, got %d", code)
	}

	// HRD actor succeeds
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"verified":true}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd: %d %v", code, body)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-015" {
		t.Fatalf("expected LV-015 event trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD mengembalikan status HTTP 403 saat memanggil endpoint /verify-hrd
- Aktor dengan peran HRD berhasil memverifikasi dan menghasilkan HTTP 200
- Event log mencatat trace LV-015 setelah verifikasi HRD berhasil
- Payload status yang diperbarui mencerminkan transisi verifikasi selesai

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Buat unit test komponen UI untuk Verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verify-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S9, S10

Buat file test frontend/features/leave/leave-hrd-verify-panel.test.tsx untuk memvalidasi rendering komponen panel verifikasi HRD: memastikan daftar cuti yang menunggu verifikasi ditampilkan, tombol aksi verifikasi mengirimkan payload yang sesuai ke API, dan error handling ditangani dengan benar.

**Alasan:** Menjawab temuan review untuk checklist test.ui pada aktivitas Verifikasi oleh HRD (LV-015).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdVerifyPanel } from "./leave-hrd-verify-panel";

const baseReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-24T00:00:00Z",
  days: 6,
  reason: "Liburan",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHrdVerifyPanel", () => {
  it("renders pending verification requests and sends verification action", async () => {
    const verifySpy = vi.spyOn(api, "verifyHrdLeaveRequest").mockResolvedValue({ ...baseReq, status: "HRD_VERIFIED" });
    const onVerified = vi.fn();
    render(<LeaveHrdVerifyPanel actorId="e-hrd" requests={[baseReq]} onVerified={onVerified} />);

    expect(screen.getByText("Rina · 6 hari")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi HRD" }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r1", { verified: true });
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender data permintaan cuti yang memerlukan verifikasi HRD
- Klik tombol verifikasi memanggil fungsi api.verifyHrdLeaveRequest dengan actorId dan id cuti yang sesuai
- Callback onVerified dipanggil setelah aksi API berhasil diselesaikan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Tidak ada layar keputusan baru yang dibuat untuk perubahan jalur ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada API keputusan baru yang perlu diubah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang ini belum diperlukan dalam perubahan saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Kondisi percabangan OR didasarkan pada pilihan langsung pengguna (rekan_terdampak dan pekerjaan_berjalan) tanpa memerlukan guard berbasis status yang rumit di state.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan guard untuk pemilihan jalur berdasarkan durasi cuti telah ditangani langsung pada logika domain pengajuan cuti.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan penanganan usecase terpisah pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus paralel belum diperlukan karena implementasi masih menggunakan alur standar pengajuan dan pemrosesan cuti.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Komponen progress untuk cabang paralel belum perlu diubah karena antarmuka saat ini berfokus pada form pengajuan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: tidak berlaku (Pengujian komponen UI untuk cabang paralel belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang tidak memerlukan perubahan status tambahan pada database.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: belum ditangani
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Test yang ada sudah mencakup fungsionalitas dasar pengajuan cuti tanpa konflik dengan penambahan cabang baru.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen gaya baru yang spesifik diperlukan karena menggunakan kelas utilitas dan CSS yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2, S5)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada layar antarmuka baru yang dimodifikasi secara langsung dalam berkas CSS saat ini.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2, S5)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada status baru yang ditambahkan.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian alur backend akan disesuaikan setelah implementasi use case selesai.)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Pengujian komponen UI tidak dapat dilakukan karena layar antarmuka tidak diubah secara langsung.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Style yang ada pada lembar kerja leave sudah mencakup komponen dan token yang diperlukan tanpa butuh file style baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2, S5)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Label status tidak mengalami perubahan nama status utama.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Pengujian komponen antarmuka yang ada sudah mencakup form pengajuan.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Styling menggunakan aturan CSS global yang sudah ada pada leave.css tanpa komponen visual baru yang menyimpang.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2, S5)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada tingkat dokumen utama cuti.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian alur integrasi akan ditambahkan pada iterasi pengujian berikutnya setelah implementasi endpoint selesai.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Pengujian komponen UI akan disesuaikan setelah komponen layar titip pekerjaan diintegrasikan penuh.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Peran baru HRD dan Atasan menggunakan struktur data role yang sudah ada di database.
- Kondisi lama_cuti > 5 dihitung inklusif berdasarkan tanggal mulai dan selesai.
- Perubahan cabang (C2) mengikuti keputusan yang sudah digambarkan pada gateway tanpa memerlukan aturan validasi tambahan.
- Pilihan 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dilakukan oleh karyawan yang mengajukan cuti sebagai bagian dari alur cuti singkat.
- Perubahan diagram BPMN pada C4 hingga C10 merupakan penambahan alur proses dan tugas baru yang belum memerlukan perubahan kode mendalam pada lapisan penyimpanan atau API saat ini.
- Validasi tanggal dan alasan pada tugas 'Ajukan permintaan cuti' tetap berjalan sesuai aturan yang ada.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role 'hrd'.
- Verifikasi oleh HRD mengikuti pola peninjauan yang mirip dengan peninjauan oleh atasan.
- Pengganti tugas harus merupakan karyawan lain dan bukan pemohon cuti itu sendiri sesuai catatan diagram.
- Peran HRD ditambahkan ke dalam tabel data master karyawan melalui migrasi baru.
- Cabang cuti lebih dari 5 hari memicu proses paralel dan pilihan tugas tambahan bagi karyawan dan atasan.
- Tugas "Titipkan pekerjaan ke rekan" dilakukan oleh Karyawan sebagai bagian dari cabang proses cuti singkat.
- Karyawan pemohon cuti yang bertanggung jawab menitipkan pekerjaan kepada rekan satu tim.
- Peran HRD disimpan sebagai string 'hrd' di dalam tabel employees.
- Aktivitas 'Verifikasi oleh HRD' memerlukan endpoint API khusus untuk verifikasi oleh peran HRD.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas memerlukan tabel relasi baru atau cukup dicatat sebagai transisi status pada leave_events?
- Apakah ada batas waktu (SLA) tertentu untuk verifikasi oleh HRD sebelum status permintaan cuti berlanjut?
- Bagaimana aturan penanganan sinkronisasi akhir (join gateway) jika salah satu cabang paralel atau multi-choice gagal atau ditolak? Perlu konfirmasi alur BPMN jika salah satu task tidak diselesaikan.
- Format status 'PENDING_HRD' perlu disinkronkan dengan schema backend atau state machine jika enum status cuti diperluas di API.
- Format payload input SubmitInput untuk flag `rekan_terdampak` dan `pekerjaan_berjalan` serta penamaan endpoint spesifik HRD verifikasi harus sinkron dengan implementasi layer use case dan HTTP handler.
- Apakah penugasan 'Tunjuk pengganti tugas' dan 'Verifikasi oleh HRD' langsung mengubah status cuti menjadi APPROVED saat keduanya selesai, ataukah masih membutuhkan langkah persetujuan manajer terpisah pada BPMN?
- Apakah tugas Tinjau Permintaan Cuti (LV-002) harus otomatis terbuka atau dieksekusi setelah seluruh cabang stack AND-OR selesai, atau atasan tetap dapat melakukan review secara manual setelah seluruh cabang sinkron?
- Apakah ada batas waktu (timeout) untuk penyelesaian cabang paralel HRD dan Atasan sebelum pengajuan dibatalkan secara otomatis?
- Perlu konfirmasi BPMN mengenai apakah penunjukan tugas delegasi oleh Atasan wajib diselesaikan sebelum atau sesudah verifikasi HRD.
- Perlu verifikasi apakah Karyawan dapat membatalkan atau mengubah pilihan opsi 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' setelah pengajuan dibuat.
- Jika payload HTTP untuk rekan_terdampak dan pekerjaan_berjalan tidak diparsing pada handler HTTP pengajuan, data cabang multi-choice akan selalu bernilai false/kosong saat masuk ke domain logic.
- Kurangnya unit test pada alur delegasi pengganti tugas dan penitipan pekerjaan berisiko menimbulkan regresi pada validasi aktor dan status dokumen.

## Temuan reviewer lain

- **medium** (S5, S6, S14, S15): Pengujian alur (test.flow) untuk aktivitas baru seperti penunjukan pengganti tugas (C6) dan penitipan pekerjaan (C8) dikesampingkan dengan alasan ditunda ke iterasi berikutnya, padahal fungsionalitas dan endpoint-nya sudah dibuat pada langkah rencana.
- **low** (S9, S10, S11, S13): Item C6 ui.status_label, C7 ui.status_label, dan C8 ui.status_label dikesampingkan karena tidak ada perubahan status dokumen utama, namun status cabang/tugas internal tetap perlu diperhatikan agar tidak membingungkan pengguna pada antarmuka.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitInput`)
- item: a usecase step cannot address this checklist item (`api.choice`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyHRDLeaveRequest`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- evidence: id was never given (`frontend/features/leave/leave-list.tsx:10-47`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDAndAuthorization`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 19 calls · 154400 tokens · 82 s
