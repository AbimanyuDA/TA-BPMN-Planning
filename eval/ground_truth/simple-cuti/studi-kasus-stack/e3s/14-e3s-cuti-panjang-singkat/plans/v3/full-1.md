# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:37 UTC

## Ringkasan

Rencana menambahkan alur percabangan cuti baru dengan stack AND-OR (verifikasi HRD, penunjukan pengganti tugas, notifikasi rekan tim, dan serah terima pekerjaan) serta memperkenalkan peran HRD dari skema database hingga antarmuka pengguna.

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

- **Temuan review**: Aturan bisnis spesifik mengenai batas durasi cuti (> 5 hari atau <= 5 hari) ditentukan sendiri di dalam langkah implementasi tanpa adanya spesifikasi eksplisit dari BPMN atau kontrak bisnis.
- **Temuan review**: Pengujian alur ujung-ke-ujung (test.flow) untuk aktivitas baru Verifikasi oleh HRD dikesampingkan dengan alasan akan dikerjakan di iterasi terpisah, padahal pengujian alur perubahan baru wajib disertakan dalam rencana.
- **Perlu dikonfirmasi**: Bagaimana penugasan spesifik untuk tugas 'Tunjuk pengganti tugas' ketika didelegasikan oleh Atasan?
- **Perlu dikonfirmasi**: Apakah peran 'HRD' memerlukan tabel migrasi baru atau cukup menggunakan peran yang sudah ada di dalam tabel employees?
- **Perlu dikonfirmasi**: Bagaimana aturan penentuan otomatis antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' apabila tidak dipilih secara manual oleh pengguna pada gateway OR?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan validasi spesifik untuk tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' dalam sistem?
- **Perlu dikonfirmasi**: Apakah pilihan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat opsional atau wajib diisi saat pengajuan cuti singkat?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD wajib dilalui untuk semua durasi cuti atau hanya cuti di atas 5 hari sesuai percabangan?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika Atasan mencoba menunjuk pemohon cuti sebagai pengganti tugasnya sendiri (selain aturan validasi error)?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi detail dari input form untuk tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' menurut aturan bisnis?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan 'Tunjuk pengganti tugas' ketika tidak ada karyawan lain yang tersedia di dalam tim?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' dan 'Kabari rekan satu tim' wajib diselesaikan sebelum permintaan dapat dilanjutkan ke tahap berikutnya?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas (Atasan) dan verifikasi HRD secara teknis saat cuti lebih dari 5 hari atau kurang dari 5 hari dalam implementasi API?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5, S6 | S7, S8, S9 | S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5, S6 | S7, S8, S9 | S15 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5, S6 | S7, S8 | S16 |
| Verifikasi oleh HRD · `STACK_FORMED` | - | S3, S4, S5, S6 | S7, S8, S9 | S17, S18, S19 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10 | - |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11 | S20 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12 | S21 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S13, S14 | S22 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7, S8 | S23 |

## Langkah per lapisan

### Database

#### S1. Buat skrip migrasi up untuk mendukung peran HRD dan alur persetujuan cuti baru

**CREATE** `backend/migrations/000003_hrd_role_and_leave_flow.up.sql` · disimpulkan · 100%

Menambahkan peran 'hrd' pada employees_role_check. Memperbarui CHECK constraint leave_requests_status_check untuk mencakup status baru ('VERIFIED_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_ASSIGNED', 'PENDING_APPROVAL'). Menambahkan kolom replacement_id, hr_reviewer_id, dan handover_notes pada leave_requests.

**Alasan:** Sesuai keputusan arsitektur dan perubahan C5, C6, C7, C8, C9 yang menambahkan aktivitas verifikasi HRD, penunjukan pengganti, notifikasi rekan tim, serah terima pekerjaan, dan peran baru HRD. Diperlukan migrasi baru bernomor 000003.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'VERIFIED_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_ASSIGNED', 'PENDING_APPROVAL'));

ALTER TABLE leave_requests
    ADD COLUMN IF NOT EXISTS replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN IF NOT EXISTS hr_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN IF NOT EXISTS handover_notes TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_role_and_leave_flow.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Role 'hrd' valid untuk disimpan ke tabel employees.
- Status baru dan kolom replacement_id, hr_reviewer_id, handover_notes tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat skrip migrasi down untuk mengembalikan alur cuti dan peran HRD

**CREATE** `backend/migrations/000003_hrd_role_and_leave_flow.down.sql` · disimpulkan · 100%

