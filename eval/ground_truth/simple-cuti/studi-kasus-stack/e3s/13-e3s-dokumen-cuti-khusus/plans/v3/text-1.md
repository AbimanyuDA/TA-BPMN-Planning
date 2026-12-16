# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom jenis cuti (leave_type) dengan nilai default 'tahunan' serta kolom boolean lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) ke tabel leave_requests.

- Migrasi 000003_add_leave_type_and_attachments.up.sql berhasil dijalankan pada PostgreSQL.
- Tabel leave_requests memiliki kolom leave_type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga dengan default yang sesuai.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN lampiran_sakit BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN lampiran_urusan_resmi BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN lampiran_acara_keluarga BOOLEAN NOT NULL DEFAULT FALSE;
```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat rollback migrasi skema jenis cuti dan lampiran dokumen

Menghapus kolom leave_type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga dari tabel leave_requests.

- Migrasi rollback 000003_add_leave_type_and_attachments.down.sql berhasil dijalankan dan mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS lampiran_acara_keluarga,
    DROP COLUMN IF EXISTS lampiran_urusan_resmi,
    DROP COLUMN IF EXISTS lampiran_sakit,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi Create/Scan di Store Postgres

Perbarui konstanta selectRequest serta fungsi Create pada adapter Postgres untuk menyertakan leave_type dan kolom lampiran, serta menambahkan kueri untuk mengambil jadwal rekan tim (LV-030).

- Fungsi Create menyimpan field leave_type dan flag lampiran ke database.
- Kueri selectRequest mengambil field leave_type dan lampiran dokumen secara lengkap.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.leave_type, r.lampiran_sakit, r.lampiran_urusan_resmi, r.lampiran_acara_keluarga
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Create creates a leave request with leave type and attachments.
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.LampiranSakit, req.LampiranUrusanResmi, req.LampiranAcaraKeluarga,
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

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveType

Tambahkan tipe LeaveType dan pembaruan struktur NewRequest di domain

Definisikan enum/tipe data LeaveType (tahunan, khusus) beserta validasinya di domain LeaveRequest. Perbarui NewRequest untuk menerima jenis cuti serta field penanda lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) sesuai percabangan BPMN GW-LV-JENIS dan GW-LV-DOK-SPLIT.

- LeaveType didefinisikan dengan nilai 'tahunan' dan 'khusus'
- NewRequest menolak jenis cuti selain tahunan atau khusus dengan mengembalikan error

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

var ErrInvalidLeaveType = errors.New("jenis cuti tidak valid")

type LeaveRequest struct {
	ID           string     `json:"id"`
	EmployeeID   string     `json:"employee_id"`
	EmployeeName string     `json:"employee_name"`
	LeaveType    LeaveType  `json:"leave_type"`
	StartDate    time.Time  `json:"start_date"`
	EndDate      time.Time  `json:"end_date"`
	Days         int        `json:"days"`
	Reason       string     `json:"reason"`
	Status       Status     `json:"status"`
	CreatedAt    time.Time  `json:"created_at"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan implementasikan service LV-030 untuk pengecekan jadwal tim

Perbarui SubmitInput pada layer application untuk menyertakan field leave_type dan lampiran terkait. Tambahkan method pengecekan jadwal tim (LV-030) atau integrasikan dalam alur pengajuan cuti tahunan.

- SubmitInput dapat menerima payload jenis cuti dan penanda lampiran dokumen
- Pemeriksaan jadwal tim (LV-030) dapat dipanggil dan tidak menggagalkan pembuatan cuti

```go
type SubmitInput struct {
	StartDate               string `json:"start_date"`
	EndDate                 string `json:"end_date"`
	Reason                  string `json:"reason"`
	LeaveType               string `json:"leave_type"`
	LampiranSakit           bool   `json:"lampiran_sakit"`
	LampiranUrusanResmi     bool   `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga   bool   `json:"lampiran_acara_keluarga"`
}

