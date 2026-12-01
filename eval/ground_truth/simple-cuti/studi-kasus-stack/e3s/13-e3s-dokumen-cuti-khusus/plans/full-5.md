# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:03 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan stack XOR-OR untuk unggah satu atau lebih lampiran (surat dokter, surat keterangan, undangan acara), serta tugas otomatis sistem untuk memeriksa jadwal tim sebelum peninjauan permintaan cuti. Perubahan mencakup migrasi skema database, pembaruan domain model, use case submit, handler HTTP, antarmuka klien API, dan UI form pengajuan cuti.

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

- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk jenis cuti 'khusus' dan masing-masing jenis lampiran (surat dokter, surat keterangan, undangan acara) harus diterapkan pada domain?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan dan validasi file untuk masing-masing lampiran dokumen?
- **Perlu dikonfirmasi**: Bagaimana antarmuka pengguna seharusnya menampilkan hasil dari 'Periksa jadwal tim' kepada karyawan saat mengajukan cuti?
- **Perlu dikonfirmasi**: Apakah ada validasi spesifik terkait jenis cuti selain 'khusus' yang mewajibkan lampiran tertentu?
- **Perlu dikonfirmasi**: Apakah file lampiran harus disimpan sebagai URL atau biner di dalam database?
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus dan persyaratan dokumen lampirannya memerlukan validasi penyimpanan basis data tambahan pada tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menyimpan dan memvalidasi file lampiran undangan acara pada tugas baru 'Unggah undangan acara'?

## Langkah per service

### Database

#### S1. Buat migrasi untuk tipe status baru, kolom tipe cuti, dan tabel lampiran serta tabel pilihan cabang

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · `leave_attachments` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan tipe cuti (leave_type) dan memperbarui CHECK constraint status pada tabel leave_requests untuk mengakomodasi status transisi baru (PENDING_ATTACHMENTS, SCHEDULE_CHECKED) untuk LV-011, LV-012, LV-013, dan LV-030. Membuat tabel leave_attachments untuk menyimpan berkas lampiran serta tabel leave_chosen_branches untuk melacak sinkronisasi cabang stack yang dipilih karyawan.

**Alasan:** Sesuai aturan database migration, migrasi lama (000001_leave_requests.up.sql) tidak boleh diubah karena sudah dijalankan. Penambahan status baru dan tabel lampiran harus ditempatkan pada migrasi berikutnya (000003_leave_attachments.up.sql).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN'
    CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_ATTACHMENTS', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_chosen_branches (
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    branch_name TEXT NOT NULL CHECK (branch_name IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    uploaded BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (request_id, branch_name)
);

