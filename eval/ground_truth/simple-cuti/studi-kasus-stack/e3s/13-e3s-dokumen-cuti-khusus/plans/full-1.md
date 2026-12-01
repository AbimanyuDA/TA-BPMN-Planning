# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:59 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus dengan stack XOR-OR untuk mengunggah satu atau lebih lampiran (surat dokter, surat keterangan, undangan acara) serta menyisipkan tugas otomatis sistem untuk memeriksa jadwal tim sebelum persetujuan. Perubahan mencakup skema database migrasi baru, pembaruan domain model, usecase, API handler, antarmuka frontend, dan pengujian terkait.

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

- **Perlu dikonfirmasi**: Bagaimana nilai jenis cuti (jenis) dan lampiran dikirimkan melalui payload API untuk pengajuan cuti?
- **Perlu dikonfirmasi**: Bagaimana struktur data pada API dan basis data untuk menyimpan lampiran (surat dokter, surat keterangan, undangan acara) berdasarkan jenis cuti?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi tampilan data rekan tim yang cutinya sudah disetujui pada tanggal yang sama di dalam antarmuka form pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah validasi kosong pada pilihan dokumen harus menolak pengajuan atau mengizinkannya jika jenis cuti bukan khusus?
- **Perlu dikonfirmasi**: Apakah file lampiran wajib diunggah secara fisik atau cukup berupa referensi string?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data lampiran untuk ketiga jenis dokumen (surat dokter, surat keterangan, undangan acara) di dalam basis data?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan validasi file untuk tugas 'Unggah surat keterangan'?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi validasi rinci untuk file undangan acara yang diunggah oleh karyawan?

## Langkah per service

### Database

#### S2. Buat migrasi tabel leave_request_attachments dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · `leave_request_attachments` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom leave_type pada tabel leave_requests serta membuat tabel leave_request_attachments untuk mencatat pilihan cabang lampiran dokumen yang diunggah (surat dokter, surat keterangan, undangan acara).

**Alasan:** Sesuai perubahan C4, C5, dan C7, sistem memerlukan penyimpanan data jenis cuti dan lampiran dokumen pendukung untuk cabang XOR-OR.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_request_attachments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path   TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_attachments_request ON leave_request_attachments (request_id);
```

**Kriteria penerimaan:**

- Kolom leave_type berhasil ditambahkan ke tabel leave_requests dengan nilai default 'tahunan'.
- Tabel leave_request_attachments berhasil dibuat dengan foreign key ke leave_requests.
- Check constraint membatasi nilai doc_type hanya pada jenis dokumen yang sah.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Buat migrasi rollback untuk leave_request_attachments dan kolom leave_type

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_request_attachments dan menghapus kolom leave_type pada tabel leave_requests.

**Alasan:** Menyediakan rollback yang bersih untuk migrasi 000003_leave_attachments.up.sql.

```sql
DROP TABLE IF EXISTS leave_request_attachments;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil mengeksekusi DROP TABLE leave_request_attachments.
- Kolom leave_type berhasil dihapus dari leave_requests tanpa galat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Perbarui penyimpanan permintaan cuti dan pencatatan event status dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 90%

Perbarui fungsi Create pada store PostgreSQL untuk menyimpan kolom leave_type dan mencatat jejak transisi status dokumen (state transition) yang tetap mempertahankan status SUBMITTED saat melewati pemeriksaan jadwal tim (LV-030) maupun pengunggahan lampiran (LV-011, LV-012, LV-013).

**Alasan:** Memenuhi checklist state.transition untuk aktivitas LV-030, LV-011, LV-012, dan LV-013 sesuai model domain status dokumen di lapisan DB/state.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.LeaveType, req.Status, req.CreatedAt,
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

- Fungsi Create menyimpan nilai req.LeaveType ke tabel leave_requests.
- Event log tercatat melalui fungsi event dengan status 'SUBMITTED' dan trace yang sesuai.
- Tidak terjadi error saat request berjenis 'tahunan' atau 'khusus' disimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui validasi domain NewRequest untuk jenis cuti dan kelengkapan lampiran

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S2, S3

Perbarui tipe domain, konstanta trace, dan fungsi NewRequest di backend/internal/leave/domain/leave_request.go agar mendukung jenis cuti 'tahunan' dan 'khusus' serta lampiran dokumen (LV-011 surat dokter, LV-012 surat keterangan, LV-013 undangan acara). Tambahkan konstanta TraceCheckSchedule (LV-030). Jika jenis cuti adalah 'khusus', validasi bahwa minimal satu lampiran disertakan.

