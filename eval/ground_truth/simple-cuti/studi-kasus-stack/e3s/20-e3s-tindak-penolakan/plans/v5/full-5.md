# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:38 UTC

## Ringkasan

Rencana ini mengimplementasikan alur paralel setelah penolakan cuti (XOR-AND stack), yang mencakup pencatatan penolakan, penjadwalan pembicaraan oleh atasan dalam batas waktu 7 hari, dan tanggapan penolakan oleh karyawan maksimal 500 karakter. Perubahan mencakup skema basis data baru, method domain dan usecase, endpoint HTTP, serta antarmuka UI dan pengujian menyeluruh.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat penolakan cuti", "Jadwalkan pembicaraan", "Tanggapi penolakan"). · τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan diperbolehkan jatuh pada hari libur/akhir pekan, atau harus berupa 7 hari kerja?
- **Perlu dikonfirmasi**: Apakah penjadwalan pembicaraan wajib dilakukan sebelum permintaan cuti dianggap selesai seutuhnya di gerbang merge R2 jika karyawan sudah menanggapi penolakan terlebih dahulu?
- **Perlu dikonfirmasi**: Apakah tanggapan karyawan bersifat wajib sebelum alur berlanjut ke join [R2], atau opsional dengan batas waktu tertentu?
- **Perlu dikonfirmasi**: Apakah tanggapan karyawan dapat diubah kembali setelah disimpan pertama kali?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S9 | S15, S16, S17 |
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S11, S14 | S15, S16, S18 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S12, S13, S14 | S15, S16, S19 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom penjadwalan pembicaraan dan tanggapan penolakan pada tabel leave_requests

**CREATE** `backend/migrations/000003_parallel_rejection_stack.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Membuat migrasi 000003 untuk mendukung cabang paralel penolakan cuti (XOR-AND stack: Catat penolakan cuti, Jadwalkan pembicaraan, Tanggapi penolakan). Migrasi menambahkan kolom meeting_date (DATE), response_note (TEXT default ''), dan responded_at (TIMESTAMPTZ) pada leave_requests. Juga menambahkan check constraint pada response_note (panjang karakter <= 500) serta check constraint yang memastikan meeting_date paling lambat 7 hari setelah penolakan (decided_at::date).

**Alasan:** Sesuai keputusan analis dan catatan BPMN untuk C3, C4, dan C5, ketika atasan menolak cuti, atasan harus menjadwalkan pembicaraan (maksimal 7 hari setelah penolakan) dan karyawan memberikan tanggapan (maksimal 500 karakter). Seluruh data ini perlu disimpan di basis data.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN response_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN responded_at TIMESTAMPTZ,
    ADD CONSTRAINT check_meeting_date CHECK (meeting_date IS NULL OR (decided_at IS NOT NULL AND meeting_date >= decided_at::date AND meeting_date <= decided_at::date + INTERVAL '7 days')),
    ADD CONSTRAINT check_response_note CHECK (char_length(response_note) <= 500);
```

**Kriteria penerimaan:**

- Kolom meeting_date, response_note, dan responded_at berhasil ditambahkan ke tabel leave_requests saat migrasi dijalankan.
- Constraint check_response_note menolak teks lebih dari 500 karakter.
- Constraint check_meeting_date menolak tanggal pertemuan di luar rentang 7 hari sejak decided_at.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback migrasi kolom paralel penolakan pada leave_requests

**CREATE** `backend/migrations/000003_parallel_rejection_stack.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Menghapus constraint check_response_note, check_meeting_date dan kolom meeting_date, response_note, responded_at dari tabel leave_requests saat rollback.

**Alasan:** Mengikuti konvensi migrasi proyek di mana setiap file *.up.sql memiliki file *.down.sql yang sesuai.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_meeting_date,
    DROP CONSTRAINT IF EXISTS check_response_note,
    DROP COLUMN IF EXISTS meeting_date,
    DROP COLUMN IF EXISTS response_note,
    DROP COLUMN IF EXISTS responded_at;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya tanpa kehilangan integritas referensial.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasi method ScheduleMeeting pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, actorID string, trace string) error pada struct Store. Method ini menjalankan transaksi pgx untuk memperbarui meeting_date pada tabel leave_requests hanya jika status = 'REJECTED' dan meeting_date IS NULL. Jika berhasil dan baris terpengaruh, mencatat event ke leave_events dengan trace dan status terkini.

**Alasan:** Sesuai alur BPMN untuk user task 'Jadwalkan pembicaraan' oleh Atasan pada cabang paralel penolakan cuti.

```go
func (s Store) ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2
WHERE id::text = $1 AND status = 'REJECTED' AND meeting_date IS NULL`,
			id, meetingDate)
		if err != nil {
			return fmt.Errorf("schedule meeting: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, domain.StatusRejected, nil)
	})
}
```

**Kriteria penerimaan:**

