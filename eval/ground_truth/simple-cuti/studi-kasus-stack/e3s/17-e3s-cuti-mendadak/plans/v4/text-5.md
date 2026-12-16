# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom cuti mendadak ke tabel leave_requests

Buat migrasi skema database baru untuk menambahkan kolom `is_urgent` (boolean), `urgent_reason` (text nullable dengan batasan panjang maksimal 300 karakter), dan `backup_employee_id` (foreign key ke employees) beserta batasan integritas data bahwa rekan cadangan tidak boleh merupakan pemohon sendiri.

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa error.
- Penyimpanan baris dengan is_urgent = TRUE mewajibkan urgent_reason (1-300 karakter) dan backup_employee_id.
- Foreign key backup_employee_id menolak id karyawan yang sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id),
    ADD CONSTRAINT check_urgent_requirements CHECK (
        (NOT is_urgent AND urgent_reason IS NULL AND backup_employee_id IS NULL) OR
        (is_urgent AND urgent_reason IS NOT NULL AND backup_employee_id IS NOT NULL)
    );
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Rollback kolom cuti mendadak dari tabel leave_requests

Buat migrasi rollback untuk menghapus kolom `is_urgent`, `urgent_reason`, dan `backup_employee_id` beserta batasan terkait dari tabel leave_requests.

- Migrasi 000003_urgent_leave.down.sql dapat dieksekusi dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_urgent_requirements,
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason,
    DROP COLUMN IF EXISTS is_urgent;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan adapter postgres untuk field cuti mendadak

Perbarui query konstanta `selectRequest` dan fungsi `Create` (serta pemindaian baris di repository) agar menyertakan kolom `is_urgent`, `urgent_reason`, dan `backup_employee_id` saat membaca dan menyimpan data pengajuan cuti.

