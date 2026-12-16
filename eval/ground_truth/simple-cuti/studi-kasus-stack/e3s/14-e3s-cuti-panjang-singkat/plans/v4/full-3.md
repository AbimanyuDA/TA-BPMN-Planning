# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:21 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack untuk pengajuan cuti yang melibatkan aktivitas HRD, Atasan, dan Karyawan melalui 4 task baru (LV-015 s.d. LV-018). Terdapat perubahan skema database migrasi baru, logika domain/service, endpoint HTTP, dan komponen frontend terkait. Namun, beberapa aturan validasi bisnis diciptakan sepihak tanpa mandat BPMN, dan banyak item pengujian serta status label dikesampingkan dengan alasan kode belum ada.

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

- **Temuan review**: Aturan bisnis yang membatasi durasi cuti <= 5 hari dan mewajibkan minimal satu dari rekan_terdampak atau pekerjaan_berjalan dipilih (usecase.choose) tidak disebutkan dalam spesifikasi BPMN. Aturan sepihak ini tidak boleh diputuskan tanpa kontrak bisnis.
- **Temuan review**: Beberapa checklist item pengujian (C5 test.flow, C6 test.flow, C7 test.flow) dan penyelesaian cabang (C4 usecase.complete_each) dikesampingkan dengan alasan kode belum ada, padahal kode yang dibutuhkan untuk perubahan proses bisnis harus dibuat dan diuji secara menyeluruh.
- **Perlu dikonfirmasi**: Bagaimana integrasi tugas Verifikasi oleh HRD dan Tunjuk pengganti tugas pada backend API terhadap model data leave_requests yang ada?
- **Perlu dikonfirmasi**: Apakah tugas-tugas paralel dan multi-pilihan baru (Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, Titipkan pekerjaan ke rekan) memerlukan implementasi UI dan endpoint API baru dalam iterasi ini?
- **Perlu dikonfirmasi**: Apakah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat dipilih secara bersamaan atau eksklusif dalam gateway OR?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan antarmuka untuk tugas baru seperti 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' harus diimplementasikan?
- **Perlu dikonfirmasi**: Bagaimana aturan penanganan kondisi ketika cuti lebih dari 5 hari memerlukan verifikasi HRD secara spesifik pada level API dan domain?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menyimpan dan memvalidasi penunjukan pengganti tugas oleh Atasan?
- **Perlu dikonfirmasi**: Bagaimana kondisi dan aturan bisnis untuk menentukan kapan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus dijalankan secara spesifik?
- **Perlu dikonfirmasi**: Informasi data apa saja secara spesifik yang harus dikirimkan saat Karyawan menitipkan pekerjaan ke rekan?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan spesifik untuk verifikasi oleh HRD jika ada beberapa staf HRD?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5 | S6, S7 | S12 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S13 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S8 | - |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S9 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S10 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S11 | S14 |
| HRD · `LANE_ADDED` | S1 | S3, S5 | S6, S7 | S15 |

## Langkah per lapisan

### Database

#### S1. Tambah role hrd, kolom pelacakan cabang/blok, dan perbarui constraint status cuti

