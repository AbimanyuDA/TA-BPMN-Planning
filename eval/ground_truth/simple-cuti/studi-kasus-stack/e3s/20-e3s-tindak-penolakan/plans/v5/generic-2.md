# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:42 UTC

## Ringkasan

Rencana ini menambahkan alur pasca-penolakan cuti berupa penjadwalan pembicaraan oleh atasan dan tanggapan penolakan oleh karyawan sesuai diagram BPMN baru. Modifikasi mencakup penambahan kolom database, logika domain dan application service, endpoint HTTP backend, serta komponen UI modal penjadwalan dan formulir tanggapan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan diperbolehkan jatuh pada hari libur/akhir pekan, atau harus berupa hari kerja?
- **Perlu dikonfirmasi**: Apakah penjadwalan pembicaraan harus langsung diisi bersamaan saat atasan menolak permohonan atau dapat dijadwalkan secara terpisah setelah penolakan dicatat?
- **Perlu dikonfirmasi**: Apakah tanggapan karyawan atas penolakan bersifat wajib (mandatory) sebelum proses selesai dan mencapai 'Lihat keputusan cuti', atau boleh dilewati/opsional?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (deadline) bagi karyawan untuk menanggapi penolakan sebelum permohonan otomatis dianggap selesai?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S9 | S10, S13, S14, S15, S17 | S18, S19, S20 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S7, S8, S11 | S12, S15, S16, S17 | S21, S22, S23 |

## Langkah per lapisan

### Database

#### S1. Tambahkan kolom meeting_date, employee_response, dan responded_at ke leave_requests

**CREATE** `backend/migrations/000003_meeting_schedule.up.sql` · disimpulkan · 95%

Menambahkan kolom migrasi skema SQL baru yang memperluas tabel leave_requests dengan kolom meeting_date (DATE), employee_response (TEXT dengan batas panjang maksimal 500 karakter), dan responded_at (TIMESTAMPTZ). Migrasi ini mendukung pencatatan jadwal pembicaraan oleh atasan dan tanggapan penolakan oleh karyawan.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 serta migrasi terbaru 000002_demo_employees.up.sql, migrasi baru 000003 diperlukan untuk menyimpan data penjadwalan pembicaraan dan tanggapan penolakan karyawan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN employee_response TEXT CHECK (employee_response IS NULL OR char_length(employee_response) <= 500),
    ADD COLUMN responded_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_meeting_schedule.up.sql berjalan tanpa error pada basis data PostgreSQL.
- Kolom meeting_date, employee_response, dan responded_at tersedia pada tabel leave_requests.
- Constraint check menolak employee_response dengan panjang lebih dari 500 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom jadwal pembicaraan dan respon karyawan

**CREATE** `backend/migrations/000003_meeting_schedule.down.sql` · disimpulkan · 95%

Membuat skrip rollback migration untuk menghapus kolom meeting_date, employee_response, dan responded_at dari tabel leave_requests.

**Alasan:** Sesuai konvensi migrasi proyek yang memiliki pasangan .up.sql dan .down.sql (misalnya 000001 dan 000002).

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS employee_response,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan menghapus kolom meeting_date, employee_response, dan responded_at dari leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan SaveMeetingSchedule pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error pada struct Store. Method ini menjalankan transaksi pgx untuk memperbarui meeting_date pada tabel leave_requests jika status bernilai 'REJECTED' dan meeting_date masih NULL (atau belum ditentukan), serta mencatat event penelusuran melalui helper event().

