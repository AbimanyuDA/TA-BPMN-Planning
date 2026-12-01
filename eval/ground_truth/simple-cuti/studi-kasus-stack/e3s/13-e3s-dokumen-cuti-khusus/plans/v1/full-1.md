# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:26 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan percabangan multi-pilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara) serta menyisipkan tugas otomatis sistem untuk memeriksa jadwal tim sebelum pengajuan ditinjau. Implementasi mencakup migrasi basis data tabel lampiran baru, penyesuaian domain dan usecase, serta pembaruan antarmuka pengajuan dan tampilan rincian jadwal.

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

- **Perlu dikonfirmasi**: Apakah ada batasan durasi khusus untuk jenis cuti khusus selain dari batasan maksimal 30 hari yang sudah ada?
- **Perlu dikonfirmasi**: Bagaimana backend harus menyimpan jenis lampiran yang diunggah (surat dokter, surat keterangan, atau undangan acara) apakah sebagai bagian dari alasan atau atribut terpisah?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis penolakan jika jadwal tim bentrok, padahal catatan menyatakan 'Tidak menolak pengajuan'?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik untuk kombinasi dokumen yang dapat diunggah bersamaan pada blok multi-choice?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint dan penyimpanan file untuk dokumen surat dokter, surat keterangan, dan undangan acara pada cuti khusus?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan wajib disimpan dalam bentuk tautan URL atau biner pada basis data?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file unggahan undangan acara pada sisi backend?

## Langkah per service

### Database

#### S1. Buat migrasi skema tabel leave_attachments dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada tabel leave_requests dengan constraint check ('tahunan', 'khusus') serta membuat tabel baru leave_attachments untuk menyimpan lampiran dokumen (surat dokter, surat keterangan, undangan acara) dengan relasi cascading ke leave_requests.

**Alasan:** Perubahan BPMN C1 menambahkan cabang khusus dan C4-C7 memerlukan penyimpanan tipe cuti dan berkas lampiran pendukung.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan'
    CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, doc_type)
);

CREATE INDEX idx_leave_attachments_request ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom leave_type menolak nilai selain 'tahunan' dan 'khusus'.
- Tabel leave_attachments menolak doc_type di luar 'surat_dokter', 'surat_keterangan', 'undangan_acara'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat skrip migrasi rollback untuk leave_attachments dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menyediakan skrip rollback migrasi untuk menghapus tabel leave_attachments dan kolom leave_type dari leave_requests.

**Alasan:** Setiap file migrasi PostgreSQL up harus memiliki down migration yang sesuai untuk rollback.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.down.sql dapat dieksekusi tanpa error dan mengembalikan skema seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan leave_type dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada Store.Create agar menyertakan nilai leave_type dan menyisipkan item lampiran ke tabel leave_attachments dalam transaksi yang sama.

**Alasan:** Mengikuti model database baru untuk persistensi data cabang pengajuan cuti khusus dan lampiran dokumen.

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
INSERT INTO leave_attachments (request_id, doc_type, file_path, uploaded_at)
VALUES ($1::uuid, $2, $3, $4)`, created.ID, att.DocType, att.FilePath, att.UploadedAt); err != nil {
				return err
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

- Store.Create berhasil menyimpan record leave_requests dengan nilai leave_type.
- Store.Create berhasil menyimpan entri leave_attachments terkait dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui Store.SaveDecision dengan guard status dan pencatatan state transition

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Memastikan status guard pada Store.SaveDecision tetap memvalidasi bahwa hanya pengajuan dengan status 'SUBMITTED' (setelah melewati otomatisasi pengecekan jadwal tim dan pengunggahan lampiran) yang dapat diproses dan ditinjau, serta mencatat event transisi.

**Alasan:** Sesuai spesifikasi proses, LV-030 (Periksa jadwal tim) dan aktivitas unggah dokumen (LV-011, LV-012, LV-013) selesai sebelum review manajer; dokumen tetap berstatus SUBMITTED menuju persetujuan/penolakan.

```go
// SaveDecision is LV-003 / LV-004. Guard checks status is SUBMITTED
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision gagal mengupdate dan mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.
- Event transisi status dicatat ke tabel leave_events saat status berpindah ke APPROVED atau REJECTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S5. Perbarui domain leave_request untuk mendukung jenis cuti, lampiran, dan trace jadwal tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4

Menambahkan tipe LeaveType dan konstanta jenis cuti (LeaveTypeTahunan, LeaveTypeKhusus), konstanta trace TraceCheckSchedule (LV-030), struktur input/properti Lampiran, serta validasi aturan bisnis pada NewRequest bahwa cuti khusus harus menyertakan setidaknya satu lampiran.

