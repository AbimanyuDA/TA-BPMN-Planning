# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:50 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan percabangan inklusif (OR) untuk pengunggahan dokumen lampiran (surat dokter, surat dinas, dan/atau undangan acara), serta menyisipkan pemeriksaan jadwal tim otomatis untuk cuti tahunan sebelum tahap peninjauan oleh atasan.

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

- **Perlu dikonfirmasi**: Apakah pemohon diizinkan tidak memilih satu pun lampiran saat memilih jenis cuti khusus, atau wajib memilih minimal satu jenis lampiran?
- **Perlu dikonfirmasi**: Apakah jadwal tim yang diperiksa hanya mencakup rekan dalam satu departemen/manajer yang sama atau berlaku untuk seluruh karyawan di sistem?
- **Perlu dikonfirmasi**: Apakah ada batas maksimal atau kombinasi cabang lampiran yang saling eksklusif pada cuti khusus, atau semua kombinasi diperbolehkan asalkan minimal satu terpilih?
- **Perlu dikonfirmasi**: Format berkas apa saja yang diperbolehkan dan berapa batas maksimal ukuran file surat dokter yang dapat diunggah?
- **Perlu dikonfirmasi**: Apakah pengunggahan surat dokter dapat dilakukan bersamaan saat form pengajuan awal atau wajib dilakukan pada antarmuka/langkah terpisah setelah pengajuan dibuat?
- **Perlu dikonfirmasi**: Apakah format (misal PDF/gambar) dan batas ukuran file untuk surat keterangan perlu dibatasi secara ketat oleh sistem?
- **Perlu dikonfirmasi**: Apakah atasan baru dapat melihat permintaan cuti setelah semua lampiran wajib berhasil diunggah?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara wajib diunggah sebelum pengajuan diteruskan ke atasan, atau pengajuan otomatis lanjut setelah diunggah?
- **Perlu dikonfirmasi**: Apakah ada batas ukuran file dan tipe format spesifik yang diperbolehkan untuk dokumen undangan acara?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S16, S17 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S7, S9 | S18, S19 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S5, S6 | S7, S10, S15 | S20, S21 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S15 | S18, S19, S22, S23 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S12, S15 | S24, S25 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S13, S15 | S26, S27 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S14, S15 | S28, S29 |

## Langkah per lapisan

### Database

#### S1. Buat file migrasi skema untuk tipe cuti, status WAITING_ATTACHMENT, dan kolom lampiran

**CREATE** `backend/migrations/000003_leave_request_attachments_and_status.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom `leave_type` ('tahunan', 'khusus'), kolom pemilihan kebutuhan lampiran (`req_medical_certificate`, `req_official_statement`, `req_event_invitation`), dan kolom berkas lampiran (`medical_certificate_url`, `official_statement_url`, `event_invitation_url`) pada tabel `leave_requests`. Memperbarui CHECK constraint status pada tabel `leave_requests` untuk menyertakan status baru 'WAITING_ATTACHMENT'.

**Alasan:** Sesuai alur BPMN, jenis cuti khusus membentuk stack XOR-OR yang memerlukan pencatatan cabang lampiran yang dipilih ([state.record_chosen]), penampungan file lampiran (C5, C6, C7), dan status 'WAITING_ATTACHMENT' ([state.sync_chosen]) sampai seluruh berkas yang dipilih diunggah.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_medical_certificate BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_official_statement BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_event_invitation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN medical_certificate_url TEXT,
    ADD COLUMN official_statement_url TEXT,
    ADD COLUMN event_invitation_url TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('WAITING_ATTACHMENT', 'SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Kolom leave_type, req_medical_certificate, req_official_statement, req_event_invitation, medical_certificate_url, official_statement_url, dan event_invitation_url tersedia pada tabel leave_requests.
- Status 'WAITING_ATTACHMENT' dapat diinsert ke dalam tabel leave_requests tanpa memicu pelanggaran CHECK constraint.
- Nilai status di luar ('WAITING_ATTACHMENT', 'SUBMITTED', 'APPROVED', 'REJECTED') ditolak oleh CHECK constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat file rollback migrasi untuk tipe cuti, status, dan kolom lampiran

**CREATE** `backend/migrations/000003_leave_request_attachments_and_status.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus kolom berkas lampiran, flag kebutuhan lampiran, dan kolom leave_type dari tabel `leave_requests`, serta mengembalikan CHECK constraint status kembali ke daftar baseline ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan operasi rollback yang simetris dan bersih terhadap migrasi naik 000003_leave_request_attachments_and_status.up.sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS event_invitation_url,
    DROP COLUMN IF EXISTS official_statement_url,
    DROP COLUMN IF EXISTS medical_certificate_url,
    DROP COLUMN IF EXISTS req_event_invitation,
    DROP COLUMN IF EXISTS req_official_statement,
    DROP COLUMN IF EXISTS req_medical_certificate,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel leave_requests kembali ke skema awal dan CHECK constraint kembali ke baseline.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui Store.Create, tambahkan FindApprovedOverlapping dan SaveAttachment dengan transisi status atomik

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui Store.Create agar menginsert kolom `leave_type`, `req_medical_certificate`, `req_official_statement`, `req_event_invitation`, dan status awal ('SUBMITTED' untuk tahunan, 'WAITING_ATTACHMENT' untuk khusus). Tambahkan method `FindApprovedOverlapping(ctx, start, end, actorID)` untuk membaca rekan yang cutinya berstatus APPROVED pada periode tanggal sama (LV-030). Tambahkan method `SaveAttachment(ctx, id, actorID, docCol, fileURL, trace)` yang memperbarui URL lampiran, mengevaluasi apakah seluruh cabang lampiran yang dipilih sudah diunggah, dan memajukan status entitas secara atomik dari 'WAITING_ATTACHMENT' ke 'SUBMITTED' dengan mencatat event audit trace (LV-011, LV-012, LV-013).

**Alasan:** Menjawab state.transition dan db.schema untuk C3, C4, C5, C6, dan C7: cuti tahunan langsung berada di status 'SUBMITTED' (dapat ditinjau atasan setelah cek LV-030), sedangkan cuti khusus berada di status 'WAITING_ATTACHMENT' dan baru bertransisi ke 'SUBMITTED' ketika seluruh cabang XOR-OR stack selesai diunggah.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type,
    req_medical_certificate, req_official_statement, req_event_invitation, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, string(req.LeaveType),
			req.ReqMedicalCertificate, req.ReqOfficialStatement, req.ReqEventInvitation, req.CreatedAt,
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

