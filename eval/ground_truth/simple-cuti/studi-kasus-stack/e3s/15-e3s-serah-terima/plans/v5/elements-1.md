# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk rencana serah terima pada leave_requests

Menambahkan kolom handover_to (id karyawan pengganti) dan handover_notes (pekerjaan yang diserahkan) ke tabel leave_requests beserta foreign key ke employees(id). Memperbarui CHECK constraint status jika diperlukan untuk mendukung status serah terima atau memastikan kolom dapat bernilai null sampai serah terima diisi.

- Migrasi 000003_handover_plan.up.sql berjalan tanpa error pada PostgreSQL.
- Kolom handover_to dan handover_notes tersimpan di tabel leave_requests.
- handover_to memiliki relasi foreign key ke tabel employees(id).

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk kolom rencana serah terima

Menghapus kolom handover_notes dan handover_to dari tabel leave_requests saat migrasi di-rollback.

- Migrasi down berhasil dieksekusi dan menghapus kolom handover_to serta handover_notes.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan scan helper untuk membaca data serah terima

Menambahkan kolom r.handover_to dan r.handover_notes ke dalam query selectRequest dan memperbarui fungsi scan agar memetakan kedua field tersebut ke model domain LeaveRequest.

- Fungsi scan membaca nilai handover_to dan handover_notes tanpa error.
- Pemanggilan selectRequest mengembalikan data serah terima yang sesuai dari PostgreSQL.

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

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.SaveHandoverPlan

Tambahkan method Store untuk memperbarui rencana serah terima

Menambahkan method SaveHandoverPlan(ctx context.Context, id string, actorID string, handoverTo string, notes string, trace string) error pada struct Store untuk memperbarui kolom handover_to dan handover_notes pada leave_requests serta mencatat event serah terima di tabel leave_events dalam satu transaksi.

