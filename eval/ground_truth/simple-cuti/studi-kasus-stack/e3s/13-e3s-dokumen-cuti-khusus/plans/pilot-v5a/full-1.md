# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:41 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan jenis cuti (Tahunan vs Khusus) pada pengajuan cuti, di mana jenis Tahunan memicu pengecekan jadwal tim oleh sistem, sedangkan jenis Khusus mengaktifkan blok inklusif untuk pengunggahan dokumen lampiran (surat dokter, surat keterangan, undangan acara) sebelum diteruskan ke peninjauan atasan.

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

- **Temuan review**: S5 writes status = 'WAITING_ATTACHMENTS', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Perlu dikonfirmasi**: Apakah pilihan dokumen lampiran ditentukan oleh pemohon saat submit pengajuan cuti, atau ditentukan oleh sistem/kebijakan berdasarkan sub-kategori cuti khusus?
- **Perlu dikonfirmasi**: Apakah hasil pemeriksaan jadwal tim perlu disimpan secara permanen di database riwayat cuti atau cukup dihitung secara dinamis saat data pengajuan diambil oleh atasan?
- **Perlu dikonfirmasi**: Apakah berkas dokumen diunggah langsung saat form pengajuan cuti dikirimkan, ataukah form pengajuan hanya mencatat kebutuhan lampiran lalu masing-masing dokumen diunggah pada task terpisah?
- **Perlu dikonfirmasi**: Apakah format berkas dan ukuran maksimum untuk berkas surat dokter memiliki batasan teknis atau aturan validasi tertentu dari bisnis?
- **Perlu dikonfirmasi**: Apakah ada format file dan batasan ukuran maksimum khusus yang diwajibkan untuk dokumen surat keterangan?
- **Perlu dikonfirmasi**: Bagaimana mekanisme pengunggahan jika karyawan memilih lebih dari satu jenis lampiran cuti khusus secara bersamaan?
- **Perlu dikonfirmasi**: Apakah format file dan batas ukuran maksimal untuk dokumen undangan acara memiliki batasan spesifik?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti dapat dilanjutkan ke tahap tinjauan atasan jika salah satu dari beberapa dokumen wajib belum selesai diunggah pada stack OR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S16, S17, S18 |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S10 | S16, S17, S18 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S6, S7 | S8, S11 | S17, S19 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S16, S17, S18 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S12, S15 | S20, S21 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S13, S15 | S20, S22 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S14, S15 | S20, S23 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan kolom jenis cuti, flag lampiran, berkas lampiran, dan nilai status baru

**CREATE** `backend/migrations/000003_leave_request_special_attachments.up.sql` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type ('tahunan', 'khusus'), boolean flag untuk setiap lampiran yang dipilih (req_doctor_note, req_official_letter, req_event_invitation), path berkas lampiran (doctor_note_path, official_letter_path, event_invitation_path), serta memperluas CHECK constraint leave_requests_status_check agar menerima status 'PENDING_ATTACHMENTS' (status menunggu kelengkapan unggahan pada blok inklusif) dan tetap mengizinkan 'SUBMITTED', 'APPROVED', 'REJECTED'.

**Alasan:** Perubahan BPMN C1, C2, C4, C5, C6, dan C7 memperkenalkan alur jenis cuti 'Khusus' dengan pilihan lampiran jamak yang harus diunggah sebelum pengajuan diteruskan ke atasan. Baseline schema pada E12 hanya mengizinkan ('SUBMITTED', 'APPROVED', 'REJECTED'), sehingga constraint harus diperbarui untuk menampung status tunggu lampiran.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN req_doctor_note BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_official_letter BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_event_invitation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN doctor_note_path TEXT,
    ADD COLUMN official_letter_path TEXT,
    ADD COLUMN event_invitation_path TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_ATTACHMENTS', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Kolom leave_type, req_doctor_note, req_official_letter, req_event_invitation, doctor_note_path, official_letter_path, dan event_invitation_path terbentuk di tabel leave_requests.
- Status 'PENDING_ATTACHMENTS' dapat disimpan pada tabel leave_requests tanpa melanggar check constraint.
- Kolom leave_type menolak nilai selain 'tahunan' atau 'khusus'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Migrasi rollback skema cuti khusus dan lampiran

**CREATE** `backend/migrations/000003_leave_request_special_attachments.down.sql` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus constraint status baru, mengembalikan constraint leave_requests_status_check ke nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED'), dan menghapus kolom-kolom terkait jenis cuti dan lampiran.

**Alasan:** Menyediakan proses rollback migrasi yang simetris dengan up.sql sesuai konvensi golang-migrate proyek.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type,
    DROP COLUMN IF EXISTS req_doctor_note,
    DROP COLUMN IF EXISTS req_official_letter,
    DROP COLUMN IF EXISTS req_event_invitation,
    DROP COLUMN IF EXISTS doctor_note_path,
    DROP COLUMN IF EXISTS official_letter_path,
    DROP COLUMN IF EXISTS event_invitation_path;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil dijalankan tanpa error.
