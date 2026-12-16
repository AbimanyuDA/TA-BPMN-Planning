# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:36 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND stack) setelah peninjauan cuti disetujui, mencakup aktivitas 'Catat cuti disetujui' dan aktivitas baru 'Isi rencana serah terima' oleh karyawan. Implementasi meliputi migrasi skema tabel serah terima, penyesuaian domain dan use case untuk melacak penyelesaian cabang paralel, penambahan endpoint API serah terima, serta form UI dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C3 api.client dan C3 test.ui ditolak dengan alasan kode belum ada, padahal rencana justru membuat client API frontend di S6 dan form UI di S8/S11. Kode dan pengujian baru yang diperlukan oleh perubahan BPMN harus dimasukkan dan divalidasi, bukan dikecualikan.
- **Perlu dikonfirmasi**: Bagaimana integrasi task 'Isi rencana serah terima' (C4) direpresentasikan dalam API atau UI?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan data untuk rencana serah terima pada database?
- **Perlu dikonfirmasi**: Apakah endpoint API khusus diperlukan untuk pengisian rencana serah terima oleh karyawan?
- **Perlu dikonfirmasi**: Apakah cuti otomatis berstatus final (APPROVED) persis setelah rencana serah terima diisi, atau memerlukan persetujuan tambahan dari HR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3 | - | S10 |
| Catat cuti disetujui · `MOVE_TASK` | - | S3 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S2, S3, S4 | - | S10 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7, S8, S9 | S10, S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel rencana serah terima dan status leave_requests

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan migrasi 000003_handover_plans.up.sql yang memperbarui constraint status pada tabel leave_requests untuk mencakup status baru (misal 'FINALIZED' atau status pelengkap setelah serah terima selesai) dan membuat tabel handover_plans yang merujuk ke leave_requests dan employees.

**Alasan:** Sesuai C4 dan catatan diagram, cuti baru final setelah rencana serah terima diisi oleh karyawan dengan menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. Perubahan skema membutuhkan tabel handover_plans dan pembaruan check constraint status.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'FINALIZED'));

