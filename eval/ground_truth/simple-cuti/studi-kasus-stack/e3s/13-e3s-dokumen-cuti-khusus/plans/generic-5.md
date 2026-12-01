# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:05 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen (surat dokter, surat keterangan, atau undangan acara) dan tugas sistem otomatis 'Periksa jadwal tim' sebelum peninjauan. Rencana mencakup migrasi database baru, pembaruan domain model, use case service, endpoint HTTP, antarmuka formulir frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana nilai jenis cuti direpresentasikan dalam input API dan domain model?
- **Perlu dikonfirmasi**: Apakah jenis cuti selain 'khusus' dan 'tahunan' perlu divalidasi secara ketat di domain?
- **Perlu dikonfirmasi**: Apakah ada batasan format atau ukuran file untuk surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana UI seharusnya menampilkan informasi rekan yang cutinya sudah disetujui pada tanggal yang sama selama proses pengajuan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat dokter dan apakah divalidasi ukurannya di tingkat backend?
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan pilihan spesifik selain surat dokter, surat keterangan, dan undangan acara di dalam payload API?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat keterangan pada backend?
- **Perlu dikonfirmasi**: Apakah file lampiran undangan acara harus disimpan ke cloud storage atau sebagai teks path di database?

## Langkah per service

### Database

#### S1. Buat migrasi skema untuk jenis cuti khusus dan tabel lampiran dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type pada tabel leave_requests dengan nilai default 'TAHUNAN' dan opsi CHECK 'KHUSUS'. Membuat tabel leave_attachments untuk menyimpan referensi berkas dokumen (surat dokter, surat keterangan, undangan acara) yang diunggah saat pengajuan cuti khusus.

**Alasan:** Sesuai aturan bahwa file migrasi lama yang sudah dijalankan tidak boleh diubah (000001_leave_requests.up.sql), perubahan skema dilakukan melalui file migrasi baru 000003_leave_attachments.up.sql untuk mendukung penambahan opsi cuti khusus dan jenis berkas lampiran.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN'
    CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Kolom leave_type ada di tabel leave_requests dan membatasi nilai hanya 'TAHUNAN' atau 'KHUSUS'
- Tabel leave_attachments berhasil dibuat dengan referensi foreign key ke leave_requests dan check constraint doc_type sesuai kebutuhan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk tabel lampiran dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback untuk menghapus tabel leave_attachments dan kolom leave_type pada tabel leave_requests jika migrasi 000003 dibatalkan.

**Alasan:** Menjaga konsistensi pola migrasi database yang mendukung up dan down migration.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa error dan mengembalikan skema ke versi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Store.Create untuk menyimpan leave_type dan lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 90%

Menyesuaikan query INSERT pada fungsi Create untuk menyertakan kolom leave_type serta menyimpan data lampiran pada tabel leave_attachments dalam transaksi yang sama. Status dokumen tetap diawali sebagai 'SUBMITTED' saat dibuat, merepresentasikan pengajuan yang telah lengkap dengan lampirannya dan siap diperiksa jadwal timnya maupun ditinjau manajer.

**Alasan:** Mengimplementasikan penyimpanan data jenis cuti dan lampiran dokumen secara atomik sesuai perubahan alur pengajuan cuti khusus.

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
		for _, att := range req.Attachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, created_at)
VALUES ($1, $2, $3, $4)`,
				created.ID, att.DocType, att.FilePath, req.CreatedAt,
			); err != nil {
				return fmt.Errorf("insert attachment: %w", err)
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

- Fungsi Create menyimpan kolom leave_type dengan benar ke tabel leave_requests
- Setiap lampiran dalam req.Attachments berhasil disimpan ke tabel leave_attachments
- Dokumen berstatus 'SUBMITTED' dan tercatat pada leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest dan validasi NewRequest untuk jenis cuti khusus dan lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan tipe dan konstanta untuk jenis cuti (LeaveTypeAnnual, LeaveTypeSpecial) serta konstanta trace untuk tugas-tugas baru (LV-011, LV-012, LV-013, LV-030). Definisikan tipe Attachments dan perbarui fungsi NewRequest agar memvalidasi bahwa pengajuan cuti berjenis khusus harus menyertakan sekurang-kurangnya satu dokumen/lampiran yang relevan.

**Alasan:** Sesuai keputusan analis C1 dan C2 pada domain/leave_request.go, percabangan jenis cuti dan pengecekan keberadaan dokumen pendukung di gateway GW-LV-DOK-SPLIT harus divalidasi pada domain entity.

```go
const (
	LeaveTypeAnnual  = "tahunan"
	LeaveTypeSpecial = "khusus"

	TraceCheckSchedule = "LV-030"
	TraceUploadMedical = "LV-011"
	TraceUploadLetter  = "LV-012"
	TraceUploadInvite  = "LV-013"
)

