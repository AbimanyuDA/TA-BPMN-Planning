# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi untuk mendukung jenis cuti, dokumen lampiran, dan kueri jadwal cuti yang disetujui

Menambahkan kolom jenis cuti (leave_type) dan array/URL dokumen pendukung (attachments atau kolom spesifik dokter, keterangan, undangan) ke tabel leave_requests, serta menambahkan indeks pada status dan tanggal untuk mengoptimalkan pengecekan jadwal tim (LV-030).

- Migrasi 000003_leave_types_and_attachments.up.sql dapat dieksekusi tanpa eror pada skema yang ada.
- Kolom leave_type dan attachments tersimpan dengan benar di tabel leave_requests.
- Indeks idx_leave_requests_team_schedule berhasil dibuat.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL' CHECK (leave_type IN ('ANNUAL', 'SICK', 'SPECIAL')),
    ADD COLUMN attachments TEXT[] NOT NULL DEFAULT '{}';

CREATE INDEX idx_leave_requests_team_schedule ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat rollback migrasi untuk kolom jenis cuti dan lampiran

Menghapus indeks jadwal cuti dan menghapus kolom leave_type dan attachments dari tabel leave_requests saat rollback.

- Migrasi 000003_leave_types_and_attachments.down.sql mengembalikan skema tabel leave_requests seperti semula.

```sql
DROP INDEX IF EXISTS idx_leave_requests_team_schedule;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS leave_type,
    DROP COLUMN IF EXISTS attachments;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri Store SQL untuk mengakomodasi jenis cuti, lampiran, dan pencarian jadwal tim

Memperbarui konstanta kueri selectRequest dan Create untuk menyertakan leave_type dan attachments. Menambahkan method FindApprovedOverlapping untuk mendukung serviceTask LV-030 ('Periksa jadwal tim').

- Create menyimpan field leave_type dan attachments ke database.
- FindApprovedOverlapping mengembalikan daftar permohonan cuti berstatus APPROVED di rentang tanggal yang bersinggungan dan tidak mencakup pemohon sendiri.

```go
// In Create:
// INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, attachments, status, created_at)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)

func (s Store) FindApprovedOverlapping(ctx context.Context, start, end string, excludeEmployeeID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, `
		`+selectRequest+`
		WHERE r.status = 'APPROVED'
		  AND r.employee_id != $1
		  AND r.start_date <= $3 AND r.end_date >= $2`,
		excludeEmployeeID, start, end,
	)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved leaves: %w", err)
	}
	defer rows.Close()
	return pgx.CollectRows(rows, scanRequest)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveType

Tambahkan tipe cuti, dokumen pendukung, dan trace ID baru pada domain

Definisikan konstanta trace BPMN (TraceCheckSchedule = "LV-030", TraceUploadDoctorNote = "LV-011", TraceUploadCert = "LV-012", TraceUploadInvitation = "LV-013"). Tambahkan tipe enum LeaveType beserta validasinya, serta field LeaveType dan Attachments pada entitas LeaveRequest.

- Konstanta trace BPMN untuk LV-030, LV-011, LV-012, LV-013 tersedia.
- Struktur LeaveRequest dan konstruktor NewRequest dapat menerima jenis cuti dan lampiran dokumen opsional.

```go
const (
	TraceCheckSchedule = "LV-030"
	TraceUploadDoctorNote = "LV-011"
	TraceUploadCert = "LV-012"
	TraceUploadInvitation = "LV-013"
)

type LeaveType string

const (
	LeaveTypeAnnual LeaveType = "ANNUAL"
	LeaveTypeSick   LeaveType = "SICK"
	LeaveTypeSpecial LeaveType = "SPECIAL"
)

type Attachment struct {
	Type string `json:"type"`
	URL  string `json:"url"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasikan pengecekan jadwal tim LV-030

Perbarui struct SubmitInput untuk menyertakan leave_type dan attachments. Pada service Submit, tambahkan pemanggilan pemeriksaan jadwal tim (LV-030) untuk menemukan rekan satu tim yang cutinya disetujui pada rentang tanggal yang sama tanpa membatalkan/menolak pengajuan.

- SubmitInput menerima jenis cuti dan lampiran dokumen.
- Pemeriksaan jadwal tim (LV-030) dijalankan saat pengajuan diproses tanpa menolak permintaan jika ada jadwal yang tumpang tindih.

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	LeaveType   domain.LeaveType    `json:"leave_type"`
	Reason      string              `json:"reason"`
	Attachments []domain.Attachment `json:"attachments,omitempty"`
}

