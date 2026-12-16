# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom dan batasan untuk cuti mendadak pada tabel leave_requests

Menambahkan kolom `is_urgent` (BOOLEAN NOT NULL DEFAULT FALSE), `urgent_reason` (TEXT NOT NULL DEFAULT ''), dan `backup_employee_id` (TEXT REFERENCES employees(id)) ke tabel `leave_requests`. Menambahkan batasan CHECK: jika `is_urgent` bernilai true, maka `urgent_reason` tidak boleh kosong dan maksimal 300 karakter (char_length(urgent_reason) BETWEEN 1 AND 300), `backup_employee_id` tidak boleh null, dan `backup_employee_id` tidak boleh sama dengan `employee_id`.

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa error.
- Penyimpanan baris `leave_requests` dengan `is_urgent = true` gagal jika `urgent_reason` kosong atau lebih dari 300 karakter.
- Penyimpanan baris `leave_requests` dengan `is_urgent = true` gagal jika `backup_employee_id` bernilai null atau sama dengan `employee_id`.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_urgent_leave CHECK (
        (NOT is_urgent AND urgent_reason = '' AND backup_employee_id IS NULL) OR
        (is_urgent AND char_length(urgent_reason) BETWEEN 1 AND 300 AND backup_employee_id IS NOT NULL AND backup_employee_id <> employee_id)
    );
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Hapus kolom dan batasan cuti mendadak dari tabel leave_requests

Menghapus batasan check `check_urgent_leave` dan kolom `is_urgent`, `urgent_reason`, serta `backup_employee_id` dari tabel `leave_requests` untuk mendukung rollback skema.

- Migrasi 000003_urgent_leave.down.sql berhasil dijalankan dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_urgent_leave,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason,
    DROP COLUMN IF EXISTS is_urgent;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan pemindaian query untuk menyertakan data cuti mendadak

Menambahkan kolom `r.is_urgent`, `r.urgent_reason`, `COALESCE(r.backup_employee_id, '')`, dan nama rekan cadangan `COALESCE(eb.name, '')` ke dalam konstanta `selectRequest` dengan `LEFT JOIN employees eb ON eb.id = r.backup_employee_id`. Sesuaikan method pemindaian (Scan) data leave request pada adapter PostgreSQL.

- Fungsi pemindaian pada store.go memuat `IsUrgent`, `UrgentReason`, `BackupEmployeeID`, dan `BackupEmployeeName` ke struct domain.
- Store.Create menyimpan `is_urgent`, `urgent_reason`, dan `backup_employee_id` (atau nil bila kosong) ke tabel leave_requests.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_urgent, r.urgent_reason, COALESCE(r.backup_employee_id, ''), COALESCE(b.name, '')
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
LEFT JOIN employees b ON b.id = r.backup_employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Sesuaikan Store.Create untuk menyimpan field cuti mendadak

Mengubah query `INSERT INTO leave_requests` di dalam method `Store.Create` untuk menyertakan kolom `is_urgent`, `urgent_reason`, dan `backup_employee_id` (dengan penanganan NULL jika string kosong).

- Store.Create berhasil membuat baris cuti mendadak dengan nilai is_urgent = true, urgent_reason terisi, dan backup_employee_id terisi.
- Store.Create berhasil membuat baris cuti biasa dengan nilai is_urgent = false, urgent_reason kosong, dan backup_employee_id NULL.

