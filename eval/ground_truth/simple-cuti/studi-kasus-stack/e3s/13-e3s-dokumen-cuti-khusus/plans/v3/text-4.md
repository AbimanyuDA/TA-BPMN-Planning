# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom jenis (leave_type) dengan nilai default 'tahunan', constraint CHECK untuk jenis ('tahunan', 'khusus'), serta kolom flag atau relasi penyimpanan lampiran dokumen pendukung (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) pada tabel leave_requests.

- Migrasi 000003_add_leave_type_and_attachments.up.sql dapat dijalankan dengan sukses pada basis data PostgreSQL.
- Kolom jenis hanya menerima nilai 'tahunan' dan 'khusus'.
- Kolom lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga tersedia dengan default string kosong.

```sql
ALTER TABLE leave_requests
    ADD COLUMN jenis TEXT NOT NULL DEFAULT 'tahunan' CHECK (jenis IN ('tahunan', 'khusus')),
    ADD COLUMN lampiran_sakit TEXT NOT NULL DEFAULT '',
    ADD COLUMN lampiran_urusan_resmi TEXT NOT NULL DEFAULT '',
    ADD COLUMN lampiran_acara_keluarga TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus kolom jenis, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga dari tabel leave_requests jika migrasi di-rollback.

- Migrasi 000003_add_leave_type_and_attachments.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS jenis,
    DROP COLUMN IF EXISTS lampiran_sakit,
    DROP COLUMN IF EXISTS lampiran_urusan_resmi,
    DROP COLUMN IF EXISTS lampiran_acara_keluarga;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan Create untuk memuat field jenis dan lampiran

Memperbarui konstanta kueri selectRequest serta metode Create pada Store agar membaca dan menyimpan kolom baru (jenis, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga).

- Fungsi Create menyimpan field jenis dan string referensi lampiran ke tabel leave_requests.
- Pemanggilan kueri selectRequest memetakan kolom baru tanpa error scan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.jenis, r.lampiran_sakit, r.lampiran_urusan_resmi, r.lampiran_acara_keluarga
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
`INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, jenis, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · GetOverlappingApprovedLeaves

Tambahkan metode query untuk memeriksa jadwal cuti rekan tim yang bentrok (LV-030)

Menambahkan metode pada Store untuk mengambil daftar permohonan cuti karyawan lain yang sudah berstatus 'APPROVED' pada rentang tanggal yang beririsan (start_date <= req.EndDate AND end_date >= req.StartDate).

- GetOverlappingApprovedLeaves mengembalikan daftar cuti dengan status APPROVED milik karyawan lain yang bersinggungan tanggalnya.
- Tidak menyertakan permohonan yang berstatus SUBMITTED atau REJECTED, atau milik pemohon itu sendiri.

```go
func (s Store) GetOverlappingApprovedLeaves(ctx context.Context, excludeEmpID string, startDate, endDate string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
WHERE r.status = 'APPROVED' AND r.employee_id <> $1
  AND r.start_date <= $3 AND r.end_date >= $2`, excludeEmpID, startDate, endDate)
	if err != nil {
		return nil, fmt.Errorf("get overlapping leaves: %w", err)
	}
	defer rows.Close()
	// scan rows into []domain.LeaveRequest
	return scanRequests(rows)
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain NewRequest untuk mendukung jenis cuti dan lampiran

Tambahkan tipe LeaveType (tahunan, khusus) serta penanganan atribut dokumen khusus (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan trace constants baru untuk service task LV-030 serta user task LV-011, LV-012, LV-013 sesuai perubahan diagram BPMN.

- LeaveRequest memiliki field LeaveType dan Attachments
- Konstanta trace baru LV-030, LV-011, LV-012, LV-013 terdefinisi
- Validasi memastikan jenis cuti dan lampiran yang sesuai tersimpan dengan benar

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"

	TraceCheckSchedule  = "LV-030"
	TraceUploadDoctor   = "LV-011"
	TraceUploadOfficial = "LV-012"
	TraceUploadEvent    = "LV-013"
)

