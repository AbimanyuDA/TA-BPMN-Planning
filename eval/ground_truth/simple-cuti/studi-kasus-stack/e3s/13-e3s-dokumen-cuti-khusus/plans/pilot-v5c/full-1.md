# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:14 UTC

## Ringkasan

Rencana menambahkan percabangan pengajuan cuti khusus dengan kebutuhan unggah berkas (surat dokter, surat keterangan, atau undangan acara) dan service task pengecekan jadwal rekan tim untuk cuti tahunan. Sistem menyediakan endpoint dan komponen UI baru untuk mengunggah berkas yang dipersyaratkan sebelum pengajuan masuk ke tahap peninjauan atasan.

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

- **Temuan review**: Item checklist pemicu API untuk task 'Periksa jadwal tim' (LV-030) belum ditangani dalam rencana. Service task LV-030 seharusnya dipicu saat alur cuti tahunan berjalan, namun belum ada endpoint, worker, atau hook controller API yang secara eksplisit memicu atau mengekspos pemanggilan tugas ini sesuai standar checklist.
- **Belum ada langkahnya**: What triggers it: a call from the previous step, a job or an event (untuk: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".)
- **Perlu dikonfirmasi**: Apakah diperbolehkan memilih lebih dari satu atau bahkan ketiga jenis dokumen lampiran sekaligus dalam satu pengajuan cuti khusus?
- **Perlu dikonfirmasi**: Apakah ada kondisi default jika jenis cuti khusus dipilih tetapi tidak ada opsi dokumen pendukung yang dicentang?
- **Perlu dikonfirmasi**: Apakah informasi rekan yang cuti bersamaan hanya perlu ditampilkan kepada Atasan pada layar Tinjau Permintaan Cuti (LV-002), atau juga ditampilkan kepada Karyawan saat mengajukan?
- **Perlu dikonfirmasi**: Apakah format file dan batas ukuran maksimal dokumen surat dokter ditentukan secara spesifik oleh aturan bisnis?
- **Perlu dikonfirmasi**: Apakah permohonan cuti memiliki batas waktu khusus hingga semua lampiran selesai diunggah sebelum dapat masuk ke antrean 'Tinjau permintaan cuti'?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan memiliki batasan format tertentu (misalnya PDF/PNG/JPG) dan batas ukuran maksimum?
- **Perlu dikonfirmasi**: Bagaimana perilaku sistem jika karyawan ingin mengganti berkas surat keterangan yang sudah sempat diunggah sebelum pengajuan diproses oleh atasan?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara wajib memiliki format tertentu (misalnya PDF/JPG) dan batasan ukuran maksimum file?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti dapat diajukan tanpa mengunggah undangan acara terlebih dahulu jika opsi lampiran acara keluarga dipilih?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5, S6 | S8 | S17, S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S9 | S17 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S4, S5, S6 | S7, S10 | S18, S20 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S17, S18, S19 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S11, S12, S13, S16 | S21, S22 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12, S13, S14, S16 | S18, S21, S23 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S13, S15, S16 | S21, S24 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti khusus, kolom berkas lampiran, dan status AWAITING_ATTACHMENTS

**CREATE** `backend/migrations/000003_special_leave_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom `leave_type` dengan batasan CHECK ('tahunan', 'khusus') default 'tahunan', kolom flag pemilihan berkas lampiran (`req_doctor_letter`, `req_official_letter`, `req_invitation`), dan kolom tautan URL berkas (`doctor_letter_url`, `official_letter_url`, `family_invitation_url`) pada tabel `leave_requests`. Mengubah batasan CHECK `leave_requests_status_check` agar mengizinkan status baru `AWAITING_ATTACHMENTS` selain 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6, dan C7 serta diagram alur proses, permohonan cuti khusus dapat memerlukan lampiran berkas surat dokter, surat keterangan, atau undangan acara, dan menunggu seluruh dokumen diunggah dalam status 'AWAITING_ATTACHMENTS' sebelum siap ditinjau.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_doctor_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_official_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_invitation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN doctor_letter_url TEXT,
    ADD COLUMN official_letter_url TEXT,
    ADD COLUMN family_invitation_url TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('AWAITING_ATTACHMENTS', 'SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_special_leave_attachments.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Kolom baru leave_type, req_doctor_letter, req_official_letter, req_invitation, doctor_letter_url, official_letter_url, dan family_invitation_url terdefinisi di tabel leave_requests.
- Status 'AWAITING_ATTACHMENTS' berhasil disimpan dan status yang tidak valid ditolak oleh check constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk penambahan cuti khusus dan lampiran berkas

**CREATE** `backend/migrations/000003_special_leave_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Mengembalikan constraint `leave_requests_status_check` ke daftar nilai status awal ('SUBMITTED', 'APPROVED', 'REJECTED') dan menghapus seluruh kolom cuti khusus serta lampiran yang ditambahkan pada tabel `leave_requests`.

**Alasan:** Menyediakan operasi down migration yang bersih untuk membatalkan perubahan migrasi versi 000003.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS family_invitation_url,
    DROP COLUMN IF EXISTS official_letter_url,
    DROP COLUMN IF EXISTS doctor_letter_url,
    DROP COLUMN IF EXISTS req_invitation,
    DROP COLUMN IF EXISTS req_official_letter,
    DROP COLUMN IF EXISTS req_doctor_letter,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel leave_requests kembali ke struktur awal sesuai migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk Create cuti khusus/tahunan, sinkronisasi status lampiran, dan pencatatan trace LV-030

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui method `Create` untuk menyertakan kolom `leave_type`, `req_doctor_letter`, `req_official_letter`, dan `req_invitation`. Tambahkan method `SaveAttachment` untuk menyimpan URL berkas (surat dokter, surat keterangan, atau undangan) pada permohonan berstatus `AWAITING_ATTACHMENTS`, memvalidasi kepemilikan oleh pemohon (`actorID`), mengevaluasi apakah seluruh berkas yang diminta telah lengkap; jika lengkap, transisikan status permintaan ke `SUBMITTED` dan catat event ke `leave_events`. Tambahkan method `RecordScheduleCheck` untuk mencatat eksekusi service task 'Periksa jadwal tim' (LV-030) pada `leave_events` dengan status `SUBMITTED` tanpa mengubah status dokumen sehingga siap ditinjau oleh atasan.

**Alasan:** Menangani penyimpanan data lampiran dan sinkronisasi XOR-OR stack saat semua berkas terpilih selesai diunggah (C4, C5, C6, C7), serta mendokumentasikan transisi status dokumen dan jejak eksekusi task sistem periksa jadwal tim LV-030 (C3) sebelum ditinjau.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, req_doctor_letter, req_official_letter, req_invitation, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`, req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.LeaveType, req.ReqDoctorLetter, req.ReqOfficialLetter, req.ReqInvitation, req.Status, req.CreatedAt).Scan(&created.ID)
		if err != nil { return err }
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil { return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err) }
	return created, nil
}

func (s Store) SaveAttachment(ctx context.Context, id, actorID, docType, url, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var col string
		switch docType {
		case "doctor": col = "doctor_letter_url"
		case "official": col = "official_letter_url"
		case "invitation": col = "family_invitation_url"
		default: return fmt.Errorf("invalid docType: %s", docType)
		}
		tag, err := tx.Exec(ctx, fmt.Sprintf(`UPDATE leave_requests SET %s = $2 WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_ATTACHMENTS'`, col), id, url, actorID)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrConflict }
		var req domain.LeaveRequest
		err = tx.QueryRow(ctx, `SELECT id::text, status, req_doctor_letter, req_official_letter, req_invitation, doctor_letter_url, official_letter_url, family_invitation_url FROM leave_requests WHERE id::text = $1`, id).Scan(&req.ID, &req.Status, &req.ReqDoctorLetter, &req.ReqOfficialLetter, &req.ReqInvitation, &req.DoctorLetterURL, &req.OfficialLetterURL, &req.FamilyInvitationURL)
		if err != nil { return err }
		if (!req.ReqDoctorLetter || req.DoctorLetterURL != nil) && (!req.ReqOfficialLetter || req.OfficialLetterURL != nil) && (!req.ReqInvitation || req.FamilyInvitationURL != nil) {
			req.Status = domain.StatusSubmitted
			if _, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1`, id); err != nil { return err }
		}
		return event(ctx, tx, id, actorID, trace, req.Status, req)
	})
}

func (s Store) RecordScheduleCheck(ctx context.Context, id, actorID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var req domain.LeaveRequest
		err := tx.QueryRow(ctx, `SELECT id::text, status FROM leave_requests WHERE id::text = $1`, id).Scan(&req.ID, &req.Status)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, domain.TraceCheckSchedule, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan record cuti dengan jenis cuti dan status awal yang sesuai ('SUBMITTED' untuk tahunan, 'AWAITING_ATTACHMENTS' untuk khusus).
- Store.SaveAttachment menyimpan tautan berkas lampiran dan mengalihkan status menjadi 'SUBMITTED' hanya ketika semua berkas yang diwajibkan telah terunggah.
- Store.RecordScheduleCheck mencatat event jejak LV-030 dengan status dokumen tetap 'SUBMITTED' agar siap masuk tahap tinjauan atasan.
- Pengunggahan oleh actor selain pemilik pengajuan atau pada status selain 'AWAITING_ATTACHMENTS' mengembalikan ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas LeaveRequest, tipe LeaveType, status AWAITING_ATTACHMENTS, dan trace elemen BPMN

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Definisikan tipe `LeaveType` dengan konstanta `LeaveTypeAnnual` ('tahunan') dan `LeaveTypeSpecial` ('khusus'). Tambahkan status `StatusAwaitingAttachments = "AWAITING_ATTACHMENTS"` serta konstanta trace untuk audit BPMN: `TraceCheckSchedule = "LV-030"`, `TraceDoctorLetter = "LV-011"`, `TraceOfficialLetter = "LV-012"`, dan `TraceInvitation = "LV-013"`. Perbarui struct `LeaveRequest` dengan field `LeaveType LeaveType`, flag lampiran `ReqDoctorLetter bool`, `ReqOfficialLetter bool`, `ReqInvitation bool`, serta URL dokumen `DoctorLetterURL *string`, `OfficialLetterURL *string`, `FamilyInvitationURL *string`. Modifikasi fungsi konstruktor `NewRequest` agar menerima parameter `leaveType`, `reqDoc`, `reqOff`, dan `reqInv`. Evaluasi percabangan: bila `leaveType == LeaveTypeSpecial`, wajibkan minimal satu lampiran dipilih (jika tidak ada lampiran yang dipilih, tolak dengan error) dan tetapkan status awal permohonan ke `StatusAwaitingAttachments`. Jika `leaveType` bukan khusus, tetapkan ke `LeaveTypeAnnual` dan status awal tetap `StatusSubmitted`.

**Alasan:** Sesuai BPMN, pengajuan cuti khusus (C1, GW-LV-JENIS) mengarah ke blok inklusif pemilihan dokumen lampiran (C2, GW-LV-DOK-SPLIT; C4). Permintaan cuti khusus harus berstatus AWAITING_ATTACHMENTS hingga semua berkas diunggah, sedangkan cuti tahunan berstatus SUBMITTED dan langsung memicu pemeriksaan jadwal tim (C3, LV-030).

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	StatusAwaitingAttachments Status = "AWAITING_ATTACHMENTS"
	TraceCheckSchedule               = "LV-030"
	TraceDoctorLetter                = "LV-011"
	TraceOfficialLetter              = "LV-012"
	TraceInvitation                  = "LV-013"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, reqDoc, reqOff, reqInv bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	status := StatusSubmitted
	if leaveType == LeaveTypeSpecial {
		if !reqDoc && !reqOff && !reqInv { return LeaveRequest{}, errors.New("attachment required for special leave") }
		status = StatusAwaitingAttachments
	} else { leaveType = LeaveTypeAnnual }
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		LeaveType: leaveType, ReqDoctorLetter: reqDoc, ReqOfficialLetter: reqOff, ReqInvitation: reqInv, Status: status, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- Fungsi NewRequest menolak pengajuan cuti khusus yang tidak mencentang satupun lampiran dokumen.
- Pengajuan cuti khusus dengan minimal satu pilihan dokumen menghasilkan LeaveRequest dengan status StatusAwaitingAttachments.
- Pengajuan cuti tahunan menghasilkan status StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Submit, guard Review terhadap lampiran terbuka, picu automasi LV-030, dan sediakan usecase upload dokumen

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct `SubmitInput` agar memuat field `LeaveType string`, `ReqDoctorLetter bool`, `ReqOfficialLetter bool`, dan `ReqInvitation bool`. Pada method `Submit`, panggil `domain.NewRequest` dengan nilai-nilai tersebut. Jika pengajuan bertipe `LeaveTypeAnnual`, picu eksekusi automasi service task LV-030 secara langsung melalui pemanggilan `s.Store.RecordScheduleCheck(ctx, created.ID, req.EmployeeID, domain.TraceCheckSchedule)` untuk memeriksa dan mencatat trace jadwal tim tanpa membatalkan pengajuan. Pada method `Review`, periksa status permohonan; tolak peninjauan jika status masih `StatusAwaitingAttachments` (berkas lampiran belum lengkap). Tambahkan fungsi use case `UploadDoctorLetter`, `UploadOfficialLetter`, dan `UploadEventInvitation` yang memanggil `s.Store.SaveAttachment` dengan docType dan trace BPMN masing-masing (`TraceDoctorLetter`, `TraceOfficialLetter`, `TraceInvitation`).

**Alasan:** Automasi LV-030 (Periksa jadwal tim) dipicu saat pengajuan cuti tahunan berhasil dibuat sebelum masuk ke peninjauan. Guard pada langkah LV-002 mencegah atasan meninjau permintaan cuti khusus yang masih berada di blok multi-choice/menunggu berkas lampiran diunggah oleh karyawan.

```go
type SubmitInput struct {
	StartDate         string `json:"start_date"`
	EndDate           string `json:"end_date"`
	Reason            string `json:"reason"`
	LeaveType         string `json:"leave_type"`
	ReqDoctorLetter   bool   `json:"req_doctor_letter"`
	ReqOfficialLetter bool   `json:"req_official_letter"`
	ReqInvitation     bool   `json:"req_invitation"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.LeaveType), in.ReqDoctorLetter, in.ReqOfficialLetter, in.ReqInvitation, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	if created.LeaveType == domain.LeaveTypeAnnual {
		_ = s.Store.RecordScheduleCheck(ctx, created.ID, actor.ID, domain.TraceCheckSchedule)
	}
	return created, nil
}

func (s Service) UploadDoctorLetter(ctx context.Context, actorID, id, fileURL string) error {
	return s.Store.SaveAttachment(ctx, id, actorID, "doctor", fileURL, domain.TraceDoctorLetter)
}
func (s Service) UploadOfficialLetter(ctx context.Context, actorID, id, fileURL string) error {
	return s.Store.SaveAttachment(ctx, id, actorID, "official", fileURL, domain.TraceOfficialLetter)
}
func (s Service) UploadEventInvitation(ctx context.Context, actorID, id, fileURL string) error {
	return s.Store.SaveAttachment(ctx, id, actorID, "invitation", fileURL, domain.TraceInvitation)
}
```

**Kriteria penerimaan:**

- Method Submit memicu RecordScheduleCheck saat jenis cuti yang diajukan adalah tahunan.
- Method Review menolak permintaan yang statusnya masih StatusAwaitingAttachments.
- Setiap fungsi Upload mengarahkan penyimpanan berkas ke Store.SaveAttachment dengan jenis berkas dan trace yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Daftarkan rute endpoint unggah berkas lampiran dan proses payload pengajuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui handler pendaftaran rute `Register` dengan menambahkan 3 endpoint baru: `POST /api/v1/leave-requests/{id}/doctor-letter`, `POST /api/v1/leave-requests/{id}/official-letter`, dan `POST /api/v1/leave-requests/{id}/invitation`. Implementasikan method handler `uploadDoctorLetter`, `uploadOfficialLetter`, dan `uploadInvitation`. Setiap handler membaca JSON body `{"file_url": "..."}`, memvalidasi string tidak kosong (jika kosong kembalikan HTTP 400 Bad Request via `domain.ErrInvalidDates`), mengekstrak actor dari header `X-Actor-Id`, memanggil method service yang bersesuaian, dan mengembalikan HTTP 200 dengan payload `{"data": {"message": "uploaded"}}`. Pastikan pula handler `submit` menerima dan mendecode field jenis cuti dan pilihan lampiran dari payload request.

**Alasan:** Menyediakan antarmuka HTTP REST API untuk setiap aktivitas upload berkas lampiran (LV-011, LV-012, LV-013) bagi karyawan sesuai diagram proses serta memperbarui payload pengajuan cuti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-letter", h.uploadDoctorLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/invitation", h.uploadInvitation)
}

type uploadInput struct { FileURL string `json:"file_url"` }

func (h Handler) uploadDoctorLetter(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) || strings.TrimSpace(in.FileURL) == "" { fail(w, r, domain.ErrInvalidDates); return }
	if err := h.Service.UploadDoctorLetter(r.Context(), actor(r), r.PathValue("id"), in.FileURL); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]any{"message": "uploaded"}})
}
// uploadOfficialLetter dan uploadInvitation mengikuti pola yang sama dengan memanggil h.Service.UploadOfficialLetter dan h.Service.UploadEventInvitation
```

**Kriteria penerimaan:**

- Request POST ke /api/v1/leave-requests/{id}/doctor-letter dengan file_url valid mengembalikan status 200 OK.
- Request upload dengan file_url kosong mengembalikan status 400 Bad Request.
- Endpoint POST /api/v1/leave-requests menerima parameter leave_type dan opsi lampiran.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui interface data LeaveRequest dan fungsi klien API untuk upload berkas serta jadwal rekan

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui `LeaveRequestInput` dengan field `leave_type?: 'tahunan' | 'khusus'`, `req_doctor_letter?: boolean`, `req_official_letter?: boolean`, dan `req_invitation?: boolean`. Perbarui tipe `LeaveRequest` dengan menyertakan status `AWAITING_ATTACHMENTS`, `leave_type`, `doctor_letter_url`, `official_letter_url`, `family_invitation_url`, dan `conflicts?: Array<{employee_name: string; start_date: string; end_date: string}>`. Buat fungsi helper klien: `uploadDoctorLetter(actorId, id, fileUrl)`, `uploadOfficialLetter(actorId, id, fileUrl)`, dan `uploadEventInvitation(actorId, id, fileUrl)` yang mengirim request HTTP POST ke endpoint lampiran yang bersesuaian.

**Alasan:** Menghubungkan antarmuka pengguna frontend dengan endpoint baru backend untuk pengajuan jenis cuti, unggah dokumen cuti khusus, dan penayangan bentrok jadwal tim (LV-030).

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  req_doctor_letter?: boolean;
  req_official_letter?: boolean;
  req_invitation?: boolean;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  status: 'AWAITING_ATTACHMENTS' | 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  doctor_letter_url?: string;
  official_letter_url?: string;
  family_invitation_url?: string;
  conflicts?: Array<{ employee_name: string; start_date: string; end_date: string }>;
  created_at: string;
}

export function uploadDoctorLetter(actorId: string, id: string, fileUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/doctor-letter`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
export function uploadOfficialLetter(actorId: string, id: string, fileUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/official-letter`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
export function uploadEventInvitation(actorId: string, id: string, fileUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/invitation`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
```

**Kriteria penerimaan:**

- Fungsi uploadDoctorLetter, uploadOfficialLetter, dan uploadEventInvitation melakukan request POST ke path endpoint yang tepat dengan payload file_url.
- Interface LeaveRequest mendukung status AWAITING_ATTACHMENTS dan array conflicts.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan opsi jenis cuti dan pilihan lampiran pada formulir pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm agar menampilkan pilihan jenis cuti ('tahunan' atau 'khusus') menggunakan input radio/select. Ketika 'khusus' dipilih, tampilkan pilihan checkbox untuk lampiran yang dibutuhkan (surat dokter, surat keterangan, undangan acara). Validasi pada saat submit bahwa jika jenis 'khusus' dipilih, minimal satu pilihan lampiran harus dicentang; jika tidak, tampilkan pesan error 'Pilih minimal satu jenis lampiran untuk cuti khusus.' dan batalkan pengiriman data. Kirimkan nilai 'leave_type', 'req_doctor_letter', 'req_official_letter', dan 'req_invitation' ke pemanggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan BPMN GW-LV-JENIS (C1) dan GW-LV-DOK-SPLIT (C4), pengajuan cuti dapat berupa cuti tahunan atau khusus, di mana cuti khusus membutuhkan satu atau lebih berkas lampiran pendukung.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [reqDoctor, setReqDoctor] = useState(false);
const [reqOfficial, setReqOfficial] = useState(false);
const [reqInvitation, setReqInvitation] = useState(false);

// Di dalam handler submit():
if (leaveType === 'khusus' && !reqDoctor && !reqOfficial && !reqInvitation) {
  setError('Pilih minimal satu jenis lampiran untuk cuti khusus.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  leave_type: leaveType,
  req_doctor_letter: reqDoctor,
  req_official_letter: reqOfficial,
  req_invitation: reqInvitation,
});
```

**Kriteria penerimaan:**

- Formulir menampilkan opsi pemilihan jenis cuti 'Tahunan' dan 'Khusus'.
- Pilihan checkbox lampiran hanya muncul ketika jenis cuti 'Khusus' dipilih.
- Submit cuti khusus tanpa mencentang lampiran menampilkan pesan error validasi dan tidak memanggil API.
- Submit berhasil mengirimkan payload jenis cuti dan pilihan lampiran yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Tampilkan bagian unggah lampiran untuk permohonan berstatus AWAITING_ATTACHMENTS

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6

Perbarui LeaveWorkspace untuk memeriksa apakah karyawan memiliki permohonan dengan status 'AWAITING_ATTACHMENTS'. Jika ada, tampilkan kartu kerja 'Lengkapi Lampiran Cuti Khusus' yang merender formulir pengunggahan dokumen yang masih belum diunggah (DoctorLetterUploadForm untuk surat dokter jika diminta dan belum ada URL, OfficialLetterUploadForm untuk surat keterangan jika diminta dan belum ada URL, dan UploadInvitationDialog untuk undangan acara jika diminta dan belum ada URL). Saat pengunggahan berhasil (onSuccess), panggil reload() untuk memperbarui daftar data.

**Alasan:** Sesuai BPMN stack XOR-OR, setelah mengajukan cuti khusus berstatus menunggu lampiran, antarmuka karyawan harus menyediakan akses langsung untuk mengunggah dokumen yang diperlukan.

```tsx
{requests.filter(r => r.employeeId === actorId && r.status === 'AWAITING_ATTACHMENTS').map(req => (
  <section key={req.id} className="leave-card leave-workspace__pending-attachments">
    <h3>Lengkapi Lampiran Cuti Khusus</h3>
    <p className="leave-muted">{formatRange(req.startDate, req.endDate)}: {req.reason}</p>
    {req.req_doctor_letter && !req.doctor_letter_url && (
      <DoctorLetterUploadForm actorId={actorId} requestId={req.id} onSuccess={reload} />
    )}
    {req.req_official_letter && !req.official_letter_url && (
      <OfficialLetterUploadForm actorId={actorId} requestId={req.id} onSuccess={reload} />
    )}
    {req.req_invitation && !req.family_invitation_url && (
      <UploadInvitationDialog actorId={actorId} requestId={req.id} onSuccess={reload} />
    )}
  </section>
))}
```

**Kriteria penerimaan:**

- Permohonan berstatus AWAITING_ATTACHMENTS menampilkan antarmuka/form pengunggahan berkas yang sesuai.
- Formulir unggah yang ditampilkan hanya yang relevan dengan dokumen yang diminta dan belum diunggah.
- Setelah dokumen diunggah, antarmuka memicu reload data permohonan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan informasi jadwal rekan kerja yang bersamaan pada peninjauan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Modifikasi subkomponen ReviewItem di dalam LeaveReviewPanel untuk memeriksa keberadaan properti `request.conflicts`. Jika ada rekan satu tim yang sedang cuti di rentang tanggal yang sama (hasil dari automated service task LV-030 'Periksa jadwal tim'), tampilkan daftar nama dan tanggal cuti mereka dengan peringatan visual tanpa menonaktifkan tombol persetujuan atau penolakan atasan.

**Alasan:** Sesuai catatan tugas LV-030, sistem menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama tanpa menolak pengajuan atau memblokir keputusan atasan.

```tsx
<div>
  <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.conflicts && request.conflicts.length > 0 && (
    <div className="leave-review__conflict" style={{ color: 'var(--color-pending)', fontSize: '0.875rem' }}>
      <strong>Perhatian:</strong> Rekan tim cuti di rentang yang sama:
      <ul>
        {request.conflicts.map((c, i) => (
          <li key={i}>{c.employee_name} ({formatRange(c.start_date, c.end_date)})</li>
        ))}
      </ul>
    </div>
  )}
</div>
```

**Kriteria penerimaan:**

- Daftar cuti rekan yang bersamaan ditampilkan pada item tinjauan atasan jika `conflicts` tidak kosong.
- Tombol Setujui dan Tolak tetap aktif dan dapat ditekan oleh atasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Buat komponen formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/doctor-letter-upload-form.tsx` · `DoctorLetterUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen React DoctorLetterUploadForm untuk tugas LV-011 'Unggah surat dokter'. Komponen menerima props `actorId`, `requestId`, dan `onSuccess`. Formulir meminta input teks URL berkas surat dokter, menangani validasi string tidak kosong, memanggil fungsi API `uploadDoctorLetter`, menampilkan loading state saat pengiriman, menampilkan pesan galat jika terjadi kesalahan, dan memanggil `onSuccess` saat unggah berhasil.

**Alasan:** Menyediakan antarmuka bagi karyawan untuk menyelesaikan user task LV-011 pada alur cuti khusus.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadDoctorLetter, APIError } from '@/lib/api';

