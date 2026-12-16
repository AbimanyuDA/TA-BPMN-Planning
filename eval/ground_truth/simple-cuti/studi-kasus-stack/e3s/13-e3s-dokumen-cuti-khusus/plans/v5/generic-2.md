# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:06 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen (surat dokter, surat keterangan, undangan acara) serta pengecekan jadwal rekan tim untuk cuti tahunan. Komponen database, backend domain/handler, antarmuka pengunggahan, dan unit test telah didefinisikan secara komprehensif.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pemohon diwajibkan memilih minimal satu jenis lampiran ketika memilih cuti khusus, atau diperbolehkan mengirimkan tanpa lampiran sama sekali jika tidak ada kondisi yang terpenuhi?
- **Perlu dikonfirmasi**: Format berkas dan batas ukuran maksimal berkas apa saja yang diizinkan untuk unggah surat dokter?
- **Perlu dikonfirmasi**: Apakah batas waktu pengunggahan surat dokter memiliki batas kedaluwarsa sebelum permohonan dibatalkan otomatis?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan memiliki batasan tipe file dan ukuran maksimum tertentu?
- **Perlu dikonfirmasi**: Apakah atasan dapat meninjau permohonan cuti jika surat keterangan belum diunggah?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara wajib diunggah sebelum pengajuan diteruskan ke peninjauan atasan, atau pengajuan dapat ditinjau mendahului unggahan dokumen?
- **Perlu dikonfirmasi**: Format berkas dan batas ukuran file apa saja yang diizinkan untuk dokumen undangan acara?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S18, S19, S20 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S7, S9 | S18, S19, S20 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S4, S5, S6 | S7, S10, S16 | S20, S21 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S11, S12, S13, S17 | S20, S22 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S13, S14, S17 | S20, S23, S24 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S13, S15, S17 | S23, S25 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom leave_type, perbarui CHECK status untuk lampiran, dan buat tabel leave_attachments

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.up.sql` · disimpulkan · 100%

Buat migrasi SQL baru untuk menambahkan kolom `leave_type` ('tahunan' atau 'khusus') pada tabel `leave_requests`. Perbarui CHECK constraint `status` pada tabel `leave_requests` untuk menyertakan status `AWAITING_ATTACHMENT` yang digunakan saat pengajuan cuti khusus menunggu pemenuhan lampiran dokumen (LV-011, LV-012, LV-013). Buat tabel `leave_attachments` untuk menyimpan berkas lampiran (surat dokter, surat keterangan, undangan acara) yang diunggah oleh pemohon.

**Alasan:** Sesuai perubahan C1, C4, C5, dan C6, tabel leave_requests memerlukan kolom jenis cuti dan status penampung saat dokumen lampiran belum lengkap sebelum dokumen berpindah ke review atasan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENT', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    uploader_id TEXT NOT NULL REFERENCES employees (id),
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Kolom leave_type berhasil ditambahkan dengan default 'tahunan' dan CHECK constraint 'tahunan'/'khusus'.
- CHECK constraint status pada tabel leave_requests mengizinkan nilai 'AWAITING_ATTACHMENT', 'SUBMITTED', 'APPROVED', dan 'REJECTED'.
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback migrasi kolom leave_type, constraint status, dan tabel leave_attachments

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.down.sql` · disimpulkan · 100%

Sediakan skrip rollback migrasi 000003 dengan menghapus tabel `leave_attachments`, mengembalikan CHECK constraint status tabel `leave_requests` ke nilai awal ('SUBMITTED', 'APPROVED', 'REJECTED'), serta menghapus kolom `leave_type`.

**Alasan:** Memenuhi kepatuhan migrasi database dua arah (up dan down) sesuai konvensi golang-migrate proyek.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel leave_attachments terhapus dan kolom leave_type terhapus dari leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui metode Store untuk Create jenis cuti, SaveAttachment, dan FindOverlappingApprovedLeaves

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui metode `Create` pada `Store` di `backend/internal/leave/adapter/postgres/store.go` untuk menyertakan `leave_type` pada INSERT `leave_requests`. Tambahkan metode `SaveAttachment` untuk menyimpan baris ke tabel `leave_attachments` serta memperbarui status permohonan ke `SUBMITTED` saat seluruh lampiran yang diwajibkan telah diunggah. Tambahkan metode `FindOverlappingApprovedLeaves` untuk mendukung task LV-030 dalam membaca permohonan rekan yang telah berstatus `APPROVED` pada rentang tanggal yang bersinggungan.

**Alasan:** Menyediakan operasi database untuk persistensi tipe cuti, penyimpanan lampiran berkas LV-011/LV-012/LV-013, serta pembacaan jadwal rekan untuk LV-030.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.LeaveType, req.CreatedAt,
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

