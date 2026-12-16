# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:06 UTC

## Ringkasan

Rencana ini menambahkan alur paralel setelah persetujuan atasan dengan memperkenalkan status perantara AWAITING_HANDOVER dan formulir rencana serah terima bagi karyawan sebelum status cuti menjadi APPROVED. Implementasi mencakup migrasi database, penyesuaian domain dan use case, endpoint HTTP baru, komponen formulir React, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengganti dalam rencana serah terima harus dipilih dari daftar pegawai yang terdaftar di sistem atau berupa input teks bebas?
- **Perlu dikonfirmasi**: Apakah atasan perlu menyetujui kembali rencana serah terima tersebut, atau pengisian oleh karyawan langsung memfinalisasi cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13, S14, S15 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S16, S17 |

## Langkah per lapisan

### Database

#### S1. Migrasikan skema database untuk mendukung rencana serah terima dan status baru

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat migrasi SQL baru untuk memperbarui constraint CHECK status pada tabel leave_requests agar mencakup status 'AWAITING_HANDOVER'. Tambahkan kolom handover_replacement_id (referensi ke tabel employees) dan handover_tasks (teks) yang wajib terisi saat status adalah 'APPROVED'.

**Alasan:** Sesuai perubahan C3 dan C4, ketika cuti disetujui, alur masuk ke blok paralel di mana cuti belum final sebelum rencana serah terima diisi oleh karyawan. Skema perlu menyimpan informasi pengganti, tugas yang diserahterimakan, serta memperbolehkan status transisi baru.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests ADD CONSTRAINT check_handover_filled
    CHECK (status <> 'APPROVED' OR (handover_replacement_id IS NOT NULL AND handover_tasks <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa galat pada database PostgreSQL.
- Status 'AWAITING_HANDOVER' valid untuk disimpan pada kolom status.
- Penyimpanan baris dengan status 'APPROVED' gagal jika handover_replacement_id bernilai NULL atau handover_tasks kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Sediakan rollback migrasi skema rencana serah terima

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat file migrasi down untuk mengembalikan perubahan kolom dan batasan check pada tabel leave_requests ke versi migrasi 000002.

**Alasan:** Sesuai konvensi golang-migrate di backend/migrations, setiap file .up.sql wajib memiliki pasangan .down.sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_handover_filled;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_tasks;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_replacement_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi dan mengembalikan constraint status serta menghapus kolom baru.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemetaan query tabel leave_requests dan tambahkan method SaveHandover

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Perbarui query selectRequest dan fungsi scan untuk membaca kolom handover_replacement_id dan handover_tasks. Tambahkan method SaveHandover(ctx, req, trace) yang memperbarui kolom handover_replacement_id, handover_tasks, dan status menjadi 'APPROVED' dengan kondisi status saat ini 'AWAITING_HANDOVER', serta mencatat ke tabel leave_events dalam satu transaksi.

**Alasan:** Method ini diperlukan agar adapter postgres dapat membaca dan memperbarui data penyerahan tugas sesuai aturan penyimpanan database yang konsisten dengan method SaveDecision dan Create.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_replacement_id = $3, handover_tasks = $4
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.Status, req.HandoverReplacementID, req.HandoverTasks)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Pemanggilan Store.Request memetakan handover_replacement_id dan handover_tasks ke domain.LeaveRequest.
- Store.SaveHandover berhasil mengupdate status ke APPROVED dan menyimpan event log jika status awal AWAITING_HANDOVER.
- Store.SaveHandover mengembalikan domain.ErrConflict jika baris tidak ditemukan atau status bukan AWAITING_HANDOVER.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui status, error, dan logika domain untuk cabang serah terima dan transisi keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta status StatusAwaitingHandover = "AWAITING_HANDOVER" dan konstanta trace TraceHandover = "LV-020". Tambahkan error baru ErrHandoverRequired, ErrNotAwaitingHandover, ErrInvalidReplacement, dan ErrTasksRequired. Perbarui fungsi Decide: ketika decision == DecisionApprove, ubah status permintaan menjadi StatusAwaitingHandover (bukan langsung StatusApproved). Tambahkan method atau fungsi Handover(req LeaveRequest, actor Employee, replacement Employee, tasks string) (LeaveRequest, error) yang memastikan status saat ini StatusAwaitingHandover, aktor adalah req.EmployeeID, pengganti memiliki RoleEmployee dan ID berbeda dari pemohon, serta deskripsi pekerjaan tidak kosong. Ubah status menjadi StatusApproved setelah serah terima berhasil diisi.

**Alasan:** Mengimplementasikan pembentukan blok XOR-AND stack (C3) dan aktivitas baru serah terima (C4) sesuai aturan bahwa setelah atasan menyetujui, cuti tidak langsung final melainkan menunggu karyawan mengisi rencana serah terima.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-020"

var (
	ErrNotAwaitingHandover = errors.New("request is not awaiting handover")
	ErrInvalidReplacement  = errors.New("replacement must be another employee")
	ErrTasksRequired       = errors.New("handover tasks are required")
)

func (d Decision) DecideStatus() Status {
	if d == DecisionApprove {
		return StatusAwaitingHandover
	}
	return StatusRejected
}

func SubmitHandover(req LeaveRequest, actor Employee, replacement Employee, tasks string) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotAwaitingHandover
	}
	if replacement.ID == "" || replacement.ID == actor.ID || replacement.Role != RoleEmployee {
		return LeaveRequest{}, ErrInvalidReplacement
	}
	tasks = strings.TrimSpace(tasks)
	if tasks == "" {
		return LeaveRequest{}, ErrTasksRequired
	}
	next := req
	next.Status = StatusApproved
	next.HandoverReplacementID = &replacement.ID
	next.HandoverTasks = tasks
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan atasan mengarahkan status permintaan cuti ke StatusAwaitingHandover.
- SubmitHandover mengembalikan ErrForbidden jika diajukan bukan oleh pemilik cuti.
- SubmitHandover mengembalikan ErrNotAwaitingHandover jika permintaan tidak dalam status AWAITING_HANDOVER.
- SubmitHandover mengembalikan ErrInvalidReplacement jika pengganti tidak valid atau sama dengan pemohon.
- SubmitHandover mengembalikan ErrTasksRequired jika pekerjaan serah terima kosong.
- SubmitHandover mengembalikan LeaveRequest dengan status StatusApproved jika seluruh validasi lolos.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan method HandoverInput dan SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store pada package application dengan menambahkan method SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error. Buat struct HandoverInput yang memuat ReplacementID string dan Tasks string. Tambahkan method (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) yang mengambil data aktor pemohon dan data karyawan pengganti dari store, memanggil domain.SubmitHandover, lalu memanggil s.Store.SaveHandover dengan domain.TraceHandover.

