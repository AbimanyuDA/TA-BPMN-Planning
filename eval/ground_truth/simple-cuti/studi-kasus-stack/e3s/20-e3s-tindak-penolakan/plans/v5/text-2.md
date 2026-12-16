# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_rejection_followups.up.sql

Buat migrasi skema tabel untuk penjadwalan pembicaraan dan tanggapan penolakan cuti

Menambahkan kolom dan/atau tabel baru untuk menampung data tindak lanjut penolakan cuti: jadwal pembicaraan (oleh atasan, LV-029) dengan validasi tanggal pembicaraan tidak boleh lebih dari 7 hari setelah penolakan, serta tanggapan penolakan (oleh karyawan, LV-031) maksimal 500 karakter.

- Migrasi 000003_rejection_followups.up.sql berhasil dieksekusi tanpa error.
- Kolom meeting_date, meeting_scheduled_at, rejection_response, dan rejection_responded_at tersedia pada tabel leave_requests.
- Constraint panjang karakter rejection_response menolak string lebih dari 500 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date TIMESTAMPTZ,
    ADD COLUMN meeting_scheduled_at TIMESTAMPTZ,
    ADD COLUMN rejection_response TEXT NOT NULL DEFAULT '',
    ADD COLUMN rejection_responded_at TIMESTAMPTZ;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_rejection_response_length
    CHECK (char_length(rejection_response) <= 500);

```

## S2 [db] CREATE backend/migrations/000003_rejection_followups.down.sql

Buat migrasi rollback untuk tindak lanjut penolakan cuti

Menghapus constraint dan kolom yang ditambahkan pada migrasi 000003_rejection_followups.up.sql.

- Migrasi 000003_rejection_followups.down.sql berhasil dijalankan dan mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_rejection_response_length;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS rejection_responded_at,
    DROP COLUMN IF EXISTS rejection_response,
    DROP COLUMN IF EXISTS meeting_scheduled_at,
    DROP COLUMN IF EXISTS meeting_date;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan fungsi Store di Postgres adapter

Menambahkan kolom meeting_date, meeting_scheduled_at, rejection_response, dan rejection_responded_at ke kueri selectRequest dan pemindaian (Scan) domain model. Menambahkan metode ScheduleMeeting dan RespondRejection pada Store yang mengeksekusi pembaruan baris dan mencatat event di tabel leave_events dalam satu transaksi.

- selectRequest menyertakan kolom meeting_date, meeting_scheduled_at, rejection_response, dan rejection_responded_at.
- ScheduleMeeting memperbarui field meeting_date dan memasukkan baris baru ke leave_events dalam satu transaksi.
- RespondRejection memperbarui rejection_response dan mencatat riwayat leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.meeting_date, r.meeting_scheduled_at, r.rejection_response, r.rejection_responded_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleMeeting(ctx context.Context, id, actorID, trace string, meetingDate time.Time, now time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2, meeting_scheduled_at = $3
WHERE id = $1 AND status = 'REJECTED' AND meeting_date IS NULL`,
			id, meetingDate, now)
		if err != nil { return err }
		if cmd.RowsAffected() == 0 { return domain.ErrNotFoundOrInvalidState }
		return event(ctx, tx, id, actorID, trace, "MEETING_SCHEDULED", map[string]any{"meeting_date": meetingDate})
	})
}

func (s Store) RespondRejection(ctx context.Context, id, actorID, trace, response string, now time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `
UPDATE leave_requests
SET rejection_response = $2, rejection_responded_at = $3
WHERE id = $1 AND status = 'REJECTED' AND rejection_response = ''`,
			id, response, now)
		if err != nil { return err }
		if cmd.RowsAffected() == 0 { return domain.ErrNotFoundOrInvalidState }
		return event(ctx, tx, id, actorID, trace, "REJECTION_RESPONDED", map[string]any{"response": response})
	})
}