- Penyimpanan entitas cuti mendadak melalui Store.Create berhasil menyimpan is_urgent, urgent_reason, dan backup_employee_id ke PostgreSQL.
- Store membaca kembali nilai is_urgent, urgent_reason, dan backup_employee_id dengan tepat.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_urgent, COALESCE(r.urgent_reason, ''), COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_urgent, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''), NULLIF($10, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain NewRequest dan entitas LeaveRequest untuk mendukung cuti mendadak

Tambahkan konstanta batas karakter alasan mendadak (MaxEmergencyReasonLength = 300), error baru (ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, ErrBackupRequired, ErrBackupSelf), field baru pada LeaveRequest (IsEmergency, EmergencyReason, BackupEmployeeID), serta parameter/validasi cuti mendadak di NewRequest: jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan (now), maka alasan mendadak wajib diisi (<= 300 karakter) dan rekan cadangan harus diisi serta bukan pemohon sendiri.

- Jika pengajuan memiliki start date kurang dari 3 hari dari now dan emergencyReason kosong, mengembalikan ErrEmergencyReasonRequired
- Jika emergencyReason melebihi 300 karakter, mengembalikan ErrEmergencyReasonTooLong
- Jika cuti mendadak dan backupEmployeeID kosong atau sama dengan employee.ID, mengembalikan error yang sesuai
- Jika pengajuan >= 3 hari, IsEmergency bernilai false dan tidak mewajibkan alasan mendadak maupun rekan cadangan

```go
const MaxEmergencyReasonLength = 300

var (
	ErrEmergencyReasonRequired = errors.New("alasan mendadak wajib diisi")
	ErrEmergencyReasonTooLong  = errors.New("alasan mendadak terlalu panjang")
	ErrBackupRequired         = errors.New("rekan cadangan wajib dipilih")
	ErrBackupSelf             = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func IsEmergencyLeave(start, now time.Time) bool {
	// Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan
	startDay := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, time.UTC)
	nowDay := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	return startDay.Sub(nowDay) < 3*24*time.Hour
}

func NewRequest(employee Employee, start, end time.Time, reason string, emergencyReason string, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar tetap berjalan ...
	isEmergency := IsEmergencyLeave(start, now)
	if isEmergency {
		emergencyReason = strings.TrimSpace(emergencyReason)
		if emergencyReason == "" {
			return LeaveRequest{}, ErrEmergencyReasonRequired
		}
		if len([]rune(emergencyReason)) > MaxEmergencyReasonLength {
			return LeaveRequest{}, ErrEmergencyReasonTooLong
		}
		backupEmployeeID = strings.TrimSpace(backupEmployeeID)
		if backupEmployeeID == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
		if backupEmployeeID == employee.ID {
			return LeaveRequest{}, ErrBackupSelf
		}
	}
	return LeaveRequest{
		EmployeeID:       employee.ID,
		EmployeeName:     employee.Name,
		StartDate:        start,
		EndDate:          end,
		Days:             days,
		Reason:           reason,
		IsEmergency:      isEmergency,
		EmergencyReason:  emergencyReason,
		BackupEmployeeID: backupEmployeeID,
		Status:           StatusSubmitted,
		CreatedAt:        now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Service.Submit untuk memproses data cuti mendadak

Tambahkan field EmergencyReason dan BackupEmployeeID ke struct SubmitInput. Validasi bahwa jika backupEmployeeID diisi, karyawan rekan cadangan tersebut memang valid dan terdaftar melalui s.Store/s.actor. Panggil domain.NewRequest dengan argumen baru.

- SubmitInput menerima field emergency_reason dan backup_employee_id dari JSON
- Pemanggilan Submit dengan cuti mendadak meneruskan data ke domain.NewRequest
- Jika backup_employee_id diisi namun tidak ditemukan, service mengembalikan error karyawan tidak ditemukan

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	EmergencyReason  string `json:"emergency_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Submit is LV-001 (Ajukan permintaan cuti).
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
	if in.BackupEmployeeID != "" {
		if _, err := s.actor(ctx, in.BackupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.EmergencyReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui LeaveRequestInput dan tipe LeaveRequest pada klien frontend

Tambahkan field emergency_reason dan backup_employee_id (opsional atau wajib pada saat cuti mendadak) pada tipe LeaveRequestInput serta field is_emergency, emergency_reason, dan backup_employee_id pada interface LeaveRequest.

- LeaveRequestInput menyertakan field emergency_reason dan backup_employee_id
- Fungsi submitLeaveRequest dapat mengirim payload JSON yang memuat field cuti mendadak

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  emergency_reason?: string;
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
  is_emergency: boolean;
  emergency_reason?: string;
  backup_employee_id?: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  created_at: string;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan deteksi cuti mendadak dan input alasan mendadak serta rekan cadangan

Sesuaikan LeaveRequestForm agar menerima prop employees (atau mengambil daftar karyawan untuk rekan cadangan). Hitung apakah cuti tergolong mendadak (tanggal mulai kurang dari 3 hari dari hari ini). Jika mendadak, tampilkan input alasan cuti mendadak (maksimal 300 karakter, wajib) dan dropdown pilihan rekan cadangan (karyawan lain selain pemohon). Kirim payload baru ke API saat submit.

- Ketika tanggal mulai kurang dari 3 hari dari hari pengajuan, field 'Alasan Cuti Mendadak' dan 'Rekan Cadangan' muncul di form.
- Input alasan mendadak memiliki batasan atribut maxLength={300} dan divalidasi wajib diisi jika mendadak.
- Dropdown rekan cadangan hanya berisi daftar karyawan lain dan tidak memuat nama pemohon (actorId).
- Form dapat disubmit dengan payload baru ke backend tanpa error ketika data valid.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const isUrgent = useMemo(() => {
    if (!startDate) return false;
    const diffTime = new Date(startDate).setHours(0,0,0,0) - new Date().setHours(0,0,0,0);
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
    return diffDays < 3;
  }, [startDate]);

  const otherEmployees = employees.filter((e) => e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) return setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    if (isUrgent && !urgentReason.trim()) return setError("Alasan cuti mendadak wajib diisi.");
    if (isUrgent && !backupEmployeeId) return setError("Rekan cadangan wajib dipilih.");
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate, endDate, reason,
        urgentReason: isUrgent ? urgentReason : undefined,
        backupEmployeeId: isUrgent ? backupEmployeeId : undefined,
      });
      setStartDate(""); setEndDate(""); setReason(""); setUrgentReason(""); setBackupEmployeeId("");
      onSubmitted(created);
    } catch (e) { setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi."); }
    finally { setSending(false); }
  }
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui LeaveWorkspace untuk meneruskan state employees ke komponen LeaveRequestForm sebagai prop pendukung pemilihan rekan cadangan.

