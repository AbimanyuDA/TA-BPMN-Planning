# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk rencana serah terima pada tabel leave_requests

Menambahkan kolom pengganti (handover_employee_id) yang merujuk ke tabel employees dan deskripsi rencana serah terima (handover_plan) ke tabel leave_requests. Menambahkan constraint cek status jika diperlukan atau memastikan kolom opsional sampai diisi oleh karyawan.

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error
- Kolom handover_employee_id, handover_plan, dan handover_completed_at berhasil ditambahkan ke tabel leave_requests

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_plan TEXT NOT NULL DEFAULT '',
    ADD COLUMN handover_completed_at TIMESTAMPTZ;

CREATE INDEX idx_leave_requests_handover_employee ON leave_requests (handover_employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback skema untuk rencana serah terima

Menghapus kolom handover_completed_at, handover_plan, dan handover_employee_id yang telah ditambahkan pada tabel leave_requests jika migrasi di-rollback.

- Migrasi 000003_handover_plan.down.sql berhasil mengeksekusi rollback dan mengembalikan tabel leave_requests ke kondisi sebelumnya

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_completed_at,
    DROP COLUMN IF EXISTS handover_plan,
    DROP COLUMN IF EXISTS handover_employee_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan fungsi scan pada store postgres untuk membaca dan menyimpan handover plan

Perbarui konstanta selectRequest dan fungsi scan untuk mengikutsertakan kolom handover_employee_id, handover_plan, dan handover_completed_at. Tambahkan method SaveHandoverPlan untuk menyimpan serah terima pekerjaan.

- Kueri selectRequest dan scan menangani kolom handover dengan benar tanpa error kolom/tipe data
- Store menyediakan fungsi untuk mengupdate data serah terima cuti

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_employee_id, ''), r.handover_plan, r.handover_completed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandover(ctx context.Context, id, handoverEmpID, plan, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_employee_id = $2, handover_plan = $3, handover_completed_at = NOW()
WHERE id = $1`, id, handoverEmpID, plan)
		return err
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambahkan konstanta TraceHandoverPlan, error terkait, dan method domain pengisian rencana serah terima

Definisikan konstanta trace BPMN `TraceHandoverPlan = "LV-020"`, error validasi rencana serah terima (`ErrHandoverPlanRequired`, `ErrHandoverReplacementRequired`, `ErrHandoverTasksRequired`), tipe domain `HandoverPlan`, serta method pada `LeaveRequest` untuk mengisi rencana serah terima hanya jika pengaju adalah pemilik permintaan dan data rencana valid.

- Fungsi SetHandoverPlan menolak aktor yang bukan pemilik pengajuan cuti dengan ErrForbidden.
- Fungsi SetHandoverPlan mengembalikan error jika pengganti atau rincian pekerjaan kosong.
- TraceHandoverPlan bernilai 'LV-020'.

```go
const TraceHandoverPlan = "LV-020"

var (
	ErrHandoverReplacementRequired = errors.New("handover replacement is required")
	ErrHandoverTasksRequired       = errors.New("handover tasks description is required")
)

type HandoverPlan struct {
	ReplacementEmployeeID string `json:"replacement_employee_id"`
	TasksDescription      string `json:"tasks_description"`
}

func (r *LeaveRequest) SetHandoverPlan(actor Employee, plan HandoverPlan) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if strings.TrimSpace(plan.ReplacementEmployeeID) == "" {
		return ErrHandoverReplacementRequired
	}
	if strings.TrimSpace(plan.TasksDescription) == "" {
		return ErrHandoverTasksRequired
	}
	r.HandoverPlan = &plan
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandoverPlan

Tambahkan method SubmitHandoverPlan pada Application Service

Buat struct `HandoverPlanInput` dan method `SubmitHandoverPlan(ctx context.Context, actorID string, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error)` pada `Service` untuk memverifikasi actor, mengambil request dari store, memanggil logic domain `SetHandoverPlan`, dan menyimpannya melalui Store dengan trace TraceHandoverPlan.

- Method SubmitHandoverPlan memvalidasi aktor dan memanggil SetHandoverPlan pada domain.
- Store.Update dipanggil dengan trace domain.TraceHandoverPlan ("LV-020").

```go
type HandoverPlanInput struct {
	ReplacementEmployeeID string `json:"replacement_employee_id"`
	TasksDescription      string `json:"tasks_description"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID string, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	plan := domain.HandoverPlan{
		ReplacementEmployeeID: in.ReplacementEmployeeID,
		TasksDescription:      in.TasksDescription,
	}
	if err := req.SetHandoverPlan(actor, plan); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceHandoverPlan)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandoverPlan

