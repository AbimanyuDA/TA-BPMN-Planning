# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Tambah kolom jenis cuti dan dokumen lampiran pada tabel leave_requests

Buat migrasi baru untuk menambahkan kolom leave_type dan attachments (array teks/JSON) pada tabel leave_requests guna mendukung percabangan jenis cuti dan pengunggahan dokumen.

- Migrasi 000003 dapat dijalankan dengan sukses pada PostgreSQL.
- Kolom leave_type memiliki constraint valid dan nilai default yang sesuai.
- Kolom attachments dapat menampung referensi dokumen lampiran.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL',
    ADD COLUMN attachments TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_leave_type_check
    CHECK (leave_type IN ('ANNUAL', 'SICK', 'SPECIAL', 'OTHER'));
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat rollback untuk kolom jenis cuti dan dokumen lampiran

Buat migrasi down untuk menghapus kolom leave_type dan attachments jika rollback diperlukan.

- Migrasi down berhasil menghapus constraint dan kolom baru dari tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_leave_type_check,
    DROP COLUMN IF EXISTS attachments,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui kueri SQL dan query pemeriksaan jadwal rekan di Store

Perbarui konstanta selectRequest, fungsi Create untuk menyertakan leave_type dan attachments, serta tambahkan metode GetApprovedOverlappingLeaves untuk mendukung task LV-030 (Periksa jadwal tim).

