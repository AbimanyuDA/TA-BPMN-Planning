# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambahkan kolom alasan mendadak dan rekan cadangan pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom emergency_reason dan backup_employee_id pada tabel leave_requests. Berikan batasan CHECK maksimal 300 karakter pada emergency_reason, dan pastikan backup_employee_id mereferensikan tabel employees serta berbeda dari employee_id.

- Migrasi dapat dieksekusi tanpa error pada database yang sudah menjalankan migrasi 000002
- Kolom emergency_reason menolak nilai teks lebih dari 300 karakter
- Constraint check_backup_not_requester menolak jika backup_employee_id sama dengan employee_id

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT NOT NULL DEFAULT '' CHECK (char_length(emergency_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Tambahkan skrip rollback migrasi untuk kolom cuti mendadak

Buat skrip down migration untuk menghapus kolom backup_employee_id dan emergency_reason serta constraint terkait dari tabel leave_requests.

- Rollback migrasi 000003 berhasil mengembalikan skema leave_requests ke kondisi migrasi 000002

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui Store.Create dan query SELECT untuk menyertakan data cuti mendadak

Perbarui konstanta selectRequest dan fungsi Create agar menyimpan serta membaca emergency_reason dan backup_employee_id.

- Store.Create berhasil menyimpan emergency_reason dan backup_employee_id ke basis data
- Pemanggilan query SELECT membaca data emergency_reason dan backup_employee_id dengan tepat

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, emergency_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model dan validasi cuti mendadak

Tambahkan trace id baru (TraceUrgentReason = "LV-023", TraceBackupEmployee = "LV-024"), konstanta MaxUrgentReasonLength = 300, error baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackupNotAllowed), serta field UrgentReason dan BackupEmployeeID pada LeaveRequest. Perbarui NewRequest (atau fungsi konstruktor terkait) untuk memeriksa apakah cuti mendadak (tanggal mulai < 3 hari setelah tanggal pengajuan / now) dan memvalidasi alasan mendadak serta rekan cadangan bukan diri sendiri.

- Pengajuan dengan selisih start date < 3 hari dari now mengembalikan ErrUrgentReasonRequired jika urgentReason kosong.
- Pengajuan cuti mendadak dengan urgentReason > 300 karakter mengembalikan ErrUrgentReasonTooLong.
- Pengajuan cuti mendadak dengan backupEmployeeID kosong atau sama dengan employee.ID ditolak.
- Pengajuan cuti normal (>= 3 hari) tetap berhasil tanpa mengisi urgentReason maupun backupEmployeeID.

```go
const (
	TraceUrgentReason   = "LV-023"
	TraceBackupEmployee = "LV-024"
	MaxUrgentReasonLength = 300
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired       = errors.New("backup employee required")
	ErrSelfBackupNotAllowed = errors.New("cannot designate self as backup")
)

func IsUrgent(start, now time.Time) bool {
	return start.Before(now.AddDate(0, 0, 3))
}

// Pada LeaveRequest tambahkan UrgentReason string, BackupEmployeeID string
// Di dalam validasi NewRequest:
if IsUrgent(start, now) {
	urgentReason = strings.TrimSpace(urgentReason)
	if urgentReason == "" {
		return LeaveRequest{}, ErrUrgentReasonRequired
	}
	if len([]rune(urgentReason)) > MaxUrgentReasonLength {
		return LeaveRequest{}, ErrUrgentReasonTooLong
	}
	if backupEmployeeID == "" {
		return LeaveRequest{}, ErrBackupRequired
	}
	if backupEmployeeID == employee.ID {
		return LeaveRequest{}, ErrSelfBackupNotAllowed
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Submit di Service

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput, lalu operasikan kedua parameter tersebut ke domain.NewRequest saat membuat LeaveRequest.

- SubmitInput memuat field UrgentReason dan BackupEmployeeID.
- Service.Submit memvalidasi input melalui domain.NewRequest dan berhasil menyimpan pengajuan cuti mendadak.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Di dalam Service.Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe LeaveRequestInput di frontend API client

Perbarui definisi antarmuka LeaveRequestInput untuk menyertakan urgent_reason dan backup_employee_id (opsional atau sesuai kebutuhan pengajuan cuti mendadak).

- LeaveRequestInput mendukung field urgentReason dan backupEmployeeId.
- submitLeaveRequest mengirimkan payload yang sesuai ke backend.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan cuti mendadak dan pemilihan rekan cadangan bila cuti mendadak

Perbarui formulir pengajuan cuti untuk mendeteksi apakah cuti bersifat mendadak (kurang dari 3 hari setelah tanggal pengajuan/hari ini). Jika terdeteksi cuti mendadak, tampilkan input alasan cuti mendadak (wajib diisi, maksimal 300 karakter) dan pilihan rekan cadangan (karyawan lain selain pemohon). Validasi input tersebut sebelum mengirim permintaan via submitLeaveRequest.

- Formulir menampilkan input alasan mendadak dan pilihan rekan cadangan jika tanggal mulai kurang dari 3 hari dari tanggal saat ini.
- Input alasan mendadak dibatasi maksimal 300 karakter dan tidak boleh kosong saat cuti mendadak.
- Pemohon tidak dapat memilih dirinya sendiri sebagai rekan cadangan.
- Pengajuan cuti normal (>= 3 hari) dapat disubmit tanpa mengisi alasan mendadak dan rekan cadangan.

```tsx
const isUrgent = useMemo(() => {
  if (!startDate) return false;
  const start = new Date(startDate);
  const now = new Date();
  const diffDays = Math.ceil((start.getTime() - now.setHours(0,0,0,0)) / (1000 * 60 * 60 * 24));
  return diffDays < 3;
}, [startDate]);

// Pada submit:
if (isUrgent) {
  if (!urgentReason.trim()) {
    setError("Alasan cuti mendadak wajib diisi.");
    return;
  }
  if (urgentReason.length > 300) {
    setError("Alasan mendadak paling banyak 300 karakter.");
    return;
  }
  if (!backupEmployeeId || backupEmployeeId === actorId) {
    setError("Rekan cadangan harus dipilih dan bukan pemohon.");
    return;
  }
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan alasan cuti mendadak dan rekan cadangan pada rincian review permintaan

Perbarui komponen ReviewItem untuk menampilkan informasi alasan cuti mendadak dan nama rekan cadangan yang ditunjuk jika permintaan cuti merupakan cuti mendadak.

- Jika permintaan cuti memiliki alasan mendadak, alasan tersebut ditampilkan di kartu review.
- Jika ada rekan cadangan, nama rekan cadangan ditampilkan di kartu review.

```tsx
<p className="leave-review__who">
  {request.employeeName} · {request.days} hari
</p>
<p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
<p>{request.reason}</p>
{request.urgentReason && (
  <div className="leave-review__urgent">
    <p><strong>Alasan Mendadak:</strong> {request.urgentReason}</p>
    {request.backupEmployeeName && (
      <p><strong>Rekan Cadangan:</strong> {request.backupEmployeeName}</p>
    )}
  </div>
)}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk peringatan atau field form cuti mendadak dan detail review

Tambahkan CSS selector untuk bagian input cuti mendadak (.leave-form__urgent) dan detail cuti mendadak pada review item (.leave-review__urgent) untuk membedakan konteks cuti darurat/mendadak secara jelas.

- Area field cuti mendadak memiliki pemisah visual yang rapi.
- Detail cuti mendadak pada ReviewItem memiliki batas dan spasi visual yang jelas.

```css
.leave-form__urgent {
  display: grid;
  gap: var(--space);
  padding: 12px;
  background: var(--color-surface);
  border: 1px dashed var(--color-accent);
  border-radius: 6px;
}

.leave-review__urgent {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--color-line);
  font-size: 0.875rem;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi cuti mendadak

Tambahkan skenario pengujian pada NewRequest untuk aturan cuti mendadak (GW-LV-MENDADAK, LV-023, LV-024): verifikasi bahwa jika tanggal mulai kurang dari 3 hari dari pengajuan (now), maka alasan mendadak dan rekan cadangan wajib diisi, rekan cadangan tidak boleh diri sendiri, dan panjang alasan mendadak maksimal 300 karakter.

- Test gagal jika tanggal mulai < 3 hari tanpa alasan mendadak
- Test gagal jika panjang alasan mendadak melebihi 300 karakter
- Test gagal jika rekan cadangan kosong atau sama dengan ID pemohon

```go
cases := []struct {
	name string
	start, end time.Time
	reason, urgentReason, backupID string
	want error
}{
	{"urgent without reason", now.AddDate(0, 0, 1), now.AddDate(0, 0, 2), "x", "", "e-budi", ErrUrgentReasonRequired},
	{"urgent reason too long", now.AddDate(0, 0, 1), now.AddDate(0, 0, 2), "x", string(make([]byte, 301)), "e-budi", ErrUrgentReasonTooLong},
	{"urgent backup is self", now.AddDate(0, 0, 1), now.AddDate(0, 0, 2), "x", "urgent", rina.ID, ErrInvalidBackupEmployee},
	{"urgent without backup", now.AddDate(0, 0, 1), now.AddDate(0, 0, 2), "x", "urgent", "", ErrBackupRequired},
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui application test untuk input pengajuan cuti mendadak

Sesuaikan pengujian Submit pada service_test.go untuk mendukung pengiriman field alasan mendadak dan rekan cadangan saat pengajuan merupakan cuti mendadak.

- Pengujian pengajuan cuti mendadak melalui service berhasil menyimpan alasan mendadak dan ID rekan cadangan
- Service mengembalikan error yang tepat jika input cuti mendadak tidak valid

```go
func TestSubmitUrgentRequest(t *testing.T) {
	store := leavetest.NewStore()
	urgentInput := SubmitInput{
		StartDate: time.Now().AddDate(0, 0, 1).Format("2006-01-02"),
		EndDate:   time.Now().AddDate(0, 0, 2).Format("2006-01-02"),
		Reason:    "Urgent trip",
		UrgentReason: "Family emergency",
		BackupEmployeeID: "e-budi",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.BackupEmployeeID != "e-budi" || got.UrgentReason != "Family emergency" {
		t.Fatalf("unexpected urgent fields: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk endpoint pembuatan cuti

Uji payload HTTP POST /api/v1/leave-requests dengan menyertakan payload untuk skenario cuti mendadak dan pastikan respon mengembalikan status dan data yang sesuai.

- Endpoint POST /api/v1/leave-requests merespon HTTP 201 ketika payload cuti mendadak valid
- Response mengembalikan atribut urgentReason dan backupEmployeeId

```go
urgentPayload := `{"startDate":"2026-11-18","endDate":"2026-11-19","reason":"Emergency","urgentReason":"Family issue","backupEmployeeId":"e-budi"}`
code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentPayload)
if code != http.StatusCreated {
	t.Fatalf("submit urgent: %d %v", code, body)
}
if body["data"].(map[string]any)["urgentReason"] != "Family issue" {
	t.Fatalf("expected urgentReason in response, got %v", body)
}
```

## S13 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form frontend untuk input cuti mendadak

Tambahkan pengujian UI pada formulir cuti untuk memverifikasi bahwa field alasan mendadak dan rekan cadangan muncul saat tanggal mulai kurang dari 3 hari dari sekarang, serta memvalidasi pengiriman payload tersebut.

- Field Alasan Mendadak dan Rekan Cadangan tampil ketika tanggal mulai < 3 hari dari hari ini
- Form menolak pengajuan jika rekan cadangan bernilai sama dengan actorId
- Fungsi submitLeaveRequest terpanggil dengan field urgentReason dan backupEmployeeId

```tsx
it("shows urgent fields and submits them when start date is within 3 days", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  // Tanggal besok (< 3 hari)
  const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  await user.type(screen.getByLabelText("Mulai"), tomorrow);
  await user.type(screen.getByLabelText("Selesai"), tomorrow);
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");

  expect(screen.getByLabelText("Alasan Mendadak")).toBeInTheDocument();
  await user.type(screen.getByLabelText("Alasan Mendadak"), "Ada kabar duka");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-budi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgentReason: "Ada kabar duka",
    backupEmployeeId: "e-budi",
  }));
});
```

## Risiko

- Apakah cuti mendadak memiliki status khusus (misal: URGENT_SUBMITTED) atau tetap menggunakan status SUBMITTED sesuai enum yang ada saat ini?
- Apakah rekan cadangan (backup employee) harus divalidasi keberadaannya di database atau sistem karyawan aktif sebelum pengajuan diterima?
- Apakah definisi '3 hari' mengabaikan jam/menit (selisih tanggal kalender) atau persis 72 jam dari waktu pengajuan?
- Daftar karyawan untuk pilihan rekan cadangan: apakah BPMN mensyaratkan rekan cadangan berada di divisi/tim yang sama, atau semua karyawan aktif boleh dipilih?
- Penghitungan 3 hari untuk cuti mendadak: apakah 3 hari kalender atau 3 hari kerja?
- Apakah perhitungan kurang dari 3 hari memperhitungkan jam pengajuan atau murni perbedaan hari kalender/hari kerja? BPMN tidak menspesifikasikan zona waktu atau hari kerja.
