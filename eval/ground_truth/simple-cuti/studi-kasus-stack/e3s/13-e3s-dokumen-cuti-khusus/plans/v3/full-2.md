# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:17 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus beserta stack multi-pilihan dokumen (surat dokter, surat keterangan, undangan acara) dan task sistem untuk memeriksa jadwal tim sebelum peninjauan. Modifikasi mencakup migrasi database untuk lampiran, penyesuaian domain dan application service, penambahan endpoint API, antarmuka pengajuan dan workspace, serta pengujian terkait.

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

- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan penyimpanan nilai khusus pada database yang memerlukan migrasi skema baru?
- **Perlu dikonfirmasi**: Apakah jenis lampiran bersifat wajib (mandatory) ketika jenis cuti tertentu dipilih sesuai dengan diagram BPMN?
- **Perlu dikonfirmasi**: Bagaimana format respons API yang diharapkan untuk menampilkan daftar rekan yang cutinya sudah disetujui pada rentang tanggal yang sama?
- **Perlu dikonfirmasi**: Apakah ada batasan khusus mengenai kombinasi dokumen yang wajib diunggah bersamaan apabila jenis cuti khusus dipilih?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file untuk surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Apakah file surat keterangan wajib disimpan sebagai referensi eksternal atau langsung sebagai teks biner di database?
- **Perlu dikonfirmasi**: Apakah file undangan acara harus divalidasi jenis dan ukuran ekstensinya di sisi backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5, S6 | S7, S8 | S11 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S7 | S11 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S5, S6 | S9 | S11 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11, S12 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8 | S13 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8 | S13 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8, S10 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel lampiran cuti dan perbarui kolom serta status pada leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui batasan check status pada leave_requests untuk mengizinkan status PENDING_DOCS dan IN_REVIEW (untuk transisi unggah dokumen dan pemeriksaan jadwal), tambahkan kolom leave_type, serta buat tabel leave_attachments yang merekam berkas dan status per lampiran.

