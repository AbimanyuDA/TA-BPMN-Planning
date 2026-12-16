# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:35 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan paralel XOR-AND saat pengajuan cuti ditolak, yang mencakup penambahan dua user task baru: Atasan menjadwalkan pembicaraan tatap muka maksimal 7 hari setelah penolakan, dan Karyawan memberikan tanggapan atas alasan penolakan maksimal 500 karakter. Implementasi mencakup migrasi skema database baru, logika domain usecase, endpoint API HTTP baru, komponen UI form, styling, serta cakupan pengujian komprehensif di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat penolakan cuti", "Jadwalkan pembicaraan", "Tanggapi penolakan"). · τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah 'Lihat keputusan cuti' oleh karyawan baru dapat dibuka sama sekali setelah 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' selesai, atau karyawan tetap dapat melihat status penolakan awal sambil menunggu kedua tugas tersebut selesai?
- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan harus berupa hari kerja, dan apakah boleh dijadwalkan pada hari yang sama dengan tanggal penolakan?
- **Perlu dikonfirmasi**: Apakah pengisian tanggapan bersifat wajib bagi karyawan sebelum proses pengajuan cuti dapat dianggap selesai sepenuhnya?
- **Perlu dikonfirmasi**: Apakah karyawan dapat mengubah atau memperbarui tanggapan penolakan setelah tanggapan pertama dikirimkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S9 | S14, S15, S16 |
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S11, S13 | S17, S18, S19 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S12, S13 | S20, S21, S22 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom penjadwalan pembicaraan dan tanggapan penolakan pada tabel leave_requests

**CREATE** `backend/migrations/000003_rejection_followups.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Buat migrasi SQL baru (000003_rejection_followups.up.sql) untuk menambahkan kolom meeting_date, meeting_scheduled_at, rejection_response, dan responded_at ke dalam tabel leave_requests. Menambahkan constraint batas maksimal 500 karakter untuk rejection_response.

**Alasan:** Sesuai dengan alur XOR-AND stack (C3), aktivitas 'Jadwalkan pembicaraan' (C4) dan 'Tanggapi penolakan' (C5) membutuhkan kolom penyimpan data pada tabel leave_requests untuk mencatat jadwal pertemuan dan tanggapan karyawan atas penolakan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN meeting_scheduled_at TIMESTAMPTZ,
    ADD COLUMN rejection_response TEXT,
    ADD COLUMN responded_at TIMESTAMPTZ,
    ADD CONSTRAINT chk_rejection_response_length CHECK (rejection_response IS NULL OR char_length(rejection_response) <= 500);
```

**Kriteria penerimaan:**

- Migrasi 000003_rejection_followups.up.sql berhasil dieksekusi tanpa error.
- Kolom meeting_date, meeting_scheduled_at, rejection_response, dan responded_at tersedia di tabel leave_requests.
- Constraint chk_rejection_response_length menolak string tanggapan lebih dari 500 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback kolom tindak lanjut penolakan cuti

**CREATE** `backend/migrations/000003_rejection_followups.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Buat migrasi rollback SQL (000003_rejection_followups.down.sql) untuk menghapus kolom meeting_date, meeting_scheduled_at, rejection_response, responded_at beserta constraint chk_rejection_response_length dari tabel leave_requests.

**Alasan:** Menjaga konsistensi siklus migrasi database up dan down pada proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_rejection_response_length,
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS rejection_response,
    DROP COLUMN IF EXISTS meeting_scheduled_at,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi 000003_rejection_followups.down.sql berhasil dieksekusi.
- Kolom dan constraint yang ditambahkan pada migration up terhapus bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasi SaveMeetingSchedule di Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Tambahkan method SaveMeetingSchedule pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini mengupdate meeting_date dan meeting_scheduled_at pada tabel leave_requests dalam satu transaksi dan mencatat riwayat event ke leave_events jika status permintaan adalah REJECTED dan meeting_date belum dijadwalkan.

**Alasan:** Mendukung eksekusi task Atasan 'Jadwalkan pembicaraan' untuk menyimpan data penjadwalan dan menjaga audit trail via leave_events.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2, meeting_scheduled_at = $3
WHERE id::text = $1 AND status = 'REJECTED' AND meeting_date IS NULL`,
			req.ID, req.MeetingDate, req.MeetingScheduledAt)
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

- SaveMeetingSchedule berhasil memperbarui meeting_date dan meeting_scheduled_at ketika status adalah REJECTED.
- Mengembalikan domain.ErrConflict jika baris tidak ditemukan atau meeting_date sudah diisi sebelumnya.
- Menulis entri event baru ke tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasi SaveRejectionResponse di Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Tambahkan method SaveRejectionResponse pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini mengupdate rejection_response dan responded_at pada leave_requests dengan guard status REJECTED dan rejection_response IS NULL, serta merekam leave_event.

**Alasan:** Sesuai keputusan analis, menyimpan tanggapan karyawan atas penolakan (maksimal 500 karakter) ke database dan mencatat leave_event terkait ke tabel leave_events.

