# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk field serah terima dan status cuti baru

Menambahkan kolom handover_colleague_id dan handover_notes pada tabel leave_requests, memperbarui CHECK constraint status agar mencakup status baru ('AWAITING_HANDOVER' dan/atau transisi serah terima), serta memastikan foreign key handover_colleague_id merujuk ke tabel employees.

- Migrasi 000003_handover_plan.up.sql berjalan tanpa error pada PostgreSQL.
- Constraint check kolom status menerima nilai 'AWAITING_HANDOVER'.
- Kolom handover_colleague_id, handover_notes, dan handover_submitted_at tersedia di tabel leave_requests.

```sql
ALTER TABLE leave_requests
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED')),
  ADD COLUMN handover_colleague_id TEXT REFERENCES employees (id),
  ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
  ADD COLUMN handover_submitted_at TIMESTAMPTZ;

```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback migrasi untuk field serah terima dan status cuti baru

Menghapus kolom handover_colleague_id, handover_notes, dan handover_submitted_at, serta mengembalikan CHECK constraint status ke SUBMITTED, APPROVED, REJECTED.

- Migrasi down dapat dijalankan dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
  DROP COLUMN IF EXISTS handover_submitted_at,
  DROP COLUMN IF EXISTS handover_notes,
  DROP COLUMN IF EXISTS handover_colleague_id;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi pemindaian data serah terima di Postgres Store

Perbarui selectRequest dan helper scan untuk memuat kolom handover_colleague_id, handover_notes, dan handover_submitted_at. Tambahkan method SubmitHandover(ctx, id, colleagueID, notes, trace) untuk menyimpan serah terima dan mencatat audit event di leave_events dalam satu transaksi.