```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dan aturan validasi LV-029 serta LV-031

Menambahkan field MeetingDate (*time.Time), MeetingScheduledAt (*time.Time), RejectionResponse (string), dan RejectionRespondedAt (*time.Time) ke struct LeaveRequest. Menambahkan konstanta trace BPMN TraceScheduleMeeting = "LV-029" dan TraceRespondRejection = "LV-031". Menambahkan konstanta MaxRejectionResponseLength = 500 dan MaxMeetingNoticeDays = 7, serta error domain ErrMeetingTooLate, ErrMeetingDatePast, ErrResponseTooLong, ErrResponseRequired, ErrNotFoundOrInvalidState. Menambahkan method validasi ScheduleMeeting(actor Employee, meetingDate time.Time, now time.Time) error dan RespondRejection(actor Employee, response string, now time.Time) error pada LeaveRequest sesuai aturan BPMN (hanya manager yang bisa jadwalkan pembicaraan paling lambat 7 hari setelah penolakan; karyawan merespons alasan penolakan max 500 karakter).

- LeaveRequest memiliki field MeetingDate, MeetingScheduledAt, RejectionResponse, RejectionRespondedAt
- TraceScheduleMeeting bernilai 'LV-029' dan TraceRespondRejection bernilai 'LV-031'
- CanScheduleMeeting menolak jika actor bukan manager peninjau, status bukan REJECTED, atau meetingDate lebih dari 7 hari setelah DecidedAt
- CanRespondRejection menolak jika actor bukan karyawan pemilik cuti, status bukan REJECTED, response kosong, atau panjang karakter > 500

```go
const (
	TraceScheduleMeeting = "LV-029"
	TraceRespondRejection = "LV-031"
	MaxRejectionResponseLength = 500
	MaxMeetingNoticeDays = 7
)

var (
	ErrMeetingTooLate       = errors.New("meeting date must be within 7 days of rejection")
	ErrMeetingDatePast      = errors.New("meeting date cannot be in the past")
	ErrResponseTooLong      = errors.New("rejection response exceeds 500 characters")
	ErrResponseRequired     = errors.New("rejection response is required")
	ErrNotFoundOrInvalidState = errors.New("request not found or invalid state")
)

type LeaveRequest struct {
	// ... existing fields ...
	MeetingDate          *time.Time `json:"meeting_date"`
	MeetingScheduledAt   *time.Time `json:"meeting_scheduled_at"`
	RejectionResponse    string     `json:"rejection_response"`
	RejectionRespondedAt *time.Time `json:"rejection_responded_at"`
}

func (r LeaveRequest) CanScheduleMeeting(actor Employee, meetingDate, now time.Time) error {
	if actor.Role != RoleManager || r.ReviewerID != actor.ID {
		return ErrForbidden
	}
	if r.Status != StatusRejected || r.DecidedAt == nil {
		return ErrNotFoundOrInvalidState
	}
	if meetingDate.Before(now) {
		return ErrMeetingDatePast
	}
	if meetingDate.After(r.DecidedAt.AddDate(0, 0, MaxMeetingNoticeDays)) {
		return ErrMeetingTooLate
	}
	return nil
}

func (r LeaveRequest) CanRespondRejection(actor Employee, response string) error {
	if actor.Role != RoleEmployee || r.EmployeeID != actor.ID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotFoundOrInvalidState
	}
	response = strings.TrimSpace(response)
	if response == "" {
		return ErrResponseRequired
	}
	if len([]rune(response)) > MaxRejectionResponseLength {
		return ErrResponseTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase ScheduleMeeting dan RespondRejection pada Service

Menambahkan struct ScheduleMeetingInput{ MeetingDate string `json:"meeting_date"` } dan RespondRejectionInput{ Response string `json:"response"` }. Menambahkan method ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) error dan RespondRejection(ctx context.Context, actorID, requestID string, in RespondRejectionInput) error pada struct Service. Interface Store diperbarui untuk memuat ScheduleMeeting dan RespondRejection sesuai kontrak adapter postgres. Implementasikan pemanggilan s.Store.Get(ctx, requestID) untuk memvalidasi state domain sebelum memanggil store.ScheduleMeeting atau store.RespondRejection.

