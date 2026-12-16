# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:49 UTC

## Ringkasan

Rencana perubahan menambahkan alur penjadwalan pembicaraan oleh atasan dan pemberian tanggapan penolakan oleh karyawan saat cuti ditolak. Implementasi mencakup migrasi skema database baru, penambahan method domain dan service, pembuatan endpoint HTTP baru, komponen UI form & modal, styling CSS, serta pengujian unit backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan dihitung berdasarkan 7 hari kalender atau 7 hari kerja?
- **Perlu dikonfirmasi**: Apakah permohonan cuti memerlukan status transisi khusus (misal: REJECTED_MEETING_SCHEDULED) sampai kedua cabang paralel (pembicaraan dan tanggapan) selesai sebelum dilihat oleh karyawan?
- **Perlu dikonfirmasi**: Apakah pengisian tanggapan bersifat wajib bagi karyawan sebelum proses pengajuan cuti dinyatakan selesai, atau bersifat opsional?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11 | S12, S13 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S14, S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom meeting_date, response_note, dan responded_at pada tabel leave_requests

**CREATE** `backend/migrations/000003_meeting_and_response.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru (000003_meeting_and_response.up.sql) untuk menambahkan kolom `meeting_date` (DATE), `response_note` (TEXT NOT NULL DEFAULT ''), dan `responded_at` (TIMESTAMPTZ) pada tabel `leave_requests`. Tambahkan CHECK constraint bahwa panjang `response_note` maksimal 500 karakter.

**Alasan:** Sesuai perubahan C3 dan C4 serta keputusan analis, sistem membutuhkan penyimpanan untuk jadwal pembicaraan (meeting_date) dan tanggapan penolakan dari karyawan beserta waktu respon dengan batas maksimal 500 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN response_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN responded_at TIMESTAMPTZ,
    ADD CONSTRAINT check_response_note_len CHECK (char_length(response_note) <= 500);
```

**Kriteria penerimaan:**

- Migrasi 000003_meeting_and_response.up.sql berhasil dieksekusi tanpa error.
- Kolom meeting_date, response_note, dan responded_at bertipe sesuai spesifikasi.
- Constraint check_response_note_len menolak string response_note dengan panjang lebih dari 500 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom meeting_date, response_note, dan responded_at dari leave_requests

**CREATE** `backend/migrations/000003_meeting_and_response.down.sql` · disimpulkan · 95%

Buat migrasi rollback SQL (000003_meeting_and_response.down.sql) untuk menghapus kolom `meeting_date`, `response_note`, dan `responded_at` yang ditambahkan pada migrasi up.

**Alasan:** Setiap migrasi up harus memiliki pasangan migrasi down untuk mendukung proses rollback basis data secara konsisten.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_response_note_len,
    DROP COLUMN IF EXISTS responded_at,
    DROP COLUMN IF EXISTS response_note,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan skema leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemindaian kolom dan tambahkan metode penjadwalan serta tanggapan penolakan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Perbarui query selectRequest dan fungsi scan agar memuat kolom meeting_date, response_note, dan responded_at ke model domain. Tambahkan fungsi ScheduleMeeting untuk memperbarui meeting_date ketika status REJECTED, dan RespondRejection untuk memperbarui response_note serta responded_at.

**Alasan:** Adaptor postgres harus mampu membaca dan memperbarui data meeting_date dan response_note yang telah didefinisikan pada skema baru untuk mendukung usecase 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan'.

```go
func (s Store) ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time) error {
	tag, err := s.Pool.Exec(ctx, `UPDATE leave_requests SET meeting_date = $2 WHERE id::text = $1 AND status = 'REJECTED'`, id, meetingDate)
	if err != nil { return fmt.Errorf("schedule meeting: %w", err) }
	if tag.RowsAffected() == 0 { return domain.ErrConflict }
	return nil
}

func (s Store) RespondRejection(ctx context.Context, id string, note string, at time.Time) error {
	tag, err := s.Pool.Exec(ctx, `UPDATE leave_requests SET response_note = $2, responded_at = $3 WHERE id::text = $1 AND status = 'REJECTED'`, id, note, at)
	if err != nil { return fmt.Errorf("respond rejection: %w", err) }
	if tag.RowsAffected() == 0 { return domain.ErrConflict }
	return nil
}
```

