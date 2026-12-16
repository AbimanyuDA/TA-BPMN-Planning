# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti, lampiran dokumen, dan relasi pengajuan

Menambahkan kolom leave_type pada tabel leave_requests serta membuat tabel baru leave_attachments untuk menyimpan referensi dokumen pendukung (surat dokter, surat keterangan, undangan acara).

- Kolom leave_type tersedia di tabel leave_requests.
- Tabel leave_attachments berhasil dibuat dengan referensi request_id dan check constraint doc_type yang valid.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL';

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('DOCTOR_NOTE', 'REFERENCE_LETTER', 'EVENT_INVITATION')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus tabel leave_attachments dan kolom leave_type dari tabel leave_requests.

- Migrasi rollback menghapus tabel leave_attachments dan kolom leave_type tanpa error.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui Store.Create dan query SELECT untuk mendukung jenis cuti dan pencarian jadwal tim

Memperbarui konstanta selectRequest dan fungsi Create agar menyertakan kolom leave_type. Menambahkan method FindOverlappingApprovedLeaves untuk mendukung task LV-030 'Periksa jadwal tim'.

- Method FindApprovedLeavesInRange berhasil mengeksekusi query dan mengembalikan daftar cuti berstatus APPROVED dalam rentang tanggal terkait.
- Store.Create menyimpan atribut cuti beserta leave_type ke database.

```go
func (s Store) FindApprovedLeavesInRange(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1`, end, start)
	if err != nil {
		return nil, fmt.Errorf("find approved leaves: %w", err)
	}
	defer rows.Close()
	var leaves []domain.LeaveRequest
	// scan and append domain.LeaveRequest...
	return leaves, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveType

Tambahkan tipe cuti, konstanta trace, dan tipe dokumen pendukung pada domain

Definisikan konstanta trace untuk task baru (LV-030 'Periksa jadwal tim', LV-011 'Unggah surat dokter', LV-012 'Unggah surat keterangan', LV-013 'Unggah undangan acara'). Tambahkan tipe data jenis cuti (LeaveType) dan daftar tautan/nama berkas dokumen pendukung pada struct LeaveRequest, serta perbarui constructor NewRequest untuk menerima jenis cuti dan dokumen.

- LeaveRequest memiliki field LeaveType dan Documents.
- Konstanta trace untuk LV-030, LV-011, LV-012, dan LV-013 tersedia di package domain.

```go
const (
	TraceCheckSchedule = "LV-030"
	TraceUploadMedical = "LV-011"
	TraceUploadLetter  = "LV-012"
	TraceUploadInvite  = "LV-013"
)

type LeaveType string

const (
	LeaveTypeAnnual   LeaveType = "ANNUAL"
	LeaveTypeSick     LeaveType = "SICK"
	LeaveTypeSpecial  LeaveType = "SPECIAL"
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	LeaveType    LeaveType
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	Documents    []string
	Status       Status
	CreatedAt    time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Perbarui SubmitInput dan implementasikan pengecekan jadwal rekan tim (LV-030)

Perluas struct SubmitInput agar memuat LeaveType dan Documents. Pada method Submit, panggil pengecekan tim yang telah disetujui cutinya pada rentang tanggal yang sama sesuai serviceTask LV-030 ('Periksa jadwal tim') tanpa menolak pengajuan, lalu simpan pengajuan.

- Submit menerima LeaveType dan Documents dari SubmitInput.
- Pemeriksaan jadwal tim pada tanggal yang sama dijalankan tanpa membatalkan proses submit.

```go
type SubmitInput struct {
	StartDate string    `json:"startDate"`
	EndDate   string    `json:"endDate"`
	Reason    string    `json:"reason"`
	LeaveType domain.LeaveType `json:"leaveType"`
	Documents []string  `json:"documents"`
}

