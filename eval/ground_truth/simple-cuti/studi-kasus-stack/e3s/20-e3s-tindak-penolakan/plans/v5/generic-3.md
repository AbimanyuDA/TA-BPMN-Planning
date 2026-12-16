# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:45 UTC

## Ringkasan

Rencana perubahan ini menambahkan fungsionalitas tindak lanjut atas penolakan cuti berupa penjadwalan pembicaraan oleh atasan dan tanggapan dari karyawan. Implementasi mencakup migrasi database, model domain dan validasi, service layer, endpoint API HTTP, serta komponen antarmuka pengguna dan pengujian unit.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah batas 'paling lambat 7 hari setelah penolakan' dihitung berdasarkan hari kerja atau hari kalender?
- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan diperbolehkan memilih tanggal hari yang sama saat penolakan dilakukan?
- **Perlu dikonfirmasi**: Apakah pengisian tanggapan penolakan cuti bersifat wajib sebelum proses beralih ke tahap berikutnya, atau opsional bagi karyawan?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (tenggat hari) bagi karyawan untuk mengirimkan tanggapan penolakan setelah cuti ditolak?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11 | S12, S13, S14 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S15, S16, S17 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom meeting_date, employee_response, dan responded_at pada tabel leave_requests

**CREATE** `backend/migrations/000003_rejection_followup.up.sql` · disimpulkan · 95%

Menambahkan kolom meeting_date (DATE) untuk jadwal pembicaraan oleh atasan, employee_response (TEXT) dengan validasi panjang maksimal 500 karakter untuk tanggapan penolakan oleh karyawan, dan responded_at (TIMESTAMPTZ) pada tabel leave_requests.

**Alasan:** Sesuai BPMN dan catatan diagram, atasan menjadwalkan pembicaraan maksimal 7 hari setelah penolakan (C3) dan karyawan dapat menulis tanggapan maksimal 500 karakter atas penolakan (C4).

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN employee_response TEXT DEFAULT NULL,
    ADD COLUMN responded_at TIMESTAMPTZ DEFAULT NULL,
    ADD CONSTRAINT chk_employee_response_len CHECK (employee_response IS NULL OR char_length(employee_response) <= 500);
```

**Kriteria penerimaan:**

- Migrasi 000003_rejection_followup.up.sql dapat dijalankan tanpa error pada postgres.
- Kolom meeting_date, employee_response, dan responded_at terbentuk pada tabel leave_requests.
- Constraint chk_employee_response_len menolak string employee_response yang melebihi 500 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom tindak lanjut penolakan cuti pada tabel leave_requests

**CREATE** `backend/migrations/000003_rejection_followup.down.sql` · disimpulkan · 95%

Menghapus constraint chk_employee_response_len dan kolom meeting_date, employee_response, responded_at dari tabel leave_requests.

**Alasan:** Menyediakan migrasi down yang simetris untuk migrasi 000003_rejection_followup.up.sql sesuai konvensi project.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_employee_response_len,
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS employee_response,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_rejection_followup.down.sql berhasil dijalankan dan mengembalikan skema leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemindaian kueri selectRequest dan tambahkan method SaveMeetingSchedule serta SaveEmployeeResponse

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Memperbarui kueri selectRequest dan helper scan untuk memetakan kolom baru (meeting_date, employee_response, responded_at). Menambahkan method SaveMeetingSchedule untuk menyimpan tanggal pertemuan (hanya pada status REJECTED) dan SaveEmployeeResponse untuk menyimpan tanggapan karyawan (hanya pada status REJECTED). Kedua operasi mencatat riwayat event ke leave_events dalam transaksi yang sama.

**Alasan:** Data jadwal pembicaraan (C3) dan tanggapan penolakan (C4) perlu dibaca dan disimpan kembali ke tabel leave_requests dan dicatat ke leave_events.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, id string, managerID string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2
WHERE id::text = $1 AND status = 'REJECTED'`, id, meetingDate)
		if err != nil {
			return fmt.Errorf("save meeting schedule: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, managerID, trace, "REJECTED", map[string]any{"meeting_date": meetingDate})
	})
}

