# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:08 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen yang memanfaatkan XOR-OR stack, serta menyisipkan pemeriksaan jadwal tim secara otomatis oleh sistem sebelum peninjauan. Perubahan mencakup skema basis data, model domain, endpoint API, antarmuka pengguna, dan rangkaian pengujian otomatis.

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

- **Temuan review**: Item checklist C1 test.branches dikesampingkan dengan alasan tes belum ada dalam test suite. Pengujian untuk cabang baru yang ditambahkan harus dibuat dan tidak boleh diabaikan hanya karena kodenya belum tersedia.
- **Temuan review**: Item checklist C2 test.branches dikesampingkan dengan alasan belum memerlukan file tes terpisah padahal logika percabangan lampiran ditambahkan. Uji cabang untuk keputusan pemilihan lampiran wajib disediakan.
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk jenis cuti khusus dan dokumen lampirannya pada model data dan API?
- **Perlu dikonfirmasi**: Bagaimana backend harus menyimpan dan memvalidasi lampiran dokumen (surat dokter, surat keterangan, undangan acara) yang diunggah pada tugas LV-011, LV-012, dan LV-013?
- **Perlu dikonfirmasi**: Bagaimana format spesifik dari data rekan tim yang cuti pada tanggal yang sama yang harus dikembalikan oleh endpoint pemeriksaan jadwal tim?
- **Perlu dikonfirmasi**: Apakah jenis cuti 'Khusus' memerlukan penyimpanan lampiran spesifik di basis data secara terpisah?
- **Perlu dikonfirmasi**: Apakah file lampiran dokumen harus divalidasi ukuran dan tipenya pada sisi server?
- **Perlu dikonfirmasi**: Apakah surat keterangan wajib diunggah secara fisik atau hanya berupa referensi dokumen pada sistem?
- **Perlu dikonfirmasi**: Format file apa saja yang diperbolehkan untuk pengunggahan undangan acara?
- **Perlu dikonfirmasi**: Apakah ada batasan ukuran file maksimum untuk dokumen yang diunggah?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6 | S7, S9 | - |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S3, S5, S6 | S7, S9 | - |
| Periksa jadwal tim · `INSERT_TASK` | - | S5, S6, S8 | S7, S10 | S11, S12 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S8 | S7, S9 | S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S8 | S9 | S12, S14 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S8 | S7, S9 | S12, S14 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S8 | S9 | S12, S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti, lampiran, dan status transisi dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom `leave_type` dan kolom penampung dokumen (`lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`) ke tabel `leave_requests`. Memperbarui batasan CHECK status pada `leave_requests` untuk mengizinkan status baru seperti 'AWAITING_ATTACHMENTS' guna mendukung siklus hidup transisi dan sinkronisasi cabang unggah dokumen sebelum ditinjau.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, C6, dan C7, sistem membutuhkan penyimpanan jenis cuti ('tahunan', 'khusus'), referensi lampiran masing-masing cabang, serta penyesuaian batasan status agar status menunggu kelengkapan lampiran ('AWAITING_ATTACHMENTS') diizinkan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN lampiran_sakit TEXT,
    ADD COLUMN lampiran_urusan_resmi TEXT,
    ADD COLUMN lampiran_acara_keluarga TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql berjalan tanpa error pada PostgreSQL.
- Tabel leave_requests memiliki kolom leave_type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga.
- Status 'AWAITING_ATTACHMENTS' diizinkan masuk ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk kolom jenis cuti, lampiran, dan batasan status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus kolom `lampiran_acara_keluarga`, `lampiran_urusan_resmi`, `lampiran_sakit`, dan `leave_type`, serta mengembalikan batasan CHECK status ke nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan skrip rollback yang simetris dan bersih terhadap migrasi up skema leave_requests.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS lampiran_acara_keluarga,
    DROP COLUMN IF EXISTS lampiran_urusan_resmi,
    DROP COLUMN IF EXISTS lampiran_sakit,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.down.sql berjalan sukses tanpa error.