type Attachments struct {
	LampiranSakit         string
	LampiranUrusanResmi   string
	LampiranAcaraKeluarga string
}

func NewRequest(employee Employee, start, end time.Time, reason, leaveType string, att Attachments, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	if leaveType == LeaveTypeSpecial {
		if att.LampiranSakit == "" && att.LampiranUrusanResmi == "" && att.LampiranAcaraKeluarga == "" {
			return LeaveRequest{}, errors.New("lampiran wajib diunggah untuk cuti khusus")
		}
	}
	// validations...
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Reason: reason, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error jika leaveType adalah khusus namun seluruh lampiran kosong
- NewRequest berhasil dibuat jika leaveType khusus dan setidaknya satu lampiran terisi
- NewRequest default (tahunan) tetap valid tanpa lampiran

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui DTO SubmitInput dan eksekusi otomasi periksa jadwal serta jejak lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perluas SubmitInput dengan field LeaveType, LampiranSakit, LampiranUrusanResmi, dan LampiranAcaraKeluarga. Pada method Submit, panggil domain.NewRequest dengan parameter lampiran dan jenis cuti, simpan request dengan jejak trace LV-011/LV-012/LV-013 bila ada lampiran terkait, dan jalankan tugas otomatis 'Periksa jadwal tim' (LV-030).

**Alasan:** Sesuai keputusan analis untuk C2, C3, C4, C5, dan C6 pada service.go guna mengeksekusi usecase handler dan otomasi service task.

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
		LampiranSakit:         in.LampiranSakit,
		LampiranUrusanResmi:   in.LampiranUrusanResmi,
		LampiranAcaraKeluarga: in.LampiranAcaraKeluarga,
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, att, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	_ = s.Store.LogScheduleCheck(ctx, created.ID, domain.TraceCheckSchedule)
	return created, nil
}
```

**Kriteria penerimaan:**

- SubmitInput menerima field leave_type dan field lampiran
- Cuti khusus tervalidasi dan berhasil disimpan di database
- Otomasi periksa jadwal tim (LV-030) dipanggil setelah permintaan cuti dibuat

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui Handler.submit untuk menerima payload jenis cuti dan dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menyesuaikan Handler.submit agar membaca dan memvalidasi payload HTTP pengajuan cuti yang mencakup field jenis cuti dan lampiran (LV-011 untuk surat dokter, LV-012 untuk surat keterangan, LV-013 untuk undangan acara), kemudian meneruskannya ke Service.Submit.

**Alasan:** Memenuhi checklist api.endpoint untuk LV-011, LV-012, LV-013 dan api.decision pada GW-LV-DOK-SPLIT agar handler HTTP memetakan dan memvalidasi lampiran cuti khusus.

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

- Permintaan HTTP POST ke endpoint submit menerima payload berisi leave_type dan lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga)
- Mengembalikan status 400 Bad Request jika data cuti khusus tidak menyertakan lampiran yang dibutuhkan
- Mengembalikan status 201 Created dengan data cuti yang terbentuk ketika payload valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tampilkan informasi lampiran atau dokumen pada lembar kerja permintaan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Memperbarui tampilan lembar kerja cuti untuk merender opsi kelengkapan berkas/lampiran yang diajukan agar pengguna melihat alur dokumen yang sesuai.

**Alasan:** Sesuai keputusan analis C2, antarmuka lembar kerja perlu menampilkan status dokumen/lampiran yang dipilih atau dibutuhkan oleh pengguna pada alur keputusan dokumen.

```tsx
// Pada tampilan daftar permintaan di LeaveWorkspace atau props terkait
<LeaveList
  title="Permintaan Cuti Saya"
  requests={requests.filter((r) => r.employeeId === actorId)}
  showEmployee={false}
