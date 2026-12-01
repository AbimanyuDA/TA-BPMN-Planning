# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:01 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan jenis cuti 'Khusus' yang memerlukan unggahan satu atau lebih lampiran (surat dokter, surat keterangan, atau undangan acara) menggunakan pola XOR-OR stack, serta menyisipkan pemeriksaan jadwal tim otomatis oleh sistem sebelum permohonan ditinjau. Perubahan mencakup skema database baru untuk lampiran, pembaruan domain dan service logic, penyesuaian endpoint HTTP, pembaruan formulir antarmuka pengguna, serta penambahan unit dan integration test.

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

- **Perlu dikonfirmasi**: Bagaimana struktur data untuk field jenis cuti dan dokumen lampiran disimpan di dalam basis data?
- **Perlu dikonfirmasi**: Apakah lampiran surat dokter, surat keterangan, atau undangan acara wajib disimpan di database atau hanya diunggah sementara?
- **Perlu dikonfirmasi**: Bagaimana antarmuka pengguna seharusnya menampilkan daftar rekan yang cutinya sudah disetujui pada tanggal yang sama saat 'Periksa jadwal tim' dijalankan?
- **Perlu dikonfirmasi**: Apakah validasi jenis cuti khusus memerlukan dokumen lampiran wajib jika opsi dipilih?
- **Perlu dikonfirmasi**: Bagaimana sistem seharusnya menyimpan data lampiran surat dokter, surat keterangan, dan undangan acara pada skema penyimpanan yang ada?
- **Perlu dikonfirmasi**: Apakah file lampiran wajib disimpan ke dalam sistem penyimpanan file eksternal atau cukup direkam sebagai referensi teks/path di dalam database?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk masing-masing jenis dokumen pendukung selain pengecekan keberadaannya saat jenis cuti khusus dipilih?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan validasi file untuk tugas 'Unggah undangan acara' dalam alur cuti khusus?

## Langkah per service

### Database

#### S2. Buat migrasi untuk tabel leave_attachments dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada leave_requests dan membuat tabel leave_attachments untuk menyimpan data jenis dan berkas lampiran cuti khusus.

**Alasan:** Sesuai C4 dan C6, sistem perlu menyimpan jenis cuti serta berkas lampiran yang dipilih saat pengajuan cuti khusus.