func (s Store) SaveEmployeeResponse(ctx context.Context, id string, employeeID string, response string, respondedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_response = $2, responded_at = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'REJECTED'`, id, response, respondedAt, employeeID)
		if err != nil {
			return fmt.Errorf("save employee response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, "REJECTED", map[string]any{"employee_response": response})
	})
}
```

**Kriteria penerimaan:**

- Fungsi Request membaca field meeting_date, employee_response, dan responded_at dengan benar ke domain model.
- SaveMeetingSchedule berhasil memperbarui meeting_date jika status pengajuan cuti adalah REJECTED dan mengembalikan ErrConflict jika bukan REJECTED.
- SaveEmployeeResponse berhasil memperbarui employee_response dan responded_at milik karyawan terkait saat status REJECTED.
- Setiap pembaruan mencatat event baru pada tabel leave_events dalam transaksi database yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah domain model, validasi, dan fungsi penjadwalan pembicaraan serta tanggapan penolakan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan field MeetingDate, EmployeeResponse, dan RespondedAt pada struct LeaveRequest. Menambahkan konstanta batas dan pesan error baru: TraceScheduleMeeting, TraceRespondRejection, MaxResponseLength (500), ErrNotRejected, ErrMeetingTooLate, ErrResponseRequired, ErrResponseTooLong. Mengimplementasikan fungsi ScheduleMeeting untuk memvalidasi peran Atasan (RoleManager), status pengajuan harus REJECTED, dan tanggal pertemuan tidak boleh lewat dari 7 hari setelah tanggal penolakan (decided_at). Mengimplementasikan fungsi RespondRejection untuk memvalidasi bahwa hanya pemohon yang bersangkutan yang dapat merespons, status harus REJECTED, teks tanggapan tidak kosong dan panjang karakter tidak melebihi 500.

**Alasan:** Sesuai dengan perubahan C3 dan C4 serta BPMN, Atasan memiliki user task 'Jadwalkan pembicaraan' yang harus dilakukan maksimal 7 hari setelah penolakan, dan Karyawan memiliki task 'Tanggapi penolakan' maksimal 500 karakter pada permintaan yang ditolak.

```go
const (
	TraceScheduleMeeting = "LV-005"
	TraceRespondRejection = "LV-006"
	MaxResponseLength = 500
)

var (
	ErrNotRejected    = errors.New("request is not rejected")
	ErrMeetingTooLate = errors.New("meeting must be scheduled within 7 days of rejection")
	ErrResponseRequired = errors.New("response note is required")
	ErrResponseTooLong  = errors.New("response exceeds 500 characters")
)

func ScheduleMeeting(req LeaveRequest, reviewer Employee, meetingDate time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected || req.DecidedAt == nil {
		return LeaveRequest{}, ErrNotRejected
	}
	maxDate := req.DecidedAt.AddDate(0, 0, 7)
	if meetingDate.After(maxDate) {
		return LeaveRequest{}, ErrMeetingTooLate
	}
	next := req
	next.MeetingDate = &meetingDate
	return next, nil
}

func RespondRejection(req LeaveRequest, employee Employee, response string, now time.Time) (LeaveRequest, error) {
	if employee.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected {
		return LeaveRequest{}, ErrNotRejected
	}
	response = strings.TrimSpace(response)
	if response == "" {
		return LeaveRequest{}, ErrResponseRequired
	}
	if len([]rune(response)) > MaxResponseLength {
		return LeaveRequest{}, ErrResponseTooLong
	}
	next := req
	next.EmployeeResponse = &response
	next.RespondedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- ScheduleMeeting menolak jika reviewer bukan atasan (ErrForbidden)
- ScheduleMeeting menolak jika status cuti bukan REJECTED (ErrNotRejected)
- ScheduleMeeting menolak jika meetingDate melebihi 7 hari setelah DecidedAt (ErrMeetingTooLate)
- RespondRejection menolak jika aktor bukan pemilik pengajuan cuti (ErrForbidden)
- RespondRejection menolak jika status cuti bukan REJECTED (ErrNotRejected)
- RespondRejection menolak jika isi respons kosong (ErrResponseRequired) atau > 500 karakter (ErrResponseTooLong)

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method ScheduleMeeting serta RespondRejection pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan method SaveMeetingSchedule dan SaveEmployeeResponse pada interface Store aplikasi. Menambahkan struct input ScheduleMeetingInput dan RespondRejectionInput. Mengimplementasikan method Service.ScheduleMeeting untuk memvalidasi tanggal (YYYY-MM-DD), mengambil data actor dan request, menjalankan domain.ScheduleMeeting, lalu memanggil s.Store.SaveMeetingSchedule dengan TraceScheduleMeeting. Mengimplementasikan method Service.RespondRejection untuk memvalidasi actor dan request, mengeksekusi domain.RespondRejection, dan memanggil s.Store.SaveEmployeeResponse dengan TraceRespondRejection.

**Alasan:** Lapisan application service mengoordinasikan interaksi antara domain logic, parsing input, dan adapter penyimpanan database yang telah disiapkan di lapisan DB.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveMeetingSchedule(ctx context.Context, id string, managerID string, meetingDate time.Time, trace string) error
	SaveEmployeeResponse(ctx context.Context, id string, employeeID string, response string, respondedAt time.Time, trace string) error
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
	scheduled, err := domain.ScheduleMeeting(req, actor, mDate)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveMeetingSchedule(ctx, requestID, actor.ID, mDate, domain.TraceScheduleMeeting); err != nil {
		return domain.LeaveRequest{}, err
	}
	return scheduled, nil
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
	responded, err := domain.RespondRejection(req, actor, in.Response, now)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveEmployeeResponse(ctx, requestID, actor.ID, in.Response, now, domain.TraceRespondRejection); err != nil {
		return domain.LeaveRequest{}, err
	}
	return responded, nil
}
```

**Kriteria penerimaan:**

- ScheduleMeeting mem-parse input YYYY-MM-DD dan memanggil Store.SaveMeetingSchedule dengan trace LV-005
- ScheduleMeeting mengembalikan ErrBadDate jika format meetingDate tidak valid
- RespondRejection memanggil Store.SaveEmployeeResponse dengan trace LV-006
- Penyimpanan perubahan memicu conflict atau error jika status pengajuan bukan REJECTED

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan rute endpoint HTTP dan mapping penanganan error untuk penjadwalan pembicaraan serta tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Menambahkan routing pada mux: 'POST /api/v1/leave-requests/{id}/meeting' mengarah ke h.scheduleMeeting dan 'POST /api/v1/leave-requests/{id}/response' mengarah ke h.respondRejection. Mengimplementasikan method h.scheduleMeeting dan h.respondRejection yang membaca payload JSON, memanggil service terkait, dan merespons HTTP 200 OK beserta data yang diperbarui. Memperbarui fungsi helper fail() untuk memetakan domain.ErrMeetingTooLate menjadi 422 Unprocessable Entity (MEETING_TOO_LATE), domain.ErrNotRejected menjadi 409 Conflict (NOT_REJECTED), domain.ErrResponseRequired menjadi 422 Unprocessable Entity (RESPONSE_REQUIRED), dan domain.ErrResponseTooLong menjadi 422 Unprocessable Entity (RESPONSE_TOO_LONG).

**Alasan:** Sesuai checklist api.endpoint dan api.errors untuk aktivitas C3 dan C4 agar klien API dapat mengirimkan data penjadwalan dan respons penolakan dengan penanganan status HTTP yang tepat.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/meeting", h.scheduleMeeting)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/response", h.respondRejection)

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