/>
{requests.some((r) => (r as any).attachmentRequired) && (
  <aside className="leave-card">
    <h2>Pemeriksaan Lampiran</h2>
    <p className="leave-muted">Pastikan berkas dokumen pendukung telah diunggah sesuai ketentuan cabang cuti khusus.</p>
  </aside>
)}
```

**Kriteria penerimaan:**

- Antarmuka lembar kerja menampilkan penanganan atau indikator lampiran berkas yang diperlukan saat pengajuan cuti khusus berlangsung.
- Komponen tidak menyebabkan regresi rendering pada peran employee maupun manager.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S8. Tambah pilihan jenis lampiran dan input unggah berkas pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan state dan kontrol form untuk jenis lampiran (surat dokter untuk lampiran_sakit, surat keterangan untuk lampiran_urusan_resmi, atau undangan acara untuk lampiran_acara_keluarga) serta file input untuk mengunggah dokumen yang relevan.

**Alasan:** Sesuai keputusan analis pada C4, C5, dan C6, form pengajuan cuti (LV-001) memerlukan kolom input dokumen atau bukti pendukung berdasarkan jenis cuti khusus dan jenis lampiran yang dipilih.

```tsx
const [attachmentType, setAttachmentType] = useState<"none" | "sakit" | "urusan_resmi" | "acara_keluarga">("none");
const [file, setFile] = useState<File | null>(null);

// Pada JSX formulir sebelum tombol submit:
<label>
  Jenis Lampiran
  <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value as any)}>
    <option value="none">Tidak Ada (Tahunan)</option>
    <option value="sakit">Surat Dokter (Sakit)</option>
    <option value="urusan_resmi">Surat Keterangan (Urusan Resmi)</option>
    <option value="acara_keluarga">Undangan Acara (Acara Keluarga)</option>
  </select>