interface DoctorLetterUploadFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function DoctorLetterUploadForm({ actorId, requestId, onSuccess }: DoctorLetterUploadFormProps) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadDoctorLetter(actorId, requestId, url.trim());
      setUrl('');
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat dokter.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <div className="leave-upload__group">
        <label htmlFor={`doc-letter-${requestId}`}>Tautan Surat Dokter</label>
        <input id={`doc-letter-${requestId}`} type="text" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </div>
      {error && <p role="alert" className="leave-error">{error}</p>      }
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Surat Dokter'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen DoctorLetterUploadForm merender input URL dengan label yang sesuai.
- Memanggil fungsi uploadDoctorLetter dengan argumen actorId, requestId, dan fileUrl.
- Menampilkan pesan error saat API gagal dan memanggil callback onSuccess saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui kamus STATUS_LABEL dengan label status AWAITING_ATTACHMENTS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui pemetaan kamus STATUS_LABEL di frontend/features/leave/status.ts dengan menambahkan entri untuk nilai status baru 'AWAITING_ATTACHMENTS' dengan label teks Bahasa Indonesia 'Menunggu Lampiran'.

**Alasan:** Memastikan seluruh tampilan antarmuka yang menampilkan status permohonan cuti dapat menampilkan teks label status yang ramah pengguna saat berada dalam status tunggu lampiran berkas.

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  AWAITING_ATTACHMENTS: "Menunggu Lampiran",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- Kamus STATUS_LABEL memiliki key AWAITING_ATTACHMENTS dengan nilai 'Menunggu Lampiran'.
- Komponen yang menggunakan STATUS_LABEL menampilkan label 'Menunggu Lampiran' untuk permohonan terkait.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tampilkan jenis cuti dan tautan berkas lampiran pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tabel LeaveList pada kolom status dan catatan untuk menampilkan label jenis cuti ('Khusus' jika r.leave_type === 'khusus') serta tautan berkas dokumen pendukung yang telah diunggah (surat dokter, surat keterangan resmi, dan undangan acara keluarga). Pastikan tautan membuka berkas di tab baru.

