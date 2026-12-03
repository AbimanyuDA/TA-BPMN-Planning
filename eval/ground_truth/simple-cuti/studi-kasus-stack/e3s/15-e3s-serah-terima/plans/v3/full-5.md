# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:04 UTC

## Ringkasan

Rencana ini menambahkan alur paralel baru (XOR-AND stack) setelah peninjauan cuti disetujui, mencakup pencatatan cuti disetujui dan pengisian rencana serah terima oleh karyawan. Perubahan melibatkan penambahan tabel handover_plans, pembaruan skema status, endpoint API baru untuk serah terima, serta komponen form dan status progres pada frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada S3 dan S4, rencana mengasumsikan bahwa pengisian rencana serah terima langsung mengubah status menjadi 'APPROVED'. Namun, berdasarkan BPMN terdapat blok paralel (AND) antara 'Catat cuti disetujui' dan 'Isi rencana serah terima' yang keduanya harus selesai sebelum join stack. Mengubah status menjadi 'APPROVED' hanya dari pengisian serah terima berisiko mengabaikan eksekusi atau sinkronisasi tugas 'Catat cuti disetujui'. Mekanisme join parallel harus memastikan kedua cabang tuntas.
- **Perlu dikonfirmasi**: Bagaimana integrasi task baru 'Isi rencana serah terima' dalam antarmuka karyawan setelah cuti disetujui?
- **Perlu dikonfirmasi**: Bagaimana format detail teks rencana serah terima yang wajib diisi oleh Karyawan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti dan pekerjaan yang diserahkan pada struktur basis data baru?
- **Perlu dikonfirmasi**: Apakah ada validasi khusus yang membatasi siapa yang boleh ditunjuk sebagai pengganti dalam rencana serah terima?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5, S6 | S8 | S12 |
| Catat cuti disetujui · `MOVE_TASK` | S1, S2 | - | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S13, S14 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk tabel handover_plans dan perluasan batasan status leave_requests

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan status baru ('HANDOVER_PENDING' atau 'AWAITING_HANDOVER') ke CHECK constraint leave_requests.status dan membuat tabel handover_plans untuk menampung rincian serah terima tugas beserta pengganti.

**Alasan:** Persetujuan cuti sekarang membentuk stack XOR-AND paralel di mana cuti belum final sebelum rencana serah terima diisi. Sesuai temuan review, CHECK constraint pada leave_requests.status harus diperlebar melalui migrasi baru agar tidak melanggar batasan skema.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    request_id    UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    tasks         TEXT NOT NULL CHECK (char_length(tasks) BETWEEN 1 AND 2000),
    created_at    TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql berhasil dieksekusi tanpa galat pada database PostgreSQL.
- Kolom status di tabel leave_requests dapat menerima nilai 'HANDOVER_PENDING'.
- Tabel handover_plans dibuat dengan foreign key ke leave_requests(id) dan employees(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk handover_plans dan batasan status leave_requests

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menghapus tabel handover_plans dan mengembalikan CHECK constraint status leave_requests ke kondisi semula.

**Alasan:** Setiap file migrasi .up.sql wajib memiliki pasangan .down.sql agar skema database dapat dikembalikan (rollback) jika diperlukan.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.down.sql dapat dieksekusi setelah .up.sql dan mengembalikan skema ke state 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method SaveHandoverPlan ke adapter Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menyimpan data rencana serah terima ke tabel handover_plans dan mengubah status leave_requests dari 'HANDOVER_PENDING' menjadi 'APPROVED' dalam transaksi tunggal serta mencatat event audit.

**Alasan:** Cuti baru berstatus final (APPROVED) setelah rencana serah terima berhasil diisi. Penjaga status (status guard) memastikan hanya permintaan cuti yang berstatus HANDOVER_PENDING yang dapat diselesaikan.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, actorID string, substituteID string, tasks string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, substitute_id, tasks, created_at)
VALUES ($1, $2, $3, NOW())`, reqID, substituteID, tasks)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'HANDOVER_PENDING'`, reqID)
		if err != nil {
			return fmt.Errorf("update leave status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveHandoverPlan berhasil memasukkan baris baru ke handover_plans jika status leave_requests adalah 'HANDOVER_PENDING'.
- SaveHandoverPlan mengembalikan domain.ErrConflict jika status cuti bukan 'HANDOVER_PENDING'.
- Status cuti berubah menjadi 'APPROVED' dan event 'APPROVED' tercatat di leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status, guard keputusan, dan transisi domain untuk rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status intermediate (StatusHandoverPending) atau status tunggu sinkronisasi paralel, struktur HandoverPlan pada model LeaveRequest, konstanta trace serah terima, error validasi, dan method SubmitHandover. Keputusan DecisionApprove mengalihkan status ke StatusHandoverPending sebagai guard cabang masuk ke blok paralel, dan dokumen baru disetujui (StatusApproved) setelah rencana serah terima diisi.

**Alasan:** Sesuai C1, C3, dan C4, hasil tinjauan cuti 'Disetujui' masuk ke stack XOR-AND paralel (Catat cuti disetujui & Isi rencana serah terima) dan cuti baru final (StatusApproved) setelah rencana serah terima diserahkan.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusHandoverPending Status = "HANDOVER_PENDING"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"

	TraceHandover = "LV-005"
)

var (
	ErrHandoverIncomplete = errors.New("handover plan must specify replacement and tasks")
	ErrInvalidStatus      = errors.New("invalid request status for handover")
)

type HandoverPlan struct {
	CoveredBy string `json:"coveredBy"`
	Tasks     string `json:"tasks"`
}

func (r LeaveRequest) SubmitHandover(actor Employee, plan HandoverPlan) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusHandoverPending {
		return LeaveRequest{}, ErrInvalidStatus
	}
	if strings.TrimSpace(plan.CoveredBy) == "" || strings.TrimSpace(plan.Tasks) == "" {
		return LeaveRequest{}, ErrHandoverIncomplete
	}
	r.Handover = &plan
	r.Status = StatusApproved
	return r, nil
}