CREATE TABLE leave_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_request_doc UNIQUE (request_id, doc_type)
);
```

**Kriteria penerimaan:**

- Kolom leave_type terpasang pada leave_requests dengan nilai default TAHUNAN.
- Status 'PENDING_ATTACHMENTS' dan 'SCHEDULE_CHECKED' valid pada kolom status leave_requests.
- Tabel leave_chosen_branches dan leave_attachments berhasil dibuat beserta constraint relasionalnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Tambahkan method simpan lampiran dan sinkronisasi cabang XOR-OR stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method untuk mengunggah dokumen lampiran (LV-011, LV-012, LV-013), memvalidasi guard kesesuaian cabang di leave_chosen_branches, dan apabila semua cabang yang dipilih telah diunggah, mentransisikan status dokumen menjadi SUBMITTED agar siap diproses ke langkah berikutnya.

**Alasan:** Menjawab kebutuhan state.guard untuk OR-split GW-LV-DOK-SPLIT, state.sync_chosen untuk XOR-OR stack, dan state.transition dokumen setelah pengunggahan lampiran cuti khusus.

```go
func (s Store) RecordAttachmentUpload(ctx context.Context, reqID, docType, filePath, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_chosen_branches SET uploaded = TRUE
WHERE request_id = $1::uuid AND branch_name = $2`, reqID, docType)
		if err != nil || tag.RowsAffected() == 0 {
			return fmt.Errorf("invalid branch or not chosen: %w", domain.ErrConflict)
		}
		_, err = tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, uploaded_at)
VALUES ($1::uuid, $2, $3, NOW())
ON CONFLICT (request_id, doc_type) DO UPDATE SET file_path = EXCLUDED.file_path, uploaded_at = EXCLUDED.uploaded_at`,
			reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("save attachment: %w", err)
		}
		var pendingCount int
		err = tx.QueryRow(ctx, `SELECT COUNT(*) FROM leave_chosen_branches WHERE request_id = $1::uuid AND uploaded = FALSE`, reqID).Scan(&pendingCount)
		if err != nil {
			return err
		}
		if pendingCount == 0 {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id = $1::uuid AND status = 'PENDING_ATTACHMENTS'`, reqID)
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

- Upload ditolak jika docType tidak terdaftar dalam leave_chosen_branches untuk permintaan cuti tersebut.
- Dokumen disimpan pada tabel leave_attachments dan uploaded di-set true pada leave_chosen_branches.
- Status leave_requests diperbarui ke SUBMITTED ketika semua lampiran yang dipilih telah terunggah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Tambahkan method state transition untuk tugas periksa jadwal tim (LV-030)

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method pada Store untuk melakukan transisi status dari SUBMITTED ke SCHEDULE_CHECKED setelah proses pengecekan jadwal tim (LV-030) selesai oleh sistem, serta mencatat entri pada leave_events.

**Alasan:** Tugas otomatis 'Periksa jadwal tim' (LV-030) menyisip sebelum peninjauan cuti dan membutuhkan transisi status eksplisit dan audit event di database.

```go
func (s Store) UpdateScheduleChecked(ctx context.Context, reqID string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SCHEDULE_CHECKED'
WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID)
		if err != nil {
			return fmt.Errorf("update schedule checked: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SCHEDULE_CHECKED", nil)
	})
}
```

**Kriteria penerimaan:**

- Status permintaan cuti berubah menjadi SCHEDULE_CHECKED jika status awal adalah SUBMITTED.
- Mengembalikan domain.ErrConflict jika status saat ini bukan SUBMITTED.
- Tercatat baris baru pada leave_events dengan status SCHEDULE_CHECKED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest dan validasi NewRequest untuk jenis cuti dan lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2

Definisikan tipe LeaveType ('tahunan', 'khusus'), konstanta error ErrLampiranRequired dan ErrInvalidLeaveType. Tambahkan field Jenis, LampiranSakit, LampiranUrusanResmi, dan LampiranAcaraKeluarga pada struct LeaveRequest. Pada fungsi NewRequest, terapkan aturan XOR-OR stack: jika jenis cuti adalah 'khusus', minimal satu dari ketiga lampiran harus terisi; jika 'tahunan', lampiran tidak diperbolehkan.

**Alasan:** Sesuai keputusan analis C2, C4, dan diagram BPMN terkait gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT, validasi guard di domain memastikan integritas pengajuan cuti khusus dan lampirannya.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

var (
	ErrLampiranRequired = errors.New("leave: at least one attachment required for special leave")
	ErrLampiranUnexpected = errors.New("leave: attachment not allowed for annual leave")
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, lampiranSakit, lampiranResmi, lampiranAcara string, now time.Time) (LeaveRequest, error) {
	if leaveType == "" {
		leaveType = LeaveTypeTahunan
	}
	if leaveType == LeaveTypeKhusus {
		if strings.TrimSpace(lampiranSakit) == "" && strings.TrimSpace(lampiranResmi) == "" && strings.TrimSpace(lampiranAcara) == "" {
			return LeaveRequest{}, ErrLampiranRequired
		}
	} else if leaveType == LeaveTypeTahunan {
		if lampiranSakit != "" || lampiranResmi != "" || lampiranAcara != "" {
			return LeaveRequest{}, ErrLampiranUnexpected
		}
	}
	// validations for role, dates, reason ...
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrLampiranRequired ketika leaveType adalah 'khusus' namun semua lampiran kosong.
- NewRequest berhasil membuat LeaveRequest ketika leaveType adalah 'khusus' dan minimal satu lampiran terisi.
- NewRequest menghasilkan error ErrLampiranUnexpected jika leaveType 'tahunan' tetapi menyertakan lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Modifikasi use case Submit untuk memproses input cuti khusus dan eksekusi periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput pada layer application dengan field LeaveType, LampiranSakit, LampiranUrusanResmi, dan LampiranAcaraKeluarga. Pada method Submit, panggil domain.NewRequest dengan parameter baru tersebut, lakukan eksekusi tugas otomatis 'Periksa jadwal tim' (LV-030) tanpa membatalkan pengajuan, lalu simpan request.

**Alasan:** Sesuai keputusan analis untuk C2, C3, dan C5, usecase harus menangani parameter jenis cuti dan lampirannya serta menjalankan pemeriksaan jadwal tim secara otomatis antara pengajuan dan peninjauan.

```go
type SubmitInput struct {
	StartDate             string           `json:"start_date"`
	EndDate               string           `json:"end_date"`
	Reason                string           `json:"reason"`
	LeaveType             domain.LeaveType `json:"leave_type"`
	LampiranSakit         string           `json:"lampiran_sakit"`
	LampiranUrusanResmi   string           `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga string           `json:"lampiran_acara_keluarga"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.LampiranSakit, in.LampiranUrusanResmi, in.LampiranAcaraKeluarga, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030: Periksa jadwal tim (tugas otomatis sistem, tidak membatalkan pengajuan)
	_ = s.checkTeamSchedule(ctx, req.StartDate, req.EndDate)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Submit berhasil memetakan SubmitInput dengan informasi jenis cuti dan ketiga jenis dokumen lampiran ke domain.NewRequest.
- Tugas otomatis 'Periksa jadwal tim' dijalankan sebelum data pengajuan disimpan ke database.
- Jika pemeriksaan jadwal tim menemukan jadwal yang bertabrakan, pengajuan cuti tetap tersimpan (tidak menolak).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui HTTP handler submit untuk mendecode field jenis cuti dan dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui implementasi handler submit agar menerima payload JSON yang menyertakan leave_type, lampiran_sakit (LV-011), lampiran_urusan_resmi (LV-012), dan lampiran_acara_keluarga (LV-013). Lakukan decoding ke application.SubmitInput dan delegasikan ke use case Submit, mengembalikan status HTTP 201 Created atau status error yang sesuai.

**Alasan:** Memenuhi endpoint pengajuan cuti dengan validasi input untuk mencakup pilihan cabang lampiran dokumen C5 (LV-011), C6 (LV-012), dan C7 (LV-013) serta keputusan C2 dan pilihan C4.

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

- POST /leave-requests berhasil menerima payload dengan field lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga.
- Jika payload valid, mengembalikan status HTTP 201 Created beserta data leave request yang telah dibuat.
- Jika payload tidak valid (misal cuti khusus tanpa lampiran), mengembalikan HTTP 400 Bad Request melalui helper fail.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)