- ScheduleMeeting memvalidasi actor, parsing meeting_date, memeriksa batas 7 hari dari penolakan, lalu memanggil s.Store.ScheduleMeeting dengan trace 'LV-029'
- RespondRejection memvalidasi actor, batas karakter tanggapan, lalu memanggil s.Store.RespondRejection dengan trace 'LV-031'
- Mengembalikan error yang sesuai jika tanggal tidak valid atau format request keliru

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meeting_date"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	meetingDate, err := time.Parse(time.RFC3339, in.MeetingDate)
	if err != nil {
		meetingDate, err = time.Parse(time.DateOnly, in.MeetingDate)
		if err != nil { return ErrBadDate }
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil { return err }
	now := s.Now()
	if err := req.CanScheduleMeeting(actor, meetingDate, now); err != nil {
		return err
	}
	return s.Store.ScheduleMeeting(ctx, requestID, actorID, domain.TraceScheduleMeeting, meetingDate, now)
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID string, in RespondRejectionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Get(ctx, requestID)
	if err != nil { return err }
	if err := req.CanRespondRejection(actor, in.Response); err != nil {
		return err
	}
	return s.Store.RespondRejection(ctx, requestID, actorID, domain.TraceRespondRejection, strings.TrimSpace(in.Response), s.Now())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route HTTP dan handler untuk LV-029 dan LV-031

Menambahkan route di Register: 'POST /api/v1/leave-requests/{id}/schedule-meeting' (LV-029) dan 'POST /api/v1/leave-requests/{id}/respond-rejection' (LV-031). Menambahkan method scheduleMeeting dan respondRejection pada Handler. Menambahkan mapping error domain (ErrMeetingTooLate, ErrMeetingDatePast, ErrResponseTooLong, ErrResponseRequired, ErrNotFoundOrInvalidState) ke daftar failures di package http agar mengembalikan status HTTP 400 atau 404/409 dengan format problem JSON standar.

- POST /api/v1/leave-requests/{id}/schedule-meeting memproses payload JSON ScheduleMeetingInput dan memanggil Service.ScheduleMeeting
- POST /api/v1/leave-requests/{id}/respond-rejection memproses payload JSON RespondRejectionInput dan memanggil Service.RespondRejection
- Request gagal jika header X-Actor-Id tidak valid atau payload melanggar validasi domain dan mengembalikan respons HTTP problem JSON

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection) // LV-031
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "meeting scheduled"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "rejection responded"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe TypeScript LeaveRequest dan tambahkan fungsi API client

Menambahkan field meeting_date, meeting_scheduled_at, rejection_response, dan rejection_responded_at pada interface LeaveRequest. Menambahkan fungsi scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<void> dan respondRejection(actorId: string, requestId: string, response: string): Promise<void> yang memanggil endpoint backend yang baru dengan menyertakan header X-Actor-Id.

- Interface LeaveRequest memiliki properti opsional meeting_date, meeting_scheduled_at, rejection_response, rejection_responded_at
- Fungsi scheduleMeeting melakukan POST ke /api/v1/leave-requests/{id}/schedule-meeting dengan header X-Actor-Id
- Fungsi respondRejection melakukan POST ke /api/v1/leave-requests/{id}/respond-rejection dengan header X-Actor-Id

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
  created_at: string;
  decided_at?: string;
  meeting_date?: string | null;
  meeting_scheduled_at?: string | null;
  rejection_response?: string;
  rejection_responded_at?: string | null;
}

export async function scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<void> {
  return request(`/api/v1/leave-requests/${requestId}/schedule-meeting`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ meeting_date: meetingDate }),
  });
}

export async function respondRejection(actorId: string, requestId: string, responseText: string): Promise<void> {
  return request(`/api/v1/leave-requests/${requestId}/respond-rejection`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ response: responseText }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi tindak lanjut penolakan dan aksi LV-029 serta LV-031 pada daftar cuti

Perbarui komponen LeaveList dan baris tabel untuk menampilkan status penolakan beserta informasi pertemuan (meeting_date) dan tanggapan karyawan (rejection_response). Tambahkan tombol dan form interaktif untuk menjalankan LV-029 ('Jadwalkan pembicaraan' bagi Atasan jika permintaan REJECTED belum memiliki meeting_date, dengan batas maksimal 7 hari dari penolakan) dan LV-031 ('Tanggapi penolakan' bagi Karyawan pemohon jika permintaan REJECTED belum memiliki tanggapan, dibatasi 500 karakter). Callback onActionSuccess diberikan untuk memicu pemuatan ulang data via reload().

- Kolom pada baris cuti yang berstatus REJECTED menampilkan tanggal pembicaraan jika sudah dijadwalkan.
- Kolom pada baris cuti yang berstatus REJECTED menampilkan respons karyawan jika sudah diisi.
- Atasan melihat opsi/form penjadwalan pembicaraan pada permintaan cuti yang ditolak dan belum memiliki jadwal.
- Karyawan melihat opsi/form tanggapan pada permintaan cuti miliknya yang ditolak dan belum memiliki tanggapan.
- Setelah jadwal berhasil dibuat atau tanggapan terkirim, onActionSuccess dipanggil dan data dimuat ulang.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  isManager?: boolean;
  onActionSuccess?: () => void;
}

