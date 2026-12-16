# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk mendukung cuti mendadak

Menambahkan kolom `urgent_reason` (alasan mendadak, maks 300 karakter) dan `backup_employee_id` (karyawan cadangan yang mereferensikan tabel employees dan tidak boleh sama dengan employee_id) pada tabel `leave_requests`. Tambahkan constraint agar jika salah satu kolom terisi maka kedua kolom wajib terisi, serta constraint batas panjang karakter `char_length(urgent_reason) <= 300` dan `backup_employee_id <> employee_id`.

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan ke basis data PostgreSQL.
- Kolom urgent_reason menolak string lebih dari 300 karakter atau string kosong bila diisi.
- Constraint menolak backup_employee_id yang bernilai sama dengan employee_id.
- Hanya salah satu dari urgent_reason atau backup_employee_id yang terisi akan ditolak constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT,
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_urgent_reason_len CHECK (urgent_reason IS NULL OR (char_length(urgent_reason) BETWEEN 1 AND 300)),
    ADD CONSTRAINT check_backup_employee_diff CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id),
    ADD CONSTRAINT check_urgent_fields CHECK (
        (urgent_reason IS NULL AND backup_employee_id IS NULL) OR
        (urgent_reason IS NOT NULL AND backup_employee_id IS NOT NULL)
    );
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi rollback untuk cuti mendadak

Menghapus kolom `urgent_reason` dan `backup_employee_id` beserta foreign key dan check constraint dari tabel `leave_requests` saat migrasi di-rollback.

- Migrasi 000003_urgent_leave.down.sql berhasil dijalankan tanpa error dan mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_urgent_fields,
    DROP CONSTRAINT IF EXISTS check_backup_employee_diff,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_len,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri dan pemindaian data di postgres adapter Store

Perbarui query konstan `selectRequest` dan fungsi `Create` (serta pemindaian query terkait di Store) untuk membaca dan menyimpan kolom `urgent_reason` dan `backup_employee_id`. Pastikan field `UrgentReason` dan `BackupEmployeeID` pada domain struct disimpan ke dalam tabel `leave_requests` pada satu transaksi yang sama.