// Inside fail switch:
// case errors.Is(err, domain.ErrMeetingTooLate):
//     writeError(w, http.StatusUnprocessableEntity, "MEETING_TOO_LATE", err.Error())
// case errors.Is(err, domain.ErrResponseTooLong):
//     writeError(w, http.StatusUnprocessableEntity, "RESPONSE_TOO_LONG", err.Error())
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/meeting menerima JSON { "meetingDate": "YYYY-MM-DD" } dan mengembalikan 200 dengan data leave request
- POST /api/v1/leave-requests/{id}/response menerima JSON { "response": "..." } dan mengembalikan 200 dengan data leave request
- Error panjang tanggapan > 500 karakter memetakan ke HTTP 422 dengan code RESPONSE_TOO_LONG
- Error tanggal pertemuan > 7 hari memetakan ke HTTP 422 dengan code MEETING_TOO_LATE

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan method API client untuk penjadwalan pembicaraan dan penyerahan tanggapan penolakan cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S4, S5

Menambahkan properti opsional meeting_date?: string, employee_response?: string, dan responded_at?: string pada interface LeaveRequest. Menambahkan interface ScheduleMeetingInput ({ meetingDate: string }) dan RespondRejectionInput ({ response: string }). Menambahkan fungsi scheduleMeeting(actorId: string, id: string, input: ScheduleMeetingInput): Promise<LeaveRequest> dan respondToRejection(actorId: string, id: string, input: RespondRejectionInput): Promise<LeaveRequest> yang menggunakan wrapper api() untuk memanggil endpoint backend.

**Alasan:** Sesuai checklist api.client pada C3 dan C4, komponen frontend memerlukan method client dan tipe TypeScript untuk berinteraksi dengan endpoint tindak lanjut penolakan.

```tsx
export interface ScheduleMeetingInput {
  meetingDate: string;
}

export interface RespondRejectionInput {
  response: string;
}

/** C3: Jadwalkan pembicaraan oleh atasan */
export function scheduleMeeting(
  actorId: string,
  id: string,
  input: ScheduleMeetingInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** C4: Tanggapi penolakan oleh karyawan */
export function respondToRejection(
  actorId: string,
  id: string,
  input: RespondRejectionInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/response`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi scheduleMeeting melakukan POST ke /leave-requests/${id}/meeting dengan header X-Actor-Id