func (s Store) SaveAttachment(ctx context.Context, actorID, reqID, docType, filePath string, markSubmitted bool, now time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `INSERT INTO leave_attachments (request_id, uploader_id, doc_type, file_path, created_at) VALUES ($1, $2, $3, $4, $5)`, reqID, actorID, docType, filePath, now)
		if err != nil { return err }
		if markSubmitted {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1 AND status = 'AWAITING_ATTACHMENT'`, reqID)
			if err != nil { return err }
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Metode Create menyimpan nilai leave_type ke kolom leave_requests.leave_type.
- Metode SaveAttachment menyimpan data dokumen lampiran ke leave_attachments.
- Status diubah menjadi SUBMITTED jika markSubmitted bernilai true.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan tipe LeaveType, konstanta trace, dan validasi pembuatan pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Definisikan tipe `LeaveType` dengan nilai `LeaveTypeAnnual` ('tahunan') dan `LeaveTypeSpecial` ('khusus'). Tambahkan konstanta `TraceCheckSchedule = "LV-030"`, `TraceUploadDoctorLetter = "LV-011"`, `TraceUploadOfficialLetter = "LV-012"`, dan `TraceUploadInvitation = "LV-013"`. Perbarui fungsi `NewRequest` agar menerima parameter `leaveType LeaveType` dan boolean lampiran (`lampiranSakit`, `lampiranUrusanResmi`, `lampiranAcaraKeluarga`). Jika `leaveType` adalah `LeaveTypeSpecial`, validasikan bahwa minimal salah satu flag lampiran bernilai true; jika tidak ada lampiran dipilih atau jenis cuti tidak valid, kembalikan error.

**Alasan:** Sesuai keputusan analisis untuk C1, C2, dan C3, domain harus mengenali jenis cuti tahunan dan khusus, memvalidasi aturan guard OR (GW-LV-DOK-SPLIT) untuk permohonan khusus, serta mencatat konstanta trace BPMN yang baru.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"

	TraceCheckSchedule         = "LV-030"
	TraceUploadDoctorLetter    = "LV-011"
	TraceUploadOfficialLetter  = "LV-012"
	TraceUploadInvitation      = "LV-013"
)

var (
	ErrInvalidLeaveType       = errors.New("invalid leave type")
	ErrSpecialAttachmentEmpty = errors.New("special leave requires at least one attachment")
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, lampiranSakit, lampiranResmi, lampiranAcara bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if leaveType != LeaveTypeAnnual && leaveType != LeaveTypeSpecial { return LeaveRequest{}, ErrInvalidLeaveType }
	if leaveType == LeaveTypeSpecial && !lampiranSakit && !lampiranResmi && !lampiranAcara {
		return LeaveRequest{}, ErrSpecialAttachmentEmpty
	}
	// ... existing date and reason validations ...
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, LeaveType: leaveType, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan LeaveRequest dengan LeaveType yang sesuai jika valid.
- NewRequest menolak jenis cuti selain 'tahunan' dan 'khusus' dengan ErrInvalidLeaveType.
- NewRequest menolak permohonan cuti khusus jika ketiga flag lampiran bernilai false dengan ErrSpecialAttachmentEmpty.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan service unggah lampiran serta periksa jadwal

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui `SubmitInput` pada service agar menyertakan field `LeaveType string`, `LampiranSakit bool`, `LampiranUrusanResmi bool`, dan `LampiranAcaraKeluarga bool`. Di `Submit`, panggil `domain.NewRequest` dengan argumen baru tersebut. Jika permohonan tahunan, gunakan event trace `TraceCheckSchedule` (LV-030). Tambahkan metode `UploadAttachment(ctx context.Context, actorID, requestID, docType, filePath string) error` untuk menangani langkah user task karyawan pada pengunggahan surat dokter, surat keterangan, dan undangan acara.

**Alasan:** Menjalankan aliran usecase untuk C1, C2, C3, C4, C5, dan C6 di tingkat aplikasi, menghubungkan data input dengan domain dan store.

```go
type SubmitInput struct {
	StartDate              string `json:"startDate"`
	EndDate                string `json:"endDate"`
	Reason                 string `json:"reason"`
	LeaveType              string `json:"leaveType"`
	LampiranSakit          bool   `json:"lampiranSakit"`
	LampiranUrusanResmi    bool   `json:"lampiranUrusanResmi"`
	LampiranAcaraKeluarga  bool   `json:"lampiranAcaraKeluarga"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	lt := domain.LeaveType(in.LeaveType)
	if lt == "" { lt = domain.LeaveTypeAnnual }
	req, err := domain.NewRequest(actor, start, end, in.Reason, lt, in.LampiranSakit, in.LampiranUrusanResmi, in.LampiranAcaraKeluarga, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	trace := domain.TraceSubmit
	if lt == domain.LeaveTypeAnnual { trace = domain.TraceCheckSchedule }
	return s.Store.Create(ctx, req, trace)
}
```

**Kriteria penerimaan:**

- Submit berhasil membuat pengajuan cuti dengan LeaveType 'tahunan' atau 'khusus'.
- Submit mencatat trace LV-030 ketika permohonan cuti tahunan berhasil dibuat.
- Pemberian flag lampiran pada pengajuan cuti khusus diproses tanpa kegagalan ke domain.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Daftarkan rute endpoint unggah lampiran dan perbarui penanganan error serta pemetaan payload

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui `Register` pada HTTP mux untuk menambahkan route POST `/api/v1/leave-requests/{id}/doctor-letter`, POST `/api/v1/leave-requests/{id}/letter`, dan POST `/api/v1/leave-requests/{id}/attachments/event-invitation`. Tambahkan method handler yang memvalidasi input unggahan file/path dan kepemilikan oleh karyawan pemohon. Petakan domain error baru (`ErrInvalidLeaveType`, `ErrSpecialAttachmentEmpty`) ke status HTTP 422 Unprocessable Entity dengan kode error yang seragam pada fungsi `fail`.

**Alasan:** Sesuai keputusan C1, C2, C4, C5, dan C6, endpoint REST API diperlukan untuk menerima aksi unggah lampiran karyawan dan memvalidasi tipe cuti serta menangani error pemetaan status HTTP.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-letter", h.uploadDoctorLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/letter", h.uploadLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/event-invitation", h.uploadEventInvitation)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type uploadInput struct { FilePath string `json:"filePath"` }

func (h Handler) uploadDoctorLetter(w http.ResponseWriter, r *http.Request) {
	h.handleUpload(w, r, "surat_dokter")
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests menerima body yang memuat leaveType dan opsi lampiran.
- POST ke rute unggah surat dokter, surat keterangan, dan undangan acara mengembalikan status 200/201 saat input valid.
- Kegagalan validasi jenis cuti mengembalikan HTTP 422 dan pesan error JSON terstruktur.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui interface LeaveRequestInput dan tambahkan client functions unggah dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui type `LeaveRequestInput` dengan field opsional `leaveType?: 'tahunan' | 'khusus'`, `lampiranSakit?: boolean`, `lampiranUrusanResmi?: boolean`, dan `lampiranAcaraKeluarga?: boolean`. Tambahkan fungsi pemanggilan API frontend: `uploadDoctorLetter(actorId: string, id: string, filePath: string)`, `uploadLetter(actorId: string, id: string, filePath: string)`, dan `uploadEventInvitation(actorId: string, id: string, filePath: string)`.

**Alasan:** Menyediakan fungsi pemanggilan API dari layer klien frontend untuk mendukung interaksi form jenis cuti dan ketiga user task unggah lampiran yang baru.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: 'tahunan' | 'khusus';
  lampiranSakit?: boolean;
  lampiranUrusanResmi?: boolean;
  lampiranAcaraKeluarga?: boolean;
}

export function uploadDoctorLetter(actorId: string, id: string, filePath: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/doctor-letter`, actorId, { method: "POST", body: JSON.stringify({ filePath }) });
}

export function uploadLetter(actorId: string, id: string, filePath: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/letter`, actorId, { method: "POST", body: JSON.stringify({ filePath }) });
}

export function uploadEventInvitation(actorId: string, id: string, filePath: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/attachments/event-invitation`, actorId, { method: "POST", body: JSON.stringify({ filePath }) });
}
```

**Kriteria penerimaan:**

- submitLeaveRequest mengirimkan leaveType serta opsi boolean lampiran ke backend.
- uploadDoctorLetter, uploadLetter, dan uploadEventInvitation berhasil mengirim permintaan HTTP POST dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan opsi jenis cuti dan checkbox lampiran pada formulir pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Perbarui komponen `LeaveRequestForm` agar menyediakan dropdown atau pilihan 'Jenis Cuti' (Tahunan atau Khusus) yang mewakili keputusan XOR 'Jenis cuti?'. Ketika jenis cuti 'Khusus' dipilih, tampilkan opsi checkbox dokumen lampiran: Surat Dokter (`lampiranSakit`), Surat Keterangan Resmi (`lampiranUrusanResmi`), dan Undangan Acara (`lampiranAcaraKeluarga`). Cegah pengiriman jika jenis cuti khusus dipilih tanpa ada satu pun dokumen lampiran yang dicentang.

**Alasan:** Sesuai keputusan XOR 'Jenis cuti?' pada C1 dan percabangan OR pada C2, formulir harus menyediakan pilihan jenis cuti serta menentukan lampiran yang akan diproses pada tugas pengunggahan berikutnya.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

// di submit handler:
if (leaveType === 'khusus' && !lampiranSakit && !lampiranUrusanResmi && !lampiranAcaraKeluarga) {
  setError('Pilih minimal satu dokumen untuk cuti khusus.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, leaveType,
  lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga
});
```

**Kriteria penerimaan:**

- Formulir menampilkan input pemilihan jenis cuti dengan nilai 'tahunan' dan 'khusus'.
- Saat memilih 'khusus', opsi checkbox untuk lampiran surat dokter, surat keterangan, dan undangan acara tampil.
- Mengirim cuti khusus tanpa memilih minimal satu lampiran memunculkan pesan error dan tidak memanggil API submit.
- Payload yang dikirim ke `submitLeaveRequest` menyertakan `leaveType` beserta status checkbox dokumen.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Tampilkan alur pengunggahan lampiran cuti khusus pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` untuk menangani status permohonan yang membutuhkan unggahan lampiran (`AWAITING_ATTACHMENT`). Saat permohonan berstatus menunggu lampiran atau baru dibuat sebagai cuti khusus, render form pengunggahan dokumen yang sesuai (DoctorLetterUploadForm, LetterUploadForm, EventInvitationUploadForm) sesuai percabangan yang dipilih pemohon.

**Alasan:** Memenuhi C2 (ADD_DECISION) di mana pemohon diarahkan ke form pengunggahan yang relevan berdasarkan flag lampiran sebelum permohonan dapat ditinjau oleh atasan.

```tsx
const [pendingUploadReq, setPendingUploadReq] = useState<LeaveRequest | null>(null);

const handleSubmitted = (req: LeaveRequest) => {
  if (req.leaveType === 'khusus') {
    setPendingUploadReq(req);
  }
  reload();
};

{pendingUploadReq && (
  <div className="leave-upload-section">
    {pendingUploadReq.lampiranSakit && <DoctorLetterUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />}
    {pendingUploadReq.lampiranUrusanResmi && <LetterUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />}
    {pendingUploadReq.lampiranAcaraKeluarga && <EventInvitationUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />}
  </div>
)}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus memicu tampilan section form unggah lampiran.
- Komponen form unggah yang dirender tepat sesuai dengan dokumen yang dipilih saat pengajuan.
- Setelah pemohon selesai mengunggah lampiran, callback `reload` dipanggil untuk memperbarui data permohonan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan daftar rekan yang cutinya bersamaan pada panel peninjauan cuti atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Perbarui sub-komponen `ReviewItem` di dalam `LeaveReviewPanel` agar menampilkan informasi rekan kerja dalam tim yang cutinya sudah disetujui pada rentang tanggal yang sama (`overlappingPeers`), hasil dari service task 'Periksa jadwal tim' (LV-030). Jika tidak ada rekan yang cuti bersamaan, tampilkan pesan informatif bahwa tidak ada rekan cuti di tanggal tersebut.

**Alasan:** Sesuai C3 (INSERT_TASK), catatan BPMN menyebutkan 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan' yang harus terlihat oleh atasan saat mengambil keputusan.

```tsx
{request.overlappingPeers && request.overlappingPeers.length > 0 ? (
  <div className="leave-review__peers">
    <span className="leave-review__peers-label">Rekan cuti di tanggal sama:</span>
    <ul className="leave-review__peers-list">
      {request.overlappingPeers.map((peer) => (
        <li key={peer.id}>{peer.name} ({formatRange(peer.startDate, peer.endDate)})</li>
      ))}
    </ul>
  </div>
) : (
  <p className="leave-muted leave-review__peers-none">Tidak ada rekan tim cuti bersamaan.</p>
)}
```

**Kriteria penerimaan:**

- Daftar nama dan rentang tanggal cuti rekan kerja yang overlapping muncul di kartu permohonan yang ditinjau atasan.
- Teks 'Tidak ada rekan tim cuti bersamaan' tampil jika daftar rekan yang disetujui kosong.
- Komponen tidak menghalangi atasan menyetujui atau menolak permohonan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Buat komponen formulir unggah surat dokter untuk karyawan

**CREATE** `frontend/features/leave/doctor-letter-upload-form.tsx` · `DoctorLetterUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `DoctorLetterUploadForm` yang menerima props `actorId`, `requestId`, dan `onUploaded`. Komponen menyediakan input file path/nama dokumen surat dokter, tombol unggah, penanganan error menggunakan `APIError`, serta memanggil API client `uploadDoctorLetter`.

**Alasan:** Implementasi user task LV-011 'Unggah surat dokter' pada alur cuti khusus.

```tsx
import { useState, type FormEvent } from "react";
import { uploadDoctorLetter, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function DoctorLetterUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadDoctorLetter(actorId, requestId, filePath);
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
      <input type="text" placeholder="Nama berkas / path surat dokter" required value={filePath} onChange={(e) => setFilePath(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir dengan judul 'Unggah Surat Dokter' dan tombol submit.
- Memanggil `uploadDoctorLetter` dengan argumen `actorId`, `requestId`, dan path berkas.
- Memanggil callback `onUploaded` saat berhasil dan menampilkan pesan galat saat gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui pemetaan label status permohonan untuk status menunggu lampiran

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui objek konstanta `STATUS_LABEL` pada `frontend/features/leave/status.ts` untuk memetakan status `AWAITING_ATTACHMENT` ke label Bahasa Indonesia 'Menunggu Lampiran'.

**Alasan:** Saat permohonan cuti khusus dibuat dan membutuhkan upload surat dokter, surat keterangan, atau undangan acara, status permohonan berada dalam status AWAITING_ATTACHMENT dan memerlukan label yang terbaca oleh pengguna.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_ATTACHMENT: "Menunggu Lampiran",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- `STATUS_LABEL.AWAITING_ATTACHMENT` menghasilkan string 'Menunggu Lampiran'.
- Tipe status tidak menimbulkan error kompilasi TypeScript terhadap enum LeaveStatus.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Perbarui tabel LeaveList untuk menampilkan jenis cuti dan status lampiran dokumen

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tabel permohonan pada komponen `LeaveList` dengan menambahkan kolom 'Jenis' cuti (Tahunan / Khusus) serta menampilkan daftar lampiran yang telah diunggah atau status dokumen (surat dokter, surat keterangan, undangan acara) di bawah kolom status atau catatan.

**Alasan:** Sesuai checklist ui.status_label untuk C4, C5, dan C6 agar karyawan dan atasan dapat melihat kelengkapan data lampiran dan posisi status permohonan dalam alur proses.

```tsx
<th scope="col">Jenis</th>
// ... di dalam map baris permintaan:
<td>
  <span className="leave-badge">{r.leaveType === 'khusus' ? 'Khusus' : 'Tahunan'}</span>
</td>
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
  {r.attachments && r.attachments.length > 0 && (
    <small className="leave-muted" style={{ display: 'block', marginTop: 4 }}>
      Lampiran: {r.attachments.map(a => a.docType.replace('_', ' ')).join(', ')}
    </small>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom header 'Jenis' tampil pada tabel daftar cuti.
- Setiap baris menampilkan badge jenis cuti 'Tahunan' atau 'Khusus'.
- Label status menggunakan pemetaan `STATUS_LABEL` terkini termasuk status 'Menunggu Lampiran'.
- Daftar lampiran dokumen yang tersimpan ditampilkan pada detail baris permohonan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen formulir unggah surat keterangan resmi

**CREATE** `frontend/features/leave/letter-upload-form.tsx` · `LetterUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `LetterUploadForm` bagi karyawan untuk mengunggah berkas surat keterangan resmi pada tugas LV-012. Komponen memanggil fungsi `uploadLetter` dari `@/lib/api` dan menampilkan pesan galat jika proses gagal.

**Alasan:** Memenuhi tugas user task LV-012 'Unggah surat keterangan' pada alur cuti khusus urusan resmi.

```tsx
import { useState, type FormEvent } from "react";
import { uploadLetter, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function LetterUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadLetter(actorId, requestId, filePath);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-card" onSubmit={handleSubmit}>
      <h3>Unggah Surat Keterangan Resmi</h3>
      <input type="text" placeholder="Nama berkas / path surat keterangan" required value={filePath} onChange={(e) => setFilePath(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input file path untuk surat keterangan resmi.
- Memanggil `uploadLetter(actorId, requestId, filePath)` saat disubmit.
- Menampilkan indikator proses dan menangani pesan error dengan benar.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir unggah undangan acara keluarga

**CREATE** `frontend/features/leave/event-invitation-upload-form.tsx` · `EventInvitationUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `EventInvitationUploadForm` bagi karyawan untuk mengunggah dokumen undangan acara pada langkah LV-013. Komponen memanggil fungsi `uploadEventInvitation` dari `@/lib/api` dan menjalankan callback saat berhasil.

**Alasan:** Memenuhi tugas antarmuka user task LV-013 'Unggah undangan acara' pada cabang cuti khusus.

```tsx
import { useState, type FormEvent } from "react";
import { uploadEventInvitation, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: () => void;
}

export function EventInvitationUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadEventInvitation(actorId, requestId, filePath);
      onUploaded();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-card" onSubmit={handleSubmit}>
      <h3>Unggah Undangan Acara</h3>
      <input type="text" placeholder="Nama berkas / path undangan acara" required value={filePath} onChange={(e) => setFilePath(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Berkas"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan input teks path berkas undangan acara dan tombol submit.
- Memanggil `uploadEventInvitation(actorId, requestId, filePath)` saat formulir dikirim.
- Menampilkan pesan error jika server mengembalikan kegagalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan aturan CSS untuk jadwal rekan kerja yang cuti bersamaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Definisikan style CSS untuk kontainer `.leave-review__peers`, label `.leave-review__peers-label`, dan daftar `.leave-review__peers-list` di `frontend/features/leave/leave.css` menggunakan token warna dan spacing yang konsisten dengan desain sistem.

**Alasan:** Memberikan tata letak dan hierarki visual yang jelas untuk informasi jadwal rekan kerja yang bersamaan pada peninjauan cuti (LV-030).

```css
.leave-review__peers {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
.leave-review__peers-label {
  font-weight: 600;
  color: var(--color-ink);
  display: block;
  margin-bottom: 4px;
}
.leave-review__peers-list {
  margin: 0;
  padding-left: 18px;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Kotak jadwal rekan tampil dengan border dan background sesuai token sistem.
- Teks label berbobot tebal dan kontras.
- Daftar rekan tidak keluar dari batas kartu peninjauan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

#### S17. Tambahkan aturan styling formulir unggah lampiran dan status dokumen

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S11, S12, S13, S14, S15

Perbarui `frontend/features/leave/leave.css` dengan menambahkan style untuk `.leave-upload-section`, `.leave-upload-card`, `.leave-error`, serta status badge dokumen `.leave-status--awaiting_attachment` dan indikator jenis dokumen lampiran.

**Alasan:** Menyediakan tampilan seragam untuk form pengunggahan berkas (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) serta penanda status antarmuka pengguna.

```css
.leave-upload-section {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}
.leave-upload-card {
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  display: grid;
  gap: 12px;
}
.leave-upload-card h3 {
  margin: 0;
  font-size: 1.125rem;
  color: var(--color-ink);
}
.leave-status--awaiting_attachment {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

**Kriteria penerimaan:**

- Kartu pengunggahan dokumen memiliki styling card yang konsisten dengan komponen form lainnya.
- Status `awaiting_attachment` memiliki warna teks dan latar status pending yang jelas.
- Pesan error tampil dengan warna rejected.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Perbarui pengujian LeaveRequestForm untuk pemilihan jenis cuti khusus dan opsi dokumen

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan unit test pada `leave-request-form.test.tsx` untuk menguji pemilihan jenis cuti 'Khusus' dan variasi checkbox dokumen lampiran (surat dokter, surat keterangan resmi, undangan acara). Uji juga penolakan form saat jenis cuti khusus dipilih tanpa satu pun dokumen lampiran dicentang.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, form harus mengirimkan field `leaveType` beserta nilai boolean dokumen lampiran ke API `submitLeaveRequest`, dan memvalidasi edge case ketika jenis cuti khusus tidak memiliki dokumen yang dipilih.

```tsx
it("submits special leave with selected attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit dan kontrol");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Sakit dan kontrol",
    leaveType: "khusus",
    lampiranSakit: true,
    lampiranUrusanResmi: false,
    lampiranAcaraKeluarga: false,
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemilihan jenis cuti 'khusus' dan opsi checkbox lampiran terkirim dengan benar ke `submitLeaveRequest`.
- Pengujian memvalidasi bahwa error form muncul dan API tidak dipanggil jika jenis cuti 'khusus' dipilih tanpa mencentang satu pun dokumen.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui pengujian domain NewRequest untuk jenis cuti khusus dan kombinasi lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui pemanggilan `domain.NewRequest` di `leave_request_test.go` agar menyertakan parameter `leaveType` dan flag dokumen lampiran. Tambahkan test case pengujian pembuatan cuti khusus dengan kombinasi lampiran valid (hanya sakit, hanya urusan resmi, hanya acara keluarga, serta kombinasi multi-lampiran) dan edge case kegagalan saat jenis cuti tidak valid atau jenis cuti khusus tanpa dokumen lampiran.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, entitas domain `NewRequest` telah diperbarui dengan validasi `LeaveType` dan syarat minimal satu lampiran pada cuti khusus.

```go
func TestNewRequestSpecialLeaveBranches(t *testing.T) {
	cases := []struct {
		name          string
		leaveType     LeaveType
		sakit, resmi, acara bool
		wantErr       error
	}{
		{"annual default valid", LeaveTypeAnnual, false, false, false, nil},
		{"special with doctor letter", LeaveTypeSpecial, true, false, false, nil},
		{"special with official letter", LeaveTypeSpecial, false, true, false, nil},
		{"special with event invitation", LeaveTypeSpecial, false, false, true, nil},
		{"special with multiple attachments", LeaveTypeSpecial, true, true, true, nil},
		{"special with no attachments", LeaveTypeSpecial, false, false, false, ErrSpecialAttachmentEmpty},
		{"invalid leave type", LeaveType("lainnya"), false, false, false, ErrInvalidLeaveType},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := NewRequest(rina, day(17), day(19), "Alasan khusus", c.leaveType, c.sakit, c.resmi, c.acara, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil && got.LeaveType != c.leaveType {
				t.Fatalf("want leaveType %s, got %s", c.leaveType, got.LeaveType)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua pemanggilan `NewRequest` eksisting diuji dengan parameter baru tanpa compile error.
- Terdapat pengujian untuk setiap luaran inklusif cabang dokumen cuti khusus.
- Pengujian memastikan error `ErrSpecialAttachmentEmpty` dikembalikan jika cuti khusus tidak menyertakan dokumen lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S20. Perbarui unit test Service untuk submit cuti khusus, trace jadwal tim, dan unggah lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16, S17

Menambahkan skenario pengujian pada `service_test.go`: 1) Cuti tahunan otomatis menghasilkan event trace `TraceCheckSchedule` (LV-030). 2) Cuti khusus dengan lampiran berhasil disimpan dengan status submitted. 3) Pemanggilan `UploadAttachment` untuk surat dokter dan surat keterangan memvalidasi otorisasi pemohon, status permintaan, dan penyimpanan lampiran.

**Alasan:** Sesuai alur use case BPMN dan keputusan analis untuk C1, C2, C3, C4, dan C5 pada layer service pengajuan cuti dan pengunggahan berkas oleh pemohon.

```go
func TestSubmitChecksScheduleForAnnualAndTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Tahunan", LeaveType: "tahunan",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceCheckSchedule {
		t.Fatalf("want LV-030 event, got %+v", store.Log)
	}
	_ = got
}

func TestUploadAttachmentValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti sakit",
		LeaveType: "khusus", LampiranSakit: true,
	})
	err := svc.UploadAttachment(context.Background(), "e-budi", req.ID, "surat_dokter", "/files/doc.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("non-owner should be forbidden, got %v", err)
	}
	err = svc.UploadAttachment(context.Background(), "e-rina", req.ID, "surat_dokter", "/files/doc.pdf")
	if err != nil {
		t.Fatalf("owner upload should succeed, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan menghasilkan event log dengan trace `LV-030` (`TraceCheckSchedule`).
- `UploadAttachment` menolak aktor yang bukan pemilik/pemohon pengajuan dengan `ErrForbidden`.
- `UploadAttachment` berhasil saat dipanggil oleh pemohon dengan status yang valid.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Perbarui unit test LeaveReviewPanel untuk menampilkan jadwal rekan kerja bersamaan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian pada `leave-review-panel.test.tsx` untuk memverifikasi komponen menampilkan daftar rekan tim yang cutinya sudah disetujui pada tanggal yang sama jika ada `overlappingPeers`, serta menampilkan pesan bahwa tidak ada rekan yang cuti bersamaan jika daftarnya kosong.

**Alasan:** Sesuai keputusan analis untuk C3 dan catatan BPMN pada tugas periksa jadwal tim ('Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan.').

```tsx
it("renders overlapping peer leaves when present", () => {
  const reqWithPeers: api.LeaveRequest = {
    ...base,
    overlappingPeers: [
      { id: "e-dimas", name: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-18T00:00:00Z" },
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithPeers]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Rekan cuti di tanggal sama:/i)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});

it("renders no peer leave message when overlapping peers list is empty", () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[{ ...base, overlappingPeers: [] }]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Tidak ada rekan tim cuti bersamaan/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan elemen rekan yang cuti bersamaan ketika data `overlappingPeers` tersedia.
- Komponen menampilkan placeholder teks ketika tidak ada rekan yang cuti bersamaan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Buat unit test komponen DoctorLetterUploadForm

**CREATE** `frontend/features/leave/doctor-letter-upload-form.test.tsx` · `DoctorLetterUploadForm` · disimpulkan · 95%

Bergantung pada: S17

Membuat pengujian komponen `DoctorLetterUploadForm` menggunakan `@testing-library/react` dan Vitest. Menguji pengisian form file path, pemanggilan client API `uploadDoctorLetter`, pemanggilan callback `onUploaded`, serta penampilan pesan error ketika pemanggilan API gagal.

**Alasan:** Sesuai keputusan analis untuk C4, pengujian UI diperlukan untuk memverifikasi interaksi form pengunggahan surat dokter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorLetterUploadForm } from "./doctor-letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("DoctorLetterUploadForm", () => {
  it("uploads doctor letter and triggers callback on success", async () => {
    const uploadMock = vi.spyOn(api, "uploadDoctorLetter").mockResolvedValue(undefined);
    const onUploaded = vi.fn();
    render(<DoctorLetterUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "/docs/surat-dokter.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "/docs/surat-dokter.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });

  it("shows error message when upload fails", async () => {
    vi.spyOn(api, "uploadDoctorLetter").mockRejectedValue(new api.APIError(422, "INVALID", "Berkas tidak valid"));
    render(<DoctorLetterUploadForm actorId="e-rina" requestId="r1" onUploaded={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "bad.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Berkas tidak valid");
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemanggilan `uploadDoctorLetter` dengan actorId, requestId, dan path file yang sesuai.
- Callback `onUploaded` dipanggil saat pengunggahan sukses.
- Pesan error tampil di layar ketika API mengembalikan kegagalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Perbarui handler_test.go untuk endpoint upload surat keterangan dan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S17

Menambahkan test case pada `handler_test.go` untuk menguji pemanggilan HTTP POST ke `/api/v1/leave-requests/{id}/letter` dan `/api/v1/leave-requests/{id}/attachments/event-invitation`. Menguji skenario pengunggahan berhasil (status 200 OK), penolakan akses aktor bukan pemohon (status 403 Forbidden), dan pemetaan error payload tidak valid.

**Alasan:** Sesuai keputusan analis untuk C5 dan C6, endpoint HTTP adapter untuk upload surat keterangan dan undangan acara harus diverifikasi integrasinya terhadap HTTP handler.

```go
func TestUploadLetterAndInvitationHandlers(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan keluarga","leaveType":"khusus","lampiranUrusanResmi":true,"lampiranAcaraKeluarga":true}`)
	id := body["data"].(map[string]any)["id"].(string)

	// Other actor cannot upload
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/letter", "e-dimas", `{"filePath":"/docs/surat.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Owner uploads letter
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/letter", "e-rina", `{"filePath":"/docs/surat.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for letter, got %d", code)
	}

	// Owner uploads event invitation
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/event-invitation", "e-rina", `{"filePath":"/docs/undangan.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for invitation, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint `/api/v1/leave-requests/{id}/letter` mengembalikan 200 OK untuk pemohon yang valid.
- Endpoint `/api/v1/leave-requests/{id}/attachments/event-invitation` mengembalikan 200 OK untuk pemohon yang valid.
- Kedua endpoint menolak aktor lain dengan status 403 Forbidden.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Buat unit test komponen LetterUploadForm

**CREATE** `frontend/features/leave/letter-upload-form.test.tsx` · `LetterUploadForm` · disimpulkan · 95%

Bergantung pada: S17

Membuat pengujian komponen `LetterUploadForm` menggunakan `@testing-library/react` dan Vitest. Menguji masukan file path, pemanggilan client API `uploadLetter`, pemanggilan callback `onUploaded`, dan penampilan pesan galat jika proses gagal.

**Alasan:** Sesuai keputusan analis untuk C5, formulir pengunggahan surat keterangan resmi memerlukan pengujian komponen UI tersendiri.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LetterUploadForm } from "./letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("LetterUploadForm", () => {
  it("uploads official letter and triggers callback on success", async () => {
    const uploadMock = vi.spyOn(api, "uploadLetter").mockResolvedValue(undefined);
    const onUploaded = vi.fn();
    render(<LetterUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "/docs/keterangan.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "/docs/keterangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });

  it("displays error message when letter upload fails", async () => {
    vi.spyOn(api, "uploadLetter").mockRejectedValue(new Error("Gagal mengunggah"));
    render(<LetterUploadForm actorId="e-rina" requestId="r1" onUploaded={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "err.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemanggilan `uploadLetter` dengan parameter yang benar saat form diisi dan tombol ditekan.
- Callback `onUploaded` terpanggil saat pengunggahan berhasil.
- Komponen menampilkan pesan error ketika terjadi penolakan dari API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S25. Buat unit test komponen EventInvitationUploadForm

**CREATE** `frontend/features/leave/event-invitation-upload-form.test.tsx` · `EventInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S17

Membuat pengujian unit untuk komponen `EventInvitationUploadForm` menggunakan `@testing-library/react` dan Vitest. Menguji pengisian form berkas undangan acara, pemanggilan fungsi `uploadEventInvitation`, eksekusi callback `onUploaded`, dan penanganan status error pada tampilan formulir.

**Alasan:** Sesuai keputusan analis untuk C6, pengujian komponen UI untuk pengunggahan undangan acara memastikan perilaku form bekerja sebagaimana mestinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EventInvitationUploadForm } from "./event-invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("EventInvitationUploadForm", () => {
  it("uploads event invitation and calls onUploaded callback", async () => {
    const uploadMock = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue(undefined);
    const onUploaded = vi.fn();
    render(<EventInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "/docs/undangan.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "/docs/undangan.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });

  it("shows alert when upload fails", async () => {
    vi.spyOn(api, "uploadEventInvitation").mockRejectedValue(new api.APIError(500, "SERVER_ERROR", "Gagal unggah"));
    render(<EventInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/nama berkas \/ path/i), "invitation.pdf");
    await user.click(screen.getByRole("button", { name: /unggah berkas/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Gagal unggah");
  });
});
```

**Kriteria penerimaan:**

- Formulir memicu pemanggilan `uploadEventInvitation` dengan data berkas yang dimasukkan pemohon.
- Komponen mengeksekusi callback `onUploaded` setelah request berhasil diselesaikan.
- Pesan error tampil dalam elemen dengan role alert saat API gagal merespons sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S18, S19, S20)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S18, S19, S20)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4, S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `db.result`: ditangani (S3)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S20)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S20, S23)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S23)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S25)

## Asumsi

- Cuti tahunan adalah nilai bawaan (default) jika jenis cuti tidak diisi secara spesifik.
- Detail routing OR dokumen pendukung (C2, C4, C5, C6) dan tugas 'Periksa jadwal tim' (C3) dikerjakan dalam ruang lingkup perubahan lainnya.
- Pilihan jenis cuti khusus dan opsi dokumen yang dibutuhkan (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ditentukan oleh karyawan saat mengisi form pengajuan cuti awal (LV-001).
- Jadwal tim diperiksa berdasarkan permintaan cuti lain yang berstatus APPROVED yang bertabrakan (overlapping) dengan rentang tanggal pengajuan.
- Tampilan rekan yang cuti di tanggal yang sama disajikan pada langkah berikutnya yaitu 'Tinjau permintaan cuti' (LV-002) untuk membantu atasan membuat keputusan.
- Surat dokter diunggah dalam format berkas dokumen/gambar dan disimpan tautan berkasnya ke basis data.
- Pengunggahan surat dokter hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti yang bersangkutan.
- Surat keterangan diunggah oleh karyawan yang mengajukan cuti sebelum atasan melakukan tinjauan.
- Format penyimpanan dokumen dapat berupa referensi URL atau data file yang disimpan bersama ID permohonan cuti.
- Pengunggahan dokumen undangan acara dilakukan setelah formulir pengajuan cuti khusus tersimpan atau sebagai bagian berkas lampiran pendukung pengajuan terkait.
- File disimpan sebagai metadata/path referensi dokumen di tabel pendukung atau kolom lampiran leave_requests.

## Risiko

- Format penyimpanan file attachment (lokal vs object storage path) belum didefinisikan secara eksplisit pada diagram BPMN.
- Belum adanya batasan spesifikasi ukuran dan format file upload dalam catatan BPMN; implementasi API mengasumsikan input path/referensi berkas teks untuk demo saat ini.
- Apakah permohonan cuti khusus dapat ditinjau oleh atasan sebelum seluruh lampiran dokumen yang dipilih pemohon selesai diunggah (apakah gateway R2 bertindak sebagai blocking join di backend)?
- Apakah format atau batas ukuran file lampiran (file upload fisik vs representasi string path) dibatasi oleh sistem?
- Format payload file saat ini dikirimkan dalam bentuk JSON path string ('filePath') mengikuti mock/exemplar handler API; jika di masa mendatang dibutuhkan format multipart/form-data untuk file binary sesungguhnya, pengujian handler dan form UI perlu disesuaikan kembali.
- Apakah permohonan cuti khusus yang membutuhkan lebih dari satu dokumen lampiran langsung berpindah ke status 'SUBMITTED' setelah dokumen pertama diunggah, ataukah sistem wajib menunggu seluruh dokumen lampiran yang dicentang diunggah lengkap sebelum dapat ditinjau oleh Atasan?
- Apakah pemohon diizinkan mengunggah ulang dokumen lampiran jika salah memilih berkas sebelum atasan mengambil keputusan peninjauan cuti?
- Apakah permohonan cuti khusus yang belum mengunggah seluruh dokumen lampiran terpilih boleh dibatalkan sendiri oleh pemohon?

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- item: a style step cannot address this checklist item (`style`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestSpecialLeave`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitSpecialAndUploadAttachments`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadAttachmentEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 170696 tokens · 179 s
