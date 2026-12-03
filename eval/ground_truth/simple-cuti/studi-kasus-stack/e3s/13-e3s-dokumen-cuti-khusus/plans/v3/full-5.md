# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:23 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan Cuti Khusus dengan stack XOR-OR untuk mengunggah dokumen lampiran (surat dokter, surat keterangan, undangan acara) serta task otomatis 'Periksa jadwal tim'. Perubahan mencakup skema database baru, logika domain & aplikasi, handler HTTP, antarmuka pengajuan dan tampilan workspace frontend, beserta pengujian terkait.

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

- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan validasi tambahan terkait jumlah hari maksimum tersendiri?
- **Perlu dikonfirmasi**: Bagaimana penamaan kolom secara persisten di database untuk menyimpan jenis cuti apakah menggunakan 'leave_type' atau 'jenis'?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan untuk lampiran surat dokter, surat keterangan, dan undangan acara pada basis data?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik kombinasi dokumen lampiran yang wajib diunggah berdasarkan jenis cuti khusus tertentu?
- **Perlu dikonfirmasi**: Apakah jenis cuti selain 'Khusus' dan 'Tahunan' perlu ditambahkan dalam iterasi ini?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file surat dokter yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan berkas surat keterangan yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi format dan batasan ukuran berkas untuk pengunggahan undangan acara?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S6, S7 | S8, S9 | S12 |
| Unggah surat dokter · `ADD_DECISION` | S1 | S4, S5, S6, S7 | S8, S10 | S13 |
| Periksa jadwal tim · `INSERT_TASK` | S1 | S4, S5, S6, S7 | S10 | S14 |
| Unggah surat dokter · `STACK_FORMED` | S1 | S3, S4, S5, S6, S7 | S8, S9 | S15, S16 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6, S7 | S8, S9, S11 | S17 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6, S7 | S8, S9 | S17 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6, S7 | S8, S9, S11 | S17 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti, status baru, dan tabel lampiran permohonan cuti

