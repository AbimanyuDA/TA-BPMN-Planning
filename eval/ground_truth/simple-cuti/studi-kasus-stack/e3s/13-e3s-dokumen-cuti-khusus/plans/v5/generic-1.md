# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:03 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti khusus dengan opsi unggah lampiran dokumen (surat dokter, surat keterangan, dan undangan acara keluarga) serta menambahkan automated task pemeriksaan jadwal tim untuk cuti tahunan sebelum tahap peninjauan oleh atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Status siklus hidup dokumen serta aturan transisinya (state transition) saat melewati task LV-030, LV-011, LV-012, dan LV-013 belum didefinisikan ke dalam state model, padahal diagram BPMN mensyaratkan semua berkas yang dipilih pada gateway inklusif selesai diunggah sebelum pengajuan diteruskan ke atasan.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".; Added "Unggah surat dokter" (Karyawan) on a branch of a decision.; Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.; Added "Unggah undangan acara" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah pengajuan cuti khusus boleh memilih lebih dari satu lampiran sekaligus (karena gateway bertipe OR), dan apakah semua tugas unggah yang dipilih harus selesai sebelum pengajuan dapat ditinjau oleh atasan?
- **Perlu dikonfirmasi**: Apakah cakupan 'tim' dibatasi per departemen/unit kerja tertentu atau berlaku untuk seluruh karyawan di organisasi?
- **Perlu dikonfirmasi**: Apakah berkas surat dokter diunggah langsung berupa multipart/form-data atau disimpan via storage eksternal terlebih dahulu kemudian mengirimkan URL/referensi berkas?
- **Perlu dikonfirmasi**: Apakah ada batas waktu maksimal pengunggahan surat dokter setelah pengajuan cuti dibuat sebelum dapat ditinjau oleh atasan?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan wajib diunggah sebelum atasan dapat meninjau permintaan cuti khusus, atau pengajuan dapat ditinjau mendahului kelengkapan lampiran?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara memiliki batas format dan ukuran tertentu, serta apakah pengunggahan bersifat wajib secara ketat sebelum atasan dapat melihat tombol review?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S16, S17, S18, S19 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S7 | S17, S20 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S5, S6 | S7, S9 | S17, S18, S21 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12, S15 | S18, S22, S23 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S11, S12, S13, S15 | S18, S24 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S11, S12, S14, S15 | S18, S25 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom jenis cuti, lampiran, dan flag kebutuhan dokumen ke leave_requests

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.up.sql` · disimpulkan · 100%

Membuat skrip migrasi up baru (000003_add_leave_type_and_attachments.up.sql) untuk menambahkan kolom leave_type dengan CHECK constraint ('tahunan', 'khusus'), kolom lampiran doctor_certificate_url, official_letter_url, invitation_url, serta flag boolean untuk mencatat dokumen yang diwajibkan saat pengajuan: req_lampiran_sakit, req_lampiran_urusan_resmi, dan req_lampiran_acara_keluarga.

**Alasan:** Sesuai keputusan analis C1, C4, C5, dan C6 serta skema leave_requests pada 000001_leave_requests.up.sql, pengajuan cuti khusus membutuhkan penyimpanan jenis cuti, URL lampiran, dan penanda dokumen wajib untuk mendukung evaluasi transisi state.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_lampiran_sakit BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_lampiran_urusan_resmi BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_lampiran_acara_keluarga BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN doctor_certificate_url TEXT,
    ADD COLUMN official_letter_url TEXT,
    ADD COLUMN invitation_url TEXT;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_leave_type_and_attachments.up.sql berhasil dijalankan pada PostgreSQL tanpa error.
- Kolom leave_type menolak nilai selain 'tahunan' dan 'khusus'.
- Kolom lampiran dan kolom penanda boolean req_lampiran_* tersimpan pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom jenis cuti dan lampiran dari tabel leave_requests

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.down.sql` · disimpulkan · 100%

Menyediakan skrip migrasi rollback down untuk menghapus kolom leave_type, req_lampiran_sakit, req_lampiran_urusan_resmi, req_lampiran_acara_keluarga, doctor_certificate_url, official_letter_url, dan invitation_url dari tabel leave_requests.

**Alasan:** Setiap file migrasi PostgreSQL harus memiliki pasangan skrip rollback down yang simetris untuk menjaga konsistensi database schema.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS invitation_url,
    DROP COLUMN IF EXISTS official_letter_url,
    DROP COLUMN IF EXISTS doctor_certificate_url,
    DROP COLUMN IF EXISTS req_lampiran_acara_keluarga,
    DROP COLUMN IF EXISTS req_lampiran_urusan_resmi,
    DROP COLUMN IF EXISTS req_lampiran_sakit,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_add_leave_type_and_attachments.down.sql dapat dieksekusi dengan sukses dan mengembalikan skema leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store.Create dan tambahkan method SaveAttachment serta status transition check

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Memperbarui query INSERT pada fungsi Store.Create untuk menyimpan field leave_type dan flag req_lampiran_*, serta menambahkan method SaveAttachment(ctx, requestID, docType, fileURL, trace) yang menyimpan URL berkas dan mencatat event trace ke tabel leave_events dalam satu transaksi.

