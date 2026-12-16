# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk rencana serah terima dan status persetujuan

Menambahkan kolom handover_substitute_id dan handover_tasks ke tabel leave_requests, serta memperbarui batasan status untuk mendukung alur persetujuan baru sebelum cuti final.

- Migrasi 000003_handover_plan.up.sql berjalan sukses tanpa error.
- Tabel leave_requests memiliki kolom handover_substitute_id, handover_tasks, dan handover_submitted_at.
- Nilai status 'PENDING_HANDOVER' diperbolehkan oleh check constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '',
    ADD COLUMN handover_submitted_at TIMESTAMPTZ;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk rencana serah terima

Mengembalikan perubahan kolom handover dan constraint status leave_requests ke kondisi semula.

- Migrasi down berhasil dieksekusi dan mengembalikan skema leave_requests persis seperti 000001_leave_requests.up.sql.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_submitted_at,
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi scan untuk membaca data serah terima serta buat fungsi SaveHandover

Memperbarui konstanta selectRequest dan fungsi scan agar menyertakan handover_substitute_id, handover_tasks, dan handover_submitted_at. Menambahkan method SubmitHandover(ctx, requestID, substituteID, tasks, actorID, trace) untuk menyimpan serah terima dan mencatat audit leave_events.

- Kueri selectRequest dan fungsi scan berhasil membaca ketiga kolom serah terima tanpa error.
- Method SubmitHandover berhasil memperbarui data serah terima, mengubah status, dan menulis record baru ke leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_substitute_id, ''), r.handover_tasks, r.handover_submitted_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SubmitHandover(ctx context.Context, id string, substituteID, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_substitute_id = $2, handover_tasks = $3, handover_submitted_at = now(), status = 'APPROVED'
WHERE id = $1 AND status = 'PENDING_HANDOVER'`,
			id, substituteID, tasks)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · StatusPendingHandover

Tambahkan status PENDING_HANDOVER, trace LV-020, dan field handover pada domain LeaveRequest

Perbarui definisi domain leave_request dengan menambahkan konstanta status `StatusPendingHandover = "PENDING_HANDOVER"`, trace ID `TraceHandover = "LV-020"`, error domain `ErrSubstituteRequired`, `ErrTasksRequired`, dan `ErrInvalidSubstitute`. Tambahkan field serah terima pada struct `LeaveRequest` (HandoverSubstituteID, HandoverTasks, HandoverSubmittedAt) serta method validasi `SubmitHandover(actor Employee, substituteID, tasks string, now time.Time)` yang memastikan hanya pemohon cuti (karyawan bersangkutan) yang dapat mengisi serah terima, pengganti tidak boleh diri sendiri, tugas wajib diisi, dan status awal permintaan harus `PENDING_HANDOVER` sebelum beralih ke `APPROVED`.

- Konstanta `StatusPendingHandover` bernilai 'PENDING_HANDOVER' tersedia.
- Konstanta `TraceHandover` bernilai 'LV-020' tersedia.
- Struct `LeaveRequest` memiliki field HandoverSubstituteID, HandoverTasks, dan HandoverSubmittedAt.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusPendingHandover Status = "PENDING_HANDOVER"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

const TraceHandover = "LV-020"

var (
	ErrSubstituteRequired = errors.New("pengganti wajib dipilih")
	ErrTasksRequired      = errors.New("rincian pekerjaan serah terima wajib diisi")
	ErrInvalidSubstitute  = errors.New("pengganti tidak boleh diri sendiri")
)

type LeaveRequest struct {
	// ... existing fields ...
	HandoverSubstituteID string     `json:"handover_substitute_id,omitempty"`
	HandoverTasks        string     `json:"handover_tasks,omitempty"`
	HandoverSubmittedAt  *time.Time `json:"handover_submitted_at,omitempty"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Perbarui alur Review (Approve) menjadi PENDING_HANDOVER dan tambahkan method SubmitHandover pada Service

Ubah method `Review` pada `Service`: saat keputusan atasan adalah `DecisionApprove` (LV-002/LV-003), status permintaan cuti beralih ke `PENDING_HANDOVER` (bukan langsung `APPROVED`). Tambahkan struct `HandoverInput { SubstituteID string, Tasks string }` dan method `SubmitHandover(ctx context.Context, actorID string, requestID string, in HandoverInput) (domain.LeaveRequest, error)` yang memverifikasi bahwa actor adalah pemilik cuti, memvalidasi input serah terima melalui domain, lalu memanggil `s.Store.SubmitHandover` untuk menyimpan serah terima dan memperbarui status menjadi final `APPROVED` dengan trace `TraceHandover` (LV-020).

- Ketika atasan menyetujui permintaan cuti, status permintaan menjadi PENDING_HANDOVER.
- Karyawan lain atau pengguna yang bukan pemohon cuti tidak dapat mengisi serah terima (mengembalikan error forbidden).
- Pemanggilan SubmitHandover dengan data pengganti dan rincian pekerjaan yang valid berhasil mengubah status permintaan menjadi APPROVED.

```go
type HandoverInput struct {
	SubstituteID string `json:"substitute_id"`
	Tasks        string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusPendingHandover {
		return domain.LeaveRequest{}, domain.ErrInvalidStatus
	}
	if strings.TrimSpace(in.SubstituteID) == "" {
		return domain.LeaveRequest{}, domain.ErrSubstituteRequired
	}
	if in.SubstituteID == actorID {
		return domain.LeaveRequest{}, domain.ErrInvalidSubstitute
	}
	if strings.TrimSpace(in.Tasks) == "" {
		return domain.LeaveRequest{}, domain.ErrTasksRequired
	}
	err = s.Store.SubmitHandover(ctx, requestID, in.SubstituteID, strings.TrimSpace(in.Tasks), actorID, domain.TraceHandover)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Get(ctx, requestID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambahkan endpoint POST /leave-requests/{id}/handover dan daftarkan routing

Tambahkan method handler `submitHandover(w http.ResponseWriter, r *http.Request)` pada struct `Handler` dan daftarkan routing `POST /leave-requests/{id}/handover` di `Register(mux *http.ServeMux)`. Handler membaca ID permintaan dari path URL, mendecode payload JSON menggunakan `decode(w, r, &in)` ke dalam `application.HandoverInput`, memanggil `h.Service.SubmitHandover(r.Context(), actor(r), id, in)`, menangani error domain dengan memetakan ke status HTTP yang sesuai (400 untuk validasi, 403 untuk akses ditolak, 404/409 jika status tidak valid), serta merespons dengan JSON `{ "data": updatedRequest }` pada status 200 OK.

- Request POST /leave-requests/{id}/handover memproses payload substitute_id dan tasks.
- Mengembalikan HTTP 200 dan data LeaveRequest yang terbarui jika berhasil.
- Mengembalikan HTTP 400 Bad Request jika field substitute_id atau tasks kosong.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /leave-requests/{id}/handover", h.submitHandover)
}

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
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

Perbarui interface LeaveRequest dan tambahkan fungsi client submitHandoverPlan

Perbarui type `LeaveRequest` di `frontend/lib/api.ts` agar status mencakup `'PENDING_HANDOVER'` dan menambahkan properti opsional `handover_substitute_id?: string`, `handover_tasks?: string`, dan `handover_submitted_at?: string`. Buat antarmuka `HandoverPlanInput` `{ substitute_id: string; tasks: string }` dan fungsi client baru `submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest>` yang mengirim request `POST /leave-requests/${id}/handover`.

- Tipe LeaveStatus mencakup nilai 'PENDING_HANDOVER'.
- Fungsi submitHandoverPlan tersedia dan mengirim HTTP POST ke /leave-requests/:id/handover dengan header actor yang sesuai.

```ts
export type LeaveStatus = 'SUBMITTED' | 'PENDING_HANDOVER' | 'APPROVED' | 'REJECTED';

export interface HandoverPlanInput {
  substitute_id: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status PENDING_HANDOVER

Perbarui pemetaan STATUS_LABEL pada file status.ts agar menyertakan status 'PENDING_HANDOVER' dengan label bahasa Indonesia 'Menunggu Serah Terima' sesuai perubahan skema dan tipe LeaveStatus di frontend/lib/api.ts.

- STATUS_LABEL['PENDING_HANDOVER'] menghasilkan string 'Menunggu Serah Terima'
- Semua varian status dalam type LeaveStatus terdaftar secara lengkap tanpa error kompilasi TypeScript

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--pending_handover

Tambahkan kelas styling status serah terima dan formulir serah terima

Tambahkan aturan CSS untuk status badge .leave-status--pending_handover dan elemen styling komponen serah terima (.leave-handover-panel, .leave-handover-item, .leave-handover-actions) pada file leave.css.

- Status badge dengan kelas .leave-status--pending_handover menampilkan warna teks dan latar belakang yang kontras sesuai palet warna pending
- Layout kartu dan daftar form serah terima tersusun rapi mengikuti gaya kartu yang ada pada leave.css

```css
.leave-status--pending_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-handover-item {
  display: grid;
  gap: 12px;
  padding: 16px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-handover-item:last-child {
  border-bottom: 0;
}
```

## S10 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel serah terima tugas (LV-020)

Buat komponen LeaveHandoverPanel yang memfilter permintaan cuti milik actor yang berstatus PENDING_HANDOVER. Untuk setiap permintaan, sediakan form pemilihan karyawan pengganti (dari daftar karyawan yang tersedia, mengecualikan actor sendiri) dan textarea untuk rincian pekerjaan yang diserahkan. Saat dikirim, panggil fungsi submitHandoverPlan dari frontend/lib/api.ts dan picu callback onHandoverSubmitted.

- Panel serah terima hanya menampilkan pengajuan cuti berstatus 'PENDING_HANDOVER' milik actor yang sedang aktif
- Dropdown karyawan pengganti mengecualikan akun actor pemohon cuti
- Form menolak pengiriman jika substitute_id kosong atau textarea rincian pekerjaan kosong
- Setelah pemanggilan submitHandoverPlan berhasil, callback onHandoverSubmitted dipanggil dengan data pengajuan yang telah terbarukan (status APPROVED)

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverPanelProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onHandoverSubmitted: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, employees, requests, onHandoverSubmitted }: LeaveHandoverPanelProps) {
  const pending = requests.filter((r) => r.employeeId === actorId && r.status === "PENDING_HANDOVER");
  if (pending.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Rencana Serah Terima Tugas</h2>
      <div className="leave-review">
        {pending.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onHandoverSubmitted} />
        ))}
      </div>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (r: LeaveRequest) => void }) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const substitutes = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) { setError("Pengganti wajib dipilih."); return; }
    if (!tasks.trim()) { setError("Rincian pekerjaan serah terima wajib diisi."); return; }
    setSaving(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { substitute_id: substituteId, tasks: tasks.trim() });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima.");
    } finally { setSaving(false); }
  }

  return (
    <form className="leave-handover-item leave-form" onSubmit={submit}>
      <p><strong>{formatRange(request.startDate, request.endDate)}</strong> ({request.days} hari) - {request.reason}</p>
      <label>
        Karyawan Pengganti
        <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
          <option value="">-- Pilih Pengganti --</option>
          {substitutes.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea rows={3} required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={saving}>Simpan Serah Terima</button>
    </form>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke halaman workspace cuti

Impor dan tampilkan komponen LeaveHandoverPanel di dalam LeaveWorkspace di bawah form pengajuan cuti bagi karyawan. Berikan props actorId, employees, requests, dan handler onHandoverSubmitted yang menyegarkan kembali daftar permintaan cuti dengan memanggil reload() atau memperbarui state requests secara langsung.

- Komponen LeaveHandoverPanel ter-render di halaman LeaveWorkspace jika terdapat permintaan milik actor berstatus PENDING_HANDOVER
- Daftar pengajuan cuti otomatis dimuat ulang saat serah terima berhasil dikirim

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam komponen LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <LeaveHandoverPanel
      actorId={actorId}
      employees={employees}
      requests={requests}
      onHandoverSubmitted={reload}
    />
  </div>
  <div>
    {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
    <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
  </div>
</div>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · SubmitHandover

Tambahkan method SubmitHandover dan perbarui SaveDecision pada test double leavetest.Store

Perbarui mock Store pada paket leavetest agar mendukung interface pengujian untuk transisi status PENDING_HANDOVER dan eksekusi serah terima tugas (SubmitHandover). Implementasikan method `SubmitHandover(ctx context.Context, id, substituteID, tasks, actorID, trace string) error` yang memperbarui status permintaan dari `PENDING_HANDOVER` menjadi `APPROVED`, mengisi field `HandoverSubstituteID`, `HandoverTasks`, dan `HandoverSubmittedAt`, serta mencatat event ke dalam `s.Log`. Pastikan method mengembalikan `domain.ErrConflict` jika `FailWithConflict` bernilai true, atau `domain.ErrNotFound` jika ID tidak ditemukan.

- Method SubmitHandover tersedia pada struct Store di paket leavetest.
- SubmitHandover memperbarui status permintaan menjadi domain.StatusApproved dan mengisi field handover.
- SubmitHandover mencatat trace (LV-020) ke dalam s.Log.

```go
func (s *Store) SubmitHandover(_ context.Context, id, substituteID, tasks, _ string, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.Status = domain.StatusApproved
	r.HandoverSubstituteID = substituteID
	r.HandoverTasks = tasks
	now := time.Now()
	r.HandoverSubmittedAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverValidation

Tambahkan pengujian unit domain untuk validasi serah terima tugas (LV-020)

Tambahkan fungsi uji `TestSubmitHandoverValidation(t *testing.T)` pada `leave_request_test.go` untuk memverifikasi method serah terima domain LeaveRequest. Uji skenario: (1) penolakan jika status bukan PENDING_HANDOVER, (2) penolakan jika actor bukan pemohon cuti (ErrForbidden), (3) penolakan jika substitute kosong (ErrSubstituteRequired), (4) penolakan jika substitute adalah actor sendiri (ErrInvalidSubstitute), (5) penolakan jika tasks kosong (ErrTasksRequired), dan (6) keberhasilan pengisian serah terima yang mengubah status menjadi APPROVED dan mengisi HandoverSubstituteID serta HandoverTasks.

- TestSubmitHandoverValidation memverifikasi penolakan saat aktor bukan pemohon, pengganti kosong, pengganti diri sendiri, atau pekerjaan kosong.
- Pengujian memastikan bahwa serah terima yang valid menghasilkan status APPROVED pada entitas permintaan cuti.

```go
func TestSubmitHandoverValidation(t *testing.T) {
	req := domain.LeaveRequest{
		ID: "r1", EmployeeID: rina.ID, Status: domain.StatusPendingHandover,
	}
	cases := []struct {
		name       string
		actor      domain.Employee
		substitute string
		tasks      string
		want       error
	}{
		{"actor not owner", budi, "e-dimas", "Task 1", domain.ErrForbidden},
		{"blank substitute", rina, "  ", "Task 1", domain.ErrSubstituteRequired},
		{"substitute is self", rina, rina.ID, "Task 1", domain.ErrInvalidSubstitute},
		{"blank tasks", rina, "e-dimas", "   ", domain.ErrTasksRequired},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := req.SubmitHandover(c.actor, c.substitute, c.tasks, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewThenSubmitHandover

Perbarui pengujian Review agar berstatus PENDING_HANDOVER dan tambahkan pengujian SubmitHandover

Perbarui pengujian persetujuan di `service_test.go` agar keputusan approve dari atasan menghasilkan status `domain.StatusPendingHandover`. Tambahkan unit test baru `TestSubmitHandoverSuccess` dan `TestSubmitHandoverValidation` yang memanggil `service.SubmitHandover`: memastikan hanya pemilik cuti yang dapat mengisi serah terima, memvalidasi pengganti dan rincian pekerjaan, memastikan pemanggilan `store.SubmitHandover` dengan trace `TraceHandover` (LV-020), dan memeriksa status akhir menjadi `domain.StatusApproved`.

- Pengujian Review yang disetujui menghasilkan status PENDING_HANDOVER.
- Pengujian SubmitHandover berhasil memproses serah terima, mengembalikan status APPROVED, dan mencatat event trace LV-020.
- Pengujian SubmitHandover menolak jika pemanggil bukan karyawan pemilik cuti atau status belum PENDING_HANDOVER.

```go
func TestSubmitHandoverSuccess(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("review: %v", err)
	}

	hIn := HandoverInput{SubstituteID: "e-dimas", Tasks: "Handle sprint planning"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, hIn)
	if err != nil {
		t.Fatalf("submit handover: %v", err)
	}
	if updated.Status != domain.StatusApproved || updated.HandoverSubstituteID != "e-dimas" {
		t.Fatalf("unexpected status/substitute: %+v", updated)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want trace LV-020, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui TestSubmitThenApprove dan tambahkan pengujian POST /leave-requests/{id}/handover

Perbarui `TestSubmitThenApprove` pada `handler_test.go` karena endpoint `/approve` kini mengubah status permintaan menjadi `PENDING_HANDOVER`. Tambahkan pengujian pemanggilan endpoint baru `POST /api/v1/leave-requests/{id}/handover`: (1) sukses jika dipanggil oleh pemilik cuti dengan payload valid `{"substitute_id": "e-dimas", "tasks": "Dokumentasi projek"}` menghasilkan 200 OK dan status APPROVED, (2) gagal dengan 403 Forbidden jika dipanggil oleh karyawan lain, dan (3) gagal dengan 400 Bad Request jika field substitute_id atau tasks kosong.

- Endpoint approve mengembalikan status PENDING_HANDOVER.
- Endpoint POST /api/v1/leave-requests/{id}/handover berhasil dengan HTTP 200 dan mengembalikan status APPROVED.
- Event log pada store mencatat trace LV-020.

```go
func TestSubmitThenHandoverFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "PENDING_HANDOVER" {
		t.Fatalf("approve want PENDING_HANDOVER, got %d %v", code, body)
	}

	handoverBody := `{"substitute_id":"e-dimas","tasks":"Serah terima tiket"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover want APPROVED: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-020" {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestSubmitHandoverAndTrace

Perbarui dan tambahkan pengujian integrasi database untuk SubmitHandover pada store_test.go

Perbarui `TestCreateDecideAndTrace` pada `store_test.go` untuk menguji alur serah terima di database Postgres: setelah keputusan approve atasan (yang mengupdate ke PENDING_HANDOVER), panggil `store.SubmitHandover(ctx, created.ID, "e-dimas", "Serah terima tugas", "e-rina", "LV-020")`. Verifikasi data tersimpan (kolom `handover_substitute_id`, `handover_tasks`, `handover_submitted_at` tidak null) dan status berubah menjadi `APPROVED`. Pastikan query `leave_events` memuat 3 trace: `LV-001`, `LV-003`, dan `LV-020`.

- store.SubmitHandover berhasil memperbarui baris leave_requests dengan status APPROVED dan data substitusi.
- Audit trail leave_events menyimpan baris baru dengan trace LV-020.

```go
func TestSubmitHandoverStore(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")
	req, _ := domain.NewRequest(rina, now.AddDate(0, 0, 7), now.AddDate(0, 0, 9), "Acara", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now.Add(time.Hour))
	_ = store.SaveDecision(ctx, approved, domain.TraceApprove)

	err := store.SubmitHandover(ctx, created.ID, "e-dimas", "Dokumentasi pekerjaan", rina.ID, "LV-020")
	if err != nil {
		t.Fatalf("submit handover: %v", err)
	}
	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.Status != domain.StatusApproved || loaded.HandoverSubstituteID != "e-dimas" {
		t.Fatalf("unexpected loaded request: %+v, err: %v", loaded, err)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · submitHandoverPlan

Tambahkan unit test untuk pemanggilan API client submitHandoverPlan

Tambahkan test suite untuk fungsi client `submitHandoverPlan` di `frontend/lib/api.test.ts`. Uji bahwa request mengirim method POST ke `/api/v1/leave-requests/{id}/handover` dengan header `X-Actor-Id` yang sesuai dan body JSON `{ substitute_id, tasks }`, serta mengembalikan data permintaan cuti yang diperbarui. Pastikan juga menangani respon error dari server dan membungkusnya ke dalam instance `APIError`.

- submitHandoverPlan memanggil endpoint POST /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id dan body payload yang benar.
- Respon error dari server diolah menjadi instance APIError.

```ts
it("submits the handover plan as the actor", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", handover_substitute_id: "e-dimas" } });

  const updated = await submitHandoverPlan("e-rina", "r1", { substitute_id: "e-dimas", tasks: "Tiket selesai" });

  expect(updated).toEqual({ id: "r1", status: "APPROVED", handover_substitute_id: "e-dimas" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/handover");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body as string)).toEqual({ substitute_id: "e-dimas", tasks: "Tiket selesai" });
});
```

## S18 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx · LeaveHandoverPanel

Buat unit test komponen LeaveHandoverPanel

Buat file pengujian baru `frontend/features/leave/leave-handover-panel.test.tsx` untuk memvalidasi interaksi komponen `LeaveHandoverPanel`: (1) komponen hanya merender daftar permintaan milik actor yang berstatus `PENDING_HANDOVER`, (2) opsi karyawan pengganti tidak menampilkan nama actor sendiri, (3) menampilkan pesan error jika pengganti belum dipilih atau tugas kosong saat tombol submit diklik, (4) memanggil `api.submitHandoverPlan` dengan parameter yang benar saat form diisi lengkap dan memicu callback `onHandoverSubmitted`.

- Komponen tidak merender apa pun jika tidak ada permintaan berstatus PENDING_HANDOVER untuk actor.
- Dropdown karyawan pengganti tidak menyertakan actor.
- Form menolak submit dan menampilkan alert bila pengganti atau rincian pekerjaan belum diisi.
- submitHandoverPlan dipanggil dengan argumen yang benar dan onHandoverSubmitted dieksekusi saat pengiriman berhasil.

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
const pendingReq: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "PENDING_HANDOVER", createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover plan with chosen substitute and tasks", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...pendingReq, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" employees={employees} requests={[pendingReq]} onHandoverSubmitted={onSubmitted} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText(/Karyawan Pengganti/i), "e-dimas");
    await user.type(screen.getByLabelText(/Rincian Pekerjaan/i), "Handle operasional tim");
    await user.click(screen.getByRole("button", { name: /Kirim Rencana Serah Terima/i }));
    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { substitute_id: "e-dimas", tasks: "Handle operasional tim" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak menspesifikasikan apakah ada batasan karakter minimal/maksimal untuk isi pekerjaan rencana serah terima (handover_tasks) atau apakah atasan/pengganti harus menyetujuinya terlebih dahulu.
- BPMN tidak mendefinisikan batas waktu pengisian serah terima jika pemohon tidak kunjung mengisi rencana serah terima setelah atasan menyetujui.
- BPMN tidak merinci apakah pengganti cuti (substitute) harus berasal dari departemen/tim yang sama dengan pemohon.
- Apakah ada batas waktu (deadline atau timeout) bagi karyawan untuk mengisi rencana serah terima setelah cuti disetujui atasan sebelum permohonan dibatalkan otomatis?
- Apakah karyawan yang ditunjuk sebagai pengganti (substitute) perlu memberikan konfirmasi/persetujuan atas rencana serah terima tersebut dalam alur BPMN?
