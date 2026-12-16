# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:33 UTC

## Ringkasan

Rencana ini mengimplementasikan alur stack paralel penolakan (XOR-AND stack) pada pengajuan cuti yang ditolak, yang mencakup penolakan oleh atasan, penjadwalan pembicaraan tatap muka maksimal 7 hari oleh atasan, dan pengiriman tanggapan oleh karyawan maksimal 500 karakter. Rencana mencakup penambahan kolom di basis data melalui migrasi baru, logika usecase dan domain, endpoint API HTTP baru, komponen UI formulir penjadwalan dan tanggapan, serta pengujian end-to-end unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat penolakan cuti", "Jadwalkan pembicaraan", "Tanggapi penolakan"). · τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah 'Lihat keputusan cuti' memerlukan status khusus baru (misalnya REJECTED_PENDING_RESPONSE) sebelum ketiga cabang selesai, atau apakah status tetap SUBMITTED sampai join tercapai?
- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan boleh dijadwalkan pada hari yang sama dengan tanggal penolakan, ataukah harus minimal H+1 setelah penolakan?
- **Perlu dikonfirmasi**: Apakah ada jam spesifik atau cukup berupa tanggal (YYYY-MM-DD) saja untuk jadwal pembicaraan?
- **Perlu dikonfirmasi**: Apakah penyerahan tanggapan penolakan bersifat wajib atau opsional sebelum alur bergabung ke tahap berikutnya?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (tenggat hari) bagi karyawan untuk menanggapi penolakan seperti halnya penjadwalan pembicaraan oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S14, S15, S16 |
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S14, S17 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S12, S13 | S14, S15, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom meeting_date, rejection_response, response_at, dan status REJECTED_RESOLVED pada tabel leave_requests

**CREATE** `backend/migrations/000003_parallel_rejection_stack.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Membuat skrip migrasi up baru untuk menambahkan kolom `meeting_date` (DATE), `rejection_response` (TEXT dengan batas panjang maksimal 500 karakter), dan `response_at` (TIMESTAMPTZ) pada tabel `leave_requests`. Memperbarui check constraint status untuk mendukung status akhir 'REJECTED_RESOLVED' setelah cabang paralel selesai.

**Alasan:** Sesuai perubahan C3, C4, dan C5 serta analisis, dibutuhkan skema untuk menyimpan jadwal pembicaraan (meeting_date) dan tanggapan penolakan cuti (rejection_response, response_at) serta status kelengkapan cabang paralel.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date DATE,
    ADD COLUMN rejection_response TEXT CHECK (rejection_response IS NULL OR char_length(rejection_response) <= 500),
    ADD COLUMN response_at TIMESTAMPTZ;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'REJECTED_RESOLVED'));
```

**Kriteria penerimaan:**

- Kolom meeting_date, rejection_response, dan response_at berhasil dibuat pada leave_requests.
- Check constraint batas karakter rejection_response maksimal 500 karakter aktif.
- Nilai status 'REJECTED_RESOLVED' diizinkan masuk ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback perubahan kolom stack penolakan paralel pada tabel leave_requests

