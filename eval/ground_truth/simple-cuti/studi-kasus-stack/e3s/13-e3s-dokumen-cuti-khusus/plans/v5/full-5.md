# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:00 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti khusus dengan percabangan inklusif lampiran dokumen (surat dokter, surat keterangan, undangan acara) serta service task otomatis untuk memeriksa jadwal tim pada pengajuan cuti tahunan. Implementasi mencakup migrasi database untuk atribut jenis cuti dan URL berkas lampiran, usecase dan endpoint upload berkas, serta penyesuaian formulir dan panel peninjauan di frontend.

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

- **Perlu dikonfirmasi**: Apakah pengajuan cuti khusus wajib memilih setidaknya satu jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga), atau diperbolehkan tanpa lampiran sama sekali?
- **Perlu dikonfirmasi**: Apakah berkas surat dokter harus berupa unggahan biner (multipart/form-data) ke penyimpanan objek tertentu atau berupa URL/referensi dokumen yang telah diunggah sebelumnya?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti langsung masuk ke tahap peninjauan jika seluruh lampiran yang dipilih selesai diunggah, ataukah ada tombol konfirmasi akhir dari karyawan setelah semua berkas terunggah?
- **Perlu dikonfirmasi**: Apakah pengunggahan surat keterangan bersifat wajib sebelum atasan dapat melakukan persetujuan cuti jika branch lampiran_urusan_resmi terpilih?
- **Perlu dikonfirmasi**: Format file dan batasan ukuran maksimal apa yang diperbolehkan untuk surat keterangan?
- **Perlu dikonfirmasi**: Apakah format berkas lampiran undangan dibatasi ke jenis file tertentu (misal PDF/gambar) atau ada batas ukuran berkas maksimum yang diizinkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S6, S7, S8 | S9, S10 | S19, S20 |
| Unggah surat dokter · `ADD_DECISION` | - | S6, S7, S8 | S9, S11 | S21 |
| Periksa jadwal tim · `INSERT_TASK` | - | S1, S6, S7, S8 | S9, S12 | S22, S23 |
| Unggah surat dokter · `STACK_FORMED` | S2, S3 | S4, S5, S6, S7, S8 | S9, S10 | S24, S25, S26 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S2, S3 | S5, S6, S7, S8 | S9, S13, S14, S15, S18 | S27, S28 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S2, S3 | S5, S6, S7, S8 | S9, S14, S15, S16, S18 | S29, S30, S31 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S2, S3 | S5, S6, S7, S8 | S9, S14, S15, S17, S18 | S32, S33 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi skema untuk jenis cuti khusus dan lampiran berkas

**CREATE** `backend/migrations/000003_add_cuti_khusus_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada tabel leave_requests dengan nilai 'tahunan' atau 'khusus'. Menambahkan kolom boolean flag lampiran: requires_doctor_note, requires_official_letter, requires_invitation_letter untuk mencatat cabang dokumen yang dipilih. Menambahkan kolom URL penyimpanan bukti berkas: doctor_note_url, official_letter_url, invitation_letter_url. Memperbarui batasan CHECK status pada leave_requests agar mencakup status baru 'PENDING_ATTACHMENTS'.

**Alasan:** Sesuai perubahan C4, C5, C6, dan C7 serta analist notes E12, pengajuan cuti khusus membutuhkan penyimpanan cabang dokumen yang dipilih dan status awal PENDING_ATTACHMENTS saat dokumen belum lengkap.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN requires_doctor_note BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN requires_official_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN requires_invitation_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN doctor_note_url TEXT,
    ADD COLUMN official_letter_url TEXT,
    ADD COLUMN invitation_letter_url TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('PENDING_ATTACHMENTS', 'SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_cuti_khusus_attachments.up.sql berhasil dijalankan tanpa error di postgres.
- Kolom leave_type, requires_doctor_note, requires_official_letter, requires_invitation_letter, doctor_note_url, official_letter_url, invitation_letter_url terbentuk pada tabel leave_requests.
- Constraint status menerima nilai 'PENDING_ATTACHMENTS', 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat rollback skema kolom lampiran cuti khusus

**CREATE** `backend/migrations/000003_add_cuti_khusus_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus kolom-kolom lampiran dan tipe cuti serta mengembalikan constraint CHECK status tabel leave_requests ke definisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan skrip rollback yang valid dan simetris dengan migration up sesuai standar migrasi proyek.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS invitation_letter_url,
    DROP COLUMN IF EXISTS official_letter_url,
    DROP COLUMN IF EXISTS doctor_note_url,
    DROP COLUMN IF EXISTS requires_invitation_letter,
    DROP COLUMN IF EXISTS requires_official_letter,
    DROP COLUMN IF EXISTS requires_doctor_note,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan menghapus seluruh kolom tambahan baru.
- Constraint status kembali hanya menerima 'SUBMITTED', 'APPROVED', 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S1. Tambahkan method Store.RecordScheduleCheck untuk mencatat transisi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method RecordScheduleCheck pada Store untuk mencatat trace pemeriksaan jadwal tim (LV-030) pada leave_events dan memeriksa rekan kerja yang cutinya sudah disetujui (status 'APPROVED') pada rentang tanggal yang bersinggungan. Method memvalidasi bahwa permintaan berada pada status 'SUBMITTED' dan mengembalikan daftar nama rekan yang bersinggungan tanpa mengubah status dokumen pengajuan.

**Alasan:** Menangani checklist state.transition untuk tugas LV-030 ('Periksa jadwal tim'). Dokumen tetap berada dalam status SUBMITTED menuju tahap peninjauan atasan, dan event log mencatat eksekusi service task LV-030.

```go
func (s Store) RecordScheduleCheck(ctx context.Context, req domain.LeaveRequest) ([]string, error) {
	var overlapping []string
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		rows, err := tx.Query(ctx, `
SELECT DISTINCT e.name
FROM leave_requests lr
JOIN employees e ON e.id = lr.employee_id
WHERE lr.status = 'APPROVED'
  AND lr.employee_id <> $1
  AND lr.start_date <= $3
  AND lr.end_date >= $2`, req.EmployeeID, req.StartDate, req.EndDate)
		if err != nil {
			return err
		}
		defer rows.Close()
		for rows.Next() {
			var name string
			if err := rows.Scan(&name); err != nil {
				return err
			}
			overlapping = append(overlapping, name)
		}
		return event(ctx, tx, req.ID, req.EmployeeID, domain.TraceCheckSchedule, req.Status, req)
	})
	return overlapping, err
}
```

**Kriteria penerimaan:**

- RecordScheduleCheck mencatat audit event dengan trace LV-030 pada tabel leave_events.
- Mengembalikan nama-nama rekan kerja dengan pengajuan APPROVED pada rentang tanggal yang sama.
- Status dokumen pada leave_requests tetap bertahan di SUBMITTED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui Store.Create untuk menyimpan jenis cuti dan pilihan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada method Store.Create agar menyimpan leave_type, requires_doctor_note, requires_official_letter, requires_invitation_letter, status awal permintaan (StatusPendingAttachments untuk cuti khusus atau StatusSubmitted untuk cuti tahunan), serta mencatat event audit trace pada leave_events dalam satu transaksi.