// Di dalam pemetaan tbody baris LeaveList:
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.meeting_date && (
    <div className="leave-followup-meta">Pertemuan: {formatDate(r.meeting_date)}</div>
  )}
  {r.rejection_response && (
    <div className="leave-followup-meta">Tanggapan: {r.rejection_response}</div>
  )}
  {isManager && r.status === "REJECTED" && !r.meeting_date && (
    <ScheduleMeetingForm requestId={r.id} actorId={actorId!} decidedAt={r.decided_at} onDone={onActionSuccess} />
  )}
  {!isManager && r.status === "REJECTED" && !r.rejection_response && (
    <RespondRejectionForm requestId={r.id} actorId={actorId!} onDone={onActionSuccess} />
  )}
</td>
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan prop actorId, isManager, dan reload ke LeaveList

Perbarui pemanggilan komponen LeaveList di dalam LeaveWorkspace agar menyertakan actorId={actor.id}, isManager={manager}, dan onActionSuccess={reload}. Hal ini memungkinkan LeaveList mengeksekusi usecase LV-029 dan LV-031 dengan identitas actor yang sedang aktif.

- LeaveList menerima props actorId, isManager, dan onActionSuccess tanpa error TypeScript.
- Ketika pengguna berganti antara Karyawan dan Atasan melalui dropdown 'Masuk sebagai', form interaktif di LeaveList menyesuaikan perannya.

```tsx
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorId={actor.id}
  isManager={manager}
  onActionSuccess={reload}
/>
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form dan elemen tindak lanjut penolakan cuti

Tambahkan selector styling untuk komponen tindak lanjut penolakan di dalam tabel: .leave-followup-form, .leave-followup-input, .leave-followup-meta, dan .leave-char-count agar form interaktif jadwal pertemuan (LV-029) dan tanggapan karyawan (LV-031) tampil rapi dan selaras dengan tema Simple Cuti.

- Form tindak lanjut penolakan tertata rapi di dalam baris catatan tabel.
- Input tanggal dan textarea tidak melebihi lebar kontainer kolom catatan.
- Hitungan karakter tanggapan penolakan tampil jelas.

```css
.leave-followup-form {
  display: grid;
  gap: 6px;
  margin-top: 8px;
  font-size: 0.8125rem;
}

