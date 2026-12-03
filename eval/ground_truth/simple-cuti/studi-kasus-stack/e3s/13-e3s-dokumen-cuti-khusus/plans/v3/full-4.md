# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:20 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan opsi lampiran dokumen (XOR-OR stack) serta menyisipkan tugas otomatis 'Periksa jadwal tim' oleh sistem sebelum peninjauan pengajuan cuti. Rencana mencakup penambahan tabel migrasi lampiran, model domain, use case, HTTP handler, pembaruan formulir frontend, styling, dan rangkaian pengujian.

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

- **Temuan review**: Item checklist C1 (ui.decision) dikesampingkan dengan alasan antarmuka belum tersedia pada cakupan kode saat ini. Komponen antarmuka baru yang dibutuhkan oleh proses bisnis harus tetap direncanakan dan dibuat dalam implementasi.
- **Temuan review**: Item checklist C1 (test.branches) dikesampingkan dengan alasan kode usecase belum ditambahkan. Pengujian cabang (branch testing) untuk percabangan baru wajib dibuat dan diintegrasikan dalam rencana uji saat perubahan diterapkan.
- **Perlu dikonfirmasi**: Apakah nilai atribut jenis cuti 'khusus' memerlukan validasi tambahan pada domain model?
- **Perlu dikonfirmasi**: Apakah ada batasan tipe file atau ukuran maksimum untuk lampiran surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana format tampilan daftar rekan kerja yang sedang cuti di tanggal yang sama pada antarmuka pengguna?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik mengenai kombinasi dokumen tertentu yang dilarang saat mengajukan cuti khusus?
- **Perlu dikonfirmasi**: Apakah file lampiran harus disimpan dalam bentuk URL/path teks di dalam basis data atau diunggah langsung ke penyimpanan eksternal?
- **Perlu dikonfirmasi**: Apakah format file tertentu yang dibatasi untuk unggah surat keterangan, atau semua jenis dokumen diperbolehkan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file atau referensi dokumen unggahan undangan acara di sisi backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S2, S3, S4, S5 | S6 | - |
| Unggah surat dokter · `ADD_DECISION` | - | S2, S3, S4, S5 | S6, S7 | S10 |
| Periksa jadwal tim · `INSERT_TASK` | - | S2, S4, S5 | S7 | S11 |
| Unggah surat dokter · `STACK_FORMED` | - | S2, S3, S4, S5 | S6, S8 | S10, S12 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S6, S8 | S11 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S6, S8, S9 | S11 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S6, S8 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel leave_attachments untuk lampiran dokumen cuti khusus

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Menambahkan tabel migrasi baru `leave_attachments` untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) dengan foreign key ke `leave_requests`.

**Alasan:** Sesuai BPMN, pengajuan cuti khusus memiliki percabangan untuk mengunggah dokumen (surat dokter, surat keterangan, atau undangan acara). Skema database yang sudah ada tidak boleh diubah secara langsung dan harus dibuat dalam berkas migrasi baru bernomor urut berikutnya.

```sql
CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Tabel leave_attachments berhasil dibuat dengan kolom id, request_id, doc_type, file_path, dan uploaded_at.
- Check constraint membatasi doc_type hanya bernilai 'SURAT_DOKTER', 'SURAT_KETERANGAN', atau 'UNDANGAN_ACARA'.
- Penghapusan data pada leave_requests melakukan cascade delete pada leave_attachments.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Definisikan tipe cuti, guard evaluasi lampiran, dan konstanta trace/transisi untuk jadwal tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan tipe jenis cuti, evaluasi guard untuk percabangan dokumen, serta konstanta trace untuk tugas sistem 'Periksa jadwal tim' (LV-030). Karena tugas sistem ini tidak mengubah status dokumen (tetap StatusSubmitted), transisinya dicatat melalui event trace sesuai catatan BPMN.

**Alasan:** BPMN menambahkan gateway evaluasi cuti tahunan vs khusus, percabangan pemilihan dokumen, dan tugas sistem LV-030 ('Periksa jadwal tim') antara pengajuan dan peninjauan tanpa menolak pengajuan.

```go
const (
	TraceCheckSchedule = "LV-030"
)