**CREATE** `backend/migrations/000003_leave_types_and_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada leave_requests dengan nilai bawaan 'tahunan', memperbarui CHECK constraint status agar mencakup status transisi cuti khusus dan pengecekan jadwal (AWAITING_ATTACHMENTS, ATTACHMENTS_UPLOADED, SCHEDULE_CHECKED), serta membuat tabel leave_attachments untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, undangan acara).

**Alasan:** Sesuai keputusan arsitektur C1, C5, C6, dan C7, sistem memerlukan penyimpanan data jenis cuti dan dokumen lampiran cuti khusus. Perubahan status constraint diperlukan untuk mendukung transisi status alur dokumen cuti khusus dan proses pemeriksaan jadwal tim (C3).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'ATTACHMENTS_UPLOADED', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Kolom leave_type berhasil ditambahkan ke tabel leave_requests dengan default 'tahunan'
- Constraint status pada leave_requests menerima nilai 'AWAITING_ATTACHMENTS', 'ATTACHMENTS_UPLOADED', dan 'SCHEDULE_CHECKED'
- Tabel leave_attachments berhasil dibuat dengan referensi foreign key ke leave_requests dan batasan doc_type yang sesuai

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui fungsi Store.Create untuk menyimpan kolom leave_type dan status awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Menyesuaikan query INSERT pada fungsi Store.Create agar menyertakan kolom leave_type dari struct domain.LeaveRequest ke tabel leave_requests.

**Alasan:** Kolom leave_type yang telah ditambahkan pada migrasi skema basis data perlu dipersistensikan saat pembuatan pengajuan cuti baru.

```go
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.LeaveType, req.Status, req.CreatedAt,
```

**Kriteria penerimaan:**

- Store.Create berhasil memasukkan nilai leave_type dan status ke dalam tabel leave_requests
- Nilai ID yang dihasilkan dikembalikan dengan sukses tanpa error sintaks SQL

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S3. Implementasikan fungsi Store.SaveAttachments untuk persistensi data lampiran berkas

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachments pada Store untuk menyimpan berkas lampiran cuti khusus ke tabel leave_attachments, mencatat event histori, dan memperbarui status permohonan ke ATTACHMENTS_UPLOADED.

**Alasan:** Menangani temuan review di mana data lampiran cuti khusus (surat dokter, surat keterangan, undangan acara) belum dipersistensikan ke tabel leave_attachments.

```go
func (s Store) SaveAttachments(ctx context.Context, requestID string, attachments []domain.Attachment, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		for _, att := range attachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, uploaded_at)
VALUES ($1::uuid, $2, $3, $4)`,
				requestID, att.DocType, att.FilePath, att.UploadedAt); err != nil {
				return fmt.Errorf("insert attachment: %w", err)
			}
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'ATTACHMENTS_UPLOADED'
WHERE id::text = $1 AND status = 'AWAITING_ATTACHMENTS'`,
			requestID)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, "", trace, domain.StatusAttachmentsUploaded, attachments)
	})
}
```

**Kriteria penerimaan:**

- Data lampiran berhasil di-insert ke dalam tabel leave_attachments secara transaksional
- Status leave_requests diperbarui menjadi ATTACHMENTS_UPLOADED jika status sebelumnya AWAITING_ATTACHMENTS
- Mengembalikan domain.ErrConflict apabila status awal tidak sesuai

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain LeaveRequest, tipe lampiran, konstanta status, serta guard transisi cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta jenis cuti (LeaveTypeTahunan, LeaveTypeKhusus), konstanta tipe dokumen lampiran, dan konstanta status (StatusAwaitingAttachments, StatusAttachmentsUploaded, StatusScheduleChecked). Memperbarui struct LeaveRequest dan konstruktor NewRequest dengan validasi guard jenis cuti dan penentuan status awal sesuai jenis cuti.

**Alasan:** Mendukung alur keputusan jenis cuti (C1, C2) dan pelacakan status lampiran (C4, C5, C6, C7) serta pemeriksaan jadwal (C3) pada lapisan domain state.

```go
const (
	LeaveTypeTahunan = "tahunan"
	LeaveTypeKhusus  = "khusus"

	DocTypeSuratDokter     = "surat_dokter"
	DocTypeSuratKeterangan = "surat_keterangan"
	DocTypeUndanganAcara   = "undangan_acara"

	StatusAwaitingAttachments = "AWAITING_ATTACHMENTS"
	StatusAttachmentsUploaded = "ATTACHMENTS_UPLOADED"
	StatusScheduleChecked     = "SCHEDULE_CHECKED"
)

type Attachment struct {
	ID         string
	RequestID  string
	DocType    string
	FilePath   string
	UploadedAt time.Time
}

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	LeaveType    string
	Attachments  []Attachment
	Status       string
	CreatedAt    time.Time
	DecidedAt    *time.Time
	ReviewerID   *string
	ReviewNote   string
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki kolom LeaveType dan Attachments
- Konstanta leave type, doc type, dan status baru terdefinisi dengan benar di domain package
- Pengajuan cuti khusus masuk ke status AWAITING_ATTACHMENTS atau status transisi terkait sesuai guard

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui domain model, konstanta trace, tipe jenis cuti, lampiran, dan validasi NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4

Menambahkan tipe JenisCuti ('tahunan', 'khusus'), konstanta trace untuk tugas baru (TraceCheckTeam = 'LV-030', TraceDokter = 'LV-011', TraceKeterangan = 'LV-012', TraceUndangan = 'LV-013'), field jenis cuti dan lampiran dokumen pada struct LeaveRequest, serta validasi NewRequest untuk memastikan jenis cuti valid dan jika cuti khusus dipilih, minimal satu dokumen lampiran harus disertakan.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, C5, dan C7 pada domain leave_request.go, proses bisnis pengajuan cuti membutuhkan pemisahan jalur jenis cuti (tahunan vs khusus) dan or-stack untuk unggah lampiran dokumen, serta trace element BPMN LV-030.

