# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk mendukung cuti mendadak

Menambahkan kolom `urgent_reason` (alasan cuti mendadak) dan `backup_employee_id` (rekan cadangan) pada tabel `leave_requests`. Kolom `urgent_reason` memiliki batasan maksimal 300 karakter. Kolom `backup_employee_id` merujuk ke tabel `employees(id)`. Ditambahkan pula CHECK constraint untuk memastikan `backup_employee_id` tidak boleh sama dengan `employee_id`.

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan pada database.
- Kolom `urgent_reason` menolak string dengan panjang lebih dari 300 karakter.
- Kolom `backup_employee_id` menolak nilai foreign key yang sama dengan `employee_id`.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '' CHECK (char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat skrip rollback migrasi untuk cuti mendadak

Menghapus kolom `urgent_reason` dan `backup_employee_id` serta constraint terkait dari tabel `leave_requests` saat migrasi di-rollback.

- Migrasi 000003_urgent_leave.down.sql berhasil mengeksekusi rollback dan mengembalikan skema tabel `leave_requests` ke versi sebelumnya tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri Create dan selectRequest untuk menyimpan dan membaca kolom cuti mendadak

Perbarui `selectRequest` untuk membaca kolom `r.urgent_reason` dan `COALESCE(r.backup_employee_id, '')`. Perbarui fungsi `Create` agar menyertakan nilai `req.UrgentReason` dan nullable/zero-check untuk `req.BackupEmployeeID` pada pernyataan SQL INSERT.

- Store.Create berhasil menyimpan entitas leave request yang memiliki `urgent_reason` dan `backup_employee_id`.
- Store.Create dapat menerima string kosong untuk cuti non-mendadak (urgent_reason kosong dan backup_employee_id NULL di database).
- Kueri pembacaan data berhasil memetakan kembali nilai `urgent_reason` dan `backup_employee_id`.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
var backupID *string
if req.BackupEmployeeID != "" {
	backupID = &req.BackupEmployeeID
}
err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.UrgentReason, backupID,
).Scan(&created.ID)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui model LeaveRequest dan validasi NewRequest untuk menangani cuti mendadak

Tambahkan field `UrgentReason` dan `BackupEmployeeID` pada struct `LeaveRequest`. Tambahkan konstanta trace `TraceUrgentReason = "LV-023"` dan `TraceBackupEmployee = "LV-024"`, konstanta `MaxUrgentReasonLength = 300`, serta error `ErrUrgentReasonRequired`, `ErrUrgentReasonTooLong`, `ErrBackupEmployeeRequired`, dan `ErrBackupEmployeeSelf`. Modifikasi fungsi `NewRequest` (atau sediakan parameter/fungsi input) agar mengevaluasi gateway GW-LV-MENDADAK: cuti mendadak jika `start` kurang dari 3 hari kalender setelah tanggal pengajuan (`now`). Jika mendadak, validasi bahwa `urgentReason` tidak kosong dan panjang karakternya <= 300, serta `backupEmployeeID` wajib diisi dan tidak boleh sama dengan `employee.ID`. Jika tidak mendadak, field tersebut dikosongkan.

- Pengajuan cuti dengan selisih tanggal mulai < 3 hari dari tanggal pengajuan tanpa alasan mendadak mengembalikan ErrUrgentReasonRequired
- Pengajuan cuti mendadak dengan alasan lebih dari 300 karakter mengembalikan ErrUrgentReasonTooLong
- Pengajuan cuti mendadak dengan rekan cadangan kosong mengembalikan ErrBackupEmployeeRequired
- Pengajuan cuti mendadak dengan rekan cadangan sama dengan pemohon mengembalikan ErrBackupEmployeeSelf
- Pengajuan cuti normal (>= 3 hari ke depan) mengabaikan/mengosongkan alasan mendadak dan rekan cadangan

