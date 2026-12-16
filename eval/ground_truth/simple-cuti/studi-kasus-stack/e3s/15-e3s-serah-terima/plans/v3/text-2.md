# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema database untuk kolom rencana serah terima

Menambahkan kolom handover_to_id (merujuk ke employees) dan handover_notes pada tabel leave_requests untuk mengakomodasi tugas serah terima LV-020.

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi
- Tabel leave_requests memiliki kolom handover_to_id dan handover_notes

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk kolom rencana serah terima

Menghapus kolom handover_notes dan handover_to_id dari tabel leave_requests.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error dan mengembalikan skema leave_requests seperti semula

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan fungsi scan serta persistensi handover

Perbarui konstanta selectRequest dan fungsi scan untuk memuat kolom handover_to_id dan handover_notes ke struct domain. Tambahkan fungsi repository untuk memperbarui handover plan pada leave_request.

- Query selectRequest membaca COALESCE(r.handover_to_id, '') dan r.handover_notes
- Fungsi scan membaca field HandoverToID dan HandoverNotes ke struct domain tanpa runtime error

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to_id, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverToID, &r.HandoverNotes)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambahkan konstanta trace, error, dan domain logic serah terima cuti

Menambahkan TraceHandover = "LV-020", error domain terkait validasi serah terima (pengganti wajib diisi, pekerjaan wajib diisi), serta metode SubmitHandover pada LeaveRequest.

- Metode SubmitHandover menolak jika aktor bukan pemilik pengajuan cuti
- Metode SubmitHandover mengembalikan error jika substitute atau tasks kosong
- TraceHandover bernilai 'LV-020'

```go
const (
	TraceHandover = "LV-020"
)

var (
	ErrHandoverSubstituteRequired = errors.New("handover substitute is required")
	ErrHandoverTasksRequired      = errors.New("handover tasks description is required")
)

func (r LeaveRequest) SubmitHandover(actor Employee, substitute string, tasks string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	substitute = strings.TrimSpace(substitute)
	if substitute == "" {
		return LeaveRequest{}, ErrHandoverSubstituteRequired
	}
	tasks = strings.TrimSpace(tasks)
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverTasksRequired
	}
	r.HandoverSubstitute = substitute
	r.HandoverTasks = tasks
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Tambahkan method SubmitHandover pada Service aplikasi

Menambahkan DTO HandoverInput dan method SubmitHandover pada Service untuk mengeksekusi validasi domain LV-020 dan menyimpannya melalui Store.

- SubmitHandover memuat aktor dan data cuti berdasarkan leaveID
- SubmitHandover mengembalikan error yang sesuai jika validasi domain gagal
- SubmitHandover menyimpan pembaruan dengan trace domain.TraceHandover

```go
type HandoverInput struct {
	Substitute string `json:"substitute"`
	Tasks      string `json:"tasks"`
}

// SubmitHandover is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID string, leaveID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.GetByID(ctx, leaveID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.Substitute, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · handover

Tambahkan HTTP handler endpoint untuk submit rencana serah terima

Menambahkan endpoint handler `handover` pada HTTP router (misal POST /leave-requests/{id}/handover) yang membaca input HandoverInput dan memanggil Service.SubmitHandover.

- Request POST ke endpoint handover dengan body JSON valid memproses rencana serah terima
- Mengembalikan status HTTP 200 dengan data pengajuan cuti yang diperbarui jika berhasil
- Mengembalikan HTTP 400 Bad Request jika format JSON input salah

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan

Menambahkan interface HandoverPlanInput serta fungsi submitHandoverPlan untuk memanggil endpoint LV-020 di backend.

- Fungsi submitHandoverPlan melakukan POST ke /leave-requests/{id}/handover dengan membawa actorId dan body JSON input
- Mengembalikan Promise dengan tipe LeaveRequest

