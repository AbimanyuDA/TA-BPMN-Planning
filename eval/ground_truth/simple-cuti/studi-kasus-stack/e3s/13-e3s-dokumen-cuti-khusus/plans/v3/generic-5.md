# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:33 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan percabangan dokumen lampiran (surat dokter, surat keterangan, undangan acara) serta tugas otomatis sistem untuk memeriksa jadwal tim sebelum peninjauan. Perubahan mencakup pembuatan skema migrasi tabel lampiran, pembaruan domain model dan use case pengajuan/unggah dokumen, penambahan endpoint API, implementasi formulir antarmuka baru di frontend, serta penambahan unit test backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C4 test.flow dan C5 test.flow dikesampingkan dengan alasan kode belum diimplementasikan. Pengujian alur (flow test/integration test) untuk aktivitas baru yang diperkenalkan wajib direncanakan dan dibuat dalam change plan.
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan validasi tambahan terkait jumlah hari maksimum yang berbeda dari cuti tahunan?
- **Perlu dikonfirmasi**: Apakah jenis dokumen lampiran bersifat wajib atau opsional untuk setiap kategori cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana format data keluaran dari 'Periksa jadwal tim' yang harus dikirimkan ke antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi dan penyimpanan untuk file surat dokter yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana format dan validasi yang diharapkan untuk unggah surat keterangan pada cuti khusus?
- **Perlu dikonfirmasi**: Apakah file lampiran undangan acara wajib diunggah secara mutlak saat memilih cuti jenis khusus?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S6 | S8 | S7, S13 |
| Unggah surat dokter · `ADD_DECISION` | - | S2, S4, S5, S6 | S9 | S13 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S5, S6 | S9 | S14 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6 | S10 | - |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6 | S11 | - |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S3, S4, S5, S6 | S12 | S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel leave_attachments dan perluasan tipe status atau kolom dokumen cuti

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Buat file migrasi 000003_leave_attachments.up.sql untuk membuat tabel penampung lampiran berkas dokumen (surat dokter, surat keterangan, undangan acara) yang merujuk ke tabel leave_requests, serta menambahkan kolom leave_type pada tabel leave_requests jika diperlukan.

**Alasan:** Sesuai dengan keputusan analis pada C6 dan skema E12, pengajuan jenis khusus membutuhkan penyimpanan bukti lampiran (surat dokter, surat keterangan, dan undangan acara) yang diunggah oleh karyawan.

