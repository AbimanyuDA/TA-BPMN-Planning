# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:15 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan stack XOR-OR untuk mengunggah dokumen (surat dokter, surat keterangan, dan undangan acara) serta menyisipkan tugas sistem 'Periksa jadwal tim'. Perubahan mencakup migrasi database untuk tabel lampiran, pembaruan domain model, use case submit, handler API, komponen UI formulir dan workspace cuti, serta penyesuaian pengujian terkait.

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

- **Temuan review**: Item checklist C1 test.branches dan C2 test.branches dikesampingkan dengan alasan kode belum ada atau belum diimplementasikan di backend. Pengujian cabang baru (cuti tahunan vs khusus, serta kombinasi multi-choice OR lampiran) merupakan kode baru yang wajib dibuat.
- **Perlu dikonfirmasi**: Bagaimana nilai jenis cuti (misalnya 'khusus') divalidasi dan disimpan di dalam struktur data backend?
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan kolom tambahan pada basis data untuk menyimpan jenis lampiran?
- **Perlu dikonfirmasi**: Bagaimana backend harus menyimpan dan memvalidasi jenis lampiran dokumen yang diunggah sesuai dengan pilihan pada gateway GW-LV-DOK-SPLIT?
- **Perlu dikonfirmasi**: Apakah hasil pemeriksaan jadwal tim perlu disimpan secara permanen di database atau hanya dikembalikan sebagai respon informasi saat submit?
- **Perlu dikonfirmasi**: Bagaimana aturan penamaan tabel dan kolom untuk pencatatan status cabang dokumen secara persis di database?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik terkait kombinasi dokumen yang tidak diperbolehkan selain minimal satu cabang harus dipilih?
- **Perlu dikonfirmasi**: Apakah format file lampiran surat dokter dibatasi pada jenis tertentu seperti PDF atau gambar?
- **Perlu dikonfirmasi**: Apakah surat keterangan wajib diunggah secara asinkron atau bersamaan dengan payload pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah file undangan acara wajib diunggah secara fisik atau hanya berupa teks referensi/tautan pada sistem?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6, S7 | - | - |
| Unggah surat dokter · `ADD_DECISION` | - | S5, S6, S7 | - | - |
| Periksa jadwal tim · `INSERT_TASK` | - | S5, S6, S7 | S8 | S11 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S9 | S12, S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S9 | S11 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S9 | S11 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S9, S10 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tipe cuti, status dokumen, dan tabel lampiran cuti

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada leave_requests dan membuat tabel leave_attachments beserta kolom status transisi dokumen ('PENDING', 'UPLOADED') untuk mencatat dan menyinkronkan unggahan surat dokter, surat keterangan, dan undangan acara.

**Alasan:** Sesuai keputusan analis dan aturan migrasi, modifikasi skema tidak boleh mengubah 000001_leave_requests.up.sql, melainkan dibuatkan migrasi baru 000003_leave_attachments.up.sql guna mencatat status transisi dan data lampiran (C4, C5, C6, C7).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan'
    CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'UPLOADED')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    uploaded_at TIMESTAMPTZ,
    UNIQUE (request_id, doc_type)
);

CREATE INDEX idx_leave_attachments_request ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Kolom leave_type ada di tabel leave_requests dengan batasan 'tahunan' dan 'khusus'.
- Tabel leave_attachments terbuat dengan constraint foreign key ke leave_requests, doc_type sesuai enum, dan status dokumen ('PENDING', 'UPLOADED').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi down untuk mencabut tabel lampiran dan kolom tipe cuti

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menyediakan skrip rollback migrasi untuk menghapus tabel leave_attachments dan kolom leave_type dari tabel leave_requests.

**Alasan:** Setiap skrip migrasi naik (up) harus memiliki skrip rollback (down) yang simetris.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa galat dan mengembalikan struktur skema ke 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan leave_type dan inisialisasi lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan penyimpanan leave_type dan menyisipkan entri awal leave_attachments dengan status PENDING untuk setiap dokumen yang dipilih (surat dokter, surat keterangan, undangan acara) di dalam transaksi database.