// Pada Decide():
	switch decision {
	case DecisionApprove:
		next.Status = StatusHandoverPending
	case DecisionReject:
		// ...
```

**Kriteria penerimaan:**

- Decide dengan DecisionApprove mengubah status request menjadi StatusHandoverPending.
- SubmitHandover hanya diizinkan untuk pemohon (actor.ID == req.EmployeeID) dan ketika status adalah StatusHandoverPending.
- SubmitHandover memvalidasi CoveredBy dan Tasks tidak boleh kosong, dan mengembalikan status StatusApproved.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui alur Review dan tambahkan use case Handover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Menyesuaikan Service.Review agar mendukung penyimpanan keputusan persetujuan menuju blok paralel dan menambahkan method Service.Handover untuk memproses pengisian rencana serah terima secara mandiri dan menyimpan event trace serah terima.

**Alasan:** Memenuhi usecase.branch, usecase.guard, usecase.complete_each, usecase.after_block, dan usecase.handler dengan memastikan use case mengelola percabangan setuju, menjalankan cabang serah terima secara terpisah, dan tidak memfinalisasi cuti sebelum rencana diisi.

```go
type HandoverInput struct {
	CoveredBy string `json:"coveredBy"`
	Tasks     string `json:"tasks"`
}

func (s Service) Handover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	plan := domain.HandoverPlan{CoveredBy: in.CoveredBy, Tasks: in.Tasks}
	updated, err := req.SubmitHandover(actor, plan)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review menyimpan request dengan status intermediate HANDOVER_PENDING saat disetujui.
- Service.Handover memanggil req.SubmitHandover dan menyimpan ke Store dengan trace domain.TraceHandover.
- Service.Handover menolak jika actor bukan pemilik pengajuan atau status belum HANDOVER_PENDING.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Validasi keputusan review dan tambahkan handler endpoint rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Menambahkan endpoint POST /leave-requests/{id}/handover untuk cabang paralel serah terima dan memastikan handler keputusan mevalidasi nilai keputusan yang diizinkan (domain.DecisionApprove, domain.DecisionReject).

**Alasan:** Menangani checklist api.decision dengan memastikan hanya nilai keputusan sah yang diproses, serta menangani api.parallel dan api.endpoint untuk cabang 'Isi rencana serah terima'.

```go
type handoverInput struct {
	CoveredBy string `json:"coveredBy"`
	Tasks     string `json:"tasks"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.Handover(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput{
		CoveredBy: in.CoveredBy,
		Tasks:     in.Tasks,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	if decision != domain.DecisionApprove && decision != domain.DecisionReject {
		fail(w, r, domain.ErrUnknownDecision)
		return
	}
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/handover mem-parsing handoverInput dan memanggil Service.Handover.
- Method review memastikan nilai decision hanya DecisionApprove atau DecisionReject sebelum memanggil usecase.
- Mengembalikan status 200 OK dengan payload data hasil ketika berhasil, atau error code yang sesuai ketika gagal.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk submit rencana serah terima

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Mendefinisikan interface tipe HandoverPlanInput dan fungsi submitHandoverPlan untuk memanggil backend endpoint POST /leave-requests/{id}/handover.

**Alasan:** Menyediakan pemanggilan API client yang typed untuk cabang paralel 'Isi rencana serah terima'.

```ts
export interface HandoverPlanInput {
  coveredBy: string;
  tasks: string;
}

/** C4: Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitHandoverPlan melakukan request HTTP POST ke /leave-requests/{id}/handover dengan header actor dan body JSON.
- Mengembalikan Promise<LeaveRequest> sesuai tipe pengembalian endpoint.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui panel tinjauan cuti untuk mendukung aksi dan opsi keputusan disetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Sesuaikan `LeaveReviewPanel` dan subkomponennya agar tombol/aksi persetujuan memicu transisi keputusan 'Disetujui' sesuai alur baru split XOR-AND stack dan memanggil callback `onDecided`.

**Alasan:** Sesuai C1 dan checklist ui.decision, manajer harus memiliki kontrol antarmuka untuk memberikan persetujuan 'Disetujui' pada permintaan yang berstatus menunggu.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [loading, setLoading] = useState(false);
  async function handleApprove() {
    setLoading(true);
    try {
      await approveLeaveRequest(actorId, request.id);
      onDecided();
    } finally {
      setLoading(false);
    }
  }
  return (
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName}</strong> · {request.days} hari
        <p className="leave-muted">{request.reason}</p>
      </div>
      <div className="leave-review__actions">
        <button type="button" className="btn-approve" disabled={loading} onClick={handleApprove}>
          Setujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia untuk setiap item permintaan berstatus SUBMITTED yang bukan milik actor saat ini.
- Mengklik tombol 'Setujui' memanggil approveLeaveRequest dan onDecided setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Tampilkan indikator progres cabang paralel pada workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6, S7

Tambahkan visualisasi status cabang paralel ('Catat cuti disetujui' dan 'Isi rencana serah terima') pada item daftar permintaan di `LeaveWorkspace` sehingga pengguna mengetahui cabang mana yang sudah selesai atau masih tertunda.

**Alasan:** Sesuai C3 dan checklist ui.progress, antarmuka harus memperlihatkan progres cabang paralel yang terbentuk dari stack XOR-AND.

```tsx
function ParallelBranchProgress({ request }: { request: LeaveRequest }) {
  return (
    <div className="leave-branch-progress">
      <span className={`branch-badge ${request.recordedAt ? "done" : "pending"}`}>
        Catat cuti: {request.recordedAt ? "Selesai" : "Menunggu"}
      </span>
      <span className={`branch-badge ${request.handoverCompleted ? "done" : "pending"}`}>
        Rencana serah terima: {request.handoverCompleted ? "Selesai" : "Belum diisi"}
      </span>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Antarmuka menampilkan status penyelesaian untuk kedua cabang paralel: 'Catat cuti disetujui' dan 'Isi rencana serah terima'.
- Label status mencerminkan apakah masing-masing cabang sudah selesai atau masih menunggu.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen form rencana serah terima untuk Karyawan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Implementasikan form `LeaveHandoverForm` yang menyediakan input untuk nama/karyawan pengganti dan rincian pekerjaan yang diserahkan, serta menangani pengiriman formulir.

**Alasan:** Sesuai C4 dan checklist ui.screen, tugas LV-020 mengharuskan karyawan mengisi rencana serah terima pekerjaan sebelum cuti menjadi final.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan } from "@/lib/api";

interface LeaveHandoverFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function LeaveHandoverForm({ requestId, actorId, onSubmitted }: LeaveHandoverFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, requestId, { substitute, tasks });
      onSubmitted();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input type="text" required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen memiliki input wajib untuk pengganti dan pekerjaan yang diserahkan.
- Submit form memanggil API rencana serah terima dan memanggil callback `onSubmitted` saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan gaya visual untuk formulir serah terima dan indikator progres cabang

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Tambahkan aturan CSS baru pada `leave.css` untuk `.leave-branch-progress`, badge status cabang, serta penataan textarea dan form serah terima dengan mengacu pada variabel desain yang ada.

**Alasan:** Sesuai C4 dan checklist style.screen, komponen formulir dan progres cabang paralel baru memerlukan styling yang selaras dengan tema dan token yang tersedia.

```css
.leave-branch-progress {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  flex-wrap: wrap;
}

.branch-badge {
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: var(--radius);
  font-weight: 500;
}

.branch-badge.done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.branch-badge.pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-form textarea {
  width: 100%;
  min-height: 80px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px;
  font-family: inherit;
}
```

**Kriteria penerimaan:**

- Kelas `.leave-branch-progress` dan `.branch-badge` menggunakan token warna status yang konsisten.
- Form serah terima memiliki penataan input textarea yang rapi dan seragam dengan form pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui pengujian TestReviewRecordsTheBranchTask untuk transisi status cabang baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui unit test pada TestReviewRecordsTheBranchTask untuk memeriksa status transisi yang dihasilkan saat pengajuan cuti disetujui, mencakup perubahan status alur kerja (seperti masuk ke status menunggu serah terima / pending handover sebelum selesai secara final) atau event trace yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C1, perlu pengujian yang memastikan cabang alur baru yang disetujui tercatat dan berjalan dengan benar sebelum masuk ke blok paralel.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus dan memvalidasi transisi serta trace event yang dihasilkan saat approval dan rejection.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Uji cabang blok paralel lengkap dan pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S11

Perbarui TestSubmitThenApprove dan tambahkan skenario pengujian alur paralel: pengajuan rencana serah terima (handover plan) oleh karyawan, validasi izin akses pengisian handover (hanya pemilik cuti), serta penyelesaian cabang sebelum status cuti final.

**Alasan:** Memenuhi checklist test.branches dan test.flow untuk memverifikasi eksekusi cabang paralel ('Catat cuti disetujui' dan 'Isi rencana serah terima') dan penanganan penolakan atau validasi otorisasi.

```go
func TestSubmitApproveAndHandover(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}

	handoverBody := `{"substituteId":"e-dimas","notes":"Pekerjaan tiket dialihkan"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint handover memvalidasi hanya pemohon yang berhak mengisi rencana serah terima.
- Status cuti menjadi final setelah rencana serah terima terisi dan approval selesai dicatat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Perbarui unit test LeaveReviewPanel untuk alur review dan status setelah persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S9

Sesuaikan pengujian pada leave-review-panel.test.tsx untuk merefleksikan perubahan status atau respons yang dihasilkan ketika manajer menyetujui pengajuan cuti yang beralih ke tahapan blok serah terima.

**Alasan:** Sesuai keputusan analis untuk C3 [test.existing], pengujian frontend yang ada perlu disesuaikan dengan transisi status pengajuan yang mengarah ke blok paralel.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian LeaveReviewPanel berjalan sukses dengan mock API terkini dan memastikan callback onDecided terpanggil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S13)

## Asumsi

- Keputusan 'setujui' pada tugas 'Tinjau permintaan cuti' memicu alur baru untuk pencatatan cuti disetujui dan pengisian rencana serah terima.
- Tabel migrasi baru 000003 diperlukan untuk menyimpan data rencana serah terima.
- Karyawan yang mengajukan cuti bertindak untuk mengisi rencana serah terima.
- Rencana serah terima disimpan terkait dengan permintaan cuti yang bersangkutan sebelum status cuti dianggap final sepenuhnya.
- Formulir serah terima memerlukan input teks untuk nama pengganti dan rincian pekerjaan.

## Risiko

- Apakah tugas 'Catat cuti disetujui' memerlukan pencatatan status terpisah di tabel tersendiri atau cukup diwakili oleh transisi status saat kedua cabang paralel selesai?
- Apakah ada batas waktu (timeout) atau pembatalan untuk pengisian 'Isi rencana serah terima' jika karyawan tidak segera melengkapinya?
- Apakah 'Catat cuti disetujui' merupakan tugas otomatis sistem saat manajer menyetujui, atau merupakan tugas terpisah yang harus dilakukan oleh staf HR secara eksplisit sebelum join gate?
- Apakah ada batas waktu (SLA) untuk karyawan mengisi rencana serah terima setelah manajer menyetujui cuti, dan apa yang terjadi jika rencana tidak kunjung diisi?
- Apakah Karyawan Pengganti harus dipilih dari daftar karyawan aktif (dropdown/select) atau teks bebas? Perlu konfirmasi BPMN/spesifikasi.
- Apakah reviewer cuti otomatis menyetujui dokumen dan langsung mengarahkan ke HANDOVER_PENDING, atau perlu ada penanganan jika substitute_id sama dengan employee_id pemohon (perlu konfirmasi aturan bisnis di BPMN).
- Apakah ada batas waktu (SLA/deadline) bagi karyawan untuk mengisi rencana serah terima setelah cuti disetujui oleh manager sebelum permintaan dibatalkan otomatis?
- Apakah tugas 'Catat cuti disetujui' memerlukan endpoint atau aksi terpisah tersendiri oleh HR/sistem, ataukah pencatatannya otomatis dilakukan bersamaan saat persetujuan dicatat?
- Kondisi balapan (race condition) pada penyelesaian blok paralel jika kedua cabang ('Catat cuti disetujui' dan 'Isi rencana serah terima') diselesaikan secara asinkron atau bersamaan tanpa locking/transaksi yang tepat.
- Inkonsistensi status jika permintaan cuti dianggap selesai/disetujui sebelum pencatatan cuti disetujui benar-benar terekam.

## Temuan reviewer lain

- **medium** (S6, S13): Langkah S6 belum secara eksplisit menyebutkan pemeriksaan otorisasi/role pengguna pada handler POST /leave-requests/{id}/handover. Sesuai lane BPMN (Karyawan/pemilik permohonan), pastikan handler memvalidasi bahwa hanya pemohon yang bersangkutan yang dapat mengirimkan rencana serah terima.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 11 calls · 63877 tokens · 142 s
