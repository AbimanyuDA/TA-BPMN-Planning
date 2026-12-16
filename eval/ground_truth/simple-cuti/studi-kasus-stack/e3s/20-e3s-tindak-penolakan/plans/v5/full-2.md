# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:31 UTC

## Ringkasan

Rencana ini mengimplementasikan blok paralel XOR-AND pada proses penolakan cuti. Saat atasan menolak cuti, status pengajuan diubah menjadi REJECTED_PENDING dan alur bercabang ke pencatatan penolakan, penjadwalan pembicaraan oleh atasan (maksimal 7 hari), serta tanggapan penolakan oleh karyawan (maksimal 500 karakter). Setelah kedua cabang tugas selesai dilakukan, pengajuan bertransisi menjadi REJECTED.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat penolakan cuti", "Jadwalkan pembicaraan", "Tanggapi penolakan"). · τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT
- `ACTIVITY_ADDED:LV-029`: Added "Jadwalkan pembicaraan" (Atasan).
- `ACTIVITY_ADDED:LV-031`: Added "Tanggapi penolakan" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal pembicaraan boleh dijadwalkan sebelum atau di hari yang sama dengan tanggal penolakan, dan apakah hari libur/akhir pekan memengaruhi batas 7 hari tersebut?
- **Perlu dikonfirmasi**: Apakah tanggapan karyawan wajib diisi sebelum permohonan cuti dianggap selesai pada join parallel R2, atau bersifat opsional dengan batas waktu tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `STACK_FORMED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10 | S15, S16, S17 |
| Jadwalkan pembicaraan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S12, S14 | S15, S16, S18 |
| Tanggapi penolakan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S12, S13, S14 | S15, S16, S19 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk alur blok paralel penolakan cuti

**CREATE** `backend/migrations/000003_add_rejection_parallel_block.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Menambahkan status 'REJECTED_PENDING' pada CHECK constraint tabel leave_requests, serta membuat tabel 'meeting_schedules' dan 'rejection_responses' dengan foreign key cascade ke leave_requests. Juga memperbarui aturan CHECK penolakan cuti agar catatan wajib diisi ketika status bernilai 'REJECTED_PENDING' maupun 'REJECTED'.

**Alasan:** Sesuai BPMN blok paralel XOR-AND penolakan, permintaan cuti membutuhkan status antara REJECTED_PENDING sebelum diselesaikan ke REJECTED, serta penyimpanan relasional untuk data tanggal pembicaraan (maksimal 7 hari) dan tanggapan karyawan (maksimal 500 karakter).

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED_PENDING', 'REJECTED'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_check1;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_rejection_note_check
    CHECK ((status NOT IN ('REJECTED_PENDING', 'REJECTED')) OR review_note <> '');

