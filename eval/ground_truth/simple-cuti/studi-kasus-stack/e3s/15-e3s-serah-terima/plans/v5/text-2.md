# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk mendukung status AWAITING_HANDOVER dan kolom serah terima

Perbarui constraint status pada tabel leave_requests agar mengizinkan status baru 'AWAITING_HANDOVER' (karena persetujuan atasan kini mengalirkan cuti untuk menunggu rencana serah terima dari pemohon sebelum final disetujui / APPROVED). Tambahkan kolom handover_substitute_id (TEXT REFERENCES employees(id)) dan handover_notes (TEXT NOT NULL DEFAULT '') pada leave_requests untuk menyimpan data serah terima dari user task LV-020 ('siapa yang menggantikan dan pekerjaan apa yang diserahkan').

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_substitute_id dan handover_notes ada di tabel leave_requests.
- Status 'AWAITING_HANDOVER' dapat disimpan ke dalam kolom status tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback migrasi untuk rencana serah terima

Mengembalikan perubahan skema dengan menghapus kolom handover_substitute_id dan handover_notes serta memulihkan CHECK constraint status tabel leave_requests ke nilai sebelumnya ('SUBMITTED', 'APPROVED', 'REJECTED').

- Migrasi 000003_handover_plan.down.sql berhasil mengeksekusi rollback dan mengembalikan definisi tabel seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN handover_notes,
    DROP COLUMN handover_substitute_id;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest, scan, dan fungsi update untuk rencana serah terima

Perbarui query selectRequest dan fungsi scan helper agar membaca kolom handover_substitute_id dan handover_notes. Tambahkan fungsi repository SubmitHandover(ctx, reqID, substituteID, notes, actorID, trace) untuk menyimpan data rencana serah terima dari pemohon cuti sekaligus memperbarui status menjadi 'APPROVED' serta mencatat event ke leave_events dalam satu transaksi.

- selectRequest menyertakan COALESCE(r.handover_substitute_id, '') dan r.handover_notes.
- Fungsi scan membaca field HandoverSubstituteID dan HandoverNotes ke struct domain.
- Semua query SELECT yang menggunakan scan tidak mengalami panic atau scanning mismatch.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_substitute_id, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverSubstituteID, &r.HandoverNotes)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · StatusAwaitingHandover

Tambahkan status, trace, field domain, dan metode serah terima

Perbarui domain leave_request: tambahkan status `StatusAwaitingHandover = "AWAITING_HANDOVER"`, konstanta trace `TraceHandover = "LV-020"`, error `ErrSubstituteRequired` dan `ErrSubstituteSelf`. Perbarui struct `LeaveRequest` dengan field `HandoverSubstituteID` dan `HandoverNotes`. Modifikasi metode review approval agar transisi status saat disetujui atasan menjadi `StatusAwaitingHandover` (bukan langsung `StatusApproved`), serta buat metode domain `SubmitHandover` yang memvalidasi bahwa hanya pemohon yang berhak mengisi serah terima, status harus `StatusAwaitingHandover`, pengganti tidak boleh kosong dan tidak boleh diri sendiri, lalu mengubah status menjadi `StatusApproved`.

- StatusAwaitingHandover terdefinisi dengan nilai 'AWAITING_HANDOVER'.
- TraceHandover bernilai 'LV-020'.
- SubmitHandover menolak jika actor bukan pemohon, status bukan AWAITING_HANDOVER, atau pengganti tidak valid.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-020"

var (
	ErrSubstituteRequired = errors.New("substitute is required")
	ErrSubstituteSelf     = errors.New("cannot substitute self")
)

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, notes string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrInvalidState
	}
	if strings.TrimSpace(substituteID) == "" {
		return LeaveRequest{}, ErrSubstituteRequired
	}
	if substituteID == actor.ID {
		return LeaveRequest{}, ErrSubstituteSelf
	}
	r.HandoverSubstituteID = substituteID
	r.HandoverNotes = strings.TrimSpace(notes)
	r.Status = StatusApproved
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Perbarui interface Store dan tambahkan usecase SubmitHandover pada Service

