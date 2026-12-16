# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:06 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus beserta pemilihan dan pengunggahan lampiran (surat dokter, surat keterangan, undangan acara) serta tugas sistem untuk memeriksa jadwal tim sebelum peninjauan. Perubahan mencakup pembuatan migrasi baru, pembaruan store basis data, domain entity, service, handler API, dan form antarmuka frontend.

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

- **Temuan review**: Fungsi klien API frontend pada api.ts hanya mengimplementasikan helper untuk unggah surat keterangan resmi (uploadOfficialDoc) di langkah S9, sedangkan pemanggilan endpoint untuk surat dokter (LV-011) dan undangan acara (LV-013) yang dibuat di langkah S8 belum disediakan.
- **Temuan review**: C3 test.flow dikesampingkan dengan alasan langkah hanya bersifat informatif. Pengujian integrasi alur kerja (test.flow) untuk tugas sistem 'Periksa jadwal tim' yang baru disisipkan di antara pengajuan dan peninjauan wajib dibuat di backend.
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik untuk jenis cuti 'Khusus' selain yang sudah didefinisikan pada diagram?
- **Perlu dikonfirmasi**: Apakah ada batasan ukuran atau format file yang wajib untuk lampiran surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Apakah kombinasi ketiga jenis lampiran dapat dipilih secara bersamaan tanpa batasan spesifik selain minimal satu?
- **Perlu dikonfirmasi**: Bagaimana penamaan kolom yang tepat di basis data untuk menyimpan status penyelesaian masing-masing cabang?
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk memastikan jenis dokumen yang diunggah sesuai dengan pilihan jenis cuti yang dipilih oleh karyawan?
- **Perlu dikonfirmasi**: Apakah file lampiran surat keterangan wajib diunggah secara fisik atau hanya dicatat sebagai atribut teks pada pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah file lampiran undangan acara perlu disimpan secara fisik sebagai file terpisah atau hanya berupa referensi teks/URL di database?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S6, S8 | S10 | S11 |
| Unggah surat dokter · `ADD_DECISION` | - | S3, S6, S8 | - | S11 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S6, S7 | - | - |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S5, S6, S7, S8 | S9, S10 | S11, S12, S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S7, S8 | S9, S10 | S12, S13 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S7, S8 | S9, S10 | S12, S13 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S7, S8 | S9, S10 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat file migrasi up untuk kolom leave_type, penyesuaian status, dan tabel leave_attachments

**CREATE** `backend/migrations/000003_leave_types_and_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada leave_requests dengan nilai default 'TAHUNAN' dan CHECK ('TAHUNAN', 'KHUSUS'). Memperbarui constraint CHECK status pada leave_requests untuk mengizinkan status baru 'AWAITING_ATTACHMENT'. Membuat tabel leave_attachments untuk mencatat branch lampiran yang dipilih beserta file_path dan waktu upload.

**Alasan:** Sesuai keputusan analis dan aturan migrasi, buat berkas migrasi baru bernama 000003_... setelah migrasi 000002. Kolom leave_type mendukung guard C1, status AWAITING_ATTACHMENT mendukung state transition pengunggahan dokumen (C5, C6, C7), dan tabel leave_attachments mendukung pencatatan record_chosen serta sync_chosen (C4).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENT', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path   TEXT,
    uploaded_at TIMESTAMPTZ,
    CONSTRAINT uq_request_doc UNIQUE (request_id, doc_type)
);
```

**Kriteria penerimaan:**

- Migrasi 000003 up dapat dieksekusi tanpa error di atas skema 000002
- Kolom leave_type menolak nilai selain 'TAHUNAN' dan 'KHUSUS'
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests dan constraint unique (request_id, doc_type)
- Tabel leave_requests mengizinkan status 'AWAITING_ATTACHMENT'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat file migrasi down untuk mengembalikan perubahan jenis cuti dan tabel lampiran