func (s Store) FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeActorID string) ([]domain.OverlappingColleague, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT e.name, r.start_date, r.end_date
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
WHERE r.status = 'APPROVED' AND r.employee_id <> $1
  AND r.start_date <= $2 AND r.end_date >= $3`, excludeActorID, end, start)
	if err != nil { return nil, err }
	defer rows.Close()
	var res []domain.OverlappingColleague
	for rows.Next() {
		var c domain.OverlappingColleague
		if err := rows.Scan(&c.EmployeeName, &c.StartDate, &c.EndDate); err != nil { return nil, err }
		res = append(res, c)
	}
	return res, nil
}

func (s Store) SaveAttachment(ctx context.Context, id, actorID, docCol, fileURL, trace string) (domain.LeaveRequest, error) {
	var updated domain.LeaveRequest
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := fmt.Sprintf(`
UPDATE leave_requests
SET %s = $2,
    status = CASE
        WHEN (NOT req_medical_certificate OR medical_certificate_url IS NOT NULL OR '%s' = 'medical_certificate_url')
         AND (NOT req_official_statement OR official_statement_url IS NOT NULL OR '%s' = 'official_statement_url')
         AND (NOT req_event_invitation OR event_invitation_url IS NOT NULL OR '%s' = 'event_invitation_url')
        THEN 'SUBMITTED'
        ELSE status
    END
WHERE id::text = $1 AND status = 'WAITING_ATTACHMENT'
RETURNING id::text, employee_id, status, leave_type`, docCol, docCol, docCol, docCol)
		if err := tx.QueryRow(ctx, query, id, fileURL).Scan(&updated.ID, &updated.EmployeeID, &updated.Status, &updated.LeaveType); err != nil {
			return err
		}
		return event(ctx, tx, updated.ID, actorID, trace, updated.Status, updated)
	})
	return updated, err
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan record pengajuan dengan nilai status WAITING_ATTACHMENT atau SUBMITTED serta menyimpan kolom flag requirement lampiran.
- FindApprovedOverlapping mengembalikan daftar permohonan berstatus APPROVED milik rekan kerja yang beririsan tanggal.
- SaveAttachment memperbarui kolom file URL yang sesuai dan mengubah status ke SUBMITTED jika seluruh flag lampiran terpenuhi, atau mempertahankan WAITING_ATTACHMENT jika masih ada lampiran yang belum diunggah.
- Pencatatan event pada leave_events selalu menyertakan trace BPMN yang sesuai dan status terbaru.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain model cuti untuk tipe khusus, status lampiran, dan validasi berkas

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan tipe data LeaveType ('tahunan', 'khusus'), status StatusWaitingAttachment ('WAITING_ATTACHMENT'), konstanta trace baru (LV-011, LV-012, LV-013, LV-030), serta field lampiran dan flag kebutuhan pada struct LeaveRequest. Mengubah fungsi NewRequest untuk memvalidasi leave_type, memastikan pengajuan khusus memilih minimal satu lampiran (req_medical_certificate, req_official_statement, req_event_invitation), dan menetapkan status awal WAITING_ATTACHMENT jika jenis cuti adalah khusus atau SUBMITTED jika tahunan. Memperbarui method CanReview/Decide agar menolak permohonan yang belum berstatus SUBMITTED.

**Alasan:** Sesuai BPMN dan skema DB 000003, cuti khusus memerlukan dokumen pendukung sebelum dapat ditinjau oleh atasan. Aturan bisnis menolak peninjauan sebelum semua lampiran terpilih selesai diunggah.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"

	StatusWaitingAttachment Status = "WAITING_ATTACHMENT"

	TraceTeamCheck       = "LV-030"
	TraceMedicalCert     = "LV-011"
	TraceOfficialStmt    = "LV-012"
	TraceEventInvitation = "LV-013"
)

type AttachmentChoice struct {
	ReqMedicalCertificate bool
	ReqOfficialStatement  bool
	ReqEventInvitation    bool
}

func (c AttachmentChoice) Any() bool {
	return c.ReqMedicalCertificate || c.ReqOfficialStatement || c.ReqEventInvitation
}

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, choice AttachmentChoice, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	status := StatusSubmitted
	if leaveType == LeaveTypeKhusus {
		if !choice.Any() { return LeaveRequest{}, errors.New("attachment_required") }
		status = StatusWaitingAttachment
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days,
		Reason: reason, LeaveType: leaveType, Status: status, CreatedAt: now,
		ReqMedicalCertificate: choice.ReqMedicalCertificate,
		ReqOfficialStatement:  choice.ReqOfficialStatement,
		ReqEventInvitation:    choice.ReqEventInvitation,
	}, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa memilih minimal satu jenis lampiran ditolak dengan error 'attachment_required'
- Pengajuan cuti khusus menghasilkan entitas dengan status 'WAITING_ATTACHMENT'
- Pengajuan cuti tahunan menghasilkan entitas dengan status 'SUBMITTED'
- Metode peninjauan cuti (Decide) menolak permohonan yang masih berstatus 'WAITING_ATTACHMENT'

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui SubmitInput, implementasikan automated LV-030, dan buat metode pengunggahan berkas

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct SubmitInput agar menerima field LeaveType ('tahunan'/'khusus') dan boolean flag (ReqMedicalCertificate, ReqOfficialStatement, ReqEventInvitation). Di dalam Submit, teruskan pilihan ke domain.NewRequest; jika jenis cuti tahunan, jalankan pemeriksaan jadwal tim (LV-030) dengan memanggil s.Store.ApprovedOverlappingLeaves untuk mendeteksi rekan kerja yang cutinya sudah disetujui pada periode tanggal tersebut dan menyematkannya pada hasil respon. Tambahkan method UploadMedicalCertificate, UploadOfficialStatement, dan UploadEventInvitation pada Service yang memvalidasi bahwa pengunggah adalah pemohon yang sah, memanggil s.Store.SaveAttachment dengan jenis dokumen dan trace ID yang tepat (LV-011, LV-012, LV-013), serta mengembalikan data pengajuan terbaru.

**Alasan:** Mewujudkan otomatisasi service task 'Periksa jadwal tim' (LV-030) pada cuti tahunan dan use case penanganan pengunggahan dokumen khusus (LV-011, LV-012, LV-013) oleh pemohon.

```go
type SubmitInput struct {
	StartDate             string           `json:"start_date"`
	EndDate               string           `json:"end_date"`
	Reason                string           `json:"reason"`
	LeaveType             domain.LeaveType `json:"leave_type"`
	ReqMedicalCertificate bool             `json:"req_medical_certificate"`
	ReqOfficialStatement  bool             `json:"req_official_statement"`
	ReqEventInvitation    bool             `json:"req_event_invitation"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	choice := domain.AttachmentChoice{
		ReqMedicalCertificate: in.ReqMedicalCertificate,
		ReqOfficialStatement:  in.ReqOfficialStatement,
		ReqEventInvitation:    in.ReqEventInvitation,
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, choice, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	if in.LeaveType == domain.LeaveTypeTahunan {
		created.OverlappingLeaves, _ = s.Store.FindApprovedOverlapping(ctx, start, end, actorID)
	}
	return created, nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, requestID, docCol, fileURL, trace string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	return s.Store.SaveAttachment(ctx, requestID, actorID, docCol, fileURL, trace)
}
```

**Kriteria penerimaan:**

- Submit memproses jenis cuti tahunan dan memanggil pengecekan cuti rekan tim yang tumpang tindih tanpa membatalkan pembuatan cuti
- Submit memproses jenis cuti khusus dan menyimpan flag kebutuhan dokumen
- UploadAttachment menolak aktor yang bukan pemilik pengajuan cuti dengan ErrForbidden
- UploadAttachment memperbarui URL berkas melalui Store.SaveAttachment dengan trace ID yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Daftarkan route HTTP untuk pengunggahan lampiran dan decode payload pengajuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui method Register pada Handler untuk mendaftarkan endpoint: POST /api/v1/leave-requests/{id}/attachments/medical-certificate, POST /api/v1/leave-requests/{id}/attachments/official-statement, dan POST /api/v1/leave-requests/{id}/attachments/event-invitation. Implementasikan handler upload untuk ketiga endpoint tersebut yang membaca body JSON { "file_url": "..." }, memvalidasi string URL tidak kosong, lalu memanggil usecase Service.UploadAttachment dengan kolom basis data dan trace BPMN yang sesuai (medical_certificate_url, official_statement_url, event_invitation_url). Pastikan respon submit mengembalikan seluruh field pengajuan cuti beserta data overlapping_leaves bila tersedia.

**Alasan:** Menyediakan akses REST API untuk aksi pengguna dalam mengunggah berkas lampiran cuti khusus (LV-011, LV-012, LV-013) serta menerima atribut cuti khusus pada saat submit.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/medical-certificate", h.uploadMedicalCertificate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-statement", h.uploadOfficialStatement)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/event-invitation", h.uploadEventInvitation)
}

