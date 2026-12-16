# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambahkan kolom urgent_reason dan backup_employee_id pada tabel leave_requests

Buat migrasi baru 000003_urgent_leave.up.sql untuk menambahkan kolom urgent_reason (opsional, maks 300 karakter) dan backup_employee_id (opsional, foreign key ke employees). Tambahkan constraint bahwa backup_employee_id tidak boleh sama dengan employee_id.

- Migrasi berhasil dijalankan tanpa error pada skema database yang ada.
- Kolom urgent_reason menolak nilai teks yang lebih panjang dari 300 karakter.
- Constraint chk_backup_not_requester menolak baris jika backup_employee_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Hapus kolom urgent_reason dan backup_employee_id saat migrasi di-rollback

Buat file migrasi rollback 000003_urgent_leave.down.sql untuk mencabut kolom urgent_reason dan backup_employee_id beserta constraint-nya.

- Migrasi down berhasil dieksekusi dan kolom-kolom baru terhapus tanpa merusak tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store.Create dan query selectRequest untuk menyertakan urgent_reason dan backup_employee_id

Perbarui konstanta selectRequest dan fungsi Store.Create agar menyimpan serta membaca urgent_reason dan backup_employee_id dari/ke entitas domain.LeaveRequest.

- Store.Create berhasil memasukkan urgent_reason dan backup_employee_id ke basis data.
- Store.GetByID / query pembacaan berhasil memindai field urgent_reason dan backup_employee_id.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.urgent_reason, ''), COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Tambahkan validasi cuti mendadak, alasan mendadak, dan rekan cadangan pada entitas LeaveRequest

Perbarui struct LeaveRequest dan fungsi NewRequest untuk memeriksa apakah cuti mendadak (start < now + 3 hari). Jika mendadak, pastikan urgentReason terisi dan tidak lebih dari 300 karakter (LV-023), serta backupEmployeeID diisi dan bukan ID milik pemohon sendiri (LV-024).

- Fungsi NewRequest mengembalikan ErrUrgentReasonRequired jika pengajuan < 3 hari dari sekarang dan urgentReason kosong.
- Fungsi NewRequest mengembalikan ErrUrgentReasonTooLong jika urgentReason lebih dari 300 karakter.
- Fungsi NewRequest mengembalikan ErrBackupRequired jika cuti mendadak tetapi backupEmployeeID kosong.
- Fungsi NewRequest mengembalikan ErrBackupSelf jika backupEmployeeID sama dengan employee.ID.

