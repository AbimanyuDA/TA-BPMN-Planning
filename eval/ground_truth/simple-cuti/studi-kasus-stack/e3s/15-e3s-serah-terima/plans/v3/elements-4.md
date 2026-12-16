# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Tambah kolom rencana serah terima pada tabel leave_requests

Buat migrasi skema baru 000003_handover_plan.up.sql yang menambahkan kolom handover_employee_id (referensi ke tabel employees) dan handover_notes pada tabel leave_requests.

- Migrasi 000003_handover_plan.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Kolom handover_employee_id dan handover_notes tersedia pada tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Hapus kolom rencana serah terima pada rollback migrasi

Buat migrasi rollback 000003_handover_plan.down.sql untuk menghapus kolom handover_employee_id dan handover_notes dari tabel leave_requests.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi untuk mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_employee_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri query dan scanning di Store PostgreSQL

Perbarui konstanta selectRequest dan fungsi scan serta kueri insert/update pada backend/internal/leave/adapter/postgres/store.go agar menyertakan handover_employee_id dan handover_notes.

- Store membaca kolom handover_employee_id dan handover_notes ke dalam domain.LeaveRequest saat scan.
- Store.Create atau fungsi update yang bersangkutan dapat menyimpan nilai handover_employee_id dan handover_notes tanpa error.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.handover_employee_id, ''), r.handover_notes, r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.HandoverEmployeeID, &r.HandoverNotes, &r.CreatedAt, &r.DecidedAt)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace, error validasi, dan metode domain untuk penyerahan tugas (LV-020)

Definisikan konstanta trace `TraceHandover = "LV-020"`, error terkait validasi serah terima (misal `ErrHandoverRequired`, `ErrNotOwner`), tambahkan field pengganti dan detail pekerjaan serah terima ke struct `LeaveRequest`, serta sediakan method `SubmitHandover(actor Employee, substituteID, handoverDetails string, now time.Time)` untuk memvalidasi peran dan kelengkapan data rencana serah terima.

- Tersedia konstanta TraceHandover bernilai 'LV-020'
- Method SubmitHandover menolak jika aktor bukan pemilik pengajuan atau bukan RoleEmployee
- Method SubmitHandover menolak jika substituteID atau details kosong

```go
const (
	TraceHandover = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("rencana serah terima wajib diisi")
	ErrHandoverForbidden = errors.New("hanya pemilik pengajuan yang dapat mengisi serah terima")
)

func (r *LeaveRequest) SubmitHandover(actor Employee, substituteID, details string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrHandoverForbidden
	}
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(details) == "" {
		return ErrHandoverRequired
	}
	r.SubstituteID = substituteID
	r.HandoverDetails = details
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.SubmitHandover

Tambahkan use case SubmitHandover pada application service

Buat struct `HandoverInput` dan tambahkan method `SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` pada `Service` untuk mengambil data request, memanggil logika domain serah terima, dan menyimpannya via Store dengan trace `domain.TraceHandover`.

- Method SubmitHandover memvalidasi aktor dan memanggil req.SubmitHandover
- Menyimpan update ke Store dengan domain.TraceHandover ('LV-020')

```go
type HandoverInput struct {
	SubstituteID string `json:"substitute_id"`
	Details      string `json:"details"`
}

// SubmitHandover is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID, id string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SubmitHandover(actor, in.SubstituteID, in.Details); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.handover

Tambahkan HTTP handler endpoint untuk rencana serah terima

Buat method `handover(w http.ResponseWriter, r *http.Request)` pada `Handler` untuk mem-parsing input `HandoverInput` dan memanggil `Service.SubmitHandover`, serta daftarkan route POST `/leave-requests/{id}/handover`.

- Handler mendecode payload JSON HandoverInput dengan benar
- Mengembalikan status HTTP 200 OK beserta payload data ketika berhasil
- Mengembalikan error yang sesuai saat validasi gagal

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

Tambahkan fungsi API client submitHandoverPlan pada frontend

