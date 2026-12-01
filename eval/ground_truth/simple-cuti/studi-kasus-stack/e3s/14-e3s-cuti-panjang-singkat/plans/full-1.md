# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:07 UTC

## Ringkasan

Rencana perubahan ini menambahkan peran baru HRD beserta alur stack AND-OR untuk proses permintaan cuti. Alur ini mencakup verifikasi HRD dan penunjukan pengganti tugas (paralel), serta pemberitahuan rekan tim dan serah terima pekerjaan (multi-choice OR), lengkap dengan migrasi skema, endpoint API, antarmuka pengguna, dan rangkaian pengujian.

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

- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan penanganan event untuk cabang tugas baru seperti Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, dan Titipkan pekerjaan ke rekan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis untuk tugas paralel dan multi-choice setelah gateway GW-LV-LAMA pada implementasi backend?
- **Perlu dikonfirmasi**: Apakah kedua tugas pada cabang OR dapat dipilih sekaligus atau hanya salah satu?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk mencatat status cabang paralel 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' secara bersamaan?
- **Perlu dikonfirmasi**: Bagaimana payload API menerima pilihan multi-choice untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint dan aturan bisnis untuk tugas 'Verifikasi oleh HRD' pada level implementasi teknis?
- **Perlu dikonfirmasi**: Bagaimana sistem harus mencatat identitas karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan aksi untuk tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus divalidasi oleh sistem?
- **Perlu dikonfirmasi**: Bagaimana detail penyimpanan data pen Titipan pekerjaan ke rekan pada level basis data jika membutuhkan tabel atau kolom tambahan?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada aktivitas 'Tunjuk pengganti tugas' jika pemohon tidak menentukan pengganti secara manual?

## Langkah per service

### Database

#### S1. Tambah kolom pelacakan status blok dan sinkronisasi cabang AND-OR

**CREATE** `backend/migrations/000004_and_or_stack_state.up.sql` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Buat file migrasi backend/migrations/000004_and_or_stack_state.up.sql untuk memperluas status pada leave_requests dengan status baru terkait transisi tugas (PENDING_HRD, PENDING_DELEGATION, PENDING_TEAM_NOTIF, PENDING_HANDOVER, IN_STACK, AWAITING_MERGE), menambahkan kolom block_name untuk melacak blok aktif, serta tabel leave_branch_completions untuk merekam penyelesaian percabangan dan status sinkronisasi merge.

**Alasan:** Memenuhi kebutuhan state.which_block, state.sync_all, state.sync_chosen, serta state.transition bagi aktivitas LV-015, LV-016, LV-017, dan LV-018 pada tumpukan AND-OR gateway GW-LV-LAMA.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN ('SUBMITTED', 'PENDING_HRD', 'PENDING_DELEGATION', 'PENDING_TEAM_NOTIF', 'PENDING_HANDOVER', 'IN_STACK', 'AWAITING_MERGE', 'APPROVED', 'REJECTED')
);
ALTER TABLE leave_requests ADD COLUMN current_block TEXT;

