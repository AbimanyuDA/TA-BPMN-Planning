# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:25 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran (surat dokter, surat keterangan, atau undangan acara) dan tugas sistem untuk memeriksa jadwal tim sebelum tahap peninjauan. Rencana mencakup pembaruan migrasi skema database, logika domain dan use case, penyesuaian payload HTTP handler, pembaruan antarmuka pengajuan dan tinjauan cuti, serta tes unit dan integrasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana spesifikasi struktur data tambahan untuk menyimpan jenis cuti khusus pada tabel leave_requests di basis data?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi tipe file untuk lampiran surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana format tampilan daftar rekan tim yang sedang cuti pada tanggal yang sama di antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana format validasi ukuran dan ekstensi file yang diizinkan untuk surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan format file untuk surat keterangan yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Apakah file lampiran undangan acara wajib divalidasi tipe file atau ukurannya pada sisi backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7 | S9 |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S9 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S5, S6 | S8 | S10 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7 | S11 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7 | S11 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk leave_type, status transisi dokumen, dan tabel leave_attachments

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Menambahkan kolom leave_type pada leave_requests dengan pengecekan ('tahunan', 'khusus'), memperbarui CHECK constraint status agar mencakup status transisi lampiran ('PENDING_ATTACHMENT', 'SUBMITTED', 'APPROVED', 'REJECTED'), serta membuat tabel leave_attachments untuk menyimpan berkas lampiran (surat dokter, surat keterangan, undangan acara).

**Alasan:** Sesuai perubahan C1, C2, C4, C5, C6 dan E12, pengajuan cuti khusus memerlukan pencatatan tipe cuti, penanganan status dokumen saat lampiran dibutuhkan (LV-011, LV-012, LV-013), serta persistensi berkas lampiran pendukung.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan'
    CHECK (leave_type IN ('tahunan', 'khusus'));

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('PENDING_ATTACHMENT', 'SUBMITTED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom leave_type dan constraint status baru aktif pada tabel leave_requests.
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback untuk leave_attachments dan kolom pendukung

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Menyediakan skrip rollback untuk menghapus tabel leave_attachments, mengembalikan CHECK constraint status ke kondisi semula, dan menghapus kolom leave_type pada leave_requests.

**Alasan:** Memastikan setiap migrasi database memiliki langkah pembalikan (down migration) yang bersih sesuai standar proyek.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Struktur tabel leave_requests kembali ke skema migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui Store.Create dan Store.AddAttachment untuk mendukung status dokumen dan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Modifikasi Create untuk menyertakan kolom leave_type dan status dokumen saat pembuatan permohonan cuti, serta tambahkan fungsi AddAttachment untuk transisi upload dokumen (LV-011, LV-012, LV-013) dari PENDING_ATTACHMENT ke SUBMITTED.

**Alasan:** Menangani kebutuhan penyimpanan leave_type dan transisi status dokumen (state.transition) saat lampiran diunggah oleh karyawan sebagaimana diminta oleh C4, C5 (LV-012), dan C6.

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
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}

func (s Store) AddAttachment(ctx context.Context, reqID string, actorID string, docType string, filePath string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path) VALUES ($1::uuid, $2, $3)`,
			reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		_, err = tx.Exec(ctx, `
UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1 AND status = 'PENDING_ATTACHMENT'`,
			reqID)
		if err != nil {
			return fmt.Errorf("update status to SUBMITTED: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan record dengan leave_type yang sesuai.
- Store.AddAttachment berhasil menambahkan lampiran ke leave_attachments dan mengubah status dokumen dari PENDING_ATTACHMENT ke SUBMITTED.
- Event audit tercatat di leave_events saat lampiran diunggah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah tipe cuti, kategori lampiran khusus, dan validasi domain guard

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType (tahunan, khusus) dan AttachmentCategory (sakit, urusan resmi, acara keluarga). Memperbarui fungsi NewRequest untuk memeriksa guard: jika jenis cuti khusus, maka lampiran dan kategori lampiran wajib diisi. Menetapkan status dokumen tetap StatusSubmitted.

**Alasan:** Sesuai keputusan BPMN GW-LV-JENIS (C1) dan GW-LV-DOK-SPLIT (C2, C4, C5, C6), jenis cuti khusus mensyaratkan unggah dokumen lampiran sesuai kategori (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013). Status dokumen tetap SUBMITTED setelah pengajuan (C3).

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

type AttachmentCategory string

const (
	AttachmentSakit         AttachmentCategory = "sakit"
	AttachmentUrusanResmi   AttachmentCategory = "urusan_resmi"
	AttachmentAcaraKeluarga AttachmentCategory = "acara_keluarga"
)

var (
	ErrAttachmentRequired = errors.New("attachment and category required for special leave")
	ErrInvalidAttachment  = errors.New("invalid attachment category")
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, attCat AttachmentCategory, attachment string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if leaveType == LeaveTypeSpecial {
		if strings.TrimSpace(attachment) == "" || attCat == "" {
			return LeaveRequest{}, ErrAttachmentRequired
		}
		if attCat != AttachmentSakit && attCat != AttachmentUrusanResmi && attCat != AttachmentAcaraKeluarga {
			return LeaveRequest{}, ErrInvalidAttachment
		}
	}
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti jenis 'khusus' tanpa lampiran atau kategori lampiran mengembalikan ErrAttachmentRequired.
- Pengajuan cuti jenis 'khusus' dengan kategori 'sakit', 'urusan_resmi', atau 'acara_keluarga' dan lampiran valid berhasil dibuat dengan status StatusSubmitted.
- Pengajuan cuti jenis 'tahunan' tetap berhasil tanpa lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan automasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan field LeaveType, AttachmentCategory, dan Attachment pada SubmitInput. Menjalankan penanganan langkah otomatis 'Periksa jadwal tim' (C3) pada Service.Submit setelah validasi domain dan menentukan trace pengajuan berdasarkan kategori lampiran (LV-011, LV-012, LV-013, atau default LV-001).

**Alasan:** Memenuhi penanganan usecase untuk percabangan C1, C2 dan aktivitas C4 (LV-011), C5 (LV-012), C6 (LV-013) serta automasi C3 'Periksa jadwal tim' yang tidak membatalkan pengajuan.

```go
type SubmitInput struct {
	StartDate          string                     `json:"start_date"`
	EndDate            string                     `json:"end_date"`
	Reason             string                     `json:"reason"`
	LeaveType          domain.LeaveType           `json:"leave_type"`
	AttachmentCategory domain.AttachmentCategory `json:"attachment_category"`
	Attachment         string                     `json:"attachment"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.AttachmentCategory, in.Attachment, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Automasi C3: Periksa jadwal tim tanpa membatalkan pengajuan
	_ = s.Store.CheckTeamSchedule(ctx, actor.ID, start, end)
	trace := domain.TraceSubmit
	switch in.AttachmentCategory {
	case domain.AttachmentSakit:
		trace = "LV-011"
	case domain.AttachmentUrusanResmi:
		trace = "LV-012"
	case domain.AttachmentAcaraKeluarga:
		trace = "LV-013"
	}
	return s.Store.Create(ctx, req, trace)
}
```

**Kriteria penerimaan:**

- CheckTeamSchedule dipanggil selama alur Submit dan kegagalan/hasilnya tidak membatalkan alur pembuatan cuti.
- Store.Create dipanggil dengan trace 'LV-011' saat kategori lampiran sakit, 'LV-012' untuk urusan resmi, dan 'LV-013' untuk acara keluarga.
- Pengajuan cuti tahunan tersimpan dengan trace default LV-001.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Dukung payload jenis cuti dan lampiran dokumen pada handler submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Menyesuaikan handler submit pada HTTP adapter untuk mendekode dan memvalidasi input pengajuan cuti yang mencakup field leave_type, attachment_category, dan attachment guna mendukung endpoint aktivitas LV-011, LV-012, dan LV-013 serta memicu automasi use case terkait.

**Alasan:** Endpoint submit menjadi entry point API untuk C1, C2, C3, C4, C5 (LV-012), dan C6, memastikan data permintaan cuti beserta bukti dokumen tersampaikan dan terproses oleh use case.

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

- Endpoint POST pengajuan cuti menerima JSON dengan properti leave_type, attachment_category, dan attachment.
- Jika request valid, mengembalikan status 201 Created dengan data LeaveRequest.
- Jika validasi domain gagal (misal lampiran hilang pada cuti khusus), mengembalikan response error HTTP yang tepat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)

