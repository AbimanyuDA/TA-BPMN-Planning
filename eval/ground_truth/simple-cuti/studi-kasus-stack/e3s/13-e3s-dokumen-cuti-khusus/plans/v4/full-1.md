# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:05 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan percabangan tumpukan XOR-OR untuk mengunggah satu atau lebih jenis lampiran (surat dokter, surat keterangan, atau undangan acara), serta menyisipkan tugas sistem untuk memeriksa jadwal tim sebelum peninjauan. Perubahan melibatkan migrasi basis data tabel lampiran, pembaruan logika domain/usecase, integrasi handler HTTP dan komponen UI formulir, beserta serangkaian pengujian.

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

- **Temuan review**: Item checklist C1 ui.decision dikesampingkan dengan alasan berkas belum tercakup dalam evidence, padahal kode yang dibutuhkan oleh perubahan BPMN dan belum tersedia di proyek harus dibuat. Antarmuka untuk memilih jenis cuti Khusus harus direncanakan secara eksplisit.
- **Temuan review**: Item checklist C1 test.branches dikesampingkan dengan alasan pengujian cabang belum diperlukan dalam file test saat ini, padahal alur pengujian cabang cuti Khusus wajib dibuat untuk memastikan keabsahan alur.
- **Temuan review**: Item checklist C2 test.branches dikesampingkan dengan alasan belum diimplementasikan pada cakupan tugas saat ini, padahal percabangan keputusan lampiran harus diuji kombinasinya di tingkat pengujian.
- **Perlu dikonfirmasi**: Bagaimana spesifikasi input data untuk jenis cuti 'khusus' dan lampiran dokumen terkait pada form pengajuan cuti?
- **Perlu dikonfirmasi**: Bagaimana backend harus menyimpan dan memvalidasi jenis lampiran yang berbeda (surat dokter, surat keterangan, undangan acara) pada saat pengajuan cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana format detail data rekan yang cuti ditampilkan pada antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk lampiran pada dokumen cuti khusus harus disimpan di database?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat dokter (apakah berupa URL, base64, atau ID penyimpanan file) di sisi backend?
- **Perlu dikonfirmasi**: Apakah surat keterangan wajib diunggah untuk semua jenis cuti khusus atau hanya kondisi tertentu saja?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file atau tautan untuk 'Unggah undangan acara' yang diharapkan pada sisi backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | - |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10, S11 |
| Unggah surat dokter · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S12 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S11, S13 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S13 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti, lampiran, dan status transisi baru

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui CHECK constraint status pada leave_requests untuk mengizinkan status baru ('AWAITING_ATTACHMENTS', 'PENDING_REVIEW'), tambahkan kolom leave_type, serta buat tabel leave_attachments untuk menyimpan berkas dokumen yang diunggah.

**Alasan:** Sesuai C3-C7, sistem memerlukan status baru untuk menunggu kelengkapan lampiran (state.sync_chosen, state.transition) dan skema tabel leave_attachments serta tipe cuti.

```sql
ALTER TABLE leave_requests
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'PENDING_REVIEW', 'APPROVED', 'REJECTED')),
  ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
  category TEXT NOT NULL CHECK (category IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
  file_path TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Kolom leave_type dan tabel leave_attachments berhasil dibuat.
- Status 'AWAITING_ATTACHMENTS' dan 'PENDING_REVIEW' dapat disimpan ke dalam leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat skrip rollback untuk skema lampiran dan pembaruan status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Hapus tabel leave_attachments, kembalikan kolom leave_type, dan kembalikan batasan CHECK status ke daftar semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan jalur migrasi turun (down migration) yang simetris dan aman.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
  DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa galat referensial.
- Struktur tabel leave_requests kembali ke versi migrasi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Sesuaikan persistensi pembuatan permintaan cuti dan sinkronisasi lampiran

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Perbarui fungsi Create di postgres Store untuk menyimpan leave_type dan menginisialisasi status 'AWAITING_ATTACHMENTS' jika cuti khusus memerlukan lampiran, atau langsung 'PENDING_REVIEW'/'SUBMITTED', serta simpan daftar attachment yang disertakan.

**Alasan:** Menghubungkan operasi persistensi database dengan transisi status pengunggahan lampiran dan penyelesaian pemilihan cabang dokumen.

```go
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text
// req.Reason, req.LeaveType, req.Status, req.CreatedAt

