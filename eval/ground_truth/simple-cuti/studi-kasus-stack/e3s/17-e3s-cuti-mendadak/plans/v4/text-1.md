# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Tambah kolom urgent_reason dan backup_employee_id pada leave_requests

Buat migrasi skema up baru untuk menambahkan kolom `urgent_reason` (opsional jika bukan cuti mendadak, maksimal 300 karakter sesuai batasan LV-023) dan `backup_employee_id` (foreign key ke employees, pemohon tidak boleh menjadi rekan cadangan) pada tabel `leave_requests`.

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa galat.
- Kolom urgent_reason menolak string lebih dari 300 karakter.
- Constraint check_backup_not_requester menolak jika backup_employee_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '' CHECK (char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk penambahan field cuti mendadak

Buat file migrasi down untuk menghapus constraint check_backup_not_requester serta kolom backup_employee_id dan urgent_reason dari tabel leave_requests.

- Migrasi 000003_urgent_leave.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan scan selectRequest serta Create di PostgreSQL adapter

Perbarui konstanta selectRequest dan fungsi Create (serta scanner terkait) untuk menyertakan urgent_reason dan backup_employee_id saat menyimpan dan mengambil data leave_requests.

- Fungsi Create menyimpan urgent_reason dan backup_employee_id dengan benar ke PostgreSQL.
- Kueri selectRequest mengembalikan field urgent_reason dan backup_employee_id.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada method Create:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.UrgentReason, req.BackupEmployeeID,
).Scan(&created.ID); err != nil {
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui aturan domain dan entitas LeaveRequest untuk pengajuan cuti mendadak

Tambahkan definisi error (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup), konstanta Trace (TraceUrgentReason = 'LV-023', TraceBackup = 'LV-024'), serta perbarui struct LeaveRequest dan fungsi NewRequest untuk memeriksa kondisi cuti mendadak (apakah tanggal mulai kurang dari 3 hari dari tanggal pengajuan). Jika mendadak, validasi alasan mendadak (wajib, max 300 karakter) dan rekan cadangan (wajib, bukan pemohon).

- Fungsi mengembalikan ErrUrgentReasonRequired jika pengajuan mendadak dan urgentReason kosong
- Fungsi mengembalikan ErrUrgentReasonTooLong jika urgentReason melebihi 300 karakter
- Fungsi mengembalikan ErrBackupRequired atau ErrSelfBackup jika rekan cadangan tidak valid atau sama dengan pemohon
- Pengajuan cuti tidak mendadak tetap valid tanpa alasan mendadak dan rekan cadangan

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent reason required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired        = errors.New("backup colleague required")
	ErrSelfBackup            = errors.New("backup cannot be self")
)

const (
	MaxUrgentReasonLength = 300
	TraceUrgentReason     = "LV-023"
	TraceBackup           = "LV-024"
)

func IsUrgent(start, now time.Time) bool {
	startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, time.UTC)
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	return startDate.Sub(nowDate) < 3*24*time.Hour
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk mendukung cuti mendadak

Perluas struct SubmitInput dengan field UrgentReason dan BackupEmployeeID. Di dalam Service.Submit, validasi rekan cadangan (jika diberikan/dibutuhkan) dengan memanggil s.actor atau s.Store, lalu serahkan data ke domain.NewRequest.