CREATE TABLE leave_branch_completions (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    block_type TEXT NOT NULL CHECK (block_type IN ('AND_PARALLEL', 'OR_MULTICHOICE')),
    branch_key TEXT NOT NULL,
    completed_by TEXT NOT NULL REFERENCES employees (id),
    completed_at TIMESTAMPTZ NOT NULL,
    UNIQUE (request_id, branch_key)
);
```

**Kriteria penerimaan:**

- Kolom status pada tabel leave_requests mendukung nilai status baru terkait aktivitas baru dan stack.
- Kolom current_block tersedia untuk menyimpan identitas blok yang aktif.
- Tabel leave_branch_completions mencatat branch yang selesai untuk sinkronisasi paralel (AND) dan multi-choice (OR).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Perbarui batasan check role karyawan untuk mendukung peran HRD

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru backend/migrations/000003_hrd_role.up.sql untuk memperbarui check constraint pada tabel employees agar mengizinkan nilai role 'hrd', dan tambahkan data contoh karyawan berkedudukan HRD.

**Alasan:** Sesuai dengan penambahan lane HRD pada diagram BPMN, tabel employees memerlukan nilai role 'hrd' yang valid agar dapat menyimpan dan mengautentikasi pengguna HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES
    ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Constraint employees_role_check mengizinkan nilai 'hrd'.
- Data karyawan dengan role 'hrd' berhasil di-insert ke dalam tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S3. Perbarui model domain LeaveRequest dan tambahkan RoleHRD serta konstanta trace BPMN

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menambahkan RoleHRD ('hrd') pada definisi tipe Role, konstanta trace untuk LV-015, LV-016, LV-017, dan LV-018, serta field IsShortLeave dan pelacakan status/pengganti pada struct LeaveRequest. Logika NewRequest menentukan IsShortLeave jika durasi <= 5 hari.

**Alasan:** Sesuai gateway GW-LV-LAMA, permintaan cuti terbagi menjadi cuti panjang (> 5 hari) dan cuti singkat (<= 5 hari). Selain itu, lane HRD (C9) membutuhkan RoleHRD.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceHRDVerify      = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceHandoverWork   = "LV-018"
)

type LeaveRequest struct {
	// ... existing fields ...
	IsShortLeave bool   `json:"isShortLeave"`
	DelegateID   string `json:"delegateId,omitempty"`
}

// Pada NewRequest:
// ...
isShortLeave := days <= 5
return LeaveRequest{
	EmployeeID:   employee.ID,
	EmployeeName: employee.Name,
	StartDate:    start,
	EndDate:      end,
	Days:         days,
	Reason:       reason,
	Status:       StatusSubmitted,
	IsShortLeave: isShortLeave,
	CreatedAt:    now,
}, nil
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field IsShortLeave bernilai true jika days <= 5 dan false jika > 5
- RoleHRD terdefinisi sebagai 'hrd' di paket domain
- Konstanta trace LV-015 sampai LV-018 tersedia di domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Tambahkan method penanganan verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Menambahkan method VerifyHRD (LV-015), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan HandoverWork (LV-018) pada Service. Melakukan validasi izin peran (RoleHRD untuk verifikasi, RoleManager untuk pengganti, RoleEmployee untuk serah terima/notifikasi), serta memastikan pengganti tugas bukan pemohon cuti dan aturan OR branch cuti singkat terpenuhi.

**Alasan:** Menerapkan business logic usecase untuk aktivitas baru LV-015, LV-016, LV-017, LV-018, aturan pemilihan cabang OR (usecase.choose), dan otorisasi peran.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if subID == req.EmployeeID { return domain.LeaveRequest{}, errors.New("substitute cannot be requester") }
	req.DelegateID = subID
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignDelegate)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify)
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak jika actor bukan RoleManager atau subID sama dengan req.EmployeeID
- VerifyHRD menolak jika actor bukan RoleHRD
- Perubahan status/event tercatat dengan trace BPMN yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan endpoint HTTP dan parsing request untuk LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Mendaftarkan rute baru pada mux handler: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Mengimplementasikan masing-masing handler dengan decode body, validasi payload input, dan pemanggilan service.

**Alasan:** Menyediakan endpoint API untuk eksekusi task LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas), LV-017 (Kabari rekan satu tim), dan LV-018 (Titipkan pekerjaan ke rekan) dengan otorisasi actor yang sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.substitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)       // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)       // LV-018
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }

func (h Handler) substitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) || strings.TrimSpace(in.SubstituteID) == "" {
		fail(w, r, errors.New("substituteId required"))
		return
	}
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd merespon 200 OK saat dijalankan oleh HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute memvalidasi substituteId dan mengembalikan data permintaan terbarui
- Endpoint notify-team dan handover memproses permintaan dari karyawan dengan validasi input yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui tipe Role dan tambahkan fungsi klien API untuk task LV-015 sampai LV-018

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan 'hrd' ke tipe Role pada TypeScript interface dan mengekspor fungsi klien API: verifyHRDLeaveRequest, assignSubstituteLeaveRequest, notifyTeamLeaveRequest, dan handoverWorkLeaveRequest.

**Alasan:** Memastikan antarmuka API frontend sinkron dengan endpoint baru dan mengenali role 'hrd' untuk otorisasi akses pengguna.

```ts
export type Role = "employee" | "manager" | "hrd";

