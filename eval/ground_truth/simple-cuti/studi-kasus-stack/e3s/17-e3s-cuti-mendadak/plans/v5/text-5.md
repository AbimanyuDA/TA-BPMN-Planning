# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_urgent_leave.up.sql

Buat migrasi skema untuk mendukung cuti mendadak

Menambahkan kolom `urgent_reason` dan `backup_employee_id` pada tabel `leave_requests`. Kolom `backup_employee_id` memiliki foreign key constraint ke tabel `employees(id)`. Menambahkan check constraint bahwa `backup_employee_id` tidak boleh sama dengan `employee_id`, serta validasi panjang `urgent_reason` paling banyak 300 karakter jika diisi.

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa error.
- Kolom `urgent_reason` dan `backup_employee_id` ditambahkan ke `leave_requests`.
- Insert data dengan `backup_employee_id` sama dengan `employee_id` memicu error check constraint.
- Insert data dengan `urgent_reason` lebih dari 300 karakter memicu error check constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_urgent_reason_length
        CHECK (char_length(urgent_reason) <= 300),
    ADD CONSTRAINT check_backup_not_requester
        CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_urgent_leave.down.sql

Buat migrasi pembatalan skema cuti mendadak

Menghapus kolom `urgent_reason` dan `backup_employee_id` serta constraint terkait pada tabel `leave_requests` untuk operasi rollback.

- Migrasi 000003_urgent_leave.down.sql berhasil mengeksekusi rollback tanpa error.
- Kolom `urgent_reason` dan `backup_employee_id` terhapus dari tabel `leave_requests`.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP CONSTRAINT IF EXISTS check_urgent_reason_length,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SELECT dan fungsi pemindaian di Postgres Store

Perbarui konstanta `selectRequest` dan fungsi terkait scan/mapping untuk menyertakan `urgent_reason` dan `backup_employee_id` (beserta join atau pembacaan nama rekan pengganti jika diperlukan).

