# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom dan constraint untuk cuti mendadak pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `urgent_reason` (alasan mendadak) dan `backup_employee_id` (rekan cadangan) ke tabel `leave_requests`. Tambahkan CHECK constraint bahwa rekan cadangan tidak boleh merupakan pemohon sendiri (`backup_employee_id <> employee_id`), panjang karakter `urgent_reason` maksimal 300 karakter, dan foreign key `backup_employee_id` mengacu ke tabel `employees(id)`.

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan ke leave_requests.
- Constraint mencegah backup_employee_id sama dengan employee_id.
- Constraint mencegah urgent_reason melebihi 300 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_urgent_reason_len CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT check_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat rollback migrasi untuk kolom cuti mendadak

Buat file down SQL migrasi untuk menghapus kolom `urgent_reason` dan `backup_employee_id` serta constraint terkait dari tabel `leave_requests`.

- File migrasi down dapat dieksekusi tanpa error untuk membatalkan skema pada migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_self,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_len,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri SQL dan mapping field cuti mendadak di store Postgres

Perbarui `selectRequest` dan fungsi `Create` (serta fungsi query lainnya yang membaca leave_requests) agar menyertakan `urgent_reason` dan `backup_employee_id`.

- Store.Create menyimpan urgent_reason dan backup_employee_id ke dalam database.
- Store.GetByID atau query pemanggilan permintaan cuti membaca kolom urgent_reason dan backup_employee_id.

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

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi dan entitas LeaveRequest untuk mendukung cuti mendadak

Tambahkan field dan konstanta untuk penanganan cuti mendadak (LV-023: UrgentReason max 300 char, LV-024: BackupEmployeeID). Tambahkan validasi apakah pengajuan tergolong cuti mendadak (start < submission date + 3 hari). Jika mendadak, validasi bahwa UrgentReason wajib dan maksimal 300 karakter, serta BackupEmployeeID wajib diisi dan tidak boleh sama dengan ID pemohon.

- NewRequest menghasilkan is_urgent=true ketika start date kurang dari 3 hari dari tanggal pengajuan
- NewRequest mengembalikan error jika pengajuan mendadak tidak menyertakan alasan mendadak atau melebihi 300 karakter
- NewRequest mengembalikan error jika rekan cadangan kosong atau sama dengan ID pemohon saat cuti mendadak

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired        = errors.New("rekan cadangan wajib dipilih")
	ErrInvalidBackup        = errors.New("rekan cadangan tidak boleh diri sendiri")
)

type LeaveRequest struct {
	// existing fields...
	IsUrgent         bool      `json:"is_urgent"`
	UrgentReason     string    `json:"urgent_reason,omitempty"`
	BackupEmployeeID string    `json:"backup_employee_id,omitempty"`
}

func IsUrgentLeave(start, now time.Time) bool {
	startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, time.UTC)
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	return startDate.Sub(nowDate) < 3*24*time.Hour
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Service.Submit untuk memproses data cuti mendadak

Perbarui struct SubmitInput agar memuat field `UrgentReason` dan `BackupEmployeeID`. Pada metode `Submit`, teruskan input ini ke fungsi konstruksi/validasi domain `NewRequest`.

- Service.Submit menerima field UrgentReason dan BackupEmployeeID dari SubmitInput
- Service.Submit memvalidasi rekan cadangan dan alasan jika pengajuan tergolong cuti mendadak

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Di dalam Submit:
// req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui error mapping pada handler HTTP untuk error validasi cuti mendadak

Perbarui fungsi `fail` atau mapping error pada HTTP handler agar menangani domain error baru: ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrInvalidBackup dengan status HTTP 400 Bad Request.

- HTTP POST /leave-requests merespon HTTP 400 ketika validasi data cuti mendadak gagal
- Payload response mengikuti struktur response error standar `problem`

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrInvalidBackup):
	respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", err.Error()})
// cases lainnya...
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui antarmuka TypeScript untuk pengajuan cuti

Tambahkan properti opsional `urgent_reason?: string` dan `backup_employee_id?: string` pada tipe `LeaveRequestInput`, serta tambahkan field terkait pada tipe `LeaveRequest` di frontend.

- LeaveRequestInput mendukung field urgent_reason dan backup_employee_id
- Pemanggilan submitLeaveRequest dapat mengirimkan field data cuti mendadak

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
  is_urgent?: boolean;
  urgent_reason?: string;
  backup_employee_id?: string;
  status: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan deteksi cuti mendadak dan input alasan mendadak serta rekan cadangan