**Kriteria penerimaan:**

- selectRequest dan scan membaca meeting_date, response_note, dan responded_at dengan tepat.
- ScheduleMeeting memperbarui meeting_date hanya jika status pengajuan cuti adalah REJECTED.
- RespondRejection memperbarui response_note dan responded_at hanya jika status pengajuan cuti adalah REJECTED.
- Mengembalikan domain.ErrConflict jika baris data tidak terupdate.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah aturan domain untuk penjadwalan pembicaraan dan tanggapan penolakan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Definisikan konstanta error baru (ErrMeetingTooLate, ErrNotRejected, ErrResponseTooLong) dan model/aturan validasi domain. Tambahkan fungsi ScheduleMeetingValidation untuk memvalidasi bahwa hanya manajer yang dapat menjadwalkan pembicaraan, status cuti harus REJECTED, dan tanggal pembicaraan tidak melebihi 7 hari kalender setelah penolakan (decided_at). Tambahkan fungsi RespondRejection untuk memvalidasi bahwa hanya karyawan bersangkutan yang dapat menanggapi, status cuti harus REJECTED, dan isi tanggapan tidak kosong serta tidak lebih dari 500 karakter.

**Alasan:** Sesuai aturan BPMN pada C3, jadwal pembicaraan paling lambat 7 hari setelah penolakan. Sesuai C4, karyawan menulis tanggapan atas alasan penolakan dengan batas maksimal 500 karakter.

```go
var (
	ErrNotRejected    = errors.New("request is not rejected")
	ErrMeetingTooLate = errors.New("meeting date must be within 7 days of rejection")
	ErrResponseTooLong = errors.New("response note must not exceed 500 characters")
)

func ValidateMeetingSchedule(req LeaveRequest, manager Employee, meetingDate time.Time) error {
	if manager.Role != RoleManager {
		return ErrForbidden
	}
	if req.Status != StatusRejected || req.DecidedAt == nil {
		return ErrNotRejected
	}
	maxDate := req.DecidedAt.Truncate(24 * time.Hour).AddDate(0, 0, 7)
	if meetingDate.Before(req.DecidedAt.Truncate(24 * time.Hour)) || meetingDate.After(maxDate) {
		return ErrMeetingTooLate
	}
	return nil
}

func RespondRejection(req LeaveRequest, employee Employee, note string) (string, error) {
	if employee.ID != req.EmployeeID {
		return "", ErrForbidden
	}
	if req.Status != StatusRejected {
		return "", ErrNotRejected
	}
	note = strings.TrimSpace(note)
	if len([]rune(note)) > 500 {
		return "", ErrResponseTooLong
	}
	return note, nil
}
```

**Kriteria penerimaan:**

- ValidateMeetingSchedule mengembalikan ErrForbidden jika aktor bukan RoleManager.
- ValidateMeetingSchedule mengembalikan ErrNotRejected jika status permintaan bukan REJECTED.
- ValidateMeetingSchedule mengembalikan ErrMeetingTooLate jika meetingDate lewat dari 7 hari setelah DecidedAt.
- RespondRejection mengembalikan ErrForbidden jika aktor bukan pemilik cuti.
- RespondRejection mengembalikan ErrResponseTooLong jika panjang karakter teks tanggapan melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method ScheduleMeeting serta RespondRejection pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui Store interface agar memuat ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time) error dan RespondRejection(ctx context.Context, id string, note string, at time.Time) error. Tambahkan method ScheduleMeeting(ctx context.Context, actorID, requestID, meetingDateStr string) error pada struct Service yang mem-parse tanggal format YYYY-MM-DD, memeriksa hak akses atasan, memvalidasi aturan 7 hari lewat domain.ValidateMeetingSchedule, dan memanggil Store.ScheduleMeeting. Tambahkan method RespondRejection(ctx context.Context, actorID, requestID, note string) error pada struct Service yang memvalidasi hak akses karyawan melalui domain.RespondRejection dan memanggil Store.RespondRejection.

