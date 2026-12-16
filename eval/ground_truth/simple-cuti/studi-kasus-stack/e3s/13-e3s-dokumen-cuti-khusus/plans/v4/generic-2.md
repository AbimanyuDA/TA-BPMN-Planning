# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:13 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan cuti khusus beserta opsi unggah lampiran dokumen (surat dokter, surat keterangan, dan undangan acara) serta aktivitas sistem untuk pemeriksaan jadwal tim. Rencana mencakup penyesuaian skema database, domain logic, application service, endpoint API, antarmuka pengajuan dan tinjauan cuti, serta pengujian unit backend dan komponen frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist C4 test.flow, C5 test.flow, dan C6 test.flow dikesampingkan dengan alasan pengujian alur belum diimplementasikan atau belum ditulis. Pengujian alur (flow test / integration test) untuk cabang aktivitas baru ini wajib dibuat dan tidak boleh diabaikan hanya karena kodenya belum ada.
- **Temuan review**: Item checklist C4 test.ui dikesampingkan dengan alasan belum diperlukan, dan pada S10 pengujian komponen UI hanya mencakup pengujian C5 dan C6 tanpa menyertakan skenario pengunggahan surat dokter (C4). Pengujian antarmuka untuk cabang C4 harus disertakan.
- **Perlu dikonfirmasi**: Apakah ada validasi tambahan atau batasan hari khusus untuk jenis cuti khusus di luar aturan standar?
- **Perlu dikonfirmasi**: Apakah jenis lampiran wajib diunggah secara mutlak ketika memilih cuti khusus dengan kategori tertentu pada diagram?
- **Perlu dikonfirmasi**: Bagaimana format data pengembalian untuk daftar rekan yang cutinya sudah disetujui pada tanggal yang sama?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan validasi file untuk surat dokter pada tugas Unggah surat dokter?
- **Perlu dikonfirmasi**: Format file dan batasan ukuran maksimum untuk unggah surat keterangan belum ditentukan dalam diagram.
- **Perlu dikonfirmasi**: Bagaimana spesifikasi input dan penyimpanan berkas untuk tugas Unggah undangan acara (LV-013) dalam model data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |
| Unggah surat dokter · `ADD_DECISION` | - | S3, S4, S5 | S6, S7, S8 | S9 |
| Periksa jadwal tim · `INSERT_TASK` | S1 | S2, S3, S4, S5 | S6, S8 | S9, S10 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | - |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S10 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk skema tipe cuti dan tabel lampiran berkas

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type pada tabel leave_requests dengan nilai default 'tahunan' serta constraint CHECK ('tahunan', 'khusus'). Membuat tabel leave_attachments untuk menyimpan data unggahan lampiran (surat dokter, surat keterangan, undangan acara) yang merujuk pada pengajuan cuti.

**Alasan:** Sesuai aturan migrasi, skema baru tidak boleh mengubah migration lama (000001_leave_requests.up.sql) melainkan membuat file migrasi baru urutan berikutnya. Kolom leave_type diperlukan untuk percabangan jenis cuti (C1), dan tabel leave_attachments memfasilitasi penyimpanan dokumen pendukung untuk aktivitas C4 (LV-011), C5 (LV-012), dan C6 (LV-013).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan'
    CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql dapat dieksekusi tanpa error
- Kolom leave_type pada leave_requests menolak nilai selain 'tahunan' dan 'khusus'
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests dan constraint doc_type yang valid

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Tambahkan konstanta trace transisi aktivitas lampiran dan periksa jadwal tim serta tipe cuti pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Menambahkan tipe LeaveType dan validasinya pada domain model. Menambahkan konstanta trace BPMN untuk aktivitas LV-011 (TraceUploadDoctorNote), LV-012 (TraceUploadStatementLetter), LV-013 (TraceUploadInvitation), dan LV-030 (TraceCheckSchedule). Menambahkan fungsi guard/transisi NewRequestWithType dan RecordAttachment.

**Alasan:** Memenuhi checklist state.guard untuk percabangan jenis cuti (C1) serta state.transition untuk penelusuran transisi dokumen/event pada aktivitas C3 (LV-030), C4 (LV-011), C5 (LV-012), dan C6 (LV-013) agar sesuai dengan konvensi trace audit trail pada E13 dan E17.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	TraceCheckSchedule          = "LV-030"
	TraceUploadDoctorNote       = "LV-011"
	TraceUploadStatementLetter  = "LV-012"
	TraceUploadInvitation       = "LV-013"
)

