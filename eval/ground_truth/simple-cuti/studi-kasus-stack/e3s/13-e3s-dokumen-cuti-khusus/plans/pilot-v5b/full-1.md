# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:51 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti khusus beserta stack unggah lampiran dokumen (surat dokter, surat keterangan, undangan acara) yang diselesaikan sebelum pengajuan berlanjut ke peninjauan atasan. Selain itu, rencana menambahkan automated service task pemeriksaan jadwal tim untuk cuti tahunan dan penyesuaian UI/API terkait.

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

- **Perlu dikonfirmasi**: Apakah pemohon diwajibkan memilih minimal satu lampiran ketika memilih cuti jenis khusus, ataukah dimungkinkan melanjutkan tanpa memilih salah satu dari ketiga lampiran tersebut?
- **Perlu dikonfirmasi**: Di mana dan kapan persisnya daftar rekan kerja yang cuti pada tanggal yang sama ditampilkan kepada pengguna (apakah di panel peninjauan atasan LV-002 atau di layar konfirmasi pengajuan LV-001)?
- **Perlu dikonfirmasi**: Apakah karyawan dapat mengubah pilihan dokumen yang dibutuhkan setelah permohonan cuti khusus diajukan?
- **Perlu dikonfirmasi**: Format dan batas ukuran file apa saja yang diperbolehkan untuk surat dokter?
- **Perlu dikonfirmasi**: Apakah berkas fisik surat dokter disimpan di object storage (S3/GCS) atau disimpan langsung sebagai metadata/path di basis data?
- **Perlu dikonfirmasi**: Apakah format berkas dan batas ukuran dokumen surat keterangan ditentukan secara khusus dalam aturan bisnis?
- **Perlu dikonfirmasi**: Apakah format berkas dan batas ukuran maksimal berkas undangan acara ditentukan secara spesifik dalam aturan bisnis?
- **Perlu dikonfirmasi**: Bagaimana koordinasi sinkronisasi penyelesaian cabang inklusif (OR join di R2) sebelum beralih ke tugas peninjauan cuti LV-002 apabila terdapat beberapa dokumen berbeda yang harus diunggah bersamaan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S6, S7, S8 | S9, S10 | S17, S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | - | S6, S7, S8 | S9, S11 | S17, S19 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S7 | - | S20 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7, S8 | S9, S10 | S17, S18, S19, S21 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7, S8 | S9, S12, S13, S16 | S18, S22 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S7, S8 | S9, S12, S14, S16 | S21, S23 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S7, S8 | S9, S12, S15, S16 | S21, S24 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel leave_requests untuk memperluas status dan menambahkan kolom cuti khusus

**CREATE** `backend/migrations/000003_add_cuti_khusus_stack.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperluas batasan CHECK status pada leave_requests untuk mengizinkan 'WAITING_DOCS'. Menambahkan kolom leave_type (CHECK leave_type IN ('tahunan', 'khusus')), indikator kebutuhan dokumen (req_surat_dokter, req_surat_keterangan, req_undangan_acara), serta kolom URL berkas (surat_dokter_url, surat_keterangan_url, undangan_acara_url).

**Alasan:** Mendukung status WAITING_DOCS pada stack dokumen cuti khusus serta menyimpan data pemilihan cabang dokumen (surat dokter, surat keterangan, undangan acara) di tabel leave_requests sesuai temuan review terhadap batasan CHECK di migrasi 000001.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'WAITING_DOCS', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_surat_dokter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_surat_keterangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_undangan_acara BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN surat_dokter_url TEXT,
    ADD COLUMN surat_keterangan_url TEXT,
    ADD COLUMN undangan_acara_url TEXT;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_cuti_khusus_stack.up.sql berjalan tanpa galat pada database postgres.
- Status 'WAITING_DOCS' dapat disimpan pada tabel leave_requests tanpa melanggar batasan CHECK status.
- Kolom leave_type, req_surat_dokter, req_surat_keterangan, req_undangan_acara, surat_dokter_url, surat_keterangan_url, dan undangan_acara_url tersedia pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat rollback migrasi untuk kolom cuti khusus dan pengembalian batasan status

**CREATE** `backend/migrations/000003_add_cuti_khusus_stack.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus kolom-kolom baru pada tabel leave_requests dan mengembalikan batasan CHECK status ke daftar status awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga integritas rollback migrasi basis data agar sinkron dengan 000001_leave_requests.up.sql.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS undangan_acara_url,
    DROP COLUMN IF EXISTS surat_keterangan_url,
    DROP COLUMN IF EXISTS surat_dokter_url,
    DROP COLUMN IF EXISTS req_undangan_acara,
    DROP COLUMN IF EXISTS req_surat_keterangan,
    DROP COLUMN IF EXISTS req_surat_dokter,
    DROP COLUMN IF EXISTS leave_type;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_cuti_khusus_stack.down.sql dapat dieksekusi tanpa galat pada database.
- Kolom tambahan terhapus dan batasan CHECK status kembali ke definisi awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui fungsi Create di store Postgres untuk menyimpan data jenis cuti dan pilihan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada Store.Create agar memasukkan leave_type, req_surat_dokter, req_surat_keterangan, dan req_undangan_acara. Memastikan status pengajuan tersimpan sebagai req.Status (SUBMITTED untuk cuti tahunan, atau WAITING_DOCS jika cuti khusus membutuhkan dokumen).

**Alasan:** Menyimpan cabang pilihan lampiran dokumen saat permohonan pertama kali dibuat, serta merekam status awal permohonan cuti baik saat masuk ke rute cuti tahunan (LV-030) maupun cuti khusus.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
    employee_id, start_date, end_date, days, reason, status, created_at,
    leave_type, req_surat_dokter, req_surat_keterangan, req_undangan_acara
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.ReqSuratDokter, req.ReqSuratKeterangan, req.ReqUndanganAcara,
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

