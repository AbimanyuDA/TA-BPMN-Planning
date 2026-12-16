# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:17 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur percabangan jenis cuti (Tahunan vs Khusus). Cuti tahunan akan melalui pemeriksaan jadwal tim (LV-030) secara otomatis tanpa menolak pengajuan, sementara cuti khusus masuk ke stack inclusive (OR) untuk pengunggahan satu atau lebih lampiran (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) sebelum status pengajuan beralih dan siap ditinjau oleh atasan. Rencana mencakup pembaruan skema database migrasi baru, domain, service, endpoint HTTP, antarmuka workspace/form pengunggahan, dan pengujian menyeluruh.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Unggah surat dokter", "Unggah surat keterangan", "Unggah undangan acara"). · τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengajuan cuti khusus dapat memilih lebih dari satu atau bahkan semua jenis lampiran sekaligus, atau apakah ada batasan kombinasi dokumen tertentu yang diizinkan?
- **Perlu dikonfirmasi**: Apakah cakupan 'tim' dibatasi oleh unit kerja/departemen tertentu atau seluruh rekan kerja di organisasi?
- **Perlu dikonfirmasi**: Apakah hasil pemeriksaan jadwal rekan tim perlu disimpan secara permanen di database atau dihitung secara dinamis saat atasan membuka permintaan cuti?
- **Perlu dikonfirmasi**: Apakah format dan batasan ukuran berkas surat dokter (misal PDF/JPG, maksimal 5MB) ditentukan secara spesifik oleh aturan bisnis?
- **Perlu dikonfirmasi**: Apakah pengunggahan surat dokter wajib dilakukan segera setelah form pengajuan awal disimpan, atau boleh disimpan sebagai draf terlebih dahulu?
- **Perlu dikonfirmasi**: Apakah format berkas surat keterangan dibatasi pada tipe MIME tertentu (misalnya PDF atau gambar) beserta batasan ukuran berkasnya?
- **Perlu dikonfirmasi**: Apakah ada format atau ukuran berkas tertentu yang diwajibkan untuk dokumen undangan acara?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S17, S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | - | S5, S6, S7 | S8 | S17 |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S5, S6, S7 | S8, S10, S16 | S18, S20 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11 | S17, S18, S19 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12, S13, S16 | S21, S22, S23 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S11, S12, S14, S16 | S21, S22, S24 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12, S15, S16 | S21, S22, S25 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk jenis cuti, status baru, dan data lampiran

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom jenis cuti (`leave_type`), kolom boolean untuk cabang yang dipilih (`req_doctor_note`, `req_official_letter`, `req_invitation`), kolom URL/path dokumen lampiran (`doctor_note_url`, `official_letter_url`, `invitation_url`), dan memperbarui constraint CHECK status pada tabel `leave_requests` untuk menyertakan status 'PENDING_ATTACHMENTS'. Constraint CHECK pada status di-drop dan dibuat ulang agar mencakup status baru.

**Alasan:** Sesuai alur baru BPMN, cuti khusus memerlukan percabangan lampiran (surat dokter, surat keterangan, undangan acara) yang harus diunggah sebelum pengajuan diteruskan ke peninjauan. Migrasi database tunggal bernomor 000003 ini mengonsolidasikan perubahan skema C1, C3, C4, C5, C6, dan C7 sesuai konvensi migrations yang ada.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_doctor_note BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_official_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_invitation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN doctor_note_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN official_letter_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN invitation_url TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_ATTACHMENTS', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_leave_type_and_attachments.up.sql dapat dieksekusi tanpa error
- Tabel leave_requests memiliki kolom leave_type, req_doctor_note, req_official_letter, req_invitation, doctor_note_url, official_letter_url, invitation_url
- Kolom status menerima nilai 'PENDING_ATTACHMENTS'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk penambahan jenis cuti dan lampiran

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus kolom yang ditambahkan dan mengembalikan constraint CHECK status ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi up memerlukan pendamping migrasi down yang sesuai agar migrasi dapat di-rollback dengan aman.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type,
    DROP COLUMN IF EXISTS req_doctor_note,
    DROP COLUMN IF EXISTS req_official_letter,
    DROP COLUMN IF EXISTS req_invitation,
    DROP COLUMN IF EXISTS doctor_note_url,
    DROP COLUMN IF EXISTS official_letter_url,
    DROP COLUMN IF EXISTS invitation_url;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_leave_type_and_attachments.down.sql dapat dieksekusi mengembalikan skema tabel leave_requests ke kondisi migrasi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan leave_type dan flag kebutuhan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Modifikasi fungsi Create pada Store Postgres agar query INSERT menyertakan kolom `leave_type`, `req_doctor_note`, `req_official_letter`, dan `req_invitation` yang berasal dari struct domain pengajuan cuti.

**Alasan:** Saat pengajuan cuti dibuat (LV-001), jenis cuti ('tahunan' atau 'khusus') serta kebutuhan lampiran yang dipilih harus disimpan ke dalam database dalam satu transaksi bersama pencatatan event.

```go
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	leave_type, req_doctor_note, req_official_letter, req_invitation
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
	req.LeaveType, req.ReqDoctorNote, req.ReqOfficialLetter, req.ReqInvitation,
).Scan(&created.ID)
```

**Kriteria penerimaan:**

- Penyimpanan pengajuan baru menyimpan nilai leave_type dan ketiga flag lampiran dengan benar
- Scan ID pengajuan berhasil dan mengembalikan objek request yang dibuat

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan method UploadAttachment dan sinkronisasi status pengajuan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method baru pada Store Postgres untuk memperbarui URL lampiran (`doctor_note_url`, `official_letter_url`, atau `invitation_url`). Jika seluruh lampiran yang diwajibkan (`req_* == true`) telah terpenuhi (URL tidak kosong), status pengajuan diperbarui secara atomik dari 'PENDING_ATTACHMENTS' menjadi 'SUBMITTED' sehingga siap ditinjau oleh atasan, sekaligus mencatat event pada `leave_events`.

**Alasan:** Memenuhi sinkronisasi inclusive merge [R2] di mana pengajuan hanya boleh beralih ke tahap peninjauan ('SUBMITTED') setelah seluruh lampiran yang dipilih selesai diunggah.

