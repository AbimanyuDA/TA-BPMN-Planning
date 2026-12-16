# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema tabel untuk rencana serah terima dan pembaruan kolom cuti

Menambahkan kolom handover_to (referensi ke employees) dan handover_notes pada tabel leave_requests atau membuat tabel khusus/kolom terkait serah terima sesuai instruksi tugas 'Isi rencana serah terima'. Kolom handover_to merujuk ke tabel employees dan handover_notes menyimpan teks rincian pekerjaan yang diserahkan.

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error
- Kolom handover_to, handover_notes, dan handover_submitted_at tersedia di tabel leave_requests
- Constraint foreign key handover_to merujuk ke employees(id)

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD COLUMN handover_submitted_at TIMESTAMPTZ;

```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback migrasi untuk kolom rencana serah terima

Menghapus kolom handover_to, handover_notes, dan handover_submitted_at dari tabel leave_requests saat rollback migrasi dijalankan.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi membalikkan skema ke kondisi migrasi 000002

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_submitted_at,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query dan scan pada Store postgres untuk menyertakan field rencana serah terima

Perbarui query selectRequest dan fungsi scan() untuk membaca kolom handover_to, handover_notes, dan handover_submitted_at. Tambahkan method SubmitHandover(ctx context.Context, reqID string, handoverTo string, notes string, submittedAt time.Time, trace string) error pada Store untuk memperbarui data serah terima dalam satu transaksi dan mencatat riwayat ke leave_events.

- Fungsi scan membaca nilai handover_to, handover_notes, dan handover_submitted_at dengan benar
- Method SubmitHandover berhasil menyimpan data serah terima dan membuat entri event di leave_events secara transaksional
- Return ErrNotFound jika ID cuti tidak ditemukan saat submit serah terima

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to, ''), r.handover_notes, r.handover_submitted_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SubmitHandover(ctx context.Context, id, actorID, handoverTo, notes string, now time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		ct, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_to = $2, handover_notes = $3, handover_submitted_at = $4
WHERE id = $1`, id, handoverTo, notes, now)
		if err != nil { return err }
		if ct.RowsAffected() == 0 { return domain.ErrNotFound }
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", map[string]string{"to": handoverTo, "notes": notes})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · TraceHandover

Tambahkan konstanta trace dan field domain untuk rencana serah terima

Perbarui struct LeaveRequest dan deklarasi konstanta trace domain untuk menyertakan elemen serah terima task LV-020 (TraceHandover = "LV-020"). Tambahkan field HandoverTo, HandoverNotes, dan HandoverSubmittedAt pada LeaveRequest serta error validation domain seperti ErrHandoverToRequired dan ErrHandoverNotesRequired bila field belum terisi.

- Konstanta TraceHandover bernilai 'LV-020' terdefinisi
- Struct LeaveRequest memiliki field HandoverTo, HandoverNotes, dan HandoverSubmittedAt
- Kode domain terkompilasi tanpa error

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
	HandoverTo          string
	HandoverNotes       string
	HandoverSubmittedAt *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Tambahkan service method SubmitHandover untuk mengisi rencana serah terima

Tambahkan struct SubmitHandoverInput yang berisi HandoverTo (string) dan Notes (string). Tambahkan method SubmitHandover(ctx context.Context, actorID string, requestID string, in SubmitHandoverInput) (domain.LeaveRequest, error) pada Service. Validasi bahwa actor adalah pemilik cuti (employee) atau berhak mengisi, parameter tidak kosong, lalu panggil Store.SubmitHandover(ctx, requestID, actor.ID, in.HandoverTo, in.Notes, s.Now(), domain.TraceHandover) dan kembalikan LeaveRequest yang diperbarui.

- Method SubmitHandover memvalidasi keberadaan actor, HandoverTo, dan Notes
- Method memanggil Store.SubmitHandover dengan trace LV-020 dan waktu s.Now()
- Mengembalikan data LeaveRequest terbaru hasil pembaruan serah terima

