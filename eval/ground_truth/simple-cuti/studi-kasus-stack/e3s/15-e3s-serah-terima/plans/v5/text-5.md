# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk rencana serah terima dan status transisi cuti

Menambahkan kolom handover_delegate_id dan handover_notes pada tabel leave_requests, serta memperbarui constraint CHECK status agar mencakup status transisi 'AWAITING_HANDOVER' bila persetujuan memerlukan pengisian serah terima sebelum final disetujui (atau perbarui constraint status untuk mendukung 'AWAITING_HANDOVER' dan 'APPROVED'). Menambahkan foreign key dari handover_delegate_id ke employees(id).

- Migrasi 000003_handover_plan.up.sql dapat dieksekusi tanpa error.
- leave_requests menerima status 'AWAITING_HANDOVER'.
- Kolom handover_delegate_id merujuk pada tabel employees dan handover_notes bertipe TEXT.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk kolom rencana serah terima

Menghapus kolom handover_notes dan handover_delegate_id dari tabel leave_requests serta mengembalikan constraint CHECK status ke kondisi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

- Migrasi down dapat dijalankan tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_delegate_id,
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan fungsi scan untuk kolom rencana serah terima

Perbarui konstanta selectRequest dan fungsi scan() agar menyertakan kolom COALESCE(r.handover_delegate_id, '') dan r.handover_notes. Tambahkan metode SaveHandoverPlan(ctx, reqID, delegateID, notes, trace) yang memperbarui handover_delegate_id, handover_notes, dan mengubah status menjadi 'APPROVED' serta mencatat event audit serah terima ke leave_events dalam satu transaksi.