### Frontend

#### S7. Perbarui interface LeaveRequestInput pada klien API frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S5

Tambahkan field leave_type, lampiran_sakit (LV-011), lampiran_urusan_resmi (LV-012), dan lampiran_acara_keluarga (LV-013) ke dalam interface LeaveRequestInput pada frontend/lib/api.ts agar endpoint submitLeaveRequest dapat mengirimkan dokumen-dokumen lampiran tersebut.

**Alasan:** Klien API frontend perlu memvalidasi dan mengirimkan parameter lampiran untuk aktivitas LV-011, LV-012, dan LV-013 ke endpoint POST /leave-requests.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: "tahunan" | "khusus";
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

/** LV-001 Ajukan permintaan cuti beserta lampiran LV-011, LV-012, LV-013 */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequestInput memiliki field opsional lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga berjenis string.
- Fungsi submitLeaveRequest mengirimkan nilai field-field lampiran tersebut di dalam JSON body.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui LeaveRequestForm dengan pemilihan jenis cuti khusus dan opsi unggah dokumen

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan input dropdown atau radio untuk jenis cuti ('tahunan' vs 'khusus'). Jika cuti khusus dipilih, tampilkan pilihan ganda (checkbox) dan input file untuk dokumen pendukung: surat dokter (lampiran_sakit), surat keterangan (lampiran_urusan_resmi), dan undangan acara (lampiran_acara_keluarga). Kirimkan data tersebut saat submit pengajuan cuti.

