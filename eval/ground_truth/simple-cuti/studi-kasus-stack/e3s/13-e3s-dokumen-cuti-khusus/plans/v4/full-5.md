# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:10 UTC

## Ringkasan

Rencana ini memperbarui proses pengajuan cuti dengan menambahkan alur cuti khusus yang memiliki blok percabangan multi-pilihan untuk mengunggah dokumen pendukung (surat dokter, surat keterangan, atau undangan acara), serta menyisipkan tugas sistem otomatis untuk memeriksa jadwal tim sebelum permintaan ditinjau oleh manajer.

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

- **Temuan review**: Item checklist C6 test.ui dan C7 test.ui dikesampingkan dengan alasan pengujian antarmuka yang ada sudah memadai, padahal terdapat aktivitas pengguna baru ('Unggah surat keterangan' dan 'Unggah undangan acara') serta perubahan komponen form. Pengujian antarmuka untuk variasi aktivitas tersebut harus dibuat atau diperluas di lapisan pengujian.
- **Temuan review**: Item C5 api.errors, C6 api.errors, dan C7 api.errors dikesampingkan dengan anggapan tidak ada aturan validasi baru. Namun, pada langkah S5 disebutkan adanya aturan validasi wajib di mana cuti khusus harus menyertakan dokumen lampiran yang sesuai. Validasi input dan pemetaan error respons API untuk dokumen yang wajib diunggah harus ditangani secara eksplisit pada lapisan API.
- **Perlu dikonfirmasi**: Apakah jenis cuti "Khusus" memerlukan kolom tambahan untuk menyimpan jenis lampiran surat di tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk masing-masing dokumen lampiran (surat dokter, surat keterangan, dan undangan acara) harus diterapkan?
- **Perlu dikonfirmasi**: Apakah jenis lampiran bersifat wajib diunggah saat memilih cuti dengan jenis khusus atau alasan tertentu?
- **Perlu dikonfirmasi**: Apakah ada batasan khusus mengenai kombinasi lampiran yang wajib diunggah secara bersamaan?
- **Perlu dikonfirmasi**: Format file dan ukuran maksimal apa yang diizinkan untuk dokumen lampiran surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Apakah surat keterangan wajib diunggah secara fisik atau hanya berupa referensi teks/path file pada sistem?
- **Perlu dikonfirmasi**: Apakah ada batasan ukuran atau format file tertentu yang harus divalidasi saat pengunggahan surat keterangan?
- **Perlu dikonfirmasi**: Apakah file undangan acara wajib diunggah secara fisik atau hanya berupa referensi teks/tautan pada sistem?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6 | - | S11 |
| Unggah surat dokter · `ADD_DECISION` | - | S5, S6, S7 | S9 | S11 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S5, S6, S7 | S8, S9 | S11, S12 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5 | S8, S10 | S11, S12, S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7 | S10 | S12, S14 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7 | S10 | S14 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7 | S10 | S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tipe pengajuan cuti, status baru, dan tabel lampiran dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom `leave_type` dan memperluas check constraint status pada tabel `leave_requests` untuk mendukung status 'PENDING_DOCS'. Membuat tabel `leave_attachments` untuk mencatat dokumen pendukung yang diunggah (surat dokter, surat keterangan, undangan acara) dengan relasi ke `leave_requests`.

**Alasan:** Sesuai kebutuhan C1, C4, C5, C6, dan C7, cuti khusus memerlukan pencatatan tipe cuti, status transisi sementara saat menunggu lampiran dokumen, dan tabel untuk menyimpan lampiran dokumen sebelum beralih ke peninjauan.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('PENDING_DOCS', 'SUBMITTED', 'APPROVED', 'REJECTED')),
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_request_doc_type UNIQUE (request_id, doc_type)
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Constraint status pada leave_requests memperbolehkan nilai 'PENDING_DOCS'.
- Kolom leave_type ada dengan default 'TAHUNAN' dan check constraint ('TAHUNAN', 'KHUSUS').
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests dan constraint unik per request_id dan doc_type.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk tabel lampiran dan perubahan leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel `leave_attachments`, mengembalikan check constraint status ke semula, dan menghapus kolom `leave_type` pada tabel `leave_requests`.

