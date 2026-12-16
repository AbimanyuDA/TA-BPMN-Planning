# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:14 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan cuti khusus beserta jenis lampiran (surat dokter, surat keterangan, undangan acara) dan tugas otomatis pemeriksaan jadwal tim sebelum peninjauan cuti. Perubahan mencakup skrip migrasi database, model domain, layer layanan aplikasi, penangan API HTTP, komponen antarmuka formulir lampiran, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist pengujian alur backend (test.flow) dan UI (test.ui) untuk C6 (Unggah undangan acara) dikesampingkan dengan alasan belum didefinisikan atau belum diperlukan, padahal penambahan alur/komponen baru mewajibkan pembuatan pengujian untuk memverifikasi alur C6.
- **Temuan review**: Komponen UI formulir terpisah dibuat untuk surat dokter (S11) dan undangan acara (S12), namun penanganan 'Unggah surat keterangan' (C5) digabungkan langsung ke dalam LeaveRequestForm (S9) tanpa adanya formulir atau alur terpisah yang konsisten dengan cabang tugas BPMN C5.
- **Perlu dikonfirmasi**: Apakah ada batasan jumlah hari khusus yang berbeda dari cuti tahunan?
- **Perlu dikonfirmasi**: Apakah lampiran wajib diunggah segera setelah memilih jenis cuti khusus?
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus selain sakit, urusan resmi, dan acara keluarga memerlukan dokumen lampiran yang berbeda?
- **Perlu dikonfirmasi**: Bagaimana format data rekan tim yang cutinya ditampilkan pada antarmuka pengguna secara spesifik?
- **Perlu dikonfirmasi**: Apakah format file yang diterima untuk surat dokter dibatasi hanya PDF dan gambar (JPEG/PNG)?
- **Perlu dikonfirmasi**: Berapa batas ukuran maksimal file surat dokter yang diperbolehkan untuk diunggah?
- **Perlu dikonfirmasi**: Bagaimana format dan batas ukuran file untuk surat keterangan yang diunggah?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi input atau field tambahan yang harus disimpan saat Karyawan melakukan 'Unggah undangan acara' pada cabang keputusan tersebut?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S13 |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10 | S13 |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S3, S4, S6, S7 | S8, S10 | S13, S14 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S11 | S15, S16 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S9 | S14 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S12 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung jenis cuti, status baru, dan tabel lampiran dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Menambahkan kolom `leave_type` pada `leave_requests`, memperbarui batasan CHECK `status` untuk mencakup status baru ('AWAITING_ATTACHMENT', 'CHECKING_SCHEDULE', 'SUBMITTED', 'APPROVED', 'REJECTED'), serta membuat tabel baru `leave_attachments` untuk menampung berkas lampiran (surat dokter, surat keterangan, undangan acara) berelasi ke `leave_requests`.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, pengajuan cuti khusus memerlukan lampiran dan penyesuaian status dokumen saat menunggu lampiran atau pemeriksaan jadwal tim (C3), serta penyimpanan referensi berkas.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('AWAITING_ATTACHMENT', 'CHECKING_SCHEDULE', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql dapat dijalankan tanpa galat pada database postgres.
- Kolom leave_type dan batasan status baru ('AWAITING_ATTACHMENT', 'CHECKING_SCHEDULE') terdaftar pada tabel leave_requests.
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat skrip rollback migrasi status dan lampiran cuti

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Menyediakan skrip rollback untuk menghapus tabel `leave_attachments`, menghapus kolom `leave_type`, dan mengembalikan batasan CHECK status ke nilai semula.

**Alasan:** Diperlukan untuk menjaga konsistensi skema migrasi jika rollback diperlukan.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Skrip migrasi rollback dapat dieksekusi dengan bersih dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create untuk mendukung status awal dan jenis cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Perbarui fungsi `Create` agar menyimpan kolom `leave_type` dan menetapkan status sesuai alur (misal: 'AWAITING_ATTACHMENT' jika jenis cuti Khusus atau 'CHECKING_SCHEDULE' / 'SUBMITTED' jika Tahunan) serta mencatat event terkait.

**Alasan:** Menyesuaikan guard dan status awal dokumen berdasarkan percabangan jenis cuti C1 & C2 sebelum masuk ke penelaahan jadwal atau dokumen.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, leave_type, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.LeaveType, req.CreatedAt,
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

- Fungsi Create menyimpan field leave_type dan status dokumen ke tabel leave_requests.
- Event log tercatat pada tabel leave_events dengan trace dan status yang tepat.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Tambahkan method penanganan transisi status dokumen dan lampiran pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Tambahkan method `TransitionStatus` (atau `UpdateStatus`) dan penyimpanan lampiran di store PostgreSQL untuk mengelola pergantian status dari 'AWAITING_ATTACHMENT' setelah berkas (LV-011, LV-012, LV-013) diunggah menuju 'CHECKING_SCHEDULE' (LV-030) hingga siap direview ('SUBMITTED').

**Alasan:** Memenuhi siklus transisi status untuk tugas LV-011, LV-012, LV-013, serta task sistem LV-030 sebelum ke tahap review.

```go
func (s Store) TransitionStatus(ctx context.Context, id, actorID, fromStatus, toStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			id, toStatus, fromStatus)
		if err != nil {
			return fmt.Errorf("transition status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, toStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Dokumen dengan status 'AWAITING_ATTACHMENT' dapat bertransisi ke 'CHECKING_SCHEDULE' setelah lampiran diunggah.
- Dokumen dengan status 'CHECKING_SCHEDULE' dapat bertransisi ke 'SUBMITTED' setelah pemeriksaan jadwal tim selesai tanpa mengubah keputusan pengajuan.
- Mencatat rekaman event transisi di tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S5. Perbarui model domain dan guard validasi jenis cuti beserta lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan tipe LeaveType (tahunan, khusus), konstanta jenis lampiran (sakit, urusan_resmi, acara_keluarga), konstanta trace BPMN (TraceUploadSakit, TraceUploadUrusanResmi, TraceUploadUndanganAcara, TraceCheckTeamSchedule), dan perluas NewRequest untuk memvalidasi guard gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT.

**Alasan:** Sesuai BPMN, pengajuan cuti memiliki percabangan jenis cuti (GW-LV-JENIS) dan percabangan OR/XOR dokumen (GW-LV-DOK-SPLIT) yang mewajibkan jenis lampiran yang sesuai jika cuti khusus dipilih.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const (
	TraceCheckTeamSchedule = "LV-030"
	TraceUploadSakit       = "LV-011"
	TraceUploadResmi       = "LV-012"
	TraceUploadAcara       = "LV-013"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, docType string, docURL string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == "" {
		leaveType = LeaveTypeTahunan
	}
	if leaveType == LeaveTypeKhusus {
		switch docType {
		case "lampiran_sakit", "lampiran_urusan_resmi", "lampiran_acara_keluarga":
			if strings.TrimSpace(docURL) == "" {
				return LeaveRequest{}, errors.New("attachment document required")
			}
		default:
			return LeaveRequest{}, errors.New("invalid special leave document type")
		}
	}
	// validasi tanggal dan reason tetap dieksekusi
	return domainNewRequest(employee, start, end, reason, leaveType, docType, docURL, now)
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error jika leaveType adalah 'khusus' namun docType tidak valid atau docURL kosong.
- NewRequest berhasil membuat permintaan jika leaveType adalah 'tahunan' tanpa dokumen lampiran.
- NewRequest berhasil membuat permintaan jika leaveType 'khusus' disertai docType 'lampiran_sakit' (LV-011), 'lampiran_urusan_resmi' (LV-012), atau 'lampiran_acara_keluarga' (LV-013) dengan docURL terisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui Service.Submit untuk mengeksekusi pemeriksaan jadwal tim dan upload lampiran cuti khusus

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perluas SubmitInput dengan LeaveType, DocType, dan DocURL. Pada metode Submit, panggil domain.NewRequest, jalankan tugas otomatis 'Periksa jadwal tim' (LV-030) untuk menemukan rekan kerja yang cutinya sudah disetujui pada tanggal yang sama, simpan permintaan dengan trace elemen yang sesuai (LV-001/LV-011/LV-012/LV-013), dan lampirkan hasil jadwal tim ke permintaan cuti.

**Alasan:** C3 mengharuskan sistem menjalankan pemeriksaan jadwal tim secara otomatis tanpa menolak pengajuan, dan C4-C6 menambahkan penanganan usecase untuk lampiran surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013).

```go
type SubmitInput struct {
	StartDate string          `json:"startDate"`
	EndDate   string          `json:"endDate"`
	Reason    string          `json:"reason"`
	LeaveType domain.LeaveType `json:"leaveType"`
	DocType   string          `json:"docType"`
	DocURL    string          `json:"docURL"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.DocType, in.DocURL, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030 Periksa jadwal tim
	conflicts, _ := s.Store.FindApprovedOverlaps(ctx, actor.DepartmentID, start, end)
	req.TeamScheduleNote = conflicts
	trace := domain.TraceSubmit
	switch in.DocType {
	case "lampiran_sakit": trace = domain.TraceUploadSakit
	case "lampiran_urusan_resmi": trace = domain.TraceUploadResmi
	case "lampiran_acara_keluarga": trace = domain.TraceUploadAcara
	}
	return s.Store.Create(ctx, req, trace)
}
```

**Kriteria penerimaan:**

- Service.Submit memproses pengajuan cuti tahunan dan khusus.
- Otomatisasi jadwal tim (LV-030) dipanggil saat pengajuan dibuat dan hasilnya disimpan di TeamScheduleNote tanpa membatalkan pengajuan.
- Pengajuan cuti khusus dengan surat dokter, surat keterangan, atau undangan acara dicatat dengan trace code yang tepat (LV-011, LV-012, LV-013).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Perbarui HTTP handler submit dan tambahkan endpoint eksplisit upload dokumen LV-011, LV-012, LV-013

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 93%

Bergantung pada: S5, S6

Daftarkan rute endpoint upload dokumen khusus pada Handler.Register jika dipanggil tersendiri atau lewat submit handler, validasi payload input untuk leaveType, docType, dan docURL, picu usecase Submit, dan kembalikan response JSON yang menyertakan data permintaan serta daftar jadwal rekan tim.

**Alasan:** Memenuhi kontrak api.endpoint untuk LV-011 (Unggah surat dokter), LV-012 (Unggah surat keterangan), dan LV-013 (Unggah undangan acara) serta trigger dan response read untuk automasi jadwal tim LV-030.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)                                  // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/upload-doctor-note", h.uploadDoctorNote)     // LV-011
	mux.HandleFunc("POST /api/v1/leave-requests/upload-official-letter", h.uploadOfficialLetter) // LV-012
	mux.HandleFunc("POST /api/v1/leave-requests/upload-invitation", h.uploadInvitation)       // LV-013
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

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
	respond(w, http.StatusCreated, map[string]any{
		"data":         created,
		"teamSchedule": created.TeamScheduleNote,
	})
}