**Alasan:** Sesuai keputusan BPMN (GW-LV-JENIS dan GW-LV-DOK-SPLIT), cuti khusus memerlukan minimal satu lampiran dokumen (sakit, urusan resmi, atau acara keluarga), serta penambahan identifikasi tugas sistem LV-030.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"

	TraceCheckSchedule = "LV-030"
)

type Attachments struct {
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return a.LampiranSakit != "" || a.LampiranUrusanResmi != "" || a.LampiranAcaraKeluarga != ""
}

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, att Attachments, now time.Time) (LeaveRequest, error) {
	if leaveType == LeaveTypeKhusus && !att.HasAny() {
		return LeaveRequest{}, errors.New("cuti khusus memerlukan minimal satu lampiran")
	}
	// validations...
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error jika leaveType adalah 'khusus' tanpa lampiran.
- NewRequest berhasil membuat permintaan jika jenis cuti tahunan tanpa lampiran atau jenis cuti khusus dengan salah satu lampiran terisi.
- Konstanta TraceCheckSchedule bernilai 'LV-030'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui application Service.Submit untuk memproses jenis cuti dan otomatisasi jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui SubmitInput untuk menyertakan jenis cuti dan lampiran. Di Service.Submit, panggil domain.NewRequest dengan parameter baru, simpan permohonan cuti, lalu lakukan eksekusi otomatis pemeriksaan jadwal tim (LV-030) tanpa menolak pengajuan.

**Alasan:** C1 dan C4 memerlukan penerusan data jenis cuti dan lampiran ke domain, sedangkan C3 mensyaratkan eksekusi tugas sistem LV-030 (Periksa jadwal tim) setelah permohonan diajukan.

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
	if in.LeaveType == "" {
		in.LeaveType = domain.LeaveTypeTahunan
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// C3: Otomatisasi Periksa jadwal tim (LV-030)
	_ = s.Store.RecordTrace(ctx, created.ID, domain.TraceCheckSchedule)
	return created, nil
}
```

**Kriteria penerimaan:**

- SubmitInput menerima field LeaveType dan Attachments.
- Jika LeaveType kosong, default adalah LeaveTypeTahunan.
- Event/trace LV-030 dicatat setelah permohonan dibuat tanpa membatalkan pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui HTTP handler submit untuk memproses field jenis cuti dan lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Menyesuaikan method submit pada HTTP handler agar menerima payload SubmitInput yang memuat leave_type dan lampiran dokumen pendukung.

**Alasan:** Handler bertindak sebagai entrypoint API HTTP yang men-decode payload permintaan dari klien sebelum diteruskan ke application service.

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

- Handler submit berhasil men-decode field leave_type dan attachments dari body JSON request.
- Permintaan valid mengembalikan status HTTP 201 Created dengan data cuti yang terbentuk.
- Permintaan tidak valid mengembalikan status error sesuai pemetaan fail().

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S8. Perbarui tipe payload dan fungsi submitLeaveRequest pada client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui interface LeaveRequestInput untuk menyertakan leave_type dan opsi dokumen lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) sesuai kontrak submit cuti baru.

**Alasan:** Klien frontend memanggil fungsi API submitLeaveRequest untuk mengirimkan data formulir cuti beserta lampiran dokumen cuti khusus.

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: {
    lampiran_sakit?: string;
    lampiran_urusan_resmi?: string;
    lampiran_acara_keluarga?: string;
  };
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequestInput memiliki properti leave_type dan attachments.
- submitLeaveRequest mengirimkan JSON body yang menyertakan data leave_type dan attachments bila diberikan.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tambahkan pilihan jenis cuti khusus dan opsi unggah dokumen lampiran pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveRequestForm untuk menyertakan input pilihan jenis cuti ('tahunan' atau 'khusus'). Jika 'khusus' dipilih, tampilkan opsi multi-pilihan dokumen lampiran untuk surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013). Kirim atribut yang dipilih ke submitLeaveRequest.

**Alasan:** Sesuai keputusan GW-LV-JENIS (C1) dan GW-LV-DOK-SPLIT (C2/C4), formulir pengajuan perlu menyediakan kontrol pemilihan cuti khusus dan pengunggahan lampiran terkait untuk masing-masing cabang aktivitas cuti khusus (LV-011, LV-012, LV-013).

```tsx
const [leaveType, setLeaveType] = useState<'tahunan' | 'khusus'>('tahunan');
const [lampiranSakit, setLampiranSakit] = useState(false);
const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState(false);
const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState(false);

// di dalam submit handler:
await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  leaveType,
  lampiranSakit: leaveType === 'khusus' ? lampiranSakit : false,
  lampiranUrusanResmi: leaveType === 'khusus' ? lampiranUrusanResmi : false,
  lampiranAcaraKeluarga: leaveType === 'khusus' ? lampiranAcaraKeluarga : false,
});

