# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:40 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur tindak lanjut setelah pengajuan cuti ditolak, yaitu penjadwalan pembicaraan oleh atasan (maksimal 7 hari setelah penolakan) dan pengisian tanggapan oleh karyawan (maksimal 500 karakter). Implementasi mencakup migrasi database, usecase domain/service, endpoint HTTP, komponen UI terkait, serta pengujian menyeluruh.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan boleh jatuh pada hari libur/akhir pekan, atau hanya hari kerja dalam kurun waktu 7 hari tersebut?
- **Perlu dikonfirmasi**: Apakah tanggapan karyawan atas penolakan bersifat wajib atau opsional sebelum alur pengajuan cuti dianggap selesai?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (misalnya jumlah hari) bagi karyawan untuk mengirim tanggapan setelah cuti ditolak?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S9 | S10, S13, S14, S16 | S17, S18, S19 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S4, S7, S8, S11 | S12, S14, S15, S16 | S20, S21, S22 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom meeting_date dan response_note pada tabel leave_requests

**CREATE** `backend/migrations/000003_rejected_followup.up.sql` · disimpulkan · 95%

Membuat migration up untuk menambahkan kolom meeting_date DATE (untuk jadwal pembicaraan atasan) dan response_note TEXT DEFAULT '' dengan constraint panjang maksimal 500 karakter (CHECK char_length(response_note) <= 500) pada tabel leave_requests.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 serta skema baseline di 000001_leave_requests.up.sql, pengajuan yang ditolak memerlukan penyimpanan tanggal pembicaraan (Jadwalkan pembicaraan) dan tanggapan dari karyawan (Tanggapi penolakan, maks 500 karakter).

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN response_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_response_note_check CHECK (char_length(response_note) <= 500);
```

**Kriteria penerimaan:**

- Kolom meeting_date dan response_note berhasil ditambahkan ke tabel leave_requests.
- Constraint panjang response_note menolak teks lebih dari 500 karakter.
- Migration dapat dijalankan tanpa error pada basis data yang sudah ada.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom meeting_date dan response_note dari tabel leave_requests

**CREATE** `backend/migrations/000003_rejected_followup.down.sql` · disimpulkan · 95%

Membuat migration down untuk rollback penambahan kolom meeting_date dan response_note berserta constraint-nya dari tabel leave_requests.

**Alasan:** Menjaga konsistensi file migrasi database (up/down) mengikuti konvensi migrasi sebelumnya di backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_response_note_check,
    DROP COLUMN IF EXISTS response_note,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil menghapus kolom meeting_date dan response_note tanpa merusak data lainnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan SaveMeetingSchedule pada Store adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan metode SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error pada struct Store. Memperbarui meeting_date pada leave_requests dengan guard status = 'REJECTED' dan mencatat event ke leave_events.

**Alasan:** Diperlukan untuk menyimpan jadwal pembicaraan yang ditentukan oleh atasan setelah penolakan cuti, selaras dengan pola SaveDecision (E30) dan SaveResponse.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, actorID, trace string) error {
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
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Mengembalikan domain.ErrConflict jika status permintaan bukan REJECTED.
- Berhasil mengupdate meeting_date pada baris pengajuan cuti dan mencatat riwayat event ke leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveResponse pada Store adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan metode SaveResponse(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error pada struct Store. Memperbarui response_note pada leave_requests dengan guard status = 'REJECTED' dan mencatat event pada leave_events dalam satu transaksi.

**Alasan:** Mengikuti pola SaveDecision (E30) dan arahan analis untuk menyimpan response_note dari karyawan saat pengajuan berstatus REJECTED serta menambahkan entri audit ke leave_events.

```go
func (s Store) SaveResponse(ctx context.Context, req domain.LeaveRequest, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET response_note = $2
WHERE id::text = $1 AND status = 'REJECTED'`, req.ID, req.ResponseNote)
		if err != nil {
			return fmt.Errorf("save response: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Mengembalikan domain.ErrConflict jika pengajuan cuti tidak berstatus REJECTED atau id tidak ditemukan.
- Berhasil menyimpan response_note dan membuat catatan event baru di leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan aturan bisnis ScheduleMeeting dan konstanta trace pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceMeeting = "LV-005" (atau trace identifier terkait), konstanta error terkait (ErrMeetingDateTooLate, ErrNotRejected), kolom MeetingDate *time.Time pada domain struct LeaveRequest, serta fungsi domain ScheduleMeeting(req LeaveRequest, manager Employee, meetingDate time.Time) (LeaveRequest, error). Fungsi memvalidasi bahwa reviewer adalah manager (manager.Role == RoleManager), request berstatus StatusRejected, DecidedAt tidak nil, dan meetingDate tidak boleh lebih dari 7 hari setelah DecidedAt (decided_at.AddDate(0, 0, 7)).

**Alasan:** Sesuai diagram BPMN 'Jadwal pembicaraan' yang dilakukan atasan setelah penolakan: 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan'.

```go
const TraceScheduleMeeting = "LV-005"

var (
	ErrMeetingDateTooLate = errors.New("meeting date must be within 7 days of rejection")
	ErrNotRejected        = errors.New("leave request is not rejected")
)

func ScheduleMeeting(req LeaveRequest, manager Employee, meetingDate time.Time) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected || req.DecidedAt == nil {
		return LeaveRequest{}, ErrNotRejected
	}
	deadline := req.DecidedAt.AddDate(0, 0, 7)
	if meetingDate.After(deadline) {
		return LeaveRequest{}, ErrMeetingDateTooLate
	}
	next := req
	next.MeetingDate = &meetingDate
	return next, nil
}
```

**Kriteria penerimaan:**

- ScheduleMeeting mengembalikan ErrForbidden jika aktor bukan RoleManager
- ScheduleMeeting mengembalikan ErrNotRejected jika status bukan StatusRejected atau DecidedAt nil
- ScheduleMeeting mengembalikan ErrMeetingDateTooLate jika meetingDate melewati 7 hari setelah DecidedAt
- ScheduleMeeting mengembalikan LeaveRequest dengan MeetingDate terisi jika valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method ScheduleMeeting pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store pada application/service.go dengan menambahkan metode SaveMeetingSchedule(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error. Tambahkan method ScheduleMeeting(ctx context.Context, actorID, requestID string, meetingDateStr string) (domain.LeaveRequest, error) pada Service. Parse meetingDateStr dengan format time.DateOnly (kembalikan ErrBadDate jika gagal), ambil reviewer lewat s.actor, ambil request via s.Store.Request, jalankan domain.ScheduleMeeting, dan panggil s.Store.SaveMeetingSchedule.

**Alasan:** Menyediakan logika aplikasi dan orkestrasi use case penjadwalan pembicaraan oleh atasan sebelum disimpan melalui Store adapter.

```go
func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, meetingDateStr string) (domain.LeaveRequest, error) {
	manager, err := s.actor(ctx, actorID)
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
	scheduled, err := domain.ScheduleMeeting(req, manager, meetingDate)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveMeetingSchedule(ctx, scheduled, actorID, domain.TraceScheduleMeeting); err != nil {
		return domain.LeaveRequest{}, err
	}
	return scheduled, nil
}
```

**Kriteria penerimaan:**

- ScheduleMeeting mengembalikan ErrBadDate jika format meetingDateStr bukan YYYY-MM-DD
- ScheduleMeeting memvalidasi aktor dan mendelegasikan aturan tanggal ke domain.ScheduleMeeting
- Memanggil Store.SaveMeetingSchedule dengan data request yang diperbarui beserta TraceScheduleMeeting

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S7. Tambahkan aturan bisnis RespondRejection dan batas panjang tanggapan pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S4

Tambahkan konstanta TraceRespond = "LV-006", MaxResponseLength = 500, konstanta error ErrResponseTooLong, ErrResponseRequired, serta fungsi RespondRejection(req LeaveRequest, employee Employee, note string) (LeaveRequest, error). Fungsi memastikan actor adalah pemilik permintaan cuti (req.EmployeeID == employee.ID), status berstatus StatusRejected, teks note yang di-trim tidak kosong dan panjang karakternya <= 500 karakter.

**Alasan:** Sesuai catatan diagram BPMN pada tugas 'Tanggapi penolakan': 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter'.

```go
const (
	TraceRespond      = "LV-006"
	MaxResponseLength = 500
)