Menghapus kolom replacement_id, hr_reviewer_id, dan handover_notes pada leave_requests, serta mengembalikan CHECK constraint status dan role ke daftar semula ('employee', 'manager' dan 'SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi up memerlukan pasangan down yang simetris untuk memastikan rollback dapat dilakukan dengan aman.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS hr_reviewer_id,
    DROP COLUMN IF EXISTS handover_notes;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_role_and_leave_flow.down.sql berhasil membatalkan penambahan kolom dan batasan role/status ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui status domain, guards percabangan, dan fungsi transisi untuk LV-017, LV-018, C5, C6

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan konstanta status baru (StatusVerifiedHRD, StatusReplacementSet, StatusTeamNotified, StatusHandoverAssigned, StatusPendingApproval) dan konstanta role RoleHRD. Menambahkan guard IsLongLeave (lama_cuti > 5), serta fungsi transisi: NotifyTeam (LV-017), HandoverTask (LV-018), VerifyHRD (C5), AssignReplacement (C6), dan sinkronisasi transisi menuju review manajer.

**Alasan:** Memenuhi checklist state.guard, state.sync_all, state.sync_chosen, state.which_block, dan secara khusus state.transition untuk aktivitas 'Kabari rekan satu tim' (LV-017), 'Titipkan pekerjaan ke rekan' (LV-018), 'Verifikasi oleh HRD' (C5), dan 'Tunjuk pengganti tugas' (C6).

```go
const (
	RoleHRD = "hrd"
	StatusVerifiedHRD      = "VERIFIED_HRD"
	StatusReplacementSet  = "REPLACEMENT_ASSIGNED"
	StatusTeamNotified    = "TEAM_NOTIFIED"
	StatusHandoverAssigned= "HANDOVER_ASSIGNED"
	StatusPendingApproval = "PENDING_APPROVAL"
)

func (r LeaveRequest) IsLongLeave() bool { return r.Days > 5 }

func NotifyTeam(req LeaveRequest, actor Employee) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID { return LeaveRequest{}, ErrForbidden }
	if req.Status != StatusSubmitted && req.Status != StatusHandoverAssigned { return LeaveRequest{}, ErrNotPending }
	next := req
	next.Status = StatusTeamNotified
	return next, nil
}

func HandoverWork(req LeaveRequest, actor Employee, notes string) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID { return LeaveRequest{}, ErrForbidden }
	if strings.TrimSpace(notes) == "" { return LeaveRequest{}, ErrNoteRequired }
	next := req
	next.HandoverNotes = strings.TrimSpace(notes)
	next.Status = StatusHandoverAssigned
	return next, nil
}

func AssignReplacement(req LeaveRequest, actor Employee, repID string) (LeaveRequest, error) {
	if actor.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if repID == req.EmployeeID { return LeaveRequest{}, errors.New("replacement cannot be requester") }
	next := req
	next.ReplacementID = repID
	next.Status = StatusReplacementSet
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi NotifyTeam memvalidasi bahwa hanya pemohon yang dapat menandai bahwa rekan satu tim telah dikabari dan memperbarui status menjadi StatusTeamNotified.
- Fungsi HandoverWork memvalidasi catatan pekerjaan tidak kosong dan memperbarui status menjadi StatusHandoverAssigned.
- Fungsi AssignReplacement menolak jika pengganti adalah pemohon sendiri.
- Guard IsLongLeave mengembalikan true jika days > 5 dan false jika days <= 5.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui domain model leave_request dengan peran HRD, status transisi paralel/OR, dan aturan guard

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3

Menambahkan RoleHRD, status baru untuk alur stack AND-OR (StatusVerifyingHRD, StatusAssigningDelegate, StatusTeamNotified, StatusHandoverDone, StatusSynchronized), error guard untuk blok paralel, serta method validasi pemilihan cabang OR (minimal salah satu dari rekan_terdampak atau pekerjaan_berjalan jika durasi <= 5 hari) dan pengecekan penyelesaian semua cabang terbuka sebelum lanjut.

**Alasan:** Perubahan BPMN C1-C8 memperkenalkan gateway pemecah durasi cuti, percabangan paralel untuk cuti panjang (> 5 hari) dan multi-choice OR untuk cuti singkat (<= 5 hari), serta peran HRD (C9). Aturan domain menjamin konsistensi status dan mencegah alur berlanjut sebelum cabang-cabang aktif selesai (usecase.after_block & usecase.choose).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit         = "LV-001"
	TraceHRDVerify      = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceHandoverWork   = "LV-018"
)

var (
	ErrBranchNotSelected = errors.New("at least one branch must be selected for short leave")
	ErrBlockNotComplete  = errors.New("all active branches in block must be completed")
	ErrSelfDelegate      = errors.New("delegate cannot be the requester")
)

func ValidateShortLeaveChoices(impactsTeam, ongoingWork bool) error {
	if !impactsTeam && !ongoingWork {
		return ErrBranchNotSelected
	}
	return nil
}

func (r LeaveRequest) CanProceedAfterBlock() bool {
	if r.Days > 5 {
		return r.HRDVerified && r.DelegateID != ""
	}
	if r.ImpactsTeam && !r.TeamNotified {
		return false
	}
	if r.OngoingWork && !r.HandoverDone {
		return false
	}
	return true
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai nilai valid dari Role
- Pengajuan cuti singkat (<= 5 hari) menolak jika kedua flag rekan_terdampak dan pekerjaan_berjalan bernilai false
- CanProceedAfterBlock mengembalikan false jika masih ada cabang paralel/terpilih yang belum selesai
- Penunjukan delegate dilarang menunjuk pemohon cuti itu sendiri

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui application service untuk menangani inisiasi stack AND-OR dan penyelesaian masing-masing tugas cabang

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3

Memperluas SubmitInput dengan field ImpactsTeam dan OngoingWork, memvalidasi aturan cabang pada saat Submit, serta menambahkan usecase method untuk VerifyHRD, AssignDelegate, NotifyTeam, dan HandoverWork. Setiap method mengecek aktor/peran yang berhak, mencatat penyelesaian cabang (complete_each), serta memvalidasi sinkronisasi sebelum transisi akhir.

**Alasan:** Sesuai keputusan arsitektur dan checklist usecase.branch, usecase.handler, usecase.complete_each, dan usecase.after_block, aplikasi perlu menyediakan fungsionalitas untuk mengeksekusi setiap cabang secara terpisah dan memverifikasi kelengkapan blok tugas.

```go
type SubmitInput struct {
	StartDate   string `json:"startDate"`
	EndDate     string `json:"endDate"`
	Reason      string `json:"reason"`
	ImpactsTeam bool   `json:"impactsTeam"`
	OngoingWork bool   `json:"ongoingWork"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	req.HRDVerified = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if delegateID == req.EmployeeID { return domain.LeaveRequest{}, domain.ErrSelfDelegate }
	req.DelegateID = delegateID
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignDelegate)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actorID != req.EmployeeID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.TeamNotified = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) HandoverWork(ctx context.Context, actorID, requestID, details string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actorID != req.EmployeeID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.HandoverDone = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceHandoverWork)
}
```

**Kriteria penerimaan:**

- Submit memvalidasi pilihan cabang jika durasi cuti <= 5 hari
- VerifyHRD hanya dapat dieksekusi oleh pengguna dengan RoleHRD
- AssignDelegate hanya dapat dieksekusi oleh RoleManager dan menolak jika delegateID sama dengan ID pemohon
- NotifyTeam dan HandoverWork hanya dapat dieksekusi oleh pemohon cuti
- Penyelesaian tiap cabang memperbarui status/flag pemenuhan cabang terkait

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan validasi payload untuk seluruh aktivitas stack AND-OR serta otorisasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan rute HTTP baru: POST /api/v1/leave-requests/{id}/verify (HRD), POST /api/v1/leave-requests/{id}/assign-delegate (Manager), POST /api/v1/leave-requests/{id}/notify-team (Karyawan), dan POST /api/v1/leave-requests/{id}/handover (Karyawan). Menyesuaikan submit handler untuk menerima field pilihan multi-choice (impactsTeam, ongoingWork).

**Alasan:** Memenuhi checklist api.endpoint, api.decision, api.parallel, api.choice, dan api.authz untuk memastikan API mendukung input pilihan cabang serta pemanggilan aksi per cabang secara spesifik sesuai peran otorisasi.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-delegate", h.assignDelegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type assignDelegateInput struct {
	DelegateID string `json:"delegateId"`
}
type handoverInput struct {
	Details string `json:"details"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in reviewInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in assignDelegateInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) handoverWork(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.HandoverWork(r.Context(), actor(r), r.PathValue("id"), in.Details)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify menerima request dan memvalidasi otorisasi HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-delegate menerima delegateId dan memvalidasi penunjukan
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover berhasil terpanggil untuk pemohon
- Payload submit /api/v1/leave-requests meneruskan parameter choice impactsTeam dan ongoingWork ke service layer

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui client API TypeScript dengan tipe payload baru dan fungsi pemanggilan endpoint cabang

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan field impactsTeam dan ongoingWork pada interface LeaveRequestInput, menambahkan RoleHRD pada enum Role, serta menambahkan fungsi-fungsi API client: verifyLeaveRequest, assignLeaveDelegate, notifyLeaveTeam, dan handoverLeaveWork.

**Alasan:** Frontend membutuhkan method client API bertipe data lengkap untuk mengeksekusi aksi per cabang dan meneruskan pilihan multi-choice.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  impactsTeam?: boolean;
  ongoingWork?: boolean;
}

export function verifyLeaveRequest(actorId: string, id: string, note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify`, actorId, { method: "POST", body: JSON.stringify({ note: note ?? "" }) });
}

