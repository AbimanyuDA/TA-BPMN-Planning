# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk mendukung cuti mendadak

Menambahkan kolom `urgent_reason` (alasan cuti mendadak, maksimal 300 karakter) dan `backup_employee_id` (rekan cadangan, referensi ke tabel `employees`) ke tabel `leave_requests`. Menambahkan constraint bahwa rekan cadangan tidak boleh sama dengan pemohon cuti (`CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id)`).

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan pada database postgres.
- Kolom urgent_reason dan backup_employee_id tersedia pada tabel leave_requests.
- Constraint panjang urgent_reason maksimal 300 karakter dan backup_employee_id <> employee_id berhasil ditegakkan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '' CHECK (char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk perubahan cuti mendadak

Menghapus kolom `urgent_reason`, `backup_employee_id`, serta constraint `check_backup_not_requester` dari tabel `leave_requests`.

- Migrasi 000003_urgent_leave.down.sql berhasil di-rollback tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemindaian data leave_requests di Postgres store

Perbarui konstanta `selectRequest` dan fungsi `Create` (serta pemindaian data pada baris kueri terkait di `store.go`) agar menyertakan kolom `urgent_reason` dan `backup_employee_id` (ditambah join atau nama cadangan jika diperlukan).

- Store.Create menyimpan nilai urgent_reason dan backup_employee_id ke dalam database.
- Store membaca kembali urgent_reason dan backup_employee_id saat mengambil daftar atau detail leave request.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan validasi NewRequest untuk cuti mendadak

Tambahkan konstanta batas dan pesan error baru terkait cuti mendadak: MaxUrgentReasonLength (300), ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupSelf. Tambahkan field UrgentReason dan BackupEmployeeID (serta BackupEmployeeName jika perlu) pada struct LeaveRequest. Perbarui fungsi NewRequest (atau buat helper pendukung validasi cuti mendadak) yang mendeteksi kondisi cuti mendadak: start date < now + 3 hari kalender. Jika mendadak, validasi bahwa urgentReason tidak kosong dan <= 300 karakter (LV-023), serta backupEmployeeID tidak kosong dan bukan ID pemohon (LV-024).

- Fungsi pendeteksi cuti mendadak mengembalikan true jika startDate < submissionDate + 3 hari.
- Error ErrUrgentReasonRequired dikembalikan jika cuti mendadak namun alasan mendadak kosong.
- Error ErrUrgentReasonTooLong dikembalikan jika panjang alasan mendadak melebihi 300 karakter.
- Error ErrBackupRequired dikembalikan jika backup employee kosong pada cuti mendadak.
- Error ErrBackupSelf dikembalikan jika backup employee sama dengan ID pemohon.

```go
var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired       = errors.New("rekan cadangan wajib dipilih untuk cuti mendadak")
	ErrBackupSelf           = errors.New("rekan cadangan tidak boleh diri sendiri")
)

const MaxUrgentReasonLength = 300

type LeaveRequest struct {
	// ... existing fields ...
	UrgentReason       string    `json:"urgentReason"`
	BackupEmployeeID   string    `json:"backupEmployeeId,omitempty"`
	BackupEmployeeName string    `json:"backupEmployeeName,omitempty"`
}

func IsUrgent(start, now time.Time) bool {
	startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, start.Location())
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	return startDate.Sub(nowDate) < 3*24*time.Hour
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan Service.Submit untuk memproses data cuti mendadak

Perbarui struct SubmitInput dengan menambahkan field `UrgentReason string` dan `BackupEmployeeID string`. Pada method `Service.Submit`, operkan field tersebut ke fungsi validasi pembuatan request domain. Lakukan pengecekan keberadaan rekan cadangan jika cuti dinyatakan mendadak melalui repository karyawan/store.

- SubmitInput dapat menerima UrgentReason dan BackupEmployeeID.
- Service.Submit memvalidasi cuti mendadak dan menolak dengan error yang sesuai jika input tidak valid.
- Service.Submit memanggil s.Store.Create dengan field cuti mendadak yang terisi.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgentReason,omitempty"`
	BackupEmployeeID string `json:"backupEmployeeId,omitempty"`
}

