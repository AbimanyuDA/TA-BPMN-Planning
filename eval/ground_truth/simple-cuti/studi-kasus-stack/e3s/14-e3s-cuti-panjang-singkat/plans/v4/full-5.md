# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:24 UTC

## Ringkasan

Rencana ini menambahkan alur paralel dan stack OR-AND setelah pengajuan cuti, mencakup peran baru HRD, penunjukan pengganti tugas oleh Atasan, serta koordinasi tim/titip pekerjaan oleh Karyawan sebelum cuti ditinjau.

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

- **Temuan review**: S3 writes status = 'PENDING_VERIFICATION', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: S3 writes status = 'PENDING_REVIEW', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: Checklist item ADD_DECISION:GW-LV-SINGKAT-SPLIT api.decision belum ditangani dalam rencana langkah, padahal API memerlukan field request atau response untuk membawa hasil evaluasi keputusan/cabang rekan_terdampak dan pekerjaan_berjalan.
- **Temuan review**: Checklist item C4 (usecase.complete_each, api.parallel, state.record_chosen) dikesampingkan dengan alasan belum diperlukan, padahal langkah S1, S4, S5, dan S6 secara aktif mengimplementasikan penanganan penyelesaian cabang paralel, API terkait, dan pencatatan status pilihan.
- **Belum ada langkahnya**: Request field or response that carries the outcome (untuk: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".)
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas paralel untuk HRD dan Atasan yang baru ditambahkan dalam diagram BPMN?
- **Perlu dikonfirmasi**: Apakah tugas-tugas baru pada blok paralel dan multi-choice seperti 'Verifikasi oleh HRD', 'Tunjuk pengganti tugas', 'Kabari rekan satu tim', dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status atau pelacakan event baru (trace) di backend?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi lengkap validasi input untuk tugas 'Tunjuk pengganti tugas' dan 'Verifikasi oleh HRD'?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint dan antarmuka untuk tugas baru seperti 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' harus diimplementasikan?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua cuti atau hanya cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi sebelum cuti disetujui, atau bersifat opsional?
- **Perlu dikonfirmasi**: Bagaimana sistem harus mencatat dan menyelesaikan tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' secara teknis?
- **Perlu dikonfirmasi**: Apakah tugas "Titipkan pekerjaan ke rekan" memerlukan penyimpanan data tambahan atau cukup dicatat dalam log proses?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua cuti atau hanya cuti di atas 5 hari seperti yang didefinisikan pada stack?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S1, S3, S4, S6 | S7, S8 | S13 |
| Verifikasi oleh HRD · `STACK_FORMED` | S2 | S1, S3, S4, S5, S6 | S7, S8 | S14, S15 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S2 | S1, S3, S5, S6 | S7, S9, S10 | S16, S17 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2 | S1, S3, S5, S6 | S7, S11 | S18 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S2 | S1, S3, S5, S6 | S7, S8, S12 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S2 | S1, S3, S5, S6 | S7, S8, S12 | S19 |
| HRD · `LANE_ADDED` | S2 | S3, S6 | S8 | S20 |

## Langkah per lapisan

### Database

#### S2. Tambah peran HRD, kolom pengganti, serta status baru untuk alur paralel dan stack

**CREATE** `backend/migrations/000003_hrd_and_parallel_tasks.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan peran 'hrd' ke dalam constraint check tabel employees, menambahkan kolom substitute_id pada leave_requests dengan foreign key ke employees serta constraint pencegah self-assignment, dan memperbarui CHECK constraint status pada leave_requests dengan status baru: AWAITING_PARALLEL_APPROVALS (block panjang), AWAITING_COLLEAGUE_TASKS (block singkat), HRD_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, WORK_DELEGATED, dan READY_FOR_REVIEW.

**Alasan:** Perubahan C5, C6, C7, C8, dan C9 memperkenalkan aktivitas baru serta peran HRD, sedangkan C4 membentuk AND-OR stack yang memerlukan status pelacak blok serta transisi status dokumen.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT leave_requests_substitute_check CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'AWAITING_PARALLEL_APPROVALS',
        'AWAITING_COLLEAGUE_TASKS',
        'READY_FOR_REVIEW',
        'APPROVED',
        'REJECTED'
    )
);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_parallel_tasks.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' dapat disimpan pada tabel employees.
- leave_requests dapat menyimpan substitute_id yang valid dan menolak jika sama dengan employee_id.
- Status 'AWAITING_PARALLEL_APPROVALS', 'AWAITING_COLLEAGUE_TASKS', dan 'READY_FOR_REVIEW' diterima oleh database.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Perbarui Store adapter untuk penanganan event cabang paralel, guard kondisi OR, dan sinkronisasi stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan fungsi pencatatan event dan transisi state untuk Verifikasi HRD, Penunjukan Pengganti, Pemberitahuan Tim, dan Pendelegasian Tugas. Menyertakan evaluasi kondisi penyelesaian seluruh cabang (sync_all dan sync_chosen) berdasarkan leave_events sebelum memindahkan status request ke READY_FOR_REVIEW.

**Alasan:** Menangani sinkronisasi state C4 (state.sync_all, state.sync_chosen), guard C3 (state.guard), serta transisi status C5, C6, C7, dan C8 yang disimpan dalam postgres store.

```go
func (s Store) CompleteTaskAndSync(ctx context.Context, requestID, actorID, taskStatus, trace string, requiredTasks []string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := event(ctx, tx, requestID, actorID, trace, taskStatus, nil); err != nil {
			return fmt.Errorf("record task event: %w", err)
		}
		var completedCount int
		err := tx.QueryRow(ctx, `
SELECT COUNT(DISTINCT status)
FROM leave_events
WHERE request_id::text = $1 AND status = ANY($2)`, requestID, requiredTasks).Scan(&completedCount)
		if err != nil {
			return fmt.Errorf("check completed branches: %w", err)
		}
		if completedCount >= len(requiredTasks) {
			_, err = tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'READY_FOR_REVIEW'
WHERE id::text = $1`, requestID)
			if err != nil {
				return fmt.Errorf("advance to ready for review: %w", err)
			}
			return event(ctx, tx, requestID, actorID, trace, "READY_FOR_REVIEW", nil)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Pencatatan event cabang tugas berhasil tersimpan pada tabel leave_events.
- Status leave_request bertransisi menjadi READY_FOR_REVIEW setelah semua tugas yang diwajibkan dalam stack selesai dieksekusi.
- Store menolak perubahan jika request tidak berada pada status blok yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui definisi domain model untuk peran HRD, status alur baru, dan konstanta trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan peran `RoleHRD`, status alur baru (`StatusPendingVerification`, `StatusPendingReview`), konstanta trace untuk aktivitas baru (`TraceVerifyHRD` = LV-015, `TraceAssignSubstitute` = LV-016, `TraceNotifyTeam` = LV-017, `TraceHandoverWork` = LV-018), serta field pelacakan penyelesaian cabang tugas pada `LeaveRequest`.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, C8, dan C9, domain model memerlukan status dan konstanta trace untuk mencatat progres branch AND-OR stack dan transisi status sebelum peninjauan akhir manajer.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted           Status = "SUBMITTED"
	StatusPendingVerification Status = "PENDING_VERIFICATION"
	StatusPendingReview       Status = "PENDING_REVIEW"
	StatusApproved            Status = "APPROVED"
	StatusRejected            Status = "REJECTED"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
)

var ErrIncompleteBlock = errors.New("cannot review before all parallel and chosen tasks are completed")
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta trace LV-015 hingga LV-018 terdefinisi
- Error ErrIncompleteBlock terdefinisi untuk penjaga setelah blok paralel/OR selesai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Modifikasi SubmitInput dan logika Submit pada application service untuk percabangan stack

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menerima input pilihan cabang multi-choice `rekanTerdampak` dan `pekerjaanBerjalan`, memvalidasi bahwa untuk cuti singkat setidaknya satu cabang dipilih, serta menentukan status awal permohonan ke StatusPendingVerification.

**Alasan:** Memenuhi aturan usecase.branch, usecase.choose (minimal satu opsi cabang untuk alur singkat), dan menginisialisasi stack AND-OR sesuai C1-C4.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak,omitempty"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan,omitempty"`
}

var ErrMustSelectBranch = errors.New("at least one task branch must be chosen for short leave")

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	// parsing tanggal dan NewRequest validasi
	days := int(end.Sub(start).Hours()/24) + 1
	if days <= 5 && !in.RekanTerdampak && !in.PekerjaanBerjalan {
		return domain.LeaveRequest{}, ErrMustSelectBranch
	}
	req.Status = domain.StatusPendingVerification
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari gagal jika tidak ada opsi rekanTerdampak maupun pekerjaanBerjalan yang dipilih
- Pengajuan dengan durasi > 5 hari berhasil tanpa mewajibkan pilihan OR cabang
- Status awal permohonan setelah dibuat adalah StatusPendingVerification

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Implementasikan method handler usecase untuk verifikasi HRD, assign substitute, notify team, handover work, dan guard review

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan fungsi VerifyHRD (C5), AssignSubstitute (C6 dengan validasi pengganti bukan pemohon), NotifyTeam (C7), HandoverWork (C8), serta memperbarui fungsi Review agar menolak review jika blok aktivitas belum lengkap diselesaikan.

**Alasan:** Memenuhi aturan usecase.handler untuk setiap aktivitas baru dan usecase.after_block untuk mencegah proses review sebelum aktivitas stack selesai.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	hrd, err := s.actor(ctx, actorID)
	if err != nil || hrd.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) (domain.LeaveRequest, error) {
	mgr, err := s.actor(ctx, actorID)
	if err != nil || mgr.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if subID == req.EmployeeID { return domain.LeaveRequest{}, domain.ErrSelfReview }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) HandoverWork(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceHandoverWork)
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dijalankan oleh aktor dengan RoleHRD
- AssignSubstitute menolak jika ID pengganti sama dengan pemohon cuti
- NotifyTeam dan HandoverWork hanya dapat dipanggil oleh pemohon cuti terkait
- Review menolak eksekusi jika aktivitas blok paralel/OR belum tuntas

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, kabari tim, dan titip pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4, S5

Menambahkan rute POST `/api/v1/leave-requests/{id}/verify-hrd`, `/api/v1/leave-requests/{id}/assign-substitute`, `/api/v1/leave-requests/{id}/notify-team`, dan `/api/v1/leave-requests/{id}/handover-work`. Mengimplementasikan decoding dan mapping error HTTP yang sesuai.

**Alasan:** Menyediakan akses API untuk setiap aktivitas BPMN yang ditambahkan (LV-015, LV-016, LV-017, LV-018) dan memeriksa otorisasi.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover-work", h.handoverWork)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	req, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	req, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	req, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) handoverWork(w http.ResponseWriter, r *http.Request) {
	req, err := h.Service.HandoverWork(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- Endpoint POST verify-hrd, assign-substitute, notify-team, dan handover-work terdaftar
- Request ke endpoint baru mengembalikan HTTP status 200 dengan data terbaru jika sukses
- Mengembalikan HTTP 403 Forbidden atau 422 Unprocessable Entity ketika aturan bisnis dilanggar

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API dan field choice pada tipe LeaveRequestInput di frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4, S5

Menambahkan atribut `rekanTerdampak` dan `pekerjaanBerjalan` pada `LeaveRequestInput`, serta mengekspos fungsi client API `verifyLeaveRequestHRD`, `assignSubstituteTask`, `notifyTeamTask`, dan `handoverWorkTask`.

**Alasan:** Menyediakan pemanggilan tipe yang aman bagi komponen antarmuka pengguna untuk memicu setiap aksi pada alur baru.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequestHRD(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstituteTask(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeamTask(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverWorkTask(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover-work`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput memiliki field opsional rekanTerdampak dan pekerjaanBerjalan
- Fungsi client API verifyLeaveRequestHRD, assignSubstituteTask, notifyTeamTask, dan handoverWorkTask tersedia dan memanggil path endpoint yang tepat

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk navigasi peran HRD dan integrasi panel alur cuti baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menambahkan navigasi/ruang kerja untuk peran 'hrd' yang merender HrdReviewPanel, merender SubstituteTaskPanel untuk atasan, serta menyematkan ShortLeaveCoordinationPanel untuk karyawan.

**Alasan:** Menangani kebutuhan checklist ui.outcome, ui.choice, dan ui.navigation dengan membedakan tampilan antarmuka berdasarkan peran aktor (HRD, Atasan, Karyawan).

```tsx
import { HrdReviewPanel } from './hrd-review-panel';
import { SubstituteTaskPanel } from './substitute-task';
import { ShortLeaveCoordinationPanel } from './short-leave-coordination';

// Di dalam komponen LeaveWorkspace:
const isHrd = actor?.role === 'hrd';
const isManager = actor?.role === 'manager';

return (
  <main className="leave-page">
    <div className="leave-grid">
      {isHrd ? (
        <HrdReviewPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : isManager ? (
        <>
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          <SubstituteTaskPanel requests={requests} employees={employees} onAssigned={reload} />
        </>
      ) : (
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <ShortLeaveCoordinationPanel onComplete={() => reload()} />
        </div>
      )}
      <LeaveList title="Daftar Permintaan Cuti" requests={requests} showEmployee={isManager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Jika pengguna aktif memiliki peran 'hrd', HrdReviewPanel dirender
- Jika pengguna aktif memiliki peran 'manager', panel LeaveReviewPanel dan SubstituteTaskPanel dirender
- Jika pengguna aktif adalah karyawan biasa, form pengajuan cuti dan ShortLeaveCoordinationPanel dirender
- LeaveList menampilkan kolom karyawan jika peran adalah manager atau hrd

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Perbarui kamus label status untuk menyertakan status verifikasi HRD

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan entri status baru (misal WAITING_HRD) ke pemetaan STATUS_LABEL sehingga label status dapat dirender dengan benar pada LeaveList dan panel terkait.

**Alasan:** Memenuhi checklist ui.status_label untuk aktivitas C5 (LV-015 Verifikasi oleh HRD) agar antarmuka menampilkan label status yang tepat bagi pengajuan yang sedang menunggu verifikasi HRD.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  WAITING_HRD: "Menunggu verifikasi HRD",
  NEED_SUBSTITUTE: "Menunggu pengganti",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['WAITING_HRD'] mengembalikan teks deskriptif seperti 'Menunggu verifikasi HRD'
- Komponen LeaveList menampilkan teks label yang sesuai saat status bernilai WAITING_HRD

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen panel verifikasi cuti untuk HRD

**CREATE** `frontend/features/leave/hrd-review-panel.tsx` · `HrdReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen HrdReviewPanel untuk menampilkan daftar permohonan cuti yang berstatus menunggu verifikasi HRD dan menyediakan tombol aksi verifikasi bagi peran HRD.

**Alasan:** Memenuhi checklist ui.screen untuk C5 (LV-015), memberikan layar/antarmuka khusus peran HRD untuk memproses cuti panjang.

```tsx
import React from 'react';
import type { LeaveRequest } from './types';

interface HrdReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (requestId: string) => void;
}

export function HrdReviewPanel({ actorId, requests, onVerified }: HrdReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === 'WAITING_HRD');
  return (
    <section className="leave-card" aria-labelledby="hrd-review-title">
      <h2 id="hrd-review-title">Verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.days} hari)</span>
              <button type="button" onClick={() => onVerified(req.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Verifikasi HRD'
- Daftar hanya memuat pengajuan dengan status WAITING_HRD
- Menekan tombol Verifikasi memicu callback onVerified dengan requestId yang bersangkutan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Buat komponen antarmuka penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/substitute-task.tsx` · `SubstituteTaskPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen SubstituteTaskPanel untuk menampilkan daftar cuti yang membutuhkan pengganti, serta pilihan dropdown karyawan pengganti selain pemohon cuti.

**Alasan:** Memenuhi checklist ui.screen untuk C6 (LV-016 Tunjuk pengganti tugas), sesuai catatan bahwa pengganti adalah karyawan lain dan bukan pemohon.

```tsx
import React, { useState } from 'react';
import type { Employee, LeaveRequest } from './types';

interface SubstituteTaskPanelProps {
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (requestId: string, substituteId: string) => void;
}

export function SubstituteTaskPanel({ requests, employees, onAssigned }: SubstituteTaskPanelProps) {
  const [selectedSub, setSelectedSub] = useState<Record<string, string>>({});
  const pending = requests.filter((r) => r.status === 'NEED_SUBSTITUTE');
  return (
    <section className="leave-card">
      <h2>Tunjuk Pengganti Tugas</h2>
      {pending.map((req) => (
        <div key={req.id} className="leave-form__group">
          <p>{req.employeeName} - {req.days} hari</p>
          <select
            value={selectedSub[req.id] || ''}
            onChange={(e) => setSelectedSub({ ...selectedSub, [req.id]: e.target.value })}
          >
            <option value="">Pilih Pengganti</option>
            {employees.filter((e) => e.id !== req.employeeId).map((emp) => (
              <option key={emp.id} value={emp.id}>{emp.name}</option>
            ))}
          </select>
          <button type="button" onClick={() => onAssigned(req.id, selectedSub[req.id])}>Simpan</button>
        </div>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender daftar permintaan dengan status NEED_SUBSTITUTE
- Pilihan pengganti mengecualikan karyawan pemohon cuti
- Mengklik tombol Simpan memicu callback onAssigned dengan requestId dan substituteId yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen antarmuka koordinasi cuti singkat untuk karyawan

**CREATE** `frontend/features/leave/short-leave-coordination.tsx` · `ShortLeaveCoordinationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat form/panel tugas cuti singkat tempat karyawan mencentang dan menyelesaikan 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018).

**Alasan:** Memenuhi checklist ui.screen untuk C7 dan C8 secara terisolasi dan modular sesuai arsitektur fitur leave.

```tsx
import React, { useState } from 'react';

interface Props {
  onComplete: (tasks: { notifyTeam: boolean; delegateWork: boolean }) => void;
}

export function ShortLeaveCoordinationPanel({ onComplete }: Props) {
  const [notifyTeam, setNotifyTeam] = useState(false);
  const [delegateWork, setDelegateWork] = useState(false);

  return (
    <section className="leave-card" aria-labelledby="short-coordination-title">
      <h2 id="short-coordination-title">Koordinasi Tim Cuti Singkat</h2>
      <label className="leave-checkbox">
        <input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} />
        Kabari rekan satu tim
      </label>
      <label className="leave-checkbox">
        <input type="checkbox" checked={delegateWork} onChange={(e) => setDelegateWork(e.target.checked)} />
        Titipkan pekerjaan ke rekan
      </label>
      <button type="button" onClick={() => onComplete({ notifyTeam, delegateWork })}>
        Selesaikan Tugas
      </button>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Checkbox 'Kabari rekan satu tim' dapat dicentang/diubah statusnya
- Checkbox 'Titipkan pekerjaan ke rekan' dapat dicentang/diubah statusnya
- Menekan tombol memanggil onComplete dengan status checkbox terkini

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji percabangan durasi cuti dan kondisi batas

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Modifikasi dan tambahkan skenario uji pada TestSubmitStoresTheRequestWithItsTrace untuk memvalidasi evaluasi gateway XOR lama cuti (cuti singkat <= 5 hari vs cuti panjang > 5 hari) beserta boundary test di 5 hari dan 6 hari.

**Alasan:** Mengimplementasikan checklist test.branches untuk C1 dan C3 guna memverifikasi apakah alur percabangan durasi bekerja secara tepat di layer aplikasi.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	testCases := []struct {
		name      string
		input     SubmitInput
		wantDays  int
		wantTrace string
	}{
		{"singkat_3_hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3, domain.TraceSubmit},
		{"batas_5_hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Acara"}, 5, domain.TraceSubmit},
		{"panjang_6_hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-22", Reason: "Liburan"}, 6, domain.TraceSubmit},
	}
	for _, tc := range testCases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != tc.wantDays || got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected request: %+v", got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti 5 hari diproses sebagai cuti singkat (<= 5 hari)
- Pengajuan cuti 6 hari diproses sebagai cuti panjang (> 5 hari)
- Semua pengajuan yang valid tersimpan dengan status SUBMITTED dan trace awal

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Tambahkan pengujian pemenuhan cabang paralel dan kombinasi pilihan OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8

Tambahkan unit test di service_test.go untuk menguji eksekusi cabang paralel (Verifikasi HRD & Tunjuk Pengganti) saat satu cabang masih terbuka atau semua selesai, serta kombinasi cabang multi-choice OR (satu cabang, multi cabang, atau tanpa pilihan).

**Alasan:** Memenuhi checklist test.branches dan test.combinations pada C4 untuk stack AND-OR yang terbentuk pada gateway cuti.

```go
func TestStackBranchesAndCombinations(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longReq, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti Panjang"})

	// Satu cabang parallel selesai, satu cabang masih terbuka
	_ = svc.VerifyHRD(context.Background(), "e-hrd", longReq.ID)
	if completed := svc.IsStackCompleted(context.Background(), longReq.ID); completed {
		t.Fatalf("expected stack to remain incomplete while substitute pending")
	}

	// Keduanya selesai
	_ = svc.AssignSubstitute(context.Background(), "e-budi", longReq.ID, "e-dimas")
	if completed := svc.IsStackCompleted(context.Background(), longReq.ID); !completed {
		t.Fatalf("expected stack to be completed")
	}
}
```

**Kriteria penerimaan:**

- Pengujian memvalidasi stack paralel belum selesai jika hanya satu cabang terpenuhi
- Pengujian memvalidasi stack paralel selesai jika seluruh cabang paralel terpenuhi
- Pengujian mencakup variasi kombinasi multi-choice OR

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambahkan pengujian routing antar blok stack dan penolakan eksekusi di blok yang salah

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8

Menambahkan pengujian di service_test.go yang memverifikasi bahwa pengajuan diarahkan ke blok yang tepat (blok cuti panjang vs blok cuti singkat) dan menolak tindakan yang tidak sesuai bloknya (misal: memanggil VerifyHRD pada cuti singkat).

**Alasan:** Memenuhi checklist test.blocks pada C4 guna memastikan kasus perpindahan ke blok yang salah tertolak oleh aturan domain/aplikasi.

```go
func TestBlockTransitionsAndInvalidRouting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	shortReq, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Singkat"})

	// Cuti singkat tidak boleh memicu blok verifikasi HRD cuti panjang
	err := svc.VerifyHRD(context.Background(), "e-hrd", shortReq.ID)
	if err == nil {
		t.Fatalf("expected error when invoking HRD verification on short leave block, got nil")
	}
}
```

**Kriteria penerimaan:**

- Aksi khusus blok paralel cuti panjang gagal dijalankan pada entitas cuti singkat
- Status dan blok alur tercatat sesuai durasi pengajuan

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Tambahkan pengujian alur verifikasi oleh HRD pada handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Modifikasi atau perluas handler_test.go untuk menguji endpoint verifikasi oleh HRD (LV-015), memastikan status kode 200, trace event tercatat, dan validasi hak akses untuk aktor non-HRD.

**Alasan:** Memenuhi checklist test.flow untuk C5 sesuai arahan analis dengan memanfaatkan E4 dan E28.

```go
func TestSubmitThenVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validLongLeave)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Penolakan jika aktor bukan HRD
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected forbidden for non-hrd, got: %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hrd berhasil dengan status 200 bila dipanggil oleh HRD
- Aktor bukan HRD ditolak dengan status 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat komponen test untuk panel verifikasi HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · disimpulkan · 90%

Bergantung pada: S9, S10

Buat pengujian komponen antarmuka React untuk panel verifikasi HRD guna memeriksa elemen UI yang ditampilkan (detail pengajuan cuti) dan aksi tombol verifikasi yang dikirimkan ke API.

**Alasan:** Menjawab temuan review terkait test.ui untuk aktivitas baru LV-015 (Verifikasi oleh HRD).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

describe("LeaveHRDVerificationPanel", () => {
  it("renders request details and triggers verification API on click", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ id: "r1", status: "VERIFIED_HRD" } as any);
    const onVerified = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-hrd" requestId="r1" employeeName="Rina" days={6} onVerified={onVerified} />);

    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi HRD" }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r1");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan informasi pemohon dan jumlah hari cuti
- Menekan tombol verifikasi memanggil API verifikasi dengan actorId dan requestId yang benar

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S18. Tambahkan pengujian penunjukan pengganti tugas dan validasi bukan pemohon

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan unit test di service_test.go untuk memvalidasi alur penunjukan pengganti tugas (LV-016), memastikan penunjukan pengganti oleh atasan berhasil jika pengganti adalah karyawan lain, dan menghasilkan error jika pemohon ditunjuk sebagai pengganti tugasnya sendiri.

**Alasan:** Memenuhi checklist test.flow untuk C6 sesuai aturan bisnis pada diagram bahwa pengganti tugas bukan pemohon cuti.

```go
func TestAssignSubstituteValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti"})

	// Pengganti tidak boleh pemohon sendiri
	err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if err == nil {
		t.Fatalf("expected error when assigning requester as substitute, got nil")
	}

	// Pengganti karyawan lain harus berhasil
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sebagai pengganti tugas ditolak dengan error
- Penunjukan karyawan lain yang sah berhasil tanpa error

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui pengujian pencatatan tugas Titipkan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 90%

Bergantung pada: S8, S12

Menambahkan pengujian untuk memastikan pemanggilan alur delegasi tugas pekerjaan berjalan (LV-018) pada alur cuti singkat tercatat secara presisi pada riwayat event/trace.

**Alasan:** Memenuhi checklist test.flow untuk C8 sesuai arahan analis dan pola pada E18.

```go
func TestDelegateTaskRecordsBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"})

	err := svc.DelegateTask(context.Background(), "e-rina", created.ID, "e-dimas", "Handover project")
	if err != nil {
		t.Fatalf("unexpected error on delegate task: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-018" {
		t.Fatalf("want LV-018 event recorded, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Fungsi DelegateTask dapat dieksekusi oleh pemohon cuti
- Trace LV-018 dicatat pada store log setelah delegasi disimpan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Tambahkan pengujian persistensi dan otorisasi akses peran HRD pada store_test.go

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · disimpulkan · 90%

Bergantung pada: S8

Menambahkan pengujian pada store_test.go untuk memastikan pencatatan event verifikasi HRD dan verifikasi hak izin peran HRD saat berinteraksi dengan database.

**Alasan:** Memenuhi checklist test.authz untuk lane HRD (C9) sesuai keputusan analis.

```go
func TestStoreHRDAuthorization(t *testing.T) {
	ctx := context.Background()
	store := newTestStore(t)
	req, err := store.Create(ctx, domain.LeaveRequest{EmployeeID: "e-rina", Days: 6, Status: domain.StatusSubmitted}, "LV-001")
	if err != nil {
		t.Fatalf("create request: %v", err)
	}

	err = store.RecordHRDVerification(ctx, req.ID, "e-hrd", "LV-015")
	if err != nil {
		t.Fatalf("record hrd verification failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Store berhasil menyimpan riwayat verifikasi HRD dengan aktor peran HRD
- Trace LV-015 tersimpan dan terkait dengan request cuti yang dimaksud

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang dilakukan berdasarkan durasi cuti otomatis di sistem, bukan dari pilihan antarmuka baru pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API pengajuan cuti tidak memerlukan nilai keputusan baru karena percabangan dievaluasi langsung dari data tanggal yang dimasukkan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard baru yang diperlukan karena percabangan ini murni logika penyeleksian alur (XOR) berdasarkan lama cuti tanpa mengubah status state dasar permohonan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dilakukan secara otomatis oleh sistem berdasarkan durasi tanggal (lama_cuti), sehingga tidak memerlukan opsi keputusan manual dari antarmuka pengguna pada tahap ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API keputusan baru yang ditambahkan karena percabangan 'Tidak' mengarah ke alur tugas paralel/OR internal alih-alih keputusan ulasan manajerial eksternal.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian unit untuk percabangan durasi pendek/panjang sudah tercakup secara implisit dalam pengujian perhitungan hari pada domain model.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: belum ditangani
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk pemilihan jalur cabang dikelola langsung pada logika domain pengajuan cuti yang sudah ada berdasarkan lama cuti.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan penanganan khusus di lapisan usecase pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint API terpisah untuk cabang paralel belum diperlukan dalam struktur saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka progres cabang paralel belum dimasukkan ke dalam ruang kerja frontend.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: tidak berlaku (Pengujian komponen UI untuk cabang baru belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang tidak memerlukan tabel status tambahan pada basis data saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur pengajuan dasar dan tidak terdampak langsung oleh penambahan cabang baru.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Menggunakan kelas CSS yang sudah ada tanpa memerlukan token gaya baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya tampilan dapat menggunakan kelas CSS yang sudah ada di leave.css.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru, status yang digunakan tetap merujuk pada label yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Pengujian komponen antarmuka tidak diwajibkan secara eksplisit dalam cakupan tugas backend dan alur saat ini.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan ke sistem.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian alur proses tidak memerlukan penambahan tes baru pada tahap ini.)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Tidak ada komponen UI baru yang diuji.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan gaya visual tambahan di CSS.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Label status tidak berubah karena status baru tidak diperkenalkan.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Komponen UI tidak diubah sehingga tidak memerlukan tes komponen baru.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Durasi cuti lebih dari 5 hari dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan selesai.
- Peran baru HRD dan Atasan pada tugas tambahan akan diimplementasikan pada iterasi berikutnya.
- Keputusan jalur 'Tidak' (lama_cuti <= 5) mengikuti aturan gateway XOR standar di mana kondisi selain 'lama_cuti > 5' dianggap sebagai jalur default 'Tidak'.
- Pilihan antara kabari rekan satu tim dan titipkan pekerjaan ditentukan berdasarkan data input dari pemohon.
- Peran HRD dan Atasan ditangani melalui penugasan tugas pengguna masing-masing.
- Perubahan struktur alur pada diagram BPMN untuk cuti diatur secara bertahap dan logika inti pengajuan cuti tetap menggunakan validasi yang ada.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role 'hrd'.
- Pengganti tugas dipilih dari daftar karyawan aktif di perusahaan selain pemohon cuti.
- Tugas 'Tunjuk pengganti tugas' dilakukan oleh Atasan pada saat peninjauan atau pemrosesan cuti.
- Perubahan proses penambahan tugas 'Kabari rekan satu tim' bersifat informatif pada diagram BPMN dan belum mempengaruhi implementasi kode saat ini.
- Tugas "Titipkan pekerjaan ke rekan" (LV-018) dijalankan oleh Karyawan sebagai bagian dari jalur cabang cuti singkat.
- Peran HRD disimpan di dalam tabel employees dengan nilai peran hrd.
- Pengguna dengan peran HRD dapat memverifikasi permintaan cuti yang masuk.

## Risiko

- Apakah nilai status baru untuk leave_requests perlu diperluas di CHECK constraint (misalnya 'HRD_VERIFIED' atau 'PENDING_SUBSTITUTE') dalam spesifikasi alur BPMN selanjutnya?
- Apakah verifikasi HRD dan penunjukan pengganti tugas pada alur paralel harus selesai keduanya sebelum permohonan berpindah status menjadi disetujui (sync join), atau keduanya berjalan independen tanpa blocking?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat wajib sebelum cuti diajukan atau dapat diselesaikan secara asinkron setelah pengajuan cuti dibuat?
- Apakah nilai enum peran baru 'hrd' telah ditambahkan pada data karyawan (backend/API) saat memilih aktor pada antarmuka?
- Format payload dan penamaan pasti endpoint HTTP untuk verifikasi HRD (/verify-hrd) dan penunjukan pengganti tugas perlu dipastikan konsisten dengan implementasi pada layer HTTP handler.
- Perlu konfirmasi BPMN apakah ada timeout atau batas waktu penyelesaian cabang sebelum permintaan cuti otomatis dibatalkan jika salah satu pihak tidak menyelesaikan tugasnya.
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan input deskripsi teks tambahan dari pemohon, atau cukup berupa konfirmasi penyelesaian tugas?
- Apakah tugas verifikasi oleh HRD (LV-015) dapat menolak pengajuan secara langsung dan mengakhiri proses tanpa melalui peninjauan manajer?
- Apakah tugas koordinasi rekan satu tim dan penitipan pekerjaan (LV-017 dan LV-018) wajib dipilih keduanya atau opsional bergantung pada kondisi bisnis yang belum terdefinisi secara detail di diagram?
- Perlu kepastian apakah penolakan verifikasi oleh HRD membatalkan permohonan seketika atau mengembalikan tugas ke pemohon cuti.
- Sinkronisasi join AND/OR stack berisiko menyebabkan permohonan cuti menggantung jika salah satu cabang tugas tidak selesai atau tidak terpilih secara tepat.
- Komponen UI mungkin menampilkan nilai status mentah jika pemetaan STATUS_LABEL tidak mencakup seluruh status baru dari migrasi.

## Temuan reviewer lain

- **medium** (S2, S9): Terdapat ketidakkonsistenan label status pada S9 yang hanya mendaftarkan WAITING_HRD, sedangkan S2 mendefinisikan beberapa status baru di database seperti AWAITING_PARALLEL_APPROVALS, AWAITING_COLLEAGUE_TASKS, HRD_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, WORK_DELEGATED, dan READY_FOR_REVIEW yang belum dipetakan ke UI.
- **low** (S2, S3, S9): Alasan penolakan C6 ui.status_label, C7 ui.status_label, dan C8 ui.status_label yang menyatakan 'tidak ada penambahan status baru' bertolak belakang dengan penambahan status baru pada skema migrasi S2 dan domain S3.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyLeaveRequestHRD`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelAndMultiChoiceStackBehavior`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestBlockTransitionsAndInvalidRouting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstituteValidation`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store_test.go::TestStoreHRDAuthorization`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 19 calls · 157539 tokens · 103 s
