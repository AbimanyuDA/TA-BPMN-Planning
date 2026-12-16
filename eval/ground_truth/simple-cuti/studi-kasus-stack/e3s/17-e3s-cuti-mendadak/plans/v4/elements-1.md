# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave_fields.up.sql

Tambah kolom alasan cuti mendadak dan rekan cadangan pada tabel leave_requests

Buat migrasi skema baru untuk menambahkan kolom `urgent_reason` (TEXT, maksimal 300 karakter) dan `backup_employee_id` (TEXT, referensi ke tabel employees) dengan validasi bahwa rekan cadangan tidak boleh sama dengan pemohon cuti.

- Migrasi 000003_urgent_leave_fields.up.sql berhasil dieksekusi tanpa error.
- Mencoba menyimpan urgent_reason lebih dari 300 karakter memicu error CHECK constraint.
- Mencoba menyimpan backup_employee_id yang bernilai sama dengan employee_id memicu error CHECK constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave_fields.down.sql

Hapus kolom alasan cuti mendadak dan rekan cadangan pada migrasi rollback

Buat migrasi rollback untuk membatalkan penambahan kolom `urgent_reason`, `backup_employee_id`, dan constraint `check_backup_not_requester` pada tabel `leave_requests`.

- Migrasi rollback 000003_urgent_leave_fields.down.sql dapat dieksekusi dengan sukses.
- Kolom urgent_reason dan backup_employee_id terhapus dari tabel leave_requests setelah rollback.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan pemetaan field di PostgreSQL adapter

Modifikasi kueri `selectRequest` dan fungsi `Create` (serta pemetaan scan) untuk menyertakan `urgent_reason` dan `backup_employee_id`.

- Fungsi Store.Create menyimpan urgent_reason dan backup_employee_id saat ada nilainya.
- Fungsi Store.Create menyimpan NULL jika urgent_reason atau backup_employee_id kosong (bukan cuti mendadak).
- Kueri selectRequest mengembalikan nilai urgent_reason dan backup_employee_id.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.urgent_reason, ''), COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
	if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text`,
		req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
		req.UrgentReason, req.BackupEmployeeID,
	).Scan(&created.ID); err != nil {
		return err
	}
	return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
})
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi entitas cuti untuk cuti mendadak dan rekan cadangan

Tambahkan konstanta trace baru (TraceUrgentReason = "LV-023", TraceBackupEmployee = "LV-024"), perbarui struktur LeaveRequest dengan field UrgentReason dan BackupEmployeeID, serta modifikasi NewRequest untuk mengevaluasi apakah pengajuan termasuk cuti mendadak (tanggal mulai < 3 hari dari tanggal pengajuan / now). Jika mendadak, validasi bahwa UrgentReason wajib diisi (maksimal 300 karakter) dan BackupEmployeeID wajib diisi serta tidak boleh sama dengan employee pemohon.

- Pengajuan dengan tanggal mulai kurang dari 3 hari dari now tanpa alasan mendadak mengembalikan ErrUrgentReasonRequired.
- Pengajuan mendadak dengan alasan lebih dari 300 karakter mengembalikan ErrUrgentReasonTooLong.
- Pengajuan mendadak dengan BackupEmployeeID kosong mengembalikan ErrBackupRequired.
- Pengajuan mendadak dengan BackupEmployeeID sama dengan Employee.ID mengembalikan ErrInvalidBackupEmployee.
- Pengajuan bukan cuti mendadak tidak mewajibkan UrgentReason dan BackupEmployeeID.

```go
const (
	TraceUrgentReason = "LV-023"
	TraceBackupEmployee = "LV-024"
	MaxUrgentReasonLength = 300
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired        = errors.New("backup employee is required")
	ErrInvalidBackupEmployee = errors.New("backup employee cannot be the applicant")
)

func IsUrgent(start, now time.Time) bool {
	// Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan
	return start.Sub(now) < 3*24*time.Hour
}

