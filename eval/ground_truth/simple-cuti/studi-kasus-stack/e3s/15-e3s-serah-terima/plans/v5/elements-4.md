# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema tabel untuk rencana serah terima cuti

Menambahkan kolom handover_to (referensi ke tabel employees) dan handover_notes pada tabel leave_requests untuk menyimpan siapa pengganti serta rincian pekerjaan yang diserahkan sesuai tugas LV-020.

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom handover_to dan handover_notes ada pada tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback migrasi skema rencana serah terima cuti

Menghapus kolom handover_to dan handover_notes dari tabel leave_requests saat rollback migrasi dijalankan.

- Migrasi 000003_handover_plan.down.sql berhasil dijalankan dan menghapus kolom handover_to serta handover_notes.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest, scan, dan fungsi update/insert untuk rencana serah terima

Perbarui query selectRequest dan fungsi scan untuk membaca kolom handover_to dan handover_notes. Tambahkan metode SaveHandoverPlan untuk memperbarui handover_to dan handover_notes pada leave_requests serta mencatat event terkait di leave_events dalam satu transaksi.

- Metode pembacaan (scan) memetakan field HandoverTo dan HandoverNotes tanpa error.
- Metode SaveHandoverPlan berhasil memperbarui handover_to dan handover_notes serta membuat entri baru di leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandoverPlan(ctx context.Context, id, handoverTo, notes, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		ct, err := tx.Exec(ctx, `UPDATE leave_requests SET handover_to = $1, handover_notes = $2 WHERE id = $3`, handoverTo, notes, id)
		if err != nil { return err }
		if ct.RowsAffected() == 0 { return pgx.ErrNoRows }
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace, error serah terima, dan field handover pada entitas LeaveRequest

Tambahkan TraceHandover = "LV-020", error sentinel ErrHandoverToRequired, ErrHandoverNotesRequired, dan ErrCannotHandover (apabila status bukan SUBMITTED atau bukan pemilik permohonan). Tambahkan field HandoverTo dan HandoverNotes ke struct LeaveRequest beserta metode domain Validasi/AssignHandover jika diperlukan.

- LeaveRequest memiliki field HandoverTo dan HandoverNotes bertipe string
- Tersedia konstanta TraceHandover dengan nilai 'LV-020'
- Tersedia sentinel error untuk validasi data serah terima yang kosong

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrHandoverToRequired    = errors.New("handover_to is required")
	ErrHandoverNotesRequired = errors.New("handover_notes is required")
)

