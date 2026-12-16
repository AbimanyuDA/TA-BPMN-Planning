# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk field cuti mendadak pada tabel leave_requests

Menambahkan kolom urgent_reason (TEXT) dan backup_employee_id (TEXT, referensi ke tabel employees) pada tabel leave_requests. Menambahkan constraint CHECK untuk memastikan urgent_reason maksimal 300 karakter jika diisi, serta backup_employee_id tidak boleh sama dengan employee_id pemohon (sesuai aturan LV-024).

- Migrasi 000003_urgent_leave.up.sql dapat dijalankan tanpa error pada skema yang ada.
- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan pada tabel leave_requests.
- Upaya memasukkan backup_employee_id yang sama dengan employee_id ditolak oleh constraint check_backup_not_requester.
- Upaya memasukkan urgent_reason lebih dari 300 karakter ditolak oleh constraint check_urgent_reason_len.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_urgent_reason_len CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk field cuti mendadak pada tabel leave_requests

Menghapus kolom urgent_reason dan backup_employee_id beserta constraint terkait dari tabel leave_requests saat rollback migrasi.

- Migrasi down dapat dijalankan dan mengembalikan skema leave_requests seperti semula sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_len,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan Create method pada Store postgres

Perbarui konstanta selectRequest dan fungsi Create pada Store postgres untuk menyertakan urgent_reason dan backup_employee_id (dengan penanganan COALESCE/NULL). Sesuaikan pembacaan baris hasil query pada Scan dan parameter penyisipan query INSERT.

- Query Create menyimpan urgent_reason dan backup_employee_id dengan benar ke PostgreSQL.
- Jika backup_employee_id kosong (bukan cuti mendadak), nilai yang tersimpan di kolom database adalah NULL.
- selectRequest memuat kolom urgent_reason dan backup_employee_id dan tidak menimbulkan error scan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model dan validasi pengajuan cuti mendadak

Perbarui struct LeaveRequest dengan field UrgentReason dan BackupEmployeeID. Tambahkan error sentinel baru: ErrUrgentReasonRequired, ErrUrgentReasonTooLong, dan ErrBackupEmployeeInvalid. Perbarui NewRequest (atau buat NewRequestWithUrgent) untuk memeriksa apakah cuti mendadak (GW-LV-MENDADAK: tanggal mulai kurang dari 3 hari setelah tanggal pengajuan s.Now()). Jika mendadak, validasi bahwa urgent_reason terisi (LV-023), panjang karakter maksimal 300, serta backup_employee_id wajib diisi dan bukan ID pemohon (LV-024).

- NewRequest menolak jika tanggal mulai kurang dari 3 hari setelah pengajuan dan urgentReason kosong dengan ErrUrgentReasonRequired
- NewRequest menolak jika panjang urgentReason > 300 karakter dengan ErrUrgentReasonTooLong
- NewRequest menolak jika backupID sama dengan employee.ID atau kosong saat cuti mendadak dengan ErrBackupEmployeeInvalid
- NewRequest berhasil jika cuti bukan mendadak atau cuti mendadak telah memenuhi persyaratan

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupEmployeeInvalid = errors.New("backup employee cannot be requester")
)

const MaxUrgentReasonLength = 300

type LeaveRequest struct {
	// ... existing fields ...
	UrgentReason     string
	BackupEmployeeID string
}

func NewRequest(employee Employee, start, end time.Time, reason string, urgentReason, backupID string, now time.Time) (LeaveRequest, error) {
	// validasi dasar sebelumnya
	// Cuti mendadak: start date < now + 3 hari (72 jam / truncate date)
	isUrgent := start.Before(now.Truncate(24*time.Hour).AddDate(0, 0, 3))
	if isUrgent {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urb)) > MaxUrgentReasonLength {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		if backupID == "" || backupID == employee.ID {
			return LeaveRequest{}, ErrBackupEmployeeInvalid
		}
	}
	// assign UrgentReason dan BackupEmployeeID
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput. Jika cuti terdeteksi mendadak dan backup_employee_id diberikan, pastikan karyawan cadangan tersebut valid (ada di sistem) sebelum memanggil domain.NewRequest atau s.Store.Create. Teruskan field tambahan ke domain constructor.

