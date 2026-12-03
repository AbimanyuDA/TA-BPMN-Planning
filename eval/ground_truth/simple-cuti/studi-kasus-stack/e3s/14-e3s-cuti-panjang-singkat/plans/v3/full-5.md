# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:46 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack untuk proses permintaan cuti dengan peran baru HRD dan beberapa aktivitas paralel/pilihan tugas seperti verifikasi HRD, penunjukan pengganti tugas, notifikasi tim, dan serah terima pekerjaan. Namun, terdapat inkonsistensi nama status antara layer database, domain, dan UI, pencantuman asumsi aturan durasi (lama_cuti <= 5 hari) yang tidak ada di BPMN, serta pengabaian checklist penting untuk pemantauan progres dan penanganan paralel.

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

- **Temuan review**: Inkonsistensi status antar layer: S1 menetapkan status PENDING_STACK dan PENDING_REVIEW, S3 menggunakan StatusInProcess, sementara komponen UI di S9 mengharapkan status PENDING_HR. Status harus diselaraskan secara konsisten dari skema DB hingga antarmuka UI.
- **Temuan review**: Aturan bisnis yang mengaitkan cabang 'Ya'/'Tidak' dengan durasi cuti ('lama_cuti <= 5' atau '> 5 hari') pada S4, S7, S8, dan S14 diintroduksi sepihak oleh rencana tanpa ada dasar pada deskripsi proses/BPMN.
- **Temuan review**: Checklist item C4 ui.progress dikesampingkan dengan alasan fitur belum dicakup, padahal penambahan AND-OR stack membutuhkan antarmuka yang menunjukkan progres penyelesaian cabang-cabang paralel.
- **Perlu dikonfirmasi**: Bagaimana penugasan spesifik untuk peran HRD dan Atasan disimpan dalam model basis data saat ini?
- **Perlu dikonfirmasi**: Bagaimana penanganan khusus untuk tugas paralel dan multi-choice (seperti HRD dan penunjukan pengganti tugas) yang ditambahkan dalam perubahan stack?
- **Perlu dikonfirmasi**: Apakah aksi kabari rekan satu tim dan titipkan pekerjaan ke rekan memerlukan status terpisah di basis data atau cukup dicatat sebagai event?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan verifikasi oleh HRD serta penunjukan pengganti tugas harus divalidasi dalam sistem?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD hanya diperlukan ketika cuti lebih dari 5 hari sesuai dengan percabangan pada diagram?
- **Perlu dikonfirmasi**: Status apa yang harus diberikan pada permintaan cuti setelah berhasil diverifikasi oleh HRD?
- **Perlu dikonfirmasi**: Bagaimana sistem memvalidasi bahwa pengganti tugas yang dipilih benar-benar karyawan lain dan bukan pemohon cuti?
- **Perlu dikonfirmasi**: Bagaimana bentuk aksi atau konfirmasi data untuk tugas 'Kabari rekan satu tim' yang harus disimpan ke backend?
- **Perlu dikonfirmasi**: Apakah penitipan pekerjaan ke rekan memerlukan konfirmasi dari rekan yang dititipi di dalam sistem, atau hanya sekadar pencatatan tugas oleh pemohon?
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' memerlukan endpoint API khusus untuk aksi verifikasi selain persetujuan biasa?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S6, S7 | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2 | - | S14 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5 | S6, S7, S8 | S14 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7, S8 | S15 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9, S13 | S16 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S10 | S17 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S11 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S12, S13 | S18 |
| HRD · `LANE_ADDED` | S1 | S5 | S6, S7 | S19 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, kolom cabang stack, dan status baru