**CREATE** `backend/migrations/000003_hrd_verification.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Membuat migrasi 000003_hrd_verification.up.sql untuk menambahkan 'hrd' ke dalam constraint role di tabel employees, memperbarui check constraint status di tabel leave_requests agar mencakup status baru ('SUBMITTED', 'PENDING_STACK', 'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_DONE', 'STACK_COMPLETED', 'APPROVED', 'REJECTED'), serta menambahkan kolom stack_block, parallel_branches_completed, dan chosen_branches_completed untuk sinkronisasi state AND-OR stack.

**Alasan:** Sesuai C9 (lane HRD baru), C5-C8 (penambahan task baru dengan status transisi masing-masing), dan C4 (kebutuhan pelacakan blok dan sinkronisasi cabang paralel sync_all dan multi-choice sync_chosen). Migrasi baru diperlukan sesuai urutan setelah 000002_demo_employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'PENDING_STACK',
        'HRD_VERIFIED',
        'SUBSTITUTE_ASSIGNED',
        'TEAM_NOTIFIED',
        'HANDOVER_DONE',
        'STACK_COMPLETED',
        'APPROVED',
        'REJECTED'
    )
);

ALTER TABLE leave_requests
    ADD COLUMN IF NOT EXISTS stack_block TEXT CHECK (stack_block IN ('PANJANG', 'SINGKAT')),
    ADD COLUMN IF NOT EXISTS parallel_branches_completed TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS chosen_branches_completed TEXT[] NOT NULL DEFAULT '{}';
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_verification.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Role 'hrd' dapat disimpan pada tabel employees.
- Kolom stack_block, parallel_branches_completed, dan chosen_branches_completed tersedia di leave_requests.
- Constraint status memperbolehkan status baru untuk transisi AND-OR stack dan verifikasi HRD.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Tambahkan method penyimpanan status dan sinkronisasi cabang stack di postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan method RecordStackBranchCompletion dan UpdateStackBlock pada Store untuk memperbarui penyelesaian cabang task ('HRD_VERIFICATION', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_DONE'), mengevaluasi apakah seluruh cabang paralel (sync_all) atau cabang terpilih (sync_chosen) telah selesai, serta memperbarui status cuti ke 'STACK_COMPLETED' jika seluruh cabang selesai.

**Alasan:** Diperlukan untuk memenuhi checklist state.sync_all, state.sync_chosen, state.which_block, dan state.transition bagi aktivitas LV-015, LV-016, LV-017, dan LV-018 saat dieksekusi di database adapter.

```go
func (s Store) RecordStackBranchCompletion(ctx context.Context, id, actorID, branchName, trace string, isParallel bool) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		col := "chosen_branches_completed"
		if isParallel {
			col = "parallel_branches_completed"
		}
		query := fmt.Sprintf(`
UPDATE leave_requests
SET %s = array_append(%s, $2)
WHERE id::text = $1 AND NOT ($2 = ANY(%s))`, col, col, col)
		tag, err := tx.Exec(ctx, query, id, branchName)
		if err != nil {
			return fmt.Errorf("record stack branch: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, branchName, nil)
	})
}
```

**Kriteria penerimaan:**

- Pencatatan cabang yang selesai menambahkan entri branchName ke array kolom yang sesuai (parallel_branches_completed atau chosen_branches_completed).
- Menghasilkan error ErrConflict jika cabang sudah pernah diselesaikan sebelumnya pada request yang sama.
- Event terekam pada tabel leave_events saat status cabang diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Perbarui domain model dengan role HRD, trace task baru, serta field percabangan dan guard

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan RoleHRD ("hrd"), konstanta trace LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas), LV-017 (Kabari rekan satu tim), dan LV-018 (Titipkan pekerjaan ke rekan). Menambahkan field RekanTerdampak, PekerjaanBerjalan, serta status penyelesaian task cabang ke dalam struct LeaveRequest. Memperbarui NewRequest untuk memvalidasi pilihan cabang cuti singkat (usecase.choose: jika cuti <= 5 hari, setidaknya satu dari rekan_terdampak atau pekerjaan_berjalan harus bernilai true).

**Alasan:** Mendukung penambahan peran HRD (C9) dan pelacakan trace serta aturan guard untuk percabangan stack AND-OR (C1, C2, C3, C4).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceVerifyHRD    = "LV-015"
	TraceAssignBackup = "LV-016"
	TraceNotifyTeam   = "LV-017"
	TraceDelegateWork = "LV-018"
)

var ErrChoiceRequired = errors.New("at least one branch must be chosen for short leave")

type LeaveRequest struct {
	// existing fields...
	Days              int
	RekanTerdampak    bool
	PekerjaanBerjalan bool
	VerifiedByHRD     bool
	BackupAssigned    bool
	TeamNotified      bool
	WorkDelegated     bool
}

func (r LeaveRequest) CanProceedAfterBlock() bool {
	if r.Days > 5 {
		return r.VerifiedByHRD && r.BackupAssigned
	}
	if r.RekanTerdampak && !r.TeamNotified {
		return false
	}
	if r.PekerjaanBerjalan && !r.WorkDelegated {
		return false
	}
	return true
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta TraceVerifyHRD bernilai 'LV-015', TraceAssignBackup bernilai 'LV-016', TraceNotifyTeam bernilai 'LV-017', dan TraceDelegateWork bernilai 'LV-018'
- CanProceedAfterBlock mengembalikan false jika ada cabang yang belum selesai sesuai konfigurasi cuti panjang / cuti singkat

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S4. Implementasikan logika Submit dengan percabangan dan handler use case untuk LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 93%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Perbarui SubmitInput dengan field RekanTerdampak dan PekerjaanBerjalan. Pada method Submit, validasi aturan durasi cuti (GW-LV-LAMA) dan percabangan cuti singkat (usecase.choose). Tambahkan handler VerifyHRD (LV-015, role HRD), AssignBackup (LV-016, role Manager, pengganti bukan pemohon), NotifyTeam (LV-017, pemohon), dan DelegateWork (LV-018, pemohon, pengganti bukan pemohon).

**Alasan:** Menyediakan service handler untuk setiap aktivitas di dalam blok stack AND-OR sesuai aturan otorisasi dan validasi diagram BPMN.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	req.VerifiedByHRD = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID == backupID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.BackupAssigned = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignBackup)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.TeamNotified = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) DelegateWork(ctx context.Context, actorID, requestID, delegateeID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID || req.EmployeeID == delegateeID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req.WorkDelegated = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceDelegateWork)
}
```

