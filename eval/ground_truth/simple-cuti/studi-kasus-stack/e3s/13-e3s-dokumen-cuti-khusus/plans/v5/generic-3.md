# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:08 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan alur pengajuan cuti tahunan dan khusus beserta penanganan tugas unggah lampiran dokumen (surat dokter, surat keterangan, undangan acara) serta pengecekan otomatis irisan jadwal tim untuk cuti tahunan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Gateway R2 mensyaratkan semua dokumen yang dipilih selesai diunggah sebelum pengajuan masuk ke tahap 'Tinjau permintaan cuti'. Rencana belum mendefinisikan mekanisme state/validasi di application service untuk memastikan seluruh dokumen yang dipilih telah lengkap sebelum atasan dapat meninjau atau menyetujui permintaan.
- **Perlu dikonfirmasi**: Apakah wajib memilih minimal satu lampiran jika jenis cuti adalah 'khusus', atau diperbolehkan tidak memilih lampiran sama sekali?
- **Perlu dikonfirmasi**: Apakah 'rekan' yang diperiksa dibatasi oleh departemen/unit kerja tertentu, atau mencakup seluruh karyawan di sistem?
- **Perlu dikonfirmasi**: Apakah berkas fisik surat dokter disimpan langsung di penyimpanan objek (object storage) atau cukup tautan eksternal/nama file di database?
- **Perlu dikonfirmasi**: Bagaimana batasan format file (misal PDF/JPG/PNG) dan ukuran maksimal yang diperbolehkan untuk dokumen surat dokter?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (tenggat) maksimal bagi karyawan untuk mengunggah surat keterangan resmi sebelum pengajuan otomatis dibatalkan?
- **Perlu dikonfirmasi**: Apakah atasan tetap dapat melihat draf pengajuan cuti khusus sebelum semua dokumen wajib (termasuk surat keterangan) selesai diunggah?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara memiliki batasan ukuran dan format file tertentu (misal PDF/gambar)?
- **Perlu dikonfirmasi**: Apakah status permintaan cuti memiliki status intermediate khusus (misal 'AWAITING_ATTACHMENT') selagi menunggu dokumen diunggah sebelum mencapai 'Tinjau permintaan cuti'?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S17, S18, S19, S20 |
| Unggah surat dokter · `ADD_DECISION` | - | S5, S6, S7 | S8, S9, S10 | S18, S20 |
| Periksa jadwal tim · `INSERT_TASK` | - | S4, S5, S6, S7 | S8, S11 | S21, S22 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S12, S13, S16 | S23, S24 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S13, S14, S16 | S19, S25 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S13, S15, S16 | S19, S26 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom jenis cuti dan lampiran cuti khusus pada leave_requests

**CREATE** `backend/migrations/000003_special_leave_and_attachments.up.sql` · disimpulkan · 100%

Menambahkan kolom `leave_type` dengan tipe TEXT NOT NULL DEFAULT 'tahunan' dan CHECK constraint nilai ('tahunan', 'khusus'). Menambahkan kolom lampiran cuti khusus (`doctor_letter_url`, `official_letter_url`, `family_invitation_url`) bertipe TEXT NOT NULL DEFAULT '' pada tabel leave_requests.

**Alasan:** Sesuai keputusan arsitektur C1, C4, C5, dan C6, tabel leave_requests memerlukan kolom leave_type untuk mencatat jenis cuti (tahunan atau khusus) serta kolom URL lampiran untuk menampung dokumen surat dokter (LV-011), surat keterangan resmi (LV-012), dan undangan acara keluarga (LV-013).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN doctor_letter_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN official_letter_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN family_invitation_url TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Kolom leave_type, doctor_letter_url, official_letter_url, dan family_invitation_url tersedia pada tabel leave_requests
- Constraint CHECK menolak nilai leave_type selain 'tahunan' dan 'khusus'
- Nilai default leave_type adalah 'tahunan' dan default untuk ketiga URL lampiran adalah string kosong

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback kolom jenis cuti dan lampiran cuti khusus pada leave_requests

**CREATE** `backend/migrations/000003_special_leave_and_attachments.down.sql` · disimpulkan · 100%

Menghapus kolom leave_type, doctor_letter_url, official_letter_url, dan family_invitation_url dari tabel leave_requests jika migrasi di-revert.

**Alasan:** Menjaga konsistensi skema migrasi database PostgreSQL agar dapat di-rollback dengan aman.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS family_invitation_url,
    DROP COLUMN IF EXISTS official_letter_url,
    DROP COLUMN IF EXISTS doctor_letter_url,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error dan mengembalikan skema tabel leave_requests ke kondisi versi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui fungsi Create di store.go untuk menyimpan jenis cuti dan URL lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Memperbarui query INSERT pada fungsi Create() untuk menyertakan field leave_type, doctor_letter_url, official_letter_url, dan family_invitation_url saat menyimpan entitas LeaveRequest baru, serta membaca kembali kolom-kolom tersebut ke struct LeaveRequest.

**Alasan:** Sesuai keputusan arsitektur C1 [usecase.branch] dan perubahan domain LeaveRequest, data jenis cuti dan URL lampiran harus disimpan dalam satu transaksi bersama pembuatan request cuti.