CREATE TABLE meeting_schedules (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    manager_id TEXT NOT NULL REFERENCES employees (id),
    meeting_date TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE rejection_responses (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    response TEXT NOT NULL CHECK (char_length(response) BETWEEN 1 AND 500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Status 'REJECTED_PENDING' berhasil dimasukkan ke tabel leave_requests tanpa error constraint violation
- Tabel meeting_schedules dan rejection_responses terbentuk lengkap dengan relasi foreign key ke leave_requests dan employees
- Constraint panjang respon 1 sampai 500 karakter pada rejection_responses aktif

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk skema blok paralel penolakan cuti

**CREATE** `backend/migrations/000003_add_rejection_parallel_block.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Menghapus tabel rejection_responses dan meeting_schedules, serta mengembalikan constraint status leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap migrasi up di backend/migrations wajib memiliki file down yang ekuivalen untuk menjaga konsistensi pengelolaan skema database.

```sql
DROP TABLE IF EXISTS rejection_responses;
DROP TABLE IF EXISTS meeting_schedules;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_rejection_note_check;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_check1
    CHECK (status <> 'REJECTED' OR review_note <> '');
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan tanpa error sintaks
- Tabel rejection_responses dan meeting_schedules terhapus bersih setelah rollback

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan SaveRejectionResponse, validasi transisi state, dan sinkronisasi blok paralel di Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S1, S2

Menambahkan method SaveRejectionResponse dan helper checkAndTransitionIfComplete pada struct Store. Menyimpan respon karyawan (maks 500 karakter) ke tabel rejection_responses dalam transaksi dengan validasi status REJECTED_PENDING. Mencatat event ke leave_events dengan trace domain.TraceRespondRejection (LV-030). Kemudian mengecek apakah cabang meeting_schedules juga sudah ada; jika kedua cabang terpenuhi, memperbarui status leave_requests dari REJECTED_PENDING menjadi REJECTED serta mencatat event transisi final.

**Alasan:** Memenuhi checklist state.transition untuk aktivitas baru LV-030/LV-031 ('Tanggapi penolakan') serta checklist state.sync_all untuk menyinkronkan penyelesaian seluruh cabang paralel menuju status REJECTED.

```go
func (s Store) SaveRejectionResponse(ctx context.Context, reqID, empID, response, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var status string
		err := tx.QueryRow(ctx, `SELECT status FROM leave_requests WHERE id::text = $1 FOR UPDATE`, reqID).Scan(&status)
		if err != nil {
			return domain.ErrNotFound
		}
		if status != string(domain.StatusRejectedPending) {
			return domain.ErrParallelBranchClosed
		}
		_, err = tx.Exec(ctx, `
INSERT INTO rejection_responses (request_id, employee_id, response, created_at)
VALUES ($1::uuid, $2, $3, NOW())`, reqID, empID, response)
		if err != nil {
			return fmt.Errorf("insert rejection response: %w", err)
		}
		if err := event(ctx, tx, reqID, empID, trace, status, map[string]any{"response": response}); err != nil {
			return err
		}
		return s.checkAndTransitionIfComplete(ctx, tx, reqID)
	})
}

func (s Store) checkAndTransitionIfComplete(ctx context.Context, tx pgx.Tx, reqID string) error {
	var hasMeeting, hasResponse bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM meeting_schedules WHERE request_id::text = $1)`, reqID).Scan(&hasMeeting)
	if err != nil { return err }
	err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM rejection_responses WHERE request_id::text = $1)`, reqID).Scan(&hasResponse)
	if err != nil { return err }

	if hasMeeting && hasResponse {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'REJECTED' WHERE id::text = $1 AND status = 'REJECTED_PENDING'`, reqID)
		if err != nil { return err }
		return event(ctx, tx, reqID, "system", "LV-031", string(domain.StatusRejected), nil)
	}
	return nil
}
```

**Kriteria penerimaan:**

- Respon karyawan berhasil disimpan dan event tersimpan di leave_events
- Status berpindah dari REJECTED_PENDING menjadi REJECTED seketika kedua cabang (meeting dan response) sudah terisi
- Pengajuan dengan cabang yang belum lengkap tetap berada di status REJECTED_PENDING

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveMeetingSchedule dan validasi state guard di PostgreSQL adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan method SaveMeetingSchedule pada Postgres Store untuk menyimpan jadwal pembicaraan (meeting_date) dari atasan. Mengecek apakah status permintaan cuti berada dalam status REJECTED_PENDING dan memastikan belum ada jadwal pembicaraan sebelumnya. Mencatat leave_events dengan trace domain.TraceScheduleMeeting (LV-029). Memanggil internal helper checkAndTransitionIfComplete dalam transaksi yang sama untuk menutup blok paralel jika cabang tanggapan karyawan juga sudah selesai.

**Alasan:** Memenuhi checklist state.transition untuk aktivitas baru LV-029 ('Jadwalkan pembicaraan') di mana status dokumen saat ini harus REJECTED_PENDING dan akan bertransisi ke status REJECTED jika seluruh cabang sinkronisasi paralel terpenuhi.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, reqID, managerID string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var status string
		err := tx.QueryRow(ctx, `SELECT status FROM leave_requests WHERE id::text = $1 FOR UPDATE`, reqID).Scan(&status)
		if err != nil {
			return domain.ErrNotFound
		}
		if status != string(domain.StatusRejectedPending) {
			return domain.ErrParallelBranchClosed
		}
		_, err = tx.Exec(ctx, `
INSERT INTO meeting_schedules (request_id, manager_id, meeting_date, created_at)
VALUES ($1::uuid, $2, $3, NOW())`, reqID, managerID, meetingDate)
		if err != nil {
			return fmt.Errorf("insert meeting schedule: %w", err)
		}
		if err := event(ctx, tx, reqID, managerID, trace, status, map[string]any{"meetingDate": meetingDate}); err != nil {
			return err
		}
		return s.checkAndTransitionIfComplete(ctx, tx, reqID)
	})
}
```

**Kriteria penerimaan:**

- Menyimpan jadwal pembicaraan ke tabel meeting_schedules hanya jika status permintaan adalah REJECTED_PENDING
- Menolak transaksi jika status pengajuan bukan REJECTED_PENDING
- Mencatat riwayat event ke leave_events dengan trace domain.TraceScheduleMeeting

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui status dan aturan domain untuk blok paralel penolakan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S3, S4

Tambahkan konstanta status StatusRejectedPending ('REJECTED_PENDING'), konstanta trace TraceScheduleMeeting ('LV-029') dan TraceRespondRejection ('LV-030'). Perbarui fungsi domain.Decide agar saat decision bernilai DecisionReject, status permintaan diubah menjadi StatusRejectedPending (bukan langsung StatusRejected) untuk menunggu penyelesaian blok paralel. Tambahkan method ScheduleMeeting dan RespondRejection pada domain model untuk memvalidasi aktor, aturan waktu 7 hari, dan batas karakter tanggapan.

