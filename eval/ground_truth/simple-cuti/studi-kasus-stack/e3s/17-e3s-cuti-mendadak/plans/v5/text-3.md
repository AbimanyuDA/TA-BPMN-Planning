# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk mendukung cuti mendadak

Menambahkan kolom `is_urgent` (BOOLEAN DEFAULT FALSE), `urgent_reason` (TEXT DEFAULT ''), dan `backup_employee_id` (TEXT REFERENCES employees(id)) pada tabel `leave_requests`. Menambahkan constraint CHECK untuk memastikan batas karakter alasan mendadak maksimal 300 karakter jika diisi, serta memastikan rekan cadangan bukan pemohon sendiri (`backup_employee_id <> employee_id`).

- Kolom is_urgent, urgent_reason, dan backup_employee_id berhasil ditambahkan ke tabel leave_requests.
- Pelanggaran batas char_length(urgent_reason) > 300 menolak insert/update.
- Mencoba mengisi backup_employee_id yang sama dengan employee_id menolak insert/update.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_urgent_reason_len CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT check_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk kolom cuti mendadak

Menghapus constraint dan kolom `is_urgent`, `urgent_reason`, dan `backup_employee_id` dari tabel `leave_requests` saat migrasi di-rollback.

- Migrasi 000003_urgent_leave.down.sql dapat dieksekusi tanpa error dan mengembalikan skema leave_requests ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_self,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_len,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason,
    DROP COLUMN IF EXISTS is_urgent;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan Create untuk kolom cuti mendadak

Memperbarui konstanta `selectRequest` dan query insert pada fungsi `Create` di adapter Postgres untuk membaca dan menyimpan kolom `is_urgent`, `urgent_reason`, dan `backup_employee_id` (dengan COALESCE atau handling string kosong) serta scan ke struct domain.

- Metode Create menyimpan flag IsUrgent, UrgentReason, dan BackupEmployeeID ke database.
- Metode pembacaan data (Get, List, dll.) memetakan kolom baru ke domain LeaveRequest secara tepat tanpa error scan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_urgent, r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada fungsi Create:
`INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_urgent, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, NULLIF($10, ''))
RETURNING id::text`,
req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
req.IsUrgent, req.UrgentReason, req.BackupEmployeeID
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan fungsi validasi pengajuan cuti

Tambahkan trace constants `TraceUrgentReason` (LV-023) dan `TraceUrgentBackup` (LV-024) bila diperlukan, field `IsUrgent bool`, `UrgentReason string`, dan `BackupEmployeeID string` pada struct `LeaveRequest`. Definisikan `MaxUrgentReasonLength = 300` serta error baru `ErrUrgentReasonRequired`, `ErrUrgentReasonTooLong`, `ErrBackupEmployeeRequired`, dan `ErrBackupEmployeeSelf`. Perbarui fungsi `NewRequest` (atau sediakan fungsi pendukung) agar menghitung apakah cuti bersifat mendadak (`start.Sub(nowDate) < 3*24*time.Hour`). Jika cuti mendadak (`is_urgent`), validasi bahwa `urgent_reason` tidak kosong dan panjang karakternya <= 300 (LV-023), serta `backup_employee_id` tidak kosong dan tidak sama dengan `employee.ID` (LV-024).

- Jika `start` kurang dari 3 hari dari tanggal `now`, `IsUrgent` bernilai `true`.
- Jika `IsUrgent` true dan `urgentReason` kosong, mengembalikan `ErrUrgentReasonRequired`.
- Jika `IsUrgent` true dan panjang `urgentReason` lebih dari 300 karakter, mengembalikan `ErrUrgentReasonTooLong`.
- Jika `IsUrgent` true dan `backupID` kosong, mengembalikan `ErrBackupEmployeeRequired`.
- Jika `IsUrgent` true dan `backupID == employee.ID`, mengembalikan `ErrBackupEmployeeSelf`.
- Jika tanggal mulai 3 hari atau lebih setelah pengajuan, cuti dianggap normal (`IsUrgent` false) dan field tambahan tidak wajib diisi.