type Attachments struct {
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

// Update LeaveRequest struct to include LeaveType and Attachments
// Validate jenis cuti in NewRequest: jika jenis bukan khusus, default ke tahunan.
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui Service.Submit dan tambahkan logika pemeriksaan jadwal tim (LV-030)

Perbarui SubmitInput untuk menerima field LeaveType dan opsi file/data lampiran. Untuk cuti tahunan, jalankan pemeriksaan jadwal tim (LV-030) sesuai note bahwa sistem menampilkan rekan yang cutinya sudah disetujui tanpa membatalkan/menolak pengajuan.

- SubmitInput menerima jenis cuti dan path/nama berkas lampiran
- Pengajuan cuti tahunan memicu fungsi pemeriksaan jadwal tim (LV-030) tanpa menggagalkan pengajuan jika ada jadwal bentrok
- Pengajuan cuti khusus mencatat dokumen lampiran yang diberikan

```go
type SubmitInput struct {
	StartDate             string           `json:"start_date"`
	EndDate               string           `json:"end_date"`
	Reason                string           `json:"reason"`
	LeaveType             domain.LeaveType `json:"leave_type"`
	LampiranSakit         string           `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string           `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string           `json:"lampiran_acara_keluarga,omitempty"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	// parsing tanggal dan domain.NewRequest dengan field baru...
	if in.LeaveType == domain.LeaveTypeTahunan || in.LeaveType == "" {
		_ = s.checkTeamSchedule(ctx, start, end) // LV-030: tidak menolak pengajuan
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui handler submit untuk mendukung data jenis cuti dan lampiran

Pastikan input payload JSON yang didekode pada endpoint POST /leave-requests memetakan jenis cuti serta lampiran dokumen ke application.SubmitInput.

- Request body JSON yang menyertakan leave_type dan lampiran diterima dengan benar oleh handler submit
- Respons HTTP mengembalikan kode 201 dengan data leave request yang sudah memuat atribut baru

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

## S8 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui LeaveRequestInput dan fungsi submitLeaveRequest pada frontend client

Tambahkan definisi jenis cuti dan opsi file lampiran pada interface LeaveRequestInput dan LeaveRequest di frontend/lib/api.ts.

- Typecheck frontend lolos dengan penambahan properti baru pada LeaveRequestInput
- submitLeaveRequest mengirimkan leave_type dan informasi lampiran dalam payload POST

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

export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti untuk mendukung jenis cuti dan unggahan dokumen

Tambahkan pilihan jenis cuti ('tahunan' | 'khusus') serta opsi dokumen pendukung saat jenis cuti 'khusus' dipilih (lampiran_sakit untuk surat dokter, lampiran_urusan_resmi untuk surat keterangan, dan lampiran_acara_keluarga untuk undangan acara) sesuai alur gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT (LV-011, LV-012, LV-013).

- Pengguna dapat memilih tipe cuti 'tahunan' atau 'khusus'.
- Pilihan input dokumen lampiran (surat dokter, surat keterangan, dan undangan acara) hanya tampil jika jenis cuti 'khusus' dipilih.
- File dapat dipilih dan state lampiran dikirim bersama permintaan pengajuan cuti.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachMedical, setAttachMedical] = useState(false);
const [attachOfficial, setAttachOfficial] = useState(false);
const [attachEvent, setAttachEvent] = useState(false);

// Pada JSX form:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <fieldset className="leave-form__attachments">
    <legend>Dokumen Pendukung</legend>
    <label className="leave-checkbox">
      <input type="checkbox" checked={attachMedical} onChange={(e) => setAttachMedical(e.target.checked)} />
      Surat Dokter (LV-011)
    </label>
    {attachMedical && <input type="file" accept=".pdf,image/*" />}
    <label className="leave-checkbox">
      <input type="checkbox" checked={attachOfficial} onChange={(e) => setAttachOfficial(e.target.checked)} />
      Surat Keterangan (LV-012)
    </label>
    {attachOfficial && <input type="file" accept=".pdf,image/*" />}
    <label className="leave-checkbox">
      <input type="checkbox" checked={attachEvent} onChange={(e) => setAttachEvent(e.target.checked)} />
      Undangan Acara (LV-013)
    </label>
    {attachEvent && <input type="file" accept=".pdf,image/*" />}
  </fieldset>
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal rekan kerja dan detail lampiran pada ulasan atasan

Perbarui komponen ReviewItem untuk menampilkan daftar rekan kerja yang cutinya telah disetujui pada tanggal yang sama (hasil pengecekan LV-030) dan indikator dokumen lampiran khusus yang diunggah pemohon.

- Jika ada rekan yang cutinya bertabrakan/disetujui pada periode tanggal sama, daftarnya terlihat di item ulasan.
- Daftar lampiran dokumen ditampilkan jika permohonan memiliki lampiran pendukung.
- Atasan tetap dapat menyetujui atau menolak permohonan tanpa diblokir oleh benturan jadwal.

```tsx
{request.conflictingColleagues && request.conflictingColleagues.length > 0 && (
  <div className="leave-review__conflicts">
    <strong>Rekan cuti di tanggal yang sama:</strong>
    <ul>
      {request.conflictingColleagues.map((colleague) => (
        <li key={colleague.id}>{colleague.name} ({colleague.department})</li>
      ))}
    </ul>
  </div>
)}
{request.attachments && request.attachments.length > 0 && (
  <div className="leave-review__attachments">
    <strong>Lampiran dokumen:</strong> {request.attachments.join(", ")}
  </div>
)}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form dokumen lampiran dan benturan jadwal ulasan

Menambahkan styling untuk container lampiran cuti khusus (.leave-form__attachments, .leave-checkbox) dan kotak peringatan jadwal rekan kerja (.leave-review__conflicts, .leave-review__attachments).

- Area lampiran dokumen memiliki batas visual yang rapi dan checkbox dapat diklik dengan baik.
- Informasi benturan jadwal rekan ditampilkan dengan latar peringatan lembut (var(--color-pending-bg)) tanpa merusak layout ulasan.

```css
.leave-form__attachments {
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  display: grid;
  gap: 8px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
}

.leave-review__conflicts {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-review__conflicts ul {
  margin: 4px 0 0;
  padding-left: 20px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui unit test pembuatan leave request domain dengan atribut jenis dan lampiran cuti

Sesuaikan pemanggilan NewRequest pada unit test domain agar menyertakan parameter jenis cuti (tahunan atau khusus) serta lampiran dokumen yang relevan (lampiran sakit, urusan resmi, acara keluarga). Tambahkan kasus uji validasi untuk jenis cuti khusus yang membutuhkan lampiran.

- TestNewRequestCountsDaysInclusive dan test case baru berjalan sukses dengan 'go test ./backend/internal/leave/domain/...'.

```go
func TestNewRequestSpecialWithAttachment(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Sakit flu", LeaveTypeSpecial, Attachments{SickNote: "doc-1.pdf"}, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial || got.Attachments.SickNote != "doc-1.pdf" {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui pengujian application service untuk alur pemeriksaan jadwal tim dan jenis cuti

Perbarui SubmitInput pada service_test.go untuk mendukung field jenis cuti dan lampiran. Tambahkan pengujian yang memverifikasi bahwa pengajuan cuti tahunan memicu pemeriksaan jadwal tim (LV-030) tanpa menolak pengajuan.

- Semua pengujian application service lulus ketika dijalankan via 'go test ./backend/internal/leave/application/...'.

```go
func TestSubmitAnnualChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Liburan",
		LeaveType: "tahunan",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration/HTTP handler test dengan field jenis cuti dan dokumen

Perbarui payload JSON pada handler_test.go untuk menyertakan field leave_type dan lampiran terkait saat melakukan request POST /api/v1/leave-requests.

- Handler test berhasil membuat permintaan cuti dan merespons status HTTP 201 Created.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan keluarga","leaveType":"khusus","attachments":{"eventInvitation":"inv.pdf"}}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form pengajuan cuti di frontend untuk input jenis cuti dan upload dokumen

Perbarui pengujian pada leave-request-form.test.tsx untuk memvalidasi pilihan jenis cuti ('Tahunan' vs 'Khusus') dan field upload lampiran sesuai kondisi percabangan di UI.

- Test suite frontend lulus saat dijalankan dengan 'npm test' atau 'vitest'.

```tsx
it("submits leave request with leave type and attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await fill("2026-11-17", "2026-11-19", "Acara keluarga");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
  }));
});
```

## Risiko

- Format penyimpanan lampiran berkas (apakah berupa file path, URI storage objek, atau foreign key ke tabel lampiran terpisah) belum dispesifikasikan dalam diagram BPMN.
- Definisi 'rekan tim' pada LV-030 hanya menyaring karyawan selain pemohon karena belum ada struktur tabel divisi/tim pada skema basis data saat ini.
- Format penyimpanan lampiran dokumen (apakah berupa upload binary terpisah via multipart/form-data atau link string/ID attachment) tidak dispesifikasikan dalam BPMN.
- BPMN tidak menjelaskan apakah terdapat batas minimal/maksimal jenis lampiran yang harus dipilih saat cuti khusus (kondisi inclusive gateway GW-LV-DOK-SPLIT jika semua lampiran false).
- Apakah format berkas lampiran (PDF, PNG, JPG) atau batasan ukuran maksimum file untuk LV-011, LV-012, dan LV-013 ditentukan dalam spesifikasi bisnis BPMN?
- Apakah pengajuan cuti khusus mewajibkan minimal satu dokumen dilampirkan atau boleh tanpa dokumen jika kondisi tertentu berlaku?
- Format payload dan storage untuk dokumen upload (apakah file binary multipart atau string link/id dokumen) belum dijelaskan secara rinci di BPMN.