```go
func (s Store) SaveRejectionResponse(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET rejection_response = $2, responded_at = $3
WHERE id::text = $1 AND status = 'REJECTED' AND rejection_response IS NULL`,
			req.ID, req.RejectionResponse, req.RespondedAt)
		if err != nil {
			return fmt.Errorf("save rejection response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveRejectionResponse berhasil menyimpan teks tanggapan penolakan dan responded_at.
- Mengembalikan domain.ErrConflict jika permintaan bukan REJECTED atau sudah pernah ditanggapi.
- Menulis entri ke tabel leave_events dengan actor_id karyawan yang mengajukan dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui domain model, konstanta trace, error, dan metode bisnis untuk cabang paralel penolakan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan field pelacakan paralel ke struct LeaveRequest: MeetingDate (*time.Time), MeetingScheduledAt (*time.Time), RejectionResponse (string), RespondedAt (*time.Time). Menambahkan konstanta BPMN trace baru (TraceScheduleMeeting = "LV-005", TraceRespondRejection = "LV-006"), konstanta batas MaxResponseLength = 500 dan MaxMeetingNoticeDays = 7, serta error baru (ErrMeetingTooLate, ErrResponseTooLong, ErrResponseRequired, ErrParallelNotComplete). Menambahkan method ScheduleMeeting, RespondRejection, dan IsParallelComplete pada LeaveRequest.

**Alasan:** Sesuai perubahan C3, C4, dan C5, penolakan memicu blok paralel (Catat penolakan, Jadwalkan pembicaraan, Tanggapi penolakan). Domain model harus mencatat tanggal pertemuan (maksimal 7 hari setelah diputuskan) dan tanggapan karyawan (maksimal 500 karakter), serta dapat memverifikasi kelengkapan seluruh cabang.

```go
const (
	TraceScheduleMeeting = "LV-005"
	TraceRespondRejection = "LV-006"
	MaxResponseLength     = 500
	MaxMeetingNoticeDays  = 7
)

var (
	ErrMeetingTooLate      = errors.New("meeting must be scheduled within 7 days of rejection")
	ErrResponseTooLong      = errors.New("rejection response exceeds maximum length")
	ErrResponseRequired     = errors.New("rejection response is required")
	ErrParallelNotComplete  = errors.New("parallel follow-ups are not yet completed")
)

func (r LeaveRequest) ScheduleMeeting(actor Employee, meetingDate time.Time, now time.Time) (LeaveRequest, error) {
	if actor.Role != RoleManager || actor.ID == r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusRejected || r.DecidedAt == nil {
		return LeaveRequest{}, ErrConflict
	}
	if meetingDate.Before(r.DecidedAt.Truncate(24 * time.Hour)) || meetingDate.After(r.DecidedAt.AddDate(0, 0, MaxMeetingNoticeDays)) {
		return LeaveRequest{}, ErrMeetingTooLate
	}
	next := r
	next.MeetingDate = &meetingDate
	next.MeetingScheduledAt = &now
	return next, nil
}

func (r LeaveRequest) RespondRejection(actor Employee, response string, now time.Time) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusRejected {
		return LeaveRequest{}, ErrConflict
	}
	trimmed := strings.TrimSpace(response)
	if trimmed == "" {
		return LeaveRequest{}, ErrResponseRequired
	}
	if len([]rune(trimmed)) > MaxResponseLength {
		return LeaveRequest{}, ErrResponseTooLong
	}
	next := r
	next.RejectionResponse = trimmed
	next.RespondedAt = &now
	return next, nil
}

func (r LeaveRequest) IsParallelComplete() bool {
	if r.Status != StatusRejected {
		return true
	}
	return r.MeetingDate != nil && r.RejectionResponse != ""
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field MeetingDate, MeetingScheduledAt, RejectionResponse, dan RespondedAt
- ScheduleMeeting menolak jika aktor bukan atasan, aktor adalah pemohon, status bukan REJECTED, atau meetingDate lewat 7 hari dari DecidedAt
- RespondRejection menolak jika aktor bukan pemohon, status bukan REJECTED, tanggapan kosong, atau tanggapan melebihi 500 karakter
- IsParallelComplete mengembalikan true hanya jika status bukan REJECTED atau kedua cabang telah terisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S6. Perbarui interface Store dan tambahkan method usecase ScheduleMeeting serta RespondRejection

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 96%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan method SaveMeetingSchedule dan SaveRejectionResponse ke interface Store. Menambahkan input DTO ScheduleMeetingInput (MeetingDate string) dan RespondRejectionInput (Response string). Mengimplementasikan method Service.ScheduleMeeting dan Service.RespondRejection yang memvalidasi otorisasi aktor, memanggil method domain terkait, dan menyimpannya melalui Store beserta trace LV-005 dan LV-006.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5, usecase service memerlukan method baru untuk mengeksekusi kedua user task baru pada cabang paralel secara mandiri dan menyimpannya melalui store adapter yang sudah disiapkan di lapisan DB.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveRejectionResponse(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type ScheduleMeetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	mDate, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.ScheduleMeeting(actor, mDate, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveMeetingSchedule(ctx, updated, domain.TraceScheduleMeeting); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID string, in RespondRejectionInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.RespondRejection(actor, in.Response, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveRejectionResponse(ctx, updated, domain.TraceRespondRejection); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Store interface memuat SaveMeetingSchedule dan SaveRejectionResponse
- Service.ScheduleMeeting menyimpan tanggal pembicaraan dengan trace TraceScheduleMeeting dan mengembalikan status error jika tanggal tidak valid atau melebihi 7 hari
- Service.RespondRejection menyimpan respon penolakan dengan trace TraceRespondRejection dan mengembalikan status error jika aktor bukan pemohon atau teks melebihi 500 karakter

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan HTTP endpoints untuk penjadwalan pembicaraan dan tanggapan penolakan beserta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 97%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Mendaftarkan route 'POST /api/v1/leave-requests/{id}/schedule-meeting' dan 'POST /api/v1/leave-requests/{id}/respond-rejection' pada Handler.Register. Mengimplementasikan method handler scheduleMeeting dan respondRejection. Memperbarui fungsi helper fail() untuk memetakan domain.ErrMeetingTooLate ke 422 INVALID_MEETING_DATE, application.ErrBadDate ke 422 INVALID_DATES, domain.ErrResponseTooLong ke 422 RESPONSE_TOO_LONG, dan domain.ErrResponseRequired ke 422 RESPONSE_REQUIRED.

**Alasan:** Sesuai keputusan checklist api.parallel, api.endpoint, dan api.errors, kedua aktivitas paralel baru memerlukan endpoint REST HTTP tersendiri yang menerima input payload JSON, mengekstrak path parameter {id} dan actor dari header X-Actor-Id, serta memetakan aturan bisnis domain ke kode error HTTP yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection)
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/schedule-meeting dapat dipanggil oleh atasan dengan payload meetingDate YYYY-MM-DD dan menghasilkan 200 OK jika valid
- POST /api/v1/leave-requests/{id}/respond-rejection dapat dipanggil oleh karyawan dengan payload response dan menghasilkan 200 OK jika valid
- Error domain.ErrMeetingTooLate menghasilkan status HTTP 422 dengan code INVALID_MEETING_DATE
- Error domain.ErrResponseTooLong menghasilkan status HTTP 422 dengan code RESPONSE_TOO_LONG
- Error domain.ErrConflict menghasilkan status HTTP 409 dengan code CONFLICT

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequest dan sediakan client function scheduleMeeting serta respondToRejection

**MODIFY** `frontend/lib/api.ts` · `LeaveRequest` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Menambahkan atribut meetingDate?: string | null, meetingScheduledAt?: string | null, rejectionResponse?: string | null, dan respondedAt?: string | null pada tipe LeaveRequest. Menambahkan fungsi API scheduleMeetingLeaveRequest(actorId: string, id: string, meetingDate: string) dan respondRejectionLeaveRequest(actorId: string, id: string, response: string).

**Alasan:** Sesuai keputusan C3, C4, C5 (api.client), komponen UI frontend memerlukan tipe field terbaru untuk menampilkan progres blok paralel tindak lanjut penolakan serta fungsi HTTP client untuk mengirim aksi penjadwalan pembicaraan dan tanggapan penolakan.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewerId?: string | null;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string | null;
  meetingDate?: string | null;
  meetingScheduledAt?: string | null;
  rejectionResponse?: string | null;
  respondedAt?: string | null;
}

/** LV-005 Jadwalkan pembicaraan (Atasan) */
export function scheduleMeetingLeaveRequest(actorId: string, id: string, meetingDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/schedule-meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-006 Tanggapi penolakan (Karyawan) */
export function respondRejectionLeaveRequest(actorId: string, id: string, response: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/respond-rejection`, actorId, {
    method: "POST",
    body: JSON.stringify({ response }),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest mencakup meetingDate, meetingScheduledAt, rejectionResponse, dan respondedAt
- scheduleMeetingLeaveRequest mengirim POST ke /api/v1/leave-requests/{id}/schedule-meeting dengan header X-Actor-Id dan body JSON { meetingDate }
- respondRejectionLeaveRequest mengirim POST ke /api/v1/leave-requests/{id}/respond-rejection dengan header X-Actor-Id dan body JSON { response }

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Perbarui LeaveWorkspace untuk menampilkan status progres paralel dan form tanggapan penolakan karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Perbarui komponen LeaveWorkspace untuk: 1) Menampilkan panel progres penolakan paralel bagi permintaan yang ditolak (status === 'REJECTED'), menunjukkan apakah pembicaraan sudah dijadwalkan (meetingDate) dan tanggapan sudah diberikan (rejectionResponse); 2) Jika pengguna bertindak sebagai Karyawan (employeeId === actorId), memiliki pengajuan cuti yang berstatus REJECTED dan belum ditanggapi (rejectionResponse null/kosong), render komponen LeaveRejectionResponseForm; 3) Perbarui daftar requests saat callback penjadwalan atau tanggapan selesai dijalankan.

