# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi untuk mendukung kolom serah terima dan status persetujuan menunggu serah terima

Tambahkan migrasi baru `000003_handover_plan.up.sql` untuk memperbarui tabel `leave_requests`. Ubah constraint CHECK pada kolom `status` agar mendukung status tambahan yang sesuai dengan alur baru di BPMN (misalnya `AWAITING_HANDOVER` saat manajer menyetujui namun rencana serah terima belum diisi, sebelum menjadi `APPROVED`). Tambahkan kolom `handover_to TEXT REFERENCES employees (id)` dan `handover_notes TEXT NOT NULL DEFAULT ''`. Tambahkan constraint CHECK agar ketika status `APPROVED`, kolom `handover_to` tidak boleh null dan `handover_notes` tidak boleh kosong.

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_to dan handover_notes ada di tabel leave_requests.
- Status 'AWAITING_HANDOVER' dapat disimpan di tabel leave_requests.
- Baris dengan status 'APPROVED' menolak penyimpanan jika handover_to null atau handover_notes kosong.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_handover_check
        CHECK (status <> 'APPROVED' OR (handover_to IS NOT NULL AND handover_notes <> ''));
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback skema migrasi rencana serah terima

Tambahkan file `000003_handover_plan.down.sql` untuk mengembalikan skema database seperti semula sebelum penambahan kolom serah terima dan status baru.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi setelah up migration dan mengembalikan skema ke status 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_handover_check,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SELECT dan fungsi scan untuk membaca kolom serah terima

Perbarui query konstan `selectRequest` dan fungsi `scan` di `store.go` agar membaca `COALESCE(r.handover_to, '')` dan `r.handover_notes` ke dalam field domain `LeaveRequest`. Tambahkan juga fungsi `SubmitHandoverPlan(ctx context.Context, id string, handoverTo string, handoverNotes string, trace string) error` untuk menyimpan serah terima dan mengubah status menjadi `APPROVED` serta merekam `leave_events`.

- Query selectRequest mengambil field handover_to dan handover_notes.
- Fungsi scan berhasil memetakan handover_to dan handover_notes ke objek domain.LeaveRequest tanpa error.
- Audit event leave_events mencatat perubahan status saat serah terima diisi.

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

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · domain

Perbarui status, trace constant, struct LeaveRequest, dan logika handover di domain

Tambahkan StatusAwaitingHandover = "AWAITING_HANDOVER" dan TraceHandover = "LV-020". Perbarui struct LeaveRequest dengan field HandoverTo dan HandoverNotes. Tambahkan error domain ErrHandoverRequired, ErrCannotHandoverToSelf, dan method Handover(employee Employee, handoverTo string, handoverNotes string, now time.Time) error pada LeaveRequest yang memastikan status saat ini adalah AWAITING_HANDOVER, actor adalah pemilik pengajuan (RoleEmployee), handoverTo terisi dan bukan pemohon itu sendiri, handoverNotes tidak kosong, lalu mengubah status menjadi StatusApproved.

- StatusAwaitingHandover dan TraceHandover tersedia sebagai konstanta domain.
- LeaveRequest memiliki field HandoverTo dan HandoverNotes.
- Method pengisian serah terima memvalidasi status AWAITING_HANDOVER dan kelengkapan data.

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
	ErrHandoverRequired   = errors.New("handover plan is required")
	ErrCannotHandoverSelf = errors.New("cannot handover to oneself")
)