```go
const (
	MaxUrgentReasonLength = 300
	TraceUrgentReason     = "LV-023"
	TraceBackupEmployee   = "LV-024"
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupEmployeeRequired = errors.New("backup employee is required")
	ErrBackupEmployeeSelf   = errors.New("backup employee cannot be self")
)

func IsUrgent(start, now time.Time) bool {
	return start.Before(now.Truncate(24*time.Hour).AddDate(0, 0, 3))
}

func NewRequest(employee Employee, start, end time.Time, reason string, urgentReason, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar employee.Role, end.Before(start), days, reason ...
	if IsUrgent(start, now) {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urb)) > MaxUrgentReasonLength {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		backupEmployeeID = strings.TrimSpace(backupEmployeeID)
		if backupEmployeeID == "" {
			return LeaveRequest{}, ErrBackupEmployeeRequired
		}
		if backupEmployeeID == employee.ID {
			return LeaveRequest{}, ErrBackupEmployeeSelf
		}
	} else {
		urb = ""
		backupEmployeeID = ""
	}
	return LeaveRequest{
		// ... field yang sudah ada ...
		UrgentReason: urb,
		BackupEmployeeID: backupEmployeeID,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field `UrgentReason` dan `BackupEmployeeID` pada struct `SubmitInput`. Pada method `Submit`, jika `backupEmployeeID` diisi pada cuti mendadak, validasi bahwa karyawan cadangan terdaftar di sistem dengan memanggil `s.actor(ctx, in.BackupEmployeeID)`. Lakukan pemanggilan `domain.NewRequest` dengan parameter baru `in.UrgentReason` dan `in.BackupEmployeeID`.

- SubmitInput menerima UrgentReason dan BackupEmployeeID dari request JSON
- Jika backup_employee_id bukan ID karyawan yang valid, Service.Submit mengembalikan error karyawan tidak ditemukan
- Data cuti mendadak tersimpan dengan nilai urgent_reason dan backup_employee_id yang sesuai

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Service.Submit:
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan LeaveRequest pada client API TypeScript

Perbarui interface `LeaveRequestInput` dengan menambahkan field opsional `urgent_reason?: string` dan `backup_employee_id?: string`. Perbarui pula interface `LeaveRequest` untuk menyertakan `urgent_reason: string` dan `backup_employee_id: string`.

- LeaveRequestInput mendukung field urgent_reason dan backup_employee_id
- LeaveRequest memiliki properti urgent_reason dan backup_employee_id
- Fungsi submitLeaveRequest dapat mengirimkan payload berisi urgent_reason dan backup_employee_id

```tsx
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
  status: LeaveStatus;
  urgent_reason: string;
  backup_employee_id: string;
  reviewer_id: string;
  review_note: string;
  created_at: string;
  decided_at: string | null;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke komponen formulir pengajuan cuti

Perbarui pemanggilan `LeaveRequestForm` di dalam `LeaveWorkspace` agar menerima prop `employees={employees}`. Hal ini diperlukan agar formulir pengajuan cuti memiliki daftar rekan kerja untuk dipilih sebagai rekan cadangan (backup employee) pada cuti mendadak (LV-024).

- Komponen `LeaveRequestForm` menerima prop `employees` dengan tipe `Employee[]`.
- Daftar karyawan yang diteruskan tidak kosong setelah inisialisasi API berhasil.

```tsx
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} employees={employees} onSubmitted={reload} />
              )}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input alasan mendadak dan rekan cadangan untuk cuti mendadak

Perbarui antarmuka `LeaveRequestFormProps` dengan menambahkan `employees: Employee[]`. Evaluasi kondisi cuti mendadak (GW-LV-MENDADAK): `startDate` kurang dari 3 hari kalender setelah hari ini. Jika terdeteksi cuti mendadak, tampilkan input alasan cuti mendadak (LV-023, wajib diisi, maksimal 300 karakter) dan pilihan dropdown rekan cadangan (LV-024, wajib dipilih, daftar karyawan tidak mencakup pemohon sendiri). Saat submit, kirim `urgent_reason` dan `backup_employee_id` ke fungsi API `submitLeaveRequest`.

- Field alasan mendadak dan dropdown rekan cadangan muncul jika tanggal mulai < 3 hari dari hari ini.
- Field alasan cuti mendadak memiliki atribut `maxLength={300}` dan validasi wajib diisi jika mendadak.
- Dropdown rekan cadangan hanya menampilkan karyawan selain pemohon (`actorId`).
- Jika bukan cuti mendadak, field mendadak tidak ditampilkan dan tidak dikirimkan ke API.
- Setelah berhasil submit, state input cuti mendadak dibersihkan kembali ke nilai awal.

```tsx
export interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

