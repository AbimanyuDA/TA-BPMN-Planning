# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi untuk jenis cuti dan lampiran dokumen

Menambahkan kolom `leave_type` dengan batasan CHECK ('tahunan', 'khusus') ke tabel `leave_requests`, serta membuat tabel `leave_attachments` untuk menampung lampiran berkas (surat dokter, surat keterangan, undangan acara) yang diunggah pemohon cuti.

- Migrasi 000003_add_leave_type_and_attachments.up.sql dapat dijalankan tanpa error di database PostgreSQL.
- Kolom leave_type ada di tabel leave_requests dan membatasi nilai selain 'tahunan' atau 'khusus'.
- Tabel leave_attachments terbentuk dengan foreign key ke leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_attachments_request ON leave_attachments(request_id);
```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus tabel `leave_attachments` dan kolom `leave_type` dari tabel `leave_requests`.

- Migrasi 000003_add_leave_type_and_attachments.down.sql berhasil membatalkan perubahan migrasi up.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL store untuk mendukung leave_type dan query rekan cuti

Perbarui `selectRequest` dan fungsi `Create` untuk menyertakan `leave_type`. Tambahkan juga query untuk mendukung implementasi LV-030 (memeriksa jadwal tim / rekan yang cutinya sudah disetujui pada tanggal yang bersinggungan).

- Fungsi Create menyimpan field leave_type ke database.
- Query GetApprovedOverlappingLeaves mengembalikan daftar permohonan berstatus 'APPROVED' yang bersinggungan dengan rentang tanggal dan bukan milik pemohon terkait.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) GetApprovedOverlappingLeaves(ctx context.Context, start, end string, excludeEmployeeID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED' AND r.employee_id <> $1
		  AND r.start_date <= $3 AND r.end_date >= $2`,
		excludeEmployeeID, start, end,
	)
	if err != nil {
		return nil, fmt.Errorf("get overlapping leaves: %w", err)
	}
	defer rows.Close()
	// Scan results...
	return nil, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Tambahkan tipe jenis cuti dan validasi lampiran pada domain LeaveRequest

Definisikan tipe Jenis Cuti (LeaveType: Tahunan, Khusus) beserta opsi lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) dan konstanta trace LV-030/LV-011/LV-012/LV-013. Perbarui fungsi NewRequest untuk memvalidasi jenis cuti khusus dan kelengkapan lampiran dokumen terkait sesuai percabangan BPMN.