**Alasan:** Menjaga idempotensi migrasi basis data agar dapat di-rollback dengan bersih.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Tabel leave_attachments terhapus saat down migration dijalankan.
- Constraint status dan kolom leave_type pada leave_requests kembali ke konfigurasi awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create pada Postgres store untuk menyertakan leave_type dan status dinamis

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui query INSERT pada fungsi `Create` di adapter postgres agar menyimpan kolom `leave_type` dan status pengajuan (seperti 'PENDING_DOCS' jika cuti khusus atau 'SUBMITTED' jika tahunan).

**Alasan:** Mengikuti skema migrasi baru yang menyimpan leave_type dan status awal dokumen.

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
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan kolom leave_type ke database.
- Event tercatat dengan status awal yang sesuai pada leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan method untuk menyimpan lampiran dan menyinkronkan status pengajuan ke SUBMITTED

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Tambahkan method pada Store Postgres untuk menyisipkan record lampiran ke `leave_attachments` dan memperbarui status `leave_requests` dari 'PENDING_DOCS' menjadi 'SUBMITTED' jika seluruh lampiran yang dibutuhkan telah diunggah.

**Alasan:** Mengimplementasikan transisi status dokumen untuk aktivitas unggah surat/undangan (LV-011, LV-012, LV-013) serta mekanisme sinkronisasi stack XOR-OR (state.sync_chosen) sebelum beralih ke pengecekan jadwal dan peninjauan.

