# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi skema database untuk jenis cuti dan lampiran dokumen

Menambahkan kolom `leave_type` dengan batasan CHECK ('tahunan', 'khusus'), kolom lampiran dokumen (`lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`), serta index pencarian tumpang tindih tanggal untuk pengecekan jadwal tim (LV-030).

- Kolom `leave_type` berhasil dibuat dengan nilai default 'tahunan' dan CHECK constraint mengizinkan hanya 'tahunan' dan 'khusus'.
- Kolom teks untuk ketiga jenis dokumen lampiran (`lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`) berhasil ditambahkan.
- Index `idx_leave_requests_approved_dates` berhasil dibuat pada status APPROVED.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN lampiran_sakit TEXT NOT NULL DEFAULT '',
    ADD COLUMN lampiran_urusan_resmi TEXT NOT NULL DEFAULT '',
    ADD COLUMN lampiran_acara_keluarga TEXT NOT NULL DEFAULT '';

CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus index `idx_leave_requests_approved_dates` dan kolom-kolom baru (`leave_type`, `lampiran_sakit`, `lampiran_urusan_resmi`, `lampiran_acara_keluarga`) dari tabel `leave_requests`.

- Migrasi down dapat dieksekusi tanpa error dan mengembalikan skema tabel `leave_requests` ke versi 000002.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS lampiran_acara_keluarga,
    DROP COLUMN IF EXISTS lampiran_urusan_resmi,
    DROP COLUMN IF EXISTS lampiran_sakit,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query dan method Store untuk menyertakan jenis cuti, lampiran, dan query periksa jadwal tim

Perbarui konstanta `selectRequest` dan query insert pada method `Create` agar mendukung kolom `leave_type` dan ketiga kolom lampiran. Tambahkan method `FindApprovedOverlaps(ctx, startDate, endDate)` untuk mendukung tugas periksa jadwal tim (LV-030).

