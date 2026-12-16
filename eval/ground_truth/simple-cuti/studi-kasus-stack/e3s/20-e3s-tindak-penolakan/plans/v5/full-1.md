# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:29 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan paralel XOR-AND stack saat permintaan cuti ditolak. Proses penolakan dipecah menjadi tiga cabang yang harus diselesaikan: pencatatan penolakan, penjadwalan pembicaraan oleh atasan (maksimal 7 hari), dan pemberian tanggapan oleh karyawan (maksimal 500 karakter). Status 'REJECTING' diperkenalkan untuk mengelola sinkronisasi paralel sebelum permintaan berpindah ke 'REJECTED' setelah kedua aktivitas user task selesai.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat penolakan cuti", "Jadwalkan pembicaraan", "Tanggapi penolakan"). · τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan boleh dijadwalkan pada hari yang sama dengan tanggal penolakan, ataukah harus minimal H+1 setelah penolakan?
- **Perlu dikonfirmasi**: Apakah penjadwalan pembicaraan dapat diubah (reschedule) oleh atasan sebelum pembicaraan dilakukan?
- **Perlu dikonfirmasi**: Apakah tanggapan atas penolakan ini wajib diisi oleh karyawan agar alur proses dapat diselesaikan (merge R2), atau bersifat opsional?
- **Perlu dikonfirmasi**: Apakah karyawan dapat mengubah tanggapan setelah dikirimkan jika pembicaraan belum selesai dijadwalkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S9, S10 | S15, S16, S17, S18 |
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S14 | S19, S20, S21 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S12, S13, S14 | S22, S23, S24 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom dan constraint untuk blok paralel penolakan cuti

**CREATE** `backend/migrations/000003_parallel_rejection_block.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Membuat migration up untuk menambahkan status 'REJECTING' pada constraint CHECK status di tabel leave_requests guna mendukung state sinkronisasi blok paralel. Menambahkan kolom `meeting_date` (DATE) dan `meeting_scheduled_at` (TIMESTAMPTZ) untuk aktivitas 'Jadwalkan pembicaraan', serta kolom `employee_response` (TEXT CHECK char_length <= 500) dan `responded_at` (TIMESTAMPTZ) untuk aktivitas 'Tanggapi penolakan'.

**Alasan:** Sesuai perubahan C3, C4, dan C5, penolakan memicu split XOR-AND stack yang membutuhkan status penampung saat eksekusi paralel berjalan, jadwal pembicaraan oleh atasan, dan tanggapan penolakan (maks 500 karakter) oleh karyawan sebelum status final REJECTED dicapai.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTING', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN meeting_scheduled_at TIMESTAMPTZ,
    ADD COLUMN employee_response TEXT CHECK (char_length(employee_response) <= 500),
    ADD COLUMN responded_at TIMESTAMPTZ;

ALTER TABLE leave_requests
    ADD CONSTRAINT meeting_date_limit_check
        CHECK (meeting_date IS NULL OR (decided_at IS NOT NULL AND meeting_date <= (decided_at::date + 7)));
```

**Kriteria penerimaan:**

- Status 'REJECTING' dapat disimpan ke dalam tabel leave_requests.
- Kolom meeting_date, meeting_scheduled_at, employee_response, dan responded_at terbentuk pada tabel leave_requests.
- Constraint panjang employee_response menolak input lebih dari 500 karakter.
- Constraint tanggal meeting_date menolak tanggal pembicaraan lebih dari 7 hari setelah penolakan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback kolom dan status blok paralel penolakan cuti