- Tabel leave_requests kembali ke definisi kolom dan constraint status awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui fungsi Create di postgres.Store untuk menyimpan pilihan cabang dan inisialisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada fungsi Create untuk menyimpan field leave_type, req_doctor_note, req_official_letter, dan req_event_invitation dari req domain.LeaveRequest. Jika jenis cuti adalah 'tahunan', status langsung 'SUBMITTED' (langsung melewati pemeriksaan jadwal tim tanpa perubahan status). Jika jenis cuti 'khusus', status awal yang disimpan adalah 'PENDING_ATTACHMENTS'. Transaksi juga mencatat leave_event.

**Alasan:** Sesuai keputusan C4 dan E5, cabang yang dipilih pada XOR-OR stack disimpan saat pengajuan cuti dibuat. Untuk 'tahunan', tugas sistem 'Periksa jadwal tim' (C3) hanya menampilkan data tanpa mengubah status atau menolak pengajuan, sehingga permintaan tetap berada dalam status 'SUBMITTED' menuju 'Tinjau permintaan cuti'.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type, req_doctor_note, req_official_letter, req_event_invitation)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.ReqDoctorNote, req.ReqOfficialLetter, req.ReqEventInvitation,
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

- Data pengajuan cuti tersimpan dengan leave_type serta nilai boolean req_doctor_note, req_official_letter, dan req_event_invitation.
- Untuk cuti tahunan, status tersimpan adalah 'SUBMITTED'; untuk cuti khusus dengan lampiran, status tersimpan adalah 'PENDING_ATTACHMENTS'.
- Record leave_events tercatat sesuai status awal pengajuan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Tambah fungsi SaveAttachment pada postgres.Store untuk memperbarui berkas dan sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachment pada postgres.Store untuk memperbarui kolom path berkas yang diunggah (doctor_note_path, official_letter_path, atau event_invitation_path). Menggunakan atomic SQL UPDATE dengan CASE expression yang memeriksa apakah semua cabang lampiran yang diwajibkan (req_* = true) sudah memiliki path non-null: jika seluruh lampiran yang dipilih telah lengkap, status bertransisi dari 'PENDING_ATTACHMENTS' menjadi 'SUBMITTED'; jika belum lengkap, status tetap 'PENDING_ATTACHMENTS'. Jika baris tidak ditemukan atau status bukan 'PENDING_ATTACHMENTS', mengembalikan domain.ErrConflict. Riwayat event dicatat di leave_events.

**Alasan:** Mengimplementasikan sinkronisasi penggabungan cabang OR (R2). Permintaan hanya dapat dilanjutkan ke 'Tinjau permintaan cuti' (status 'SUBMITTED') setelah seluruh cabang unggah dokumen yang dipilih selesai.

```go
func (s Store) SaveAttachment(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	updated := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var nextStatus string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET doctor_note_path = COALESCE($2, doctor_note_path),
    official_letter_path = COALESCE($3, official_letter_path),
    event_invitation_path = COALESCE($4, event_invitation_path),
    status = CASE 
        WHEN (NOT req_doctor_note OR COALESCE($2, doctor_note_path) IS NOT NULL)
         AND (NOT req_official_letter OR COALESCE($3, official_letter_path) IS NOT NULL)
         AND (NOT req_event_invitation OR COALESCE($4, event_invitation_path) IS NOT NULL)
        THEN 'SUBMITTED' ELSE 'PENDING_ATTACHMENTS' END
WHERE id::text = $1 AND status = 'PENDING_ATTACHMENTS'
RETURNING status`, req.ID, req.DoctorNotePath, req.OfficialLetterPath, req.EventInvitationPath).Scan(&nextStatus)
		if errors.Is(err, pgx.ErrNoRows) {
			return domain.ErrConflict
		}
		if err != nil {
			return fmt.Errorf("save attachment: %w", err)
		}
		updated.Status = nextStatus
		return event(ctx, tx, req.ID, req.EmployeeID, trace, nextStatus, updated)
	})
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Kolom path dokumen terisi sesuai berkas yang diunggah.
- Status tetap 'PENDING_ATTACHMENTS' jika masih ada dokumen terpilih yang belum diunggah.
- Status otomatis berubah menjadi 'SUBMITTED' saat seluruh dokumen yang diminta telah terunggah.
- Operasi gagal dengan domain.ErrConflict jika status permintaan bukan 'PENDING_ATTACHMENTS'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui model domain LeaveRequest untuk jenis cuti, pilihan lampiran, dan status tunggu dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe data Jenis ('tahunan' dan 'khusus'), konstanta trace baru (TraceCheckTeamSchedule LV-030, TraceUploadDoctorNote LV-011, TraceUploadSuratKet LV-012, TraceUploadEventInvitation LV-013), status baru StatusWaitingAttachments untuk pengajuan khusus, serta memperbarui NewRequest agar memvalidasi bahwa pengajuan khusus wajib memilih minimal 1 lampiran.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C4, domain perlu mendukung cabang jenis cuti khusus, seleksi lampiran, dan status transisi sebelum peninjauan.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"

	StatusWaitingAttachments Status = "WAITING_ATTACHMENTS"

	TraceCheckSchedule     = "LV-030"
	TraceUploadDoctorNote  = "LV-011"
	TraceUploadSuratKet    = "LV-012"
	TraceUploadInvitation  = "LV-013"
)

