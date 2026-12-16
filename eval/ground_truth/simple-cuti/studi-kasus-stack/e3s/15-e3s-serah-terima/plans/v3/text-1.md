# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk field serah terima dan status cuti baru

Menambahkan migrasi 000003_handover_plan.up.sql yang memperbarui constraint status pada tabel leave_requests agar mencakup status transisi (misalnya 'AWAITING_HANDOVER' jika diperlukan sebelum disetujui final), serta menambahkan kolom relasi handover_employee_id (merujuk ke employees) dan handover_notes pada leave_requests.

- Migrasi 000003_handover_plan.up.sql dapat dijalankan tanpa error di database PostgreSQL.
- Kolom handover_employee_id dan handover_notes ada di tabel leave_requests.
- Check constraint status menerima 'AWAITING_HANDOVER' selain status lama ('SUBMITTED', 'APPROVED', 'REJECTED').

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback skema serah terima

Menyediakan file rollback 000003_handover_plan.down.sql untuk mengembalikan constraint status ke semula dan menghapus kolom handover_employee_id serta handover_notes.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi balik tanpa error.
- Kolom serah terima terhapus dan constraint status kembali ke baseline.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
    DROP COLUMN IF EXISTS handover_employee_id,
    DROP COLUMN IF EXISTS handover_notes;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan scan pada Store PostgreSQL

Perbarui konstanta selectRequest dan fungsi scan di store.go agar membaca kolom handover_employee_id dan handover_notes ke struct domain.LeaveRequest, serta tambahkan method untuk memperbarui serah terima (SubmitHandover).

- Fungsi scan membaca 13 kolom dengan tepat sesuai urutan query selectRequest.
- Query pengembalian data cuti mencakup field serah terima tanpa runtime scanning error.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_employee_id, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverEmployeeID, &r.HandoverNotes)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambahkan model domain dan trace untuk pengisian rencana serah terima LV-020

Definisikan konstanta trace TraceHandover (`LV-020`), error terkait serah terima (seperti `ErrHandoverIncomplete`, `ErrInvalidHandoverState`), serta metode domain pada `LeaveRequest` untuk mengisi data serah terima dan memvalidasi bahwa delegasi pengganti dan rincian pekerjaan wajib diisi.

- Metode SubmitHandover menolak eksekusi jika actor bukan pemilik pengajuan cuti.
- Metode SubmitHandover menolak jika delegateID atau tasks kosong.
- Konstanta TraceHandover bernilai 'LV-020'.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("rencana serah terima wajib diisi")
)

type HandoverPlan struct {
	DelegateID string `json:"delegate_id"`
	DelegateName string `json:"delegate_name"`
	TasksDescription string `json:"tasks_description"`
}