```go
type SubmitHandoverInput struct {
	HandoverTo string `json:"handover_to"`
	Notes      string `json:"notes"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, id string, in SubmitHandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.HandoverTo == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverToRequired
	}
	if in.Notes == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverNotesRequired
	}
	now := s.Now()
	if err := s.Store.SubmitHandover(ctx, id, actor.ID, in.HandoverTo, in.Notes, now, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Get(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambahkan endpoint HTTP POST /leave-requests/{id}/handover

Daftarkan route r.HandleFunc("POST /leave-requests/{id}/handover", h.submitHandover) pada Register(mux). Buat method submitHandover(w http.ResponseWriter, r *http.Request) yang membaca path parameter id, mem-parsing body ke application.SubmitHandoverInput via decode(w, r, &in), memanggil h.Service.SubmitHandover, dan merespons dengan HTTP 200 beserta JSON data cuti yang diperbarui.

- Route POST /leave-requests/{id}/handover terdaftar pada multiplexer
- Request body didekode ke application.SubmitHandoverInput
- Mengembalikan HTTP 200 dengan payload data permintaan cuti jika sukses

```go
// In Register:
// mux.HandleFunc("POST /leave-requests/{id}/handover", h.submitHandover)

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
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

Tambahkan fungsi client API submitHandoverPlan

Tambahkan tipe HandoverInput { handover_to: string; notes: string } dan fungsi client submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> yang mengirim request HTTP POST ke endpoint `/leave-requests/${id}/handover`.

- Fungsi submitHandoverPlan memanggil endpoint POST /leave-requests/${id}/handover
- Request mengirimkan payload JSON yang berisi handover_to dan notes
- Mengembalikan Promise<LeaveRequest>

```ts
export interface HandoverInput {
  handover_to: string;
  notes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel rencana serah terima untuk karyawan

Buat komponen LeaveHandoverPanel yang menampilkan daftar permintaan cuti milik aktor (karyawan) yang belum mengisi rencana serah terima (handover_to atau handoverSubmittedAt belum terisi). Sediakan form untuk memilih karyawan pengganti (handover_to) dari daftar employees dan input catatan rincian tugas yang diserahkan (notes). Panggil fungsi client API submitHandoverPlan saat disubmit, tangani error bila gagal, dan panggil callback onSubmitted setelah berhasil.

- Komponen merender daftar pengajuan cuti milik actor yang belum mengisi data handover_submitted_at.
- Menampilkan dropdown pemilihan karyawan pengganti dan textarea untuk rincian pekerjaan yang diserahkan.
- Mengirim payload { handover_to, notes } ke submitHandoverPlan dan memanggil onHandoverSubmitted saat berhasil.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onHandoverSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onHandoverSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.employeeId === actorId && !r.handoverSubmittedAt && r.status !== "REJECTED");
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-panel-title">
      <h2 id="handover-panel-title">Rencana Serah Terima (LV-020)</h2>
      <ul className="leave-review">
        {pendingHandover.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees.filter(e => e.id !== actorId)} onHandoverSubmitted={onHandoverSubmitted} />
        ))}
      </ul>
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam workspace cuti

Impor LeaveHandoverPanel dan pasang di tampilan LeaveWorkspace di kolom utama atau kolom form ketika user login sebagai karyawan. Kirimkan actorId, requests, employees, dan callback reload/update data cuti.

- LeaveHandoverPanel tampil ketika user berstatus employee dan terdapat pengajuan yang membutuhkan rencana serah terima.
- Setelah serah terima berhasil disubmit, daftar permintaan cuti direload secara otomatis.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam return komponen LeaveWorkspace:
<div className="leave-workspace-content">
  {!manager && (
    <LeaveHandoverPanel
      actorId={actorId}
      requests={requests}
      employees={employees}
      onHandoverSubmitted={reload}
    />
  )}
  <LeaveList title="Riwayat pengajuan cuti" requests={requests} showEmployee={manager} />
</div>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi serah terima pada tabel daftar cuti

Tambahkan kolom 'Serah Terima' pada tabel daftar cuti untuk memperlihatkan nama karyawan pengganti atau status rencana serah terima (misal: 'Belum diisi' bila belum ada, atau nama karyawan pengganti bila sudah diisi).

- Tabel leave list memiliki header 'Serah Terima'.
- Menampilkan status penyerahan tugas atau nama pihak yang diserahi pekerjaan untuk setiap baris permohonan cuti.

