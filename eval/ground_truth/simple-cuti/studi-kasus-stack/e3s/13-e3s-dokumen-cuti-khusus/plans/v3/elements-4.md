# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi untuk tipe cuti dan dokumen pendukung

Menambahkan kolom leave_type dan document_urls ke tabel leave_requests untuk mengakomodasi percabangan jenis cuti (GW-LV-JENIS) dan unggah dokumen pendukung (LV-011, LV-012, LV-013).

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dijalankan pada database postgres
- Kolom leave_type dan document_urls tersedia pada tabel leave_requests dengan nilai default yang valid
- Constraint check leave_type memvalidasi tipe cuti sesuai definisi

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL',
    ADD COLUMN document_urls TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_leave_type_check
    CHECK (leave_type IN ('ANNUAL', 'SICK', 'SPECIAL'));
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat skrip rollback untuk migrasi tipe cuti dan dokumen

Menghapus kolom leave_type dan document_urls beserta constraint dari tabel leave_requests jika migrasi dibatalkan.

- Migrasi down dapat dieksekusi tanpa error
- Kolom leave_type dan document_urls terhapus bersih dari tabel leave_requests

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_leave_type_check,
    DROP COLUMN IF EXISTS document_urls,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan query team schedule di Store Postgres

Perbarui selectRequest dan metode Create untuk menyertakan leave_type dan document_urls, serta tambahkan metode FindApprovedOverlapping untuk mendukung task LV-030 (Periksa jadwal tim).