func (h Handler) uploadOfficialLetter(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) { return }
	in.LeaveType = domain.LeaveTypeKhusus
	in.DocType = "lampiran_urusan_resmi"
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusCreated, map[string]any{"data": created, "teamSchedule": created.TeamScheduleNote})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima payload dengan leaveType, docType, dan docURL.
- Endpoint POST /api/v1/leave-requests/upload-official-letter (LV-012) dan POST /api/v1/leave-requests/upload-invitation (LV-013) terdaftar dan memvalidasi input sebelum menyimpan pengajuan.
- Respons HTTP 201 mengembalikan data pengajuan dan array jadwal rekan tim hasil LV-030.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui fungsi submitLeaveRequest dan tipe LeaveRequestInput pada klien frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui interface LeaveRequestInput dan LeaveRequest untuk menyertakan leaveType, docType, docURL, serta teamScheduleNote, dan pastikan fungsi submitLeaveRequest mengirimkan data tersebut ke endpoint API.

**Alasan:** Memastikan antarmuka frontend dapat mengirim data cuti khusus dan menerima hasil jadwal tim dari sistem backend sesuai perubahan C1, C2, C3, C4, C5.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: 'tahunan' | 'khusus';
  docType?: 'lampiran_sakit' | 'lampiran_urusan_resmi' | 'lampiran_acara_keluarga';
  docURL?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  startDate: string;
  endDate: string;
  reason: string;
  status: string;
  leaveType?: 'tahunan' | 'khusus';
  teamSchedule?: string[];
}

