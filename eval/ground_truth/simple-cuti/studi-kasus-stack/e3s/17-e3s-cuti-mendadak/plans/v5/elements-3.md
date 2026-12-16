# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk field cuti mendadak pada tabel leave_requests

Menambahkan kolom `urgent_reason` (TEXT NULL dengan batas maksimal 300 karakter) dan `backup_employee_id` (TEXT NULL dengan foreign key ke tabel `employees`, serta validasi `CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id)` untuk memastikan rekan cadangan bukan pemohon).

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan pada tabel leave_requests
- Penyisipan urgent_reason lebih dari 300 karakter ditolak oleh constraint database
- Penyisipan backup_employee_id yang sama dengan employee_id ditolak oleh constraint database
- Foreign key backup_employee_id valid mengacu pada tabel employees

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk field cuti mendadak

Menghapus kolom `urgent_reason` dan `backup_employee_id` beserta constraint yang terkait pada tabel `leave_requests` saat rollback migrasi 000003.

- Migrasi down berhasil dieksekusi tanpa error
- Kolom urgent_reason dan backup_employee_id terhapus dari tabel leave_requests

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_self,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan mapping field domain pada Store

Modifikasi query konstanta `selectRequest` dan fungsi `Create` (serta pemetaan scan terkait) pada adapter PostgreSQL untuk menyertakan `urgent_reason` dan `backup_employee_id`. Menggunakan NULL atau COALESCE/pointer sesuai tipe domain yang menampung kolom opsional tersebut.

- Penyimpanan leave request dengan alasan mendadak dan rekan cadangan berhasil masuk ke database
- Kueri selectRequest mengembalikan field urgent_reason dan backup_employee_id
- Pengajuan cuti biasa (non-mendadak) tetap berhasil dengan urgent_reason dan backup_employee_id bernilai null/kosong

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.urgent_reason, ''), COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest, konstanta, dan aturan validasi cuti mendadak

Tambahkan konstanta batas karakter alasan mendadak MaxUrgentReasonLength = 300, error domain ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf. Tambahkan field UrgentReason dan BackupEmployeeID pada struct LeaveRequest. Perbarui NewRequest (atau fungsi konstruksi terkait) untuk memeriksa apakah cuti tergolong mendadak (tanggal mulai < now + 3 hari). Jika mendadak, validasi bahwa UrgentReason tidak kosong dan <= 300 karakter, serta BackupEmployeeID tidak kosong dan tidak sama dengan employee.ID. Jika tidak mendadak, UrgentReason dan BackupEmployeeID dikosongkan.

- Jika pengajuan tanggal mulai < 3 hari dari tanggal pengajuan (now), sistem mendeteksi cuti sebagai mendadak.
- Untuk cuti mendadak, jika UrgentReason kosong mengembalikan ErrUrgentReasonRequired; jika panjang > 300 mengembalikan ErrUrgentReasonTooLong.
- Untuk cuti mendadak, jika BackupEmployeeID kosong mengembalikan ErrBackupRequired; jika BackupEmployeeID == employee.ID mengembalikan ErrBackupSelf.
- Untuk cuti normal (>= 3 hari), UrgentReason dan BackupEmployeeID dapat dikosongkan tanpa menimbulkan error.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupRequired       = errors.New("backup employee is required")
	ErrBackupSelf           = errors.New("backup employee cannot be self")
)

type LeaveRequest struct {
	ID               string
	EmployeeID       string
	EmployeeName     string
	StartDate        time.Time
	EndDate          time.Time
	Days             int
	Reason           string
	Status           Status
	ReviewerID       string
	ReviewNote       string
	CreatedAt        time.Time
	DecidedAt        *time.Time
	UrgentReason     string
	BackupEmployeeID string
}

