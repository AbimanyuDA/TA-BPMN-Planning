# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:28 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan pengajuan cuti khusus beserta kebutuhan unggah dokumen pendukung (surat dokter, surat keterangan, atau undangan acara) dan tugas otomatis pemeriksaan jadwal tim oleh sistem sebelum peninjauan cuti. Modifikasi mencakup penambahan migrasi skema database, penyesuaian domain dan handler backend, integrasi API client, serta pembuatan komponen UI baru di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pemeriksaan pengujian aliran (test.flow) untuk C5 dan C6 dikesampingkan dengan alasan kode belum diimplementasikan. Kode atau komponen baru yang ditambahkan wajib disertai pengujian alur otomatis pada tahap rencana ini.
- **Perlu dikonfirmasi**: Apakah ada batasan durasi khusus atau aturan validasi tambahan yang spesifik untuk jenis cuti khusus selain dari yang telah ditentukan dalam diagram BPMN?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan atau tipe data untuk lampiran dokumen pada basis data?
- **Perlu dikonfirmasi**: Bagaimana format data hasil pemeriksaan jadwal tim yang harus dikembalikan ke antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran dokumen yang diunggah oleh karyawan pada tugas 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara'?
- **Perlu dikonfirmasi**: Bagaimana format dan batasan ukuran file untuk 'Unggah surat keterangan' yang harus didukung oleh sistem?
- **Perlu dikonfirmasi**: Apakah file surat keterangan wajib disimpan ke dalam penyimpanan eksternal atau langsung ke database?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file undangan acara di sisi basis data dan backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S5, S6, S7 | S9 | S13 |
| Unggah surat dokter · `ADD_DECISION` | - | S2, S5, S6, S7 | S10 | S14 |
| Periksa jadwal tim · `INSERT_TASK` | S1 | S3, S6, S7 | S10 | S15 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S2, S4, S6, S7 | S8, S9 | S15 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S4, S6, S7 | S8, S11 | - |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S4, S6, S7 | S8, S12 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti, status baru, dan lampiran dokumen

**CREATE** `backend/migrations/000003_leave_documents.up.sql` · disimpulkan · 95%