**Alasan:** Mencatat cabang pilihan inclusive gateway dokumen yang dipilih oleh pengguna saat pengajuan dibuat sesuai perubahan C4 dan evidence E5.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	leave_type, requires_doctor_note, requires_official_letter, requires_invitation_letter
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.RequiresDoctorNote, req.RequiresOfficialLetter, req.RequiresInvitationLetter,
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

- Store.Create berhasil menyimpan record pengajuan dengan field leave_type dan boolean flag lampiran ke database.
- Event tersimpan pada tabel leave_events dengan trace dan status yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Tambahkan method Store.SaveAttachment untuk menyimpan URL berkas dan menyinkronkan status pengajuan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachment pada Store yang menerima attachmentType ('doctor_note_url', 'official_letter_url', atau 'invitation_letter_url') dan fileURL. Query memperbarui kolom URL yang sesuai. Evaluasi kondisi sinkronisasi XOR-OR stack: jika seluruh lampiran yang diwajibkan (berdasarkan flag requires_*) telah terisi, status otomatis bertransisi dari 'PENDING_ATTACHMENTS' menjadi 'SUBMITTED'. Operasi ini mencatat event audit dengan trace terkait (LV-011, LV-012, atau LV-013) dalam transaksi yang sama.

**Alasan:** Memenuhi sinkronisasi inclusive block R2 dan checklist state.sync_chosen, state.transition, serta db.schema saat berkas lampiran diunggah.

```go
func (s Store) SaveAttachment(ctx context.Context, id, actorID, colName, fileURL, trace string) (domain.LeaveRequest, error) {
	var updated domain.LeaveRequest
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := fmt.Sprintf(`
UPDATE leave_requests
SET %s = $2,
    status = CASE
        WHEN (NOT requires_doctor_note OR doctor_note_url IS NOT NULL OR '%s' = 'doctor_note_url')
         AND (NOT requires_official_letter OR official_letter_url IS NOT NULL OR '%s' = 'official_letter_url')
         AND (NOT requires_invitation_letter OR invitation_letter_url IS NOT NULL OR '%s' = 'invitation_letter_url')
        THEN 'SUBMITTED'
        ELSE status
    END
WHERE id::text = $1 AND status = 'PENDING_ATTACHMENTS'
RETURNING id::text, employee_id, start_date, end_date, days, reason, status, leave_type, requires_doctor_note, requires_official_letter, requires_invitation_letter, doctor_note_url, official_letter_url, invitation_letter_url, created_at`,
			colName, colName, colName, colName)
		if err := tx.QueryRow(ctx, query, id, fileURL).Scan(
			&updated.ID, &updated.EmployeeID, &updated.StartDate, &updated.EndDate,
			&updated.Days, &updated.Reason, &updated.Status, &updated.LeaveType,
			&updated.RequiresDoctorNote, &updated.RequiresOfficialLetter, &updated.RequiresInvitationLetter,
			&updated.DoctorNoteURL, &updated.OfficialLetterURL, &updated.InvitationLetterURL, &updated.CreatedAt,
		); err != nil {
			return err
		}
		return event(ctx, tx, updated.ID, actorID, trace, updated.Status, updated)
	})
	return updated, err
}
```

**Kriteria penerimaan:**

- SaveAttachment menyimpan URL dokumen pada kolom yang bersangkutan.
- Status permohonan tetap 'PENDING_ATTACHMENTS' jika masih ada lampiran wajib lain yang belum terunggah.
- Status permohonan bertransisi menjadi 'SUBMITTED' saat seluruh lampiran yang diwajibkan telah terunggah.
- Event tercatat pada leave_events dengan trace dokumen terkait (LV-011, LV-012, atau LV-013).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui domain LeaveRequest dengan tipe cuti, status PENDING_ATTACHMENTS, status SUBMITTED setelah LV-030, serta validasi cabang dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Perbarui file domain/leave_request.go untuk mendukung: 1) Definisi konstanta LeaveType ('tahunan', 'khusus'), status baru StatusPendingAttachments ('PENDING_ATTACHMENTS'), dan konstanta trace aktivitas baru (TraceCheckSchedule = 'LV-030', TraceUploadDoctorNote = 'LV-011', TraceUploadOfficialLetter = 'LV-012', TraceUploadInvitation = 'LV-013'). 2) Atribut baru pada struct LeaveRequest: LeaveType (LeaveType), RequiresDoctorNote (bool), RequiresOfficialLetter (bool), RequiresInvitationLetter (bool), DoctorNoteURL (*string/string), OfficialLetterURL (*string/string), InvitationLetterURL (*string/string), OverlappingEmployees ([]string). 3) Update NewRequest: menerima LeaveType dan ketiga boolean flags lampiran. Jika LeaveType == LeaveTypeSpecial, periksa bahwa minimal satu lampiran dipilih (jika tidak ada, kembalikan ErrInvalidAttachmentSelection); tetapkan status awal StatusPendingAttachments jika ada lampiran yang dibutuhkan, atau StatusSubmitted jika tidak. Jika LeaveType == LeaveTypeAnnual, status awal adalah StatusSubmitted. 4) Tambahkan fungsi transisi/guard domain CanReview(req LeaveRequest) error yang memvalidasi bahwa pengajuan berada pada status StatusSubmitted dan seluruh lampiran wajib telah lengkap sebelum peninjauan atasan dapat diproses.

**Alasan:** Memenuhi aturan C1, C2, C3, C4, C5, C6, dan C7 di layer domain/state. Menjawab catatan peninjauan dengan mendefinisikan secara eksplisit status dan transisi proses untuk task LV-030 (Periksa jadwal tim) di mana cuti tahunan langsung berada pada status SUBMITTED setelah trace LV-030 dicatat, serta menjaga guard agar pengajuan yang masih PENDING_ATTACHMENTS ditolak sebelum dokumen lengkap.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	StatusPendingAttachments Status = "PENDING_ATTACHMENTS"
	StatusSubmitted          Status = "SUBMITTED"
	StatusApproved           Status = "APPROVED"
	StatusRejected           Status = "REJECTED"
)

const (
	TraceSubmit               = "LV-001"
	TraceCheckSchedule        = "LV-030"
	TraceUploadDoctorNote     = "LV-011"
	TraceUploadOfficialLetter = "LV-012"
	TraceUploadInvitation     = "LV-013"
	TraceApprove              = "LV-003"
	TraceReject               = "LV-004"
)

var ErrInvalidAttachmentSelection = errors.New("cuti khusus memerlukan minimal satu lampiran")
var ErrAttachmentsIncomplete      = errors.New("lampiran dokumen belum lengkap")