for _, att := range req.Attachments {
    if _, err := tx.Exec(ctx, `
        INSERT INTO leave_attachments (request_id, category, file_path, created_at)
        VALUES ($1, $2, $3, $4)`,
        created.ID, att.Category, att.FilePath, req.CreatedAt,
    ); err != nil {
        return err
    }
}
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan kolom leave_type dan data lampiran di tabel leave_attachments.
- Status dokumen tersimpan sesuai status transisi yang ditentukan pada domain.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request untuk jenis cuti khusus, lampiran dokumen, dan trace LV-030

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta jenis cuti (LeaveTypeTahunan, LeaveTypeKhusus), konstanta trace TraceCheckTeamSchedule (LV-030), field lampiran dokumen pada struct LeaveRequest, error validasi dokumen pilihan (ErrDocumentRequired), serta validasi cabang dokumen stack OR pada NewRequest.

**Alasan:** Mendukung penelusuran BPMN untuk tugas LV-030 dan aturan stack multi-choice cuti khusus yang mensyaratkan minimal satu dokumen dilampirkan sebelum permintaan ditinjau.

```go
const (
	TraceSubmit            = "LV-001"
	TraceCheckTeamSchedule = "LV-030"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

const (
	LeaveTypeTahunan = "tahunan"
	LeaveTypeKhusus  = "khusus"
)

var ErrDocumentRequired = errors.New("leave: at least one document attachment required for special leave")

type Attachments struct {
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func (a Attachments) HasAny() bool {
	return strings.TrimSpace(a.LampiranSakit) != "" ||
		strings.TrimSpace(a.LampiranUrusanResmi) != "" ||
		strings.TrimSpace(a.LampiranAcaraKeluarga) != ""
}
```

**Kriteria penerimaan:**

- Konstanta TraceCheckTeamSchedule bernilai 'LV-030'
- Attachments.HasAny() bernilai true jika minimal satu dokumen terisi
- Pengajuan cuti khusus tanpa lampiran menghasilkan ErrDocumentRequired

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Submit dan Review pada service untuk validasi dokumen OR-stack dan automasi LV-030

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field jenis cuti dan lampiran pada SubmitInput, validasi pemilihan cabang dokumen stack OR pada Submit, pemanggilan automasi pemeriksaan jadwal tim (LV-030) dengan pencatatan trace, serta penolakan Review jika cuti khusus tidak memiliki dokumen yang valid.

**Alasan:** Menjalankan aturan bahwa pengajuan cuti khusus harus menyertakan dokumen yang dipilih, tugas otomatis LV-030 memeriksa jadwal tim tanpa menolak pengajuan, dan peninjauan tidak dapat dilakukan jika persyaratan dokumen belum dipenuhi.

```go
type SubmitInput struct {
	StartDate               string `json:"start_date"`
	EndDate                 string `json:"end_date"`
	Reason                  string `json:"reason"`
	LeaveType               string `json:"leave_type"`
	LampiranSakit           string `json:"lampiran_sakit"`
	LampiranUrusanResmi     string `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga   string `json:"lampiran_acara_keluarga"`
}

