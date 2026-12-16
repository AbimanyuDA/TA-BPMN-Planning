# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_rejection_follow_ups.up.sql

Tambah kolom diskusi tindak lanjut dan tanggapan karyawan pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `discussion_date` (DATE) dan `employee_response` (TEXT) ke tabel `leave_requests`. Sesuai aturan BPMN NOTE-LV-029 dan NOTE-LV-031, tambahkan batasan CHECK: char_length(employee_response) <= 500, dan tanggal diskusi harus lebih besar atau sama dengan tanggal penolakan (decided_at::date) serta maksimal 7 hari setelah penolakan (discussion_date <= decided_at::date + INTERVAL '7 day') saat discussion_date tidak null.

- Migrasi 000003_rejection_follow_ups.up.sql berhasil dieksekusi tanpa error.
- Kolom discussion_date dan employee_response tersedia di tabel leave_requests.
- Constraint menolak employee_response dengan panjang lebih dari 500 karakter.
- Constraint menolak discussion_date yang melebihi 7 hari setelah decided_at atau sebelum decided_at.

```sql
ALTER TABLE leave_requests
    ADD COLUMN discussion_date DATE,
    ADD COLUMN employee_response TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_employee_response_len CHECK (char_length(employee_response) <= 500),
    ADD CONSTRAINT leave_requests_discussion_date_window CHECK (
        discussion_date IS NULL OR (
            decided_at IS NOT NULL AND
            discussion_date >= decided_at::date AND
            discussion_date <= (decided_at::date + INTERVAL '7 days')::date
        )
    );
```

## S2 [db] CREATE backend/migrations/000003_rejection_follow_ups.down.sql

Buat migrasi down untuk kolom pembicaraan dan tanggapan

Buat migrasi down untuk menghapus kolom `discussion_date` dan `employee_response` beserta constraint-nya dari tabel `leave_requests`.

- Migrasi down berhasil dieksekusi dan mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_discussion_date_window,
    DROP CONSTRAINT IF EXISTS leave_requests_employee_response_len,
    DROP COLUMN IF EXISTS discussion_date,
    DROP COLUMN IF EXISTS employee_response;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan pemindaian domain model serta sediakan method update penjadwalan dan tanggapan

Perbarui konstanta `selectRequest` dan scanner di method query Store agar memuat `discussion_date` dan `employee_response`. Tambahkan method `ScheduleDiscussion(ctx context.Context, id string, actorID string, date time.Time, trace string) error` untuk LV-029 dan `SubmitResponse(ctx context.Context, id string, actorID string, response string, trace string) error` untuk LV-031 yang mengupdate baris `leave_requests` dan mencatat entri riwayat ke `leave_events` dalam satu transaksi database.

- Query pembacaan request menyertakan kolom discussion_date dan employee_response.
- Pemanggilan ScheduleDiscussion memperbarui discussion_date dan memasukkan event ke leave_events dalam satu transaksi.
- Pemanggilan SubmitResponse memperbarui employee_response dan memasukkan event ke leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.discussion_date, r.employee_response
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleDiscussion(ctx context.Context, id, actorID string, date time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `UPDATE leave_requests SET discussion_date = $1 WHERE id = $2 AND status = 'REJECTED'`, date, id)
		if err != nil || cmd.RowsAffected() == 0 { return fmt.Errorf("schedule discussion: %w", err) }
		return event(ctx, tx, id, actorID, trace, "DISCUSSION_SCHEDULED", date)
	})
}

func (s Store) SubmitResponse(ctx context.Context, id, actorID, resp string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `UPDATE leave_requests SET employee_response = $1 WHERE id = $2 AND status = 'REJECTED'`, resp, id)
		if err != nil || cmd.RowsAffected() == 0 { return fmt.Errorf("submit response: %w", err) }
		return event(ctx, tx, id, actorID, trace, "RESPONSE_SUBMITTED", resp)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan definisikan konstanta, error, serta validasi jadwal pembicaraan dan tanggapan