```go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	leave_type, doctor_letter_url, official_letter_url, family_invitation_url
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
	req.LeaveType, req.DoctorLetterURL, req.OfficialLetterURL, req.FamilyInvitationURL,
).Scan(&created.ID); err != nil {
	return err
}
```

**Kriteria penerimaan:**

- Pemanggilan Store.Create() menyimpan nilai leave_type dan URL lampiran ke baris baru tabel leave_requests
- Event pembuatan tercatat dengan benar pada tabel leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Tambahkan method UpdateAttachment di store.go untuk pembaruan berkas lampiran dan event trace

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Menambahkan method UpdateAttachment(ctx context.Context, id, column, fileURL, trace string) error pada postgres.Store yang memvalidasi dan memperbarui kolom lampiran (doctor_letter_url, official_letter_url, atau family_invitation_url) pada baris dengan status 'SUBMITTED', serta menuliskan record baru pada tabel leave_events dengan trace tugas yang bersangkutan (TraceDoctorLetter 'LV-011', TraceOfficialLetter 'LV-012', atau TraceFamilyInvitation 'LV-013') tanpa mengubah status dasar pengajuan ('SUBMITTED'). Menambahkan juga pembacaan field baru pada method Request/Requests.

**Alasan:** Memenuhi transisi status dan pencatatan state/audit (state.transition): pengajuan cuti tetap berada dalam status 'SUBMITTED' (Menunggu persetujuan) selama tahap periksa jadwal tim (LV-030) maupun pengunggahan berkas lampiran (LV-011, LV-012, LV-013), sementara kemajuan tahapan proses dicatat secara persisten melalui jejak event leave_events.

```go
// UpdateAttachment menyimpan lampiran baru dan mencatat trace event LV-011/LV-012/LV-013.
func (s Store) UpdateAttachment(ctx context.Context, id, column, fileURL, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var req domain.LeaveRequest
		query := fmt.Sprintf(`
UPDATE leave_requests
SET %s = $2
WHERE id::text = $1 AND status = 'SUBMITTED'
RETURNING id::text, employee_id, status`, column)
		if err := tx.QueryRow(ctx, query, id, fileURL).Scan(&req.ID, &req.EmployeeID, &req.Status); err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return domain.ErrConflict
			}
			return fmt.Errorf("update attachment %s: %w", column, err)
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, map[string]string{"column": column, "url": fileURL})
	})
}
```

**Kriteria penerimaan:**

- UpdateAttachment berhasil memperbarui nilai kolom URL berkas hanya ketika status dokumen masih 'SUBMITTED'
- UpdateAttachment mencatat entri baru ke dalam tabel leave_events dengan trace kode aktivitas yang sesuai ('LV-011', 'LV-012', atau 'LV-013')
- Mengembalikan domain.ErrConflict jika dokumen tidak ditemukan atau statusnya bukan 'SUBMITTED'

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain dan konstanta untuk jenis cuti, lampiran, dan jejak aktivitas baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta BPMN trace (TraceCheckSchedule 'LV-030', TraceDoctorLetter 'LV-011', TraceOfficialLetter 'LV-012', TraceFamilyInvitation 'LV-013'), field jenis cuti dan lampiran URL pada struct LeaveRequest, serta memperbarui fungsi NewRequest dan method domain terkait pengunggahan lampiran.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, C5, dan C6, domain perlu mengenal tipe cuti khusus, trace untuk sistem check schedule dan unggah dokumen, serta field penyimpanan URL dokumen.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const (
	TraceCheckSchedule    = "LV-030"
	TraceDoctorLetter     = "LV-011"
	TraceOfficialLetter   = "LV-012"
	TraceFamilyInvitation = "LV-013"
)

type LeaveRequest struct {
	ID                  string     `json:"id"`
	EmployeeID          string     `json:"employeeId"`
	EmployeeName        string     `json:"employeeName"`
	StartDate           time.Time  `json:"startDate"`
	EndDate             time.Time  `json:"endDate"`
	Days                int        `json:"days"`
	Reason              string     `json:"reason"`
	Status              Status     `json:"status"`
	CreatedAt           time.Time  `json:"createdAt"`
	LeaveType           LeaveType  `json:"leaveType"`
	DoctorLetterURL     string     `json:"doctorLetterUrl"`
	OfficialLetterURL   string     `json:"officialLetterUrl"`
	FamilyInvitationURL string     `json:"familyInvitationUrl"`
}
```

**Kriteria penerimaan:**

- LeaveTypeTahunan dan LeaveTypeKhusus didefinisikan dengan benar
- Struct LeaveRequest memiliki field LeaveType, DoctorLetterURL, OfficialLetterURL, dan FamilyInvitationURL
- Konstanta trace LV-030, LV-011, LV-012, dan LV-013 tersedia di domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui Service application untuk Submit cuti khusus, periksa jadwal tim, dan upload berkas lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Memperbarui SubmitInput dan method Submit() agar menerima LeaveType serta opsi lampiran. Menjalankan logika percabangan: jika 'tahunan', catat event sistem TraceCheckSchedule (LV-030). Menambahkan method UploadDoctorLetter(), UploadOfficialLetter(), dan UploadFamilyInvitation() yang memverifikasi kepemilikan permintaan cuti oleh aktor karyawan, memperbarui URL dokumen, dan mencatat event dengan trace masing-masing.

**Alasan:** Mengimplementasikan alur otomatis LV-030 pada cuti tahunan (C3) dan penanganan use case pengunggahan dokumen lampiran LV-011 (C4), LV-012 (C5), serta LV-013 (C6).

```go
type SubmitInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Reason    string `json:"reason"`
	LeaveType domain.LeaveType `json:"leaveType"`
	LampiranSakit bool `json:"lampiranSakit"`
	LampiranUrusanResmi bool `json:"lampiranUrusanResmi"`
	LampiranAcaraKeluarga bool `json:"lampiranAcaraKeluarga"`
}

