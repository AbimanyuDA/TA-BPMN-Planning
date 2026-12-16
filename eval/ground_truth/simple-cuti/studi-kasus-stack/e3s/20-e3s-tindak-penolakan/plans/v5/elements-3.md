# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_rejection_follow_up.up.sql

Buat migrasi database untuk menampung penjadwalan pembicaraan dan tanggapan penolakan

Menambahkan kolom interview_date (TIMESTAMPTZ) dan response_note (TEXT DEFAULT '') ke tabel leave_requests untuk mengakomodasi tugas 'Jadwalkan pembicaraan' (LV-029) dan 'Tanggapi penolakan' (LV-031). Menambahkan batasan panjang teks response_note maksimal 500 karakter sesuai catatan BPMN.

- Migrasi 000003_rejection_follow_up.up.sql dapat dijalankan tanpa galat pada database postgres.
- Kolom interview_date dan response_note tersedia pada tabel leave_requests.
- Constraint check_response_note_length menolak string dengan panjang lebih dari 500 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN interview_date TIMESTAMPTZ,
    ADD COLUMN response_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_response_note_length CHECK (char_length(response_note) <= 500);
```

## S2 [db] CREATE backend/migrations/000003_rejection_follow_up.down.sql

Buat migrasi down untuk rollback perubahan follow up penolakan

Menghapus kolom interview_date dan response_note beserta constraint yang dibuat pada tabel leave_requests.

- Migrasi 000003_rejection_follow_up.down.sql dapat dieksekusi dan mengembalikan struktur tabel leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_response_note_length,
    DROP COLUMN IF EXISTS response_note,
    DROP COLUMN IF EXISTS interview_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi Store untuk membaca dan memperbarui interview_date serta response_note

Perbarui konstanta selectRequest di Store untuk membaca kolom COALESCE(r.interview_date, ...), r.response_note. Tambahkan metode Store seperti ScheduleInterview dan SubmitResponse (atau perbarui Update/Review jika sesuai) untuk menulis data tersebut ke dalam tabel leave_requests dan mencatat jejak audit ke leave_events dalam satu transaksi.

- Kueri selectRequest mengembalikan field interview_date dan response_note.
- Pemanggilan fungsi pembaruan berhasil menyimpan tanggal pembicaraan dan tanggapan ke database dalam satu transaksi beserta pembuatan leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.interview_date, r.response_note
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveRejectionFollowUp(ctx context.Context, id, actorID, trace string, interviewDate *time.Time, responseNote string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			UPDATE leave_requests
			SET interview_date = COALESCE($1, interview_date),
			    response_note = CASE WHEN $2 <> '' THEN $2 ELSE response_note END
			WHERE id = $3`, interviewDate, responseNote, id)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, trace, "REJECTION_FOLLOW_UP", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan aturan bisnis untuk tindak lanjut penolakan

Tambahkan konstanta TraceScheduleInterview = "LV-029" dan TraceRespondReject = "LV-031". Tambahkan field InterviewDate (*time.Time) dan ResponseNote (string) pada struct LeaveRequest. Buat konstanta MaxResponseLength = 500 dan error baru ErrNotRejected, ErrInterviewTooLate, ErrInterviewInPast, ErrResponseTooLong, ErrResponseEmpty. Tambahkan method ScheduleInterview(actor Employee, interviewDate time.Time, now time.Time) error yang memvalidasi bahwa status permohonan adalah StatusRejected, aktor memiliki role RoleManager, tanggal interview tidak di masa lalu, dan selisih hari interviewDate tidak lebih dari 7 hari setelah DecidedAt (atau waktu penolakan). Tambahkan method RespondReject(actor Employee, note string) error yang memastikan status permohonan adalah StatusRejected, aktor adalah pemilik permohonan (RoleEmployee dan ID cocok), note tidak kosong dan tidak melebihi 500 karakter.

- LeaveRequest memiliki field InterviewDate (*time.Time) dan ResponseNote (string).
- ScheduleInterview mengembalikan ErrForbidden jika aktor bukan RoleManager.
- ScheduleInterview mengembalikan ErrNotRejected jika status permohonan bukan StatusRejected.
- ScheduleInterview menolak jadwal interview yang lebih dari 7 hari dari tanggal penolakan (DecidedAt).
- RespondReject menolak pengajuan dari aktor yang bukan pemilik permohonan atau bukan RoleEmployee.
- RespondReject menolak catatan tanggapan yang kosong atau lebih dari 500 karakter.