```ts
export interface HandoverPlanInput {
  substitute: string;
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

## S8 [ui] CREATE frontend/features/leave/handover-plan-form.tsx · HandoverPlanForm

Buat komponen form rencana serah terima tugas (LV-020)

Implementasikan komponen HandoverPlanForm untuk user task LV-020 ('Isi rencana serah terima'). Form ini meminta masukan pengganti (substitute) dan pekerjaan yang diserahkan (handover tasks), lalu mengirimkan data ke endpoint rencana serah terima.

- Komponen HandoverPlanForm dapat menerima actorId, requestId, dan callback onSubmitted.
- Form menyediakan input untuk pengganti dan pekerjaan yang diserahkan.
- Menampilkan pesan kesalahan jika pengiriman gagal.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type LeaveRequest } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (request: LeaveRequest) => void;
}

export function HandoverPlanForm({ actorId, requestId, onSubmitted }: HandoverPlanFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, requestId, { substitute, tasks });
      onSubmitted(updated);
    } catch (err: any) {
      setError(err?.message ?? "Gagal menyimpan rencana serah terima.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Isi Rencana Serah Terima</h3>
      <label>Pengganti<input required value={substitute} onChange={(e) => setSubstitute(e.target.value)} /></label>
      <label>Pekerjaan yang Diserahkan<textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} /></label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={saving}>Simpan Rencana</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan daftar tugas serah terima di workspace cuti karyawan

Perbarui LeaveWorkspace agar menampilkan form serah terima (HandoverPlanForm) untuk permintaan cuti karyawan yang membutuhkan pengisian serah terima.

- Permintaan milik karyawan yang memerlukan rencana serah terima memunculkan HandoverPlanForm.
- Setelah rencana serah terima berhasil disimpan, daftar cuti direload secara otomatis.

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// Di dalam render LeaveWorkspace:
const pendingHandover = requests.filter(
  (r) => r.employeeId === actorId && r.status === "PENDING_HANDOVER"
);

// Render daftar serah terima jika ada:
{pendingHandover.map((req) => (
  <HandoverPlanForm
    key={req.id}
    actorId={actorId}
    requestId={req.id}
    onSubmitted={reload}
  />
))}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan badge style status rencana serah terima

Tambahkan selector class CSS baru untuk status serah terima jika status badge baru digunakan di tabel permintaan cuti.

- Class .leave-status--pending-handover terdefinisi dengan warna dan latar belakang yang sesuai.
- Komponen pendukung card serah terima tertata rapi di layout.

```css
.leave-status--pending-handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-handover-card {
  margin-top: 16px;
  border-left: 4px solid var(--color-pending);
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestHandoverPlan

Tambah unit test domain untuk serah terima rencana cuti (LV-020)

Tambahkan skenario pengujian pada domain leave_request untuk memastikan bahwa rencana serah terima hanya bisa diisi oleh pemohon cuti, mewajibkan pengganti dan deskripsi pekerjaan, serta memastikan status atau tahapan finalisasi tercapai sesuai catatan NOTE-LV-020.

- Test `TestSubmitHandoverPlan` lulus dan memverifikasi pengisian delegasi pengganti dan pekerjaan
- Test memastikan bahwa selain pemohon (misal manajer atau karyawan lain) ditolak dengan `ErrForbidden`

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = req.SubmitHandover(rina, "e-budi", "Pekerjaan sprint 4")
	if err != nil {
		t.Fatalf("unexpected error submitting handover: %v", err)
	}
	if req.HandoverTo != "e-budi" || req.HandoverWork != "Pekerjaan sprint 4" {
		t.Fatalf("unexpected handover state: %+v", req)
	}
	// Validasi jika bukan pemohon yang mengisi
	if err := req.SubmitHandover(budi, "e-rina", "tugas"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceSubmitHandoverPlan

Tambah unit test application service untuk rencana serah terima

Tambahkan test pada application service untuk eksekusi use case serah terima (LV-020), memastikan event log / trace tercatat ke store dan audit trail.

- Test mengecek berhasilnya input rencana serah terima oleh aktor pemohon
- Trace log tercatat dengan kode `LV-020` pada store

```go
func TestSubmitHandoverStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	_, err = svc.Approve(context.Background(), "e-budi", req.ID, "OK")
	if err != nil {
		t.Fatalf("approve error: %v", err)
	}
	err = svc.SubmitHandover(context.Background(), "e-rina", req.ID, HandoverInput{
		DelegateID: "e-budi",
		WorkSummary: "Penanganan tiket support",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	hasTrace := false
	for _, l := range store.Log {
		if l.Trace == "LV-020" {
			hasTrace = true
			break
		}
	}
	if !hasTrace {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integrasi test handler HTTP untuk endpoint serah terima

Buat test HTTP handler untuk endpoint POST `/api/v1/leave-requests/{id}/handover` untuk memvalidasi respon status 200 OK dan pembaruan data serah terima.

- HTTP POST ke `/api/v1/leave-requests/{id}/handover` mengembalikan HTTP 200
- Data payload kembalian memuat field serah terima delegasi

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	hPayload := `{"delegateId":"e-budi","workSummary":"Sprint handoff"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", hPayload)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["handoverTo"] != "e-budi" {
		t.Fatalf("expected handoverTo to be set, got %v", data)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat unit test komponen form serah terima frontend

Buat file test untuk komponen formulir serah terima guna memverifikasi interaksi pengguna dalam memilih pegawai pengganti dan uraian pekerjaan yang diserahkan, serta pemanggilan API terkait.

- Test memverifikasi pengisian field pengganti dan deskripsi pekerjaan
- Fungsi submit memanggil API helper `submitLeaveHandover` dengan parameter yang benar

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits delegate and work handover details", async () => {
    const updated = { id: "r1", status: "APPROVED" } as any;
    const spy = vi.spyOn(api, "submitLeaveHandover").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-budi");
    await user.type(screen.getByLabelText("Pekerjaan yang diserahkan"), "Tugas operasional");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", {
      delegateId: "e-budi",
      workSummary: "Tugas operasional",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

## Risiko

- BPMN menyebut 'Cuti baru final setelah rencana ini diisi', namun tidak merinci apakah status cuti menggunakan enum status baru (misal: 'HANDOVER_PENDING') atau tetap 'APPROVED' dengan flag serah terima.
- BPMN tidak mendefinisikan apakah rencana serah terima dapat diisi sebelum persetujuan atasan atau harus menunggu persetujuan atasan terlebih dahulu karena gateway parallel split (GW-LV-SERAH-SPLIT) terjadi bersamaan dengan LV-003.
- Format payload API persis untuk LV-020 (submitHandoverPlan) dan nama status enum baru ('PENDING_HANDOVER' atau varian lainnya) belum ditentukan di BPMN, perlu sinkronisasi dengan lapisan API/Backend.
- BPMN tidak mendefinisikan secara spesifik apakah rencana serah terima dapat diisi sebelum atasan menyetujui atau harus menunggu approval selesai terlebih dahulu karena split paralel GW-LV-SERAH-SPLIT terjadi setelah event persetujuan LV-004/FLOW-LV-004.