**Alasan:** Karyawan dan atasan perlu melihat status kelengkapan data dokumen lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013) di daftar permohonan 'Permintaan saya' / daftar cuti.

```tsx
{requests.map((r) => (
  <tr key={r.id}>
    {showEmployee && <td>{r.employeeName}</td>}
    <td>{formatRange(r.startDate, r.endDate)}</td>
    <td>{r.days}</td>
    <td>
      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] || r.status}</span>
      {r.leave_type === 'khusus' && <small className="leave-muted"><br />Khusus</small>}
    </td>
    <td className="leave-muted">
      {r.reviewNote || "—"}
      {r.doctor_letter_url && <div><a href={r.doctor_letter_url} target="_blank" rel="noreferrer">Surat Dokter</a></div>}
      {r.official_letter_url && <div><a href={r.official_letter_url} target="_blank" rel="noreferrer">Surat Keterangan</a></div>}
      {r.family_invitation_url && <div><a href={r.family_invitation_url} target="_blank" rel="noreferrer">Undangan Acara</a></div>}
    </td>
  </tr>
))}
```

**Kriteria penerimaan:**

- Kolom Status menampilkan label status sesuai STATUS_LABEL dan indikator 'Khusus' untuk cuti khusus.
- Kolom Catatan menampilkan tautan ke dokumen surat dokter, surat keterangan, atau undangan acara jika URL berkas tersedia.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen formulir pengunggahan surat keterangan