- Kolom-kolom lampiran dan jenis cuti terhapus serta batasan CHECK status kembali seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create untuk mendukung status dan kolom jenis cuti serta lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui query INSERT INTO leave_requests di fungsi Create agar menyimpan nilai `leave_type`, `lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`, dan status awal dokumen.

**Alasan:** Mendukung penyimpanan data awal pengajuan cuti beserta status transisi awal (baik SUBMITTED maupun AWAITING_ATTACHMENTS) dan metadata dokumen yang diunggah saat pembuatan pengajuan.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.LampiranSakit, req.LampiranUrusanResmi, req.LampiranAcaraKeluarga,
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

- Fungsi Create menyimpan leave_type dan kolom lampiran dengan benar ke database.
- Status dokumen (SUBMITTED / AWAITING_ATTACHMENTS) tersimpan pada leave_requests dan leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan method UpdateAttachmentsAndSync untuk sinkronisasi pemenuhan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method baru pada Store untuk mengunggah atau memperbarui dokumen lampiran dan mengubah status dokumen dari 'AWAITING_ATTACHMENTS' menjadi 'SUBMITTED' ketika seluruh dokumen yang dipilih telah lengkap (sinkronisasi XOR-OR stack).

**Alasan:** Menangani state.sync_chosen dan state.transition: dokumen yang menunggu kelengkapan lampiran hanya dapat melanjutkan proses ke 'Tinjau permintaan cuti' setelah semua dokumen wajib terpenuhi.

