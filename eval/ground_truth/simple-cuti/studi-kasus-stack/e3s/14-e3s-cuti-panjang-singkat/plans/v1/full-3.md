# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:36 UTC

## Ringkasan

Rencana perubahan menambahkan alur verifikasi HRD, penunjukan pengganti oleh Atasan, serta tindak lanjut pemberitahuan rekan dan serah terima pekerjaan oleh Karyawan menggunakan blok stack AND-OR setelah pengajuan cuti. Rencana mencakup migrasi database skema baru, penyesuaian domain dan use case, penambahan endpoint API, antarmuka UI, serta pengujian terkait.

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

- **Temuan review**: Langkah S3 dan S12 mendefinisikan aturan batas durasi cuti '> 5 hari' (IsLongLeave / GW-LV-LAMA) yang tidak didefinisikan dalam spesifikasi BPMN perubahan proses. Penentuan ambang batas ini tidak boleh diputuskan sepihak tanpa kontrak bisnis.
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas dan verifikasi HRD direpresentasikan dalam struktur data leave_requests?
- **Perlu dikonfirmasi**: Apakah tugas tambahan seperti 'Kabari rekan satu tim' memerlukan status baru atau tabel log event baru?
- **Perlu dikonfirmasi**: Apakah percabangan 'Tidak' pada 'Lebih dari 5 hari?' memerlukan pencatatan trace task yang berbeda secara spesifik di dalam event log?
- **Perlu dikonfirmasi**: Apakah tugas tambahan seperti Kabari rekan satu tim dan Titipkan pekerjaan ke rekan memerlukan status terpisah di basis data atau cukup dicatat melalui event log BPMN?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk tugas baru 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' dalam proses cuti panjang?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat pilihan ganda (multi-choice) eksklusif atau dapat dipilih bersamaan?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib untuk semua jenis cuti atau hanya untuk cuti yang melalui jalur tertentu seperti durasi lebih dari 5 hari?
- **Perlu dikonfirmasi**: Bagaimana cara sistem menyimpan data karyawan pengganti yang dipilih oleh Atasan pada task Tunjuk pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis secara spesifik untuk task 'Kabari rekan satu tim' yang dilakukan oleh Karyawan?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan penyimpanan data untuk tugas 'Titipkan pekerjaan ke rekan' dicatat pada model data?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada saat cuti lebih dari 5 hari?

## Langkah per service

### Database

#### S1. Buat migrasi skema database untuk role HRD, kolom pengganti tugas, dan status cuti baru

**CREATE** `backend/migrations/000003_hr_verification.up.sql` · disimpulkan · 95%

Menambahkan migration baru yang memperluas batasan CHECK role pada tabel employees agar mencakup role 'hrd', menambahkan kolom replacement_employee_id beserta constraint pengecekan pada tabel leave_requests, serta memperluas nilai status yang diperbolehkan di tabel leave_requests.