**CREATE** `frontend/features/leave/official-letter-upload-form.tsx` · `OfficialLetterUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen React OfficialLetterUploadForm untuk tugas LV-012 'Unggah surat keterangan'. Menerima props `actorId`, `requestId`, dan `onSuccess`. Komponen menyediakan input teks URL dokumen surat keterangan dinas/urusan resmi, memanggil fungsi API `uploadOfficialLetter`, menampilkan indikator proses kirim, menangani pesan galat, dan memanggil `onSuccess` ketika berkas berhasil tersimpan.

**Alasan:** Menyediakan antarmuka bagi karyawan untuk menyelesaikan user task LV-012 pada alur cuti khusus urusan resmi.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadOfficialLetter, APIError } from '@/lib/api';

interface OfficialLetterUploadFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function OfficialLetterUploadForm({ actorId, requestId, onSuccess }: OfficialLetterUploadFormProps) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadOfficialLetter(actorId, requestId, url.trim());
      setUrl('');
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat keterangan.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <div className="leave-upload__group">
        <label htmlFor={`off-letter-${requestId}`}>Tautan Surat Keterangan</label>
        <input id={`off-letter-${requestId}`} type="text" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </div>
      {error && <p role="alert" className="leave-error">{error}</p>      }
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Surat Keterangan'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen OfficialLetterUploadForm merender input URL surat keterangan.
- Memanggil API uploadOfficialLetter dengan benar.
- Menangani loading state, validasi error, dan pemanggilan callback onSuccess.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir pengunggahan undangan acara

**CREATE** `frontend/features/leave/upload-invitation-dialog.tsx` · `UploadInvitationDialog` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir React UploadInvitationDialog untuk tugas LV-013 'Unggah undangan acara'. Komponen menerima props `actorId`, `requestId`, dan `onSuccess`. Komponen merender form input untuk memasukkan tautan undangan acara keluarga, memanggil fungsi API `uploadEventInvitation`, menampilkan penanganan error saat pengiriman gagal, dan mengeksekusi `onSuccess` saat berkas berhasil diunggah.

**Alasan:** Menyediakan antarmuka layar bagi karyawan untuk menyelesaikan user task LV-013.

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadEventInvitation, APIError } from '@/lib/api';

interface UploadInvitationDialogProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function UploadInvitationDialog({ actorId, requestId, onSuccess }: UploadInvitationDialogProps) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await uploadEventInvitation(actorId, requestId, url.trim());
      setUrl('');
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah undangan acara.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <div className="leave-upload__group">
        <label htmlFor={`inv-${requestId}`}>Tautan Undangan Acara</label>
        <input id={`inv-${requestId}`} type="text" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
      </div>
      {error && <p role="alert" className="leave-error">{error}</p>      }
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Undangan Acara'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen UploadInvitationDialog merender form input tautan undangan acara.
- Memanggil client helper uploadEventInvitation dengan actorId, requestId, dan url yang diisi.
- Menampilkan pesan error jika request gagal dan menjalankan onSuccess bila berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan gaya CSS untuk form unggah dokumen dan status menunggu lampiran

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S11, S12, S13, S14, S15

Tambahkan styling kelas `.leave-upload`, `.leave-upload__group`, input teks, dan badge status `.leave-status--awaiting_attachments` di berkas frontend/features/leave/leave.css. Gunakan token variabel CSS yang sudah tersedia di frontend/app/globals.css (`--color-pending`, `--color-pending-bg`, `--space`, `--radius`, `--color-line`). Styling ini mencakup form untuk surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013).

**Alasan:** Menjaga konsistensi antarmuka pengguna pada komponen form unggah dokumen LV-011, LV-012, LV-013 dan status badge antarmuka sesuai tema desain yang ada.

```css
.leave-upload {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 12px;
}
.leave-upload__group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.leave-upload__group input[type="text"] {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}
.leave-status--awaiting_attachments {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Kelas `.leave-upload` dan turunannya memiliki jarak, batas form, dan padding yang serasi.
- Badge `.leave-status--awaiting_attachments` memiliki warna teks dan latar belakang sesuai token pending (`--color-pending` dan `--color-pending-bg`).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Perbarui unit test domain LeaveRequest untuk jenis cuti khusus dan kombinasi lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Perbarui pemanggilan TestNewRequestCountsDaysInclusive dan tambahkan pengujian untuk percabangan cuti khusus (GW-LV-JENIS dan GW-LV-DOK-SPLIT). Verifikasi bahwa permohonan jenis 'khusus' memerlukan minimal satu lampiran (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga) dan menetapkan status awal StatusAwaitingAttachments, sedangkan tanpa lampiran menghasilkan error. Pastikan pembuatan jenis cuti tahunan menghasilkan status StatusSubmitted.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4 serta perubahan fungsi domain.NewRequest untuk mendukung percabangan jenis cuti dan multi-choice dokumen.

```go
func TestNewRequestSpecialLeave(t *testing.T) {
	// Cuti khusus dengan satu lampiran valid
	got, err := NewRequest(rina, day(17), day(19), "Sakit keras", LeaveTypeSpecial, true, false, false, now)
	if err != nil || got.Status != StatusAwaitingAttachments || !got.ReqDoctorLetter {
		t.Fatalf("want AWAITING_ATTACHMENTS with doctor letter, got %+v (err: %v)", got, err)
	}
	// Cuti khusus tanpa opsi lampiran harus ditolak
	_, err = NewRequest(rina, day(17), day(19), "Tanpa bukti", LeaveTypeSpecial, false, false, false, now)
	if err == nil {
		t.Fatal("want error for special leave without attachments, got nil")
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestSpecialLeave memverifikasi status StatusAwaitingAttachments saat jenis cuti khusus dipilih dengan minimal satu dokumen.
- TestNewRequestSpecialLeave memverifikasi error ketika jenis cuti khusus diajukan tanpa dokumen sama sekali.
- Semua pengujian unit domain lolos dieksekusi dengan `go test ./backend/internal/leave/domain/...`.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui service test untuk submit cuti khusus, trace jadwal tim, dan upload lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S16

Sesuaikan pengujian TestSubmitStoresTheRequestWithItsTrace yang ada agar menyuplai field baru pada SubmitInput (LeaveType default 'tahunan'). Tambahkan pengujian TestSubmitSpecialLeaveWithAttachments untuk memverifikasi alur cuti khusus, TestReviewRecordsTheBranchTask untuk mengecek alur peninjauan jadwal tim otomatis (LV-030) tanpa menolak pengajuan, serta TestUploadOfficialLetter untuk memverifikasi transisi status dan pencatatan jejak saat dokumen diunggah.

**Alasan:** Memastikan layer application service menangani aliran backward compatibility submit cuti tahunan, submit cuti khusus, dan alur upload surat keterangan resmi sesuai keputusan C1, C3, C4, dan C6.

```go
func TestUploadOfficialLetter(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas", LeaveType: "khusus", ReqOfficialLetter: true}
	req, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil || req.Status != domain.StatusAwaitingAttachments {
		t.Fatalf("submit special leave failed: %v", err)
	}
	err = svc.UploadOfficialLetter(context.Background(), "e-rina", req.ID, "https://example.com/doc.pdf")
	if err != nil {
		t.Fatalf("upload official letter failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian service Submit untuk cuti tahunan tetap mencatat trace TraceSubmit dan status StatusSubmitted.
- Pengujian service Submit untuk cuti khusus menghasilkan status StatusAwaitingAttachments.
- UploadOfficialLetter berhasil memperbarui dokumen dan mencatat event trace TraceOfficialLetter (LV-012).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S19. Perbarui unit test LeaveRequestForm untuk pemilihan jenis cuti dan checkbox lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Perbarui pengujian LeaveRequestForm untuk memverifikasi interaksi pemilihan radio/select jenis cuti ('Tahunan' vs 'Khusus'). Verifikasi bahwa ketika 'Khusus' dipilih, opsi checkbox lampiran (surat dokter, surat keterangan, undangan acara) ditampilkan. Uji validasi di mana pengajuan cuti khusus tanpa memilih lampiran memunculkan pesan error, dan pengujian saat opsi dicentang mengirimkan nilai yang sesuai ke submitLeaveRequest.

**Alasan:** Memenuhi checklist test.branches dan test.ui pada C1 dan C4 untuk memastikan form UI menangani jenis cuti khusus dan opsi dokumen pendukung.

```tsx
it("validates that at least one attachment is chosen for special leave", async () => {
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Kondisi darurat");
  await user.click(screen.getByLabelText("Khusus"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu jenis lampiran untuk cuti khusus.");
});
```

**Kriteria penerimaan:**

- Test memastikan form menampilkan pesan error ketika jenis 'Khusus' dipilih tanpa mencentang lampiran.
- Test memverifikasi submitLeaveRequest dipanggil dengan payload leave_type 'khusus' dan flag req_* yang sesuai saat opsi dicentang.
- Vitest menjalankan seluruh pengujian pada leave-request-form.test.tsx tanpa kegagalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Perbarui unit test LeaveReviewPanel untuk menampilkan jadwal bentrok rekan kerja

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Tambahkan skenario pengujian pada LeaveReviewPanel ketika data request memiliki array `conflicts` (jadwal cuti rekan kerja yang bersamaan dari LV-030). Verifikasi bahwa informasi rekan kerja yang sedang cuti di rentang yang sama dirender pada panel peninjauan atasan tanpa memblokir tombol Setujui atau Tolak.

**Alasan:** Memenuhi checklist test.ui pada C3 untuk memverifikasi penampilan rekan tim yang memiliki cuti bersamaan pada komponen panel peninjauan atasan.

```tsx
it("displays conflicting colleague schedules if present", () => {
  const reqWithConflicts: api.LeaveRequest = {
    ...base,
    conflicts: [{ employee_name: "Dimas", start_date: "2026-11-17", end_date: "2026-11-19" }],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithConflicts]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).toBeEnabled();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan peringatan bentrok jadwal rekan kerja bila properti `conflicts` tersedia.
- Tombol persetujuan tetap aktif dan dapat ditekan oleh atasan meskipun terdapat bentrok jadwal.
- Pengujian lolos saat dijalankan dengan `pnpm test leave-review-panel`.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Tambah handler tests untuk endpoint HTTP upload lampiran cuti khusus

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit tests pada handler_test.go untuk endpoint POST `/api/v1/leave-requests/{id}/doctor-letter`, `/api/v1/leave-requests/{id}/official-letter`, dan `/api/v1/leave-requests/{id}/invitation`. Pastikan pengujian mencakup verifikasi respons HTTP 200 saat file URL valid, penolakan HTTP 400 jika payload file_url kosong, dan penolakan jika pengguna tidak terotorisasi.

**Alasan:** Sesuai keputusan analis pada C5, C6, dan C7 untuk menguji alur pemanggilan endpoint HTTP, validasi masukan, otorisasi aktor, dan penanganan status respons.

```go
func TestUploadDoctorLetterEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Buat permohonan dengan status AWAITING_ATTACHMENTS
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusAwaitingAttachments, ReqDoctorLetter: true}
	store.Saved["r1"] = req

	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/doctor-letter", "e-rina", `{"file_url":"https://doc.com/surat.pdf"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["message"] != "uploaded" {
		t.Fatalf("want 200 uploaded, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/doctor-letter mengembalikan status 200 saat data valid.
- Endpoint POST /api/v1/leave-requests/{id}/official-letter mengembalikan status 200 saat data valid.
- Endpoint POST /api/v1/leave-requests/{id}/invitation mengembalikan status 200 saat data valid.
- Semua pengujian handler lolos dieksekusi dengan `go test ./backend/internal/leave/adapter/http/...`.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat unit test komponen DoctorLetterUploadForm

**CREATE** `frontend/features/leave/doctor-letter-upload-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat berkas unit test baru untuk menguji komponen DoctorLetterUploadForm. Tes mencakup input URL dokumen surat dokter, tombol submit, pemanggilan API `uploadDoctorLetter`, pemanggilan callback `onSuccess`, serta penampilan pesan error ketika terjadi kegagalan pemanggilan API.

**Alasan:** Sesuai keputusan analis pada C5 untuk menyediakan pengujian komponen antarmuka unggah surat dokter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorLetterUploadForm } from "./doctor-letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("DoctorLetterUploadForm", () => {
  it("submits doctor letter URL and triggers onSuccess", async () => {
    const spy = vi.spyOn(api, "uploadDoctorLetter").mockResolvedValue();
    const onSuccess = vi.fn();
    render(<DoctorLetterUploadForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Tautan Surat Dokter/), "https://example.com/letter.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Dokter/ }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/letter.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- DoctorLetterUploadForm berhasil memanggil uploadDoctorLetter dengan argumen actorId, requestId, dan url yang dimasukkan.
- Callback onSuccess dipanggil setelah upload sukses.
- Pesan error ditampilkan di layar ketika uploadDoctorLetter menolak (reject).

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Buat unit test komponen OfficialLetterUploadForm

**CREATE** `frontend/features/leave/official-letter-upload-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat berkas unit test baru untuk menguji OfficialLetterUploadForm. Uji komponen dalam merender field input tautan surat keterangan resmi, memanggil `uploadOfficialLetter`, memicu callback `onSuccess`, dan merespons kondisi error jaringan/API.

**Alasan:** Sesuai keputusan analis pada C6 untuk menguji formulir pengunggahan surat keterangan urusan resmi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialLetterUploadForm } from "./official-letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("OfficialLetterUploadForm", () => {
  it("submits official letter URL successfully", async () => {
    const spy = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue();
    const onSuccess = vi.fn();
    render(<OfficialLetterUploadForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Tautan Surat Keterangan/), "https://example.com/official.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Keterangan/ }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/official.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- OfficialLetterUploadForm memanggil uploadOfficialLetter dengan parameter yang tepat.
- Callback onSuccess dipanggil saat pengunggahan sukses.
- Pengujian berjalan sukses dengan Vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S24. Buat unit test komponen UploadInvitationDialog

**CREATE** `frontend/features/leave/upload-invitation-dialog.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat berkas unit test baru untuk memvalidasi interaksi komponen UploadInvitationDialog, meliputi pengisian URL berkas undangan acara, pemanggilan API `uploadEventInvitation`, penanganan error, dan pemanggilan callback onSuccess.

**Alasan:** Sesuai keputusan analis pada C7 untuk komponen pengunggahan undangan acara keluarga.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadInvitationDialog } from "./upload-invitation-dialog";

afterEach(() => vi.restoreAllMocks());

describe("UploadInvitationDialog", () => {
  it("submits invitation URL successfully", async () => {
    const spy = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue();
    const onSuccess = vi.fn();
    render(<UploadInvitationDialog actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Tautan Undangan Acara/), "https://example.com/invitation.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Undangan Acara/ }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/invitation.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- UploadInvitationDialog mengirimkan tautan undangan dengan memanggil uploadEventInvitation.
- Komponen merespons status submit dengan memanggil onSuccess.
- Pesan kesalahan ditampilkan jika API mengembalikan respons gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: belum ditangani
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Pemeriksaan jadwal tim membaca data dari tabel cuti yang sudah ada (tabel leave_requests dengan status APPROVED) tanpa perlu membuat tabel atau kolom penyimpanan baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S18)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S17, S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S18)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S18, S21)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S24)

## Asumsi

- Jenis cuti default diasumsikan 'tahunan' jika tidak ditentukan secara eksplisit, sesuai spesifikasi default gateway GW-LV-JENIS.
- Penyimpanan kolom jenis cuti ke database dan penanganan upload dokumen pada stack GW-LV-DOK-SPLIT ditangani oleh rencana kerja/perubahan terpisah (C2-C7).
- Pemilihan jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ditentukan saat pengajuan cuti khusus atau dievaluasi dari data pengajuan.
- Bila jenis cuti adalah khusus, setidaknya satu dari ketiga opsi lampiran harus bernilai true untuk masuk ke percabangan inklusif.
- Daftar rekan kerja yang cutinya sudah disetujui pada tanggal yang sama dievaluasi langsung dari data leave_requests dengan status APPROVED pada rentang tanggal terkait.
- Jika jenis cuti adalah 'Tahunan', pemohon tidak perlu memilih lampiran dokumen dan pengajuan langsung berlanjut ke pemeriksaan jadwal tim.
- Dokumen yang diunggah pada masing-masing user task anak (LV-011, LV-012, LV-013) akan ditangani oleh implementasi task masing-masing pada perubahan C5, C6, dan C7.
- Unggahan surat dokter dilakukan setelah permohonan cuti khusus dibuat dan menghasilkan ID permintaan cuti.
- File disimpan sebagai URL atau path rujukan pada baris data permintaan cuti terkait.
- Format dokumen surat keterangan yang diunggah disimpan dalam format URL/path berkas setelah diproses atau disimpan ke storage.
- Tugas LV-012 hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti yang bersangkutan sebelum permintaan ditinjau atasan.
- Format file yang diunggah dapat berupa berkas dokumen/gambar dengan batas ukuran wajar yang disimpan di penyimpanan berkas aplikasi.
- Tugas LV-013 dilakukan oleh karyawan pemilik pengajuan cuti sebelum permohonan diteruskan untuk ditinjau oleh atasan.

## Risiko

- Apakah pengajuan cuti khusus yang tidak memilih satu pun lampiran diizinkan langsung beralih ke status SUBMITTED tanpa melalui AWAITING_ATTACHMENTS?
- BPMN tidak mendefinisikan batas waktu (timeout/deadline) pengunggahan lampiran jika karyawan menunda atau tidak pernah mengunggah dokumen pada status AWAITING_ATTACHMENTS. Perlu klarifikasi apakah diperlukan mekanisme pembatalan otomatis (auto-cancel).
- Pemeriksaan jadwal tim (LV-030) pada catatan hanya menampilkan rekan yang cutinya disetujui di tanggal yang sama; implementasi tidak boleh memblokir atau menolak pengajuan meskipun ditemukan rekan yang cuti bersamaan.
- Format validasi URL dokumen pendukung pada frontend diasumsikan berupa string tautan HTTP/HTTPS, perlu dipastikan apakah di masa mendatang dibutuhkan pengunggahan file biner multi-part (multipart/form-data).
- Jika batas waktu pengunggahan dokumen lampiran tidak ditentukan pada diagram BPMN, pengajuan cuti khusus dapat berada dalam status AWAITING_ATTACHMENTS tanpa batas waktu (stale request).
- Jika data konflik jadwal tidak dimuat secara konsisten pada endpoint GET/detail permintaan cuti, panel peninjauan atasan tidak akan dapat menampilkan jadwal rekan kerja yang bentrok.
- Pengguna cuti khusus yang tidak menyelesaikan pengunggahan lampiran dapat membuat permohonan tertahan di status AWAITING_ATTACHMENTS tanpa mekanisme kedaluwarsa atau pembatalan.

## Temuan reviewer lain

- **medium** (S3, S5, S6, S7, S10): Pada langkah S5 dan S10, field conflicts diasumsikan muncul pada objek LeaveRequest dan dikirimkan ke frontend, namun langkah S3 dan S6 tidak mendefinisikan kueri atau mapping response detail request untuk memuat daftar konflik cuti rekan kerja tersebut ke handler atau DTO.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- item: a usecase step cannot address this checklist item (`api.trigger`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDoctorLetter`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 210436 tokens · 234 s