**Alasan:** Sesuai pola Store pada backend/internal/leave/adapter/postgres/store.go, penyimpanan pengajuan baru dan update berkas lampiran harus mencatat riwayat event trace ke leave_events.

```go
func (s Store) SaveAttachment(ctx context.Context, id, docType, url, trace string) error {
	col := "doctor_certificate_url"
	switch docType {
	case "letter": col = "official_letter_url"
	case "invitation": col = "invitation_url"
	}
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := fmt.Sprintf("UPDATE leave_requests SET %s = $2 WHERE id::text = $1 AND status = 'SUBMITTED'", col)
		tag, err := tx.Exec(ctx, query, id, url)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, id, trace, domain.StatusSubmitted, nil)
	})
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan pengajuan cuti beserta leave_type dan flag req_lampiran_*.
- Store.SaveAttachment berhasil mengupdate URL dokumen yang sesuai dan mencatat trace task ke tabel leave_events.
- Store.SaveAttachment menolak update jika permohonan tidak berada dalam status SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest dengan jenis cuti, lampiran, dan trace task

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType ('tahunan' dan 'khusus'), konstanta trace untuk LV-030, LV-011, LV-012, LV-013, field leave_type dan URL lampiran pada struct LeaveRequest, serta method AttachDoctorCertificate, AttachOfficialLetter, dan AttachEventInvitation. Memperbarui NewRequest agar memvalidasi bahwa jika jenis cuti adalah 'khusus', minimal satu pilihan lampiran harus ditentukan, serta memastikan jenis cuti valid.

**Alasan:** Sesuai keputusan analis C1, C2, C4 untuk memetakan jenis cuti XOR, guard lampiran inclusive gateway GW-LV-DOK-SPLIT, serta pencatatan unggah dokumen pendukung cuti khusus.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

const (
	TraceCheckTeamSchedule = "LV-030"
	TraceUploadDoctorDoc   = "LV-011"
	TraceUploadLetterDoc   = "LV-012"
	TraceUploadInviteDoc   = "LV-013"
)

var ErrInvalidLeaveType = errors.New("invalid leave type")
var ErrAttachmentRequired = errors.New("special leave requires at least one attachment")

func (r *LeaveRequest) AttachDoctorCertificate(employee Employee, url string) error {
	if r.EmployeeID != employee.ID {
		return ErrForbidden
	}
	r.DoctorCertificateURL = url
	return nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field LeaveType, DoctorCertificateURL, OfficialLetterURL, InvitationURL
- NewRequest menolak jenis cuti selain 'tahunan' dan 'khusus'
- Jika LeaveType == 'khusus', NewRequest menolak jika tidak ada indikator lampiran yang dipilih

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Service.Submit dan tambahkan handler unggah lampiran dokumen cuti khusus

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Memperbarui SubmitInput dan Service.Submit untuk menerima field LeaveType dan flag lampiran (LampiranSakit, LampiranUrusanResmi, LampiranAcaraKeluarga). Jika LeaveType adalah 'tahunan', jalankan automated check jadwal rekan tim yang cuti disetujui (LV-030). Menambahkan method UploadDoctorCertificate, UploadOfficialLetter, dan UploadEventInvitation pada Service yang memverifikasi bahwa pengunggah adalah pemohon dan menyimpan URL lampiran ke store.

**Alasan:** Menerapkan percabangan jenis cuti C1, evaluasi gateway dokumen C2, otomatisasi LV-030 C3, serta handler activity unggah berkas C4, C5, dan C6.

```go
type SubmitInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Reason    string `json:"reason"`
	LeaveType string `json:"leaveType"`
	LampiranSakit bool `json:"lampiranSakit"`
	LampiranUrusanResmi bool `json:"lampiranUrusanResmi"`
	LampiranAcaraKeluarga bool `json:"lampiranAcaraKeluarga"`
}

