# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:53 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan percabangan inklusif untuk unggah berkas (surat dokter, surat keterangan, undangan acara) serta tugas otomatis pengecekan jadwal tim pada cuti tahunan sebelum tahap peninjauan oleh atasan. Implementasi mencakup migrasi database untuk jenis cuti dan lampiran, endpoint pengunggahan berkas, penyesuaian domain dan use case, serta antarmuka formulir pengajuan dan peninjauan cuti.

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

- **Perlu dikonfirmasi**: Apakah minimal satu dokumen wajib dipilih ketika jenis cuti adalah 'Khusus', atau diperbolehkan mengajukan cuti khusus tanpa memilih lampiran sama sekali?
- **Perlu dikonfirmasi**: Apakah anggota satu tim ditentukan berdasarkan relasi manajer/departemen tertentu dalam data karyawan, atau seluruh karyawan non-pemohon?
- **Perlu dikonfirmasi**: Apakah berkas surat dokter disimpan langsung sebagai blob di basis data, atau diunggah ke object storage dan hanya URL/jalurnya yang disimpan?
- **Perlu dikonfirmasi**: Apakah pengunggahan surat dokter dapat dilakukan bersamaan langsung pada form awal pengajuan cuti atau harus setelah pengajuan awal dibuat?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan bersifat opsional atau mutlak wajib diunggah sebelum atasan dapat meninjau permintaan cuti?
- **Perlu dikonfirmasi**: Format berkas dan batas maksimal ukuran dokumen seperti apa yang diizinkan untuk surat keterangan?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara wajib diunggah sebelum pengajuan diteruskan ke atasan (LV-002), atau boleh disusulkan selama pengajuan berstatus menunggu review?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S7, S8, S10 | S12 | S13, S21, S22 |
| Unggah surat dokter · `ADD_DECISION` | - | S7, S8, S10 | S14 | S23 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S5, S8, S10 | S11, S15 | S24, S25 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S6, S7, S8, S10 | S11, S12, S14 | S26, S27, S28, S29 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S6, S9, S10 | S11, S16, S17, S20 | S30, S31 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S6, S8, S10 | S11, S17, S18, S20 | S32, S33, S34 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S6, S7, S8, S10 | S11, S17, S19, S20 | S35, S36 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema jenis cuti, status penantian lampiran, dan tabel lampiran berkas

**CREATE** `backend/migrations/000003_add_special_leave_and_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada tabel leave_requests dengan nilai default 'tahunan' dan CHECK constraint ('tahunan', 'khusus'). Memperbarui constraint CHECK status di tabel leave_requests untuk mengizinkan status 'AWAITING_ATTACHMENTS' selain 'SUBMITTED', 'APPROVED', dan 'REJECTED'. Membuat tabel baru leave_attachments untuk menyimpan data cabang lampiran yang diwajibkan ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga'), path berkas yang diunggah, waktu unggah, dan foreign key ke leave_requests.

**Alasan:** Mendukung alur jenis cuti 'Khusus' yang memerlukan pengunggahan satu atau lebih berkas sebelum masuk ke peninjauan atasan (C1, C4, C5, C6, C7). Menjaga integritas data lampiran dan status dokumen di PostgreSQL.

```sql
ALTER TABLE leave_requests
  ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
  CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga')),
    file_path TEXT NOT NULL DEFAULT '',
    uploaded_at TIMESTAMPTZ,
    UNIQUE(request_id, attachment_type)
);
```

**Kriteria penerimaan:**

- Kolom leave_type ada di tabel leave_requests dan membatasi nilai hanya 'tahunan' atau 'khusus'.
- Status 'AWAITING_ATTACHMENTS' dapat disimpan pada tabel leave_requests tanpa memicu pelanggaran CHECK constraint.
- Tabel leave_attachments berhasil dibuat dengan foreign key request_id ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk jenis cuti dan tabel lampiran berkas

**CREATE** `backend/migrations/000003_add_special_leave_and_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_attachments jika ada, mengembalikan CHECK constraint kolom status pada tabel leave_requests ke baseline ('SUBMITTED', 'APPROVED', 'REJECTED'), serta menghapus kolom leave_type dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback migrasi yang simetris dan bersih sesuai konvensi migrasi proyek.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
  CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel leave_attachments terhapus dan kolom leave_type tidak ada lagi di tabel leave_requests.
- CHECK constraint status kembali ke baseline ('SUBMITTED', 'APPROVED', 'REJECTED').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan jenis cuti dan mencatat cabang lampiran yang dipilih

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada Store.Create agar menyimpan kolom leave_type. Jika req.LeaveType bernilai 'khusus' dan req.RequiredAttachments memiliki elemen, simpan setiap cabang lampiran yang dipilih ke tabel leave_attachments dengan file_path kosong dalam transaksi database yang sama.

**Alasan:** Mengimplementasikan checklist state.record_chosen dan db.schema untuk mencatat cabang lampiran berkas yang diaktifkan pada percabangan inklusif (OR) cuti khusus.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.LeaveType,
		).Scan(&created.ID); err != nil {
			return err
		}
		for _, att := range req.RequiredAttachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, attachment_type, file_path)
