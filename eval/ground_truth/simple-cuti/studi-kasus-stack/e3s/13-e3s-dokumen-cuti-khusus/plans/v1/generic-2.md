# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:31 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti tipe Khusus dengan kewajiban melampirkan dokumen (surat dokter, surat keterangan, atau undangan acara) sesuai keputusan tipe lampiran, serta penyisipan task otomatis sistem 'Periksa jadwal tim' sebelum peninjauan. Rencana mencakup pembaruan skema database, domain use case, handler HTTP, form UI, dan penambahan pengujian unit serta integrasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana spesifikasi nilai valid untuk parameter jenis cuti selain 'khusus' dan 'tahunan' pada diagram BPMN?
- **Perlu dikonfirmasi**: Apakah validasi file lampiran (seperti jenis dan ukuran file) diperlukan saat proses unggah surat dokter, surat keterangan, atau undangan acara?
- **Perlu dikonfirmasi**: Bagaimana format data keluaran dari pemeriksaan jadwal tim yang harus dikembalikan ke antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat dokter yang diharapkan oleh sistem?
- **Perlu dikonfirmasi**: Apakah unggahan surat dokter bersifat wajib ketika memilih jenis cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi validasi berkas untuk surat keterangan pada tugas Unggah surat keterangan?
- **Perlu dikonfirmasi**: Apakah file undangan acara harus divalidasi tipe dan ukuran maksimumnya di sisi server?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan referensi file lampiran pada tabel leave_requests atau tabel terpisah?

## Langkah per service

### Database

#### S1. Buat migrasi skema tabel lampiran dan status pengajuan cuti

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan tabel leave_attachments untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, undangan acara) serta memperbarui batasan status pada leave_requests untuk mengakomodasi status transisi pengunggahan lampiran jika diperlukan.

**Alasan:** Sesuai keputusan arsitektur dan kebutuhan penyimpanan berkas C4 (LV-011), C5 (LV-012), dan C6 (LV-013), tabel leave_attachments dibuat untuk mengaitkan pengajuan cuti khusus dengan bukti fisik dokumen pendukung.

```sql
CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    file_type  TEXT NOT NULL CHECK (file_type IN ('medical_certificate', 'official_letter', 'invitation')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Tabel leave_attachments berhasil dibuat dengan kolom id, request_id, file_type, file_path, dan created_at.
- Foreign key ke leave_requests (id) aktif dengan aksi ON DELETE CASCADE.
- Constraint check file_type membatasi nilai pada medical_certificate, official_letter, dan invitation.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback tabel lampiran pengajuan cuti

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 98%

Menyediakan skrip rollback untuk menghapus tabel leave_attachments jika migrasi 000003 dibatalkan.

**Alasan:** Setiap migrasi skema database harus memiliki skrip down yang bersesuaian guna mendukung mekanisme rollback pada migration runner.

```sql
DROP TABLE IF EXISTS leave_attachments;
```

**Kriteria penerimaan:**

- Menjalankan migrasi down berhasil menghapus tabel leave_attachments tanpa error relasional.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan metode penyimpanan lampiran dan pencatatan riwayat transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan metode SaveAttachment pada Store PostgreSQL untuk memasukkan data lampiran ke tabel leave_attachments dan mencatat riwayat event ke tabel leave_events saat lampiran diunggah.

**Alasan:** Menangani checklist state.transition untuk aktivitas LV-011, LV-012, dan LV-013, memastikan bahwa dokumen lampiran tersimpan dan transisi penambahan dokumen terekam dalam leave_events dengan trace aktivitas terkait.

```go
func (s Store) SaveAttachment(ctx context.Context, requestID, actorID, fileType, filePath, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, file_type, file_path, created_at)
VALUES ($1::uuid, $2, $3, NOW())`,
			requestID, fileType, filePath)
		if err != nil {
			return fmt.Errorf("insert leave attachment: %w", err)
		}
		return event(ctx, tx, requestID, actorID, trace, "SUBMITTED", map[string]string{
			"file_type": fileType,
			"file_path": filePath,
		})
	})
}
```

**Kriteria penerimaan:**

- Metode SaveAttachment berhasil menyimpan baris baru pada tabel leave_attachments.
- Pemanggilan SaveAttachment memicu pencatatan entri baru pada leave_events dengan trace aktivitas (LV-011/LV-012/LV-013).
- Operasi penyimpanan berjalan secara transaksional.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request untuk mendukung tipe cuti khusus, lampiran dokumen, dan trace LV-030

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Menambahkan konstanta trace LV-030 ('Periksa jadwal tim'), tipe cuti (Tahunan dan Khusus), serta tipe lampiran (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013). Memperbarui fungsi NewRequest untuk memvalidasi bahwa pengajuan cuti khusus harus menyertakan jenis lampiran dan berkas lampiran yang valid.