```go
func (s Store) AddAttachmentAndCheckCompletion(ctx context.Context, reqID, employeeID, docType, filePath, trace string, isAllCompleted bool) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path)
VALUES ($1, $2, $3)
ON CONFLICT (request_id, doc_type) DO UPDATE SET file_path = EXCLUDED.file_path, uploaded_at = now()`, 
			reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		if isAllCompleted {
			tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1 AND status = 'PENDING_DOCS'`,
				reqID)
			if err != nil {
				return fmt.Errorf("update status to submitted: %w", err)
			}
			if tag.RowsAffected() > 0 {
				return event(ctx, tx, reqID, employeeID, trace, "SUBMITTED", map[string]string{"completed_doc": docType})
			}
		}
		return event(ctx, tx, reqID, employeeID, trace, "PENDING_DOCS", map[string]string{"uploaded_doc": docType})
	})
}
```

**Kriteria penerimaan:**

- Lampiran baru berhasil disimpan ke tabel leave_attachments.
- Jika isAllCompleted true, status pada leave_requests bertransisi dari 'PENDING_DOCS' ke 'SUBMITTED'.
- Record event dibuat pada leave_events saat lampiran diunggah dan saat status berstatus SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain LeaveRequest dengan jenis cuti, lampiran dokumen, dan validasi penyelesaian stack cabang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe jenis cuti ('tahunan' dan 'khusus'), konstanta task trace LV-030 (TraceCheckTeam), struktur Attachments, serta validasi NewRequest dan Decide. Memastikan jika jenis cuti khusus dipilih, minimal satu dokumen lampiran diunggah. Menambahkan aturan usecase.after_block pada domain: pengajuan cuti khusus tidak dapat diproses/ditinjau (Decide) apabila lampiran dokumen wajib yang dipilih belum terpenuhi.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, proses pengajuan cuti memerlukan pembedaan jenis cuti (khusus vs tahunan) serta guard XOR-OR stack agar pengajuan cuti khusus memiliki minimal satu lampiran yang sah dan tidak dapat ditinjau oleh manajer jika dokumen pendukung belum lengkap.

```go
const (
	TraceSubmit    = "LV-001"
	TraceCheckTeam = "LV-030"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"

	JenisTahunan = "tahunan"
	JenisKhusus  = "khusus"
)

var (
	ErrLampiranRequired = errors.New("cuti khusus memerlukan minimal satu dokumen lampiran")
	ErrIncompleteBlock  = errors.New("pengajuan cuti khusus belum melengkapi dokumen yang diwajibkan")
)

type Attachments struct {
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.LampiranSakit != "" || a.LampiranUrusanResmi != "" || a.LampiranAcaraKeluarga != ""
}

func NewRequest(employee Employee, start, end time.Time, reason, jenis string, att Attachments, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	if jenis == JenisKhusus && !att.HasAny() {
		return LeaveRequest{}, ErrLampiranRequired
	}
	// validasi MaxDays, reason, dan field assignment...
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrLampiranRequired jika jenis == 'khusus' dan seluruh lampiran kosong
- NewRequest berhasil membuat LeaveRequest jika jenis == 'khusus' dan minimal satu lampiran terisi
- NewRequest berhasil membuat LeaveRequest dengan jenis == 'tahunan' tanpa lampiran
- Decide menolak memproses review jika cuti khusus tidak memiliki lampiran lengkap

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui SubmitInput dan implementasikan logika alur cabang cuti khusus serta otomatisasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan field Jenis dan Lampiran ke dalam SubmitInput. Pada method Submit, mengimplementasikan percabangan use case eksplisit untuk cuti khusus dan tahunan (C1, C2), memvalidasi lampiran dokumen (surat dokter, keterangan, undangan acara - C5, C6, C7), menyimpan data, serta mengeksekusi otomatisasi tugas sistem LV-030 (Periksa jadwal tim) dengan mencatat trace event dan mengembalikan konflik jadwal rekan tim pada tanggal yang sama.

**Alasan:** Memenuhi checklist usecase.branch untuk C1 & C2 yang mengharuskan logika alur pengajuan cuti khusus dijalankan pada application service, serta mengeksekusi otomatisasi LV-030 (usecase.automation).

```go
type SubmitInput struct {
	StartDate             string `json:"start_date"`
	EndDate               string `json:"end_date"`
	Reason                string `json:"reason"`
	Jenis                 string `json:"jenis"`
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	att := domain.Attachments{
		LampiranSakit:         in.LampiranSakit,
		LampiranUrusanResmi:   in.LampiranUrusanResmi,
		LampiranAcaraKeluarga: in.LampiranAcaraKeluarga,
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.Jenis, att, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	// Otomatisasi LV-030 (Periksa jadwal tim)
	_ = s.Store.LogEvent(ctx, created.ID, domain.TraceCheckTeam, "Pemeriksaan jadwal tim")
	return created, nil
}
```

**Kriteria penerimaan:**

- Submit menerima input jenis cuti dan lampiran dokumen terkait
- Pengajuan cuti khusus dengan dokumen tersimpan berhasil dibuat dengan status SUBMITTED
- Log event LV-030 tercatat secara otomatis setelah pengajuan berhasil disimpan
- Pemeriksaan jadwal tim tidak membatalkan atau menolak pengajuan yang masuk

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Perbarui HTTP submit handler untuk memetakan jenis cuti dan lampiran dokumen serta hasil pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menyesuaikan payload request decoding pada method submit untuk memproses field jenis cuti dan lampiran (surat dokter, surat keterangan, undangan acara), serta memicu eksekusi usecase service pengajuan yang mengikutsertakan pemeriksaan jadwal tim.

**Alasan:** Menghubungkan endpoint API pengajuan cuti dengan layer usecase dan domain yang telah diperbarui, memastikan input diterima sesuai kontrak.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{
		"data": created,
	})
}
```

**Kriteria penerimaan:**

- Permintaan POST ke /api/v1/leave-requests menerima payload dengan jenis cuti dan lampiran dokumen
- Mengembalikan status HTTP 201 Created beserta data cuti yang baru dibuat
- Mengembalikan respons error yang tepat jika dokumen lampiran khusus tidak disertakan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe LeaveRequestInput dan fungsi client API frontend untuk mendukung jenis cuti dan lampiran dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Memperbarui interface LeaveRequestInput dan LeaveRequest pada client library frontend agar menyertakan field jenis cuti ('tahunan' | 'khusus'), field lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), serta tipe data jadwal tim rekan kerja.

**Alasan:** Menyediakan kontrak antarmuka TypeScript yang sinkron dengan API backend untuk mendukung pemilihan jenis cuti khusus dan pengunggahan lampiran multi-choice.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  jenis?: "tahunan" | "khusus";
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

export interface TeamScheduleConflict {
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
}

export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung properti jenis dan pilihan lampiran dokumen
- submitLeaveRequest mengirimkan payload JSON yang valid ke backend API

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tampilkan informasi jadwal bentrok rekan tim dan detail lampiran pada ruang kerja

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk menampilkan status hasil pemeriksaan jadwal tim (rekan yang cutinya sudah disetujui di tanggal yang sama sesuai C3) serta menampilkan indikator lampiran berkas yang diunggah (surat dokter, surat keterangan, undangan acara sesuai C2) pada daftar/detail pengajuan cuti.

**Alasan:** Perubahan C3 mengharuskan sistem menampilkan informasi rekan dengan tanggal cuti yang sama tanpa menolak pengajuan, dan C2 membutuhkan visibilitas lampiran dokumen yang disertakan pada pengajuan.

```tsx
function ConflictingLeaves({ currentRequest, allRequests }: { currentRequest: LeaveRequest, allRequests: LeaveRequest[] }) {
  const conflicts = allRequests.filter(r => 
    r.status === "APPROVED" && 
    r.id !== currentRequest.id && 
    r.startDate <= currentRequest.endDate && 
    r.endDate >= currentRequest.startDate
  );
  if (conflicts.length === 0) return null;
  return (
    <div className="leave-muted">
      Rekan cuti pada tanggal sama: {conflicts.map(c => c.employeeName).join(", ")}
    </div>
  );
}
```

**Kriteria penerimaan:**

- Pengguna/Manager dapat melihat daftar rekan yang cutinya sudah disetujui pada rentang tanggal yang sama.
- Status pemeriksaan jadwal tim tidak memblokir atau menolak permintaan cuti.
- Pengguna dapat melihat status dokumen lampiran khusus yang diikutsertakan pada pengajuan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tambahkan pilihan jenis cuti dan input lampiran berkas pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui komponen LeaveRequestForm dengan menambahkan state dan pilihan jenis cuti ('Tahunan' vs 'Khusus'). Jika jenis cuti 'Khusus' dipilih, tampilkan opsi lampiran multi-pilihan (checkbox atau grup pilihan) dan input file atau teks tautan dokumen untuk 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara'. Kirimkan payload yang sesuai ke fungsi submitLeaveRequest.

**Alasan:** Sesuai dengan percabangan baru C1, C4, C5, C6, dan C7, alur cuti khusus membutuhkan penanganan berkas lampiran pendukung (LV-011, LV-012, LV-013) oleh karyawan saat pengajuan.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranResmi, setLampiranResmi] = useState(false);
const [lampiranAcara, setLampiranAcara] = useState(false);

