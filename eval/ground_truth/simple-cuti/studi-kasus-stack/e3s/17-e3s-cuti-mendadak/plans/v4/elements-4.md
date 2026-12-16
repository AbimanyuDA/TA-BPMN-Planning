# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave_fields.up.sql

Tambah kolom dan batasan untuk cuti mendadak dan rekan cadangan

Buat migrasi SQL baru untuk menambahkan kolom emergency_reason dan backup_employee_id pada tabel leave_requests, serta constraint bahwa pemohon tidak boleh menjadi rekan cadangan sendiri dan panjang emergency_reason maksimal 300 karakter.

- Migrasi 000003 up dapat dieksekusi tanpa error.
- Kolom emergency_reason dan backup_employee_id ada pada tabel leave_requests.
- Constraint menolak emergency_reason dengan panjang lebih dari 300 karakter.
- Constraint menolak backup_employee_id yang bernilai sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_emergency_reason_len CHECK (char_length(emergency_reason) <= 300),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave_fields.down.sql

Rollback kolom dan batasan cuti mendadak

Buat migrasi rollback SQL untuk menghapus kolom emergency_reason, backup_employee_id, beserta batasan yang dibuat di skrip up.

- Migrasi 000003 down dapat dieksekusi tanpa error dan mengembalikan skema leave_requests ke versi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP CONSTRAINT IF EXISTS check_emergency_reason_len,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri SELECT dan INSERT Store PostgreSQL dengan data cuti mendadak

Perbarui konstanta selectRequest dan pemanggilan INSERT pada metode Create agar menyertakan kolom emergency_reason dan backup_employee_id (serta scanning saat read).

- Store.Create berhasil menyimpan record dengan backup_employee_id dan emergency_reason.
- Store.Create menyimpan NULL jika backup_employee_id kosong.
- Fungsi query dan pemindaian (scan) query baris leave request menyertakan nilai backup_employee_id dan emergency_reason.