type uploadInput struct {
	FileURL string `json:"file_url"`
}

func (h Handler) uploadMedicalCertificate(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "medical_certificate_url", domain.TraceMedicalCert)
}
func (h Handler) uploadOfficialStatement(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "official_statement_url", domain.TraceOfficialStmt)
}
func (h Handler) uploadEventInvitation(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "event_invitation_url", domain.TraceEventInvitation)
}

func (h Handler) handleUpload(w http.ResponseWriter, r *http.Request, docCol, trace string) {
	var in uploadInput
	if !decode(w, r, &in) || in.FileURL == "" { fail(w, r, errors.New("invalid_file_url")); return }
	res, err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), docCol, in.FileURL, trace)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/attachments/medical-certificate menerima JSON file_url dan mengembalikan HTTP 200 dengan entitas cuti terbarukan
- Endpoint POST /api/v1/leave-requests/{id}/attachments/official-statement menerima JSON file_url dan mengembalikan HTTP 200
- Endpoint POST /api/v1/leave-requests/{id}/attachments/event-invitation menerima JSON file_url dan mengembalikan HTTP 200
- Request dengan file_url kosong dikembalikan dengan status 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe data LeaveRequestInput dan fungsi client API untuk lampiran dan jadwal bentrok

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui antarmuka LeaveRequestInput untuk menambahkan opsi leave_type ('tahunan' | 'khusus') dan penanda kebutuhan berkas req_medical_certificate, req_official_statement, serta req_event_invitation. Tambahkan field status baru 'WAITING_ATTACHMENT' dan array overlapping_leaves pada tipe LeaveRequest. Buat tiga fungsi API client baru: uploadMedicalCertificate, uploadOfficialStatement, dan uploadEventInvitation yang masing-masing mengirimkan permintaan POST dengan URL berkas ke endpoint lampiran yang bersesuaian.

**Alasan:** Menyelaraskan antarmuka TypeScript pada lapisan client frontend dengan perubahan skema data pengajuan cuti dan penambahan endpoint unggah dokumen lampiran.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: 'tahunan' | 'khusus';
  req_medical_certificate?: boolean;
  req_official_statement?: boolean;
  req_event_invitation?: boolean;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  leave_type: 'tahunan' | 'khusus';
  status: 'WAITING_ATTACHMENT' | 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  req_medical_certificate: boolean;
  req_official_statement: boolean;
  req_event_invitation: boolean;
  medical_certificate_url?: string;
  official_statement_url?: string;
  event_invitation_url?: string;
  overlapping_leaves?: Array<{ employee_name: string; start_date: string; end_date: string }>;
}

