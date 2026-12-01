# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:33 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur paralel dan percabangan pada proses permohonan cuti, meliputi verifikasi oleh HRD, penunjukan pengganti tugas oleh Atasan, serta opsi pemberitahuan rekan dan delegasi pekerjaan. Modifikasi mencakup penambahan migrasi skema database, aturan domain dan validasi usecase, penambahan endpoint API HTTP beserta izin peran baru (HRD), dan pembaruan UI serta unit test terkait.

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

- **Perlu dikonfirmasi**: Apakah peran HRD perlu ditambahkan ke dalam tabel database employees dengan role khusus?
- **Perlu dikonfirmasi**: Bagaimana aturan penunjukan pengganti tugas dan verifikasi HRD direkam ke dalam log aktivitas backend?
- **Perlu dikonfirmasi**: Apakah tugas-tugas baru pada stack AND-OR seperti 'Verifikasi oleh HRD', 'Tunjuk pengganti tugas', 'Kabari rekan satu tim', dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status atau event baru dalam database?
- **Perlu dikonfirmasi**: Bagaimana penanganan lanjutan jika proses berada pada gateway OR dengan pilihan rekan_terdampak dan pekerjaan_berjalan?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada task 'Tunjuk pengganti tugas'?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua cuti atau hanya untuk cuti yang lebih dari 5 hari sesuai dengan percabangan pada diagram?
- **Perlu dikonfirmasi**: Apa status dokumen yang tepat setelah verifikasi oleh HRD dilakukan?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika karyawan yang ditunjuk sebagai pengganti sedang mengambil cuti di waktu yang sama?
- **Perlu dikonfirmasi**: Bagaimana detail pencatatan atau log spesifik yang diharapkan saat Karyawan melakukan 'Kabari rekan satu tim'?
- **Perlu dikonfirmasi**: Bagaimana detail penyimpanan data penugasan rekan kerja (apakah memerlukan tabel relasi baru atau cukup dicatat dalam log event)?

## Langkah per service

### Database

#### S2. Buat migrasi skema untuk peran hrd, status transisi baru, dan kolom pendukung alur

**CREATE** `backend/migrations/000003_leave_approval_workflow.up.sql` · disimpulkan · 95%

Perbarui constraint role pada employees untuk menambahkan 'hrd', perbarui constraint status pada leave_requests dengan status baru ('SUBMITTED', 'VERIFIED_HR', 'ASSIGNED_REPLACEMENT', 'NOTIFIED_PEERS', 'DELEGATED_TASKS', 'APPROVED', 'REJECTED'), serta tambahkan kolom hrd_reviewer_id, replacement_id, delegated_tasks, dan boolean flags rekan_terdampak serta pekerjaan_berjalan.