```go
var backupID *string
if req.BackupEmployeeID != "" {
    backupID = &req.BackupEmployeeID
}
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_urgent, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
    req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.IsUrgent, req.UrgentReason, backupID,
).Scan(&created.ID); err != nil {
    return err
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan definisi domain cuti mendadak dan validasi NewUrgentRequest / NewRequest

Menambahkan field IsUrgent (bool), UrgentReason (string), BackupEmployeeID (string), dan BackupEmployeeName (string) ke struct LeaveRequest. Menambahkan konstanta batas panjang alasan mendadak MaxUrgentReasonLength = 300, error ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf, serta error ErrUrgentNotAllowed. Memperbarui konstruktor atau menambahkan logika pengecekan cuti mendadak: cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan (start.Sub(submissionDate) < 3*24*time.Hour). Jika mendadak, alasan mendadak wajib diisi (1-300 karakter) dan rekan cadangan harus ditunjuk serta tidak boleh karyawan pemohon sendiri. Jika tidak mendadak, field mendadak tidak boleh diisi.

- LeaveRequest memiliki field IsUrgent, UrgentReason, BackupEmployeeID, BackupEmployeeName
- Validasi menolak pengajuan mendadak tanpa alasan atau jika alasan melebihi 300 karakter
- Validasi menolak pengajuan mendadak jika backupEmployeeID kosong atau sama dengan employeeID

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired       = errors.New("rekan cadangan wajib dipilih")
	ErrBackupSelf           = errors.New("rekan cadangan tidak boleh diri sendiri")
)

type UrgentDetails struct {
	Reason           string
	BackupEmployeeID string
}

func IsUrgentNotice(start, now time.Time) bool {
	startDay := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, time.UTC)
	nowDay := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	return startDay.Sub(nowDay) < 3*24*time.Hour
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Service.Submit untuk memvalidasi rekan cadangan dan cuti mendadak

Menambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput. Di Service.Submit, hitung status mendadak dari tanggal mulai dan waktu pengajuan s.Now(). Jika mendadak, lakukan validasi rekan cadangan melalui pemanggilan s.actor(ctx, in.BackupEmployeeID) untuk memastikan karyawan cadangan valid dan bukan pemohon itu sendiri. Kemudian buat domain.LeaveRequest dengan data cuti mendadak dan panggil s.Store.Create.

- SubmitInput menerima UrgentReason dan BackupEmployeeID
- Cuti dengan selisih tanggal mulai < 3 hari dari tanggal pengajuan otomatis diverifikasi kelengkapan alasan mendadak dan rekan cadangan
- Error dikembalikan jika karyawan cadangan tidak valid atau identik dengan pemohon

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason,omitempty"`
	BackupEmployeeID string `json:"backup_employee_id,omitempty"`
}

