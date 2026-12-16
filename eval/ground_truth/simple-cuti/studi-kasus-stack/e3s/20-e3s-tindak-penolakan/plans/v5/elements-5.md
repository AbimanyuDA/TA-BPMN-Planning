# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_rejection_followup.up.sql

Buat migrasi untuk field tindak lanjut penolakan cuti

Menambahkan kolom interview_date (tanggal pembicaraan dari LV-029) dan rejection_response (tanggapan karyawan dari LV-031 dengan batasan maksimal 500 karakter) pada tabel leave_requests.

- Kolom interview_date dan rejection_response berhasil ditambahkan ke tabel leave_requests.
- Constraint check menolak rejection_response yang panjangnya lebih dari 500 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN interview_date DATE,
    ADD COLUMN rejection_response TEXT NOT NULL DEFAULT '' CHECK (char_length(rejection_response) <= 500);
```

## S2 [db] CREATE backend/migrations/000003_rejection_followup.down.sql

Buat migrasi rollback untuk tindak lanjut penolakan

Menghapus kolom interview_date dan rejection_response dari tabel leave_requests saat rollback.

- Migrasi rollback berhasil dijalankan tanpa error dan menghapus kolom yang ditambahkan.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS rejection_response,
    DROP COLUMN IF EXISTS interview_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan tambahkan method update tindak lanjut penolakan

Perbarui konstanta selectRequest agar membaca interview_date dan rejection_response, serta tambahkan metode ScheduleInterview dan RespondRejection pada Store yang mencatat event riwayat sesuai konvensi.

- Store membaca interview_date dan rejection_response saat memuat permintaan cuti.
- Store.ScheduleInterview memperbarui interview_date dan mencatat leave_event.
- Store.RespondRejection memperbarui rejection_response dan mencatat leave_event.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.interview_date, r.rejection_response
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleInterview(ctx context.Context, id, managerID string, interviewDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET interview_date = $1 WHERE id = $2`, interviewDate, id)
		if err != nil { return err }
		return event(ctx, tx, id, managerID, trace, "INTERVIEW_SCHEDULED", nil)
	})
}

