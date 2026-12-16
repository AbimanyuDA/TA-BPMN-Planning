# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:32 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND) setelah persetujuan cuti ('Disetujui'), yang mewajibkan penyelesaian tugas 'Catat cuti disetujui' dan pengisian tugas baru 'Isi rencana serah terima' oleh Karyawan. Perubahan mencakup migrasi skema database baru untuk rencana serah terima, logika usecase dan state untuk sinkronisasi cabang paralel, endpoint API baru beserta klien frontend, serta komponen UI formulir serah terima.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimanakah format penyimpanan spesifik untuk teks rencana serah terima di dalam entitas database dan payload API?
- **Perlu dikonfirmasi**: Bagaimana aplikasi harus melacak status penyelesaian paralel antara 'Catat cuti disetujui' dan 'Isi rencana serah terima' secara persisten?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti dan pekerjaan pada tabel rencana serah terima di database?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S4, S5, S6 | S8 | S12 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | S5 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S2, S4, S5, S6 | S7 | S12, S13 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S7, S9, S10, S11 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel rencana serah terima dan pembaruan check constraint status cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan migrasi SQL baru untuk memperbarui constraint status pada tabel `leave_requests` (menambahkan status terkait proses paralel seperti 'AWAITING_HANDOVER' dan 'COMPLETED' / penyesuaian status) serta membuat tabel `handover_plans` yang mencatat siapa penggantinya (`substitute_id`) dan rincian pekerjaan yang diserahkan (`tasks_description`).

**Alasan:** Sesuai keputusan analis dan perubahan BPMN C4 (aktivitas 'Isi rencana serah terima') serta C3 (stack paralel XOR-AND), cuti baru berstatus final setelah serah terima diisi. Constraint status di `leave_requests` perlu diubah untuk mendukung siklus status baru dan tabel `handover_plans` dibuat mengacu pada foreign key `leave_requests` dan `employees`.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_HANDOVER'));

CREATE TABLE handover_plans (
    request_id        UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id     TEXT NOT NULL REFERENCES employees (id),
    tasks_description TEXT NOT NULL CHECK (char_length(tasks_description) > 0),
    created_at        TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql dapat dieksekusi tanpa error pada skema database yang ada.
- Constraint tabel leave_requests mengizinkan status baru yang diperlukan untuk alur persetujuan dan serah terima.
- Tabel handover_plans terbentuk dengan foreign key yang valid ke leave_requests(id) dan employees(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S3. Buat file rollback migrasi untuk tabel handover_plans

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback untuk menghapus tabel `handover_plans` dan mengembalikan constraint status `leave_requests` ke versi sebelumnya.

**Alasan:** Setiap file migrasi .up.sql memerlukan padanan .down.sql yang simetris sesuai konvensi pengelolaan migrasi pada backend.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Skrip migrasi rollback down dapat berjalan bersih dan mengembalikan skema ke revisi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Implementasikan fungsi SaveHandoverPlan pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan metode `SaveHandoverPlan` pada `Store` yang menyimpan data serah terima ke `handover_plans`, memperbarui status `leave_requests` jika semua syarat percabangan paralel terpenuhi, serta mencatat entri jejak ke `leave_events` di dalam satu transaksi pgx.

**Alasan:** Mengikuti pola transaksi `SaveDecision` yang menggunakan `pgx.BeginFunc`, update guard status, dan pencatatan audit log `event`.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, substituteID, tasks string, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, substitute_id, tasks_description, created_at)
VALUES ($1, $2, $3, NOW())`, reqID, substituteID, tasks)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`, reqID)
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

- Metode SaveHandoverPlan mengembalikan domain.ErrConflict jika status permintaan cuti tidak memenuhi guard.
- Data serah terima berhasil dimasukkan ke handover_plans dan baris audit dibuat di leave_events saat transaksi berhasil.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui status, validasi keputusan, dan model serah terima pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceHandover ('LV-020'), status atau penanda penyelesaian cabang paralel serah terima, serta validasi bahwa cuti yang disetujui masuk ke status paralel atau membutuhkan rencana serah terima sebelum berstatus final.