</label>
{attachmentType !== "none" && (
  <label>
    Unggah Berkas
    <input
      type="file"
      required
      aria-label="Unggah berkas lampiran"
      onChange={(e) => setFile(e.target.files?.[0] ?? null)}
    />
  </label>
)}
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan jenis lampiran (surat dokter, surat keterangan, undangan acara).
- Ketika salah satu opsi lampiran dipilih, field unggah berkas muncul dan berstatus required.
- File yang dipilih tersimpan di state form saat pengajuan dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji percabangan jenis cuti khusus dan jenis lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan test case pada unit test application service untuk memverifikasi alur pengajuan cuti jenis khusus beserta opsi kelengkapan lampiran dokumen (surat dokter, surat keterangan, undangan acara), serta memverifikasi pencatatan trace aktivitas yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, pengujian application service perlu memastikan bahwa pengajuan cuti khusus dan evaluasi kondisi percabangan lampiran (GW-LV-JENIS dan GW-LV-DOK-SPLIT) diproses dan disimpan dengan trace yang tepat.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti tahunan biasa
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil || len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("tahunan: unexpected %v / %+v", err, store.Log)
	}

	// Cuti khusus dengan lampiran sakit
	inputKhusus := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", Jenis: "khusus", LampiranSakit: true}
	gotK, err := svc.Submit(context.Background(), "e-rina", inputKhusus)
	if err != nil || gotK.Trace != "LV-011" {
		t.Fatalf("khusus sakit: unexpected %v, trace %s", err, gotK.Trace)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan jenis tahunan berjalan seperti semula.
- Pengujian mencakup skenario cuti khusus dengan masing-masing opsi lampiran (lampiran sakit, surat keterangan, dan undangan acara).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Uji eksekusi tugas otomatis periksa jadwal tim sebelum proses tinjauan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S5

Menambahkan skenario pengujian pada service_test.go untuk memastikan tugas otomatis sistem 'Periksa jadwal tim' dieksekusi antara pengajuan dan peninjauan serta mencatat log audit atau trace yang relevan.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.flow, alur eksekusi tugas otomatis sistem (Periksa jadwal tim) harus diverifikasi agar tidak menghambat atau menolak pengajuan namun tetap tercatat dalam alur.

```go
func TestSubmitChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	var foundCheckSchedule bool
	for _, l := range store.Log {
		if l.Task == "Periksa jadwal tim" || l.Trace == "LV-SCHEDULE-CHECK" {
			foundCheckSchedule = true
			break
		}
	}
	if !foundCheckSchedule {
		t.Fatalf("want automated schedule check event, got %+v", store.Log)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("schedule check must not reject request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa pemeriksaan jadwal tim dieksekusi secara otomatis.
- Pengujian memvalidasi bahwa pengecekan tersebut tidak menolak pengajuan yang masuk.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Perbarui TestSubmitThenApprove dan error handler untuk pengunggahan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 92%

Bergantung pada: S8

Memperbarui pengujian integrasi HTTP handler untuk alur pengajuan cuti khusus yang mensyaratkan pengunggahan dokumen (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) serta penanganannya hingga disetujui.

**Alasan:** Menguji alur menyeluruh (HTTP handler) untuk aktivitas baru pengunggahan dokumen cuti khusus (C4, C5, C6) serta memastikan kepatuhan otorisasi dan respons API yang benar sesuai checklist test.flow.

```go
func TestSubmitKhususWithAttachments(t *testing.T) {
	h := server(leavetest.NewStore())
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit keras","jenis":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve khusus: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian endpoint HTTP dengan payload jenis khusus dan parameter lampiran mengembalikan status 201 Created.
- Proses persetujuan (approve) untuk cuti khusus berjalan sukses dan mengembalikan status 200 OK dengan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Belum ada manajemen state berbasis state machine terpisah yang digunakan dalam implementasi kode saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Formulir UI untuk pilihan jenis cuti belum disertakan dalam bukti kode antarmuka yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk menangani pemilihan jenis cuti khusus belum didefinisikan pada handler saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tugas 'Periksa jadwal tim' adalah serviceTask internal yang dipanggil otomatis oleh usecase setelah pengajuan cuti, bukan melalui endpoint API terpisah.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan pada diagram menyatakan bahwa sistem hanya menampilkan rekan yang cutinya sudah disetujui tanpa menolak pengajuan, sehingga belum memerlukan tampilan status baru di antarmuka.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada lembar kerja dan kartu sudah mencakup elemen input formulir yang diperlukan tanpa memerlukan token atau kelas CSS baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan token atau aturan gaya terpisah karena menggunakan elemen form yang sudah ada.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas dan token CSS standar yang mencukupi untuk form.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Jenis cuti dikirimkan melalui payload input saat pengajuan permintaan cuti.
- Percabangan proses mengarahkan cuti khusus ke alur lampiran dokumen.
- Jenis lampiran dikirimkan sebagai bagian dari input data pengajuan cuti.
- Setiap jenis lampiran akan mengarahkan alur ke tugas unggah yang bersesuaian.
- Tugas 'Periksa jadwal tim' dijalankan secara otomatis di dalam method Submit pada service layer.
- Pemeriksaan jadwal tim tidak memblokir atau menolak pengajuan cuti sesuai catatan pada diagram.
- Unggahan surat dokter dan dokumen lainnya dikaitkan langsung dengan data pengajuan cuti pada saat proses submit atau melalui endpoint terkait.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru tanpa merusak tabel yang sudah ada.
- Jenis cuti khusus memerlukan surat keterangan sebagai lampiran wajib.
- Struktur basis data dapat diperbarui dengan migrasi baru jika diperlukan.
- Jenis cuti khusus dan lampiran undangan acara disimpan dalam skema database yang sama dengan permintaan cuti reguler.

## Risiko

- Apakah file attachment dokumen wajib diverifikasi format/ukurannya di layer database atau cukup pada usecase/API?
- Apakah ada status dokumen baru yang harus dicatat pada leave_requests saat dokumen berhasil diunggah sebelum proses review, atau tetap berstatus SUBMITTED?
- Apakah file lampiran diunggah sebagai string URI/URL pada JSON pengajuan cuti atau melalui multipart form terpisah? Sesuai kontrak data saat ini, diimplementasikan sebagai URL/string identifier.
- Apakah berkas lampiran (surat dokter, surat keterangan, undangan acara) diunggah langsung berupa binary multipart/form-data ke backend API yang ada atau melalui URL penyimpanan terpisah?
- Format payload multipart atau representasi metadata lampiran (file upload vs flag boolean) harus dipastikan konsisten antara implementasi API dan skenario pengujian.
- Apakah tugas 'Periksa jadwal tim' (LV-030) dan 'Unggah dokumen' (LV-011, LV-012, LV-013) memerlukan status siklus hidup dokumen tersendiri (seperti PENDING_DOCS atau CHECKING_SCHEDULE), ataukah status SUBMITTED tetap digunakan selama proses pengajuan sebelum ditinjau manajer?
- Apakah berkas lampiran diunggah langsung dalam bentuk Base64/URL string pada payload pengajuan, atau memerlukan endpoint upload multipart terpisah pada BPMN?
- Penanganan unggahan berkas fisik (multipart/storage) perlu dipastikan batas ukuran berkas dan tipe MIME-nya agar tidak membebani server/database

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submit`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 14 calls · 88747 tokens · 66 s