type LeaveRequest struct {
	// ... existing fields ...
	HandoverTo    string    `json:"handover_to"`
	HandoverNotes string    `json:"handover_notes"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Ubah alur Approve menjadi AWAITING_HANDOVER dan tambahkan method SubmitHandoverPlan

Perbarui method review pada Service saat disetujui (domain.DecisionApprove): status diubah menjadi StatusAwaitingHandover (bukan langsung StatusApproved). Tambahkan method SubmitHandoverPlan(ctx context.Context, actorID string, id string, in HandoverInput) (domain.LeaveRequest, error) yang memastikan aktor adalah pemilik pengajuan, memvalidasi target pengganti dan catatan serah terima, lalu memanggil Store.SubmitHandoverPlan dengan TraceHandover ("LV-020").

- Persetujuan awal mengubah status pengajuan menjadi AWAITING_HANDOVER.
- Pemohon dapat mengisi serah terima melalui SubmitHandoverPlan jika statusnya AWAITING_HANDOVER.
- SubmitHandoverPlan menolak jika pengguna bukan pemohon cuti atau jika field serah terima kosong.

```go
type HandoverInput struct {
	HandoverTo    string `json:"handover_to"`
	HandoverNotes string `json:"handover_notes"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID string, id string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if in.HandoverTo == "" || strings.TrimSpace(in.HandoverNotes) == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverRequired
	}
	if in.HandoverTo == actor.ID {
		return domain.LeaveRequest{}, domain.ErrCannotHandoverSelf
	}
	err = s.Store.SubmitHandoverPlan(ctx, id, in.HandoverTo, strings.TrimSpace(in.HandoverNotes), domain.TraceHandover)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Get(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route endpoint serah terima POST /leave-requests/{id}/handover

Tambahkan route 'POST /leave-requests/{id}/handover' di Register(). Implementasikan method handler.handover(w http.ResponseWriter, r *http.Request) yang mem-parse parameter path id, men-decode application.HandoverInput, memanggil Service.SubmitHandoverPlan, dan mengembalikan HTTP 200 OK dengan payload data permintaan cuti yang diperbarui.

- Route POST /leave-requests/{id}/handover terdaftar dan menangani request handover.
- Mengembalikan data terbaru dengan status APPROVED saat sukses atau HTTP error yang sesuai jika validasi gagal.

```go
mux.HandleFunc("POST /leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan dan perbarui tipe LeaveRequest

Perbarui type LeaveRequest di frontend/lib/api.ts agar memiliki field handover_to: string dan handover_notes: string, serta status 'AWAITING_HANDOVER'. Tambahkan tipe HandoverInput dan fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/handover.

- Tipe LeaveRequest mencakup field serah terima baru dan status AWAITING_HANDOVER.
- Fungsi submitHandoverPlan dapat dipanggil untuk mengirimkan rencana serah terima.

```ts
export interface HandoverInput {
  handover_to: string;
  handover_notes: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  input: HandoverInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-status--awaiting_handover

Tambahkan gaya styling untuk status awaiting handover dan form serah terima

Tambahkan class badge status `.leave-status--awaiting_handover` menggunakan nuansa warna pending/peringatan agar seragam dengan badge lainnya. Tambahkan class style untuk daftar/form serah terima `.leave-handover` jika diperlukan untuk form input rencana serah terima.

- Status 'AWAITING_HANDOVER' dirender dengan badge bergaya warna pending (oranye/kuning hangat).
- Tampilan form serah terima tertata rapi sesuai standar token warna dan layout leave.css.

```css
.leave-status--awaiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-handover-card {
  margin-top: 16px;
}
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Daftarkan label status untuk AWAITING_HANDOVER

Perbarui map konstanta STATUS_LABEL dengan menambahkan key 'AWAITING_HANDOVER' dengan nilai 'Menunggu Serah Terima'.

- STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan string 'Menunggu Serah Terima'.
- Semua status dari tipe LeaveStatus terpetakan tanpa error TypeScript.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S10 [ui] CREATE frontend/features/leave/leave-handover-form.tsx · LeaveHandoverPanel

Buat komponen formulir rencana serah terima cuti (LV-020)

Buat komponen `LeaveHandoverPanel` yang menerima props `actorId: string`, `requests: LeaveRequest[]`, `employees: Employee[]`, dan `onHandoverSubmitted: (req: LeaveRequest) => void`. Filter permintaan cuti milik pemohon (`r.employeeId === actorId`) yang berstatus `AWAITING_HANDOVER`. Sediakan form input pemilihan rekan pengganti (`handover_to`) dari daftar `employees` (kecuali diri pemohon) dan textarea catatan pekerjaan yang diserahkan (`handover_notes`). Saat dikirim, panggil `submitHandoverPlan(actorId, request.id, { handover_to, handover_notes })` dan teruskan hasil perbaruan.

- Panel serah terima hanya tampil untuk pemohon (employee) yang memiliki permintaan dengan status AWAITING_HANDOVER.
- Pemohon tidak dapat memilih dirinya sendiri sebagai pihak pengganti.
- Input rekan pengganti dan rincian pekerjaan wajib diisi sebelum pengiriman.
- Setelah berhasil dikirim, data permintaan cuti diperbarui menjadi APPROVED dan tampilan direfresh.

```tsx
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
    <section className="leave-card leave-handover-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima</h2>
      {pendingHandover.map((req) => (
        <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onHandoverSubmitted} />
      ))}
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (r: LeaveRequest) => void }) {
  const [targetId, setTargetId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const peers = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!targetId || !notes.trim()) {
      setError("Pengganti dan catatan serah terima wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const res = await submitHandoverPlan(actorId, request.id, { handover_to: targetId, handover_notes: notes.trim() });
      onSubmitted(res);
    } catch (err: any) {
      setError(err?.message || "Gagal mengirim rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="leave-form">
      <p>Cuti tanggal {request.startDate} s.d. {request.endDate}</p>
      <label>Diserahkan Kepada:
        <select value={targetId} onChange={(e) => setTargetId(e.target.value)} required>
          <option value="">-- Pilih Rekan --</option>
          {peers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      <label>Pekerjaan yang Diserahkan:
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} required rows={2} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={busy}>Kirim Serah Terima</button>
    </form>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam workspace cuti

Impor `LeaveHandoverPanel` ke dalam `LeaveWorkspace`. Tambahkan pemanggilan callback `reload` atau update state `requests` ketika rencana serah terima berhasil dikirim. Render `LeaveHandoverPanel` di dalam area kerja pegawai bila bukan manajer atau bila ada serah terima pending.

- Panel LeaveHandoverPanel dirender pada workspace saat login sebagai karyawan yang memiliki permohonan berstatus AWAITING_HANDOVER.
- Setelah serah terima dikirim, status permohonan di tabel daftar permintaan terbarui secara otomatis.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-form";

// Di dalam return LeaveWorkspace (di kolom form / aksi):
{!manager && (
  <>
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <LeaveHandoverPanel actorId={actorId} requests={requests} employees={employees} onHandoverSubmitted={reload} />
  </>
)}
```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi serah terima pada daftar cuti (LV-007)

Perbarui komponen `LeaveList` untuk menampilkan kolom atau info serah terima (rekan pengganti dan catatan serah terima) pada baris tabel cuti apabila data tersebut ada.

- Tabel daftar permintaan menampilkan status 'Menunggu Serah Terima' atau 'Disetujui' dengan benar.
- Catatan serah terima ditampilkan ketika data serah terima telah diisi.

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Catatan</th>
                    <th scope="col">Serah Terima</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                      <td className="leave-muted">{r.handoverNotes ? `${r.handoverNotes} (${r.handoverTo})` : "—"}</td>
                    </tr>
                  ))}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method SubmitHandoverPlan pada leavetest.Store