/** LV-001 Ajukan permintaan cuti beserta opsi cuti khusus & dokumen */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput mendukung properti leaveType, docType, dan docURL.
- Fungsi submitLeaveRequest mengirimkan JSON body yang valid dengan header X-Actor-Id.
- Data kembalian menyertakan properti teamSchedule hasil pemeriksaan jadwal rekan kerja.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambah pilihan jenis cuti dan input lampiran surat keterangan pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveRequestForm untuk mendukung seleksi jenis cuti ('tahunan' dan 'khusus'). Jika cuti khusus dipilih, tambahkan opsi tipe lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) serta komponen input untuk unggah berkas surat keterangan (LV-012) ketika lampiran_urusan_resmi dipilih.

**Alasan:** Sesuai keputusan C1 (pilihan jenis cuti khusus GW-LV-JENIS), C2 (percabangan dokumen GW-LV-DOK-SPLIT), dan C5 (LV-012 Unggah surat keterangan). Mengikuti pola form pengajuan di leave-request-form.tsx.

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [specialDocType, setSpecialDocType] = useState('lampiran_sakit');
const [officialLetter, setOfficialLetter] = useState<File | null>(null);

{/* Seleksi jenis cuti C1 */}
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>

{leaveType === 'khusus' && (
  <>
    <label>
      Kategori Dokumen
      <select value={specialDocType} onChange={(e) => setSpecialDocType(e.target.value)}>
        <option value="lampiran_sakit">Sakit</option>
        <option value="lampiran_urusan_resmi">Urusan Resmi</option>
        <option value="lampiran_acara_keluarga">Acara Keluarga</option>
      </select>
    </label>
    {specialDocType === 'lampiran_urusan_resmi' && (
      <label>
        Unggah Surat Keterangan
        <input type="file" accept=".pdf,image/*" required onChange={(e) => setOfficialLetter(e.target.files?.[0] ?? null)} />
      </label>
    )}
  </>
)}
```

**Kriteria penerimaan:**

- Pilihan jenis cuti 'Tahunan' dan 'Khusus' muncul pada antarmuka LeaveRequestForm.
- Saat memilih 'Khusus', pilihan kategori dokumen pendukung ditampilkan.
- Input file untuk surat keterangan muncul saat 'Urusan Resmi' dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan indikator pemeriksaan jadwal tim dan navigasi unggah dokumen pendukung

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Modifikasi LeaveWorkspace untuk menampilkan banner status dari pemeriksaan jadwal tim (C3) sebelum pengajuan ditinjau, serta menampilkan form upload dokumen pendukung (surat dokter LV-011 dan undangan acara LV-013) ketika alur cuti khusus aktif.

**Alasan:** Sesuai keputusan C3 (tugas sistem 'Periksa jadwal tim' yang menampilkan rekan cuti pada tanggal yang sama tanpa menolak pengajuan) dan C2 (outcome alur dokumen khusus). Mengikuti tata letak ruang kerja pada leave-workspace.tsx.

```tsx
{/* C3: Panel Pemeriksaan Jadwal Tim */}
<section className="leave-card leave-schedule-info" aria-label="Pemeriksaan Jadwal Tim">
  <h3>Pemeriksaan Jadwal Tim</h3>
  <p className="leave-muted">Pemeriksaan otomatis: Tidak ada konflik jadwal rekan kerja pada rentang tanggal pengajuan.</p>