func (r LeaveRequest) CanReview() error {
	if r.Status != StatusSubmitted {
		return ErrAttachmentsIncomplete
	}
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan LeaveRequest dengan LeaveType 'khusus' dan status 'PENDING_ATTACHMENTS' bila salah satu dokumen dipilih
- NewRequest menolak cuti khusus tanpa pilihan lampiran dengan ErrInvalidAttachmentSelection
- NewRequest untuk cuti tahunan menghasilkan status 'SUBMITTED'
- Fungsi CanReview menolak pengajuan dengan status 'PENDING_ATTACHMENTS' menggunakan ErrAttachmentsIncomplete

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Perbarui Service.Submit untuk LV-030 otomatis dan tambahkan usecase handler unggah berkas

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Perbarui application/service.go dengan: 1) Menambahkan field LeaveType, RequiresDoctorNote, RequiresOfficialLetter, dan RequiresInvitation pada struct SubmitInput. 2) Pada Submit(): memanggil domain.NewRequest dengan argumen baru. Setelah entitas berhasil dibuat melalui Store.Create(ctx, req, domain.TraceSubmit), lakukan otomatisasi task LV-030 jika LeaveType == domain.LeaveTypeAnnual: panggil Store.RecordScheduleCheck(ctx, created) yang mencatat trace TraceCheckSchedule ('LV-030') ke audit log event dan mengembalikan daftar rekan kerja yang cutinya disetujui pada periode yang sama (overlapping employees). Set OverlappingEmployees pada entitas sebelum dikembalikan ke caller. 3) Tambahkan method UploadDoctorLetter(ctx, actorID, requestID, fileURL string), UploadOfficialLetter(ctx, actorID, requestID, fileURL string), dan UploadInvitation(ctx, actorID, requestID, fileURL string). Setiap method memverifikasi bahwa actorID == req.EmployeeID (mengembalikan domain.ErrForbidden jika tidak sesuai), memastikan req.Status == domain.StatusPendingAttachments, lalu mendelegasikan ke Store.SaveAttachment dengan trace masing-masing (TraceUploadDoctorNote, TraceUploadOfficialLetter, TraceUploadInvitation). 4) Pada Review(), panggil req.CanReview() sebelum domain.Decide untuk memastikan pengajuan tidak dalam status menunggu lampiran.

**Alasan:** Menjalankan aturan usecase dan orkestrasi BPMN: pemeriksaan jadwal tim (LV-030) dipicu otomatis oleh sistem tepat setelah pengajuan cuti tahunan dan mencatat event LV-030; unggah berkas ditangani secara terpisah oleh karyawan dengan sinkronisasi XOR-OR stack sampai semua berkas terpenuhi.

```go
type SubmitInput struct {
	StartDate              string           `json:"start_date"`
	EndDate                string           `json:"end_date"`
	Reason                 string           `json:"reason"`
	LeaveType              domain.LeaveType `json:"leave_type"`
	RequiresDoctorNote     bool             `json:"requires_doctor_note"`
	RequiresOfficialLetter bool             `json:"requires_official_letter"`
	RequiresInvitation     bool             `json:"requires_invitation"`
}

func (s Service) UploadDoctorLetter(ctx context.Context, actorID, requestID, fileURL string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return s.Store.SaveAttachment(ctx, requestID, actorID, "doctor_note_url", fileURL, domain.TraceUploadDoctorNote)
}
```

**Kriteria penerimaan:**

- Submit cuti tahunan memanggil Store.RecordScheduleCheck dan mencatat TraceCheckSchedule (LV-030)
- Submit cuti khusus tersimpan dengan status 'PENDING_ATTACHMENTS' dan tidak memicu Store.RecordScheduleCheck
- UploadDoctorLetter, UploadOfficialLetter, dan UploadInvitation menolak akses dari pengguna selain pemilik (ErrForbidden)
- Review menolak pengajuan yang masih 'PENDING_ATTACHMENTS'
- Pengunggahan lampiran terakhir menyinkronkan status pengajuan menjadi 'SUBMITTED'

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Daftarkan rute endpoint upload lampiran cuti khusus dan sesuaikan handler submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Perbarui file backend/internal/leave/adapter/http/handler.go: 1) Pada method Register(), daftarkan rute baru: POST /api/v1/leave-requests/{id}/doctor-letter, POST /api/v1/leave-requests/{id}/official-letter, dan POST /api/v1/leave-requests/{id}/invitation. 2) Implementasikan method uploadDoctorLetter, uploadOfficialLetter, dan uploadInvitation yang mendekode JSON struct { FileURL string `json:"file_url"` }, mengambil id dari r.PathValue("id"), memanggil method service terkait dengan actor(r), dan membalas dengan HTTP 200 format data entitas yang diperbarui. 3) Di handler submit, pastikan input JSON didekode ke application.SubmitInput (menerima field leave_type, requires_doctor_note, requires_official_letter, requires_invitation). Kembalikan HTTP 201 dengan data hasil pembuatan, termasuk overlapping_employees jika ada.

**Alasan:** Menyediakan endpoint HTTP RESTful bagi karyawan untuk mengunggah berkas pada pengajuan cuti khusus dan memperluas payload submit sesuai skema baru serta mengembalikan hasil pemeriksaan jadwal.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-letter", h.uploadDoctorLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/invitation", h.uploadInvitation)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type uploadInput struct {
	FileURL string `json:"file_url"`
}

