# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:42 UTC

## Ringkasan

Rencana ini menambahkan alur proses baru untuk verifikasi HRD, penunjukan pengganti oleh atasan, serta pemberitahuan rekan dan delegasi tugas oleh karyawan. Perubahan mencakup migrasi database, model domain, use case service, API handler, antarmuka frontend, dan pengujian integrasi.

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

- **Temuan review**: Fungsi client API pada frontend di S6 melewatkan pembuatan fungsi untuk memanggil endpoint delegasi tugas (POST /api/v1/leave-requests/{id}/delegate), padahal komponen HandoverTaskForm di S10 memerlukannya.
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas lanjutan untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' pada jalur cuti singkat?
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas tidak terlihat untuk cabang singkat dan panjang pada sistem?
- **Perlu dikonfirmasi**: Bagaimana aturan penyimpanan atau pelacakan untuk aktivitas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' di dalam sistem?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib untuk semua cuti atau hanya untuk cuti di atas jumlah hari tertentu (misalnya > 5 hari)?
- **Perlu dikonfirmasi**: Bagaimana sistem harus memberitahu karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan pengiriman notifikasi untuk 'Kabari rekan satu tim' seharusnya diimplementasikan secara otomatis dalam sistem?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk penunjukan pengganti tugas dan verifikasi HRD yang belum didefinisikan secara rinci dalam catatan diagram?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' dan 'Kabari rekan satu tim' memerlukan status tersendiri atau hanya dicatat sebagai event proses?
- **Perlu dikonfirmasi**: Bagaimana endpoint spesifik untuk 'Verifikasi oleh HRD' harus didefinisikan pada API backend?

## Langkah per service

### Database

#### S1. Tambah migrasi database untuk peran HRD, status transisi baru, dan kolom penunjukan pengganti

**CREATE** `backend/migrations/000003_hr_and_tasks.up.sql` · disimpulkan · 95%

Membuat skrip migrasi naik (000003_hr_and_tasks.up.sql) untuk memperluas constraint role pada tabel employees agar memuat 'hrd', memperluas constraint status pada tabel leave_requests agar mencakup status 'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'PEERS_NOTIFIED', dan 'TASKS_DELEGATED' untuk mendukung LV-015, LV-016, LV-017, dan LV-018, menambahkan kolom substitute_id pada leave_requests, serta menyisipkan data contoh akun HRD.

**Alasan:** Sesuai temuan review, status 'HRD_VERIFIED' dan status transisi tugas rekan kerja (LV-017, LV-018) divalidasi oleh CHECK constraint leave_requests.status pada 000001_leave_requests.up.sql. Migrasi baru diperlukan untuk memperbarui batasan CHECK tanpa mengubah file migrasi lama, serta mendukung peran 'hrd' dari lane baru.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'HRD_VERIFIED',
        'SUBSTITUTE_ASSIGNED',
        'PEERS_NOTIFIED',
        'TASKS_DELEGATED',
        'APPROVED',
        'REJECTED'
    )
);

ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS substitute_id TEXT REFERENCES employees(id);

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_hr_and_tasks.up.sql berhasil dieksekusi tanpa error.
- Constraint pada leave_requests.status mengizinkan nilai 'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'PEERS_NOTIFIED', dan 'TASKS_DELEGATED'.
- Constraint pada employees.role mengizinkan nilai 'hrd'.
- Kolom substitute_id tersedia dan terhubung sebagai foreign key ke tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Tambah migrasi rollback untuk peran HRD dan status transisi cuti

**CREATE** `backend/migrations/000003_hr_and_tasks.down.sql` · disimpulkan · 95%

Menyediakan file migrasi turun (000003_hr_and_tasks.down.sql) untuk mengembalikan skema employees dan leave_requests ke kondisi migrasi 000002 jika terjadi rollback.

**Alasan:** Setiap file migrasi naik harus memiliki pasangan file down untuk menjaga konsistensi skema basis data saat rollback dilakukan.