**Alasan:** Sesuai perubahan C3, penolakan cuti membentuk stack paralel (XOR-AND) di mana sistem mencatat penolakan dan menunggu dua aktivitas berikutnya (Jadwalkan pembicaraan oleh atasan dan Tanggapi penolakan oleh karyawan) sebelum status penolakan ditutup secara penuh ke status REJECTED.

```go
const (
	StatusRejectedPending Status = "REJECTED_PENDING"
	TraceScheduleMeeting         = "LV-029"
	TraceRespondRejection        = "LV-030"
)

var (
	ErrMeetingTooLate       = errors.New("meeting must be scheduled within 7 days of rejection")
	ErrResponseEmpty        = errors.New("response is required")
	ErrResponseTooLong      = errors.New("response exceeds 500 characters")
	ErrParallelBranchClosed = errors.New("request is not awaiting parallel steps")
)

func (req LeaveRequest) ValidateScheduleMeeting(actor Employee, meetingDate time.Time) error {
	if actor.Role != RoleManager || actor.ID != req.ReviewerID {
		return ErrForbidden
	}
	if req.Status != StatusRejectedPending {
		return ErrParallelBranchClosed
	}
	if req.DecidedAt == nil || meetingDate.After(req.DecidedAt.Add(7*24*time.Hour)) || meetingDate.Before(*req.DecidedAt) {
		return ErrMeetingTooLate
	}
	return nil
}

func (req LeaveRequest) ValidateRespondRejection(actor Employee, response string) error {
	if actor.Role != RoleEmployee || actor.ID != req.EmployeeID {
		return ErrForbidden
	}
	if req.Status != StatusRejectedPending {
		return ErrParallelBranchClosed
	}
	trimmed := strings.TrimSpace(response)
	if trimmed == "" {
		return ErrResponseEmpty
	}
	if len([]rune(trimmed)) > 500 {
		return ErrResponseTooLong
	}
	return nil
}
```

**Kriteria penerimaan:**

- domain.Decide dengan DecisionReject menghasilkan status StatusRejectedPending
- ValidateScheduleMeeting menolak jika aktor bukan manajer pemeriksa atau tanggal meeting lebih dari 7 hari setelah DecidedAt
- ValidateRespondRejection menolak jika aktor bukan pemohon atau isi tanggapan kosong atau melebihi 500 karakter

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Implementasikan usecase ScheduleMeeting dan RespondRejection serta kelola sinkronisasi blok paralel

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S3, S4

Tambahkan method ScheduleMeeting(ctx, actorID, requestID, meetingDate) dan RespondRejection(ctx, actorID, requestID, response) pada struct Service. Perbarui antarmuka Store agar menyediakan method SaveMeetingSchedule, SaveRejectionResponse, dan CheckAndCompleteParallelRejection. Setelah setiap aksi pada cabang paralel disimpan, panggil pengecekan apakah kedua cabang (meeting dan response) telah terpenuhi; jika sudah, perbarui status pengajuan menjadi StatusRejected.

**Alasan:** Sesuai C3 (usecase.complete_each, usecase.guard) dan C4, C5 (usecase.handler), setiap cabang pada blok paralel dieksekusi secara independen dan mengalirkan status ke REJECTED saat seluruh cabang paralel selesai.

```go
func (s Service) ScheduleMeeting(ctx context.Context, actorID, requestID string, meetingDate time.Time) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if err := req.ValidateScheduleMeeting(actor, meetingDate); err != nil {
		return err
	}
	return s.Store.SaveMeetingSchedule(ctx, requestID, actor.ID, meetingDate, domain.TraceScheduleMeeting)
}

func (s Service) RespondRejection(ctx context.Context, actorID, requestID, response string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if err := req.ValidateRespondRejection(actor, response); err != nil {
		return err
	}
	return s.Store.SaveRejectionResponse(ctx, requestID, actor.ID, response, domain.TraceRespondRejection)
}
```

**Kriteria penerimaan:**

- ScheduleMeeting memvalidasi aktor atasan dan waktu meeting <= 7 hari lalu memanggil Store.SaveMeetingSchedule
- RespondRejection memvalidasi aktor karyawan dan batas karakter lalu memanggil Store.SaveRejectionResponse
- Menyelesaikan kedua cabang paralel memperbarui status cuti menjadi REJECTED

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:75-92` (baseline)

#### S7. Daftarkan route HTTP untuk penjadwalan pembicaraan dan penanggapan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Tambahkan route 'POST /api/v1/leave-requests/{id}/meeting' dan 'POST /api/v1/leave-requests/{id}/response' pada Handler.Register. Implementasikan method scheduleMeeting dan respondRejection untuk membaca request body, memanggil service application yang sesuai, serta mengembalikan response HTTP atau error mapping yang tepat.

**Alasan:** Sesuai keputusan arsitektur C3 (api.parallel), C4 (api.endpoint, api.errors), dan C5 (api.endpoint, api.errors), setiap aktivitas dalam blok paralel membutuhkan endpoint tersendiri.

```go
type meetingInput struct {
	MeetingDate string `json:"meetingDate"`
}