Implementasikan method `SubmitHandoverPlan(ctx context.Context, id string, handoverTo string, handoverNotes string, trace string) error` pada test double `leavetest.Store`. Method ini memeriksa apakah id ada di `s.Saved`, memperbarui status request menjadi `domain.StatusApproved`, menetapkan `HandoverTo` dan `HandoverNotes`, serta menambahkan entri `Event{RequestID: id, Trace: trace}` ke dalam `s.Log`.

- `leavetest.Store` mengimplementasikan method `SubmitHandoverPlan` yang dibutuhkan oleh antarmuka store di layer application.
- Pemanggilan `SubmitHandoverPlan` mencatat trace (LV-020) di `s.Log` dan memperbarui status request menjadi `domain.StatusApproved` beserta data handover.

```go
func (s *Store) SubmitHandoverPlan(_ context.Context, id string, handoverTo, handoverNotes, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.Status = domain.StatusApproved
	r.HandoverTo = handoverTo
	r.HandoverNotes = handoverNotes
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestHandover

Uji aturan domain serah terima cuti (LV-020)

Tambahkan unit test `TestHandover` untuk memvalidasi fungsi/method handover pada domain `LeaveRequest`. Uji kondisi valid: status berubah dari `StatusAwaitingHandover` menjadi `StatusApproved`, serta field `HandoverTo` dan `HandoverNotes` tersimpan. Uji juga validasi kegagalan: pemohon tidak boleh menunjuk dirinya sendiri (`ErrCannotHandoverSelf`), catatan atau pengganti tidak boleh kosong (`ErrHandoverRequired`), dan aktor bukan pemohon bersangkutan (`ErrForbidden`).

- `go test ./backend/internal/leave/domain/...` lolos.
- Menguji keberhasilan transisi status ke `StatusApproved` saat data serah terima valid.
- Menguji kegagalan dengan error `ErrCannotHandoverSelf` dan `ErrHandoverRequired` saat input tidak sesuai.

```go
func TestHandover(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: domain.StatusAwaitingHandover}

	t.Run("valid handover completes approval", func(t *testing.T) {
		err := req.Handover(rina, dimas.ID, "Tugas harian", now)
		if err != nil || req.Status != domain.StatusApproved || req.HandoverTo != dimas.ID {
			t.Fatalf("unexpected result: err=%v status=%s", err, req.Status)
		}
	})

	t.Run("cannot handover to self", func(t *testing.T) {
		err := req.Handover(rina, rina.ID, "Tugas harian", now)
		if !errors.Is(err, domain.ErrCannotHandoverSelf) {
			t.Fatalf("want ErrCannotHandoverSelf, got %v", err)
		}
	})
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlan

Uji service SubmitHandoverPlan dan perbarui alur persetujuan menjadi AWAITING_HANDOVER

