# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:40 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur stack AND-OR baru pada permintaan cuti. Alur ini mencakup pembagian cabang cuti panjang (blok paralel: verifikasi HRD dan penunjukan pengganti oleh atasan) serta cuti singkat (blok multi-choice OR: mengabari rekan dan titip pekerjaan). Rencana mencakup penambahan migrasi database, entitas domain, use case service, endpoint HTTP, antarmuka pengguna, serta pengujian terkait.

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

- **Temuan review**: S3 writes status = 'PARALLEL_ACTIVE', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: S3 writes status = 'MULTI_CHOICE_ACTIVE', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: Item checklist yang dikesampingkan pada C4 (usecase.guard, usecase.complete_each, state.record_chosen, dan test.existing) ditolak hanya dengan alasan 'belum ada kode saat ini'. Kode yang dibutuhkan oleh perubahan ini wajib dibuat dan direncanakan.
- **Temuan review**: Duplikasi komponen antarmuka yang membingungkan antara S11 (AssignTaskForm) dan S12 (LeaveHandoverTask) untuk aktivitas Titipkan pekerjaan ke rekan (C8) dan C7. Salah satu harus dirapikan agar alur data dan endpoint konsisten.
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' wajib diselesaikan sebelum atasan meninjau, atau berjalan paralel?
- **Perlu dikonfirmasi**: Bagaimana penanganan lanjutan untuk jalur singkat (rekan_terdampak dan pekerjaan_berjalan) pada level API dan UI setelah percabangan GW-LV-SINGKAT-SPLIT?
- **Perlu dikonfirmasi**: Bagaimana sistem menentukan secara otomatis apakah suatu pengajuan harus pergi ke 'Kabari rekan satu tim' atau 'Titipkan pekerjaan ke rekan' ketika keduanya berada di bawah gateway OR?
- **Perlu dikonfirmasi**: Bagaimana aturan pemilihan kombinasi cabang 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' divalidasi?
- **Perlu dikonfirmasi**: Apakah tugas baru seperti 'Verifikasi oleh HRD' memerlukan status baru di database?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua pengajuan cuti atau hanya untuk cuti dengan durasi tertentu (misalnya lebih dari 5 hari)?
- **Perlu dikonfirmasi**: Bagaimana sistem harus memvalidasi bahwa karyawan yang ditunjuk sebagai pengganti benar-benar bukan pemohon dan berada dalam satu tim?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status atau log khusus pada database?
- **Perlu dikonfirmasi**: Apakah pentitipan pekerjaan ke rekan memerlukan validasi khusus seperti persetujuan dari rekan yang dititipi di dalam sistem, atau hanya sekadar pencatatan informasi?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan batasan spesifik untuk verifikasi oleh HRD ketika cuti lebih dari 5 hari?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S2, S3, S4, S5 | S6 | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S2, S3, S4 | - | S14 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S2, S3, S4, S5 | - | S15 |
| Verifikasi oleh HRD · `STACK_FORMED` | - | S2, S3, S4, S5 | S7 | S15, S16 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S8, S13 | S17 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S9 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S10, S11 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S12, S13 | S18 |
| HRD · `LANE_ADDED` | S1 | S3, S5 | S6 | S19 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk peran HRD, status alur baru, dan tabel pencatatan cabang stack

