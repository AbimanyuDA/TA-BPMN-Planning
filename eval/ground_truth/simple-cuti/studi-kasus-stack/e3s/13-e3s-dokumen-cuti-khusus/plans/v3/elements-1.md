# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan dokumen lampiran

Menambahkan kolom leave_type pada tabel leave_requests dan membuat tabel leave_attachments untuk menyimpan dokumen yang diunggah (surat dokter, surat keterangan, undangan acara).

- Kolom leave_type berhasil ditambahkan ke tabel leave_requests.
- Tabel leave_attachments terbentuk dengan foreign key yang valid ke leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL';

CREATE TABLE leave_attachments (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL,
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan dokumen lampiran

Menghapus tabel leave_attachments dan kolom leave_type dari leave_requests jika migrasi di-rollback.

- Migrasi dapat di-rollback tanpa error dan mengembalikan skema ke versi 000002.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri Store untuk mendukung jenis cuti, lampiran, dan periksa jadwal tim

Memperbarui selectRequest dan Create untuk menyertakan leave_type, menambahkan query untuk membaca/menyimpan dokumen lampiran, dan menambahkan fungsi FindOverlappingApprovedLeaves untuk task LV-030.

- Fungsi FindOverlappingApproved mengembalikan daftar cuti rekan kerja berstatus APPROVED yang bertabrakan dengan rentang tanggal yang diminta.
- Store.Create berhasil memasukkan atribut baru ke dalam database.

```go
func (s Store) FindOverlappingApproved(ctx context.Context, start, end time.Time, excludeEmpID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED' AND r.employee_id != $1
		  AND r.start_date <= $3 AND r.end_date >= $2`,
		excludeEmpID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved leaves: %w", err)
	}
	defer rows.Close()
	// scan and return overlapping leaves
	return nil, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace BPMN dan atribut pendukung pada model domain LeaveRequest

Tambahkan konstanta TraceCheckSchedule (LV-030), konstanta tipe cuti/dokumen bila relevan, dan perbarui struktur LeaveRequest serta fungsi NewRequest untuk menampung jenis cuti atau dokumen lampiran jika diperlukan.

- Konstanta TraceCheckSchedule bernilai 'LV-030' terdefinisi.
- Struktur domain LeaveRequest dapat menampung data terkait jenis cuti.

```go
const (
	TraceSubmit        = "LV-001"
	TraceCheckSchedule = "LV-030"
	TraceApprove       = "LV-003"
	TraceReject        = "LV-004"
)

type LeaveType string

const (
	LeaveTypeRegular LeaveType = "REGULAR"
	LeaveTypeSick    LeaveType = "SICK"
	LeaveTypeSpecial LeaveType = "SPECIAL"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Perbarui alur Submit dan tambahkan logika pemeriksaan jadwal tim (LV-030)

Perbarui fungsi Submit atau tambahkan method CheckTeamSchedule pada Service untuk memeriksa rekan kerja yang memiliki jadwal cuti disetujui pada tanggal yang sama, sesuai catatan LV-030 bahwa pemeriksaan ini tidak menolak pengajuan.

- Fungsi mengembalikan daftar cuti rekan yang sudah disetujui pada rentang tanggal yang diminta.
- Proses pengajuan tetap berlanjut meskipun ada irisan jadwal tim (tidak menolak pengajuan).

```go
func (s Service) CheckTeamSchedule(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	// Query leave requests with status APPROVED overlapping [start, end]
	return s.Store.FindApprovedBetween(ctx, start, end)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submit

Perbarui endpoint submit HTTP untuk mengakomodasi jadwal tim dan lampiran dokumen

Perbarui DTO SubmitInput dan handler submit HTTP agar mengembalikan atau menyertakan informasi rekan kerja yang sedang cuti (LV-030) serta menerima data dokumen pendukung dari task LV-011, LV-012, LV-013.

- Payload submit yang valid mengembalikan HTTP 201 dengan data permohonan cuti baru.
- Respons menyertakan daftar jadwal rekan kerja yang beririsan tanpa memicu galat penolakan.

```go
type submitResponse struct {
	Data domain.LeaveRequest `json:"data"`
	TeamOverlaps []domain.LeaveRequest `json:"team_overlaps,omitempty"`
}

// di dalam handler.submit:
// overlaps, _ := h.Service.CheckTeamSchedule(r.Context(), start, end)
// respond(w, http.StatusCreated, submitResponse{Data: created, TeamOverlaps: overlaps})
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti, unggah dokumen pendukung, dan info jadwal tim

Tambahkan pemilihan jenis cuti (GW-LV-JENIS), input upload file dokumen pendukung (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013 sesuai GW-LV-DOK-SPLIT/JOIN), dan visualisasi/peringatan jadwal rekan tim yang cuti pada tanggal yang sama (LV-030).

- Form menampilkan opsi jenis cuti yang dapat dipilih pengguna.
- Input unggah dokumen muncul sesuai jenis cuti yang dipilih (surat dokter, surat keterangan, atau undangan acara).
- Pengguna dapat melihat informasi rekan tim yang cuti bersamaan (LV-030) jika data jadwal tim tersedia.

```tsx
const [leaveType, setLeaveType] = useState<string>("ANNUAL");
const [medicalCert, setMedicalCert] = useState<File | null>(null);
const [statementLetter, setStatementLetter] = useState<File | null>(null);
const [invitationDoc, setInvitationDoc] = useState<File | null>(null);

{/* Jenis Cuti & Dokumen Pendukung */}
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value)}>
    <option value="ANNUAL">Tahunan</option>
    <option value="SICK">Sakit</option>
    <option value="SPECIAL">Khusus</option>
  </select>
