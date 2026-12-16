# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:39 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima tugas oleh karyawan setelah peninjauan cuti disetujui, mencakup pembuatan migrasi skema basis data, pembaruan domain model dan use case service, pembuatan endpoint HTTP baru beserta integrasi antarmuka pengguna dan pengujian unit.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah status permintaan cuti langsung menjadi APPROVED saat disetujui oleh atasan, atau menunggu hingga rencana serah terima diisi oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana format detail atau validasi minimal untuk kolom pekerjaan dan pengganti dalam rencana serah terima yang belum ditentukan oleh diagram?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3 | - | S11 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S7, S8, S9, S10 | S6, S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk rencana serah terima dan status cuti baru

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Menambahkan kolom handover_employee_id dan handover_tasks ke tabel leave_requests, serta memperbarui batasan CHECK status agar memvalidasi status transisi baru (misalnya status serah terima jika cuti memerlukan rencana serah terima sebelum final).

**Alasan:** Sesuai keputusan analis dan catatan diagram C3, rencana serah terima mencatat pengganti dan pekerjaan yang diserahkan sebelum cuti final. Perubahan skema membutuhkan berkas migrasi baru (000003_handover_plan.up.sql) sesuai konvensi migrasi proyek.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dieksekusi tanpa eror pada PostgreSQL
- Kolom handover_employee_id memiliki foreign key ke tabel employees
- Constraint status pada leave_requests mengizinkan status baru yang mendukung alur serah terima

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Tambahkan metode penyimpanan rencana serah terima ke store PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan metode SaveHandoverPlan pada struct Store untuk memperbarui handover_employee_id, handover_tasks, dan status permohonan cuti secara transaksional serta mencatat event terkait.

**Alasan:** Memfasilitasi penulisan data rencana serah terima dan transisi status permohonan ke basis data mengikuti pola transaksi dan audit event di SaveDecision.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id, handoverEmpID, tasks, nextStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_employee_id = $2, handover_tasks = $3, status = $4
WHERE id::text = $1 AND status = 'PENDING_HANDOVER'`, id, handoverEmpID, tasks, nextStatus)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, handoverEmpID, trace, nextStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveHandoverPlan mengembalikan domain.ErrConflict jika status cuti bukan PENDING_HANDOVER
- Data serah terima berhasil disimpan dan dicatat ke leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Perbarui status transisi keputusan dan tambahkan domain model rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui fungsi `Decide` agar saat disetujui statusnya beralih ke `StatusPendingHandover` (atau status transisi yang mensyaratkan serah terima), tambahkan konstanta status baru jika diperlukan atau pertahankan status transisi, serta sediakan method `SubmitHandover(substituteID, handoverNotes string, actor Employee)` untuk memvalidasi bahwa serah terima diisi oleh pemohon cuti dan mengubah status menjadi final (`StatusApproved`). Tambahkan trace LV-020.

**Alasan:** Sesuai C1 dan C3 serta catatan diagram 'Rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. Cuti baru final setelah rencana ini diisi.'

```go
const (
	StatusPendingHandover Status = "PENDING_HANDOVER"
	TraceHandover         = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("handover substitute and tasks are required")
	ErrNotPendingHandover = errors.New("request is not awaiting handover")
)

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, handoverNotes string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusPendingHandover {
		return LeaveRequest{}, ErrNotPendingHandover
	}
	substituteID = strings.TrimSpace(substituteID)
	handoverNotes = strings.TrimSpace(handoverNotes)
	if substituteID == "" || handoverNotes == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := r
	next.Status = StatusApproved
	next.SubstituteID = substituteID
	next.HandoverNotes = handoverNotes
	return next, nil
}
```

**Kriteria penerimaan:**

- Keputusan approve mengarahkan request ke status menunggu serah terima sebelum final
- SubmitHandover mengembalikan error ErrForbidden jika dipanggil oleh selain pemilik cuti
- SubmitHandover mengembalikan error jika pengganti atau pekerjaan serah terima kosong
- Setelah SubmitHandover sukses, status permohonan cuti menjadi APPROVED

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Tambahkan method use case HandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Tambahkan method `HandoverPlan(ctx context.Context, actorID, requestID, substituteID, handoverNotes string) (domain.LeaveRequest, error)` pada `Service` untuk memverifikasi pemohon, memuat request dari store, memanggil `SubmitHandover` dari domain, dan menyimpannya ke database dengan trace LV-020.

**Alasan:** Memenuhi checklist usecase.handler untuk menjalankan aturan bisnis serah terima pekerjaan sebelum cuti menjadi final.

```go
type HandoverInput struct {
	SubstituteID  string `json:"substituteId"`
	HandoverNotes string `json:"handoverNotes"`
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
	updated, err := req.SubmitHandover(actor, in.SubstituteID, in.HandoverNotes)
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

- Service memvalidasi actor ID dan memuat request melalui Store
- Memanggil domain.SubmitHandover dengan argumen yang diberikan
- Menyimpan perubahan ke Store dengan trace domain.TraceHandover (LV-020)

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP untuk mengisi rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Tambahkan routing `POST /api/v1/leave-requests/{id}/handover` pada `Register` dan buat method `handover` pada `Handler` untuk mendecode payload dan memanggil service `SubmitHandover`.

**Alasan:** Memenuhi checklist api.endpoint untuk mencatat langkah pengisian rencana serah terima (LV-020).

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover) // LV-020