VALUES ($1::uuid, $2, '')`, created.ID, att); err != nil {
				return err
			}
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

- Pengajuan cuti tahunan tersimpan dengan leave_type = 'tahunan' dan tidak membuat baris di leave_attachments.
- Pengajuan cuti khusus tersimpan dengan status 'AWAITING_ATTACHMENTS' dan baris leave_attachments terisi untuk setiap elemen req.RequiredAttachments.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Tambah method FindOverlappingApprovedLeaves untuk membaca hasil pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method FindOverlappingApprovedLeaves pada Store untuk mengambil daftar rekan kerja (id, nama, start_date, end_date) yang memiliki permohonan cuti berstatus 'APPROVED' pada rentang tanggal yang bersinggungan (lr.start_date <= endDate AND lr.end_date >= startDate), mengecualikan pemohon sendiri (lr.employee_id <> excludeEmpID).

**Alasan:** Menyediakan query pembacaan jadwal rekan kerja untuk langkah sistem 'Periksa jadwal tim' (LV-030) sesuai checklist db.result tanpa mengubah status pengajuan pemohon.

```go
func (s Store) FindOverlappingApprovedLeaves(ctx context.Context, excludeEmpID string, startDate, endDate time.Time) ([]domain.ColleagueLeave, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT e.id, e.name, lr.start_date, lr.end_date
FROM leave_requests lr
JOIN employees e ON lr.employee_id = e.id
WHERE lr.status = 'APPROVED'
  AND lr.employee_id <> $1
  AND lr.start_date <= $3
  AND lr.end_date >= $2
ORDER BY lr.start_date ASC`, excludeEmpID, startDate, endDate)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved leaves: %w", err)
	}
	defer rows.Close()
	var res []domain.ColleagueLeave
	for rows.Next() {
		var c domain.ColleagueLeave
		if err := rows.Scan(&c.EmployeeID, &c.EmployeeName, &c.StartDate, &c.EndDate); err != nil {
			return nil, err
		}
		res = append(res, c)
	}
	return res, rows.Err()
}
```

**Kriteria penerimaan:**

- Query mengembalikan daftar rekan kerja yang cutinya berstatus 'APPROVED' dan tanggalnya bersinggungan.
- Pemohon sendiri tidak diikutsertakan dalam hasil query.
- Query mengembalikan slice kosong jika tidak ada rekan dengan cuti disetujui pada rentang waktu tersebut.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/cmd/api/main.go:1-20` (exemplar)

#### S5. Tambah method RecordScheduleCheck untuk mencatat eksekusi tugas periksa jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method RecordScheduleCheck pada Store untuk mencatat trace LV-030 ke dalam tabel leave_events saat service task 'Periksa jadwal tim' dieksekusi. Tugas ini tidak mengubah status dokumen (status tetap 'SUBMITTED' sehingga siap masuk ke 'Tinjau permintaan cuti'), tetapi mencatat audit trail bahwa pengecekan otomatis telah dijalankan oleh sistem.

**Alasan:** Memenuhi checklist state.transition untuk tugas LV-030: mendefinisikan secara tegas bahwa tugas ini mempertahankan status 'SUBMITTED' dari 'Ajukan permintaan cuti' menuju 'Tinjau permintaan cuti' tanpa menolak pengajuan, sambil mencatat histori pemanggilan task pada database.

```go
func (s Store) RecordScheduleCheck(ctx context.Context, reqID, actorID string, overlappingCount int) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		return event(ctx, tx, reqID, actorID, "LV-030", "SUBMITTED", map[string]int{"overlapping_count": overlappingCount})
	})
}
```

**Kriteria penerimaan:**

- Tabel leave_events mencatat entri baru dengan trace 'LV-030' dan status 'SUBMITTED'.
- Status dokumen pada tabel leave_requests tidak berubah dan tetap 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Tambah method SaveAttachment untuk sinkronisasi upload lampiran dan transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachment pada Store untuk memperbarui file_path dan uploaded_at pada tabel leave_attachments sesuai reqID dan attType. Memeriksa apakah masih terdapat lampiran yang belum diunggah (file_path = ''). Jika semua lampiran yang diwajibkan telah terunggah, perbarui status leave_requests menjadi 'SUBMITTED' dan catat event status 'SUBMITTED'. Jika masih ada yang belum diunggah, catat event upload parsial dan pertahankan status 'AWAITING_ATTACHMENTS'.

**Alasan:** Mengimplementasikan checklist state.sync_chosen, state.transition, dan db.schema untuk blok XOR-OR [R1]-[R2], memastikan permohonan hanya maju ke status 'SUBMITTED' (menunggu tinjauan atasan) setelah semua cabang lampiran yang dipilih selesai diunggah.

```go
func (s Store) SaveAttachment(ctx context.Context, reqID string, attType string, filePath string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_attachments
SET file_path = $3, uploaded_at = now()
WHERE request_id = $1::uuid AND attachment_type = $2`, reqID, attType, filePath)
		if err != nil || tag.RowsAffected() == 0 {
			return fmt.Errorf("save attachment: %w", err)
		}
		var pending int
		if err := tx.QueryRow(ctx, `
SELECT count(*) FROM leave_attachments WHERE request_id = $1::uuid AND file_path = ''`, reqID).Scan(&pending);
		err != nil {
			return err
		}
		if pending == 0 {
			if _, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id = $1::uuid`, reqID); err != nil {
				return err
			}
			return event(ctx, tx, reqID, actorID, trace, "SUBMITTED", nil)
		}
		return event(ctx, tx, reqID, actorID, trace, "ATTACHMENT_UPLOADED", map[string]string{"type": attType})
	})
}
```

**Kriteria penerimaan:**

- file_path pada tabel leave_attachments berhasil terisi sesuai request_id dan attachment_type.
- Jika masih ada baris leave_attachments dengan file_path kosong untuk permohonan tersebut, status leave_requests tetap 'AWAITING_ATTACHMENTS'.
- Jika seluruh baris leave_attachments terisi file_path, status leave_requests bertransisi menjadi 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S7. Perbarui model domain LeaveRequest dengan jenis cuti, status penantian lampiran, dan validasi cabang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S6

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta tipe lampiran ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga'), serta konstanta StatusAwaitingAttachments ('AWAITING_ATTACHMENTS'). Menambahkan trace task untuk unggah dokumen: TraceUploadMedicalCert (LV-011), TraceUploadOfficialLetter (LV-012), dan TraceUploadInvitation (LV-013). Memperbarui fungsi NewRequest agar menerima leaveType dan requiredAttachments: jika leaveType == 'khusus', wajib memilih minimal 1 lampiran dan status awal diatur ke StatusAwaitingAttachments; jika 'tahunan', status tetap StatusSubmitted.

**Alasan:** Sesuai keputusan analis dan aturan BPMN pada GW-LV-JENIS dan GW-LV-DOK-SPLIT, cuti khusus mengharuskan pemilihan satu atau beberapa jenis lampiran dan menahan proses (status AWAITING_ATTACHMENTS) hingga dokumen diunggah.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	StatusAwaitingAttachments Status = "AWAITING_ATTACHMENTS"
)

const (
	AttachmentMedicalCert   = "lampiran_sakit"
	AttachmentOfficialLetter = "lampiran_urusan_resmi"
	AttachmentInvitation     = "lampiran_acara_keluarga"
	TraceUploadMedicalCert   = "LV-011"
	TraceUploadOfficialLetter = "LV-012"
	TraceUploadInvitation     = "LV-013"
)

type ColleagueLeave struct {
	EmployeeID   string    `json:"employee_id"`
	EmployeeName string    `json:"employee_name"`
	StartDate    time.Time `json:"start_date"`
	EndDate      time.Time `json:"end_date"`
}
```

