# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom urgent_reason dan backup_employee_id pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `urgent_reason` (opsional jika bukan cuti mendadak, maksimal 300 karakter sesuai LV-023) dan `backup_employee_id` (merujuk ke tabel employees sesuai LV-024) ke tabel `leave_requests`. Tambahkan juga CHECK constraint bahwa pemohon tidak boleh menunjuk dirinya sendiri sebagai rekan cadangan (`backup_employee_id <> employee_id`).

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan tanpa error.
- Kolom urgent_reason dan backup_employee_id tersedia di tabel leave_requests.
- Constraint char_length(urgent_reason) <= 300 menolak string lebih dari 300 karakter.
- Constraint chk_backup_not_self menolak nilai backup_employee_id yang sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT DEFAULT '' CHECK (char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Hapus kolom urgent_reason dan backup_employee_id dari tabel leave_requests

Buat file migrasi rollback untuk menghapus constraint `chk_backup_not_self` serta kolom `urgent_reason` dan `backup_employee_id` dari tabel `leave_requests`.

- Migrasi 000003_urgent_leave.down.sql berhasil dijalankan.
- Kolom urgent_reason dan backup_employee_id serta constraint terkait terhapus bersih dari tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_not_self,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui kueri SELECT dan INSERT di Store untuk menangani kolom cuti mendadak

Perbarui konstanta query `selectRequest` dan fungsi `Create` pada `backend/internal/leave/adapter/postgres/store.go` untuk menyertakan kolom `urgent_reason` dan `backup_employee_id`. Pada fungsi `Create`, masukkan nilai `req.UrgentReason` dan `req.BackupEmployeeID` ke dalam statement `INSERT INTO leave_requests`.

- Fungsi `Create` berhasil menyimpan data `urgent_reason` dan `backup_employee_id` ke dalam tabel `leave_requests`.
- Query pembacaan entitas request menyertakan `urgent_reason` dan `backup_employee_id` yang tersimpan.
- Seluruh pemanggilan database tetap berada dalam satu transaksi pgx bersama pencatatan audit log `event`.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui model LeaveRequest dan validasi NewRequest untuk cuti mendadak

Tambahkan konstanta batas karakter alasan mendadak `MaxUrgentReasonLength = 300` dan trace element BPMN (`TraceUrgentReason = "LV-023"`, `TraceBackupEmployee = "LV-024"`) serta error domain terkait (`ErrUrgentReasonRequired`, `ErrUrgentReasonTooLong`, `ErrBackupEmployeeRequired`, `ErrBackupCannotBeSelf`). Perbarui struct `LeaveRequest` agar memiliki field `UrgentReason string` dan `BackupEmployeeID string`. Pada fungsi `NewRequest`, tambahkan parameter atau pemeriksaan cuti mendadak: jika tanggal mulai (`start`) kurang dari 3 hari setelah tanggal pengajuan (`now.Truncate(24*time.Hour)` atau perbandingan hari `< 3`), maka cuti dikategorikan mendadak (`IsUrgent`). Jika mendadak, validasi bahwa `urgentReason` tidak boleh kosong dan tidak lebih dari 300 karakter (LV-023), serta `backupEmployeeID` wajib diisi dan tidak boleh sama dengan `employee.ID` (LV-024).

- Pengajuan cuti dengan start date < 3 hari dari now tanpa urgentReason mengembalikan error ErrUrgentReasonRequired
- Pengajuan cuti dengan start date < 3 hari dari now dengan urgentReason > 300 karakter mengembalikan error ErrUrgentReasonTooLong
- Pengajuan cuti dengan start date < 3 hari dari now tanpa backupEmployeeID mengembalikan error ErrBackupRequired
- Pengajuan cuti dengan start date < 3 hari dari now dengan backupEmployeeID == employee.ID mengembalikan error ErrBackupCannotBeSelf
- Pengajuan cuti normal (>= 3 hari) tetap valid meski tanpa urgentReason dan backupEmployeeID

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupRequired        = errors.New("backup employee is required")
	ErrBackupCannotBeSelf   = errors.New("backup employee cannot be applicant")
)

func IsUrgent(start, now time.Time) bool {
	// Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan
	startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, time.UTC)
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	return startDate.Sub(nowDate) < 3*24*time.Hour
}