- Domain LeaveRequest memuat field jenis cuti dan lampiran dokumen
- Pengajuan cuti khusus gagal jika tidak ada lampiran yang dipilih/diunggah
- Trace constant untuk elemen baru (LV-030, LV-011, LV-012, LV-013) terdefinisi

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, attachments Attachments, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == LeaveTypeSpecial && !attachments.HasAny() {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// validasi tanggal dan reason tetap berlaku...
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui use case Submit dan tambahkan pengecekan jadwal tim

Perbarui SubmitInput pada application layer untuk menerima jenis cuti dan atribut lampiran. Pada Service.Submit, jika jenis cuti adalah tahunan, jalankan logika pengecekan jadwal tim (LV-030) untuk memeriksa rekan yang cutinya sudah disetujui di rentang tanggal yang sama tanpa menolak pengajuan.

- SubmitInput menerima parameter leave_type dan attachments
- Logika LV-030 dijalankan untuk cuti tahunan tanpa memblokir atau menolak pengajuan jika ada cuti rekan bertabrakan
- Penyimpanan pengajuan berjalan sukses baik untuk cuti tahunan maupun cuti khusus dengan lampiran

```go
type SubmitInput struct {
	StartDate   string         `json:"start_date"`
	EndDate     string         `json:"end_date"`
	Reason      string         `json:"reason"`
	LeaveType   string         `json:"leave_type"`
	Attachments domain.Attachments `json:"attachments"`
}

// Pada Submit():
req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.LeaveType), in.Attachments, s.Now())
if err != nil { return domain.LeaveRequest{}, err }
if req.Type == domain.LeaveTypeAnnual {
	_ = s.checkTeamSchedule(ctx, actor, start, end) // LV-030: info overlap rekan, tidak menolak
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui HTTP handler submit dan pemetaan error lampiran

Dukung payload baru (jenis cuti dan lampiran) pada submit handler, dan daftarkan pemetaan error domain (seperti ErrAttachmentRequired) ke respon HTTP status 400 Bad Request.

- HTTP POST /leave-requests berhasil membaca field jenis cuti dan lampiran
- Ketika validasi lampiran dokumen gagal, API mengembalikan HTTP 400 dengan kode ATTACHMENT_REQUIRED

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// failure list eksis...
	{domain.ErrAttachmentRequired, http.StatusBadRequest, problem{"ATTACHMENT_REQUIRED", "Lampiran dokumen wajib diunggah untuk cuti khusus."}},
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe LeaveRequestInput dan fungsi submitLeaveRequest pada API client frontend

Perbarui definisi antarmuka LeaveRequestInput untuk menyertakan leave_type dan opsi dokumen lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) agar permintaan API dari antarmuka pengguna sesuai dengan skema terbaru.

- Tipe LeaveRequestInput mencakup atribut jenis cuti dan lampiran
- Fungsi submitLeaveRequest mengirimkan payload JSON yang memuat field baru ke endpoint /leave-requests

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: 'tahunan' | 'khusus';
  attachments?: {
    lampiran_sakit?: string;
    lampiran_urusan_resmi?: string;
    lampiran_acara_keluarga?: string;
  };
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti dan input lampiran

Menambahkan input pilihan jenis cuti (tahunan atau khusus) sesuai gateway GW-LV-JENIS. Jika cuti khusus dipilih, tampilkan opsi pemilihan dokumen/lampiran (surat dokter untuk LV-011, surat keterangan untuk LV-012, dan undangan acara untuk LV-013) serta unggah berkas terkait sebelum form diajukan.

- Pengguna dapat memilih jenis cuti antara 'tahunan' atau 'khusus'.
- Jika jenis cuti 'khusus' dipilih, form menyediakan opsi pengunggahan surat dokter, surat keterangan, atau undangan acara sesuai alur tugas pengguna LV-011, LV-012, dan LV-013.
- Form tetap memvalidasi bahwa tanggal selesai tidak boleh sebelum tanggal mulai.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [lampiranSakit, setLampiranSakit] = useState<File | null>(null);
  const [lampiranUrusanResmi, setLampiranUrusanResmi] = useState<File | null>(null);
  const [lampiranAcaraKeluarga, setLampiranAcaraKeluarga] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  // ... submit handler and rendering inputs for leaveType and attachments
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal rekan kerja dan lampiran cuti pada panel peninjauan atasan

Memperbarui tampilan item peninjauan cuti (LV-002) agar menampilkan informasi jadwal tim rekan kerja yang telah disetujui (hasil dari LV-030) serta tautan/detail dokumen lampiran jika pengajuan merupakan cuti khusus.

- Item tinjauan menampilkan daftar rekan yang cutinya bertabrakan/disetujui di rentang tanggal yang sama sesuai catatan NOTE-LV-030.
- Atasan tetap dapat menyetujui atau menolak permohonan secara manual terlepas dari keberadaan jadwal rekan lain.
- Dokumen lampiran khusus dapat dilihat jika ada.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  // ... existing states
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari ({request.type ?? "tahunan"})</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.conflictingColleagues && request.conflictingColleagues.length > 0 && (
          <div className="leave-review__conflict">
            <p className="leave-review__conflict-title">Cuti rekan di tanggal sama (LV-030):</p>
            <ul>
              {request.conflictingColleagues.map((colleague) => (
                <li key={colleague.id}>{colleague.name} ({colleague.department})</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* ... action buttons & review form */}
    </li>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk komponen lampiran dan jadwal bentrok rekan tim

Menambahkan style CSS untuk section upload dokumen lampiran pada formulir cuti serta kotak peringatan informasi jadwal tim rekan kerja pada panel peninjauan cuti atasan.

- Kelas .leave-form__attachments dan .leave-review__conflict didefinisikan dengan token styling yang konsisten terhadap globals.css.
- Tampilan form lampiran dan kotak info jadwal rekan terlihat rapi dan selaras dengan tema aplikasi.

```css
.leave-form__attachments {
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-review__conflict {
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-size: 0.875rem;
}

.leave-review__conflict ul {
  margin: 4px 0 0 16px;
  padding: 0;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test pembuatan domain leave request untuk jenis cuti dan lampiran

Sesuaikan test suite domain LeaveRequest dengan parameter jenis cuti ('tahunan', 'khusus') serta pengujian aturan lampiran sesuai gateway GW-LV-JENIS dan GW-LV-DOK-SPLIT (misalnya cuti khusus membutuhkan lampiran yang relevan).

- Pengujian validasi jenis cuti tahunan dan khusus berjalan sukses.
- Pengujian error ketika jenis cuti tidak valid atau lampiran wajib belum disediakan menghasilkan error yang sesuai.

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", TypeKhusus, Attachments{FamilyEvent: true}, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != TypeKhusus || !got.Attachments.FamilyEvent {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test service Submit dan tambahkan skenario verifikasi jadwal tim

Perbarui pengujian SubmitInput pada application service test agar mencakup field jenis cuti dan lampiran, serta tambahkan pengujian untuk pengecekan jadwal tim (LV-030) pada cuti tahunan tanpa menolak pengajuan.

- `go test ./backend/internal/leave/application/...` lolos untuk skenario submit cuti tahunan dan cuti khusus.
- Event log atau trace verifikasi jadwal tim (LV-030) tercatat dengan benar pada store.

```go
func TestSubmitAnnualLeaveChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	inp := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan"}
	got, err := service(store).Submit(context.Background(), "e-rina", inp)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want submitted status, got %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler submit leave request

Perbarui payload request pada handler_test.go untuk menyertakan jenis cuti dan opsi lampiran baru saat pengajuan cuti, serta memverifikasi respons HTTP status 201 Created.

- `go test ./backend/internal/leave/adapter/http/...` lolos dengan payload baru.
- Respons JSON mengembalikan properti jenis cuti yang diajukan.

```go
var validAnnual = `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Liburan","leaveType":"tahunan"}`

func TestSubmitAnnualLeaveHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validAnnual)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui form test frontend untuk seleksi jenis cuti dan upload lampiran

Perbarui unit test LeaveRequestForm pada Vitest untuk mensimulasikan pemilihan jenis cuti (tahunan vs khusus) dan pengunggahan/centang dokumen lampiran (surat dokter, surat keterangan, undangan acara) saat cuti khusus dipilih.

- Semua test pada `leave-request-form.test.tsx` lulus saat dijalankan dengan `pnpm test` / vitest.
- Interaksi untuk pilihan cuti khusus memunculkan opsi lampiran yang dapat diuji pengirimannya ke API.

```tsx
it("submits leave request with leave type and attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await userEvent.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await userEvent.click(screen.getByLabelText("Surat Dokter"));
  await fill("2026-11-17", "2026-11-19", "Sakit");

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    lampiranSakit: true,
  }));
});
```

## Risiko

- Format penyimpanan fisik file lampiran (file system lokal, blob storage, atau byte data di db) belum ditentukan dalam BPMN, sehingga hanya path/metadata tabel lampiran yang dibuat.
- BPMN tidak mendefinisikan apakah 'lampiran_sakit', 'lampiran_urusan_resmi', dan 'lampiran_acara_keluarga' dapat dipilih lebih dari satu secara bersamaan (karena inclusive gateway) atau apakah ada batas minimal/maksimal dokumen yang wajib diunggah.
- Apakah format lampiran pada tugas LV-011, LV-012, dan LV-013 harus berupa berkas berkas biner/file upload multipart atau cukup URL/ID dokumen yang sudah diunggah sebelumnya?
- Bagaimana hasil pengecekan jadwal tim pada LV-030 harus disimpan atau ditampilkan kepada manajer pada saat melakukan peninjauan di LV-002?
- Format payload multipart/form-data untuk unggah berkas (LV-011, LV-012, LV-013) belum didefinisikan secara spesifik di BPMN apakah diunggah langsung bersamaan dengan LV-001 atau melalui endpoint terpisah.
- Format penyimpanan dan tipe payload dokumen (apakah berupa file upload multipart atau sekadar flag boolean / URL string) belum dispesifikasikan secara eksplisit dalam BPMN.