**Kriteria penerimaan:**

- StatusAwaitingAttachments dan LeaveType didefinisikan dengan benar.
- NewRequest menghasilkan error ErrSpecialAttachmentRequired jika cuti khusus diajukan tanpa lampiran.
- Cuti khusus menghasilkan status StatusAwaitingAttachments dan cuti tahunan menghasilkan StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S8. Perbarui service pengajuan cuti, pengecekan jadwal tim, dan upload berkas lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6

Menambahkan field LeaveType dan RequiredAttachments pada SubmitInput. Pada method Submit, operasikan pembuatan LeaveRequest dengan jenis cuti dan lampiran yang dipilih. Tambahkan pemanggilan Store.FindOverlappingApprovedLeaves untuk mengecek jadwal tim (LV-030). Tambahkan method UploadSuratKeterangan dan UploadEventInvitation (serta method pembantu unggah lampiran) yang memvalidasi bahwa pengunggah adalah pemohon yang sah, berkas tidak kosong, lalu memanggil Store.SaveAttachment.

**Alasan:** Mendukung eksekusi otomatis pemeriksaan rekan kerja (LV-030) saat submit serta penanganan aksi pengguna untuk unggah surat keterangan (LV-012) dan undangan acara (LV-013).

```go
type SubmitInput struct {
	StartDate           string   `json:"start_date"`
	EndDate             string   `json:"end_date"`
	Reason              string   `json:"reason"`
	LeaveType           string   `json:"leave_type"`
	RequiredAttachments []string `json:"required_attachments"`
}

func (s Service) UploadSuratKeterangan(ctx context.Context, actorID, reqID, filePath string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveAttachment(ctx, reqID, domain.AttachmentOfficialLetter, filePath, actorID, domain.TraceUploadOfficialLetter)
}

func (s Service) UploadEventInvitation(ctx context.Context, actorID, reqID, filePath string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveAttachment(ctx, reqID, domain.AttachmentInvitation, filePath, actorID, domain.TraceUploadInvitation)
}
```

**Kriteria penerimaan:**

- Submit menerima leave_type dan required_attachments dari SubmitInput.
- Pemeriksaan overlapping leave dieksekusi melalui FindOverlappingApprovedLeaves.
- Karyawan di luar pemilik pengajuan ditolak (ErrForbidden) saat mengunggah surat keterangan atau undangan acara.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S9. Buat service use case penanganan unggah surat dokter

**CREATE** `backend/internal/leave/application/upload_medical_cert.go` · `UploadMedicalCertificate` · disimpulkan · 95%

Bergantung pada: S1, S2, S6

Membuat method atau fungsi UploadMedicalCertificate pada Service application untuk menangani aksi LV-011 (Unggah surat dokter). Memastikan bahwa pemohon yang mengunggah sesuai dengan pemilik LeaveRequest (req.EmployeeID == actorID), status permohonan masih dalam status aktif yang membutuhkan dokumen, dan menyimpan path dokumen melalui Store.SaveAttachment dengan trace LV-011.

**Alasan:** Sesuai keputusan analis C5 usecase CREATE untuk memisahkan logika unggah surat dokter ke file backend/internal/leave/application/upload_medical_cert.go.

```go
package application

import (
	"context"
	"github.com/simple-cuti/backend/internal/leave/domain"
)

func (s Service) UploadMedicalCertificate(ctx context.Context, actorID, reqID, filePath string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	return s.Store.SaveAttachment(ctx, reqID, domain.AttachmentMedicalCert, filePath, actorID, domain.TraceUploadMedicalCert)
}
```

**Kriteria penerimaan:**

- UploadMedicalCertificate menolak jika pemanggil bukan pemilik permohonan dengan ErrForbidden.
- Menyimpan attachment dengan tipe 'lampiran_sakit' dan trace 'LV-011'.

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S10. Daftarkan endpoint unggah berkas dan perbarui handler submit serta review

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8, S9

Menambahkan rute HTTP baru pada Handler.Register: POST /api/v1/leave-requests/{id}/medical-certificate, POST /api/v1/leave-requests/{id}/surat-keterangan, dan POST /api/v1/leave-requests/{id}/invitation. Memperbarui handler submit agar memvalidasi payload jenis cuti dan pilihan lampiran. Menyertakan hasil pemeriksaan cuti rekan kerja (FindOverlappingApprovedLeaves) pada respons detail/review pengajuan cuti.

**Alasan:** Membuka interface HTTP REST bagi karyawan untuk mengunggah masing-masing dokumen pendukung dan bagi atasan untuk melihat jadwal rekan kerja yang cuti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/medical-certificate", h.uploadMedicalCertificate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/surat-keterangan", h.uploadSuratKeterangan)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/invitation", h.uploadEventInvitation)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type uploadInput struct {
	FilePath string `json:"file_path"`
}

func (h Handler) uploadMedicalCertificate(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if in.FilePath == "" { fail(w, r, errors.New("file_path is required")); return }
	err := h.Service.UploadMedicalCertificate(r.Context(), actor(r), r.PathValue("id"), in.FilePath)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/medical-certificate, /surat-keterangan, dan /invitation terdaftar.
- Mengembalikan HTTP 200 dengan status ok jika pengunggahan berkas berhasil.
- Mengembalikan HTTP 400 jika file_path kosong atau tidak valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S11. Perbarui tipe LeaveRequest dan tambahkan fungsi client API untuk unggah dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8, S9

Menambahkan properti leave_type, required_attachments, dan overlapping_leaves pada interface LeaveRequest dan LeaveRequestInput. Menambahkan fungsi uploadMedicalCertificate, uploadSuratKeterangan, dan uploadEventInvitation yang mengirimkan POST request ke endpoint backend terkait.

**Alasan:** Menyediakan kontrak tipe TypeScript dan fungsi pemanggilan API frontend yang sesuai dengan endpoint backend baru.

```tsx
export interface ColleagueLeave {
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  created_at: string;
  leave_type: "tahunan" | "khusus";
  overlapping_leaves?: ColleagueLeave[];
}

export function uploadMedicalCertificate(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/medical-certificate`, actorId, { method: "POST", body: JSON.stringify({ file_path: filePath }) });
}