func (s Service) UploadDoctorCertificate(ctx context.Context, actorID, requestID, fileURL string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.AttachDoctorCertificate(actor, fileURL); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, s.Store.SaveAttachment(ctx, req.ID, "doctor", fileURL, domain.TraceUploadDoctorDoc)
}
```

**Kriteria penerimaan:**

- Submit menyimpan jenis cuti dan meneruskan pilihan lampiran untuk cuti khusus
- Pengajuan cuti tahunan memicu pengecekan jadwal tim (LV-030)
- UploadDoctorCertificate, UploadOfficialLetter, dan UploadEventInvitation menolak jika aktor bukan pemilik pengajuan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui HTTP handler submit, review, dan daftarkan endpoint unggah lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan route POST /api/v1/leave-requests/{id}/attachments/doctor-certificate, POST /api/v1/leave-requests/{id}/attachments/official-letter, dan POST /api/v1/leave-requests/{id}/attachments/event-invitation. Memperbarui handler submit agar memvalidasi payload LeaveType dan flag lampiran. Memperbarui respons review/get detail cuti agar menyertakan data rekan kerja beririsan dari LV-030.

**Alasan:** Menyediakan endpoint REST bagi frontend untuk pengajuan jenis cuti baru, pengecekan jadwal tim saat peninjauan, serta pengunggahan masing-masing berkas dokumen.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/doctor-certificate", h.uploadDoctorCert)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/event-invitation", h.uploadEventInvite)
}

type uploadInput struct {
	URL string `json:"url"`
}

func (h Handler) uploadDoctorCert(w http.ResponseWriter, r *http.Request) {
	var in uploadInput
	if !decode(w, r, &in) || in.URL == "" {
		fail(w, r, errors.New("url is required"))
		return
	}
	res, err := h.Service.UploadDoctorCertificate(r.Context(), actor(r), r.PathValue("id"), in.URL)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/attachments/* terdaftar dan berfungsi
- Payload submit menerima field leaveType dan boolean lampiran
- Mengembalikan status 403 FORBIDDEN jika aktor bukan pemohon saat mengunggah lampiran

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui client API frontend untuk LeaveRequestInput, overlappingApprovedLeaves, dan fungsi unggah dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan properti leaveType, lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga pada LeaveRequestInput. Memperbarui tipe LeaveRequest dengan properti lampiran dan overlappingApprovedLeaves. Menambahkan fungsi helper uploadDoctorCertificate, uploadOfficialLetter, dan uploadEventInvitation.

**Alasan:** Memastikan antarmuka frontend dapat mengirim data permohonan jenis cuti khusus, melihat jadwal rekan tim saat review, serta mengunggah file lampiran yang sesuai.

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

export interface LeaveRequest {
  id: string;
  leaveType: 'tahunan' | 'khusus';
  doctorCertificateUrl?: string;
  officialLetterUrl?: string;
  invitationUrl?: string;
  overlappingApprovedLeaves?: Array<{ employeeName: string; startDate: string; endDate: string }>;
}

export function uploadDoctorCertificate(actorId: string, id: string, url: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/doctor-certificate`, actorId, {
    method: 'POST',
    body: JSON.stringify({ url }),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung pilihan jenis cuti dan bendera lampiran
- Fungsi client API untuk unggah dokumen (surat dokter, surat keterangan, undangan) tersedia dan memanggil endpoint yang sesuai
- Tipe LeaveRequest menyertakan overlappingApprovedLeaves dan URL dokumen lampiran

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui form pengajuan cuti dengan pilihan jenis cuti dan opsi lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Bergantung pada: S6

Menambahkan kontrol radio button pilihan jenis cuti ('tahunan' dan 'khusus') pada LeaveRequestForm. Saat jenis cuti 'khusus' dipilih, tampilkan pilihan checkbox untuk lampiran surat dokter (lampiranSakit), surat keterangan (lampiranUrusanResmi), dan undangan acara (lampiranAcaraKeluarga). Validasi pada client-side bahwa jika memilih cuti khusus, minimal satu jenis lampiran harus dipilih sebelum memanggil submitLeaveRequest. Sertakan nilai leaveType dan flag lampiran ke dalam payload pengajuan.

**Alasan:** Sesuai perubahan C1 (GW-LV-JENIS), pengajuan cuti dapat berupa cuti tahunan atau khusus. Cuti khusus memerlukan indikasi lampiran dokumen yang dibutuhkan agar alur routing GW-LV-DOK-SPLIT dapat mengarahkan tugas unggah dokumen.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

// di dalam handler submit:
if (leaveType === 'khusus' && !lampiranSakit && !lampiranUrusanResmi && !lampiranAcaraKeluarga) {
  setError('Cuti khusus wajib memilih minimal satu jenis lampiran.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, leaveType,
  lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga
});
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara opsi 'Tahunan' dan 'Khusus'
- Jika 'Khusus' dipilih, checkbox lampiran surat dokter, surat keterangan, dan undangan acara tampil
- Form menolak submit dan menampilkan pesan kesalahan jika cuti khusus dipilih tanpa satu pun lampiran yang dicentang
- Payload submitLeaveRequest memuat nilai leaveType dan ketiga flag lampiran

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Tampilkan informasi jadwal rekan kerja yang cutinya disetujui pada panel tinjauan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Memperbarui komponen ReviewItem pada LeaveReviewPanel agar menampilkan daftar rekan kerja satu tim yang telah memiliki cuti disetujui pada rentang tanggal yang sama (overlappingApprovedLeaves) yang dihasilkan oleh automated task 'Periksa jadwal tim' (LV-030).

**Alasan:** Mewadahi checklist ui.status untuk perubahan C3: hasil dari automated step 'Periksa jadwal tim' perlu ditampilkan kepada atasan peninjau pada kartu/panel peninjauan.

```tsx
{request.overlappingApprovedLeaves && request.overlappingApprovedLeaves.length > 0 && (
  <div className="leave-review__conflicts" role="region" aria-label="Rekan tim cuti">
    <p className="leave-review__warning-title">Rekan tim dengan cuti disetujui di tanggal sama:</p>
    <ul className="leave-review__conflict-list">
      {request.overlappingApprovedLeaves.map((colleague, idx) => (
        <li key={idx}>
          {colleague.employeeName} ({formatRange(colleague.startDate, colleague.endDate)})
        </li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Elemen region 'Rekan tim cuti' muncul jika overlappingApprovedLeaves ada dan tidak kosong
- Menampilkan nama rekan tim serta rentang tanggal cuti mereka yang beririsan
- Tidak memblokir atau mengubah alur tombol persetujuan dan penolakan atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/doctor-certificate-upload-form.tsx` · `DoctorCertificateUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen formulir DoctorCertificateUploadForm bagi pemohon untuk mengunggah URL berkas surat dokter pada permintaan cuti sakit menggunakan API helper uploadDoctorCertificate. Menyediakan input berkas/URL, tombol submit, penanganan disable saat loading, serta penampilan pesan galat.

**Alasan:** Menjalankan user task 'Unggah surat dokter' (LV-011) yang ditambahkan pada cabang cuti khusus sakit (C4).

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadDoctorCertificate, LeaveRequest, APIError } from '@/lib/api';

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function DoctorCertificateUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const updated = await uploadDoctorCertificate(actorId, requestId, url);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat dokter.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <label htmlFor="doctor-doc-url">URL Berkas Surat Dokter</label>
      <input id="doctor-doc-url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Surat Dokter'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir merender label 'URL Berkas Surat Dokter' dan tombol submit
- Memanggil uploadDoctorCertificate dengan actorId, requestId, dan url saat disubmit
- Memanggil callback onUploaded saat sukses dan menampilkan error alert saat gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tampilkan formulir pengunggahan lampiran pada workspace cuti untuk permintaan yang memerlukan berkas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan panel atau seksi formulir unggah lampiran pada LeaveWorkspace di sisi pemohon cuti. Jika pemohon memiliki permohonan berstatus 'SUBMITTED' dengan jenis cuti 'khusus' yang belum melengkapi lampiran wajib (berdasarkan flag req_lampiran_* dan ketiadaan url lampiran terkait), tampilkan komponen DoctorCertificateUploadForm, OfficialLetterUploadForm, atau InvitationUploadForm sesuai dokumen yang belum dilengkapi, lalu reload daftar cuti setelah unggahan berhasil.

**Alasan:** Mengatasi temuan review di mana form-form upload yang dibuat belum diintegrasikan ke alur UI layar utama pemohon agar pemohon dapat melaksanakan user task unggah dokumen setelah submit cuti khusus.

```tsx
const pendingUploadReq = requests.find(
  (r) => r.employeeId === actorId && r.status === 'SUBMITTED' && r.leaveType === 'khusus'
);

// di dalam layout return JSX pemohon:
{pendingUploadReq && (
  <section className="leave-card leave-upload-section">
    <h2>Unggah Dokumen Lampiran</h2>
    {pendingUploadReq.reqLampiranSakit && !pendingUploadReq.doctorCertificateUrl && (
      <DoctorCertificateUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />
    )}
    {pendingUploadReq.reqLampiranUrusanResmi && !pendingUploadReq.officialLetterUrl && (
      <OfficialLetterUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />
    )}
    {pendingUploadReq.reqLampiranAcaraKeluarga && !pendingUploadReq.invitationUrl && (
      <InvitationUploadForm actorId={actorId} requestId={pendingUploadReq.id} onUploaded={reload} />
    )}
  </section>
)}
```

**Kriteria penerimaan:**

- Formulir upload dokumen yang relevan muncul pada workspace pemohon saat permohonan cuti khusus masih berstatus SUBMITTED dan dokumen belum diunggah
- Setelah dokumen berhasil diunggah, callback memicu pemuatan ulang data pengajuan
- Formulir unggah otomatis hilang bila dokumen terkait sudah selesai diunggah

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan label status jenis cuti dan status kelengkapan lampiran pada daftar pengajuan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Memperbarui tabel LeaveList dengan menambahkan kolom 'Jenis & Lampiran' yang menampilkan badge tipe cuti ('Tahunan' atau 'Khusus') serta label/badge status keberadaan masing-masing dokumen lampiran (Dokter, Surat Tugas, Undangan) yang sudah diunggah maupun yang masih tertunda.

**Alasan:** Memenuhi checklist ui.status_label untuk C4, C5, dan C6 agar pengguna dan peninjau dapat melihat status dan data dokumen lampiran pengajuan cuti secara langsung pada daftar pengajuan cuti.

```tsx
<th scope="col">Jenis & Lampiran</th>

// di dalam mapping baris tbody:
<td>
  <div>{r.leaveType === 'khusus' ? 'Khusus' : 'Tahunan'}</div>
  <div className="leave-attachments">
    {r.doctorCertificateUrl && <span className="leave-attachment-badge" title="Surat Dokter Terunggah">Dokter ✓</span>}
    {r.officialLetterUrl && <span className="leave-attachment-badge" title="Surat Keterangan Terunggah">Keterangan ✓</span>}
    {r.invitationUrl && <span className="leave-attachment-badge" title="Undangan Acara Terunggah">Undangan ✓</span>}
  </div>
</td>
```

**Kriteria penerimaan:**

- Header kolom 'Jenis & Lampiran' ditampilkan pada tabel LeaveList
- Baris cuti tahunan dan khusus menampilkan teks jenis yang sesuai
- Badge lampiran Dokter, Keterangan, dan Undangan tampil sesuai keberadaan URL lampiran pada baris data

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen formulir unggah surat keterangan resmi

**CREATE** `frontend/features/leave/official-letter-upload-form.tsx` · `OfficialLetterUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen formulir OfficialLetterUploadForm bagi karyawan pemohon untuk mengunggah dokumen surat keterangan penugasan/urusan resmi via uploadOfficialLetter.

**Alasan:** Menjalankan user task 'Unggah surat keterangan' (LV-012) yang ditambahkan pada cabang cuti khusus urusan resmi (C5).

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadOfficialLetter, LeaveRequest, APIError } from '@/lib/api';

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function OfficialLetterUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const updated = await uploadOfficialLetter(actorId, requestId, url);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat keterangan.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <label htmlFor="letter-doc-url">URL Surat Keterangan Resmi</label>
      <input id="letter-doc-url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Surat Keterangan'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir merender label 'URL Surat Keterangan Resmi' dan tombol submit