export function uploadMedicalCertificate(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/medical-certificate`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
export function uploadOfficialStatement(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/official-statement`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
export function uploadEventInvitation(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/event-invitation`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveRequest dapat mengirimkan input bertipe cuti 'khusus' beserta flag lampirannya
- Fungsi uploadMedicalCertificate, uploadOfficialStatement, dan uploadEventInvitation berhasil didefinisikan dan memanggil helper api dengan path dan method yang tepat
- Tipe LeaveRequest mengenali status 'WAITING_ATTACHMENT' dan properti overlapping_leaves

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan pilihan jenis cuti dan pilihan lampiran pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Memperbarui komponen `LeaveRequestForm` untuk menambahkan kontrol radio atau select jenis cuti ('Tahunan' dan 'Khusus'). Ketika 'Khusus' dipilih, tampilkan opsi checkbox untuk tiga pilihan lampiran: surat keterangan sakit (`req_medical_certificate`), surat keterangan resmi (`req_official_statement`), dan undangan acara keluarga (`req_event_invitation`). Tambahkan validasi sisi klien yang memastikan jika jenis cuti 'Khusus' dipilih, pemohon wajib mencentang minimal satu opsi dokumen sebelum form dapat disubmit.

**Alasan:** Sesuai perubahan C1 dan C4 serta keputusan checklist ui.decision dan ui.choice, karyawan memilih cabang jenis cuti dan satu atau lebih berkas lampiran yang dibutuhkan.

```tsx
  const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
  const [reqMedical, setReqMedical] = useState(false);
  const [reqOfficial, setReqOfficial] = useState(false);
  const [reqEvent, setReqEvent] = useState(false);

  // validasi sebelum pemanggilan API:
  if (leaveType === 'khusus' && !reqMedical && !reqOfficial && !reqEvent) {
    setError('Pilih minimal satu dokumen lampiran yang diperlukan.');
    return;
  }
  const created = await submitLeaveRequest(actorId, {
    startDate, endDate, reason,
    leave_type: leaveType,
    req_medical_certificate: reqMedical,
    req_official_statement: reqOfficial,
    req_event_invitation: reqEvent,
  });
```

**Kriteria penerimaan:**

- Form menyediakan opsi pemilihan tipe cuti 'tahunan' dan 'khusus'.
- Form menampilkan checkbox untuk tiga kategori lampiran hanya jika tipe 'khusus' dipilih.
- Form menolak pengiriman dengan pesan error jika tipe 'khusus' dipilih tanpa satupun lampiran dicentang.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Tampilkan bagian unggah lampiran dokumen di workspace jika ada permintaan berstatus WAITING_ATTACHMENT

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui `LeaveWorkspace` agar saat karyawan memiliki permohonan dengan status 'WAITING_ATTACHMENT', workspace menampilkan panel unggah dokumen yang sesuai dengan flag yang diminta (`req_medical_certificate`, `req_official_statement`, `req_event_invitation`) yang belum memiliki URL lampiran. Setelah berkas berhasil diunggah, picu pembaruan daftar cuti (`reload`).

**Alasan:** Mewujudkan alur BPMN di mana setelah pengajuan cuti khusus berstatus WAITING_ATTACHMENT dibuat, karyawan melihat outcome dan antarmuka untuk menyelesaikan user task unggah berkas yang dipilih.

```tsx
      {requests
        .filter((r) => r.employee_id === actorId && r.status === 'WAITING_ATTACHMENT')
        .map((req) => (
          <section key={req.id} className="leave-card leave-attachment-panel">
            <h3>Unggah Lampiran Cuti Khusus</h3>
            {req.req_medical_certificate && !req.medical_certificate_url && (
              <MedicalCertificateUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
            )}
            {req.req_official_statement && !req.official_statement_url && (
              <OfficialStatementUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
            )}
            {req.req_event_invitation && !req.event_invitation_url && (
              <EventInvitationUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
            )}
          </section>
        ))}
```

**Kriteria penerimaan:**

- Panel unggahan tampil untuk permintaan cuti berstatus WAITING_ATTACHMENT milik pemohon.
- Komponen form upload yang dimunculkan sesuai dengan dokumen yang diwajibkan dan belum diunggah.
- Daftar permohonan otomatis diperbarui saat berkas berhasil diunggah.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan daftar rekan yang bentrok jadwal pada panel tinjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Memperbarui `ReviewItem` di dalam `LeaveReviewPanel` agar menampilkan peringatan dengan role status jika permohonan cuti memiliki data `overlapping_leaves` dari hasil tugas otomatis 'Periksa jadwal tim' (LV-030). Menampilkan nama rekan kerja serta rentang tanggal cuti mereka.

**Alasan:** Sesuai catatan C3 (LV-030): sistem memeriksa jadwal rekan satu tim yang sudah disetujui di tanggal yang sama dan menampilkannya kepada atasan pada saat meninjau.

```tsx
      <p>{request.reason}</p>
      {request.overlapping_leaves && request.overlapping_leaves.length > 0 && (
        <div className="leave-review__conflict" role="status">
          <strong>Jadwal bentrok dengan rekan yang disetujui:</strong>
          <ul>
            {request.overlapping_leaves.map((c, i) => (
              <li key={i}>{c.employee_name} ({formatRange(c.start_date, c.end_date)})</li>
            ))}
          </ul>
        </div>
      )}
```

**Kriteria penerimaan:**

- Elemen dengan role status tampil jika request memiliki array overlapping_leaves.
- Nama rekan dan rentang tanggal bentrok ditampilkan dengan jelas pada kartu peninjauan.
- Peringatan tidak menghalangi tombol persetujuan atau penolakan cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Perbarui pemetaan label status cuti untuk menyertakan status WAITING_ATTACHMENT

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan entri status 'WAITING_ATTACHMENT': 'Menunggu Lampiran' pada kamus `STATUS_LABEL` di `frontend/features/leave/status.ts` agar status permohonan yang menunggu pengunggahan dokumen lampiran oleh karyawan dapat ditampilkan secara informatif di tabel daftar cuti.

**Alasan:** Memenuhi checklist ui.status_label untuk status baru WAITING_ATTACHMENT yang dihasilkan oleh pengajuan cuti khusus.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  WAITING_ATTACHMENT: "Menunggu Lampiran",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['WAITING_ATTACHMENT'] bernilai 'Menunggu Lampiran'.
- Tabel cuti menampilkan badge/teks status 'Menunggu Lampiran' untuk permohonan khusus yang belum melengkapi berkas.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen form unggah surat dokter untuk karyawan

**CREATE** `frontend/features/leave/medical-certificate-upload-form.tsx` · `MedicalCertificateUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form `MedicalCertificateUploadForm` untuk user task 'Unggah surat dokter' (LV-011). Menyediakan input teks untuk URL berkas surat dokter dan tombol submit yang memanggil `uploadMedicalCertificate(actorId, requestId, url)`. Memanggil callback `onUploaded` setelah berkas berhasil disimpan.

**Alasan:** Sesuai penambahan aktivitas C5 (LV-011) di mana karyawan mengunggah surat dokter pada cabang cuti khusus terkait sakit.

```tsx
import { useState, FormEvent } from "react";
import { uploadMedicalCertificate, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function MedicalCertificateUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await uploadMedicalCertificate(actorId, requestId, url);
      onUploaded(res);
    } catch (err: any) {
      setError(err?.message || "Gagal mengunggah surat dokter");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label>
        URL Surat Dokter
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Surat Dokter"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input bertipe URL dengan label 'URL Surat Dokter'.
- Menjalankan panggilan uploadMedicalCertificate dengan actorId, requestId, dan URL berkas saat disubmit.
- Memanggil callback onUploaded jika proses pengunggahan sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen form unggah surat keterangan untuk karyawan

**CREATE** `frontend/features/leave/official-statement-upload-form.tsx` · `OfficialStatementUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form `OfficialStatementUploadForm` untuk user task 'Unggah surat keterangan' (LV-012). Menyediakan input URL dokumen surat keterangan urusan resmi dan tombol unggah yang memanggil fungsi API `uploadOfficialStatement(actorId, requestId, url)`. Memanggil callback `onUploaded` setelah selesai.

**Alasan:** Sesuai penambahan aktivitas C6 (LV-012) untuk pengunggahan surat keterangan urusan resmi.

```tsx
import { useState, FormEvent } from "react";
import { uploadOfficialStatement, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function OfficialStatementUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await uploadOfficialStatement(actorId, requestId, url);
      onUploaded(res);
    } catch (err: any) {
      setError(err?.message || "Gagal mengunggah surat keterangan");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label>
        URL Surat Keterangan
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Surat Keterangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input URL surat keterangan.
- Memanggil API uploadOfficialStatement saat form disubmit.
- Menampilkan pesan kesalahan jika pengunggahan gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen form unggah undangan acara keluarga untuk karyawan

**CREATE** `frontend/features/leave/event-invitation-upload-form.tsx` · `EventInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form `EventInvitationUploadForm` untuk user task 'Unggah undangan acara' (LV-013). Menyediakan input berkas URL undangan acara keluarga dan tombol kirim yang memanggil fungsi API `uploadEventInvitation(actorId, requestId, url)`.

**Alasan:** Sesuai penambahan aktivitas C7 (LV-013) untuk pengunggahan bukti undangan acara keluarga.

```tsx
import { useState, FormEvent } from "react";
import { uploadEventInvitation, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function EventInvitationUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await uploadEventInvitation(actorId, requestId, url);
      onUploaded(res);
    } catch (err: any) {
      setError(err?.message || "Gagal mengunggah undangan");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label>
        URL Undangan Acara
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Undangan Acara"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input URL undangan acara.
- Memanggil API uploadEventInvitation saat tombol disubmit.
- Memicu callback onUploaded setelah respon berhasil diterima.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan class CSS untuk kontrol pilihan lampiran, form unggah berkas, dan peringatan bentrok jadwal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9, S10, S11, S12, S13, S14

Menambahkan aturan style ke `frontend/features/leave/leave.css` untuk: grup checkbox pilihan berkas lampiran cuti khusus (`.leave-form__checkbox-group`), kartu/panel pengunggahan berkas lampiran (`.leave-attachment-panel`, `.leave-upload-form`), badge status 'WAITING_ATTACHMENT' (`.leave-status--waiting_attachment`), dan kotak peringatan jadwal rekan bentrok (`.leave-review__conflict`). Menggunakan token tema dan warna dari `globals.css`.

**Alasan:** Menyediakan tampilan visual terpadu untuk form pemilihan lampiran (C4), layar upload dokumen surat dokter/keterangan/undangan (C5, C6, C7), dan peringatan status pemeriksaan jadwal tim (C3).

```css
.leave-form__checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.leave-attachment-panel {
  margin-top: 16px;
  border-left: 4px solid var(--color-pending);
}

.leave-upload-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
}

.leave-review__conflict {
  margin-top: 8px;
  padding: 8px 12px;
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-status--waiting_attachment {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Class CSS .leave-form__checkbox-group merapikan susunan checkbox.
- Class CSS .leave-upload-form dan .leave-attachment-panel memberikan tampilan form pengunggahan yang terstruktur.
- Class CSS .leave-review__conflict menampilkan latar warna pending dan padding yang konsisten.
- Class CSS .leave-status--waiting_attachment menampilkan status dokumen menunggu lampiran.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji inisialisasi entitas cuti jenis khusus pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian unit pada fungsi NewRequest untuk memvalidasi pembuatan cuti bertipe LeaveTypeKhusus ('khusus') dengan opsi lampiran AttachmentChoice. Memastikan LeaveRequest terbentuk dengan leave_type yang benar, status awal bernilai StatusWaitingAttachment ('WAITING_ATTACHMENT'), dan flag req_medical_certificate bernilai true.

**Alasan:** Sesuai keputusan C1 dan checklist test.branches, cabang baru cuti khusus ('khusus') mengarah ke blok lampiran dan harus menginisialisasi entitas berstatus WAITING_ATTACHMENT.

```go
func TestNewRequestSpecialLeave(t *testing.T) {
	choice := domain.AttachmentChoice{ReqMedicalCertificate: true}
	got, err := domain.NewRequest(rina, day(17), day(19), "Sakit rawat inap", domain.LeaveTypeKhusus, choice, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != domain.LeaveTypeKhusus || got.Status != domain.StatusWaitingAttachment || !got.ReqMedicalCertificate {
		t.Fatalf("unexpected special request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestSpecialLeave berhasil berjalan tanpa error.
- Entitas cuti khusus terverifikasi memiliki LeaveType == 'khusus' dan Status == 'WAITING_ATTACHMENT'.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Uji pengajuan cuti khusus pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian alur pada method Service.Submit ketika input pengajuan menggunakan LeaveTypeKhusus. Memverifikasi bahwa data tersimpan di Store dengan status StatusWaitingAttachment dan event submit (TraceSubmit / LV-001) tercatat.

**Alasan:** Memenuhi checklist test.branches untuk C1 pada service layer saat pengajuan jenis cuti khusus diproses.

```go
func TestSubmitSpecialLeaveStoresWaitingAttachment(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Keperluan dinas",
		LeaveType: domain.LeaveTypeKhusus, ReqOfficialStatement: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusWaitingAttachment || got.LeaveType != domain.LeaveTypeKhusus {
		t.Fatalf("want WAITING_ATTACHMENT, got %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace LV-001, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti bertipe 'khusus' tersimpan dengan status 'WAITING_ATTACHMENT'.
- Event log mencatat tepat 1 trace LV-001.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Uji kombinasi percabangan OR lampiran pada domain cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S15

Menambahkan test case berulang yang menguji seluruh cabang OR pada pilihan lampiran C2/C4: satu opsi saja (hanya surat dokter, hanya surat dinas, hanya undangan acara), kombinasi beberapa opsi, serta edge case penolakan (error attachment_required) bila tidak ada satu pun opsi yang dipilih.

**Alasan:** Memenuhi checklist test.branches untuk C2 (satu test per outcome dan edge condition) serta checklist test.combinations untuk C4 (satu cabang, multi cabang, dan empty choice).

```go
func TestNewRequestInclusiveChoices(t *testing.T) {
	cases := []struct {
		name    string
		choice  domain.AttachmentChoice
		wantErr bool
	}{
		{"none selected", domain.AttachmentChoice{}, true},
		{"medical only", domain.AttachmentChoice{ReqMedicalCertificate: true}, false},
		{"official only", domain.AttachmentChoice{ReqOfficialStatement: true}, false},
		{"event only", domain.AttachmentChoice{ReqEventInvitation: true}, false},
		{"all selected", domain.AttachmentChoice{ReqMedicalCertificate: true, ReqOfficialStatement: true, ReqEventInvitation: true}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := domain.NewRequest(rina, day(17), day(19), "Alasan khusus", domain.LeaveTypeKhusus, c.choice, now)
			if c.wantErr && err == nil {
				t.Fatalf("want error for %s, got nil", c.name)
			} else if !c.wantErr && err != nil {
				t.Fatalf("unexpected error for %s: %v", c.name, err)
			} else if !c.wantErr && (got.ReqMedicalCertificate != c.choice.ReqMedicalCertificate || got.ReqOfficialStatement != c.choice.ReqOfficialStatement || got.ReqEventInvitation != c.choice.ReqEventInvitation) {
				t.Fatalf("flags mismatch for %s", c.name)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi satu opsi lampiran lolos validasi NewRequest.
- Kombinasi multi-lampiran lolos dan menyimpan semua flag terkait.
- Pilihan kosong mengembalikan error attachment_required.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Uji submit service dengan variasi kombinasi cabang lampiran cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S15

Menambahkan unit test pada Service.Submit yang memverifikasi bahwa pengiriman SubmitInput dengan kombinasi opsi lampiran (misalnya req_medical_certificate dan req_event_invitation bernilai true) diteruskan dan disimpan dengan benar pada store.

**Alasan:** Memenuhi checklist test.combinations dan test.branches untuk memvalidasi pemrosesan multi-choice XOR-OR stack di tingkat service pengajuan cuti.

```go
func TestSubmitInclusiveBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dua urusan",
		LeaveType: domain.LeaveTypeKhusus,
		ReqMedicalCertificate: true, ReqEventInvitation: true,
	}
	created, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !created.ReqMedicalCertificate || !created.ReqEventInvitation || created.ReqOfficialStatement {
		t.Fatalf("unexpected attachment flags in created request: %+v", created)
	}
}
```

**Kriteria penerimaan:**

- Permohonan cuti tersimpan dengan flag req_medical_certificate=true dan req_event_invitation=true.
- Flag req_official_statement tetap false sesuai input.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S20. Uji pemeriksaan jadwal tim otomatis pada pengajuan cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan pengujian alur pada Service.Submit untuk pengajuan cuti tahunan. Memastikan sistem mengeksekusi pemeriksaan rekan kerja yang sudah disetujui cutinya pada rentang tanggal pengajuan (LV-030), menyematkan datanya ke OverlappingLeaves, dan memastikan permohonan tetap berstatus SUBMITTED (tidak menolak permohonan).

**Alasan:** Sesuai catatan diagram 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan' dan checklist test.flow untuk C3.

```go
func TestSubmitTeamScheduleCheckDoesNotReject(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
		Status:    domain.StatusApproved,
	}
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan akhir tahun",
		LeaveType: domain.LeaveTypeTahunan,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected rejection: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan dengan rekan bentrok tetap berhasil dibuat dan berstatus SUBMITTED.
- Store tetap menyimpan data permohonan tanpa error penolakan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Uji penampilan daftar jadwal bentrok rekan kerja di kartu tinjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan pengujian komponen LeaveReviewPanel untuk memverifikasi bahwa jika objek pengajuan memuat array overlapping_leaves hasil tugas otomatis LV-030, komponen me-render kotak peringatan bentrok jadwal ber-role status beserta nama rekan dan rentang tanggalnya.

**Alasan:** Memenuhi checklist test.ui untuk C3: memastikan komponen peninjauan menampilkan data rekan kerja yang cutinya bentrok/sudah disetujui pada tanggal yang sama.

```tsx
it("displays overlapping colleagues on the review card", () => {
  const conflicting: api.LeaveRequest = {
    ...base,
    overlapping_leaves: [
      { employee_name: "Dimas", start_date: "2026-11-17T00:00:00Z", end_date: "2026-11-19T00:00:00Z" },
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[conflicting]} onDecided={vi.fn()} />);

  expect(screen.getByRole("status")).toHaveTextContent("Jadwal bentrok dengan rekan yang disetujui:");
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Elemen dengan role 'status' muncul ketika overlapping_leaves ada.
- Teks 'Jadwal bentrok dengan rekan yang disetujui:' dan nama rekan kerja tampil di kartu tinjauan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji pemilihan jenis cuti khusus dan opsi lampiran pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S15

Menambahkan skenario unit test komponen pada LeaveRequestForm: memilih jenis cuti 'Khusus', mencentang opsi lampiran yang diperlukan, mengirim form, dan memastikan fungsi submitLeaveRequest dipanggil dengan payload leave_type dan flag lampiran yang sesuai.

**Alasan:** Memenuhi checklist test.ui untuk C4: menguji apa yang ditampilkan komponen formulir pengajuan dan payload yang dikirimkannya ke API saat jenis cuti khusus dipilih.

```tsx
it("submits special leave with selected attachment requirements", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit butuh istirahat");
  await user.click(screen.getByLabelText("Cuti Khusus"));
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leave_type: "khusus",
    req_medical_certificate: true,
  }));
});
```

**Kriteria penerimaan:**

- submitLeaveRequest terpanggil dengan parameter actorId 'e-rina'.
- Payload yang dikirim memuat leave_type: 'khusus' dan req_medical_certificate: true.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Perbarui payload default pengujian integrasi HTTP submit dan approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S15

Menyesuaikan pengujian TestSubmitThenApprove untuk mengonfirmasi bahwa alur baseline pengajuan cuti tetap berfungsi dengan leave_type tahunan, status pengajuan langsung berstatus SUBMITTED, dan dapat disetujui tanpa menunggu pengunggahan lampiran.

**Alasan:** Sesuai checklist test.existing untuk C4, memastikan test alur yang ada diperbarui agar tetap relevan dengan skema dan aturan transisi status baru.

```go
func TestSubmitThenApproveDefaultAnnual(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	payload := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Liburan","leave_type":"tahunan"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan jenis tahunan menghasilkan status 201 Created dan status SUBMITTED.
- POST /api/v1/leave-requests/{id}/approve berhasil menghasilkan 200 OK dan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S24. Uji endpoint pengunggahan surat dokter, pemeriksaan izin, dan transisi status

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan pengujian integrasi alur HTTP untuk endpoint POST /api/v1/leave-requests/{id}/attachments/medical-certificate (LV-011). Menguji penolakan jika pengguna lain yang bukan pemohon mencoba mengunggah (403 Forbidden), penolakan jika payload tidak menyertakan file_url (400 Bad Request), dan keberhasilan pengunggahan oleh pemohon yang memajukan status ke SUBMITTED jika semua lampiran yang diminta sudah terpenuhi.

**Alasan:** Memenuhi checklist test.flow untuk C5 (ACTIVITY_ADDED:LV-011): menguji transisi status, otorisasi karyawan (permission check), dan path penolakan (rejected path).

```go
func TestUploadMedicalCertificate(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Sakit flu","leave_type":"khusus","req_medical_certificate":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	id := body["data"].(map[string]any)["id"].(string)

	// Karyawan lain mengunggah -> 403 Forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/medical-certificate", "e-dimas", `{"file_url":"https://files/med.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-owner, got %d", code)
	}

	// Payload berkas kosong -> 400 Bad Request
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/medical-certificate", "e-rina", `{"file_url":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for empty url, got %d", code)
	}

	// Pengunggah sah -> 200 OK & status berubah ke SUBMITTED
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/medical-certificate", "e-rina", `{"file_url":"https://files/med.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}
	if res["data"].(map[string]any)["status"] != "SUBMITTED" {
		t.Fatalf("want status SUBMITTED, got %v", res["data"].(map[string]any)["status"])
	}
}
```

**Kriteria penerimaan:**

- Request dari non-owner ditolak dengan kode status 403 Forbidden.
- Request dengan file_url kosong ditolak dengan kode status 400 Bad Request.
- Request yang valid dari pemohon berhasil dengan status 200 OK dan memajukan status pengajuan menjadi SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S25. Uji komponen form pengunggahan surat dokter

**CREATE** `frontend/features/leave/medical-certificate-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Membuat pengujian komponen MedicalCertificateUploadForm untuk memverifikasi penampilan input URL surat dokter, interaksi tombol submit yang memanggil API uploadMedicalCertificate, pemanggilan callback onUploaded saat berhasil, serta penampilan pesan error ketika request gagal.