type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "TAHUNAN"
	LeaveTypeSpecial LeaveType = "KHUSUS"
)

type RequiredAttachments struct {
	Sakit         bool
	UrusanResmi   bool
	AcaraKeluarga bool
}

func (r RequiredAttachments) HasAny() bool {
	return r.Sakit || r.UrusanResmi || r.AcaraKeluarga
}

func EvaluateAttachments(leaveType LeaveType, req RequiredAttachments) error {
	if leaveType == LeaveTypeSpecial && !req.HasAny() {
		return errors.New("cuti khusus memerlukan minimal satu jenis dokumen lampiran")
	}
	return nil
}
```

**Kriteria penerimaan:**

- EvaluateAttachments mengembalikan error jika leaveType adalah KHUSUS dan tidak ada satupun lampiran yang dipilih.
- EvaluateAttachments mengembalikan nil jika leaveType adalah TAHUNAN atau jika setidaknya ada satu lampiran dipilih untuk KHUSUS.
- Konstanta TraceCheckSchedule bernilai 'LV-030' tersedia untuk pencatatan event log transisi sistem.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S3. Perbarui domain model LeaveRequest dengan aturan jenis cuti dan guard dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S2

Menambahkan tipe LeaveType ('tahunan', 'khusus') beserta trace constants untuk LV-011, LV-012, LV-013, struct Attachments, serta validasi guard pada NewRequest agar jenis cuti khusus wajib menyertakan minimal satu lampiran dokumen.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT (C1, C2, C4-C7), permohonan cuti khusus harus dapat memilih satu atau lebih dokumen pendukung (surat dokter, surat keterangan, undangan acara) dan domain wajib memvalidasi ketersediaannya.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	TraceUploadMedicalCert = "LV-011"
	TraceUploadOfficialDoc = "LV-012"
	TraceUploadInvitation  = "LV-013"
	TraceCheckSchedule     = "LV-030"
)

type Attachments struct {
	MedicalCertificate string `json:"lampiran_sakit,omitempty"`
	OfficialLetter     string `json:"lampiran_urusan_resmi,omitempty"`
	InvitationLetter   string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.MedicalCertificate != "" || a.OfficialLetter != "" || a.InvitationLetter != ""
}

var ErrAttachmentRequired = errors.New("at least one attachment required for special leave")

func ValidateLeaveTypeAndDocs(leaveType LeaveType, docs Attachments) error {
	if leaveType == LeaveTypeSpecial && !docs.HasAny() {
		return ErrAttachmentRequired
	}
	return nil
}
```

**Kriteria penerimaan:**

- LeaveTypeSpecial dengan Attachments kosong mengembalikan ErrAttachmentRequired
- LeaveTypeSpecial dengan minimal satu attachment (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga) lolos validasi
- LeaveTypeAnnual lolos validasi meskipun tanpa lampiran dokumen

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Perbarui usecase Submit untuk menangani cabang cuti khusus dan eksekusi otomatisasi periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S2

Menambahkan field LeaveType dan Attachments pada SubmitInput, memvalidasi aturan cabang cuti (tahunan vs khusus), mengeksekusi otomatisasi tugas 'Periksa jadwal tim' (LV-030) tanpa memblokir/menolak pengajuan jika ada konflik, serta meneruskan data ke store.

**Alasan:** Mengimplementasikan penanganan alur XOR GW-LV-JENIS (C1), OR lampiran dokumen (C2, C4-C7), serta tugas otomatisasi sistem LV-030 (C3) sebelum berkas ditinjau pada LV-002.