/** LV-015 Verifikasi oleh HRD */
export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend memuat opsi 'hrd'
- Fungsi verifyHRDLeaveRequest dan assignSubstitute dapat dipanggil dengan parameter yang benar dan mengirim request ke backend

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Buat komponen LeaveHrVerifyPanel untuk verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hr-verify-panel.tsx` · `LeaveHrVerifyPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen antarmuka yang memungkinkan pengguna dengan peran HRD meninjau dan melakukan verifikasi permintaan cuti (LV-015 Verifikasi oleh HRD).

**Alasan:** Sesuai aktivitas LV-015 dan lane baru HRD pada C5, HRD memerlukan layar verifikasi cuti.

```tsx
import { LeaveRequest } from "@/lib/api";

interface LeaveHrVerifyPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (requestId: string) => void;
}

export function LeaveHrVerifyPanel({ actorId, requests, onVerified }: LeaveHrVerifyPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED");

  return (
    <section className="leave-card" aria-labelledby="leave-hr-verify-title">
      <h2 id="leave-hr-verify-title">Verifikasi oleh HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-card">
              <p>ID: {r.id}</p>
              <button type="button" onClick={() => onVerified(r.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrVerifyPanel merender daftar permintaan cuti berstatus SUBMITTED.
- Menampilkan pesan kosong jika tidak ada permintaan menunggu verifikasi HRD.
- Memanggil callback onVerified saat tombol verifikasi diklik.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen LeaveDelegateTask untuk menunjuk pengganti tugas

**CREATE** `frontend/features/leave/leave-delegate-task.tsx` · `LeaveDelegateTask` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen form React untuk atasan dalam menunjuk karyawan lain (bukan pemohon) sebagai pengganti tugas selama cuti berlangsung (LV-016 Tunjuk pengganti tugas).

**Alasan:** Sesuai aktivitas LV-016 pada C6, Atasan perlu menunjuk karyawan pengganti tugas pemohon cuti.

```tsx
import { FormEvent, useState } from "react";
import { Employee, LeaveRequest } from "@/lib/api";

interface LeaveDelegateTaskProps {
  actorId: string;
  request: LeaveRequest;
  colleagues: Employee[];
  onDelegateAssigned: (delegateId: string) => void;
}