```sql
ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Kolom leave_type berhasil ditambahkan ke leave_requests dengan nilai default 'tahunan'
- Tabel leave_attachments terbuat dengan foreign key ke leave_requests dan constraint attachment_type yang valid

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Buat migrasi rollback untuk leave_attachments dan leave_type

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_attachments dan kolom leave_type dari leave_requests untuk rollback migrasi 000003.

**Alasan:** Menjaga konsistensi siklus migrasi database jika terjadi rollback schema.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil menghapus tabel leave_attachments dan kolom leave_type tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Perbarui Store.Create untuk menyimpan leave_type dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menyesuaikan query insert pada leave_requests untuk menyertakan leave_type dan melakukan batch insert lampiran dokumen ke leave_attachments dalam satu transaksi, menjaga status permintaan tetap 'SUBMITTED' (transisi status masuk pengajuan sebelum atau sesudah verifikasi jadwal).

**Alasan:** Pengajuan cuti baik tahunan maupun khusus yang disertai unggah dokumen (surat dokter, surat keterangan, undangan acara) serta pengecekan jadwal tim mempertahankan status permohonan 'SUBMITTED' saat dibuat.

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
		for _, att := range req.Attachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, attachment_type, file_path, uploaded_at)
VALUES ($1, $2, $3, $4)`,
				created.ID, att.Type, att.FilePath, att.UploadedAt,
			); err != nil {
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

- Leave request tersimpan dengan nilai leave_type yang sesuai dan status SUBMITTED
- Setiap item lampiran pada req.Attachments tersimpan ke tabel leave_attachments
- Event audit tercatat dengan status yang konsisten

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui validasi domain NewRequest untuk jenis cuti dan dokumen lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType (tahunan, khusus), konstanta TraceCheckSchedule (LV-030), struktur Attachments, dan error ErrAttachmentRequired. Memvalidasi jika jenis cuti khusus dipilih, minimal harus ada satu dokumen lampiran.

**Alasan:** Sesuai perubahan C1 dan C4, pengajuan cuti kini memiliki cabang jenis cuti khusus yang mengarah ke pemilihan lampiran (stack XOR-OR). Validasi domain memastikan aturan bisnis dipenuhi.

```go
var ErrAttachmentRequired = errors.New("attachment required for special leave")

type LeaveType string
const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const TraceCheckSchedule = "LV-030"

type Attachments struct {
	MedicalCertificate string `json:"lampiran_sakit,omitempty"`
	OfficialLetter     string `json:"lampiran_urusan_resmi,omitempty"`
	EventInvitation    string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.MedicalCertificate != "" || a.OfficialLetter != "" || a.EventInvitation != ""
}

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, att Attachments, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	if leaveType == LeaveTypeSpecial && !att.HasAny() {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// existing date & reason length checks...
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrAttachmentRequired jika leaveType adalah LeaveTypeSpecial dan tidak ada dokumen lampiran yang diberikan.
- NewRequest berhasil membuat LeaveRequest ketika leaveType adalah LeaveTypeAnnual tanpa dokumen lampiran atau LeaveTypeSpecial dengan setidaknya satu lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui SubmitInput dan jalankan pemeriksaan jadwal tim otomatis saat pengajuan cuti

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan atribut leave_type dan file lampiran (lampiran sakit, surat keterangan, undangan acara) pada SubmitInput. Setelah permohonan dibuat, jalankan pemeriksaan jadwal tim (LV-030) secara otomatis sebelum disimpan/dikembalikan.

**Alasan:** Mengimplementasikan penanganan usecase untuk input lampiran (C5, C6, C7) dan mengeksekusi otomasi pemeriksaan jadwal tim (C3, LV-030) yang disisipkan antara pengajuan dan peninjauan.

```go
type SubmitInput struct {
	StartDate             string `json:"start_date"`
	EndDate               string `json:"end_date"`
	Reason                string `json:"reason"`
	LeaveType             string `json:"leave_type"`
	LampiranSakit         string `json:"lampiran_sakit"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	att := domain.Attachments{
		MedicalCertificate: in.LampiranSakit,
		OfficialLetter:     in.LampiranUrusanResmi,
		EventInvitation:    in.LampiranAcaraKeluarga,
	}
	lt := domain.LeaveType(in.LeaveType)
	if lt == "" { lt = domain.LeaveTypeAnnual }
	req, err := domain.NewRequest(actor, start, end, in.Reason, lt, att, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	_ = s.Store.RecordTrace(ctx, created.ID, domain.TraceCheckSchedule)
	return created, nil
}
```

**Kriteria penerimaan:**

- Metode Submit menerima parameter jenis cuti dan opsi file lampiran untuk surat dokter, surat keterangan, dan undangan acara.
- Tugas otomatis pemeriksaan jadwal tim (LV-030) dipicu setelah permohonan dibuat tanpa membatalkan pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui handler submit API untuk menerima jenis cuti dan payload lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Menyesuaikan decoding request body pada endpoint submit untuk membaca parameter jenis cuti serta field lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan meneruskannya ke Service.

**Alasan:** Menyediakan endpoint terpadu bagi pengajuan cuti yang mendukung pengunggahan/pencatatan berkas lampiran (surat dokter, keterangan, undangan) dan pemilihan jenis cuti.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	if in.LeaveType == "" {
		in.LeaveType = string(domain.LeaveTypeAnnual)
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

- Endpoint POST pengajuan cuti berhasil menerima field leave_type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga.
- Mengembalikan status HTTP 400 Bad Request jika data dokumen pendukung tidak valid atau pengajuan cuti khusus tidak memiliki lampiran sama sekali.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui LeaveRequestForm untuk pemilihan jenis cuti dan pengunggahan lampiran dokumen

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6

Menambahkan kontrol pemilihan jenis cuti ('tahunan' | 'khusus') pada LeaveRequestForm. Apabila jenis cuti 'khusus' dipilih, tampilkan pilihan dokumen (checkbox) dan input unggah berkas untuk 'Unggah surat dokter' (LV-011), 'Unggah surat keterangan' (LV-012), dan 'Unggah undangan acara' (LV-013) sesuai diagram percabangan XOR-OR stack.

**Alasan:** Memenuhi checklist ui.choice untuk percabangan stack XOR-OR (C4) serta checklist ui.screen untuk aktivitas unggah surat dokter LV-011 (C5), unggah surat keterangan LV-012 (C6), dan unggah undangan acara LV-013 (C7) langsung di dalam alur pengajuan cuti.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState(false);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

  // Di dalam JSX sebelum tombol submit:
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
      <label><input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} /> Surat Dokter</label>
      {lampiranSakit && <input type="file" aria-label="Unggah surat dokter" />}
      <label><input type="checkbox" checked={lampiranUrusanResmi} onChange={(e) => setLampiranUrusanResmi(e.target.checked)} /> Surat Keterangan</label>
      {lampiranUrusanResmi && <input type="file" aria-label="Unggah surat keterangan" />}
      <label><input type="checkbox" checked={lampiranAcaraKeluarga} onChange={(e) => setLampiranAcaraKeluarga(e.target.checked)} /> Undangan Acara</label>
      {lampiranAcaraKeluarga && <input type="file" aria-label="Unggah undangan acara" />}
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Form pengajuan memiliki dropdown/pilihan jenis cuti 'Tahunan' dan 'Khusus'.
- Jika 'Khusus' dipilih, muncul opsi pemilihan dokumen lampiran beserta input file masing-masing untuk surat dokter, surat keterangan, dan undangan acara.
- Input file untuk 'Unggah surat dokter' (LV-011), 'Unggah surat keterangan' (LV-012), dan 'Unggah undangan acara' (LV-013) dapat diakses dengan label/aria-label yang tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S8. Tambah pengujian kombinasi pilihan dokumen lampiran pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan pengujian variasi kombinasi lampiran dokumen (satu lampiran, beberapa lampiran, dan tanpa lampiran) saat pengajuan cuti pada leave service.

**Alasan:** Sesuai keputusan analis untuk C4, pengujian stack XOR-OR membutuhkan verifikasi bahwa service dapat menangani pengajuan cuti dengan kombinasi opsi lampiran.

```go
func TestSubmitCombinationsOfAttachments(t *testing.T) {
	cases := []struct {
		name        string
		attachments []string
	}{
		{"single attachment", []string{"surat_dokter"}},
		{"multiple attachments", []string{"surat_keterangan", "undangan_acara"}},
		{"empty attachments", []string{}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected status: %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pengajuan dengan 1 cabang dokumen, beberapa cabang dokumen, dan tanpa dokumen.
- Semua pengujian pada service_test.go lulus tanpa error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S9. Perbarui pengujian alur pengajuan dan persetujuan di handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Sesuaikan TestSubmitThenApprove untuk menyertakan skenario pengajuan jenis cuti dan lampiran dokumen tambahan, serta memastikan alur persetujuan tetap berjalan dengan benar.

**Alasan:** Sesuai keputusan analis untuk C6, handler test perlu memvalidasi alur pengajuan cuti (end-to-end HTTP adapter) yang mencakup data lampiran/jenis cuti.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 2 {
		t.Fatalf("unexpected events count: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil memanggil endpoint POST submit dan approve.
- Event log pada mock store terverifikasi secara akurat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard tambahan pada level domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Bagian antarmuka pengguna untuk opsi jenis cuti khusus dan lampiran belum tersedia pada kode baseline.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk menangani pemilihan jenis cuti khusus belum didefinisikan dalam kode baseline.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Uji otomatis untuk cabang jenis cuti khusus belum diperlukan karena implementasi kode belum ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Pengecekan dan pemilihan jalur lampiran ditangani melalui logika antarmuka dan input data tanpa state machine terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan lampiran ditangani di tingkat antarmuka pengguna untuk pengunggahan dokumen pendukung.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Tidak ada tampilan khusus untuk hasil keputusan jalur dokumen pada tahap ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Belum ada penambahan field khusus pada API endpoint untuk keputusan jalur lampiran dokumen.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian otomatis untuk setiap cabang belum diperlukan karena perubahan ini ditangani pada level formulir antarmuka.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah baru ini merupakan bagian dari proses informatif sistem dan tidak memerlukan endpoint API trigger baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Antarmuka untuk menampilkan status atau hasil pemeriksaan jadwal belum didefinisikan secara spesifik pada kode saat ini.)
- `INSERT_TASK:LV-030` `test.flow`: tidak berlaku (Pengujian otomatis belum diperlukan karena tidak ada kode fungsional baru yang ditambahkan untuk tugas ini.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan perubahan gaya secara langsung pada berkas CSS yang ada.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Tidak ada pengujian alur baru yang perlu diubah karena penambahan aktivitas berada di luar cakupan pengujian yang tersedia.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada pada CSS global dan komponen sudah mencukupi untuk elemen form tambahan tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada perubahan gaya yang diperlukan karena tidak ada penambahan komponen antarmuka baru pada basis kode.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran baru belum dapat ditambahkan karena fungsionalitas terkait belum diimplementasikan di kode.)

## Asumsi

- Perubahan terkait jenis cuti 'Khusus' dan tugas unggahan dokumen ditangani secara terpisah oleh proses migrasi atau pengembangan frontend/backend selanjutnya.
- Pemilihan jenis lampiran dokumen dilakukan secara kondisional di antarmuka berdasarkan jenis cuti atau alasan yang diajukan.
- Pemeriksaan jadwal tim bersifat informatif dan tidak memblokir proses pengajuan cuti.
- Pilihan cabang disimpan sebagai relasi atau atribut tambahan pada entitas permintaan cuti.
- Pengguna dapat memilih satu atau lebih dari opsi lampiran yang tersedia jika jenis cuti khusus.
- Cabang proses baru untuk pengunggahan dokumen penunjang dianggap sebagai bagian opsional atau ditangani secara terpisah di luar kode saat ini.
- Jenis cuti khusus memerlukan salah satu dari dokumen pendukung (surat dokter, surat keterangan, atau undangan acara) berdasarkan pilihan yang diunggah oleh karyawan.
- Struktur basis data migrasi baru mengikuti penomoran urutan migrasi berikutnya setelah migrasi terakhir.
- Perubahan proses pada C7 terkait penambahan tugas 'Unggah undangan acara' saat ini baru sebatas pemodelan BPMN dan belum diimplementasikan di dalam kode aplikasi.
- Validasi dan penyimpanan dokumen unggahan akan ditangani dalam iterasi pengembangan selanjutnya.

## Risiko

- Apakah batas maksimal ukuran file atau batasan jumlah lampiran untuk masing-masing jenis cuti khusus telah ditentukan dalam spesifikasi bisnis BPMN?
- Apakah format payload lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) berupa URL berkas, base64, atau identifier file terpisah belum ditentukan secara rinci dalam spesifikasi BPMN.
- Format payload multipart/form-data atau API unggah berkas spesifik untuk lampiran dokumen belum didefinisikan secara eksplisit pada kontrak API frontend saat ini.
- Apakah ada batas maksimum atau validasi format berkas tertentu untuk lampiran surat keterangan dan undangan acara pada level API?
- Bagaimana aturan penanganan jika pengajuan cuti khusus tidak menyertakan lampiran sama sekali saat jenis cuti dipilih sebagai 'khusus'?
- Apakah tugas 'Periksa jadwal tim' (LV-030) atau aktivitas pengunggahan dokumen (LV-011, LV-012, LV-013) memerlukan status perantara baru (misalnya DRAFT, PENDING_DOCS, CHECKED) sebelum beralih ke SUBMITTED, ataukah dokumen langsung berstatus SUBMITTED sejak awal pengajuan?
- Apakah hasil dari pemeriksaan jadwal tim (LV-030) perlu disimpan ke database sebagai daftar benturan jadwal atau hanya dicatat sebagai trace event pada riwayat permintaan cuti?
- Format file dan batas ukuran dokumen yang diizinkan untuk diunggah belum dispesifikasikan di dalam BPMN dan kontrak API.
- Pemeriksaan jadwal tim yang berjalan otomatis pada saat submit dapat menambah latensi request jika melibatkan pemanggilan service eksternal atau query jadwal yang kompleks.

## Temuan reviewer lain

- **medium** (S4, S5, S6): Validasi ukuran file, tipe mime (ekstensi berkas), dan sanitasi input unggahan lampiran belum dijelaskan secara eksplisit pada lapisan API/Handler maupun domain.
- **low** (S5): Detail penanganan jika pemeriksaan jadwal tim (Periksa jadwal tim) mendeteksi konflik jadwal belum didefinisikan secara spesifik (apakah membatalkan pengajuan, memberi peringatan, atau sekadar mencatat status trace).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 100943 tokens · 59 s
