# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk menambahkan kolom rencana serah terima

Buat file migrasi 000003_handover_plan.up.sql untuk menambahkan kolom handover_employee_id dan handover_notes pada tabel leave_requests serta foreign key ke tabel employees.

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada database.
- Kolom handover_employee_id dan handover_notes tersedia di tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk kolom rencana serah terima

Buat file migrasi 000003_handover_plan.down.sql untuk menghapus kolom handover_employee_id dan handover_notes jika migrasi di-rollback.

- Migrasi rollback 000003_handover_plan.down.sql berhasil mengeksekusi penghapusan kolom dari tabel leave_requests tanpa error.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_employee_id,
    DROP COLUMN IF EXISTS handover_notes;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan scan helper untuk membaca data rencana serah terima

Tambahkan kolom handover_employee_id dan handover_notes ke dalam konstanta query `selectRequest` dan perbarui fungsi `scan` untuk memetakan field serah terima ke domain model.

- Query selectRequest menyertakan handover_employee_id dan handover_notes.
- Fungsi scan berhasil memetakan handover_employee_id dan handover_notes ke entitas domain.LeaveRequest.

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

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan method untuk memperbarui rencana serah terima

Tambahkan method `UpdateHandoverPlan` pada `Store` untuk menyimpan pegawai pengganti dan catatan serah terima pada pengajuan cuti serta mencatat event terkait.

- Method UpdateHandoverPlan berhasil mengupdate record leave_requests dan menambahkan log leave_events.
- Data handover_employee_id dan handover_notes tersimpan dengan benar di PostgreSQL.

```go
func (s Store) UpdateHandoverPlan(ctx context.Context, id, handoverEmpID, notes, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var empID string
		var status string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET handover_employee_id = $2, handover_notes = $3
WHERE id = $1::uuid
RETURNING employee_id, status`,
			id, handoverEmpID, notes,
		).Scan(&empID, &status)
		if err != nil {
			return err
		}
		return event(ctx, tx, id, empID, trace, status, map[string]string{
			"handover_employee_id": handoverEmpID,
			"handover_notes":       notes,
		})
	})
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace, error, dan method domain untuk rencana serah terima LV-020

Menambahkan konstanta TraceHandover = "LV-020", error ErrHandoverRequired, serta field atau method untuk memperbarui rencana serah terima pada LeaveRequest (pengganti dan pekerjaan yang diserahkan).

- Domain menyediakan method/validasi bahwa substituteID dan handoverNotes tidak boleh kosong
- TraceHandover bernilai 'LV-020'

