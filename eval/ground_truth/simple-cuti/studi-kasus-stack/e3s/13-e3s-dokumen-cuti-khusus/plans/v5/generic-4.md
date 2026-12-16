# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:11 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan opsi lampiran dokumen (surat dokter, surat keterangan, dan undangan acara) serta tugas otomatis pengecekan jadwal rekan tim untuk cuti tahunan sebelum tahap peninjauan oleh atasan. Perubahan mencakup penambahan kolom skema database, use case pengunggahan dokumen, endpoint REST, dan komponen antarmuka formulir pengunggahan serta panel peninjauan atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".)
- **Perlu dikonfirmasi**: Apakah wajib memilih minimal satu lampiran ketika jenis cuti adalah khusus, atau apakah diperbolehkan tidak memilih lampiran sama sekali?
- **Perlu dikonfirmasi**: Apakah anggota satu 'tim' dibatasi berdasarkan relasi organisasi/manajer tertentu di tabel employees, ataukah mencakup seluruh karyawan yang memiliki cuti disetujui di tanggal yang sama?
- **Perlu dikonfirmasi**: Apakah format dan ukuran maksimal file surat dokter memiliki batasan teknis atau aturan validasi tertentu dari sisi bisnis?
- **Perlu dikonfirmasi**: Apakah pengunggahan lampiran dilakukan tepat setelah pengajuan awal dibuat, atau langsung menjadi bagian terpadu dari pengisian formulir cuti khusus?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan memiliki format dan batasan ukuran tertentu (misalnya PDF/JPG dengan batas maksimal 5MB)?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti langsung berpindah ke status 'Menunggu' persetujuan atasan secara otomatis setelah semua lampiran yang dipilih pada gateway OR selesai diunggah?
- **Perlu dikonfirmasi**: Apakah pengunggahan undangan acara menjadi syarat mutlak (blocking) sebelum permintaan cuti dapat ditinjau oleh atasan?
- **Perlu dikonfirmasi**: Format file dan batas maksimal ukuran dokumen undangan acara apa saja yang diperbolehkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S16, S17, S18 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | S7 | S17, S19 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S5, S6 | S7, S9 | S20, S21 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12, S15 | S22, S23 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11, S13, S15 | S24, S25 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12, S14, S15 | S26, S27 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti dan lampiran dokumen

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.up.sql` · disimpulkan · 100%

Menambahkan kolom leave_type dengan nilai default 'tahunan' dan CHECK constraint ('tahunan', 'khusus'), serta kolom nullable untuk lampiran dokumen (medical_certificate, official_letter, family_event_invitation) pada tabel leave_requests.

**Alasan:** Sesuai keputusan arsitektur C1, C4, C5, dan C6, tabel leave_requests membutuhkan kolom leave_type untuk menyimpan jenis pengajuan dan kolom URL lampiran bukti pendukung untuk alur cuti khusus.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN medical_certificate TEXT,
    ADD COLUMN official_letter TEXT,
    ADD COLUMN family_event_invitation TEXT;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_leave_type_and_attachments.up.sql berjalan tanpa error pada PostgreSQL.
- Tabel leave_requests memiliki kolom leave_type (NOT NULL, default 'tahunan', hanya menerima 'tahunan' atau 'khusus').
- Tabel leave_requests memiliki kolom medical_certificate, official_letter, dan family_event_invitation bertipe TEXT nullable.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

**CREATE** `backend/migrations/000003_add_leave_type_and_attachments.down.sql` · disimpulkan · 100%

Menghapus kolom leave_type, medical_certificate, official_letter, dan family_event_invitation dari tabel leave_requests bila migrasi di-rollback.

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi 000003_add_leave_type_and_attachments.up.sql.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type,
    DROP COLUMN IF EXISTS medical_certificate,
    DROP COLUMN IF EXISTS official_letter,
    DROP COLUMN IF EXISTS family_event_invitation;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan mengembalikan struktur kolom tabel leave_requests ke versi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store untuk menyimpan kolom jenis cuti, lampiran dokumen, dan metode UpdateAttachments serta ReadTeammates

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui metode Store.Create untuk memasukkan leave_type, medical_certificate, official_letter, dan family_event_invitation pada klausa INSERT. Perbarui pemindaian SELECT pada Request dan Requests untuk memuat field baru tersebut. Tambahkan metode UpdateAttachments(ctx, req, trace) untuk memperbarui kolom lampiran dokumen dengan guard status 'SUBMITTED' dan mencatat event audit trace (LV-011, LV-012, LV-013). Tambahkan fungsi/query helper untuk membaca cuti rekan tim yang disetujui pada rentang waktu yang sama.

**Alasan:** Mendukung persistensi domain model baru yang memuat jenis cuti dan lampiran dokumen, serta menjamin transisi state pengunggahan lampiran dan verifikasi jadwal rekan tim (LV-030) dapat diakses.

```go
// In Create:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type, medical_certificate, official_letter, family_event_invitation, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status,
	req.LeaveType, req.MedicalCertificate, req.OfficialLetter, req.FamilyEventInvitation, req.CreatedAt,
).Scan(&created.ID); err != nil {
	return err
}