**Alasan:** Sesuai perubahan C1, C3, dan C4, ketika manajer menyetujui permintaan cuti, proses memasuki percabangan paralel XOR-AND stack (pencatatan cuti disetujui dan pengisian rencana serah terima oleh karyawan). Cuti hanya final setelah rencana serah terima diisi.

```go
const (
	TraceHandover = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("rencana serah terima belum diisi")
	ErrAlreadyHandedOver = errors.New("rencana serah terima sudah diserahkan")
)

type HandoverPlan struct {
	DelegateID  string    `json:"delegateId"`
	TaskDetails string    `json:"taskDetails"`
	SubmittedAt time.Time `json:"submittedAt"`
}

// Decide validates manager review and initiates approval/rejection.
func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Domain menyediakan konstanta TraceHandover bernilai 'LV-020'.
- Persetujuan permintaan cuti (DecisionApprove) memperbarui status permintaan cuti ke StatusApproved dan mencatat reviewer.
- Error domain didefinisikan jika proses lanjutan dipanggil tanpa rencana serah terima.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan method SubmitHandover dan verifikasi penyelesaian cabang blok paralel pada service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan input HandoverInput dan method SubmitHandover pada Service untuk menyelesaikan cabang 'Isi rencana serah terima' (LV-020). Pastikan bahwa aksi setelah blok paralel memeriksa kedua cabang telah lengkap (cuti tercatat disetujui dan serah terima telah diisi) sebelum status cuti difinalisasi.

**Alasan:** Memenuhi checklist usecase.complete_each dan usecase.after_block, di mana setiap cabang paralel dicatat secara independen dan langkah setelah blok menolak berjalan jika rencana serah terima belum selesai diisi.

```go
type HandoverInput struct {
	DelegateID  string `json:"delegateId"`
	TaskDetails string `json:"taskDetails"`
}

// SubmitHandover completes the parallel branch LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusApproved {
		return domain.LeaveRequest{}, domain.ErrNotPending
	}
	if strings.TrimSpace(in.DelegateID) == "" || strings.TrimSpace(in.TaskDetails) == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverRequired
	}
	// Simpan status serah terima dan log event TraceHandover (LV-020)
	return s.Store.SaveHandover(ctx, req.ID, in.DelegateID, in.TaskDetails, domain.TraceHandover)
}

// EnsureParallelComplete guards any step following the parallel join.
func (s Service) EnsureParallelComplete(req domain.LeaveRequest) error {
	if req.Status != domain.StatusApproved || req.HandoverPlan == nil {
		return domain.ErrHandoverRequired
	}
	return nil
}
```

**Kriteria penerimaan:**

- Hanya karyawan pengaju (actor.ID == req.EmployeeID) yang dapat mengisi rencana serah terima.
- SubmitHandover mengembalikan error jika status cuti belum disetujui (StatusApproved).
- Tersedia method verifikasi (usecase.after_block) yang menolak aksi pasca-blok paralel jika rencana serah terima belum terisi.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute dan handler HTTP rencana serah terima tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Tambahkan endpoint POST /api/v1/leave-requests/{id}/handover pada Handler.Register dan implementasikan handler handover untuk menerima input serah terima dan meneruskannya ke Service.SubmitHandover.

**Alasan:** Sesuai checklist api.endpoint dan api.parallel, endpoint ini mengeksekusi cabang paralel pengisian rencana serah terima (LV-020) oleh karyawan terkait.

```go
// In Handler.Register:
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover) // LV-020