Tambahkan konstanta trace BPMN `TraceScheduleDiscussion = "LV-029"` dan `TraceEmployeeResponse = "LV-031"`. Tambahkan error baru `ErrNotRejected`, `ErrInvalidDiscussionDate`, `ErrResponseTooLong`, dan `ErrResponseRequired`. Perbarui struct `LeaveRequest` dengan field `DiscussionDate *time.Time` dan `EmployeeResponse string`. Tambahkan method domain `ScheduleDiscussion(actor Employee, date time.Time) error` untuk validasi atasan (RoleManager, id reviewer atau manajer terkait, status harus REJECTED, dan tanggal diskusi harus >= decided_at dan <= decided_at + 7 hari sesuai NOTE-LV-029). Tambahkan method `SubmitResponse(actor Employee, response string) error` untuk validasi karyawan (RoleEmployee, actor.ID == req.EmployeeID, status REJECTED, dan panjang respons <= 500 karakter sesuai NOTE-LV-031).

- LeaveRequest memiliki field DiscussionDate (*time.Time) dan EmployeeResponse (string)
- ScheduleDiscussion mengembalikan ErrForbidden jika aktor bukan RoleManager
- ScheduleDiscussion mengembalikan ErrNotRejected jika status bukan StatusRejected
- ScheduleDiscussion mengembalikan ErrInvalidDiscussionDate jika tanggal sebelum tanggal penolakan atau melebihi 7 hari setelah tanggal penolakan
- SubmitResponse mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan
- SubmitResponse mengembalikan ErrResponseTooLong jika panjang respons melebihi 500 karakter

```go
const (
	TraceScheduleDiscussion = "LV-029"
	TraceEmployeeResponse   = "LV-031"
)

var (
	ErrNotRejected          = errors.New("leave request is not rejected")
	ErrInvalidDiscussionDate = errors.New("discussion date must be within 7 days of rejection")
	ErrResponseTooLong      = errors.New("response exceeds 500 characters")
)

type LeaveRequest struct {
	// existing fields...
	DiscussionDate   *time.Time `json:"discussion_date"`
	EmployeeResponse string     `json:"employee_response"`
}

func (r LeaveRequest) ScheduleDiscussion(actor Employee, date time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if r.Status != StatusRejected || r.DecidedAt == nil {
		return ErrNotRejected
	}
	rejectDate := r.DecidedAt.Truncate(24 * time.Hour)
	if date.Before(rejectDate) || date.After(rejectDate.AddDate(0, 0, 7)) {
		return ErrInvalidDiscussionDate
	}
	return nil
}

func (r LeaveRequest) SubmitResponse(actor Employee, resp string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotRejected
	}
	if len([]rune(resp)) > 500 {
		return ErrResponseTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ScheduleDiscussion dan SubmitResponse serta perbarui interface Store di application service

Perbarui interface `Store` di package `application` dengan menambahkan `ScheduleDiscussion(ctx context.Context, id, actorID string, date time.Time, trace string) error` dan `SubmitResponse(ctx context.Context, id, actorID, resp, trace string) error`. Tambahkan DTO `ScheduleDiscussionInput { Date string `json:"date"` }` dan `SubmitResponseInput { Response string `json:"response"` }`. Tambahkan method pada `Service`: `ScheduleDiscussion(ctx context.Context, actorID, id string, in ScheduleDiscussionInput) error` dan `SubmitResponse(ctx context.Context, actorID, id string, in SubmitResponseInput) error` yang mengambil data pengajuan dari store, memeriksa aktor, menjalankan validasi domain, dan mendelegasikan penyimpanan ke store bersama trace `TraceScheduleDiscussion` / `TraceEmployeeResponse`.

- Store interface di package application memiliki method ScheduleDiscussion dan SubmitResponse sesuai definisi
- Service.ScheduleDiscussion mengembalikan error ErrBadDate jika parsing tanggal gagal
- Service.ScheduleDiscussion memvalidasi domain dan memanggil s.Store.ScheduleDiscussion dengan trace 'LV-029'
- Service.SubmitResponse memvalidasi domain dan memanggil s.Store.SubmitResponse dengan trace 'LV-031'

```go
type ScheduleDiscussionInput struct {
	Date string `json:"date"`
}

type SubmitResponseInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleDiscussion(ctx context.Context, actorID, id string, in ScheduleDiscussionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	date, err := time.Parse(time.DateOnly, in.Date)
	if err != nil { return ErrBadDate }
	req, err := s.Store.Get(ctx, id)
	if err != nil { return err }
	if err := req.ScheduleDiscussion(actor, date); err != nil { return err }
	return s.Store.ScheduleDiscussion(ctx, id, actor.ID, date, domain.TraceScheduleDiscussion)
}

func (s Service) SubmitResponse(ctx context.Context, actorID, id string, in SubmitResponseInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Get(ctx, id)
	if err != nil { return err }
	if err := req.SubmitResponse(actor, in.Response); err != nil { return err }
	return s.Store.SubmitResponse(ctx, id, actor.ID, in.Response, domain.TraceEmployeeResponse)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute HTTP dan handler untuk LV-029 dan LV-031 serta mapping error terkait

Di method `Register`, tambahkan rute `POST /api/v1/leave-requests/{id}/schedule-discussion` dan `POST /api/v1/leave-requests/{id}/respond`. Tambahkan mapping failure untuk error baru `domain.ErrNotRejected`, `domain.ErrInvalidDiscussionDate`, dan `domain.ErrResponseTooLong` dengan kode status HTTP 422/400. Implementasikan method `scheduleDiscussion(w http.ResponseWriter, r *http.Request)` dan `respondRejection(w http.ResponseWriter, r *http.Request)` untuk mendecode input request body, memanggil service application, dan mengembalikan status 200 OK beserta payload response.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-discussion dapat diakses dan menerima payload date
- Endpoint POST /api/v1/leave-requests/{id}/respond dapat diakses dan menerima payload response
- Request dengan actor atau parameter tidak valid menghasilkan error response terstandar dengan status code yang sesuai
- Permintaan sukses mengembalikan status HTTP 200 OK

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-discussion", h.scheduleDiscussion) // LV-029
mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respondRejection)               // LV-031