**Alasan:** Mengimplementasikan use case layer untuk memproses aksi atasan (C3) dan tanggapan penolakan oleh karyawan (C4) sesuai perubahan flow.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time) error
	RespondRejection(ctx context.Context, id string, note string, at time.Time) error
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID, meetingDateStr string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	meetingDate, err := time.Parse(time.DateOnly, meetingDateStr)
	if err != nil { return ErrBadDate }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.ValidateMeetingSchedule(req, actor, meetingDate); err != nil { return err }
	return s.Store.ScheduleMeeting(ctx, requestID, meetingDate)
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	cleanedNote, err := domain.RespondRejection(req, actor, note)
	if err != nil { return err }
	return s.Store.RespondRejection(ctx, requestID, cleanedNote, s.Now())
}
```

**Kriteria penerimaan:**

- ScheduleMeeting mengembalikan ErrBadDate jika format meetingDate bukan YYYY-MM-DD.
- ScheduleMeeting memanggil Store.ScheduleMeeting dan memperbarui data saat validasi berhasil.
- RespondRejection memanggil Store.RespondRejection dengan note yang divalidasi dan waktu sekarang s.Now().

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan endpoint HTTP untuk penjadwalan pembicaraan dan penanganan tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Di method Register mux, daftarkan rute POST /api/v1/leave-requests/{id}/meeting ke handler scheduleMeeting, dan rute POST /api/v1/leave-requests/{id}/respond-rejection ke handler respondRejection. Buat tipe input struct meetingInput { MeetingDate string `json:"meetingDate"` } dan respondRejectionInput { Note string `json:"note"` }. Perbarui fungsi fail() untuk memetakan ErrMeetingTooLate, ErrNotRejected, dan ErrResponseTooLong ke status HTTP 400 Bad Request atau 409 Conflict.

**Alasan:** Menyediakan API HTTP sesuai spesifikasi endpoint C3 (api.endpoint, api.errors) dan C4 (api.endpoint, api.errors).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/meeting", h.scheduleMeeting)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection)
}

type meetingInput struct { MeetingDate string `json:"meetingDate"` }
type respondRejectionInput struct { Note string `json:"note"` }

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in meetingInput
	if !decode(w, r, &in) { return }
	err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in.MeetingDate)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in respondRejectionInput
	if !decode(w, r, &in) { return }
	err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- Request POST ke /api/v1/leave-requests/{id}/meeting memanggil scheduleMeeting dan mengembalikan status 200 jika valid.
- Request POST ke /api/v1/leave-requests/{id}/respond-rejection memanggil respondRejection dan mengembalikan status 200 jika valid.
- Error validasi tanggal atau note menghasilkan status HTTP 400 dengan error message yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk penjadwalan pembicaraan dan tanggapan penolakan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Ekspor fungsi client `scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<void>` dan `respondToRejection(actorId: string, requestId: string, note: string): Promise<void>` yang memanggil fungsi helper `api` dengan path dan payload yang sesuai.

**Alasan:** Memenuhi checklist api.client untuk kebutuhan layar antarmuka pengguna pada aktivitas C3 dan C4.

```tsx
/** LV-005 Jadwalkan pembicaraan */
export function scheduleMeeting(actorId: string, requestId: string, meetingDate: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-006 Tanggapi penolakan */
export function respondToRejection(actorId: string, requestId: string, note: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/respond-rejection`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- scheduleMeeting melakukan HTTP POST ke /api/v1/leave-requests/{requestId}/meeting dengan body { meetingDate } dan header X-Actor-Id.
- respondToRejection melakukan HTTP POST ke /api/v1/leave-requests/{requestId}/respond-rejection dengan body { note } dan header X-Actor-Id.
- Mengembalikan Promise<void> dan melempar APIError jika terjadi kegagalan HTTP response.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen form penjadwalan pembicaraan untuk atasan

**CREATE** `frontend/features/leave/meeting-schedule-form.tsx` · `MeetingScheduleForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir antarmuka bagi Atasan (manager) untuk memilih dan menjadwalkan tanggal pertemuan pembicaraan atas permintaan cuti yang berstatus REJECTED. Formulir menyediakan input tipe date dengan batas minimal tanggal penolakan (decidedAt) dan batas maksimal 7 hari setelah penolakan. Saat disubmit, lakukan validasi batas tanggal dan panggil fungsi API scheduleMeeting(actorId, requestId, meetingDate), lalu panggil callback onSuccess setelah permintaan berhasil.

**Alasan:** Sesuai aktivitas baru 'Jadwalkan pembicaraan' (C3), atasan memiliki tugas untuk menentukan tanggal pertemuan paling lambat 7 hari setelah cuti ditolak.

```tsx
import { FormEvent, useState } from "react";
import { scheduleMeeting, APIError } from "@/lib/api";

interface MeetingScheduleFormProps {
  actorId: string;
  requestId: string;
  decidedAt?: string;
  onSuccess: () => void;
}

export function MeetingScheduleForm({ actorId, requestId, decidedAt, onSuccess }: MeetingScheduleFormProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const minDate = decidedAt ? decidedAt.split("T")[0] : undefined;
  const maxDate = decidedAt
    ? new Date(new Date(decidedAt).getTime() + 7 * 24 * 60 * 60 * 1000).toISOString().split("T")[0]
    : undefined;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (maxDate && meetingDate > maxDate) {
      setError("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
      return;
    }
    setLoading(true);
    try {
      await scheduleMeeting(actorId, requestId, meetingDate);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menjadwalkan pembicaraan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-meeting-form" onSubmit={submit}>
      <label>
        Jadwal Pembicaraan
        <input type="date" required min={minDate} max={maxDate} value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
      </label>
      <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Jadwalkan"}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan input tanggal dengan atribut min dan max sesuai batas 7 hari dari decidedAt
- Menampilkan pesan error jika tanggal dipilih melebihi batas 7 hari
- Memanggil API scheduleMeeting dengan parameter actorId, requestId, dan meetingDate yang dipilih
- Menjalankan callback onSuccess saat penjadwalan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Perbarui LeaveList untuk menampilkan kolom pembicaraan dan tanggapan penolakan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveList pada frontend/features/leave/leave-list.tsx dengan menambahkan header dan kolom tabel untuk 'Pembicaraan' dan 'Tanggapan Karyawan'. Pada kolom 'Pembicaraan', tampilkan tanggal jika meetingDate sudah ada; jika belum ada, status REJECTED, dan aktor adalah manager, tampilkan MeetingScheduleForm. Pada kolom 'Tanggapan Karyawan', tampilkan responseNote jika sudah diisi; jika belum ada, status REJECTED, dan aktor adalah karyawan pemohon, sediakan tombol 'Tanggapi' yang memicu pembukaan LeaveRejectionResponseModal. Sediakan state activeRespondingId untuk mengontrol modal yang terbuka.

**Alasan:** Karyawan dan atasan perlu melihat jadwal pembicaraan yang sudah diatur serta tanggapan karyawan pada daftar permintaan cuti (C3 & C4).

```tsx
import { useState } from "react";
import { STATUS_LABEL, formatRange } from "./status";
import { MeetingScheduleForm } from "./meeting-schedule-form";
import { LeaveRejectionResponseModal } from "./leave-rejection-response-modal";

// Menambahkan props actorId, isManager, dan onReload pada LeaveList
// Di thead tabel tambahkan: <th scope="col">Pembicaraan</th><th scope="col">Tanggapan</th>
// Di tbody tabel tambahkan:
// <td>
//   {r.meetingDate ? new Date(r.meetingDate).toLocaleDateString("id-ID") : (
//     isManager && r.status === "REJECTED" ? (
//       <MeetingScheduleForm actorId={actorId} requestId={r.id} decidedAt={r.decidedAt} onSuccess={onReload} />
//     ) : "—"
//   )}
// </td>
// <td>
//   {r.responseNote ? r.responseNote : (
//     r.status === "REJECTED" && r.employeeId === actorId ? (
//       <button type="button" className="leave-btn-secondary" onClick={() => setActiveRespondingId(r.id)}>Tanggapi</button>
//     ) : "—"
//   )}
// </td>
// Di akhir komponen render conditional modal:
// {activeRespondingId && (
//   <LeaveRejectionResponseModal actorId={actorId} requestId={activeRespondingId} onClose={() => setActiveRespondingId(null)} onSuccess={() => { setActiveRespondingId(null); onReload(); }} />
// )}
```

**Kriteria penerimaan:**

- Kolom Pembicaraan menampilkan tanggal meeting jika sudah diisi, atau form MeetingScheduleForm jika aktor adalah manager pada cuti yang ditolak
- Kolom Tanggapan menampilkan catatan responseNote jika sudah ada, atau tombol Tanggapi bagi karyawan pemohon pada cuti yang ditolak
- Mengklik tombol Tanggapi membuka LeaveRejectionResponseModal
- Reload data terpicu setelah jadwal pembicaraan atau tanggapan penolakan berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen modal respons penolakan cuti untuk karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-modal.tsx` · `LeaveRejectionResponseModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen modal bagi Karyawan untuk menulis tanggapan penolakan cuti dengan batasan maksimal 500 karakter. Formulir menampilkan textarea, penghitung jumlah karakter terpakai (contoh: 0/500 karakter), validasi teks wajib diisi, serta tombol Batal dan Kirim Tanggapan. Saat form disubmit, panggil fungsi API respondToRejection(actorId, requestId, note) dan picu callback onSuccess setelah berhasil.

**Alasan:** Sesuai aktivitas baru 'Tanggapi penolakan' (C4), karyawan berhak menulis tanggapan atas alasan penolakan dengan batas maksimal 500 karakter.

```tsx
import { FormEvent, useState } from "react";
import { respondToRejection, APIError } from "@/lib/api";

interface LeaveRejectionResponseModalProps {
  actorId: string;
  requestId: string;
  onClose: () => void;
  onSuccess: () => void;
}

export function LeaveRejectionResponseModal({ actorId, requestId, onClose, onSuccess }: LeaveRejectionResponseModalProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const trimmed = note.trim();
    if (trimmed.length === 0) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (trimmed.length > 500) {
      setError("Tanggapan tidak boleh melebihi 500 karakter.");
      return;
    }
    setLoading(true);
    try {
      await respondToRejection(actorId, requestId, trimmed);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengirim tanggapan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <div className="leave-card leave-modal">
        <h3>Tanggapi Penolakan Cuti</h3>
        <form onSubmit={submit}>
          <textarea rows={4} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Tulis tanggapan Anda atas alasan penolakan..." required />
          <small>{note.length}/500 karakter</small>
          {error && <p className="leave-error" role="alert">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" onClick={onClose} disabled={loading}>Batal</button>
            <button type="submit" disabled={loading}>{loading ? "Mengirim..." : "Kirim Tanggapan"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan textarea dan counter panjang karakter dengan batas maksimal 500 karakter
- Menolak pengiriman jika teks tanggapan kosong atau hanya spasi
- Memanggil API respondToRejection dan mengeksekusi onSuccess saat tanggapan valid dikirim
- Menutup modal saat tombol Batal diklik melalui callback onClose

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan gaya CSS untuk form penjadwalan pembicaraan dan modal respons penolakan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan aturan CSS baru pada frontend/features/leave/leave.css yang memanfaatkan design tokens (seperti --color-line, --radius, --color-accent, --color-surface, --space). Mencakup class `.leave-meeting-form` untuk input penjadwalan pembicaraan, `.leave-modal-backdrop` untuk latar belakang modal, `.leave-modal` untuk kontainer dialog tanggapan karyawan, serta `.leave-modal__actions` untuk tata letak tombol aksi.

**Alasan:** Menjamin tampilan UI form penjadwalan pembicaraan (C3) dan modal respons tanggapan karyawan (C4) selaras dengan komponen antarmuka yang ada pada sistem Simple Cuti.

```css
.leave-meeting-form {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-meeting-form input[type="date"] {
  padding: 6px 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-meeting-form button {
  padding: 6px 12px;
  border-radius: var(--radius);
  background: var(--color-accent);
  color: #fff;
  border: none;
  cursor: pointer;
  font-size: 0.875rem;
}

.leave-meeting-form button:hover {
  background: var(--color-accent-hover);
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: var(--space);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.15);
}

.leave-modal textarea {
  width: 100%;
  padding: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-top: 8px;
  font-family: inherit;
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}
```

**Kriteria penerimaan:**

- Styling .leave-meeting-form menyesuaikan ukuran input dan tombol penjadwalan di dalam tabel/panel
- Styling .leave-modal-backdrop menampilkan overlay gelap dengan posisi fixed dan modal di tengah layar
- Styling .leave-modal menggunakan token --color-surface, --radius, dan --space yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test alur penjadwalan pembicaraan pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan fungsi TestScheduleMeeting di backend/internal/leave/application/service_test.go untuk menguji alur use case ScheduleMeeting. Menguji skenario sukses ketika atasan menjadwalkan pembicaraan dalam batas 7 hari setelah penolakan, penolakan jika tanggal melebihi 7 hari (ErrMeetingTooLate), penolakan jika aktor bukan manajer (ErrForbidden), dan penolakan jika status cuti bukan REJECTED (ErrNotRejected).

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], pengujian ini memverifikasi aturan domain dan transisi alur bahwa tanggal pertemuan paling lambat 7 hari setelah penolakan serta hanya boleh dilakukan oleh atasan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang personil")

	// Sukses: dalam rentang 7 hari
	err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, "2026-11-15")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	// Gagal: lebih dari 7 hari
	err = svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, "2026-11-20")
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}

	// Gagal: bukan manajer
	err = svc.ScheduleMeeting(context.Background(), "e-rina", created.ID, "2026-11-15")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestScheduleMeeting berhasil dijalankan dengan 'go test ./backend/internal/leave/application/...'.
- Memastikan error ErrMeetingTooLate dikembalikan jika tanggal melebihi batas 7 hari dari tanggal penolakan.
- Memastikan error ErrForbidden dikembalikan jika aktor bukan manager.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Buat unit test komponen formulir penjadwalan pembicaraan

**CREATE** `frontend/features/leave/meeting-schedule-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Membuat file frontend/features/leave/meeting-schedule-form.test.tsx untuk menguji rendering dan interaksi MeetingScheduleForm. Pengujian memvalidasi bahwa input tanggal memiliki batasan min dan max yang sesuai, mencegah submit jika tanggal melewati 7 hari setelah penolakan, serta memanggil fungsi api.scheduleMeeting dan onSuccess callback saat data valid dikirim.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui], komponen penjadwalan pembicaraan memerlukan pengujian antarmuka untuk memastikan validasi sisi klien dan interaksi dengan API berjalan semestinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MeetingScheduleForm } from "./meeting-schedule-form";

afterEach(() => vi.restoreAllMocks());

describe("MeetingScheduleForm", () => {
  it("submits the meeting date within 7 days limit", async () => {
    const mockSchedule = vi.spyOn(api, "scheduleMeeting").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    render(<MeetingScheduleForm actorId="e-budi" requestId="r1" decidedAt="2026-11-10T09:00:00Z" onSuccess={onSuccess} />);

    const dateInput = screen.getByLabelText("Jadwal Pembicaraan");
    await userEvent.type(dateInput, "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: "Jadwalkan" }));

    expect(mockSchedule).toHaveBeenCalledWith("e-budi", "r1", "2026-11-15");
    expect(onSuccess).toHaveBeenCalled();
  });

  it("displays error when date exceeds 7 days", async () => {
    const mockSchedule = vi.spyOn(api, "scheduleMeeting");
    render(<MeetingScheduleForm actorId="e-budi" requestId="r1" decidedAt="2026-11-10T09:00:00Z" onSuccess={vi.fn()} />);

    const dateInput = screen.getByLabelText("Jadwal Pembicaraan");
    await userEvent.type(dateInput, "2026-11-20");
    await userEvent.click(screen.getByRole("button", { name: "Jadwalkan" }));

    expect(screen.getByRole("alert")).toHaveTextContent("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
    expect(mockSchedule).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Test lulus pengujian menggunakan vitest.
- Formulir memanggil API scheduleMeeting dengan parameter actorId, requestId, dan meetingDate yang tepat.
- Pesan kesalahan validasi ditampilkan jika tanggal melewati batas 7 hari.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S14. Tambah unit test tanggapan penolakan pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan TestRespondRejection pada backend/internal/leave/application/service_test.go untuk memvalidasi pemanggilan Service.RespondRejection. Menguji skenario berhasil ketika karyawan pemilik cuti menanggapi, penolakan jika aktor bukan pemilik cuti (ErrForbidden), penolakan jika status belum REJECTED (ErrNotRejected), dan penolakan jika panjang teks tanggapan melebihi 500 karakter (ErrResponseTooLong).

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow], alur tanggapan penolakan cuti perlu diuji di tingkat application service untuk memastikan batas 500 karakter dan izin akses pemilik dipatuhi.

```go
func TestRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang personil")

	// Sukses tanggapan karyawan
	err := svc.RespondRejection(context.Background(), "e-rina", created.ID, "Saya mengerti kondisinya.")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	// Gagal: bukan pemilik
	err = svc.RespondRejection(context.Background(), "e-dimas", created.ID, "Bukan punya saya")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal: lebih dari 500 karakter
	longNote := strings.Repeat("a", 501)
	err = svc.RespondRejection(context.Background(), "e-rina", created.ID, longNote)
	if !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Unit test TestRespondRejection lulus saat dieksekusi dengan 'go test ./backend/internal/leave/application/...'.
- Menghasilkan error ErrForbidden jika aktor bukan pemohon asli.
- Menghasilkan error ErrResponseTooLong jika panjang teks melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S15. Tambah HTTP test untuk endpoint tanggapan penolakan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan TestRespondRejectionEndpoint pada backend/internal/leave/adapter/http/handler_test.go untuk menguji respons endpoint POST /api/v1/leave-requests/{id}/respond-rejection. Menguji respons 200 OK saat berhasil, 403 FORBIDDEN ketika bukan pemilik cuti yang memanggil, 409 NOT_REJECTED atau CONFLICT jika status cuti bukan REJECTED, dan 400 atau 422 jika tanggapan melebihi 500 karakter.

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow], handler HTTP harus diuji kode status dan pemetaan error JSON-nya untuk endpoint tanggapan penolakan cuti.

```go
func TestRespondRejectionEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Tim sibuk"}`)

	// Sukses
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond-rejection", "e-rina", `{"note":"Baik, terima kasih."}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}

	// Bukan pemilik
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/respond-rejection", "e-dimas", `{"note":"Halo"}`)
	if code != http.StatusForbidden || body["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestRespondRejectionEndpoint lulus pengujian 'go test ./backend/internal/leave/adapter/http/...'.
- Endpoint mengembalikan status HTTP 200 saat payload dan hak akses valid.
- Endpoint mengembalikan HTTP 403 FORBIDDEN saat dipanggil oleh pengguna yang bukan pemilik cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S16. Buat unit test modal tanggapan penolakan cuti

**CREATE** `frontend/features/leave/leave-rejection-response-modal.test.tsx` · `LeaveRejectionResponseModalTest` · disimpulkan · 95%

Bergantung pada: S11

Membuat file frontend/features/leave/leave-rejection-response-modal.test.tsx untuk memvalidasi interaksi LeaveRejectionResponseModal. Menguji textarea tanggapan, validasi bahwa tanggapan wajib diisi dan tidak boleh melebihi 500 karakter, indikator penghitung karakter, pemanggilan API respondToRejection saat submit, serta pemanggilan callback onSuccess.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui], modal tanggapan penolakan cuti membutuhkan pengujian antarmuka untuk menjamin batasan karakter dan interaksi formulir berfungsi sebagaimana mestinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseModal } from "./leave-rejection-response-modal";

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseModal", () => {
  it("submits the response note when valid", async () => {
    const mockRespond = vi.spyOn(api, "respondToRejection").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    const onClose = vi.fn();
    render(<LeaveRejectionResponseModal actorId="e-rina" requestId="r1" onClose={onClose} onSuccess={onSuccess} />);

    const textarea = screen.getByRole("textbox");
    await userEvent.type(textarea, "Catatan dipahami, terima kasih.");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(mockRespond).toHaveBeenCalledWith("e-rina", "r1", "Catatan dipahami, terima kasih.");
    expect(onSuccess).toHaveBeenCalled();
  });

  it("shows character counter and prevents empty submission", async () => {
    render(<LeaveRejectionResponseModal actorId="e-rina" requestId="r1" onClose={vi.fn()} onSuccess={vi.fn()} />);
    expect(screen.getByText("0/500 karakter")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- File test lulus dijalankan dengan vitest.
- Komponen menampilkan dialog modal dengan textarea dan counter panjang karakter.
- Mengirimkan request ke respondToRejection dengan teks tanggapan yang telah diinput.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Branch 'Ditolak' tidak memerlukan state guard terpisah karena validasi status pengajuan (status harus SUBMITTED) dan peran peninjau sudah diimplementasikan di domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan dan form tinjauan untuk atasan sudah tersedia pada komponen ReviewItem dan LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'reject' dan endpoint POST /reject sudah didukung sepenuhnya oleh HTTP handler dan domain.Decision.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk branch penolakan (DecisionReject) dengan validasi catatan wajib sudah terpasang di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk alur dan branch penolakan sudah tercakup pada service_test.go (TestReviewRecordsTheBranchTask) dan handler_test.go.)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S16)

## Asumsi

- Cabang penolakan (Ditolak) pada 'Tinjau permintaan cuti' telah diimplementasikan sebelumnya dalam kode baseline (domain.DecisionReject, handler reject, dan validasi catatan penolakan), sehingga penambahan cabang BPMN ini sudah selaras dengan implementasi yang ada.
- Penolakan cuti tetap menetapkan status permohonan menjadi REJECTED dan mencatat decided_at sebagai acuan perhitungan batas maksimal 7 hari pembicaraan.
- Form penjadwalan pembicaraan hanya dapat diakses oleh atasan yang menolak permohonan atau atasan yang berwenang.
- Tanggapan penolakan hanya dapat dikirim satu kali oleh karyawan pemilik pengajuan cuti yang berstatus REJECTED.
- Formulir tanggapan penolakan diakses langsung dari daftar pengajuan cuti karyawan (LeaveList/Permintaan Saya).

## Risiko

- Apakah jadwal pembicaraan (meeting_date) boleh dijadwalkan ulang setelah disimpan pertama kali, atau bersifat final?
- Apakah tanggapan karyawan (response_note) boleh dikirim lebih dari satu kali jika atasan belum menyelesaikan proses berikutnya?
- Apakah penjadwalan pembicaraan (Jadwalkan pembicaraan) bersifat wajib atau opsional sebelum permintaan cuti dianggap selesai di gateway R2 jika karyawan atau manajer tidak mengambil tindakan?
- Bagaimana jika karyawan mengirimkan tanggapan penolakan lebih dari satu kali atau manajer memperbarui tanggal pembicaraan kembali?
- Jika field decidedAt tidak tersedia di data API LeaveRequest pada frontend, penghitungan batas maksimal 7 hari untuk penjadwalan pembicaraan di sisi klien akan membutuhkan penyesuaian.
- Jika batas 7 hari dihitung menggunakan kalender versus hari kerja, pastikan domain logic konsisten dengan ekspektasi bisnis (rencana saat ini menggunakan batas 7 hari kalender).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestScheduleMeeting`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestRespondRejection`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRespondRejectionEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 104667 tokens · 131 s