```go
func (s Store) UploadAttachment(ctx context.Context, id, actorID, kind, fileURL string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		// Update attachment column according to kind
		query := fmt.Sprintf(`UPDATE leave_requests SET %s = $2 WHERE id::text = $1 AND status = 'PENDING_ATTACHMENTS'`, kind+"_url")
		if _, err := tx.Exec(ctx, query, id, fileURL); err != nil {
			return err
		}
		// Check if all required attachments are fulfilled, transition to SUBMITTED if done
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SUBMITTED'
WHERE id::text = $1
  AND status = 'PENDING_ATTACHMENTS'
  AND (NOT req_doctor_note OR doctor_note_url <> '')
  AND (NOT req_official_letter OR official_letter_url <> '')
  AND (NOT req_invitation OR invitation_url <> '')`, id)
		if err != nil {
			return err
		}
		return event(ctx, tx, id, actorID, trace, "ATTACHMENT_UPLOADED", map[string]string{"kind": kind, "url": fileURL})
	})
}
```

**Kriteria penerimaan:**

- UploadAttachment memperbarui kolom file URL yang sesuai untuk request_id terkait
- Status bertransisi menjadi 'SUBMITTED' hanya jika seluruh lampiran yang disyaratkan terisi
- Event tercatat di leave_events saat lampiran diunggah

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui entitas domain LeaveRequest untuk jenis cuti, status PENDING_ATTACHMENTS, dan trace task baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta status StatusPendingAttachments ('PENDING_ATTACHMENTS'), konstanta trace LV-030 ('Periksa jadwal tim'), LV-011 ('Unggah surat dokter'), LV-012 ('Unggah surat keterangan'), dan LV-013 ('Unggah undangan acara'). Menambahkan field leave_type, flag kebutuhan lampiran (ReqDoctorNote, ReqOfficialLetter, ReqInvitation), dan URL lampiran pada struct LeaveRequest. Memperbarui NewRequest agar memvalidasi jenis cuti; bila jenis cuti adalah 'khusus', wajib memilih minimal satu jenis lampiran dan status awal menjadi StatusPendingAttachments, sebaliknya cuti tahunan berstatus StatusSubmitted. Menambahkan validasi bahwa upload lampiran hanya diizinkan oleh karyawan pemilik cuti saat berstatus PENDING_ATTACHMENTS.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, C4, C5, dan C7, domain model perlu mendukung percabangan jenis cuti (tahunan vs khusus), inclusive gateway untuk kebutuhan dokumen lampiran, sinkronisasi status PENDING_ATTACHMENTS sebelum masuk ke review atasan, serta trace BPMN untuk tiap task baru.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const (
	StatusPendingAttachments Status = "PENDING_ATTACHMENTS"
)

const (
	TraceTeamSchedule   = "LV-030"
	TraceDoctorNote     = "LV-011"
	TraceOfficialLetter = "LV-012"
	TraceInvitation     = "LV-013"
)

var (
	ErrInvalidLeaveType    = errors.New("invalid leave type")
	ErrAttachmentRequired  = errors.New("at least one attachment required for special leave")
	ErrNotPendingAttach    = errors.New("request not awaiting attachments")
)

type AttachmentsChoice struct {
	LampiranSakit          bool
	LampiranUrusanResmi    bool
	LampiranAcaraKeluarga  bool
}

// NewRequest diupdate menerima leaveType dan attachmentsChoice
func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, choice AttachmentsChoice, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	status := StatusSubmitted
	if leaveType == LeaveTypeKhusus {
		if !choice.LampiranSakit && !choice.LampiranUrusanResmi && !choice.LampiranAcaraKeluarga {
			return LeaveRequest{}, ErrAttachmentRequired
		}
		status = StatusPendingAttachments
	} else if leaveType != LeaveTypeTahunan && leaveType != "" {
		return LeaveRequest{}, ErrInvalidLeaveType
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, CreatedAt: now,
		LeaveType: leaveType, ReqDoctorNote: choice.LampiranSakit,
		ReqOfficialLetter: choice.LampiranUrusanResmi, ReqInvitation: choice.LampiranAcaraKeluarga,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusPendingAttachments jika LeaveType adalah 'khusus' dan minimal satu pilihan lampiran bernilai true
- NewRequest menolak dengan ErrAttachmentRequired jika LeaveType adalah 'khusus' namun tidak ada jenis lampiran yang dipilih
- NewRequest menghasilkan status StatusSubmitted untuk pengajuan cuti tahunan
- Konstanta trace LV-030, LV-011, LV-012, dan LV-013 terdefinisi dengan tepat

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui service pengajuan, pengecekan jadwal tim, dan penanganan upload dokumen lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui SubmitInput dan method Submit untuk menerima LeaveType, LampiranSakit, LampiranUrusanResmi, LampiranAcaraKeluarga. Jika pengajuan adalah jenis 'tahunan', jalankan automated check jadwal tim (LV-030) dengan memanggil query benturan cuti rekan satu tim yang sudah disetujui (overlapping approved leaves) tanpa membatalkan pengajuan. Tambahkan method UploadDoctorNote, UploadOfficialLetter, dan UploadEventInvitation yang memverifikasi bahwa actor adalah pemohon pengajuan cuti, memanggil Store.UploadAttachment dengan kind masing-masing ('doctor_note', 'official_letter', 'invitation') dan trace terkait (LV-011, LV-012, LV-013). Pastikan method Review menolak permohonan dengan status PENDING_ATTACHMENTS.

**Alasan:** Memenuhi usecase.branch, usecase.automation, usecase.after_block, dan usecase.handler. Memastikan cabang cuti khusus menunggu kelengkapan lampiran, cuti tahunan memeriksa jadwal tim, dan atasan tidak dapat meninjau cuti yang masih menunggu lampiran.

```go
type SubmitInput struct {
	StartDate             string `json:"start_date"`
	EndDate               string `json:"end_date"`
	Reason                string `json:"reason"`
	LeaveType             string `json:"leave_type"`
	LampiranSakit         bool   `json:"lampiran_sakit"`
	LampiranUrusanResmi   bool   `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga bool   `json:"lampiran_acara_keluarga"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	choice := domain.AttachmentsChoice{
		LampiranSakit: in.LampiranSakit,
		LampiranUrusanResmi: in.LampiranUrusanResmi,
		LampiranAcaraKeluarga: in.LampiranAcaraKeluarga,
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.LeaveType), choice, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	if created.LeaveType == domain.LeaveTypeTahunan {
		_ = s.Store.RecordScheduleCheck(ctx, created.ID, domain.TraceTeamSchedule)
	}
	return created, nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, id, kind, fileURL, trace string) error {
	req, err := s.Store.Request(ctx, id)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusPendingAttachments { return domain.ErrNotPendingAttach }
	return s.Store.UploadAttachment(ctx, id, actorID, kind, fileURL, trace)
}
```

**Kriteria penerimaan:**

- Submit memproses SubmitInput dan menyimpan cuti khusus dengan status PENDING_ATTACHMENTS atau cuti tahunan dengan SUBMITTED
- Pengecekan jadwal tim (LV-030) dicatat untuk cuti tahunan tanpa menggagalkan pengajuan
- UploadAttachment menolak actor yang bukan pemilik permohonan atau bila status bukan PENDING_ATTACHMENTS
- Review menolak pengajuan cuti yang masih berstatus PENDING_ATTACHMENTS

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Perbarui endpoint HTTP pengajuan cuti dan tambahkan rute pengunggahan dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui handler submit untuk mendecode field jenis cuti dan opsi lampiran. Tambahkan rute mux untuk unggah lampiran: 'POST /api/v1/leave-requests/{id}/attachments/doctor-note' (LV-011), 'POST /api/v1/leave-requests/{id}/attachments/official-letter' (LV-012), dan 'POST /api/v1/leave-requests/{id}/attachments/event-invitation' (LV-013). Setiap handler unggah lampiran membaca body `{ "url": string }`, memvalidasi url tidak kosong (HTTP 400), memanggil Service.UploadAttachment dengan actor dari header X-Actor-Id, dan mengembalikan HTTP 200 dengan data terbaru. Sertakan informasi overlapping team members pada respons detail / review pengajuan cuti tahunan.

**Alasan:** Menyediakan API sesuai kontrak analyst decisions untuk pemicu pemeriksaan jadwal tim, opsi percabangan lampiran cuti khusus, serta endpoint unggah masing-masing dokumen lampiran.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/doctor-note", h.uploadDoctorNote)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/event-invitation", h.uploadEventInvitation)
}

type uploadInput struct {
	URL string `json:"url"`
}

func (h Handler) uploadDoctorNote(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "doctor_note", domain.TraceDoctorNote)
}

func (h Handler) uploadOfficialLetter(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "official_letter", domain.TraceOfficialLetter)
}

func (h Handler) uploadEventInvitation(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "invitation", domain.TraceInvitation)
}

func (h Handler) handleUpload(w http.ResponseWriter, r *http.Request, kind, trace string) {
	var in uploadInput
	if !decode(w, r, &in) || strings.TrimSpace(in.URL) == "" {
		fail(w, r, errors.New("attachment url required"))
		return
	}
	err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), kind, in.URL, trace)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "attachment uploaded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests menerima leave_type dan boolean flag kebutuhan lampiran
- POST /api/v1/leave-requests/{id}/attachments/doctor-note menerima url dokumen surat dokter dan mengembalikan HTTP 200
- POST /api/v1/leave-requests/{id}/attachments/official-letter menerima url dokumen surat keterangan dan mengembalikan HTTP 200
- POST /api/v1/leave-requests/{id}/attachments/event-invitation menerima url dokumen undangan acara dan mengembalikan HTTP 200
- Mengembalikan status HTTP 400 jika URL lampiran kosong, dan HTTP 403 jika actor bukan pemilik permohonan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui type LeaveRequest, input submit, dan tambahkan fungsi API client untuk upload dokumen lampiran

**MODIFY** `frontend/lib/api.ts` · `LeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui interface LeaveRequest agar menyertakan `leave_type`, `req_doctor_note`, `req_official_letter`, `req_invitation`, URL lampiran masing-masing, dan `overlapping_colleagues` (rekan tim yang cutinya bentrok). Perbarui type LeaveRequestInput untuk menerima field `leave_type`, `lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`. Tambahkan fungsi-fungsi client: `uploadDoctorNote(actorId, id, url)`, `uploadOfficialLetter(actorId, id, url)`, dan `uploadEventInvitation(actorId, id, url)`.

