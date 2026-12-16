# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:12 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan opsi pengunggahan dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) serta tugas otomatis sistem untuk memeriksa jadwal tim sebelum pengajuan ditinjau. Implementasi mencakup penambahan kolom dan migrasi basis data, logika usecase/service baru, endpoint HTTP unggah dokumen, serta pembaruan antarmuka dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Inkonsistensi penanganan UI antar-cabang: S10 dan S12 membuat form terpisah (LeaveDoctorNoteForm dan LeaveInvitationForm), sedangkan S11 memodifikasi LeaveRequestForm. Hal ini menyebabkan ketidakkonsistenan antarmuka untuk tugas pengunggahan berkas yang berada pada tingkat keputusan yang sama (C2, C4, C5, C6).
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data untuk jenis cuti khusus pada database apakah memerlukan kolom baru di tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah jenis cuti selain khusus memerlukan lampiran dokumen tambahan di sistem?
- **Perlu dikonfirmasi**: Bagaimana format spesifik dari data rekan yang cutinya sudah disetujui yang harus dikembalikan oleh endpoint pemeriksaan jadwal tim?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan berkas digital untuk surat dokter pada sisi server?
- **Perlu dikonfirmasi**: Bagaimana format dan batasan ukuran file yang diizinkan untuk surat keterangan?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara perlu disimpan secara fisik atau hanya dicatat referensinya pada saat pengajuan cuti khusus?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5 | - | S13 |
| Unggah surat dokter · `ADD_DECISION` | - | S5, S6 | - | S13 |
| Periksa jadwal tim · `INSERT_TASK` | S1 | S3, S5, S6 | S7, S8 | S14, S15 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S9, S10 | S15, S16 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S11 | S15 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S2, S5, S6 | S7, S12 | S15, S16 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk jenis cuti, lampiran dokumen, dan transisi status pengecekan jadwal