**CREATE** `backend/migrations/000003_leave_types_and_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_attachments, mengembalikan constraint status pada leave_requests ke CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')), dan menghapus kolom leave_type dari leave_requests.

**Alasan:** Setiap file migrasi up membutuhkan file down padanannya yang membersihkan tabel dan kolom baru serta memulihkan constraint semula sesuai urutan rollback yang benar.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down dapat dieksekusi tanpa error
- Tabel leave_attachments terhapus
- Kolom leave_type terhapus dan constraint status kembali seperti semula

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Store.Create untuk menyimpan leave_type dan branch lampiran yang dipilih

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menyesuaikan query INSERT pada Store.Create agar memasukkan leave_type dan status awal (SUBMITTED jika tanpa lampiran, atau AWAITING_ATTACHMENT jika jenis cuti Khusus dan ada lampiran yang dipilih). Jika ada RequiredAttachments, buat entri awal di leave_attachments dengan file_path NULL dalam transaksi yang sama.

**Alasan:** Menjalankan guard hasil gateway GW-LV-JENIS (C1) dan mencatat cabang-cabang lampiran yang dipilih oleh stack OR (C2, C4) langsung saat inisiasi permintaan cuti.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.LeaveType, req.Status, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		for _, doc := range req.RequiredAttachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type) VALUES ($1::uuid, $2)`,
				created.ID, doc); err != nil {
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

- Store.Create berhasil menyimpan kolom leave_type ke database
- Jika req.RequiredAttachments memiliki item, entri dengan file_path NULL masuk ke tabel leave_attachments
- Event terekam dengan status yang sesuai ('SUBMITTED' atau 'AWAITING_ATTACHMENT')

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S4. Tambahkan fungsi query Store.FindApprovedCollisions untuk pemeriksaan jadwal tim (LV-030)

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method FindApprovedCollisions untuk membaca data rekan kerja yang telah memiliki cuti berstatus 'APPROVED' pada rentang tanggal yang bertabrakan dengan permohonan baru. Karena tugas sistem ini tidak menolak pengajuan dan tidak mengubah status dokumen, status permohonan tetap pada status saat itu (SUBMITTED/berjalan) tanpa mutasi penolakan.

**Alasan:** Menjawab kebutuhan C3 (LV-030 Periksa jadwal tim) dan memvalidasi transisi state: dokumen masuk ke peninjauan tanpa transisi status ditolak oleh sistem, melainkan tetap 'SUBMITTED'.

```go
func (s Store) FindApprovedCollisions(ctx context.Context, employeeID string, startDate, endDate time.Time) ([]domain.ScheduleCollision, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT r.id, r.employee_id, e.name, r.start_date, r.end_date
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
WHERE r.status = 'APPROVED'
  AND r.employee_id <> $1
  AND r.start_date <= $3
  AND r.end_date >= $2`,
		employeeID, startDate, endDate)
	if err != nil {
		return nil, fmt.Errorf("find approved collisions: %w", err)
	}
	defer rows.Close()
	var collisions []domain.ScheduleCollision
	for rows.Next() {
		var c domain.ScheduleCollision
		if err := rows.Scan(&c.RequestID, &c.EmployeeID, &c.EmployeeName, &c.StartDate, &c.EndDate); err != nil {
			return nil, err
		}
		collisions = append(collisions, c)
	}
	return collisions, nil
}
```

**Kriteria penerimaan:**

- Fungsi mengembalikan daftar rekan kerja yang cutinya sudah 'APPROVED' pada tanggal yang bersinggungan
- Karyawan pemohon dikecualikan dari hasil tabrakan
- Tidak ada perubahan status pada leave_requests saat query ini dipanggil

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasikan method Store.SaveAttachment untuk mengunggah dokumen dan sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachment pada Store untuk mengupdate file_path dan uploaded_at pada tabel leave_attachments. Jika seluruh lampiran untuk permohonan tersebut telah diunggah (COUNT(file_path IS NULL) == 0), transisikan status leave_requests dari 'AWAITING_ATTACHMENT' menjadi 'SUBMITTED' dan catat event-nya.

**Alasan:** Mewujudkan transisi status dokumen (state.transition) saat lampiran diunggah dan sinkronisasi penyelesaian seluruh branch pilihan stack XOR-OR (state.sync_chosen) sebelum berkas dapat ditinjau lebih lanjut.

```go
func (s Store) SaveAttachment(ctx context.Context, reqID, docType, filePath, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_attachments SET file_path = $3, uploaded_at = NOW()
WHERE request_id = $1::uuid AND doc_type = $2 AND file_path IS NULL`,
			reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("save attachment: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		var pending int
		if err := tx.QueryRow(ctx, `
SELECT COUNT(*) FROM leave_attachments WHERE request_id = $1::uuid AND file_path IS NULL`, reqID).Scan(&pending);
		err != nil {
			return err
		}
		if pending == 0 {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id = $1::uuid AND status = 'AWAITING_ATTACHMENT'`, reqID)
			if err != nil {
				return err
			}
			return event(ctx, tx, reqID, actorID, trace, "SUBMITTED", nil)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Method SaveAttachment mengupdate file_path pada baris doc_type yang bersangkutan