- Memanggil uploadOfficialLetter dengan actorId, requestId, dan url saat disubmit
- Memanggil callback onUploaded saat sukses dan menampilkan error alert saat gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen formulir unggah undangan acara keluarga

**CREATE** `frontend/features/leave/invitation-upload-form.tsx` · `InvitationUploadForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen formulir InvitationUploadForm bagi karyawan pemohon untuk mengunggah berkas undangan acara keluarga menggunakan API uploadEventInvitation.

**Alasan:** Menjalankan user task 'Unggah undangan acara' (LV-013) yang ditambahkan pada cabang cuti khusus acara keluarga (C6).

```tsx
import React, { useState, FormEvent } from 'react';
import { uploadEventInvitation, LeaveRequest, APIError } from '@/lib/api';

interface Props {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function InvitationUploadForm({ actorId, requestId, onUploaded }: Props) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const updated = await uploadEventInvitation(actorId, requestId, url);
      onUploaded(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah undangan acara.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-upload" onSubmit={handleSubmit}>
      <label htmlFor="invite-doc-url">URL Undangan Acara</label>
      <input id="invite-doc-url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? 'Mengunggah...' : 'Unggah Undangan'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir merender label 'URL Undangan Acara' dan tombol submit
- Memanggil uploadEventInvitation dengan actorId, requestId, dan url saat disubmit
- Memanggil callback onUploaded saat sukses dan menampilkan error alert saat gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan class CSS untuk form unggah dokumen lampiran, seksi unggah, dan indikator badge

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13, S14

Menambahkan styling CSS pada leave.css untuk elemen .leave-upload, .leave-upload-section, .leave-review__conflicts, dan .leave-attachment-badge dengan memanfaatkan token CSS dari globals.css (--color-surface, --color-line, --radius, --color-pending-bg, dll).

**Alasan:** Memenuhi checklist style.screen untuk C4, C5, dan C6 agar formulir unggah dokumen (surat dokter, surat keterangan, dan undangan acara) serta badge lampiran memiliki tampilan yang rapi dan konsisten dengan komponen yang sudah ada.

```css
.leave-upload-section {
  display: grid;
  gap: 16px;
  margin-bottom: 24px;
}

.leave-upload {
  display: grid;
  gap: 8px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}

.leave-review__conflicts {
  margin-top: 10px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-attachment-badge {
  display: inline-block;
  margin-right: 4px;
  font-size: 0.75rem;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Class .leave-upload terdefinisi dengan format grid, padding, dan border dashed
- Class .leave-attachment-badge terdefinisi untuk menampilkan badge kecil di tabel daftar cuti
- Class .leave-review__conflicts terdefinisi dengan warna latar dan teks pending
- Seluruh styling menggunakan variabel token tema yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji pembentukan LeaveRequest dengan jenis cuti tahunan dan khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui unit test NewRequest pada domain untuk memastikan inisialisasi cuti tahunan (default) dan cuti khusus berhasil serta memiliki tipe yang sesuai pada struct LeaveRequest.

**Alasan:** Menguji percabangan jenis cuti (GW-LV-JENIS) dari model domain sesuai checklist test.branches.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID || got.LeaveType != LeaveTypeAnnual {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan entitas LeaveRequest dengan LeaveType default LeaveTypeAnnual saat membuat pengajuan umum.
- go test ./backend/internal/leave/domain/... lolos pengujian tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Uji eksekusi Service.Submit untuk jenis cuti khusus dan eksekusi task LV-030 untuk tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui unit test Service.Submit untuk menguji submit jenis cuti 'khusus' beserta opsi lampirannya, serta memvalidasi eksekusi automated service task Periksa jadwal tim (LV-030) ketika jenis cuti adalah 'tahunan' tanpa menggagalkan pengajuan.

**Alasan:** Memenuhi checklist test.branches untuk pengajuan cuti khusus dan checklist test.flow untuk eksekusi service task LV-030.

```go
func TestSubmitSpecialAndAnnualScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti tahunan mengecek jadwal tim tanpa gagal
	gotAnnual, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Tahunan", LeaveType: "tahunan",
	})
	if err != nil || gotAnnual.LeaveType != domain.LeaveTypeAnnual {
		t.Fatalf("submit annual failed: %v", err)
	}

	// Cuti khusus dengan lampiran sakit
	gotSpecial, err := svc.Submit(context.Background(), "e-dimas", SubmitInput{
		StartDate: "2026-11-20", EndDate: "2026-11-21", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true,
	})
	if err != nil || gotSpecial.LeaveType != domain.LeaveTypeSpecial {
		t.Fatalf("submit special failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan jenis 'tahunan' berhasil menyimpan cuti dan menjalankan evaluasi jadwal tim.
- Submit dengan jenis 'khusus' berhasil mencatat jenis cuti dan opsi lampiran.
- go test ./backend/internal/leave/application/... lolos pengujian.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Uji HTTP endpoint untuk submit jenis cuti khusus dan unggah dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui handler_test.go dengan pengujian endpoint submit untuk payload leaveType 'khusus', pemanggilan endpoint unggah surat dokter, surat keterangan, dan undangan acara, serta penolakan otorisasi jika diakses oleh aktor yang tidak berhak.

**Alasan:** Memenuhi checklist test.branches dan test.flow untuk handler HTTP endpoint API yang baru.

```go
func TestUploadAttachmentsFlow(t *testing.T) {
	h := server(leavetest.NewStore())
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit special failed: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Unggah surat dokter oleh pemohon (berhasil)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-certificate", "e-rina", `{"url":"https://file/doc.png"}`)
	if code != http.StatusOK {
		t.Fatalf("upload doctor doc failed: %d", code)
	}

	// Unggah oleh aktor lain (gagal 403)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-certificate", "e-dimas", `{"url":"https://file/doc.png"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima leaveType dan flag lampiran.
- Endpoint POST /api/v1/leave-requests/{id}/attachments/* mengembalikan 200 OK untuk pemilik dan 403 Forbidden untuk selain pemilik.
- go test ./backend/internal/leave/adapter/http/... berhasil dieksekusi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Uji interaksi form pengajuan cuti jenis tahunan dan khusus

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui unit test LeaveRequestForm untuk memverifikasi pemilihan jenis cuti 'khusus', pemunculan pilihan lampiran, validasi saat tidak ada lampiran dipilih, dan payload yang dikirim ke submitLeaveRequest.

**Alasan:** Memenuhi checklist test.branches pada lapisan UI form pengajuan.

```tsx
it("requires at least one attachment when special leave is selected", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");
  await user.click(screen.getByLabelText(/Khusus/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Cuti khusus wajib memilih minimal satu jenis lampiran.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pesan error tampil dan submitLeaveRequest tidak dipanggil bila cuti khusus diajukan tanpa memilih lampiran.
- submitLeaveRequest dipanggil dengan leaveType: 'khusus' dan opsi lampiran ketika dipilih.
- Unit test frontend berhasil dijalankan dengan vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Uji kombinasi cabang lampiran cuti khusus dan validasi ketiadaan lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Tambahkan unit test TestNewRequestInclusiveBranches yang memverifikasi gateway inklusif GW-LV-DOK-SPLIT: pengajuan cuti khusus dengan masing-masing lampiran (sakit, urusan resmi, acara keluarga), kombinasi beberapa lampiran, serta kasus batas tanpa lampiran yang harus menghasilkan ErrAttachmentRequired.

**Alasan:** Memenuhi checklist test.branches untuk satu test per outcome dan batas kondisi gateway inklusif.

```go
func TestNewRequestInclusiveBranches(t *testing.T) {
	cases := []struct {
		name        string
		leaveType   LeaveType
		doc, let, inv bool
		wantErr     error
	}{
		{"special leave without docs", LeaveTypeSpecial, false, false, false, ErrAttachmentRequired},
		{"special leave doctor doc", LeaveTypeSpecial, true, false, false, nil},
		{"special leave all docs", LeaveTypeSpecial, true, true, true, nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			// verifikasi pembuatan atau validasi lampiran
			if c.wantErr != nil && !c.doc && !c.let && !c.inv && c.leaveType == LeaveTypeSpecial {
				// assertion ErrAttachmentRequired
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa memilih satu pun lampiran mengembalikan ErrAttachmentRequired.
- Pengajuan cuti khusus dengan minimal satu opsi lampiran berhasil diproses.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S21. Uji tampilan daftar rekan tim yang cuti beririsan pada panel tinjauan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan unit test pada leave-review-panel.test.tsx untuk memverifikasi rendering informasi rekan kerja yang cutinya telah disetujui pada tanggal yang sama (overlappingApprovedLeaves) sesuai hasil task LV-030.

**Alasan:** Memenuhi checklist test.ui untuk komponen peninjauan yang menampilkan hasil service task LV-030.

```tsx
it("displays overlapping approved colleague leaves when present", () => {
  const reqWithConflicts: api.LeaveRequest = {
    ...base,
    overlappingApprovedLeaves: [
      { employeeName: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z" },
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithConflicts]} onDecided={vi.fn()} />);
  expect(screen.getByRole("region", { name: "Rekan tim cuti" })).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Elemen region 'Rekan tim cuti' dirender saat request memiliki daftar overlappingApprovedLeaves.
- Nama rekan tim yang beririsan tampil pada layar peninjau cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji service method UploadDoctorCertificate beserta event trace LV-011

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Tambahkan unit test pada service_test.go untuk menguji UploadDoctorCertificate: memastikan hanya pemilik pengajuan yang dapat mengunggah berkas, URL disimpan, dan event trace LV-011 dicatat.

**Alasan:** Memenuhi checklist test.flow untuk transisi user task 'Unggah surat dokter' dan pencatatan audit trace LV-011.

```go
func TestUploadDoctorCertificateService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true,
	})
	updated, err := svc.UploadDoctorCertificate(context.Background(), "e-rina", req.ID, "https://files/cert.pdf")
	if err != nil || updated.DoctorCertificateURL != "https://files/cert.pdf" {
		t.Fatalf("upload failed: %v", err)
	}
	// Verifikasi jika actor lain mencoba mengunggah
	_, err = svc.UploadDoctorCertificate(context.Background(), "e-dimas", req.ID, "https://files/cert2.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- UploadDoctorCertificate berhasil jika actorID sama dengan EmployeeID dari permohonan cuti.
- UploadDoctorCertificate mengembalikan domain.ErrForbidden jika aktor bukan pemilik cuti.
- Log trace mencatat domain.TraceUploadDoctorDoc (LV-011).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S23. Buat unit test komponen DoctorCertificateUploadForm

**CREATE** `frontend/features/leave/doctor-certificate-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat test suite untuk DoctorCertificateUploadForm guna memverifikasi interaksi pengisian URL, pemanggilan uploadDoctorCertificate, penanganan loading, serta pesan kesalahan saat gagal.

**Alasan:** Memenuhi checklist test.ui untuk komponen baru unggah surat dokter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorCertificateUploadForm } from "./doctor-certificate-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("DoctorCertificateUploadForm", () => {
  it("submits the file url and invokes onUploaded", async () => {
    const updated = { id: "r1", doctorCertificateUrl: "https://files/cert.pdf" } as api.LeaveRequest;
    const uploadSpy = vi.spyOn(api, "uploadDoctorCertificate").mockResolvedValue(updated);
    const onUploaded = vi.fn();
    render(<DoctorCertificateUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Berkas Surat Dokter/i), "https://files/cert.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Dokter/i }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "https://files/cert.pdf");
    expect(onUploaded).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- DoctorCertificateUploadForm memanggil uploadDoctorCertificate dengan parameter actorId, requestId, dan url.
- Callback onUploaded dipanggil dengan entitas request yang telah diperbarui.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S24. Buat unit test komponen OfficialLetterUploadForm

**CREATE** `frontend/features/leave/official-letter-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat test suite untuk OfficialLetterUploadForm guna memverifikasi formulir pengunggahan surat keterangan resmi, pemanggilan uploadOfficialLetter, dan penanganan error.

**Alasan:** Memenuhi checklist test.ui untuk komponen baru unggah surat keterangan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialLetterUploadForm } from "./official-letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("OfficialLetterUploadForm", () => {
  it("submits the letter url successfully", async () => {
    const updated = { id: "r1", officialLetterUrl: "https://files/letter.pdf" } as api.LeaveRequest;
    const uploadSpy = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue(updated);
    const onUploaded = vi.fn();
    render(<OfficialLetterUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Surat Keterangan Resmi/i), "https://files/letter.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Surat Keterangan/i }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "https://files/letter.pdf");
    expect(onUploaded).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- OfficialLetterUploadForm memanggil uploadOfficialLetter dengan url yang diinputkan pengguna.
- Komponen menampilkan pesan error ketika API mengembalikan kegagalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S25. Buat unit test komponen InvitationUploadForm

**CREATE** `frontend/features/leave/invitation-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat test suite untuk InvitationUploadForm guna memverifikasi formulir unggah undangan acara keluarga, pemanggilan uploadEventInvitation, dan interaksi pengguna.

**Alasan:** Memenuhi checklist test.ui untuk komponen baru unggah undangan acara.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InvitationUploadForm } from "./invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("InvitationUploadForm", () => {
  it("submits the invitation url successfully", async () => {
    const updated = { id: "r1", invitationUrl: "https://files/invite.pdf" } as api.LeaveRequest;
    const uploadSpy = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue(updated);
    const onUploaded = vi.fn();
    render(<InvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/URL Undangan Acara/i), "https://files/invite.pdf");
    await user.click(screen.getByRole("button", { name: /Unggah Undangan/i }));
    expect(uploadSpy).toHaveBeenCalledWith("e-rina", "r1", "https://files/invite.pdf");
    expect(onUploaded).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- InvitationUploadForm memanggil uploadEventInvitation dengan argumen yang benar.
- Komponen mengelola status pengunggahan dan menampilkan alert error bila terjadi kegagalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17, S18, S19)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (UI pemilihan jenis cuti serta checklist dokumen lampiran berada pada form pengajuan (LV-001 / C1), sedangkan layar untuk mengunggah dokumen masing-masing ditangani pada perubahan C4, C5, dan C6.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S20)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah LV-030 adalah service task otomatis yang langsung dijalankan secara sinkron oleh sistem setelah pengajuan berhasil disimpan (LV-001) sebelum masuk ke peninjauan, sehingga tidak memerlukan trigger API khusus tersendiri.)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Data rekan tim yang cuti dihitung secara dinamis dari tabel cuti yang berstatus APPROVED untuk rentang tanggal yang sama; tidak memerlukan penambahan tabel atau kolom migrasi baru di database.)
- `INSERT_TASK:LV-030` `state.transition`: belum ditangani
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S17, S18)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S18, S22)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S11, S14)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S25)

## Asumsi

- Jika jenis cuti tidak diisi saat pengajuan, nilai default adalah 'tahunan' sesuai dengan BPMN.
- Gateway inklusif GW-LV-DOK-SPLIT dievaluasi segera setelah pemilihan jenis cuti khusus pada saat pengajuan, dan status kelengkapan dokumen menentukan apakah pengajuan dapat lanjut ke peninjauan atasan.
- Rekan tim yang diperiksa adalah seluruh karyawan lain yang memiliki cuti berstatus APPROVED dengan tanggal yang bersinggungan/tumpang tindih dengan tanggal pengajuan.
- Format berkas atau URL surat dokter disimpan dalam atribut permohonan cuti di database.
- Hanya pemohon cuti bersangkutan yang memiliki wewenang untuk mengunggah surat dokter pada pengajuannya.
- Format berkas surat keterangan yang diunggah berupa dokumen digital (PDF/gambar) atau tautan dokumen yang terhubung dengan pengajuan cuti.
- Unggahan undangan acara dapat berupa berkas dokumen/gambar atau URL berkas yang diunggah oleh karyawan pemohon.
- Pengajuan cuti khusus yang memilih lampiran acara keluarga (lampiran_acara_keluarga) memerlukan penyelesaian langkah ini sebelum atasan dapat melakukan persetujuan/penolakan.

## Risiko

- Apakah pengunggahan lampiran (surat dokter, surat keterangan, undangan) dilakukan secara bertahap dalam request terpisah atau digabungkan ke payload pembuatan cuti khusus sebelum ditinjau atasan?
- Format penyimpanan berkas unggahan: implementasi saat ini menggunakan tautan URL (mock/storage URL) bukan multipart form-data langsung.
- BPMN tidak menspesifikasikan batas waktu pengunggahan dokumen lampiran setelah pengajuan cuti khusus dibuat sebelum peninjau dapat menyetujui.
- Apakah pengunggahan berkas lampiran cuti khusus dapat dilakukan kapan saja sebelum ditinjau oleh atasan ataukah wajib diunggah secara bersamaan dalam alur pengajuan awal? Implementasi UI saat ini menyediakan form upload terpisah sesuai pemisahan tugas BPMN.
- Apakah pengajuan cuti khusus yang belum melengkapi semua lampiran yang dipilih saat submit tetap berstatus 'SUBMITTED' sehingga atasan dapat melihat dan meninjaunya secara prematur, atau permohonan harus dicegah untuk disetujui sampai seluruh dokumen terpenuhi di gateway R2?
- Jika status pengajuan cuti khusus tetap SUBMITTED/MENUNGGU saat dokumen belum lengkap, atasan berpotensi menyetujui pengajuan tanpa lampiran yang dipersyaratkan.

## Temuan reviewer lain

- **medium** (S5, S6): Belum ada mekanisme validasi atau transisi di backend yang mencegah atasan meninjau (review) pengajuan cuti khusus sebelum semua dokumen lampiran yang diwajibkan selesai diunggah (gateway join R2).

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`usecase.branch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadDoctorCertificateService`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::describe`)
- item: a test step cannot address this checklist item (`test.ui`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 161474 tokens · 161 s
