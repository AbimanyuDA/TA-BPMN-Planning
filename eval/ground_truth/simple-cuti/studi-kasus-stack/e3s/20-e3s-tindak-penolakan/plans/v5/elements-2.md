# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_followup_discussion_response.up.sql

Buat migrasi skema tabel untuk penanganan tindak lanjut penolakan cuti

Menambahkan kolom dan/atau tabel untuk mendukung LV-029 ('Jadwalkan pembicaraan') dan LV-031 ('Tanggapi penolakan'). Pada tabel leave_requests, tambahkan kolom discussion_date (DATE atau TIMESTAMPTZ) dan response_note (TEXT DEFAULT '' dengan CHECK char_length(response_note) <= 500). Alternatif yang bersih dan terpadu adalah menambahkan kolom discussion_scheduled_at TIMESTAMPTZ, discussion_date DATE, dan rejection_response TEXT DEFAULT '' CHECK (char_length(rejection_response) <= 500) pada leave_requests.

- Migrasi 000003_followup_discussion_response.up.sql dapat dieksekusi tanpa error pada database PostgreSQL.
- Kolom discussion_date dan rejection_response ditambahkan pada leave_requests.
- Terdapat constraint CHECK yang memastikan char_length(rejection_response) <= 500.

```sql
ALTER TABLE leave_requests
    ADD COLUMN discussion_date DATE,
    ADD COLUMN rejection_response TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_rejection_response_check CHECK (char_length(rejection_response) <= 500);

```

## S2 [db] CREATE backend/migrations/000003_followup_discussion_response.down.sql

Buat migrasi rollback untuk tindak lanjut pembicaraan dan tanggapan

Menghapus kolom discussion_date dan rejection_response beserta batasan terkait dari tabel leave_requests.

- Migrasi 000003_followup_discussion_response.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_rejection_response_check,
    DROP COLUMN IF EXISTS discussion_date,
    DROP COLUMN IF EXISTS rejection_response;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan metode pembaruan tindak lanjut pada Store

Perbarui konstanta selectRequest untuk mengambil kolom discussion_date dan rejection_response. Tambahkan method pada Store untuk menyimpan jadwal pembicaraan (LV-029) dan menyimpan tanggapan penolakan (LV-031), beserta pencatatan event ke leave_events dalam satu transaksi.