- Service.Submit mem-parsing field UrgentReason dan BackupEmployeeID dari SubmitInput
- Error domain dari validasi cuti mendadak diteruskan kembali sebagai error dari Service.Submit
- Request yang valid tersimpan melalui Store.Create dengan atribut urgent_reason dan backup_employee_id

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP error code

Perbarui fungsi fail() pada handler HTTP agar memetakan ErrUrgentReasonRequired, ErrUrgentReasonTooLong, dan ErrBackupEmployeeInvalid ke status http.StatusBadRequest (400) dengan kode error atau pesan yang sesuai.

- Permintaan submit cuti yang gagal karena validasi cuti mendadak mengembalikan HTTP status 400 Bad Request

```go
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupEmployeeInvalid):
	respondError(w, http.StatusBadRequest, err.Error())
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui type LeaveRequest dan LeaveRequestInput pada client API

Tambahkan field opsional/kondisional urgent_reason?: string dan backup_employee_id?: string ke interface LeaveRequestInput dan LeaveRequest pada frontend/lib/api.ts.

- TypeScript build berhasil tanpa type error pada saat mengirimkan urgent_reason dan backup_employee_id
- Fungsi submitLeaveRequest dapat menerima objek input dengan urgent_reason dan backup_employee_id

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  urgent_reason?: string;
  backup_employee_id?: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  urgent_reason?: string;
  backup_employee_id?: string;
  created_at: string;
  decided_at?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar rekan kerja (employees) ke LeaveRequestForm

Perbarui pemanggilan LeaveRequestForm di dalam LeaveWorkspace dengan mengoper props employees={employees} agar form pengajuan cuti dapat menampilkan daftar rekan cadangan (backup employee) selain pemohon saat cuti mendadak.

- Komponen LeaveRequestForm menerima prop employees dari state employees pada LeaveWorkspace
- Form dapat mengakses daftar seluruh karyawan untuk dropdown rekan cadangan

```tsx
<LeaveRequestForm actorId={actor.id} employees={employees} onSubmitted={reload} />
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan field alasan cuti mendadak dan pemilihan rekan cadangan

Perbarui LeaveRequestFormProps untuk menerima employees: Employee[]. Hitung apakah tanggal mulai kurang dari 3 hari kalender setelah hari ini (GW-LV-MENDADAK). Jika cuti tergolong mendadak, tampilkan input alasan mendadak (LV-023: wajib, maksimal 300 karakter) dan dropdown rekan cadangan (LV-024: wajib diisi karyawan lain, filter agar actorId tidak muncul sebagai opsi). Sertakan urgent_reason dan backup_employee_id saat memanggil submitLeaveRequest.

- Jika startDate berjarak < 3 hari dari hari ini, input alasan mendadak dan dropdown rekan cadangan muncul
- Input alasan mendadak memiliki batas maxLength 300 karakter dan validasi wajib diisi
- Dropdown rekan cadangan mengecualikan pemohon cuti (actorId)
- Data urgent_reason dan backup_employee_id terkirim ke submitLeaveRequest ketika cuti mendadak

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const isUrgent = useMemo(() => {
    if (!startDate) return false;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const start = new Date(startDate + "T00:00:00Z");
    const diffDays = (start.getTime() - today.getTime()) / (1000 * 60 * 60 * 24);
    return diffDays < 3;
  }, [startDate]);

  const availableBackups = employees.filter((e) => e.id !== actorId);
  // submit validasi: jika isUrgent, pastikan urgentReason terisi (<= 300 char) dan backupEmployeeId dipilih
  // kirim { startDate, endDate, reason, urgent_reason: isUrgent ? urgentReason : undefined, backup_employee_id: isUrgent ? backupEmployeeId : undefined }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel persetujuan