**CREATE** `backend/migrations/000003_parallel_rejection_stack.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Membuat skrip migrasi down untuk menghapus kolom meeting_date, rejection_response, response_at, dan mengembalikan check constraint status tabel `leave_requests` seperti semula.

**Alasan:** Menjaga konsistensi migrasi database sesuai konvensi golang-migrate yang membutuhkan berkas down berdampingan dengan berkas up.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS response_at,
    DROP COLUMN IF EXISTS rejection_response,
    DROP COLUMN IF EXISTS meeting_date;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom meeting_date, rejection_response, dan response_at terhapus.
- Constraint status kembali hanya menerima 'SUBMITTED', 'APPROVED', 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemetaan kueri SELECT dan tambahkan metode penjadwalan serta penyerahan tanggapan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Menyesuaikan `selectRequest` dan fungsi `scan` untuk memetakan kolom baru (`meeting_date`, `rejection_response`, `response_at`). Menambahkan method `SaveMeetingSchedule` untuk mencatat meeting_date saat status REJECTED, dan method `SaveRejectionResponse` untuk mencatat tanggapan karyawan serta memperbarui status menjadi REJECTED_RESOLVED jika kedua cabang paralel telah terpenuhi, lengkap dengan pencatatan event ke `leave_events`.

**Alasan:** Penyimpanan jadwal rapat (C4) dan tanggapan karyawan (C5) memerlukan fungsi persistensi yang konsisten dengan SaveDecision di store.go, mencakup guard status dan pencatatan audit log di leave_events.

```go
func (s Store) SaveMeeting(ctx context.Context, id string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET meeting_date = $2
WHERE id::text = $1 AND status = 'REJECTED'`, id, meetingDate)
		if err != nil { return fmt.Errorf("save meeting: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return nil
	})
}

func (s Store) SaveRejectionResponse(ctx context.Context, id, response string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET rejection_response = $2, response_at = NOW(),
    status = CASE WHEN meeting_date IS NOT NULL THEN 'REJECTED_RESOLVED' ELSE status END
WHERE id::text = $1 AND status = 'REJECTED'`, id, response)
		if err != nil { return fmt.Errorf("save response: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return nil
	})
}
```

**Kriteria penerimaan:**

- Metode scan berhasil membaca meeting_date, rejection_response, dan response_at tanpa error saat bernilai NULL.
- SaveMeeting berhasil memperbarui meeting_date hanya jika permintaan berada pada status REJECTED.
- SaveRejectionResponse berhasil menyimpan teks tanggapan penolakan dan memperbarui response_at.
- Status berubah menjadi REJECTED_RESOLVED jika kedua cabang (meeting dan tanggapan) telah selesai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan definisikan status serta konstanta trace paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status StatusRejectedResolved (REJECTED_RESOLVED), trace constant TraceScheduleMeeting (LV-005) dan TraceRespondRejection (LV-006). Tambahkan kolom MeetingDate, RejectionResponse, ResponseAt pada struct LeaveRequest, konstanta MaxResponseLength = 500, MaxMeetingDaysAfterReject = 7, serta error sentinel ErrMeetingTooLate, ErrMeetingBeforeReject, ErrResponseTooLong, dan ErrInvalidStatus.

**Alasan:** Sesuai perubahan BPMN blok XOR-AND stack (C3) dan penambahan user task 'Jadwalkan pembicaraan' (C4) serta 'Tanggapi penolakan' (C5), domain model membutuhkan representasi state REJECTED_RESOLVED, trace event baru, dan batasan validasi domain.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
	StatusRejectedResolved Status = "REJECTED_RESOLVED"
)

const (
	TraceSubmit          = "LV-001"
	TraceApprove         = "LV-003"
	TraceReject          = "LV-004"
	TraceScheduleMeeting = "LV-005"
	TraceRespondRejection = "LV-006"
)

const (
	MaxResponseLength = 500
	MaxMeetingDaysAfterReject = 7
)

var (
	ErrMeetingTooLate     = errors.New("meeting date must be within 7 days after rejection")
	ErrMeetingBeforeReject = errors.New("meeting date cannot be before rejection")
	ErrResponseTooLong    = errors.New("rejection response exceeds maximum length")
)
```

**Kriteria penerimaan:**

- StatusRejectedResolved bernilai 'REJECTED_RESOLVED'
- Konstanta trace LV-005 dan LV-006 terdefinisi
- Struct LeaveRequest memiliki field MeetingDate, RejectionResponse, dan ResponseAt

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui interface Store dan implementasikan use case ScheduleMeeting serta RespondRejection

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan menambahkan SaveMeeting(ctx context.Context, id string, meetingDate time.Time, trace string) error dan SaveRejectionResponse(ctx context.Context, id, response string, trace string) error. Implementasikan method Service.ScheduleMeeting untuk memvalidasi bahwa reviewer adalah manajer, status saat ini REJECTED, dan tanggal pembicaraan berada di antara tanggal penolakan dan 7 hari setelah penolakan. Implementasikan method Service.RespondRejection untuk memvalidasi bahwa aktor adalah karyawan pemohon, status saat ini REJECTED, dan panjang respons tidak melebihi 500 karakter.

**Alasan:** Menerapkan logika bisnis pemenuhan cabang-cabang paralel (C3, C4, C5) dan pengecekan guard sesuai ketentuan BPMN pada service layer sebelum disimpan ke database.

```go
func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, meetingDate time.Time) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.Status != domain.StatusRejected { return domain.ErrConflict }
	if req.DecidedAt == nil || meetingDate.Before(req.DecidedAt.Truncate(24*time.Hour)) {
		return domain.ErrMeetingBeforeReject
	}
	if meetingDate.After(req.DecidedAt.AddDate(0, 0, domain.MaxMeetingDaysAfterReject)) {
		return domain.ErrMeetingTooLate
	}
	return s.Store.SaveMeeting(ctx, requestID, meetingDate, domain.TraceScheduleMeeting)
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID, response string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusRejected { return domain.ErrConflict }
	response = strings.TrimSpace(response)
	if len([]rune(response)) > domain.MaxResponseLength { return domain.ErrResponseTooLong }
	return s.Store.SaveRejectionResponse(ctx, requestID, response, domain.TraceRespondRejection)
}
```

**Kriteria penerimaan:**

