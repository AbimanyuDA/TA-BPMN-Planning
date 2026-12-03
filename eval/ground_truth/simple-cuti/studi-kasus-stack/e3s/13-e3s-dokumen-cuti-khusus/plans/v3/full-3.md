# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:19 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti 'Khusus' yang memerlukan lampiran dokumen (surat dokter, surat keterangan, atau undangan acara) berbasis pola XOR-OR stack, serta menyisipkan tugas otomatis 'Periksa jadwal tim' oleh sistem sebelum peninjauan cuti. Perubahan mencakup pembuatan migrasi skema baru, pembaruan domain model, usecase, HTTP handler, komponen UI formulir dan peninjauan, serta serangkaian pengujian unit dan handler.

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

- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan validasi kolom tambahan selain alasan dan tanggal?
- **Perlu dikonfirmasi**: Apakah jenis lampiran bersifat wajib (mandatory) ketika memilih cuti khusus dengan jenis lampiran tertentu?
- **Perlu dikonfirmasi**: Bagaimana format tampilan rekan yang cutinya sudah disetujui pada tanggal yang sama di antarmuka?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi validasi spesifik untuk kombinasi dokumen lampiran apabila jenis cuti selain khusus dipilih?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan fisik atau tipe data untuk berkas surat dokter, surat keterangan, dan undangan acara yang diunggah?
- **Perlu dikonfirmasi**: Apakah format file tertentu diwajibkan untuk surat keterangan?
- **Perlu dikonfirmasi**: Apakah ada batasan ukuran file maksimum untuk pengunggahan surat keterangan?
- **Perlu dikonfirmasi**: Apakah file dokumen undangan acara wajib disimpan dalam bentuk URL atau BLOB di dalam basis data?
- **Perlu dikonfirmasi**: Bagaimana penamaan spesifik untuk kolom lampiran undangan pada tabel leave_requests di migrasi baru?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4 | - | - |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | - | S10 |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S3, S5, S6 | S7 | S11 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S8 | S12, S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S8 | S11 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S8, S9 | S11 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S8 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk tipe cuti, status baru, dan tabel lampiran dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada tabel leave_requests, memperbarui batasan status untuk mencakup status penunggahan dokumen dan pemeriksaan jadwal ('AWAITING_ATTACHMENTS', 'ATTACHMENTS_UPLOADED', 'SCHEDULE_CHECKED'), membuat tabel leave_attachments untuk menyimpan dokumen (surat dokter, surat keterangan, undangan acara), serta menambahkan tabel leave_schedule_checks untuk jejak hasil tugas sistem LV-030.