Definisikan tipe input `HandoverPlanInput` dan fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest>` yang memanggil POST ke `/leave-requests/${id}/handover`.

- Fungsi submitHandoverPlan mengeksekusi request POST ke /leave-requests/${id}/handover dengan payload yang sesuai
- Mengembalikan promise objek LeaveRequest

```tsx
export interface HandoverPlanInput {
  substitute_id: string;
  details: string;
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

Buat komponen form serah terima untuk user task LV-020

Buat komponen formulir `LeaveHandoverForm` yang menampilkan pengajuan cuti milik actor yang belum memiliki serah terima atau berstatus menunggu rencana serah terima. Komponen ini menyediakan input teks atau pilihan untuk siapa yang menggantikan (substitute) dan rincian pekerjaan yang diserahkan (handoverNotes), lalu mengirimkannya ke endpoint API terkait.

- Terdapat input pengganti dan catatan pekerjaan yang diserahkan.
- Formulir memvalidasi input sebelum memanggil aksi penyimpanan.
- Menampilkan pesan galat jika pengiriman rencana serah terima gagal.

```tsx
interface LeaveHandoverFormProps {
  actorId: string;
  requests: LeaveRequest[];
  onSubmitted: (updated: LeaveRequest) => void;
}

/** LV-020 Isi rencana serah terima */
export function LeaveHandoverForm({ actorId, requests, onSubmitted }: LeaveHandoverFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [handoverTasks, setHandoverTasks] = useState("");
  const [selectedRequestId, setSelectedRequestId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!selectedRequestId) return;
    setSending(true);
    try {
      // submit handover details
      setSubstitute("");
      setHandoverTasks("");
    } catch (err) {
      setError("Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Rencana serah terima</h2>
      <label>Pengganti
        <input required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>Pekerjaan yang diserahkan
        <textarea required value={handoverTasks} onChange={(e) => setHandoverTasks(e.target.value)} />
      </label>
      <button type="submit" className="leave-button" disabled={sending}>Kirim Serah Terima</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan panel rencana serah terima di halaman cuti

Tambahkan `LeaveHandoverForm` ke dalam layout tampilan `LeaveWorkspace` untuk karyawan, sehingga pengguna dapat mengisi serah terima sesuai instruksi tugas LV-020.

- Komponen `LeaveHandoverForm` dirender di `LeaveWorkspace` ketika pengguna berada di halaman /cuti.
- Pemanggilan callback `onSubmitted` memicu `reload` data pengajuan cuti.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam LeaveWorkspace:
return (
  <main className="leave-page">
    {/* header & filter */}
    <div className="leave-grid">
      <div>
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <LeaveHandoverForm actorId={actorId} requests={requests} onSubmitted={reload} />
      </div>
      {/* ...review panel & table */}
    </div>
  </main>
);
```

## S10 [style] MODIFY frontend/features/leave/leave.css · .leave-handover

Tambahkan style untuk form serah terima dan statusnya

Definisikan aturan styling CSS tambahan untuk form serah terima (`.leave-handover`) dan tata letak pendukung sesuai tema visual yang sudah ada pada `leave.css`.

- Form serah terima memiliki jarak visual yang rapi dan konsisten dengan komponen form lainnya.
- Textarea pekerjaan yang diserahkan memiliki ukuran minimal yang proporsional.

```css
.leave-handover {
  margin-top: 24px;
  display: grid;
  gap: var(--space);
}

.leave-handover__textarea {
  min-height: 80px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestHandoverPlan

Tambah unit test untuk pengisian rencana serah terima pada domain

Menambahkan pengujian domain untuk fungsi/metode penyerahan tugas (handover plan) pada LeaveRequest sesuai aktivitas LV-020. Memverifikasi validasi input rencana serah terima (misalnya substitut/pengganti dan rincian pekerjaan) dan status/kondisi cuti sebelum menjadi final.

- Test lulus ketika karyawan pengaju mengisi rencana serah terima dengan pengganti dan deskripsi pekerjaan yang valid.
- Test menolak serah terima jika aktor bukan pemilik cuti atau field pengganti/pekerjaan kosong.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = req.SubmitHandover(rina, "e-budi", "Pekerjaan tiket support")
	if err != nil {
		t.Fatalf("failed to submit handover: %v", err)
	}
	if req.HandoverSubstituteID != "e-budi" || req.HandoverWork != "Pekerjaan tiket support" {
		t.Fatalf("unexpected handover state: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanService

Tambah unit test service untuk pengisian serah terima dan log audit trace LV-020

Menambahkan pengujian pada Application Service untuk use case serah terima tugas (LV-020), memastikan event log mencatat trace LV-020 dan data serah terima tersimpan ke dalam store.

- Memanggil service.SubmitHandover berhasil memperbarui data permohonan cuti.
- Audit log pada store mencatat event dengan trace bernilai 'LV-020'.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	err = svc.SubmitHandover(context.Background(), "e-rina", got.ID, HandoverInput{
		SubstituteID: "e-budi",
		WorkDescription: "Pekerjaan sprint 12",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("want LV-020 trace in store log, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah test HTTP endpoint serah terima rencana cuti (LV-020)

Menguji endpoint HTTP untuk serah terima tugas (misalnya POST /api/v1/leave-requests/{id}/handover) dengan header aktor karyawan dan payload rencana serah terima.

- POST ke endpoint handover mengembalikan status HTTP 200 OK saat input valid.
- Trace log tersimpan dengan identitas trace 'LV-020'.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"substituteId":"e-budi","workDescription":"Support ticket harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("unexpected trace in log: %+v", store.Log)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat test unit frontend untuk form rencana serah terima (LV-020)

Menambahkan pengujian komponen form serah terima untuk input nama pengganti dan pekerjaan yang diserahkan, serta memvalidasi pemanggilan API saat disubmit.

- Form merender field Pengganti dan Pekerjaan Diserahkan.
- Memanggil API fungsi handover ketika tombol submit diklik dengan input valid.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits substitute and work description", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onComplete = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onComplete={onComplete} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-budi");
    await user.type(screen.getByLabelText("Pekerjaan Diserahkan"), "Pekerjaan tiket");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana" }));
    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-budi",
      workDescription: "Pekerjaan tiket",
    });
    expect(onComplete).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pengisian rencana serah terima dilakukan saat permohonan pertama kali diajukan atau sebagai langkah terpisah (status perantara) setelah approval manager?
- BPMN tidak mendefinisikan apakah rencana serah terima dapat diisi sebelum atau sesudah persetujuan manajer karena berada di percabangan parallel gateway, serta belum ada kejelasan apakah serah terima memerlukan konfirmasi dari karyawan pengganti.
- BPMN tidak merinci apakah pilihan pengganti harus divalidasi dari daftar karyawan aktif atau cukup berupa input teks bebas.
- BPMN tidak menjelaskan status cuti eksplisit antara saat form diajukan dan serah terima dilengkapi (apakah ada status intermediat sebelum final).
- Apakah pengisian rencana serah terima (LV-020) dapat dilakukan bersamaan (paralel) dengan persetujuan atasan/approval atau harus diselesaikan sebelum approval?
- Apakah ada status khusus sebelum rencana serah terima diisi dan disetujui (misalnya status gabungan setelah join parallel gateway)?
- Apakah ada batasan siapa saja karyawan yang boleh dipilih sebagai pengganti pada serah terima tugas?