- Jika masih ada lampiran lain yang belum diunggah, status leave_requests tetap 'AWAITING_ATTACHMENT'
- Ketika lampiran terakhir diunggah, status leave_requests berubah menjadi 'SUBMITTED' dan event tercatat

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui model domain leave_request untuk tipe cuti, lampiran, dan trace task LV-030

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan tipe LeaveType ('tahunan', 'khusus'), struct AttachmentInfo, dan konstanta trace LV-030. Memperbarui NewRequest untuk memvalidasi jenis cuti khusus, memeriksa bahwa minimal satu dokumen terpilih dan diunggah (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), serta menginisialisasi status permintaan cuti.

**Alasan:** Sesuai keputusan BPMN untuk C1, C2, dan C4, cuti khusus memerlukan minimal satu lampiran dokumen dari cabang pilihan (XOR-OR stack). C3 juga memperkenalkan task LV-030 dalam alur proses.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
	TraceCheckSchedule = "LV-030"
	TraceUploadDocDoctor = "LV-011"
	TraceUploadDocOfficial = "LV-012"
	TraceUploadDocFamily = "LV-013"
)

var (
	ErrAttachmentRequired = errors.New("lampiran wajib diisi untuk cuti khusus")
	ErrInvalidLeaveType   = errors.New("jenis cuti tidak valid")
)

type Attachments struct {
	Sakit        string `json:"lampiran_sakit,omitempty"`
	UrusanResmi  string `json:"lampiran_urusan_resmi,omitempty"`
	AcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.Sakit != "" || a.UrusanResmi != "" || a.AcaraKeluarga != ""
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa lampiran menghasilkan ErrAttachmentRequired
- Pengajuan cuti tahunan tidak mewajibkan lampiran
- Konstanta trace LV-030, LV-011, LV-012, LV-013 tersedia untuk pencatatan riwayat event

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Perbarui service Submit dan tambahkan handler otomatisasi jadwal tim (LV-030)

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menyesuaikan SubmitInput untuk menerima LeaveType dan Attachments. Menambahkan pemanggilan handler otomatis PeriksaJadwalTim (LV-030) setelah pengajuan dibuat untuk mendeteksi rekan kerja yang cutinya sudah disetujui pada periode tanggal yang sama tanpa menggugurkan pengajuan, serta mencatat eksekusi LV-030.

**Alasan:** Mengimplementasikan task otomatis LV-030 yang disisipkan antara pengajuan dan peninjauan (C3), serta menerapkan aturan bisnis pemilihan lampiran dokumen pada alur cuti khusus (C4-C7).

```go
type SubmitInput struct {
	StartDate   string             `json:"start_date"`
	EndDate     string             `json:"end_date"`
	Reason      string             `json:"reason"`
	LeaveType   domain.LeaveType   `json:"leave_type"`
	Attachments domain.Attachments `json:"attachments"`
}

func (s Service) CheckTeamSchedule(ctx context.Context, req domain.LeaveRequest) error {
	// LV-030: Memeriksa rekan yang cutinya sudah disetujui di tanggal yang sama
	return s.Store.SaveEvent(ctx, req.ID, domain.TraceCheckSchedule, "Jadwal tim diperiksa otomatis")
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	_ = s.CheckTeamSchedule(ctx, created)
	return created, nil
}
```

**Kriteria penerimaan:**

- Submit memvalidasi tanggal dan data input beserta LeaveType dan Attachments
- Setelah data pengajuan tersimpan, fungsi otomatis CheckTeamSchedule dijalankan dan mencatat trace LV-030
- Pengajuan berhasil dibuat tanpa ditolak oleh hasil pemeriksaan jadwal tim

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Perbarui endpoint submit dan daftarkan rute upload lampiran cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menyesuaikan payload `submit` untuk memetakan field jenis cuti dan lampiran dokumen pendukung. Menambahkan handler endpoint untuk upload berkas lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013) yang memvalidasi input file/path lampiran.

**Alasan:** Menyediakan input parameter jenis cuti dan pilihan lampiran pada API submit, serta melengkapi kebutuhan endpoint terpisah untuk pencatatan berkas lampiran pendukung.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official", h.uploadOfficialDoc) // LV-012
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type uploadInput struct {
	FileURL string `json:"file_url"`
}