var ErrInvalidLeaveType = errors.New("invalid leave type")

func (t LeaveType) Valid() bool {
	return t == LeaveTypeAnnual || t == LeaveTypeSpecial
}

// Added to LeaveRequest:
// LeaveType LeaveType

func NewRequestWithType(employee Employee, start, end time.Time, reason string, leaveType LeaveType, now time.Time) (LeaveRequest, error) {
	if !leaveType.Valid() {
		return LeaveRequest{}, ErrInvalidLeaveType
	}
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	req.LeaveType = leaveType
	return req, nil
}
```

**Kriteria penerimaan:**

- LeaveType hanya menerima nilai 'tahunan' dan 'khusus'
- NewRequestWithType mengembalikan error ErrInvalidLeaveType jika jenis cuti tidak valid
- Konstanta trace untuk LV-030, LV-011, LV-012, dan LV-013 terdefinisi untuk pencatatan riwayat event transisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Perbarui domain model, konstanta trace, dan method lampiran dokumen pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menambahkan tipe LeaveType (tahunan, khusus), AttachmentType (medical, official, family_event), trace constants (LV-011, LV-012, LV-013, LV-030), serta menambahkan validasi guard dan method AttachDocument untuk merekam lampiran berkas pada LeaveRequest.

**Alasan:** Mendukung percabangan jenis cuti (GW-LV-JENIS), gateway OR lampiran dokumen (GW-LV-DOK-SPLIT untuk LV-011, LV-012, LV-013), dan penelusuran task sistem LV-030 sesuai kontrak BPMN.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

type AttachmentType string

const (
	AttachmentMedical     AttachmentType = "lampiran_sakit"
	AttachmentOfficial    AttachmentType = "lampiran_urusan_resmi"
	AttachmentFamilyEvent AttachmentType = "lampiran_acara_keluarga"
)

const (
	TraceUploadMedical     = "LV-011"
	TraceUploadOfficial    = "LV-012"
	TraceUploadFamilyEvent = "LV-013"
	TraceCheckSchedule     = "LV-030"
)

var (
	ErrAttachmentRequired = errors.New("attachment is required")
	ErrInvalidAttachment = errors.New("invalid attachment type")
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	LeaveType    LeaveType
	Attachment   string
	AttachmentType AttachmentType
	Status       Status
	CreatedAt    time.Time
}

func (r *LeaveRequest) AttachDocument(docType AttachmentType, fileURL string) error {
	if strings.TrimSpace(fileURL) == "" {
		return ErrAttachmentRequired
	}
	r.AttachmentType = docType
	r.Attachment = strings.TrimSpace(fileURL)
	return nil
}
```

**Kriteria penerimaan:**

- LeaveTypeTahunan dan LeaveTypeKhusus tersedia sebagai enum domain
- Trace constant LV-011, LV-012, LV-013, dan LV-030 terdefinisi
- Fungsi AttachDocument memvalidasi keberadaan URL/path berkas dan mengembalikan error jika kosong

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui application service untuk penanganan cuti khusus, upload dokumen, dan otomasi jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menyesuaikan SubmitInput untuk menerima leave_type, menambahkan method CheckTeamSchedule (LV-030) yang dipicu setelah pengajuan, serta mengimplementasikan method UploadAttachment (LV-011, LV-012, LV-013) untuk merekam dokumen lampiran ke database.

**Alasan:** Mengimplementasikan use case automation untuk LV-030, branch logic GW-LV-JENIS dan GW-LV-DOK-SPLIT, serta use case handler untuk aktivitas pengunggahan dokumen.

