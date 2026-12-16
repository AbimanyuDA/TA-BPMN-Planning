# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk field rencana serah terima dan status handover

Menambahkan kolom handover_to (referensi ke employees) dan handover_notes pada tabel leave_requests, serta memperbarui constraint CHECK status di leave_requests untuk mencakup status terkait serah terima (atau memvalidasi kelengkapan data handover).

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada database.
- Kolom handover_to dan handover_notes berhasil ditambahkan ke tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback migrasi untuk field rencana serah terima

Menghapus kolom handover_to dan handover_notes dari tabel leave_requests saat migrasi di-rollback.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error.
- Kolom handover_to dan handover_notes terhapus dari leave_requests.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest, fungsi scan, dan persistensi handover plan pada Store

Tambahkan kolom handover_to dan handover_notes ke dalam selectRequest, pemindaian row pada scan(), serta sediakan method atau update query untuk menyimpan rencana serah terima pengajuan cuti.

- Kueri selectRequest dan fungsi scan menyertakan handover_to dan handover_notes.
- Fungsi pemindaian pgx.Row berjalan sukses tanpa 'mismatched destination count'.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverTo, &r.HandoverNotes)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambah model dan validasi rencana serah terima LV-020

Tambahkan konstanta TraceHandover ("LV-020"), error baru untuk validasi serah terima jika pengganti atau pekerjaan kosong, serta method Handover pada LeaveRequest untuk memvalidasi dan mencatat rencana serah terima.

- Fungsi SubmitHandover menolak jika pemanggil bukan pemilik cuti (ErrForbidden).
- Fungsi SubmitHandover menolak jika substitute atau tasks kosong.
- Konstanta TraceHandover bernilai "LV-020".