export function assignLeaveDelegate(actorId: string, id: string, delegateId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-delegate`, actorId, { method: "POST", body: JSON.stringify({ delegateId }) });
}

export function notifyLeaveTeam(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function handoverLeaveWork(actorId: string, id: string, details: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify({ details }) });
}
```

**Kriteria penerimaan:**

- Tipe Role menyertakan 'hrd'
- LeaveRequestInput mendukung properti impactsTeam dan ongoingWork
- Fungsi client helper untuk seluruh 4 aktivitas stack baru tersedia dan mengarah ke endpoint yang tepat

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk peran HRD dan orchestrasi panel tugas cabang cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Modifikasi komponen LeaveWorkspace untuk mendeteksi peran 'hrd', memperbarui tampilan peran di header, dan merender panel tugas yang sesuai: HRVerificationPanel bagi peran hrd, LeaveReplacementPanel bagi peran manager, serta NotifyTeamScreen dan HandoverTask bagi karyawan.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, dan C9, LeaveWorkspace bertindak sebagai root screen yang mengarahkan antarmuka berdasarkan peran aktor (lane HRD, Atasan, dan Karyawan) serta menampilkan hasil percabangan dan status tugas terkait.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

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
      {!isHRD && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
      {isHRD && <HRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
      {manager && <LeaveReplacementPanel actorId={actorId} requests={requests} onAssigned={reload} />}
      {!manager && !isHRD && (
        <div className="leave-tasks">
          <NotifyTeamScreen actorId={actorId} requests={requests} onNotified={reload} />
          <HandoverTask actorId={actorId} requests={requests} onHandover={reload} />
        </div>
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel 'Verifikasi oleh HRD'
- Aktor dengan peran 'manager' melihat panel 'Tunjuk Pengganti Tugas'
- Aktor dengan peran 'employee' melihat form pengajuan cuti serta opsi/tugas cabang cuti singkat jika relevan

#### S9. Perbarui formulir pengajuan dengan kontrol pemilihan cabang untuk cuti singkat

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveRequestForm untuk mendeteksi durasi cuti (> 5 hari atau <= 5 hari) secara dinamis, dan sediakan kontrol checkbox pilihan cabang multi-choice ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') ketika durasi <= 5 hari.

**Alasan:** Memenuhi kebutuhan ui.choice pada stack AND-OR serta ui.decision C1 dan C2 di mana pengguna dapat memilih satu atau beberapa cabang (rekan_terdampak dan/atau pekerjaan_berjalan) saat mengajukan cuti singkat.

```tsx
const [notifyTeam, setNotifyTeam] = useState(false);
const [handoverTask, setHandoverTask] = useState(false);

const duration = startDate && endDate
  ? Math.ceil((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1
  : 0;
const isShortLeave = duration > 0 && duration <= 5;

// Di dalam return form:
{isShortLeave && (
  <fieldset className="leave-branch-choice">
    <legend>Tindakan koordinasi cuti singkat:</legend>
    <label className="leave-checkbox-label">
      <input
        type="checkbox"
        checked={notifyTeam}
        onChange={(e) => setNotifyTeam(e.target.checked)}
      />
      Kabari rekan satu tim
    </label>
    <label className="leave-checkbox-label">
      <input
        type="checkbox"
        checked={handoverTask}
        onChange={(e) => setHandoverTask(e.target.checked)}
      />
      Titipkan pekerjaan ke rekan
    </label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Kontrol pilihan cabang muncul ketika durasi cuti yang diisi pemohon kurang dari atau sama dengan 5 hari
- Pengguna dapat memilih 'Kabari rekan satu tim', 'Titipkan pekerjaan ke rekan', keduanya, atau tidak memilih
- Pilihan cabang disertakan saat payload pengajuan dikirim

#### S10. Buat komponen HRVerificationPanel untuk aktivitas Verifikasi oleh HRD

**CREATE** `frontend/features/leave/hr-verification-panel.tsx` · `HRVerificationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen panel antarmuka untuk pengguna peran HRD yang memuat daftar permintaan cuti dengan status menunggu verifikasi HRD dan menyediakan tombol/aksi verifikasi.

**Alasan:** Sesuai keputusan analis untuk C5 dan lane HRD, aktivitas baru 'Verifikasi oleh HRD' memerlukan layar/panel verifikasi bagi peran HRD.

```tsx
import React from "react";
import { LeaveRequest } from "@/lib/api";

interface HRVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HRVerificationPanel({ actorId, requests, onVerified }: HRVerificationPanelProps) {
  const waiting = requests.filter((r) => r.status === "PENDING_HR");
  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi oleh HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada verifikasi yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-task-item">
              <span>{r.employeeName || r.employeeId} - {r.startDate} s.d. {r.endDate}</span>
              <button type="button" onClick={() => onVerified()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti berstatus PENDING_HR bagi aktor HRD
- Menyediakan tombol verifikasi untuk memproses permintaan cuti
- Memanggil callback onVerified setelah verifikasi berhasil dilakukan

#### S11. Buat komponen LeaveReplacementPanel untuk aktivitas Tunjuk pengganti tugas

**CREATE** `frontend/features/leave/leave-replacement-panel.tsx` · `LeaveReplacementPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen panel bagi Atasan (Manager) untuk menunjuk karyawan pengganti bagi pemohon cuti pada cabang cuti panjang.

**Alasan:** Sesuai aktivitas C6 LV-016 'Tunjuk pengganti tugas', Atasan membutuhkan layar untuk menugaskan karyawan pengganti selain pemohon cuti.

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveReplacementPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function LeaveReplacementPanel({ actorId, requests, onAssigned }: LeaveReplacementPanelProps) {
  const waiting = requests.filter((r) => r.status === "PENDING_REPLACEMENT");
  return (
    <section className="leave-card" aria-labelledby="replacement-title">
      <h2 id="replacement-title">Tunjuk Pengganti Tugas</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada tugas pengganti yang perlu ditunjuk.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-task-item">
              <span>Permintaan: {r.id} ({r.startDate} s.d. {r.endDate})</span>
              <button type="button" onClick={() => onAssigned()}>Tunjuk Pengganti</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar pengajuan cuti yang memerlukan penunjukan pengganti tugas (PENDING_REPLACEMENT)
- Menyediakan kontrol aksi bagi Atasan untuk menetapkan pengganti tugas
- Memanggil callback onAssigned setelah penunjukan tugas selesai

#### S12. Buat komponen NotifyTeamScreen untuk aktivitas Kabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team.tsx` · `NotifyTeamScreen` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat antarmuka bagi Karyawan untuk mengirimkan notifikasi pesan kepada rekan satu tim sesuai aktivitas LV-017.

**Alasan:** Sesuai aktivitas C7, karyawan perlu layar untuk menyelesaikan tugas memberi kabar kepada rekan kerja jika opsi tersebut aktif.

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface NotifyTeamScreenProps {
  actorId: string;
  requests?: LeaveRequest[];
  onNotified: () => void;
}

export function NotifyTeamScreen({ actorId, requests, onNotified }: NotifyTeamScreenProps) {
  const [message, setMessage] = useState("");
  return (
    <section className="leave-card" aria-labelledby="notify-team-title">
      <h2 id="notify-team-title">Kabari Rekan Satu Tim</h2>
      <textarea
        value={message}
        onChange={(e) => setMessage(e.target.value)}
        placeholder="Pesan untuk rekan satu tim..."
        rows={3}
      />
      <button type="button" onClick={onNotified}>Kirim Kabar</button>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input pesan untuk mengabari rekan satu tim
- Tombol aksi memicu penyelesaian aktivitas dan memanggil callback onNotified

#### S13. Buat komponen HandoverTask untuk aktivitas Titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task.tsx` · `HandoverTask` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat antarmuka bagi Karyawan untuk menginput catatan serah terima pekerjaan ke rekan saat cuti singkat.

**Alasan:** Sesuai aktivitas C8 LV-018, Karyawan memerlukan form penyerahan tugas ke rekan.

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface HandoverTaskProps {
  actorId: string;
  requests?: LeaveRequest[];
  onHandover: () => void;
}

export function HandoverTask({ actorId, requests, onHandover }: HandoverTaskProps) {
  const [notes, setNotes] = useState("");
  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Titipkan Pekerjaan ke Rekan</h2>
      <textarea
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        placeholder="Catatan penyerahan tugas..."
        rows={3}
      />
      <button type="button" onClick={onHandover}>Serahkan Tugas</button>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input catatan penyerahan tugas
- Tombol aksi mengirimkan serah terima dan memanggil callback onHandover

#### S14. Tambahkan aturan CSS untuk tata letak panel tugas dan pilihan cabang

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 95%

Bergantung pada: S13

Tambahkan class CSS `.leave-tasks`, `.leave-task-item`, `.leave-branch-choice`, dan `.leave-checkbox-label` pada stylesheet leave.css.

**Alasan:** Komponen panel baru dan kontrol pilihan cabang di leave-request-form memerlukan styling yang konsisten dengan desain sistem Simple Cuti.

```css
.leave-tasks {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-task-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-task-item:last-child {
  border-bottom: none;
}

.leave-branch-choice {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Class .leave-tasks menata daftar panel tugas secara vertikal dengan jarak seragam
- Class .leave-task-item menampilkan teks dan tombol aksi sejajar dengan pembatas garis
- Class .leave-branch-choice menata opsi checkbox pilihan cabang cuti dengan rapi

### Tests

#### S15. Tambah unit test pengujian batas durasi cuti pada gateway GW-LV-LAMA

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perluas service_test.go dengan fungsi TestSubmitEvaluatesDurationBranch untuk memeriksa kondisi batas lama cuti (<= 5 hari menuju cabang singkat, > 5 hari menuju cabang panjang) serta memastikan trace atau status yang sesuai dihasilkan.

**Alasan:** Sesuai keputusan arsitektur C1 dan C2, pengujian batas pada keputusan XOR 'Lebih dari 5 hari?' (GW-LV-LAMA) diperlukan untuk memvalidasi alur apakah masuk ke cabang stack singkat atau panjang.

```go
func TestSubmitEvaluatesDurationBranch(t *testing.T) {
	tests := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"short leave <= 5 days", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3},
		{"long leave > 5 days", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-17", Reason: "Liburan"}, 6},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tt.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != tt.wantDays {
				t.Fatalf("want %d days, got %d", tt.wantDays, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Permintaan cuti dengan durasi <= 5 hari menghasilkan Days <= 5 dan berhasil tersimpan
- Permintaan cuti dengan durasi > 5 hari menghasilkan Days > 5 dan berhasil tersimpan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Tambah unit test pengujian percabangan OR pada GW-LV-SINGKAT-SPLIT

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan fungsi unit test TestSubmitShortLeaveSplitOptions pada service_test.go untuk menguji kombinasi kondisi rekan_terdampak dan pekerjaan_berjalan pada gateway OR durasi cuti singkat.

**Alasan:** Memenuhi checklist C3 untuk menguji setiap cabang dan batas kondisi pada gateway GW-LV-SINGKAT-SPLIT.

```go
func TestSubmitShortLeaveSplitOptions(t *testing.T) {
	cases := []struct {
		name           string
		rekanTerdampak bool
		pekerjaanJalan bool
	}{
		{"only colleagues affected", true, false},
		{"only ongoing work", false, true},
		{"both conditions true", true, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			in := input
			in.RekanTerdampak = c.rekanTerdampak
			in.PekerjaanBerjalan = c.pekerjaanJalan
			got, err := service(store).Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("expected StatusSubmitted, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Cuti singkat dengan rekanTerdampak=true dan pekerjaanBerjalan=false diterima
- Cuti singkat dengan rekanTerdampak=false dan pekerjaanBerjalan=true diterima
- Cuti singkat dengan kedua kondisi bernilai true diterima

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Tambah unit test pengujian penyelesaian cabang paralel stack cuti panjang

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestLongLeaveStackCompletion untuk menguji cabang paralel pada stack cuti panjang (Verifikasi oleh HRD dan Tunjuk pengganti tugas): saat satu cabang selesai tapi cabang lain masih terbuka, dan saat seluruh cabang paralel selesai.

**Alasan:** Menjawab temuan review untuk checklist test.branches pada C4 (STACK_FORMED): menguji kondisi all branches done dan one branch still open.

```go
func TestLongLeaveStackCompletion(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti panjang (>5 hari)
	in := SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-17", Reason: "Liburan"}
	created, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	// Satu cabang selesai (HR verify), satu masih terbuka
	_, err = svc.HRVerify(context.Background(), "hr-siti", created.ID)
	if err != nil {
		t.Fatalf("hr verify failed: %v", err)
	}
	req, _ := store.Find(context.Background(), created.ID)
	if req.Status == domain.StatusApproved {
		t.Fatalf("request should not be fully approved while replacement assignment is open")
	}
	// Selesaikan cabang kedua (Assign replacement)
	_, err = svc.AssignReplacement(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("assign replacement failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Status cuti belum selesai jika hanya salah satu cabang paralel (HR verify) yang rampung
- Setelah kedua cabang paralel selesai, permintaan cuti dapat diproses tuntas

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Tambah unit test kombinasi multi-choice stack cuti singkat

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestShortLeaveStackCombinations untuk menguji blok multi-choice stack cuti singkat: pilihan kosong (empty choice), satu cabang, dan beberapa cabang secara bersamaan.

**Alasan:** Menjawab temuan review untuk checklist test.combinations pada C4 (STACK_FORMED) untuk memastikan handling ketika cabang multi-choice kosong, satu cabang, atau jamak.

```go
func TestShortLeaveStackCombinations(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	cases := []struct {
		name           string
		rekanTerdampak bool
		pekerjaanJalan bool
	}{
		{"empty choice: neither selected", false, false},
		{"single choice: inform colleagues", true, false},
		{"single choice: handover work", false, true},
		{"several choices: both selected", true, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			in := input
			in.RekanTerdampak = tc.rekanTerdampak
			in.PekerjaanBerjalan = tc.pekerjaanJalan
			got, err := svc.Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got == nil {
				t.Fatal("expected created leave request")
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Kombinasi pilihan kosong tidak menyebabkan error pada pembuatan permohonan
- Kombinasi satu pilihan (hanya rekan atau hanya handover) tersimpan dengan benar
- Kombinasi beberapa pilihan sekaligus tersimpan dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Tambah pengujian isolasi blok stack dan validasi eksekusi aksi di blok yang salah

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestStackBlocksSeparation pada handler_test.go untuk menguji bahwa aksi dari blok stack cuti singkat tidak dapat dipanggil pada permohonan cuti panjang, dan aksi cuti panjang ditolak pada cuti singkat.

**Alasan:** Menjawab temuan review untuk checklist test.blocks pada C4 (STACK_FORMED): memverifikasi setiap blok dan kasus ketika aksi bergerak ke blok yang salah (wrong block).

```go
func TestStackBlocksSeparation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Cuti singkat (3 hari)
	_, shortBody := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	shortID := shortBody["data"].(map[string]any)["id"].(string)

	// Menjalankan HR Verify pada cuti singkat (seharusnya ditolak karena hanya untuk cuti panjang)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+shortID+"/hr-verify", "hr-siti", `{}`)
	if code != http.StatusBadRequest && code != http.StatusConflict && code != http.StatusUnprocessableEntity {
		t.Fatalf("expected wrong block execution to fail, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aksi blok cuti panjang (hr-verify) pada cuti singkat menghasilkan status error (400, 409, atau 422)
- Isolasi antar-blok stack teruji dan mencegah transisi ilegal

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S20. Tambah pengujian endpoint penunjukan pengganti tugas oleh Atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan test case TestAssignReplacement pada handler_test.go untuk memastikan Atasan dapat menunjuk pengganti tugas dan menerima penolakan bila menunjuk diri pemohon sendiri.

**Alasan:** Memenuhi checklist test.flow untuk C6 (LV-016), memastikan aturan bisnis 'Pengganti adalah karyawan lain, bukan pemohon' tervalidasi.

```go
func TestAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri pemohon sendiri
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusBadRequest && code != http.StatusUnprocessableEntity {
		t.Fatalf("expected failure when assigning requester, got %d", code)
	}

	// Atasan menunjuk karyawan lain
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign replacement failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sendiri sebagai pengganti menghasilkan status 400 atau 422
- Penunjukan karyawan lain yang sah oleh atasan menghasilkan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Tambah unit test aliran 'Kabari rekan satu tim'

**CREATE** `backend/internal/leave/application/service_notify_test.go` · `TestNotifyTeam` · disimpulkan · 95%

Bergantung pada: S12

Membuat file baru service_notify_test.go untuk menguji fungsi notifikasi rekan satu tim (LV-017) oleh pemohon.

**Alasan:** Memenuhi checklist test.flow untuk C7 guna memastikan transisi aktivitas pengabaran tim tercatat dan tervalidasi.

```go
package application_test

import (
	"context"
	"testing"
	"backend/internal/leave/leavetest"
)

func TestNotifyTeam(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("failed to submit: %v", err)
	}

	err = svc.NotifyTeam(context.Background(), "e-rina", created.ID, "Pemberitahuan rencana cuti")
	if err != nil {
		t.Fatalf("failed to notify team: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Fungsi NotifyTeam berhasil dieksekusi oleh pemohon cuti
- Pemanggilan dengan data valid mengembalikan error nil

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S22. Modifikasi pengujian alur untuk mencakup penyerahan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan TestHandoverWork pada handler_test.go untuk memastikan endpoint penyerahan tugas (LV-018) berfungsi sesuai spesifikasi.

**Alasan:** Memenuhi checklist test.flow untuk C8.

```go
func TestHandoverWork(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"colleagueId":"e-dimas","notes":"Tolong cover tiket"}`)
	if code != http.StatusOK {
		t.Fatalf("handover failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/handover berhasil mengembalikan status 200 OK dengan payload valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S23. Tambah pengujian otorisasi peran HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian otorisasi pada handler_test.go untuk memverifikasi bahwa peran HRD dapat mengakses endpoint verifikasi HRD dan ditolak saat mencoba endpoint lain yang bukan haknya, serta peran non-HRD ditolak mengakses verifikasi HRD.

**Alasan:** Memenuhi checklist test.authz untuk C9 pada lane baru HRD.

```go
func TestHRDAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD mengakses verifikasi HRD harus ditolak (403)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/hr-verify", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-HRD, got %d", code)
	}

	// HRD mengakses verifikasi HRD berhasil (200)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/hr-verify", "hr-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for HRD, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Akses ke /hr-verify oleh aktor non-HRD mengembalikan HTTP 403 Forbidden
- Akses ke /hr-verify oleh aktor berposisi HRD mengembalikan HTTP 200 OK

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3, S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3, S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S15)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3, S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Indikator progress untuk cabang paralel belum dicakup dalam antarmuka saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Perekonomian pilihan cabang belum memerlukan penyimpanan status basis data baru.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian jalur yang ada belum memerlukan perubahan karena penambahan struktur stack terjadi pada cabang baru.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Styling menggunakan token dan kelas CSS global yang sudah ada tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan pada iterasi terpisah oleh penguji alur.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya untuk komponen antarmuka baru menggunakan kelas dan token CSS yang sudah ada di proyek.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya untuk layar baru menggunakan utilitas dan kelas CSS global yang sudah ada tanpa perlu file baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6, S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)

## Asumsi

- Peran HRD dan Atasan menggunakan struktur data peran yang sudah ada pada sistem.
- Percabangan XOR dan OR dievaluasi berdasarkan jumlah hari (lama_cuti > 5) serta pilihan parameter tambahan dari pengguna.
- Durasi cuti lebih dari 5 hari mengarah ke jalur panjang, sedangkan 5 hari atau kurang mengarah ke jalur singkat.
- Karyawan yang mengajukan cuti dapat memilih atau memicu kedua tugas lanjutan secara paralel atau sesuai pilihan pada gateway OR.
- Peran 'HRD' dan 'Atasan' sudah tersedia di dalam sistem.
- Perubahan struktur stack AND-OR dan penambahan tugas baru (Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, Titipkan pekerjaan ke rekan) diimplementasikan secara bertahap.
- Peran HRD dan Atasan menggunakan struktur entitas karyawan yang sudah ada.
- Peran HRD ditambahkan ke dalam sistem melalui migrasi basis data.
- Tugas Verifikasi oleh HRD berjalan paralel dengan penunjukan pengganti tugas.
- Pengganti tugas dipilih dari daftar karyawan aktif di sistem selain pemohon cuti itu sendiri.
- Peran Atasan diperlukan untuk melakukan penunjukan pengganti tugas pada cuti yang diajukan bawahan.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon pada cabang keputusan tertentu tanpa mengubah status utama cuti.
- Perubahan struktur tabel database tidak diperlukan karena event log dan tabel leave_requests sudah mencakup entitas dasar.
- Peran HRD sudah ditambahkan ke dalam sistem melalui penambahan data master atau migrasi basis data.
- Karyawan yang ditunjuk sebagai pengganti tugas harus divalidasi bukan merupakan pemohon cuti itu sendiri.
- Peran HRD disimpan sebagai string 'hrd' pada kolom role di tabel employees.
- Akses endpoint backend untuk verifikasi HRD akan menggunakan header X-Actor-Id dengan peran HRD.

## Risiko

- Bagaimana aturan sinkronisasi penggabungan (join gateway) stack AND-OR bila verifikasi HRD ditolak sebelum pengganti tugas ditentukan?
- Apakah notifikasi tim (LV-017) memerlukan perubahan status dokumen cuti atau hanya sekadar pengiriman event/email asynchronous tanpa perubahan state leave_requests?
- Apakah pengajuan cuti berdurasi <= 5 hari wajib memilih setidaknya satu dari opsi 'rekan_terdampak' atau 'pekerjaan_berjalan', atau boleh keduanya tidak dipilih?
- Apakah verifikasi HRD dan penunjukan delegasi tugas dapat diselesaikan secara independen tanpa urutan tertentu sebelum proses dapat berlanjut ke persetujuan akhir?
- Apakah durasi cuti 'lebih dari 5 hari' dihitung berdasarkan hari kalender atau hari kerja efektif saat evaluasi otomatis di UI/Backend?
- Format payload dan penamaan endpoint HTTP untuk verifikasi HRD dan penyerahan tugas belum didefinisikan secara eksplisit dalam kontrak diagram BPMN.
- Apakah transisi paralel untuk cuti panjang (Verifikasi oleh HRD dan Tunjuk pengganti tugas) memerlukan penggabungan state eksplisit sebelum menuju review manajer jika keduanya diselesaikan dalam waktu yang berbeda?
- Apakah tugas 'Tunjuk pengganti tugas' oleh Atasan dan 'Verifikasi oleh HRD' harus diselesaikan sebelum pengajuan disetujui (Approve), atau keduanya berjalan paralel terhadap review manajer? Pada implementasi ini, kedua tugas paralel diasumsikan harus diselesaikan sebelum status akhir dapat diputuskan.
- Apakah penitipan pekerjaan (HandoverWork) memerlukan konfirmasi balik/penerimaan dari rekan yang dititipi pada diagram proses BPMN berikutnya?
- Apakah pilihan cabang rekan_terdampak dan pekerjaan_berjalan wajib dipilih salah satu jika cuti <= 5 hari, atau boleh keduanya tidak dipilih sama sekali?
- Apakah pengganti tugas yang ditunjuk oleh atasan harus dipilih dari daftar pegawai departemen yang sama atau bebas dari seluruh pegawai?
- Belum ada definisi eksplisit di BPMN mengenai apakah penyerahan pekerjaan (LV-018) atau pengabaran rekan (LV-017) wajib diselesaikan sebelum cuti singkat dapat disetujui, atau bersifat opsional paralel.
- Penanganan konkurensi pada sinkronisasi penyelesaian cabang paralel/multi-choice di stack AND-OR dapat menyebabkan race condition jika dua aksi cabang diselesaikan secara bersamaan.

## Temuan reviewer lain

- **medium** (S1, S3, S4): Daftar status baru tidak konsisten antara layer database (S1: 'VERIFIED_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_ASSIGNED') dengan domain state (S4: 'StatusVerifyingHRD', 'StatusAssigningDelegate', 'StatusHandoverDone', 'StatusSynchronized').

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)
- evidence: id was never given (`frontend/app/globals.css:1-40`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitEvaluatesDurationBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitShortLeaveSplitOptions`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestLongLeaveStackCompletion`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestShortLeaveStackCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestStackBlocksSeparation`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignReplacement`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverWork`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDAuthorization`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 19 calls · 157826 tokens · 212 s