// Update NewRequest parameters & checks for urgent leave
if IsUrgent(start, now) {
	urb := strings.TrimSpace(urgentReason)
	if urb == "" {
		return LeaveRequest{}, ErrUrgentReasonRequired
	}
	if len([]rune(urb)) > MaxUrgentReasonLength {
		return LeaveRequest{}, ErrUrgentReasonTooLong
	}
	if backupEmployeeID == "" {
		return LeaveRequest{}, ErrBackupRequired
	}
	if backupEmployeeID == employee.ID {
		return LeaveRequest{}, ErrInvalidBackupEmployee
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk input cuti mendadak

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput, serta teruskan nilai tersebut saat memanggil domain.NewRequest pada Service.Submit.

- Service.Submit mem-parsing dan meneruskan field UrgentReason dan BackupEmployeeID ke domain.NewRequest.
- Jika domain.NewRequest mengembalikan error validasi mendadak, Service.Submit mengembalikan error yang sama.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// di dalam Service.Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe LeaveRequestInput pada frontend api client

Tambahkan properti opsional urgentReason dan backupEmployeeId ke interface LeaveRequestInput yang dikirim ke endpoint POST /leave-requests.

- LeaveRequestInput mendukung properti urgentReason dan backupEmployeeId.
- submitLeaveRequest mengirimkan payload JSON yang mencakup field baru ke endpoint /leave-requests.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 Ajukan permintaan cuti (termasuk LV-023 dan LV-024 jika mendadak) */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan cuti mendadak dan pemilihan rekan cadangan pada form pengajuan cuti

Perbarui komponen LeaveRequestForm untuk mendeteksi apakah pengajuan merupakan cuti mendadak (kurang dari 3 hari dari hari ini). Jika mendadak, tampilkan input wajib untuk alasan mendadak (LV-023, maks 300 karakter) dan input/pilihan rekan cadangan (LV-024, tidak boleh sama dengan actorId). Validasi nilai kedua input sebelum memanggil submitLeaveRequest.

- Jika startDate kurang dari 3 hari dari hari ini, kolom alasan mendadak dan rekan cadangan muncul
- Alasan cuti mendadak dibatasi maksimal 300 karakter dan tidak boleh kosong saat diajukan
- Rekan cadangan tidak dapat memilih actorId diri sendiri

```tsx
const isUrgent = startDate ? (new Date(startDate).setHours(0,0,0,0) - new Date().setHours(0,0,0,0)) / 86400000 < 3 : false;
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

if (isUrgent) {
  if (!urgentReason.trim()) {
    setError("Alasan cuti mendadak wajib diisi.");
    return;
  }
  if (!backupEmployeeId || backupEmployeeId === actorId) {
    setError("Rekan cadangan harus dipilih dan bukan diri sendiri.");
    return;
  }
}
// diteruskan pada payload submitLeaveRequest: { startDate, endDate, reason, urgentReason: isUrgent ? urgentReason : undefined, backupEmployeeId: isUrgent ? backupEmployeeId : undefined }
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan alasan mendadak dan rekan cadangan pada panel peninjauan cuti

Perbarui komponen ReviewItem untuk menampilkan informasi tambahan terkait permohonan cuti mendadak (alasan mendadak dan nama rekan cadangan) jika data tersebut tersedia pada request yang sedang direview.

- Informasi alasan cuti mendadak dan rekan cadangan muncul pada item ulasan jika request memilikinya
- Item ulasan untuk pengajuan cuti biasa (tidak mendadak) tetap tampil seperti semula

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.urgentReason && (
    <div className="leave-urgent-box">
      <p><strong>Alasan Mendadak:</strong> {request.urgentReason}</p>
      {request.backupEmployeeName && <p><strong>Rekan Cadangan:</strong> {request.backupEmployeeName}</p>}
    </div>
  )}
</div>
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk field cuti mendadak dan penanda alasan darurat

Tambahkan selector kelas .leave-urgent-box dan styling terkait field cuti mendadak pada form pengajuan serta panel review agar terlihat kontras dan rapi sesuai desain yang ada.

- Elemen dengan kelas .leave-urgent-box memiliki border aksen di sisi kiri dan latar belakang yang kontras
- Tampilan form input alasan cuti mendadak dan dropdown rekan cadangan selaras dengan input form yang sudah ada

```css
.leave-urgent-box {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-surface-muted, #f8f9fa);
  border-left: 3px solid var(--color-accent);
  border-radius: 4px;
  font-size: 0.875rem;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestUrgentValidation

Tambah pengujian unit untuk validasi cuti mendadak pada NewRequest

Menambahkan test case untuk memastikan bahwa pengajuan cuti mendadak (kurang dari 3 hari dari tanggal pengajuan / now) wajib menyertakan alasan cuti mendadak (maksimal 300 karakter) dan rekan cadangan yang bukan merupakan pemohon sendiri.

- Pengujian memverifikasi error ketika rekan cadangan sama dengan ID pemohon
- Pengujian memverifikasi error ketika alasan cuti mendadak kosong saat start date < 3 hari
- Pengujian memverifikasi pembuatan leave request berhasil ketika parameter cuti mendadak valid

```go
func TestNewRequestUrgentValidation(t *testing.T) {
	urgentStart := now.AddDate(0, 0, 2)
	// Rekan cadangan tidak boleh diri sendiri
	_, err := NewRequest(rina, urgentStart, urgentStart, "Alasan", now, WithUrgentDetails(rina.ID, "Alasan mendadak"))
	if !errors.Is(err, ErrInvalidBackupEmployee) {
		t.Fatalf("want ErrInvalidBackupEmployee, got %v", err)
	}
	// Alasan mendadak wajib diisi
	_, err = NewRequest(rina, urgentStart, urgentStart, "Alasan", now, WithUrgentDetails("e-budi", ""))
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}
	// Sukses jika valid
	got, err := NewRequest(rina, urgentStart, urgentStart, "Alasan", now, WithUrgentDetails("e-budi", "Ada urusan darurat"))
	if err != nil || got.BackupEmployeeID != "e-budi" || got.UrgentReason != "Ada urusan darurat" {
		t.Fatalf("unexpected result: %+v, %v", got, err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeaveRequest

Tambah unit test submit pada service untuk alur cuti mendadak

Menambahkan pengujian pada Submit service saat payload mencakup input cuti mendadak (urgentReason dan backupEmployeeId) untuk memastikan data tersimpan dengan benar di store.

- Pengujian memvalidasi bahwa SubmitInput dengan UrgentReason dan BackupEmployeeID berhasil diproses tanpa error
- Data permintaan cuti yang tersimpan memuat BackupEmployeeID dan UrgentReason yang sesuai

```go
func TestSubmitUrgentLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inp := SubmitInput{
		StartDate:        "2026-11-18",
		EndDate:          "2026-11-19",
		Reason:           "Acara darurat",
		UrgentReason:     "Keluarga sakit",
		BackupEmployeeID: "e-budi",
	}
	got, err := svc.Submit(context.Background(), "e-rina", inp)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.BackupEmployeeID != "e-budi" || got.UrgentReason != "Keluarga sakit" {
		t.Fatalf("unexpected urgent fields: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveRequestHTTP

Tambah pengujian HTTP handler untuk endpoint pengajuan cuti mendadak

Memperluas atau menambahkan pengujian HTTP POST /api/v1/leave-requests untuk menangani field cuti mendadak serta memvalidasi respons status HTTP 201 Created.

- Handler merespons HTTP 201 Created saat payload JSON memuat field cuti mendadak
- Data respon mencerminkan field urgentReason dan backupEmployeeId yang dikirim

```go
func TestSubmitUrgentLeaveRequestHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-18","endDate":"2026-11-19","reason":"Urusan","urgentReason":"Mendadak","backupEmployeeId":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit urgent: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgentReason"] != "Mendadak" || data["backupEmployeeId"] != "e-budi" {
		t.Fatalf("unexpected payload returned: %v", data)
	}
}
```

## S13 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe

Tambah pengujian UI form untuk field cuti mendadak

Menambahkan test case pada form pengajuan cuti ketika tanggal mulai < 3 hari dari sekarang. Menguji validasi form bahwa alasan cuti mendadak wajib dan rekan cadangan harus dipilih serta tidak boleh diri sendiri.

- Input alasan mendadak dan rekan cadangan muncul saat tanggal mulai kurang dari 3 hari
- Form mengirimkan urgentReason dan backupEmployeeId ke submitLeaveRequest saat disubmit

```tsx
it("shows urgent fields and submits when start date is less than 3 days away", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-18");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");

  expect(screen.getByLabelText("Alasan Cuti Mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan Cadangan")).toBeInTheDocument();

  await user.type(screen.getByLabelText("Alasan Cuti Mendadak"), "Ada kabar duka");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-budi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgentReason: "Ada kabar duka",
    backupEmployeeId: "e-budi",
  }));
});
```

## Risiko

- Apakah cuti mendadak wajib memiliki nilai urgent_reason dan backup_employee_id di tingkat database CHECK constraint, atau hanya divalidasi pada business logic/usecase? Karena kondisi cuti biasa tidak memerlukan kedua kolom tersebut, kolom dibuat NULLable.
- Apakah rekan cadangan harus berstatus karyawan aktif atau memiliki batasan role tertentu selain bukan pemohon?
- Apakah 'kurang dari 3 hari' dihitung berdasarkan selisih jam presisi (72 jam) atau selisih kalender (start date minus today date)?
- Daftar karyawan untuk pemilihan rekan cadangan (LV-024) belum tersedia secara eksplisit di komponen props LeaveRequestForm, sehingga memerlukan data list rekan kerja dari layer API/state.
- Bagaimana penghitungan selisih hari pengajuan ditentukan apakah menggunakan hari kerja (working days) atau hari kalender (calendar days) belum dijelaskan dalam BPMN.