func (r *LeaveRequest) SubmitHandover(actor Employee, delegateID, delegateName, tasks string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if strings.TrimSpace(delegateID) == "" || strings.TrimSpace(tasks) == "" {
		return ErrHandoverRequired
	}
	r.Handover = &HandoverPlan{
		DelegateID: delegateID,
		DelegateName: delegateName,
		TasksDescription: strings.TrimSpace(tasks),
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Tambahkan usecase SubmitHandover untuk LV-020 pada Service

Buat DTO `HandoverInput` dan metode `SubmitHandover(ctx context.Context, actorID string, leaveRequestID string, in HandoverInput) (domain.LeaveRequest, error)` pada `Service` untuk memverifikasi actor, mengambil pengajuan cuti, memanggil logika domain, lalu menyimpannya ke persistence store dengan trace `TraceHandover`.

- Service memverifikasi identitas aktor sebelum memproses handover.
- Menyimpan pembaruan ke store dengan trace LV-020.
- Mengembalikan error jika data request cuti tidak ditemukan.

```go
type HandoverInput struct {
	DelegateID       string `json:"delegate_id"`
	DelegateName     string `json:"delegate_name"`
	TasksDescription string `json:"tasks_description"`
}

// SubmitHandover is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SubmitHandover(actor, in.DelegateID, in.DelegateName, in.TasksDescription); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambahkan HTTP handler endpoint untuk mengisi rencana serah terima cuti

Tambahkan rute HTTP POST (misal `/leave-requests/{id}/handover`) dan fungsi handler `submitHandover(w http.ResponseWriter, r *http.Request)` untuk mendecode payload `HandoverInput` dan memanggil `Service.SubmitHandover`.

- Handler mendecode payload JSON request dengan benar menggunakan helper decode.
- Handler mengembalikan response HTTP 200 dengan data terbaru ketika serah terima berhasil disimpan.
- Handler mengembalikan error yang sesuai melalui fail(w, r, err) jika service gagal.

```go
func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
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

Tambahkan fungsi client API frontend untuk submitHandoverPlan

Definisikan interface `HandoverPlanInput` dan fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest>` yang memanggil endpoint handover.

- Fungsi submitHandoverPlan mengirim request POST ke path `/leave-requests/${id}/handover` dengan header actorId dan JSON body input.

```ts
export interface HandoverPlanInput {
  delegateId: string;
  delegateName: string;
  tasksDescription: string;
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

Buat komponen formulir rencana serah terima tugas (LV-020)

Menambahkan komponen HandoverPlanForm untuk memenuhi tugas pengguna LV-020 (Isi rencana serah terima). Komponen ini menampilkan daftar permintaan cuti karyawan yang disetujui atasan namun belum melengkapi rencana serah terima, serta menyediakan kolom input penerima delegasi (pengganti) dan rincian pekerjaan yang diserahkan.

- Formulir LV-020 hanya muncul bagi pemohon cuti yang memiliki permohonan disetujui tetapi belum melengkapi serah terima
- Validasi input memastikan pihak pengganti dan rincian pekerjaan wajib diisi sebelum disubmit

```tsx
import { useState, type FormEvent } from "react";
import type { LeaveRequest } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  requests: LeaveRequest[];
  onSubmitHandover: (requestId: string, handoverTo: string, tasks: string) => Promise<void>;
}

export function HandoverPlanForm({ actorId, requests, onSubmitHandover }: HandoverPlanFormProps) {
  const pendingHandovers = requests.filter(
    (r) => r.employeeId === actorId && (r.status as string) === "APPROVED" && !r.handoverPlan
  );
  const [selectedId, setSelectedId] = useState(pendingHandovers[0]?.id ?? "");
  const [handoverTo, setHandoverTo] = useState("");
  const [tasks, setTasks] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (pendingHandovers.length === 0) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await onSubmitHandover(selectedId, handoverTo, tasks);
      setHandoverTo("");
      setTasks("");
    } catch (err: any) {
      setError(err?.message ?? "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input required value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)} />
      </label>
      <label>
        Rincian Tugas yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" className="leave-button" disabled={busy}>Kirim Rencana</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan komponen serah terima (LV-020) ke dalam halaman kerja cuti

Menampilkan HandoverPlanForm pada workspace pemohon cuti serta mengintegrasikan pemanggilan aksi penyimpanan serah terima dan pembaruan data tampilan.

- Komponen HandoverPlanForm dirender saat pengguna masuk sebagai pemohon cuti
- Setelah serah terima berhasil disubmit, daftar permohonan dimuat ulang melalui `reload()`

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// di dalam fungsi LeaveWorkspace:
  const handleHandoverSubmit = async (requestId: string, handoverTo: string, tasks: string) => {
    await submitHandoverPlan(actorId, requestId, { handoverTo, tasks });
    reload();
  };

  // Di bagian render antarmuka untuk karyawan:
  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <div className="leave-main-column">
          <HandoverPlanForm actorId={actorId} requests={requests} onSubmitHandover={handleHandoverSubmit} />
          {/* panel status & tabel riwayat */}
        </div>
      </div>
    </main>
  );
```

## S10 [style] MODIFY frontend/features/leave/leave.css · .leave-main-column

Tambahkan tata letak kolom konten dan status badge untuk serah terima

Menambahkan styling `.leave-main-column` untuk menata formulir tambahan serah terima dan styling badge jika ada status serah terima yang relevan.

- Ruang vertikal dan gap antar card di kolom utama tertata konsisten 24px
- Gaya tombol dan input dalam form serah terima mewarisi class `.leave-form` dan `.leave-button`

```css
.leave-main-column {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.leave-status--handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test untuk pengisian rencana serah terima pada domain

Menambahkan pengujian domain untuk fungsi pengisian rencana serah terima (LV-020). Menguji bahwa pengisian rencana serah terima hanya dapat dilakukan jika status cuti disetujui (atau dalam status menunggu serah terima), oleh pemohon cuti terkait, serta memvalidasi bahwa delegasi pengganti dan rincian pekerjaan tidak boleh kosong.

- Pengujian TestSubmitHandoverPlan berhasil dijalankan dengan 'go test ./backend/internal/leave/domain/...'
- Memastikan error dihasilkan jika field pengganti atau rincian pekerjaan kosong
- Memastikan error otorisasi terjadi bila aktor yang mengisi rencana serah terima bukan pemohon cuti

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	_ = req.Approve(budi, "Disetujui", now)

	err := req.SubmitHandover(rina, "e-siti", "Mengerjakan tiket support", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverTo != "e-siti" || req.HandoverWork != "Mengerjakan tiket support" {
		t.Fatalf("unexpected handover data: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanWithTrace

Tambah integration test untuk service serah terima beserta trace audit LV-020

Menambahkan skenario pengetesan pada service application saat pengajuan rencana serah terima (SubmitHandover), memastikan data tersimpan ke store dan mencatat trace audit log 'LV-020'.

- Pengetesan service lolos via 'go test ./backend/internal/leave/application/...'
- Trace 'LV-020' dipastikan tercatat di dalam store.Log

```go
func TestSubmitHandoverPlanWithTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{})

	err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{
		DelegateID: "e-siti",
		Workload:   "Menghandle klien harian",
	})
	if err != nil {
		t.Fatalf("unexpected handover error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("want last trace LV-020, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah endpoint HTTP test untuk pengisian rencana serah terima

Menambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/handover dengan memeriksa respons HTTP 200 OK serta payload status dan handover data yang dikembalikan.

- Endpoint POST /api/v1/leave-requests/{id}/handover merespons status HTTP 200 dengan payload yang sesuai
- Handler test lulus via 'go test ./backend/internal/leave/adapter/http/...'

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	handoverPayload := `{"delegateId":"e-siti","workload":"Dukungan operasional harian"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverPayload)
	if code != http.StatusOK {
		t.Fatalf("handover failed: status %d, body %v", code, res)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat unit test komponen form serah terima cuti

Membuat file pengetesan UI Vitest dan Testing Library untuk komponen LeaveHandoverForm (LV-020). Menguji proses pengisian nama delegasi pengganti dan pekerjaan yang dialihkan serta pemanggilan fungsi API yang sesuai.

- Test 'submits the handover plan with replacement and tasks' berhasil dieksekusi dengan Vitest
- Form serah terima mencegah submit apabila field pengganti atau rincian pekerjaan kosong

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits the handover plan with replacement and tasks", async () => {
    const user = userEvent.setup();
    const handoverSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onComplete = vi.fn();

    render(<LeaveHandoverForm requestId="req-123" actorId="e-rina" onComplete={onComplete} />);

    await user.type(screen.getByLabelText("Pengganti"), "e-siti");
    await user.type(screen.getByLabelText("Rincian Pekerjaan"), "Serah terima tiket backlog");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana" }));

    expect(handoverSpy).toHaveBeenCalledWith("req-123", "e-rina", {
      delegateId: "e-siti",
      workload: "Serah terima tiket backlog",
    });
  });
});
```

## Risiko

- BPMN menyebutkan parallel gateway antara pencatatan persetujuan dan pengisian serah terima, namun belum mendefinisikan secara eksplisit nama status intermediate (misal: 'AWAITING_HANDOVER') sebelum cuti berstatus final 'APPROVED'.
- BPMN menyebutkan bahwa cuti baru final setelah rencana serah terima diisi, namun tidak mendefinisikan secara eksplisit apakah status permintaan cuti memiliki status perantara baru (misal: PENDING_HANDOVER) atau tetap APPROVED saat menunggu pengisian serah terima.
- Apakah karyawan pengganti (handoverTo) harus dipilih dari daftar karyawan aktif (dropdown) atau berupa teks bebas? BPMN tidak merinci validasi ini.
- Apakah pengisian rencana serah terima (LV-020) hanya bisa dilakukan setelah cuti berstatus disetujui (LV-003) atau boleh diisi secara bersamaan / asinkron karena gateway berjenis parallel (GW-LV-SERAH-SPLIT)?