- Store.Create berhasil menyimpan record dengan leave_type dan document_urls
- Store.FindApprovedOverlapping mengembalikan daftar pengajuan cuti yang disetujui pada rentang tanggal yang beririsan
- Semua pembacaan record dari tabel leave_requests tidak menghasilkan error scan

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type, r.document_urls
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) FindApprovedOverlapping(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1`, start, end)
	if err != nil {
		return nil, fmt.Errorf("find overlapping: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · TraceCheckTeamSchedule

Tambah konstanta trace dan tipe jenis cuti beserta dokumen pendukung

Tambahkan konstanta TraceCheckTeamSchedule = "LV-030" dan konstanta trace untuk task upload dokumen (LV-011, LV-012, LV-013). Definisikan tipe LeaveType dan validasi dokumen pendukung yang sesuai dengan percabangan GW-LV-JENIS.

- Konstanta trace BPMN baru terdefinisi
- Tipe LeaveType terdefinisi dan dapat digunakan pada validasi NewRequest

```go
const (
	TraceSubmit            = "LV-001"
	TraceUploadDoctorNote  = "LV-011"
	TraceUploadStatement   = "LV-012"
	TraceUploadInvitation  = "LV-013"
	TraceCheckTeamSchedule = "LV-030"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

type LeaveType string

const (
	LeaveTypeAnnual   LeaveType = "ANNUAL"
	LeaveTypeSick     LeaveType = "SICK"
	LeaveTypeSpecial  LeaveType = "SPECIAL"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Modifikasi alur Submit dan tambahkan pengecekan jadwal tim LV-030

Perbarui `SubmitInput` dan metode `Submit` agar menerima data jenis cuti dan dokumen lampiran. Tambahkan pemanggilan pengecekan jadwal rekan tim (LV-030) pada tanggal pengajuan tanpa membatalkan/menolak pengajuan jika ada jadwal bentrok.

- Submit menerima input jenis cuti dan dokumen
- Pemeriksaan jadwal tim (LV-030) terpanggil saat submit namun tidak menggagalkan pengajuan cuti

```go
type SubmitInput struct {
	StartDate string    `json:"start_date"`
	EndDate   string    `json:"end_date"`
	Reason    string    `json:"reason"`
	Type      string    `json:"type"`
	Documents []string  `json:"documents"`
}

// Pada Submit():
// periksa jadwal tim (LV-030)
conflicts, err := s.Store.FindApprovedColleagues(ctx, actor.DepartmentID, start, end)
if err != nil {
	return domain.LeaveRequest{}, err
}
// sertakan info bentrok pada rekaman atau log tanpa membatalkan pengajuan
_ = conflicts
return s.Store.Create(ctx, req, domain.TraceSubmit)
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submit

Perbarui handler submit untuk mendukung parameter jenis cuti dan lampiran

Sesuaikan handler pengajuan cuti agar payload baru terkait jenis cuti dan dokumen diteruskan ke usecase application.Submit.

- Handler berhasil mendekode field baru pada `SubmitInput` tanpa mengembalikan kesalahan 400 Bad Request jika field valid
- Respons HTTP status 201 mengembalikan data permintaan cuti yang berhasil diajukan

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

## S7 [style] MODIFY frontend/features/leave/leave.css · .leave-docs

Tambahkan gaya visual untuk dokumen pendukung dan peringatan jadwal tim

Menambahkan kelas CSS untuk penataan form berkas/dokumen pendukung (surat dokter, surat keterangan, undangan acara) serta kotak informasi jadwal cuti rekan tim di dalam form pengajuan dan ulasan.

- Kelas `.leave-docs` dan `.leave-schedule-notice` terdefinisi di `leave.css`.
- Komponen form dan notifikasi tim menggunakan variabel warna dan garis yang konsisten.

```css
.leave-docs {
  display: grid;
  gap: 12px;
  padding-top: 8px;
  border-top: 1px solid var(--color-line);
}

.leave-schedule-notice {
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-size: 0.875rem;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti, unggah dokumen, dan jadwal tim

Menambahkan pilihan jenis cuti (GW-LV-JENIS), input berkas opsional/sesuai kebutuhan dokumen (LV-011 Unggah surat dokter, LV-012 Unggah surat keterangan, LV-013 Unggah undangan acara), serta visualisasi jadwal rekan tim yang cuti pada tanggal yang sama (LV-030).

- Pengguna dapat memilih jenis cuti pada formulir.
- Input unggah dokumen (surat dokter, surat keterangan, undangan acara) tampil sesuai jenis cuti / kondisi.
- Tampilan jadwal rekan tim yang bertepatan tidak memblokir tombol kirim pengajuan cuti.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [leaveType, setLeaveType] = useState("ANNUAL");
  const [reason, setReason] = useState("");
  const [doctorCert, setDoctorCert] = useState<File | null>(null);
  const [officialLetter, setOfficialLetter] = useState<File | null>(null);
  const [invitation, setInvitation] = useState<File | null>(null);
  const [overlappingPeers, setOverlappingPeers] = useState<string[]>([]);

  // ... submit handler and validation

  return (
    <form className="leave-card leave-form" onSubmit={submit} aria-labelledby="leave-form-title">
      <h2 id="leave-form-title">Ajukan cuti</h2>
      <label>
        Jenis Cuti
        <select value={leaveType} onChange={(e) => setLeaveType(e.target.value)}>
          <option value="ANNUAL">Tahunan</option>
          <option value="SICK">Sakit</option>
          <option value="SPECIAL">Khusus</option>
        </select>
      </label>
      {/* dates, peer schedule alert LV-030, and upload inputs LV-011, LV-012, LV-013 */}
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jenis cuti, dokumen terlampir, dan info jadwal tim pada panel peninjauan

Memperbarui tampilan item peninjauan cuti (ReviewItem) untuk menampilkan jenis cuti, tautan dokumen pendukung yang diunggah pemohon (LV-011, LV-012, LV-013), serta ringkasan rekan tim yang cuti pada periode yang sama (LV-030).

- Item peninjauan menampilkan jenis cuti dan dokumen pendukung jika tersedia.
- Manajer tetap dapat menyetujui atau menolak dengan catatan penolakan jika ditolak.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  // ... state and handlers
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari · {request.type ?? "Cuti"}
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {request.documents && request.documents.length > 0 && (
          <div className="leave-review__docs">
            <span>Dokumen pendukung: </span>
            {request.documents.map((doc, idx) => (
              <a key={idx} href={doc.url} target="_blank" rel="noreferrer">{doc.name}</a>
            ))}
          </div>
        )}
      </div>
      {/* note input and buttons */}
    </li>
  );
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndDocuments

Tambah unit test validasi jenis cuti dan lampiran dokumen pada domain

Perbarui unit test domain untuk menguji inisialisasi pengajuan dengan atribut jenis cuti (GW-LV-JENIS) dan daftar lampiran dokumen (LV-011, LV-012, LV-013), serta memastikan validasi aturan domain terkait tipe cuti dan dokumen.

- TestNewRequestWithLeaveType berjalan sukses dan memverifikasi jenis cuti serta lampiran dokumen tersimpan pada objek pengajuan cuti
- Test suite domain tetap lolos (go test ./internal/leave/domain/...)

```go
func TestNewRequestWithLeaveType(t *testing.T) {
	docs := []string{"surat_dokter.pdf"}
	got, err := NewRequest(rina, day(17), day(19), "Sakit flu", LeaveTypeSakit, docs, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSakit || len(got.Documents) != 1 {
		t.Fatalf("unexpected leave type or documents: %+v", got)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitInspectsTeamSchedule

Tambah pengujian pemeriksaan jadwal tim dan pencatatan jejak audit service task

Tambahkan unit test di application/service_test.go yang memverifikasi bahwa pengajuan cuti menjalankan pemeriksaan jadwal tim (LV-030) tanpa membatalkan pengajuan, serta mencatat trace event atau mengembalikan info rekan cuti yang tumpang tindih.

- Test memvalidasi bahwa eksekusi submit memproses pemeriksaan jadwal tim tanpa menolak pengajuan cuti
- Log jejak audit (store.Log) atau field terkait LV-030 terverifikasi

```go
func TestSubmitInspectsTeamScheduleWithoutRejecting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Sakit flu",
		LeaveType: "SAKIT",
		Documents: []string{"surat_dokter.pdf"},
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("status must remain submitted, got %v", got.Status)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithLeaveTypeAndDocs

Perbarui integration test handler HTTP untuk payload jenis cuti dan dokumen

Perbarui pengujian HTTP handler POST /api/v1/leave-requests untuk mengirimkan field leaveType dan documents sesuai perubahan alur BPMN pengajuan cuti.

- Request POST dengan field leaveType dan documents menghasilkan HTTP 201 Created dan mengembalikan response JSON yang sesuai
- Semua pengujian adapter HTTP handler lolos

```go
func TestSubmitWithLeaveTypeAndDocs(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit flu","leaveType":"SAKIT","documents":["surat_dokter.pdf"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	res := body["data"].(map[string]any)
	if res["leaveType"] != "SAKIT" {
		t.Fatalf("expected leaveType SAKIT, got %v", res["leaveType"])
	}
}
```

## S13 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui unit test form frontend dengan input jenis cuti dan berkas

Tambahkan skenario pengujian pada frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi pemilihan jenis cuti (GW-LV-JENIS) serta input upload berkas yang diperlukan (LV-011, LV-012, LV-013).

- Form submission test berhasil memverifikasi pengiriman nilai jenis cuti dan atribut dokumen ke API
- Test suite Vitest frontend lolos tanpa kegagalan

```tsx
it("submits leave type and uploaded documents", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "SAKIT");
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "SAKIT",
    startDate: "2026-11-17",
    endDate: "2026-11-19",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## Risiko

- Format pasti dan batas ukuran URL dokumen (surat dokter/keterangan/undangan) belum didefinisikan dalam BPMN.
- Nilai enum jenis cuti (misal ANNUAL, SICK, SPECIAL) belum distandarisasi secara eksplisit dalam spesifikasi BPMN.
- Format spesifik dan batasan file untuk surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) belum didefinisikan secara rinci dalam BPMN.
- Bagaimana daftar bentrok rekan kerja dari LV-030 ditampilkan ke pengguna atau manajer belum dispesifikasikan dalam BPMN.
- Format payload API untuk pengunggahan dokumen belum dispesifikasikan di BPMN: apakah dikirim multipart/form-data bersama pengajuan cuti atau diunggah terpisah sebelum submit.
- Format penyimpanan dan tipe data dokumen lampiran (apakah URL dokumen, file ID terunggah, atau path string) belum didefinisikan secara eksplisit dalam BPMN.
- BPMN tidak merinci aturan kondisional spesifik mengenai apakah setiap cabang GW-LV-JENIS mewajibkan dokumen tertentu (misal: sakit wajib surat dokter) atau bersifat opsional.