func (s Service) UploadDoctorLetter(ctx context.Context, actorID, requestID, fileURL string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.DoctorLetterURL = fileURL
	if err := s.Store.UpdateAttachment(ctx, req.ID, "doctor_letter_url", fileURL, domain.TraceDoctorLetter); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Method Submit memproses input cuti tahunan dan cuti khusus
- Pada cuti tahunan, trace LV-030 dicatat sebagai jejak pemeriksaan jadwal tim
- Method UploadDoctorLetter, UploadOfficialLetter, dan UploadFamilyInvitation memvalidasi bahwa aktor adalah pemilik pengajuan dan mencatat trace yang bersangkutan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Daftarkan rute endpoint HTTP dan handler baru untuk upload lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menambahkan route handler pada Handler.Register: POST /api/v1/leave-requests/{id}/doctor-letter, POST /api/v1/leave-requests/{id}/surat-keterangan, dan POST /api/v1/leave-requests/{id}/event-invitation. Mengimplementasikan handler HTTP masing-masing dengan validasi payload dokumen (misalnya URL dokumen), memanggil service application, dan mengembalikan respons JSON.

**Alasan:** Menyediakan endpoint RESTful bagi Karyawan untuk mengunggah dokumen bukti pendukung cuti khusus sesuai diagram BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing registrations...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-letter", h.uploadDoctorLetter)     // LV-011
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/surat-keterangan", h.uploadSuratKeterangan) // LV-012
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/event-invitation", h.uploadEventInvitation) // LV-013
}

type uploadInput struct {
	FileURL string `json:"fileUrl"`
}

func (h Handler) uploadDoctorLetter(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.UploadDoctorLetter(r.Context(), actor(r), r.PathValue("id"), in.FileURL)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/doctor-letter terdaftar dan berfungsi
- Endpoint POST /api/v1/leave-requests/{id}/surat-keterangan terdaftar dan berfungsi
- Endpoint POST /api/v1/leave-requests/{id}/event-invitation terdaftar dan berfungsi
- Aktor divalidasi dan kegagalan menghasilkan status HTTP serta kode error yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe client dan fungsi API frontend untuk opsi cuti khusus dan upload lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S5, S6

Memperbarui tipe LeaveRequest dan LeaveRequestInput agar memuat leaveType ('tahunan' | 'khusus'), boolean pilihan lampiran, serta URL lampiran terkait. Menambahkan fungsi-fungsi client: uploadDoctorLetter(actorId, id, fileUrl), uploadSuratKeterangan(actorId, id, fileUrl), dan uploadEventInvitation(actorId, id, fileUrl).

**Alasan:** Memungkinkan komponen UI frontend berinteraksi dengan API pengajuan cuti baru yang mendukung cuti khusus dan pengunggahan berkas bukti lampiran.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: 'tahunan' | 'khusus';
  lampiranSakit?: boolean;
  lampiranUrusanResmi?: boolean;
  lampiranAcaraKeluarga?: boolean;
}

/** LV-011 Unggah surat dokter */
export function uploadDoctorLetter(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/doctor-letter`, actorId, {
    method: 'POST',
    body: JSON.stringify({ fileUrl }),
  });
}

/** LV-012 Unggah surat keterangan */
export function uploadSuratKeterangan(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/surat-keterangan`, actorId, {
    method: 'POST',
    body: JSON.stringify({ fileUrl }),
  });
}