```go
// In const selectRequest:
// SELECT ..., COALESCE(r.backup_employee_id, ''), r.emergency_reason ...

// In Store.Create:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, backup_employee_id, emergency_reason)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), $9)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.BackupEmployeeID, req.EmergencyReason,
).Scan(&created.ID); err != nil {
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi domain untuk cuti mendadak dan rekan cadangan

Tambahkan trace constants untuk LV-023 dan LV-024, error baru untuk cuti mendadak (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf), field UrgentReason dan BackupEmployeeID pada LeaveRequest, serta aturan gateway GW-LV-MENDADAK pada NewRequest (jika start < now + 3 hari, alasan mendadak wajib <= 300 char dan rekan cadangan wajib bukan pemohon).

- NewRequest menghasilkan ErrUrgentReasonRequired jika cuti < 3 hari dari now dan urgentReason kosong.
- NewRequest menghasilkan ErrUrgentReasonTooLong jika cuti < 3 hari dari now dan panjang urgentReason > 300 karakter.
- NewRequest menghasilkan ErrBackupRequired jika cuti < 3 hari dari now dan backupID kosong.
- NewRequest menghasilkan ErrBackupSelf jika cuti < 3 hari dari now dan backupID sama dengan employee.ID.

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent leave reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent leave reason too long")
	ErrBackupRequired       = errors.New("backup employee is required")
	ErrBackupSelf           = errors.New("backup employee cannot be requester")
)

// Pada NewRequest(employee Employee, start, end time.Time, reason string, urgentReason, backupID string, now time.Time):
reqDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, start.Location())
isUrgent := startDate.Before(reqDate.AddDate(0, 0, 3))
if isUrgent {
	urgentReason = strings.TrimSpace(urgentReason)
	if urgentReason == "" {
		return LeaveRequest{}, ErrUrgentReasonRequired
	}
	if len([]rune(urgentReason)) > 300 {
		return LeaveRequest{}, ErrUrgentReasonTooLong
	}
	backupID = strings.TrimSpace(backupID)
	if backupID == "" {
		return LeaveRequest{}, ErrBackupRequired
	}
	if backupID == employee.ID {
		return LeaveRequest{}, ErrBackupSelf
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Submit application service

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput, serta teruskan nilai tersebut ke pemanggilan domain.NewRequest.

- SubmitInput menerima UrgentReason dan BackupEmployeeID.
- Method Submit memanggil NewRequest dengan menyertakan UrgentReason dan BackupEmployeeID.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput di API client frontend

Tambahkan properti opsional urgentReason dan backupEmployeeId pada LeaveRequestInput agar mendukung alur cuti mendadak pada task LV-023 dan LV-024.

- Interface LeaveRequestInput memiliki field opsional urgentReason dan backupEmployeeId bertipe string.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah kolom alasan cuti mendadak dan rekan cadangan pada form pengajuan

Deteksi apakah tanggal mulai kurang dari 3 hari dari tanggal saat ini (cuti mendadak). Jika mendadak, tampilkan input wajib alasan cuti mendadak (maks 300 karakter) dan input id/nama rekan cadangan (bukan pemohon/actorId). Kirim field baru tersebut ke submitLeaveRequest dan validasi di sisi klien.

- Ketika tanggal mulai < 3 hari dari hari ini, input alasan cuti mendadak dan rekan cadangan muncul
- Form tidak dapat dikirim jika cuti mendadak namun alasan mendadak kosong atau melebihi 300 karakter
- Form menolak jika rekan cadangan yang dipilih adalah diri sendiri (actorId)
- Payload submitLeaveRequest memuat data suddenReason dan backupEmployeeId saat kondisi mendadak terpenuhi

```tsx
const isSudden = startDate ? (new Date(startDate).getTime() - new Date().setHours(0,0,0,0)) / (1000 * 60 * 60 * 24) < 3 : false;
const [suddenReason, setSuddenReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

// saat submit:
if (isSudden) {
  if (!suddenReason.trim() || suddenReason.length > 300) {
    setError("Alasan cuti mendadak wajib diisi maksimal 300 karakter.");
    return;
  }
  if (!backupEmployeeId || backupEmployeeId === actorId) {
    setError("Rekan cadangan harus dipilih dan tidak boleh diri sendiri.");
    return;
  }
}
await submitLeaveRequest(actorId, { startDate, endDate, reason, suddenReason: isSudden ? suddenReason : undefined, backupEmployeeId: isSudden ? backupEmployeeId : undefined });
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel review

Tambahkan tampilan alasan cuti mendadak dan nama/ID rekan cadangan pada komponen ReviewItem jika request yang ditinjau memuat data tersebut.

- Jika pengajuan memiliki suddenReason, teks alasan mendadak dan rekan cadangan tampil pada kartu tinjauan
- Jika bukan cuti mendadak, elemen tambahan tidak ditampilkan

```tsx
<p>{request.reason}</p>
{request.suddenReason && (
  <div className="leave-review__sudden">
    <p><strong>Alasan Mendadak:</strong> {request.suddenReason}</p>
    {request.backupEmployeeName && <p><strong>Rekan Cadangan:</strong> {request.backupEmployeeName}</p>}
  </div>
)}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style untuk field cuti mendadak dan catatan tinjauan mendadak

Menambahkan styling CSS untuk container field cuti mendadak di formulir serta callout informasi cuti mendadak di kartu tinjauan.

- Class .leave-form__sudden dan .leave-review__sudden terdefinisi di leave.css tanpa error parsing
- Formulir dan kartu tinjauan menampilkan style penanda cuti mendadak dengan rapi

```css
.leave-form__sudden {
  display: grid;
  gap: 12px;
  padding: 12px;
  border-left: 3px solid var(--color-accent);
  background: var(--color-surface);
}

.leave-review__sudden {
  margin-top: 8px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Tambah uji validasi domain untuk cuti mendadak dan rekan cadangan

Perbarui unit test domain untuk memastikan aturan cuti mendadak (GW-LV-MENDADAK: tanggal mulai < 3 hari dari tanggal pengajuan) memerlukan alasan mendadak (LV-023: wajib, maks 300 karakter) dan rekan cadangan (LV-024: wajib, bukan pemohon). Uji juga kasus sukses pengajuan cuti mendadak dan non-mendadak.

- Test mendeteksi kesalahan jika cuti mendadak diajukan tanpa alasan mendadak atau tanpa rekan cadangan.
- Test mendeteksi kesalahan jika rekan cadangan sama dengan pemohon cuti.
- Test berhasil saat parameter cuti mendadak valid (alasan <= 300 karakter dan rekan cadangan karyawan lain).
- go test ./backend/internal/leave/domain/... lolos.

```go
func TestNewRequestEmergencyValidation(t *testing.T) {
	// Mendadak jika start < now + 3 days
	emergencyStart := now.AddDate(0, 0, 2)
	regularStart := now.AddDate(0, 0, 5)

	// Rekan cadangan tidak boleh diri sendiri
	_, err := NewRequest(rina, emergencyStart, emergencyStart, "Alasan", "Alasan mendadak", rina.ID, now)
	if !errors.Is(err, ErrInvalidBackupEmployee) {
		t.Fatalf("want ErrInvalidBackupEmployee, got %v", err)
	}

	// Alasan mendadak wajib dan maks 300 karakter
	_, err = NewRequest(rina, emergencyStart, emergencyStart, "Alasan", "", "e-budi", now)
	if !errors.Is(err, ErrEmergencyReasonRequired) {
		t.Fatalf("want ErrEmergencyReasonRequired, got %v", err)
	}

	// Regular tidak memerlukan alasan mendadak / backup
	got, err := NewRequest(rina, regularStart, regularStart, "Alasan", "", "", now)
	if err != nil || got.IsEmergency {
		t.Fatalf("unexpected regular leave: %+v, err: %v", got, err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test service untuk mendukung input cuti mendadak

Sesuaikan test submit service dengan field baru (emergencyReason, backupEmployeeID) dan verifikasi data tersimpan dengan benar saat kondisi mendadak terpenuhi.

- Pengujian memverifikasi bahwa service berhasil menyimpan request cuti mendadak beserta rekan cadangan dan alasan mendadak.
- go test ./backend/internal/leave/application/... lolos.

```go
func TestSubmitEmergencyLeave(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:        "2026-11-17",
		EndDate:          "2026-11-18",
		Reason:           "Acara darurat",
		EmergencyReason:  "Keperluan keluarga mendesak",
		BackupEmployeeID: "e-budi",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsEmergency || got.BackupEmployeeID != "e-budi" {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk payload submit pengajuan cuti

Perbarui payload submit di TestSubmitThenApprove atau tambahkan test case untuk validasi endpoint HTTP terhadap cuti mendadak.

- Handler mengembalikan HTTP 201 Created saat payload pengajuan cuti mendadak dikirimkan secara valid.
- go test ./backend/internal/leave/adapter/http/... lolos.

```go
func TestSubmitEmergencyRequestHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-18","reason":"Darurat","emergencyReason":"Keluarga sakit","backupEmployeeId":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit emergency failed: %d %v", code, body)
	}
}
```

## S13 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah unit test frontend untuk form input alasan cuti mendadak dan rekan cadangan

Tambahkan pengujian interaksi form saat tanggal mulai yang dipilih kurang dari 3 hari dari hari ini: verifikasi field 'Alasan Cuti Mendadak' dan 'Rekan Cadangan' muncul dan menjadi wajib diisi sebelum form dapat disubmit.

- Test memvalidasi kemunculan field alasan cuti mendadak dan rekan cadangan ketika tanggal mendadak.
- Form tidak memanggil API submit bila field darurat belum diisi.
- npm run test / vitest run frontend/features/leave/leave-request-form.test.tsx lolos.

```tsx
it("requires emergency reason and backup employee when start date is within 3 days", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  // Asumsikan tanggal mulai H+1 (cuti mendadak)
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-18");
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");

  expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Rekan Cadangan/i)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).not.toHaveBeenCalled();
});
```

## Risiko

- Apakah rekan cadangan (backup_employee_id) harus selalu diisi jika cuti dikategorikan mendadak, atau boleh opsional di level DB?
- Apakah rekan cadangan harus divalidasi keberadaannya di database/sistem saat submit, atau cukup validasi ID bukan pemohon sesuai aturan BPMN?
- Apakah daftar rekan cadangan berupa pilihan (dropdown) dari daftar karyawan yang aktif atau input teks manual? Saat ini diasumsikan pemilihan ID/nama karyawan.
- Bagaimana perhitungan 'kurang dari 3 hari': apakah dihitung berdasarkan hari kerja atau hari kalender murni?
- Bagaimana aturan penentuan 'kurang dari 3 hari' dihitung terhadap hari libur kerja/weekend belum ditentukan secara eksplisit di BPMN.
- BPMN tidak menjelaskan daftar rekan cadangan yang valid apakah harus dari departemen yang sama atau cukup sembarang karyawan selain pemohon.