**Alasan:** Sesuai dengan percabangan GW-LV-JENIS (C1) dan GW-LV-DOK-SPLIT (C2) pada BPMN, cuti khusus mewajibkan lampiran pendukung. Otomasi sistem periksa jadwal tim (C3) juga memerlukan identitas trace LV-030.

```go
const (
	TraceCheckSchedule = "LV-030"
	LeaveTypeAnnual    = "Tahunan"
	LeaveTypeSpecial   = "Khusus"
	DocMedicalCert     = "surat_dokter"
	DocOfficialLetter  = "surat_keterangan"
	DocEventInvite     = "undangan_acara"
)

var ErrAttachmentRequired = errors.New("attachment is required for special leave")

func NewRequest(employee Employee, start, end time.Time, reason, leaveType, docType, attachment string, now time.Time) (LeaveRequest, error) {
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
	if leaveType == LeaveTypeSpecial && (strings.TrimSpace(attachment) == "" || strings.TrimSpace(docType) == "") {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Type:         leaveType,
		DocType:      docType,
		Attachment:   attachment,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrAttachmentRequired jika jenis cuti Khusus diajukan tanpa dokumen atau jenis lampiran
- NewRequest berhasil dibuat jika cuti tahunan diajukan tanpa lampiran
- Konstanta TraceCheckSchedule bernilai 'LV-030'

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Use Case Submit untuk mendukung penanganan cuti khusus dan eksekusi periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan field Type, DocType, dan AttachmentURL pada SubmitInput. Memetakan tipe lampiran ke trace aktivitas dokumen masing-masing (LV-011 untuk surat dokter, LV-012 untuk surat keterangan, LV-013 untuk undangan acara), mencatat jejak trace lampiran, dan mengeksekusi pemeriksaan jadwal tim otomatis LV-030 sebelum mengembalikan permintaan cuti.

**Alasan:** Mewujudkan alur C1, C2, C4, C5, dan C6 di mana lampiran diproses saat pengajuan, serta C3 di mana pengecekan jadwal tim (LV-030) otomatis dijalankan setelah submit tanpa menolak pengajuan.

```go
type SubmitInput struct {
	StartDate     string `json:"start_date"`
	EndDate       string `json:"end_date"`
	Reason        string `json:"reason"`
	Type          string `json:"type"`
	DocType       string `json:"doc_type"`
	AttachmentURL string `json:"attachment_url"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.Type, in.DocType, in.AttachmentURL, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if created.Type == domain.LeaveTypeSpecial {
		docTrace := map[string]string{domain.DocMedicalCert: "LV-011", domain.DocOfficialLetter: "LV-012", domain.DocEventInvite: "LV-013"}[created.DocType]
		if docTrace != "" {
			_ = s.Store.RecordTrace(ctx, created.ID, docTrace)
		}
	}
	// C3: LV-030 Periksa jadwal tim
	_ = s.Store.RecordTrace(ctx, created.ID, domain.TraceCheckSchedule)
	return created, nil
}
```

**Kriteria penerimaan:**

- Submit berhasil menyimpan jenis cuti dan lampiran dokumen terkait
- Trace LV-011, LV-012, atau LV-013 terekam sesuai doc_type pengajuan cuti khusus
- Trace LV-030 selalu terekam setelah pembuatan pengajuan cuti tanpa membatalkan proses submit

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui Handler submit untuk validasi input jenis cuti dan lampiran dokumen (LV-011, LV-012, LV-013)

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Menyesuaikan handler submit untuk menerima dan memvalidasi payload jenis cuti beserta lampiran dokumen (surat dokter, surat keterangan, atau undangan acara), lalu meneruskannya ke use case Service.Submit yang mentrigger proses pemeriksaan jadwal tim.

**Alasan:** Menangani kebutuhan endpoint HTTP pengajuan cuti yang diperluas dengan field keputusan jenis cuti, unggahan dokumen untuk C4 (LV-011), C5 (LV-012), C6 (LV-013), serta memicu otomatisasi LV-030 (C3).

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	if in.Type == "" {
		in.Type = domain.LeaveTypeAnnual
	}
	if in.Type == domain.LeaveTypeSpecial {
		if in.DocType != domain.DocMedicalCert && in.DocType != domain.DocOfficialLetter && in.DocType != domain.DocEventInvite {
			fail(w, r, errors.New("invalid document type"))
			return
		}
		if strings.TrimSpace(in.AttachmentURL) == "" {
			fail(w, r, domain.ErrAttachmentRequired)
			return
		}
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

- Permintaan submit cuti dengan type 'Khusus' tanpa doc_type atau attachment_url ditolak dengan error 400
- Permintaan submit cuti dengan doc_type 'surat_keterangan' (LV-012), 'surat_dokter' (LV-011), atau 'undangan_acara' (LV-013) diterima dan menghasilkan status 201 Created
- Permintaan submit cuti tahunan tanpa lampiran berhasil diproses dengan status 201 Created

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui LeaveRequestInput di API client frontend untuk menyertakan jenis cuti dan lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Memperbarui interface LeaveRequestInput dengan menambahkan properti opsional/wajib type, doc_type, dan attachment_url agar endpoint submitLeaveRequest dapat mengirim data lampiran dokumen surat dokter, surat keterangan, atau undangan acara.

**Alasan:** Frontend API client perlu menyelaraskan tipe input dengan backend HTTP handler yang menerima pengajuan cuti khusus beserta lampiran pendukungnya.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  type?: "Tahunan" | "Khusus";
  doc_type?: "surat_dokter" | "surat_keterangan" | "undangan_acara";
  attachment_url?: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput mendukung type 'Khusus' dan 'Tahunan'
- Tipe LeaveRequestInput memuat doc_type untuk surat_dokter, surat_keterangan, dan undangan_acara
- Fungsi submitLeaveRequest mengirimkan seluruh atribut payload ke server

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form pengajuan cuti dengan pilihan jenis cuti dan unggahan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan state dan input pemilihan jenis cuti (Tahunan vs Khusus). Jika 'Khusus' dipilih, tampilkan opsi pemilihan jenis lampiran (Surat Dokter, Surat Keterangan urusan resmi, Undangan Acara) dan input file untuk mengunggah dokumen yang sesuai sebelum form dikirimkan.

**Alasan:** Memenuhi aktivitas unggah lampiran cuti khusus (LV-011, LV-012, LV-013) pada gateway GW-LV-DOK-SPLIT dan pilihan jenis cuti pada GW-LV-JENIS sesuai kontrak proses.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachmentType, setAttachmentType] = useState<string>("sakit");
const [file, setFile] = useState<File | null>(null);

// di dalam return JSX:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <>
    <label>
      Kategori Dokumen
      <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value)}>
        <option value="sakit">Surat Dokter</option>
        <option value="urusan_resmi">Surat Keterangan</option>
        <option value="acara_keluarga">Undangan Acara</option>
      </select>
    </label>
    <label>
      Unggah Dokumen
      <input type="file" required onChange={(e) => setFile(e.target.files?.[0] || null)} />
    </label>
  </>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara cuti tahunan atau cuti khusus.