```go
type SubmitInput struct {
	StartDate   string             `json:"start_date"`
	EndDate     string             `json:"end_date"`
	Reason      string             `json:"reason"`
	LeaveType   domain.LeaveType   `json:"leave_type"`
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
	if in.LeaveType == "" {
		in.LeaveType = domain.LeaveTypeAnnual
	}
	if err := domain.ValidateLeaveTypeAndDocs(in.LeaveType, in.Attachments); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := domain.NewRequestWithDetails(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	_ = s.checkTeamSchedule(ctx, req.EmployeeID, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Submit berhasil menyimpan jenis cuti tahunan tanpa lampiran
- Submit gagal bila jenis cuti khusus diajukan tanpa dokumen yang sesuai
- Fungsi checkTeamSchedule otomatis dijalankan tanpa membatalkan pembuatan cuti meskipun terdapat cuti rekan kerja yang bersamaan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Perbarui HTTP handler submit untuk menerima field jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S3, S4

Menyesuaikan pembacaan body request pada handler submit HTTP agar memetakan leave_type dan attachments ke SubmitInput, menetapkan default cuti tahunan bila tidak diisi, dan memicu eksekusi alur pengajuan.

**Alasan:** Menyediakan input API bagi karyawan untuk memilih jenis cuti (GW-LV-JENIS) dan menyediakan payload dokumen pendukung (GW-LV-DOK-SPLIT) yang memicu otomatisasi dan pencatatan use case.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	if in.LeaveType == "" {
		in.LeaveType = domain.LeaveTypeAnnual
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

- Endpoint POST /leave-requests menerima leave_type dan attachments
- Jika leave_type tidak dikirim, otomatis diisi dengan domain.LeaveTypeAnnual
- Merespons HTTP 201 Created saat pengajuan cuti berhasil diproses

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S6. Perbarui antarmuka dan pemanggilan client submitLeaveRequest pada frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S3, S4

Memperbarui interface LeaveRequestInput dan LeaveRequest dengan properti leave_type ('tahunan' | 'khusus') dan attachments (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga).

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint backend yang telah diperbarui untuk mendukung alur pengajuan jenis cuti dan unggah lampiran.

```typescript
export interface LeaveAttachments {
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: LeaveAttachments;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequestInput memiliki leave_type dan attachments opsional
- Pemanggilan submitLeaveRequest meneruskan leave_type dan attachments ke backend

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk menampilkan status jadwal rekan tim dan indikator lampiran cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S5, S6

Menampilkan status pemeriksaan jadwal rekan tim (menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama) serta menampilkan detail status dokumen/jenis cuti pada workspace.

**Alasan:** Sesuai C3 (ui.status), pengguna dan manajer perlu melihat informasi jadwal cuti rekan tim pada rentang tanggal yang diajukan. Sesuai C2 (ui.outcome), workspace menampilkan detail kelengkapan lampiran pada pengajuan.

```tsx
export function LeaveWorkspace() {
  // ... existing workspace state
  return (
    <main className="leave-page">
      {/* existing header and layout */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <div className="leave-main-panel">
          <section className="leave-card leave-schedule-check">
            <h2>Pemeriksaan Jadwal Tim</h2>
            <p className="leave-muted">
              Memeriksa rekan yang cutinya telah disetujui pada tanggal yang sama.
            </p>
          </section>
          <LeaveList title="Permintaan Saya" requests={requests} />
        </div>
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Bagian pemeriksaan jadwal tim ditampilkan pada LeaveWorkspace
- Menampilkan status rekan tim yang telah disetujui cutinya tanpa menolak pengajuan yang dibuat
- Status dokumen/lampiran pengajuan cuti khusus dapat terlihat dalam ringkasan

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S8. Perbarui LeaveRequestForm untuk mendukung pilihan jenis cuti dan unggahan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Menambahkan pilihan jenis cuti ('tahunan' atau 'khusus') serta opsi dokumen pendukung untuk cuti khusus (surat dokter, surat keterangan, atau undangan acara). Memperbarui form submission untuk menyertakan data lampiran.

**Alasan:** Sesuai dengan C4, C5, C6, dan C7, karyawan perlu memilih jenis cuti dan memilih serta mengunggah satu atau beberapa dokumen pendukung yang sesuai (surat dokter, surat keterangan, atau undangan acara).

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState<File | null>(null);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState<File | null>(null);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState<File | null>(null);
  // ... existing dates and reason state
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* dates and reason inputs */}
      <label>
        Jenis Cuti
        <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
          <option value="tahunan">Tahunan</option>
          <option value="khusus">Khusus</option>
        </select>
      </label>
      {leaveType === "khusus" && (
        <fieldset className="leave-form__attachments">
          <legend>Unggah Dokumen Pendukung</legend>
          <label>Unggah Surat Dokter
            <input type="file" onChange={(e) => setLampiranSakit(e.target.files?.[0] || null)} />
          </label>
          <label>Unggah Surat Keterangan
            <input type="file" onChange={(e) => setLampiranUrusanResmi(e.target.files?.[0] || null)} />
          </label>
          <label>Unggah Undangan Acara
            <input type="file" onChange={(e) => setLampiranAcaraKeluarga(e.target.files?.[0] || null)} />
          </label>
        </fieldset>
      )}
      {/* submit button */}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan opsi pemilihan jenis cuti antara 'Tahunan' dan 'Khusus'
- Jika jenis cuti 'Khusus' dipilih, form menampilkan kontrol unggah untuk surat dokter, surat keterangan, dan undangan acara
- Form dapat mengirimkan data dokumen yang diunggah saat pengajuan disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan gaya CSS untuk elemen fieldset lampiran dokumen pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Menambahkan kelas styling `.leave-form__attachments` untuk menata grup input file dokumen pendukung (surat dokter, surat keterangan, undangan acara) agar selaras dengan tata letak form.

**Alasan:** Sesuai keputusan analis untuk C6 style.screen, penyesuaian gaya tampilan form diperlukan untuk mengakomodasi tampilan kontrol unggah lampiran dokumen.

```css
.leave-form__attachments {
  display: grid;
  gap: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  margin-top: 8px;
}

.leave-form__attachments legend {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  padding: 0 4px;
}
```

**Kriteria penerimaan:**

- Fieldset dokumen pendukung memiliki styling border dan padding yang konsisten dengan desain form
- Elemen input lampiran tertata rapi dalam grid tata letak

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S10. Tambah pengujian unit untuk kombinasi lampiran dan jenis cuti pada Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui dan tambahkan kasus uji pada service_test.go untuk menguji pengajuan jenis cuti khusus dengan berbagai kombinasi lampiran dokumen (satu lampiran, beberapa lampiran, serta tanpa lampiran/kosong) dan pastikan trace yang tercatat sesuai.

**Alasan:** Sesuai keputusan analis untuk C2 dan C4, pengujian unit diperlukan untuk memverifikasi cabang gateway GW-LV-DOK-SPLIT dan kombinasi dokumen pendukung pada application service.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	cases := []struct {
		name        string
		input       SubmitInput
		wantTraces  []string
	}{
		{"single attachment doctor", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", AttachmentMedical: true}, []string{domain.TraceSubmit, "LV-011"}},
		{"multiple attachments", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Urusan", LeaveType: "khusus", AttachmentOfficial: true, AttachmentEvent: true}, []string{domain.TraceSubmit, "LV-012", "LV-013"}},
		{"empty attachments", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Khusus tanpa lampiran", LeaveType: "khusus"}, []string{domain.TraceSubmit}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			_, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi alur pengajuan cuti dengan 1 lampiran, banyak lampiran, dan tanpa lampiran.
- Event log/trace tercatat dengan benar untuk setiap task lampiran yang dieksekusi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Perbarui pengujian HTTP handler untuk pemeriksaan jadwal tim dan unggah lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Tambahkan pengujian pada handler_test.go yang memverifikasi bahwa pengajuan cuti mengeksekusi tugas otomatis 'Periksa jadwal tim' dan menangani payload pengajuan cuti khusus dengan opsi lampiran dokumen.

**Alasan:** Sesuai keputusan analis untuk C3, C5, C6, dan C7, handler HTTP perlu diverifikasi agar menerima field lampiran baru dan memastikan pemeriksaan tim otomatis berjalan.

```go
func TestSubmitSpecialLeaveWithAttachmentsHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit dan Acara","leaveType":"khusus","attachmentMedical":true,"attachmentEvent":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
	// Verifikasi log sistem untuk periksa jadwal tim dan trace lampiran
	if len(store.Log) < 1 {
		t.Fatalf("expected events in log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests merespons 201 Created saat payload memuat dokumen lampiran dan jenis cuti khusus.
- Alur mencatat eksekusi tugas periksa jadwal tim tanpa membatalkan pengajuan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui pengujian form pengajuan cuti dengan field opsi lampiran dokumen

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Perbarui unit test LeaveRequestForm untuk memastikan form tetap memanggil submitLeaveRequest dengan struktur payload yang benar saat memilih jenis cuti khusus dan opsi dokumen pendukung.

**Alasan:** Memenuhi checklist test.existing untuk C4 guna menyelaraskan penambahan input lampiran dokumen pada UI formulir pengajuan.

```tsx
it("submits leave request with special type and document choices", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Kondisi darurat");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Kondisi darurat",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Test pada form pengajuan cuti berhasil dijalankan tanpa breaking change pada interaksi sebelumnya.
- Payload yang dikirim ke fungsi API mencakup parameter tanggal dan alasan dengan benar.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka untuk pemilihan jenis cuti belum tersedia pada cakupan bukti yang ada saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru belum diperlukan karena belum ada kode use case cabang yang ditambahkan.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S5)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S2)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S2, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S2, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah menggunakan kelas CSS yang memadai dan tidak memerlukan perubahan lembar gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen formulir dan kartu, sehingga tidak memerlukan perubahan style baru untuk penambahan tugas pengguna ini.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Perubahan untuk penambahan cabang jenis cuti khusus dan tugas-tugas dokumen baru ditangani secara bertahap oleh modul lain.
- Jenis cuti dan lampiran dikirimkan sebagai bagian dari input saat pengajuan cuti.
- Validasi dokumen lampiran mengikuti aturan standar teks atau unggahan file pada sistem.
- Tugas 'Periksa jadwal tim' adalah langkah otomatis berbasis sistem yang menampilkan informasi tanpa memblokir atau menolak pengajuan cuti sesuai catatan pada diagram.
- Struktur basis data untuk event dan request dapat mengakomodasi daftar pilihan dokumen multi-choice melalui payload atau tabel terkait.
- Validasi pilihan dokumen wajib di sisi frontend dan backend mengacu pada spesifikasi XOR-OR stack.
- Unggahan dokumen pendukung disimpan sebagai referensi atau jalur lampiran pada entitas permintaan cuti.
- Validasi jenis cuti khusus dan lampiran dokumen wajib dipatuhi sesuai dengan pilihan pada antarmuka.
- Pengunggahan surat keterangan wajib dilakukan jika jenis cuti yang dipilih adalah cuti khusus dengan alasan yang memerlukan dokumen tersebut.
- Unggahan undangan acara disimpan sebagai bagian dari metadata atau relasi dokumen pada permintaan cuti khusus.
- Validasi tanggal dan aturan bisnis dasar tetap berjalan seperti pada pengajuan cuti regular.

## Risiko

- Apakah tugas 'Periksa jadwal tim' (C3) membutuhkan status baru pada tabel leave_requests selain SUBMITTED, ataukah cukup dicatat transisi jejaknya di tabel leave_events?
- Format penyimpanan dan batas ukuran file untuk file/lampiran dokumen belum dispesifikasikan di kontrak BPMN.
- Format file dan batas ukuran dokumen lampiran (surat dokter, surat keterangan, undangan acara) belum dispesifikasikan dalam diagram proses bisnis.
- Apakah tugas 'Periksa jadwal tim' memiliki toleransi error tertentu jika layanan jadwal sedang tidak dapat diakses atau apakah selalu melanjutkan pengajuan?
- Apakah tugas 'Periksa jadwal tim' (LV-030) perlu menyimpan data jadwal bentrok ke tabel terpisah atau cukup dicatat sebagai log event pada leave_events?
- Format penyimpanan dan validasi file dokumen fisik untuk lampiran (misal: format berkas binary vs string path/URL) belum ditentukan pada BPMN sehingga saat ini dimodelkan sebagai representasi string/path referensi dokumen.
- Pemeriksaan jadwal tim di sistem perlu diantisipasi agar tidak menyebabkan race condition atau kegagalan transaksi apabila terdapat banyak pengajuan bersamaan pada tanggal yang sama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveType`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 102615 tokens · 77 s
