# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:37 UTC

## Ringkasan

Rencana perubahan menambahkan aktivitas pengisian rencana serah terima tugas oleh karyawan setelah permintaan cuti disetujui. Langkah-langkah mencakup penambahan tabel dan migrasi database untuk handover plan, penyesuaian fungsi domain Decide dan service aplikasi, penyediaan endpoint HTTP dan integrasi API client frontend, pembuatan komponen form serah terima pada UI workspace karyawan, serta penambahan unit test backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi task 'Isi rencana serah terima' (Karyawan) memengaruhi alur status lanjutan pada sistem?
- **Perlu dikonfirmasi**: Format data apa saja yang harus dicakup secara rinci dalam teks rencana serah terima selain nama pengganti dan pekerjaan yang diserahkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S11 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8, S9, S10 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel rencana serah terima dan pembaruan check constraint status

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Menambahkan migration file 000003_handover_plan.up.sql untuk membuat tabel handover_plans yang mencatat delegate_id dan handover_tasks, serta memperbarui check constraint status pada leave_requests untuk mendukung status baru seperti AWAITING_HANDOVER jika diperlukan.

**Alasan:** Sesuai keputusan analis dan catatan pada diagram C3 bahwa rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan sebelum cuti final. Migrasi baru harus dibuat mengikuti penomoran migrasi terakhir (000002_demo_employees.up.sql).

```sql
CREATE TABLE handover_plans (
    request_id     UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    delegate_id    TEXT NOT NULL REFERENCES employees (id),
    handover_tasks TEXT NOT NULL CHECK (char_length(handover_tasks) > 0),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dijalankan tanpa error pada database PostgreSQL.
- Tabel handover_plans terbuat dengan foreign key ke leave_requests(id) dan employees(id).
- Constraint status pada leave_requests mengizinkan status 'AWAITING_HANDOVER'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk tabel rencana serah terima

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Menambahkan migration file rollback 000003_handover_plan.down.sql untuk menghapus tabel handover_plans dan mengembalikan constraint status tabel leave_requests ke kondisi semula.

**Alasan:** Setiap file migrasi up membutuhkan padanan file down untuk mendukung proses rollback migrasi database secara bersih.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error untuk membatalkan skema migrasi 000003.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method SaveHandoverPlan pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveHandoverPlan pada struct Store di package postgres untuk menyimpan data rencana serah terima ke tabel handover_plans dan memperbarui status leave_requests ke APPROVED dalam satu transaksi.

**Alasan:** Cuti baru final setelah rencana serah terima diisi, sehingga diperlukan fungsi repository penyimpanan serah terima dan pembaruan status cuti yang memicu pencatatan audit log / leave_events.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID, delegateID, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, delegate_id, handover_tasks, created_at)
VALUES ($1::uuid, $2, $3, now())`, reqID, delegateID, tasks)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`, reqID)
		if err != nil {
			return fmt.Errorf("finalize leave request: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan berhasil memasukkan data ke handover_plans.
- Status leave_requests diperbarui menjadi 'APPROVED' jika status sebelumnya adalah 'AWAITING_HANDOVER'.
- Mengembalikan domain.ErrConflict jika leave request tidak ditemukan atau tidak berada pada status yang diharapkan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui fungsi Decide domain untuk mendukung alur percabangan baru saat disetujui

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sesuaikan implementasi fungsi Decide pada domain/leave_request.go agar tetap konsisten dengan transisi status saat DecisionApprove dieksekusi sebelum berlanjut ke tahap pengisian serah terima.

**Alasan:** Sesuai keputusan analis C1 [usecase.branch] dan E11, fungsi Decide menangani transisi keputusan manajer.

```go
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

- Fungsi Decide mengembalikan error ErrForbidden jika reviewer bukan manajer.
- Fungsi Decide mengembalikan error ErrNotPending jika status bukan SUBMITTED.
- Fungsi Decide mengembalikan status StatusApproved ketika decision adalah DecisionApprove.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S5. Tambahkan method penanganan rencana serah terima pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Tambahkan definisi tipe HandoverPlanInput beserta metode SubmitHandoverPlan pada application.Service untuk memvalidasi aktor karyawan pemohon, memeriksa kelengkapan data rencana serah terima, dan memperbarui data permintaan cuti.