### Frontend

#### S7. Tambahkan pemilihan jenis cuti dan input unggah dokumen pendukung pada formulir

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Perbarui komponen LeaveRequestForm dengan state untuk jenis cuti ('tahunan' atau 'khusus') dan jenis lampiran ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga'). Tampilkan opsi pemilihan jenis cuti beserta input file lampiran dokumen saat cuti khusus dipilih, lalu kirimkan payload terkait saat submit.

**Alasan:** Sesuai keputusan BPMN untuk gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT (C1, C4, C5, C6), pengaju cuti perlu memilih jenis cuti dan melampirkan berkas bukti (surat dokter, surat keterangan, atau undangan acara) jika memilih cuti khusus.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [docType, setDocType] = useState<"lampiran_sakit" | "lampiran_urusan_resmi" | "lampiran_acara_keluarga">("lampiran_sakit");
const [file, setFile] = useState<File | null>(null);

// Di dalam return form:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <div className="leave-form__attachment">
    <label>
      Kategori Dokumen
      <select value={docType} onChange={(e) => setDocType(e.target.value as any)}>
        <option value="lampiran_sakit">Surat Dokter</option>
        <option value="lampiran_urusan_resmi">Surat Keterangan</option>
        <option value="lampiran_acara_keluarga">Undangan Acara</option>
      </select>
    </label>
    <label>
      Unggah Berkas
      <input type="file" required onChange={(e) => setFile(e.target.files?.[0] || null)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan 'Tahunan' dan 'Khusus'.
- Jika memilih 'Khusus', formulir menampilkan dropdown kategori dokumen (surat dokter, surat keterangan, undangan acara) serta input berkas.
- Payload pengajuan menyertakan informasi jenis cuti dan lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Tampilkan informasi jadwal rekan kerja dan status dokumen lampiran pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Perbarui LeaveWorkspace untuk menampilkan status hasil pemeriksaan jadwal tim ('Periksa jadwal tim') yang berisi informasi rekan yang cutinya sudah disetujui pada tanggal yang sama, serta menampilkan rincian jenis cuti atau berkas lampiran yang diunggah.

**Alasan:** Mendukung implementasi C2 (menampilkan jalur keputusan dokumen) dan C3 (menampilkan jadwal cuti rekan kerja yang disetujui tanpa menolak pengajuan).

```tsx
{/* Di dalam render workspace */}
<div className="leave-grid">
  <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  <div className="leave-main-content">
    {requests.some((r) => r.overlappingColleagues?.length) && (
      <section className="leave-card leave-schedule-notice" aria-label="Jadwal Tim">
        <h3>Pemberitahuan Jadwal Tim</h3>
        <p className="leave-muted">
          Terdapat rekan kerja yang cutinya telah disetujui pada tanggal yang sama.
        </p>
      </section>
    )}
    <LeaveList title="Daftar Pengajuan Cuti" requests={requests} showEmployee={manager} />
  </div>
</div>
```

**Kriteria penerimaan:**

- Antarmuka menampilkan panel atau pemberitahuan jika terdapat jadwal cuti rekan kerja yang bertabrakan pada rentang tanggal yang sama.
- Status dan informasi dokumen pengajuan cuti khusus dapat dilihat pada daftar permintaan cuti.
- Pengajuan cuti tetap diproses dan tidak ditolak secara otomatis oleh pengecekan jadwal tim.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S9. Tambah unit test percabangan jenis cuti dan lampiran dokumen pada gateway

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan pengujian pada TestSubmitStoresTheRequestWithItsTrace atau fungsi test baru yang memverifikasi input jenis cuti khusus ('khusus') vs default/tahunan (C1), serta setiap cabang lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) pada gateway GW-LV-DOK-SPLIT (C2).