Perbarui interface `Store` dengan metode `SubmitHandover(ctx context.Context, reqID, substituteID, notes, actorID, trace string) (domain.LeaveRequest, error)`. Tambahkan DTO `HandoverInput { SubstituteID string `json:"substitute_id"`; Notes string `json:"notes"` }` dan method `SubmitHandover(ctx context.Context, actorID, reqID string, in HandoverInput) (domain.LeaveRequest, error)` pada `Service`. Method ini memvalidasi actor, memanggil domain logic serah terima, dan mendelegasikan penyimpanan ke store.

- Metode SubmitHandover berhasil memproses pengisian serah terima dan mengembalikan LeaveRequest berstatus APPROVED.
- Store interface mencakup SubmitHandover sesuai implementasi database layer.

```go
type HandoverInput struct {
	SubstituteID string `json:"substitute_id"`
	Notes        string `json:"notes"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, reqID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.SubstituteID, in.Notes)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.SubmitHandover(ctx, updated.ID, updated.HandoverSubstituteID, updated.HandoverNotes, actorID, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · handover

Tambahkan endpoint POST /leave-requests/{id}/handover pada HTTP handler

Daftarkan route `POST /leave-requests/{id}/handover` pada `Handler.Register` dan buat fungsi handler `handover(w http.ResponseWriter, r *http.Request)`. Handler mengekstrak ID cuti dari URL path, mendecode payload `application.HandoverInput`, memanggil `s.Service.SubmitHandover(r.Context(), actor(r), id, in)`, serta mengembalikan respons HTTP 200 OK dengan data cuti yang telah diperbarui atau menangani error via `fail`.

- Endpoint POST /leave-requests/{id}/handover merespons 200 dengan objek data cuti saat berhasil.
- Memvalidasi payload JSON dan mengembalikan 400 jika tidak valid.

```go
// In Register:
mux.HandleFunc("POST /leave-requests/{id}/handover", h.handover)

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

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan tipe HandoverPlanInput dan fungsi client submitHandoverPlan

Perbarui type `LeaveRequest` pada frontend client untuk memuat `handover_substitute_id?: string` dan `handover_notes?: string`. Buat interface `HandoverPlanInput { substitute_id: string; notes: string }` dan fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest>` yang memanggil endpoint `POST /leave-requests/${id}/handover`.

- Fungsi submitHandoverPlan mengirimkan POST ke endpoint /leave-requests/${id}/handover dengan payload JSON yang sesuai.
- Type definition LeaveRequest menyertakan status 'AWAITING_HANDOVER' dan field serah terima.

```typescript
export interface HandoverPlanInput {
  substitute_id: string;
  notes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  input: HandoverPlanInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status AWAITING_HANDOVER

Perbarui pemetaan STATUS_LABEL pada frontend/features/leave/status.ts untuk menyertakan status 'AWAITING_HANDOVER' dengan label bahasa Indonesia 'Menunggu serah terima' agar tampilan daftar cuti menampilkan status proses serah terima dengan benar.

- STATUS_LABEL memetakan key 'AWAITING_HANDOVER' ke teks 'Menunggu serah terima'
- TypeScript tidak menghasilkan type check error saat STATUS_LABEL diakses dengan LeaveStatus

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--awaiting_handover

Tambahkan styling untuk status badge serah terima dan form serah terima

Tambahkan selector kelas CSS .leave-status--awaiting_handover agar badge status serah terima menggunakan warna pending yang konsisten dengan desain sistem. Tambahkan juga style pendukung untuk form serah terima (.leave-handover, .leave-handover__item).

- Status badge dengan class .leave-status--awaiting_handover memiliki warna teks dan background yang sesuai variabel CSS pending
- Komponen form serah terima terisolasi dan tertata rapi dalam panel

```css
.leave-status--awaiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-handover {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: var(--space);
}

.leave-handover__item {
  display: grid;
  gap: 12px;
  padding-bottom: var(--space);
  border-bottom: 1px solid var(--color-line);
}
```

## S10 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel pengisian rencana serah terima

Buat komponen LeaveHandoverPanel yang memfilter cuti milik aktor saat ini (employeeId === actorId) yang berstatus 'AWAITING_HANDOVER'. Menampilkan form yang meminta pemilihan pengganti (substitute_id) dari daftar karyawan selain diri sendiri dan deskripsi pekerjaan yang diserahkan (notes). Ketika disubmit, memanggil `submitHandoverPlan` dari `lib/api.ts` dan memicu callback `onSubmitted`.

- Panel LeaveHandoverPanel tampil ketika ada permohonan milik aktor dengan status AWAITING_HANDOVER
- Karyawan sendiri tidak muncul dalam dropdown pilihan pengganti
- Form menolak submit jika pengganti belum dipilih
- Memanggil API submitHandoverPlan saat form disubmit dan mengupdate state via onSubmitted

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Isi rencana serah terima</h2>
      <ul className="leave-handover">
        {pendingHandover.map((r) => (
          <HandoverItem key={r.id} actorId={actorId} request={r} employees={employees} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (u: LeaveRequest) => void }) {
  const [substituteId, setSubstituteId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const eligible = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) {
      setError("Pilih karyawan pengganti.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await submitHandoverPlan(actorId, request.id, { substitute_id: substituteId, notes });
      onSubmitted(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <li className="leave-handover__item">
      <p>Cuti tanggal {request.startDate} s/d {request.endDate} telah disetujui atasan. Mohon lengkapi serah terima tugas.</p>
      <form onSubmit={submit} className="leave-form">
        <label>
          Karyawan Pengganti
          <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
            <option value="">-- Pilih Pengganti --</option>
            {eligible.map((emp) => (
              <option key={emp.id} value={emp.id}>{emp.name}</option>
            ))}
          </select>
        </label>
        <label>
          Pekerjaan yang Diserahkan
          <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Rincian tugas dan tanggung jawab yang dialihkan" />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <button type="submit" className="leave-button" disabled={submitting}>
          {submitting ? "Menyimpan..." : "Simpan Rencana Serah Terima"}
        </button>
      </form>
    </li>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam workspace cuti

Impor LeaveHandoverPanel pada `frontend/features/leave/leave-workspace.tsx`. Render LeaveHandoverPanel di dalam kontainer kolom workspace cuti dengan memberikan `actorId`, `requests`, `employees`, dan handler callback `reload` atau update permintaan cuti saat data serah terima berhasil disubmit.

- LeaveHandoverPanel dirender di halaman /cuti untuk pemohon cuti yang memiliki permohonan berstatus AWAITING_HANDOVER
- Setelah rencana serah terima diserahkan, reload dipanggil sehingga status cuti terupdate menjadi APPROVED dan tampil di LeaveList

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam JSX LeaveWorkspace (di samping atau di atas LeaveList):
<div className="leave-grid">
  <div className="leave-column">
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <LeaveHandoverPanel
      actorId={actorId}
      requests={requests}
      employees={employees}
      onSubmitted={reload}
    />
    {manager && (
      <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
    )}
  </div>
  <LeaveList
    title={manager ? "Semua permintaan" : "Permintaan saya"}
    requests={requests}
    showEmployee={manager}
  />
</div>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · SubmitHandover

Tambahkan method SubmitHandover pada test double Store

Implementasikan method SubmitHandover(ctx context.Context, reqID, substituteID, notes, actorID, trace string) (domain.LeaveRequest, error) pada `leavetest.Store`. Method ini mencari request berdasarkan reqID (mengembalikan domain.ErrNotFound bila tidak ditemukan), memvalidasi ketersediaan, memperbarui request di map `s.Saved` dengan `HandoverSubstituteID: substituteID`, `HandoverNotes: notes`, dan `Status: domain.StatusApproved`, mencatat `Event{reqID, trace}` ke `s.Log`, serta mengembalikan request yang sudah diperbarui.

- `leavetest.Store` mengimplementasikan seluruh method pada interface `application.Store`.
- `SubmitHandover` memperbarui status request menjadi `domain.StatusApproved` dan mencatat event trace serah terima ke `s.Log`.

```go
func (s *Store) SubmitHandover(_ context.Context, reqID, substituteID, notes, actorID, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.LeaveRequest{}, domain.ErrNotFound
	}
	r.HandoverSubstituteID = substituteID
	r.HandoverNotes = notes
	r.Status = domain.StatusApproved
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return r, nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandover

Tambah unit test domain untuk SubmitHandover

Tambahkan pengujian unit di `domain/leave_request_test.go` untuk memverifikasi logika metode domain `SubmitHandover`. Uji skenario: 1) Berhasil mengisi serah terima saat status AWAITING_HANDOVER oleh pemilik cuti, status berubah menjadi APPROVED, serta substitute ID dan notes tersimpan; 2) Gagal (ErrForbidden) jika aktor bukan pemilik pengajuan cuti; 3) Gagal (ErrInvalidState) jika status bukan AWAITING_HANDOVER; 4) Gagal (ErrSubstituteRequired) jika substitute ID kosong; 5) Gagal (ErrSubstituteSelf) jika substitute ID sama dengan ID pemohon.