type LeaveRequest struct {
	// existing fields...
	HandoverTo    string `json:"handover_to,omitempty"`
	HandoverNotes string `json:"handover_notes,omitempty"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan metode SubmitHandoverPlan pada Service application

Definisikan HandoverInput struct { HandoverTo string `json:"handover_to"`; Notes string `json:"notes"` } dan tambahkan method SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) error pada Service. Method memeriksa apakah actor berhak (pemilik permohonan dengan role employee), memvalidasi kelengkapan HandoverTo dan Notes, lalu memanggil s.Store.SaveHandoverPlan(ctx, requestID, in.HandoverTo, in.Notes, actorID, domain.TraceHandover).

- Memanggil SaveHandoverPlan pada Store dengan trace LV-020
- Mengembalikan ErrForbidden bila aktor bukan employee
- Mengembalikan error bila HandoverTo atau Notes kosong

```go
type HandoverInput struct {
	HandoverTo string `json:"handover_to"`
	Notes      string `json:"notes"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) error {
	a, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if a.Role != domain.RoleEmployee { return domain.ErrForbidden }
	if strings.TrimSpace(in.HandoverTo) == "" { return domain.ErrHandoverToRequired }
	if strings.TrimSpace(in.Notes) == "" { return domain.ErrHandoverNotesRequired }
	return s.Store.SaveHandoverPlan(ctx, requestID, strings.TrimSpace(in.HandoverTo), strings.TrimSpace(in.Notes), actorID, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route dan handler HTTP untuk pengisian rencana serah terima

Tambahkan rute POST /leave-requests/{id}/handover pada Handler.Register(mux). Buat fungsi handler handover(w http.ResponseWriter, r *http.Request) yang mendecode application.HandoverInput dari request body, mengekstrak id dari r.PathValue("id"), memanggil h.Service.SubmitHandoverPlan, dan mengembalikan HTTP 200/204 jika berhasil.

- Endpoint POST /leave-requests/{id}/handover terdaftar dan menangani input handover
- Mengembalikan respons 200 OK saat berhasil
- Mengembalikan respons error yang sesuai (400 untuk bad input, 403 untuk forbidden) jika validasi gagal

```go
mux.HandleFunc("POST /leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan dan perbarui tipe LeaveRequest

Perbarui interface LeaveRequest dengan field handover_to dan handover_notes. Buat interface HandoverInput { handover_to: string; notes: string } dan export fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<void> yang memanggil POST /leave-requests/${id}/handover.

- Fungsi submitHandoverPlan mengirimkan POST ke endpoint /leave-requests/:id/handover dengan payload JSON yang benar
- Interface LeaveRequest di TypeScript mencakup handover_to dan handover_notes

```typescript
export interface HandoverInput {
  handover_to: string;
  notes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-handover

Tambahkan class CSS untuk formulir dan panel rencana serah terima

Tambahkan selektor dan penataan gaya CSS untuk komponen rencana serah terima (handover), termasuk styling tombol kecil/inline, kontainer form handover, dan field input keterangan.

- Class .leave-handover dan .leave-button--small terdefinisi dan dapat digunakan pada elemen tampilan serah terima cuti.

```css
.leave-handover {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
}

.leave-handover__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.leave-button--small {
  padding: 4px 12px;
  font-size: 0.8125rem;
}

.leave-badge-info {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}
```

## S9 [ui] CREATE frontend/features/leave/handover-plan-form.tsx · HandoverPlanForm

Buat komponen formulir rencana serah terima cuti

Buat komponen HandoverPlanForm yang menerima request: LeaveRequest, actorId: string, employees: Employee[], dan onSubmitted: () => void. Menyediakan form untuk memilih rekan pengganti (handover_to) dari daftar employees dan mengisi rincian tugas yang diserahkan (notes/handover_notes) dengan memanggil submitHandoverPlan dari @/lib/api.

- Komponen HandoverPlanForm merender dropdown pengganti dan textarea catatan.
- Memanggil submitHandoverPlan saat dikirim dan mengeksekusi onSubmitted saat respons berhasil diterima.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { Employee, LeaveRequest, submitHandoverPlan } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: () => void;
}

export function HandoverPlanForm({ actorId, request, employees, onSubmitted }: HandoverPlanFormProps) {
  const [handoverTo, setHandoverTo] = useState(request.handover_to || "");
  const [notes, setNotes] = useState(request.handover_notes || "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const availableColleagues = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!handoverTo.trim() || !notes.trim()) {
      setError("Pengganti dan catatan serah terima wajib diisi.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await submitHandoverPlan(actorId, request.id, { handover_to: handoverTo, notes });
      onSubmitted();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-handover" onSubmit={handleSubmit}>
      <label>
        Pengganti
        <select value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)} required>
          <option value="">Pilih rekan...</option>
          {availableColleagues.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} required />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-handover__actions">
        <button type="submit" className="leave-button leave-button--small" disabled={busy}>
          {busy ? "Menyimpan..." : "Kirim Serah Terima"}
        </button>
      </div>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom serah terima dan form LV-020 pada daftar permohonan cuti

Perbarui LeaveList untuk menerima props opsional employees, actorId, dan onUpdated. Tampilkan informasi pengganti (handover_to) dan catatan (handover_notes) bila ada. Jika permohonan milik pemohon saat ini dan rencana serah terima belum diisi (handover_to kosong), sediakan toggle untuk menampilkan HandoverPlanForm.

- Pengguna melihat informasi serah terima pada baris permohonan cuti.
- Form rencana serah terima tampil bagi pemilik pengajuan cuti yang belum mengisi serah terima.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  employees?: Employee[];
  onUpdated?: () => void;
}

// Di dalam render table row:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.handover_to ? (
    <div className="leave-badge-info">Serah terima: {r.handover_to} - {r.handover_notes}</div>
  ) : actorId === r.employeeId && r.status === "SUBMITTED" && employees && onUpdated ? (
    <HandoverPlanForm actorId={actorId} request={r} employees={employees} onSubmitted={onUpdated} />
  ) : null}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan dan callback mutasi ke LeaveList

Perbarui pemanggilan LeaveList di dalam LeaveWorkspace untuk meneruskan employees, actorId, dan reload ke LeaveList agar pengisian rencana serah terima LV-020 dapat dilakukan dan memicu pembaruan data tampilan.

- LeaveList menerima actorId, employees, dan onUpdated reload dari LeaveWorkspace.
- Setelah rencana serah terima diisi, data permintaan cuti dimuat ulang secara otomatis.

```tsx
<LeaveList
  title={manager ? "Semua permintaan cuti" : "Permintaan cuti Anda"}
  requests={visibleRequests}
  showEmployee={manager}
  actorId={actorId}
  employees={employees}
  onUpdated={reload}
/>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveHandoverPlan

Implementasikan SaveHandoverPlan pada in-memory mock leavetest.Store

Tambahkan method SaveHandoverPlan(ctx context.Context, id, handoverTo, notes, actorID, trace string) error pada mock leavetest.Store. Method ini memperbarui request di map s.Saved dengan nilai HandoverTo dan HandoverNotes, serta menambahkan Event{RequestID: id, Trace: trace} ke s.Log.

- Store in-memory leavetest.Store mengimplementasikan SaveHandoverPlan dengan signature yang sesuai antarmuka store.
- Pemanggilan SaveHandoverPlan mengupdate record pada map s.Saved dan mencatat trace event di s.Log.

```go
func (s *Store) SaveHandoverPlan(_ context.Context, id, handoverTo, notes, actorID, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HandoverTo = handoverTo
	r.HandoverNotes = notes
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlan

Tambahkan pengujian Service.SubmitHandoverPlan

Tambahkan unit test untuk method SubmitHandoverPlan pada Service. Uji skenario sukses (actor employee mengisi serah terima, trace LV-020 tercatat), penolakan jika actor adalah manager (domain.ErrForbidden), serta validasi ketika HandoverTo kosong (domain.ErrHandoverToRequired) atau Notes kosong (domain.ErrHandoverNotesRequired).

- Pengujian memverifikasi bahwa aktor bukan employee ditolak dengan ErrForbidden.
- Pengujian memverifikasi validasi field HandoverTo dan Notes.
- Pengujian memverifikasi bahwa pengisian rencana serah terima yang valid mencatat event dengan TraceHandover (LV-020).

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	req, err := s.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatal(err)
	}

	// Error validations
	if err := s.SubmitHandoverPlan(context.Background(), "e-budi", req.ID, HandoverInput{HandoverTo: "e-dimas", Notes: "Task"}); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := s.SubmitHandoverPlan(context.Background(), "e-rina", req.ID, HandoverInput{HandoverTo: "", Notes: "Task"}); !errors.Is(err, domain.ErrHandoverToRequired) {
		t.Fatalf("want ErrHandoverToRequired, got %v", err)
	}
	if err := s.SubmitHandoverPlan(context.Background(), "e-rina", req.ID, HandoverInput{HandoverTo: "e-dimas", Notes: " "}); !errors.Is(err, domain.ErrHandoverNotesRequired) {
		t.Fatalf("want ErrHandoverNotesRequired, got %v", err)
	}

	// Success case
	err = s.SubmitHandoverPlan(context.Background(), "e-rina", req.ID, HandoverInput{HandoverTo: "e-dimas", Notes: "Task handing over"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 in log, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverPlanHTTP

Tambahkan pengujian endpoint POST /leave-requests/{id}/handover

Tambahkan test function TestSubmitHandoverPlanHTTP pada handler_test.go. Buat cuti baru terlebih dahulu, lalu panggil endpoint POST /api/v1/leave-requests/{id}/handover dengan payload json { handover_to, notes } dari aktor 'e-rina'. Pastikan status respons adalah 200 OK dan log pada store mencatat event dengan trace 'LV-020'.

- Endpoint POST /leave-requests/{id}/handover mengembalikan HTTP status 200 OK saat diberikan input valid.
- Event LV-020 tercatat di store log setelah endpoint berhasil dieksekusi.

```go
func TestSubmitHandoverPlanHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"handover_to":"e-dimas","notes":"Gantikan tiket harian"}`
	code, body = call(t, h, "POST", "/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · submitHandoverPlan

Tambahkan pengujian klien API submitHandoverPlan

Tambahkan unit test di frontend/lib/api.test.ts untuk menguji fungsi submitHandoverPlan. Pastikan fungsi mengirimkan HTTP request POST ke endpoint /leave-requests/${id}/handover dengan header X-Actor-Id yang benar dan payload body JSON handover_to dan notes.

- Pengujian memverifikasi URL /leave-requests/{id}/handover dipanggil dengan method POST.
- Pengujian memverifikasi payload body berisi handover_to dan notes serta header X-Actor-Id terpasang.

```ts
it("submits handover plan to the correct endpoint with actor header", async () => {
  const fetchMock = reply(200, { status: "ok" });

  await submitHandoverPlan("e-rina", "r1", { handover_to: "e-dimas", notes: "Pekerjaan sprint 2" });

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/leave-requests/r1/handover");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ handover_to: "e-dimas", notes: "Pekerjaan sprint 2" });
});
```

## S16 [test] CREATE frontend/features/leave/handover-plan-form.test.tsx

Buat unit test untuk komponen HandoverPlanForm

Buat test suite menggunakan Vitest dan React Testing Library untuk komponen HandoverPlanForm. Uji bahwa opsi dropdown pengganti tidak menyertakan pemohon sendiri (actorId), validasi form ketika submit dengan field kosong, dan pemanggilan submitHandoverPlan serta callback onSubmitted ketika form diisi lengkap.

- Komponen HandoverPlanForm merender opsi pengganti tanpa menyertakan user yang sedang login.
- Pemanggilan submitHandoverPlan terverifikasi dengan data pengganti dan catatan yang dipilih.
- Callback onSubmitted dipanggil setelah pengiriman berhasil.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverPlanForm } from "./handover-plan-form";

afterEach(() => vi.restoreAllMocks());

const mockRequest = { id: "r1", employeeId: "e-rina", status: "SUBMITTED" } as api.LeaveRequest;
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

describe("HandoverPlanForm", () => {
  it("excludes current actor from colleague options and submits successfully", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ status: "ok" });
    const onSubmitted = vi.fn();
    render(<HandoverPlanForm actorId="e-rina" request={mockRequest} employees={employees} onSubmitted={onSubmitted} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Handle pull requests");
    await user.click(screen.getByRole("button", { name: /simpan|submit|kirim/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", { handover_to: "e-dimas", notes: "Handle pull requests" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi, tetapi belum mendefinisikan secara spesifik apakah ada status permintaan baru (misalnya HANDOVER_PENDING atau FINALIZED) atau tetap menggunakan status APPROVED.
- BPMN menyatakan 'Cuti baru final setelah rencana ini diisi', namun BPMN tidak mendefinisikan perubahan status eksplisit (apakah ada status FINAL atau tetap APPROVED setelah kedua cabang parallel join selesai).
- BPMN menyatakan bahwa cuti baru final setelah rencana ini diisi, namun status domain atau gate validasi akhir apakah ada penambahan status baru (misal: READY_FOR_REVIEW atau PENDING_HANDOVER) tidak didefinisikan secara eksplisit di BPMN.
- BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi, namun belum dijelaskan apakah serah terima harus disetujui juga oleh rekan pengganti sebelum manajer melakukan persetujuan akhir atau dapat diserahkan paralel secara independen.
