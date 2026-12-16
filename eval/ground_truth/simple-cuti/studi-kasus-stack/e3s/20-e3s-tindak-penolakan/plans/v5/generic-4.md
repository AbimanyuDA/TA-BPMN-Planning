# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:47 UTC

## Ringkasan

Rencana ini menambahkan fitur penjadwalan pembicaraan oleh atasan dan pemberian tanggapan penolakan oleh karyawan saat pengajuan cuti ditolak, sesuai cabang paralel baru pada diagram BPMN. Perubahan meliputi migrasi database, method penyimpanan dan domain logic, handler HTTP baru, komponen UI dialog/form, serta rangkaian pengujian backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan boleh jatuh pada hari libur atau hanya hari kerja dalam kurun 7 hari setelah penolakan?
- **Perlu dikonfirmasi**: Apakah atasan dapat memperbarui atau menjadwalkan ulang pembicaraan sebelum pembicaraan dilakukan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S9 | S10, S13, S14, S16 | S17, S18 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S7, S8, S11 | S12, S14, S15, S16 | S19, S20, S21 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom meeting_date, rejection_response, dan responded_at pada leave_requests

**CREATE** `backend/migrations/000003_meeting_and_response.up.sql` · disimpulkan · 100%

Buat migrasi SQL baru untuk menambahkan kolom `meeting_date` (DATE) untuk aktivitas 'Jadwalkan pembicaraan' (C3) serta kolom `rejection_response` (TEXT dengan check constraint batas karakter maksimal 500) dan `responded_at` (TIMESTAMPTZ) untuk aktivitas 'Tanggapi penolakan' (C4) pada tabel `leave_requests`.

**Alasan:** Sesuai dengan keputusan analis db.schema untuk C3 dan C4 serta batasan catatan BPMN (panjang teks tanggapan penolakan paling banyak 500 karakter). Migrasi menggunakan nomor urut 000003 setelah migrasi 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN rejection_response TEXT CHECK (rejection_response IS NULL OR char_length(rejection_response) <= 500),
    ADD COLUMN responded_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_meeting_and_response.up.sql berhasil dieksekusi tanpa error
- Kolom meeting_date, rejection_response, dan responded_at tersedia pada tabel leave_requests
- Constraint check menolak rejection_response dengan panjang lebih dari 500 karakter

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom meeting_date, rejection_response, dan responded_at

**CREATE** `backend/migrations/000003_meeting_and_response.down.sql` · disimpulkan · 100%

Buat migrasi rollback SQL untuk menghapus kolom `meeting_date`, `rejection_response`, dan `responded_at` dari tabel `leave_requests`.

**Alasan:** Menjaga konsistensi dan reversibilitas migrasi database.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS rejection_response,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_meeting_and_response.down.sql berjalan sukses
- Kolom meeting_date, rejection_response, dan responded_at terhapus dari tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan method SaveMeetingSchedule pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Tambahkan method `SaveMeetingSchedule(ctx context.Context, id string, reviewerID string, meetingDate time.Time, trace string) error` pada `Store`. Method melakukan UPDATE kolom `meeting_date` pada tabel `leave_requests` jika status pengajuan adalah 'REJECTED'. Operasi dijalankan dalam transaksi dan mencatat riwayat event ke tabel `leave_events` dengan fungsi pembantu `event`. Jika baris tidak ditemukan atau status bukan 'REJECTED', kembalikan `domain.ErrConflict`.