- Pembaruan rencana serah terima hanya berhasil jika dilakukan oleh pemilik pengajuan cuti (employee_id).
- Record pada tabel leave_requests terisi handover_to dan handover_notes.
- Satu baris baru tersimpan di tabel leave_events dengan trace dan status HANDOVER_SUBMITTED.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id, actorID, handoverTo, notes, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		res, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_to = $2, handover_notes = $3
WHERE id = $1 AND employee_id = $4`,
			id, handoverTo, notes, actorID)
		if err != nil {
			return err
		}
		if res.RowsAffected() == 0 {
			return errors.New("leave request not found or unauthorized")
		}
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", map[string]string{
			"handover_to": handoverTo,
			"notes":       notes,
		})
	})
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta TraceHandover dan field HandoverTo serta HandoverNotes pada domain LeaveRequest

Perbarui model domain LeaveRequest dengan menambahkan field HandoverTo dan HandoverNotes sesuai dengan skema serah terima tugas (LV-020). Tambahkan konstanta TraceHandover = "LV-020" untuk pelacakan trace event ke leave_events.

- Struct domain.LeaveRequest memiliki field HandoverTo (string) dan HandoverNotes (string)
- Konstanta TraceHandover bernilai 'LV-020'

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

type LeaveRequest struct {
	ID            string
	EmployeeID    string
	EmployeeName  string
	StartDate     time.Time
	EndDate       time.Time
	Days          int
	Reason        string
	Status        Status
	ReviewerID    string
	ReviewNote    string
	CreatedAt     time.Time
	DecidedAt     *time.Time
	HandoverTo    string
	HandoverNotes string
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandoverPlan

Tambahkan use case SubmitHandoverPlan dan perbarui interface Store

Tambahkan method SaveHandoverPlan(ctx context.Context, id, actorID, handoverTo, notes, trace string) error pada interface Store di application/service.go. Buat struct HandoverInput { HandoverTo string `json:"handover_to"`; Notes string `json:"notes"` } dan method SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) error pada Service yang memvalidasi bahwa actor adalah karyawan pemohon, input handover_to dan notes tidak kosong, lalu memanggil s.Store.SaveHandoverPlan dengan domain.TraceHandover.

- Service memiliki method SubmitHandoverPlan yang memvalidasi field HandoverTo dan Notes
- Pemanggilan Store.SaveHandoverPlan menyertakan trace domain.TraceHandover ('LV-020')
- Interface Store dalam package application mendefinisikan method SaveHandoverPlan

```go
type HandoverInput struct {
	HandoverTo string `json:"handover_to"`
	Notes      string `json:"notes"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) error {
	in.HandoverTo = strings.TrimSpace(in.HandoverTo)
	in.Notes = strings.TrimSpace(in.Notes)
	if in.HandoverTo == "" || in.Notes == "" {
		return errors.New("handover_to and notes are required")
	}
	return s.Store.SaveHandoverPlan(ctx, requestID, actorID, in.HandoverTo, in.Notes, domain.TraceHandover)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambahkan route dan handler HTTP untuk pengisian rencana serah terima

Daftarkan route POST /leave-requests/{id}/handover pada Handler.Register. Tambahkan method submitHandover(w http.ResponseWriter, r *http.Request) yang membaca id dari r.PathValue("id"), mendecode body ke application.HandoverInput menggunakan decode(w, r, &in), memanggil h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in), dan merespons dengan status 200 OK atau 204 No Content.

- Endpoint POST /leave-requests/{id}/handover terdaftar pada multiplexer HTTP
- Payload yang tidak valid mengembalikan respons bad request
- Request yang berhasil mengembalikan HTTP 200 OK

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("POST /leave-requests/{id}/handover", h.submitHandover)
}

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "handover submitted"})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan client API frontend untuk rencana serah terima

Tambahkan interface HandoverInput { handover_to: string; notes: string } dan fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<{ message: string }> yang memanggil endpoint POST /leave-requests/${id}/handover. Perbarui interface LeaveRequest di TypeScript agar mencakup handover_to dan handover_notes.

- Fungsi submitHandoverPlan tersedia di frontend/lib/api.ts dan memanggil endpoint yang sesuai
- Type definition LeaveRequest memiliki field handover_to dan handover_notes

```tsx
export interface HandoverInput {
  handover_to: string;
  notes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S9 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel pengisian rencana serah terima untuk karyawan pemohon

Implementasikan komponen `LeaveHandoverPanel` yang menampilkan daftar pengajuan cuti milik pengguna yang sedang aktif (`r.employeeId === actorId`) yang belum memiliki rencana serah terima (`!r.handover_to` atau `!r.handover_notes`). Komponen menyediakan form untuk memilih rekan kerja pengganti (`handover_to`) dari daftar `employees` (kecuali diri sendiri) dan menuliskan pekerjaan yang diserahkan (`notes`). Saat disubmit, panggil fungsi `submitHandoverPlan` dari `@/lib/api` dan panggil callback `onSubmitted` untuk memicu pembaruan data di workspace.

- Komponen LeaveHandoverPanel hanya menampilkan pengajuan milik actorId yang belum memiliki serah terima.
- Menampilkan dropdown daftar rekan kerja pengganti dan textarea untuk rincian pekerjaan yang diserahkan.
- Memanggil `submitHandoverPlan(actorId, request.id, { handover_to, notes })` saat form dikirimkan dan memicu `onSubmitted` jika berhasil.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: () => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.employeeId === actorId && (!r.handover_to || !r.handover_notes));
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-panel-title">
      <h2 id="handover-panel-title">Rencana Serah Terima Tugas</h2>
      <ul className="leave-review">
        {pendingHandover.map((r) => (
          <HandoverItem key={r.id} request={r} actorId={actorId} employees={employees.filter(e => e.id !== actorId)} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam tampilan ruang kerja cuti

Impor komponen `LeaveHandoverPanel` ke dalam `frontend/features/leave/leave-workspace.tsx`. Tempatkan panel di kolom form atau workspace jika pengguna bertindak sebagai pemohon (`actor?.role === 'employee'`), dengan meneruskan `actorId`, `requests`, `employees`, dan `reload` sebagai callback `onSubmitted`.

- Panel serah terima tampil di kolom pengajuan saat pengguna memiliki pengajuan cuti yang membutuhkan rincian serah terima.
- Setelah serah terima dikirimkan, `reload()` dipanggil sehingga data di tabel daftar cuti terbarui.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam return LeaveWorkspace:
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
  <div>
    {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
    <LeaveList title={manager ? "Semua cuti tim" : "Riwayat cuti saya"} requests={requests} showEmployee={manager} />
  </div>
</div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom serah terima pekerjaan pada tabel daftar pengajuan cuti

Tambahkan kolom header `Serah Terima` pada tabel `leave-table`. Pada baris data `requests.map`, tampilkan informasi nama pengganti (`r.handover_to`) dan ringkasan pekerjaan yang diserahkan (`r.handover_notes`). Jika belum diisi, tampilkan penanda seperti tanda strip `—` atau status `Belum diisi`.

- Kolom Serah Terima tampil di tabel pengajuan cuti.
- Menampilkan pengganti dan catatan serah terima jika sudah terisi, atau 'Belum diisi' jika belum ada.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Serah Terima</th>
                    <th scope="col">Catatan</th>
                  </tr>
// ...
                    <td>
                      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                    </td>
                    <td className="leave-muted">
                      {r.handover_to ? `${r.handover_to}: ${r.handover_notes}` : "Belum diisi"}
                    </td>
                    <td className="leave-muted">{r.reviewNote || "—"}</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css · .leave-handover

Tambahkan aturan CSS styling untuk komponen serah terima

Tambahkan kelas styling pendukung untuk panel serah terima (seperti `.leave-handover__item`, `.leave-handover__fields`, dan margin pembatas antar kartu form) agar konsisten dengan gaya desain `.leave-card` dan `.leave-review`.

- Jarak antar kartu serah terima dan form pengajuan cuti rapi dan tidak tumpang tindih.
- Input select dan textarea serah terima memiliki padding dan layout yang selaras dengan form review.

```css
.leave-card + .leave-card {
  margin-top: 24px;
}

.leave-handover__fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-handover__item {
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.SaveHandoverPlan

Implementasikan SaveHandoverPlan pada test double Store leavetest

Tambahkan method SaveHandoverPlan(ctx context.Context, id, actorID, handoverTo, notes, trace string) error pada struct leavetest.Store agar memenuhi pembaruan interface Store pada package application. Method memperbarui field HandoverTo dan HandoverNotes pada request yang tersimpan jika ditemukan dan milik actorID, lalu menambahkan Event(RequestID, trace) ke Log slice. Jika FailWithConflict diset, kembalikan domain.ErrConflict, atau return domain.ErrNotFound jika request tidak ditemukan.

- leavetest.Store memenuhi interface application.Store yang membutuhkan SaveHandoverPlan
- Pemanggilan SaveHandoverPlan menyimpan handoverTo dan notes serta menambahkan trace event ke s.Log

```go
func (s *Store) SaveHandoverPlan(_ context.Context, id, actorID, handoverTo, notes, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok || r.EmployeeID != actorID {
		return domain.ErrNotFound
	}
	r.HandoverTo = handoverTo
	r.HandoverNotes = notes
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlan

Tambahkan unit test untuk SubmitHandoverPlan pada layer application

Tambahkan pengujian TestSubmitHandoverPlan pada backend/internal/leave/application/service_test.go. Uji skenario sukses di mana karyawan mengisi rencana serah terima dan memverifikasi log event tercatat dengan domain.TraceHandover ("LV-020"). Uji juga skenario validasi gagal ketika handover_to atau notes kosong.

- TestSubmitHandoverPlan lolos saat input lengkap dan domain.TraceHandover tercatat di store.Log
- Input dengan handover_to kosong atau notes kosong mengembalikan error

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	err = svc.SubmitHandoverPlan(context.Background(), "e-rina", req.ID, HandoverInput{
		HandoverTo: "e-dimas",
		Notes:      "Pekerjaan sprint 4 diserahkan ke Dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}

	err = svc.SubmitHandoverPlan(context.Background(), "e-rina", req.ID, HandoverInput{
		HandoverTo: "",
		Notes:      "Catatan tanpa pengganti",
	})
	if err == nil {
		t.Fatal("want error for empty HandoverTo, got nil")
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambahkan endpoint test untuk rute POST /leave-requests/{id}/handover

Tambahkan pengujian TestSubmitHandoverEndpoint pada backend/internal/leave/adapter/http/handler_test.go. Buat cuti baru terlebih dahulu, lalu panggil endpoint POST /leave-requests/{id}/handover dengan payload JSON {"handover_to":"e-dimas","notes":"Tugas harian"} dan periksa status 200 OK serta verifikasi bahwa event LV-020 tersimpan di log store.

- Request POST ke /api/v1/leave-requests/{id}/handover dengan payload valid menghasilkan HTTP 200
- Log event store mencatat trace ID LV-020 setelah endpoint dipanggil

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"handover_to":"e-dimas","notes":"Monitoring deployment"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestSaveHandoverPlanAndTrace

Tambahkan integrasi test untuk SaveHandoverPlan di Postgres Store

Tambahkan unit/integration test TestSaveHandoverPlanAndTrace pada backend/internal/leave/adapter/postgres/store_test.go yang memanggil store.SaveHandoverPlan, memeriksa pembaruan kolom handover_to dan handover_notes saat memuat kembali data via store.Request, serta memverifikasi bahwa record tersimpan di tabel leave_events dengan trace "LV-020".

- store.SaveHandoverPlan berhasil memperbarui kolom handover_to dan handover_notes di Postgres
- store.Request mengembalikan data dengan nilai HandoverTo dan HandoverNotes yang telah diisi

```go
func TestSaveHandoverPlanAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}

	err = store.SaveHandoverPlan(ctx, created.ID, "e-rina", "e-dimas", "Serah tugas sprint", domain.TraceHandover)
	if err != nil {
		t.Fatalf("save handover: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.HandoverTo != "e-dimas" || loaded.HandoverNotes != "Serah tugas sprint" {
		t.Fatalf("loaded handover mismatch: %v %+v", err, loaded)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat unit test komponen LeaveHandoverPanel

Buat file test frontend/features/leave/leave-handover-panel.test.tsx yang menguji perilaku komponen LeaveHandoverPanel: memverifikasi bahwa hanya cuti milik actorId yang belum memiliki handover yang ditampilkan, opsi karyawan pengganti mengecualikan actorId itu sendiri, dan saat form disubmit, submitHandoverPlan dari @/lib/api dipanggil dengan id request dan payload yang sesuai lalu memicu callback onSubmitted.

- Komponen LeaveHandoverPanel memanggil submitHandoverPlan dengan parameter actorId, request ID, dan data HandoverInput yang dipilih pengguna
- Callback onSubmitted dipanggil setelah pengiriman berhasil

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const req: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover plan with chosen substitute and notes", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ message: "ok" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[req]} employees={employees} onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Serah terima pekerjaan sprint");
    await user.click(screen.getByRole("button", { name: /simpan|kirim|serahkan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { handover_to: "e-dimas", notes: "Serah terima pekerjaan sprint" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyatakan bahwa cuti baru final setelah rencana ini diisi dan dieksekusi dalam gateway paralel, namun belum menspesifikasikan secara eksplisit apakah ada status baru (misal 'HANDOVER_PENDING' atau 'FINALIZED') atau apakah persetujuan manajer dan serah terima dapat dilakukan dalam urutan bebas sebelum status berubah menjadi 'APPROVED'.
- BPMN menyebutkan bahwa cuti baru final setelah serah terima diisi, tetapi status transisi final saat parallel join (misalnya status FINALISED vs APPROVED) belum ditentukan secara eksplisit dalam spesifikasi.
- BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi, namun belum ditentukan apakah status leave_request memerlukan status khusus (misal: 'PENDING_HANDOVER' atau 'FINALIZED') atau tetap mengandalkan evaluasi join paralel.
- Apakah karyawan pengganti (handover_to) harus memberikan konfirmasi penerimaan serah terima tugas di BPMN ataukah cukup hanya diinput sepihak oleh pemohon cuti?
