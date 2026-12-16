# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_rejection_followups.up.sql

Buat migrasi skema tabel untuk penjadwalan pembicaraan dan tanggapan penolakan cuti

Menambahkan kolom atau tabel tindak lanjut penolakan cuti: menambahkan tabel pembicaraan (meeting) dan tanggapan karyawan pada cuti yang ditolak sesuai aktivitas LV-029 dan LV-031. Kolom meeting_date dengan validasi tanggal, serta rejection_response paling banyak 500 karakter dengan referensi ke request_id dan actor_id. Alternatifnya, tambahkan kolom pada tabel leave_requests: meeting_date TIMESTAMPTZ, rejection_response TEXT CHECK (char_length(rejection_response) <= 500).

- Migrasi 000003_rejection_followups.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Kolom meeting_date dan rejection_response berhasil ditambahkan ke tabel leave_requests.
- Constraint panjang karakter rejection_response maksimal 500 karakter diterapkan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date TIMESTAMPTZ,
    ADD COLUMN rejection_response TEXT CHECK (char_length(rejection_response) <= 500);

```

## S2 [db] CREATE backend/migrations/000003_rejection_followups.down.sql

Buat migrasi rollback untuk tindak lanjut penolakan cuti

Menghapus kolom meeting_date dan rejection_response dari tabel leave_requests ketika migrasi di-rollback.

- Migrasi 000003_rejection_followups.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS meeting_date,
    DROP COLUMN IF EXISTS rejection_response;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi Store untuk mendukung data jadwal pembicaraan dan tanggapan

Perbarui konstanta selectRequest serta metode pemindaian (Scan) pada Store untuk membaca meeting_date dan rejection_response (menggunakan COALESCE / penanganan NULL). Tambahkan fungsi/metode ScheduleMeeting(ctx, id, meetingDate, actorID, trace) dan RespondRejection(ctx, id, response, actorID, trace) yang menyimpan perubahan ke leave_requests dan mencatat event ke leave_events dalam satu transaksi.

- Query selectRequest dapat membaca kolom meeting_date dan rejection_response tanpa runtime scan error.
- ScheduleMeeting memperbarui kolom meeting_date dan mencatat entry pada tabel leave_events.
- RespondRejection memperbarui kolom rejection_response dan mencatat entry pada tabel leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.meeting_date, COALESCE(r.rejection_response, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET meeting_date = $1 WHERE id = $2`, meetingDate, id)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, trace, "MEETING_SCHEDULED", meetingDate)
	})
}