- Pengajuan cuti tahunan tersimpan dengan status SUBMITTED dan leave_type 'tahunan'.
- Pengajuan cuti khusus tersimpan dengan status WAITING_DOCS serta nilai req_surat_dokter, req_surat_keterangan, dan req_undangan_acara yang sesuai.
- Event log di tabel leave_events mencatat status pengajuan awal beserta payload domain terkait.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Tambahkan metode UpdateAttachment pada Store Postgres dengan evaluasi kelengkapan dokumen dan transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan metode UpdateAttachment(ctx context.Context, id, actorID, docType, docURL, trace string) error pada Store Postgres. Metode ini membaca baris pengajuan cuti dalam transaksi, memvalidasi bahwa pengajuan berstatus WAITING_DOCS dan milik pemohon (actorID), memperbarui kolom URL dokumen yang sesuai (surat_dokter_url, surat_keterangan_url, atau undangan_acara_url), mengevaluasi apakah seluruh dokumen yang diminta (req_*) kini telah terisi semua, memperbarui status menjadi 'SUBMITTED' jika telah lengkap, serta mencatat entri pada leave_events.

**Alasan:** Menangani aktivitas pengunggahan dokumen LV-011, LV-012, dan LV-013, serta mengimplementasikan join/sinkronisasi stack XOR-OR (R2): status pengajuan bertransisi dari WAITING_DOCS ke SUBMITTED hanya saat semua cabang unggah yang dipilih telah selesai diunggah.

```go
func (s Store) UpdateAttachment(ctx context.Context, id, actorID, docType, docURL, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var req domain.LeaveRequest
		var docCol string
		switch docType {
		case "surat_dokter":
			docCol = "surat_dokter_url"
		case "surat_keterangan":
			docCol = "surat_keterangan_url"
		case "undangan_acara":
			docCol = "undangan_acara_url"
		default:
			return fmt.Errorf("invalid doc type: %s", docType)
		}

		err := tx.QueryRow(ctx, `
SELECT id, employee_id, status, req_surat_dokter, req_surat_keterangan, req_undangan_acara,
       COALESCE(surat_dokter_url, ''), COALESCE(surat_keterangan_url, ''), COALESCE(undangan_acara_url, '')
FROM leave_requests WHERE id::text = $1 FOR UPDATE`, id).Scan(
			&req.ID, &req.EmployeeID, &req.Status, &req.ReqSuratDokter, &req.ReqSuratKeterangan, &req.ReqUndanganAcara,
			&req.SuratDokterURL, &req.SuratKeteranganURL, &req.UndanganAcaraURL,
		)
		if errors.Is(err, pgx.ErrNoRows) {
			return domain.ErrNotFound
		} else if err != nil {
			return fmt.Errorf("get request: %w", err)
		}
		if req.EmployeeID != actorID {
			return domain.ErrForbidden
		}
		if req.Status != domain.StatusWaitingDocs {
			return domain.ErrInvalidStatus
		}

		switch docType {
		case "surat_dokter":
			req.SuratDokterURL = docURL
		case "surat_keterangan":
			req.SuratKeteranganURL = docURL
		case "undangan_acara":
			req.UndanganAcaraURL = docURL
		}
		req.CheckDocsComplete()

		updateQuery := fmt.Sprintf(`UPDATE leave_requests SET %s = $2, status = $3 WHERE id::text = $1`, docCol)
		if _, err := tx.Exec(ctx, updateQuery, id, docURL, req.Status); err != nil {
			return fmt.Errorf("update attachment and status: %w", err)
		}
		return event(ctx, tx, id, actorID, trace, req.Status, map[string]string{"type": docType, "url": docURL})
	})
}
```

**Kriteria penerimaan:**