// UpdateAttachments updates document URLs while status is SUBMITTED and appends an audit event
func (s Store) UpdateAttachments(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET medical_certificate = $2, official_letter = $3, family_event_invitation = $4
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.MedicalCertificate, req.OfficialLetter, req.FamilyEventInvitation)
		if err != nil { return err }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
	return req, err
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan nilai leave_type dan field-field lampiran ke basis data PostgreSQL.
- Store.UpdateAttachments memperbarui nilai lampiran dokumen hanya saat status pengajuan masih 'SUBMITTED' dan mengembalikan domain.ErrConflict jika status sudah berubah.
- Setiap panggilan UpdateAttachments mencatat rekam jejak pada tabel leave_events dengan trace dokumen terkait (LV-011/LV-012/LV-013).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui model domain LeaveRequest dan NewRequest dengan jenis cuti serta lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType ('tahunan', 'khusus'), field LeaveType, MedicalCertificate, OfficialLetter, FamilyEventInvitation pada struct LeaveRequest. Memperbarui konstruktor NewRequest untuk menerima parameter jenis cuti dan pilihan lampiran cuti khusus. Menambahkan validasi guard jika jenis adalah 'khusus' maka setidaknya satu lampiran harus dipilih (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga). Menambahkan konstanta trace untuk LV-011, LV-012, LV-013, dan LV-030.

**Alasan:** Sesuai keputusan arsitektur C1, C2, C4, C5, C6 dan migrasi database yang menambahkan kolom leave_type beserta 3 jenis lampiran, domain harus memvalidasi jenis cuti dan syarat lampiran pengajuan khusus.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"

	TraceCheckSchedule = "LV-030"
	TraceDoctorCert    = "LV-011"
	TraceOfficialCert  = "LV-012"
	TraceEventInvite   = "LV-013"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, docSakit, docResmi, docKeluarga bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if leaveType != LeaveTypeTahunan && leaveType != LeaveTypeKhusus { return LeaveRequest{}, ErrInvalidLeaveType }
	if leaveType == LeaveTypeKhusus && !docSakit && !docResmi && !docKeluarga { return LeaveRequest{}, ErrAttachmentRequired }
	// existing validation (dates, length, reason) ...
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		LeaveType: leaveType, Status: StatusSubmitted, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error jika leaveType di luar 'tahunan' atau 'khusus'
- NewRequest pada cuti khusus menghasilkan error jika tidak ada salah satu flag dokumen yang dipilih
- Struct LeaveRequest memuat field LeaveType, MedicalCertificate, OfficialLetter, dan FamilyEventInvitation

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui SubmitInput, Service.Submit, dan tambahkan handler upload lampiran serta jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menyesuaikan SubmitInput untuk menerima LeaveType, LampiranSakit, LampiranUrusanResmi, LampiranAcaraKeluarga. Memperbarui Submit untuk mengevaluasi jenis cuti; bila tahunan maka menjalankan pengecekan jadwal tim (LV-030) dan mencatat jejak trace/audit tanpa membatalkan pengajuan. Menambahkan method use case UploadDoctorCertificate (LV-011), UploadSuratKeterangan (LV-012), dan UploadEventInvitation (LV-013) yang memvalidasi bahwa pengunggah adalah pemilik pengajuan dan status masih SUBMITTED.

**Alasan:** Sesuai keputusan C1, C2, C3, C4, C5, C6 pada layer application/service untuk menangani otomatisasi periksa jadwal rekan tim serta alur unggah dokumen lampiran cuti khusus.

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

func (s Service) UploadDoctorCertificate(ctx context.Context, actorID, requestID, fileURL string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	req.MedicalCertificate = &fileURL
	return s.Store.UpdateAttachments(ctx, req, domain.TraceDoctorCert)
}
```

**Kriteria penerimaan:**

- Service.Submit memproses jenis cuti tahunan dan menjalankan pengecekan jadwal tim tanpa menolak pengajuan
- UploadDoctorCertificate, UploadSuratKeterangan, dan UploadEventInvitation menolak pemanggilan jika actorID bukan pemohon
- Pengunggahan dokumen memperbarui data lampiran dan mencatat trace audit ke event store

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Daftarkan rute endpoint unggah lampiran, dukungan jenis cuti, dan data overlapping teammates

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menyesuaikan payload submit untuk membaca leaveType dan opsi lampiran. Mendaftarkan rute POST /api/v1/leave-requests/{id}/doctor-certificate, POST /api/v1/leave-requests/{id}/surat-keterangan, dan POST /api/v1/leave-requests/{id}/attachments/event-invitation pada handler Register. Menambahkan data rekan yang cutinya bersamaan (overlapping approved teammates) pada detail response permintaan cuti untuk ditinjau oleh atasan.

**Alasan:** Sesuai keputusan C1, C2, C3, C4, C5, C6 pada layer adapter/http untuk mengekspos endpoint API baru, validasi request, dan error mapping.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-certificate", h.uploadDoctorCertificate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/surat-keterangan", h.uploadSuratKeterangan)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/event-invitation", h.uploadEventInvitation)
}

type uploadDocInput struct { FileURL string `json:"fileUrl"` }

func (h Handler) uploadDoctorCertificate(w http.ResponseWriter, r *http.Request) {
	var in uploadDocInput
	if !decode(w, r, &in) || in.FileURL == "" { fail(w, r, ErrBadRequest); return }
	res, err := h.Service.UploadDoctorCertificate(r.Context(), actor(r), r.PathValue("id"), in.FileURL)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima leaveType serta flag lampiran
- Endpoint unggah berkas surat dokter, surat keterangan, dan undangan acara mengembalikan status 200 dengan data yang diperbarui
- Request tanpa hak akses atau fileUrl kosong menghasilkan status 403 atau 400

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe LeaveRequest, LeaveRequestInput, dan tambahkan fungsi API client untuk lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan properti leaveType, medicalCertificate, officialLetter, familyEventInvitation, dan overlappingTeammates pada interface LeaveRequest. Menambahkan field leaveType dan flag lampiran pada LeaveRequestInput. Menambahkan fungsi client uploadDoctorCertificate, uploadSuratKeterangan, dan uploadEventInvitation.

**Alasan:** Sesuai keputusan C2, C3, C4, C5, C6 pada frontend lib/api.ts agar screen pemohon dan atasan dapat berinteraksi dengan kontrak API yang diperbarui.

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

export interface TeammateLeave {
  employeeName: string;
  startDate: string;
  endDate: string;
}

export function uploadDoctorCertificate(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/doctor-certificate`, actorId, { method: 'POST', body: JSON.stringify({ fileUrl }) });
}