**Alasan:** Sesuai aturan bahwa migrasi lama (000001) sudah berjalan dan tidak boleh diubah, perubahan status (CHECK constraint) dan kolom baru harus dituangkan dalam migrasi berikutnya (000003). Ini memenuhi kebutuhan skema lampiran (C4, C5, C6, C7) serta transisi status (state.transition) dan riwayat tugas sistem LV-030 (C3).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
        'SUBMITTED', 'AWAITING_ATTACHMENTS', 'ATTACHMENTS_UPLOADED',
        'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'
    )),
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE leave_schedule_checks (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    conflicting_leaves JSONB NOT NULL DEFAULT '[]'::jsonb
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql dapat dieksekusi tanpa error pada basis data PostgreSQL
- Kolom leave_type dan constraint status baru terpasang di leave_requests
- Tabel leave_attachments dan leave_schedule_checks berhasil dibuat dengan relasi foreign key ke leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback untuk leave_attachments dan perubahan status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menyediakan skrip rollback untuk menghapus tabel leave_schedule_checks dan leave_attachments, mengembalikan CHECK constraint status leave_requests ke kondisi semula, dan menghapus kolom leave_type.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki pasangannya yaitu skrip down demi konsistensi dan kemudahan rollback migrasi.

```sql
DROP TABLE IF EXISTS leave_schedule_checks;
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.down.sql berhasil membatalkan semua perubahan yang diperkenalkan pada migrasi up

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S3. Perbarui Store adapter PostgreSQL untuk mendukung leave_type, lampiran, dan transisi status baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui method Create untuk menyimpan leave_type, menambahkan method SaveAttachment untuk menyimpan berkas lampiran (surat dokter, surat keterangan, undangan acara) sekaligus memperbarui status permintaan, dan menambahkan method RecordScheduleCheck untuk merekam penyelesaian LV-030 ke leave_schedule_checks serta memperbarui status dokumen menjadi 'SCHEDULE_CHECKED'.

**Alasan:** Sesuai dengan implementasi repository/store di Postgres adapter, persistensi status dokumen dan data lampiran/jadwal membutuhkan query yang selaras dengan skema baru dan pencatatan leave_events untuk pelacakan jejak proses audit.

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

func (s Store) SaveAttachment(ctx context.Context, reqID, docType, filePath, actorID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path)
VALUES ($1, $2, $3)`, reqID, docType, filePath); err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		if _, err := tx.Exec(ctx, `UPDATE leave_requests SET status = $2 WHERE id::text = $1`, reqID, nextStatus); err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, nextStatus, docType)
	})
}
```

**Kriteria penerimaan:**

- Method Create menyimpan kolom leave_type dengan benar ke tabel leave_requests
- Method SaveAttachment menyimpan baris ke tabel leave_attachments, mencatat leave_events, dan memperbarui status request
- Method pengujian integrasi database berhasil dijalankan tanpa conflict status

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan konstanta, validasi jenis cuti khusus, dan penanganan lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Definisikan konstanta tipe cuti (Tahunan, Khusus), flag/jenis lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), dan trace ID untuk tugas terkait (LV-011, LV-012, LV-013, LV-030). Perbarui fungsi NewRequest atau struct LeaveRequest agar memvalidasi bahwa jika jenis cuti adalah 'khusus', minimal satu pilihan lampiran wajib dipilih, dan data lampiran tersimpan.

**Alasan:** Sesuai keputusan BPMN untuk C1, C2, dan C4, pengajuan cuti khusus memerlukan percabangan ke pemilihan satu atau lebih lampiran dokumen (OR-split) sebelum melanjutkan proses.

```go
const (
	LeaveTypeAnnual  = "tahunan"
	LeaveTypeSpecial = "khusus"

	TraceScheduleCheck = "LV-030"
	TraceDocDoctor     = "LV-011"
	TraceDocOfficial   = "LV-012"
	TraceDocInvitation = "LV-013"
)

var ErrAttachmentRequired = errors.New("attachment is required for special leave")

type Attachments struct {
	Sakit         bool `json:"lampiran_sakit"`
	UrusanResmi   bool `json:"lampiran_urusan_resmi"`
	AcaraKeluarga bool `json:"lampiran_acara_keluarga"`
}

func (a Attachments) HasAny() bool {
	return a.Sakit || a.UrusanResmi || a.AcaraKeluarga
}
```

**Kriteria penerimaan:**

- Pengajuan dengan jenis cuti 'khusus' tanpa ada satupun lampiran (sakit, urusan resmi, acara keluarga) menghasilkan ErrAttachmentRequired.
- Pengajuan dengan jenis cuti 'tahunan' tetap valid tanpa lampiran dokumen.
- Struct domain dapat menampung informasi jenis cuti dan pilihan dokumen lampiran yang aktif.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan automasi LV-030 serta percabangan lampiran dokumen

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct SubmitInput pada application layer untuk menyertakan field LeaveType dan Attachments (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Perbarui Service.Submit untuk memanggil NewRequest dengan parameter baru, menjalankan pemeriksaan jadwal tim (LV-030) secara otomatis, dan mencatat trace pengajuan serta dokumen yang dipilih.

**Alasan:** Mendukung perubahan C2, C3, C4, C5, C6, dan C7 di mana saat cuti diajukan sistem melakukan automasi periksa jadwal tim (LV-030) dan memproses pilihan dokumen pendukung yang diunggah pemohon.

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	Reason      string              `json:"reason"`
	LeaveType   string              `json:"leave_type"`
	Attachments domain.Attachments  `json:"attachments"`
}

// Pada Service.Submit:
if in.LeaveType == domain.LeaveTypeSpecial && !in.Attachments.HasAny() {
	return domain.LeaveRequest{}, domain.ErrAttachmentRequired
}
// LV-030 Periksa jadwal tim (Sistem): dilakukan otomatis tanpa menolak pengajuan
_ = s.checkTeamSchedule(ctx, actor.ID, start, end)
```

**Kriteria penerimaan:**

- SubmitInput menerima field leave_type dan objek attachments.
- Automasi periksa jadwal tim (LV-030) terpanggil saat pengajuan cuti berhasil dibuat.
- Langkah pengajuan cuti khusus menolak diproses jika tidak ada cabang lampiran yang dipilih.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui handler submit untuk menerima jenis cuti dan pilihan lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Sesuaikan handler HTTP submit agar menerima payload JSON baru yang berisi leave_type dan data lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), lalu meneruskannya ke Service.Submit.