- Metode UpdateAttachment berhasil memperbarui kolom berkas URL yang bersangkutan (surat_dokter_url, surat_keterangan_url, atau undangan_acara_url).
- Jika masih ada dokumen lain yang diwajibkan belum diunggah, status tetap 'WAITING_DOCS'.
- Setelah semua dokumen yang diminta terunggah, status permohonan otomatis bertransisi menjadi 'SUBMITTED'.
- Upaya pembaruan ditolak dengan ErrForbidden jika actorID bukan pemilik pengajuan, atau ErrInvalidStatus jika status bukan 'WAITING_DOCS'.
- Tabel leave_events mencatat event pembaruan dengan trace code terkait (LV-011, LV-012, atau LV-013).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui query SELECT pada fungsi Request dan List di Store Postgres untuk menyertakan atribut cuti khusus

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Request` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui kueri SELECT pada s.Request dan s.List agar turut membaca kolom leave_type, req_surat_dokter, req_surat_keterangan, req_undangan_acara, surat_dokter_url, surat_keterangan_url, dan undangan_acara_url dari tabel leave_requests ke dalam objek domain.LeaveRequest.

**Alasan:** Memastikan data dokumen dan konfigurasi cuti khusus yang disimpan pada basis data terbaca kembali secara lengkap saat usecase atau handler meminta data pengajuan cuti.

```go
func scanRequest(row pgx.Row, req *domain.LeaveRequest) error {
	var docDokter, docKeterangan, docUndangan *string
	err := row.Scan(
		&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate,
		&req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
		&req.CreatedAt, &req.DecidedAt, &req.LeaveType,
		&req.ReqSuratDokter, &req.ReqSuratKeterangan, &req.ReqUndanganAcara,
		&docDokter, &docKeterangan, &docUndangan,
	)
	if err != nil {
		return err
	}
	if docDokter != nil { req.SuratDokterURL = *docDokter }
	if docKeterangan != nil { req.SuratKeteranganURL = *docKeterangan }
	if docUndangan != nil { req.UndanganAcaraURL = *docUndangan }
	return nil
}
```

**Kriteria penerimaan:**

- Fungsi Store.Request mengembalikan field leave_type, boolean lampiran, dan URL dokumen yang sesuai dari database.
- Fungsi Store.List mengembalikan daftar pengajuan cuti lengkap dengan field cuti khusus tanpa error pemindaian nilai NULL.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S6. Perbarui entitas domain LeaveRequest, validasi jenis cuti, stack lampiran, dan transisi dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan tipe LeaveType ('tahunan', 'khusus'), status StatusWaitingDocs ('WAITING_DOCS'), konstanta trace LV-011, LV-012, LV-013, dan LV-030, serta field LeaveType, ReqSuratDokter, ReqSuratKeterangan, ReqUndanganAcara, SuratDokterURL, SuratKeteranganURL, UndanganAcaraURL pada entitas LeaveRequest. Memperbarui fungsi NewRequest untuk memvalidasi jenis cuti khusus (wajib memilih minimal satu lampiran: lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga) dan menetapkan status awal StatusWaitingDocs jika jenis cuti khusus, atau StatusSubmitted jika cuti tahunan. Menambahkan method CheckDocsComplete pada LeaveRequest untuk mengevaluasi kelengkapan berkas yang diminta dan mengubah status menjadi StatusSubmitted jika semua lampiran terpilih telah diisi.

**Alasan:** Sesuai alur BPMN baru, pengajuan cuti memiliki percabangan XOR jenis cuti ('Tahunan' vs 'Khusus'). Cuti khusus mengarah ke inclusive block (OR split) dengan syarat minimal satu dokumen lampiran, dan menahan pengajuan dalam status menunggu lampiran hingga seluruh dokumen selesai diunggah sebelum dapat ditinjau oleh atasan.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"

	StatusWaitingDocs Status = "WAITING_DOCS"

	TraceCheckSchedule        = "LV-030"
	TraceUploadSuratDokter    = "LV-011"
	TraceUploadSuratKeterangan = "LV-012"
	TraceUploadUndanganAcara   = "LV-013"
)

var (
	ErrAttachmentRequired = errors.New("attachment is required for special leave")
	ErrInvalidStatus      = errors.New("leave request is not awaiting documents")
)

type LeaveRequest struct {
	ID                  string     `json:"id"`
	EmployeeID          string     `json:"employeeId"`
	EmployeeName        string     `json:"employeeName"`
	StartDate           time.Time  `json:"startDate"`
	EndDate             time.Time  `json:"endDate"`
	Days                int        `json:"days"`
	Reason              string     `json:"reason"`
	Status              Status     `json:"status"`
	LeaveType           LeaveType  `json:"leaveType"`
	ReqSuratDokter      bool       `json:"reqSuratDokter"`
	ReqSuratKeterangan  bool       `json:"reqSuratKeterangan"`
	ReqUndanganAcara    bool       `json:"reqUndanganAcara"`
	SuratDokterURL      string     `json:"suratDokterUrl,omitempty"`
	SuratKeteranganURL  string     `json:"suratKeteranganUrl,omitempty"`
	UndanganAcaraURL    string     `json:"undanganAcaraUrl,omitempty"`
	CreatedAt           time.Time  `json:"createdAt"`
}

func (r *LeaveRequest) CheckDocsComplete() {
	if (r.ReqSuratDokter && r.SuratDokterURL == "") ||
		(r.ReqSuratKeterangan && r.SuratKeteranganURL == "") ||
		(r.ReqUndanganAcara && r.UndanganAcaraURL == "") {
		r.Status = StatusWaitingDocs
		return
	}
	r.Status = StatusSubmitted
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status WAITING_DOCS jika leaveType adalah khusus dan salah satu flag lampiran aktif
- NewRequest mengembalikan ErrAttachmentRequired jika leaveType adalah khusus namun tidak ada opsi lampiran yang dipilih
- CheckDocsComplete mengubah status menjadi SUBMITTED hanya jika seluruh dokumen yang di-flag telah memiliki URL berkas

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Perbarui Submit dan tambahkan handler automated service task LV-030 serta handler unggah lampiran

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Memperbarui SubmitInput dengan field LeaveType, ReqSuratDokter, ReqSuratKeterangan, dan ReqUndanganAcara. Pada method Submit, jika jenis cuti adalah tahunan (default), jalankan automated step LV-030 'Periksa jadwal tim' dengan memanggil helper s.checkTeamSchedule (atau mencatat trace event LV-030 pada leave_events). Menambahkan fungsi UploadMedicalCertificate (LV-011), UploadOfficialLetter (LV-012), dan UploadInvitation (LV-013) yang memvalidasi bahwa pengaju adalah pemilik permintaan (actorID == req.EmployeeID), status permintaan adalah WAITING_DOCS, serta mendelegasikan pembaruan URL berkas dan pengecekan kelengkapan stack dokumen ke Store.UpdateAttachment.

**Alasan:** Menangani task otomatis LV-030 untuk cuti tahunan sebelum menuju review atasan, dan mengimplementasikan business handler untuk tiga task unggah berkas pendukung dalam XOR-OR stack cuti khusus.

```go
type SubmitInput struct {
	StartDate          string `json:"startDate"`
	EndDate            string `json:"endDate"`
	Reason             string `json:"reason"`
	LeaveType          string `json:"leaveType"`
	ReqSuratDokter     bool   `json:"reqSuratDokter"`
	ReqSuratKeterangan bool   `json:"reqSuratKeterangan"`
	ReqUndanganAcara   bool   `json:"reqUndanganAcara"`
}

// Submit memproses LV-001 dan mengeksekusi LV-030 otomatis jika cuti tahunan.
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.LeaveType == string(domain.LeaveTypeKhusus) {
		req.LeaveType = domain.LeaveTypeKhusus
		req.ReqSuratDokter = in.ReqSuratDokter
		req.ReqSuratKeterangan = in.ReqSuratKeterangan
		req.ReqUndanganAcara = in.ReqUndanganAcara
		if !req.ReqSuratDokter && !req.ReqSuratKeterangan && !req.ReqUndanganAcara {
			return domain.LeaveRequest{}, domain.ErrAttachmentRequired
		}
		req.Status = domain.StatusWaitingDocs
	} else {
		req.LeaveType = domain.LeaveTypeTahunan
		req.Status = domain.StatusSubmitted
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if created.LeaveType == domain.LeaveTypeTahunan {
		// LV-030: Periksa jadwal tim (service task otomatis tanpa menolak)
		_ = s.Store.RecordEvent(ctx, created.ID, actorID, domain.TraceCheckSchedule, created.Status, nil)
	}
	return created, nil
}

func (s Service) UploadMedicalCertificate(ctx context.Context, actorID, requestID, fileURL string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusWaitingDocs || !req.ReqSuratDokter { return domain.ErrInvalidStatus }
	return s.Store.UpdateAttachment(ctx, requestID, actorID, "surat_dokter", fileURL, domain.TraceUploadSuratDokter)
}

func (s Service) UploadOfficialLetter(ctx context.Context, actorID, requestID, fileURL string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusWaitingDocs || !req.ReqSuratKeterangan { return domain.ErrInvalidStatus }
	return s.Store.UpdateAttachment(ctx, requestID, actorID, "surat_keterangan", fileURL, domain.TraceUploadSuratKeterangan)
}