export function uploadSuratKeterangan(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/surat-keterangan`, actorId, { method: 'POST', body: JSON.stringify({ fileUrl }) });
}

export function uploadEventInvitation(actorId: string, id: string, fileUrl: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/event-invitation`, actorId, { method: 'POST', body: JSON.stringify({ fileUrl }) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mencakup leaveType dan opsi boolean lampiran
- Fungsi uploadDoctorCertificate, uploadSuratKeterangan, dan uploadEventInvitation mengirimkan request HTTP POST ke endpoint yang sesuai dengan menyertakan header X-Actor-Id
- Interface LeaveRequest memuat field lampiran dokumen dan daftar rekan beririsan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan pemilihan jenis cuti dan opsi lampiran pada formulir pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm untuk menambahkan pilihan jenis cuti ('tahunan' atau 'khusus') berdasarkan keputusan GW-LV-JENIS. Ketika jenis cuti 'khusus' dipilih, tampilkan opsi checkbox dokumen terkait (lampiran sakit, lampiran urusan resmi, lampiran acara keluarga). Tambahkan validasi pada submit handler agar minimal satu lampiran dipilih jika jenis cuti adalah 'khusus', kemudian teruskan leaveType dan flag lampiran ke submitLeaveRequest.

**Alasan:** Sesuai alur BPMN, pengajuan cuti memiliki percabangan XOR (GW-LV-JENIS) antara 'Tahunan' dan 'Khusus', di mana cuti khusus memerlukan dokumen lampiran yang relevan.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranResmi, setLampiranResmi] = useState(false);
const [lampiranKeluarga, setLampiranKeluarga] = useState(false);

// Pada submit:
if (leaveType === 'khusus' && !lampiranSakit && !lampiranResmi && !lampiranKeluarga) {
  setError('Pilih minimal satu jenis lampiran untuk cuti khusus.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, leaveType,
  lampiranSakit: leaveType === 'khusus' ? lampiranSakit : undefined,
  lampiranUrusanResmi: leaveType === 'khusus' ? lampiranResmi : undefined,
  lampiranAcaraKeluarga: leaveType === 'khusus' ? lampiranKeluarga : undefined,
});
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara jenis cuti 'tahunan' atau 'khusus'.
- Pilihan checkbox lampiran hanya muncul ketika jenis cuti 'khusus' dipilih.
- Validasi menampilkan error jika cuti khusus dikirim tanpa mencentang satu pun lampiran.
- submitLeaveRequest terpanggil dengan payload leaveType dan flag lampiran yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Tampilkan jadwal rekan tim yang cuti bersamaan pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui ReviewItem pada LeaveReviewPanel untuk menampilkan informasi rekan satu tim yang telah disetujui cutinya pada rentang tanggal yang beririsan (overlappingTeammates) hasil dari service task LV-030 ('Periksa jadwal tim'). Informasi ini ditampilkan sebagai peringatan tanpa menghalangi aksi atasan untuk menyetujui atau menolak.

**Alasan:** BPMN menambahkan tugas sistem 'Periksa jadwal tim' yang hasilnya ditampilkan kepada atasan saat 'Tinjau permintaan cuti' (LV-002).

```tsx
{request.overlappingTeammates && request.overlappingTeammates.length > 0 && (
  <div className="leave-teammates-alert" role="status">
    <p className="leave-teammates-title">Rekan tim yang cuti di tanggal sama:</p>
    <ul className="leave-teammates-list">
      {request.overlappingTeammates.map((t, idx) => (
        <li key={idx}>
          {t.employeeName} ({formatRange(t.startDate, t.endDate)})
        </li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- ReviewItem menampilkan elemen role='status' jika overlappingTeammates memiliki data.
- Nama dan rentang tanggal cuti rekan yang bentrok tertera dengan jelas.
- Tombol setujui dan tolak tetap berfungsi normal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/doctor-certificate-upload-form.tsx` · `DoctorCertificateUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen DoctorCertificateUploadForm bagi karyawan untuk menyelesaikan user task LV-011 ('Unggah surat dokter'). Komponen menerima actorId, requestId, dan callback onUploaded. Mengirimkan URL berkas dokumen menggunakan api.uploadDoctorCertificate, menangani loading state dan APIError.

**Alasan:** Diperlukan layar/formulir bagi karyawan untuk mengunggah dokumen surat dokter pada cabang cuti sakit.

```tsx
import { FormEvent, useState } from 'react';
import { APIError, uploadDoctorCertificate, type LeaveRequest } from '@/lib/api';

interface DoctorCertificateUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function DoctorCertificateUploadForm({ actorId, requestId, onUploaded }: DoctorCertificateUploadFormProps) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await uploadDoctorCertificate(actorId, requestId, fileUrl);
      onUploaded(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat dokter.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`doc-${requestId}`}>Unggah Surat Dokter</label>
      <input id={`doc-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Surat Dokter'}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan input teks URL dengan validasi required.
- Memanggil uploadDoctorCertificate dengan actorId, requestId, dan fileUrl saat form disubmit.
- Memanggil callback onUploaded saat unggahan berhasil dan menampilkan pesan error bila gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S11. Perbarui pemetaan label status jenis cuti dan status lampiran dokumen

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/status.ts untuk mendefinisikan kamus label jenis cuti LEAVE_TYPE_LABEL ('Tahunan' dan 'Khusus') serta helper status label kelengkapan lampiran dokumen (surat dokter dan surat keterangan resmi) agar dapat ditampilkan secara konsisten pada tabel daftar dan panel status.

**Alasan:** Memenuhi label deskripsi status dan tipe pengajuan cuti serta kelengkapan dokumen surat dokter (LV-011) dan surat keterangan (LV-012).

```tsx
export const LEAVE_TYPE_LABEL: Record<string, string> = {
  tahunan: 'Tahunan',
  khusus: 'Khusus',
};

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: 'Menunggu',
  APPROVED: 'Disetujui',
  REJECTED: 'Ditolak',
};
```

**Kriteria penerimaan:**

- LEAVE_TYPE_LABEL memetakan 'tahunan' ke 'Tahunan' dan 'khusus' ke 'Khusus'.
- STATUS_LABEL tetap mempertahankan nilai pemetaan Menunggu, Disetujui, dan Ditolak.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tampilkan jenis cuti dan tautan status dokumen pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveList untuk menyertakan kolom Jenis cuti (Tahunan/Khusus menggunakan LEAVE_TYPE_LABEL) dan menampilkan status dokumen lampiran yang sudah terunggah (surat dokter untuk LV-011, surat keterangan untuk LV-012, dan undangan acara keluarga untuk LV-013) di bawah catatan pengajuan.

**Alasan:** Pengguna (karyawan/atasan) perlu melihat tipe cuti serta status tautan dokumen surat dokter dan undangan acara keluarga yang telah diunggah pada daftar permintaan cuti.

```tsx
import { LEAVE_TYPE_LABEL, STATUS_LABEL, formatRange } from './status';

// Pada thead:
<th scope="col">Jenis</th>

// Pada tbody <tr>:
<td>{LEAVE_TYPE_LABEL[r.leaveType ?? 'tahunan'] ?? r.leaveType}</td>
<td className="leave-muted">
  {r.reviewNote || '—'}
  {r.medicalCertificate && <div><a href={r.medicalCertificate} target="_blank" rel="noreferrer">Surat Dokter</a></div>}
  {r.officialLetter && <div><a href={r.officialLetter} target="_blank" rel="noreferrer">Surat Keterangan</a></div>}
  {r.familyEventInvitation && <div><a href={r.familyEventInvitation} target="_blank" rel="noreferrer">Undangan Acara</a></div>}
</td>
```

**Kriteria penerimaan:**

- Tabel memiliki kolom 'Jenis' yang menampilkan label yang sesuai.
- Tautan berkas surat dokter tampil jika medicalCertificate ada pada data pengajuan.
- Tautan berkas undangan acara keluarga tampil jika familyEventInvitation ada pada data pengajuan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen formulir unggah surat keterangan resmi

**CREATE** `frontend/features/leave/surat-keterangan-upload-form.tsx` · `SuratKeteranganUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen SuratKeteranganUploadForm bagi karyawan untuk menyelesaikan user task LV-012 ('Unggah surat keterangan'). Menerima actorId, requestId, dan callback onUploaded, serta memanggil fungsi api.uploadSuratKeterangan dengan penanganan loading state dan penanganan error.

**Alasan:** Diperlukan form UI khusus bagi karyawan untuk mengunggah dokumen surat keterangan resmi pada cabang cuti dinas/urusan resmi.

```tsx
import { FormEvent, useState } from 'react';
import { APIError, uploadSuratKeterangan, type LeaveRequest } from '@/lib/api';

interface SuratKeteranganUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function SuratKeteranganUploadForm({ actorId, requestId, onUploaded }: SuratKeteranganUploadFormProps) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await uploadSuratKeterangan(actorId, requestId, fileUrl);
      onUploaded(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat keterangan.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`resmi-${requestId}`}>Unggah Surat Keterangan Resmi</label>
      <input id={`resmi-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Surat Keterangan'}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan input teks URL dengan validasi required.
- Memanggil uploadSuratKeterangan dengan actorId, requestId, dan fileUrl saat form disubmit.
- Memanggil callback onUploaded saat unggahan berhasil dan menangani error jika gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen formulir unggah undangan acara keluarga

**CREATE** `frontend/features/leave/event-invitation-upload-form.tsx` · `EventInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen EventInvitationUploadForm bagi karyawan untuk menyelesaikan user task LV-013 ('Unggah undangan acara'). Menerima actorId, requestId, dan callback onUploaded, serta memanggil fungsi api.uploadEventInvitation.

**Alasan:** Diperlukan formulir UI bagi karyawan untuk mengunggah dokumen undangan acara keluarga pada cabang acara keluarga.

```tsx
import { FormEvent, useState } from 'react';
import { APIError, uploadEventInvitation, type LeaveRequest } from '@/lib/api';

interface EventInvitationUploadFormProps {
  actorId: string;
  requestId: string;
  onUploaded: (updated: LeaveRequest) => void;
}

export function EventInvitationUploadForm({ actorId, requestId, onUploaded }: EventInvitationUploadFormProps) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await uploadEventInvitation(actorId, requestId, fileUrl);
      onUploaded(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah undangan acara.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <label htmlFor={`invite-${requestId}`}>Unggah Undangan Acara</label>
      <input id={`invite-${requestId}`} type="url" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} placeholder="https://..." />
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Undangan Acara'}</button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan input tautan URL dokumen undangan acara keluarga.
- Memanggil fungsi uploadEventInvitation dari api.ts saat disubmit.
- Memanggil callback onUploaded saat pengunggahan berkas berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan gaya CSS untuk formulir upload lampiran dokumen dan indikator rekan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13, S14

Perbarui frontend/features/leave/leave.css untuk menambahkan tata letak dan kelas CSS bagi formulir pengunggahan dokumen (.leave-upload-form, input, tombol, serta penanganan error) yang digunakan oleh layar surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara keluarga (LV-013), serta styling pemberitahuan jadwal bentrok (.leave-teammates-alert, .leave-teammates-title, .leave-teammates-list) menggunakan variabel desain yang ada.

**Alasan:** Menyediakan visual styling terpadu yang konsisten untuk semua formulir unggah lampiran dokumen dan kotak status peringatan jadwal tim.

```css
.leave-upload-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}

.leave-upload-form input[type="url"] {
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
}

.leave-teammates-alert {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  border-radius: var(--radius);
  font-size: 0.875rem;
  color: var(--color-pending);
}

.leave-teammates-list {
  margin: 4px 0 0;
  padding-left: 20px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-upload-form dan turunannya menerapkan token warna (--color-surface, --color-line, --radius) secara tepat untuk layar form LV-011, LV-012, dan LV-013.
- Kelas .leave-teammates-alert menggunakan variabel --color-pending-bg dan --color-pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji pembuatan permohonan cuti untuk jenis tahunan dan khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian pembentukan NewRequest dengan jenis cuti tahunan dan jenis cuti khusus. Memastikan bahwa jenis cuti tahunan berhasil dibuat dengan benar dan jenis cuti khusus dengan opsi lampiran berhasil tervalidasi pada domain.

**Alasan:** Sesuai keputusan C1 dan checklist test.branches, domain perlu memverifikasi inisialisasi LeaveRequest baru dengan parameter leaveType ('tahunan' dan 'khusus').

```go
func TestNewRequestLeaveTypes(t *testing.T) {
	// Tahunan
	reqTahunan, err := NewRequest(rina, day(17), day(19), "Cuti biasa", LeaveTypeTahunan, false, false, false, now)
	if err != nil || reqTahunan.LeaveType != LeaveTypeTahunan {
		t.Fatalf("want LeaveTypeTahunan, got %v err %v", reqTahunan.LeaveType, err)
	}

	// Khusus dengan lampiran sakit
	reqKhusus, err := NewRequest(rina, day(17), day(19), "Sakit keras", LeaveTypeKhusus, true, false, false, now)
	if err != nil || reqKhusus.LeaveType != LeaveTypeKhusus {
		t.Fatalf("want LeaveTypeKhusus, got %v err %v", reqKhusus.LeaveType, err)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan LeaveTypeTahunan sukses tanpa mewajibkan opsi dokumen.
- NewRequest dengan LeaveTypeKhusus dan minimal satu opsi lampiran (docSakit=true) sukses dibuat.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Uji Service.Submit memproses jenis cuti khusus dan opsi dokumen

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menyesuaikan dan menambahkan pengujian pada Service.Submit ketika menerima input jenis cuti khusus dengan opsi dokumen, memastikan data tersimpan pada store dan trace pengajuan dicatat.

**Alasan:** Sesuai keputusan C1 dan C2 pada service_test.go serta checklist test.branches untuk memvalidasi aliran use case Submit saat menangani jenis cuti khusus.

```go
func TestSubmitKhususStoresTheRequest(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17",
		EndDate: "2026-11-19",
		Reason: "Cuti sakit",
		LeaveType: domain.LeaveTypeKhusus,
		LampiranSakit: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != domain.LeaveTypeKhusus || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Service.Submit dengan LeaveTypeKhusus dan LampiranSakit=true berhasil menyimpan permintaan dengan status SUBMITTED.
- Store mencatat trace submit yang sesuai pada Log.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Uji endpoint HTTP pengajuan cuti dengan payload jenis cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian request POST /api/v1/leave-requests dengan menyertakan payload jenis cuti ('khusus') dan dokumen lampiran, memastikan response 201 Created dan field jenis cuti terisi.

**Alasan:** Sesuai keputusan C1 pada handler_test.go dan checklist test.branches untuk HTTP layer.

```go
func TestSubmitKhususEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit flu","leaveType":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["leaveType"] != "khusus" {
		t.Fatalf("expected leaveType khusus, got %v", data["leaveType"])
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan leaveType khusus mengembalikan status HTTP 201 Created.
- Body response data memuat atribut leaveType bernilai 'khusus'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Uji variasi kombinasi lampiran cuti khusus dan validasi guard domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Menambahkan pengujian branch kondisi lampiran cuti khusus (sakit, urusan resmi, acara keluarga) dan boundary condition jika jenis khusus dipilih tanpa ada satupun dokumen yang dicentang (menghasilkan ErrAttachmentRequired), serta jenis cuti yang tidak valid (ErrInvalidLeaveType).

**Alasan:** Memenuhi checklist test.branches untuk keputusan gateway GW-LV-DOK-SPLIT (C2), memastikan edge condition pengajuan khusus tanpa lampiran ditolak dan setiap outcome kombinasi dokumen dapat diproses.

```go
func TestNewRequestKhususAttachmentValidation(t *testing.T) {
	// Khusus tanpa lampiran apa pun harus ditolak
	_, err := NewRequest(rina, day(17), day(19), "Alasan", LeaveTypeKhusus, false, false, false, now)
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}

	// Invalid leave type
	_, err = NewRequest(rina, day(17), day(19), "Alasan", LeaveType("invalid"), false, false, false, now)
	if !errors.Is(err, ErrInvalidLeaveType) {
		t.Fatalf("want ErrInvalidLeaveType, got %v", err)
	}

	// Tiap branch: urusan resmi & acara keluarga
	_, err = NewRequest(rina, day(17), day(19), "Urusan resmi", LeaveTypeKhusus, false, true, false, now)
	if err != nil { t.Fatalf("unexpected error for urusan resmi: %v", err) }
	_, err = NewRequest(rina, day(17), day(19), "Acara keluarga", LeaveTypeKhusus, false, false, true, now)
	if err != nil { t.Fatalf("unexpected error for acara keluarga: %v", err) }
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrAttachmentRequired saat LeaveTypeKhusus dipilih tetapi ketiga opsi lampiran bernilai false.
- NewRequest berhasil saat lampiran_urusan_resmi bernilai true atau lampiran_acara_keluarga bernilai true.
- NewRequest menolak jenis cuti di luar tahunan dan khusus dengan ErrInvalidLeaveType.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S20. Uji eksekusi otomatis pemeriksaan jadwal tim (LV-030) pada cuti tahunan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Menguji use case Service.Submit untuk cuti tahunan (default path) yang secara otomatis menjalankan pengecekan jadwal tim (TraceCheckSchedule / LV-030) tanpa menolak pengajuan meskipun terdapat rekan tim yang cuti bersamaan.

**Alasan:** Sesuai perubahan C3 (INSERT_TASK Periksa jadwal tim) dan checklist test.flow untuk menguji automated task dan logging trace.

```go
func TestSubmitTahunanExecutesTeamScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17",
		EndDate: "2026-11-19",
		Reason: "Liburan akhir tahun",
		LeaveType: domain.LeaveTypeTahunan,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("expected StatusSubmitted, got %v", got.Status)
	}
	// Memastikan trace LV-030 tercatat saat submit tahunan
	foundCheckTrace := false
	for _, evt := range store.Log {
		if evt.Trace == domain.TraceCheckSchedule {
			foundCheckTrace = true
			break
		}
	}
	if !foundCheckTrace {
		t.Fatalf("expected trace LV-030 recorded, logs: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Submit pengajuan cuti tahunan berhasil dan status tetap SUBMITTED.
- Store mencatat trace LV-030 (TraceCheckSchedule) pada event log.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Uji LeaveReviewPanel menampilkan informasi rekan tim dengan cuti bersamaan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menguji komponen LeaveReviewPanel untuk memastikan bahwa ketika permintaan cuti memiliki data overlappingTeammates, komponen menampilkan peringatan dan daftar nama rekan yang cuti pada tanggal yang sama.

**Alasan:** Sesuai keputusan C3 dan checklist test.ui untuk memastikan antarmuka peninjauan memperlihatkan data rekan tim yang overlapping dari service task LV-030.

```tsx
it("displays overlapping teammates when present", () => {
  const reqWithTeammates: api.LeaveRequest = {
    ...base,
    overlappingTeammates: [
      { employeeName: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-18T00:00:00Z" },
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithTeammates]} onDecided={vi.fn()} />);

  expect(screen.getByRole("status")).toHaveTextContent("Rekan tim yang cuti di tanggal sama:");
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan kontainer status rekan tim jika overlappingTeammates tidak kosong.
- Nama rekan tim yang cuti bersamaan tampil pada dokumen.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji usecase pengunggahan surat dokter dan validasi otorisasi pemilik

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S15

Menguji method UploadDoctorCertificate pada Service: memastikan file URL surat dokter tersimpan, trace LV-011 tercatat, dan akses ditolak (ErrForbidden) bila dipanggil oleh aktor selain pemilik pengajuan.

**Alasan:** Memenuhi checklist test.flow untuk C4: menguji transisi unggah surat dokter, permission check, dan penolakan pada aktor yang salah.

```go
func TestUploadDoctorCertificate(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit",
		LeaveType: domain.LeaveTypeKhusus, LampiranSakit: true,
	})

	// Aktor lain tidak boleh mengunggah surat dokter
	_, err := svc.UploadDoctorCertificate(context.Background(), "e-dimas", created.ID, "https://example.com/doc.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pemilik berhasil mengunggah
	updated, err := svc.UploadDoctorCertificate(context.Background(), "e-rina", created.ID, "https://example.com/doc.pdf")
	if err != nil || updated.MedicalCertificate == nil || *updated.MedicalCertificate != "https://example.com/doc.pdf" {
		t.Fatalf("upload failed: %v %+v", err, updated)
	}
}
```

**Kriteria penerimaan:**

- UploadDoctorCertificate mengembalikan ErrForbidden jika actorID bukan pemilik cuti.
- UploadDoctorCertificate memperbarui MedicalCertificate dan mencatat trace LV-011 pada store.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S23. Uji komponen DoctorCertificateUploadForm untuk upload surat dokter

**CREATE** `frontend/features/leave/doctor-certificate-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Membuat pengujian komponen UI DoctorCertificateUploadForm: memastikan pengisian URL berkas, pemanggilan uploadDoctorCertificate API dengan parameter yang sesuai, penanganan disabled button saat busy, dan rendering pesan error jika API gagal.

**Alasan:** Sesuai keputusan C4 dan checklist test.ui untuk memvalidasi interaksi formulir unggah surat dokter LV-011.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorCertificateUploadForm } from "./doctor-certificate-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("DoctorCertificateUploadForm", () => {
  it("uploads the doctor certificate URL", async () => {
    const uploadMock = vi.spyOn(api, "uploadDoctorCertificate").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onUploaded = vi.fn();
    render(<DoctorCertificateUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Unggah Surat Dokter"), "https://example.com/surat.pdf");
    await user.click(screen.getByRole("button", { name: "Kirim Surat Dokter" }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/surat.pdf");
    expect(onUploaded).toHaveBeenCalledWith({ id: "r1" });
  });
});
```

**Kriteria penerimaan:**

- DoctorCertificateUploadForm memanggil uploadDoctorCertificate saat form di-submit dengan input URL.
- Callback onUploaded dipanggil setelah permintaan API berhasil.
- Pesan error tampil dalam alert jika uploadDoctorCertificate melempar error.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Uji usecase pengunggahan surat keterangan resmi dan verifikasi jejak LV-012

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S15

Menguji method UploadSuratKeterangan pada Service untuk memastikan pengunggahan surat keterangan berhasil memperbarui field OfficialLetter, mencatat event trace LV-012, dan menolak aktor non-pemilik.

**Alasan:** Memenuhi checklist test.flow untuk C5 sesuai spesifikasi task LV-012.

```go
func TestUploadSuratKeterangan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas",
		LeaveType: domain.LeaveTypeKhusus, LampiranUrusanResmi: true,
	})

	// Pemilik mengunggah surat keterangan resmi
	updated, err := svc.UploadSuratKeterangan(context.Background(), "e-rina", created.ID, "https://example.com/resmi.pdf")
	if err != nil || updated.OfficialLetter == nil || *updated.OfficialLetter != "https://example.com/resmi.pdf" {
		t.Fatalf("upload surat keterangan failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- UploadSuratKeterangan menyimpan URL berkas resmi pada OfficialLetter.
- Store mencatat trace LV-012 saat pengunggahan berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S25. Uji komponen SuratKeteranganUploadForm untuk upload surat keterangan resmi

**CREATE** `frontend/features/leave/surat-keterangan-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Membuat pengujian unit komponen UI SuratKeteranganUploadForm: memastikan pengisian URL dokumen surat keterangan memicu uploadSuratKeterangan dengan benar dan menampilkan indikator loading serta callback sukses.

**Alasan:** Sesuai keputusan C5 dan checklist test.ui untuk komponen unggah surat keterangan LV-012.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SuratKeteranganUploadForm } from "./surat-keterangan-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("SuratKeteranganUploadForm", () => {
  it("submits the official letter URL", async () => {
    const uploadMock = vi.spyOn(api, "uploadSuratKeterangan").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onUploaded = vi.fn();
    render(<SuratKeteranganUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Unggah Surat Keterangan Resmi"), "https://example.com/resmi.pdf");
    await user.click(screen.getByRole("button", { name: "Kirim Surat Keterangan" }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/resmi.pdf");
    expect(onUploaded).toHaveBeenCalledWith({ id: "r1" });
  });
});
```

**Kriteria penerimaan:**

- SuratKeteranganUploadForm memanggil uploadSuratKeterangan dengan actorId, requestId, dan fileUrl yang sesuai.
- Komponen merespons status error dengan menampilkan role alert bila terjadi kegagalan API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Uji endpoint HTTP pengunggahan undangan acara keluarga dan penolakan error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menguji rute POST /api/v1/leave-requests/{id}/attachments/event-invitation pada handler: skenario sukses oleh pemilik pengajuan, status 400 jika file URL kosong, dan status 403 Forbidden jika diakses oleh aktor yang tidak berhak.

**Alasan:** Memenuhi checklist test.flow untuk C6 (LV-013) di level adapter HTTP.

```go
func TestUploadEventInvitationEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Nikahan","leaveType":"khusus","lampiranAcaraKeluarga":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	id := body["data"].(map[string]any)["id"].(string)

	// Forbidden jika aktor lain
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/event-invitation", "e-dimas", `{"fileUrl":"https://invite.url"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Sukses oleh pemilik
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/event-invitation", "e-rina", `{"fileUrl":"https://invite.url"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST ke endpoint undangan acara keluarga mengembalikan 403 Forbidden bila aktor bukan pemilik.
- POST ke endpoint undangan acara keluarga mengembalikan 200 OK dengan data terupdate bila dipanggil oleh pemilik.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S27. Uji komponen EventInvitationUploadForm untuk upload undangan acara keluarga

**CREATE** `frontend/features/leave/event-invitation-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Membuat pengujian komponen UI EventInvitationUploadForm: memvalidasi input tautan undangan acara keluarga, eksekusi pemanggilan fungsi uploadEventInvitation, dan penanganan feedback error jika pengunggahan gagal.

**Alasan:** Sesuai keputusan C6 dan checklist test.ui untuk antarmuka pengguna task LV-013.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EventInvitationUploadForm } from "./event-invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("EventInvitationUploadForm", () => {
  it("submits the event invitation URL", async () => {
    const uploadMock = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onUploaded = vi.fn();
    render(<EventInvitationUploadForm actorId="e-rina" requestId="r1" onUploaded={onUploaded} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Unggah Undangan Acara"), "https://example.com/undangan.jpg");
    await user.click(screen.getByRole("button", { name: "Kirim Undangan Acara" }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://example.com/undangan.jpg");
    expect(onUploaded).toHaveBeenCalledWith({ id: "r1" });
  });
});
```

**Kriteria penerimaan:**

- EventInvitationUploadForm memanggil uploadEventInvitation dengan parameter yang tepat.
- Input URL tervalidasi dan tombol dinonaktifkan saat pengiriman berlangsung.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Tampilan UI untuk masing-masing cabang unggah dokumen ditangani secara terpisah pada implementasi user task (C4, C5, C6), bukan pada gateway keputusan OR ini sendiri.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S17, S19)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Tugas LV-030 hanya membaca data cuti yang sudah berstatus APPROVED pada rentang tanggal yang sama secara dinamis; tidak ada tabel atau kolom baru yang perlu disimpan permanen selain pencatatan event audit yang sudah didukung tabel leave_events.)
- `INSERT_TASK:LV-030` `state.transition`: belum ditangani
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S20)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S22)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S24)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S26)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S27)

