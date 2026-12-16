# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:46 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen (surat dokter, surat dinas/keterangan, undangan acara) menggunakan inclusive gateway/stack serta menyisipkan pemeriksaan jadwal tim secara otomatis pada pengajuan cuti tahunan. Rencana mencakup pembaruan skema database, logika domain dan application service, penambahan endpoint pengunggahan lampiran, serta komponen frontend terkait beserta pengujiannya.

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

- **Perlu dikonfirmasi**: Apakah pemohon diwajibkan memilih minimal satu jenis lampiran ketika jenis cuti 'Khusus' dipilih, atau diperbolehkan tidak memilih sama sekali?
- **Perlu dikonfirmasi**: Apakah ada batasan maksimal kombinasi lampiran yang dapat dipilih secara bersamaan untuk cuti khusus?
- **Perlu dikonfirmasi**: Apakah pengunggahan surat dokter dilakukan secara terpisah setelah draft pengajuan dibuat, atau merupakan bagian dari form awal ketika memilih jenis cuti khusus dengan opsi sakit?
- **Perlu dikonfirmasi**: Format dan batasan ukuran berkas apa saja yang diperbolehkan untuk surat dokter?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan memiliki batasan format (misal PDF/gambar) dan batas ukuran maksimum tertentu?
- **Perlu dikonfirmasi**: Apakah berkas undangan acara keluarga wajib diunggah sebelum atasan dapat melihat dan meninjau permintaan cuti, atau dapat diunggah bersamaan dengan pengajuan awal?
- **Perlu dikonfirmasi**: Format dan batasan ukuran berkas apa saja yang diperbolehkan untuk unggahan undangan acara keluarga?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8, S9 | S16, S17, S18 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5, S6 | - | S16 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S5, S6 | S10 | S17, S19 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S16, S17, S18 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11, S12, S15 | S20, S21 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S13, S15 | S20, S22 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S14, S15 | S20, S23 |

## Langkah per lapisan

### Database

#### S1. Migrasikan skema DB untuk status baru, tipe cuti, dan tabel lampiran cuti khusus

**CREATE** `backend/migrations/000003_leave_request_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan status 'PENDING_ATTACHMENTS' pada constraint check tabel leave_requests, menambahkan kolom leave_type dengan nilai default 'TAHUNAN' dan check in ('TAHUNAN', 'KHUSUS'), serta membuat tabel leave_request_attachments dengan kolom id, request_id, attachment_type, file_url, dan uploaded_at beserta unique constraint dan indeks.

**Alasan:** Mendukung alur cuti khusus dan XOR-OR stack lampiran dokumen (LV-011, LV-012, LV-013) di mana pengajuan cuti khusus masuk ke status PENDING_ATTACHMENTS dan mencatat dokumen mana saja yang wajib diunggah.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('PENDING_ATTACHMENTS', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN'
    CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_request_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_url TEXT,
    uploaded_at TIMESTAMPTZ,
    CONSTRAINT uq_request_attachment UNIQUE (request_id, attachment_type)
);
CREATE INDEX idx_leave_request_attachments_req ON leave_request_attachments (request_id);
```

**Kriteria penerimaan:**

- Kolom leave_type dan constraint status baru PENDING_ATTACHMENTS berhasil diterapkan pada tabel leave_requests
- Tabel leave_request_attachments dibuat dengan foreign key ke leave_requests dan constraint attachment_type yang valid

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi down untuk rollback tabel lampiran, kolom leave_type, dan status

**CREATE** `backend/migrations/000003_leave_request_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_request_attachments, menghapus kolom leave_type dari tabel leave_requests, dan mengembalikan check constraint status leave_requests ke daftar awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga konsistensi proses rollback migrasi schema database.

```sql
DROP TABLE IF EXISTS leave_request_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa error dan mengembalikan skema leave_requests seperti baseline

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)

### Backend

#### S3. Perbarui adapter store Postgres untuk inisialisasi cuti khusus, pencatatan jadwal tim, dan unggah lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui Store.Create untuk menyimpan kolom leave_type. Menambahkan method Store.RecordTeamScheduleCheck untuk mencatat event trace LV-030 saat tugas sistem memeriksa jadwal tim dijalankan tanpa mengubah status dokumen (tetap SUBMITTED). Menambahkan method Store.InsertAttachments untuk menyimpan daftar lampiran yang dipilih saat inisialisasi cuti khusus berstatus PENDING_ATTACHMENTS. Menambahkan method Store.SaveAttachmentUpload yang memperbarui URL dan waktu unggah dokumen, mencatat audit event per dokumen (LV-011, LV-012, LV-013), serta menyinkronkan status pengajuan ke SUBMITTED ketika semua lampiran telah diunggah.

**Alasan:** Mendukung transisi status dan sinkronisasi cabang XOR-OR stack sesuai spesifikasi BPMN, serta mencatat eksekusi service task LV-030 pada event log audit.