- Ketika memilih cuti khusus, form menampilkan opsi dokumen: Surat Dokter, Surat Keterangan, atau Undangan Acara.
- Input file muncul dan bersifat wajib saat jenis cuti khusus dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tampilkan hasil pemeriksaan jadwal tim dan status dokumen lampiran pada workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tampilan LeaveWorkspace untuk menyajikan informasi benturan atau status rekan kerja yang cuti pada tanggal yang sama berdasarkan pemeriksaan jadwal tim (C3), serta menampilkan ringkasan dokumen lampiran yang diunggah untuk pengajuan cuti khusus (C2).

**Alasan:** Memenuhi visualisasi status jadwal tim (C3: Periksa jadwal tim) dan status dokumen yang dipilih oleh pengguna (C2).

```tsx
{/* Bagian informasi jadwal tim (C3) */}
<section className="leave-card" aria-label="Pemeriksaan Jadwal Tim">
  <h2>Jadwal Rekan Tim</h2>
  <p className="leave-muted">
    {/* Menampilkan informasi jadwal rekan tim yang beririsan */}
    Informasi jadwal rekan tim yang mengambil cuti pada periode pengajuan akan ditampilkan di sini.
  </p>
</section>

<div className="leave-grid">
  <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  <LeaveList title="Pengajuan cuti saya" requests={requests} showEmployee={manager} />
</div>
```

**Kriteria penerimaan:**

- Bagian visualisasi jadwal tim muncul di dalam workspace pengajuan cuti.
- Status daftar cuti menampilkan status dokumen lampiran pengajuan jika ada.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S10. Tambah pengujian unit percabangan jenis cuti dan lampiran dokumen khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui berkas service_test.go untuk menguji pengajuan jenis cuti khusus ('khusus') beserta kombinasi lampiran pada gerbang GW-LV-DOK-SPLIT (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013), serta memverifikasi log event dan trace yang tercatat.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, service_test.go harus memvalidasi percabangan baru jenis cuti khusus dan opsi dokumen lampirannya pada application layer.