- `go test ./backend/internal/leave/domain/...` lolos dan memvalidasi seluruh variasi error dan kondisi sukses `SubmitHandover`.

```go
func TestSubmitHandover(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusAwaitingHandover}
	updated, err := req.SubmitHandover(rina, "e-dimas", "Kerjakan modul X")
	if err != nil || updated.Status != StatusApproved || updated.HandoverSubstituteID != "e-dimas" {
		t.Fatalf("valid handover failed: %v %+v", err, updated)
	}

	if _, err := req.SubmitHandover(budi, "e-dimas", "x"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if _, err := (LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusSubmitted}).SubmitHandover(rina, "e-dimas", "x"); !errors.Is(err, ErrInvalidState) {
		t.Fatalf("want ErrInvalidState, got %v", err)
	}
	if _, err := req.SubmitHandover(rina, "", "x"); !errors.Is(err, ErrSubstituteRequired) {
		t.Fatalf("want ErrSubstituteRequired, got %v", err)
	}
	if _, err := req.SubmitHandover(rina, "e-rina", "x"); !errors.Is(err, ErrSubstituteSelf) {
		t.Fatalf("want ErrSubstituteSelf, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverService

Tambah unit test service untuk SubmitHandover

Tambahkan unit test `TestSubmitHandoverService` pada `backend/internal/leave/application/service_test.go` untuk menguji alur `Service.SubmitHandover`. Uji bahwa ketika pemohon mengisi rencana serah terima dengan input yang valid, service memanggil store, mengembalikan data cuti berstatus `APPROVED`, dan mencatat trace `LV-020` pada log store.

- `TestSubmitHandoverService` berhasil dijalankan dan memvalidasi `store.Log` memiliki trace `domain.TraceHandover` (LV-020).

```go
func TestSubmitHandoverService(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusAwaitingHandover}
	s := service(store)
	got, err := s.SubmitHandover(context.Background(), "e-rina", "r1", HandoverInput{SubstituteID: "e-dimas", Notes: "Tugas A"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.HandoverSubstituteID != "e-dimas" {
		t.Fatalf("unexpected result: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Sesuaikan TestSubmitThenApprove dan tambahkan TestSubmitHandoverHandler

Sesuaikan `TestSubmitThenApprove`: setelah atasan menyetujui (/approve), pastikan status yang dikembalikan kini adalah `AWAITING_HANDOVER` (bukan langsung `APPROVED`). Selanjutnya tambahkan test case baru `TestSubmitHandoverEndpoint` yang memanggil `POST /leave-requests/{id}/handover` dengan aktor `e-rina` dan payload `{"substitute_id":"e-dimas","notes":"Delegasi tugas"}`, memverifikasi HTTP 200 OK dengan status cuti `APPROVED`, serta mencatat event trace `LV-020` pada `store.Log`.

- `TestSubmitThenApprove` memverifikasi status `AWAITING_HANDOVER` pasca approve atasan.
- `TestSubmitHandoverEndpoint` memverifikasi endpoint `POST /leave-requests/{id}/handover` mengembalikan status 200 OK dengan status cuti `APPROVED`.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusAwaitingHandover}
	h := server(store)

	bodyJSON := `{"substitute_id":"e-dimas","notes":"Catatan serah terima"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/handover", "e-rina", bodyJSON)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · submitHandoverPlan

Tambah unit test untuk fungsi client submitHandoverPlan

Tambahkan unit test di `frontend/lib/api.test.ts` untuk fungsi `submitHandoverPlan`. Pastikan fungsi memanggil endpoint `POST /leave-requests/${id}/handover` dengan header `X-Actor-Id` yang tepat dan body JSON `{ substitute_id, notes }`, serta mengembalikan data leave request yang sudah diperbarui.

- Test `submitHandoverPlan` lolos di Vitest dan memvalidasi URL endpoint, HTTP method, header aktor, dan body JSON.

```typescript
describe("submitHandoverPlan", () => {
  it("sends handover payload and returns updated request", async () => {
    const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", handover_substitute_id: "e-dimas" } });
    const res = await submitHandoverPlan("e-rina", "r1", { substitute_id: "e-dimas", notes: "Pekerjaan X" });
    expect(res).toEqual({ id: "r1", status: "APPROVED", handover_substitute_id: "e-dimas" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/handover");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
    expect(JSON.parse(init.body as string)).toEqual({ substitute_id: "e-dimas", notes: "Pekerjaan X" });
  });
});
```

## S17 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat unit test untuk komponen LeaveHandoverPanel

Buat file pengujian baru `frontend/features/leave/leave-handover-panel.test.tsx` untuk menguji komponen `LeaveHandoverPanel`. Uji skenario: 1) Tidak merender apapun jika tidak ada request dengan status `AWAITING_HANDOVER` milik `actorId`; 2) Menampilkan form rencana serah terima untuk request berstatus `AWAITING_HANDOVER` milik pemohon; 3) Mencegah submit dan menampilkan alert error bila karyawan pengganti belum dipilih; 4) Memanggil `submitHandoverPlan` dengan parameter yang benar saat form diisi lengkap dan disubmit, lalu memicu callback `onSubmitted`.

- Seluruh test suite pada `leave-handover-panel.test.tsx` lolos saat dieksekusi via `vitest`.
- Validasi input pengganti dan pemanggilan API `submitHandoverPlan` terverifikasi dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];
const pending: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "AWAITING_HANDOVER", createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("renders nothing when no requests need handover", () => {
    const { container } = render(<LeaveHandoverPanel actorId="e-rina" requests={[]} employees={employees} onSubmitted={vi.fn()} />);
    expect(container.firstChild).toBeNull();
  });

  it("submits handover plan with substitute and notes", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...pending, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[pending]} employees={employees} onSubmitted={onSubmitted} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Handle support ticket");
    await user.click(screen.getByRole("button", { name: /kirim|simpan|serahkan/i }));
    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { substitute_id: "e-dimas", notes: "Handle support ticket" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak menjelaskan apakah pengganti (substitute) boleh ditolak atau perlu memberikan persetujuan/konfirmasi penerimaan tugas sebelum cuti final disetujui.
- Apakah atasan perlu menyetujui kembali rencana serah terima (handover plan) yang diajukan oleh pemohon cuti, atau cuti langsung otomatis final (APPROVED) begitu rencana serah terima diisi seperti yang diindikasikan pada NOTE-LV-020?
- Apakah atasan memerlukan opsi untuk meninjau atau merevisi kembali rencana serah terima yang telah diajukan pemohon, ataukah cuti otomatis final disetujui (APPROVED) begitu rencana serah terima diisi?