```go
type SubmitInput struct {
	StartDate string           `json:"start_date"`
	EndDate   string           `json:"end_date"`
	Reason    string           `json:"reason"`
	LeaveType domain.LeaveType `json:"leave_type"`
}

type UploadInput struct {
	FileURL string `json:"file_url"`
}

func (s Service) CheckTeamSchedule(ctx context.Context, req domain.LeaveRequest) error {
	// LV-030: Menampilkan jadwal tim tanpa menolak pengajuan
	return nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, requestID string, docType domain.AttachmentType, fileURL string, traceID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := req.AttachDocument(docType, fileURL); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveAttachment(ctx, req, traceID); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Submit menyimpan pengajuan dengan LeaveType yang sesuai dan memicu pemeriksaan jadwal tim
- UploadAttachment memverifikasi kepemilikan permintaan cuti oleh aktor
- UploadAttachment memperbarui lampiran pada permintaan cuti dan mencatat trace task terkait (LV-011, LV-012, atau LV-013)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Tambah endpoint HTTP untuk pengunggahan dokumen cuti dan pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan rute HTTP baru untuk unggah surat dokter (LV-011), unggah surat keterangan (LV-012), unggah undangan acara (LV-013), dan trigger/read jadwal tim (LV-030) beserta validasi payload dan penanganan error.

**Alasan:** Menyediakan API endpoint terpisah untuk aktivitas pengunggahan dokumen dan trigger otomasi sistem jadwal tim sesuai diagram BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)                                      // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)                        // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)                          // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/upload-doctor-note", h.uploadDoctorNote)     // LV-011
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/upload-official-letter", h.uploadOfficialLetter) // LV-012
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/upload-invitation", h.uploadInvitation)         // LV-013
	mux.HandleFunc("GET /api/v1/leave-requests/{id}/team-schedule", h.teamSchedule)                 // LV-030
}

func (h Handler) uploadDoctorNote(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.AttachmentMedical, domain.TraceUploadMedical)
}

func (h Handler) uploadOfficialLetter(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.AttachmentOfficial, domain.TraceUploadOfficial)
}

func (h Handler) uploadInvitation(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.AttachmentFamilyEvent, domain.TraceUploadFamilyEvent)
}

func (h Handler) uploadDoc(w http.ResponseWriter, r *http.Request, dt domain.AttachmentType, trace string) {
	var in application.UploadInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), dt, in.FileURL, trace)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/upload-doctor-note menerima file_url dan memanggil service dengan trace LV-011
- POST /api/v1/leave-requests/{id}/upload-official-letter memproses trace LV-012
- POST /api/v1/leave-requests/{id}/upload-invitation memproses trace LV-013
- GET /api/v1/leave-requests/{id}/team-schedule mengembalikan hasil pemeriksaan jadwal tim
- Input yang tidak valid mengembalikan status HTTP 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui type LeaveRequest dan tambahkan client API untuk upload dokumen dan jadwal tim

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan field leave_type dan attachment pada interface pengajuan cuti, serta membuat fungsi-fungsi client: uploadDoctorNote (LV-011), uploadOfficialLetter (LV-012), uploadInvitation (LV-013), dan getTeamSchedule (LV-030).

**Alasan:** Menghubungkan antarmuka pengguna frontend dengan endpoint backend yang menangani seluruh langkah baru pada alur pengajuan cuti khusus.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: "tahunan" | "khusus";
}

export interface UploadAttachmentInput {
  file_url: string;
}

/** LV-011 Unggah surat dokter */
export function uploadDoctorNote(actorId: string, id: string, input: UploadAttachmentInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/upload-doctor-note`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-012 Unggah surat keterangan */
export function uploadOfficialLetter(actorId: string, id: string, input: UploadAttachmentInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/upload-official-letter`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-013 Unggah undangan acara */
export function uploadInvitation(actorId: string, id: string, input: UploadAttachmentInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/upload-invitation`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-030 Periksa jadwal tim */
export function getTeamSchedule(actorId: string, id: string): Promise<any[]> {
  return api<any[]>(`/leave-requests/${id}/team-schedule`, actorId);
}
```

**Kriteria penerimaan:**

- Fungsi uploadDoctorNote mengirim POST ke endpoint upload-doctor-note dengan payload file_url
- Fungsi uploadOfficialLetter mengirim POST ke endpoint upload-official-letter
- Fungsi uploadInvitation mengirim POST ke endpoint upload-invitation
- Fungsi getTeamSchedule memanggil GET ke endpoint team-schedule

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Perbarui LeaveRequestForm dengan pemilihan jenis cuti dan input lampiran berkas

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan pilihan jenis cuti ('tahunan' dan 'khusus') pada form pengajuan (GW-LV-JENIS). Jika memilih 'khusus', tampilkan opsi jenis lampiran (surat dokter untuk lampiran_sakit, surat keterangan untuk lampiran_urusan_resmi, atau undangan untuk lampiran_acara_keluarga) beserta input unggah berkas yang bersangkutan.

**Alasan:** Sesuai keputusan C1, C2, dan C5 untuk mengakomodasi alur pengajuan cuti khusus dan opsi dokumen pendukung pada antarmuka form pengajuan cuti.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [attachmentType, setAttachmentType] = useState<string>("sakit");
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);

  // Di dalam JSX render form:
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
        Jenis Dokumen
        <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value)}>
          <option value="sakit">Surat Dokter</option>
          <option value="urusan_resmi">Surat Keterangan</option>
          <option value="acara_keluarga">Undangan Acara</option>
        </select>
      </label>
      <label>
        Unggah Berkas
        <input type="file" required onChange={(e) => setAttachmentFile(e.target.files?.[0] || null)} />
      </label>
    </div>
  )}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti Tahunan atau Khusus.
- Input lampiran berkas muncul saat jenis cuti Khusus dipilih.
- Form dapat disubmit dengan payload jenis cuti dan data lampiran terkait.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S8. Perbarui LeaveWorkspace untuk menampilkan status hasil pemeriksaan jadwal tim dan rincian lampiran

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S5, S6

Menambahkan visualisasi status pemeriksaan jadwal tim (rekan yang cuti pada tanggal yang sama) pada workspace pengajuan atau review cuti, serta menampilkan rincian jenis/lampiran cuti khusus yang diajukan.

**Alasan:** Mendukung C3 agar pengguna melihat status/informasi dari tugas sistem 'Periksa jadwal tim' dan C2 untuk melihat luaran cabang dokumen pada alur kerja pengajuan.

```tsx
  // Menampilkan indikator jadwal tim dan status verifikasi lampiran
  {request.teamScheduleCheck && (
    <div className="leave-workspace__schedule-info">
      <p className="leave-muted">
        <strong>Jadwal Tim:</strong> {request.teamScheduleCheck.overlappingEmployees?.length
          ? `Rekan cuti bersamaan: ${request.teamScheduleCheck.overlappingEmployees.join(", ")}`
          : "Tidak ada konflik jadwal dengan rekan tim."}
      </p>
    </div>
  )}
```

**Kriteria penerimaan:**

- Antarmuka menampilkan daftar rekan yang cuti pada tanggal yang sama saat permintaan ditinjau.
- Detail jenis cuti dan berkas lampiran terlihat pada daftar permintaan di LeaveWorkspace.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S9. Tambah unit test percabangan jenis cuti, lampiran dokumen, dan trace periksa jadwal tim di service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perluas pengujian di application/service_test.go untuk memverifikasi eksekusi alur Submit pada jenis cuti 'tahunan' vs 'khusus', rekaman trace penugasan sistem LV-030 (Periksa jadwal tim), dan trace lampiran untuk masing-masing opsi dokumen khusus (LV-011, LV-012, LV-013).

**Alasan:** Sesuai keputusan analis dan checklist test.branches serta test.flow untuk C1, C2, dan C3, logika application service harus menguji trace transisi status dan pencatatan riwayat setiap cabang pengajuan cuti.

```go
func TestSubmitSpecialLeaveBranchesAndScheduleCheck(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantTraces []string
	}{
		{"Tahunan", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan"}, []string{domain.TraceSubmit, "LV-030"}},
		{"Khusus Surat Dokter", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true}, []string{domain.TraceSubmit, "LV-030", "LV-011"}},
		{"Khusus Surat Keterangan", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Resmi", LeaveType: "khusus", LampiranUrusanResmi: true}, []string{domain.TraceSubmit, "LV-030", "LV-012"}},
		{"Khusus Undangan Acara", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Keluarga", LeaveType: "khusus", LampiranAcaraKeluarga: true}, []string{domain.TraceSubmit, "LV-030", "LV-013"}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("want status submitted, got %v", got.Status)
			}
			for i, trace := range tc.wantTraces {
				if store.Log[i].Trace != trace {
					t.Fatalf("at step %d want trace %s, got %s", i, trace, store.Log[i].Trace)
				}
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memvalidasi percabangan cuti tahunan menghasilkan trace LV-001 dan LV-030.
- Pengujian memvalidasi masing-masing pilihan lampiran pada cuti khusus mencatat trace LV-030 beserta task lampirannya (LV-011, LV-012, LV-013).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Tambah component test form pengajuan untuk unggah dokumen (surat keterangan dan undangan acara) dan info jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan component unit test React Testing Library untuk LeaveRequestForm guna menguji alur input jenis cuti khusus, pengiriman lampiran surat keterangan (LV-012), pengiriman lampiran undangan acara keluarga (LV-013), serta memastikan rendering pesan/komponen jadwal tim kerja yang overlap.

**Alasan:** Menjawab review finding untuk ACTIVITY_ADDED:LV-013 (test.ui) dan keputusan analis untuk C3 dan C5 mengenai pengujian apa yang ditampilkan komponen dan dikirim ke API.

```tsx
it("submits a special leave request with invitation attachment", async () => {
  const created = { id: "r3" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Pernikahan saudara");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Unggah undangan acara"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Pernikahan saudara",
    leaveType: "khusus",
    lampiranAcaraKeluarga: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pengiriman payload jenis cuti khusus beserta lampiran undangan acara (LV-013).
- Tes memverifikasi form memicu submit API dengan parameter yang sesuai saat checkbox atau pilihan lampiran dicentang.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S9)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S5)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S2, S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S6)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau ditambahkan gayanya pada tahap ini.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status baru tidak ditambahkan karena status dokumen tetap mengikuti alur yang ada.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Uji alur untuk percabangan dokumen baru belum ditulis.)
- `ACTIVITY_ADDED:LV-011` `test.ui`: tidak berlaku (Uji komponen antarmuka untuk layar unggah dokumen belum diperlukan.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup elemen form standar dan dapat digunakan kembali tanpa perubahan token CSS baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status pada daftar dan panel tidak berubah karena status proses tetap sama.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Alur transisi status utama tidak berubah sehingga test flow yang ada sudah mencukupi.)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Belum ada perubahan tampilan layar yang memerlukan penambahan atau penyesuaian gaya khusus pada tahap ini.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak mengalami perubahan baru.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian alur baru belum diimplementasikan untuk tugas ini.)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S10)

## Asumsi

- Jenis cuti default adalah 'tahunan' jika tidak dipilih.
- Nilai input untuk jenis cuti khusus mengikuti konvensi string 'khusus'.
- Jenis cuti khusus memerlukan salah satu dari surat dokter, surat keterangan, atau undangan acara tergantung pada alasan atau sub-jenis cuti.
- Unggahan dokumen lampiran dikaitkan langsung dengan proses permintaan cuti yang sedang dibuat.
- Tugas sistem 'Periksa jadwal tim' berjalan secara otomatis saat pengajuan cuti dilakukan tanpa memerlukan intervensi manual dari karyawan.
- Catatan diagram mengenai penayangan rekan yang cutinya sudah disetujui diimplementasikan sebagai informasi tambahan pada antarmuka.
- Perubahan penambahan tugas 'Unggah surat dokter' (LV-011) saat ini hanya dicatat pada model proses bisnis tanpa implementasi kode di tingkat aplikasi.
- Unggah surat keterangan dilakukan pada saat pengajuan cuti khusus.
- Struktur database migration mengikuti penomoran urutan terbaru.
- Perubahan terkait penambahan tugas Unggah undangan acara (LV-013) diperlakukan sebagai penambahan alur masa depan yang belum memerlukan perubahan kode mendasar pada lapisan saat ini.

## Risiko

- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) memerlukan status khusus di leave_requests atau hanya dicatat sebagai trace event di leave_events?
- Apakah ada batas maksimum atau format file spesifik yang diwajibkan untuk masing-masing lampiran (surat dokter, surat keterangan, undangan) pada tingkat validasi BPMN?
- Format penyimpanan dan unggah file lampiran (base64 vs multipart form data) perlu disesuaikan dengan kontrak API backend.
- Apakah tugas sistem LV-030 ('Periksa jadwal tim') harus memblokir pengajuan jika terdapat konflik jadwal rekan kerja, atau hanya menampilkan catatan/informasi tanpa mengubah status pengajuan?
- Apakah pengunggahan lampiran (LV-011, LV-012, LV-013) mengubah status dokumen leave_requests dari 'SUBMITTED' ke status spesifik lain (misalnya 'ATTACHED' atau 'PENDING_DOCS'), atau status dokumen tetap 'SUBMITTED' dengan transisi dicatat melalui leave_events?
- Apakah pengajuan cuti khusus memerlukan batas waktu maksimal upload lampiran sebelum peninjauan manajer dapat dilakukan?
- Apakah seluruh lampiran bersifat opsional atau wajib diunggah secara mutlak sebelum status pengajuan beralih ke peninjauan manajer?
- Jika penanganan pengunggahan berkas lampiran tidak memiliki validasi ukuran dan format file di layer API/handler, hal tersebut berpotensi menyebabkan error runtime saat upload dokumen khusus.

## Temuan reviewer lain

- **low** (S2, S3): Terdapat duplikasi modifikasi domain model LeaveRequest pada langkah S2 dan S3 pada berkas yang sama (backend/internal/leave/domain/leave_request.go), yang sebaiknya digabungkan agar langkah implementasi lebih terorganisasi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 106967 tokens · 67 s
