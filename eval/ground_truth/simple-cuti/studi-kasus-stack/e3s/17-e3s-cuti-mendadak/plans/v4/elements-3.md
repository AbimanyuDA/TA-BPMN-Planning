# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom urgent_reason dan backup_employee_id pada leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `urgent_reason` (opsional dengan panjang maksimal 300 karakter) dan `backup_employee_id` (opsional dengan relasi ke tabel `employees`). Tambahkan constraint bahwa `backup_employee_id` tidak boleh sama dengan `employee_id`.

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa error.
- Kolom urgent_reason menolak string lebih dari 300 karakter.
- Constraint chk_backup_not_self menolak nilai backup_employee_id yang sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT DEFAULT '' CHECK (char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat file rollback migrasi untuk kolom cuti mendadak

Buat migrasi down SQL untuk menghapus constraint `chk_backup_not_self` serta kolom `backup_employee_id` dan `urgent_reason` dari `leave_requests`.

- Migrasi rollback 000003_urgent_leave.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke skema migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_not_self,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store.Create dan query SELECT untuk mendukung alasan mendadak dan rekan cadangan

Tambahkan `urgent_reason` dan `backup_employee_id` ke dalam query konstanta `selectRequest`, method scan baris data, serta query INSERT pada method `Store.Create`.

- Store.Create berhasil menyimpan urgent_reason dan backup_employee_id ke basis data.
- Store.Find atau query pemanggilan lainnya berhasil memetakan urgent_reason dan backup_employee_id ke entitas domain LeaveRequest.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Create():
// INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi domain untuk cuti mendadak dan rekan cadangan

Tambahkan konstanta MaxUrgentReasonLength (300), field IsUrgent, UrgentReason, dan BackupEmployeeID pada entitas LeaveRequest, error domain terkait (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf), serta validasi pada fungsi NewRequest untuk mendeteksi apakah cuti mendadak (kurang dari 3 hari dari tanggal pengajuan / today). Jika cuti mendadak, validasi bahwa alasan mendadak tidak kosong dan maksimal 300 karakter, serta rekan cadangan harus diisi dan tidak boleh sama dengan pemohon.

- NewRequest menghasilkan isUrgent true jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan.
- NewRequest mengembalikan error jika pengajuan cuti mendadak tidak menyertakan alasan mendadak atau melebihi 300 karakter.
- NewRequest mengembalikan error jika pengajuan cuti mendadak tidak menyertakan rekan cadangan atau rekan cadangan sama dengan ID pemohon.
- Pengajuan cuti biasa (>= 3 hari) tetap berhasil tanpa alasan mendadak dan rekan cadangan.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired       = errors.New("backup employee is required")
	ErrBackupSelf           = errors.New("backup employee cannot be applicant")
)