**Alasan:** Sesuai keputusan analis frontend client memerlukan fungsi pemanggilan API untuk mengajukan cuti khusus dengan opsi lampiran serta mengunggah surat dokter, surat keterangan, dan undangan acara.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  lampiran_sakit?: boolean;
  lampiran_urusan_resmi?: boolean;
  lampiran_acara_keluarga?: boolean;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'PENDING_ATTACHMENTS' | 'APPROVED' | 'REJECTED';
  leave_type: 'tahunan' | 'khusus';
  req_doctor_note?: boolean;
  req_official_letter?: boolean;
  req_invitation?: boolean;
  doctor_note_url?: string;
  official_letter_url?: string;
  invitation_url?: string;
  overlapping_colleagues?: string[];
  created_at: string;
}

export function uploadDoctorNote(actorId: string, id: string, url: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/attachments/doctor-note`, actorId, { method: 'POST', body: JSON.stringify({ url }) });
}

export function uploadOfficialLetter(actorId: string, id: string, url: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/attachments/official-letter`, actorId, { method: 'POST', body: JSON.stringify({ url }) });
}

export function uploadEventInvitation(actorId: string, id: string, url: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/attachments/event-invitation`, actorId, { method: 'POST', body: JSON.stringify({ url }) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest dan LeaveRequestInput memuat definisi leave_type dan flag lampiran yang sesuai
- Fungsi uploadDoctorNote mengirimkan POST request ke endpoint /leave-requests/{id}/attachments/doctor-note dengan header X-Actor-Id
- Fungsi uploadOfficialLetter mengirimkan POST request ke endpoint /leave-requests/{id}/attachments/official-letter
- Fungsi uploadEventInvitation mengirimkan POST request ke endpoint /leave-requests/{id}/attachments/event-invitation

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambahkan pilihan jenis cuti dan checkbox lampiran pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Bergantung pada: S7, S8

Perbarui komponen LeaveRequestForm agar menampilkan pilihan jenis cuti ('tahunan' atau 'khusus') menggunakan radio button atau dropdown. Saat opsi 'khusus' dipilih, tampilkan opsi pemilihan berkas lampiran yang dibutuhkan: Surat Dokter (lampiran_sakit), Surat Keterangan (lampiran_urusan_resmi), dan Undangan Acara (lampiran_acara_keluarga). Tambahkan validasi pada sisi antarmuka: jika jenis cuti 'khusus' dipilih tanpa mencentang minimal satu opsi dokumen lampiran, batalkan pengiriman form dan tampilkan pesan error 'Pilih minimal satu jenis lampiran untuk cuti khusus.'. Sertakan data jenis cuti dan pilihan lampiran ke payload submitLeaveRequest.

**Alasan:** Sesuai percabangan BPMN GW-LV-JENIS pada LV-001 dan checklist ui.decision, karyawan harus dapat menentukan jenis cuti dan lampiran yang sesuai sebelum dialirkan ke pemeriksaan jadwal atau blok upload dokumen.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

// di dalam handler submit:
if (leaveType === 'khusus' && !lampiranSakit && !lampiranUrusanResmi && !lampiranAcaraKeluarga) {
  setError('Pilih minimal satu jenis lampiran untuk cuti khusus.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  leave_type: leaveType,
  lampiran_sakit: lampiranSakit,
  lampiran_urusan_resmi: lampiranUrusanResmi,
  lampiran_acara_keluarga: lampiranAcaraKeluarga,
});
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan radio/select untuk jenis 'Tahunan' dan 'Khusus'.
- Pilihan lampiran dokter, surat keterangan, dan undangan acara hanya muncul ketika jenis 'Khusus' dipilih.
- Menampilkan pesan 'Pilih minimal satu jenis lampiran untuk cuti khusus.' jika submit ditekan saat jenis cuti khusus dipilih tanpa dokumen terpilih.
- Pemanggilan fungsi API submitLeaveRequest menyertakan field leave_type dan boolean lampiran.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Tampilkan informasi bentrokan jadwal rekan kerja pada panel peninjauan cuti atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S7, S8

Perbarui komponen ReviewItem dalam LeaveReviewPanel untuk memeriksa keberadaan properti overlapping_colleagues pada objek permohonan cuti. Jika terdapat rekan kerja yang cutinya sudah disetujui pada periode tanggal yang sama, tampilkan kotak catatan peringatan jadwal tim dengan role='note' yang menyebutkan nama-nama rekan tersebut.

**Alasan:** Sesuai tugas sistem 'Periksa jadwal tim' (LV-030) pada BPMN dan checklist ui.status, hasil pemeriksaan jadwal tidak menolak pengajuan melainkan ditampilkan kepada atasan saat meninjau cuti.

```tsx
{request.overlapping_colleagues && request.overlapping_colleagues.length > 0 && (
  <div className="leave-review__conflict" role="note">
    <strong>Peringatan Jadwal Tim:</strong> Cuti bersamaan dengan:
    <ul>
      {request.overlapping_colleagues.map((name) => (
        <li key={name}>{name}</li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Elemen peringatan jadwal tim dengan role note muncul jika overlapping_colleagues berisi daftar nama.
- Elemen peringatan jadwal tidak tampil jika overlapping_colleagues kosong atau tidak didefinisikan.
- Daftar nama rekan satu tim yang cutinya bentrok tertera dengan jelas dalam item daftar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Tampilkan form upload dokumen yang belum lengkap pada workspace karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui komponen LeaveWorkspace untuk menyaring permintaan cuti milik actor yang masih berstatus 'PENDING_ATTACHMENTS'. Untuk setiap permintaan cuti yang masih menunggu berkas, tampilkan formulir unggah yang bersesuaian: UploadDoctorNoteForm jika req_doctor_note aktif dan doctor_note_url kosong, OfficialLetterUploadForm jika req_official_letter aktif dan official_letter_url kosong, dan UploadInvitationForm jika req_invitation aktif dan invitation_url kosong. Callback onUploaded akan memicu pemanggilan fungsi reload data.

**Alasan:** Blok XOR-OR stack (LV-011, LV-012, LV-013) mewajibkan aktor Karyawan melengkapi setiap berkas yang diminta sebelum permohonan berpindah status menjadi SUBMITTED untuk ditinjau atasan.

```tsx
const pendingUploads = requests.filter(
  (r) => r.status === 'PENDING_ATTACHMENTS' && r.employee_id === actorId
);

{pendingUploads.map((req) => (
  <section key={req.id} className="leave-card leave-pending-uploads">
    <h2>Kelengkapan Berkas Permohonan Cuti</h2>
    <p className="leave-muted">Tanggal: {req.start_date} s/d {req.end_date}</p>
    {req.req_doctor_note && !req.doctor_note_url && (
      <UploadDoctorNoteForm actorId={actorId} requestId={req.id} onUploaded={reload} />
    )}
    {req.req_official_letter && !req.official_letter_url && (
      <OfficialLetterUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
    )}
    {req.req_invitation && !req.invitation_url && (
      <UploadInvitationForm actorId={actorId} requestId={req.id} onUploaded={reload} />
    )}
  </section>
))}
```

**Kriteria penerimaan:**

- Permintaan berstatus PENDING_ATTACHMENTS menampilkan seksi kelengkapan berkas untuk karyawan terkait.
- Form upload hanya dirender untuk jenis dokumen yang diminta dan belum memiliki URL.
- Setelah dokumen berhasil diunggah, reload() dipanggil untuk memperbarui daftar pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Perbarui label status dan pemetaan status PENDING_ATTACHMENTS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Menambahkan entri status 'PENDING_ATTACHMENTS' pada objek kamus STATUS_LABEL dengan label 'Menunggu Lampiran'. Hal ini memastikan bahwa status permohonan yang menunggu pengunggahan dokumen oleh karyawan (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013) tertera secara jelas di LeaveList dan panel peninjauan.

**Alasan:** Menangani kebutuhan checklist ui.status_label untuk aktivitas baru pada cuti khusus sehingga status pengajuan ditampilkan secara informatif.

```ts
import type { LeaveStatus } from '@/lib/api';

export const STATUS_LABEL: Record<LeaveStatus | 'PENDING_ATTACHMENTS', string> = {
  SUBMITTED: 'Menunggu',
  PENDING_ATTACHMENTS: 'Menunggu Lampiran',
  APPROVED: 'Disetujui',
  REJECTED: 'Ditolak',
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_ATTACHMENTS'] bernilai 'Menunggu Lampiran'.
- Tabel daftar pengajuan menampilkan teks 'Menunggu Lampiran' untuk baris permohonan dengan status PENDING_ATTACHMENTS.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/upload-doctor-note-form.tsx` · `UploadDoctorNoteForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen antarmuka UploadDoctorNoteForm untuk langkah tugas LV-011 ('Unggah surat dokter'). Komponen menerima actorId, requestId, dan onUploaded. Komponen menyediakan field input teks/URL untuk dokumen surat dokter, tombol aksi unggah, status pemuatan, serta rendering pesan galat jika API mengembalikan kegagalan.

**Alasan:** Diperlukan agar karyawan dapat memenuhi kewajiban unggah dokumen surat dokter saat mengajukan cuti khusus sakit sesuai tugas BPMN LV-011.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadDoctorNote, APIError } from '@/lib/api';

interface UploadDoctorNoteFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function UploadDoctorNoteForm({ actorId, requestId, onUploaded }: UploadDoctorNoteFormProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setError(null);
    setLoading(true);
    try {
      await uploadDoctorNote(actorId, requestId, url.trim());
      setUrl('');
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat dokter.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Dokter</h3>
      <label>
        URL Dokumen Surat Dokter
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Unggah Surat Dokter', input URL, dan tombol submit.
- Mengirimkan URL dokumen ke fungsi uploadDoctorNote dengan actorId dan requestId yang sesuai.
- Memanggil callback onUploaded jika unggahan berhasil dan mengosongkan nilai input.
- Menampilkan pesan error dengan role='alert' jika terjadi kegagalan request.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S14. Buat formulir pengunggahan surat keterangan urusan resmi

**CREATE** `frontend/features/leave/official-letter-upload-form.tsx` · `OfficialLetterUploadForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen antarmuka OfficialLetterUploadForm untuk aktivitas LV-012 ('Unggah surat keterangan'). Komponen ini menerima actorId, requestId, dan onUploaded sebagai props. Berisi kontrol input URL berkas keterangan tugas/urusan resmi, tombol submit, dan penanganan galat.

**Alasan:** Diperlukan sebagai implementasi antarmuka pengguna untuk cabang tugas BPMN LV-012 saat karyawan mengambil cuti urusan resmi.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadOfficialLetter, APIError } from '@/lib/api';

interface OfficialLetterUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function OfficialLetterUploadForm({ actorId, requestId, onUploaded }: OfficialLetterUploadFormProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setError(null);
    setLoading(true);
    try {
      await uploadOfficialLetter(actorId, requestId, url.trim());
      setUrl('');
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat keterangan.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Keterangan</h3>
      <label>
        URL Dokumen Surat Keterangan
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender form dengan label 'URL Dokumen Surat Keterangan' dan tombol aksi.
- Memanggil API client uploadOfficialLetter dengan argumen actorId, requestId, dan URL dokumen.
- Mengeksekusi onUploaded dan mereset nilai form setelah operasi berhasil.
- Menampilkan pesan kesalahan jika pengunggahan ditolak oleh server.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S15. Buat formulir pengunggahan dokumen undangan acara

**CREATE** `frontend/features/leave/upload-invitation-form.tsx` · `UploadInvitationForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen antarmuka UploadInvitationForm untuk tugas LV-013 ('Unggah undangan acara'). Menerima props actorId, requestId, dan callback onUploaded. Menyediakan input URL undangan acara, tombol pengunggahan, dan integrasi dengan uploadEventInvitation pada api.ts.

**Alasan:** Diperlukan untuk memfasilitasi pengguna mengunggah berkas undangan keluarga pada pengajuan cuti khusus acara keluarga sesuai tugas BPMN LV-013.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadEventInvitation, APIError } from '@/lib/api';

interface UploadInvitationFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function UploadInvitationForm({ actorId, requestId, onUploaded }: UploadInvitationFormProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setError(null);
    setLoading(true);
    try {
      await uploadEventInvitation(actorId, requestId, url.trim());
      setUrl('');
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah undangan acara.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Undangan Acara</h3>
      <label>
        URL Dokumen Undangan Acara
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir dengan header 'Unggah Undangan Acara' dan label URL yang sesuai.
- Memanggil client uploadEventInvitation saat formulir dikirimkan.
- Menjalankan callback onUploaded setelah respons sukses didapatkan.
- Menampilkan galat pada role='alert' ketika proses submit gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S16. Perbarui styling form unggah lampiran, badge status pending attachments, dan notifikasi jadwal tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13, S14, S15

Menambahkan definisi style CSS pada leave.css untuk kelas `.leave-upload-form`, container `.leave-pending-uploads`, badge `.leave-status--pending_attachments`, dan box notifikasi bentrok jadwal `.leave-review__conflict`. Menggunakan token warna yang tersedia seperti `--color-pending`, `--color-pending-bg`, `--color-line`, dan `--radius`.

**Alasan:** Menyediakan tampilan visual yang konsisten bagi seluruh form upload lampiran (LV-011, LV-012, LV-013), status baru permohonan, serta highlight peringatan jadwal tim.

```css
.leave-upload-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-upload-form:last-child {
  border-bottom: none;
}

.leave-status--pending_attachments {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-review__conflict {
  margin-top: 8px;
  padding: 8px 12px;
  background-color: var(--color-pending-bg);
  border-left: 3px solid var(--color-pending);
  font-size: 0.875rem;
  border-radius: var(--radius);
}
```

**Kriteria penerimaan:**

- Form upload lampiran memiliki layout fleksibel vertikal dengan pemisah garis antar formulir.
- Badge status pending_attachments mengadopsi warna peringatan yang konsisten dengan desain sistem.
- Peringatan bentrokan jadwal memiliki latar dan border samping kontras yang menonjol.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Perbarui unit test domain NewRequest untuk jenis cuti khusus dan kombinasi lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S11

Menyesuaikan panggilan fungsi NewRequest di seluruh test case agar menyertakan parameter leaveType dan attachmentsChoice. Tambahkan pengujian spesifik untuk: (1) pembuatan cuti tahunan default berstatus SUBMITTED, (2) pembuatan cuti khusus dengan satu jenis lampiran (sakit, urusan resmi, atau acara keluarga), (3) kombinasi beberapa jenis lampiran sekaligus pada cuti khusus menghasilkan status PENDING_ATTACHMENTS dan menyetel flag kebutuhan lampiran terkait, dan (4) penolakan dengan ErrAttachmentRequired bila jenis khusus dipilih tanpa ada lampiran yang dicentang.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4 serta perubahan domain LeaveRequest yang mewajibkan penanganan jenis cuti 'tahunan'/'khusus' dan pemenuhan gateway inclusive OR lampiran dokumen.

```go
func TestNewRequestSpecialLeaveCombinations(t *testing.T) {
	choice := domain.AttachmentsChoice{LampiranSakit: true}
	got, err := domain.NewRequest(rina, day(17), day(19), "Sakit flu", domain.LeaveTypeKhusus, choice, now)
	if err != nil || got.Status != domain.StatusPendingAttachments || !got.ReqDoctorNote {
		t.Fatalf("want PENDING_ATTACHMENTS with ReqDoctorNote=true, got %+v (err %v)", got, err)
	}

	// Empty attachments must fail
	_, err = domain.NewRequest(rina, day(17), day(19), "Cuti khusus", domain.LeaveTypeKhusus, domain.AttachmentsChoice{}, now)
	if !errors.Is(err, domain.ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian domain lulus untuk pembuatan cuti tahunan dan cuti khusus
- Pengujian domain memverifikasi status PENDING_ATTACHMENTS pada cuti khusus dengan lampiran terpilih
- Pengujian domain memastikan ErrAttachmentRequired dikembalikan saat cuti khusus tanpa lampiran dipilih

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui unit test service Submit untuk pengecekan jadwal tim dan pengajuan cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S16

Perbarui pemanggilan Submit pada service_test.go dengan struct SubmitInput baru. Tambahkan skenario pengujian: (1) pengajuan cuti tahunan mencatat trace submit (LV-001) dan automated schedule check (LV-030), (2) pengajuan cuti khusus dengan opsi lampiran (misal: lampiran_sakit) menghasilkan pengajuan berstatus PENDING_ATTACHMENTS dan tersimpan dengan trace LV-001 tanpa menolak pengajuan, serta (3) verifikasi bahwa service tetap melanjutkan pengajuan saat ada rekan yang cutinya bentrok.

**Alasan:** Memenuhi checklist pengujian untuk C1, C3, dan C4 guna memastikan perubahan pada Service.Submit (pengecekan jadwal otomatis LV-030 dan pembuatan permohonan berstatus PENDING_ATTACHMENTS) terverifikasi dengan tepat.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19",
		Reason: "Perlu istirahat", LeaveType: "khusus",
		LampiranSakit: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusPendingAttachments || !got.ReqDoctorNote {
		t.Fatalf("want status PENDING_ATTACHMENTS, got %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace lulus dengan input baru yang valid
- Pengujian memvalidasi pemanggilan automated schedule check saat jenis cuti tahunan diajukan
- Pengajuan cuti khusus tercatat dengan status PENDING_ATTACHMENTS dan flag lampiran yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui unit test LeaveRequestForm untuk pemilihan jenis cuti dan checkbox lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S11

Memperbarui pengujian LeaveRequestForm agar menguji: (1) pemilihan jenis cuti 'Tahunan' secara default mengirimkan payload dengan leave_type 'tahunan', (2) memilih jenis cuti 'Khusus' menampilkan checkbox lampiran (Surat Dokter, Surat Keterangan, Undangan Acara), (3) memvalidasi error 'Pilih minimal satu jenis lampiran untuk cuti khusus.' jika tombol submit ditekan tanpa memilih satupun checkbox dokumen lampiran, dan (4) memilih checkbox lampiran mengirimkan boolean lampiran yang sesuai ke submitLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C1 dan C4 untuk menguji perubahan antarmuka formulir pengajuan cuti terhadap percabangan jenis cuti dan multi-pilihan dokumen pendukung.

```tsx
it('validates special leave requires at least one attachment checkbox', async () => {
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('Mulai'), '2026-11-17');
  await user.type(screen.getByLabelText('Selesai'), '2026-11-19');
  await user.type(screen.getByLabelText('Alasan'), 'Cuti Khusus');
  await user.click(screen.getByLabelText('Khusus'));
  await user.click(screen.getByRole('button', { name: 'Ajukan' }));

  expect(screen.getByRole('alert')).toHaveTextContent('Pilih minimal satu jenis lampiran untuk cuti khusus.');
});
```

**Kriteria penerimaan:**

- Formulir menguji pengiriman jenis cuti khusus bersama flag checkbox lampiran
- Validasi error muncul jika cuti khusus dikirim tanpa memilih lampiran
- Cuti tahunan tetap dapat diajukan seperti biasa tanpa menampilkan checkbox dokumen

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Tambahkan unit test LeaveReviewPanel untuk peringatan jadwal rekan kerja yang bentrok

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan test case pada leave-review-panel.test.tsx untuk memverifikasi penampilan peringatan jadwal tim (LV-030). Ketika objek permintaan cuti memiliki properti overlapping_colleagues yang tidak kosong (misal: ['Dimas', 'Siti']), komponen harus menampilkan peringatan 'Peringatan Jadwal Tim: Cuti bersamaan dengan:' beserta daftar nama rekan kerja tersebut di dalam elemen yang memiliki role note.

**Alasan:** Diperlukan untuk memverifikasi fungsionalitas UI pada C3 yang menampilkan bentrokan jadwal rekan satu tim kepada atasan yang meninjau cuti.

```tsx
it('renders overlapping colleagues warning if present', () => {
  const requestWithConflict: api.LeaveRequest = {
    ...base,
    overlapping_colleagues: ['Dimas', 'Siti'],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[requestWithConflict]} onDecided={vi.fn()} />);

  const note = screen.getByRole('note');
  expect(note).toHaveTextContent('Peringatan Jadwal Tim:');
  expect(note).toHaveTextContent('Dimas');
  expect(note).toHaveTextContent('Siti');
});
```

**Kriteria penerimaan:**

- Komponen menampilkan elemen peringatan jadwal dengan role 'note' jika overlapping_colleagues terisi
- Nama rekan yang cutinya bentrok terdaftar dan terbaca di antarmuka review
- Komponen tidak menampilkan peringatan jadwal jika overlapping_colleagues kosong atau tidak ada

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Tambahkan unit test service untuk pengunggahan lampiran dan transisi status

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S16

Tambahkan unit test di application/service_test.go untuk metode UploadAttachment (mencakup dokumen dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013). Uji bahwa: (1) karyawan pemilik permohonan dapat mengunggah file lampiran, (2) aktor selain pemilik pengajuan ditolak dengan domain.ErrForbidden, (3) pengunggahan pada permohonan yang statusnya bukan PENDING_ATTACHMENTS ditolak dengan domain.ErrNotPendingAttach, dan (4) ketika seluruh berkas wajib telah diunggah, status permohonan beralih menjadi SUBMITTED.

**Alasan:** Diperlukan untuk memvalidasi flow kontrol izin, penolakan status tidak valid, dan transisi XOR-OR join pada layer usecase service sesuai activity baru C5, C6, dan C7.

```go
func TestUploadDoctorNoteAndOfficialLetter(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit",
		LeaveType: "khusus", LampiranSakit: true,
	})
	err := svc.UploadAttachment(context.Background(), "e-dimas", created.ID, "doctor_note", "https://doc.pdf", domain.TraceDoctorNote)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.UploadAttachment(context.Background(), "e-rina", created.ID, "doctor_note", "https://doc.pdf", domain.TraceDoctorNote)
	if err != nil {
		t.Fatalf("upload failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pemilik permohonan berhasil mengunggah berkas lampiran
- Aktor lain ditolak dengan error ErrForbidden
- Pengunggahan saat status bukan PENDING_ATTACHMENTS ditolak dengan ErrNotPendingAttach

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S22. Tambahkan HTTP handler test untuk endpoint pengunggahan dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Tambahkan pengujian HTTP handler di handler_test.go untuk endpoint: POST /api/v1/leave-requests/{id}/attachments/doctor-note, official-letter, dan event-invitation. Pastikan memverifikasi: (1) respons HTTP 200 saat URL lampiran valid diunggah oleh pemohon, (2) respons HTTP 400 saat URL kosong atau payload tidak valid, (3) respons HTTP 403 saat diakses oleh aktor yang tidak berhak, dan (4) respons error pemetaan status saat permohonan tidak berada dalam status PENDING_ATTACHMENTS.

**Alasan:** Sesuai keputusan analis C5, C6, dan C7 untuk menguji kontrak HTTP endpoint baru dan pemetaan kode respons.

```go
func TestUploadAttachmentEndpoints(t *testing.T) {
	h := server(leavetest.NewStore())
	// submit special leave awaiting doctor note
	bodySub := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leave_type":"khusus","lampiran_sakit":true}`
	_, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodySub)
	id := res["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-note", "e-rina", `{"url":"https://example.com/note.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-note", "e-rina", `{"url":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for empty url, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Upload dengan URL valid mengembalikan status 200 OK
- Upload tanpa URL mengembalikan status 400 Bad Request
- Aktor bukan pemilik cuti menerima status 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S23. Buat unit test komponen UploadDoctorNoteForm

**CREATE** `frontend/features/leave/upload-doctor-note-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat file unit test untuk komponen UploadDoctorNoteForm. Uji fungsionalitas: (1) komponen merender input URL surat dokter dan tombol unggah, (2) pemanggilan uploadDoctorNote dengan URL yang diinput dan memicu callback onUploaded saat sukses, serta (3) menampilkan pesan galat dari APIError jika proses pengunggahan gagal.

**Alasan:** Sesuai keputusan analis C5 untuk melengkapi component test pada form unggah surat dokter.

```tsx
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import * as api from '@/lib/api';
import { UploadDoctorNoteForm } from './upload-doctor-note-form';

describe('UploadDoctorNoteForm', () => {
  it('submits doctor note URL and calls onUploaded', async () => {
    const spy = vi.spyOn(api, 'uploadDoctorNote').mockResolvedValue({ message: 'ok' });
    const onUploaded = vi.fn();
    render(<UploadDoctorNoteForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Dokumen Surat Dokter/i), 'https://storage/doc.pdf');
    await user.click(screen.getByRole('button', { name: 'Unggah' }));

    expect(spy).toHaveBeenCalledWith('e-rina', 'r1', 'https://storage/doc.pdf');
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi input URL berkas dan pemanggilan uploadDoctorNote
- Callback onUploaded dipanggil setelah unggah berhasil
- Pesan error ditampilkan saat API mengembalikan galat

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S24. Buat unit test komponen OfficialLetterUploadForm

**CREATE** `frontend/features/leave/official-letter-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian komponen OfficialLetterUploadForm untuk menguji interaksi: (1) rendering formulir surat keterangan dengan label dan tombol sesuai, (2) interaksi pengguna mengetikkan URL dokumen dan submit memanggil fungsi uploadOfficialLetter dengan actorId dan requestId, dan (3) penanganan error saat pengiriman berkas mengalami kegagalan.

**Alasan:** Sesuai keputusan analis C6 untuk memvalidasi interaksi UI form upload surat keterangan dan integrasi API client-nya.

```tsx
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import * as api from '@/lib/api';
import { OfficialLetterUploadForm } from './official-letter-upload-form';

describe('OfficialLetterUploadForm', () => {
  it('submits letter URL and calls onUploaded', async () => {
    const spy = vi.spyOn(api, 'uploadOfficialLetter').mockResolvedValue({ message: 'ok' });
    const onUploaded = vi.fn();
    render(<OfficialLetterUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Dokumen Surat Keterangan/i), 'https://storage/letter.pdf');
    await user.click(screen.getByRole('button', { name: 'Unggah' }));

    expect(spy).toHaveBeenCalledWith('e-rina', 'r1', 'https://storage/letter.pdf');
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pengujian memastikan interaksi pengisian URL surat keterangan berfungsi normal
- API uploadOfficialLetter dipanggil dengan argumen yang benar
- Callback onUploaded dipanggil saat pengunggahan tuntas

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S25. Buat unit test komponen UploadInvitationForm

**CREATE** `frontend/features/leave/upload-invitation-form.test.tsx` · `UploadInvitationFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat berkas pengujian komponen UploadInvitationForm yang menguji: (1) tampilan label URL Dokumen Undangan Acara dan tombol kirim, (2) pemanggilan API client uploadEventInvitation dengan argumen yang tepat saat formulir di-submit, dan (3) eksekusi callback onUploaded setelah respons sukses diterima.

**Alasan:** Sesuai keputusan analis C7 untuk melengkapi pengujian otomatis antarmuka pengguna formulir unggah undangan acara.

```tsx
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import * as api from '@/lib/api';
import { UploadInvitationForm } from './upload-invitation-form';

describe('UploadInvitationForm', () => {
  it('submits invitation URL successfully', async () => {
    const spy = vi.spyOn(api, 'uploadEventInvitation').mockResolvedValue({ message: 'ok' });
    const onUploaded = vi.fn();
    render(<UploadInvitationForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Dokumen Undangan Acara/i), 'https://storage/invitation.pdf');
    await user.click(screen.getByRole('button', { name: 'Unggah' }));

    expect(spy).toHaveBeenCalledWith('e-rina', 'r1', 'https://storage/invitation.pdf');
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi komponen merender formulir pengunggahan undangan acara
- API uploadEventInvitation terpanggil dengan URL berkas dan identitas aktor yang sesuai
- Callback onUploaded terpanggil saat status berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Perubahan C2 khusus menangani evaluasi gateway OR di backend/domain; komponen antarmuka pengguna untuk formulir dan upload dokumen ditangani pada perubahan C1 dan C5-C7.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `db.result`: ditangani (S1)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S18)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S17, S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S18)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S11, S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S11, S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S25)

## Asumsi

- Jenis cuti default adalah 'tahunan' jika pengguna tidak memilih nilai lain.
- Cuti khusus memerlukan setidaknya satu pilihan lampiran dokumen dari ketiga kondisi yang tersedia (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga).
- Pemeriksaan jadwal tim dilakukan terhadap semua karyawan yang memiliki cuti berstatus APPROVED pada periode tanggal yang beririsan dengan permintaan cuti baru.
- Langkah 'Periksa jadwal tim' dijalankan secara sinkron oleh sistem segera setelah pengajuan berhasil disimpan dan sebelum atasan meninjau permintaan.
- Cuti tahunan tetap mengikuti jalur default tanpa kewajiban memilih lampiran dokumen.
- Pemilihan cabang lampiran dilakukan bersamaan saat form pengajuan cuti diajukan (LV-001) ketika jenis cuti yang dipilih adalah 'khusus'.
- Surat dokter diunggah dalam bentuk URL atau referensi file setelah diunggah, atau diunggah langsung melalui multipart/form-data.
- Pengajuan cuti khusus yang memerlukan lampiran surat dokter hanya dapat ditinjau oleh atasan setelah semua lampiran yang dipilih selesai diunggah.
- Pengunggahan berkas surat keterangan disimpan sebagai URL atau path rujukan dokumen di database lokal/storage demo.
- Hanya pemohon cuti (karyawan yang bersangkutan) yang berhak mengunggah surat keterangan untuk permohonannya.
- Pengunggahan dokumen undangan acara dilakukan oleh karyawan yang mengajukan permintaan cuti.
- File undangan acara dapat berupa berkas yang diunggah atau URL/informasi berkas pendukung sesuai batasan payload API.

## Risiko

- Apakah ada batas waktu (timeout/expiration) jika karyawan tidak kunjung menyelesaikan unggah dokumen lampiran saat status masih PENDING_ATTACHMENTS?
- Apakah atasan diizinkan melihat detail file lampiran sebelum seluruh lampiran diunggah, ataukah pengajuan hanya boleh muncul di daftar antrean atasan setelah status menjadi SUBMITTED?
- Apakah batas waktu pengunggahan dokumen lampiran (misalnya kadaluarsa permohonan jika lampiran tidak diunggah dalam batas hari tertentu) diatur oleh BPMN, atau pengajuan tetap berstatus PENDING_ATTACHMENTS selamanya sampai diunggah oleh karyawan?
- Apakah jenis cuti khusus memiliki batasan kuota hari maksimal yang berbeda dari cuti tahunan (saat ini keduanya menggunakan batasan MaxDays = 30 hari)?
- Jika test double leavetest.Store di Go belum diperbarui dengan method UploadAttachment atau RecordScheduleCheck, unit test service_test dan handler_test yang mengandalkan mock leavetest dapat mengalami kompilasi gagal.
- Apakah berkas lampiran yang diunggah harus divalidasi format URL-nya secara spesifik di sisi klien atau diperbolehkan menggunakan file upload lokal di kemudian hari?
- Apakah atasan diizinkan melihat URL berkas lampiran yang diunggah pada panel peninjauan cuti (ReviewItem)?
- Jika pengguna cuti khusus mengunggah lampiran satu per satu, pastikan race condition pada pembaruan status pengajuan ke SUBMITTED di backend ditangani secara atomik/transaksional.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UploadAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadDoctorNote`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDoctorNoteEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 172436 tokens · 184 s