// di dalam form JSX:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <fieldset className="leave-form__attachments">
    <legend>Lampiran Dokumen</legend>
    <label><input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} /> Surat Dokter</label>
    <label><input type="checkbox" checked={lampiranResmi} onChange={(e) => setLampiranResmi(e.target.checked)} /> Surat Keterangan</label>
    <label><input type="checkbox" checked={lampiranAcara} onChange={(e) => setLampiranAcara(e.target.checked)} /> Undangan Acara</label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara jenis cuti 'Tahunan' dan 'Khusus'.
- Formulir menampilkan opsi lampiran dokumen (surat dokter, surat keterangan, undangan acara) saat jenis cuti 'Khusus' dipilih.
- Payload pengajuan menyertakan jenis cuti dan status lampiran yang dipilih saat disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S11. Uji percabangan alur pengajuan jenis cuti, lampiran, dan eksekusi tugas periksa jadwal tim di service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10

Menambahkan pengujian komprehensif pada service Submit untuk memverifikasi percabangan jenis cuti (tahunan vs khusus), pilihan lampiran (LV-011, LV-012, LV-013), dan memastikan tugas sistem periksa jadwal tim (LV-030) selalu tercatat pada event log.

**Alasan:** Sesuai temuan review, checklist test.branches untuk C1 dan C2 harus diuji di application service layer bersamaan dengan verifikasi eksekusi LV-030 (C3) dan kombinasi lampiran (C4).