var (
	ErrResponseTooLong  = errors.New("response must not exceed 500 characters")
	ErrResponseRequired = errors.New("response note is required")
)

func RespondRejection(req LeaveRequest, employee Employee, note string) (LeaveRequest, error) {
	if employee.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusRejected {
		return LeaveRequest{}, ErrNotRejected
	}
	note = strings.TrimSpace(note)
	if note == "" {
		return LeaveRequest{}, ErrResponseRequired
	}
	if len([]rune(note)) > MaxResponseLength {
		return LeaveRequest{}, ErrResponseTooLong
	}
	next := req
	next.ResponseNote = note
	return next, nil
}
```

**Kriteria penerimaan:**

- RespondRejection mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan
- RespondRejection mengembalikan ErrNotRejected jika status pengajuan bukan StatusRejected
- RespondRejection menolak note kosong dengan ErrResponseRequired
- RespondRejection menolak tanggapan dengan panjang karakter > 500 dengan ErrResponseTooLong

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S8. Perbarui interface Store dan tambahkan method RespondToRejection pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S4

Perbarui interface Store dengan SaveResponse(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error. Tambahkan method RespondToRejection(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) pada Service. Method memanggil s.actor, s.Store.Request, domain.RespondRejection, dan s.Store.SaveResponse.

**Alasan:** Menyediakan service usecase untuk memproses respons dari karyawan terhadap pengajuan cuti yang ditolak.

```go
func (s Service) RespondToRejection(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) {
	employee, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	responded, err := domain.RespondRejection(req, employee, note)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveResponse(ctx, responded, actorID, domain.TraceRespond); err != nil {
		return domain.LeaveRequest{}, err
	}
	return responded, nil
}
```

**Kriteria penerimaan:**

- RespondToRejection memvalidasi aktor melalui s.actor
- RespondToRejection memanggil domain.RespondRejection untuk validasi kepemilikan dan batas panjang note
- Menyimpan ke s.Store.SaveResponse dengan trace id yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Daftarkan rute dan handler POST /api/v1/leave-requests/{id}/meeting

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Di method Register, daftarkan rute mux.HandleFunc("POST /api/v1/leave-requests/{id}/meeting", h.scheduleMeeting). Buat struct meetingInput { MeetingDate string `json:"meetingDate"` } dan fungsi scheduleMeeting(w http.ResponseWriter, r *http.Request) yang mem-parsing body json, memanggil h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in.MeetingDate), dan mengembalikan HTTP 200 dengan data hasil pembaruan jika sukses, atau fail(w, r, err) jika gagal.

**Alasan:** Menyediakan endpoint HTTP RESTful bagi atasan untuk menjadwalkan pembicaraan sesuai tugas BPMN 'Jadwal pembicaraan'.

```go
type meetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in meetingInput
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