.leave-followup-meta {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-button--sm {
  padding: 4px 12px;
  font-size: 0.8125rem;
}
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung ScheduleMeeting dan RespondRejection

Tambahkan implementasi metode ScheduleMeeting(ctx context.Context, id, actorID, trace string, meetingDate time.Time, now time.Time) error dan RespondRejection(ctx context.Context, id, actorID, trace, response string, now time.Time) error pada struct leavetest.Store. Metode harus memvalidasi keberadaan id dan status REJECTED pada map Saved, memperbarui field MeetingDate, MeetingScheduledAt, RejectionResponse, RejectionRespondedAt, serta menambahkan event ke slice Log.

- Metode ScheduleMeeting dan RespondRejection pada leavetest.Store memenuhi interface Store di package application.
- Pemanggilan ScheduleMeeting dan RespondRejection memperbarui field permintaan di Saved dan mencatat log event dengan trace yang sesuai ('LV-029' dan 'LV-031').

```go
func (s *Store) ScheduleMeeting(_ context.Context, id, actorID, trace string, meetingDate, now time.Time) error {
	r, ok := s.Saved[id]
	if !ok || r.Status != domain.StatusRejected || r.MeetingDate != nil {
		return domain.ErrNotFoundOrInvalidState
	}
	r.MeetingDate = &meetingDate
	r.MeetingScheduledAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RespondRejection(_ context.Context, id, actorID, trace, response string, now time.Time) error {
	r, ok := s.Saved[id]
	if !ok || r.Status != domain.StatusRejected || r.RejectionResponse != "" {
		return domain.ErrNotFoundOrInvalidState
	}
	r.RejectionResponse = response
	r.RejectionRespondedAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go

Tambah unit test validasi domain CanScheduleMeeting dan CanRespondRejection

Tambahkan fungsi uji TestCanScheduleMeeting dan TestCanRespondRejection untuk menguji validasi aturan bisnis LV-029 (hanya manajer peninjau yang dapat menjadwalkan pembicaraan, tanggal pembicaraan tidak boleh masa lalu, dan maksimal 7 hari setelah penolakan) serta LV-031 (hanya karyawan pemohon yang dapat menanggapi, tidak boleh kosong, dan maksimal 500 karakter).

- TestCanScheduleMeeting memvalidasi keberhasilan tanggal dalam 7 hari dan kegagalan jika tanggal lampau atau melebihi 7 hari.
- TestCanRespondRejection memvalidasi keberhasilan respons valid dan penolakan jika kosong atau melebihi 500 karakter.

```go
func TestCanScheduleMeeting(t *testing.T) {
	req := LeaveRequest{
		ID: "r1", Status: StatusRejected, EmployeeID: "e-rina", ReviewerID: "e-budi",
		DecidedAt: &now,
	}
	t.Run("success within 7 days", func(t *testing.T) {
		err := req.CanScheduleMeeting(budi, now.AddDate(0, 0, 5), now)
		if err != nil { t.Fatalf("unexpected error: %v", err) }
	})
	t.Run("rejects if past now", func(t *testing.T) {
		err := req.CanScheduleMeeting(budi, now.Add(-time.Hour), now)
		if !errors.Is(err, ErrMeetingDatePast) { t.Fatalf("want ErrMeetingDatePast, got %v", err) }
	})
	t.Run("rejects after 7 days", func(t *testing.T) {
		err := req.CanScheduleMeeting(budi, now.AddDate(0, 0, 8), now)
		if !errors.Is(err, ErrMeetingTooLate) { t.Fatalf("want ErrMeetingTooLate, got %v", err) }
	})
}

func TestCanRespondRejection(t *testing.T) {
	req := LeaveRequest{ID: "r1", Status: StatusRejected, EmployeeID: "e-rina"}
	t.Run("success", func(t *testing.T) {
		err := req.CanRespondRejection(rina, "Baik, saya mengerti.")
		if err != nil { t.Fatalf("unexpected error: %v", err) }
	})
	t.Run("too long", func(t *testing.T) {
		long := strings.Repeat("a", MaxRejectionResponseLength+1)
		err := req.CanRespondRejection(rina, long)
		if !errors.Is(err, ErrResponseTooLong) { t.Fatalf("want ErrResponseTooLong, got %v", err) }
	})
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go

Tambah unit test service ScheduleMeeting dan RespondRejection

Tambahkan unit test TestScheduleMeeting dan TestRespondRejection pada service_test.go. Uji bahwa ScheduleMeeting dan RespondRejection berhasil mencatat event trace masing-masing 'LV-029' dan 'LV-031' ke dalam store.Log serta memperbarui state permintaan.

- Panggilan s.ScheduleMeeting berhasil dan menambahkan log dengan trace 'LV-029'.
- Panggilan s.RespondRejection berhasil dan menambahkan log dengan trace 'LV-031'.

```go
func TestScheduleMeetingAndRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", Status: domain.StatusRejected, EmployeeID: "e-rina", ReviewerID: "e-budi",
		DecidedAt: &decidedAt,
	}

	err := s.ScheduleMeeting(context.Background(), "e-budi", "r1", ScheduleMeetingInput{
		MeetingDate: "2026-11-15T10:00:00Z",
	})
	if err != nil { t.Fatalf("schedule meeting: %v", err) }

	err = s.RespondRejection(context.Background(), "e-rina", "r1", RespondRejectionInput{
		Response: "Terima kasih atas infonya.",
	})
	if err != nil { t.Fatalf("respond rejection: %v", err) }

	if len(store.Log) != 2 || store.Log[0].Trace != domain.TraceScheduleMeeting || store.Log[1].Trace != domain.TraceRespondRejection {
		t.Fatalf("unexpected store events log: %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambah endpoint test untuk schedule-meeting dan respond-rejection

Tambahkan fungsi test TestScheduleMeetingHTTP dan TestRespondRejectionHTTP di handler_test.go. Uji pemanggilan HTTP POST ke endpoint /api/v1/leave-requests/{id}/schedule-meeting (LV-029) dan /api/v1/leave-requests/{id}/respond-rejection (LV-031), memastikan response code 200 OK dan format JSON yang valid.

- Request POST ke /api/v1/leave-requests/{id}/schedule-meeting dengan payload valid menghasilkan HTTP 200.
- Request POST ke /api/v1/leave-requests/{id}/respond-rejection dengan payload valid menghasilkan HTTP 200.

```go
func TestScheduleMeetingAndRespondRejectionHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	now := time.Now().UTC()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", Status: domain.StatusRejected, EmployeeID: "e-rina", ReviewerID: "e-budi",
		DecidedAt: &now,
	}

	meetingPayload := `{"meeting_date":"` + now.AddDate(0, 0, 3).Format(time.RFC3339) + `"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-meeting", "e-budi", meetingPayload)
	if code != http.StatusOK {
		t.Fatalf("schedule-meeting: %d %v", code, body)
	}

	respPayload := `{"response":"Baik, saya terima keputusannya."}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", respPayload)
	if code != http.StatusOK {
		t.Fatalf("respond-rejection: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go

Tambah integrasi database test untuk ScheduleMeeting dan RespondRejection

Tambahkan pengujian fungsi TestScheduleMeetingAndRespondRejection di store_test.go. Uji bahwa metode ScheduleMeeting dan RespondRejection pada adapter postgres berhasil menyimpan data ke kolom meeting_date, meeting_scheduled_at, rejection_response, rejection_responded_at, dan menulis event 'LV-029' serta 'LV-031' ke tabel leave_events.

- ScheduleMeeting dan RespondRejection berhasil mengeksekusi update dan menyimpan catatan di tabel leave_events.
- Store.Request memuat kembali data meeting_date dan rejection_response yang baru disimpan.

```go
func TestScheduleMeetingAndRespondRejectionStore(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, now.AddDate(0, 0, 7), now.AddDate(0, 0, 9), "Cuti", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	rejected, _ := domain.Decide(created, budi, domain.DecisionReject, "Tidak bisa", now.Add(time.Hour))
	_ = store.SaveDecision(ctx, rejected, domain.TraceReject)

	meetingTime := now.AddDate(0, 0, 3)
	if err := store.ScheduleMeeting(ctx, created.ID, budi.ID, domain.TraceScheduleMeeting, meetingTime, now.Add(2*time.Hour)); err != nil {
		t.Fatalf("ScheduleMeeting: %v", err)
	}
	if err := store.RespondRejection(ctx, created.ID, rina.ID, domain.TraceRespondRejection, "Siap rapat", now.Add(3*time.Hour)); err != nil {
		t.Fatalf("RespondRejection: %v", err)
	}

	updated, _ := store.Request(ctx, created.ID)
	if updated.MeetingDate == nil || updated.RejectionResponse != "Siap rapat" {
		t.Fatalf("data not persisted properly: %+v", updated)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts

Tambah unit test untuk pemanggilan API scheduleMeeting dan respondRejection

Tambahkan test suite di api.test.ts untuk menguji pemanggilan fungsi scheduleMeeting dan respondRejection. Verifikasi bahwa request dikirim ke endpoint URL yang benar, menggunakan metode POST, menyertakan header X-Actor-Id, dan payload JSON yang sesuai.

- Fungsi scheduleMeeting memanggil endpoint /api/v1/leave-requests/{id}/schedule-meeting dengan POST dan header X-Actor-Id.
- Fungsi respondRejection memanggil endpoint /api/v1/leave-requests/{id}/respond-rejection dengan POST dan header X-Actor-Id.

```tsx
import { scheduleMeeting, respondRejection } from "./api";

it("calls scheduleMeeting with correct endpoint, headers, and body", async () => {
  const fetchMock = reply(200, { message: "meeting scheduled" });
  await scheduleMeeting("e-budi", "r1", "2026-11-15T10:00:00Z");

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/schedule-meeting");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  expect(JSON.parse(init.body as string)).toEqual({ meeting_date: "2026-11-15T10:00:00Z" });
});

it("calls respondRejection with correct endpoint, headers, and body", async () => {
  const fetchMock = reply(200, { message: "rejection responded" });
  await respondRejection("e-rina", "r1", "Tanggapan saya");

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/respond-rejection");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body as string)).toEqual({ response: "Tanggapan saya" });
});
```

## S17 [test] CREATE frontend/features/leave/leave-followup.test.tsx

Tambah unit test interaksi UI untuk ScheduleMeetingForm dan RespondRejectionForm

Buat file pengujian baru frontend/features/leave/leave-followup.test.tsx untuk memvalidasi interaksi formulir tindak lanjut pada LeaveList. Uji bahwa form jadwal pertemuan (LV-029) memanggil api.scheduleMeeting dan form tanggapan penolakan (LV-031) memvalidasi batas teks serta memanggil api.respondRejection.

- LeaveList menampilkan formulir penjadwalan pembicaraan untuk akun manajer dan memanggil api.scheduleMeeting saat disimpan.
- LeaveList menampilkan formulir tanggapan penolakan untuk karyawan pemohon dan memanggil api.respondRejection saat disimpan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveList } from "./leave-list";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employee_id: "e-rina",
  employee_name: "Rina",
  start_date: "2026-11-17",
  end_date: "2026-11-19",
  days: 3,
  reason: "Cuti",
  status: "REJECTED",
  review_note: "Beban kerja tinggi",
  created_at: "2026-11-10T09:00:00Z",
  decided_at: "2026-11-10T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveList followup forms", () => {
  it("renders schedule meeting form for manager and submits date", async () => {
    const spy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue();
    render(<LeaveList title="Semua" requests={[rejectedReq]} showEmployee isManager actorId="e-budi" onActionSuccess={vi.fn()} />);

    const dateInput = screen.getByLabelText(/pembicaraan/i);
    await userEvent.type(dateInput, "2026-11-14");
    await userEvent.click(screen.getByRole("button", { name: /jadwalkan/i }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r1", expect.stringContaining("2026-11-14"));
  });

  it("renders respond rejection form for employee and submits response", async () => {
    const spy = vi.spyOn(api, "respondRejection").mockResolvedValue();
    render(<LeaveList title="Permintaan saya" requests={[rejectedReq]} showEmployee={false} isManager={false} actorId="e-rina" onActionSuccess={vi.fn()} />);

    const textInput = screen.getByPlaceholderText(/tulis tanggapan/i);
    await userEvent.type(textInput, "Baik pak, saya pahami.");
    await userEvent.click(screen.getByRole("button", { name: /kirim tanggapan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Baik pak, saya pahami.");
  });
});
```

## Risiko

- Apakah proses join GW-LV-LANJUTAN-JOIN memblokir status akhir jika karyawan memilih untuk tidak memberikan tanggapan atau atasan tidak menjadwalkan pembicaraan?
- Apakah jadwal pembicaraan (LV-029) dan tanggapan penolakan (LV-031) memiliki batasan urutan eksekusi satu sama lain?
- BPMN memiliki join gateway paralel (GW-LV-LANJUTAN-JOIN) setelah penolakan, namun tidak mendefinisikan batas waktu (deadline/timeout) jika salah satu pihak (misal karyawan atau atasan) tidak pernah menjadwalkan pembicaraan atau merespons penolakan.
- BPMN tidak menjelaskan apakah penjadwalan pembicaraan atau pengisian tanggapan penolakan bersifat wajib sebelum pengajuan cuti dianggap selesai (LV-END) atau status tetap REJECTED.
- BPMN mendefinisikan parallel gateway (GW-LV-LANJUTAN-SPLIT) yang menjalankan LV-004, LV-029, dan LV-031 secara simultan, namun tidak merinci apakah status pengajuan cuti secara keseluruhan tetap 'REJECTED' atau ada sub-state baru sebelum penggabungan ke GW-LV-LANJUTAN-JOIN.
- Diagram BPMN memiliki parallel gateway join (GW-LV-LANJUTAN-JOIN) setelah penolakan, namun tidak merinci apakah status akhir pengajuan cuti harus tetap 'REJECTED' atau berubah menjadi status lain setelah pembicaraan dijadwalkan dan tanggapan dikirim.