```go
var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired        = errors.New("rekan cadangan wajib ditunjuk")
	ErrBackupSelf            = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func NewRequest(employee Employee, start, end time.Time, reason string, urgentReason string, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar sebelumnya ...
	isUrgent := start.Before(now.Truncate(24*time.Hour).AddDate(0, 0, 3))
	if isUrgent {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urb)) > 300 {
			return LeaveRequest{}, ErrUrgentReasonTooLong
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
		IsUrgent:         isUrgent,
		UrgentReason:     urgentReason,
		BackupEmployeeID: backupEmployeeID,
		Status:           StatusSubmitted,
		CreatedAt:        now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk mendukung cuti mendadak

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput, validasi keberadaan backupEmployeeID di sistem jika diisi, dan teruskan argumen baru tersebut ke fungsi domain.NewRequest.

- SubmitInput memiliki field UrgentReason dan BackupEmployeeID.
- Service.Submit memvalidasi keberadaan actor untuk BackupEmployeeID bila ada.
- LeaveRequest yang disimpan memiliki data UrgentReason dan BackupEmployeeID yang sesuai.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Service.Submit:
// ... parse date ...
req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
if req.BackupEmployeeID != "" {
	if _, err := s.actor(ctx, req.BackupEmployeeID); err != nil {
		return domain.LeaveRequest{}, err
	}
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput dan fungsi API di frontend

Tambahkan urgentReason dan backupEmployeeId opsional pada tipe LeaveRequestInput di frontend untuk mendukung pengiriman form cuti mendadak.

- LeaveRequestInput mendukung field opsional urgentReason dan backupEmployeeId.
- submitLeaveRequest mengirimkan payload JSON yang mencakup field baru ke endpoint /leave-requests.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 / LV-023 / LV-024 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan cuti mendadak dan pemilihan rekan cadangan pada form pengajuan

Deteksi apakah cuti termasuk cuti mendadak (tanggal mulai kurang dari 3 hari dari hari ini/tanggal pengajuan). Jika mendadak, tampilkan field input wajib untuk alasan cuti mendadak (LV-023, maks 300 karakter) dan pilihan rekan cadangan (LV-024, karyawan lain selain actorId). Lakukan validasi input sebelum pengiriman data.

- Jika tanggal mulai < 3 hari dari tanggal pengajuan, form menampilkan field alasan mendadak dan input rekan cadangan.
- Field alasan mendadak memiliki batasan karakter maksimal 300.
- Pemohon tidak dapat memilih dirinya sendiri sebagai rekan cadangan.
- Form tidak dapat dikirim jika field cuti mendadak belum terisi saat kondisi mendadak terpenuhi.

```tsx
const isSudden = startDate ? (new Date(startDate).getTime() - new Date().setHours(0,0,0,0)) / (1000 * 60 * 60 * 24) < 3 : false;
const [emergencyReason, setEmergencyReason] = useState('');
const [backupEmployeeId, setBackupEmployeeId] = useState('');

// Pada submit handler:
if (isSudden) {
  if (!emergencyReason.trim()) {
    setError('Alasan cuti mendadak wajib diisi.');
    return;
  }
  if (!backupEmployeeId || backupEmployeeId === actorId) {
    setError('Pilih rekan cadangan yang valid.');
    return;
  }
}
// Kirim emergencyReason dan backupEmployeeId ke submitLeaveRequest
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan penanda dan form cuti mendadak

Tambahkan kelas styling khusus untuk bagian peringatan cuti mendadak (`.leave-form__urgent-notice`) dan wadah field cuti mendadak agar terpisah jelas di dalam form pengajuan.

- Bagian form cuti mendadak memiliki tata letak dan pembatas visual yang selaras dengan theme CSS yang ada.
- Field textarea dan select rekan cadangan responsif mengikuti lebar grid form.

```css
.leave-form__urgent {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-pending-bg);
  border: 1px solid var(--color-pending);
  border-radius: 6px;
}

.leave-form__urgent-title {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-pending);
}
```

## S9 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Tambah pengujian validasi cuti mendadak pada unit test domain

Menambahkan skenario unit test untuk validasi aturan cuti mendadak: jika pengajuan kurang dari 3 hari sebelum tanggal mulai, maka alasan mendadak (urgentReason, maksimal 300 karakter) dan rekan cadangan (backupEmployeeID tidak boleh pemohon) wajib diisi.

- Test gagal jika cuti kurang dari 3 hari diajukan tanpa alasan mendadak
- Test gagal jika alasan mendadak melebihi 300 karakter
- Test gagal jika rekan cadangan diisi sama dengan ID pemohon
- Test berhasil jika cuti mendadak memenuhi seluruh syarat validasi

