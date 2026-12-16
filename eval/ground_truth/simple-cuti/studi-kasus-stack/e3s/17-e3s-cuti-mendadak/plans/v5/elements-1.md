# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom urgent_reason dan backup_employee_id pada leave_requests

Buat migrasi skema database baru 000003_urgent_leave.up.sql untuk menambahkan kolom 'urgent_reason' (TEXT) dan 'backup_employee_id' (TEXT dengan foreign key ke employees(id)). Tambahkan constraint batasan panjang urgent_reason maksimal 300 karakter (char_length(urgent_reason) <= 300) dan constraint bahwa backup_employee_id tidak boleh sama dengan employee_id.

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan pada tabel leave_requests.
- Percobaan memasukkan urgent_reason lebih dari 300 karakter menghasilkan error pelanggaran constraint CHECK.
- Percobaan mengisi backup_employee_id yang sama dengan employee_id menghasilkan error pelanggaran constraint CHECK.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT leave_requests_urgent_reason_len CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT leave_requests_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Hapus kolom urgent_reason dan backup_employee_id pada rollback migrasi

Buat skrip rollback migrasi 000003_urgent_leave.down.sql untuk mencabut kolom urgent_reason dan backup_employee_id dari tabel leave_requests.

- Migrasi dapat di-rollback tanpa error dan mengembalikan skema leave_requests ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi pemindaian di Postgres adapter

Perbarui konstanta selectRequest dan metode Create (serta scanner terkait jika ada) untuk menyimpan dan membaca nilai urgent_reason dan backup_employee_id (dengan penanganan nilai NULL atau fallback string kosong via COALESCE).

- Fungsi Create menyimpan field urgent_reason dan backup_employee_id ke dalam basis data.
- Kueri selectRequest mengembalikan field urgent_reason dan backup_employee_id.
- Jika backup_employee_id bernilai NULL atau kosong, nilai yang diambil di domain terisi string kosong sesuai konvensi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
// INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, '')) RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta, error, dan validasi cuti mendadak di domain

Tambahkan konstanta TraceUrgentReason = "LV-023" dan TraceBackup = "LV-024". Tambahkan konstanta MaxUrgentReasonLength = 300, serta error sentinel ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupSelf. Tambahkan field UrgentReason (string) dan BackupEmployeeID (string) pada struct LeaveRequest. Perbarui NewRequest (atau sediakan fungsi validasi terkait) untuk mendeteksi cuti mendadak: jika tanggal mulai cuti (start) kurang dari 3 hari kalender setelah tanggal pengajuan (now), maka urgent_reason wajib diisi (tidak kosong, trimmed, max 300 karakter) dan backup_employee_id wajib diisi serta tidak boleh sama dengan employee.ID. Jika bukan cuti mendadak, field tersebut dapat dikosongkan.

- Jika start < now + 3 hari, NewRequest mengembalikan ErrUrgentReasonRequired jika urgentReason kosong
- Jika start < now + 3 hari, NewRequest mengembalikan ErrUrgentReasonTooLong jika urgentReason > 300 karakter
- Jika start < now + 3 hari, NewRequest mengembalikan ErrBackupRequired jika backupEmployeeID kosong
- Jika start < now + 3 hari, NewRequest mengembalikan ErrBackupSelf jika backupEmployeeID sama dengan employee.ID
- Jika start >= now + 3 hari, request tetap valid meski tanpa urgentReason dan backupEmployeeID

