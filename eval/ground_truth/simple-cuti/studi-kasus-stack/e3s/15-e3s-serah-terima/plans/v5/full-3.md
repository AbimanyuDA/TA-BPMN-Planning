# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:08 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti untuk mendukung blok paralel XOR-AND saat cuti disetujui. Setelah atasan menyetujui permohonan, status beralih menjadi AWAITING_HANDOVER sehingga pemohon harus mengisi rencana serah terima tugas dan pengganti sebelum cuti berstatus APPROVED secara final. Perubahan mencakup migrasi database skema baru, pembaruan domain dan use case backend, endpoint HTTP baru, komponen formulir serah terima di frontend, serta rangkaian pengujian unit/integrasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah karyawan pengganti perlu memberikan konfirmasi/persetujuan atas rencana serah terima yang ditugaskan kepadanya sebelum cuti dinyatakan final?
- **Perlu dikonfirmasi**: Bagaimana jika karyawan tidak kunjung mengisi rencana serah terima hingga tanggal mulai cuti tiba?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S12, S13 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom serah terima dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_add_handover_and_status.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Membuat migrasi 000003 untuk menambahkan status baru 'AWAITING_HANDOVER' pada batasan CHECK tabel leave_requests, serta menambahkan kolom handover_to (TEXT REFERENCES employees(id)), handover_tasks (TEXT), dan handover_submitted_at (TIMESTAMPTZ). Tambahkan juga CHECK constraint agar ketika status bernilai 'APPROVED', kolom handover_to dan handover_tasks tidak boleh bernilai NULL.

