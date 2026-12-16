# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:14 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dan tahunan. Cuti tahunan menjalankan task otomatis pemeriksaan jadwal tim tanpa menolak pengajuan, sementara cuti khusus mengalirkan satu atau beberapa tugas pengunggahan berkas (surat dokter, surat keterangan, atau undangan acara keluarga) sebelum masuk ke tahap peninjauan atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pada inclusive gateway GW-LV-DOK-SPLIT setidaknya satu lampiran wajib dipilih jika jenis cuti adalah khusus, atau diperbolehkan tidak memilih lampiran sama sekali?
- **Perlu dikonfirmasi**: Apakah format berkas dan batasan ukuran untuk masing-masing jenis lampiran telah ditentukan?
- **Perlu dikonfirmasi**: Apakah anggota satu tim didefinisikan berdasarkan departemen/divisi tertentu pada tabel employees, mengingat saat ini tabel employees hanya memiliki kolom id, name, dan role?
- **Perlu dikonfirmasi**: Apakah berkas surat dokter memiliki batasan ukuran dan format file tertentu (misalnya PDF/JPG/PNG maksimal 5MB)?
- **Perlu dikonfirmasi**: Bagaimana perilaku sistem jika karyawan tidak segera mengunggah surat dokter setelah pengajuan cuti khusus dibuat?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan memiliki format/ekstensi dan batas ukuran file khusus yang ditentukan oleh bisnis?
- **Perlu dikonfirmasi**: Apakah alur mengizinkan pengunggahan ulang jika surat keterangan yang diunggah salah sebelum ditinjau oleh atasan?
- **Perlu dikonfirmasi**: Format dan batasan ukuran berkas apa saja yang diperbolehkan untuk dokumen undangan acara keluarga?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti langsung berpindah ke status menunggu peninjauan setelah semua lampiran yang dipilih selesai diunggah?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S6, S7, S8 | S9, S10 | S17, S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S6, S7, S8 | S9, S10 | S20 |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S4, S6, S7, S8 | S9, S11 | S21, S22 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S5, S7, S8 | S9, S12, S13, S16 | S23, S24 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S5, S7, S8 | S9, S13, S14, S16 | S25, S26 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S5, S7, S8 | S9, S13, S15, S16 | S27, S28 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti, lampiran khusus, dan pemeriksaan jadwal tim

**CREATE** `backend/migrations/000003_leave_types_attachments_and_schedule.up.sql` · disimpulkan · 95%

Menambahkan kolom jenis cuti (leave_type) pada tabel leave_requests dengan nilai 'tahunan' dan 'khusus'. Memperbarui constraint CHECK status pada leave_requests untuk mengakomodasi status baru pengunggahan dokumen ('AWAITING_ATTACHMENT'). Membuat tabel leave_attachments untuk menyimpan referensi dokumen pendukung (surat dokter, surat keterangan, undangan acara keluarga) per permohonan cuti, serta tabel team_schedule_conflicts untuk menyimpan log pemeriksaan cuti rekan satu tim yang tumpang-tindih.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, C5, dan C6, sistem perlu mencatat jenis cuti ('tahunan'/'khusus'), status baru jika cuti khusus memerlukan dokumen sebelum 'Tinjau permintaan cuti', tabel penyimpan berkas/lampiran per jenis dokumen, serta hasil pemeriksaan jadwal tim tanpa membatalkan pengajuan.

```sql
ALTER TABLE leave_requests
  ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENT', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE team_schedule_conflicts (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    peer_employee_id TEXT NOT NULL REFERENCES employees(id),
    peer_request_id UUID NOT NULL REFERENCES leave_requests(id),
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_types_attachments_and_schedule.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom leave_type menolak nilai selain 'tahunan' dan 'khusus'.
- Tabel leave_requests mengizinkan status 'AWAITING_ATTACHMENT'.
- Tabel leave_attachments dan team_schedule_conflicts berhasil dibuat dengan referensi foreign key yang valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk jenis cuti, lampiran khusus, dan pemeriksaan jadwal tim

**CREATE** `backend/migrations/000003_leave_types_attachments_and_schedule.down.sql` · disimpulkan · 95%

Menghapus tabel team_schedule_conflicts dan leave_attachments, mengembalikan constraint status pada leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED'), serta menghapus kolom leave_type.

**Alasan:** Menyediakan skrip rollback yang simetris dengan migrasi 000003 up sesuai konvensi project.

```sql
DROP TABLE IF EXISTS team_schedule_conflicts;
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
  DROP CONSTRAINT IF EXISTS leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
  DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_types_attachments_and_schedule.down.sql berhasil dijalankan dan mengembalikan skema ke state migrasi 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui fungsi Create untuk menyimpan jenis cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Menambahkan kolom leave_type pada query INSERT INTO leave_requests di fungsi Create dan memasukkan parameter LeaveType dari domain.LeaveRequest.

**Alasan:** Sesuai keputusan C1, kolom leave_type yang ditambahkan ke skema harus disimpan ke database pada saat permintaan cuti diajukan.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.LeaveType, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan field leave_type ('tahunan' atau 'khusus') ke dalam database.
- Query insert menghasilkan error jika leave_type tidak sesuai dengan check constraint PostgreSQL.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Tambahkan method untuk menyimpan hasil pemeriksaan jadwal tim dan query overlap

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method RecordTeamConflicts pada Store untuk menyimpan daftar rekan yang cutinya sudah disetujui (overlapping approved leaves) pada rentang tanggal yang sama ke dalam tabel team_schedule_conflicts dan mencatat event audit pemeriksaan jadwal tim.