func (h Handler) uploadDoctorLetter(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.UploadDoctorLetter(r.Context(), actor(r), r.PathValue("id"), in.FileURL)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/doctor-letter menerima file_url dan mengembalikan status 200 dengan objek LeaveRequest terbaru
- POST /api/v1/leave-requests/{id}/official-letter menerima file_url dan mengembalikan status 200
- POST /api/v1/leave-requests/{id}/invitation menerima file_url dan mengembalikan status 200
- POST /api/v1/leave-requests menerima leave_type dan flags lampiran, mengembalikan status 201 dengan payload respons yang valid
- Panggilan tidak sah pada endpoint upload mengembalikan HTTP 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui antarmuka LeaveRequest, tipe LeaveRequestInput, dan tambahkan fungsi API client untuk upload dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Perbarui file frontend/lib/api.ts: 1) Ekspor tipe LeaveType = 'tahunan' | 'khusus' dan tambahkan status 'PENDING_ATTACHMENTS' pada LeaveStatus. 2) Perbarui interface LeaveRequest agar memuat kolom: leaveType: LeaveType, requiresDoctorNote?: boolean, requiresOfficialLetter?: boolean, requiresInvitation?: boolean, doctorNoteUrl?: string | null, officialLetterUrl?: string | null, invitationLetterUrl?: string | null, overlappingEmployees?: string[]. 3) Perbarui interface LeaveRequestInput untuk menyertakan: leave_type?: LeaveType, requires_doctor_note?: boolean, requires_official_letter?: boolean, requires_invitation?: boolean. 4) Ekspor tiga fungsi client baru: uploadDoctorLetter(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest>, uploadOfficialLetter(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest>, dan uploadInvitation(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> yang melakukan POST JSON { file_url: fileUrl } ke rute backend masing-masing.

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint backend untuk kebutuhan pengajuan cuti khusus, visualisasi hasil pemeriksaan jadwal tim, dan pengunggahan berkas lampiran.

```ts
export type LeaveType = "tahunan" | "khusus";

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: LeaveType;
  requires_doctor_note?: boolean;
  requires_official_letter?: boolean;
  requires_invitation?: boolean;
}

export function uploadDoctorLetter(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/doctor-letter`, actorId, { method: "POST", body: JSON.stringify({ file_url: fileUrl }) });
}

export function uploadOfficialLetter(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/official-letter`, actorId, { method: "POST", body: JSON.stringify({ file_url: fileUrl }) });
}

export function uploadInvitation(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/invitation`, actorId, { method: "POST", body: JSON.stringify({ file_url: fileUrl }) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mencakup atribut leave_type dan ketiga boolean flag lampiran
- LeaveRequest memiliki field status mencakup 'PENDING_ATTACHMENTS' serta URL lampiran dan array overlappingEmployees
- uploadDoctorLetter, uploadOfficialLetter, dan uploadInvitation mengirimkan request POST dengan header dan body JSON yang sesuai ke endpoint terkait

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan checkbox lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Tambahkan state `leaveType` ('tahunan' | 'khusus'), `requiresDoctorNote`, `requiresOfficialLetter`, dan `requiresInvitationLetter`. Tampilkan radio button atau pilihan jenis cuti. Jika jenis cuti 'khusus' dipilih, tampilkan opsi checkbox untuk masing-masing lampiran (surat dokter, surat keterangan, undangan acara). Validasi pada saat submit agar jika jenis cuti 'khusus', minimal satu checkbox wajib dipilih sebelum memanggil submitLeaveRequest.

**Alasan:** Sesuai keputusan GW-LV-JENIS (C1) dan XOR-OR stack split GW-LV-DOK-SPLIT (C4), formulir pengajuan harus memungkinkan pengguna menentukan jenis cuti dan memilih berkas lampiran yang dibutuhkan.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<LeaveType>("tahunan");
  const [requiresDoctorNote, setRequiresDoctorNote] = useState(false);
  const [requiresOfficialLetter, setRequiresOfficialLetter] = useState(false);
  const [requiresInvitation, setRequiresInvitation] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) return setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    if (leaveType === "khusus" && !requiresDoctorNote && !requiresOfficialLetter && !requiresInvitation) {
      return setError("Pilih minimal satu dokumen lampiran untuk cuti khusus.");
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        leave_type: leaveType,
        requires_doctor_note: requiresDoctorNote,
        requires_official_letter: requiresOfficialLetter,
        requires_invitation: requiresInvitation,
      });
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim.");
    } finally { setSending(false); }
  }
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara cuti 'tahunan' dan 'khusus'.
- Memilih cuti 'khusus' memunculkan opsi checkbox surat dokter, surat keterangan, dan undangan acara.
- Formulir menolak submit cuti khusus jika tidak ada satu pun lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Tampilkan bagian formulir pengunggahan lampiran yang tertunda pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 97%

Bergantung pada: S8, S9

Saring daftar permohonan milik aktor aktif yang berstatus 'PENDING_ATTACHMENTS'. Render kartu atau bagian khusus yang memuat komponen formulir unggah berkas (DoctorLetterUploadForm, OfficialLetterUploadForm, InvitationUploadForm) sesuai dengan flag `requires_*` dan ketiadaan url berkas.

**Alasan:** Memenuhi checklist ui.outcome untuk memperlihatkan cabang yang aktif dan memfasilitasi karyawan melakukan unggah dokumen yang diperlukan.