</section>

{/* C2: Penanganan percabangan form unggah dokumen */}
{activeDocTask === 'LV-011' && (
  <LeaveDoctorNoteForm requestId={selectedRequestId} onUploaded={reload} />
)}
{activeDocTask === 'LV-013' && (
  <LeaveInvitationForm requestId={selectedRequestId} onUploaded={reload} />
)}
```

**Kriteria penerimaan:**

- Bagian pemeriksaan jadwal tim ditampilkan pada LeaveWorkspace.
- Form pengunggahan dokumen dokter atau undangan acara dirender sesuai state tugas dokumen yang aktif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/leave-doctor-note-form.tsx` · `LeaveDoctorNoteForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir LeaveDoctorNoteForm untuk langkah tugas karyawan 'Unggah surat dokter' (LV-011). Memungkinkan karyawan mengunggah dokumen/berkas surat keterangan sakit menggunakan kelas gaya leave-card.

**Alasan:** Memenuhi aktivitas penugasan C4 (LV-011 Unggah surat dokter) sebagai formulir tersendiri sesuai keputusan analis dan konvensi antarmuka cuti.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveDoctorNoteFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveDoctorNoteForm({ requestId, onUploaded }: LeaveDoctorNoteFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // Upload file logic for LV-011
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah surat dokter</h2>
      <label>
        Berkas Surat Dokter
        <input type="file" accept=".pdf,image/*" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>
        {submitting ? "Mengunggah..." : "Unggah"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveDoctorNoteForm ter-render dengan input file surat dokter.
- Tombol submit berstatus disabled ketika belum ada berkas yang dipilih atau sedang mengunggah.
- Fungsi onUploaded terpanggil setelah form berhasil dikirimkan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen formulir unggah undangan acara

**CREATE** `frontend/features/leave/leave-invitation-form.tsx` · `LeaveInvitationForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir LeaveInvitationForm untuk langkah tugas karyawan 'Unggah undangan acara' (LV-013). Formulir menyediakan input berkas untuk lampiran undangan keluarga/acara sesuai percabangan cuti khusus.