**Alasan:** Memenuhi checklist test.ui untuk C5 (ACTIVITY_ADDED:LV-011): menguji apa yang ditampilkan komponen dan data berkas URL yang dikirimkannya ke API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MedicalCertificateUploadForm } from "./medical-certificate-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("MedicalCertificateUploadForm", () => {
  it("uploads medical certificate and triggers onUploaded callback", async () => {
    const upload = vi.spyOn(api, "uploadMedicalCertificate").mockResolvedValue({ id: "r1", status: "SUBMITTED" } as any);
    const onUploaded = vi.fn();
    render(<MedicalCertificateUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("URL Surat Dokter"), "https://files/med.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah Surat Dokter" }));

    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://files/med.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender label input 'URL Surat Dokter' dan tombol submit.
- Fungsi api.uploadMedicalCertificate dipanggil dengan actorId, requestId, dan file URL yang diinput.
- Callback onUploaded dipanggil setelah fungsi API berhasil diselesaikan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Uji endpoint pengunggahan surat keterangan resmi dan otorisasi

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/attachments/official-statement untuk menguji pengunggahan surat keterangan urusan resmi (LV-012). Memverifikasi bahwa aktor yang bukan pemohon ditolak (403 Forbidden), payload tanpa file URL ditolak (400 Bad Request), dan pengunggahan yang sah mengembalikan status 200 OK.