// NewRequest with urgent check: start.Sub(now) < 3*24*time.Hour
isUrgent := start.Sub(time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())) < 3*24*time.Hour
if isUrgent {
	urgentReason = strings.TrimSpace(urgentReason)
	if urgentReason == "" {
		return LeaveRequest{}, ErrUrgentReasonRequired
	}
	if len([]rune(urgentReason)) > MaxUrgentReasonLength {
		return LeaveRequest{}, ErrUrgentReasonTooLong
	}
	if strings.TrimSpace(backupEmployeeID) == "" {
		return LeaveRequest{}, ErrBackupRequired
	}
	if backupEmployeeID == employee.ID {
		return LeaveRequest{}, ErrBackupSelf
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk menangani field cuti mendadak

Perbarui struct SubmitInput untuk menyertakan UrgentReason dan BackupEmployeeID (string). Pada Service.Submit, teruskan nilai UrgentReason dan BackupEmployeeID ke pemanggilan domain.NewRequest.

- Service.Submit menerima input UrgentReason dan BackupEmployeeID.
- Error validasi dari domain terkait cuti mendadak diteruskan kembali sebagai error dari Service.Submit.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// di dalam func (s Service) Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe data LeaveRequestInput dan LeaveRequest di frontend client API

Tambahkan properti opsional urgentReason dan backupEmployeeId pada LeaveRequestInput, serta properti isUrgent, urgentReason, dan backupEmployeeId pada interface LeaveRequest.

- Tipe TypeScript LeaveRequestInput mendukung field urgentReason dan backupEmployeeId.
- Fungsi submitLeaveRequest dapat mengirim payload yang berisi field cuti mendadak.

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
  isUrgent: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
  status: string;
  createdAt: string;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah input alasan cuti mendadak dan pemilihan rekan cadangan bila cuti mendadak

Deteksi apakah tanggal mulai cuti kurang dari 3 hari dari hari ini (cuti mendadak sesuai GW-LV-MENDADAK). Jika mendadak, tampilkan input alasan cuti mendadak (maksimal 300 karakter, wajib) sesuai LV-023 dan pilihan rekan cadangan (karyawan lain selain pemohon) sesuai LV-024. Sertakan data ini saat pemanggilan submitLeaveRequest.

- Ketika tanggal mulai kurang dari 3 hari dari hari ini, field alasan cuti mendadak dan pilihan rekan cadangan muncul.
- Alasan mendadak dibatasi paling banyak 300 karakter dan tidak boleh kosong jika cuti mendadak.
- Rekan cadangan wajib dipilih dan tidak boleh sama dengan actorId pemohon.

```tsx
const isUrgent = startDate ? (new Date(startDate).getTime() - new Date().setHours(0,0,0,0)) < 3 * 24 * 60 * 60 * 1000 : false;
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

// Pada onSubmit:
if (isUrgent) {
  if (!urgentReason.trim()) { setError("Alasan cuti mendadak wajib diisi."); return; }
  if (urgentReason.length > 300) { setError("Alasan cuti mendadak maksimal 300 karakter."); return; }
  if (!backupEmployeeId || backupEmployeeId === actorId) { setError("Pilih rekan cadangan yang bukan Anda."); return; }
}

{isUrgent && (
  <div className="leave-form__urgent-fields">
    <label>
      Alasan cuti mendadak (wajib, maks. 300 karakter)
      <textarea maxLength={300} required value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
    </label>
    <label>
      Rekan cadangan
      <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
        <option value="">-- Pilih rekan cadangan --</option>
        {/* daftar rekan selain actorId */}
      </select>
    </label>
  </div>
)}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan alasan mendadak dan rekan cadangan pada panel ulasan cuti

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada rincian item pengajuan cuti yang sedang diulas oleh atasan/reviewer.

- Item ulasan menampilkan alasan cuti mendadak jika pengajuan merupakan cuti mendadak.
- Item ulasan menampilkan nama rekan cadangan jika tersedia.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {request.urgentReason && (
              <p className="leave-review__urgent"><strong>Alasan mendadak:</strong> {request.urgentReason}</p>
            )}
            {request.backupEmployeeName && (
              <p className="leave-review__backup"><strong>Rekan cadangan:</strong> {request.backupEmployeeName}</p>
            )}
          </div>
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan untuk isian dan penanda cuti mendadak

Menambahkan styling CSS untuk kontainer field cuti mendadak pada form pengajuan dan styling teks detail cuti mendadak pada kartu ulasan.

- Form pengajuan cuti mendadak ter-render rapi dan konsisten dengan tata letak form yang ada.
- Informasi alasan mendadak dan rekan cadangan di review panel memiliki tipografi yang proporsional.

```css
.leave-form__urgent-fields {
  display: grid;
  gap: 12px;
  padding: 12px;
  border-radius: 6px;
  border: 1px dashed var(--color-line);
  background: var(--color-surface-muted, #fbfbfb);
}

.leave-review__urgent,
.leave-review__backup {
  margin-top: 4px;
  font-size: 0.875rem;
  color: var(--color-ink);
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Tambah pengujian validasi cuti mendadak pada unit test domain

Menambahkan pengujian untuk aturan cuti mendadak (GW-LV-MENDADAK) pada domain: jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, alasan mendadak (LV-023) wajib diisi dengan panjang maksimal 300 karakter, dan rekan cadangan (LV-024) wajib diisi serta tidak boleh sama dengan ID pemohon.

- Pengujian memverifikasi bahwa pengajuan cuti < 3 hari tanpa alasan mendadak menghasilkan error ErrUrgentReasonRequired.
- Pengujian memverifikasi bahwa pengajuan cuti < 3 hari dengan rekan cadangan sama dengan ID pemohon menghasilkan error ErrInvalidBackupDelegate.
- Pengujian lolos (pass) ketika validasi domain diimplementasikan.

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	// submission date now, start date less than 3 days later -> urgent
	urgentStart := now.AddDate(0, 0, 2)
	endDate := urgentStart.AddDate(0, 0, 1)

	// blank urgent reason
	_, err := NewRequest(rina, urgentStart, endDate, "regular reason", "", "e-budi", now)
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// backup delegate is self
	_, err = NewRequest(rina, urgentStart, endDate, "regular reason", "urgent reason", rina.ID, now)
	if !errors.Is(err, ErrInvalidBackupDelegate) {
		t.Fatalf("want ErrInvalidBackupDelegate, got %v", err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambah pengujian service submit dengan data cuti mendadak

Menambahkan test case di service_test.go untuk memverifikasi alur pengajuan cuti mendadak (urgent leave) yang menyertakan alasan mendadak dan rekan cadangan, serta memastikan trace tersimpan dengan benar.

- Fungsi Submit menyimpan data cuti mendadak termasuk urgent reason dan backup delegate.
- Service test berhasil dieksekusi tanpa error.

```go
func TestSubmitUrgentLeaveSuccess(t *testing.T) {
	store := leavetest.NewStore()
	urngentInput := SubmitInput{
		StartDate:      "2026-11-18",
		EndDate:        "2026-11-19",
		Reason:         "Keperluan keluarga",
		UrgentReason:   "Musibah mendadak",
		BackupDelegate: "e-budi",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", urngentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.BackupDelegate != "e-budi" || got.UrgentReason != "Musibah mendadak" {
		t.Fatalf("unexpected urgent fields: %+v", got)
	}
}
```

## S12 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form untuk field alasan mendadak dan rekan cadangan

Menambahkan pengujian pada form UI ketika tanggal cuti kurang dari 3 hari dari hari ini, memastikan input Alasan Cuti Mendadak dan Rekan Cadangan muncul dan divalidasi.

- Tes memverifikasi komponen input alasan cuti mendadak dan rekan cadangan dirender jika tanggal mulai mendadak.
- Tes memverifikasi form tidak dapat disubmit jika rekan cadangan kosong atau sama dengan aktor.

```tsx
it("shows urgent leave inputs when start date is less than 3 days away", async () => {
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  // Asumsikan tanggal dekat memicu cuti mendadak
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Rekan Cadangan/i)).toBeInTheDocument();
});
```

## Risiko

- Apakah urgent_reason dan backup_employee_id wajib diisi pada level database ketika pengajuan tergolong mendadak, atau validasi kondisi pengajuan cuti mendadak (< 3 hari) hanya ditegakkan pada usecase/domain level?
- BPMN tidak menjelaskan apakah rekan cadangan harus berstatus aktif atau dalam departemen yang sama, hanya dinyatakan 'karyawan lain, bukan pemohon'.
- Bagaimana daftar karyawan aktif diambil untuk dropdown pilihan rekan cadangan pada form pengajuan jika prop atau endpoint daftar karyawan belum tersedia di LeaveRequestForm?
- Bagaimana definisi pasti 'kurang dari 3 hari' dihitung terhadap jam kerja atau hari kalender (apakah start_date - request_date < 3 days kalender)?