func isUrgent(start, now time.Time) bool {
	return start.Before(now.Truncate(24*time.Hour).AddDate(0, 0, 3))
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field UrgentReason string `json:"urgent_reason"` dan BackupEmployeeID string `json:"backup_employee_id"` pada struct SubmitInput. Jika cuti tergolong mendadak, lakukan validasi keberadaan backup employee di sistem melalui store/repository agar backup ID valid. Teruskan nilai UrgentReason dan BackupEmployeeID ke konstruktor domain dan s.Store.Create.

- SubmitInput menerima field urgent_reason dan backup_employee_id.
- Jika backup_employee_id diberikan tetapi tidak ada di database, service mengembalikan error employee not found.
- Data urgent_reason dan backup_employee_id berhasil diteruskan ke domain.LeaveRequest dan disimpan oleh s.Store.Create.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Service.Submit:
// ... setelah parsing tanggal dan cek actor:
if backupID := strings.TrimSpace(in.BackupEmployeeID); backupID != "" {
	if _, err := s.Store.Employee(ctx, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
}
// Panggil domain.NewRequest dengan argumen in.UrgentReason dan in.BackupEmployeeID
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP error response

Perbarui fungsi `fail` pada handler HTTP untuk memetakan ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupSelf ke HTTP status 400 (Bad Request) dengan pesan error JSON yang sesuai.

- Request cuti mendadak tanpa urgent_reason menghasilkan status HTTP 400 Bad Request.
- Request cuti mendadak dengan backup_employee_id sama dengan id pemohon menghasilkan status HTTP 400 Bad Request.

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrBackupSelf):
	respond(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
	return
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput dan LeaveRequest pada client API

Tambahkan field opsional `urgent_reason?: string` dan `backup_employee_id?: string` pada interface TypeScript `LeaveRequestInput` serta `LeaveRequest` di frontend/lib/api.ts agar pemanggil fungsi `submitLeaveRequest` dapat mengirim dan menerima data cuti mendadak.

- TypeScript mengizinkan `urgent_reason` dan `backup_employee_id` dikirim pada `LeaveRequestInput`.
- Objek `LeaveRequest` yang dikembalikan dari `submitLeaveRequest` menyertakan field `urgent_reason` dan `backup_employee_id`.

```ts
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
  urgent_reason?: string;
  backup_employee_id?: string;
  created_at: string;
  decided_at?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui pemanggilan komponen LeaveRequestForm di LeaveWorkspace untuk menyertakan props employees={employees} sehingga formulir pengajuan cuti dapat menampilkan pilihan rekan cadangan (backup employee) dari daftar karyawan yang tersedia.

- Komponen LeaveRequestForm menerima prop daftar karyawan (employees) dari state LeaveWorkspace tanpa error kompilasi TypeScript.

```tsx
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} employees={employees} onSubmitted={reload} />
              )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan cuti mendadak dan pemilihan rekan cadangan

Perbarui interface LeaveRequestFormProps dengan prop `employees: Employee[]`. Tambahkan state `urgentReason` dan `backupEmployeeId`. Buat fungsi helper untuk mendeteksi apakah tanggal cuti tergolong mendadak (GW-LV-MENDADAK: tanggal mulai < hari ini + 3 hari). Tampilkan input kondisional jika cuti mendadak: textarea alasan cuti mendadak (LV-023: wajib diisi, maksimal 300 karakter) dan dropdown rekan cadangan (LV-024: wajib dipilih, daftar karyawan selain pemohon). Validasi sebelum submit dan sertakan `urgent_reason` serta `backup_employee_id` pada payload pemanggilan `submitLeaveRequest`.

- Saat tanggal mulai cuti berjarak kurang dari 3 hari dari tanggal pengajuan, form menampilkan input 'Alasan Cuti Mendadak' dan pilihan 'Rekan Cadangan'.
- Opsi rekan cadangan mengecualikan pemohon cuti (actorId).
- Form menolak pengiriman dan menampilkan pesan kesalahan jika alasan cuti mendadak kosong, melebihi 300 karakter, atau rekan cadangan belum dipilih.
- Saat berhasil diajukan, `urgent_reason` dan `backup_employee_id` terkirim dalam payload request.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

function isUrgentDate(startDateStr: string): boolean {
  if (!startDateStr) return false;
  const start = new Date(startDateStr + "T00:00:00Z");
  const threshold = new Date();
  threshold.setUTCHours(0, 0, 0, 0);
  threshold.setUTCDate(threshold.getUTCDate() + 3);
  return start < threshold;
}

// Di dalam LeaveRequestForm:
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");
const urgent = isUrgentDate(startDate);