- selectRequest dan scan() membaca nilai handover_delegate_id dan handover_notes.
- SaveHandover memperbarui kolom handover dan status menjadi APPROVED dalam transaksi bersamaan dengan insert ke leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_delegate_id, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandover(ctx context.Context, id, delegateID, notes, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_delegate_id = $1, handover_notes = $2, status = 'APPROVED'
WHERE id = $3 AND status = 'AWAITING_HANDOVER'`, delegateID, notes, id)
		if err != nil {
			return err
		}
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah status AwaitingHandover, trace LV-020, dan validasi serah terima di domain

Menambahkan status StatusAwaitingHandover ("AWAITING_HANDOVER") dan TraceHandover ("LV-020"). Menambahkan field HandoverDelegateID dan HandoverNotes pada struct LeaveRequest. Menambahkan method atau fungsi validasi NewHandoverPlan(actor Employee, req LeaveRequest, delegateID, notes string) error yang memastikan pemanggil adalah pemilik permintaan (karyawan bersangkutan), status permintaan saat ini adalah StatusAwaitingHandover, delegateID tidak kosong dan tidak sama dengan id pemohon, serta notes tidak kosong.

- StatusAwaitingHandover terdefinisi dengan nilai 'AWAITING_HANDOVER'
- TraceHandover bernilai 'LV-020'
- LeaveRequest memiliki field HandoverDelegateID dan HandoverNotes

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-020"

type LeaveRequest struct {
	ID                 string
	EmployeeID         string
	EmployeeName       string
	StartDate          time.Time
	EndDate            time.Time
	Days               int
	Reason             string
	Status             Status
	ReviewerID         string
	ReviewNote         string
	HandoverDelegateID string
	HandoverNotes      string
	CreatedAt          time.Time
	DecidedAt          *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui alur Review untuk AWAITING_HANDOVER dan tambahkan usecase Handover

Menyesuaikan interface Store agar memuat SaveHandover(ctx context.Context, id, delegateID, notes, actorID, trace string) error. Memperbarui Review: ketika manajer memilih DecisionApprove, permintaan beralih ke status StatusAwaitingHandover (bukan langsung final APPROVED). Menambahkan metode Handover(ctx context.Context, actorID, id string, in HandoverInput) (domain.LeaveRequest, error) yang memvalidasi bahwa actor adalah pemilik cuti, statusnya adalah StatusAwaitingHandover, delegateID terisi dan valid, memanggil Store.SaveHandover, lalu mengembalikan data permintaan yang telah diperbarui.

- Metode Handover menolak pemohon yang bukan pemilik pengajuan dengan ErrForbidden
- Metode Handover menolak pengajuan yang statusnya bukan AWAITING_HANDOVER
- Data serah terima berhasil disimpan ke store dengan trace LV-020 dan status berubah menjadi APPROVED

```go
type HandoverInput struct {
	DelegateID string `json:"delegate_id"`
	Notes      string `json:"notes"`
}

func (s Service) Handover(ctx context.Context, actorID, id string, in HandoverInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusAwaitingHandover {
		return domain.LeaveRequest{}, domain.ErrInvalidState
	}
	if strings.TrimSpace(in.DelegateID) == "" || strings.TrimSpace(in.Notes) == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverRequired
	}
	if err := s.Store.SaveHandover(ctx, id, in.DelegateID, in.Notes, actorID, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.FindByID(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint POST /leave-requests/{id}/handover untuk LV-020

Mendaftarkan rute r.HandleFunc("POST /leave-requests/{id}/handover", h.handover) pada Register(mux). Mengimplementasikan handler handover(w http.ResponseWriter, r *http.Request) yang membaca parameter id dari URL (r.PathValue("id")), mendekode request body ke application.HandoverInput menggunakan decode(w, r, &in), memanggil h.Service.Handover(r.Context(), actor(r), id, in), menangani error dengan fail(w, r, err), dan merespons dengan HTTP 200 OK berserta payload data hasil pembaruan.

- Endpoint POST /leave-requests/{id}/handover terdaftar di multiplexer
- Request body yang tidak valid menghasilkan HTTP 400 Bad Request
- Eksekusi serah terima yang berhasil merespons dengan HTTP 200 dan data cuti terbaru

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.Handover(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Perbarui tipe LeaveRequest dan tambahkan fungsi API submitHandoverPlan

Menambahkan tipe status 'AWAITING_HANDOVER' serta field handover_delegate_id dan handover_notes pada interface LeaveRequest. Menambahkan fungsi submitHandoverPlan(actorId: string, id: string, delegateId: string, notes: string): Promise<LeaveRequest> yang melakukan request HTTP POST ke endpoint `/leave-requests/${id}/handover`.

- Tipe LeaveRequest mendukung status 'AWAITING_HANDOVER', 'handover_delegate_id', dan 'handover_notes'
- Fungsi submitHandoverPlan mengirimkan POST request ke URL `/leave-requests/${id}/handover` dengan body delegate_id dan notes

```typescript
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "AWAITING_HANDOVER" | "APPROVED" | "REJECTED";
  reviewer_id?: string;
  review_note?: string;
  handover_delegate_id?: string;
  handover_notes?: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  delegateId: string,
  notes: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId, notes }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status AWAITING_HANDOVER untuk antarmuka pengguna

Menambahkan entri status transisi `AWAITING_HANDOVER` pada map `STATUS_LABEL` dalam `status.ts` agar status tersebut dapat dirender dengan deskripsi bahasa Indonesia yang ramah pengguna ('Menunggu serah terima') pada tabel daftar cuti.

- Objek STATUS_LABEL memiliki kunci 'AWAITING_HANDOVER' bertipe LeaveStatus dengan nilai 'Menunggu serah terima'.
- Pemanggilan STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan teks tanpa error kompilasi TypeScript.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu persetujuan",
  AWAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--awaiting_handover

Tambahkan kelas gaya untuk badge status AWAITING_HANDOVER dan panel serah terima

Menambahkan kelas CSS `.leave-status--awaiting_handover` menggunakan token warna status peringatan/pending yang konsisten dengan tema serta menambahkan kelas styling untuk form serah terima `.leave-handover` jika diperlukan.

- Elemen dengan kelas 'leave-status leave-status--awaiting_handover' memiliki styling warna teks dan latar yang jelas dan sesuai variabel CSS.
- Komponen rencana serah terima memiliki kelas penataan grid dan kartu.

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
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

```

## S10 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen formulir LV-020 Isi Rencana Serah Terima

Membuat komponen formulir `LeaveHandoverPanel` untuk mengeksekusi user task LV-020 ('Isi rencana serah terima'). Menampilkan daftar pengajuan cuti milik actor (pemohon) yang berstatus `AWAITING_HANDOVER`. Untuk setiap permintaan, formulir menyediakan input pemilihan karyawan pengganti (`delegate_id`) dari daftar `employees` (mengecualikan actor sendiri) dan textarea untuk rincian pekerjaan yang diserahkan (`notes`). Saat disubmit, memanggil `submitHandoverPlan(actorId, request.id, delegateId, notes)` lalu meneruskan data yang diperbarui melalui callback `onSubmitted`.

- Komponen merender formulir untuk setiap permintaan berstatus AWAITING_HANDOVER milik karyawan yang sedang aktif (actorId).
- Formulir menolak submit jika karyawan pengganti belum dipilih atau catatan serah terima kosong.
- Memanggil submitHandoverPlan dengan id permintaan cuti, delegateId, dan notes saat formulir disubmit.
- Memanggil callback onSubmitted setelah pengiriman serah terima berhasil.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, employees, onSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employee_id === actorId);
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima (LV-020)</h2>
      <div className="leave-handover">
        {pendingHandover.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onSubmitted} />
        ))}
      </div>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (req: LeaveRequest) => void }) {
  const [delegateId, setDelegateId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const availableDelegates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!delegateId) { setError("Pilih karyawan pengganti."); return; }
    if (!notes.trim()) { setError("Isi pekerjaan yang diserahkan."); return; }
    setBusy(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, delegateId, notes);
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-handover__item leave-form" onSubmit={submit}>
      <p>Cuti tanggal: {request.start_date} s/d {request.end_date} ({request.days} hari)</p>
      <label>Karyawan Pengganti
        <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} required>
          <option value="">-- Pilih Rekan Pengganti --</option>
          {availableDelegates.map((d) => (<option key={d.id} value={d.id}>{d.name}</option>))}
        </select>
      </label>
      <label>Pekerjaan yang Diserahkan
        <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} required placeholder="Rincian tugas atau pekerjaan yang diserahkan..." />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Kirim Serah Terima"}</button>
    </form>
  );
}

