# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:12 UTC

## Ringkasan

Rencana ini mengimplementasikan alur percabangan paralel persetujuan cuti dengan menambahkan status antara AWAITING_HANDOVER saat atasan menyetujui, serta mengharuskan pemohon mengisi rencana serah terima tugas sebelum status cuti difinalisasi menjadi APPROVED.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah rekan kerja yang ditunjuk sebagai pengganti serah terima harus memberikan konfirmasi/persetujuan atas tugas yang diserahkan sebelum cuti benar-benar final, atau cukup dicatat oleh pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S2, S3 | S1, S4, S5, S6 | S7, S8 | S12, S13, S14 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S9, S10, S11 | S15, S16, S17 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom serah terima dan perbarui check constraint status cuti

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat migrasi SQL baru untuk menambahkan status 'AWAITING_HANDOVER' pada check constraint status tabel leave_requests, serta menambahkan kolom handover_replacement_id (merujuk ke employees.id) dan handover_tasks (TEXT). Tambahkan juga check constraint bahwa saat status = 'APPROVED', handover_replacement_id dan handover_tasks tidak boleh null atau kosong.

**Alasan:** Diagram versi baru mensyaratkan 'Isi rencana serah terima' sebagai cabang paralel setelah cuti disetujui, di mana cuti baru final (APPROVED) setelah rencana serah terima diisi. Sesuai E13 dan catatan BPMN, status perantara AWAITING_HANDOVER dan kolom data serah terima dibutuhkan di tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_handover_check
    CHECK (status <> 'APPROVED' OR (handover_replacement_id IS NOT NULL AND handover_tasks <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Status 'AWAITING_HANDOVER' valid untuk dimasukkan ke tabel leave_requests.
- Kolom handover_replacement_id dan handover_tasks dapat diisi dan foreign key ke employees(id) tervalidasi.
- Constraint mencegah record berstatus 'APPROVED' memiliki handover_replacement_id NULL atau handover_tasks kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Rollback kolom serah terima dan status check constraint

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat script rollback migrasi untuk menghapus constraint handover_check, menghapus kolom handover_replacement_id dan handover_tasks, serta mengembalikan constraint status ke ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Mengikuti konvensi migrasi proyek yang selalu menyertakan file .down.sql untuk setiap .up.sql (seperti pada 000001 dan 000002).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_handover_check,
    DROP COLUMN IF EXISTS handover_replacement_id,
    DROP COLUMN IF EXISTS handover_tasks;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql berhasil dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui Store untuk mendukung penyimpanan serah terima dan query kolom serah terima

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Perbarui fungsi scan/query pemanggilan domain.LeaveRequest agar memetakan handover_replacement_id dan handover_tasks. Tambahkan method SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error pada Store yang mengeksekusi UPDATE leave_requests SET handover_replacement_id = $2, handover_tasks = $3, status = 'APPROVED' WHERE id::text = $1 AND status = 'AWAITING_HANDOVER' di dalam transaksi bersama pencatatan event ke leave_events. Perbarui juga SaveDecision agar ketika keputusan atasan adalah 'approve', status yang disimpan adalah 'AWAITING_HANDOVER'.

**Alasan:** Sesuai alur BPMN, 'Catat cuti disetujui' menempatkan permintaan pada status menunggu serah terima ('AWAITING_HANDOVER'), dan user task 'Isi rencana serah terima' oleh Karyawan menyimpan rencana pengganti dan tugas yang kemudian memfinalisasi cuti menjadi 'APPROVED'.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_replacement_id = $2, handover_tasks = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.HandoverReplacementID, req.HandoverTasks)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, domain.StatusApproved, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandover berhasil memperbarui record dari 'AWAITING_HANDOVER' menjadi 'APPROVED' jika id cocok.
- SaveHandover mengembalikan domain.ErrConflict jika status permintaan bukan 'AWAITING_HANDOVER'.
- Event baru tercatat pada tabel leave_events saat SaveHandover berhasil dieksekusi.
- Query scan pada Request membaca kolom handover_replacement_id dan handover_tasks tanpa error.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status domain, field serah terima, dan validasi transisi handover

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta `StatusAwaitingHandover` (AWAITING_HANDOVER) dan trace `TraceHandover` ('LV-005' atau trace konstan). Perbarui struct `LeaveRequest` dengan field `HandoverReplacementID *string` dan `HandoverTasks string`. Perbarui fungsi `Decide`: ketika `decision == DecisionApprove`, ubah status menjadi `StatusAwaitingHandover` (bukan langsung `StatusApproved`), mencatat persetujuan awal namun menunggu serah terima. Tambahkan method/fungsi domain `FinalizeHandover(req LeaveRequest, replacementID, tasks string, actorID string) (LeaveRequest, error)` yang memvalidasi bahwa hanya pemohon cuti yang dapat mengisi rencana serah terima, status saat ini harus `StatusAwaitingHandover`, replacementID tidak boleh kosong dan tidak boleh diri sendiri, serta tasks tidak boleh kosong. Setelah validasi lolos, status menjadi `StatusApproved`.

**Alasan:** Sesuai alur BPMN baru dan stack XOR-AND, ketika atasan menyetujui, cabang paralel split dimulai ('Catat cuti disetujui' dan 'Isi rencana serah terima'). Permintaan berada di status AWAITING_HANDOVER dan baru mencapai status final APPROVED setelah rencana serah terima diisi oleh pemohon.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-005"

var (
	ErrHandoverRequired   = errors.New("handover replacement and tasks are required")
	ErrInvalidReplacement = errors.New("replacement cannot be self")
)

func FinalizeHandover(req LeaveRequest, actorID, replacementID, tasks string) (LeaveRequest, error) {
	if req.EmployeeID != actorID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotPending
	}
	replacementID = strings.TrimSpace(replacementID)
	tasks = strings.TrimSpace(tasks)
	if replacementID == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	if replacementID == actorID {
		return LeaveRequest{}, ErrInvalidReplacement
	}
	next := req
	next.HandoverReplacementID = &replacementID
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingHandover bernilai 'AWAITING_HANDOVER'
- Decide dengan DecisionApprove mengubah status menjadi StatusAwaitingHandover
- FinalizeHandover mengembalikan status StatusApproved jika data serah terima valid dan status awal adalah AWAITING_HANDOVER
- FinalizeHandover menolak pengisian jika aktor bukan pemilik pengajuan cuti atau status bukan AWAITING_HANDOVER

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui interface Store dan implementasikan use case SubmitHandoverPlan di Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface `Store` dengan menambahkan `SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error`. Tambahkan DTO `HandoverInput` dengan field `ReplacementID string` dan `Tasks string`. Tambahkan method `SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` pada `Service`. Method ini memverifikasi keberadaan aktor dan pengganti via `s.Store.Employee`, memuat permintaan via `s.Store.Request`, menjalankan `domain.FinalizeHandover`, lalu memanggil `s.Store.SaveHandover`.

**Alasan:** Dibutuhkan use case handler untuk mengeksekusi cabang user task 'Isi rencana serah terima' (C4) dan menyatukan sinkronisasi join stack paralel menuju status final 'APPROVED' (C3).

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

type Store interface {
	// ... existing methods
	SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if _, err := s.Store.Employee(ctx, in.ReplacementID); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	finalized, err := domain.FinalizeHandover(req, actor.ID, in.ReplacementID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandover(ctx, finalized, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return finalized, nil
}
```

**Kriteria penerimaan:**

- Service.SubmitHandoverPlan mengembalikan LeaveRequest berstatus APPROVED ketika input dan state valid
- Service.SubmitHandoverPlan menolak jika replacement employee tidak ditemukan di Store
- Service.SubmitHandoverPlan menyimpan perubahan melalui Store.SaveHandover dengan trace yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Di method `Register`, tambahkan route `POST /api/v1/leave-requests/{id}/handover`. Buat method handler `submitHandoverPlan(w http.ResponseWriter, r *http.Request)` yang mendecode payload `application.HandoverInput`, memanggil `h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)`, menangani error dengan fungsi `fail(w, r, err)` dan mengembalikan JSON dengan status 200 OK saat berhasil.

**Alasan:** Membuka endpoint REST API untuk karyawan mengirimkan data serah terima pekerjaan pada proses cuti yang sedang menunggu serah terima.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandoverPlan)
}

func (h Handler) submitHandoverPlan(w http.ResponseWriter, r *http.Request) {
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

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar pada ServeMux
- Merespons HTTP 200 dengan payload data LeaveRequest jika serah terima berhasil disimpan
- Merespons HTTP error status yang sesuai jika terjadi error validasi atau domain conflict

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan tipe HandoverInput dan fungsi submitHandoverPlan di API client frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Perbarui type definisi `LeaveRequest` untuk menyertakan `handoverReplacementId?: string | null` dan `handoverTasks?: string`. Definisikan type `HandoverInput` dengan atribut `replacementId: string` dan `tasks: string`. Ekspor fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest>` yang memanggil method `POST /leave-requests/${id}/handover` melalui helper `api()`.

**Alasan:** Menyediakan fungsi client HTTP frontend terketik untuk menghubungkan UI formulir rencana serah terima dengan endpoint backend.

```tsx
export interface HandoverInput {
  replacementId: string;
  tasks: string;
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

- submitHandoverPlan memanggil endpoint POST /leave-requests/${id}/handover dengan header X-Actor-Id yang benar
- Mengembalikan data LeaveRequest terbarui dengan status 'APPROVED' ketika permintaan berhasil

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan LeaveHandoverForm dan indikator progres paralel ke dalam workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` di `frontend/features/leave/leave-workspace.tsx` untuk mengimpor dan merender `LeaveHandoverForm`. Berikan notifikasi/indikator bahwa persetujuan atasan telah selesai namun rencana serah terima masih terbuka, serta reload daftar pengajuan saat serah terima berhasil dikirim.

**Alasan:** Sesuai checklist ui.progress, antarmuka karyawan harus menampilkan progres cabang paralel (cuti disetujui oleh atasan dan sekarang menunggu penyelesaian rencana serah terima).

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam return komponen LeaveWorkspace (di kolom karyawan):
<div className="leave-column">
  <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  <LeaveHandoverForm
    actorId={actorId}
    employees={employees}
    requests={requests}
    onHandoverSubmitted={reload}
  />
  <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
</div>
```

**Kriteria penerimaan:**

- LeaveHandoverForm dirender di kolom pengajuan karyawan
- reload terpanggil saat onHandoverSubmitted selesai, memperbarui status di tabel permintaan
- Pengguna melihat status Menunggu Serah Terima pada pengajuan yang sedang menunggu rencana serah terima

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Tambahkan pemetaan label status AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui pemetaan `STATUS_LABEL` dalam `frontend/features/leave/status.ts` untuk menyertakan nilai `AWAITING_HANDOVER` dengan teks 'Menunggu Serah Terima'.

**Alasan:** Status baru 'AWAITING_HANDOVER' digunakan untuk menandai cuti yang telah disetujui atasan namun masih menunggu rencana serah terima dari karyawan.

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

- STATUS_LABEL memetakan AWAITING_HANDOVER ke string 'Menunggu Serah Terima'
- TypeScript tidak menghasilkan error pada tipe Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen formulir rencana serah terima cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen `LeaveHandoverForm` yang menampilkan daftar pengajuan cuti milik karyawan yang berstatus 'AWAITING_HANDOVER'. Komponen ini menyediakan input dropdown untuk memilih rekan pengganti (`replacementId`) dan textarea untuk pekerjaan yang diserahkan (`tasks`). Mengirimkan data via `submitHandoverPlan` saat form disubmit.

**Alasan:** Task baru 'Isi rencana serah terima' (LV-005) wajib diisi oleh karyawan sebelum cuti final disetujui.

```tsx
import { FormEvent, useState } from "react";
import { APIError, Employee, LeaveRequest, submitHandoverPlan } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverFormProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onHandoverSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, employees, requests, onHandoverSubmitted }: LeaveHandoverFormProps) {
  const pendingHandovers = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  if (pendingHandovers.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima</h2>
      {pendingHandovers.map((req) => (
        <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onHandoverSubmitted} />
      ))}
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (u: LeaveRequest) => void }) {
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const peers = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!replacementId || !tasks.trim()) {
      setError("Rekan pengganti dan rincian pekerjaan wajib diisi.");
      return;
    }
    setSending(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { replacementId, tasks });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-handover-item leave-form" onSubmit={submit}>
      <p><strong>Periode:</strong> {formatRange(request.startDate, request.endDate)}</p>
      <label>
        Rekan Pengganti
        <select required value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
          <option value="">-- Pilih Rekan Pengganti --</option>
          {peers.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
      </label>
      <label>
        Rencana Pekerjaan yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Serah Terima"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan form serah terima untuk setiap cuti pemohon yang berstatus AWAITING_HANDOVER
- Pilihan rekan pengganti tidak mencakup pemohon cuti itu sendiri
- Form menolak submit jika replacementId atau tasks kosong
- Memanggil submitHandoverPlan dan menjalankan callback onHandoverSubmitted ketika berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Tambahkan gaya styling untuk status AWAITING_HANDOVER dan form serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Tambahkan rule CSS untuk `.leave-status--awaiting_handover` serta penataan kartu dan form `.leave-handover-form` pada `frontend/features/leave/leave.css`.

**Alasan:** Sesuai checklist style.screen, tampilan serah terima dan badge status baru memerlukan penataan visual yang selaras dengan tema sistem pengajuan cuti.

```css
.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-handover-item {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  margin-bottom: var(--space);
}
```

**Kriteria penerimaan:**

- Kelas .leave-status--awaiting_handover terdefinisi dengan warna pending
- Kelas form dan kartu serah terima terdefinisi menggunakan token CSS yang sudah ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji transisi domain pada blok paralel dan finalisasi serah terima

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui dan tambahkan pengujian domain di leave_request_test.go untuk memvalidasi alur percabangan keputusan atasan: ketika permohonan disetujui (DecisionApprove), status berubah menjadi StatusAwaitingHandover (bukan langsung StatusApproved). Selanjutnya uji fungsi FinalizeHandover bahwa pengisian rencana serah terima oleh pemohon mengubah status dari StatusAwaitingHandover menjadi StatusApproved, serta memverifikasi penolakan (DecisionReject) langsung menghasilkan status StatusRejected.

**Alasan:** Sesuai keputusan arsitektur C3 (STACK_FORMED), keputusan persetujuan masuk ke blok paralel yang menunggu serah terima sebelum menjadi final (APPROVED). Pengujian domain memastikan transisi status dan validasi aturan bisnis bekerja dengan benar.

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

func TestFinalizeHandover(t *testing.T) {
	awaiting := pending
	awaiting.Status = StatusAwaitingHandover
	finalized, err := FinalizeHandover(awaiting, "e-rina", "e-dimas", "Serah terima pekerjaan")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if finalized.Status != StatusApproved || *finalized.HandoverReplacementID != "e-dimas" || finalized.HandoverTasks != "Serah terima pekerjaan" {
		t.Fatalf("unexpected finalized: %+v", finalized)
	}
}
```

**Kriteria penerimaan:**

- Decide dengan DecisionApprove menghasilkan status StatusAwaitingHandover.
- FinalizeHandover pada status StatusAwaitingHandover menghasilkan status StatusApproved dan menyimpan data serah terima.
- FinalizeHandover menolak jika aktor bukan pemilik cuti atau pengganti adalah diri sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S13. Perbarui pengujian LeaveReviewPanel terhadap status AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui unit test komponen LeaveReviewPanel untuk menyesuaikan mock response fungsi approveLeaveRequest yang kini mengembalikan status AWAITING_HANDOVER saat permohonan disetujui atasan, dan memastikan komponen tetap memanggil onDecided dengan benar.

**Alasan:** Dengan terbentuknya blok paralel XOR-AND stack (C3), aksi persetujuan atasan tidak lagi langsung mengubah status permintaan menjadi APPROVED melainkan AWAITING_HANDOVER.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_HANDOVER" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole="button", { name: "Setujui" });

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Tes berjalan sukses dengan mock approveLeaveRequest yang mengembalikan status AWAITING_HANDOVER.
- Callback onDecided terpanggil setelah tombol Setujui ditekan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S14. Perbarui TestSubmitThenApprove dengan ekspektasi status AWAITING_HANDOVER

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Sesuaikan pengujian TestSubmitThenApprove di handler_test.go agar memeriksa bahwa respons endpoint POST /approve kini menghasilkan status AWAITING_HANDOVER (bukan APPROVED), mencerminkan bahwa persetujuan atasan kini memasuki blok paralel menunggu pengisian serah terima.

**Alasan:** Perubahan alur C3 mengubah status intermediate dari persetujuan cuti menjadi AWAITING_HANDOVER sehingga existing test yang mengecek status 'APPROVED' perlu dimodifikasi.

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

- Panggilan POST ke /api/v1/leave-requests/{id}/approve mengembalikan status HTTP 200 dengan status record 'AWAITING_HANDOVER'.
- Event log tercatat dengan trace LV-003.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambah pengujian application service untuk SubmitHandoverPlan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan pengujian unit pada service_test.go untuk method SubmitHandoverPlan. Uji skenario sukses di mana pemohon cuti mengisi rencana serah terima dan status cuti berubah menjadi StatusApproved dengan event trace LV-005. Tambahkan juga skenario penolakan jika aktor bukan pemilik pengajuan atau data serah terima tidak valid.

**Alasan:** Aktivitas baru 'Isi rencana serah terima' (C4) memerlukan pengujian alur usecase dan validasi otorisasi di layer application.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Aktor salah (bukan pemohon)
	_, err := svc.SubmitHandoverPlan(context.Background(), "e-dimas", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Tugas"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pengisian valid oleh pemohon
	got, err := svc.SubmitHandoverPlan(context.Background(), "e-rina", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Tugas kantor"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("unexpected state: %+v, log: %+v", got, store.Log)
	}
}
```

**Kriteria penerimaan:**

- SubmitHandoverPlan mengembalikan error ErrForbidden bila dipanggil oleh aktor selain pemilik cuti.
- SubmitHandoverPlan berhasil memfinalisasi cuti ke StatusApproved dan mencatat trace LV-005 saat input valid.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan test function TestHandoverEndpoint di handler_test.go yang memverifikasi endpoint serah terima: sukses jika dipanggil oleh pemilik cuti dengan status AWAITING_HANDOVER, penolakan FORBIDDEN jika diakses oleh pengguna lain, dan penolakan konflik jika cuti belum disetujui atasan.

**Alasan:** Memastikan endpoint baru untuk aktivitas C4 merespons status HTTP yang sesuai kontrak dan menangani otorisasi serta kesalahan domain dengan benar.

```go
func TestHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Pengguna lain mencoba mengisi rencana serah terima
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"replacementId":"e-dimas","tasks":"Serah terima"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Pemilik cuti mengisi rencana serah terima
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"replacementId":"e-dimas","tasks":"Serah terima"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want 200 OK and APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan 403 Forbidden jika aktor bukan pemohon cuti.
- Endpoint mengembalikan 200 OK dan data berstatus APPROVED setelah rencana serah terima berhasil disimpan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S17. Buat pengujian komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S11

Buat berkas unit test baru leave-handover-form.test.tsx untuk memvalidasi komponen LeaveHandoverForm: memastikan komponen hanya merender formulir untuk pengajuan cuti aktor yang berstatus 'AWAITING_HANDOVER', memvalidasi input wajib (rekan pengganti dan deskripsi pekerjaan), serta memverifikasi fungsi submitHandoverPlan dan callback onHandoverSubmitted dipanggil dengan benar saat form disubmit.

**Alasan:** Komponen formulir rencana serah terima dibuat untuk menangani user task C4 dan memerlukan pengujian UI komponen sesuai konvensi pengujian frontend.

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

const awaitingReq: api.LeaveRequest = {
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

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders form and submits handover plan successfully", async () => {
    const user = userEvent.setup();
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...awaitingReq, status: "APPROVED" });
    const onSubmitted = vi.fn();

    render(<LeaveHandoverForm actorId="e-rina" employees={employees} requests={[awaitingReq]} onHandoverSubmitted={onSubmitted} />);

    expect(screen.getByText("Isi Rencana Serah Terima")).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Pekerjaan sprint 1");
    await user.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Pekerjaan sprint 1" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHandoverForm tidak menampilkan kartu jika tidak ada permohonan berstatus AWAITING_HANDOVER milik aktor.
- Formulir memicu submitHandoverPlan dengan argumen yang benar saat diisi lengkap dan tombol submit diklik.
- Callback onHandoverSubmitted dipanggil setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Branch 'Disetujui' dengan kondisi keputusan == 'setujui' sudah memiliki guard dan validasi di fungsi domain.Decide yang memastikan keputusan harus bernilai DecisionApprove ('approve') serta status awal harus SUBMITTED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol untuk keputusan 'Disetujui' sudah tersedia pada komponen UI LeaveReviewPanel dan pengujiannya (leave-review-panel.test.tsx).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (API endpoint untuk keputusan persetujuan sudah tersedia di backend (/api/v1/leave-requests/{id}/approve) dan dipetakan ke domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis domain dan use case untuk percabangan persetujuan telah diimplementasikan dalam domain.Decide dan Service.Review, menangani transisi ketika keputusan adalah 'approve'.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk alur percabangan keputusan 'Disetujui' sudah lengkap mencakup level domain, application service, HTTP handler, dan UI.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S17)

## Asumsi

- Perubahan cabang persetujuan menuju stack paralel (split XOR-AND) memanfaatkan endpoint dan fungsi keputusan persetujuan yang sudah ada; penanganan state paralel dan tugas baru 'Isi rencana serah terima' ditangani pada rencana tugas terkait (C2, C3, C4).
- Persetujuan oleh atasan ('Catat cuti disetujui') dieksekusi terlebih dahulu saat atasan memilih 'Disetujui', lalu status berpindah menunggu cabang 'Isi rencana serah terima' oleh karyawan.
- Pengisian rencana serah terima dilakukan oleh karyawan pemilik pengajuan setelah pengajuan disetujui oleh atasan.
- Data karyawan pengganti dipilih dari daftar karyawan yang sudah ada dalam sistem.

## Risiko

- Apakah karyawan pengganti (handover replacement) harus menyetujui serah terima terlebih dahulu, atau cukup didaftarkan oleh pemohon cuti? (Saat ini diasumsikan langsung didaftarkan oleh pemohon cuti).
- Apakah atasan dapat meninjau kembali atau membatalkan persetujuan jika rencana serah terima belum diisi oleh karyawan dalam batas waktu tertentu?
- Apakah pengganti (replacement employee) harus memberikan konfirmasi penerimaan serah terima sebelum status cuti menjadi APPROVED final?
- Jika karyawan tidak mengisi rencana serah terima, pengajuan cuti akan tertahan pada status AWAITING_HANDOVER tanpa mekanisme kedaluwarsa otomatis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestParallelBlockTransitions`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 79828 tokens · 111 s