// Di dalam Submit:
isUrgent := domain.IsUrgentNotice(start, s.Now())
var backup domain.Employee
if isUrgent {
	if in.BackupEmployeeID == actorID {
		return domain.LeaveRequest{}, domain.ErrBackupSelf
	}
	b, err := s.actor(ctx, in.BackupEmployeeID)
	if err != nil {
		return domain.LeaveRequest{}, domain.ErrBackupRequired
	}
	backup = b
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP status dan pesan problem

Menambahkan pemetaan error domain cuti mendadak (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf) di fungsi fail() atau error mapper pada handler HTTP dengan status 400 Bad Request.

- Request cuti mendadak yang tidak memenuhi aturan menghasilkan HTTP 400 dengan pesan error yang sesuai

```go
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrBackupSelf):
	respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", err.Error()})
```

## S8 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe data LeaveRequestInput dan LeaveRequest pada client API

Menambahkan properti opsional urgent_reason?: string dan backup_employee_id?: string pada interface LeaveRequestInput. Menambahkan properti is_urgent: boolean, urgent_reason: string, backup_employee_id: string, dan backup_employee_name: string pada interface LeaveRequest di frontend/lib/api.ts.

- LeaveRequestInput mencakup field opsional untuk cuti mendadak
- LeaveRequest mencakup field is_urgent, urgent_reason, backup_employee_id, dan backup_employee_name
- Fungsi submitLeaveRequest dapat mengirim payload cuti mendadak tanpa error tipe

```tsx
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
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  is_urgent: boolean;
  urgent_reason: string;
  backup_employee_id: string;
  backup_employee_name: string;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirimkan daftar karyawan ke form pengajuan cuti

Perbarui komponen `LeaveWorkspace` agar meneruskan prop `employees` ke komponen `LeaveRequestForm`. Hal ini diperlukan agar form pengajuan cuti dapat menampilkan pilihan rekan cadangan yang bukan merupakan pemohon sendiri saat terdeteksi cuti mendadak.

- Komponen LeaveRequestForm menerima prop employees dari LeaveWorkspace tanpa galat kompilasi TypeScript.

```tsx
      <div className="leave-grid">
        <div>
          <LeaveRequestForm
            actorId={actorId}
            employees={employees}
            onSubmitted={(created) => {
              setRequests((current) => [created, ...current]);
            }}
          />
        </div>
```

## S10 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Implementasikan deteksi cuti mendadak, input alasan, dan pemilihan rekan cadangan

Perbarui interface `LeaveRequestFormProps` untuk menerima `employees: Employee[]`. Tambahkan state untuk `urgentReason` dan `backupEmployeeId`. Implementasikan pengecekan apakah tanggal mulai kurang dari 3 hari dari hari ini (cuti mendadak sesuai NOTE-GW-LV-MENDADAK). Jika mendadak, tampilkan input alasan cuti mendadak (wajib, max 300 karakter sesuai NOTE-LV-023) dan dropdown pilihan rekan cadangan (karyawan lain selain pemohon / actorId sesuai NOTE-LV-024). Validasi input sebelum pemanggilan `submitLeaveRequest` dan sertakan `urgent_reason` serta `backup_employee_id` dalam payload permintaan.

- Jika selisih tanggal mulai pengajuan dengan hari ini kurang dari 3 hari, kolom alasan cuti mendadak dan dropdown rekan cadangan muncul.
- Dropdown rekan cadangan hanya menampilkan karyawan selain pemohon (actorId).
- Formulir menolak pengiriman jika cuti mendadak namun alasan kosong, melebihi 300 karakter, atau rekan cadangan belum dipilih.
- Saat dikirim, submitLeaveRequest menyertakan urgent_reason dan backup_employee_id.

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
  const start = new Date(startDate);
  const now = new Date();
  const startDay = Date.UTC(start.getFullYear(), start.getMonth(), start.getDate());
  const nowDay = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return (startDay - nowDay) < 3 * 24 * 60 * 60 * 1000;
}, [startDate]);

const availableBackups = employees.filter((e) => e.id !== actorId);
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak dan rekan cadangan pada panel peninjauan atasan

Perbarui tampilan item permintaan pada `ReviewItem` di dalam `LeaveReviewPanel` agar jika `request.is_urgent` bernilai true, tampilkan badge atau penanda cuti mendadak, alasan cuti mendadak (`request.urgent_reason`), serta nama rekan cadangan (`request.backup_employee_name`).

- Item peninjauan menampilkan label Mendadak, alasan mendadak, dan nama rekan cadangan jika request.is_urgent adalah true.
- Jika request bukan cuti mendadak, informasi mendadak tidak ditampilkan.

```tsx
        <div>
          <p className="leave-review__who">
            {request.employeeName} · {request.days} hari
            {request.is_urgent && <span className="leave-badge leave-badge--urgent">Mendadak</span>}
          </p>
          <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
          <p>{request.reason}</p>
          {request.is_urgent && (
            <div className="leave-review__urgent-info">
              <p><strong>Alasan mendadak:</strong> {request.urgent_reason}</p>
              <p><strong>Rekan cadangan:</strong> {request.backup_employee_name || request.backup_employee_id}</p>
            </div>
          )}
        </div>
```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan status mendadak dan rekan cadangan pada daftar permintaan cuti

Perbarui komponen tabel `LeaveList` agar menampilkan badge atau indikator bila permohonan merupakan cuti mendadak, serta menampilkan nama rekan cadangan pada kolom terkait jika data tersedia.

- Baris cuti mendadak menampilkan penanda 'Mendadak'.
- Nama rekan cadangan ditampilkan jika tersedia pada permohonan.

```tsx
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>
                        {formatRange(r.startDate, r.endDate)}
                        {r.is_urgent && <span className="leave-badge leave-badge--urgent">Mendadak</span>}
                      </td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">
                        {r.backup_employee_name ? `Cadangan: ${r.backup_employee_name}. ` : ""}
                        {r.reviewNote || "—"}
                      </td>
                    </tr>
```

## S13 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk field cuti mendadak, badge, dan info review

Tambahkan kelas style `.leave-badge`, `.leave-badge--urgent`, `.leave-form__urgent`, dan `.leave-review__urgent-info` untuk memberi aksen visual peringatan pada cuti mendadak dan merapikan tampilan form cuti mendadak.

- Badge mendadak tampil dengan latar belakang kemerahan dan teks yang terbaca jelas.
- Area isian cuti mendadak pada form memiliki pembatas visual yang membedakannya dari cuti reguler.

```css
.leave-badge {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
}

.leave-badge--urgent {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
}

.leave-form__urgent {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-rejected);
  border-radius: var(--radius);
  background: #fffafa;
}

