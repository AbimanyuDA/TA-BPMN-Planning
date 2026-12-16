# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom cuti mendadak dan rekan cadangan pada tabel leave_requests

Buat migrasi database baru untuk menambahkan kolom is_urgent (BOOLEAN), urgent_reason (TEXT dengan batas maksimal 300 karakter), dan backup_employee_id (TEXT yang mengacu pada tabel employees). Tambahkan constraint validasi bahwa backup_employee_id tidak boleh sama dengan employee_id, dan jika is_urgent bernilai true, urgent_reason wajib terisi serta backup_employee_id wajib diisi.

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan tanpa error pada skema database yang ada.
- Kolom is_urgent, urgent_reason, dan backup_employee_id berhasil ditambahkan pada tabel leave_requests.
- Penyimpanan baris dengan is_urgent = true gagal jika urgent_reason kosong atau backup_employee_id bernilai null.
- Penyimpanan baris gagal jika backup_employee_id sama dengan employee_id atau panjang urgent_reason melebihi 300 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_urgent_reason_length
        CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT check_urgent_backup_not_self
        CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id),
    ADD CONSTRAINT check_urgent_fields_when_urgent
        CHECK (NOT is_urgent OR (urgent_reason <> '' AND backup_employee_id IS NOT NULL));
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk kolom cuti mendadak

Buat migrasi down untuk mencabut kolom is_urgent, urgent_reason, dan backup_employee_id serta constraint terkait dari tabel leave_requests.

- Migrasi rollback 000003_urgent_leave.down.sql dapat dieksekusi dengan sukses mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_urgent_fields_when_urgent,
    DROP CONSTRAINT IF EXISTS check_urgent_backup_not_self,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_length,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason,
    DROP COLUMN IF EXISTS is_urgent;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui query SELECT dan INSERT pada adapter postgres Store untuk cuti mendadak

Perbarui konstanta selectRequest dan fungsi Create pada Store untuk menyertakan kolom is_urgent, urgent_reason, dan backup_employee_id serta scan data rekan cadangan.

- Metode Store.Create menyimpan field IsUrgent, UrgentReason, dan BackupEmployeeID ke database.
- Query pembacaan request menyertakan dan memetakan field is_urgent, urgent_reason, dan backup_employee_id dengan benar.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_urgent, r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_urgent, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, NULLIF($10, ''))
RETURNING id::text`,
    req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
    req.IsUrgent, req.UrgentReason, req.BackupEmployeeID,
).Scan(&created.ID); err != nil {
    return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain LeaveRequest dan NewRequest untuk mendukung cuti mendadak

Tambahkan konstanta MaxUrgentReasonLength (300) dan error domain baru ErrUrgentReasonRequired, ErrUrgentReasonTooLong, serta ErrInvalidBackup. Tambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada struct LeaveRequest. Perbarui NewRequest untuk mendeteksi apakah cuti mendadak (start < now + 3 hari). Jika mendadak, validasi bahwa urgentReason tidak kosong dan tidak melebihi 300 karakter, serta backup employee bukan pemohon.

- LeaveRequest dengan start < now + 3 hari ditandai IsUrgent = true
- Jika cuti mendadak dan urgentReason kosong, mengembalikan ErrUrgentReasonRequired
- Jika cuti mendadak dan panjang urgentReason > 300 karakter, mengembalikan ErrUrgentReasonTooLong
- Jika cuti mendadak dan backupEmployeeID kosong atau sama dengan employee.ID, mengembalikan ErrInvalidBackup

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak terlalu panjang")
	ErrInvalidBackup        = errors.New("rekan cadangan tidak valid")
)

func IsUrgentNotice(start, now time.Time) bool {
	return start.Before(now.Truncate(24 * time.Hour).AddDate(0, 0, 3))
}

// Pada struct LeaveRequest tambahkan:
// IsUrgent         bool
// UrgentReason     string
// BackupEmployeeID string
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan Service.Submit untuk memvalidasi rekan cadangan dan cuti mendadak

Tambahkan field UrgentReason dan BackupEmployeeID pada SubmitInput. Pada method Service.Submit, jika pengajuan merupakan cuti mendadak, lakukan verifikasi bahwa BackupEmployeeID merujuk ke karyawan aktif yang valid melalui s.actor atau repository, lalu teruskan ke domain.NewRequest.

- SubmitInput memuat UrgentReason dan BackupEmployeeID
- Service.Submit memvalidasi rekan cadangan ada dan bukan pemohon ketika cuti mendadak
- Service.Submit berhasil menyimpan permohonan cuti mendadak beserta kelengkapannya

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason,omitempty"`
	BackupEmployeeID string `json:"backup_employee_id,omitempty"`
}