**Alasan:** C3 menambahkan aktivitas LV-020 'Isi rencana serah terima' (Karyawan) yang membutuhkan validasi pemilik request dan validasi kelengkapan data serah terima.

```go
type HandoverPlanInput struct {
	HandoverTo string `json:"handoverTo"`
	Tasks      string `json:"tasks"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	a, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != a.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	in.HandoverTo = strings.TrimSpace(in.HandoverTo)
	in.Tasks = strings.TrimSpace(in.Tasks)
	if in.HandoverTo == "" || in.Tasks == "" {
		return domain.LeaveRequest{}, domain.ErrInvalidHandover
	}
	req.HandoverTo = in.HandoverTo
	req.HandoverTasks = in.Tasks
	if err := s.Store.SaveHandoverPlan(ctx, req, "LV-020"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Method SubmitHandoverPlan menolak aktor yang bukan pemilik pengajuan cuti dengan ErrForbidden.
- Method menolak isian kosong untuk HandoverTo atau Tasks dengan domain.ErrInvalidHandover.
- Method berhasil menyimpan rencana serah terima melalui Store dengan trace LV-020.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route endpoint dan pemetaan error HTTP untuk rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `fail` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Tambahkan route POST /api/v1/leave-requests/{id}/handover-plan pada mux Register, buat fungsi handoverPlan untuk memproses request pengisian rencana serah terima, serta tambahkan pemetaan error domain.ErrInvalidHandover ke status HTTP 400 Bad Request pada fungsi fail.

**Alasan:** Sesuai checklist api.endpoint dan api.errors untuk menangani aturan validasi pengisian serah terima dan pemetaan kode HTTP.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover-plan", h.handoverPlan)
}