// Pada Service.Submit:
// ... validasi tanggal ...
// req, err := domain.NewRequestWithUrgent(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
// if err != nil { return domain.LeaveRequest{}, err }
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP response pada handler fail

Perbarui fungsi `fail` pada handler HTTP untuk memetakan domain error baru (`domain.ErrUrgentReasonRequired`, `domain.ErrUrgentReasonTooLong`, `domain.ErrBackupRequired`, `domain.ErrBackupSelf`) ke status `http.StatusBadRequest` (400) atau `http.StatusUnprocessableEntity` (422) dengan kode problem JSON yang sesuai.

- Request submit dengan error cuti mendadak menghasilkan status HTTP 400 Bad Request.
- Body JSON memuat pesan kesalahan yang sesuai dengan domain error.

```go
case errors.Is(err, domain.ErrUrgentReasonRequired),
     errors.Is(err, domain.ErrUrgentReasonTooLong),
     errors.Is(err, domain.ErrBackupRequired),
     errors.Is(err, domain.ErrBackupSelf):
	respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", err.Error()})
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequest dan LeaveRequestInput pada frontend api client

Perbarui interface `LeaveRequestInput` dan `LeaveRequest` di `frontend/lib/api.ts` agar menyertakan properti opsional `urgentReason?: string` dan `backupEmployeeId?: string` (serta `backupEmployeeName?: string` pada `LeaveRequest`).

- Tipe LeaveRequestInput dan LeaveRequest memiliki properti urgentReason dan backupEmployeeId.
- Fungsi submitLeaveRequest dapat mengirimkan payload berisi urgentReason dan backupEmployeeId tanpa type error.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewerId?: string;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string;
  urgentReason?: string;
  backupEmployeeId?: string;
  backupEmployeeName?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui pemanggilan komponen `LeaveRequestForm` di dalam `LeaveWorkspace` agar meneruskan prop `employees={employees}`. Properti ini dibutuhkan formulir pengajuan untuk menampilkan pilihan rekan cadangan (LV-024).

- LeaveRequestForm menerima prop employees dari LeaveWorkspace tanpa error kompilasi TypeScript.

```tsx
<LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={(created) => { setRequests((cur) => [created, ...cur]); }} />
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan deteksi cuti mendadak serta input alasan mendadak dan rekan cadangan

Perbarui antarmuka `LeaveRequestFormProps` dengan menambahkan `employees: Employee[]`. Tambahkan state lokal `urgentReason` dan `backupEmployeeId`. Buat fungsi helper untuk mendeteksi apakah `startDate` berjarak kurang dari 3 hari dari tanggal hari ini (`isUrgent = diffDays < 3`). Ketika `isUrgent` bernilai `true`, tampilkan blok form cuti mendadak yang memuat input teks/textarea untuk alasan cuti mendadak (LV-023: wajib diisi, maksimal 300 karakter) dan dropdown rekan cadangan (LV-024: wajib dipilih, daftar karyawan tidak menyertakan pemohon `actorId`). Validasi input tersebut sebelum memanggil `submitLeaveRequest` dan sertakan properti `urgentReason` serta `backupEmployeeId` pada payload pengajuan.

- Bidang alasan cuti mendadak dan rekan cadangan muncul secara kondisional bila tanggal mulai cuti kurang dari 3 hari dari hari pengajuan.
- Dropdown rekan cadangan mengecualikan pemohon cuti (actorId).
- Formulir menolak pengiriman cuti mendadak jika alasan mendadak kosong atau lebih dari 300 karakter, atau jika rekan cadangan belum dipilih.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

// Di dalam LeaveRequestForm:
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

const isUrgent = useMemo(() => {
  if (!startDate) return false;
  const start = new Date(startDate + "T00:00:00Z");
  const now = new Date();
  const today = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  return (start.getTime() - today.getTime()) < 3 * 24 * 60 * 60 * 1000;
}, [startDate]);