function isUrgentLeave(startDateStr: string): boolean {
  if (!startDateStr) return false;
  const start = new Date(startDateStr + "T00:00:00Z");
  const today = new Date();
  const threshold = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() + 3));
  return start < threshold;
}

// Di dalam LeaveRequestForm:
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");
const isUrgent = isUrgentLeave(startDate);
const candidates = employees.filter((e) => e.id !== actorId);

// Pada submit():
if (isUrgent) {
  if (urgentReason.trim() === "") {
    setError("Alasan cuti mendadak wajib diisi.");
    return;
  }
  if (backupEmployeeId === "") {
    setError("Rekan cadangan wajib dipilih.");
    return;
  }
}
const created = await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  urgent_reason: isUrgent ? urgentReason.trim() : undefined,
  backup_employee_id: isUrgent ? backupEmployeeId : undefined,
});
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi cuti mendadak pada tabel daftar cuti

Perbarui komponen `LeaveList` agar menampilkan informasi cuti mendadak pada kolom alasan/catatan atau badge jika `r.urgent_reason` ada. Tampilkan label alasan mendadak dan indikasi rekan cadangan jika data tersebut terisi pada objek permintaan cuti.

- Badge 'Mendadak' ditampilkan di kolom tanggal bila `r.urgent_reason` tidak kosong.
- Tabel tetap merender data cuti normal tanpa ada error saat `urgent_reason` kosong.

```tsx
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>
                        {formatRange(r.startDate, r.endDate)}
                        {r.urgent_reason && (
                          <span className="leave-badge leave-badge--urgent">Mendadak</span>
                        )}
                      </td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">
                        {r.reviewNote || (r.urgent_reason ? `Alasan: ${r.urgent_reason}` : "—")}
                      </td>
                    </tr>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan alasan mendadak dan rekan cadangan pada panel peninjauan cuti atasan

Perbarui `ReviewItem` pada `leave-review-panel.tsx` untuk menampilkan bagian khusus cuti mendadak jika `request.urgent_reason` terisi, mencakup teks alasan mendadak dan rekan cadangan (`request.backup_employee_id`).

- Jika pengajuan merupakan cuti mendadak (`urgent_reason` tidak kosong), panel peninjauan menampilkan teks alasan mendadak.
- Jika pengajuan normal, bagian alasan cuti mendadak tidak dirender.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {request.urgent_reason && (
              <div className="leave-review__urgent">
                <p className="leave-badge leave-badge--urgent">Cuti Mendadak</p>
                <p><strong>Alasan:</strong> {request.urgent_reason}</p>
              </div>
            )}
          </div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk badge cuti mendadak dan catatan panel review

Tambahkan aturan CSS untuk kelas `.leave-badge--urgent`, `.leave-form__urgent`, dan `.leave-review__urgent` pada file `frontend/features/leave/leave.css` agar tampilan indikator cuti mendadak dan input terkait terlihat jelas dan selaras dengan tema antarmuka.

- Kelas `.leave-badge--urgent` memiliki warna latar dan teks yang konsisten dengan palette error/rejected.
- Tampilan form dan review panel tetap responsif dan rapi saat input mendadak ditampilkan.

```css
.leave-badge {
  display: inline-block;
  margin-left: 6px;
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 0.75rem;
  font-weight: 600;
}

.leave-badge--urgent {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
}