- Fungsi scan membaca 15 kolom sesuai selectRequest tanpa error scan mismatch.
- SubmitHandover memperbarui kolom handover dan status, serta membuat row baru di leave_events dalam 1 transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_colleague_id, ''), r.handover_notes, r.handover_submitted_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SubmitHandover(ctx context.Context, id, colleagueID, notes, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var req domain.LeaveRequest
		row := tx.QueryRow(ctx, selectRequest+` WHERE r.id = $1`, id)
		var err error
		req, err = scan(row)
		if err != nil { return err }
		req.Status = domain.StatusApproved
		_, err = tx.Exec(ctx, `
UPDATE leave_requests
SET handover_colleague_id = $2, handover_notes = $3, handover_submitted_at = NOW(), status = $4
WHERE id = $1`, id, colleagueID, notes, req.Status)
		if err != nil { return err }
		return event(ctx, tx, id, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · StatusAwaitingHandover

Perbarui domain leave_request dengan status baru, konstanta trace, dan field serah terima

Tambahkan StatusAwaitingHandover ('AWAITING_HANDOVER') dan TraceHandover ('LV-020') pada konstanta domain. Perbarui struct LeaveRequest dengan field HandoverColleagueID, HandoverNotes, dan HandoverSubmittedAt. Tambahkan error domain ErrHandoverRequired, ErrInvalidHandoverColleague, dan ErrHandoverNotesRequired bila validasi serah terima gagal.

- StatusAwaitingHandover bernilai 'AWAITING_HANDOVER'
- TraceHandover bernilai 'LV-020'
- LeaveRequest memuat HandoverColleagueID, HandoverNotes, dan HandoverSubmittedAt
- Error ErrInvalidHandoverColleague dan ErrHandoverNotesRequired terdefinisi

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrInvalidHandoverColleague = errors.New("pengganti serah terima tidak valid")
	ErrHandoverNotesRequired    = errors.New("catatan serah terima wajib diisi")
)

type LeaveRequest struct {
	ID                  string
	EmployeeID          string
	EmployeeName        string
	StartDate           time.Time
	EndDate             time.Time
	Days                int
	Reason              string
	Status              Status
	ReviewerID          string
	ReviewNote          string
	CreatedAt           time.Time
	DecidedAt           *time.Time
	HandoverColleagueID string
	HandoverNotes       string
	HandoverSubmittedAt *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Tambahkan method SubmitHandover dan sesuaikan Review pada application service

Definisikan input HandoverInput{ColleagueID string, Notes string}. Pada method Review, bila keputusan adalah DecisionApprove, ubah status permintaan cuti menjadi StatusAwaitingHandover (bukan langsung StatusApproved). Tambahkan method SubmitHandover(ctx, actorID, requestID, in HandoverInput) yang memeriksa hak akses pemohon cuti (hanya pemilik permintaan cuti yang berhak), memastikan status saat ini adalah StatusAwaitingHandover, memvalidasi ColleagueID tidak kosong dan tidak sama dengan actorID, serta memanggil s.Store.SubmitHandover.

- SubmitHandover menolak aktor yang bukan pemilik cuti dengan domain.ErrForbidden
- SubmitHandover menolak jika status bukan AWAITING_HANDOVER dengan domain.ErrInvalidStatus
- SubmitHandover menolak ColleagueID kosong atau sama dengan aktor dengan ErrInvalidHandoverColleague
- SubmitHandover menolak Notes kosong dengan ErrHandoverNotesRequired
- SubmitHandover memanggil Store.SubmitHandover dengan trace LV-020 dan mengembalikan permintaan cuti berstatus APPROVED

```go
type HandoverInput struct {
	ColleagueID string `json:"colleague_id"`
	Notes       string `json:"notes"`
}

// SubmitHandover implements LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID, id string, in HandoverInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusAwaitingHandover {
		return domain.LeaveRequest{}, domain.ErrInvalidStatus
	}
	in.ColleagueID = strings.TrimSpace(in.ColleagueID)
	in.Notes = strings.TrimSpace(in.Notes)
	if in.ColleagueID == "" || in.ColleagueID == actorID {
		return domain.LeaveRequest{}, domain.ErrInvalidHandoverColleague
	}
	if in.Notes == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverNotesRequired
	}
	if err := s.Store.SubmitHandover(ctx, id, in.ColleagueID, in.Notes, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.FindByID(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · handover

Tambahkan endpoint HTTP POST /leave-requests/{id}/handover pada adapter HTTP

Daftarkan rute POST /leave-requests/{id}/handover pada Handler.Register. Tambahkan method handover(w http.ResponseWriter, r *http.Request) untuk mem-parse ID dari path request, men-decode request body ke application.HandoverInput menggunakan helper decode, memanggil Service.SubmitHandover, dan merespons dengan JSON 200 OK berserta data cuti terbaru.

- Rute POST /leave-requests/{id}/handover terdaftar pada mux
- Body permintaan di-decode ke application.HandoverInput dengan validasi bad request
- Memanggil h.Service.SubmitHandover dengan actor header dan id path parameter
- Mengembalikan status HTTP 200 OK dan representasi LeaveRequest yang telah diperbarui saat sukses

```go
// Pada Register(mux *http.ServeMux):
// mux.HandleFunc("POST /leave-requests/{id}/handover", h.handover)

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

Tambahkan fungsi submitHandoverPlan dan perbarui tipe LeaveRequest di client API

Perbarui type LeaveRequest pada api.ts agar memuat field handover_colleague_id?: string, handover_notes?: string, dan handover_submitted_at?: string, serta status baru 'AWAITING_HANDOVER'. Tambahkan fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/handover.

- Tipe LeaveRequest mencakup field handover dan status AWAITING_HANDOVER
- HandoverPlanInput terdefinisi dengan colleague_id dan notes
- submitHandoverPlan mengirim request POST ke /leave-requests/{id}/handover dengan header actorId

```tsx
export interface HandoverPlanInput {
  colleague_id: string;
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

Tambahkan label status AWAITING_HANDOVER pada pemetaan status cuti

Perbarui pemetaan STATUS_LABEL pada frontend/features/leave/status.ts agar mencakup status baru 'AWAITING_HANDOVER' dengan teks 'Menunggu Serah Terima' (atau representasi serah terima sesuai alur LV-020).

- STATUS_LABEL['AWAITING_HANDOVER'] terdefinisi tanpa error kompilasi TypeScript
- STATUS_LABEL memetakan seluruh enum LeaveStatus termasuk SUBMITTED, AWAITING_HANDOVER, APPROVED, dan REJECTED

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--awaiting_handover

Tambahkan gaya visual untuk status cuti awaiting_handover dan panel serah terima

Tambahkan class CSS `.leave-status--awaiting_handover` pada frontend/features/leave/leave.css dengan warna tema peringatan/tunggu, serta class pendukung form rencana serah terima `.leave-handover` jika diperlukan.

- Badge dengan class .leave-status--awaiting_handover memiliki warna teks dan background yang sesuai variabel tema pending
- Layout panel serah terima tidak merusak susunan grid utama

```css
.leave-status--awaiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-handover {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover__item {
  display: grid;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

## S10 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen form pengisian rencana serah terima tugas (LV-020)

Buat komponen React `LeaveHandoverPanel` di frontend/features/leave/leave-handover-panel.tsx. Komponen ini menerima props `actorId: string`, `requests: LeaveRequest[]`, `employees: Employee[]`, dan `onHandoverSubmitted: (updated: LeaveRequest) => void`. Komponen menampilkan daftar pengajuan cuti milik pengguna aktif (`request.employeeId === actorId`) yang berstatus `AWAITING_HANDOVER`. Untuk setiap item, sediakan form pemilihan karyawan pengganti (`colleague_id`, difilter agar tidak dapat memilih diri sendiri) dan textarea rincian pekerjaan yang diserahkan (`notes`). Saat disubmit, panggil fungsi `submitHandoverPlan` dari `@/lib/api` dan panggil `onHandoverSubmitted` jika berhasil.

- LeaveHandoverPanel hanya menampilkan permintaan cuti milik actor aktif dengan status AWAITING_HANDOVER
- Karyawan aktif tidak dapat dipilih sebagai pengganti dirinya sendiri
- Validasi input mencegah pengiriman bila colleague_id belum dipilih atau notes kosong
- Memanggil API submitHandoverPlan dan menjalankan callback onHandoverSubmitted saat form berhasil dikirim

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onHandoverSubmitted: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onHandoverSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Rencana Serah Terima Tugas</h2>
      <div className="leave-handover">
        {pendingHandover.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onHandoverSubmitted} />
        ))}
      </div>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (r: LeaveRequest) => void }) {
  const [colleagueId, setColleagueId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const colleagues = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!colleagueId) return setError("Pilih karyawan pengganti.");
    if (!notes.trim()) return setError("Catatan serah terima wajib diisi.");
    setBusy(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { colleague_id: colleagueId, notes: notes.trim() });
      onSubmitted(updated);
    } catch (err: any) {
      setError(err?.message ?? "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-handover__item" onSubmit={submit}>
      <p><strong>Cuti:</strong> {request.days} hari ({request.startDate} - {request.endDate})</p>
      <label>Karyawan Pengganti
        <select value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} required>
          <option value="">-- Pilih Rekan --</option>
          {colleagues.map((c) => (<option key={c.id} value={c.id}>{c.name}</option>))}
        </select>
      </label>
      <label>Pekerjaan yang Diserahkan
        <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} required />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={busy}>Kirim Rencana Serah Terima</button>
    </form>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam alur kerja LeaveWorkspace