```go
const TraceHandover = "LV-020"

var (
	ErrHandoverSubstituteRequired = errors.New("handover substitute is required")
	ErrHandoverTasksRequired      = errors.New("handover tasks is required")
)

func (r *LeaveRequest) SubmitHandover(employee Employee, substituteID, substituteName, tasks string) error {
	if employee.ID != r.EmployeeID {
		return ErrForbidden
	}
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(substituteName) == "" {
		return ErrHandoverSubstituteRequired
	}
	if strings.TrimSpace(tasks) == "" {
		return ErrHandoverTasksRequired
	}
	r.HandoverSubstituteID = strings.TrimSpace(substituteID)
	r.HandoverSubstituteName = strings.TrimSpace(substituteName)
	r.HandoverTasks = strings.TrimSpace(tasks)
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.SubmitHandover

Tambahkan use case pengisian rencana serah terima pada Service

Definisikan SubmitHandoverInput struct dan implementasikan method SubmitHandover pada Service untuk memperbarui rencana serah terima dengan trace TraceHandover.

- Service.SubmitHandover mengembalikan error bila actor tidak ditemukan atau permintaan cuti tidak ditemukan.
- Store.Update dipanggil dengan trace domain.TraceHandover ("LV-020").

```go
type SubmitHandoverInput struct {
	SubstituteID   string `json:"substitute_id"`
	SubstituteName string `json:"substitute_name"`
	Tasks          string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in SubmitHandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SubmitHandover(actor, in.SubstituteID, in.SubstituteName, in.Tasks); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.handover

Tambah handler HTTP untuk rencana serah terima cuti

Tambahkan endpoint handler handover untuk memproses POST /leave-requests/{id}/handover yang memanggil Service.SubmitHandover.

- Mengirimkan payload tidak valid menghasilkan respons 400 Bad Request.
- Request berhasil mengembalikan HTTP 200 OK beserta data permintaan cuti yang diperbarui.

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.SubmitHandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan client API frontend untuk rencana serah terima LV-020

Tambahkan tipe HandoverInput dan fungsi submitHandoverPlan pada frontend API client.

- Fungsi submitHandoverPlan melakukan POST ke /leave-requests/{id}/handover dengan body input JSON yang sesuai.

```ts
export interface HandoverInput {
  substitute_id: string;
  substitute_name: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/handover-plan-form.tsx · HandoverPlanForm

Buat komponen formulir rencana serah terima tugas (LV-020)

Menambahkan komponen HandoverPlanForm untuk mengimplementasikan user task LV-020 ('Isi rencana serah terima'). Komponen ini menerima actorId, leaveRequestId (atau objek permohonan yang disetujui), serta callback onSubmitted. Formulir menyediakan input nama pengganti dan deskripsi pekerjaan yang diserahkan sesuai anotasi NOTE-LV-020.

- Komponen HandoverPlanForm ter-render dengan input untuk nama pengganti dan deskripsi pekerjaan yang diserahkan.
- Menampilkan pesan galat jika proses simpan gagal.
- Memanggil callback onSubmitted setelah pengiriman rencana serah terima berhasil.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function HandoverPlanForm({ actorId, requestId, onSubmitted }: HandoverPlanFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await submitHandoverPlan(actorId, requestId, { substitute, tasks });
      onSubmitted();
    } catch (err: any) {
      setError(err?.message ?? "Gagal mengirim rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Rencana Serah Terima</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>Pengganti<input required value={substitute} onChange={(e) => setSubstitute(e.target.value)} /></label>
      <label>Pekerjaan yang Diserahkan<textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} /></label>
      <button type="submit" className="leave-button" disabled={submitting}>Simpan Rencana</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan daftar tugas rencana serah terima pada workspace

Menampilkan bagian formulir atau daftar rencana serah terima (LV-020) di LeaveWorkspace untuk pemohon ketika ada permohonan cuti miliknya yang telah disetujui atasan namun belum melengkapi rencana serah terima.

- HandoverPlanForm muncul di workspace pemohon jika terdapat permintaan cuti yang memerlukan rencana serah terima.
- Workspace memuat ulang (reload) data permohonan cuti setelah form rencana serah terima disubmit.

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// Di dalam render LeaveWorkspace:
const pendingHandover = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && !(r as any).handoverSubmitted
);

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      <div>
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        {pendingHandover && (
          <HandoverPlanForm
            actorId={actorId}
            requestId={pendingHandover.id}
            onSubmitted={reload}
          />
        )}
      </div>
      {/* panel review dan tabel */}
    </div>
  </main>
);
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk formulir rencana serah terima

Menambahkan styling CSS untuk kontainer form serah terima dan pesan error form bila belum ada agar selaras dengan estetika komponen permohonan cuti.

- Pesan kelas .leave-error tampil dengan warna teks rejected dan latar rejected-bg.
- Jarak antar formulir di kolom samping terlihat rapi dan proporsional.

```css
.leave-form + .leave-form {
  margin-top: var(--space);
}

.leave-error {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
  padding: 8px 12px;
  border-radius: var(--radius);
  font-size: 0.875rem;
  margin: 0;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test domain untuk pengisian rencana serah terima

Menambahkan pengujian method domain SubmitHandoverPlan (LV-020) yang memverifikasi validasi input rencana serah terima (delegated_to dan handover_tasks tidak boleh kosong, hanya pemohon yang berhak mengisi) serta transisi status cuti menjadi final setelah rencana serah terima dilengkapi sesuai anotasi NOTE-LV-020.

- Test berhasil memverifikasi pengisian data serah terima oleh karyawan pemilik pengajuan.
- Test gagal/menolak jika serah terima diisi oleh aktor yang bukan pemilik atau kolom delegasi/tugas kosong.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = req.SubmitHandover(rina, "e-budi", "Pekerjaan sprint 3")
	if err != nil {
		t.Fatalf("failed to submit handover: %v", err)
	}
	if req.DelegatedTo != "e-budi" || req.HandoverTasks != "Pekerjaan sprint 3" {
		t.Fatalf("unexpected handover data: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanService

Tambah test usecase application untuk pencatatan serah terima

Menambahkan unit test pada Service.SubmitHandover untuk memastikan usecase memanggil store dan mencatat audit trace event LV-020 sesuai diagram BPMN.

- Service.SubmitHandover sukses memperbarui data cuti di store.
- Event log di store merekam trace ID 'LV-020'.

```go
func TestSubmitHandoverPlanService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{
		DelegatedTo: "e-budi",
		Tasks:       "Tiket #123",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integration test HTTP handler endpoint rencana serah terima

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/handover untuk memastikan handler memvalidasi payload serah terima dan mengembalikan status HTTP 200 OK beserta payload yang telah diperbarui.

- Request POST ke endpoint /api/v1/leave-requests/{id}/handover dengan payload valid menghasilkan HTTP status 200.
- Response data mengembalikan detail pengajuan cuti yang telah memuat rencana serah terima.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverPayload := `{"delegatedTo":"e-budi","tasks":"Tiket operasional harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverPayload)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
}
```

## S14 [test] CREATE frontend/features/leave/handover-form.test.tsx

Buat komponen test untuk form rencana serah terima

Menambahkan pengujian React Testing Library untuk form penyerahan tugas (LV-020) yang memastikan input pengganti (delegated_to) dan pekerjaan yang diserahkan tervalidasi dan dikirim ke API saat form di-submit.

- Form serah terima merender field Pengganti dan Pekerjaan yang Diserahkan.
- Fungsi API submitHandoverPlan terpanggil dengan data input dan identitas aktor saat tombol submit ditekan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverForm } from "./handover-form";

afterEach(() => vi.restoreAllMocks());

describe("HandoverForm", () => {
  it("submits the handover plan when form is valid", async () => {
    const user = userEvent.setup();
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ id: "r1" } as any);
    const onComplete = vi.fn();
    render(<HandoverForm requestId="r1" actorId="e-rina" onComplete={onComplete} />);

    await user.type(screen.getByLabelText("Pengganti"), "Budi");
    await user.type(screen.getByLabelText("Pekerjaan yang Diserahkan"), "Support daily standup");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      delegatedTo: "Budi",
      tasks: "Support daily standup",
    });
    expect(onComplete).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyatakan 'Cuti baru final setelah rencana ini diisi', namun tidak mendefinisikan secara eksplisit apakah ada status transisi baru (misal: 'PENDING_HANDOVER') atau tetap memakai status 'APPROVED' dengan flag/kondisi tersendiri.
- BPMN menyebutkan cuti baru final setelah rencana serah terima diisi, tetapi belum dispesifikasikan apakah ada status khusus (misal: PENDING_HANDOVER) sebelum status final APPROVED atau jika status APPROVED baru berlaku setelah LV-020 selesai.
- Format payload API dan nama field tepat untuk 'rencana serah terima' belum didefinisikan secara eksplisit dalam BPMN selain catatan di NOTE-LV-020 (siapa pengganti dan pekerjaan yang diserahkan).
- BPMN tidak mendefinisikan apakah rencana serah terima dapat diisi sebelum manajer menyetujui atau harus menunggu persetujuan (karena gateway paralel GW-LV-SERAH-SPLIT keluar setelah keputusan 'Disetujui').
- BPMN tidak membatasi format penunjukan pengganti (apakah harus employee ID terdaftar atau cukup nama bebas).