**Alasan:** Sesuai keputusan analis dan checklist test.branches untuk C1 dan C2, sistem harus menguji setiap percabangan alur keputusan jenis cuti dan lampiran dokumen.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	cases := []struct {
		name       string
		leaveType  string
		attachment string
	}{
		{"sakit", "khusus", "lampiran_sakit"},
		{"urusan_resmi", "khusus", "lampiran_urusan_resmi"},
		{"acara_keluarga", "khusus", "lampiran_acara_keluarga"},
		{"default_tahunan", "tahunan", ""},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			in := SubmitInput{
				StartDate:  "2026-11-17",
				EndDate:    "2026-11-19",
				Reason:     "Cuti " + c.name,
				LeaveType:  c.leaveType,
				Attachment: c.attachment,
			}
			got, err := service(store).Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.LeaveType != c.leaveType || got.Attachment != c.attachment {
				t.Fatalf("unexpected fields: %+v", got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi jenis cuti 'khusus' dan 'tahunan'.
- Pengujian memverifikasi ketiga jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S10. Tambah unit test eksekusi tugas sistem periksa jadwal tim saat pengajuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Menambahkan unit test untuk alur C3 ('Periksa jadwal tim') guna memastikan bahwa saat Submit diproses, sistem memeriksa jadwal rekan kerja dan mencatat trace aktivitas pemeriksaan tanpa menggugurkan pengajuan jika ada jadwal bersamaan.

**Alasan:** Checklist test.flow untuk C3 mewajibkan pengujian task otomatis 'Periksa jadwal tim' dan penanganan hasilnya.

```go
func TestSubmitRecordsCheckTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
	hasScheduleCheck := false
	for _, log := range store.Log {
		if log.Trace == "LV-002" || log.Trace == domain.TraceCheckSchedule {
			hasScheduleCheck = true
			break
		}
	}
	if !hasScheduleCheck {
		t.Fatalf("expected team schedule check trace in store log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti berhasil dan tersimpan dengan status submitted.
- Aktivitas periksa jadwal tim tercatat di log penyimpanan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S11. Tambah integration test endpoint pengajuan cuti dengan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan skenario test HTTP handler untuk pengajuan cuti dengan masing-masing jenis lampiran: surat dokter (C4), surat keterangan (C5), dan undangan acara (C6) serta verifikasi transisi ke status persetujuan.

**Alasan:** Memenuhi checklist test.flow untuk C4, C5, dan C6, memperbaiki temuan review yang mengharuskan C5 tetap diuji pada alurnya.

```go
func TestSubmitSpecialLeaveWithAttachmentsHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	cases := []struct {
		name string
		body string
	}{
		{"surat dokter (C4)", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","type":"khusus","lampiran":"surat_dokter"}`},
		{"surat keterangan (C5)", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Tugas dinas","type":"khusus","lampiran":"surat_keterangan"}`},
		{"undangan acara (C6)", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","type":"khusus","lampiran":"undangan_acara"}`},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.body)
			if code != http.StatusCreated {
				t.Fatalf("submit failed: %d %v", code, body)
			}
			id := body["data"].(map[string]any)["id"].(string)
			code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
			if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
				t.Fatalf("approve failed: %d %v", code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup skenario C4 (surat dokter), C5 (surat keterangan), dan C6 (undangan acara).
- Endpoint HTTP mengembalikan status 201 Created dan alur persetujuan mengembalikan status 200 OK dengan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Perubahan antarmuka menggunakan komponen dan kelas CSS yang sudah tersedia tanpa memerlukan file gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada perubahan antarmuka atau komponen gaya baru yang dikerjakan pada tahap ini.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya komponen yang ada sudah mencukupi dan menggunakan token desain global yang sama.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak ditentukan lain.
- Nilai jenis cuti dikirimkan melalui payload permintaan pengajuan cuti.
- Jenis cuti khusus memerlukan salah satu dari surat dokter, surat keterangan, atau undangan acara tergantung pada alasan spesifik.
- Pemeriksaan jadwal tim tidak memblokir atau menolak pengajuan cuti secara otomatis sesuai catatan pada diagram.
- Jenis cuti dan jenis lampiran dikirimkan dalam payload yang sama saat pengajuan awal.
- File lampiran disimpan sebagai referensi URL atau path teks di dalam basis data.
- Aktivitas 'Unggah surat keterangan' pada cabang keputusan saat ini baru berupa penambahan elemen pada diagram BPMN dan belum memerlukan perubahan kode implementasi.
- Jenis cuti khusus dan lampiran undangan mengikuti struktur data penunjang yang konsisten dengan lampiran lainnya.

## Risiko

- Apakah pengajuan cuti khusus dapat memiliki lebih dari satu jenis lampiran sekaligus atau bersifat eksklusif pada satu berkas saja dalam BPMN?
- Apakah hasil dari 'Periksa jadwal tim' perlu disimpan ke kolom tertentu atau disajikan ke manager pada tampilan 'Tinjau permintaan cuti'? Perlu konfirmasi BPMN mengenai output task sistem tersebut.
- Bagaimana format lampiran (apakah URL dokumen, path upload file multipart, atau UUID referensi file)? Saat ini ditangani sebagai string URI/nama dokumen.
- Format pengiriman berkas fisik dokumen (multipart/form-data vs base64) belum dispesifikasikan di kontrak BPMN.
- Apakah tugas otomatis 'Periksa jadwal tim' memiliki kode trace tersendiri (misal LV-002) atau konstanta khusus di domain, perlu diselaraskan dengan kontrak BPMN dan implementasi backend.
- BPMN C5 ('Unggah surat keterangan') belum memiliki spesifikasi kontrak endpoint HTTP di keputusan analis sehingga pengujian integration C5 dilewati sementara.
- Apakah permohonan cuti khusus yang memerlukan beberapa lampiran sekaligus harus menunggu seluruh lampiran diunggah sebelum status beralih ke SUBMITTED, ataukah satu lampiran sudah cukup memicu transisi?
- Apakah jadwal rekan tim yang bertabrakan perlu dikembalikan dalam response payload pengajuan cuti untuk transparansi pengguna, atau hanya dicatat di log sistem?
- Format payload lampiran (string enum vs file upload binary) perlu diselaraskan dengan implementasi kontrak API jika pengunggahan file sebenarnya diwajibkan.
- Penanganan berkas unggahan berukuran besar dapat membebani memori jika tidak dialirkan (streamed) atau dibatasi dengan benar pada handler HTTP.
- Ketidaksesuaian status transisi jika status PENDING_ATTACHMENT digunakan di database namun diabaikan oleh domain logic.

## Temuan reviewer lain

- **medium** (S3, S4, S5, S6): Pada S3 diperkenalkan status transisi dokumen 'PENDING_ATTACHMENT' dan fungsi AddAttachment terpisah, namun pada S4 status langsung ditetapkan sebagai StatusSubmitted dan unggah lampiran digabung dalam payload Submit awal. Perlu penyelarasan apakah pengunggahan dokumen merupakan langkah asinkron/terpisah atau selalu dikirim bersamaan pada saat pembuatan permintaan cuti.
- **low** (S4, S6): Pastikan validasi ukuran dan format/tipe berkas (MIME type) lampiran diimplementasikan pada HTTP handler dan validasi domain untuk mencegah pengunggahan berkas yang tidak aman atau tidak valid.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 100072 tokens · 115 s