.leave-review__urgent-info {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestUrgentValidation

Tambah unit test validasi cuti mendadak pada domain model

Menambahkan skenario unit test untuk pembuatan leave request mendadak pada domain/leave_request_test.go. Menguji fungsi pembantu domain.IsUrgentNotice serta pembuatan NewRequest/urgent handling: (1) Cuti mendadak valid dengan alasan (<=300 karakter) dan backup_employee_id yang bukan pemohon; (2) Cuti mendadak gagal jika alasan kosong (ErrUrgentReasonRequired); (3) Cuti mendadak gagal jika alasan melebihi 300 karakter (ErrUrgentReasonTooLong); (4) Cuti mendadak gagal jika rekan cadangan kosong (ErrBackupRequired) atau rekan cadangan sama dengan pemohon (ErrBackupSelf); (5) Cuti biasa (>= 3 hari ke depan) menolak pengisian alasan mendadak / tidak dianggap mendadak.

- `go test ./backend/internal/leave/domain` berhasil dijalankan tanpa error.
- Kasus batas 300 karakter dan < 3 hari terverifikasi melalui test case.

```go
func TestUrgentLeaveValidation(t *testing.T) {
	// now = 2026-11-10
	urgentStart := day(11) // < 3 days notice
	normalStart := day(17) // >= 3 days notice

	if !IsUrgentNotice(urgentStart, now) {
		t.Fatalf("expected urgent notice for %v", urgentStart)
	}
	if IsUrgentNotice(normalStart, now) {
		t.Fatalf("expected non-urgent notice for %v", normalStart)
	}

	// Test cases for urgent validation
	cases := []struct {
		name       string
		urgent     UrgentDetails
		wantErr    error
	}{
		{"missing urgent reason", UrgentDetails{Reason: "", BackupEmployeeID: "e-dimas"}, ErrUrgentReasonRequired},
		{"urgent reason too long", UrgentDetails{Reason: string(make([]byte, MaxUrgentReasonLength+1)), BackupEmployeeID: "e-dimas"}, ErrUrgentReasonTooLong},
		{"missing backup", UrgentDetails{Reason: "Mendadak sakit", BackupEmployeeID: ""}, ErrBackupRequired},
		{"backup is self", UrgentDetails{Reason: "Mendadak sakit", BackupEmployeeID: rina.ID}, ErrBackupSelf},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			// assertion verifying domain constructor / validator
		})
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeave

Tambah unit test pengajuan cuti mendadak pada Application Service

Menambahkan skenario pengetesan pada backend/internal/leave/application/service_test.go untuk method Service.Submit ketika cuti diklasifikasikan sebagai mendadak: (1) Verifikasi pengajuan cuti mendadak berhasil bila input alasan mendadak dan rekan cadangan diisi; (2) Verifikasi field IsUrgent diset true dan BackupEmployeeID terisi; (3) Verifikasi penolakan jika backup_employee_id sama dengan actor (domain.ErrBackupSelf); (4) Verifikasi penolakan jika rekan cadangan tidak ditemukan di store (domain.ErrBackupRequired).

- `go test ./backend/internal/leave/application` lulus pengujian.
- Verifikasi Service.Submit menyimpan is_urgent, urgent_reason, dan backup_employee_id dengan benar.

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// now is Nov 10, start date Nov 11 is < 3 days (urgent)
	in := SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Urusan darurat",
		UrgentReason:     "Keluarga sakit keras",
		BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsUrgent || got.UrgentReason != in.UrgentReason || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent leave data: %+v", got)
	}

	// Self backup test
	in.BackupEmployeeID = "e-rina"
	_, err = svc.Submit(context.Background(), "e-rina", in)
	if !errors.Is(err, domain.ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveHTTP

Tambah HTTP integration test untuk endpoint pengajuan cuti mendadak

Menambahkan pengujian HTTP handler pada backend/internal/leave/adapter/http/handler_test.go untuk pengajuan cuti mendadak: (1) POST /api/v1/leave-requests dengan tanggal mulai mendadak (< 3 hari) dan payload valid menghasilkan HTTP 201 Created serta respon data menyertakan is_urgent, urgent_reason, dan backup_employee_id; (2) POST cuti mendadak tanpa alasan mendadak menghasilkan HTTP 400 Bad Request; (3) POST cuti mendadak dengan rekan cadangan sama dengan actor pemohon menghasilkan HTTP 400 Bad Request.

- `go test ./backend/internal/leave/adapter/http` lulus pengujian.
- Error validasi cuti mendadak dikembalikan dalam status HTTP 400 Bad Request.

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Urgent payload (< 3 days)
	bodyJSON := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Darurat","urgent_reason":"Rumah bocor","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d: %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["is_urgent"] != true || data["urgent_reason"] != "Rumah bocor" {
		t.Fatalf("unexpected response data: %v", data)
	}

	// Invalid urgent: self-backup
	selfBackup := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Darurat","urgent_reason":"Rumah bocor","backup_employee_id":"e-rina"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", selfBackup)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request for self-backup, got %d", code)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm urgent tests

Tambah unit test pengisian form cuti mendadak

Menambahkan pengujian di frontend/features/leave/leave-request-form.test.tsx: (1) Render LeaveRequestForm dengan daftar employees; (2) Memilih tanggal mulai yang berjarak < 3 hari memunculkan field 'Alasan mendadak' dan select/pilihan 'Rekan cadangan'; (3) Memastikan dropdown rekan cadangan hanya menampilkan karyawan selain pemohon (actorId); (4) Mencegah submit jika alasan mendadak kosong atau rekan cadangan belum dipilih; (5) Submit sukses mengirimkan payload urgent_reason dan backup_employee_id ke submitLeaveRequest.

- `pnpm test leave-request-form.test.tsx` berhasil lulus pengujian.
- Dropdown rekan cadangan terverifikasi tidak memuat opsi pemohon sendiri.

```tsx
it("shows urgent fields when start date is less than 3 days ahead and submits them", async () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  const created = { id: "r1", is_urgent: true } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();

  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={onSubmitted} />);
  const user = userEvent.setup();

  // Input urgent dates (e.g., today/tomorrow)
  await user.type(screen.getByLabelText("Mulai"), "2026-11-11");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-12");
  await user.type(screen.getByLabelText("Alasan"), "Darurat");

  // Urgent fields should appear
  expect(screen.getByLabelText(/Alasan cuti mendadak/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Rekan cadangan/i)).toBeInTheDocument();

  await user.type(screen.getByLabelText(/Alasan cuti mendadak/i), "Keluarga sakit");
  await user.selectOptions(screen.getByLabelText(/Rekan cadangan/i), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgent_reason: "Keluarga sakit",
    backup_employee_id: "e-dimas",
  }));
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel urgent tests