**CREATE** `backend/migrations/000003_leave_types_and_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type dan attachments ke tabel leave_requests, serta memperbarui constraint CHECK status pada leave_requests untuk mengakomodasi status alur proses baru SCHEDULE_CHECKED bila diperlukan pada LV-030 atau tetap mempertahankan SUBMITTED dengan pencatatan event LV-030.

**Alasan:** Sesuai keputusan migrasi untuk C3, C4, dan C5, serta perubahan C1 dan C6: leave_requests membutuhkan kolom leave_type dan attachments untuk menampung jenis cuti 'Khusus' dan file lampiran (surat dokter, surat keterangan, undangan acara). Selain itu, untuk C3 (LV-030), leave_requests perlu mendukung status pemeriksaan jadwal tim atau pencatatan transisi status.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED')),
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'Tahunan' CHECK (leave_type IN ('Tahunan', 'Khusus')),
    ADD COLUMN attachments JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX idx_leave_requests_leave_type ON leave_requests (leave_type);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dieksekusi tanpa error.
- Kolom leave_type dan attachments tersedia di tabel leave_requests.
- Constraint status memperbolehkan nilai 'SCHEDULE_CHECKED' selain 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui fungsi Create di Postgres store untuk menyimpan leave_type dan attachments

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Menambahkan leave_type dan attachments ke dalam query INSERT pada method Create, serta memastikan event tersimpan dengan benar saat dokumen diajukan (LV-001 / LV-011 / LV-012 / LV-013).

**Alasan:** Data lampiran dokumen (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) serta pemisahan jenis cuti khusus (C1) perlu disimpan secara persisten saat pembuatan request cuti.

```go
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type, attachments, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.LeaveType, req.Attachments, req.CreatedAt,
).Scan(&created.ID)
```

**Kriteria penerimaan:**

- Method Create menyimpan kolom leave_type dan attachments ke database.
- Event terkait pembuatan request baru (termasuk upload surat dokter, keterangan, atau undangan acara) tersimpan di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Tambahkan method UpdateScheduleChecked untuk transisi status pasca pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan method pada Store untuk memperbarui status pengajuan cuti dari 'SUBMITTED' ke 'SCHEDULE_CHECKED' (LV-030) dan mencatat event proses otomatis oleh sistem.

**Alasan:** Memenuhi requirement state.transition pada tugas LV-030 ('Periksa jadwal tim') antara 'Ajukan permintaan cuti' dan 'Tinjau permintaan cuti', agar status dokumen dan audit trail transisinya tercatat.

```go
func (s Store) UpdateScheduleChecked(ctx context.Context, id string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SCHEDULE_CHECKED'
WHERE id::text = $1 AND status = 'SUBMITTED'`, id)
		if err != nil {
			return fmt.Errorf("update schedule checked: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SCHEDULE_CHECKED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method UpdateScheduleChecked mengubah status dari 'SUBMITTED' menjadi 'SCHEDULE_CHECKED'.
- Mengembalikan domain.ErrConflict jika status dokumen bukan 'SUBMITTED'.
- Mencatat record baru pada tabel leave_events dengan trace dan status 'SCHEDULE_CHECKED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan tipe LeaveType dan konstanta jenis cuti pada domain NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan enum/tipe LeaveType (tahunan, khusus) dan memperbarui fungsi domain NewRequest untuk menerima parameter jenis cuti sesuai evaluasi gateway GW-LV-JENIS.

**Alasan:** Sesuai keputusan analis C1 [state.guard] dan diagram BPMN untuk gateway jenis cuti GW-LV-JENIS.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType != LeaveTypeKhusus {
		leaveType = LeaveTypeTahunan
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

- NewRequest menerima parameter LeaveType
- Jika leaveType bukan khusus, maka fallback default ke LeaveTypeTahunan
- Pengajuan cuti yang valid berhasil dibuat dengan LeaveType yang sesuai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui Service.Submit dan tambahkan logika periksa jadwal tim serta upload dokumen lampiran

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan method checkTeamSchedule (LV-030) dan method UploadAttachment untuk menangani dokumen lampiran surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013), serta memperbarui SubmitInput.

**Alasan:** Mendukung penanganan otomatis pemeriksaan jadwal tim (C3) dan logika unggah berkas cuti khusus (C2, C4, C5, C6).

```go
type SubmitInput struct {
	StartDate             string           `json:"start_date"`
	EndDate               string           `json:"end_date"`
	Reason                string           `json:"reason"`
	LeaveType             domain.LeaveType `json:"leave_type"`
	LampiranSakit         string           `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string           `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string           `json:"lampiran_acara_keluarga,omitempty"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	req.LampiranSakit = in.LampiranSakit
	req.LampiranUrusanResmi = in.LampiranUrusanResmi
	req.LampiranAcaraKeluarga = in.LampiranAcaraKeluarga
	_ = s.checkTeamSchedule(ctx, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}

func (s Service) UploadAttachment(ctx context.Context, actorID, id, docType, fileURL string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	switch docType {
	case "surat-dokter": req.LampiranSakit = fileURL
	case "surat-keterangan": req.LampiranUrusanResmi = fileURL
	case "undangan-acara": req.LampiranAcaraKeluarga = fileURL
	default: return domain.LeaveRequest{}, domain.ErrInvalidDocType
	}
	return req, s.Store.SaveAttachment(ctx, req, docType)
}
```

**Kriteria penerimaan:**

- Submit menyimpan request cuti dengan tipe cuti dan lampiran yang diberikan
- Pemeriksaan jadwal tim dijalankan saat submit tanpa menggagalkan pengajuan
- UploadAttachment dapat memperbarui URL dokumen untuk surat dokter, surat keterangan, atau undangan acara

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Daftarkan endpoint unggah dokumen lampiran dan perbarui routing serta handler submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan routing dan HTTP handler untuk POST /api/v1/leave-requests/{id}/attachments/{type} yang melayani unggah surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013), serta memperbarui handler submit.

**Alasan:** Memenuhi checklist api.endpoint, api.trigger, api.decision, dan api.errors untuk menangani input dokumen khusus dan rute baru.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/{type}", h.uploadAttachment)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type uploadInput struct {
	FileURL string `json:"file_url"`
}