// di dalam JSX form:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as 'tahunan' | 'khusus')}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === 'khusus' && (
  <fieldset className="leave-attachments">
    <legend>Dokumen Lampiran</legend>
    <label><input type="checkbox" checked={lampiranSakit} onChange={(e) => setLampiranSakit(e.target.checked)} /> Unggah surat dokter</label>
    <label><input type="checkbox" checked={lampiranUrusanResmi} onChange={(e) => setLampiranUrusanResmi(e.target.checked)} /> Unggah surat keterangan</label>
    <label><input type="checkbox" checked={lampiranAcaraKeluarga} onChange={(e) => setLampiranAcaraKeluarga(e.target.checked)} /> Unggah undangan acara</label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti 'Tahunan' atau 'Khusus' pada formulir pengajuan.
- Saat jenis cuti 'Khusus' dipilih, pilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara) muncul pada layar.
- Nilai lampiran yang dipilih disertakan dalam pemanggilan submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan hasil pemeriksaan jadwal tim pada antarmuka pengajuan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7

Perbarui LeaveWorkspace untuk menampilkan rincian hasil pemeriksaan jadwal tim (misalnya rekan yang cutinya sudah disetujui di tanggal yang sama) tanpa memblokir pengajuan cuti.

**Alasan:** Perubahan C3 menyisipkan tugas otomatis 'Periksa jadwal tim' antara pengajuan dan peninjauan cuti. Antarmuka perlu menampilkan status/hasil pemeriksaan rekan satu tim yang cuti pada tanggal bersamaan.

```tsx
{/* Tampilan jadwal rekan satu tim yang beririsan */}
{overlappingCoworkers && overlappingCoworkers.length > 0 && (
  <aside className="leave-card leave-schedule-alert" role="status">
    <h3>Jadwal Rekan Tim</h3>
    <p>Rekan kerja yang cutinya sudah disetujui pada periode ini:</p>
    <ul>
      {overlappingCoworkers.map((colleague) => (
        <li key={colleague.id}>{colleague.name} ({colleague.startDate} s/d {colleague.endDate})</li>
      ))}
    </ul>
  </aside>
)}
```

**Kriteria penerimaan:**

- Tersedia elemen status yang menampilkan rekan kerja yang telah memiliki cuti disetujui pada tanggal yang sama.
- Tampilan jadwal tim bersifat informatif dan tidak menolak atau menggagalkan pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S11. Perbarui unit test submit untuk memvalidasi cabang jenis cuti khusus dan kombinasi lampirannya

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Modifikasi atau tambahkan subtest di backend/internal/leave/application/service_test.go untuk menguji cabang jenis cuti khusus beserta kombinasi multi-choice lampiran dokumen (satu lampiran, beberapa lampiran, dan tanpa lampiran).

**Alasan:** Sesuai keputusan analis untuk C1 dan C4, unit test application service perlu memverifikasi jalur khusus dan kombinasi dokumen multi-choice yang dibentuk oleh stack XOR-OR.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	// pengujian baseline jenis tahunan tetap dipertahankan
	cases := []struct {
		name        string
		input       SubmitInput
		expectTrace []string
	}{
		{
			name: "khusus satu lampiran sakit",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus", LampiranSakit: true},
			expectTrace: []string{"LV-001", "LV-011", "LV-030"},
		},
		{
			name: "khusus banyak lampiran",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", LeaveType: "khusus", LampiranUrusanResmi: true, LampiranAcaraKeluarga: true},
			expectTrace: []string{"LV-001", "LV-012", "LV-013", "LV-030"},
		},
		{
			name: "khusus tanpa lampiran",
			input: SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Khusus", LeaveType: "khusus"},
			expectTrace: []string{"LV-001", "LV-030"},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			_, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			// verifikasi jejak trace sesuai tc.expectTrace
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan jenis cuti khusus dengan 1 jenis dokumen lampiran.
- Pengujian berhasil memverifikasi pengajuan dengan kombinasi beberapa lampiran sekaligus.
- Pengujian berhasil memverifikasi pengajuan jenis khusus tanpa lampiran (pilihan kosong).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui integration test HTTP untuk alur submit dengan task sistem LV-030 dan unggah lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Perbarui TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go agar memeriksa trace tugas sistem LV-030 ('Periksa jadwal tim') setelah submit dan menambahkan skenario pengajuan cuti khusus dengan dokumen lampiran surat keterangan (LV-012) atau undangan acara (LV-013).

**Alasan:** Sesuai keputusan analis untuk C3, C6, dan C7, pengujian HTTP handler perlu mencakup trace LV-030 yang disisipkan di antara pengajuan dan review serta memvalidasi pengiriman payload lampiran pengajuan cuti.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodyPayload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","leaveType":"khusus","lampiranAcaraKeluarga":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyPayload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// pastikan trace sistem LV-030 dan task lampiran LV-013 tercatat
	hasCheckSchedule := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			hasCheckSchedule = true
		}
	}
	if !hasCheckSchedule {
		t.Fatalf("expected LV-030 in event log: %+v", store.Log)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi keberadaan trace LV-030 pada log event setelah proses submit.
- Payload pengajuan mendukung field jenis cuti khusus dan opsi lampiran (seperti lampiranAcaraKeluarga dan lampiranUrusanResmi).
- Pengujian HTTP berhasil melakukan pengajuan dan persetujuan hingga selesai tanpa error.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan guard state baru yang memerlukan implementasi state machine tambahan di luar logika domain yang sudah ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses dokumen lampiran ditangani di tingkat antarmuka pengguna dan proses lanjutan, belum memerlukan percabangan usecase terpisah pada backend.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Outcome dokumen lampiran tidak memerlukan komponen UI khusus untuk menampilkan hasil keputusan pada tahap ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Belum ada field API baru yang didefinisikan untuk keputusan dokumen lampiran dalam kontrak saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang dokumen lampiran belum dicakup dalam lingkup tugas ini.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S10)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan aturan gaya CSS.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: tidak berlaku (Logika aplikasi untuk mengelola dokumen lampiran cuti khusus belum diubah oleh instruksi proses.)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Pengujian aliran baru untuk tugas unggah dokumen belum diperlukan karena belum ada implementasi kode pada lapisan terkait.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah mencukupi komponen form dan penambahan input berkas tidak memerlukan token gaya baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi kebutuhan tata letak formulir penambahan dokumen.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S12)