Impor `LeaveHandoverPanel` pada frontend/features/leave/leave-workspace.tsx. Pasang komponen `LeaveHandoverPanel` pada kolom workspace dan sertakan callback `onHandoverSubmitted` yang memicu pembaruan state `requests` atau memanggil `reload()`.

- Panel serah terima muncul pada halaman workspace saat terdapat cuti berstatus AWAITING_HANDOVER milik actorId saat ini
- Setelah serah terima dikirimkan, reload() dipanggil sehingga daftar cuti diperbarui

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam return LeaveWorkspace (di bagian kolom form / panel):
<div className="leave-grid__col">
  <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  <LeaveHandoverPanel
    actorId={actorId}
    requests={requests}
    employees={employees}
    onHandoverSubmitted={reload}
  />
</div>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung method SubmitHandover

Tambahkan implementasi method `SubmitHandover(ctx context.Context, id, colleagueID, notes, trace string) error` pada test double `leavetest.Store`. Method ini memperbarui field `HandoverColleagueID`, `HandoverNotes`, `HandoverSubmittedAt` (menggunakan waktu sekarang), serta mengubah `Status` dari permintaan menjadi `domain.StatusApproved`. Method ini juga menambahkan event ke dalam slice `s.Log` dengan trace `domain.TraceHandover` (LV-020). Kembalikan `domain.ErrNotFound` jika ID permintaan tidak ditemukan.