// Pada Service.Submit setelah NewRequest dan Create:
conflicts, err := s.Store.FindApprovedOverlaps(ctx, actor.DepartmentID, start, end)
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Sesuaikan handler pengajuan cuti untuk mendukung parameter baru dan hasil pengecekan jadwal tim

Pastikan HTTP handler submit mem-parsing input baru (leave_type, attachments) serta merespons data permohonan beserta daftar rekan yang sedang cuti jika disediakan oleh application layer.

- Permintaan POST dengan payload leave_type dan attachments didekode dengan benar.
- Respon HTTP 201 Created dikembalikan jika permohonan berhasil diproses.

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

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti dan input berkas pendukung

Menambahkan pilihan jenis cuti sesuai gateway GW-LV-JENIS, serta input unggah dokumen (surat dokter untuk LV-011, surat keterangan untuk LV-012, dan undangan acara untuk LV-013) berdasarkan jenis cuti yang dipilih. Pastikan payload pengiriman menyertakan data jenis cuti dan berkas.

- Form menampilkan pilihan jenis cuti.
- Input unggah surat dokter muncul saat jenis cuti sakit dipilih.
- Input unggah surat keterangan dan undangan muncul saat cuti khusus dipilih.

```tsx
const [leaveType, setLeaveType] = useState('ANNUAL');
const [medicalCert, setMedicalCert] = useState<File | null>(null);
const [statementCert, setStatementCert] = useState<File | null>(null);
const [invitationDoc, setInvitationDoc] = useState<File | null>(null);

// Render dalam form:
<label>
  Jenis cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value)}>
    <option value="ANNUAL">Tahunan</option>
    <option value="SICK">Sakit</option>
    <option value="SPECIAL">Khusus / Acara</option>
  </select>
</label>
{leaveType === 'SICK' && (
  <label>Surat dokter (LV-011)
    <input type="file" onChange={(e) => setMedicalCert(e.target.files?.[0] || null)} />
  </label>
)}
{leaveType === 'SPECIAL' && (
  <>
    <label>Surat keterangan (LV-012)
      <input type="file" onChange={(e) => setStatementCert(e.target.files?.[0] || null)} />
    </label>
    <label>Undangan acara (LV-013)
      <input type="file" onChange={(e) => setInvitationDoc(e.target.files?.[0] || null)} />
    </label>
  </>
)}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal rekan kerja yang cuti pada tanggal yang sama

Menampilkan daftar rekan kerja yang sudah disetujui cutinya pada rentang tanggal yang sama berdasarkan hasil dari serviceTask LV-030 ('Periksa jadwal tim') pada kartu peninjauan cuti karyawan.

- Item peninjauan menampilkan daftar rekan yang telah disetujui cutinya pada rentang tanggal yang bersinggungan.
- Pesan tidak menghalangi manajer untuk menyetujui atau menolak permohonan.

```tsx
{request.overlappingColleagues && request.overlappingColleagues.length > 0 && (
  <div className="leave-overlapping">
    <p className="leave-overlapping__title">Rekan yang cuti pada tanggal yang sama (LV-030):</p>
    <ul className="leave-overlapping__list">
      {request.overlappingColleagues.map((colleague) => (
        <li key={colleague.id}>
          {colleague.name} ({formatRange(colleague.startDate, colleague.endDate)})
        </li>
      ))}
    </ul>
  </div>
)}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk daftar rekan cuti yang tumpang tindih dan input dokumen

Menambahkan style CSS untuk blok notifikasi jadwal rekan kerja (LV-030) dan penyesuaian tata letak form unggah dokumen.

- Tampilan daftar jadwal tim tumpang tindih memiliki warna latar dan tipografi yang konsisten dengan desain sistem leave.css.
- Input berkas tampil rapi pada kartu formulir.

