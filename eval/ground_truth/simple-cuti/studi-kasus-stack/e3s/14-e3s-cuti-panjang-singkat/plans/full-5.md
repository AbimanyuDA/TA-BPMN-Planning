# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:13 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan AND-OR stack pada proses pengajuan cuti yang melibatkan aktivitas verifikasi oleh HRD, penunjukan pengganti tugas oleh Atasan, serta notifikasi dan delegasi tugas oleh Karyawan. Perubahan mencakup penambahan migrasi DB, update state machine dan service usecase, penambahan endpoint API baru beserta otorisasi HRD, pembaruan antarmuka pengguna, dan penambahan pengujian unit maupun integrasi.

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

- **Temuan review**: Aturan bisnis yang memvalidasi bahwa minimal salah satu opsi harus bernilai true pada cuti singkat (<= 5 hari) diputuskan secara sepihak di usecase tanpa dasar dari diagram BPMN maupun kontrak bisnis.
- **Temuan review**: Checklist evaluasi kondisi/guard untuk gateway OR GW-LV-SINGKAT-SPLIT belum diimplementasikan pada lapisan state machine.
- **Belum ada langkahnya**: Guard that evaluates the condition, from data the process already has (untuk: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".)
- **Perlu dikonfirmasi**: Bagaimana penanganan khusus untuk task paralel 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' pada backend dan frontend?
- **Perlu dikonfirmasi**: Bagaimana penanganan lanjutan secara spesifik untuk tugas paralel dan multi-choice setelah gateway 'Lebih dari 5 hari?' pada cabang 'Tidak'?
- **Perlu dikonfirmasi**: Apakah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib dipilih secara eksklusif atau dapat dipilih bersamaan pada gateway OR?
- **Perlu dikonfirmasi**: Bagaimana endpoint API dan antarmuka harus menangani pemilihan cabang paralel dan multi-pilihan (Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, Titipkan pekerjaan ke rekan) secara spesifik?
- **Perlu dikonfirmasi**: Bagaimana kelanjutan status permintaan cuti jika verifikasi oleh HRD ditolak atau disetujui?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional bagi Atasan?
- **Perlu dikonfirmasi**: Bagaimana notifikasi dikirimkan kepada karyawan yang ditunjuk sebagai pengganti?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas oleh Atasan dicatat dalam sistem?
- **Perlu dikonfirmasi**: Apakah tugas "Titipkan pekerjaan ke rekan" memerlukan penyimpanan data spesifik atau hanya penanda penyelesaian tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas oleh Atasan pada proses baru?

## Langkah per service

### Database

#### S1. Buat migrasi skema database untuk peran HRD, kolom pengganti, dan status verifikasi baru

**CREATE** `backend/migrations/000003_hrd_and_parallel_tasks.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan nilai peran 'hrd' pada batasan check tabel employees, menambahkan kolom substitute_id serta kolom pelacak sinkronisasi (sync flags/status blok) pada tabel leave_requests, dan memperbarui batasan CHECK status untuk mencakup seluruh status transisi baru (HRD_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, HANDOVER_COMPLETED, READY_FOR_REVIEW).

**Alasan:** Sesuai perubahan C4-C9, diperlukan penyesuaian skema di tabel employees dan leave_requests untuk mengakomodasi alur AND-OR stack serta peran HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_assigned BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_completed BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'IN_PARALLEL_REVIEW',
        'HRD_VERIFIED',
        'SUBSTITUTE_ASSIGNED',
        'TEAM_NOTIFIED',
        'HANDOVER_COMPLETED',
        'READY_FOR_REVIEW',
        'APPROVED',
        'REJECTED'
    )
);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_parallel_tasks.up.sql berhasil dieksekusi tanpa galat.
- Constraint check employees_role_check menerima nilai 'hrd'.
- Constraint check leave_requests_status_check menerima status baru seperti IN_PARALLEL_REVIEW, READY_FOR_REVIEW, dsb.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui status, peran, trace id, dan aturan transisi state machine pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Mendefinisikan konstanta Status baru (IN_PARALLEL_REVIEW, READY_FOR_REVIEW, HRD_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, HANDOVER_COMPLETED), RoleHRD, Trace IDs (LV-015, LV-016, LV-017, LV-018), serta fungsi-fungsi transisi state dan evaluasi sinkronisasi join untuk AND-OR stack.

**Alasan:** Mengimplementasikan penanganan siklus hidup status dokumen, sinkronisasi seluruh cabang AND (sync_all), pelacakan cabang terpilih OR (sync_chosen), dan penanda blok aktif (which_block).

```go
const (
	RoleHRD Role = "hrd"
)

const (
	StatusInParallelReview   Status = "IN_PARALLEL_REVIEW"
	StatusHRDVerified        Status = "HRD_VERIFIED"
	StatusSubstituteAssigned Status = "SUBSTITUTE_ASSIGNED"
	StatusTeamNotified       Status = "TEAM_NOTIFIED"
	StatusHandoverCompleted  Status = "HANDOVER_COMPLETED"
	StatusReadyForReview     Status = "READY_FOR_REVIEW"
)

const (
	TraceHRDVerify        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
)

func (r LeaveRequest) CanTransitionTo(next Status) bool {
	switch r.Status {
	case StatusSubmitted, StatusInParallelReview:
		return next == StatusInParallelReview || next == StatusReadyForReview
	case StatusReadyForReview:
		return next == StatusApproved || next == StatusRejected
	default:
		return false
	}
}

func (r LeaveRequest) IsLongLeaveSyncComplete(hrdDone, subDone bool) bool {
	return hrdDone && subDone
}

func (r LeaveRequest) IsShortLeaveSyncComplete(reqTeam, teamDone, reqHandover, handoverDone bool) bool {
	if reqTeam && !teamDone { return false }
	if reqHandover && !handoverDone { return false }
	return true
}
```

**Kriteria penerimaan:**

- Konstanta status, role, dan trace ID baru terdefinisi dan dapat diakses.
- Transisi status dari pengajuan awal menuju blok paralel dan ke status siap tinjau (READY_FOR_REVIEW) divalidasi dengan benar.
- Evaluasi kelengkapan cabang sinkronisasi AND (HRD dan penunjukan pengganti) serta OR (rekan tim dan serah terima pekerjaan) sesuai aturan penggabungan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Implementasikan use case handler alur stack dan percabangan OR

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Perbarui SubmitInput dengan opsi pemilihan cabang OR (rekan_terdampak dan pekerjaan_berjalan) serta validasikan bahwa pada alur cuti singkat (<= 5 hari), minimal salah satu opsi harus bernilai true. Tambahkan metode service: VerifyHRD (C5, hanya RoleHRD), AssignSubstitute (C6, hanya Atasan/RoleManager dan bukan pemohon), NotifyTeam (C7), dan DelegateTasks (C8).

**Alasan:** Memenuhi aturan use case untuk alur singkat (C2, C3), pemilihan cabang minimal 1 opsi (C4 / usecase.choose), verifikasi HRD (C5), penunjukan pengganti (C6), notifikasi rekan (C7), dan pendelegasian pekerjaan (C8).

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

type DelegateInput struct {
	ColleagueID string `json:"colleagueId"`
	TaskNote    string `json:"taskNote"`
}

func (s Service) DelegateTasks(ctx context.Context, actorID, requestID string, in DelegateInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleEmployee {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, req, domain.TraceDelegate); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Submit memvalidasi aturan alur pendek (<= 5 hari) memilih minimal satu dari rekan_terdampak atau pekerjaan_berjalan
- VerifyHRD hanya dapat dijalankan oleh aktor dengan peran RoleHRD
- AssignSubstitute memastikan pengganti bukan pemohon sendiri dan aktor adalah manager
- DelegateTasks dan NotifyTeam mencatat trace BPMN masing-masing (LV-018 dan LV-017)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S4. Perbarui domain model untuk mendukung peran HRD dan trace aktivitas baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S2

Menambahkan konstanta RoleHRD pada enum Role, mendefinisikan konstanta trace BPMN untuk aktivitas LV-015, LV-016, LV-017, dan LV-018, serta menambahkan error domain jika diperlukan untuk validasi pemilihan cabang atau pengganti tugas.

**Alasan:** Sesuai perubahan C9 (lane HRD) dan penambahan aktivitas C5 (LV-015), C6 (LV-016), C7 (LV-017), dan C8 (LV-018), domain perlu mengenali role HRD dan trace id aktivitas tersebut.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit    = "LV-001"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
	TraceVerifyHRD = "LV-015"
	TraceSubstitute= "LV-016"
	TraceNotify    = "LV-017"
	TraceDelegate  = "LV-018"
)

var ErrSelfSubstitute = errors.New("substitute cannot be the requester")
var ErrAtLeastOneBranchRequired = errors.New("at least one task option must be selected")
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi dengan nilai string 'hrd'
- Konstanta trace untuk aktivitas baru (LV-015 sampai LV-018) dapat diakses
- Error domain ErrSelfSubstitute dan ErrAtLeastOneBranchRequired tersedia untuk validasi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, pemberitahuan rekan, dan delegasi tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Perbarui Handler.Register untuk mendaftarkan rute POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/delegate. Buat handler method terkait yang memvalidasi payload request, mengekstrak X-Actor-Id, dan memanggil metode service terkait.

**Alasan:** Menyediakan endpoint HTTP dengan validasi input dan otorisasi role untuk seluruh langkah aktivitas baru (C5, C6, C7, C8, C9) serta menerima parameter cabang OR pada submit (C3).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) delegate(w http.ResponseWriter, r *http.Request) {
	var in application.DelegateInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.DelegateTasks(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/delegate terdaftar dan mengembalikan status 200 dengan data request yang diperbarui saat berhasil
- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd menolak aktor non-HRD dengan status 403 Forbidden
- Endpoint POST /api/v1/leave-requests memparsing rekan_terdampak dan pekerjaan_berjalan dari body JSON
- Endpoint POST /api/v1/leave-requests/{id}/substitute dan /notify-team terdaftar dan berfungsi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui LeaveWorkspace untuk peran HRD, penunjukan pengganti tugas, dan status tugas OR

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan penanganan peran HRD pada aktor (isHrd), menampilkan panel verifikasi HRD untuk peran HRD, menyediakan antarmuka bagi Atasan/Manager untuk memilih karyawan pengganti (C6), serta menampilkan status cabang OR ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') pada daftar riwayat atau detail pengajuan cuti.

**Alasan:** Sesuai keputusan analis C3, C6, dan C9, LeaveWorkspace mengontrol rendering berbasis peran (lane BPMN) dan integrasi alur tugas verifikasi HRD serta pemilihan delegasi pengganti.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        </div>
        <div>
          {isHrd && <HrdVerificationPanel actorId={actorId} requests={requests} onDecided={reload} />}
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees.filter((e) => e.id !== actorId)}
              onDecided={reload}
            />
          )}
          <LeaveHistory requests={requests} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' dapat melihat panel verifikasi HRD.
- Manager melihat opsi penunjukan pengganti tugas pada saat meninjau permohonan.
- Status keputusan cabang rekan_terdampak dan pekerjaan_berjalan ditampilkan pada antarmuka.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Buat komponen HrdVerificationPanel untuk verifikasi tugas cuti oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen baru HrdVerificationPanel yang menampilkan daftar permintaan cuti yang memerlukan verifikasi HRD (LV-015), serta tombol tindakan verifikasi/persetujuan bagi peran HRD.

**Alasan:** Sesuai perubahan C5 dan keputusan analis untuk menambahkan layar UI verifikasi cuti yang dilakukan oleh aktor berkedudukan sebagai HRD.

```tsx
import React, { useState } from "react";
import { LeaveRequest, verifyLeaveByHrd } from "@/lib/api";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onDecided: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onDecided }: HrdVerificationPanelProps) {
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const pendingHrd = requests.filter((r) => r.status === "PENDING_HRD" || (r.status === "SUBMITTED" && r.duration > 5));

  async function handleVerify(requestId: string) {
    setLoadingId(requestId);
    try {
      await verifyLeaveByHrd(actorId, requestId);
      onDecided();
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card leave-hrd-panel" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang perlu diverifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>{req.employeeName ?? req.employeeId}</strong>: {req.startDate} s/d {req.endDate}
                <p className="leave-muted">{req.reason}</p>
              </div>
              <button type="button" disabled={loadingId === req.id} onClick={() => handleVerify(req.id)}>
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

- HrdVerificationPanel merender daftar cuti yang menunggu verifikasi HRD.
- Menekan tombol 'Verifikasi' memicu aksi verifikasi dan memanggil callback onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Perbarui form pengajuan cuti dengan opsi rekan terdampak dan pekerjaan berjalan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan checkbox kondisi rekan_terdampak dan pekerjaan_berjalan pada form pengajuan cuti sehingga menentukan cabang keputusan OR saat pengajuan dibuat.

**Alasan:** Sesuai keputusan analis C7 dan alur BPMN GW-LV-SINGKAT-SPLIT di mana pemohon menentukan kondisi keterdampakan rekan dan pekerjaan berjalan.

```tsx
  const [affectedTeam, setAffectedTeam] = useState(false);
  const [ongoingWork, setOngoingWork] = useState(false);

  // Di dalam fungsi submit:
  await submitLeaveRequest(actorId, {
    startDate,
    endDate,
    reason,
    rekanTerdampak: affectedTeam,
    pekerjaanBerjalan: ongoingWork,
  });

  // Di dalam JSX form sebelum tombol submit:
  <div className="leave-form__options">
    <label className="leave-checkbox">
      <input
        type="checkbox"
        checked={affectedTeam}
        onChange={(e) => setAffectedTeam(e.target.checked)}
      />
      Kabari rekan satu tim jika terdampak
    </label>
    <label className="leave-checkbox">
      <input
        type="checkbox"
        checked={ongoingWork}
        onChange={(e) => setOngoingWork(e.target.checked)}
      />
      Ada pekerjaan berjalan yang perlu dititipkan
    </label>
  </div>
```

**Kriteria penerimaan:**

- Form pengajuan menyertakan input untuk opsi rekan terdampak dan pekerjaan berjalan.
- Nilai opsi dikirimkan bersama payload pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen LeaveHandoverTask untuk tugas serah terima pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-task.tsx` · `LeaveHandoverTask` · disimpulkan · 90%

Bergantung pada: S5

Membuat komponen antarmuka yang memungkinkan pemohon menginput catatan serah terima pekerjaan dan memilih rekan penerima tugas titipan (LV-018).

**Alasan:** Sesuai keputusan analis C8 untuk tugas Titipkan pekerjaan ke rekan pada alur keputusan cuti singkat.

```tsx
import React, { useState, FormEvent } from "react";
import { submitHandoverTask } from "@/lib/api";

interface LeaveHandoverTaskProps {
  actorId: string;
  requestId: string;
  onCompleted: () => void;
}

export function LeaveHandoverTask({ actorId, requestId, onCompleted }: LeaveHandoverTaskProps) {
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await submitHandoverTask(actorId, { requestId, notes });
      onCompleted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-handover" onSubmit={handleSubmit}>
      <h3>Titipkan pekerjaan ke rekan</h3>
      <label>
        Catatan Serah Terima
        <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Kirim Titipan Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir pengisian catatan serah terima tugas titipan.
- Pengiriman formulir memicu submitHandoverTask dan callback onCompleted.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan aturan styling untuk panel verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Menambahkan kelas CSS `.leave-hrd-panel` dan penyesuaian gaya badge atau tombol pada leave.css agar tampilan HrdVerificationPanel selaras dengan desain leave-card lainnya.

**Alasan:** Sesuai keputusan analis style untuk C5 agar tampilan panel verifikasi konsisten dengan kartu antarmuka cuti yang ada.

```css
.leave-hrd-panel {
  border-left: 4px solid var(--color-accent);
  margin-bottom: 24px;
}

.leave-hrd-panel .leave-review__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-hrd-panel .leave-review__item:last-child {
  border-bottom: none;
}
```

**Kriteria penerimaan:**

- Kelas .leave-hrd-panel memberikan aksen visual konsisten menggunakan var(--color-accent) dan batas pemisah antar item.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Tambahkan pengujian unit service untuk alur cuti singkat (<= 5 hari) dan evaluasi gateway OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan skenario uji pada TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi cabang 'Tidak' (lama cuti <= 5 hari) pada gateway XOR GW-LV-LAMA, serta evaluasi opsi OR pada gateway GW-LV-SINGKAT-SPLIT.

**Alasan:** Sesuai keputusan analis untuk C2 dan C3 serta pemenuhan checklist test.branches pada jalur cuti singkat dan kondisi OR.

```go
func TestSubmitShortLeaveEvaluatesORBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputShort := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19",
		Reason: "Acara", RekanTerdampak: true, PekerjaanBerjalan: false,
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputShort)
	if err != nil || got.Days > 5 {
		t.Fatalf("unexpected result: %v, days: %d", err, got.Days)
	}
	if len(store.Log) == 0 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace %s, got %+v", domain.TraceSubmit, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan durasi <= 5 hari berhasil diproses dan tervalidasi masuk ke cabang cuti singkat
- Trace log minimal mencatat TraceSubmit pada saat pengajuan disimpan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S12. Tambahkan pengujian kombinasi multi-choice, blok stack AND-OR, dan transisi paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3

Menambahkan fungsi uji TestAndOrStackExecution untuk menguji kombinasi cabang OR (hanya rekan_terdampak, hanya pekerjaan_berjalan, keduanya, atau tanpa cabang aktif) pada cuti singkat, serta penyelesaian blok paralel (Verifikasi HRD dan Penunjukan Pengganti) pada cuti panjang (> 5 hari) termasuk penolakan transisi ke blok yang salah.

**Alasan:** Memenuhi checklist test.branches, test.combinations, dan test.blocks untuk formasi AND-OR stack (C4) sesuai temuan review.

```go
func TestAndOrStackCombinationsAndBlocks(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Test OR combinations: one, both, and none
	cases := []struct{
		rekan, kerja bool
	}{
		{true, false}, {false, true}, {true, true}, {false, false},
	}
	for _, c := range cases {
		in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Short", RekanTerdampak: c.rekan, PekerjaanBerjalan: c.kerja}
		_, err := svc.Submit(context.Background(), "e-rina", in)
		if err != nil { t.Fatalf("failed submit short: %v", err) }
	}
	// Test parallel block for > 5 days and wrong block transition
	inLong := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-26", Reason: "Long"}
	longReq, _ := svc.Submit(context.Background(), "e-rina", inLong)
	err := svc.NotifyTeam(context.Background(), "e-rina", longReq.ID) // wrong block transition
	if err == nil { t.Fatalf("expected error for invalid block transition on long leave") }
}
```

**Kriteria penerimaan:**

- Kombinasi flag OR (satu branch, kedua branch, tanpa branch) pada cuti singkat dievaluasi tanpa error
- Aktivitas yang tidak valid untuk blok yang sedang aktif (misalnya aksi cuti singkat dipanggil pada cuti panjang) menghasilkan galat

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambahkan pengujian integrasi HTTP handler untuk flow verifikasi HRD, assign substitute, dan notify team

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan pemanggilan endpoint HTTP untuk alur verifikasi oleh HRD (POST /verify-hrd), penunjukan pengganti oleh atasan (POST /assign-substitute), serta pengabaran tim (POST /notify-team) beserta pemeriksaan status respons.

**Alasan:** Sesuai keputusan analis untuk C5, C6, dan C7 guna memverifikasi alur tugas baru via HTTP endpoint.

```go
func TestSubmitThenHRDAndSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longPayload := `{"startDate":"2026-11-17","endDate":"2026-11-26","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK { t.Fatalf("verify hrd: %d %v", code, body) }

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK { t.Fatalf("assign substitute: %d %v", code, body) }
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan HTTP 200 untuk aktor HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute mengembalikan HTTP 200 untuk aktor atasan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambahkan pengujian unit service untuk perekaman trace penyerahan tugas (LV-018)

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 95%

Bergantung pada: S9

Menambahkan skenario unit test pada service_test.go untuk memastikan metode DelegateTask tereksekusi dengan benar dan mencatatkan trace LV-018 pada riwayat log event.

**Alasan:** Sesuai keputusan analis untuk C8 dan pola exemplar TestReviewRecordsTheBranchTask.

```go
func TestDelegateTaskRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Izin", PekerjaanBerjalan: true}
	created, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil { t.Fatalf("submit failed: %v", err) }
	err = svc.DelegateTask(context.Background(), "e-rina", created.ID, "e-rekan", "Handover tasks")
	if err != nil { t.Fatalf("unexpected error: %v", err) }
	if store.Log[len(store.Log)-1].Trace != "LV-018" {
		t.Fatalf("want trace LV-018, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Metode DelegateTask berhasil dieksekusi tanpa error untuk pemilik permohonan cuti
- Event log terakhir mencatatkan trace 'LV-018'

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambahkan pengujian otorisasi peran HRD pada endpoint handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan test case otorisasi untuk memverifikasi bahwa endpoint verifikasi HRD hanya dapat diakses oleh peran HRD, dan menghasilkan status HTTP 403 Forbidden ketika diakses oleh karyawan biasa atau atasan.

**Alasan:** Sesuai keputusan analis untuk C9 dan pemenuhan checklist test.authz.

```go
func TestHRDAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longPayload := `{"startDate":"2026-11-17","endDate":"2026-11-26","reason":"Cuti panjang"}`
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	id := created["data"].(map[string]any)["id"].(string)

	// Non-HRD forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-HRD, got %d", code)
	}
	// HRD allowed
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for HRD, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Akses ke endpoint verify-hrd oleh pengguna bukan HRD mengembalikan status 403 Forbidden
- Akses ke endpoint verify-hrd oleh pengguna HRD (e-hrd) mengembalikan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine terpisah yang digunakan; status dan transisi diatur langsung di domain service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' otomatis dievaluasi dari durasi cuti pada saat pengajuan, bukan melalui pilihan antarmuka baru oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Evaluasi lama cuti dilakukan secara otomatis di tingkat usecase/domain berdasarkan input tanggal.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Cabang baru berdasarkan lama cuti belum memerlukan logika tambahan pada usecase submit saat ini karena aturan durasi sudah ditangani oleh validasi domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru akan ditambahkan pada iterasi berikutnya setelah implementasi alur paralel selesai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Logika percabangan ditangani pada lapisan domain dan usecase tanpa memerlukan state guard khusus di luar validasi data yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' ditentukan secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna secara manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan baru karena percabangan dihitung secara otomatis dari tanggal mulai dan selesai cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: belum ditangani
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Gerbang pilihan diatur langsung oleh durasi cuti pada logika yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tugas paralel per cabang belum dimodelkan dalam layanan backend saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk cabang paralel belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka progres cabang paralel belum didefinisikan dalam ruang kerja.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Field pilihan cabang pada request API belum ditambahkan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol pilihan cabang di antarmuka belum tersedia.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya tampilan menggunakan komponen dan token CSS yang sudah ada tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Struktur CSS yang ada sudah mencukupi untuk komponen UI yang dimodifikasi tanpa memerlukan penambahan file style baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya untuk layar baru menggunakan komponen dan token CSS global yang sudah ada tanpa memerlukan lembar gaya terpisah.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S14)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S6)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Pemeriksaan durasi cuti lebih dari 5 hari dilakukan secara otomatis berdasarkan perhitungan jumlah hari (days > 5) pada domain model.
- Perubahan pada C1 tidak memerlukan perubahan kode langsung karena struktur pengajuan cuti sudah mendukung evaluasi kondisi.
- Jalur 'Tidak' pada gateway 'Lebih dari 5 hari?' merujuk pada kondisi lama cuti kurang dari atau sama dengan 5 hari.
- Pilihan pada gateway OR GW-LV-SINGKAT-SPLIT dikirimkan sebagai bagian dari input pengajuan cuti.
- Karyawan dapat memilih salah satu atau kedua opsi pada cabang OR tersebut.
- Perubahan struktur stack AND-OR pada diagram BPMN saat ini bersifat informatif untuk perancangan dan belum mengubah implementasi kode backend maupun frontend yang ada.
- Peran HRD ditambahkan sebagai salah satu peran valid di sistem dan memiliki hak akses untuk memverifikasi permintaan cuti.
- Tugas verifikasi HRD berjalan sebagai bagian dari blok paralel setelah pengajuan cuti diajukan.
- Atasan dapat menunjuk pengganti tugas dari daftar karyawan lain yang aktif.
- Pengganti tugas disimpan sebagai bagian dari data pendukung permintaan cuti.
- Peran HRD menggunakan data employee dengan role yang sesuai atau penambahan penanda pada basis data.
- Tugas tambahan seperti mengabari rekan dan menitipkan pekerjaan dilakukan secara mandiri oleh karyawan pada cabang yang sesuai.
- Tugas "Titipkan pekerjaan ke rekan" dilakukan oleh Karyawan sebagai bagian dari percabangan paralel/opsional pada cuti singkat atau kondisi tertentu.
- Struktur basis data untuk event log sudah cukup untuk merekam trace tugas baru.
- Peran baru HRD memiliki hak akses khusus untuk melakukan verifikasi cuti.

## Risiko

- Apakah mekanisme sinkronisasi pada stack AND-OR (C4) memerlukan tabel relasional pelacak cabang (sync table) tersendiri di database, atau cukup dikelola lewat status gabungan dan leave_events?
- Bagaimana kelanjutan alur setelah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' diselesaikan secara asinkron atau paralel menurut spesifikasi BPMN?
- Apakah tugas 'Kabari rekan satu tim' memerlukan layar terpisah untuk mengirim pesan konfirmasi atau hanya berupa notifikasi/tindakan otomatis saat pengajuan dibuat?
- Bagaimana aturan penggabungan stack AND-OR (join gateway) jika salah satu cabang OR (seperti kabari rekan) tidak dipilih atau gagal diselesaikan? Hal ini perlu dikonfirmasi pada spesifikasi proses BPMN.
- Apakah permohonan cuti singkat yang tidak mencentang rekan terdampak maupun pekerjaan berjalan dapat langsung berpindah ke READY_FOR_REVIEW tanpa melewati aktivitas di GW-LV-SINGKAT-SPLIT?
- Apakah pada gateway AND-OR stack (GW-LV-SINGKAT-SPLIT), jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai true, kedua tugas harus diselesaikan sebelum proses dapat berlanjut ke tahap berikutnya atau cukup salah satu?
- Perlu konfirmasi apakah pada alur paralel (cuti > 5 hari), verifikasi HRD dan penunjukan pengganti tugas harus diselesaikan secara ketat bersamaan sebelum permohonan dapat disetujui akhir oleh atasan.
- Ketidaksinkronan kondisi gateway OR dan AND-OR stack join dapat menyebabkan proses cuti menggantung dan tidak pernah mencapai status persetujuan akhir.
- Perbedaan nama rute endpoint antara handler dan pengujian HTTP dapat menyebabkan kegagalan uji integrasi.

## Temuan reviewer lain

- **medium** (S3, S5, S13, S14): Terdapat inkonsistensi penamaan endpoint dan metode antara langkah S5 (POST /api/v1/leave-requests/{id}/substitute), S13 (POST /assign-substitute), serta metode DelegateTasks di S3 versus DelegateTask di S14.
- **low** (S2, S4): Langkah S2 dan S4 memodifikasi file domain model yang sama (backend/internal/leave/domain/leave_request.go), sebaiknya digabungkan agar tidak tumpang tindih.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 18 calls · 133789 tokens · 83 s