```go
const (
	TraceScheduleInterview = "LV-029"
	TraceRespondReject     = "LV-031"
	MaxResponseLength      = 500
)

var (
	ErrNotRejected     = errors.New("request is not rejected")
	ErrInterviewTooLate = errors.New("interview date exceeds 7 days limit")
	ErrResponseTooLong = errors.New("response note exceeds 500 characters")
)

type LeaveRequest struct {
	// existing fields...
	InterviewDate *time.Time `json:"interview_date,omitempty"`
	ResponseNote  string     `json:"response_note"`
}

func (r *LeaveRequest) ScheduleInterview(actor Employee, date, now time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	if r.DecidedAt == nil || date.After(r.DecidedAt.AddDate(0, 0, 7)) || date.Before(now) {
		return ErrInterviewTooLate
	}
	r.InterviewDate = &date
	return nil
}

func (r *LeaveRequest) RespondReject(actor Employee, note string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	note = strings.TrimSpace(note)
	if note == "" {
		return ErrReasonRequired
	}
	if len([]rune(note)) > MaxResponseLength {
		return ErrResponseTooLong
	}
	r.ResponseNote = note
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ScheduleInterview dan RespondReject pada Service

Perbarui interface Store pada Service untuk menyertakan FindByID(ctx context.Context, id string) (domain.LeaveRequest, error) dan SaveRejectionFollowUp(ctx context.Context, id, actorID, trace string, interviewDate *time.Time, responseNote string) error. Tambahkan input struct ScheduleInterviewInput { InterviewDate string `json:"interview_date"` } dan RespondRejectInput { ResponseNote string `json:"response_note"` }. Implementasikan method Service.ScheduleInterview(ctx context.Context, actorID, requestID string, in ScheduleInterviewInput) error yang memvalidasi actor, mem-parse tanggal interview (RFC3339 atau DateOnly), membaca data permohonan dari Store, memanggil domain logic ScheduleInterview, lalu memanggil Store.SaveRejectionFollowUp dengan TraceScheduleInterview. Implementasikan Service.RespondReject(ctx context.Context, actorID, requestID string, in RespondRejectInput) error yang memvalidasi actor, membaca data permohonan, memanggil domain logic RespondReject, lalu menyimpan perubahan via Store.SaveRejectionFollowUp dengan TraceRespondReject.

- ScheduleInterview mem-parse tanggal interview dan memanggil Store.SaveRejectionFollowUp dengan TraceScheduleInterview (LV-029).
- RespondReject memvalidasi isi tanggapan dan memanggil Store.SaveRejectionFollowUp dengan TraceRespondReject (LV-031).
- Jika parsing tanggal interview gagal, dikembalikan error ErrBadDate.

```go
type ScheduleInterviewInput struct {
	InterviewDate string `json:"interview_date"`
}

type RespondRejectInput struct {
	ResponseNote string `json:"response_note"`
}

func (s Service) ScheduleInterview(ctx context.Context, actorID, id string, in ScheduleInterviewInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	date, err := time.Parse(time.RFC3339, in.InterviewDate)
	if err != nil {
		if date, err = time.Parse(time.DateOnly, in.InterviewDate); err != nil {
			return ErrBadDate
		}
	}
	req, err := s.Store.FindByID(ctx, id)
	if err != nil { return err }
	if err := req.ScheduleInterview(actor, date, s.Now()); err != nil { return err }
	return s.Store.SaveRejectionFollowUp(ctx, id, actor.ID, domain.TraceScheduleInterview, req.InterviewDate, "")
}