**Alasan:** Sesuai BPMN, setelah keputusan 'setujui' alur masuk ke blok paralel di mana karyawan harus mengisi rencana serah terima sebelum cuti berstatus final 'APPROVED'. Status perantara AWAITING_HANDOVER dan kolom data serah terima dibutuhkan untuk sinkronisasi blok paralel ini.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT,
    ADD COLUMN handover_submitted_at TIMESTAMPTZ;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_handover_check
    CHECK (status <> 'APPROVED' OR (handover_to IS NOT NULL AND handover_tasks IS NOT NULL AND handover_tasks <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_handover_and_status.up.sql berhasil dieksekusi tanpa galat pada PostgreSQL.
- Kolom status pada tabel leave_requests menerima nilai 'AWAITING_HANDOVER'.
- Penyimpanan baris berstatus 'APPROVED' ditolak oleh PostgreSQL jika handover_to atau handover_tasks bernilai NULL atau kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk penambahan serah terima dan status

**CREATE** `backend/migrations/000003_add_handover_and_status.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Membuat file rollback down migrasi untuk membatalkan penambahan kolom handover_to, handover_tasks, handover_submitted_at serta mengembalikan CHECK constraint status ke nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap skrip migrasi up pada proyek ini selalu disertai skrip down yang bersesuaian untuk mendukung rollback yang aman.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_handover_check;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_submitted_at;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_tasks;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_to;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_handover_and_status.down.sql berhasil dieksekusi tanpa galat dan mengembalikan skema leave_requests ke versi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store Postgres untuk mendukung penyimpanan serah terima dan penyelesaian cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Perbarui fungsi scan dan query SELECT pada store.go untuk membaca kolom baru (handover_to, handover_tasks, handover_submitted_at). Tambahkan method SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error pada struct Store. Method ini menjalankan UPDATE pada leave_requests dengan kondisi WHERE id = $1 AND status = 'AWAITING_HANDOVER' dan mengubah status menjadi 'APPROVED', mengisi handover_to, handover_tasks, serta handover_submitted_at, lalu mencatat event ke tabel leave_events dalam satu transaksi transaksi pgx.

**Alasan:** Mendukung operasi penyimpanan rencana serah terima oleh karyawan dan sinkronisasi status akhir menjadi APPROVED seperti yang disyaratkan oleh BPMN C3 dan C4.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_to = $3, handover_tasks = $4, handover_submitted_at = $5
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.Status, req.HandoverTo, req.HandoverTasks, req.HandoverSubmittedAt)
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

- Method SaveHandoverPlan berhasil memperbarui data handover dan mengubah status menjadi APPROVED ketika status awal adalah AWAITING_HANDOVER.
- Mengembalikan domain.ErrConflict jika permintaan cuti tidak dalam status AWAITING_HANDOVER atau ID tidak ditemukan.
- Mencatat rekaman event baru ke tabel leave_events di dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambah status AWAITING_HANDOVER, field serah terima, dan validasi domain rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui domain leave_request.go:
1. Tambahkan konstanta StatusAwaitingHandover Status = "AWAITING_HANDOVER" dan konstanta trace TraceHandover = "LV-005".
2. Tambahkan kolom HandoverTo *string, HandoverTasks *string, dan HandoverSubmittedAt *time.Time pada struct LeaveRequest.
3. Definisikan error domain baru: ErrHandoverRequired, ErrInvalidHandover, ErrNotApplicant.
4. Ubah logika Decide(): ketika keputusan bernilai DecisionApprove, ubah status ke StatusAwaitingHandover (bukan langsung StatusApproved) karena proses memasuki blok paralel di mana cuti hanya final disetujui setelah rencana serah terima diisi.
5. Tambahkan fungsi domain SubmitHandover(req LeaveRequest, actor Employee, handoverTo string, handoverTasks string, now time.Time) (LeaveRequest, error) yang memastikan aktor adalah pemohon pengajuan (req.EmployeeID == actor.ID), status saat ini StatusAwaitingHandover, serta handoverTo dan handoverTasks tidak kosong, lalu mengembalikan LeaveRequest dengan status StatusApproved.

**Alasan:** Sesuai aturan BPMN pada C3 dan C4, setelah disetujui atasan, alur masuk ke blok paralel XOR-AND yang mewajibkan pengisian rencana serah terima sebelum pengajuan disetujui secara final.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-005"

var (
	ErrHandoverRequired = errors.New("rencana serah terima wajib diisi")
	ErrInvalidHandover  = errors.New("pengganti dan pekerjaan serah terima tidak boleh kosong")
	ErrNotApplicant     = errors.New("hanya pemohon cuti yang dapat mengisi serah terima")
)

func (r LeaveRequest) SubmitHandover(actor Employee, handoverTo, tasks string, now time.Time) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrNotApplicant
	}
	if r.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrConflict
	}
	handoverTo = strings.TrimSpace(handoverTo)
	tasks = strings.TrimSpace(tasks)
	if handoverTo == "" || tasks == "" {
		return LeaveRequest{}, ErrInvalidHandover
	}
	next := r
	next.Status = StatusApproved
	next.HandoverTo = &handoverTo
	next.HandoverTasks = &tasks
	next.HandoverSubmittedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- Status StatusAwaitingHandover dan konstanta TraceHandover tersedia di domain.
- Decide dengan DecisionApprove mengubah status pengajuan menjadi StatusAwaitingHandover.
- SubmitHandover menolak jika aktor bukan pemilik pengajuan dengan ErrNotApplicant.
- SubmitHandover menolak jika status saat ini bukan StatusAwaitingHandover dengan ErrConflict.
- SubmitHandover menolak jika handoverTo atau handoverTasks kosong dengan ErrInvalidHandover.
- SubmitHandover mengubah status pengajuan menjadi StatusApproved.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

1. Pada interface Store di service.go, tambahkan method SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error sesuai implementasi di postgres store.
2. Definisikan struct HandoverInput dengan field HandoverTo string (`json:"handoverTo"`) dan HandoverTasks string (`json:"handoverTasks"`).
3. Buat method (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) yang mengambil data aktor dan pengajuan dari s.Store, memanggil domain method SubmitHandover, dan menyimpannya melalui s.Store.SaveHandoverPlan(ctx, updated, domain.TraceHandover).

**Alasan:** Menjalankan business logic rencana serah terima pada layer usecase sesuai kontrak BPMN dan menghubungkannya dengan persistensi store.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type HandoverInput struct {
	HandoverTo    string `json:"handoverTo"`
	HandoverTasks string `json:"handoverTasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.HandoverTo, in.HandoverTasks, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandoverPlan(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Interface Store mencakup method SaveHandoverPlan.
- Struct HandoverInput didefinisikan dengan tag JSON yang sesuai.
- SubmitHandover memvalidasi aktor dan delegasi logika domain lalu menyimpan perubahan melalui SaveHandoverPlan.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan endpoint POST /api/v1/leave-requests/{id}/handover dan pemetaan error fail

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

1. Pada Handler.Register, daftarkan rute mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover) (LV-005).
2. Buat method h.submitHandover(w http.ResponseWriter, r *http.Request) yang membaca payload application.HandoverInput via decode(w, r, &in), memanggil h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in), dan mengembalikan HTTP 200 dengan data pengajuan yang telah diperbarui.
3. Perbarui fungsi fail(w http.ResponseWriter, r *http.Request, err error) untuk memetakan domain.ErrNotApplicant ke StatusForbidden ("FORBIDDEN"), domain.ErrInvalidHandover ke StatusUnprocessableEntity ("INVALID_HANDOVER"), dan domain.ErrConflict ke StatusConflict ("CONFLICT").