// saat submit:
if (isUrgent) {
  if (!urgentReason.trim()) {
    setError("Alasan cuti mendadak wajib diisi.");
    return;
  }
  if (urgentReason.length > 300) {
    setError("Alasan cuti mendadak maksimal 300 karakter.");
    return;
  }
  if (!backupEmployeeId) {
    setError("Rekan cadangan wajib dipilih untuk cuti mendadak.");
    return;
  }
}
await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  urgentReason: isUrgent ? urgentReason : undefined,
  backupEmployeeId: isUrgent ? backupEmployeeId : undefined,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak dan rekan cadangan pada panel tinjauan atasan

Perbarui `ReviewItem` pada `leave-review-panel.tsx` untuk menampilkan badge/label cuti mendadak, rincian `urgentReason`, dan informasi rekan cadangan (`backupEmployeeName` atau `backupEmployeeId`) jika data tersebut tersedia pada objek `request` (LV-002).

- Item tinjauan menampilkan badge cuti mendadak dan catatan alasan mendadak jika pengajuan merupakan cuti mendadak.
- Nama atau ID rekan cadangan ditampilkan dalam rincian tinjauan atasan.

```tsx
<p className="leave-review__who">
  {request.employeeName} · {request.days} hari
  {request.urgentReason && <span className="leave-badge-urgent">Mendadak</span>}
</p>
<p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
<p>{request.reason}</p>
{request.urgentReason && (
  <div className="leave-urgent-box">
    <p><strong>Alasan mendadak:</strong> {request.urgentReason}</p>
    {request.backupEmployeeName && (
      <p><strong>Rekan cadangan:</strong> {request.backupEmployeeName}</p>
    )}
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak dan rekan cadangan pada tabel daftar permintaan cuti

Perbarui `LeaveList` untuk menampilkan informasi rekan cadangan serta penanda cuti mendadak (LV-007). Tambahkan informasi rekan cadangan atau badge 'Mendadak' pada baris tabel permintaan cuti jika pengajuan memiliki `urgentReason` atau `backupEmployeeName`.

- Tabel daftar permintaan cuti menampilkan badge 'Mendadak' dan rekan cadangan untuk pengajuan cuti yang relevan.

```tsx
<td>
  {formatRange(r.startDate, r.endDate)}
  {r.urgentReason && <span className="leave-badge-urgent">Mendadak</span>}
  {r.backupEmployeeName && (
    <div className="leave-muted leave-text-xs">Cadangan: {r.backupEmployeeName}</div>
  )}
</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style untuk field cuti mendadak, badge, dan box info

Tambahkan kelas gaya CSS baru: `.leave-urgent-box`, `.leave-badge-urgent`, dan `.leave-text-xs` untuk menata tampilan form input cuti mendadak, badge penanda cuti mendadak, dan informasi rekan cadangan pada panel tinjauan maupun tabel daftar permintaan.

- Badge cuti mendadak (.leave-badge-urgent) memiliki kontras warna jelas dengan latar belakang.
- Kotak info cuti mendadak (.leave-urgent-box) tersusun rapi dengan border dan padding yang konsisten.