type handoverInput struct {
	DelegateID  string `json:"delegateId"`
	TaskDetails string `json:"taskDetails"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput{
		DelegateID:  in.DelegateID,
		TaskDetails: in.TaskDetails,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/handover terdaftar pada router.
- Request body didekode ke handoverInput dan didelegasikan ke Service.SubmitHandover.
- Error ditangani via fail(w, r, err) dan respons sukses mengembalikan status 200 beserta data permintaan cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi submitHandoverPlan pada klien frontend API

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Definisikan tipe HandoverPlanInput dan buat fungsi submitHandoverPlan untuk memanggil POST /leave-requests/{id}/handover menggunakan helper api().

**Alasan:** Menyediakan pemanggilan API dari UI untuk menyelesaikan cabang paralel 'Isi rencana serah terima' (LV-020).

```typescript
export interface HandoverPlanInput {
  delegateId: string;
  taskDetails: string;
}

/** LV-020 Isi rencana serah terima */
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

- Tipe HandoverPlanInput diekspor dengan properti delegateId dan taskDetails.
- submitHandoverPlan memanggil endpoint POST /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id yang sesuai.
- Fungsi mengembalikan promise bernilai LeaveRequest yang diperbarui.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan pengisian rencana serah terima pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Modifikasi `LeaveWorkspace` untuk menyertakan komponen atau pemicu `LeaveHandoverForm` ketika ada permintaan cuti yang disetujui dan menunggu pengisian rencana serah terima oleh karyawan aktif.

**Alasan:** Memenuhi checklist ui.decision / tindakan pengguna pada workspace di mana alur pasca-persetujuan memerlukan tindak lanjut rencana serah terima dari aktor Karyawan.

```tsx
// Di dalam render LeaveWorkspace untuk lane karyawan:
const pendingHandover = requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_HANDOVER"
);

return (
  <main className="leave-page">
    {/* ... header dan daftar cuti ... */}
    {pendingHandover && (
      <section className="leave-card">
        <h2>Tindak Lanjut Serah Terima</h2>
        <LeaveHandoverForm
          requestId={pendingHandover.id}
          onSubmitHandover={async (id, payload) => {
            // panggil API submit handover lalu reload
            reload();
          }}
        />
      </section>
    )}
  </main>
);
```

**Kriteria penerimaan:**

- Jika terdapat cuti karyawan yang membutuhkan rencana serah terima, form serah terima ditampilkan di workspace.
- Setelah form berhasil dikirim, fungsi `reload()` dipanggil untuk memperbarui data permintaan cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Perbarui pemetaan STATUS_LABEL untuk mendukung status rencana serah terima dan status terkait

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan label teks berbahasa Indonesia untuk status yang terkait dengan tahapan serah terima dan penyelesaian cuti (seperti AWAITING_HANDOVER atau HANDOVER_SUBMITTED) pada objek STATUS_LABEL.

**Alasan:** Sesuai keputusan analis pada C4 [ui.status_label] dan implementasi tabel cuti (leave-list.tsx) yang bergantung pada STATUS_LABEL untuk menampilkan status setiap permintaan.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_HANDOVER: "Menunggu rencana serah terima",
  HANDOVER_SUBMITTED: "Serah terima diajukan",
  RECORDED: "Tercatat final",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri label untuk status baru terkait serah terima cuti.
- Komponen yang menggunakan STATUS_LABEL tidak mengalami error kompilasi saat menampilkan status tersebut.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir `LeaveHandoverForm` yang memungkinkan aktor Karyawan mengisi siapa yang menggantikan (replacement/substitute) dan pekerjaan apa yang diserahkan (tasks/handover notes) untuk permintaan cuti tertentu.

**Alasan:** C4 mendefinisikan aktivitas 'Isi rencana serah terima' (Karyawan) di mana karyawan harus menentukan siapa yang menggantikan dan pekerjaan yang diserahkan.

```tsx
import { FormEvent, useState } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  onSubmitHandover: (requestId: string, payload: { substituteId: string; tasks: string }) => Promise<void>;
  onSuccess?: () => void;
}

export function LeaveHandoverForm({ requestId, onSubmitHandover, onSuccess }: LeaveHandoverFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await onSubmitHandover(requestId, { substituteId, tasks });
      onSuccess?.();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={handleSubmit}>
      <h3>Rencana Serah Terima</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Kirim Rencana Serah Terima"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen me-render input untuk pengganti dan textarea untuk pekerjaan yang diserahkan.
- Form menolak submit jika kolom wajib belum terisi.
- Memanggil callback onSubmitHandover dengan requestId dan payload yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan gaya CSS untuk form serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Tambahkan definisi CSS kelas `.leave-handover-form` pada `leave.css` agar formulir rencana serah terima memiliki tata letak dan spacing yang konsisten dengan formulir cuti lainnya.

**Alasan:** Sesuai checklist style.screen pada C4 untuk menyelaraskan tampilan form serah terima dengan token dan kartu cuti yang ada.

```css
.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-handover-form textarea {
  min-height: 80px;
  resize: vertical;
}

.leave-status--awaiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Kelas `.leave-handover-form` dan badge status baru memiliki styling sesuai variabel CSS di globals.css.
- Komponen form serah terima tertata rapi dan responsif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui dan lengkapi unit test service untuk alur persetujuan, cabang paralel, dan serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S11

Perbarui `TestReviewRecordsTheBranchTask` serta tambahkan kasus pengujian untuk memastikan cabang persetujuan memicu status yang sesuai, menguji kondisi saat salah satu cabang (rencana serah terima) masih terbuka atau selesai, serta pengujian penolakan.

**Alasan:** Sesuai keputusan C1, C3, dan C4, pengujian service perlu memvalidasi cabang persetujuan ('Disetujui'), alur pengisian rencana serah terima, dan verifikasi status ketika cabang paralel masih terbuka maupun telah diselesaikan seluruhnya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Keputusan disetujui membuka cabang paralel serah terima
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status approved, got %s", got.Status)
	}

	// Pengisian rencana serah terima menyelesaikan salah satu cabang
	handoverInput := domain.HandoverPlanInput{ReplacementID: "e-dimas", Tasks: "Tugas A"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, handoverInput)
	if err != nil {
		t.Fatalf("unexpected handover error: %v", err)
	}
	if updated.HandoverPlan == nil {
		t.Fatal("expected handover plan to be recorded")
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur keputusan approve dan reject sesuai trace yang diharapkan
- Pengujian memverifikasi penyimpanan rencana serah terima oleh karyawan pemilik permohonan
- Pengujian memverifikasi kondisi percabangan ketika serah terima belum diisi vs sudah diisi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Buat pengujian komponen form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S11

Buat unit test komponen UI `LeaveHandoverForm` untuk memvalidasi elemen form input pengganti dan pekerjaan yang diserahkan, serta memastikan pemanggilan API `submitHandoverPlan` berjalan saat form disubmit.

**Alasan:** Sesuai perubahan C4 dan checklist test.ui, diperlukan pengujian komponen baru untuk memastikan input rencana serah terima memvalidasi isian dan mengirimkan payload yang sesuai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover plan with replacement and tasks", async () => {
    const user = userEvent.setup();
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    await user.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText("Tugas yang diserahkan"), "Pekerjaan proyek A");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      replacementId: "e-dimas",
      tasks: "Pekerjaan proyek A",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen form me-render input pengganti dan rincian pekerjaan