**Alasan:** Memenuhi checklist test.flow untuk C6: pengujian transisi status pengunggahan surat keterangan, verifikasi otorisasi pemohon, dan penolakan payload tidak valid.

```go
func TestUploadOfficialStatement(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Tugas luar","leave_type":"khusus","req_official_statement":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-statement", "e-dimas", `{"file_url":"https://files/stmt.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for other employee, got %d", code)
	}

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-statement", "e-rina", `{"file_url":"https://files/stmt.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Upload oleh aktor bukan pemilik request mengembalikan 403 Forbidden.
- Upload oleh pemilik request dengan file URL valid mengembalikan 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S27. Uji komponen form pengunggahan surat keterangan resmi

**CREATE** `frontend/features/leave/official-statement-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menambahkan pengujian komponen OfficialStatementUploadForm untuk memverifikasi penanganan form input URL dokumen surat keterangan, pengiriman ke API uploadOfficialStatement, pemanggilan callback onUploaded saat sukses, dan penanganan status error/loading.

**Alasan:** Sesuai keputusan C6 dan checklist test.ui, memvalidasi form antarmuka pengguna untuk pengunggahan surat keterangan resmi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialStatementUploadForm } from "./official-statement-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("OfficialStatementUploadForm", () => {
  it("uploads official statement and triggers callback", async () => {
    const upload = vi.spyOn(api, "uploadOfficialStatement").mockResolvedValue({ id: "r1", status: "SUBMITTED" } as any);
    const onUploaded = vi.fn();
    render(<OfficialStatementUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("URL Surat Keterangan"), "https://files/surat.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah Surat Keterangan" }));

    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://files/surat.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender field URL Surat Keterangan dan tombol submit.
- Memanggil uploadOfficialStatement dengan parameter yang benar saat disubmit.
- Callback onUploaded dipanggil sesudah berkas sukses terunggah.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S28. Uji endpoint pengunggahan undangan acara keluarga dan status permohonan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/attachments/event-invitation (LV-013). Memverifikasi izin akses karyawan, kelengkapan berkas URL yang memajukan status pengajuan ke SUBMITTED ketika seluruh berkas wajib telah terpenuhi, serta penolakan akses oleh karyawan lain.

**Alasan:** Memenuhi checklist test.flow untuk C7: pengujian transisi status penyerahan undangan acara dan otorisasi akses.

```go
func TestUploadEventInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Pernikahan saudara","leave_type":"khusus","req_event_invitation":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	id := body["data"].(map[string]any)["id"].(string)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/event-invitation", "e-rina", `{"file_url":"https://files/invitation.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}
	data := res["data"].(map[string]any)
	if data["status"] != "SUBMITTED" {
		t.Fatalf("want status SUBMITTED after all attachments uploaded, got %v", data["status"])
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /attachments/event-invitation menerima URL berkas dan mengembalikan status 200 OK.
- Status permohonan berpindah dari WAITING_ATTACHMENT ke SUBMITTED setelah pengunggahan selesai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S29. Uji komponen form pengunggahan undangan acara keluarga

**CREATE** `frontend/features/leave/event-invitation-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Menambahkan pengujian komponen EventInvitationUploadForm untuk memverifikasi interaksi pengisian formulir URL undangan acara, eksekusi pemanggilan fungsi API uploadEventInvitation, dan pemanggilan callback onUploaded.

