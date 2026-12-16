# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:04 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh karyawan setelah atasan menyetujui pengajuan cuti. Status transisi diperbarui menjadi AWAITING_HANDOVER saat persetujuan dicatat, dan status final menjadi APPROVED hanya setelah karyawan melengkapi pengganti dan uraian pekerjaan serah terima, mencakup pembaruan migrasi basis data, domain, service, endpoint HTTP, antarmuka workspace, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian rencana serah terima dapat dilakukan sebelum atasan menyetujui, atau hanya setelah persetujuan atasan diberikan?
- **Perlu dikonfirmasi**: Apa nama status eksplisit yang ditampilkan kepada karyawan saat menunggu pengisian serah terima dibandingkan status saat cuti sudah disetujui sepenuhnya (final)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13, S14 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom handover dan status AWAITING_HANDOVER pada tabel leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Membuat migration up untuk memperbarui constraint status tabel leave_requests agar mencakup status baru 'AWAITING_HANDOVER', serta menambahkan kolom handover_to (referensi ke tabel employees) dan handover_tasks (TEXT default kosong). Menambahkan pula constraint validasi bahwa jika status adalah APPROVED, handover_to dan handover_tasks tidak boleh kosong.

**Alasan:** Sesuai BPMN, setelah persetujuan atasan, alur terpecah menjadi stack paralel di mana cabang 'Isi rencana serah terima' harus diisi oleh Karyawan dan 'Cuti baru final setelah rencana ini diisi'. Status 'AWAITING_HANDOVER' diperlukan sebagai status tunggu sinkronisasi (state.sync_all) sebelum mencapai status final 'APPROVED'.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_handover_check
        CHECK (status <> 'APPROVED' OR (handover_to IS NOT NULL AND handover_tasks <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_to dan handover_tasks terbentuk pada tabel leave_requests.
- Record dengan status 'AWAITING_HANDOVER' dapat dimasukkan.
- Record dengan status 'APPROVED' tanpa handover_to atau handover_tasks kosong ditolak oleh constraint database.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom handover dan constraint status tabel leave_requests

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Membuat migration down untuk menghapus constraint handover_check, menghapus kolom handover_tasks dan handover_to, serta mengembalikan constraint status ke nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi PostgreSQL di backend/migrations wajib memiliki berkas rollback (.down.sql) yang simetris.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_handover_check;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_to;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke skema 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui kueri SELECT dan tambah method SaveHandoverPlan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Perbarui konstanta selectRequest atau fungsi scan pada store.go untuk membaca kolom handover_to dan handover_tasks. Implementasikan fungsi SaveHandoverPlan(ctx, req, trace) yang memperbarui status menjadi 'APPROVED' serta mengisi handover_to dan handover_tasks dengan guard kondisi WHERE status = 'AWAITING_HANDOVER' and id = $1, lalu mencatat event audit ke tabel leave_events dalam satu transaksi.

**Alasan:** Saat karyawan mengisi rencana serah terima, status cuti bertransisi dari 'AWAITING_HANDOVER' menjadi 'APPROVED'. Guard status memastikan hanya permintaan yang menunggu serah terima yang dapat difinalisasi, mencegah race condition.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED', handover_to = $2, handover_tasks = $3
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.HandoverTo, req.HandoverTasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, domain.StatusApproved, req)
	})
}
```

**Kriteria penerimaan:**

- Fungsi SaveHandoverPlan memperbarui status cuti menjadi 'APPROVED' dan menyimpan data serah terima.
- Mengembalikan domain.ErrConflict jika status permintaan bukan 'AWAITING_HANDOVER'.
- Menyimpan riwayat transisi ke leave_events dalam transaksi database yang sama.
- Kueri Request membaca kolom handover_to dan handover_tasks ke struct domain.LeaveRequest.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain, status, guard blok paralel, dan logika serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status StatusAwaitingHandover ('AWAITING_HANDOVER'), konstanta trace serah terima TraceHandover ('LV-005'), error ErrHandoverIncomplete, serta field HandoverTo dan HandoverTasks pada struct LeaveRequest. Mengubah fungsi Decide agar saat keputusan adalah DecisionApprove, status berubah menjadi StatusAwaitingHandover (alih-alih langsung StatusApproved) untuk memulai blok paralel. Menambahkan fungsi domain SubmitHandover untuk memvalidasi bahwa hanya pemohon yang berhak mengisi serah terima, status harus StatusAwaitingHandover, dan kolom pengganti serta uraian tugas tidak boleh kosong sebelum status menjadi StatusApproved.

**Alasan:** Sesuai alur BPMN baru, saat atasan menyetujui pengajuan, alur masuk ke blok paralel XOR-AND stack (Catat cuti disetujui & Isi rencana serah terima). Cuti baru final (APPROVED) setelah rencana serah terima diisi oleh pemohon.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-005"

var ErrHandoverIncomplete = errors.New("handover plan must include replacement and tasks")

type LeaveRequest struct {
	// ... existing fields ...
	HandoverTo    *string    `json:"handoverTo,omitempty"`
	HandoverTasks string     `json:"handoverTasks"`
}

// Update in Decide():
case DecisionApprove:
	next.Status = StatusAwaitingHandover

func SubmitHandover(req LeaveRequest, actor Employee, handoverTo, tasks string) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || req.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrConflict
	}
	handoverTo = strings.TrimSpace(handoverTo)
	tasks = strings.TrimSpace(tasks)
	if handoverTo == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverIncomplete
	}
	next := req
	next.HandoverTo = &handoverTo
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingHandover bernilai 'AWAITING_HANDOVER' dan terdaftar sebagai status valid.
- Decide dengan DecisionApprove mengubah status permintaan menjadi 'AWAITING_HANDOVER'.
- SubmitHandover menolak jika pemohon berbeda (ErrForbidden), status bukan 'AWAITING_HANDOVER' (ErrConflict), atau jika handoverTo / tasks kosong (ErrHandoverIncomplete).
- SubmitHandover mengembalikan LeaveRequest dengan status 'APPROVED' dan field serah terima terisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan method SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error pada interface Store. Menambahkan struct HandoverInput dengan field HandoverTo dan Tasks. Mengimplementasikan method SubmitHandover(ctx, actorID, requestID, in) pada struct Service untuk memuat pemohon dan permintaan, mengevaluasi aturan domain via domain.SubmitHandover, lalu menyimpannya melalui Store.SaveHandoverPlan.

**Alasan:** Menjalankan use case pengisian rencana serah terima oleh karyawan sesuai alur aktivitas baru (C4) dan menyelesaikan cabang paralel blok XOR-AND stack (C3).

```go
type Store interface {
	// ... existing methods ...
	SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type HandoverInput struct {
	HandoverTo string `json:"handoverTo"`
	Tasks      string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	act, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.SubmitHandover(req, act, in.HandoverTo, in.Tasks)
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

- Interface Store memiliki method SaveHandoverPlan.
- Service.SubmitHandover memvalidasi aktor dan memanggil Store.SaveHandoverPlan dengan trace domain.TraceHandover.
- Mengembalikan data LeaveRequest yang telah diperbarui dengan status 'APPROVED'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP serah terima dan pemetaan error domain

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Mendaftarkan rute 'POST /api/v1/leave-requests/{id}/handover' pada method Register. Menambahkan method handler handover(w, r) yang membaca JSON HandoverInput dan memanggil Service.SubmitHandover. Memperbarui fungsi helper fail() untuk memetakan domain.ErrHandoverIncomplete ke HTTP status 422 Unprocessable Entity dengan kode 'HANDOVER_INCOMPLETE'.

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka karyawan untuk mengirimkan rencana serah terima dan menangani respons error bisnis sesuai kontrak API.

```go
// Update Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover) // LV-005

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

// Update fail():
case errors.Is(err, domain.ErrHandoverIncomplete):
	respond(w, http.StatusUnprocessableEntity, map[string]any{"code": "HANDOVER_INCOMPLETE", "message": err.Error()})
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar dan dapat diakses.
- Request serah terima yang valid mengembalikan HTTP 200 dengan payload data permintaan cuti berstatus APPROVED.
- Error domain.ErrHandoverIncomplete menghasilkan HTTP 422 dengan code 'HANDOVER_INCOMPLETE'.
- Akses serah terima oleh pengguna selain pemohon menghasilkan HTTP 403 FORBIDDEN.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui interface tipe LeaveRequest dan tambahkan client helper submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Menambahkan 'AWAITING_HANDOVER' pada union tipe status LeaveRequest, serta menambahkan properti handoverTo?: string | null dan handoverTasks?: string. Membuat interface HandoverPlanInput { handoverTo: string; tasks: string; } dan fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> yang melakukan POST ke /leave-requests/${id}/handover.

**Alasan:** Frontend membutuhkan pembaruan tipe data yang mendukung status baru dan fungsi client untuk memanggil API serah terima.

```tsx
export interface LeaveRequest {
  // ... existing fields ...
  status: "SUBMITTED" | "AWAITING_HANDOVER" | "APPROVED" | "REJECTED";
  handoverTo?: string | null;
  handoverTasks?: string;
}

export interface HandoverPlanInput {
  handoverTo: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest mencakup status 'AWAITING_HANDOVER' serta field handoverTo dan handoverTasks.
- Fungsi submitHandoverPlan mengirim request HTTP POST ke /api/v1/leave-requests/${id}/handover dengan header X-Actor-Id dan body JSON yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tampilkan form rencana serah terima dan progres status cabang paralel pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk memilah permohonan cuti karyawan yang berstatus AWAITING_HANDOVER. Jika ada permohonan aktif pemohon yang menunggu serah terima, tampilkan LeaveHandoverForm agar karyawan menyelesaikan cabang paralel tersebut sebelum mengajukan permohonan baru. Setelah submit berhasil, fungsi reload dipanggil sehingga state terbarui dan status beralih ke APPROVED.

**Alasan:** Memenuhi checklist ui.progress untuk C3. Memastikan pemohon melihat status progres pengajuan yang sedang menunggu serah terima dan dapat langsung menuntaskan langkah tersebut.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam LeaveWorkspace:
const pendingHandover = requests.find(
  (r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId
);

// Pada render layout form karyawan:
{!manager && (
  <div className="leave-column">
    {pendingHandover ? (
      <LeaveHandoverForm
        actorId={actorId}
        employees={employees}
        request={pendingHandover}
        onSubmitted={reload}
      />
    ) : (
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    )}
  </div>
)}
```

**Kriteria penerimaan:**

- Jika karyawan memiliki cuti berstatus AWAITING_HANDOVER, LeaveHandoverForm ditampilkan di workspace karyawan
- Jika tidak ada pengajuan berstatus AWAITING_HANDOVER, LeaveRequestForm biasa yang ditampilkan
- Setelah rencana serah terima berhasil dikirim, workspace memuat ulang data sehingga status berubah menjadi APPROVED

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambah label status AWAITING_HANDOVER pada kamus STATUS_LABEL

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui pemetaan kamus STATUS_LABEL pada frontend/features/leave/status.ts untuk memetakan status AWAITING_HANDOVER ke string bahasa Indonesia 'Menunggu Serah Terima'.

**Alasan:** Sesuai keputusan analis dan perubahan C4/checklist ui.status_label, tabel daftar permintaan cuti (LeaveList) dan komponen lainnya memerlukan label tampilan untuk status baru AWAITING_HANDOVER.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan nilai 'Menunggu Serah Terima'
- TypeScript tidak menghasilkan error pengetikan saat STATUS_LABEL diindeks dengan status LeaveStatus

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen form LeaveHandoverForm untuk karyawan yang permohonan cutinya disetujui atasan dan masuk ke status AWAITING_HANDOVER. Form menyediakan input dropdown karyawan pengganti (mengecualikan actorId pemohon) dan textarea rincian tugas yang diserahkan. Menampilkan validasi lokal sebelum memanggil api.submitHandoverPlan dan memanggil onSubmitted setelah selesai.

**Alasan:** Memenuhi checklist ui.screen untuk task C4 (LV-020). Berdasarkan aturan BPMN, rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan sebelum cuti berstatus final (APPROVED).

```tsx
import { FormEvent, useState } from "react";
import { submitHandoverPlan, APIError, Employee, LeaveRequest } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  employees: Employee[];
  request: LeaveRequest;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, employees, request, onSubmitted }: LeaveHandoverFormProps) {
  const [handoverTo, setHandoverTo] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const replacementOptions = employees.filter((e) => e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!handoverTo || !tasks.trim()) {
      setError("Pengganti dan uraian pekerjaan wajib diisi.");
      return;
    }
    setSending(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { handoverTo, tasks: tasks.trim() });
      onSubmitted(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan rencana serah terima. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi Rencana Serah Terima</h2>
      <p className="leave-muted">Cuti telah disetujui atasan. Lengkapi rencana serah terima untuk memfinalkan cuti.</p>
      <label>
        Karyawan Pengganti
        <select required value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)}>
          <option value="">-- Pilih Pengganti --</option>
          {replacementOptions.map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Rencana Serah Terima"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan pengganti tidak memunculkan nama aktor pemohon
- Form menolak pengiriman dan menampilkan error jika pengganti belum dipilih atau deskripsi tugas kosong
- Pemanggilan API yang sukses mengeksekusi callback onSubmitted dengan data permintaan yang diperbarui

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Tambahkan aturan style untuk status dan form serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Tambahkan styling untuk badge status cuti serah terima (.leave-status--awaiting_handover) menggunakan CSS variable --color-pending dan --color-pending-bg dari globals.css. Tambahkan kelas penunjang form serah terima (.leave-handover-meta) bila diperlukan agar konsisten dengan desain komponen kartu dan formulir yang ada.

**Alasan:** Memenuhi checklist style.screen untuk task baru 'Isi rencana serah terima' (C4) dan memastikan tag status baru di tabel memiliki warna latar dan teks yang sesuai dengan token desain.

```css
.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover-meta {
  margin-bottom: var(--space);
  padding: 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  font-size: 0.875rem;
  border: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Badge .leave-status--awaiting_handover memakai variabel warna latar --color-pending-bg dan teks --color-pending
- Elemen form rencana serah terima ter-render rapi sesuai token layout dan radius

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S12. Perbarui unit test domain untuk transisi persetujuan dan verifikasi status AWAITING_HANDOVER

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui fungsi TestApproveRecordsTheDecision agar memverifikasi bahwa ketika atasan menyetujui (DecisionApprove), status berubah menjadi StatusAwaitingHandover ('AWAITING_HANDOVER') bukan StatusApproved, karena permohonan memasuki blok paralel serah terima. Tambahkan pengujian domain SubmitHandover untuk memastikan serah terima memvalidasi status AWAITING_HANDOVER, kepemilikan oleh pemohon, dan mengubah status menjadi StatusApproved.

**Alasan:** Sesuai keputusan BPMN untuk stack XOR-AND C3, keputusan 'setujui' mengaktifkan cabang paralel serah terima dan tidak langsung berstatus final APPROVED sebelum rencana serah terima diselesaikan.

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
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision memastikan got.Status == StatusAwaitingHandover
- Test pada domain memastikan Decide dengan DecisionApprove tidak langsung menghasilkan StatusApproved

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S13. Perbarui pengujian LeaveReviewPanel untuk status pasca-persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Sesuaikan mock pengujian unit LeaveReviewPanel ketika fungsi approveLeaveRequest dipanggil, mengembalikan status AWAITING_HANDOVER yang merefleksikan permohonan masuk ke status menunggu serah terima bukan langsung APPROVED.

**Alasan:** Saat atasan menyetujui cuti, respons pengajuan sekarang berstatus AWAITING_HANDOVER untuk memasuki stack paralel baru.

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

- Pengujian unit LeaveReviewPanel berjalan sukses dengan nilai kembalian mock status AWAITING_HANDOVER
- Callback onDecided tetap terpanggil setelah tombol Setujui ditekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S14. Sesuaikan pengujian integrasi HTTP handler saat persetujuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Perbarui ekspektasi status pengajuan pada TestSubmitThenApprove dari APPROVED menjadi AWAITING_HANDOVER setelah endpoint POST /api/v1/leave-requests/{id}/approve dipanggil. Tambahkan verifikasi lanjutan bahwa pengajuan dapat dilanjutkan ke serah terima.

**Alasan:** Dengan terbentuknya stack XOR-AND, endpoint approve mencatat keputusan persetujuan dan menempatkan permintaan pada status AWAITING_HANDOVER.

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

- Panggilan HTTP POST approve menghasilkan status 200 OK dengan status data 'AWAITING_HANDOVER'
- Event trace LV-003 tetap tercatat pada audit log

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambahkan pengujian service untuk alur penyerahan rencana serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Tambahkan method test TestSubmitHandover pada service_test.go yang memverifikasi bahwa: (1) serah terima berhasil memperbarui status menjadi APPROVED dan mencatat trace LV-005 jika data lengkap dan aktor adalah pemohon; (2) aktor lain atau manajer ditolak dengan ErrForbidden; (3) serah terima ditolak jika kolom pengganti atau pekerjaan kosong (ErrHandoverIncomplete); (4) serah terima ditolak jika status bukan AWAITING_HANDOVER (ErrConflict).

**Alasan:** Memastikan usecase SubmitHandover memenuhi kontrol akses BPMN di mana karyawan pemohon mengisi rencana serah terima dan status cuti menjadi final setelah rencana ini diisi.

```go
func TestSubmitHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	hIn := application.HandoverInput{HandoverTo: "e-dimas", Tasks: "Tugas harian"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, hIn)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.Status != domain.StatusApproved || *updated.HandoverTo != "e-dimas" {
		t.Fatalf("unexpected state: %+v", updated)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("unexpected log: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- SubmitHandover berhasil mengubah status permintaan menjadi APPROVED dan mengisi field handover
- SubmitHandover mencatat event dengan trace TraceHandover (LV-005)
- SubmitHandover mengembalikan error bila input kosong atau status tidak valid

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Buat file pengujian baru leave-handover-form.test.tsx untuk memvalidasi interaksi komponen form serah terima: (1) menampilkan daftar karyawan pengganti kecuali pemohon; (2) menolak submit jika pengganti atau rincian pekerjaan belum diisi dengan menampilkan pesan peringatan; (3) memanggil api.submitHandoverPlan dengan parameter yang sesuai saat disubmit; (4) memanggil callback onSubmitted setelah pengiriman berhasil.

**Alasan:** Sesuai checklist test.ui untuk aktivitas baru 'Isi rencana serah terima', diperlukan pengujian komponen untuk memastikan input pengguna ditangani dan dikirim dengan benar ke API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const req: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover plan to api", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...req, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" employees={employees} request={req} onSubmitted={onSubmitted} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Handle support tickets");
    await userEvent.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { handoverTo: "e-dimas", tasks: "Handle support tickets" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHandoverForm merender dropdown pengganti tanpa menyertakan pemohon sendiri
- Form memanggil submitHandoverPlan dengan actorId, requestId, dan payload handover yang sesuai
- Callback onSubmitted dipanggil dengan respons pengajuan yang telah terbarui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Alur cabang keputusan 'Disetujui' (keputusan == 'setujui') sudah memiliki penjaga status bawaan pada domain.Decide yang memastikan status permintaan masih 'SUBMITTED' dan peninjau bukan pemohon sendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Pilihan untuk keputusan 'Disetujui' sudah tersedia pada antarmuka peninjauan (tombol 'Setujui' pada LeaveReviewPanel), sehingga tidak memerlukan perubahan kontrol UI baru untuk cabang ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' sudah didukung oleh API endpoint POST /api/v1/leave-requests/{id}/approve dan domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk menerima keputusan 'approve' dan memvalidasi aturan peninjauan sudah diimplementasikan di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang persetujuan (approve) sudah lengkap tercakup dalam test suite yang ada (TestReviewRecordsTheBranchTask dan handler_test.go).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S4)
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
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S16)

## Asumsi

- Perubahan percabangan C1 menghubungkan hasil keputusan persetujuan yang sudah ada ke awal blok paralel XOR-AND stack (GW-LV-SERAH-SPLIT) tanpa mengubah logika pemilihan keputusan persetujuan oleh atasan.
- Pencatatan persetujuan oleh sistem ('Catat cuti disetujui') langsung dieksekusi saat atasan memberikan persetujuan, sehingga cabang paralel tersebut langsung terpenuhi sementara cabang 'Isi rencana serah terima' menunggu tindakan karyawan.
- Daftar karyawan pengganti dapat dipilih dari endpoint /api/v1/employees yang sudah ada.
- Pengisian rencana serah terima hanya dapat dilakukan oleh karyawan yang mengajukan cuti tersebut.

## Risiko

- Apakah karyawan dapat menyerahkan tugas kepada sembarang karyawan, ataukah ada batasan khusus (misalnya pengganti tidak boleh orang yang sedang cuti pada rentang waktu yang sama)?
- Apakah karyawan pengganti (handoverTo) harus divalidasi ke daftar karyawan aktif dalam organisasi, atau apakah pengganti tidak boleh merupakan pemohon cuti itu sendiri?
- Apakah karyawan diizinkan mengajukan permohonan cuti baru jika masih memiliki permohonan yang berstatus AWAITING_HANDOVER? Pada implementasi ini, form serah terima menggantikan form pengajuan baru sampai serah terima selesai diisi.
- Jika migrasi dijalankan pada basis data yang sudah memiliki permohonan berstatus APPROVED tanpa kolom handover_to dan handover_tasks, constraint validasi baru (handover_check) dapat gagal kecuali jika constraint tersebut hanya diterapkan pada baris baru atau mengizinkan pengecualian untuk data lama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandover`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 97415 tokens · 120 s