```go
func TestNewRequestUrgentLeaveValidation(t *testing.T) {
	cases := []struct {
		name         string
		start        time.Time
		urgentReason string
		backupID     string
		want         error
	}{
		{"urgent without reason", now.AddDate(0, 0, 1), "", "e-budi", ErrUrgentReasonRequired},
		{"urgent reason too long", now.AddDate(0, 0, 1), string(make([]byte, 301)), "e-budi", ErrUrgentReasonTooLong},
		{"urgent self backup", now.AddDate(0, 0, 1), "Keluarga sakit", rina.ID, ErrInvalidBackupEmployee},
		{"urgent without backup", now.AddDate(0, 0, 1), "Keluarga sakit", "", ErrBackupRequired},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, c.start, c.start, "Alasan", c.urgentReason, c.backupID, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeave

Tambah pengujian usecase submit cuti mendadak

Menambahkan unit test pada service Submit untuk memastikan payload cuti mendadak diteruskan dan disimpan dengan benar bersama log audit atau trace yang sesuai.

- Pengajuan cuti mendadak melalui service menyimpan data alasan mendadak dan rekan cadangan
- Service mengembalikan data cuti yang telah tervalidasi

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:        "2026-11-18",
		EndDate:          "2026-11-19",
		Reason:           "Urusan mendesak",
		UrgentReason:     "Keluarga mendadak opname",
		BackupEmployeeID: "e-budi",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != in.UrgentReason || got.BackupEmployeeID != in.BackupEmployeeID {
		t.Fatalf("urgent fields mismatch: %+v", got)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveHTTP

Tambah pengujian HTTP handler untuk pengajuan cuti mendadak

Menguji endpoint POST /api/v1/leave-requests dengan input data cuti mendadak, memverifikasi HTTP 201 Created dan respons JSON memuat data alasan mendadak dan rekan cadangan.

- Endpoint POST /api/v1/leave-requests menerima urgentReason dan backupEmployeeId
- Response mengembalikan HTTP status 201 Created beserta data cuti mendadak yang disimpan

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-18","endDate":"2026-11-19","reason":"Urusan mendesak","urgentReason":"Keluarga sakit","backupEmployeeId":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit urgent: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgentReason"] != "Keluarga sakit" || data["backupEmployeeId"] != "e-budi" {
		t.Fatalf("unexpected payload returned: %v", data)
	}
}
```

## S12 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah pengujian form frontend untuk skenario cuti mendadak

Menambahkan test case pada form pengajuan cuti untuk memverifikasi field 'Alasan Cuti Mendadak' dan 'Rekan Cadangan' muncul saat tanggal mulai kurang dari 3 hari dari sekarang, serta validasi bahwa rekan cadangan tidak boleh diri sendiri.

- Form menampilkan field alasan cuti mendadak dan rekan cadangan saat tanggal mulai cuti mendadak
- Submit payload memuat data urgentReason dan backupEmployeeId jika cuti mendadak diajukan

```tsx
it("shows urgent leave fields and submits them when leave is less than 3 days ahead", async () => {
  const user = userEvent.setup();
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-18");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Keperluan darurat");

  expect(screen.getByLabelText("Alasan Cuti Mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan Cadangan")).toBeInTheDocument();

  await user.type(screen.getByLabelText("Alasan Cuti Mendadak"), "Ada kabar duka");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-budi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgentReason: "Ada kabar duka",
    backupEmployeeId: "e-budi"
  }));
});
```

## Risiko

- Apakah urgent_reason dan backup_employee_id wajib diisi di level database saat cuti bertipe mendadak, atau validasi conditional tersebut hanya ditangani di layer usecase/domain?
- Bagaimana aturan penentuan 3 hari pengajuan cuti mendadak dihitung (apakah 3 hari kalender penuh, jam kerja, atau hari kerja)?
- Apakah rekan cadangan harus memiliki peran/role tertentu (misal sama-sama RoleEmployee) atau berada di departemen yang sama?
- Daftar karyawan untuk rekan cadangan (LV-024) belum tersedia secara eksplisit dalam properti `LeaveRequestFormProps`. Perlu dipastikan apakah daftar karyawan akan diambil melalui API baru atau dioper dari komponen induk (workspace).
- Bagaimana penghitungan 3 hari didefinisikan (apakah 3x24 jam kalender, hari kerja, atau perbandingan selisih tanggal kalender murni)? Perlu konfirmasi definisi waktu pengajuan terhadap tanggal mulai.
- BPMN menyatakan rekan cadangan harus karyawan lain; perlu dipastikan apakah daftar karyawan cadangan yang aktif/berhak divalidasi ke data master karyawan atau hanya pengecekan ID tidak sama dengan pemohon.