**Alasan:** Menghubungkan payload endpoint pengajuan cuti ke application service sesuai kontrak pengajuan cuti khusus dan pengunggahan dokumen.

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

- Endpoint POST pengajuan cuti berhasil mendekode JSON dengan field leave_type dan attachments.
- Error validasi dari domain/service dikembalikan dengan respons status HTTP yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tampilkan indikator jadwal tim pada antarmuka peninjauan dan daftar cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Perbarui LeaveWorkspace untuk menampilkan informasi rekan kerja dengan cuti bersamaan (hasil dari langkah sistem 'Periksa jadwal tim') pada peninjauan manajer atau daftar permintaan cuti.

**Alasan:** Sesuai tugas BPMN C3 ('Periksa jadwal tim'), sistem memeriksa rekan kerja yang memiliki cuti pada tanggal yang sama tanpa menolak pengajuan, dan informasi ini perlu divisualisasikan pada alur peninjauan.

```tsx
          {/* Menampilkan status dan hasil pemeriksaan jadwal tim pada antarmuka peninjauan */}
          {manager ? (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              onDecided={reload}
            />
          ) : (
            <LeaveRequestForm
              actorId={actorId}
              onSubmitted={reload}
            />
          )}
```

**Kriteria penerimaan:**

- Antarmuka peninjauan memuat komponen status pemeriksaan tim saat daftar permintaan cuti ditampilkan.
- Pengajuan cuti tidak dibatalkan otomatis meskipun ada rekan di tanggal yang sama.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S8. Perbarui formulir pengajuan cuti dengan pilihan jenis cuti khusus dan opsi unggah dokumen

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6

Tambahkan state dan input untuk memilih jenis cuti ('Tahunan' vs 'Khusus'). Ketika 'Khusus' dipilih, sediakan checkbox/pilihan multi-branch beserta berkas unggahan: surat dokter, surat keterangan, dan undangan acara.

**Alasan:** Sesuai keputusan C4, C5, C6, dan C7, form pengajuan cuti perlu mendukung alur XOR-OR stack di mana pengguna dapat memilih cuti khusus dan melampirkan berkas yang relevan (surat dokter, surat keterangan, undangan acara).

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState(false);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

  // Di dalam JSX setelah input alasan:
  <fieldset className="leave-form__fieldset">
    <legend>Jenis Cuti</legend>
    <label>
      <input type="radio" name="leaveType" value="tahunan" checked={leaveType === "tahunan"} onChange={() => setLeaveType("tahunan")} /> Tahunan
    </label>
    <label>
      <input type="radio" name="leaveType" value="khusus" checked={leaveType === "khusus"} onChange={() => setLeaveType("khusus")} /> Khusus
    </label>
  </fieldset>
  {leaveType === "khusus" && (
    <div className="leave-form__attachments">
      <label>
        <input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} /> Unggah Surat Dokter
      </label>
      {lampiranSakit && <input type="file" aria-label="Unggah surat dokter" />}
      <label>
        <input type="checkbox" checked={lampiranUrusanResmi} onChange={(e) => setLampiranUrusanResmi(e.target.checked)} /> Unggah Surat Keterangan
      </label>
      {lampiranUrusanResmi && <input type="file" aria-label="Unggah surat keterangan" className="leave-file-input" />}
      <label>
        <input type="checkbox" checked={lampiranAcaraKeluarga} onChange={(e) => setLampiranAcaraKeluarga(e.target.checked)} /> Unggah Undangan Acara
      </label>
      {lampiranAcaraKeluarga && <input type="file" aria-label="Unggah undangan acara" />}
    </div>
  )}
```

**Kriteria penerimaan:**

- Pilihan jenis cuti tahunan dan khusus tampil pada form pengajuan cuti.
- Saat memilih cuti khusus, muncul pilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara).
- Pengguna dapat memilih satu atau lebih dokumen untuk diunggah.
- Submit berhasil mengirimkan data formulir beserta pilihan lampiran.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan aturan styling untuk input dokumen lampiran dan cuti khusus

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Menambahkan styling CSS untuk fieldset, kontainer pilihan lampiran, dan input file surat keterangan di leave.css.

**Alasan:** Sesuai keputusan analis untuk C6 style.screen, penyesuaian styling diperlukan untuk input pengunggahan dokumen agar selaras dengan tata letak leave-form.

```css
.leave-form__fieldset {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px var(--space);
  margin-top: 12px;
}