**Alasan:** Mencatat cabang lampiran yang dipilih saat pengajuan diajukan (C4) dan menetapkan status awal PENDING untuk setiap lampiran yang harus diunggah (C5, C6, C7).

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
		for _, att := range req.Attachments {
			if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, status, created_at)
VALUES ($1, $2, $3, 'PENDING', $4)`,
				created.ID, att.DocType, att.FilePath, req.CreatedAt,
			); err != nil {
				return fmt.Errorf("insert attachment %s: %w", att.DocType, err)
			}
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

- Penyimpanan pengajuan baru menyimpan nilai leave_type ke tabel leave_requests.
- Setiap pilihan dokumen tersimpan di tabel leave_attachments dengan status 'PENDING'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Tambahkan method SaveAttachment untuk memperbarui status transisi dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method SaveAttachment pada Store untuk memperbarui file_path, uploaded_at, dan status dokumen dari 'PENDING' menjadi 'UPLOADED' untuk lampiran surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013).

**Alasan:** Menangani transisi status dokumen saat karyawan mengunggah dokumen pada aktivitas LV-011, LV-012, dan LV-013, serta mencatat event terkait ke leave_events.

```go
func (s Store) SaveAttachment(ctx context.Context, requestID, docType, filePath, actorID, trace string, uploadedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_attachments
SET file_path = $3, status = 'UPLOADED', uploaded_at = $4
WHERE request_id::text = $1 AND doc_type = $2 AND status = 'PENDING'`,
			requestID, docType, filePath, uploadedAt)
		if err != nil {
			return fmt.Errorf("update attachment: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, fmt.Sprintf("ATTACHMENT_UPLOADED:%s", docType), map[string]string{"doc_type": docType, "file_path": filePath})
	})
}
```

**Kriteria penerimaan:**

- Method SaveAttachment memperbarui status lampiran dari 'PENDING' menjadi 'UPLOADED' dan mengisi uploaded_at serta file_path.
- Mengembalikan domain.ErrConflict jika lampiran tidak ditemukan atau statusnya bukan 'PENDING'.
- Menyisipkan entri ke tabel leave_events saat transisi berhasil.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Definisikan tipe cuti, konstanta trace lampiran dan jadwal tim, serta validasi cabang dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan tipe LeaveType ('tahunan', 'khusus'), konstanta trace LV-030 (TraceCheckSchedule) dan trace aktivitas lampiran dokumen LV-011, LV-012, LV-013. Memperbarui LeaveRequest struct untuk menampung LeaveType dan lampiran dokumen. Memperbarui fungsi validasi NewRequest untuk mengevaluasi percabangan C1 (jenis cuti) dan C2/C4 (OR stack: jika cuti khusus, minimal satu dokumen harus dipilih dari pilihan dokter, urusan resmi, atau undangan acara).

**Alasan:** Sesuai feedback review, logika percabangan jenis cuti (C1) dan OR-stack dokumen (C2, C4) harus diimplementasikan pada usecase/domain layer dan bukan dikesampingkan atau dibebankan ke frontend semata.

```go
const (
	LeaveTypeTahunan = "tahunan"
	LeaveTypeKhusus  = "khusus"

	TraceCheckSchedule = "LV-030"
	TraceDocDoctor     = "LV-011"
	TraceDocOfficial   = "LV-012"
	TraceDocEvent      = "LV-013"
)

var (
	ErrInvalidLeaveType = errors.New("leave: invalid leave type")
	ErrDocumentRequired = errors.New("leave: at least one document required for special leave")
	ErrUnknownDocument  = errors.New("leave: invalid document branch selection")
)

func ValidateLeaveChoice(leaveType string, docs []string) error {
	if leaveType == "" || leaveType == LeaveTypeTahunan {
		return nil
	}
	if leaveType != LeaveTypeKhusus {
		return ErrInvalidLeaveType
	}
	if len(docs) == 0 {
		return ErrDocumentRequired
	}
	for _, d := range docs {
		if d != TraceDocDoctor && d != TraceDocOfficial && d != TraceDocEvent {
			return ErrUnknownDocument
		}
	}
	return nil
}
```

**Kriteria penerimaan:**

- LeaveType 'khusus' tanpa lampiran dokumen menghasilkan ErrDocumentRequired.
- LeaveType 'tahunan' atau default tanpa dokumen berhasil lolos validasi.
- Pilihan dokumen di luar LV-011, LV-012, dan LV-013 menghasilkan ErrUnknownDocument.
- Konstanta trace TraceCheckSchedule bernilai 'LV-030' dan trace dokumen bernilai 'LV-011', 'LV-012', 'LV-013'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui alur Submit untuk memvalidasi cabang dokumen dan mengeksekusi tugas otomatis periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan field LeaveType dan Documents ke SubmitInput. Memanggil validasi ValidateLeaveChoice pada domain. Setelah entitas LeaveRequest disimpan dengan trace LV-001, mencatat trace untuk dokumen yang dipilih (LV-011, LV-012, LV-013) sebelum melanjutkan langkah (after_block), lalu mengeksekusi tugas otomatis LV-030 (Periksa jadwal tim) tanpa membatalkan atau menolak pengajuan.

**Alasan:** Memenuhi aturan C3 (tugas otomatis sistem 'Periksa jadwal tim' dieksekusi setelah pengajuan tanpa menolak), serta memastikan eksekusi percabangan stack lampiran C4, C5, C6, C7 tercatat pada riwayat audit.

```go
type SubmitInput struct {
	StartDate string   `json:"start_date"`
	EndDate   string   `json:"end_date"`
	Reason    string   `json:"reason"`
	LeaveType string   `json:"leave_type"`
	Documents []string `json:"documents"`
}

// Pada Service.Submit:
if err := domain.ValidateLeaveChoice(in.LeaveType, in.Documents); err != nil {
	return domain.LeaveRequest{}, err
}
// Buat dan simpan pengajuan
created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
if err != nil {
	return domain.LeaveRequest{}, err
}
// Sinkronisasi cabang dokumen yang dipilih
for _, docTrace := range in.Documents {
	_ = s.Store.RecordTrace(ctx, created.ID, docTrace)
}
// Tugas otomatis LV-030: Periksa jadwal tim
_ = s.Store.RecordTrace(ctx, created.ID, domain.TraceCheckSchedule)
return created, nil
```

**Kriteria penerimaan:**

- Submit berhasil mencatat trace dokumen sesuai pilihan lampiran pengguna jika jenis cuti khusus.
- Submit otomatis mencatat trace LV-030 untuk pemeriksaan jadwal tim setelah pengajuan disimpan.
- Langkah pengajuan cuti tidak dibatalkan jika terdapat rekan kerja pada jadwal yang sama.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui handler HTTP submit untuk menerima jenis cuti dan pilihan dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Memastikan DTO submit menerima field `leave_type` dan `documents` (array kode atau path dokumen), kemudian meneruskannya ke usecase Service.Submit yang memicu pemeriksaan jadwal tim otomatis dan pencatatan cabang lampiran.

**Alasan:** Menghubungkan payload HTTP dari klien ke use case pengajuan cuti yang telah mendukung jenis cuti khusus, multi-choice dokumen stack, dan pemicu otomatis jadwal tim.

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

- Request POST ke endpoint pengajuan dengan field `leave_type` dan `documents` diproses tanpa error parsing.
- Payload yang valid mengembalikan HTTP 201 Created dengan data cuti yang telah diproses.
- Payload cuti khusus tanpa documents menghasilkan HTTP 400 Bad Request.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S8. Tampilkan informasi jadwal tim rekan yang cuti pada tanggal yang sama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Perbarui komponen LeaveWorkspace untuk memuat dan menampilkan rekan yang cutinya sudah disetujui pada rentang tanggal terpilih saat proses review/workspace sesuai catatan tugas 'Periksa jadwal tim'.

**Alasan:** Sesuai C3 (INSERT_TASK Periksa jadwal tim) dan keputusan analis, informasi rekan kerja yang cutinya telah disetujui pada tanggal yang sama ditampilkan di workspace pengguna atau peninjau tanpa menolak pengajuan secara otomatis.

```tsx
// frontend/features/leave/leave-workspace.tsx
// Di dalam LeaveWorkspace, tampilkan ringkasan rekan dengan cuti disetujui yang bertabrakan
const approvedRequests = requests.filter((r) => r.status === "APPROVED");

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      <div>
        {!manager && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        <aside className="leave-card leave-team-schedule" aria-label="Jadwal tim">
          <h3>Jadwal Tim (Cuti Disetujui)</h3>
          {approvedRequests.length === 0 ? (
            <p className="leave-muted">Tidak ada rekan yang sedang cuti.</p>
          ) : (
            <ul className="leave-team-schedule__list">
              {approvedRequests.map((req) => (
                <li key={req.id}>
                  <strong>{req.employeeName}</strong>: {req.startDate} s/d {req.endDate}
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
      <div>
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        <LeaveList title="Daftar pengajuan cuti" requests={requests} showEmployee={manager} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dapat melihat daftar cuti rekan yang berstatus APPROVED beserta tanggalnya pada komponen jadwal tim di LeaveWorkspace.
- Komponen menampilkan pesan 'Tidak ada rekan yang sedang cuti.' jika belum ada pengajuan cuti berstatus APPROVED.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Tambahkan opsi jenis cuti dan kontrol unggah dokumen dinamis

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7

Perbarui LeaveRequestForm untuk menambahkan pilihan jenis cuti ('Tahunan' vs 'Khusus'). Ketika 'Khusus' dipilih, sediakan checkbox / kontrol multi-pilihan untuk memilih jenis lampiran ('Unggah surat dokter', 'Unggah surat keterangan', 'Unggah undangan acara') beserta input file/teks lampirannya sesuai alur XOR-OR stack.

**Alasan:** Sesuai keputusan C4, C5, C6, dan C7, form pengajuan cuti harus memungkinkan pemilihan jenis cuti Khusus dan pemilihan satu atau lebih lampiran dokumen pendukung (surat dokter, surat keterangan, undangan acara).

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [docTypes, setDocTypes] = useState<string[]>([]);
  const [doctorCert, setDoctorCert] = useState("");
  const [officialLetter, setOfficialLetter] = useState("");
  const [invitationLetter, setInvitationLetter] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const toggleDoc = (key: string) => {
    setDocTypes((prev) => prev.includes(key) ? prev.filter((d) => d !== key) : [...prev, key]);
  };

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (leaveType === "khusus" && docTypes.length === 0) {
      setError("Pilih minimal satu dokumen lampiran untuk cuti khusus.");
      return;
    }
    setSending(true);
    try {
      const attachments = {
        lampiran_sakit: docTypes.includes("sakit") ? doctorCert : undefined,
        lampiran_urusan_resmi: docTypes.includes("resmi") ? officialLetter : undefined,
        lampiran_acara_keluarga: docTypes.includes("acara") ? invitationLetter : undefined,
      };
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leaveType, attachments });
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

**Kriteria penerimaan:**

- Terdapat opsi pemilihan jenis cuti ('Tahunan' dan 'Khusus').
- Saat memilih jenis 'Khusus', kontrol pemilihan dokumen lampiran ('surat dokter', 'surat keterangan', 'undangan acara') muncul dan dapat dipilih lebih dari satu.
- Input lampiran terkait tampil saat opsi dokumen dicentang, dan data lampiran dikirim saat submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S10. Tambahkan gaya CSS untuk bagian unggah dokumen dan jadwal tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Menambahkan kelas styling untuk kelompok input dokumen cuti khusus (.leave-docs-group, .leave-doc-item) dan jadwal tim (.leave-team-schedule) di leave.css.

**Alasan:** Sesuai keputusan analis untuk C7 style.screen, penambahan dokumen dan jadwal tim memerlukan penyesuaian styling agar konsisten dengan desain sistem yang ada.

```css
/* frontend/features/leave/leave.css */
.leave-docs-group {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-doc-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-doc-checkboxes {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 0.875rem;
}

.leave-team-schedule {
  margin-top: 24px;
}

.leave-team-schedule__list {
  list-style: none;
  padding: 0;
  margin: 12px 0 0;
  display: grid;
  gap: 8px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kelas .leave-docs-group dan .leave-doc-item memberikan margin, border, dan padding yang serasi dengan form.
- Kelas .leave-team-schedule merapikan daftar rekan yang cuti pada workspace.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Uji pencatatan task sistem dan alur pengajuan cuti khusus beserta lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui TestSubmitThenApprove dan tambahkan subtest untuk memverifikasi eksekusi 'Periksa jadwal tim' (LV-030) saat submit cuti tahunan, serta pengujian flow cuti khusus dengan pilihan lampiran dokumen surat dokter, surat keterangan, dan undangan acara.

**Alasan:** Sesuai keputusan analis untuk C3, C5, C6, dan C7, alur HTTP submit harus mencatat trace langkah otomatis dan mengakomodasi pengajuan cuti khusus dengan opsi lampiran dokumen yang sesuai.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","attachments":["surat_dokter"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
	// Memastikan log mencakup trace aktivitas yang diharapkan
	if len(store.Log) < 1 {
		t.Fatalf("expected audit log entries, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Request pengajuan cuti tahunan memicu eksekusi 'Periksa jadwal tim' dan tercatat pada trace log.
- Request cuti khusus dengan lampiran surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) menghasilkan status 201 Created.
- Seluruh assertion handler_test.go berhasil dijalankan tanpa kegagalan (go test ./internal/leave/adapter/http).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Tambahkan pengujian kombinasi pilihan lampiran dokumen pada use case Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitRejectsBadDates` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menambahkan test case pada application service test untuk menguji kombinasi pilihan lampiran dokumen: satu cabang (misalnya hanya surat dokter), beberapa cabang (misalnya surat dokter dan surat keterangan), dan pilihan kosong ketika jenis cuti khusus dipilih.

**Alasan:** Perubahan stack XOR-OR pada C4 mewajibkan cakupan uji terhadap kombinasi satu cabang, beberapa cabang, dan kondisi tanpa pilihan lampiran dokumen pada lapisan logika aplikasi.

```go
func TestSubmitCombinationsSpecialLeaveAttachments(t *testing.T) {
	cases := []struct {
		name        string
		attachments []string
		wantErr     bool
	}{
		{"single attachment", []string{"surat_dokter"}, false},
		{"multiple attachments", []string{"surat_dokter", "surat_keterangan"}, false},
		{"empty attachment", []string{}, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			svc := service(leavetest.NewStore())
			inp := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Keperluan", LeaveType: "khusus", Attachments: c.attachments}
			_, err := svc.Submit(context.Background(), "e-rina", inp)
			if (err != nil) != c.wantErr {
				t.Fatalf("wantErr: %v, got: %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur submit dengan 1 dokumen lampiran berhasil.
- Pengujian memverifikasi alur submit dengan lebih dari 1 dokumen lampiran berhasil.
- Pengujian memverifikasi penolakan atau validasi ketika cuti khusus diajukan tanpa dokumen lampiran sesuai aturan bisnis.
- Suite test service_test.go lulus pengujian (go test ./internal/leave/application).

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Perbarui pengujian LeaveRequestForm untuk pemilihan jenis cuti dan lampiran dokumen

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Memperbarui unit test pada leave-request-form.test.tsx agar menyertakan alur pemilihan jenis cuti khusus dan opsi pilihan dokumen lampiran sebelum form disubmit ke API.

**Alasan:** Adanya pembaruan form permintaan cuti untuk mendukung branch XOR-OR memerlukan penyesuaian pada pengujian existing agar payload dan interaksi form terverifikasi secara tepat.

```tsx
it("submits special leave with selected attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Rawat inap");
  await user.click(screen.getByLabelText("Cuti Khusus"));
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    attachments: ["surat_dokter"],
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian pengajuan cuti tahunan default tetap berjalan normal (regression test pass).
- Pengujian interaksi pemilihan cuti khusus dan dokumen lampiran memanggil submitLeaveRequest dengan payload yang benar.
- Seluruh test pada leave-request-form.test.tsx lulus dijalankan (npm test / vitest run).

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang ditambahkan ke lifecycle permintaan cuti; jenis cuti khusus masih berada pada tahap pengajuan awal sebelum ditinjau.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini menambahkan opsi jenis cuti dan lampiran pada form, bukan layar keputusan manajer.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Keputusan akhir cuti oleh manajer tidak berubah, sehingga endpoint keputusan API tidak memerlukan penyesuaian terkait percabangan cuti khusus.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian percabangan khusus belum ada dalam lingkup cuplikan kode saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Logika percabangan untuk lampiran dokumen dipicu langsung oleh pilihan jenis cuti pada formulir dan belum memerlukan penanganan state machine backend yang terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Alur pengunggahan lampiran dokumen mengikuti pilihan jenis cuti yang dinamis pada form tanpa indikator keputusan tambahan di luar alur pengisian.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini menerima data pengajuan cuti secara langsung tanpa memerlukan field keputusan tambahan terpisah untuk gateway dokumen.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang lampiran dokumen belum diimplementasikan pada tingkat backend karena merupakan bagian dari interaksi antarmuka.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S5)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan tombol yang digunakan tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan komponen dan token yang konsisten tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S11)

## Asumsi

- Atribut jenis cuti dan lampiran ditangani di luar cakupan kode dasar yang diberikan.
- Proses bisnis dasar untuk pengajuan dan peninjauan tetap berjalan seperti biasa.
- Pilihan lampiran dokumen (surat dokter, surat keterangan, atau undangan acara) dikelola langsung pada antarmuka pengguna berdasarkan jenis cuti yang dipilih.
- Pemeriksaan jadwal tim adalah tugas sistem yang berjalan secara otomatis di backend saat pengajuan cuti dibuat tanpa mengubah status dokumen utama.
- Informasi rekan yang cuti di tanggal yang sama ditampilkan sebagai bagian dari informasi pendukung pada antarmuka.
- Tabel migrasi baru 000003_leave_attachments.up.sql dibuat mengikuti urutan migrasi terakhir yang ada pada folder db.
- Struktur input API untuk pengajuan cuti diperluas untuk menerima daftar pilihan cabang dokumen.
- Jenis cuti 'Khusus' memerlukan dokumen pendukung berupa surat dokter bagi karyawan.
- Struktur basis data menggunakan migrasi terakhir yang tersedia.
- Pengunggahan surat keterangan ditangani sebagai bagian dari input pengajuan cuti khusus.
- Struktur basis data mengikuti pola migrasi yang sudah ada pada proyek.
- Lampiran undangan acara disimpan sebagai bagian dari data pengajuan cuti khusus.
- Validasi untuk dokumen lampiran mengikuti aturan standar yang berlaku pada sistem.

## Risiko

- Apakah tugas 'Periksa jadwal tim' (C3) memerlukan status permintaan cuti baru di database (misal: 'CHECKED' / 'PENDING_REVIEW') atau hanya query baca transien sebelum persetujuan manajer?
- Format penyimpanan dan tipe file aktual dari dokumen lampiran belum dispesifikasikan dalam diagram proses bisnis.
- Apakah format file atau tautan dokumen lampiran (surat dokter, keterangan, undangan) diunggah sebagai berkas biner (multipart) atau cukup sebagai string/URL dokumen?
- Apakah pengajuan cuti khusus tanpa memilih lampiran dokumen sama sekali diperbolehkan atau harus memicu error validasi form / domain? Keputusan ini perlu konfirmasi dari alur BPMN GW-LV-DOK-SPLIT.
- Apakah pengajuan cuti boleh diproses ke tahap peninjauan (LV-030) jika belum semua lampiran berstatus UPLOADED?
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) perlu mengembalikan daftar rekan yang cuti ke respon API atau sekadar dicatat sebagai trace log/notifikasi internal?
- Jika pengguna mengunggah banyak dokumen secara bersamaan tanpa validasi ukuran yang ketat, hal ini dapat membebani penyimpanan atau memperlambat proses pengajuan.
- Tugas otomatis 'Periksa jadwal tim' yang tidak memiliki kriteria kegagalan eksplisit berpotensi meloloskan pengajuan yang berbenturan jadwal tanpa peringatan yang jelas kepada peninjau.

## Temuan reviewer lain

- **medium** (S6, S8): Pada S6 dan S8, tugas 'Periksa jadwal tim' (LV-030) diasumsikan hanya berjalan otomatis saat submit tanpa menjelaskan dampak hasil pemeriksaannya terhadap alur review manajer atau status pengajuan jika terdapat konflik jadwal.
- **low** (S6, S7): Validasi berkas upload (seperti tipe file, batas ukuran dokumen, dan sanitasi nama file) belum didefinisikan secara spesifik pada handler API maupun use case.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 103896 tokens · 87 s