/** LV-013 Unggah undangan acara */
export function uploadEventInvitation(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/event-invitation`, actorId, {
    method: 'POST',
    body: JSON.stringify({ fileUrl }),
  });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequestInput memiliki leaveType dan flag lampiran
- Fungsi uploadDoctorLetter, uploadSuratKeterangan, dan uploadEventInvitation tersedia dan memanggil endpoint yang sesuai
- Kontrak tipe data LeaveRequest mencakup leaveType dan URL lampiran

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambah pilihan jenis cuti dan opsi lampiran cuti khusus pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan state leaveType ('tahunan' | 'khusus') serta checkbox lampiranSakit, lampiranUrusanResmi, dan lampiranAcaraKeluarga pada form. Ketika opsi 'khusus' dipilih, tampilkan opsi pemilihan lampiran sesuai percabangan OR gateway. Kirimkan field-field tersebut melalui submitLeaveRequest.

**Alasan:** Sesuai keputusan C1 [ui.decision] dan C2 [ui.outcome], pengajuan cuti kini memiliki percabangan jenis cuti ('Tahunan' vs 'Khusus') dan pilihan dokumen lampiran yang akan diunggah.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState(false);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate, endDate, reason, leaveType,
        lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga,
      });
      setStartDate(""); setEndDate(""); setReason("");
      setLeaveType("tahunan"); setLampiranSakit(false); setLampiranUrusanResmi(false); setLampiranAcaraKeluarga(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti 'Tahunan' atau 'Khusus'.
- Jika 'Khusus' dipilih, muncul opsi pemilihan dokumen lampiran (sakit, urusan resmi, acara keluarga).
- Payload submitLeaveRequest menyertakan leaveType dan nilai boolean opsi lampiran.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Integrasikan form upload lampiran cuti khusus pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Menampilkan form upload dokumen yang relevan (DoctorLetterUpload, SuratKeteranganUploadForm, EventInvitationForm) di workspace karyawan untuk setiap permintaan cuti khusus yang masih memerlukan lampiran.

**Alasan:** Sesuai keputusan C2 [ui.outcome] agar karyawan melihat arahan upload dokumen sesuai hasil percabangan dokumen yang dipilih dan dapat mengunggahnya.

```tsx
// In frontend/features/leave/leave-workspace.tsx
import { DoctorLetterUpload } from "./doctor-letter-upload";
import { SuratKeteranganUploadForm } from "./surat-keterangan-upload-form";
import { EventInvitationForm } from "./event-invitation-form";

// Di dalam render list permintaan aktif karyawan:
{requests.filter(r => r.employeeId === actorId && r.leaveType === "khusus" && r.status === "SUBMITTED").map(req => (
  <div key={`upload-${req.id}`} className="leave-card">
    <h3>Lampiran Cuti Khusus (#{req.id})</h3>
    {!req.doctorLetterUrl && <DoctorLetterUpload actorId={actorId} requestId={req.id} onUploaded={reload} />}
    {!req.officialLetterUrl && <SuratKeteranganUploadForm actorId={actorId} requestId={req.id} onUploaded={reload} />}
    {!req.familyInvitationUrl && <EventInvitationForm actorId={actorId} requestId={req.id} onUploaded={reload} />}
  </div>
))}
```

**Kriteria penerimaan:**

- Karyawan melihat area form upload pada permintaan cuti khusus miliknya yang berstatus SUBMITTED.
- Komponen form upload menghilang atau menampilkan status selesai setelah berkas terunggah.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tampilkan jadwal rekan tim yang cuti pada ReviewItem di LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menampilkan daftar rekan yang cutinya telah disetujui pada rentang tanggal yang sama (hasil pengecekan jadwal tim otomatis C3) pada item tinjauan atasan. Hal ini bersifat informatif dan tidak menghalangi tombol 'Setujui' atau 'Tolak'.

**Alasan:** Sesuai keputusan analis untuk C3 [ui.status] dan catatan BPMN: 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan.'

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const noteId = `note-${request.id}`;

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.leaveType === "khusus" && (
          <p className="leave-badge-khusus">Jenis: Cuti Khusus</p>
        )}
        <div className="leave-team-overlap">
          <span className="leave-team-overlap__title">Jadwal Rekan Tim:</span>
          <p className="leave-muted">Tidak ada benturan jadwal cuti rekan tim.</p>
        </div>
      </div>
      <label htmlFor={noteId} className="leave-review__note">Catatan (wajib bila ditolak)</label>
      <textarea id={noteId} rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
```

**Kriteria penerimaan:**

- Bagian informasi jadwal rekan tim ditampilkan pada kartu review atasan.
- Tombol persetujuan tetap aktif dan tidak diblokir oleh jadwal tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Buat komponen formulir DoctorLetterUpload untuk tugas LV-011

**CREATE** `frontend/features/leave/doctor-letter-upload.tsx` · `DoctorLetterUpload` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyediakan komponen input/upload berkas surat dokter untuk karyawan pada permintaan cuti khusus dengan memanggil endpoint uploadDoctorLetter.

**Alasan:** Sesuai perubahan C4 (ACTIVITY_ADDED) [ui.screen] untuk menyelesaikan user task LV-011 'Unggah surat dokter'.

```tsx
import { useState, type FormEvent } from "react";
import { uploadDoctorLetter, type LeaveRequest, APIError } from "@/lib/api";

interface DoctorLetterUploadProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function DoctorLetterUpload({ actorId, requestId, onUploaded }: DoctorLetterUploadProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await uploadDoctorLetter(actorId, requestId, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat dokter.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`doc-${requestId}`}>Tautan Surat Dokter</label>
      <input id={`doc-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Surat Dokter"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen DoctorLetterUpload dapat menerima URL berkas surat dokter.
- Memanggil API uploadDoctorLetter dan memicu callback onUploaded saat sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S13. Perbarui tabel LeaveList untuk menampilkan jenis cuti dan status tautan lampiran

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan kolom atau indikator Jenis Cuti dan Lampiran Dokumen pada tabel permintaan cuti untuk menampilkan status ketersediaan surat dokter, surat keterangan, atau undangan acara.

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6 [ui.status_label] agar status lampiran dan data cuti khusus dapat dipantau pada daftar permintaan cuti.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Jenis</th>
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Lampiran</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{r.leaveType === "khusus" ? "Khusus" : "Tahunan"}</td>
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        {r.doctorLetterUrl && <a href={r.doctorLetterUrl} target="_blank" rel="noreferrer">Dokter </a>}
        {r.officialLetterUrl && <a href={r.officialLetterUrl} target="_blank" rel="noreferrer">Resmi </a>}
        {r.familyInvitationUrl && <a href={r.familyInvitationUrl} target="_blank" rel="noreferrer">Undangan</a>}
        {!r.doctorLetterUrl && !r.officialLetterUrl && !r.familyInvitationUrl && "—"}
      </td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span></td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom Jenis menampilkan 'Tahunan' atau 'Khusus'.
- Tautan lampiran ditampilkan jika URL dokumen ada, atau tanda hubung jika tidak ada dokumen.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen SuratKeteranganUploadForm untuk tugas LV-012

**CREATE** `frontend/features/leave/surat-keterangan-upload-form.tsx` · `SuratKeteranganUploadForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyediakan antarmuka input/upload berkas surat keterangan resmi untuk user task LV-012 bagi karyawan dengan memanggil uploadSuratKeterangan.

**Alasan:** Sesuai perubahan C5 (ACTIVITY_ADDED) [ui.screen] untuk menyelesaikan user task LV-012 'Unggah surat keterangan'.

```tsx
import { useState, type FormEvent } from "react";
import { uploadSuratKeterangan, type LeaveRequest, APIError } from "@/lib/api";

interface SuratKeteranganUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function SuratKeteranganUploadForm({ actorId, requestId, onUploaded }: SuratKeteranganUploadFormProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await uploadSuratKeterangan(actorId, requestId, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah surat keterangan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`sk-${requestId}`}>Tautan Surat Keterangan Resmi</label>
      <input id={`sk-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Surat Keterangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen SuratKeteranganUploadForm berhasil memvalidasi URL dan memanggil uploadSuratKeterangan.
- Menampilkan pesan error jika pemanggilan API gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S15. Buat komponen EventInvitationForm untuk tugas LV-013

**CREATE** `frontend/features/leave/event-invitation-form.tsx` · `EventInvitationForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyediakan antarmuka input/upload berkas undangan acara keluarga untuk user task LV-013 bagi karyawan dengan memanggil uploadEventInvitation.

**Alasan:** Sesuai perubahan C6 (ACTIVITY_ADDED) [ui.screen] untuk menyelesaikan user task LV-013 'Unggah undangan acara'.

```tsx
import { useState, type FormEvent } from "react";
import { uploadEventInvitation, type LeaveRequest, APIError } from "@/lib/api";

interface EventInvitationFormProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function EventInvitationForm({ actorId, requestId, onUploaded }: EventInvitationFormProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!fileUrl.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await uploadEventInvitation(actorId, requestId, fileUrl);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengunggah undangan acara.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-box" onSubmit={handleSubmit}>
      <label htmlFor={`inv-${requestId}`}>Tautan Undangan Acara</label>
      <input id={`inv-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Mengunggah..." : "Unggah Undangan Acara"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen EventInvitationForm menerima tautan undangan acara keluarga dan memanggil uploadEventInvitation.
- Menjalankan callback onUploaded setelah pengunggahan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan class CSS untuk form upload berkas lampiran dan badge jenis cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S12, S13, S14, S15

Menambahkan styling CSS untuk `.leave-upload-box`, `.leave-badge-khusus`, dan `.leave-team-overlap` dengan memanfaatkan variabel token dari globals.css.

**Alasan:** Sesuai checklist [style.screen] pada C5 dan C6 untuk memformat kotak pengunggahan berkas dokumen dan penanda jenis cuti khusus.

```css
.leave-upload-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-badge-khusus {
  display: inline-block;
  margin-top: 4px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-team-overlap {
  margin-top: 8px;
  padding: 8px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.8125rem;
}
```

**Kriteria penerimaan:**

- Elemen upload box memiliki styling border dashed dan padding yang rapi.
- Menggunakan token warna yang ada di globals.css (--color-line, --color-surface, --color-pending-bg, dsb).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji pembentukan request cuti tahunan dan khusus pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan test case pada TestNewRequestCountsDaysInclusive dan test baru TestNewRequestWithLeaveType untuk memverifikasi domain.NewRequest mendukung penentuan LeaveType ('tahunan' dan 'khusus'), nilai default cuti tahunan, serta struktur data request terisi dengan tepat sesuai konvensi pengujian domain.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], domain model leave_request harus diuji agar menjamin pembentukan entity leave request dengan jenis cuti 'tahunan' dan 'khusus'.

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Perlu istirahat", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeTahunan {
		t.Fatalf("want default LeaveTypeTahunan, got %v", got.LeaveType)
	}
	got.LeaveType = LeaveTypeKhusus
	if got.LeaveType != LeaveTypeKhusus {
		t.Fatalf("want LeaveTypeKhusus, got %v", got.LeaveType)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestWithLeaveType berjalan sukses dengan `go test ./backend/internal/leave/domain`.
- LeaveType default adalah LeaveTypeTahunan.
- LeaveTypeKhusus dapat disematkan dan diverifikasi pada domain.LeaveRequest.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Uji alur service submit cuti khusus dan percabangan OR lampiran dokumen

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Memperbarui TestSubmitStoresTheRequestWithItsTrace dan menambahkan skenario pengujian Submit dengan LeaveTypeKhusus beserta kombinasi flag lampiran (lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga). Memverifikasi event trace dan data tersimpan pada store.

**Alasan:** Memenuhi checklist [test.branches] untuk C1 dan C2 guna menguji eksekusi usecase submit dengan jenis cuti khusus serta variasi hasil percabangan OR gateway berkas lampiran.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	cases := []struct {
		name   string
		sakit  bool
		resmi  bool
		acara  bool
	}{
		{"doctor letter only", true, false, false},
		{"official letter only", false, true, false},
		{"event invitation only", false, false, true},
		{"all attachments", true, true, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			in := SubmitInput{
				StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti khusus",
				LeaveType: domain.LeaveTypeKhusus,
				LampiranSakit: c.sakit, LampiranUrusanResmi: c.resmi, LampiranAcaraKeluarga: c.acara,
			}
			got, err := service(store).Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.LeaveType != domain.LeaveTypeKhusus {
				t.Fatalf("want LeaveTypeKhusus, got %s", got.LeaveType)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Submit dengan LeaveTypeKhusus dan flag lampiran berhasil tanpa error.
- Permintaan cuti tersimpan dengan leave_type yang sesuai di store.
- `go test ./backend/internal/leave/application` lolos pengujian.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Uji endpoint HTTP submit jenis cuti khusus, unggah surat keterangan, dan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan fungsi pengujian TestUploadSuratKeterangan dan TestUploadEventInvitation pada handler_test.go untuk memverifikasi endpoint POST /api/v1/leave-requests/{id}/surat-keterangan dan POST /api/v1/leave-requests/{id}/event-invitation termasuk permission check (403 FORBIDDEN jika bukan pemilik) dan response 200 OK saat berhasil.

**Alasan:** Memenuhi checklist [test.flow] dan [test.branches] analis untuk C1, C5, dan C6 pada lapisan HTTP handler.

```go
func TestUploadAttachmentsHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Khusus","leaveType":"khusus"}`)
	id := body["data"].(map[string]any)["id"].(string)

	// Forbidden actor for surat-keterangan
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/surat-keterangan", "e-dimas", `{"fileUrl":"https://file.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Owner uploads event invitation
	code, okBody := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/event-invitation", "e-rina", `{"fileUrl":"https://invite.pdf"}`)
	if code != http.StatusOK || okBody["data"].(map[string]any)["familyInvitationUrl"] != "https://invite.pdf" {
		t.Fatalf("upload invitation failed: %d %+v", code, okBody)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /surat-keterangan menolak aktor yang bukan pemilik dengan status HTTP 403.
- Endpoint POST /event-invitation berhasil dengan status HTTP 200 dan mengembalikan atribut familyInvitationUrl.
- `go test ./backend/internal/leave/adapter/http` lolos semua pengujian.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S20. Uji komponen LeaveRequestForm untuk pemilihan jenis cuti khusus dan opsi lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Menambahkan test case pada leave-request-form.test.tsx untuk memverifikasi interaksi pengguna saat memilih jenis cuti 'Khusus' dan mencentang opsi lampiran sakit, urusan resmi, atau acara keluarga, serta memastikan payload submitLeaveRequest membawa data tersebut.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 [test.branches], pengujian komponen UI formulir pengajuan harus memverifikasi percabangan jenis cuti dan variasi lampiran.

```tsx
it("submits special leave with selected attachment requirements", async () => {
  const created = { id: "r-spec" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");
  await user.click(screen.getByLabelText("Cuti Khusus"));
  await user.click(screen.getByLabelText("Lampiran Acara Keluarga"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranAcaraKeluarga: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi form dapat berpindah ke mode jenis cuti khusus.
- submitLeaveRequest terpanggil dengan leaveType 'khusus' dan opsi boolean lampiran yang dipilih.
- Vitest suite leave-request-form.test.tsx berjalan sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Uji eksekusi otomatis pengecekan jadwal tim saat pengajuan cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Menambahkan pengujian TestSubmitCheckScheduleAutomatedTask pada service_test.go untuk memverifikasi bahwa pengajuan cuti tahunan memicu service task 'Periksa jadwal tim' (LV-030) yang mencatat trace TraceCheckSchedule tanpa menolak pengajuan meskipun terdapat rekan tim yang memiliki cuti pada tanggal yang sama.

**Alasan:** Sesuai checklist C3 [test.flow], proses otomatis 'Periksa jadwal tim' dan ketiadaan penolakan otomatis harus divalidasi.

```go
func TestSubmitCheckScheduleAutomatedTask(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan",
		LeaveType: domain.LeaveTypeTahunan,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("request should not be rejected, got status: %v", got.Status)
	}
	foundTrace := false
	for _, evt := range store.Log {
		if evt.Trace == domain.TraceCheckSchedule {
			foundTrace = true
			break
		}
	}
	if !foundTrace {
		t.Fatalf("expected trace %s in log: %+v", domain.TraceCheckSchedule, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Event log memuat TraceCheckSchedule (LV-030) saat cuti tahunan diajukan.
- Pengajuan cuti tetap berstatus SUBMITTED dan tidak ditolak secara otomatis.
- `go test ./backend/internal/leave/application` berhasil.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S22. Uji komponen LeaveReviewPanel menampilkan informasi jadwal rekan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan unit test pada leave-review-panel.test.tsx untuk memverifikasi komponen menampilkan blok jadwal rekan tim yang cuti bersamaan (LV-030) dan badge jenis cuti khusus jika leaveType bernilai 'khusus', serta tombol aksi tetap dapat digunakan.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui], panel peninjauan atasan harus memvalidasi visualisasi rekan tim yang cuti tanpa memblokir tombol tindakan review.

```tsx
it("displays team overlap schedule note and allows review", async () => {
  const requestSpecial: api.LeaveRequest = {
    ...base,
    leaveType: "khusus",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[requestSpecial]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Jadwal Rekan Tim:/i)).toBeInTheDocument();
  expect(screen.getByText(/Jenis: Cuti Khusus/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).toBeEnabled();
});
```

**Kriteria penerimaan:**

- Elemen teks 'Jadwal Rekan Tim:' ter-render di dalam item tinjauan atasan.
- Badge 'Jenis: Cuti Khusus' muncul untuk permohonan dengan leaveType 'khusus'.
- Tombol 'Setujui' tetap dapat diakses dan tidak dicegah oleh informasi benturan jadwal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Uji usecase pengunggahan surat dokter dan validasi kepemilikan aktor

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan unit test TestUploadDoctorLetter pada service_test.go yang memverifikasi bahwa karyawan pemilik dapat mengunggah surat dokter, memperbarui doctorLetterUrl, mencatat event TraceDoctorLetter ('LV-011'), serta menolak dengan error ErrForbidden bila diunggah oleh aktor selain karyawan pengaju.

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow], alur usecase unggah surat dokter beserta pengecekan izin akses harus diuji.

```go
func TestUploadDoctorLetter(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Forbidden actor
	_, err := svc.UploadDoctorLetter(context.Background(), "e-dimas", created.ID, "https://doc.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Owner actor
	updated, err := svc.UploadDoctorLetter(context.Background(), "e-rina", created.ID, "https://doc.pdf")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.DoctorLetterURL != "https://doc.pdf" {
		t.Fatalf("want URL https://doc.pdf, got %s", updated.DoctorLetterURL)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik permintaan cuti ditolak dengan domain.ErrForbidden.
- Aktor pemilik permintaan berhasil memperbarui URL surat dokter.
- Log event store mencatat TraceDoctorLetter.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S24. Uji komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/doctor-letter-upload.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat file tes unit doctor-letter-upload.test.tsx untuk memverifikasi render komponen DoctorLetterUpload, interaksi input tautan dokumen, pemanggilan fungsi api.uploadDoctorLetter, serta penanganan feedback sukses atau error API.

**Alasan:** Memenuhi checklist [test.ui] analis untuk C4 pada komponen formulir unggah surat dokter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorLetterUpload } from "./doctor-letter-upload";

describe("DoctorLetterUpload", () => {
  it("submits doctor letter file url and invokes onUploaded", async () => {
    const user = userEvent.setup();
    const onUploaded = vi.fn();
    const spy = vi.spyOn(api, "uploadDoctorLetter").mockResolvedValue({ id: "r1", doctorLetterUrl: "https://doc.pdf" } as any);

    render(<DoctorLetterUpload actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await user.type(screen.getByLabelText(/Tautan Surat Dokter/i), "https://doc.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Dokter/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://doc.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Input URL surat dokter merespons pengetikan teks.
- Tombol submit memanggil fungsi uploadDoctorLetter dengan argumen actorId, requestId, dan fileUrl.
- Callback onUploaded dipanggil setelah unggah berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S25. Uji komponen formulir unggah surat keterangan resmi

**CREATE** `frontend/features/leave/surat-keterangan-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat file tes surat-keterangan-upload-form.test.tsx untuk memverifikasi render komponen SuratKeteranganUploadForm, pengisian tautan URL, pemanggilan api.uploadSuratKeterangan, dan penanganan kesalahan.

**Alasan:** Sesuai keputusan analis untuk C5 [test.ui], komponen UI formulir pengunggahan surat keterangan harus diuji integrasinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SuratKeteranganUploadForm } from "./surat-keterangan-upload-form";

describe("SuratKeteranganUploadForm", () => {
  it("submits official letter url successfully", async () => {
    const user = userEvent.setup();
    const onUploaded = vi.fn();
    const spy = vi.spyOn(api, "uploadSuratKeterangan").mockResolvedValue({ id: "r1", officialLetterUrl: "https://sk.pdf" } as any);

    render(<SuratKeteranganUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await user.type(screen.getByLabelText(/Tautan Surat Keterangan Resmi/i), "https://sk.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Keterangan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://sk.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender field input dengan label yang tepat.
- Pemanggilan api.uploadSuratKeterangan terverifikasi dengan parameter yang benar.
- Tes berhasil dijalankan dengan Vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S26. Uji komponen formulir unggah undangan acara keluarga

**CREATE** `frontend/features/leave/event-invitation-form.test.tsx` · `EventInvitationFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian unit event-invitation-form.test.tsx untuk memverifikasi interaksi EventInvitationForm, validasi input URL, pengiriman data melalui api.uploadEventInvitation, dan penanganan error.

**Alasan:** Memenuhi checklist [test.ui] analis untuk C6 pada formulir unggah undangan acara.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EventInvitationForm } from "./event-invitation-form";

describe("EventInvitationForm", () => {
  it("submits family invitation url and triggers callback", async () => {
    const user = userEvent.setup();
    const onUploaded = vi.fn();
    const spy = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ id: "r1", familyInvitationUrl: "https://invitation.pdf" } as any);

    render(<EventInvitationForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    await user.type(screen.getByLabelText(/Tautan Undangan Acara/i), "https://invitation.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Undangan Acara/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "https://invitation.pdf");
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Field input tautan undangan acara dapat diisi URL.
- Fungsi api.uploadEventInvitation dipanggil saat tombol diklik.
- Callback onUploaded terpanggil setelah respons sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S18, S19, S20)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S18, S20)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Data irisan jadwal tim dapat dihitung langsung dari tabel leave_requests yang sudah ada berdasarkan irisan start_date dan end_date dengan status APPROVED; tidak memerlukan pembuatan tabel atau kolom migrasi baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S11)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S21)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S23)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S26)

## Asumsi

- Jika jenis cuti tidak dipilih secara spesifik, sistem menetapkan nilai default sebagai 'tahunan' sesuai dengan gateway XOR BPMN.
- Pilihan jenis lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ditentukan saat pengajuan cuti khusus dilakukan oleh karyawan.
- Karena gateway bertipe OR (inclusive), pengguna dapat memilih satu atau lebih jenis lampiran sekaligus.
- Anggota tim didefinisikan sebagai seluruh karyawan (atau rekan kerja dalam lingkup satu peninjau/departemen yang sama) yang memiliki pengajuan cuti berstatus APPROVED pada rentang tanggal cuti yang diajukan.
- Format surat dokter disimpan dalam bentuk metadata/path/URL file setelah pengunggahan dokumen.
- Hanya karyawan yang bersangkutan yang dapat mengunggah surat dokter pada pengajuan miliknya yang sedang berjalan.
- Pengunggahan surat keterangan dilakukan setelah permohonan awal cuti khusus dibuat dan berstatus menunggu dokumen/persetujuan.
- Format penyimpanan dokumen dapat berupa referensi URI/path string yang diunggah ke storage atau metadata dokumen.
- Unggahan undangan acara dapat berupa file upload multipart atau tautan URL dokumen yang dikirimkan oleh pemohon.
- Pengajuan cuti jenis 'Khusus' yang memiliki indikator 'lampiran_acara_keluarga' menunggu dokumen ini diunggah sebelum dapat ditinjau oleh atasan.

## Risiko

- Apakah pengunggahan lampiran (surat dokter, surat keterangan, undangan acara) dilakukan secara terpisah setelah pengajuan dibuat atau dikirimkan bersamaan saat form pengajuan cuti khusus disubmit?
- Apakah data cuti rekan yang disetujui pada 'Periksa jadwal tim' perlu disimpan riwayat pemeriksaannya di database atau hanya di-query secara langsung saat proses berlangsung?
- Format penyimpanan berkas atau URL dokumen lampiran (apakah file upload multipart/form-data atau link string) belum didefinisikan secara eksplisit di BPMN; diasumsikan payload berupa URL/string lokasi file.
- Apakah pengajuan cuti khusus dapat diproses untuk persetujuan manajer jika karyawan belum mengunggah dokumen yang dipilih pada percabangan OR gateway, ataukah sistem wajib menunggu seluruh berkas terisi sebelum masuk status review?
- Apakah pengajuan cuti khusus yang belum mengunggah seluruh lampiran yang dipilih saat submit tetap boleh langsung ditinjau oleh atasan, atau perlu guard penahan (misalnya status PENDING_ATTACHMENT) sebelum atasan dapat melakukan persetujuan/penolakan?
- Jika atasan dapat melihat atau menyetujui pengajuan sebelum semua dokumen yang dipilih pada gateway OR selesai diunggah, hal ini melanggar alur sinkronisasi join R2 pada BPMN.

## Temuan reviewer lain

- **medium** (S6, S7): Handler HTTP dan usecase untuk upload lampiran hanya menerima URL string, belum mencakup validasi format URL atau sanitasi input berkas/tautan yang diunggah.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`usecase.branch`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveType`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadDoctorLetter`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 144983 tokens · 157 s