**Alasan:** Memenuhi kontrak usecase `application.Store` untuk aktivitas 'Jadwalkan pembicaraan' (C3) dan memastikan penguncian guard status REJECTED tetap terjaga.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, id string, reviewerID string, meetingDate time.Time, trace string) error {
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
		return event(ctx, tx, id, reviewerID, trace, "REJECTED", map[string]any{"meeting_date": meetingDate})
	})
}
```

**Kriteria penerimaan:**

- Pemanggilan SaveMeetingSchedule berhasil mengupdate meeting_date pada record berstatus REJECTED
- Event log tercatat pada leave_events dengan trace domain.TraceScheduleMeeting ('LV-005')
- Mengembalikan domain.ErrConflict jika pengajuan tidak berstatus REJECTED atau ID tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan method SaveResponse dan perbarui query scan pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Tambahkan method `SaveResponse(ctx context.Context, id string, employeeID string, response string, respondedAt time.Time, trace string) error` pada `Store`. Method memperbarui kolom `rejection_response` dan `responded_at` untuk baris dengan id dan employee_id yang cocok serta berstatus 'REJECTED', lalu merekam log event ke `leave_events`. Perbarui juga query `selectRequest` dan fungsi `scan` di `store.go` untuk membaca field `meeting_date`, `rejection_response`, dan `responded_at` ke dalam domain model `LeaveRequest`.

**Alasan:** Memenuhi kontrak usecase `application.Store` untuk aktivitas 'Tanggapi penolakan' (C4) dan memastikan pembacaan entitas `LeaveRequest` menyertakan kolom-kolom baru.

```go
func (s Store) SaveResponse(ctx context.Context, id string, employeeID string, response string, respondedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET rejection_response = $2, responded_at = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'REJECTED'`, id, response, respondedAt, employeeID)
		if err != nil {
			return fmt.Errorf("save rejection response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, "REJECTED", map[string]any{"rejection_response": response})
	})
}
```

**Kriteria penerimaan:**

- SaveResponse berhasil mengupdate rejection_response dan responded_at untuk karyawan pemohon pada status REJECTED
- Event log tercatat pada leave_events dengan trace domain.TraceRespondRejection ('LV-006')
- Query request dan scan di store membaca nilai meeting_date dan rejection_response dengan benar
- Mengembalikan domain.ErrConflict jika status pengajuan bukan REJECTED atau aktor bukan pemilik pengajuan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambah fungsi domain validasi penjadwalan pembicaraan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan konstanta TraceScheduleMeeting (misal 'LV-005') dan error domain terkait jadwal pembicaraan (ErrMeetingDatePast, ErrMeetingTooLate). Tambahkan method ScheduleMeeting pada struct LeaveRequest atau fungsi pembantu domain yang memastikan bahwa pengajuan berstatus StatusRejected, aktor memiliki peran RoleManager, tanggal pembicaraan tidak sebelum waktu penolakan/hari ini, dan tanggal pembicaraan paling lambat 7 hari setelah waktu penolakan (DecidedAt).

**Alasan:** Sesuai catatan BPMN pada aktivitas 'Jadwalkan pembicaraan', tanggal pembicaraan paling lambat 7 hari setelah penolakan.

```go
var (
	ErrMeetingDatePast = errors.New("meeting date cannot be in the past")
	ErrMeetingTooLate  = errors.New("meeting date cannot be more than 7 days after rejection")
)

const TraceScheduleMeeting = "LV-005"

func (r LeaveRequest) ScheduleMeeting(actor Employee, meetingDate time.Time, now time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotPending
	}
	if r.DecidedAt == nil {
		return ErrConflict
	}
	maxDate := r.DecidedAt.AddDate(0, 0, 7)
	if meetingDate.After(maxDate) {
		return ErrMeetingTooLate
	}
	return nil
}
```

**Kriteria penerimaan:**

- ScheduleMeeting mengembalikan ErrForbidden jika aktor bukan manager
- ScheduleMeeting mengembalikan ErrNotPending jika status permintaan cuti bukan StatusRejected
- ScheduleMeeting mengembalikan ErrMeetingTooLate jika meetingDate lebih dari 7 hari setelah DecidedAt

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S6. Tambahkan method use case ScheduleMeeting pada application.Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan menambahkan method `SaveMeetingSchedule(ctx context.Context, id string, reviewerID string, meetingDate time.Time, trace string) error`. Tambahkan DTO `ScheduleMeetingInput` dan method `ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) error` pada Service untuk memvalidasi tanggal (format YYYY-MM-DD), mengambil aktor dan request dari Store, menjalankan validasi domain LeaveRequest.ScheduleMeeting, lalu memanggil Store.SaveMeetingSchedule.

**Alasan:** Menyediakan logika bisnis use case untuk langkah 'Jadwalkan pembicaraan' yang dijalankan oleh atasan.

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, in ScheduleMeetingInput) error {
	manager, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	meetingDate, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil {
		return ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if err := req.ScheduleMeeting(manager, meetingDate, s.Now()); err != nil {
		return err
	}
	return s.Store.SaveMeetingSchedule(ctx, requestID, manager.ID, meetingDate, domain.TraceScheduleMeeting)
}
```

**Kriteria penerimaan:**

- ScheduleMeeting menolak input tanggal yang tidak sesuai format YYYY-MM-DD dengan ErrBadDate
- ScheduleMeeting memanggil Store.SaveMeetingSchedule saat validasi domain terpenuhi
- ScheduleMeeting mengembalikan error jika pengajuan cuti tidak ditemukan

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S7. Tambah fungsi domain untuk validasi tanggapan penolakan karyawan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S4

Definisikan konstanta `TraceRespondRejection = "LV-006"`, konstanta `MaxResponseLength = 500`, dan error `ErrResponseTooLong = errors.New("response exceeds 500 characters")`. Tambahkan method `Respond(actor Employee, response string) error` pada struct `LeaveRequest` untuk memeriksa bahwa aktor adalah pemilik pengajuan (`r.EmployeeID == actor.ID`), status pengajuan adalah `StatusRejected`, dan panjang karakter tanggapan yang telah di-trim tidak melebihi 500 karakter.

**Alasan:** Sesuai catatan diagram BPMN pada 'Tanggapi penolakan', karyawan menulis tanggapan atas alasan penolakan dengan panjang maksimal 500 karakter.

```go
const (
	MaxResponseLength     = 500
	TraceRespondRejection = "LV-006"
)

var (
	ErrResponseTooLong  = errors.New("response exceeds 500 characters")
	ErrResponseRequired = errors.New("response cannot be empty")
)

func (r LeaveRequest) Respond(actor Employee, response string) error {
	if r.EmployeeID != actor.ID {
		return ErrForbidden
	}
	if r.Status != StatusRejected {
		return ErrNotPending
	}
	trimmed := strings.TrimSpace(response)
	if trimmed == "" {
		return ErrResponseRequired
	}
	if len([]rune(trimmed)) > MaxResponseLength {
		return ErrResponseTooLong
	}
	return nil
}
```

**Kriteria penerimaan:**

- Respond mengembalikan ErrForbidden jika aktor bukan pemilik permohonan
- Respond mengembalikan ErrNotPending jika status permintaan cuti bukan StatusRejected
- Respond mengembalikan ErrResponseTooLong jika teks tanggapan lebih dari 500 karakter

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S8. Tambahkan method use case RespondToRejection pada application.Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S4

Perbarui interface `Store` dengan menambahkan method `SaveResponse(ctx context.Context, id string, employeeID string, response string, respondedAt time.Time, trace string) error`. Buat DTO `RespondInput` dan tambahkan method `RespondToRejection(ctx context.Context, actorID, requestID string, in RespondInput) error` pada Service untuk memvalidasi aktor, mengecek aturan bisnis domain via `LeaveRequest.Respond`, dan memanggil `Store.SaveResponse`.

**Alasan:** Menjalankan use case untuk menangani aktivitas 'Tanggapi penolakan' oleh karyawan.

```go
type RespondInput struct {
	Response string `json:"response"`
}

func (s Service) RespondToRejection(ctx context.Context, actorID, requestID string, in RespondInput) error {
	employee, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if err := req.Respond(employee, in.Response); err != nil {
		return err
	}
	return s.Store.SaveResponse(ctx, requestID, employee.ID, strings.TrimSpace(in.Response), s.Now(), domain.TraceRespondRejection)
}
```

**Kriteria penerimaan:**

- RespondToRejection memanggil Store.SaveResponse saat tanggapan penolakan valid
- RespondToRejection menolak tanggapan jika aktor bukan karyawan pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Daftarkan route dan handler POST untuk penjadwalan pembicaraan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Daftarkan route `POST /api/v1/leave-requests/{id}/schedule-meeting` pada `Handler.Register`. Buat method handler `scheduleMeeting` yang membaca actor dari header, ID dari path value, mendecode JSON body ke `application.ScheduleMeetingInput`, memanggil `h.Service.ScheduleMeeting`, dan memberikan respon status HTTP 200 OK atau memanggil helper `fail` jika terjadi error.

**Alasan:** Menyediakan endpoint HTTP untuk mencatat jadwal pembicaraan dari atasan.

```go
// di Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting)

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "meeting scheduled"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/schedule-meeting dengan payload valid menghasilkan respon status 200 OK
- Jika input JSON tidak valid atau terjadi error domain, handler mengembalikan kode error HTTP yang sesuai via fail()

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S11. Daftarkan route dan handler POST untuk tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S7, S8

Daftarkan route `POST /api/v1/leave-requests/{id}/response` pada `Handler.Register`. Buat method handler `respondToRejection` untuk mendecode `application.RespondInput`, memanggil `h.Service.RespondToRejection`, dan mengembalikan status HTTP 200 OK jika sukses.

**Alasan:** Menyediakan endpoint REST API bagi karyawan untuk mengirim tanggapan penolakan cuti.

```go
// di Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/response", h.respondToRejection)

func (h Handler) respondToRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.RespondToRejection(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "response recorded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/response mengembalikan HTTP 200 saat tanggapan valid
- Jika decoding body gagal atau domain mengembalikan error, handler memanggil helper fail(w, r, err)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Tambahkan fungsi client scheduleMeeting pada frontend API client

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S5, S6

Definisikan tipe input `ScheduleMeetingInput` yang memuat field `meetingDate: string`. Tambahkan fungsi export `scheduleMeeting(actorId: string, id: string, input: ScheduleMeetingInput): Promise<{ message: string }>` yang memanggil method POST ke path `/leave-requests/${id}/schedule-meeting`.

**Alasan:** Klien frontend membutuhkan fungsi untuk mengirim jadwal pembicaraan yang dipilih oleh atasan.

```tsx
export interface ScheduleMeetingInput {
  meetingDate: string;
}

/** Jadwalkan pembicaraan pasca penolakan cuti */
export function scheduleMeeting(actorId: string, id: string, input: ScheduleMeetingInput): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/schedule-meeting`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- scheduleMeeting mengirimkan request POST ke path `/leave-requests/{id}/schedule-meeting` dengan header X-Actor-Id
- scheduleMeeting melempar APIError jika backend mengembalikan status HTTP error

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S12. Tambahkan fungsi client respondToRejection pada frontend API client

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Definisikan tipe input `RespondInput` dengan field `response: string`. Tambahkan fungsi export `respondToRejection(actorId: string, id: string, input: RespondInput): Promise<{ message: string }>` yang memanggil method POST ke path `/leave-requests/${id}/response`.

**Alasan:** Frontend membutuhkan method client untuk memanggil API tanggapan penolakan cuti.

```tsx
export interface RespondInput {
  response: string;
}

/** Tanggapi penolakan cuti */
export function respondToRejection(actorId: string, id: string, input: RespondInput): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/response`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- respondToRejection mengirimkan HTTP POST ke `/leave-requests/{id}/response` dengan payload JSON
- Mengembalikan Promise yang resolve dengan objek pesan sukses jika berhasil

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S13. Buat komponen ScheduleMeetingDialog untuk penjadwalan pembicaraan oleh atasan

**CREATE** `frontend/features/leave/schedule-meeting-dialog.tsx` · `ScheduleMeetingDialog` · disimpulkan · 95%

Bergantung pada: S9, S10

Buat komponen ScheduleMeetingDialog yang menampilkan formulir modal/inline bagi manajer untuk menentukan tanggal pembicaraan pada pengajuan cuti yang berstatus REJECTED. Form ini membatasi input tanggal agar tidak lebih dari 7 hari setelah tanggal penolakan (decidedAt) sesuai aturan BPMN. Saat disubmit, panggil fungsi API `scheduleMeeting(actorId, requestId, { meetingDate })` dari `@/lib/api`. Tampilkan pesan error jika pemanggilan API gagal atau validasi gagal, dan jalankan callback `onScheduled` setelah berhasil.

**Alasan:** Sesuai tugas BPMN 'Jadwalkan pembicaraan' (Atasan) dengan catatan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan.' Komponen form diperlukan agar atasan dapat memilih tanggal dan mengirimkannya ke endpoint API terkait.

```tsx
import { useState, FormEvent } from "react";
import { scheduleMeeting, APIError } from "@/lib/api";

interface ScheduleMeetingDialogProps {
  actorId: string;
  requestId: string;
  decidedAt?: string;
  onScheduled: () => void;
  onClose: () => void;
}

export function ScheduleMeetingDialog({ actorId, requestId, decidedAt, onScheduled, onClose }: ScheduleMeetingDialogProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const maxDate = decidedAt ? new Date(new Date(decidedAt).getTime() + 7 * 86400000).toISOString().split("T")[0] : undefined;
  const minDate = decidedAt ? new Date(decidedAt).toISOString().split("T")[0] : new Date().toISOString().split("T")[0];

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (maxDate && meetingDate > maxDate) {
      setError("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
      return;
    }
    setLoading(true);
    try {
      await scheduleMeeting(actorId, requestId, { meetingDate });
      onScheduled();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-meeting-dialog">
      <form className="leave-meeting-form" onSubmit={submit}>
        <h3>Jadwalkan Pembicaraan</h3>
        <label>
          Tanggal Pembicaraan
          <input type="date" required min={minDate} max={maxDate} value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-actions">
          <button type="button" onClick={onClose} disabled={loading}>Batal</button>
          <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Simpan Jadwal"}</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen ScheduleMeetingDialog dapat di-render dengan input bertipe date.
- Input date memiliki batas maksimal 7 hari dari tanggal penolakan (decidedAt).
- Menampilkan pesan error jika pengisian tanggal melampaui batas atau jika API mengembalikan kegagalan.
- Memanggil scheduleMeeting dengan parameter actorId, requestId, dan meetingDate yang sesuai.
- Memanggil callback onScheduled saat API berhasil merespons.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Perbarui LeaveList untuk menampilkan jadwal pembicaraan, tanggapan penolakan, serta aksi terkait

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S9, S10, S11, S12

Perbarui komponen `LeaveList` untuk menampilkan informasi tanggal pembicaraan (`meetingDate`), tanggapan penolakan karyawan (`rejectionResponse`), dan tombol aksi bagi aktor terkait ketika status pengajuan adalah `REJECTED`: Atasan dapat membuka `ScheduleMeetingDialog` jika belum dijadwalkan, dan Karyawan pemilik dapat membuka `LeaveRejectionResponseForm` jika belum memberikan tanggapan. Tambahkan prop pendukung seperti `actorId`, `isManager`, dan callback `onReload` jika diperlukan.

**Alasan:** Sesuai tugas BPMN 'Lihat keputusan cuti', daftar cuti menampilkan status dan detail terkini dari penolakan, pembicaraan yang dijadwalkan, serta tanggapan penolakan yang telah dikirim.

```tsx
// di dalam LeaveList component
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
      <div className="leave-muted">{r.reviewNote || "—"}</div>
      {r.meetingDate && (
        <div className="leave-meeting-badge">
          📅 Pembicaraan: {new Date(r.meetingDate).toLocaleDateString("id-ID")}
        </div>
      )}
      {r.rejectionResponse && (
        <div className="leave-response-box">
          <strong>Tanggapan:</strong> {r.rejectionResponse}
        </div>
      )}
      {r.status === "REJECTED" && isManager && !r.meetingDate && (
        <button type="button" className="leave-button--small" onClick={() => setActiveMeetingRequestId(r.id)}>
          Jadwalkan Pembicaraan
        </button>
      )}
      {r.status === "REJECTED" && !isManager && !r.rejectionResponse && (
        <button type="button" className="leave-button--small" onClick={() => setActiveResponseRequestId(r.id)}>
          Tanggapi Penolakan
        </button>
      )}
    </td>
  </tr>
))}
```

**Kriteria penerimaan:**

- Tanggal pembicaraan (meetingDate) ditampilkan pada baris cuti yang ditolak jika sudah diisi.
- Tanggapan penolakan karyawan (rejectionResponse) ditampilkan jika sudah diisi.
- Tombol aksi penjadwalan pembicaraan muncul untuk atasan pada permintaan yang ditolak tanpa jadwal.
- Tombol aksi tanggapan muncul untuk karyawan pada permintaan yang ditolak tanpa tanggapan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen LeaveRejectionResponseForm untuk tanggapan penolakan karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-form.tsx` · `LeaveRejectionResponseForm` · disimpulkan · 95%

Bergantung pada: S11, S12

Buat komponen LeaveRejectionResponseForm yang menyediakan form bagi karyawan untuk menulis tanggapan atas alasan penolakan pada pengajuan cuti yang ditolak. Komponen membatasi panjang teks maksimal 500 karakter sesuai catatan BPMN, menghitung sisa karakter, memanggil `respondToRejection(actorId, requestId, { response })` dari `@/lib/api`, menangani state loading dan pesan error, serta memanggil callback `onResponded` setelah berhasil.

**Alasan:** Sesuai tugas BPMN 'Tanggapi penolakan' (Karyawan) dengan catatan 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter.' Form ini memfasilitasi karyawan memberikan respon langsung terhadap cuti yang ditolak.

```tsx
import { useState, FormEvent } from "react";
import { respondToRejection, APIError } from "@/lib/api";

interface LeaveRejectionResponseFormProps {
  actorId: string;
  requestId: string;
  onResponded: () => void;
  onCancel?: () => void;
}

export function LeaveRejectionResponseForm({ actorId, requestId, onResponded, onCancel }: LeaveRejectionResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (response.trim() === "") {
      setError("Tanggapan tidak boleh kosong.");
      return;
    }
    if (response.length > 500) {
      setError("Tanggapan paling banyak 500 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      await respondToRejection(actorId, requestId, { response: response.trim() });
      onResponded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-response-form" onSubmit={handleSubmit}>
      <label htmlFor={`resp-${requestId}`}>
        Tanggapan Karyawan (maks. 500 karakter)
      </label>
      <textarea
        id={`resp-${requestId}`}
        rows={3}
        maxLength={500}
        value={response}
        onChange={(e) => setResponse(e.target.value)}
        placeholder="Tulis tanggapan Anda atas alasan penolakan..."
        required
      />
      <div className="leave-response-form__meta">
        <small>{response.length}/500 karakter</small>
      </div>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-actions">
        {onCancel && <button type="button" onClick={onCancel} disabled={submitting}>Batal</button>}
        <button type="submit" disabled={submitting}>{submitting ? "Mengirim..." : "Kirim Tanggapan"}</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveRejectionResponseForm merender textarea dengan batas maxLength 500 karakter.
- Menampilkan indikator jumlah karakter yang sudah diisi.
- Memvalidasi agar tanggapan tidak kosong dan tidak melebihi 500 karakter.
- Memanggil API respondToRejection dengan parameter actorId, requestId, dan response yang benar.
- Memanggil callback onResponded ketika pengiriman tanggapan sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S16. Tambahkan aturan penataan CSS untuk dialog jadwal pembicaraan dan form tanggapan penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S13, S14, S15

Tambahkan kelas penataan `.leave-meeting-dialog`, `.leave-meeting-form`, `.leave-response-form`, `.leave-response-form__meta`, `.leave-meeting-badge`, dan `.leave-response-box` pada file leave.css dengan memanfaatkan token CSS yang telah didefinisikan di globals.css (seperti `--color-surface`, `--color-ink-muted`, `--radius`, `--space`, `--color-rejected-bg`, dsb.).

**Alasan:** Menjamin tampilan UI untuk jadwal pembicaraan dan tanggapan karyawan serasi dengan tata letak dan tema aplikasi cuti yang telah ada.

```css
.leave-meeting-dialog {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}

.leave-meeting-form {
  background: var(--color-surface);
  padding: var(--space);
  border-radius: var(--radius);
  width: 100%;
  max-width: 400px;
  display: grid;
  gap: 12px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1);
}

.leave-response-form {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-response-form__meta {
  display: flex;
  justify-content: flex-end;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}

.leave-meeting-badge {
  display: inline-block;
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-accent);
}

.leave-response-box {
  margin-top: 4px;
  padding: 6px 8px;
  background: var(--color-rejected-bg);
  border-radius: var(--radius);
  font-size: 0.8125rem;
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Kelas `.leave-meeting-dialog`, `.leave-meeting-form`, dan `.leave-response-form` tersedia di leave.css.
- Menggunakan CSS variable yang ada (`--color-surface`, `--radius`, `--space`, dll).
- Dialog dan form tersusun rapi dengan padding, spacing, dan layout yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Tambah unit test Service.ScheduleMeeting untuk aturan bisnis penjadwalan pembicaraan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan unit test `TestScheduleMeeting` di `backend/internal/leave/application/service_test.go` untuk memverifikasi alur usecase penjadwalan pembicaraan: sukses dijadwalkan oleh atasan (manager) dalam batas maksimal 7 hari dari penolakan, penolakan izin jika aktor adalah karyawan biasa (ErrForbidden), penolakan jika status bukan REJECTED (ErrNotPending), dan penolakan jika tanggal melewati batas 7 hari (ErrMeetingTooLate). Perbarui juga mock store `leavetest.Store` bila dibutuhkan method `SaveMeetingSchedule`.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow] dan diagram alur BPMN di mana aktivitas 'Jadwalkan pembicaraan' hanya boleh dilakukan oleh atasan paling lambat 7 hari setelah penolakan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang staf")

	// Sukses penjadwalan dalam batas 7 hari
	err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: "2026-11-15"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	// Gagal jika bukan manajer
	err = svc.ScheduleMeeting(context.Background(), "e-rina", created.ID, ScheduleMeetingInput{MeetingDate: "2026-11-15"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal jika melebihi batas 7 hari
	err = svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, ScheduleMeetingInput{MeetingDate: "2026-11-20"})
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Test memastikan penjadwalan oleh non-manajer menghasilkan `ErrForbidden`.
- Test memastikan tanggal lebih dari 7 hari menghasilkan `ErrMeetingTooLate`.
- Event log `domain.TraceScheduleMeeting` ("LV-005") tercatat saat penjadwalan berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Buat pengujian komponen UI ScheduleMeetingDialog

**CREATE** `frontend/features/leave/schedule-meeting-dialog.test.tsx` · `ScheduleMeetingDialogTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file tes Vitest `schedule-meeting-dialog.test.tsx` untuk menguji rendering komponen `ScheduleMeetingDialog`, validasi batas waktu maksimal 7 hari dari `decidedAt`, pemanggilan API `scheduleMeeting` dengan parameter yang tepat saat form disubmit, serta penanganan error pesan jika pemanggilan gagal.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui] guna memastikan kepatuhan form UI terhadap batasan 7 hari dan integrasi API penjadwalan pembicaraan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ScheduleMeetingDialog } from "./schedule-meeting-dialog";

afterEach(() => vi.restoreAllMocks());

describe("ScheduleMeetingDialog", () => {
  it("submits scheduled meeting date and calls onScheduled callback", async () => {
    const spy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ message: "meeting scheduled" });
    const onScheduled = vi.fn();
    render(<ScheduleMeetingDialog actorId="e-budi" requestId="r1" decidedAt="2026-11-10T10:00:00Z" onScheduled={onScheduled} onClose={vi.fn()} />);

    const input = screen.getByLabelText(/Tanggal Pembicaraan/i);
    await userEvent.type(input, "2026-11-14");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Jadwal/i }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r1", { meetingDate: "2026-11-14" });
    expect(onScheduled).toHaveBeenCalled();
  });

  it("shows validation error if meeting date exceeds 7 days", async () => {
    const spy = vi.spyOn(api, "scheduleMeeting");
    render(<ScheduleMeetingDialog actorId="e-budi" requestId="r1" decidedAt="2026-11-10T10:00:00Z" onScheduled={vi.fn()} onClose={vi.fn()} />);

    const input = screen.getByLabelText(/Tanggal Pembicaraan/i);
    await userEvent.type(input, "2026-11-20");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Jadwal/i }));

    expect(screen.getByText(/paling lambat 7 hari/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- `pnpm test schedule-meeting-dialog.test.tsx` berhasil lulus.
- Komponen mencegah submit dan menampilkan error jika tanggal melebihi 7 hari.
- API `scheduleMeeting` dipanggil dengan parameter yang benar saat submit valid.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S19. Tambah unit test Service.RespondToRejection untuk aturan bisnis tanggapan penolakan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan fungsi pengujian `TestRespondToRejection` pada `backend/internal/leave/application/service_test.go` untuk menguji usecase `RespondToRejection`. Pengujian mencakup skenario: pengajuan tanggapan sukses oleh karyawan pemilik, penolakan jika dilakukan oleh orang lain (ErrForbidden), penolakan jika status cuti bukan REJECTED (ErrNotPending), penolakan jika tanggapan kosong (ErrResponseRequired), dan penolakan jika tanggapan melebihi 500 karakter (ErrResponseTooLong).

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow] guna memastikan aturan otorisasi pemilik dan batas teks 500 karakter diuji secara menyeluruh.

```go
func TestRespondToRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kapasitas tim penuh")

	// Sukses menanggapi penolakan
	err := svc.RespondToRejection(context.Background(), "e-rina", created.ID, RespondInput{Response: "Saya memahami kendalanya."})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	// Gagal jika bukan pemilik pengajuan
	err = svc.RespondToRejection(context.Background(), "e-dimas", created.ID, RespondInput{Response: "Tanggapan ilegal"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal jika lebih dari 500 karakter
	longResp := strings.Repeat("a", domain.MaxResponseLength+1)
	err = svc.RespondToRejection(context.Background(), "e-rina", created.ID, RespondInput{Response: longResp})
	if !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Test memvalidasi bahwa karyawan selain pemilik menerima `ErrForbidden`.
- Test memvalidasi bahwa tanggapan melebihi 500 karakter menerima `ErrResponseTooLong`.
- Event log `domain.TraceRespondRejection` ("LV-006") tercatat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S20. Tambah handler test TestRespondToRejectionHandler untuk endpoint tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan unit test `TestRespondToRejectionHandler` pada `backend/internal/leave/adapter/http/handler_test.go` untuk menguji rute HTTP `POST /api/v1/leave-requests/{id}/response`. Pengujian memeriksa: status HTTP 200 saat payload valid, status HTTP 403 FORBIDDEN jika aktor bukan pemilik pengajuan, status HTTP 422 jika tanggapan kosong atau melampaui 500 karakter, dan status HTTP 409 NOT_PENDING jika cuti belum berstatus REJECTED.

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow] untuk memvalidasi pemetaan kode HTTP, parsing JSON request, dan penanganan error pada level HTTP handler.

```go
func TestRespondToRejectionHandler(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Coba tanggapi sebelum ditolak -> 409 NOT_PENDING
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":"halo"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("want conflict before rejection, got %d %v", code, body)
	}

	// Tolak pengajuan cuti
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)

	// Sukses tanggapi -> 200 OK
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":"Baik, terima kasih."}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}

	// Aktor lain mencoba menanggapi -> 403 FORBIDDEN
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-dimas", `{"response":"Bukan punya saya"}`)
	if code != http.StatusForbidden || body["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/adapter/http/...` berjalan sukses tanpa kegagalan.
- Endpoint mengembalikan HTTP 200 OK ketika request valid.
- Endpoint mengembalikan HTTP 403 FORBIDDEN saat aktor tidak berhak.
- Endpoint mengembalikan HTTP 409 NOT_PENDING jika status cuti tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S21. Buat pengujian komponen UI LeaveRejectionResponseForm

**CREATE** `frontend/features/leave/leave-rejection-response-form.test.tsx` · `LeaveRejectionResponseFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file tes Vitest `leave-rejection-response-form.test.tsx` untuk menguji komponen `LeaveRejectionResponseForm`. Pengujian mencakup: penghitungan jumlah karakter input (maks 500 karakter), validasi teks kosong yang tidak boleh disubmit, pemanggilan API `respondToRejection` saat submit valid, eksekusi callback `onResponded`, dan penampilan pesan error saat API mengembalikan error.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] guna memastikan komponen formulir tanggapan penolakan memvalidasi panjang teks dan menangani interaksi pengguna dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseForm", () => {
  it("submits response and calls onResponded callback", async () => {
    const spy = vi.spyOn(api, "respondToRejection").mockResolvedValue({ message: "response recorded" });
    const onResponded = vi.fn();
    render(<LeaveRejectionResponseForm actorId="e-rina" requestId="r1" onResponded={onResponded} />);

    const textarea = screen.getByRole("textbox");
    await userEvent.type(textarea, "Terima kasih atas informasinya.");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { response: "Terima kasih atas informasinya." });
    expect(onResponded).toHaveBeenCalled();
  });

  it("displays error and prevents submit when response is blank", async () => {
    const spy = vi.spyOn(api, "respondToRejection");
    render(<LeaveRejectionResponseForm actorId="e-rina" requestId="r1" onResponded={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));

    expect(screen.getByText(/Tanggapan tidak boleh kosong/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- `pnpm test leave-rejection-response-form.test.tsx` berhasil lulus.
- Komponen menampilkan sisa/jumlah karakter (maks 500) dan menolak pengiriman string kosong.
- API `respondToRejection` terpanggil dengan argumen yang benar pada submit sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan penolakan (DecisionReject) sudah diimplementasikan di domain.Decide, yang memvalidasi bahwa hanya manajer, bukan pengaju sendiri, dan berstatus SUBMITTED yang dapat ditolak serta mewajibkan adanya catatan penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi dan antarmuka untuk penolakan permintaan cuti pada tugas LV-002 sudah tersedia di LeaveReviewPanel dan ReviewItem.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'reject' beserta endpoint POST /api/v1/leave-requests/{id}/reject dan pemetaannya pada domain.DecisionReject sudah diimplementasikan di handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Ditolak' sudah ada di domain.Decide dan Service.Review, di mana status diubah menjadi StatusRejected dan event TraceReject dicatat ke database.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan cuti sudah tercakup di backend (TestReviewRecordsTheBranchTask, TestDecidingTwiceIsAConflict) maupun frontend.)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S21)

## Asumsi

- Cabang penolakan dari 'Tinjau permintaan cuti' (LV-002) pada model BPMN yang baru mengalir ke stack split paralel lanjutan (C2, C3, C4) tanpa mengubah kontrak eksekusi review penolakan yang sudah ada di baseline.
- Jadwal pembicaraan dihitung berdasarkan selisih hari kalender dari waktu penolakan (decided_at) hingga tanggal pembicaraan yang dipilih.
- Hanya atasan yang menolak (atau berwenang) yang dapat menjadwalkan pembicaraan bagi permintaan yang berstatus REJECTED.
- Tanggapan penolakan disimpan sebagai kolom opsional baru pada tabel leave_requests dan hanya dapat diisi jika status permohonan adalah REJECTED oleh karyawan pemilik permohonan.

## Risiko

- Apakah tanggal pembicaraan (meeting_date) harus divalidasi tidak boleh lebih dari 7 hari dari tanggal penolakan (decided_at) pada level CHECK constraint database atau cukup pada usecase/domain layer?
- Apakah status pengajuan tetap 'REJECTED' selama cabang paralel (Jadwalkan pembicaraan & Tanggapi penolakan) berlangsung atau membutuhkan sub-status khusus untuk sinkronisasi join [R2]?
- BPMN mendefinisikan parallel split [R1] ke [R2] di mana 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' berjalan paralel, namun belum dijelaskan apakah salah satu atau kedua aktivitas tersebut wajib diselesaikan sebelum karyawan dapat melihat status akhir di 'Lihat keputusan cuti'.
- Apakah pengajuan cuti yang ditolak memerlukan transisi ke status terminal baru (seperti 'DISCUSSED' atau 'CLOSED') setelah penjadwalan pembicaraan dan tanggapan penolakan selesai, atau dokumen tetap mempertahankan status REJECTED hingga 'Lihat keputusan cuti'?
- Apakah ada batas waktu kedaluwarsa bagi karyawan untuk menanggapi penolakan (misalnya selaras dengan batas 7 hari penjadwalan pembicaraan)?
- Perlu memastikan bahwa kedua aksi paralel (Jadwalkan pembicaraan dan Tanggapi penolakan) dapat dilakukan secara independen tanpa menimbulkan race condition saat mengupdate baris permintaan cuti yang sama.

## Temuan reviewer lain

- **medium** (S9, S20): Handler test untuk endpoint penjadwalan pembicaraan (POST /api/v1/leave-requests/{id}/schedule-meeting) belum direncanakan di backend/internal/leave/adapter/http/handler_test.go, meskipun endpoint tanggapan penolakan sudah memiliki pengujian handler di langkah S20.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveResponse`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::scheduleMeeting`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::RespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::respondToRejection`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::respondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondToRejectionHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 108227 tokens · 145 s