.leave-review__urgent {
  margin-top: 8px;
  padding: 8px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain NewRequest untuk mencakup validasi cuti mendadak

Perbarui panggilan eksisting `NewRequest` agar sesuai dengan penambahan parameter `urgentReason` dan `backupEmployeeID`. Tambahkan unit test baru yang menguji skenario cuti mendadak (GW-LV-MENDADAK, tanggal mulai < 3 hari dari tanggal pengajuan): validasi alasan mendadak wajib diisi (`ErrUrgentReasonRequired`), alasan melebihi 300 karakter (`ErrUrgentReasonTooLong`), rekan cadangan wajib diisi (`ErrBackupEmployeeRequired`), rekan cadangan tidak boleh diri sendiri (`ErrBackupEmployeeSelf`), serta skenario sukses jika semua data cuti mendadak valid.

- Semua pemanggilan NewRequest yang sudah ada di leave_request_test.go diperbarui dengan parameter kosong untuk cuti non-mendadak dan tetap lolos tes.
- Kasus uji cuti mendadak dengan alasan kosong mengembalikan ErrUrgentReasonRequired.
- Kasus uji cuti mendadak dengan alasan > 300 karakter mengembalikan ErrUrgentReasonTooLong.
- Kasus uji cuti mendadak tanpa rekan cadangan mengembalikan ErrBackupEmployeeRequired.
- Kasus uji cuti mendadak dengan rekan cadangan sama dengan pemohon mengembalikan ErrBackupEmployeeSelf.
- Kasus uji cuti mendadak yang valid berhasil mengembalikan objek LeaveRequest dengan UrgentReason dan BackupEmployeeID yang tepat.

```go
func TestNewRequestUrgentLeave(t *testing.T) {
	// now: 2026-11-10, urgent threshold: start < 2026-11-13
	urgentStart := day(12)
	urgentEnd := day(12)

	// blank urgent reason
	_, err := NewRequest(rina, urgentStart, urgentEnd, "Sakit", "", "e-dimas", now)
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// reason too long (> 300)
	tooLong := strings.Repeat("a", MaxUrgentReasonLength+1)
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Sakit", tooLong, "e-dimas", now)
	if !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// empty backup employee
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Sakit", "Alasan mendadak", "", now)
	if !errors.Is(err, ErrBackupEmployeeRequired) {
		t.Fatalf("want ErrBackupEmployeeRequired, got %v", err)
	}

	// backup cannot be self
	_, err = NewRequest(rina, urgentStart, urgentEnd, "Sakit", "Alasan mendadak", rina.ID, now)
	if !errors.Is(err, ErrBackupEmployeeSelf) {
		t.Fatalf("want ErrBackupEmployeeSelf, got %v", err)
	}

	// valid urgent leave
	req, err := NewRequest(rina, urgentStart, urgentEnd, "Sakit", "Alasan mendadak", "e-dimas", now)
	if err != nil || req.UrgentReason != "Alasan mendadak" || req.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent request: %+v, %v", req, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk mendukung cuti mendadak dan validasi rekan cadangan

Perbarui pengujian pada `service_test.go` untuk memverifikasi alur pengajuan cuti mendadak: verifikasi bahwa cuti mendadak menyimpan `UrgentReason` dan `BackupEmployeeID`, serta memvalidasi rekan cadangan harus terdaftar di sistem melalui `s.actor` (menghasilkan error NotFound jika rekan cadangan tidak valid).

- TestSubmitUrgentLeave memverifikasi rekan cadangan yang tidak terdaftar menghasilkan domain.ErrNotFound.
- TestSubmitUrgentLeave memverifikasi bahwa pengajuan cuti mendadak yang valid menyimpan UrgentReason dan BackupEmployeeID pada domain.LeaveRequest yang dihasilkan.
- Semua pengujian eksisting pada service_test.go tetap berjalan sukses.

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Unknown backup employee
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-11",
		Reason:           "Ada urusan darurat",
		UrgentReason:     "Keluarga sakit keras",
		BackupEmployeeID: "e-nonexistent",
	})
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for unknown backup, got %v", err)
	}

	// Successful urgent leave submission
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate:        "2026-11-11",
		EndDate:          "2026-11-11",
		Reason:           "Ada urusan darurat",
		UrgentReason:     "Keluarga sakit keras",
		BackupEmployeeID: "e-dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != "Keluarga sakit keras" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent fields in request: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integrasi test database Postgres untuk menyimpan dan membaca kolom cuti mendadak

Perbarui pemanggilan `domain.NewRequest` di `TestCreateDecideAndTrace` agar menyertakan parameter `urgentReason` dan `backupEmployeeID`. Tambahkan pengujian integrasi database untuk cuti mendadak guna memverifikasi bahwa `urgent_reason` dan `backup_employee_id` berhasil disimpan ke tabel `leave_requests` dan dapat dibaca kembali secara akurat oleh `store.Request`.

- Pemanggilan NewRequest yang ada diperbarui dengan parameter `"", ""` sehingga tetap valid.
- Permintaan cuti mendadak berhasil disimpan ke database melalui store.Create.
- Kueri store.Request membaca kembali UrgentReason dan BackupEmployeeID yang sesuai dari database.

```go
	urgentReq, _ := domain.NewRequest(
		rina,
		time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC),
		time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC),
		"Darurat",
		"Urusan mendadak penting",
		"e-dimas",
		now,
	)
	urgentCreated, err := store.Create(ctx, urgentReq, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create urgent: %v", err)
	}
	loadedUrgent, err := store.Request(ctx, urgentCreated.ID)
	if err != nil || loadedUrgent.UrgentReason != "Urusan mendadak penting" || loadedUrgent.BackupEmployeeID != "e-dimas" {
		t.Fatalf("load urgent: %v %+v", err, loadedUrgent)
	}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx

Perbarui pengujian LeaveRequestForm untuk memverifikasi input dan validasi cuti mendadak

Perbarui pemanggilan render `LeaveRequestForm` dengan menyertakan prop `employees`. Tambahkan skenario tes ketika tanggal mulai cuti berjarak kurang dari 3 hari dari hari ini (cuti mendadak): pastikan kolom alasan mendadak dan dropdown rekan cadangan muncul, memvalidasi pesan kesalahan jika alasan mendadak belum diisi atau rekan cadangan belum dipilih, serta memastikan payload `urgent_reason` dan `backup_employee_id` terkirim pada `api.submitLeaveRequest`.

- Pengujian eksisting di leave-request-form.test.tsx yang merender LeaveRequestForm diperbarui dengan prop employees dan tetap lolos.
- Formulir menampilkan input alasan cuti mendadak dan seleksi rekan cadangan saat tanggal mulai cuti mendadak dipilih.
- Formulir menampilkan pesan kesalahan jika alasan mendadak kosong atau rekan cadangan belum dipilih pada cuti mendadak.
- submitLeaveRequest dipanggil dengan nilai urgent_reason dan backup_employee_id yang sesuai saat cuti mendadak diajukan.

```tsx
  const mockEmployees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  ];

  it("shows urgent leave fields and requires them when start date is within 3 days", async () => {
    const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const today = new Date();
    const urgentDate = new Date(today.getTime() + 24 * 60 * 60 * 1000).toISOString().split("T")[0];
    const user = userEvent.setup();

    render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);

    await user.type(screen.getByLabelText("Mulai"), urgentDate);
    await user.type(screen.getByLabelText("Selesai"), urgentDate);
    await user.type(screen.getByLabelText("Alasan"), "Keluarga");

    expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Rekan Cadangan/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Ajukan" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Alasan cuti mendadak wajib diisi.");
    expect(submit).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText(/Alasan Cuti Mendadak/i), "Musibah keluarga");
    await user.selectOptions(screen.getByLabelText(/Rekan Cadangan/i), "e-dimas");
    await user.click(screen.getByRole("button", { name: "Ajukan" }));

    expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
      urgent_reason: "Musibah keluarga",
      backup_employee_id: "e-dimas",
    }));
  });
```

## Risiko

- BPMN tidak menjelaskan apakah `urgent_reason` dan `backup_employee_id` harus diwajibkan hanya pada kondisi cuti mendadak lewat CHECK constraint di database atau validasi cukup ditangani di use case / service layer.
- Definisi 'kurang dari 3 hari setelah tanggal pengajuan' perlu dipastikan apakah berbasis perbedaan hari kalender penuh (date diff < 3 hari) atau jam/durasi (72 jam) dari timestamp pengajuan.
- Apakah rekan cadangan harus memberikan persetujuan atau konfirmasi sebelum cuti dapat disetujui atasan? BPMN saat ini hanya mendefinisikan penunjukan (LV-024) tanpa alur persetujuan rekan cadangan.
- Perbedaan zona waktu antara browser pengguna dan backend saat menghitung selisih 3 hari untuk menentukan cuti mendadak dapat menyebabkan inkonsistensi jika tidak diseragamkan ke tanggal kalender/UTC.
- Perhitungan gateway GW-LV-MENDADAK 'kurang dari 3 hari setelah tanggal pengajuan' perlu dipastikan apakah menggunakan zona waktu lokal pengguna atau zona waktu server (UTC) agar penentuan cuti mendadak konsisten antara klien dan server.