- Pengujian memverifikasi API submitHandoverPlan dipanggil dengan argumen yang benar ketika tombol submit diklik
- Fungsi callback onSubmitted terpanggil setelah submit berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan tinjau permintaan cuti sudah ditangani oleh fungsi Decide pada domain yang memeriksa status dan peran.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Visualisasi progres cabang paralel belum ada pada layar workspace saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur tinjau dan setujui dasar tanpa memerlukan perubahan kode uji saat ini.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: tidak berlaku (Validasi kesalahan umum sudah ditangani oleh mekanisme error standar API yang ada.)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S13)

## Asumsi

- Rencana serah terima diisi oleh karyawan setelah cuti disetujui sebagai bagian dari tugas paralel.
- Struktur database sudah mengakomodasi tabel event dan log penelusuran tugas.
- Perubahan struktur XOR-AND stack pada proses cuti saat ini baru di tingkat pemodelan BPMN dan belum memerlukan penambahan tabel atau kolom baru di database.
- Catatan mengenai rencana serah terima pada catatan diagram bersifat informatif untuk pengembangan selanjutnya.
- Karyawan yang mengajukan cuti adalah pihak yang wajib mengisi rencana serah terima.
- Formulir rencana serah terima membutuhkan masukan teks untuk nama pengganti dan deskripsi pekerjaan yang diserahkan.