- LeaveRequestForm menerima array employees dari LeaveWorkspace.
- Pilihan rekan cadangan di form cuti terisi sesuai daftar karyawan yang berhasil dimuat.

```tsx
  return (
    <main className="leave-page">
      <header className="leave-header">
        {/* ... existing header ... */}
      </header>
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
        <div className="leave-stack">
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveList title="Permintaan saya" requests={myRequests} />
        </div>
      </div>
    </main>
  );
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak dan rekan cadangan pada panel peninjauan atasan

Perbarui ReviewItem pada LeaveReviewPanel agar menampilkan label/informasi alasan mendadak dan nama rekan cadangan jika pengajuan merupakan cuti mendadak.

- Jika pengajuan memiliki urgentReason, ditampilkan penanda atau informasi alasan mendadak.
- Nama rekan cadangan ditampilkan jika tersedia pada data review item.

```tsx
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari
          {request.urgentReason && <span className="leave-badge leave-badge--urgent">Mendadak</span>}
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.urgentReason && (
          <div className="leave-review__urgent">
            <p><strong>Alasan mendadak:</strong> {request.urgentReason}</p>
            {request.backupEmployeeName && <p><strong>Rekan cadangan:</strong> {request.backupEmployeeName}</p>}
          </div>
        )}
      </div>
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk penanda cuti mendadak dan blok detail tambahan

Tambahkan class CSS pendukung pada leave.css seperti .leave-badge--urgent dan .leave-review__urgent serta styling pembungkus input cuti mendadak.

- Badge urgent memiliki latar dan warna teks yang kontras serta sesuai tema UI.
- Blok keterangan alasan mendadak dan rekan cadangan tampil rapi dengan margin dan border yang jelas.