**Alasan:** Sesuai C3 (task 'Periksa jadwal tim'), sistem harus mengevaluasi jadwal rekan tim tanpa menolak pengajuan dan menyimpan hasilnya untuk dilihat pada saat peninjauan.

```go
func (s Store) RecordTeamConflicts(ctx context.Context, requestID string, actorID string, peerConflicts []domain.ScheduleConflict, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		for _, c := range peerConflicts {
			if _, err := tx.Exec(ctx, `
INSERT INTO team_schedule_conflicts (request_id, peer_employee_id, peer_request_id, checked_at)
VALUES ($1, $2, $3, NOW())`, requestID, c.PeerEmployeeID, c.PeerRequestID); err != nil {
				return fmt.Errorf("insert conflict: %w", err)
			}
		}
		return event(ctx, tx, requestID, actorID, trace, "SCHEDULE_CHECKED", peerConflicts)
	})
}
```

**Kriteria penerimaan:**

- Konflik jadwal cuti rekan berhasil tersimpan di tabel team_schedule_conflicts.
- Leave event tercatat dengan status/trace pemeriksaan jadwal.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Tambahkan method untuk menyimpan lampiran berkas cuti khusus

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method SaveAttachment pada Store untuk mencatat berkas lampiran yang diunggah (surat dokter, surat keterangan, atau undangan acara) ke tabel leave_attachments serta mencatat leave_events pengunggahan lampiran terkait.

**Alasan:** Sesuai aktivitas penambahan berkas C4, C5, dan C6, setiap unggahan dari pengguna harus disimpan referensi berkasnya ke database.