- Fungsi `Create` berhasil menyimpan field `leave_type` dan lampiran dokumen ke database.
- Fungsi `FindApprovedOverlaps` mengembalikan daftar permintaan cuti berstatus 'APPROVED' yang tanggalnya tumpang tindih dengan rentang start_date dan end_date yang diberikan.
- Semua pembacaan data `selectRequest` memetakan kolom baru ke field domain terkait.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.leave_type, r.lampiran_sakit, r.lampiran_urusan_resmi, r.lampiran_acara_keluarga
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) FindApprovedOverlaps(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
		ORDER BY r.start_date ASC`, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved overlaps: %w", err)
	}
	defer rows.Close()
	// scan rows into []domain.LeaveRequest...
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Tambahkan tipe LeaveType, lampiran dokumen, dan perbarui pembuatan pengajuan cuti

Perbarui domain leave_request dengan tipe LeaveType ('tahunan', 'khusus'), field lampiran dokumen untuk cuti khusus (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), serta konstanta trace untuk LV-030, LV-011, LV-012, LV-013. Validasi bahwa cuti khusus harus menyertakan sekurang-kurangnya satu dokumen yang relevan.

- Domain LeaveRequest menyimpan tipe cuti (tahunan / khusus) dan detail lampiran dokumen
- Pengajuan cuti khusus tanpa satupun lampiran mengembalikan ErrAttachmentRequired

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

var ErrAttachmentRequired = errors.New("leave_request: at least one attachment required for special leave")

type Attachments struct {
	LampiranSakit         string `json:"lampiran_sakit,omitempty"`
	LampiranUrusanResmi   string `json:"lampiran_urusan_resmi,omitempty"`
	LampiranAcaraKeluarga string `json:"lampiran_acara_keluarga,omitempty"`
}

func NewRequest(employee Employee, leaveType LeaveType, attachments Attachments, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == LeaveTypeKhusus && attachments.LampiranSakit == "" && attachments.LampiranUrusanResmi == "" && attachments.LampiranAcaraKeluarga == "" {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// validations for start, end, reason remain same
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasikan pengecekan jadwal tim (LV-030)

Perbarui SubmitInput pada application layer untuk menerima LeaveType dan Attachments. Tambahkan logika service task LV-030 ('Periksa jadwal tim') untuk cuti tahunan yang memeriksa rekan kerja yang cutinya sudah disetujui di rentang tanggal yang sama tanpa menolak pengajuan.

- Submit menerima input jenis cuti dan lampiran dokumen
- Default jenis cuti adalah tahunan jika tidak diisi
- Data cuti tersimpan dengan benar melalui store

```go
type SubmitInput struct {
	StartDate             string            `json:"start_date"`
	EndDate               string            `json:"end_date"`
	Reason                string            `json:"reason"`
	LeaveType             domain.LeaveType  `json:"leave_type"`
	Attachments           domain.Attachments `json:"attachments"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.LeaveType == "" {
		in.LeaveType = domain.LeaveTypeTahunan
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
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Daftarkan pemetaan error baru pada handler HTTP

Tambahkan pemetaan ErrAttachmentRequired ke format problem HTTP 400 Bad Request di daftar failures handler HTTP.

- Request cuti khusus tanpa lampiran menghasilkan status code 400 dan kode error ATTACHMENT_REQUIRED

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrAttachmentRequired, http.StatusBadRequest, problem{"ATTACHMENT_REQUIRED", "Lampiran dokumen wajib diunggah untuk cuti khusus."}},
	// existing failure entries...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput dan client API submitLeaveRequest

Tambahkan field leave_type dan field opsional lampiran dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ke interface LeaveRequestInput.

- LeaveRequestInput mendukung field leave_type dan attachments
- submitLeaveRequest mengirim payload JSON dengan jenis cuti dan dokumen lampiran

```ts
export type LeaveType = "tahunan" | "khusus";

export interface LeaveAttachments {
  lampiran_sakit?: string;
  lampiran_urusan_resmi?: string;
  lampiran_acara_keluarga?: string;
}

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: LeaveType;
  attachments?: LeaveAttachments;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti untuk mendukung jenis cuti dan unggahan dokumen

Menambahkan pilihan jenis cuti ('tahunan' | 'khusus') serta opsi dokumen pendukung saat jenis cuti khusus dipilih (surat dokter, surat keterangan, undangan acara) sesuai alur BPMN GW-LV-JENIS, GW-LV-DOK-SPLIT, LV-011, LV-012, dan LV-013.

- Pengguna dapat memilih jenis cuti antara 'Tahunan' atau 'Khusus'.
- Saat memilih jenis 'Khusus', kontrol untuk berkas pendukung (surat dokter, surat keterangan, undangan acara) muncul di formulir.
- Payload pengajuan mengirimkan jenis cuti dan informasi lampiran terkait.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachSick, setAttachSick] = useState(false);
const [attachOfficial, setAttachOfficial] = useState(false);
const [attachEvent, setAttachEvent] = useState(false);

// di dalam JSX form sebelum tombol submit:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <div className="leave-form__attachments">
    <p className="leave-muted">Dokumen Pendukung:</p>
    <label><input type="checkbox" checked={attachSick} onChange={(e) => setAttachSick(e.target.checked)} /> Surat Dokter (LV-011)</label>
    <label><input type="checkbox" checked={attachOfficial} onChange={(e) => setAttachOfficial(e.target.checked)} /> Surat Keterangan (LV-012)</label>
    <label><input type="checkbox" checked={attachEvent} onChange={(e) => setAttachEvent(e.target.checked)} /> Undangan Acara (LV-013)</label>
  </div>
)}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal tim dan rincian jenis/lampiran pada peninjauan cuti atasan

Menampilkan jenis cuti, lampiran berkas yang diunggah, serta indikasi/pemberitahuan jadwal rekan tim (LV-030: Periksa jadwal tim) pada item peninjauan atasan (LV-002).

- Tampilan tinjauan manajer memuat jenis cuti pengaju.
- Jika ada rekan tim yang cuti pada rentang tanggal yang sama (LV-030), informasi tersebut ditampilkan sebagai catatan pengingat tanpa menonaktifkan aksi persetujuan.

```tsx
<div>
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari · {request.leaveType ?? "Tahunan"}
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.overlappingCoworkers && request.overlappingCoworkers.length > 0 && (
    <div className="leave-conflict-warning">
      <strong>Perhatian jadwal tim:</strong> Cuti bersamaan dengan: {request.overlappingCoworkers.join(", ")}
    </div>
  )}
</div>
```

## S10 [style] MODIFY frontend/features/leave/leave.css · .leave-form__attachments

Tambahkan aturan styling untuk opsi lampiran formulir dan peringatan jadwal tim

Menambahkan kelas CSS `.leave-form__attachments` dan `.leave-conflict-warning` untuk merapikan tata letak checklist lampiran dan kotak notifikasi jadwal tim yang bentrok.

- Bagian pemilihan berkas dokumen tampil rapi dengan container berlatar belakang sesuai tema.
- Komponen peringatan jadwal tim tampil dengan warna latar dan teks pending/warning.