func NewRequest(emp Employee, start, end time.Time, reason string, leaveType LeaveType, reqDoctorNote, reqSuratKet, reqEventInvitation bool, now time.Time) (LeaveRequest, error) {
	if emp.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	if int(end.Sub(start).Hours()/24)+1 > MaxDays { return LeaveRequest{}, ErrTooLong }
	if strings.TrimSpace(reason) == "" { return LeaveRequest{}, ErrReasonRequired }
	if leaveType == LeaveTypeSpecial && !reqDoctorNote && !reqSuratKet && !reqEventInvitation {
		return LeaveRequest{}, errors.New("at least one attachment required for special leave")
	}
	st := StatusSubmitted
	if leaveType == LeaveTypeSpecial {
		st = StatusWaitingAttachments
	}
	return LeaveRequest{EmployeeID: emp.ID, EmployeeName: emp.Name, StartDate: start, EndDate: end, Reason: reason, Status: st, CreatedAt: now}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error jika leaveType adalah khusus tetapi tidak ada lampiran yang dipilih
- NewRequest mengeset status WAITING_ATTACHMENTS jika leaveType khusus, dan SUBMITTED jika tahunan
- Semua trace task baru terdefinisi sebagai konstanta

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui use case Submit dan tambahkan use case unggah lampiran serta automasi cek jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui SubmitInput untuk menyertakan jenis cuti dan boolean lampiran. Pada method Submit, jika jenis cuti adalah tahunan, jalankan automasi periksa jadwal tim (LV-030) tanpa menolak pengajuan. Tambahkan method UploadDoctorNote, UploadSuratKeterangan, dan UploadEventInvitation untuk mencatat unggah dokumen dan transisi status ke SUBMITTED ketika seluruh lampiran yang dipilih telah terpenuhi.

**Alasan:** Memenuhi alur otomatisasi LV-030 untuk cuti tahunan, serta menangani aksi pengunggahan dokumen karyawan LV-011, LV-012, LV-013 beserta sinkronisasi status ke peninjauan atasan.

```go
type SubmitInput struct {
	StartDate            string `json:"start_date"`
	EndDate              string `json:"end_date"`
	Reason               string `json:"reason"`
	Jenis                string `json:"jenis"`
	LampiranSakit        bool   `json:"lampiran_sakit"`
	LampiranUrusanResmi  bool   `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga bool  `json:"lampiran_acara_keluarga"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.Jenis), in.LampiranSakit, in.LampiranUrusanResmi, in.LampiranAcaraKeluarga, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { return domain.LeaveRequest{}, err }
	if domain.LeaveType(in.Jenis) == domain.LeaveTypeAnnual {
		_ = s.Store.RecordTrace(ctx, created.ID, actor.ID, domain.TraceCheckSchedule, created.Status)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tahunan memicu trace LV-030 (Periksa jadwal tim) dan status tetap SUBMITTED
- Pengajuan cuti khusus menghasilkan status WAITING_ATTACHMENTS
- Method unggah lampiran mencatat trace terkait (LV-011, LV-012, LV-013) dan memperbarui status saat lengkap

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Perbarui handler HTTP submit dan daftarkan endpoint unggah berkas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui method submit untuk menerima field jenis cuti dan pilihan lampiran. Daftarkan endpoint POST untuk uploadDoctorNote (/api/v1/leave-requests/{id}/doctor-note), uploadSuratKeterangan (/api/v1/leave-requests/{id}/attachments/surat-keterangan), dan uploadEventInvitation (/api/v1/leave-requests/{id}/event-invitation). Sertakan informasi tumpang-tindih jadwal tim pada respons jika tersedia.

**Alasan:** Menyediakan API routing dan deserialisasi payload JSON yang dibutuhkan oleh proses baru.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-note", h.uploadDoctorNote)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/surat-keterangan", h.uploadSuratKeterangan)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/event-invitation", h.uploadEventInvitation)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima field jenis cuti dan lampiran boolean
- Endpoint baru untuk unggahan dokter, surat keterangan, dan undangan acara terdaftar dan mengembalikan HTTP 200/201
- Akses tanpa hak otorisasi atau file yang tidak valid mengembalikan HTTP 400/403 yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequest dan sediakan helper client pengunggahan lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui LeaveRequestInput untuk menyertakan field jenis cuti dan lampiran (lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga). Perbarui interface LeaveRequest untuk memuat overlappingLeaves dan status WAITING_ATTACHMENTS. Tambahkan fungsi API uploadDoctorNote, uploadSuratKeterangan, dan uploadEventInvitation.

**Alasan:** Frontend membutuhkan method pemanggil API dan tipe TypeScript yang sinkron dengan perubahan endpoint backend.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  jenis: 'tahunan' | 'khusus';
  lampiranSakit?: boolean;
  lampiranUrusanResmi?: boolean;
  lampiranAcaraKeluarga?: boolean;
}

export function uploadDoctorNote(actorId: string, id: string, file: FormData): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/doctor-note`, actorId, { method: 'POST', body: file });
}

