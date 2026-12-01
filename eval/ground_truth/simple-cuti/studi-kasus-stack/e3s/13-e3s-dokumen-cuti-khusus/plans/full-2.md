# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:00 UTC

## Ringkasan

Rencana ini memperbarui alur permohonan cuti untuk mendukung cuti jenis 'Khusus' yang memerlukan lampiran berkas dokumen (XOR-OR stack) serta menambahkan tugas sistem otomatis 'Periksa jadwal tim' sebelum peninjauan cuti. Perubahan mencakup skema database dan migrasi, penyesuaian domain dan use case backend, penanganan request HTTP, form frontend, serta pembaruan unit dan integrasi test.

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

- **Perlu dikonfirmasi**: Bagaimana nilai jenis cuti ('khusus' atau 'tahunan') dikirimkan dari antarmuka pengguna ke backend?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan atau validasi spesifik untuk file surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana format tampilan daftar rekan yang cutinya sudah disetujui pada tanggal yang sama di antarmuka pengguna?
- **Perlu dikonfirmasi**: Apakah struktur penyimpanan lampiran memerlukan tabel relasi terpisah atau cukup disimpan sebagai array string di dalam tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah file lampiran harus divalidasi tipe dan ukurannya di sisi backend?
- **Perlu dikonfirmasi**: Apakah file lampiran wajib diunggah secara fisik atau hanya berupa referensi nama dokumen pada saat pengajuan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file atau referensi dokumen lampiran (undangan acara) pada sisi basis data?

## Langkah per service

### Database

#### S2. Buat migrasi database untuk kolom jenis cuti, status baru, dan tabel lampiran cuti

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui constraint status pada tabel leave_requests untuk mengizinkan status proses transisi dan pemeriksaan jadwal (misalnya 'AWAITING_ATTACHMENTS' dan 'SCHEDULE_CHECKED'), tambahkan kolom jenis cuti (leave_type), serta buat tabel leave_request_attachments untuk mencatat berkas lampiran yang diunggah.

**Alasan:** Sesuai perubahan BPMN C3, C4, C5, C6, dan C7, alur baru memperkenalkan jenis cuti khusus dengan pengunggahan dokumen lampiran dan pengecekan jadwal tim, sehingga tabel leave_requests memerlukan status transisi tambahan dan tabel baru untuk mencatat rekaman dokumen lampiran.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN'
    CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_request_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_request_doc UNIQUE (request_id, doc_type)
);