## Asumsi

- Jika jenis cuti tidak dinyatakan secara eksplisit pada pengajuan, default nilainya adalah 'tahunan' sesuai alur BPMN (Tahunan sebagai jalur default).
- Gateway inklusif (OR) memungkinkan pemilihan lebih dari satu jenis lampiran sekaligus (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) saat jenis cuti khusus dipilih.
- Daftar rekan tim yang cutinya disetujui pada periode yang sama diambil dari tabel leave_requests yang berstatus APPROVED dan memiliki irisan tanggal dengan pengajuan yang sedang diproses.
- Data rekan tim yang bertabrakan disajikan kepada atasan pada saat meninjau pengajuan cuti (LV-002).
- Surat dokter diunggah dalam format dokumen/tautan berkas yang disimpan sebagai referensi pada data permintaan cuti.
- Tugas LV-011 hanya dapat dijalankan oleh karyawan pemohon yang mengajukan cuti dengan jenis khusus ketika lampiran_sakit bernilai benar.
- Unggah dokumen surat keterangan dilakukan setelah permohonan cuti bertipe 'khusus' dibuat dengan flag lampiran_urusan_resmi.
- Penyimpanan berkas dokumen dapat berupa URL/path dokumen yang disimpan di metadata atau kolom tersendiri pada database.
- Pengunggahan dokumen undangan acara dilakukan setelah formulir cuti khusus dibuat dan menghasilkan ID pengajuan.
- Format dokumen yang didukung berupa file dokumen umum atau berkas teks/URL lampiran sesuai kebutuhan integrasi file upload.