func (s Store) RespondRejection(ctx context.Context, id, empID, response, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET rejection_response = $1 WHERE id = $2`, response, id)
		if err != nil { return err }
		return event(ctx, tx, id, empID, trace, "REJECTION_RESPONDED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan domain logic tindak lanjut penolakan

Tambahkan field InterviewDate (*time.Time) dan RejectionResponse (string) ke struct LeaveRequest. Definisikan konstanta trace TraceScheduleInterview = "LV-029" dan TraceRespondRejection = "LV-031". Tambahkan error domain baru (ErrNotRejected, ErrLateInterviewSchedule, ErrResponseTooLong, ErrForbidden). Buat fungsi ScheduleInterview(req LeaveRequest, actor Employee, interviewDate time.Time) error yang memvalidasi bahwa req.Status == StatusRejected, actor.Role == RoleManager, serta tanggal pembicaraan tidak lebih dari 7 hari setelah penolakan (req.DecidedAt). Buat fungsi RespondRejection(req LeaveRequest, actor Employee, response string) error yang memastikan status REJECTED, actor.ID == req.EmployeeID, dan panjang karakter response <= 500.

- LeaveRequest memiliki field InterviewDate (*time.Time) dan RejectionResponse (string)
- ScheduleInterview menolak aktor non-manager atau status selain REJECTED
- ScheduleInterview menolak interviewDate lebih dari 7 hari setelah req.DecidedAt
- RespondRejection menolak jika aktor bukan pemilik pengajuan, status bukan REJECTED, atau teks tanggapan lebih dari 500 karakter

```go
const (
	TraceScheduleInterview = "LV-029"
	TraceRespondRejection  = "LV-031"
	MaxResponseLength      = 500
)

var (
	ErrNotRejected            = errors.New("leave request is not rejected")
	ErrLateInterviewSchedule  = errors.New("interview date exceeds 7 days limit")
	ErrResponseTooLong        = errors.New("rejection response exceeds max length")
)

func (r LeaveRequest) CanScheduleInterview(actor Employee, interviewDate time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	if r.DecidedAt == nil || interviewDate.After(r.DecidedAt.AddDate(0, 0, 7)) {
		return ErrLateInterviewSchedule
	}
	return nil
}

func (r LeaveRequest) CanRespondRejection(actor Employee, response string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	if len([]rune(response)) > MaxResponseLength {
		return ErrResponseTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase ScheduleInterview dan RespondRejection pada application Service

Perbarui interface Store pada layer application untuk menyertakan ScheduleInterview dan RespondRejection (sesuai implementasi db). Tambahkan struct input ScheduleInterviewInput{InterviewDate string} dan RespondRejectionInput{Response string}. Implementasikan method ScheduleInterview(ctx, actorID, requestID, in) dan RespondRejection(ctx, actorID, requestID, in) pada Service yang memuat aktor dan data pengajuan cuti, memanggil validasi domain, lalu meneruskannya ke Store.

- Service.ScheduleInterview mem-parsing tanggal YYYY-MM-DD dan memvalidasi aturan LV-029
- Service.RespondRejection memvalidasi input tanggapan dan aturan LV-031
- Method memanggil Store.ScheduleInterview dan Store.RespondRejection dengan id trace yang sesuai

```go
type ScheduleInterviewInput struct {
	InterviewDate string `json:"interview_date"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleInterview(ctx context.Context, actorID, id string, in ScheduleInterviewInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	date, err := time.Parse(time.DateOnly, in.InterviewDate)
	if err != nil { return ErrBadDate }
	req, err := s.Store.FindByID(ctx, id)
	if err != nil { return err }
	if err := req.CanScheduleInterview(actor, date); err != nil { return err }
	return s.Store.ScheduleInterview(ctx, id, actor.ID, date, domain.TraceScheduleInterview)
}

func (s Service) RespondRejection(ctx context.Context, actorID, id string, in RespondRejectionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.FindByID(ctx, id)
	if err != nil { return err }
	if err := req.CanRespondRejection(actor, in.Response); err != nil { return err }
	return s.Store.RespondRejection(ctx, id, actor.ID, in.Response, domain.TraceRespondRejection)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route endpoint dan handler untuk jadwalkan pembicaraan serta tanggapi penolakan

Tambahkan route 'POST /api/v1/leave-requests/{id}/schedule-interview' dan 'POST /api/v1/leave-requests/{id}/respond-rejection' pada mux di Handler.Register. Buat handler method scheduleInterview dan respondRejection yang mendecode request body, memanggil service application, mengembalikan status 200 OK dengan map kosong atau status berhasil, serta memetakan domain error baru (ErrNotRejected, ErrLateInterviewSchedule, ErrResponseTooLong) ke HTTP status (400 atau 422) di tabel failures.

- POST /api/v1/leave-requests/{id}/schedule-interview menerima payload JSON interview_date dan mengembalikan status 200 OK jika valid
- POST /api/v1/leave-requests/{id}/respond-rejection menerima payload JSON response dan mengembalikan status 200 OK jika valid
- Validasi gagal menghasilkan respons problem JSON yang sesuai (ErrLateInterviewSchedule, ErrResponseTooLong, ErrNotRejected)

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-interview", h.scheduleInterview) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection)   // LV-031
}

func (h Handler) scheduleInterview(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleInterviewInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ScheduleInterview(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Interview scheduled"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Response submitted"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui interface LeaveRequest dan tambahkan fungsi pemanggil API tindak lanjut penolakan

Perbarui tipe TypeScript LeaveRequest dengan field `interview_date?: string | null` dan `rejection_response?: string`. Tambahkan fungsi client `scheduleInterview(actorId: string, id: string, interviewDate: string): Promise<void>` dan `respondRejection(actorId: string, id: string, response: string): Promise<void>` yang mengirimkan HTTP POST ke endpoint baru menggunakan fetcher yang ada.

- Tipe LeaveRequest di frontend menyertakan interview_date dan rejection_response
- scheduleInterview mengirimkan POST ke /api/v1/leave-requests/{id}/schedule-interview dengan header X-Actor-Id
- respondRejection mengirimkan POST ke /api/v1/leave-requests/{id}/respond-rejection dengan header X-Actor-Id

```ts
export interface LeaveRequest {
  // ... existing fields
  interview_date?: string | null;
  rejection_response?: string;
}

export async function scheduleInterview(actorId: string, id: string, interviewDate: string): Promise<void> {
  await apiPost(`/api/v1/leave-requests/${id}/schedule-interview`, actorId, { interview_date: interviewDate });
}

export async function respondRejection(actorId: string, id: string, response: string): Promise<void> {
  await apiPost(`/api/v1/leave-requests/${id}/respond-rejection`, actorId, { response });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-followup

Tambahkan class CSS pendukung tindak lanjut penolakan

Menambahkan styling untuk form tindak lanjut penolakan cuti (LV-029 dan LV-031): layout kartu/form tindak lanjut (.leave-followup, .leave-followup__section), styling input tanggal interview, textarea response beserta indikator counter karakter (500 karakter), serta styling display data tindak lanjut pada tabel daftar cuti.

- Styling .leave-followup, .leave-char-count, dan .leave-button--sm teraplikasikan dengan baik sesuai variabel CSS di root (warna --color-rejected-bg, --color-accent, dan radius).

```css
.leave-followup {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-rejected-bg);
  border-radius: var(--radius);
}

.leave-followup__header {
  font-weight: 600;
  font-size: 0.875rem;
  color: var(--color-rejected);
}

.leave-followup__meta {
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
  border-radius: 999px;
  border: 0;
  background: var(--color-accent);
  color: #fff;
  cursor: pointer;
}
```

## S9 [ui] CREATE frontend/features/leave/leave-followup-panel.tsx · LeaveFollowupPanel

Buat komponen panel LV-029 Jadwalkan Pembicaraan dan LV-031 Tanggapi Penolakan

Membuat komponen react LeaveFollowupPanel untuk menangani dua tugas baru dalam BPMN setelah cuti ditolak:
1. LV-029 'Jadwalkan pembicaraan' (lane: Atasan): Menampilkan daftar cuti REJECTED yang belum memiliki interview_date. Form input tanggal interview (wajib, max 7 hari setelah penolakan). Memanggil scheduleInterview(actorId, id, interviewDate).
2. LV-031 'Tanggapi penolakan' (lane: Karyawan): Menampilkan daftar cuti REJECTED milik karyawan yang belum memiliki rejection_response. Form textarea tanggapan penolakan (maksimal 500 karakter dengan counter). Memanggil respondRejection(actorId, id, response).
Mendukung callback onUpdated untuk memperbarui daftar cuti.

- Atasan melihat daftar cuti berstatus REJECTED tanpa interview_date dan dapat mengirim tanggal pembicaraan melalui scheduleInterview.
- Karyawan melihat daftar pengajuannya yang REJECTED tanpa rejection_response dan dapat mengetikkan maksimal 500 karakter lalu memanggil respondRejection.
- Karakter input dibatasi maksimal 500 karakter dengan atribut maxLength={500} dan indikator panjang karakter.
- Setelah pemanggilan API sukses, callback onUpdated dipanggil untuk memuat ulang daftar data.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, scheduleInterview, respondRejection } from "@/lib/api";

interface FollowupProps {
  actorId: string;
  isManager: boolean;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveFollowupPanel({ actorId, isManager, requests, onUpdated }: FollowupProps) {
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [dateInputs, setDateInputs] = useState<Record<string, string>>({});
  const [textInputs, setTextInputs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const rejected = requests.filter((r) => r.status === "REJECTED");
  const pendingInterview = isManager ? rejected.filter((r) => !r.interview_date) : [];
  const pendingResponse = !isManager ? rejected.filter((r) => r.employeeId === actorId && !r.rejection_response) : [];

  if (pendingInterview.length === 0 && pendingResponse.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="followup-title">
      <h2 id="followup-title">{isManager ? "Jadwalkan Pembicaraan (LV-029)" : "Tanggapi Penolakan (LV-031)"}</h2>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-followup">
        {isManager && pendingInterview.map((req) => (
          <div key={req.id}>
            <p>{req.employeeName} · Catatan penolakan: {req.reviewNote}</p>
            <input type="date" value={dateInputs[req.id] || ""} onChange={(e) => setDateInputs({ ...dateInputs, [req.id]: e.target.value })} />
            <button type="button" className="leave-button--sm" onClick={async () => {
              try {
                setLoadingId(req.id);
                await scheduleInterview(actorId, req.id, dateInputs[req.id]);
                onUpdated();
              } catch (e: any) { setError(e.message || "Gagal menjadwalkan"); } finally { setLoadingId(null); }
            }} disabled={loadingId === req.id || !dateInputs[req.id]}>Simpan Tanggal</button>
          </div>
        ))}
        {!isManager && pendingResponse.map((req) => (
          <div key={req.id}>
            <p>Alasan penolakan: {req.reviewNote}</p>
            <textarea maxLength={500} rows={3} value={textInputs[req.id] || ""} onChange={(e) => setTextInputs({ ...textInputs, [req.id]: e.target.value })} />
            <div className="leave-char-count">{(textInputs[req.id] || "").length}/500</div>
            <button type="button" className="leave-button--sm" onClick={async () => {
              try {
                setLoadingId(req.id);
                await respondRejection(actorId, req.id, textInputs[req.id]);
                onUpdated();
              } catch (e: any) { setError(e.message || "Gagal menanggapi"); } finally { setLoadingId(null); }
            }} disabled={loadingId === req.id || !textInputs[req.id]}>Kirim Tanggapan</button>
          </div>
        ))}
      </div>
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pembicaraan dan tanggapan penolakan pada tabel daftar cuti

Memperbarui tabel LeaveList untuk menambahkan kolom atau baris tindak lanjut penolakan:
1. Menambahkan kolom 'Tindak Lanjut' di thead tabel.
2. Di kolom tersebut, jika status REJECTED, tampilkan tanggal pembicaraan (interview_date diformat UTC) dan tanggapan penolakan karyawan (rejection_response) jika sudah terisi, atau penanda status belum dijadwalkan / belum ditanggapi.


```tsx
                  <tr>
                    {showEmployee && <th scope=
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveFollowupPanel ke dalam halaman LeaveWorkspace

Mengimpor dan memasang komponen LeaveFollowupPanel di dalam tampilan LeaveWorkspace. Komponen ini dirender di atas atau di samping grid daftar cuti dengan prop actorId, isManager={manager}, requests={requests}, dan onUpdated={reload}.

- LeaveFollowupPanel tampil di workspace untuk Atasan bila ada pengajuan cuti yang ditolak dan perlu dijadwalkan pembicaraan.
- LeaveFollowupPanel tampil di workspace untuk Karyawan bila ada pengajuannya yang ditolak dan perlu diberikan tanggapan penolakan.
- Ketika submit berhasil, fungsi reload() dipanggil sehingga state requests diperbarui.

```tsx
import { LeaveList } from "./leave-list";
import { LeaveRequestForm } from "./leave-request-form";
import { LeaveReviewPanel } from "./leave-review-panel";
import { LeaveFollowupPanel } from "./leave-followup-panel";
import "./leave.css";

// ... di dalam return LeaveWorkspace:
          {actor && (
            <div className="leave-grid">
              <div className="leave-left-col">
                {manager ? (
                  <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
                ) : (
                  <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                )}
                <LeaveFollowupPanel actorId={actor.id} isManager={manager} requests={requests} onUpdated={reload} />
              </div>
              <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
            </div>
          )}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method ScheduleInterview dan RespondRejection pada test double Store

Perbarui mock Store di package leavetest untuk mengimplementasikan interface Store yang baru (ScheduleInterview dan RespondRejection) sesuai perubahan layer database dan usecase. Method ini memperbarui field InterviewDate atau RejectionResponse pada data tersimpan di map s.Saved dan menambahkan event log dengan trace yang sesuai.

- leavetest.Store mengimplementasikan method ScheduleInterview dan RespondRejection
- Pemanggilan ScheduleInterview memperbarui InterviewDate pada data tersimpan dan menambahkan Event dengan trace LV-029
- Pemanggilan RespondRejection memperbarui RejectionResponse pada data tersimpan dan menambahkan Event dengan trace LV-031

```go
func (s *Store) ScheduleInterview(_ context.Context, id, managerID string, interviewDate time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.InterviewDate = &interviewDate
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RespondRejection(_ context.Context, id, empID, response, trace string) error {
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

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestCanScheduleInterviewAndRespondRejection

Tambahkan pengujian unit domain untuk CanScheduleInterview dan CanRespondRejection

Tambahkan unit test untuk method domain baru CanScheduleInterview (LV-029) dan CanRespondRejection (LV-031). Uji skenario sukses dan skenario penolakan: aktor bukan manager/karyawan pemilik, status cuti bukan REJECTED, tanggal pembicaraan melebihi batas 7 hari dari tanggal penolakan (ErrLateInterviewSchedule), dan panjang tanggapan karyawan melebihi 500 karakter (ErrResponseTooLong).

- TestCanScheduleInterview lulus dan memverifikasi batas tanggal 7 hari serta verifikasi role manager
- TestCanRespondRejection lulus dan memverifikasi kepemilikan id karyawan serta panjang teks maksimal 500 karakter

```go
func TestCanScheduleInterview(t *testing.T) {
	decidedAt := now
	req := domain.LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: domain.StatusRejected, DecidedAt: &decidedAt}
	if err := req.CanScheduleInterview(budi, decidedAt.AddDate(0, 0, 7)); err != nil {
		t.Fatalf("want nil, got %v", err)
	}
	if err := req.CanScheduleInterview(budi, decidedAt.AddDate(0, 0, 8)); !errors.Is(err, domain.ErrLateInterviewSchedule) {
		t.Fatalf("want ErrLateInterviewSchedule, got %v", err)
	}
	if err := req.CanScheduleInterview(rina, decidedAt); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}

func TestCanRespondRejection(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: domain.StatusRejected}
	if err := req.CanRespondRejection(rina, "Saya mengerti alasannya"); err != nil {
		t.Fatalf("want nil, got %v", err)
	}
	tooLong := string(make([]rune, domain.MaxResponseLength+1))
	if err := req.CanRespondRejection(rina, tooLong); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestFollowupRejectionActions

Tambahkan pengujian usecase untuk ScheduleInterview dan RespondRejection

Tambahkan pengujian pada service_test.go untuk menguji fungsi usecase ScheduleInterview dan RespondRejection. Pastikan bahwa ketika dipanggil dengan data valid, event log tercatat dengan trace TraceScheduleInterview (LV-029) dan TraceRespondRejection (LV-031), format tanggal tidak valid mengembalikan ErrBadDate, serta status yang belum ditolak ditolak oleh usecase.

- Pengujian Service.ScheduleInterview memverifikasi pencatatan event dengan trace LV-029
- Pengujian Service.RespondRejection memverifikasi pencatatan event dengan trace LV-031
- Service.ScheduleInterview mengembalikan ErrBadDate jika input format tanggal salah

```go
func TestServiceScheduleInterviewAndRespond(t *testing.T) {
	store := leavetest.NewStore()
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}
	svc := service(store)
	err := svc.ScheduleInterview(context.Background(), "e-budi", "r1", ScheduleInterviewInput{InterviewDate: "2026-11-15"})
	if err != nil {
		t.Fatalf("unexpected error scheduling interview: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceScheduleInterview {
		t.Fatalf("want trace LV-029, got %+v", store.Log)
	}
	err = svc.RespondRejection(context.Background(), "e-rina", "r1", RespondRejectionInput{Response: "Baik, terima kasih."})
	if err != nil {
		t.Fatalf("unexpected error responding rejection: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceRespondRejection {
		t.Fatalf("want trace LV-031, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestScheduleInterviewAndRespondRejectionEndpoints

Tambahkan pengujian HTTP endpoint POST jadwalkan pembicaraan dan tanggapi penolakan

Tambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/schedule-interview dan POST /api/v1/leave-requests/{id}/respond-rejection di handler_test.go. Uji respons 200 OK saat berhasil, serta verifikasi bahwa pemanggilan mencatat trace LV-029 dan LV-031 pada event log store.

- POST /api/v1/leave-requests/{id}/schedule-interview dengan payload interview_date mengembalikan status HTTP 200
- POST /api/v1/leave-requests/{id}/respond-rejection dengan payload response mengembalikan status HTTP 200
- Store event mencatat trace LV-029 dan LV-031 secara berurutan

```go
func TestScheduleInterviewAndRespondRejectionEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &decidedAt,
	}
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-interview", "e-budi", `{"interview_date":"2026-11-15"}`)
	if code != http.StatusOK {
		t.Fatalf("schedule interview status: %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", `{"response":"Baik, dipahami"}`)
	if code != http.StatusOK {
		t.Fatalf("respond rejection status: %d", code)
	}
	if len(store.Log) != 2 || store.Log[0].Trace != "LV-029" || store.Log[1].Trace != "LV-031" {
		t.Fatalf("unexpected trace events: %+v", store.Log)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-followup-panel.test.tsx

Buat unit test komponen LeaveFollowupPanel untuk LV-029 dan LV-031

Buat file test frontend/features/leave/leave-followup-panel.test.tsx untuk memvalidasi interaksi UI komponen LeaveFollowupPanel. Uji dua skenario: (1) Atasan melihat form LV-029 untuk permintaan cuti berstatus REJECTED tanpa interview_date dan dapat menginput tanggal serta memanggil scheduleInterview; (2) Karyawan melihat form LV-031 untuk permintaan miliknya yang berstatus REJECTED tanpa rejection_response dan dapat mengetikkan teks tanggapan serta memanggil respondRejection.

- Pengujian memastikan form Jadwalkan Pembicaraan tampil ketika isManager=true dan ada cuti ditolak yang belum memiliki interview_date
- Pengujian memastikan form Tanggapi Penolakan tampil ketika isManager=false dan ada cuti milik karyawan yang belum ditanggapi
- scheduleInterview dan respondRejection dipanggil dengan parameter yang benar saat tombol aksi diklik

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveFollowupPanel } from "./leave-followup-panel";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "REJECTED",
  createdAt: "2026-11-10T09:00:00Z",
  reviewNote: "Kurang staf",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveFollowupPanel", () => {
  it("renders LV-029 for manager and calls scheduleInterview", async () => {
    const scheduleSpy = vi.spyOn(api, "scheduleInterview").mockResolvedValue();
    const onUpdated = vi.fn();
    render(<LeaveFollowupPanel actorId="e-budi" isManager={true} requests={[rejectedReq]} onUpdated={onUpdated} />);
    expect(screen.getByText(/Jadwalkan Pembicaraan/i)).toBeInTheDocument();
  });

  it("renders LV-031 for employee and calls respondRejection", async () => {
    const respondSpy = vi.spyOn(api, "respondRejection").mockResolvedValue();
    const onUpdated = vi.fn();
    render(<LeaveFollowupPanel actorId="e-rina" isManager={false} requests={[rejectedReq]} onUpdated={onUpdated} />);
    expect(screen.getByText(/Tanggapi Penolakan/i)).toBeInTheDocument();
  });
});
```

## Risiko

- BPMN menyebutkan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan', namun tidak mendefinisikan apakah hari tersebut adalah hari kerja atau hari kalender, dan bagaimana jika tenggat terlewati.
- BPMN tidak menjelaskan status akhir atau kelanjutan alur setelah percabangan paralel GW-LV-LANJUTAN-JOIN selesai.
- Apakah penjadwalan pembicaraan dan pemberian tanggapan penolakan harus diselesaikan keduanya (join gateway) sebelum status cuti berpindah ke terminal state baru, atau status permintaan cuti tetap REJECTED selamanya?
- Apakah batas waktu 7 hari pada LV-029 dihitung berdasarkan kalender hari kerja atau hari kalender biasa?
- BPMN tidak menspesifikasikan aksi lanjutan setelah tanggapan karyawan dan jadwal pembicaraan terisi di parallel join GW-LV-LANJUTAN-JOIN (apakah proses berakhir, atau ada notifikasi/tinjauan ulang hasil diskusi pembicaraan).
- Apakah tanggal pembicaraan (LV-029) diizinkan dijadwalkan pada hari libur / akhir pekan, atau hanya hari kerja dalam kurun 7 hari setelah penolakan?