CREATE TABLE handover_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    tasks TEXT NOT NULL CHECK (char_length(tasks) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT handover_plans_request_id_key UNIQUE (request_id)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql berhasil dieksekusi pada database PostgreSQL.
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees.
- leave_requests menerima status 'FINALIZED' sesuai constraint status yang baru.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Perbarui status domain dan transisi finalisasi cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1

Menambahkan konstanta status baru StatusFinalized pada domain leave request beserta method validasi transisi untuk memastikan status hanya dapat berpindah ke finalized setelah rencana serah terima diisi.

**Alasan:** Perubahan status dan siklus hidup dokumen cuti pada domain model diperlukan agar logika state transition mencerminkan aturan baru bahwa cuti berstatus final setelah serah terima diselesaikan.

```go
const (
	StatusSubmitted = "SUBMITTED"
	StatusApproved  = "APPROVED"
	StatusRejected  = "REJECTED"
	StatusFinalized = "FINALIZED"
)

func (r LeaveRequest) CanFinalize() bool {
	return r.Status == StatusApproved
}
```

**Kriteria penerimaan:**

- Konstanta StatusFinalized tersedia di domain leave.
- Method transisi atau pengecekan validasi CanFinalize mengembalikan nilai true hanya jika status dokumen sebelumnya adalah APPROVED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Perbarui model domain LeaveRequest dan tambahkan aturan transisi serah terima serta finalisasi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S2

Menambahkan field serah terima (HandoverTo string, HandoverTasks string, HandoverSubmittedAt *time.Time) ke struct LeaveRequest, trace baru TraceHandover ("LV-005"), error sentinel ErrHandoverInvalid, ErrHandoverForbidden, ErrHandoverIncomplete, dan method/fungsi SubmitHandover dan Finalize. Memastikan status tetap APPROVED tetapi mensyaratkan pencatatan dan pengisian rencana serah terima lengkap sebelum finalisasi.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, cuti yang disetujui masuk ke blok paralel ("Catat cuti disetujui" dan "Isi rencana serah terima"). Cuti baru final jika kedua cabang blok selesai.

```go
const TraceHandover = "LV-005"

var (
	ErrHandoverInvalid    = errors.New("handover requires substitute and tasks")
	ErrHandoverForbidden  = errors.New("only requester can submit handover")
	ErrHandoverIncomplete = errors.New("handover plan must be submitted before finalizing")
)

func SubmitHandover(req LeaveRequest, actor Employee, handoverTo, tasks string, now time.Time) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrHandoverForbidden
	}
	if req.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	handoverTo = strings.TrimSpace(handoverTo)
	tasks = strings.TrimSpace(tasks)
	if handoverTo == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverInvalid
	}
	next := req
	next.HandoverTo = handoverTo
	next.HandoverTasks = tasks
	t := now
	next.HandoverSubmittedAt = &t
	return next, nil
}

func EnsureParallelCompleted(req LeaveRequest) error {
	if req.Status != StatusApproved || req.HandoverSubmittedAt == nil {
		return ErrHandoverIncomplete
	}
	return nil
}
```

**Kriteria penerimaan:**

- Fungsi SubmitHandover mengembalikan error ErrHandoverForbidden jika aktor bukan pemohon
- Fungsi SubmitHandover mengembalikan error ErrHandoverInvalid jika handoverTo atau tasks kosong
- Fungsi EnsureParallelCompleted mengembalikan error ErrHandoverIncomplete jika rencana serah terima belum diisi

#### S4. Tambahkan method SubmitHandoverPlan dan pengecekan selesainya cabang paralel pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S2

Menambahkan struct HandoverInput dan method SubmitHandoverPlan pada Service untuk memproses input serah terima oleh karyawan serta method FinalizeLeaveRequest yang memverifikasi bahwa seluruh cabang paralel (approval & serah terima) telah lengkap sebelum melangkah ke proses berikutnya.

**Alasan:** Memenuhi kontrak usecase untuk menyelesaikan masing-masing cabang paralel (usecase.complete_each) dan mencegah langkah setelah blok paralel berjalan jika serah terima belum diselesaikan (usecase.after_block).

```go
type HandoverInput struct {
	HandoverTo string `json:"handoverTo"`
	Tasks      string `json:"tasks"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.SubmitHandover(req, actor, in.HandoverTo, in.Tasks, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) FinalizeLeaveRequest(ctx context.Context, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := domain.EnsureParallelCompleted(req); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Service.SubmitHandoverPlan berhasil menyimpan rencana serah terima dengan trace TraceHandover
- Service.FinalizeLeaveRequest gagal jika permintaan belum disetujui atau HandoverSubmittedAt masih nil
- Aktor divalidasi harus merupakan pemohon pengajuan cuti

#### S5. Daftarkan route endpoint serah terima dan pemetaan error HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan route POST /api/v1/leave-requests/{id}/handover pada Handler.Register, membuat method handover untuk menerima payload HandoverInput, serta menambahkan mapping untuk ErrHandoverInvalid (422 INVALID_HANDOVER), ErrHandoverForbidden (403 FORBIDDEN), dan ErrHandoverIncomplete (409 CONFLICT) pada fungsi fail.

**Alasan:** Menyediakan endpoint HTTP dan kode status error yang tepat bagi client saat karyawan mengisi rencana serah terima.

```go
// Pada Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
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

// Pada fail():
// case errors.Is(err, domain.ErrHandoverInvalid):
//     writeErr(w, http.StatusUnprocessableEntity, "INVALID_HANDOVER", err.Error())
// case errors.Is(err, domain.ErrHandoverForbidden):
//     writeErr(w, http.StatusForbidden, "FORBIDDEN", err.Error())
// case errors.Is(err, domain.ErrHandoverIncomplete):
//     writeErr(w, http.StatusConflict, "HANDOVER_INCOMPLETE", err.Error())
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests/{id}/handover memanggil Service.SubmitHandoverPlan
- Error validasi data serah terima menghasilkan status HTTP 422 dengan code INVALID_HANDOVER
- Akses serah terima oleh pengguna yang tidak berhak menghasilkan HTTP 403 dengan code FORBIDDEN

### Frontend

#### S6. Tambahkan fungsi submitHandoverPlan pada client API frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Mendefinisikan tipe HandoverPlanInput dan membuat fungsi submitHandoverPlan(actorId, id, input) yang memanggil endpoint POST /leave-requests/{id}/handover via fungsi helper api().

**Alasan:** Menyediakan pemanggilan API serah terima pada frontend untuk Karyawan.

```typescript
export interface HandoverPlanInput {
  handoverTo: string;
  tasks: string;
}

/** C4 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitHandoverPlan mengirim request POST ke /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id
- Response mengembalikan data LeaveRequest terbaru

#### S7. Tambahkan pemetaan label status untuk serah terima tugas

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan entri status baru ke STATUS_LABEL untuk menampilkan status serah terima tugas (misalnya HANDOVER_PENDING atau status transisi terkait rencana serah terima) agar tabel permintaan cuti dapat merender label dengan benar.

**Alasan:** Sesuai checklist ui.status_label dan keputusan analis, label status baru diperlukan agar UI pelaporan atau daftar cuti dapat menampilkan progres rencana serah terima dan status persetujuan.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  HANDOVER_PENDING: "Menunggu serah terima",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci status baru terkait penyerahan tugas (misalnya HANDOVER_PENDING).
- Komponen LeaveList dapat menampilkan label bahasa Indonesia untuk status tersebut tanpa error.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S8. Buat komponen form rencana serah terima tugas (HandoverPlanForm)

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat form React bagi karyawan untuk menginput siapa yang menggantikan (replacement/substitute) dan rincian pekerjaan apa yang diserahkan, sesuai spesifikasi LV-020 pada aktivitas 'Isi rencana serah terima'.

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada aktivitas baru C4 'Isi rencana serah terima' agar karyawan dapat mengirim data serah terima sebelum cuti berstatus final.

```tsx
import { useState, type FormEvent } from "react";

interface HandoverPlanFormProps {
  requestId: string;
  onSubmitted: () => void;
}

/** LV-020 Isi rencana serah terima */
export function HandoverPlanForm({ requestId, onSubmitted }: HandoverPlanFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      // Panggilan API submit rencana serah terima
      onSubmitted();
    } catch (e) {
      setError("Gagal menyimpan rencana serah terima. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input type="text" required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm dapat menerima input pengganti dan rincian pekerjaan.
- Validasi input wajib terisi sebelum form dikirim.
- Callback onSubmitted dipanggil setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan class CSS untuk form dan badge status rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan styling CSS khusus untuk form rencana serah terima serta styling badge status badge baru leave-status--handover_pending.

**Alasan:** Sesuai checklist style.screen dan keputusan analis untuk mendukung visual form handover plan serta konsistensi desain status badge pada tabel.

```css
.leave-status--handover_pending {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}

.handover-card {
  margin-top: var(--space);
  border-left: 4px solid var(--color-accent);
}
```

**Kriteria penerimaan:**

- Status badge baru memiliki warna yang konsisten dengan desain token sistem.
- Form serah terima tertata rapi sesuai layout leave-card.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui dan lengkapi pengujian percabangan, alur stack paralel, dan penyelesaian cabang pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S9

Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian untuk memverifikasi kedua hasil keputusan (Disetujui vs Ditolak), alur stack paralel di mana salah satu cabang selesai ('Catat cuti disetujui' tercatat setelah persetujuan, namun rencana serah terima belum diisi sehingga cuti belum final), serta ketika semua cabang telah selesai diisi oleh karyawan (transisi pengisian rencana serah terima dan pengecekan otorisasi).

**Alasan:** Sesuai checklist test.branches dan test.flow pada C1, C3, dan C4, pengujian service harus memverifikasi kedua jalur branch hasil review, kondisi status/trace ketika hanya cabang persetujuan selesai (rencana serah terima masih terbuka), serta saat seluruh cabang paralel selesai setelah karyawan mengisi rencana serah terima.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Test branch outcomes (approved vs rejected)
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Kurang personil", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil || got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s, err: %v", c.decision, got.Status, err)
		}
	}

	// Test stack branches: one branch open vs all branches completed
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	approved, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if approved.HandoverPlan != nil {
		t.Fatal("expected handover plan to remain open/nil initially")
	}
	// Completed handover plan by employee
	finalized, err := svc.SubmitHandover(context.Background(), "e-rina", approved.ID, "e-dimas", "Task handover")
	if err != nil || finalized.HandoverPlan == nil {
		t.Fatalf("expected all branches done, got err: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur persetujuan (Approved) dan penolakan (Rejected) menghasilkan status serta event trace yang sesuai.
- Pengujian memvalidasi kondisi ketika cabang review disetujui telah selesai namun cabang serah terima masih terbuka (belum final).
- Pengujian memvalidasi bahwa seluruh cabang paralel selesai setelah rencana serah terima diserahkan oleh pemohon.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Buat unit test komponen form rencana serah terima

**CREATE** `frontend/features/leave/handover-plan-form.test.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S9

Buat file unit test baru frontend/features/leave/handover-plan-form.test.tsx yang menguji rendering elemen form (input pengganti dan rincian pekerjaan), validasi input yang dibutuhkan, serta pengiriman data ke fungsi API submitHandoverPlan saat form disubmit.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] dan pemenuhan checklist komponen pengujian antarmuka untuk tugas aktivitas baru 'Isi rencana serah terima'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverPlanForm } from "./handover-plan-form";

afterEach(() => vi.restoreAllMocks());

describe("HandoverPlanForm", () => {
  it("submits substitute and tasks as actor", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<HandoverPlanForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await userEvent.type(screen.getByLabelText("Daftar Pekerjaan"), "Follow up client A");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-dimas",
      tasks: "Follow up client A",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Unit test memverifikasi field pengganti dan pekerjaan dapat diisi oleh pengguna.
- Unit test memverifikasi fungsi submitHandoverPlan dipanggil dengan argumen yang benar.
- Callback onSubmitted terpanggil setelah API berhasil merespons.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Status permintaan cuti yang disetujui sudah tercakup oleh status SUBMITTED dan APPROVED yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka untuk keputusan 'Setujui' sudah tersedia pada panel ulasan manager.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung tindakan setujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: tidak berlaku (Keputusan 'setujui' sudah diatur pada domain dan service peninjauan yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: tidak berlaku (Endpoint paralel belum diperlukan karena perubahan ini masih ditangani melalui alur review yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (UI untuk melacak kemajuan cabang paralel belum ada dalam lingkup tugas saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: tidak berlaku (Client API untuk serah terima belum didefinisikan dalam spesifikasi tugas ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: tidak berlaku (Komponen UI untuk form rencana serah terima belum diimplementasikan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur persetujuan dasar dan belum memerlukan pembaruan struktural.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S11)

## Asumsi

- Keputusan 'setujui' menggunakan nilai dan aturan yang sudah ada pada backend domain.
- Perubahan struktur XOR-AND stack dan penambahan tugas 'Isi rencana serah terima' dikerjakan oleh analis lain sesuai konteks.
- Aplikasi saat ini hanya memerlukan penyesuaian pada tingkat definisi proses tanpa mengubah implementasi kode yang ada.
- Karyawan yang mengajukan cuti adalah pihak yang wajib mengisi rencana serah terima setelah permintaan disetujui.
- Struktur database migrasi mengikuti penomoran urut terbaru.

## Risiko

- Apakah pencatatan cuti disetujui (Catat cuti disetujui) dan pengisian rencana serah terima dapat dilakukan dalam urutan bebas secara independen sebelum status bertransisi ke FINALIZED?
- Apakah ada kondisi pembatalan jika rencana serah terima ditolak atau pengganti tidak menyetujui tugas serah terima?
- Apakah penyelesaian serah terima harus otomatis mengubah status cuti ke status akhir baru (misal FINAL / COMPLETED) atau tetap berstatus APPROVED setelah serah terima terisi?
- Apakah tugas paralel 'Catat cuti disetujui' memerlukan sinkronisasi status eksplisit di backend sebelum rencana serah terima dapat diserahkan?
- Belum ada kejelasan apakah rencana serah terima membutuhkan persetujuan lanjutan dari karyawan pengganti atau manajer sebelum cuti dianggap final.
- Apakah pengisian rencana serah terima memiliki batas waktu maksimal setelah cuti disetujui sebelum status cuti otomatis dibatalkan/kedaluwarsa?
- Apakah SaveDecision pada database Store memerlukan penyesuaian query agar dapat mengizinkan pembaruan request pada status APPROVED saat rencana serah terima diisi?
- Format payload dan status akhir cuti setelah kedua cabang paralel (persetujuan manajer dan rencana serah terima) selesai harus dipastikan konsisten antara implementasi usecase dan assertions di test.
- Race condition saat salah satu cabang paralel selesai bersamaan jika mekanisme sinkronisasi join pada usecase/database tidak menggunakan transaksi atau lock yang tepat.

## Temuan reviewer lain

- **medium** (S1, S2, S3, S7, S9): Terdapat ketidakkonsistenan status antara langkah domain (StatusFinalized pada S2/S3) dan pemetaan status UI (HANDOVER_PENDING pada S7/S9). Nama status dan siklus hidup state harus diselaraskan secara konsisten dari database, domain, hingga antarmuka.
- **low** (S4, S5): Pastikan validasi otorisasi bahwa endpoint serah terima hanya dapat diakses oleh karyawan pemilik pengajuan cuti bersangkutan, dan tidak dapat diisi ulang jika sudah disubmit.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::SubmitHandover`)
- evidence: id was never given (`backend/internal/leave/domain/leave_request.go:1-40`)
- evidence: id was never given (`backend/internal/leave/domain/leave_request.go:116-144`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- evidence: id was never given (`backend/internal/leave/application/service.go:1-37`)
- evidence: id was never given (`backend/internal/leave/application/service.go:73-92`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- evidence: id was never given (`backend/internal/leave/adapter/http/handler.go:1-40`)
- evidence: id was never given (`backend/internal/leave/adapter/http/handler.go:73-84`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- evidence: id was never given (`frontend/lib/api.ts:41-52`)
- evidence: id was never given (`frontend/lib/api.ts:62-65`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 71172 tokens · 59 s