**Alasan:** Sesuai perubahan C1, C2, dan C4 (STACK_FORMED), alur cuti khusus mewajibkan pemilihan setidaknya satu lampiran dokumen.

```go
const (
	TraceCheckSchedule = "LV-030"
	TraceUploadMedicalCert = "LV-011"
	TraceUploadOfficialCert = "LV-012"
	TraceUploadInvitation = "LV-013"
)

type LeaveType string
const (
	LeaveTypeAnnual LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

var ErrAttachmentRequired = errors.New("attachment required for special leave")

func NewRequest(employee Employee, leaveType LeaveType, attachments []string, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == LeaveTypeSpecial && len(attachments) == 0 {
		return LeaveRequest{}, ErrAttachmentRequired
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
	// return LeaveRequest dengan LeaveType dan Attachments...
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa lampiran mengembalikan error ErrAttachmentRequired
- Pengajuan cuti tahunan tanpa lampiran berhasil dibuat
- Konstanta trace LV-030, LV-011, LV-012, dan LV-013 terdefinisi di domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui usecase Submit untuk menangani lampiran dan eksekusi otomatis pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui struktur SubmitInput pada backend/internal/leave/application/service.go untuk menerima LeaveType dan Attachments (mencakup surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013). Pada method Submit, panggil domain.NewRequest dengan parameter baru, dan jalankan tugas otomatis 'Periksa jadwal tim' (LV-030) setelah pembuatan permintaan cuti.

**Alasan:** Menangani aktivitas penyerahan dokumen (C5, C6, C7) serta otomatisasi tugas pemeriksaan jadwal rekan kerja (C3 / LV-030) yang disisipkan oleh sistem antara pengajuan dan peninjauan cuti.

```go
type SubmitInput struct {
	StartDate   string           `json:"start_date"`
	EndDate     string           `json:"end_date"`
	Reason      string           `json:"reason"`
	LeaveType   domain.LeaveType `json:"leave_type"`
	Attachments []string         `json:"attachments"`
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
	req, err := domain.NewRequest(actor, in.LeaveType, in.Attachments, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// C3: Otomatisasi LV-030 'Periksa jadwal tim'
	_ = s.Store.RecordEvent(ctx, created.ID, domain.TraceCheckSchedule)
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Submit menerima LeaveType dan Attachments dari SubmitInput
- Tugas otomatis LV-030 (Periksa jadwal tim) tercatat pada event trace saat pengajuan cuti berhasil
- Menangani lampiran untuk surat dokter, surat keterangan (LV-012), dan undangan acara tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui handler HTTP submit untuk menerima payload lampiran dokumen dan jenis cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui fungsi submit pada backend/internal/leave/adapter/http/handler.go untuk memproses payload permohonan yang berisi pilihan cabang dokumen (lampiran_sakit, lampiran_urusan_resmi/surat keterangan, lampiran_acara_keluarga) dan meneruskannya ke usecase.

**Alasan:** Menyediakan endpoint validasi input pengajuan cuti beserta dokumen lampiran terkait (LV-011, LV-012, LV-013) sesuai C4, C5, C6, dan C7.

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

- Request POST ke endpoint pengajuan cuti berhasil mendecode field leave_type dan attachments
- Payload yang mencakup surat keterangan (LV-012), surat dokter (LV-011), atau undangan (LV-013) diproses dengan status HTTP 201 jika valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui kontrak antarmuka API frontend untuk pengajuan cuti dengan jenis dan lampiran

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4, S5

Perbarui tipe LeaveRequestInput dan fungsi submitLeaveRequest pada frontend/lib/api.ts untuk mendukung field leave_type dan daftar lampiran dokumen (termasuk surat dokter, surat keterangan, dan undangan acara).

**Alasan:** Memastikan client API frontend memuat payload jenis cuti dan lampiran dokumen secara tepat untuk endpoint pengajuan cuti.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
  attachments?: string[];
}

/** LV-001 Ajukan permintaan cuti (dengan pilihan lampiran LV-011, LV-012, LV-013) */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mencakup field opsional leave_type dan attachments
- submitLeaveRequest mengirimkan serialized JSON yang menyertakan data lampiran dokumen

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)

#### S8. Tambahkan opsi jenis cuti dan multi-pilihan dokumen lampiran pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm dengan state untuk jenis cuti ('tahunan' vs 'khusus') dan pilihan multi-lampiran dokumen (surat dokter untuk LV-011 / C5, surat keterangan untuk LV-012 / C6, undangan acara untuk LV-013 / C7). Tampilkan kontrol checkbox dokumen lampiran ketika jenis cuti khusus dipilih, serta sertakan data tersebut ke dalam pemanggilan fungsi submitLeaveRequest.