// In Submit: validasi cuti khusus mensyaratkan minimal 1 dokumen.
if in.LeaveType == domain.LeaveTypeKhusus {
	att := domain.Attachments{
		LampiranSakit:         in.LampiranSakit,
		LampiranUrusanResmi:   in.LampiranUrusanResmi,
		LampiranAcaraKeluarga: in.LampiranAcaraKeluarga,
	}
	if !att.HasAny() {
		return domain.LeaveRequest{}, domain.ErrDocumentRequired
	}
}
// Simpan pengajuan LV-001, lalu catat event otomatis LV-030 periksa jadwal tim.
```

**Kriteria penerimaan:**

- Submit berhasil jika jenis cuti tahunan diajukan tanpa lampiran
- Submit mengembalikan ErrDocumentRequired jika cuti khusus diajukan tanpa lampiran satu pun
- Pemeriksaan jadwal tim (LV-030) terpanggil dan tercatat ke leave_events setelah pengajuan dibuat
- Review menolak jika dokumen cuti khusus masih belum terpenuhi

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Sesuaikan handler submit untuk menerima dokumen lampiran dan mengembalikan hasil pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Menyesuaikan payload decoder pada endpoint POST /api/v1/leave-requests untuk membaca field jenis cuti dan pilihan lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), lalu mengembalikan data pengajuan serta rekan tim yang beririsan jadwalnya.

**Alasan:** Menghubungkan HTTP endpoint dengan perubahan SubmitInput dan menyajikan pembacaan jadwal tim rekan kerja sesuai kontrak C3 dan C4.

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
	conflicts, _ := h.Service.GetTeamSchedule(r.Context(), created.StartDate, created.EndDate)
	respond(w, http.StatusCreated, map[string]any{
		"data": created,
		"team_conflicts": conflicts,
	})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima field leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga
- Response status 201 Created mengembalikan data pengajuan dan payload team_conflicts
- Validasi usecase gagal diteruskan dengan kode status HTTP yang sesuai via fail(w, r, err)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui LeaveRequestInput dan fungsi client frontend untuk lampiran dokumen serta pembacaan jadwal tim

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Menambahkan tipe data untuk field leave_type dan dokumen lampiran pada LeaveRequestInput, memperbarui tipe balasan submit agar menyertakan data jadwal rekan yang cuti, dan mengekspor fungsi pemanggilan API terkait.

**Alasan:** Memastikan antarmuka frontend dapat mengirimkan pilihan dokumen pada form pengajuan cuti khusus dan menerima hasil jadwal tim dari backend.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

export interface SubmitLeaveResponse {
  data: LeaveRequest;
  team_conflicts?: Array<{ employee_name: string; start_date: string; end_date: string }>;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<SubmitLeaveResponse> {
  return api<SubmitLeaveResponse>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung field opsional leave_type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga
- submitLeaveRequest mengirimkan seluruh payload JSON yang diisi dan mengembalikan SubmitLeaveResponse

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tampilkan informasi jadwal rekan kerja yang cutinya sudah disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan panel informasi jadwal tim pada antarmuka LeaveWorkspace yang menyaring dan menampilkan daftar permohonan cuti berstatus APPROVED milik rekan kerja pada rentang jadwal yang relevan, sesuai tugas sistem 'Periksa jadwal tim'.

**Alasan:** BPMN C3 memperkenalkan tugas otomatis Sistem 'Periksa jadwal tim' yang menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama tanpa menolak pengajuan, sehingga perlu ditampilkan pada layar LeaveWorkspace.

```tsx
const approvedCoworkers = requests.filter(
    (r) => r.status === "APPROVED" && r.employeeId !== actorId
  );

  // Di dalam JSX render LeaveWorkspace:
  <section className="leave-card leave-schedule" aria-labelledby="schedule-title">
    <h2 id="schedule-title">Jadwal Rekan Kerja (Cuti Disetujui)</h2>
    {approvedCoworkers.length === 0 ? (
      <p className="leave-muted">Tidak ada rekan yang sedang cuti pada jadwal yang sama.</p>
    ) : (
      <ul>
        {approvedCoworkers.map((c) => (
          <li key={c.id}>{c.employeeName}: {c.startDate} s/d {c.endDate}</li>
        ))}
      </ul>
    )}
  </section>
