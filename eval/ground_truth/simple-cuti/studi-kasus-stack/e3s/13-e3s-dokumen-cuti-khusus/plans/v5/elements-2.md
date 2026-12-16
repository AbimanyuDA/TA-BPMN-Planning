# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti, lampiran dokumen, dan indeks jadwal tim

Menambahkan kolom `leave_type` pada tabel `leave_requests` dengan nilai default/enum yang mencakup opsi alur (misal 'SICK', 'SPECIAL', 'ANNUAL'), menambahkan kolom atau tabel untuk dokumen lampiran terkait tugas unggah (surat dokter, surat keterangan, undangan acara), serta indeks pada tanggal dan status untuk mempercepat pengecekan jadwal tim (LV-030).

- Migrasi 000003_leave_types_and_attachments.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Kolom leave_type dan attachments tersedia di tabel leave_requests dengan batasan valid.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL' CHECK (leave_type IN ('ANNUAL', 'SICK', 'SPECIAL')),
    ADD COLUMN attachments JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus kolom dan indeks yang ditambahkan pada migrasi 000003_leave_types_and_attachments.up.sql.

- Migrasi 000003_leave_types_and_attachments.down.sql dapat dieksekusi membatalkan perubahan migrasi up tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS attachments,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store PostgreSQL untuk mendukung tipe cuti, lampiran, dan kueri jadwal tim

Perbarui `selectRequest` dan fungsi `Create` untuk membaca dan menyimpan `leave_type` dan dokumen lampiran. Tambahkan fungsi `FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error)` untuk mendukung service task LV-030 'Periksa jadwal tim'.

- Store.Create dapat menyimpan field leave_type dan attachments baru ke dalam database.
- Store.FindApprovedOverlapping mengembalikan daftar cuti berstatus APPROVED di rentang tanggal yang bersinggungan tanpa menyertakan pegawai pemohon itu sendiri.

```go
func (s Store) FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED'
		  AND r.employee_id != $1
		  AND r.start_date <= $3
		  AND r.end_date >= $2`,
		excludeEmployeeID, start, end,
	)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved leaves: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest dan validasi jenis cuti beserta lampiran di domain

Menambahkan tipe `LeaveType` dengan konstanta `LeaveTypeAnnual` ('ANNUAL'), `LeaveTypeSick` ('SICK'), dan `LeaveTypeSpecial` ('SPECIAL'), konstanta trace event untuk tugas BPMN baru (`TraceDoctorNote` = 'LV-011', `TraceCertificate` = 'LV-012', `TraceInvitation` = 'LV-013', `TraceCheckSchedule` = 'LV-030'), tipe `Attachment` (berisi field `Type` dan `URL`), memperbarui struct `LeaveRequest` dengan field `LeaveType LeaveType` dan `Attachments []Attachment`, serta memperbarui `NewRequest` (atau fungsi konstruktor pembuat pengajuan) untuk memvalidasi tipe cuti yang valid dan aturan lampiran.

- Tipe `LeaveType` didefinisikan dengan nilai 'ANNUAL', 'SICK', dan 'SPECIAL'
- Konstanta trace event 'LV-011', 'LV-012', 'LV-013', dan 'LV-030' terdefinisi
- Struct `LeaveRequest` memiliki field `LeaveType` dan `Attachments`
- Domain mengembalikan `ErrInvalidLeaveType` jika jenis cuti tidak sesuai enum

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "ANNUAL"
	LeaveTypeSick    LeaveType = "SICK"
	LeaveTypeSpecial LeaveType = "SPECIAL"
)

const (
	TraceDoctorNote    = "LV-011"
	TraceCertificate   = "LV-012"
	TraceInvitation    = "LV-013"
	TraceCheckSchedule = "LV-030"
)

type Attachment struct {
	Type string `json:"type"`
	URL  string `json:"url"`
}