type responseInput struct {
	Response string `json:"response"`
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in meetingInput
	if !decode(w, r, &in) {
		return
	}
	t, err := time.Parse(time.RFC3339, in.MeetingDate)
	if err != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	if err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), t); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Meeting scheduled"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in responseInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in.Response); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Response recorded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/meeting berhasil menyimpan jadwal pembicaraan
- POST /api/v1/leave-requests/{id}/response berhasil menyimpan tanggapan karyawan
- Mengembalikan status HTTP 400 jika format tanggal atau karakter tanggapan tidak valid, serta HTTP 403 jika aktor tidak berwenang

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S8. Tambahkan fungsi client API frontend untuk penjadwalan pembicaraan dan tanggapan penolakan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S5, S6

Tambahkan method scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<void> dan respondToRejection(actorId: string, id: string, response: string): Promise<void> pada frontend client untuk memanggil endpoint Go API.

**Alasan:** Sesuai C3, C4, dan C5 (api.client), UI frontend membutuhkan fungsi pemanggilan API untuk menjalankan tugas interaktif pada masing-masing cabang paralel penolakan cuti.

```tsx
/** LV-029 Jadwalkan pembicaraan (Atasan) */
export function scheduleMeeting(actorId: string, id: string, meetingDate: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/meeting`, actorId, {
    method: "POST",
    body: JSON.stringify({ meetingDate }),
  });
}

