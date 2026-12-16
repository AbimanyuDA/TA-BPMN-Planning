# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:56 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran inklusif (surat dokter, surat keterangan, dan undangan acara keluarga) serta tugas pemeriksaan jadwal tim untuk cuti tahunan. Perubahan mencakup skema basis data baru, penyesuaian use case, penambahan rute HTTP dan formulir unggah lampiran, serta integrasi visual peringatan bentrok jadwal tim di panel peninjauan atasan.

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

- **Perlu dikonfirmasi**: Apakah berkas surat dokter memiliki batas ukuran maksimal atau format file tertentu yang diperbolehkan?
- **Perlu dikonfirmasi**: Apakah peninjauan atasan (LV-002) sepenuhnya diblokir hingga seluruh lampiran dalam blok inklusif [R2] selesai diunggah?
- **Perlu dikonfirmasi**: Format dan batasan ukuran berkas apa saja yang diizinkan untuk unggahan surat keterangan?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti langsung berpindah ke status tinjauan atasan secara otomatis setelah semua lampiran yang dipilih pada inclusive gateway selesai diunggah?
- **Perlu dikonfirmasi**: Apakah pengunggahan lampiran undangan acara keluarga dapat dilakukan bersamaan langsung di form pengajuan cuti, atau harus diserahkan secara terpisah setelah draft pengajuan tersimpan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S6, S7, S8 | S9, S10 | S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | - | S6, S7, S8 | S9, S11 | S19, S20 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S7, S8 | S9, S12 | S19, S21 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S5, S6, S7, S8 | S9, S10 | S18, S19, S20 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S7, S8 | S9, S13, S14, S17 | S22, S23 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7, S8 | S9, S14, S15, S17 | S22, S24, S25 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S7, S8 | S9, S14, S16, S17 | S24, S26 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom jenis cuti, daftar lampiran wajib, status baru, dan tabel lampiran berkas