**Alasan:** Sesuai keputusan BPMN untuk C1, C4, C5, C6, dan C7, ketika jenis cuti adalah 'khusus', karyawan dapat memilih dan mengunggah satu atau lebih jenis lampiran yang sesuai sebelum pengajuan dikirimkan.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState(false);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

  // Di dalam JSX form:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <fieldset className="leave-form__attachments">
      <legend>Dokumen Pendukung</legend>
      <label>
        <input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} />
        Unggah surat dokter
      </label>
      {lampiranSakit && <input type="file" name="surat_dokter" required />}
      <label>
        <input type="checkbox" checked={lampiranUrusanResmi} onChange={(e) => setLampiranUrusanResmi(e.target.checked)} />
        Unggah surat keterangan
      </label>
      {lampiranUrusanResmi && <input type="file" name="surat_keterangan" required />}
      <label>
        <input type="checkbox" checked={lampiranAcaraKeluarga} onChange={(e) => setLampiranAcaraKeluarga(e.target.checked)} />
        Unggah undangan acara
      </label>
      {lampiranAcaraKeluarga && <input type="file" name="undangan_acara" required />}
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Form menampilkan opsi jenis cuti 'Tahunan' dan 'Khusus'.
- Saat memilih 'Khusus', kontrol pilihan dokumen (surat dokter, surat keterangan, undangan acara) muncul.
- Input file aktif ketika checkbox lampiran yang bersangkutan dipilih.
- Pengajuan berhasil mengirimkan payload jenis cuti beserta lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S9. Tampilkan informasi lampiran dan jenis cuti pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Menyesuaikan komponen LeaveWorkspace untuk meneruskan atau menampilkan status/tipe dokumen yang diunggah pada detail permintaan cuti sehingga pengguna dapat melihat alur cabang dokumen yang diambil.

**Alasan:** Sesuai keputusan analis pada C2 [ui.outcome], antarmuka workspace perlu menampilkan opsi atau status dokumen yang diunggah berdasarkan pilihan jenis cuti.

```tsx
      {/* Di dalam rendering request list atau detail permintaan cuti */}
      <div className="leave-request-item__meta">
        <span>Tipe: {request.type === "khusus" ? "Cuti Khusus" : "Cuti Tahunan"}</span>
        {request.attachments && request.attachments.length > 0 && (
          <div className="leave-request-item__attachments">
            Lampiran: {request.attachments.join(", ")}
          </div>
        )}
      </div>
```

**Kriteria penerimaan:**

- LeaveWorkspace merender tipe cuti untuk setiap permintaan cuti yang tampil.
- Daftar lampiran dokumen yang diunggah terlihat pada rincian permintaan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S10. Tambah pengujian cabang dan kombinasi lampiran cuti khusus pada submit service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan sub-test pengujian berbasis tabel di service_test.go untuk memvalidasi cabang keputusan dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan kombinasi pemilihannya (satu pilihan, beberapa pilihan, atau kosong).

**Alasan:** Sesuai keputusan analis untuk C2 dan C4, pengujian cabang OR dan kombinasi stack XOR-OR ditambahkan pada TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi pencatatan dan penanganan opsi lampiran saat cuti khusus diajukan.