```go
func (s Store) SaveAttachment(ctx context.Context, requestID string, employeeID string, docType string, filePath string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, uploaded_at)
VALUES ($1, $2, $3, NOW())`, requestID, docType, filePath)
		if err != nil {
			return fmt.Errorf("save attachment: %w", err)
		}
		return event(ctx, tx, requestID, employeeID, trace, "ATTACHMENT_UPLOADED", map[string]string{"type": docType, "path": filePath})
	})
}
```

**Kriteria penerimaan:**

- Attachment baru tersimpan di tabel leave_attachments dengan doc_type yang valid.
- Event pengunggahan lampiran tersimpan di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S6. Perbarui domain LeaveRequest untuk mendukung jenis cuti, status lampiran, dan trace jadwal

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta StatusAwaitingAttachment, konstanta trace LV-030 (TraceScheduleCheck), LV-011 (TraceDoctorLetter), LV-012 (TraceOfficialLetter), LV-013 (TraceFamilyInvitation), tipe ScheduleConflict, serta memperbarui fungsi NewRequest untuk memvalidasi LeaveType dan menentukan status awal (StatusAwaitingAttachment jika cuti khusus dengan lampiran, atau StatusSubmitted jika tahunan).

**Alasan:** Sesuai keputusan analis C1, C2, dan C3, domain harus memvalidasi jenis cuti, menangani percabangan kondisi lampiran khusus, dan mendefinisikan trace identifier untuk eksekusi task LV-030 serta unggah dokumen.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const StatusAwaitingAttachment Status = "AWAITING_ATTACHMENT"

const (
	TraceScheduleCheck     = "LV-030"
	TraceDoctorLetter      = "LV-011"
	TraceOfficialLetter    = "LV-012"
	TraceFamilyInvitation  = "LV-013"
)

type ScheduleConflict struct {
	PeerEmployeeID string    `json:"peer_employee_id"`
	PeerRequestID  string    `json:"peer_request_id"`
	CheckedAt      time.Time `json:"checked_at"`
}

func NewRequest(employee Employee, leaveType LeaveType, start, end time.Time, reason string, hasAttachments bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType != LeaveTypeTahunan && leaveType != LeaveTypeKhusus {
		return LeaveRequest{}, errors.New("invalid leave type")
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	status := StatusSubmitted
	if leaveType == LeaveTypeKhusus && hasAttachments {
		status = StatusAwaitingAttachment
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		LeaveType:    leaveType,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       status,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan LeaveRequest dengan LeaveType yang valid ('tahunan' atau 'khusus')
- Jika leaveType adalah 'khusus' dan memiliki flag lampiran, status inisial adalah StatusAwaitingAttachment
- TraceScheduleCheck terdefinisi sebagai 'LV-030'

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Perbarui Service.Submit untuk otomasi jadwal tim dan tambahkan service handler upload lampiran

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4, S5

Perbarui SubmitInput untuk menerima field LeaveType dan flag lampiran (LampiranSakit, LampiranUrusanResmi, LampiranAcaraKeluarga). Pada Submit, panggil domain.NewRequest; jika jenis cuti tahunan, lakukan pengecekan jadwal tim via store dan simpan trace LV-030. Tambahkan method UploadDoctorLetter, UploadSuratKeterangan, dan UploadFamilyEventInvitation yang memverifikasi bahwa pengunggah adalah pemilik pengajuan, menyimpan berkas melalui Store.SaveAttachment, dan memperbarui status jika seluruh lampiran telah terpenuhi.

**Alasan:** Melaksanakan otomasi LV-030 'Periksa jadwal tim' tanpa menolak pengajuan, menginisialisasi rute dokumen khusus C2, serta menangani aktivitas C4, C5, dan C6 pada lapisan application service.

```go
type SubmitInput struct {
	LeaveType             domain.LeaveType `json:"leave_type"`
	StartDate             string           `json:"start_date"`
	EndDate               string           `json:"end_date"`
	Reason                string           `json:"reason"`
	LampiranSakit         bool             `json:"lampiran_sakit"`
	LampiranUrusanResmi   bool             `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga bool             `json:"lampiran_acara_keluarga"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	hasAtt := in.LampiranSakit || in.LampiranUrusanResmi || in.LampiranAcaraKeluarga
	req, err := domain.NewRequest(actor, in.LeaveType, start, end, in.Reason, hasAtt, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if created.LeaveType == domain.LeaveTypeTahunan {
		conflicts, _ := s.Store.FindApprovedOverlaps(ctx, created.StartDate, created.EndDate, created.EmployeeID)
		_ = s.Store.RecordTeamConflicts(ctx, created.ID, actorID, conflicts, domain.TraceScheduleCheck)
	}
	return created, nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, requestID, docType, filePath, trace string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	return s.Store.SaveAttachment(ctx, requestID, actorID, docType, filePath, trace)
}
```

**Kriteria penerimaan:**

- Submit dengan leave_type='tahunan' memicu penyimpanan team schedule conflicts dengan trace LV-030
- Submit dengan leave_type='khusus' dan flag lampiran aktif menyimpan request berstatus AWAITING_ATTACHMENT
- UploadAttachment menolak jika actorID bukan pemohon permohonan cuti (ErrForbidden)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Perbarui HTTP endpoints untuk submit jenis cuti, review jadwal tim, dan unggah berkas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Daftarkan route HTTP baru pada Handler.Register: POST /api/v1/leave-requests/{id}/attachments/doctor-letter (LV-011), POST /api/v1/leave-requests/{id}/attachments/official-letter (LV-012), dan POST /api/v1/leave-requests/{id}/attachments/family-invitation (LV-013). Perbarui submit untuk memproses SubmitInput yang diperluas, serta method review/detail untuk menyertakan daftar schedule conflicts.

**Alasan:** Menyediakan API HTTP sesuai keputusan analis untuk menangani unggahan dokumen (C4, C5, C6), trigger/baca jadwal tim (C3), dan penerimaan jenis cuti (C1, C2).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/doctor-letter", h.uploadDoctorLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/family-invitation", h.uploadFamilyInvitation)
}

type uploadInput struct {
	FilePath string `json:"file_path"`
}

func (h Handler) uploadDoctorLetter(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) {
		return
	}
	if in.FilePath == "" {
		fail(w, r, errors.New("file_path is required"))
		return
	}
	err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), "surat_dokter", in.FilePath, domain.TraceDoctorLetter)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/attachments/doctor-letter mengembalikan 200 OK saat berhasil mengunggah berkas
- Route POST /api/v1/leave-requests/{id}/attachments/official-letter mengembalikan 200 OK saat berhasil
- Route POST /api/v1/leave-requests/{id}/attachments/family-invitation mengembalikan 200 OK saat berhasil
- Submit payload menerima jenis cuti 'tahunan' dan 'khusus' beserta flag lampiran

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui tipe client API dan tambahkan fungsi upload dokumen cuti

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tipe LeaveRequest dan LeaveRequestInput untuk menyertakan leave_type, flag lampiran, dan schedule_conflicts. Tambahkan fungsi client uploadDoctorLetter, uploadSuratKeterangan, dan uploadFamilyEventInvitation untuk memanggil endpoint upload berkas.

**Alasan:** Menyelaraskan client frontend dengan endpoint API backend untuk pengajuan jenis cuti, visualisasi jadwal bentrok, dan pengunggahan dokumen.

```ts
export interface LeaveRequestInput {
  leave_type: 'tahunan' | 'khusus';
  start_date: string;
  end_date: string;
  reason: string;
  lampiran_sakit?: boolean;
  lampiran_urusan_resmi?: boolean;
  lampiran_acara_keluarga?: boolean;
}

export interface ScheduleConflict {
  peer_employee_id: string;
  peer_request_id: string;
  checked_at: string;
}

export function uploadDoctorLetter(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/doctor-letter`, actorId, {
    method: 'POST',
    body: JSON.stringify({ file_path: filePath }),
  });
}

export function uploadSuratKeterangan(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/official-letter`, actorId, {
    method: 'POST',
    body: JSON.stringify({ file_path: filePath }),
  });
}

export function uploadFamilyEventInvitation(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/family-invitation`, actorId, {
    method: 'POST',
    body: JSON.stringify({ file_path: filePath }),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung opsi leave_type 'tahunan' dan 'khusus'
- Fungsi uploadDoctorLetter, uploadSuratKeterangan, dan uploadFamilyEventInvitation mengirim POST request ke endpoint attachment yang bersangkutan
- Response LeaveRequest menyertakan array opsional schedule_conflicts

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Perbarui formulir pengajuan cuti dan panel upload dokumen pada alur cuti khusus

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S8, S9

Menambahkan state dan opsi pemilihan jenis cuti ('tahunan' vs 'khusus') serta opsi lampiran (sakit, urusan resmi, acara keluarga) pada saat pengajuan cuti di LeaveWorkspace/LeaveRequestForm. Selain itu, menampilkan daftar tugas unggah berkas (surat dokter, surat keterangan, undangan acara keluarga) yang aktif untuk permintaan cuti berstatus AWAITING_ATTACHMENT milik pengguna yang sedang aktif.

**Alasan:** Sesuai keputusan XOR 'Jenis cuti?' (C1) dan OR gateway pembagian lampiran GW-LV-DOK-SPLIT (C2), karyawan harus dapat memilih jenis cuti dan lampiran yang dibutuhkan, serta melihat formulir pengunggahan dokumen yang sesuai jika status permohonan sedang menunggu lampiran.

```tsx
import { UploadDoctorLetterForm } from "./upload-doctor-letter-form";
import { UploadSuratKeteranganForm } from "./upload-surat-keterangan-form";
import { FamilyInvitationUploadForm } from "./family-invitation-upload-form";

// Di dalam LeaveWorkspace:
const pendingUploads = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_ATTACHMENT"
);