Sesuaikan `LeaveRequestForm` agar menerima properti daftar karyawan (selain actor/pemohon) untuk pilihan rekan cadangan. Tambahkan pengecekan apakah tanggal mulai kurang dari 3 hari dari hari ini (cuti mendadak). Jika mendadak, tampilkan input wajib untuk alasan cuti mendadak (LV-023, maks 300 karakter) dan pilihan rekan cadangan (LV-024, karyawan lain). Sertakan data ini saat pemanggilan submitLeaveRequest.

- Field alasan mendadak dan dropdown rekan cadangan muncul jika tanggal mulai < 3 hari dari hari ini.
- Dropdown rekan cadangan mengecualikan pemohon cuti (actorId).
- Alasan mendadak memiliki validasi wajib diisi dan maksimal 300 karakter.

```tsx
export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  const isUrgent = useMemo(() => {
    if (!startDate) return false;
    const today = new Date();
    today.setHours(0,0,0,0);
    const start = new Date(startDate);
    const diffDays = Math.ceil((start.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
    return diffDays < 3;
  }, [startDate]);

  // Di dalam JSX saat isUrgent true:
  {isUrgent && (
    <div className="leave-form__urgent-fields">
      <label>
        Alasan Cuti Mendadak
        <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
      </label>
      <label>
        Rekan Cadangan
        <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
          <option value="">Pilih rekan cadangan...</option>
          {employees.filter((e) => e.id !== actorId).map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
    </div>
  )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke komponen form pengajuan cuti

Perbarui LeaveWorkspace untuk meneruskan daftar karyawan (`employees`) ke `LeaveRequestForm` agar pemohon dapat memilih rekan cadangan saat cuti berstatus mendadak.

- Komponen LeaveRequestForm menerima prop `employees` dari LeaveWorkspace.
- Form dapat merender daftar karyawan dengan benar tanpa error.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={() => reload()}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak pada panel tinjau permintaan cuti

Perbarui `ReviewItem` pada `leave-review-panel.tsx` untuk menampilkan badge/indikator 'Mendadak', alasan mendadak, serta nama rekan cadangan apabila pengajuan cuti merupakan cuti mendadak.

- Permintaan yang bersifat cuti mendadak menampilkan alasan mendadak dan rekan cadangan pada kartu tinjau atasan.
- Permintaan reguler tidak menampilkan elemen cuti mendadak.

```tsx
<div>
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
    {request.isUrgent && <span className="leave-badge-urgent">Mendadak</span>}
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.isUrgent && (
    <div className="leave-review__urgent-details">
      <p><strong>Alasan Mendadak:</strong> {request.urgentReason}</p>
      <p><strong>Rekan Cadangan:</strong> {request.backupEmployeeName || request.backupEmployeeId}</p>
    </div>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk field cuti mendadak dan badge tinjauan

Tambahkan aturan CSS untuk tata letak input cuti mendadak (`.leave-form__urgent-fields`), badge penanda cuti mendadak (`.leave-badge-urgent`), dan tampilan detail cuti mendadak pada kartu tinjauan (`.leave-review__urgent-details`).

- Elemen `.leave-form__urgent-fields` memiliki padding dan border indikator.
- Elemen `.leave-badge-urgent` dan `.leave-review__urgent-details` terender rapi sesuai panduan visual token aplikasi.

```css
.leave-form__urgent-fields {
  display: grid;
  gap: var(--space);
  padding: 12px;
  border-left: 3px solid var(--color-accent);
  background: rgba(0, 0, 0, 0.02);
  border-radius: 4px;
}

.leave-badge-urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  color: #fff;
  background: var(--color-rejected, #dc2626);
}

.leave-review__urgent-details {
  margin-top: 8px;
  font-size: 0.875rem;
  color: var(--color-ink);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk aturan cuti mendadak

Tambahkan unit test di `leave_request_test.go` untuk memverifikasi perhitungan cuti mendadak (kurang dari 3 hari kerja/hari dari tanggal pengajuan), kewajiban alasan mendadak maksimal 300 karakter, dan pemilihan rekan cadangan (tidak boleh diri sendiri).

- Test gagal jika cuti mendadak diajukan tanpa alasan darurat
- Test gagal jika alasan darurat melebihi 300 karakter
- Test gagal jika rekan cadangan adalah pemohon sendiri
- Test berhasil jika cuti mendadak valid dengan alasan darurat dan rekan cadangan yang sah

```go
func TestEmergencyLeaveRules(t *testing.T) {
	reqDate := day(10)
	// Mendadak jika mulai < 3 hari sejak reqDate (misal day 12)
	_, err := NewEmergencyRequest(rina, day(12), day(14), "Alasan", "", "e-budi", reqDate)
	if !errors.Is(err, ErrEmergencyReasonRequired) {
		t.Fatalf("want ErrEmergencyReasonRequired, got %v", err)
	}
	_, err = NewEmergencyRequest(rina, day(12), day(14), "Alasan", "Mendadak", rina.ID, reqDate)
	if !errors.Is(err, ErrInvalidBackup) {
		t.Fatalf("want ErrInvalidBackup, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test application service untuk cuti mendadak dan tracing task

Uji fungsionalitas service `Submit` ketika input mencakup data cuti mendadak (emergency reason & backup employee) serta pastikan penanganan trace event terkait proses paralel/split.

- `service.Submit` berhasil menyimpan permohonan cuti mendadak dengan data darurat
- Validasi error dilempar jika tanggal mulai mendadak tapi data darurat tidak lengkap

```go
func TestSubmitEmergencyLeave(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:       "2026-11-11",
		EndDate:         "2026-11-12",
		Reason:          "Urusan darurat",
		EmergencyReason: "Keluarga sakit mendadak",
		BackupID:        "e-budi",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsEmergency || got.BackupEmployeeID != "e-budi" {
		t.Fatalf("unexpected emergency leave request: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler untuk pengajuan cuti mendadak

Tambahkan skenario pengujian payload HTTP POST `/api/v1/leave-requests` yang memuat field `emergency_reason` dan `backup_employee_id`.

- Endpoint POST /api/v1/leave-requests menghasilkan status 201 Created dengan atribut cuti mendadak
- Menghasilkan error 400 Bad Request jika cuti mendadak tidak menyertakan rekan cadangan atau alasan darurat

```go
func TestSubmitEmergencyLeaveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat","emergencyReason":"Sakit","backupId":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit emergency leave: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · fill

Perbarui form test di frontend untuk mendukung isian cuti mendadak

Perbarui dan tambahkan pengujian React Testing Library untuk LeaveRequestForm saat mendeteksi tanggal mulai cuti mendadak (< 3 hari), sehingga input alasan mendadak dan pilihan rekan cadangan muncul dan wajib diisi.

- Input alasan mendadak dan rekan cadangan muncul saat tanggal mulai kurang dari 3 hari
- Form menolak submit tanpa alasan mendadak dan rekan cadangan pada pengajuan mendadak
- API submitLeaveRequest dipanggil dengan data mendadak yang lengkap

```tsx
it("shows emergency fields when start date is less than 3 days away", async () => {
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  // Asumsikan tanggal dekat dengan hari ini
  await user.type(screen.getByLabelText("Mulai"), "2026-11-02");
  expect(screen.getByLabelText("Alasan Mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan Cadangan")).toBeInTheDocument();
});
```

## Risiko

- Apakah pengajuan cuti non-mendadak boleh memiliki urgent_reason atau backup_employee_id kosong (string kosong/NULL), atau apakah DB constraint harus secara ketat membedakan status mendadak vs tidak?
- Apakah verifikasi ketersediaan atau persetujuan dari rekan cadangan yang ditunjuk (LV-024) perlu dilakukan sebelum review atasan, atau cukup pencatatan ID rekan cadangan saat submit?
- Apakah perhitungan kurang dari 3 hari untuk cuti mendadak menghitung hari kalender atau hari kerja (business days)? Saat ini dihitung berbasis hari kalender sesuai teks anotasi BPMN.
- BPMN memodelkan penulisan alasan dan penunjukan rekan cadangan sebagai parallel gateway (LV-023 dan LV-024), yang di UI disatukan ke dalam formulir cuti mendadak sebelum submit ke backend.
- Apakah perhitungan 'kurang dari 3 hari' dihitung berdasarkan hari kalender (calendar days) atau hari kerja (working days)?
- Apakah daftar rekan cadangan perlu divalidasi ketersediaannya (misal tidak sedang cuti pada periode yang sama) atau hanya sekadar bukan pemohon sendiri?