// CheckTeamSchedule (LV-030) memeriksa jadwal cuti rekan tim tanpa menolak pengajuan.
func (s Service) CheckTeamSchedule(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.FindApprovedInRange(ctx, start, end)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · failures

Perbarui handler HTTP untuk memetakan error jenis cuti baru

Tambahkan pemetaan error ErrInvalidLeaveType ke HTTP status 400 Bad Request pada daftar failure handler.

- Pengiriman jenis cuti di luar 'tahunan'/'khusus' mengembalikan status HTTP 400 Bad Request

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"BAD_LEAVE_TYPE", "Jenis cuti tidak valid."}},
	// ... error bawaan lainnya
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput di frontend API client

Perbarui interface LeaveRequestInput dan LeaveRequest pada file frontend/lib/api.ts untuk menyertakan jenis cuti dan status lampiran yang baru.

- Fungsi submitLeaveRequest dapat mengirimkan properti leave_type beserta data lampiran dokumen terkait

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: 'tahunan' | 'khusus';
  lampiran_sakit?: boolean;
  lampiran_urusan_resmi?: boolean;
  lampiran_acara_keluarga?: boolean;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  leave_type: 'tahunan' | 'khusus';
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  created_at: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti dan input lampiran

Menambahkan pilihan jenis cuti ('tahunan' | 'khusus') pada form pengajuan (LV-001/GW-LV-JENIS). Jika jenis 'khusus' dipilih, tampilkan opsi pemilihan jenis dokumen (surat dokter, surat keterangan, undangan acara) dan input berkas terkait (LV-011, LV-012, LV-013).

- Form menampilkan pilihan dropdown jenis cuti ('Tahunan' dan 'Khusus')
- Input upload dokumen (surat dokter, surat keterangan, undangan acara) muncul ketika 'Khusus' dipilih
- Form dapat disubmit dengan mengirimkan metadata jenis cuti dan berkas yang relevan

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [attachmentDoctor, setAttachmentDoctor] = useState<File | null>(null);
  const [attachmentOfficial, setAttachmentOfficial] = useState<File | null>(null);
  const [attachmentEvent, setAttachmentEvent] = useState<File | null>(null);
  // ... submit handler disesuaikan dengan jenis cuti dan lampiran
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* input tanggal & alasan sebelumnya */}
      <label>
        Jenis Cuti
        <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
          <option value="tahunan">Tahunan</option>
          <option value="khusus">Khusus</option>
        </select>
      </label>
      {leaveType === "khusus" && (
        <div className="leave-form__attachments">
          <label>Surat Dokter: <input type="file" onChange={(e) => setAttachmentDoctor(e.target.files?.[0] ?? null)} /></label>
          <label>Surat Keterangan: <input type="file" onChange={(e) => setAttachmentOfficial(e.target.files?.[0] ?? null)} /></label>
          <label>Undangan Acara: <input type="file" onChange={(e) => setAttachmentEvent(e.target.files?.[0] ?? null)} /></label>
        </div>
      )}
      {/* tombol submit */}
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal tim dan dokumen lampiran pada panel review atasan

Menampilkan status pemeriksaan jadwal tim (LV-030 / NOTE-LV-030) dan tautan/daftar lampiran (LV-011, LV-012, LV-013) pada masing-masing item peninjauan atasan (LV-002).