- Route POST /api/v1/leave-requests/{id}/meeting terdaftar di Handler.Register
- Mengembalikan status 200 OK beserta payload updated leave request jika berhasil
- Mengembalikan error dengan status HTTP yang sesuai via fail helper bila terjadi kegagalan validasi tanggal atau wewenang

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S11. Daftarkan rute dan handler POST /api/v1/leave-requests/{id}/respond

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Di method Register, daftarkan rute mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respondRejection). Buat struct respondInput { Note string `json:"note"` } dan fungsi respondRejection(w http.ResponseWriter, r *http.Request) yang mem-parsing body json, memanggil h.Service.RespondToRejection(r.Context(), actor(r), r.PathValue("id"), in.Note), dan merespons HTTP 200 dengan JSON payload data pengajuan yang diperbarui.

**Alasan:** Menyediakan endpoint RESTful untuk Karyawan merespons penolakan cuti sesuai tugas BPMN 'Tanggapi penolakan'.

```go
type respondInput struct {
	Note string `json:"note"`
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in respondInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.RespondToRejection(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/respond terdaftar di Handler.Register
- Mengembalikan HTTP 200 OK dengan data permintaan cuti jika tanggapan berhasil disimpan
- Menangani kesalahan validasi note (kosong, >500 char) dan otorisasi dengan fungsi fail helper

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Tambahkan fungsi klien scheduleMeeting pada library frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Tambahkan method scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<LeaveRequest> pada frontend/lib/api.ts. Fungsi ini memanggil helper api<LeaveRequest>(`/leave-requests/${requestId}/meeting`, actorId, { method: 'POST', body: JSON.stringify({ meetingDate }) }). Perbarui tipe LeaveRequest di file yang sama agar mencakup meetingDate?: string | null.

**Alasan:** Menghubungkan komponen UI Atasan dengan endpoint penjadwalan pembicaraan.

```tsx
export function scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi scheduleMeeting melakukan request POST ke /api/v1/leave-requests/{id}/meeting dengan header X-Actor-Id
- Payload body memuat { meetingDate } dalam format JSON
- Mengembalikan Promise<LeaveRequest>

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S12. Tambahkan fungsi klien respondToRejection pada library frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Tambahkan method respondToRejection(actorId: string, requestId: string, note: string): Promise<LeaveRequest> pada frontend/lib/api.ts. Fungsi ini memanggil helper api<LeaveRequest>(`/leave-requests/${requestId}/respond`, actorId, { method: 'POST', body: JSON.stringify({ note }) }). Perbarui tipe LeaveRequest di file yang sama agar mencakup responseNote?: string.