// NewRequest diupdate untuk menerima urgentReason dan backupEmployeeID
func NewRequest(employee Employee, start, end time.Time, reason string, urgentReason, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar yang sudah ada ...
	if IsUrgent(start, now) {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urb)) > MaxUrgentReasonLength {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		backupEmployeeID = strings.TrimSpace(backupEmployeeID)
		if backupEmployeeID == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
		if backupEmployeeID == employee.ID {
			return LeaveRequest{}, ErrBackupCannotBeSelf
		}
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end,
		Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now,
		UrgentReason: urgentReason, BackupEmployeeID: backupEmployeeID,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Service.Submit untuk memproses data cuti mendadak

Perbarui struct `SubmitInput` untuk menambahkan field `UrgentReason string `json:"urgent_reason"`` dan `BackupEmployeeID string `json:"backup_employee_id"``. Pada metode `Service.Submit`, teruskan nilai `in.UrgentReason` dan `in.BackupEmployeeID` ke panggilan fungsi `domain.NewRequest`. Jika penunjukan rekan cadangan diberikan, validasi keberadaan data karyawan cadangan melalui `s.actor(ctx, in.BackupEmployeeID)` atau pengecekan employee store.

- Service.Submit berhasil mem-parse UrgentReason dan BackupEmployeeID dari SubmitInput
- Service.Submit meneruskan nilai UrgentReason dan BackupEmployeeID ke domain.NewRequest dan tersimpan via s.Store.Create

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

Petakan error domain cuti mendadak ke HTTP error code di fail()

Perbarui mapping error pada fungsi pembantu `fail(w http.ResponseWriter, r *http.Request, err error)` di `backend/internal/leave/adapter/http/handler.go`. Petakan `domain.ErrUrgentReasonRequired`, `domain.ErrUrgentReasonTooLong`, `domain.ErrBackupRequired`, dan `domain.ErrBackupCannotBeSelf` menjadi respons status HTTP 400 Bad Request dengan pesan error yang relevan.

- Request POST /leave-requests yang gagal validasi cuti mendadak menghasilkan status code 400 Bad Request dengan pesan JSON yang jelas

```go
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrBackupCannotBeSelf):
	respond(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan LeaveRequest pada client API TypeScript

Perbarui interface `LeaveRequestInput` di `frontend/lib/api.ts` dengan menambahkan properti opsional `urgent_reason?: string` dan `backup_employee_id?: string`. Perbarui pula interface `LeaveRequest` untuk mencakup field respons `urgent_reason?: string` dan `backup_employee_id?: string`.

- Fungsi submitLeaveRequest dapat menerima parameter LeaveRequestInput yang memuat urgent_reason dan backup_employee_id tanpa kompilasi error TypeScript
- Tipe LeaveRequest menyertakan urgent_reason dan backup_employee_id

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
  urgent_reason?: string;
  backup_employee_id?: string;
  created_at: string;
  review_note?: string;
  decided_at?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui komponen LeaveWorkspace pada frontend/features/leave/leave-workspace.tsx agar mem-pass properti `employees={employees}` ke komponen `<LeaveRequestForm>`. Ini dibutuhkan agar pemohon dapat memilih rekan cadangan (LV-024) dari daftar karyawan yang tersedia.

- LeaveRequestForm menerima prop employees bertipe Employee[]
- Daftar karyawan yang dimuat di LeaveWorkspace berhasil diteruskan ke LeaveRequestForm

```tsx
<div className="leave-grid">
  {manager ? (
    <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
  ) : (
    <LeaveRequestForm actorId={actor.id} employees={employees} onSubmitted={reload} />
  )}
  <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
</div>
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan deteksi cuti mendadak dan input alasan serta rekan cadangan

Perbarui LeaveRequestForm pada frontend/features/leave/leave-request-form.tsx:
1. Tambahkan prop `employees: Employee[]` pada `LeaveRequestFormProps`.
2. Tambahkan state untuk `urgentReason` dan `backupEmployeeId`.
3. Implementasikan fungsi pengecekan apakah tanggal mulai kurang dari 3 hari setelah tanggal hari ini (GW-LV-MENDADAK).
4. Jika cuti mendadak, tampilkan input LV-023 ('Tulis alasan cuti mendadak' textarea dengan batas maxLength={300} dan wajib diisi) dan LV-024 ('Tunjuk rekan cadangan' select element berisi karyawan selain actorId).
5. Lakukan validasi pada `submit`: jika mendadak, pastikan `urgentReason` terisi dan tidak lebih dari 300 karakter, serta `backupEmployeeId` terpilih dan bukan `actorId`.
6. Kirim `urgent_reason` dan `backup_employee_id` ke `submitLeaveRequest`.

- Ketika startDate dipilih kurang dari 3 hari dari hari ini, kolom alasan mendadak dan rekan cadangan muncul
- Textarea alasan cuti mendadak dibatasi maksimal 300 karakter (maxLength={300})
- Pilihan rekan cadangan tidak menampilkan pemohon sendiri (filter e.id !== actorId)
- Form menolak pengiriman jika cuti mendadak tetapi alasan atau rekan cadangan belum diisi

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

function isUrgentDate(startDateStr: string): boolean {
  if (!startDateStr) return false;
  const start = new Date(startDateStr);
  const now = new Date();
  const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const startUtc = Date.UTC(start.getFullYear(), start.getMonth(), start.getDate());
  const diffDays = (startUtc - todayUtc) / (1000 * 60 * 60 * 24);
  return diffDays < 3;
}

// Di dalam komponen:
const isUrgent = isUrgentDate(startDate);
// Pada submit():
await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  urgent_reason: isUrgent ? urgentReason.trim() : undefined,
  backup_employee_id: isUrgent ? backupEmployeeId : undefined,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel review

Perbarui ReviewItem di frontend/features/leave/leave-review-panel.tsx untuk menampilkan indikator cuti mendadak beserta alasan mendadak (`urgent_reason` / `request.urgentReason`) dan rekan cadangan (`backup_employee_id` / `request.backupEmployeeId`) jika ada.

- Jika permintaan memiliki urgent_reason/urgentReason, peninjau dapat melihat alasan tersebut di kartu review
- Jika ada backupEmployeeId, nama atau ID rekan cadangan ditampilkan

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.urgentReason && (
    <div className="leave-urgent-box">
      <p><strong>Cuti Mendadak:</strong> {request.urgentReason}</p>
      {request.backupEmployeeId && (
        <p className="leave-muted">Rekan cadangan: {request.backupEmployeeId}</p>
      )}
    </div>
  )}