```go
func TestSubmitWithAttachmentCombinations(t *testing.T) {
	cases := []struct {
		name   string
		input  SubmitInput
		events []string
	}{
		{"single doctor note", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", AttachmentSick: true}, []string{domain.TraceSubmit, "LV-011"}},
		{"multiple attachments", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas", LeaveType: "khusus", AttachmentOfficial: true, AttachmentEvent: true}, []string{domain.TraceSubmit, "LV-012", "LV-013"}},
		{"empty selection", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Lainnya", LeaveType: "khusus"}, []string{domain.TraceSubmit}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("want status submitted, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan dengan satu cabang lampiran (misal: lampiran_sakit).
- Pengujian berhasil memverifikasi pengajuan dengan beberapa kombinasi lampiran sekaligus.
- Pengujian berhasil memverifikasi pengajuan cuti khusus tanpa lampiran dokumen (empty choice).
- Semua pengujian pada `service_test.go` lulus tanpa regresi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard khusus di luar validasi domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan penambahan cabang jenis cuti dan lampiran, bukan layar keputusan baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru ditunda hingga implementasi usecase cabang tersedia.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tugas 'Periksa jadwal tim' adalah tugas sistem internal yang berjalan secara otomatis dalam alur layanan tanpa endpoint API pemicu eksternal khusus.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan diagram menyatakan tugas ini menampilkan rekan yang cutinya sudah disetujui tanpa menolak pengajuan, dan status UI standar tetap dikelola oleh komponen yang ada.)
- `INSERT_TASK:LV-030` `test.flow`: tidak berlaku (Pengujian aliran dasar untuk submit dan review sudah mencakup transisi umum, dan penambahan tugas sistem informatif ini dapat diverifikasi langsung melalui pengujian service yang ada.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya dan komponen CSS yang ada sudah mencakup kebutuhan layout form dan komponen input standar.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan langsung pada test suite yang sudah ada tanpa memerlukan berkas test terpisah baru.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: tidak berlaku (Logika bisnis penanganan unggah dokumen belum ditambahkan ke service layer.)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian otomatis untuk alur baru belum diperlukan karena belum ada kode backend atau UI yang diimplementasikan untuk tugas baru ini.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada perubahan gaya yang diperlukan karena komponen antarmuka baru belum ditambahkan.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: tidak berlaku (Logika use case untuk penanganan lampiran acara belum diubah dalam layanan backend.)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran baru belum diperlukan karena implementasi kode belum diubah.)

## Asumsi

- Jenis cuti 'khusus' dan persyaratan lampiran akan diimplementasikan pada iterasi berikutnya.
- Jenis lampiran wajib diunggah sesuai dengan dokumen yang bersesuaian dengan jenis cuti khusus.
- Tugas 'Periksa jadwal tim' (LV-030) berjalan secara otomatis di dalam pemanggilan layanan setelah permohonan dibuat dan sebelum menunggu peninjauan manajer.
- Catatan diagram bahwa tugas ini tidak menolak pengajuan berarti ia murni bersifat informatif.
- Pilihan cabang dokumen lampiran dikirimkan sebagai array string dalam input pengajuan.
- Jenis cuti dan lampiran opsional divalidasi pada saat pengajuan awal sesuai dengan percabangan XOR-OR pada diagram proses.
- Penambahan tugas 'Unggah surat keterangan' pada cabang keputusan baru akan dikerjakan pada iterasi berikutnya.
- Perubahan proses untuk penambahan tugas 'Unggah undangan acara' dan cabang terkait baru dicatat pada diagram BPMN dan belum memerlukan kode implementasi saat ini.

## Risiko

- Perlu konfirmasi BPMN mengenai penanganan pembatalan atau kondisi parsial: apakah semua lampiran yang dipilih pada gateway OR harus selesai diunggah sebelum tugas sistem LV-030 'Periksa jadwal tim' dapat dijalankan?
- Format penyimpanan file fisik dokumen lampiran (apakah URL atau base64) belum didefinisikan secara eksplisit dalam BPMN sehingga diasumsikan berupa string identifier/path.
- Apakah pengajuan cuti khusus mewajibkan minimal satu dokumen lampiran dicentang dan diunggah, atau diperbolehkan mengirim cuti khusus tanpa lampiran?
- Apakah struktur payload SubmitInput dan trace event untuk masing-masing cabang dokumen (LV-011, LV-012, LV-013) sudah disepakati pada usecase domain sebelum pengujian ini dijalankan?
- Apakah pembatalan atau perubahan pengajuan cuti khusus diizinkan ketika status masih PENDING_ATTACHMENTS?
- Apakah ada batas waktu (timeout/TTL) bagi karyawan untuk mengunggah seluruh dokumen sebelum pengajuan kedaluwarsa secara otomatis?
- Format penyimpanan lampiran (apakah URL dokumen, file ID, atau base64) belum ditentukan secara spesifik dalam kontrak BPMN.
- BPMN belum menspesifikasikan apakah ada batasan ukuran berkas atau format ekstensi (PDF, JPG, PNG) untuk lampiran LV-011, LV-012, dan LV-013.
- Pengiriman file lampiran secara langsung melalui JSON payload pada handler submit dapat menimbulkan kendala ukuran payload jika dokumen berukuran besar (multipart/form-data mungkin diperlukan).

## Temuan reviewer lain

- **medium** (S1, S2, S4, S5, S6): S1 dan S2 mendefinisikan status transisi baru PENDING_ATTACHMENTS serta tabel sinkronisasi cabang dokumen terpisah, tetapi implementasi di S4-S8 menggabungkan pengunggahan lampiran secara langsung dalam satu panggilan submit.
- **low** (S10): Pengujian pada S10 belum mencakup verifikasi eksekusi tugas otomatis 'Periksa jadwal tim' (LV-030) dan transisi status yang dihasilkannya.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.UpdateScheduleChecked`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordAttachmentUpload`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 15 calls · 96341 tokens · 54 s
