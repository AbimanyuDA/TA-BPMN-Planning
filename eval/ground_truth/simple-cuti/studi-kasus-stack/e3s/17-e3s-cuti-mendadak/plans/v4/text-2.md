# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom dan constraint untuk cuti mendadak pada tabel leave_requests

Buat migrasi skema up baru untuk menambahkan kolom `is_urgent` (boolean default false), `urgent_reason` (teks opsional dengan batas maksimal 300 karakter), dan `backup_employee_id` (foreign key ke employees opsional). Tambahkan check constraint untuk memastikan bahwa jika `is_urgent` bernilai true, maka `urgent_reason` tidak kosong (1 s.d. 300 karakter), `backup_employee_id` terisi, serta `backup_employee_id` tidak sama dengan `employee_id`.

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan pada database PostgreSQL.
- Insert cuti mendadak (is_urgent = true) tanpa urgent_reason atau backup_employee_id ditolak oleh constraint.
- Insert cuti mendadak di mana backup_employee_id sama dengan employee_id ditolak oleh constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_urgent_leave CHECK (
        (NOT is_urgent AND urgent_reason = '' AND backup_employee_id IS NULL)
        OR
        (is_urgent AND char_length(urgent_reason) BETWEEN 1 AND 300 AND backup_employee_id IS NOT NULL AND backup_employee_id <> employee_id)
    );
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Rollback kolom cuti mendadak dari tabel leave_requests

Buat file migrasi down untuk membatalkan penambahan constraint dan kolom-kolom cuti mendadak pada tabel `leave_requests`.

- Migrasi 000003_urgent_leave.down.sql berhasil mengeksekusi rollback dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_urgent_leave,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason,
    DROP COLUMN IF EXISTS is_urgent;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri SQL dan pemindaian data cuti mendadak pada Store

Perbarui konstanta query `selectRequest` dan fungsi `Create` serta fungsi pemindaian baris di store postgres agar mendukung kolom baru: `is_urgent`, `urgent_reason`, dan `backup_employee_id`.