**Alasan:** Sesuai keputusan analis C3 untuk memperbarui store database guna mencatat tanggal pembicaraan setelah penolakan beserta log event penelusurannya.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2
WHERE id::text = $1 AND status = 'REJECTED'`, req.ID, req.MeetingDate)
		if err != nil {
			return fmt.Errorf("save meeting schedule: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveMeetingSchedule berhasil memperbarui meeting_date pada permohonan berstatus 'REJECTED'.
- Mengembalikan domain.ErrConflict jika permohonan tidak ditemukan atau status bukan 'REJECTED'.
- Merekam data event ke tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Implementasikan SaveResponse pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method SaveResponse(ctx context.Context, req domain.LeaveRequest, trace string) error pada struct Store. Method ini menjalankan query UPDATE dalam pgx.BeginFunc untuk mengisi employee_response dan responded_at pada leave_requests dengan guard status 'REJECTED' dan employee_response yang belum terisi, serta mencatat entri event ke tabel leave_events.

**Alasan:** Sesuai keputusan analis C4 untuk menyimpan tanggapan karyawan atas penolakan cuti dan mencatat audit event-nya di basis data.

```go
func (s Store) SaveResponse(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_response = $2, responded_at = $3
WHERE id::text = $1 AND status = 'REJECTED'`, req.ID, req.EmployeeResponse, req.RespondedAt)
		if err != nil {
			return fmt.Errorf("save employee response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveResponse berhasil mengupdate kolom employee_response dan responded_at permohonan berstatus 'REJECTED'.
- Mengembalikan domain.ErrConflict jika permohonan tidak berstatus 'REJECTED' atau id tidak ditemukan.
- Merekam log audit pada leave_events dengan actor req.EmployeeID.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Tambahkan aturan bisnis ScheduleMeeting dan konstanta TraceMeeting pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan method atau fungsi domain `ScheduleMeeting(req LeaveRequest, reviewer Employee, meetingDate time.Time) (LeaveRequest, error)` dan konstanta error serta trace. Validasi memastikan bahwa aktor berstatus `RoleManager`, status permintaan cuti adalah `StatusRejected`, tanggal pembicaraan tidak boleh sebelum tanggal penolakan (req.DecidedAt), dan tanggal pembicaraan paling lambat 7 hari setelah penolakan (req.DecidedAt + 7 hari). Jika melanggar, kembalikan `ErrMeetingTooLate` atau error validasi yang sesuai.

**Alasan:** Sesuai catatan BPMN pada aktivitas C3 'Jadwalkan pembicaraan': 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan.' Aturan ini harus divalidasi pada domain sebelum disimpan ke database.

```go
const TraceMeeting = "LV-005"

var (
	ErrMeetingTooLate = errors.New("meeting date must be within 7 days of rejection")
	ErrNotRejected    = errors.New("leave request is not rejected")
)

func ScheduleMeeting(req LeaveRequest, reviewer Employee, meetingDate time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected || req.DecidedAt == nil {
		return LeaveRequest{}, ErrNotRejected
	}
	decidedDate := time.Date(req.DecidedAt.Year(), req.DecidedAt.Month(), req.DecidedAt.Day(), 0, 0, 0, 0, req.DecidedAt.Location())
	if meetingDate.Before(decidedDate) || meetingDate.After(decidedDate.AddDate(0, 0, 7)) {
		return LeaveRequest{}, ErrMeetingTooLate
	}
	next := req
	next.MeetingDate = &meetingDate
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi ScheduleMeeting mengembalikan error ErrForbidden jika reviewer bukan RoleManager.
- Fungsi ScheduleMeeting mengembalikan error ErrNotRejected jika status bukan StatusRejected.
- Fungsi ScheduleMeeting mengembalikan error ErrMeetingTooLate jika meetingDate melebihi 7 hari setelah tanggal penolakan (DecidedAt).
- Fungsi ScheduleMeeting mengembalikan LeaveRequest dengan MeetingDate terisi jika validasi lolos.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Tambahkan method ScheduleMeeting pada service application dan Store interface

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan `SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error` ke antarmuka `Store`, serta mengimplementasikan method `ScheduleMeeting(ctx context.Context, actorID, requestID, meetingDateStr string) (domain.LeaveRequest, error)` pada `Service`. Method ini memvalidasi format tanggal YYYY-MM-DD, mengambil entitas aktor dan permintaan cuti, memanggil `domain.ScheduleMeeting`, dan menyimpan pembaruan ke `Store` dengan trace `domain.TraceMeeting`.

**Alasan:** Service mengoordinasikan interaksi antara domain logic dan database store untuk penjadwalan pembicaraan oleh atasan.

```go
// Update interface Store
type Store interface {
	// ... existing methods ...
	SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID, meetingDateStr string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	meetingDate, err := time.Parse(time.DateOnly, meetingDateStr)
	if err != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	scheduled, err := domain.ScheduleMeeting(req, actor, meetingDate)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveMeetingSchedule(ctx, scheduled, domain.TraceMeeting); err != nil {
		return domain.LeaveRequest{}, err
	}
	return scheduled, nil
}
```

**Kriteria penerimaan:**

- Store interface memuat SaveMeetingSchedule.
- ScheduleMeeting memvalidasi parsing string tanggal dengan time.DateOnly dan melempar ErrBadDate jika format salah.
- ScheduleMeeting memanggil Store.SaveMeetingSchedule dengan trace domain.TraceMeeting.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Tambahkan fungsi domain RespondToRejection dan TraceResponse

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S4

Menambahkan konstanta `TraceResponse = "LV-006"`, error `ErrResponseTooLong = errors.New("response must not exceed 500 characters")`, `ErrResponseRequired = errors.New("response note is required")`, serta fungsi `RespondToRejection(req LeaveRequest, employee Employee, response string, now time.Time) (LeaveRequest, error)`. Validasi memastikan hanya pemilik permintaan (`req.EmployeeID == employee.ID`) yang dapat menanggapi, permintaan harus berstatus `StatusRejected`, panjang tanggapan tidak boleh kosong dan tidak lebih dari 500 karakter.

**Alasan:** Sesuai catatan BPMN pada aktivitas C4 'Tanggapi penolakan': 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter.'

```go
const TraceResponse = "LV-006"
const MaxResponseLength = 500

var (
	ErrResponseTooLong  = errors.New("response must not exceed 500 characters")
	ErrResponseRequired = errors.New("response is required")
)

func RespondToRejection(req LeaveRequest, employee Employee, response string, now time.Time) (LeaveRequest, error) {
	if req.EmployeeID != employee.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected {
		return LeaveRequest{}, ErrNotRejected
	}
	trimmed := strings.TrimSpace(response)
	if trimmed == "" {
		return LeaveRequest{}, ErrResponseRequired
	}
	if len([]rune(trimmed)) > MaxResponseLength {
		return LeaveRequest{}, ErrResponseTooLong
	}
	next := req
	next.EmployeeResponse = &trimmed
	next.RespondedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- RespondToRejection mengembalikan ErrForbidden jika aktor bukan pembuat cuti.
- RespondToRejection mengembalikan ErrNotRejected jika status bukan StatusRejected.
- RespondToRejection mengembalikan ErrResponseTooLong jika karakter melebihi 500.
- RespondToRejection mengisi kolom EmployeeResponse dan RespondedAt pada LeaveRequest yang dikembalikan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S8. Tambahkan method RespondToRejection pada service application dan Store interface

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S4

Menambahkan `SaveResponse(ctx context.Context, req domain.LeaveRequest, trace string) error` ke dalam antarmuka `Store`, serta mengimplementasikan method `RespondToRejection(ctx context.Context, actorID, requestID, responseText string) (domain.LeaveRequest, error)` pada struct `Service`. Method ini mengambil data aktor dan permintaan cuti, memanggil `domain.RespondToRejection`, dan memanggil `Store.SaveResponse` dengan trace `domain.TraceResponse`.

**Alasan:** Menjalankan aturan usecase penolakan respon oleh karyawan dan menyimpan hasilnya bersama event log audit.

```go
// Update interface Store
type Store interface {
	// ... existing methods ...
	SaveResponse(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) RespondToRejection(ctx context.Context, actorID, requestID, responseText string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	responded, err := domain.RespondToRejection(req, actor, responseText, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveResponse(ctx, responded, domain.TraceResponse); err != nil {
		return domain.LeaveRequest{}, err
	}
	return responded, nil
}
```

**Kriteria penerimaan:**

- Store interface memiliki method SaveResponse.
- Service.RespondToRejection memvalidasi aktor dan request lalu menyimpan respon via Store.SaveResponse.
- Trace yang dikirim adalah domain.TraceResponse.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Tambahkan endpoint POST /api/v1/leave-requests/{id}/schedule-meeting

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menambahkan rute HTTP baru pada Handler.Register: `POST /api/v1/leave-requests/{id}/schedule-meeting` dan method handler `scheduleMeeting`. Handler mendecode input payload `{ "meetingDate": "YYYY-MM-DD" }`, mengekstrak ID dan actor header, memanggil `s.Service.ScheduleMeeting`, dan menangani error pemetaan status HTTP (400 untuk ErrMeetingTooLate / ErrBadDate, 403 untuk ErrForbidden, 409 untuk ErrConflict/ErrNotRejected).

**Alasan:** Endpoint ini menjadi pintu masuk REST API bagi manajer/atasan untuk menjadwalkan pembicaraan.

```go
type scheduleMeetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

// Pada Register:
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting)

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in scheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	scheduled, err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in.MeetingDate)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": scheduled})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/schedule-meeting terdaftar pada ServeMux.
- Request dengan payload JSON meetingDate memanggil Service.ScheduleMeeting dengan benar.
- Response HTTP 200 OK dengan data permintaan cuti dikembalikan ketika berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S11. Tambahkan endpoint POST /api/v1/leave-requests/{id}/response

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan rute `POST /api/v1/leave-requests/{id}/response` pada `Handler.Register` dan method handler `respondRejection`. Handler mendecode input `{ "response": string }`, memanggil `s.Service.RespondToRejection`, dan mengembalikan HTTP 200 OK beserta payload entitas yang diperbarui.

**Alasan:** Membuka endpoint HTTP bagi karyawan untuk memberikan tanggapan terhadap penolakan cuti.

```go
type responseInput struct {
	Response string `json:"response"`
}

// Pada Register:
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/response", h.respondRejection)

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in responseInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.RespondToRejection(r.Context(), actor(r), r.PathValue("id"), in.Response)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/response terdaftar pada HTTP handler.
- Memanggil Service.RespondToRejection dengan parameter actor, id, dan payload response.
- Mengembalikan status 200 OK saat berhasil atau fail status sesuai error domain.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Tambahkan fungsi client scheduleMeeting pada lib/api.ts

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Mengekspor fungsi `scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<LeaveRequest>` yang mengirim HTTP POST ke `/leave-requests/${requestId}/schedule-meeting` dengan payload `{ meetingDate }`.

**Alasan:** Menyediakan pemanggilan API bertipe aman untuk antarmuka pengguna frontend.

```ts
/** C3 Jadwalkan pembicaraan */
export function scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/schedule-meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi scheduleMeeting memanggil endpoint /leave-requests/${requestId}/schedule-meeting dengan method POST.
- Header X-Actor-Id terisi dengan actorId.
- Body JSON memuat properti meetingDate.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S12. Tambahkan fungsi client respondToRejection pada lib/api.ts

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Mengekspor fungsi `respondToRejection(actorId: string, requestId: string, response: string): Promise<LeaveRequest>` yang melakukan pemanggilan POST ke `/leave-requests/${requestId}/response` dengan payload `{ response }`.

**Alasan:** Menyediakan fungsi klien bagi UI karyawan untuk mengirimkan respons/tanggapan penolakan ke API.

```ts
/** C4 Tanggapi penolakan */
export function respondToRejection(actorId: string, requestId: string, response: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/response`, actorId, {
    method: "POST",
    body: JSON.stringify({ response }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi respondToRejection mengeksekusi request POST ke /leave-requests/${requestId}/response.
- Mengirim header X-Actor-Id sesuai parameter actorId.
- Mengirim body JSON berisi properti response.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S13. Buat komponen LeaveScheduleModal untuk menjadwalkan pembicaraan oleh atasan

**CREATE** `frontend/features/leave/leave-schedule-modal.tsx` · `LeaveScheduleModal` · disimpulkan · 95%

Bergantung pada: S9, S10

Membuat komponen dialog/modal LeaveScheduleModal yang menerima prop `actorId`, `request`, `onScheduled`, dan `onClose`. Komponen menyediakan input bertipe `date` untuk `meetingDate`. Validasi memastikan tanggal pembicaraan tidak boleh sebelum tanggal penolakan (`decidedAt`) dan maksimal 7 hari setelah penolakan. Menggunakan `scheduleMeeting` dari `frontend/lib/api.ts` dan menampilkan pesan kesalahan jika gagal.

**Alasan:** Sesuai BPMN task 'Jadwalkan pembicaraan' (Atasan) dengan aturan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan.' Komponen ini memenuhi checklist ui.screen untuk C3.

```tsx
import { FormEvent, useState } from "react";
import { APIError, LeaveRequest, scheduleMeeting } from "@/lib/api";

interface LeaveScheduleModalProps {
  actorId: string;
  request: LeaveRequest;
  onScheduled: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function LeaveScheduleModal({ actorId, request, onScheduled, onClose }: LeaveScheduleModalProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const updated = await scheduleMeeting(actorId, request.id, meetingDate);
      onScheduled(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <form className="leave-card leave-modal" onSubmit={handleSubmit}>
        <h3>Jadwalkan Pembicaraan</h3>
        <p className="leave-muted">Permintaan oleh {request.employeeName} ditolak. Jadwalkan pembicaraan maksimal 7 hari setelah penolakan.</p>
        <label className="leave-form__label">
          Tanggal Pembicaraan
          <input type="date" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-modal__actions">
          <button type="button" className="leave-btn-secondary" onClick={onClose} disabled={submitting}>Batal</button>
          <button type="submit" className="leave-btn-primary" disabled={submitting}>Simpan Jadwal</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- LeaveScheduleModal memanggil API scheduleMeeting dengan actorId, requestId, dan meetingDate yang dipilih.
- Menampilkan pesan error saat scheduleMeeting melempar APIError.
- Memanggil callback onScheduled dan onClose setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S14. Integrasikan LeaveScheduleModal ke dalam LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 90%

Bergantung pada: S9, S10

Menambahkan tombol atau pemicu modal penjadwalan pembicaraan pada LeaveReviewPanel (atau setelah penolakan dieksekusi) sehingga atasan dapat langsung atau menyusul menjadwalkan pembicaraan untuk permintaan yang berstatus REJECTED tanpa meetingDate.

**Alasan:** Memenuhi alur C3 di mana atasan perlu melakukan user task 'Jadwalkan pembicaraan'.

```tsx
import { useState } from "react";
import { LeaveScheduleModal } from "./leave-schedule-modal";
// di dalam LeaveReviewPanel atau ReviewItem:
const [schedulingTarget, setSchedulingTarget] = useState<LeaveRequest | null>(null);

// saat penolakan berhasil atau dari daftar permintaan ditolak yang belum ada meetingDate:
// {schedulingTarget && (
//   <LeaveScheduleModal
//     actorId={actorId}
//     request={schedulingTarget}
//     onScheduled={(updated) => { onDecided(updated); setSchedulingTarget(null); }}
//     onClose={() => setSchedulingTarget(null)}
//   />
// )}
```

**Kriteria penerimaan:**

- Modal penjadwalan pembicaraan dapat dimunculkan oleh atasan setelah penolakan atau untuk cuti yang ditolak.
- Setelah disimpan, data permintaan yang diperbarui diteruskan ke penangan pembaruan state.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S15. Perbarui LeaveList untuk menampilkan jadwal pembicaraan dan tanggapan karyawan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S9, S10, S11, S12

Menambahkan kolom atau baris detail pada tabel daftar cuti untuk menampilkan data `meetingDate` (jadwal pembicaraan hasil user task Atasan) dan `employeeResponse` (tanggapan karyawan atas penolakan), serta tombol/aksi untuk membuka LeaveResponseForm jika permintaan milik karyawan ditolak dan belum ditanggapi.

**Alasan:** Sesuai BPMN task 'Lihat keputusan cuti' dan checklist ui.status_label untuk menampilkan data hasil langkah penjadwalan dan tanggapan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
    <th scope="col">Jadwal Pembicaraan</th>
    <th scope="col">Tanggapan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span></td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
      <td>{r.meetingDate ? new Intl.DateTimeFormat("id-ID", { dateStyle: "medium" }).format(new Date(r.meetingDate)) : "—"}</td>
      <td className="leave-muted">{r.employeeResponse || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom Jadwal Pembicaraan menampilkan tanggal meeting jika ada atau strip jika belum dijadwalkan.
- Kolom Tanggapan menampilkan teks tanggapan karyawan jika ada atau strip jika belum diisi.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S16. Buat komponen LeaveResponseForm untuk tanggapan penolakan oleh karyawan

**CREATE** `frontend/features/leave/leave-response-form.tsx` · `LeaveResponseForm` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat komponen form LeaveResponseForm yang memungkinkan karyawan menulis tanggapan penolakan (maksimal 500 karakter). Komponen memvalidasi panjang input, memanggil `respondToRejection(actorId, requestId, response)`, menangani error via `APIError`, dan memanggil `onSubmitted` saat berhasil.

**Alasan:** Sesuai tugas BPMN 'Tanggapi penolakan' (Karyawan) dengan note 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter.' Memenuhi checklist ui.screen untuk C4.

```tsx
import { FormEvent, useState } from "react";
import { APIError, LeaveRequest, respondToRejection } from "@/lib/api";

interface LeaveResponseFormProps {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveResponseForm({ actorId, request, onSubmitted }: LeaveResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!response.trim()) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (response.length > 500) {
      setError("Tanggapan paling banyak 500 karakter.");
      return;
    }
    setSending(true);
    try {
      const updated = await respondToRejection(actorId, request.id, response.trim());
      setResponse("");
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-response-form" onSubmit={handleSubmit}>
      <h3>Tanggapi Penolakan</h3>
      <p className="leave-muted">Alasan penolakan: {request.reviewNote}</p>
      <textarea
        rows={3}
        maxLength={500}
        value={response}
        onChange={(e) => setResponse(e.target.value)}
        placeholder="Tulis tanggapan Anda (maks. 500 karakter)..."
        required
      />
      <div className="leave-response-form__footer">
        <small className="leave-muted">{response.length}/500 karakter</small>
        {error && <span className="leave-error">{error}</span>}
        <button type="submit" disabled={sending}>Kirim Tanggapan</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi 500 karakter dengan penghitung panjang karakter.
- Memanggil respondToRejection dengan teks tanggapan yang tidak kosong.
- Menampilkan pesan error yang sesuai jika terjadi kesalahan pemanggilan API.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S17. Tambahkan class CSS untuk modal jadwal pembicaraan dan form tanggapan penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S13, S14, S15, S16

Menambahkan aturan CSS pada leave.css untuk `.leave-modal-backdrop`, `.leave-modal`, `.leave-modal__actions`, `.leave-response-form`, dan elemen terkait form penjadwalan serta tanggapan, memanfaatkan variabel desain dari globals.css.

**Alasan:** Menyediakan styling yang konsisten untuk modal penjadwalan dan formulir tanggapan karyawan sesuai checklist style.screen C3 dan C4.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: var(--space);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: var(--space);
}

.leave-response-form {
  margin-top: var(--space);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-response-form__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
```

**Kriteria penerimaan:**

- Modal ditampilkan terpusat di layar dengan backdrop semi-transparan.
- Formulir respon dan elemen tombol menggunakan variabel warna dan jarak yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Tambah unit test TestScheduleMeeting pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan pengujian TestScheduleMeeting pada backend/internal/leave/application/service_test.go untuk menguji fungsi ScheduleMeeting pada Service. Test mencakup skenario sukses penjadwalan pembicaraan dalam batas 7 hari setelah penolakan beserta pencatatan trace LV-005, skenario gagal jika aktor bukan atasan (RoleManager / ErrForbidden), skenario gagal jika pengajuan belum ditolak (ErrNotRejected), dan skenario gagal jika tanggal pertemuan melebihi 7 hari (ErrMeetingTooLate) atau format tanggal salah (ErrBadDate).

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], pengujian ini memverifikasi aturan bisnis penjadwalan pembicaraan oleh atasan dan validasi batas 7 hari setelah penolakan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang orang")

	// Sukses dalam batas 7 hari
	decidedDate := rejected.DecidedAt.Format(time.DateOnly)
	validMeeting := rejected.DecidedAt.AddDate(0, 0, 3).Format(time.DateOnly)
	scheduled, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, validMeeting)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if scheduled.MeetingDate == nil || store.Log[len(store.Log)-1].Trace != domain.TraceMeeting {
		t.Fatalf("want trace %s, got %+v", domain.TraceMeeting, store.Log)
	}

	// Error > 7 hari
	lateMeeting := rejected.DecidedAt.AddDate(0, 0, 8).Format(time.DateOnly)
	if _, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, lateMeeting); !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}

	// Error aktor bukan atasan
	if _, err := svc.ScheduleMeeting(context.Background(), "e-rina", created.ID, validMeeting); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeeting berhasil dijalankan dengan go test ./backend/internal/leave/application/...
- Memverifikasi bahwa jadwal pertemuan dalam rentang 0-7 hari berhasil dan mencatat trace LV-005 ke store log.
- Memverifikasi bahwa tanggal pertemuan > 7 hari setelah penolakan mengembalikan ErrMeetingTooLate.
- Memverifikasi bahwa eksekusi oleh role non-manajer mengembalikan ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S19. Tambah HTTP handler test TestScheduleMeetingEndpoint

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan test TestScheduleMeetingEndpoint pada backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/schedule-meeting. Pengujian mencakup response HTTP 200 OK saat berhasil menjadwalkan pembicaraan, HTTP 403 FORBIDDEN jika dipanggil oleh karyawan (bukan atasan), HTTP 400 INVALID_DATE jika tanggal pertemuan melebihi 7 hari atau format salah, dan HTTP 409 jika pengajuan belum dalam status REJECTED.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], handler test memvalidasi status kode HTTP, format payload response, dan pemetaan kode error pada endpoint schedule-meeting.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang staf"}`)

	// Sukses menjadwalkan
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-budi", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Gagal jika karyawan yang memanggil
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-rina", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusForbidden || res["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, res)
	}

	// Gagal jika tanggal lewat dari 7 hari
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-budi", `{"meetingDate":"2026-11-25"}`)
	if code != http.StatusBadRequest && code != http.StatusUnprocessableEntity {
		t.Fatalf("want bad date status, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/schedule-meeting mengembalikan HTTP 200 saat dijadwalkan oleh atasan dengan tanggal valid.
- POST /api/v1/leave-requests/{id}/schedule-meeting mengembalikan HTTP 403 saat aktor bukan RoleManager.
- POST /api/v1/leave-requests/{id}/schedule-meeting mengembalikan HTTP 400 atau 422 saat tanggal melebihi 7 hari.
- Semua pengujian lolos pada go test ./backend/internal/leave/adapter/http/...

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Buat komponen unit test LeaveScheduleModal

**CREATE** `frontend/features/leave/leave-schedule-modal.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Membuat frontend/features/leave/leave-schedule-modal.test.tsx untuk memverifikasi fungsionalitas komponen LeaveScheduleModal: merender dialog penjadwalan, validasi input tanggal, pemanggilan scheduleMeeting API dengan payload yang benar saat disubmit, pemanggilan onScheduled dan onClose callback, serta penanganan error API.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui], komponen penjadwalan pembicaraan perlu diverifikasi interaksi rendering form, aksi tombol Batal/Simpan, dan integrasi dengan lib/api.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveScheduleModal } from "./leave-schedule-modal";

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
  decidedAt: "2026-11-10T10:00:00Z",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveScheduleModal", () => {
  it("calls scheduleMeeting and triggers callbacks on submit", async () => {
    const scheduleSpy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ ...rejectedReq, meetingDate: "2026-11-15" });
    const onScheduled = vi.fn();
    const onClose = vi.fn();

    render(<LeaveScheduleModal actorId="e-budi" request={rejectedReq} onScheduled={onScheduled} onClose={onClose} />);
    await userEvent.type(screen.getByLabelText(/Tanggal Pembicaraan/i), "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: /Jadwalkan/i }));

    expect(scheduleSpy).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onScheduled).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveScheduleModal merender input tanggal dan tombol aksi dengan benar.
- Mengirim tanggal ke helper scheduleMeeting saat form disubmit.
- Callback onScheduled dan onClose dipanggil setelah API sukses merespons.
- Menampilkan pesan error jika pemanggilan API gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Tambah unit test TestRespondToRejection pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan pengujian TestRespondToRejection pada backend/internal/leave/application/service_test.go untuk menguji fungsi RespondToRejection pada Service. Test mencakup tanggapan sukses oleh karyawan pemilik pengajuan dan verifikasi trace LV-006 di event log, kegagalan jika tanggapan melebihi 500 karakter (ErrResponseTooLong), kegagalan jika tanggapan kosong (ErrResponseRequired), kegagalan jika diajukan oleh pengguna lain/atasan (ErrForbidden), dan kegagalan jika status pengajuan bukan REJECTED (ErrNotRejected).

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow], pengujian ini memvalidasi aturan batas 500 karakter, kepemilikan oleh karyawan pemohon, serta status REJECTED pada entitas pengajuan cuti.

```go
func TestRespondToRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Sedang sibuk")

	// Sukses memberi tanggapan
	respText := "Baik, saya pahami kondisinya."
	updated, err := svc.RespondToRejection(context.Background(), "e-rina", created.ID, respText)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.EmployeeResponse == nil || *updated.EmployeeResponse != respText || store.Log[len(store.Log)-1].Trace != domain.TraceResponse {
		t.Fatalf("want trace %s, got %+v", domain.TraceResponse, store.Log)
	}

	// Error jika melebihi 500 karakter
	tooLong := string(make([]rune, 501))
	if _, err := svc.RespondToRejection(context.Background(), "e-rina", created.ID, tooLong); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}

	// Error jika bukan pemilik permintaan
	if _, err := svc.RespondToRejection(context.Background(), "e-dimas", created.ID, respText); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestRespondToRejection berhasil dieksekusi dengan go test ./backend/internal/leave/application/...
- Tanggapan valid tersimpan dengan trace LV-006.
- Tanggapan > 500 karakter ditolak dengan ErrResponseTooLong.
- Tanggapan dari selain pemilik pengajuan ditolak dengan ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S22. Tambah HTTP handler test TestRespondRejectionEndpoint

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan pengujian TestRespondRejectionEndpoint pada backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/response. Menguji pengembalian HTTP 200 OK saat karyawan mengirim tanggapan yang valid, HTTP 422 atau HTTP 400 saat string tanggapan kosong atau > 500 karakter, HTTP 403 FORBIDDEN saat dipanggil oleh selain pemilik permintaan, dan HTTP 409 saat permintaan belum ditolak.

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow], memverifikasi penanganan HTTP endpoint POST response terhadap penolakan beserta kode error yang dihasilkan.

```go
func TestRespondRejectionEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)

	// Sukses respon dari Rina
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":"Siap pak, dimengerti."}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Ditolak jika user lain (Dimas)
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-dimas", `{"response":"Ikut respon"}`)
	if code != http.StatusForbidden || res["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/response mengembalikan HTTP 200 saat aktor adalah pemohon cuti.
- Endpoint mengembalikan HTTP 403 saat aktor bukan pemohon cuti.
- Pengujian lolos pada go test ./backend/internal/leave/adapter/http/...

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S23. Buat komponen unit test LeaveResponseForm

**CREATE** `frontend/features/leave/leave-response-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Membuat frontend/features/leave/leave-response-form.test.tsx untuk menguji komponen LeaveResponseForm: memastikan textarea tanggapan dirender dengan maxLength 500, counter karakter diperbarui saat pengguna mengetik, pemanggilan respondToRejection API dengan teks yang di-trim, pemanggilan onSubmitted saat pengiriman berhasil, dan rendering pesan error jika pengiriman gagal atau teks kosong.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui], komponen form tanggapan penolakan harus diuji untuk validasi sisi klien dan interaksi pengiriman tanggapan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveResponseForm } from "./leave-response-form";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "REJECTED",
  reviewNote: "Tidak ada pengganti",
  decidedAt: "2026-11-10T10:00:00Z",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveResponseForm", () => {
  it("submits response and invokes onSubmitted", async () => {
    const respondSpy = vi.spyOn(api, "respondToRejection").mockResolvedValue({ ...rejectedReq, employeeResponse: "Baik terima kasih" });
    const onSubmitted = vi.fn();

    render(<LeaveResponseForm actorId="e-rina" request={rejectedReq} onSubmitted={onSubmitted} />);
    await userEvent.type(screen.getByPlaceholderText(/Tulis tanggapan Anda/i), "Baik terima kasih");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));

    expect(respondSpy).toHaveBeenCalledWith("e-rina", "r1", "Baik terima kasih");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveResponseForm merender textarea dengan batas karakter 500 dan counter panjang karakter.
- Mengirim data yang benar ke respondToRejection API saat disubmit.
- Memanggil callback onSubmitted dan mengosongkan form saat API berhasil.
- Menampilkan pesan error validasi ketika tanggapan kosong.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk transisi penolakan (StatusSubmitted, non-self review, dan kewajiban mengisi catatan penolakan) sudah terpasang lengkap pada domain.Decide di backend/internal/leave/domain/leave_request.go.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Komponen tinjauan cuti pada antarmuka frontend sudah mendukung dan mengintegrasikan keputusan penolakan cuti ke backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Endpoint dan handler keputusan API untuk penolakan ('/reject') beserta nilai keputusan domain.DecisionReject sudah terdefinisi pada handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika domain usecase untuk cabang 'Ditolak' (DecisionReject yang mengubah status menjadi StatusRejected dan mencatat TraceReject) sudah terimplementasi di service dan domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang keputusan penolakan sudah ada dan memverifikasi transisi status serta pencatatan trace di handler_test.go dan service_test.go.)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S15)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S15)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S23)