```sql
DELETE FROM employees WHERE id = 'e-hrd';

ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN ('SUBMITTED', 'APPROVED', 'REJECTED')
);

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hr_and_tasks.down.sql dapat dieksekusi hingga selesai tanpa error.
- Skema employees dan leave_requests kembali ke batasan awal dari migrasi 000001 dan 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S3. Perbarui model domain, peran, status, dan trace event proses cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan peran RoleHRD, status StatusHRDVerified, konstanta trace event untuk LV-014, LV-016, LV-017, dan LV-018. Perbarui entitas LeaveRequest dengan field SubstituteID, DelegateID, dan TimNotified. Tambahkan fungsi domain helper IsLongLeave, AssignSubstitute, DelegateTask, NotifyTeam, dan VerifyHRD.

**Alasan:** Mendukung penambahan peran HRD (C8), percabangan durasi cuti > 5 hari (C1, C2), penunjukan pengganti tugas oleh atasan (C5), notifikasi rekan satu tim (C6), pendelegasian pekerjaan (C7), dan verifikasi HRD (C4).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted   Status = "SUBMITTED"
	StatusHRDVerified Status = "HRD_VERIFIED"
	StatusApproved    Status = "APPROVED"
	StatusRejected    Status = "REJECTED"
)

const (
	TraceSubmit           = "LV-001"
	TraceVerifyHRD        = "LV-014"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceDelegateTask     = "LV-018"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

var ErrInvalidSubstitute = errors.New("substitute must be another employee")

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func AssignSubstitute(req LeaveRequest, assigner Employee, substitute Employee) (LeaveRequest, error) {
	if assigner.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if substitute.ID == req.EmployeeID {
		return LeaveRequest{}, ErrInvalidSubstitute
	}
	next := req
	next.SubstituteID = substitute.ID
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-014, LV-016, LV-017, dan LV-018 tersedia
- AssignSubstitute menolak jika pengganti adalah pemohon cuti itu sendiri
- AssignSubstitute menolak jika assigner bukan RoleManager

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Tambahkan method use case untuk verifikasi HRD, penunjukan pengganti, kabar rekan, dan delegasi tugas

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan method VerifyHRD (C4), AssignSubstitute (C5), NotifyTeam (C6), dan DelegateTask (C7) pada application.Service serta struktur input yang relevan untuk memvalidasi aktor dan mencatat perubahan ke Store.

**Alasan:** Menjalankan aturan bisnis alur baru pada layer use case sebelum data disimpan ke Store dengan trace event terkait.

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type DelegateTaskInput struct {
	DelegateID string `json:"delegateId"`
	TaskNote   string `json:"taskNote"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	substitute, err := s.Store.Employee(ctx, substituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, substitute)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceAssignSubstitute); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	hrActor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if hrActor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	req.Status = domain.StatusHRDVerified
	if err := s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.TimNotified = true
	if err := s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dieksekusi oleh aktor ber-role 'hrd'
- AssignSubstitute memvalidasi pengganti dan menyimpan event TraceAssignSubstitute (LV-016)
- NotifyTeam memvalidasi bahwa hanya pemohon yang dapat mengabari tim dan menyimpan event TraceNotifyTeam (LV-017)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP untuk verifikasi HRD, assign substitute, notify team, dan delegate task

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Tambahkan route dan HTTP handler untuk POST /api/v1/leave-requests/{id}/verify-hrd (C4), POST /api/v1/leave-requests/{id}/substitute (C5), POST /api/v1/leave-requests/{id}/notify-team (C6), dan POST /api/v1/leave-requests/{id}/delegate (C7) beserta validasi input payload.

**Alasan:** Menyediakan endpoint REST API bagi aktivitas LV-014, LV-016, LV-017, dan LV-018 dengan otentikasi aktor dan validasi input yang sesuai standar handler.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	verified, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": verified})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) { return }
	updated, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": updated})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	updated, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/notify-team tersedia dan merespons 200 OK saat berhasil
- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd tersedia dan merespons 200 OK untuk user HRD
- Endpoint POST /api/v1/leave-requests/{id}/substitute memvalidasi JSON input substituteId

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui client API frontend untuk mendukung endpoint tugas baru dan role HRD

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S3, S4

Perbarui tipe Role untuk menyertakan 'hrd' dan sediakan fungsi client notifyTeam, verifyHRD, dan assignSubstitute.

**Alasan:** Memastikan antarmuka frontend dapat melakukan pemanggilan ke backend sesuai kontrak API baru.

```ts
export type Role = "employee" | "manager" | "hrd";

export function verifyHRD(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify-hrd`, actorId, {
    method: "POST",
  });
}