- Penyimpanan cuti biasa (bukan mendadak) tetap berhasil dengan kolom urgent_reason dan backup_employee_id bernilai NULL di database.
- Penyimpanan cuti mendadak berhasil mencatat urgent_reason dan backup_employee_id dengan benar ke database.
- Kueri pembacaan cuti (seperti find/get) membaca nilai urgent_reason dan backup_employee_id ke dalam struct domain.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.urgent_reason, ''), COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
	if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text`,
		req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
		req.UrgentReason, req.BackupEmployeeID,
	).Scan(&created.ID); err != nil {
		return err
	}
	return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
})
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest dan validasi NewRequest untuk cuti mendadak

Tambahkan konstanta MaxUrgentReasonLength = 300, error ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup. Perbarui struct LeaveRequest dengan field UrgentReason (string) dan BackupEmployeeID (string). Modifikasi NewRequest atau buat fungsi pembuat permintaan dengan parameter urgentReason dan backupEmployeeID. Hitung selisih kalender antara tanggal pengajuan (now) dan tanggal mulai (start). Jika start < now + 3 hari, permintaan diklasifikasikan sebagai mendadak sehingga urgentReason wajib diisi (1..300 karakter) dan backupEmployeeID wajib diisi serta tidak boleh sama dengan employee.ID. Jika tidak mendadak, pastikan urgentReason dan backupEmployeeID dikosongkan.

- Pengajuan dengan start_date kurang dari 3 hari dari created_at memvalidasi kelengkapan urgentReason dan backupEmployeeID.
- Pengajuan ditolak jika urgentReason kosong atau lebih dari 300 karakter untuk cuti mendadak.
- Pengajuan ditolak jika backupEmployeeID sama dengan ID pemohon.
- Field UrgentReason dan BackupEmployeeID terisi pada domain.LeaveRequest yang dikembalikan.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired        = errors.New("rekan cadangan wajib ditunjuk")
	ErrSelfBackup            = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func IsUrgent(start, now time.Time) bool {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, start.Location())
	return start.Before(today.AddDate(0, 0, 3))
}

// Update LeaveRequest struct with UrgentReason, BackupEmployeeID
// Di NewRequest, evaluasi jika IsUrgent(start, now) maka validasi alasan mendadak dan backup.
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk cuti mendadak

Tambahkan field UrgentReason string `json:"urgent_reason"` dan BackupEmployeeID string `json:"backup_employee_id"` ke dalam struct SubmitInput. Pada method Submit, validasi keberadaan backup employee di sistem melalui store/actor jika backup_employee_id diberikan. Kirimkan UrgentReason dan BackupEmployeeID ke konstruktor domain NewRequest untuk validasi aturan bisnis.

- SubmitInput menerima field urgent_reason dan backup_employee_id dari payload JSON.
- Method Service.Submit meneruskan field urgentReason dan backupEmployeeID ke domain logic dan memanggil Store.Create.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Submit:
req, err := domain.NewRequestWithUrgent(actor, start, end, in.Reason, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submit

Perbarui error mapping pada HTTP handler untuk validasi cuti mendadak

Perbarui pemetaan error domain pada fungsi error mapper (fail) di adapter HTTP agar menerjemahkan ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrSelfBackup ke respon HTTP 422 Unprocessable Entity atau HTTP 400 Bad Request dengan pesan error ramah pengguna yang sesuai.

- Request POST /leave-requests yang melanggar aturan cuti mendadak mengembalikan HTTP 422 dengan pesan problem yang sesuai.

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired),
	errors.Is(err, domain.ErrUrgentReasonTooLong),
	errors.Is(err, domain.ErrBackupRequired),
	errors.Is(err, domain.ErrSelfBackup):
	respond(w, http.StatusUnprocessableEntity, problem{"VALIDATION_ERROR", err.Error()})
// kasus error lainnya tetap
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput dan LeaveRequest pada client API frontend

Perbarui tipe TypeScript LeaveRequestInput dengan menambahkan field opsional urgent_reason?: string dan backup_employee_id?: string. Perbarui tipe LeaveRequest untuk menyertakan urgent_reason?: string dan backup_employee_id?: string.

- Tipe LeaveRequestInput dan LeaveRequest memiliki field urgent_reason dan backup_employee_id.
- submitLeaveRequest mengirimkan payload JSON yang menyertakan urgent_reason dan backup_employee_id jika diisi.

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
  status: string;
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  urgent_reason?: string;
  backup_employee_id?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti untuk mendukung pengisian alasan cuti mendadak dan penunjukan rekan cadangan

Perbarui komponen `LeaveRequestForm` agar menerima properti daftar karyawan `employees` (atau mengambil opsi rekan kerja selain pemohon / `actorId`). Hitung kondisi `isUrgent` berdasarkan tanggal mulai pengajuan (`startDate`): cuti mendadak jika tanggal mulai kurang dari 3 hari setelah tanggal pengajuan (hari ini). Jika `isUrgent` bernilai `true`, tampilkan input tambahan berupa textarea alasan cuti mendadak (wajib diisi, maks 300 karakter sesuai task LV-023 dan note NOTE-LV-023) dan dropdown pemilihan rekan cadangan (wajib dipilih, karyawan lain bukan pemohon sesuai task LV-024 dan note NOTE-LV-024). Validasi input sebelum pengiriman, dan teruskan `urgent_reason` serta `backup_employee_id` ke pemanggilan `submitLeaveRequest`.

- Ketika pengguna memilih tanggal mulai cuti kurang dari 3 hari dari tanggal saat ini, bagian form cuti mendadak (LV-023 dan LV-024) ditampilkan secara dinamis.
- Dropdown rekan cadangan hanya menampilkan karyawan lain selain pemohon (actorId).
- Form menolak pengiriman jika cuti mendadak diajukan tanpa alasan mendadak, alasan melebihi 300 karakter, atau tanpa rekan cadangan terpilih.
- Payload `submitLeaveRequest` menyertakan `urgent_reason` dan `backup_employee_id` ketika `isUrgent` terpenuhi.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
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
    const threeDaysLater = new Date(today);
    threeDaysLater.setDate(today.getDate() + 3);
    return new Date(startDate) < threeDaysLater;
  }, [startDate]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) return setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    if (isUrgent) {
      if (!urgentReason.trim()) return setError("Alasan cuti mendadak wajib diisi.");
      if (urgentReason.length > 300) return setError("Alasan cuti mendadak paling banyak 300 karakter.");
      if (!backupEmployeeId) return setError("Rekan cadangan wajib ditunjuk.");
    }
    setSending(true);
    try {
      const payload: LeaveRequestInput = {
        start_date: startDate,
        end_date: endDate,
        reason,
        urgent_reason: isUrgent ? urgentReason : undefined,
        backup_employee_id: isUrgent ? backupEmployeeId : undefined,
      };
      const created = await submitLeaveRequest(actorId, payload);
      setStartDate(""); setEndDate(""); setReason(""); setUrgentReason(""); setBackupEmployeeId("");
      onSubmitted(created);
    } catch (e) { setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi."); }
    finally { setSending(false); }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm dan ReviewItem

Perbarui komponen `LeaveWorkspace` agar mengoper daftar `employees` ke komponen `LeaveRequestForm` sehingga formulir dapat menyajikan pilihan rekan cadangan, serta ke komponen `LeaveReviewPanel` agar informasi rekan cadangan dapat diresolusi namanya jika diperlukan.

- `LeaveRequestForm` menerima prop `employees` berisi daftar karyawan yang telah dimuat dari API.
- Perubahan actorId secara otomatis memperbarui daftar pilihan rekan cadangan (selain actorId aktif).

```tsx
// Di dalam render LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm
      actorId={actorId}
      employees={employees}
      onSubmitted={() => reload()}
    />
  </div>
  <div className="leave-stack">
    {manager && (
      <LeaveReviewPanel
        actorId={actorId}
        requests={requests}
        employees={employees}
        onDecided={() => reload()}
      />
    )}
    <LeaveList
      title={manager ? "Semua permintaan cuti" : "Permintaan saya"}
      requests={manager ? requests : requests.filter((r) => r.employeeId === actorId)}
      showEmployee={manager}
    />
  </div>
