# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:29 UTC

## Ringkasan

Rencana ini menambahkan alur baru pada proses pengajuan cuti yang mencakup verifikasi oleh HRD, penunjukan pengganti oleh atasan, serta percabangan tugas karyawan (kabari rekan atau titipkan pekerjaan). Implementasi mencakup migrasi skema database, penambahan domain/use case, endpoint HTTP, komponen UI terkait, dan rangkaian pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Kontrak API untuk percabangan keputusan GW-LV-SINGKAT-SPLIT belum ditentukan secara lengkap pada checklist dan implementasi DTO (allowed values serta mapping request/response payload untuk decision outcome).
- **Belum ada langkahnya**: Allowed values for the decision (untuk: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.)
- **Belum ada langkahnya**: Request field or response that carries the outcome (untuk: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".)
- **Perlu dikonfirmasi**: Apakah tugas-tugas tak kasat mata (invisible stack tasks) dan gateway OR setelahnya memerlukan representasi eksplisit di layer penyimpanan event atau cukup ditangani secara internal oleh logika aplikasi?
- **Perlu dikonfirmasi**: Apakah task tersembunyi (stack task) pada jalur "Tidak" memerlukan transisi status tambahan atau hanya penanda trace event?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada aktivitas 'Tunjuk pengganti tugas' oleh Atasan?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD bersifat wajib untuk semua pengajuan cuti yang disetujui?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua pengajuan cuti atau hanya untuk cuti di atas 5 hari?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas bersifat wajib untuk semua pengajuan cuti atau hanya untuk cuti di atas jumlah hari tertentu?
- **Perlu dikonfirmasi**: Apakah aksi 'Kabari rekan satu tim' memerlukan status tersendiri di dalam riwayat log atau cukup dicatat sebagai event jejak (trace) pada proses?
- **Perlu dikonfirmasi**: Bagaimana data rekan yang dititipkan disimpan ke dalam struktur basis data permintaan cuti?
- **Perlu dikonfirmasi**: Apakah peran HRD memiliki izin untuk melihat seluruh daftar cuti atau hanya cuti yang memerlukan verifikasi HRD?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | S8 | S14 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4 | S8 | S14 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S9 | S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S10, S11 | S16, S17 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S8 | S14 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S12 | S14, S18, S19 |
| HRD · `LANE_ADDED` | S1 | S3, S6 | S8 | S20 |

## Langkah per lapisan

### Database

#### S1. Tambah migrasi skema untuk peran HRD, kolom pengganti, dan status transisi baru

**CREATE** `backend/migrations/000003_workflow_extensions.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada employees_role_check, memperbarui batasan leave_requests_status_check untuk mencakup status alur baru (PENDING_HRD_VERIFICATION, VERIFIED_HRD, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, WORK_HANDED_OVER), serta menambahkan kolom substitute_id beserta konstrain bahwa pengganti tidak boleh diri sendiri.

**Alasan:** Mendukung penambahan peran HRD (C8), data pengganti tugas (C5), serta transisi status dokumen untuk verifikasi HRD (C4) dan tugas paralel karyawan (C6, C7).

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
    'SUBMITTED',
    'PENDING_HRD_VERIFICATION',
    'VERIFIED_HRD',
    'SUBSTITUTE_ASSIGNED',
    'TEAM_NOTIFIED',
    'WORK_HANDED_OVER',
    'APPROVED',
    'REJECTED'
));

ALTER TABLE leave_requests ADD COLUMN substitute_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests ADD CONSTRAINT chk_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_workflow_extensions.up.sql berhasil dieksekusi tanpa galat pada database postgres.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Status 'PENDING_HRD_VERIFICATION', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', dan 'WORK_HANDED_OVER' diizinkan pada tabel leave_requests.
- Konstrain chk_substitute_not_self menolak data jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui pemetaan persistensi dan query adapter Postgres untuk transisi status dan substitute_id

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Perbarui Store untuk mendukung penyimpanan kolom substitute_id pada saat Create/Update, serta implementasikan fungsi transisi status yang menegakkan status guard konsisten saat berpindah dari satu status ke status berikutnya.

**Alasan:** Store Postgres perlu menyesuaikan schema baru untuk menyimpan kolom substitute_id dan mendukung guard transisi status sesuai aktivitas baru C4, C5, C6, dan C7.

```go
// UpdateStatus transitions leave request to newStatus with guard
func (s Store) UpdateStatus(ctx context.Context, id, fromStatus, toStatus, actorID, trace string, subID *string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, substitute_id = COALESCE($3, substitute_id)
WHERE id::text = $1 AND status = $4`,
			id, toStatus, subID, fromStatus)
		if err != nil {
			return fmt.Errorf("update status %s to %s: %w", fromStatus, toStatus, err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, toStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- UpdateStatus mengembalikan domain.ErrConflict jika status saat ini tidak cocok dengan fromStatus.
- Kolom substitute_id terisi dengan benar saat status beralih ke SUBSTITUTE_ASSIGNED.
- Setiap transisi berhasil mencatat rekaman baru ke tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S3. Perbarui peran domain, konstanta trace, dan status untuk alur cuti baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Tambahkan RoleHrd ('hrd') untuk mendukung lane HRD baru, serta konstanta trace untuk aktivitas LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas), LV-017 (Kabari rekan satu tim), dan LV-018 (Titipkan pekerjaan ke rekan). Definisikan pula error domain terkait jika pengganti tugas adalah pemohon sendiri.

**Alasan:** Sesuai keputusan arsitektur C1, C2, C3, C4, C5, C6, C7, dan C8, konstanta domain harus mengakomodasi peran HRD dan trace ID aktivitas baru untuk pencatatan riwayat event dan pemeriksaan guard.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHrd      Role = "hrd"
)

var ErrSelfSubstitute = errors.New("substitute must not be the applicant")

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHrd        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
)
```

**Kriteria penerimaan:**

- RoleHrd terdefinisi dengan nilai 'hrd'
- TraceVerifyHrd bernilai 'LV-015', TraceAssignSubstitute bernilai 'LV-016', TraceNotifyTeam bernilai 'LV-017', dan TraceHandoverWork bernilai 'LV-018'
- ErrSelfSubstitute tersedia sebagai standar error domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Tambahkan parameter indikator rekan terdampak dan pekerjaan berjalan pada input pengajuan cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Perbarui struct SubmitInput di service layer untuk menerima RekanTerdampak dan PekerjaanBerjalan agar dapat dievaluasi pada percabangan gateway durasi cuti dan split alur.

**Alasan:** Keputusan analis C1, C2, dan C3 membutuhkan informasi boolean rekan_terdampak dan pekerjaan_berjalan saat permintaan cuti diajukan.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}
```

**Kriteria penerimaan:**

- SubmitInput memiliki field RekanTerdampak berjenis bool
- SubmitInput memiliki field PekerjaanBerjalan berjenis bool

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Implementasikan usecase service method untuk VerifyHrd, AssignSubstitute, NotifyTeam, dan HandoverWork

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan method VerifyHrd (dilakukan oleh RoleHrd), AssignSubstitute (dilakukan oleh RoleManager, menolak jika pengganti adalah pemohon), NotifyTeam (dilakukan oleh pemohon cuti), dan HandoverWork (dilakukan oleh pemohon cuti). Simpan perubahan dan catat ke trace log.

**Alasan:** Memenuhi usecase business rules untuk aktivitas LV-015, LV-016, LV-017, dan LV-018 sesuai model proses.

```go
func (s Service) VerifyHrd(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHrd {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	err = s.Store.SaveDecision(ctx, req, domain.TraceVerifyHrd)
	return req, err
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if substituteID == req.EmployeeID {
		return domain.ErrSelfSubstitute
	}
	return s.Store.SaveDecision(ctx, req, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) HandoverWork(ctx context.Context, actorID, requestID, colleagueID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveDecision(ctx, req, domain.TraceHandoverWork)
}
```

**Kriteria penerimaan:**

- VerifyHrd menolak selain RoleHrd dengan domain.ErrForbidden
- AssignSubstitute menolak selain RoleManager atau bila substituteID == req.EmployeeID
- NotifyTeam dan HandoverWork menolak jika actorID bukan pemohon (req.EmployeeID)
- Semua use case menyimpan audit trace dengan benar (LV-015, LV-016, LV-017, LV-018)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk verifikasi HRD, tunjuk pengganti, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S5

Tambahkan rute handler baru di Register untuk verify-hrd, assign-substitute, notify-team, dan handover beserta fungsi handler dan penanganan parsing payload serta mapping error HTTP (misal 403 Forbidden atau 400 Bad Request jika memilih diri sendiri sebagai pengganti).

**Alasan:** Menyediakan endpoint HTTP yang dibutuhkan oleh frontend sesuai checklist api.endpoint, api.errors, dan api.authz.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHrd)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type handoverInput struct {
	ColleagueID string `json:"colleagueId"`
}

func (h Handler) verifyHrd(w http.ResponseWriter, r *http.Request) {
	req, err := h.Service.VerifyHrd(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": true})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": true})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) { return }
	if err := h.Service.HandoverWork(r.Context(), actor(r), r.PathValue("id"), in.ColleagueID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan berfungsi
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute terdaftar, memvalidasi input, dan mengembalikan error jika pengganti adalah pemohon
- Endpoint POST /api/v1/leave-requests/{id}/notify-team terdaftar dan memproses notifikasi tim
- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar dan memproses delegasi tugas

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk verifikasi HRD, tunjuk pengganti, notifikasi rekan, dan titip pekerjaan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5

Perbarui frontend/lib/api.ts dengan mengekspor fungsi verifyLeaveRequestByHrd, assignSubstitute, notifyTeam, dan handoverWork beserta tipe request-nya.

**Alasan:** Menyelesaikan keluhan review mengenai hilangnya api.client untuk LV-016, LV-017, dan LV-018, sehingga komponen UI memiliki method pemanggil API yang lengkap dan konsisten.

```tsx
/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequestByHrd(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify-hrd`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstitute(actorId: string, requestId: string, substituteId: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeam(actorId: string, requestId: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/notify-team`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverWork(actorId: string, requestId: string, colleagueId: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ colleagueId }),
  });
}
```

**Kriteria penerimaan:**

- verifyLeaveRequestByHrd memanggil POST /leave-requests/{id}/verify-hrd
- assignSubstitute memanggil POST /leave-requests/{id}/assign-substitute dengan body JSON substituteId
- notifyTeam memanggil POST /leave-requests/{id}/notify-team
- handoverWork memanggil POST /leave-requests/{id}/handover dengan body JSON colleagueId

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Sesuaikan LeaveWorkspace untuk peran HRD, penggantian tugas, dan alur percabangan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan opsi peran HRD pada header seleksi aktor/pengguna, menampilkan panel verifikasi HRD ketika aktor adalah HRD, menampilkan LeaveSubstitutePanel bagi peran Atasan/Manager, serta menyediakan bagian informasi tugas rekan tim untuk Karyawan.

**Alasan:** Perubahan alur C2, C3, C6, dan penambahan jalur/lane HRD C8 membutuhkan ruang kerja antarmuka yang mengondisikan panel tugas berdasarkan peran yang aktif (Karyawan, Atasan, HRD).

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
            {employees.map((e) => (
              <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
            ))}
          </select>
        </label>
      </header>
      <div className="leave-grid">
        <div>
          {actor?.role === "employee" && (
            <>
              <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
              <div className="leave-card">
                <h2>Pemberitahuan Rekan</h2>
                <p className="leave-muted">Pastikan Anda mengabari rekan satu tim saat cuti disetujui.</p>
              </div>
            </>
          )}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          {manager && <LeaveSubstitutePanel requests={requests} employees={employees} onAssigned={reload} />}
          {isHrd && <LeaveHrdPanel actorId={actorId} requests={requests} onVerified={reload} />}
        </div>
        <LeaveList title="Riwayat Cuti" requests={requests} showEmployee={manager || isHrd} />
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat LeaveHrdPanel dan daftar permintaan dengan kolom Karyawan.
- Aktor dengan peran 'manager' melihat panel LeaveSubstitutePanel selain LeaveReviewPanel.
- Karyawan melihat petunjuk komunikasi tim pada halaman pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen antarmuka LeaveHrdPanel untuk pengguna HRD guna memverifikasi pengajuan cuti yang berstatus PENDING_HRD (LV-015).

**Alasan:** Aktivitas LV-015 ('Verifikasi oleh HRD') memerlukan layar/panel terpisah yang menampilkan daftar cuti yang menunggu verifikasi HRD dan tombol aksi verifikasi.

```tsx
import { LeaveRequest } from "./types";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdPanel({ actorId, requests, onVerified }: LeaveHrdPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((r) => (
            <li key={r.id} className="leave-review-item">
              <span>{r.employeeName} ({r.days} hari)</span>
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

- Komponen merender judul 'Verifikasi HRD'.
- Menampilkan pesan kosong jika tidak ada permintaan berstatus 'PENDING_HRD'.
- Menampilkan tombol 'Verifikasi' untuk setiap pengajuan yang menunggu tindakan HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Perbarui pemetaan label status untuk penunjukan pengganti tugas

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan entri label status baru untuk proses penunjukan pengganti tugas (AWAITING_SUBSTITUTE) ke kamus STATUS_LABEL agar LeaveList dan panel status menampilkan label yang tepat.

**Alasan:** Sesuai tugas LV-016 (Tunjuk pengganti tugas), status permintaan yang menunggu penunjukan pengganti harus ditampilkan dengan label yang jelas dan terdefinisi di antarmuka pengguna.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_SUBSTITUTE: "Menunggu Pengganti",
  PENDING_HRD: "Menunggu Verifikasi HRD",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_SUBSTITUTE'] menghasilkan teks 'Menunggu Pengganti'.
- Komponen LeaveList menampilkan teks label yang sesuai saat status bernilai AWAITING_SUBSTITUTE.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen LeaveSubstitutePanel untuk Atasan dalam memilih karyawan pengganti (selain pemohon cuti itu sendiri) untuk tugas LV-016.

**Alasan:** Aktivitas LV-016 mewajibkan Atasan menunjuk pengganti tugas yang bukan merupakan pemohon cuti sebelum atau sebagai bagian dari alur permohonan cuti.

```tsx
import { Employee, LeaveRequest } from "./types";

interface LeaveSubstitutePanelProps {
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstitutePanel({ requests, employees, onAssigned }: LeaveSubstitutePanelProps) {
  const needsSubstitute = requests.filter((r) => r.status === "AWAITING_SUBSTITUTE");

  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Pengganti Tugas</h2>
      {needsSubstitute.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan yang memerlukan penunjukan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {needsSubstitute.map((req) => (
            <li key={req.id}>
              <span>{req.employeeName}</span>
              <select onChange={onAssigned}>
                <option value="">Pilih pengganti...</option>
                {employees.filter((e) => e.id !== req.employeeId).map((e) => (
                  <option key={e.id} value={e.id}>{e.name}</option>
                ))}
              </select>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan permintaan cuti yang membutuhkan pengganti tugas (AWAITING_SUBSTITUTE).
- Daftar dropdown pengganti menyaring dan tidak mencantumkan pemohon cuti itu sendiri.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S12. Buat formulir titip pekerjaan ke rekan untuk karyawan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen formulir LeaveHandoverForm untuk aktivitas LV-018 ('Titipkan pekerjaan ke rekan') agar karyawan dapat menginput catatan serah terima pekerjaan sebelum cuti.

**Alasan:** Sesuai aktivitas penugasan C7 (LV-018), diperlukan formulir di antarmuka pengguna untuk mendokumentasikan serah terima pekerjaan yang berjalan.

```tsx
import { useState, FormEvent } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  onHandoverSubmitted: () => void;
}

export function LeaveHandoverForm({ requestId, onHandoverSubmitted }: LeaveHandoverFormProps) {
  const [taskNotes, setTaskNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      onHandoverSubmitted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <label>
        Catatan Pekerjaan
        <textarea required value={taskNotes} onChange={(e) => setTaskNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Kirim Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender form catatan serah terima tugas dengan textarea wajib diisi.
- Tombol submit dinonaktifkan saat pengiriman berlangsung dan memanggil fungsi onHandoverSubmitted saat selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Tambah pengujian batas kondisi durasi cuti di level domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Perbarui TestNewRequestCountsDaysInclusive untuk menguji batas kondisi durasi cuti > 5 hari dan <= 5 hari (misal 5 hari dan 6 hari) guna memastikan perhitungan hari inklusif mendukung logika gateway GW-LV-LAMA.

**Alasan:** Memenuhi checklist test.branches untuk keputusan 'Lebih dari 5 hari?' (GW-LV-LAMA) pada C1 dan C2.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// boundary <= 5 hari
	got5, err := NewRequest(rina, day(17), day(21), "5 hari", now)
	if err != nil || got5.Days != 5 {
		t.Fatalf("want 5 days, got %d, err: %v", got5.Days, err)
	}

	// boundary > 5 hari
	got6, err := NewRequest(rina, day(17), day(22), "6 hari", now)
	if err != nil || got6.Days != 6 {
		t.Fatalf("want 6 days, got %d, err: %v", got6.Days, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi perhitungan NewRequest menghasilkan 5 hari saat rentang tanggal 17 s.d. 21
- Pengujian memverifikasi perhitungan NewRequest menghasilkan 6 hari saat rentang tanggal 17 s.d. 22

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Perbarui unit test pengajuan cuti untuk mencakup percabangan kondisi dan tugas turunan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S12

Modifikasi atau tambahkan skenario pengujian pada service_test.go untuk menguji jalur cuti <= 5 hari dengan kondisi rekan_terdampak (LV-017 / Kabari rekan satu tim) dan pekerjaan_berjalan (LV-018 / Titipkan pekerjaan ke rekan) beserta pengecekan trace log.

**Alasan:** Memenuhi checklist test.branches dan test.flow untuk C2, C3, C6, dan C7 saat pengajuan cuti berdurasi pendek menghasilkan tugas turunan yang sesuai.

```go
func TestSubmitStoresTheRequestWithShortLeaveTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputShort := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga",
		RekanTerdampak: true, PekerjaanBerjalan: true,
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputShort)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days > 5 {
		t.Fatalf("expected <= 5 days, got %d", got.Days)
	}
	hasTrace := func(tr string) bool {
		for _, l := range store.Log { if l.Trace == tr { return true } }
		return false
	}
	if !hasTrace("LV-017") || !hasTrace("LV-018") {
		t.Fatalf("expected traces LV-017 and LV-018, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Permintaan cuti dengan durasi <= 5 hari dan rekan_terdampak=true mencatat trace LV-017
- Permintaan cuti dengan durasi <= 5 hari dan pekerjaan_berjalan=true mencatat trace LV-018

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S15. Tambah integration test untuk alur verifikasi oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan fungsi TestSubmitThenHrdVerify di handler_test.go untuk menguji pemanggilan endpoint POST /api/v1/leave-requests/:id/verify-hrd oleh aktor HRD, termasuk status transisi dan pencatatan audit log.

**Alasan:** Memenuhi checklist test.flow untuk C4 (Verifikasi oleh HRD).

```go
func TestSubmitThenHrdVerify(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd: %d %v", code, body)
	}
	if len(store.Log) < 2 {
		t.Fatalf("expected verification log entry, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/verify-hrd mengembalikan status 200 OK ketika dipanggil oleh HRD
- Audit log merekam entri trace verifikasi setelah verifikasi HRD berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Tambah test alur transisi dan validasi penunjukan pengganti tugas (LV-016)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11

Menambahkan test case untuk endpoint POST /api/v1/leave-requests/:id/substitute yang memverifikasi atasan dapat menunjuk pengganti tugas, menolak jika pengganti adalah pemohon itu sendiri (rejected path), dan menolak pengguna non-atasan (permission check).

**Alasan:** Memenuhi checklist test.flow untuk C5 (LV-016 Tunjuk pengganti tugas).

```go
func TestAssignSubstituteFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Rejected path: pengganti adalah pemohon sendiri
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusBadRequest && code != http.StatusUnprocessableEntity {
		t.Fatalf("want 400/422 for self substitute, got %d", code)
	}

	// Success path oleh atasan
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pengganti berhasil dengan status 200 ketika dipanggil oleh atasan dengan karyawan yang valid
- Penunjukan pengganti ditolak jika ID pengganti sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Tambah component test untuk dialog/form penunjukan pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-dialog.test.tsx` · disimpulkan · 90%

Bergantung pada: S10, S11

Membuat pengujian komponen frontend untuk form penunjukan pengganti tugas (LV-016) guna memastikan komponen merender pilihan pengganti dan memanggil API dengan data yang benar.

**Alasan:** Memenuhi checklist test.ui untuk C5 (LV-016 Tunjuk pengganti tugas).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteDialog } from "./leave-substitute-dialog";

describe("LeaveSubstituteDialog", () => {
  it("submits selected substitute employee", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({} as any);
    const onAssigned = vi.fn();
    render(<LeaveSubstituteDialog requestId="r1" actorId="e-budi" onAssigned={onAssigned} />);

    await userEvent.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk" }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input pengganti tugas
- Pengiriman form memanggil API assignSubstitute dengan actorId, requestId, dan substituteId yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S18. Tambah test alur transisi dan permission check untuk titipkan pekerjaan ke rekan (LV-018)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan test case pada handler_test.go untuk endpoint penugasan/titip pekerjaan (LV-018) guna memverifikasi hanya pemohon (karyawan bersangkutan) yang dapat melakukan delegasi tugas dan menolak aktor yang tidak sah.

**Alasan:** Memenuhi checklist test.flow untuk C7 (LV-018 Titipkan pekerjaan ke rekan).

```go
func TestDelegateTaskFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Permission check: bukan pemohon
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-task", "e-dimas", `{"note":"titip laporan"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 when non-requester delegates, got %d", code)
	}

	// Success path oleh pemohon
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-task", "e-rina", `{"note":"titip laporan"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 on delegate task, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/delegate-task mengembalikan status 200 jika dipanggil oleh pemohon
- Endpoint mengembalikan status 403 Forbidden jika dipanggil oleh pengguna selain pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Tambah component test untuk antarmuka titipkan pekerjaan (LV-018)

**CREATE** `frontend/features/leave/leave-delegate-task-dialog.test.tsx` · disimpulkan · 90%

Bergantung pada: S12

Membuat pengujian komponen frontend untuk antarmuka/dialog titipkan pekerjaan ke rekan (LV-018) guna memverifikasi field yang ditampilkan dan payload yang dikirim.

**Alasan:** Memenuhi checklist test.ui untuk C7 (LV-018 Titipkan pekerjaan ke rekan).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegateTaskDialog } from "./leave-delegate-task-dialog";

describe("LeaveDelegateTaskDialog", () => {
  it("renders task note input and sends delegation request", async () => {
    const delegateSpy = vi.spyOn(api, "delegateTask").mockResolvedValue({} as any);
    const onDelegated = vi.fn();
    render(<LeaveDelegateTaskDialog requestId="r1" actorId="e-rina" onDelegated={onDelegated} />);

    await userEvent.type(screen.getByLabelText("Catatan Pekerjaan"), "Kawal project Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Titipkan" }));

    expect(delegateSpy).toHaveBeenCalledWith("e-rina", "r1", { note: "Kawal project Alpha" });
    expect(onDelegated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea catatan pekerjaan dan tombol kirim
- Pengiriman form memanggil delegateTask dengan parameter catatan pekerjaan yang benar

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Tambahkan skenario otorisasi role HRD pada handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan test case pada TestErrorsMapToStatusAndCode untuk memastikan peran non-HRD ditolak saat mengakses endpoint HRD, dan aktor HRD ditolak saat mengakses endpoint tindakan karyawan/manajer.

**Alasan:** Memenuhi checklist test.authz untuk memastikan pemisahan kewenangan role HRD baru.

```go
{"employee calls hrd verify", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
{"hrd submits leave request", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Panggilan endpoint verify-hrd oleh karyawan mengembalikan kode HTTP 403 FORBIDDEN
- Panggilan submit cuti oleh HRD mengembalikan kode HTTP 403 FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur diambil secara otomatis berdasarkan durasi cuti pada saat pengajuan, bukan dari pilihan manual antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan terkait perubahan cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: belum ditangani
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Styling menggunakan kelas CSS global dan komponen yang sudah ada tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Label status menggunakan pemetaan yang sudah ada pada modul status.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen UI dilakukan dengan memperbarui pengujian panel yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Styling dasar menggunakan file CSS yang sudah ada dan kelas utilitas yang tersedia.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Pola gaya yang ada pada lembar kerja dan komponen dasar sudah mencukupi tanpa memerlukan tambahan kelas CSS khusus.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Label status permohonan cuti tidak mengalami penambahan status baru yang mengubah label yang sudah ada.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Pengujian komponen antarmuka spesifik untuk form atau panel peninjauan yang sudah ada belum memerlukan perubahan skenario pengujian UI baru untuk tugas ini.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya untuk elemen baru dapat menggunakan kelas CSS yang sudah ada di leave.css tanpa penambahan berkas baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Langkah ini tidak memperkenalkan status dokumen baru yang mengubah label status.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S14, S18)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S19)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Durasi cuti dihitung secara inklusif (hari pertama dan terakhir dihitung) menggunakan properti Days pada domain request.
- Percabangan GW-LV-LAMA dievaluasi secara otomatis pada saat fungsi NewRequest atau Submit dijalankan.
- Jalur "Tidak" pada gateway "Lebih dari 5 hari?" berfungsi sebagai jalur default ketika lama_cuti kurang dari atau sama dengan 5 hari.
- Kondisi lama_cuti menggunakan perhitungan hari inklusif dari tanggal mulai dan selesai.
- Gateway GW-LV-SINGKAT-SPLIT membagi alur berdasarkan input rekan_terdampak dan pekerjaan_berjalan.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi pada permintaan cuti.
- Proses verifikasi HRD mengikuti pola peninjauan yang mirip dengan manajer.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon sesuai dengan catatan pada diagram.
- Atasan yang melakukan penunjukan adalah atasan dari pemohon cuti.
- Tugas 'Kabari rekan satu tim' (LV-017) dilakukan oleh Karyawan sebagai bagian dari percabangan setelah pengajuan cuti dengan kondisi tertentu.
- Perubahan migrasi database baru mengikuti penomoran urut selanjutnya setelah migrasi terakhir.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh karyawan pemohon cuti setelah pengajuan.
- Pemilihan rekan kerja yang dititipkan dilakukan melalui antarmuka tambahan sebelum atau sesudah pengajuan.
- Peran baru HRD disimpan di kolom role pada tabel employees seperti peran lainnya.

## Risiko

- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status persetujuan terpisah atau cukup berupa log event di leave_events?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) mengubah status dokumen cuti atau hanya mencatat audit trail di log leave_events?
- Apakah verifikasi HRD (LV-015) bersifat memblokir sebelum peninjauan atasan atau dapat berjalan paralel setelah pengajuan cuti berdurasi > 5 hari?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) memerlukan konfirmasi eksplisit dari rekan kerja atau hanya sekadar pengiriman notifikasi searah?
- Apakah tugas C5 ('Tunjuk pengganti tugas') harus dijalankan sebelum atau sesudah verifikasi HRD belum ditentukan secara eksplisit pada alur BPMN.
- Apakah verifikasi HRD (C4) dapat menolak pengajuan cuti secara langsung atau hanya melakukan verifikasi kelengkapan berkas.
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dilakukan secara independen sebelum peninjauan akhir atau saling menunggu penggabungan (join gateway) sebelum persetujuan manajer?
- Apakah tugas penitipan pekerjaan (LV-018) memvalidasi status cuti harus dalam status SUBMITTED atau bisa setelah disetujui atasan perlu konfirmasi spesifikasi BPMN.
- Ketiadaan API endpoint spesifik untuk aksi penunjukan pengganti tugas dan verifikasi HRD pada sketsa UI mengasumsikan handler onAssigned dan onVerified sudah disediakan oleh layer usecase/API.
- Apakah tugas 'Kabari rekan satu tim' (LV-017) membutuhkan endpoint API transisi tersendiri atau cukup tercatat otomatis sebagai efek samping submit berdasarkan flag rekan_terdampak?
- Apakah penunjukan pengganti tugas (LV-016) wajib dilakukan sebelum permohonan dapat disetujui (approve) oleh atasan atau merupakan alur independen?
- Inkonsistensi penamaan status alur antar layer dapat menyebabkan kegagalan rendering UI atau penolakan query status di database.
- Evaluasi percabangan rekan terdampak dan pekerjaan berjalan berpotensi ambigu jika kedua kondisi terpenuhi secara bersamaan pada exclusive gateway.

## Temuan reviewer lain

- **medium** (S1, S9, S10): Status PENDING_HRD_VERIFICATION pada migrasi skema S1 tidak sinkron dengan status PENDING_HRD yang dirujuk pada komponen UI LeaveHrdPanel di S9, dan status AWAITING_SUBSTITUTE pada S10 tidak terdapat pada daftar migrasi S1.
- **low** (S6, S8, S12): Aktivitas 'Kabari rekan satu tim' (LV-017) memiliki endpoint dan usecase tersendiri di backend, namun tidak dibuatkan komponen UI khusus seperti form dialog yang dibuat untuk aktivitas titip pekerjaan di S12.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitInput`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- item: a api step cannot address this checklist item (`api.decision`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyLeaveRequestByHrd`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitThenHrdVerify`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateTaskFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 18 calls · 139918 tokens · 94 s