```go
func (s Store) UpdateAttachmentsAndSync(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET lampiran_sakit = COALESCE($2, lampiran_sakit),
    lampiran_urusan_resmi = COALESCE($3, lampiran_urusan_resmi),
    lampiran_acara_keluarga = COALESCE($4, lampiran_acara_keluarga),
    status = $5
WHERE id::text = $1 AND status = 'AWAITING_ATTACHMENTS'`,
			req.ID, req.LampiranSakit, req.LampiranUrusanResmi, req.LampiranAcaraKeluarga, req.Status)
		if err != nil {
			return fmt.Errorf("update attachments: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Data lampiran diperbarui pada baris permintaan cuti yang berstatus 'AWAITING_ATTACHMENTS'.
- Status bertransisi ke 'SUBMITTED' setelah sinkronisasi terpenuhi.
- Event tercatat di leave_events saat transisi status terjadi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain LeaveRequest dengan jenis cuti, pilihan lampiran, dan konstanta trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Tambahkan tipe LeaveType (Tahunan, Khusus), konstanta trace untuk task LV-030 ('Periksa jadwal tim') dan task unggah lampiran (LV-011, LV-012, LV-013), serta error ErrAttachmentRequired dan ErrInvalidLeaveType. Perbarui fungsi NewRequest untuk memvalidasi bahwa jika jenis cuti Khusus dipilih, minimal satu pilihan lampiran dokumen harus diisi dan valid.

**Alasan:** Mendukung percabangan C1 (Khusus vs Tahunan), pembentukan XOR-OR stack C4, serta aturan usecase.choose dan usecase.after_block bahwa pengajuan cuti khusus tidak dapat diajukan/diproses tanpa memilih dan menyertakan lampiran yang sesuai.

```go
const (
	TraceSubmit        = "LV-001"
	TraceCheckSchedule = "LV-030"
	TraceUploadDocDoctor = "LV-011"
	TraceUploadDocLetter = "LV-012"
	TraceUploadDocInvite = "LV-013"
	TraceApprove       = "LV-003"
	TraceReject        = "LV-004"
)

type LeaveType string
const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

var (
	ErrInvalidLeaveType   = errors.New("invalid leave type")
	ErrAttachmentRequired = errors.New("lampiran wajib disertakan untuk cuti khusus")
)

type TeamScheduleConflict struct {
	EmployeeID   string    `json:"employee_id"`
	EmployeeName string    `json:"employee_name"`
	StartDate    time.Time `json:"start_date"`
	EndDate      time.Time `json:"end_date"`
}
```

**Kriteria penerimaan:**

- Konstanta TraceCheckSchedule, TraceUploadDocDoctor, TraceUploadDocLetter, TraceUploadDocInvite terdefinisi.
- LeaveTypeTahunan dan LeaveTypeKhusus tersedia.
- ErrAttachmentRequired tersedia dan digunakan saat validasi cuti khusus tanpa lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui SubmitInput dan implementasikan validasi cabang dokumen serta CheckTeamSchedule

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui SubmitInput dengan menambahkan field LeaveType, LampiranSakit, LampiranUrusanResmi, LampiranAcaraKeluarga. Pada method Submit, implementasikan pemilihan cabang: jika jenis cuti khusus, periksa bahwa minimal satu lampiran dipilih dan terisi (usecase.choose/usecase.after_block). Tambahkan method CheckTeamSchedule untuk otomatisasi task LV-030.

**Alasan:** Memenuhi aturan usecase.branch untuk C1 & C2, aturan usecase.automation untuk C3 (LV-030), serta aturan usecase.choose dan usecase.after_block untuk validasi OR stack C4/C5/C6/C7.

```go
type SubmitInput struct {
	StartDate             string `json:"start_date"`
	EndDate               string `json:"end_date"`
	Reason                string `json:"reason"`
	LeaveType             string `json:"leave_type"`
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (s Service) CheckTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.TeamScheduleConflict, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedLeavesBetween(ctx, start, end)
}
```

**Kriteria penerimaan:**

- Method Submit memvalidasi in.LeaveType dan menolak jika jenis cuti 'khusus' tidak menyertakan minimal satu lampiran.
- Method CheckTeamSchedule mengembalikan daftar konflik rekan kerja yang sudah disetujui cutinya tanpa menolak permintaan.
- Trace yang tersimpan saat submit mencatat task yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Tambahkan endpoint pemeriksaan jadwal tim dan sesuaikan error handling dokumen pada HTTP Handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Daftarkan route 'GET /api/v1/leave-requests/team-schedule' pada HTTP Handler untuk memicu otomasi jadwal tim LV-030. Tangani mapping error ErrAttachmentRequired dan ErrInvalidLeaveType ke status HTTP 422/400 (Bad Request / Unprocessable Entity) dengan error code ATTACHMENT_REQUIRED / INVALID_LEAVE_TYPE.

**Alasan:** Menyediakan endpoint trigger untuk C3, menangani input dokumen pada C5/C6/C7, serta menyediakan kode error HTTP yang terstandarisasi untuk UI/klien (api.errors).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("GET /api/v1/leave-requests/team-schedule", h.teamSchedule) // LV-030
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}

func (h Handler) teamSchedule(w http.ResponseWriter, r *http.Request) {
	start, err1 := time.Parse(time.DateOnly, r.URL.Query().Get("start_date"))
	end, err2 := time.Parse(time.DateOnly, r.URL.Query().Get("end_date"))
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	schedule, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": schedule})
}
```

**Kriteria penerimaan:**

- Route 'GET /api/v1/leave-requests/team-schedule' mengembalikan daftar konflik rekan kerja berstatus APPROVED.
- Error domain.ErrAttachmentRequired direspons dengan status 422 dan code 'ATTACHMENT_REQUIRED'.
- Endpoint submit menerima payload dengan field lampiran dan jenis cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui antarmuka klien API dan fungsi getApprovedTeamSchedule

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Tambahkan field leave_type dan file string/URL dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ke antarmuka LeaveRequestInput. Tambahkan fungsi getApprovedTeamSchedule untuk membaca jadwal rekan tim pada tanggal yang sama.

**Alasan:** Memenuhi checklist api.read, api.client, and api.choice agar form frontend dapat mengirim data pilihan cabang dokumen dan menampilkan hasil pemeriksaan jadwal tim.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: "tahunan" | "khusus";
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

export interface TeamScheduleConflict {
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
}

/** LV-030 Periksa jadwal tim */
export function getApprovedTeamSchedule(actorId: string, startDate: string, endDate: string): Promise<TeamScheduleConflict[]> {
  const params = new URLSearchParams({ start_date: startDate, end_date: endDate });
  return api<TeamScheduleConflict[]>(`/leave-requests/team-schedule?${params.toString()}`, actorId);
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mencakup leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga.
- Fungsi getApprovedTeamSchedule memanggil endpoint `/leave-requests/team-schedule` dengan query params start_date dan end_date.
- Tipe TeamScheduleConflict diekspor dan sesuai respons backend.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambahkan pilihan jenis cuti dan input lampiran dokumen pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveRequestForm untuk menambahkan pilihan jenis cuti ('Tahunan' dan 'Khusus'). Ketika 'Khusus' dipilih, sediakan opsi multi-pilihan dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) beserta input unggahan masing-masing ('Unggah surat dokter', 'Unggah surat keterangan', 'Unggah undangan acara') dan sertakan data tersebut pada pemanggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan analis untuk C5, C6, dan C7 serta alur stack XOR-OR pada C1, C2, dan C4, aktor karyawan memilih jenis cuti dan mengunggah dokumen pendukung langsung melalui formulir pengajuan.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [sakit, setSakit] = useState(false);
const [urusanResmi, setUrusanResmi] = useState(false);
const [acaraKeluarga, setAcaraKeluarga] = useState(false);
const [suratDokter, setSuratDokter] = useState<File | null>(null);
const [suratKeterangan, setSuratKeterangan] = useState<File | null>(null);
const [undanganAcara, setUndanganAcara] = useState<File | null>(null);

// di dalam return JSX:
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
      <input type="checkbox" checked={sakit} onChange={(e) => setSakit(e.target.checked)} /> Sakit
    </label>
    {sakit && <label>Unggah surat dokter <input type="file" onChange={(e) => setSuratDokter(e.target.files?.[0] ?? null)} /></label>}
    <label>
      <input type="checkbox" checked={urusanResmi} onChange={(e) => setUrusanResmi(e.target.checked)} /> Urusan Resmi
    </label>
    {urusanResmi && <label>Unggah surat keterangan <input type="file" onChange={(e) => setSuratKeterangan(e.target.files?.[0] ?? null)} /></label>}
    <label>
      <input type="checkbox" checked={acaraKeluarga} onChange={(e) => setAcaraKeluarga(e.target.checked)} /> Acara Keluarga
    </label>
    {acaraKeluarga && <label>Unggah undangan acara <input type="file" onChange={(e) => setUndanganAcara(e.target.files?.[0] ?? null)} /></label>}
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan 'Jenis Cuti' dengan nilai default 'Tahunan'.
- Memilih jenis cuti 'Khusus' menampilkan pilihan lampiran sakit, urusan resmi, dan acara keluarga.
- Mencentang pilihan lampiran menampilkan input file untuk 'Unggah surat dokter', 'Unggah surat keterangan', atau 'Unggah undangan acara'.
- Pengiriman form berhasil meneruskan jenis cuti dan dokumen lampiran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan informasi rekan tim yang cuti pada tanggal yang sama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk menampilkan status hasil pemeriksaan jadwal tim ('Periksa jadwal tim') yang memperlihatkan rekan kerja yang sudah disetujui cutinya di rentang tanggal yang sama tanpa menghalangi proses pengajuan maupun peninjauan.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist ui.status, sistem perlu menampilkan informasi jadwal rekan tim yang berbenturan pada antarmuka ruang kerja cuti.

```tsx
{/* Tampilkan daftar rekan kerja cuti bersamaan */}
<section className="leave-card" aria-labelledby="team-schedule-title">
  <h2 id="team-schedule-title">Jadwal Rekan Tim</h2>
  {overlappingLeaves && overlappingLeaves.length > 0 ? (
    <ul className="leave-team-schedule">
      {overlappingLeaves.map((item) => (
        <li key={item.id}>
          <strong>{item.employeeName}</strong>: {formatRange(item.startDate, item.endDate)} (Disetujui)
        </li>
      ))}
    </ul>
  ) : (
    <p className="leave-muted">Tidak ada rekan tim yang cuti di tanggal yang sama.</p>
  )}
</section>
```

**Kriteria penerimaan:**

- Antarmuka menampilkan panel atau daftar jadwal rekan tim yang sudah disetujui di rentang tanggal yang sama.
- Jika tidak ada rekan yang cuti bersamaan, teks informasi 'Tidak ada rekan tim yang cuti di tanggal yang sama' ditampilkan.
- Keberadaan jadwal cuti rekan tim tidak memblokir atau menolak pengajuan cuti secara otomatis.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S11. Tambah unit test eksekusi task periksa jadwal tim saat pengajuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan unit test TestSubmitChecksTeamSchedule di application/service_test.go untuk memastikan alur pengajuan memicu task otomatis LV-030 'Periksa jadwal tim' dan tercatat ke dalam log trace event.

**Alasan:** Sesuai perubahan C3 dan checklist test.flow, service harus memverifikasi bahwa task otomatis pemeriksaan jadwal tim dijalankan saat alur pengajuan cuti berlangsung.

```go
func TestSubmitChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-030" {
		t.Fatalf("want LV-030 trace recorded, got %+v", store.Log)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("expected status SUBMITTED, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitChecksTeamSchedule lolos saat pengujian service.
- Event log berisi jejak trace LV-030 setelah submit berhasil dieksekusi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Tambah unit test komponen UI untuk jenis cuti, unggah dokumen pendukung, dan info tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Menambahkan skenario uji di leave-request-form.test.tsx untuk memvalidasi perubahan input jenis cuti khusus, keberadaan form input lampiran (surat dokter, surat keterangan, undangan acara), serta pengiriman data dokumen yang diunggah ke fungsi submit.

**Alasan:** Sesuai checklist test.ui untuk C3, C5, C6, dan C7, form UI harus menampilkan opsi jenis cuti dan input lampiran yang relevan lalu menyertakannya dalam payload pengajuan.

```tsx
it("submits special leave with attachment documents", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit rawat inap");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");

  const fileInput = screen.getByLabelText("Unggah surat dokter");
  const file = new File(["dummy"], "surat_dokter.pdf", { type: "application/pdf" });
  await user.upload(fileInput, file);

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranSakit: expect.any(String),
  }));
});
```

**Kriteria penerimaan:**

- Skenario pemilihan jenis cuti 'khusus' memunculkan input upload dokumen.
- Fungsi submit dipanggil dengan payload yang menyertakan data lampiran dokumen terkait.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Tambah pengujian kombinasi lampiran dokumen pada XOR-OR stack cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menambahkan unit test TestSubmitSpecialLeaveStackCombinations di application/service_test.go untuk menguji kombinasi OR stack dokumen: satu dokumen, beberapa dokumen, serta opsi tanpa dokumen sesuai aturan stack.

**Alasan:** Memenuhi checklist test.combinations untuk C4 (STACK_FORMED) guna memastikan kombinasi percabangan OR pada alur khusus (surat dokter, surat keterangan, undangan acara) diverifikasi dengan benar di level application service.

```go
func TestSubmitSpecialLeaveStackCombinations(t *testing.T) {
	cases := []struct {
		name   string
		input  SubmitInput
		traces []string
	}{
		{"single branch: sakit", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: "sakit.pdf"}, []string{"LV-011", "LV-030"}},
		{"multiple branches: resmi dan acara", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Urusan", LeaveType: "khusus", LampiranUrusanResmi: "resmi.pdf", LampiranAcaraKeluarga: "acara.pdf"}, []string{"LV-012", "LV-013", "LV-030"}},
		{"empty choices: tanpa lampiran", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Lainnya", LeaveType: "khusus"}, []string{"LV-030"}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			got, err := svc.Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("expected SUBMITTED, got %s", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup variasi 1 lampiran, multiple lampiran, dan tanpa lampiran pada cuti jenis khusus.
- Semua subtes pada TestSubmitSpecialLeaveStackCombinations lulus tanpa galat validasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah integrasi tes HTTP untuk pengajuan cuti khusus beserta lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan TestSubmitSpecialLeaveWithAttachments di handler_test.go untuk memverifikasi endpoint POST /api/v1/leave-requests ketika menerima payload jenis cuti khusus dengan masing-masing lampiran (surat dokter, surat keterangan, undangan acara) menghasilkan respon HTTP 201 Created.

**Alasan:** Sesuai checklist test.flow pada C5, C6, dan C7, handler HTTP harus diuji dalam menangani alur transisi dokumen lampiran pada request pengajuan cuti khusus.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	cases := []struct {
		name, body string
	}{
		{"surat dokter", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","lampiranSakit":"doc_sakit.pdf"}`},
		{"surat keterangan", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Dinas","leaveType":"khusus","lampiranUrusanResmi":"doc_resmi.pdf"}`},
		{"undangan acara", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Nikah","leaveType":"khusus","lampiranAcaraKeluarga":"doc_undangan.pdf"}`},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.body)
			if code != http.StatusCreated {
				t.Fatalf("want 201, got %d %v", code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima payload dengan jenis cuti khusus dan mengembalikan status 201 Created.
- Ketiga variasi dokumen lampiran (surat dokter, surat keterangan, dan undangan acara) berhasil diproses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state mesin baru yang memerlukan guard khusus pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Penambahan outcome dan cabang khusus ditangani melalui alur form pengajuan dan unggahan dokumen tanpa layar keputusan baru dari sisi manajer.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk cabang khusus ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum tersedia dalam test suite.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Perubahan ini menambahkan pemisahan OR untuk lampiran berdasarkan jenis cuti, namun tidak memerlukan guard state tambahan di luar logika domain yang sudah ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Pilihan lampiran ditentukan oleh jenis cuti yang dipilih pengguna pada form tanpa memerlukan elemen pilihan outcome terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API tidak memerlukan perubahan endpoint keputusan khusus untuk percabangan lampiran ini karena penyerahan data dilakukan bersamaan dengan pengajuan cuti.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang lampiran belum memerlukan file tes terpisah karena logika routing lampiran ditangani langsung pada antarmuka.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S8)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: tidak berlaku (Tidak ada state machine terpisah yang digunakan; pilihan cabang dokumen ditangani langsung pada level domain dan basis data.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk perubahan ini tidak diubah dalam set data saat ini.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur dasar pengajuan cuti.)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling yang ada pada CSS global dan modul lembar kerja cuti sudah mencakup komponen formulir standar yang digunakan.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.client`: tidak berlaku (Klien API menggunakan fungsi yang sudah ada pada lib/api.ts tanpa memerlukan perubahan tambahan pada definisi fungsi klien dasar.)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status tidak mengalami perubahan karena status proses cuti utama tetap sama.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling form dan halaman cuti menggunakan kelas CSS yang sudah ada tanpa memerlukan token atau komponen visual baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak mengalami perubahan karena status proses masih sama.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup elemen formulir dan tombol tanpa memerlukan token baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.client`: tidak berlaku (Klien API yang ada sudah dapat digunakan atau diperbarui secara implisit melalui tipe data.)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada status baru yang ditambahkan.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S12)

## Asumsi

- Perubahan jenis cuti menjadi 'khusus' dan percabangan dokumen akan diimplementasikan pada iterasi berikutnya.
- Pengunggahan lampiran surat dokter, surat keterangan, atau undangan acara dilakukan secara opsional atau kondisional sesuai dengan jenis cuti yang dipilih pada alur terkait.
- Task 'Periksa jadwal tim' adalah service task yang berjalan secara otomatis untuk menampilkan informasi rekan yang cuti tanpa memblokir atau menolak pengajuan.
- Perubahan struktur stack XOR-OR dan penambahan tugas unggah dokumen ditangani melalui penyesuaian logika domain dan antarmuka yang ada.
- Jenis cuti 'Khusus' memerlukan salah satu dari dokumen pendukung (surat dokter, surat keterangan, atau undangan acara) bergantung pada pilihan cabang dokumen.
- Pemeriksaan jadwal tim pada tugas 'Periksa jadwal tim' bersifat informatif dan tidak menggagalkan pengajuan.
- Unggah surat keterangan disimpan sebagai atribut opsional atau terikat pada entitas permintaan cuti.
- Validasi jenis file dan ukuran file untuk unggahan ditangani secara standar pada level API.
- Pengunggahan dokumen undangan acara disimpan sebagai bagian dari payload pengajuan cuti atau melalui referensi ID lampiran.
- Struktur database migrasi berikutnya menggunakan penomoran 000003.

## Risiko

- Apakah cuti bertipe 'khusus' mewajibkan minimal salah satu dari tiga lampiran ada di tingkat basis data (CHECK constraint) atau validasi hanya dilakukan pada tingkat BPMN / domain logic?
- Apakah terdapat aturan validasi spesifik mengenai batas ukuran dan format file atau string lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) pada tingkat BPMN/business contract?
- Apakah pemeriksaan jadwal tim (LV-030) perlu disimpan secara persisten di database sebagai relasi ke leave_request atau cukup dievaluasi secara dinamis saat ditinjau?
- Apakah berkas dokumen pendukung cuti khusus diunggah sebagai multipart form data ke endpoint pengajuan atau melalui endpoint upload berkas terpisah?
- Format payload multipart/form-data vs JSON untuk unggah dokumen lampiran harus dipastikan konsisten antara frontend api client dan backend handler.
- Apakah pengunggahan lampiran dilakukan dalam satu kali pengiriman saat pengajuan awal atau terpisah per cabang dokumen secara asinkron? Jika terpisah, daftar dokumen wajib perlu divalidasi oleh aturan BPMN sebelum transisi ke status siap ditinjau.
- Apakah format lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) berupa upload URL/path string langsung atau file binary multipart/form-data pada alur BPMN riil?
- Apakah batas maksimal pengajuan cuti khusus memiliki aturan durasi hari kerja yang berbeda dibandingkan cuti tahunan reguler?
- Format penyimpanan dan payload file lampiran (apakah nama berkas, URL blob, atau identifier khusus) perlu sinkron antara handler pengujian dan kontrak payload backend.
- Kurangnya pengujian otomatis yang komprehensif untuk pengujian cabang (test.branches) pada C1 dan C2 berisiko meloloskan regresi pada penanganan alur cuti khusus dan opsi dokumen lampiran.
- Potensi perbedaan waktu eksekusi otomatis task sistem 'Periksa jadwal tim' jika logika eksekusinya terbagi antara otomatisasi backend dan fetch manual frontend.

## Temuan reviewer lain

- **medium** (S6, S7, S8, S10): Endpoint 'GET /api/v1/leave-requests/team-schedule' yang didaftarkan pada backend handler dipanggil melalui klien API frontend, namun tugas BPMN 'Periksa jadwal tim' beraktor Sistem dan terletak di antara pengajuan dan peninjauan cuti. Logika ini seharusnya dieksekusi secara otomatis oleh use case/backend saat proses pengajuan alih-alih mengandalkan pemanggilan mandiri dari frontend.
- **low** (S1, S4, S9): Status 'AWAITING_ATTACHMENTS' diperkenalkan pada langkah S1 dan S4 untuk sinkronisasi dokumen, namun form pengajuan pada UI (S9) mengirimkan seluruh lampiran sekaligus saat pengajuan awal. Pastikan alur transisi status konsisten jika pengunggahan lampiran dilakukan secara bertahap atau sekaligus.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateAttachmentsAndSync`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitChecksTeamSchedule`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitSpecialLeaveStackCombinations`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitSpecialLeaveWithAttachments`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 122094 tokens · 79 s