// Di dalam submit:
if (urgent) {
  if (!urgentReason.trim()) {
    setError("Alasan cuti mendadak wajib diisi.");
    return;
  }
  if (urgentReason.length > 300) {
    setError("Alasan cuti mendadak maksimal 300 karakter.");
    return;
  }
  if (!backupEmployeeId) {
    setError("Rekan cadangan wajib dipilih.");
    return;
  }
}
const payload: LeaveRequestInput = {
  start_date: startDate,
  end_date: endDate,
  reason,
  urgent_reason: urgent ? urgentReason.trim() : undefined,
  backup_employee_id: urgent ? backupEmployeeId : undefined,
};
const created = await submitLeaveRequest(actorId, payload);
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel review atasan

Perbarui ReviewItem pada komponen LeaveReviewPanel untuk menampilkan badge atau keterangan cuti mendadak, alasan cuti mendadak (`request.urgent_reason`), serta rekan cadangan jika data tersebut ada pada request cuti.

- Pengajuan cuti yang memiliki `urgent_reason` menampilkan penanda cuti mendadak dan teks alasan mendadak pada item peninjauan atasan.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
              {request.urgent_reason && <span className="leave-badge-urgent">Mendadak</span>}
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {request.urgent_reason && (
              <div className="leave-urgent-detail">
                <p><strong>Alasan mendadak:</strong> {request.urgent_reason}</p>
                {request.backup_employee_id && <p><strong>Rekan cadangan:</strong> {request.backup_employee_id}</p>}
              </div>
            )}
          </div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak pada daftar riwayat pengajuan cuti

Perbarui LeaveList untuk menampilkan indikator atau keterangan jika pengajuan merupakan cuti mendadak (`urgent_reason` tidak kosong) pada tabel riwayat cuti.

- Baris cuti dengan `urgent_reason` menampilkan label cuti mendadak di kolom Tanggal pada tabel daftar cuti.

```tsx
                      <td>
                        {formatRange(r.startDate, r.endDate)}
                        {r.urgent_reason && <span className="leave-badge-urgent">Mendadak</span>}
                      </td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk field dan badge cuti mendadak

Tambahkan styling CSS untuk badge penanda cuti mendadak (.leave-badge-urgent), area detail alasan cuti mendadak (.leave-urgent-detail), serta grup input cuti mendadak pada formulir pengajuan.

- Badge .leave-badge-urgent dan kontainer .leave-urgent-detail ter-render dengan baik dan sesuai palet variabel warna yang telah didefinisikan di globals.css.

```css
.leave-badge-urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
}

