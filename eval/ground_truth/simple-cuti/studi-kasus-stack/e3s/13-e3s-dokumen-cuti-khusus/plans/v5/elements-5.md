# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi untuk jenis cuti, lampiran dokumen, dan indeks pemeriksaan jadwal rekan tim

Menambahkan kolom `leave_type` pada tabel `leave_requests` (misal jenis cuti sakit, penting/khusus, atau tahunan sesuai kebutuhan alur percabangan). Membuat tabel `leave_attachments` untuk menyimpan referensi dokumen yang diunggah oleh karyawan (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013) dengan relasi `request_id` ke `leave_requests(id)`. Menambahkan indeks pada `leave_requests (start_date, end_date, status)` untuk mendukung pengecekan jadwal tim pada LV-030.

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dijalankan tanpa error pada schema database yang ada.
- Kolom leave_type tersedia di tabel leave_requests.
- Tabel leave_attachments terbuat dan memiliki foreign key ke tabel leave_requests.

```sql
ALTER TABLE leave_requests ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL';

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('DOCTOR_NOTE', 'STATEMENT_LETTER', 'INVITATION')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_requests_schedule ON leave_requests (start_date, end_date, status);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus tabel `leave_attachments`, indeks `idx_leave_requests_schedule`, dan menghapus kolom `leave_type` dari tabel `leave_requests` jika migrasi di-rollback.

- Migrasi rollback 000003_leave_types_and_attachments.down.sql dapat dieksekusi dengan bersih dan mengembalikan struktur tabel ke migrasi 000002.

```sql
DROP INDEX IF EXISTS idx_leave_requests_schedule;
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui penyimpanan permintaan cuti dan tambahkan query pengecekan jadwal tim (LV-030)

Perbarui fungsi `Create` di adapter Postgres untuk menyertakan `leave_type` dan penyimpanan lampiran dokumen ke tabel `leave_attachments`. Tambahkan fungsi baru `FindApprovedColleaguesLeaves(ctx context.Context, employeeID string, startDate, endDate time.Time)` untuk mengimplementasikan LV-030 ('Periksa jadwal tim') yang membaca pengajuan rekan kerja di departemen/tim dengan status 'APPROVED' pada rentang tanggal bertabrakan.

- Fungsi Create menyimpan field leave_type baru.
- Fungsi FindApprovedColleaguesLeaves mengembalikan daftar permohonan rekan kerja yang statusnya APPROVED pada rentang tanggal overlap.
- Pemohon sendiri tidak masuk ke dalam hasil pencarian rekan kerja (r.employee_id <> excludeEmpID).

```go
func (s Store) FindApprovedColleaguesLeaves(ctx context.Context, excludeEmpID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT `+selectRequest+`
WHERE r.employee_id <> $1 AND r.status = 'APPROVED'
  AND r.start_date <= $3 AND r.end_date >= $2`, excludeEmpID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved colleagues leaves: %w", err)
	}
	defer rows.Close()
	// Scan dan return list LeaveRequest...
	return nil, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain dengan jenis cuti, lampiran, dan konstanta trace BPMN baru

Tambahkan tipe `LeaveType` (ANNUAL, SICK, SPECIAL, dsb.) dan `AttachmentDocType` ('DOCTOR_NOTE', 'STATEMENT_LETTER', 'INVITATION') beserta entitas `Attachment` pada struct `LeaveRequest`. Tambahkan konstanta trace elemen BPMN baru (`TraceCheckSchedule = "LV-030"`, `TraceDoctorNote = "LV-011"`, `TraceStatementLetter = "LV-012"`, `TraceInvitation = "LV-013"`). Perbarui `NewRequest` agar menerima parameter `leaveType` dan validasi dokumen sesuai jenis cuti.

- Struct LeaveRequest memiliki field LeaveType string dan Attachments []Attachment
- Konstanta TraceCheckSchedule bernilai 'LV-030'
- Konstanta jenis lampiran DOCTOR_NOTE, STATEMENT_LETTER, dan INVITATION terdefinisi di package domain