```go
const (
	TraceHandover = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("rencana serah terima wajib diisi")
)

func (r *LeaveRequest) SetHandover(substituteID, handoverNotes string) error {
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(handoverNotes) == "" {
		return ErrHandoverRequired
	}
	r.SubstituteID = substituteID
	r.HandoverNotes = handoverNotes
	return nil
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan use case SubmitHandover pada Service aplikasi cuti

Menambahkan struct HandoverInput dan method SubmitHandover pada Service untuk mengeksekusi pengisian rencana serah terima (LV-020).

- Hanya pemilik permintaan cuti yang dapat mengisi rencana serah terima
- Pemanggilan SubmitHandover mencatat trace event domain.TraceHandover

```go
type HandoverInput struct {
	SubstituteID  string `json:"substitute_id"`
	HandoverNotes string `json:"handover_notes"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := req.SetHandover(in.SubstituteID, in.HandoverNotes); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceHandover)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP POST untuk serah terima cuti

Menambahkan method handler handover untuk menerima input serah terima dan memanggil s.Service.SubmitHandover.

- Request POST ke endpoint handover dengan body valid mengembalikan status 200 dan data cuti terupdate
- Request dengan payload tidak valid mengembalikan status 400

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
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

## S8 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan

Menambahkan fungsi submitHandoverPlan pada lib client API untuk memanggil endpoint serah terima backend.

- Fungsi submitHandoverPlan mengirimkan method POST dengan payload substitute_id dan handover_notes ke endpoint leave request terkait

```ts
/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  input: { substitute_id: string; handover_notes: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S9 [ui] CREATE frontend/features/leave/leave-handover-form.tsx · LeaveHandoverForm

Buat komponen form pengisian rencana serah terima tugas cuti

Implementasikan komponen UI formulir untuk tugas LV-020 (Isi rencana serah terima). Komponen ini menampilkan daftar permintaan cuti karyawan yang disetujui namun membutuhkan rencana serah terima (atau opsi input pengganti dan deskripsi pekerjaan serah terima) serta mengirimkan data rencana serah terima.

- Form menampilkan pilihan rekan kerja sebagai pengganti selain actor yang sedang aktif.
- Form menyediakan input teks untuk deskripsi pekerjaan yang diserahkan.
- Menampilkan pesan validasi jika rekan kerja atau rincian pekerjaan belum diisi.

```tsx
import { useState, type FormEvent } from "react";
import type { LeaveRequest, Employee } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitHandover: (requestId: string, handoverToId: string, handoverNotes: string) => Promise<void>;
}

export function LeaveHandoverForm({ actorId, requests, employees, onSubmitHandover }: LeaveHandoverFormProps) {
  const pendingHandover = requests.filter((r) => r.employeeId === actorId && !r.handoverCompleted && r.status === "APPROVED");
  const [selectedId, setSelectedId] = useState(pendingHandover[0]?.id ?? "");
  const [handoverToId, setHandoverToId] = useState("");
  const [handoverNotes, setHandoverNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (pendingHandover.length === 0) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!handoverToId || !handoverNotes.trim()) {
      setError("Pengganti dan deskripsi pekerjaan serah terima wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      await onSubmitHandover(selectedId, handoverToId, handoverNotes);
      setHandoverNotes("");
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi Rencana Serah Terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <select value={handoverToId} onChange={(e) => setHandoverToId(e.target.value)} required>
          <option value="">Pilih pengganti</option>
          {employees.filter((emp) => emp.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea value={handoverNotes} onChange={(e) => setHandoverNotes(e.target.value)} required rows={3} />
      </label>
      <button type="submit" className="leave-button" disabled={submitting}>Kirim Rencana Serah Terima</button>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan LeaveHandoverForm di halaman ruang kerja cuti

Integrasikan komponen LeaveHandoverForm ke dalam LeaveWorkspace agar pegawai yang memiliki pengajuan cuti yang disetujui dapat mengisi rencana serah terima sesuai alur LV-020.

- Komponen LeaveHandoverForm ter-render di workspace cuti untuk peran pegawai.
- Daftar pengajuan cuti dan state halaman ter-refresh setelah form serah terima berhasil dikirim.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam fungsi LeaveWorkspace:
  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <LeaveHandoverForm
            actorId={actorId}
            requests={requests}
            employees={employees}
            onSubmitHandover={async (reqId, toId, notes) => {
              // panggil API dan segarkan status permintaan
              reload();
            }}
          />
        </div>
        {/* ... panel lainnya ... */}
      </div>
    </main>
  );
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk formulir rencana serah terima

Menambahkan style pendukung komponen serah terima di leave.css seperti penataan error text, spacing antar kartu form serah terima, dan helper text.

- Class .leave-handover-item dan .leave-error terdefinisi di leave.css.
- Komponen form serah terima memiliki layout dan tipografi yang seragam dengan form ajukan cuti.

```css
.leave-handover-item {
  display: grid;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-handover-item:last-child {
  border-bottom: none;
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestHandoverPlan

Tambah unit test domain untuk validasi pengisian rencana serah terima

Menambahkan pengujian pada domain leave_request untuk memastikan pengisian rencana serah terima (delegated_to dan handover_notes) pada task LV-020 berhasil memvalidasi input kosong dan hanya dapat dilakukan saat status permintaan sesuai/dalam alur serah terima.

- Test gagal jika delegasi (siapa yang menggantikan) atau catatan pekerjaan kosong
- Test berhasil saat delegasi dan catatan pekerjaan terisi valid

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = req.SubmitHandover("", "Tugas")
	if !errors.Is(err, ErrHandoverIncomplete) {
		t.Fatalf("want ErrHandoverIncomplete, got %v", err)
	}
	err = req.SubmitHandover("e-budi", "Menghandle tiket support")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverTo != "e-budi" || req.HandoverNotes != "Menghandle tiket support" {
		t.Fatalf("unexpected handover state: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanService

Tambah unit test service untuk alur pengisian serah terima dan pencatatan trace LV-020

Menambahkan test case pada application service untuk eksekusi penyimpanan rencana serah terima dan verifikasi bahwa log trace audit memuat event trace LV-020.

- Panggilan service SubmitHandover berhasil menyimpan data ke store
- Trace audit event mencatat identifier LV-020

```go
func TestSubmitHandoverPlanStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	
	err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, HandoverInput{
		DelegateTo: "e-andi",
		Notes:      "Handover deployment",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected trace LV-020, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integration test endpoint HTTP untuk submit rencana serah terima

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/handover dengan memeriksa respons kode HTTP 200 dan perubahan data serah terima.

- POST ke /api/v1/leave-requests/{id}/handover mengembalikan HTTP status 200 OK
- Event store log mencatat trace LV-020

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"delegateTo":"e-andi","notes":"Handover maintenance rutin"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected trace LV-020 in store log, got %+v", store.Log)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat unit test komponen formulir rencana serah terima LV-020

Menulis pengujian React Testing Library untuk form rencana serah terima LV-020 guna memverifikasi pemanggilan API handover saat disubmit dan penanganan validasi input.

- Komponen form dapat dirender dan menerima input pengganti serta deskripsi pekerjaan
- Fungsi API submitHandoverPlan terpanggil dengan payload dan actor ID yang tepat saat tombol diklik

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover delegate and notes", async () => {
    const user = userEvent.setup();
    const handoverSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onDone = vi.fn();

    render(<LeaveHandoverForm requestId="req-1" actorId="e-rina" onSubmitted={onDone} />);
    await user.type(screen.getByLabelText("Pengganti"), "e-andi");
    await user.type(screen.getByLabelText("Rencana Pekerjaan"), "Dokumentasi sprint");
    await user.click(screen.getByRole("button", { name: "Kirim Serah Terima" }));

    expect(handoverSpy).toHaveBeenCalledWith("e-rina", "req-1", {
      delegateTo: "e-andi",
      notes: "Dokumentasi sprint",
    });
    expect(onDone).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyebutkan bahwa cuti baru final setelah rencana serah terima diisi, namun tidak mendefinisikan secara eksplisit apakah ada status transisi baru (misal: 'APPROVED_PENDING_HANDOVER' atau tetap 'APPROVED') sebelum join parallel gateway selesai.
- BPMN tidak menspesifikasikan secara eksplisit apakah status cuti berubah menjadi status baru saat rencana serah terima diisi (misal: 'HANDOVER_SUBMITTED' vs tetap 'APPROVED'). Perlu konfirmasi apakah ada status antara.
- BPMN tidak menjelaskan apakah pengganti (substitute) harus merupakan karyawan aktif atau memiliki departemen yang sama.
- Apakah rencana serah terima dapat diedit kembali setelah dikirimkan, atau langsung mengunci status pengajuan cuti secara final?
- Apakah pengisian rencana serah terima (LV-020) hanya diizinkan setelah cuti disetujui atasan, atau pemohon dapat mengisinya kapan saja setelah pengajuan dibuat?
- Apakah pihak pengganti (delegateTo) memerlukan persetujuan konfirmasi tersendiri sebelum alur cuti join ke LV-MERGE?