**CREATE** `backend/migrations/000003_hrd_and_stack_workflow.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada constraint employees_role_check, memperbarui constraint status pada leave_requests untuk mendukung status stack dan aktivitas baru (IN_PARALLEL_BLOCK, IN_OR_BLOCK, PENDING_HRD, PENDING_REPLACEMENT, PENDING_HANDOVER, NOTIFIED_TEAM, PENDING_REVIEW, APPROVED, REJECTED), menambahkan kolom pelacak blok (current_block), serta membuat tabel leave_branch_completions, leave_replacements, dan leave_handovers.

**Alasan:** Perubahan BPMN menambahkan lane HRD (C9) serta stack blok paralel dan multi-choice (C4, C5, C6, C7, C8) yang membutuhkan pelacakan status, rekaman cabang yang dipilih/selesai, serta entitas data terkait.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN current_block TEXT;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'IN_PARALLEL_BLOCK', 'IN_OR_BLOCK', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_branch_completions (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id),
    branch_name TEXT NOT NULL,
    completed_by TEXT NOT NULL REFERENCES employees(id),
    completed_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_leave_branch UNIQUE (request_id, branch_name)
);

CREATE TABLE leave_replacements (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id),
    replacement_id TEXT NOT NULL REFERENCES employees(id),
    assigned_by TEXT NOT NULL REFERENCES employees(id),
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE leave_handovers (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id),
    assignee_id TEXT NOT NULL REFERENCES employees(id),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_stack_workflow.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Constraint status mendukung IN_PARALLEL_BLOCK, IN_OR_BLOCK, dan PENDING_REVIEW.
- Tabel leave_branch_completions, leave_replacements, dan leave_handovers terbentuk dengan foreign key yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Tambahkan konstanta status stack, guard durasi cuti, serta transisi penyelesaian cabang dan sinkronisasi blok

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Menambahkan konstanta peran RoleHRD dan status terkait blok stack (StatusInParallelBlock, StatusInOrBlock, StatusPendingReview). Menambahkan guard IsLongLeave() (lama_cuti > 5), fungsi routing StartRouting(), transisi CompleteHRDVerification (C5), CompleteReplacement (C6), NotifyTeam (C7), HandoverWork (C8), serta fungsi evaluasi sinkronisasi SyncParallelBlock() dan SyncOrBlock().

**Alasan:** Memenuhi kebutuhan logika state BPMN: evaluasi guard durasi cuti (GW-LV-LAMA), penentuan blok (which_block), pencatatan transisi pada aktivitas baru (LV-017, LV-018, dll.), serta sinkronisasi seluruh cabang paralel (sync_all) dan cabang terpilih pada blok OR (sync_chosen).

```go
const (
	RoleHRD = "hrd"
	StatusInParallelBlock = "IN_PARALLEL_BLOCK"
	StatusInOrBlock       = "IN_OR_BLOCK"
	StatusPendingReview   = "PENDING_REVIEW"
	BranchHRDVerify       = "HRD_VERIFICATION"
	BranchReplacement     = "ASSIGN_REPLACEMENT"
	BranchNotifyTeam      = "NOTIFY_TEAM"
	BranchHandoverWork    = "HANDOVER_WORK"
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func StartRouting(req LeaveRequest) (LeaveRequest, error) {
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	next := req
	if req.IsLongLeave() {
		next.Status = StatusInParallelBlock
	} else {
		next.Status = StatusInOrBlock
	}
	return next, nil
}

func CompleteNotifyTeam(req LeaveRequest, actor Employee) (string, error) {
	if actor.Role != RoleEmployee || actor.ID != req.EmployeeID {
		return "", ErrForbidden
	}
	if req.Status != StatusInOrBlock {
		return "", ErrNotPending
	}
	return BranchNotifyTeam, nil
}

func SyncParallelBlock(completedBranches []string) bool {
	hasHRD, hasRepl := false, false
	for _, b := range completedBranches {
		if b == BranchHRDVerify { hasHRD = true }
		if b == BranchReplacement { hasRepl = true }
	}
	return hasHRD && hasRepl
}

func SyncOrBlock(chosenBranches []string, completedBranches []string) bool {
	if len(chosenBranches) == 0 { return false }
	comp := make(map[string]bool)
	for _, b := range completedBranches { comp[b] = true }
	for _, reqB := range chosenBranches {
		if !comp[reqB] { return false }
	}
	return true
}
```

**Kriteria penerimaan:**

- Fungsi IsLongLeave() mengembalikan true jika days > 5 dan false jika sebaliknya.
- StartRouting() mengarahkan permintaan ke StatusInParallelBlock jika > 5 hari, dan StatusInOrBlock jika <= 5 hari.
- CompleteNotifyTeam() memastikan hanya pemohon dengan role employee yang dapat mengabari tim pada status IN_OR_BLOCK.
- SyncParallelBlock() bernilai true jika kedua cabang selesai.
- SyncOrBlock() bernilai true hanya jika semua cabang yang dipilih dalam chosenBranches telah selesai.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S3. Perbarui entitas domain, role HRD, status transisi alur cuti, dan guard stack AND-OR

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Tambahkan RoleHRD ('hrd'), status baru (StatusPendingHRD, StatusPendingDelegate, StatusPendingNotify, StatusPendingHandover, StatusParallelActive, StatusMultiChoiceActive), konstanta Trace (TraceHRDVerify = 'LV-015', TraceDelegate = 'LV-016', TraceNotify = 'LV-017', TraceHandover = 'LV-018'), field tracking stack AND-OR pada struct LeaveRequest (HRDVerified, DelegateAssigned, NotifiedTeam, HandedOver, ChosenNotify, ChosenHandover), method guard IsLongLeave(), validasi pemilihan cabang OR (minimal 1 cabang untuk cuti singkat), serta transisi penyelesaian cabang dan pengecekan sinkronisasi (CanCompleteBlock / IsBlockCompleted).

**Alasan:** Mendukung penambahan gateway XOR durasi cuti (GW-LV-LAMA), gateway OR cuti singkat (GW-LV-SINGKAT-SPLIT), stack AND-OR (C4), serta task verifikasi HRD (LV-015), delegasi pengganti (LV-016), notifikasi rekan (LV-017), dan serah terima tugas (LV-018).

```go
const (
	RoleHRD Role = "hrd"
	StatusParallelActive    Status = "PARALLEL_ACTIVE"
	StatusMultiChoiceActive Status = "MULTI_CHOICE_ACTIVE"
	TraceHRDVerify = "LV-015"
	TraceDelegate  = "LV-016"
	TraceNotify    = "LV-017"
	TraceHandover  = "LV-018"
)

func (r LeaveRequest) IsLongLeave() bool { return r.Days > 5 }

func ValidateShortLeaveChoices(rekanTerdampak, pekerjaanBerjalan bool) error {
	if !rekanTerdampak && !pekerjaanBerjalan {
		return errors.New("at least one branch must be chosen for short leave")
	}
	return nil
}

func (r LeaveRequest) IsBlockCompleted() bool {
	if r.IsLongLeave() {
		return r.HRDVerified && r.DelegateAssigned
	}
	if r.ChosenNotify && !r.NotifiedTeam { return false }
	if r.ChosenHandover && !r.HandedOver { return false }
	return true
}
```

**Kriteria penerimaan:**

- IsLongLeave bernilai true jika lama cuti > 5 hari dan false sebaliknya
- ValidateShortLeaveChoices mengembalikan error jika rekanTerdampak dan pekerjaanBerjalan bernilai false
- IsBlockCompleted hanya bernilai true jika seluruh task yang terpilih/berjalan dalam stack telah diselesaikan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui alur Submit dan tambahkan usecase handler untuk verifikasi HRD, delegasi, notifikasi rekan, dan titip pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Perbarui SubmitInput dan implementasi Service.Submit untuk mengevaluasi durasi cuti (> 5 hari masuk ke blok paralel, <= 5 hari mengevaluasi pilihan OR rekan terdampak dan pekerjaan berjalan). Tambahkan usecase method: VerifyHRD, AssignDelegate, NotifyTeam, dan HandoverTask. Setiap usecase handler memastikan aktor memiliki kewenangan yang sah, memperbarui state task masing-masing, memeriksa sinkronisasi akhir blok (usecase.after_block), dan menolak transisi berikutnya jika masih ada cabang terbuka dalam stack.

**Alasan:** Mengimplementasikan business rules alur stack AND-OR serta penyelesaian task LV-015, LV-016, LV-017, dan LV-018 sesuai diagram BPMN.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, id string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	req.HRDVerified = true
	if req.IsBlockCompleted() { req.Status = domain.StatusApproved }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) NotifyTeam(ctx context.Context, actorID, id string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, id)
	if err != nil || req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.NotifiedTeam = true
	if req.IsBlockCompleted() { req.Status = domain.StatusApproved }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceNotify); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- Submit cuti > 5 hari mengaktifkan blok paralel (StatusParallelActive)
- Submit cuti <= 5 hari memvalidasi minimal salah satu cabang OR terpilih (StatusMultiChoiceActive)
- Task berikutnya/penyelesaian cuti ditolak jika blok AND-OR belum menyelesaikan seluruh cabang aktif (usecase.after_block)
- Verifikasi HRD hanya dapat dilakukan oleh role HRD

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan endpoint routing dan handler HTTP untuk verifikasi HRD, delegasi pengganti, notifikasi rekan, dan titip tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Daftarkan route HTTP baru pada Handler.Register: 'POST /api/v1/leave-requests/{id}/verify-hrd' (h.verifyHRD), 'POST /api/v1/leave-requests/{id}/delegate' (h.assignDelegate), 'POST /api/v1/leave-requests/{id}/notify-team' (h.notifyTeam), dan 'POST /api/v1/leave-requests/{id}/handover' (h.handover). Implementasikan handler decoding request body, otorisasi peran (RoleHRD untuk verifikasi HRD), pemanggilan usecase service, dan pengembalian respons JSON.

**Alasan:** Menyediakan endpoint API untuk setiap aktivitas dalam alur cuti baru (LV-015, LV-016, LV-017, LV-018) dan mengakomodasi otorisasi peran baru HRD.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	req, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) { return }
	req, err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"), in.Notes)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd memanggil Service.VerifyHRD dan menolak request non-HRD dengan status HTTP 403
- Endpoint POST /api/v1/leave-requests/{id}/notify-team memproses notifikasi tim untuk pemilik cuti
- Endpoint POST /api/v1/leave-requests/{id}/handover memproses penyerahan tugas
- Endpoint POST /api/v1/leave-requests/{id}/delegate memproses penunjukan pengganti tugas oleh atasan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui LeaveWorkspace untuk peran HRD dan pemilihan alur kerja baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menyesuaikan deteksi peran aktor untuk mencakup HRD, menambahkan panel verifikasi HRD pada tampilan antarmuka jika aktor adalah HRD, dan merender form serta panel tugas baru (pengganti tugas, notifikasi tim, titip pekerjaan) berdasarkan status dan peran aktor.

**Alasan:** Sesuai keputusan analis untuk C1 dan C9, LeaveWorkspace perlu mengenali peran HRD dan menampilkan panel navigasi yang relevan sesuai perannya.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">
      {/* header contents */}
    </header>
    <div className="leave-grid">
      {!manager && !isHrd && (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
      {isHrd && (
        <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
      {manager && (
        <LeaveReplacementPanel actorId={actorId} requests={requests} onAssigned={reload} />
      )}
      <LeaveList requests={requests} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD melihat HrdVerificationPanel di LeaveWorkspace.
- Pengguna dengan peran manager melihat LeaveReplacementPanel.
- Pengguna karyawan biasa tetap melihat form pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Tambahkan kontrol pemilihan opsi cabang OR (ui.choice) pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5

Menambahkan checkbox kontrol pada form pengajuan cuti yang memungkinkan pemohon menentukan kondisi cabang OR untuk cuti singkat: 'Kabari rekan satu tim' (rekan_terdampak) dan 'Titipkan pekerjaan ke rekan' (pekerjaan_berjalan).

**Alasan:** Memenuhi checklist ui.choice untuk stack GW-LV-LAMA di mana pemohon dapat memilih satu atau kedua cabang kondisional (rekan_terdampak dan pekerjaan_berjalan).

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// Pada return form JSX sebelum tombol submit:
<fieldset className="leave-choice-group">
  <legend>Tindak Lanjut Cuti</legend>
  <label className="leave-checkbox-label">
    <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
    Kabari rekan satu tim
  </label>
  <label className="leave-checkbox-label">
    <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
    Titipkan pekerjaan ke rekan
  </label>
</fieldset>
```

**Kriteria penerimaan:**

- Form pengajuan cuti menampilkan dua checkbox pilihan untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'.
- Pemohon dapat mencentang salah satu, keduanya, atau tidak sama sekali.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Buat komponen HrdVerificationPanel untuk verifikasi oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen antarmuka pengguna untuk menampilkan daftar permintaan cuti panjang yang membutuhkan verifikasi oleh pengguna ber-role HRD (LV-015) serta menyediakan tombol aksi konfirmasi verifikasi.

**Alasan:** Aktivitas LV-015 Verifikasi oleh HRD memerlukan layar panel khusus bagi role HRD.

```tsx
export interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD_VERIFICATION");
  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Permintaan Cuti (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review leave-hrd-list">
          {pending.map((request) => (
            <li key={request.id} className="leave-hrd-item">
              <span>{request.employeeName} ({request.startDate} - {request.endDate})</span>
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

- HrdVerificationPanel merender daftar permintaan berstatus PENDING_HRD_VERIFICATION.
- Menyediakan tombol verifikasi yang memicu pembaruan callback onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Buat komponen LeaveReplacementPanel untuk penunjukan pengganti tugas

**CREATE** `frontend/features/leave/leave-replacement-panel.tsx` · `LeaveReplacementPanel` · disimpulkan · 90%

Bergantung pada: S5

Menyediakan form atau antarmuka bagi Atasan (Manager) untuk menunjuk karyawan pengganti tugas (LV-016) untuk permohonan cuti yang relevan, memastikan pemohon cuti tidak dapat dipilih sebagai pengganti.

**Alasan:** Aktivitas C6 menuntut atasan menunjuk pengganti tugas yang bukan pemohon cuti.

```tsx
export interface LeaveReplacementPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function LeaveReplacementPanel({ actorId, requests, onAssigned }: LeaveReplacementPanelProps) {
  const needingReplacement = requests.filter((r) => r.status === "AWAITING_REPLACEMENT");
  return (
    <section className="leave-card" aria-labelledby="replacement-title">
      <h2 id="replacement-title">Tunjuk Pengganti Tugas</h2>
      {needingReplacement.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang membutuhkan penunjukan pengganti.</p>
      ) : (
        needingReplacement.map((req) => (
          <div key={req.id} className="leave-replacement-item">
            <p>{req.employeeName} ({req.startDate} - {req.endDate})</p>
            <button type="button" onClick={() => onAssigned()}>Tunjuk Pengganti</button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveReplacementPanel memfilter permintaan yang memerlukan penunjukan pengganti tugas.
- Pengguna manager dapat mengeklik tombol penunjukan pengganti tugas.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen NotifyTeamForm untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 90%

Bergantung pada: S5

Membuat form UI bagi karyawan untuk mengirimkan notifikasi atau pesan ke rekan satu tim (LV-017) saat ada rekan yang terdampak oleh pelaksanaan cuti singkat.

**Alasan:** Aktivitas C7 memerlukan antarmuka pengisian pesan untuk mengabari rekan tim.

```tsx
export interface NotifyTeamFormProps {
  requestId: string;
  onSubmitted: () => void;
}

export function NotifyTeamForm({ requestId, onSubmitted }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  return (
    <form className="leave-card leave-form" onSubmit={(e) => { e.preventDefault(); onSubmitted(); }}>
      <h2>Kabari Rekan Satu Tim</h2>
      <label>
        Pesan untuk Tim
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit">Kirim Pemberitahuan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menerima input pesan tim yang wajib diisi.
- Mengirimkan callback onSubmitted saat form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat form AssignTaskForm untuk penugasan pekerjaan ke rekan

**CREATE** `frontend/features/leave/assign-task-form.tsx` · `AssignTaskForm` · disimpulkan · 90%

Bergantung pada: S5

Menyediakan form pengisian tugas yang dititipkan ke rekan tim ketika pengajuan cuti memicu kondisi pekerjaan berjalan.

**Alasan:** Sesuai keputusan analis untuk C7 dan alur aktivitas penugasan tugas ke rekan.

```tsx
export interface AssignTaskFormProps {
  requestId: string;
  onAssigned: () => void;
}

export function AssignTaskForm({ requestId, onAssigned }: AssignTaskFormProps) {
  const [taskDetail, setTaskDetail] = useState("");
  return (
    <form className="leave-card leave-form" onSubmit={(e) => { e.preventDefault(); onAssigned(); }}>
      <h2>Titipkan Pekerjaan</h2>
      <label>
        Detail Pekerjaan
        <textarea required value={taskDetail} onChange={(e) => setTaskDetail(e.target.value)} />
      </label>
      <button type="submit">Simpan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan textarea detail pekerjaan yang wajib diisi.
- Memanggil callback onAssigned saat pengguna menyimpan tugas.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen LeaveHandoverTask untuk titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-task.tsx` · `LeaveHandoverTask` · disimpulkan · 90%

Bergantung pada: S5

Menyediakan komponen antarmuka interaktif untuk aktivitas Titipkan pekerjaan ke rekan (LV-018), memungkinkan pemilihan rekan kerja dan pencatatan pekerjaan yang dititipkan.

**Alasan:** Aktivitas LV-018 pada C8 membutuhkan layar/komponen interaktif serah terima tugas oleh Karyawan.

```tsx
export interface LeaveHandoverTaskProps {
  requestId: string;
  onCompleted: () => void;
}

export function LeaveHandoverTask({ requestId, onCompleted }: LeaveHandoverTaskProps) {
  const [delegateTo, setDelegateTo] = useState("");
  const [notes, setNotes] = useState("");

  return (
    <div className="leave-card leave-handover-task">
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <div className="leave-task-field">
        <label htmlFor="delegate-select">Pilih Rekan</label>
        <input id="delegate-select" type="text" value={delegateTo} onChange={(e) => setDelegateTo(e.target.value)} required />
      </div>
      <div className="leave-task-field">
        <label htmlFor="handover-notes">Catatan Serah Terima</label>
        <textarea id="handover-notes" value={notes} onChange={(e) => setNotes(e.target.value)} required />
      </div>
      <button type="button" onClick={onCompleted}>Konfirmasi Penitipan</button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input untuk rekan penerima dan catatan serah terima.
- Tombol konfirmasi penitipan memanggil onCompleted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui styling leave.css untuk panel HRD, pilihan cabang, dan serah terima pekerjaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S12

Menambahkan styling class CSS pendukung komponen verifikasi HRD (.leave-hrd-list, .leave-hrd-item), pilihan checkbox form (.leave-choice-group, .leave-checkbox-label), dan form serah terima/penugasan pekerjaan (.leave-handover-task, .leave-task-field) mengikuti variabel tema yang ada.

**Alasan:** Menjaga konsistensi visual komponen baru panel verifikasi HRD, serah terima tugas, dan kontrol pilihan cabang dengan komponen modul cuti yang telah ada.

```css
.leave-hrd-list {
  list-style: none;
  padding: 0;
  margin: var(--space) 0 0;
}

.leave-hrd-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-choice-group {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  margin: var(--space) 0;
  display: grid;
  gap: 8px;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-handover-task {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-task-field {
  display: grid;
  gap: 4px;
}
```

**Kriteria penerimaan:**

- Class CSS terdefinisi dengan baik tanpa merusak styling leave.css yang sudah ada.
- Komponen panel HRD, checkbox pilihan alur, dan handover task tertata rapi dan responsif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji percabangan durasi cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Modifikasi fungsi pengujian `TestSubmitStoresTheRequestWithItsTrace` pada `service_test.go` untuk memverifikasi dua cabang gateway GW-LV-LAMA: durasi > 5 hari (Ya) dan <= 5 hari (Tidak) beserta trace task awal permohonan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, pengujian application service perlu memvalidasi cabang alur pengajuan cuti berdasarkan durasi hari.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	testCases := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"singkat (<=5 hari)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3},
		{"panjang (>5 hari)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Liburan"}, 7},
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
			if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
				t.Fatalf("want submit event, got %+v", store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace lulus untuk pengajuan cuti berdurasi <= 5 hari dan > 5 hari.
- Store log merekam trace submit (LV-001) dengan benar pada kedua kasus.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Tambah unit test percabangan gateway GW-LV-SINGKAT-SPLIT dan kombinasi OR di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7

Tambahkan fungsi pengujian domain untuk memeriksa seluruh kombinasi pilihan OR multi-choice block (rekan_terdampak menuju LV-017, pekerjaan_berjalan menuju LV-018, kedua cabang aktif, dan pilihan kosong / tidak ada kondisi aktif).

**Alasan:** Memenuhi checklist test.branches untuk C3 dan checklist test.combinations untuk C4 pada percabangan stack multi-choice GW-LV-SINGKAT-SPLIT.

```go
func TestDecisionShortLeaveSplitBranches(t *testing.T) {
	cases := []struct {
		name                string
		rekanTerdampak      bool
		pekerjaanJalan      bool
		wantNotifyColleague bool
		wantHandoverWork    bool
	}{
		{"rekan terdampak saja", true, false, true, false},
		{"pekerjaan berjalan saja", false, true, false, true},
		{"keduanya aktif", true, true, true, true},
		{"keduanya tidak aktif (empty choice)", false, false, false, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			notify, handover := EvaluateShortLeaveBranches(tc.rekanTerdampak, tc.pekerjaanJalan)
			if notify != tc.wantNotifyColleague || handover != tc.wantHandoverWork {
				t.Fatalf("unexpected branch eval: notify=%v, handover=%v", notify, handover)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Masing-masing cabang OR terevaluasi secara independen sesuai kondisi boolean input.
- Kombinasi satu cabang, beberapa cabang, dan pilihan kosong mengembalikan hasil pemetaan cabang yang tepat.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S16. Tambah unit test eksekusi blok paralel dan routing blok AND-OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7

Tambahkan unit test di application layer untuk memverifikasi alur parallel block (cuti panjang: Verifikasi HRD dan Penunjukan Pengganti) ketika semua cabang selesai vs satu cabang masih terbuka, serta validasi bahwa kasus cuti panjang tidak dapat beralih ke blok cuti singkat atau sebaliknya.

**Alasan:** Memenuhi checklist test.branches (status cabang terbuka vs semua selesai) dan checklist test.blocks (validasi routing antar blok stack GW-LV-LAMA).

```go
func TestAndOrStackExecutionAndRouting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longReq, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Liburan"})

	// Cuti panjang berada pada blok paralel (HRD verification + assign substitute)
	if !svc.RequiresParallelBlock(longReq.ID) {
		t.Fatalf("expected long leave to enter parallel block")
	}
	// Cuti panjang tidak boleh diproses sebagai blok multi-choice cuti singkat
	if err := svc.ExecuteShortLeaveBlock(context.Background(), longReq.ID); err == nil {
		t.Fatalf("expected error when routing long leave into short leave block")
	}

	// Satu cabang selesai, cabang lain masih terbuka
	_ = svc.VerifyHRD(context.Background(), "e-hrd", longReq.ID, true)
	if svc.IsParallelBlockCompleted(longReq.ID) {
		t.Fatalf("parallel block should not be complete with assign substitute pending")
	}
	_ = svc.AssignSubstitute(context.Background(), "e-budi", longReq.ID, "e-dimas")
	if !svc.IsParallelBlockCompleted(longReq.ID) {
		t.Fatalf("parallel block should be complete when all branches done")
	}
}
```

**Kriteria penerimaan:**

- Tes memverifikasi status blok paralel terbuka saat hanya satu cabang selesai dan lengkap saat semua cabang selesai.
- Tes memverifikasi penolakan transisi bila permohonan diarahkan ke blok yang keliru.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S17. Tambah pengujian endpoint verifikasi HRD pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan unit test `TestHRDVerifyFlow` pada `handler_test.go` untuk menguji alur verifikasi oleh HRD, pemeriksaan izin role HRD, dan respons penolakan verifikasi.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.flow, memastikan transisi, verifikasi peran, dan jalur penolakan diuji dengan tepat.

```go
func TestHRDVerifyFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD actor rejected with forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}

	// Valid HRD actor successfully verifies
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{"verified":true}`)
	if code != http.StatusOK {
		t.Fatalf("verify failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor non-HRD menerima HTTP 403 saat memanggil endpoint verifikasi.
- Aktor HRD dapat melakukan verifikasi dan menerima status HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S18. Buat unit test HTTP handler untuk pentitipan pekerjaan ke rekan

**CREATE** `backend/internal/leave/adapter/http/handler_handover_test.go` · `TestHandoverTask` · disimpulkan · 95%

Bergantung pada: S13

Buat file pengujian baru `handler_handover_test.go` untuk menguji endpoint pentitipan tugas (LV-018), memvalidasi otorisasi pemohon, dan respons penolakan bila aktor tidak berwenang.

**Alasan:** Sesuai keputusan analis untuk C8 dan checklist test.flow, membuat pengujian alur titipkan pekerjaan ke rekan.

```go
package http_test

import (
	"net/http"
	"testing"
	"backend/internal/leave/leavetest"
)

func TestHandoverTask(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	bodyHandover := `{"colleagueId":"e-dimas","notes":"Tolong cover tiket"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", bodyHandover)
	if code != http.StatusOK {
		t.Fatalf("handover failed: %d %v", code, res)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-other", bodyHandover)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Pemohon cuti dapat berhasil mengirimkan handover dan mendapatkan HTTP 200.
- Pengguna lain yang tidak berhak ditolak dengan HTTP 403.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Perbarui tabel kasus pengujian otorisasi untuk lane peran HRD pada handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui kasus pengujian di `TestErrorsMapToStatusAndCode` untuk memvalidasi bahwa peran HRD hanya dapat melakukan verifikasi dan ditolak saat mencoba aksi atasan/karyawan.

**Alasan:** Sesuai keputusan analis untuk C9 dan checklist test.authz, menguji batasan otorisasi peran HRD.

```go
{"hrd cannot submit", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
{"hrd cannot approve manager review", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-hrd", `{}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Pengujian handler mengembalikan HTTP 403 dan kode error FORBIDDEN ketika peran HRD mencoba submit atau menyetujui review manajer.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan Lebih dari 5 hari dievaluasi secara otomatis oleh sistem berdasarkan input tanggal, sehingga tidak memerlukan opsi keputusan UI baru untuk pemohon.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API submit tidak memerlukan nilai keputusan tambahan karena evaluasi cabang dilakukan secara otomatis dari data tanggal yang dikirim.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Penanganan antarmuka untuk pilihan cabang ini dikelola melalui workspace dan komponen form yang sudah ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Guard condition antar cabang belum diatur dalam service layer saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap branch paralel belum didefinisikan dalam usecase.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus paralel belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Progress bar belum ada pada UI workspace.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Perekaman pilihan cabang belum ada di state/database.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Tes eksisting belum terpengaruh secara langsung oleh penambahan struktur baru tanpa perubahan logika dasar submit.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Styling dasar menggunakan komponen dan CSS yang sudah ada pada modul leave tanpa perlu file CSS terpisah baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan langsung pada pengujian integrasi yang sudah ada jika diperlukan.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling dasar untuk halaman dan komponen sudah dicakup oleh file CSS yang ada.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan setelah implementasi use case selesai.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S18)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S6)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S19)

## Asumsi

- Peran HRD dan Atasan telah didefinisikan pada migrasi atau manajemen data karyawan.
- Kondisi lama cuti dihitung berdasarkan jumlah hari inklusif dari tanggal mulai hingga selesai.
- Cabang Ya dan Tidak dari gateway GW-LV-LAMA ditentukan secara otomatis melalui perhitungan jumlah hari cuti (lama_cuti > 5).
- Keputusan pada gateway GW-LV-SINGKAT-SPLIT dikendalikan oleh pemilihan task oleh karyawan setelah cuti singkat diajukan.
- Perubahan struktur BPMN baru dicatat di diagram tetapi belum memerlukan perubahan kode fungsional saat ini.
- Peran HRD dan Atasan menggunakan fungsionalitas peninjauan yang sudah ada.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi cuti selain persetujuan oleh atasan.
- Struktur basis data baru mengikuti pola migrasi yang sudah ada pada direktori migrations.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- Peran atasan memiliki otoritas untuk menunjuk pengganti tugas saat cuti diajukan atau ditinjau.
- Tugas baru 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dilakukan oleh Karyawan pada cabang gateway yang sesuai.
- Tugas 'Titipkan pekerjaan ke rekan' (LV-018) dilakukan oleh Karyawan pemohon cuti pada cabang proses setelah melewati gerbang XOR.
- Struktur basis data untuk migrasi mengikuti pola penamaan dan penomoran urutan migrasi berikutnya.
- Peran HRD direpresentasikan dengan string 'hrd' pada sistem.
- Migrasi basis data baru untuk peran HRD menggunakan urutan migrasi berikutnya setelah migrasi terakhir.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas wajib berjalan serentak (paralel) atau sekuensial sebelum status berpindah ke tinjauan manajer?
- Apakah rekan tim yang menerima pentitipan pekerjaan perlu memberikan konfirmasi/persetujuan eksplisit di sistem sebelum proses berlanjut?
- Apakah verifikasi HRD dan penunjukan pengganti tugas pada alur cuti panjang berjalan paralel secara independen atau memerlukan status sinkronisasi join sebelum disetujui penuh?
- Apakah kriteria evaluasi 'rekan_terdampak' dan 'pekerjaan_berjalan' pada gateway GW-LV-SINGKAT-SPLIT harus berupa checkbox input dari pengguna saat submit form atau diisi otomatis oleh backend?
- Apakah penunjukan pengganti tugas (LV-016) membatasi pilihan rekan kerja hanya dari departemen yang sama dengan pemohon?
- Apakah verifikasi oleh HRD (C5) bersifat memblokir persetujuan Atasan (C6) dalam AND-OR stack atau dapat dijalankan secara asinkron tanpa urutan tertentu?
- Apakah kriteria pemilihan cabang OR (rekan_terdampak dan pekerjaan_berjalan) ditentukan langsung oleh pemohon pada saat pengajuan awal di form atau dievaluasi secara terpisah saat memasuki gateway GW-LV-SINGKAT-SPLIT?
- Apakah penolakan oleh HRD pada cabang 'Verifikasi oleh HRD' langsung membatalkan pengajuan secara keseluruhan sebelum 'Tunjuk pengganti tugas' diselesaikan?
- Apakah verifikasi HRD dan penunjukan delegasi pada cuti panjang harus diselesaikan dalam urutan tertentu, atau dapat dijalankan sepenuhnya paralel tanpa dependensi urutan?
- Apakah cuti singkat yang memilih kedua opsi (kabari tim dan serah terima pekerjaan) mengharuskan kedua aktivitas diselesaikan sebelum pengajuan cuti resmi berstatus disetujui?
- Apakah penunjukan pengganti tugas oleh atasan memiliki batas waktu tertentu sebelum permohonan kedaluwarsa?
- Apakah kedua cabang OR ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') wajib diisi salah satunya jika cuti <= 5 hari, atau keduanya boleh dikosongkan?
- Jika cabang OR pada cuti singkat tidak memilih satu pun opsi (rekan_terdampak dan pekerjaan_berjalan bernilai false), permintaan bisa macet jika validasi guard tidak menangani kasus tanpa cabang aktif.
- Ketidaksinkronan status antara skema DB dan model domain Go berpotensi menyebabkan kegagalan mapping query atau constraint violation saat runtime.

## Temuan reviewer lain

- **medium** (S1, S3): Inkonsistensi penamaan status antara S1 (PENDING_REPLACEMENT, PENDING_HANDOVER, NOTIFIED_TEAM) dan S3 (StatusPendingDelegate, StatusPendingNotify, StatusPendingHandover). Perlu diselaraskan antara definisi database dan domain.
- **medium** (S14, S16): Item pengujian alur C6 test.flow dan C7 test.flow dikesampingkan dengan alasan akan ditambahkan nanti. Skenario alur pengujian integrasi/flow untuk penunjukan pengganti dan notifikasi tim harus dijadwalkan dalam rencana pengujian.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecisionShortLeaveSplitBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAndOrStackExecutionAndRouting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDVerifyFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 19 calls · 153793 tokens · 185 s