**Alasan:** Menyediakan logika use case application untuk cabang independen 'Isi rencana serah terima' dan menyatukan koordinasi penyelesaian paralel sebelum status final tercapai.

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	rep, err := s.Store.Employee(ctx, in.ReplacementID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	handedOver, err := domain.SubmitHandover(req, actor, rep, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandover(ctx, handedOver, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return handedOver, nil
}
```

**Kriteria penerimaan:**

- Interface Store memuat deklarasi SaveHandover.
- SubmitHandover memvalidasi keberadaan pengganti melalui Store.Employee.
- SubmitHandover memanggil Store.SaveHandover dan mengembalikan LeaveRequest yang telah diperbarui statusnya.
- SubmitHandover mengembalikan error jika actor atau request tidak ditemukan.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute endpoint POST serah terima dan mapping penanganan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Di method Register, tambahkan rute `POST /api/v1/leave-requests/{id}/handover`. Buat method (h Handler) handover(w http.ResponseWriter, r *http.Request) untuk mendekode HandoverInput dan memanggil Service.SubmitHandover. Perbarui fungsi pembantu pemetaan error fail(w, r, err) untuk memetakan domain.ErrNotAwaitingHandover ke StatusConflict (CONFLICT), domain.ErrInvalidReplacement ke StatusUnprocessableEntity (INVALID_REPLACEMENT), dan domain.ErrTasksRequired ke StatusUnprocessableEntity (TASKS_REQUIRED).

**Alasan:** Menyediakan endpoint HTTP dan kode error terstruktur untuk aktivitas pengisian rencana serah terima oleh karyawan sesuai kontrak API.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover) // LV-020
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/handover terdaftar pada ServeMux.
- Request dengan payload serah terima yang valid mengembalikan HTTP 200 OK beserta data permintaan yang berstatus APPROVED.
- Error domain baru (ErrNotAwaitingHandover, ErrInvalidReplacement, ErrTasksRequired) mengembalikan kode status HTTP dan kode error JSON yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui definisi tipe LeaveRequest dan tambahkan fungsi submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Perbarui type LeaveRequest pada frontend/lib/api.ts agar status mencakup 'AWAITING_HANDOVER' dan tambahkan field opsional handoverReplacementId?: string | null serta handoverTasks?: string. Definisikan tipe HandoverInput { replacementId: string; tasks: string }. Buat dan ekspor fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/{id}/handover.

**Alasan:** Menyediakan fungsi client HTTP frontend beserta definisi tipe yang diperlukan untuk berinteraksi dengan alur baru serah terima pada backend.

```tsx
export type LeaveStatus = 'SUBMITTED' | 'AWAITING_HANDOVER' | 'APPROVED' | 'REJECTED';

export interface HandoverInput {
  replacementId: string;
  tasks: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewerId?: string | null;
  reviewNote?: string | null;
  decidedAt?: string | null;
  handoverReplacementId?: string | null;
  handoverTasks?: string;
  createdAt: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveStatus mencakup 'AWAITING_HANDOVER'.
- Interface LeaveRequest memiliki properti handoverReplacementId dan handoverTasks.
- Fungsi submitHandoverPlan memanggil endpoint POST /leave-requests/{id}/handover dengan body JSON dan header X-Actor-Id yang tepat.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan tampilan serah terima dan progres paralel pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` untuk mendeteksi permintaan cuti milik aktor aktif yang berstatus 'AWAITING_HANDOVER'. Tampilkan komponen `LeaveHandoverForm` dan indikator status progres pada kolom kerja karyawan saat terdapat pengajuan yang menunggu serah terima. Ketika serah terima berhasil dikirim via callback `onSubmitted`, perbarui state `requests` atau panggil `reload()` agar daftar cuti terbarui ke status 'APPROVED'.

**Alasan:** Sesuai BPMN blok paralel XOR-AND stack (C3), setelah atasan menyetujui (Catat cuti disetujui), karyawan harus melihat progres bahwa persetujuan telah tercatat dan sistem kini menunggu aksi 'Isi rencana serah terima'.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam komponen LeaveWorkspace:
  const pendingHandover = requests.find(
    (r) => r.employeeId === actorId && r.status === "AWAITING_HANDOVER"
  );

  // Pada render JSX bagian karyawan:
  {!manager && (
    <div className="leave-grid__col">
      {pendingHandover ? (
        <LeaveHandoverForm
          actorId={actorId}
          request={pendingHandover}
          employees={employees}
          onSubmitted={() => reload()}
        />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={() => reload()} />
      )}
    </div>
  )}
```

**Kriteria penerimaan:**

- Karyawan yang memiliki pengajuan cuti berstatus AWAITING_HANDOVER melihat formulir serah terima
- Setelah formulir dikirim, daftar cuti memuat data terbaru dengan status APPROVED
- Pengguna lain atau manajer tidak melihat form serah terima milik karyawan lain

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Perbarui pemetaan label status untuk mencakup status serah terima

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Tambahkan pemetaan untuk nilai status baru 'AWAITING_HANDOVER' ke objek konstanta STATUS_LABEL di frontend/features/leave/status.ts dengan teks label deskriptif 'Menunggu serah terima'.

**Alasan:** Sesuai perubahan C4 dan penambahan tipe LeaveStatus 'AWAITING_HANDOVER' dari layer API, antarmuka tabel dan status badge membutuhkan label yang sesuai untuk status perantara sebelum persetujuan final.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan nilai 'Menunggu serah terima'
- TypeScript tidak menghasilkan type check error untuk Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen formulir rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir `LeaveHandoverForm` yang menerima properti `actorId: string`, `request: LeaveRequest`, `employees: Employee[]`, dan callback `onSubmitted: (updated: LeaveRequest) => void`. Formulir ini menampilkan dropdown untuk memilih karyawan pengganti (mengecualikan aktor pemohon dan hanya karyawan) dan input textarea untuk pekerjaan yang diserahkan. Ketika dikirim, panggil fungsi `submitHandoverPlan` dari `@/lib/api`. Tampilkan pesan validasi jika input kosong atau jika terjadi APIError.

**Alasan:** Sesuai tugas BPMN 'Isi rencana serah terima' (C4), karyawan pemohon wajib menentukan siapa yang menggantikan dan pekerjaan apa yang diserahkan agar cuti dapat difinalisasi.

```tsx
import { useState, type FormEvent } from "react";
import { type Employee, type LeaveRequest, submitHandoverPlan, APIError } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, request, employees, onSubmitted }: LeaveHandoverFormProps) {
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const validReplacements = employees.filter((e) => e.id !== actorId && e.role === "employee");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!replacementId) {
      setError("Pilih karyawan pengganti.");
      return;
    }
    if (tasks.trim() === "") {
      setError("Deskripsi pekerjaan yang diserahkan wajib diisi.");
      return;
    }
    setSending(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { replacementId, tasks: tasks.trim() });
      onSubmitted(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Rencana Serah Terima Cuti</h3>
      <p className="leave-muted">Persetujuan awal telah diberikan. Lengkapi rencana serah terima untuk memfinalisasi cuti.</p>
      <label>
        Karyawan Pengganti
        <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)} required>
          <option value="">-- Pilih pengganti --</option>
          {validReplacements.map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} required />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Serah Terima"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan daftar karyawan pengganti (mengecualikan aktor pemohon)
- Validasi lokal menolak pengiriman bila pengganti belum dipilih atau pekerjaan kosong
- Memanggil submitHandoverPlan dengan id permintaan cuti dan memicu callback onSubmitted saat berhasil
- Menampilkan pesan error saat pemanggilan API gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S11. Tambahkan class CSS status badge untuk perantara serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10

Tambahkan aturan styling untuk status badge `.leave-status--awaiting_handover` menggunakan token warna `--color-pending` dan `--color-pending-bg` agar konsisten dengan status yang sedang menunggu tindakan.

**Alasan:** Komponen LeaveList merender status class dengan format `leave-status--${r.status.toLowerCase()}`. Dengan adanya status AWAITING_HANDOVER, diperlukan style pendukung agar tampilan badge sesuai dengan token tema.

```css
.leave-status--awaiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Elemen dengan class .leave-status--awaiting_handover memiliki warna teks dan background yang sesuai dengan tema pending

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S12. Perbarui unit test domain untuk memverifikasi transisi status keputusan ke blok paralel atau penolakan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui pengujian pada TestTraceFollowsTheBranch dan TestApproveRecordsTheDecision untuk mencerminkan bahwa persetujuan (DecisionApprove) sekarang menghasilkan StatusAwaitingHandover (bukan StatusApproved langsung), sedangkan penolakan (DecisionReject) tetap menghasilkan StatusRejected. Tambahkan juga pengujian unit untuk fungsi SubmitHandover.

**Alasan:** Sesuai keputusan arsitektur C3, ketika atasan menyetujui permohonan cuti, alur memasuki blok paralel (AWAITING_HANDOVER), sedangkan penolakan langsung menuju REJECTED. Pengujian domain harus memvalidasi perubahan ini serta logika method SubmitHandover.

```go
func TestTraceFollowsTheBranch(t *testing.T) {
	if DecisionApprove.Trace() != TraceApprove || DecisionReject.Trace() != TraceReject {
		t.Fatal("approve must trace to LV-003 and reject to LV-004")
	}
	if DecisionApprove.DecideStatus() != StatusAwaitingHandover {
		t.Fatalf("approve must lead to AWAITING_HANDOVER, got %s", DecisionApprove.DecideStatus())
	}
	if DecisionReject.DecideStatus() != StatusRejected {
		t.Fatalf("reject must lead to REJECTED, got %s", DecisionReject.DecideStatus())
	}
}
```

**Kriteria penerimaan:**

- TestTraceFollowsTheBranch memvalidasi bahwa DecisionApprove.DecideStatus() menghasilkan StatusAwaitingHandover.
- TestTraceFollowsTheBranch memvalidasi bahwa DecisionReject.DecideStatus() menghasilkan StatusRejected.
- TestApproveRecordsTheDecision memverifikasi status setelah Decide adalah StatusAwaitingHandover.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S13. Tambahkan implementasi mock SaveHandover pada test double leavetest.Store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Tambahkan method SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error pada mock Store di leavetest/store.go agar memenuhi pembaruan interface Store pada application.Store dan mencatat event ke Log.

**Alasan:** Service layer memerlukan mock SaveHandover saat menjalankan pengujian unit dan pengujian handler HTTP.

```go
func (s *Store) SaveHandover(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	curr, ok := s.Saved[r.ID]
	if !ok {
		return domain.ErrNotFound
	}
	if curr.Status != domain.StatusAwaitingHandover {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan method SaveHandover dengan tepat.
- SaveHandover mengembalikan ErrConflict jika FailWithConflict diset atau jika status bukan AWAITING_HANDOVER.
- SaveHandover mencatat request ID dan trace ke s.Log.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Perbarui mock pengujian LeaveReviewPanel terhadap status pasca-persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui unit test pada LeaveReviewPanel agar mock kembalian approveLeaveRequest menggunakan status 'AWAITING_HANDOVER' daripada 'APPROVED'.

**Alasan:** Persetujuan atasan sekarang mengubah status permohonan menjadi AWAITING_HANDOVER untuk memasuki blok paralel serah terima, bukan langsung APPROVED.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_HANDOVER" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole(
```

**Kriteria penerimaan:**

- Uji komponen 'approves without a note' berjalan sukses dengan mock kembalian status AWAITING_HANDOVER.
- Panel memanggil approveLeaveRequest dengan parameter yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S15. Perbarui test handler HTTP untuk memeriksa status AWAITING_HANDOVER pasca-persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui TestSubmitThenApprove di handler_test.go agar memeriksa bahwa response endpoint POST /approve menghasilkan status 'AWAITING_HANDOVER' dan tambahkan assertion endpoint POST /handover untuk menyelesaikan cuti hingga berstatus 'APPROVED'.

**Alasan:** Endpoint persetujuan sekarang menghasilkan status AWAITING_HANDOVER sebelum rencana serah terima diisi untuk mencapai status APPROVED.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_HANDOVER" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan endpoint approve mengembalikan status HTTP 200 dengan status AWAITING_HANDOVER.
- Test DecidingTwiceIsAConflict tetap lolos verifikasi penolakan ganda.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Perbarui dan tambahkan pengujian flow serah terima pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui TestReviewRecordsTheBranchTask untuk mengekspektasikan domain.StatusAwaitingHandover pada keputusan persetujuan. Tambahkan TestHandoverPlan untuk menguji SubmitHandover: validasi karyawan pengganti, hak akses aktor, dan transisi status akhir ke StatusApproved dengan event TraceHandover (LV-020).

**Alasan:** Sesuai BPMN dan spesifikasi layer usecase, alur serah terima harus divalidasi dari service layer sebelum status menjadi final.

```go
func TestHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Project A"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.HandoverTasks != "Project A" {
		t.Fatalf("unexpected result: %+v", got)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("expected TraceHandover LV-020, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status AWAITING_HANDOVER pada persetujuan.
- TestHandoverPlan memverifikasi pengisian serah terima yang berhasil dan menghasilkan status APPROVED dengan trace LV-020.
- SubmitHandover menolak aktor yang bukan pemilik pengajuan cuti dengan ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Buat tes React Testing Library untuk komponen LeaveHandoverForm. Uji fungsionalitas rendering opsi pengganti yang valid (hanya karyawan lain, bukan aktor), validasi input wajib, dan pemanggilan API submitHandoverPlan beserta callback onSubmitted.

**Alasan:** Komponen baru LeaveHandoverForm memerlukan pengujian komponen menyeluruh untuk memastikan validasi form dan interaksi API berjalan sesuai spesifikasi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const req: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "AWAITING_HANDOVER", createdAt: "2026-11-10T09:00:00Z",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits replacement and tasks successfully", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...req, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" request={req} employees={employees} onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Handle support tickets");
    await user.click(screen.getByRole("button", { name: /kirim|simpan|serahkan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Handle support tickets" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHandoverForm hanya menampilkan karyawan lain sebagai opsi pengganti di dropdown.
- Memanggil submitHandoverPlan dengan payload { replacementId, tasks } saat form disubmit.
- Callback onSubmitted dipanggil setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan dan divalidasi pada fungsi domain.Decide dengan pengecekan reviewer.Role, req.EmployeeID != reviewer.ID, dan req.Status == StatusSubmitted.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol untuk keputusan 'Disetujui' sudah tersedia di antarmuka LeaveReviewPanel (ReviewItem) dan terhubung ke API approveLeaveRequest.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan penanganan nilai keputusan 'approve' sudah diimplementasikan di handler.go melalui fungsi approve dan review dengan DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' sudah tertangani pada domain.Decide dan Service.Review yang mengubah status menjadi StatusApproved dan mencatat trace LV-003. Koordinasi cabang paralel ke 'Isi rencana serah terima' ditangani pada perubahan C3/C4.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup secara menyeluruh di unit test domain, handler, service, dan komponen antarmuka pengguna (leave-review-panel.test.tsx).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S17)

## Asumsi

- Implementasi cabang 'Disetujui' dari LV-002 sudah ada di baseline sistem; penyesuaian terkait percabangan paralel XOR-AND stack (C3) dan penambahan tugas 'Isi rencana serah terima' (C4) dialokasikan pada tiket perubahan C2, C3, dan C4.
- Persetujuan atasan ('Catat cuti disetujui') dan pengisian rencana serah terima oleh karyawan berjalan secara paralel setelah atasan memberikan persetujuan.
- Status cuti belum menjadi APPROVED final sebelum 'Isi rencana serah terima' diselesaikan.
- Karyawan yang mengajukan cuti adalah satu-satunya aktor yang berhak mengisi rencana serah terima pada pengajuan tersebut.
- Form rencana serah terima ditampilkan di workspace karyawan ketika permintaan cuti telah disetujui namun serah terima belum diisi.

## Risiko

- Apakah karyawan pengganti (handover_replacement_id) boleh sama dengan pemohon cuti atau atasan peninjau? Aturan validasi tambahan untuk karyawan pengganti belum dispesifikasi dalam diagram BPMN.
- Apakah ada batas waktu (SLA / timeout) pengisian rencana serah terima oleh karyawan sebelum permintaan cuti yang disetujui dibatalkan otomatis?
- Apakah karyawan pengganti perlu memberikan konfirmasi/persetujuan atas rencana serah terima tersebut sebelum cuti berstatus final?
- Jika karyawan tidak mengisi rencana serah terima setelah cuti disetujui atasan, permintaan akan menggantung pada status AWAITING_HANDOVER tanpa mekanisme pembatalan atau pengingat otomatis.

## Temuan reviewer lain

- **medium** (S3, S4, S5): Pada diagram BPMN, cabang paralel terdiri dari 'Catat cuti disetujui' (Sistem) dan 'Isi rencana serah terima' (Karyawan), di mana 'Catat cuti disetujui' memiliki note 'Keputusan hanya tersimpan kalau permintaan masih Menunggu; kalau atasan lain sudah memutuskan, ditolak'. Rencana saat ini menunda pencatatan status APPROVED dan trace persetujuan sampai serah terima selesai, sehingga pencatatan persetujuan atasan tidak langsung terekam sebagai 'Catat cuti disetujui' melainkan dialihkan menjadi AWAITING_HANDOVER. Pastikan event log atau trace untuk persetujuan atasan (Catat cuti disetujui) tetap tercatat saat atasan menyetujui, terpisah dari trace serah terima.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-status--awaiting_handover`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::SaveHandover`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverPlan`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 81081 tokens · 132 s