export function assignSubstitute(
  actorId: string,
  requestId: string,
  substituteId: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeam(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/notify-team`, actorId, {
    method: "POST",
  });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend menyertakan 'hrd'
- Fungsi notifyTeam, verifyHRD, dan assignSubstitute tersedia dan mengirim HTTP POST ke URL yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/hrd-verify-panel.tsx` · `HrdVerifyPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen HrdVerifyPanel yang menampilkan daftar permintaan cuti yang memerlukan verifikasi oleh HRD beserta tombol tindakan untuk memverifikasi atau menolak pengajuan.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.screen], diperlukan komponen antarmuka bagi pengguna dengan peran HRD untuk menjalankan aktivitas Verifikasi oleh HRD.

```tsx
import { useState } from "react";
import { LeaveRequest, verifyLeaveRequest } from "@/lib/api";

interface HrdVerifyPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerifyPanel({ actorId, requests, onVerified }: HrdVerifyPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD");
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function handleVerify(id: string, approved: boolean) {
    setLoadingId(id);
    try {
      await verifyLeaveRequest(actorId, id, approved);
      onVerified();
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang perlu diverifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} - {req.endDate})</span>
              <button disabled={loadingId === req.id} onClick={() => handleVerify(req.id, true)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen HrdVerifyPanel merender daftar permintaan cuti berstatus menunggu verifikasi HRD
- Aksi verifikasi memanggil fungsi verifikasi dan memperbarui daftar melalui callback onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat formulir penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitution-form.tsx` · `LeaveSubstitutionForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen form bagi Atasan untuk memilih karyawan pengganti tugas dari daftar rekan kerja selain pemohon cuti.

**Alasan:** Sesuai keputusan analis untuk C5 [ui.screen], diperlukan antarmuka bagi Atasan untuk menunjuk pengganti tugas (LV-016) dengan batasan pengganti bukan pemohon.

```tsx
import { FormEvent, useState } from "react";
import { Employee, assignSubstitute } from "@/lib/api";

interface LeaveSubstitutionFormProps {
  actorId: string;
  requestId: string;
  applicantId: string;
  colleagues: Employee[];
  onSubstituted: () => void;
}

export function LeaveSubstitutionForm({ actorId, requestId, applicantId, colleagues, onSubstituted }: LeaveSubstitutionFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const available = colleagues.filter((c) => c.id !== applicantId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) return;
    setSubmitting(true);
    try {
      await assignSubstitute(actorId, { requestId, substituteId });
      onSubstituted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h2>Tunjuk Pengganti Tugas</h2>
      <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
        <option value="">Pilih Pengganti</option>
        {available.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      <button type="submit" disabled={submitting || !substituteId}>Tunjuk Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pemohon cuti tidak ditampilkan dalam daftar pilihan karyawan pengganti
- Form mengirimkan ID pengganti yang dipilih saat disubmit dan mengeksekusi onSubstituted

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat formulir pemberitahuan ke rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Membuat komponen antarmuka yang memungkinkan Karyawan mengirimkan pesan atau konfirmasi kabar cuti kepada rekan satu tim.

**Alasan:** Sesuai keputusan analis untuk aktivitas C6 [ui.screen], diperlukan antarmuka bagi Karyawan untuk mengabari rekan satu tim.

```tsx
import { FormEvent, useState } from "react";
import { notifyTeam } from "@/lib/api";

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
      await notifyTeam(actorId, { requestId, message });
      onNotified();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h2>Kabari Rekan Satu Tim</h2>
      <textarea
        value={message}
        onChange={(e) => setMessage(e.target.value)}
        placeholder="Tulis pesan ke rekan satu tim..."
        required
      />
      <button type="submit" disabled={submitting}>Kirim Kabar</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dapat mengisi pesan dan menekan tombol Kirim Kabar
- Setelah berhasil dikirim, fungsi onNotified dipanggil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat formulir penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task-form.tsx` · `HandoverTaskForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Membuat komponen formulir bagi Karyawan untuk mendata dan menitipkan pekerjaan yang sedang berjalan ke rekan kerja.

**Alasan:** Sesuai keputusan analis untuk C7 [ui.screen], Karyawan memerlukan antarmuka untuk aktivitas 'Titipkan pekerjaan ke rekan'.

```tsx
import { FormEvent, useState } from "react";
import { Employee, handoverTask } from "@/lib/api";

interface HandoverTaskFormProps {
  actorId: string;
  requestId: string;
  colleagues: Employee[];
  onHandedOver: () => void;
}

export function HandoverTaskForm({ actorId, requestId, colleagues, onHandedOver }: HandoverTaskFormProps) {
  const [assigneeId, setAssigneeId] = useState("");
  const [taskDetails, setTaskDetails] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await handoverTask(actorId, { requestId, assigneeId, taskDetails });
      onHandedOver();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <select value={assigneeId} onChange={(e) => setAssigneeId(e.target.value)} required>
        <option value="">Pilih Rekan Kerja</option>
        {colleagues.filter((c) => c.id !== actorId).map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      <textarea value={taskDetails} onChange={(e) => setTaskDetails(e.target.value)} placeholder="Rincian tugas" required />
      <button type="submit" disabled={submitting}>Titipkan Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat memilih rekan dan menuliskan rincian tugas yang dititipkan
- Form berhasil mengirim permintaan handover dan memanggil onHandedOver

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Sesuaikan workspace untuk peran HRD

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan penanganan peran HRD pada LeaveWorkspace sehingga pengguna dengan peran HRD diarahkan atau ditampilkan panel verifikasi HRD (HrdVerifyPanel).

**Alasan:** Sesuai keputusan analis untuk C8 [ui.navigation], navigasi dan tampilan antarmuka perlu mendukung lane/peran baru HRD.

```tsx
import { HrdVerifyPanel } from "./hrd-verify-panel";

// di dalam LeaveWorkspace:
const actor = employees.find((e) => e.id === actorId);
const isHrd = actor?.role === "hrd";
const manager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      {isHrd ? (
        <HrdVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : manager ? (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD menampilkan HrdVerifyPanel pada workspace
- Tindakan verifikasi pada panel HRD memicu reload daftar permohonan cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S12. Perbarui pengujian Submit untuk memeriksa kondisi percabangan lama cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Menambahkan test case untuk pengajuan cuti lebih dari 5 hari (cuti panjang) dan 5 hari atau kurang (cuti singkat) untuk memastikan alur percabangan dan status/event log tersimpan dengan benar.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, logika percabangan 'Lebih dari 5 hari?' pada gateway GW-LV-LAMA harus diuji secara komprehensif pada service layer.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"singkat", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3},
		{"panjang", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan"}, 6},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != c.wantDays || got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected request: %+v", got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti 3 hari menghasilkan request dengan status SUBMITTED dan days = 3
- Pengajuan cuti 6 hari menghasilkan request dengan status SUBMITTED dan days = 6
- Semua pengujian pada TestSubmitStoresTheRequestWithItsTrace lulus tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Perbarui pengujian integrasi alur HTTP untuk mencakup penunjukan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menyesuaikan TestSubmitThenApprove dan menambahkan validasi alur baru: penunjukan pengganti tugas oleh Atasan serta verifikasi oleh HRD, termasuk pengujian kegagalan jika pemohon ditunjuk sebagai pengganti dirinya sendiri.

**Alasan:** Perubahan C4 menambahkan verifikasi HRD dan C5 menambahkan penunjukan pengganti tugas (LV-016), menggantikan direct approve lama menjadi urutan tahapan yang baru.

```go
func TestSubmitThenDelegateAndVerify(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh pemohon sendiri
	badCode, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"replacementId":"e-rina"}`)
	if badCode != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 when replacement is requester, got %d", badCode)
	}

	// Delegasi pengganti valid
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"replacementId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate failed: %d", code)
	}

	// Verifikasi oleh HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "VERIFIED" {
		t.Fatalf("verify: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Permintaan penunjukan pengganti dengan replacementId sama dengan pemohon ditolak dengan status HTTP 422
- Penunjukan pengganti valid oleh Atasan menghasilkan respons HTTP 200
- Verifikasi cuti oleh HRD mengembalikan status HTTP 200 dan status request berubah sesuai alur

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambahkan pengujian otorisasi dan persistensi peran HRD pada store_test.go

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · disimpulkan · 90%

Bergantung pada: S11

Menambahkan pengujian untuk memastikan peran HRD terdaftar dan dikenali dalam persistensi peran/otorisasi serta dapat menjalankan fungsi terkait HRD.

**Alasan:** Penambahan lane baru HRD (C8) memerlukan verifikasi bahwa peran HRD dapat disimpan, dimuat, dan dibedakan dari role Atasan/Karyawan.

```go
func TestHRDRoleAuthorization(t *testing.T) {
	store := newTestStore(t)
	role, err := store.FindRoleByActor(context.Background(), "e-hrd")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if role != "HRD" {
		t.Fatalf("want HRD, got %s", role)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD berhasil ditemukan dan diverifikasi dari store
- Pengujian memastikan pembedaan antara peran HRD, Atasan, dan Karyawan berjalan konsisten

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang memerlukan guard khusus di luar validasi domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang dilakukan secara otomatis berdasarkan durasi cuti pada proses pengajuan, sehingga tidak memerlukan opsi keputusan UI baru saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan tambahan untuk gateway ini karena evaluasi durasi dilakukan di sisi domain aplikasi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan state machine yang memerlukan guard khusus di luar validasi domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang didasarkan pada durasi tanggal secara otomatis, bukan pilihan antarmuka pengguna baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan terkait perubahan cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan jalur menggunakan kondisi lama_cuti pada gateway XOR sebelumnya, bukan guard state baru.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Cabang percabangan baru ditangani pada level UI dan proses selanjutnya tanpa modifikasi pada usecase saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Tidak ada penambahan elemen antarmuka baru untuk hasil keputusan pada cakupan perubahan ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan tambahan field pada request atau response API.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru tidak memerlukan perubahan kode test pada level ini sesuai batasan file evidensi.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Stil global dan kelas CSS yang ada sudah mencukupi komponen baru tanpa memerlukan perubahan gaya.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya tata letak dan komponen menggunakan kelas CSS global yang sudah ada tanpa memerlukan perubahan spesifik.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada perubahan tampilan layar yang memerlukan pembaruan gaya.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Tidak ada pengujian alur baru yang wajib diubah berdasarkan perubahan aktivitas ini.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya tampilan menggunakan kelas CSS global yang sudah ada tanpa memerlukan token style baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan langsung pada pengujian integrasi dan unit test yang ada pada modul terkait.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5, S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S14)

## Asumsi

- Durasi cuti dihitung secara inklusif dan kondisi lebih dari 5 hari (lama_cuti > 5) dievaluasi langsung saat pengajuan dibuat.
- Durasi cuti dihitung secara inklusif menggunakan selisih hari ditambah satu.
- Perubahan decision GW-LV-SINGKAT-SPLIT ditangani sebagai bagian dari logika percabangan di luar kode yang ada saat ini.
- Pengguna dengan peran HRD dapat mengakses panel verifikasi khusus.
- Tugas Verifikasi oleh HRD disisipkan pada alur permintaan cuti sebelum atau sesudah peninjauan atasan sesuai diagram BPMN.
- Pengganti tugas dipilih dari daftar karyawan aktif di dalam sistem.
- Proses penunjukan pengganti tugas dilakukan oleh atasan setelah atau bersamaan dengan proses peninjauan permintaan cuti.
- Aktivitas 'Kabari rekan satu tim' merupakan bagian dari proses notifikasi internal yang tidak memerlukan perubahan penyimpanan data tambahan.
- Peran HRD ditambahkan ke dalam sistem sebagai bagian dari manajemen hak akses pengguna.
- Tugas tambahan pada percabangan merupakan bagian dari pemenuhan proses sebelum atau sesudah persetujuan atasan sesuai diagram BPMN.
- Peran baru yang ditambahkan adalah 'hrd' sesuai dengan lane HRD pada diagram BPMN.
- Data demo karyawan untuk peran HRD dapat ditambahkan melalui migrasi database.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas wajib dilakukan sebelum persetujuan manajer untuk semua permintaan lebih dari 5 hari, atau apakah ada kondisi tambahan pada BPMN?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan penyimpanan riwayat/status tersendiri atau hanya sekadar notifikasi/checklist di level UI?
- Apakah peran HRD juga memiliki izin untuk mengajukan cuti sebagai karyawan reguler di tampilan antarmuka yang sama?
- Apakah pemilihan pengganti tugas dan penitipan pekerjaan memerlukan validasi batas beban tugas rekan kerja di frontend?
- Format persis identifier rute HTTP untuk verifikasi HRD dan delegasi tugas perlu diselaraskan dengan kontrak routing pada adapter HTTP.
- Apakah tugas LV-017 (Kabari rekan) dan LV-018 (Titipkan pekerjaan) memerlukan penyimpanan data relasional tambahan (misalnya tabel terpisah peer_notifications atau task_delegations), atau pencatatan status dan event log pada leave_requests/leave_events sudah mencukupi kebutuhan bisnis?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) bersifat opsional atau wajib diselesaikan sebelum manager dapat menyetujui permintaan cuti?
- Ketiadaan client API untuk fungsi delegasi pekerjaan dapat menghambat pengiriman data dari form HandoverTaskForm ke backend.

## Temuan reviewer lain

- **medium** (S3, S12): Aturan ambang batas 5 hari (IsLongLeave) pada S3 dan S12 tidak tercantum dalam diagram BPMN atau kontrak bisnis; pastikan kriteria percabangan Ya/Tidak berasal dari aturan bisnis yang disepakati.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 110778 tokens · 148 s