```css
.leave-badge-urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
}

.leave-urgent-box {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  font-size: 0.875rem;
}

.leave-text-xs {
  font-size: 0.75rem;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Tambah unit test validasi domain cuti mendadak dan batas karakternya

Perbarui berkas pengujian domain untuk mencakup skenario aturan cuti mendadak (GW-LV-MENDADAK, LV-023, LV-024). Uji bahwa jika tanggal mulai pengajuan kurang dari 3 hari dari tanggal 'now' (cuti mendadak), alasan mendadak tidak boleh kosong (ErrUrgentReasonRequired), panjang alasan mendadak tidak boleh melebihi 300 karakter (ErrUrgentReasonTooLong), rekan cadangan wajib diisi (ErrBackupRequired), dan rekan cadangan tidak boleh merupakan pemohon itu sendiri (ErrBackupSelf). Pastikan juga skenario cuti normal (>= 3 hari) tetap berhasil tanpa alasan mendadak maupun rekan cadangan.

- Semua pengujian unit test di backend/internal/leave/domain/leave_request_test.go lulus saat dijalankan dengan `go test ./...`.
- Error ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupSelf dipastikan muncul sesuai kondisi kegagalan validasi cuti mendadak.

```go
func TestNewRequestUrgentValidation(t *testing.T) {
	near := now.Add(24 * time.Hour) // < 3 hari -> cuti mendadak
	cases := []struct {
		name   string
		urgent string
		backup string
		want   error
	}{
		{"blank urgent reason", "   ", "e-dimas", ErrUrgentReasonRequired},
		{"urgent reason too long", string(make([]byte, MaxUrgentReasonLength+1)), "e-dimas", ErrUrgentReasonTooLong},
		{"backup empty", "Mendadak", "", ErrBackupRequired},
		{"backup self", "Mendadak", rina.ID, ErrBackupSelf},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequestWithUrgent(rina, near, near, "Alasan", c.urgent, c.backup, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambah unit test service submit untuk pemrosesan cuti mendadak

Perbarui `service_test.go` dengan menambahkan pengujian untuk `Service.Submit` saat menerima pengajuan cuti mendadak. Verifikasi bahwa saat input pengajuan adalah cuti mendadak (< 3 hari), field `UrgentReason` dan `BackupEmployeeID` tersimpan dengan benar pada domain model dan log trace 'LV-001' tercatat.

- Pengujian Service.Submit berhasil mengecek pembuatan cuti mendadak beserta kelengkapan properti `urgentReason` dan `backupEmployeeId`.
- Test lulus saat dijalankan dengan `go test ./backend/internal/leave/application/...`.

```go
func TestSubmitUrgentLeaveSuccess(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Keluarga darurat",
		UrgentReason:     "Harus pulang kampung segera",
		BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != urgentInput.UrgentReason || got.BackupEmployeeID != urgentInput.BackupEmployeeID {
		t.Fatalf("unexpected urgent fields in request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace LV-001, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Uji endpoint HTTP POST /api/v1/leave-requests untuk validasi input cuti mendadak

Perbarui `handler_test.go` untuk memverifikasi respons HTTP saat mengajukan cuti mendadak. Uji skenario berhasil (status 201 Created dengan payload `urgentReason` dan `backupEmployeeId`) serta skenario gagal ketika cuti mendadak tidak menyertakan alasan mendadak atau rekan cadangan yang mengembalikan status HTTP 400 Bad Request.

- Permintaan HTTP cuti mendadak yang tidak valid mengembalikan status 400 Bad Request.
- Permintaan HTTP cuti mendadak yang valid mengembalikan status 201 Created dengan properti id terisi.
- Semua test pada handler_test.go lulus.

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Kasus gagal: cuti mendadak tanpa alasan mendadak
	badPayload := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat","urgentReason":""}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d", code)
	}

	// Kasus berhasil: cuti mendadak lengkap
	okPayload := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat","urgentReason":"Alasan mendadak","backupEmployeeId":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", okPayload)
	if code != http.StatusCreated {
		t.Fatalf("want 201, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Uji persistensi kolom urgent_reason dan backup_employee_id pada Postgres store

Perbarui `TestCreateDecideAndTrace` di `backend/internal/leave/adapter/postgres/store_test.go` untuk membuat pengajuan cuti yang memiliki nilai `UrgentReason` dan `BackupEmployeeID`, lalu pastikan bahwa pemanggilan `store.Request` atau `store.Requests` mengembalikan nilai yang persis sama dari database Postgres.

- Penyimpanan dan pembacaan kembali cuti mendadak di database PostgreSQL mempertahankan data `UrgentReason` dan `BackupEmployeeID`.
- Test `store_test.go` lulus saat dijalankan dengan database uji.

```go
func TestCreateUrgentLeavePostgres(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req, err := domain.NewRequestWithUrgent(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), "Alasan cuti", "Alasan mendadak valid", dimas.ID, now)
	if err != nil {
		t.Fatalf("new request: %v", err)
	}
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("store create: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.UrgentReason != "Alasan mendadak valid" || loaded.BackupEmployeeID != dimas.ID {
		t.Fatalf("loaded urgent fields mismatch: %+v, err: %v", loaded, err)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui unit test LeaveRequestForm untuk field cuti mendadak dan rekan cadangan

Perbarui pengujian pada `leave-request-form.test.tsx`. Sediakan prop `employees` ke komponen `LeaveRequestForm`. Tambahkan skenario pengetesan kondisi cuti mendadak: jika tanggal mulai berjarak kurang dari 3 hari dari hari ini, form menampilkan input alasan mendadak dan dropdown rekan cadangan. Uji validasi di mana pengajuan dicegah dengan pesan error jika alasan mendadak atau rekan cadangan belum diisi. Pastikan pemanggilan `submitLeaveRequest` menyertakan `urgentReason` dan `backupEmployeeId` saat valid.

- Field cuti mendadak dan rekan cadangan muncul saat tanggal mulai kurang dari 3 hari.
- Error validasi tampil di form jika input alasan mendadak kosong atau rekan cadangan belum dipilih.
- API `submitLeaveRequest` dipanggil dengan parameter `urgentReason` dan `backupEmployeeId` ketika form cuti mendadak valid.
- Semua pengujian Vitest di `leave-request-form.test.tsx` lulus.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("requires urgent reason and backup when leave starts within 3 days", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  // Asumsikan tanggal mulai adalah besok (mendadak)
  const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  await user.type(screen.getByLabelText("Mulai"), tomorrow);
  await user.type(screen.getByLabelText("Selesai"), tomorrow);
  await user.type(screen.getByLabelText("Alasan"), "Keperluan darurat");

  // Input alasan mendadak muncul dan dicek
  expect(screen.getByLabelText(/Alasan mendadak/i)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Alasan cuti mendadak wajib diisi.");
  expect(submit).not.toHaveBeenCalled();
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe("LeaveReviewPanel")

Tambah unit test tampilan rincian cuti mendadak pada LeaveReviewPanel

Perbarui `leave-review-panel.test.tsx` untuk memverifikasi bahwa pengajuan cuti yang memiliki atribut `urgentReason` dan `backupEmployeeName` menampilkan badge/label 'Mendadak', teks alasan mendadak, serta nama rekan cadangan pada panel tinjauan atasan.

- Komponen LeaveReviewPanel berhasil menampilkan teks badge 'Mendadak', alasan mendadak, dan nama rekan cadangan bila data tersedia.
- Semua pengujian di `leave-review-panel.test.tsx` lulus.

```tsx
it("displays urgent leave badge, reason, and backup employee name", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    urgentReason: "Keluarga sakit mendadak",
    backupEmployeeId: "e-dimas",
    backupEmployeeName: "Dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);

  expect(screen.getByText("Mendadak")).toBeInTheDocument();
  expect(screen.getByText(/Keluarga sakit mendadak/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN memodelkan LV-023 dan LV-024 sebagai dua user task terpisah secara paralel, namun apakah data ini diisi dalam satu form pengajuan saat submit atau disimpan dalam status sementara (draft) tidak dirinci dalam BPMN.
- Perhitungan selisih 'kurang dari 3 hari kalender' perlu dipastikan apakah berbasis kalender tanggal (date-only) atau durasi waktu presisi jam (72 jam) dari saat pengajuan dibuat.
- Perlu dipastikan apakah rekan cadangan (backup employee) memerlukan konfirmasi/persetujuan tersendiri atau hanya sekadar penunjukan informatif pada sistem.
- Perhitungan selisih hari mendadak (< 3 hari) pada unit test front-end harus memperhitungkan zona waktu lokal vs UTC agar tanggal pengujian tidak fluktuatif (flaky) tergantung waktu pengujian dijalankan.
- Perlu memastikan mock data pegawai pada pengujian front-end tidak menyertakan pemohon sendiri dalam opsi rekan cadangan jika diuji hingga ke level dropdown.