var ErrInvalidLeaveType = errors.New("jenis cuti tidak valid")
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Perbarui interface Store, SubmitInput, dan implementasi service task periksa jadwal tim di application layer

Perbarui struct `SubmitInput` untuk menerima `LeaveType string` dan `Attachments []domain.Attachment`. Perbarui interface `Store` di application layer dengan metode `FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error)`. Pada `Service.Submit`, teruskan jenis cuti dan lampiran ke domain constructor. Tambahkan query/metode pada service atau struct pembantu `TeamScheduleItem` agar hasil pengecekan jadwal tim (LV-030) dapat dikembalikan atau dicek tanpa membatalkan pengajuan sebagaimana mandat BPMN: 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan'.

- `SubmitInput` mendukung properti `leave_type` dan `attachments`
- Interface `Store` mencakup fungsi `FindApprovedOverlapping`
- `Submit` memvalidasi tanggal dan tipe cuti, membuat entitas domain dengan `leave_type` dan `attachments`, serta memanggil `Store.Create`

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	Reason      string              `json:"reason"`
	LeaveType   string              `json:"leave_type"`
	Attachments []domain.Attachment `json:"attachments"`
}

type Store interface {
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error)
	// ... metode store yang sudah ada
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submit

Perbarui HTTP handler submit dan daftar kegagalan (failures) error mapping

Perbarui pemetaan error `domain.ErrInvalidLeaveType` pada slice `failures` di `handler.go` agar mengembalikan kode problem 'INVALID_LEAVE_TYPE' dengan status 400 Bad Request. Pastikan fungsi `Handler.submit` meneruskan data `SubmitInput` baru ke `Service.Submit` dan merespon kembali data yang dibuat beserta info overlapping team schedule jika disertakan dalam response payload.

- Request POST ke endpoint submit dengan field `leave_type` dan `attachments` berhasil didecode
- Jika `ErrInvalidLeaveType` terjadi, HTTP response bernilai 400 Bad Request dengan code 'INVALID_LEAVE_TYPE'
- HTTP 201 Created mengembalikan payload data permintaan cuti yang tersimpan

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"INVALID_LEAVE_TYPE", "Jenis cuti tidak valid."}},
	// ... mapping yang sudah ada
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui kontrak TypeScript API client untuk jenis cuti dan lampiran

Perbarui tipe data permintaan cuti di frontend API client (`frontend/lib/api.ts`): tambahkan `LeaveType` ('ANNUAL' | 'SICK' | 'SPECIAL'), interface `Attachment` ({ type: string; url: string }), serta perbarui `SubmitLeaveInput` dan response type `LeaveRequest` agar frontend dapat mengirimkan jenis cuti dan lampiran saat mengajukan cuti.

- Tipe `LeaveType` dan `Attachment` diekspor di `frontend/lib/api.ts`
- Fungsi pemanggilan endpoint submit cuti menerima `SubmitLeaveInput` dengan `leave_type` dan `attachments` opsional/sesuai alur

```tsx
export type LeaveType = 'ANNUAL' | 'SICK' | 'SPECIAL';

export interface Attachment {
  type: string;
  url: string;
}

export interface SubmitLeaveInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: LeaveType;
  attachments?: Attachment[];
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · LEAVE_TYPE_LABEL

Tambahkan label pemetaan jenis cuti untuk tampilan UI

Menambahkan kamus pemetaan `LEAVE_TYPE_LABEL` untuk jenis cuti ('ANNUAL', 'SICK', 'SPECIAL') ke dalam bahasa Indonesia ('Tahunan', 'Sakit', 'Cuti Khusus') agar dapat digunakan pada form pengajuan, tabel daftar cuti, dan review panel.

- LEAVE_TYPE_LABEL diekspor dari status.ts dan memiliki entri untuk ANNUAL, SICK, dan SPECIAL
- Label yang dikembalikan sesuai dengan istilah bahasa Indonesia

```ts
import type { LeaveStatus, LeaveType } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export const LEAVE_TYPE_LABEL: Record<LeaveType, string> = {
  ANNUAL: "Tahunan",
  SICK: "Sakit",
  SPECIAL: "Khusus",
};
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan input lampiran dokumen