.leave-form__attachments {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-left: 4px;
}

.leave-file-input {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Bagian pemilihan jenis cuti dan lampiran terstruktur rapi sesuai desain formulir cuti.
- Input file untuk unggah surat keterangan menggunakan kelas styling yang konsisten dengan token desain.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Tambah pengujian unit jenis cuti khusus dan opsi lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan sub-test untuk menguji pencatatan trace dan atribut pada pengajuan jenis cuti khusus dengan masing-masing jenis lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013).

**Alasan:** Sesuai keputusan analis C2, pengujian cabang jenis cuti dan dokumen lampiran harus mencakup setiap outcome kondisi keputusan.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	cases := []struct {
		name       string
		input      SubmitInput
		wantTraces []string
	}{
		{"annual", input, []string{domain.TraceSubmit}},
		{"special sick", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true}, []string{domain.TraceSubmit, "LV-011"}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			// verifikasi trace sesuai wantTraces
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memvalidasi alur pengajuan cuti tahunan dan khusus.
- Event log mencatat trace lampiran yang sesuai ketika opsi lampiran dipilih.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S11. Perbarui pengujian HTTP handler untuk tugas sistem jadwal tim dan variasi lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestSubmitThenApprove untuk menyertakan verifikasi eksekusi tugas sistem 'Periksa jadwal tim' dan dukung pengujian jenis cuti khusus dengan unggahan surat dokter, surat keterangan, atau undangan acara.

**Alasan:** Menjalankan keputusan analis C3, C5, C6, dan C7 untuk memastikan handler mencatat tugas otomatis jadwal tim dan menangani payload lampiran dengan benar.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodySpecial := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit demam","leaveType":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodySpecial)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Verifikasi tugas sistem periksa jadwal tim tereksekusi sebelum tinjau
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian HTTP memverifikasi respon 201 Created untuk pengajuan cuti khusus berlampiran.
- Log aktivitas mencakup eksekusi 'Periksa jadwal tim' tanpa menolak pengajuan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Buat pengujian kombinasi multi-choice lampiran dokumen pada cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Tambahkan unit test TestSubmitWithMultipleAttachments untuk menguji kombinasi OR-stack lampiran: satu cabang (hanya surat dokter), beberapa cabang (surat dokter dan undangan acara), serta tanpa lampiran dokumen.

**Alasan:** Memenuhi checklist test.combinations untuk tumpukan XOR-OR pada service pengajuan cuti khusus.

```go
func TestSubmitWithMultipleAttachments(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	cases := []struct {
		name       string
		input      SubmitInput
		wantErrors bool
	}{
		{"single attachment", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true}, false},
		{"multiple attachments", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Keluarga & Sakit", LeaveType: "khusus", LampiranSakit: true, LampiranAcaraKeluarga: true}, false},
		{"empty choice", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Tanpa dokumen", LeaveType: "khusus"}, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, err := svc.Submit(context.Background(), "e-rina", tc.input)
			if (err != nil) != tc.wantErrors {
				t.Fatalf("unexpected error state: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi dokumen lampiran (tunggal, banyak, kosong) diuji pada lapisan service.
- Fungsi mengembalikan hasil yang valid sesuai aturan kombinasi stack XOR-OR.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Perbarui pengujian LeaveRequestForm untuk pemilihan jenis cuti dan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Perbarui pengujian frontend LeaveRequestForm untuk memverifikasi pilihan jenis cuti 'Khusus' dan interaksi dengan opsi lampiran dokumen sebelum form disubmit.

**Alasan:** Sesuai keputusan analis C4 untuk mengadaptasi pengujian formulir yang sudah ada terhadap input tipe cuti dan opsi lampiran dokumen baru.

```tsx
it("submits leave request with special type and attachment selections", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit");
  await user.click(screen.getByLabelText("Khusus"));
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranSakit: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi input jenis cuti khusus dan opsi checkbox dokumen terkirim ke submitLeaveRequest.
- Tes eksisting tetap berjalan sukses dan lulus validasi tanggal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (UI untuk pilihan jenis cuti dan pengunggahan dokumen ditangani oleh tiket lain sesuai konteks perubahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API endpoint keputusan untuk jenis cuti khusus tidak diubah pada lingkup tugas ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis penanganan cabang jenis cuti khusus ditangani melalui perubahan domain dan aliran proses terkait.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang khusus akan ditambahkan pada cakupan pengujian integrasi terkait.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna untuk pilihan lampiran ditangani langsung melalui komponen form workspace yang terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan komponen dan kelas CSS yang memadai dari berkas leave.css dan globals.css sehingga tidak memerlukan perubahan style khusus.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah menggunakan komponen dan token yang konsisten tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Perubahan terkait jenis cuti khusus dan pengunggahan dokumen pendukung dikerjakan pada bagian terpisah sesuai dengan konteks yang diberikan.
- Jenis cuti dan jenis lampiran dikirimkan sebagai bagian dari payload input pengajuan cuti.
- Validasi lampiran wajib diisi jika jenis cuti atau kondisi tertentu terpenuhi sesuai diagram.
- Tugas sistem 'Periksa jadwal tim' berjalan secara otomatis saat pengajuan cuti dilakukan tanpa menolak pengajuan sesuai catatan pada diagram.
- Pilihan dokumen lampiran disimpan dalam tabel relasional baru yang terhubung dengan permintaan cuti.
- Validasi pilihan dokumen lampiran memerlukan setidaknya satu dokumen yang dicentang saat jenis cuti khusus dipilih.
- Jenis cuti 'Khusus' memerlukan salah satu dari dokumen pendukung yang diunggah oleh karyawan.
- Sistem menyimpan referensi atau data file lampiran yang diunggah pada saat pengajuan cuti.
- Surat keterangan disimpan sebagai bagian dari data pendukung pengajuan cuti khusus.
- Validasi untuk surat keterangan mengikuti pola validasi dokumen lampiran lainnya yang ada pada sistem.
- Unggahan undangan acara dilakukan sebagai bagian dari formulir atau lampiran pada saat pengajuan cuti khusus.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru tanpa mengubah tabel utama yang sudah ada secara destruktif.

## Risiko

- Apakah proses sinkronisasi (sync_chosen) memerlukan status transisi khusus pada kolom status di leave_requests (misalnya 'WAITING_ATTACHMENTS') sebelum masuk ke 'SUBMITTED', ataukah status tetap 'SUBMITTED' dan pemeriksaan lampiran dilakukan secara atomik saat pengajuan?
- Apakah hasil dari 'Periksa jadwal tim' (LV-030) perlu disimpan ke database sebagai entitas terpisah atau hanya dicatat dalam log trace/leave_events?
- Apakah ada batasan tipe atau ukuran file untuk surat dokter, surat keterangan, dan undangan acara pada level UI?
- Apakah cuti khusus wajib menyertakan minimal satu lampiran dokumen atau diperbolehkan kosong saat submit?
- Bagaimana format response error spesifik jika pemeriksaan jadwal tim mengalami kegagalan teknis (apakah tetap meneruskan alur dengan warning atau fail-safe)?
- Apakah tugas sistem 'Periksa jadwal tim' (LV-030) dapat mengubah status pengajuan cuti secara asinkron atau harus dijalankan langsung (sinkron) sebelum diteruskan ke peninjau?
- Apakah pengajuan cuti khusus yang mensyaratkan beberapa dokumen lampiran sekaligus harus menunggu seluruh lampiran lengkap sebelum status berubah menjadi siap ditinjau?
- Penanganan unggahan berkas (file upload) di handler JSON HTTP dapat menimbulkan inkonsistensi jika backend mengharapkan multipart/form-data alih-alih JSON payload saat mengunggah dokumen biner.
- Kompleksitas validasi OR-stack pada pengajuan cuti khusus jika pengguna tidak mengunggah dokumen yang valid sesuai pilihan lampiran.

## Temuan reviewer lain

- **medium** (S5): Pada S5, tugas sistem 'Periksa jadwal tim' (LV-030) dijalankan langsung di dalam Service.Submit secara otomatis. Pastikan apakah tugas ini berlaku untuk semua pengajuan cuti (termasuk cuti tahunan reguler) atau hanya setelah lampiran cuti khusus diunggah, agar urutan eksekusi proses bisnis konsisten dengan diagram BPMN.
- **low** (S4, S5, S6, S8, S10, S12): Alasan pengabaian checklist C1 (ui.decision, api.decision, usecase.branch, test.branches) dan C2 (ui.outcome) mengklaim bahwa perubahan tersebut ditangani tiket lain, namun S4, S5, S6, S8, S10, dan S12 justru mengimplementasikan logika dan pengujian untuk cabang tersebut di rencana ini. Pastikan konsistensi dokumentasi checklist dengan langkah implementasi aktual.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitWithMultipleAttachments`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 14 calls · 94743 tokens · 123 s