- ScheduleMeeting menolak aktor non-manajer dengan domain.ErrForbidden
- ScheduleMeeting menolak tanggal meeting lebih dari 7 hari setelah DecidedAt dengan domain.ErrMeetingTooLate
- RespondRejection menolak aktor selain pemilik permohonan dengan domain.ErrForbidden
- RespondRejection menolak respons lebih dari 500 karakter dengan domain.ErrResponseTooLong
- Kedua method menolak eksekusi jika status request bukan REJECTED

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route dan handler HTTP untuk penjadwalan pembicaraan dan tanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S4, S5

Menambahkan rute 'POST /api/v1/leave-requests/{id}/meeting' ke handler scheduleMeeting dan 'POST /api/v1/leave-requests/{id}/response' ke handler respondRejection di Handler.Register. Tambahkan struct input meetingInput dan responseInput serta mapping error domain ke status HTTP 400/403/409 di fungsi fail.

**Alasan:** Menyediakan endpoint RESTful bagi aktor atasan (C4) dan karyawan (C5) untuk menyelesaikan masing-masing cabang paralel pada blok penolakan.

```go
type meetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

type responseInput struct {
	Response string `json:"response"`
}

// Register handles routes registration
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/meeting", h.scheduleMeeting)
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/response", h.respondRejection)

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in meetingInput
	if !decode(w, r, &in) { return }
	t, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil { fail(w, r, application.ErrBadDate); return }
	if err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), t); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Meeting scheduled"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in responseInput
	if !decode(w, r, &in) { return }
	if err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in.Response); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Response submitted"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/meeting menerima JSON meetingDate dan mengembalikan 200 OK jika valid
- POST /api/v1/leave-requests/{id}/response menerima JSON response dan mengembalikan 200 OK jika valid
- Error domain diterjemahkan ke HTTP status code yang sesuai (400 untuk validasi, 403 untuk forbidden, 409 untuk conflict)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequest dan tambahkan fungsi client scheduleMeeting serta respondLeaveRejection

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S4, S5

Memperbarui interface LeaveRequest dengan field opsional meeting_date, rejection_response, response_at, dan status baru 'REJECTED_RESOLVED'. Menambahkan fungsi klien scheduleMeeting(actorId: string, id: string, meetingDate: string) dan respondLeaveRejection(actorId: string, id: string, response: string).

**Alasan:** Menyediakan fungsi pemanggilan API type-safe di frontend untuk memicu aksi cabang paralel penjadwalan pembicaraan dan pengiriman tanggapan.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED" | "REJECTED_RESOLVED";
  meeting_date?: string | null;
  rejection_response?: string | null;
  response_at?: string | null;
  // ... other existing fields
}

/** LV-005 Jadwalkan pembicaraan */
export function scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-006 Tanggapi penolakan */
export function respondLeaveRejection(actorId: string, id: string, response: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/response`, actorId, {
    method: "POST",
    body: JSON.stringify({ response }),
  });
}
```

**Kriteria penerimaan:**

- scheduleMeeting memanggil POST /api/v1/leave-requests/{id}/meeting dengan body { meetingDate }
- respondLeaveRejection memanggil POST /api/v1/leave-requests/{id}/response dengan body { response }
- Tipe LeaveRequest mendukung nilai status 'REJECTED_RESOLVED' dan field-field baru

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan status progres cabang paralel, form tanggapan, dan penjadwalan pembicaraan pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S6, S7

Memperbarui tampilan LeaveWorkspace: (1) Menampilkan panel progres untuk pengajuan berstatus REJECTED dengan status dari masing-masing cabang ('Catat penolakan cuti': Selesai, 'Jadwalkan pembicaraan': Selesai/Tertunda, 'Tanggapi penolakan': Selesai/Tertunda); (2) Jika user adalah Karyawan dan ada pengajuan REJECTED tanpa rejection_response, tampilkan LeaveRejectionResponseForm; (3) Jika user adalah Manajer dan ada pengajuan REJECTED tanpa meeting_date, tampilkan MeetingScheduleForm.

**Alasan:** Memenuhi checklist ui.progress (C3) dan mengintegrasikan form penjadwalan dan tanggapan di ruang kerja sesuai aktor yang sedang aktif.

```tsx
import { MeetingScheduleForm } from "./meeting-schedule-form";
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