```go
type DocType string

const (
	DocTypeDoctorNote      DocType = "DOCTOR_NOTE"
	DocTypeStatementLetter DocType = "STATEMENT_LETTER"
	DocTypeInvitation      DocType = "INVITATION"
)

type Attachment struct {
	ID       int64   `json:"id"`
	DocType  DocType `json:"doc_type"`
	FilePath string  `json:"file_path"`
}

const TraceCheckSchedule = "LV-030"
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan implementasikan logika periksa jadwal tim pada usecase

Perbarui interface `Store` di application layer agar memiliki metode `FindApprovedColleaguesLeaves(ctx context.Context, excludeEmpID string, start, end time.Time) ([]domain.LeaveRequest, error)`. Perbarui struct `SubmitInput` untuk menerima `LeaveType` dan daftar `Attachments` (berisi doc_type dan file_path). Tambahkan metode usecase `CheckTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error)` untuk menjalankan task LV-030 tanpa membatalkan/menolak pengajuan.

- Interface Store menyertakan FindApprovedColleaguesLeaves
- SubmitInput mendukung field LeaveType dan Attachments
- Fungsi CheckTeamSchedule memanggil FindApprovedColleaguesLeaves dan mengembalikan daftar rekan kerja tanpa menolak pengajuan

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	Reason      string              `json:"reason"`
	LeaveType   string              `json:"leave_type"`
	Attachments []domain.Attachment `json:"attachments"`
}

func (s Service) CheckTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.FindApprovedColleaguesLeaves(ctx, actorID, start, end)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan rute dan handler HTTP untuk pengecekan jadwal tim LV-030

Tambahkan handler endpoint `GET /leaves/team-schedule` (atau query params `start_date` dan `end_date`) yang membaca ID aktor dari konteks dan memanggil `Service.CheckTeamSchedule`. Pastikan format respons mengembalikan daftar cuti rekan yang disetujui. Sesuaikan `submit` handler agar menerima `leave_type` dan `attachments` sesuai perbaruan `SubmitInput`.

- Endpoint GET /leaves/team-schedule mengembalikan status 200 OK beserta data array cuti rekan yang beririsan
- Parameter tanggal yang tidak valid menghasilkan HTTP 400 BAD_REQUEST
- Endpoint POST pengajuan cuti berhasil menerima leave_type dan data lampiran

```go
func (h Handler) checkTeamSchedule(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	start, err1 := time.Parse(time.DateOnly, q.Get("start_date"))
	end, err2 := time.Parse(time.DateOnly, q.Get("end_date"))
	if err1 != nil || err2 != nil {
		respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", "Format tanggal tidak valid."})
		return
	}
	leaves, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": leaves})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · checkTeamSchedule

Tambahkan fungsi client API untuk memeriksa jadwal tim dan mengirim lampiran

Perbarui payload pengajuan cuti pada `submitLeaveRequest` di `frontend/lib/api.ts` agar mendukung properti `leave_type` dan `attachments`. Tambahkan fungsi `checkTeamSchedule(startDate: string, endDate: string)` untuk memanggil endpoint `GET /leaves/team-schedule?start_date=...&end_date=...`.

- Fungsi checkTeamSchedule melakukan request HTTP GET dengan query start_date dan end_date
- Payload submitLeaveRequest menyertakan leave_type dan attachments array

```tsx
export interface AttachmentInput {
  doc_type: 'DOCTOR_NOTE' | 'STATEMENT_LETTER' | 'INVITATION';
  file_path: string;
}

export async function checkTeamSchedule(startDate: string, endDate: string): Promise<LeaveRequest[]> {
  const res = await fetch(`/api/leaves/team-schedule?start_date=${startDate}&end_date=${endDate}`);
  if (!res.ok) throw new Error('Gagal memeriksa jadwal tim');
  const json = await res.json();
  return json.data;
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk pilihan jenis cuti, unggahan dokumen, dan panel jadwal rekan tim

Menambahkan kelas CSS pendukung untuk formulir pengajuan cuti yang diperluas: `.leave-form__field` untuk grup input, `.leave-attachments` dan `.leave-attachment-field` untuk bagian unggah dokumen persyaratan (LV-011, LV-012, LV-013), serta `.leave-schedule-notice` dan `.leave-schedule-list` untuk menampilkan informasi rekan kerja yang cutinya sudah disetujui (LV-030).

- Tersedia kelas styling `.leave-schedule-notice`, `.leave-schedule-list`, dan `.leave-attachments` di `leave.css`.
- Komponen formulir pengajuan menampilkan jadwal tim dan input file dengan rapi tanpa merusak tata letak yang sudah ada.

```css
.leave-schedule-notice {
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  padding: 10px 12px;
  border-radius: var(--radius);
  font-size: 0.875rem;
}
.leave-schedule-notice h3 {
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink);
}
.leave-schedule-list {
  margin: 0;
  padding-left: 18px;
  color: var(--color-ink-muted);
}
.leave-attachments {
  display: grid;
  gap: 10px;
  margin-top: 4px;
}
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · LEAVE_TYPE_LABEL