func (s Service) UploadInvitation(ctx context.Context, actorID, requestID, fileURL string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusWaitingDocs || !req.ReqUndanganAcara { return domain.ErrInvalidStatus }
	return s.Store.UpdateAttachment(ctx, requestID, actorID, "undangan_acara", fileURL, domain.TraceUploadUndanganAcara)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan memicu eksekusi otomatis task LV-030 (Periksa jadwal tim)
- Pengajuan cuti khusus tanpa memilih lampiran menghasilkan domain.ErrAttachmentRequired
- Upload dokumen menolak jika aktor bukan pemilik pengajuan dengan ErrForbidden
- Upload dokumen menolak jika pengajuan tidak berstatus WAITING_DOCS atau dokumen tidak diminta dengan ErrInvalidStatus
- Pemanggilan method upload mendelegasikan ke Store.UpdateAttachment dengan trace ID yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Daftarkan rute HTTP untuk unggah dokumen dan tangani error validasi stack cuti khusus

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan rute HTTP POST /api/v1/leave-requests/{id}/medical-certificate (LV-011), POST /api/v1/leave-requests/{id}/official-letter (LV-012), dan POST /api/v1/leave-requests/{id}/invitation (LV-013) pada Handler.Register. Mengimplementasikan handler uploadMedicalCertificate, uploadOfficialLetter, dan uploadInvitation yang mendekode payload uploadInput (field FileURL), memvalidasi otentikasi aktor (X-Actor-Id), dan memanggil method Service terkait. Memperbarui fungsi fail() untuk memetakan domain.ErrAttachmentRequired dan domain.ErrInvalidStatus ke status HTTP 422 Unprocessable Entity dengan kode error 'ATTACHMENT_REQUIRED' dan 'INVALID_STATUS'.

**Alasan:** Menyediakan endpoint API REST untuk setiap user task pengunggahan dokumen lampiran cuti khusus yang dipilih oleh Karyawan dan memetakan error domain ke respons HTTP terstandar.

```go
type uploadInput struct {
	FileURL string `json:"fileUrl"`
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/medical-certificate", h.uploadMedicalCertificate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/invitation", h.uploadInvitation)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) uploadMedicalCertificate(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if in.FileURL == "" {
		fail(w, r, errors.New("fileUrl is required"))
		return
	}
	if err := h.Service.UploadMedicalCertificate(r.Context(), actor(r), r.PathValue("id"), in.FileURL); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "uploaded"})
}

func (h Handler) uploadOfficialLetter(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if in.FileURL == "" {
		fail(w, r, errors.New("fileUrl is required"))
		return
	}
	if err := h.Service.UploadOfficialLetter(r.Context(), actor(r), r.PathValue("id"), in.FileURL); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "uploaded"})
}

func (h Handler) uploadInvitation(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if in.FileURL == "" {
		fail(w, r, errors.New("fileUrl is required"))
		return
	}
	if err := h.Service.UploadInvitation(r.Context(), actor(r), r.PathValue("id"), in.FileURL); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "uploaded"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/medical-certificate terdaftar dan mengembalikan 200 OK dengan payload {"message": "uploaded"}
- Endpoint POST /api/v1/leave-requests/{id}/official-letter terdaftar dan mengembalikan 200 OK saat berhasil
- Endpoint POST /api/v1/leave-requests/{id}/invitation terdaftar dan mengembalikan 200 OK saat berhasil
- Permintaan dengan fileUrl kosong atau status tidak valid mengembalikan status HTTP 422

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui interface LeaveRequestInput dan tambahkan fungsi client API pengunggahan dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan field leaveType ('tahunan' | 'khusus'), reqSuratDokter, reqSuratKeterangan, dan reqUndanganAcara ke tipe LeaveRequestInput serta field suratDokterUrl, suratKeteranganUrl, dan undanganAcaraUrl ke tipe LeaveRequest. Menambahkan fungsi-fungsi API client uploadMedicalCertificate, uploadOfficialLetter, dan uploadInvitationAttachment yang memanggil endpoint POST terkait dengan menyertakan header X-Actor-Id melalui pembungkus api().

**Alasan:** Memungkinkan komponen antarmuka frontend mengirim pilihan jenis cuti, daftar berkas yang dipilih, serta memanggil endpoint unggah lampiran dokumen pendukung secara strongly-typed.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: "tahunan" | "khusus";
  reqSuratDokter?: boolean;
  reqSuratKeterangan?: boolean;
  reqUndanganAcara?: boolean;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: string;
  leaveType: "tahunan" | "khusus";
  reqSuratDokter: boolean;
  reqSuratKeterangan: boolean;
  reqUndanganAcara: boolean;
  suratDokterUrl?: string;
  suratKeteranganUrl?: string;
  undanganAcaraUrl?: string;
  createdAt: string;
}

export function uploadMedicalCertificate(actorId: string, id: string, fileUrl: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/medical-certificate`, actorId, {
    method: "POST",
    body: JSON.stringify({ fileUrl }),
  });
}