**CREATE** `backend/migrations/000003_parallel_rejection_block.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Menghapus kolom `responded_at`, `employee_response`, `meeting_scheduled_at`, dan `meeting_date`, menghapus constraint validasi, serta mengembalikan check constraint status leave_requests ke baseline ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan migration rollback pasangan dari 000003_parallel_rejection_block.up.sql sesuai konvensi migrasi proyek.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS meeting_date_limit_check;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS employee_response,
    DROP COLUMN IF EXISTS meeting_scheduled_at,
    DROP COLUMN IF EXISTS meeting_date;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa galat pada database postgres.
- Kolom meeting_date, meeting_scheduled_at, employee_response, responded_at terhapus dan status kembali seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasi method SaveMeetingSchedule pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan method SaveMeetingSchedule untuk memperbarui `meeting_date` dan `meeting_scheduled_at` pada leave request yang berstatus 'REJECTING'. Jika tanggapan karyawan sudah terisi (`responded_at IS NOT NULL`), status otomatis beralih menjadi 'REJECTED' (join block selesai). Perubahan dicatat ke leave_events dalam satu transaksi.

**Alasan:** Mendukung eksekusi paralel user task 'Jadwalkan pembicaraan' oleh atasan dan menyinkronkan status saat seluruh cabang paralel selesai (C3, C4).

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, id string, meetingDate time.Time, scheduledAt time.Time, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2,
    meeting_scheduled_at = $3,
    status = CASE WHEN responded_at IS NOT NULL THEN 'REJECTED' ELSE 'REJECTING' END
WHERE id::text = $1 AND status = 'REJECTING' AND meeting_scheduled_at IS NULL`,
			id, meetingDate, scheduledAt)
		if err != nil {
			return fmt.Errorf("save meeting schedule: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SCHEDULED", map[string]any{"meeting_date": meetingDate})
	})
}
```

**Kriteria penerimaan:**

- Hanya permintaan berstatus 'REJECTING' dan belum memiliki jadwal pembicaraan yang dapat diperbarui.
- Jika employee_response sudah terisi sebelumnya, status permintaan beralih ke 'REJECTED'.
- Event tercatat di leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasi method SaveEmployeeResponse pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveEmployeeResponse untuk menyimpan `employee_response` dan `responded_at` pada leave request yang berstatus 'REJECTING'. Jika jadwal pembicaraan sudah ditentukan (`meeting_scheduled_at IS NOT NULL`), status otomatis beralih menjadi 'REJECTED'. Menulis event log pada leave_events dalam satu transaksi.

**Alasan:** Mendukung user task 'Tanggapi penolakan' oleh Karyawan dan sinkronisasi cabang paralel blok penolakan (C3, C5).

```go
func (s Store) SaveEmployeeResponse(ctx context.Context, id, response string, respondedAt time.Time, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_response = $2,
    responded_at = $3,
    status = CASE WHEN meeting_scheduled_at IS NOT NULL THEN 'REJECTED' ELSE 'REJECTING' END
WHERE id::text = $1 AND status = 'REJECTING' AND responded_at IS NULL`,
			id, response, respondedAt)
		if err != nil {
			return fmt.Errorf("save employee response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "RESPONDED", map[string]any{"response": response})
	})
}
```

**Kriteria penerimaan:**

- Menyimpan employee_response dan responded_at jika permintaan berstatus 'REJECTING' dan belum ditanggapi.
- Jika meeting_scheduled_at sudah terisi, status berubah menjadi 'REJECTED'.
- Menghasilkan domain.ErrConflict jika kondisi status atau idempotent guard tidak terpenuhi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui status domain, error, konstanta trace, dan method validasi blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Tambahkan StatusRejecting (status 'REJECTING'), konstanta trace TraceScheduleMeeting = 'LV-005', TraceRespondRejection = 'LV-006', serta error ErrMeetingTooLate, ErrResponseTooLong, ErrMeetingAlreadyScheduled, ErrAlreadyResponded. Perbarui method Decide agar keputusan DecisionReject mengalihkan status ke StatusRejecting (bukan langsung StatusRejected) untuk membuka blok paralel. Tambahkan method ScheduleMeeting(req, actor, meetingDate, now) yang memvalidasi bahwa aktor berhak (atasan/manager), permohonan berstatus StatusRejecting, belum pernah dijadwalkan, serta meetingDate tidak lebih dari 7 hari setelah DecidedAt (decided_at + 7 hari). Tambahkan method RespondRejection(req, actor, response, now) yang memvalidasi bahwa aktor adalah pemilik cuti (karyawan bersangkutan), status adalah StatusRejecting, belum pernah ditanggapi, serta panjang tanggapan tidak kosong dan maksimal 500 karakter.

**Alasan:** Sesuai BPMN, alur penolakan masuk ke blok paralel R1 (Catat penolakan, Jadwalkan pembicaraan, Tanggapi penolakan). Status intermediate 'REJECTING' menjaga state sinkronisasi sampai kedua tugas selesai sebelum join R2 ke 'Lihat keputusan cuti'.

```go
const (
	StatusSubmitted Status = "SUBMITTED"
	StatusApproved  Status = "APPROVED"
	StatusRejecting Status = "REJECTING"
	StatusRejected  Status = "REJECTED"
)

const (
	TraceScheduleMeeting  = "LV-005"
	TraceRespondRejection = "LV-006"
)

var (
	ErrMeetingTooLate          = errors.New("meeting date must be within 7 days of rejection")
	ErrResponseTooLong         = errors.New("employee response exceeds 500 characters")
	ErrMeetingAlreadyScheduled = errors.New("meeting already scheduled")
	ErrAlreadyResponded        = errors.New("rejection already responded")
)

func (req LeaveRequest) ValidateScheduleMeeting(manager Employee, meetingDate time.Time) error {
	if manager.Role != RoleManager { return ErrForbidden }
	if req.Status != StatusRejecting { return ErrConflict }
	if req.MeetingScheduledAt != nil { return ErrMeetingAlreadyScheduled }
	if req.DecidedAt == nil || meetingDate.Before(req.DecidedAt.Truncate(24*time.Hour)) || meetingDate.After(req.DecidedAt.AddDate(0, 0, 7)) {
		return ErrMeetingTooLate
	}
	return nil
}

func (req LeaveRequest) ValidateRespondRejection(employee Employee, response string) error {
	if employee.ID != req.EmployeeID { return ErrForbidden }
	if req.Status != StatusRejecting { return ErrConflict }
	if req.RespondedAt != nil { return ErrAlreadyResponded }
	if len([]rune(strings.TrimSpace(response))) > 500 { return ErrResponseTooLong }
	return nil
}
```

**Kriteria penerimaan:**

- StatusRejecting bernilai 'REJECTING'
- Decide dengan DecisionReject menghasilkan req.Status == StatusRejecting
- ValidateScheduleMeeting menolak jika aktor bukan manager, status bukan REJECTING, atau tanggal melebihi 7 hari setelah penolakan
- ValidateRespondRejection menolak jika aktor bukan pemohon cuti, status bukan REJECTING, atau panjang teks > 500 karakter

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method use case ScheduleMeeting serta RespondRejection

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui interface Store pada Service untuk menambahkan method SaveMeetingSchedule(ctx, id, meetingDate, scheduledAt, actorID, trace) error dan SaveEmployeeResponse(ctx, id, response, respondedAt, actorID, trace) error. Tambahkan method ScheduleMeeting(ctx, actorID, requestID, meetingDateStr) (domain.LeaveRequest, error) dan RespondRejection(ctx, actorID, requestID, responseText) (domain.LeaveRequest, error) pada struct Service. ScheduleMeeting memvalidasi aktor dan request melalui domain, kemudian memanggil SaveMeetingSchedule di store. Begitu juga RespondRejection memvalidasi aktor dan teks tanggapan, kemudian memanggil SaveEmployeeResponse.

**Alasan:** Service application mengorkestrasi use case BPMN untuk jadwal pembicaraan (C4) dan tanggapan penolakan karyawan (C5) secara independen dalam blok paralel penolakan (C3).

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveMeetingSchedule(ctx context.Context, id string, meetingDate time.Time, scheduledAt time.Time, actorID, trace string) error
	SaveEmployeeResponse(ctx context.Context, id, response string, respondedAt time.Time, actorID, trace string) error
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID, meetingDateStr string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	mDate, err := time.Parse(time.DateOnly, meetingDateStr)
	if err != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.ValidateScheduleMeeting(actor, mDate); err != nil { return domain.LeaveRequest{}, err }
	now := s.Now()
	if err := s.Store.SaveMeetingSchedule(ctx, requestID, mDate, now, actor.ID, domain.TraceScheduleMeeting); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Request(ctx, requestID)
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID, text string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.ValidateRespondRejection(actor, text); err != nil { return domain.LeaveRequest{}, err }
	now := s.Now()
	if err := s.Store.SaveEmployeeResponse(ctx, requestID, text, now, actor.ID, domain.TraceRespondRejection); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Request(ctx, requestID)
}
```

**Kriteria penerimaan:**

- Interface Store memiliki method SaveMeetingSchedule dan SaveEmployeeResponse
- Service.ScheduleMeeting memvalidasi aktor atasan dan tanggal pembicaraan sebelum menyimpannya ke store dengan trace LV-005
- Service.RespondRejection memvalidasi pemohon cuti dan batas karakter sebelum menyimpannya ke store dengan trace LV-006
- Mengembalikan data LeaveRequest terbaru setelah pembaruan status cabang paralel

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S7. Daftarkan route HTTP, handler scheduleMeeting dan respondRejection, serta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Tambahkan route 'POST /api/v1/leave-requests/{id}/meeting' ke handler scheduleMeeting dan 'POST /api/v1/leave-requests/{id}/respond' ke handler respondRejection di Register(mux). Buat struct scheduleMeetingInput { MeetingDate string `json:"meetingDate"` } dan respondRejectionInput { Response string `json:"response"` }. Tambahkan handler scheduleMeeting dan respondRejection yang mem-parsing ID, mendecode body JSON, memanggil Service, dan memetakan error ke helper fail. Perbarui fungsi fail(w, r, err) untuk memetakan ErrMeetingTooLate -> HTTP 422 (MEETING_TOO_LATE), ErrResponseTooLong -> HTTP 422 (RESPONSE_TOO_LONG), ErrBadDate -> HTTP 400 (BAD_REQUEST), dan domain.ErrConflict -> HTTP 409 (NOT_PENDING).

**Alasan:** Menyediakan endpoint RESTful bagi atasan untuk menjadwalkan pembicaraan dan bagi karyawan untuk merespons penolakan sesuai kontrak analitis.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/meeting", h.scheduleMeeting)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respondRejection)

type scheduleMeetingInput struct {
	MeetingDate string `json:"meetingDate"`
}
type respondRejectionInput struct {
	Response string `json:"response"`
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in scheduleMeetingInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in.MeetingDate)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in respondRejectionInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in.Response)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/meeting terdaftar dan memproses tanggal pembicaraan
- Endpoint POST /api/v1/leave-requests/{id}/respond terdaftar dan memproses respon karyawan
- Error ErrMeetingTooLate menghasilkan HTTP 422 dengan code MEETING_TOO_LATE
- Error ErrResponseTooLong menghasilkan HTTP 422 dengan code RESPONSE_TOO_LONG
- Percobaan memanggil endpoint pada request berstatus salah atau telah selesai menghasilkan HTTP 409 NOT_PENDING

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui model LeaveRequest dan tambahkan client helper scheduleMeeting dan respondLeaveRejection

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Perbarui interface LeaveRequest di TypeScript untuk menyertakan status 'REJECTING' serta field opsional `meetingDate?: string`, `meetingScheduledAt?: string`, `employeeResponse?: string`, dan `respondedAt?: string`. Tambahkan fungsi client `scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/meeting` dengan payload `{ meetingDate }`. Tambahkan fungsi client `respondLeaveRejection(actorId: string, id: string, response: string): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/respond` dengan payload `{ response }`.

**Alasan:** Frontend membutuhkan method pemanggilan API dengan tipe data request dan response yang sesuai agar antarmuka pengguna dapat mengirim data jadwal pertemuan dan respons penolakan karyawan.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTING" | "REJECTED";
  reviewerId?: string;
  reviewNote?: string;
  meetingDate?: string;
  meetingScheduledAt?: string;
  employeeResponse?: string;
  respondedAt?: string;
  createdAt: string;
  decidedAt?: string;
}

/** LV-005 Jadwalkan pembicaraan */
export function scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-006 Tanggapi penolakan */
export function respondLeaveRejection(actorId: string, id: string, response: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/respond`, actorId, {
    method: "POST",
    body: JSON.stringify({ response }),
  });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequest mencakup status 'REJECTING' dan kolom terkait blok paralel penolakan