Definisikan pemetaan label dan konstanta untuk jenis cuti dan tipe dokumen lampiran

Menambahkan tipe `LeaveType` dan `AttachmentDocType` serta kamus label multibahasa/Indonesia seperti `LEAVE_TYPE_LABEL` ('ANNUAL': 'Cuti Tahunan', 'SICK': 'Cuti Sakit', 'SPECIAL': 'Cuti Penting/Khusus') dan `DOC_TYPE_LABEL` ('DOCTOR_NOTE': 'Surat Dokter', 'STATEMENT_LETTER': 'Surat Keterangan', 'INVITATION': 'Undangan Acara') untuk digunakan pada komponen form dan daftar.

- Modul mengekspor konstanta label jenis cuti dan tipe lampiran.
- Setiap opsi dapat digunakan langsung oleh formulir pengajuan cuti.

```ts
export const LEAVE_TYPE_LABEL: Record<string, string> = {
  ANNUAL: "Cuti Tahunan",
  SICK: "Cuti Sakit",
  SPECIAL: "Cuti Khusus / Penting",
};

export const DOC_TYPE_LABEL: Record<string, string> = {
  DOCTOR_NOTE: "Surat Dokter (LV-011)",
  STATEMENT_LETTER: "Surat Keterangan (LV-012)",
  INVITATION: "Undangan Acara (LV-013)",
};
```

## S10 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan dengan pilihan jenis cuti, periksa jadwal rekan tim, dan unggah dokumen

Modifikasi `LeaveRequestForm` untuk menambahkan kontrol dropdown pemilihan jenis cuti (`ANNUAL`, `SICK`, `SPECIAL`) sesuai GW-LV-JENIS. Ketika rentang tanggal terisi, picu pemanggilan `checkTeamSchedule` untuk menampilkan daftar rekan kerja yang cutinya sudah disetujui (LV-030). Tambahkan input file dinamis yang meminta surat dokter untuk cuti sakit (LV-011), surat keterangan (LV-012), atau undangan acara untuk cuti khusus (LV-013). Sertakan nilai jenis cuti dan berkas lampiran saat memanggil `submitLeaveRequest`.

- Formulir menampilkan input seleksi jenis cuti.
- Saat tanggal dipilih, sistem memanggil `checkTeamSchedule` dan menampilkan rekan yang sudah disetujui tanpa mengunci pengajuan jika ada jadwal bertabrakan.
- Formulir mewajibkan/menyediakan masukan unggahan berkas sesuai jenis cuti (surat dokter untuk sakit, surat keterangan / undangan untuk cuti khusus).
- `submitLeaveRequest` menerima objek yang berisi `leave_type` dan `attachments`.