// Pada Submit:
if domain.IsUrgentNotice(start, s.Now()) {
	if in.BackupEmployeeID == "" || in.BackupEmployeeID == actor.ID {
		return domain.LeaveRequest{}, domain.ErrInvalidBackup
	}
	if _, err := s.actor(ctx, in.BackupEmployeeID); err != nil {
		return domain.LeaveRequest{}, domain.ErrInvalidBackup
	}
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan error domain baru ke status HTTP pada fail handler

Perbarui fungsi pemetaan error HTTP di handler.go agar menangani ErrUrgentReasonRequired, ErrUrgentReasonTooLong, dan ErrInvalidBackup dengan status 400 Bad Request dan pesan yang sesuai.

- Request cuti mendadak tanpa alasan mendadak menghasilkan status 400 dengan code URGENT_REASON_REQUIRED
- Request cuti mendadak tanpa rekan cadangan yang valid menghasilkan status 400 dengan code INVALID_BACKUP

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."})
case errors.Is(err, domain.ErrUrgentReasonTooLong):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."})
case errors.Is(err, domain.ErrInvalidBackup):
	respond(w, http.StatusBadRequest, problem{"INVALID_BACKUP", "Rekan cadangan harus karyawan lain yang valid."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan LeaveRequest di klien frontend API

Tambahkan properti is_urgent, urgent_reason, dan backup_employee_id pada interface LeaveRequestInput dan LeaveRequest pada library API klien frontend.

- LeaveRequestInput mencakup atribut opsional urgent_reason dan backup_employee_id
- LeaveRequest mencakup atribut is_urgent, urgent_reason, dan backup_employee_id
- submitLeaveRequest dapat mengirimkan payload lengkap untuk cuti mendadak

```typescript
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
  is_urgent: boolean;
  urgent_reason?: string;
  backup_employee_id?: string;
  status: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah kolom alasan cuti mendadak dan pilihan rekan cadangan pada form pengajuan cuti

Sesuaikan form pengajuan cuti untuk mendukung alur cuti mendadak (LV-023 dan LV-024). Deteksi apakah pengajuan merupakan cuti mendadak (tanggal mulai kurang dari 3 hari dari hari ini/tanggal pengajuan). Jika kondisi mendadak terpenuhi, tampilkan field wajib 'Alasan cuti mendadak' (maksimal 300 karakter) dan dropdown pemilih 'Rekan cadangan' (karyawan selain pemohon/actorId). Kirimkan data tersebut saat memanggil API submitLeaveRequest.

- Field alasan cuti mendadak dan rekan cadangan muncul saat tanggal mulai cuti kurang dari 3 hari dari hari ini.
- Input alasan cuti mendadak dibatasi maksimal 300 karakter dan wajib diisi jika kondisi mendadak terpenuhi.
- Daftar rekan cadangan hanya menampilkan karyawan selain pemohon (actorId) dan wajib dipilih jika cuti mendadak.
- Form tidak menampilkan field cuti mendadak apabila tanggal mulai >= 3 hari dari hari pengajuan.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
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
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const start = new Date(startDate);
    const diffDays = Math.ceil((start.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
    return diffDays < 3;
  }, [startDate]);

  // ... validasi tambahan di submit: jika isUrgent, urgentReason wajib (<= 300) dan backupEmployeeId wajib
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm untuk pemilihan rekan cadangan

Perbarui pemanggilan LeaveRequestForm di LeaveWorkspace untuk menyertakan prop daftar `employees` yang telah dimuat, sehingga form dapat menampilkan opsi rekan cadangan untuk cuti mendadak.

- Komponen LeaveRequestForm menerima daftar karyawan dari state employees di LeaveWorkspace.
- Pilihan rekan cadangan dapat diisi dengan daftar karyawan yang tersedia.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={() => reload()}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi cuti mendadak, alasan mendadak, dan rekan cadangan pada panel peninjauan atasan

Perbarui tampilan item peninjauan cuti (ReviewItem pada LV-002) agar menampilkan lencana/penanda cuti mendadak, rincian alasan mendadak (LV-023), serta nama rekan cadangan yang ditunjuk (LV-024) jika permohonan merupakan cuti mendadak.

- Jika permintaan merupakan cuti mendadak, panel review menampilkan penanda mendadak beserta alasan mendadak dan nama rekan cadangan.
- Jika bukan cuti mendadak, detail cuti mendadak tidak ditampilkan.

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
    {request.isUrgent && <span className="leave-badge leave-badge--urgent">Mendadak</span>}
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.isUrgent && (
    <div className="leave-review__urgent-info">
      <p><strong>Alasan mendadak:</strong> {request.urgentReason}</p>
      <p><strong>Rekan cadangan:</strong> {request.backupEmployeeName || request.backupEmployeeId}</p>
    </div>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk penanda cuti mendadak dan informasi tambahan pada form serta panel peninjauan

Tambahkan kelas styling CSS untuk badge peringatan cuti mendadak (`.leave-badge--urgent`) serta tata letak blok informasi cuti mendadak di formulir dan panel peninjauan.

- Badge .leave-badge--urgent memiliki gaya visual penanda merah/peringatan.
- Area informasi cuti mendadak memiliki tata letak yang rapi dan konsisten dengan desain sistem yang ada.

```css
.leave-badge--urgent {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  background: #fee2e2;
  color: #b91c1c;
}

.leave-form__urgent-box,
.leave-review__urgent-info {
  display: grid;
  gap: 8px;
  padding: 12px;
  border-radius: 6px;
  background: var(--color-surface-muted, #f8fafc);
  border-left: 3px solid #ef4444;
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Tambah pengujian validasi cuti mendadak pada NewRequest

Perbarui unit test domain untuk menguji aturan cuti mendadak (GW-LV-MENDADAK, NOTE-GW-LV-MENDADAK, NOTE-LV-023, NOTE-LV-024): validasi bahwa jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, maka alasan mendadak wajib diisi (maksimal 300 karakter) dan rekan cadangan harus diisi dengan karyawan yang berbeda dari pemohon.

- Test gagal jika tanggal mulai mendadak (< 3 hari) diajukan tanpa alasan mendadak atau alasan melebihi 300 karakter
- Test gagal jika rekan cadangan yang ditunjuk sama dengan pemohon cuti
- Test lulus jika input cuti mendadak memenuhi seluruh kriteria dan flag isEmergency tersimpan dengan benar

```go
func TestNewRequestEmergencyLeaveValidation(t *testing.T) {
	rekan := Employee{ID: "e-andi", Role: RoleEmployee}
	submitDate := day(10)
	startDateEmergency := day(12) // < 3 hari
	// Rekan cadangan sama dengan pemohon
	_, err := NewRequest(rina, startDateEmergency, day(12), "Acara", submitDate, WithEmergency(rina.ID, "Alasan mendadak"))
	if !errors.Is(err, ErrEmergencyBackupCannotBeSelf) {
		t.Fatalf("want ErrEmergencyBackupCannotBeSelf, got %v", err)
	}
	// Alasan mendadak kosong
	_, err = NewRequest(rina, startDateEmergency, day(12), "Acara", submitDate, WithEmergency(rekan.ID, "   "))
	if !errors.Is(err, ErrEmergencyReasonRequired) {
		t.Fatalf("want ErrEmergencyReasonRequired, got %v", err)
	}
	// Berhasil jika valid
	req, err := NewRequest(rina, startDateEmergency, day(12), "Acara", submitDate, WithEmergency(rekan.ID, "Keluarga sakit"))
	if err != nil || !req.IsEmergency || req.BackupEmployeeID != rekan.ID {
		t.Fatalf("unexpected emergency request: %+v, %v", req, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Submit service untuk mendukung pengajuan cuti mendadak

Tambahkan skenario pengujian pada service application saat memproses input cuti mendadak dengan data rekan cadangan dan alasan mendadak, serta memastikan trace tersimpan dengan benar.

- Test memvalidasi bahwa service berhasil memproses payload cuti mendadak
- Cuti yang terbuat memiliki field emergencyReason dan backupEmployeeID sesuai data input

```go
func TestSubmitEmergencyLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	input := SubmitInput{
		StartDate: "2026-11-18",
		EndDate: "2026-11-19",
		Reason: "Perlu pulang",
		EmergencyReason: "Ada musibah",
		BackupEmployeeID: "e-budi",
	}
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsEmergency || got.BackupEmployeeID != "e-budi" {
		t.Fatalf("unexpected emergency data: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler HTTP test untuk memverifikasi payload cuti mendadak

Tambahkan pengujian HTTP API endpoint POST /api/v1/leave-requests dengan JSON payload berisi cuti mendadak (emergencyReason dan backupEmployeeId) dan verifikasi respon 201 Created.

- Memanggil POST /api/v1/leave-requests dengan data cuti mendadak menghasilkan status code 201 Created
- Payload balasan memuat data isEmergency, backupEmployeeId, dan emergencyReason

```go
func TestSubmitEmergencyLeaveHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-18","endDate":"2026-11-19","reason":"Urusan keluarga","emergencyReason":"Mendadak","backupEmployeeId":"e-andi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("expected 201, got %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["isEmergency"] != true || data["backupEmployeeId"] != "e-andi" {
		t.Fatalf("unexpected response data: %v", data)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambahkan test UI untuk conditional form cuti mendadak

Perbarui unit test form frontend untuk memeriksa bahwa jika tanggal mulai yang dipilih berjarak kurang dari 3 hari dari hari ini, field 'Alasan Cuti Mendadak' dan 'Rekan Cadangan' muncul dan wajib diisi sebelum form dapat diajukan.

- Field cuti mendadak tampil secara dinamis ketika tanggal mulai < 3 hari dari pengajuan
- Form dicegah untuk submit ke API jika field cuti mendadak masih kosong

```tsx
it("shows emergency fields when start date is less than 3 days ahead and requires them", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-18");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");

  expect(screen.getByLabelText("Alasan Cuti Mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan Cadangan")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).not.toHaveBeenCalled();
});
```

## Risiko

- Apakah tanggal pengajuan yang dipakai untuk menghitung selisih 'kurang dari 3 hari' berbasis tanggal lokal kalender (date-only) atau menggunakan selisih timestamp jam/menit dari created_at?
- Apakah perhitungan 'kurang dari 3 hari setelah tanggal pengajuan' (NOTE-GW-LV-MENDADAK) menghitung hari kerja (business days) atau hari kalender murni?
- Apakah rekan cadangan harus memberikan konfirmasi/persetujuan tersendiri sebelum pengajuan diteruskan ke atasan (LV-002), atau penunjukan bersifat informatif saja?
- Perhitungan selisih tanggal (kurang dari 3 hari) apakah memperhitungkan hari kerja/jam kerja atau hari kalender belum didefinisikan secara eksplisit dalam BPMN.
- BPMN memodelkan LV-023 dan LV-024 sebagai dua User Task paralel di bawah jalur 'Mendadak'. Pada antarmuka pengguna, kedua input digabungkan dalam form pengajuan yang sama; perlu konfirmasi apakah kedua aksi tersebut harus berupa layar terpisah atau boleh disatukan.
- Perhitungan selisih 'kurang dari 3 hari setelah tanggal pengajuan' perlu diselaraskan antara timezone client dan server (apakah berbasis calendar days atau 72 jam).