```tsx
<th scope="col">Serah Terima</th>
// dan di dalam tbody tr:
<td className="leave-muted">
  {r.handoverTo ? `Diserahkan ke ${r.handoverTo}` : "Belum diisi"}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk panel dan form serah terima

Tambahkan class CSS pendukung komponen serah terima seperti .leave-handover__item, .leave-handover__actions, dan badge penanda serah terima agar konsisten dengan gaya desain form dan review panel yang ada.

- Form rencana serah terima tertata dengan spacing dan border sesuai panduan token tema.
- Responsif terhadap lebar container leave-card.

```css
.leave-handover__item {
  display: grid;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--color-line);
}

.leave-handover__actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.SubmitHandover

Tambahkan method mock SubmitHandover pada leavetest.Store

Implementasikan method SubmitHandover(ctx context.Context, id, actorID, handoverTo, notes string, now time.Time, trace string) error pada struct leavetest.Store agar mock store memenuhi kontrak interface Store untuk pengujian usecase dan http handler. Method ini memperbarui request di map Saved dengan HandoverTo, HandoverNotes, dan HandoverSubmittedAt, serta menambahkan event trace LV-020 ke slice Log.

- leavetest.Store mengimplementasikan SubmitHandover dengan signature yang sesuai
- Pemanggilan SubmitHandover memperbarui field serah terima pada s.Saved dan menambahkan trace event ke s.Log