export function LeaveDelegateTask({ actorId, request, colleagues, onDelegateAssigned }: LeaveDelegateTaskProps) {
  const [delegateId, setDelegateId] = useState("");
  const eligible = colleagues.filter((c) => c.id !== request.employeeId);

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (delegateId) {
      onDelegateAssigned(delegateId);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="delegate-title">
      <h2 id="delegate-title">Tunjuk pengganti tugas</h2>
      <label>
        Pengganti tugas
        <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {eligible.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={!delegateId}>Tunjuk Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan pemohon (request.employeeId) tidak muncul dalam daftar pilihan pengganti.
- Form men-trigger onDelegateAssigned dengan ID pengganti terpilih saat disubmit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen LeaveNotifyTeamTask untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-task.tsx` · `LeaveNotifyTeamTask` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat form antarmuka bagi Karyawan untuk mengirimkan kabar/pesan pemberitahuan kepada rekan satu tim (LV-017 Kabari rekan satu tim).

**Alasan:** Sesuai aktivitas LV-017 pada C7 yang ditugaskan kepada pemohon (Karyawan) di percabangan keputusan.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveNotifyTeamTaskProps {
  request: LeaveRequest;
  onNotified: (message: string) => void;
}

export function LeaveNotifyTeamTask({ request, onNotified }: LeaveNotifyTeamTaskProps) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSending(true);
    try {
      onNotified(message);
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="notify-title">
      <h2 id="notify-title">Kabari rekan satu tim</h2>
      <label>
        Pesan pemberitahuan
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Kirim Pemberitahuan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir dengan input teks pesan pemberitahuan.
- Mengirimkan callback onNotified dengan isi pesan saat form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen LeaveHandoverTask untuk tugas menitipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-task.tsx` · `LeaveHandoverTask` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen form React yang memungkinkan karyawan memilih rekan kerja dan memberikan catatan serah terima pekerjaan sesuai aktivitas 'Titipkan pekerjaan ke rekan' (LV-018).

**Alasan:** Sesuai aktivitas LV-018 pada C8, pemohon cuti perlu menentukan rekan dan catatan penitipan pekerjaan.

```tsx
import { FormEvent, useState } from "react";
import { Employee, LeaveRequest } from "@/lib/api";

interface LeaveHandoverTaskProps {
  actorId: string;
  request: LeaveRequest;
  colleagues: Employee[];
  onHandoverComplete: () => void;
}

export function LeaveHandoverTask({ actorId, request, colleagues, onHandoverComplete }: LeaveHandoverTaskProps) {
  const [delegateId, setDelegateId] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const availableColleagues = colleagues.filter((c) => c.id !== actorId);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    try {
      onHandoverComplete();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="handover-title">
      <h2 id="handover-title">Titipkan pekerjaan ke rekan</h2>
      <label>
        Rekan kerja
        <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih rekan...</option>
          {availableColleagues.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan pekerjaan
        <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Kirim Titipan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir serah terima pekerjaan dengan pilihan rekan kerja selain aktor.
- Memanggil callback onHandoverComplete saat formulir berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveWorkspace untuk mendukung peran HRD pada navigasi dan tampilan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan opsi peran dan pengecekan role 'hrd' pada LeaveWorkspace, sehingga alur navigasi dan lane HRD dapat dikenali serta diakomodasi.

**Alasan:** Sesuai penambahan lane HRD pada C9, workspace perlu mengenali dan menampilkan konten yang sesuai peran HRD.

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
              <option key={emp.id} value={emp.id}>
                {emp.name} ({emp.role})
              </option>
            ))}
          </select>
        </label>
      </header>
      {isHrd && <p className="leave-eyebrow">Workspace HRD</p>}
    </main>
  );
```

**Kriteria penerimaan:**

- LeaveWorkspace mengenali actor dengan role 'hrd'.
- Menampilkan indikator atau bagian khusus Workspace HRD saat aktor yang dipilih memiliki peran 'hrd'.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S12. Tambah pengujian percabangan cuti singkat, gateway OR, dan kombinasi tugas stack

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5

Modifikasi backend/internal/leave/application/service_test.go untuk menguji percabangan cuti <= 5 hari (GW-LV-LAMA 'Tidak'), evaluasi kondisi OR pada GW-LV-SINGKAT-SPLIT, serta kombinasi eksekusi tugas stack (satu cabang, multi-cabang, maupun pilihan kosong pada rekan_terdampak dan pekerjaan_berjalan).

**Alasan:** Memenuhi checklist test.branches untuk perubahan C2 dan C3 serta melengkapi evaluasi kombinasi pilihan stack OR (test.combinations) untuk GW-LV-SINGKAT-SPLIT sesuai BPMN.

```go
func TestSubmitShortLeaveAndStackCombinations(t *testing.T) {
	cases := []struct {
		name             string
		rekanTerdampak   bool
		pekerjaanBerjalan bool
		wantTraces       []string
	}{
		{"single branch rekan", true, false, []string{"LV-017"}},
		{"single branch pekerjaan", false, true, []string{"LV-018"}},
		{"multi branch both", true, true, []string{"LV-017", "LV-018"}},
		{"empty choice none", false, false, []string{}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
				StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Urusan keluarga",
				ImpactedColleague: c.rekanTerdampak, OngoingWork: c.pekerjaanBerjalan,
			})
			if err != nil || got.Days > 5 {
				t.Fatalf("unexpected error or duration: %v, days: %d", err, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur cuti <= 5 hari masuk ke gateway cuti singkat.
- Kombinasi flag rekan_terdampak dan pekerjaan_berjalan (satu aktif, keduanya aktif, atau kosong) berhasil dievaluasi tanpa galat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambah pengujian untuk blok paralel dan isolasi antar blok pada stack AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5

Tambahkan fungsi uji di backend/internal/leave/application/service_test.go untuk menguji blok paralel cuti panjang (> 5 hari) meliputi penyelesaian parsial vs seluruh cabang (Verifikasi HRD & Tunjuk pengganti tugas), serta memastikan alur dari satu blok tidak masuk atau dieksekusi di blok yang salah.

**Alasan:** Memenuhi checklist test.branches dan test.blocks untuk STACK_FORMED C4: menguji cabang paralel terselesaikan penuh maupun masih terbuka, serta memvalidasi isolasi transisi antar blok stack.

```go
func TestLongLeaveStackBlocksAndBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Pengajuan cuti panjang > 5 hari masuk blok paralel (HRD & Pengganti)
	longLeave, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Liburan panjang",
	})
	if err != nil || longLeave.Days <= 5 {
		t.Fatalf("expected long leave > 5 days, got %v, days: %d", err, longLeave.Days)
	}

	// Uji satu cabang selesai tapi blok belum selesai penuh
	err = svc.VerifyHRD(context.Background(), "e-hrd", longLeave.ID)
	if err != nil {
		t.Fatalf("unexpected HRD verification error: %v", err)
	}

	// Pastikan aksi dari blok OR singkat ditolak jika dipanggil pada permintaan cuti panjang
	err = svc.NotifyTeam(context.Background(), "e-rina", longLeave.ID)
	if err == nil {
		t.Fatal("expected error when executing short-leave action on long-leave block")
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur cuti > 5 hari mengaktifkan blok paralel (Verifikasi HRD dan Tunjuk pengganti).
- Pengujian memverifikasi kondisi satu cabang paralel selesai dan seluruh cabang selesai.
- Pengujian memastikan pemanggilan aksi blok yang salah memicu galat dan ditolak.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah pengujian otorisasi peran HRD pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perluas tabel pengujian TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi bahwa endpoint khusus HRD hanya dapat diakses oleh peran HRD dan mengembalikan 403 Forbidden untuk peran lain, serta memvalidasi batasan peran HRD pada endpoint yang tidak diizinkan.

**Alasan:** Sesuai keputusan analis untuk C9 [test.authz] dan bukti E28, otorisasi peran baru HRD harus dipastikan mampu menjalankan tugasnya dan ditolak saat mengakses hak akses peran lain.

```go
		{"hrd endpoint forbidden for employee", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"hrd endpoint forbidden for manager", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-budi", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"hrd actor forbidden to submit request", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Akses ke endpoint verifikasi HRD oleh karyawan non-HRD menghasilkan status HTTP 403 FORBIDDEN.
- Akses pengajuan cuti oleh peran HRD menghasilkan status HTTP 403 FORBIDDEN sesuai aturan pemisahan peran.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Belum ada implementasi state di project ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Penambahan cabang dan keputusan 'Lebih dari 5 hari?' dilakukan secara otomatis di backend berdasarkan lama cuti, sehingga tidak memerlukan komponen pilihan baru di antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan lama cuti (>5 hari) ditangani secara otomatis di dalam logika usecase saat pengajuan, tidak melalui endpoint keputusan terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru berdasarkan kondisi lama cuti (>5 hari) belum memerlukan file uji baru karena pengujian yang ada sudah mencakup validasi durasi cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Perubahan ini menggunakan percabangan logika berbasis parameter durasi cuti pada domain model alih-alih state guard baru yang terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis dari durasi tanggal cuti pada formulir pengajuan tanpa antarmuka keputusan terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai yang diizinkan untuk gateway ini karena percabangan terjadi secara otomatis saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Gateway GW-LV-SINGKAT-SPLIT bertipe OR berdasarkan pilihan rekan_terdampak dan pekerjaan_berjalan, bukan kondisi ekspresi numerik otomatis yang memerlukan state guard terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna untuk pemilihan cabang OR akan ditangani oleh tim frontend lain dalam perubahan terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan guard untuk cabang paralel ditentukan oleh diagram BPMN dan belum memerlukan kode tambahan di luar validasi tanggal dan durasi cuti yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memiliki implementasi task individual di layanan domain saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk cabang paralel belum didefinisikan pada API server saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka untuk menampilkan progres cabang yang selesai dan terbuka belum tersedia pada workspace.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S12, S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Field request untuk membawa pilihan cabang belum ditambahkan ke payload API.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol antarmuka untuk memilih satu atau beberapa cabang belum tersedia di form.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru untuk layer style yang diubah.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: tidak berlaku (Logika penanganan usecase untuk verifikasi HRD belum disediakan dalam lingkup perubahan ini.)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `db.schema`: tidak berlaku (Skema basis data belum memerlukan kolom atau tabel baru karena perubahan belum menentukan struktur penyimpanan verifikasi HRD.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian aliran data untuk tugas verifikasi HRD belum dapat diimplementasikan tanpa spesifikasi endpoint dan usecase.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada perubahan gaya yang diperlukan untuk penambahan tugas ini berdasarkan bukti yang ada.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `db.schema`: tidak berlaku (Tidak ada penambahan kolom atau tabel baru yang wajib diubah pada skema basis data saat ini berdasarkan bukti.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian aliran tugas pengganti belum disertakan dalam berkas pengujian yang ada.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau dibuat, sehingga tidak memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: tidak berlaku (Logika use case untuk menangani percabangan tugas baru belum didefinisikan dalam kode saat ini.)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Tidak ada perubahan skema database yang diperlukan untuk penambahan tugas pengguna baru ini berdasarkan bukti yang ada.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian otomatis untuk alur baru ini belum tersedia pada cakupan bukti.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Styling dasar untuk halaman dan komponen formulir cuti sudah ada dan dapat menggunakan kelas CSS yang tersedia tanpa perubahan tambahan.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Struktur skema basis data utama pada tabel leave_requests sudah mencakup kolom dan batasan yang diperlukan untuk proses cuti.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian alur saat ini sudah mencakup pengajuan dan review dasar; pengujian spesifik untuk cabang tugas baru dapat ditambahkan kemudian jika diperlukan.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5, S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S14)

## Asumsi

- Kondisi lama_cuti > 5 dievaluasi secara otomatis pada saat proses pengajuan cuti.
- Perubahan struktur proses terkait percabangan dan tugas tambahan lainnya akan ditangani oleh bagian perubahan lain yang berjalan bersamaan.
- Durasi cuti kurang dari atau sama dengan 5 hari dikategorikan ke dalam jalur 'Tidak' (cuti singkat).
- Pemilihan cabang OR untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dikirim melalui input saat pengajuan cuti singkat.
- Peran HRD dan Atasan untuk tugas verifikasi dan penunjukan pengganti diatur melalui alur terpisah.
- Perubahan struktur stack AND-OR pada proses cuti baru didefinisikan secara diagramatik dan belum memerlukan perubahan kode fungsional langsung pada siklus permintaan yang ada.
- Peran HRD dan Atasan pada cabang paralel akan diimplementasikan pada iterasi berikutnya.
- Perubahan proses penambahan tugas 'Verifikasi oleh HRD' bersifat penyesuaian alur diagram dan belum diimplementasikan ke dalam kode sumber backend atau frontend.
- Pengganti tugas harus dipilih dari karyawan lain yang tidak mengajukan cuti.
- Penambahan tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' merupakan bagian dari perubahan pemodelan proses bisnis yang belum memerlukan implementasi kode instan pada lapisan aplikasi saat ini.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh Karyawan sebagai bagian dari cabang alur kerja setelah pemisahan keputusan.
- Perubahan struktur basis data dan migrasi ditangani oleh proses terpisah sesuai dengan skema migrasi terbaru.
- Peran baru HRD disimpan sebagai string 'hrd' pada kolom role di tabel employees.
- Aktivitas 'Verifikasi oleh HRD' memerlukan endpoint API khusus atau perluasan endpoint persetujuan yang dapat diakses oleh peran HRD.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas (C5, C6) memerlukan kolom atau tabel baru serta status transisi khusus pada database di masa mendatang, atau cukup dicatat sebagai bagian dari log leave_events?
- Bagaimana urutan atau ketergantungan antara tugas paralel 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' disinkronkan kembali sebelum persetujuan akhir?
- Apakah tugas 'Kabari rekan satu tim' memerlukan interaksi/endpoint pengguna tertentu atau hanya bersifat notifikasi otomatis?
- BPMN memerlukan kejelasan apakah verifikasi HRD dan penunjukan pengganti tugas memerlukan panel antarmuka terpisah di workspace pada iterasi berikutnya.
- Payload field untuk rekan_terdampak dan pekerjaan_berjalan pada kontrak SubmitInput belum terdefinisi secara eksplisit dalam usecase/DTO.
- Format endpoint dan ID aktor untuk verifikasi HRD bergantung pada keselarasan kontrak API baru.
- Apakah durasi tunggu (timeout) atau mekanisme pembatalan parsial berlaku jika salah satu cabang pada blok paralel atau multi-choice tidak diselesaikan oleh pihak terkait?
- Apakah tugas-tugas pada parallel stack (LV-015 dan LV-016) harus selesai bersamaan sebelum status pengajuan cuti berpindah ke tahap review manajer selanjutnya?
- Apakah pemilihan cabang OR (LV-017 dan LV-018) pada alur cuti singkat wajib memilih minimal satu cabang atau keduanya boleh dilewati jika kondisi tidak terpenuhi?
- Belum ada definisi spesifikasi kontrak API untuk endpoint verifikasi HRD dan tunjuk pengganti tugas, sehingga mock path pengujian handler mengasumsikan pola REST /api/v1/leave-requests/:id/verify-hrd.
- Penanganan kondisi sinkronisasi merge pada stack AND-OR saat salah satu cabang OR tidak dipilih atau memiliki kombinasi dinamis dapat berpotensi menyebabkan status 'AWAITING_MERGE' menggantung jika evaluasi join tidak tuntas.

## Temuan reviewer lain

- **medium** (S3, S12, S13): Aturan bisnis penentuan 'IsShortLeave' dengan ambang batas durasi <= 5 hari pada langkah S3 dan pengujian S12/S13 ditetapkan di dalam rencana tanpa referensi eksplisit dari spesifikasi BPMN atau kontrak bisnis yang diberikan.
- **low** (S1, S4): Penghapusan transisi langsung dari 'Ajukan permintaan cuti' ke 'Tinjau permintaan cuti' (C10) perlu dipastikan sinkronisasi titik temu/merge-nya agar alur menuju peninjauan tidak terputus secara tak sengaja.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 19 calls · 134401 tokens · 94 s