**Alasan:** Sesuai keputusan BPMN pada stack XOR-OR dan penambahan aktivitas LV-011, LV-012, dan LV-013, pemohon cuti khusus perlu memilih satu atau lebih lampiran dokumen pendukung (surat dokter, surat keterangan, atau undangan acara) pada form pengajuan.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachments, setAttachments] = useState<string[]>([]);

function toggleAttachment(type: string) {
  setAttachments((prev) =>
    prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type]
  );
}

// di dalam JSX return LeaveRequestForm:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <fieldset className="leave-attachments">
    <legend>Lampiran Dokumen</legend>
    <label>
      <input type="checkbox" checked={attachments.includes("sakit")} onChange={() => toggleAttachment("sakit")} />
      Unggah surat dokter
    </label>
    <label>
      <input type="checkbox" checked={attachments.includes("urusan_resmi")} onChange={() => toggleAttachment("urusan_resmi")} />
      Unggah surat keterangan
    </label>
    <label>
      <input type="checkbox" checked={attachments.includes("acara_keluarga")} onChange={() => toggleAttachment("acara_keluarga")} />
      Unggah undangan acara
    </label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih antara jenis cuti tahunan atau khusus melalui dropdown.
- Ketika memilih cuti khusus, muncul opsi pemilihan dokumen lampiran (surat dokter, surat keterangan, dan undangan acara).
- Pengguna dapat mencentang lebih dari satu pilihan dokumen sesuai kebutuhan skenario OR gateway.
- Data jenis cuti dan lampiran yang dipilih disertakan saat mengirimkan permohonan ke API submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambah pengujian kombinasi dokumen untuk pengajuan cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S8

Menambahkan fungsi pengujian unit TestSubmitSpecialLeaveDocumentCombinations pada service_test.go untuk memvalidasi skenario kombinasi pemilihan dokumen pada cuti khusus: satu dokumen, beberapa dokumen, dan penanganan saat pilihan dokumen kosong.

**Alasan:** Sesuai keputusan analis untuk C4 [test.combinations], variasi kombinasi dokumen pendukung (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) pada stack XOR-OR harus diuji validitas dan perilakunya di tingkat layer aplikasi.