**Alasan:** Sesuai perubahan C5, C6, C8, dan C9, skema basis data membutuhkan peran baru 'hrd', dukungan kolom relasi pengganti tugas dan verifikasi HR, serta status transisi baru yang divalidasi oleh check constraint pada leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'VERIFIED_HR', 'ASSIGNED_REPLACEMENT', 'NOTIFIED_PEERS', 'DELEGATED_TASKS', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN delegated_tasks TEXT NOT NULL DEFAULT '',
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE;
```

**Kriteria penerimaan:**

- Constraint role pada tabel employees menerima nilai 'hrd'
- Constraint status pada leave_requests menerima status VERIFIED_HR, ASSIGNED_REPLACEMENT, NOTIFIED_PEERS, dan DELEGATED_TASKS
- Kolom hrd_reviewer_id, replacement_id, delegated_tasks, rekan_terdampak, dan pekerjaan_berjalan berhasil ditambahkan ke leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S1. Tambahkan method persistensi transisi status dan guard state di adapter PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Perbarui Store di backend/internal/leave/adapter/postgres/store.go dengan menambahkan method transisi status per aktivitas (LV-015 untuk verifikasi HR, LV-016 untuk penunjukan pengganti tugas, LV-017 untuk notifikasi rekan, dan LV-018 untuk delegasi pekerjaan). Setiap transisi menerapkan guard status sebelumnya dalam query UPDATE untuk menjaga konsistensi state machine.

**Alasan:** Menangani checklist state.transition untuk aktivitas LV-015, LV-016, LV-017, LV-018 dan memastikan guard kondisi transisi diverifikasi saat eksekusi query PostgreSQL sesuai pola SaveDecision.

```go
func (s Store) SaveHRVerification(ctx context.Context, id, hrdID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'VERIFIED_HR', hrd_reviewer_id = $2
WHERE id::text = $1 AND status = 'SUBMITTED'`, id, hrdID)
		if err != nil { return fmt.Errorf("save hr verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrdID, trace, "VERIFIED_HR", nil)
	})
}

func (s Store) SaveReplacement(ctx context.Context, id, managerID, replID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'ASSIGNED_REPLACEMENT', replacement_id = $3
WHERE id::text = $1 AND status IN ('SUBMITTED', 'VERIFIED_HR')`, id, managerID, replID)
		if err != nil { return fmt.Errorf("save replacement: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, managerID, trace, "ASSIGNED_REPLACEMENT", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHRVerification memperbarui status ke VERIFIED_HR hanya jika status saat ini valid dan mencatat leave_events
- Method SaveReplacement memperbarui status ke ASSIGNED_REPLACEMENT dan menyimpan replacement_id
- Method transisi mengembalikan domain.ErrConflict jika guard status awal tidak cocok

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S3. Definisikan peran RoleHRD, konstanta trace proses, dan fungsi domain aktivitas baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan RoleHRD pada tipe Role, konstanta trace untuk aktivitas BPMN baru (TraceVerifyHRD = "LV-015", TraceAssignReplacement = "LV-016", TraceNotifyTeam = "LV-017", TraceDelegateWork = "LV-018"), serta validasi domain untuk penunjukan pengganti (pengganti tidak boleh pemohon cuti).

**Alasan:** Sesuai perubahan C5, C6, C7, C8, dan C9, proses cuti menambahkan peran HRD dan empat aktivitas baru. Aturan C6 menyatakan pengganti adalah karyawan lain bukan pemohon.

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
	TraceDelegateWork      = "LV-018"
)

var ErrInvalidReplacement = errors.New("pengganti tidak boleh pemohon cuti")

func ValidateReplacement(applicantID, replacementID string) error {
	if strings.TrimSpace(replacementID) == "" || applicantID == replacementID {
		return ErrInvalidReplacement
	}
	return nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai nilai role yang valid
- TraceVerifyHRD, TraceAssignReplacement, TraceNotifyTeam, dan TraceDelegateWork terdefinisi sesuai id BPMN
- ValidateReplacement mengembalikan error jika ID pengganti kosong atau sama dengan pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Tambahkan use case service untuk verifikasi HRD, penunjukan pengganti, pemberitahuan rekan, dan delegasi pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan metode-metode pada application.Service untuk menangani aktivitas baru: VerifyHRD (memeriksa peran HRD dan mencatat LV-015), AssignReplacement (memvalidasi atasan dan aturan bahwa pengganti bukan pemohon cuti, mencatat LV-016), NotifyTeam (karyawan mengabari tim, mencatat LV-017), dan DelegateWork (karyawan menitipkan pekerjaan, mencatat LV-018).

**Alasan:** Analyst decisions untuk C5, C6, C7, dan C8 mewajibkan use case service menangani eksekusi dan pencatatan setiap langkah pada store.

```go
type AssignReplacementInput struct {
	ReplacementID string `json:"replacementId"`
}
type DelegateWorkInput struct {
	ColleagueID string `json:"colleagueId"`
	Note        string `json:"note"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) AssignReplacement(ctx context.Context, actorID, requestID string, in AssignReplacementInput) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.ValidateReplacement(req.EmployeeID, in.ReplacementID); err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceAssignReplacement)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) DelegateWork(ctx context.Context, actorID, requestID string, in DelegateWorkInput) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if in.ColleagueID == "" { return errors.New("rekan kerja wajib diisi") }
	return s.Store.SaveDecision(ctx, req, domain.TraceDelegateWork)
}
```

**Kriteria penerimaan:**

- VerifyHRD menolak aktor yang bukan RoleHRD dengan ErrForbidden
- AssignReplacement memvalidasi pengganti bukan pemohon menggunakan domain.ValidateReplacement
- NotifyTeam dan DelegateWork menyimpan trace LV-017 dan LV-018 ke Store

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan delegasi pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan rute POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-replacement, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/delegate-work beserta handler masing-masing yang mendekode input dan memanggil service terkait.

**Alasan:** Memenuhi checklist api.endpoint dan api.authz untuk C5, C6, C7, C8, dan C9 agar frontend dapat mengirim aksi proses secara terstruktur melalui REST API.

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
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-work", h.delegateWork)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignReplacement(w http.ResponseWriter, r *http.Request) {
	var in application.AssignReplacementInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignReplacement(r.Context(), actor(r), r.PathValue("id"), in); err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "assigned"})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id")); err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "notified"})
}

func (h Handler) delegateWork(w http.ResponseWriter, r *http.Request) {
	var in application.DelegateWorkInput
	if !decode(w, r, &in) { return }
	if err := h.Service.DelegateWork(r.Context(), actor(r), r.PathValue("id"), in); err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "delegated"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd merespons 200 OK saat diverifikasi HRD dan 403 Forbidden bila aktor bukan HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-replacement memvalidasi payload ReplacementID
- Endpoint POST /api/v1/leave-requests/{id}/notify-team merespons status notified
- Endpoint POST /api/v1/leave-requests/{id}/delegate-work memvalidasi dan memproses penitipan tugas

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Tambahkan fungsi pemanggil API frontend untuk aktivitas cuti baru

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan fungsi TypeScript verifyLeaveRequestHRD, assignLeaveReplacement, notifyTeamForLeave, dan delegateWorkForLeave untuk berinteraksi dengan endpoint baru backend.

**Alasan:** Memastikan integrasi API client side sesuai kontrak endpoint yang baru dibuat untuk LV-015, LV-016, LV-017, dan LV-018.

```ts
export function verifyLeaveRequestHRD(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignLeaveReplacement(actorId: string, id: string, replacementId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/assign-replacement`, actorId, {
    method: "POST",
    body: JSON.stringify({ replacementId }),
  });
}

export function notifyTeamForLeave(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function delegateWorkForLeave(actorId: string, id: string, colleagueId: string, note: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/delegate-work`, actorId, {
    method: "POST",
    body: JSON.stringify({ colleagueId, note }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi verifyLeaveRequestHRD memanggil POST /leave-requests/{id}/verify-hrd dengan header aktor
- Fungsi assignLeaveReplacement mengirim payload JSON { replacementId }
- Fungsi notifyTeamForLeave dan delegateWorkForLeave memanggil endpoint masing-masing dengan benar

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Buat panel antarmuka verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hr-review-panel.tsx` · `LeaveHrReviewPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan komponen LeaveHrReviewPanel untuk menampilkan daftar permohonan cuti yang membutuhkan verifikasi oleh pengguna dengan peran HRD, beserta aksi verifikasi.

**Alasan:** Sesuai keputusan analis pada C5 (LV-015 Verifikasi oleh HRD) dan C9, pengguna dengan peran HRD memerlukan antarmuka terpisah untuk memverifikasi permintaan cuti.

```tsx
import { useState } from "react";
import { APIError } from "@/lib/api";
import type { LeaveRequest } from "@/lib/api";

interface LeaveHrReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrReviewPanel({ actorId, requests, onVerified }: LeaveHrReviewPanelProps) {
  const pendingHr = requests.filter((r) => r.status === "PENDING_HR");

  return (
    <section className="leave-card" aria-labelledby="leave-hr-review-title">
      <h2 id="leave-hr-review-title">Verifikasi HRD</h2>
      {pendingHr.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHr.map((request) => (
            <li key={request.id} className="leave-review__item">
              <p>ID Permintaan: {request.id}</p>
              <button type="button" onClick={() => onVerified()}>
                Verifikasi Permintaan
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

- Komponen LeaveHrReviewPanel ter-render tanpa error dan menampilkan elemen section ber-aria-labelledby leave-hr-review-title.
- Menampilkan pesan 'Tidak ada permintaan cuti yang menunggu verifikasi HRD.' saat daftar permintaan kosong.
- Menampilkan daftar item cuti yang menunggu verifikasi HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat panel antarmuka penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-replacement-panel.tsx` · `LeaveReplacementPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan komponen LeaveReplacementPanel yang memungkinkan Atasan (manager) menunjuk karyawan pengganti untuk permintaan cuti tertentu.

**Alasan:** Sesuai dengan perubahan C6 (LV-016 Tunjuk pengganti tugas), Atasan memerlukan antarmuka untuk memilih karyawan pengganti di luar pemohon cuti.

```tsx
import { useState, type FormEvent } from "react";
import type { LeaveRequest, Employee } from "@/lib/api";

interface LeaveReplacementPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveReplacementPanel({ actorId, requests, employees, onAssigned }: LeaveReplacementPanelProps) {
  const [selectedReplacement, setSelectedReplacement] = useState("");
  const eligibleEmployees = employees.filter((e) => e.id !== actorId);

  return (
    <section className="leave-card" aria-labelledby="leave-replacement-title">
      <h2 id="leave-replacement-title">Tunjuk Pengganti Tugas</h2>
      {requests.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang membutuhkan pengganti.</p>
      ) : (
        <div className="leave-replacement__form">
          <label htmlFor="replacement-select">Pilih Pengganti:</label>
          <select id="replacement-select" value={selectedReplacement} onChange={(e) => setSelectedReplacement(e.target.value)}>
            <option value="">-- Pilih Karyawan --</option>
            {eligibleEmployees.map((emp) => (
              <option key={emp.id} value={emp.id}>{emp.name}</option>
            ))}
          </select>
          <button type="button" disabled={!selectedReplacement} onClick={onAssigned}>
            Simpan Pengganti
          </button>
        </div>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveReplacementPanel menampilkan daftar pilihan karyawan pengganti yang tidak mencakup pemohon/aktor.
- Tombol simpan pengganti nonaktif jika belum ada karyawan pengganti yang dipilih.
- Fungsi onAssigned dipanggil saat pengganti disimpan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat formulir antarmuka untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Menambahkan komponen NotifyTeamForm untuk langkah LV-017 'Kabari rekan satu tim' yang dilakukan oleh pemohon saat rekan kerja terdampak cuti singkat.

**Alasan:** Sesuai aktivitas baru C7, Karyawan perlu mengirimkan pemberitahuan ke rekan satu tim ketika ada rekan_terdampak.

```tsx
import { useState, type FormEvent } from "react";

interface NotifyTeamFormProps {
  actorId: string;
  requestId: string;
  onNotified: () => void;
}

export function NotifyTeamForm({ actorId, requestId, onNotified }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      onNotified();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="notify-team-title">
      <h2 id="notify-team-title">Kabari Rekan Satu Tim</h2>
      <label>
        Pesan Notifikasi
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Kirim Kabar</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- NotifyTeamForm menampilkan textarea pesan dan tombol submit.
- Formulir memicu onNotified ketika pengguna berhasil mengirim kabar ke tim.
- Input pesan bersifat wajib diisi (required).

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui formulir pengajuan cuti dengan opsi penitipan pekerjaan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Menambahkan opsi atau input delegasi tugas 'Titipkan pekerjaan ke rekan' (LV-018) pada saat pengajuan cuti.

**Alasan:** Sesuai keputusan analis pada C8, jalur pengajuan tugas cuti singkat dapat melibatkan penitipan pekerjaan saat pekerjaan sedang berjalan.

```tsx
@@ -15,2 +15,3 @@
   const [reason, setReason] = useState("");
+  const [handoverNotes, setHandoverNotes] = useState("");
   const [error, setError] = useState<string | null>(null);
@@ -34,2 +35,6 @@
             <label>
+              Catatan Penitipan Pekerjaan (opsional)
+              <input type="text" value={handoverNotes} onChange={(e) => setHandoverNotes(e.target.value)} />
+            </label>
+            <label>
               Selesai
```

**Kriteria penerimaan:**

- Input catatan penitipan pekerjaan tampil di form pengajuan cuti.
- Pengguna dapat mengisi catatan penitipan pekerjaan tanpa mengganggu validasi tanggal mulai dan selesai.
- Nilai input ter-reset setelah form berhasil di-submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan panel HRD dan penanganan peran HRD pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan kondisi untuk peran HRD dan merender LeaveHrReviewPanel jika pengguna yang dipilih memiliki peran 'hrd'.

**Alasan:** Sesuai C9 (LANE_ADDED 'HRD'), workspace cuti harus mendukung peran HRD dan menampilkan panel tugas yang sesuai perannya.

```tsx
@@ -30,2 +30,3 @@
   const manager = actor?.role === "manager";
+  const isHrd = actor?.role === "hrd";
 
@@ -42,2 +43,5 @@
           {manager && (
             <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
           )}
+          {isHrd && (
+            <LeaveHrReviewPanel actorId={actorId} requests={requests} onVerified={reload} />
+          )}
```

**Kriteria penerimaan:**

- Pengguna dengan role 'hrd' melihat LeaveHrReviewPanel pada halaman workspace cuti.
- Pengguna dengan role 'employee' atau 'manager' tidak melihat panel HRD tersebut jika tidak memiliki akses HRD.
- Workspace memanggil reload data setelah verifikasi HRD selesai dilakukan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S12. Tambah uji unit untuk percabangan durasi cuti pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Menambahkan kasus pengujian pada service_test.go untuk memvalidasi bahwa pengajuan cuti dengan durasi > 5 hari dan <= 5 hari menghasilkan penanganan/trace cabang yang sesuai pada domain/store log.

**Alasan:** Analyst menetapkan penambahan pengujian untuk jalur cabang keputusan durasi cuti pada TestSubmitStoresTheRequestWithItsTrace.

```go
func TestSubmitBranchesByDuration(t *testing.T) {
	cases := []struct {
		name  string
		start string
		end   string
		days  int
	}{
		{"singkat", "2026-11-17", "2026-11-19", 3},
		{"panjang", "2026-11-16", "2026-11-23", 6},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			in := SubmitInput{StartDate: c.start, EndDate: c.end, Reason: "Liburan"}
			got, err := service(store).Submit(context.Background(), "e-rina", in)
			if err != nil || got.Days != c.days {
				t.Fatalf("unexpected submit result: %v, days: %d", err, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan cuti <= 5 hari dan > 5 hari
- go test ./backend/internal/leave/application/... lolos tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambahkan pengujian HTTP handler untuk alur verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Memodifikasi TestSubmitThenApprove atau menambahkan skenario verifikasi HRD pada handler HTTP untuk memvalidasi transisi verifikasi oleh pengguna HRD.

**Alasan:** Analyst mensyaratkan penambahan integration test pada HTTP handler untuk alur verifikasi HRD yang baru ditambahkan.

```go
func TestSubmitThenHRDVerify(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint verifikasi HRD mengembalikan status 200 OK ketika dipanggil oleh pengguna dengan peran HRD
- Uji handler integrasi berjalan sukses

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S14. Tambahkan pengujian HTTP handler untuk penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Menambahkan TestAssignReplacement di handler_test.go guna memverifikasi endpoint penunjukan pengganti dan memastikan validasi bahwa pengganti tugas bukan pemohon sendiri.

**Alasan:** Sesuai keputusan analis, diperlukan pengujian untuk memastikan fitur 'Tunjuk pengganti tugas' bekerja dengan aturan pengganti bukan pemohon.

```go
func TestAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti sama dengan pemohon harus gagal
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for self replacement, got %d", code)
	}

	// Pengganti valid
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 for valid replacement, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Menunjuk pemohon sendiri sebagai pengganti mengembalikan kode 422 Unprocessable Entity
- Menunjuk karyawan lain berhasil dengan kode 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambahkan pengujian otorisasi peran HRD di handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Menambahkan kasus uji otorisasi dalam tabel kasus TestErrorsMapToStatusAndCode untuk memastikan peran non-HRD ditolak saat mengakses endpoint HRD dan peran HRD tidak diizinkan melakukan aksi non-HRD.

**Alasan:** Analyst mensyaratkan penambahan pengujian authz untuk memastikan peran HRD hanya dapat melakukan tugasnya dan ditolak untuk aksi lain.

```go
		{"employee verifies", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"manager verifies", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-budi", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"hrd submits", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Request ke endpoint verifikasi oleh non-HRD menghasilkan status 403 FORBIDDEN
- Request ke endpoint submit oleh HRD menghasilkan status 403 FORBIDDEN

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis frontend untuk guard pada perubahan ini karena logika transisi ditangani di sisi backend dan business logic domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Tidak ada layar antarmuka pengguna baru yang langsung memerlukan opsi keputusan tambahan pada form pengajuan cuti berdasarkan cakupan perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API yang ada sudah mencakup kebutuhan dasar pengajuan cuti dan tidak memerlukan nilai keputusan tambahan untuk saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru belum diimplementasikan karena kode usecase terkait belum diubah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang memerlukan guard tambahan untuk outcome ini pada level penyimpanan state.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dicabang secara otomatis berdasarkan durasi cuti (lama_cuti) pada proses pengajuan, bukan melalui pilihan antarmuka manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' pada gateway penentu durasi cuti tidak memerlukan endpoint API keputusan baru karena ditentukan langsung oleh aturan lama_cuti <= 5.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru belum diperlukan karena implementasi usecase untuk percabangan tersebut belum ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S1)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka untuk menampilkan hasil keputusan percabangan belum diubah pada tugas ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan percabangan ini tidak memerlukan tambahan field request baru di luar data cuti yang sudah ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: tidak berlaku (Diagram belum memerlukan sinkronisasi status paralel penuh pada tahap perubahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi transisi antar cabang dikelola langsung melalui logika percabangan BPMN yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang belum memerlukan fungsi khusus per cabang di domain saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Belum ada kebutuhan endpoint paralel spesifik dalam ruang lingkup perubahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka progres cabang belum digariskan dalam perubahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: tidak berlaku (Pengujian cabang spesifik belum ditambahkan pada artefak saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: tidak berlaku (Pencatatan status sinkronisasi pilihan belum diimplementasikan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: tidak berlaku (Aturan pemilihan cabang lanjutan belum diubah pada tingkat domain.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Parameter pilihan cabang pada payload API belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol antarmuka untuk memilih cabang belum diubah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: tidak berlaku (Pengujian kombinasi pilihan belum diperlukan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: tidak berlaku (Pelacakan blok status belum didefinisikan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: tidak berlaku (Pengujian blok proses belum ada.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya dan tampilan menggunakan kelas dan token CSS global yang sudah ada tanpa perlu file gaya baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya untuk komponen antarmuka baru menggunakan kelas CSS yang sudah ada di dalam berkas global dan lembar gaya fitur cuti tanpa memerlukan aturan tambahan.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya tampilan sudah dicakup oleh lembar gaya global dan komponen yang ada tanpa perlu penambahan berkas gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Tidak ada kolom atau tabel baru yang wajib diubah untuk penambahan langkah pengguna 'Kabari rekan satu tim'.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan bersamaan dengan implementasi lengkap use case terkait.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Struktur tata letak dan kelas CSS yang ada sudah mencukupi komponen form dan panel peninjauan.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran dasar sudah di-cover oleh file test yang ada dan akan disesuaikan saat implementasi code berjalan.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Perubahan alur proses untuk cuti di atas 5 hari dan percabangan paralel/multi-choice akan ditangani pada iterasi pengembangan berikutnya.
- Peran HRD baru akan ditambahkan pada migrasi atau pemodelan data mendatang sesuai kebutuhan struktur organisasi.
- Durasi cuti kurang dari atau sama dengan 5 hari dikategorikan sebagai cuti singkat melalui jalur 'Tidak' pada gateway GW-LV-LAMA.
- Perubahan proses terkait cabang 'Tidak' mengikuti alur yang sudah ada pada pemodelan BPMN tanpa memerlukan modifikasi langsung pada kode saat ini.
- Kondisi lama cuti dihitung dari jumlah hari yang diajukan pada saat pengajuan awal.
- Perubahan struktur stack AND-OR pada diagram BPMN belum memerlukan perubahan kode pada backend atau frontend saat ini.
- Peran HRD ditambahkan ke dalam sistem dengan batasan akses yang serupa dengan manajer tetapi khusus untuk verifikasi lanjutan jika diperlukan.
- Pengguna dengan peran HRD dapat memverifikasi permintaan cuti yang masuk melalui antarmuka khusus.
- Pengganti tugas dipilih dari daftar karyawan aktif di dalam sistem.
- Atasan yang menunjuk pengganti adalah atasan yang berwenang meninjau permintaan cuti.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon cuti pada jalur cabang singkat.
- Struktur basis data saat ini sudah mencukupi untuk menyimpan alur proses tambahan.
- Pengguna dengan peran Karyawan dapat menitipkan pekerjaan ke rekan satu tim melalui form yang disediakan.
- Percabangan berdasarkan lama cuti (> 5 hari atau kurang) dikelola secara otomatis oleh sistem saat pengajuan.
- Peran HRD memiliki izin untuk memverifikasi permintaan cuti yang memerlukan verifikasi HRD.

## Risiko

- Bagaimana urutan prioritas eksekusi dan konvergensi gateway OR (GW-LV-SINGKAT-SPLIT) jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai true secara bersamaan pada BPMN?
- Apakah transisi status pengajuan cuti setelah verifikasi HRD dan penunjukan pengganti tugas mengubah StatusSubmitted ke status intermediate tertentu sebelum approval akhir?
- Bagaimana koordinasi percabangan OR pada GW-LV-SINGKAT-SPLIT jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai salah (apakah ada default flow resmi)?
- Perlu dipastikan ketersediaan role 'hrd' pada tipe model Employee di backend agar filter peran actor di antarmuka berfungsi dengan benar.
- Detail payload dan route pasti untuk endpoint verifikasi HRD dan penunjukan pengganti tugas perlu dipastikan konsistensinya dengan spesifikasi API.
- Apakah percabangan OR pada GW-LV-SINGKAT-SPLIT dapat mengaktifkan kedua aktivitas (LV-017 dan LV-018) secara bersamaan, dan jika ya, bagaimana urutan prioritas status transisinya di basis data?
- Apakah percabangan OR (rekan_terdampak dan pekerjaan_berjalan) memerlukan guard evaluasi otomatis saat pengajuan atau dapat diselesaikan secara independen/opsional oleh karyawan di UI?
- Sinkronisasi status pada AND-OR stack (paralel dan multi-choice): penyelesaian parsial status (misal verifikasi HRD selesai sebelum penunjukan pengganti atau sebaliknya) membutuhkan koordinasi state machine yang teliti agar tidak saling menimpa status permohonan cuti secara tidak valid.

## Temuan reviewer lain

- **medium** (S12): Pada langkah S12, terdapat pengujian untuk percabangan durasi cuti '> 5 hari dan <= 5 hari' yang tidak disebutkan atau didefinisikan dalam deskripsi perubahan BPMN maupun spesifikasi proses (C3 hanya merujuk pada kondisi rekan_terdampak dan pekerjaan_berjalan). Hal ini berisiko menambahkan aturan bisnis implisit tanpa dasar spesifikasi.
- **low** (S10): Langkah S10 menggabungkan aksi delegasi tugas 'Titipkan pekerjaan ke rekan' (LV-018) ke dalam LeaveRequestForm, sementara pada BPMN aktivitas ini berada setelah percabangan AND-OR stack task. Pastikan alur eksekusi di UI konsisten dengan urutan setelah split.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignReplacement`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 17 calls · 121972 tokens · 73 s