```go
func TestSubmitLeaveBranchesAndTraces(t *testing.T) {
	cases := []struct {
		name        string
		input       SubmitInput
		wantTraces  []string
	}{
		{
			name: "Tahunan default leads to schedule check",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan"},
			wantTraces: []string{"LV-001", "LV-030"},
		},
		{
			name: "Khusus with doctor note and family invite",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true, LampiranAcaraKeluarga: true},
			wantTraces: []string{"LV-001", "LV-011", "LV-013", "LV-030"},
		},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			_, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil { t.Fatalf("unexpected error: %v", err) }
			// verifikasi kecocokan jejak trace c.wantTraces dalam store.Log
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan menghasilkan trace LV-001 dan LV-030.
- Pengajuan cuti khusus menghasilkan trace LV-001, trace lampiran dokumen yang dipilih (LV-011/LV-012/LV-013), serta LV-030.
- Semua pengujian service lulus tanpa regresi pada TestSubmitStoresTheRequestWithItsTrace.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui pengujian UI LeaveRequestForm untuk pemilihan jenis cuti, lampiran, dan jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10

Menambahkan pengujian komponen untuk memastikan input jenis cuti khusus membuka pilihan opsi dokumen lampiran (surat dokter, keterangan, undangan acara), serta memvalidasi tampilan komponen informasi jadwal tim sebelum pengiriman.

**Alasan:** Memenuhi checklist test.ui untuk C3, C4, dan C5 pada layar form pengajuan cuti.

```tsx
it("submits special leave with selected attachments and renders team schedule warning", async () => {
  const user = userEvent.setup();
  const created = { id: "r-spec" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Kondisi darurat");
  await user.selectOptions(screen.getByLabelText("Jenis cuti"), "khusus");
  await user.click(screen.getByLabelText("Surat dokter"));
  await user.click(screen.getByLabelText("Undangan acara"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    jenis: "khusus",
    lampiranSakit: true,
    lampiranAcaraKeluarga: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Form merender pilihan jenis cuti dan checkbox lampiran dokumen.
- Payload pengiriman mencakup pilihan jenis cuti dan flag lampiran yang sesuai.
- Komponen info/peringatan jadwal rekan tim tampil tanpa mencegah form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Tambah unit test domain model untuk instansiasi jenis cuti dan kombinasi dokumen lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Menambahkan sub-pengujian di domain layer untuk memvalidasi pembuatan entitas cuti dengan kombinasi jenis cuti (tahunan/khusus) dan dokumen lampiran (sakit, urusan resmi, acara keluarga, atau tanpa lampiran).

**Alasan:** Memenuhi checklist test.combinations pada C4 untuk memastikan domain model mengelola variasi multi-choice flag lampiran dengan benar.

```go
func TestNewSpecialRequestCombinations(t *testing.T) {
	att := Attachments{DoctorNote: true, FamilyInvite: true}
	req, err := NewSpecialRequest(rina, day(17), day(19), "Sakit & Acara", now, att)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.LeaveType != LeaveTypeSpecial || !req.Attachments.DoctorNote || !req.Attachments.FamilyInvite || req.Attachments.OfficialLetter {
		t.Fatalf("unexpected special request attachments: %+v", req.Attachments)
	}
}
```

**Kriteria penerimaan:**

- Objek LeaveRequest berhasil dibentuk dengan tipe jenis cuti dan status lampiran yang valid.
- Nilai atribut jenis cuti dan kombinasi lampiran sesuai dengan argumen pemanggilan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S14. Perluas pengujian HTTP handler untuk pengajuan cuti dengan variasi lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan kasus pengujian HTTP endpoint POST /api/v1/leave-requests untuk memverifikasi penerimaan payload dengan jenis cuti khusus dan setiap opsi dokumen lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013).

**Alasan:** Memenuhi checklist test.flow untuk C5, C6, dan C7 pada adapter HTTP handler.

```go
func TestSubmitSpecialLeaveWithAttachmentsHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan keluarga & sakit","leaveType":"khusus","lampiranSakit":true,"lampiranUrusanResmi":true,"lampiranAcaraKeluarga":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("expected 201 Created, got %d: %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["leaveType"] != "khusus" {
		t.Fatalf("expected leaveType khusus, got %v", data["leaveType"])
	}
}
```

**Kriteria penerimaan:**

- Request POST dengan payload jenis cuti khusus dan opsi dokumen menghasilkan respon status 201 Created.
- Body respon memuat data leaveType 'khusus' dan status dokumen yang tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini menambahkan opsi jenis cuti dan lampiran pada alur proses, tetapi tidak mengubah antarmuka keputusan manager (UI review).)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk manager.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3, S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: tidak berlaku (Penyimpanan status pilihan cabang dicatat langsung melalui log event di basis data tanpa state mesin terpisah.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Stylesheet yang ada sudah mencukupi komponen form dan tidak memerlukan penambahan kelas gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: tidak berlaku (Klien API yang ada sudah menggunakan struktur generic untuk payload sehingga tidak memerlukan perubahan file terpisah.)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Validasi error yang ada sudah menangani kesalahan input umum melalui mekanisme penanganan error yang ada.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berada di awal alur sebelum permintaan disetujui.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi untuk elemen formulir tambahan tanpa memerlukan token atau aturan CSS baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: tidak berlaku (Klien API sudah menggunakan fungsi umum yang dapat meneruskan payload tambahan tanpa perubahan tanda tangan fungsi.)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan kesalahan spesifik selain aturan tanggal dan alasan yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berada pada tahap pengajuan sebelum peninjauan.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `test.ui`: tidak berlaku (Pengujian antarmuka yang ada sudah memadai untuk menguji formulir pengajuan cuti secara umum.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Perubahan menggunakan kelas gaya yang sudah ada pada lembar gaya tanpa komponen visual baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: tidak berlaku (Klien API yang ada sudah cukup fleksibel atau diperbarui langsung pada fungsi yang memanggil endpoint.)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru tambahan di luar validasi tanggal dan alasan yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada status baru yang diperkenalkan pada tingkat proses.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `test.ui`: tidak berlaku (Pengujian komponen antarmuka yang ada sudah mencakup struktur formulir dasar.)

## Asumsi

- Jenis cuti khusus dan persyaratan dokumen lampiran akan ditangani pada iterasi pengembangan berikutnya.
- Perubahan struktur tabel database belum diperlukan untuk tahap penambahan cabang ini.
- Jenis cuti dan lampiran dikirimkan sebagai bagian dari input pengajuan cuti.
- Validasi dokumen lampiran mengikuti aturan opsional atau wajib berdasarkan jenis cuti yang dipilih.
- Fungsi pemeriksaan jadwal tim bersifat informatif dan tidak memblokir proses pengajuan cuti sesuai catatan pada diagram.
- Pilihan lampiran dikirimkan sebagai bagian dari payload pengajuan cuti awal.
- Validasi minimal satu cabang dipilih ditangani pada level domain.
- Jenis cuti 'Khusus' memerlukan salah satu dari tiga dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) berdasarkan pilihan sub-kategori.
- Pemeriksaan jadwal tim (C3) dilakukan secara sistem tanpa mengubah antarmuka peninjauan atasan secara signifikan.
- Pengunggahan surat keterangan dilakukan bersamaan dengan formulir pengajuan cuti melalui payload HTTP POST.
- Struktur basis data untuk dokumen pendukung dapat disimpan sebagai referensi tambahan pada tabel permintaan cuti atau tabel relasi dokumen.
- Pengunggahan dokumen undangan acara dilakukan bersamaan dengan formulir pengajuan cuti.
- Struktur basis data migrasi berikutnya mengikuti penomoran urut migrasi.

## Risiko

- Format penyimpanan dan batasan ukuran/tipe file lampiran fisik belum didefinisikan secara eksplisit dalam BPMN.
- Apakah pemeriksaan jadwal tim pada LV-030 memiliki aturan khusus jika terdapat konflik jadwal anggota tim di tanggal yang sama selain sekadar menampilkan informasinya?
- Apakah format payload file lampiran (surat dokter, keterangan, undangan) berupa URL string atau multipart/form-data belum dispesifikasikan dalam diagram proses?
- Apakah terdapat batasan jumlah atau format file dokumen lampiran yang diizinkan untuk diunggah pada jenis cuti khusus?
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) dapat menggagalkan proses pengajuan jika layanan jadwal eksternal mengalami gangguan, atau selalu bersifat non-blocking?
- Apakah batas waktu pengunggahan dokumen cuti khusus memiliki batas kadaluarsa atau otomatis dibatalkan jika lampiran tidak lengkap dalam kurun waktu tertentu? Pertanyaan ini perlu dikonfirmasi pada spesifikasi BPMN.
- Apakah terdapat batasan jumlah hari maksimum tersendiri untuk cuti khusus jika dibandingkan dengan cuti tahunan?
- Apakah rekan tim yang memiliki izin/cuti bersamaan perlu ditampilkan langsung di antarmuka konfirmasi sebelum formulir dikirim atau cukup ditampilkan kepada manajer saat meninjau?
- Jika jenis cuti khusus diajukan tanpa memilih satupun lampiran, apakah sistem harus memvalidasi minimal satu dokumen atau memperbolehkannya kosong sesuai diagram OR gateway?
- Perbedaan status transisi antara 'PENDING_DOCS' dan 'SUBMITTED' di backend dapat membingungkan integrasi jika antarmuka frontend mengharapkan status pengajuan langsung aktif setelah pengiriman form.
- Validasi unggah file (ukuran file, tipe MIME, dan keamanan lampiran) belum dirinci secara eksplisit pada handler API pengunggahan.

## Temuan reviewer lain

- **medium** (S1, S3, S4): Penambahan status baru 'PENDING_DOCS' pada langkah S1, S3, dan S4 merupakan aturan status yang tidak disebutkan dalam BPMN. Diagram hanya memodelkan stack percabangan tugas unggah dokumen sebelum masuk ke tugas periksa jadwal tim dan peninjauan, sehingga pengenalan siklus status terpisah berpotensi membuat status tidak konsisten dengan kontrak proses bisnis.
- **low** (S8): Pada checklist C5 api.client, C6 api.client, dan C7 api.client dinyatakan dikesampingkan karena menggunakan struktur generik, padahal langkah S8 secara eksplisit memperbarui antarmuka LeaveRequestInput dan fungsi client API di frontend/lib/api.ts. Alasan pengecualian checklist bertentangan dengan langkah rencana implementasi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::AddAttachmentAndCheckCompletion`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 123647 tokens · 81 s