func (s Service) RespondReject(ctx context.Context, actorID, id string, in RespondRejectInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.FindByID(ctx, id)
	if err != nil { return err }
	if err := req.RespondReject(actor, in.ResponseNote); err != nil { return err }
	return s.Store.SaveRejectionFollowUp(ctx, id, actor.ID, domain.TraceRespondReject, nil, req.ResponseNote)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint baru untuk jadwal pembicaraan dan tanggapan penolakan

Di method Handler.Register, tambahkan routing: 'POST /api/v1/leave-requests/{id}/schedule-interview' yang memanggil h.scheduleInterview, dan 'POST /api/v1/leave-requests/{id}/respond' yang memanggil h.respondReject. Tambahkan method h.scheduleInterview untuk mendekode application.ScheduleInterviewInput, mengambil request path parameter id, memanggil Service.ScheduleInterview, dan mengembalikan HTTP 200 dengan status sukses atau fail(w, r, err). Tambahkan method h.respondReject untuk mendekode application.RespondRejectInput, memanggil Service.RespondReject, dan mengembalikan HTTP 200. Petakan error domain baru (ErrNotRejected, ErrInterviewTooLate, ErrResponseTooLong) ke daftar slice failures dengan status BadRequest atau UnprocessableEntity yang sesuai.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-interview terdaftar dan merespons 200 OK jika berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/respond terdaftar dan merespons 200 OK jika berhasil.
- Payload yang tidak valid pada kedua endpoint ditolak dengan HTTP 400 Bad Request.
- Error domain seperti ErrForbidden dan ErrNotRejected dikonversi menjadi HTTP status code yang bersesuaian melalui fungsi fail().

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-interview", h.scheduleInterview) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respondReject)               // LV-031
}