```go
const (
	TraceSubmit       = "LV-001"
	TraceUrgentReason = "LV-023"
	TraceBackup       = "LV-024"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	MaxUrgentReasonLength = 300
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired       = errors.New("backup employee is required")
	ErrBackupSelf           = errors.New("backup employee cannot be self")
)

// Pada struct LeaveRequest tambahkan:
// UrgentReason     string `json:"urgent_reason"`
// BackupEmployeeID string `json:"backup_employee_id"`

// Pada NewRequest (dengan parameter urgentReason, backupEmployeeID string):
// isUrgent := start.Sub(time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())).Hours() < 3*24
// if isUrgent {
//     if strings.TrimSpace(urgentReason) == "" { return LeaveRequest{}, ErrUrgentReasonRequired }
//     if len([]rune(strings.TrimSpace(urgentReason))) > MaxUrgentReasonLength { return LeaveRequest{}, ErrUrgentReasonTooLong }
//     if strings.TrimSpace(backupEmployeeID) == "" { return LeaveRequest{}, ErrBackupRequired }
//     if backupEmployeeID == employee.ID { return LeaveRequest{}, ErrBackupSelf }
// }
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field UrgentReason string dan BackupEmployeeID string pada SubmitInput. Perbarui pemanggilan s.actor untuk memvalidasi keberadaan backupEmployeeID jika diisi (memastikan rekan cadangan adalah karyawan valid). Panggil domain.NewRequest dengan argumen baru. Simpan event/trace submission yang sesuai.

- SubmitInput memiliki field UrgentReason dan BackupEmployeeID
- Service.Submit memvalidasi keberadaan rekan cadangan melalui s.actor jika diisi
- Service.Submit meneruskan nilai urgent_reason dan backup_employee_id ke domain.NewRequest dan s.Store.Create

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Submit:
if in.BackupEmployeeID != "" {
	if _, err := s.actor(ctx, in.BackupEmployeeID); err != nil {
		return domain.LeaveRequest{}, err
	}
}
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
return s.Store.Create(ctx, req, domain.TraceSubmit)
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP error code di HTTP handler

Perbarui fungsi fail() di handler.go untuk memetakan error baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf) ke status http.StatusBadRequest (400) dengan pesan error JSON yang sesuai.

- Permintaan submit cuti mendadak tanpa urgent_reason menghasilkan status HTTP 400
- Permintaan submit cuti mendadak dengan backup_employee_id yang sama dengan pemohon menghasilkan HTTP 400

```go
// Pada handler.go fungsi fail():
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrBackupSelf):
	respondError(w, http.StatusBadRequest, err.Error())
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan LeaveRequest di modul API frontend

Tambahkan properti opsional urgent_reason?: string dan backup_employee_id?: string ke tipe LeaveRequestInput dan properti urgent_reason: string serta backup_employee_id: string | null ke tipe LeaveRequest di api.ts.

- Tipe LeaveRequestInput mencakup urgent_reason dan backup_employee_id
- Tipe LeaveRequest mencakup urgent_reason dan backup_employee_id
- Pemanggilan submitLeaveRequest dapat mengirimkan kedua field tersebut tanpa error kompilasi TypeScript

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
  urgent_reason?: string;
  backup_employee_id?: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar rekan kerja (employees) ke LeaveRequestForm

Perbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace agar menerima prop `employees={employees}`. Hal ini diperlukan agar form pengajuan cuti dapat menampilkan daftar rekan cadangan (backup employee) selain pemohon saat cuti terdeteksi sebagai cuti mendadak.

- LeaveRequestForm menerima prop `employees` dari komponen induk LeaveWorkspace.
- Komponen dapat dirender tanpa error TypeScript.