```go
func (s Store) RecordTeamScheduleCheck(ctx context.Context, reqID, actorID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		return event(ctx, tx, reqID, actorID, domain.TraceTeamSchedule, string(domain.StatusSubmitted), map[string]any{"checked": true})
	})
}

func (s Store) InsertAttachments(ctx context.Context, reqID string, atts []domain.AttachmentType) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		for _, att := range atts {
			_, err := tx.Exec(ctx, `INSERT INTO leave_request_attachments (request_id, attachment_type) VALUES ($1::uuid, $2)`, reqID, string(att))
			if err != nil { return err }
		}
		return nil
	})
}

func (s Store) SaveAttachmentUpload(ctx context.Context, reqID string, attType string, fileURL string, uploadedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_request_attachments SET file_url = $3, uploaded_at = $4 WHERE request_id = $1::uuid AND attachment_type = $2 AND file_url IS NULL`, reqID, attType, fileURL, uploadedAt)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("upload attachment: %w", err) }
		if err := event(ctx, tx, reqID, reqID, trace, string(domain.StatusPendingAttachments), map[string]string{"type": attType, "file_url": fileURL}); err != nil { return err }
		var pendingCount int
		if err := tx.QueryRow(ctx, `SELECT COUNT(*) FROM leave_request_attachments WHERE request_id = $1::uuid AND file_url IS NULL`, reqID).Scan(&pendingCount); err != nil { return err }
		if pendingCount == 0 {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id = $1::uuid AND status = 'PENDING_ATTACHMENTS'`, reqID)
			if err != nil { return err }
			return event(ctx, tx, reqID, reqID, "LV-SYNC-ATTACHMENTS", string(domain.StatusSubmitted), map[string]any{"all_uploaded": true})
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- RecordTeamScheduleCheck mencatat event dengan trace LV-030 dan status SUBMITTED tanpa mengubah status dokumen leave_requests
- InsertAttachments menyimpan seluruh cabang dokumen yang dipilih ke tabel leave_request_attachments
- SaveAttachmentUpload mengupdate baris lampiran yang sesuai dan mencatat trace audit event
- Ketika seluruh lampiran yang diminta sudah memiliki file_url, status leave_requests berpindah dari PENDING_ATTACHMENTS menjadi SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dengan LeaveType, status PENDING_ATTACHMENTS, dan validasi jenis cuti serta lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType ('TAHUNAN', 'KHUSUS'), tipe AttachmentType ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA'), status StatusPendingAttachments ('PENDING_ATTACHMENTS'), serta konstanta trace untuk tugas unggah LV-011, LV-012, LV-013, dan jadwal tim LV-030. Memperbarui konstruktor NewRequest untuk menerima jenis cuti dan pilihan lampiran: jika jenisnya 'KHUSUS', status awal menjadi 'PENDING_ATTACHMENTS' dan wajib memilih minimal satu lampiran; jika 'TAHUNAN', status awal adalah 'SUBMITTED'.

**Alasan:** Sesuai keputusan arsitektur C1, C2, dan C4, aturan validasi jenis cuti dan guard pemilihan lampiran ditempatkan di domain. Enum status baru harus selaras dengan migrasi database 000003_leave_request_attachments.

```go
type LeaveType string
const (
	LeaveTypeTahunan LeaveType = "TAHUNAN"
	LeaveTypeKhusus  LeaveType = "KHUSUS"
)
const StatusPendingAttachments Status = "PENDING_ATTACHMENTS"
const (
	TraceTeamSchedule   = "LV-030"
	TraceDoctorNote     = "LV-011"
	TraceOfficialLetter = "LV-012"
	TraceInvitation     = "LV-013"
)
type AttachmentType string
const (
	AttachmentDoctorNote     AttachmentType = "SURAT_DOKTER"
	AttachmentOfficialLetter AttachmentType = "SURAT_KETERANGAN"
	AttachmentInvitation     AttachmentType = "UNDANGAN_ACARA"
)
var ErrAttachmentRequired = errors.New("leave: at least one attachment must be selected for special leave")
var ErrInvalidLeaveType = errors.New("leave: invalid leave type")
```

**Kriteria penerimaan:**

- Pengajuan cuti jenis 'KHUSUS' tanpa satupun lampiran menghasilkan ErrAttachmentRequired
- Pengajuan cuti jenis 'TAHUNAN' menghasilkan status awal StatusSubmitted
- Pengajuan cuti jenis 'KHUSUS' dengan lampiran menghasilkan status awal StatusPendingAttachments
- Nilai LeaveType di luar 'TAHUNAN' dan 'KHUSUS' menghasilkan ErrInvalidLeaveType

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui application Service untuk Submit cuti khusus, cek jadwal tim, guard peninjauan, dan handler unggah dokumen

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menyesuaikan SubmitInput untuk menerima LeaveType dan daftar RequestedAttachments ([]string). Pada Submit: jika jenis cuti 'TAHUNAN', jalankan pemeriksaan jadwal rekan kerja yang cutinya disetujui (LV-030) dan sertakan hasilnya. Jika 'KHUSUS', inisialisasi record attachment di Store. Pada Review: cegah atasan meninjau jika status masih PENDING_ATTACHMENTS. Tambahkan method UploadDoctorNote, UploadOfficialLetter, dan UploadEventInvitation yang memvalidasi bahwa pengunggah adalah pemilik pengajuan (role employee) dan mendelegasikan pembaruan lampiran ke Store.SaveAttachmentUpload.

**Alasan:** Memenuhi use case pemeriksaan otomatis jadwal tim (C3), proteksi review sebelum sinkronisasi XOR-OR selesai (C4), serta penanganan use case unggah surat dokter (C5), surat keterangan (C6), dan undangan acara (C7).

```go
type SubmitInput struct {
	StartDate            string   `json:"start_date"`
	EndDate              string   `json:"end_date"`
	Reason               string   `json:"reason"`
	LeaveType            string   `json:"leave_type"`
	RequestedAttachments []string `json:"requested_attachments"`
}
func (s Service) UploadDoctorNote(ctx context.Context, actorID, reqID, fileURL string) error {
	a, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != a.ID { return domain.ErrForbidden }
	return s.Store.SaveAttachmentUpload(ctx, reqID, string(domain.AttachmentDoctorNote), fileURL, s.Now(), domain.TraceDoctorNote)
}
```

**Kriteria penerimaan:**

- Review menolak memproses permintaan dengan error jika status pengajuan masih PENDING_ATTACHMENTS
- Unggah dokumen lampiran oleh pengguna selain pemilik pengajuan menghasilkan domain.ErrForbidden
- Setelah semua lampiran selesai diunggah, status berpindah ke SUBMITTED sehingga dapat ditinjau oleh atasan
- Submit cuti tahunan memicu pembacaan jadwal rekan tim yang beririsan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui HTTP handler untuk input cuti khusus, rute unggah dokumen lampiran, dan payload jadwal tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Mendaftarkan endpoint HTTP baru pada Handler.Register: POST /api/v1/leave-requests/{id}/doctor-note (LV-011), POST /api/v1/leave-requests/{id}/attachments/official-letter (LV-012), dan POST /api/v1/leave-requests/{id}/attachments/invitation (LV-013). Memperbarui submit handler untuk memvalidasi kolom leave_type dan requested_attachments. Menyertakan daftar jadwal rekan yang bentrok pada respons data submit/detail review jika ada. Memetakan error domain ErrAttachmentRequired ke 400 Bad Request.

**Alasan:** Menyediakan endpoint dan validasi HTTP untuk seluruh tugas baru (LV-011, LV-012, LV-013) serta mengekspos hasil jadwal tim ke API.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/doctor-note", h.uploadDoctorNote)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/official-letter", h.uploadOfficialLetter)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/attachments/invitation", h.uploadInvitation)
}
type uploadAttachmentInput struct { FileURL string `json:"file_url"` }
func (h Handler) uploadDoctorNote(w http.ResponseWriter, r *http.Request) {
	var in uploadAttachmentInput
	if !decode(w, r, &in) { return }
	if err := h.Service.UploadDoctorNote(r.Context(), actor(r), r.PathValue("id"), in.FileURL); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": "uploaded"})
}
```

**Kriteria penerimaan:**

- Panggilan POST ke /api/v1/leave-requests/{id}/doctor-note dengan file_url berhasil mengunggah berkas
- Panggilan POST ke /api/v1/leave-requests/{id}/attachments/official-letter dan /invitation berfungsi sesuai perannya
- Submit dengan jenis cuti 'KHUSUS' berhasil mengembalikan status 201 dengan data permintaan berstatus PENDING_ATTACHMENTS
- Response peninjauan/submit menampilkan informasi jadwal tim jika terdapat rekan yang cuti pada tanggal beririsan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan tipe LeaveType, opsi lampiran pada LeaveRequestInput, dan fungsi client API untuk pengunggahan dokumen

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Memperbarui interface LeaveRequestInput dengan field leave_type ('TAHUNAN' | 'KHUSUS') dan requested_attachments (array string). Menambahkan fungsi klien frontend: uploadDoctorNote(actorId, id, fileUrl), uploadOfficialLetter(actorId, id, fileUrl), dan uploadEventInvitation(actorId, id, fileUrl) yang memanggil endpoint API HTTP terkait menggunakan fungsi helper api().

**Alasan:** Sesuai keputusan analis frontend/api pada C4, C5, C6, dan C7 untuk menyediakan pemanggilan API dari UI pengajuan dan unggah dokumen.

```tsx
export type LeaveType = 'TAHUNAN' | 'KHUSUS';
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: LeaveType;
  requested_attachments?: ('SURAT_DOKTER' | 'SURAT_KETERANGAN' | 'UNDANGAN_ACARA')[];
}
/** LV-011 Unggah surat dokter */
export function uploadDoctorNote(actorId: string, id: string, fileUrl: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/doctor-note`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
/** LV-012 Unggah surat keterangan */
export function uploadOfficialLetter(actorId: string, id: string, fileUrl: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/attachments/official-letter`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
/** LV-013 Unggah undangan acara */
export function uploadEventInvitation(actorId: string, id: string, fileUrl: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/attachments/invitation`, actorId, { method: 'POST', body: JSON.stringify({ file_url: fileUrl }) });
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveRequest dapat mengirimkan leave_type dan requested_attachments
- Fungsi uploadDoctorNote, uploadOfficialLetter, dan uploadEventInvitation mengirimkan request HTTP POST dengan header X-Actor-Id dan body JSON yang sesuai
- Type definitions terkompilasi tanpa TypeScript error

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui form pengajuan cuti dengan pilihan jenis cuti dan checkbox lampiran

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Menambahkan state leaveType ('TAHUNAN' | 'KHUSUS') dan state requestedAttachments (array string yang berisi 'SURAT_DOKTER', 'SURAT_KETERANGAN', dan/atau 'UNDANGAN_ACARA'). Ketika pengguna memilih jenis 'KHUSUS', form menampilkan checkbox untuk ketiga opsi dokumen tersebut. Melakukan validasi sisi klien bahwa jika jenis 'KHUSUS' dipilih, pengguna harus memilih minimal satu lampiran sebelum form dapat dikirim ke API submitLeaveRequest.

**Alasan:** Sesuai keputusan analis untuk C1 dan C4 serta BPMN LV-001/GW-LV-JENIS/GW-LV-DOK-SPLIT, karyawan perlu memilih jenis cuti dan menentukan lampiran yang relevan untuk cuti khusus.

```tsx
const [leaveType, setLeaveType] = useState<LeaveType>('TAHUNAN');
const [attachments, setAttachments] = useState<string[]>([]);

function toggleAttachment(type: string) {
  setAttachments((prev) => prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type]);
}

// saat submit:
if (leaveType === 'KHUSUS' && attachments.length === 0) {
  setError('Pilih minimal satu lampiran dokumen untuk cuti khusus.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, leaveType, requestedAttachments: attachments as any
});
```

**Kriteria penerimaan:**

- Form menyediakan input/pilihan jenis cuti 'Tahunan' dan 'Khusus'
- Opsi checkbox dokumen lampiran (surat dokter, surat keterangan, undangan acara) tampil saat jenis cuti 'Khusus' dipilih
- Form menolak pengiriman dan menampilkan pesan error jika cuti khusus diajukan tanpa memilih minimal satu lampiran dokumen

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Integrasikan pembaruan status dan sinkronisasi list pada halaman utama workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Memperbarui LeaveWorkspace agar saat pengajuan cuti baru berhasil dibuat (baik cuti tahunan maupun khusus yang menunggu lampiran), reload data permintaan cuti dipanggil untuk merefleksikan status terbaru dan menampilkan tugas lampiran yang harus diselesaikan.

**Alasan:** Memenuhi checklist ui.decision pada C1 agar integrasi workflow di halaman utama tetap reaktif terhadap pembentukan alur cuti khusus.

```tsx
<LeaveRequestForm actorId={actorId} onSubmitted={() => reload()} />
```

**Kriteria penerimaan:**

- Halaman me-reload daftar permintaan cuti setelah pengajuan jenis tahunan atau khusus berhasil dilakukan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/cuti/page.tsx:3-5` (exemplar)

#### S10. Tampilkan daftar rekan yang cutinya bersamaan pada panel peninjauan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 96%

Bergantung pada: S6

Menambahkan tampilan informasi jadwal rekan satu tim yang cutinya sudah disetujui pada rentang tanggal yang sama (LV-030 Periksa jadwal tim) pada ReviewItem di panel peninjauan permohonan cuti. Data rekan ditampilkan sebagai peringatan informasional tanpa memblokir tombol persetujuan atau penolakan.

**Alasan:** Sesuai catatan BPMN pada service task LV-030 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan.' serta checklist ui.status.

```tsx
{request.overlappingTeammates && request.overlappingTeammates.length > 0 && (
  <div className="leave-review__conflict" role="status">
    <p className="leave-conflict__title">Rekan cuti di tanggal yang sama:</p>
    <ul className="leave-conflict__list">
      {request.overlappingTeammates.map((name) => (
        <li key={name}>{name}</li>
      ))}
    </ul>
  </div>
)}
```

**Kriteria penerimaan:**

- Panel review menampilkan daftar rekan yang telah disetujui cutinya pada periode tanggal yang sama jika ada
- Informasi jadwal rekan tidak menghambat atasan dalam menyetujui atau menolak permohonan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Buat komponen formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/upload-doctor-note-form.tsx` · `UploadDoctorNoteForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen formulir UploadDoctorNoteForm bagi karyawan untuk mengunggah URL berkas surat dokter (LV-011). Memanggil uploadDoctorNote dari @/lib/api dan memperbarui state halaman melalui callback onSuccess saat berkas berhasil diunggah.

**Alasan:** BPMN task LV-011 mengharuskan karyawan mengunggah surat dokter pada cabang lampiran sakit cuti khusus.

```tsx
import { useState, type FormEvent } from 'react';
import { uploadDoctorNote, APIError } from '@/lib/api';

interface UploadDoctorNoteFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function UploadDoctorNoteForm({ actorId, requestId, onSuccess }: UploadDoctorNoteFormProps) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadDoctorNote(actorId, requestId, fileUrl);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat dokter.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Dokter</h3>
      <input type="text" placeholder="URL Surat Dokter" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Surat Dokter'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input berkas/URL dan tombol kirim
- Memanggil uploadDoctorNote dengan parameter actorId, requestId, dan fileUrl
- Menampilkan pesan error jika pemanggilan API gagal dan memanggil callback onSuccess jika berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S12. Perbarui daftar cuti dengan label status baru dan daftar aksi unggah lampiran yang tertunda

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 94%

Bergantung pada: S6, S7

Menambahkan penanganan status PENDING_ATTACHMENTS dengan label 'Menunggu Lampiran'. Untuk permintaan cuti milik karyawan yang masih berstatus PENDING_ATTACHMENTS, tampilkan kontrol/tombol atau modal formulir unggah lampiran yang belum dilengkapi sesuai jenis lampiran yang dibutuhkan (surat dokter, surat keterangan, atau undangan acara).

**Alasan:** Sesuai checklist ui.status_label pada C5, C6, dan C7, karyawan perlu melihat status permohonan yang masih menunggu lampiran serta menyelesaikan aksi pengunggahan dokumen.

```tsx
{
  r.status === 'PENDING_ATTACHMENTS' && isOwner && (
    <div className="leave-attachments-todo">
      <p className="leave-muted">Lengkapi lampiran:</p>
      {r.pendingAttachments?.includes('SURAT_DOKTER') && (
        <UploadDoctorNoteForm actorId={actorId} requestId={r.id} onSuccess={onReload} />
      )}
      {r.pendingAttachments?.includes('SURAT_KETERANGAN') && (
        <OfficialLetterUploadForm actorId={actorId} requestId={r.id} onSuccess={onReload} />
      )}
      {r.pendingAttachments?.includes('UNDANGAN_ACARA') && (
        <InvitationUploadForm actorId={actorId} requestId={r.id} onSuccess={onReload} />
      )}
    </div>
  )
}
```

**Kriteria penerimaan:**

- Status 'PENDING_ATTACHMENTS' ditampilkan dengan label 'Menunggu Lampiran'
- Formulir/tombol pengunggahan dokumen terkait muncul pada baris permintaan milik karyawan yang belum lengkap berkasnya

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat komponen formulir pengunggahan surat keterangan

**CREATE** `frontend/features/leave/official-letter-upload-form.tsx` · `OfficialLetterUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen formulir OfficialLetterUploadForm untuk tugas LV-012 bagi karyawan yang perlu mengunggah surat keterangan dinas/urusan resmi. Memanggil uploadOfficialLetter dan mengabari parent component setelah selesai.

**Alasan:** BPMN task LV-012 menambahkan tugas pengguna 'Unggah surat keterangan' jika lampiran urusan resmi dipilih.

```tsx
import { useState, type FormEvent } from 'react';
import { uploadOfficialLetter, APIError } from '@/lib/api';

interface Props {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function OfficialLetterUploadForm({ actorId, requestId, onSuccess }: Props) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadOfficialLetter(actorId, requestId, fileUrl);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah surat keterangan.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Surat Keterangan</h3>
      <input type="text" placeholder="URL Surat Keterangan" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Surat Keterangan'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir pengunggahan surat keterangan dapat menerima URL dokumen
- Berhasil memanggil endpoint API uploadOfficialLetter dan mengeksekusi onSuccess saat selesai

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S14. Buat komponen formulir pengunggahan undangan acara

**CREATE** `frontend/features/leave/invitation-upload-form.tsx` · `InvitationUploadForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen formulir InvitationUploadForm untuk tugas LV-013 bagi karyawan yang mengajukan cuti khusus acara keluarga. Memanggil uploadEventInvitation dari @/lib/api.

**Alasan:** BPMN task LV-013 menambahkan tugas pengguna 'Unggah undangan acara' ketika lampiran acara keluarga dipilih.

```tsx
import { useState, type FormEvent } from 'react';
import { uploadEventInvitation, APIError } from '@/lib/api';

interface Props {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function InvitationUploadForm({ actorId, requestId, onSuccess }: Props) {
  const [fileUrl, setFileUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await uploadEventInvitation(actorId, requestId, fileUrl);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : 'Gagal mengunggah undangan acara.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-upload-form" onSubmit={handleSubmit}>
      <h3>Unggah Undangan Acara</h3>
      <input type="text" placeholder="URL Undangan Acara" required value={fileUrl} onChange={(e) => setFileUrl(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? 'Mengunggah...' : 'Kirim Undangan'}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir pengunggahan undangan acara
- Memanggil client uploadEventInvitation dan mengindikasikan status pengunggahan

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S15. Tambahkan gaya CSS untuk form upload berkas lampiran dan badge status pending attachments

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S11, S12, S13, S14

Menambahkan styling untuk .leave-upload-form, .leave-attachments-todo, .leave-status--pending_attachments, dan kontainer jadwal rekan .leave-review__conflict dengan memanfaatkan CSS custom properties dari globals.css.

**Alasan:** Sesuai checklist style.screen pada C5, C6, dan C7 untuk menata tampilan form upload dan status badge baru konsisten dengan desain sistem.

```css
.leave-status--pending_attachments {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-upload-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__conflict {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Badge status pending_attachments memiliki warna peringatan sesuai token variabel palet warna
- Formulir unggah berkas memiliki layout yang rapi dan terisolasi di dalam kontainer kartu daftar cuti

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui unit test pembuatan domain LeaveRequest untuk jenis cuti dan validasi lampiran

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Perbarui TestNewRequestCountsDaysInclusive dan tambahkan fungsi pengujian TestNewRequestSpecialLeaveChoices di backend/internal/leave/domain/leave_request_test.go. Uji pembuatan cuti tahunan (default status SUBMITTED) dan cuti khusus (status PENDING_ATTACHMENTS). Uji kombinasi pilihan lampiran: satu lampiran ('SURAT_DOKTER', 'SURAT_KETERANGAN', atau 'UNDANGAN_ACARA'), kombinasi beberapa lampiran, serta penolakan (ErrAttachmentRequired) jika jenis cuti 'KHUSUS' diajukan tanpa lampiran sama sekali.

**Alasan:** Sesuai keputusan C1, C2, dan C4, pembuatan domain LeaveRequest harus mendukung variasi jenis cuti Tahunan vs Khusus serta memvalidasi pemilihan dokumen lampiran pada gerbang inklusif XOR-OR.

```go
func TestNewRequestSpecialLeaveChoices(t *testing.T) {
	// Cuti khusus tanpa lampiran harus gagal
	_, err := NewRequest(rina, day(17), day(19), "Acara", now, LeaveTypeKhusus, nil)
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}
	// Cuti khusus dengan satu atau lebih lampiran valid
	got, err := NewRequest(rina, day(17), day(19), "Sakit dan nikah", now, LeaveTypeKhusus, []AttachmentType{AttachmentDoctorNote, AttachmentInvitation})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusPendingAttachments || got.LeaveType != LeaveTypeKhusus {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive berhasil lulus dengan input jenis cuti TAHUNAN dan KHUSUS.
- TestNewRequestSpecialLeaveChoices memverifikasi penolakan saat cuti khusus tidak memiliki lampiran.
- TestNewRequestSpecialLeaveChoices memverifikasi status awal PENDING_ATTACHMENTS saat cuti khusus memiliki satu atau lebih lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Perbarui unit test Service Submit dan verifikasi eksekusi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9, S10

Perbarui pengujian Submit pada backend/internal/leave/application/service_test.go. Sesuaikan pemanggilan SubmitInput untuk menyertakan LeaveType ('TAHUNAN' atau 'KHUSUS'). Tambahkan test case yang memastikan pengajuan cuti tahunan memicu service task pemeriksaan jadwal tim (LV-030) tanpa menolak pengajuan, serta pengajuan cuti khusus menyimpan permintaan dengan status PENDING_ATTACHMENTS.

**Alasan:** Sesuai keputusan C1, C3, dan C4, alur SubmitService mengalami penambahan pengecekan jadwal tim (LV-030) dan inisialisasi lampiran untuk cuti khusus, sehingga test suite application service harus diperbarui.

```go
func TestSubmitSpecialLeavePendingAttachments(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Berobat",
		LeaveType: "KHUSUS", RequestedAttachments: []string{"SURAT_DOKTER"},
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil { t.Fatalf("unexpected error: %v", err) }
	if got.Status != domain.StatusPendingAttachments {
		t.Fatalf("want PENDING_ATTACHMENTS, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace berjalan sukses dengan default jenis cuti TAHUNAN.
- Pengujian pengajuan cuti tahunan memverifikasi eksekusi pemeriksaan jadwal tim tanpa error penolakan.
- Pengajuan cuti khusus menghasilkan status PENDING_ATTACHMENTS dan mencatat trace pengajuan dengan benar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Perbarui pengujian komponen LeaveRequestForm untuk pemilihan jenis cuti dan checkbox lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Perbarui frontend/features/leave/leave-request-form.test.tsx untuk memverifikasi interaksi form baru. Tambahkan skenario ketika pengguna memilih jenis cuti 'Khusus', form menampilkan pilihan lampiran (surat dokter, surat keterangan, undangan acara). Uji bahwa form menolak pengiriman (menampilkan error) jika tidak ada lampiran yang dipilih saat jenis cuti 'Khusus', dan form memanggil submitLeaveRequest dengan payload leaveType dan requestedAttachments yang sesuai saat checkbox dipilih.

**Alasan:** Sesuai perubahan C1 dan C4 pada antarmuka pengajuan, form harus diuji untuk memastikan pilihan jenis cuti dan validasi pemilihan dokumen lampiran bekerja dengan benar sebelum API dipanggil.

```tsx
it("submits special leave with selected attachments", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r2" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit");
  await user.selectOptions(screen.getByLabelText("Jenis cuti"), "KHUSUS");
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "KHUSUS",
    requestedAttachments: ["SURAT_DOKTER"],
  }));
});
```

**Kriteria penerimaan:**

- Pengujian pengajuan cuti tahunan tetap memanggil submitLeaveRequest dengan format yang valid.
- Pengujian memilih jenis cuti khusus memunculkan checkbox opsi lampiran.
- Form menampilkan pesan error jika jenis cuti khusus disubmit tanpa mencentang lampiran apapun.
- submitLeaveRequest terpanggil dengan payload leaveType: 'KHUSUS' dan array requestedAttachments yang dicentang.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui pengujian LeaveReviewPanel untuk memverifikasi tampilan jadwal rekan yang bentrok

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui frontend/features/leave/leave-review-panel.test.tsx dengan menambahkan test case yang memverifikasi bahwa ketika permintaan cuti memiliki overlappingTeammates (hasil periksa jadwal tim), panel peninjauan atasan menampilkan daftar nama rekan tersebut dengan benar dan tombol persetujuan tetap dapat digunakan.

**Alasan:** Sesuai C3 (Periksa jadwal tim), panel tinjauan cuti harus menampilkan rekan yang cutinya disetujui di tanggal yang sama tanpa menghalangi proses peninjauan.

```tsx
it("displays overlapping teammates if any", () => {
  const reqWithConflicts = { ...base, overlappingTeammates: ["Dimas", "Siti"] };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithConflicts]} onDecided={vi.fn()} />);
  expect(screen.getByText("Rekan cuti di tanggal yang sama:")).toBeInTheDocument();
  expect(screen.getByText("Dimas")).toBeInTheDocument();
  expect(screen.getByText("Siti")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).not.toBeDisabled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan kontainer konflik jika overlappingTeammates terisi.
- Setiap nama rekan dalam overlappingTeammates ter-render di dalam daftar.
- Tombol aksi persetujuan dan penolakan tetap aktif dan berfungsi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S20. Tambahkan pengujian HTTP handler untuk unggah berkas lampiran cuti khusus

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Tambahkan pengujian HTTP handler di backend/internal/leave/adapter/http/handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/doctor-note (LV-011), POST /api/v1/leave-requests/{id}/attachments/official-letter (LV-012), dan POST /api/v1/leave-requests/{id}/attachments/invitation (LV-013). Uji kasus sukses (karyawan pemilik mengunggah berkas), otorisasi (pegawai lain atau manajer ditolak dengan 403 Forbidden), dan validasi payload yang tidak valid (400 Bad Request).

**Alasan:** Sesuai keputusan C5, C6, dan C7, endpoint unggah lampiran harus diuji aliran prosesnya, pemeriksaan permission (hanya karyawan bersangkutan), dan penanganan error.

```go
func TestUploadDoctorNoteFlowAndAuth(t *testing.T) {
	h := server(leavetest.NewStore())
	// Ajukan cuti khusus
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"KHUSUS","requestedAttachments":["SURAT_DOKTER"]}`)
	id := body["data"].(map[string]any)["id"].(string)
	// Bukan pemilik harus 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/doctor-note", "e-dimas", `{"file_url":"http://doc.pdf"}`)
	if code != http.StatusForbidden { t.Fatalf("want 403 forbidden, got %d", code) }
	// Pemilik berhasil
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/doctor-note", "e-rina", `{"file_url":"http://doc.pdf"}`)
	if code != http.StatusOK { t.Fatalf("want 200 OK, got %d", code) }
}
```

**Kriteria penerimaan:**

- Endpoint LV-011, LV-012, dan LV-013 mengembalikan status 200 OK ketika dipanggil oleh karyawan pemilik pengajuan.
- Endpoint mengembalikan 403 FORBIDDEN ketika dipanggil oleh pengguna yang bukan pemilik pengajuan.
- Endpoint mengembalikan 400 BAD_REQUEST jika format payload salah.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Buat komponen test untuk formulir pengunggahan surat dokter

**CREATE** `frontend/features/leave/upload-doctor-note-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file frontend/features/leave/upload-doctor-note-form.test.tsx menggunakan Vitest dan React Testing Library untuk menguji komponen UploadDoctorNoteForm. Uji interaksi pengisian URL surat dokter, pemanggilan client API uploadDoctorNote, pemanggilan callback onSuccess, serta penanganan dan tampilan pesan error bila API gagal.