Tambahkan dropdown pilihan jenis cuti (`leaveType`: 'ANNUAL' | 'SICK' | 'SPECIAL'). Berdasarkan pilihan jenis cuti dan gateway BPMN (GW-LV-JENIS, GW-LV-DOK-SPLIT), tampilkan input dokumen lampiran yang sesuai: untuk cuti sakit ('SICK') tampilkan input URL/file surat dokter (LV-011), dan untuk cuti khusus ('SPECIAL') tampilkan input untuk surat keterangan (LV-012) dan undangan acara (LV-013). Kirimkan `leave_type` dan array `attachments` ke `submitLeaveRequest`.

- Form menampilkan opsi jenis cuti: Tahunan, Sakit, Khusus
- Field input lampiran surat dokter muncul jika memilih cuti Sakit
- Field input surat keterangan dan/atau undangan acara muncul jika memilih cuti Khusus
- Nilai leave_type dan attachments terkirim ke API client

```tsx
const [leaveType, setLeaveType] = useState<LeaveType>("ANNUAL");
const [doctorNoteUrl, setDoctorNoteUrl] = useState("");
const [certUrl, setCertUrl] = useState("");
const [invitationUrl, setInvitationUrl] = useState("");

// saat submit:
const attachments: Attachment[] = [];
if (leaveType === "SICK" && doctorNoteUrl) {
  attachments.push({ type: "DOCTOR_NOTE", url: doctorNoteUrl });
} else if (leaveType === "SPECIAL") {
  if (certUrl) attachments.push({ type: "CERTIFICATE", url: certUrl });
  if (invitationUrl) attachments.push({ type: "INVITATION", url: invitationUrl });
}

await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  leave_type: leaveType,
  attachments,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jenis cuti, lampiran dokumen, dan info jadwal tim pada kartu tinjauan atasan

Perbarui komponen `ReviewItem` untuk menampilkan badge jenis cuti (`request.leaveType`), daftar tautan dokumen lampiran jika ada, dan catatan/banner informasi jadwal tim (LV-030) jika rekan satu tim cuti pada tanggal yang sama tanpa menghalangi tombol setuju/tolak.

- Jenis cuti ditampilkan pada setiap item peninjauan
- Tautan lampiran dapat diakses jika pengajuan menyertakan dokumen
- Persetujuan atau penolakan tetap dapat dilakukan oleh manajer tanpa diblokir oleh jadwal tim

```tsx
<p className="leave-review__who">
  {request.employeeName} · {request.days} hari · {LEAVE_TYPE_LABEL[request.leaveType || 'ANNUAL']}