- Kueri Create menyimpan leave_type dan attachments.
- Kueri selectRequest mengembalikan atribut leave_type dan attachments.
- Metode GetApprovedOverlapping mengembalikan daftar cuti yang disetujui pada rentang tanggal bertabrakan tanpa membatalkan pengajuan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type, r.attachments
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) GetApprovedOverlapping(ctx context.Context, start, end string, excludeEmployeeID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
	WHERE r.status = 'APPROVED' AND r.employee_id <> $1 AND (r.start_date <= $3 AND r.end_date >= $2)`, excludeEmployeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("get overlapping leaves: %w", err)
	}
	defer rows.Close()
	return pgx.CollectRows(rows, scanRequest)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveType

Tambahkan tipe cuti, konstanta penelusuran BPMN, dan atribut pendukung pada model domain

Perbarui model domain LeaveRequest untuk mendukung jenis cuti (LeaveType), daftar dokumen yang diunggah (misal Dokumen Surat Dokter, Surat Keterangan, Undangan Acara sesuai task LV-011, LV-012, LV-013), serta konstanta trace untuk LV-030 (TraceCheckTeamSchedule). Perbarui fungsi NewRequest agar menerima jenis cuti dan validasi terkait.

- Konstanta trace dan tipe jenis cuti terdefinisi di package domain.
- Struct LeaveRequest memiliki field untuk jenis cuti dan lampiran dokumen.

```go
type LeaveType string

const (
	LeaveTypeAnnual   LeaveType = "ANNUAL"
	LeaveTypeSick     LeaveType = "SICK"
	LeaveTypeSpecial  LeaveType = "SPECIAL"
)

const (
	TraceCheckSchedule = "LV-030"
	TraceDoctorNote    = "LV-011"
	TraceStatementNote = "LV-012"
	TraceInvitation    = "LV-013"
)

// Tambahkan LeaveType dan Attachments pada struct LeaveRequest
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasikan pengecekan jadwal tim pada Service.Submit

Perbarui struct SubmitInput agar mencakup tipe cuti dan dokumen. Pada metode Submit, panggil service task LV-030 (Periksa jadwal tim) untuk memeriksa rekan tim yang telah disetujui pada rentang tanggal yang sama tanpa menolak pengajuan, sesuai catatan BPMN.

- SubmitInput menerima field leave_type dan attachments.
- Pemeriksaan jadwal tim dijalankan saat proses Submit tanpa membatalkan/menolak pengajuan jika terdapat rekan yang cuti.

```go
type SubmitInput struct {
	StartDate   string   `json:"start_date"`
	EndDate     string   `json:"end_date"`
	Reason      string   `json:"reason"`
	LeaveType   string   `json:"leave_type"`
	Attachments []string `json:"attachments,omitempty"`
}

// Di dalam Service.Submit:
// Lakukan pemeriksaan jadwal tim (LV-030) setelah validasi rentang tanggal
overlapping, err := s.Store.FindApprovedTeamLeaves(ctx, actor.DepartmentID, start, end)
if err != nil {
	return domain.LeaveRequest{}, err
}
// Simpan atau cantumkan informasi rekan tim ke domain/event log jika diperlukan
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui penanganan payload endpoint submit untuk jenis cuti dan dokumen

Sesuaikan handler HTTP submit agar menerima payload baru yang membawa jenis cuti serta data lampiran sesuai pembaruan SubmitInput.

- Request body JSON dengan field leave_type dan attachments berhasil di-decode ke application.SubmitInput tanpa error.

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

## S7 [style] MODIFY frontend/features/leave/leave.css · .leave-docs

Tambahkan gaya visual untuk komponen pemilihan jenis cuti, upload dokumen, dan tampilan jadwal tim

Menambahkan class styling CSS untuk input upload dokumen (.leave-docs, .leave-upload-item), opsi pemilihan jenis cuti (GW-LV-JENIS), serta panel info jadwal rekan kerja yang bersamaan cuti (.leave-conflicts, .leave-conflicts__item).

- CSS menyertakan selector .leave-docs dan .leave-conflicts
- Elemen input berkas dan daftar anggota tim yang cuti memiliki layout dan warna yang konsisten dengan variabel global

```css
.leave-docs {
  display: grid;
  gap: 12px;
  margin-top: 4px;
}

.leave-docs label {
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-conflicts {
  background: var(--color-pending-bg);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  font-size: 0.875rem;
}

.leave-conflicts__title {
  font-weight: 600;
  margin: 0 0 6px;
  color: var(--color-pending);
}

.leave-conflicts ul {
  margin: 0;
  padding-left: 20px;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir cuti dengan pilihan jenis cuti, unggah dokumen bersyarat, dan pengecekan jadwal tim

Menambahkan input pilihan jenis cuti (GW-LV-JENIS), input upload file dokumen sesuai jenis cuti (LV-011: surat dokter, LV-012: surat keterangan, LV-013: undangan acara), serta pemanggilan atau penampilan jadwal rekan tim yang cuti di rentang tanggal yang sama (LV-030).

- Pengguna dapat memilih jenis cuti pada formulir pengajuan
- Field berkas LV-011, LV-012, atau LV-013 muncul secara kondisional sesuai jenis cuti yang dipilih
- Rekan kerja yang cutinya sudah disetujui di tanggal yang sama (LV-030) dapat ditampilkan tanpa menghalangi pengajuan

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [leaveType, setLeaveType] = useState<"SAKIT" | "PRIBADI" | "ACARA" | "TAHUNAN">("TAHUNAN");
  const [attachment, setAttachment] = useState<File | null>(null);
  const [reason, setReason] = useState("");
  // LV-030: Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama
  const [teamSchedules, setTeamSchedules] = useState<Array<{ name: string; dateRange: string }>>([]);

  // ... (submit handler)

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* Tanggal mulai & selesai */}
      <label>
        Jenis Cuti
        <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
          <option value="TAHUNAN">Tahunan</option>
          <option value="SAKIT">Sakit</option>
          <option value="PRIBADI">Alasan Pribadi/Keterangan</option>
          <option value="ACARA">Acara Pribadi/Keluarga</option>
        </select>
      </label>
      {leaveType === "SAKIT" && (
        <label>Unggah Surat Dokter (LV-011)
          <input type="file" onChange={(e) => setAttachment(e.target.files?.[0] || null)} />
        </label>
      )}
      {leaveType === "PRIBADI" && (
        <label>Unggah Surat Keterangan (LV-012)
          <input type="file" onChange={(e) => setAttachment(e.target.files?.[0] || null)} />
        </label>
      )}
      {leaveType === "ACARA" && (
        <label>Unggah Undangan Acara (LV-013)
          <input type="file" onChange={(e) => setAttachment(e.target.files?.[0] || null)} />
        </label>
      )}
      {teamSchedules.length > 0 && (
        <div className="leave-conflicts">
          <p className="leave-conflicts__title">Jadwal Rekan Tim yang Cuti:</p>
          <ul>{teamSchedules.map((s, idx) => <li key={idx}>{s.name}: {s.dateRange}</li>)}</ul>
        </div>
      )}
      {/* reason textarea and submit button */}
    </form>
  );
}
```

## S9 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndDocuments

Perbarui unit test pembuatan domain LeaveRequest dengan jenis cuti dan dokumen

Tambahkan skenario pengujian pada NewRequest untuk memvalidasi jenis cuti (GW-LV-JENIS) serta lampiran dokumen yang relevan (surat dokter, surat keterangan, undangan acara untuk LV-011, LV-012, LV-013).

- TestNewRequestWithLeaveType berhasil lolos saat NewRequest menerima jenis cuti dan daftar dokumen yang valid
- Validasi jenis cuti yang tidak valid atau dokumen tidak sesuai menghasilkan error domain yang diharapkan

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", LeaveTypeSpecial, []Document{DocEventInvitation}, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial || len(got.Documents) != 1 {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithTeamScheduleCheck

Tambah unit test aplikasi untuk pemeriksaan jadwal tim (LV-030)

Tambahkan unit test di application/service_test.go yang memverifikasi bahwa proses pengajuan memicu pemeriksaan jadwal tim (service task LV-030) yang menampilkan rekan cuti bersamaan tanpa menggagalkan/menolak pengajuan.

- Pengajuan cuti yang sukses mencatatkan event log / trace untuk tugas LV-030
- Pengajuan cuti tetap berstatus submitted meskipun terdapat irisan jadwal dengan rekan kerja

```go
func TestSubmitPerformsTeamScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
	// Memastikan audit trace mencatat eksekusi LV-030
	hasTrace := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			hasTrace = true;
			break
		}
	}
	if !hasTrace {
		t.Fatalf("expected trace LV-030 in event log: %+v", store.Log)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithDocumentsAndCheckSchedule

Perbarui integration test HTTP handler untuk payload dokumen dan pengecekan tim

Perbarui TestSubmitThenApprove atau tambahkan test case pada handler_test.go untuk memastikan endpoint POST /api/v1/leave-requests menerima data jenis cuti dan dokumen lampiran, serta log event sistem mencakup trace langkah baru.

- Request POST /api/v1/leave-requests dengan data jenis cuti dan dokumen mengembalikan status HTTP 201
- Respons payload memuat detail pengajuan yang sesuai

```go
func TestSubmitWithLeaveTypeAndDocuments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"SICK","documents":["doctor_note.pdf"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S12 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambahkan pengujian UI form untuk pilihan jenis cuti dan pengunggahan dokumen

Perbarui unit test React di leave-request-form.test.tsx untuk memvalidasi interaksi input jenis cuti (GW-LV-JENIS) serta input dokumen (LV-011, LV-012, LV-013) sebelum pemanggilan API pengajuan cuti.

- Test memastikan komponen form merender field jenis cuti dan mengirimkannya ke API submitLeaveRequest
- Validasi input dokumen berjalan sesuai kondisi jenis cuti yang dipilih

```tsx
it("submits leave type and document attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "SAKIT");
  await user.type(screen.getByLabelText("Alasan"), "Istirahat sakit");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "SAKIT"
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## Risiko

- Format penyimpanan dan nilai enumerasi jenis cuti (leave_type) tidak ditentukan secara eksplisit di diagram BPMN, perlu konfirmasi penamaan tipe cuti baku.
- BPMN tidak menspesifikasikan apakah pengunggahan dokumen (LV-011, LV-012, LV-013) bersifat wajib jika cabang jenis cuti tertentu dipilih atau boleh kosong.
- Aturan spesifik mengenai kondisi pembagian jenis cuti pada gateway GW-LV-JENIS (apakah cuti sakit mewajibkan LV-011 saja, atau kombinasi dokumen lainnya pada GW-LV-DOK-SPLIT) tidak dirinci di BPMN.
- Bagaimana hasil dari LV-030 'Periksa jadwal tim' ditampilkan kepada pengguna atau manajer belum dispesifikasikan di BPMN selain catatan bahwa task tersebut tidak menolak pengajuan.
- Format penyimpanan dan unggah file dokumen (apakah multipart/form-data atau presigned URL) belum ditentukan dalam BPMN.
- BPMN mendefinisikan inclusive gateway GW-LV-DOK-SPLIT dan GW-LV-DOK-JOIN, namun belum ada rincian aturan kombinasi pemilihan jenis cuti yang memungkinkan lebih dari satu jenis dokumen diunggah sekaligus.
- Apakah semua dokumen (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) bersifat wajib atau opsional berdasarkan masing-masing cabang GW-LV-JENIS?
- Bagaimana format hasil dan mekanisme penyajian data rekan kerja yang cuti di tanggal yang sama dari serviceTask LV-030 kepada atasan atau pemohon?
