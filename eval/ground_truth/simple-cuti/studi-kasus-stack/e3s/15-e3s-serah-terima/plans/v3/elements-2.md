# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Tambahkan kolom rencana serah terima pada tabel leave_requests

Buat migrasi baru untuk menambahkan kolom handover_delegate_id dan handover_tasks ke dalam tabel leave_requests guna mendukung penyimpanan data rencana serah terima (siapa pengganti dan pekerjaan yang diserahkan).

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_delegate_id merujuk ke tabel employees dan handover_tasks bertipe TEXT.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Rollback kolom rencana serah terima dari tabel leave_requests

Buat skrip down migration untuk menghapus kolom handover_delegate_id dan handover_tasks jika migrasi dibatalkan.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi dan mengembalikan skema tabel ke status sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_delegate_id,
    DROP COLUMN IF EXISTS handover_tasks;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan scan struct domain pada adapter PostgreSQL

Perbarui konstanta selectRequest, fungsi scan, dan fungsi Create/Update untuk menyertakan kolom handover_delegate_id dan handover_tasks.

- Store membaca dan menulis handover_delegate_id serta handover_tasks secara benar ke database.
- Query scan tidak menghasilkan error mismatch jumlah kolom.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_delegate_id, ''), r.handover_tasks
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverDelegateID, &r.HandoverTasks)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambahkan konstanta TraceHandoverPlan, error terkait, dan method SubmitHandoverPlan pada domain LeaveRequest

Tambahkan konstanta TraceHandoverPlan = "LV-020", error sentinel ErrSubstituteRequired, ErrHandoverTasksRequired, dan ErrSubstituteSelf. Tambahkan field HandoverSubstituteID dan HandoverTasks pada struct LeaveRequest, serta method SubmitHandoverPlan untuk memvalidasi dan mencatat rencana serah terima oleh karyawan pemilik cuti.

- Domain mengembalikan ErrSubstituteRequired jika substituteID kosong
- Domain mengembalikan ErrHandoverTasksRequired jika tasks kosong
- Domain mengembalikan ErrSubstituteSelf jika substituteID sama dengan EmployeeID
- Domain mengembalikan ErrForbidden jika actor bukan pemilik cuti

```go
const (
	TraceHandoverPlan = "LV-020"
)

var (
	ErrSubstituteRequired    = errors.New("substitute is required")
	ErrHandoverTasksRequired = errors.New("handover tasks description is required")
	ErrSubstituteSelf        = errors.New("substitute cannot be self")
)

func (r LeaveRequest) SubmitHandoverPlan(actor Employee, substituteID, tasks string) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	substituteID = strings.TrimSpace(substituteID)
	if substituteID == "" {
		return LeaveRequest{}, ErrSubstituteRequired
	}
	if substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrSubstituteSelf
	}
	tasks = strings.TrimSpace(tasks)
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverTasksRequired
	}
	updated := r
	updated.HandoverSubstituteID = substituteID
	updated.HandoverTasks = tasks
	return updated, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandoverPlan

Tambahkan method SubmitHandoverPlan pada application service

Definisikan struct HandoverPlanInput dengan field SubstituteID dan Tasks. Tambahkan method SubmitHandoverPlan pada struct Service yang mengambil actor dan request, menjalankan r.SubmitHandoverPlan, dan menyimpannya ke Store dengan trace domain.TraceHandoverPlan.

- SubmitHandoverPlan memanggil store Update dengan trace LV-020
- Mengembalikan error jika pemanggil bukan actor yang valid atau data permintaan cuti tidak ditemukan

```go
type HandoverPlanInput struct {
	SubstituteID string `json:"substitute_id"`
	Tasks        string `json:"tasks"`
}

// SubmitHandoverPlan is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandoverPlan(actor, in.SubstituteID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceHandoverPlan)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · handoverPlan

Tambahkan HTTP handler endpoint untuk submit rencana serah terima cuti

Tambahkan handler handoverPlan pada Handler untuk menangani POST request pengisian serah terima, serta daftarkan route POST /leave-requests/{id}/handover.

- Endpoint POST /leave-requests/{id}/handover memanggil Service.SubmitHandoverPlan dengan input payload yang benar
- Menghasilkan status 200 OK dengan payload data hasil pembaruan jika berhasil
- Menghasilkan status error yang sesuai jika validasi gagal