```tsx
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} employees={employees} onSubmitted={reload} />
              )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan cuti mendadak dan pilihan rekan cadangan pada form pengajuan

Perbarui interface `LeaveRequestFormProps` untuk menambahkan `employees: Employee[]`. Tambahkan state `urgentReason` dan `backupEmployeeId`. Buat fungsi pembantu untuk mendeteksi apakah pengajuan merupakan cuti mendadak (GW-LV-MENDADAK: tanggal mulai kurang dari 3 hari setelah tanggal hari ini). Jika cuti mendadak, tampilkan input LV-023 untuk alasan cuti mendadak (wajib diisi, maksimal 300 karakter) dan pilihan dropdown LV-024 untuk rekan cadangan (hanya menampilkan karyawan selain pemohon `actorId`). Validasi input sebelum mengirimkan data ke API `submitLeaveRequest`.

- Jika tanggal mulai cuti kurang dari 3 hari dari hari pengajuan, field alasan cuti mendadak dan pilihan rekan cadangan muncul di UI.
- Input alasan cuti mendadak memiliki batasan atribut `maxLength={300}` dan validasi wajib diisi.
- Dropdown rekan cadangan hanya berisi karyawan selain pemohon (actorId) dan wajib dipilih jika cuti mendadak.
- Data `urgent_reason` dan `backup_employee_id` dikirimkan ke `submitLeaveRequest`.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

function isUrgentLeave(start: string): boolean {
  if (!start) return false;
  const startDate = new Date(start + "T00:00:00Z");
  const today = new Date();
  const todayUtc = new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()));
  const diffDays = (startDate.getTime() - todayUtc.getTime()) / (1000 * 60 * 60 * 24);
  return diffDays < 3;
}

// Pada LeaveRequestForm:
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");
const isUrgent = isUrgentLeave(startDate);

// Pada submit():
if (isUrgent) {
  if (!urgentReason.trim()) { setError("Alasan cuti mendadak wajib diisi."); return; }
  if (urgentReason.trim().length > 300) { setError("Alasan cuti mendadak maksimal 300 karakter."); return; }
  if (!backupEmployeeId) { setError("Rekan cadangan wajib dipilih."); return; }
}
await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  urgent_reason: isUrgent ? urgentReason.trim() : undefined,
  backup_employee_id: isUrgent ? backupEmployeeId : undefined,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel persetujuan atasan

Perbarui `ReviewItem` untuk menampilkan badge/label cuti mendadak, alasan cuti mendadak (`request.urgent_reason`), dan informasi rekan cadangan (`request.backup_employee_id`) jika ada pada item pengajuan cuti yang sedang ditinjau atasan.

- Jika `request.urgent_reason` terisi, panel menampilkan keterangan alasan cuti mendadak dan ID rekan cadangan.
- Jika bukan cuti mendadak, tampilan panel peninjauan tidak berubah dari sebelumnya.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
              {request.urgent_reason && <span className="leave-tag leave-tag--urgent">Cuti Mendadak</span>}
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {request.urgent_reason && (
              <div className="leave-urgent-box">
                <p><strong>Alasan mendadak:</strong> {request.urgent_reason}</p>
                {request.backup_employee_id && <p><strong>Rekan cadangan:</strong> {request.backup_employee_id}</p>}
              </div>
            )}
          </div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak dan rekan cadangan pada daftar riwayat pengajuan cuti

Perbarui tabel riwayat permintaan cuti pada `LeaveList` untuk menampilkan badge cuti mendadak atau informasi rekan cadangan pada kolom catatan / status jika pengajuan memiliki `urgent_reason`.

- Kolom catatan pada tabel daftar cuti menampilkan keterangan singkat cuti mendadak jika data `urgent_reason` ada pada request.

```tsx
                      <td className="leave-muted">
                        {r.reviewNote || "—"}
                        {r.urgent_reason && (
                          <div className="leave-meta-urgent">
                            <small>Mendadak: {r.urgent_reason}</small>
                          </div>
                        )}
                      </td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk field cuti mendadak, badge, dan box keterangan

Tambahkan class CSS `.leave-tag--urgent`, `.leave-urgent-box`, `.leave-meta-urgent`, dan style pendukung form ketika kondisi cuti mendadak aktif di `frontend/features/leave/leave.css`.

- Class CSS `.leave-tag--urgent`, `.leave-urgent-box`, dan `.leave-meta-urgent` tersedia dan diterapkan pada komponen terkait.
- Tampilan form dan review item tetap konsisten pada berbagai ukuran layar.