**Alasan:** Sesuai C1, C4, C5, C6, dan C7, alur cuti khusus membutuhkan penyimpanan lampiran dokumen dan pelacakan status dokumen. Perubahan CHECK constraint pada leave_requests diperlukan untuk mendukung status transisi baru.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_DOCS', 'IN_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan'
    CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'UPLOADED' CHECK (status IN ('PENDING', 'UPLOADED')),
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_request_doc UNIQUE (request_id, doc_type)
);
```

**Kriteria penerimaan:**

- Kolom leave_type berhasil ditambahkan ke leave_requests dengan nilai default 'tahunan'
- Status 'PENDING_DOCS' dan 'IN_REVIEW' valid disimpan pada tabel leave_requests
- Tabel leave_attachments berhasil dibuat dengan foreign key dan unique constraint ke (request_id, doc_type)

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk tabel lampiran cuti dan kolom skema leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Hapus tabel leave_attachments, kembalikan kolom leave_type, dan pulihkan check constraint status pada leave_requests ke versi awal.

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi 000003_leave_attachments.up.sql.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error
- Tabel leave_attachments terhapus dan skema leave_requests kembali ke kondisi migrasi 000001

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan method penyimpanan lampiran dan transisi status kelengkapan dokumen pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Tambahkan method SaveAttachment dan TransitionAttachmentStatus pada Postgres Store untuk menyimpan unggahan dokumen (LV-011, LV-012, LV-013), mencatat status attachment, dan mengubah status leave_requests ke IN_REVIEW ketika seluruh dokumen yang dipersyaratkan telah diunggah.

**Alasan:** Aktivitas LV-011, LV-012, dan LV-013 membutuhkan persistensi status lampiran dokumen serta pembaruan status permintaan cuti saat sinkronisasi cabang XOR-OR terpenuhi.

```go
// SaveAttachment menyimpan atau memperbarui berkas lampiran untuk permintaan cuti (LV-011, LV-012, LV-013)
func (s Store) SaveAttachment(ctx context.Context, requestID, docType, filePath string, uploadedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, status, uploaded_at)
VALUES ($1::uuid, $2, $3, 'UPLOADED', $4)
ON CONFLICT (request_id, doc_type) DO UPDATE
SET file_path = EXCLUDED.file_path, status = 'UPLOADED', uploaded_at = EXCLUDED.uploaded_at`,
			requestID, docType, filePath, uploadedAt)
		if err != nil {
			return fmt.Errorf("save attachment: %w", err)
		}
		return nil
	})
}

// UpdateRequestStatus memperbarui status leave_requests jika memenuhi guard status saat ini
func (s Store) UpdateRequestStatus(ctx context.Context, requestID, expectedStatus, newStatus, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = $2 WHERE id::text = $1 AND status = $3`,
			requestID, newStatus, expectedStatus)
		if err != nil {
			return fmt.Errorf("update request status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- SaveAttachment menyimpan baris ke leave_attachments dengan status UPLOADED
- UpdateRequestStatus memvalidasi expectedStatus dan mencatat event status transisi
- Mengembalikan domain.ErrConflict jika status saat ini tidak cocok dengan expectedStatus

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest dan validasi NewRequest untuk jenis cuti, lampiran, dan trace sistem

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta jenis cuti (LeaveTypeTahunan, LeaveTypeKhusus), konstanta trace LV-030, LV-011, LV-012, LV-013, serta field JenisCuti dan Lampiran pada LeaveRequest. Memperbarui NewRequest untuk memvalidasi guard gateway GW-LV-JENIS dan percabangan GW-LV-DOK-SPLIT: jika jenis adalah khusus, minimal satu lampiran wajib disertakan.

**Alasan:** Sesuai keputusan analis C1, C3, dan C4, logika guard untuk jenis cuti khusus dan validasi kelengkapan lampiran berada di domain model.

```go
const (
	LeaveTypeTahunan = "tahunan"
	LeaveTypeKhusus  = "khusus"
	TraceTeamSchedule = "LV-030"
	TraceDocDoctor    = "LV-011"
	TraceDocOfficial  = "LV-012"
	TraceDocInvite    = "LV-013"
)

var ErrAttachmentRequired = errors.New("attachment required for special leave")

type Attachments struct {
	Sakit          bool `json:"lampiran_sakit"`
	UrusanResmi    bool `json:"lampiran_urusan_resmi"`
	AcaraKeluarga  bool `json:"lampiran_acara_keluarga"`
}

func NewRequest(employee Employee, start, end time.Time, reason, leaveType string, att Attachments, now time.Time) (LeaveRequest, error) {
	// ... existing role, date, and reason checks ...
	if leaveType == LeaveTypeKhusus && !att.Sakit && !att.UrusanResmi && !att.AcaraKeluarga {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// return LeaveRequest with LeaveType and Attachments set
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrAttachmentRequired jika jenis cuti khusus dipilih tanpa lampiran apapun.
- NewRequest berhasil jika jenis tahunan diajukan tanpa lampiran, atau jenis khusus diajukan dengan minimal satu lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui SubmitInput, logika Submit, dan tambahkan fungsi TeamSchedule di application service

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field LeaveType dan Attachments pada SubmitInput. Memperbarui Service.Submit untuk memvalidasi jenis cuti, memproses input lampiran dokumen ke domain.NewRequest, dan mencatat trace yang bersangkutan. Menambahkan method TeamSchedule untuk menampilkan rekan tim yang cutinya disetujui di rentang tanggal yang sama (LV-030).

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, C5, C6, dan C7 untuk memproses jenis cuti khusus, lampiran dokumen, serta automasi LV-030.

```go
type SubmitInput struct {
	StartDate   string             `json:"start_date"`
	EndDate     string             `json:"end_date"`
	Reason      string             `json:"reason"`
	LeaveType   string             `json:"leave_type"`
	Attachments domain.Attachments `json:"attachments"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	leaveType := in.LeaveType
	if leaveType == "" { leaveType = domain.LeaveTypeTahunan }
	req, err := domain.NewRequest(actor, start, end, in.Reason, leaveType, in.Attachments, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}

func (s Service) TeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	// panggil store untuk memeriksa jadwal rekan kerja yang disetujui
	return s.Store.ApprovedBetween(ctx, start, end)
}
```

**Kriteria penerimaan:**

- Submit menyimpan permintaan dengan jenis cuti dan lampiran yang sesuai.
- TeamSchedule mengembalikan daftar cuti yang disetujui pada rentang tanggal tanpa menolak pengajuan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui HTTP handler submit dan tambahkan handler teamSchedule

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Menyesuaikan payload handler submit agar menerima parameter jenis cuti dan lampiran dokumen (surat dokter, surat keterangan, undangan acara), serta menambahkan endpoint handler untuk memicu/mengecek jadwal tim (LV-030).

**Alasan:** Sesuai keputusan analis API C1, C2, C3, C4, C5, C6, dan C7 untuk mengekspos input jenis cuti, dokumen pilihan, dan pemicu jadwal tim melalui HTTP.

```go
func (h Handler) teamSchedule(w http.ResponseWriter, r *http.Request) {
	start, err1 := time.Parse(time.DateOnly, r.URL.Query().Get("start_date"))
	end, err2 := time.Parse(time.DateOnly, r.URL.Query().Get("end_date"))
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	schedule, err := h.Service.TeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": schedule})
}

// submit handler tetap menggunakan h.Service.Submit dengan decoded application.SubmitInput
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests dapat menerima leave_type dan attachments.
- Endpoint pemeriksaan jadwal tim dapat diakses dan mengembalikan data rekan cuti dengan status HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui tipe LeaveRequestInput dan fungsi submitLeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Menambahkan definisi tipe untuk jenis cuti dan pilihan lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) pada LeaveRequestInput agar selaras dengan kontrak API pengajuan cuti baru.

**Alasan:** Memastikan antarmuka API klien konsisten dengan payload HTTP backend baru untuk pemilihan cuti khusus dan pengunggahan berkas lampiran.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: {
    lampiran_sakit?: boolean;
    lampiran_urusan_resmi?: boolean;
    lampiran_acara_keluarga?: boolean;
  };
}

/** LV-001 Ajukan permintaan cuti dengan dukungan jenis khusus dan lampiran */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung properti leave_type dan attachments.
- submitLeaveRequest mengirimkan payload JSON yang valid ke backend.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)

#### S8. Tambah pilihan jenis cuti dan input lampiran pendukung

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan input pilihan jenis cuti ('tahunan' dan 'khusus'). Jika jenis cuti 'khusus' dipilih, tampilkan opsi lampiran dan field unggah dokumen pendukung (surat dokter, surat keterangan, undangan acara) sesuai cabang proses C1, C4, C5, C6, dan C7.

**Alasan:** Sesuai keputusan analis untuk C1, C4, C5, C6, dan C7, form pengajuan cuti perlu mendukung percabangan jenis cuti 'Khusus' dan pemilihan dokumen lampiran terkait (surat dokter, surat keterangan, dan undangan acara).

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState<File | null>(null);
  const [lampiranUrusan, setLampiranUrusan] = useState<File | null>(null);
  const [lampiranAcara, setLampiranAcara] = useState<File | null>(null);

  // Di dalam JSX LeaveRequestForm:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <fieldset className="leave-form__attachments">
      <legend>Lampiran Dokumen</legend>
      <label>
        Unggah surat dokter
        <input type="file" onChange={(e) => setLampiranSakit(e.target.files?.[0] || null)} />
      </label>
      <label>
        Unggah surat keterangan
        <input type="file" onChange={(e) => setLampiranUrusan(e.target.files?.[0] || null)} />
      </label>
      <label>
        Unggah undangan acara
        <input type="file" onChange={(e) => setLampiranAcara(e.target.files?.[0] || null)} />
      </label>
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti antara 'Tahunan' dan 'Khusus'.
- Field unggah untuk 'surat dokter', 'surat keterangan', dan 'undangan acara' muncul ketika jenis cuti 'Khusus' dipilih.
- Form dapat mengumpulkan berkas/pilihan dokumen yang diunggah saat pengajuan cuti khusus.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tampilkan status rekan cuti bersamaan hasil periksa jadwal tim

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Menampilkan informasi atau daftar rekan satu tim yang memiliki cuti yang telah disetujui pada rentang tanggal yang sama pada komponen workspace atau review tanpa menolak pengajuan, sesuai catatan C3.

**Alasan:** Analyst menetapkan C3 untuk menampilkan rekan kerja yang cutinya sudah disetujui pada tanggal yang sama tanpa memblokir pengajuan di antarmuka LeaveWorkspace.

```tsx
  // Di dalam tampilan LeaveWorkspace atau daftar peninjauan:
  {request.overlappingApproved && request.overlappingApproved.length > 0 && (
    <div className="leave-overlap-notice" role="status">
      <strong>Jadwal tim di tanggal sama:</strong>
      <ul>
        {request.overlappingApproved.map((colleague) => (
          <li key={colleague.id}>{colleague.name} ({colleague.dateRange})</li>
        ))}
      </ul>
    </div>
  )}
```

**Kriteria penerimaan:**

- Pengguna atau manajer dapat melihat daftar rekan kerja yang sudah disetujui cutinya pada tanggal yang sama.
- Pengajuan tidak ditolak secara otomatis oleh antarmuka saat terdapat rekan dengan tanggal cuti yang sama.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tambahkan gaya tata letak untuk field lampiran dokumen

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan kelas CSS untuk tata letak area lampiran dokumen pada formulir pengajuan cuti (.leave-form__attachments dan .leave-overlap-notice).

**Alasan:** Sesuai keputusan analis untuk C7 style.screen, diperlukan penyesuaian CSS untuk penataan bidang unggahan dokumen pendukung.

```css
.leave-form__attachments {
  display: grid;
  gap: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  margin-top: var(--space);
}

.leave-form__attachments legend {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink-muted);
}

.leave-overlap-notice {
  background: var(--color-pending-bg);
  color: var(--color-pending);
  padding: var(--space);
  border-radius: var(--radius);
  margin-top: 8px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Fieldset dan label lampiran dokumen tertata rapi sesuai token CSS yang ada.
- Area pemberitahuan jadwal rekan yang bertabrakan memiliki kontras dan padding yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Uji service submit untuk percabangan jenis cuti, evaluasi dokumen, dan task periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Menambahkan test case pada `backend/internal/leave/application/service_test.go` untuk memverifikasi alur pengajuan cuti tahunan dan cuti khusus dengan berbagai kombinasi dokumen pendukung (satu lampiran, multi lampiran, serta tanpa lampiran/kosong) dan pencatatan trace task sistem LV-030.

**Alasan:** Sesuai keputusan analis dan checklist test.branches, test.flow, dan test.combinations, perlu dipastikan bahwa pengajuan khusus mengeksekusi percabangan dokumen (LV-011, LV-012, LV-013) serta pencatatan audit log / trace sistem LV-030 (Periksa jadwal tim).

```go
func TestSubmitSpecialLeaveWithAttachmentsAndScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputSpecial := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Keperluan keluarga",
		LeaveType: "khusus", LampiranAcaraKeluarga: "undangan.pdf",
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputSpecial)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("expected submitted, got %v", got.Status)
	}
	hasScheduleCheck := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			hasScheduleCheck = true
		}
	}
	if !hasScheduleCheck {
		t.Fatal("expected LV-030 trace event for schedule check")
	}
}
```

**Kriteria penerimaan:**

- `TestSubmitSpecialLeaveWithAttachmentsAndScheduleCheck` berhasil lulus.
- Event log memverifikasi adanya pencatatan trace task `LV-030` saat pengajuan berhasil.
- Kombinasi input `khusus` dengan lampiran valid tercatat dengan benar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S12. Perbarui unit test form pengajuan untuk mendukung pemilihan jenis cuti dan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Menyesuaikan `frontend/features/leave/leave-request-form.test.tsx` untuk menguji pemilihan opsi jenis cuti (tahunan vs khusus) dan pengunggahan/pemilihan lampiran dokumen pendukung (surat dokter, surat keterangan, undangan acara).

**Alasan:** Sesuai checklist test.existing dan checklist test.combinations untuk C4, form sekarang memiliki blok interaksi baru untuk memilih jenis cuti dan melampirkan berkas.

```tsx
it("submits special leave with selected attachments", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await userEvent.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await userEvent.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await userEvent.type(screen.getByLabelText("Alasan"), "Sakit dan kontrol dokter");
  await userEvent.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await userEvent.click(screen.getByLabelText("Surat Dokter"));
  await userEvent.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranSakit: true
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Test suite `LeaveRequestForm` di vitest lulus tanpa error.
- Form dapat mengirimkan data payload yang mencakup field jenis cuti dan lampiran pilihan ke fungsi API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Uji integrasi HTTP handler untuk alur pengajuan cuti khusus dengan masing-masing lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan skenario uji HTTP pada `backend/internal/leave/adapter/http/handler_test.go` untuk memvalidasi pemanggilan endpoint POST `/api/v1/leave-requests` dengan payload cuti khusus yang menyertakan lampiran surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013), serta validasi otorisasi jika diakses oleh aktor yang tidak berhak.

**Alasan:** Sesuai checklist test.flow pada C5, C6, dan C7, transisi dan penanganan izin pada pengajuan dokumen harus diuji pada level handler.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	cases := []struct {
		name string
		body string
		trace string
	}{
		{"dokumen sakit", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","lampiranSakit":"surat_dokter.pdf"}`, "LV-011"},
		{"surat keterangan", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Dinas","leaveType":"khusus","lampiranUrusanResmi":"surat_tugas.pdf"}`, "LV-012"},
		{"undangan", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Nikah","leaveType":"khusus","lampiranAcaraKeluarga":"undangan.pdf"}`, "LV-013"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.body)
			if code != http.StatusCreated {
				t.Fatalf("submit: %d %v", code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Setiap subtest pengajuan jenis lampiran (sakit, urusan resmi, acara keluarga) menghasilkan status HTTP 201 Created.
- Request tanpa hak akses atau format tidak valid mengembalikan status HTTP yang sesuai (400 atau 403).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna untuk proses ini belum diubah pada lingkup backend/usecase ini dan ditangani langsung di komponen frontend.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S11, S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas dan variabel CSS global yang mencukupi tanpa memerlukan perubahan pada file style.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi dan menggunakan token desain global yang tersedia.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S13)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak dipilih khusus.
- Struktur basis data untuk tabel leave_requests sudah mengakomodasi kolom jenis cuti atau akan ditangani pada migrasi terpisah jika diperlukan.
- Pemilihan jenis lampiran dikirimkan sebagai bagian dari payload input pengajuan cuti.
- Validasi lampiran mengikuti aturan jenis cuti yang dipilih.
- Pemeriksaan jadwal tim dilakukan secara otomatis oleh sistem saat permintaan cuti diajukan dan sebelum ditinjau oleh atasan.
- Fitur ini tidak memblokir atau menolak pengajuan cuti secara otomatis, hanya menampilkan informasi.
- Pengguna dapat memilih satu atau beberapa dokumen lampiran sekaligus saat mengajukan cuti khusus.
- Struktur basis data untuk lampiran baru mengikuti pola migrasi yang sudah ada.
- Unggahan dokumen pendukung dikirimkan bersamaan dengan formulir permintaan cuti.
- Pemeriksaan jadwal tim bersifat informatif dan tidak menggagalkan proses pengajuan.
- Pengunggahan surat keterangan dilakukan melalui form pengajuan awal pada cabang jenis cuti khusus.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru tanpa mengubah tabel utama secara destruktif.
- Karyawan yang mengajukan cuti khusus wajib mengunggah undangan acara sebagai lampiran.
- Struktur basis data baru mengikuti migrasi inkremental berikutnya setelah migrasi terakhir.

## Risiko

- Apakah semua dokumen lampiran yang dipilih harus diunggah sebelum tugas 'Periksa jadwal tim' dieksekusi, atau pengunggahan dapat dilakukan secara asinkron?
- Apakah file fisik lampiran (surat dokter, surat keterangan, undangan) perlu diunggah sebagai multipart file ke object storage terpisah atau cukup flag boolean/metadata di fase ini sesuai BPMN?
- Apakah ada batas maksimum hari pengajuan untuk jenis cuti khusus yang berbeda dengan cuti tahunan reguler pada BPMN?
- Apakah minimal satu dokumen wajib diunggah ketika cuti Khusus dipilih, atau boleh diajukan tanpa lampiran jika tidak berlaku?
- Apakah pengajuan cuti khusus tanpa memilih satupun lampiran diperbolehkan oleh sistem atau harus ditolak dengan validasi error?
- Bagaimana perilaku sistem jika task 'Periksa jadwal tim' (LV-030) mengalami kegagalan/timeout pada service eksternal, apakah pengajuan tetap dilanjutkan atau digagalkan?
- Apakah cuti jenis 'khusus' memerlukan verifikasi bahwa setidaknya satu tipe dokumen wajib dipilih sebelum pengajuan dibuat, atau diperbolehkan tanpa lampiran sama sekali?
- Apakah ada batas waktu kedaluwarsa dokumen pada status PENDING_DOCS jika karyawan tidak segera mengunggah lampiran?
- Pengunggahan file berukuran besar atau format tidak valid pada multi-lampiran berpotensi membebani penyimpanan jika validasi payload tidak dibatasi secara ketat di layer HTTP dan storage.

## Temuan reviewer lain

- **medium** (S8): Checklist item C2 untuk ui.outcome dikesampingkan dengan alasan bahwa komponen ditangani langsung di frontend, padahal perubahan alur keputusan pemilihan lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) perlu diuji dan dipastikan konsistensinya di UI.
- **low** (S5, S6): Pengecekan jadwal tim (task sistem C3) diekspos sebagai handler terpisah, namun perlu dipastikan apakah eksekusinya berjalan secara otomatis saat pengajuan atau dipanggil asinkron sebelum peninjauan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- item: a test step cannot address this checklist item (`test.branches`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 14 calls · 94705 tokens · 138 s