</p>
{request.attachments && request.attachments.length > 0 && (
  <ul className="leave-review__attachments">
    {request.attachments.map((att, idx) => (
      <li key={idx}>
        <a href={att.url} target="_blank" rel="noreferrer">{att.type}</a>
      </li>
    ))}
  </ul>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tambahkan kolom Jenis Cuti pada tabel riwayat cuti

Perbarui tabel riwayat permintaan cuti untuk menampilkan kolom jenis cuti (`Jenis`), menampilkan label deskriptif menggunakan `LEAVE_TYPE_LABEL`.

- Header kolom 'Jenis' muncul di tabel LeaveList
- Setiap baris menampilkan jenis cuti yang sesuai

```tsx
<table className="leave-table">
  <thead>
    <tr>
      {showEmployee && <th scope="col">Karyawan</th>}
      <th scope="col">Jenis</th>
      <th scope="col">Tanggal</th>
      <th scope="col">Hari</th>
      <th scope="col">Status</th>
      <th scope="col">Catatan</th>
    </tr>
  </thead>
  <tbody>
    {requests.map((r) => (
      <tr key={r.id}>
        {showEmployee && <td>{r.employeeName}</td>}
        <td>{LEAVE_TYPE_LABEL[r.leaveType || 'ANNUAL']}</td>
        <td>{formatRange(r.startDate, r.endDate)}</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css · .leave-review__attachments

Tambahkan gaya tampilan untuk lampiran dokumen dan pesan jadwal tim

Menambahkan style CSS untuk daftar lampiran dokumen `.leave-review__attachments` dan notifikasi jadwal tim yang tumpang tindih `.leave-schedule-notice` pada tampilan pengajuan dan review.

- Kelas .leave-review__attachments dan .leave-schedule-notice terdefinisi di leave.css
- Elemen lampiran dan notifikasi jadwal tampil serasi dengan tema UI

```css
.leave-review__attachments {
  list-style: none;
  padding: 0;
  margin: 8px 0;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.leave-review__attachments a {
  font-size: 0.8125rem;
  color: var(--color-accent);
  text-decoration: underline;
}

.leave-schedule-notice {
  padding: 8px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
  margin-top: 8px;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · FindApprovedOverlapping

Implementasikan FindApprovedOverlapping pada leavetest.Store

Tambahkan metode `FindApprovedOverlapping(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error)` pada struct `Store` di paket `leavetest`. Iterasi seluruh item di `s.Saved` untuk menyaring cuti dengan status `domain.StatusApproved`, `EmployeeID != excludeEmployeeID`, serta memiliki irisan rentang tanggal (`r.StartDate <= end && r.EndDate >= start`). Kembalikan daftar pengajuan yang sesuai.

- Metode FindApprovedOverlapping memenuhi interface application.Store
- Mengembalikan hanya permintaan cuti dengan status APPROVED milik karyawan lain yang rentang tanggalnya bertabrakan
- Mengembalikan slice kosong jika tidak ada cuti disetujui yang bertabrakan

```go
func (s *Store) FindApprovedOverlapping(_ context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && r.EmployeeID != excludeEmployeeID && !r.StartDate.After(end) && !r.EndDate.Before(start) {
		draft := r
		out = append(out, draft)
		}
	}
	return out, nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndAttachments

Tambahkan unit test domain untuk validasi jenis cuti dan lampiran dokumen

Perbarui pemanggilan `domain.NewRequest` pada pengujian yang ada jika tanda tangannya berubah, serta tambahkan fungsi pengujian baru `TestNewRequestWithLeaveTypeAndAttachments` dan `TestNewRequestRejectsInvalidLeaveType`. Uji pembuatan cuti tipe `LeaveTypeAnnual`, `LeaveTypeSick` dengan lampiran surat dokter, `LeaveTypeSpecial` dengan lampiran surat keterangan dan undangan acara, serta pastikan penolakan error `ErrInvalidLeaveType` untuk jenis cuti yang tidak dikenal.

- Pengajuan cuti berhasil dibuat dengan jenis ANNUAL, SICK, dan SPECIAL beserta lampirannya
- Pengajuan cuti ditolak dengan ErrInvalidLeaveType bila jenis cuti tidak valid

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	att := []domain.Attachment{{Type: "DOCTOR_NOTE", URL: "https://example.com/doc.pdf"}}
	got, err := NewRequest(rina, day(17), day(19), "Sakit flu", domain.LeaveTypeSick, att, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != domain.LeaveTypeSick || len(got.Attachments) != 1 {
		t.Fatalf("unexpected leave type or attachments: %+v", got)
	}
}

func TestNewRequestRejectsInvalidLeaveType(t *testing.T) {
	_, err := NewRequest(rina, day(17), day(19), "Acara", domain.LeaveType("UNKNOWN"), nil, now)
	if !errors.Is(err, ErrInvalidLeaveType) {
		t.Fatalf("want ErrInvalidLeaveType, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithLeaveTypeAndScheduleCheck

Uji service submit dengan jenis cuti dan pengecekan jadwal tim (LV-030)

Perbarui pemanggilan `service.Submit` dengan field `LeaveType` dan `Attachments`. Tambahkan pengujian baru `TestSubmitChecksTeamScheduleWithoutRejecting` yang menyiapkan data cuti karyawan lain (misal Dimas) berstatus `APPROVED` di tanggal yang sama. Jalankan `Submit` untuk Rina dan pastikan pengajuan tetap sukses tersimpan dengan status `SUBMITTED` dan tidak ditolak sesuai catatan BPMN LV-030.

- Submit berhasil menyimpan jenis cuti dan lampiran
- Submit tetap sukses dengan status SUBMITTED meskipun rekan satu tim memiliki cuti berstatus APPROVED di rentang tanggal yang sama

```go
func TestSubmitChecksTeamScheduleWithoutRejecting(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
		Status:    domain.StatusApproved,
	}

	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti flu",
		LeaveType: string(domain.LeaveTypeSick),
		Attachments: []domain.Attachment{{Type: "DOCTOR_NOTE", URL: "http://doc.pdf"}},
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED, got %s", got.Status)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitInvalidLeaveType

Uji HTTP handler untuk penolakan jenis cuti tidak valid

Tambahkan unit test `TestSubmitInvalidLeaveType` di `handler_test.go`. Kirim permintaan `POST /api/v1/leave-requests` dengan payload JSON yang memuat `leave_type: "INVALID"`. Verifikasi bahwa handler merespons dengan status 400 Bad Request dan payload problem code `INVALID_LEAVE_TYPE`.

- Endpoint POST /api/v1/leave-requests merespons 400 Bad Request ketika `leave_type` tidak sesuai
- Response body memuat code 'INVALID_LEAVE_TYPE'

```go
func TestSubmitInvalidLeaveType(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	badPayload := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara","leave_type":"INVALID"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d %v", code, body)
	}
	if body["code"] != "INVALID_LEAVE_TYPE" {
		t.Fatalf("want INVALID_LEAVE_TYPE, got %v", body["code"])
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreFindApprovedOverlappingAndLeaveType

Uji store PostgreSQL untuk penyimpanan leave_type, lampiran, dan kueri FindApprovedOverlapping

Perbarui `store_test.go` untuk memverifikasi penyimpanan dan pembacaan kolom `leave_type` dan `attachments`. Tambahkan pengujian pemanggilan `store.FindApprovedOverlapping(ctx, start, end, excludeEmployeeID)` untuk memastikan query SQL hanya mengembalikan pengajuan karyawan lain yang disetujui (APPROVED) pada tanggal yang bersinggungan.

- Permintaan cuti berhasil disimpan dan dimuat dengan kolom leave_type dan attachments
- FindApprovedOverlapping hanya mengembalikan cuti dengan status APPROVED pada rentang tanggal bersinggungan dan mengecualikan pengaju itu sendiri

```go
func TestStoreFindApprovedOverlapping(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req1, _ := domain.NewRequest(dimas, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC), "Cuti", domain.LeaveTypeAnnual, nil, now)
	c1, _ := store.Create(ctx, req1, domain.TraceSubmit)
	c1.Status = domain.StatusApproved
	_ = store.SaveDecision(ctx, c1, domain.TraceApprove)

	overlaps, err := store.FindApprovedOverlapping(ctx, time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), rina.ID)
	if err != nil || len(overlaps) != 1 {
		t.Fatalf("want 1 overlap for dimas, got %v (%d)", err, len(overlaps))
	}
}
```

## S18 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui pengujian LeaveRequestForm untuk pemilihan jenis cuti dan lampiran dokumen

Perbarui pengujian di `leave-request-form.test.tsx` agar menyertakan interaksi pemilihan jenis cuti ('Tahunan', 'Sakit', 'Khusus'). Tambahkan skenario untuk menguji tampilnya input lampiran surat dokter (LV-011) saat jenis cuti Sakit dipilih, serta input surat keterangan (LV-012) dan undangan acara (LV-013) saat jenis cuti Khusus dipilih, serta pastikan `api.submitLeaveRequest` dipanggil dengan `leave_type` dan array `attachments` yang sesuai.

- Memverifikasi input surat dokter muncul saat jenis cuti Sakit dipilih
- Memverifikasi input surat keterangan dan undangan muncul saat jenis cuti Khusus dipilih
- Fungsi submitLeaveRequest dipanggil dengan leave_type dan daftar lampiran yang sesuai

```tsx
it("submits sick leave with doctor note attachment", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "SICK");
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit radang tenggorokan");
  await user.type(screen.getByLabelText("Surat Dokter"), "https://files.co/doc.pdf");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    start_date: "2026-11-17",
    end_date: "2026-11-19",
    reason: "Sakit radang tenggorokan",
    leave_type: "SICK",
    attachments: [{ type: "DOCTOR_NOTE", url: "https://files.co/doc.pdf" }],
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk memeriksa render jenis cuti dan lampiran

Perbarui `leave-review-panel.test.tsx` untuk memverifikasi bahwa kartu tinjauan atasan menampilkan label jenis cuti yang sesuai (misal 'Tahunan', 'Sakit', 'Khusus') dan merender tautan dokumen lampiran jika terdapat `attachments` dalam data pengajuan cuti.

- Teks label jenis cuti tampil pada kartu permintaan di review panel
- Tautan untuk setiap lampiran ter-render dengan atribut href yang benar

```tsx
it("renders leave type and attachment links when present", () => {
  const reqWithAtt: api.LeaveRequest = {
    ...base,
    leaveType: "SICK",
    attachments: [{ type: "DOCTOR_NOTE", url: "https://files.co/doc.pdf" }],
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithAtt]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Sakit/)).toBeInTheDocument();
  const link = screen.getByRole("link", { name: "DOCTOR_NOTE" });
  expect(link).toHaveAttribute("href", "https://files.co/doc.pdf");
});
```

## Risiko

- Format penyimpanan file lampiran (apakah URL dokumen atau data base64/metadata file) belum dirinci dalam BPMN; sementara dialokasikan sebagai metadata dalam kolom JSONB.
- Nilai pasti dari daftar jenis cuti pada gateway GW-LV-JENIS belum didefinisikan secara eksplisit di BPMN selain indikasi surat dokter (sakit), surat keterangan, dan undangan acara.
- BPMN mendefinisikan gateway inklusif GW-LV-DOK-SPLIT dan GW-LV-DOK-JOIN untuk pengunggahan dokumen lampiran, namun tidak merinci apakah ketiga dokumen tersebut wajib diunggah secara bersamaan atau kondisional berdasarkan jenis cuti tertentu.
- BPMN service task LV-030 menyatakan 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan', namun tidak menyebutkan apakah pengecekan ini dijalankan sebelum pengajuan disubmit atau ditampilkan ke manajer pada saat review.
- Apakah pengunggahan dokumen (LV-011, LV-012, LV-013) bersifat wajib atau opsional bagi karyawan saat memilih cuti Sakit atau Khusus? Saat ini formulir frontend mengizinkan pengiriman tanpa mewajibkan lampiran bila backend tidak menetapkan aturan validasi ketat.
- BPMN tidak mendefinisikan format file spesifik atau mekanisme upload berkas biner langsung (hanya URL atau referensi lampiran yang dipetakan pada frontend).
- Apakah berkas surat dokter, surat keterangan, atau undangan wajib diunggah (mandatory) atau opsional bila karyawan memilih alur cuti Sakit atau Cuti Khusus? BPMN tidak secara eksplisit menentukan aturan validasi wajib unggah dokumen.