```go
func (s *Store) SubmitHandover(_ context.Context, id, actorID, handoverTo, notes string, now time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HandoverTo = handoverTo
	r.HandoverNotes = notes
	r.HandoverSubmittedAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{RequestID: id, Trace: trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandover

Tambahkan unit test untuk Service.SubmitHandover

Tambahkan test function TestSubmitHandoverValidationsAndTrace di backend/internal/leave/application/service_test.go untuk memverifikasi:
1. Error dikembalikan jika handover_to kosong (domain.ErrHandoverToRequired).
2. Error dikembalikan jika notes kosong (domain.ErrHandoverNotesRequired).
3. Pengisian berhasil menyimpan data serah terima dan mencatat trace event LV-020 (domain.TraceHandover) ke store log.

- TestSubmitHandoverValidationsAndTrace memverifikasi penolakan saat handover_to atau notes kosong
- TestSubmitHandoverValidationsAndTrace memverifikasi trace domain.TraceHandover tercatat di store log setelah pengisian serah terima berhasil

```go
func TestSubmitHandoverValidationsAndTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	req, _ := svc.Submit(ctx, "e-rina", input)

	_, err := svc.SubmitHandover(ctx, "e-rina", req.ID, SubmitHandoverInput{HandoverTo: "", Notes: "Docs"})
	if !errors.Is(err, domain.ErrHandoverToRequired) {
		t.Fatalf("want ErrHandoverToRequired, got %v", err)
	}
	_, err = svc.SubmitHandover(ctx, "e-rina", req.ID, SubmitHandoverInput{HandoverTo: "e-dimas", Notes: ""})
	if !errors.Is(err, domain.ErrHandoverNotesRequired) {
		t.Fatalf("want ErrHandoverNotesRequired, got %v", err)
	}

	updated, err := svc.SubmitHandover(ctx, "e-rina", req.ID, SubmitHandoverInput{HandoverTo: "e-dimas", Notes: "Pekerjaan sprint 4"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.HandoverTo != "e-dimas" || updated.HandoverNotes != "Pekerjaan sprint 4" {
		t.Fatalf("unexpected handover data: %+v", updated)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want trace %s, got %+v", domain.TraceHandover, store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambahkan pengujian HTTP handler POST /leave-requests/{id}/handover

Tambahkan unit test TestSubmitHandoverEndpoint di backend/internal/leave/adapter/http/handler_test.go untuk memanggil endpoint 'POST /api/v1/leave-requests/{id}/handover' dengan header actor. Uji skenario sukses (HTTP 200 dengan data handover tersimpan) dan skenario validasi gagal (HTTP 422 bila handover_to kosong).

- Request POST /api/v1/leave-requests/{id}/handover mengembalikan status HTTP 200 dan data serah terima
- Trace LV-020 tercatat di store log

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	bodyHandover := `{"handover_to":"e-dimas","notes":"Delegasi tugas tiket #123"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", bodyHandover)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["handover_to"] != "e-dimas" || data["handover_notes"] != "Delegasi tugas tiket #123" {
		t.Fatalf("unexpected handover response: %+v", data)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("unexpected trace events: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · submitHandoverPlan

Tambahkan unit test client API submitHandoverPlan

Tambahkan test case pada frontend/lib/api.test.ts untuk fungsi submitHandoverPlan. Uji bahwa request memanggil URL `/api/v1/leave-requests/${id}/handover` dengan method POST, header X-Actor-Id yang benar, dan payload JSON yang sesuai.

- submitHandoverPlan mengirimkan POST ke endpoint `/api/v1/leave-requests/${id}/handover`
- Header X-Actor-Id dan body JSON terkirim dengan benar

```typescript
it("submits handover plan to /leave-requests/{id}/handover", async () => {
  const fetchMock = reply(200, { data: { id: "r1", handover_to: "e-dimas", notes: "Pekerjaan sprint" } });
  const res = await submitHandoverPlan("e-rina", "r1", {
    handover_to: "e-dimas",
    notes: "Pekerjaan sprint",
  });

  expect(res).toEqual({ id: "r1", handover_to: "e-dimas", notes: "Pekerjaan sprint" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/handover");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ handover_to: "e-dimas", notes: "Pekerjaan sprint" });
});
```

## S16 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat test suite komponen LeaveHandoverPanel

Buat file pengujian baru frontend/features/leave/leave-handover-panel.test.tsx menggunakan React Testing Library dan Vitest. Uji skenario berikut:
1. Tidak merender apapun jika tidak ada permintaan cuti yang memerlukan serah terima (handoverSubmittedAt terisi atau status REJECTED).
2. Menampilkan formulir serah terima untuk cuti yang belum mengisi rencana serah terima.
3. Mengirimkan data pengganti dan catatan ketika form disubmit via submitHandoverPlan lalu memanggil callback onHandoverSubmitted.

- LeaveHandoverPanel lolos pengujian submit rencana serah terima
- Callback onHandoverSubmitted dipanggil setelah pengiriman berhasil

```typescript
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const reqBase: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover plan with chosen replacement and notes", async () => {
    const handoverSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...reqBase, handoverTo: "e-dimas", handoverNotes: "Handover notes" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[reqBase]} employees={employees} onHandoverSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Handover notes");
    await user.click(screen.getByRole("button", { name: /kirim|simpan|serahkan/i }));

    expect(handoverSpy).toHaveBeenCalledWith("e-rina", "r1", { handover_to: "e-dimas", notes: "Handover notes" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah cuti memiliki status khusus tambahan (misalnya PENDING_HANDOVER) atau tetap berstatus SUBMITTED/APPROVED saat menunggu serah terima diisi? Karena BPMN tidak mendefinisikan nama status baru secara eksplisit, perubahan status baru tidak ditambahkan ke CHECK constraint status.
- BPMN menyatakan 'Cuti baru final setelah rencana ini diisi', namun tidak merinci apakah status cuti berubah menjadi nilai baru (misalnya COMPLETED/FINAL) atau tetap APPROVED saat kedua gateway paralel bergabung. Perlu konfirmasi apakah status akhir memerlukan enum status baru pada BPMN.
- Apakah karyawan pengganti (handover_to) harus memberikan konfirmasi atau persetujuan serah terima di BPMN, atau cukup diisi satu arah oleh pemohon cuti?
- Apakah pengajuan cuti dapat disetujui oleh manajer sebelum rencana serah terima diisi, mengingat alur parallel gateway GW-LV-SERAH-SPLIT berjalan bersamaan?
- BPMN menyebut 'Cuti baru final setelah rencana ini diisi', namun BPMN tidak menspesifikasikan status spesifik apakah cuti menjadi APPROVED atau FINALIZED jika serah terima diisi sebelum atau sesudah persetujuan manajer di parallel gateway.
