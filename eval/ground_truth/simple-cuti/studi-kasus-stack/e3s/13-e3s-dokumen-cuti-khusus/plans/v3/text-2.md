# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom jenis cuti (`leave_type`), serta field/penanda lampiran (`attachment_medical`, `attachment_official`, `attachment_family`) pada tabel `leave_requests` untuk mendukung alur percabangan cuti tahunan vs cuti khusus dan pengunggahan lampiran terkait.

- Migrasi 000003_add_leave_type_and_attachments.up.sql berhasil dieksekusi.
- Kolom leave_type, attachment_medical, attachment_official, attachment_family tersedia pada tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN attachment_medical TEXT,
    ADD COLUMN attachment_official TEXT,
    ADD COLUMN attachment_family TEXT;

```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat rollback migrasi untuk jenis cuti dan lampiran dokumen

Menghapus kolom leave_type dan kolom lampiran pada leave_requests saat rollback migrasi.

- Migrasi 000003_add_leave_type_and_attachments.down.sql berhasil dieksekusi tanpa error.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS attachment_family,
    DROP COLUMN IF EXISTS attachment_official,
    DROP COLUMN IF EXISTS attachment_medical,
    DROP COLUMN IF EXISTS leave_type;

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui kueri SELECT dan INSERT Store PostgreSQL untuk kolom baru

Memperbarui konstanta `selectRequest` dan fungsi `Create` di adapter postgres agar menyertakan `leave_type` dan lampiran dokumen saat menyimpan dan membaca entitas pengajuan cuti, serta menambahkan fungsi kueri untuk memeriksa rekan dengan cuti disetujui (LV-030).

- Fungsi Create menyimpan field leave_type dan lampiran ke database.
- Kueri pembacaan memetakan kolom baru ke domain LeaveRequest.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.leave_type, COALESCE(r.attachment_medical, ''), COALESCE(r.attachment_official, ''), COALESCE(r.attachment_family, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type, attachment_medical, attachment_official, attachment_family)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text

```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model dan validasi pengajuan cuti untuk mendukung jenis cuti dan lampiran

Tambahkan tipe LeaveType (tahunan, khusus), konstanta trace untuk LV-030 dan task lampiran (LV-011, LV-012, LV-013), field LeaveType serta field lampiran pada LeaveRequest. Perbarui NewRequest untuk menerima jenis cuti dan flag lampiran dengan validasi terkait.

- Pengajuan cuti khusus tanpa lampiran apa pun mengembalikan ErrAttachmentRequired
- Pengajuan cuti tahunan berhasil diproses tanpa lampiran
- Field jenis cuti tersimpan dengan benar di struct LeaveRequest

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