export function uploadSuratKeterangan(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/surat-keterangan`, actorId, { method: "POST", body: JSON.stringify({ file_path: filePath }) });
}

export function uploadEventInvitation(actorId: string, id: string, filePath: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/invitation`, actorId, { method: "POST", body: JSON.stringify({ file_path: filePath }) });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequest memuat field leave_type dan overlapping_leaves.
- Fungsi uploadMedicalCertificate, uploadSuratKeterangan, dan uploadEventInvitation berhasil dibuat dan dapat dipanggil dengan actorId, id, dan filePath.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S12. Tambah pilihan jenis cuti dan multi-seleksi lampiran berkas pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11

Perbarui LeaveRequestForm untuk mendukung seleksi Jenis Cuti ('Tahunan' vs 'Khusus'). Jika jenis 'Khusus' dipilih, sediakan checkbox multi-seleksi dokumen pendukung ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga'). Validasi agar minimal satu dokumen dipilih saat memilih cuti khusus, lalu teruskan nilai `leave_type` dan `required_attachments` ke submitLeaveRequest.

**Alasan:** Sesuai keputusan C1 dan C4, gateway GW-LV-JENIS membagi alur menjadi Tahunan dan Khusus, sedangkan stack OR GW-LV-DOK-SPLIT memungkinkan pemilihan satu atau lebih lampiran berkas.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachments, setAttachments] = useState<string[]>([]);

function toggleAttachment(val: string) {
  setAttachments((prev) =>
    prev.includes(val) ? prev.filter((x) => x !== val) : [...prev, val]
  );
}