</label>
{leaveType === "SICK" && (
  <label>Surat Dokter (LV-011)
    <input type="file" onChange={(e) => setMedicalCert(e.target.files?.[0] ?? null)} />
  </label>
)}
{leaveType === "SPECIAL" && (
  <>
    <label>Surat Keterangan (LV-012)
      <input type="file" onChange={(e) => setStatementLetter(e.target.files?.[0] ?? null)} />
    </label>
    <label>Undangan Acara (LV-013)
      <input type="file" onChange={(e) => setInvitationDoc(e.target.files?.[0] ?? null)} />
    </label>
  </>
)}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan dokumen pengajuan dan peringatan jadwal tim

Menambahkan styling untuk input file pendukung, daftar dokumen unggahan, dan kontainer jadwal rekan tim yang bertepatan.

- Kelas `.leave-form__attachments` merender area input berkas dengan spasi dan latar belakang yang sesuai.
- Kelas `.leave-team-schedule` menampilkan informasi jadwal rekan tim dengan warna notifikasi yang jelas.

```css
.leave-form__attachments {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-team-schedule {
  margin-top: 8px;
  padding: 10px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: 6px;
  font-size: 0.875rem;
}
```

## S9 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui unit test domain untuk mendukung tipe cuti dan lampiran dokumen

Sesuaikan pengujian pembentukan LeaveRequest agar menguji jenis cuti (GW-LV-JENIS) serta lampiran dokumen yang diunggah (LV-011, LV-012, LV-013).

- TestNewRequestCountsDaysInclusive lulus pengujian dengan parameter leaveType dan documents
- Validasi input jenis cuti yang tidak valid mengembalikan error domain yang sesuai

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	docs := []string{"surat_dokter.pdf"}
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", "SAKIT", docs, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.LeaveType != "SAKIT" || len(got.Documents) != 1 {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test application service untuk pengecekan jadwal tim (LV-030)

Tambahkan pengujian bahwa eksekusi Submit atau pengecekan tim pada application service menjalankan pemeriksaan jadwal rekan kerja satu tim (LV-030) tanpa menolak pengajuan.

- Pemeriksaan jadwal tim berjalan saat pengajuan cuti
- Pengajuan cuti tetap sukses (StatusSubmitted) meskipun ada jadwal cuti rekan tim yang bersamaan

```go
func TestSubmitChecksTeamScheduleWithoutRejecting(t *testing.T) {
	store := leavetest.NewStore()
	// store contains conflicting approved leave for peer
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("submission should succeed despite overlapping team schedule, got: %+v", got)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk payload jenis cuti dan dokumen

Sesuaikan payload permintaan POST ke /api/v1/leave-requests dalam handler_test.go agar memuat field jenis cuti (leaveType) dan daftar dokumen pendukung.

- Permintaan POST ke /api/v1/leave-requests berhasil dengan status 201 Created saat menyertakan jenis cuti dan dokumen
- Respon mencakup field data pengajuan yang baru dibuat

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"SAKIT","documents":["doc1.pdf"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	// lanjutkan approve
}
```

## S12 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx

Perbarui unit test form pengajuan cuti frontend dengan pilihan jenis cuti dan upload dokumen

Tambahkan pengujian UI pada LeaveRequestForm untuk pemilihan jenis cuti (GW-LV-JENIS) serta input/unggah dokumen pendukung sesuai tipe cuti yang dipilih.

- Pengujian formulir memverifikasi pemanggilan API dengan field jenis cuti yang dipilih
- Form menampilkan input unggah dokumen yang relevan saat jenis cuti dipilih

```tsx
it("submits leave request with leave type and attached documents", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await userEvent.selectOptions(screen.getByLabelText("Jenis Cuti"), "SAKIT");
  await fill("2026-11-17", "2026-11-19", "Istirahat sakit");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "SAKIT",
    reason: "Istirahat sakit"
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## Risiko

- BPMN tidak mendefinisikan nilai valid lengkap untuk jenis cuti (GW-LV-JENIS), format penyimpanan file/lampiran, atau batasan apakah dokumen lampiran bersifat wajib atau opsional.
- Format penyimpanan dan validasi file dokumen (LV-011, LV-012, LV-013) belum didefinisikan secara eksplisit dalam BPMN.
- Kriteria penentuan 'rekan satu tim' (apakah berdasarkan departemen atau unit kerja tertentu) belum dispesifikasikan dalam diagram proses.
- Format penyimpanan dan batasan ukuran berkas untuk surat dokter, surat keterangan, dan undangan belum dispesifikasikan di BPMN.
- BPMN tidak menjelaskan apakah ketiga dokumen pendukung pada inclusive gateway bersifat wajib atau opsional bagi masing-masing jenis cuti.
- Apakah format dan batasan ukuran/tipe file untuk surat dokter, surat keterangan, dan undangan acara diatur secara ketat oleh sistem atau bebas?
- Apakah hasil pemeriksaan jadwal tim pada LV-030 perlu disimpan ke dalam database log pengajuan atau hanya ditampilkan sebagai respon transient ke UI?