- Fungsi respondToRejection melakukan POST ke /leave-requests/${id}/response dengan header X-Actor-Id
- Tipe data LeaveRequest menyertakan field baru meeting_date, employee_response, dan responded_at

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat modal dialog bagi Atasan untuk menjadwalkan pembicaraan

**CREATE** `frontend/features/leave/leave-schedule-meeting-modal.tsx` · `LeaveScheduleMeetingModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen dialog LeaveScheduleMeetingModal bagi Atasan untuk menjadwalkan pembicaraan atas cuti yang ditolak. Komponen menyediakan input bertipe date dengan validasi tanggal maksimal 7 hari setelah penolakan jika tanggal penolakan (decidedAt) diketahui, tombol aksi 'Batal' dan 'Simpan Jadwal', serta memanggil fungsi scheduleMeeting dari @/lib/api. Menampilkan pesan error jika pemanggilan API gagal dan memanggil callback onScheduled serta onClose saat berhasil.

**Alasan:** Sesuai tugas baru BPMN 'Jadwalkan pembicaraan' (C3) dan checklist ui.screen, Atasan memerlukan form untuk menentukan jadwal pembicaraan maksimal 7 hari setelah penolakan.

```tsx
import { useState, type FormEvent } from "react";
import { scheduleMeeting, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveScheduleMeetingModalProps {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onScheduled: (updated: LeaveRequest) => void;
}

export function LeaveScheduleMeetingModal({ actorId, request, onClose, onScheduled }: LeaveScheduleMeetingModalProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await scheduleMeeting(actorId, request.id, { meetingDate });
      onScheduled(res);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-schedule-title">
      <div className="leave-modal">
        <h3 id="modal-schedule-title">Jadwalkan Pembicaraan</h3>
        <p className="leave-muted">Paling lambat 7 hari setelah penolakan cuti.</p>
        <form className="leave-schedule-form" onSubmit={handleSubmit}>
          <label htmlFor="meeting-date-input">Tanggal Pembicaraan</label>
          <input id="meeting-date-input" type="date" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-form-actions">
            <button type="button" onClick={onClose} disabled={submitting}>Batal</button>
            <button type="submit" disabled={submitting}>Simpan Jadwal</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog menampilkan judul 'Jadwalkan Pembicaraan' dan input tanggal.
- Menekan tombol 'Simpan Jadwal' memanggil scheduleMeeting(actorId, request.id, { meetingDate }).
- Menampilkan error bila API mengembalikan kegagalan.
- Menutup modal dan memanggil callback saat berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Perbarui LeaveList untuk menampilkan rincian jadwal pembicaraan, tanggapan penolakan, dan tombol aksi tindak lanjut

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui komponen LeaveList untuk menampilkan status rincian pada pengajuan berstatus REJECTED: menampilkan tanggal pembicaraan (meetingDate/meeting_date) dan tanggapan karyawan (employeeResponse/employee_response) bila sudah ada. Menambahkan tombol aksi 'Jadwalkan Pembicaraan' bagi atasan (jika permohonan berstatus REJECTED dan belum dijadwalkan) serta tombol aksi 'Tanggapi Penolakan' bagi karyawan pemilik permohonan (jika berstatus REJECTED dan belum ditanggapi). Membuka modal dialog LeaveScheduleMeetingModal atau LeaveResponseForm sesuai aksi yang dipilih.

**Alasan:** Sesuai checklist ui.status_label untuk C3 dan ui.screen untuk C4, informasi jadwal pembicaraan serta tanggapan penolakan harus terlihat di daftar permohonan dan menyediakan trigger aksi tindak lanjut bagi masing-masing aktor.

```tsx
import { useState } from "react";
import { formatRange, STATUS_LABEL } from "./status";
import type { LeaveRequest } from "@/lib/api";
import { LeaveScheduleMeetingModal } from "./leave-schedule-meeting-modal";
import { LeaveResponseForm } from "./leave-response-form";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  isManager?: boolean;
  onRequestUpdated?: (req: LeaveRequest) => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, isManager, onRequestUpdated }: LeaveListProps) {
  const [scheduleTarget, setScheduleTarget] = useState<LeaveRequest | null>(null);
  const [responseTarget, setResponseTarget] = useState<LeaveRequest | null>(null);

  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {/* ... render table rows ... */}
      {/* Di dalam cell tindakan/catatan permohonan REJECTED */}
      {scheduleTarget && actorId && (
        <LeaveScheduleMeetingModal
          actorId={actorId}
          request={scheduleTarget}
          onClose={() => setScheduleTarget(null)}
          onScheduled={(u) => { onRequestUpdated?.(u); setScheduleTarget(null); }}
        />
      )}
      {responseTarget && actorId && (
        <LeaveResponseForm
          actorId={actorId}
          request={responseTarget}
          onClose={() => setResponseTarget(null)}
          onResponded={(u) => { onRequestUpdated?.(u); setResponseTarget(null); }}
        />
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Kolom atau detail baris REJECTED menampilkan tanggal pembicaraan jika sudah ada.
- Kolom atau detail baris REJECTED menampilkan teks tanggapan penolakan jika sudah ada.
- Tombol 'Jadwalkan' muncul untuk atasan jika belum ada jadwal pembicaraan.
- Tombol 'Tanggapi' muncul untuk karyawan pemilik jika belum ada tanggapan penolakan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat form modal tanggapan penolakan cuti bagi Karyawan

**CREATE** `frontend/features/leave/leave-response-form.tsx` · `LeaveResponseForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form dialog LeaveResponseForm bagi Karyawan untuk menanggapi alasan penolakan cuti. Menyediakan textarea dengan maxLength 500, counter karakter berformat `${charLength}/500`, validasi bahwa tanggapan tidak boleh kosong, dan memanggil fungsi respondToRejection dari @/lib/api. Menampilkan pesan error jika terjadi kegagalan dan memanggil onResponded serta onClose saat berhasil.

**Alasan:** Sesuai tugas baru BPMN 'Tanggapi penolakan' (C4) dan checklist ui.screen, Karyawan memerlukan antarmuka untuk menuliskan tanggapan penolakan dengan batas maksimal 500 karakter.

```tsx
import { useState, type FormEvent } from "react";
import { respondToRejection, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveResponseFormProps {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onResponded: (updated: LeaveRequest) => void;
}

export function LeaveResponseForm({ actorId, request, onClose, onResponded }: LeaveResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!response.trim()) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await respondToRejection(actorId, request.id, { response: response.trim() });
      onResponded(res);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-resp-title">
      <div className="leave-modal">
        <h3 id="modal-resp-title">Tanggapi Penolakan</h3>
        <p className="leave-muted">Alasan penolakan atasan: {request.reviewNote || "—"}</p>
        <form className="leave-response-form" onSubmit={handleSubmit}>
          <textarea rows={4} maxLength={500} required value={response} onChange={(e) => setResponse(e.target.value)} placeholder="Tulis tanggapan Anda (maks 500 karakter)..." />
          <div className="leave-counter">{response.length}/500</div>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-form-actions">
            <button type="button" onClick={onClose} disabled={submitting}>Batal</button>
            <button type="submit" disabled={submitting}>Kirim Tanggapan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 500 karakter dan counter karakter terbarui saat mengetik.
- Menolak submit jika teks hanya spasi kosong dengan pesan validasi.
- Memanggil respondToRejection(actorId, request.id, { response }) saat disubmit.
- Memanggil onResponded dan menutup form setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan gaya CSS untuk modal tindak lanjut penolakan, form jadwal pembicaraan, form tanggapan, dan counter karakter

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Menambahkan style CSS pada leave.css untuk kelas modal dialog tindak lanjut penolakan (.leave-modal-backdrop, .leave-modal), layout form jadwal pembicaraan (.leave-schedule-form), form tanggapan (.leave-response-form), counter karakter (.leave-counter), dan aksi form (.leave-form-actions) dengan menggunakan design tokens dari globals.css (seperti var(--color-surface), var(--radius), var(--color-ink-muted)).

**Alasan:** Sesuai checklist style.screen untuk C3 dan C4, kedua layar form dialog memerlukan styling terstandar yang selaras dengan theme dan token aplikasi.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(29, 42, 36, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-modal {
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  max-width: 480px;
  width: 100%;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
}

.leave-response-form,
.leave-schedule-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}

.leave-counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-form-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 8px;
}
```

**Kriteria penerimaan:**

- Modal backdrop menutupi viewport dengan lapisan semi-transparan.
- Kontainer modal menggunakan var(--color-surface) dan var(--radius).
- Elemen .leave-counter menampilkan ukuran teks kecil dan rata kanan.
- Elemen .leave-form-actions menyusun tombol secara berdampingan di sisi kanan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test service untuk penjadwalan pembicaraan oleh atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan fungsi TestScheduleMeeting di backend/internal/leave/application/service_test.go. Uji skenario sukses penjadwalan pembicaraan oleh manajer (e-budi) dalam batas 7 hari dari penolakan dan memastikan event tersimpan dengan trace domain.TraceScheduleMeeting (LV-005). Uji pula skenario kegagalan: format tanggal salah (ErrBadDate), karyawan bukan manajer yang mencoba menjadwalkan (ErrForbidden), status pengajuan belum REJECTED (ErrNotRejected), dan tanggal pertemuan lebih dari 7 hari setelah penolakan (ErrMeetingTooLate). Perbarui leavetest.Store jika diperlukan agar mendukung SaveMeetingSchedule.

**Alasan:** Sesuai keputusan analis dan aturan C3 (BPMN 'Jadwalkan pembicaraan'), penjadwalan hanya boleh dilakukan oleh Atasan maksimal 7 hari setelah penolakan dengan event log tercatat.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang orang")

	// Sukses dalam batas 7 hari
	decidedDate := time.Now().Format(time.DateOnly)
	got, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: decidedDate})
	if err != nil || got.MeetingDate == nil {
		t.Fatalf("unexpected schedule meeting error: %v", err)
	}

	// Gagal: lebih dari 7 hari
	lateDate := time.Now().AddDate(0, 0, 8).Format(time.DateOnly)
	_, err = svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: lateDate})
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeeting berhasil memverifikasi bahwa Atasan dapat menjadwalkan pembicaraan jika permohonan berstatus REJECTED dan tanggal <= 7 hari.
- Mengembalikan ErrMeetingTooLate jika tanggal yang dipilih lewat dari 7 hari sejak penolakan.
- Mengembalikan ErrForbidden jika aktor bukan manajer.
- Event tercatat dengan trace LV-005 pada log store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S13. Tambah HTTP handler test untuk endpoint penjadwalan pembicaraan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan TestScheduleMeetingEndpoint di backend/internal/leave/adapter/http/handler_test.go. Memverifikasi pemanggilan POST ke /api/v1/leave-requests/{id}/meeting. Menguji respons 200 OK saat berhasil dijadwalkan oleh atasan, 403 FORBIDDEN saat dipanggil oleh karyawan non-atasan atau tanpa header aktor, 422 MEETING_TOO_LATE jika tanggal lewat dari 7 hari, 409 NOT_REJECTED jika permohonan belum berstatus REJECTED, dan 422 INVALID_DATES jika format tanggal tidak valid.

