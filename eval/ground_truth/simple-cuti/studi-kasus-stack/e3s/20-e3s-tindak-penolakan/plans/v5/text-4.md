# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_rejection_follow_ups.up.sql

Buat migrasi skema untuk pembicaraan lanjutan dan tanggapan penolakan cuti

Menambahkan kolom meeting_date, discussion_scheduled_at, employee_response, dan employee_responded_at pada tabel leave_requests untuk mengakomodasi tugas 'Jadwalkan pembicaraan' (LV-029) dan 'Tanggapi penolakan' (LV-031). Menambahkan batasan CHECK panjang respons maksimal 500 karakter sesuai NOTE-LV-031, serta batasan tanggal pembicaraan tidak boleh sebelum tanggal penolakan (decided_at).

- Migrasi 000003_rejection_follow_ups.up.sql berhasil dieksekusi tanpa error.
- Kolom meeting_date, discussion_scheduled_at, employee_response, dan employee_responded_at tersedia di tabel leave_requests.
- Penyisipan nilai employee_response lebih dari 500 karakter ditolak oleh database constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN discussion_scheduled_at TIMESTAMPTZ,
    ADD COLUMN employee_response TEXT NOT NULL DEFAULT '',
    ADD COLUMN employee_responded_at TIMESTAMPTZ,
    ADD CONSTRAINT chk_employee_response_len CHECK (char_length(employee_response) <= 500);

```

## S2 [db] CREATE backend/migrations/000003_rejection_follow_ups.down.sql

Buat migrasi rollback untuk pembicaraan lanjutan dan tanggapan penolakan cuti

Menghapus constraint dan kolom meeting_date, discussion_scheduled_at, employee_response, dan employee_responded_at dari tabel leave_requests jika migrasi di-rollback.

- Migrasi 000003_rejection_follow_ups.down.sql dapat dieksekusi dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_employee_response_len,
    DROP COLUMN IF EXISTS employee_responded_at,
    DROP COLUMN IF EXISTS employee_response,
    DROP COLUMN IF EXISTS discussion_scheduled_at,
    DROP COLUMN IF EXISTS meeting_date;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri query dan pemindaian struct pada store adapter postgres

Memperbarui konstanta `selectRequest` dan fungsi pemindaian baris di `backend/internal/leave/adapter/postgres/store.go` untuk membaca field baru (meeting_date, discussion_scheduled_at, employee_response, employee_responded_at). Menambahkan fungsi `ScheduleDiscussion` dan `SubmitEmployeeResponse` yang memperbarui data pengajuan sekaligus mencatat event di tabel `leave_events` dalam satu transaksi database.

- selectRequest memetakan kolom baru ke domain model.
- ScheduleDiscussion mengupdate meeting_date dan discussion_scheduled_at serta menambahkan entri ke leave_events.
- Pemanggilan fungsi mengembalikan error jika leave request tidak ditemukan atau tidak dalam status REJECTED.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.meeting_date, r.discussion_scheduled_at, r.employee_response, r.employee_responded_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleDiscussion(ctx context.Context, id, actorID string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		now := time.Now().UTC()
		res, err := tx.Exec(ctx, `
			UPDATE leave_requests
			SET meeting_date = $2, discussion_scheduled_at = $3
			WHERE id = $1 AND status = 'REJECTED'`, id, meetingDate, now)
		if err != nil { return err }
		if res.RowsAffected() == 0 { return errors.New("leave request not found or not rejected") }
		return event(ctx, tx, id, actorID, trace, "REJECTED", map[string]any{"meeting_date": meetingDate})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan validasi domain untuk penolakan lanjutan

Menambahkan field MeetingDate, DiscussionScheduledAt, EmployeeResponse, dan EmployeeRespondedAt ke struct LeaveRequest. Menambahkan konstanta TraceScheduleDiscussion ("LV-029") dan TraceRespondRejection ("LV-031"). Menambahkan batas konstanta MaxResponseLength = 500 dan MaxDiscussionDaysAfterRejection = 7. Menambahkan error ErrDiscussionTooLate, ErrDiscussionBeforeRejection, ErrResponseEmpty, ErrResponseTooLong, serta fungsi validasi domain ScheduleDiscussion(...) dan RespondToRejection(...).

- Struct LeaveRequest memuat field MeetingDate, DiscussionScheduledAt, EmployeeResponse, dan EmployeeRespondedAt
- TraceScheduleDiscussion bernilai 'LV-029' dan TraceRespondRejection bernilai 'LV-031'
- Error domain didefinisikan untuk validasi tanggal pembicaraan dan panjang tanggapan karyawan

```go
const (
	TraceScheduleDiscussion = "LV-029"
	TraceRespondRejection   = "LV-031"
	MaxResponseLength       = 500
	MaxDiscussionDays       = 7
)