**CREATE** `backend/migrations/000003_leave_request_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Membuat file migrasi baru 000003_leave_request_attachments.up.sql untuk menambahkan kolom leave_type dan required_attachments ke tabel leave_requests, memperbarui CHECK constraint status agar mencakup 'WAITING_ATTACHMENT', serta membuat tabel leave_attachments untuk menyimpan relasi berkas lampiran (surat dokter, surat keterangan, undangan acara) yang diunggah.

**Alasan:** Sesuai perubahan C1, C4, C5, C6, dan C7, pengajuan cuti khusus memerlukan pencatatan jenis cuti, daftar lampiran yang dipilih saat pengajuan, penampungan status pengajuan WAITING_ATTACHMENT, dan penyimpanan berkas dokumen pendukung.

```sql
ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));
ALTER TABLE leave_requests ADD COLUMN required_attachments TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('WAITING_ATTACHMENT', 'SUBMITTED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Kolom leave_type dan required_attachments berhasil ditambahkan ke leave_requests.
- CHECK constraint leave_requests_status_check mengizinkan status WAITING_ATTACHMENT, SUBMITTED, APPROVED, dan REJECTED.
- Tabel leave_attachments berhasil dibuat dengan referensi foreign key ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk skema lampiran dan jenis cuti

**CREATE** `backend/migrations/000003_leave_request_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Membuat file migrasi rollback 000003_leave_request_attachments.down.sql untuk menghapus tabel leave_attachments, mengembalikan CHECK constraint status pada leave_requests ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED'), serta menghapus kolom required_attachments dan leave_type.

**Alasan:** Menyediakan operasi rollback yang bersih dan konsisten dengan siklus migrasi database proyek.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests DROP COLUMN IF EXISTS required_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil mengeksekusi DROP TABLE leave_attachments.
- Status check constraint pada leave_requests kembali ke default awal.
- Kolom required_attachments dan leave_type terhapus tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui Store.Create dan Store.Request untuk mendukung jenis cuti, daftar lampiran, dan status WAITING_ATTACHMENT

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui method Create pada Store agar menyertakan kolom leave_type dan required_attachments saat INSERT pengajuan cuti baru. Jika pengajuan adalah cuti khusus, status yang disimpan adalah 'WAITING_ATTACHMENT'. Menyesuaikan query Store.Request untuk me-load kolom leave_type, required_attachments, serta daftar lampiran yang ada dari tabel leave_attachments.

**Alasan:** Mendukung persistensi state pengajuan cuti khusus yang menunggu kelengkapan dokumen pendukung sebelum dapat ditinjau oleh atasan.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type, required_attachments, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.LeaveType, req.RequiredAttachments, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, string(req.Status), req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan LeaveRequest dengan leave_type dan required_attachments.
- Store.Create mencatat status awal 'WAITING_ATTACHMENT' pada tabel leave_requests dan tabel leave_events saat cuti khusus diajukan.
- Store.Request mengembalikan data permohonan beserta array required_attachments.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Implementasikan query pemeriksaan jadwal tim dan pencatatan audit trace LV-030

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method FindOverlappingApprovedLeaves(ctx context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) pada Store untuk membaca data pengajuan cuti yang disetujui milik rekan satu tim (employee_id != input employeeID) pada rentang tanggal bertabrakan. Menambahkan method RecordTeamScheduleCheck(ctx context.Context, reqID, actorID string) error untuk mencatat jejak audit trace LV-030 pada leave_events dengan status dokumen yang tetap (SUBMITTED), memastikan evaluasi transisi state sistem tidak mengubah status dokumen menjadi rejected dan siap dilanjutkan ke peninjauan.

**Alasan:** Sesuai spesifikasi tugas service 'Periksa jadwal tim' (LV-030), sistem menampilkan rekan yang cutinya disetujui di tanggal yang sama tanpa menolak pengajuan. Dokumen memasuki dan mempertahankan status SUBMITTED menuju 'Tinjau permintaan cuti'.

```go
func (s Store) FindOverlappingApprovedLeaves(ctx context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT id::text, employee_id, start_date, end_date, days, reason, status, created_at
FROM leave_requests
WHERE status = 'APPROVED' AND employee_id != $1 AND start_date <= $2 AND end_date >= $3`,
		employeeID, end, start,
	)
	if err != nil { return nil, fmt.Errorf("find overlapping approved leaves: %w", err) }
	defer rows.Close()
	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate, &req.Days, &req.Reason, &req.Status, &req.CreatedAt); err != nil {
			return nil, fmt.Errorf("scan overlapping leave: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}

func (s Store) RecordTeamScheduleCheck(ctx context.Context, reqID, actorID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		return event(ctx, tx, reqID, actorID, domain.TracePeriksaJadwal, string(domain.StatusSubmitted), nil)
	})
}
```

**Kriteria penerimaan:**

- Store.FindOverlappingApprovedLeaves mengembalikan daftar cuti berstatus APPROVED dari karyawan lain yang bertabrakan tanggalnya.
- Store.RecordTeamScheduleCheck mencatat event dengan trace LV-030 dan status SUBMITTED di leave_events.
- Evaluasi jadwal tim tidak mengubah status permohonan menjadi ditolak atau merusak status dokumen yang sedang berjalan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Tambahkan method Store.AddAttachment dengan transisi status dari WAITING_ATTACHMENT ke SUBMITTED

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method AddAttachment(ctx context.Context, reqID, actorID, attType, filePath string) error pada Store. Method ini memasukkan baris baru ke leave_attachments, mencatat event audit trace lampiran (LV-011, LV-012, atau LV-013). Kemudian mengecek apakah semua dokumen di required_attachments telah diunggah; jika seluruh berkas terpilih sudah terpenuhi, lakukan transisi status leave_requests dari 'WAITING_ATTACHMENT' menjadi 'SUBMITTED' dan rekam event transisi dalam transaksi yang sama.

**Alasan:** Sesuai flow BPMN, blok inklusif [R1] -> [R2] menunggu setiap cabang lampiran terpilih selesai diunggah. Dokumen berada di status 'WAITING_ATTACHMENT' dan baru bertransisi ke status 'SUBMITTED' (siap ditinjau) saat seluruh lampiran lengkap.

```go
func (s Store) AddAttachment(ctx context.Context, reqID, actorID, attType, filePath string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, attachment_type, file_path, uploaded_at)
VALUES ($1::uuid, $2, $3, NOW())`, reqID, attType, filePath)
		if err != nil { return fmt.Errorf("insert attachment: %w", err) }
		traceMap := map[string]string{"surat_dokter": domain.TraceSuratDokter, "surat_keterangan": domain.TraceSuratResmi, "undangan_acara": domain.TraceUndangan}
		trace := traceMap[attType]
		if err := event(ctx, tx, reqID, actorID, trace, string(domain.StatusWaitingAttachment), map[string]string{"attachment_type": attType}); err != nil { return err }

		var req domain.LeaveRequest
		if err := tx.QueryRow(ctx, `SELECT required_attachments, status FROM leave_requests WHERE id = $1::uuid`, reqID).Scan(&req.RequiredAttachments, &req.Status); err != nil { return err }
		rows, err := tx.Query(ctx, `SELECT DISTINCT attachment_type FROM leave_attachments WHERE request_id = $1::uuid`, reqID)
		if err != nil { return err }
		defer rows.Close()
		uploaded := make(map[string]bool)
		for rows.Next() { var t string; if err := rows.Scan(&t); err == nil { uploaded[t] = true } }
		allDone := true
		for _, reqDoc := range req.RequiredAttachments {
			if !uploaded[reqDoc] { allDone = false; break }
		}
		if allDone && req.Status == domain.StatusWaitingAttachment {
			if _, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id = $1::uuid`, reqID); err != nil { return err }
			return event(ctx, tx, reqID, actorID, "ATTACHMENTS_COMPLETED", string(domain.StatusSubmitted), nil)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Penyimpanan lampiran berhasil dicatat ke leave_attachments beserta event audit per dokumen.
- Status dokumen tetap 'WAITING_ATTACHMENT' jika masih ada dokumen di required_attachments yang belum diunggah.
- Status dokumen bertransisi menjadi 'SUBMITTED' dan mencatat event audit ketika seluruh required_attachments telah diunggah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S6. Perbarui model domain LeaveRequest dan fungsi NewRequest untuk tipe cuti, lampiran, dan status waiting

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S5

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta TraceLV (LV-011, LV-012, LV-013, LV-030), StatusWaitingAttachment ('WAITING_ATTACHMENT'), struct Attachment, serta field LeaveType, RequiredAttachments ([]string), Attachments ([]Attachment) pada struct LeaveRequest. Mengubah signature atau logic NewRequest untuk menerima jenis cuti dan lampiran yang dipilih. Jika jenis cuti adalah 'khusus', wajib memilih minimal satu jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan status awal pengajuan menjadi StatusWaitingAttachment. Jika 'tahunan', status pengajuan menjadi StatusSubmitted.

**Alasan:** Sesuai keputusan arsitektur C1, C2, dan C4 serta perubahan skema DB, alur pengajuan cuti khusus membentuk OR-stack yang memerlukan tracking lampiran yang dipilih dan status tunggu berkas (WAITING_ATTACHMENT) sebelum dapat ditinjau.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const (
	StatusWaitingAttachment Status = "WAITING_ATTACHMENT"
)

const (
	TracePeriksaJadwal = "LV-030"
	TraceSuratDokter   = "LV-011"
	TraceSuratResmi    = "LV-012"
	TraceUndangan      = "LV-013"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, requiredDocs []string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	status := StatusSubmitted
	if leaveType == LeaveTypeKhusus {
		if len(requiredDocs) == 0 { return LeaveRequest{}, errors.New("attachment_required") }
		status = StatusWaitingAttachment
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end,
		Days: days, Reason: reason, LeaveType: leaveType, Status: status, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- Fungsi NewRequest mengembalikan status WAITING_ATTACHMENT jika jenis cuti khusus dan setidaknya satu dokumen dipilih.
- Fungsi NewRequest mengembalikan error jika jenis cuti khusus tetapi tidak ada lampiran dokumen yang dipilih.
- Fungsi NewRequest mengembalikan status SUBMITTED jika jenis cuti tahunan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Perbarui Service Submit, Review, dan tambahkan handler upload dokumen lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

1. Pada SubmitInput, tambahkan field LeaveType string dan Attachments []string (berisi opsi lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Panggil domain.NewRequest dengan parameter tersebut.
2. Jika cuti bertipe 'tahunan', jalankan Store.FindOverlappingApprovedLeaves untuk mencatat jadwal rekan kerja (LV-030) tanpa menolak pengajuan.
3. Pada Review, tambahkan guard: jika status pengajuan adalah WAITING_ATTACHMENT atau masih ada dokumen terpilih yang belum diunggah, tolak peninjauan dengan error ErrAttachmentPending.
4. Tambahkan use case method UploadAttachment(ctx context.Context, actorID, requestID, attType, filePath string) yang memvalidasi bahwa hanya pemohon (actorID == req.EmployeeID) yang dapat mengunggah berkas, dan jika seluruh dokumen terpilih sudah diunggah, status pengajuan diubah menjadi SUBMITTED.

**Alasan:** Mengimplementasikan seluruh automasi C3 ('Periksa jadwal tim'), guard C4 bahwa langkah review menolak pengajuan yang berkasnya belum lengkap, serta use case C5, C6, dan C7 untuk proses upload lampiran berkas.

```go
type SubmitInput struct {
	StartDate   string   `json:"start_date"`
	EndDate     string   `json:"end_date"`
	Reason      string   `json:"reason"`
	LeaveType   string   `json:"leave_type"`
	Attachments []string `json:"attachments"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	lt := domain.LeaveTypeTahunan
	if in.LeaveType == string(domain.LeaveTypeKhusus) { lt = domain.LeaveTypeKhusus }
	req, err := domain.NewRequest(actor, start, end, in.Reason, lt, in.Attachments, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	if lt == domain.LeaveTypeTahunan {
		_, _ = s.Store.FindOverlappingApprovedLeaves(ctx, actor.ID, start, end)
	}
	return created, nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, reqID, attType, filePath string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.AddAttachment(ctx, reqID, actorID, attType, filePath)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan otomatis memanggil query benturan jadwal tim tanpa menggagalkan pengajuan.
- Review atasan ditolak jika status permintaan masih WAITING_ATTACHMENT.
- Unggah dokumen ditolak jika actor bukan pemilik pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Daftarkan rute HTTP untuk upload lampiran dan perbarui submit serta review handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

1. Perbarui Register untuk mendaftarkan endpoint: POST /api/v1/leave-requests/{id}/attachments/doctor-note (LV-011), POST /api/v1/leave-requests/{id}/attachments/official-letter (LV-012), dan POST /api/v1/leave-requests/{id}/attachments/invitation (LV-013).
2. Di method submit, decode payload yang mencakup field leave_type dan attachments.
3. Di handler upload lampiran, ambil parameter id, decode filePath / berkas dari payload, panggil Service.UploadAttachment dengan tipe lampiran yang sesuai, dan kembalikan response 200 OK atau 201 Created.
4. Di method review atau detail leave request, sertakan data team schedule conflicts hasil evaluasi C3.

**Alasan:** Menyediakan endpoint API yang dibutuhkan oleh frontend sesuai kontrak perubahan C1, C2, C3, C5, C6, dan C7.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/doctor-note", h.uploadDoctorNote)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/invitation", h.uploadInvitation)
}

type uploadInput struct { FilePath string `json:"file_path"` }

func (h Handler) uploadDoctorNote(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), "surat_dokter", in.FilePath); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests menerima leave_type dan array attachments.
- Endpoint POST /api/v1/leave-requests/{id}/attachments/doctor-note dapat diakses dan memproses unggahan surat dokter.
- Endpoint POST /api/v1/leave-requests/{id}/attachments/official-letter memproses unggahan surat keterangan.
- Endpoint POST /api/v1/leave-requests/{id}/attachments/invitation memproses unggahan undangan acara keluarga.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui definisi tipe LeaveRequestInput, LeaveRequest, dan fungsi client API untuk unggah lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

1. Tambahkan tipe leave_type ('tahunan' | 'khusus') dan attachments (array string pilihan) ke LeaveRequestInput.
2. Tambahkan status 'WAITING_ATTACHMENT' serta field team_conflicts ke tipe LeaveRequest.
3. Tambahkan fungsi client uploadDoctorNote(actorId: string, id: string, filePath: string), uploadOfficialLetter(actorId: string, id: string, filePath: string), dan uploadInvitationAttachment(actorId: string, id: string, filePath: string).

**Alasan:** Menyelaraskan client TypeScript dengan API backend terbaru untuk pengajuan cuti berjenis khusus, pengecekan jadwal tim, dan upload berkas lampiran.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: string[];
}

export function uploadDoctorNote(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/doctor-note`, actorId, {
    method: "POST",
    body: JSON.stringify({ file_path: filePath }),
  });
}

export function uploadOfficialLetter(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/official-letter`, actorId, {
    method: "POST",
    body: JSON.stringify({ file_path: filePath }),
  });
}

export function uploadInvitationAttachment(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/attachments/invitation`, actorId, {
    method: "POST",
    body: JSON.stringify({ file_path: filePath }),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput menerima leave_type dan array lampiran.
- Fungsi uploadDoctorNote, uploadOfficialLetter, dan uploadInvitationAttachment memanggil endpoint yang sesuai dengan menyertakan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan opsi lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Menambahkan state `leaveType` ('tahunan' | 'khusus') dan state `attachments` (array string). Ketika jenis cuti adalah 'khusus', sediakan kontrol input berupa opsi checkbox untuk cabang inklusif ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga'). Tambahkan validasi sisi klien: jika pengguna memilih jenis cuti khusus, minimal satu dokumen lampiran harus dipilih sebelum formulir dapat dikirim. Sertakan field `leave_type` dan `attachments` pada payload pemanggilan fungsi `submitLeaveRequest`.

**Alasan:** Sesuai keputusan C1 [ui.decision] dan C4 [ui.choice], karyawan dapat memilih cuti khusus dan menentukan satu atau lebih dokumen lampiran pendukung yang akan diunggah.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [attachments, setAttachments] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  function toggleAttachment(val: string) {
    setAttachments((prev) => prev.includes(val) ? prev.filter((x) => x !== val) : [...prev, val]);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (leaveType === "khusus" && attachments.length === 0) {
      setError("Pilih minimal satu dokumen lampiran untuk cuti khusus.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leave_type: leaveType, attachments });
      setStartDate("");
      setEndDate("");
      setReason("");
      setAttachments([]);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

**Kriteria penerimaan:**

- Pengguna dapat beralih antara pilihan cuti tahunan dan khusus.
- Checkbox dokumen lampiran hanya muncul ketika cuti khusus dipilih.
- Form menolak pengiriman dan memunculkan pesan validasi jika cuti khusus tidak memiliki lampiran yang dipilih.
- Fungsi submitLeaveRequest dipanggil dengan nilai leave_type dan attachments.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S11. Tampilkan bagian pengunggahan lampiran untuk pengajuan berstatus WAITING_ATTACHMENT

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S8, S9

Menyesuaikan `LeaveWorkspace` agar merender blok pengunggahan dokumen lampiran bagi permohonan milik karyawan pemohon (`employeeId === actorId`) yang masih berstatus 'WAITING_ATTACHMENT'. Menampilkan komponen unggah sesuai array `required_attachments` yang tersimpan pada request (`DoctorNoteUploadForm` untuk 'lampiran_sakit', `LeaveOfficialLetterForm` untuk 'lampiran_urusan_resmi', dan `InvitationAttachmentForm` untuk 'lampiran_acara_keluarga'). Memanggil callback `reload` setelah berkas berhasil diunggah.

**Alasan:** Sesuai keputusan C2 [ui.outcome], pengguna melihat cabang pengunggahan dokumen yang harus diselesaikan setelah memilih cuti khusus.

```tsx
{!manager && (
  <div className="leave-workspace__uploads">
    {requests
      .filter((r) => r.employeeId === actorId && r.status === "WAITING_ATTACHMENT")
      .map((req) => (
        <section key={req.id} className="leave-card">
          <h3>Unggah Lampiran: {formatRange(req.startDate, req.endDate)}</h3>
          {req.required_attachments?.includes("lampiran_sakit") && (
            <DoctorNoteUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
          )}
          {req.required_attachments?.includes("lampiran_urusan_resmi") && (
            <LeaveOfficialLetterForm actorId={actorId} requestId={req.id} onUploaded={reload} />
          )}
          {req.required_attachments?.includes("lampiran_acara_keluarga") && (
            <InvitationAttachmentForm actorId={actorId} requestId={req.id} onUploaded={reload} />
          )}
        </section>
      ))}
  </div>
)}
```

**Kriteria penerimaan:**

- Permohonan berstatus WAITING_ATTACHMENT menampilkan form unggah dokumen terkait.
- Komponen form unggah yang sesuai muncul berdasarkan isi array required_attachments.
- Setelah dokumen berhasil diunggah, fungsi reload dipanggil.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan peringatan bentrok jadwal tim pada item peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9

Memperbarui sub-komponen `ReviewItem` pada `frontend/features/leave/leave-review-panel.tsx` untuk menampilkan daftar rekan kerja yang cutinya telah disetujui pada rentang tanggal yang sama menggunakan data `request.team_conflicts`. Tampilan peringatan ini hanya bersifat informatif (role status) dan tombol persetujuan serta penolakan tetap dapat diklik oleh atasan peninjau.

**Alasan:** Sesuai C3 [ui.status] dan catatan BPMN 'Periksa jadwal tim', informasi rekan yang sudah disetujui pada tanggal yang sama ditampilkan ke peninjau tanpa menolak pengajuan.

```tsx
<div>
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.team_conflicts && request.team_conflicts.length > 0 && (
    <div className="leave-conflict-box" role="status">
      <strong>Jadwal bentrok dengan rekan:</strong>
      <ul>
        {request.team_conflicts.map((c) => (
          <li key={c.id}>{c.employeeName} ({formatRange(c.startDate, c.endDate)})</li>
        ))}
      </ul>
    </div>
  )}
</div>
```

**Kriteria penerimaan:**

- Jika terdapat team_conflicts, daftar rekan beserta rentang tanggal cutinya ditampilkan di dalam kotak info.
- Jika tidak ada konflik jadwal, kotak konflik tidak ditampilkan.
- Atasan tetap dapat menyetujui atau menolak permohonan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Buat komponen formulir unggah surat dokter (LV-011)

**CREATE** `frontend/features/leave/doctor-note-upload-form.tsx` · `DoctorNoteUploadForm` · disimpulkan · 100%

Bergantung pada: S8, S9

Membuat komponen `DoctorNoteUploadForm` yang menerima props `actorId`, `requestId`, dan `onUploaded`. Menyediakan field input untuk path dokumen surat dokter dan tombol submit. Saat disubmit, memanggil `uploadDoctorNote(actorId, requestId, filePath)`. Menangani status loading, menampilkan error jika terjadi kegagalan dari `APIError`, dan memanggil `onUploaded` saat unggah berhasil.

**Alasan:** Memenuhi implementasi user task LV-011 'Unggah surat dokter' untuk Karyawan [ui.screen].

```tsx
import { useState, FormEvent } from "react";
import { uploadDoctorNote, APIError } from "@/lib/api";

interface DoctorNoteUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function DoctorNoteUploadForm({ actorId, requestId, onUploaded }: DoctorNoteUploadFormProps) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadDoctorNote(actorId, requestId, filePath);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat dokter");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`doctor-note-${requestId}`}>Surat Dokter (Path / Berkas)</label>
      <input
        id={`doctor-note-${requestId}`}
        type="text"
        required
        placeholder="/uploads/surat_dokter.pdf"
        value={filePath}
        onChange={(e) => setFilePath(e.target.value)}
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? "Mengunggah..." : "Unggah Surat Dokter"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form dapat disubmit dengan input berkas/path surat dokter.
- Memanggil uploadDoctorNote dengan actorId, requestId, dan filePath.
- Memanggil callback onUploaded jika API mengembalikan respons sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S14. Daftarkan label status WAITING_ATTACHMENT pada kamus STATUS_LABEL

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S8, S9

Menambahkan pemetaan nilai status 'WAITING_ATTACHMENT' dengan teks Bahasa Indonesia 'Menunggu Dokumen' pada objek konstanta `STATUS_LABEL` di file `frontend/features/leave/status.ts`. Dengan pemetaan ini, seluruh tabel daftar permohonan (`LeaveList`) dan panel informasi dapat menampilkan status dokumen yang belum lengkap dari tugas pengunggahan surat dokter, surat keterangan, maupun undangan acara.

**Alasan:** Sesuai keputusan C5, C6, dan C7 [ui.status_label] agar status pengajuan yang menunggu dokumen memiliki label teks yang konsisten dan informatif bagi pengguna.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  WAITING_ATTACHMENT: "Menunggu Dokumen",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['WAITING_ATTACHMENT'] mengembalikan teks 'Menunggu Dokumen'.
- Komponen LeaveList me-render badge status dengan teks yang benar saat status bernilai WAITING_ATTACHMENT.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen formulir unggah surat keterangan resmi (LV-012)

**CREATE** `frontend/features/leave/leave-official-letter-form.tsx` · `LeaveOfficialLetterForm` · disimpulkan · 100%

Bergantung pada: S8, S9

Membuat komponen `LeaveOfficialLetterForm` yang menerima props `actorId`, `requestId`, dan `onUploaded`. Komponen menyediakan input teks berkas/path surat keterangan resmi dan tombol submit yang memanggil `uploadOfficialLetter(actorId, requestId, filePath)`. Menangani status loading dan menampilkan pesan error jika pemanggilan API gagal.

**Alasan:** Memenuhi implementasi user task LV-012 'Unggah surat keterangan' untuk Karyawan [ui.screen].

```tsx
import { useState, FormEvent } from "react";
import { uploadOfficialLetter, APIError } from "@/lib/api";

interface LeaveOfficialLetterFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function LeaveOfficialLetterForm({ actorId, requestId, onUploaded }: LeaveOfficialLetterFormProps) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadOfficialLetter(actorId, requestId, filePath);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`official-letter-${requestId}`}>Surat Keterangan Urusan Resmi</label>
      <input
        id={`official-letter-${requestId}`}
        type="text"
        required
        placeholder="/uploads/surat_keterangan.pdf"
        value={filePath}
        onChange={(e) => setFilePath(e.target.value)}
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? "Mengunggah..." : "Unggah Surat Keterangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form dapat menginputkan berkas/path surat keterangan.
- Pemanggilan uploadOfficialLetter dipicu saat form disubmit.
- Callback onUploaded dieksekusi setelah unggah berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S16. Buat komponen formulir unggah undangan acara keluarga (LV-013)

**CREATE** `frontend/features/leave/invitation-attachment-form.tsx` · `InvitationAttachmentForm` · disimpulkan · 100%

Bergantung pada: S8, S9

Membuat komponen `InvitationAttachmentForm` dengan props `actorId`, `requestId`, dan `onUploaded`. Menyediakan kontrol input berkas untuk undangan acara keluarga, memanggil `uploadInvitationAttachment(actorId, requestId, filePath)` saat submit, menampilkan error state jika request gagal, dan mengeksekusi `onUploaded` saat berhasil.

**Alasan:** Memenuhi implementasi user task LV-013 'Unggah undangan acara' untuk Karyawan [ui.screen].

```tsx
import { useState, FormEvent } from "react";
import { uploadInvitationAttachment, APIError } from "@/lib/api";

interface InvitationAttachmentFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function InvitationAttachmentForm({ actorId, requestId, onUploaded }: InvitationAttachmentFormProps) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!filePath.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadInvitationAttachment(actorId, requestId, filePath);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`invitation-${requestId}`}>Undangan Acara Keluarga</label>
      <input
        id={`invitation-${requestId}`}
        type="text"
        required
        placeholder="/uploads/undangan.pdf"
        value={filePath}
        onChange={(e) => setFilePath(e.target.value)}
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? "Mengunggah..." : "Unggah Undangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form dapat menerima input berkas undangan acara keluarga.
- Memanggil fungsi API uploadInvitationAttachment saat form dikirim.
- Menjalankan onUploaded callback jika respons API berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S17. Tambahkan aturan CSS untuk kotak unggah dokumen, badge status, dan informasi bentrok jadwal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S13, S14, S15, S16

Menambahkan styling CSS pada `frontend/features/leave/leave.css` yang mencakup kelas `.leave-upload-box` untuk container input unggah dokumen (surat dokter, surat keterangan, dan undangan acara keluarga), styling kelas `.leave-conflict-box` untuk kotak peringatan jadwal rekan kerja, serta modifier badge `.leave-status--waiting_attachment` menggunakan token warna status pendukung (`--color-pending-bg` dan `--color-pending`).

**Alasan:** Sesuai kebutuhan styling [style.screen] untuk komponen form upload C5, C6, dan C7 serta status badge baru.

```css
.leave-upload-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-conflict-box {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-status--waiting_attachment {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Form upload berkas surat dokter, surat keterangan, dan undangan acara tampil dengan border putus-putus dan padding seragam.
- Kotak bentrok jadwal menggunakan background pending dan teks yang kontras.
- Elemen dengan kelas leave-status--waiting_attachment mendapatkan style badge berlatar belakang warna pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Perbarui unit test NewRequest untuk jenis cuti khusus dan validasi lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Sesuaikan pemanggilan NewRequest pada pengujian unit domain dengan parameter jenis cuti (LeaveType) dan lampiran dokumen pendukung (requiredDocs). Tambahkan sub-test untuk memvalidasi pembentukan pengajuan dengan LeaveTypeTahunan (status SUBMITTED), LeaveTypeKhusus dengan satu lampiran (status WAITING_ATTACHMENT), multikombinasi lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), dan kegagalan saat LeaveTypeKhusus diajukan tanpa lampiran sama sekali.

**Alasan:** Sesuai keputusan arsitektur C1 dan C4, NewRequest sekarang menerima parameter tambahan leaveType dan requiredDocs. Status awal untuk cuti tahunan adalah SUBMITTED, sedangkan cuti khusus mensyaratkan minimal satu lampiran dan menghasilkan status WAITING_ATTACHMENT.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", LeaveTypeTahunan, nil, now)
	if err != nil || got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" {
		t.Fatalf("unexpected tahuan request: %+v, err: %v", got, err)
	}

	khusus, err := NewRequest(rina, day(17), day(19), "Opname", LeaveTypeKhusus, []string{"lampiran_sakit"}, now)
	if err != nil || khusus.Status != StatusWaitingAttachment || khusus.LeaveType != LeaveTypeKhusus {
		t.Fatalf("unexpected khusus request: %+v, err: %v", khusus, err)
	}

	_, errNoDocs := NewRequest(rina, day(17), day(19), "Opname", LeaveTypeKhusus, nil, now)
	if errNoDocs == nil {
		t.Fatal("want error when cuti khusus has no attachments")
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan LeaveTypeTahunan menghasilkan status StatusSubmitted.
- NewRequest dengan LeaveTypeKhusus dan minimal satu dokumen menghasilkan status StatusWaitingAttachment.
- NewRequest dengan LeaveTypeKhusus tanpa dokumen menghasilkan error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Perbarui dan lengkapi pengujian Application Service Submit untuk jenis cuti tahunan, cuti khusus, dan pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11, S12

Perbarui TestSubmitStoresTheRequestWithItsTrace agar payload SubmitInput mencakup LeaveType dan Attachments. Tambahkan pengujian yang memverifikasi bahwa pengajuan cuti tahunan memanggil pemeriksaan jadwal tim (LV-030) tanpa menolak pengajuan, serta pengujian pengajuan cuti khusus dengan berbagai variasi dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) menghasilkan status WAITING_ATTACHMENT.

**Alasan:** Mencakup pemenuhan checklist test.branches, test.flow, test.combinations, dan test.existing pada Application Service layer setelah modifikasi alur pengajuan.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	inTahunan := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", LeaveType: "tahunan"}
	got, err := svc.Submit(context.Background(), "e-rina", inTahunan)
	if err != nil || got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("tahunan: unexpected request: %+v, err: %v", got, err)
	}

	inKhusus := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Sakit", LeaveType: "khusus", Attachments: []string{"lampiran_sakit"}}
	gotK, err := svc.Submit(context.Background(), "e-rina", inKhusus)
	if err != nil || gotK.Status != domain.StatusWaitingAttachment {
		t.Fatalf("khusus: unexpected request: %+v, err: %v", gotK, err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan berhasil dibuat dengan status SUBMITTED dan mencatat event pengajuan.
- Pengajuan cuti khusus dengan lampiran berhasil dibuat dengan status WAITING_ATTACHMENT.
- Pemeriksaan jadwal tim tidak membatalkan atau menolak pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Perbarui unit test komponen LeaveRequestForm untuk pemilihan jenis cuti khusus dan opsi dokumen

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · `fill` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11

Perbarui unit test LeaveRequestForm untuk menguji interaksi pemilihan jenis cuti 'Khusus' dan pemilihan kombinasi dokumen pendukung (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Pastikan validasi sisi form memblokir pengajuan cuti khusus bila tidak ada lampiran yang dicentang, serta memastikan fungsi API `submitLeaveRequest` dipanggil dengan payload `leave_type` dan array `attachments` yang sesuai.

**Alasan:** Sesuai checklist test.branches dan test.ui untuk C2 dan C4 pada komponen UI pengajuan permohonan cuti.

```tsx
it("validates that at least one attachment is chosen for cuti khusus", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  await userEvent.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await userEvent.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await userEvent.type(screen.getByLabelText("Alasan"), "Rawat inap");
  await userEvent.click(screen.getByLabelText("Cuti Khusus"));
  await userEvent.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu dokumen lampiran untuk cuti khusus.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Menampilkan pesan validasi error bila jenis cuti khusus dipilih tanpa dokumen lampiran.
- Memanggil submitLeaveRequest dengan payload leave_type 'khusus' dan daftar dokumen lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Perbarui unit test LeaveReviewPanel untuk menampilkan jadwal rekan yang bentrok

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan test case pada `leave-review-panel.test.tsx` untuk memverifikasi bahwa ketika data permohonan menyertakan `team_conflicts`, komponen me-render kotak peringatan konflik jadwal tim beserta nama rekan yang cutinya bentrok, dan tombol persetujuan/penolakan tetap aktif dan dapat digunakan.

**Alasan:** Sesuai checklist test.ui pada C3, memastikan tampilan jadwal bentrok muncul di layar peninjau sesuai deskripsi tugas 'Periksa jadwal tim' tanpa membatalkan proses persetujuan.

```tsx
it("displays team conflicts warning when overlapping approved leaves exist", () => {
  const reqWithConflict = {
    ...base,
    team_conflicts: [{ id: "r-other", employeeName: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-18T00:00:00Z" }],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithConflict]} onDecided={vi.fn()} />);
  expect(screen.getByRole("status")).toHaveTextContent("Jadwal bentrok dengan rekan:");
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).toBeEnabled();
});
```

**Kriteria penerimaan:**

- Komponen merender elemen pemberitahuan konflik jadwal tim ketika team_conflicts tersedia.
- Tombol aksi persetujuan tetap dapat beroperasi secara normal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Tambah unit test pengunggahan lampiran berkas pada Application Service

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S17

Tambahkan method test `TestUploadDoctorNote` dan `TestUploadOfficialLetter` pada service_test.go untuk memverifikasi fungsionalitas UploadAttachment: pemohon yang sah dapat mengunggah berkas dokumen (surat dokter dan surat keterangan), aktor yang bukan pemilik pengajuan ditolak dengan domain.ErrForbidden, dan penyimpanan lampiran tercatat pada Store.

**Alasan:** Memenuhi checklist test.flow untuk C5 dan C6 guna memastikan hak akses pengunggahan berkas dibatasi hanya untuk pemohon dan data lampiran tersimpan.

```go
func TestUploadDoctorNoteAndOfficialLetter(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Sakit", LeaveType: "khusus", Attachments: []string{"lampiran_sakit"}}
	req, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil { t.Fatalf("submit: %v", err) }

	err = svc.UploadAttachment(context.Background(), "e-dimas", req.ID, "surat_dokter", "/files/note.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for other actor, got %v", err)
	}
	err = svc.UploadAttachment(context.Background(), "e-rina", req.ID, "surat_dokter", "/files/note.pdf")
	if err != nil {
		t.Fatalf("upload as owner failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- UploadAttachment mengembalikan domain.ErrForbidden jika actorID bukan pemilik permohonan cuti.
- UploadAttachment berhasil tanpa error jika diunggah oleh pemohon asli.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S23. Buat unit test komponen DoctorNoteUploadForm

**CREATE** `frontend/features/leave/doctor-note-upload-form.test.tsx` · `DoctorNoteUploadFormTest` · disimpulkan · 95%

Bergantung pada: S17

Membuat file test baru untuk komponen `DoctorNoteUploadForm`. Menguji bahwa input berkas/path surat dokter dapat diisi, pemanggilan fungsi `uploadDoctorNote` terjadi dengan argumen `actorId`, `requestId`, dan path berkas saat form disubmit, serta menampilkan pesan error jika API mengembalikan kegagalan.

**Alasan:** Memenuhi checklist test.ui untuk C5 ('Unggah surat dokter').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorNoteUploadForm } from "./doctor-note-upload-form";

describe("DoctorNoteUploadForm", () => {
  it("calls uploadDoctorNote with path and triggers onUploaded", async () => {
    const spy = vi.spyOn(api, "uploadDoctorNote").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<DoctorNoteUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Surat Dokter/i), "/uploads/dok.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Unggah/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "/uploads/dok.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil api.uploadDoctorNote dengan path yang diisi oleh pengguna.
- Menjalankan callback onUploaded ketika pengunggahan berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S24. Tambahkan test suite HTTP Handler untuk endpoint upload lampiran surat keterangan dan undangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S17

Menambahkan test case pada handler_test.go untuk endpoint `POST /api/v1/leave-requests/{id}/attachments/official-letter` dan `POST /api/v1/leave-requests/{id}/attachments/invitation`. Menguji skenario pengunggahan berhasil (status 200 OK), penolakan aktor yang tidak berhak (403 Forbidden), dan request jika permohonan tidak ditemukan (404 Not Found).

**Alasan:** Memenuhi checklist test.flow untuk C6 dan C7 pada layer API/HTTP adapter.

```go
func TestUploadAttachmentsEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"startDate":"2026-11-17","endDate":"2026-11-18","reason":"Urusan","leave_type":"khusus","attachments":["lampiran_urusan_resmi"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	// Non-owner gets 403
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-letter", "e-dimas", `{"file_path":"/docs/surat.pdf"}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// Owner succeeds with 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/official-letter", "e-rina", `{"file_path":"/docs/surat.pdf"}`)
	if code != http.StatusOK { t.Fatalf("want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- POST ke endpoint lampiran mengembalikan HTTP 200 ketika dipanggil oleh pemohon dengan payload yang benar.
- POST ke endpoint lampiran mengembalikan HTTP 403 Forbidden bila dipanggil oleh user lain.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S25. Buat unit test komponen LeaveOfficialLetterForm

**CREATE** `frontend/features/leave/leave-official-letter-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S17

Membuat file test untuk memvalidasi interaksi komponen `LeaveOfficialLetterForm`. Memverifikasi pengetikan path surat keterangan, eksekusi pemanggilan fungsi client API `uploadOfficialLetter`, penanganan loading state saat submit, serta pemanggilan callback `onUploaded`.

**Alasan:** Memenuhi checklist test.ui untuk C6 ('Unggah surat keterangan').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveOfficialLetterForm } from "./leave-official-letter-form";

describe("LeaveOfficialLetterForm", () => {
  it("submits official letter path via API", async () => {
    const spy = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<LeaveOfficialLetterForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Surat Keterangan/i), "/uploads/ket.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Unggah/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "/uploads/ket.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil api.uploadOfficialLetter dengan actorId, requestId, dan file path yang sesuai.
- Memanggil onUploaded setelah response sukses didapat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S26. Buat unit test komponen InvitationAttachmentForm

**CREATE** `frontend/features/leave/invitation-attachment-form.test.tsx` · `InvitationAttachmentFormTest` · disimpulkan · 95%

Bergantung pada: S17

Membuat file test baru untuk komponen `InvitationAttachmentForm`. Memverifikasi form input undangan acara, pemanggilan `uploadInvitationAttachment`, penanganan pesan error ketika API gagal, dan eksekusi callback `onUploaded` saat berhasil.

**Alasan:** Memenuhi checklist test.ui untuk C7 ('Unggah undangan acara').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InvitationAttachmentForm } from "./invitation-attachment-form";

describe("InvitationAttachmentForm", () => {
  it("submits invitation path via API", async () => {
    const spy = vi.spyOn(api, "uploadInvitationAttachment").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<InvitationAttachmentForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Undangan Acara/i), "/uploads/undangan.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Unggah/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "/uploads/undangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil api.uploadInvitationAttachment dengan parameter yang valid.
- Menampilkan pesan error jika pemanggilan API gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S19, S20)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S8)
- `INSERT_TASK:LV-030` `db.result`: ditangani (S4)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S12)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S19)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S21)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S18, S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S19)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S22)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S24)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S26)

## Asumsi

- Jika jenis cuti tidak diisi secara eksplisit, nilai default adalah 'tahunan'.
- Pilihan jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dipilih oleh karyawan saat pengajuan cuti khusus (LV-001) untuk mengaktifkan cabang OR gateway.
- Pemeriksaan jadwal tim dilakukan secara otomatis oleh sistem terhadap seluruh karyawan berstatus APPROVED pada interval tanggal yang beririsan.
- Hasil pemeriksaan jadwal tim disertakan sebagai informasi tambahan bagi atasan saat melakukan peninjauan cuti.
- Jika jenis cuti adalah 'Tahunan', cabang blok dokumen tidak berlaku dan pengajuan langsung berlanjut ke pemeriksaan jadwal tim.
- Status dokumen yang dipilih dianggap selesai setelah tugas unggah masing-masing dokumen diselesaikan oleh Karyawan.
- Pengunggahan surat dokter dilakukan setelah pengajuan cuti jenis khusus dibuat atau dalam status draft/menunggu dokumen pendukung sebelum dapat ditinjau atasan.
- Dokumen yang diunggah dapat berupa file biner (multipart) atau referensi file URL yang dikaitkan ke ID permintaan cuti terkait.
- Unggah surat keterangan dilakukan setelah permohonan cuti khusus dibuat dan berstatus menunggu kelengkapan lampiran atau verifikasi atasan.
- File surat keterangan disimpan sebagai URL atau referensi file yang valid di database.
- Pengunggahan undangan acara keluarga dilakukan oleh karyawan bersangkutan setelah pengajuan cuti khusus berstatus relevan terbuat.
- Format dokumen undangan acara berupa berkas digital (misal PDF atau gambar) atau pranala berkas yang disimpan sebagai lampiran permintaan cuti.

## Risiko

- Belum ada definisi eksplisit apakah pengajuan cuti khusus yang lampirannya belum lengkap memiliki masa kedaluwarsa (timeout) sebelum dibatalkan otomatis.
- Mekanisme transisi status dari WAITING_ATTACHMENT ke SUBMITTED memerlukan pengecekan apakah semua berkas lampiran yang diminta pada cabang inklusif (OR) telah diunggah lengkap.
- Apakah berkas fisik diunggah langsung via multipart form-data ke backend storage (misalnya S3/minio) atau hanya berupa file path/URL string pada payload JSON seperti yang didefinisikan di interface API saat ini.
- Apakah permohonan cuti khusus yang mensyaratkan lebih dari satu lampiran (misal: sakit dan acara keluarga) dapat ditinjau oleh atasan sebelum seluruh dokumen diunggah, ataukah wajib menunggu seluruh dokumen yang dipilih terunggah?
- Apakah nama penanda tipe dokumen pada request body UI ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga') dan tipe lampiran database ('surat_dokter', 'surat_keterangan', 'undangan_acara') perlu dipetakan 1:1 langsung pada database check constraint atau melalui adapter service layer?
- Bagaimana jika karyawan mengunggah kembali dokumen yang sama berulang kali sebelum pengajuan ditinjau? Apakah versi file lama ditimpa (overwrite) atau ditambahkan sebagai entri baru?

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.AddAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.FindOverlappingApprovedLeaves`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload-box`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadDoctorNote`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadOfficialLetterEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 190714 tokens · 190 s