**Alasan:** Mengekspos endpoint HTTP untuk karyawan mengisi rencana serah terima dan memetakan error domain ke status serta kode error JSON.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover)
}

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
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

// Pada fail():
// case errors.Is(err, domain.ErrNotApplicant):
//     http.Error(w, ...)
// case errors.Is(err, domain.ErrInvalidHandover):
//     writeError(w, http.StatusUnprocessableEntity, "INVALID_HANDOVER", err.Error())
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/handover terdaftar pada mux Handler.
- Request POST ke endpoint handover mengekstrak actor header dan ID path dengan benar.
- Error domain.ErrInvalidHandover mengembalikan HTTP status 422 dengan code INVALID_HANDOVER.
- Error domain.ErrNotApplicant mengembalikan HTTP status 403 dengan code FORBIDDEN.
- Error domain.ErrConflict mengembalikan HTTP status 409 dengan code CONFLICT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan tipe HandoverPlanInput dan fungsi client submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

1. Tambahkan field handoverTo?: string | null, handoverTasks?: string | null, handoverSubmittedAt?: string | null pada tipe LeaveRequest.
2. Definisikan interface HandoverPlanInput dengan field handoverTo: string dan handoverTasks: string.
3. Tambahkan fungsi API export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> yang memanggil api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify(input) }).

**Alasan:** Menyediakan pemanggilan HTTP client dari frontend untuk mengirim rencana serah terima.