**Alasan:** Sesuai keputusan C3 (ui.progress) dan C5 (ui.screen): Pengguna perlu melihat status cabang paralel XOR-AND stack (apakah penolakan, pembicaraan, dan tanggapan sudah selesai) dan karyawan dapat mengisi tanggapan langsung pada workspace miliknya.

```tsx
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

// Di dalam render LeaveWorkspace:
const pendingResponses = requests.filter(
  (r) => r.status === "REJECTED" && r.employeeId === actorId && !r.rejectionResponse
);

const handleUpdate = (updated: LeaveRequest) => {
  setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
};

return (
  <main className="leave-page">
    {/* ... header ... */}
    <div className="leave-grid">
      <div>
        {!manager && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {!manager && pendingResponses.map((req) => (
          <LeaveRejectionResponseForm
            key={req.id}
            actorId={actorId}
            request={req}
            onResponded={handleUpdate}
          />
        ))}
      </div>
      <div>
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        <LeaveList title={manager ? "Semua Permintaan" : "Permintaan Saya"}
          requests={requests}
          showEmployee={manager}
          actorId={actorId}
          onUpdated={handleUpdate}
        />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Karyawan melihat komponen LeaveRejectionResponseForm saat ada permohonan miliknya yang ditolak dan belum ditanggapi.
- Daftar pengajuan cuti langsung terupdate setelah tanggapan berhasil dikirim tanpa perlu reload halaman manual.
- Progres tindak lanjut paralel terlihat jelas statusnya pada antarmuka.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen ScheduleMeetingForm untuk atasan menjadwalkan pembicaraan

**CREATE** `frontend/features/leave/schedule-meeting-form.tsx` · `ScheduleMeetingForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen React ScheduleMeetingForm yang menampilkan form input tanggal bagi Atasan untuk permintaan cuti yang berstatus REJECTED dan belum dijadwalkan pertemuannya (meetingDate == null). Validasi input tanggal secara client-side agar tidak kosong dan tidak melebihi 7 hari setelah penolakan (decidedAt). Ketika disubmit, panggil fungsi API scheduleMeetingLeaveRequest(actorId, request.id, meetingDate) dan panggil callback onScheduled(updated). Tampilkan pesan error jika terjadi kegagalan dari API.