```css
.leave-tag--urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  background-color: var(--color-rejected-bg);
  color: var(--color-rejected);
}

.leave-urgent-box {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  font-size: 0.875rem;
  border-left: 3px solid var(--color-rejected);
}

.leave-meta-urgent {
  margin-top: 4px;
  color: var(--color-rejected);
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test NewRequest untuk memvalidasi kasus cuti mendadak dan argumen baru

Perbarui pemanggilan domain.NewRequest pada pengujian yang ada agar menyertakan parameter baru urgentReason dan backupEmployeeID. Tambahkan subtest untuk memverifikasi aturan cuti mendadak: deteksi kondisi mendadak (start < now + 3 hari) yang membutuhkan alasan cuti mendadak (ErrUrgentReasonRequired jika kosong, ErrUrgentReasonTooLong jika > 300 karakter), membutuhkan rekan cadangan (ErrBackupRequired jika kosong), dan melarang penunjukan diri sendiri sebagai rekan cadangan (ErrBackupSelf). Pastikan jika pengajuan bukan cuti mendadak (>= 3 hari), parameter tersebut dapat bernilai kosong tanpa menimbulkan error.

- `go test ./backend/internal/leave/domain/...` lolos tanpa kompilasi error akibat penambahan argumen pada `NewRequest`.
- Kasus start < 3 hari tanpa urgentReason memicu `ErrUrgentReasonRequired`.
- Kasus start < 3 hari dengan urgentReason > 300 karakter memicu `ErrUrgentReasonTooLong`.
- Kasus start < 3 hari tanpa backupEmployeeID memicu `ErrBackupRequired`.
- Kasus start < 3 hari dengan backupEmployeeID sama dengan pemohon memicu `ErrBackupSelf`.
- Pengajuan cuti >= 3 hari tanpa urgentReason dan tanpa backupEmployeeID berhasil dibuat.

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	urgentStart := now.AddDate(0, 0, 2)
	nonUrgentStart := now.AddDate(0, 0, 5)

	_, err := NewRequest(rina, urgentStart, urgentStart, "Acara", "", "e-dimas", now)
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	tooLongReason := strings.Repeat("a", MaxUrgentReasonLength+1)
	_, err = NewRequest(rina, urgentStart, urgentStart, "Acara", tooLongReason, "e-dimas", now)
	if !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	_, err = NewRequest(rina, urgentStart, urgentStart, "Acara", "Keluarga sakit", "", now)
	if !errors.Is(err, ErrBackupRequired) {
		t.Fatalf("want ErrBackupRequired, got %v", err)
	}

	_, err = NewRequest(rina, urgentStart, urgentStart, "Acara", "Keluarga sakit", rina.ID, now)
	if !errors.Is(err, ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}

	got, err := NewRequest(rina, nonUrgentStart, nonUrgentStart, "Acara", "", "", now)
	if err != nil || got.UrgentReason != "" {
		t.Fatalf("non-urgent should allow blank urgent fields: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk memverifikasi validasi rekan cadangan dan input cuti mendadak

Perbarui pemanggilan `Submit` pada `service_test.go` untuk mencakup kasus cuti mendadak. Uji bahwa Service.Submit memanggil aktor cadangan dan mengembalikan error jika rekan cadangan tidak ditemukan di database (`domain.ErrNotFound`). Tambahkan pengujian bahwa SubmitInput yang memiliki urgent_reason dan backup_employee_id yang valid berhasil disimpan bersama trace.

- `go test ./backend/internal/leave/application/...` lolos pengujian.
- Pemberian rekan cadangan yang tidak terdaftar menghasilkan `domain.ErrNotFound`.
- Pengajuan cuti mendadak dengan data lengkap berhasil menyimpan `UrgentReason` dan `BackupEmployeeID`.

```go
func TestSubmitUrgentLeaveSuccessAndBackupValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Rekan cadangan tidak valid
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-11",
		Reason:           "Keluarga",
		UrgentReason:     "Darurat",
		BackupEmployeeID: "e-tidak-ada",
	})
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for invalid backup, got %v", err)
	}

	// Pengajuan cuti mendadak yang valid
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-11",
		Reason:           "Keluarga",
		UrgentReason:     "Keluarga opname",
		BackupEmployeeID: "e-dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != "Keluarga opname" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected leave request data: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk pengujian penanganan error cuti mendadak

Perbarui payload pengujian submit atau tambahkan kasus uji baru di handler_test.go untuk memverifikasi respons HTTP 400 Bad Request ketika input cuti mendadak tidak valid (misal: tanpa alasan mendadak atau tanpa rekan cadangan saat tanggal mulai cuti < 3 hari dari sekarang). Verifikasi juga bahwa pengajuan cuti mendadak yang valid menerima status HTTP 201 Created.