</div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan badge cuti mendadak di daftar permohonan

Perbarui LeaveList pada frontend/features/leave/leave-list.tsx untuk menampilkan badge atau catatan 'Mendadak' pada kolom status atau tanggal ketika item cuti memiliki `urgentReason` / `urgent_reason`.

- Item permohonan dengan data urgentReason menampilkan indikator badge 'Mendadak'
- Item cuti reguler tetap tampil seperti sebelumnya tanpa indikator mendadak

```tsx
<td>
  {formatRange(r.startDate, r.endDate)}
  {r.urgentReason && <span className="leave-tag leave-tag--urgent">Mendadak</span>}
</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form cuti mendadak dan badge indikator

Tambahkan kelas gaya di frontend/features/leave/leave.css untuk kontainer form alasan mendadak `.leave-urgent-section`, kotak info `.leave-urgent-box`, serta badge indikator `.leave-tag--urgent`.

- Class .leave-urgent-section merender layout form dengan padding dan warna latar pending yang rapi
- Class .leave-tag--urgent merender penanda teks mendadak dengan kontras yang sesuai

```css
.leave-urgent-section {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-pending-bg);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-urgent-box {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  border-radius: 4px;
  font-size: 0.875rem;
}

.leave-tag--urgent {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi pengajuan cuti biasa dan cuti mendadak

Perbarui pemanggilan `NewRequest` pada pengujian yang sudah ada agar mencakup argumen baru `urgentReason` dan `backupEmployeeID`. Tambahkan unit test baru `TestNewRequestUrgentLeaveValidation` untuk memverifikasi aturan cuti mendadak (GW-LV-MENDADAK, LV-023, LV-024): ketika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, pengajuan harus gagal dengan `ErrUrgentReasonRequired` jika alasan mendadak kosong, `ErrUrgentReasonTooLong` jika melebihi 300 karakter, `ErrBackupRequired` jika rekan cadangan kosong, dan `ErrBackupCannotBeSelf` jika rekan cadangan adalah pemohon sendiri. Pastikan pula pengajuan cuti mendadak yang valid berhasil mengembalikan objek `LeaveRequest` dengan field `UrgentReason` dan `BackupEmployeeID` terisi.

- Semua pemanggilan NewRequest yang ada dalam leave_request_test.go menyertakan parameter urgentReason dan backupEmployeeID
- Pengujian memverifikasi bahwa pengajuan cuti < 3 hari dari tanggal pengajuan tanpa urgent_reason menghasilkan ErrUrgentReasonRequired
- Pengujian memverifikasi bahwa urgent_reason lebih dari 300 karakter menghasilkan ErrUrgentReasonTooLong
- Pengujian memverifikasi bahwa pengajuan cuti mendadak tanpa backup_employee_id menghasilkan ErrBackupRequired
- Pengujian memverifikasi bahwa pemohon menunjuk dirinya sendiri menghasilkan ErrBackupCannotBeSelf
- Semua test pada backend/internal/leave/domain lulus saat dijalankan dengan `go test ./backend/internal/leave/domain`

```go
func TestNewRequestUrgentValidation(t *testing.T) {
	// now = 2026-11-10, urgent threshold < 3 hari (misal 2026-11-12)
	urgentStart := day(12)
	cases := []struct {
		name         string
		urgentReason string
		backupID     string
		want         error
	}{
		{"missing urgent reason", "", "e-dimas", ErrUrgentReasonRequired},
		{"urgent reason too long", strings.Repeat("a", 301), "e-dimas", ErrUrgentReasonTooLong},
		{"missing backup employee", "Alasan mendesak", "", ErrBackupRequired},
		{"backup cannot be self", "Alasan mendesak", rina.ID, ErrBackupCannotBeSelf},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, urgentStart, urgentStart, "Alasan", c.urgentReason, c.backupID, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui test application service untuk mendukung pengajuan cuti mendadak

Perbarui struct pemanggilan input `SubmitInput` pada `TestSubmitStoresTheRequestWithItsTrace` dan tambahkan test case baru `TestSubmitUrgentLeave` untuk memverifikasi bahwa service menerima `UrgentReason` dan `BackupEmployeeID`, memvalidasinya melalui domain, dan menyimpannya ke store secara tepat.

- TestSubmitUrgentLeave mengonfirmasi field UrgentReason dan BackupEmployeeID tersimpan dengan benar pada domain.LeaveRequest hasil kembalian
- Test suite backend/internal/leave/application lulus tanpa error regresi

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	// Pengajuan dengan start date < 3 hari dari s.Now()
	in := SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Urusan penting",
		UrgentReason:     "Keluarga sakit mendadak",
		BackupEmployeeID: "e-dimas",
	}
	got, err := s.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != in.UrgentReason || got.BackupEmployeeID != in.BackupEmployeeID {
		t.Fatalf("urgent fields mismatch: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambah test HTTP handler untuk validasi dan pengajuan cuti mendadak

Tambahkan skenario pengujian di `backend/internal/leave/adapter/http/handler_test.go` untuk endpoint `POST /api/v1/leave-requests`: verifikasi bahwa payload cuti mendadak yang tidak valid (tanpa `urgent_reason` atau tanpa `backup_employee_id`) mengembalikan HTTP status 400 Bad Request, dan payload cuti mendadak yang lengkap dan valid berhasil dibuat dengan status 201 Created.

- Request cuti mendadak tanpa urgent_reason atau backup_employee_id menerima status HTTP 400
- Request cuti mendadak yang valid menerima status HTTP 201
- Semua test di backend/internal/leave/adapter/http lulus saat dieksekusi dengan `go test ./backend/internal/leave/adapter/http`

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Kasus gagal: cuti mendadak tanpa alasan mendadak
	badPayload := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Cuti darurat"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d", code)
	}

	// Kasus sukses cuti mendadak
	okPayload := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Cuti darurat","urgent_reason":"Keluarga sakit","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", okPayload)
	if code != http.StatusCreated {
		t.Fatalf("want 201, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui test PostgreSQL store untuk persistensi kolom cuti mendadak

Perbarui pemanggilan `domain.NewRequest` pada `TestCreateDecideAndTrace` agar menyertakan parameter baru. Tambahkan assertions untuk memverifikasi bahwa `UrgentReason` dan `BackupEmployeeID` tersimpan dengan benar ke dalam database PostgreSQL dan dapat dibaca kembali via `store.Request` dan `store.Requests`.

- Pengujian store PostgreSQL memverifikasi penyimpanan dan pembacaan kolom urgent_reason dan backup_employee_id
- Constraint chk_backup_not_self dan foreign key pada database teruji tidak dilanggar pada alur normal

```go
req, _ := domain.NewRequest(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), "Acara keluarga", "Keluarga sakit mendadak", "e-dimas", now)
created, err := store.Create(ctx, req, domain.TraceSubmit)
if err != nil || created.ID == "" {
	t.Fatalf("create: %v %+v", err, created)
}
loaded, err := store.Request(ctx, created.ID)
if err != nil || loaded.UrgentReason != "Keluarga sakit mendadak" || loaded.BackupEmployeeID != "e-dimas" {
	t.Fatalf("load urgent fields mismatch: %v %+v", err, loaded)
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx

Perbarui test LeaveRequestForm untuk input cuti mendadak dan rekan cadangan

Perbarui `leave-request-form.test.tsx`: tambahkan mock props `employees` pada render `<LeaveRequestForm>`. Tambahkan pengujian baru untuk memastikan bahwa jika pemohon memilih tanggal mulai kurang dari 3 hari dari sekarang, form mendeteksi cuti mendadak (GW-LV-MENDADAK) dan menampilkan input alasan mendadak (LV-023) serta dropdown pemilihan rekan cadangan (LV-024). Verifikasi bahwa pemohon tidak dapat memilih dirinya sendiri sebagai rekan cadangan, dan data `urgent_reason` beserta `backup_employee_id` dikirimkan ke `submitLeaveRequest`.

- Render LeaveRequestForm pada semua test menyertakan prop employees
- Form menampilkan input alasan mendadak dan dropdown rekan cadangan saat tanggal mulai cuti < 3 hari dari hari ini
- Dropdown rekan cadangan mengecualikan atau memvalidasi agar actorId pemohon tidak dapat dipilih
- Panggilan API submitLeaveRequest menyertakan urgent_reason dan backup_employee_id ketika cuti mendadak
- Test suite frontend vitest berjalan sukses

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
];

