# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:57 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan paralel XOR-AND saat pengajuan cuti disetujui, di mana sistem mencatat persetujuan sementara karyawan wajib mengisi rencana serah terima tugas sebelum pengajuan berstatus disetujui penuh (APPROVED). Langkah-langkah mencakup penambahan status AWAITING_HANDOVER, field serah terima di database, usecase dan API serah terima baru, serta form serah terima pada antarmuka frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan karyawan pengganti harus divalidasi dari daftar karyawan aktif di sistem atau boleh berupa teks bebas?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13, S14 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S15, S16, S17 |

## Langkah per lapisan

### Database

#### S1. Tambah status AWAITING_HANDOVER dan kolom handover plan pada leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Membuat migration up untuk memperbarui constraint status pada tabel leave_requests agar mendukung nilai status baru 'AWAITING_HANDOVER' (menunggu rencana serah terima diisi oleh karyawan setelah cuti disetujui atasan), menambahkan kolom handover_replacement_id (referensi ke tabel employees) dan handover_tasks (teks rincian pekerjaan yang diserahkan), serta constraint check yang memastikan bila status adalah 'APPROVED' maka kolom handover_replacement_id dan handover_tasks tidak boleh bernilai null.

**Alasan:** Sesuai dengan perubahan C3 dan C4 serta keputusan analis, setelah persetujuan manajer dokumen cuti masuk ke status antara (AWAITING_HANDOVER) sampai karyawan mengisi serah terima. Data pengganti dan daftar pekerjaan harus disimpan di tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT,
    ADD CONSTRAINT leave_requests_handover_check CHECK (
        status <> 'APPROVED' OR (handover_replacement_id IS NOT NULL AND handover_tasks IS NOT NULL AND handover_tasks <> '')
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dieksekusi tanpa error.
- Status 'AWAITING_HANDOVER' valid untuk dimasukkan ke kolom status pada tabel leave_requests.
- Kolom handover_replacement_id terhubung ke employees(id) sebagai foreign key.
- Status 'APPROVED' gagal disimpan jika handover_replacement_id atau handover_tasks kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk handover plan dan status AWAITING_HANDOVER

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menyediakan migrasi down untuk mengembalikan skema ke migrasi 000002 dengan menghapus constraint handover_check, menghapus kolom handover_tasks dan handover_replacement_id, serta mengembalikan constraint status ke ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki pasangannya berupa migration down agar perubahan skema dapat di-rollback.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_handover_check,
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_replacement_id,
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi setelah migration up.
- Kolom handover_replacement_id dan handover_tasks terhapus dari tabel leave_requests.
- Check constraint status kembali membatasi hanya pada ('SUBMITTED', 'APPROVED', 'REJECTED').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui kueri selectRequest dan tambahkan fungsi SaveHandoverPlan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Memperbarui konstanta query selectRequest dan pemetaan scan pada adapter postgres untuk menyertakan handover_replacement_id dan handover_tasks. Menambahkan method `SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error` yang memperbarui handover_replacement_id, handover_tasks, dan mengubah status dokumen dari 'AWAITING_HANDOVER' menjadi 'APPROVED' secara transaksional bersama pencatatan ke leave_events.

**Alasan:** Diperlukan fungsi penyimpanan pada adapter postgres agar usecase serah terima dapat menyimpan data serah terima dan memfinalisasi cuti ke status APPROVED dengan guard status AWAITING_HANDOVER.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_replacement_id = $3, handover_tasks = $4
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`, 
			req.ID, req.Status, req.HandoverReplacementID, req.HandoverTasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan berhasil mengupdate status ke APPROVED dan menyimpan handover_replacement_id serta handover_tasks bila status saat ini AWAITING_HANDOVER.
- Mengembalikan domain.ErrConflict jika status permintaan bukan AWAITING_HANDOVER atau ID tidak ditemukan.
- Satu baris riwayat dicatat di leave_events dalam transaksi yang sama.
- Query select/scan membaca kolom handover_replacement_id dan handover_tasks dengan benar tanpa merusak pembacaan data eksisting.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui status domain, elemen trace, dan entity LeaveRequest untuk mendukung serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan StatusAwaitingHandover ('AWAITING_HANDOVER'), TraceHandover ('LV-005'), konstanta error ErrReplacementRequired, ErrHandoverTasksRequired, serta kolom HandoverReplacementID dan HandoverTasks pada struct LeaveRequest. Perbarui Decide() agar ketika keputusan adalah DecisionApprove, status berubah menjadi StatusAwaitingHandover (bukan langsung StatusApproved). Tambahkan method SubmitHandover(replacement Employee, tasks string) (LeaveRequest, error) yang memastikan pemohon sendiri yang mengisi, status saat ini adalah StatusAwaitingHandover, pengganti bukan diri sendiri, tugas tidak kosong, dan mengubah status menjadi StatusApproved.

**Alasan:** Sesuai BPMN blok paralel XOR-AND stack (C3) dan penambahan task 'Isi rencana serah terima' (C4), persetujuan manajer mencatat persetujuan namun dokumen menunggu pengisian rencana serah terima oleh karyawan (AWAITING_HANDOVER) sebelum cuti berstatus final (APPROVED).

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-005"

var (
	ErrReplacementRequired   = errors.New("replacement employee is required")
	ErrHandoverTasksRequired = errors.New("handover tasks description is required")
)

type LeaveRequest struct {
	// ... field eksisting
	HandoverReplacementID *string    `json:"handoverReplacementId,omitempty"`
	HandoverTasks         *string    `json:"handoverTasks,omitempty"`
}

func (r LeaveRequest) SubmitHandover(actor Employee, replacement Employee, tasks string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotPending
	}
	if replacement.ID == "" || replacement.ID == r.EmployeeID {
		return LeaveRequest{}, ErrReplacementRequired
	}
	tasks = strings.TrimSpace(tasks)
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverTasksRequired
	}
	next := r
	next.HandoverReplacementID = &replacement.ID
	next.HandoverTasks = &tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingHandover terdefinisi dengan nilai 'AWAITING_HANDOVER'
- Decide dengan DecisionApprove mengubah status menjadi StatusAwaitingHandover
- SubmitHandover menolak jika actor bukan pemilik pengajuan dengan ErrForbidden
- SubmitHandover menolak jika status bukan StatusAwaitingHandover dengan ErrNotPending
- SubmitHandover berhasil menghasilkan LeaveRequest berstatus StatusApproved dengan data handover terisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan implementasikan usecase SubmitHandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store di package application untuk menyertakan method `SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error`. Buat struct HandoverInput dengan field ReplacementID string dan Tasks string. Tambahkan method `SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` pada Service untuk memvalidasi aktor dan pengganti, memanggil domain logic `SubmitHandover`, lalu menyimpannya ke store secara transaksional melalui `Store.SaveHandoverPlan`.

**Alasan:** Menerapkan koordinasi usecase layer untuk cabang paralel serah terima (C4) dan memastikan cabang tersebut menyinkronkan status dokumen hingga disetujui penuh (C3).

```go
type Store interface {
	// ... method eksisting
	SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	replacement, err := s.actor(ctx, in.ReplacementID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	handedOver, err := req.SubmitHandover(actor, replacement, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandoverPlan(ctx, handedOver, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return handedOver, nil
}
```

**Kriteria penerimaan:**

- Service.SubmitHandoverPlan memverifikasi actorID dan replacementID melalui store
- Memanggil domain.SubmitHandover dan mengembalikan error jika aturan bisnis dilanggar
- Menyimpan hasil ke Store.SaveHandoverPlan dengan trace domain.TraceHandover ('LV-005')

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute POST /api/v1/leave-requests/{id}/handover dan implementasikan HTTP handler-nya

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Daftarkan endpoint baru `POST /api/v1/leave-requests/{id}/handover` pada `Register(mux *http.ServeMux)`. Implementasikan fungsi handler `handover(w http.ResponseWriter, r *http.Request)` yang membaca body request sebagai `application.HandoverInput`, memanggil `h.Service.SubmitHandoverPlan`, dan merespons dengan JSON 200 OK berserta payload data pengajuan yang telah terisi serah terima atau merespons error dengan status HTTP yang sesuai via `fail`.

**Alasan:** Menyediakan API HTTP endpoint agar karyawan dapat mengirimkan data rencana serah terima sesuai spesifikasi BPMN pada alur paralel (C3, C4).

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... rute eksisting
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/handover terdaftar di ServeMux
- Request body didekode ke application.HandoverInput dan divalidasi
- Mengembalikan HTTP 200 OK beserta LeaveRequest data saat berhasil
- Mengembalikan error response yang sesuai jika terjadi kesalahan bisnis atau konflik status

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui interface LeaveRequest dan buat fungsi client submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Perbarui tipe TypeScript LeaveRequest untuk menyertakan status 'AWAITING_HANDOVER' serta field opsional handoverReplacementId dan handoverTasks. Buat interface HandoverInput { replacementId: string; tasks: string; } dan ekspor fungsi client `submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest>` yang memanggil endpoint `POST /leave-requests/${id}/handover`.

**Alasan:** Menyediakan kontrak tipe frontend dan fungsi client untuk memanggil endpoint pengisian rencana serah terima yang baru ditambahkan.

```ts
export type LeaveStatus = "SUBMITTED" | "AWAITING_HANDOVER" | "APPROVED" | "REJECTED";

export interface HandoverInput {
  replacementId: string;
  tasks: string;
}

export interface LeaveRequest {
  // ... field eksisting
  status: LeaveStatus;
  handoverReplacementId?: string;
  handoverTasks?: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveStatus mendukung nilai 'AWAITING_HANDOVER'
- submitHandoverPlan mengirimkan method POST dengan body JSON ke /leave-requests/${id}/handover
- Header X-Actor-Id disertakan melalui utilitas api()

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan LeaveHandoverForm dan indikator status progres serah terima di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Mengintegrasikan komponen LeaveHandoverForm ke dalam workspace cuti karyawan serta memperbarui state pengajuan cuti secara reaktif saat serah terima berhasil disubmit. Memastikan karyawan melihat panel serah terima jika ada pengajuan berstatus AWAITING_HANDOVER.

**Alasan:** Sesuai checklist ui.progress untuk C3, pengguna perlu melihat bahwa cabang persetujuan telah tercatat dan cabang rencana serah terima perlu diselesaikan.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam LeaveWorkspace:
  return (
    <main className="leave-page">
      {/* ... header dan actor switcher ... */}
      <div className="leave-grid">
        <div className="leave-grid__sidebar">
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {!manager && (
            <LeaveHandoverForm
              actorId={actorId}
              requests={requests}
              employees={employees}
              onSubmitted={reload}
            />
          )}
        </div>
        <div className="leave-grid__main">
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveList
            title={manager ? "Semua Permintaan Cuti" : "Permintaan Saya"}
            requests={requests}
            showEmployee={manager}
          />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Form serah terima muncul di workspace karyawan jika terdapat cuti dengan status AWAITING_HANDOVER.
- Daftar permintaan cuti menampilkan status 'Menunggu Serah Terima' saat cuti telah disetujui atasan namun belum diisi serah terimanya.
- Setelah rencana serah terima disubmit, reload dipanggil dan status berubah menjadi 'Disetujui'.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Perbarui pemetaan label status permintaan untuk mendukung AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan entri status baru AWAITING_HANDOVER pada objek pemetaan STATUS_LABEL dengan teks 'Menunggu Serah Terima'. Hal ini digunakan oleh komponen daftar dan detail untuk menampilkan status transisi sebelum cuti disahkan.

**Alasan:** Sesuai perubahan C4 dan pembaruan tipe LeaveStatus di lib/api.ts, status AWAITING_HANDOVER memerlukan teks display yang konsisten pada antarmuka pengguna.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan string 'Menunggu Serah Terima'.
- Komponen tabel LeaveList tidak mengalami type error saat me-render status AWAITING_HANDOVER.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen LeaveHandoverForm untuk pengisian rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen form React LeaveHandoverForm yang menerima prop actorId, daftar permintaan cuti yang berstatus AWAITING_HANDOVER milik actor, daftar karyawan (employees), dan callback onSubmitted. Form ini memvalidasi bahwa karyawan pengganti telah dipilih (bukan pemohon sendiri) dan rincian pekerjaan yang diserahkan telah diisi, lalu memanggil fungsi API submitHandoverPlan.

**Alasan:** Implementasi user task 'Isi rencana serah terima' (Karyawan) di mana cuti hanya disahkan setelah karyawan mengisi siapa penggantinya dan tugas apa yang diserahkan.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, APIError, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverFormProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, requests, employees, onSubmitted }: LeaveHandoverFormProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  const [selectedRequestId, setSelectedRequestId] = useState<string>("");
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const activeReq = pending.find((r) => r.id === (selectedRequestId || pending[0]?.id));
  const availableEmployees = employees.filter((e) => e.id !== actorId);

  if (pending.length === 0) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!activeReq) return;
    if (!replacementId) {
      setError("Pilih karyawan pengganti.");
      return;
    }
    if (!tasks.trim()) {
      setError("Rincian pekerjaan yang diserahkan wajib diisi.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, activeReq.id, { replacementId, tasks });
      setTasks("");
      setReplacementId("");
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="leave-card leave-handover" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima</h2>
      <form onSubmit={submit} className="leave-form">
        {pending.length > 1 && (
          <label>
            Pilih Cuti
            <select value={activeReq?.id} onChange={(e) => setSelectedRequestId(e.target.value)}>
              {pending.map((r) => (
                <option key={r.id} value={r.id}>
                  {formatRange(r.startDate, r.endDate)} ({r.days} hari)
                </option>
              ))}
            </select>
          </label>
        )}
        <p className="leave-muted">
          Cuti periode {activeReq ? formatRange(activeReq.startDate, activeReq.endDate) : ""} telah disetujui atasan. Lengkapi rencana serah terima untuk finalisasi cuti.
        </p>
        <label>
          Karyawan Pengganti
          <select required value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
            <option value="">-- Pilih Pengganti --</option>
            {availableEmployees.map((e) => (
              <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
            ))}
          </select>
        </label>
        <label>
          Pekerjaan yang Diserahkan
          <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} placeholder="Tuliskan rincian tugas dan tanggung jawab..." />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-handover__actions">
          <button type="submit" disabled={busy} className="leave-button">
            {busy ? "Menyimpan..." : "Simpan & Finalkan Cuti"}
          </button>
        </div>
      </form>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya pengajuan berstatus 'AWAITING_HANDOVER' milik actorId yang dimunculkan.
- Karyawan pengganti tidak dapat memilih actorId sendiri.
- Pekerjaan yang diserahkan divalidasi tidak boleh kosong.
- Setelah sukses mengirim, fungsi onSubmitted dipanggil dengan data pengajuan yang telah terbarui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Tambahkan gaya CSS untuk form serah terima dan status badge awaiting-handover

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Menambahkan styling untuk form serah terima (.leave-handover, .leave-handover__item) serta varian status badge .leave-status--awaiting_handover menggunakan warna peringatan / pending yang selaras dengan CSS variables yang ada.

**Alasan:** Sesuai checklist style.screen, antarmuka pengisian rencana serah terima memerlukan tata letak rapi dan status badge tersendiri yang konsisten dengan desain sistem yang ada.

```css
.leave-status--awaiting_handover {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-handover__item {
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-handover__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--awaiting_handover memiliki warna teks dan latar yang sesuai token.
- Komponen form serah terima memiliki layout yang proporsional di dalam grid workspace.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui unit test TestTraceFollowsTheBranch dan TestApproveRecordsTheDecision untuk mencerminkan status AWAITING_HANDOVER

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui pengujian TestApproveRecordsTheDecision agar memverifikasi bahwa pemanggilan Decide() dengan DecisionApprove mengubah status pengajuan cuti menjadi StatusAwaitingHandover ('AWAITING_HANDOVER') bukan lagi langsung StatusApproved. Tambahkan pengujian domain SubmitHandover() untuk memastikan transisi dari StatusAwaitingHandover ke StatusApproved berhasil saat data serah terima valid, dan menolak jika status bukan AWAITING_HANDOVER, aktor bukan pemohon, atau pengganti tidak valid.

**Alasan:** Sesuai perubahan C3 dan C4, persetujuan oleh atasan memicu pemisahan paralel di mana status menunggu serah terima sebelum berstatus disetujui penuh.

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	got, err := Decide(pending, budi, DecisionApprove, "", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusAwaitingHandover || got.ReviewerID != budi.ID || got.DecidedAt == nil || !got.DecidedAt.Equal(now) {
		t.Fatalf("unexpected request: %+v", got)
	}
	if pending.Status != StatusSubmitted {
		t.Fatal("Decide must not change the request it was given")
	}
}

func TestSubmitHandoverValidatesActorAndStatus(t *testing.T) {
	approvedReq, _ := Decide(pending, budi, DecisionApprove, "", now)
	_, err := approvedReq.SubmitHandover(dimas, dimas, "Tasks")
	if !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	finished, err := approvedReq.SubmitHandover(rina, dimas, "Task list")
	if err != nil || finished.Status != StatusApproved || *finished.HandoverReplacementID != dimas.ID {
		t.Fatalf("submit handover failed: %v, %+v", err, finished)
	}
}
```

**Kriteria penerimaan:**

- Decide dengan DecisionApprove menghasilkan pengajuan dengan status StatusAwaitingHandover.
- SubmitHandover mengembalikan status StatusApproved ketika aktor adalah rina dan pengganti adalah dimas beserta rincian tugas.
- SubmitHandover mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan cuti.
- SubmitHandover mengembalikan ErrNotPending jika status pengajuan bukan StatusAwaitingHandover.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S13. Perbarui pengujian UI LeaveReviewPanel saat atasan menyetujui pengajuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui mock approveLeaveRequest pada LeaveReviewPanel test agar mengembalikan status 'AWAITING_HANDOVER' (bukan lagi 'APPROVED') sesuai pembaruan kontrak response use case setelah pembentukan blok paralel XOR-AND.

**Alasan:** Ketika atasan menyetujui, alur masuk ke blok paralel dan pengajuan berstatus 'AWAITING_HANDOVER' menunggu pengisian serah terima oleh karyawan.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_HANDOVER" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian LeaveReviewPanel berjalan sukses dengan nilai kembalian mock status 'AWAITING_HANDOVER'.
- Pemanggilan api.approveLeaveRequest menerima parameter actorId dan requestId yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S14. Sesuaikan ekspektasi status pengujian TestSubmitThenApprove ke AWAITING_HANDOVER

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Modifikasi fungsi pengujian TestSubmitThenApprove pada handler_test.go agar memeriksa bahwa response dari pemanggilan endpoint POST /api/v1/leave-requests/{id}/approve menghasilkan data dengan status 'AWAITING_HANDOVER'.

**Alasan:** Perubahan C3 memodifikasi hasil langsung dari aksi persetujuan atasan menjadi menunggu penyelesaian cabang serah terima di blok paralel.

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
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi respons status HTTP 200 OK dengan status 'AWAITING_HANDOVER'.
- Event log di store tetap mencatat trace LV-003 pada persetujuan atasan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian SubmitHandoverPlan pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui status ekspektasi persetujuan di TestReviewRecordsTheBranchTask dari StatusApproved menjadi StatusAwaitingHandover. Tambahkan pengujian baru TestSubmitHandoverPlan untuk memvalidasi pemanggilan SubmitHandoverPlan berhasil mengubah status menjadi StatusApproved dan mencatat trace LV-005 ke Store, serta gagal jika dilakukan oleh pihak selain pemohon cuti.

**Alasan:** Memastikan alur usecase serah terima (C4) tervalidasi dan mencatat trace event LV-005 saat transisi final persetujuan.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	handedOver, err := svc.SubmitHandoverPlan(context.Background(), "e-rina", created.ID, HandoverInput{
		ReplacementID: "e-dimas",
		Tasks:         "Briefing handover project X",
	})
	if err != nil {
		t.Fatalf("unexpected handover error: %v", err)
	}
	if handedOver.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED, got %s", handedOver.Status)
	}
	if store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want trace %s, got %s", domain.TraceHandover, store.Log[2].Trace)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dengan status 'AWAITING_HANDOVER' untuk kasus DecisionApprove.
- TestSubmitHandoverPlan memverifikasi pengajuan beralih ke 'APPROVED' dan event trace 'LV-005' tercatat pada store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S16. Tambahkan skenario pengujian endpoint serah terima pada TestErrorsMapToStatusAndCode dan TestHandoverSuccess

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Tambahkan test case kegagalan HTTP serah terima (karyawan pengganti kosong, deskripsi tugas kosong, aktor bukan pemilik pengajuan) ke TestErrorsMapToStatusAndCode, serta buat fungsi pengujian TestHandoverSuccess untuk memvalidasi alur sukses POST /api/v1/leave-requests/{id}/handover.

**Alasan:** Memvalidasi pemetaan kode status HTTP dan format respons JSON untuk rute API baru serah terima.

```go
func TestHandoverSuccess(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	bodyJSON := `{"replacementId":"e-dimas","tasks":"Handover support tiket"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", bodyJSON)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover merespons 200 OK dengan status 'APPROVED' saat input valid.
- Endpoint merespons 403 FORBIDDEN bila dipanggil oleh aktor selain pemohon cuti.
- Endpoint merespons 422 UNPROCESSABLE_ENTITY bila replacementId atau tasks kosong.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Buat file pengujian baru leave-handover-form.test.tsx untuk memvalidasi rendering form serah terima saat terdapat pengajuan berstatus 'AWAITING_HANDOVER', pencegahan submit ketika pengganti atau tugas belum dipilih/diisi, serta pemanggilan API submitHandoverPlan dengan parameter yang sesuai saat form disubmit.

**Alasan:** Menguji interaktivitas, validasi form di sisi klien, dan integrasi API pada komponen UI baru untuk tugas pengisian serah terima.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const pendingHandover: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders form and submits handover successfully", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...pendingHandover, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" requests={[pendingHandover]} employees={employees} onSubmitted={onSubmitted} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Delegasi tiket harian");
    await userEvent.click(screen.getByRole("button", { name: /kirim|simpan|serahkan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Delegasi tiket harian" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm tidak merender apa pun jika tidak ada pengajuan berstatus 'AWAITING_HANDOVER' milik actorId.
- Komponen menampilkan peringatan validasi jika rincian pekerjaan atau karyawan pengganti tidak diisi.
- Memanggil submitHandoverPlan dengan argumen yang benar ketika formulir disubmit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Guard status untuk pengajuan cuti yang menunggu peninjauan manajer sudah ada pada domain.Decide (StatusSubmitted) dan perubahan C1 hanya menambahkan cabang luaran 'Disetujui' yang sudah didukung oleh guard eksisting.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan alur peninjauan 'Setujui' (Disetujui) sudah diimplementasikan di antarmuka LeaveReviewPanel dan ReviewItem.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' untuk pilihan 'Disetujui' sudah didukung penuh oleh endpoint POST /api/v1/leave-requests/{id}/approve dan tipe domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk percabangan 'Disetujui' sudah diimplementasikan di service.Review dan domain.Decide yang menangani kasus domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan ('Disetujui') sudah tercakup secara menyeluruh dalam backend (TestReviewRecordsTheBranchTask) dan frontend (LeaveReviewPanel tests).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S17)

## Asumsi

- Perubahan alur berikutnya dalam parallel block XOR-AND stack (seperti penambahan task 'Isi rencana serah terima' dan penyesuaian status final cuti) ditangani dalam perubahan C2, C3, dan C4.
- Status transisi seperti AWAITING_HANDOVER digunakan saat cabang 'Catat cuti disetujui' selesai namun rencana serah terima masih berlangsung sebelum status menjadi APPROVED.
- Karyawan hanya dapat mengisi rencana serah terima jika permohonan cutinya telah disetujui pada tahap peninjauan atasan.

## Risiko

- Apakah karyawan pengganti (handover_replacement_id) boleh berupa atasan atau harus berstatus sesama employee? Aturan validasi role pengganti belum dispesifikasikan di BPMN/kontrak.
- Apakah ada batas waktu (SLA/timeout) bagi karyawan untuk mengisi rencana serah terima setelah permohonan disetujui atasan sebelum permohonan dibatalkan otomatis? Diagram BPMN belum mendefinisikan boundary timer event.
- Potensi pengajuan cuti menggantung tanpa batas waktu jika karyawan tidak pernah mengisi formulir rencana serah terima setelah cuti disetujui oleh atasan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-handover`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 79694 tokens · 96 s