```go
const (
	TraceUrgentReason = "LV-023"
	TraceUrgentBackup = "LV-024"
	MaxUrgentReasonLength = 300
)

var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak terlalu panjang")
	ErrBackupEmployeeRequired = errors.New("rekan cadangan wajib ditunjuk")
	ErrBackupEmployeeSelf     = errors.New("rekan cadangan tidak boleh diri sendiri")
)

// NewRequest with urgent leave fields validation
func NewRequest(employee Employee, start, end time.Time, reason string, urgentReason, backupID string, now time.Time) (LeaveRequest, error) {
	// ... existing validations ...
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, start.Location())
	isUrgent := start.Sub(nowDate) < 3*24*time.Hour
	if isUrgent {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urb)) > MaxUrgentReasonLength {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		if strings.TrimSpace(backupID) == "" {
			return LeaveRequest{}, ErrBackupEmployeeRequired
		}
		if backupID == employee.ID {
			return LeaveRequest{}, ErrBackupEmployeeSelf
		}
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now,
		IsUrgent: isUrgent, UrgentReason: strings.TrimSpace(urgentReason), BackupEmployeeID: backupID,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan use case Submit untuk menangani data cuti mendadak

Perbarui struct `SubmitInput` untuk memuat field baru: `UrgentReason string json:"urgent_reason"` dan `BackupEmployeeID string json:"backup_employee_id"`. Pada method `Service.Submit`, teruskan nilai tersebut ke pemanggilan `domain.NewRequest`. Jika pengajuan adalah cuti mendadak, validasi keberadaan karyawan cadangan (`s.actor(ctx, in.BackupEmployeeID)`) sebelum menyimpan permohonan ke store.

- `SubmitInput` dapat membaca atribut `urgent_reason` dan `backup_employee_id`.
- Permintaan cuti mendadak dengan rekan cadangan yang tidak valid/tidak ditemukan mengembalikan error.
- Penyimpanan permohonan berhasil menyimpan status `IsUrgent`, `UrgentReason`, dan `BackupEmployeeID`.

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
	if req.IsUrgent {
		if _, err := s.actor(ctx, req.BackupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Perbarui mapping error handler untuk validasi cuti mendadak

Perbarui fungsi `fail` pada adapter HTTP untuk memetakan error domain terkait cuti mendadak (`ErrUrgentReasonRequired`, `ErrUrgentReasonTooLong`, `ErrBackupEmployeeRequired`, `ErrBackupEmployeeSelf`) ke status HTTP 400 Bad Request dengan payload format `problem` yang seragam.

- Permintaan submit cuti mendadak tanpa `urgent_reason` menghasilkan HTTP 400 dengan code `URGENT_REASON_REQUIRED`.
- Permintaan submit cuti mendadak dengan `urgent_reason` > 300 karakter menghasilkan HTTP 400 dengan code `URGENT_REASON_TOO_LONG`.
- Permintaan submit cuti mendadak tanpa `backup_employee_id` menghasilkan HTTP 400 dengan code `BACKUP_EMPLOYEE_REQUIRED`.
- Permintaan submit cuti mendadak dengan `backup_employee_id` sama dengan pemohon menghasilkan HTTP 400 dengan code `BACKUP_EMPLOYEE_SELF`.

```go
switch {
// ... existing errors ...
case errors.Is(err, domain.ErrUrgentReasonRequired):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."})
case errors.Is(err, domain.ErrUrgentReasonTooLong):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak paling banyak 300 karakter."})
case errors.Is(err, domain.ErrBackupEmployeeRequired):
	respond(w, http.StatusBadRequest, problem{"BACKUP_EMPLOYEE_REQUIRED", "Rekan cadangan wajib ditunjuk untuk cuti mendadak."})
case errors.Is(err, domain.ErrBackupEmployeeSelf):
	respond(w, http.StatusBadRequest, problem{"BACKUP_EMPLOYEE_SELF", "Rekan cadangan harus karyawan lain, bukan pemohon."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe data LeaveRequestInput dan LeaveRequest pada klien API frontend

Perbarui definisi interface `LeaveRequestInput` di `frontend/lib/api.ts` agar menyertakan field opsional `urgent_reason?: string` dan `backup_employee_id?: string`. Perbarui pula interface `LeaveRequest` untuk menyertakan `is_urgent: boolean`, `urgent_reason: string`, dan `backup_employee_id: string`.

- `LeaveRequestInput` memuat `urgent_reason` dan `backup_employee_id` opsional.
- `LeaveRequest` memuat `is_urgent`, `urgent_reason`, dan `backup_employee_id`.
- `submitLeaveRequest` dapat mengirim objek payload dengan atribut baru tanpa type error.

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
  status: LeaveStatus;
  reviewer_id: string;
  review_note: string;
  created_at: string;
  decided_at?: string;
  is_urgent: boolean;
  urgent_reason: string;
  backup_employee_id: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke form pengajuan cuti

Perbarui pemanggilan komponen `LeaveRequestForm` di dalam `LeaveWorkspace` dengan menyertakan prop `employees={employees}` agar form dapat menampilkan opsi pemilihan rekan cadangan selain pemohon.

- Komponen `LeaveRequestForm` menerima prop `employees` dari `LeaveWorkspace` tanpa error TypeScript.
- Daftar karyawan yang dimuat dari `listEmployees()` berhasil diteruskan ke komponen form.

```tsx
<LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={(created) => { setRequests((curr) => [created, ...curr]); reload(); }} />
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan deteksi cuti mendadak dan input alasan mendadak serta rekan cadangan

Perbarui interface `LeaveRequestFormProps` untuk menerima `employees: Employee[]`. Tambahkan state lokal untuk `urgentReason` dan `backupEmployeeId`. Buat fungsi pembantu untuk mendeteksi apakah tanggal cuti berstatus mendadak (selisih tanggal mulai dengan hari ini kurang dari 3 hari). Jika cuti mendadak, tampilkan input alasan cuti mendadak (LV-023: wajib diisi, maksimal 300 karakter) dan pilihan dropdown rekan cadangan (LV-024: wajib dipilih, daftar karyawan tidak menyertakan `actorId`). Validasi input tersebut sebelum memanggil `submitLeaveRequest` dengan field `urgent_reason` dan `backup_employee_id`.

- Ketika tanggal mulai yang dipilih kurang dari 3 hari dari hari ini, form secara dinamis menampilkan bagian input cuti mendadak.
- Form menolak pengiriman dan menampilkan pesan validasi jika cuti mendadak tetapi alasan cuti mendadak kosong atau lebih dari 300 karakter.
- Pilihan rekan cadangan tidak memuat karyawan yang sedang aktif (`actorId`).
- Data `urgent_reason` dan `backup_employee_id` terkirim dengan benar ke fungsi `submitLeaveRequest`.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

// di dalam LeaveRequestForm:
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

const isUrgent = useMemo(() => {
  if (!startDate) return false;
  const start = new Date(startDate);
  const now = new Date();
  const today = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  return (start.getTime() - today.getTime()) < 3 * 24 * 60 * 60 * 1000;
}, [startDate]);

const availableBackups = employees.filter((e) => e.id !== actorId);
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak dan rekan cadangan pada panel peninjauan atasan

Perbarui tampilan item permohonan pada `ReviewItem` untuk menampilkan badge/label penanda jika permohonan merupakan cuti mendadak (`is_urgent`), beserta alasan cuti mendadak (`urgent_reason`) dan ID/nama rekan cadangan (`backup_employee_id`).

- Permintaan cuti yang memiliki `is_urgent: true` menampilkan badge cuti mendadak pada antarmuka peninjauan atasan.
- Alasan cuti mendadak dan info rekan cadangan tampil dengan jelas pada rincian kartu permohonan.

```tsx
<div className="leave-review__details">
  {request.is_urgent && (
    <div className="leave-badge leave-badge--urgent">
      Cuti Mendadak
    </div>
  )}
  <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.is_urgent && (
    <div className="leave-review__urgent-info">
      <p><strong>Alasan Mendadak:</strong> {request.urgent_reason}</p>
      {request.backup_employee_id && (
        <p><strong>Rekan Cadangan:</strong> {request.backup_employee_id}</p>
      )}
    </div>
  )}
</div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak pada tabel daftar permohonan cuti

Perbarui rendering tabel di komponen `LeaveList` untuk menampilkan penanda/badge cuti mendadak di kolom status atau tanggal ketika `r.is_urgent` bernilai true.

- Baris daftar cuti dengan `is_urgent = true` menampilkan tag atau badge mendadak.
- Tampilan tabel tetap rapi dan tidak mengganggu perataan data tabel.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
  {r.is_urgent && <span className="leave-badge leave-badge--urgent">Mendadak</span>}
</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk badge cuti mendadak dan form section cuti mendadak

Tambahkan styling kelas `.leave-badge--urgent` dengan penekanan warna aksen peringatan (warning/amber) dan styling kontainer `.leave-form__urgent` serta `.leave-review__urgent-info` untuk pemisah visual saat cuti mendadak terdeteksi.

- Badge `.leave-badge--urgent` menggunakan skema warna yang konsisten dengan variabel CSS pada `globals.css`.
- Form kontainer `.leave-form__urgent` memberikan pemisah visual yang jelas ketika kondisi cuti mendadak terpenuhi.

```css
.leave-badge--urgent {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-form__urgent {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-pending);
  border-radius: var(--radius);
  background: #fffdfa;
}

.leave-review__urgent-info {
  margin-top: 8px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain NewRequest untuk validasi aturan cuti biasa dan cuti mendadak

Perbarui seluruh pemanggilan domain.NewRequest pada berkas test yang ada agar sesuai dengan tanda tangan baru NewRequest(employee, start, end, reason, urgentReason, backupID, now). Tambahkan kasus uji untuk cuti mendadak (start < now + 3 hari): memverifikasi bahwa is_urgent bernilai true jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, penolakan jika alasan mendadak kosong (ErrUrgentReasonRequired), penolakan jika alasan mendadak lebih dari 300 karakter (ErrUrgentReasonTooLong), penolakan jika rekan cadangan kosong (ErrBackupEmployeeRequired), penolakan jika rekan cadangan adalah pemohon sendiri (ErrBackupEmployeeSelf), serta memastikan bila cuti diajukan >= 3 hari maka is_urgent bernilai false meskipun urgentReason/backupID tidak diisi.

- Semua pengujian pada domain/leave_request_test.go berhasil dikompilasi dan lolos.
- Pengajuan cuti mendadak tanpa alasan mendadak menghasilkan ErrUrgentReasonRequired.
- Pengajuan cuti mendadak dengan alasan melebihi 300 karakter menghasilkan ErrUrgentReasonTooLong.
- Pengajuan cuti mendadak tanpa rekan cadangan menghasilkan ErrBackupEmployeeRequired.
- Pengajuan cuti mendadak dengan rekan cadangan sama dengan ID pemohon menghasilkan ErrBackupEmployeeSelf.
- Pengajuan cuti mendadak yang valid menghasilkan IsUrgent true, UrgentReason terisi, dan BackupEmployeeID terisi.

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	// Cuti mendadak: start 2 hari setelah now
	urgentStart := now.AddDate(0, 0, 2)
	urgentEnd := urgentStart.AddDate(0, 0, 1)

	// Wajib isi alasan mendadak
	_, err := NewRequest(rina, urgentStart, urgentEnd, "Alasan", "", dimas.ID, now)
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Alasan mendadak terlalu panjang (> 300 char)
	longUrgent := strings.Repeat("a", MaxUrgentReasonLength+1)
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", longUrgent, dimas.ID, now)
	if !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// Wajib tunjuk rekan cadangan
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", "Mendadak sakit", "", now)
	if !errors.Is(err, ErrBackupEmployeeRequired) {
		t.Fatalf("want ErrBackupEmployeeRequired, got %v", err)
	}

	// Rekan cadangan tidak boleh diri sendiri
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Alasan", "Mendadak sakit", rina.ID, now)
	if !errors.Is(err, ErrBackupEmployeeSelf) {
		t.Fatalf("want ErrBackupEmployeeSelf, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui pengujian Service.Submit untuk skenario cuti biasa dan cuti mendadak

Perbarui pemanggilan Submit pada service_test.go dengan memperhitungkan field baru pada SubmitInput (UrgentReason dan BackupEmployeeID). Tambahkan unit test untuk memastikan cuti mendadak memvalidasi keberadaan rekan cadangan via s.actor(ctx, in.BackupEmployeeID), memverifikasi bahwa pengajuan cuti mendadak yang valid tersimpan dengan IsUrgent = true beserta UrgentReason dan BackupEmployeeID yang sesuai.

- TestSubmitStoresTheRequestWithItsTrace dan pengujian lama tetap lolos setelah penyesuaian payload SubmitInput.
- Skenario cuti mendadak berhasil tersimpan dengan IsUrgent bernilai true serta rincian alasan dan rekan cadangan yang benar.
- Skenario cuti mendadak dengan BackupEmployeeID tidak terdaftar di sistem gagal dengan ErrNotFound.

```go
func TestSubmitUrgentLeaveSavesProperly(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// now pada mock service diatur ke tanggal tetap, misal 2026-11-10
	in := SubmitInput{
		StartDate:        "2026-11-11", // < 3 hari dari 2026-11-10 -> mendadak
		EndDate:          "2026-11-12",
		Reason:           "Keluarga darurat",
		UrgentReason:     "Harus pulang kampung segera",
		BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsUrgent || got.UrgentReason != "Harus pulang kampung segera" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent fields: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler untuk pengajuan cuti mendadak dan respons validasi problem

Perbarui payload JSON pada TestSubmitThenApprove agar menggunakan tanggal cuti yang tidak mendadak (>= 3 hari ke depan) atau menyediakan urgent_reason dan backup_employee_id. Tambahkan pengujian baru TestSubmitUrgentLeaveValidation yang memanggil endpoint POST /api/v1/leave-requests dengan tanggal mendadak dan memverifikasi pengembalian status 400 Bad Request dengan kode kesalahan 'URGENT_REASON_REQUIRED', 'URGENT_REASON_TOO_LONG', 'BACKUP_EMPLOYEE_REQUIRED', dan 'BACKUP_EMPLOYEE_SELF'.

- Pengujian TestSubmitThenApprove dan test lama tetap berjalan normal.
- Pengujian HTTP memvalidasi kode status 400 dan objek problem JSON yang tepat bila field cuti mendadak tidak valid atau kosong.
- Pengujian HTTP berhasil menghasilkan status 201 Created saat payload cuti mendadak lengkap dan valid.

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Pengajuan mendadak tanpa alasan mendadak -> 400 URGENT_REASON_REQUIRED
	bodyJSON := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Darurat","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusBadRequest || body["code"] != "URGENT_REASON_REQUIRED" {
		t.Fatalf("want 400 URGENT_REASON_REQUIRED, got %d %v", code, body)
	}

	// Pengajuan mendadak valid
	validUrgent := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Darurat","urgent_reason":"Ada musibah","backup_employee_id":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validUrgent)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · fill

Perbarui unit test komponen LeaveRequestForm untuk deteksi dan pengisian form cuti mendadak

Perbarui props pemanggilan komponen <LeaveRequestForm /> pada leave-request-form.test.tsx agar menyertakan mock data daftar karyawan (employees). Tambahkan fungsi helper atau tes untuk menguji kondisi form cuti mendadak: ketika user memilih tanggal mulai < 3 hari dari hari ini, input alasan cuti mendadak dan dropdown pemilihan rekan cadangan wajib muncul; saat diisi dan tombol Ajukan diklik, fungsi submitLeaveRequest dipanggil dengan data urgent_reason dan backup_employee_id.

- Pengujian lama pada leave-request-form.test.tsx tetap lolos dengan passing prop employees.
- Komponen menampilkan form alasan mendadak dan rekan cadangan secara reaktif saat tanggal mulai berjarak kurang dari 3 hari dari hari ini.
- Opsi rekan cadangan tidak menyertakan pemohon sendiri (actorId).
- Pemanggilan api.submitLeaveRequest menyertakan nilai urgent_reason dan backup_employee_id.

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("shows urgent fields and submits when start date is within 3 days", async () => {
  const created = { id: "r2", is_urgent: true } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);

  // Misal tanggal hari ini adalah T, isi start date dengan besok
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const dateStr = tomorrow.toISOString().split("T")[0];

  await user.type(screen.getByLabelText("Mulai"), dateStr);
  await user.type(screen.getByLabelText("Selesai"), dateStr);
  await user.type(screen.getByLabelText("Alasan"), "Urusan mendadak");

  expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
  await user.type(screen.getByLabelText(/Alasan Cuti Mendadak/i), "Keluarga sakit");
  await user.selectOptions(screen.getByLabelText(/Rekan Cadangan/i), "e-dimas");

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgent_reason: "Keluarga sakit",
    backup_employee_id: "e-dimas",
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui unit test LeaveReviewPanel untuk memverifikasi penanda cuti mendadak

Perbarui dan tambahkan test case pada leave-review-panel.test.tsx untuk memverifikasi bahwa ketika suatu permohonan memiliki `is_urgent: true`, panel peninjauan atasan menampilkan badge 'Cuti Mendadak', teks alasan cuti mendadak (`urgent_reason`), serta rekan cadangan (`backup_employee_id`).

- Semua pengujian pada leave-review-panel.test.tsx berjalan tanpa error.
- Item permohonan dengan is_urgent = true menampilkan indikator 'Cuti Mendadak', teks alasan mendadak, dan ID rekan cadangan.

```tsx
it("renders urgent leave badge and details in the review item", () => {
  const urgentReq: api.LeaveRequest = {
    ...base,
    id: "r-urg",
    is_urgent: true,
    urgent_reason: "Rumah kebanjiran",
    backup_employee_id: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[urgentReq]} onDecided={vi.fn()} />);

  expect(screen.getByText("Cuti Mendadak")).toBeInTheDocument();
  expect(screen.getByText(/Rumah kebanjiran/)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN mendefinisikan cuti mendadak jika tanggal mulai kurang dari 3 hari setelah tanggal pengajuan, namun apakah perhitungan '3 hari' mengikutsertakan akhir pekan/hari libur atau hari kalender murni belum dirinci dalam model.
- Perhitungan selisih hari mendadak (< 3 hari) bergantung pada zona waktu server vs zona waktu lokal pengguna; perlu keselarasan basis perbandingan tanggal pengajuan dan tanggal mulai.
- BPMN memodelkan LV-023 dan LV-024 dalam parallel gateway di sisi pemohon setelah call activity atau pengajuan; jika UI menyatukan kedua isian ini di form pengajuan awal saat tanggal mulai mendadak terdeteksi, pastikan validasi backend tetap konsisten apakah form dikirim sekaligus atau bertahap.
- Perhitungan selisih 3 hari pada UI menggunakan zona waktu lokal browser klien, yang berpotensi menghasilkan selisih berbeda jika zona waktu server/UTC berbeda di sekitar pergantian hari. Validasi backend tetap menjadi sumber kebenaran utama.
- Jika penentuan tanggal '3 hari setelah pengajuan' didasarkan pada timezone lokal klien vs UTC server, ada potensi inkonsistensi penentuan cuti mendadak pada pergantian hari di perbatasan zona waktu.
- BPMN tidak mendefinisikan apakah rekan cadangan (backup employee) harus memberikan persetujuan atau konfirmasi sebelum cuti disetujui atasan.