type handoverInput struct {
	SubstituteID  string `json:"substituteId"`
	HandoverNotes string `json:"handoverNotes"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput(
		in,
	))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar di multiplexer
- Permintaan dengan body tidak valid mengembalikan status 400 Bad Request
- Permintaan yang berhasil mengembalikan HTTP 200 dengan data leave request terbaru

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Tambahkan tipe `HandoverPlanInput` dan fungsi klien frontend `submitHandoverPlan` untuk melakukan panggilan HTTP POST ke endpoint `/leave-requests/:id/handover`.

**Alasan:** Memenuhi checklist api.client agar UI frontend dapat memanggil endpoint serah terima pekerjaan.

```tsx
export interface HandoverPlanInput {
  substituteId: string;
  handoverNotes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan mengeksekusi POST ke endpoint /leave-requests/${requestId}/handover
- Header X-Actor-Id dikirim dengan nilai actorId
- Mengembalikan data LeaveRequest yang telah diperbarui

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan pemetaan label status untuk rencana serah terima

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Menambahkan entri status baru ke pemetaan STATUS_LABEL (misalnya HANDOVER_REQUIRED atau HANDOVER_PENDING) agar antarmuka dapat menampilkan teks status dalam bahasa Indonesia ketika permintaan cuti menunggu rencana serah terima dari karyawan.

**Alasan:** Sesuai keputusan analis pada C3 ui.status_label dan tampilan LeaveList (E33), status baru dari aktivitas 'Isi rencana serah terima' harus memiliki teks label yang sesuai agar terbaca dengan jelas oleh pengguna.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  HANDOVER_REQUIRED: "Perlu rencana serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['HANDOVER_REQUIRED'] menghasilkan string deskriptif dalam Bahasa Indonesia (misal: 'Perlu rencana serah terima').
- Komponen LeaveList merender badge status dengan label baru tanpa error.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat formulir rencana serah terima tugas cuti

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Membuat komponen HandoverPlanForm yang menerima actorId, leaveRequestId, dan callback onSuccess/onSubmitted. Formulir menyediakan input siapa pengganti (substitute) dan rincian pekerjaan yang diserahkan (handover tasks) sesuai catatan proses LV-020, lalu mengirimkan data ke endpoint rencana serah terima.

**Alasan:** Sesuai aktivitas baru C3 'Isi rencana serah terima' (Karyawan) di mana karyawan wajib menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan agar cuti dapat menjadi final.

```tsx
import { useState, FormEvent } from "react";
import { submitHandoverPlan } from "./leave-api";

interface HandoverPlanFormProps {
  actorId: string;
  leaveRequestId: string;
  onSubmitted: () => void;
}

/** LV-020 Isi rencana serah terima */
export function HandoverPlanForm({ actorId, leaveRequestId, onSubmitted }: HandoverPlanFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, leaveRequestId, { substitute, tasks });
      setSubstitute("");
      setTasks("");
      onSubmitted();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi Rencana Serah Terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input type="text" required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm menampilkan field input untuk pengganti dan textarea untuk pekerjaan yang diserahkan.
- Formulir mencegah submit kosong (wajib diisi).
- Setelah pemanggilan API berhasil, formulir membersihkan input dan mengeksekusi onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan aturan styling untuk status rencana serah terima dan form serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan styling CSS untuk badge status baru (.leave-status--handover_required) dan penataan layout form serah terima tugas menggunakan token warna serta ukuran yang sudah ada.

**Alasan:** Sesuai checklist style.screen dan evidence E2 & E26, badge status serta formulir baru memerlukan penataan gaya yang konsisten dengan tema Simple Cuti.

```css
.leave-status--handover_required {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-form textarea {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px var(--space);
  font-family: inherit;
  font-size: 0.9375rem;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--handover_required memiliki warna latar dan font sesuai token CSS sistem pending/peringatan.
- Textarea pada formulir leave-form memiliki border dan radius yang konsisten dengan kontrol input lainnya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S6. Tambahkan pemetaan error HTTP untuk endpoint rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S3, S4

Perbarui pemetaan error HTTP di handler dan tambahkan kasus uji pada `TestErrorsMapToStatusAndCode` untuk memvalidasi error domain seperti `ErrHandoverRequired` (422 UNPROCESSABLE_ENTITY) dan `ErrNotPendingHandover` (409 CONFLICT atau 422).

**Alasan:** Memenuhi checklist api.errors agar setiap aturan bisnis serah terima memetakan error domain ke status HTTP dan kode respon yang terstandarisasi.

```go
// Dalam kasus uji TestErrorsMapToStatusAndCode:
{"empty handover substitute", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"substituteId":"","handoverNotes":"Tasks"}`, http.StatusUnprocessableEntity, "HANDOVER_REQUIRED"},
{"non-owner handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-dimas", `{"substituteId":"e-budi","handoverNotes":"Tasks"}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Input serah terima kosong dipetakan ke status 422 dan code HANDOVER_REQUIRED
- Pengisian serah terima oleh pihak selain pemohon menghasilkan status 403 FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan branch review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perbarui unit test TestReviewRecordsTheBranchTask pada layer service untuk menguji hasil keputusan peninjauan cuti (Approve dan Reject) dan event trace yang dihasilkan sesuai perubahan alur branch.

**Alasan:** Sesuai keputusan analis dan checklist test.branches untuk C1, pengujian service perlu memastikan bahwa keputusan review menghasilkan status dan trace yang tepat.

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

- TestReviewRecordsTheBranchTask lulus saat memvalidasi branch Approve dan Reject
- Trace yang tercatat pada leavetest.Store sesuai dengan domain.TraceApprove dan domain.TraceReject

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Tambahkan pengujian service untuk alur rencana serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Tambahkan test function TestSubmitHandoverPlan pada service_test.go untuk memvalidasi alur penyerahan rencana serah terima (handover plan), termasuk pengecekan otorisasi karyawan yang bersangkutan dan validasi status permintaan.

**Alasan:** Checklist test.flow memerlukan pengujian transisi, pemeriksaan izin (hanya pemilik permintaan/karyawan yang bersangkutan), dan penanganan error/kondisi tidak valid saat rencana serah terima diserahkan.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	t.Run("unauthorized actor cannot submit handover", func(t *testing.T) {
		err := svc.SubmitHandover(context.Background(), "e-dimas", created.ID, "e-dimas", "Task handover")
		if !errors.Is(err, domain.ErrForbidden) {
			t.Fatalf("want ErrForbidden, got %v", err)
		}
	})

	t.Run("owner submits handover successfully", func(t *testing.T) {
		err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, "e-dimas", "Task handover")
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
	})
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa aktor selain pemohon cuti menerima ErrForbidden saat mengirim rencana serah terima
- Pengujian memverifikasi pemohon yang sah dapat berhasil menyerahkan rencana serah terima

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Buat pengujian komponen formulir rencana serah terima

**CREATE** `frontend/features/leave/handover-plan-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S10

Buat file pengujian React Testing Library / Vitest untuk HandoverPlanForm yang menguji tampilan form (input pengganti dan rincian pekerjaan) serta aksi pengiriman form dengan data yang sesuai ke API.

**Alasan:** Sesuai checklist test.ui dan exemplar E34, komponen baru formulir serah terima harus memiliki pengujian apa yang ditampilkan dan apa yang dikirim ke backend.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverPlanForm } from "./handover-plan-form";

afterEach(() => vi.restoreAllMocks());

describe("HandoverPlanForm", () => {
  it("submits the replacement and tasks", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<HandoverPlanForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "Dimas");
    await user.type(screen.getByLabelText("Pekerjaan diserahkan"), "Pekerjaan harian support");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      replacement: "Dimas",
      tasks: "Pekerjaan harian support",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Formulir merender input untuk pengganti dan rincian pekerjaan
- Mengklik tombol submit memanggil API helper submitHandoverPlan dengan parameter aktor, ID permintaan, dan payload yang tepat

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan status baru pada state machine, melainkan menambahkan alur atau tugas setelah keputusan disetujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka keputusan peninjauan cuti sudah memiliki opsi tombol 'Setujui' yang memicu aksi peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung keputusan setujui melalui handler review/approve yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S13)

## Asumsi

- Tugas stack tak terlihat 'Isi rencana serah terima' dan pencatatan setelahnya ditangani oleh perubahan paralel (C2 dan C3) oleh analis lain.
- Rencana serah terima diisi oleh karyawan yang mengajukan cuti setelah permintaan disetujui oleh atasan.

## Risiko

- Apakah status setelah disetujui manajer langsung masuk ke 'PENDING_HANDOVER' atau tetap 'APPROVED' dengan flag serah terima sebelum dicatat resmi? Perlu konfirmasi definisi transisi status final dari BPMN.
- Apakah pengganti serah terima (substituteId) harus divalidasi tidak boleh sama dengan pemohon cuti di level domain?
- Apakah nama karyawan pengganti harus dipilih melalui dropdown daftar karyawan atau cukup teks bebas (free text)?
- Format payload dan penamaan method API untuk rencana serah terima di frontend perlu diselaraskan dengan kontrak endpoint HTTP backend.
- Inkonsistensi penamaan status baru antara domain (StatusPendingHandover) dan pemetaan status UI (HANDOVER_REQUIRED / HANDOVER_PENDING) dapat menyebabkan badge status tidak muncul jika nilainya tidak cocok.

## Temuan reviewer lain

- **medium** (S4, S5): Pada S4 method use case dinamakan `HandoverPlan`, namun pada S5 handler memanggil `SubmitHandover`. Pastikan penamaan method pada service konsisten antara implementasi use case dan pemanggil di handler HTTP.
- **low** (S9): Komponen baru `HandoverPlanForm` dibuat pada S9, namun belum ada langkah eksplisit yang menampilkan atau mengintegrasikan form tersebut ke dalam halaman detail/daftar permohonan cuti pemohon.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 41515 tokens · 32 s