**Alasan:** Menghubungkan komponen antarmuka pengguna Karyawan dengan endpoint penyerahan tanggapan penolakan cuti.

```tsx
export function respondToRejection(actorId: string, requestId: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/respond`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi respondToRejection melakukan request POST ke /api/v1/leave-requests/{id}/respond dengan header X-Actor-Id
- Payload body memuat { note } dalam format JSON
- Mengembalikan Promise<LeaveRequest>

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S13. Buat komponen formulir penjadwalan pembicaraan untuk atasan

**CREATE** `frontend/features/leave/meeting-schedule-form.tsx` · `MeetingScheduleForm` · disimpulkan · 95%

Bergantung pada: S9, S10

Membuat komponen MeetingScheduleForm yang memungkinkan manajer memasukkan tanggal pembicaraan (meeting_date) untuk pengajuan cuti yang ditolak (REJECTED). Komponen menerima prop actorId, request (LeaveRequest), dan callback onScheduled(updated: LeaveRequest). Komponen memvalidasi di sisi klien bahwa tanggal tidak boleh melebihi 7 hari kalender dari tanggal penolakan (request.decidedAt), memanggil scheduleMeeting(actorId, request.id, meetingDate), dan menampilkan pesan kesalahan jika gagal atau jika validasi terlanggar.

**Alasan:** Sesuai tugas BPMN 'Jadwalkan pembicaraan' oleh Atasan dengan aturan batas maksimal 7 hari setelah penolakan.

```tsx
import { useState, type FormEvent } from "react";
import { scheduleMeeting, type LeaveRequest, APIError } from "@/lib/api";

interface MeetingScheduleFormProps {
  actorId: string;
  request: LeaveRequest;
  onScheduled: (req: LeaveRequest) => void;
}

export function MeetingScheduleForm({ actorId, request, onScheduled }: MeetingScheduleFormProps) {
  const [date, setDate] = useState(request.meetingDate ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!date) return;
    if (request.decidedAt) {
      const decided = new Date(request.decidedAt);
      const maxDate = new Date(decided.getTime() + 7 * 24 * 60 * 60 * 1000);
      if (new Date(date) > maxDate) {
        setError("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
        return;
      }
    }
    setBusy(true);
    try {
      const updated = await scheduleMeeting(actorId, request.id, date);
      onScheduled(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-meeting-form" onSubmit={submit}>
      <label htmlFor={`meeting-${request.id}`}>Jadwal Pembicaraan</label>
      <div className="leave-meeting-form__controls">
        <input id={`meeting-${request.id}`} type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
        <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Jadwal"}</button>
      </div>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak penyimpanan jika tanggal melebihi 7 hari dari request.decidedAt dengan pesan kesalahan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan.'
- Form memanggil scheduleMeeting API helper dan meneruskan hasil ke callback onScheduled saat input valid.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S14. Perbarui LeaveList untuk menampilkan jadwal pembicaraan dan tanggapan karyawan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S9, S10, S11, S12

Menyesuaikan tabel dan tampilan baris pada komponen LeaveList di frontend/features/leave/leave-list.tsx untuk menampilkan kolom / keterangan tambahan: jika status pengajuan adalah REJECTED, tampilkan informasi tanggal pembicaraan (meetingDate) dan tanggapan dari karyawan (responseNote) apabila tersedia.

**Alasan:** Sesuai aktivitas BPMN C3 & C4 serta catatan task 'Lihat keputusan cuti', daftar permintaan harus memperlihatkan status lengkap serta detail tindak lanjut pasca penolakan.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">
                        <div>{r.reviewNote || "—"}</div>
                        {r.meetingDate && (
                          <div className="leave-info-note">📅 Pembicaraan: {r.meetingDate}</div>
                        )}
                        {r.responseNote && (
                          <div className="leave-info-note">💬 Tanggapan: {r.responseNote}</div>
                        )}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Jika r.meetingDate terisi, LeaveList menampilkan tanggal jadwal pembicaraan.
- Jika r.responseNote terisi, LeaveList menampilkan catatan tanggapan karyawan pada baris permintaan terkait.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen formulir respon penolakan untuk karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-modal.tsx` · `LeaveRejectionResponseModal` · disimpulkan · 95%