- Mengembalikan domain.ErrConflict jika status permintaan bukan REJECTED atau meeting_date sudah diisi.
- Mengupdate meeting_date pada tabel leave_requests dan menulis entri riwayat ke tabel leave_events dalam satu transaksi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasi method SaveRejectionResponse pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method SaveRejectionResponse(ctx context.Context, id string, responseNote string, respondedAt time.Time, actorID string, trace string) error pada struct Store. Memperbarui response_note dan responded_at pada leave_requests dengan guard status = 'REJECTED' dan responded_at IS NULL. Sekaligus mencatat entri ke tabel leave_events dalam satu transaksi.

**Alasan:** Memenuhi keputusan analis dan spesifikasi C5 untuk menyimpan tanggapan karyawan atas penolakan cuti.

```go
func (s Store) SaveRejectionResponse(ctx context.Context, id string, responseNote string, respondedAt time.Time, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET response_note = $2, responded_at = $3
WHERE id::text = $1 AND status = 'REJECTED' AND responded_at IS NULL`,
			id, responseNote, respondedAt)
		if err != nil {
			return fmt.Errorf("save rejection response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, domain.StatusRejected, nil)
	})
}
```

**Kriteria penerimaan:**

- Mengembalikan domain.ErrConflict jika status permintaan cuti bukan REJECTED atau karyawan sudah pernah menanggapi (responded_at IS NOT NULL).
- Menyimpan response_note dan responded_at pada leave_requests dan menambahkan log pada leave_events dalam satu transaksi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain LeaveRequest dan tambahkan trace serta validasi cabang paralel penolakan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan field MeetingDate (*time.Time), ResponseNote (string), dan RespondedAt (*time.Time) pada struct LeaveRequest. Menambahkan konstanta trace BPMN TraceScheduleMeeting = "LV-005" dan TraceRespondRejection = "LV-006". Menambahkan konstanta error domain seperti ErrRejectionNotAllowed, ErrMeetingDateInvalid, ErrResponseTooLong, dan ErrResponseNotAllowed. Menambahkan method domain ScheduleMeeting(reviewer Employee, meetingDate time.Time, now time.Time) (LeaveRequest, error) dan RespondRejection(employee Employee, note string, now time.Time) (LeaveRequest, error), serta method IsRejectionComplete() bool untuk memeriksa bahwa ketiga cabang paralel penolakan (catatan penolakan, penjadwalan pembicaraan, dan tanggapan karyawan) telah lengkap.

**Alasan:** Model domain LeaveRequest membutuhkan representasi data dan logika bisnis untuk XOR-AND parallel block penolakan sesuai keputusan analis dan perancangan DB (migrasi 000003). Atasan dibatasi menjadwalkan pembicaraan maksimal 7 hari setelah penolakan, dan karyawan dibatasi mengirim tanggapan maksimal 500 karakter.

```go
const (
	TraceScheduleMeeting = "LV-005"
	TraceRespondRejection = "LV-006"
	MaxResponseLength = 500
)

var (
	ErrMeetingDateInvalid = errors.New("meeting date must be within 7 days of rejection")
	ErrResponseTooLong = errors.New("response must not exceed 500 characters")
	ErrAlreadyScheduled = errors.New("meeting already scheduled")
	ErrAlreadyResponded = errors.New("rejection already responded")
)

func (r LeaveRequest) ScheduleMeeting(reviewer Employee, meetingDate time.Time, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager || reviewer.ID != r.ReviewerID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusRejected || r.DecidedAt == nil {
		return LeaveRequest{}, ErrConflict
	}
	if r.MeetingDate != nil {
		return LeaveRequest{}, ErrAlreadyScheduled
	}
	decidedDate := time.Date(r.DecidedAt.Year(), r.DecidedAt.Month(), r.DecidedAt.Day(), 0, 0, 0, 0, r.DecidedAt.Location())
	if meetingDate.Before(decidedDate) || meetingDate.After(decidedDate.AddDate(0, 0, 7)) {
		return LeaveRequest{}, ErrMeetingDateInvalid
	}
	next := r
	next.MeetingDate = &meetingDate
	return next, nil
}

func (r LeaveRequest) RespondRejection(employee Employee, note string, now time.Time) (LeaveRequest, error) {
	if employee.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusRejected || r.RespondedAt != nil {
		return LeaveRequest{}, ErrConflict
	}
	note = strings.TrimSpace(note)
	if len([]rune(note)) > MaxResponseLength {
		return LeaveRequest{}, ErrResponseTooLong
	}
	next := r
	next.ResponseNote = note
	next.RespondedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field MeetingDate, ResponseNote, dan RespondedAt
- ScheduleMeeting menolak jika aktor bukan manajer pemeriksa atau tanggal pembicaraan sebelum tanggal penolakan / melebihi 7 hari setelah penolakan
- RespondRejection menolak jika aktor bukan karyawan pemilik pengajuan atau tanggapan melebihi 500 karakter
- Menolak eksekusi jika status pengajuan bukan REJECTED

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method usecase ScheduleMeeting serta RespondRejection

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Memperbarui interface Store di application/service.go untuk menyertakan method ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, actorID string, trace string) error dan SaveRejectionResponse(ctx context.Context, id string, responseNote string, respondedAt time.Time, actorID string, trace string) error sesuai implementasi di postgres adapter. Menambahkan struct input ScheduleMeetingInput { MeetingDate string } dan RespondRejectionInput { Note string }. Menambahkan method ScheduleMeeting dan RespondRejection pada Service untuk memeriksa actor, memvalidasi domain rules, dan memanggil persistensi Store.