## Risiko

- Apakah pengunggahan beberapa dokumen pada percabangan inklusif (OR split) dilakukan sekaligus saat pengajuan atau memerlukan endpoint/tabel status berkas tersendiri sebelum masuk ke peninjauan atasan.
- BPMN tidak mendefinisikan secara eksplisit apakah semua lampiran yang dipilih pada gateway inklusif harus sudah diunggah sebelum atasan dapat melakukan tinjauan atau jika pengajuan dapat ditinjau saat salah satu dokumen sudah diunggah.
- BPMN tidak menjelaskan batas waktu atau status kedaluwarsa jika karyawan memilih lampiran cuti khusus namun tidak kunjung mengunggah berkas yang diperlukan.
- Apakah format unggah lampiran harus berupa URL berkas eksternal atau form multipart/file upload langsung ke backend? Implementasi saat ini mengasumsikan URL string sesuai kontrak backend.
- Apakah pengajuan cuti khusus dapat ditinjau oleh atasan sebelum seluruh berkas lampiran yang dipilih selesai diunggah (apakah gateway R2 mewajibkan sinkronisasi backend sebelum status peninjauan dibuka)?
- Diagram BPMN menyebutkan bahwa task LV-030 (Periksa jadwal tim) dan upload lampiran khusus tidak mengubah status pengajuan dari SUBMITTED ke status intermediate khusus (dokumen tetap menunggu review atasan dalam status SUBMITTED). Jika alur di masa depan membutuhkan status pemblokiran terpisah (misalnya 'WAITING_ATTACHMENTS'), CHECK constraint dan model status perlu dimigrasi kembali.
- Jika karyawan memilih lebih dari satu dokumen lampiran pada cuti khusus, sinkronisasi gateway join [R2] di sisi aplikasi harus memastikan permintaan cuti siap ditinjau hanya setelah semua dokumen wajib yang dipilih telah selesai diunggah.

## Temuan reviewer lain

- **medium** (S3, S5): Checklist item INSERT_TASK:LV-030 state.transition belum ditangani secara eksplisit pada rencana langkah. Meskipun task 'Periksa jadwal tim' merupakan service task otomatis yang tidak mengubah status utama dokumen (tetap dalam antrean pengajuan/SUBMITTED), kepastian transisi status dokumen sebelum masuk ke tahap peninjauan perlu ditegaskan dalam usecase atau state machine.
- **low** (S8, S10, S13, S14): Komponen formulir pengunggahan dokumen (DoctorCertificateUploadForm, SuratKeteranganUploadForm, EventInvitationUploadForm) telah dibuat, tetapi integrasi navigasi atau tampilan modal/halaman pada antarmuka karyawan setelah pengajuan cuti khusus belum dinyatakan secara eksplisit pada alur UI utama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- item: a db step cannot address this checklist item (`usecase.branch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestBadLeaveTypeAndDocRequirements`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitThenApprove`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadDoctorCertificate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUploadSuratKeterangan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadEventInvitation`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 168257 tokens · 178 s