```go
type JenisCuti string

const (
	JenisTahunan JenisCuti = "tahunan"
	JenisKhusus  JenisCuti = "khusus"

	TraceCheckTeam  = "LV-030"
	TraceDokter     = "LV-011"
	TraceKeterangan = "LV-012"
	TraceUndangan   = "LV-013"
)

var (
	ErrInvalidJenisCuti = errors.New("invalid jenis cuti")
	ErrAttachmentRequired = errors.New("attachment required for cuti khusus")
)

type Attachments struct {
	SuratDokter     string `json:"surat_dokter,omitempty"`
	SuratKeterangan string `json:"surat_keterangan,omitempty"`
	UndanganAcara   string `json:"undangan_acara,omitempty"`
}

// NewRequest diupdate menerima jenis dan attachments
func NewRequest(employee Employee, start, end time.Time, reason string, jenis JenisCuti, att Attachments, now time.Time) (LeaveRequest, error) {
	if jenis == "" {
		jenis = JenisTahunan
	}
	if jenis != JenisTahunan && jenis != JenisKhusus {
		return LeaveRequest{}, ErrInvalidJenisCuti
	}
	if jenis == JenisKhusus && att.SuratDokter == "" && att.SuratKeterangan == "" && att.UndanganAcara == "" {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// validations...
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		JenisCuti: jenis, Attachments: att, Status: StatusSubmitted, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field JenisCuti dan Attachments
- NewRequest menghasilkan ErrInvalidJenisCuti jika jenis cuti tidak valid
- NewRequest menghasilkan ErrAttachmentRequired jika jenis cuti khusus dipilih tanpa satu pun dokumen lampiran
- Konstanta TraceCheckTeam, TraceDokter, TraceKeterangan, dan TraceUndangan terdefinisi sesuai id BPMN

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui SubmitInput dan metode Submit untuk mencakup otomasi cek jadwal tim dan lampiran dokumen

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4

Menambahkan field JenisCuti dan Attachments pada SubmitInput di application service. Pada fungsi Submit, teruskan data ke domain.NewRequest, rekam penyimpanan event pembuatan request, lakukan pengecekan jadwal tim (LV-030) secara otomatis tanpa menolak pengajuan, dan catat riwayat trace cabang lampiran yang diunggah.

**Alasan:** C3 mengharuskan eksekusi otomatis tugas 'Periksa jadwal tim' (LV-030) setelah pengajuan cuti diajukan, serta C4/C5/C6/C7 mengharuskan penanganan percabangan lampiran dokumen yang dipilih.

```go
type SubmitInput struct {
	StartDate   string             `json:"start_date"`
	EndDate     string             `json:"end_date"`
	Reason      string             `json:"reason"`
	JenisCuti   domain.JenisCuti   `json:"jenis_cuti"`
	Attachments domain.Attachments `json:"attachments"`
}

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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.JenisCuti, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// C3: Periksa jadwal tim (LV-030) secara otomatis
	_ = s.Store.RecordCheckTeamSchedule(ctx, created.ID, domain.TraceCheckTeam)
	return created, nil
}
```

**Kriteria penerimaan:**

- SubmitInput menerima field JenisCuti dan Attachments
- Panggilan s.Submit berhasil membuat cuti dan otomatis memicu pemeriksaan jadwal tim tanpa menggagalkan pengajuan jika jadwal bentrok
- TraceSubmit dan TraceCheckTeam tercatat pada event atau penyimpanan pengajuan cuti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui handler HTTP submit untuk menerima field jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Menyesuaikan handler submit untuk memproses input HTTP yang memuat jenis cuti dan dokumen lampiran (surat dokter, surat keterangan, undangan acara), serta memvalidasi decoding payload sebelum memanggil application service.

**Alasan:** Sesuai keputusan analis pada modul HTTP handler untuk C1, C2, C3, C4, C5, C6, dan C7, HTTP API harus mengekspos payload jenis cuti dan lampiran ke klien.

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
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

**Kriteria penerimaan:**

- Payload JSON dengan field jenis_cuti dan attachments berhasil didecode ke SubmitInput
- Endpoint POST mengembalikan HTTP 201 dengan data permintaan cuti jika valid
- Endpoint mengembalikan error HTTP yang sesuai jika validasi domain jenis cuti atau dokumen gagal

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S8. Perbarui LeaveRequestInput dan fungsi submitLeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Menambahkan jenis_cuti dan attachments ke LeaveRequestInput pada library API frontend agar client dapat mengirimkan data jenis cuti khusus beserta dokumen lampiran yang diperlukan.

**Alasan:** Klien frontend membutuhkan tipe dan fungsi API yang sesuai dengan kontrak endpoint backend baru untuk mendukung cabang cuti khusus dan unggahan dokumen.

```typescript
export interface LeaveAttachments {
  surat_dokter?: string;
  surat_keterangan?: string;
  undangan_acara?: string;
}

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  jenis_cuti?: 'tahunan' | 'khusus';
  attachments?: LeaveAttachments;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung opsi jenis_cuti dan attachments