```tsx
export interface HandoverPlanInput {
  handoverTo: string;
  handoverTasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  input: HandoverPlanInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe HandoverPlanInput dan field serah terima di LeaveRequest tersedia pada api.ts.
- Fungsi submitHandoverPlan memanggil endpoint POST /api/v1/leave-requests/{id}/handover dengan payload JSON dan header aktor yang tepat.

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Buat komponen formulir rencana serah terima untuk karyawan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Membuat komponen LeaveHandoverForm yang menerima prop actorId, employees (daftar karyawan untuk opsi pengganti), requests (pengajuan cuti), dan callback onSubmitted(updated: LeaveRequest). Komponen memfilter requests milik pemohon (r.employeeId === actorId) yang berstatus 'AWAITING_HANDOVER'. Menampilkan item form untuk setiap pengajuan yang memerlukan serah terima dengan input select karyawan pengganti (mengecualikan actorId) dan textarea pekerjaan yang diserahkan. Saat disubmit, memanggil submitHandoverPlan dari @/lib/api. Menampilkan pesan error bila pengisian gagal atau validasi tidak terpenuhi.

**Alasan:** Sesuai C3 (STACK_FORMED ui.progress) dan C4 (ACTIVITY_ADDED ui.screen), pengguna perlu melihat item yang menuntut pengisian serah terima dan mengisi pengganti serta rincian pekerjaan sebelum cuti menjadi final disetujui.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { APIError, submitHandoverPlan, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverFormProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onSubmitted: (req: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, employees, requests, onSubmitted }: LeaveHandoverFormProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  if (pending.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Isi rencana serah terima</h2>
      <ul className="leave-handover">
        {pending.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}

function HandoverItem({
  actorId,
  request,
  employees,
  onSubmitted,
}: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (req: LeaveRequest) => void }) {
  const [handoverTo, setHandoverTo] = useState("");
  const [handoverTasks, setHandoverTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!handoverTo || !handoverTasks.trim()) {
      setError("Pengganti dan pekerjaan serah terima wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { handoverTo, handoverTasks: handoverTasks.trim() });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  const colleagues = employees.filter((e) => e.id !== actorId);
  return (
    <li className="leave-handover__item">
      <div>
        <p className="leave-review__who">{formatRange(request.startDate, request.endDate)} · {request.days} hari</p>
        <p className="leave-muted">{request.reason}</p>
      </div>
      <form onSubmit={submit}>
        <label>
          Diserahkan kepada
          <select required value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)}>
            <option value="">Pilih rekan kerja pengganti</option>
            {colleagues.map((c) => (<option key={c.id} value={c.id}>{c.name}</option>))}
          </select>
        </label>
        <label>
          Pekerjaan yang diserahkan
          <textarea rows={3} required value={handoverTasks} onChange={(e) => setHandoverTasks(e.target.value)} placeholder="Rincian tugas dan tanggung jawab selama cuti..." />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <button type="submit" disabled={busy} className="leave-btn-primary">{busy ? "Menyimpan..." : "Kirim Rencana Serah Terima"}</button>
      </form>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Formulir serah terima hanya muncul untuk pengajuan pemohon yang berstatus AWAITING_HANDOVER
- Pilihan rekan kerja pengganti tidak menampilkan nama pemohon sendiri
- Pengiriman form berhasil memanggil API submitHandoverPlan dan menjalankan callback onSubmitted
- Validasi input kosong menampilkan pesan error

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Integrasikan LeaveHandoverForm ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Mengimpor dan merender komponen LeaveHandoverForm di dalam LeaveWorkspace di bawah LeaveRequestForm untuk aktor bertipe karyawan (non-manager). Meneruskan daftar employees, requests, serta handler reload/update saat formulir serah terima berhasil disubmit. Dengan demikian pemohon cuti dapat langsung melihat dan mengisi rencana serah terima setelah cuti disetujui atasan.

**Alasan:** Sesuai alur BPMN, setelah atasan menyetujui pengajuan, karyawan pada workspace /cuti harus disajikan antarmuka 'Isi rencana serah terima' untuk menyelesaikan cabang paralel XOR-AND stack.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam return LeaveWorkspace pada kolom kiri formulir karyawan:
// <div className="leave-grid">
//   <aside className="leave-sidebar">
//     {!manager && (
//       <>
//         <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
//         <LeaveHandoverForm actorId={actorId} employees={employees} requests={requests} onSubmitted={reload} />
//       </>
//     )}
//     {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
//   </aside>
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm ditampilkan di workspace karyawan ketika terdapat cuti berstatus AWAITING_HANDOVER
- Daftar permohonan dimuat ulang setelah pengisian rencana serah terima berhasil disubmit

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui pemetaan STATUS_LABEL untuk mendukung status AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan entri status baru AWAITING_HANDOVER pada objek STATUS_LABEL di frontend/features/leave/status.ts dengan teks 'Menunggu Serah Terima'. Hal ini digunakan oleh komponen daftar cuti (LeaveList) dan indikator status lainnya agar status pengajuan yang telah disetujui atasan namun masih menunggu rencana serah terima ditampilkan dengan label yang tepat.

**Alasan:** Sesuai keputusan C4 checklist ui.status_label dan perubahan status pada backend/migrations/000003_add_handover_and_status.up.sql, pengajuan yang disetujui atasan masuk ke status AWAITING_HANDOVER sebelum rencana serah terima diisi oleh pemohon.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL["AWAITING_HANDOVER"] mengembalikan teks 'Menunggu Serah Terima'
- TypeScript tidak menghasilkan type check error saat menerima LeaveStatus 'AWAITING_HANDOVER'

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya CSS untuk form serah terima dan status badge AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10

Menambahkan kelas CSS .leave-status--awaiting_handover pada leave.css dengan memanfaatkan token warna peringatan/pending yang ada (--color-pending dan --color-pending-bg). Menambahkan juga kelas kontainer dan elemen form serah terima (.leave-handover, .leave-handover__item, .leave-handover__actions) agar konsisten dengan gaya kartu (.leave-card, .leave-review__item) yang sudah ada di leave.css.

**Alasan:** Sesuai keputusan C4 checklist style.screen, diperlukan styling CSS untuk LeaveHandoverForm dan status badge baru 'Menunggu Serah Terima' dengan memanfaatkan CSS variables di globals.css.

```css
.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 16px;
}

.leave-handover__item {
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 12px;
}