</div>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada panel peninjauan atasan

Perbarui komponen `ReviewItem` pada `LeaveReviewPanel` untuk menampilkan badge indikator atau catatan cuti mendadak beserta isi `urgent_reason` dan nama rekan cadangan (`backup_employee_id`) jika pengajuan cuti merupakan cuti mendadak. Atasan dapat melihat alasan mendadak dan rekan cadangan sebelum memberikan persetujuan atau penolakan.

- Permintaan cuti yang memiliki `urgentReason` menampilkan penanda cuti mendadak beserta detail alasan dan rekan cadangannya di panel peninjauan atasan.
- Permintaan cuti reguler tidak menampilkan elemen detail cuti mendadak.

```tsx
export function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps) {
  // ... state & handler
  const backupName = employees.find((e) => e.id === request.backupEmployeeId)?.name || request.backupEmployeeId;

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari
          {request.urgentReason && <span className="leave-badge-urgent">Mendadak</span>}
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.urgentReason && (
          <div className="leave-urgent-detail">
            <p><strong>Alasan mendadak:</strong> {request.urgentReason}</p>
            {backupName && <p><strong>Rekan cadangan:</strong> {backupName}</p>}
          </div>
        )}
      </div>
      <label htmlFor={noteId} className="leave-review__note">
        Catatan (wajib bila ditolak)
      </label>
      {/* ... text area & buttons */}
    </li>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak pada tabel daftar permintaan cuti

Perbarui komponen `LeaveList` pada tabel daftar permintaan cuti agar menampilkan penanda badge cuti mendadak bila item permintaan cuti memiliki `urgentReason` atau tergolong mendadak, serta menampilkan rekan cadangan jika ada.

- Daftar cuti menampilkan badge 'Mendadak' pada baris pengajuan cuti yang memiliki `urgentReason`.
- Hover atau teks bantuan pada badge menampilkan rincian alasan jika diperlukan.

```tsx
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>
        {formatRange(r.startDate, r.endDate)}
        {r.urgentReason && (
          <span className="leave-badge-urgent" title={`Alasan: ${r.urgentReason}`}>Mendadak</span>
        )}
      </td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form cuti mendadak, badge, dan kartu detail review