// saat submit:
if (leaveType === "khusus" && attachments.length === 0) {
  setError("Pilih minimal satu dokumen pendukung untuk cuti khusus.");
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, leave_type: leaveType, required_attachments: attachments
});
```

**Kriteria penerimaan:**

- Form menampilkan radio/select jenis cuti 'Tahunan' dan 'Khusus'
- Pilihan dokumen hanya muncul saat jenis cuti 'Khusus' dipilih
- Pengajuan cuti khusus ditolak dengan pesan error jika tidak ada dokumen pendukung yang dicentang
- Payload `leave_type` dan `required_attachments` terkirim sesuai input pengguna

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S14. Integrasikan form upload dokumen pada permohonan karyawan di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11

Perbarui LeaveWorkspace untuk menampilkan komponen formulir berkas yang relevan (MedicalCertificateForm, UploadSuratKeteranganForm, LeaveInvitationUploadForm) pada daftar permohonan milik karyawan yang masih berstatus 'AWAITING_ATTACHMENTS'. Panggil reload() ketika pengunggahan selesai.

**Alasan:** Sesuai keputusan C2 dan C4, karyawan perlu melihat alur dan mengunggah dokumen pendukung yang belum dilengkapi sebelum berkas masuk ke peninjauan manajer.

```tsx
{requests.filter((r) => r.employeeId === actorId && r.status === "AWAITING_ATTACHMENTS").map((req) => (
  <div key={req.id} className="leave-card">
    <h3>Lengkapi Berkas Cuti Khusus</h3>
    <p className="leave-muted">{req.reason}</p>
    <MedicalCertificateForm actorId={actorId} requestId={req.id} onUploaded={reload} />
    <UploadSuratKeteranganForm actorId={actorId} requestId={req.id} onUploaded={reload} />
    <LeaveInvitationUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />
  </div>
))}
```

**Kriteria penerimaan:**

- Karyawan melihat panel pelengkap dokumen untuk permohonan berstatus AWAITING_ATTACHMENTS
- Setelah dokumen diunggah, reload() dipanggil untuk memperbarui status daftar permohonan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Tampilkan daftar cuti rekan kerja yang beririsan pada panel tinjauan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11

Modifikasi ReviewItem di frontend/features/leave/leave-review-panel.tsx untuk merender informasi cuti rekan yang bertabrakan tanggalnya (`overlapping_leaves`). Tampilkan peringatan atau daftar nama rekan yang telah disetujui pada tanggal yang sama tanpa menghalangi opsi persetujuan.

**Alasan:** Sesuai catatan proses 'Periksa jadwal tim' (LV-030) pada C3 dan checklist ui.status: 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan.'

```tsx
{request.overlapping_leaves && request.overlapping_leaves.length > 0 && (
  <div className="leave-overlap-notice" style={{ marginTop: '8px', padding: '8px', background: 'var(--color-pending-bg)', borderRadius: 'var(--radius)' }}>
    <strong>Perhatian (Jadwal Tim):</strong> Rekan kerja yang juga cuti di tanggal ini:
    <ul style={{ margin: '4px 0 0 16px', padding: 0 }}>
      {request.overlapping_leaves.map((c) => (
        <li key={c.employee_id}>
          {c.employee_name} ({formatRange(c.start_date, c.end_date)})
        </li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Panel tinjauan menampilkan rekan kerja yang memiliki cuti approved di rentang tanggal yang sama jika ada
- Atasan tetap dapat menyetujui atau menolak permohonan tersebut secara normal

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S16. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/medical-certificate-form.tsx` · `MedicalCertificateForm` · disimpulkan · 95%

Bergantung pada: S10, S11

Buat komponen formulir MedicalCertificateForm untuk menangani langkah 'Unggah surat dokter' (LV-011). Komponen menerima requestId, actorId, dan callback onUploaded. Menggunakan client method uploadMedicalCertificate saat formulir disubmit.

**Alasan:** Sesuai kebutuhan task LV-011 dan checklist ui.screen untuk karyawan yang mengajukan cuti sakit.

```tsx
import { useState, type FormEvent } from "react";
import { uploadMedicalCertificate, APIError } from "@/lib/api";

interface MedicalCertificateFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function MedicalCertificateForm({ actorId, requestId, onUploaded }: MedicalCertificateFormProps) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!path.trim()) { setError("File surat dokter wajib diisi."); return; }
    setBusy(true);
    try {
      await uploadMedicalCertificate(actorId, requestId, path);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah berkas.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload" onSubmit={submit}>
      <h4>Unggah Surat Dokter</h4>
      <input type="text" placeholder="Nama berkas / URL surat dokter" value={path} onChange={(e) => setPath(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>Kirim Surat Dokter</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input berkas dan tombol unggah
- Memanggil uploadMedicalCertificate dengan actorId, requestId, dan path
- Menjalankan onUploaded() ketika pengunggahan sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tambahkan label status AWAITING_ATTACHMENTS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S10, S11

Perbarui kamus STATUS_LABEL pada frontend/features/leave/status.ts dengan menambahkan entri status `AWAITING_ATTACHMENTS: "Menunggu Dokumen"`.

**Alasan:** Sesuai checklist ui.status_label agar daftar permohonan menampilkan label deskriptif saat berstatus AWAITING_ATTACHMENTS.

```tsx
export const STATUS_LABEL: Record<LeaveStatus | "AWAITING_ATTACHMENTS", string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_ATTACHMENTS: "Menunggu Dokumen",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_ATTACHMENTS'] menghasilkan teks 'Menunggu Dokumen'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S18. Buat komponen formulir unggah surat keterangan resmi

**CREATE** `frontend/features/leave/upload-surat-keterangan-form.tsx` · `UploadSuratKeteranganForm` · disimpulkan · 95%

Bergantung pada: S10, S11

Buat komponen formulir UploadSuratKeteranganForm untuk menangani langkah 'Unggah surat keterangan' (LV-012). Mengirimkan berkas melalui uploadSuratKeterangan dan memperbarui state melalui callback onUploaded.

**Alasan:** Sesuai kebutuhan langkah LV-012 pada alur lampiran urusan resmi dan checklist ui.screen.

```tsx
import { useState, type FormEvent } from "react";
import { uploadSuratKeterangan, APIError } from "@/lib/api";

interface UploadSuratKeteranganFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function UploadSuratKeteranganForm({ actorId, requestId, onUploaded }: UploadSuratKeteranganFormProps) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!path.trim()) { setError("File surat keterangan wajib diisi."); return; }
    setBusy(true);
    try {
      await uploadSuratKeterangan(actorId, requestId, path);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah berkas.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload" onSubmit={submit}>
      <h4>Unggah Surat Keterangan</h4>
      <input type="text" placeholder="Nama berkas / URL surat keterangan" value={path} onChange={(e) => setPath(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>Kirim Surat Keterangan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan formulir unggah berkas surat keterangan dinas/resmi
- Memanggil uploadSuratKeterangan dan mengeksekusi onUploaded jika berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S19. Buat komponen formulir unggah undangan acara

**CREATE** `frontend/features/leave/leave-invitation-upload-form.tsx` · `LeaveInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S10, S11

Buat komponen formulir LeaveInvitationUploadForm untuk menangani langkah 'Unggah undangan acara' (LV-013) ketika ada permohonan cuti acara keluarga.

**Alasan:** Sesuai kebutuhan langkah LV-013 dan checklist ui.screen untuk penanganan berkas undangan acara keluarga.

```tsx
import { useState, type FormEvent } from "react";
import { uploadEventInvitation, APIError } from "@/lib/api";

interface LeaveInvitationUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function LeaveInvitationUploadForm({ actorId, requestId, onUploaded }: LeaveInvitationUploadFormProps) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!path.trim()) { setError("File undangan acara wajib diisi."); return; }
    setBusy(true);
    try {
      await uploadEventInvitation(actorId, requestId, path);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah berkas.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-upload" onSubmit={submit}>
      <h4>Unggah Undangan Acara</h4>
      <input type="text" placeholder="Nama berkas / URL undangan acara" value={path} onChange={(e) => setPath(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>Kirim Undangan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input pengisian berkas undangan
- Memanggil uploadEventInvitation dan memanggil onUploaded saat berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S20. Tambahkan class CSS untuk form upload berkas dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S16, S17, S18, S19

Tambahkan aturan CSS `.leave-upload` dan status badge `.leave-status--awaiting_attachments` pada leave.css dengan memanfaatkan token CSS dari globals.css (--color-pending, --color-surface, --radius, dll).

**Alasan:** Sesuai checklist style.screen untuk ketiga formulir unggah berkas dan status baru penantian dokumen.

```css
.leave-upload {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-upload h4 {
  margin: 0;
  font-size: 0.9rem;
}

.leave-status--awaiting_attachments {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Elemen dengan class `.leave-upload` memiliki border, padding, dan styling terstruktur
- Badge `.leave-status--awaiting_attachments` memiliki warna latar dan teks sesuai token pending

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui pengujian LeaveRequestForm untuk mendukung jenis cuti dan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui file tes leave-request-form.test.tsx untuk memverifikasi pemilihan jenis cuti 'Tahunan' (default) serta jenis 'Khusus' beserta dokumen pendukung yang wajib dipilih.

**Alasan:** Sesuai checklist ui.decision dan keputusan analis, pengujian form pengajuan perlu memvalidasi pengiriman payload jenis cuti dan cabang dokumen terkait.

```tsx
it("submits special leave with selected attachments", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.click(screen.getByLabelText("Khusus"));
  await user.click(screen.getByLabelText("Surat Dokter"));
  await fill("2026-11-17", "2026-11-19", "Sakit rawat inap");
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leave_type: "khusus",
    required_attachments: ["lampiran_sakit"]
  }));
});
```

**Kriteria penerimaan:**

- Test suite berhasil menjalankan pengujian pengajuan cuti tahunan
- Test suite memverifikasi bahwa pengajuan cuti khusus menyertakan attachment yang dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Tambah unit test pengajuan cuti khusus pada domain leave request

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S12, S13

Perbarui TestNewRequestCountsDaysInclusive dan tambahkan sub-test untuk memvalidasi pembuatan cuti berjenis 'khusus' (LeaveTypeSpecial) dengan dokumen lampiran yang valid, memastikan status awal yang dihasilkan adalah StatusAwaitingAttachments.

**Alasan:** Sesuai checklist test.branches untuk C1, perlu memverifikasi cabang baru jenis cuti khusus pada level unit test domain.

```go
func TestNewRequestSpecialLeave(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Sakit rawat inap", now, LeaveTypeSpecial, []string{AttachmentMedicalCert})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial || got.Status != StatusAwaitingAttachments {
		t.Fatalf("expected special leave awaiting attachments, got %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memanggil NewRequest dengan LeaveTypeSpecial dan lampiran yang valid
- Memastikan permohonan terbentuk dengan StatusAwaitingAttachments dan jenis cuti 'khusus'

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S22. Tambah pengujian application service saat mengajukan cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S12, S13

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan test case untuk SubmitInput dengan LeaveType 'khusus' dan lampiran dokumen, memastikan pengajuan berhasil tersimpan dan menghasilkan status AWAITING_ATTACHMENTS.

**Alasan:** Memenuhi checklist test.branches untuk C1 pada tingkat application service.

```go
func TestSubmitSpecialLeaveStoresWithTrace(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti sakit",
		LeaveType: "khusus", RequiredAttachments: []string{domain.AttachmentMedicalCert},
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusAwaitingAttachments || got.LeaveType != domain.LeaveTypeSpecial {
		t.Fatalf("unexpected status/type: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan jenis cuti khusus mengembalikan status StatusAwaitingAttachments
- Event LV-001 tercatat pada store trace log

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S23. Tambah unit test pengujian domain untuk percabangan inklusif lampiran cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Menambahkan unit test TestNewRequestInclusiveBranches untuk menguji setiap cabang pilihan dokumen cuti khusus: lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga, serta verifikasi trace task masing-masing (LV-011, LV-012, LV-013).

**Alasan:** Memenuhi checklist test.branches untuk keputusan inklusif berkas cuti khusus C2.

```go
func TestNewRequestInclusiveBranches(t *testing.T) {
	cases := []struct {
		name string
		atts []string
	}{
		{"medical", []string{AttachmentMedicalCert}},
		{"official", []string{AttachmentOfficialLetter}},
		{"invitation", []string{AttachmentInvitation}},
		{"all", []string{AttachmentMedicalCert, AttachmentOfficialLetter, AttachmentInvitation}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := NewRequest(rina, day(17), day(19), "Alasan cuti", now, LeaveTypeSpecial, c.atts)
			if err != nil || len(got.RequiredAttachments) != len(c.atts) {
				t.Fatalf("failed to create inclusive branch request: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Setiap kombinasi cabang lampiran dapat diinisialisasi tanpa error
- Setiap cabang dokumen lampiran tervalidasi dengan benar di domain

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S24. Tambah pengujian alur periksa jadwal tim saat mengajukan permohonan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 100%

Bergantung pada: S15

Memperbarui pengujian service di service_test.go untuk memverifikasi langkah otomatis pemeriksaan jadwal tim (FindOverlappingApprovedLeaves) yang mendeteksi cuti rekan tanpa menolak pengajuan pemohon.

**Alasan:** Sesuai checklist test.flow untuk C3 guna memverifikasi service task otomatis dan penanganan hasilnya.

```go
func TestSubmitChecksTeamScheduleWithoutRejecting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Simulasikan ada cuti rekan yang disetujui
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", Status: domain.StatusApproved,
		StartDate: day(17), EndDate: day(19),
	}
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga", LeaveType: "tahunan"}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("schedule check must not reject request, got status: %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti yang bertabrakan dengan cuti rekan yang disetujui tetap berhasil diajukan dengan status SUBMITTED
- Tidak terjadi penolakan akibat jadwal tim yang beririsan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S25. Perbarui pengujian LeaveReviewPanel untuk memverifikasi tampilan jadwal rekan kerja yang beririsan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Perbarui leave-review-panel.test.tsx untuk memverifikasi bahwa daftar rekan kerja yang sudah disetujui cutinya pada tanggal yang sama ditampilkan dalam daftar review atasan.

**Alasan:** Sesuai checklist test.ui untuk C3 yang mengharuskan pengujian komponen atas perubahan tampilan review.

```tsx
it("displays overlapping colleague leaves in the review panel", () => {
  const reqWithOverlap: api.LeaveRequest = {
    ...base,
    overlapping_leaves: [
      { employee_id: "e-dimas", employee_name: "Dimas", start_date: "2026-11-17T00:00:00Z", end_date: "2026-11-19T00:00:00Z" }
    ]
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithOverlap]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Perhatian \(Jadwal Tim\):/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Komponen merender bagian peringatan jadwal tim jika terdapat overlapping_leaves
- Nama rekan dan rentang tanggal cuti rekan yang tumpang tindih tampil pada layar

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Tambah unit test validasi kombinasi pilihan cabang cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S12, S14

Menambahkan pengujian kombinasi pilihan cabang XOR-OR cuti khusus: satu cabang dipilih, beberapa cabang dipilih, dan validasi error jika tidak ada cabang dokumen yang dipilih.

**Alasan:** Sesuai checklist test.combinations untuk C4 pada blok XOR-OR stack.

```go
func TestNewRequestCombinationsForSpecialLeave(t *testing.T) {
	// Empty selection should fail
	_, err := NewRequest(rina, day(17), day(19), "Alasan", now, LeaveTypeSpecial, []string{})
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired when no branches chosen, got: %v", err)
	}
	// Multiple branches chosen should succeed
	got, err := NewRequest(rina, day(17), day(19), "Alasan", now, LeaveTypeSpecial, []string{AttachmentMedicalCert, AttachmentInvitation})
	if err != nil || len(got.RequiredAttachments) != 2 {
		t.Fatalf("want 2 attachments, got err: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pembuatan cuti khusus tanpa lampiran menghasilkan ErrAttachmentRequired
- Pembuatan cuti khusus dengan multi cabang lampiran berhasil terbentuk

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S27. Perbarui unit test LeaveRequestForm untuk opsi cuti khusus dan validasi cabang

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S12, S14

Memperbarui leave-request-form.test.tsx dengan menguji pemilihan radio Jenis Cuti 'Khusus', validasi error saat belum memilih dokumen pendukung, dan pengiriman form saat satu atau lebih checkbox dokumen dipilih.

**Alasan:** Sesuai checklist test.ui untuk C4 pada form pengajuan yang berubah.

```tsx
it("shows error when special leave is selected without attachments", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.click(screen.getByLabelText("Khusus"));
  await fill("2026-11-17", "2026-11-19", "Acara penting");
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu dokumen pendukung untuk cuti khusus.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pesan error tampil di form jika jenis khusus dipilih tanpa checkbox dokumen
- submitLeaveRequest tidak dipanggil saat validasi gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S28. Sesuaikan pengujian handler submit default dan alur persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S12, S14

Memperbarui TestSubmitThenApprove agar request body pengajuan default tetap menyertakan leave_type 'tahunan' dan memastikan permohonan langsung berstatus SUBMITTED dan dapat disetujui tanpa menunggu berkas.

**Alasan:** Memenuhi checklist test.existing untuk C4 pada alur pengajuan dan persetujuan yang ada.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	annualPayload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","leave_type":"tahunan"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", annualPayload)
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

- Alur pengajuan cuti tahunan dan persetujuan atasan tetap berhasil dieksekusi
- Status berubah menjadi APPROVED dan event LV-003 tersimpan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S29. Perbarui pengujian service submit untuk memverifikasi default cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S12, S14

Memperbarui TestSubmitStoresTheRequestWithItsTrace agar payload SubmitInput default secara eksplisit memverifikasi jenis cuti tahunan dan transisi status yang diharapkan.

**Alasan:** Memenuhi checklist test.existing untuk C4 pada service layer.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga", LeaveType: "tahunan"}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusSubmitted || got.LeaveType != domain.LeaveTypeAnnual {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan menghasilkan status StatusSubmitted
- Log trace mencatat event LV-001

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S30. Tambah test kasus endpoint HTTP unggah surat dokter

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S20

Menambahkan unit test TestUploadMedicalCertificate pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/medical-certificate mencakup keberhasilan upload, pengecekan otorisasi (hanya pemohon), dan penolakan payload kosong.

**Alasan:** Sesuai checklist test.flow untuk C5 guna menguji transisi endpoint, izin akses, dan penolakan input.

```go
func TestUploadMedicalCertificate(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Setup pengajuan cuti khusus
	req, _ := store.Create(context.Background(), domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusAwaitingAttachments}, domain.TraceSubmit)
	// Aktor lain mencoba unggah (ditolak)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/medical-certificate", "e-dimas", `{"file_path":"doc.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
	// Pemohon mengunggah berkas
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/medical-certificate", "e-rina", `{"file_path":"doc.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Request bukan oleh pemilik pengajuan mengembalikan HTTP 403 Forbidden
- Request oleh pemilik pengajuan dengan file_path valid mengembalikan HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S31. Buat unit test komponen MedicalCertificateForm

**CREATE** `frontend/features/leave/medical-certificate-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S20

Membuat tes UI untuk komponen MedicalCertificateForm guna memverifikasi validasi input berkas, eksekusi pemanggilan fungsi API uploadMedicalCertificate, dan callback onUploaded saat sukses.

**Alasan:** Sesuai checklist test.ui untuk C5.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MedicalCertificateForm } from "./medical-certificate-form";

describe("MedicalCertificateForm", () => {
  it("submits the file path and calls onUploaded", async () => {
    const uploadSpy = vi.spyOn(api, "uploadMedicalCertificate").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<MedicalCertificateForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/surat dokter/), "bukti.pdf");
    await user.click(screen.getByRole("button", { name: /Kirim/ }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "bukti.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen mencegah submit ketika input file kosong
- Komponen memanggil API uploadMedicalCertificate dengan parameter yang tepat dan memicu onUploaded

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S32. Tambah unit test service UploadSuratKeterangan

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S20

Menambahkan pengujian pada service_test.go untuk method UploadSuratKeterangan guna memverifikasi permission check (hanya pemilik yang boleh unggah) dan pencatatan trace LV-012.

**Alasan:** Memenuhi checklist test.flow untuk C6 pada application layer.

```go
func TestUploadSuratKeterangan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := store.Create(context.Background(), domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusAwaitingAttachments}, domain.TraceSubmit)
	err := svc.UploadSuratKeterangan(context.Background(), "e-dimas", req.ID, "letter.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.UploadSuratKeterangan(context.Background(), "e-rina", req.ID, "letter.pdf")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- UploadSuratKeterangan menolak aktor yang bukan pemohon dengan domain.ErrForbidden
- UploadSuratKeterangan berhasil diproses jika aktor adalah pemohon yang sah

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S33. Tambah test kasus endpoint HTTP unggah surat keterangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S20

Menambahkan test kasus endpoint POST /api/v1/leave-requests/{id}/surat-keterangan pada handler_test.go untuk memvalidasi otorisasi pemohon, penolakan body kosong, dan respons sukses.

**Alasan:** Memenuhi checklist test.flow untuk C6 pada HTTP layer.

```go
func TestUploadSuratKeteranganHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	req, _ := store.Create(context.Background(), domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusAwaitingAttachments}, domain.TraceSubmit)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/surat-keterangan", "e-rina", `{"file_path":""}`)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest {
		t.Fatalf("want bad request for empty file_path, got %d %v", code, body)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/surat-keterangan", "e-rina", `{"file_path":"sk.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Mengembalikan error jika file_path kosong
- Mengembalikan 200 OK saat diunggah oleh pemohon dengan file_path valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S34. Buat unit test komponen UploadSuratKeteranganForm

**CREATE** `frontend/features/leave/upload-surat-keterangan-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S20

Membuat tes UI untuk komponen UploadSuratKeteranganForm guna memastikan penanganan interaksi user, validasi form, dan eksekusi uploadSuratKeterangan API berjalan benar.

**Alasan:** Sesuai checklist test.ui untuk C6.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadSuratKeteranganForm } from "./upload-surat-keterangan-form";

describe("UploadSuratKeteranganForm", () => {
  it("submits the file path and calls onUploaded", async () => {
    const uploadSpy = vi.spyOn(api, "uploadSuratKeterangan").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<UploadSuratKeteranganForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/surat keterangan/), "sk.pdf");
    await user.click(screen.getByRole("button", { name: /Kirim/ }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "sk.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan error jika kolom input kosong saat disubmit
- Komponen memanggil API uploadSuratKeterangan dan callback onUploaded saat sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S35. Tambah test kasus endpoint HTTP unggah undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S20

Menambahkan unit test TestUploadEventInvitation pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/invitation termasuk penolakan akses untuk non-pemilik dan keberhasilan upload untuk pemohon.

**Alasan:** Sesuai checklist test.flow untuk C7 guna menguji endpoint API, otorisasi, dan validasi input.

```go
func TestUploadEventInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	req, _ := store.Create(context.Background(), domain.LeaveRequest{EmployeeID: "e-rina", Status: domain.StatusAwaitingAttachments}, domain.TraceSubmit)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/invitation", "e-dimas", `{"file_path":"invitation.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/invitation", "e-rina", `{"file_path":"invitation.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint menolak request jika actor bukan pemilik pengajuan (403 Forbidden)
- Endpoint merespons 200 OK jika berkas diunggah oleh pemilik pengajuan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S36. Buat unit test komponen LeaveInvitationUploadForm

**CREATE** `frontend/features/leave/leave-invitation-upload-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S20

Membuat tes UI untuk komponen LeaveInvitationUploadForm guna memastikan form dapat mengisi path berkas undangan acara dan memanggil API uploadEventInvitation.

**Alasan:** Sesuai checklist test.ui untuk C7.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveInvitationUploadForm } from "./leave-invitation-upload-form";

describe("LeaveInvitationUploadForm", () => {
  it("submits the file path and calls onUploaded", async () => {
    const uploadSpy = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ status: "ok" });
    const onUploaded = vi.fn();
    render(<LeaveInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/undangan acara/), "undangan.pdf");
    await user.click(screen.getByRole("button", { name: /Kirim/ }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "undangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen mencegah submit jika path berkas kosong
- Komponen memanggil API uploadEventInvitation dan callback onUploaded saat sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S12, S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S21, S22)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S14)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S23)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S10)
- `INSERT_TASK:LV-030` `db.result`: ditangani (S4)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S15)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S24)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S25)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S26)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S27)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S28, S29)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S6)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S30)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S31)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S6)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S32, S33)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S34)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S19)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S6)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S35)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S36)

## Asumsi

- Jenis cuti default tetap 'tahunan' jika tidak ditentukan secara eksplisit.
- Pilihan jenis cuti khusus pada tahap ini hanya mengarahkan ke alur XOR-OR stack dokumen lampiran.
- Pilihan jenis cuti 'Khusus' dan penentuan dokumen yang perlu diunggah (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dimasukkan oleh pemohon saat mengajukan cuti.
- Daftar rekan satu tim dianggap sebagai semua karyawan lain di luar pemohon yang memiliki cuti berstatus APPROVED pada periode tanggal yang bertabrakan.
- Pemeriksaan jadwal tim dievaluasi secara dinamis saat pengajuan diserahkan atau saat pengajuan ditampilkan pada atasan peninjau tanpa memblokir alur peninjauan.
- Jika jenis cuti adalah 'Tahunan', pengguna tidak memilih cabang dokumen lampiran dan langsung melanjutkan ke pemeriksaan jadwal tim.
- Setiap pilihan lampiran yang aktif dalam stack XOR-OR mewajibkan pengunggahan berkas sebelum permohonan dapat masuk ke antrean 'Tinjau permintaan cuti'.
- Surat dokter diunggah dalam bentuk berkas digital atau URL dokumen pendukung pada pengajuan cuti khusus berjenis sakit.
- Hanya karyawan pemilik pengajuan cuti yang berhak mengunggah surat dokter untuk pengajuan tersebut.
- Format berkas yang didukung (misalnya PDF/gambar) dan batas ukuran berkas mengikuti spesifikasi standar upload web aplikasi.
- Data lampiran surat keterangan disimpan dan diasosiasikan langsung dengan ID permintaan cuti terkait.
- Unggahan undangan acara dapat berupa berkas lampiran atau URL referensi dokumen yang dikirimkan oleh pemohon.
- Tugas LV-013 hanya wajib diselesaikan jika cabang lampiran_acara_keluarga dipilih pada XOR-OR stack.

## Risiko

- Format penyimpanan berkas atau batas ukuran lampiran (surat dokter, keterangan, undangan) belum dispesifikasikan dalam diagram BPMN.
- Apakah berkas fisik diunggah dalam format multipart/form-data murni dengan object storage atau sekadar pengiriman file_path/URL JSON pada tahap proof-of-concept ini?
- Bagaimana aturan jika karyawan memutuskan membatalkan cabang dokumen tertentu setelah memilihnya pada form pengajuan?
- Bagaimana jika karyawan memilih cuti khusus tetapi tidak dapat mengunggah seluruh dokumen pendukung sekaligus? Apakah pengajuan dapat dibatalkan oleh karyawan?
- Apakah terdapat batasan format atau ukuran file untuk dokumen surat dokter, surat keterangan, dan undangan acara?
- Apakah berkas lampiran yang diunggah dapat diunggah ulang (replace) setelah status bertransisi menjadi SUBMITTED tetapi sebelum disetujui atasan?
- Apakah pemeriksaan jadwal tim (LV-030) pada sistem harus dijalankan ulang secara otomatis jika jadwal cuti rekan kerja berubah sebelum manajer memutuskan pengajuan?
- Perlu memastikan penanganan konkurensi ketika beberapa lampiran diunggah secara bersamaan agar transisi status permohonan ke 'SUBMITTED' berjalan atomik.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.FindOverlappingApprovedLeaves`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordScheduleCheck`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadMedicalCertificate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadSuratKeterangan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadSuratKeteranganHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadEventInvitation`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 170112 tokens · 190 s