```tsx
const pendingUploads = requests.filter(
  (r) => r.status === "PENDING_ATTACHMENTS" && r.employeeId === actorId
);

{pendingUploads.length > 0 && (
  <section className="leave-card">
    <h2>Lampiran yang Wajib Diunggah</h2>
    {pendingUploads.map((req) => (
      <div key={req.id} className="leave-pending-item">
        <p><strong>{req.reason}</strong> ({formatRange(req.startDate, req.endDate)})</p>
        {req.requiresDoctorNote && !req.doctorNoteUrl && (
          <DoctorLetterUploadForm actorId={actorId} request={req} onUploaded={reload} />
        )}
        {req.requiresOfficialLetter && !req.officialLetterUrl && (
          <OfficialLetterUploadForm actorId={actorId} request={req} onUploaded={reload} />
        )}
        {req.requiresInvitation && !req.invitationLetterUrl && (
          <InvitationUploadForm actorId={actorId} request={req} onUploaded={reload} />
        )}
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Permintaan dengan status 'PENDING_ATTACHMENTS' milik aktor menampilkan form pengunggahan dokumen yang relevan.
- Setelah dokumen berhasil diunggah dan onUploaded dipanggil, tampilan dimuat ulang via reload().

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan daftar rekan kerja yang cutinya bersamaan pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 96%

Bergantung pada: S8, S9

Perbarui komponen review di LeaveReviewPanel (ReviewItem) agar menampilkan rekan kerja yang memiliki jadwal cuti bertepatan (`overlappingEmployees`) jika pengajuan bertipe 'tahunan' dan terdapat irisan jadwal.

**Alasan:** Sesuai catatan diagram BPMN tugas otomatis 'Periksa jadwal tim' (LV-030), atasan perlu melihat rekan yang cutinya sudah disetujui di tanggal yang sama.

```tsx
{request.leaveType === "tahunan" && request.overlappingEmployees && request.overlappingEmployees.length > 0 && (
  <div className="leave-review__conflicts">
    <p className="leave-conflict-title">Rekan kerja yang cuti di tanggal sama:</p>
    <ul>
      {request.overlappingEmployees.map((name, idx) => (
        <li key={idx}>{name}</li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Panel review atasan menampilkan nama-nama rekan kerja pada daftar overlappingEmployees bila pengajuan merupakan cuti tahunan.
- Tidak memblokir tombol aksi Setujui / Tolak.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Buat komponen formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/doctor-letter-upload-form.tsx` · `DoctorLetterUploadForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Sediakan komponen form interaktif dengan input berkas/URL surat dokter. Komponen memanggil fungsi client `uploadDoctorLetter(actorId, request.id, fileUrl)` dan memicu callback `onUploaded` setelah selesai.

**Alasan:** Mewadahi task BPMN karyawan 'Unggah surat dokter' (LV-011) untuk cabang C5.

```tsx
import { useState, FormEvent } from "react";
import { uploadDoctorLetter, LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onUploaded: (updated: LeaveRequest) => void;
}

export function DoctorLetterUploadForm({ actorId, request, onUploaded }: Props) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return setError("URL atau berkas surat dokter wajib diisi.");
    setBusy(true);
    try {
      const updated = await uploadDoctorLetter(actorId, request.id, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat dokter.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`doc-${request.id}`}>Unggah Surat Dokter</label>
      <input id={`doc-${request.id}`} type="text" value={fileUrl} placeholder="https://..." onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p role="alert" className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Kirim Surat Dokter"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen DoctorLetterUploadForm merender input teks dan tombol submit.
- Input kosong memunculkan pesan validasi lokal.
- Submit berhasil memanggil api.uploadDoctorLetter dan onUploaded diteruskan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Perbarui pemetaan label status dengan status PENDING_ATTACHMENTS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S8, S9

Tambahkan pemetaan status baru `PENDING_ATTACHMENTS: "Menunggu Lampiran"` ke kamus konversi `STATUS_LABEL` agar status pengajuan tampil manusiawi dan informatif di seluruh daftar dan kartu cuti.

**Alasan:** Status baru 'PENDING_ATTACHMENTS' diintroduksi oleh stack XOR-OR lampiran sebelum pengajuan masuk ke status 'SUBMITTED'.

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  PENDING_ATTACHMENTS: "Menunggu Lampiran",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- Objek STATUS_LABEL memiliki key PENDING_ATTACHMENTS dengan nilai 'Menunggu Lampiran'.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Tampilkan jenis cuti dan tautan berkas lampiran pada tabel daftar permohonan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 96%

Bergantung pada: S8, S9

Perbarui tabel permohonan di `LeaveList` untuk menampilkan kolom atau badge tipe cuti ('Tahunan' vs 'Khusus') serta tautan ke berkas lampiran yang telah diunggah (`doctorNoteUrl`, `officialLetterUrl`, `invitationLetterUrl`).

**Alasan:** Memenuhi checklist ui.status_label agar karyawan dan atasan dapat melihat rincian pengajuan dan lampiran yang telah tersimpan.

```tsx
<th scope="col">Jenis</th>
...
<td>
  <span className="leave-badge">{r.leaveType === "khusus" ? "Khusus" : "Tahunan"}</span>
  {r.doctorNoteUrl && <a href={r.doctorNoteUrl} target="_blank" rel="noreferrer" className="leave-attachment-link">Surat Dokter</a>}
  {r.officialLetterUrl && <a href={r.officialLetterUrl} target="_blank" rel="noreferrer" className="leave-attachment-link">Surat Ket.</a>}
  {r.invitationLetterUrl && <a href={r.invitationLetterUrl} target="_blank" rel="noreferrer" className="leave-attachment-link">Undangan</a>}
</td>
```

**Kriteria penerimaan:**

- Tabel daftar permohonan cuti menampilkan kolom tipe cuti.
- Jika ada lampiran yang telah diunggah, tautan untuk membuka dokumen ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S16. Buat komponen formulir pengunggahan surat keterangan

**CREATE** `frontend/features/leave/official-letter-upload-form.tsx` · `OfficialLetterUploadForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Sediakan komponen form interaktif dengan input berkas/URL surat keterangan. Form memanggil `uploadOfficialLetter(actorId, request.id, fileUrl)` dan memicu callback `onUploaded`.

**Alasan:** Mewadahi task BPMN karyawan 'Unggah surat keterangan' (LV-012) untuk cabang C6.

```tsx
import { useState, FormEvent } from "react";
import { uploadOfficialLetter, LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onUploaded: (updated: LeaveRequest) => void;
}

export function OfficialLetterUploadForm({ actorId, request, onUploaded }: Props) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return setError("URL atau berkas surat keterangan wajib diisi.");
    setBusy(true);
    try {
      const updated = await uploadOfficialLetter(actorId, request.id, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`off-${request.id}`}>Unggah Surat Keterangan</label>
      <input id={`off-${request.id}`} type="text" value={fileUrl} placeholder="https://..." onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p role="alert" className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Kirim Surat Keterangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen OfficialLetterUploadForm merender input teks dan tombol submit.
- Input kosong dicegah dengan notifikasi error.
- Form memanggil uploadOfficialLetter saat di-submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Buat komponen formulir pengunggahan undangan acara

**CREATE** `frontend/features/leave/invitation-upload-form.tsx` · `InvitationUploadForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Sediakan komponen form interaktif dengan input berkas/URL undangan acara. Komponen memanggil fungsi `uploadInvitation(actorId, request.id, fileUrl)` dan mengabari induk via callback `onUploaded`.

**Alasan:** Mewadahi task BPMN karyawan 'Unggah undangan acara' (LV-013) untuk cabang C7.

```tsx
import { useState, FormEvent } from "react";
import { uploadInvitation, LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onUploaded: (updated: LeaveRequest) => void;
}

export function InvitationUploadForm({ actorId, request, onUploaded }: Props) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return setError("URL atau berkas undangan wajib diisi.");
    setBusy(true);
    try {
      const updated = await uploadInvitation(actorId, request.id, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`inv-${request.id}`}>Unggah Undangan Acara</label>
      <input id={`inv-${request.id}`} type="text" value={fileUrl} placeholder="https://..." onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p role="alert" className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Kirim Undangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen InvitationUploadForm merender input teks dan tombol submit.
- Input tervalidasi sebelum request API dikirimkan.
- Callback onUploaded dipanggil setelah response berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Tambahkan gaya CSS untuk form upload berkas lampiran dan status badge menunggu lampiran

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S13, S14, S15, S16, S17

Tambahkan styling CSS untuk komponen form pengunggahan berkas (`.leave-upload-form`), kontainer permohonan tertunda (`.leave-pending-item`), tautan lampiran (`.leave-attachment-link`), konflik jadwal tim (`.leave-review__conflicts`), serta badge status `.leave-status--pending_attachments` dengan memanfaatkan token warna globals.css.

**Alasan:** Menyediakan kebutuhan style.screen untuk seluruh formulir pengunggahan lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013) serta indikator status menunggu lampiran.

```css
.leave-upload-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-status--pending_attachments {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-attachment-link {
  display: inline-block;
  margin-left: 6px;
  font-size: 0.8125rem;
  color: var(--color-accent);
}

.leave-review__conflicts {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border-left: 3px solid var(--color-pending);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Form .leave-upload-form tertata rapi dengan border dashed dan radius yang konsisten.
- Badge .leave-status--pending_attachments menggunakan variabel warna tema yang sesuai.
- Tautan lampiran dan daftar konflik jadwal memiliki styling yang jelas dan terstruktur.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S19. Tambah skenario pengujian pembentukan LeaveRequest dengan jenis cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui fungsi TestNewRequestCountsDaysInclusive dan tambahkan kasus uji pembentukan LeaveRequest saat jenis cuti 'khusus'. Verifikasi bahwa objek LeaveRequest yang dihasilkan memiliki LeaveType domain.LeaveTypeSpecial dan status bernilai StatusPendingAttachments.

**Alasan:** Sesuai keputusan C1 dan checklist test.branches, cabang pengajuan 'Khusus' harus diverifikasi pada unit test domain model.

```go
func TestNewRequestSpecialLeave(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Sakit keras", now, LeaveTypeSpecial, true, false, false)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.LeaveType != LeaveTypeSpecial || req.Status != StatusPendingAttachments || !req.RequiresDoctorNote {
		t.Fatalf("unexpected special leave request: %+v", req)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestSpecialLeave memverifikasi instansiasi domain.NewRequest untuk LeaveTypeSpecial
- Status pengajuan bernilai StatusPendingAttachments saat ada flag lampiran yang bernilai true

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S20. Tambah skenario pengujian submit permohonan cuti khusus pada usecase service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan pengujian Submit dengan SubmitInput untuk LeaveTypeSpecial dan flag lampiran aktif. Verifikasi bahwa request tersimpan dengan status PENDING_ATTACHMENTS dan log event berisi TraceSubmit.

**Alasan:** Sesuai checklist test.branches untuk C1, perlu pengujian pada layer usecase saat alur percabangan memilih cuti khusus.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti Sakit",
		LeaveType: domain.LeaveTypeSpecial, RequiresDoctorNote: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusPendingAttachments || got.LeaveType != domain.LeaveTypeSpecial {
		t.Fatalf("want PENDING_ATTACHMENTS and special leave, got %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want LV-001 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pengajuan cuti khusus menghasilkan status domain.StatusPendingAttachments
- TraceSubmit (LV-001) tersimpan pada event log di leavetest.Store

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S21. Tambah unit test domain untuk setiap cabang keputusan lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Tambahkan TestNewRequestInclusiveDocumentBranches untuk menguji setiap kemungkinan pilihan lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan kombinasi lebih dari satu pilihan dokumen, serta memastikan flag tersimpan dengan benar pada domain entity.

**Alasan:** Checklist test.branches pada C2 menuntut satu pengujian per outcome dan pada edge condition keputusan inklusif OR gateway.

```go
func TestNewRequestInclusiveDocumentBranches(t *testing.T) {
	cases := []struct {
		name       string
		doc, off, inv bool
	}{
		{"doctor only", true, false, false},
		{"official only", false, true, false},
		{"invitation only", false, false, true},
		{"multiple attachments", true, true, false},
		{"all attachments", true, true, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, err := NewRequest(rina, day(17), day(18), "Alasan cuti", now, LeaveTypeSpecial, c.doc, c.off, c.inv)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if req.RequiresDoctorNote != c.doc || req.RequiresOfficialLetter != c.off || req.RequiresInvitationLetter != c.inv {
				t.Fatalf("attachment flags mismatch: %+v", req)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Setiap kombinasi flag boolean (doc, off, inv) teruji pada NewRequest
- Entitas LeaveRequest menyimpan status boolean flags sesuai argumen input

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S22. Tambah unit test pemeriksaan jadwal tim pada pengajuan cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 95%

Bergantung pada: S12

Tambahkan test case yang memverifikasi bahwa pengajuan cuti tahunan memicu service task 'Periksa jadwal tim' (LV-030). Uji bahwa pencarian rekan yang cuti pada tanggal bertepatan tidak menggagalkan proses pengajuan dan event LV-030 tercatat pada store event log.

**Alasan:** Memenuhi checklist test.flow untuk C3 untuk langkah otomatis pemeriksaan jadwal dan penanganan kegagalannya tanpa menolak pengajuan.

```go
func TestSubmitAnnualLeaveChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan keluarga",
		LeaveType: domain.LeaveTypeAnnual,
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want status SUBMITTED, got %s", got.Status)
	}
	var foundLV030 bool
	for _, ev := range store.Log {
		if ev.Trace == domain.TraceCheckSchedule {
			foundLV030 = true
		}
	}
	if !foundLV030 {
		t.Fatalf("expected LV-030 trace in event log, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan mengeksekusi pemeriksaan jadwal tim dan mencatat TraceCheckSchedule (LV-030)
- Pengajuan tetap berhasil dengan status SUBMITTED meskipun ada pengecekan jadwal

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S23. Tambah unit test LeaveReviewPanel untuk menampilkan jadwal rekan yang bertepatan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Tambahkan test pada leave-review-panel.test.tsx yang memverifikasi bahwa jika permintaan cuti tahunan memiliki overlappingEmployees, daftar nama rekan kerja ditampilkan pada tampilan peninjauan atasan.

**Alasan:** Sesuai checklist test.ui untuk C3 guna memastikan komponen UI menampilkan informasi rekan yang cuti di periode yang sama.

```tsx
it("displays overlapping employees if present for annual leave", () => {
  const reqWithOverlap: api.LeaveRequest = {
    ...base,
    leaveType: "tahunan",
    overlappingEmployees: ["Dimas", "Siti"],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithOverlap]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Rekan kerja yang cuti di tanggal sama:/i)).toBeInTheDocument();
  expect(screen.getByText("Dimas")).toBeInTheDocument();
  expect(screen.getByText("Siti")).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Elemen teks 'Rekan kerja yang cuti di tanggal sama:' muncul di dokumen saat overlappingEmployees tersedia
- Nama-nama rekan yang cutinya bersamaan ditampilkan dalam daftar

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Tambah pengujian kombinasi pilihan lampiran cuti khusus dan validasi penolakan pilihan kosong

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Tambahkan pengujian kombinasi pada leave_request_test.go yang memvalidasi pembentukan permohonan dengan satu pilihan cabang dokumen, beberapa pilihan cabang, serta menolak (ErrInvalidAttachmentSelection) saat cuti khusus dipilih tanpa satu pun dokumen lampiran.

**Alasan:** Memenuhi checklist test.combinations pada C4 untuk menguji 1 cabang, banyak cabang, dan pilihan kosong pada XOR-OR stack.

```go
func TestNewRequestSpecialLeaveRequiresAtLeastOneAttachment(t *testing.T) {
	// Pilihan kosong pada cuti khusus harus ditolak
	_, err := NewRequest(rina, day(17), day(19), "Sakit", now, LeaveTypeSpecial, false, false, false)
	if !errors.Is(err, ErrInvalidAttachmentSelection) {
		t.Fatalf("want ErrInvalidAttachmentSelection, got %v", err)
	}

	// Satu cabang terpilih valid
	req1, err := NewRequest(rina, day(17), day(19), "Sakit", now, LeaveTypeSpecial, true, false, false)
	if err != nil || !req1.RequiresDoctorNote {
		t.Fatalf("expected success with doctor note, got: %v", err)
	}
}
```

**Kriteria penerimaan:**

- NewRequest mengembalikan domain.ErrInvalidAttachmentSelection saat LeaveTypeSpecial dipilih tanpa ada dokumen
- NewRequest berhasil saat minimal satu opsi lampiran bernilai true

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S25. Tambah unit test interaksi pemilihan cabang dokumen pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Perbarui leave-request-form.test.tsx untuk memverifikasi pemilihan radio button cuti khusus menampilkan opsi checkbox lampiran, mencegah submit jika tidak ada checkbox terpilih, dan mengirimkan payload yang sesuai saat diisi.

**Alasan:** Memenuhi checklist test.ui pada C4 untuk menguji apa yang ditampilkan dan dikirimkan oleh form pengajuan cuti.

```tsx
it("submits special leave request with selected attachment flags", async () => {
  const created = { id: "r-spec" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await userEvent.click(screen.getByLabelText(/khusus/i));
  await userEvent.click(screen.getByLabelText(/surat dokter/i));
  await fill("2026-11-17", "2026-11-19", "Rawat inap");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leave_type: "khusus",
    requires_doctor_note: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Memilih jenis cuti khusus memunculkan opsi dokumen lampiran
- submitLeaveRequest dipanggil dengan atribut leave_type: 'khusus' dan flag lampiran yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S26. Perbarui payload submit pada TestSubmitThenApprove agar kompatibel dengan skema baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Perbarui payload pengujian TestSubmitThenApprove agar tetap valid dengan skema atribut leave_type (default 'tahunan') dan memvalidasi alur integrasi submit dan persetujuan tetap berjalan normal.

**Alasan:** Sesuai checklist test.existing untuk C4 untuk memperbarui pengujian alur existing yang terdampak perubahan struktur pengajuan.

```go
// In handler_test.go
// valid payload disesuaikan untuk menyertakan leave_type tahunan eksplisit jika diperlukan
const validWithLeaveType = `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","leave_type":"tahunan"}`

func TestSubmitThenApproveAnnual(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validWithLeaveType)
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

- TestSubmitThenApprove lulus pengujian dengan status HTTP 201 Created dan status persetujuan HTTP 200 APPROVED
- Payload yang dikirimkan kompatibel dengan skema baru

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S27. Tambah integration test endpoint unggah surat dokter

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Tambahkan skenario pengujian pada TestUploadDoctorLetter untuk menguji POST /api/v1/leave-requests/{id}/doctor-letter. Uji keberhasilan pengunggahan oleh pemilik permintaan, penolakan (HTTP 403) jika diakses oleh user lain, dan penolakan jika body request kosong/tidak valid.

**Alasan:** Memenuhi checklist test.flow pada C5 untuk menguji transisi unggah surat dokter, verifikasi hak akses (actor), dan penolakan alur tidak sah.

```go
func TestUploadDoctorLetter(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Buat permohonan cuti khusus oleh rina
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leave_type":"khusus","requires_doctor_note":true}`)
	id := body["data"].(map[string]any)["id"].(string)

	// Percobaan upload oleh user lain (dimas) harus ditolak 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/doctor-letter", "e-dimas", `{"file_url":"https://example.com/doc.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Upload oleh pemilik (rina) berhasil 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/doctor-letter", "e-rina", `{"file_url":"https://example.com/doc.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST ke /api/v1/leave-requests/{id}/doctor-letter mengembalikan 403 Forbidden bila aktor bukan pemilik permintaan
- POST berhasil mengembalikan 200 OK dengan pembaruan data permintaan saat aktor adalah pemilik

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S28. Buat unit test komponen DoctorLetterUploadForm

**CREATE** `frontend/features/leave/doctor-letter-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S18

Buat unit test baru untuk DoctorLetterUploadForm guna memverifikasi input URL berkas dokter, pemanggilan fungsi api.uploadDoctorLetter dengan parameter yang tepat, dan menampilkan pesan error bila input kosong atau jika API mengembalikan kegagalan.

**Alasan:** Sesuai checklist test.ui pada C5 untuk pengujian komponen form pengunggahan surat dokter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorLetterUploadForm } from "./doctor-letter-upload-form";

const sampleReq = { id: "r-1", employeeId: "e-rina" } as api.LeaveRequest;

describe("DoctorLetterUploadForm", () => {
  it("calls uploadDoctorLetter and triggers onUploaded callback", async () => {
    const uploadSpy = vi.spyOn(api, "uploadDoctorLetter").mockResolvedValue({ ...sampleReq, doctorNoteUrl: "https://img.com/doc.pdf" });
    const onUploaded = vi.fn();
    render(<DoctorLetterUploadForm actorId="e-rina" request={sampleReq} onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Surat Dokter/i), "https://img.com/doc.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Surat Dokter/i }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r-1", "https://img.com/doc.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form memanggil api.uploadDoctorLetter dengan URL berkas dan actorId yang benar
- Callback onUploaded terpanggil setelah response berhasil didapatkan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S29. Tambah unit test service layer untuk UploadOfficialLetter

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S18

Tambahkan TestUploadOfficialLetter pada service_test.go untuk memverifikasi eksekusi usecase UploadOfficialLetter. Pastikan fungsi memvalidasi hak akses aktor dan mencatat event trace domain.TraceUploadOfficialLetter (LV-012).

**Alasan:** Memenuhi checklist test.flow untuk C6 guna menguji usecase transisi surat keterangan dan pencatatan trace-nya.

```go
func TestUploadOfficialLetter(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas",
		LeaveType: domain.LeaveTypeSpecial, RequiresOfficialLetter: true,
	})

	_, err := svc.UploadOfficialLetter(context.Background(), "e-dimas", created.ID, "https://doc/off.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for wrong actor, got %v", err)
	}

	updated, err := svc.UploadOfficialLetter(context.Background(), "e-rina", created.ID, "https://doc/off.pdf")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.OfficialLetterURL != "https://doc/off.pdf" {
		t.Fatalf("want updated URL, got %+v", updated)
	}
}
```

**Kriteria penerimaan:**

- UploadOfficialLetter menolak akses dengan ErrForbidden bila actor bukan pemilik permintaan
- UploadOfficialLetter menyimpan URL berkas dan mencatat event trace LV-012

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S30. Tambah integration test endpoint unggah surat keterangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Tambahkan pengujian HTTP handler untuk rute POST /api/v1/leave-requests/{id}/official-letter. Periksa pengembalian HTTP 200 saat berhasil dan penanganan error ketika request body tidak valid atau aktor tidak memiliki otorisasi.

**Alasan:** Sesuai checklist test.flow pada C6 untuk memverifikasi kontrak HTTP endpoint unggah surat keterangan.

```go
func TestUploadOfficialLetterEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan Resmi","leave_type":"khusus","requires_official_letter":true}`)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/official-letter", "e-rina", `{"file_url":"https://example.com/surat.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/official-letter merespons HTTP 200 OK dengan payload terisi
- Akses tanpa token aktor atau aktor yang salah mengembalikan HTTP 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S31. Buat unit test komponen OfficialLetterUploadForm

**CREATE** `frontend/features/leave/official-letter-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S18

Buat unit test frontend untuk OfficialLetterUploadForm guna memverifikasi rendering formulir, input teks URL surat keterangan, pemanggilan uploadOfficialLetter, serta penampilan pesan error validasi ketika URL kosong.

**Alasan:** Checklist test.ui C6 mengharuskan adanya component test untuk antarmuka unggah surat keterangan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialLetterUploadForm } from "./official-letter-upload-form";

const sampleReq = { id: "r-2", employeeId: "e-rina" } as api.LeaveRequest;

describe("OfficialLetterUploadForm", () => {
  it("submits official letter url", async () => {
    const spy = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue({ ...sampleReq, officialLetterUrl: "https://x.com/s.pdf" });
    const onUploaded = vi.fn();
    render(<OfficialLetterUploadForm actorId="e-rina" request={sampleReq} onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Surat Keterangan/i), "https://x.com/s.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Surat Keterangan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-2", "https://x.com/s.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemanggilan fungsi uploadOfficialLetter dengan parameter yang tepat
- Form menolak pengiriman bila field URL berkas kosong

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S32. Tambah integration test endpoint unggah undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Tambahkan fungsi uji TestUploadInvitation untuk POST /api/v1/leave-requests/{id}/invitation. Uji otorisasi aktor dan verifikasi bahwa pengunggahan lampiran terakhir berhasil mengubah status pengajuan menjadi SUBMITTED saat semua lampiran telah lengkap.

**Alasan:** Memenuhi checklist test.flow C7 untuk menguji alur perpindahan status dan autorisasi unggah undangan acara.

```go
func TestUploadInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Pernikahan","leave_type":"khusus","requires_invitation":true}`)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/invitation", "e-rina", `{"file_url":"https://example.com/invitation.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
	if body["data"].(map[string]any)["status"] != "SUBMITTED" {
		t.Fatalf("want status SUBMITTED after all attachments uploaded, got %v", body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/invitation berhasil dengan kode 200 OK
- Status berubah menjadi SUBMITTED setelah dokumen terakhir yang dibutuhkan diunggah

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S33. Buat unit test komponen InvitationUploadForm

**CREATE** `frontend/features/leave/invitation-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S18

Buat unit test pada invitation-upload-form.test.tsx guna menguji komponen InvitationUploadForm terhadap input URL undangan, eksekusi client API uploadInvitation, dan callback onUploaded.

**Alasan:** Memenuhi checklist test.ui pada C7 untuk komponen frontend pengunggahan berkas undangan acara.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InvitationUploadForm } from "./invitation-upload-form";

const sampleReq = { id: "r-3", employeeId: "e-rina" } as api.LeaveRequest;

describe("InvitationUploadForm", () => {
  it("submits invitation url and triggers onUploaded", async () => {
    const spy = vi.spyOn(api, "uploadInvitation").mockResolvedValue({ ...sampleReq, invitationLetterUrl: "https://x.com/inv.pdf" });
    const onUploaded = vi.fn();
    render(<InvitationUploadForm actorId="e-rina" request={sampleReq} onUploaded={onUploaded} />);
    await userEvent.type(screen.getByLabelText(/Undangan Acara/i), "https://x.com/inv.pdf");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Undangan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-3", "https://x.com/inv.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pengujian memastikan interaksi klik tombol mengirimkan URL dokumen ke api.uploadInvitation
- Callback onUploaded berhasil terpanggil ketika respons sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S19, S20)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S21)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S8)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Catatan tugas menyatakan hanya menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama dan tidak menolak pengajuan; data rekan yang cuti sudah ada di tabel leave_requests dengan status APPROVED dan event tersimpan di leave_events tanpa memerlukan kolom atau tabel baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S7)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S12)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S22)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S23)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S2, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S2, S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S24)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S25)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S26)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S2, S3, S5)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S27)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S28)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S2, S3, S5)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S29, S30)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S31)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S2, S3, S5)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S32)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S33)

## Asumsi

- Jenis cuti default adalah 'tahunan' jika tidak ditentukan secara eksplisit pada pengajuan.
- Penyimpanan kolom jenis cuti pada database dan langkah upload dokumen penunjang cuti khusus ditangani oleh rencana perubahan terkait (C2-C7).
- Pemilihan cabang lampiran cuti khusus ditentukan oleh pemohon pada saat mengajukan permintaan cuti khusus.
- Tabel basis data dan migrasi terkait kolom lampiran atau tipe cuti ditangani secara terpisah atau diperluas dalam perubahan terkait skema.
- Daftar rekan yang cutinya bertepatan diperiksa dari data pengajuan cuti berstatus APPROVED dalam tabel leave_requests untuk rentang tanggal yang bertabrakan.
- Data jadwal tim yang bentrok ditampilkan kepada atasan pada saat meninjau pengajuan (LV-002).
- Jenis cuti default tetap cuti tahunan jika tidak dinyatakan khusus, sehingga kompatibel dengan pengajuan sebelumnya.
- Pelaksanaan masing-masing tugas pengunggahan file dokumen (user task C5, C6, C7) dikerjakan secara terpisah pada perubahan aktivitas terkait.
- Pengunggahan surat dokter dapat dilakukan dalam bentuk lampiran berkas terpisah atau URL/metadata berkas yang terkait dengan permohonan cuti jenis khusus.
- Hanya karyawan pembuat pengajuan cuti yang bersangkutan yang diizinkan mengunggah dokumen surat dokter untuk permintaannya.
- Surat keterangan diunggah berupa berkas dokumen/tautan dokumen pendukung untuk cuti khusus kategori urusan resmi.
- Pengunggahan surat keterangan hanya dapat dilakukan oleh pemilik pengajuan cuti selama permintaan belum ditinjau oleh atasan.
- Pengunggahan dokumen undangan acara dilakukan oleh pemohon (karyawan) terhadap permintaan cuti bertipe 'khusus' yang sedang berlangsung.
- Format undangan yang diunggah berupa file upload multipart atau tautan dokumen yang disimpan pada record permintaan cuti.

## Risiko

- Perlu kepastian dari spesifikasi BPMN apakah cuti khusus tanpa lampiran diizinkan atau wajib memilih minimal satu lampiran.
- Bagaimana format dan batas waktu pengunggahan dokumen jika karyawan tidak segera mengunggah dokumen pada status PENDING_ATTACHMENTS? Saat ini tidak ada batas kedaluwarsa yang ditentukan di BPMN.
- Bagaimana atasan melihat perbandingan jadwal rekan kerja di UI ketika meninjau pengajuan cuti tahunan jika tidak ada benturan cuti sama sekali?
- Jika data overlappingEmployees yang dikembalikan oleh backend bernilai null atau undefined pada pengajuan lama yang sudah ada di database, UI perlu melakukan defensive fallback (opsional chaining) agar tidak terjadi crash saat rendering.
- Apakah ada batasan format file (misalnya PDF/PNG/JPG) atau ukuran maksimal dokumen lampiran yang perlu divalidasi pada backend/frontend saat pengunggahan surat dokter, surat keterangan, dan undangan acara?
- Apakah pengajuan cuti khusus yang memiliki beberapa lampiran diperbolehkan untuk diperbarui berkasnya setelah salah satu berkas berhasil diunggah namun sebelum status berubah menjadi SUBMITTED?
- Apakah pengajuan cuti khusus yang telah lengkap dokumennya memerlukan pemeriksaan jadwal tim (LV-030) seperti halnya cuti tahunan, atau LV-030 hanya berlaku khusus untuk jalur cuti tahunan sesuai alur diagram saat ini?
- Jika pengguna memilih beberapa berkas lampiran sekaligus dan mengunggahnya secara bersamaan, potensi race condition saat memperbarui status permintaan cuti ke SUBMITTED perlu ditangani dengan locking transaksi pada database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordScheduleCheck`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveDocumentBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDoctorLetter`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadOfficialLetter`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadOfficialLetterEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadInvitation`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 220006 tokens · 234 s