it("shows urgent leave inputs when start date is less than 3 days away", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  // Tanggal mendadak (hari ini / besok)
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const dateStr = tomorrow.toISOString().slice(0, 10);

  await user.type(screen.getByLabelText("Mulai"), dateStr);
  await user.type(screen.getByLabelText("Selesai"), dateStr);
  await user.type(screen.getByLabelText("Alasan"), "Keperluan mendadak");

  expect(screen.getByLabelText(/alasan cuti mendadak/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/rekan cadangan/i)).toBeInTheDocument();
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui test LeaveReviewPanel untuk memeriksa tampilan cuti mendadak

Tambahkan unit test pada `leave-review-panel.test.tsx` untuk memastikan bahwa jika sebuah permohonan cuti memiliki `urgentReason` / `backupEmployeeId`, komponen menampilkan teks alasan cuti mendadak dan nama/ID rekan cadangan pada kartu detail review.

- Test memastikan panel menampilkan label dan alasan cuti mendadak bila data urgentReason ada
- Test memastikan rekan cadangan tertampil di komponen review item

```tsx
it("displays urgent leave reason and backup employee when present", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    id: "r-urgent",
    urgentReason: "Keluarga sakit mendadak",
    backupEmployeeId: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);
  expect(screen.getByText(/Keluarga sakit mendadak/i)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/i)).toBeInTheDocument();
});
```

## Risiko

- BPMN mendefinisikan gateway GW-LV-MENDADAK dengan evaluasi 'kurang dari 3 hari setelah tanggal pengajuan', namun tidak merinci apakah 3 hari dihitung secara hari kerja (business days) atau hari kalender biasa.
- Perlu kepastian definisi '3 hari setelah tanggal pengajuan' pada BPMN: apakah dihitung berdasarkan kalender penuh (calendar days) atau jam (72 jam) atau hari kerja (working days). Saat ini diimplementasikan menggunakan perhitungan hari kalender.
- Bagaimana jika tanggal sistem klien (browser) berbeda zona waktu atau tanggal dengan server, apakah validasi 3 hari harus mengandalkan waktu lokal browser sebelum submit atau tetap mengutamakan validasi server backend?
- Perhitungan selisih hari (< 3 hari) antara frontend (zona waktu browser lokal) dan backend (UTC) dapat memiliki perbedaan bila waktu pengajuan berada di sekitar pergantian hari; test time mock perlu memastikan konsistensi batas jam 00:00 UTC.
- BPMN tidak mendefinisikan apakah hari libur/akhir pekan dikecualikan dari perhitungan '3 hari' cuti mendadak atau menggunakan hari kalender murni; implementasi saat ini menggunakan hari kalender.