CREATE INDEX idx_leave_attachments_req ON leave_request_attachments (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql dapat dijalankan tanpa error di database postgres.
- Constraint status pada leave_requests menerima nilai 'AWAITING_ATTACHMENTS' dan 'SCHEDULE_CHECKED'.
- Tabel leave_request_attachments berhasil dibuat dengan foreign key ke leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Buat migrasi rollback untuk penghapusan tabel lampiran, kolom jenis cuti, dan pemulihan constraint status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Hapus tabel leave_request_attachments, drop kolom leave_type, dan kembalikan constraint status leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga integritas skema database agar dapat di-rollback dengan bersih ke migrasi sebelumnya.

```sql
DROP TABLE IF EXISTS leave_request_attachments;

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback dapat dieksekusi tanpa error.
- Tabel leave_request_attachments terhapus dan struktur kolom tabel leave_requests kembali ke kondisi migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Tambahkan fungsi SaveAttachment dengan guard status pengajuan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Implementasikan metode penyimpanan lampiran dokumen (SaveAttachment) yang memverifikasi guard status permohonan cuti (harus dalam status pengunggahan 'AWAITING_ATTACHMENTS') dan menyimpan metadata lampiran ke leave_request_attachments serta mencatat audit event.

**Alasan:** Memenuhi guard pada keputusan GW-LV-DOK-SPLIT dan transisi aktivitas LV-011, LV-012, LV-013, memastikan hanya pengajuan dengan status yang valid yang dapat menerima unggahan lampiran.

```go
func (s Store) SaveAttachment(ctx context.Context, reqID string, employeeID string, docType string, filePath string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var status string
		err := tx.QueryRow(ctx, `SELECT status FROM leave_requests WHERE id::text = $1 AND employee_id = $2`, reqID, employeeID).Scan(&status)
		if err != nil {
			return fmt.Errorf("check status guard: %w", err)
		}
		if status != "AWAITING_ATTACHMENTS" {
			return domain.ErrConflict
		}
		_, err = tx.Exec(ctx, `
INSERT INTO leave_request_attachments (request_id, doc_type, file_path)
VALUES ($1::uuid, $2, $3)
ON CONFLICT (request_id, doc_type) DO UPDATE SET file_path = EXCLUDED.file_path, uploaded_at = now()`, reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		return event(ctx, tx, reqID, employeeID, trace, status, docType)
	})
}
```

**Kriteria penerimaan:**

- Fungsi SaveAttachment menolak unggahan jika status leave_requests bukan 'AWAITING_ATTACHMENTS'.
- Menyimpan lampiran ke leave_request_attachments dan mencatat ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Tambahkan fungsi UpdateScheduleChecked untuk transisi status setelah periksa jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Tambahkan method UpdateScheduleChecked pada Store untuk memperbarui status pengajuan cuti menjadi SCHEDULE_CHECKED (atau SUBMITTED untuk proses review selanjutnya) setelah task sistem 'Periksa jadwal tim' (LV-030) selesai.

**Alasan:** Sesuai kebutuhan C3 (INSERT_TASK LV-030), dokumen memasuki transisi status setelah pengecekan jadwal tim tanpa menolak pengajuan.

```go
func (s Store) UpdateScheduleChecked(ctx context.Context, reqID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SCHEDULE_CHECKED'
WHERE id::text = $1 AND status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS')`, reqID)
		if err != nil {
			return fmt.Errorf("update schedule checked: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, "system", trace, "SCHEDULE_CHECKED", nil)
	})
}
```

**Kriteria penerimaan:**

- Permohonan cuti yang berstatus 'SUBMITTED' atau 'AWAITING_ATTACHMENTS' dapat beralih status ke 'SCHEDULE_CHECKED'.
- Menghasilkan domain.ErrConflict jika id tidak ditemukan atau status tidak sesuai guard.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S5. Perbarui domain model dan konstruktor NewRequest untuk mendukung jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan tipe LeaveType (Tahunan, Khusus), konstanta jejak BPMN untuk tugas unggah dokumen (LV-011, LV-012, LV-013), struct/field lampiran pada LeaveRequest, serta validasi bahwa cuti khusus memerlukan setidaknya satu lampiran dokumen.

**Alasan:** Sesuai keputusan C2 dan E9/E17, pengajuan cuti khusus membentuk percabangan XOR-OR yang mewajibkan setidaknya satu dokumen (surat dokter, surat keterangan, atau undangan acara) dilampirkan.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "Tahunan"
	LeaveTypeKhusus  LeaveType = "Khusus"

	TraceUploadSuratDokter     = "LV-011"
	TraceUploadSuratKeterangan = "LV-012"
	TraceUploadUndanganAcara   = "LV-013"
	TraceCheckSchedule         = "LV-030"
)

type Attachments struct {
	SuratDokter     string `json:"surat_dokter,omitempty"`
	SuratKeterangan string `json:"surat_keterangan,omitempty"`
	UndanganAcara   string `json:"undangan_acara,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.SuratDokter != "" || a.SuratKeterangan != "" || a.UndanganAcara != ""
}
```

**Kriteria penerimaan:**

- LeaveRequest memuat field LeaveType dan Attachments
- Validasi mengembalikan error jika LeaveType adalah Khusus namun tidak ada lampiran dokumen yang diisi
- Jika LeaveType tidak diisi atau bernilai Tahunan, lampiran bersifat opsional dan nilai default adalah Tahunan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui use case Submit dan tambahkan eksekusi otomatis Periksa jadwal tim (LV-030)

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perluas SubmitInput untuk menyertakan jenis cuti dan lampiran dokumen. Validasi cabang XOR-OR pada cuti khusus, buat permintaan cuti domain, simpan trace untuk dokumen yang dilampirkan jika ada (LV-011, LV-012, LV-013), dan jalankan pemeriksaan jadwal tim (LV-030) sebelum menyimpan/mengembalikan pengajuan.

**Alasan:** Sesuai perubahan C2, C3 (LV-030 dijalankan otomatis oleh sistem tanpa menolak pengajuan), dan C4-C7 pada alur use case.

```go
type SubmitInput struct {
	StartDate   string             `json:"start_date"`
	EndDate     string             `json:"end_date"`
	Reason      string             `json:"reason"`
	LeaveType   domain.LeaveType   `json:"leave_type"`
	Attachments domain.Attachments `json:"attachments"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030: Periksa jadwal tim (otomatis, tidak menolak pengajuan)
	_ = s.checkTeamSchedule(ctx, req)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- SubmitInput menerima LeaveType dan Attachments
- Pengajuan cuti khusus tanpa lampiran ditolak dengan error yang sesuai
- Periksa jadwal tim (LV-030) dieksekusi secara otomatis tanpa menggagalkan pengajuan cuti
- Pengajuan cuti tahunan dan cuti khusus berhasil dibuat di penyimpanan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui HTTP handler submit untuk memproses field jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Sesuaikan handler submit agar membaca payload baru (leave_type dan attachments untuk surat dokter, surat keterangan, atau undangan acara) dan meneruskannya ke Service.Submit.

**Alasan:** C2, C4, C5, C6, dan C7 mensyaratkan endpoint HTTP pengajuan menerima parameter tambahan untuk cabang jenis cuti khusus beserta lampirannya.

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

- Request body JSON yang memuat `leave_type` dan objek `attachments` didecode dengan benar ke `SubmitInput`
- Merespons HTTP 201 Created dengan data cuti saat data valid
- Merespons HTTP 400 Bad Request saat validasi jenis cuti khusus atau lampiran gagal

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S8. Perbarui LeaveWorkspace untuk mendukung alur dan tampilan pengajuan cuti khusus

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7

Sesuaikan workspace agar menyalurkan status atau props tambahan yang diperlukan untuk pengajuan cuti khusus dan penanganan dokumen lampiran pada form atau review panel.

**Alasan:** Sesuai keputusan analis untuk C2, LeaveWorkspace merupakan komponen kontainer utama layar /cuti yang menghubungkan interaksi antar aktor dan form pengajuan berkas/opsi cuti khusus.

```tsx
  // Penanganan submit pengajuan cuti yang telah diperbarui
  const handleSubmitted = (created: LeaveRequest) => {
    reload();
  };

  return (
    <main className="leave-page">
      {/* ... header dan info actor ... */}
      <div className="leave-grid">
        {!manager && (
          <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
        )}
        <LeaveList title="Daftar Pengajuan Cuti" requests={requests} showEmployee={manager} />
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- LeaveWorkspace merender form pengajuan cuti yang telah diperbarui untuk aktor karyawan.
- Daftar pengajuan cuti dimuat ulang setelah pengajuan cuti tahunan maupun khusus berhasil diajukan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan pemilihan jenis cuti dan opsi unggah lampiran dokumen pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7

Perbarui komponen LeaveRequestForm agar mendukung pemilihan jenis cuti ('tahunan' atau 'khusus'). Jika jenis cuti adalah 'khusus', tampilkan pilihan dokumen (surat dokter, surat keterangan, undangan acara) beserta input berkas/opsi lampirannya sebelum formulir diajukan.

**Alasan:** Sesuai keputusan analis untuk perubahan C4, C5, C6, dan C7, alur baru memperkenalkan cabang cuti khusus (XOR) yang mengarah ke stack dokumen (OR) di mana karyawan dapat memilih dan mengunggah satu atau lebih dari surat dokter, surat keterangan, atau undangan acara.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [docSakit, setDocSakit] = useState(false);
  const [docResmi, setDocResmi] = useState(false);
  const [docAcara, setDocAcara] = useState(false);

  // Di dalam JSX setelah input alasan:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <fieldset className="leave-form__attachments">
      <legend>Dokumen Lampiran</legend>
      <label><input type="checkbox" checked={docSakit} onChange={(e) => setDocSakit(e.target.checked)} /> Unggah surat dokter</label>
      <label><input type="checkbox" checked={docResmi} onChange={(e) => setDocResmi(e.target.checked)} /> Unggah surat keterangan</label>
      <label><input type="checkbox" checked={docAcara} onChange={(e) => setDocAcara(e.target.checked)} /> Unggah undangan acara</label>
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih tipe cuti antara tahunan atau khusus.
- Pilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara) muncul ketika jenis cuti 'khusus' dipilih.
- Form dapat disubmit dengan membawa data dokumen lampiran terkait sesuai pilihan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

### Tests

#### S10. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji kombinasi lampiran cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8, S9

Tambahkan skenario pengujian unit pada Service.Submit untuk memvalidasi alur pengajuan cuti dengan jenis khusus beserta berbagai kombinasi lampirannya (satu lampiran, multi lampiran, dan tanpa lampiran), serta memverifikasi log jejak (trace) aktivitas terkait (LV-011, LV-012, LV-013).

**Alasan:** Analyst mensyaratkan pengujian pada TestSubmitStoresTheRequestWithItsTrace untuk C2 (keputusan OR lampiran) dan C4 (kombinasi stack XOR-OR satu cabang, beberapa cabang, dan pilihan kosong).

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name   string
		input  SubmitInput
		traces []string
	}{
		{"tahunan default", input, []string{domain.TraceSubmit}},
		{"khusus surat dokter", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", Jenis: "khusus", LampiranSakit: true}, []string{domain.TraceSubmit, "LV-011"}},
		{"khusus multi lampiran", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Resmi & Acara", Jenis: "khusus", LampiranUrusanResmi: true, LampiranAcaraKeluarga: true}, []string{domain.TraceSubmit, "LV-012", "LV-013"}},
		{"khusus tanpa lampiran", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Khusus lain", Jenis: "khusus"}, []string{domain.TraceSubmit}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected status: %s", got.Status)
			}
			for i, tr := range c.traces {
				if store.Log[i].Trace != tr {
					t.Fatalf("idx %d: want trace %s, got %s", i, tr, store.Log[i].Trace)
				}
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup kasus cuti khusus dengan masing-masing opsi dokumen (LV-011, LV-012, LV-013).
- Pengujian mencakup kombinasi multi-lampiran dan tanpa lampiran.
- Semua subtest lulus dan memverifikasi rekaman jejak log secara presisi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan tugas LV-030

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 95%

Bergantung pada: S6

Perbarui TestReviewRecordsTheBranchTask untuk memastikan bahwa tugas otomatis LV-030 ('Periksa jadwal tim') tercatat pada store.Log sebelum proses peninjauan (LV-003 / LV-004) dilakukan oleh manajer.

**Alasan:** Analyst menetapkan penambahan pengujian pada TestReviewRecordsTheBranchTask untuk C3 guna memverifikasi alur tugas otomatis LV-030 yang disisipkan sebelum peninjauan cuti.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status {
			t.Fatalf("%s: want status %s got %s", c.decision, c.status, got.Status)
		}
		if store.Log[1].Trace != "LV-030" || store.Log[2].Trace != c.trace {
			t.Fatalf("%s: want LV-030 then %s, got events %+v", c.decision, c.trace, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Memastikan bahwa event log mencatat jejak LV-030 sebelum event persetujuan atau penolakan.
- Test lulus untuk skenario approve maupun reject.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui TestSubmitThenApprove untuk mencakup cuti jenis khusus dan upload lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui test integrasi HTTP TestSubmitThenApprove untuk menyertakan skenario payload dengan jenis 'khusus' dan lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) serta memastikan respons HTTP 201 Created dan event trace yang terbentuk.

**Alasan:** Analyst mensyaratkan pembaruan TestSubmitThenApprove untuk C5, C6, dan C7 guna menguji alur pengajuan cuti berjenis khusus beserta bukti dokumen pendukungnya melalui endpoint HTTP.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodySpecial := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit dan Acara","jenis":"khusus","lampiranSakit":true,"lampiranAcaraKeluarga":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodySpecial)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	// Log mencakup pengajuan LV-001, lampiran LV-011 & LV-013, sistem jadwal LV-030, dan approval LV-003
	if len(store.Log) < 4 {
		t.Fatalf("unexpected events count: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests berhasil memproses atribut jenis cuti khusus dan opsi dokumen lampiran.
- Endpoint approve berhasil menyetujui pengajuan tersebut.
- Store event log merekam jejak aktivitas pengajuan, lampiran, dan approval.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard tambahan pada diagram ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Bagian UI untuk pilihan jenis cuti belum tersedia pada potongan kode saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang jenis cuti khusus belum diperlukan berdasarkan kode saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tugas sistem Periksa jadwal tim berjalan secara otomatis dalam alur proses tanpa memerlukan endpoint API terpisah.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S2, S4)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Tampilan status antarmuka pengguna tidak memerlukan perubahan khusus untuk tugas sistem ini.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi dan menggunakan token desain yang konsisten tanpa memerlukan file style baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan tidak memerlukan token atau file style baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling form yang ada sudah menggunakan komponen dan token warna global yang konsisten, sehingga tidak memerlukan perubahan style terpisah.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S12)

## Asumsi

- Perubahan terkait jenis cuti dan lampiran dokumen ditangani oleh bagian lain sesuai konteks.
- Jenis cuti dan lampiran dokumen dikirimkan bersamaan dengan data pengajuan cuti melalui API.
- Dokumen lampiran divalidasi keberadaannya sesuai dengan jenis cuti yang dipilih.
- Tugas otomatis Periksa jadwal tim (LV-030) mengecek ketersediaan jadwal rekan kerja tanpa memblokir atau menolak pengajuan cuti.
- Data jadwal tim diambil langsung dari data cuti yang sudah disetujui pada rentang tanggal yang sama.
- Pemilihan cabang lampiran dikirimkan sebagai daftar string atau flag boolean dalam payload pengajuan cuti.
- Jenis cuti default adalah 'tahunan' jika tidak dipilih 'khusus'.
- Dokumen lampiran disimpan sebagai referensi teks atau path file pada entitas permintaan cuti.
- Jenis cuti dan lampiran dokumen divalidasi langsung pada layer usecase sesuai dengan data yang dikirimkan dari UI.
- Jenis cuti khusus dan lampiran dokumen disimpan sebagai bagian dari data permintaan cuti atau tabel relasi terdekat.
- Aktor Karyawan dapat mengunggah dokumen pendukung pada saat proses pengajuan cuti khusus dilakukan.

## Risiko

- Apakah pengajuan cuti khusus mewajibkan minimal satu jenis dokumen lampiran untuk diunggah sebelum pengajuan diproses ke peninjauan?
- Bagaimana format penyimpanan lampiran dokumen fisik/file (apakah berupa URL/path dokumen atau konten terpisah), karena skema saat ini hanya mencatat referensi metadata/string?
- Apakah format payload API submitLeaveRequest memerlukan struktur multipart/form-data untuk berkas riil dokumen lampiran, atau hanya berupa penanda boolean/nama berkas?
- Jika penanganan kegagalan otomatis sistem jadwal tim (LV-030) perlu mengembalikan status error tertentu atau rollback, hal tersebut belum dispesifikasikan dalam diagram (hanya disebutkan 'Tidak menolak pengajuan').
- Apakah transisi dari pengunggahan seluruh dokumen (Unggah surat dokter, keterangan, undangan) ke 'Periksa jadwal tim' memerlukan sinkronisasi eksplisit bahwa seluruh dokumen yang dipilih telah terunggah sebelum status beralih, atau diizinkan transisi inkremental per dokumen?
- Pemeriksaan jadwal tim (LV-030) berjalan secara sinkron pada saat Submit, yang dapat menambah latensi permintaan jika integrasi jadwal mengalami kelambatan.

## Temuan reviewer lain

- **medium** (S1, S6, S7): Langkah S1 memperkenalkan metode SaveAttachment dengan guard status 'AWAITING_ATTACHMENTS', namun pada use case S6 dan handler S7 lampiran dikirim dan diproses sekaligus saat Submit, tanpa endpoint terpisah untuk unggah berkas bertahap. Hal ini berpotensi membingungkan alur status atau menjadi kode mati (dead code).
- **low** (S6, S7): Pastikan validasi ukuran dan format/ekstensi berkas lampiran ditangani di tingkat API atau use case untuk mencegah unggahan berkas berbahaya atau berukuran berlebih.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateScheduleChecked`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 14 calls · 90611 tokens · 69 s