Perbarui ReviewItem agar menampilkan urgent_reason dan backup_employee_id jika ada pada permintaan cuti yang sedang ditinjau oleh atasan.

- Item ulasan menampilkan urgent_reason jika permintaan cuti merupakan cuti mendadak
- Item ulasan menampilkan informasi rekan cadangan jika tersedia

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.urgent_reason && (
    <div className="leave-urgent-box">
      <p><strong>Cuti Mendadak:</strong> {request.urgent_reason}</p>
      {request.backup_employee_id && <p><strong>Rekan Cadangan ID:</strong> {request.backup_employee_id}</p>}
    </div>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk penanda dan form cuti mendadak

Tambahkan selector kelas CSS .leave-form__urgent dan .leave-urgent-box pada leave.css untuk membungkus field khusus cuti mendadak serta memberi penanda visual yang jelas di form dan panel ulasan.

- Kelas .leave-form__urgent memberikan jarak dan highlight batas untuk isian cuti mendadak
- Kelas .leave-urgent-box memiliki kontras visual sesuai palet pending pada globals.css

```css
.leave-form__urgent {
  display: grid;
  gap: 12px;
  padding: 12px;
  border-radius: var(--radius);
  border: 1px dashed var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-urgent-box {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi pengajuan cuti biasa dan cuti mendadak

Perbarui pemanggilan `NewRequest` pada pengujian yang sudah ada agar mencakup argumen `urgentReason` dan `backupID`. Tambahkan pengujian kasus uji cuti mendadak (GW-LV-MENDADAK: tanggal mulai < `now + 3 hari`): verifikasi penolakan jika alasan mendadak kosong (`ErrUrgentReasonRequired`), melebihi 300 karakter (`ErrUrgentReasonTooLong`), rekan cadangan kosong atau sama dengan ID pemohon (`ErrBackupEmployeeInvalid`). Uji pula keberhasilan pembuatan pengajuan cuti mendadak dengan data yang valid.

- Seluruh test suite `leave_request_test.go` berhasil dikompilasi dengan signature `NewRequest` baru.
- `NewRequest` menolak cuti mendadak tanpa `urgentReason` dengan `ErrUrgentReasonRequired`.
- `NewRequest` menolak cuti mendadak dengan `urgentReason` > 300 karakter dengan `ErrUrgentReasonTooLong`.
- `NewRequest` menolak cuti mendadak dengan `backupEmployeeID` kosong atau sama dengan ID pemohon dengan `ErrBackupEmployeeInvalid`.
- `NewRequest` berhasil membuat `LeaveRequest` ketika parameter cuti mendadak valid.

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	urb := strings.Repeat("a", 301)
	cases := []struct {
		name   string
		start  time.Time
		urb    string
		backup string
		want   error
	}{
		{"urgent missing reason", day(1), " ", "e-dimas", ErrUrgentReasonRequired},
		{"urgent reason too long", day(1), urb, "e-dimas", ErrUrgentReasonTooLong},
		{"urgent missing backup", day(1), "Perlu segera", "", ErrBackupEmployeeInvalid},
		{"urgent backup is requester", day(1), "Perlu segera", rina.ID, ErrBackupEmployeeInvalid},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, c.start, c.start, "Izin", c.urb, c.backup, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
	// Kasus sukses cuti mendadak
	got, err := NewRequest(rina, day(1), day(1), "Izin", "Ada keperluan mendesak", "e-dimas", now)
	if err != nil || got.UrgentReason != "Ada keperluan mendesak" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected result: %+v, err: %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeave

Perbarui unit test service untuk pengajuan cuti mendadak

Perbarui pemanggilan `Submit` yang sudah ada agar menyertakan `UrgentReason` dan `BackupEmployeeID` pada `SubmitInput` bila diperlukan. Tambahkan test case `TestSubmitUrgentLeave` untuk menguji alur pengajuan cuti mendadak ketika tanggal mulai kurang dari 3 hari dari `s.Now()`: verifikasi bahwa pengajuan dengan alasan mendadak dan rekan cadangan valid tersimpan dengan benar di store beserta trace `domain.TraceSubmit`.

- Test `TestSubmitStoresTheRequestWithItsTrace` dan `TestSubmitRejectsBadDates` tetap lulus.
- `TestSubmitUrgentLeave` memverifikasi bahwa `SubmitInput` cuti mendadak berhasil diproses dan disimpan dengan trace yang sesuai.

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// now di test service adalah 2026-11-10, ajukan cuti untuk 2026-11-11 (< 3 hari)
	in := SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-11",
		Reason:           "Keluarga sakit",
		UrgentReason:     "Harus mendampingi di RS",
		BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	if got.UrgentReason != in.UrgentReason || got.BackupEmployeeID != in.BackupEmployeeID {
		t.Fatalf("expected urgent fields saved, got: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one trace submit event, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveValidation

Perbarui integrasi test HTTP handler untuk pengajuan cuti mendadak

Perbarui payload pengujian submit yang sudah ada jika diperlukan, dan tambahkan skenario pengujian endpoint `POST /api/v1/leave-requests`: verifikasi bahwa payload cuti mendadak yang tidak memiliki `urgent_reason` atau `backup_employee_id` menghasilkan response HTTP 400 Bad Request, sedangkan payload cuti mendadak yang lengkap dan valid menghasilkan HTTP 201 Created.

- Request cuti mendadak yang melanggar aturan validasi menerima status code 400 Bad Request.
- Request cuti mendadak yang valid menerima status code 201 Created dan mengembalikan data pengajuan cuti.

```go
func TestSubmitUrgentLeaveValidation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti mendadak tanpa alasan mendadak (now default leavetest: 2026-11-10, start: 2026-11-11)
	badPayload := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x","urgent_reason":"","backup_employee_id":"e-dimas"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request, got %d", code)
	}

	// Cuti mendadak valid
	goodPayload := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x","urgent_reason":"Mendesak","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", goodPayload)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui test integrasi database postgres untuk menyimpan dan memuat kolom cuti mendadak