Tambahkan selector kelas gaya CSS di `leave.css` untuk field cuti mendadak (`.leave-form__urgent`), badge indikator mendadak (`.leave-badge-urgent`), dan kotak rincian alasan mendadak pada peninjauan (`.leave-urgent-detail`).

- Badge `.leave-badge-urgent` dan kontainer form `.leave-form__urgent` memiliki tampilan visual yang rapi dan sesuai palet tema token CSS.
- Tidak ada style breaking pada layout `.leave-form` atau `.leave-table`.

```css
.leave-badge-urgent {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
  vertical-align: middle;
}

.leave-form__urgent {
  display: grid;
  gap: var(--space);
  padding: 12px;
  background: rgba(155, 44, 44, 0.05);
  border: 1px dashed var(--color-rejected);
  border-radius: var(--radius);
}

.leave-urgent-detail {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--color-page);
  font-size: 0.875rem;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestUrgentValidation

Tambah unit test validasi cuti mendadak pada domain LeaveRequest

Menambahkan pengujian untuk aturan cuti mendadak (GW-LV-MENDADAK, LV-023, LV-024): verifikasi bahwa jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, pengajuan berstatus mendadak dan wajib mengisi alasan mendadak (ErrUrgentReasonRequired) maksimal 300 karakter (ErrUrgentReasonTooLong), serta wajib menunjuk rekan cadangan (ErrBackupRequired) yang tidak boleh diri sendiri (ErrSelfBackup). Jika tanggal mulai >= 3 hari, field cuti mendadak tidak diwajibkan.

- Test gagal bila tanggal mulai < 3 hari dari now dan urgent_reason kosong menghasilkan bukan ErrUrgentReasonRequired.
- Test gagal bila urgent_reason lebih dari 300 karakter menghasilkan bukan ErrUrgentReasonTooLong.
- Test gagal bila backup_employee_id kosong pada cuti mendadak menghasilkan bukan ErrBackupRequired.
- Test gagal bila backup_employee_id sama dengan ID pemohon menghasilkan bukan ErrSelfBackup.
- Test lolos untuk pengajuan mendadak yang valid dan pengajuan normal tanpa data cuti mendadak.

```go
func TestNewRequestUrgentValidation(t *testing.T) {
	urgentStart := now.AddDate(0, 0, 2)
	normalStart := now.AddDate(0, 0, 5)
	cases := []struct {
		name   string
		start  time.Time
		reason string
		backup string
		want   error
	}{
		{"urgent missing reason", urgentStart, "", "e-dimas", ErrUrgentReasonRequired},
		{"urgent reason too long", urgentStart, string(make([]byte, 301)), "e-dimas", ErrUrgentReasonTooLong},
		{"urgent missing backup", urgentStart, "Darurat", "", ErrBackupRequired},
		{"urgent self backup", urgentStart, "Darurat", rina.ID, ErrSelfBackup},
		{"urgent valid", urgentStart, "Darurat", "e-dimas", nil},
		{"normal no urgent fields needed", normalStart, "", "", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequestWithUrgent(rina, c.start, c.start.AddDate(0, 0, 1), "Alasan biasa", c.reason, c.backup, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeave

Tambah unit test service submit untuk pengajuan cuti mendadak

Menambahkan test case di `service_test.go` untuk menguji alur `Submit` pada skenario cuti mendadak. Memastikan bahwa ketika `SubmitInput` memiliki tanggal mulai < 3 hari dari waktu berjalan, input `UrgentReason` dan `BackupEmployeeID` diteruskan dan disimpan dengan benar ke dalam store dan event event log dicatat.

- Service.Submit berhasil memproses pengajuan cuti mendadak jika tanggal mulai < 3 hari dan field mendadak valid.
- Objek cuti yang dihasilkan dan disimpan di store memiliki UrgentReason dan BackupEmployeeID yang sesuai.
- Log trace event tetap mencatat trace submit (LV-001).

```go
func TestSubmitUrgentLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{
		StartDate:        "2026-11-12",
		EndDate:          "2026-11-13",
		Reason:           "Keluarga sakit",
		UrgentReason:     "Perlu mendampingi mendadak",
		BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != urgentInput.UrgentReason || got.BackupEmployeeID != urgentInput.BackupEmployeeID {
		t.Fatalf("urgent fields not saved: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentValidationErrors

Tambah integration test HTTP handler untuk validasi dan penanganan error cuti mendadak

Menambahkan pengujian HTTP endpoint `POST /api/v1/leave-requests` dengan payload cuti mendadak. Menguji skenario pengajuan cuti mendadak tanpa alasan mendadak mengembalikan HTTP 422 Unprocessable Entity, tanpa backup mengembalikan HTTP 422, dan pengajuan valid cuti mendadak berhasil mengembalikan HTTP 201 Created dengan data cuti yang memuat `urgent_reason` dan `backup_employee_id`.

- Permintaan submit cuti mendadak tanpa alasan mendadak ditolak dengan kode status 422 Unprocessable Entity.
- Permintaan submit cuti mendadak dengan data valid diterima dengan kode status 201 Created.
- Field urgent_reason dan backup_employee_id dikembalikan pada respons JSON data.

```go
func TestSubmitUrgentValidationErrors(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Missing urgent reason
	missingReason := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Sakit","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", missingReason)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d: %v", code, body)
	}

	// Valid urgent leave
	validUrgent := `{"start_date":"2026-11-11","end_date":"2026-11-12","reason":"Sakit","urgent_reason":"Mendadak rawat inap","backup_employee_id":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validUrgent)
	if code != http.StatusCreated {
		t.Fatalf("want 201, got %d: %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["urgent_reason"] != "Mendadak rawat inap" || data["backup_employee_id"] != "e-dimas" {
		t.Fatalf("unexpected payload response: %v", data)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreCreateAndReadUrgentLeave

Tambah integration test Postgres store untuk persistensi kolom cuti mendadak

Menambahkan pengujian pada `store_test.go` untuk memverifikasi bahwa query SQL insert dan select di Postgres adapter menyimpan dan membaca kembali kolom `urgent_reason` dan `backup_employee_id` dengan benar.

- Record cuti mendadak tersimpan di PostgreSQL dengan nilai urgent_reason dan backup_employee_id.
- Store.Request membaca kembali record dan mengisi domain.LeaveRequest field UrgentReason dan BackupEmployeeID secara presisi.

```go
func TestStoreCreateAndReadUrgentLeave(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, err := domain.NewRequestWithUrgent(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), "Urusan keluarga", "Darurat keluarga", "e-dimas", now)
	if err != nil {
		t.Fatalf("new request: %v", err)
	}
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	loaded, err := store.Request(ctx, created.ID)
	if err != nil {
		t.Fatalf("load: %v", err)
	}
	if loaded.UrgentReason != "Darurat keluarga" || loaded.BackupEmployeeID != "e-dimas" {
		t.Fatalf("expected urgent fields saved, got: %+v", loaded)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe('LeaveRequestForm')

Perbarui dan tambah unit test komponen LeaveRequestForm untuk cuti mendadak

Perbarui pemanggilan `LeaveRequestForm` agar menerima prop `employees`. Tambahkan pengujian bahwa ketika tanggal mulai yang dipilih kurang dari 3 hari dari hari ini (kondisi cuti mendadak), input alasan cuti mendadak dan dropdown rekan cadangan muncul. Validasi bahwa submit ditahan dan menampilkan error jika alasan mendadak kosong atau rekan cadangan belum dipilih. Verifikasi bahwa saat valid, `submitLeaveRequest` dipanggil menyertakan `urgent_reason` dan `backup_employee_id`.

- Input alasan mendadak dan dropdown rekan cadangan muncul saat tanggal mulai tergolong mendadak (< 3 hari).
- Pesan kesalahan validasi tampil jika formulir diajukan tanpa mengisi alasan mendadak atau memilih rekan cadangan.
- submitLeaveRequest dipanggil dengan payload yang menyertakan urgent_reason dan backup_employee_id ketika valid.

```tsx
it("shows urgent leave inputs when start date is less than 3 days ahead and validates them", async () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  const today = new Date();
  const urgentStart = today.toISOString().slice(0, 10);
  await user.type(screen.getByLabelText("Mulai"), urgentStart);
  await user.type(screen.getByLabelText("Selesai"), urgentStart);
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");

  expect(screen.getByLabelText("Alasan cuti mendadak")).toBeInTheDocument();
  expect(screen.getByLabelText("Rekan cadangan")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Alasan cuti mendadak wajib diisi.");
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText("Alasan cuti mendadak"), "Urusan mendesak");
  await user.selectOptions(screen.getByLabelText("Rekan cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    urgent_reason: "Urusan mendesak",
    backup_employee_id: "e-dimas",
  }));
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe('LeaveReviewPanel')

Perbarui unit test LeaveReviewPanel untuk memverifikasi penampilan badge dan rincian cuti mendadak

Menambahkan test case pada `leave-review-panel.test.tsx` untuk memastikan bahwa permintaan cuti yang memiliki `urgentReason` dan `backupEmployeeId` menampilkan badge 'Mendadak' serta teks rincian alasan mendadak dan nama rekan cadangan sebelum ditinjau oleh atasan (LV-002).

- Badge teks 'Mendadak' muncul pada item permintaan cuti mendadak.
- Teks alasan mendadak dan nama rekan cadangan berhasil dirender di dalam panel peninjauan atasan.

```tsx
it("displays urgent badge, urgent reason, and backup employee name for urgent requests", () => {
  const employees = [{ id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }];
  const urgentReq: api.LeaveRequest = {
    ...base,
    id: "r-urgent",
    urgentReason: "Ada musibah keluarga",
    backupEmployeeId: "e-dimas",
  };
  render(
    <LeaveReviewPanel
      actorId="e-budi"
      requests={[urgentReq]}
      employees={employees}
      onDecided={vi.fn()}
    />
  );
  expect(screen.getByText("Mendadak")).toBeInTheDocument();
  expect(screen.getByText("Ada musibah keluarga")).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN mendefinisikan cuti mendadak sebagai kondisi ketika 'tanggal mulai kurang dari 3 hari setelah tanggal pengajuan', namun apakah 3 hari ini dihitung berdasarkan hari kerja atau hari kalender belum dispesifikasikan di BPMN.
- Apakah rekan cadangan harus berstatus aktif atau berada di bawah atasan/departemen yang sama tidak didefinisikan dalam BPMN, sehingga hanya divalidasi bahwa ID rekan cadangan bukan pemohon itu sendiri.
- BPMN mendefinisikan cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan, namun tidak menjelaskan secara spesifik apakah penghitungan 3 hari tersebut memperhitungkan zona waktu lokal pengguna atau UTC; implementasi frontend mengikuti zona waktu lokal browser pemohon selaras dengan kalender input.
- BPMN tidak menspesifikasikan apakah rekan cadangan harus memberikan konfirmasi/persetujuan tersendiri atau hanya sekadar penunjukan administratif saat pengajuan; UI mengasumsikan penunjukan langsung melalui dropdown tanpa alur persetujuan terpisah dari rekan cadangan.
- Perhitungan 3 hari kalender (NOTE-GW-LV-MENDADAK) pada zona waktu lokal pengguna dan server perlu konsisten agar tidak terjadi beda interpretasi hari cuti mendadak antara frontend dan backend.
- BPMN tidak mensyaratkan notifikasi atau persetujuan terpisah dari rekan cadangan yang ditunjuk; rekan cadangan hanya dicatat sebagai data referensi pengajuan.