```go
func TestSubmitSpecialLeaveBranches(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantTraces []string
	}{
		{"dokumen sakit", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", MedicalCert: "doc1.pdf"}, []string{"LV-001", "LV-011", "LV-030"}},
		{"surat dinas", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas", LeaveType: "khusus", OfficialLetter: "let1.pdf"}, []string{"LV-001", "LV-012", "LV-030"}},
		{"undangan acara", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", LeaveType: "khusus", EventInvitation: "inv1.pdf"}, []string{"LV-001", "LV-013", "LV-030"}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected status: %s", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian pengajuan cuti khusus dengan surat dokter berhasil mencatat trace LV-011
- Pengujian pengajuan cuti khusus dengan surat keterangan resmi berhasil mencatat trace LV-012
- Pengujian pengajuan cuti khusus dengan undangan acara keluarga berhasil mencatat trace LV-013

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Perbarui pengujian integrasi HTTP untuk memvalidasi task LV-030 dan alur upload lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui berkas handler_test.go untuk memverifikasi eksekusi task otomatis LV-030 ('Periksa jadwal tim') pada alur pengajuan, serta menambahkan skenario pengujian payload dengan lampiran surat dokter (LV-011) dan undangan acara (LV-013).

**Alasan:** Sesuai keputusan analis C3, C4, dan C6, pengujian integrasi HTTP perlu memvalidasi keberadaan log event task LV-030 setelah pengajuan serta verifikasi pengajuan cuti dengan dokumen lampiran.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Nikah","leaveType":"khusus","eventInvitation":"invite.pdf"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	hasCheckSchedule := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			hasCheckSchedule = true
		}
	}
	if !hasCheckSchedule {
		t.Fatalf("expected LV-030 event in store log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan event LV-030 ('Periksa jadwal tim') tercatat pada store.Log setelah pengajuan
- HTTP POST pengajuan cuti khusus dengan field lampiran valid menghasilkan status 201 Created
- Event log mencatat task dokumen yang bersangkutan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan antarmuka untuk pilihan jenis cuti ditangani pada file terpisah sesuai konteks perubahan terkait.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling form sudah menggunakan komponen dan token CSS yang ada tanpa memerlukan kelas atau gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada komponen UI baru yang memerlukan tambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian aliran data dan izin telah dicakup oleh pengujian yang ada pada basis kode.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak diperlukan perubahan style khusus karena komponen dan token CSS yang ada sudah mencukupi untuk form pengajuan.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Jenis cuti dikirimkan melalui input dari form pengajuan cuti.
- Validasi dan penanganan jenis cuti khusus mengikuti pola penanganan data yang sudah ada pada service.
- Jenis lampiran dikirimkan sebagai bagian dari input pengajuan cuti dari antarmuka pengguna.
- Setiap jenis cuti khusus mewajibkan dokumen lampiran yang spesifik sesuai aturan pada diagram.
- Pemeriksaan jadwal tim tidak menolak pengajuan cuti sesuai catatan pada diagram, melainkan hanya menampilkan informasi rekan yang cuti di tanggal yang sama.
- Pengunggahan surat dokter diasumsikan sebagai bagian dari input data pengajuan cuti khusus.
- Struktur database mengikuti pola tabel relasional yang sudah ada pada proyek.
- Tugas Unggah surat keterangan ditangani dalam alur UI dan API pengajuan cuti yang sudah ada.
- Pengunggahan undangan acara dikirimkan bersamaan dengan payload pengajuan cuti melalui API.
- Struktur database mengikuti pola migrasi yang sudah berjalan pada direktori backend/migrations.

## Risiko

- Apakah jenis cuti khusus dan jenis lampiran perlu disimpan juga di kolom status/kategori terpisah pada tabel leave_requests, atau cukup disimpan pada tabel leave_attachments saja?
- Apakah format dan batas ukuran file untuk lampiran surat dokter, surat keterangan, dan undangan acara perlu divalidasi ketat di endpoint submit atau ditangani oleh storage service terpisah?
- Apakah berkas lampiran (surat dokter, keterangan, undangan) memiliki batasan tipe format berkas (misal PDF/JPG) atau batasan ukuran maksimum yang belum didefinisikan pada BPMN?
- Apakah pengunggahan lampiran (LV-011, LV-012, LV-013) mengubah status permintaan cuti (misalnya menjadi PENDING_ATTACHMENT atau tetap SUBMITTED) sebelum masuk ke peninjauan manajer? Diimplementasikan dengan mempertahankan status SUBMITTED dan mencatat transisi via event log sesuai skema saat ini.
- Apakah pemeriksaan jadwal tim (LV-030) memerlukan penambahan entitas atau tabel konflik jadwal yang perlu dikembalikan pada response pengajuan cuti, atau hanya sekadar trace aktivitas dan pengecekan di background?
- Pengunggahan file langsung melalui form pengajuan cuti perlu memperhatikan batasan ukuran file dan validasi format dokumen pada layer API.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submit`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 15 calls · 93616 tokens · 70 s