```go
func (h Handler) handoverPlan(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	updated, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan pada frontend client

Definisikan tipe HandoverPlanInput ({ substituteId: string; tasks: string }) dan tambahkan fungsi submitHandoverPlan yang memanggil POST /leave-requests/${id}/handover.

- Fungsi submitHandoverPlan melakukan POST ke /leave-requests/${id}/handover dengan header actorId dan payload JSON yang sesuai
- Mengembalikan Promise<LeaveRequest>

```ts
export interface HandoverPlanInput {
  substituteId: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-form.tsx · LeaveHandoverForm

Buat komponen formulir rencana serah terima tugas (LV-020)

Menambahkan komponen LeaveHandoverForm untuk mengimplementasikan user task LV-020 'Isi rencana serah terima' bagi karyawan. Komponen menampilkan daftar pengajuan cuti milik pengguna yang membutuhkan rencana serah terima (atau terintegrasi saat/setelah pengajuan), memuat kolom input nama pengganti ('substituteName' / 'substituteId') dan deskripsi pekerjaan yang diserahkan ('handoverTasks').

- Komponen LeaveHandoverForm merender input untuk pengganti dan deskripsi pekerjaan yang diserahkan.
- Form menolak pengiriman ketika input belum lengkap dan menampilkan pesan kesalahan jika terjadi error.

```tsx
import { useState, type FormEvent } from "react";
import { APIError } from "../../lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

/** LV-020 Isi rencana serah terima */
export function LeaveHandoverForm({ actorId, requestId, onSubmitted }: LeaveHandoverFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      // Panggil API pengisian rencana serah terima
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Rencana Serah Terima</h3>
      <label>
        Karyawan Pengganti
        <input required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Rencana"}
      </button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan bagian rencana serah terima di workspace cuti

Menyematkan komponen formulir rencana serah terima (LeaveHandoverForm) ke dalam antarmuka LeaveWorkspace jika terdapat pengajuan cuti karyawan terkait yang memerlukan serah terima.

- Karyawan melihat opsi pengisian rencana serah terima untuk permintaan cutinya.
- Setelah formulir diserahkan, fungsi reload dipanggil untuk menyegarkan data.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam LeaveWorkspace:
{actor && !manager && (
  <div className="leave-handover-section">
    {/* Menampilkan serah terima untuk pengajuan yang membutuhkan LV-020 */}
    {requests
      .filter((r) => r.employeeId === actorId && !r.hasHandoverPlan)
      .map((r) => (
        <LeaveHandoverForm key={r.id} actorId={actorId} requestId={r.id} onSubmitted={reload} />
      ))}
  </div>
)}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan gaya CSS untuk formulir serah terima tugas

Menambahkan styling class `.leave-handover-section` dan penyesuaian terkait kartu formulir serah terima di leave.css.

- Elemen `.leave-handover-section` memiliki jarak antar form serah terima yang rapi dan konsisten dengan sistem spacing CSS.

```css
.leave-handover-section {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-handover-card {
  border-left: 4px solid var(--color-accent);
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test untuk pengisian rencana serah terima pada domain LeaveRequest

Tambahkan unit test untuk method domain baru (misal Handover / SubmitHandover) yang memvalidasi bahwa rencana serah terima memerlukan pengganti (substitute ID) dan rincian pekerjaan yang diserahkan, serta memvalidasi aturan otorisasi/status.

- `go test ./backend/internal/leave/domain/...` berjalan sukses dan memverifikasi fungsi validasi domain serah terima LV-020.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = req.SubmitHandover(rina, "e-dani", "Pekerjaan tiket onboarding", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverTo != "e-dani" || req.HandoverNotes != "Pekerjaan tiket onboarding" {
		t.Fatalf("unexpected handover data: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverService

Tambah unit test use case service untuk pengisian rencana serah terima LV-020

Tambahkan skenario pengujian di service_test.go yang memverifikasi bahwa eksekusi HandoverPlan oleh karyawan pemohon berhasil menyimpan data dan mencatat audit log/event trace untuk node LV-020.

- `go test ./backend/internal/leave/application/...` berjalan sukses dan memverifikasi pencatatan log trace LV-020.

```go
func TestSubmitHandoverService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	err = svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{
		SubstituteID: "e-dani",
		Notes:        "Serah terima tugas harian",
	})
	if err != nil {
		t.Fatalf("unexpected handover error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integration test endpoint API pengisian rencana serah terima

Tambahkan pengujian HTTP handler untuk endpoint pengisian serah terima (POST /api/v1/leave-requests/{id}/handover) dan pastikan respon mengembalikan status HTTP 200 OK serta payload data yang diperbarui.

- `go test ./backend/internal/leave/adapter/http/...` lulus uji pemanggilan endpoint handover.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	bodyJSON := `{"substituteId":"e-dani","notes":"Proyek integrasi API"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", bodyJSON)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Tambah komponen test untuk form rencana serah terima

Buat test suite menggunakan Vitest dan React Testing Library untuk form rencana serah terima LV-020 yang memastikan input pengganti (substitute) dan rincian pekerjaan divalidasi dan dikirim ke API.

- Tes berjalan sukses dengan vitest pada frontend/features/leave/leave-handover-form.test.tsx.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits substitute and handover notes", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onSuccess = vi.fn();
    render(<LeaveHandoverForm leaveId="r1" actorId="e-rina" onSuccess={onSuccess} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-dani");
    await user.type(screen.getByLabelText("Pekerjaan yang diserahkan"), "Support tiket");
    await user.click(screen.getByRole("button", { name: "Kirim Serah Terima" }));
    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-dani",
      notes: "Support tiket",
    });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi, namun tidak mendefinisikan secara eksplisit apakah ada status baru (misal: 'PENDING_HANDOVER' atau 'FINALIZED') atau apakah handover dapat diisi bersamaan/setelah approval manager.
- Apakah rencana serah terima (LV-020) harus diisi sebelum review manajer atau dapat diisi secara independen/paralel setelah pengajuan, dan status apa yang menandai kondisi cuti sudah 'final' setelah kedua cabang parallel join terpenuhi?
- Apakah rencana serah terima (LV-020) diisi bersamaan saat pengajuan cuti (LV-001) atau sebagai tugas terpisah setelah persetujuan manajer / secara paralel karena adanya parallel gateway GW-LV-SERAH-SPLIT?
- BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi di paralel gateway join, namun apakah status akhir menjadi APPROVED atau ada status perantara (seperti HANDOVER_PENDING) sebelum join belum didefinisikan secara eksplisit di BPMN.
- BPMN tidak mendefinisikan apakah pengganti harus menyetujui serah terima tersebut atau cukup pemohon yang mengisinya.