// Handler implementations:
func (h Handler) scheduleDiscussion(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleDiscussionInput
	if !decode(w, r, &in) { return }
	err := h.Service.ScheduleDiscussion(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Discussion scheduled"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitResponseInput
	if !decode(w, r, &in) { return }
	err := h.Service.SubmitResponse(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Response submitted"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan method API client untuk penjadwalan pembicaraan dan pengiriman tanggapan

Tambahkan method `scheduleDiscussion(id: string, date: string): Promise<void>` dan `submitResponse(id: string, response: string): Promise<void>` pada file klien API frontend (`frontend/lib/api.ts`). Sertakan `discussion_date` dan `employee_response` pada tipe antarmuka `LeaveRequest` TypeScript agar dapat diakses oleh komponen UI.

- Interface LeaveRequest memiliki properti discussion_date dan employee_response
- api.scheduleDiscussion melakukan HTTP POST ke /api/v1/leave-requests/{id}/schedule-discussion dengan body JSON { date }
- api.submitResponse melakukan HTTP POST ke /api/v1/leave-requests/{id}/respond dengan body JSON { response }

```ts
export interface LeaveRequest {
  // existing fields...
  discussion_date?: string | null;
  employee_response?: string;
}

export const api = {
  // existing methods...
  scheduleDiscussion: (id: string, date: string) =>
    request<void>(`/api/v1/leave-requests/${id}/schedule-discussion`, {
      method: 'POST',
      body: JSON.stringify({ date }),
    }),
  submitResponse: (id: string, response: string) =>
    request<void>(`/api/v1/leave-requests/${id}/respond`, {
      method: 'POST',
      body: JSON.stringify({ response }),
    }),
};
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-followup

Tambahkan class CSS untuk form tindak lanjut penjadwalan pembicaraan dan tanggapan karyawan

Tambahkan aturan CSS untuk elemen form tindak lanjut penolakan (`.leave-followup`), label form inline, input tanggal/teks di dalam tabel, tombol aksi kecil (`.leave-button--sm`), helper karakter counter, dan teks tindak lanjut agar selaras dengan styling tabel serta form pengajuan cuti yang sudah ada.

- Class .leave-followup, .leave-followup__row, .leave-button--sm, dan .leave-char-count tersedia di leave.css
- Tampilan form input jadwal dan tanggapan responsif dan rapi di dalam tabel daftar permintaan

```css
.leave-followup {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 6px;
}

.leave-followup__row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.leave-followup textarea {
  font-size: 0.875rem;
  resize: vertical;
}

.leave-button--sm {
  padding: 4px 12px;
  font-size: 0.8125rem;
  border-radius: 999px;
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Sediakan tampilan tindak lanjut (jadwal pembicaraan dan tanggapan) serta form input LV-029 dan LV-031

Perbarui komponen `LeaveList` untuk menerima `actorId` dan `actorRole`. Tambahkan kolom 'Tindak Lanjut' pada tabel. Jika permintaan berstatus `REJECTED`: 
1) Jika aktor adalah Manager (LV-029), tampilkan jadwal pembicaraan jika sudah ada, atau sediakan form input tanggal dengan validasi batas maksimal 7 hari setelah penolakan untuk memanggil `api.scheduleDiscussion`.
2) Jika aktor adalah Employee pemilik permintaan (LV-031), tampilkan tanggapan karyawan jika sudah diisi, atau form textarea maksimal 500 karakter dengan tombol kirim untuk memanggil `api.submitResponse`.
3) Tampilkan juga jadwal pembicaraan dan tanggapan yang sudah ada secara read-only sesuai hak akses.

- Kolom catatan/tindak lanjut menampilkan informasi jadwal pembicaraan dan tanggapan penolakan jika sudah diisi
- Atasan dapat mengisi tanggal diskusi pembicaraan untuk pengajuan yang ditolak
- Karyawan pemilik pengajuan dapat menulis tanggapan penolakan (maksimal 500 karakter) jika pengajuannya ditolak
- Setelah jadwal diskusi atau tanggapan dikirim, callback onUpdated dipanggil untuk me-reload data

```tsx
import { useState } from "react";
import { api, type LeaveRequest } from "@/lib/api";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  actorRole?: "employee" | "manager";
  onUpdated?: () => void;
}

// Di dalam render baris tabel (tr) LeaveList:
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.status === "REJECTED" && (
    <div className="leave-followup">
      {r.discussion_date ? (
        <p><strong>Diskusi:</strong> {r.discussion_date}</p>
      ) : actorRole === "manager" ? (
        <ScheduleDiscussionForm requestId={r.id} onUpdated={onUpdated} />
      ) : null}
      {r.employee_response ? (
        <p><strong>Tanggapan:</strong> {r.employee_response}</p>
      ) : actorRole === "employee" && r.employeeId === actorId ? (
        <SubmitResponseForm requestId={r.id} onUpdated={onUpdated} />
      ) : null}
    </div>
  )}
</td>
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan konteks actorId, actorRole, dan callback reload ke komponen LeaveList

Perbarui pemanggilan `<LeaveList ... />` di dalam `LeaveWorkspace` dengan menyertakan props `actorId={actor.id}`, `actorRole={actor.role}`, dan `onUpdated={reload}` agar komponen tabel daftar pengajuan dapat merender interaksi tindak lanjut LV-029 dan LV-031.

- LeaveList menerima props actorId, actorRole, dan onUpdated dari LeaveWorkspace
- UI melakukan re-fetch data permintaan cuti secara otomatis setelah aksi penjadwalan atau pengiriman tanggapan selesai

```tsx
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorId={actor.id}
  actorRole={actor.role}
  onUpdated={reload}
/>
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest dengan method ScheduleDiscussion dan SubmitResponse

Perbarui fake/mock Store pada package `leavetest` agar memenuhi interface `application.Store` yang baru diperbarui. Tambahkan implementasi method `ScheduleDiscussion(ctx context.Context, id, actorID string, date time.Time, trace string) error` dan `SubmitResponse(ctx context.Context, id, actorID, resp, trace string) error`. Di dalamnya periksa apakah pengajuan berstatus `REJECTED`, update properti `DiscussionDate` atau `EmployeeResponse` pada map `s.Saved`, serta tambahkan event baru ke `s.Log` dengan trace yang bersangkutan ('LV-029' atau 'LV-031').

- Struct `leavetest.Store` mengimplementasikan method `ScheduleDiscussion` dan `SubmitResponse` sesuai kontrak interface `application.Store`.
- Pemanggilan `ScheduleDiscussion` mengupdate `DiscussionDate` dan menambahkan entri ke `Log` dengan trace 'LV-029'.
- Pemanggilan `SubmitResponse` mengupdate `EmployeeResponse` dan mencatat entri ke `Log` dengan trace 'LV-031'.

```go
func (s *Store) ScheduleDiscussion(_ context.Context, id, actorID string, date time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.DiscussionDate = &date
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) SubmitResponse(_ context.Context, id, actorID, resp, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.EmployeeResponse = resp
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestScheduleDiscussionAndResponseValidation

Tambah unit test domain untuk validasi penjadwalan pembicaraan dan tanggapan penolakan

Tambahkan pengujian unit di `leave_request_test.go` untuk menguji method domain `ScheduleDiscussion` dan `SubmitResponse`. Uji aturan: 1) `ScheduleDiscussion` menolak jika aktor bukan manager (`ErrForbidden`), jika status bukan REJECTED (`ErrNotRejected`), atau jika tanggal diskusi di luar rentang 0-7 hari sejak `DecidedAt` (`ErrInvalidDiscussionDate`). 2) `SubmitResponse` menolak jika aktor bukan pemilik pengajuan (`ErrForbidden`), jika status bukan REJECTED (`ErrNotRejected`), atau jika panjang tanggapan melebihi 500 karakter (`ErrResponseTooLong`).

- `ScheduleDiscussion` berhasil saat rentang tanggal 0-7 hari setelah tanggal keputusan penolakan.
- `ScheduleDiscussion` menghasilkan `ErrInvalidDiscussionDate` jika tanggal diskusi lebih dari 7 hari atau sebelum tanggal penolakan.
- `SubmitResponse` menolak teks dengan lebih dari 500 karakter dengan `ErrResponseTooLong`.
- `SubmitResponse` dan `ScheduleDiscussion` menolak pengajuan yang bukan berstatus REJECTED.

```go
func TestScheduleDiscussionRules(t *testing.T) {
	req := domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &now}
	manager := domain.Employee{ID: "e-budi", Role: domain.RoleManager}
	
	// Date > 7 days rejected
	err := req.ScheduleDiscussion(manager, now.AddDate(0, 0, 8))
	if !errors.Is(err, domain.ErrInvalidDiscussionDate) {
		t.Fatalf("want ErrInvalidDiscussionDate, got %v", err)
	}

	// Valid date within 7 days
	if err := req.ScheduleDiscussion(manager, now.AddDate(0, 0, 3)); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestSubmitResponseRules(t *testing.T) {
	req := domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusRejected}
	employee := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	
	longResp := string(make([]rune, 501))
	if err := req.SubmitResponse(employee, longResp); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceScheduleDiscussionAndResponse

Tambah unit test pada application service untuk alur LV-029 dan LV-031

Tambahkan pengujian unit di `service_test.go` untuk method `Service.ScheduleDiscussion` dan `Service.SubmitResponse`. Verifikasi bahwa pemanggilan yang valid menyimpan data ke store dan menghasilkan event dengan trace BPMN yang sesuai (`LV-029` untuk penjadwalan dan `LV-031` untuk pengiriman tanggapan). Pastikan format tanggal yang salah pada penjadwalan mengembalikan `ErrBadDate`.

- `svc.ScheduleDiscussion` berhasil dan mencatat event trace 'LV-029' pada store.
- `svc.SubmitResponse` berhasil dan mencatat event trace 'LV-031' pada store.
- `svc.ScheduleDiscussion` dengan format tanggal tidak valid mengembalikan `ErrBadDate`.

```go
func TestScheduleDiscussionStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &now}
	store.Saved["r1"] = req

	svc := service(store)
	err := svc.ScheduleDiscussion(context.Background(), "e-budi", "r1", ScheduleDiscussionInput{Date: "2026-11-12"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceScheduleDiscussion {
		t.Fatalf("want LV-029 event, got %+v", store.Log)
	}
}

func TestSubmitResponseStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected}
	store.Saved["r1"] = req

	svc := service(store)
	err := svc.SubmitResponse(context.Background(), "e-rina", "r1", SubmitResponseInput{Response: "Mengerti, terima kasih."})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceEmployeeResponse {
		t.Fatalf("want LV-031 event, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestScheduleDiscussionAndResponseEndpoints

Tambah integration test HTTP handler untuk endpoint LV-029 dan LV-031

Tambahkan pengujian unit/integrasi handler di `handler_test.go` untuk endpoint `POST /api/v1/leave-requests/{id}/schedule-discussion` dan `POST /api/v1/leave-requests/{id}/respond`. Uji skenario sukses: 1) Atasan melakukan POST penjadwalan tanggal yang valid dan menerima respon HTTP 200, 2) Karyawan melakukan POST tanggapan dan menerima HTTP 200. Uji skenario validasi error: tanggal pembicaraan melewati batas 7 hari mengembalikan HTTP 422/400 dan tanggapan melebihi 500 karakter mengembalikan HTTP 422/400.

- Endpoint POST `/api/v1/leave-requests/{id}/schedule-discussion` mengembalikan HTTP 200 saat dijadwalkan oleh atasan dengan tanggal valid.
- Endpoint POST `/api/v1/leave-requests/{id}/respond` mengembalikan HTTP 200 saat direspons oleh karyawan bersangkutan.
- Respons error mengembalikan kode status 400 atau 422 saat validasi domain gagal.

```go
func TestScheduleDiscussionAndRespondEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: &now}
	store.Saved["r1"] = req
	h := server(store)

	// Manager schedules discussion (LV-029)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-discussion", "e-budi", `{"date":"2026-11-12"}`)
	if code != http.StatusOK {
		t.Fatalf("schedule discussion: got %d, want 200", code)
	}

	// Employee responds to rejection (LV-031)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond", "e-rina", `{"response":"Baik, saya terima."}`)
	if code != http.StatusOK {
		t.Fatalf("respond rejection: got %d, want 200", code)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestScheduleDiscussionAndResponsePersistence

Tambah integration test Store postgres untuk persistensi LV-029 dan LV-031

Tambahkan test integrasi database di `store_test.go` untuk menguji method `ScheduleDiscussion` dan `SubmitResponse`. Jalankan alur: simpan pengajuan, lakukan penolakan, lalu panggil `ScheduleDiscussion` dan `SubmitResponse`. Verifikasi bahwa data `discussion_date` dan `employee_response` tersimpan pada tabel `leave_requests`, serta periksa tabel `leave_events` bahwa trace `LV-029` dan `LV-031` tercatat dalam transaksi.

- Store berhasil memperbarui `discussion_date` dan `employee_response` pada pengajuan berstatus REJECTED.
- Event tersimpan di `leave_events` dengan trace 'LV-029' dan 'LV-031'.
- Constraint database `leave_requests_employee_response_len` dan `leave_requests_discussion_date_window` terpenuhi saat valid.

```go
func TestScheduleDiscussionAndSubmitResponse(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	// ... siapkan data rejected request r1 ...
	discDate := time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC)
	if err := store.ScheduleDiscussion(ctx, created.ID, "e-budi", discDate, "LV-029"); err != nil {
		t.Fatalf("ScheduleDiscussion: %v", err)
	}
	if err := store.SubmitResponse(ctx, created.ID, "e-rina", "Saya mengerti alasannya", "LV-031"); err != nil {
		t.Fatalf("SubmitResponse: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.EmployeeResponse != "Saya mengerti alasannya" || loaded.DiscussionDate == nil {
		t.Fatalf("load rejected followups: %v %+v", err, loaded)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-list.test.tsx

Buat unit test komponen LeaveList untuk form tindak lanjut penolakan

Buat file test baru `leave-list.test.tsx` untuk menguji interaksi tindak lanjut pengajuan yang ditolak (LV-029 dan LV-031): 1) Untuk permintaan status REJECTED, jika aktor adalah manajer, form penjadwalan pembicaraan muncul dan memanggil `api.scheduleDiscussion` saat submit; 2) Jika aktor adalah karyawan pemilik permintaan, textarea tanggapan muncul dan memanggil `api.submitResponse` saat submit; 3) Nilai yang sudah tersimpan ditampilkan dalam tabel secara read-only.

- Karyawan melihat form tanggapan pada pengajuan miliknya yang berstatus REJECTED dan tombol submit memanggil `api.submitResponse`.
- Manajer melihat form penjadwalan pembicaraan pada pengajuan REJECTED dan tombol submit memanggil `api.scheduleDiscussion`.
- Data pembicaraan dan tanggapan yang sudah tersimpan ditampilkan di tabel.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveList } from "./leave-list";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "REJECTED",
  reviewNote: "Kurang staf",
  createdAt: "2026-11-10T00:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveList follow-ups", () => {
  it("allows employee to submit rejection response", async () => {
    const submit = vi.spyOn(api.api, "submitResponse").mockResolvedValue();
    const reload = vi.fn();
    render(<LeaveList title="Permintaan saya" requests={[rejectedReq]} showEmployee={false} actorId="e-rina" actorRole="employee" onUpdated={reload} />);

    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText("Tulis tanggapan..."), "Baik, saya mengerti");
    await user.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(submit).toHaveBeenCalledWith("r1", "Baik, saya mengerti");
  });
});
```

## Risiko

- BPMN memodelkan parallel join (GW-LV-LANJUTAN-JOIN) sebelum LV-007, namun tidak mendefinisikan apakah permintaan cuti berstatus ditolak harus menunggu kedua aksi (LV-029 dan LV-031) selesai terlebih dahulu sebelum karyawan dapat melihat status akhir di LV-007, atau apakah keduanya opsional.
- BPMN memiliki parallel join (GW-LV-LANJUTAN-JOIN) setelah LV-004, LV-029, dan LV-031 sebelum menuju LV-007, namun BPMN tidak menjelaskan apakah kedua tindakan tindak lanjut (LV-029 dan LV-031) wajib diselesaikan sebelum karyawan dapat melihat keputusan cuti di LV-007 atau jika salah satu opsional.
- BPMN tidak mendefinisikan batasan tanggal penjadwalan pembicaraan ketika hari ke-7 setelah penolakan jatuh pada hari libur atau akhir pekan.
- BPMN tidak mendefinisikan apakah karyawan wajib menanggapi sebelum proses dianggap selesai atau bersifat opsional, dan bagaimana jika karyawan tidak menanggapi dalam kurun waktu tertentu.
- Apakah atasan boleh menjadwalkan ulang (reschedule) pembicaraan jika tanggal sudah ditetapkan sebelumnya?
- Apakah karyawan dapat mengubah atau mengirim tanggapan lebih dari satu kali jika tanggapan awal telah dikirimkan?
- Apakah ada tenggat waktu (deadline) maksimal bagi karyawan untuk mengirim tanggapan setelah cuti ditolak?