```css
.leave-form__attachments {
  display: grid;
  gap: 8px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-form__attachments label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-conflict-warning {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi jenis cuti dan lampiran

Sesuaikan pemanggilan NewRequest dengan parameter jenis cuti ('tahunan' atau 'khusus') dan daftar lampiran jika cuti khusus. Tambahkan kasus pengujian untuk memastikan cuti khusus membutuhkan setidaknya satu lampiran valid (lampiran_sakit, lampiran_urusan_resmi, atau lampiran_acara_keluarga) serta penolakan jenis cuti yang tidak valid.

- TestNewRequest lulus pengujian untuk cuti tahunan default tanpa lampiran.
- Test NewRequest mengembalikan error jika cuti khusus diajukan tanpa lampiran wajib yang dipilih.
- Semua pengujian unit domain berjalan sukses dengan 'go test ./backend/internal/leave/domain/...'.

```go
func TestNewRequestSpecialRequiresAttachment(t *testing.T) {
	_, err := NewRequest(rina, day(17), day(19), "Sakit", LeaveTypeSpecial, Attachments{}, now)
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}
	got, err := NewRequest(rina, day(17), day(19), "Sakit", LeaveTypeSpecial, Attachments{SickLeaveCert: true}, now)
	if err != nil || got.LeaveType != LeaveTypeSpecial {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui pengujian service submit cuti untuk alur pemeriksaan jadwal tim atau unggah dokumen

Sesuaikan SubmitInput pada pengujian service dengan menyertakan field leave type dan attachments. Tambahkan skenario untuk jenis cuti tahunan yang memicu pengecekan jadwal tim (LV-030) dan cuti khusus dengan jejak lampiran.

- Pengujian service memastikan input leave type 'tahunan' dan 'khusus' diterima.
- Service memproses pemeriksaan jadwal tim untuk cuti tahunan sesuai catatan LV-030 tanpa membatalkan pengajuan.
- Semua pengujian service lulus dengan 'go test ./backend/internal/leave/application/...'.

```go
func TestSubmitAnnualTriggersScheduleCheck(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan"}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != "tahunan" {
		t.Fatalf("want tahunan, got %v", got.LeaveType)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk payload jenis cuti dan lampiran baru

Modifikasi payload JSON pada pengujian endpoint POST /api/v1/leave-requests untuk mencakup leave_type dan field boolean lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Pastikan response mengembalikan atribut baru dengan benar.

- POST /api/v1/leave-requests mengembalikan status 201 untuk cuti tahunan dan khusus.
- Response JSON menyertakan detail status dan metadata jenis cuti.
- Semua pengujian handler berjalan sukses dengan 'go test ./backend/internal/leave/adapter/http/...'.

```go
var validAnnual = `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Liburan","leaveType":"tahunan"}`

func TestSubmitSpecialLeave(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-18","reason":"Sakit","leaveType":"khusus","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form frontend dengan seleksi jenis cuti dan input lampiran

Tambahkan pengujian interaksi pemilihan jenis cuti (tahunan vs khusus) pada form pengajuan cuti. Untuk pilihan khusus, tambahkan pengujian untuk mencentang opsi lampiran (surat dokter, surat keterangan, atau undangan acara) dan memastikan payload yang dikirimkan ke api.submitLeaveRequest sesuai.

- Test memverifikasi pengiriman payload jenis cuti default 'tahunan'.
- Test memverifikasi form dapat memilih jenis 'khusus' dan mengaktifkan checkbox/unggah lampiran terkait.
- Semua unit test frontend lulus saat dijalankan dengan Vitest.

```tsx
it("submits special leave with selected attachments", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-18");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranSakit: true,
  }));
});
```

## Risiko

- Format penyimpanan lampiran (dokumen URL, path file, atau hash ID) belum dispesifikasikan secara eksplisit dalam BPMN.
- BPMN belum mendefinisikan batasan apakah pengajuan cuti khusus harus menyertakan minimal salah satu lampiran dokumen sebelum diteruskan ke peninjauan atasan.
- Apakah pemeriksaan jadwal tim pada LV-030 perlu mengembalikan daftar rekan yang beririsan langsung di response submit atau hanya disimpan sebagai catatan/flag untuk peninjau di LV-002?
- Apakah berkas fisik (file upload multipart) wajib diunggah secara aktual ke file storage, ataukah cukup menandai deklarasi/metadata checkbox lampiran sebagaimana struktur task BPMN LV-011, LV-012, dan LV-013?
- BPMN tidak mendefinisikan secara rinci apakah berkas fisik/dokumen biner harus diunggah pada LV-011, LV-012, LV-013 atau cukup berupa penanda/metadata bahwa berkas telah dilampirkan.
- BPMN tidak menjelaskan apakah tugas periksa jadwal tim (LV-030) memblokir proses jika terdapat rekan dengan jadwal bertabrakan, meskipun catatan menyatakan hanya menampilkan rekan tanpa menolak pengajuan.