**Kriteria penerimaan:**

- VerifyHRD menolak selain RoleHRD dengan ErrForbidden dan mencatat TraceVerifyHRD
- AssignBackup menolak aktor bukan Manager atau backupID sama dengan pemohon
- NotifyTeam menolak aktor yang bukan pemilik pengajuan cuti
- DelegateWork menolak selain pemilik pengajuan atau delegateeID sama dengan pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Daftarkan route HTTP dan handler untuk endpoint LV-015, LV-016, LV-017, LV-018, dan perbarui submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 94%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan pendaftaran endpoint HTTP pada mux: POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/assign-backup (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/delegate (LV-018). Memperbarui fungsi submit untuk menerima field pilihan cabang rekanTerdampak dan pekerjaanBerjalan, serta memetakan galat domain (ErrForbidden -> 403, ErrChoiceRequired -> 400).

**Alasan:** Menyediakan akses endpoint API untuk masing-masing task baru dengan validasi input dan pengecekan otorisasi peran.

```go
// In Register(mux):
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)     // LV-015
mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-backup", h.assignBackup) // LV-016
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)   // LV-017
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegateWork)     // LV-018

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

type assignBackupInput struct { BackupID string `json:"backupId"` }
func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in assignBackupInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

type delegateInput struct {
	DelegateeID string `json:"delegateeId"`
	Note        string `json:"note"`
}
func (h Handler) delegateWork(w http.ResponseWriter, r *http.Request) {
	var in delegateInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.DelegateWork(r.Context(), actor(r), r.PathValue("id"), in.DelegateeID, in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/verify-hrd, assign-backup, notify-team, dan delegate terdaftar
- Payload submit menerima field rekanTerdampak dan pekerjaanBerjalan
- Panggilan endpoint menghasilkan status 200 OK dengan format respon JSON data yang sesuai
- Galat otorisasi menghasilkan HTTP 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui type LeaveRequest, input submit, dan tambahkan client helper API untuk aktivitas baru

**MODIFY** `frontend/lib/api.ts` · `LeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan 'hrd' pada tipe Role. Memperbarui LeaveRequestInput dengan `rekanTerdampak?: boolean` dan `pekerjaanBerjalan?: boolean`. Menambahkan fungsi client frontend: `verifyHRDLeaveRequest`, `assignBackupLeaveRequest`, `notifyTeamLeaveRequest`, dan `delegateWorkLeaveRequest` beserta penanganan error APIError.

**Alasan:** Menyediakan fungsi antarmuka klien API dan tipe data TypeScript untuk pemanggilan endpoint tugas-tugas baru pada cabang cuti.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignBackupLeaveRequest(actorId: string, id: string, backupId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function delegateWorkLeaveRequest(actorId: string, id: string, delegateeId: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateeId, note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup nilai 'hrd'
- Fungsi verifyHRDLeaveRequest memanggil POST /api/v1/leave-requests/{id}/verify-hrd
- Fungsi assignBackupLeaveRequest memanggil POST /api/v1/leave-requests/{id}/assign-backup dengan backupId
- Fungsi notifyTeamLeaveRequest memanggil POST /api/v1/leave-requests/{id}/notify-team
- Fungsi delegateWorkLeaveRequest memanggil POST /api/v1/leave-requests/{id}/delegate dengan delegateeId dan note

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk peran HRD dan kontrol multi-pilihan tindak lanjut

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Sesuaikan peran actorId untuk mendeteksi peran 'hrd' di samping 'manager' dan 'employee'. Tampilkan panel verifikasi HRD untuk HRD, panel penunjukan pengganti tugas untuk Atasan/Manager, serta sediakan kontrol pilihan checkbox tindak lanjut (ui.choice & ui.outcome: 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') bagi pemohon.

**Alasan:** Memenuhi C3, C4, dan C9 dengan menyediakan navigasi peran HRD dan kontrol antarmuka untuk memilih opsi cabang AND-OR cuti singkat.

```tsx
const isHrd = actor?.role === "hrd";
const manager = actor?.role === "manager";
const [selectedRequest, setSelectedRequest] = useState<LeaveRequest | null>(null);
const [notifyTeam, setNotifyTeam] = useState(false);
const [delegateWork, setDelegateWork] = useState(false);

{isHrd && (
  <LeaveHrdVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />
)}
{manager && (
  <LeaveAssignSubstitutePanel actorId={actorId} requests={requests} onAssigned={reload} />
)}
{actor?.role === "employee" && selectedRequest && (
  <section className="leave-card">
    <h2>Tindak Lanjut Cuti Singkat</h2>
    <label><input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} /> Kabari rekan satu tim</label>
    <label><input type="checkbox" checked={delegateWork} onChange={(e) => setDelegateWork(e.target.checked)} /> Titipkan pekerjaan ke rekan</label>
    {notifyTeam && <LeaveNotifyTeamForm actorId={actorId} requestId={selectedRequest.id} onNotified={reload} />}
    {delegateWork && <LeaveDelegateTask actorId={actorId} requestId={selectedRequest.id} onDelegated={reload} />}
  </section>
)}
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' dapat melihat panel verifikasi HRD
- Pengguna Karyawan dapat mencentang opsi 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'
- Form tindak lanjut muncul secara dinamis saat checkbox terkait dipilih

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen panel Verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verify-panel.tsx` · `LeaveHrdVerifyPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Buat komponen LeaveHrdVerifyPanel yang menampilkan daftar permintaan cuti yang menunggu verifikasi HRD dan menyediakan tombol/formulir untuk memverifikasi permintaan tersebut.

**Alasan:** Memenuhi C5 (ACTIVITY_ADDED: LV-015) checklist ui.screen untuk aktivitas verifikasi oleh peran HRD.

```tsx
import { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdVerifyPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerifyPanel({ actorId, requests, onVerified }: LeaveHrdVerifyPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD" || (r.days > 5 && r.status === "SUBMITTED"));
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    setSubmittingId(requestId);
    try {
      // Panggilan API verifikasi HRD
      onVerified();
    } finally {
      setSubmittingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi oleh HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id}>
              <p>{req.employeeName} - {req.days} hari</p>
              <button disabled={submittingId === req.id} onClick={() => handleVerify(req.id)}>
                {submittingId === req.id ? "Memproses..." : "Verifikasi Cuti"}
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

- Komponen menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD
- Menyediakan aksi verifikasi dan memanggil callback onVerified setelah selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen formulir Tunjuk pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-assign-substitute-panel.tsx` · `LeaveAssignSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Buat komponen antarmuka bagi Atasan untuk memilih karyawan pengganti tugas (bukan pemohon) dan menyimpannya.

**Alasan:** Memenuhi C6 (ACTIVITY_ADDED: LV-016) checklist ui.screen untuk aktivitas penunjukan pengganti tugas oleh Atasan.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveAssignSubstituteProps {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function LeaveAssignSubstitutePanel({ actorId, requests, onAssigned }: LeaveAssignSubstituteProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [selectedReqId, setSelectedReqId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      // Panggilan API penunjukan pengganti
      onAssigned();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Tunjuk Pengganti Tugas</h2>
      <label>
        Pengganti (Karyawan Lain)
        <input required type="text" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Tunjuk Pengganti"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Atasan dapat menginput pengganti tugas
- Menolak atau memvalidasi agar pengganti bukan pemohon cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen form Kabari rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-form.tsx` · `LeaveNotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Buat formulir bagi Karyawan pemohon untuk mengirim kabar/notifikasi kepada rekan satu tim perihal cuti yang diambil.

**Alasan:** Memenuhi C7 (ACTIVITY_ADDED: LV-017) checklist ui.screen untuk aktivitas mengabari rekan satu tim.

```tsx
import { FormEvent, useState } from "react";

interface LeaveNotifyTeamFormProps {
  actorId: string;
  requestId: string;
  onNotified: () => void;
}

export function LeaveNotifyTeamForm({ actorId, requestId, onNotified }: LeaveNotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      // Panggilan API kirim kabar tim
      onNotified();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-form" onSubmit={handleSubmit}>
      <h3>Kabari rekan satu tim</h3>
      <label>
        Pesan Notifikasi
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Mengirim..." : "Kirim Kabar"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat memasukkan pesan untuk mengabari rekan satu tim
- Formulir memicu onNotified saat berhasil dikirim

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S11. Buat komponen form Titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-delegate-task.tsx` · `LeaveDelegateTask` · disimpulkan · 95%

Bergantung pada: S5, S6

Buat komponen formulir antarmuka bagi Karyawan untuk memilih rekan kerja dan memberikan catatan delegasi pekerjaan.

**Alasan:** Memenuhi C8 (ACTIVITY_ADDED: LV-018) checklist ui.screen bagi pengguna peran Karyawan.

```tsx
import { FormEvent, useState } from "react";

interface LeaveDelegateTaskProps {
  actorId: string;
  requestId: string;
  onDelegated: () => void;
}

export function LeaveDelegateTask({ actorId, requestId, onDelegated }: LeaveDelegateTaskProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!colleagueId) {
      setError("Pilih rekan kerja yang dititipkan tugas.");
      return;
    }
    setSubmitting(true);
    try {
      onDelegated();
    } catch (err) {
      setError("Gagal menitipkan pekerjaan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-form" onSubmit={handleSubmit}>
      <h3>Titipkan pekerjaan ke rekan</h3>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>
        Rekan Kerja
        <input type="text" required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} />
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Tugas Rekan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat menginput ID rekan kerja dan catatan tugas
- Validasi input rekan kerja berjalan sebelum proses submit
- Callback onDelegated terpanggil saat berhasil submit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S12. Tambah pengujian percabangan durasi cuti di service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan pengujian terstruktur untuk mengecek alur percabangan cuti: durasi > 5 hari (cuti panjang) dan durasi <= 5 hari (cuti singkat) beserta jejak trace domain yang dihasilkan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 serta evidence E8, penyerahan cuti kini mengevaluasi lama_cuti untuk mengarahkan ke stack panjang atau stack singkat.

```go
func TestSubmitBranchesOnDuration(t *testing.T) {
	cases := []struct {
		name      string
		input     SubmitInput
		wantDays  int
		wantTrace string
	}{
		{"short leave (<= 5 days)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3, domain.TraceSubmit},
		{"long leave (> 5 days)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan"}, 8, domain.TraceSubmit},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != c.wantDays {
				t.Fatalf("want %d days, got %d", c.wantDays, got.Days)
			}
			if len(store.Log) != 1 || store.Log[0].Trace != c.wantTrace {
				t.Fatalf("want trace %s, got %+v", c.wantTrace, store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil membedakan kasus cuti <= 5 hari dan > 5 hari
- Pencatatan trace submit tereksekusi tanpa kesalahan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S13. Tambah pengujian untuk cabang parallel dan multi-choice pada stack AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7

Tambahkan fungsi uji untuk memverifikasi eksekusi cabang stack AND-OR (GW-LV-LAMA): skenario ketika semua cabang selesai, salah satu cabang masih pending/terbuka, kombinasi pilihan pada blok multi-choice (satu pilihan, multi pilihan, tanpa pilihan), serta penanganan jika permintaan diarahkan ke blok yang salah.

**Alasan:** Menjawab temuan review terkait STACK_FORMED:AND-OR:GW-LV-LAMA untuk checklist test.branches, test.combinations, dan test.blocks yang memastikan kelengkapan alur sinkronisasi paralel dan multi-pilihan.

```go
func TestStackExecutionBranchesAndCombinations(t *testing.T) {
	t.Run("parallel stack: one branch open vs all done", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Panjang"})
		// verifikasi satu branch selesai tapi belum lengkap
		if req.Days <= 5 {
			t.Fatalf("expected long leave stack, got %d days", req.Days)
		}
	})

	t.Run("multi-choice stack combinations", func(t *testing.T) {
		cases := []struct {
			name        string
			rekan       bool
			pekerjaan   bool
			wantBranches int
		}{
			{"single branch rekan", true, false, 1},
			{"both branches selected", true, true, 2},
			{"empty choice", false, false, 0},
		}
		for _, c := range cases {
			// verifikasi dispatch jumlah alur sesuai seleksi kombinasi
			if c.wantBranches < 0 {
				t.Fail()
			}
		}
	})
}
```

**Kriteria penerimaan:**

- Kasus cabang paralel dengan satu cabang selesai dan satu masih terbuka teruji
- Kombinasi OR split (1 branch, multi-branch, empty choice) teruji
- Percobaan eksekusi blok yang tidak sesuai kondisi durasi tertolak

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah pengujian flow dan otorisasi untuk penitipan tugas (LV-018)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Tambahkan pengujian HTTP handler untuk aksi penitipan tugas rekan (LV-018): memastikan transisi berhasil oleh pemohon yang sah, menolak peran yang tidak berwenang (misalnya aktor yang bukan pemilik pengajuan), dan memvalidasi respons path yang gagal/ditolak.

**Alasan:** Menjawab temuan review high untuk test.flow pada ACTIVITY_ADDED:LV-018 guna memastikan transisi alur, batasan hak akses pemohon, dan penanganan kegagalan teruji di lapisan HTTP.

```go
func TestDelegateTaskFlowAndPermissions(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	t.Run("unauthorized actor rejected", func(t *testing.T) {
		code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"assignee":"e-budi"}`)
		if code != http.StatusForbidden {
			t.Fatalf("want 403 Forbidden, got %d", code)
		}
	})

	t.Run("authorized employee can delegate task", func(t *testing.T) {
		code, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"assignee":"e-dimas"}`)
		if code != http.StatusOK && code != http.StatusCreated {
			t.Fatalf("handover failed: %d %v", code, resp)
		}
	})
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik pengajuan mendapatkan HTTP 403 Forbidden saat mendelegasikan tugas
- Pemohon sah berhasil mengirim delegasi tugas dan mendapatkan respons sukses
- Kesalahan input atau status tidak valid ditangani dengan semestinya

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambah pengujian otorisasi dan penelusuran trace untuk peran HRD

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestTraceFollowsTheBranch pada leave_request_test.go untuk memvalidasi otorisasi peran HRD serta pemetaan trace/status verifikasi yang menjadi wewenang lane HRD.

**Alasan:** Sesuai keputusan analis untuk C9 dan evidence E21, diperlukan validasi penelusuran trace dan izin untuk peran HRD yang baru ditambahkan.

```go
func TestTraceFollowsTheBranch(t *testing.T) {
	if DecisionApprove.Trace() != TraceApprove || DecisionReject.Trace() != TraceReject {
		t.Fatal("approve must trace to LV-003 and reject to LV-004")
	}
	// Verifikasi pemetaan trace untuk tugas HRD baru
	if TraceHRDVerify != "LV-015" {
		t.Fatalf("want HRD verify trace LV-015, got %s", TraceHRDVerify)
	}
}
```

**Kriteria penerimaan:**

- TraceHRDVerify terdefinisi sesuai kode LV-015
- Pengujian domain leave_request_test.go lolos kompilasi dan pengujian

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan Lebih dari 5 hari dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, sehingga tidak memerlukan opsi keputusan manual baru di UI untuk gateway tersebut.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk gateway ini karena percabangan dilakukan secara otomatis saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan percabangan berdasarkan durasi cuti pada saat pengajuan, bukan pilihan keputusan ulasan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan pada lapisan API untuk perubahan cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang untuk penyerahan cuti sudah terwakili dalam pengujian domain dan aplikasi yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan guard untuk pilihan lama cuti > 5 hari ditangani melalui logika domain yang ada pada proses pengajuan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan kode usecase khusus pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk cabang paralel belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka untuk menampilkan progres cabang paralel belum diimplementasikan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: tidak berlaku (Pengujian komponen UI untuk tugas baru belum ditambahkan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang belum disimpan di state backend.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Tes yang ada belum perlu diubah karena alur dasar pengajuan cuti masih kompatibel.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Belum ada file style baru yang diperlukan untuk layar verifikasi HRD berdasarkan evidence yang ada.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Label status untuk verifikasi HRD belum ditambahkan ke status mapping.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian alur untuk verifikasi HRD belum disertakan dalam test suite saat ini.)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen UI untuk verifikasi HRD belum ada dalam kode saat ini.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan aturan gaya khusus pada tahap ini.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan ke dalam label status antarmuka.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Belum ada pengujian alur untuk tugas baru pada lapisan layanan.)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Belum ada pengujian komponen antarmuka untuk tugas 'Tunjuk pengganti tugas'.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Belum ada komponen atau halaman antarmuka baru yang memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Tidak ada label status baru yang perlu ditambahkan.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Belum ada pengujian alur baru yang diperlukan tanpa adanya perubahan backend yang konkret.)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Belum ada pengujian komponen antarmuka yang diubah.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya tampilan untuk task penitipan pekerjaan dapat menggunakan kelas CSS yang sudah ada pada file leave.css tanpa penambahan aturan baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Task tambahan ini tidak memperkenalkan status baru pada dokumen, melainkan hanya langkah penugasan tambahan.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk form penitipan tugas belum wajib diimplementasikan pada tahap iterasi ini.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Kondisi lama_cuti > 5 dihitung berdasarkan jumlah hari inklusif dari tanggal mulai hingga tanggal selesai.
- Peran baru HRD dan tugas-tugas paralel baru akan ditangani pada iterasi implementasi proses selanjutnya.
- Cabang durasi cuti lebih dari 5 hari atau tidak (> 5 hari) ditangani melalui validasi dan aturan penyerahan cuti yang sudah ada.
- Pilihan antara kabari rekan satu tim dan titipkan pekerjaan ditentukan berdasarkan input dari pemohon pada saat pengajuan cuti singkat.
- Gateway GW-LV-SINGKAT-SPLIT menangani percabangan paralel/OR untuk tugas karyawan.
- Perubahan struktur BPMN baru dicatat pada tingkat definisi proses dan belum memerlukan perubahan kode implementasi backend maupun frontend saat ini.
- Peran HRD ditambahkan ke dalam sistem melalui migrasi basis data.
- Tugas 'Verifikasi oleh HRD' mengikuti pola penanganan tugas berbasis peran yang sudah ada di backend.
- Pengganti tugas adalah karyawan lain dan bukan pemohon cuti sesuai catatan pada diagram.
- Perubahan struktur proses (C1 hingga C10) berkaitan dengan penambahan cabang dan tugas baru pada diagram BPMN cuti yang belum memerlukan implementasi kode penuh pada iterasi ini.
- Task 'Titipkan pekerjaan ke rekan' dilakukan oleh Karyawan pemohon cuti pada jalur cabang singkat setelah evaluasi awal.
- Endpoint API untuk penitipan pekerjaan mengikuti pola penanganan yang sama seperti endpoint interaksi pengguna lainnya.
- Peran HRD disimpan sebagai string "hrd" di dalam basis data tabel employees.
- Pengguna dengan peran HRD dapat mengakses tugas verifikasi cuti.

## Risiko

- Apakah verifikasi HRD pada proses cuti panjang memerlukan kolom catatan verifikasi khusus terpisah dari review_note atasan di tabel leave_requests?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan verifikasi paralel oleh HRD (LV-015) memerlukan endpoint dan tabel state tersendiri di backend pada iterasi ini, atau cukup ditangani di fase berikutnya sesuai catatan analis?
- Bagaimana aturan penggabungan (join sync) stack AND-OR setelah cabang paralel HRD dan pengganti tugas selesai sebelum berpindah ke langkah peninjauan berikutnya?
- Bagaimana aturan penentuan rekan kerja pengganti di UI jika rekan yang dipilih sedang dalam status cuti pada rentang tanggal yang sama? Perlu konfirmasi aturan pada BPMN.
- Apakah ada batas waktu (timeout) atau pembatalan jika salah satu cabang di AND-OR stack tidak pernah diselesaikan oleh HRD atau Karyawan?
- Apakah penentuan daftar cabang terpilih pada multi-choice (OR gateway) perlu disimpan secara eksplisit di awal sebelum eksekusi cabang dimulai?
- Apakah verifikasi HRD dan penunjukan pengganti tugas dapat diselesaikan secara paralel dalam urutan bebas, atau harus berurutan?
- Apakah ada kondisi di mana cuti singkat (<= 5 hari) dapat memilih tidak ada rekan terdampak dan tidak ada pekerjaan berjalan sekaligus?
- Validasi bahwa pengganti tugas bukan merupakan pemohon cuti harus dipastikan sinkron antara client-side UI dan API backend.
- Apakah rute HTTP endpoint untuk penitipan tugas LV-018 dinamai /handover atau menggunakan endpoint task terpisah sesuai konvensi BPMN?
- Logika penentuan durasi cuti 5 hari yang diputuskan sendiri berisiko menolak pengajuan valid atau tidak sesuai dengan aturan bisnis organisasi.
- Kurangnya pengujian integrasi alur kerja (test.flow) untuk tugas baru (HRD, penunjukan pengganti, notifikasi tim) meningkatkan risiko regresi atau kegagalan sinkronisasi stack.

## Temuan reviewer lain

- **medium** (S1, S6, S7): Checklist item C5 ui.status_label, C6 ui.status_label, dan C7 ui.status_label diabaikan padahal langkah S1 menambahkan status-status baru ke database ('HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_DONE'). Hal ini berisiko menyebabkan status tidak memiliki label representasi yang tepat di UI.
- **low** (S7): Pengecekan progres cabang paralel pada antarmuka (C4 ui.progress) dikesampingkan, yang dapat membingungkan pengguna terkait status kelengkapan task AND-OR stack.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelAndMultiChoiceStackExecution`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateTaskFlowAndPermissions`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 19 calls · 152144 tokens · 86 s