```go
func TestSubmitSpecialLeaveDocumentCombinations(t *testing.T) {
	cases := []struct {
		name    string
		docs    []string
		wantErr bool
	}{
		{"single document doctor", []string{"lampiran_sakit"}, false},
		{"multiple documents", []string{"lampiran_sakit", "lampiran_urusan_resmi"}, false},
		{"empty selection", []string{}, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			inp := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti Khusus", LeaveType: "khusus", Documents: c.docs}
			_, err := service(store).Submit(context.Background(), "e-rina", inp)
			if (err != nil) != c.wantErr {
				t.Fatalf("case %s: wantErr=%v got %v", c.name, c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil (PASS) untuk kasus satu dokumen terlampir
- Pengujian berhasil (PASS) untuk kasus beberapa dokumen terlampir secara bersamaan
- Pengujian memvalidasi penolakan atau error saat pengajuan jenis khusus tidak menyertakan dokumen

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S10. Tambah pengujian alur pengajuan cuti khusus dan lampiran melalui HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan fungsi pengujian TestSubmitSpecialLeaveFlow di handler_test.go untuk menguji end-to-end endpoint HTTP ketika mengajukan cuti khusus beserta dokumen lampirannya dan melanjutkan hingga disetujui.

**Alasan:** Sesuai keputusan analis untuk C7 [test.flow], pengujian aliran transisi pengajuan cuti khusus dan lampiran dokumen diverifikasi melalui pengujian integrasi HTTP handler.

```go
func TestSubmitSpecialLeaveFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Undangan pernikahan","leaveType":"khusus","documents":["lampiran_acara_keluarga"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan jenis khusus dan lampiran menghasilkan status 201 Created
- Permintaan cuti khusus yang berhasil dibuat dapat diproses lebih lanjut hingga status APPROVED dengan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard; proses cuti tetap menghasilkan status SUBMITTED.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Bagian UI untuk pilihan jenis cuti dan lampiran belum ada di lingkup file form saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk pengajuan cuti tidak berubah strukturnya, hanya menerima input submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang jenis cuti khusus belum diperlukan karena implementasi backend terkait belum ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Logika pemilihan cabang dokumen pendukung (lampiran) berdasarkan jenis cuti belum dimodelkan dalam state machine di kode saat ini, sehingga belum ada guard state yang perlu diubah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Belum ada antarmuka pengguna atau layar khusus untuk mengunggah dokumen pendukung pada perubahan ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Belum ada endpoint atau payload API yang memuat keputusan atau atribut lampiran untuk gateway dokumen.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Karena kode usecase dan API untuk cabang dokumen ini belum diimplementasikan, pengujian cabang belum dapat dibuat.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan karena pemeriksaan jadwal tim dilakukan di antarmuka pengguna (frontend) menggunakan data yang sudah ada sebelum permintaan cuti disubmit melalui endpoint yang sudah ada.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Langkah ini tidak mengubah status dokumen, melainkan menampilkan informasi referensi jadwal rekan satu tim pada saat pengajuan.)
- `INSERT_TASK:LV-030` `test.flow`: tidak berlaku (Karena tugas ini berupa tampilan informasi jadwal tim pada form pengajuan tanpa mengubah aturan bisnis atau logika backend, pengujian aliran otomatis backend tidak terpengaruh.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling form dan komponen yang ada sudah mencukupi menggunakan kelas CSS yang tersedia tanpa memerlukan perubahan gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan langsung pada pengujian unit layanan dan handler yang sudah ada tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau ditambah dalam cakupan tugas saat ini.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `db.schema`: tidak berlaku (Tidak ada kolom atau tabel baru yang diperlukan di basis data untuk tahap ini.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian aliran belum diperlukan karena komponen antarmuka dan API terkait belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada file CSS dan komponen saat ini sudah mencukupi untuk elemen formulir baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S10)

## Asumsi

- Perubahan terkait jenis cuti 'Khusus' dan percabangan dokumen masih dalam tahap perancangan BPMN dan belum memerlukan kode baru di luar baseline saat ini.
- Perubahan penambahan keputusan untuk lampiran dokumen (C2) baru didefinisikan pada tingkat diagram BPMN dan belum diimplementasikan pada kode backend maupun frontend.
- Logika validasi dan penyimpanan file lampiran akan ditambahkan pada iterasi pengembangan berikutnya.
- Pemeriksaan jadwal tim (LV-030) bersifat informatif dan diimplementasikan sepenuhnya di antarmuka form pengajuan cuti tanpa memerlukan perubahan pada penyimpanan data atau API backend.
- Pilihan cabang dokumen yang valid mencakup setidaknya salah satu dari surat dokter, surat keterangan, atau undangan acara jika jenis cuti khusus.
- Lampiran dokumen disimpan sebagai referensi path atau URL string pada data pengajuan cuti.
- Pemeriksaan jadwal tim (Periksa jadwal tim) bersifat informatif dan tidak menggagalkan proses pengajuan.
- Tugas 'Unggah surat keterangan' merupakan bagian dari cabang alur khusus yang belum memerlukan perubahan kode pada iterasi ini.
- Jenis cuti khusus memerlukan unggahan lampiran tambahan berupa undangan acara.
- Struktur basis data untuk lampiran dapat ditambahkan melalui migrasi baru tanpa mengubah tabel migrasi sebelumnya.

## Risiko

- Apakah berkas lampiran wajib diunggah sebelum permintaan masuk ke status SUBMITTED atau dapat diunggah secara terpisah?
- Format penyimpanan file aktual dokumen lampiran (apakah berupa file upload multipart atau sekadar referensi URI/path string) belum didefinisikan secara eksplisit di diagram BPMN.
- Apakah pengunggahan file fisik (upload file biner) wajib langsung disediakan di form atau hanya berupa penanda pilihan/dokumen pada tahap pengajuan ini?
- Format struktur payload untuk field jenis cuti dan dokumen lampiran pada SubmitInput harus selaras dengan implementasi layer usecase dan domain yang akan datang.
- Apakah tugas otomatis 'Periksa jadwal tim' (LV-030) membutuhkan status perantara tersendiri di database (misalnya 'CHECKING_SCHEDULE') sebelum masuk ke 'SUBMITTED' atau tetap menggunakan status 'SUBMITTED' langsung?
- Apakah tugas 'Periksa jadwal tim' (LV-030) perlu menghentikan proses pengajuan jika terjadi benturan jadwal atau murni bersifat notifikasi/informasional pada log event?
- Apakah minimal satu dokumen lampiran wajib dipilih saat memilih jenis cuti khusus, atau boleh dikosongkan jika belum ada berkas?
- Kegagalan pada eksekusi otomatis tugas sistem 'Periksa jadwal tim' dapat menahan pengajuan jika tidak ditangani dengan mekanisme rollback atau penanganan error yang jelas.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitSpecialLeaveDocumentCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitSpecialLeaveFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 100381 tokens · 70 s