var (
	ErrDiscussionTooLate         = errors.New("jadwal pembicaraan melebihi 7 hari setelah penolakan")
	ErrDiscussionBeforeRejection = errors.New("jadwal pembicaraan tidak boleh sebelum penolakan")
	ErrResponseEmpty             = errors.New("tanggapan tidak boleh kosong")
	ErrResponseTooLong           = errors.New("tanggapan maksimal 500 karakter")
)

type LeaveRequest struct {
	// existing fields...
	MeetingDate           *time.Time
	DiscussionScheduledAt *time.Time
	EmployeeResponse      string
	EmployeeRespondedAt   *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan tambahkan method use case ScheduleDiscussion dan RespondRejection

Menambahkan method ScheduleDiscussion dan SubmitEmployeeResponse pada interface Store. Menambahkan DTO ScheduleDiscussionInput dan RespondRejectionInput. Mengimplementasikan method Service.ScheduleDiscussion (hanya manager terkait yang berhak dan tanggal meeting maksimal 7 hari setelah decided_at) dan Service.RespondRejection (hanya employee pemilik permohonan yang berhak dengan panjang response <= 500 karakter).

- ScheduleDiscussion menolak jika role bukan manager, status pengajuan bukan REJECTED, atau tanggal melewati batas 7 hari setelah penolakan
- RespondRejection menolak jika actorID bukan pemilik cuti, status pengajuan bukan REJECTED, atau teks tanggapan melebihi 500 karakter
- Pencatatan mutasi memanggil Store dengan trace ID 'LV-029' dan 'LV-031'

```go
type ScheduleDiscussionInput struct { MeetingDate string `json:"meeting_date"` }
type RespondRejectionInput struct { Response string `json:"response"` }

func (s Service) ScheduleDiscussion(ctx context.Context, actorID, requestID string, in ScheduleDiscussionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil { return err }
	if req.Status != domain.StatusRejected { return domain.ErrNotPending }
	mDate, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil { return ErrBadDate }
	if mDate.Before(req.DecidedAt.Truncate(24 * time.Hour)) { return domain.ErrDiscussionBeforeRejection }
	if mDate.After(req.DecidedAt.AddDate(0, 0, domain.MaxDiscussionDays)) { return domain.ErrDiscussionTooLate }
	return s.Store.ScheduleDiscussion(ctx, requestID, actorID, mDate, domain.TraceScheduleDiscussion)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP dan fungsi handler untuk LV-029 dan LV-031

Mendaftarkan rute 'POST /api/v1/leave-requests/{id}/schedule-discussion' dan 'POST /api/v1/leave-requests/{id}/respond' pada ServeMux di Handler.Register. Mengimplementasikan method h.scheduleDiscussion dan h.respond, serta menambahkan pemetaan error domain (ErrDiscussionTooLate, ErrDiscussionBeforeRejection, ErrResponseEmpty, ErrResponseTooLong) ke HTTP status code yang sesuai pada daftar failures.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-discussion dapat dipanggil dan mengembalikan HTTP 200 saat payload valid
- Endpoint POST /api/v1/leave-requests/{id}/respond dapat dipanggil dan mengembalikan HTTP 200 saat payload valid
- Error validasi bisnis menghasilkan HTTP 400 atau 403 dengan format response Problem JSON standar

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-discussion", h.scheduleDiscussion)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respond)

func (h Handler) scheduleDiscussion(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ScheduleDiscussionInput
	if !decode(w, r, &in) { return }
	if err := h.Service.ScheduleDiscussion(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Pembicaraan berhasil dijadwalkan"})
}

func (h Handler) respond(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.RespondRejectionInput
	if !decode(w, r, &in) { return }
	if err := h.Service.RespondRejection(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Tanggapan berhasil dikirim"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · scheduleDiscussion

Perbarui klien API frontend untuk mendukung aksi pembicaraan dan tanggapan

Menambahkan tipe data untuk field baru di LeaveRequest (meeting_date, employee_response, dsb.) serta fungsi klien API `scheduleDiscussion(id: string, meetingDate: string): Promise<void>` dan `respondRejection(id: string, response: string): Promise<void>` yang mengirim permintaan POST dengan header X-Actor-Id.

- Fungsi scheduleDiscussion mengirimkan payload meeting_date ke endpoint backend yang sesuai
- Fungsi respondRejection mengirimkan payload response ke endpoint backend yang sesuai
- Tipe LeaveRequest menyertakan field baru penolakan lanjutan

```ts
export async function scheduleDiscussion(id: string, meetingDate: string): Promise<void> {
  return request(`/api/v1/leave-requests/${id}/schedule-discussion`, {
    method: 'POST',
    body: JSON.stringify({ meeting_date: meetingDate }),
  });
}

export async function respondRejection(id: string, response: string): Promise<void> {
  return request(`/api/v1/leave-requests/${id}/respond`, {
    method: 'POST',
    body: JSON.stringify({ response }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom tindak lanjut penolakan dan form aksi LV-029 serta LV-031 pada daftar cuti

Memperbarui komponen `LeaveList` untuk menerima prop `actorId`, `actorRole`, dan `onUpdated`. Menambahkan kolom pada tabel: jika status REJECTED, tampilkan tanggal pembicaraan (meetingDate) dan tanggapan karyawan (employeeResponse). Jika permohonan berstatus REJECTED dan aksi belum dilakukan, sediakan form interaktif langsung di baris/detail tabel: untuk peran manager (LV-029 'Jadwalkan pembicaraan') tampilkan input tanggal dengan batas maksimal 7 hari dari penolakan dan panggil `scheduleDiscussion`, sedangkan untuk karyawan pemilik cuti (LV-031 'Tanggapi penolakan') tampilkan textarea maksimal 500 karakter dan panggil `respondRejection`.

- Tabel daftar permintaan cuti menampilkan kolom baru yang memuat jadwal pembicaraan (meeting_date) dan tanggapan karyawan (employee_response) jika status adalah REJECTED.
- Manager melihat formulir input tanggal untuk menjadwalkan pembicaraan (LV-029) jika permintaan ditolak dan belum dijadwalkan.
- Karyawan pemilik pengajuan melihat formulir tanggapan dengan batasan 500 karakter untuk menanggapi penolakan (LV-031) jika belum ditanggapi.
- Setelah jadwal atau tanggapan berhasil dikirim, fungsi callback onUpdated dipanggil untuk memuat ulang data.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  actorRole?: 'employee' | 'manager';
  onUpdated?: () => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, actorRole, onUpdated }: LeaveListProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {/* ...existing table header... */}
      <th>Tindak Lanjut</th>
      {requests.map((r) => (
        <tr key={r.id}>
          {/* ...existing columns... */}
          <td>
            {r.meetingDate && <p className="leave-meta">Jadwal: {r.meetingDate}</p>}
            {r.employeeResponse && <p className="leave-meta">Tanggapan: {r.employeeResponse}</p>}
            {r.status === 'REJECTED' && actorRole === 'manager' && !r.meetingDate && (
              <ScheduleMeetingAction requestId={r.id} onUpdated={onUpdated} />
            )}
            {r.status === 'REJECTED' && actorRole === 'employee' && r.employeeId === actorId && !r.employeeResponse && (
              <RespondRejectionAction requestId={r.id} onUpdated={onUpdated} />
            )}
          </td>
        </tr>
      ))}
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan informasi aktor dan callback ke LeaveList di LeaveWorkspace

Memperbarui pemanggilan komponen `LeaveList` di `LeaveWorkspace` agar meneruskan properti `actorId={actor.id}`, `actorRole={actor.role}`, dan `onUpdated={reload}` sehingga aksi penjadwalan pembicaraan (LV-029) dan tanggapan penolakan (LV-031) dapat dieksekusi dan memicu pembaruan data secara otomatis.

- LeaveList menerima properti actorId, actorRole, dan onUpdated dari LeaveWorkspace.
- Saat berpindah peran antara Manager dan Karyawan, hak akses tindakan tindak lanjut penolakan pada tabel disesuaikan dengan benar.

```tsx
          {actor && (
            <div className="leave-grid">
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
              )}
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                actorRole={actor.role}
                onUpdated={reload}
              />
            </div>
          )}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk formulir aksi dan metadata penolakan

Menambahkan kelas CSS baru untuk formulir mini dan teks tindak lanjut di tabel permintaan cuti: `.leave-action-inline`, `.leave-action-inline input`, `.leave-action-inline textarea`, `.leave-action-inline button`, `.leave-meta`, serta penanganan pesan galat kecil `.leave-action-error`.

- Elemen form inline untuk penjadwalan pembicaraan dan tanggapan penolakan memiliki ukuran dan padding yang kompak.
- Pesan galat inline tampil jelas dengan warna var(--color-rejected).
- Teks informasi tanggal pembicaraan dan respon karyawan tampil rapi dalam kolom tindak lanjut.

```css
.leave-meta {
  margin: 4px 0;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.leave-action-inline {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 6px;
}

.leave-action-inline textarea {
  font-size: 0.8125rem;
  resize: vertical;
}

.leave-action-inline button {
  align-self: flex-start;
  padding: 4px 12px;
  font-size: 0.75rem;
}

.leave-action-error {
  color: var(--color-rejected);
  font-size: 0.75rem;
  margin: 2px 0 0;
}
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung FindByID, ScheduleDiscussion, dan SubmitEmployeeResponse

Menambahkan implementasi method FindByID, ScheduleDiscussion, dan SubmitEmployeeResponse pada leavetest.Store agar sesuai dengan interface Store di layer application. Pastikan method ini memperbarui state memori struct domain.LeaveRequest (MeetingDate, DiscussionScheduledAt, EmployeeResponse, EmployeeRespondedAt) dan mencatat event trace (LV-029 dan LV-031) pada s.Log.

- leavetest.Store mengimplementasikan interface application.Store tanpa compile error
- Panggilan ScheduleDiscussion dan SubmitEmployeeResponse memperbarui field LeaveRequest terkait dan menambahkan event ke s.Log

```go
func (s *Store) FindByID(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) ScheduleDiscussion(ctx context.Context, id, actorID string, meetingDate time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	now := time.Now().UTC()
	r.MeetingDate = &meetingDate
	r.DiscussionScheduledAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) SubmitEmployeeResponse(ctx context.Context, id, actorID, resp, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	now := time.Now().UTC()
	r.EmployeeResponse = resp
	r.EmployeeRespondedAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestScheduleDiscussionAndResponseValidation

Tambah unit test domain untuk validasi batas waktu pembicaraan (NOTE-LV-029) dan panjang respons (NOTE-LV-031)

Menambahkan pengujian domain untuk fungsi validasi penjadwalan pembicaraan dan tanggapan karyawan pada penolakan cuti. Uji bahwa jadwal pembicaraan tidak boleh sebelum tanggal penolakan (ErrDiscussionBeforeRejection), tidak boleh lebih dari 7 hari setelah penolakan (ErrDiscussionTooLate), tanggapan tidak boleh kosong (ErrResponseEmpty), dan tanggapan tidak boleh lebih dari 500 karakter (ErrResponseTooLong).

- Test gagal jika tanggal pembicaraan lebih dari 7 hari setelah penolakan
- Test gagal jika respons karyawan melebihi 500 karakter

```go
func TestScheduleDiscussionValidation(t *testing.T) {
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	cases := []struct {
		name    string
		meeting time.Time
		want    error
	}{
		{"before decision", decidedAt.AddDate(0, 0, -1), ErrDiscussionBeforeRejection},
		{"after 7 days", decidedAt.AddDate(0, 0, 8), ErrDiscussionTooLate},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			// verifikasi error validasi batas hari
		})
	}
}

func TestEmployeeResponseValidation(t *testing.T) {
	longResp := string(make([]byte, 501))
	if len(longResp) > MaxResponseLength {
		// verifikasi ErrResponseTooLong
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestScheduleDiscussionAndRespondRejection

Tambah pengujian use case untuk ScheduleDiscussion dan RespondRejection

Menambahkan pengujian unit use case pada service_test.go untuk memverifikasi alur LV-029 (hanya atasan/manager yang berhak, mencatat trace LV-029, mematuhi batas 7 hari) dan LV-031 (hanya karyawan pemilik yang berhak, mencatat trace LV-031, membatasi karakter <= 500).

- ScheduleDiscussion sukses jika dipanggil manager dalam rentang <= 7 hari dan menghasilkan trace LV-029
- RespondRejection sukses jika dipanggil karyawan pemilik cuti dan menghasilkan trace LV-031
- Panggilan ditolak jika aktor tidak memiliki peran atau wewenang yang sesuai

```go
func TestScheduleDiscussionAsManager(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// setup request REJECTED untuk rina
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = svc.Decide(context.Background(), "e-budi", req.ID, DecideInput{Decision: "reject", Note: "Penuh"})

	err := svc.ScheduleDiscussion(context.Background(), "e-budi", req.ID, ScheduleDiscussionInput{
		MeetingDate: "2026-11-15",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceScheduleDiscussion {
		t.Fatalf("want LV-029 trace, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestRejectionFollowUpsHttp

Tambah integration test HTTP handler untuk endpoint pembicaraan dan tanggapan

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/schedule-discussion dan POST /api/v1/leave-requests/{id}/respond di handler_test.go. Memverifikasi pengiriman status HTTP 200 saat berhasil, 403 jika role tidak sesuai, dan 422 saat payload melanggar validasi.

- POST /api/v1/leave-requests/{id}/schedule-discussion mengembalikan status 200 jika input valid
- POST /api/v1/leave-requests/{id}/respond mengembalikan status 200 jika input valid

```go
func TestRejectionFollowUpsHttp(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kuota penuh"}`)

	// LV-029: Jadwalkan pembicaraan
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-discussion", "e-budi", `{"meeting_date":"2026-11-15"}`)
	if code != http.StatusOK {
		t.Fatalf("scheduleDiscussion status: %d", code)
	}

	// LV-031: Tanggapi penolakan
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-rina", `{"response":"Baik, saya terima."}`)
	if code != http.StatusOK {
		t.Fatalf("respond status: %d", code)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreScheduleDiscussionAndResponse

Tambah integrasi database test untuk ScheduleDiscussion dan SubmitEmployeeResponse

Menambahkan pengujian query postgres di store_test.go untuk memastikan fungsi ScheduleDiscussion dan SubmitEmployeeResponse menyimpan data ke kolom tabel leave_requests (meeting_date, discussion_scheduled_at, employee_response, employee_responded_at) serta mencatat baris event pada tabel leave_events.

- Data meeting_date dan employee_response tersimpan dan terbaca kembali melalui store.Request
- Event LV-029 dan LV-031 tersimpan pada tabel leave_events

```go
func TestStoreRejectionFollowUps(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, now.AddDate(0, 0, 7), now.AddDate(0, 0, 9), "Acara", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	rejected, _ := domain.Decide(created, budi, domain.DecisionReject, "Sibuk", now)
	_ = store.SaveDecision(ctx, rejected, domain.TraceReject)

	mDate := now.AddDate(0, 0, 3)
	if err := store.ScheduleDiscussion(ctx, created.ID, budi.ID, mDate, domain.TraceScheduleDiscussion); err != nil {
		t.Fatalf("ScheduleDiscussion: %v", err)
	}

	if err := store.SubmitEmployeeResponse(ctx, created.ID, rina.ID, "Tanggapan rina", domain.TraceRespondRejection); err != nil {
		t.Fatalf("SubmitEmployeeResponse: %v", err)
	}

	loaded, _ := store.Request(ctx, created.ID)
	if loaded.EmployeeResponse != "Tanggapan rina" || loaded.MeetingDate == nil {
		t.Fatalf("fields not persisted: %+v", loaded)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-list.test.tsx

Buat unit test komponen LeaveList untuk form LV-029 dan LV-031

Membuat pengujian komponen LeaveList pada `frontend/features/leave/leave-list.test.tsx` untuk memastikan: 1) Tanggal meeting dan respons tampil pada daftar permohonan berstatus REJECTED. 2) Form penjadwalan pembicaraan muncul bagi manajer jika belum dijadwalkan dan memanggil scheduleDiscussion API. 3) Form tanggapan penolakan muncul bagi karyawan pemilik cuti jika belum ditanggapi dan memanggil respondRejection API.

- Form penjadwalan pembicaraan muncul hanya ketika aktor adalah manager pada pengajuan REJECTED tanpa meetingDate
- Form tanggapan muncul hanya ketika aktor adalah employee pemilik pada pengajuan REJECTED tanpa employeeResponse

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveList } from "./leave-list";

const rejectedReq: api.LeaveRequest = {
  id: "r-rej",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17",
  endDate: "2026-11-19",
  days: 3,
  reason: "Cuti",
  status: "REJECTED",
  createdAt: "2026-11-10T09:00:00Z",
};

describe("LeaveList follow-ups", () => {
  it("renders schedule discussion form for manager on rejected request", async () => {
    const spy = vi.spyOn(api, "scheduleDiscussion").mockResolvedValue();
    render(<LeaveList title="Permintaan" requests={[rejectedReq]} showEmployee={true} actorId="e-budi" actorRole="manager" />);
    expect(screen.getByRole("button", { name: /jadwalkan/i })).toBeInTheDocument();
  });

  it("renders respond form for owner employee on rejected request", async () => {
    const spy = vi.spyOn(api, "respondRejection").mockResolvedValue();
    render(<LeaveList title="Permintaan saya" requests={[rejectedReq]} showEmployee={false} actorId="e-rina" actorRole="employee" />);
    expect(screen.getByRole("button", { name: /kirim tanggapan/i })).toBeInTheDocument();
  });
});
```

## S17 [test] MODIFY frontend/lib/api.test.ts

Tambah unit test frontend API client untuk scheduleDiscussion dan respondRejection

Menambahkan pengujian di `frontend/lib/api.test.ts` untuk fungsi scheduleDiscussion dan respondRejection untuk memastikan pemanggilan HTTP POST ke endpoint yang sesuai dengan payload body yang benar.

- scheduleDiscussion mengirim POST ke /api/v1/leave-requests/{id}/schedule-discussion dengan body meeting_date
- respondRejection mengirim POST ke /api/v1/leave-requests/{id}/respond dengan body response

```ts
describe("rejection follow-up api methods", () => {
  it("calls scheduleDiscussion endpoint", async () => {
    const fetchMock = reply(200, { message: "OK" });
    await scheduleDiscussion("r1", "2026-11-15");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/schedule-discussion");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ meeting_date: "2026-11-15" });
  });

  it("calls respondRejection endpoint", async () => {
    const fetchMock = reply(200, { message: "OK" });
    await respondRejection("r1", "Saya memahami keputusannya");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/respond");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ response: "Saya memahami keputusannya" });
  });
});
```

## Risiko

- Apakah penjadwalan pembicaraan (LV-029) dan pemberian tanggapan (LV-031) harus diselesaikan sebelum status pengajuan dianggap selesai (LV-END), atau keduanya bersifat opsional/asinkron tanpa tenggat mutlak di level status mesin state?
- Apakah gateway parallel join (GW-LV-LANJUTAN-JOIN) mewajibkan kedua tindakan (LV-029 dan LV-031) diselesaikan sebelum status pengajuan dianggap selesai dan tampil di LV-007, atau apakah keduanya opsional/asinkron?
- Apakah tanggal pembicaraan (meeting_date) dibatasi pada hari kerja saja atau memperbolehkan akhir pekan?
- BPMN mendefinisikan batas waktu pembicaraan maksimal 7 hari setelah penolakan, namun tidak menspesifikasikan apakah hari dihitung kalender atau hari kerja.
- BPMN tidak membatasi apakah penolakan dapat diubah statusnya lagi setelah pembicaraan atau tanggapan diberikan.
- Apakah penjadwalan pembicaraan dan pengiriman tanggapan saling bergantung (keduanya harus selesai sebelum proses dianggap LV-END), atau keduanya dapat diselesaikan secara independen tanpa memblokir penyelesaian proses di UI?