```css
.leave-badge--urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  background: #fee2e2;
  color: #b91c1c;
}

.leave-review__urgent {
  margin-top: 8px;
  padding: 8px 12px;
  border-left: 3px solid #b91c1c;
  background: var(--color-surface);
  font-size: 0.875rem;
  display: grid;
  gap: 4px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk aturan cuti mendadak

Tambahkan pengujian aturan cuti mendadak (GW-LV-MENDADAK) pada unit test domain. Pengujian mencakup: jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, maka pengajuan dianggap mendadak dan membutuhkan alasan mendadak (LV-023, maks 300 karakter) serta rekan cadangan (LV-024, tidak boleh pemohon sendiri). Pastikan juga pengujian cuti biasa (>= 3 hari) tetap berjalan tanpa field tambahan tersebut.

- Test mendeteksi kegagalan jika cuti kurang dari 3 hari diajukan tanpa alasan mendadak atau rekan cadangan.
- Test memvalidasi bahwa rekan cadangan tidak boleh merupakan pemohon itu sendiri.
- Semua test di leave_request_test.go lulus dijalankan.

```go
func TestNewRequestSuddenLeaveValidation(t *testing.T) {
	suddenStart := now.AddDate(0, 0, 2)
	// Missing sudden reason or backup employee when sudden
	_, err := NewRequest(rina, suddenStart, suddenStart, "Acara", now, "", "")
	if !errors.Is(err, ErrSuddenLeaveFieldsRequired) {
		t.Fatalf("want ErrSuddenLeaveFieldsRequired, got %v", err)
	}
	// Backup cannot be the applicant
	_, err = NewRequest(rina, suddenStart, suddenStart, "Acara", now, "Alasan mendadak", rina.ID)
	if !errors.Is(err, ErrBackupCannotBeApplicant) {
		t.Fatalf("want ErrBackupCannotBeApplicant, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui application service test untuk payload cuti mendadak

Perbarui test Submit di service_test.go agar menguji skenario cuti mendadak dan pemetaan field sudden reason serta backup employee ke dalam store, serta mencatat trace gateway atau task yang sesuai.

- Pengujian berhasil memverifikasi bahwa pengajuan cuti mendadak tersimpan dengan atribut is_sudden, sudden_reason, dan backup_employee_id yang benar.
- go test ./backend/internal/leave/application/... lulus tanpa error.

```go
func TestSubmitSuddenLeavePassesFields(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:      now.AddDate(0, 0, 1).Format("2006-01-02"),
		EndDate:        now.AddDate(0, 0, 2).Format("2006-01-02"),
		Reason:         "Urusan darurat",
		SuddenReason:   "Keperluan mendesak",
		BackupEmployee: "e-tono",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsSudden || got.BackupEmployeeID != "e-tono" {
		t.Fatalf("expected sudden leave with backup employee, got %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Sesuaikan handler HTTP test untuk mendukung field cuti mendadak

Tambahkan pengujian HTTP endpoint POST /api/v1/leave-requests ketika request body menyertakan field cuti mendadak (suddenReason dan backupEmployeeId) saat tanggal mulai berjarak kurang dari 3 hari.

- Endpoint POST /api/v1/leave-requests merespons 201 Created dengan body memuat data cuti mendadak.
- go test ./backend/internal/leave/adapter/http/... berhasil.

```go
func TestSubmitSuddenLeaveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-18","endDate":"2026-11-19","reason":"Emergency","suddenReason":"Keluarga sakit","backupEmployeeId":"e-tono"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("expected 201 Created, got %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah unit test frontend untuk form input alasan mendadak dan rekan cadangan

Perbarui frontend test untuk memeriksa kemunculan input alasan cuti mendadak dan rekan cadangan jika tanggal mulai yang dipilih kurang dari 3 hari dari hari ini, serta verifikasi pengiriman payload tersebut ke fungsi submitLeaveRequest.

- Test memastikan form menampilkan field alasan mendadak dan pilihan rekan cadangan jika cuti mendadak.
- Test memverifikasi payload dikirim lengkap ke fungsi API.
- npm run test / vitest berjalan sukses.

```tsx
it("shows and submits sudden leave fields when startDate is less than 3 days away", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-18");
  await user.type(screen.getByLabelText("Alasan"), "Darurat");
  expect(screen.getByLabelText(/Alasan Mendadak/i)).toBeInTheDocument();
  await user.type(screen.getByLabelText(/Alasan Mendadak/i), "Mobil mogok");
  await user.selectOptions(screen.getByLabelText(/Rekan Cadangan/i), "e-tono");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    suddenReason: "Mobil mogok",
    backupEmployeeId: "e-tono"
  }));
});
```

## Risiko

- Apakah pengajuan cuti yang bukan mendadak diizinkan secara opsional menyertakan rekan cadangan (backup_employee_id), ataukah secara ketat dilarang sebagaimana dimodelkan di check constraint?
- Apakah penentuan pengajuan cuti mendadak (kurang dari 3 hari dari tanggal pengajuan) dihitung berdasarkan hari kalender murni atau hari kerja sistem?
- Apakah tugas LV-023 (Tulis alasan cuti mendadak) dan LV-024 (Tunjuk rekan cadangan) diisi langsung dalam form pengajuan awal (LV-001) atau melalui antarmuka tugas terpisah setelah pengajuan dibuat?
- Apakah rekan cadangan harus memiliki peran (Role) tertentu selain karyawan lain yang bukan pemohon?
- Bagaimana aturan penghitungan 'kurang dari 3 hari' dihitung dalam timezone pemohon vs server: apakah menghitung hari kalender murni atau 72 jam penuh?
- Apakah perhitungan 3 hari untuk cuti mendadak memperhitungkan hari kerja atau hari kalender belum didefinisikan secara eksplisit di diagram BPMN.