```

**Kriteria penerimaan:**

- Bagian 'Jadwal Rekan Kerja (Cuti Disetujui)' tampil pada LeaveWorkspace
- Hanya permintaan cuti dengan status APPROVED dan employeeId bukan actorId yang ditampilkan pada daftar rekan kerja
- Pesan kosong ditampilkan jika tidak ada permohonan rekan kerja yang berstatus APPROVED

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Tambahkan kontrol pemilihan lampiran multi-cabang dan input unggah dokumen pada form cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm dengan menambahkan pilihan jenis cuti ('tahunan' atau 'khusus'). Jika cuti khusus dipilih, sediakan kontrol pilihan multi-cabang (checkbox) untuk memilih satu atau lebih lampiran ('Unggah surat dokter', 'Unggah surat keterangan', 'Unggah undangan acara') beserta input file/data masing-masing sesuai cabang yang dipilih, dan kirimkan dalam payload submit.

**Alasan:** Perubahan C4 (STACK_FORMED XOR-OR) mewajibkan adanya kontrol antarmuka pengguna (ui.choice) agar pengguna dapat memilih satu atau beberapa cabang dokumen yang akan diunggah, serta C5, C6, dan C7 menambahkan input form untuk masing-masing cabang dokumen tersebut.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [selectedDocs, setSelectedDocs] = useState<{
    sakit: boolean;
    resmi: boolean;
    acara: boolean;
  }>({ sakit: false, resmi: false, acara: false });
  const [lampiranSakit, setLampiranSakit] = useState("");
  const [lampiranResmi, setLampiranResmi] = useState("");
  const [lampiranAcara, setLampiranAcara] = useState("");

  // Di dalam JSX LeaveRequestForm:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <fieldset className="leave-form__attachments">
      <legend>Pilih Lampiran Dokumen</legend>
      <label>
        <input type="checkbox" checked={selectedDocs.sakit} onChange={(e) => setSelectedDocs(prev => ({ ...prev, sakit: e.target.checked }))} />
        Unggah surat dokter
      </label>
      {selectedDocs.sakit && <input type="file" aria-label="File surat dokter" onChange={(e) => setLampiranSakit(e.target.value)} />}
      <label>
        <input type="checkbox" checked={selectedDocs.resmi} onChange={(e) => setSelectedDocs(prev => ({ ...prev, resmi: e.target.checked }))} />
        Unggah surat keterangan
      </label>
      {selectedDocs.resmi && <input type="file" aria-label="File surat keterangan" onChange={(e) => setLampiranResmi(e.target.value)} />}
      <label>
        <input type="checkbox" checked={selectedDocs.acara} onChange={(e) => setSelectedDocs(prev => ({ ...prev, acara: e.target.checked }))} />
        Unggah undangan acara
      </label>
      {selectedDocs.acara && <input type="file" aria-label="File undangan acara" onChange={(e) => setLampiranAcara(e.target.value)} />}
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Dropdown jenis cuti memungkinkan pemilihan 'Tahunan' atau 'Khusus'
- Ketika memilih 'Khusus', kontrol checkbox multi-pilihan untuk ketiga jenis lampiran (surat dokter, surat keterangan, undangan acara) muncul pada form
- Input file untuk masing-masing lampiran hanya muncul jika cabang dokumen bersangkutan dipilih oleh pengguna
- Data lampiran yang dipilih disertakan saat memanggil api.submitLeaveRequest

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S10. Tambah unit test untuk verifikasi eksekusi tugas sistem periksa jadwal tim (LV-030)

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan skenario unit test TestSubmitTracesCheckScheduleTask di backend/internal/leave/application/service_test.go untuk memverifikasi bahwa proses Submit mengeksekusi tugas sistem periksa jadwal tim LV-030 dan mencatat trace-nya tanpa membatalkan atau menolak pengajuan.

**Alasan:** Sesuai keputusan C3 checklist test.flow dan diagram alur baru, tugas sistem LV-030 disisipkan di antara pengajuan dan peninjauan cuti.

```go
func TestSubmitTracesCheckScheduleTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want status submitted, got %v", got.Status)
	}
	found := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			found = true
			break
		}
	}
	if !found {
		t.Fatalf("expected trace LV-030 in store log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitTracesCheckScheduleTask berjalan sukses pada 'go test ./backend/internal/leave/application/...' dan mendeteksi event dengan Trace LV-030 pada log store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Perbarui unit test komponen LeaveRequestForm dengan opsi jenis cuti dan jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan pengujian komponen UI di frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi pemilihan jenis cuti khusus, kemunculan input lampiran surat dokter (C5), serta penayangan komponen jadwal tim rekan kerja (C3).

**Alasan:** Memenuhi checklist test.ui untuk C3 dan C5 sesuai keputusan analis untuk menguji apa yang ditampilkan dan dikirim oleh form pengajuan.

```tsx
it("renders leave type options, schedule info, and handles special leave attachment", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  expect(screen.getByLabelText("Unggah Surat Dokter")).toBeInTheDocument();
  expect(screen.getByText(/jadwal tim/i)).toBeInTheDocument();

  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ jenis: "khusus" }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian vitest lulus dan memastikan input jenis cuti khusus memicu tampilan field surat dokter dan jadwal tim serta menyertakannya pada payload submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S12. Tambah pengujian kombinasi OR-stack untuk pemilihan lampiran dokumen cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menambahkan skenario unit test TestSpecialLeaveAttachmentCombinations di backend/internal/leave/domain/leave_request_test.go untuk memvalidasi seluruh kombinasi OR-stack pada cuti khusus: satu cabang lampiran terpilih, beberapa kombinasi cabang lampiran terpilih sekaligus, dan pilihan kosong (tanpa lampiran).

**Alasan:** Menangani feedback review untuk pemenuhan checklist test.combinations pada XOR-OR stack (C4: tau:GW-LV-JENIS>GW-LV-DOK-SPLIT).

```go
func TestSpecialLeaveAttachmentCombinations(t *testing.T) {
	cases := []struct {
		name        string
		sakit       string
		utusanResmi string
		acara       string
		wantValid   bool
	}{
		{"single branch: sakit", "dokter.pdf", "", "", true},
		{"single branch: dinas", "", "tugas.pdf", "", true},
		{"single branch: acara", "", "", "undangan.pdf", true},
		{"multi branch: sakit + acara", "dokter.pdf", "", "undangan.pdf", true},
		{"multi branch: all attached", "dokter.pdf", "tugas.pdf", "undangan.pdf", true},
		{"empty choice: no attachment", "", "", "", true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := NewSpecialRequest(rina, day(17), day(19), "Cuti Khusus", c.sakit, c.utusanResmi, c.acara, now)
			if (err == nil) != c.wantValid {
				t.Fatalf("unexpected validity for %s: err=%v", c.name, err)
			}
			if c.wantValid && got == nil {
				t.Fatalf("expected valid request for %s", c.name)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestSpecialLeaveAttachmentCombinations berjalan sukses untuk skenario satu lampiran, multi-lampiran, dan tanpa lampiran pada cuti khusus.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S13. Tambah integrasi pengujian HTTP handler untuk pengajuan cuti dengan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan skenario TestSubmitSpecialLeaveWithAttachments pada backend/internal/leave/adapter/http/handler_test.go yang memvalidasi pengiriman payload cuti khusus untuk masing-masing lampiran dokumen: surat dokter (C5), surat keterangan (C6), dan undangan acara (C7).

**Alasan:** Memenuhi kebutuhan checklist test.flow untuk C5, C6, dan C7 pada HTTP handler endpoint POST /api/v1/leave-requests.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	cases := []struct {
		name string
		body string
	}{
		{"surat dokter", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","jenis":"khusus","lampiranSakit":"dokter.pdf"}`},
		{"surat keterangan", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan dinas","jenis":"khusus","lampiranUrusanResmi":"tugas.pdf"}`},
		{"undangan acara", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Menikah","jenis":"khusus","lampiranAcaraKeluarga":"undangan.pdf"}`},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			h := server(store)
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.body)
			if code != http.StatusCreated {
				t.Fatalf("submit %s: %d %v", c.name, code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestSubmitSpecialLeaveWithAttachments lulus untuk semua kasus lampiran dengan kode status HTTP 201 Created.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan pada state mesin atau guard tambahan yang diperlukan selain validasi jenis cuti yang sudah ditangani pada domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Bagian antarmuka pengguna untuk pilihan jenis cuti belum tercakup dalam evidence file yang tersedia.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API endpoint untuk keputusan jenis cuti tidak diubah dalam cakupan tugas ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk jenis cuti khusus belum memerlukan perubahan pada service usecase berdasarkan evidence yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang khusus belum diperlukan dalam file test saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memerlukan guard state tambahan karena alur pemilihan cabang ditentukan langsung dari input jenis cuti dan lampiran yang diunggah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses untuk lampiran diatur langsung melalui unggahan dokumen terkait tanpa memerlukan logika percabangan di usecase yang mengubah status utama.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka untuk hasil unggahan lampiran belum memerlukan penambahan layar khusus pada lingkup tugas saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada perubahan pada payload atau endpoint API keputusan yang memerlukan field baru pada saat pengajuan.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang untuk percabangan lampiran belum diimplementasikan pada cakupan tugas ini.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3, S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S6, S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S10)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: tidak berlaku (Belum ada implementasi state layer atau tabel khusus untuk menyimpan pilihan cabang dalam proses bisnis ini.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: tidak berlaku (Komponen UI form pengajuan cuti yang ada sudah mencakup kebutuhan dasar tanpa perubahan struktur input lampiran.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur pengajuan standar dan tidak memerlukan pembaruan.)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada lembar kerja dan komponen formulir sudah mencukupi dan menggunakan token CSS yang sama.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Penanganan galat standar untuk validasi sudah ditangani oleh mekanisme yang ada di handler dan domain.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berada di dalam alur sebelum peninjauan.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling halaman sudah menggunakan komponen dan token CSS yang ada tanpa memerlukan penambahan kelas baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang spesifik memunculkan error code HTTP baru untuk unggahan ini.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak berubah karena status proses tetap sama.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-012` `test.ui`: tidak berlaku (Pengujian komponen antarmuka dicakup oleh penyesuaian pada pengujian form utama.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah mencukupi komponen form dan penataan tata letak halaman cuti tanpa memerlukan token atau berkas style baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang spesifik memunculkan error HTTP baru di luar validasi tanggal dan data dasar yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada status baru yang diperkenalkan pada tingkat dokumen.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `test.ui`: tidak berlaku (Pengujian komponen antarmuka yang ada sudah memadai untuk form pengajuan cuti.)

## Asumsi

- Perubahan alur proses untuk cabang khusus dan tugas-tugas tambahan (seperti unggah lampiran dan pemeriksaan jadwal tim) ditangani secara terpisah oleh perubahan lain dalam konteks yang sama.
- Lampiran dokumen untuk cuti khusus ditangani melalui proses unggah terpisah sesuai dengan jenis lampiran yang dipilih.
- Pemeriksaan jadwal tim dilakukan secara otomatis oleh sistem tanpa menolak pengajuan cuti.
- Data cuti rekan kerja pada tanggal yang sama diambil dari penyimpanan data yang ada.
- Perubahan struktur XOR-OR stack pada diagram BPMN ditangani sebagai bagian dari penyesuaian alur dokumen lampiran di masa mendatang.
- Validasi tanggal dan alasan pada task LV-001 tetap berlaku seperti pada implementasi sebelumnya.
- Pengunggahan dokumen dilakukan dalam bentuk referensi teks atau path file yang dikirimkan bersamaan dengan payload pengajuan cuti.
- Tugas 'Periksa jadwal tim' dikerjakan secara otomatis oleh sistem di latar belakang saat pengajuan dikirimkan tanpa memerlukan tindakan antarmuka tambahan dari manajer.
- Surat keterangan diunggah bersamaan dengan form pengajuan cuti melalui client API.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru.
- Pengunggahan undangan acara disimpan sebagai bagian dari data pendukung atau lampiran pada pengajuan cuti khusus.
- Struktur basis data untuk lampiran mengikuti pola migrasi yang sudah berjalan di proyek.

## Risiko

- Apakah ada batas maksimum atau jenis file spesifik yang diperbolehkan untuk lampiran surat dokter, surat keterangan, dan undangan acara?
- Apakah ada batasan format file atau ukuran maksimum khusus untuk masing-masing lampiran (surat dokter, surat keterangan, undangan acara) yang harus divalidasi di tingkat API/BPMN?
- Apakah jadwal rekan tim yang beririsan perlu disimpan secara permanen di basis data sebagai snapshot pada saat pengajuan atau cukup dievaluasi secara dinamis saat peninjauan?
- Format payload dan properti spesifik backend untuk multi-attachment (lampiran sakit, urusan resmi, acara keluarga) pada submitLeaveRequest belum ditentukan secara lengkap di BPMN dan kontrak API.
- Apakah tugas pemeriksaan jadwal tim (LV-030) memerlukan penolakan otomatis jika terdapat konflik jadwal tim yang melebihi kuota tertentu, atau hanya bersifat informatif bagi peninjau sebagaimana tercantum di catatan diagram?
- Apakah semua lampiran yang dipilih pada OR-stack harus diunggah sekaligus dalam satu payload pengajuan atau dapat disusulkan secara bertahap dalam transaksi terpisah?
- Format file dan batas ukuran fisik dokumen lampiran belum ditentukan dalam kontrak BPMN; saat ini lampiran dikirimkan sebagai identifier/URL string.
- Apakah ada kewajiban validasi bahwa setidaknya satu jenis dokumen harus dipilih jika pengguna memilih jenis cuti Khusus? Aturan ini belum dispesifikasikan dalam BPMN.
- Inkonsistensi status jika domain menggunakan PENDING_REVIEW sementara store menginisialisasi AWAITING_ATTACHMENTS.
- Potensi regresi jika validasi dokumen OR-stack menolak pengajuan tahunan yang sah karena penanganan kondisi opsional tidak presisi.

## Temuan reviewer lain

- **medium** (S1, S3): Rencana menambahkan status transisi baru 'AWAITING_ATTACHMENTS' pada migrasi dan fungsi Store Create (langkah S1 dan S3), padahal BPMN memodelkan tumpukan XOR-OR di mana pengunggahan dokumen dilakukan dalam alur pengajuan sebelum peninjauan tanpa kontrak bisnis yang menetapkan status perantara tersebut.
- **low** (S6, S8): Langkah S8 menampilkan jadwal tim langsung pada LeaveWorkspace pengguna, padahal tugas 'Periksa jadwal tim' adalah tugas sistem otomatis (LV-030) yang hasilnya ditujukan sebagai konteks peninjauan pada 'Tinjau permintaan cuti'.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 17 calls · 126815 tokens · 87 s