Perbarui pengujian pada `service_test.go`: saat `Review` dengan keputusan `DecisionApprove`, pastikan status request berubah menjadi `StatusAwaitingHandover` (bukan langsung `StatusApproved`). Tambahkan fungsi uji `TestSubmitHandoverPlan` untuk memverifikasi bahwa pemohon dapat mengirim serah terima pengganti dan catatan dengan trace `domain.TraceHandover` ("LV-020"), serta menolak aktor selain pemilik pengajuan (`domain.ErrForbidden`).

- `go test ./backend/internal/leave/application/...` lolos.
- Pengujian memverifikasi review approve menghasilkan status `AWAITING_HANDOVER`.
- Pemanggilan `SubmitHandoverPlan` berhasil mengubah status menjadi `APPROVED` dan menulis log trace `LV-020`.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, ReviewInput{Decision: "approve"})

	updated, err := svc.SubmitHandoverPlan(context.Background(), "e-rina", created.ID, HandoverInput{
		HandoverTo:    "e-dimas",
		HandoverNotes: "Mengerjakan tiket support",
	})
	if err != nil {
		t.Fatalf("handover failed: %v", err)
	}
	if updated.Status != domain.StatusApproved || updated.HandoverTo != "e-dimas" {
		t.Fatalf("unexpected status/handover: %+v", updated)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui TestSubmitThenApprove dan uji endpoint POST /leave-requests/{id}/handover

Perbarui `TestSubmitThenApprove` pada `handler_test.go`: respons persetujuan (`/approve`) kini menghasilkan status `AWAITING_HANDOVER`. Lanjutkan alur dengan memanggil `POST /api/v1/leave-requests/{id}/handover` oleh aktor `e-rina` membawa payload `{"handoverTo":"e-dimas","handoverNotes":"Serah terima tugas"}`. Pastikan HTTP response status `200 OK`, status cuti menjadi `APPROVED`, serta `store.Log` memuat trace `LV-020`.

- `go test ./backend/internal/leave/adapter/http/...` lolos.
- Endpoint POST `/api/v1/leave-requests/{id}/handover` teruji merespons HTTP 200 dan mengembalikan status `APPROVED`.
- Trace `LV-020` terverifikasi tercatat di event store.

```go
func TestSubmitThenApproveAndHandover(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_HANDOVER" {
		t.Fatalf("approve want AWAITING_HANDOVER: %d %v", code, body)
	}

	handoverBody := `{"handover_to":"e-dimas","handover_notes":"Pekerjaan project X"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat unit test komponen LeaveHandoverPanel

Buat unit test baru `frontend/features/leave/leave-handover-form.test.tsx` untuk menguji perilaku `LeaveHandoverPanel`. Uji skenario: (1) Komponen tidak menampilkan panel form jika tidak ada pengajuan berstatus `AWAITING_HANDOVER` milik aktor; (2) Komponen menampilkan pilihan pengganti (tidak menyertakan diri aktor) dan textarea catatan serah terima; (3) Memvalidasi input dan memanggil `submitHandoverPlan` ketika tombol kirim ditekan, lalu memicu callback `onHandoverSubmitted`.

- `npm test frontend/features/leave/leave-handover-form.test.tsx` lolos.
- Komponen mengabaikan pengajuan yang bukan `AWAITING_HANDOVER` atau bukan milik `actorId`.
- Pemanggilan API `submitHandoverPlan` tereksekusi dengan payload yang sesuai saat form dikirimkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-form";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

const awaitingReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Liburan",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
  handoverTo: "",
  handoverNotes: "",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover plan with chosen peer and notes", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...awaitingReq, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[awaitingReq]} employees={mockEmployees} onHandoverSubmitted={onSubmitted} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Serah terima tugas A");
    await userEvent.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", {
      handover_to: "e-dimas",
      handover_notes: "Serah terima tugas A",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pegawai pengganti (handover_to) harus diverifikasi bukan merupakan pemohon cuti itu sendiri dan harus berstatus karyawan aktif? BPMN tidak secara eksplisit membatasi validasi relasi ini selain menyebutkan 'siapa yang menggantikan'.
- Apakah pegawai yang ditunjuk sebagai pengganti (handover_to) harus menyetujui serah terima tersebut terlebih dahulu sebelum cuti final menjadi APPROVED? Catatan BPMN NOTE-LV-020 hanya menyatakan rencana serah terima diisi oleh pemohon tanpa mekanisme konfirmasi penerima delegasi.
- Apakah rekan pengganti serah terima (handover_to) perlu memberikan konfirmasi persetujuan penerimaan tugas sebelum cuti final disetujui, ataukah pengisian oleh pemohon saja sudah cukup sesuai spesifikasi LV-020 saat ini?
- Apakah atasan dapat menolak kembali atau membatalkan pengajuan saat berada pada tahap 'AWAITING_HANDOVER', ataukah pengajuan hanya bisa berlanjut dengan pengisian serah terima oleh karyawan?