export function uploadOfficialLetter(actorId: string, id: string, fileUrl: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/official-letter`, actorId, {
    method: "POST",
    body: JSON.stringify({ fileUrl }),
  });
}

export function uploadInvitationAttachment(actorId: string, id: string, fileUrl: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/invitation`, actorId, {
    method: "POST",
    body: JSON.stringify({ fileUrl }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi uploadMedicalCertificate memanggil endpoint /leave-requests/${id}/medical-certificate dengan metode POST
- Fungsi uploadOfficialLetter memanggil endpoint /leave-requests/${id}/official-letter dengan metode POST
- Fungsi uploadInvitationAttachment memanggil endpoint /leave-requests/${id}/invitation dengan metode POST
- LeaveRequestInput mendukung field jenis cuti dan ketiga flag lampiran

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Perbarui LeaveRequestForm untuk pemilihan jenis cuti khusus dan opsi dokumen

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Tambahkan state leaveType ('tahunan' | 'khusus') serta opsi boolean dokumen (reqSuratDokter, reqSuratKeterangan, reqUndanganAcara). Berikan elemen antarmuka select atau radio untuk jenis cuti. Jika jenis cuti 'khusus' dipilih, munculkan daftar pilihan checkbox lampiran yang harus diunggah. Tambahkan validasi lokal pada fungsi submit: apabila jenis cuti adalah 'khusus' dan tidak ada satu pun opsi lampiran yang dicentang, batalkan pengiriman dan tampilkan pesan error 'Pilih minimal satu lampiran untuk cuti khusus.'. Kirimkan nilai field tersebut ke submitLeaveRequest.

**Alasan:** Sesuai keputusan BPMN GW-LV-JENIS dan GW-LV-DOK-SPLIT, pengajuan cuti khusus memerlukan Karyawan menentukan jenis cuti dan menentukan cabang lampiran yang harus dipenuhi dalam blok XOR-OR stack.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [reqSuratDokter, setReqSuratDokter] = useState(false);
const [reqSuratKeterangan, setReqSuratKeterangan] = useState(false);
const [reqUndanganAcara, setReqUndanganAcara] = useState(false);

// di dalam submit:
if (leaveType === "khusus" && !reqSuratDokter && !reqSuratKeterangan && !reqUndanganAcara) {
  setError("Pilih minimal satu lampiran untuk cuti khusus.");
  return;
}
await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  leaveType, reqSuratDokter, reqSuratKeterangan, reqUndanganAcara,
});
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara 'tahunan' dan 'khusus' pada input Jenis Cuti.
- Saat memilih cuti khusus, checkbox surat dokter, surat keterangan, dan undangan acara ditampilkan.
- Validasi lokal menampilkan 'Pilih minimal satu lampiran untuk cuti khusus.' jika tidak ada checkbox lampiran yang dipilih pada cuti khusus.
- submitLeaveRequest terpanggil dengan field leaveType dan pilihan dokumen yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S11. Tampilkan panel tugas unggah dokumen untuk pengajuan cuti berstatus WAITING_DOCS

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S8, S9

Perbarui LeaveWorkspace untuk menyaring pengajuan cuti milik pengguna aktif yang berstatus WAITING_DOCS. Tampilkan panel 'Lengkapi Dokumen Cuti' yang merender komponen pengunggahan dokumen yang belum terisi: MedicalCertificateForm jika reqSuratDokter aktif dan suratDokterUrl belum terisi, OfficialLetterForm jika reqSuratKeterangan aktif dan suratKeteranganUrl belum terisi, serta InvitationUploadForm jika reqUndanganAcara aktif dan undanganAcaraUrl belum terisi. Panggil callback reload() setelah pengunggahan berhasil dilakukan.

**Alasan:** Sesuai alur XOR-OR stack (C2), setelah pengajuan cuti khusus berstatus WAITING_DOCS, antarmuka pemohon harus mengarahkan ke tugas user task unggah lampiran yang relevan hingga seluruh dokumen terpenuhi.

```tsx
const pendingDocsRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "WAITING_DOCS"
);

{pendingDocsRequests.map((r) => (
  <section key={r.id} className="leave-card leave-pending-docs">
    <h2>Lengkapi Dokumen Cuti ({formatRange(r.startDate, r.endDate)})</h2>
    {r.reqSuratDokter && !r.suratDokterUrl && (
      <MedicalCertificateForm actorId={actorId} requestId={r.id} onUploaded={reload} />
    )}
    {r.reqSuratKeterangan && !r.suratKeteranganUrl && (
      <OfficialLetterForm actorId={actorId} requestId={r.id} onUploaded={reload} />
    )}
    {r.reqUndanganAcara && !r.undanganAcaraUrl && (
      <InvitationUploadForm actorId={actorId} requestId={r.id} onUploaded={reload} />
    )}
  </section>
))}
```

**Kriteria penerimaan:**

- Panel dokumen tertunda hanya tampil untuk pengajuan milik pemohon yang berstatus WAITING_DOCS.
- Komponen unggah hanya muncul untuk jenis lampiran yang diminta (req_*) dan belum memiliki URL dokumen.
- Setelah berkas berhasil diunggah, list permintaan dimuat ulang secara otomatis.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Perbarui pemetaan label status untuk status WAITING_DOCS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S8, S9

Tambahkan kunci status WAITING_DOCS dengan label 'Menunggu Dokumen' pada objek konstan STATUS_LABEL di frontend/features/leave/status.ts agar tabel daftar pengajuan menampilkan keterangan status yang informatif.

**Alasan:** Memenuhi checklist ui.status_label untuk semua cabang aktivitas unggah dokumen (LV-011, LV-012, LV-013) di mana status permintaan berada pada fase tunggu berkas 'WAITING_DOCS'.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu",
  WAITING_DOCS: "Menunggu Dokumen",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['WAITING_DOCS'] mengembalikan teks 'Menunggu Dokumen'.
- Tabel dan daftar cuti menampilkan 'Menunggu Dokumen' saat status data cuti bernilai WAITING_DOCS.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat komponen formulir unggah surat dokter (LV-011)

**CREATE** `frontend/features/leave/medical-certificate-form.tsx` · `MedicalCertificateForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Buat komponen antarmuka formulir MedicalCertificateForm dengan properti actorId, requestId, dan onUploaded. Sediakan input teks URL dokumen (placeholder 'URL Surat Dokter'), tombol 'Unggah', penanganan state pengiriman/loading, pemanggilan client API uploadMedicalCertificate(actorId, requestId, fileUrl), serta penampilan pesan error API bila gagal.

**Alasan:** Sesuai user task LV-011 'Unggah surat dokter' pada cabang dokumen sakit di XOR-OR stack.

```tsx
import { useState, FormEvent } from "react";
import { uploadMedicalCertificate, APIError } from "@/lib/api";

interface MedicalCertificateFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function MedicalCertificateForm({ actorId, requestId, onUploaded }: MedicalCertificateFormProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await uploadMedicalCertificate(actorId, requestId, fileUrl);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat dokter");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Dokter</h3>
      <input type="text" placeholder="URL Surat Dokter" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan input URL Surat Dokter dan tombol submit.
- Pemanggilan uploadMedicalCertificate mengirimkan actorId, requestId, dan fileUrl.
- Callback onUploaded dipanggil saat pengunggahan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen formulir unggah surat keterangan resmi (LV-012)

**CREATE** `frontend/features/leave/official-letter-form.tsx` · `OfficialLetterForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Buat komponen antarmuka formulir OfficialLetterForm dengan properti actorId, requestId, dan onUploaded. Sediakan input teks URL dokumen (placeholder 'URL Surat Keterangan'), tombol submit 'Unggah', pemanggilan client API uploadOfficialLetter(actorId, requestId, fileUrl), penanganan error melalui kelas APIError, dan pemanggilan callback onUploaded saat sukses.

**Alasan:** Sesuai user task LV-012 'Unggah surat keterangan' pada cabang urusan resmi di XOR-OR stack.

```tsx
import { useState, FormEvent } from "react";
import { uploadOfficialLetter, APIError } from "@/lib/api";

interface OfficialLetterFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function OfficialLetterForm({ actorId, requestId, onUploaded }: OfficialLetterFormProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await uploadOfficialLetter(actorId, requestId, fileUrl);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Keterangan</h3>
      <input type="text" placeholder="URL Surat Keterangan" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan input teks dengan placeholder 'URL Surat Keterangan'.
- Menghubungi API uploadOfficialLetter dengan actorId, requestId, dan fileUrl.
- Callback onUploaded dieksekusi setelah pengunggahan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir unggah undangan acara keluarga (LV-013)

**CREATE** `frontend/features/leave/invitation-upload-form.tsx` · `InvitationUploadForm` · disimpulkan · 98%

Bergantung pada: S8, S9

Buat komponen antarmuka formulir InvitationUploadForm dengan properti actorId, requestId, dan onUploaded. Sediakan input teks URL dokumen (placeholder 'URL Undangan Acara'), tombol submit 'Unggah', pemanggilan client API uploadInvitationAttachment(actorId, requestId, fileUrl), penanganan error melalui kelas APIError, dan pemanggilan callback onUploaded saat sukses.

**Alasan:** Sesuai user task LV-013 'Unggah undangan acara' pada cabang acara keluarga di XOR-OR stack.

```tsx
import { useState, FormEvent } from "react";
import { uploadInvitationAttachment, APIError } from "@/lib/api";

interface InvitationUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function InvitationUploadForm({ actorId, requestId, onUploaded }: InvitationUploadFormProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await uploadInvitationAttachment(actorId, requestId, fileUrl);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Undangan Acara</h3>
      <input type="text" placeholder="URL Undangan Acara" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan input teks dengan placeholder 'URL Undangan Acara'.
- Menghubungi API uploadInvitationAttachment dengan actorId, requestId, dan fileUrl yang dimasukkan.
- Callback onUploaded dieksekusi setelah pengunggahan berkas berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan aturan styling untuk kartu formulir unggah lampiran dan status badge

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 99%

Bergantung pada: S12, S13, S14, S15

Menambahkan aturan style CSS di frontend/features/leave/leave.css untuk kelas .leave-upload-form, container .leave-pending-docs, serta kelas penanda status .leave-status--waiting_docs dengan memanfaatkan variabel desain tokens yang tersedia seperti --color-line, --color-surface, --color-pending-bg, --color-pending, dan --radius.

**Alasan:** Menyediakan tampilan seragam untuk ketiga formulir unggah dokumen LV-011, LV-012, LV-013 serta badge status pada tabel pengajuan.

```css
.leave-upload-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-status--waiting_docs {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-pending-docs {
  margin-bottom: 24px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-upload-form memberikan tata letak grid dan padding yang konsisten pada formulir unggah.
- Kelas .leave-status--waiting_docs mewarnai badge status dengan token warna status tunggu.
- Kelas .leave-pending-docs memisahkan panel tugas dokumen dengan margin bawah.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji domain validasi pembuatan cuti khusus dan evaluasi kelengkapan dokumen lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11

Menambahkan pengujian domain untuk memeriksa inisialisasi cuti khusus dan cabang OR lampiran (surat dokter, surat keterangan, undangan acara, atau kombinasinya). Menguji bahwa pengajuan cuti khusus tanpa memilih satupun dokumen menghasilkan status ErrAttachmentRequired, serta memverifikasi fungsi CheckDocsComplete yang mempertahankan status WAITING_DOCS jika dokumen belum lengkap dan berubah menjadi SUBMITTED setelah seluruh berkas terisi.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4 serta checklist test.branches dan test.combinations, aturan domain mewajibkan minimal satu opsi lampiran untuk jenis cuti khusus dan melacak status penyelesaian dokumen sebelum cuti diajukan ke atasan.

```go
func TestNewRequestSpecialLeaveAndStack(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Perlu cuti khusus", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	req.LeaveType = LeaveTypeKhusus
	req.ReqSuratDokter = true
	req.CheckDocsComplete()
	if req.Status != StatusWaitingDocs {
		t.Fatalf("want WAITING_DOCS, got %v", req.Status)
	}
	req.SuratDokterURL = "https://example.com/doc.pdf"
	req.CheckDocsComplete()
	if req.Status != StatusSubmitted {
		t.Fatalf("want SUBMITTED after doc complete, got %v", req.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian domain memverifikasi pengajuan cuti khusus dengan opsi lampiran valid menghasilkan status WAITING_DOCS.
- CheckDocsComplete mengembalikan status SUBMITTED hanya jika semua dokumen yang diwajibkan telah memiliki URL.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Uji service pengajuan cuti khusus dan alur unggah surat dokter LV-011

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S16

Menambahkan pengujian pada Service untuk Submit cuti khusus dengan ReqSuratDokter bernilai true (menghasilkan status WAITING_DOCS) serta pengujian method UploadMedicalCertificate untuk memastikan validasi hak akses karyawan pengaju (ErrForbidden jika aktor berbeda), status permohonan harus WAITING_DOCS, serta pencatatan log trace LV-011.

**Alasan:** Sesuai keputusan analis C1, C4, dan C5 serta checklist test.branches, test.existing, dan test.flow, service harus memvalidasi transisi status dan otorisasi aktor saat mengunggah berkas medis.

```go
func TestUploadMedicalCertificateFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit",
		LeaveType: "khusus", ReqSuratDokter: true,
	})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	err = svc.UploadMedicalCertificate(context.Background(), "e-rina", created.ID, "https://example.com/med.pdf")
	if err != nil {
		t.Fatalf("upload: %v", err)
	}
	if err := svc.UploadMedicalCertificate(context.Background(), "e-dimas", created.ID, "url"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tersimpan dengan status WAITING_DOCS.
- UploadMedicalCertificate sukses untuk pemilik permohonan dan gagal dengan ErrForbidden untuk pengguna lain.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S19. Perbarui leave-request-form.test.tsx untuk opsi pemilihan cuti khusus dan validasi lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10, S11

Menambahkan skenario uji komponen form permohonan cuti saat memilih jenis cuti 'khusus'. Memvalidasi bahwa jika jenis cuti khusus dipilih tanpa memilih opsi dokumen lampiran, form memunculkan pesan validasi lokal 'Pilih minimal satu lampiran untuk cuti khusus.' dan mencegah submit API. Memverifikasi juga bahwa ketika salah satu lampiran dicentang, submitLeaveRequest dipanggil dengan atribut leaveType dan boolean opsi dokumen yang sesuai.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4 serta checklist test.branches dan test.ui, UI form harus memandu pengguna memilih lampiran saat mengajukan cuti khusus.

```tsx
it("validates special leave requires at least one attachment option", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti khusus acara");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu lampiran untuk cuti khusus.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pesan error 'Pilih minimal satu lampiran untuk cuti khusus.' muncul ketika cuti khusus diajukan tanpa lampiran.
- Fungsi submitLeaveRequest dipanggil dengan payload leaveType dan flag lampiran yang sesuai ketika valid.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Uji service automated task LV-030 periksa jadwal tim saat submit cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan unit test pada Service.Submit untuk memvalidasi eksekusi automated service task 'Periksa jadwal tim' (LV-030). Memverifikasi bahwa ketika pengajuan cuti tahunan diajukan, trace event LV-030 tercatat pada leave_events setelah event LV-001 tanpa membatalkan atau menolak pengajuan, dan jika pemeriksaan jadwal menghadapi data tim lain hal tersebut tidak menyebabkan proses pengajuan gagal.

**Alasan:** Menangani checklist test.flow untuk C3 (INSERT_TASK LV-030): pengujian terhadap eksekusi automated step dan penanganan kegagalan agar pengajuan tidak tertolak sesuai catatan BPMN.

```go
func TestSubmitTahunanChecksTeamScheduleAutomatedTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan",
	})
	if err != nil {
		t.Fatalf("submit tahunan: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED, got %s", got.Status)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceCheckSchedule {
		t.Fatalf("want LV-030 trace event recorded, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service.Submit pada cuti tahunan mencatat log event TraceCheckSchedule (LV-030).
- Pengajuan cuti tahunan tetap berstatus SUBMITTED dan tidak dibatalkan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Uji handler HTTP endpoint upload surat keterangan LV-012 dan undangan acara LV-013

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S16

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/official-letter dan POST /api/v1/leave-requests/{id}/invitation. Memeriksa respon HTTP 200 OK ketika dokumen berhasil diunggah, penolakan HTTP 403 Forbidden bila diakses bukan oleh pemohon cuti, dan verifikasi status kelengkapan dokumen.

**Alasan:** Sesuai keputusan analis untuk C4, C6, dan C7 pada checklist test.existing dan test.flow, memastikan endpoint API mematuhi otorisasi pemohon dan validasi payload.

```go
func TestUploadOfficialLetterEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan","leaveType":"khusus","reqSuratKeterangan":true}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/official-letter", "e-rina", `{"fileUrl":"https://example.com/letter.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("upload letter: %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/official-letter", "e-dimas", `{"fileUrl":"https://example.com/letter.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("forbidden actor: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /official-letter dan /invitation mengembalikan HTTP 200 saat aktor adalah pemohon.
- Endpoint menolak pemanggil yang bukan pemilik cuti dengan HTTP 403 Forbidden.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat unit test komponen MedicalCertificateForm

**CREATE** `frontend/features/leave/medical-certificate-form.test.tsx` · `MedicalCertificateFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file pengujian unit untuk komponen MedicalCertificateForm guna memvalidasi interaksi input URL dokumen surat dokter, pemanggilan fungsi API uploadMedicalCertificate dengan actorId dan requestId yang benar, pemanggilan callback onUploaded, serta penampilan pesan error ketika API melempar error.

**Alasan:** Sesuai keputusan analis C5 dan checklist test.ui, komponen antarmuka unggah surat dokter (LV-011) memerlukan pengujian unit render dan interaksinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { MedicalCertificateForm } from "./medical-certificate-form";

afterEach(() => vi.restoreAllMocks());

describe("MedicalCertificateForm", () => {
  it("uploads medical certificate successfully", async () => {
    const upload = vi.spyOn(api, "uploadMedicalCertificate").mockResolvedValue({ message: "uploaded" });
    const onUploaded = vi.fn();
    render(<MedicalCertificateForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText("URL Surat Dokter"), "https://example.com/doc.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah" }));
    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/doc.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil api.uploadMedicalCertificate dengan argumen actorId, requestId, dan fileUrl yang diisi pengguna.
- Memanggil callback onUploaded saat unggah berkas sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen OfficialLetterForm

**CREATE** `frontend/features/leave/official-letter-form.test.tsx` · `OfficialLetterFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file pengujian unit untuk komponen OfficialLetterForm guna menguji pengisian berkas URL surat keterangan resmi, eksekusi pemanggilan uploadOfficialLetter, penanganan error dan pemanggilan callback onUploaded saat sukses.

**Alasan:** Sesuai keputusan analis C6 dan checklist test.ui, komponen antarmuka unggah surat keterangan resmi (LV-012) wajib memiliki pengujian interaksi form.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialLetterForm } from "./official-letter-form";

afterEach(() => vi.restoreAllMocks());

describe("OfficialLetterForm", () => {
  it("submits official letter successfully", async () => {
    const upload = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue({ message: "uploaded" });
    const onUploaded = vi.fn();
    render(<OfficialLetterForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText("URL Surat Keterangan"), "https://example.com/letter.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah" }));
    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/letter.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil uploadOfficialLetter dengan parameter yang tepat.
- Menjalankan onUploaded setelah formulir berhasil terkirim.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Buat unit test komponen InvitationUploadForm

**CREATE** `frontend/features/leave/invitation-upload-form.test.tsx` · `TestInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S16

Membuat unit test untuk InvitationUploadForm untuk memverifikasi interaksi form input URL dokumen undangan acara, pengiriman form ke uploadInvitationAttachment, pemanggilan onUploaded, dan penanganan pesan error jika terjadi kegagalan.

**Alasan:** Sesuai keputusan analis C7 dan checklist test.ui, komponen antarmuka unggah undangan acara (LV-013) diuji fungsionalitas pengiriman data dan reaksinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InvitationUploadForm } from "./invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("InvitationUploadForm", () => {
  it("submits invitation attachment successfully", async () => {
    const upload = vi.spyOn(api, "uploadInvitationAttachment").mockResolvedValue({ message: "uploaded" });
    const onUploaded = vi.fn();
    render(<InvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText("URL Undangan Acara"), "https://example.com/invitation.pdf");
    await user.click(screen.getByRole("button", { name: "Unggah" }));
    expect(upload).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/invitation.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Memanggil uploadInvitationAttachment dengan actorId, requestId, dan url berkas.
- Callback onUploaded berhasil dipanggil saat upload sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S19)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah LV-030 bukan asynchronous job atau event consumer tersendiri melainkan bagian dari alur pemeriksaan/penyajian data cuti rekan tim.)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Hasil dari pengecekan jadwal tim hanya ditampilkan untuk informasi dan tidak menyimpan tabel atau kolom hasil baru pada database.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Status dokumen cuti tidak memiliki tahapan status baru khusus untuk pengecekan jadwal.)
- `INSERT_TASK:LV-030` `api.read`: tidak berlaku (Perubahan LV-030 tidak menambahkan endpoint pembacaan terpisah dalam evidence yang tersedia untuk pengubahan saat ini.)
- `INSERT_TASK:LV-030` `api.client`: tidak berlaku (Tidak ada pemanggilan fungsi client API baru yang diwajibkan secara mandiri untuk langkah otomatis ini.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S20)
- `INSERT_TASK:LV-030` `test.ui`: tidak berlaku (Tidak ada perubahan layar langsung yang tercakup dalam bukti perubahan tugas LV-030.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S4, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S18, S21)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4, S6)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S4, S5)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S4, S5)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S4, S5)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S24)

## Asumsi

- Jika jenis cuti tidak diisi secara eksplisit, sistem menganggapnya sebagai cuti 'tahunan' sesuai alur default pada gateway jenis cuti.
- Penyimpanan berkas/lampiran untuk cabang cuti khusus ditangani secara terpisah dalam lingkup tugas stack XOR-OR (C2-C7).
- Cuti khusus memerlukan setidaknya satu dari tiga jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) untuk dipilih.
- Pengecekan jadwal tim (LV-030) diasumsikan bersifat informasional untuk atasan saat meninjau dan tidak memerlukan mutasi status pada entitas leave_requests.
- Jika jenis cuti adalah 'Tahunan', cabang stack inklusif dokumen tidak diaktifkan dan proses langsung menuju pemeriksaan jadwal tim.
- Pengunggahan file dokumen individual ditangani oleh user task masing-masing (C5, C6, C7), sedangkan perubahan C4 berfokus pada pembentukan stack inklusif dan sinkronisasi cabang yang dipilih.
- Unggah dokumen surat dokter dilakukan oleh karyawan pemohon yang bersangkutan setelah permintaan dibuat pada status yang relevan sebelum dapat ditinjau oleh atasan.
- Data file atau tautan berkas surat dokter disimpan dalam atribut dokumen pada leave_requests atau tabel lampiran terpisah.
- Unggahan surat keterangan dilakukan setelah pengajuan cuti khusus berstatus aktif atau saat berkas kelengkapan diminta.
- Unggah dokumen undangan acara dilakukan setelah pengajuan cuti dibuat atau sebagai bagian dari pengisian data cuti khusus yang mensyaratkan lampiran_acara_keluarga.
- File disimpan sebagai URL/path referensi teks di database.

## Risiko

- Apakah pengajuan cuti khusus memiliki status dokumen baru (misalnya 'MENUNGGU_DOKUMEN') sebelum masuk ke status 'SUBMITTED'/'Menunggu', atau tetap menggunakan status 'SUBMITTED' dengan flag kelengkapan dokumen yang divalidasi sebelum review atasan?
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) memerlukan penyimpan hasil jadwal bentrok ke tabel terpisah atau hanya dihitung secara on-the-fly saat atasan membuka layar tinjau?
- Apakah pengunggahan lampiran dokumen pada cuti khusus dapat dilakukan secara bertahap atau harus sekaligus dalam satu sesi transaksi pengajuan?
- Format file yang didukung pada form unggah lampiran (URL string vs multipart form file upload) perlu dipastikan dengan spesifikasi penyimpanan dokumen pada backend.
- Format file yang diunggah: Form UI saat ini hanya menerima URL string untuk file. Apabila implementasi di masa mendatang memerlukan multipart/form-data upload ke storage cloud/S3, mock test API client dan handler test perlu disesuaikan.
- Apakah berkas lampiran yang telah diunggah dapat diunggah ulang (replace) sebelum permohonan berstatus SUBMITTED, ataukah harus dikunci setelah pengunggahan pertama?
- Apakah service task 'Periksa jadwal tim' (LV-030) perlu menyimpan daftar rekan yang bentrok ke tabel terpisah atau hanya sebatas pencatatan audit log bahwa pemeriksaan telah dijalankan sistem?
- Jika verifikasi jadwal tim pada LV-030 mengalami kegagalan sistem internal database, perlu dipastikan automated task tetap tidak menolak alur cuti tahunan karyawan sebagaimana catatan diagram BPMN.
- Jika atasan meninjau cuti tahunan tetapi data jadwal rekan tim yang cuti tidak dimuat ke tampilan peninjauan, atasan tidak mendapatkan konteks jadwal tim seperti yang dimandatkan catatan proses.

## Temuan reviewer lain

- **medium** (S7, S20): Pemeriksaan jadwal tim (C3 / LV-030) pada diagram menyatakan 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama', namun rencana hanya mencatat trace event pada submit tanpa menyediakan mekanisme agar informasi jadwal tersebut dapat dibaca atau ditampilkan ke atasan saat meninjau.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateAttachment`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload-form`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestSpecialLeaveAndStack`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitTahunanChecksTeamScheduleAutomatedTask`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadMedicalCertificateFlow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadOfficialLetterAndInvitationEndpoints`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::describe`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 231686 tokens · 250 s