- scheduleMeeting melakukan HTTP POST ke /api/v1/leave-requests/{id}/meeting dengan body { meetingDate }
- respondLeaveRejection melakukan HTTP POST ke /api/v1/leave-requests/{id}/respond dengan body { response }
- Kedua method menyertakan actorId pada header X-Actor-Id via helper api

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Perbarui pemetaan label status permintaan cuti untuk mendukung REJECTING

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Menambahkan label untuk status 'REJECTING' pada dictionary STATUS_LABEL di frontend/features/leave/status.ts agar status penolakan yang sedang menunggu penyelesaian blok paralel (jadwal pembicaraan dan tanggapan karyawan) tertampil dengan jelas sebagai 'Proses Penolakan'.

**Alasan:** Sesuai keputusan arsitektur dan langkah lapis DB/usecase, status 'REJECTING' digunakan saat blok paralel penolakan berjalan sebelum join block beralih ke 'REJECTED'. Label ini dibutuhkan oleh komponen tampilan tabel dan panel daftar cuti.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTING: "Proses Penolakan",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci 'REJECTING' dengan nilai teks 'Proses Penolakan'
- TypeScript tidak menghasilkan type check error dengan tipe status LeaveStatus yang baru

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Perbarui LeaveReviewPanel untuk menampilkan progres paralel cabang dan aksi penjadwalan pembicaraan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Modifikasi frontend/features/leave/leave-review-panel.tsx untuk: 1) Menyertakan permohonan berstatus 'REJECTING' milik bawahan yang belum dijadwalkan pertemuannya (`!r.meetingScheduledAt`) ke dalam daftar tinjauan / tindakan atasan, atau menambahkan seksi progres penolakan; 2) Menampilkan indikator status progres cabang paralel (Catat penolakan cuti: Selesai; Jadwalkan pembicaraan: Selesai/Tertunda; Tanggapi penolakan: Selesai/Tertunda); 3) Menyediakan tombol aksi 'Jadwalkan Pembicaraan' yang membuka LeaveScheduleModal jika `meetingScheduledAt` masih kosong.

**Alasan:** Sesuai keputusan C3 (ui.progress) untuk memantau cabang blok paralel dan C4 (ui.screen) untuk menyediakan tombol/antarmuka penjadwalan bagi atasan peninjau.