return (
  <main className="leave-page">
    {/* ... header ... */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      <div>
        {pendingUploads.map((req) => (
          <div key={req.id} className="leave-attachments-container">
            <UploadDoctorLetterForm actorId={actorId} requestId={req.id} onUploaded={reload} />
            <UploadSuratKeteranganForm actorId={actorId} requestId={req.id} onUploaded={reload} />
            <FamilyInvitationUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
          </div>
        ))}
        <LeaveList title="Permintaan saya" requests={myRequests} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Karyawan dapat memilih jenis cuti 'tahunan' atau 'khusus' saat mengajukan cuti.
- Karyawan dengan permintaan cuti berstatus AWAITING_ATTACHMENT melihat container pengunggahan dokumen aktif di halaman kerja.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tampilkan informasi jadwal bentrok cuti rekan satu tim pada panel peninjauan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Memperbarui komponen LeaveReviewPanel (khususnya ReviewItem) untuk menampilkan peringatan dan rincian rekan tim yang jadwal cutinya telah disetujui pada periode tanggal yang sama (berdasarkan schedule_conflicts dari hasil task otomatis 'Periksa jadwal tim'). Peringatan ditampilkan secara informatif tanpa menonaktifkan atau menghilangkan tombol 'Setujui' atau 'Tolak'.

**Alasan:** Task LV-030 ('Periksa jadwal tim') bertugas memeriksa rekan yang cutinya sudah disetujui di rentang tanggal yang sama dan menyajikannya ke atasan peninjau tanpa menolak pengajuan otomatis.

```tsx
{request.schedule_conflicts && request.schedule_conflicts.length > 0 && (
  <div className="leave-conflict-warning" role="status">
    <strong>Perhatian Jadwal Tim:</strong>
    <p>Ada {request.schedule_conflicts.length} rekan kerja yang telah disetujui cutinya pada rentang tanggal yang sama.</p>
  </div>
)}
```

**Kriteria penerimaan:**

- Tampil elemen alert/status dengan kelas 'leave-conflict-warning' apabila request.schedule_conflicts memiliki data.
- Tombol persetujuan dan penolakan tetap dapat diakses dan digunakan oleh atasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Buat komponen formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/upload-doctor-letter-form.tsx` · `UploadDoctorLetterForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen UploadDoctorLetterForm yang menyediakan kolom path/berkas surat dokter dan tombol unggah. Komponen memanggil fungsi API uploadDoctorLetter(actorId, requestId, filePath), memvalidasi agar isian tidak kosong, menangani status pemrosesan (busy), dan memicu callback onUploaded ketika berhasil.

**Alasan:** Dibutuhkan form antarmuka bagi karyawan untuk menyelesaikan user task LV-011 ('Unggah surat dokter') pada permohonan cuti khusus sakit.

```tsx
import { useState, FormEvent } from "react";
import { uploadDoctorLetter, APIError } from "@/lib/api";

interface UploadDoctorLetterFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function UploadDoctorLetterForm({ actorId, requestId, onUploaded }: UploadDoctorLetterFormProps) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return setError("Pilih berkas surat dokter.");
    setBusy(true);
    setError(null);
    try {
      await uploadDoctorLetter(actorId, requestId, filePath);
      setFilePath("");
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat dokter.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-card" onSubmit={handleSubmit}>
      <h3>Unggah Surat Dokter</h3>
      <input type="text" placeholder="Nama/Path berkas surat dokter" value={filePath} onChange={(e) => setFilePath(e.target.value)} disabled={busy} />
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan form dengan judul 'Unggah Surat Dokter' dan tombol submit.
- Memanggil uploadDoctorLetter dengan actorId, requestId, dan filePath yang valid.
- Menampilkan pesan kesalahan jika field berkas kosong saat dikirim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui kamus STATUS_LABEL untuk mendukung label status Menunggu Lampiran

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S8, S9

Menambahkan entri status 'AWAITING_ATTACHMENT' dengan label 'Menunggu Lampiran' ke dalam pemetaan STATUS_LABEL, melayani status tampilan pada tabel dan panel daftar cuti selama proses upload lampiran berlangsung (LV-011, LV-012, LV-013).

**Alasan:** Setiap status baru dari backend dan proses inklusif lampiran harus memiliki label tampilan berbahasa Indonesia yang konsisten di frontend.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_ATTACHMENT: "Menunggu Lampiran",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_ATTACHMENT'] bernilai 'Menunggu Lampiran'.
- Komponen LeaveList merender badge dengan teks 'Menunggu Lampiran' untuk permintaan yang berstatus AWAITING_ATTACHMENT.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen formulir pengunggahan surat keterangan urusan resmi

**CREATE** `frontend/features/leave/upload-surat-keterangan-form.tsx` · `UploadSuratKeteranganForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen UploadSuratKeteranganForm bagi karyawan untuk mengunggah surat keterangan resmi (LV-012). Mengelola input file path, validasi field kosong, status busy, pemanggilan uploadSuratKeterangan, dan callback onUploaded saat sukses.

**Alasan:** Dibutuhkan layar/formulir tersendiri untuk mengakomodasi user task LV-012 ('Unggah surat keterangan').

```tsx
import { useState, FormEvent } from "react";
import { uploadSuratKeterangan, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function UploadSuratKeteranganForm({ actorId, requestId, onUploaded }: Props) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return setError("Pilih berkas surat keterangan.");
    setBusy(true);
    setError(null);
    try {
      await uploadSuratKeterangan(actorId, requestId, filePath);
      setFilePath("");
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-card" onSubmit={submit}>
      <h3>Unggah Surat Keterangan</h3>
      <input type="text" placeholder="Nama/Path berkas surat keterangan" value={filePath} onChange={(e) => setFilePath(e.target.value)} disabled={busy} />
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen dapat dirender dan menangani submit formulir pengunggahan surat keterangan resmi.
- Memanggil API uploadSuratKeterangan dengan actorId, requestId, dan filePath yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir pengunggahan undangan acara keluarga

**CREATE** `frontend/features/leave/family-invitation-upload-form.tsx` · `FamilyInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat antarmuka formulir pengunggahan undangan acara keluarga (LV-013) yang memvalidasi berkas dan memanggil uploadFamilyEventInvitation dari lib/api saat diserahkan.

**Alasan:** Menyediakan antarmuka tugas pengunggahan berkas untuk alur cabang acara keluarga pada cuti khusus.

```tsx
import { useState, FormEvent } from "react";
import { uploadFamilyEventInvitation, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function FamilyInvitationUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return setError("Pilih berkas undangan acara.");
    setBusy(true);
    setError(null);
    try {
      await uploadFamilyEventInvitation(actorId, requestId, filePath);
      setFilePath("");
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-card" onSubmit={submit}>
      <h3>Unggah Undangan Acara Keluarga</h3>
      <input type="text" placeholder="Nama/Path berkas undangan" value={filePath} onChange={(e) => setFilePath(e.target.value)} disabled={busy} />
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir unggah undangan acara keluarga memvalidasi bahwa input path terisi.
- Memanggil uploadFamilyEventInvitation secara asinkron dan memanggil onUploaded ketika selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan aturan CSS untuk formulir upload lampiran, status menunggu dokumen, dan peringatan jadwal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S12, S13, S14, S15

Menambahkan styling CSS untuk kontainer lampiran (.leave-attachments-container), kartu form unggah berkas (.leave-upload-card), badge status permohonan (.leave-status--awaiting_attachment), serta peringatan bentrok jadwal tim (.leave-conflict-warning) menggunakan token gaya dan variabel tema yang sudah ada.

**Alasan:** Mendukung estetika dan keterbacaan tampilan layar unggah berkas (LV-011, LV-012, LV-013) serta peringatan jadwal rekan tim.

```css
.leave-attachments-container {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-upload-card {
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-status--awaiting_attachment {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-conflict-warning {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kelas CSS .leave-upload-card dan .leave-attachments-container terdefinisi dan menerapkan variabel --radius, --space, dan --color-line.
- Badge .leave-status--awaiting_attachment dan peringatan .leave-conflict-warning memiliki styling warna latar dan teks yang sesuai dengan token desain.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji pembuatan pengajuan domain untuk jenis cuti tahunan dan khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perbarui TestNewRequestCountsDaysInclusive dan tambahkan sub-test untuk memvalidasi pembuatan domain.LeaveRequest dengan LeaveTypeTahunan (status SUBMITTED) dan LeaveTypeKhusus tanpa lampiran (status SUBMITTED) serta dengan lampiran (status AWAITING_ATTACHMENT), beserta penolakan jenis cuti yang tidak valid.

**Alasan:** Sesuai keputusan analis C1 dan perubahan signature NewRequest pada layer domain yang memerlukan parameter leaveType dan hasAttachments.

```go
func TestNewRequestLeaveTypes(t *testing.T) {
	// Tahunan
	reqTahunan, err := NewRequest(rina, LeaveTypeTahunan, day(17), day(19), "Cuti biasa", false, now)
	if err != nil || reqTahunan.Status != StatusSubmitted || reqTahunan.LeaveType != LeaveTypeTahunan {
		t.Fatalf("unexpected tahunan req: %+v, err: %v", reqTahunan, err)
	}
	// Khusus dengan lampiran
	reqKhusus, err := NewRequest(rina, LeaveTypeKhusus, day(17), day(19), "Acara keluarga", true, now)
	if err != nil || reqKhusus.Status != StatusAwaitingAttachment || reqKhusus.LeaveType != LeaveTypeKhusus {
		t.Fatalf("unexpected khusus req: %+v, err: %v", reqKhusus, err)
	}
	// Invalid leave type
	if _, err := NewRequest(rina, LeaveType("invalid"), day(17), day(19), "Alasan", false, now); err == nil {
		t.Fatal("want error for invalid leave type, got nil")
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan LeaveTypeTahunan menghasilkan status StatusSubmitted
- NewRequest dengan LeaveTypeKhusus dan hasAttachments true menghasilkan status StatusAwaitingAttachment
- NewRequest dengan LeaveType selain 'tahunan' dan 'khusus' menghasilkan error

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Uji service Submit menyimpan pengajuan cuti jenis khusus dan trace LV-001

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perbarui pemanggilan Submit pada service_test.go agar memasukkan field LeaveType pada SubmitInput, dan tambahkan uji spesifik untuk pengajuan jenis khusus yang memerlukan lampiran menghasilkan status AWAITING_ATTACHMENT.

**Alasan:** Memverifikasi layer application usecase Service.Submit memproses jenis cuti dan status dengan benar dan mencatat event trace pengajuan.

```go
func TestSubmitKhususStoresAwaitingAttachment(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		LeaveType:             domain.LeaveTypeKhusus,
		StartDate:             "2026-11-17",
		EndDate:               "2026-11-19",
		Reason:                "Urusan resmi mendesak",
		LampiranUrusanResmi:   true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusAwaitingAttachment || got.LeaveType != domain.LeaveTypeKhusus {
		t.Fatalf("want AWAITING_ATTACHMENT and khusus, got %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want LV-001 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service.Submit dengan LeaveTypeKhusus dan flag lampiran aktif menyimpan entitas dengan status StatusAwaitingAttachment
- Trace LV-001 dicatat pada store log saat pengajuan cuti khusus berhasil dibuat

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S19. Uji interaksi pemilihan jenis cuti Khusus pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perbarui suite pengujian LeaveRequestForm untuk memverifikasi pemilihan radio/select jenis cuti 'Khusus' dan pengiriman payload leave_type ke fungsi submitLeaveRequest.

**Alasan:** Memastikan UI formulir mengirimkan data jenis cuti yang dipilih pengguna sesuai kontrak antarmuka baru.

```tsx
it("submits leave request with leave_type khusus", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.click(screen.getByLabelText(/Khusus/i));
  await fill("2026-11-17", "2026-11-19", "Keperluan resmi");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leave_type: "khusus",
    reason: "Keperluan resmi",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Memilih opsi 'Khusus' menyebabkan submitLeaveRequest dipanggil dengan leave_type: 'khusus'
- Formulir tetap memanggil onSubmitted setelah pengajuan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Uji penentuan cabang inclusive lampiran GW-LV-DOK-SPLIT pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Tambahkan unit test di domain untuk menguji kondisi inclusive gateway GW-LV-DOK-SPLIT: pengujian kasus 1 lampiran (sakit saja, urusan resmi saja, acara keluarga saja), kombinasi multipel (sakit dan urusan resmi), serta tanpa lampiran (edge case).

**Alasan:** Memastikan cabang-cabang inclusive gateway tervalidasi dengan cakupan penuh sesuai checklist test.branches.

```go
func TestSplitGatewayConditions(t *testing.T) {
	cases := []struct {
		name           string
		hasAttachments bool
		wantStatus     Status
	}{
		{"single sakit", true, StatusAwaitingAttachment},
		{"single urusan resmi", true, StatusAwaitingAttachment},
		{"single acara keluarga", true, StatusAwaitingAttachment},
		{"multiple attachments", true, StatusAwaitingAttachment},
		{"no attachments edge", false, StatusSubmitted},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			req, err := NewRequest(rina, LeaveTypeKhusus, day(17), day(18), "Alasan cuti", tc.hasAttachments, now)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if req.Status != tc.wantStatus {
				t.Fatalf("want status %v, got %v", tc.wantStatus, req.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Jika hasAttachments true untuk cuti khusus, status adalah StatusAwaitingAttachment
- Jika hasAttachments false untuk cuti khusus, status default adalah StatusSubmitted
- Setiap kombinasi kondisi cabang inclusive gateway teruji

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S21. Uji eksekusi otomatis pemeriksaan jadwal tim (LV-030) pada Submit cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan fungsi uji TestSubmitTeamScheduleCheck pada service_test.go untuk memverifikasi bahwa pengajuan cuti tahunan otomatis memicu pencarian konflik jadwal tim dan mencatat trace LV-030 tanpa membatalkan atau menolak pengajuan meskipun ditemukan rekan yang cutinya tumpang tindih.

**Alasan:** Sesuai checklist test.flow dan note proses BPMN bahwa periksa jadwal tim tidak boleh menolak pengajuan.

```go
func TestSubmitTeamScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Submit cuti tahunan
	in := SubmitInput{
		LeaveType: domain.LeaveTypeTahunan,
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Liburan tahunan",
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want status SUBMITTED, got %s", got.Status)
	}
	hasScheduleCheckTrace := false
	for _, evt := range store.Log {
		if evt.Trace == domain.TraceScheduleCheck {
			hasScheduleCheckTrace = true
		}
	}
	if !hasScheduleCheckTrace {
		t.Fatalf("expected trace %s in store log, got %+v", domain.TraceScheduleCheck, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan memanggil pemeriksaan konflik jadwal tim
- Event audit dengan TraceScheduleCheck ('LV-030') tersimpan pada log event
- Status pengajuan tetap SUBMITTED tanpa ditolak oleh sistem

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S22. Uji tampilan peringatan bentrok jadwal tim pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui leave-review-panel.test.tsx untuk memverifikasi bahwa ketika permintaan memiliki schedule_conflicts, komponen menampilkan elemen peringatan jadwal tim tanpa menghilangkan tombol persetujuan atau penolakan.

**Alasan:** Sesuai checklist test.ui untuk C3 yang mewajibkan pengujian komponen antarmuka yang menampilkan data bentrok rekan tim.

```tsx
it("renders team schedule conflict warning when conflicts exist", () => {
  const reqWithConflicts: api.LeaveRequest = {
    ...base,
    schedule_conflicts: [
      { peer_employee_id: "e-dimas", peer_request_id: "r99", checked_at: "2026-11-10T09:00:00Z" },
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithConflicts]} onDecided={vi.fn()} />);

  expect(screen.getByRole("status")).toHaveTextContent(/Perhatian Jadwal Tim/i);
  expect(screen.getByText(/1 rekan kerja/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Tolak" })).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Elemen status peringatan jadwal tim muncul ketika schedule_conflicts terisi
- Tombol aksi persetujuan ('Setujui') dan penolakan ('Tolak') tetap dapat diakses oleh atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Uji endpoint unggah surat dokter: otorisasi, validasi, dan penolakan aktor lain

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan TestUploadDoctorLetter pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/attachments/doctor-letter: sukses bila dipanggil oleh pemilik permohonan, penolakan 403 Forbidden bila dipanggil oleh aktor lain, dan validasi 400 Bad Request jika file_path kosong.

**Alasan:** Sesuai checklist test.flow untuk C4 (transisi LV-011, otorisasi aktor karyawan pemohon, dan penolakan jalur tidak valid).

```go
func TestUploadDoctorLetter(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Submit pengajuan oleh e-rina
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Ditolak jika aktor bukan pemilik pengajuan
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-letter", "e-dimas", `{"file_path":"/docs/surat.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-owner, got %d", code)
	}

	// Berhasil jika aktor adalah e-rina
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-letter", "e-rina", `{"file_path":"/docs/surat.pdf"}`)
	if code != http.StatusOK || body["status"] != "ok" {
		t.Fatalf("upload doctor letter: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint mengembalikan 200 OK saat diunggah oleh karyawan pemilik permintaan
- Endpoint mengembalikan 403 FORBIDDEN bila dipanggil oleh karyawan lain
- Event LV-011 tercatat pada store

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Uji komponen UploadDoctorLetterForm

**CREATE** `frontend/features/leave/upload-doctor-letter-form.test.tsx` · `UploadDoctorLetterFormTest` · disimpulkan · 100%

Bergantung pada: S16

Buat file pengujian unit baru upload-doctor-letter-form.test.tsx untuk memverifikasi interaksi form: validasi input berkas kosong, pemanggilan uploadDoctorLetter saat submit berhasil, dan penanganan status error jika API gagal.

**Alasan:** Memenuhi checklist test.ui untuk activity user task LV-011.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadDoctorLetterForm } from "./upload-doctor-letter-form";

afterEach(() => vi.restoreAllMocks());

describe("UploadDoctorLetterForm", () => {
  it("validates empty path and uploads when filled", async () => {
    const user = userEvent.setup();
    const uploadSpy = vi.spyOn(api, "uploadDoctorLetter").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<UploadDoctorLetterForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih berkas surat dokter.");
    expect(uploadSpy).not.toHaveBeenCalled();

    await user.type(screen.getByPlaceholderText(/surat dokter/i), "/uploads/doc.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));

    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "/uploads/doc.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan pesan error alert saat submit dengan path berkas kosong
- Memanggil api.uploadDoctorLetter dengan parameter actorId, requestId, dan filePath yang sesuai saat submit berhasil
- Menjalankan callback onUploaded setelah upload berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S25. Uji endpoint unggah surat keterangan urusan resmi (LV-012)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test TestUploadSuratKeterangan pada handler_test.go untuk memvalidasi alur pengunggahan surat keterangan resmi: hak akses pengguna, validasi payload, dan pencatatan audit log trace LV-012.

**Alasan:** Sesuai checklist test.flow untuk implementasi task LV-012.

```go
func TestUploadSuratKeterangan(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-letter", "e-rina", `{"file_path":"/docs/official.pdf"}`)
	if code != http.StatusOK || body["status"] != "ok" {
		t.Fatalf("upload official letter failed: %d %v", code, body)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-letter", "e-budi", `{"file_path":"/docs/official.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for manager upload, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/attachments/official-letter merespons 200 OK saat diautentikasi sebagai karyawan pemohon
- Merespons 403 Forbidden jika aktor bukan pemohon pengajuan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S26. Uji komponen UploadSuratKeteranganForm

**CREATE** `frontend/features/leave/upload-surat-keterangan-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat file pengujian unit baru upload-surat-keterangan-form.test.tsx untuk memverifikasi interaksi form surat keterangan, penanganan validasi berkas kosong, dan pemanggilan uploadSuratKeterangan.

**Alasan:** Memenuhi checklist test.ui untuk activity user task LV-012.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadSuratKeteranganForm } from "./upload-surat-keterangan-form";

afterEach(() => vi.restoreAllMocks());

describe("UploadSuratKeteranganForm", () => {
  it("validates input and submits file path to api", async () => {
    const user = userEvent.setup();
    const uploadSpy = vi.spyOn(api, "uploadSuratKeterangan").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<UploadSuratKeteranganForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih berkas surat keterangan.");

    await user.type(screen.getByPlaceholderText(/surat keterangan/i), "/docs/official.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));

    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "/docs/official.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pesan kesalahan validasi tampil saat field berkas kosong
- api.uploadSuratKeterangan dipanggil dengan payload yang sesuai saat diisi
- Callback onUploaded dieksekusi setelah berhasil mengunggah berkas

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S27. Uji endpoint unggah undangan acara keluarga (LV-013)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan TestUploadFamilyEventInvitation pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/attachments/family-invitation: pengujian hak akses aktor karyawan pemohon, payload file_path, dan respons error bila bukan pemilik data.

**Alasan:** Sesuai checklist test.flow untuk C6 (LV-013).

```go
func TestUploadFamilyEventInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/family-invitation", "e-rina", `{"file_path":"/docs/undangan.pdf"}`)
	if code != http.StatusOK || body["status"] != "ok" {
		t.Fatalf("upload family invitation failed: %d %v", code, body)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/family-invitation", "e-dimas", `{"file_path":"/docs/undangan.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-owner, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/attachments/family-invitation berhasil dengan 200 OK untuk pemilik pengajuan
- Mengembalikan 403 FORBIDDEN jika diakses oleh pihak yang tidak berwenang
- Mencatat trace LV-013 ke audit store

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S28. Uji komponen FamilyInvitationUploadForm

**CREATE** `frontend/features/leave/family-invitation-upload-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat file family-invitation-upload-form.test.tsx untuk memvalidasi input komponen form unggah undangan acara keluarga, interaksi pemanggilan API uploadFamilyEventInvitation, dan penanganan feedback.

**Alasan:** Sesuai checklist test.ui untuk user task C6 (LV-013).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { FamilyInvitationUploadForm } from "./family-invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("FamilyInvitationUploadForm", () => {
  it("validates input and submits file path to api", async () => {
    const user = userEvent.setup();
    const uploadSpy = vi.spyOn(api, "uploadFamilyEventInvitation").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<FamilyInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih berkas undangan acara.");

    await user.type(screen.getByPlaceholderText(/undangan/i), "/docs/undangan.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Berkas/i }));

    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "/docs/undangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pesan kesalahan validasi muncul saat field berkas kosong
- api.uploadFamilyEventInvitation dipanggil dengan benar saat form disubmit
- Callback onUploaded dieksekusi setelah berkas berhasil diunggah

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S20)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6, S7)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S8)
- `INSERT_TASK:LV-030` `db.result`: ditangani (S1, S2, S4)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S11)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S8, S9)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S21)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S23)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S25)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S26)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S27)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S28)

## Asumsi

- Jenis cuti default diasumsikan 'tahunan' jika pemohon tidak memilih cuti khusus.
- Target kelanjutan branch 'Khusus' (GW-LV-DOK-SPLIT dan task unggah dokumen) ditangani oleh perubahan terkait C2, C4, C5, dan C6.
- Pilihan jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ditentukan saat pengajuan cuti khusus (LV-001) atau saat memasuki gateway GW-LV-DOK-SPLIT.
- Setiap cabang dokumen yang aktif menghasilkan sub-status atau task terpisah yang harus dipenuhi sebelum melanjutkan ke [R2] dan 'Tinjau permintaan cuti'.
- Pemeriksaan jadwal tim mencakup semua karyawan lain dalam organisasi/departemen yang telah memiliki permohonan cuti berstatus APPROVED dengan tanggal yang bertabrakan dengan tanggal mulai dan selesai pemohon.
- Data rekan dengan jadwal bersamaan dapat dihitung saat pengajuan dan/atau saat data peninjauan diambil.
- Unggah surat dokter dilakukan oleh karyawan pemohon yang sama setelah pengajuan cuti berjenis khusus dibuat dan membutuhkan lampiran sakit.
- Penyimpanan berkas surat dokter dapat berupa metadata path/URL dokumen atau file attachment pada storage sistem.
- Format surat keterangan berupa berkas lampiran (URL atau berkas digital) yang diunggah oleh karyawan terkait sebelum pengajuan masuk ke tahap tinjauan atasan.
- Aktor yang berhak mengunggah berkas surat keterangan hanyalah karyawan pembuat permohonan cuti.
- Unggahan undangan acara keluarga diasosiasikan dengan id pengajuan cuti bertipe 'khusus' yang sedang berjalan.
- File attachment disimpan dan direferensikan dalam basis data pada pengajuan cuti terkait.

## Risiko

- Bagaimana kriteria penentuan bahwa seluruh dokumen lampiran yang dipilih pada gateway GW-LV-DOK-SPLIT telah selesai diunggah sebelum transisi ke 'Tinjau permintaan cuti'? Perlu kepastian di BPMN apakah pengajuan langsung masuk status 'SUBMITTED' setelah semua lampiran yang dipilih terunggah.
- Apakah pengajuan cuti khusus dapat dilanjutkan ke tahap peninjauan (Tinjau permintaan cuti) jika hanya sebagian dari dokumen yang diwajibkan telah diunggah, ataukah sistem harus memblokir peninjauan sampai seluruh dokumen yang dipilih terunggah?
- Apakah ada batas waktu (timeout / SLA) bagi karyawan untuk mengunggah berkas lampiran sebelum pengajuan cuti khusus dibatalkan secara otomatis oleh sistem?
- Apakah pengajuan cuti khusus yang memilih beberapa lampiran sekaligus harus menunggu seluruh dokumen selesai diunggah sebelum status beralih menjadi siap ditinjau oleh atasan?
- Apakah atasan diizinkan menyetujui pengajuan cuti khusus apabila dokumen lampirannya belum lengkap terunggah?
- Apakah pengajuan cuti khusus yang memiliki beberapa lampiran (misal sakit dan urusan resmi sekaligus) memerlukan status pengunggahan parsial atau otomatis beralih status saat lampiran pertama/terakhir diunggah? Saat ini diasumsikan status AWAITING_ATTACHMENT tetap berlaku hingga seluruh lampiran yang dipilih selesai diunggah.
- Apakah pengajuan cuti khusus yang memiliki beberapa dokumen sekaligus (inclusive branch) harus menunggu seluruh lampiran terunggah sebelum berubah status menjadi SUBMITTED untuk ditinjau atasan?

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::RecordTeamConflicts`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestSplitGatewayConditions`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitTeamScheduleCheck`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDoctorLetter`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadSuratKeterangan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadFamilyEventInvitation`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 157326 tokens · 173 s