Perbarui `TestCreateDecideAndTrace` atau tambahkan assertion test postgres untuk memverifikasi penyimpanan pengajuan cuti mendadak. Pastikan kolom `urgent_reason` dan `backup_employee_id` tersimpan ke database postgres melalui query `INSERT` dan dapat dibaca kembali melalui `store.Request` atau `store.Requests` dengan nilai yang sama.

- `TestCreateDecideAndTrace` tetap lulus dengan migrasi skema terbaru.
- `TestStoreCreateUrgentLeave` memverifikasi persistensi dan pembacaan `urgent_reason` dan `backup_employee_id` dari PostgreSQL.

```go
func TestStoreCreateUrgentLeave(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, err := domain.NewRequest(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), "Izin", "Keperluan darurat keluarga", "e-dimas", now)
	if err != nil {
		t.Fatalf("new request: %v", err)
	}
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.UrgentReason != "Keperluan darurat keluarga" || loaded.BackupEmployeeID != "e-dimas" {
		t.Fatalf("loaded urgent leave mismatch: %+v", loaded)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui pengujian komponen LeaveRequestForm untuk alur cuti mendadak

Perbarui pemanggilan `LeaveRequestForm` dengan menyediakan prop `employees`. Tambahkan pengujian bahwa ketika tanggal mulai yang dipilih berjarak kurang dari 3 hari dari hari ini (cuti mendadak): form menampilkan input alasan cuti mendadak dan dropdown rekan cadangan yang tidak memasukkan pemohon. Verifikasi bahwa form menolak submit jika alasan mendadak belum diisi atau rekan cadangan belum dipilih, serta mengirimkan data `urgent_reason` dan `backup_employee_id` ke `submitLeaveRequest` ketika diisi dengan benar.

- Seluruh pengujian unit `LeaveRequestForm` yang sudah ada tetap lulus setelah ditambahkan prop `employees`.
- Input alasan mendadak dan dropdown rekan cadangan muncul jika tanggal mulai < 3 hari dari hari ini.
- Dropdown rekan cadangan mengecualikan pemohon (`actorId`).
- Pemanggilan `submitLeaveRequest` menyertakan `urgent_reason` dan `backup_employee_id` pada pengajuan cuti mendadak.

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("shows urgent fields and submits them when start date is within 3 days", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();

  // Tanggal hari ini atau besok (< 3 hari)
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const dateStr = tomorrow.toISOString().slice(0, 10);

  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={onSubmitted} />);
  await user.type(screen.getByLabelText("Mulai"), dateStr);
  await user.type(screen.getByLabelText("Selesai"), dateStr);
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");

  expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
  const backupSelect = screen.getByLabelText(/Rekan Cadangan/i);
  expect(backupSelect).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: /Rina/i })).not.toBeInTheDocument();

  await user.type(screen.getByLabelText(/Alasan Cuti Mendadak/i), "Keluarga sakit");
  await user.selectOptions(backupSelect, "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgent_reason: "Keluarga sakit",
    backup_employee_id: "e-dimas",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe("LeaveReviewPanel")

Perbarui unit test LeaveReviewPanel untuk memverifikasi penampilan detail cuti mendadak

Tambahkan pengujian pada `LeaveReviewPanel` untuk memverifikasi bahwa jika permintaan cuti memiliki `urgent_reason` dan `backup_employee_id`, panel ulasan menampilkan penanda cuti mendadak, teks alasan mendadak, serta ID atau info rekan cadangan kepada peninjau.

- `LeaveReviewPanel` menampilkan informasi alasan cuti mendadak dan rekan cadangan bila properti tersebut tersedia pada request.
- Pengujian persetujuan dan penolakan yang sudah ada tetap lulus.

```tsx
it("displays urgent leave details when request has urgent_reason", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    id: "r-urgent",
    urgent_reason: "Mendampingi keluarga di rumah sakit",
    backup_employee_id: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Cuti Mendadak:/i)).toBeInTheDocument();
  expect(screen.getByText(/Mendampingi keluarga di rumah sakit/i)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/i)).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan apakah cuti mendadak memiliki status khusus (misal: 'PENDING_URGENT_REVIEW') atau tetap berstatus 'SUBMITTED'; diputuskan status tetap mengikuti aturan yang ada ('SUBMITTED').
- BPMN tidak mendefinisikan apakah rekan cadangan (backup_employee_id) harus memberikan konfirmasi persetujuan sebelum cuti diproses oleh manajer atau tidak.
- Definisi 'kurang dari 3 hari' pada BPMN perlu dipastikan perhitungannya: apakah berbasis kalender tanggal (contoh: pengajuan 1 Mei, mulai sebelum 4 Mei) atau selisih persis 72 jam.
- Perlu konfirmasi apakah rekan cadangan harus memiliki departemen atau divisi yang sama dengan pemohon, karena BPMN hanya mensyaratkan 'bukan pemohon'.
- Perbedaan zona waktu lokal browser dengan UTC server saat menghitung selisih 3 hari untuk penentuan cuti mendadak di client vs backend domain model
- Perhitungan selisih hari (< 3 hari) di frontend menggunakan zona waktu lokal browser sedangkan di backend menggunakan tanggal referensi `s.Now().Truncate(24*time.Hour)`, yang berpotensi menghasilkan perbedaan interpretasi bila pengajuan dilakukan di dekat pergantian hari (midnight).