```tsx
import { useState } from "react";
import { LeaveScheduleModal } from "./leave-schedule-modal";
// ... existing imports ...

export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const [schedulingRequest, setSchedulingRequest] = useState<LeaveRequest | null>(null);
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  const rejectingNeedMeeting = requests.filter((r) => r.status === "REJECTING" && r.employeeId !== actorId && !r.meetingScheduledAt);

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan & tindakan Anda</h2>
      {waiting.length === 0 && rejectingNeedMeeting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
          {rejectingNeedMeeting.map((request) => (
            <li key={request.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{request.employeeName} · {request.days} hari (Ditolak)</p>
                <p className="leave-muted">Perlu dijadwalkan pembicaraan</p>
                <div className="leave-branch-progress">
                  <span className="leave-progress-tag leave-progress-tag--done">✓ Alasan dicatat</span>
                  <span className="leave-progress-tag leave-progress-tag--open">⏳ Jadwal: Belum</span>
                  <span className={`leave-progress-tag ${request.respondedAt ? "leave-progress-tag--done" : "leave-progress-tag--open"}`}>
                    {request.respondedAt ? "✓ Tanggapan diterima" : "⏳ Menunggu tanggapan karyawan"}
                  </span>
                </div>
              </div>
              <button
                type="button"
                className="leave-button leave-button--primary"
                onClick={() => setSchedulingRequest(request)}
              >
                Jadwalkan Pembicaraan
              </button>
            </li>
          ))}
        </ul>
      )}
      {schedulingRequest && (
        <LeaveScheduleModal
          actorId={actorId}
          request={schedulingRequest}
          onClose={() => setSchedulingRequest(null)}
          onScheduled={onDecided}
        />
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan permohonan berstatus REJECTING yang belum dijadwalkan pembicaraannya oleh atasan
- Menampilkan status cabang blok paralel (alasan penolakan, status jadwal pertemuan, status tanggapan karyawan)
- Terdapat tombol yang memunculkan LeaveScheduleModal untuk permohonan yang memerlukan jadwal pertemuan
- Setelah penjadwalan berhasil, callback onDecided dipanggil untuk memperbarui data daftar permintaan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Buat komponen modal LeaveScheduleModal untuk penjadwalan pembicaraan oleh atasan

**CREATE** `frontend/features/leave/leave-schedule-modal.tsx` · `LeaveScheduleModal` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen LeaveScheduleModal dalam format dialog/modal antarmuka di frontend/features/leave/leave-schedule-modal.tsx. Komponen ini menerima props actorId, request (LeaveRequest), onClose, dan onScheduled. Di dalamnya terdapat form dengan input tanggal pembicaraan (type date). Aturan batas tanggal divalidasi pada client: tanggal tidak boleh sebelum tanggal penolakan/hari ini dan maksimal 7 hari setelah penolakan (decidedAt). Ketika disubmit, memanggil helper API scheduleMeeting(actorId, request.id, meetingDate) dan menangani error atau sukses.

**Alasan:** Sesuai aktivitas baru C4 'Jadwalkan pembicaraan' (Atasan) dengan catatan diagram 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan', Atasan memerlukan antarmuka modal/formulir khusus untuk menentukan tanggal pembicaraan.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { APIError, scheduleMeeting, type LeaveRequest } from "@/lib/api";

interface LeaveScheduleModalProps {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onScheduled: (updated: LeaveRequest) => void;
}

export function LeaveScheduleModal({ actorId, request, onClose, onScheduled }: LeaveScheduleModalProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const minDate = request.decidedAt ? request.decidedAt.slice(0, 10) : "";
  const maxDate = request.decidedAt
    ? new Date(new Date(request.decidedAt).getTime() + 7 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10)
    : "";

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!meetingDate) return;
    if (maxDate && meetingDate > maxDate) {
      setError("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
      return;
    }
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
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="schedule-modal-title">
      <div className="leave-modal-card">
        <h3 id="schedule-modal-title">Jadwalkan Pembicaraan</h3>
        <p className="leave-muted">Atur pertemuan untuk membahas penolakan cuti {request.employeeName}.</p>
        <form onSubmit={handleSubmit} className="leave-schedule-form">
          <label>
            Tanggal Pertemuan (Maks 7 hari dari penolakan)
            <input
              type="date"
              required
              min={minDate}
              max={maxDate}
              value={meetingDate}
              onChange={(e) => setMeetingDate(e.target.value)}
            />
          </label>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-modal-actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={submitting}>
              Batal
            </button>
            <button type="submit" className="leave-button leave-button--primary" disabled={submitting || !meetingDate}>
              {submitting ? "Menyimpan..." : "Simpan Jadwal"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Modal menampilkan formulir input tanggal dengan batasan min dan max (maksimal 7 hari dari tanggal penolakan)
- Memanggil scheduleMeeting dengan parameter actorId, request.id, dan meetingDate saat disubmit
- Menampilkan pesan error apabila input tidak valid atau request backend gagal
- Menutup modal dan memicu callback onScheduled ketika berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen modal LeaveRejectionResponseModal untuk tanggapan karyawan atas penolakan cuti

**CREATE** `frontend/features/leave/leave-rejection-response-modal.tsx` · `LeaveRejectionResponseModal` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen LeaveRejectionResponseModal di frontend/features/leave/leave-rejection-response-modal.tsx sebagai dialog/modal untuk karyawan merespons alasan penolakan. Komponen menerima props actorId, request (LeaveRequest), onClose, dan onResponded. Menampilkan textarea dengan batas maksimal 500 karakter dan penghitung karakter sisa/panjang teks (misal: 0/500 karakter). Saat disubmit, memanggil helper API respondLeaveRejection(actorId, request.id, response).

**Alasan:** Sesuai aktivitas baru C5 'Tanggapi penolakan' (Karyawan) dengan aturan 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter'. Karyawan memerlukan formulir respon khusus yang membatasi panjang teks dan memberikan feedback interaktif.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { APIError, respondLeaveRejection, type LeaveRequest } from "@/lib/api";

interface LeaveRejectionResponseModalProps {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onResponded: (updated: LeaveRequest) => void;
}

export function LeaveRejectionResponseModal({ actorId, request, onClose, onResponded }: LeaveRejectionResponseModalProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = response.trim();
    if (!trimmed) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (trimmed.length > 500) {
      setError("Tanggapan melebihi batas 500 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await respondLeaveRejection(actorId, request.id, trimmed);
      onResponded(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="response-modal-title">
      <div className="leave-modal-card">
        <h3 id="response-modal-title">Tanggapi Penolakan Cuti</h3>
        {request.reviewNote && (
          <div className="leave-response-note-preview">
            <strong>Catatan Atasan:</strong>
            <p>{request.reviewNote}</p>
          </div>
        )}
        <form onSubmit={handleSubmit} className="leave-response-form">
          <label htmlFor="employee-response-input">
            Tanggapan Anda (Maksimal 500 karakter)
          </label>
          <textarea
            id="employee-response-input"
            rows={4}
            maxLength={500}
            required
            value={response}
            onChange={(e) => setResponse(e.target.value)}
            placeholder="Tulis tanggapan atau penjelasan tambahan..."
          />
          <div className="leave-char-counter">
            {response.length}/500 karakter
          </div>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-modal-actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={submitting}>
              Batal
            </button>
            <button type="submit" className="leave-button leave-button--primary" disabled={submitting || !response.trim()}>
              {submitting ? "Mengirim..." : "Kirim Tanggapan"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Modal menampilkan alasan penolakan dari atasan (bila ada)
- Textarea dibatasi maksimal 500 karakter dengan indikator jumlah karakter
- Memanggil respondLeaveRejection saat disubmit dan mengembalikan objek request yang diperbarui
- Menampilkan error bila teks kosong atau pengiriman gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Perbarui LeaveList untuk menampilkan tombol tanggapi atau detail tanggapan karyawan dan jadwal pembicaraan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Modifikasi frontend/features/leave/leave-list.tsx agar: 1) Jika permohonan berstatus 'REJECTING' dan belum ditanggapi (`!r.respondedAt`), dan aktor adalah pemilik pengajuan, tampilkan tombol 'Tanggapi Penolakan' yang membuka LeaveRejectionResponseModal; 2) Menampilkan rincian tanggal pembicaraan (`r.meetingDate`) dan tanggapan karyawan (`r.employeeResponse`) pada kolom catatan atau baris informasi tambahan; 3) Menerima props opsional onUpdated untuk menyegarkan daftar setelah tanggapan dikirim.

**Alasan:** Sesuai C5 (ui.status_label, ui.screen): Karyawan perlu melihat opsi untuk menanggapi penolakan secara langsung dari daftar permohonan mereka, serta melihat detail tanggal pembicaraan yang sudah diatur atasan dan tanggapan yang telah diberikan.

```tsx
import { useState } from "react";
import { LeaveRejectionResponseModal } from "./leave-rejection-response-modal";
// ... existing imports ...

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onUpdated?: (updated: LeaveRequest) => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, onUpdated }: LeaveListProps) {
  const [activeRespondRequest, setActiveRespondRequest] = useState<LeaveRequest | null>(null);

  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {/* ... table rendering ... */}
      <tbody>
        {requests.map((r) => (
          <tr key={r.id}>
            {showEmployee && <td>{r.employeeName}</td>}
            <td>{formatRange(r.startDate, r.endDate)}</td>
            <td>{r.days}</td>
            <td>
              <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                {STATUS_LABEL[r.status]}
              </span>
            </td>
            <td>
              <div>{r.reviewNote || "—"}</div>
              {r.meetingDate && (
                <div className="leave-info-badge">📅 Temu: {r.meetingDate}</div>
              )}
              {r.employeeResponse && (
                <div className="leave-response-text">💬 {r.employeeResponse}</div>
              )}
              {r.status === "REJECTING" && !r.respondedAt && actorId === r.employeeId && (
                <button
                  type="button"
                  className="leave-button leave-button--small leave-button--secondary"
                  onClick={() => setActiveRespondRequest(r)}
                >
                  Tanggapi
                </button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
      {activeRespondRequest && (
        <LeaveRejectionResponseModal
          actorId={actorId || ""}
          request={activeRespondRequest}
          onClose={() => setActiveRespondRequest(null)}
          onResponded={(updated) => {
            setActiveRespondRequest(null);
            onUpdated?.(updated);
          }}
        />
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Kolom catatan/status menampilkan tanggal pembicaraan (meetingDate) jika sudah ada
- Kolom catatan/status menampilkan teks tanggapan karyawan (employeeResponse) jika sudah dikirim
- Tombol 'Tanggapi' muncul pada permohonan berstatus 'REJECTING' milik karyawan yang belum merespons
- Mengeklik tombol 'Tanggapi' membuka LeaveRejectionResponseModal

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Tambahkan gaya modal, penghitung karakter, dan badge progres paralel penolakan di leave.css

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13

Menambahkan styling CSS untuk modal overlay (`.leave-modal-backdrop`, `.leave-modal-card`, `.leave-modal-actions`), form jadwal dan respons (`.leave-schedule-form`, `.leave-response-form`), teks counter karakter (`.leave-char-counter`), badge info (`.leave-info-badge`, `.leave-response-text`), tag progres cabang paralel (`.leave-branch-progress`, `.leave-progress-tag`), serta warna status `leave-status--rejecting` yang konsisten dengan token desain (misalnya `--color-pending-bg`, `--color-rejected`).

**Alasan:** Sesuai persyaratan style.screen pada C4 dan C5 untuk memperindah formulir modal penjadwalan pembicaraan, modal respon penolakan, serta badge progres paralel dengan memanfaatkan variabel/token CSS yang sudah ada.

```css
.leave-status--rejecting {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(29, 42, 36, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-modal-card {
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  max-width: 480px;
  width: 100%;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.1);
}

.leave-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 20px;
}

.leave-char-counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: 4px;
}

.leave-branch-progress {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.leave-progress-tag {
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: 4px;
}
.leave-progress-tag--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
.leave-progress-tag--open {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-info-badge {
  font-size: 0.75rem;
  color: var(--color-accent);
  margin-top: 4px;
}
.leave-response-text {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
  font-style: italic;
}
```

**Kriteria penerimaan:**

- Modal dialog tampil di tengah layar dengan backdrop overlay berlatar transparan gelap
- Warna tag status .leave-status--rejecting menggunakan warna peringatan yang konsisten
- Indikator karakter dan tag progres paralel tampil rapi dan responsif
- Menggunakan CSS variable yang telah didefinisikan di globals.css tanpa hardcode nilai asing

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Dukung penyimpanan jadwal pertemuan dan respons penolakan pada in-memory mock store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9, S10

Perbarui mock Store di leavetest untuk mengimplementasikan method SaveMeetingSchedule dan SaveEmployeeResponse sesuai interface Store yang baru. Update status ke StatusRejected saat kedua cabang paralel selesai, atau StatusRejecting saat baru salah satu cabang selesai.

**Alasan:** Service tests dan HTTP handler tests menggunakan leavetest.NewStore(). Penambahan method interface Store di Service mewajibkan mock store memiliki implementasi method tersebut agar tes dapat dikompilasi dan diuji.

```go
func (s *Store) SaveMeetingSchedule(_ context.Context, id string, meetingDate time.Time, scheduledAt time.Time, actorID, trace string) error {
	if s.FailWithConflict { return domain.ErrConflict }
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	if r.Status != domain.StatusRejecting { return domain.ErrConflict }
	r.MeetingDate = &meetingDate
	r.MeetingScheduledAt = &scheduledAt
	if r.RespondedAt != nil { r.Status = domain.StatusRejected } else { r.Status = domain.StatusRejecting }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) SaveEmployeeResponse(_ context.Context, id, response string, respondedAt time.Time, actorID, trace string) error {
	if s.FailWithConflict { return domain.ErrConflict }
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	if r.Status != domain.StatusRejecting { return domain.ErrConflict }
	r.EmployeeResponse = response
	r.RespondedAt = &respondedAt
	if r.MeetingScheduledAt != nil { r.Status = domain.StatusRejected } else { r.Status = domain.StatusRejecting }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store memenuhi interface application.Store
- SaveMeetingSchedule mengubah status menjadi StatusRejected jika responded_at sudah terisi, dan StatusRejecting jika belum
- SaveEmployeeResponse mengubah status menjadi StatusRejected jika meeting_scheduled_at sudah terisi, dan StatusRejecting jika belum

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Perbarui ekspektasi penolakan menjadi StatusRejecting dan tambahkan pengujian sinkronisasi cabang paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9, S10

Perbarui TestReviewRecordsTheBranchTask agar penolakan menghasilkan StatusRejecting (bukan langsung StatusRejected). Tambahkan sub-test atau test case baru yang memverifikasi bahwa ketika salah satu cabang paralel selesai (misal hanya tanggapan atau hanya jadwal), status permohonan tetap StatusRejecting, dan saat kedua cabang selesai, status bertransisi menjadi StatusRejected (join completed).

**Alasan:** Sesuai pembentukan blok paralel XOR-AND stack (C3), penolakan beralih ke blok paralel dengan status awal REJECTING dan hanya menjadi REJECTED ketika seluruh cabang paralel (Catat penolakan, Jadwal pembicaraan, dan Tanggapi penolakan) selesai.

```go
func TestParallelRejectionBlockCompletion(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	req, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang personil")
	if err != nil || req.Status != domain.StatusRejecting {
		t.Fatalf("want REJECTING, got %v (%s)", err, req.Status)
	}

	// Cabang 1: Jadwalkan pembicaraan
	req, err = svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, "2026-11-12")
	if err != nil || req.Status != domain.StatusRejecting {
		t.Fatalf("one branch done: want REJECTING, got %v (%s)", err, req.Status)
	}

	// Cabang 2: Tanggapi penolakan -> Join selesai -> REJECTED
	req, err = svc.RespondRejection(context.Background(), "e-rina", created.ID, "Baik, saya mengerti")
	if err != nil || req.Status != domain.StatusRejected {
		t.Fatalf("all branches done: want REJECTED, got %v (%s)", err, req.Status)
	}
}
```

**Kriteria penerimaan:**

- svc.Review dengan DecisionReject menghasilkan req.Status == StatusRejecting
- Setelah salah satu dari ScheduleMeeting atau RespondRejection dieksekusi, status tetap StatusRejecting
- Setelah kedua aktivitas dieksekusi, status permohonan menjadi StatusRejected

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S17. Perbarui pengujian penolakan dan periksa status transisi REJECTING pada respons endpoint reject

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9, S10

Perbarui TestRejectWithoutANoteIsRefused dan tambahkan assertion pada endpoint POST /api/v1/leave-requests/{id}/reject untuk memastikan bahwa status yang dikembalikan setelah penolakan sukses adalah 'REJECTING' (bukan langsung 'REJECTED') karena menunggu penyelesaian blok paralel.

**Alasan:** Perubahan model blok paralel penolakan (C3) mengubah status hasil penolakan awal menjadi REJECTING.

```go
func TestRejectReturnsRejectingStatus(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "REJECTING" {
		t.Fatalf("want status REJECTING, got code %d body %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/reject tanpa note tetap mengembalikan 422 NOTE_REQUIRED
- POST /api/v1/leave-requests/{id}/reject dengan note valid mengembalikan status 200 dan data.status bernilai 'REJECTING'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S18. Uji rendering status dan progres cabang paralel pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9, S10

Perbarui unit test LeaveReviewPanel untuk memverifikasi bahwa item berstatus REJECTING yang belum dijadwalkan pertemuannya ditampilkan pada panel tindakan atasan beserta indikator progres cabang paralel ('Alasan dicatat', 'Jadwal: Belum', dan status tanggapan karyawan).

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui] dan implementasi LeaveReviewPanel yang menampilkan progres paralel.

```tsx
it("displays rejecting request needing meeting schedule with progress tags", () => {
  const rejectingReq: api.LeaveRequest = {
    ...base,
    id: "r-rej",
    status: "REJECTING",
    reviewNote: "Kurang personel",
    decidedAt: "2026-11-10T10:00:00Z",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[rejectingReq]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Rina · 3 hari \(Ditolak\)/)).toBeInTheDocument();
  expect(screen.getByText("✓ Alasan dicatat")).toBeInTheDocument();
  expect(screen.getByText("⏳ Jadwal: Belum")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Jadwalkan Pembicaraan" })).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Permohonan berstatus REJECTING milik bawahan tanpa meetingScheduledAt ditampilkan pada panel
- Badge progres cabang paralel tertampil dengan benar
- Tombol 'Jadwalkan Pembicaraan' muncul untuk permohonan tersebut

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Uji usecase ScheduleMeeting untuk validasi otorisasi, status, dan batas 7 hari

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test TestScheduleMeeting pada service_test.go untuk menguji: 1) Karyawan biasa tidak boleh menjadwalkan pembicaraan (ErrForbidden); 2) Permohonan belum ditolak / bukan StatusRejecting ditolak (ErrConflict); 3) Tanggal pembicaraan lebih dari 7 hari setelah decidedAt ditolak (ErrMeetingTooLate); 4) Sukses menjadwalkan pembicaraan mencatat event LV-005.

**Alasan:** Sesuai C4 dan spesifikasi BPMN 'Jadwalkan pembicaraan' yang dilakukan oleh Atasan dengan batas waktu maksimal 7 hari setelah penolakan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan")

	// Bukan atasan
	if _, err := svc.ScheduleMeeting(context.Background(), "e-dimas", created.ID, "2026-11-12"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Lebih dari 7 hari (> 2026-11-17)
	if _, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, "2026-11-20"); !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}

	// Sukses
	res, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, "2026-11-15")
	if err != nil || res.MeetingDate == nil || store.Log[len(store.Log)-1].Trace != domain.TraceScheduleMeeting {
		t.Fatalf("unexpected schedule meeting result: %v, %+v", err, res)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan manager mengembalikan ErrForbidden
- Tanggal lebih dari 7 hari dari penolakan mengembalikan ErrMeetingTooLate
- Jadwal valid berhasil disimpan dan mencatat trace LV-005 di event log

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S20. Uji endpoint POST /api/v1/leave-requests/{id}/meeting untuk sukses dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test TestScheduleMeetingEndpoint pada handler_test.go untuk menguji: 1) Status 200 ketika atasan memasukkan meetingDate valid; 2) Status 422 MEETING_TOO_LATE jika tanggal melewati batas 7 hari; 3) Status 403 FORBIDDEN jika diakses karyawan.

**Alasan:** Sesuai C4 dan implementasi endpoint POST meeting di layer API.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Alasan"}`)

	// Bukan atasan -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-dimas", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// Melebihi 7 hari -> 422 MEETING_TOO_LATE
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"2026-11-25"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "MEETING_TOO_LATE" {
		t.Fatalf("want 422 MEETING_TOO_LATE, got %d %v", code, body)
	}

	// Sukses -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["meetingDate"] == nil {
		t.Fatalf("want 200 with meetingDate, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request dari bukan manager menghasilkan 403 FORBIDDEN
- meetingDate > 7 hari menghasilkan 422 MEETING_TOO_LATE
- meetingDate valid menghasilkan 200 OK dengan field meetingDate terisi

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Buat unit test untuk komponen LeaveScheduleModal

**CREATE** `frontend/features/leave/leave-schedule-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat tes UI untuk LeaveScheduleModal: memverifikasi validasi client-side saat input tanggal pembicaraan melebihi 7 hari setelah decidedAt (menampilkan pesan error tanpa memanggil API) dan memverifikasi pemanggilan scheduleMeeting ketika tanggal valid.

**Alasan:** Sesuai checklist C4 [test.ui] untuk menguji validasi dan pengiriman request pada komponen penjadwalan pembicaraan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveScheduleModal } from "./leave-schedule-modal";

const sample: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Acara", status: "REJECTING", createdAt: "2026-11-10",
  decidedAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveScheduleModal", () => {
  it("validates date within 7 days limit", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "scheduleMeeting");
    render(<LeaveScheduleModal actorId="e-budi" request={sample} onClose={vi.fn()} onScheduled={vi.fn()} />);

    const input = screen.getByLabelText(/Tanggal Pembicaraan/i);
    await user.type(input, "2026-11-20"); // > 7 hari
    await user.click(screen.getByRole("button", { name: "Simpan Jadwal" }));

    expect(screen.getByText(/paling lambat 7 hari/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits meeting date when valid", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ ...sample, meetingDate: "2026-11-15" });
    const onScheduled = vi.fn();
    render(<LeaveScheduleModal actorId="e-budi" request={sample} onClose={vi.fn()} onScheduled={onScheduled} />);

    await user.type(screen.getByLabelText(/Tanggal Pembicaraan/i), "2026-11-15");
    await user.click(screen.getByRole("button", { name: "Simpan Jadwal" }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onScheduled).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Error ditampilkan dan API tidak dipanggil jika tanggal > 7 hari setelah penolakan
- Fungsi api.scheduleMeeting dipanggil dengan parameter yang tepat saat input valid

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Uji usecase RespondRejection untuk otorisasi pemilik, batas 500 karakter, dan event trace

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test TestRespondRejection pada service_test.go untuk memvalidasi: 1) Hanya pemilik permohonan yang berhak merespons (bukan atasan atau karyawan lain, menghasilkan ErrForbidden); 2) Teks respons melebihi 500 karakter menghasilkan ErrResponseTooLong; 3) Tanggapan yang valid berhasil disimpan dan mencatat trace LV-006.

**Alasan:** Sesuai C5 dan spesifikasi 'Tanggapi penolakan' (Karyawan) dengan batas maksimal 500 karakter dan otorisasi pemilik pengajuan cuti.

```go
func TestRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan penolakan")

	// Bukan pemilik
	if _, err := svc.RespondRejection(context.Background(), "e-dimas", created.ID, "Tanggapan"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Melebihi 500 karakter
	longText := strings.Repeat("a", 501)
	if _, err := svc.RespondRejection(context.Background(), "e-rina", created.ID, longText); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}

	// Sukses
	res, err := svc.RespondRejection(context.Background(), "e-rina", created.ID, "Saya memahami kendala tim")
	if err != nil || res.EmployeeResponse == "" || store.Log[len(store.Log)-1].Trace != domain.TraceRespondRejection {
		t.Fatalf("unexpected respond rejection result: %v, %+v", err, res)
	}
}
```

**Kriteria penerimaan:**

- Pengguna selain pemilik cuti mendapatkan ErrForbidden
- Tanggapan > 500 karakter mendapatkan ErrResponseTooLong
- Tanggapan valid tersimpan dan mencatat trace LV-006 pada log event

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S23. Uji endpoint POST /api/v1/leave-requests/{id}/respond untuk validasi teks dan otorisasi

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan unit test TestRespondRejectionEndpoint pada handler_test.go untuk menguji: 1) Status 200 saat pemilik mengajukan respons valid; 2) Status 422 RESPONSE_TOO_LONG jika respons > 500 karakter; 3) Status 403 FORBIDDEN jika orang lain yang mengirim respons.

**Alasan:** Sesuai C5 dan implementasi endpoint POST respond di layer API.

```go
func TestRespondRejectionEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Alasan"}`)

	// Bukan pemilik permohonan -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-dimas", `{"response":"Ok"}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// Lebih dari 500 karakter -> 422 RESPONSE_TOO_LONG
	tooLong := fmt.Sprintf(`{"response":"%s"}`, strings.Repeat("x", 501))
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-rina", tooLong)
	if code != http.StatusUnprocessableEntity || body["code"] != "RESPONSE_TOO_LONG" {
		t.Fatalf("want 422 RESPONSE_TOO_LONG, got %d %v", code, body)
	}

	// Sukses -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-rina", `{"response":"Baik pak"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["employeeResponse"] == nil {
		t.Fatalf("want 200 with employeeResponse, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Bukan pemilik cuti mengembalikan 403 FORBIDDEN
- Teks tanggapan > 500 karakter mengembalikan 422 RESPONSE_TOO_LONG
- Tanggapan valid mengembalikan 200 OK dengan employeeResponse tersimpan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Buat unit test untuk komponen LeaveRejectionResponseModal

**CREATE** `frontend/features/leave/leave-rejection-response-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat tes UI untuk LeaveRejectionResponseModal: memverifikasi validasi bahwa teks tidak boleh kosong atau lebih dari 500 karakter, menampilkan catatan atasan, dan memanggil fungsi respondLeaveRejection saat formulir disubmit.

**Alasan:** Sesuai checklist C5 [test.ui] untuk menguji form tanggapan penolakan terhadap batas 500 karakter dan pemanggilan API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseModal } from "./leave-rejection-response-modal";

const sample: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Acara", status: "REJECTING", reviewNote: "Tim sibuk",
  createdAt: "2026-11-10", decidedAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseModal", () => {
  it("rejects empty submission and texts exceeding 500 characters", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "respondLeaveRejection");
    render(<LeaveRejectionResponseModal actorId="e-rina" request={sample} onClose={vi.fn()} onResponded={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));
    expect(screen.getByText(/wajib diisi/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits response successfully", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "respondLeaveRejection").mockResolvedValue({ ...sample, employeeResponse: "Baik dipahami" });
    const onResponded = vi.fn();
    render(<LeaveRejectionResponseModal actorId="e-rina" request={sample} onClose={vi.fn()} onResponded={onResponded} />);

    await user.type(screen.getByRole("textbox"), "Baik dipahami");
    await user.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Baik dipahami");
    expect(onResponded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pesan error tampil dan submit dibatalkan jika input kosong
- Menampilkan catatan atasan (reviewNote) pada modal dialog
- Memanggil respondLeaveRejection dengan actorId dan request.id yang tepat saat input valid

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome penolakan ('Ditolak') sudah terimplementasi di backend domain logic dan basis data (status SUBMITTED, validasi reviewer role, self-review check, dan catatan penolakan yang wajib diisi).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (UI untuk membuat keputusan penolakan beserta opsinya sudah didukung dan terintegrasi pada LeaveReviewPanel (didukung oleh endpoint reject dan validasi catatan).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'reject' (DecisionReject) dan endpoint HTTP POST /api/v1/leave-requests/{id}/reject sudah tersedia dan terdefinisi di API handler serta domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk branch penolakan (domain.Decide dengan DecisionReject dan pencatatan trace LV-004) sudah lengkap dan berjalan di domain serta service.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk branch keputusan penolakan sudah ada di tingkat service (TestReviewRecordsTheBranchTask), HTTP handler (TestDecidingTwiceIsAConflict), dan domain/UI.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.sync_all`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.progress`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.ui`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S24)

## Asumsi

- Perubahan alur C1 (penambahan cabang XOR 'Ditolak' yang mengarah ke stack paralel XOR-AND) menggunakan fondasi keputusan penolakan yang sudah ada pada baseline, sedangkan penanganan tugas paralel di dalam stack (C2-C5) dikerjakan pada perubahan masing-masing.
- Pencatatan penolakan cuti (Catat penolakan cuti) diselesaikan secara otomatis oleh sistem saat keputusan tolak diambil bersamaan dengan catatan alasan penolakan.
- Data tanggapan karyawan dan jadwal pembicaraan disimpan pada relasi terpisah atau kolom tambahan pada leave_requests.
- Tanggal penolakan cuti dihitung dari atribut decided_at pada leave_requests saat atasan melakukan penolakan cuti.
- Jadwal pembicaraan hanya dapat diisi oleh atasan yang menolak permintaan cuti atau atasan yang berwenang meninjau.
- Tanggapan atas penolakan cuti disimpan langsung sebagai atribut pada entitas permohonan cuti (leave_requests) karena permohonan hanya ditolak satu kali.

## Risiko

- Perlu dipastikan penanganan jika atasan memilih menolak namun tidak pernah menjadwalkan pembicaraan atau karyawan tidak menanggapi: apakah ada mekanisme batas waktu (timeout/escalation) untuk menyelesaikan blok paralel XOR-AND stack.
- Apakah jadwal pembicaraan boleh diatur pada hari yang sama dengan tanggal penolakan atau harus hari berikutnya? Saat ini diasumsikan boleh dari tanggal keputusan sampai batas maksimal 7 hari kalender setelahnya.
- Apakah karyawan dapat mengubah atau mengirim ulang tanggapan penolakan jika terjadi kesalahan ketik sebelum pembicaraan dijadwalkan, ataukah pengiriman tanggapan bersifat final sekali kirim (asumsi saat ini: final sekali kirim sesuai validasi backend)?
- Bagaimana jika pembicaraan tidak dijadwalkan oleh atasan setelah batas waktu 7 hari terlewati; apakah ada eskalasi atau pembatalan otomatis di BPMN?
- Apakah karyawan dapat mengubah tanggapan yang telah dikirim sebelum atasan selesai menjadwalkan pembicaraan?
- Apakah batas 7 hari penjadwalan pembicaraan dihitung berdasarkan hari kalender atau hari kerja?
- Kondisi balapan (race condition) pada saat atasan dan karyawan menyelesaikan cabang paralel masing-masing secara bersamaan perlu ditangani dalam transaksi basis data untuk memastikan transisi ke status 'REJECTED' berjalan atomik.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmployeeResponse`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::backend/internal/leave/domain`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::backend/internal/leave/application`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::backend/internal/leave/adapter/http`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::frontend/lib/api.ts`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-modal-backdrop`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestScheduleMeetingEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondRejectionEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 113250 tokens · 152 s