- Store.SubmitHandover memperbarui status cuti menjadi StatusApproved dan mengisi field handover pada mock request.
- Store.SubmitHandover mencatat entry event baru ke dalam Store.Log dengan Trace yang sesuai (TraceHandover).
- Mengembalikan ErrNotFound jika ID cuti tidak ada dalam s.Saved.

```go
func (s *Store) SubmitHandover(_ context.Context, id, colleagueID, notes, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	now := time.Now()
	r.HandoverColleagueID = colleagueID
	r.HandoverNotes = notes
	r.HandoverSubmittedAt = &now
	r.Status = domain.StatusApproved
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewAndSubmitHandover

Tambahkan unit test alur review atasan dan pengisian rencana serah terima di application service

Perbarui pengujian pada application service untuk memverifikasi alur baru: saat atasan menyetujui (DecisionApprove), status berubah menjadi StatusAwaitingHandover bukannya langsung StatusApproved. Tambahkan pengujian untuk method SubmitHandover: memastikan validasi pemohon (ErrForbidden jika bukan pemohon), status permintaan harus StatusAwaitingHandover (ErrInvalidStatus jika belum disetujui), ColleagueID tidak boleh kosong atau memilih diri sendiri (ErrInvalidHandoverColleague), catatan serah terima wajib diisi (ErrHandoverNotesRequired), dan jika berhasil status cuti menjadi StatusApproved dengan event trace LV-020.

- Service.Review menghasilkan status StatusAwaitingHandover ketika disetujui.
- Service.SubmitHandover menolak aktor yang bukan pemilik cuti dengan ErrForbidden.
- Service.SubmitHandover menolak input pengganti atau catatan kosong dengan error validasi domain yang tepat.
- Service.SubmitHandover berhasil memperbarui status menjadi StatusApproved dan mencatat log trace LV-020.

```go
func TestSubmitHandoverSuccessAndValidations(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	decided, err := svc.Review(context.Background(), "e-budi", req.ID, ReviewInput{Decision: domain.DecisionApprove})
	if err != nil || decided.Status != domain.StatusAwaitingHandover {
		t.Fatalf("review: want AWAITING_HANDOVER, got %v (%+v)", err, decided)
	}

	// Validasi bukan pemohon
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", req.ID, HandoverInput{ColleagueID: "e-dimas", Notes: "Tugas A"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Berhasil submit handover
	finalReq, err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, HandoverInput{ColleagueID: "e-dimas", Notes: "Dokumentasi sprint"})
	if err != nil || finalReq.Status != domain.StatusApproved {
		t.Fatalf("handover: want StatusApproved, got %v (%+v)", err, finalReq)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui TestSubmitThenApprove dan uji endpoint POST /leave-requests/{id}/handover

Sesuaikan `TestSubmitThenApprove` karena pemanggilan POST `/api/v1/leave-requests/{id}/approve` kini mengembalikan status `AWAITING_HANDOVER` (bukan langsung `APPROVED`). Tambahkan langkah pemanggilan HTTP POST `/api/v1/leave-requests/{id}/handover` oleh aktor pemohon cuti dengan payload `{"colleague_id":"e-dimas","notes":"Delegasi tiket operasional"}` untuk memverifikasi respons status HTTP 200 OK dengan field `status` bernilai `APPROVED` dan verifikasi bahwa log event mencatat trace `LV-020`.

- Panggilan endpoint POST /leave-requests/{id}/approve menghasilkan respons status AWAITING_HANDOVER.
- Panggilan endpoint POST /leave-requests/{id}/handover dengan payload valid menghasilkan kode status HTTP 200 dan status APPROVED.
- Trace audit LV-020 tercatat pada urutan event yang sesuai.

```go
func TestSubmitApproveAndHandover(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "AWAITING_HANDOVER" {
		t.Fatalf("approve: %d %v", code, body)
	}

	handoverBody := `{"colleague_id":"e-dimas","notes":"Tugas harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat unit test komponen LeaveHandoverPanel

Buat file pengujian `leave-handover-panel.test.tsx` untuk menguji fungsionalitas komponen `LeaveHandoverPanel`. Uji beberapa skenario penting: 1) Panel tidak merender daftar item jika tidak ada permintaan cuti berstatus `AWAITING_HANDOVER` milik aktor aktif. 2) Opsi pilihan rekan kerja pengganti tidak memuat diri sendiri. 3) Validasi form menampilkan pesan error ketika rekan kerja atau catatan belum dipilih/diisi. 4) Saat data valid diisi dan tombol kirim ditekan, `api.submitHandoverPlan` dipanggil dengan parameter yang tepat dan memicu callback `onHandoverSubmitted`.