Bergantung pada: S11, S12

Membuat komponen LeaveRejectionResponseModal (atau inline form) bagi pemilik pengajuan cuti untuk memberikan tanggapan atas penolakan cuti. Form membatasi input teks maksimal 500 karakter sesuai batasan sistem, memanggil respondToRejection(actorId, request.id, note), menampilkan pesan error dari APIError, dan memanggil callback onResponded(updated: LeaveRequest) setelah berhasil disimpan.

**Alasan:** Sesuai aktivitas baru BPMN C4 'Tanggapi penolakan' (Karyawan) dengan aturan maksimal 500 karakter.

```tsx
import { useState, type FormEvent } from "react";
import { respondToRejection, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveRejectionResponseModalProps {
  actorId: string;
  request: LeaveRequest;
  onResponded: (req: LeaveRequest) => void;
  onClose?: () => void;
}

export function LeaveRejectionResponseModal({ actorId, request, onResponded, onClose }: LeaveRejectionResponseModalProps) {
  const [note, setNote] = useState(request.responseNote ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = note.trim();
    if (!trimmed) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (trimmed.length > 500) {
      setError("Tanggapan tidak boleh melebihi 500 karakter.");
      return;
    }
    setBusy(true);
    try {
      const updated = await respondToRejection(actorId, request.id, trimmed);
      onResponded(updated);
      onClose?.();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-response-form" onSubmit={submit}>
      <label htmlFor={`response-${request.id}`}>Tanggapan Anda (Maks. 500 karakter)</label>
      <textarea id={`response-${request.id}`} rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} required />
      <div className="leave-response-form__actions">
        <button type="submit" disabled={busy}>{busy ? "Mengirim..." : "Kirim Tanggapan"}</button>
        {onClose && <button type="button" onClick={onClose} className="leave-button--secondary">Batal</button>}
      </div>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter (maxLength={500}) dan memvalidasi teks tidak kosong.
- Menampilkan galat jika panjang karakter melebihi 500 atau respon kosong.
- Memanggil respondToRejection dan memicu onResponded setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S16. Tambahkan gaya styling untuk form jadwal pembicaraan dan form tanggapan penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S13, S14, S15

Menambahkan aturan CSS di frontend/features/leave/leave.css untuk styling .leave-meeting-form, .leave-meeting-form__controls, .leave-response-form, serta tag detail/badge terkait meetingDate dan responseNote pada daftar cuti, menggunakan token CSS dari globals.css (--color-surface, --color-line, --space, dsb).

**Alasan:** Menjaga konsistensi antarmuka pengguna untuk elemen formulir baru C3 dan C4 dengan palet gaya proyek yang sudah ada.

```css
.leave-meeting-form,
.leave-response-form {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-meeting-form__controls,
.leave-response-form__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.leave-response-form textarea {
  width: 100%;
  resize: vertical;
}

.leave-info-note {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Elemen dengan kelas .leave-meeting-form dan .leave-response-form memiliki margin, padding, border, dan tata letak yang serasi dengan desain form di globals.css dan leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Tambah unit test pengujian use case ScheduleMeeting

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian service untuk penjadwalan pembicaraan (ScheduleMeeting). Memverifikasi skenario sukses di mana manajer menjadwalkan pembicaraan dalam batas 7 hari setelah penolakan serta pencatatan trace LV-005 ke event store, skenario penolakan otorisasi jika aktor bukan manajer, error jika format tanggal salah, dan error batas waktu jika tanggal pertemuan melewati 7 hari setelah tanggal penolakan (decided_at).

**Alasan:** Sesuai keputusan analis C3 untuk service_test.go dan aturan BPMN 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan'.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang staf")
	if err != nil {
		t.Fatalf("review: %v", err)
	}

	// Sukses: dalam 7 hari
	meetingDate := rejected.DecidedAt.AddDate(0, 0, 5).Format(time.DateOnly)
	scheduled, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, meetingDate)
	if err != nil {
		t.Fatalf("schedule meeting: %v", err)
	}
	if scheduled.MeetingDate == nil || scheduled.MeetingDate.Format(time.DateOnly) != meetingDate {
		t.Fatalf("unexpected meeting date: %+v", scheduled.MeetingDate)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceScheduleMeeting {
		t.Fatalf("want trace %s, got %s", domain.TraceScheduleMeeting, store.Log[len(store.Log)-1].Trace)
	}

	// Gagal: lebih dari 7 hari
	lateDate := rejected.DecidedAt.AddDate(0, 0, 8).Format(time.DateOnly)
	if _, err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, lateDate); !errors.Is(err, domain.ErrMeetingDateTooLate) {
		t.Fatalf("want ErrMeetingDateTooLate, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeeting lulus saat dijalankan dengan go test ./backend/internal/leave/application/...
- Pengujian memverifikasi batas 7 hari (sukses jika <= 7 hari, ErrMeetingDateTooLate jika > 7 hari)
- Pengujian memverifikasi pencatatan event dengan trace LV-005 pada store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Tambah unit test HTTP handler POST /api/v1/leave-requests/{id}/meeting

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian endpoint HTTP untuk jadwal pembicaraan. Menguji respons HTTP 200 dengan payload LeaveRequest yang terisi field meetingDate saat input valid dari manajer, HTTP 422 saat tanggal melebihi batas 7 hari atau format tanggal tidak valid, HTTP 403 saat aktor bukan manajer, dan HTTP 404 jika ID pengajuan tidak ditemukan.

**Alasan:** Sesuai keputusan analis C3 untuk handler_test.go dan penanganan error pada endpoint API baru.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)

	// Sukses
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["meetingDate"] == nil {
		t.Fatalf("schedule: got %d %v", code, res)
	}

	// Gagal: bukan manajer
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-rina", `{"meetingDate":"2026-11-12"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeetingEndpoint lulus saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Endpoint mengembalikan status 200 OK dengan field meetingDate pada respons data jika valid
- Endpoint mengembalikan status 403 Forbidden jika dipanggil oleh selain peran manajer

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S19. Buat unit test komponen MeetingScheduleForm

**CREATE** `frontend/features/leave/meeting-schedule-form.test.tsx` · `MeetingScheduleFormTest` · disimpulkan · 95%

Bergantung pada: S16

Menulis pengujian komponen MeetingScheduleForm menggunakan Vitest dan React Testing Library. Menguji rendering formulir input tanggal, validasi sisi klien bahwa tanggal pertemuan tidak boleh lebih dari 7 hari setelah tanggal penolakan (decidedAt) beserta tampilan pesan errornya, dan pemanggilan API scheduleMeeting serta trigger callback onScheduled ketika input tanggal valid.

**Alasan:** Sesuai keputusan analis C3 untuk pengujian UI komponen MeetingScheduleForm.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MeetingScheduleForm } from "./meeting-schedule-form";

const rejectedRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "REJECTED",
  decidedAt: "2026-11-10T10:00:00Z",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("MeetingScheduleForm", () => {
  it("validates maximum 7 days limit from rejection date", async () => {
    const spy = vi.spyOn(api, "scheduleMeeting");
    render(<MeetingScheduleForm actorId="e-budi" request={rejectedRequest} onScheduled={vi.fn()} />);

    const input = screen.getByLabelText(/Jadwal Pembicaraan/i);
    await userEvent.type(input, "2026-11-20"); // 10 hari setelah penolakan
    await userEvent.click(screen.getByRole("button", { name: /Simpan Jadwal/i }));

    expect(screen.getByText(/paling lambat 7 hari/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits schedule when date is within limit", async () => {
    const updated = { ...rejectedRequest, meetingDate: "2026-11-15" };
    const spy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue(updated);
    const onScheduled = vi.fn();
    render(<MeetingScheduleForm actorId="e-budi" request={rejectedRequest} onScheduled={onScheduled} />);

    await userEvent.type(screen.getByLabelText(/Jadwal Pembicaraan/i), "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Jadwal/i }));

    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onScheduled).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Test MeetingScheduleForm berjalan sukses dengan npm test atau vitest
- Form menampilkan pesan kesalahan validasi saat tanggal lebih dari 7 hari dari decidedAt tanpa memanggil API
- API scheduleMeeting dipanggil dengan parameter yang benar saat tanggal valid dan callback onScheduled dipanggil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Tambah unit test pengujian use case RespondToRejection

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian alur bisnis RespondToRejection pada service_test.go. Memverifikasi skenario sukses saat karyawan pemilik pengajuan mengisi tanggapan (response_note) beserta pencatatan trace LV-006 ke store, penolakan jika aktor bukan pemilik permintaan (ErrForbidden), penolakan jika status bukan REJECTED (ErrNotRejected), penolakan jika catatan tanggapan kosong (ErrResponseRequired), dan penolakan jika panjang tanggapan melebihi 500 karakter (ErrResponseTooLong).

**Alasan:** Sesuai keputusan analis C4 untuk service_test.go dan aturan BPMN 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter'.

```go
func TestRespondToRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Alasan penolakan")

	// Sukses: tanggapan dari pemilik pengajuan
	resp, err := svc.RespondToRejection(context.Background(), "e-rina", created.ID, "Baik, saya mengerti")
	if err != nil || resp.ResponseNote != "Baik, saya mengerti" {
		t.Fatalf("respond: %v, note=%s", err, resp.ResponseNote)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceRespond {
		t.Fatalf("want trace %s, got %s", domain.TraceRespond, store.Log[len(store.Log)-1].Trace)
	}

	// Gagal: bukan pemilik
	if _, err := svc.RespondToRejection(context.Background(), "e-dimas", created.ID, "Catatan lain"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal: lebih dari 500 karakter
	tooLong := strings.Repeat("a", 501)
	if _, err := svc.RespondToRejection(context.Background(), "e-rina", created.ID, tooLong); !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestRespondToRejection lulus saat dijalankan dengan go test ./backend/internal/leave/application/...
- Pengujian memvalidasi tanggapan berhasil disimpan untuk pemilik pengajuan dengan trace LV-006
- Pengujian memvalidasi kegagalan untuk aktor lain (ErrForbidden) dan teks melebihi 500 karakter (ErrResponseTooLong)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S21. Tambah unit test HTTP handler POST /api/v1/leave-requests/{id}/respond

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian endpoint HTTP untuk tanggapan penolakan. Menguji respons HTTP 200 dengan payload responseNote yang diperbarui saat dipanggil oleh pemilik cuti, HTTP 422 jika body note kosong atau melebihi 500 karakter, HTTP 403 jika dipanggil oleh karyawan lain, dan HTTP 400 jika format JSON salah.

**Alasan:** Sesuai keputusan analis C4 untuk handler_test.go guna memverifikasi kontrak API dan mapping error HTTP.

```go
func TestRespondToRejectionEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)

	// Sukses
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-rina", `{"note":"Siap, dimengerti."}`)
	if code != http.StatusOK || res["data"].(map[string]any)["responseNote"] != "Siap, dimengerti." {
		t.Fatalf("respond: got %d %v", code, res)
	}

	// Gagal: kosong (422)
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond", "e-rina", `{"note":""}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 Unprocessable, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- TestRespondToRejectionEndpoint lulus saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Endpoint mengembalikan status 200 OK dengan nilai responseNote yang sesuai jika permintaan valid
- Endpoint mengembalikan status 422 saat input note tidak valid atau kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S22. Buat unit test komponen LeaveRejectionResponseModal

**CREATE** `frontend/features/leave/leave-rejection-response-modal.test.tsx` · `LeaveRejectionResponseModalTest` · disimpulkan · 95%

Bergantung pada: S16

Menulis pengujian komponen LeaveRejectionResponseModal menggunakan Vitest dan React Testing Library. Menguji rendering modal/form tanggapan, validasi bahwa note tidak boleh kosong, batasan panjang teks 500 karakter (termasuk atribut maxLength pada textarea), pemanggilan API respondToRejection dengan teks yang sesuai, dan eksekusi callback onResponded serta onClose saat berhasil.

**Alasan:** Sesuai keputusan analis C4 untuk pengujian UI komponen tanggapan penolakan cuti.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseModal } from "./leave-rejection-response-modal";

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

describe("LeaveRejectionResponseModal", () => {
  it("enforces 500 characters maxLength and submits note", async () => {
    const updated = { ...rejectedReq, responseNote: "Tanggapan saya" };
    const spy = vi.spyOn(api, "respondToRejection").mockResolvedValue(updated);
    const onResponded = vi.fn();
    const onClose = vi.fn();
    render(<LeaveRejectionResponseModal actorId="e-rina" request={rejectedReq} onResponded={onResponded} onClose={onClose} />);

    const textarea = screen.getByRole("textbox");
    expect(textarea).toHaveAttribute("maxLength", "500");

    await userEvent.type(textarea, "Tanggapan saya");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Tanggapan saya");
    expect(onResponded).toHaveBeenCalledWith(updated);
    expect(onClose).toHaveBeenCalled();
  });

  it("shows validation error when note is empty or whitespace", async () => {
    const spy = vi.spyOn(api, "respondToRejection");
    render(<LeaveRejectionResponseModal actorId="e-rina" request={rejectedReq} onResponded={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /Kirim Tanggapan/i }));
    expect(screen.getByText(/Tanggapan wajib diisi/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Test LeaveRejectionResponseModal berjalan sukses dengan npm test atau vitest
- Textarea memiliki batasan maxLength 500 dan mencegah pengiriman note kosong
- API respondToRejection dipanggil dengan ID dan teks yang benar, lalu menutup modal jika berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Logika guard dan validasi untuk keputusan 'Ditolak' (DecisionReject) sudah diimplementasikan di domain.Decide dengan memeriksa status pengajuan 'SUBMITTED', peran manajer, dan keharusan catatan (E11).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi untuk hasil keputusan penolakan pada peninjauan cuti (LV-002) telah tersedia di antarmuka ReviewItem / LeaveReviewPanel (E1, E15).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Endpoint dan penanganan API untuk keputusan penolakan ('reject') sudah tersedia melalui rute handler.reject dan tipe DecisionReject (E4, E5, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk penolakan sudah ditangani di domain.Decide (E11) dan Service.Review (E9), sedangkan subproses paralel lanjutan (C2, C3, C4) ditangani secara terpisah dalam tugas terkait.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang keputusan penolakan ('Ditolak') sudah tercakup secara lengkap dalam pengujian use case, API, dan UI yang ada (E1, E6, E10).)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S22)

## Asumsi

- Implementasi cabang 'Ditolak' pada tugas 'Tinjau permintaan cuti' (LV-002) sudah sepenuhnya ada di basis kode baseline, dan perubahan aliran proses lanjutan ke stack/parallel split akan ditangani oleh perubahan terkait C2, C3, dan C4.
- Jadwal pembicaraan hanya dapat dibuat setelah cuti ditolak (status REJECTED) dan dilakukan oleh atasan yang memiliki wewenang.
- Perhitungan 7 hari dihitung dari waktu keputusan penolakan (decided_at).
- Status permintaan cuti tetap REJECTED saat ditanggapi oleh karyawan, dan tanggapan disimpan di kolom response_note.
- Hanya karyawan pemilik pengajuan cuti yang berhak mengirim tanggapan penolakan.

## Risiko

- Apakah penjadwalan pembicaraan (meeting_date) dan tanggapan penolakan (response_note) boleh diubah berulang kali sebelum karyawan melihat keputusan cuti, ataukah dibatasi hanya satu kali pengisian?
- Apakah batas 7 hari penjadwalan pembicaraan dihitung berdasarkan kalender hari kerja atau kalender hari kalender (AddDate(0, 0, 7))? Implementasi saat ini menggunakan 7 hari kalender sesuai catatan diagram.
- Apakah penjadwalan pembicaraan dan tanggapan karyawan dapat diperbarui berulang kali sebelum pengajuan ditutup, atau hanya satu kali simpan?
- Apakah penjadwalan pembicaraan atau tanggapan penolakan bersifat wajib sebelum karyawan dapat menandai pengajuan cuti selesai ('Pengajuan cuti selesai'), atau keduanya bersifat opsional dalam eksekusi paralel?
- Pastikan zona waktu saat validasi perbandingan tanggal (decided_at dan meeting_date) ditangani secara konsisten antara backend dan frontend agar tidak terjadi perbedaan perhitungan batas 7 hari.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveResponse`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::RespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::scheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::respondRejection`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::respondToRejection`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-meeting-form`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondToRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestScheduleMeetingEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondToRejectionEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 87745 tokens · 114 s