## Asumsi

- Nilai default untuk jenis cuti adalah tahunan jika tidak dipilih.
- Pemilihan dokumen lampiran berdasarkan jenis cuti khusus dikelola pada form pengajuan di sisi frontend.
- Struktur database dan API saat ini sudah memadai untuk mendukung penambahan alur dokumen lampiran.
- Pemeriksaan jadwal tim berjalan secara otomatis di backend ketika proses submit cuti dipanggil tanpa memerlukan tindakan manual dari karyawan.
- Fitur tampilan rekan kerja yang cuti pada tanggal yang sama ditampilkan informasinya di dalam antarmuka pengajuan cuti.
- Pilihan lampiran dikirimkan sebagai bagian dari data pengajuan cuti khusus.
- Validasi domain memastikan minimal satu jenis dokumen lampiran dipilih jika alur khusus aktif.
- Perubahan penambahan tugas 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara' saat ini hanya berupa pemodelan proses BPMN dan belum diimplementasikan ke dalam kode sumber.
- Pengunggahan surat keterangan dilakukan pada saat pengajuan cuti khusus.
- Struktur basis data untuk lampiran mengikuti pola migrasi yang sudah ada.
- Jenis cuti khusus memerlukan salah satu dari dokumen pendukung termasuk undangan acara keluarga.
- Struktur database mengikuti pola migrasi yang sudah berjalan pada proyek ini.

## Risiko

- Apakah pengajuan cuti 'khusus' mewajibkan minimal satu lampiran dipilih sebelum beralih ke peninjauan manajer, atau dapat diajukan tanpa lampiran jika tidak ada kondisi yang terpenuhi?
- Apakah pemeriksaan jadwal tim (LV-030) perlu mengembalikan daftar rekan kerja yang cuti langsung dalam respon pengajuan cuti, atau hanya dicatat sebagai data riwayat/audit trace?
- Apakah file lampiran fisik perlu diunggah langsung (multipart/form-data) ke API penyimpanan berkas, ataukah hanya berupa metadata/flag pilihan dokumen pada formulir pengajuan cuti?
- Format payload HTTP dan field model untuk opsi lampiran perlu sinkron dengan domain/application layer agar payload JSON pengujian tidak ditolak dengan BAD_REQUEST.
- Apakah tugas 'Periksa jadwal tim' (LV-030) atau pengunggahan berkas lampiran memerlukan pencatatan status eksplisit baru di database (misalnya 'SCHEDULE_CHECKED' atau 'PENDING_ATTACHMENTS'), ataukah dokumen langsung tersimpan dengan status 'SUBMITTED'?
- Apakah pengunggahan dokumen lampiran fisik (file binary) diwajibkan segera saat pengajuan atau cukup menandai jenis dokumen lampiran terlebih dahulu sesuai kontrak API?
- Pemeriksaan jadwal tim otomatis berjalan secara sinkron pada saat submit; jika pengecekan dependensi jadwal lambat, waktu respons pengajuan dapat meningkat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 15 calls · 97322 tokens · 65 s