**Alasan:** Memastikan kontrak API HTTP POST /meeting memenuhi status HTTP yang dipetakan oleh fail() pada handler.go.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Tidak bisa"}`)

	today := time.Now().Format(time.DateOnly)
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", fmt.Sprintf(`{"meetingDate":"%s"}`, today))
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Bukan atasan
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-rina", fmt.Sprintf(`{"meetingDate":"%s"}`, today))
	if code != http.StatusForbidden || res["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Memverifikasi respons HTTP 200 OK dan body data permohonan saat jadwal pembicaraan berhasil disimpan.
- Memverifikasi respons HTTP 403 FORBIDDEN jika bukan Atasan.
- Memverifikasi respons HTTP 422 MEETING_TOO_LATE jika tanggal melebihi 7 hari.
- Memverifikasi respons HTTP 409 NOT_REJECTED jika status bukan REJECTED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Buat pengujian komponen UI LeaveScheduleMeetingModal

**CREATE** `frontend/features/leave/leave-schedule-meeting-modal.test.tsx` · `LeaveScheduleMeetingModalTest` · disimpulkan · 95%

Bergantung pada: S11

Membuat file pengujian frontend/features/leave/leave-schedule-meeting-modal.test.tsx menggunakan Vitest dan React Testing Library. Menguji perenderan modal dialog penjadwalan pembicaraan oleh atasan, interaksi pengisian tanggal pembicaraan, pemanggilan scheduleMeeting dari @/lib/api dengan argumen yang benar, penutupan modal saat tombol Batal diklik, serta penanganan pesan error jika pemanggilan API gagal.

**Alasan:** Sesuai keputusan analis untuk checklist test.ui pada C3, memastikan komponen UI penjadwalan berinteraksi secara benar dengan pengguna dan API client.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveScheduleMeetingModal } from "./leave-schedule-meeting-modal";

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
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveScheduleMeetingModal", () => {
  it("submits meeting date and calls onScheduled", async () => {
    const scheduleSpy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ ...rejectedReq, meetingDate: "2026-11-15" });
    const onScheduled = vi.fn();
    const onClose = vi.fn();

    render(<LeaveScheduleMeetingModal actorId="e-budi" request={rejectedReq} onClose={onClose} onScheduled={onScheduled} />);

    const input = screen.getByLabelText("Tanggal Pembicaraan");
    await userEvent.type(input, "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Jadwal" }));

    expect(scheduleSpy).toHaveBeenCalledWith("e-budi", "r1", { meetingDate: "2026-11-15" });
    expect(onScheduled).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Modal menampilkan judul 'Jadwalkan Pembicaraan' dan input tanggal.