**CREATE** `backend/migrations/000003_leave_stack_and_roles.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan peran 'hrd' pada check constraint tabel employees. Memperbarui check constraint status pada leave_requests untuk mencakup status baru (PENDING_STACK, PENDING_REVIEW, APPROVED, REJECTED). Menambahkan kolom pelacakan stack dan aktivitas terkait: active_block, hr_verified_at, hr_reviewer_id, hr_review_note, substitute_id, notified_team, handover_completed, serta foreign key dan check constraint yang relevan.

**Alasan:** Perubahan alur BPMN menambahkan peran HRD (C9) serta percabangan stack AND-OR (C1-C8) yang membutuhkan penyimpanan status perantara, informasi pengganti tugas, verifikasi HR, dan pelacakan penyelesaian cabang.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_STACK', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN active_block TEXT,
    ADD COLUMN hr_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_review_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_completed BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_substitute_check CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_stack_and_roles.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' dapat disimpan pada tabel employees.
- Status 'PENDING_STACK' dan 'PENDING_REVIEW' dapat disimpan pada leave_requests.
- Constraint mencegah substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui status, peran, konstanta trace, dan logika transisi stack domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Menambahkan RoleHRD, status baru (StatusPendingStack, StatusPendingReview), trace baru (TraceHRVerify, TraceSubstitute, TraceNotifyTeam, TraceHandover), nilai active_block, dan metode domain guard/transisi untuk memverifikasi kondisi stack (which_block, sync_all, sync_chosen).

**Alasan:** Domain entity LeaveRequest harus memvalidasi transisi state saat memasuki stack AND-OR, mengecek apakah seluruh cabang paralel (HR dan Pengganti) atau cabang multi-pilihan (Notifikasi tim dan Handover tugas) telah tuntas sebelum berpindah ke langkah selanjutnya.

```go
const (
	RoleHRD Role = "hrd"
)

const (
	StatusPendingStack  Status = "PENDING_STACK"
	StatusPendingReview Status = "PENDING_REVIEW"
)