- `go test ./backend/internal/leave/adapter/http/...` lolos.
- Payload cuti mendadak tanpa `urgent_reason` atau `backup_employee_id` menghasilkan HTTP status 400.
- Payload cuti mendadak lengkap menghasilkan HTTP status 201.

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	badPayload := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for missing urgent fields, got %d %v", code, body)
	}

	validUrgent := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x","urgent_reason":"Darurat","backup_employee_id":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validUrgent)
	if code != http.StatusCreated {
		t.Fatalf("want 201 for valid urgent leave, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui store_test.go untuk memverifikasi penyimpanan dan pembacaan kolom urgent_reason dan backup_employee_id

Perbarui pengujian PostgreSQL store untuk memastikan data `urgent_reason` dan `backup_employee_id` tersimpan ke database dan terbaca kembali saat `store.Request` atau `store.Requests` dijalankan. Pastikan constraint database (`leave_requests_urgent_reason_len` dan `leave_requests_backup_not_self`) berfungsi semestinya.

- `go test ./backend/internal/leave/adapter/postgres/...` lolos ketika dijalankan dengan TEST_DATABASE_URL.
- Kolom `urgent_reason` dan `backup_employee_id` tersimpan dan terpindai dengan benar ke struct `LeaveRequest`.

```go
reqUrgent, _ := domain.NewRequest(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), "Alasan cuti", "Alasan darurat", "e-dimas", now)
createdUrgent, err := store.Create(ctx, reqUrgent, domain.TraceSubmit)
if err != nil {
	t.Fatalf("create urgent request: %v", err)
}
loadedUrgent, err := store.Request(ctx, createdUrgent.ID)
if err != nil || loadedUrgent.UrgentReason != "Alasan darurat" || loadedUrgent.BackupEmployeeID != "e-dimas" {
	t.Fatalf("load urgent request mismatch: %+v", loadedUrgent)
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx

Perbarui pengujian LeaveRequestForm untuk mendeteksi alur cuti mendadak

Perbarui komponen `LeaveRequestForm` dalam tes dengan menyediakan prop `employees`. Tambahkan test case untuk pengajuan cuti dengan tanggal mulai kurang dari 3 hari dari tanggal saat ini: pastikan input alasan cuti mendadak dan pilihan rekan cadangan muncul, memicu pesan validasi jika tidak diisi, tidak mengizinkan memilih pemohon sendiri sebagai rekan cadangan, dan mengirimkan field `urgent_reason` serta `backup_employee_id` ke API `submitLeaveRequest`.

- Semua pengujian pada `leave-request-form.test.tsx` lolos vitest.
- Input alasan cuti mendadak dan dropdown rekan cadangan muncul saat tanggal mulai < 3 hari.
- Opsi rekan cadangan tidak menampilkan ID pemohon (`actorId`).
- Form menolak pengajuan jika alasan cuti mendadak kosong atau melebihi 300 karakter.

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("shows urgent leave fields and submits them when leave is under 3 days away", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  const today = new Date();
  const tomorrow = new Date(today);
  tomorrow.setDate(today.getDate() + 1);
  const dateStr = tomorrow.toISOString().slice(0, 10);

  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), dateStr);
  await user.type(screen.getByLabelText("Selesai"), dateStr);
  await user.type(screen.getByLabelText("Alasan"), "Urusan penting");

  expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
  await user.type(screen.getByLabelText(/Alasan Cuti Mendadak/i), "Keluarga sakit");
  await user.selectOptions(screen.getByLabelText(/Rekan Cadangan/i), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    start_date: dateStr,
    urgent_reason: "Keluarga sakit",
    backup_employee_id: "e-dimas",
  }));
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui pengujian LeaveReviewPanel untuk menampilkan badge dan alasan cuti mendadak

Tambahkan pengujian pada `leave-review-panel.test.tsx` untuk memastikan jika sebuah `LeaveRequest` memiliki `urgent_reason` dan `backup_employee_id`, komponen merender badge cuti mendadak beserta teks alasan mendadak dan nama/id rekan cadangan dengan benar.

- Pengujian vitest pada `leave-review-panel.test.tsx` lolos.
- Elemen dengan teks 'Cuti Mendadak' dan isi `urgent_reason` terverifikasi ada dalam DOM bila properti `urgent_reason` terisi.

```tsx
it("renders urgent leave information and backup employee badge", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    urgent_reason: "Ada musibah banjir",
    backup_employee_id: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);
  expect(screen.getByText("Cuti Mendadak")).toBeInTheDocument();
  expect(screen.getByText(/Ada musibah banjir/)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan apakah permintaan cuti normal/non-mendadak memperbolehkan atau melarang input rekan cadangan (backup_employee_id) dan alasan mendadak (urgent_reason).
- BPMN mendefinisikan cuti mendadak jika tanggal mulai kurang dari 3 hari setelah pengajuan, namun tidak menspesifikasikan apakah hari dihitung sebagai hari kalender atau hari kerja.
- Perhitungan selisih 3 hari kalender: apakah 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih 72 jam persis atau selisih tanggal kalender (start_date - submission_date < 3 days) tanpa memperhatikan jam pengajuan.
- BPMN tidak mensyaratkan persetujuan khusus dari rekan cadangan sebelum cuti disetujui, sehingga diasumsikan hanya penunjukan id rekan kerja.
- Apakah nama rekan cadangan perlu disajikan langsung dengan nama karyawan (bukan ID) pada daftar cuti dan review panel? Di layer UI saat ini hanya ID yang tersedia langsung pada objek LeaveRequest kecuali dilakukan pencocokan lookup ke daftar employees.
- Format tanggal lokal vs UTC pada perhitungan selisih 3 hari kalender antara client frontend dan server backend berpotensi menimbulkan perbedaan edge-case di batas pergantian hari (midnight).