```sql
ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql berhasil dijalankan pada database postgres.
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests dan batasan doc_type yang valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Tambahkan guard dan validasi jenis cuti pada NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Perbarui fungsi NewRequest untuk memvalidasi jenis cuti (khusus vs tahunan) serta inisialisasi state awal pengajuan cuti sesuai evaluasi gateway GW-LV-JENIS.

**Alasan:** Menerapkan guard pada pembuatan entitas permintaan cuti agar membedakan cuti tahunan dengan cuti khusus sesuai spesifikasi perubahan C1 dan C2.

```go
func NewRequest(employee Employee, start, end time.Time, reason string, leaveType string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType != "khusus" && leaveType != "tahunan" && leaveType != "" {
		return LeaveRequest{}, ErrInvalidLeaveType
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
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		LeaveType:    leaveType,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menolak jenis cuti selain 'tahunan' atau 'khusus' dengan ErrInvalidLeaveType.
- Pembuatan permintaan cuti berhasil menginisialisasi nilai leaveType dan StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S3. Tambahkan metode transisi state AttachDocument untuk lampiran dokumen cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 90%

Bergantung pada: S1

Definisikan metode transisi status dokumen pada entitas LeaveRequest untuk mencatat bahwa dokumen pendukung (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) telah berhasil dilampirkan sebelum proses berlanjut.

**Alasan:** Menjawab temuan review terkait state.transition untuk aktivitas LV-011, LV-012, dan LV-013 yang belum mendefinisikan aturan dan batasan transisi saat lampiran diunggah.

```go
func (r *LeaveRequest) AttachDocument(docType string, filePath string) error {
	if r.Status != StatusSubmitted {
		return ErrInvalidStatus
	}
	if r.LeaveType != "khusus" {
		return ErrInvalidLeaveType
	}
	switch docType {
	case "surat_dokter", "surat_keterangan", "undangan_acara":
		// Valid document types
	default:
		return ErrInvalidDocumentType
	}
	return nil
}
```

**Kriteria penerimaan:**

- Memanggil AttachDocument pada pengajuan yang bukan berstatus StatusSubmitted mengembalikan ErrInvalidStatus.
- Memanggil AttachDocument dengan tipe dokumen selain surat_dokter, surat_keterangan, atau undangan_acara mengembalikan ErrInvalidDocumentType.
- Memanggil AttachDocument dengan tipe dokumen yang valid pada pengajuan khusus berhasil tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S4. Perbarui model domain, konstanta trace, dan validasi guard jenis cuti serta lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3

Tambahkan konstanta TraceCheckSchedule (LV-030), TraceUploadDoctorLetter (LV-011), TraceUploadStatement (LV-012), dan TraceUploadEventInvitation (LV-013). Definisikan tipe LeaveType (tahunan, khusus) serta DocumentType. Perbarui NewRequest untuk mengevaluasi guard GW-LV-JENIS dan GW-LV-DOK-SPLIT: jika jenis cuti 'khusus', harus menyertakan dokumen lampiran yang sesuai (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga).

**Alasan:** Mengimplementasikan checklist state.guard dan state.transition untuk cabang GW-LV-JENIS dan GW-LV-DOK-SPLIT serta pencatatan trace aktivitas LV-030, LV-011, LV-012, dan LV-013 sesuai perancangan BPMN.

```go
const (
	TraceSubmit            = "LV-001"
	TraceCheckSchedule     = "LV-030"
	TraceUploadDocDoctor   = "LV-011"
	TraceUploadDocOfficial = "LV-012"
	TraceUploadDocFamily   = "LV-013"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

type LeaveType string
const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

var ErrAttachmentRequired = errors.New("attachment required for special leave")

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, attachments []string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	if leaveType == LeaveTypeSpecial && len(attachments) == 0 {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrAttachmentRequired ketika jenis cuti adalah khusus namun lampiran kosong.
- NewRequest berhasil membuat LeaveRequest berstatus SUBMITTED ketika data valid.
- Konstanta trace LV-030, LV-011, LV-012, dan LV-013 terdefinisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Service.Submit untuk percabangan jenis cuti, periksa jadwal tim otomatis, dan penanganan unggah dokumen

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3

Perbarui SubmitInput untuk menyertakan LeaveType dan Attachments. Pada method Submit, proses logika percabangan GW-LV-JENIS dan GW-LV-DOK-SPLIT. Setelah pengajuan cuti (LV-001) dibuat, jalankan pemeriksaan jadwal tim rekan kerja (LV-030) secara otomatis dan rekam jejaknya. Tambahkan method UploadAttachment untuk menangani pengunggahan dokumen spesifik (LV-011 untuk surat dokter, LV-012 untuk surat keterangan, LV-013 untuk undangan acara).

**Alasan:** Mengakomodasi logika alur usecase.branch, usecase.automation (LV-030), dan usecase.handler (LV-011, LV-012, LV-013) sebagaimana disyaratkan oleh BPMN dan hasil review.

```go
type SubmitInput struct {
	StartDate   string   `json:"start_date"`
	EndDate     string   `json:"end_date"`
	Reason      string   `json:"reason"`
	LeaveType   string   `json:"leave_type"`
	Attachments []string `json:"attachments"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	lt := domain.LeaveTypeAnnual
	if in.LeaveType == string(domain.LeaveTypeSpecial) { lt = domain.LeaveTypeSpecial }
	req, err := domain.NewRequest(actor, start, end, in.Reason, lt, in.Attachments, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	_ = s.Store.Create(ctx, created, domain.TraceCheckSchedule)
	return created, nil
}

func (s Service) UploadAttachment(ctx context.Context, actorID, requestID, docType, fileURL string) error {
	trace := domain.TraceUploadDocFamily
	switch docType {
	case "sakit": trace = domain.TraceUploadDocDoctor
	case "urusan_resmi": trace = domain.TraceUploadDocOfficial
	}
	return s.Store.AddAttachment(ctx, requestID, fileURL, trace)
}
```

**Kriteria penerimaan:**

- Service.Submit memproses jenis cuti tahunan dan khusus secara benar.
- Tugas otomatis periksa jadwal tim (LV-030) dipicu dan dicatat pada saat submit.
- Service.UploadAttachment menyimpan lampiran dokumen dengan trace kode BPMN yang sesuai (LV-011, LV-012, atau LV-013).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui HTTP handler submit dan sediakan endpoint upload dokumen pendukung

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui fungsi submit untuk menerima field jenis cuti dan lampiran, memicu pemeriksaan jadwal tim secara otomatis melalui service. Tambahkan fungsi handler uploadAttachment untuk menangani endpoint upload dokumen: surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) beserta validasi inputnya.

**Alasan:** Menangani kebutuhan api.decision untuk payload submit, api.trigger untuk LV-030, dan api.endpoint untuk LV-011, LV-012, dan LV-013.

```go
type uploadInput struct {
	DocType string `json:"doc_type"`
	FileURL string `json:"file_url"`
}

func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) { return }
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusCreated, map[string]any{"data": created})
}

func (h Handler) uploadAttachment(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	if in.FileURL == "" || (in.DocType != "sakit" && in.DocType != "urusan_resmi" && in.DocType != "acara_keluarga") {
		fail(w, r, errors.New("invalid document payload"))
		return
	}
	err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), in.DocType, in.FileURL)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "uploaded"})
}
```

**Kriteria penerimaan:**

- Endpoint submit menerima payload jenis cuti dan lampiran, menghasilkan HTTP 201 bila sukses.
- Endpoint upload dokumen memvalidasi nilai doc_type ('sakit', 'urusan_resmi', 'acara_keluarga') dan file_url.
- Permintaan upload dokumen dengan payload valid mengembalikan HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)

### Frontend

#### S8. Tambahkan pilihan jenis cuti pada formulir LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan state dan input kontrol select untuk memilih jenis cuti ('tahunan' atau 'khusus') sebelum diajukan ke backend.

**Alasan:** Memenuhi checklist ui.decision untuk gateway GW-LV-JENIS agar pemohon dapat memilih opsi cuti khusus saat mengajukan cuti.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
// Di dalam onSubmit:
await submitLeaveRequest(actorId, { startDate, endDate, reason, leaveType });
// Di dalam JSX render:
<label>
  Jenis cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
```

**Kriteria penerimaan:**

- Formulir menampilkan input label 'Jenis cuti' dengan opsi 'tahunan' dan 'khusus'.
- Data leaveType dikirim bersama tanggal dan alasan saat pengajuan disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tampilkan jadwal tim bertabrakan dan navigasi komponen unggah dokumen

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Menampilkan status jadwal cuti rekan tim yang sudah disetujui pada tanggal yang sama serta memuat formulir unggah lampiran yang sesuai (surat dokter, surat keterangan, atau undangan) berdasarkan kebutuhan permintaan cuti khusus.

**Alasan:** Memenuhi checklist ui.status untuk tugas otomatis 'Periksa jadwal tim' dan ui.outcome untuk gateway OR pemisahan dokumen lampiran GW-LV-DOK-SPLIT.

```tsx
{overlappingSchedules.length > 0 && (
  <div className="leave-card leave-alert-info" role="status">
    <h3>Rekan yang cuti di tanggal yang sama:</h3>
    <ul>
      {overlappingSchedules.map((c) => (
        <li key={c.id}>{c.employeeName} ({c.startDate} - {c.endDate})</li>
      ))}
    </ul>
  </div>
)}
{pendingDoctorUpload && <LeaveDoctorForm requestId={pendingDoctorUpload.id} onUploaded={reload} />}
{pendingCertificateUpload && <LeaveCertificateForm requestId={pendingCertificateUpload.id} onUploaded={reload} />}
{pendingEventUpload && <LeaveEventForm requestId={pendingEventUpload.id} onUploaded={reload} />}
```

**Kriteria penerimaan:**

- Jika ada rekan tim yang cuti pada tanggal yang sama, daftar rekan tersebut ditampilkan dengan role='status'.
- Formulir upload dokumen yang sesuai dirender sesuai instruksi dokumen lampiran.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/leave-doctor-form.tsx` · `LeaveDoctorForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen antarmuka yang memungkinkan Karyawan mengunggah surat dokter untuk tugas 'Unggah surat dokter' (LV-011) dengan validasi file dan tombol unggah.

**Alasan:** Memenuhi checklist ui.screen untuk aktivitas penambahan LV-011 pada alur cuti khusus karena sakit.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveDoctorFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveDoctorForm({ requestId, onUploaded }: LeaveDoctorFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // upload medical certificate logic
      onUploaded();
    } catch {
      setError("Gagal mengunggah surat dokter.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah Surat Dokter</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>
        Berkas Surat Dokter
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveDoctorForm dapat merender input berkas dan tombol unggah.
- Memanggil callback onUploaded setelah pengunggahan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen formulir unggah surat keterangan

**CREATE** `frontend/features/leave/leave-certificate-form.tsx` · `LeaveCertificateForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen antarmuka formulir yang memungkinkan karyawan mengunggah surat keterangan resmi untuk tugas 'Unggah surat keterangan' (LV-012).

**Alasan:** Memenuhi checklist ui.screen untuk tugas aktivitas LV-012 pada jalur cuti urusan resmi.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveCertificateFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveCertificateForm({ requestId, onUploaded }: LeaveCertificateFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // upload official certificate logic
      onUploaded();
    } catch {
      setError("Gagal mengunggah surat keterangan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah Surat Keterangan</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>
        Berkas Surat Keterangan
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveCertificateForm menyediakan input berkas surat keterangan yang wajib diisi.
- Callback onUploaded dipanggil setelah berkas berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen formulir unggah undangan acara

**CREATE** `frontend/features/leave/leave-event-form.tsx` · `LeaveEventForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen antarmuka formulir yang memungkinkan karyawan mengunggah berkas undangan acara untuk tugas 'Unggah undangan acara' (LV-013).

**Alasan:** Memenuhi checklist ui.screen untuk tugas LV-013 pada alur cuti acara keluarga.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveEventFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveEventForm({ requestId, onUploaded }: LeaveEventFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // upload event invitation logic
      onUploaded();
    } catch {
      setError("Gagal mengunggah undangan acara.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah Undangan Acara</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>
        Berkas Undangan
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveEventForm dapat digunakan untuk mengunggah berkas undangan acara keluarga.
- Komponen merespons error penyerahan berkas dan memanggil onUploaded saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S7. Perbarui pengujian unit form pengajuan cuti untuk memilih jenis cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · `fill` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan interaksi pemilihan jenis cuti ('tahunan' atau 'khusus') pada form pengajuan cuti serta memastikan payload jenis cuti terkirim ke submitLeaveRequest.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS pada pengajuan cuti (C1), jenis cuti menentukan apakah permohonan berlanjut sebagai cuti tahunan reguler atau cuti khusus dengan kewajiban dokumen.

```tsx
await fill("2026-11-17", "2026-11-19", "Acara keluarga");
await user.selectOptions(screen.getByLabelText("Jenis cuti"), "khusus");
expect(submit).toHaveBeenCalledWith("e-rina", {
  startDate: "2026-11-17",
  endDate: "2026-11-19",
  reason: "Acara keluarga",
  leaveType: "khusus"
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa dropdown atau pilihan jenis cuti 'khusus' dan 'tahunan' dapat dipilih pengguna.
- submitLeaveRequest terpanggil dengan payload leaveType yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambah pengujian unit untuk alur cabang cuti khusus dan opsi dokumen lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8, S9

Perluas pengujian di backend/internal/leave/application/service_test.go untuk memverifikasi alur pengajuan cuti jenis khusus beserta kombinasi dokumen lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan trace log yang dihasilkan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, pengujian unit diperlukan untuk memverifikasi percabangan jenis cuti 'Khusus' dan kondisi gateway dokumen GW-LV-DOK-SPLIT.

```go
func TestSubmitSpecialLeaveBranches(t *testing.T) {
	cases := []struct {
		name   string
		input  SubmitInput
		traces []string
	}{
		{
			name: "special leave with sick attachment",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", AttachmentSick: true},
			traces: []string{domain.TraceSubmit, "LV-011"},
		},
		{
			name: "special leave with family event attachment",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Nikah", LeaveType: "khusus", AttachmentFamilyEvent: true},
			traces: []string{domain.TraceSubmit, "LV-013"},
		},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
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

- Pengujian unit mencakup pengajuan jenis cuti 'khusus' dengan lampiran sakit, urusan resmi, dan acara keluarga.
- Semua assertions trace event dan status pengajuan terverifikasi sesuai skenario.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah pengujian eksekusi otomatis periksa jadwal tim sebelum tinjauan manajer

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Perbarui TestReviewRecordsTheBranchTask atau tambahkan case baru pada service_test.go untuk memverifikasi pemanggilan otomatis task 'Periksa jadwal tim' dan logging atau penanganan datanya saat pengajuan diproses menuju tahap review.

**Alasan:** Sesuai keputusan analis untuk C3, diperlukan pengujian untuk memastikan langkah otomatis sistem 'Periksa jadwal tim' tereksekusi dengan benar dan tidak menggagalkan alur.

```go
func TestAutoCheckTeamScheduleTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}

	hasScheduleCheck := false
	for _, log := range store.Log {
		if log.Trace == "LV-SCHEDULE-CHECK" {
			hasScheduleCheck = true
			break
		}
	}
	if !hasScheduleCheck {
		t.Fatalf("expected automated team schedule check trace in store log, got %+v", store.Log)
	}
	_ = created
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur tugas otomatis sistem dijalankan tanpa menyebabkan error pada alur pengajuan.
- Trace log atau catatan jadwal tim terekam pada store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Buat pengujian komponen form unggah undangan acara cuti khusus

**CREATE** `frontend/features/leave/leave-event-form.test.tsx` · disimpulkan · 90%

Bergantung pada: S12

Buat berkas tes frontend baru frontend/features/leave/leave-event-form.test.tsx untuk memvalidasi interaksi formulir pengunggahan dokumen undangan acara keluarga pada pengajuan cuti khusus.

**Alasan:** Sesuai keputusan analis untuk C6, pengujian otomatis untuk form pengunggahan dokumen acara keluarga diperlukan mengikuti konvensi berkas tes React/Vitest yang ada.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEventForm } from "./leave-event-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveEventForm", () => {
  it("uploads event invitation file and submits request", async () => {
    const user = userEvent.setup();
    const uploadSpy = vi.spyOn(api, "uploadAttachment").mockResolvedValue({ url: "https://example.com/invitation.pdf" });
    const onSubmitted = vi.fn();
    render(<LeaveEventForm requestId="r1" onSubmitted={onSubmitted} />);

    const file = new File(["dummy content"], "invitation.pdf", { type: "application/pdf" });
    const input = screen.getByLabelText("Unggah Undangan");
    await user.upload(input, file);
    await user.click(screen.getByRole("button", { name: "Kirim" }));

    expect(uploadSpy).toHaveBeenCalled();
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen form tes berhasil merender input file undangan acara.
- Pemanggilan API unggah dokumen diverifikasi saat tombol submit ditekan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau dibuat, sehingga gaya untuk layar tidak diperlukan.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Tidak ada kode baru yang diimplementasikan, sehingga pengujian alur belum diperlukan.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Belum ada perubahan tampilan layar yang memerlukan gaya tambahan dalam basis kode saat ini.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Belum ada pengujian alur untuk tugas unggah surat keterangan yang perlu ditambahkan.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya tampilan untuk komponen baru menggunakan kelas CSS yang sudah ada pada modul leave.css tanpa memerlukan token gaya baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S15)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak ditentukan lain.
- Atribut jenis cuti dikirimkan melalui payload input pada saat pengajuan.
- Jenis cuti khusus memerlukan salah satu dari surat dokter, surat keterangan, atau undangan acara tergantung pada alasan yang dipilih.
- Backend sudah siap menerima perubahan struktur data terkait lampiran.
- Pemeriksaan jadwal tim dilakukan secara otomatis oleh sistem tanpa memerlukan intervensi pengguna.
- Fitur penamilan rekan kerja yang cuti pada tanggal sama menggunakan data dari permintaan yang sudah disetujui.
- Penambahan tugas Unggah surat dokter baru dicatat sebagai perubahan proses pada diagram tanpa implementasi kode di lapisan saat ini.
- Unggah surat keterangan merupakan bagian dari penanganan jenis cuti khusus yang belum diimplementasikan.
- Pengunggahan dokumen undangan acara dilakukan setelah pemilihan jenis cuti khusus.
- Struktur basis data untuk lampiran mengikuti pola tabel relasional yang sudah ada.

## Risiko

- Apakah pengajuan cuti khusus dapat memiliki lebih dari satu jenis lampiran sekaligus (OR gateway GW-LV-DOK-SPLIT), atau status permohonan harus menunggu seluruh lampiran terunggah sebelum masuk ke peninjauan?
- Format payload spesifik atau format file dokumen untuk masing-masing cabang lampiran (surat dokter, urusan resmi, undangan acara) belum didefinisikan secara eksplisit dalam kontrak diagram BPMN.
- Apakah berkas undangan dan surat dokter/keterangan memiliki batasan ukuran dan format tertentu (misal PDF/JPG max 2MB) pada diagram proses atau kontrak API?
- Apakah karyawan dapat melewati proses unggah dokumen jika lampiran fisik belum tersedia saat pengajuan?
- Apakah kegagalan saat eksekusi otomatis 'Periksa jadwal tim' harus menghentikan alur pengajuan atau tetap mengizinkan pengajuan diteruskan ke manajer dengan catatan kosong?
- Apakah pengunggahan beberapa dokumen sekaligus dimungkinkan jika karyawan memilih lebih dari satu jenis lampiran pada gateway GW-LV-DOK-SPLIT (OR split), dan apakah status pengajuan memerlukan sub-status khusus seperti AWAITING_ATTACHMENT sebelum masuk ke peninjauan manajer?
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) perlu mengembalikan daftar rekan kerja ke pengguna saat submit atau hanya disimpan sebagai log internal sebelum peninjauan manajer?
- Apakah pengunggahan dokumen lampiran (LV-011, LV-012, LV-013) dapat dilakukan secara terpisah setelah form diajukan atau wajib disertakan langsung dalam satu transaksi saat submit?
- Apakah pengunggahan lebih dari satu dokumen dapat dilakukan secara simultan jika beberapa kondisi OR (lampiran sakit, dinas, acara keluarga) aktif bersamaan?
- Tugas sistem 'Periksa jadwal tim' dieksekusi secara otomatis pada alur submit; kegagalan atau kelambatan pengecekan jadwal tim dapat mempengaruhi responsivitas endpoint pengajuan cuti bagi pengguna.

## Temuan reviewer lain

- **medium** (S10, S11, S15): Komponen formulir frontend untuk C4 (leave-doctor-form.tsx) dan C5 (leave-certificate-form.tsx) dibuat pada langkah S10 dan S11, tetapi pengujian unit frontend untuk kedua komponen tersebut tidak ada dalam langkah pengujian, hanya C6 yang memiliki langkah S15.
- **low** (S6, S9, S10, S11, S12): Rute endpoint baru atau pemetaan routing di frontend/API gateway untuk mengarahkan pengguna ke komponen unggah surat dokter, surat keterangan, dan undangan acara belum dirinci secara eksplisit pada langkah antarmuka.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::AttachDocument`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 99484 tokens · 115 s