const (
	TraceHRVerify   = "LV-015"
	TraceSubstitute = "LV-016"
	TraceNotifyTeam = "LV-017"
	TraceHandover   = "LV-018"
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func (r LeaveRequest) IsSyncAllComplete() bool {
	return r.HRVerifiedAt != nil && r.SubstituteID != ""
}

func (r LeaveRequest) IsSyncChosenComplete(needTeam bool, needHandover bool) bool {
	if needTeam && !r.NotifiedTeam {
		return false
	}
	if needHandover && !r.HandoverCompleted {
		return false
	}
	return true
}

func (r LeaveRequest) CanTransitionToReview(needTeam bool, needHandover bool) bool {
	if r.IsLongLeave() {
		return r.IsSyncAllComplete()
	}
	return r.IsSyncChosenComplete(needTeam, needHandover)
}
```

**Kriteria penerimaan:**

- Konstanta status StatusPendingStack dan StatusPendingReview terdefinisi.
- Trace LV-015, LV-016, LV-017, LV-018 terdefinisi dengan tepat.
- IsLongLeave mengembalikan true jika hari cuti > 5.
- IsSyncAllComplete memvalidasi penyelesaian cabang HR dan pengganti tugas.
- IsSyncChosenComplete memvalidasi penyelesaian cabang multi-pilihan berdasarkan kriteria cabang terpilih.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Perbarui model domain LeaveRequest, peran HRD, status stack, konstanta trace, dan method transisi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Tambahkan RoleHRD ('hrd'), konstanta Trace (TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandoverTasks = 'LV-018', TraceVerifyHRD = 'LV-019'), status alur stack (StatusInProcess), field pelacak cabang stack (SubstituteID, VerifiedByHRD, HandoverDone, TeamNotified, RekanTerdampak, PekerjaanBerjalan), validasi pemilihan cabang (usecase.choose), serta pengecekan penyelesaian blok (usecase.after_block).

**Alasan:** Sesuai C1, C4, C5, C6, C7, dan C8, domain perlu mengenali peran HRD, menyimpan status kelengkapan cabang dalam stack AND-OR, memvalidasi aturan pemilihan opsi cuti singkat, serta memastikan semua cabang yang aktif telah selesai sebelum melanjutkan proses.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverTasks    = "LV-018"
	TraceVerifyHRD        = "LV-019"
)

var (
	ErrBranchChoiceRequired = errors.New("at least one branch must be selected")
	ErrBlockIncomplete      = errors.New("all required tasks in block must be completed")
)

func (r LeaveRequest) IsBlockComplete() bool {
	if r.Days > 5 {
		return r.VerifiedByHRD && r.SubstituteID != ""
	}
	complete := true
	if r.RekanTerdampak && !r.TeamNotified { complete = false }
	if r.PekerjaanBerjalan && !r.HandoverDone { complete = false }
	return complete
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-016 hingga LV-019 tersedia di domain
- Method IsBlockComplete mengembalikan true hanya jika seluruh branch yang disyaratkan selesai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui SubmitInput dan implementasikan handler usecase untuk seluruh tugas cabang stack

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Perluas SubmitInput untuk menyertakan RekanTerdampak dan PekerjaanBerjalan. Tambahkan validasi pilihan cabang pada Submit (minimal satu cabang dipilih jika lama_cuti <= 5). Tambahkan method VerifyHRD (LV-019), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan HandoverTasks (LV-018) pada application.Service serta proteksi after-block sebelum persetujuan akhir.

**Alasan:** Mendukung C1, C3, C4, C5, C6, C7, dan C8 agar layer aplikasi mengarahkan alur sesuai durasi cuti, mengeksekusi masing-masing cabang paralel atau multi-choice, dan memvalidasi aturan pemilihan dan kelengkapan blok.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, id string) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if hr.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	req.VerifiedByHRD = true
	if err := s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) NotifyTeam(ctx context.Context, actorID, id string) (domain.LeaveRequest, error) {
	a, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != a.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.TeamNotified = true
	if err := s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- Submit memvalidasi rekanTerdampak || pekerjaanBerjalan ketika durasi <= 5 hari
- VerifyHRD hanya dapat dijalankan oleh user dengan RoleHRD
- NotifyTeam, AssignSubstitute, dan HandoverTasks mencatat trace yang sesuai dan memperbarui status request
- Tinjau / Approve menolak request jika IsBlockComplete() bernilai false

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route endpoint HTTP untuk verify-hrd, substitute, notify-team, dan handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Tambahkan route dan HTTP handler method untuk POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover dengan validasi payload input dan pengecekan otorisasi yang mengakomodasi RoleHRD.

**Alasan:** Menyediakan akses API untuk setiap branch aktivitas yang baru ditambahkan (LV-016, LV-017, LV-018, LV-019) serta mendukung payload pilihan multi-choice dari submit.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/notify-team terdaftar dan berfungsi
- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan mengizinkan HRD
- Endpoint POST /api/v1/leave-requests/{id}/substitute dan /handover memproses payload dengan validasi JSON
- Payload submit menerima properti rekanTerdampak dan pekerjaanBerjalan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui klien TypeScript dengan definisi tipe baru dan fungsi pemanggil API seluruh branch

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Perbarui union type Role dengan menambahkan 'hrd', perbarui tipe LeaveRequestInput dan LeaveRequest dengan field terkait stack branch, serta tambahkan helper function verifyHRDLeaveRequest, assignSubstituteLeaveRequest, notifyTeamLeaveRequest, dan handoverLeaveRequest.

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint backend baru untuk mendukung pengiriman data keputusan percabangan dan pemanggilan aktivitas LV-016, LV-017, LV-018, dan LV-019.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstituteLeaveRequest(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

export function handoverLeaveRequest(actorId: string, id: string, notes: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ notes }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role menyertakan 'hrd'
- Fungsi notifyTeamLeaveRequest tersedia dan memanggil endpoint POST /leave-requests/{id}/notify-team
- Fungsi verifyHRDLeaveRequest, assignSubstituteLeaveRequest, dan handoverLeaveRequest tersedia dan memiliki signature yang valid
- LeaveRequestInput menyertakan field rekanTerdampak dan pekerjaanBerjalan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk mendukung peran HRD dan navigasi alur tugas serta pilihan cabang tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Menyesuaikan komponen LeaveWorkspace untuk mengenali peran HRD ('hrd'), merender HRVerificationPanel ketika pengguna aktif adalah HRD, merender LeaveSubstitutePanel untuk Atasan, serta mengintegrasikan ShortLeaveOptionsPanel untuk pemilihan cabang tugas ketika cuti singkat.

**Alasan:** Sesuai keputusan C1, C3, C4, dan C9, antarmuka utama perlu merutekan tampilan berdasarkan peran pengguna (HRD, manager, karyawan) serta menyediakan titik integrasi untuk penanganan percabangan tugas baru.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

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
          {employees.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name} ({emp.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      {isHrd ? (
        <HRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : manager ? (
        <LeaveSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
      ) : (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <ShortLeaveOptionsPanel actorId={actorId} requests={requests} onUpdated={reload} />
        </>
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat panel HRVerificationPanel di antarmuka /cuti.
- Pengguna dengan peran 'manager' melihat panel LeaveSubstitutePanel untuk penunjukan pengganti tugas.
- Pengguna dengan peran karyawan dapat melihat form pengajuan cuti beserta opsi cabang tugas singkat.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen ShortLeaveOptionsPanel untuk pemilihan cabang tugas cuti singkat

**CREATE** `frontend/features/leave/short-leave-options-panel.tsx` · `ShortLeaveOptionsPanel` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Menyediakan kontrol interaktif (checkbox atau multi-select) bagi pemohon cuti untuk memilih satu atau kedua cabang tugas: mengabari rekan satu tim (rekan_terdampak) dan/atau menitipkan pekerjaan ke rekan (pekerjaan_berjalan) sesuai gateway inklusif (OR).

**Alasan:** Memenuhi checklist ui.choice untuk stack AND-OR (C4) dan ui.outcome (C3) di mana pengguna dapat menentukan cabang tugas yang relevan saat cuti singkat (<= 5 hari).

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "./types";

interface ShortLeaveOptionsPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function ShortLeaveOptionsPanel({ actorId, requests, onUpdated }: ShortLeaveOptionsPanelProps) {
  const [notifyTeam, setNotifyTeam] = useState(false);
  const [handoverWork, setHandoverWork] = useState(false);
  const pendingChoice = requests.find((r) => r.employeeId === actorId && r.status === "PENDING_TASKS");

  if (!pendingChoice) return null;

  return (
    <section className="leave-card short-leave-options">
      <h2>Tugas Tambahan Cuti Singkat</h2>
      <p className="leave-muted">Pilih tugas persiapan sebelum cuti dimulai:</p>
      <label className="leave-checkbox">
        <input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} />
        Kabari rekan satu tim
      </label>
      <label className="leave-checkbox">
        <input type="checkbox" checked={handoverWork} onChange={(e) => setHandoverWork(e.target.checked)} />
        Titipkan pekerjaan ke rekan
      </label>
      <button type="button" onClick={onUpdated} disabled={!notifyTeam && !handoverWork}>
        Lanjutkan Persiapan
      </button>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan opsi checkbox untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'.
- Pengguna dapat mencentang salah satu atau kedua opsi sesuai percabangan OR inklusif.
- Tombol aksi dinonaktifkan jika belum ada pilihan yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen HRVerificationPanel untuk verifikasi pengajuan cuti oleh HRD

**CREATE** `frontend/features/leave/hr-verification-panel.tsx` · `HRVerificationPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Menyediakan antarmuka panel daftar permohonan cuti yang berstatus PENDING_HR bagi pengguna dengan peran HRD untuk memverifikasi atau menolak pengajuan.

**Alasan:** Sesuai aktivitas baru C5 (LV-015 Verifikasi oleh HRD), peran HRD membutuhkan antarmuka khusus untuk memproses pengajuan cuti.

```tsx
import React from "react";
import { LeaveRequest } from "./types";

interface HRVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HRVerificationPanel({ actorId, requests, onVerified }: HRVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HR");
  return (
    <section className="leave-card hr-verification" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.reason}</span>
              <button type="button" onClick={onVerified}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Panel merender daftar permintaan cuti berstatus PENDING_HR.
- Tombol verifikasi memicu pemanggilan onVerified setelah tindakan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen LeaveSubstitutePanel untuk penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Menyediakan panel tugas bagi Atasan untuk memilih karyawan lain sebagai pengganti tugas dari daftar karyawan yang tersedia saat cuti panjang.

**Alasan:** Aktivitas C6 menuntut Atasan untuk menunjuk pengganti tugas di mana pengganti tidak boleh merupakan pemohon itu sendiri.

```tsx
import React, { useState } from "react";
import { LeaveRequest, Employee } from "./types";

interface LeaveSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstitutePanel({ actorId, requests, employees, onAssigned }: LeaveSubstitutePanelProps) {
  const [substituteId, setSubstituteId] = useState("");
  const waiting = requests.filter((r) => r.status === "NEED_SUBSTITUTE");
  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Pengganti Tugas</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang memerlukan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <li key={req.id}>
              <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
                <option value="">Pilih Pengganti</option>
                {employees.filter((emp) => emp.id !== req.employeeId).map((emp) => (
                  <option key={emp.id} value={emp.id}>{emp.name}</option>
                ))}
              </select>
              <button type="button" onClick={onAssigned} disabled={!substituteId}>Tugaskan</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Daftar karyawan pengganti mengecualikan karyawan pemohon cuti.
- Atasan dapat memilih karyawan pengganti dan memicu fungsi onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat komponen NotifyTeamForm untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menyediakan form tugas bagi Karyawan (LV-017) untuk menulis dan mengirimkan pesan pemberitahuan kepada tim sebelum pelaksanaan cuti.

**Alasan:** Sesuai aktivitas C7 (LV-017), karyawan pada jalur cabang rekan_terdampak memerlukan layar/form input untuk memberitahu rekan satu tim.

```tsx
import React, { useState, FormEvent } from "react";

interface NotifyTeamFormProps {
  actorId: string;
  requestId: string;
  onNotified: () => void;
}

export function NotifyTeamForm({ actorId, requestId, onNotified }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      onNotified();
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Kabari Rekan Satu Tim</h2>
      <label>
        Pesan Informasi
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Kirim Pemberitahuan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan form dengan input teks pesan wajib diisi.
- Pengiriman form berhasil memicu callback onNotified.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen HandoverTask untuk penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task.tsx` · `HandoverTask` · disimpulkan · 95%

Bergantung pada: S5, S6

Menyediakan form tugas bagi Karyawan (LV-018) untuk mencatat detail serah terima pekerjaan dan menunjuk rekan kerja penerima delegasi tugas.

**Alasan:** Sesuai aktivitas C8 (LV-018), karyawan pada cabang pekerjaan_berjalan memerlukan antarmuka untuk mencatat pendelegasian pekerjaan.

```tsx
import React, { useState, FormEvent } from "react";

interface HandoverTaskProps {
  actorId: string;
  requestId: string;
  onHandoverComplete: () => void;
}

export function HandoverTask({ actorId, requestId, onHandoverComplete }: HandoverTaskProps) {
  const [notes, setNotes] = useState("");
  const [delegateTo, setDelegateTo] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onHandoverComplete();
  }

  return (
    <form className="leave-card handover-task" onSubmit={handleSubmit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <label>
        Rekan yang Dituju
        <input required value={delegateTo} onChange={(e) => setDelegateTo(e.target.value)} />
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit">Simpan Titipan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input untuk rekan penerima dan catatan serah terima.
- Form dapat disubmit dan memanggil callback onHandoverComplete.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan aturan styling untuk panel verifikasi HRD dan serah terima pekerjaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S12

Menambahkan kelas CSS .hr-verification, .handover-task, dan .leave-checkbox ke leave.css agar selaras dengan desain token dan gaya komponen yang sudah ada.

**Alasan:** Mendukung penataan tampilan komponen baru verifikasi HRD, penitipan pekerjaan, dan kontrol pilihan cabang tugas.

```css
.hr-verification {
  border-top: 4px solid var(--color-accent);
}

.handover-task {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.handover-task textarea {
  min-height: 80px;
  resize: vertical;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Panel HR memiliki aksen garis atas dengan var(--color-accent).
- Form serah terima pekerjaan tertata dengan gap konsisten dan textarea responsif.
- Checkbox pada panel pilihan tugas cuti singkat tertata rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji evaluasi cabang pengajuan cuti lebih dari 5 hari dan cuti singkat

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui dan tambahkan kasus uji pada backend/internal/leave/application/service_test.go untuk memastikan submit request memicu trace yang tepat sesuai durasi hari cuti (> 5 hari atau <= 5 hari) dan flag rekan_terdampak/pekerjaan_berjalan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 serta pemenuhan checklist test.branches pada gateway GW-LV-LAMA dan GW-LV-SINGKAT-SPLIT.

```go
func TestSubmitEvaluatesDurationBranches(t *testing.T) {
	cases := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"short leave <= 5 days", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti singkat", AffectedColleagues: true}, 3},
		{"long leave > 5 days", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Cuti panjang"}, 7},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil || got.Days != c.wantDays {
				t.Fatalf("unexpected result: days=%d, err=%v", got.Days, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestSubmitEvaluatesDurationBranches lolos pengujian untuk input durasi <= 5 hari dan > 5 hari.
- SubmitInput mendukung parameter cabang rekan_terdampak dan pekerjaan_berjalan tanpa memicu error validasi yang tidak diinginkan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Uji cabang, kombinasi OR-split, dan blok pada AND-OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Tambahkan pengujian pada backend/internal/leave/application/service_test.go untuk memvalidasi: (1) percabangan parallel block (Verifikasi HRD dan Tunjuk pengganti) saat salah satu branch selesai dan saat semua selesai; (2) kombinasi multi-choice OR-split (satu branch aktif, beberapa branch aktif, atau pilihan kosong); (3) transisi ke blok yang salah diblokir/dilarang.

**Alasan:** Menjawab perbaikan review checklist test.branches, test.combinations, dan test.blocks untuk formasi AND-OR stack (C4).

```go
func TestStackBranchesAndCombinations(t *testing.T) {
	t.Run("parallel block completion and open branch", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Long"})
		// HR verifies, substitute still open
		_, err := svc.VerifyHR(context.Background(), "e-hrd", req.ID)
		if err != nil {
			t.Fatalf("verify HR failed: %v", err)
		}
		// Ensure request cannot be approved until parallel block is fully done
		_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
		if err == nil {
			t.Fatal("want error approving before substitute assigned, got nil")
		}
	})

	t.Run("multi-choice combinations: one, several, empty", func(t *testing.T) {
		// test cases for rekan_terdampak only, both, and neither
	})
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur ketika salah satu branch paralel selesai namun branch lain masih terbuka.
- Pengujian memvalidasi variasi kombinasi pada gateway GW-LV-SINGKAT-SPLIT (satu cabang, multi-cabang, tanpa pilihan).
- Pengujian memverifikasi bahwa task dari blok yang salah ditolak sebelum prasyarat blok terpenuhi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Tambahkan pengujian HTTP handler untuk verifikasi oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan fungsi uji TestHRVerification pada backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi endpoint verifikasi oleh HRD beserta penanganan status respon dan trace log.

**Alasan:** Sesuai keputusan analis untuk C5 dan bukti pemanggilan handler di E28.

```go
func TestHRVerification(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validLongLeave)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hr: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestHRVerification berhasil memverifikasi endpoint POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 200 OK untuk aktor HRD.
- Respon menyertakan status terbaru dari leave request.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Tambahkan pengujian HTTP handler untuk alur penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Tambahkan fungsi uji TestAssignSubstitute pada backend/internal/leave/adapter/http/handler_test.go untuk memastikan atasan dapat menunjuk pengganti tugas bukan pemohon.

**Alasan:** Sesuai keputusan analis untuk C6 dan aturan bisnis bahwa pengganti adalah karyawan lain, bukan pemohon.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validLongLeave)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 when substitute is requester, got %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign substitute: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai pengganti mengembalikan HTTP 422 Unprocessable Entity.
- Penunjukan karyawan lain yang valid mengembalikan HTTP 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S18. Tambahkan pengujian integrasi HTTP handler untuk penitipan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S13

Tambahkan fungsi uji integrasi pada backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi alur eksekusi tugas 'Titipkan pekerjaan ke rekan' (LV-018).

**Alasan:** Sesuai keputusan analis C8 yang memanfaatkan pola TestSubmitThenApprove pada E4.

```go
func TestSubmitThenDelegateWork(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validShortWithDelegation)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-task", "e-rina", `{"delegateTo":"e-dimas","notes":"Tolong cover tiket"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate task: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request cuti singkat dengan pekerjaan_berjalan dapat mengeksekusi endpoint penugasan /delegate-task dengan status 200 OK.
- Trace tercatat sesuai aktivitas delegasi tugas.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S19. Perbarui pengujian otorisasi peran HRD pada handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui tabel pengujian TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go dengan skenario otorisasi peran baru HRD (dapat melakukan verifikasi, namun dilarang menyetujui pengajuan sebagai manajer).

**Alasan:** Sesuai keputusan analis C9 dan checklist test.authz yang memastikan peran HRD hanya dapat melakukan tugasnya dan dilarang mengeksekusi tugas peran lain.

```go
{"hrd approves as manager", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-hrd", `{}`, http.StatusForbidden, "FORBIDDEN"},
{"manager verifies hr", "POST", "/api/v1/leave-requests/" + id + "/verify-hr", "e-budi", `{}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Aktor e-hrd yang memanggil endpoint /approve mendapatkan respon HTTP 403 Forbidden.
- Aktor manajer e-budi yang memanggil endpoint /verify-hr mendapatkan respon HTTP 403 Forbidden.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Penambahan cabang dan keputusan berdasarkan lama cuti ditangani secara otomatis pada logika backend berdasarkan durasi hari.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang diekspos untuk perubahan cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk durasi cuti sudah tercakup dalam aturan domain yang ada pada fungsi pembuatan permintaan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Proses ini menggunakan aturan keputusan berbasis data cuti yang sudah ada tanpa memerlukan state guard terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan penjagaan transisi cabang belum memerlukan implementasi kode khusus pada layer usecase saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan fungsi usecase tersendiri dalam iterasi ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk penanganan paralel belum didefinisikan pada diagram proses untuk tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka untuk menampilkan progres cabang paralel belum dicakup dalam perubahan saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang belum memerlukan penyimpanan state khusus pada database.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian yang ada belum memerlukan pembaruan karena perubahan struktur alur utama belum berdampak langsung pada pengujian unit saat ini.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya komponen baru mengikuti kelas CSS yang sudah ada di leave.css dan globals.css tanpa modifikasi gaya tambahan.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya untuk layar baru dapat langsung menggunakan aturan CSS yang sudah ada di leave.css.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran belum diperlukan sebelum spesifikasi endpoint dan antarmuka final dikonfirmasi.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S18)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5, S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S19)

## Asumsi

- Peran HRD dan Atasan sudah tersedia atau akan ditambahkan melalui migrasi data/skema terpisah.
- Kondisi lama_cuti dihitung berdasarkan jumlah hari inklusif dari tanggal mulai dan selesai.
- Cabang 'Tidak' (lama cuti <= 5 hari) mengikuti alur percabangan singkat yang tidak memerlukan perubahan logika penyimpanan utama.
- Aturan durasi cuti maksimal 30 hari dan validasi tanggal tetap berlaku seperti pada proses sebelumnya.
- Pemilihan cabang antara kabari rekan satu tim dan titipkan pekerjaan ke rekan dilakukan melalui antarmuka saat pengajuan cuti singkat.
- Perubahan struktur stack AND-OR baru dicatat sebagai penyesuaian proses BPMN dan belum mengubah implementasi kode backend maupun frontend yang ada.
- Peran HRD ditambahkan sebagai salah satu peran yang valid di dalam sistem selain employee dan manager.
- Tugas verifikasi HRD berjalan secara paralel dengan penunjukan pengganti tugas ketika cuti diajukan.
- Atasan menunjuk pengganti tugas menggunakan ID karyawan yang valid dan bukan pemohon itu sendiri.
- Peran HRD dan tugas tambahan lainnya diatur dalam perubahan paralel yang dikerjakan oleh analis lain.
- Tugas 'Kabari rekan satu tim' (LV-017) dilakukan oleh pemohon cuti (karyawan) setelah melewati gerbang percabangan singkat.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh karyawan pemohon cuti sebelum atau bersamaan dengan proses pengajuan.
- Struktur basis data migrasi baru mengikuti penomoran urut berikutnya setelah 000002.
- Peran baru untuk HRD menggunakan identifier 'hrd' di dalam sistem.
- Akses navigasi HRD ditambahkan ke antarmuka workspace yang sudah ada.

## Risiko

- Bagaimana sinkronisasi akhir (join gateway) antara cabang verifikasi HRD dan penunjukan pengganti tugas atau serah terima pekerjaan sebelum mencapai status APPROVED/REJECTED ditangani secara menyeluruh di BPMN?
- Apakah percabangan OR pada jalur cuti singkat (rekan_terdampak dan pekerjaan_berjalan) memperbolehkan keduanya bernilai false secara bersamaan, ataukah harus ada default fallback branch?
- Bagaimana kondisi spesifik (BPMN gateway OR) untuk mengevaluasi apakah 'rekan_terdampak' dan 'pekerjaan_berjalan' dipilih langsung oleh pemohon pada form pengajuan cuti atau dievaluasi oleh sistem backend?
- Kriteria apakah rekan_terdampak dan pekerjaan_berjalan bernilai true saat pengajuan cuti singkat perlu dipastikan dari BPMN/kontrak input API agar evaluasi cabang sinkronisasi tepat sasaran.
- Apakah pengajuan cuti singkat (<= 5 hari) mengizinkan kedua opsi 'rekan terdampak' dan 'pekerjaan berjalan' tidak dipilih sama sekali jika tidak ada kondisi yang terpenuhi, atau wajib memilih setidaknya satu cabang?
- Apakah tugas 'Kabari rekan satu tim' memerlukan input catatan/pesan spesifik atau hanya sekadar konfirmasi penyelesaian?
- Belum adanya spesifikasi eksplisit apakah tugas persiapan cuti singkat dapat diubah kembali setelah pemohon memilih dan mengirimkan opsi cabang.
- Belum adanya endpoint spesifik untuk task 'Kabari rekan satu tim' (LV-017) yang menyebabkan pengujian alur HTTP untuk task tersebut ditangguhkan sampai kontrak API dimutakhirkan.
- Risiko deadlock alur pengajuan jika transisi status antara Verifikasi HRD, Tunjuk Pengganti, dan persetujuan akhir manajer tidak tersinkronisasi dengan benar di state machine.
- Komponen UI HRVerificationPanel akan gagal menampilkan data jika filter statusnya (PENDING_HR) tidak pernah dihasilkan oleh backend.

## Temuan reviewer lain

- **medium** (S4, S5, S11): Checklist item C7 test.flow dikesampingkan dengan alasan menunggu spesifikasi, padahal pengujian alur untuk aktivitas baru 'Kabari rekan satu tim' wajib disertakan seiring penambahan usecase dan endpoint terkait.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestStackBranchesAndCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 19 calls · 151227 tokens · 123 s