.leave-urgent-detail {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  font-size: 0.875rem;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi pengajuan cuti biasa dan cuti mendadak

Perbarui pengujian fungsi `NewRequest` pada `backend/internal/leave/domain/leave_request_test.go` agar memverifikasi aturan cuti mendadak (GW-LV-MENDADAK: start date < now + 3 hari). Tambahkan kasus uji untuk memastikan `ErrUrgentReasonRequired` dilempar jika alasan kosong, `ErrUrgentReasonTooLong` jika lebih dari 300 karakter, `ErrBackupRequired` jika rekan cadangan kosong, serta `ErrBackupSelf` jika rekan cadangan adalah pemohon sendiri. Pastikan juga pengajuan non-mendadak membersihkan atau mengabaikan field tersebut, serta pengajuan cuti mendadak valid dapat terbentuk dengan sukses.

- Pengujian domain memverifikasi penolakan cuti mendadak tanpa alasan dengan `ErrUrgentReasonRequired`.
- Pengujian domain memverifikasi penolakan cuti mendadak dengan alasan > 300 karakter dengan `ErrUrgentReasonTooLong`.
- Pengujian domain memverifikasi penolakan cuti mendadak tanpa rekan cadangan dengan `ErrBackupRequired`.
- Pengujian domain memverifikasi penolakan cuti mendadak dengan pemohon sebagai rekan cadangan dengan `ErrBackupSelf`.
- Pengujian domain untuk cuti valid berhasil mengembalikan struct `LeaveRequest` dengan field `UrgentReason` dan `BackupEmployeeID` terisi.

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	dimas := Employee{ID: "e-dimas", Name: "Dimas", Role: RoleEmployee}
	urgentStart := now.AddDate(0, 0, 1)
	urgentEnd := now.AddDate(0, 0, 2)

	// Cuti mendadak butuh alasan mendadak
	_, err := NewRequest(rina, urgentStart, urgentEnd, "Alasan", "", dimas.ID, now)
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Alasan mendadak melebihi batas 300 karakter
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", string(make([]byte, MaxUrgentReasonLength+1)), dimas.ID, now)
	if !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// Cuti mendadak butuh rekan cadangan
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", "Alasan mendadak", "", now)
	if !errors.Is(err, ErrBackupRequired) {
		t.Fatalf("want ErrBackupRequired, got %v", err)
	}

	// Rekan cadangan tidak boleh diri sendiri
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", "Alasan mendadak", rina.ID, now)
	if !errors.Is(err, ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test service pengajuan cuti untuk mendukung alur cuti mendadak

Perbarui dan tambahkan pengujian pada `backend/internal/leave/application/service_test.go` untuk skenario `Service.Submit` dengan input cuti mendadak. Verifikasi bahwa service memvalidasi keberadaan `backup_employee_id` di store (mengembalikan `ErrNotFound` jika rekan tidak ada), meneruskan data `UrgentReason` dan `BackupEmployeeID` ke domain dan store saat valid, serta tetap menjalankan pencatatan event/trace `TraceSubmit`.

- `Service.Submit` mengembalikan error jika `BackupEmployeeID` tidak ditemukan di store.
- `Service.Submit` sukses menyimpan cuti mendadak dan mengembalikan objek dengan `UrgentReason` dan `BackupEmployeeID` yang benar.
- Event log di `store.Log` tetap merekam `TraceSubmit`.

```go
func TestSubmitUrgentLeaveSuccessAndValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Backup employee tidak ditemukan
	_, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Urusan darurat",
		UrgentReason:     "Keluarga sakit",
		BackupEmployeeID: "e-unknown",
	})
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for invalid backup employee, got %v", err)
	}

	// Cuti mendadak valid dengan rekan cadangan e-dimas
	got, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Urusan darurat",
		UrgentReason:     "Keluarga sakit",
		BackupEmployeeID: "e-dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != "Keluarga sakit" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("urgent fields not persisted: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler untuk validasi dan pengiriman request cuti mendadak

Perbarui `backend/internal/leave/adapter/http/handler_test.go` untuk menguji endpoint `POST /api/v1/leave-requests` saat menangani kasus cuti mendadak. Uji pengembalian status HTTP 400 Bad Request saat alasan mendadak tidak diisi atau rekan cadangan adalah diri sendiri, serta verifikasi keberhasilan HTTP 201 Created saat payload cuti mendadak lengkap (`urgent_reason` dan `backup_employee_id` valid).

- Request cuti mendadak tanpa `urgent_reason` mengembalikan HTTP status 400.
- Request cuti mendadak dengan `backup_employee_id` sama dengan actor mengembalikan HTTP status 400.
- Request cuti mendadak dengan payload valid mengembalikan HTTP status 201 dan menyertakan field cuti mendadak pada respons.

```go
func TestSubmitUrgentLeaveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti mendadak tanpa alasan -> HTTP 400
	invalidPayload := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Cuti","backup_employee_id":"e-dimas"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", invalidPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request, got %d", code)
	}

	// Cuti mendadak valid -> HTTP 201
	validUrgent := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Cuti","urgent_reason":"Mendadak sakit","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validUrgent)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d (%v)", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgent_reason"] != "Mendadak sakit" || data["backup_employee_id"] != "e-dimas" {
		t.Fatalf("urgent fields not returned in response: %v", data)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL Store untuk persistensi data cuti mendadak

Perbarui `TestCreateDecideAndTrace` pada `backend/internal/leave/adapter/postgres/store_test.go` untuk memverifikasi bahwa `Store.Create` dan kueri pemanggilan `Store.Request` berhasil menyimpan dan memuat field `UrgentReason` serta `BackupEmployeeID` pada PostgreSQL database.

- `store.Create` berhasil menyimpan record dengan `urgent_reason` dan `backup_employee_id`.
- `store.Request` berhasil membaca kembali nilai `UrgentReason` dan `BackupEmployeeID` yang tersimpan.

```go
func TestStoreUrgentLeavePersistence(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req, err := domain.NewRequest(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), "Darurat", "Keluarga sakit", dimas.ID, now)
	if err != nil {
		t.Fatalf("NewRequest error: %v", err)
	}

	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("store.Create error: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil {
		t.Fatalf("store.Request error: %v", err)
	}
	if loaded.UrgentReason != "Keluarga sakit" || loaded.BackupEmployeeID != dimas.ID {
		t.Fatalf("loaded urgent data mismatch: %+v", loaded)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx

Perbarui unit test LeaveRequestForm untuk input dan validasi cuti mendadak

Perbarui test `frontend/features/leave/leave-request-form.test.tsx` untuk menyertakan mock data `employees` pada props `LeaveRequestForm`. Tambahkan skenario uji ketika tanggal mulai cuti berjarak kurang dari 3 hari: pastikan field textarea alasan cuti mendadak dan dropdown rekan cadangan muncul di UI, validasi error muncul bila alasan cuti mendadak kosong atau rekan cadangan belum dipilih, serta verifikasi bahwa pemanggilan `submitLeaveRequest` menyertakan `urgent_reason` dan `backup_employee_id`.

- Formulir menampilkan input alasan cuti mendadak dan dropdown rekan cadangan saat tanggal cuti < 3 hari.
- Formulir menampilkan pesan error dan memblokir submit jika alasan mendadak atau rekan cadangan belum diisi.
- Formulir memanggil `submitLeaveRequest` dengan field `urgent_reason` dan `backup_employee_id` yang sesuai saat data valid.

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("shows urgent fields and validates when start date is within 3 days", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  // Tanggal mendadak (hari ini / besok)
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const dateStr = tomorrow.toISOString().split("T")[0];

  await user.type(screen.getByLabelText("Mulai"), dateStr);
  await user.type(screen.getByLabelText("Selesai"), dateStr);
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");

  expect(screen.getByLabelText("Alasan cuti mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan cadangan")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Alasan cuti mendadak wajib diisi.");
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText("Alasan cuti mendadak"), "Keluarga sakit");
  await user.selectOptions(screen.getByLabelText("Rekan cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgent_reason: "Keluarga sakit",
    backup_employee_id: "e-dimas",
  }));
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui unit test LeaveReviewPanel untuk menampilkan badge dan detail cuti mendadak

Perbarui `frontend/features/leave/leave-review-panel.test.tsx` untuk menguji bahwa item review pengajuan cuti yang memiliki `urgent_reason` dan `backup_employee_id` menampilkan badge penanda cuti mendadak serta informasi alasan mendadak dan rekan cadangan kepada manajer.

- Elemen dengan badge 'Mendadak' ter-render jika request memiliki `urgent_reason`.
- Teks alasan mendadak dan ID rekan cadangan tertampil dengan jelas pada panel peninjauan.

```tsx
it("renders urgent leave badge and details when present", () => {
  const urgentRequest: api.LeaveRequest = {
    ...base,
    id: "r-urgent",
    urgent_reason: "Ada keluarga yang sakit mendadak",
    backup_employee_id: "e-dimas",
  };

  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentRequest]} onDecided={vi.fn()} />);

  expect(screen.getByText("Mendadak")).toBeInTheDocument();
  expect(screen.getByText("Ada keluarga yang sakit mendadak")).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menspesifikasi apakah rekan cadangan (backup_employee_id) harus memiliki role atau divisi yang sama dengan pemohon, atau apakah rekan cadangan memerlukan konfirmasi/persetujuan tersendiri sebelum pengajuan diteruskan.
- BPMN menyatakan bahwa cuti mendadak dihitung jika tanggal mulai < 3 hari dari tanggal pengajuan. Perlu kepastian zona waktu (timezone) yang digunakan saat membandingkan tanggal pengajuan dan tanggal mulai agar tidak terjadi selisih hari akibat offset zona waktu.
- BPMN tidak mendefinisikan apakah rekan cadangan (backup employee) harus berasal dari departemen yang sama atau memiliki status keaktifan tertentu; saat ini hanya divalidasi bahwa backup bukan diri pemohon sendiri.
- Perhitungan tanggal cuti mendadak (kurang dari 3 hari) di UI bergantung pada zona waktu lokal browser pengguna; perlu dipastikan sinkron dengan aturan backend yang menggunakan waktu UTC/hari kalender.
- Perhitungan batas waktu 3 hari cuti mendadak antara frontend dan backend harus sinkron terhadap zona waktu (UTC/hari kerja vs kalender kalender) agar validasi form konsisten dengan aturan domain.
- BPMN tidak mendefinisikan apakah rekan cadangan harus memberikan konfirmasi/persetujuan secara terpisah atau hanya sebatas penunjukan oleh pemohon.