.leave-handover__item form {
  display: grid;
  gap: 12px;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--awaiting_handover memiliki warna teks --color-pending dan latar --color-pending-bg
- Elemen form dan kartu serah terima tertata rapi sesuai spesifikasi grid dan border token

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui TestSubmitThenApprove dan tambahkan pengujian endpoint handover di handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8, S9

Perbarui pengujian TestSubmitThenApprove di handler_test.go untuk mencerminkan bahwa persetujuan atasan sekarang mengubah status menjadi AWAITING_HANDOVER (bukan APPROVED langsung). Lanjutkan alur dengan memanggil POST /api/v1/leave-requests/{id}/handover oleh pemohon (e-rina) dengan data pengganti dan tugas serah terima, lalu verifikasi respons berstatus HTTP 200, status pengajuan menjadi APPROVED, dan event log mencatat trace LV-005. Tambahkan juga kasus uji penolakan jika serah terima diisi oleh bukan pemohon (HTTP 403 FORBIDDEN) atau input tidak lengkap (HTTP 422 INVALID_HANDOVER).

**Alasan:** Sesuai perubahan C3 dan C4, persetujuan kini bercabang paralel dengan rencana serah terima dan status cuti menunggu pengisian serah terima (AWAITING_HANDOVER) sebelum final (APPROVED). Pengujian handler baseline (E18, E7) perlu disesuaikan dengan transisi status baru ini.

```go
func TestSubmitThenApproveAndHandover(t *testing.T) {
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

	handoverPayload := `{"handoverTo":"e-dimas","handoverTasks":"Mengerjakan tiket bug"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverPayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-005" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi bahwa POST /approve menghasilkan status 'AWAITING_HANDOVER'.
- Pemanggilan POST /handover dengan payload sah oleh pemohon mengembalikan HTTP 200 dan status 'APPROVED'.
- Store log mencatat event trace 'LV-005' setelah serah terima disubmit.
- Semua pengujian pada handler_test.go lulus (go test ./backend/internal/leave/adapter/http/...).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S13. Buat komponen test untuk LeaveHandoverForm di leave-handover-form.test.tsx

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S11

Buat suite pengujian Vitest untuk komponen LeaveHandoverForm menggunakan @testing-library/react dan userEvent mengikuti pola di leave-review-panel.test.tsx dan leave-request-form.test.tsx: (1) memastikan komponen hanya menampilkan pengajuan milik aktor yang berstatus 'AWAITING_HANDOVER' dan tidak merender form jika tidak ada pengajuan yang sesuai; (2) memastikan dropdown pengganti tidak menyertakan aktor pemohon itu sendiri; (3) memvalidasi bahwa submit dicegah dengan menampilkan pesan error validasi ketika pengganti atau tugas kosong; (4) memverifikasi bahwa pemanggilan submit yang valid memanggil api.submitHandoverPlan dengan parameter (actorId, requestId, { handoverTo, handoverTasks }) dan memanggil callback onSubmitted.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] dan C3, formulir rencana serah terima adalah komponen UI baru yang harus diuji perilakunya: apa yang ditampilkan kepada karyawan pemohon dan apa yang dikirim ke API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];
const pendingHandover: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara keluarga", status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders handover form only for actor's AWAITING_HANDOVER requests", () => {
    render(<LeaveHandoverForm actorId="e-rina" employees={employees} requests={[pendingHandover]} onSubmitted={vi.fn()} />);
    expect(screen.getByRole("heading", { name: /Isi rencana serah terima/i })).toBeInTheDocument();
  });

  it("submits handover plan with actor and input values", async () => {
    const spy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...pendingHandover, status: "APPROVED" });
    const onSubmitted = vi.fn();
    const user = userEvent.setup();
    render(<LeaveHandoverForm actorId="e-rina" employees={employees} requests={[pendingHandover]} onSubmitted={onSubmitted} />);

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox", { name: /Pekerjaan/i }), "Handle deployment");
    await user.click(screen.getByRole("button", { name: /Kirim rencana serah terima/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { handoverTo: "e-dimas", handoverTasks: "Handle deployment" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHandoverForm tidak merender elemen apa pun bila tidak ada pengajuan berstatus AWAITING_HANDOVER milik aktor.
- Komponen menampilkan form pengisian rencana serah terima saat ada pengajuan yang membutuhkan.
- Submit berhasil memanggil api.submitHandoverPlan dan callback onSubmitted.
- Validasi input kosong menampilkan pesan kesalahan dan tidak memanggil API.
- Pengujian Vitest pada frontend/features/leave/leave-handover-form.test.tsx lulus tanpa error.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S14. Perbarui TestReviewRecordsTheBranchTask dan tambahkan TestSubmitHandoverPlan di service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui TestReviewRecordsTheBranchTask di service_test.go agar ekspektasi status saat persetujuan adalah domain.StatusAwaitingHandover. Tambahkan unit test baru TestSubmitHandoverPlan di service_test.go untuk menguji implementasi Service.SubmitHandover: (1) verifikasi alur sukses di mana pemohon cuti mengisi handoverTo dan handoverTasks pada pengajuan berstatus AWAITING_HANDOVER, status berubah menjadi StatusApproved, dan event trace domain.TraceHandover ('LV-005') dicatat; (2) verifikasi penolakan domain.ErrNotApplicant bila aktor bukan pemohon cuti; (3) verifikasi penolakan domain.ErrInvalidHandover bila handoverTo atau handoverTasks kosong; (4) verifikasi penolakan domain.ErrConflict bila status pengajuan bukan AWAITING_HANDOVER.

**Alasan:** Sesuai keputusan analis dan aturan bisnis C4, rencana serah terima memastikan pemohon yang mengisi, data pengganti dan tugas wajib ada, serta status transisi ke status final (StatusApproved) setelah rencana diisi.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	hIn := HandoverInput{HandoverTo: "e-dimas", HandoverTasks: "Kawal rilis sprint"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, hIn)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.Status != domain.StatusApproved || *updated.HandoverTo != "e-dimas" {
		t.Fatalf("unexpected status/handoverTo: %+v", updated)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("expected trace %s, got %+v", domain.TraceHandover, store.Log)
	}

	// Non-applicant forbidden
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", created.ID, hIn)
	if !errors.Is(err, domain.ErrNotApplicant) {
		t.Fatalf("want ErrNotApplicant, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memastikan bahwa DecisionApprove menghasilkan status StatusAwaitingHandover.
- TestSubmitHandoverPlan berhasil memverifikasi pengisian rencana serah terima oleh pemohon dan mencatat trace domain.TraceHandover ('LV-005').
- Pengujian memverifikasi bahwa pengisian oleh orang lain mengembalikan domain.ErrNotApplicant.
- Pengujian memverifikasi bahwa input kosong mengembalikan domain.ErrInvalidHandover.
- Semua pengujian pada service_test.go lulus (go test ./backend/internal/leave/application/...).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Guard untuk transisi persetujuan (status SUBMITTED, pengecekan peran manajer, dan larangan meninjau diri sendiri) sudah terimplementasi pada fungsi domain.Decide dan tidak memerlukan perubahan struktur guard baru untuk keluaran ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Tombol/opsi keputusan 'Setujui' sudah tersedia pada LeaveReviewPanel di antarmuka baseline.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait sudah didukung penuh pada HTTP handler dan domain.Decision.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk keputusan disetujui (DecisionApprove) sudah diimplementasikan di domain.Decide dan Service.Review baseline; pemisahan dan orkestrasi cabang paralel lanjutan (stack XOR-AND) ditangani pada perubahan C2, C3, dan C4.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang persetujuan (DecisionApprove) sudah ada pada handler_test.go, service_test.go, dan leave-review-panel.test.tsx.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S13)

## Asumsi

- Cabang persetujuan mengarah ke stack paralel XOR-AND yang implementasi status peralihannya serta task paralel tambahannya dikelola oleh perubahan terkait (C2, C3, C4).
- Persetujuan atasan ('Catat cuti disetujui') langsung tercatat di sistem saat atasan menyetujui, sementara status pengajuan cuti berpindah ke status menunggu serah terima sebelum berstatus final APPROVED.
- Pengganti pekerjaan (handover_to) dipilih dari daftar karyawan yang sudah ada dalam sistem.
- Status cuti setelah disetujui atasan beralih ke status perantara (misalnya HANDOVER_PENDING) sebelum karyawan menyelesaikan pengisian rencana serah terima hingga mencapai status akhir disetujui (APPROVED).

## Risiko

- Apakah karyawan pengganti (handover_to) harus memiliki peran tertentu atau dilarang menunjuk diri sendiri belum ditentukan secara spesifik dalam BPMN.
- Apakah atasan dapat melihat rincian serah terima (handover_to dan handover_tasks) pada daftar rekap permohonan karyawan setelah pengajuan disetujui final?

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-handover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 81257 tokens · 99 s