```tsx
  const [leaveType, setLeaveType] = useState("ANNUAL");
  const [colleagues, setColleagues] = useState<LeaveRequest[]>([]);
  const [attachments, setAttachments] = useState<AttachmentInput[]>([]);

  useEffect(() => {
    if (startDate && endDate && endDate >= startDate) {
      checkTeamSchedule(startDate, endDate)
        .then(setColleagues)
        .catch(() => setColleagues([]));
    }
  }, [startDate, endDate]);

  // Di dalam JSX setelah pemilihan tanggal:
  {colleagues.length > 0 && (
    <div className="leave-schedule-notice">
      <h3>Rekan kerja yang sedang cuti di periode ini (LV-030):</h3>
      <ul className="leave-schedule-list">
        {colleagues.map((c) => (
          <li key={c.id}>{c.employeeName} ({c.startDate} s/d {c.endDate})</li>
        ))}
      </ul>
    </div>
  )}
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Implementasikan metode FindApprovedColleaguesLeaves pada test double Store

Perbarui mock Store di paket leavetest agar mengimplementasikan metode `FindApprovedColleaguesLeaves(ctx context.Context, excludeEmpID string, start, end time.Time) ([]domain.LeaveRequest, error)` dari interface `Store` yang baru. Metode ini memfilter `Saved` untuk mencari cuti dengan status `StatusApproved`, bukan milik `excludeEmpID`, dan tanggal yang beririsan dengan `start` dan `end`.

- Metode FindApprovedColleaguesLeaves tersedia pada leavetest.Store dan memenuhi signature interface Store di application layer
- Mengembalikan hanya pengajuan berstatus APPROVED milik karyawan lain yang rentang tanggalnya bertabrakan
- Semua tes yang menggunakan leavetest.Store dapat dikompilasi tanpa error ketidaksesuaian antarmuka

```go
func (s *Store) FindApprovedColleaguesLeaves(_ context.Context, excludeEmpID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.EmployeeID != excludeEmpID && r.Status == domain.StatusApproved && !r.StartDate.After(end) && !r.EndDate.Before(start) {
			out = append(out, r)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out, nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndAttachments

Tambahkan unit test domain untuk pembuatan permohonan dengan jenis cuti dan lampiran

Perbarui unit test domain di `leave_request_test.go` untuk memverifikasi pembuatan permohonan cuti dengan jenis cuti (`ANNUAL`, `SICK`, `SPECIAL`) dan lampiran dokumen (LV-011 surat dokter, LV-012 surat keterangan, LV-013 undangan acara). Pastikan validasi bahwa tipe dokumen sesuai aturan dan pengajuan cuti sakit/khusus dapat menampung lampiran.

- Pengujian berhasil memvalidasi struct domain LeaveRequest dengan LeaveType dan lampiran dokumen
- Semua tes domain lulus dengan `go test ./backend/internal/leave/domain/...`

```go
func TestNewRequestWithLeaveTypeAndAttachments(t *testing.T) {
	docs := []domain.Attachment{
		{DocType: domain.DocTypeDoctorNote, FilePath: "/uploads/med.pdf"},
	}
	got, err := domain.NewRequestWithDetails(rina, day(17), day(19), "Sakit flu", now, domain.LeaveTypeSick, docs)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != domain.LeaveTypeSick || len(got.Attachments) != 1 || got.Attachments[0].DocType != domain.DocTypeDoctorNote {
		t.Fatalf("unexpected leave details: %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestCheckTeamSchedule

Tambahkan unit test service untuk pemeriksaan jadwal tim (LV-030)

Tambahkan fungsi uji `TestCheckTeamSchedule` di `service_test.go` untuk menguji pemanggilan `Service.CheckTeamSchedule(ctx, actorID, start, end)`. Pastikan fungsi mengembalikan pengajuan rekan yang cutinya sudah berstatus APPROVED tanpa mengubah status pengajuan karyawan saat ini atau menolak pengajuan. Sesuaikan juga pemanggilan `SubmitInput` pada `TestSubmitStoresTheRequestWithItsTrace` dan `TestSubmitRejectsBadDates` agar kompatibel dengan field baru.

- TestCheckTeamScheduleReturnsApprovedColleagues memastikan rekan dengan cuti APPROVED pada tanggal bertabrakan ditemukan
- Pengajuan milik aktor pemohon sendiri diabaikan dari hasil pengecekan jadwal tim
- Semua tes service lulus via `go test ./backend/internal/leave/application/...`

```go
func TestCheckTeamScheduleReturnsApprovedColleagues(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	start := time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC)
	end := time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC)

	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: start, EndDate: end, Status: domain.StatusApproved,
	}

	colleagues, err := svc.CheckTeamSchedule(context.Background(), "e-rina", start, end)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(colleagues) != 1 || colleagues[0].EmployeeID != "e-dimas" {
		t.Fatalf("want Dimas leave, got %+v", colleagues)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestCheckTeamScheduleEndpoint

Tambahkan integration test HTTP untuk endpoint jadwal tim dan pengajuan dengan lampiran

Tambahkan test case `TestCheckTeamScheduleEndpoint` untuk memverifikasi endpoint `GET /leaves/team-schedule?start_date=2026-11-17&end_date=2026-11-19` mengembalikan kode status 200 beserta daftar cuti rekan yang disetujui. Perbarui `valid` request body dalam test pengajuan agar menyertakan `leave_type` dan array `attachments` yang valid.

- Endpoint GET /api/v1/leaves/team-schedule mengembalikan status 200 dan array data cuti rekan tim
- Pengujian handler HTTP lulus saat dijalankan dengan `go test ./backend/internal/leave/adapter/http/...`

```go
func TestCheckTeamScheduleEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
		Status:    domain.StatusApproved,
	}
	h := server(store)

	code, body := call(t, h, "GET", "/api/v1/leaves/team-schedule?start_date=2026-11-17&end_date=2026-11-19", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("schedule: %d %v", code, body)
	}
	data, ok := body["data"].([]any)
	if !ok || len(data) != 1 {
		t.Fatalf("want 1 colleague leave, got %v", body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk jenis cuti, cek jadwal rekan tim, dan unggah dokumen

Perbarui test suite `LeaveRequestForm` di Vitest untuk: (1) Menguji pemilihan jenis cuti (GW-LV-JENIS), (2) Memverifikasi pemanggilan otomatis `checkTeamSchedule` saat tanggal terisi dan menampilkan peringatan jadwal rekan jika ada (LV-030), dan (3) Memverifikasi pengiriman dokumen lampiran (surat dokter LV-011, surat keterangan LV-012, undangan LV-013) bersama pengajuan cuti.

- checkTeamSchedule terpanggil secara otomatis setelah tanggal mulai dan selesai dipilih
- Nama rekan tim yang cutinya sudah disetujui muncul di layar formulir jika ada tabrakan jadwal
- Formulir menyertakan data jenis cuti dan lampiran saat memanggil api.submitLeaveRequest
- Semua pengujian Vitest di frontend/features/leave lulus

```tsx
it("fetches team schedule on date change and submits leave type", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const checkSched = vi.spyOn(api, "checkTeamSchedule").mockResolvedValue([
    { id: "r0", employeeName: "Dimas", startDate: "2026-11-17", endDate: "2026-11-18" } as any,
  ]);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-17", "2026-11-19", "Acara nikah");

  expect(checkSched).toHaveBeenCalledWith("2026-11-17", "2026-11-19");
  expect(await screen.findByText(/Dimas/)).toBeInTheDocument();
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-19",
  }));
});
```

## Risiko

- BPMN tidak menjelaskan kriteria pengelompokan rekan satu tim (apakah seluruh employee selain pemohon dianggap rekan satu tim, atau diperlukan struktur divisi/departemen di tabel employees).
- BPMN tidak mendefinisikan batasan ukuran atau format file dokumen untuk user task LV-011, LV-012, dan LV-013, sehingga saat ini hanya menyimpan metadata path/referensi berkas.
- BPMN tidak mendefinisikan apakah jenis cuti tertentu mewajibkan minimal satu jenis dokumen lampiran secara kaku sebelum pengajuan dapat dikirimkan.
- Format penyimpanan berkas unggahan: frontend mensimulasikan file path atau memerlukan endpoint multipart terpisah untuk mengunggah biner sebelum mengirim metadata dokumen.
- BPMN tidak mendefinisikan batasan apakah pengajuan cuti boleh dilanjutkan jika seluruh anggota tim mengambil cuti di tanggal yang sama (catatan LV-030 hanya menyebutkan 'Tidak menolak pengajuan').
- BPMN tidak mendefinisikan aturan spesifik apakah pengajuan harus dicegah jika seluruh anggota tim mengambil cuti pada tanggal yang sama, atau hanya sebatas informasi visual sesuai catatan LV-030.
- BPMN tidak merinci format file yang diizinkan (misal PDF atau gambar) atau ukuran file maksimum untuk dokumen pada LV-011, LV-012, dan LV-013.