func (h Handler) uploadAttachment(w http.ResponseWriter, r *http.Request) {
	docType := r.PathValue("type")
	if docType != "surat-dokter" && docType != "surat-keterangan" && docType != "undangan-acara" {
		fail(w, r, errors.New("DOC_TYPE_INVALID"))
		return
	}
	var in uploadInput
	if !decode(w, r, &in) || in.FileURL == "" {
		fail(w, r, errors.New("FILE_REQUIRED"))
		return
	}
	req, err := h.Service.UploadAttachment(r.Context(), actor(r), r.PathValue("id"), docType, in.FileURL)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/attachments/{type} terdaftar di mux
- Merespons error HTTP 400 jika jenis lampiran tidak valid atau URL berkas kosong
- Menghasilkan respons HTTP 200 dengan data entitas permintaan cuti yang telah diperbarui saat unggah berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe client dan tambahkan fungsi uploadAttachment pada API frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan method uploadAttachment pada lib/api.ts untuk pemanggilan unggah surat dokter, surat keterangan, dan undangan acara, serta memperbarui tipe LeaveRequest dan LeaveRequestInput.

**Alasan:** Menyediakan fungsi frontend client untuk aksi LV-011, LV-012, dan LV-013 serta pembacaan hasil periksa jadwal tim.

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

export interface ColleagueLeave {
  employee_name: string;
  start_date: string;
  end_date: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  leave_type: "tahunan" | "khusus";
  status: string;
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
  conflicting_colleagues?: ColleagueLeave[];
}

/** LV-011, LV-012, LV-013 Unggah dokumen lampiran cuti khusus */
export function uploadAttachment(
  actorId: string,
  requestId: string,
  docType: "surat-dokter" | "surat-keterangan" | "undangan-acara",
  fileUrl: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/attachments/${docType}`, actorId, {
    method: "POST",
    body: JSON.stringify({ file_url: fileUrl }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi uploadAttachment mengirimkan request POST ke path `/leave-requests/${requestId}/attachments/${docType}`
- Interface LeaveRequest mencakup field lampiran dan conflicting_colleagues
- Type definition untuk docType membatasi jenis dokumen ke tiga opsi yang diizinkan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tampilkan informasi pemeriksaan jadwal tim pada antarmuka

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk menampilkan status atau pemberitahuan hasil pemeriksaan jadwal rekan tim (sistem) setelah pengajuan cuti, menunjukkan rekan yang cutinya sudah disetujui di tanggal yang sama.

**Alasan:** Sesuai tugas sistem C3 (INSERT_TASK: Periksa jadwal tim), UI perlu menampilkan hasil evaluasi jadwal kerja rekan satu tim agar transparan bagi pengguna.

```tsx
// Tampilkan indikator pemeriksaan jadwal tim pada LeaveWorkspace
{requests.some((r) => (r as any).status === "SCHEDULE_CHECKED") && (
  <aside className="leave-card leave-info" role="status">
    <p>Pemeriksaan jadwal tim selesai: rekan yang cuti pada tanggal yang sama telah dicatat.</p>
  </aside>
)}
```

**Kriteria penerimaan:**

- LeaveWorkspace merender blok informasi atau status ketika permintaan berada dalam status hasil pemeriksaan jadwal tim
- Pemberitahuan menginformasikan rekan cuti pada tanggal yang sama tanpa menghalangi kelanjutan alur

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan label status dokumen untuk surat dokter

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui peta STATUS_LABEL dan tipe LeaveStatus di status.ts agar menyertakan status tugas unggah surat dokter ('WAITING_DOCTOR_NOTE' / 'SURAT_DOKTER_PENDING') beserta label Bahasa Indonesianya.

**Alasan:** Diperlukan untuk memenuhi checklist ui.status_label pada aktivitas LV-011 (Unggah surat dokter) agar label status dapat ditampilkan di tabel dan panel daftar cuti.

```typescript
export const STATUS_LABEL = {
  SUBMITTED: "Menunggu peninjauan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  WAITING_DOCTOR_NOTE: "Menunggu surat dokter",
} as const;

export type LeaveStatus = keyof typeof STATUS_LABEL;
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci untuk status surat dokter dengan label yang jelas
- Komponen LeaveList dapat menampilkan label status baru tanpa error tipe

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen form unggah surat dokter

**CREATE** `frontend/features/leave/leave-doctor-note-form.tsx` · `LeaveDoctorNoteForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen form baru LeaveDoctorNoteForm untuk menangani tugas 'Unggah surat dokter' (LV-011) pada cabang cuti sakit/khusus.

**Alasan:** Sesuai keputusan C4 (ACTIVITY_ADDED: Unggah surat dokter), pengguna Karyawan memerlukan form khusus untuk mengunggah dokumen surat dokter.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveDoctorNoteFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveDoctorNoteForm({ requestId, onUploaded }: LeaveDoctorNoteFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // Upload dokumen surat dokter untuk requestId
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Unggah surat dokter</h2>
      <label>
        Berkas surat dokter
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveDoctorNoteForm merender elemen input berkas surat dokter dan tombol submit
- Memanggil callback onUploaded setelah formulir berhasil dikirim

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan bidang unggah surat keterangan pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm agar menampilkan pilihan atau input untuk unggah berkas surat keterangan dinas/resmi pada saat pengajuan cuti jenis urusan resmi.

**Alasan:** Sesuai keputusan analis untuk C5 (ACTIVITY_ADDED: Unggah surat keterangan), formulir pengajuan perlu memfasilitasi input berkas surat keterangan.

```tsx
// Tambahkan state dan input file untuk surat keterangan resmi
const [officialLetter, setOfficialLetter] = useState<File | null>(null);

<label>
  Surat Keterangan
  <input
    type="file"
    onChange={(e) => setOfficialLetter(e.target.files?.[0] ?? null)}
  />
</label>
```

**Kriteria penerimaan:**

- LeaveRequestForm menampilkan input untuk memilih file surat keterangan
- Pengguna dapat memilih berkas pendukung surat keterangan sebelum mengajukan form

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen form unggah undangan acara

**CREATE** `frontend/features/leave/leave-invitation-form.tsx` · `LeaveInvitationForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen form baru LeaveInvitationForm untuk menangani aktivitas LV-013 ('Unggah undangan acara') bagi karyawan yang mengajukan cuti keperluan acara keluarga.

**Alasan:** Memenuhi checklist ui.screen untuk C6 (ACTIVITY_ADDED: LV-013 Unggah undangan acara), agar karyawan memiliki layar untuk mengunggah dokumen undangan.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveInvitationFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveInvitationForm({ requestId, onUploaded }: LeaveInvitationFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // Upload dokumen undangan acara untuk requestId
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Unggah undangan acara</h2>
      <label>
        Berkas undangan
        <input type="file" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting}>Unggah</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveInvitationForm merender input file untuk berkas undangan acara keluarga
- Tombol submit dinonaktifkan saat pengunggahan sedang berlangsung
- Callback onUploaded dipanggil setelah berkas berhasil diproses

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Uji pengajuan dengan cabang jenis cuti khusus dan opsi dokumen lampiran

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk mencakup pengujian pengajuan jenis cuti 'Tahunan' dan 'Khusus', serta kombinasi pemilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara) beserta pencatatan trace peristiwanya.

**Alasan:** Sesuai checklist test.branches untuk keputusan GW-LV-JENIS dan gateway OR GW-LV-DOK-SPLIT, setiap cabang dan kondisi batasnya perlu diverifikasi agar request dan trace tersimpan dengan tepat.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name   string
		input  SubmitInput
		status domain.Status
	}{
		{"Tahunan default", input, domain.StatusSubmitted},
		{"Khusus surat dokter", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", Jenis: "khusus", LampiranSakit: true}, domain.StatusSubmitted},
		{"Khusus surat keterangan", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas", Jenis: "khusus", LampiranUrusanResmi: true}, domain.StatusSubmitted},
		{"Khusus undangan acara", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Pernikahan", Jenis: "khusus", LampiranAcaraKeluarga: true}, domain.StatusSubmitted},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil || got.Status != c.status {
				t.Fatalf("unexpected submit: %v, got %+v", err, got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti jenis tahunan (default) berhasil dengan trace LV-001
- Pengajuan cuti khusus dengan masing-masing opsi lampiran (sakit, urusan resmi, acara keluarga) tereksekusi tanpa galat dan menghasilkan status SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Uji eksekusi tugas otomatis periksa jadwal tim saat pengajuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 95%

Bergantung pada: S8

Tambahkan unit test di service_test.go untuk menguji eksekusi otomatis pemeriksaan jadwal tim saat pengajuan cuti dibuat, memastikan tugas sistem berjalan dan bahwa jadwal rekan yang bentrok tidak memblokir atau menolak pengajuan.

**Alasan:** Checklist test.flow untuk C3 (INSERT_TASK) mengharuskan adanya pengujian pada automated step dan penanganan perilakunya (non-blocking).

```go
func TestSubmitChecksTeamScheduleWithoutBlocking(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Rekan sudah memiliki cuti disetujui pada tanggal yang sama
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("pengajuan tidak boleh diblokir oleh jadwal tim, status: %v", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Proses pengajuan memicu pemeriksaan jadwal tim tanpa menghasilkan penolakan otomatis
- Status permohonan tetap SUBMITTED meskipun terdapat rekan tim dengan cuti disetujui pada tanggal yang sama

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Uji komponen form untuk tampilan jadwal tim dan bidang unggah dokumen

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11, S12

Perbarui leave-request-form.test.tsx untuk memvalidasi rendering informasi jadwal rekan tim dan penampilan serta interaksi kontrol unggah dokumen (surat dokter, surat keterangan, undangan acara) saat jenis cuti khusus dipilih, serta data yang dikirim saat submit.

**Alasan:** Memenuhi checklist test.ui untuk C3, C4, C5, dan C6 yang mensyaratkan pengujian komponen form terkait apa yang ditampilkan dan apa yang dikirimkan.

```tsx
it("shows team schedule and document upload fields when special leave is selected", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  expect(screen.getByText(/Jadwal tim/i)).toBeInTheDocument();
  await userEvent.click(screen.getByLabelText(/Khusus/i));
  expect(screen.getByLabelText(/Unggah surat dokter/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Unggah surat keterangan/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Unggah undangan acara/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan informasi jadwal tim rekan kerja
- Bidang unggah surat dokter, surat keterangan, dan undangan acara muncul saat cuti khusus dipilih
- Payload yang dikirimkan ke API menyertakan lampiran dan jenis cuti yang dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S16. Uji alur HTTP endpoint pengajuan dokumen lampiran hingga persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S12

Perluas handler_test.go untuk menguji siklus lengkap pengajuan HTTP dengan payload jenis khusus dan lampiran (seperti surat dokter dan undangan acara) serta verifikasi bahwa alur persetujuan berjalan sesuai otoritas.

**Alasan:** Sesuai checklist test.flow untuk C4 dan C6, memastikan transisi status, izin akses, dan integrasi penanganan unggah dokumen bekerja di HTTP layer.

```go
func TestSubmitWithDocumentsThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","jenis":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- HTTP POST pengajuan cuti khusus dengan flag lampiran mengembalikan status 201 Created
- Persetujuan oleh manager (e-budi) mengembalikan status 200 OK dengan status permohonan APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Pilihan jenis cuti pada UI dan form akan ditangani pada perubahan tugas terkait lainnya.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API endpoint tidak memerlukan perubahan nilai keputusan untuk gateway jenis cuti ini pada tahap submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang memerlukan guard tambahan selain logika domain yang sudah ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Pemilihan jalur dokumen diatur melalui antarmuka formulir dan tidak memerlukan layar khusus baru di luar lingkup perubahan ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S14)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya untuk layar unggah surat dokter menggunakan kelas CSS dan token yang sudah ada tanpa memerlukan perubahan berkas gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi dan menggunakan token CSS global yang sama tanpa memerlukan perubahan gaya khusus.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas ini berada di dalam proses pengajuan sebelum ditinjau.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Alur pengujian transisi utama sudah dicakup oleh pengujian integrasi dan unit test yang ada.)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada perubahan gaya visual khusus yang diperlukan karena menggunakan komponen dan token UI yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak berubah karena status dokumen tetap sama.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S15)

## Asumsi

- Jenis cuti dikirimkan melalui payload input saat pengajuan cuti.
- Nilai default untuk jenis cuti adalah tahunan jika tidak ditentukan.
- Jenis cuti dan lampiran dikirimkan bersamaan dengan data pengajuan cuti melalui API.
- Validasi dokumen lampiran mengikuti aturan jenis cuti yang dipilih pada gateway.
- Pemeriksaan jadwal tim bersifat informatif dan tidak menggagalkan proses pengajuan cuti meskipun ada rekan yang cuti di tanggal yang sama.
- Pencatatan trace task LV-030 mengikuti pola pencatatan event sistem yang sudah ada pada tabel leave_events.
- Jenis cuti khusus memerlukan dokumen pendukung berupa surat dokter apabila dipilih oleh karyawan.
- Struktur basis data untuk lampiran mengikuti pola tabel relasional yang ada di proyek.
- Pengunggahan surat keterangan dilakukan pada saat pengajuan cuti khusus.
- Struktur basis data menggunakan migrasi baru setelah migrasi terakhir.
- Pengunggahan undangan acara (LV-013) ditangani sebagai bagian dari data input pengajuan cuti khusus.
- Aturan validasi tanggal dan alasan pada pengajuan cuti tetap mengacu pada ketentuan yang sudah ada.

## Risiko

- Apakah tugas 'Periksa jadwal tim' (LV-030) memerlukan status request baru di basis data atau cukup dicatat sebagai event audit log tanpa mengubah status leave_requests?
- Apakah berkas lampiran cuti khusus diunggah sebagai URL/path string sederhana atau melalui endpoint unggah berkas multipart/form-data terpisah?
- Apakah ada batasan maksimal rekan tim yang cuti bersamaan di tanggal yang sama sebelum pengajuan memerlukan catatan peringatan khusus pada BPMN?
- Format dan batasan ukuran berkas dokumen pendukung (surat dokter/keterangan) belum didefinisikan dalam BPMN contract.
- Format payload file lampiran (apakah base64, multipart form, atau URL referensi) belum ditentukan secara spesifik dalam kontrak BPMN.
- Apakah transisi ke 'SCHEDULE_CHECKED' pada LV-030 wajib mengubah kolom status dokumen utama atau cukup dicatat sebagai log event di leave_events sementara status tetap 'SUBMITTED' untuk peninjauan manajer?
- Apakah SaveDecision pada peninjauan manajer (LV-003/LV-004) harus diizinkan mengeksekusi dokumen dengan status 'SCHEDULE_CHECKED' selain 'SUBMITTED'?
- Apakah pengajuan cuti khusus dapat difinalisasi jika karyawan tidak mengunggah salah satu dokumen lampiran yang diminta pada gateway OR?
- Apakah hasil dari pemeriksaan jadwal tim perlu disimpan secara permanen di database atau hanya dikomputasi saat runtime untuk ditampilkan pada manajer saat review?
- Apakah format berkas lampiran (surat dokter, surat keterangan, undangan acara) memiliki batasan tipe (seperti PDF atau gambar) dan batasan ukuran maksimal pada UI?
- Adanya transisi status tambahan SCHEDULE_CHECKED pada S1 dan S3 dapat memengaruhi logika kueri atau alur persetujuan eksisting jika ada dependensi langsung ke status SUBMITTED.
- Potensi fragmentasi pengalaman pengguna karena sebagian pengunggahan dokumen menggunakan form terpisah sedangkan yang lain terintegrasi dalam form pengajuan awal.

## Temuan reviewer lain

- **medium** (S9): Pada S9, ditambahkan status baru WAITING_DOCTOR_NOTE/SURAT_DOKTER_PENDING khusus untuk surat dokter, namun tidak ada status padanan untuk surat keterangan (C5) maupun undangan acara (C6) padahal checklist C5 dan C6 meniadakan pembaruan label status.
- **low** (S5, S6): Validasi jenis berkas dan batasan ukuran (file size/type) untuk uploadAttachment pada S5 dan S6 belum dispesifikasikan secara eksplisit dalam langkah rencana.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateScheduleChecked`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::uploadAttachment`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 115147 tokens · 76 s