func (s Store) RespondRejection(ctx context.Context, id, response, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET rejection_response = $1 WHERE id = $2`, response, id)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, trace, "REJECTION_RESPONDED", response)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan logika validasi domain untuk tindak lanjut penolakan

Tambahkan konstanta trace BPMN `TraceScheduleMeeting = "LV-029"` dan `TraceRespondRejection = "LV-031"`. Tambahkan error domain baru: `ErrNotRejected`, `ErrInvalidMeetingDate`, `ErrResponseTooLong`, dan `ErrResponseRequired`. Perbarui struct `LeaveRequest` dengan field `MeetingDate *time.Time` dan `RejectionResponse string`. Buat fungsi domain `ScheduleMeeting(req LeaveRequest, manager Employee, meetingDate time.Time, now time.Time) error` yang memastikan aktor berperan manager, bukan pemohon sendiri, status cuti adalah `REJECTED`, dan `meetingDate` berada setelah waktu penolakan/saat ini serta tidak melebihi 7 hari setelah penolakan (`decided_at`). Buat fungsi domain `RespondRejection(req LeaveRequest, employee Employee, response string) error` yang memastikan aktor adalah pemohon cuti itu sendiri, status cuti adalah `REJECTED`, tanggapan tidak kosong dan panjang karakternya tidak melebihi 500 karakter.

- Jadwal pembicaraan ditolak dengan ErrForbidden jika dipanggil oleh karyawan pemohon sendiri atau non-manager.
- Jadwal pembicaraan ditolak dengan ErrNotRejected jika status pengajuan bukan REJECTED.
- Jadwal pembicaraan ditolak dengan ErrInvalidMeetingDate jika melebihi 7 hari sejak decided_at penolakan.
- Tanggapan ditolak jika bukan diajukan oleh pemohon cuti terkait.
- Tanggapan ditolak jika panjang string melebihi 500 karakter atau kosong.

```go
const (
	TraceScheduleMeeting = "LV-029"
	TraceRespondRejection = "LV-031"
)

var (
	ErrNotRejected        = errors.New("cuti belum atau tidak ditolak")
	ErrInvalidMeetingDate = errors.New("tanggal pembicaraan tidak valid")
	ErrResponseTooLong    = errors.New("tanggapan penolakan melebihi 500 karakter")
	ErrResponseRequired   = errors.New("tanggapan penolakan wajib diisi")
)

func (r LeaveRequest) CanScheduleMeeting(m Employee, meetingDate time.Time) error {
	if m.Role != RoleManager || m.ID == r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	if r.DecidedAt == nil || meetingDate.Before(*r.DecidedAt) || meetingDate.After(r.DecidedAt.AddDate(0, 0, 7)) {
		return ErrInvalidMeetingDate
	}
	return nil
}

func (r LeaveRequest) CanRespond(e Employee, resp string) error {
	if e.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	resp = strings.TrimSpace(resp)
	if resp == "" {
		return ErrResponseRequired
	}
	if len([]rune(resp)) > 500 {
		return ErrResponseTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase ScheduleMeeting dan RespondRejection pada Service

Perbarui interface `Store` di package application untuk menyertakan `ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, actorID, trace string) error` dan `RespondRejection(ctx context.Context, id, response, actorID, trace string) error`. Tambahkan struct input `ScheduleMeetingInput { MeetingDate string \`json:"meeting_date"\` }` dan `RespondRejectionInput { Response string \`json:"response"\` }`. Implementasikan `ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) error` dan `RespondRejection(ctx context.Context, actorID, requestID string, in RespondRejectionInput) error` pada `Service` yang melakukan validasi domain dan memanggil store yang bersangkutan.

- ScheduleMeeting memvalidasi input tanggal RFC3339, memanggil verifikasi domain, dan mengeksekusi s.Store.ScheduleMeeting dengan trace LV-029.
- RespondRejection memvalidasi peran actor, memanggil aturan domain, dan mengeksekusi s.Store.RespondRejection dengan trace LV-031.

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meeting_date"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, reqID string, in ScheduleMeetingInput) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil { return err }
	mDate, err := time.Parse(time.RFC3339, in.MeetingDate)
	if err != nil { return ErrBadDate }
	if err := req.CanScheduleMeeting(act, mDate); err != nil { return err }
	return s.Store.ScheduleMeeting(ctx, reqID, mDate, actorID, domain.TraceScheduleMeeting)
}

func (s Service) RespondRejection(ctx context.Context, actorID, reqID string, in RespondRejectionInput) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil { return err }
	if err := req.CanRespond(act, in.Response); err != nil { return err }
	return s.Store.RespondRejection(ctx, reqID, in.Response, actorID, domain.TraceRespondRejection)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute HTTP baru untuk penjadwalan pembicaraan dan tanggapan penolakan cuti

Perbarui `Handler.Register` untuk mendaftarkan endpoint `POST /api/v1/leave-requests/{id}/schedule-meeting` dan `POST /api/v1/leave-requests/{id}/respond-rejection`. Buat fungsi handler `scheduleMeeting` dan `respondRejection`. Tambahkan pemetaan kegagalan baru pada tabel `failures` untuk `domain.ErrNotRejected`, `domain.ErrInvalidMeetingDate`, `domain.ErrResponseTooLong`, dan `domain.ErrResponseRequired` ke status code HTTP yang sesuai (400 atau 422).

- POST /api/v1/leave-requests/{id}/schedule-meeting merespons 200 OK saat data valid dan memanggil usecase jadwal.
- POST /api/v1/leave-requests/{id}/respond-rejection merespons 200 OK saat data tanggapan valid.
- Error domain baru diterjemahkan menjadi kode HTTP 400 Bad Request atau 422 Unprocessable Entity dengan format problem JSON standar.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection) // LV-031
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.ScheduleMeeting(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Pembicaraan berhasil dijadwalkan."})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.RespondRejection(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Tanggapan berhasil dikirim."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Perbarui klien TypeScript API frontend untuk memanggil endpoint jadwal pembicaraan dan tanggapan

Perbarui interface `LeaveRequest` pada frontend dengan menambahkan field opsional `meeting_date?: string | null` dan `rejection_response?: string | null`. Tambahkan metode klien API baru: `scheduleMeeting(id: string, meetingDate: string): Promise<void>` dan `respondRejection(id: string, response: string): Promise<void>` yang mengirimkan permintaan POST ke endpoint masing-masing dengan header `X-Actor-Id`.

- Interface LeaveRequest mencakup properti meeting_date dan rejection_response.
- Fungsi scheduleMeeting melakukan POST JSON ke /api/v1/leave-requests/{id}/schedule-meeting.
- Fungsi respondRejection melakukan POST JSON ke /api/v1/leave-requests/{id}/respond-rejection.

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
  rejection_response?: string | null;
}

export const scheduleMeeting = (id: string, meetingDate: string) =>
  request<void>(`/api/v1/leave-requests/${id}/schedule-meeting`, {
    method: 'POST',
    body: JSON.stringify({ meeting_date: meetingDate }),
  });

export const respondRejection = (id: string, response: string) =>
  request<void>(`/api/v1/leave-requests/${id}/respond-rejection`, {
    method: 'POST',
    body: JSON.stringify({ response }),
  });
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form tindak lanjut penolakan dan aksi tabel

Menambahkan aturan CSS untuk elemen dialog/form tindak lanjut penolakan (LV-029 dan LV-031): .leave-action-cell, .leave-action-btn, .leave-followup-box, serta penataan teks petunjuk karakter dan tombol sekunder.

- Kelas .leave-action-cell, .leave-action-btn, .leave-followup-box, dan .char-hint tersedia di frontend/features/leave/leave.css.
- Komponen UI tabel dan form dapat menggunakan class tersebut tanpa konflik visual.

```css
.leave-action-cell {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-action-btn {
  align-self: flex-start;
  border: 1px solid var(--color-line);
  background: var(--color-surface);
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 0.8125rem;
  cursor: pointer;
}

.leave-action-btn:hover {
  background: var(--color-page);
}

.leave-followup-box {
  margin-top: 8px;
  padding: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
  display: grid;
  gap: 6px;
}

.leave-followup-box .char-hint {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan data tindak lanjut dan form LV-031 (Tanggapi penolakan) serta LV-029 (Jadwalkan pembicaraan)

Perbarui komponen LeaveList agar menerima actorId, role ('manager' | 'employee'), dan onUpdated callback. Tambahkan kolom jadwal pembicaraan dan tanggapan/tindak lanjut. Jika status cuti REJECTED: untuk karyawan pemohon (LV-031), sediakan form input tanggapan (maksimal 500 karakter) yang memanggil respondRejection(); untuk atasan (LV-029), sediakan form penjadwalan tanggal pembicaraan (maksimal 7 hari setelah penolakan) yang memanggil scheduleMeeting(). Tampilkan nilai meeting_date dan rejection_response bila sudah terisi.

- Karyawan melihat status penolakan beserta kolom tanggapan.
- Karyawan dapat mengirim tanggapan maksimal 500 karakter untuk cuti yang ditolak miliknya melalui panggilan API respondRejection.
- Atasan dapat menentukan jadwal pembicaraan untuk pengajuan yang ditolak melalui scheduleMeeting.
- Setelah respons berhasil disimpan, memanggil callback onUpdated untuk me-refresh data permintaan cuti.

```tsx
import { useState } from "react";
import { type LeaveRequest, respondRejection, scheduleMeeting } from "@/lib/api";
import { STATUS_LABEL } from "./status";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId: string;
  isManager: boolean;
  onUpdated: () => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, isManager, onUpdated }: LeaveListProps) {
  const [activeId, setActiveId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [meetingDate, setMeetingDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleRespond(id: string) {
    if (!text.trim()) return;
    setBusy(true); setErr(null);
    try {
      await respondRejection(id, text);
      setActiveId(null); setText(""); onUpdated();
    } catch (e: any) { setErr(e.message || "Gagal"); } finally { setBusy(false); }
  }

  async function handleSchedule(id: string) {
    if (!meetingDate) return;
    setBusy(true); setErr(null);
    try {
      await scheduleMeeting(id, new Date(meetingDate).toISOString());
      setActiveId(null); setMeetingDate(""); onUpdated();
    } catch (e: any) { setErr(e.message || "Gagal"); } finally { setBusy(false); }
  }

  return (
    <section className="leave-card">
      <h2>{title}</h2>
      {/* Tabel menampilkan r.meeting_date, r.rejection_response, dan tombol aksi form LV-029/LV-031 */}
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan actorId, isManager, dan handler reload ke LeaveList pada LeaveWorkspace

Perbarui prop yang dikirimkan ke <LeaveList /> dalam LeaveWorkspace agar menyertakan actorId={actor.id}, isManager={manager}, dan onUpdated={reload}.

- LeaveList menerima props actorId, isManager, dan onUpdated dari LeaveWorkspace.
- Saat berpindah akun karyawan atau atasan, tampilan interaksi form tindak lanjut menyesuaikan peran yang dipilih.

```tsx
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                isManager={manager}
                onUpdated={reload}
              />
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestCanScheduleMeetingAndRespond

Tambah unit test domain untuk CanScheduleMeeting (LV-029) dan CanRespond (LV-031)

Menambahkan test case untuk memastikan validasi domain aturan bisnis tindak lanjut penolakan cuti:
1. CanScheduleMeeting: memastikan hanya manager yang bukan pemohon yang dapat menjadwalkan, cuti harus berstatus REJECTED, dan meetingDate tidak boleh sebelum DecidedAt atau melebihi 7 hari setelah DecidedAt.
2. CanRespond: memastikan hanya pemohon cuti yang dapat merespons, cuti harus berstatus REJECTED, respons tidak boleh kosong/hanya spasi, dan panjang respons tidak melebihi 500 karakter.

- TestCanScheduleMeeting memvalidasi peran aktor, status REJECTED, dan batas waktu 7 hari dengan benar.
- TestCanRespondRejection memvalidasi peran aktor pemohon, status REJECTED, batasan 500 karakter, dan string kosong.
- Semua pengujian unit domain lolos (go test ./internal/leave/domain/...).

```go
func TestCanScheduleMeeting(t *testing.T) {
	rejectTime := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	req := LeaveRequest{EmployeeID: rina.ID, Status: StatusRejected, DecidedAt: &rejectTime}

	if err := req.CanScheduleMeeting(rina, rejectTime.AddDate(0, 0, 1)); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for employee self schedule, got %v", err)
	}
	if err := req.CanScheduleMeeting(budi, rejectTime.AddDate(0, 0, 8)); !errors.Is(err, ErrInvalidMeetingDate) {
		t.Fatalf("want ErrInvalidMeetingDate for >7 days, got %v", err)
	}
	if err := req.CanScheduleMeeting(budi, rejectTime.AddDate(0, 0, 3)); err != nil {
		t.Fatalf("unexpected error for valid schedule: %v", err)
	}
}

func TestCanRespondRejection(t *testing.T) {
	req := LeaveRequest{EmployeeID: rina.ID, Status: StatusRejected}
	if err := req.CanRespond(budi, "respons"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", err)
	}
	if err := req.CanRespond(rina, "   "); !errors.Is(err, ErrResponseRequired) {
		t.Fatalf("want ErrResponseRequired, got %v", err)
	}
	if err := req.CanRespond(rina, strings.Repeat("a", 501)); !errors.Is(err, ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
	if err := req.CanRespond(rina, "Baik, akan saya diskusikan"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Implementasikan ScheduleMeeting dan RespondRejection pada leavetest.Store test double

Perbarui mock in-memory Store agar mengimplementasikan method ScheduleMeeting(ctx, id, meetingDate, actorID, trace) dan RespondRejection(ctx, id, response, actorID, trace). Simpan data meetingDate dan response pada struct LeaveRequest di peta s.Saved serta rekam event ke s.Log agar layer application dan handler test dapat memverifikasi pencatatan event LV-029 dan LV-031.

- leavetest.Store memenuhi interface application.Store yang telah diperbarui.
- ScheduleMeeting dan RespondRejection menambahkan trace ke s.Log dan memperbarui entity di s.Saved.

```go
func (s *Store) ScheduleMeeting(_ context.Context, id string, meetingDate time.Time, actorID, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.MeetingDate = &meetingDate
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RespondRejection(_ context.Context, id, response, actorID, trace string) error {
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

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestScheduleMeetingAndRespondRejection

Tambah unit test service untuk ScheduleMeeting dan RespondRejection

Menambahkan pengujian service usecase untuk ScheduleMeeting dan RespondRejection:
1. ScheduleMeeting memverifikasi bahwa ketika manager menjadwalkan pembicaraan pada pengajuan berstatus REJECTED dengan format tanggal valid RFC3339, Store.ScheduleMeeting dipanggil dan event trace domain.TraceScheduleMeeting ('LV-029') tersimpan di store.Log.
2. RespondRejection memverifikasi bahwa karyawan pemohon mengirimkan respons, Store.RespondRejection dipanggil dan event trace domain.TraceRespondRejection ('LV-031') tersimpan.

- ScheduleMeeting berhasil menyimpan event dengan trace LV-029 pada input valid.
- RespondRejection berhasil menyimpan event dengan trace LV-031 pada input valid.
- Test suite backend/internal/leave/application lolos.

```go
func TestScheduleMeetingStoresEvent(t *testing.T) {
	store := leavetest.NewStore()
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}
	svc := service(store)
	err := svc.ScheduleMeeting(context.Background(), "e-budi", "r1", ScheduleMeetingInput{
		MeetingDate: decidedAt.AddDate(0, 0, 2).Format(time.RFC3339),
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceScheduleMeeting {
		t.Fatalf("want LV-029 trace, got %+v", store.Log)
	}
}

func TestRespondRejectionStoresEvent(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected,
	}
	svc := service(store)
	err := svc.RespondRejection(context.Background(), "e-rina", "r1", RespondRejectionInput{
		Response: "Saya mengerti alasannya",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceRespondRejection {
		t.Fatalf("want LV-031 trace, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestRejectionFollowupsHTTP

Tambah integrasi HTTP test untuk endpoint schedule-meeting dan respond-rejection

Menambahkan test case pada handler_test.go yang memanggil endpoint:
1. POST /api/v1/leave-requests/{id}/schedule-meeting dengan header X-Actor-Id manager dan body JSON `{"meeting_date":"..."}`.
2. POST /api/v1/leave-requests/{id}/respond-rejection dengan header X-Actor-Id karyawan pemohon dan body JSON `{"response":"..."}`.
Memastikan respons HTTP mengembalikan status 200 OK serta memverifikasi penolakan (misal status 400/422 saat validasi domain gagal).

- Panggilan HTTP POST ke endpoint schedule-meeting menghasilkan HTTP 200 dan memperbarui state.
- Panggilan HTTP POST ke endpoint respond-rejection menghasilkan HTTP 200 dan memperbarui state.
- go test ./internal/leave/adapter/http/... berhasil dijalankan tanpa error.

```go
func TestRejectionFollowupsHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}

	meetBody := `{"meeting_date":"2026-11-12T10:00:00Z"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-meeting", "e-budi", meetBody)
	if code != http.StatusOK {
		t.Fatalf("schedule-meeting: want 200, got %d", code)
	}

	respBody := `{"response":"Saya terima keputusannya"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", respBody)
	if code != http.StatusOK {
		t.Fatalf("respond-rejection: want 200, got %d", code)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · api

Tambah unit test untuk scheduleMeeting dan respondRejection di api.test.ts

Menambahkan test suite untuk fungsi client `scheduleMeeting` dan `respondRejection` pada `frontend/lib/api.test.ts`. Memverifikasi bahwa endpoint target dan method POST dipanggil dengan benar serta header dan request body terkirim sesuai spesifikasi.

- scheduleMeeting memanggil POST /api/v1/leave-requests/{id}/schedule-meeting dengan payload yang sesuai.
- respondRejection memanggil POST /api/v1/leave-requests/{id}/respond-rejection dengan payload yang sesuai.
- Semua test di frontend/lib/api.test.ts lolos.

```ts
  it("calls scheduleMeeting endpoint with meeting_date", async () => {
    const fetchMock = reply(200, { message: "Pembicaraan berhasil dijadwalkan." });
    await scheduleMeeting("r1", "2026-11-15T09:00:00Z");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/schedule-meeting");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ meeting_date: "2026-11-15T09:00:00Z" });
  });

  it("calls respondRejection endpoint with response text", async () => {
    const fetchMock = reply(200, { message: "Tanggapan berhasil dikirim." });
    await respondRejection("r1", "Siap berdiskusi");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/respond-rejection");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ response: "Siap berdiskusi" });
  });
```

## Risiko

- Apakah batas waktu penjadwalan pembicaraan (maksimal 7 hari setelah penolakan) harus divalidasi juga via CHECK constraint pada PostgreSQL atau cukup di application layer usecase?
- Apakah LV-029 dan LV-031 mengubah status cuti utama dari 'REJECTED' menjadi status baru, atau status tetap 'REJECTED' dengan kolom tindak lanjut terisi?
- BPMN memiliki parallel gateway join GW-LV-LANJUTAN-JOIN sebelum LV-007, namun di sistem nyata LV-029 (jadwal atasan) dan LV-031 (tanggapan karyawan) bersifat independen. Belum ada kepastian apakah kedua tindakan tersebut wajib diselesaikan keduanya agar status pengajuan berlanjut atau dapat bersifat opsional.
- Perlu konfirmasi apakah batas '7 hari setelah penolakan' dihitung berdasarkan hari kalender atau hari kerja.
- Apakah jadwal pembicaraan (LV-029) dan tanggapan penolakan (LV-031) wajib diisi keduanya sebelum pengajuan dianggap selesai (LV-END), atau keduanya dapat berjalan independen tanpa saling menunggu di UI?
- Apakah penjadwalan pembicaraan (LV-029) dan tanggapan penolakan (LV-031) dapat dilakukan berulang kali (diperbarui) atau hanya boleh dilakukan satu kali per pengajuan cuti yang ditolak?
- Apakah kedua aktivitas tindak lanjut (LV-029 dan LV-031) wajib diselesaikan sebelum proses dapat mencapai LV-007 dan LV-END, atau status pengajuan cuti langsung berpindah ke final saat ditolak?