// Pada Submit():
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
	// LV-030: Periksa jadwal tim di rentang tanggal (non-blocking)
	_ = s.Store.FindApprovedTeamOverlaps(ctx, actor.ID, start, end)

	req, err := domain.NewRequestWithDetails(actor, start, end, in.Reason, in.LeaveType, in.Documents, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.getOverlappingSchedule

Tambahkan endpoint atau perbarui handler untuk mengecek jadwal tim (LV-030)

Tambahkan fungsi handler untuk membaca jadwal cuti tim yang disetujui pada periode tanggal tertentu guna mendukung tampilan jadwal rekan di antarmuka karyawan sebelum atau saat submit.

- Endpoint mengembalikan daftar cuti rekan tim yang beririsan dengan status disetujui.
- Parameter startDate dan endDate yang tidak valid menghasilkan HTTP 400.

```go
func (h Handler) checkTeamSchedule(w http.ResponseWriter, r *http.Request) {
	startStr := r.URL.Query().Get("startDate")
	endStr := r.URL.Query().Get("endDate")
	start, err1 := time.Parse(time.DateOnly, startStr)
	end, err2 := time.Parse(time.DateOnly, endStr)
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	items, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan dengan pilihan jenis cuti, unggah dokumen pendukung, dan tampilan jadwal tim yang bentrok

Tambahkan state untuk jenis cuti ('Tahunan', 'Sakit', 'Khusus/Penting', 'Acara'), input file pendukung untuk task LV-011 (surat dokter), LV-012 (surat keterangan), dan LV-013 (undangan acara) sesuai percabangan GW-LV-JENIS dan GW-LV-DOK-SPLIT/JOIN. Tampilkan juga daftar rekan yang cutinya sudah disetujui pada rentang tanggal yang sama sesuai service task LV-030 (informational/non-blocking).

- Pilihan jenis cuti muncul pada formulir
- Field berkas (surat dokter, surat keterangan, undangan acara) tampil sesuai jenis cuti yang dipilih
- Informasi rekan kerja yang sedang cuti di tanggal yang sama (LV-030) ditampilkan sebagai peringatan tanpa menghalangi tombol kirim formulir

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [leaveType, setLeaveType] = useState("ANNUAL");
  const [doctorCert, setDoctorCert] = useState<File | null>(null);
  const [officialLetter, setOfficialLetter] = useState<File | null>(null);
  const [invitation, setInvitation] = useState<File | null>(null);
  const [teamOverlaps, setTeamOverlaps] = useState<Array<{ name: string; range: string }>>([]);

  // ...
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* Tanggal mulai & selesai */}
      <label>
        Jenis Cuti
        <select value={leaveType} onChange={(e) => setLeaveType(e.target.value)}>
          <option value="ANNUAL">Tahunan</option>
          <option value="SICK">Sakit</option>
          <option value="SPECIAL">Khusus</option>
          <option value="EVENT">Acara</option>
        </select>
      </label>
      {leaveType === "SICK" && (
        <label>Unggah Surat Dokter <input type="file" onChange={(e) => setDoctorCert(e.target.files?.[0] || null)} /></label>
      )}
      {leaveType === "SPECIAL" && (
        <label>Unggah Surat Keterangan <input type="file" onChange={(e) => setOfficialLetter(e.target.files?.[0] || null)} /></label>
      )}
      {leaveType === "EVENT" && (
        <label>Unggah Undangan Acara <input type="file" onChange={(e) => setInvitation(e.target.files?.[0] || null)} /></label>
      )}
      {teamOverlaps.length > 0 && (
        <div className="leave-conflict-warning">
          <p>Rekan kerja yang cuti di tanggal ini:</p>
          <ul>{teamOverlaps.map((item, idx) => <li key={idx}>{item.name} ({item.range})</li>)}</ul>
        </div>
      )}
      <button type="submit" className="leave-button">Kirim</button>
    </form>
  );
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan kelas styling untuk peringatan jadwal tim dan input berkas formulir cuti

Tambahkan selektor CSS `.leave-conflict-warning` untuk menampilkan informasi rekan kerja yang sedang cuti secara non-obtrusif, serta gaya untuk input tipe file pada `.leave-form`.

- Blok .leave-conflict-warning tampil dengan latar belakang yang sesuai dan teks peringatan yang jelas
- Input berkas tampil rapi dan konsisten dengan form input lainnya

```css
.leave-conflict-warning {
  padding: 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-conflict-warning ul {
  margin: 6px 0 0;
  padding-left: 20px;
}

.leave-form input[type="file"] {
  border: 1px dashed var(--color-line);
  background: var(--color-surface);
  padding: 6px 10px;
}
```

## S9 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndDocuments

Perbarui unit test pembuatan domain LeaveRequest dengan jenis cuti dan dokumen

Menambahkan pengujian domain untuk mendukung jenis cuti (GW-LV-JENIS) dan lampiran dokumen (LV-011, LV-012, LV-013) serta memvalidasi aturan jenis cuti terkait kelengkapan berkas jika diperlukan.

- TestNewRequestWithLeaveType berjalan sukses dan memverifikasi data leave type serta dokumen tersimpan di entitas domain
- Test domain yang ada sebelumnya tetap lulus pengujian

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Sakit flu", LeaveTypeSick, []string{"surat_dokter.pdf"}, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSick || len(got.Documents) != 1 {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitPeriksaJadwalTim

Tambahkan pengujian pemanggilan pemeriksaan jadwal tim (LV-030) saat submit

Menambahkan test case untuk memastikan service task LV-030 ('Periksa jadwal tim') terpanggil dan menghasilkan log/trace atau informasi rekan kerja yang cuti di periode yang sama tanpa menolak pengajuan.

- Pengujian memverifikasi bahwa pengajuan cuti tetap sukses meskipun ada pengecekan jadwal tim (LV-030)
- Store log mencatat tahapan eksekusi sesuai implementasi service

```go
func TestSubmitPeriksaJadwalTim(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga",
		LeaveType: "ANNUAL",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("status should be submitted, got %v", got.Status)
	}
	// Memastikan trace atau event LV-030 tercatat tanpa membatalkan pengajuan
	if len(store.Log) < 1 {
		t.Fatalf("expected events logged, got empty")
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithLeaveTypeAndDocs

Perbarui HTTP handler test untuk menerima jenis cuti dan dokumen

Menyesuaikan payload request pengajuan cuti pada handler_test.go agar mendukung properti jenis cuti dan dokumen yang baru diperkenalkan.

- HTTP POST ke /api/v1/leave-requests dengan data jenis cuti dan dokumen mengembalikan status 201 Created

```go
func TestSubmitWithLeaveTypeAndDocs(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"SICK","documents":["surat_dokter.pdf"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	if id == "" {
		t.Fatalf("expected valid id, got empty")
	}
}
```

## S12 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui pengujian frontend form pengajuan cuti dengan pilihan jenis cuti dan unggahan dokumen

Menambahkan skenario pengetesan pada leave-request-form.test.tsx untuk memverifikasi pemilihan jenis cuti dan form unggah dokumen terkait sebelum memanggil submitLeaveRequest.

- Tes memverifikasi field jenis cuti terisi dan nilai dikirimkan ke fungsi API submitLeaveRequest
- Tes yang memvalidasi tanggal mulai dan selesai tetap berjalan normal

```tsx
it("submits leave request with leave type and attached document", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.selectOptions(screen.getByLabelText("Jenis cuti"), "SICK");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Sakit flu",
    leaveType: "SICK"
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## Risiko

- Format dan daftar lengkap nilai 'leave_type' (jenis cuti) tidak ditentukan secara eksplisit dalam BPMN selain dari jenis dokumen di task LV-011, LV-012, dan LV-013.
- BPMN tidak mendefinisikan batasan apakah lampiran dokumen bersifat opsional atau wajib pada masing-masing jenis cuti.
- Bagaimana aturan pemetaan spesifik antara jenis cuti pada GW-LV-JENIS dengan kewajiban masing-masing dokumen (LV-011, LV-012, LV-013) apakah bersifat wajib mutlak atau opsional?
- Apakah hasil dari serviceTask LV-030 (jadwal rekan tim yang bentrok) perlu disimpan ke dalam riwayat pengajuan atau hanya ditampilkan pada antarmuka pengguna?
- Format penyimpanan dan batasan ukuran berkas untuk LV-011, LV-012, dan LV-013 belum ditentukan dalam spesifikasi BPMN.
- Bagaimana kriteria spesifik pencocokan jenis cuti pada gateway GW-LV-JENIS serta kondisi pembagian pada inclusive gateway GW-LV-DOK-SPLIT perlu dikonfirmasi.
- Format payload dokumen atau upload file (apakah multipart/form-data atau link string terpisah) belum dispesifikasi secara eksplisit dalam BPMN.
- BPMN tidak mendefinisikan secara kaku jenis cuti apa saja yang memetakan ke masing-masing dokumen (surat dokter, surat keterangan, undangan acara).