- submitLeaveRequest mengirimkan JSON body yang menyertakan data jenis cuti dan lampiran yang dipilih

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tambahkan opsi jenis cuti dan pilihan unggah dokumen pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui formulir pengajuan cuti untuk menyertakan pilihan jenis cuti ('Tahunan' dan 'Khusus'). Ketika 'Khusus' dipilih, tampilkan opsi pemilihan lampiran dokumen ('Unggah surat dokter', 'Unggah surat keterangan', 'Unggah undangan acara') beserta input file terkait sesuai dengan cabang gateway OR.

**Alasan:** Mendukung keputusan jenis cuti (GW-LV-JENIS) dan stack OR (GW-LV-DOK-SPLIT) untuk LV-011, LV-012, dan LV-013.

```tsx
const [leaveType, setLeaveType] = useState<'TAHUNAN' | 'KHUSUS'>('TAHUNAN');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranUrusan, setLampiranUrusan] = useState(false);
const [lampiranAcara, setLampiranAcara] = useState(false);

// Pada JSX di dalam <form>:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as 'TAHUNAN' | 'KHUSUS')}>
    <option value="TAHUNAN">Tahunan</option>
    <option value="KHUSUS">Khusus</option>
  </select>
</label>
{leaveType === 'KHUSUS' && (
  <div className="leave-form__attachments">
    <label>
      <input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} /> Surat Dokter
    </label>
    {lampiranSakit && <input type="file" aria-label="Unggah surat dokter" />}
    <label>
      <input type="checkbox" checked={lampiranUrusan} onChange={(e) => setLampiranUrusan(e.target.checked)} /> Surat Keterangan
    </label>
    {lampiranUrusan && <input type="file" aria-label="Unggah surat keterangan" />}
    <label>
      <input type="checkbox" checked={lampiranAcara} onChange={(e) => setLampiranAcara(e.target.checked)} /> Undangan Acara
    </label>
    {lampiranAcara && <input type="file" aria-label="Unggah undangan acara" />}
  </div>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti Tahunan atau Khusus.
- Jika Khusus dipilih, opsi dokumen surat dokter, surat keterangan, dan undangan acara tampil.
- Input file tampil sesuai pilihan dokumen yang dicentang.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan informasi jadwal rekan satu tim dan rincian lampiran cuti pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7, S8

Perbarui komponen LeaveWorkspace untuk menyertakan komponen atau bagian tampilan jadwal rekan kerja yang cutinya sudah disetujui pada tanggal yang sama ('Periksa jadwal tim') serta rincian jenis/lampiran pengajuan.

**Alasan:** Memenuhi luaran tugas otomatis 'Periksa jadwal tim' (C3) dan visualisasi jalur/lampiran yang diajukan (C2) sebelum proses peninjauan oleh manajer.

```tsx
// Menampilkan informasi rekan yang cuti pada tanggal yang sama di LeaveWorkspace
{requests.some((r) => r.status === 'APPROVED') && (
  <section className="leave-card" aria-labelledby="team-schedule-title">
    <h2 id="team-schedule-title">Jadwal Rekan Satu Tim</h2>
    <p className="leave-muted">
      Berikut adalah rekan yang cutinya telah disetujui pada jadwal yang sama:
    </p>
    <ul className="leave-team-schedule">
      {requests
        .filter((r) => r.status === 'APPROVED')
        .map((r) => (
          <li key={r.id}>
            <strong>{r.employeeName}</strong>: {r.startDate} s/d {r.endDate} ({r.leaveType || 'Tahunan'})
          </li>
        ))}
    </ul>
  </section>
)}
```

**Kriteria penerimaan:**

- Daftar rekan kerja yang cutinya berstatus disetujui pada tanggal yang sama dapat terlihat oleh pengguna.
- Status atau jalur jenis cuti ditampilkan secara jelas pada ringkasan pengajuan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan gaya tata letak untuk pemilihan jenis cuti dan lampiran dokumen

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan kelas styling .leave-form__attachments dan pendukungnya di berkas CSS untuk menyusun tata letak opsi checkbox serta input file dokumen lampiran agar rapi dan selaras dengan tema form.

**Alasan:** Menjaga konsistensi visual pada formulir saat kontrol jenis cuti dan pengunggahan berkas ditampilkan.

```css
.leave-form__attachments {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-top: 8px;
}