- Test memastikan komponen tidak merender kartu pengajuan jika user bukan pemilik cuti berstatus AWAITING_HANDOVER.
- Test memverifikasi pemanggilan fungsi submitHandoverPlan dengan actorId, requestId, dan input yang sesuai.
- Test memverifikasi onHandoverSubmitted dipanggil setelah serah terima berhasil dikirim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const pendingRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti tahunan",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("renders nothing when there is no pending handover for the actor", () => {
    const { container } = render(
      <LeaveHandoverPanel actorId="e-dimas" requests={[pendingRequest]} employees={employees} onHandoverSubmitted={vi.fn()} />
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("submits handover plan with selected colleague and notes", async () => {
    const spy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...pendingRequest, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[pendingRequest]} employees={employees} onHandoverSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Handle support tickets");
    await user.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { colleague_id: "e-dimas", notes: "Handle support tickets" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pegawai pengganti (handover colleague) harus memberikan konfirmasi/persetujuan atas tugas yang diserahkan sebelum status final disetujui, atau cukup dicatat oleh pemohon cuti?
- Apakah atasan dapat menolak kembali cuti yang sedang menunggu penyerahan tugas (AWAITING_HANDOVER), atau persetujuan atasan bersifat permanen?
- Apakah rekan kerja (colleague_id) yang dipilih sebagai pengganti dalam serah terima harus berada di departemen/tim yang sama atau aktif saat periode cuti berlangsung? Aturan validasi tambahan belum dispesifikasikan di BPMN.
- Apakah penolakan serah terima oleh atasan dimungkinkan, atau peninjauan atasan (LV-002) hanya terjadi sekali sebelum serah terima dilakukan? Catatan BPMN hanya mengindikasikan bahwa cuti baru final (APPROVED) setelah rencana serah terima diisi.
- Apakah karyawan pengganti (colleague) perlu mengonfirmasi penerimaan tugas serah terima, atau pengisian oleh pemohon cuti sudah cukup untuk memfinalisasi persetujuan cuti sesuai diagram BPMN saat ini?
- Apakah atasan dapat menolak atau membatalkan persetujuan jika rencana serah terima yang diisi oleh karyawan pengganti tidak sesuai, karena BPMN saat ini langsung menggabungkan join gateway ke penyelesaian tanpa langkah review serah terima tambahan.