- Item peninjauan menampilkan daftar rekan tim yang memiliki tanggal cuti bersamaan jika ada
- Item peninjauan menampilkan daftar dokumen lampiran jika jenis cuti khusus
- Atasan tetap dapat menyetujui atau menolak permohonan seperti sebelumnya

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  // ... state & decide handlers
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.overlappingCoworkers && request.overlappingCoworkers.length > 0 && (
          <div className="leave-schedule-notice">
            <strong>Jadwal bentrok:</strong> {request.overlappingCoworkers.join(", ")}
          </div>
        )}
        {request.attachments && request.attachments.length > 0 && (
          <div className="leave-attachments-list">
            <strong>Lampiran:</strong>
            <ul>
              {request.attachments.map((doc, idx) => (
                <li key={idx}><a href={doc.url} target="_blank" rel="noreferrer">{doc.name}</a></li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* form catatan dan aksi approve/reject */}
    </li>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form lampiran dan informasi jadwal tim

Menambahkan styling class `.leave-form__attachments`, `.leave-schedule-notice`, dan `.leave-attachments-list` pada berkas leave.css.

- Input lampiran tersusun rapi dengan latar belakang dan batas yang kontras
- Pemberitahuan bentrok jadwal tim tampil dengan warna latar peringatan (pending-bg)
- Daftar tautan dokumen lampiran tertata dengan margin dan ukuran font yang sesuai

```css
.leave-form__attachments {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px dashed var(--color-line);
}

.leave-schedule-notice {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-attachments-list {
  margin-top: 8px;
  font-size: 0.875rem;
}

.leave-attachments-list ul {
  margin: 4px 0 0;
  padding-left: 20px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui pengujian domain NewRequest untuk mendukung jenis cuti dan lampiran dokumen

Sesuaikan pemanggilan NewRequest pada pengujian domain agar menyertakan parameter jenis cuti (LeaveType, misalnya 'tahunan' dan 'khusus') serta lampiran dokumen yang dipersyaratkan sesuai alur BPMN GW-LV-JENIS dan GW-LV-DOK-SPLIT.

- Test unit NewRequest dengan LeaveTypeTahunan lolos tanpa error.
- Test validasi NewRequest untuk tipe khusus tanpa lampiran wajib menghasilkan error yang sesuai.

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, LeaveTypeTahunan, day(17), day(19), "Acara keluarga", nil, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeTahunan || got.Days != 3 {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk mencakup jenis cuti dan pengecekan jadwal tim (LV-030)

Perbarui struct SubmitInput pada test service_test.go dengan field LeaveType dan Lampiran jika ada. Tambahkan test case untuk memverifikasi eksekusi pemeriksaan jadwal tim (LV-030) ketika jenis cuti tahunan diajukan.

- TestSubmitStoresTheRequestWithItsTrace berhasil dijalankan dengan input jenis cuti.
- Service test memvalidasi input cuti tahunan dan skenario pemeriksaan jadwal tim.

```go
func TestSubmitAnnualLeaveChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{LeaveType: "tahunan", StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan"}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk request body pengajuan cuti baru

Perbarui payload JSON pada handler_test.go untuk menyertakan field leave_type (serta lampiran bila relevan) saat memanggil endpoint POST /api/v1/leave-requests.

- Request POST /api/v1/leave-requests dengan field jenis cuti menghasilkan status 201 Created.
- Log event dan response payload memuat atribut jenis cuti yang diajukan.

```go
const validAnnual = `{"leave_type":"tahunan","startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga"}`

func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validAnnual)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test komponen LeaveRequestForm dengan pemilihan jenis cuti

Tambahkan interaksi UI untuk memilih jenis cuti (Tahunan vs Khusus) dan upload lampiran jika cuti khusus dipilih, serta verifikasi parameter yang dikirim ke fungsi api.submitLeaveRequest.

- Pengujian memverifikasi pemilihan jenis cuti pada LeaveRequestForm.
- Payload yang diteruskan ke api.submitLeaveRequest mencakup field leaveType.

```tsx
it("submits leave request with leave type and reason", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "tahunan");
  await fill("2026-11-17", "2026-11-19", "Acara keluarga");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "tahunan",
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Acara keluarga"
  }));
});
```

## Risiko

- Format penyimpanan fisik file untuk surat dokter, surat keterangan, dan undangan acara belum didefinisikan dalam BPMN (apakah hanya flag boolean atau penyimpanan URL file attachment).
- Apakah berkas fisik lampiran (surat dokter, surat keterangan, undangan acara) diunggah sebagai multipart upload atau URL file terpisah? BPMN memodelkan user tasks LV-011, LV-012, LV-013 tetapi tidak menspesifikasikan endpoint penyimpanan berkas.
- BPMN menyebutkan bahwa LV-030 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama', namun belum dispesifikasikan apakah data jadwal rekan tersebut harus disimpan ke dalam relasi pengajuan cuti atau hanya disertakan pada payload peninjauan atasan (LV-002).
- Apakah pengunggahan ketiga jenis dokumen pada cuti khusus bersifat opsional atau minimal salah satu wajib diunggah?
- Apakah pemeriksaan jadwal tim (LV-030) dipicu secara asinkron oleh background worker atau real-time saat pembuatan data?
- Format payload dan validasi spesifik file lampiran (tipe MIME, ukuran batas berkas) pada task LV-011, LV-012, dan LV-013 belum didefinisikan secara eksplisit dalam BPMN.