- Service.Submit menerima UrgentReason dan BackupEmployeeID dari SubmitInput
- Service.Submit berhasil memproses pengajuan cuti reguler maupun mendadak
- Error dari validasi domain diteruskan dengan benar ke caller

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Di dalam Submit:
var backup *domain.Employee
if in.BackupEmployeeID != "" {
	b, err := s.actor(ctx, in.BackupEmployeeID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	backup = &b
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Sesuaikan mapping error HTTP pada endpoint submit

Perbarui fungsi penanganan error pada handler.go agar memetakan error baru domain terkait cuti mendadak (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup) ke status HTTP 400 Bad Request dengan pesan yang sesuai.

- POST /leave-requests mengembalikan HTTP 400 jika alasan cuti mendadak kosong saat tanggal mulai < 3 hari
- POST /leave-requests mengembalikan HTTP 400 jika rekan cadangan adalah diri sendiri
- POST /leave-requests mengembalikan HTTP 201 jika data cuti mendadak lengkap dan valid

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."})
case errors.Is(err, domain.ErrUrgentReasonTooLong):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."})
case errors.Is(err, domain.ErrBackupRequired), errors.Is(err, domain.ErrSelfBackup):
	respond(w, http.StatusBadRequest, problem{"INVALID_BACKUP", "Rekan cadangan harus karyawan lain yang valid."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput pada client API frontend

Tambahkan properti opsional urgent_reason dan backup_employee_id pada interface LeaveRequestInput dan interface LeaveRequest.

- TypeScript mengizinkan properti urgent_reason dan backup_employee_id pada LeaveRequestInput
- submitLeaveRequest mengirimkan payload JSON yang memuat kedua field tersebut bila diisi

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
  backup_employee_name?: string;
  status: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Meneruskan daftar karyawan ke form pengajuan cuti

Perbarui komponen LeaveWorkspace untuk meneruskan daftar karyawan (employees) ke LeaveRequestForm agar form dapat menyediakan opsi pemilihan rekan cadangan (LV-024) yang mengecualikan aktor yang sedang aktif.

- LeaveRequestForm menerima prop employees dari LeaveWorkspace
- Komponen LeaveWorkspace dapat dirender tanpa error TypeScript

```tsx
<LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah deteksi cuti mendadak, alasan mendadak, dan pemilihan rekan cadangan

Perbarui LeaveRequestForm untuk mendeteksi apakah pengajuan merupakan cuti mendadak (< 3 hari dari hari ini berdasarkan NOTE-GW-LV-MENDADAK). Jika mendadak, tampilkan input alasan cuti mendadak (maksimal 300 karakter sesuai NOTE-LV-023) dan dropdown pemilihan rekan cadangan yang berisi karyawan lain selain actorId (NOTE-LV-024). Validasi field tersebut wajib diisi sebelum pemanggilan submitLeaveRequest.

- Jika startDate berjarak kurang dari 3 hari dari tanggal pengajuan, form menampilkan kolom alasan mendadak dan dropdown rekan cadangan
- Dropdown rekan cadangan hanya memuat karyawan lain selain pemohon (actorId)
- Input alasan mendadak dibatasi maksimal 300 karakter dan wajib diisi
- Form tidak dapat disubmit jika alasan mendadak atau rekan cadangan kosong ketika kondisi cuti mendadak terpenuhi

```tsx
const isMendadak = Boolean(startDate && (new Date(startDate).getTime() - new Date().setHours(0,0,0,0)) < 3 * 86400000);
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

if (isMendadak) {
  if (!urgentReason.trim()) { setError("Alasan mendadak wajib diisi."); return; }
  if (urgentReason.length > 300) { setError("Alasan mendadak maksimal 300 karakter."); return; }
  if (!backupEmployeeId) { setError("Rekan cadangan wajib dipilih."); return; }
}

// JSX render conditional fields:
{isMendadak && (
  <div className="leave-form__urgent-fields">
    <label>Alasan Cuti Mendadak (maks 300 karakter)
      <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
    </label>
    <label>Rekan Cadangan
      <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
        <option value="">-- Pilih Rekan Cadangan --</option>
        {employees.filter(e => e.id !== actorId).map(e => <option key={e.id} value={e.id}>{e.name}</option>)}
      </select>
    </label>
  </div>
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan alasan cuti mendadak dan rekan cadangan pada panel tinjau cuti atasan

Perbarui komponen ReviewItem untuk menampilkan rincian alasan cuti mendadak dan nama rekan cadangan apabila data tersebut tersedia pada request yang sedang ditinjau.

- Jika permohonan cuti memiliki data alasan mendadak, informasi tersebut muncul di kartu peninjauan manajer
- Jika ada rekan cadangan, nama rekan cadangan ditampilkan

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.urgentReason && (
    <div className="leave-review__urgent-info">
      <p><strong>Alasan Mendadak:</strong> {request.urgentReason}</p>
      {request.backupEmployeeName && <p><strong>Rekan Cadangan:</strong> {request.backupEmployeeName}</p>}
    </div>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk field cuti mendadak dan info peninjauan

Tambahkan class CSS .leave-form__urgent-fields dan .leave-review__urgent-info untuk memberi visual styling dan pembatas yang rapi pada kolom input alasan cuti mendadak, dropdown rekan cadangan, serta informasi di kartu review atasan.

- Field cuti mendadak di formulir terbungkus dengan rapi dan memiliki jarak yang konsisten
- Tampilan informasi mendadak pada peninjauan memiliki styling latar belakang dan border pembeda

```css
.leave-form__urgent-fields {
  display: grid;
  gap: var(--space);
  padding: 12px;
  background: var(--color-surface-muted, #f8fafc);
  border-radius: 6px;
  border-left: 3px solid var(--color-accent);
}

.leave-review__urgent-info {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-surface-muted, #f8fafc);
  border-radius: 4px;
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCutiMendadakValidation

Tambah unit test domain untuk validasi cuti mendadak, alasan mendadak, dan rekan cadangan

Menambahkan skenario unit test pada domain: mendeteksi pengajuan cuti mendadak (kurang dari 3 hari dari tanggal pengajuan), validasi bahwa alasan mendadak wajib diisi dan maksimal 300 karakter jika mendadak, serta validasi bahwa rekan cadangan wajib dipilih dan tidak boleh pemohon itu sendiri.

- `go test ./backend/internal/leave/domain/...` berjalan sukses.
- Error ErrUrgentReasonRequired muncul jika alasan mendadak kosong saat start date < 3 hari.
- Error ErrUrgentReasonTooLong muncul jika alasan mendadak melebihi 300 karakter.
- Error ErrBackupCannotBeSelf muncul jika backupEmployeeId sama dengan pemohon.

```go
func TestNewRequestCutiMendadakValidation(t *testing.T) {
	submitDate := day(10)
	// Cuti mendadak: start date < 3 hari dari pengajuan (misal day 11)
	_, err := NewRequest(rina, day(11), day(12), "Acara", submitDate, "", "e-budi")
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	_, err = NewRequest(rina, day(11), day(12), "Acara", submitDate, strings.Repeat("a", 301), "e-budi")
	if !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	_, err = NewRequest(rina, day(11), day(12), "Acara", submitDate, "Alasan darurat", rina.ID)
	if !errors.Is(err, ErrBackupCannotBeSelf) {
		t.Fatalf("want ErrBackupCannotBeSelf, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeaveRequest

Tambah unit test service application untuk alur pengajuan cuti mendadak

Menambahkan unit test pada service SubmitInput untuk skenario cuti mendadak yang menyertakan alasan mendadak dan rekan cadangan serta mencatat log jejak trace yang relevan.

- `go test ./backend/internal/leave/application/...` lolos pengujian.
- Submit berhasil menyimpan data pengajuan dengan field IsUrgent true, UrgentReason, dan BackupEmployeeID terisi.

```go
func TestSubmitUrgentLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	input := SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-12",
		Reason:           "Keluarga darurat",
		UrgentReason:     "Rumah kebanjiran",
		BackupEmployeeID: "e-tono",
	}
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsUrgent || got.UrgentReason != "Rumah kebanjiran" || got.BackupEmployeeID != "e-tono" {
		t.Fatalf("unexpected urgent request fields: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveRequestHTTP

Tambah handler HTTP test untuk payload pengajuan cuti mendadak

Menguji endpoint POST /api/v1/leave-requests ketika menerima properti urgentReason dan backupEmployeeId.

- `go test ./backend/internal/leave/adapter/http/...` lulus.
- Endpoint POST mengembalikan status 201 Created dan properti urgentReason serta backupEmployeeId pada body.

```go
func TestSubmitUrgentLeaveRequestHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat","urgentReason":"Keluarga sakit","backupEmployeeId":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit urgent: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgentReason"] != "Keluarga sakit" || data["backupEmployeeId"] != "e-budi" {
		t.Fatalf("unexpected response data: %+v", data)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah unit test form frontend saat tanggal mulai terdeteksi mendadak

Menambahkan pengujian pada komponen form cuti ketika tanggal mulai < 3 hari ke depan, field alasan mendadak dan pilihan rekan cadangan ditampilkan serta divalidasi.

- Test frontend di vitest lolos pengujian (`npm run test` atau `vitest run`).
- Field Alasan Cuti Mendadak dan Rekan Cadangan muncul jika tanggal memenuhi kriteria cuti mendadak dan disertakan dalam payload API.

```tsx
  it("shows urgent reason and backup employee inputs when start date is less than 3 days away", async () => {
    const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r2" } as api.LeaveRequest);
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
    const user = userEvent.setup();
    
    // Asumsi tanggal hari ini dimock atau relative date < 3 hari
    await user.type(screen.getByLabelText("Mulai"), "2026-11-11");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-12");
    await user.type(screen.getByLabelText("Alasan"), "Urusan darurat");
    
    expect(screen.getByLabelText("Alasan Cuti Mendadak")).toBeInTheDocument();
    expect(screen.getByLabelText("Rekan Cadangan")).toBeInTheDocument();
    
    await user.type(screen.getByLabelText("Alasan Cuti Mendadak"), "Keluarga butuh bantuan");
    await user.selectOptions(screen.getByLabelText("Rekan Cadangan"), "e-tono");
    await user.click(screen.getByRole("button", { name: "Ajukan" }));
    
    expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
      urgentReason: "Keluarga butuh bantuan",
      backupEmployeeId: "e-tono",
    }));
  });
```

## Risiko

- BPMN mendefinisikan gateway paralel GW-LV-LENGKAP-SPLIT untuk LV-023 dan LV-024, tetapi belum merinci apakah entri data cuti mendadak dilakukan dalam satu formulir pengajuan awal atau melalui tahapan/antarmuka terpisah.
- BPMN memodelkan LV-023 dan LV-024 sebagai user task terpisah dalam parallel gateway setelah gateway cuti mendadak; perlu konfirmasi apakah input ini diisi langsung dalam form pengajuan awal (single submit) atau sebagai interaksi multi-step terpisah.
- BPMN belum menspesifikasikan zona waktu yang digunakan untuk menghitung selisih 3 hari antara tanggal pengajuan dan tanggal mulai cuti.
- Perhitungan selisih hari cuti mendadak (< 3 hari) di frontend menggunakan zona waktu lokal browser pengguna; pastikan logika konsisten dengan kalkulasi tanggal pengajuan di backend.
- Apakah perhitungan kurang dari 3 hari memperhitungkan jam kerja/hari kerja (business days) atau hari kalender biasa?
- Apakah jika tanggal pengajuan cuti normal (>= 3 hari), field rekan cadangan bersifat opsional atau sepenuhnya dilarang untuk diisi?