- Mengirim payload { meetingDate: string } ke fungsi scheduleMeeting dengan actorId yang benar saat disubmit.
- Menampilkan pesan error ketika API mengembalikan APIError.
- Memanggil onClose ketika tombol Batal diklik.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Tambah unit test service untuk tanggapan penolakan cuti oleh karyawan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan fungsi TestRespondRejection di backend/internal/leave/application/service_test.go. Uji skenario sukses tanggapan karyawan atas cuti yang ditolak dan verifikasi pencatatan event dengan trace domain.TraceRespondRejection (LV-006). Uji skenario error: karyawan lain yang merespons (ErrForbidden), pengajuan belum berstatus REJECTED (ErrNotRejected), tanggapan kosong/hanya spasi (ErrResponseRequired), dan panjang tanggapan melebihi 500 karakter (ErrResponseTooLong).

**Alasan:** Sesuai keputusan analis dan aturan C4 (BPMN 'Tanggapi penolakan'), karyawan pemohon dapat menanggapi penolakan dengan catatan maksimal 500 karakter.

```go
func TestRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan penolakan")

	// Sukses
	resp, err := svc.RespondRejection(context.Background(), "e-rina", created.ID, RespondRejectionInput{Response: "Baik, terima kasih penjelasannya."})
	if err != nil || resp.EmployeeResponse == nil {
		t.Fatalf("unexpected respond error: %v", err)
	}

	// Gagal: bukan karyawan pemilik
	_, err = svc.RespondRejection(context.Background(), "e-dimas", created.ID, RespondRejectionInput{Response: "Tanggapan lain"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal: kosong
	_, err = svc.RespondRejection(context.Background(), "e-rina", created.ID, RespondRejectionInput{Response: "   "})
	if !errors.Is(err, domain.ErrResponseRequired) {
		t.Fatalf("want ErrResponseRequired, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestRespondRejection berhasil memastikan tanggapan valid tersimpan beserta timestamp respondedAt dan event LV-006.
- Mengembalikan domain.ErrForbidden jika actor ID bukan ID pemohon cuti.
- Mengembalikan domain.ErrResponseRequired jika respons kosong.
- Mengembalikan domain.ErrResponseTooLong jika panjang respons melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Tambah HTTP handler test untuk endpoint tanggapan penolakan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan TestRespondRejectionEndpoint di backend/internal/leave/adapter/http/handler_test.go. Memverifikasi pemanggilan POST ke /api/v1/leave-requests/{id}/response. Menguji respons 200 OK saat tanggapan penolakan berhasil dikirim oleh pemohon cuti, 403 FORBIDDEN saat dipanggil oleh akun lain atau tanpa header aktor, 422 RESPONSE_REQUIRED jika tanggapan kosong, 422 RESPONSE_TOO_LONG jika tanggapan melebihi 500 karakter, dan 409 NOT_REJECTED jika status permohonan bukan REJECTED.

**Alasan:** Memastikan integrasi HTTP endpoint POST /response berjalan dengan benar sesuai mapping error code di handler.go.

```go
func TestRespondRejectionEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang kuota"}`)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":"Baik, dipahami."}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Respons kosong
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":""}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "RESPONSE_REQUIRED" {
		t.Fatalf("want 422 RESPONSE_REQUIRED, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Memverifikasi respons HTTP 200 OK dan body data permohonan dengan tanggapan terisi.
- Memverifikasi respons HTTP 422 dengan code RESPONSE_REQUIRED untuk tanggapan kosong.
- Memverifikasi respons HTTP 422 dengan code RESPONSE_TOO_LONG untuk tanggapan > 500 karakter.
- Memverifikasi respons HTTP 403 FORBIDDEN jika diakses bukan oleh pemohon cuti terkait.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S17. Buat pengujian komponen UI LeaveResponseForm

**CREATE** `frontend/features/leave/leave-response-form.test.tsx` · `LeaveResponseFormTest` · disimpulkan · 95%

Bergantung pada: S11

Membuat file pengujian frontend/features/leave/leave-response-form.test.tsx menggunakan Vitest dan React Testing Library. Menguji perenderan form tanggapan penolakan untuk karyawan, pembaruan indikator counter karakter (0/500), pemanggilan respondToRejection dari @/lib/api saat submit, validasi bahwa tanggapan kosong tidak memanggil API dan menampilkan pesan validasi, serta penanganan error API.

**Alasan:** Sesuai keputusan analis untuk checklist test.ui pada C4, memastikan UI tanggapan penolakan memvalidasi panjang karakter dan menangani interaksi pengguna dengan benar.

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
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveResponseForm", () => {
  it("updates character count and submits valid response", async () => {
    const respondSpy = vi.spyOn(api, "respondToRejection").mockResolvedValue({ ...rejectedReq, employeeResponse: "Siap terima kasih" });
    const onResponded = vi.fn();
    const onClose = vi.fn();

    render(<LeaveResponseForm actorId="e-rina" request={rejectedReq} onClose={onClose} onResponded={onResponded} />);

    expect(screen.getByText("0/500")).toBeInTheDocument();
    const textarea = screen.getByPlaceholderText(/Tulis tanggapan Anda/i);
    await userEvent.type(textarea, "Siap terima kasih");

    expect(screen.getByText("18/500")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(respondSpy).toHaveBeenCalledWith("e-rina", "r1", { response: "Siap terima kasih" });
    expect(onResponded).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan alasan penolakan atasan jika tersedia.
- Indikator penghitung karakter bertambah saat pengguna mengetik di textarea.
- Pemanggilan API dicegah dan menampilkan pesan 'Tanggapan wajib diisi.' jika textarea hanya berisi spasi.
- Memanggil respondToRejection dengan argumen aktor dan teks tanggapan yang telah di-trim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Logika guard dan validasi peninjauan cuti untuk keputusan penolakan sudah ada di domain.Decide dan skema basis data, sehingga tidak ada guard baru yang perlu dibuat.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan permintaan cuti pada komponen tinjauan sudah mengimplementasikan tombol/opsi dan alur untuk penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan untuk penolakan beserta endpoint HTTP reject (/reject) sudah tersedia dan diimplementasikan pada handler backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika usecase untuk cabang penolakan sudah diimplementasikan di domain.Decide dan application.Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan cuti sudah tercakup di tingkat HTTP handler test dan application service test.)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S17)

## Asumsi

- Perubahan cabang 'Ditolak' yang menuju split paralel ke aktivitas lanjutan ('Catat penolakan cuti', 'Jadwalkan pembicaraan', dan 'Tanggapi penolakan') ditangani oleh perubahan terkait C2, C3, dan C4, sementara cabang penolakan pada keputusan 'Tinjau permintaan cuti' itu sendiri sudah didukung secara penuh di kode dasar.
- Jadwal pembicaraan dihitung maksimal 7 hari kalender dari waktu penolakan (decided_at).
- Hanya Atasan yang memutuskan/menolak permintaan cuti tersebut (reviewer_id) yang berwenang menjadwalkan pembicaraan.
- Tanggapan penolakan hanya dapat dilakukan sekali untuk setiap pengajuan cuti yang ditolak.
- Tanggapan penolakan disimpan sebagai kolom opsional (misal: rejection_response dan responded_at) pada tabel leave_requests yang sudah berstatus REJECTED.

## Risiko

- Apakah tanggal pembicaraan (meeting_date) dibatasi pada hari kerja atau kalender umum dalam rentang maksimal 7 hari kalender setelah penolakan?
- Apakah status pengajuan cuti tetap berstatus 'REJECTED' saat menunggu 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan', atau memerlukan status intermediate khusus?
- Apakah tanggal pembicaraan (meeting_date) boleh dijadwalkan pada hari sebelum penolakan atau harus selalu pada/setelah tanggal penolakan (decided_at)? Saat ini validasi hanya membatasi paling lambat 7 hari setelah penolakan.
- Apakah Atasan atau Karyawan diizinkan mengubah/memperbarui jadwal pembicaraan atau tanggapan penolakan yang telah dikirim sebelumnya jika permintaan masih dalam status REJECTED?
- Apakah penjadwalan pembicaraan atau tanggapan penolakan dapat diubah kembali (diedit) setelah pertama kali dikirimkan, atau hanya boleh dikirim satu kali?
- Apakah tanggal pembicaraan yang dipilih atasan harus berupa hari kerja atau bebas memilih hari apapun selama dalam rentang 7 hari?
- Apakah batas 7 hari penjadwalan pembicaraan dihitung berdasarkan hari kalender (calendar days) atau hari kerja (working days)? Implementasi saat ini mengasumsikan 7 hari kalender dari penolakan (decided_at).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestScheduleMeetingEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondRejectionEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 111965 tokens · 164 s