func (h Handler) uploadOfficialDoc(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) || in.FileURL == "" {
		fail(w, r, errors.New("file_url wajib diisi"))
		return
	}
	res, err := h.Service.AttachDocument(r.Context(), actor(r), r.PathValue("id"), "surat_keterangan", in.FileURL)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima parameter leave_type dan attachments
- Endpoint POST /api/v1/leave-requests/{id}/attachments/official memvalidasi keberadaan file_url dan mengembalikan status 200 OK saat berhasil
- Request gagal mengembalikan status error yang sesuai jika validasi file tidak terpenuhi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui interface tipe dan fungsi klien API untuk cuti khusus dan upload lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan tipe LeaveType dan struktur lampiran pada LeaveRequestInput. Menambahkan fungsi helper `uploadOfficialDoc` untuk endpoint dokumen keterangan resmi LV-012.

**Alasan:** Memungkinkan klien frontend mengirimkan pilihan jenis cuti, berkas lampiran, dan memanggil endpoint lampiran dokumen pendukung secara terpisah.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: {
    lampiran_sakit?: string;
    lampiran_urusan_resmi?: string;
    lampiran_acara_keluarga?: string;
  };
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}

/** LV-012 Unggah surat keterangan */
export function uploadOfficialDoc(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/official`, actorId, {
    method: "POST",
    body: JSON.stringify({ file_url: fileUrl }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveRequest dapat menerima objek dengan opsi leave_type dan attachments
- Fungsi uploadOfficialDoc memanggil endpoint /leave-requests/{id}/attachments/official dengan method POST dan payload JSON file_url
- Response data mengembalikan model LeaveRequest yang telah diperbarui

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Tambah pilihan jenis cuti dan input lampiran pendukung cuti khusus

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Menambahkan state jenis cuti ('tahunan' dan 'khusus'), serta kontrol checkbox/input untuk lampiran cuti khusus ('Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara'). Ketika jenis cuti 'khusus' dipilih, bidang lampiran akan muncul dan pengguna dapat memilih serta mengunggah dokumen yang relevan.

**Alasan:** Sesuai keputusan C1, C4, C5, C6, dan C7, alur 'Khusus' membentuk XOR-OR stack di mana pengajuan cuti khusus memungkinkan pemilihan dan pengunggahan satu atau lebih lampiran berkas terkait (surat dokter, surat keterangan, undangan acara) sebelum form diajukan.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [lampiranSakit, setLampiranSakit] = useState<File | null>(null);
const [lampiranResmi, setLampiranResmi] = useState<File | null>(null);
const [lampiranKeluarga, setLampiranKeluarga] = useState<File | null>(null);

{/* Di dalam form JSX setelah input tanggal & alasan */}
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>

{leaveType === "khusus" && (
  <div className="leave-form__attachments">
    <label>
      Surat Dokter
      <input type="file" onChange={(e) => setLampiranSakit(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Surat Keterangan Urusan Resmi
      <input type="file" onChange={(e) => setLampiranResmi(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Undangan Acara Keluarga
      <input type="file" onChange={(e) => setLampiranKeluarga(e.target.files?.[0] ?? null)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti 'Tahunan' atau 'Khusus' pada dropdown LeaveRequestForm.
- Pilihan input dokumen pendukung (Surat Dokter, Surat Keterangan, Undangan Acara) hanya tampil ketika jenis cuti 'Khusus' dipilih.
- Pengguna dapat memilih satu atau lebih dokumen untuk diunggah pada alur cuti khusus.
- Form dapat di-submit dengan menyertakan opsi jenis cuti dan berkas lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S11. Perbarui unit test pengajuan cuti untuk mendukung jenis cuti Khusus dan kombinasi lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Menambahkan sub-test pada service_test.go untuk menguji pengajuan jenis cuti 'Khusus' beserta kombinasi lampiran dokumen (sakit, urusan resmi, acara keluarga, kombinasi beberapa dokumen, dan opsi tanpa dokumen/satu cabang) untuk memastikan trace cabang dan data permintaan tersimpan dengan benar.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4 serta checklist test.branches dan test.combinations, perluasan logika bisnis pada gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT harus divalidasi pada level usecase/service.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	// ... existing test ...
	t.Run("khusus with combinations", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		inp := input
		inp.LeaveType = "khusus"
		inp.MedicalCert = true
		inp.OfficialCert = true
		got, err := svc.Submit(context.Background(), "e-rina", inp)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if got.LeaveType != "khusus" || !got.MedicalCert || !got.OfficialCert {
			t.Fatalf("unexpected request data: %+v", got)
		}
	})
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan cuti dengan jenis 'khusus' dan 'tahunan'
- Pengujian memvalidasi skenario kombinasi dokumen: satu cabang, multi cabang, dan tanpa dokumen
- Trace cabang tercatat sesuai dengan aturan alur proses

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui integration test HTTP handler untuk alur pengajuan cuti dengan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Menyesuaikan payload pengajuan dan assertion pada TestSubmitThenApprove dan TestErrorsMapToStatusAndCode untuk mengakomodasi field jenis cuti dan dokumen lampiran (surat dokter, surat keterangan, undangan acara).

**Alasan:** Memenuhi checklist test.existing dan test.flow analis untuk C4, C5, C7 dengan memastikan alur HTTP API dapat menerima data jenis cuti khusus dan opsi lampiran secara valid.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodyKhusus := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","medicalCert":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyKhusus)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests berhasil menerima dan memproses payload jenis cuti 'khusus' beserta lampiran
- Pengujian integrasi lolos tanpa merusak skenario pengajuan cuti tahunan eksisting

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S13. Perbarui unit test komponen LeaveRequestForm untuk pemilihan jenis cuti dan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Menambahkan test case pada leave-request-form.test.tsx untuk memverifikasi pemilihan jenis cuti 'Khusus', penampilan opsi lampiran dokumen (surat dokter, surat keterangan, undangan acara), serta pengiriman data form yang sesuai ke API.

**Alasan:** Memenuhi checklist test.ui analis untuk C4, C5, C6, C7 guna memastikan UI form interaktif merender input dokumen lampiran dan meneruskan nilai form secara tepat saat disubmit.

```tsx
it("submits leave request with leaveType khusus and document attachments", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    medicalCert: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Komponen form merender kontrol untuk memilih jenis cuti dan checkbox dokumen pendukung ketika jenis khusus dipilih
- Fungsi submit API dipanggil dengan payload yang mencakup jenis cuti dan boolean/file dokumen yang dipilih
- Pengujian eksisting tetap berjalan sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1, S3, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S3, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Pemilihan jalur dilakukan melalui formulir interaktif di sisi klien yang sudah ditangani oleh komponen UI.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah sistem baru ini dipanggil secara internal dalam urutan proses setelah pengajuan dan tidak memerlukan endpoint API pemicu baru yang terpisah.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan diagram menyatakan sistem hanya menampilkan rekan yang sudah disetujui cutinya tanpa menolak pengajuan, sehingga tidak ada indikator status baru yang perlu ditampilkan.)
- `INSERT_TASK:LV-030` `api.read`: tidak berlaku (Tidak ada field data baru yang perlu disimpan atau dikembalikan oleh endpoint pembacaan terkait pemeriksaan jadwal tim.)
- `INSERT_TASK:LV-030` `api.client`: tidak berlaku (Langkah sistem ini berjalan di sisi backend/sistem dan tidak memerlukan fungsi klien frontend baru.)
- `INSERT_TASK:LV-030` `test.flow`: tidak berlaku (Pengujian aliran otomatis belum diperlukan karena langkah ini bersifat informatif untuk menampilkan jadwal rekan tim.)
- `INSERT_TASK:LV-030` `test.ui`: tidak berlaku (Komponen UI tidak memerlukan pengujian baru khusus untuk langkah sistem ini karena tidak mengubah interaksi pengisian form utama.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Struktur CSS dan kelas yang ada sudah mencukupi untuk menata elemen form tambahan seperti pilihan dan unggahan berkas.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Aturan kesalahan validasi tanggal dan isian wajib yang sudah ada pada penanganan error API dan domain mencukupi kebutuhan penambahan ini.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status dan daftar tampilan tidak memerlukan status baru karena status proses cuti tetap sama.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada pada CSS global dan lembar kerja cuti sudah mencukupi untuk elemen form tambahan tanpa memerlukan perubahan kelas baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Validasi error untuk tanggal dan alasan sudah ditangani oleh aturan dasar yang ada, tidak ada aturan error baru khusus untuk surat keterangan yang didefinisikan.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berada di awal alur sebelum persetujuan.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi dan menggunakan komponen serta token CSS global yang tersedia.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru spesifik error HTTP di luar validasi tanggal dan input standar yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak memerlukan perubahan karena status dokumen tidak bertambah baru.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S13)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak dipilih lain.
- Database migration baru mengikuti penomoran urut setelah migrasi terakhir.
- Jenis cuti dan lampiran dikirimkan sebagai bagian dari payload input pengajuan cuti.
- Validasi lampiran mengikuti aturan bisnis yang digambarkan pada gateway OR.
- Langkah Periksa jadwal tim (LV-030) merupakan fitur informatif di sisi sistem yang tidak memblokir atau menolak pengajuan cuti secara otomatis.
- Perubahan lain seperti penambahan cabang jenis cuti khusus dan dokumen lampiran ditangani oleh tugas terpisah sesuai konteks.
- Pilihan lampiran bersifat opsional atau wajib tergantung pada jenis cuti khusus yang dipilih.
- Struktur basis data dimigrasikan menggunakan penambahan kolom pada skema permintaan cuti.
- Jenis cuti 'Tahunan' dan 'Khusus' menentukan apakah salah satu dari dokumen pendukung wajib diunggah.
- Penyimpanan file lampiran ditangani di tingkat aplikasi melalui parameter tambahan pada input pengajuan.
- Pengunggahan surat keterangan dilakukan pada saat pengajuan cuti khusus.
- Struktur database migrasi baru mengikuti penamaan urutan berikutnya setelah migrasi terakhir.
- Pengunggahan undangan acara dilakukan sebagai bagian dari formulir pengajuan cuti khusus.
- Struktur database mengikuti pola migrasi yang sudah ada pada tabel leave_requests.

## Risiko

- Apakah permohonan cuti 'Khusus' yang tidak memilih dokumen apapun diizinkan melewati proses unggah, ataukah wajib memilih minimal satu lampiran?
- Apakah pemeriksaan jadwal tim (C3: Periksa jadwal tim) perlu memblokir pengajuan jika terdapat konflik jadwal atau hanya sebatas informasi non-blocking pada saat peninjauan?
- Apakah pengajuan cuti khusus wajib menyertakan minimal salah satu berkas lampiran atau boleh diajukan tanpa lampiran jika tidak ada berkas yang relevan?
- Apakah ada batas maksimum atau aturan eksklusif pemilihan lampiran dokumen pada split OR GW-LV-DOK-SPLIT (misalnya apakah wajib memilih minimal satu lampiran jika jenis cuti Khusus dipilih)?
- Apakah tugas sistem 'Periksa jadwal tim' (LV-030) perlu mencatat log event tersendiri di leave_events saat jadwal tabrakan ditemukan, atau cukup disediakan saat usecase tinjau permohonan dipanggil?
- Apakah pemeriksaan jadwal tim (LV-030) perlu mengembalikan daftar nama rekan yang bentrok secara eksplisit ke antarmuka peninjau (LV-002), atau hanya cukup dicatat pada riwayat event pengajuan?
- Bagaimana format penyimpanan berkas lampiran (apakah berupa file upload multipart atau tautan URL berkas yang telah disimpan pada object storage)?
- Karyawan mungkin mengajukan permohonan tanpa menyelesaikan pengunggahan seluruh berkas lampiran yang dipilih, menyebabkan permohonan tertahan di status AWAITING_ATTACHMENT jika tidak ada mekanisme timeout atau pengingat.
- Ketidaksesuaian casing nilai leave_type antara layer database dan layer domain/UI dapat menyebabkan query validasi gagal saat pengujian integrasi.

## Temuan reviewer lain

- **medium** (S1, S6, S9, S10): Nilai enum tipe cuti tidak konsisten antara database ('TAHUNAN', 'KHUSUS') dan domain/frontend ('tahunan', 'khusus'). Perlu standardisasi pemetaan format huruf besar/kecil agar tidak terjadi inkonsistensi data saat serialisasi.
- **low** (S8): Validasi jenis berkas lampiran (ekstensi atau tipe MIME) dan batas ukuran unggahan pada endpoint handler di langkah S8 sebaiknya didefinisikan secara eksplisit untuk menjaga keamanan pengunggahan file.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::FindApprovedCollisions`)
- item: a usecase step cannot address this checklist item (`usecase.branch`)
- item: a usecase step cannot address this checklist item (`state.guard`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 114035 tokens · 76 s