- selectRequest menyertakan field discussion_date dan rejection_response.
- Method ScheduleDiscussion menyimpan tanggal pembicaraan dan mencatat leave_events.
- Method RespondRejection menyimpan tanggapan penolakan dan mencatat leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.discussion_date, r.rejection_response
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleDiscussion(ctx context.Context, id, managerID, trace string, date time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET discussion_date = $1 WHERE id = $2`, date, id)
		if err != nil { return err }
		return event(ctx, tx, id, managerID, trace, "DISCUSSION_SCHEDULED", nil)
	})
}

func (s Store) RespondRejection(ctx context.Context, id, employeeID, trace, response string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET rejection_response = $1 WHERE id = $2`, response, id)
		if err != nil { return err }
		return event(ctx, tx, id, employeeID, trace, "REJECTION_RESPONDED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui struktur domain LeaveRequest, konstanta trace, dan metode validasi pembicaraan serta tanggapan penolakan

Perbarui tipe struct `LeaveRequest` untuk menyertakan field `DiscussionDate *time.Time` dan `RejectionResponse string`. Tambahkan trace constant untuk BPMN tasks baru: `TraceScheduleDiscussion = "LV-029"` dan `TraceRespondRejection = "LV-031"`. Definisikan error domain baru: `ErrResponseTooLong` (tanggapan melebihi 500 karakter), `ErrDiscussionDateInvalid` (tanggal diskusi tidak valid atau sebelum tanggal penolakan), dan `ErrDiscussionDateTooLate` (tanggal diskusi lebih dari 7 hari setelah penolakan). Tambahkan method validasi pada `LeaveRequest`: `ScheduleDiscussion(actor Employee, date time.Time)` yang memverifikasi bahwa aktor adalah manager (`RoleManager`), status permintaan saat ini adalah `StatusRejected`, tanggal diskusi tidak sebelum decided_at/penolakan dan tidak lebih dari 7 hari setelah tanggal penolakan (`decided_at.AddDate(0, 0, 7)`); serta `RespondRejection(actor Employee, response string)` yang memverifikasi bahwa aktor adalah pemohon cuti (`actor.ID == r.EmployeeID` dan `actor.Role == RoleEmployee`), status adalah `StatusRejected`, dan panjang karakter tanggapan `len([]rune(response)) <= 500`.

- TraceScheduleDiscussion bernilai 'LV-029' dan TraceRespondRejection bernilai 'LV-031'.
- ScheduleDiscussion menolak jika role bukan manager atau status bukan REJECTED dengan ErrForbidden atau ErrBadStatus.
- ScheduleDiscussion menolak tanggal lebih dari 7 hari setelah DecidedAt dengan ErrDiscussionDateTooLate.
- RespondRejection menolak jika aktor bukan karyawan pemilik permintaan atau status bukan REJECTED.
- RespondRejection menolak tanggapan yang lebih dari 500 karakter dengan ErrResponseTooLong.

```go
const (
	TraceScheduleDiscussion = "LV-029"
	TraceRespondRejection   = "LV-031"
	MaxResponseLength       = 500
)

var (
	ErrResponseTooLong        = errors.New("response too long")
	ErrDiscussionDateInvalid  = errors.New("discussion date invalid")
	ErrDiscussionDateTooLate  = errors.New("discussion date too late")
)

func (r LeaveRequest) CanScheduleDiscussion(actor Employee, date time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrBadStatus
	}
	if date.Before(r.DecidedAt.Truncate(24*time.Hour)) {
		return ErrDiscussionDateInvalid
	}
	if date.After(r.DecidedAt.AddDate(0, 0, 7)) {
		return ErrDiscussionDateTooLate
	}
	return nil
}

func (r LeaveRequest) CanRespondRejection(actor Employee, response string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrBadStatus
	}
	if len([]rune(strings.TrimSpace(response))) > MaxResponseLength {
		return ErrResponseTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ScheduleDiscussion dan RespondRejection pada Service

Definisikan input structs `ScheduleDiscussionInput { Date string `json:"date"` }` dan `RespondRejectionInput { Response string `json:"response"` }`. Tambahkan method pada interface Store (atau gunakan Store yang sudah disiapkan di DB layer): `ScheduleDiscussion(ctx context.Context, id, managerID, trace string, date time.Time) error` dan `RespondRejection(ctx context.Context, id, employeeID, trace, response string) error`. Implementasikan method `ScheduleDiscussion(ctx context.Context, actorID, id string, in ScheduleDiscussionInput) error` dan `RespondRejection(ctx context.Context, actorID, id string, in RespondRejectionInput) error` pada `Service`. Method memeriksa keberadaan actor dan request cuti, memvalidasi aturan domain, lalu memanggil Store yang bersangkutan dengan trace yang tepat.

- ScheduleDiscussion mengembalikan ErrBadDate jika format tanggal salah.
- ScheduleDiscussion memvalidasi actor dan leave request, lalu memanggil Store.ScheduleDiscussion dengan trace LV-029.
- RespondRejection memvalidasi batasan domain respons, lalu memanggil Store.RespondRejection dengan trace LV-031.

```go
type ScheduleDiscussionInput struct {
	Date string `json:"date"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleDiscussion(ctx context.Context, actorID, id string, in ScheduleDiscussionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return err
	}
	date, err := time.Parse(time.DateOnly, in.Date)
	if err != nil {
		return ErrBadDate
	}
	if err := req.CanScheduleDiscussion(actor, date); err != nil {
		return err
	}
	return s.Store.ScheduleDiscussion(ctx, id, actor.ID, domain.TraceScheduleDiscussion, date)
}

func (s Service) RespondRejection(ctx context.Context, actorID, id string, in RespondRejectionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return err
	}
	if err := req.CanRespondRejection(actor, in.Response); err != nil {
		return err
	}
	return s.Store.RespondRejection(ctx, id, actor.ID, domain.TraceRespondRejection, in.Response)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP POST untuk jadwal pembicaraan dan tanggapan penolakan cuti

Perbarui `Handler.Register` untuk memetakan route `POST /api/v1/leave-requests/{id}/schedule-discussion` ke method handler `h.scheduleDiscussion` (LV-029) dan `POST /api/v1/leave-requests/{id}/respond-rejection` ke method handler `h.respondRejection` (LV-031). Tambahkan mapping error domain baru (`domain.ErrDiscussionDateInvalid`, `domain.ErrDiscussionDateTooLate`, `domain.ErrResponseTooLong`) ke tabel `failures` dengan HTTP Status 422 Unprocessable Entity atau 400 Bad Request serta error code yang deskriptif. Implementasikan kedua fungsi handler tersebut dengan membaca path parameter `id = r.PathValue("id")`, mendecode JSON request body, memanggil Service, dan mengembalikan status 200 OK jika berhasil.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-discussion merespons 200 OK saat berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/respond-rejection merespons 200 OK saat berhasil.
- Request dengan payload tidak valid merespons 400 Bad Request.
- Error domain terkait tanggal diskusi dan panjang catatan tanggapan terpetakan di respons failure.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-discussion", h.scheduleDiscussion) // LV-029
mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection)     // LV-031

// Handlers:
func (h Handler) scheduleDiscussion(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ScheduleDiscussionInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ScheduleDiscussion(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.RespondRejection(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe LeaveRequest dan tambahkan fungsi pemanggil API tindak lanjut di frontend

Perbarui interface TypeScript `LeaveRequest` di `frontend/lib/api.ts` dengan menambahkan properti opsional `discussion_date?: string | null` dan `rejection_response?: string`. Tambahkan fungsi `scheduleDiscussion(id: string, date: string): Promise<void>` dan `respondRejection(id: string, response: string): Promise<void>` yang mengirimkan HTTP POST ke `/api/v1/leave-requests/${id}/schedule-discussion` dan `/api/v1/leave-requests/${id}/respond-rejection` dengan header actor yang sesuai.

- Tipe LeaveRequest mencakup field discussion_date dan rejection_response.
- scheduleDiscussion memanggil endpoint POST /api/v1/leave-requests/{id}/schedule-discussion.
- respondRejection memanggil endpoint POST /api/v1/leave-requests/{id}/respond-rejection.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string;
  review_note?: string;
  discussion_date?: string | null;
  rejection_response?: string;
  created_at: string;
  decided_at?: string | null;
}

export async function scheduleDiscussion(id: string, date: string): Promise<void> {
  await apiFetch(`/api/v1/leave-requests/${id}/schedule-discussion`, {
    method: 'POST',
    body: JSON.stringify({ date }),
  });
}

export async function respondRejection(id: string, response: string): Promise<void> {
  await apiFetch(`/api/v1/leave-requests/${id}/respond-rejection`, {
    method: 'POST',
    body: JSON.stringify({ response }),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form tindak lanjut penolakan cuti

Tambahkan aturan CSS baru untuk antarmuka interaksi tindak lanjut: styling formulir tanggapan penolakan (.leave-followup-form), penjadwalan pembicaraan (.leave-schedule-form), badge tanggal diskusi, dan batas karakter/error inline agar konsisten dengan kartu dan formulir cuti yang sudah ada.

- Class CSS .leave-followup, .leave-followup__actions, .leave-followup__note, dan .leave-counter didefinisikan di frontend/features/leave/leave.css
- Layout kontrol form input tanggal dan textarea tidak merusak tampilan kartu leave-card yang sudah ada

```css
.leave-followup {
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
}

.leave-followup__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.leave-followup__note {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Sediakan fitur penjadwalan pembicaraan pada panel atasan

Perbarui komponen panel atasan untuk menampilkan permintaan cuti yang berstatus REJECTED dan belum memiliki discussion_date. Sediakan form pemilihan tanggal bagi Atasan (LV-029) dengan batasan paling lambat 7 hari setelah tanggal penolakan (decided_at). Ketika Atasan mengirimkan tanggal, panggil fungsi `scheduleDiscussion` dari `@/lib/api` dan picu callback `onDecided`.

- Atasan dapat melihat form penjadwalan pembicaraan untuk permintaan yang ditolak
- Input tanggal dibatasi maksimal 7 hari dari tanggal penolakan
- Pemanggilan scheduleDiscussion berhasil memperbarui daftar pengajuan tanpa memuat ulang seluruh halaman

```tsx
export function ScheduleDiscussionItem({ request, onScheduled }: { request: LeaveRequest; onScheduled: () => void }) {
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const maxDate = request.decided_at ? new Date(new Date(request.decided_at).getTime() + 7 * 86400000).toISOString().slice(0, 10) : "";
  const minDate = request.decided_at ? new Date(request.decided_at).toISOString().slice(0, 10) : "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await scheduleDiscussion(request.id, date);
      onScheduled();
    } catch (err: any) {
      setError(err?.message || "Gagal menjadwalkan pembicaraan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-followup" onSubmit={submit}>
      <p><strong>Jadwalkan Pembicaraan:</strong> {request.employeeName}</p>
      <input type="date" required min={minDate} max={maxDate} value={date} onChange={(e) => setDate(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-button">Simpan Jadwal</button>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom tindak lanjut dan form tanggapan penolakan pada daftar cuti

Perbarui komponen LeaveList untuk menampilkan kolom jadwal pembicaraan (discussion_date) dan tanggapan penolakan (rejection_response). Untuk baris permintaan milik Karyawan yang berstatus REJECTED dan belum mengisi tanggapan, tampilkan form input teks singkat (maksimal 500 karakter) sesuai LV-031 yang memanggil `respondRejection` dari `@/lib/api` saat disimpan.

- Kolom jadwal pembicaraan dan tanggapan penolakan muncul pada tabel atau rincian item permintaan cuti
- Form tanggapan penolakan hanya aktif untuk pengajuan berstatus REJECTED yang belum memiliki tanggapan
- Teks tanggapan dibatasi tidak lebih dari 500 karakter dan memanggil API respondRejection

```tsx
export function RejectionResponseForm({ id, onResponded }: { id: string; onResponded: () => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (text.length > 500) {
      setError("Tanggapan maksimal 500 karakter.");
      return;
    }
    setBusy(true);
    try {
      await respondRejection(id, text);
      onResponded();
    } catch (err: any) {
      setError(err?.message || "Gagal mengirim tanggapan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="leave-followup">
      <textarea rows={2} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder="Tanggapan atas penolakan..." />
      <div className="leave-counter">{text.length}/500</div>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy || !text.trim()} className="leave-button">Kirim Tanggapan</button>
    </form>
  );
}
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method ScheduleDiscussion dan RespondRejection pada test double Store

Implementasikan method `ScheduleDiscussion` dan `RespondRejection` pada `leavetest.Store` agar mock store memenuhi interface Store yang dibutuhkan oleh `application.Service` dan handler test. Method memperbarui field `DiscussionDate` dan `RejectionResponse` pada request tersimpan di map `Saved` dan mencatat trace event (`TraceScheduleDiscussion` / `TraceRespondRejection`) ke dalam slice `Log`.

- `leavetest.Store` mengimplementasikan method `ScheduleDiscussion` dan `RespondRejection` sesuai kontrak interface.
- `ScheduleDiscussion` menyimpan tanggal diskusi pada request bersangkutan dan mencatat event trace.
- `RespondRejection` menyimpan respons penolakan pada request bersangkutan dan mencatat event trace.

```go
func (s *Store) ScheduleDiscussion(_ context.Context, id, managerID, trace string, date time.Time) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.DiscussionDate = &date
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RespondRejection(_ context.Context, id, employeeID, trace, response string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.RejectionResponse = response
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestCanScheduleDiscussion

Tambahkan unit test domain untuk validasi penjadwalan pembicaraan dan tanggapan penolakan

Tambahkan fungsi uji `TestCanScheduleDiscussion` dan `TestCanRespondRejection` pada file domain test. Uji validasi aktor (hanya Atasan untuk diskusi, hanya Karyawan pemilik untuk tanggapan penolakan), validasi status request (hanya REJECTED yang diizinkan), batas waktu penjadwalan tanggal diskusi (tidak boleh sebelum penolakan dan maksimal 7 hari setelah decided_at), serta batas panjang tanggapan (maksimal 500 karakter).

- `CanScheduleDiscussion` menolak aktor non-manajer dengan `ErrForbidden`.
- `CanScheduleDiscussion` menolak tanggal diskusi sebelum tanggal penolakan dengan `ErrDiscussionDateInvalid` dan setelah 7 hari dengan `ErrDiscussionDateTooLate`.
- `CanRespondRejection` menolak aktor selain pemilik permohonan dengan `ErrForbidden`.
- `CanRespondRejection` menolak tanggapan di atas 500 karakter dengan `ErrResponseTooLong`.

```go
func TestCanScheduleDiscussion(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: StatusRejected, DecidedAt: &now}
	if err := req.CanScheduleDiscussion(rina, now.AddDate(0, 0, 1)); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.CanScheduleDiscussion(budi, now.AddDate(0, 0, -1)); !errors.Is(err, ErrDiscussionDateInvalid) {
		t.Fatalf("want ErrDiscussionDateInvalid, got %v", err)
	}
	if err := req.CanScheduleDiscussion(budi, now.AddDate(0, 0, 8)); !errors.Is(err, ErrDiscussionDateTooLate) {
		t.Fatalf("want ErrDiscussionDateTooLate, got %v", err)
	}
	if err := req.CanScheduleDiscussion(budi, now.AddDate(0, 0, 5)); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestCanRespondRejection(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: StatusRejected}
	if err := req.CanRespondRejection(budi, "Baik"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	longNote := strings.Repeat("a", MaxResponseLength+1)
	if err := req.CanRespondRejection(rina, longNote); !errors.Is(err, ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
	if err := req.CanRespondRejection(rina, "Saya mengerti"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestScheduleDiscussionAndRespondRejection

Tambahkan unit test usecase service untuk penjadwalan pembicaraan dan tanggapan penolakan

Tambahkan pengujian unit pada service layer yang memverifikasi bahwa pemanggilan `Service.ScheduleDiscussion` dan `Service.RespondRejection` memvalidasi input, mencatat trace event `LV-029` dan `LV-031` pada store, serta mengembalikan error bila input tanggal salah atau aktor tidak berhak.

- Pemanggilan `ScheduleDiscussion` dengan tanggal valid menghasilkan trace `LV-029` di event store.
- Pemanggilan `RespondRejection` dengan respon valid menghasilkan trace `LV-031` di event store.

```go
func TestScheduleDiscussionRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	now := time.Now().UTC()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &now,
	}
	svc := service(store)
	validDate := now.AddDate(0, 0, 3).Format(time.DateOnly)
	err := svc.ScheduleDiscussion(context.Background(), "e-budi", "r1", ScheduleDiscussionInput{Date: validDate})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceScheduleDiscussion {
		t.Fatalf("want LV-029 trace, got %+v", store.Log)
	}
}

func TestRespondRejectionRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected,
	}
	svc := service(store)
	err := svc.RespondRejection(context.Background(), "e-rina", "r1", RespondRejectionInput{Response: "Terima kasih"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceRespondRejection {
		t.Fatalf("want LV-031 trace, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestScheduleDiscussionAndRespondRejectionHTTP

Tambahkan pengujian handler HTTP endpoint schedule-discussion dan respond-rejection

Tambahkan fungsi test pada `handler_test.go` untuk menguji pemanggilan endpoint `POST /api/v1/leave-requests/{id}/schedule-discussion` dan `POST /api/v1/leave-requests/{id}/respond-rejection`. Verifikasi status HTTP 200 OK saat payload valid serta mapping error 422/400 saat input melanggar batasan.

- Request POST ke `/api/v1/leave-requests/{id}/schedule-discussion` dengan payload valid mengembalikan status HTTP 200 OK.
- Request POST ke `/api/v1/leave-requests/{id}/respond-rejection` dengan payload valid mengembalikan status HTTP 200 OK.
- Trace event LV-029 dan LV-031 tercatat pada store.

```go
func TestScheduleDiscussionEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	now := time.Now().UTC()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &now,
	}
	h := server(store)
	bodyJSON := fmt.Sprintf(`{"date":%q}`, now.AddDate(0, 0, 2).Format(time.DateOnly))
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-discussion", "e-budi", bodyJSON)
	if code != http.StatusOK || body["ok"] != true {
		t.Fatalf("schedule: %d %v", code, body)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != "LV-029" {
		t.Fatalf("unexpected log: %+v", store.Log)
	}
}

func TestRespondRejectionEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected}
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", `{"response":"Baik, dipahami."}`)
	if code != http.StatusOK || body["ok"] != true {
		t.Fatalf("respond: %d %v", code, body)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != "LV-031" {
		t.Fatalf("unexpected log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · api

Tambahkan unit test untuk fungsi scheduleDiscussion dan respondRejection di API client

Tambahkan pengujian Vitest untuk fungsi `scheduleDiscussion` dan `respondRejection` di `frontend/lib/api.test.ts`. Uji bahwa request HTTP dikirim ke endpoint URL yang benar dengan method POST dan payload JSON yang sesuai.

- `scheduleDiscussion` mengirimkan request POST ke `/api/v1/leave-requests/{id}/schedule-discussion` dengan body `{ date }`.
- `respondRejection` mengirimkan request POST ke `/api/v1/leave-requests/{id}/respond-rejection` dengan body `{ response }`.

```ts
  it("sends scheduleDiscussion request to correct endpoint", async () => {
    const fetchMock = reply(200, { ok: true });
    await scheduleDiscussion("r1", "2026-11-20");
    expect(fetchMock).toHaveBeenCalled();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/schedule-discussion");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ date: "2026-11-20" });
  });

  it("sends respondRejection request to correct endpoint", async () => {
    const fetchMock = reply(200, { ok: true });
    await respondRejection("r1", "Catatan tanggapan");
    expect(fetchMock).toHaveBeenCalled();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/respond-rejection");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ response: "Catatan tanggapan" });
  });
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Tambahkan pengujian komponen UI untuk penjadwalan pembicaraan pada panel atasan

Tambahkan test case pada `leave-review-panel.test.tsx` untuk memverifikasi penampilan form jadwal pembicaraan (`ScheduleDiscussionItem`) pada permintaan cuti berstatus `REJECTED` tanpa `discussion_date`. Pastikan submit tanggal memanggil `api.scheduleDiscussion` dan memicu callback `onScheduled`.

- Form penjadwalan pembicaraan muncul pada permintaan yang berstatus REJECTED tanpa tanggal diskusi.
- Menekan tombol Simpan Jadwal memanggil `scheduleDiscussion` dengan argumen id dan tanggal yang benar.

```tsx
  it("allows manager to schedule a discussion for rejected leave", async () => {
    const scheduleMock = vi.spyOn(api, "scheduleDiscussion").mockResolvedValue();
    const onScheduled = vi.fn();
    const rejectedReq: api.LeaveRequest = {
      ...base,
      id: "r2",
      status: "REJECTED",
      decided_at: "2026-11-12T00:00:00Z",
      discussion_date: null,
    };
    render(<LeaveReviewPanel actorId="e-budi" requests={[rejectedReq]} onDecided={onScheduled} />);

    const dateInput = screen.getByDisplayValue("");
    await userEvent.type(dateInput, "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Jadwal" }));

    expect(scheduleMock).toHaveBeenCalledWith("r2", "2026-11-15");
    expect(onScheduled).toHaveBeenCalled();
  });
```

## Risiko

- Apakah penjadwalan pembicaraan dan pemberian tanggapan penolakan wajib diselesaikan keduanya sebelum status cuti mencapai penyelesaian akhir (join gateway), atau status permintaan tetap 'REJECTED'?
- Apakah tanggal pembicaraan harus divalidasi terhadap decided_at (maksimal 7 hari) pada level CHECK constraint database atau pada layer domain/usecase?
- BPMN mendefinisikan parallelGateway GW-LV-LANJUTAN-SPLIT dan GW-LV-LANJUTAN-JOIN yang mengalirkan eksekusi ke LV-029 dan LV-031, namun tidak menspesifikasikan apakah kedua task ini wajib diselesaikan keduanya agar proses cuti dianggap selesai secara keseluruhan atau apakah ada batas waktu (timeout/timer boundary event) bagi respons karyawan.
- Apakah penjadwalan pembicaraan (LV-029) dan tanggapan penolakan (LV-031) harus diselesaikan sebelum status cuti dianggap final (karena adanya parallel gateway join GW-LV-LANJUTAN-JOIN), atau proses tetap mempertahankan status REJECTED?
- Apakah tanggal pembicaraan boleh jatuh pada hari libur atau akhir pekan dalam batas 7 hari tersebut?
- BPMN tidak mendefinisikan apakah penolakan cuti dapat ditindaklanjuti secara berulang jika pembicaraan dijadwalkan ulang atau jika karyawan mengedit tanggapan penolakan.