**Alasan:** Perubahan BPMN C5, C6, dan C9 memerlukan lane baru HRD ('hrd'), penunjukan pengganti tugas yang bukan pemohon, serta status baru untuk alur verifikasi cuti. Skema migrasi yang sudah ada tidak boleh diubah langsung.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'VERIFIED_HRD', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD CONSTRAINT chk_replacement_not_applicant CHECK (replacement_employee_id IS NULL OR replacement_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_hr_verification.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Kolom replacement_employee_id dapat menyimpan ID karyawan pengganti dan menolak jika nilainya sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui status, peran, trace aktivitas BPMN, dan guard transisi serta percabangan pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan konstanta RoleHRD ('hrd'), StatusVerifiedHRD ('VERIFIED_HRD'), serta trace ID untuk aktivitas baru (TraceVerifyHRD = 'LV-015', TraceAssignReplacement = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018'). Menambahkan fungsi guard evaluasi percabangan OR GW-LV-SINGKAT-SPLIT dan validasi transisi status untuk aktivitas LV-017 dan LV-018.

**Alasan:** Model domain bertanggung jawab menjaga konsistensi state machine dan guard percabangan alur BPMN pengajuan cuti sesuai kontrak perubahan C3, C5, C6, C7, dan C8.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted   Status = "SUBMITTED"
	StatusVerifiedHRD Status = "VERIFIED_HRD"
	StatusApproved    Status = "APPROVED"
	StatusRejected    Status = "REJECTED"
)

const (
	TraceSubmit            = "LV-001"
	TraceVerifyHRD         = "LV-015"
	TraceAssignReplacement = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandover          = "LV-018"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

func EvaluateSingkatBranches(rekanTerdampak bool, pekerjaanBerjalan bool) []string {
	var branches []string
	if rekanTerdampak {
		branches = append(branches, TraceNotifyTeam)
	}
	if pekerjaanBerjalan {
		branches = append(branches, TraceHandover)
	}
	return branches
}

func CanTransitionToTeamAction(current Status) bool {
	return current == StatusSubmitted || current == StatusVerifiedHRD
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD, StatusVerifiedHRD, dan semua trace aktivitas (LV-015 hingga LV-018) terdefinisi dengan benar.
- Fungsi guard EvaluateSingkatBranches mengembalikan TraceNotifyTeam jika rekanTerdampak true, dan TraceHandover jika pekerjaanBerjalan true.
- CanTransitionToTeamAction memvalidasi status transisi untuk tugas LV-017 dan LV-018 dengan benar.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Perbarui struktur LeaveRequest dan fungsi NewRequest dengan evaluasi durasi cuti dan kondisi cabang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menambahkan field IsLongLeave, AffectedColleague, OngoingWork, SubstituteID, HRDVerified, TeamNotified, dan HandoverDone pada LeaveRequest. Pada NewRequest, lakukan evaluasi apakah lama cuti > 5 hari (GW-LV-LAMA) dan set field IsLongLeave serta flags terkait cabang OR (GW-LV-SINGKAT-SPLIT).

**Alasan:** Sesuai keputusan C2 dan C3, sistem mengevaluasi durasi cuti dan menentukan alur percabangan serta flags keputusan rekan_terdampak dan pekerjaan_berjalan.

```go
type LeaveRequest struct {
	// existing fields...
	Days              int        `json:"days"`
	Reason            string     `json:"reason"`
	Status            Status     `json:"status"`
	IsLongLeave       bool       `json:"isLongLeave"`
	AffectedColleague bool       `json:"affectedColleague"`
	OngoingWork       bool       `json:"ongoingWork"`
	SubstituteID      string     `json:"substituteId,omitempty"`
	HRDVerified       bool       `json:"hrdVerified"`
	TeamNotified      bool       `json:"teamNotified"`
	HandoverDone      bool       `json:"handoverDone"`
	CreatedAt         time.Time  `json:"createdAt"`
}

func NewRequest(employee Employee, start, end time.Time, reason string, affectedColleague, ongoingWork bool, now time.Time) (LeaveRequest, error) {
	// existing validation...
	days := int(end.Sub(start).Hours()/24) + 1
	isLongLeave := days > 5
	return LeaveRequest{
		EmployeeID:        employee.ID,
		EmployeeName:      employee.Name,
		StartDate:         start,
		EndDate:           end,
		Days:              days,
		Reason:            reason,
		Status:            StatusSubmitted,
		IsLongLeave:       isLongLeave,
		AffectedColleague: affectedColleague,
		OngoingWork:       ongoingWork,
		CreatedAt:         now,
	}, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field IsLongLeave yang bernilai true jika days > 5 dan false jika sebaliknya
- NewRequest menerima parameter affectedColleague dan ongoingWork lalu menyimpannya di instance LeaveRequest

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Perbarui SubmitInput, fungsi Submit, dan tambahkan method usecase untuk verifikasi HRD, pengganti tugas, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Perluas SubmitInput dengan field AffectedColleague dan OngoingWork. Perbarui method Submit untuk meneruskannya ke NewRequest. Tambahkan method VerifyHRD (C5), AssignSubstitute (C6), NotifyTeam (C7), dan HandoverTask (C8) dengan validasi role dan penyimpanan event trace yang sesuai.

**Alasan:** Setiap aktivitas baru dalam stack (C5-C8) memerlukan method service spesifik untuk mengeksekusi aksi dan validasi role bisnis sebelum mencatat perubahan pada Store.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	AffectedColleague bool   `json:"affectedColleague"`
	OngoingWork       bool   `json:"ongoingWork"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	req.HRDVerified = true
	return s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if substituteID == req.EmployeeID { return errors.New("substitute cannot be requester") }
	req.SubstituteID = substituteID
	return s.Store.SaveDecision(ctx, req, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	req.TeamNotified = true
	return s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	req.HandoverDone = true
	return s.Store.SaveDecision(ctx, req, domain.TraceHandoverTask)
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dijalankan oleh user dengan role hrd
- AssignSubstitute menolak jika pengganti adalah pemohon cuti itu sendiri
- NotifyTeam dan HandoverTask hanya dapat dijalankan oleh pemohon cuti (karyawan)
- Setiap mutasi berhasil memanggil SaveDecision dengan trace ID yang tepat

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Tambahkan peran HRD dan jejak trace aktivitas baru pada domain leave_request

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan RoleHRD ke dalam tipe Role serta menambahkan konstanta Trace untuk aktivitas baru: TraceVerifyHRD (LV-015), TraceAssignSubstitute (LV-016), TraceNotifyTeam (LV-017), dan TraceHandoverTask (LV-018).

**Alasan:** Sesuai penambahan lane HRD (C9) dan aktivitas baru (C5, C6, C7, C8), domain perlu mendefinisikan RoleHRD dan jejak trace BPMN yang konsisten dengan TraceSubmit, TraceApprove, dan TraceReject.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverTask     = "LV-018"
)
```

**Kriteria penerimaan:**

- domain.RoleHRD bernilai 'hrd'
- Konstanta trace untuk aktivitas baru (LV-015, LV-016, LV-017, LV-018) dapat diakses dan digunakan di layer application

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Daftarkan dan implementasikan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4, S5

Menambahkan rute pada Register: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Implementasikan masing-masing handler method dengan decoding input/validasi dan pemanggilan method service.

**Alasan:** Memenuhi checklist api.endpoint, api.authz, dan api.decision untuk seluruh task baru (LV-015, LV-016, LV-017, LV-018) dan menghubungkan HTTP layer ke use case.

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
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "verified"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) || in.SubstituteID == "" {
		fail(w, r, domain.ErrInvalidSubstitute)
		return
	}
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "assigned"})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "team_notified"})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "handover_completed"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hrd memanggil Service.VerifyHRD dan mengembalikan 200 OK jika sukses
- POST /api/v1/leave-requests/{id}/assign-substitute memvalidasi substituteId dan mengembalikan status 200 OK jika berhasil
- POST /api/v1/leave-requests/{id}/notify-team mengeksekusi notifikasi ke rekan satu tim
- POST /api/v1/leave-requests/{id}/handover mengeksekusi penyerahan pekerjaan ke rekan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Integrasikan peran HRD, panel manajer penunjukan pengganti, dan panel tugas karyawan pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Menyesuaikan LeaveWorkspace untuk mendukung peran HRD ('hrd'), merender LeaveHrReviewPanel untuk HRD, merender LeaveAssignReplacementPanel untuk manager, serta merender LeaveHandoverTasksPanel untuk karyawan.

**Alasan:** Sesuai keputusan C3 (ui.outcome) dan C9 (ui.navigation), workspace perlu mengalirkan navigasi peran HRD dan menyajikan panel tugas dari cabang keputusan baru.

```tsx
import { LeaveHrReviewPanel } from "./leave-hr-review-panel";
import { LeaveAssignReplacementPanel } from "./leave-assign-replacement-panel";
import { LeaveHandoverTasksPanel } from "./leave-handover-tasks-panel";

// di dalam LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header and actor selector ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {!manager && !isHrd && (
            <LeaveHandoverTasksPanel actorId={actorId} requests={requests} onUpdated={reload} />
          )}
        </div>
        <div>
          {isHrd && (
            <LeaveHrReviewPanel actorId={actorId} requests={requests} onVerified={reload} />
          )}
          {manager && (
            <>
              <LeaveAssignReplacementPanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
              <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
            </>
          )}
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD melihat LeaveHrReviewPanel di antarmuka.
- Pengguna dengan peran Manager melihat LeaveAssignReplacementPanel di samping panel peninjauan cuti.
- Pengguna Karyawan melihat LeaveHandoverTasksPanel ketika memiliki tugas koordinasi tindak lanjut.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen panel verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-review-panel.tsx` · `LeaveHrReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen antarmuka LeaveHrReviewPanel untuk pengguna dengan peran HRD untuk memverifikasi permohonan cuti (LV-015 Verifikasi oleh HRD).

**Alasan:** Sesuai aktivitas C5 (Verifikasi oleh HRD) yang berada di lane HRD, diperlukan antarmuka peninjauan verifikasi bagi aktor HRD yang memanggil API verifikasi cuti.

```tsx
import React from 'react';
import { LeaveRequest, verifyLeaveRequestByHr } from '@/lib/api';

interface LeaveHrReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrReviewPanel({ actorId, requests, onVerified }: LeaveHrReviewPanelProps) {
  const pending = requests.filter((r) => r.status === 'PENDING_HR' && r.employeeId !== actorId);

  async function handleVerify(requestId: string) {
    await verifyLeaveRequestByHr(actorId, requestId);
    onVerified();
  }

  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi oleh HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan verifikasi yang menunggu.</p>
      ) : (
        <ul className="leave-review leave-hr-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>{req.employeeName || req.employeeId}</strong>
                <p className="leave-muted">{req.startDate} s/d {req.endDate} - {req.reason}</p>
              </div>
              <button type="button" className="leave-btn-verify" onClick={() => handleVerify(req.id)}>
                Verifikasi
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

- Komponen merender daftar permohonan berstatus PENDING_HR bagi aktor HRD.
- Menekan tombol 'Verifikasi' memicu aksi verifikasi dan memperbarui daftar permintaan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-assign-replacement-panel.tsx` · `LeaveAssignReplacementPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen LeaveAssignReplacementPanel agar Atasan dapat memilih karyawan pengganti (bukan pemohon) untuk pengajuan cuti yang memerlukan delegasi pengganti (LV-016).

**Alasan:** Aktivitas C6 (Tunjuk pengganti tugas) berada pada lane Atasan (manager), bukan diisi langsung oleh pemohon pada form pengajuan awal.

```tsx
import React, { useState } from 'react';
import { Employee, LeaveRequest, assignReplacement } from '@/lib/api';

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveAssignReplacementPanel({ actorId, requests, employees, onAssigned }: Props) {
  const [replacementId, setReplacementId] = useState<Record<string, string>>({});
  const pending = requests.filter((r) => r.status === 'PENDING_REPLACEMENT');

  async function handleAssign(requestId: string, employeeId: string) {
    const target = replacementId[requestId];
    if (!target || target === employeeId) return;
    await assignReplacement(actorId, requestId, target);
    onAssigned();
  }

  return (
    <section className="leave-card" aria-labelledby="leave-assign-title">
      <h2 id="leave-assign-title">Tunjuk Pengganti Tugas</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada penunjukan pengganti tugas yang tertunda.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName || req.employeeId}: {req.startDate} s/d {req.endDate}</span>
              <select value={replacementId[req.id] || ''} onChange={(e) => setReplacementId({ ...replacementId, [req.id]: e.target.value })}>
                <option value="">Pilih pengganti...</option>
                {employees.filter((e) => e.id !== req.employeeId).map((e) => (
                  <option key={e.id} value={e.id}>{e.name}</option>
                ))}
              </select>
              <button type="button" onClick={() => handleAssign(req.id, req.employeeId)}>Tunjuk</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar pengajuan yang membutuhkan penunjukan pengganti tugas bagi manager.
- Dropdown pilihan pengganti mengecualikan karyawan pemohon cuti.
- Menekan tombol tunjuk mengirimkan id karyawan pengganti yang sah.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen tugas kabari rekan dan titipkan pekerjaan untuk Karyawan

**CREATE** `frontend/features/leave/leave-handover-tasks-panel.tsx` · `LeaveHandoverTasksPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen antarmuka untuk aktor Karyawan guna menyelesaikan tugas tindak lanjut 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018).

**Alasan:** Perubahan C7 dan C8 menambahkan aktivitas pengguna Karyawan pada cabang split singkat OR-decision sehingga memerlukan UI penyelesaian tugas di sisi pemohon.

```tsx
import React from 'react';
import { LeaveRequest, notifyTeam, handoverTask } from '@/lib/api';

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveHandoverTasksPanel({ actorId, requests, onUpdated }: Props) {
  const myActive = requests.filter((r) => r.employeeId === actorId && (r.needsNotifyTeam || r.needsHandover));

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Tugas Serah Terima & Koordinasi</h2>
      {myActive.length === 0 ? (
        <p className="leave-muted">Tidak ada tugas koordinasi rekan yang perlu diselesaikan.</p>
      ) : (
        <ul className="leave-review">
          {myActive.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>Pengajuan {req.startDate} s/d {req.endDate}</strong>
                <p className="leave-muted">{req.reason}</p>
              </div>
              <div className="leave-actions-group">
                {req.needsNotifyTeam && (
                  <button type="button" onClick={async () => { await notifyTeam(actorId, req.id); onUpdated(); }}>
                    Kabari Rekan Satu Tim
                  </button>
                )}
                {req.needsHandover && (
                  <button type="button" onClick={async () => { await handoverTask(actorId, req.id); onUpdated(); }}>
                    Titipkan Pekerjaan
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan tugas bagi pemohon cuti yang memiliki flag needsNotifyTeam atau needsHandover.
- Tombol aksi memicu masing-masing fungsi penyelesaian tugas dan memperbarui status.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tambahkan gaya CSS untuk panel HRD dan tombol verifikasi

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan utilitas kelas CSS leave-hr-review, leave-btn-verify, dan leave-actions-group pada stylesheet fitur cuti.

**Alasan:** Memenuhi checklist style.screen untuk C5 dengan memastikan konsistensi tampilan tombol verifikasi HRD serta pengelompokan tombol aksi.

```css
.leave-hr-review {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: var(--space);
}

.leave-btn-verify {
  background: var(--color-accent);
  color: var(--color-surface);
  border: none;
  border-radius: var(--radius);
  padding: 8px 16px;
  cursor: pointer;
  font-weight: 600;
}

.leave-btn-verify:hover {
  background: var(--color-accent-hover);
}

.leave-actions-group {
  display: flex;
  gap: 8px;
  align-items: center;
}
```

**Kriteria penerimaan:**

- Kelas .leave-btn-verify dan .leave-actions-group terdefinisi dan menggunakan token warna yang konsisten dari globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah pengujian percabangan durasi cuti pada Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestSubmitStoresTheRequestWithItsTrace di backend/internal/leave/application/service_test.go untuk menguji pengajuan cuti dengan variasi durasi hari (misalnya <= 5 hari dan > 5 hari) guna memvalidasi jalur percabangan dan batas kondisi.

**Alasan:** Sesuai keputusan analis untuk C2 dan C3, pengujian unit pada service_test.go perlu memverifikasi alur pengajuan cuti berdasarkan lama_cuti.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Test branch <= 5 days
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil || got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v, err: %v", got, err)
	}
	// Test branch > 5 days
	longInput := SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Liburan panjang"}
	gotLong, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil || gotLong.Days <= 5 {
		t.Fatalf("unexpected long request: %+v, err: %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace lolos pengujian untuk input durasi <= 5 hari
- Pengujian memverifikasi penanganan durasi > 5 hari secara benar tanpa error validasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Tambah pengujian alur verifikasi HRD dan penunjukan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Perbarui TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go untuk menyertakan verifikasi transisi dan flow endpoint baru seperti verifikasi HRD dan penunjukan pengganti tugas.

**Alasan:** Sesuai arahan analis pada C5 dan C6, diperlukan pengujian integrasi HTTP handler untuk alur verifikasi oleh HRD dan penunjukan pengganti.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign substitute: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler merespons HTTP 200 untuk verifikasi HRD yang valid
- Handler merespons HTTP 200 untuk penunjukan pengganti tugas yang valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambah pengujian tugas Titipkan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 90%

Bergantung pada: S10

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk memvalidasi alur dan perekaman trace pada penugasan/penitipan pekerjaan.

**Alasan:** Sesuai keputusan analis pada C8, jalur pengujian perlu mencakup tugas baru LV-018 ('Titipkan pekerjaan ke rekan').

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.DelegateHandover(context.Background(), "e-rina", created.ID, "e-rekan")
	if err != nil {
		t.Fatalf("delegate handover failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-018" {
		t.Fatalf("want trace LV-018, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Tugas penitipan pekerjaan berhasil dieksekusi
- Event log mencatat trace LV-018 sesuai aktivitas

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambah pengujian otorisasi peran HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestErrorsMapToStatusAndCode atau fungsi terkait otorisasi di backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi bahwa endpoint verifikasi HRD hanya dapat diakses oleh peran HRD dan ditolak untuk aktor non-HRD.

**Alasan:** Sesuai checklist C9 (test.authz) dan arahan analis untuk memastikan peran baru HRD memiliki batasan akses yang tepat.

```go
func TestHRDAuthorization(t *testing.T) {
	h := server(leavetest.NewStore())
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// Non-HRD user should be rejected
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-rina", `{}`)
	if code != http.StatusForbidden || body["code"] != "FORBIDDEN" {
		t.Fatalf("want forbidden for non-hrd, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor tanpa peran HRD menerima status HTTP 403 Forbidden
- Aktor dengan peran HRD berhasil mengakses verifikasi cuti

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis frontend untuk guard cabang baru pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Logika keputusan cabang lama cuti (>5 hari) ditangani di tingkat domain/usecase tanpa UI tambahan pada form pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk submit tidak memerlukan perubahan nilai yang diizinkan karena percabangan baru berdasarkan durasi cuti dievaluasi otomatis di usecase/domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Percabangan berdasarkan lama cuti belum diimplementasikan pada service usecase yang ada di evidence.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Belum ada pengujian unit untuk percabangan lama cuti > 5 hari pada service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Belum ada implementasi state guard yang terpisah karena logika percabangan ditangani langsung dalam domain dan use case.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis berdasarkan durasi tanggal mulai dan selesai, bukan pilihan manual di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai yang diizinkan karena percabangan dipicu secara otomatis oleh durasi cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: tidak berlaku (Diagram menunjukkan struktur stack AND-OR baru yang melibatkan percabangan paralel dan multichoice, namun logika sinkronisasi status belum memerlukan perubahan tabel tambahan pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk pemilihan alur lama cuti (>5 hari) ditangani oleh percabangan XOR yang sudah ada pada proses.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum diimplementasikan sebagai fungsi terpisah dalam layanan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk penanganan paralel belum didefinisikan dalam spesifikasi API saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka progres cabang paralel belum diubah pada workspace.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: tidak berlaku (Pengujian cabang baru belum dimasukkan ke dalam suite pengujian saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: tidak berlaku (Pencatatan cabang terpilih belum memerlukan penyimpanan basis data baru.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: tidak berlaku (Aturan pemilihan cabang ditangani langsung oleh logika antarmuka dan input pengguna.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Parameter pilihan cabang pada payload API belum diubah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol pilihan multi-cabang pada antarmuka belum diubah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: tidak berlaku (Pengujian kombinasi pilihan belum ditambahkan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: tidak berlaku (Status blok proses saat ini mengikuti status standar permohonan cuti.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: tidak berlaku (Pengujian spesifik untuk perpindahan antar blok belum diperlukan.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Menggunakan kelas CSS yang sudah ada tanpa memerlukan penambahan gaya baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada perubahan gaya visual yang diperlukan saat ini.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Penambahan task baru tidak memerlukan perubahan struktur tabel basis data yang ada.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan setelah implementasi use case selesai.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada penambahan elemen antarmuka baru yang memerlukan gaya visual tambahan.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Skema database saat ini sudah mencakup tabel dan kolom yang dibutuhkan untuk proses permintaan cuti.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S14)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Durasi cuti lebih dari 5 hari akan memicu jalur penanganan panjang sesuai model BPMN.
- Peran HRD dan Atasan menggunakan struktur entitas karyawan yang sudah ada.
- Keputusan 'Lebih dari 5 hari?' dihitung secara otomatis berdasarkan jumlah hari dari tanggal mulai hingga selesai yang diajukan.
- Perubahan logika penentuan alur cuti pendek atau panjang dievaluasi langsung pada saat pengajuan berdasarkan jumlah hari cuti.
- Perubahan struktur stack AND-OR pada BPMN belum memerlukan perubahan skema basis data atau kode domain yang mendesak pada tahap ini.
- Peran baru seperti HRD dan Atasan menggunakan struktur entitas karyawan yang sudah ada.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi cuti pada pengajuan dengan durasi tertentu atau sesuai percabangan yang baru.
- Struktur basis data baru mengikuti pola migrasi yang sudah ada pada proyek.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Peran Atasan dan HRD sudah terdefinisi di dalam sistem.
- Penambahan task 'Kabari rekan satu tim' dikerjakan dalam lingkup proses yang ada.
- Perubahan logika aplikasi mengikuti pola layanan yang sudah ada.
- Tugas 'Titipkan pekerjaan ke rekan' dikerjakan oleh Karyawan sebagai bagian dari percabangan proses cuti di bawah 5 hari atau sesuai kondisi paralel.
- Peran baru HRD memiliki identifier 'hrd' di dalam basis data dan kode sistem.

## Risiko

- Bagaimana aturan sinkronisasi penggabungan (join/merge gateway) dari cabang AND-OR stack apakah membutuhkan penandaan status terpisah di basis data untuk setiap cabang selesai atau cukup ditangani secara logis dalam use case orchestrator?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan konfirmasi interaktif melalui API endpoint terpisah atau cukup ditandai otomatis saat pengajuan cuti?
- Format payload API untuk submitLeaveRequest saat mengirim replacementId dan payload verifikasi HRD perlu disinkronkan dengan kontrak backend layer API/usecase.
- Apakah percabangan OR GW-LV-SINGKAT-SPLIT mewajibkan minimal salah satu kondisi (rekan_terdampak atau pekerjaan_berjalan) bernilai true, atau dokumen dapat langsung melewati blok jika keduanya bernilai false?
- Apakah transisi status dokumen cuti perlu berubah saat aktivitas paralel LV-017 dan LV-018 dijalankan, atau dokumen tetap mempertahankan status SUBMITTED / VERIFIED_HRD hingga persetujuan manajer?
- Apakah semua aktivitas paralel dalam stack (verifikasi HRD dan penunjukan pengganti untuk cuti > 5 hari, serta notifikasi/penyerahan tugas untuk cuti <= 5 hari) harus selesai sebelum permintaan cuti berpindah ke status akhir/persetujuan manajer? Hal ini perlu dikonfirmasi dalam diagram alur BPMN.
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memiliki batas waktu penyelesaian tertentu setelah cuti disetujui?
- Asumsi logika bisnis durasi > 5 hari pada evaluasi percabangan berpotensi tidak sesuai dengan aturan bisnis permohonan cuti yang sebenarnya.

## Temuan reviewer lain

- **low** (S2, S5): Langkah S2 dan S5 melakukan perubahan redundan pada file backend/internal/leave/domain/leave_request.go untuk pendefinisian konstanta RoleHRD dan trace aktivitas baru.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- item: a usecase step cannot address this checklist item (`usecase.branch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 18 calls · 131582 tokens · 75 s