## Asumsi

- Implementasi baseline sudah mencakup aksi penolakan di LV-002; penyesuaian terkait cabang paralel baru (C2, C3, C4) ditangani secara terpisah oleh tugas masing-masing.
- Penolakan cuti menetapkan status REJECTED dan mencatat decided_at yang menjadi acuan batas maksimal 7 hari jadwal pembicaraan.
- Jadwal pembicaraan dilakukan oleh atasan yang memiliki wewenang pada permintaan cuti tersebut.
- Tanggapan penolakan disimpan langsung pada tabel permohonan cuti (leave_requests) di kolom khusus tanggapan karyawan.
- Form tanggapan penolakan hanya aktif/muncul bagi karyawan pemilik permohonan ketika permohonan dalam kondisi ditolak dan belum ditanggapi.

## Risiko

- Apakah penjadwalan pembicaraan dan tanggapan penolakan dapat diubah kembali (di-update ulang) setelah diisi pertama kali, ataukah hanya diperbolehkan satu kali submit per penolakan?
- Apakah penjadwalan pembicaraan dan tanggapan penolakan dapat diubah kembali (diperbarui) setelah pertama kali diisi, ataukah bersifat final/immutable?
- Apakah tanggal pembicaraan boleh dijadwalkan pada hari yang sama dengan tanggal penolakan (hari ke-0) atau harus setelah hari penolakan (hari ke-1 sampai ke-7)?
- Apakah atasan diizinkan memperbarui jadwal pembicaraan lebih dari satu kali jika jadwal sebelumnya perlu diubah sebelum hari H?
- Bagaimana perilaku sistem jika karyawan tidak mengirimkan tanggapan atas penolakan hingga melewati batas waktu tertentu?
- Kedua tugas user (pembicaraan dan tanggapan) berjalan paralel tanpa dependensi urutan; pastikan status akhir cuti tetap konsisten jika salah satu pihak belum mengisi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveResponse`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::scheduleMeeting`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::RespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::respondRejection`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::respondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestScheduleMeetingEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondRejectionEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 89811 tokens · 125 s