**Alasan:** Sesuai perubahan C4 dan checklist ui.screen: Atasan perlu antarmuka untuk menjadwalkan tanggal pembicaraan paling lambat 7 hari setelah penolakan cuti.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { scheduleMeetingLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";

interface ScheduleMeetingFormProps {
  actorId: string;
  request: LeaveRequest;
  onScheduled: (request: LeaveRequest) => void;
}

export function ScheduleMeetingForm({ actorId, request, onScheduled }: ScheduleMeetingFormProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const updated = await scheduleMeetingLeaveRequest(actorId, request.id, meetingDate);
      onScheduled(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-schedule-meeting" onSubmit={handleSubmit}>
      <label className="leave-form__dates">
        <span>Jadwal Pembicaraan</span>
        <input
          type="date"
          required
          value={meetingDate}
          onChange={(e) => setMeetingDate(e.target.value)}
        />
      </label>
      <button type="submit" className="button" disabled={busy || !meetingDate}>
        {busy ? "Menyimpan..." : "Jadwalkan"}
      </button>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Atasan dapat memilih tanggal pembicaraan dan mengirimkannya via scheduleMeetingLeaveRequest.
- Komponen menampilkan indikator loading saat pengiriman berlangsung dan menampilkan pesan error jika API gagal.
- Callback onScheduled dipanggil dengan objek LeaveRequest terbaru setelah penjadwalan berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveList untuk menampilkan jadwal pembicaraan, form penjadwalan atasan, dan tanggapan penolakan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui LeaveList untuk menambahkan kolom atau baris informasi tindak lanjut penolakan cuti. Jika status cuti adalah REJECTED: 1) Tampilkan jadwal pembicaraan (meetingDate) jika sudah ada, atau jika pengguna adalah Atasan/Manager dan meetingDate belum ada, tampilkan komponen ScheduleMeetingForm langsung di baris/detail permintaan terkait; 2) Tampilkan tanggapan penolakan (rejectionResponse) yang dikirim karyawan beserta tanggal tanggapan (respondedAt) jika tersedia; 3) Tampilkan badge/indikator status kelengkapan cabang paralel penolakan (misal: 'Menunggu Jadwal Pembicaraan' atau 'Menunggu Tanggapan').

**Alasan:** Sesuai keputusan C4 dan C5 pada checklist ui.status_label: Daftar riwayat cuti harus menampilkan data tindak lanjut pembicaraan dan teks tanggapan penolakan dari karyawan.

```tsx
import { ScheduleMeetingForm } from "./schedule-meeting-form";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onUpdated?: (req: LeaveRequest) => void;
}

// Di dalam tbody rendering LeaveList:
{requests.map((r) => (
  <tr key={r.id}>
    {showEmployee && <td>{r.employeeName}</td>}
    <td>{formatRange(r.startDate, r.endDate)}</td>
    <td>{r.days}</td>
    <td>
      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
        {STATUS_LABEL[r.status]}
      </span>
      {r.status === "REJECTED" && (
        <div className="leave-parallel-status">
          <small>{r.meetingDate ? `Pembicaraan: ${r.meetingDate}` : "Belum dijadwalkan"}</small>
          <small>{r.rejectionResponse ? "Sudah ditanggapi" : "Menunggu tanggapan"}</small>
        </div>
      )}
    </td>
    <td>
      <div>{r.reviewNote || "—"}</div>
      {r.rejectionResponse && (
        <div className="leave-response-text"><small>Tanggapan: {r.rejectionResponse}</small></div>
      )}
      {showEmployee && r.status === "REJECTED" && !r.meetingDate && actorId && onUpdated && (
        <ScheduleMeetingForm actorId={actorId} request={r} onScheduled={onUpdated} />
      )}
    </td>
  </tr>
))}
```