// Di dalam render LeaveWorkspace:
{requests.filter(r => r.status === "REJECTED").map(req => (
  <div key={req.id} className="leave-card leave-progress-panel">
    <h3>Progres Penolakan Cuti ({req.days} hari)</h3>
    <ul className="leave-branch-list">
      <li>✓ Catat penolakan cuti: Selesai</li>
      <li>{req.meeting_date ? "✓" : "⏳"} Jadwalkan pembicaraan: {req.meeting_date ? `Selesai (${req.meeting_date})` : "Tertunda"}</li>
      <li>{req.rejection_response ? "✓" : "⏳"} Tanggapi penolakan: {req.rejection_response ? "Selesai" : "Tertunda"}</li>
    </ul>
    {manager && !req.meeting_date && (
      <MeetingScheduleForm actorId={actorId} request={req} onScheduled={reload} />
    )}
    {!manager && req.employeeId === actorId && !req.rejection_response && (
      <LeaveRejectionResponseForm actorId={actorId} request={req} onResponded={reload} />
    )}
  </div>
))}
```

**Kriteria penerimaan:**

- Pengajuan dengan status REJECTED menampilkan indikator progres untuk ketiga cabang paralel.
- Karyawan melihat LeaveRejectionResponseForm bila tanggapan belum diisi.
- Manajer melihat MeetingScheduleForm bila tanggal pertemuan belum dijadwalkan.
- Setelah aksi berhasil, fungsi reload dipanggil dan tampilan ter-refresh.

#### S9. Perbarui label status untuk mendukung status REJECTED_RESOLVED

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan label human-readable untuk status REJECTED_RESOLVED di Record STATUS_LABEL (misalnya 'Ditolak (Selesai)'). Hal ini memastikan tabel dan tampilan daftar cuti dapat memetakan status baru dari backend tanpa error rendering.

**Alasan:** Dengan adanya migrasi dan penambahan status REJECTED_RESOLVED ketika cabang paralel penolakan selesai, STATUS_LABEL harus mencakup nilai status baru sesuai konvensi status.ts.

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  REJECTED_RESOLVED: "Ditolak (Selesai)",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['REJECTED_RESOLVED'] mengembalikan label 'Ditolak (Selesai)'.
- Type checker TypeScript tidak menghasilkan error pada pemetaan status baru.

#### S10. Tampilkan informasi tanggal pembicaraan dan tanggapan karyawan pada daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tabel riwayat permintaan cuti untuk menampilkan tanggal pembicaraan (meeting_date) dan indikator atau teks tanggapan penolakan (rejection_response) bila permintaan berstatus REJECTED atau REJECTED_RESOLVED.

**Alasan:** Memenuhi checklist ui.status_label untuk C4 dan C5 agar karyawan dan manajer dapat melihat detail hasil eksekusi tugas paralel pada daftar permintaan cuti.

```tsx
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.meeting_date && (
    <div className="leave-extra-info">Jadwal: {r.meeting_date}</div>
  )}
  {r.rejection_response && (
    <div className="leave-extra-info">Tanggapan: {r.rejection_response}</div>
  )}
</td>
```

**Kriteria penerimaan:**

- Baris cuti yang memiliki meeting_date menampilkan teks tanggal pembicaraan.
- Baris cuti yang memiliki rejection_response menampilkan tanggapan penolakan.
- Status REJECTED_RESOLVED ter-render dengan label yang sesuai tanpa memicu runtime error.

#### S11. Buat formulir penjadwalan pembicaraan bagi atasan

**CREATE** `frontend/features/leave/meeting-schedule-form.tsx` · `MeetingScheduleForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen MeetingScheduleForm yang memanggil scheduleMeeting API. Komponen ini menerima actorId, request, dan callback onScheduled. Di dalamnya terdapat validasi tanggal pembicaraan maksimal 7 hari setelah penolakan (decidedAt) serta tidak boleh sebelum tanggal penolakan, sesuai aturan bisnis BPMN.

**Alasan:** Sesuai aktivitas baru 'Jadwalkan pembicaraan' (C4) dan checklist ui.screen, atasan membutuhkan formulir antarmuka untuk memilih dan mengirim tanggal pertemuan atas pengajuan cuti yang ditolak.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest, scheduleMeeting } from "@/lib/api";

interface MeetingScheduleFormProps {
  actorId: string;
  request: LeaveRequest;
  onScheduled: () => void;
}