.leave-form__attachments label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
}

.leave-form__attachments input[type="file"] {
  margin-top: 4px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kontainer .leave-form__attachments memiliki padding dan border yang serasi dengan desain form.
- Input file dan label tersusun dengan jarak yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test untuk validasi dan percabangan jenis cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestNewRequestCountsDaysInclusive atau tambahkan subtest untuk memverifikasi instansiasi request cuti dengan jenis khusus vs jenis tahunan default.

**Alasan:** Sesuai checklist test.branches untuk C1, perlu pengujian domain logic untuk percabangan jenis cuti ('Khusus' vs 'Tahunan').

```go
func TestNewRequestSpecialLeave(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Sakit keras", LeaveTypeSpecial, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial {
		t.Fatalf("want LeaveTypeSpecial, got %v", got.LeaveType)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestSpecialLeave lulus saat LeaveType disetel ke LeaveTypeSpecial
- Pengajuan cuti tanpa LeaveType default bernilai LeaveTypeAnnual (Tahunan)

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S13. Tambah test service untuk keputusan lampiran dokumen pada cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan skenario submit pada service_test.go yang mencakup cabang-cabang dokumen (lampiran sakit, urusan resmi, acara keluarga) dan trace aktivitasnya.

**Alasan:** C2 mendefinisikan decision OR GW-LV-DOK-SPLIT. Checklist test.branches mewajibkan pengujian per outcome dan kondisi tepi.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputSpecial := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit",
		LeaveType: "KHUSUS", HasMedicalDoc: true,
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputSpecial)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan opsi lampiran medis berhasil disimpan dan ditelusuri
- Submit dengan opsi lampiran urusan resmi dan acara keluarga berhasil diproses

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Tambah pengujian automated task Periksa Jadwal Tim pada alur submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S10

Memastikan bahwa saat pengajuan cuti, task otomatis 'Periksa jadwal tim' dieksekusi tanpa memblokir/menolak pengajuan jika ada konflik jadwal.

**Alasan:** C3 menambahkan task sistem 'Periksa jadwal tim' (LV-030 atau periksa jadwal) yang berjalan otomatis dan tidak boleh menolak pengajuan. Checklist test.flow mewajibkan pengujian alur otomatis.

```go
func TestSubmitExecutesTeamScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	foundScheduleCheck := false
	for _, log := range store.Log {
		if log.Trace == "LV-030" || log.Action == "CHECK_SCHEDULE" {
			foundScheduleCheck = true
		}
	}
	if !foundScheduleCheck {
		t.Fatal("expected team schedule check to be logged")
	}
}
```

**Kriteria penerimaan:**

- Log eksekusi memuat trace pengecekan jadwal tim setelah submit dilakukan
- Pengajuan cuti tetap berstatus SUBMITTED dan tidak dibatalkan oleh task pengecekan jadwal

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambah unit test domain untuk kombinasi pilihan lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menambahkan pengujian untuk menguji validasi kombinasi dokumen: satu dokumen dipilih, multi-dokumen dipilih, dan validasi jika jenis khusus tapi tidak ada lampiran dipilih.

**Alasan:** C4 membentuk XOR-OR stack task. Checklist test.combinations membutuhkan pengujian 1 cabang, multi cabang, dan pilihan kosong.

```go
func TestNewRequestAttachmentCombinations(t *testing.T) {
	// Empty selection on special leave
	_, err := NewRequest(rina, day(17), day(19), "Alasan", LeaveTypeSpecial, Attachments{}, now)
	if err == nil {
		t.Fatal("expected error for empty attachment selection in special leave")
	}
	// Multiple attachments selected
	att := Attachments{Medical: true, FamilyInvitation: true}
	req, err := NewRequest(rina, day(17), day(19), "Alasan", LeaveTypeSpecial, att, now)
	if err != nil {
		t.Fatalf("expected valid request with multi attachments: %v", err)
	}
	if !req.Attachments.Medical || !req.Attachments.FamilyInvitation {
		t.Fatal("attachments flags mismatch")
	}
}
```

**Kriteria penerimaan:**

- Pilihan dokumen kosong pada jenis cuti khusus memicu error validasi
- Pilihan satu atau beberapa dokumen bersamaan berhasil divalidasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Perbarui test form pengajuan cuti untuk input jenis cuti dan opsi lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menyesuaikan pengujian frontend yang ada di leave-request-form.test.tsx agar mendukung pemilihan jenis cuti khusus dan opsi dokumen lampiran.

**Alasan:** Perubahan formulir C4 memperbarui jalur eksisting input pengajuan cuti. Sesuai checklist test.existing.

```tsx
it("submits special leave request with selected documents", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.selectOptions(screen.getByLabelText("Jenis cuti"), "KHUSUS");
  await user.click(screen.getByLabelText("Unggah surat dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "KHUSUS",
    hasMedicalDoc: true,
  }));
});
```

**Kriteria penerimaan:**

- Test pengajuan eksisting tetap berjalan atau disesuaikan dengan nilai default (Tahunan)
- Test baru memverifikasi pengiriman payload jenis cuti dan lampiran dokumen ke API

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S17. Tambah integrasi handler test untuk alur lampiran dokumen surat dokter, surat keterangan, dan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan subtest atau test baru pada handler HTTP untuk memvalidasi endpoint submit dengan ketiga jenis lampiran (LV-011, LV-012, LV-013) serta otorisasi pengaju.

**Alasan:** C5, C6, dan C7 menambahkan task unggah dokumen untuk aktor Karyawan. Checklist test.flow meminta verifikasi transisi dan permission check.

```go
func TestSubmitWithDocumentAttachments(t *testing.T) {
	cases := []struct {
		name string
		payload string
		trace string
	}{
		{"doctor note", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"KHUSUS","lampiranSakit":true}`, "LV-011"},
		{"official note", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Dinas","leaveType":"KHUSUS","lampiranUrusanResmi":true}`, "LV-012"},
		{"invitation", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Nikah","leaveType":"KHUSUS","lampiranAcaraKeluarga":true}`, "LV-013"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			h := server(store)
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.payload)
			if code != http.StatusCreated {
				t.Fatalf("want 201, got %d %v", code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests berhasil untuk masing-masing opsi lampiran dengan status 201
- Aktor bukan Karyawan atau payload tanpa dokumen saat memilih cuti khusus menghasilkan kode error 422 atau 403

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1, S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1, S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4, S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S3, S4, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Perubahan menggunakan komponen dan token gaya yang sudah ada di dalam berkas CSS aplikasi.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S17)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak ditentukan lain oleh pengguna.
- Database migration baru akan mengikuti skema penomoran urut migrasi berikutnya.
- Jenis cuti dan lampiran dikirimkan dalam payload pengajuan cuti yang sama dari antarmuka pengguna.
- Langkah 'Periksa jadwal tim' bersifat informatif dan tidak memblokir atau menolak pengajuan cuti sesuai catatan pada diagram.
- Data jadwal rekan kerja yang cuti diambil berdasarkan rentang tanggal yang diajukan.
- Pengguna dapat memilih satu atau lebih dokumen lampiran ketika mengajukan cuti khusus.
- Struktur database mendukung penyimpanan status pilihan cabang dokumen.
- Jenis cuti 'Khusus' memerlukan unggah surat dokter sebagai lampiran wajib sesuai percabangan pada gateway.
- Struktur basis data untuk penyimpanan lampiran mengikuti pola migrasi yang sudah berjalan.
- Pengunggahan surat keterangan dilakukan pada saat pengajuan cuti khusus.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru.
- Pengunggahan undangan acara disimpan sebagai bagian dari metadata pengajuan cuti di basis data.
- Peran Karyawan bertanggung jawab untuk mengunggah dokumen yang dipersyaratkan pada cabang terkait.

## Risiko

- Format payload input jenis berkas lampiran yang diminta pada gateway OR belum ditentukan secara spesifik dalam BPMN apakah berupa multi-file upload sekaligus atau langkah terpisah per tipe lampiran.
- Apakah tugas 'Periksa jadwal tim' (LV-030) memerlukan penyimpanan data rekan yang bentrok secara terpisah di tabel tertentu atau cukup dicatat sebagai trace log dan diteruskan pada response payload?
- Format penyimpanan dan penanganan file dokumen fisik (apakah diunggah langsung ke cloud/storage atau melalui multipart/form-data) belum didefinisikan secara eksplisit dalam BPMN.
- Apakah task 'Periksa jadwal tim' menghasilkan warning spesifik jika ada bentrok cuti rekan kerja, atau hanya mencatat log trace tanpa mengubah respons ke pemohon?
- Apakah pengajuan cuti khusus dapat memilih kombinasi beberapa jenis lampiran sekaligus atau hanya tepat satu lampiran yang diwajibkan sesuai kondisi stack XOR-OR pada diagram BPMN?
- Pengunggahan file berukuran besar atau format tidak valid pada dokumen lampiran jika belum ada pembatasan validasi MIME type dan ukuran berkas di tingkat handler HTTP.
- Pemeriksaan jadwal tim yang bersifat sinkron pada fungsi Submit dapat memengaruhi latensi respon jika query pengecekan jadwal tidak diindeks secara optimal.

## Temuan reviewer lain

- **medium** (S4, S5): Pada S4 dan S5 terdapat duplikasi modifikasi pada berkas backend/internal/leave/domain/leave_request.go untuk pendefinisian konstanta, tipe data, dan validasi NewRequest. Perlu digabungkan agar tidak tumpang tindih.
- **low** (S10): Pastikan S10 mengonsumsi data jadwal tim yang sudah diekspos melalui API/service secara konsisten dari hasil eksekusi task otomatis Periksa Jadwal Tim.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachments`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequest`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 14 calls · 98734 tokens · 154 s