func (h Handler) scheduleInterview(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleInterviewInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.ScheduleInterview(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Interview scheduled"})
}

func (h Handler) respondReject(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.RespondReject(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Response recorded"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Tambahkan fungsi client API untuk menjadwalkan pembicaraan dan menanggapi penolakan

Perbarui type LeaveRequest untuk menyertakan `interview_date?: string` dan `response_note?: string`. Tambahkan fungsi `scheduleInterview(actorId: string, id: string, interviewDate: string): Promise<void>` yang mengirimkan HTTP POST ke `/api/v1/leave-requests/${id}/schedule-interview` dengan header X-Actor-Id. Tambahkan fungsi `respondReject(actorId: string, id: string, responseNote: string): Promise<void>` yang mengirimkan HTTP POST ke `/api/v1/leave-requests/${id}/respond` dengan header X-Actor-Id.

- Tipe LeaveRequest di frontend menyertakan interview_date dan response_note.
- Fungsi scheduleInterview memanggil endpoint /api/v1/leave-requests/:id/schedule-interview dengan header X-Actor-Id.
- Fungsi respondReject memanggil endpoint /api/v1/leave-requests/:id/respond dengan header X-Actor-Id.

```tsx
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
  interview_date?: string;
  response_note?: string;
}

export async function scheduleInterview(actorId: string, id: string, interviewDate: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/schedule-interview`, actorId, { interview_date: interviewDate });
}

export async function respondReject(actorId: string, id: string, responseNote: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/respond`, actorId, { response_note: responseNote });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk panel dan form tindak lanjut penolakan cuti

Menambahkan aturan CSS pada leave.css untuk komponen tindak lanjut penolakan cuti (LV-029 dan LV-031). Mencakup styling kartu follow-up (.leave-followup), list item (.leave-followup__item), grup input waktu interview, form tanggapan penolakan, serta badge tanggal wawancara dan catatan respons pada tabel cuti.

- Class .leave-followup dan elemen di dalamnya tersaji rapi dengan margin dan border yang konsisten.
- Form input tanggal dan textarea pada panel follow-up terbungkus dengan rapi tanpa overflow horizontal.

```css
.leave-followup {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 16px;
}
.leave-followup__item {
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  display: grid;
  gap: 8px;
}
.leave-followup__form {
  display: grid;
  gap: 8px;
}
.leave-followup__form textarea {
  resize: vertical;
}
.leave-meta-note {
  font-size: 0.8125rem;
  margin-top: 4px;
}
```

## S9 [ui] CREATE frontend/features/leave/leave-schedule-panel.tsx · LeaveSchedulePanel

Buat komponen panel bagi Atasan untuk menjadwalkan pembicaraan (LV-029)

Membuat komponen LeaveSchedulePanel untuk Atasan (lane Atasan). Komponen ini memfilter daftar permintaan cuti dengan status REJECTED yang belum memiliki interview_date. Form menyediakan input tanggal dan memvalidasi bahwa tanggal yang dipilih tidak melebihi 7 hari sejak tanggal penolakan (decided_at). Saat disubmit, memanggil scheduleInterview(actorId, request.id, interviewDate) dari lib/api.ts dan memanggil callback onSuccess/reload.

- Daftar pengajuan cuti yang ditolak dan belum dijadwalkan wawancaranya tampil dalam panel.
- Submit form memanggil fungsi client scheduleInterview dengan input datetime-local.
- Setelah pemanggilan berhasil, callback onScheduled dieksekusi.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { scheduleInterview, type LeaveRequest } from "@/lib/api";

interface LeaveSchedulePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onScheduled: () => void;
}

export function LeaveSchedulePanel({ actorId, requests, onScheduled }: LeaveSchedulePanelProps) {
  const needSchedule = requests.filter((r) => r.status === "REJECTED" && !r.interview_date);
  const [dates, setDates] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function handleSchedule(req: LeaveRequest, e: FormEvent) {
    e.preventDefault();
    const dateVal = dates[req.id];
    if (!dateVal) return;
    setBusy(req.id);
    setError(null);
    try {
      await scheduleInterview(actorId, req.id, dateVal);
      onScheduled();
    } catch (err: any) {
      setError(err?.message ?? "Gagal menjadwalkan pembicaraan");
    } finally {
      setBusy(null);
    }
  }

  if (needSchedule.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-schedule-title">
      <h2 id="leave-schedule-title">Jadwalkan Pembicaraan</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-followup">
        {needSchedule.map((req) => (
          <li key={req.id} className="leave-followup__item">
            <p><strong>{req.employee_name}</strong> · Alasan tolak: {req.review_note}</p>
            <form className="leave-followup__form" onSubmit={(e) => handleSchedule(req, e)}>
              <input
                type="datetime-local"
                required
                value={dates[req.id] || ""}
                onChange={(e) => setDates({ ...dates, [req.id]: e.target.value })}
              />
              <button type="submit" className="leave-button" disabled={busy === req.id}>
                {busy === req.id ? "Menyimpan..." : "Simpan Jadwal"}
              </button>
            </form>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S10 [ui] CREATE frontend/features/leave/leave-respond-panel.tsx · LeaveRespondPanel

Buat komponen panel bagi Karyawan untuk menanggapi penolakan cuti (LV-031)

Membuat komponen LeaveRespondPanel untuk Karyawan (lane Karyawan). Komponen ini menampilkan daftar pengajuan cuti milik actor (employee_id === actorId) yang berstatus REJECTED dan belum memiliki response_note (atau masih kosong). Memiliki form textarea dengan batasan maksimal 500 karakter sesuai catatan BPMN. Saat disubmit, memanggil respondReject(actorId, request.id, responseNote) dan memicu pembaruan data melalui callback.

- Menampilkan form hanya untuk cuti karyawan bersangkutan yang ditolak dan belum ditanggapi.
- Textarea memiliki batasan maxLength={500}.
- Memanggil respondReject dan memicu refresh saat form berhasil dikirim.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { respondReject, type LeaveRequest } from "@/lib/api";

interface LeaveRespondPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onResponded: () => void;
}

export function LeaveRespondPanel({ actorId, requests, onResponded }: LeaveRespondPanelProps) {
  const needResponse = requests.filter(
    (r) => r.status === "REJECTED" && r.employee_id === actorId && !r.response_note
  );
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function handleRespond(id: string, e: FormEvent) {
    e.preventDefault();
    const note = (notes[id] || "").trim();
    if (!note) return;
    setBusy(id);
    setError(null);
    try {
      await respondReject(actorId, id, note);
      onResponded();
    } catch (err: any) {
      setError(err?.message ?? "Gagal mengirim tanggapan");
    } finally {
      setBusy(null);
    }
  }

  if (needResponse.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-respond-title">
      <h2 id="leave-respond-title">Tanggapi Penolakan Cuti</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-followup">
        {needResponse.map((req) => (
          <li key={req.id} className="leave-followup__item">
            <p><strong>Alasan Ditolak:</strong> {req.review_note || "—"}</p>
            <form className="leave-followup__form" onSubmit={(e) => handleRespond(req.id, e)}>
              <textarea
                maxLength={500}
                rows={3}
                required
                placeholder="Tulis tanggapan Anda (maks 500 karakter)..."
                value={notes[req.id] || ""}
                onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
              />
              <button type="submit" className="leave-button" disabled={busy === req.id}>
                {busy === req.id ? "Mengirim..." : "Kirim Tanggapan"}
              </button>
            </form>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi jadwal pembicaraan dan tanggapan karyawan pada daftar cuti

Memperbarui tabel daftar cuti di LeaveList untuk menampilkan kolom atau rincian tambahan terkait interview_date (jadwal pembicaraan hasil LV-029) dan response_note (tanggapan penolakan hasil LV-031).

- Jika permohonan cuti memiliki interview_date, tanggal pembicaraan ditampilkan pada baris terkait.
- Jika permohonan cuti memiliki response_note, teks tanggapan ditampilkan pada baris terkait.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employee_name}</td>}
                      <td>{formatRange(r.start_date, r.end_date)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">
                        <div>{r.review_note || "—"}</div>
                        {r.interview_date && (
                          <div className="leave-meta-note"><strong>Jadwal Pembicaraan:</strong> {new Date(r.interview_date).toLocaleString("id-ID")}</div>
                        )}
                        {r.response_note && (
                          <div className="leave-meta-note"><strong>Tanggapan:</strong> {r.response_note}</div>
                        )}
                      </td>
                    </tr>
                  ))}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveSchedulePanel dan LeaveRespondPanel ke dalam tampilan workspace cuti

Menghubungkan LeaveSchedulePanel untuk tampilan role Atasan (manager) dan LeaveRespondPanel untuk role Karyawan (employee) di dalam LeaveWorkspace. Melewatkan actorId, requests, dan fungsi reload saat tindakan selesai dilakukan.

- Saat login sebagai Atasan (manager), panel penjadwalan pembicaraan (LeaveSchedulePanel) ditampilkan jika ada permohonan yang ditolak.
- Saat login sebagai Karyawan, panel tanggapan penolakan (LeaveRespondPanel) ditampilkan jika ada permohonannya yang ditolak.
- Setelah jadwal ditentukan atau respons terkirim, daftar cuti dimuat ulang secara otomatis.

```tsx
import { LeaveSchedulePanel } from "./leave-schedule-panel";
import { LeaveRespondPanel } from "./leave-respond-panel";

// Di dalam return LeaveWorkspace, tepat di dalam .leave-grid:
          {actor && (
            <div className="leave-grid">
              {manager ? (
                <>
                  <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
                  <LeaveSchedulePanel actorId={actor.id} requests={requests} onScheduled={reload} />
                </>
              ) : (
                <>
                  <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                  <LeaveRespondPanel actorId={actor.id} requests={requests} onResponded={reload} />
                </>
              )}
              <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
            </div>
          )}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store untuk mendukung FindByID dan SaveRejectionFollowUp

Perbarui implementasi in-memory Store pada leavetest untuk mendukung kontrak Store baru yang dibutuhkan oleh application Service: tambahkan method FindByID(ctx context.Context, id string) (domain.LeaveRequest, error) yang memanggil s.Request(ctx, id), serta SaveRejectionFollowUp(ctx context.Context, id, actorID, trace string, interviewDate *time.Time, responseNote string) error yang memperbarui struct LeaveRequest yang tersimpan (mengisi InterviewDate jika tidak nil, ResponseNote jika tidak kosong) dan mencatat Event ke slice Log.

- Store mengimplementasikan FindByID dan mengembalikan entitas atau ErrNotFound.
- Store mengimplementasikan SaveRejectionFollowUp yang mengupdate Saved dan menambahkan trace ke Log.

```go
func (s *Store) FindByID(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) SaveRejectionFollowUp(_ context.Context, id, actorID, trace string, interviewDate *time.Time, responseNote string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if interviewDate != nil {
		r.InterviewDate = interviewDate
	}
	if responseNote != "" {
		r.ResponseNote = responseNote
	}
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestRejectionFollowUp

Tambahkan unit test domain logic ScheduleInterview dan RespondReject

Tuliskan pengujian unit untuk method ScheduleInterview dan RespondReject pada LeaveRequest. Uji kasus sukses untuk penjadwalan interview (dalam batas <= 7 hari sejak DecidedAt) oleh Manager, serta penolakan jika bukan Manager (ErrForbidden), bukan status REJECTED (ErrNotRejected), tanggal di masa lalu atau > 7 hari (ErrInterviewTooLate). Uji kasus sukses untuk RespondReject oleh pemilik cuti (RoleEmployee dan ID cocok), serta penolakan jika bukan pemilik/karyawan (ErrForbidden), bukan status REJECTED (ErrNotRejected), catatan kosong (ErrReasonRequired), atau melebihi 500 karakter (ErrResponseTooLong).

- TestScheduleInterview memverifikasi peran manager, status rejected, batasan 7 hari, dan mutasi interview_date.
- TestRespondReject memverifikasi peran employee dan pencocokan id, status rejected, batasan 500 karakter, dan mutasi response_note.

```go
func TestScheduleInterview(t *testing.T) {
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	decidedAt := now
	req := domain.LeaveRequest{ID: "r1", Status: domain.StatusRejected, DecidedAt: &decidedAt, EmployeeID: "e-rina"}
	budi := domain.Employee{ID: "e-budi", Role: domain.RoleManager}
	rina := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}

	if err := req.ScheduleInterview(rina, now.AddDate(0, 0, 2), now); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.ScheduleInterview(budi, now.AddDate(0, 0, 8), now); !errors.Is(err, domain.ErrInterviewTooLate) {
		t.Fatalf("want ErrInterviewTooLate, got %v", err)
	}
	validDate := now.AddDate(0, 0, 3)
	if err := req.ScheduleInterview(budi, validDate, now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.InterviewDate == nil || !req.InterviewDate.Equal(validDate) {
		t.Fatalf("interview date mismatch")
	}
}

func TestRespondReject(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", Status: domain.StatusRejected, EmployeeID: "e-rina"}
	rina := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	budi := domain.Employee{ID: "e-budi", Role: domain.RoleManager}
	if err := req.RespondReject(budi, "note"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.RespondReject(rina, strings.Repeat("a", 501)); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
	if err := req.RespondReject(rina, "Saya mengerti penolakan ini"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestRejectionFollowUpService

Tambahkan unit test Service untuk ScheduleInterview dan RespondReject

Menambahkan unit test pada service_test.go yang memverifikasi alur Service.ScheduleInterview dan Service.RespondReject. Pastikan saat Service.ScheduleInterview berhasil dipanggil, method SaveRejectionFollowUp mencatat event dengan trace LV-029 (TraceScheduleInterview), dan saat Service.RespondReject dipanggil berhasil mencatat trace LV-031 (TraceRespondReject). Serta memastikan validasi format input tanggal yang salah menghasilkan ErrBadDate.

- ScheduleInterview pada service berhasil dieksekusi dan menambahkan log trace LV-029.
- RespondReject pada service berhasil dieksekusi dan menambahkan log trace LV-031.
- Input tanggal tidak valid memicu pengembalian ErrBadDate.

```go
func TestServiceScheduleInterviewAndRespond(t *testing.T) {
	store := leavetest.NewStore()
	decidedAt := time.Now()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}
	svc := service(store)
	ctx := context.Background()

	err := svc.ScheduleInterview(ctx, "e-budi", "r1", ScheduleInterviewInput{InterviewDate: decidedAt.AddDate(0, 0, 3).Format(time.RFC3339)})
	if err != nil {
		t.Fatalf("unexpected schedule error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceScheduleInterview {
		t.Fatalf("want LV-029 trace, got %+v", store.Log)
	}

	err = svc.RespondReject(ctx, "e-rina", "r1", RespondRejectInput{ResponseNote: "Baik, terima kasih atas penjelasannya."})
	if err != nil {
		t.Fatalf("unexpected respond error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceRespondReject {
		t.Fatalf("want LV-031 trace, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestRejectionFollowUpEndpoints

Tambahkan HTTP handler test untuk endpoint schedule-interview dan respond

Menambahkan pengujian HTTP endpoint POST /api/v1/leave-requests/{id}/schedule-interview dan POST /api/v1/leave-requests/{id}/respond. Pastikan manager dapat memanggil schedule-interview dengan status 200 OK dan trace LV-029 tercatat, serta karyawan dapat memanggil respond dengan status 200 OK dan trace LV-031 tercatat. Uji juga error handling jika payload atau otorisasi tidak valid menghasilkan status code HTTP 4xx.

- POST /api/v1/leave-requests/{id}/schedule-interview mengembalikan 200 OK saat diakses oleh manager.
- POST /api/v1/leave-requests/{id}/respond mengembalikan 200 OK saat diakses oleh pemilik permohonan cuti.
- Trace log store mencatat LV-029 dan LV-031 secara berurutan.

```go
func TestScheduleInterviewAndRespondHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	decidedAt := time.Now()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}

	// Jadwalkan pembicaraan oleh Atasan (e-budi)
	datePayload := fmt.Sprintf(`{"interview_date":"%s"}`, decidedAt.AddDate(0, 0, 2).Format(time.RFC3339))
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-interview", "e-budi", datePayload)
	if code != http.StatusOK {
		t.Fatalf("schedule-interview: want 200, got %d", code)
	}

	// Tanggapi penolakan oleh Karyawan (e-rina)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond", "e-rina", `{"response_note":"Alasan dipahami"}`)
	if code != http.StatusOK {
		t.Fatalf("respond: want 200, got %d", code)
	}

	if len(store.Log) != 2 || store.Log[0].Trace != "LV-029" || store.Log[1].Trace != "LV-031" {
		t.Fatalf("unexpected traces in log: %+v", store.Log)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · api

Tambahkan unit test client API untuk scheduleInterview dan respondReject

Menambahkan unit test pada api.test.ts untuk menguji pemanggilan fungsi helper `scheduleInterview` dan `respondReject`. Memastikan HTTP method POST diarahkan ke path URL yang tepat (`/api/v1/leave-requests/{id}/schedule-interview` dan `/api/v1/leave-requests/{id}/respond`), header X-Actor-Id disematkan, serta body JSON diformat dengan benar.

- scheduleInterview memanggil endpoint /api/v1/leave-requests/${id}/schedule-interview dengan method POST dan header X-Actor-Id.
- respondReject memanggil endpoint /api/v1/leave-requests/${id}/respond dengan method POST dan header X-Actor-Id.

```ts
describe("scheduleInterview and respondReject", () => {
  it("calls schedule-interview with payload and actor header", async () => {
    const fetchMock = reply(200, { message: "Interview scheduled" });
    await scheduleInterview("e-budi", "r1", "2026-11-20T10:00:00Z");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/schedule-interview");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-budi");
    expect(JSON.parse(init.body)).toEqual({ interview_date: "2026-11-20T10:00:00Z" });
  });

  it("calls respond with note and actor header", async () => {
    const fetchMock = reply(200, { message: "Response recorded" });
    await respondReject("e-rina", "r1", "Tanggapan saya");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/respond");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
    expect(JSON.parse(init.body)).toEqual({ response_note: "Tanggapan saya" });
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-schedule-panel.test.tsx

Buat unit test komponen LeaveSchedulePanel

Membuat tes UI Vitest/React Testing Library untuk LeaveSchedulePanel. Memverifikasi bahwa komponen hanya merender item cuti dengan status REJECTED yang belum memiliki interview_date. Menguji interaksi pengisian form input datetime-local, submit form, pemanggilan scheduleInterview dari api.ts, dan pemanggilan callback onScheduled.

- LeaveSchedulePanel tidak merender apapun jika tidak ada permohonan REJECTED tanpa interview_date.
- Form menjadwalkan pembicaraan memanggil scheduleInterview dan callback onScheduled saat berhasil di-submit.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSchedulePanel } from "./leave-schedule-panel";

const rejectedReq: api.LeaveRequest = {
  id: "r1", employee_id: "e-rina", employee_name: "Rina",
  start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
  reason: "Cuti", status: "REJECTED", review_note: "Kurang staf",
  created_at: "2026-11-10T09:00:00Z", decided_at: "2026-11-11T10:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveSchedulePanel", () => {
  it("renders form and calls scheduleInterview on submit", async () => {
    const scheduleMock = vi.spyOn(api, "scheduleInterview").mockResolvedValue();
    const onScheduled = vi.fn();
    render(<LeaveSchedulePanel actorId="e-budi" requests={[rejectedReq]} onScheduled={onScheduled} />);

    const input = screen.getByRole("textbox");
    await userEvent.type(input, "2026-11-15T09:00");
    await userEvent.click(screen.getByRole("button", { name: /Jadwalkan/i }));

    expect(scheduleMock).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15T09:00");
    expect(onScheduled).toHaveBeenCalled();
  });
});
```

## S19 [test] CREATE frontend/features/leave/leave-respond-panel.test.tsx

Buat unit test komponen LeaveRespondPanel

Membuat tes UI Vitest/React Testing Library untuk LeaveRespondPanel. Memverifikasi bahwa komponen hanya merender item cuti milik aktor (employee_id === actorId) yang berstatus REJECTED dan belum memiliki response_note. Menguji pengisian form textarea (maks 500 karakter), klik tombol kirim, pemanggilan respondReject dari api.ts, dan pemanggilan callback onResponded.

- LeaveRespondPanel merender form tanggapan hanya untuk permohonan REJECTED milik actorId tanpa response_note.
- Form memanggil respondReject dengan teks tanggapan yang diinput dan memicu onResponded.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRespondPanel } from "./leave-respond-panel";

const rejectedReq: api.LeaveRequest = {
  id: "r1", employee_id: "e-rina", employee_name: "Rina",
  start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
  reason: "Cuti", status: "REJECTED", review_note: "Kurang staf",
  created_at: "2026-11-10T09:00:00Z", decided_at: "2026-11-11T10:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveRespondPanel", () => {
  it("renders textarea and calls respondReject on submit", async () => {
    const respondMock = vi.spyOn(api, "respondReject").mockResolvedValue();
    const onResponded = vi.fn();
    render(<LeaveRespondPanel actorId="e-rina" requests={[rejectedReq]} onResponded={onResponded} />);

    const textarea = screen.getByPlaceholderText(/Tulis tanggapan Anda/i);
    await userEvent.type(textarea, "Baik, saya mengerti situasinya.");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));

    expect(respondMock).toHaveBeenCalledWith("e-rina", "r1", "Baik, saya mengerti situasinya.");
    expect(onResponded).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN menyebutkan batas 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan', tetapi belum ditentukan apakah validasi batas 7 hari ini ditegakkan di level database constraint (memeriksa selisih dengan decided_at) atau di level usecase/domain.
- BPMN mendefinisikan parallel gateway GW-LV-LANJUTAN-SPLIT dan GW-LV-LANJUTAN-JOIN setelah penolakan, namun belum menspesifikasikan status baru untuk permohonan cuti (misalnya apakah tetap 'REJECTED' atau ada status transisi khusus selama proses pembicaraan dan tanggapan berjalan).
- BPMN mendefinisikan parallel gateway GW-LV-LANJUTAN-JOIN setelah jadwal pembicaraan dan tanggapan selesai, namun tidak mendefinisikan apakah sistem perlu mengubah status permohonan baru (misal: 'CLOSED' atau 'FINISHED') setelah kedua tugas tersebut selesai atau tetap berstatus 'REJECTED'.
- Apakah penjadwalan pembicaraan (LV-029) dan penulisan tanggapan penolakan (LV-031) dapat diubah kembali (diedit) setelah pertama kali dikirimkan, atau sifatnya final setelah disimpan?
- Apakah permohonan cuti dapat disetujui ulang setelah pembicaraan tatap muka dilaksanakan, atau apakah status tetap REJECTED?
- BPMN mendefinisikan parallel gateway GW-LV-LANJUTAN-SPLIT dan GW-LV-LANJUTAN-JOIN yang membagi tugas 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan', namun tidak menyebutkan apakah status permohonan berubah setelah kedua tugas tersebut selesai atau tetap REJECTED.