**Kriteria penerimaan:**

- Jadwal pembicaraan dan teks tanggapan penolakan muncul pada tabel untuk permintaan yang ditolak.
- Atasan dapat melihat form penjadwalan pembicaraan untuk permintaan yang belum memiliki meetingDate.
- Status tindak lanjut cabang paralel ditampilkan dengan jelas pada kolom status atau catatan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen LeaveRejectionResponseForm untuk tanggapan penolakan karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-form.tsx` · `LeaveRejectionResponseForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen React LeaveRejectionResponseForm yang menampilkan detail penolakan cuti (alasan atasan / reviewNote) dan form textarea bagi Karyawan pemilik pengajuan untuk memberikan tanggapan maksimal 500 karakter. Komponen memvalidasi panjang input secara interaktif dan menampilkan jumlah karakter tersisa. Saat disubmit, panggil respondRejectionLeaveRequest(actorId, request.id, response) dan teruskan hasil update ke onResponded(updated). Tangani error penyerahan dengan pesan kesalahan yang jelas.

**Alasan:** Sesuai perubahan C5 dan checklist ui.screen: Karyawan membutuhkan form khusus untuk menanggapi penolakan cuti dengan batas maksimal 500 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { respondRejectionLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveRejectionResponseFormProps {
  actorId: string;
  request: LeaveRequest;
  onResponded: (request: LeaveRequest) => void;
}

export function LeaveRejectionResponseForm({ actorId, request, onResponded }: LeaveRejectionResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (response.trim() === "") {
      setError("Tanggapan wajib diisi.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const updated = await respondRejectionLeaveRequest(actorId, request.id, response.trim());
      onResponded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-rejection-response leave-card">
      <h3>Tanggapi Penolakan Cuti</h3>
      <p className="leave-muted">Alasan penolakan atasan: {request.reviewNote || "-"}</p>
      <form onSubmit={handleSubmit}>
        <textarea
          rows={3}
          maxLength={500}
          placeholder="Tulis tanggapan penolakan (maks 500 karakter)..."
          value={response}
          onChange={(e) => setResponse(e.target.value)}
          required
        />
        <div className="leave-char-count">{response.length}/500 karakter</div>
        <button type="submit" className="button" disabled={submitting || !response.trim()}>
          {submitting ? "Mengirim..." : "Kirim Tanggapan"}
        </button>
        {error && <p className="leave-error">{error}</p>}
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter dan menampilkan penghitung karakter.
- Form tidak dapat dikirim dalam keadaan kosong atau hanya spasi.
- Memanggil API respondRejectionLeaveRequest dan memicu onResponded setelah sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan CSS styling untuk form penjadwalan pembicaraan dan tanggapan penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12

Perbarui stylesheet frontend/features/leave/leave.css untuk menambahkan tata letak dan tipografi bagi form penjadwalan pembicaraan (.leave-schedule-meeting), komponen tanggapan penolakan (.leave-rejection-response), counter batas karakter (.leave-char-count), dan indikator cabang paralel (.leave-parallel-status, .leave-response-text). Gunakan CSS tokens seperti var(--color-surface), var(--color-line), var(--radius), var(--space), var(--color-ink-muted), dan var(--color-rejected).

**Alasan:** Sesuai keputusan C4 dan C5 pada checklist style.screen: Memberikan tampilan konsisten dan terintegrasi untuk form pembicaraan serta tanggapan penolakan dengan desain antarmuka Simple Cuti yang sudah ada.

```css
.leave-schedule-meeting {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
  padding: 8px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-rejection-response {
  margin-top: var(--space);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-rejection-response textarea {
  width: 100%;
  padding: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
  resize: vertical;
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: -4px;
}

.leave-parallel-status {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 4px;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}

.leave-response-text {
  margin-top: 4px;
  padding-top: 4px;
  border-top: 1px dashed var(--color-line);
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Form penjadwalan pembicaraan tertata rapi dan pas di dalam kartu/tabel antarmuka.
- Form tanggapan penolakan memiliki styling textarea dan penghitung karakter yang selaras dengan komponen kartu lainnya.
- Variabel token warna dan radius dari globals.css diterapkan secara konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah unit test di service_test.go untuk evaluasi kelengkapan cabang paralel penolakan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9

Menambahkan test case di service_test.go untuk memeriksa kondisi kelengkapan stack paralel penolakan (LV-004, LV-005, LV-006) dan alur persetujuan cuti. Menguji bahwa jika salah satu cabang (jadwal pembicaraan atau tanggapan) belum diisi, IsParallelComplete() bernilai false; ketika keduanya selesai, bernilai true; dan jika disetujui bernilai true tanpa menunggu tindak lanjut.

**Alasan:** Sesuai keputusan analis untuk C3 [test.branches], alur cabang disetujui dan cabang penolakan dengan tugas paralel harus diuji kelengkapan maupun kondisi parsialnya.

```go
func TestParallelCompletionStatus(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kebutuhan tim")
	if err != nil {
		t.Fatalf("unexpected review err: %v", err)
	}
	if rejected.IsParallelComplete() {
		t.Fatalf("expected incomplete parallel when both branches empty")
	}
	scheduled, err := svc.ScheduleMeeting(context.Background(), "e-budi", rejected.ID, ScheduleMeetingInput{MeetingDate: "2026-11-12"})
	if err != nil || scheduled.IsParallelComplete() {
		t.Fatalf("expected incomplete with only meeting scheduled: %v", err)
	}
	responded, err := svc.RespondRejection(context.Background(), "e-rina", rejected.ID, RespondRejectionInput{Response: "Baik dipahami"})
	if err != nil {
		t.Fatalf("unexpected response err: %v", err)
	}
	scheduled.RejectionResponse = responded.RejectionResponse
	if !scheduled.IsParallelComplete() {
		t.Fatalf("expected parallel complete when both branches done")
	}
}
```

**Kriteria penerimaan:**

- TestParallelCompletionStatus lulus saat dijalankan dengan `go test ./backend/internal/leave/application/...`
- Memverifikasi IsParallelComplete mengembalikan false jika meetingDate atau rejectionResponse belum terisi pada status REJECTED, dan true jika keduanya sudah terisi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S15. Perbarui leave-review-panel.test.tsx untuk memverifikasi penolakan dengan catatan wajib

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9

Memperbarui pengujian LeaveReviewPanel agar memastikan bahwa penolakan cuti memanggil rejectLeaveRequest dengan alasan yang diisi oleh atasan dan memicu callback reload pada komponen induk.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui] dan E1, memastikan interaksi komponen review panel berjalan sesuai pembaruan alur penolakan.

```tsx
  it("rejects with a required note", async () => {
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED", reviewNote: "Tim penuh" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.type(screen.getByPlaceholderText("Alasan penolakan..."), "Tim penuh");
    await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Tim penuh");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian baru di leave-review-panel.test.tsx memanggil mock rejectLeaveRequest dan onDecided
- Menjalankan `npm test frontend/features/leave/leave-review-panel.test.tsx` berhasil tanpa kegagalan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Perbarui TestRejectWithoutANoteIsRefused di handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9

Menyesuaikan TestRejectWithoutANoteIsRefused untuk memastikan penolakan tanpa catatan menghasilkan 422 NOTE_REQUIRED dan bila catatan disertakan, respons HTTP 200 berstatus REJECTED serta mencatat trace LV-004.

**Alasan:** Memenuhi checklist test.existing untuk C3 sesuai E6 dan E18, memastikan perilaku HTTP handler penolakan tetap valid dan mencakup event trace.

```go
func TestRejectWithoutANoteIsRefused(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "NOTE_REQUIRED" {
		t.Fatalf("got %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Tim sedang cuti bersama"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("expected 200 REJECTED, got %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-004" {
		t.Fatalf("expected LV-004 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestRejectWithoutANoteIsRefused lulus saat dijalankan dengan `go test ./backend/internal/leave/adapter/http/...`
- Penolakan tanpa catatan menghasilkan 422 NOTE_REQUIRED dan penolakan valid mencatat event LV-004.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S17. Tambah TestScheduleMeeting pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan unit test TestScheduleMeeting di service_test.go untuk menguji aturan bisnis penjadwalan pembicaraan oleh atasan (maksimal 7 hari setelah penolakan, penolakan oleh karyawan/bukan atasan dilarang, tanggal lewat dari 7 hari ditolak dengan ErrMeetingTooLate, dan pencatatan event LV-005).

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow] dan spesifikasi aktivitas 'Jadwalkan pembicaraan'.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan penolakan")

	// Karyawan tidak boleh menjadwalkan pembicaraan
	_, err := svc.ScheduleMeeting(context.Background(), "e-rina", rejected.ID, ScheduleMeetingInput{MeetingDate: "2026-11-12"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden, got %v", err)
	}

	// Jadwal lebih dari 7 hari setelah penolakan (DecidedAt 2026-11-10)
	_, err = svc.ScheduleMeeting(context.Background(), "e-budi", rejected.ID, ScheduleMeetingInput{MeetingDate: "2026-11-20"})
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("expected ErrMeetingTooLate, got %v", err)
	}

	// Berhasil dijadwalkan dalam batas 7 hari
	updated, err := svc.ScheduleMeeting(context.Background(), "e-budi", rejected.ID, ScheduleMeetingInput{MeetingDate: "2026-11-15"})
	if err != nil || updated.MeetingDate == nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceScheduleMeeting {
		t.Fatalf("expected trace LV-005, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeeting lulus saat pengujian `go test ./backend/internal/leave/application/...` dijalankan
- Otorisasi aktor non-atasan menghasilkan ErrForbidden dan batas tanggal >7 hari menghasilkan ErrMeetingTooLate.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S18. Tambah TestScheduleMeetingEndpoint pada handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan TestScheduleMeetingEndpoint untuk menguji endpoint 'POST /api/v1/leave-requests/{id}/schedule-meeting'. Menguji kasus sukses (200 OK), aktor bukan atasan (403 FORBIDDEN), format tanggal salah (422 INVALID_DATES), dan tanggal lewat 7 hari (422 INVALID_MEETING_DATE).

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow] dan implementasi routing/error mapping handler di E6 & E7.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal bentrok"}`)

	// Forbidden actor
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-rina", `{"meetingDate":"2026-11-15"}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403, got %d", code)
	}

	// Date exceeds 7 days
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-budi", `{"meetingDate":"2026-11-25"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_MEETING_DATE" {
		t.Fatalf("expected 422 INVALID_MEETING_DATE, got %d %v", code, body)
	}

	// Success
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-budi", `{"meetingDate":"2026-11-15"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["meetingDate"] == nil {
		t.Fatalf("expected 200 OK with meetingDate, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeetingEndpoint berhasil lulus pada suite pengujian handler_test.go
- Menghasilkan kode HTTP dan error code sesuai spesifikasi (403, 422 INVALID_MEETING_DATE, 200 OK).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Buat unit test komponen ScheduleMeetingForm

**CREATE** `frontend/features/leave/schedule-meeting-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat file pengujian frontend schedule-meeting-form.test.tsx untuk memvalidasi interaksi komponen ScheduleMeetingForm: rendering input tanggal, tombol submit disabled jika tanggal kosong, pemanggilan API scheduleMeetingLeaveRequest saat form disubmit, dan pemanggilan callback onScheduled.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] dan pola pengujian form di E28.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ScheduleMeetingForm } from "./schedule-meeting-form";

const sample: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "REJECTED",
  createdAt: "2026-11-10T09:00:00Z",
  decidedAt: "2026-11-10T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("ScheduleMeetingForm", () => {
  it("submits the chosen date and triggers callback", async () => {
    const updated = { ...sample, meetingDate: "2026-11-15" };
    const spy = vi.spyOn(api, "scheduleMeetingLeaveRequest").mockResolvedValue(updated);
    const onScheduled = vi.fn();
    render(<ScheduleMeetingForm actorId="e-budi" request={sample} onScheduled={onScheduled} />);

    const dateInput = screen.getByLabelText("Jadwal Pembicaraan");
    await userEvent.type(dateInput, "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: "Jadwalkan" }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onScheduled).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pengujian schedule-meeting-form.test.tsx lulus dengan Vitest
- Komponen berhasil memanggil scheduleMeetingLeaveRequest dengan parameter yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Tambah TestRespondRejection pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan unit test TestRespondRejection pada service_test.go untuk memeriksa hak akses (hanya karyawan pemohon yang boleh menanggapi), validasi teks wajib diisi dan tidak melebihi 500 karakter (ErrResponseTooLong), serta pencatatan trace LV-006.

**Alasan:** Sesuai keputusan analis untuk C5 [test.flow] dan batasan 500 karakter dari BPMN.

```go
func TestRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan")

	// Bukan pemilik dilarang
	_, err := svc.RespondRejection(context.Background(), "e-dimas", rejected.ID, RespondRejectionInput{Response: "Tanggapan"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden, got %v", err)
	}

	// Melebihi 500 karakter
	longText := string(make([]rune, 501))
	_, err = svc.RespondRejection(context.Background(), "e-rina", rejected.ID, RespondRejectionInput{Response: longText})
	if !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("expected ErrResponseTooLong, got %v", err)
	}

	// Berhasil menanggapi penolakan
	updated, err := svc.RespondRejection(context.Background(), "e-rina", rejected.ID, RespondRejectionInput{Response: "Saya mengerti kondisinya."})
	if err != nil || updated.RejectionResponse != "Saya mengerti kondisinya." {
		t.Fatalf("unexpected error or response mismatch: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceRespondRejection {
		t.Fatalf("expected trace LV-006, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestRespondRejection berhasil dijalankan tanpa error di application service test suite
- Memvalidasi penolakan respons >500 karakter dan otorisasi pemilik pengajuan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S21. Tambah TestRespondRejectionHandler pada handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan unit test TestRespondRejectionHandler di handler_test.go untuk memeriksa routing endpoint 'POST /api/v1/leave-requests/{id}/respond-rejection'. Memvalidasi kode HTTP 403 jika aktor bukan pemilik, 422 RESPONSE_REQUIRED jika tanggapan kosong, 422 RESPONSE_TOO_LONG jika melebihi 500 karakter, dan 200 OK saat berhasil.

**Alasan:** Sesuai keputusan analis untuk C5 [test.flow] dan referensi mapping HTTP test E6 & E7.

```go
func TestRespondRejectionHandler(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Penolakan"}`)

	// Aktor atasan tidak boleh menanggapi
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond-rejection", "e-budi", `{"response":"Ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden, got %d", code)
	}

	// Tanggapan kosong
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond-rejection", "e-rina", `{"response":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "RESPONSE_REQUIRED" {
		t.Fatalf("expected 422 RESPONSE_REQUIRED, got %d %v", code, body)
	}

	// Sukses
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond-rejection", "e-rina", `{"response":"Tanggapan diterima"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["rejectionResponse"] != "Tanggapan diterima" {
		t.Fatalf("expected 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestRespondRejectionHandler lulus pada eksekusi `go test ./backend/internal/leave/adapter/http/...`
- Respon HTTP status dan kode error sesuai dengan kontrak yang didefinisikan di handler.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat unit test komponen LeaveRejectionResponseForm

**CREATE** `frontend/features/leave/leave-rejection-response-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat file pengujian frontend leave-rejection-response-form.test.tsx untuk memverifikasi penampilan alasan penolakan atasan, pengetikan teks tanggapan, validasi teks kosong di sisi klien, pemanggilan API respondRejectionLeaveRequest, dan eksekusi callback onResponded.

**Alasan:** Sesuai keputusan analis untuk C5 [test.ui] dan pola komponen test di E28.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti acara",
  status: "REJECTED",
  reviewNote: "Proyek mendesak",
  createdAt: "2026-11-10T09:00:00Z",
  decidedAt: "2026-11-10T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseForm", () => {
  it("shows reviewer note and submits response text", async () => {
    const updated = { ...rejectedReq, rejectionResponse: "Siap, saya reschedule." };
    const spy = vi.spyOn(api, "respondRejectionLeaveRequest").mockResolvedValue(updated);
    const onResponded = vi.fn();
    render(<LeaveRejectionResponseForm actorId="e-rina" request={rejectedReq} onResponded={onResponded} />);

    expect(screen.getByText(/Proyek mendesak/)).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText(/Tulis tanggapan penolakan/), "Siap, saya reschedule.");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggap/ }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Siap, saya reschedule.");
    expect(onResponded).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pengujian leave-rejection-response-form.test.tsx berhasil dijalankan dengan Vitest
- Formulir merender reviewNote atasan dan memanggil respondRejectionLeaveRequest serta callback onResponded.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan 'Ditolak' (DecisionReject) sudah diimplementasikan pada fungsi domain.Decide dan skema basis data, di mana penolakan hanya dapat dilakukan saat permintaan berstatus SUBMITTED oleh atasan dan catatan penolakan wajib diisi (E11, E13).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk penolakan ('Tolak') beserta input catatan penolakan sudah tersedia dan ditangani di antarmuka peninjauan permintaan cuti (E1, E15).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'Ditolak' sudah didukung oleh rute API POST /api/v1/leave-requests/{id}/reject dan tipe domain.DecisionReject (E4, E5, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis domain untuk cabang 'Ditolak' sudah ada di domain.Decide dan Service.Review, menetapkan status menjadi REJECTED dan mencatat trace LV-004 (E9, E10, E11, E17). Perubahan paralel/aktivitas baru di dalam blok percabangan ditangani pada perubahan C2-C5.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang penolakan sudah ada di tingkat domain, aplikasi, dan API HTTP (E6, E7, E10).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.sync_all`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.ui`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S22)

## Asumsi

- Cabang penolakan (Ditolak) pada C1 menggunakan mekanisme penolakan yang sudah ada dalam kode dasar, sedangkan aktivitas lanjutan dalam blok XOR-AND (Jadwalkan pembicaraan dan Tanggapi penolakan) dirancang terpisah pada perubahan C2 hingga C5.
- Pencatatan penolakan cuti oleh sistem diselesaikan secara otomatis saat atasan mengirimkan penolakan disertai catatan, sehingga cabang 'Catat penolakan cuti' langsung selesai dan membuka cabang paralel untuk karyawan dan atasan.
- Penghitungan batas 7 hari pembicaraan dihitung berdasarkan selisih hari kalender dari waktu permintaan cuti ditolak (decided_at).
- Pengajuan tetap berada dalam status REJECTED selama cabang paralel berlangsung, dengan kolom khusus penampung tanggapan penolakan pada tabel permintaan cuti.
- Hanya karyawan yang mengajukan cuti yang diizinkan untuk memberikan tanggapan atas penolakan tersebut.

## Risiko

- Apakah penyelesaian cabang paralel 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' mengubah status utama permintaan dari REJECTED menjadi status lain (misalnya REJECTION_FINALIZED), atau status tetap REJECTED dengan evaluasi sync_all berbasis kelengkapan kolom (meeting_date IS NOT NULL dan rejection_response IS NOT NULL)?
- Apakah ada batas waktu (SLA/expiry) bagi karyawan untuk menanggapi penolakan cuti setelah permohonan berstatus REJECTED jika penjadwalan pembicaraan sudah selesai?
- Apakah penjadwalan pembicaraan dan tanggapan penolakan dapat diubah kembali (update/reschedule) setelah pertama kali dikirimkan jika status permohonan masih dalam blok penolakan?
- Apakah terdapat batas waktu (deadline) maksimal bagi Karyawan untuk mengirimkan tanggapan penolakan (LV-006) setelah cuti ditolak seperti halnya batas 7 hari pada penjadwalan pembicaraan atasan?
- Apakah urutan penyelesaian cabang paralel 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' saling bergantung satu sama lain, atau keduanya sepenuhnya independen hingga join [R2]?
- Jika batas 7 hari penjadwalan pembicaraan dihitung berdasarkan waktu server lokal vs UTC, pastikan sinkronisasi zona waktu konsisten antara frontend dan backend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveRejectionResponse`)
- item: a db step cannot address this checklist item (`usecase.handler`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-schedule-meeting, .leave-rejection-response`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelCompletionStatus`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestScheduleMeetingEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondRejectionHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 107955 tokens · 155 s