export function MeetingScheduleForm({ actorId, request, onScheduled }: MeetingScheduleFormProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!meetingDate) return setError("Tanggal pembicaraan wajib diisi.");
    setLoading(true);
    try {
      await scheduleMeeting(actorId, request.id, meetingDate);
      onScheduled();
    } catch (err: any) {
      setError(err?.message || "Gagal menjadwalkan pembicaraan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-meeting-form" onSubmit={handleSubmit}>
      <h4>Jadwalkan Pembicaraan</h4>
      <input type="date" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Simpan Jadwal"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input tanggal dan tombol submit.
- Mengirimkan request ke endpoint penjadwalan melalui scheduleMeeting saat di-submit.
- Memanggil callback onScheduled ketika penjadwalan berhasil.

#### S12. Buat formulir pengiriman tanggapan penolakan bagi karyawan

**CREATE** `frontend/features/leave/leave-rejection-response-form.tsx` · `LeaveRejectionResponseForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen LeaveRejectionResponseForm yang memungkinkan karyawan menulis tanggapan penolakan (maksimal 500 karakter) dan memanggil respondLeaveRejection API. Dilengkapi penghitung sisa karakter dan penanganan error jika respons melebihi batas atau kosong.

**Alasan:** Sesuai aktivitas baru 'Tanggapi penolakan' (C5) dan checklist ui.screen, karyawan membutuhkan formulir untuk mengisi dan mengirim tanggapan atas alasan penolakan cuti.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest, respondLeaveRejection } from "@/lib/api";

interface LeaveRejectionResponseFormProps {
  actorId: string;
  request: LeaveRequest;
  onResponded: () => void;
}

export function LeaveRejectionResponseForm({ actorId, request, onResponded }: LeaveRejectionResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!response.trim()) return setError("Tanggapan wajib diisi.");
    if (response.length > 500) return setError("Tanggapan maksimal 500 karakter.");
    setLoading(true);
    try {
      await respondLeaveRejection(actorId, request.id, response);
      onResponded();
    } catch (err: any) {
      setError(err?.message || "Gagal mengirim tanggapan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-response-form" onSubmit={handleSubmit}>
      <h3>Tanggapi Penolakan Cuti</h3>
      <p className="leave-muted">Catatan Penolakan: {request.reviewNote}</p>
      <textarea maxLength={500} rows={3} value={response} onChange={(e) => setResponse(e.target.value)} placeholder="Tuliskan tanggapan Anda..." required />
      <div className="leave-response-form__footer">
        <small>{500 - response.length} karakter tersisa</small>
        <button type="submit" disabled={loading}>{loading ? "Mengirim..." : "Kirim Tanggapan"}</button>
      </div>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter.
- Mengirimkan payload ke respondLeaveRejection saat form disubmit.
- Menjalankan callback onResponded saat pengiriman berhasil.

#### S13. Tambahkan class CSS untuk form penjadwalan pembicaraan, form tanggapan, dan panel progres paralel

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 100%

Bergantung pada: S8, S9, S10, S11, S12

Menambahkan styling CSS untuk `.leave-progress-panel`, `.leave-branch-list`, `.leave-meeting-form`, `.leave-response-form`, `.leave-response-form__footer`, dan `.leave-extra-info` dengan memanfaatkan custom properties seperti `--space`, `--radius`, `--color-line`, dan `--color-ink-muted` yang sudah ada.

**Alasan:** Memenuhi checklist style.screen untuk C4 dan C5 agar tampilan form dan progres konsisten dengan gaya desain antarmuka aplikasi cuti.

```css
.leave-progress-panel {
  margin-bottom: var(--space);
  border-left: 4px solid var(--color-rejected);
}
.leave-branch-list {
  list-style: none;
  padding: 0;
  margin: 12px 0;
  font-size: 0.875rem;
}
.leave-meeting-form,
.leave-response-form {
  margin-top: var(--space);
  display: grid;
  gap: 12px;
}
.leave-response-form__footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.leave-extra-info {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

**Kriteria penerimaan:**

- Class CSS .leave-progress-panel, .leave-branch-list, .leave-meeting-form, dan .leave-response-form diterapkan dengan rapi tanpa merusak tata letak lainnya.
- Tampilan form tanggapan dan jadwal pertemuan responsif dan serasi dengan token desain global.

### Tests

#### S14. Perbarui unit test service untuk alur penolakan paralel, penjadwalan pembicaraan, dan tanggapan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S13

Menambahkan test case pada backend/internal/leave/application/service_test.go: (1) Menguji bahwa penolakan meninggalkan status REJECTED dengan trace LV-004; (2) Menambahkan TestScheduleMeeting untuk memverifikasi permission check (hanya manager), validasi rentang tanggal meeting (tidak boleh sebelum penolakan dan maksimal 7 hari setelah penolakan), serta conflict jika status bukan REJECTED; (3) Menambahkan TestRespondRejection untuk menguji otorisasi (hanya pemohon cuti), validasi panjang tanggapan maksimal 500 karakter, status bukan REJECTED ditolak, dan pencatatan trace LV-006.

**Alasan:** Sesuai keputusan analis untuk C3, C4, dan C5, serta checklist test.branches dan test.flow, service unit test harus mencakup pengujian kedua cabang pilihan (approve dan reject), aturan batas 7 hari penjadwalan pembicaraan, dan batas 500 karakter tanggapan penolakan.

```go
func TestScheduleMeeting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	decided, _ := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionReject, "Kurang personil")

	// Non-manager refused
	err := svc.ScheduleMeeting(context.Background(), "e-rina", decided.ID, time.Now().AddDate(0, 0, 2))
	if !errors.Is(err, domain.ErrForbidden) { t.Fatalf("want ErrForbidden, got %v", err) }

	// Too late (>7 days)
	err = svc.ScheduleMeeting(context.Background(), "e-budi", decided.ID, decided.DecidedAt.AddDate(0, 0, 8))
	if !errors.Is(err, domain.ErrMeetingTooLate) { t.Fatalf("want ErrMeetingTooLate, got %v", err) }

	// Valid schedule
	err = svc.ScheduleMeeting(context.Background(), "e-budi", decided.ID, decided.DecidedAt.AddDate(0, 0, 3))
	if err != nil { t.Fatalf("unexpected error: %v", err) }
}

func TestRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	decided, _ := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionReject, "Alasan")

	// Other employee refused
	err := svc.RespondRejection(context.Background(), "e-dimas", decided.ID, "Tanggapan")
	if !errors.Is(err, domain.ErrForbidden) { t.Fatalf("want ErrForbidden, got %v", err) }

	// Response too long > 500 chars
	err = svc.RespondRejection(context.Background(), "e-rina", decided.ID, strings.Repeat("a", 501))
	if !errors.Is(err, domain.ErrResponseTooLong) { t.Fatalf("want ErrResponseTooLong, got %v", err) }

	// Success
	err = svc.RespondRejection(context.Background(), "e-rina", decided.ID, "Baik pak, dimengerti")
	if err != nil { t.Fatalf("unexpected error: %v", err) }
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status REJECTED dan trace LV-004 pada penolakan cuti.
- TestScheduleMeeting memastikan aktor bukan manajer ditolak dengan ErrForbidden, tanggal lebih dari 7 hari ditolak dengan ErrMeetingTooLate, dan tanggal valid berhasil disimpan.
- TestRespondRejection memastikan aktor bukan pemilik permintaan ditolak dengan ErrForbidden, tanggapan lebih dari 500 karakter ditolak dengan ErrResponseTooLong, dan input valid berhasil disimpan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S15. Perbarui unit test handler untuk penolakan cuti dan endpoint penjadwalan serta tanggapan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S13

Memperbarui TestRejectWithoutANoteIsRefused pada backend/internal/leave/adapter/http/handler_test.go untuk memastikan penolakan tetap memerlukan catatan saat masuk ke struktur cabang penolakan paralel, serta menambahkan pengujian TestScheduleMeetingHandler dan TestRespondRejectionHandler untuk memverifikasi endpoint POST /api/v1/leave-requests/{id}/meeting dan POST /api/v1/leave-requests/{id}/response mengembalikan HTTP 200 saat payload valid dan HTTP 400/403/409/422 saat payload tidak valid atau aktor tidak berhak.

**Alasan:** Sesuai keputusan analis untuk C3 dan C5 serta checklist test.existing dan test.flow, handler test harus memverifikasi bahwa endpoint HTTP baru merespons sesuai spesifikasi dan penolakan yang menuju stack paralel tetap mempertahankan penegakan catatan penolakan.

```go
func TestScheduleMeetingHandler(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal padat"}`)

	// Sukses jadwal pembicaraan oleh manajer
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"2026-11-22"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
}

func TestRespondRejectionHandler(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal padat"}`)

	// Non-owner mencoba merespons
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-dimas", `{"response":"Ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Pemilik mengajukan tanggapan valid
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/response", "e-rina", `{"response":"Baik pak"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestRejectWithoutANoteIsRefused memverifikasi kode 422 NOTE_REQUIRED saat review reject tanpa note.
- POST /api/v1/leave-requests/{id}/meeting mengembalikan 200 OK untuk manajer dan tanggal valid.
- POST /api/v1/leave-requests/{id}/response mengembalikan 403 FORBIDDEN jika bukan karyawan pemohon, dan 200 OK untuk respon valid dari pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S16. Perbarui unit test LeaveReviewPanel untuk menyertakan penolakan dengan catatan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S8

Menambahkan test case pada frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi bahwa manajer dapat menolak permintaan cuti dengan memberikan catatan alasan penolakan, memanggil rejectLeaveRequest API dengan argumen yang benar, dan memicu callback onDecided.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.ui, LeaveReviewPanel diuji perilakunya saat melakukan transisi ke cabang penolakan yang mengarah ke parallel stack.

```tsx
it("rejects with a required note", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  const noteInput = screen.getByPlaceholderText(/alasan penolakan/i);
  await userEvent.type(noteInput, "Tim sedang kurang orang");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Tim sedang kurang orang");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memanggil rejectLeaveRequest dengan actorId, id permintaan, dan teks catatan penolakan yang diinputkan pengguna.
- onDecided dipanggil setelah penolakan berhasil dikirim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S17. Buat unit test komponen MeetingScheduleForm

**CREATE** `frontend/features/leave/meeting-schedule-form.test.tsx` · `MeetingScheduleFormTest` · disimpulkan · 95%

Bergantung pada: S13

Membuat pengujian frontend pada frontend/features/leave/meeting-schedule-form.test.tsx untuk komponen MeetingScheduleForm: (1) Render formulir dengan input date; (2) Pengiriman berhasil memanggil api.scheduleMeeting dengan actorId, request.id, dan tanggal; (3) Menampilkan pesan error saat input kosong atau jika API melempar error.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.ui, komponen form penjadwalan pembicaraan harus memiliki test yang memverifikasi input kontrol, pemanggilan API, dan penanganan error.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MeetingScheduleForm } from "./meeting-schedule-form";

const baseRequest: api.LeaveRequest = {
  id: "r1",
  employee_id: "e-rina",
  status: "REJECTED",
  reviewNote: "Kurang staf",
};

afterEach(() => vi.restoreAllMocks());

describe("MeetingScheduleForm", () => {
  it("submits the scheduled meeting date to the API", async () => {
    const schedule = vi.spyOn(api, "scheduleMeeting").mockResolvedValue({ message: "Meeting scheduled" });
    const onScheduled = vi.fn();
    render(<MeetingScheduleForm actorId="e-budi" request={baseRequest} onScheduled={onScheduled} />);

    const dateInput = screen.getByRole("textbox", { hidden: true }) || screen.getByLabelText(/tanggal/i) || screen.getByDisplayValue("");
    await userEvent.type(dateInput, "2026-11-20");
    await userEvent.click(screen.getByRole("button", { name: /simpan jadwal/i }));

    expect(schedule).toHaveBeenCalledWith("e-budi", "r1", "2026-11-20");
    expect(onScheduled).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender formulir penjadwalan pembicaraan dengan tombol Simpan Jadwal.
- Pemanggilan scheduleMeeting dilakukan dengan parameter yang sesuai saat formulir disubmit.
- Callback onScheduled dipanggil setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S18. Buat unit test komponen LeaveRejectionResponseForm

**CREATE** `frontend/features/leave/leave-rejection-response-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat pengujian frontend pada frontend/features/leave/leave-rejection-response-form.test.tsx untuk komponen LeaveRejectionResponseForm: (1) Render formulir dengan catatan penolakan dan textarea tanggapan; (2) Memvalidasi batas input tanggapan (maksimal 500 karakter dan tidak boleh kosong); (3) Pemanggilan fungsi api.respondLeaveRejection dan callback onResponded saat berhasil submit.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.ui, komponen form tanggapan penolakan harus diuji perilakunya terhadap validasi masukan lokal dan pemanggilan fungsi API klien.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveRejectionResponseForm } from "./leave-rejection-response-form";

const req: api.LeaveRequest = {
  id: "r1",
  employee_id: "e-rina",
  status: "REJECTED",
  reviewNote: "Proyek rilis",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveRejectionResponseForm", () => {
  it("submits response text and triggers onResponded callback", async () => {
    const respond = vi.spyOn(api, "respondLeaveRejection").mockResolvedValue({ message: "Response submitted" });
    const onResponded = vi.fn();
    render(<LeaveRejectionResponseForm actorId="e-rina" request={req} onResponded={onResponded} />);

    expect(screen.getByText(/Proyek rilis/i)).toBeInTheDocument();
    const textarea = screen.getByPlaceholderText(/tuliskan tanggapan anda/i);
    await userEvent.type(textarea, "Siap, saya pahami kondisinya.");
    await userEvent.click(screen.getByRole("button", { name: /kirim tanggapan/i }));

    expect(respond).toHaveBeenCalledWith("e-rina", "r1", "Siap, saya pahami kondisinya.");
    expect(onResponded).toHaveBeenCalled();
  });

  it("shows validation error when submitting blank response", async () => {
    render(<LeaveRejectionResponseForm actorId="e-rina" request={req} onResponded={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /kirim tanggapan/i }));
    expect(screen.getByText("Tanggapan wajib diisi.")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan teks reviewNote dari atasan di dalam form tanggapan.
- Menolak pengiriman tanggapan kosong dengan pesan 'Tanggapan wajib diisi.' tanpa memanggil API.
- Memanggil respondLeaveRejection dengan teks tanggapan yang valid dan memanggil callback onResponded.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Logika guard dan validasi transisi untuk penolakan ('Ditolak') sudah diimplementasikan di domain.Decide dengan memeriksa status SUBMITTED, peran manajer, bukan peninjauan diri sendiri, dan kewajiban menyertakan catatan penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Komponen UI LeaveReviewPanel dan ReviewItem sudah memiliki aksi dan opsi penolakan cuti beserta pengisian catatan penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Endpoint dan handler API untuk penolakan cuti sudah ada di backend/internal/leave/adapter/http/handler.go (POST /api/v1/leave-requests/{id}/reject) menggunakan nilai domain.DecisionReject.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika use case dan domain untuk cabang penolakan sudah sepenuhnya ada di domain.Decide dan Service.Review, menangani transisi ke StatusRejected dan pencatatan trace LV-004.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan sudah tercakup secara menyeluruh di unit test handler (TestDecidingTwiceIsAConflict) dan service test (TestReviewRecordsTheBranchTask).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.ui`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S8, S12)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S18)

## Asumsi

- Perubahan alur C1 menghubungkan cabang 'Ditolak' ke blok paralel/stack lanjutan (C2, C3, C4, C5), tetapi pada tingkat keputusan 'Tinjau permintaan cuti' itu sendiri, outcome penolakan beserta validasinya sudah tersedia dan ditangani di kode eksisting.
- Pencatatan penolakan cuti ('Catat penolakan cuti') diselesaikan secara otomatis oleh sistem saat penolakan diproses, sedangkan 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' diselesaikan secara terpisah oleh Atasan dan Karyawan.
- Tanggal penolakan yang menjadi acuan batas 7 hari dihitung dari kolom decided_at pada leave_requests saat penolakan dicatat.
- Hanya atasan yang menolak permintaan (reviewer) atau atasan yang berwenang yang dapat menjadwalkan pembicaraan tersebut.
- Pengisian tanggapan penolakan hanya dapat dilakukan satu kali oleh karyawan yang bersangkutan untuk permintaan cuti yang ditolak.
- Kolom rejection_response pada tabel leave_requests bernilai default kosong atau NULL sampai karyawan mengirimkan tanggapan.

## Risiko

- Apakah penjadwalan pembicaraan dan pengisian tanggapan karyawan memiliki batasan urutan eksekusi satu sama lain, atau keduanya sepenuhnya independen dan dapat diselesaikan dalam urutan mana pun?
- Apakah 'Lihat keputusan cuti' dapat diakses oleh karyawan segera setelah penolakan dicatat, atau harus menunggu hingga kedua cabang paralel (Jadwalkan pembicaraan dan Tanggapi penolakan) selesai?
- Apakah karyawan diperbolehkan mengosongkan tanggapan penolakan (string kosong/hanya whitespace), atau wajib ada teks minimal?
- Apakah pembicaraan yang sudah dijadwalkan oleh atasan dapat diubah/dijadwalkan ulang (reschedule) sebelum karyawan menanggapi?
- Apakah tanggal pembicaraan (meeting_date) dapat diubah kembali oleh manajer setelah dijadwalkan sebelum status berubah menjadi REJECTED_RESOLVED?
- Apakah karyawan dapat menyunting tanggapan penolakan (rejection_response) setelah diserahkan jika kasus masih berstatus REJECTED?
- Jika batas 7 hari penjadwalan pembicaraan dihitung berdasarkan hari kalender vs hari kerja belum didefinisikan secara tegas di BPMN, implementasi saat ini menggunakan penambahan hari kalender (AddDate(0, 0, 7)).
- Kondisi perlombaan (race condition) ketika atasan menjadwalkan pembicaraan dan karyawan mengirimkan tanggapan secara bersamaan pada pengajuan yang sama dapat menyebabkan inkonsistensi penentuan status REJECTED_RESOLVED jika tidak ditangani dengan locking transaksi di database.

## Temuan reviewer lain

- **medium** (S3, S5): Pada S3, pembaruan status ke 'REJECTED_RESOLVED' hanya dieksekusi di dalam SaveRejectionResponse. Karena cabang 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' berjalan paralel dan tidak ditentukan urutannya, atasan bisa saja menjadwalkan pembicaraan setelah karyawan menanggapi penolakan. SaveMeetingSchedule juga harus memeriksa kelengkapan kedua cabang dan memperbarui status ke REJECTED_RESOLVED jika tanggapan sudah ada.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- evidence: id was never given (`frontend/features/leave/status.ts:1-16`)
- evidence: id was never given (`frontend/features/leave/leave-list.tsx:10-47`)
- evidence: id was never given (`frontend/features/leave/status.ts:1-16`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:38-77`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:38-77`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)
- evidence: id was never given (`frontend/app/globals.css:1-40`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 98582 tokens · 110 s