## Risiko

- Apakah 'Catat cuti disetujui' memerlukan pencatatan ke tabel terpisah atau cukup berupa event/status dalam tabel leave_requests sebelum menunggu rencana serah terima diisi?
- Apakah batas waktu pengisian rencana serah terima ditentukan sebelum permohonan cuti dinyatakan kedaluwarsa jika karyawan tidak mengisinya?
- Apakah rencana serah terima mengubah status permintaan cuti menjadi status baru yang final (misalnya FINAL / HANDOVER_SUBMITTED) atau tetap APPROVED perlu dikonfirmasi dengan spesifikasi proses BPMN.
- Daftar nilai status yang tepat (misal AWAITING_HANDOVER vs APPROVED) untuk menandai bahwa cuti telah disetujui namun menunggu serah terima perlu diselaraskan dengan kontrak skema backend dan BPMN.
- Apakah karyawan pengganti harus dipilih melalui dropdown daftar karyawan aktif atau cukup input teks biasa belum ditentukan dalam diagram proses.
- Apakah pengisian rencana serah terima memerlukan validasi bahwa pengganti tidak boleh sama dengan pemohon cuti itu sendiri?
- Apakah ada batasan waktu (deadline/SLA) antara persetujuan manajer dan pengisian rencana serah terima oleh karyawan sebelum permintaan cuti otomatis dibatalkan atau kedaluwarsa?
- Apakah delegate (karyawan pengganti) perlu memberikan konfirmasi persetujuan penerimaan tugas serah terima sebelum blok paralel join dianggap selesai?
- Apakah permohonan cuti yang telah disetujui namun rencana serah terima belum diisi memiliki status terpisah (misal: AWAITING_HANDOVER) atau tetap APPROVED dengan flag kelengkapan cabang?
- Terjadi inkonsistensi status atau deadlock jika cabang 'Catat cuti disetujui' dan 'Isi rencana serah terima' diselesaikan secara asinkron tanpa mekanisme kunci (locking/transaksi) yang tepat saat memeriksa selesainya join block.
- Perbedaan format URL endpoint antara adapter HTTP backend dan klien frontend berpotensi menyebabkan kegagalan integrasi saat runtime.

## Temuan reviewer lain

- **medium** (S6, S7): Endpoint backend yang didaftarkan pada langkah S6 adalah '/api/v1/leave-requests/{id}/handover', sedangkan helper API frontend pada S7 memanggil '/leave-requests/{id}/handover'. Perlu dipastikan path konsisten dengan prefix API backend agar pemanggilan tidak menghasilkan 404.
- **medium** (S8, S9): Pada checklist yang dikesampingkan, 'ui.progress' diabaikan karena belum ada visualisasi progres cabang paralel. Namun, karena ada stack AND paralel ('Catat cuti disetujui' dan 'Isi rencana serah terima'), UI perlu menampilkan status atau indikator bahwa permintaan cuti sedang menunggu penyelesaian serah terima atau pencatatan agar pengguna memahami posisi tahapan proses.
- **low** (S5, S6): Pastikan validasi otorisasi di handler S6 dan service S5 memverifikasi bahwa pengisi rencana serah terima adalah karyawan pemilik permintaan cuti yang bersangkutan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 72496 tokens · 65 s