func (h Handler) handoverPlan(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

// Pada fail(w, r, err), tambahkan pemetaan:
// case errors.Is(err, domain.ErrInvalidHandover):
//     http.Error(w, jsonError("INVALID_HANDOVER", "Rencana serah terima wajib diisi lengkap"), http.StatusBadRequest)
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover-plan terdaftar pada HTTP handler.
- Mengembalikan status 400 Bad Request dengan code INVALID_HANDOVER jika data rencana serah terima tidak valid.
- Mengembalikan status 403 Forbidden jika aktor bukan pemohon pengajuan cuti.
- Mengembalikan status 200 OK beserta data yang diperbarui jika pengisian rencana serah terima sukses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk rencana serah terima

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5

Definisikan tipe data request HandoverPlanInput dan fungsi submitHandoverPlan untuk memanggil endpoint POST /leave-requests/{id}/handover-plan.

**Alasan:** Checklist api.client mensyaratkan fungsi client frontend beserta tipe request dan responsenya untuk interaksi UI dengan API baru.

```ts
export interface HandoverPlanInput {
  handoverTo: string;
  tasks: string;
}

/** C3 (LV-020) Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover-plan`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan melakukan HTTP POST ke path /leave-requests/{id}/handover-plan.
- Header X-Actor-Id dikirimkan sesuai dengan actorId pemanggil.
- Mengembalikan Promise<LeaveRequest> saat permintaan berhasil diproses.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui pemetaan label status untuk status serah terima

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan pemetaan label bahasa Indonesia untuk status pengajuan cuti baru yang membutuhkan serah terima (AWAITING_HANDOVER) ke dalam status.ts agar dapat ditampilkan seragam di seluruh daftar dan panel cuti.

**Alasan:** Sesuai dengan review dan checklist ui.status_label untuk aktivitas baru 'Isi rencana serah terima', status peralihan sebelum persetujuan final cuti perlu memiliki label resmi dalam antarmuka.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  AWAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci AWAITING_HANDOVER dengan nilai terjemahan 'Menunggu serah terima'
- Komponen tabel LeaveList merender badge status 'Menunggu serah terima' saat status pengajuan adalah AWAITING_HANDOVER

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat komponen formulir rencana serah terima tugas cuti

**CREATE** `frontend/features/leave/handover-form.tsx` · `HandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen HandoverForm yang menampilkan formulir pengisian rencana serah terima bagi karyawan untuk pengajuan cuti yang berstatus menunggu serah terima. Formulir mencakup input karyawan pengganti dan rincian pekerjaan yang diserahkan, serta pemanggilan aksi submit.

**Alasan:** Memenuhi checklist ui.screen untuk C3 (Isi rencana serah terima) agar karyawan pemohon cuti dapat memasukkan detail serah terima tugas sebelum cuti disetujui secara final.

```tsx
import { useState, type FormEvent } from "react";

interface HandoverFormProps {
  requestId: string;
  onSubmit: (requestId: string, handover: { delegateEmployeeId: string; tasksDescription: string }) => Promise<void>;
}

export function HandoverForm({ requestId, onSubmit }: HandoverFormProps) {
  const [delegateEmployeeId, setDelegateEmployeeId] = useState("");
  const [tasksDescription, setTasksDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit(requestId, { delegateEmployeeId, tasksDescription });
    } catch (e: any) {
      setError(e?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="handover-form-title">
      <h2 id="handover-form-title">Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input required value={delegateEmployeeId} onChange={(e) => setDelegateEmployeeId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasksDescription} onChange={(e) => setTasksDescription(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Simpan Rencana Serah Terima</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverForm merender input karyawan pengganti dan textarea deskripsi serah terima pekerjaan
- Formulir memanggil prop onSubmit dengan data { delegateEmployeeId, tasksDescription } saat disubmit
- Menampilkan pesan error jika pemanggilan submit gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan formulir rencana serah terima di workspace cuti karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6, S7

Mengintegrasikan HandoverForm ke dalam LeaveWorkspace sehingga ketika terdapat pengajuan cuti milik aktor aktif yang berstatus AWAITING_HANDOVER, formulir serah terima ditampilkan untuk diisi.

**Alasan:** Menghubungkan form serah terima ke layar utama cuti pemohon sesuai alur aktivitas serah terima pada BPMN.

```tsx
// Di dalam render LeaveWorkspace:
const pendingHandover = requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_HANDOVER"
);

return (
  <main className="leave-page">
    {/* header & filter aktor */}
    <div className="leave-grid">
      <div>
        {pendingHandover ? (
          <HandoverForm
            requestId={pendingHandover.id}
            onSubmit={async (id, data) => {
              await submitHandoverPlan(id, data);
              reload();
            }}
          />
        ) : (
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        )}
      </div>
      <LeaveList title="Permintaan cuti Anda" requests={myRequests} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Jika ada permintaan berstatus AWAITING_HANDOVER milik karyawan aktif, HandoverForm ditampilkan pada panel kiri
- Setelah rencana serah terima disubmit, daftar permintaan memuat ulang data terbaru via reload()

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S11. Perbarui pengujian TestReviewRecordsTheBranchTask untuk percabangan peninjauan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui pengujian pada service_test.go agar memverifikasi status dan trace yang dihasilkan saat pengajuan cuti disetujui atau ditolak sesuai dengan percabangan baru alur peninjauan cuti.

**Alasan:** Sesuai keputusan analis C1 dan checklist test.branches, TestReviewRecordsTheBranchTask harus menguji percabangan peninjauan cuti saat hasil peninjauan adalah 'Disetujui' maupun 'Ditolak'.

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

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error untuk keputusan persetujuan dan penolakan.
- Status dan trace log pada store mencatat hasil cabang yang tepat sesuai keputusan manajer.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Tambahkan pengujian service untuk alur pengisian rencana serah terima dan pengecekan izin

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9, S10

Tambahkan pengujian unit service untuk alur penyerahan rencana serah terima (handover plan), termasuk validasi aktor (permission check), keberhasilan transisi status ke final, dan penolakan jika kondisi tidak sesuai.

**Alasan:** Perubahan C3 menambahkan aktivitas 'Isi rencana serah terima' oleh Karyawan yang membuat cuti menjadi final, sehingga diperlukan pengujian alur layanan (service flow) dan otorisasi.

```go
func TestHandoverPlanFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	t.Run("unauthorized actor cannot submit handover", func(t *testing.T) {
		_, err := svc.SubmitHandover(context.Background(), "e-dimas", created.ID, "e-budi", "Task handover")
		if !errors.Is(err, domain.ErrForbidden) {
			t.Fatalf("want ErrForbidden, got %v", err)
		}
	})

	t.Run("applicant can submit handover", func(t *testing.T) {
		got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, "e-dimas", "Dokumentasi dan tiket")
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if got.HandoverDelegateID != "e-dimas" {
			t.Fatalf("unexpected handover delegate: %s", got.HandoverDelegateID)
		}
	})
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa hanya pemilik pengajuan cuti yang dapat mengisi rencana serah terima.
- Pengujian memverifikasi bahwa pengisian serah terima berhasil menyimpan data delegasi dan rincian pekerjaan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Buat komponen test untuk form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 90%

Bergantung pada: S8, S9, S10

Buat pengujian komponen antarmuka pengguna untuk form rencana serah terima yang memverifikasi input delegate dan pekerjaan serahan ditampilkan serta dikirimkan dengan benar ke API.

**Alasan:** Checklist test.ui mewajibkan pengujian komponen terhadap layar baru/berubah (Isi rencana serah terima) terkait apa yang ditampilkan dan dikirim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders fields and submits handover plan", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmit} />);

    await user.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText("Pekerjaan yang Diserahkan"), "Deploy dan monitoring");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana" }));

    expect(onSubmit).toHaveBeenCalledWith({
      delegateId: "e-dimas",
      tasks: "Deploy dan monitoring",
    });
  });
});
```

**Kriteria penerimaan:**

- Komponen pengujian memvalidasi keberadaan kolom input pengganti dan rincian tugas.
- Submit form memanggil fungsi callback/API dengan nilai input yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Status dan transisi data cuti yang disetujui sudah ditangani oleh model domain yang ada tanpa memerlukan state machine tambahan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan sudah menyediakan tombol setujui yang sesuai dengan aksi persetujuan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung opsi persetujuan (approve) yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: tidak berlaku (Menggunakan kelas gaya yang sudah ada pada modul leave tanpa perlu menambah file gaya baru.)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8, S10)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S13)

## Asumsi

- Keputusan 'setujui' menggunakan nilai dan aturan yang sudah ada pada domain tanpa perubahan pada status akhir APPROVED.
- Rencana serah terima disimpan terkait dengan permintaan cuti yang bersangkutan.
- Hanya karyawan pemohon cuti yang dapat mengisi rencana serah terima untuk permintaannya sendiri.

## Risiko

- Apakah transisi saat persetujuan manajer langsung memindahkan status cuti ke 'AWAITING_HANDOVER' atau apakah ada kondisi di mana serah terima tidak diwajibkan sehingga bisa langsung 'APPROVED'?
- Apakah pengisian rencana serah terima memiliki batas waktu kedaluwarsa setelah persetujuan manajer, dan apakah ada status dokumen intermediate baru (misal: PENDING_HANDOVER) sebelum cuti benar-benar dinyatakan final?
- Apakah pengisian rencana serah terima memiliki batas waktu kedaluwarsa setelah persetujuan manajer diberikan?
- Apakah pengisian rencana serah terima memiliki batas waktu maksimal setelah persetujuan manajer sebelum permintaan cuti otomatis dibatalkan atau kedaluwarsa?
- Apakah pengisian rencana serah terima hanya dapat dilakukan jika pengajuan cuti berstatus APPROVED atau dapat diisi saat SUBMITTED perlu dipastikan kembali pada alur BPMN.
- Perlu dipastikan penamaan enum status serah terima (misalnya AWAITING_HANDOVER) konsisten antara backend API dan frontend status mapping.
- Transisi status cuti saat persetujuan perlu dipastikan selaras agar permintaan cuti tidak langsung berstatus APPROVED sebelum rencana serah terima berhasil diisi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverPlanFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 10 calls · 54487 tokens · 70 s