```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam workspace /cuti

Mengimpor `LeaveHandoverPanel` ke dalam `frontend/features/leave/leave-workspace.tsx` dan merendernya di dalam grid workspace cuti bagi karyawan. Menambahkan callback handler saat rencana serah terima berhasil disimpan untuk memicu pembaruan state daftar permintaan cuti (`reload` atau `setRequests`).

- Komponen LeaveHandoverPanel muncul pada halaman cuti saat ada permintaan berstatus AWAITING_HANDOVER milik actorId.
- Setelah rencana serah terima disubmit, permintaan pada state workspace beralih status menjadi APPROVED dan panel serah terima untuk item tersebut hilang dari daftar antrean serah terima.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam komponen LeaveWorkspace:
const handleHandoverSubmitted = (updated: LeaveRequest) => {
  setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
};

// Di dalam return JSX, sebelum atau sesudah LeaveList:
<LeaveHandoverPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onSubmitted={handleHandoverSubmitted}
/>

```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom atau rincian delegasi serah terima di tabel riwayat cuti

Memperbarui `LeaveList` untuk menampilkan informasi delegasi dan catatan serah terima bila tersedia (`handover_notes` / delegasi), sesuai dengan catatan BPMN LV-007 bahwa daftar permintaan menampilkan status dan catatan terkait keputusan/proses pengajuan.

- Tabel daftar cuti menampilkan status dan catatan serah terima (handover_notes) jika telah diisi.
- Nilai status AWAITING_HANDOVER menampilkan badge status dengan teks yang sesuai dari STATUS_LABEL.

```tsx
// Di thead komponen LeaveList:
<th scope="col">Status</th>
<th scope="col">Catatan</th>
<th scope="col">Serah Terima</th>

// Di tbody komponen LeaveList:
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
</td>
<td className="leave-muted">{r.review_note || "—"}</td>
<td className="leave-muted">
  {r.handover_notes ? r.handover_notes : "—"}
</td>

```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveHandover

Tambahkan mock method SaveHandover pada test double Store

Perbarui mock Store pada package leavetest dengan menambahkan implementasi method SaveHandover(ctx context.Context, id, delegateID, notes, actorID, trace string) error untuk memenuhi kontrak interface Store pada package application. Implementasi harus memperbarui entri SaveHandover pada Saved[id] dengan status StatusApproved, mengisi HandoverDelegateID dan HandoverNotes, serta menambahkan entri Event{RequestID: id, Trace: trace} ke slice Log.

- leavetest.Store mengimplementasikan method SaveHandover sesuai signature interface Store di layer application
- Pemanggilan SaveHandover memperbarui status permintaan menjadi StatusApproved, menyimpan delegate_id dan notes, serta mencatat trace ke slice Log
- Pengujian unit yang menggunakan leavetest.Store dapat menguji skenario serah terima tanpa error kompilasi