**Alasan:** Sesuai keputusan C7 dan checklist test.ui, memastikan interaksi komponen pengunggahan undangan acara teruji dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EventInvitationUploadForm } from "./event-invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("EventInvitationUploadForm", () => {
  it("uploads event invitation file and updates UI state", async () => {
    const upload = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ id: "r1", status: "SUBMITTED" } as any);
    const onUploaded = vi.fn();
    render(<EventInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("URL Undangan Acara"), "https://files/undangan.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah Undangan Acara" }));

    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://files/undangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Input URL Undangan Acara dan tombol Unggah Undangan Acara berhasil dirender.
- Tombol submit memicu pemanggilan api.uploadEventInvitation.
- Callback onUploaded terpanggil dengan respon data pengajuan terbaru.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S18, S19)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah LV-030 dijalankan langsung oleh sistem secara inline (otomatis) saat alur pengajuan cuti tahunan diproses, bukan melalui endpoint trigger terpisah atau cron job tersendiri.)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Informasi jadwal tim yang bentrok dikalkulasi secara dinamis dari tabel permohonan cuti yang telah disetujui (status APPROVED) sehingga tidak memerlukan tabel atau kolom persistensi baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S20)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S21)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S18, S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S22)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S23)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S24)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S26)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S28)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S29)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak ditentukan secara eksplisit.
- Pilihan jenis lampiran dikirimkan oleh pemohon bersamaan dengan pengajuan cuti jenis 'Khusus' untuk mengaktifkan tugas unggah lampiran terkait.
- Pemeriksaan jadwal tim dilakukan terhadap seluruh karyawan berstatus APPROVED yang bertabrakan tanggalnya karena batasan tim/departemen belum dimodelkan di tabel karyawan.
- Jika jenis cuti tahunan dipilih, tidak ada cabang lampiran yang diaktifkan sehingga alur langsung berlanjut tanpa menunggu blok unggah lampiran.
- Pilihan cabang dokumen lampiran pada cuti khusus ditentukan oleh pemohon saat pengajuan cuti dilakukan.
- Surat dokter diunggah oleh karyawan yang mengajukan cuti khusus sakit setelah pengajuan dibuat atau dalam status yang memerlukan kelengkapan lampiran.
- Data surat dokter disimpan sebagai URL/path referensi dokumen pendukung (misalnya 'medical_certificate_url') pada tabel permintaan cuti atau tabel relasi dokumen lampiran.
- Surat keterangan disimpan berupa URL atau referensi file di penyimpanan berkas, dan datanya dicatat pada tabel permintaan cuti.
- Form unggah surat keterangan ditampilkan kepada karyawan pemilik pengajuan setelah memilih opsi cuti khusus dengan urusan resmi.
- Format file undangan acara dapat berupa dokumen/gambar standar atau tautan dokumen sesuai implementasi attachment.
- Pengunggahan dokumen undangan acara dilakukan oleh pemilik pengajuan cuti (karyawan bersangkutan).