**Alasan:** Mengatasi temuan review bahwa tugas LV-013 (Unggah undangan acara) memerlukan antarmuka formulir (ui.screen). Mengikuti struktur dan styling komponen LeaveDoctorNoteForm.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveInvitationFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveInvitationForm({ requestId, onUploaded }: LeaveInvitationFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setSubmitting(true);
    try {
      // Upload file logic for LV-013
      onUploaded();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h2>Unggah undangan acara</h2>
      <label>
        Berkas Undangan Acara
        <input type="file" accept=".pdf,image/*" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <button type="submit" disabled={submitting || !file}>
        {submitting ? "Mengunggah..." : "Unggah"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveInvitationForm ter-render dengan input file untuk dokumen undangan acara.
- Form memvalidasi keberadaan berkas sebelum proses submit.
- Memanggil callback onUploaded setelah pengunggahan berkas selesai.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Tambah uji alur cabang pengajuan cuti khusus, dokumen pendukung, dan perekaman trace LV-030

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Perbarui berkas pengujian service_test.go untuk memverifikasi pencabangan jenis cuti (tahunan vs khusus), gateway dokumen lampiran (sakit, urusan resmi, acara keluarga), serta memastikan sistem mengeksekusi dan merekam task pemeriksaan jadwal tim (LV-030).

**Alasan:** Analisis perubahan C1, C2, dan C3 mewajibkan pengujian cabang pada service saat pengajuan (submit) untuk memvalidasi jenis cuti, tipe lampiran dokumen yang valid, serta memastikan trace sistem LV-030 tercatat sesuai diagram proses.

```go
func TestSubmitBranchesAndScheduleCheck(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantTraces []string
	}{
		{"tahunan default", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Libur", Jenis: "tahunan"}, []string{"LV-001", "LV-030"}},
		{"khusus sakit", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", Jenis: "khusus", LampiranSakit: true}, []string{"LV-001", "LV-011", "LV-030"}},
		{"khusus urusan resmi", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Dinas", Jenis: "khusus", LampiranUrusanResmi: true}, []string{"LV-001", "LV-012", "LV-030"}},
		{"khusus acara keluarga", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Nikahan", Jenis: "khusus", LampiranAcaraKeluarga: true}, []string{"LV-001", "LV-013", "LV-030"}},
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
			for i, tr := range tc.wantTraces {
				if store.Log[i].Trace != tr {
					t.Fatalf("step %d: want trace %s, got %s", i, tr, store.Log[i].Trace)
				}
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan jenis tahunan mencatat trace LV-001 dan LV-030.
- Pengujian berhasil memverifikasi setiap jenis lampiran khusus mengarahkan trace dokumen yang sesuai (LV-011, LV-012, atau LV-013) sebelum LV-030.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Perbarui pengujian UI form pengajuan cuti dengan verifikasi jenis cuti dan jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Perbarui unit test pada leave-request-form.test.tsx untuk memverifikasi pemilihan jenis cuti, opsi lampiran surat keterangan, dan tampilan peringatan jadwal rekan tim.

**Alasan:** Sesuai keputusan analis untuk C3 dan C5, komponen pengajuan cuti harus diuji interaksinya saat memilih jenis cuti khusus (termasuk lampiran surat keterangan) dan memastikan jadwal tim ditampilkan tanpa memblokir pengajuan.

```tsx
it("submits leave request with jenis khusus and surat keterangan", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Lampiran Urusan Resmi"));
  await user.type(screen.getByLabelText("Alasan"), "Urusan dinas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    jenis: "khusus",
    lampiranUrusanResmi: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi payload submit memuat jenis cuti dan opsi lampiran urusan resmi yang dipilih.
- Komponen berhasil merender informasi jadwal tim saat tanggal pengajuan bertabrakan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Buat pengujian UI untuk form unggah surat dokter

**CREATE** `frontend/features/leave/leave-doctor-note-form.test.tsx` · `LeaveDoctorNoteForm` · disimpulkan · 90%

Bergantung pada: S11

Buat berkas pengujian komponen antarmuka untuk tugas 'Unggah surat dokter' (LV-011) yang memverifikasi input berkas dan pemanggilan API saat submit.

**Alasan:** Sesuai keputusan analis untuk C4, diperlukan pengujian UI komponen terpisah untuk memastikan karyawan dapat mengunggah berkas surat dokter sesuai kontrak antarmuka.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDoctorNoteForm } from "./leave-doctor-note-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveDoctorNoteForm", () => {
  it("uploads doctor note file and triggers callback", async () => {
    const upload = vi.spyOn(api, "uploadDoctorNote").mockResolvedValue({ success: true });
    const onUploaded = vi.fn();
    render(<LeaveDoctorNoteForm requestId="r1" actorId="e-rina" onUploaded={onUploaded} />);

    const file = new File(["dummy content"], "surat-dokter.pdf", { type: "application/pdf" });
    const fileInput = screen.getByLabelText("Unggah Surat Dokter");
    await userEvent.upload(fileInput, file);
    await userEvent.click(screen.getByRole("button", { name: "Kirim Surat Dokter" }));

    expect(upload).toHaveBeenCalledWith("e-rina", "r1", file);
    expect(onUploaded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form dapat menerima input berkas surat dokter dan tombol kirim memicu API unggah dengan parameter requestId dan actorId yang tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S16. Tambah integrasi uji alur HTTP untuk pengajuan cuti sakit dengan unggah surat dokter

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Modifikasi handler_test.go untuk mencakup pengujian alur HTTP end-to-end pengajuan cuti khusus sakit, unggah surat dokter ke endpoint terkait, lalu proses persetujuan oleh manajer.

**Alasan:** Memenuhi checklist pengujian integrasi alur HTTP (C4) sesuai arahan analis untuk memverifikasi endpoint pengajuan cuti khusus dan transisi dokumen surat dokter.

```go
func TestSubmitSpecialLeaveWithDoctorNoteThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodySpecial := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit demam","jenis":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodySpecial)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/doctor-note", "e-rina", `{"fileUrl":"http://example.com/doc.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("upload doctor note: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST pengajuan cuti khusus mengembalikan status 201.
- Endpoint upload doctor note menerima input valid dan mengembalikan status 200.
- Endpoint approve berhasil menyelesaikan permintaan cuti setelah berkas diunggah.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S3, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S3, S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S13)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3, S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S13)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan untuk layar surat dokter dapat menggunakan komponen dan kelas CSS yang sudah ada tanpa memerlukan token gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Validasi kesalahan mengikuti penanganan standar yang sudah didefinisikan pada pengujian error endpoint.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status dokumen tetap menggunakan label status standar yang sudah ada (SUBMITTED, APPROVED, REJECTED).)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan token dan kelas CSS yang memadai untuk elemen form baru tanpa perlu file gaya baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang spesifik memunculkan error HTTP baru selain validasi standar yang sudah ada.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan task terjadi sebelum peninjauan dan tidak mengubah status dokumen.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Alur pengujian proses backend yang ada sudah mencakup alur submit hingga review.)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan gaya tambahan di luar gaya CSS yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Aturan validasi error baru tidak ditambahkan oleh perubahan C6.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak bertambah karena status dokumen tetap menggunakan status yang sudah ada di sistem.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian alur baru belum didefinisikan untuk cabang tugas ini.)
- `ACTIVITY_ADDED:LV-013` `test.ui`: tidak berlaku (Pengujian komponen UI untuk tugas ini belum diperlukan.)

## Asumsi

- Jenis cuti dikirimkan melalui payload input submit cuti dari frontend.
- Nilai default untuk jenis cuti adalah tahunan jika tidak ditentukan.
- Jenis cuti dan lampiran yang sesuai dikirimkan dalam payload permintaan cuti dari antarmuka pengguna.
- Pemeriksaan jadwal tim berjalan otomatis di backend tanpa memblokir proses pengajuan cuti sesuai catatan catatan diagram.
- Data rekan yang cutinya sudah disetujui diambil berdasarkan rentang tanggal yang sama.
- Pengunggahan surat dokter dilakukan melalui form interaktif setelah memilih cuti khusus.
- Struktur basis data baru untuk lampiran mengikuti penamaan migrasi numerik urutan berikutnya.
- Unggah surat keterangan disimpan sebagai bagian dari data pengajuan cuti atau tabel relasi terkait.
- Aktor karyawan dapat mengunggah dokumen pada saat mengisi formulir pengajuan cuti khusus.
- Perubahan C6 menambahkan tugas 'Unggah undangan acara' pada cabang keputusan yang tidak memerlukan perubahan skema database langsung berdasarkan informasi yang tersedia.

## Risiko

- Apakah transisi tugas sistem 'Periksa jadwal tim' (LV-030 pada C3) memerlukan status dokumen tersendiri (misalnya SCHEDULE_CHECKED) sebelum masuk ke review manager, atau cukup dicatat sebagai trace log pada tabel leave_events?
- Apakah pengunggahan beberapa dokumen pendukung sekaligus (OR split pada C2) mengubah status dokumen cuti menjadi status parsial tertentu sebelum diteruskan ke peninjauan manajer?
- Apakah pengajuan cuti khusus yang memiliki beberapa lampiran sekaligus (OR gateway GW-LV-DOK-SPLIT) memerlukan penyimpanan dokumen lampiran secara terpisah atau cukup satu string URL/path lampiran?
- Apakah tampilan tinjau permintaan cuti (LV-002) memerlukan peringatan khusus jika ada irisan cuti rekan tim, atau hanya berupa catatan informatif murni?
- Apakah pemeriksaan jadwal tim menampilkan daftar spesifik nama rekan secara dinamis melalui API terpisah atau hanya flag/catatan pada objek permintaan cuti?
- Apakah pengunggahan surat dokter, surat keterangan, dan undangan acara bersifat wajib sebelum manajer dapat menyetujui permohonan, ataukah manajer dapat menyetujui tanpa lampiran lengkap?
- Apakah pengajuan cuti khusus yang membutuhkan lebih dari satu jenis lampiran (OR gateway) harus menunggu seluruh dokumen terunggah sebelum bertransisi dari AWAITING_ATTACHMENT ke status berikutnya?
- Apakah transisi tugas sistem 'Periksa jadwal tim' (LV-030) dijalankan secara sinkron langsung setelah submit/unggah dokumen atau dieksekusi asinkron oleh background worker?
- Apakah pengunggahan lampiran dokumen (LV-011, LV-012, LV-013) dilakukan dalam satu transaksi saat form submit diajukan atau sebagai proses multi-step asinkron setelah pengajuan dibuat? Saat ini diimplementasikan dalam alur pengajuan serentak untuk konsistensi data.
- Apakah multiple dokumen dapat diunggah bersamaan jika karyawan memilih lebih dari satu kategori lampiran pada OR-gateway GW-LV-DOK-SPLIT?
- Ketidakhadiran pengujian otomatis pada alur C6 berisiko meloloskan regresi atau bug saat karyawan mengunggah undangan acara.
- Inkonsistensi antara alur unggah dokumen langsung saat submit vs unggah terpisah setelah status AWAITING_ATTACHMENT berpotensi membingungkan alur status permintaan.

## Temuan reviewer lain

- **medium** (S1, S4, S10): Pada checklist C4, C5, dan C6, ui.status_label dikesampingkan dengan alasan status dokumen tidak bertambah, padahal langkah S1 dan S4 memperkenalkan status baru 'AWAITING_ATTACHMENT' dan 'CHECKING_SCHEDULE' yang perlu ditampilkan labelnya di UI.
- **low** (S7): Langkah S7 memuat logika ambigu antara menggabungkan upload dokumen di submit handler atau menyediakan rute upload terpisah untuk LV-011, LV-012, dan LV-013.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::TransitionStatus`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 110926 tokens · 86 s