- Konstanta `selectRequest` menyertakan kolom `urgent_reason` dan `backup_employee_id`.
- Scan baris pada fungsi get/list membaca field baru tanpa memicu mismatch kolom.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.urgent_reason, COALESCE(r.backup_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui fungsi Create untuk menyimpan data cuti mendadak

Sesuaikan pernyataan `INSERT INTO leave_requests` pada fungsi `Create` agar menyimpan `urgent_reason` dan `backup_employee_id` yang ada pada struct `domain.LeaveRequest`.

- Fungsi `Create` berhasil menyimpan nilai `urgent_reason` dan `backup_employee_id` ke tabel `leave_requests`.
- `backup_employee_id` bernilai NULL pada database jika kosong/bukan cuti mendadak.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var backupID *string
		if req.BackupEmployeeID != "" {
			backupID = &req.BackupEmployeeID
		}
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.UrgentReason, backupID,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, error, dan fungsi NewRequest untuk cuti mendadak

Menambahkan field UrgentReason dan BackupEmployeeID pada struct LeaveRequest. Menambahkan konstanta batas panjang alasan mendadak MaxUrgentReasonLength = 300, konstanta ambang hari mendadak UrgentThresholdDays = 3, konstanta trace LV-023 ('LV-023') dan LV-024 ('LV-024'), serta definisi error baru seperti ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupSelf. Perbarui fungsi NewRequest (atau fungsi validasi cuti mendadak) untuk mengecek apakah tanggal mulai < 3 hari kalender dari tanggal pengajuan (now). Jika cuti mendadak, validasi bahwa urgentReason tidak kosong dan <= 300 karakter, serta backupEmployeeID tidak kosong dan tidak sama dengan requester employee.ID.

- LeaveRequest memiliki field UrgentReason dan BackupEmployeeID.
- Error baru untuk validasi cuti mendadak terdefinisi dengan jelas.
- Fungsi pengecekan kondisi cuti mendadak mendeteksi jika tanggal mulai kurang dari 3 hari sejak tanggal pengajuan.

```go
const (
	MaxUrgentReasonLength = 300
	UrgentThresholdDays   = 3
	TraceUrgentReason     = "LV-023"
	TraceBackupEmployee   = "LV-024"
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupRequired       = errors.New("backup employee required")
	ErrBackupSelf           = errors.New("cannot assign self as backup")
)

type LeaveRequest struct {
	// existing fields...
	UrgentReason     string    `json:"urgent_reason"`
	BackupEmployeeID string    `json:"backup_employee_id,omitempty"`
}

func IsUrgent(start, now time.Time) bool {
	// kurang dari 3 hari dari tanggal pengajuan
	return start.Sub(now).Hours() < float64(UrgentThresholdDays*24)
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan metode Submit untuk memproses cuti mendadak

Perbarui struct SubmitInput agar menyertakan field UrgentReason (string) dan BackupEmployeeID (string). Pada metode Submit, hitung apakah pengajuan termasuk cuti mendadak sesuai aturan BPMN (start < now + 3 hari). Jika cuti mendadak, lakukan validasi kelengkapan alasan mendadak (wajib diisi, <= 300 karakter) dan rekan cadangan (wajib diisi, karyawan valid yang bukan diri sendiri). Jika bukan cuti mendadak dan field tersebut kosong, lanjutkan proses normal. Pastikan pemanggilan store mencatat data baru tersebut ke domain model sebelum persistensi.

- SubmitInput menerima UrgentReason dan BackupEmployeeID.
- Mengembalikan error domain.ErrUrgentReasonRequired jika pengajuan < 3 hari tetapi UrgentReason kosong.
- Mengembalikan error domain.ErrUrgentReasonTooLong jika panjang karakter UrgentReason > 300.
- Mengembalikan error domain.ErrBackupSelf jika BackupEmployeeID sama dengan actor.ID.
- Pengajuan cuti reguler (>= 3 hari) tetap berhasil tanpa mengisi data cuti mendadak.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	UrgentReason     string `json:"urgent_reason"`
	BackupEmployeeID string `json:"backup_employee_id"`
}

// Pada Submit:
now := s.Now()
isUrgent := domain.IsUrgent(start, now)
if isUrgent {
	if strings.TrimSpace(in.UrgentReason) == "" {
		return domain.LeaveRequest{}, domain.ErrUrgentReasonRequired
	}
	if len([]rune(in.UrgentReason)) > domain.MaxUrgentReasonLength {
		return domain.LeaveRequest{}, domain.ErrUrgentReasonTooLong
	}
	if in.BackupEmployeeID == "" {
		return domain.LeaveRequest{}, domain.ErrBackupRequired
	}
	if in.BackupEmployeeID == actor.ID {
		return domain.LeaveRequest{}, domain.ErrBackupSelf
	}
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Perbarui pemetaan error HTTP handler untuk error cuti mendadak

Menambahkan pemetaan error baru di helper fail(...) pada handler.go agar mengembalikan response JSON problem dengan status code 400 Bad Request atau 422 Unprocessable Entity yang sesuai saat terjadi domain.ErrUrgentReasonRequired, domain.ErrUrgentReasonTooLong, domain.ErrBackupRequired, atau domain.ErrBackupSelf.

- Request dengan start_date < 3 hari tanpa urgent_reason menghasilkan status HTTP 400 dengan error code URGENT_REASON_REQUIRED.
- Request dengan backup_employee_id yang sama dengan id pemohon menghasilkan status HTTP 400 dengan error code BACKUP_SELF.
- Semua error mapping terintegrasi di fungsi fail.

```go
switch {
case errors.Is(err, domain.ErrUrgentReasonRequired):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."})
case errors.Is(err, domain.ErrUrgentReasonTooLong):
	respond(w, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan mendadak maksimal 300 karakter."})
case errors.Is(err, domain.ErrBackupRequired):
	respond(w, http.StatusBadRequest, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih untuk cuti mendadak."})
case errors.Is(err, domain.ErrBackupSelf):
	respond(w, http.StatusBadRequest, problem{"BACKUP_SELF", "Rekan cadangan tidak boleh diri sendiri."})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput dan LeaveRequest di client API TypeScript

Menambahkan properti opsional `urgent_reason?: string` dan `backup_employee_id?: string` pada tipe `LeaveRequestInput`, serta properti `urgent_reason: string` dan `backup_employee_id?: string` pada tipe respons `LeaveRequest` di frontend/lib/api.ts.

- LeaveRequestInput mencakup urgent_reason dan backup_employee_id sebagai properti opsional.
- LeaveRequest menyertakan properti urgent_reason dan backup_employee_id.
- submitLeaveRequest dapat mengirimkan kedua field tersebut dalam payload POST /leave-requests tanpa error TypeScript.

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
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  urgent_reason?: string;
  backup_employee_id?: string;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar rekan cadangan ke LeaveRequestForm dan LeaveReviewPanel

Perbarui pemanggilan LeaveRequestForm di LeaveWorkspace agar meneruskan daftar karyawan `employees` yang tersedia untuk pemilihan rekan cadangan (backup employee).

- LeaveWorkspace meneruskan prop `employees` ke LeaveRequestForm tanpa menyebabkan error kompilasi TypeScript.

```tsx
          <div className="leave-grid">
            <LeaveRequestForm
              actorId={actorId}
              employees={employees}
              onSubmitted={(created) => {
                setRequests((prev) => [created, ...prev]);
              }}
            />
            <div className="leave-main">
```

## S10 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan deteksi cuti mendadak, input alasan, dan rekan cadangan

Tambahkan deteksi cuti mendadak (apabila tanggal mulai kurang dari 3 hari dari tanggal pengajuan / hari ini). Jika mendadak, tampilkan field teks alasan mendadak (LV-023: wajib, maksimal 300 karakter) dan dropdown rekan cadangan (LV-024: wajib, daftar karyawan kecuali pemohon). Sertakan `urgent_reason` dan `backup_employee_id` dalam payload pemanggilan `submitLeaveRequest`.

- Ketika tanggal mulai < 3 hari dari hari ini, input alasan cuti mendadak dan dropdown rekan cadangan muncul di UI.
- Input alasan cuti mendadak memiliki batasan atribut `maxLength={300}` dan berstatus `required` saat kondisi mendadak aktif.
- Pilihan rekan cadangan tidak menampilkan karyawan yang sedang bertindak sebagai pemohon (actorId).
- Form menolak pengiriman dan menampilkan pesan error bila alasan mendadak atau rekan cadangan belum diisi pada cuti mendadak.
- Payload submitLeaveRequest menyertakan `urgent_reason` dan `backup_employee_id` jika cuti mendadak.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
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
    const start = new Date(startDate);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const diffTime = start.getTime() - today.getTime();
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
    return diffDays < 3;
  }, [startDate]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isUrgent && !urgentReason.trim()) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (isUrgent && !backupEmployeeId) {
      setError("Rekan cadangan wajib dipilih untuk cuti mendadak.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        urgent_reason: isUrgent ? urgentReason : undefined,
        backup_employee_id: isUrgent ? backupEmployeeId : undefined,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setUrgentReason("");
      setBackupEmployeeId("");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan rincian alasan mendadak dan rekan cadangan pada panel persetujuan atasan

Tambahkan visualisasi data cuti mendadak pada item peninjauan atasan (ReviewItem): jika `request.urgent_reason` terisi, tampilkan badge atau informasi alasan mendadak beserta rekan cadangan.

- Item peninjauan menampilkan indikator cuti mendadak dan teks alasan mendadak jika data tersebut ada pada permohonan cuti.
- Jika `backupEmployeeId` ada, rekan cadangan ditampilkan pada item tinjauan.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
              {request.urgent_reason && <span className="leave-tag leave-tag--urgent">Mendadak</span>}
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {request.urgent_reason && (
              <div className="leave-review__urgent-detail">
                <p className="leave-review__urgent-reason"><strong>Alasan mendadak:</strong> {request.urgent_reason}</p>
                {request.backupEmployeeId && (
                  <p className="leave-review__urgent-backup"><strong>Rekan cadangan:</strong> {request.backupEmployeeId}</p>
                )}
              </div>
            )}
          </div>
```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan indikator cuti mendadak pada tabel daftar permohonan cuti

Perbarui kolom tanggal atau alasan pada tabel `LeaveList` untuk menampilkan label 'Mendadak' apabila permohonan memiliki `urgent_reason`.

- Tabel daftar permohonan cuti menampilkan tag atau indikator 'Mendadak' pada baris cuti mendadak.

```tsx
                      <td>
                        {formatRange(r.startDate, r.endDate)}
                        {r.urgentReason && (
                          <span className="leave-tag leave-tag--urgent" title={r.urgentReason}>
                            Mendadak
                          </span>
                        )}
                      </td>
```

## S13 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form cuti mendadak, tag mendadak, dan blok review cuti mendadak

Tambahkan class CSS `.leave-tag`, `.leave-tag--urgent`, `.leave-form__urgent`, dan `.leave-review__urgent-detail` pada `frontend/features/leave/leave.css`.

- Badge cuti mendadak (`.leave-tag--urgent`) memiliki warna kontras yang sesuai dengan token palet warna yang sudah ada.
- Bagian form cuti mendadak (`.leave-form__urgent`) tampil terstruktur dengan rapi di dalam card form.

```css
.leave-tag {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
}

.leave-tag--urgent {
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
}

.leave-form__urgent {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}

.leave-review__urgent-detail {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: 4px;
  font-size: 0.875rem;
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestUrgentValidation

Tambahkan unit test domain untuk validasi cuti mendadak

Menambahkan test case pada domain layer untuk mengecek kalkulasi dan validasi cuti mendadak (GW-LV-MENDADAK, LV-023, LV-024). Uji skenario: tanggal mulai < 3 hari dari tanggal pengajuan tanpa alasan mendadak (menghasilkan ErrUrgentReasonRequired), alasan mendadak melebihi 300 karakter (ErrUrgentReasonTooLong), rekan cadangan kosong (ErrBackupRequired), rekan cadangan adalah diri pemohon sendiri (ErrBackupSelf), serta pengajuan cuti mendadak valid dengan alasan dan rekan cadangan yang berbeda.

- Test gagal jika pengajuan cuti < 3 hari tidak memiliki urgent_reason atau backup_employee_id.
- Test gagal jika rekan cadangan diisi sama dengan ID pemohon.
- Test berhasil jika parameter cuti mendadak valid (alasan terisi <= 300 karakter dan rekan cadangan orang lain).

```go
func TestNewRequestUrgentValidation(t *testing.T) {
	// Pengajuan < 3 hari dari 'now' (misal now: 2026-11-10, start: 2026-11-12)
	startUrgent := time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC)
	endUrgent := time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC)

	// Alasan mendadak kosong
	_, err := NewRequestWithUrgent(rina, startUrgent, endUrgent, "Urusan", now, "", "e-dimas")
	if !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Rekan cadangan diri sendiri
	_, err = NewRequestWithUrgent(rina, startUrgent, endUrgent, "Urusan", now, "Mendadak sakit", rina.ID)
	if !errors.Is(err, ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}

	// Valid
	req, err := NewRequestWithUrgent(rina, startUrgent, endUrgent, "Urusan", now, "Mendadak sakit", "e-dimas")
	if err != nil || req.UrgentReason != "Mendadak sakit" || req.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent request: %+v, %v", req, err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitUrgentLeaveRequest

Tambahkan unit test usecase service untuk alur cuti mendadak

Menambahkan pengujian pada Application Service layer untuk memverifikasi eksekusi SubmitInput yang memuat field `UrgentReason` dan `BackupEmployeeID`. Pastikan skenario pengajuan cuti mendadak (kurang dari 3 hari kalender) menolak input jika alasan atau rekan cadangan tidak memenuhi syarat, dan berhasil menyimpan data cuti mendadak ke dalam store dengan mencatat event trace.

- Fungsi Submit mengembalikan error saat pengajuan cuti mendadak tidak menyertakan alasan mendadak atau rekan cadangan.
- Fungsi Submit mengembalikan data LeaveRequest yang berisi UrgentReason dan BackupEmployeeID saat valid.
- Store berhasil menyimpan permohonan cuti mendadak.

```go
func TestSubmitUrgentLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	urngentInput := SubmitInput{
		StartDate:        "2026-11-11", // 1 hari setelah now (2026-11-10)
		EndDate:          "2026-11-11",
		Reason:           "Keluarga sakit",
		UrgentReason:     "Harus menjaga anak sakit mendadak",
		BackupEmployeeID: "e-dimas",
	}

	got, err := svc.Submit(context.Background(), "e-rina", urngentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != urngentInput.UrgentReason || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected urgent request payload: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("unexpected events in store: %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitUrgentLeaveHTTP

Tambahkan unit test HTTP handler untuk penanganan cuti mendadak

Menambahkan pengujian endpoint HTTP `POST /api/v1/leave-requests` dengan payload cuti mendadak. Menguji bahwa server mengembalikan HTTP 400 Bad Request saat alasan mendadak kosong (URGENT_REASON_REQUIRED) atau rekan cadangan tidak dipilih (BACKUP_REQUIRED), serta mengembalikan status HTTP 201 Created saat permohonan cuti mendadak valid.

- Endpoint POST /api/v1/leave-requests merespons 400 dengan error code URGENT_REASON_REQUIRED jika alasan mendadak kosong.
- Endpoint POST /api/v1/leave-requests merespons 201 Created jika payload cuti mendadak lengkap.

```go
func TestSubmitUrgentLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti mendadak tanpa alasan
	badPayload := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x","urgent_reason":"","backup_employee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest || body["code"] != "URGENT_REASON_REQUIRED" {
		t.Fatalf("want 400 URGENT_REASON_REQUIRED, got %d %v", code, body)
	}

	// Cuti mendadak valid
	validUrgent := `{"start_date":"2026-11-11","end_date":"2026-11-11","reason":"x","urgent_reason":"Darurat","backup_employee_id":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validUrgent)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreUrgentLeavePersistence

Tambahkan integration test postgres store untuk kolom cuti mendadak

Menambahkan pengujian penyimpanan dan pembacaan data permohonan cuti mendadak pada PostgreSQL store. Memastikan `urgent_reason` dan `backup_employee_id` tersimpan di database dan dapat dibaca kembali secara akurat oleh `Request()` dan `Requests()`.

- Data leave request dengan urgent_reason dan backup_employee_id berhasil disimpan ke PostgreSQL tanpa melanggar foreign key atau check constraint.
- Kueri Request() mengembalikan nilai urgent_reason dan backup_employee_id yang sesuai.

```go
func TestStoreUrgentLeavePersistence(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, err := domain.NewRequestWithUrgent(rina, time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 11, 0, 0, 0, 0, time.UTC), "Darurat", now, "Anak sakit", "e-dimas")
	if err != nil {
		t.Fatalf("new request: %v", err)
	}

	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil || created.ID == "" {
		t.Fatalf("create urgent leave: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.UrgentReason != "Anak sakit" || loaded.BackupEmployeeID != "e-dimas" {
		t.Fatalf("loaded urgent leave mismatch: %+v", loaded)
	}
}
```

## S18 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk deteksi dan input cuti mendadak

Menambahkan test case pada komponen form untuk memverifikasi: (1) Form menampilkan input alasan mendadak dan dropdown rekan cadangan saat tanggal mulai cuti < 3 hari kalender dari hari ini; (2) Validasi frontend menahan submit dan menampilkan pesan kesalahan jika alasan mendadak atau rekan cadangan belum dipilih; (3) Pemanggilan API `submitLeaveRequest` menyertakan `urgent_reason` dan `backup_employee_id`.

- Input alasan mendadak dan rekan cadangan muncul jika start date < 3 hari.
- Error alert ditampilkan saat submit ditekan tanpa mengisi kelengkapan cuti mendadak.
- submitLeaveRequest terpanggil dengan payload urgent_reason dan backup_employee_id ketika form valid.

```tsx
it("shows urgent fields when start date is within 3 days and validates them", async () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  // Masukkan tanggal mulai besok (kurang dari 3 hari)
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const tomorrowStr = tomorrow.toISOString().slice(0, 10);

  await user.type(screen.getByLabelText("Mulai"), tomorrowStr);
  await user.type(screen.getByLabelText("Selesai"), tomorrowStr);
  await user.type(screen.getByLabelText("Alasan"), "Keluarga");

  // Input alasan mendadak dan dropdown rekan cadangan harus muncul
  expect(screen.getByLabelText(/Alasan mendadak/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Rekan cadangan/i)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Alasan cuti mendadak wajib diisi.");
  expect(submit).not.toHaveBeenCalled();
});
```

## Risiko

- Apakah pengajuan cuti yang sudah berstatus tersimpan dapat diubah dari non-mendadak menjadi mendadak setelah pembuatan?
- Apakah status pengajuan cuti mendadak tetap 'SUBMITTED' saat menunggu peninjauan atau memerlukan status perantara baru selama melengkapi alasan dan cadangan?
- Perhitungan selisih '3 hari setelah tanggal pengajuan' pada NOTE-GW-LV-MENDADAK: Apakah dihitung berdasarkan selisih jam presisi (misal 72 jam) atau selisih tanggal kalender murni (start_date - created_at < 3 hari)? Perlu konfirmasi bisnis.
- Perhitungan selisih 3 hari pada UI menggunakan waktu lokal browser vs UTC backend: apakah cuti mendadak dihitung murni selisih hari kalender atau 72 jam persis? Perlu kepastian keselarasan timezone antara frontend dan backend.
- Perhitungan perbedaan hari (3 hari) antara frontend dan backend harus konsisten terhadap zona waktu (UTC vs zona waktu lokal pengguna) untuk menghindari ketidaksesuaian penentuan status cuti mendadak.