```css
.leave-overlapping {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-size: 0.875rem;
}

.leave-overlapping__title {
  font-weight: 600;
  margin: 0 0 4px;
}

.leave-overlapping__list {
  margin: 0;
  padding-left: 16px;
}

.leave-form input[type="file"] {
  padding: 6px 0;
  border: none;
  background: transparent;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndDocuments

Tambah unit test validasi domain jenis cuti dan dokumen lampiran

Menambahkan pengujian untuk domain NewRequest mencakup jenis cuti baru sesuai percabangan BPMN (GW-LV-JENIS) serta lampiran dokumen opsional/terkait (LV-011, LV-012, LV-013).

- Unit test domain memverifikasi jenis cuti dan daftar dokumen tersimpan dengan benar pada entitas
- Semua pengujian pada leave_request_test.go lolos

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now, LeaveTypeSpecial, []string{"undangan.pdf"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial || len(got.Documents) != 1 {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitInspectsTeamSchedule

Tambah unit test pengecekan jadwal tim pada alur pengajuan cuti

Menambahkan test case pada application service untuk memverifikasi eksekusi service task LV-030 (Periksa jadwal tim) dan pencatatan event/log trace tanpa membatalkan pengajuan.

- Pengujian memverifikasi bahwa pengajuan tetap berhasil (status Submitted) meskipun ada pemeriksaan jadwal tim LV-030
- Log event mencatat penelusuran LV-030
- service_test.go berjalan sukses tanpa galat

```go
func TestSubmitInspectsTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want status submitted, got %v", got.Status)
	}
	// Memastikan trace LV-030 dicatat atau rekan tim tervalidasi
	hasScheduleCheck := false
	for _, l := range store.Log {
		if l.Trace == "LV-030" {
			hasScheduleCheck = true
			break
		}
	}
	if !hasScheduleCheck {
		t.Fatalf("expected LV-030 trace in log, got %+v", store.Log)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithLeaveTypeAndDocuments

Tambah unit test HTTP handler untuk pengajuan cuti beserta dokumen dan jadwal tim

Memperbarui atau menambah handler test untuk memastikan request payload pengajuan cuti baru (mencakup dokumen surat dokter/keterangan/undangan) diproses HTTP handler dengan kode 201 Created.

- Request POST ke /api/v1/leave-requests dengan data jenis cuti dan dokumen menghasilkan status 201 Created
- Data respons mengembalikan ID cuti baru

```go
func TestSubmitWithLeaveTypeAndDocuments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"SICK","documents":["surat_dokter.pdf"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	if id == "" {
		t.Fatalf("expected valid id, got empty")
	}
}
```

## S13 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah pengujian UI form pengajuan untuk pemilihan jenis cuti dan input dokumen

Menambahkan test case pada leave-request-form.test.tsx yang memverifikasi input jenis cuti dan form upload dokumen sesuai BPMN (LV-011, LV-012, LV-013).

- Komponen form dapat menerima pemilihan tipe cuti dan mengirim payload yang tepat ke submitLeaveRequest
- Pengujian Vitest pada leave-request-form.test.tsx berhasil dijalankan

```tsx
it("submits leave request with selected type and document", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "SICK");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "SICK",
    reason: "Sakit flu"
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## Risiko

- Kategori nilai enum untuk jenis cuti (misal: SICK, SPECIAL, ANNUAL) belum didefinisikan secara eksplisit dalam BPMN untuk gateway GW-LV-JENIS.
- BPMN belum menspesifikasikan apakah pemeriksaan jadwal tim pada LV-030 dibatasi hanya untuk departemen/tim yang sama atau seluruh karyawan.
- Format spesifik dan batasan wajib/tidaknya berkas dokumen untuk masing-masing user task LV-011, LV-012, dan LV-013 belum didefinisikan secara rinci pada diagram BPMN.
- BPMN mendefinisikan LV-030 untuk memeriksa jadwal tim, tetapi belum menentukan bagaimana data konflik jadwal tersebut disimpan atau apakah harus dikembalikan dalam respons pengajuan cuti.
- Format payload/endpoint penyimpanan berkas (LV-011, LV-012, LV-013) belum didefinisikan apakah menggunakan multipart/form-data atau API unggah terpisah sebelum submit.
- Kombinasi jenis cuti yang memicu dokumen di BPMN (misal: apakah cuti alasan lain memerlukan dokumen tertentu) perlu dipastikan batasannya karena BPMN tidak merinci aturan gateway GW-LV-JENIS secara lengkap.
- Format dan mekanisme persis dari pengunggahan dokumen (apakah multipart/form-data langsung atau unggah URL file terpisah) belum dispesifikasikan secara detail pada model BPMN.