**Alasan:** Sesuai keputusan C5, komponen UI formulir pengunggahan surat dokter yang baru dibuat memerlukan pengujian interaksi form dan integrasi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UploadDoctorNoteForm } from "./upload-doctor-note-form";

afterEach(() => vi.restoreAllMocks());

describe("UploadDoctorNoteForm", () => {
  it("submits the file url and calls onSuccess", async () => {
    const user = userEvent.setup();
    const uploadMock = vi.spyOn(api, "uploadDoctorNote").mockResolvedValue({ data: "uploaded" });
    const onSuccess = vi.fn();
    render(<UploadDoctorNoteForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    await user.type(screen.getByPlaceholderText("URL Surat Dokter"), "https://doc.pdf");
    await user.click(screen.getByRole("button", { name: "Kirim Surat Dokter" }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://doc.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form dapat mengisi URL surat dokter dan memanggil uploadDoctorNote dengan actorId, requestId, dan fileUrl yang benar.
- Callback onSuccess dipanggil setelah upload sukses.
- Pesan error ditampilkan di layar ketika uploadDoctorNote melempar APIError.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Buat komponen test untuk formulir pengunggahan surat keterangan

**CREATE** `frontend/features/leave/official-letter-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file frontend/features/leave/official-letter-upload-form.test.tsx untuk menguji komponen OfficialLetterUploadForm. Uji pengisian input URL dokumen resmi, pemanggilan uploadOfficialLetter, penanganan pemanggilan callback onSuccess, serta penanganan error saat pengunggahan gagal.

**Alasan:** Sesuai keputusan C6, pengujian komponen UI formulir pengunggahan surat keterangan diperlukan untuk memverifikasi interaksi form dan pemanggilan endpoint LV-012.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { OfficialLetterUploadForm } from "./official-letter-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("OfficialLetterUploadForm", () => {
  it("calls uploadOfficialLetter on form submit", async () => {
    const user = userEvent.setup();
    const uploadMock = vi.spyOn(api, "uploadOfficialLetter").mockResolvedValue({ data: "uploaded" });
    const onSuccess = vi.fn();
    render(<OfficialLetterUploadForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    await user.type(screen.getByPlaceholderText("URL Surat Keterangan"), "https://letter.pdf");
    await user.click(screen.getByRole("button", { name: "Kirim Surat Keterangan" }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://letter.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Input URL dapat diisi dan dikirimkan ke uploadOfficialLetter.
- Callback onSuccess dieksekusi setelah unggah surat keterangan berhasil.
- Menampilkan pesan error saat pemanggilan uploadOfficialLetter gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Buat komponen test untuk formulir pengunggahan undangan acara

**CREATE** `frontend/features/leave/invitation-upload-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file frontend/features/leave/invitation-upload-form.test.tsx untuk menguji komponen InvitationUploadForm. Uji interaksi pengisian formulir URL undangan, pemanggilan uploadEventInvitation dari @/lib/api, trigger onSuccess, dan penanganan respon error.

**Alasan:** Sesuai keputusan C7, pengujian komponen UI formulir pengunggahan undangan acara memastikan fungsionalitas pengunggahan dokumen LV-013 bekerja dengan tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InvitationUploadForm } from "./invitation-upload-form";

afterEach(() => vi.restoreAllMocks());

describe("InvitationUploadForm", () => {
  it("calls uploadEventInvitation with url and triggers onSuccess", async () => {
    const user = userEvent.setup();
    const uploadMock = vi.spyOn(api, "uploadEventInvitation").mockResolvedValue({ data: "uploaded" });
    const onSuccess = vi.fn();
    render(<InvitationUploadForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    await user.type(screen.getByPlaceholderText("URL Undangan Acara"), "https://invite.pdf");
    await user.click(screen.getByRole("button", { name: "Kirim Undangan" }));
    expect(uploadMock).toHaveBeenCalledWith("e-rina", "r1", "https://invite.pdf");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen InvitationUploadForm mengirimkan data ke uploadEventInvitation dengan argumen yang benar.
- Callback onSuccess dipanggil setelah proses unggah selesai.
- Komponen merender elemen pesan error ketika terjadi kegagalan API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Perubahan C2 hanya mendefinisikan gateway OR (keputusan sistem/alur proses di backend). Tampilan formulir pengajuan dan tugas upload dokumen di UI ditangani terpisah oleh perubahan C1, C5, C6, dan C7.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S16)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `db.result`: tidak berlaku (Pemeriksaan jadwal tim bersifat kalkulasi/query terhadap data cuti berstatus APPROVED yang sudah ada pada tabel leave_requests, sehingga tidak memerlukan kolom atau tabel baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.client`: tidak berlaku (Tidak memerlukan fungsi API client baru karena pemeriksaan jadwal tim dijalankan langsung di sisi server saat submit/review.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S17)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S23)

## Asumsi

- Jika jenis cuti tidak diisi saat pengajuan, nilai default adalah 'tahunan'.
- Penyimpanan jenis cuti di database dan migrasi terkait dikelola bersamaan dengan perubahan skema dokumen/lampiran pada perubahan C2-C7.
- Karyawan memilih kebutuhan lampiran dokumen pada saat mengajukan cuti jenis khusus, dan data tersebut diteruskan ke sistem untuk menentukan tugas unggah yang harus dijalankan.
- Pemeriksaan jadwal tim membaca pengajuan cuti lain yang berstatus APPROVED yang berada dalam rentang tanggal pengajuan yang sama.
- Jika jenis cuti tahunan dipilih, tidak ada pilihan lampiran yang perlu dipilih maupun diunggah.
- Default jenis cuti saat mengajukan adalah cuti tahunan jika tidak ditentukan lain.
- Surat dokter diunggah dalam bentuk berkas atau URL/tautan dokumen setelah atau saat pengajuan cuti khusus sakit dibuat.
- Hanya pemilik pengajuan cuti (karyawan bersangkutan) yang berhak mengunggah surat dokter.
- Pengunggahan surat keterangan dilakukan setelah draf cuti khusus tersimpan atau saat berkas diunggah langsung ke permintaan cuti yang bersangkutan.
- Pengunggahan undangan acara dilakukan oleh pemohon (karyawan) setelah permohonan dibuat dengan jenis cuti khusus yang mensyaratkan lampiran_acara_keluarga.
- Format unggahan dapat berupa pengunggahan berkas biner/multipart atau URL/nama referensi berkas lampiran.

## Risiko

- Apakah karyawan dapat membatalkan atau mengubah pilihan jenis lampiran setelah pengajuan cuti khusus dibuat dan berstatus PENDING_ATTACHMENTS?
- Apakah ada batas waktu (timeout/expiration) bagi karyawan untuk mengunggah dokumen lampiran sebelum pengajuan otomatis kedaluwarsa atau dibatalkan?
- BPMN mendefinisikan 'Periksa jadwal tim' sebagai service task otomatis tanpa spesifikasi penolakan atau format output terperinci. Implementasi saat ini menyajikan daftar rekan kerja yang cutinya disetujui pada periode yang sama sebagai metadata informatif tanpa membatalkan pengajuan.
- BPMN tidak membatasi ukuran atau tipe berkas dokumen yang diunggah; sistem hanya menyimpan referensi file_url yang divalidasi tidak kosong.
- Apakah berkas lampiran perlu dibatasi ukuran dan formatnya (misal: PDF, JPG, PNG) saat diunggah pada antarmuka, mengingat backend saat ini hanya menerima URL string berkas?
- Apakah ada batas waktu (SLA/expiry) bagi karyawan untuk mengunggah dokumen lampiran sebelum pengajuan cuti khusus dibatalkan secara otomatis oleh sistem?
- Apakah pengunggahan lampiran cuti khusus memiliki batasan tenggat waktu (time limit) sebelum permintaan otomatis dibatalkan atau kedaluwarsa?
- Apakah karyawan dapat mengubah atau mengunggah ulang berkas lampiran jika berkas yang diunggah sebelumnya keliru sebelum permohonan ditinjau oleh atasan?
- Jika pengguna mengunggah beberapa lampiran secara paralel atau bersamaan, sinkronisasi status pengajuan ke SUBMITTED pada adapter database harus menjaga konsistensi terhadap race condition.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-upload-form`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUploadDoctorNote`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 152734 tokens · 147 s