Tambahkan HTTP handler endpoint untuk submit rencana serah terima

Tambahkan method `submitHandoverPlan(w http.ResponseWriter, r *http.Request)` pada struct `Handler` dan daftarkan route POST `/{id}/handover-plan` pada routing handler.

- Request POST ke /{id}/handover-plan mem-parse input rencana serah terima dan memanggil Service.SubmitHandoverPlan.
- Mengembalikan status 200 OK beserta data yang telah diperbarui saat sukses.

```go
func (h Handler) submitHandoverPlan(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan

Definisikan interface `HandoverPlanInput` dan fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest>` pada client lib API frontend.

- Fungsi submitHandoverPlan mengirimkan POST request ke `/leave-requests/${id}/handover-plan` dengan header/payload yang sesuai.

```typescript
export interface HandoverPlanInput {
  replacement_employee_id: string;
  tasks_description: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover-plan`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel form rencana serah terima tugas (LV-020)

Membuat komponen form bagi karyawan untuk mengisi rencana serah terima (rekan pengganti dan deskripsi pekerjaan yang diserahkan) untuk pengajuan cuti yang memerlukan serah terima.

- Komponen menampilkan dropdown pemilihan pengganti dari daftar karyawan kecuali actor saat ini.
- Komponen menyediakan textarea wajib untuk deskripsi pekerjaan yang diserahkan.
- Tombol submit mengirimkan data serah terima dan memanggil callback onSubmitted.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan } from "../../lib/api";
import type { Employee, LeaveRequest } from "./types";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onSubmitted }: LeaveHandoverPanelProps) {
  const [selectedRequestId, setSelectedRequestId] = useState("");
  const [substituteId, setSubstituteId] = useState("");
  const [tasksDescription, setTasksDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const pendingHandover = requests.filter((r) => r.employeeId === actorId && !r.handoverCompleted);
  if (pendingHandover.length === 0) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await submitHandoverPlan(actorId, selectedRequestId, { substituteId, tasksDescription });
      onSubmitted(res);
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Rencana Serah Terima (LV-020)</h2>
      <label>Pengganti
        <select required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">Pilih rekan kerja...</option>
          {employees.filter((emp) => emp.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>Pekerjaan yang diserahkan
        <textarea required value={tasksDescription} onChange={(e) => setTasksDescription(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={busy}>Simpan Serah Terima</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan LeaveHandoverPanel pada tampilan workspace cuti

Mengimpor dan menampilkan LeaveHandoverPanel di dalam LeaveWorkspace ketika aktor bertindak sebagai karyawan.

- LeaveHandoverPanel dirender di grid leave-workspace.
- Data permintaan cuti dimuat ulang setelah pengisian serah terima berhasil.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// di dalam LeaveWorkspace:
  return (
    <main className="leave-page">
      <header className="leave-header">
        {/* ... existing header ... */}
      </header>
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <LeaveHandoverPanel
            actorId={actorId}
            requests={requests}
            employees={employees}
            onSubmitted={reload}
          />
        </div>
        {/* ... existing right column ... */}
      </div>
    </main>
  );
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk penanda dan status serah terima

Menambahkan styling CSS untuk kelas penanda serah terima dan feedback error form serah terima jika belum ada.

- Class .leave-handover-badge dan .leave-error tersedia di frontend/features/leave/leave.css dan menggunakan token variabel tema yang sudah ada.

```css
.leave-handover-badge {
  display: inline-block;
  margin-top: 4px;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test domain untuk pengisian rencana serah terima

Menambahkan pengujian method baru pada entitas domain `LeaveRequest` untuk mengisi rencana serah terima (delegatedTo / handoverNotes), memvalidasi hanya pemohon yang berhak mengisi, serta validasi kelengkapan data serah terima.

- Test berhasil saat karyawan pemilik permohonan mengisi data pengganti dan tugas serah terima
- Test gagal/mengembalikan error jika diisi oleh aktor selain pemilik permohonan atau data kosong

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	err := req.SubmitHandover(rina, "e-dani", "Tugas sprint review")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverTo != "e-dani" || req.HandoverTasks != "Tugas sprint review" {
		t.Fatalf("unexpected handover data: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverService

Tambah unit test service application untuk serah terima pekerjaan

Menambahkan test case pada application service untuk memverifikasi pencatatan event log/trace LV-020 ketika serah terima diisi, serta memverifikasi interaksi dengan store.

- Method service SubmitHandover berhasil tereksekusi tanpa error untuk input valid
- Store log mencatat event dengan trace 'LV-020'

```go
func TestSubmitHandoverStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	err := svc.SubmitHandover(context.Background(), "e-rina", got.ID, HandoverInput{
		HandoverTo: "e-dani",
		HandoverTasks: "Handle deployment dan bugfix",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	lastEvent := store.Log[len(store.Log)-1]
	if lastEvent.Trace != "LV-020" {
		t.Fatalf("want LV-020 trace event, got %s", lastEvent.Trace)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integration test endpoint serah terima pekerjaan pada HTTP handler

Menguji endpoint HTTP POST `/api/v1/leave-requests/{id}/handover` untuk permohonan cuti, memastikan status respons HTTP 200 OK dan verifikasi pencatatan log trace LV-020.

- Panggilan POST ke /api/v1/leave-requests/{id}/handover mengembalikan kode status 200 OK
- Event LV-020 tercatat di store log setelah endpoint berhasil dieksekusi

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"handoverTo":"e-dani","handoverTasks":"Monitoring sprint"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected LV-020 trace, got %+v", store.Log)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat komponen test untuk form rencana serah terima cuti

Membuat file tes unit frontend untuk form serah terima pekerjaan (LV-020), menguji pengisian input nama rekan pengganti dan daftar pekerjaan yang diserahkan serta submit ke API.

- Form serah terima me-render field pengganti dan deskripsi pekerjaan
- Fungsi API submitHandoverPlan terpanggil dengan data input saat form disubmit
- Callback onSubmitted dipanggil setelah pengiriman berhasil

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover replacement and tasks", async () => {
    const user = userEvent.setup();
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    await user.type(screen.getByLabelText("Pengganti"), "e-dani");
    await user.type(screen.getByLabelText("Pekerjaan Diserahkan"), "Pekerjaan sprint 12");
    await user.click(screen.getByRole("button", { name: "Kirim Serah Terima" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      handoverTo: "e-dani",
      handoverTasks: "Pekerjaan sprint 12",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyebutkan bahwa cuti baru final setelah rencana serah terima diisi, tetapi belum dispesifikasikan apakah status permohonan memiliki state/status baru di database (misalnya PENDING_HANDOVER) atau tetap APPROVED setelah kedua cabang parallel gateway selesai.
- BPMN menyatakan 'Cuti baru final setelah rencana ini diisi' bersamaan dengan penambahan parallel gateway GW-LV-SERAH-SPLIT dan GW-LV-SERAH-JOIN, namun belum ada rincian apakah persetujuan manajer (LV-002) dan pengisian serah terima (LV-020) harus diselesaikan sebelum status berubah menjadi APPROVED atau apakah ada status baru sebelum final.
- Kapan persisnya serah terima dapat diisi (apakah bersamaan saat pengajuan cuti, atau setelah tinjauan manajer dimulai) tergantung implementasi gateway GW-LV-SERAH-SPLIT pada backend.
- Apakah pengisian rencana serah terima (LV-020) wajib dilakukan bersamaan/paralel dengan approval atasan, atau harus menunggu approval atasan terlebih dahulu sebelum final status cuti berubah?
- Apakah rekan kerja yang ditunjuk sebagai pengganti (handoverTo) memerlukan konfirmasi persetujuan penerimaan tugas serah terima di sistem?