- Fungsi Store.Create berhasil menyimpan record cuti baik cuti biasa maupun cuti mendadak beserta alasan mendadak dan rekan cadangan.
- Kueri pengambilan data permintaan cuti mengembalikan nilai is_urgent, urgent_reason, dan backup_employee_id dengan tepat.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_urgent, r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_urgent, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, NULLIF($10, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi dan model domain untuk cuti mendadak

Tambahkan konstanta batas karakter alasan cuti mendadak (MaxEmergencyReasonLength = 300), konstanta error terkait (ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, ErrBackupRequired, ErrBackupSelf), dan field baru pada LeaveRequest (IsEmergency bool, EmergencyReason string, BackupEmployeeID string). Perbarui fungsi NewRequest atau tambahkan parameter/logika untuk menentukan kondisi cuti mendadak (tanggal mulai kurang dari 3 hari dari tanggal pengajuan / now) serta validasi alasan mendadak dan rekan cadangan (tidak boleh diri sendiri).

- Pengajuan dengan selisih tanggal mulai < 3 hari dari waktu pengajuan ditandai sebagai cuti mendadak (isEmergency = true).
- Jika cuti mendadak, pengajuan tanpa alasan mendadak mengembalikan ErrEmergencyReasonRequired.
- Jika cuti mendadak, pengajuan dengan alasan mendadak lebih dari 300 karakter mengembalikan ErrEmergencyReasonTooLong.
- Jika cuti mendadak, pengajuan tanpa rekan cadangan atau dengan rekan cadangan yang sama dengan ID pemohon mengembalikan error ErrBackupRequired atau ErrBackupSelf.

```go
const MaxEmergencyReasonLength = 300

var (
	ErrEmergencyReasonRequired = errors.New("emergency reason required")
	ErrEmergencyReasonTooLong  = errors.New("emergency reason too long")
	ErrBackupRequired          = errors.New("backup employee required")
	ErrBackupSelf              = errors.New("backup cannot be self")
)

func IsEmergencyLeave(start, now time.Time) bool {
	// Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan
	return start.Sub(now) < 3*24*time.Hour
}

func NewRequest(employee Employee, start, end time.Time, reason string, emergencyReason string, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... existing validations ...
	isEmergency := IsEmergencyLeave(start, now)
	if isEmergency {
		emergencyReason = strings.TrimSpace(emergencyReason)
		if emergencyReason == "" {
			return LeaveRequest{}, ErrEmergencyReasonRequired
		}
		if len([]rune(emergencyReason)) > MaxEmergencyReasonLength {
			return LeaveRequest{}, ErrEmergencyReasonTooLong
		}
		if strings.TrimSpace(backupEmployeeID) == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
		if backupEmployeeID == employee.ID {
			return LeaveRequest{}, ErrBackupSelf
		}
	}
	return LeaveRequest{
		EmployeeID:        employee.ID,
		EmployeeName:      employee.Name,
		StartDate:         start,
		EndDate:           end,
		Days:              days,
		Reason:            reason,
		IsEmergency:       isEmergency,
		EmergencyReason:   emergencyReason,
		BackupEmployeeID:  backupEmployeeID,
		Status:            StatusSubmitted,
		CreatedAt:         now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field EmergencyReason dan BackupEmployeeID pada struct SubmitInput. Sesuaikan pemanggilan domain.NewRequest dengan menyertakan nilai EmergencyReason dan BackupEmployeeID.

- SubmitInput menerima field emergency_reason dan backup_employee_id dari payload JSON.
- Service.Submit memvalidasi data dan meneruskan nilai field tersebut ke domain.NewRequest.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	EmergencyReason  string `json:"emergency_reason,omitempty"`
	BackupEmployeeID string `json:"backup_employee_id,omitempty"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.EmergencyReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error cuti mendadak ke HTTP response pada handler

Perbarui fungsi helper penanganan error (fail) untuk memetakan ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, ErrBackupRequired, dan ErrBackupSelf ke HTTP status 400 Bad Request dengan pesan yang sesuai.

- Request cuti mendadak yang melanggar validasi menghasilkan HTTP 400 dengan kode error dan pesan masalah yang tepat.

```go
case errors.Is(err, domain.ErrEmergencyReasonRequired):
	respond(w, http.StatusBadRequest, problem{"EMERGENCY_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."})
case errors.Is(err, domain.ErrEmergencyReasonTooLong):
	respond(w, http.StatusBadRequest, problem{"EMERGENCY_REASON_TOO_LONG", "Alasan cuti mendadak paling banyak 300 karakter."})
case errors.Is(err, domain.ErrBackupRequired):
	respond(w, http.StatusBadRequest, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib ditunjuk."})
case errors.Is(err, domain.ErrBackupSelf):
	respond(w, http.StatusBadRequest, problem{"BACKUP_SELF", "Rekan cadangan harus karyawan lain, bukan pemohon."})

```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui antarmuka TypeScript untuk input dan model cuti

Tambahkan emergency_reason dan backup_employee_id ke tipe LeaveRequestInput serta field is_emergency, emergency_reason, dan backup_employee_id ke tipe LeaveRequest pada klien API frontend.

- Tipe TypeScript LeaveRequestInput dan LeaveRequest memuat field emergency_reason dan backup_employee_id.
- Fungsi submitLeaveRequest dapat mengirimkan input tambahan tersebut tanpa kompilasi error.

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
  is_emergency?: boolean;
  emergency_reason?: string | null;
  backup_employee_id?: string | null;
  status: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke komponen form pengajuan cuti

Perbarui pemanggilan `LeaveRequestForm` di dalam `LeaveWorkspace` agar meneruskan prop daftar karyawan (`employees`), sehingga form cuti dapat menampilkan pilihan rekan cadangan jika pengajuan merupakan cuti mendadak.

- Komponen `LeaveRequestForm` menerima prop `employees` berisi daftar karyawan.
- Form dapat mengakses daftar rekan kerja untuk pemilihan rekan cadangan.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={(req) => {
    setRequests((prev) => [req, ...prev]);
  }}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan field alasan cuti mendadak dan pemilihan rekan cadangan saat cuti mendadak

Hitung apakah cuti termasuk kategori mendadak (tanggal mulai kurang dari 3 hari dari tanggal pengajuan / hari ini). Jika mendadak, tampilkan input alasan cuti mendadak (LV-023, wajib diisi, maksimal 300 karakter) dan pilihan rekan cadangan (LV-024, karyawan lain bukan pemohon). Sertakan data ini pada pemanggilan API submit leave request.

- Jika tanggal mulai cuti kurang dari 3 hari dari hari pengajuan, form menampilkan field alasan cuti mendadak dan dropdown rekan cadangan.
- Alasan cuti mendadak memiliki batas maksimum 300 karakter dan bersifat wajib.
- Daftar pilihan rekan cadangan tidak memuat nama pemohon (actorId).
- Pengiriman form berhasil meneruskan field cuti mendadak.

```tsx
const isEmergency = useMemo(() => {
  if (!startDate) return false;
  const diff = (new Date(startDate).getTime() - new Date().setHours(0,0,0,0)) / (1000 * 60 * 60 * 24);
  return diff < 3;
}, [startDate]);

{isEmergency && (
  <>
    <label>
      Alasan cuti mendadak
      <textarea required maxLength={300} value={emergencyReason} onChange={(e) => setEmergencyReason(e.target.value)} />
    </label>
    <label>
      Rekan cadangan
      <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
        <option value="">Pilih rekan...</option>
        {employees.filter((emp) => emp.id !== actorId).map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
    </label>
  </>
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel tinjauan atasan

Tampilkan badge cuti mendadak, alasan cuti mendadak, serta nama rekan cadangan pada item permintaan cuti di `ReviewItem` untuk membantu atasan meninjau (LV-002).

- Item tinjauan menampilkan badge atau penanda jika pengajuan merupakan cuti mendadak.
- Alasan mendadak dan nama rekan cadangan muncul jika tersedia pada data pengajuan.

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
    {request.isEmergency && <span className="leave-badge leave-badge--emergency">Mendadak</span>}
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.emergencyReason && (
    <p className="leave-review__emergency"><strong>Alasan mendadak:</strong> {request.emergencyReason}</p>
  )}
  {request.backupEmployeeName && (
    <p className="leave-review__backup"><strong>Rekan cadangan:</strong> {request.backupEmployeeName}</p>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk badge cuti mendadak dan rincian penugasan cadangan

Tambahkan kelas CSS untuk `.leave-badge--emergency`, `.leave-review__emergency`, dan `.leave-review__backup` agar tampilan informasi cuti mendadak selaras dengan tema antarmuka.

- Badge cuti mendadak tampil dengan aksen warna peringatan yang jelas.
- Rincian alasan mendadak dan rekan cadangan tertata rapi di kartu ulasan.

```css
.leave-badge--emergency {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 999px;
  color: #b91c1c;
  background: #fee2e2;
}

.leave-review__emergency,
.leave-review__backup {
  font-size: 0.875rem;
  margin-top: 4px;
  color: var(--color-ink);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestUrgentLeaveValidation

Tambah unit test validasi cuti mendadak pada NewRequest

Menambahkan test case untuk memastikan NewRequest memvalidasi aturan cuti mendadak (kurang dari 3 hari dari pengajuan): alasan mendadak wajib dan maksimal 300 karakter (LV-023), serta rekan cadangan wajib karyawan lain dan tidak boleh pemohon sendiri (LV-024).

- Pengujian memverifikasi error ketika cuti mendadak diajukan tanpa alasan mendadak atau melebihi 300 karakter
- Pengujian memverifikasi error jika rekan cadangan kosong atau sama dengan pemohon
- Pengujian memastikan pembuatan berhasil jika input cuti mendadak valid

```go
func TestNewRequestUrgentLeave(t *testing.T) {
	submitDate := time.Date(2026, 11, 10, 8, 0, 0, 0, time.UTC)
	urgentStart := time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC) // < 3 hari
	cases := []struct {
		name         string
		urgentReason string
		backupEmpID  string
		want         error
	}{
		{"blank urgent reason", "   ", "e-agus", ErrUrgentReasonRequired},
		{"urgent reason too long", string(make([]byte, 301)), "e-agus", ErrUrgentReasonTooLong},
		{"backup cannot be requester", "Darurat keluarga", rina.ID, ErrInvalidBackupEmployee},
		{"missing backup", "Darurat keluarga", "", ErrInvalidBackupEmployee},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, urgentStart, urgentStart, "Alasan", submitDate, c.urgentReason, c.backupEmpID)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeave

Tambah unit test aplikasi untuk pengajuan cuti mendadak

Menambahkan skenario pengetesan pada service.Submit ketika parameter cuti mendadak disertakan, memastikan data urgentReason dan backupEmployeeID tersimpan dengan benar pada store.

- Test memastikan service.Submit berhasil mengembalikan request dengan field urgentReason dan backupEmployeeID tersimpan
- Test memverifikasi log event atau trace sesuai aliran proses

```go
func TestSubmitUrgentLeaveSuccess(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:        "2026-11-12",
		EndDate:          "2026-11-13",
		Reason:           "Urusan penting",
		UrgentReason:     "Keluarga sakit mendadak",
		BackupEmployeeID: "e-agus",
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

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveEndpoint

Tambah integrasi/handler test untuk endpoint submit cuti mendadak

Menguji request HTTP POST /api/v1/leave-requests dengan payload cuti mendadak serta memverifikasi response status 201 Created dan field baru dalam response body.

- Request POST dengan payload cuti mendadak menghasilkan status code 201
- Field urgentReason dan backupEmployeeId ada dalam response data

```go
func TestSubmitUrgentLeaveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Cuti","urgentReason":"Keluarga sakit","backupEmployeeId":"e-agus"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("expected 201, got %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgentReason"] != "Keluarga sakit" || data["backupEmployeeId"] != "e-agus" {
		t.Fatalf("unexpected response data: %v", data)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah unit test pengujian form cuti untuk kondisi cuti mendadak

Menambahkan pengujian pada form UI LeaveRequestForm: memastikan input alasan mendadak dan rekan cadangan muncul/divalidasi jika tanggal mulai kurang dari 3 hari dari tanggal saat ini, serta dikirim ke API submitLeaveRequest.

- Form menampilkan pesan error atau memvalidasi field tambahan saat tanggal mulai kurang dari 3 hari
- Form mengirimkan atribut urgentReason dan backupEmployeeId ke fungsi API submitLeaveRequest ketika diisi dengan benar

```tsx
it("requires urgent reason and backup when leave is urgent", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-11");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-12");
  await user.type(screen.getByLabelText("Alasan"), "Keperluan");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByText(/alasan mendadak wajib diisi/i)).toBeInTheDocument();
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText("Alasan Mendadak"), "Darurat");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-agus");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgentReason: "Darurat",
    backupEmployeeId: "e-agus",
  }));
});
```

## Risiko

- Bagaimana penanganan data pemohon cuti lama (existing records) terhadap foreign key constraint dan nullability rekan cadangan jika data diperbarui?
- Apakah rekan cadangan harus berstatus aktif atau memiliki peran tertentu dalam tabel employees selain sekadar 'bukan pemohon'?
- Apakah verifikasi keberadaan ID rekan cadangan di database harus divalidasi ke data store/user repository sebelum disimpan, atau cukup validasi format string dan bahwa ID bukan pemohon sendiri?
- Perhitungan 3 hari cuti mendadak di client dapat berbeda karena perbedaan zona waktu lokal browser dengan server jika tidak disinkronkan.
- Perhitungan persis 'kurang dari 3 hari setelah tanggal pengajuan' perlu diselaraskan apakah berdasarkan selisih 72 jam kalender atau hari kalender murni.