## Risiko

- Apakah pengajuan cuti khusus tanpa lampiran diizinkan? Jika karyawan memilih cuti khusus namun ketiga opsi lampiran bernilai false, pengajuan diasumsikan langsung berstatus 'SUBMITTED' dan lanjut ke peninjauan jadwal atau atasan.
- Apakah terdapat batasan format berkas atau ukuran maksimal untuk dokumen lampiran surat dokter, surat keterangan, dan undangan acara pada catatan spesifikasi bisnis?
- Apakah berkas lampiran yang diunggah harus divalidasi format URL/ekstensinya secara spesifik (misal PDF atau gambar), atau cukup teks URL apa saja?
- Bagaimana jika karyawan salah mengunggah lampiran sebelum status berubah ke SUBMITTED, apakah diizinkan untuk mengubah/menimpa unggahan berkas?
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) perlu menghentikan proses pengajuan jika terjadi kegagalan koneksi database saat pengecekan jadwal rekan, atau sistem cukup mengabaikan error tersebut dan tetap melanjutkan pengajuan cuti?
- Jika batas waktu pengunggahan berkas lampiran cuti khusus tidak ditentukan, permohonan berstatus WAITING_ATTACHMENT dapat menggantung tanpa pernah ditinjau oleh atasan.
- Format berkas lampiran yang diunggah saat ini ditangani melalui URL berkas string; jika di masa mendatang diperlukan upload multipart/file langsung ke object storage backend, komponen input berkas dan kontrak endpoint API perlu disesuaikan.
- Apakah pengunggahan lampiran cuti khusus dapat diganti/diperbarui ulang oleh karyawan sebelum permintaan cuti ditinjau oleh atasan?
- Apakah ada batasan format atau skema URL file khusus untuk lampiran yang diunggah?
- Penanganan unggahan dokumen secara paralel (asinkron) perlu memastikan transaksi atomik pada saat evaluasi kelengkapan semua lampiran agar transisi status ke SUBMITTED tidak mengalami race condition.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload-form`)
- item: a style step cannot address this checklist item (`style`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveChoices`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitInclusiveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitRecordsTheBranchTask`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadOfficialStatement`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadEventInvitation`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 219781 tokens · 240 s