/** LV-030 Tanggapi penolakan (Karyawan) */
export function respondToRejection(actorId: string, id: string, response: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/response`, actorId, {
    method: "POST",
    body: JSON.stringify({ response }),
  });
}
```

**Kriteria penerimaan:**

- scheduleMeeting mengirimkan request POST ke /leave-requests/{id}/meeting dengan header X-Actor-Id dan body JSON meetingDate
- respondToRejection mengirimkan request POST ke /leave-requests/{id}/response dengan header X-Actor-Id dan body JSON response

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Perbarui label status untuk status penolakan paralel REJECTED_PENDING

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Tambahkan pemetaan label status REJECTED_PENDING pada STATUS_LABEL menjadi 'Menunggu Proses Penolakan' agar status baru yang dihasilkan oleh migrasi skema dan domain dapat ditampilkan dengan baik pada seluruh tabel dan antarmuka.

**Alasan:** Dengan penambahan status REJECTED_PENDING pada constraint status database dan domain Go, frontend memerlukan definisi label agar tidak menimbulkan error saat menampilkan status pengajuan cuti.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED_PENDING: "Menunggu Proses Penolakan",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memetakan 'REJECTED_PENDING' ke teks 'Menunggu Proses Penolakan'
- Komponen yang menggunakan STATUS_LABEL tidak mengalami type error saat status bernilai REJECTED_PENDING

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Tampilkan indikator progres cabang paralel penolakan pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk mengelola state pembukaan dialog penjadwalan pembicaraan (LeaveScheduleDialog) bagi atasan dan dialog tanggapan penolakan (RejectionResponseForm) bagi karyawan saat pengajuan berstatus REJECTED_PENDING, serta memicu reload permintaan ketika aksi selesai.

**Alasan:** Sesuai C3 [ui.progress], aktor perlu melihat status cabang paralel penolakan yang masih terbuka atau sudah selesai, serta memicu aksi yang bersangkutan.

```tsx
import { LeaveScheduleDialog } from "./leave-schedule-dialog";
import { RejectionResponseForm } from "./rejection-response-form";

// di dalam LeaveWorkspace:
const [schedulingId, setSchedulingId] = useState<string | null>(null);
const [respondingId, setRespondingId] = useState<string | null>(null);

const activeSchedulingReq = requests.find((r) => r.id === schedulingId);

// Render dialog di akhir komponen:
{schedulingId && activeSchedulingReq && (
  <LeaveScheduleDialog
    actorId={actorId}
    requestId={schedulingId}
    decidedAt={activeSchedulingReq.decidedAt || new Date().toISOString()}
    onScheduled={() => { setSchedulingId(null); reload(); }}
    onClose={() => setSchedulingId(null)}
  />
)}
{respondingId && (
  <RejectionResponseForm
    actorId={actorId}
    requestId={respondingId}
    onSubmitted={() => { setRespondingId(null); reload(); }}
    onCancel={() => setRespondingId(null)}
  />
)}
```

**Kriteria penerimaan:**

- LeaveWorkspace merender LeaveScheduleDialog ketika Atasan memilih pengajuan berstatus REJECTED_PENDING
- LeaveWorkspace merender RejectionResponseForm ketika Karyawan memilih pengajuan berstatus REJECTED_PENDING
- Panggilan reload dieksekusi setelah aksi pada dialog sukses dituntaskan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat dialog penjadwalan pembicaraan untuk atasan

**CREATE** `frontend/features/leave/leave-schedule-dialog.tsx` · `LeaveScheduleDialog` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen formulir modal/dialog LeaveScheduleDialog bagi Atasan untuk memasukkan tanggal pembicaraan (meetingDate). Validasi batas maksimal 7 hari setelah tanggal penolakan (decidedAt) serta tidak boleh mendahului tanggal penolakan. Menggunakan fungsi scheduleMeeting dari frontend/lib/api.ts.

**Alasan:** Sesuai BPMN tugas C4 'Jadwalkan pembicaraan' oleh Atasan dengan aturan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan'.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { scheduleMeeting } from "@/lib/api";

interface LeaveScheduleDialogProps {
  actorId: string;
  requestId: string;
  decidedAt: string;
  onScheduled: () => void;
  onClose: () => void;
}

export function LeaveScheduleDialog({ actorId, requestId, decidedAt, onScheduled, onClose }: LeaveScheduleDialogProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const dec = new Date(decidedAt);
    const max = new Date(dec.getTime() + 7 * 24 * 60 * 60 * 1000);
    const chosen = new Date(meetingDate);
    if (chosen > max || chosen < dec) {
      setError("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.");
      return;
    }
    setLoading(true);
    try {
      await scheduleMeeting(actorId, requestId, chosen.toISOString());
      onScheduled();
    } catch (err: any) {
      setError(err?.message || "Gagal menjadwalkan pembicaraan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-card leave-dialog" role="dialog" aria-labelledby="schedule-title">
        <h2 id="schedule-title">Jadwalkan Pembicaraan</h2>
        <form onSubmit={submit}>
          {error && <p className="leave-error">{error}</p>}
          <label>
            Tanggal & Waktu Pembicaraan
            <input type="datetime-local" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
          </label>
          <div className="leave-actions">
            <button type="button" onClick={onClose} disabled={loading}>Batal</button>
            <button type="submit" disabled={loading}>Simpan Jadwal</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Form menolak tanggal di luar rentang penolakan hingga 7 hari setelahnya
- Memanggil scheduleMeeting dengan parameter actorId, requestId, dan format ISO datetime
- Menampilkan pesan galat bila API mengembalikan error dan memanggil onScheduled jika sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui LeaveList untuk menampilkan status cabang jadwal dan tanggapan serta tombol aksi

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveList untuk menampilkan kolom atau rincian tanggal pembicaraan dan tanggapan penolakan jika ada. Untuk status REJECTED_PENDING, sediakan indikator progres dan tombol aksi bagi Atasan ('Jadwalkan') dan Karyawan ('Tanggapi') untuk membuka modal aksi terkait.

**Alasan:** Sesuai C4 dan C5 [ui.status_label], daftar pengajuan cuti harus menampilkan data tanggal pembicaraan yang sudah terjadwal dan tanggapan penolakan dari karyawan.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorRole?: "employee" | "manager";
  currentActorId?: string;
  onSchedule?: (id: string) => void;
  onRespond?: (id: string) => void;
}

// Dalam rendering row tr:
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase().replace('_', '-')}`}>
    {STATUS_LABEL[r.status] || r.status}
  </span>
  {r.meetingDate && <div className="leave-subtext">Jadwal: {new Date(r.meetingDate).toLocaleString("id-ID")}</div>}
  {r.rejectionResponse && <div className="leave-subtext">Tanggapan: {r.rejectionResponse}</div>}
  {r.status === "REJECTED_PENDING" && actorRole === "manager" && !r.meetingDate && (
    <button type="button" className="leave-action-btn" onClick={() => onSchedule?.(r.id)}>Jadwalkan</button>
  )}
  {r.status === "REJECTED_PENDING" && actorRole === "employee" && r.employeeId === currentActorId && !r.rejectionResponse && (
    <button type="button" className="leave-action-btn" onClick={() => onRespond?.(r.id)}>Tanggapi</button>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom status menampilkan jadwal pembicaraan jika meetingDate terisi
- Kolom status menampilkan teks tanggapan penolakan jika rejectionResponse terisi
- Tombol Jadwalkan muncul bagi manajer jika meetingDate belum terisi pada status REJECTED_PENDING
- Tombol Tanggapi muncul bagi pemilik pengajuan jika rejectionResponse belum terisi pada status REJECTED_PENDING

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat formulir tanggapan penolakan untuk karyawan

**CREATE** `frontend/features/leave/rejection-response-form.tsx` · `RejectionResponseForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen formulir RejectionResponseForm bagi Karyawan untuk menuliskan tanggapan penolakan cuti dengan batasan maksimal 500 karakter dan tidak boleh kosong. Menggunakan fungsi respondToRejection dari frontend/lib/api.ts.

**Alasan:** Sesuai tugas baru C5 'Tanggapi penolakan' pada BPMN dengan catatan 'Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter'.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { respondToRejection } from "@/lib/api";

interface RejectionResponseFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
  onCancel: () => void;
}

export function RejectionResponseForm({ actorId, requestId, onSubmitted, onCancel }: RejectionResponseFormProps) {
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = response.trim();
    if (!trimmed) {
      setError("Tanggapan wajib diisi.");
      return;
    }
    if (trimmed.length > 500) {
      setError("Tanggapan maksimal 500 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      await respondToRejection(actorId, requestId, trimmed);
      onSubmitted();
    } catch (err: any) {
      setError(err?.message || "Gagal mengirim tanggapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-card leave-dialog" role="dialog" aria-labelledby="response-title">
        <h2 id="response-title">Tanggapi Penolakan</h2>
        <form onSubmit={submit}>
          {error && <p className="leave-error">{error}</p>}
          <label>
            Tanggapan (maks. 500 karakter)
            <textarea rows={4} maxLength={500} required value={response} onChange={(e) => setResponse(e.target.value)} />
          </label>
          <div className="leave-actions">
            <button type="button" onClick={onCancel} disabled={submitting}>Batal</button>
            <button type="submit" disabled={submitting}>Kirim Tanggapan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Form memvalidasi bahwa input teks tidak kosong dan tidak melebihi 500 karakter
- Memanggil respondToRejection dengan parameter actorId, requestId, dan teks tanggapan
- Menampilkan pesan error saat gagal dan mengeksekusi onSubmitted saat respons berhasil tersimpan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan class CSS untuk dialog dan badge status penolakan paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S11, S12, S13

Tambahkan aturan CSS untuk modal backdrop (.leave-dialog-backdrop), kontainer dialog (.leave-dialog), subteks informasi jadwal/tanggapan (.leave-subtext), badge .leave-status--rejected-pending, dan tombol aksi inline (.leave-action-btn) dengan menggunakan token CSS yang sudah ada.

**Alasan:** Sesuai checklist style.screen untuk C4 dan C5, elemen UI dialog dan penanda status baru memerlukan styling yang konsisten dengan tema aplikasi.

```css
.leave-status--rejected-pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-subtext {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}

.leave-action-btn {
  margin-top: 6px;
  padding: 4px 8px;
  font-size: 0.75rem;
  border-radius: var(--radius);
  background: var(--color-accent);
  color: #fff;
  border: none;
  cursor: pointer;
}

.leave-dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-dialog {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
}
```

**Kriteria penerimaan:**

- .leave-status--rejected-pending menggunakan token warna pending yang selaras
- .leave-dialog-backdrop dan .leave-dialog memusatkan tampilan dialog di tengah layar dengan latar semi-transparan
- .leave-subtext dan .leave-action-btn tampil rapi di dalam sel tabel

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Perbarui dan tambah unit test service untuk alur penolakan paralel, penjadwalan pembicaraan, dan tanggapan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S14

Perbarui TestReviewRecordsTheBranchTask agar cabang DecisionReject menghasilkan StatusRejectedPending (bukan StatusRejected langsung). Tambahkan TestScheduleMeetingValidation untuk menguji aturan penjadwalan pembicaraan (hanya atasan peninjau yang berhak, jadwal harus <= 7 hari sejak decidedAt, dan status harus REJECTED_PENDING). Tambahkan TestRespondRejection untuk menguji batas 500 karakter tanggapan, validasi string kosong, otorisasi karyawan pemilik, dan sinkronisasi penyelesaian blok paralel saat kedua cabang selesai.

**Alasan:** Sesuai keputusan analis untuk C3, C4, C5 (test.branches dan test.flow), service layer harus memverifikasi transisi status REJECTED_PENDING, pembatasan aktor, batas 7 hari penjadwalan, batas 500 karakter tanggapan, dan penyelesaian join XOR-AND stack.

```go
func TestScheduleMeetingValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kapasitas penuh")

	// Jadwal lebih dari 7 hari harus ditolak
	late := time.Now().Add(8 * 24 * time.Hour)
	err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, late)
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}

	// Jadwal dalam batas 7 hari harus berhasil
	validTime := time.Now().Add(2 * 24 * time.Hour)
	if err := svc.ScheduleMeeting(context.Background(), "e-budi", created.ID, validTime); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi hasil penolakan berstatus REJECTED_PENDING
- TestScheduleMeetingValidation menolak penjadwalan yang melebihi 7 hari atau bukan dilakukan oleh reviewer terkait
- TestRespondRejection menolak tanggapan kosong atau lebih dari 500 karakter serta memverifikasi aktor karyawan yang sah

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Perbarui unit test handler penolakan dan tambahkan pengujian endpoint meeting dan response

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S14

Perbarui TestRejectWithoutANoteIsRefused dan handler tests lainnya untuk memastikan endpoint penolakan mengembalikan status REJECTED_PENDING pada data respons. Tambahkan TestScheduleMeetingEndpoint untuk menguji endpoint 'POST /api/v1/leave-requests/{id}/meeting' (sukses RFC3339, error format tanggal, otorisasi atasan). Tambahkan TestRespondRejectionEndpoint untuk menguji 'POST /api/v1/leave-requests/{id}/response' (sukses, validasi karakter, otorisasi karyawan).

**Alasan:** Sesuai panduan analis C3, C4, C5 (test.existing dan test.flow), handler HTTP baru memerlukan cakupan pengujian untuk rute yang baru didaftarkan, validasi input body, dan error mapping.

```go
func TestScheduleMeetingEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Maaf"}`)

	// Sukses penjadwalan
	validMeeting := time.Now().Add(24 * time.Hour).Format(time.RFC3339)
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"`+validMeeting+`"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Format tanggal salah
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/meeting", "e-budi", `{"meetingDate":"invalid"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for bad date, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Handler penolakan mengembalikan status pengajuan REJECTED_PENDING
- Endpoint /meeting mengembalikan 200 saat jadwal valid dan 422 saat format tanggal salah atau tanggal > 7 hari
- Endpoint /response mengembalikan 200 untuk tanggapan karyawan yang valid dan 422 jika tanggapan kosong atau > 500 karakter

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S17. Perbarui unit test komponen LeaveReviewPanel untuk alur penolakan baru

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-LANJUTAN-SPLIT

Bergantung pada: S9, S10

Perbarui skenario pengujian di LeaveReviewPanel agar saat atasan melakukan penolakan dengan catatan, panggilan API rejectLeaveRequest mengembalikan status REJECTED_PENDING dan callback onDecided dipanggil dengan benar.

**Alasan:** Sesuai checklist C3 test.ui, komponen yang menangani aksi penolakan harus diuji perilakunya saat alur penolakan beralih ke stack paralel berstatus REJECTED_PENDING.

```tsx
it("rejects with a note and handles pending rejection status", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED_PENDING" as any });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Kapasitas tim penuh");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Kapasitas tim penuh");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memanggil rejectLeaveRequest dengan actorId, requestId, dan catatan penolakan yang sesuai
- Callback onDecided terpanggil saat penolakan berhasil diproses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S18. Buat unit test komponen LeaveScheduleDialog untuk penjadwalan pembicaraan

**CREATE** `frontend/features/leave/leave-schedule-dialog.test.tsx` · `LeaveScheduleDialog` · disimpulkan · 95%

Bergantung pada: S14

Buat unit test komponen LeaveScheduleDialog menggunakan vitest dan testing-library/react. Uji rendering dialog, pencegahan tanggal yang mendahului decidedAt atau melebihi 7 hari setelah decidedAt dengan pesan error 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan.', serta pemanggilan fungsi api.scheduleMeeting dan trigger onClose / onScheduled saat tanggal valid.

**Alasan:** Sesuai checklist C4 test.ui, komponen baru dialog penjadwalan harus diuji perilakunya terhadap validasi batas 7 hari penolakan dan pengiriman data API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveScheduleDialog } from "./leave-schedule-dialog";

afterEach(() => vi.restoreAllMocks());

describe("LeaveScheduleDialog", () => {
  const decidedAt = "2026-11-10T10:00:00Z";

  it("validates that meeting date cannot exceed 7 days from rejection", async () => {
    const schedule = vi.spyOn(api, "scheduleMeeting");
    render(<LeaveScheduleDialog actorId="e-budi" requestId="r1" decidedAt={decidedAt} onScheduled={vi.fn()} onClose={vi.fn()} />);

    const input = screen.getByLabelText(/Tanggal & Waktu Pembicaraan/i);
    await userEvent.type(input, "2026-11-20T10:00");
    await userEvent.click(screen.getByRole("button", { name: "Jadwalkan" }));

    expect(screen.getByText("Tanggal pembicaraan paling lambat 7 hari setelah penolakan.")).toBeInTheDocument();
    expect(schedule).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveScheduleDialog menampilkan pesan kesalahan bila tanggal yang dipilih > 7 hari setelah penolakan
- api.scheduleMeeting dipanggil dengan parameter ISO string yang benar ketika form disubmit valid
- Callback onScheduled dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Buat unit test komponen RejectionResponseForm untuk tanggapan penolakan karyawan

**CREATE** `frontend/features/leave/rejection-response-form.test.tsx` · `RejectionResponseForm` · disimpulkan · 95%

Bergantung pada: S14

Buat unit test komponen RejectionResponseForm menggunakan vitest dan testing-library/react. Uji validasi input kosong dengan pesan 'Tanggapan wajib diisi.', pembatasan input maksimal 500 karakter, dan pemanggilan api.respondToRejection saat tanggapan valid dikirimkan.

**Alasan:** Sesuai checklist C5 test.ui, form tanggapan penolakan baru harus diverifikasi validasi panjang karakternya serta integrasi pemanggilan fungsi API client.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { RejectionResponseForm } from "./rejection-response-form";

afterEach(() => vi.restoreAllMocks());

describe("RejectionResponseForm", () => {
  it("validates empty response and submits valid response", async () => {
    const respond = vi.spyOn(api, "respondToRejection").mockResolvedValue({ message: "Recorded" });
    const onSubmitted = vi.fn();
    render(<RejectionResponseForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} onCancel={vi.fn()} />);

    const textarea = screen.getByLabelText(/Tanggapan/i);
    await userEvent.type(textarea, "Saya menerima keputusan ini.");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(respond).toHaveBeenCalledWith("e-rina", "r1", "Saya menerima keputusan ini.");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- RejectionResponseForm menolak submit jika teks tanggapan hanya spasi kosong
- api.respondToRejection dipanggil dengan teks tanggapan yang bersih (trimmed) dan tepat
- Callback onSubmitted dipanggil sesudah pengiriman API sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan 'Ditolak' (DecisionReject) sudah diimplementasikan pada fungsi domain.Decide dengan validasi status StatusSubmitted, peran manajer, bukan pengajuan mandiri, dan catatan penolakan wajib diisi.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan keputusan oleh atasan sudah ada pada antarmuka peninjauan cuti (ReviewItem/LeaveReviewPanel) serta pengujian yang memverifikasi alur penolakan dan persetujuan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.decision`: tidak berlaku (Endpoint dan nilai keputusan penolakan ('reject') sudah didukung sepenuhnya oleh HTTP handler di backend (/api/v1/leave-requests/{id}/reject).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.branch`: tidak berlaku (Logika usecase untuk cabang 'Ditolak' sudah ada di domain.Decide dan Service.Review, menangani transisi ke StatusRejected dan pencatatan trace LV-004.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang penolakan sudah ada pada test suite service (TestReviewRecordsTheBranchTask) dan handler (TestDecidingTwiceIsAConflict).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `state.sync_all`: ditangani (S1, S3, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.guard`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `ui.progress`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.branches`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-LANJUTAN-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-029` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-029` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-029` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-029` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-029` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-029` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-029` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-029` `ui.status_label`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-029` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-029` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-031` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-031` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-031` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-031` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-031` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-031` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-031` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-031` `ui.status_label`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-031` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-031` `test.ui`: ditangani (S19)

## Asumsi

- Perubahan C1 hanya memformalkan keluaran 'Ditolak' dari exclusive gateway 'Cuti disetujui?' menuju stack paralel baru (C3), di mana fondasi API, UI, dan usecase untuk tindakan penolakan telah ada di baseline dan langkah-langkah paralel selanjutnya ditangani oleh perubahan terkait (C2, C3, C4, C5).
- Pencatatan penolakan cuti tetap dilakukan secara otomatis/sistemik saat keputusan penolakan diambil oleh atasan, bersamaan dengan pembukaan cabang paralel lainnya.
- Tanggal penolakan cuti diambil dari decided_at pada record permintaan cuti terkait.
- Batas waktu 'paling lambat 7 hari setelah penolakan' dihitung mulai dari decided_at sampai dengan meeting_date (keduanya inklusif atau berbasis selisih hari kalender).
- Tanggapan penolakan hanya dapat diisi satu kali oleh karyawan pemilik pengajuan cuti yang berstatus REJECTED.
- Formulir tanggapan penolakan ditampilkan pada rincian permohonan yang ditolak atau daftar permohonan saya milik karyawan.

## Risiko

- Apakah transisi ke status akhir penolakan (REJECTED) dievaluasi otomatis oleh sistem saat cabang paralel kedua selesai, atau menunggu aksi pengguna?
- Apakah urutan penyelesaian antara 'Jadwalkan pembicaraan' dan 'Tanggapi penolakan' mempengaruhi penutupan status penolakan jika salah satu pihak tidak menyelesaikan tugasnya dalam jangka waktu tertentu?
- Apakah karyawan dapat mengubah tanggapan atau atasan dapat mengubah jadwal pembicaraan setelah dikirim sebelum kedua cabang selesai? Untuk saat ini antarmuka berasumsi aksi hanya dapat dikirim sekali.
- Jika kedua cabang paralel penolakan diselesaikan secara bersamaan pada kondisi balapan (race condition), pastikan transaksi di database dapat menangani transisi akhir ke StatusRejected tanpa tabrakan.
- Apakah penolakan cuti yang tidak dijadwalkan atau tidak ditanggapi dalam kurun waktu tertentu akan otomatis gugur/kadaluarsa, atau tetap berstatus REJECTED_PENDING tanpa batas waktu?
- Kondisi balapan (race condition) ketika Atasan menjadwalkan pembicaraan dan Karyawan menanggapi penolakan secara bersamaan; penanganan konkurensi di basis data saat transisi status final perlu dijaga dengan transaksi atau row lock.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveMeetingSchedule`)
- item: a state step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveRejectionResponse`)
- item: a state step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::ScheduleMeeting`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::scheduleMeeting`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 116026 tokens · 131 s