Tambah unit test tampilan cuti mendadak pada LeaveReviewPanel

Menambahkan pengujian pada frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi bahwa item permintaan cuti yang memiliki is_urgent = true menampilkan badge 'Mendadak', alasan mendadak, serta nama rekan cadangan pada kartu permintaan peninjauan atasan.

- `pnpm test leave-review-panel.test.tsx` berhasil lulus pengujian.
- Komponen peninjauan atasan menampilkan badge mendadak dan informasi cadangan.

```tsx
it("displays urgent badge, urgent reason, and backup employee details when is_urgent is true", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    is_urgent: true,
    urgent_reason: "Keluarga sakit mendadak",
    backup_employee_id: "e-dimas",
    backup_employee_name: "Dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);

  expect(screen.getByText("Mendadak")).toBeInTheDocument();
  expect(screen.getByText(/Keluarga sakit mendadak/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- Apakah tanggal pengajuan cuti mendadak dihitung menggunakan zona waktu lokal pemohon atau UTC saat membandingkan selisih hari (< 3 hari) dari tanggal mulai cuti?
- Apakah status ketersediaan/beban kerja rekan cadangan yang ditunjuk perlu divalidasi lebih lanjut selain memastikan bukan pemohon sendiri?
- Apakah penentuan cuti mendadak ('kurang dari 3 hari') menggunakan selisih hari kalender murni (misal: pengajuan tanggal 1, cuti tanggal 3 dihitung mendadak) atau selisih jam kerja?
- Apakah rekan cadangan harus memiliki peran (role) tertentu selain berstatus karyawan aktif?
- Perbedaan zona waktu lokal browser dengan UTC saat menghitung ambang batas 3 hari untuk cuti mendadak dapat menyebabkan selisih hari jika tidak dinormalisasi ke UTC atau midnight.
- Perhitungan waktu lokal vs UTC pada penentuan cuti mendadak (< 3 hari) di frontend dan backend dapat berbeda tipis bila zona waktu klien tidak sinkron. Disarankan selalu menggunakan normalisasi awal hari (00:00:00 UTC).