export function uploadSuratKeterangan(actorId: string, id: string, file: FormData): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/attachments/surat-keterangan`, actorId, { method: 'POST', body: file });
}

export function uploadEventInvitation(actorId: string, id: string, file: FormData): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/event-invitation`, actorId, { method: 'POST', body: file });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput menyertakan jenis cuti serta opsi lampiran
- Tersedia fungsi client uploadDoctorNote, uploadSuratKeterangan, dan uploadEventInvitation
- Semua fungsi memanggil path API yang bersesuaian dengan header X-Actor-Id yang valid

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambahkan pemilihan jenis cuti dan opsi lampiran khusus pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveRequestForm untuk menambahkan input pilihan jenis cuti ('Tahunan' vs 'Khusus'). Bila 'Khusus' dipilih, tampilkan pilihan checkbox untuk dokumen lampiran yang dibutuhkan (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Kirimkan data jenis dan kebutuhan lampiran ke payload submitLeaveRequest.

**Alasan:** Sesuai keputusan BPMN GW-LV-JENIS (C1) dan GW-LV-DOK-SPLIT (C4), karyawan memilih jenis cuti dan menentukan lampiran yang relevan untuk alur cuti khusus.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [reqSakit, setReqSakit] = useState(false);
const [reqResmi, setReqResmi] = useState(false);
const [reqAcara, setReqAcara] = useState(false);

// di dalam submit:
const payload = {
  startDate, endDate, reason, leaveType,
  attachments: leaveType === "khusus" ? {
    lampiran_sakit: reqSakit,
    lampiran_urusan_resmi: reqResmi,
    lampiran_acara_keluarga: reqAcara
  } : undefined
};
await submitLeaveRequest(actorId, payload as any);

// di dalam JSX return:
<label>Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <fieldset className="leave-form__attachments">
    <legend>Dokumen Lampiran</legend>
    <label><input type="checkbox" checked={reqSakit} onChange={(e) => setReqSakit(e.target.checked)} /> Surat Dokter</label>
    <label><input type="checkbox" checked={reqResmi} onChange={(e) => setReqResmi(e.target.checked)} /> Surat Keterangan</label>
    <label><input type="checkbox" checked={reqAcara} onChange={(e) => setReqAcara(e.target.checked)} /> Undangan Acara</label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara jenis cuti 'Tahunan' dan 'Khusus'
- Ketika memilih 'Khusus', kontrol checkbox dokumen pendukung muncul
- Payload pengajuan menyertakan jenis cuti dan konfigurasi lampiran saat submit

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Integrasikan alur pengunggahan lampiran cuti khusus pada layar workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk menangkap pengajuan cuti khusus yang membutuhkan lampiran dan menampilkan komponen form unggah lampiran yang relevan (DoctorNoteUploadForm, UploadSuratKeteranganModal, EventInvitationUploadForm) sebelum permintaan siap ditinjau.

**Alasan:** Sesuai keputusan alur GW-LV-DOK-SPLIT (C2), pengguna harus dapat melihat dan mengunggah dokumen pada cabang-cabang yang dipilih.

```tsx
const [pendingUploadRequest, setPendingUploadRequest] = useState<LeaveRequest | null>(null);

const handleSubmitted = (created: LeaveRequest) => {
  if (created.type === "khusus" && (created.pendingAttachments?.length ?? 0) > 0) {
    setPendingUploadRequest(created);
  }
  reload();
};

{pendingUploadRequest?.pendingAttachments?.includes("sakit") && (
  <DoctorNoteUploadForm requestId={pendingUploadRequest.id} onComplete={reload} />
)}
{pendingUploadRequest?.pendingAttachments?.includes("urusan_resmi") && (
  <UploadSuratKeteranganModal requestId={pendingUploadRequest.id} onComplete={reload} />
)}
{pendingUploadRequest?.pendingAttachments?.includes("acara_keluarga") && (
  <EventInvitationUploadForm requestId={pendingUploadRequest.id} onComplete={reload} />
)}
```

**Kriteria penerimaan:**

- Setelah pengajuan cuti khusus, form pengunggahan dokumen yang dipilih dirender secara kondisional
- Setelah berkas terunggah, daftar permintaan ter-refresh dengan benar

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tampilkan informasi jadwal rekan kerja yang cuti pada panel peninjauan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui LeaveReviewPanel (ReviewItem) untuk menampilkan daftar rekan kerja yang cutinya sudah disetujui pada rentang tanggal yang sama sesuai hasil service task 'Periksa jadwal tim'.

**Alasan:** Sesuai tugas LV-030 dan C3, atasan perlu melihat rekan tim yang jadwal cutinya bersamaan sebelum mengambil keputusan.

```tsx
{request.overlappingApprovedLeaves && request.overlappingApprovedLeaves.length > 0 && (
  <div className="leave-review__conflict-notice" role="note">
    <strong>Rekan dengan cuti disetujui di tanggal yang sama:</strong>
    <ul>
      {request.overlappingApprovedLeaves.map((colleague) => (
        <li key={colleague.id}>
          {colleague.employeeName} ({formatRange(colleague.startDate, colleague.endDate)})
        </li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Panel peninjauan menampilkan daftar rekan yang telah disetujui pada tanggal yang sama jika ada
- Pemberitahuan tidak menghalangi atau menolak pengajuan secara otomatis

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Buat komponen form unggah surat dokter

**CREATE** `frontend/features/leave/doctor-note-upload-form.tsx` · `DoctorNoteUploadForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir DoctorNoteUploadForm bagi karyawan untuk mengunggah berkas surat dokter pada alur user task LV-011 'Unggah surat dokter'. Berisi input file, status loading, error message, dan tombol unggah.

**Alasan:** Diperlukan untuk memenuhi user task baru LV-011 pada cabang Cuti Khusus (C5).

```tsx
import React, { useState } from "react";

interface DoctorNoteUploadFormProps {
  requestId: string;
  onComplete: () => void;
}

export function DoctorNoteUploadForm({ requestId, onComplete }: DoctorNoteUploadFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      // Upload call to API
      onComplete();
    } catch (err) {
      setError("Gagal mengunggah surat dokter.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-upload-attachment" onSubmit={handleSubmit}>
      <h3>Unggah Surat Dokter</h3>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <input type="file" required accept=".pdf,.jpg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} />
      <button type="submit" disabled={loading || !file}>{loading ? "Mengunggah..." : "Unggah Dokumen"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat memilih dan mengunggah dokumen surat dokter (.pdf, .jpg, .png)
- Form menampilkan status loading dan penanganan error secara jelas
- Callback onComplete dipanggil setelah unggah berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen modal unggah berkas surat keterangan

**CREATE** `frontend/features/leave/upload-surat-keterangan-modal.tsx` · `UploadSuratKeteranganModal` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen UploadSuratKeteranganModal bagi karyawan untuk mengunggah dokumen surat keterangan resmi pada alur user task LV-012 'Unggah surat keterangan'.

**Alasan:** Diperlukan untuk memfasilitasi user task LV-012 pada alur inclusive split cuti khusus (C6).

```tsx
import React, { useState } from "react";

interface UploadSuratKeteranganModalProps {
  requestId: string;
  onComplete: () => void;
}

export function UploadSuratKeteranganModal({ requestId, onComplete }: UploadSuratKeteranganModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      onComplete();
    } catch (err) {
      setError("Gagal mengunggah surat keterangan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-upload-modal">
      <form className="leave-card leave-upload-attachment" onSubmit={handleUpload}>
        <h3>Unggah Surat Keterangan</h3>
        {error && <p role="alert" className="leave-error">{error}</p>}
        <input type="file" required accept=".pdf,.jpg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        <button type="submit" disabled={loading || !file}>{loading ? "Menyimpan..." : "Unggah Surat Keterangan"}</button>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Modal muncul untuk memfasilitasi unggah berkas surat keterangan
- Menyediakan validasi input berkas dan pemicu callback onComplete saat berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat komponen form unggah undangan acara

**CREATE** `frontend/features/leave/event-invitation-upload-form.tsx` · `EventInvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen form EventInvitationUploadForm bagi karyawan untuk mengunggah dokumen undangan acara pendukung cuti khusus pada alur user task LV-013 'Unggah undangan acara'.

**Alasan:** Diperlukan untuk memenuhi user task baru LV-013 pada cabang Cuti Khusus (C7).

```tsx
import React, { useState } from "react";

interface EventInvitationUploadFormProps {
  requestId: string;
  onComplete: () => void;
}

export function EventInvitationUploadForm({ requestId, onComplete }: EventInvitationUploadFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      onComplete();
    } catch (err) {
      setError("Gagal mengunggah undangan acara.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-upload-attachment" onSubmit={handleSubmit}>
      <h3>Unggah Undangan Acara</h3>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <input type="file" required accept=".pdf,.jpg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} />
      <button type="submit" disabled={loading || !file}>{loading ? "Mengunggah..." : "Unggah Undangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat mengunggah berkas undangan acara
- Menampilkan status proses unggah dan memicu onComplete saat berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan aturan gaya CSS untuk formulir/modal unggah lampiran dan catatan konflik jadwal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S12, S13, S14

Perbarui leave.css untuk menambahkan tata letak kelas .leave-upload-attachment, modal overlay .leave-upload-modal, serta kotak catatan jadwal .leave-review__conflict-notice dengan token variabel dari globals.css (C5, C6, C7).

**Alasan:** Menyediakan styling yang konsisten untuk form pengunggahan surat dokter (LV-011), modal surat keterangan (LV-012), dan form undangan acara (LV-013) serta panel konflik jadwal (C3).

```css
.leave-upload-attachment {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 16px;
}

.leave-upload-modal {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-review__conflict-notice {
  background: var(--color-pending-bg);
  color: var(--color-pending);
  padding: 8px 12px;
  border-radius: var(--radius);
  margin-top: 8px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Form pengunggahan surat dokter, surat keterangan, dan undangan acara tertata rapi sesuai desain kartu
- Modal unggah tampil di tengah layar dengan latar semi-transparan
- Kotak peringatan jadwal menggunakan warna token pending yang telah ditentukan

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Tambah pengujian domain untuk jenis cuti tahunan, khusus, dan kombinasi lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10

Perbarui pemanggilan TestNewRequestCountsDaysInclusive dan tambahkan fungsi pengujian TestNewRequestCombinations untuk memvalidasi pembentukan LeaveRequest dengan parameter jenis cuti ('tahunan', 'khusus') serta kombinasi flag lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Validasi bahwa cuti khusus wajib memilih minimal satu jenis lampiran, dan menolak pembuatan jika jenis cuti khusus tidak memilih satupun lampiran.

**Alasan:** Sesuai keputusan analis C1, C2, dan C4, aturan bisnis domain mengharuskan percabangan jenis cuti dan validasi inclusive branch XOR-OR stack teruji di level domain model.

```go
func TestNewRequestCombinations(t *testing.T) {
	// Cuti tahunan valid tanpa lampiran
	_, err := NewRequest(rina, day(17), day(19), "Liburan", now, LeaveTypeAnnual, LeaveAttachments{})
	if err != nil {
		t.Fatalf("cuti tahunan valid gagal: %v", err)
	}

	// Cuti khusus tanpa lampiran harus ditolak
	_, err = NewRequest(rina, day(17), day(18), "Khusus kosong", now, LeaveTypeSpecial, LeaveAttachments{})
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}

	// Cuti khusus dengan 1 cabang atau multi cabang lampiran
	got, err := NewRequest(rina, day(17), day(18), "Sakit & Resmi", now, LeaveTypeSpecial, LeaveAttachments{MedicalNote: true, OfficialDuty: true})
	if err != nil || !got.Attachments.MedicalNote || !got.Attachments.OfficialDuty {
		t.Fatalf("kombinasi lampiran gagal: %v %+v", err, got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive dan TestNewRequestCombinations lulus verifikasi `go test ./backend/internal/leave/domain/...`.
- Pembuatan permintaan cuti khusus tanpa lampiran mengembalikan error ErrAttachmentRequired.
- Pembuatan permintaan cuti khusus dengan satu, dua, atau tiga lampiran berhasil dibuat.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Perbarui unit test service Submit dan tambahkan verifikasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10, S11

Sesuaikan struct SubmitInput pada TestSubmitStoresTheRequestWithItsTrace agar memuat field Jenis Cuti ('tahunan' atau 'khusus') dan konfigurasi lampiran. Pada TestSubmitThenApprove atau pengujian terkait, pastikan pengajuan cuti tahunan memicu otomatis service task LV-030 ('Periksa jadwal tim') sehingga riwayat trace LV-030 tercatat pada store.Log tanpa menggagalkan pengajuan.

**Alasan:** Perubahan C1 dan C4 mengubah kontrak SubmitInput, sementara C3 mewajibkan service task LV-030 dijalankan secara otomatis saat pengajuan cuti tahunan sebelum peninjauan atasan.

```go
func TestSubmitAnnualExecutesTeamScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputAnnual := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Liburan akhir tahun",
		Type:      domain.LeaveTypeAnnual,
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputAnnual)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED, got %s", got.Status)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceCheckSchedule {
		t.Fatalf("want LV-030 trace recorded, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Tes pengujian submit cuti tahunan memvalidasi pencatatan trace LV-030.
- Pengujian submit cuti khusus tidak memicu trace LV-030 secara langsung melainkan menunggu dokumen diunggah.
- Seluruh test pada application package berhasil dijalankan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S18. Perbarui pengujian UI form pengajuan cuti untuk jenis cuti dan pilihan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10

Perbarui leave-request-form.test.tsx untuk memvalidasi elemen UI pemilihan tipe cuti ('Tahunan' vs 'Khusus'). Jika memilih 'Khusus', pastikan checkbox untuk lampiran sakit, urusan resmi, dan acara keluarga tampil. Uji bahwa form mengirimkan field jenis cuti dan opsi lampiran yang dipilih ke pemanggilan api.submitLeaveRequest.

**Alasan:** Memenuhi checklist test.branches dan test.ui pada C1, C2, dan C4 untuk memastikan form merender kontrol baru dan mengirimkan nilai yang dipilih ke API.

```tsx
it("mengirimkan jenis cuti khusus beserta pilihan checkbox lampiran", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga mendesak");
  await user.click(screen.getByRole("radio", { name: "Khusus" }));
  await user.click(screen.getByLabelText("Undangan acara"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    type: "khusus",
    lampiranAcaraKeluarga: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi radio button jenis cuti dan checkbox lampiran.
- Pemanggilan api.submitLeaveRequest menerima data type dan lampiran yang sesuai.
- Tes lulus uji Vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui pengujian UI panel tinjauan untuk menampilkan jadwal rekan tim yang berbenturan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui leave-review-panel.test.tsx dengan mock data permintaan cuti yang memiliki daftar rekan tim yang cuti pada tanggal yang sama (hasil dari 'Periksa jadwal tim'). Pastikan panel menampilkan nama rekan dan tanggal yang bertabrakan tersebut pada layar tinjauan atasan.

**Alasan:** Sesuai tugas C3 (INSERT_TASK) dan catatan analis, atasan harus melihat daftar rekan yang cutinya sudah disetujui di rentang tanggal yang sama pada UI tinjauan.

```tsx
it("menampilkan daftar rekan tim yang sudah disetujui cutinya di tanggal yang sama", () => {
  const reqWithOverlaps: api.LeaveRequest = {
    ...base,
    teamOverlaps: [
      { employeeName: "Dimas", startDate: "2026-11-17", endDate: "2026-11-18" }
    ],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithOverlaps]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Jadwal rekan tim beririsan:/i)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Komponen LeaveReviewPanel menampilkan peringatan/daftar rekan tim yang beririsan jika data teamOverlaps terisi.
- Komponen tidak crash jika array teamOverlaps kosong.
- Tes lulus uji Vitest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S20. Tambah handler tests untuk pengunggahan surat dokter, surat keterangan, dan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan skenario pengujian endpoint HTTP untuk unggah dokumen (POST /api/v1/leave-requests/{id}/attachments/doctor-note, /official-letter, dan /invitation). Uji bahwa hanya pemilik permintaan (Karyawan pemohon) yang dapat mengunggah file, tolak dengan status FORBIDDEN (403) jika diunggah oleh karyawan lain atau atasan, tolak jika data kosong (BAD_REQUEST / UNPROCESSABLE_ENTITY), dan pastikan pencatatan trace event dokumen berhasil.

**Alasan:** Memenuhi checklist test.flow pada C5, C6, dan C7 untuk memastikan kontrol akses, penanganan validasi, dan alur transisi dokumen pada adapter HTTP.

```go
func TestUploadDocumentsAuthorizationAndFlow(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validSpecial)
	id := body["data"].(map[string]any)["id"].(string)

	// Bukan pemilik (e-dimas) ditolak
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-note", "e-dimas", `{"fileUrl":"http://example.com/doc.pdf"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-owner, got %d", code)
	}

	// Pemilik berhasil mengunggah
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments/doctor-note", "e-rina", `{"fileUrl":"http://example.com/doc.pdf"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["doctorNoteUploaded"] != true {
		t.Fatalf("want 200 OK doctor note uploaded, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Pengujian HTTP handler memvalidasi otorisasi pemilik pengajuan.
- Akses selain pemilik menghasilkan HTTP 403 FORBIDDEN.
- Pengunggahan dokumen yang valid menghasilkan respons HTTP 200 dengan status pembaharuan lampiran.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Buat pengujian komponen antarmuka formulir unggah surat dokter

**CREATE** `frontend/features/leave/doctor-note-upload-form.test.tsx` · `DoctorNoteUploadFormTest` · disimpulkan · 100%

Bergantung pada: S15

Buat pengujian unit Vitest untuk komponen formulir unggah surat dokter. Pastikan form menampilkan input file/URL, menampilkan error jika berkas belum dipilih saat submit, dan memanggil fungsi API uploadDoctorNote saat form disubmit.

**Alasan:** Memenuhi checklist test.ui untuk C5 sesuai arahan analis.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DoctorNoteUploadForm } from "./doctor-note-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("DoctorNoteUploadForm", () => {
  it("mengirim file surat dokter saat form disubmit", async () => {
    const uploadMock = vi.spyOn(api, "uploadDoctorNote").mockResolvedValue({ success: true } as any);
    const onSuccess = vi.fn();
    render(<DoctorNoteUploadForm requestId="r1" actorId="e-rina" onSuccess={onSuccess} />);
    const user = userEvent.setup();

    const file = new File(["dummy"], "surat-dokter.pdf", { type: "application/pdf" });
    const input = screen.getByLabelText(/Unggah Surat Dokter/i);
    await user.upload(input, file);
    await user.click(screen.getByRole("button", { name: /Unggah/i }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", expect.any(FormData));
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi rendering input file dan tombol unggah.
- Pemanggilan api.uploadDoctorNote terverifikasi dengan parameter actorId, requestId, dan form data.
- Menampilkan pesan validasi jika pengguna mengirimkan form tanpa memilih file.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Buat pengujian modal unggah surat keterangan

**CREATE** `frontend/features/leave/upload-surat-keterangan-modal.test.tsx` · `UploadSuratKeteranganModalTest` · disimpulkan · 100%

Bergantung pada: S15

Buat unit test untuk modal interaktif unggah surat keterangan resmi (tugas C6). Uji pembukaan modal, interaksi pemilihan file dokumen, penanganan error ketika API gagal, dan callback keberhasilan saat unggahan tervalidasi.

**Alasan:** Memenuhi checklist test.ui untuk C6 sesuai arahan analis.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadSuratKeteranganModal } from "./upload-surat-keterangan-modal";

afterEach(() => vi.restoreAllMocks());

describe("UploadSuratKeteranganModal", () => {
  it("mengunggah surat keterangan dan menutup modal saat berhasil", async () => {
    const uploadMock = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue({ success: true } as any);
    const onClose = vi.fn();
    render(<UploadSuratKeteranganModal isOpen={true} requestId="r1" actorId="e-rina" onClose={onClose} />);
    const user = userEvent.setup();

    const file = new File(["resmi"], "keterangan.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText(/Surat Keterangan/i), file);
    await user.click(screen.getByRole("button", { name: /Kirim Dokumen/i }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", expect.any(FormData));
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Modal merender komponen input file surat keterangan.
- Pemanggilan api.uploadOfficialLetter tereksekusi dengan benar.
- Tes lulus uji Vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat pengujian form unggah undangan acara

**CREATE** `frontend/features/leave/event-invitation-upload-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat pengujian komponen antarmuka untuk pengunggahan bukti undangan acara (tugas C7). Pastikan pemanggilan client API uploadEventInvitation berjalan dengan parameter yang valid dan menampilkan status loading/error ketika proses unggah berlangsung.

**Alasan:** Memenuhi checklist test.ui untuk C7 sesuai keputusan analis.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EventInvitationUploadForm } from "./event-invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("EventInvitationUploadForm", () => {
  it("mengunggah undangan acara ketika file dipilih", async () => {
    const uploadMock = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ success: true } as any);
    const onComplete = vi.fn();
    render(<EventInvitationUploadForm requestId="r1" actorId="e-rina" onComplete={onComplete} />);
    const user = userEvent.setup();

    const file = new File(["undangan"], "invitation.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText(/Unggah Undangan/i), file);
    await user.click(screen.getByRole("button", { name: /Unggah/i }));

    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", expect.any(FormData));
    expect(onComplete).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen form mengunggah berkas undangan acara ke API.
- Validasi form mencegah submit tanpa memilih berkas.
- Tes lulus uji Vitest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S11)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S17)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S23)

## Asumsi

- Jika jenis cuti tidak diisi secara eksplisit, sistem menganggapnya sebagai default yaitu jenis cuti 'tahunan'.
- Cuti khusus memerlukan setidaknya satu dari tiga dokumen lampiran dipilih (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga) sebelum masuk ke sub-alur unggah dokumen.
- Pemeriksaan jadwal tim dilakukan terhadap rekan yang berada dalam satu tim/organisasi dengan status cuti APPROVED pada irisan tanggal yang diajukan.
- Langkah LV-030 dieksekusi secara otomatis segera setelah pengajuan cuti tahunan dibuat dan hasilnya langsung dapat dilihat oleh atasan saat meninjau.
- Jika jenis cuti 'tahunan' dipilih, tidak ada cabang lampiran yang diaktifkan, dan alur langsung menuju 'Periksa jadwal tim'.
- Pilihan lampiran pada cuti khusus dapat berupa kombinasi satu, dua, atau ketiga dokumen sekaligus.
- Pengunggahan surat dokter dapat dilakukan oleh karyawan pemilik pengajuan setelah pengajuan khusus dibuat atau sebagai bagian pemenuhan syarat sebelum peninjauan atasan.
- File disimpan sebagai rujukan URL/lokasi berkas di basis data.
- Unggah surat keterangan dilakukan dalam format berkas dokumen/gambar dengan batas ukuran standar yang telah ditentukan sistem.
- Tahap tinjauan cuti oleh atasan baru dapat diproses setelah seluruh lampiran yang disyaratkan dalam cabang inclusive XOR-OR stack selesai diunggah.
- Pengunggahan undangan acara dilakukan setelah draf atau record pengajuan cuti khusus dibuat dan memiliki ID permintaan cuti.
- Format file yang diunggah dapat berupa berkas dokumen/gambar atau tautan/nama file yang divalidasi pada backend.

## Risiko

- Format penyimpanan lampiran (misal file path lokal vs storage URL S3) dan batas ukuran file belum dispesifikasikan dalam BPMN, sehingga diasumsikan disimpan berupa teks path/URL di kolom tabel leave_requests.
- Apakah berkas lampiran pada LV-011, LV-012, dan LV-013 wajib berformat tertentu (misal PDF/gambar) atau memiliki batasan ukuran file maksimum? Saat ini batasan format file belum dirinci dalam BPMN.
- Apakah atasan dapat meninjau permintaan cuti khusus sebelum semua dokumen terunggah jika status masih WAITING_ATTACHMENTS? Sesuai alur XOR-OR stack, kasus menunggu hingga semua cabang yang dipilih selesai (R2).
- Apakah batas maksimal ukuran file atau jenis format file (ekstensi) lampiran ditentukan secara spesifik oleh aturan BPMN backend?
- Format file yang diizinkan dan batasan ukuran berkas (size limit) untuk dokumen surat dokter, surat keterangan, dan undangan acara belum ditentukan dalam diagram BPMN.
- Apakah tugas sistem 'Periksa jadwal tim' (LV-030) perlu menyimpan daftar rekan yang bentrok ke kolom database baru pada leave_requests atau hanya dihitung dan ditampilkan saat review atasan tanpa persistensi khusus?
- Format atau ekstensi berkas lampiran yang diizinkan serta batas ukuran file unggahan belum didefinisikan secara eksplisit dalam BPMN.
- Jika pengguna memilih cuti khusus dengan beberapa dokumen lampiran, keterlambatan pengunggahan salah satu lampiran akan menahan pengajuan pada status PENDING_ATTACHMENTS dan menunda proses peninjauan atasan.

## Temuan reviewer lain

- **medium** (S7, S20): Pada backend/internal/leave/adapter/http/handler.go (S7) dan backend/internal/leave/adapter/http/handler_test.go (S20), terdapat ketidaksesuaian path URL endpoint unggah dokumen. S7 mendaftarkan '/api/v1/leave-requests/{id}/doctor-note', '/api/v1/leave-requests/{id}/attachments/surat-keterangan', dan '/api/v1/leave-requests/{id}/event-invitation', sedangkan S20 menguji '/api/v1/leave-requests/{id}/attachments/doctor-note', '/official-letter', dan '/invitation'. Penamaan rute harus diselaraskan.
- **low** (S6, S11): Pemeriksaan jadwal tim pada Cuti Tahunan (LV-030) langsung dijalankan di Submit service dan disimpan ke respons pengajuan/peninjauan. Pastikan penanganan jika query jadwal tim mengalami error tidak menggagalkan pengajuan cuti karyawan, sesuai catatan bahwa sistem tidak boleh menolak pengajuan pada tahap ini.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- item: a usecase step cannot address this checklist item (`api.choice`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDocumentsFlowAndSecurity`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 151906 tokens · 127 s