```go
func (s *Store) SaveHandover(_ context.Context, id, delegateID, notes, _ string, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.Status = domain.StatusApproved
	r.HandoverDelegateID = delegateID
	r.HandoverNotes = notes
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewHandoverPlan

Tambahkan unit test untuk domain NewHandoverPlan

Menambahkan fungsi pengujian TestNewHandoverPlan pada backend/internal/leave/domain/leave_request_test.go untuk memverifikasi aturan domain LV-020: (1) pemohon hanya boleh mengisi serah terima untuk permintaannya sendiri (menolak aktor lain dengan ErrForbidden), (2) permintaan harus berstatus StatusAwaitingHandover (menolak status lain dengan ErrInvalidState), (3) delegateID tidak boleh kosong dan tidak boleh sama dengan ID pemohon, dan (4) notes serah terima tidak boleh kosong.

- TestNewHandoverPlan menolak aktor yang bukan pemilik pengajuan dengan ErrForbidden
- TestNewHandoverPlan menolak permintaan yang bukan StatusAwaitingHandover dengan ErrInvalidState
- TestNewHandoverPlan menolak delegateID kosong atau sama dengan aktor pemohon, serta notes kosong dengan ErrHandoverRequired
- TestNewHandoverPlan berhasil tanpa error jika input valid

```go
func TestNewHandoverPlan(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusAwaitingHandover}
	rina := domain.Employee{ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee}
	budi := domain.Employee{ID: "e-budi", Name: "Budi", Role: domain.RoleManager}

	if err := domain.NewHandoverPlan(budi, req, "e-dimas", "Task handover"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for other actor, got %v", err)
	}

	submittedReq := domain.LeaveRequest{ID: "r2", EmployeeID: "e-rina", Status: domain.StatusSubmitted}
	if err := domain.NewHandoverPlan(rina, submittedReq, "e-dimas", "Task"); !errors.Is(err, domain.ErrInvalidState) {
		t.Fatalf("want ErrInvalidState when not awaiting handover, got %v", err)
	}

	if err := domain.NewHandoverPlan(rina, req, "e-rina", "Task"); !errors.Is(err, domain.ErrHandoverRequired) {
		t.Fatalf("want ErrHandoverRequired when delegate is self, got %v", err)
	}

	if err := domain.NewHandoverPlan(rina, req, "e-dimas", "  "); !errors.Is(err, domain.ErrHandoverRequired) {
		t.Fatalf("want ErrHandoverRequired when notes blank, got %v", err)
	}

	if err := domain.NewHandoverPlan(rina, req, "e-dimas", "Dokumentasi sprint"); err != nil {
		t.Fatalf("unexpected error for valid handover: %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewThenHandover

Perbarui unit test alur persetujuan dan serah terima pada application service

Menyesuaikan pengujian persetujuan cuti agar memeriksa status transisi StatusAwaitingHandover setelah review disetujui (LV-003). Menambahkan pengujian TestHandoverSuccess dan TestHandoverRejectsInvalidActor yang memanggil service.Handover(ctx, actorID, id, in) untuk memastikan status berubah menjadi StatusApproved dan mencatat trace LV-020 (TraceHandover).

- Persetujuan atasan menghasilkan status StatusAwaitingHandover
- Pemanggilan Handover oleh pemohon berhasil memperbarui status menjadi StatusApproved
- Event serah terima mencatat trace LV-020 ke dalam Store.Log

```go
func TestReviewThenHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	req, err := svc.Submit(ctx, "e-rina", input)
	if err != nil { t.Fatalf("submit: %v", err) }

	reviewed, err := svc.Review(ctx, "e-budi", req.ID, ReviewInput{Decision: "setujui"})
	if err != nil || reviewed.Status != domain.StatusAwaitingHandover {
		t.Fatalf("want AWAITING_HANDOVER, got %v status=%s", err, reviewed.Status)
	}

	finalReq, err := svc.Handover(ctx, "e-rina", req.ID, HandoverInput{
		DelegateID: "e-dimas",
		Notes:      "Handover pekerjaan proyek X",
	})
	if err != nil || finalReq.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED after handover, got %v status=%s", err, finalReq.Status)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui Handler test untuk endpoint approve dan endpoint baru handover

Perbarui TestSubmitThenApprove agar endpoint POST /api/v1/leave-requests/{id}/approve menghasilkan status 'AWAITING_HANDOVER'. Tambahkan pengujian pemanggilan endpoint POST /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id pemohon ('e-rina') dan payload delegate_id serta notes, memverifikasi response status 200 OK dengan status 'APPROVED' dan event trace LV-020.

- Endpoint POST /api/v1/leave-requests/{id}/approve mengembalikan status AWAITING_HANDOVER
- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan status HTTP 200 OK dengan status data APPROVED
- Log event mencatat trace LV-001, LV-003, dan LV-020 secara berurutan

```go
func TestSubmitThenApproveAndHandover(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_HANDOVER" {
		t.Fatalf("approve: %d %v", code, body)
	}

	handoverBody := `{"delegate_id":"e-dimas","notes":"Tugas harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · submitHandoverPlan

Tambahkan unit test untuk API client submitHandoverPlan

Menambahkan test case pada frontend/lib/api.test.ts untuk fungsi submitHandoverPlan(actorId, id, delegateId, notes). Pengujian memverifikasi bahwa URL target adalah `/leave-requests/${id}/handover`, HTTP method adalah POST, header X-Actor-Id terpasang, serta body berformat JSON berisi delegate_id dan notes.

- Fungsi submitHandoverPlan memanggil endpoint POST /api/v1/leave-requests/{id}/handover
- Header X-Actor-Id terkirim dengan ID aktor yang sesuai
- Payload request body berisi delegate_id dan notes yang benar

```ts
it("submits handover plan to the handover endpoint with actor header", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", handover_delegate_id: "e-dimas" } });

  const res = await submitHandoverPlan("e-rina", "r1", "e-dimas", "Catatan serah terima");

  expect(res).toEqual({ id: "r1", status: "APPROVED", handover_delegate_id: "e-dimas" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/handover");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ delegate_id: "e-dimas", notes: "Catatan serah terima" });
});
```

## S18 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx · LeaveHandoverPanelTest

Buat unit test komponen LeaveHandoverPanel

Membuat file unit test baru frontend/features/leave/leave-handover-panel.test.tsx untuk memvalidasi komponen LeaveHandoverPanel: (1) hanya merender pengajuan dengan status 'AWAITING_HANDOVER' milik actorId terkait, (2) memvalidasi form serah terima (delegate_id dan notes wajib diisi), (3) memanggil api.submitHandoverPlan saat form disubmit, dan (4) memanggil callback onSubmitted setelah pengiriman berhasil.

- LeaveHandoverPanel tidak merender apapun jika tidak ada permintaan berstatus AWAITING_HANDOVER milik actorId
- Form serah terima menampilkan pilihan karyawan selain diri sendiri
- Submit memanggil api.submitHandoverPlan dengan parameter actorId, req.id, delegateId, dan notes yang sesuai
- Callback onSubmitted dipanggil dengan payload permintaan yang diperbarui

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

const reqAwaiting: api.LeaveRequest = {
  id: "r1",
  employee_id: "e-rina",
  employee_name: "Rina",
  start_date: "2026-11-17",
  end_date: "2026-11-19",
  days: 3,
  reason: "Acara",
  status: "AWAITING_HANDOVER",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("renders only actor's requests awaiting handover and submits valid plan", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...reqAwaiting, status: "APPROVED" });
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<LeaveHandoverPanel actorId="e-rina" requests={[reqAwaiting]} employees={employees} onSubmitted={onSubmitted} />);
    expect(screen.getByText(/Isi Rencana Serah Terima/i)).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Pekerjaan sprint 12 diserahkan");
    await user.click(screen.getByRole("button", { name: /Kirim Serah Terima|Simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "e-dimas", "Pekerjaan sprint 12 diserahkan");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN memodelkan parallel gateway (GW-LV-SERAH-SPLIT) antara 'Catat cuti disetujui' (sistem) dan 'Isi rencana serah terima' (karyawan), namun catatan menyatakan cuti baru final setelah rencana diisi. Perlu konfirmasi apakah status setelah peninjauan atasan langsung 'AWAITING_HANDOVER' dan baru menjadi 'APPROVED' setelah LV-020 selesai.
- BPMN tidak membatasi apakah pengganti (handover delegate) harus dari departemen yang sama atau memiliki peran tertentu di tabel employees.
- BPMN tidak mendefinisikan batas waktu (SLA/deadline) bagi karyawan untuk mengisi rencana serah terima setelah disetujui atasan, sehingga permohonan berisiko tertahan lama di status AWAITING_HANDOVER.
- BPMN tidak merinci kriteria karyawan pengganti (delegate): apakah rekan kerja pengganti harus satu departemen atau memiliki persetujuan khusus dari delegasi yang bersangkutan.
- Apakah karyawan pengganti (delegate) harus menyetujui serah terima tersebut sebelum cuti menjadi final, atau cukup pemohon yang mengisi formulir rencana serah terima? BPMN saat ini hanya mendefinisikan LV-020 (Isi rencana serah terima oleh karyawan pemohon).
- Apakah atasan memerlukan opsi penolakan kembali setelah serah terima diisi, ataukah serah terima otomatis membuat cuti berstatus disetujui (APPROVED) final seperti yang dimodelkan pada gateway join?