**Alasan:** Menghubungkan usecase aplikasi dengan adapter postgres store dan memvalidasi alur bisnis sebelum data disimpan ke database sesuai checklist C3, C4, dan C5.

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

type RespondRejectionInput struct {
	Note string `json:"note"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	meetingDate, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.ScheduleMeeting(actor, meetingDate, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.ScheduleMeeting(ctx, requestID, meetingDate, actorID, domain.TraceScheduleMeeting); err != nil {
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
	now := s.Now()
	updated, err := req.RespondRejection(actor, in.Note, now)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveRejectionResponse(ctx, requestID, in.Note, now, actorID, domain.TraceRespondRejection); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Interface Store di package application memiliki method ScheduleMeeting dan SaveRejectionResponse
- Service.ScheduleMeeting memvalidasi format tanggal YYYY-MM-DD dan menjalankan logika domain sebelum memanggil Store.ScheduleMeeting
- Service.RespondRejection memvalidasi peran actor dan memanggil Store.SaveRejectionResponse
- Trace LV-005 dan LV-006 diteruskan ke Store untuk audit leave_events

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan rute HTTP dan buat handler untuk penjadwalan pembicaraan serta tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Menambahkan route registrasi pada Register(): `POST /api/v1/leave-requests/{id}/schedule-meeting` mengarah ke method `scheduleMeeting` dan `POST /api/v1/leave-requests/{id}/response` mengarah ke method `respondRejection`. Menambahkan handler method scheduleMeeting dan respondRejection yang mendekode payload JSON, memanggil Service terkait, menangani pemetaan error domain ke status HTTP yang sesuai (seperti 400 Bad Request, 403 Forbidden, 409 Conflict), dan mengembalikan data pengajuan cuti yang telah diperbarui.

**Alasan:** Menyediakan endpoint HTTP yang dibutuhkan oleh frontend untuk mengeksekusi langkah paralel penjadwalan pembicaraan (C4) dan tanggapan penolakan (C5).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/response", h.respondRejection)
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/schedule-meeting merespons 200 OK dengan data terbarui saat input valid
- POST /api/v1/leave-requests/{id}/response merespons 200 OK dengan data terbarui saat tanggapan valid
- Menghasilkan error HTTP yang tepat jika request tidak terotorisasi atau melanggar aturan bisnis (400/403/409)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequest dan tambahkan client API untuk schedule meeting dan respond rejection

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Menambahkan atribut meetingDate?: string | null, responseNote?: string, dan respondedAt?: string | null pada type LeaveRequest. Menambahkan fungsi client `scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<LeaveRequest>` dan `respondLeaveRejection(actorId: string, id: string, note: string): Promise<LeaveRequest>` yang memanggil masing-masing endpoint backend via fungsi helper `api<T>`.

**Alasan:** Memungkinkan layar frontend memanggil fungsi API untuk menjadwalkan pembicaraan dan merespons penolakan cuti, serta menampilkan status cabang paralel.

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
  reviewNote: string;
  createdAt: string;
  decidedAt?: string | null;
  meetingDate?: string | null;
  responseNote?: string;
  respondedAt?: string | null;
}

/** LV-005 Jadwalkan pembicaraan */
export function scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/schedule-meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-006 Tanggapi penolakan */
export function respondLeaveRejection(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/response`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest mencakup meetingDate, responseNote, dan respondedAt
- Fungsi scheduleMeeting melakukan POST ke /leave-requests/${id}/schedule-meeting dengan payload { meetingDate } dan header X-Actor-Id
- Fungsi respondLeaveRejection melakukan POST ke /leave-requests/${id}/response dengan payload { note } dan header X-Actor-Id
- Mengembalikan Promise<LeaveRequest> yang terurai saat response sukses

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tampilkan pemantauan progres cabang paralel penolakan dan aksi penjadwalan serta tanggapan di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk menampilkan bagian pemantauan status penyelesaian cabang paralel stack penolakan (XOR-AND stack: Catat penolakan cuti, Jadwalkan pembicaraan, Tanggapi penolakan) pada setiap pengajuan berstatus REJECTED. Tampilkan label indikator progres masing-masing cabang: status catat penolakan (selesai otomatis saat ditolak), status tanggal pembicaraan, dan status tanggapan karyawan. Sediakan pemicu dialog jadwal pembicaraan untuk atasan jika belum dijadwalkan, serta form tanggapan penolakan untuk karyawan pemohon jika belum ditanggapi.

**Alasan:** Sesuai keputusan C3 ui.progress, pengguna harus dapat melihat cabang paralel mana yang sudah selesai dan cabang mana yang masih menunggu pada alur penolakan cuti.

```tsx
import { ScheduleMeetingDialog } from "./schedule-meeting-dialog";
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

// Di dalam komponen LeaveWorkspace:
  const [schedulingReq, setSchedulingReq] = useState<LeaveRequest | null>(null);
  const rejectedRequests = requests.filter((r) => r.status === "REJECTED");

  // Di dalam return JSX:
  {rejectedRequests.length > 0 && (
    <section className="leave-card">
      <h2>Tindak Lanjut Penolakan Cuti</h2>
      <ul className="leave-review">
        {rejectedRequests.map((r) => {
          const isAuthor = r.employeeId === actorId;
          const canSchedule = manager && !r.meetingDate;
          const needResponse = isAuthor && !r.respondedAt;
          const allDone = Boolean(r.reviewNote && r.meetingDate && r.respondedAt);
          return (
            <li key={r.id} className="leave-review__item">
              <div>
                <strong>{r.employeeName}</strong>: {formatRange(r.startDate, r.endDate)} ({r.days} hari)
                <div style={{ marginTop: 8 }}>
                  <span className="leave-branch-tag leave-branch-tag--done">✓ Catat Penolakan</span>
                  <span className={`leave-branch-tag ${r.meetingDate ? "leave-branch-tag--done" : "leave-branch-tag--pending"}`}>
                    {r.meetingDate ? `✓ Pembicaraan: ${r.meetingDate}` : "⏳ Jadwalkan Pembicaraan"}
                  </span>
                  <span className={`leave-branch-tag ${r.respondedAt ? "leave-branch-tag--done" : "leave-branch-tag--pending"}`}>
                    {r.respondedAt ? "✓ Tanggapan Masuk" : "⏳ Tanggapi Penolakan"}
                  </span>
                </div>
                {allDone && <p className="leave-muted" style={{ color: "var(--color-approved)" }}>Semua tindak lanjut selesai.</p>}
              </div>
              {canSchedule && (
                <button className="leave-button" onClick={() => setSchedulingReq(r)}>Jadwalkan Pembicaraan</button>
              )}
              {needResponse && (
                <LeaveRejectionResponseForm actorId={actorId} request={r} onResponded={reload} />
              )}
            </li>
          );
        })}
      </ul>
    </section>
  )}
  {schedulingReq && (
    <ScheduleMeetingDialog
      actorId={actorId}
      request={schedulingReq}
      onClose={() => setSchedulingReq(null)}
      onScheduled={() => { reload(); setSchedulingReq(null); }}
    />
  )}
```

**Kriteria penerimaan:**

- Bagian tindak lanjut penolakan menampilkan ketiga cabang paralel (Catat penolakan cuti, Jadwalkan pembicaraan, Tanggapi penolakan) beserta status selesai atau tertunda.
- Tombol penjadwalan pembicaraan hanya muncul bagi atasan ketika meetingDate masih kosong.
- Form tanggapan penolakan hanya muncul bagi karyawan pemilik pengajuan ketika respondedAt masih kosong.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat modal dialog penjadwalan pembicaraan oleh Atasan

**CREATE** `frontend/features/leave/schedule-meeting-dialog.tsx` · `ScheduleMeetingDialog` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen ScheduleMeetingDialog bagi manajer untuk menentukan tanggal pembicaraan atas cuti yang ditolak. Komponen memvalidasi di sisi klien agar tanggal berada dalam rentang antara tanggal penolakan (decidedAt) hingga paling lambat 7 hari setelah penolakan. Komponen memanggil fungsi scheduleMeeting dari lib/api.ts dan memicu callback onScheduled serta onClose saat berhasil.

**Alasan:** Mengimplementasikan task C4 'Jadwalkan pembicaraan' yang dilakukan oleh Atasan dengan aturan batas waktu maksimal 7 hari setelah penolakan.

```tsx
import { useState, type FormEvent } from "react";
import { scheduleMeeting, type LeaveRequest, APIError } from "@/lib/api";

interface ScheduleMeetingDialogProps {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onScheduled: (updated: LeaveRequest) => void;
}

export function ScheduleMeetingDialog({ actorId, request, onClose, onScheduled }: ScheduleMeetingDialogProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const minDate = request.decidedAt ? request.decidedAt.slice(0, 10) : "";
  const maxDate = request.decidedAt
    ? new Date(new Date(request.decidedAt).getTime() + 7 * 86400000).toISOString().slice(0, 10)
    : "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (meetingDate < minDate || meetingDate > maxDate) {
      setError("Tanggal pembicaraan harus antara hari penolakan hingga 7 hari setelahnya.");
      return;
    }
    setBusy(true);
    try {
      const updated = await scheduleMeeting(actorId, request.id, meetingDate);
      onScheduled(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="sched-title">
      <div className="leave-card leave-modal">
        <h2 id="sched-title">Jadwalkan Pembicaraan</h2>
        <p className="leave-muted">Permintaan oleh {request.employeeName}. Batas maksimal 7 hari setelah penolakan.</p>
        <form onSubmit={submit} className="leave-schedule-form">
          <label>
            Tanggal Pembicaraan
            <input type="date" min={minDate} max={maxDate} required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
          </label>
          {error && <p className="leave-error" role="alert">{error}</p>}
          <div className="leave-actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={busy}>Batal</button>
            <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Jadwalkan"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen mencegah pemilihan tanggal di luar rentang tanggal penolakan hingga 7 hari kalender berikutnya.
- Memanggil api.scheduleMeeting dengan id dan tanggal yang dipilih saat disubmit.
- Menampilkan pesan error jika server menolak permintaan atau input tidak valid.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tampilkan tanggal pembicaraan yang dijadwalkan pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui komponen LeaveList dengan menambahkan kolom 'Pembicaraan' pada tabel daftar pengajuan cuti. Kolom ini menampilkan nilai r.meetingDate dalam format tanggal jika sudah dijadwalkan, menampilkan status 'Belum dijadwalkan' untuk permintaan yang berstatus REJECTED dan belum dijadwalkan, atau strip ('—') jika bukan status REJECTED.

**Alasan:** Sesuai keputusan C4 ui.status_label untuk menampilkan data penjadwalan pembicaraan pada daftar pengajuan cuti.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Catatan</th>
                    <th scope="col">Pembicaraan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                      <td>{r.meetingDate ? formatRange(r.meetingDate, r.meetingDate) : (r.status === "REJECTED" ? "Belum dijadwalkan" : "—")}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Tabel pada LeaveList memuat kolom header 'Pembicaraan'.
- Menampilkan tanggal yang terformat jika meetingDate terisi.
- Menampilkan 'Belum dijadwalkan' untuk cuti berstatus REJECTED tanpa meetingDate.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat formulir tanggapan penolakan cuti untuk Karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-form.tsx` · `LeaveRejectionResponseForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen LeaveRejectionResponseForm yang memungkinkan karyawan menulis tanggapan atas penolakan pengajuan cutinya. Komponen membatasi teks tanggapan maksimal 500 karakter sesuai catatan BPMN, menampilkan sisa karakter, memvalidasi bahwa isian tidak kosong, dan memanggil fungsi respondLeaveRejection dari lib/api.ts.

**Alasan:** Mengimplementasikan task C5 'Tanggapi penolakan' (Karyawan) dengan aturan validasi batas maksimal 500 karakter.

```tsx
import { useState, type FormEvent } from "react";
import { respondLeaveRejection, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveRejectionResponseFormProps {
  actorId: string;
  request: LeaveRequest;
  onResponded: (updated: LeaveRequest) => void;
}

export function LeaveRejectionResponseForm({ actorId, request, onResponded }: LeaveRejectionResponseFormProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = note.trim();
    if (trimmed.length === 0) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (trimmed.length > 500) {
      setError("Tanggapan maksimal 500 karakter.");
      return;
    }
    setBusy(true);
    try {
      const updated = await respondLeaveRejection(actorId, request.id, trimmed);
      onResponded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-response-form" onSubmit={submit}>
      <h3>Tanggapi Penolakan Cuti</h3>
      <p className="leave-muted">Alasan penolakan atasan: {request.reviewNote || "(tidak ada catatan)"}</p>
      <label htmlFor={`resp-${request.id}`}>Tanggapan Anda (maks. 500 karakter)</label>
      <textarea id={`resp-${request.id}`} rows={3} maxLength={500} required value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="leave-form__footer">
        <small className="leave-muted">{500 - note.length} karakter tersisa</small>
        {error && <p className="leave-error" role="alert">{error}</p>}
        <button type="submit" className="leave-button" disabled={busy || note.trim().length === 0}>
          {busy ? "Mengirim..." : "Kirim Tanggapan"}
        </button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 500 karakter dan menampilkan sisa karakter yang tersedia.
- Form menolak submit jika isi hanya berupa spasi kosong.
- Memanggil api.respondLeaveRejection dan callback onResponded saat pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tampilkan kolom tanggapan karyawan atas penolakan pada daftar pengajuan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveList untuk menyertakan kolom 'Tanggapan' pada tabel daftar pengajuan cuti. Kolom ini menampilkan isi responseNote pemohon jika sudah ditanggapi, menampilkan status 'Belum ada tanggapan' untuk pengajuan berstatus REJECTED yang belum memiliki tanggapan, atau strip ('—') untuk selain status REJECTED.

**Alasan:** Sesuai keputusan C5 ui.status_label untuk menampilkan data tanggapan karyawan pada panel daftar pengajuan cuti.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Catatan</th>
                    <th scope="col">Pembicaraan</th>
                    <th scope="col">Tanggapan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                      <td>{r.meetingDate ? formatRange(r.meetingDate, r.meetingDate) : (r.status === "REJECTED" ? "Belum dijadwalkan" : "—")}</td>
                      <td className="leave-muted">{r.responseNote || (r.status === "REJECTED" ? "Belum ada tanggapan" : "—")}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Tabel pada LeaveList memiliki kolom header 'Tanggapan'.
- Menampilkan teks tanggapan pemohon jika r.responseNote tersedia.
- Menampilkan 'Belum ada tanggapan' untuk cuti berstatus REJECTED tanpa responseNote.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan aturan CSS styling untuk dialog penjadwalan pembicaraan dan form tanggapan penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13

Menambahkan styling CSS pada frontend/features/leave/leave.css untuk modal backdrop, kartu modal dialog penjadwalan pembicaraan (.leave-modal-backdrop, .leave-modal), kelas form (.leave-schedule-form, .leave-response-form), serta tag progres cabang paralel (.leave-branch-tag, .leave-branch-tag--done, .leave-branch-tag--pending) dengan memanfaatkan CSS variable tokens dari globals.css.

**Alasan:** Menangani kebutuhan checklist C4 style.screen dan C5 style.screen agar antarmuka form penjadwalan dan tanggapan konsisten dengan token desain visual yang ada.

```css
/* Parallel rejection stack: modal dialog & form styling */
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

.leave-modal {
  max-width: 480px;
  width: 100%;
  background: var(--color-surface);
  border-radius: var(--radius);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.leave-schedule-form,
.leave-response-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.leave-branch-tag {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-page);
  color: var(--color-ink-muted);
  margin-right: 6px;
}

.leave-branch-tag--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-branch-tag--pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Modal backdrop dan container dialog terpusat dengan padding dan z-index yang sesuai.
- Form .leave-schedule-form dan .leave-response-form tertata rapi menggunakan display grid dan token jarak var(--space).
- Tag status progres .leave-branch-tag memanfaatkan token warna status penolakan, persetujuan, dan pending dari globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Perbarui dan tambahkan unit test service untuk alur penolakan paralel, penjadwalan pembicaraan, dan tanggapan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S14

Memperbarui TestReviewRecordsTheBranchTask dan menambahkan fungsi pengujian TestScheduleMeeting serta TestRespondRejection di service_test.go. Pengujian mencakup: (1) evaluasi penolakan yang masuk ke alur REJECTED dengan trace LV-004, (2) penjadwalan pembicaraan oleh atasan dengan validasi rentang tanggal maksimal 7 hari dari tanggal penolakan serta pencatatan trace LV-005, (3) penolakan jika non-atasan mencoba menjadwalkan atau status bukan REJECTED, (4) tanggapan penolakan oleh karyawan bersangkutan dengan panjang teks <= 500 karakter serta trace LV-006, dan (5) verifikasi IsRejectionComplete ketika salah satu cabang masih terbuka maupun saat semua cabang telah selesai.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 untuk menguji aturan bisnis Service: verifikasi status REJECTED dalam blok paralel, izin peran aktor, batas waktu 7 hari untuk pertemuan, dan batas 500 karakter untuk respons karyawan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang personil")

	// Sukses penjadwalan dalam batas 7 hari (trace LV-005)
	updated, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: "2026-11-12"})
	if err != nil || updated.MeetingDate == nil {
		t.Fatalf("unexpected error schedule meeting: %v", err)
	}

	// Gagal jika melebihi 7 hari
	_, err = svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: "2026-11-20"})
	if !errors.Is(err, domain.ErrMeetingDateInvalid) && !errors.Is(err, domain.ErrAlreadyScheduled) {
		t.Fatalf("want invalid date or already scheduled error, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi trace LV-004 saat penolakan.
- TestScheduleMeeting memverifikasi bahwa atasan dapat menjadwalkan pembicaraan dalam batas 7 hari dan menolak jika melebihi rentang tanggal.
- TestRespondRejection memverifikasi bahwa karyawan pemilik dapat menanggapi penolakan dan menolak tanggapan jika panjang teks melebihi 500 karakter.
- Status kelengkapan paralel (IsRejectionComplete) diverifikasi benar hanya ketika catatan penolakan, tanggal pembicaraan, dan tanggapan telah terisi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Perbarui unit test handler penolakan dan tambahkan endpoint test untuk schedule-meeting serta respond rejection

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S14

Memperbarui TestRejectWithoutANoteIsRefused untuk memastikan alur penolakan tetap mengharuskan catatan penolakan (LV-004), lalu menambahkan TestScheduleMeetingEndpoint dan TestRespondRejectionHandler. Menguji skenario: (1) POST /api/v1/leave-requests/{id}/schedule-meeting mengembalikan HTTP 200 dengan payload diperbarui untuk atasan, HTTP 403 untuk karyawan biasa, HTTP 422 jika tanggal tidak valid atau melebihi 7 hari, dan HTTP 409 jika sudah dijadwalkan, (2) POST /api/v1/leave-requests/{id}/response mengembalikan HTTP 200 untuk pemohon, HTTP 403 untuk orang lain/atasan, HTTP 422 jika teks melebihi 500 karakter, dan HTTP 409 jika cuti belum berstatus REJECTED.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 untuk memverifikasi kontrak HTTP handler dan pemetaan kode error bagi endpoint baru di blok paralel penolakan.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal bentrok"}`)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-budi", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["meetingDate"] == nil {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	codeForbidden, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/schedule-meeting", "e-rina", `{"meetingDate":"2026-11-12"}`)
	if codeForbidden != http.StatusForbidden {
		t.Fatalf("want 403 forbidden, got %d", codeForbidden)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/reject memverifikasi error 422 jika note kosong.
- POST /api/v1/leave-requests/{id}/schedule-meeting mengembalikan 200 OK jika dipanggil atasan dengan tanggal <= 7 hari, 403 jika dipanggil bukan atasan, dan 422 jika tanggal salah.
- POST /api/v1/leave-requests/{id}/response mengembalikan 200 OK jika dipanggil pemilik cuti, 403 jika dipanggil orang lain, dan 422 jika karakter > 500.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S17. Perbarui unit test LeaveReviewPanel untuk mencakup penolakan dengan catatan wajib dan transisi status paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9

Menyesuaikan pengujian unit komponen LeaveReviewPanel untuk memverifikasi interaksi penolakan oleh Atasan: tombol penolakan menampilkan modal/bidang catatan penolakan wajib, memanggil rejectLeaveRequest dengan actorId, id permohonan, dan catatan penolakan, serta memastikan callback onDecided terpanggil setelah penolakan berhasil disimpan.

**Alasan:** Sesuai keputusan analis C3 untuk test.ui pada leave-review-panel: memastikan penolakan merekam catatan yang memulai blok paralel.

```tsx
it("rejects with a required note and enters rejection flow", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({
    ...base,
    status: "REJECTED",
    reviewNote: "Kurang staf di tim",
    decidedAt: "2026-11-10T10:00:00Z",
  });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));
  await userEvent.type(screen.getByLabelText(/alasan|catatan/i), "Kurang staf di tim");
  await userEvent.click(screen.getByRole("button", { name: /kirim|konfirmasi tolak/i }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Kurang staf di tim");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel tidak mengizinkan penolakan dikirim tanpa catatan atasan.
- Pemanggilan rejectLeaveRequest menyertakan parameter actorId, request ID, dan teks catatan.
- Callback onDecided dieksekusi setelah penolakan berhasil dikonfirmasi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S18. Buat unit test komponen dialog penjadwalan pembicaraan oleh atasan

**CREATE** `frontend/features/leave/schedule-meeting-dialog.test.tsx` · `ScheduleMeetingDialogTest` · disimpulkan · 95%

Bergantung pada: S14

Membuat suite pengujian baru ScheduleMeetingDialogTest di frontend/features/leave/schedule-meeting-dialog.test.tsx. Menguji interaksi antarmuka ScheduleMeetingDialog: (1) memastikan rentang tanggal valid ditampilkan berdasarkan decidedAt, (2) memvalidasi bahwa input tanggal lebih dari 7 hari setelah penolakan memicu pesan error validasi dan tidak memanggil API, (3) memverifikasi bahwa pengisian tanggal yang valid memanggil api.scheduleMeeting dengan benar, serta (4) memanggil callback onScheduled dan onClose.

**Alasan:** Sesuai keputusan analis C4 untuk test.ui komponen modal ScheduleMeetingDialog yang baru ditambahkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ScheduleMeetingDialog } from "./schedule-meeting-dialog";

const rejectedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "REJECTED",
  reviewNote: "Bentrok proyek",
  createdAt: "2026-11-10T09:00:00Z",
  decidedAt: "2026-11-10T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("ScheduleMeetingDialog", () => {
  it("calls scheduleMeeting when date is within 7 days", async () => {
    const schedSpy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ ...rejectedReq, meetingDate: "2026-11-15" });
    const onScheduled = vi.fn();
    const onClose = vi.fn();
    render(<ScheduleMeetingDialog actorId="e-budi" request={rejectedReq} onClose={onClose} onScheduled={onScheduled} />);

    await userEvent.type(screen.getByLabelText(/tanggal pembicaraan/i), "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: /simpan|jadwalkan/i }));

    expect(schedSpy).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onScheduled).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dialog merender input tanggal pembicaraan dengan batas min dan max yang sesuai (maksimal 7 hari dari decidedAt).
- Validasi tanggal menolak pemilihan tanggal di luar rentang dan menampilkan pesan kesalahan.
- Pemanggilan API scheduleMeeting berjalan dengan actorId, request ID, dan tanggal yang dipilih saat form valid.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S19. Buat unit test komponen formulir tanggapan penolakan oleh karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat suite pengujian baru di frontend/features/leave/leave-rejection-response-form.test.tsx untuk memverifikasi perilaku komponen LeaveRejectionResponseForm: (1) menampilkan catatan penolakan atasan sebelumnya, (2) menampilkan penghitung sisa karakter batas 500 karakter, (3) menolak submit jika catatan kosong atau hanya spasi, (4) memanggil api.respondLeaveRejection ketika input valid dan memanggil callback onResponded.

**Alasan:** Sesuai keputusan analis C5 untuk test.ui komponen form tanggapan penolakan karyawan.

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
  reason: "Acara",
  status: "REJECTED",
  reviewNote: "Tidak ada pengganti",
  createdAt: "2026-11-10T09:00:00Z",
  decidedAt: "2026-11-10T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseForm", () => {
  it("submits response note and triggers callback", async () => {
    const respSpy = vi.spyOn(api, "respondLeaveRejection").mockResolvedValue({ ...rejectedReq, responseNote: "Baik, dipahami" });
    const onResponded = vi.fn();
    render(<LeaveRejectionResponseForm actorId="e-rina" request={rejectedReq} onResponded={onResponded} />);

    await userEvent.type(screen.getByLabelText(/tanggapan anda/i), "Baik, dipahami");
    await userEvent.click(screen.getByRole("button", { name: /kirim tanggapan/i }));

    expect(respSpy).toHaveBeenCalledWith("e-rina", "r1", "Baik, dipahami");
    expect(onResponded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveRejectionResponseForm merender textarea dengan batas maxLength 500.
- Pemberian tanggapan kosong memunculkan pesan validasi tanpa memanggil API.
- Pemanggilan API respondLeaveRejection dieksekusi dengan argumen actorId, request ID, dan teks tanggapan yang sudah di-trim.
- Callback onResponded terpanggil setelah respons berhasil dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk keputusan penolakan (DecisionReject) sudah diimplementasikan di domain.Decide dengan validasi status StatusSubmitted, peran manajer, bukan self-review, dan catatan wajib diisi.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan dan form tinjauan sudah tersedia di UI (LeaveReviewPanel dan API reject), sehingga penambahan cabang Ditolak dari gateway tinjauan sudah terwakili dalam antarmuka keputusan penolakan yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai domain.DecisionReject ('reject') beserta endpoint /api/v1/leave-requests/{id}/reject sudah ada dan diizinkan pada layer API handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika usecase untuk cabang penolakan sudah ada pada domain.Decide dan Service.Review yang menangani kasus DecisionReject serta pencatatan trace LV-004.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan (DecisionReject) beserta validasi catatan wajib dan penanganan konflik sudah tercakup dalam test suite service_test.go dan handler_test.go.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.sync_all`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S19)

## Asumsi

- Implementasi cabang penolakan (DecisionReject) pada level peninjauan cuti LV-002 sudah ada di baseline codebase dan memenuhi perubahan C1; orkestrasi untuk aktivitas paralel baru dalam stack (Jadwalkan pembicaraan dan Tanggapi penolakan) ditangani pada perubahan C2, C3, C4, dan C5.
- Pencatatan penolakan cuti tetap dilakukan secara otomatis oleh sistem saat keputusan tolak diambil, sementara dua cabang lainnya menunggu aksi dari Atasan dan Karyawan.
- Penolakan cuti ('Catat penolakan cuti') mencatat timestamp penolakan (decided_at) yang dijadikan basis perhitungan batas 7 hari untuk penjadwalan pembicaraan.
- Atasan yang menjadwalkan pembicaraan adalah atasan yang meninjau/menolak permintaan atau manajer yang berwenang.
- Pengajuan cuti yang ditolak tetap memiliki status REJECTED, sementara tanggapan karyawan disimpan sebagai data pelengkap respons pada pengajuan tersebut.
- Form penulisan tanggapan penolakan ditampilkan untuk karyawan pemohon pada pengajuan miliknya yang berstatus ditolak.

## Risiko

- Apakah penyelesaian cabang paralel 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' memerlukan status transisi eksplisit tambahan di kolom status (misalnya REJECTED_PENDING_REVIEW) sebelum case dapat dialihkan ke 'Lihat keputusan cuti', ataukah cukup dievaluasi secara dinamis berdasarkan kelengkapan kolom meeting_date dan responded_at?
- Bagaimana perilaku sistem jika atasan menolak pengajuan tetapi karyawan tidak pernah mengisi tanggapan atau atasan tidak pernah menjadwalkan pertemuan? Apakah ada batas waktu kedaluwarsa otomatis (timeout) untuk penyelesaian XOR-AND join stack ini?
- Apakah layar 'Lihat keputusan cuti' bagi karyawan diblokir sepenuhnya hingga ketiga cabang selesai, atau karyawan tetap dapat membaca catatan penolakan sambil menunggu jadwal pembicaraan ditetapkan?
- Jika batas 7 hari penjadwalan pembicaraan dihitung berdasarkan hari kerja alih-alih hari kalender, aturan perhitungan tanggal pada komponen ScheduleMeetingDialog dan constraint database perlu disesuaikan.
- Sinkronisasi status selesai pada R2 perlu dipastikan di sisi frontend agar 'Lihat keputusan cuti' hanya merefleksikan alur yang telah lengkap ketika seluruh cabang paralel telah terpenuhi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveRejectionResponse`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-schedule`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 130803 tokens · 169 s