var (
	ErrInvalidLeaveType = errors.New("jenis cuti tidak valid")
	ErrAttachmentRequired = errors.New("lampiran wajib disertakan untuk cuti khusus")
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, lampiranSakit, lampiranResmi, lampiranAcara bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType != LeaveTypeAnnual && leaveType != LeaveTypeSpecial {
		return LeaveRequest{}, ErrInvalidLeaveType
	}
	if leaveType == LeaveTypeSpecial && !lampiranSakit && !lampiranResmi && !lampiranAcara {
		return LeaveRequest{}, ErrAttachmentRequired
	}
	// validations for dates and reason remain unchanged...
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		Type: leaveType, LampiranSakit: lampiranSakit, LampiranResmi: lampiranResmi, LampiranAcara: lampiranAcara,
		Status: StatusSubmitted, CreatedAt: now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan metode Submit untuk memproses jenis cuti dan lampiran

Perluas SubmitInput untuk menyertakan Type, LampiranSakit, LampiranUrusanResmi, dan LampiranAcaraKeluarga, lalu teruskan ke domain.NewRequest.

- Submit meneruskan nilai Type dan flag lampiran ke domain.NewRequest
- Error validasi dari domain diteruskan kembali ke pemanggil

```go
type SubmitInput struct {
	StartDate             string `json:"start_date"`
	EndDate               string `json:"end_date"`
	Reason                string `json:"reason"`
	Type                  string `json:"type"`
	LampiranSakit         bool   `json:"lampiran_sakit"`
	LampiranUrusanResmi   bool   `json:"lampiran_urusan_resmi"`
	LampiranAcaraKeluarga bool   `json:"lampiran_acara_keluarga"`
}

// Pada Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.Type), in.LampiranSakit, in.LampiranUrusanResmi, in.LampiranAcaraKeluarga, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Daftarkan pemetaan error baru pada HTTP failure mappings

Tambahkan pemetaan ErrInvalidLeaveType dan ErrAttachmentRequired ke daftar failures agar menghasilkan respons HTTP 400 Bad Request dengan kode error yang jelas.

- HTTP POST /leave-requests yang memicu ErrInvalidLeaveType menghasilkan 400 Bad Request dengan kode INVALID_LEAVE_TYPE
- HTTP POST /leave-requests yang memicu ErrAttachmentRequired menghasilkan 400 Bad Request dengan kode ATTACHMENT_REQUIRED

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"INVALID_LEAVE_TYPE", "Jenis cuti tidak valid."}},
	{domain.ErrAttachmentRequired, http.StatusBadRequest, problem{"ATTACHMENT_REQUIRED", "Lampiran cuti khusus wajib disertakan."}},
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe LeaveRequestInput pada klien frontend

Tambahkan field type, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga pada tipe antarmuka LeaveRequestInput.

- LeaveRequestInput mendukung field type dan flag lampiran
- Pemanggilan submitLeaveRequest menyertakan properti type dan lampiran pada body JSON

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  type: "tahunan" | "khusus";
  lampiran_sakit?: boolean;
  lampiran_urusan_resmi?: boolean;
  lampiran_acara_keluarga?: boolean;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan pemilihan jenis cuti dan input lampiran dokumen

Perbarui form pengajuan cuti dengan menambahkan pilihan jenis cuti ('tahunan' atau 'khusus'). Jika memilih cuti 'khusus', tampilkan opsi dan unggahan dokumen sesuai alur GW-LV-DOK-SPLIT (surat dokter untuk lampiran_sakit LV-011, surat keterangan untuk lampiran_urusan_resmi LV-012, dan undangan acara untuk lampiran_acara_keluarga LV-013), lalu sertakan data tersebut ke submitLeaveRequest.

- Form menampilkan dropdown pilihan 'Tahunan' dan 'Khusus'
- Field unggah surat dokter, surat keterangan, dan undangan acara muncul jika jenis cuti 'Khusus' dipilih
- Form dapat dikirim dengan menyertakan jenis cuti dan dokumen lampiran terkait

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [docDoctor, setDocDoctor] = useState("");
  const [docOfficial, setDocOfficial] = useState("");
  const [docEvent, setDocEvent] = useState("");
  const [reason, setReason] = useState("");
  // ...
  // Di dalam JSX form:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <div className="leave-attachments">
      <label>Surat Dokter <input type="file" onChange={(e) => setDocDoctor(e.target.value)} /></label>
      <label>Surat Keterangan <input type="file" onChange={(e) => setDocOfficial(e.target.value)} /></label>
      <label>Undangan Acara <input type="file" onChange={(e) => setDocEvent(e.target.value)} /></label>
    </div>
  )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jadwal bentrok rekan tim pada tinjauan atasan

Perbarui ReviewItem pada LeaveReviewPanel agar menampilkan daftar rekan kerja yang cutinya sudah disetujui pada tanggal yang sama hasil dari pemeriksaan jadwal (LV-030).

- ReviewItem menampilkan daftar rekan kerja yang telah disetujui cutinya pada periode tanggal yang sama jika ada
- Peninjau tetap dapat menyetujui atau menolak terlepas dari adanya bentrok jadwal

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  // ...
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari ({request.leaveType ?? "tahunan"})
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.conflictingPeers && request.conflictingPeers.length > 0 && (
          <div className="leave-review__conflicts">
            <p className="leave-muted">Rekan cuti di tanggal sama:</p>
            <ul>
              {request.conflictingPeers.map((peer: string) => (
                <li key={peer}>{peer}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* ... */}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan untuk lampiran dokumen dan jadwal tim

Tambahkan styling CSS untuk kontainer lampiran dokumen pada form cuti khusus (.leave-attachments) serta tampilan informasi jadwal bentrok rekan tim (.leave-review__conflicts) pada panel review.

- Bagian .leave-attachments memiliki batas dan jarak yang rapi sesuai tema form
- Elemen .leave-review__conflicts memiliki aksen warna peringatan yang jelas dan kontras

```css
.leave-attachments {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}

.leave-review__conflicts {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fff8e1;
  border-left: 3px solid var(--color-pending);
  font-size: 0.875rem;
}

.leave-review__conflicts ul {
  margin: 4px 0 0;
  padding-left: 20px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui unit test pembuatan leave request domain dengan atribut jenis cuti dan lampiran

Sesuaikan pengujian fungsi NewRequest untuk menyertakan jenis cuti (tahunan / khusus) serta lampiran dokumen yang sesuai berdasarkan pembaruan BPMN.

- `go test ./backend/internal/leave/domain/...` lulus pengujian
- Pembuatan permintaan cuti tahunan dan khusus terverifikasi dengan benar pada layer domain

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", LeaveTypeAnnual, nil, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeAnnual || got.Days != 3 {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Submit service untuk menangani jenis cuti dan pengecekan jadwal tim

Ubah pengujian `Submit` di application layer untuk memasukkan `LeaveType` dan memastikan skenario cuti tahunan memicu service task `LV-030` (periksa jadwal tim) atau alur lampiran cuti khusus.

- `go test ./backend/internal/leave/application/...` berjalan sukses
- Penyerahan cuti tahunan dan khusus tersimpan sesuai struktur `SubmitInput` terbaru

```go
func TestSubmitStoresLeaveTypeAnnual(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan", LeaveType: "tahunan"}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != "tahunan" {
		t.Fatalf("want tahunan, got %s", got.LeaveType)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk payload jenis cuti dan lampiran

Sesuaikan pengujian endpoint `POST /api/v1/leave-requests` pada HTTP handler test untuk mengirimkan payload `leaveType` beserta opsi lampiran.

- `go test ./backend/internal/leave/adapter/http/...` berhasil tanpa error
- Request POST mengembalikan HTTP 201 Created dengan data cuti dan field jenis cuti baru

```go
var validAnnual = `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","leaveType":"tahunan"}`

func TestSubmitWithLeaveType(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validAnnual)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui pengujian frontend form pengajuan cuti dengan pilihan jenis cuti dan lampiran

Tambahkan skenario pengujian React Testing Library untuk pemilihan radio/select jenis cuti (tahunan vs khusus) dan pengunggahan berkas lampiran jika memilih jenis cuti khusus.

- `npm test leave-request-form.test.tsx` berhasil lolos
- Pengujian memvalidasi interaksi input jenis cuti dan pemanggilan fungsi API terkait

```tsx
it("submits leave request with leave type and attachment flags", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti Khusus");
  await user.click(screen.getByLabelText("Cuti Khusus"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ leaveType: "khusus" }));
});
```

## Risiko

- Format penyimpanan dokumen lampiran (apakah URL dokumen, file path, atau referensi storage object) tidak ditentukan dalam BPMN XML sehingga saat ini diasumsikan bertipe string/TEXT.
- Mekanisme teknis unggah berkas dokumen fisik untuk task LV-011, LV-012, dan LV-013 belum dispesifikasikan di BPMN selain flag kondisi lampiran.
- Service task LV-030 (Periksa jadwal tim) dinyatakan dalam catatan hanya menampilkan rekan kerja yang cuti tanpa menolak pengajuan, tetapi integrasi datanya ke view peninjauan atasan perlu konfirmasi lebih lanjut.
- Apakah semua dokumen lampiran pada jenis cuti khusus bersifat opsional atau minimal salah satu/semua wajib diisi ketika kondisi terkait terpenuhi?
- Apakah pemeriksaan jadwal tim LV-030 dijalankan secara background oleh sistem sebelum masuk antrean manajer atau dipanggil secara interaktif dari sisi UI?
- Format atau validasi ukuran/tipe file lampiran untuk surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) belum didefinisikan secara eksplisit di BPMN.
- Apakah service task 'Periksa jadwal tim' (LV-030) harus dipanggil secara sinkron saat submit atau asinkron sebelum approval atasan perlu konfirmasi spesifikasi proses.