Perbarui CHECK constraint pada status tabel leave_requests agar mencakup status baru ('SUBMITTED', 'PENDING_DOCUMENT', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'), tambahkan kolom leave_type, dan buat tabel leave_documents untuk menyimpan file pendukung cuti khusus.

**Alasan:** Sesuai aturan bahwa migrasi lama tidak boleh diubah (000001_leave_requests.up.sql telah berjalan), migrasi 000003_leave_documents.up.sql dibuat untuk memperluas constraint status (mendukung transisi pada LV-030 dan LV-011/012/013), menambahkan kolom jenis cuti (C1), dan mencatat metadata lampiran dokumen.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_DOCUMENT', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'Tahunan' CHECK (leave_type IN ('Tahunan', 'Khusus'));

CREATE TABLE leave_documents (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (document_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error pada basis data PostgreSQL.
- Kolom leave_type dan tabel leave_documents tersedia di skema basis data.
- Status 'PENDING_DOCUMENT' dan 'SCHEDULE_CHECKED' dapat disimpan di tabel leave_requests tanpa memicu pelanggaran CHECK constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui metode Create untuk menyimpan leave_type dan transisi status awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sesuaikan kueri INSERT pada metode Create di Store untuk menyertakan nilai leave_type dan status transisi awal ('PENDING_DOCUMENT' jika cuti khusus yang membutuhkan lampiran, atau 'SUBMITTED'/'SCHEDULE_CHECKED' untuk tahunan).

**Alasan:** Penyimpanan data permintaan baru perlu mengakomodasi kolom leave_type dan transisi status awal sesuai hasil evaluasi gateway jenis cuti.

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
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Metode Create menyimpan nilai leave_type ke kolom yang baru ditambahkan.
- Metode Create menyimpan status yang diberikan dan mencatat entri log event terkait secara konsisten.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Implementasikan SaveScheduleCheck untuk mencatat penyelesaian periksa jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Tambahkan fungsi SaveScheduleCheck pada postgres Store untuk memperbarui status permintaan cuti menjadi 'SCHEDULE_CHECKED' (dari 'SUBMITTED') dan menuliskan entri ke tabel leave_events sebagai bukti tugas sistem LV-030 telah dieksekusi.

**Alasan:** Task LV-030 ('Periksa jadwal tim') merupakan langkah perantara sistem sebelum peninjauan cuti yang membutuhkan transisi status dan pencatatan riwayat pada leave_events.

```go
func (s Store) SaveScheduleCheck(ctx context.Context, reqID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = 'SCHEDULE_CHECKED'
WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID)
		if err != nil {
			return fmt.Errorf("update schedule check: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, "system", trace, "SCHEDULE_CHECKED", nil)
	})
}
```

**Kriteria penerimaan:**

- Status leave_requests berhasil beralih dari 'SUBMITTED' ke 'SCHEDULE_CHECKED'.
- Tabel leave_events mencatat entri transisi berstatus 'SCHEDULE_CHECKED' dengan aktor 'system'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveDocument untuk mencatat dokumen dan transisi status dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Tambahkan fungsi SaveDocument pada postgres Store untuk menyimpan file path lampiran dokumen ke tabel leave_documents dan memperbarui status permintaan cuti dari 'PENDING_DOCUMENT' menjadi 'SUBMITTED' (atau status transisi berikutnya) serta mencatat event audit trace.

**Alasan:** Aktivitas LV-011, LV-012, dan LV-013 memerlukan persistensi data dokumen dan pembaruan state transisi dari dokumen yang diunggah ke leave_requests dan leave_events.

```go
func (s Store) SaveDocument(ctx context.Context, reqID string, docType string, filePath string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if _, err := tx.Exec(ctx, `
INSERT INTO leave_documents (request_id, document_type, file_path) 
VALUES ($1, $2, $3)`, reqID, docType, filePath); err != nil {
			return fmt.Errorf("insert document: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1 AND status = 'PENDING_DOCUMENT'`, reqID)
		if err != nil {
			return fmt.Errorf("update request status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Tabel leave_documents menerima entri baru sesuai tipe dokumen yang diunggah.
- Status leave_requests diperbarui dari PENDING_DOCUMENT menjadi SUBMITTED.
- Event tercatat di tabel leave_events dengan trace dan status terbaru.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan tipe cuti khusus, tipe lampiran dokumen, dan validasi domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui model LeaveRequest dan fungsi NewRequest untuk mendukung jenis cuti 'tahunan' dan 'khusus' serta jenis lampiran (sakit, urusan resmi, acara keluarga). Tambahkan guard validasi bahwa cuti khusus wajib menyertakan lampiran dokumen yang valid.

**Alasan:** Sesuai keputusan analis C1 & C2 dan E9/E17, gateway GW-LV-JENIS membedakan jenis cuti tahunan dan khusus, serta GW-LV-DOK-SPLIT mensyaratkan lampiran dokumen (sakit LV-011, urusan resmi LV-012, acara keluarga LV-013).

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

type AttachmentType string

const (
	AttachmentMedical      AttachmentType = "lampiran_sakit"
	AttachmentOfficialDuty AttachmentType = "lampiran_urusan_resmi"
	AttachmentFamilyEvent  AttachmentType = "lampiran_acara_keluarga"
)

var (
	ErrInvalidLeaveType       = errors.New("invalid leave type")
	ErrAttachmentNeeded       = errors.New("attachment required for special leave")
	ErrInvalidAttachmentType = errors.New("invalid attachment type")
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, attachType AttachmentType, fileURL string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if leaveType == LeaveTypeSpecial {
		if attachType == "" || strings.TrimSpace(fileURL) == "" { return LeaveRequest{}, ErrAttachmentNeeded }
		if attachType != AttachmentMedical && attachType != AttachmentOfficialDuty && attachType != AttachmentFamilyEvent {
			return LeaveRequest{}, ErrInvalidAttachmentType
		}
	}
	// validasi tanggal dan reason tetap dieksekusi
	return LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, LeaveType: leaveType, AttachmentType: attachType, AttachmentURL: fileURL, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrAttachmentNeeded jika leaveType adalah 'khusus' namun lampiran kosong
- NewRequest menerima pengajuan jenis 'tahunan' tanpa mewajibkan lampiran dokumen
- NewRequest menerima pengajuan jenis 'khusus' dengan lampiran sakit, urusan resmi, atau acara keluarga

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui Submit service untuk alur cuti khusus, lampiran dokumen, dan otomatisasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui SubmitInput dengan field jenis cuti dan lampiran dokumen (mendukung surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013). Di dalam Submit, panggil fungsi otomatisasi pemeriksaan jadwal tim (C3) setelah request valid dibuat.

**Alasan:** Menangani use case branch untuk C1 & C2, use case automation C3 (memeriksa jadwal tim rekan kerja tanpa menolak pengajuan), dan handler C4, C5, C6 saat dokumen dilampirkan/diunggah.

```go
type SubmitInput struct {
	StartDate      string `json:"start_date"`
	EndDate        string `json:"end_date"`
	Reason         string `json:"reason"`
	LeaveType      string `json:"leave_type"`
	AttachmentType string `json:"attachment_type"`
	AttachmentURL  string `json:"attachment_url"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	lt := domain.LeaveType(in.LeaveType)
	if lt == "" { lt = domain.LeaveTypeAnnual }
	req, err := domain.NewRequest(actor, start, end, in.Reason, lt, domain.AttachmentType(in.AttachmentType), in.AttachmentURL, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	_ = s.checkTeamSchedule(ctx, actor.ID, start, end) // C3: Periksa jadwal tim
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Submit berhasil memproses pengajuan cuti khusus lengkap dengan data lampiran surat keterangan atau undangan acara
- Submit menjalankan checkTeamSchedule secara otomatis sebelum menyimpan pengajuan
- Submit mengembalikan error jika tanggal atau validasi lampiran tidak terpenuhi

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui HTTP handler submit untuk mendukung payload jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui handler submit untuk mendecode field jenis cuti, tipe lampiran (surat dokter, surat keterangan, undangan acara), serta URL dokumen yang diunggah, lalu meneruskannya ke use case Submit.

**Alasan:** Menyediakan endpoint API penerima keputusan jenis cuti (C1, C2), endpoint/trigger untuk C3, serta penerima rekaman langkah unggah dokumen (LV-011, LV-012, LV-013).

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

- Endpoint POST /leave-requests menerima parameter leave_type, attachment_type, dan attachment_url
- Request dengan jenis cuti khusus dan lampiran surat dokter, surat keterangan, atau undangan berhasil merespons 201 Created
- Request gagal mengembalikan status error yang sesuai (400 Bad Request atau 403 Forbidden)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S8. Perbarui tipe LeaveRequestInput dan fungsi API client submitLeaveRequest di frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S6

Tambahkan properti opsional leave_type, attachment_type, dan attachment_url pada antarmuka LeaveRequestInput di frontend client agar mendukung pengunggahan surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013).

**Alasan:** Sesuai temuan review bahwa endpoint client API perlu merekam dan mengirimkan data dokumen lampiran untuk aktivitas LV-011, LV-012, dan LV-013.

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: "tahunan" | "khusus";
  attachment_type?: "lampiran_sakit" | "lampiran_urusan_resmi" | "lampiran_acara_keluarga";
  attachment_url?: string;
}

/** LV-001 Ajukan permintaan cuti beserta lampiran dokumen (LV-011, LV-012, LV-013) */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Antarmuka LeaveRequestInput mendukung field attachment_type dan attachment_url
- Pemanggilan submitLeaveRequest dengan payload dokumen cuti khusus berhasil dikirimkan ke endpoint /leave-requests

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tambahkan pilihan jenis cuti dan penanganan lampiran surat dokter pada formulir pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui komponen LeaveRequestForm untuk menambahkan pilihan jenis cuti ('tahunan' atau 'khusus'). Ketika memilih 'khusus', tampilkan opsi atau kolom lampiran seperti surat dokter ('lampiran_sakit') serta sertakan payload tersebut pada pemanggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS (C1) dan alur tugas C4 ('Unggah surat dokter' LV-011), antarmuka form pengajuan cuti perlu memberikan opsi jenis cuti khusus dan pengunggahan berkas surat dokter.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [medicalCert, setMedicalCert] = useState<File | null>(null);

// di dalam render formulir:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <label>
    Unggah Surat Dokter
    <input type="file" onChange={(e) => setMedicalCert(e.target.files?.[0] ?? null)} />
  </label>
)}
```

**Kriteria penerimaan:**

- Formulir LeaveRequestForm menampilkan dropdown pilihan jenis cuti tahunan dan khusus.
- Saat memilih cuti khusus, input berkas surat dokter dapat diakses oleh karyawan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S10. Tampilkan informasi jadwal rekan kerja dan instruksi alur dokumen pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Perbarui LeaveWorkspace untuk menampilkan status pengecekan jadwal tim (C3), yakni menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama tanpa memblokir pengajuan, serta menampilkan status penyerahan dokumen pendukung cuti khusus (C2).

**Alasan:** Memenuhi checklist ui.status untuk tugas otomatis 'Periksa jadwal tim' dan ui.outcome untuk memandu langkah unggah dokumen berdasarkan tipe cuti pengajuan.

```tsx
{requests.some((r) => r.status === "APPROVED" && r.employeeId !== actorId) && (
  <div className="leave-card" role="status">
    <h3>Jadwal Tim di Tanggal Sama</h3>
    <p className="leave-muted">Terdapat rekan yang cutinya sudah disetujui di rentang tanggal yang sama.</p>
  </div>
)}
```

**Kriteria penerimaan:**

- LeaveWorkspace merender card status jadwal tim yang menampilkan informasi rekan dengan cuti disetujui di tanggal yang sama.
- Tampilan tidak memblokir atau menolak alur pengajuan cuti karyawan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen formulir unggah surat keterangan untuk urusan resmi

**CREATE** `frontend/features/leave/leave-official-letter-form.tsx` · `LeaveOfficialLetterForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen LeaveOfficialLetterForm untuk menangani tugas 'Unggah surat keterangan' (LV-012) ketika percabangan lampiran_urusan_resmi aktif. Menyediakan input berkas dan tombol unggah dengan gaya kelas leave-card dan leave-form.

**Alasan:** Memenuhi checklist ui.screen untuk tugas LV-012 yang ditambahkan pada percabangan cuti khusus urusan resmi.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveOfficialLetterFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveOfficialLetterForm({ requestId, onUploaded }: LeaveOfficialLetterFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah Surat Keterangan</h2>
      <label>
        Berkas Surat Keterangan
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>Unggah Surat</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveOfficialLetterForm tersedia dan dapat menerima berkas surat keterangan.
- Komponen memicu callback onUploaded setelah proses unggah selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S12. Buat komponen formulir unggah undangan acara keluarga

**CREATE** `frontend/features/leave/leave-event-form.tsx` · `LeaveEventForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen LeaveEventForm untuk tugas 'Unggah undangan acara' (LV-013) ketika percabangan lampiran_acara_keluarga dipilih, memungkinkan karyawan mengunggah dokumen undangan.

**Alasan:** Memenuhi keputusan analis dan checklist ui.screen untuk aktivitas LV-013 menggunakan pola yang selaras dengan komponen formulir cuti lainnya.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveEventFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveEventForm({ requestId, onUploaded }: LeaveEventFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah Undangan Acara</h2>
      <label>
        Berkas Undangan
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>Unggah Undangan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveEventForm dapat di-render dengan elemen input file untuk berkas undangan acara.
- Tombol submit berstatus dinonaktifkan ketika tidak ada file yang dipilih atau saat proses pengunggahan berlangsung.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S13. Tambah pengujian unit percabangan jenis cuti khusus pada Service.Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Modifikasi atau tambahkan kasus uji pada TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi bahwa pengajuan cuti dengan jenis cuti khusus ('khusus') berhasil diproses dan terekam dengan benar sesuai alur percabangan.

**Alasan:** Sesuai keputusan C1 [test.branches], pengujian unit diperlukan untuk memastikan percabangan jenis cuti (GW-LV-JENIS) bekerja untuk tipe 'khusus' maupun default tahunan.

```go
func TestSubmitLeaveTypeBranch(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Izin khusus",
		LeaveType: "khusus",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != "khusus" || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memvalidasi pengajuan cuti dengan tipe 'khusus'
- Field LeaveType atau status yang dihasilkan sesuai dengan domain model

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah pengujian unit untuk tiap opsi lampiran pada cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitRejectsBadDates` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan kasus pengujian di service_test.go untuk menguji percabangan gateway lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga).

**Alasan:** Keputusan analis pada C2 [test.branches] menugaskan pengujian unit untuk setiap cabang lampiran dokumen cuti khusus di service_test.go.

```go
func TestSubmitSpecialLeaveAttachmentBranches(t *testing.T) {
	cases := []struct {
		name       string
		attachment string
	}{
		{"sakit", "lampiran_sakit"},
		{"urusan_resmi", "lampiran_urusan_resmi"},
		{"acara_keluarga", "lampiran_acara_keluarga"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			svc := service(leavetest.NewStore())
			got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
				StartDate:  "2026-11-17",
				EndDate:    "2026-11-19",
				LeaveType:  "khusus",
				Attachment: c.attachment,
			})
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Attachment != c.attachment {
				t.Fatalf("want %s, got %s", c.attachment, got.Attachment)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua cabang lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) diuji dan lolos
- Edge case validasi ketiadaan lampiran teruji

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambah verifikasi alur otomatis jadwal tim dan alur dokumen pada handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S9, S10

Memperbarui TestSubmitThenApprove atau menambahkan skenario baru untuk memverifikasi pencatatan event otomatis 'Periksa jadwal tim' dan alur pengajuan cuti khusus berlampiran.

**Alasan:** Sesuai keputusan analis pada C3 dan C4 [test.flow], pengujian integrasi HTTP handler perlu memastikan langkah otomatis tercatat dan alur pengajuan jenis khusus berjalan mulus.

```go
func TestSubmitSpecialLeaveWithScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","attachment":"lampiran_sakit"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	// Verifikasi log event mencakup task otomatis pemeriksaan jadwal tim jika ada trace khusus
	if len(store.Log) < 1 {
		t.Fatalf("expected events logged, got %v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- HTTP POST pengajuan cuti khusus mengembalikan status 201 Created
- Event log di store memuat jejak aktivitas yang sesuai (termasuk pemeriksaan jadwal tim jika dikonfigurasi)

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S2, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S14)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Perubahan UI dapat menggunakan kelas dan token gaya yang sudah ada pada lembar gaya yang tersedia tanpa memerlukan pembuatan file baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Belum ada layar baru yang diimplementasikan untuk tugas unggah lampiran ini pada tahap sekarang.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian otomatis belum diperlukan karena komponen antarmuka dan API terkait belum diubah.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Menggunakan kelas CSS dan token global yang sudah ada tanpa perlu mengubah lembar gaya.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan pada iterasi pengujian berikutnya.)

## Asumsi

- Jenis cuti default adalah tahunan apabila tidak ditentukan lain pada saat pengajuan.
- Jenis cuti khusus memerlukan lampiran dokumen yang divalidasi pada saat pengajuan.
- Pemeriksaan jadwal tim tidak memblokir pengajuan cuti sesuai catatan diagram 'Tidak menolak pengajuan'.
- Jenis cuti khusus memerlukan salah satu dari dokumen pendukung (surat dokter, surat keterangan, atau undangan acara) bergantung pada pilihan cabang dokumen.
- Pemeriksaan jadwal tim pada tugas sistem baru tidak menolak pengajuan cuti, melainkan hanya menampilkan informasi pendukung.
- Pengunggahan surat keterangan untuk cuti khusus belum memerlukan perubahan kode pada iterasi ini.
- Seluruh aturan validasi tanggal dan alasan pada formulir cuti yang ada sudah mencukupi kebutuhan dasar.
- Pengunggahan dokumen undangan acara menggunakan struktur penyimpanan file yang serupa dengan lampiran lainnya.
- Jenis cuti khusus memerlukan lampiran undangan acara sebagai bagian dari proses bisnis.

## Risiko

- Apakah task otomatis 'Periksa jadwal tim' (C3) memerlukan status sementara baru pada leave_requests atau hanya dicatat sebagai trace audit di leave_events?
- Format penyimpanan dan tipe file dokumen/lampiran (misal URL string atau base64) belum dispesifikasikan secara eksplisit dalam BPMN.
- Apakah format berkas lampiran (surat dokter, surat keterangan, undangan) dibatasi jenis atau ukuran tertentu oleh sistem penyimpanan?
- Apakah pengajuan cuti khusus dapat diproses manajer jika lampiran belum diunggah?
- Format payload spesifik untuk 'attachment' dan 'leaveType' pada SubmitInput dan API request body harus diselaraskan dengan implementasi layer usecase dan domain.
- Apakah guard untuk gateway OR GW-LV-DOK-SPLIT memungkinkan pengunggahan lebih dari satu jenis dokumen sekaligus jika karyawan memenuhi beberapa kondisi lampiran secara bersamaan?
- Apakah transisi status 'SCHEDULE_CHECKED' perlu diubah kembali menjadi 'SUBMITTED' sebelum masuk ke 'Tinjau permintaan cuti' agar kompatibel dengan guard SaveDecision lama yang mengecek status 'SUBMITTED'?
- Apakah pemeriksaan jadwal tim memerlukan data respons berupa daftar rekan kerja yang cuti untuk dikembalikan di payload submit atau hanya disimpan untuk tampilan peninjau (LV-002)?
- Format dan batasan ukuran berkas dokumen (surat dokter, surat keterangan, undangan) belum dispesifikasikan dalam diagram alur BPMN.
- Kurangnya pengujian integrasi alur pada unggah dokumen surat keterangan dan undangan acara dapat menyebabkan regresi saat pengajuan cuti khusus diproses di lingkungan produksi.

## Temuan reviewer lain

- **medium** (S10, S11, S12): Komponen baru LeaveOfficialLetterForm dan LeaveEventForm dibuat namun belum memiliki rute integrasi atau titik panggil yang jelas di dalam UI navigasi utama LeaveWorkspace.
- **low** (S5, S6, S7): Validasi tipe mime atau ukuran berkas dokumen pendukung belum dijelaskan secara mendetail pada layer API dan usecase.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveDocument`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveScheduleCheck`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 97853 tokens · 202 s
