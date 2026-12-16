# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom `leave_type` pada tabel `leave_requests` dan membuat tabel `leave_attachments` untuk menampung dokumen bukti seperti surat dokter (LV-011), surat keterangan (LV-012), atau undangan acara (LV-013).

- Kolom leave_type berhasil ditambahkan ke tabel leave_requests.
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests dan batasan doc_type yang valid.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL';

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('DOCTOR_NOTE', 'STATEMENT_LETTER', 'INVITATION')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus tabel `leave_attachments` dan menghapus kolom `leave_type` dari `leave_requests` saat migrasi di-rollback.

- Migrasi rollback menghapus tabel leave_attachments dan kolom leave_type tanpa galat.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui Store.Create untuk menyimpan jenis cuti dan lampiran

Memperbarui kueri insert pada Store.Create untuk menyertakan `leave_type` dan menyimpan baris lampiran (jika ada) ke `leave_attachments` dalam satu transaksi yang sama.

- Create menyimpan leave_type ke tabel leave_requests.
- Create menyimpan daftar lampiran ke tabel leave_attachments dalam transaksi yang sama.

```go
// In Create method within store.go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
	req.EmployeeID, req.LeaveType, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
).Scan(&created.ID); err != nil {
	return err
}
for _, att := range req.Attachments {
	if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path, created_at)
VALUES ($1, $2, $3, $4)`,
		created.ID, att.DocType, att.FilePath, att.CreatedAt); err != nil {
		return err
	}
}
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.FindApprovedOverlapping

Tambah fungsi kueri jadwal cuti rekan tim yang bentrok

Menambahkan metode `FindApprovedOverlapping` pada `Store` untuk mengimplementasikan serviceTask LV-030 ("Periksa jadwal tim") yang mencari rekan kerja dengan cuti berstatus 'APPROVED' pada rentang tanggal yang bersinggungan.

- Metode FindApprovedOverlapping mengembalikan daftar cuti berstatus APPROVED selain milik pemohon yang tanggalnya beririsan dengan rentang start_date dan end_date.
- Tidak menyaring status selain APPROVED.

```go
func (s Store) FindApprovedOverlapping(ctx context.Context, excludeEmployeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
WHERE r.status = 'APPROVED'
  AND r.employee_id <> $1
  AND r.start_date <= $3
  AND r.end_date >= $2`,
		excludeEmployeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved overlapping: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate,
			&req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt); err != nil {
			return nil, err
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tipe dokumen cuti

Menambahkan tipe dan konstanta untuk LeaveType (ANNUAL, SICK, SPECIAL) dan AttachmentDocType (DOCTOR_NOTE, STATEMENT_LETTER, INVITATION). Menambahkan struct Attachment serta memperbarui struct LeaveRequest dengan field LeaveType dan Attachments. Menambahkan konstanta trace BPMN TraceCheckSchedule = "LV-030" dan memperbarui fungsi domain NewRequest untuk memvalidasi LeaveType dan kelengkapan dokumen pendukung berdasarkan jenis cuti sesuai task BPMN (LV-011, LV-012, LV-013).

- LeaveRequest memiliki field LeaveType dan Attachments
- Tipe dokumen DOCTOR_NOTE, STATEMENT_LETTER, dan INVITATION terdefinisi sebagai konstanta bertipe aman
- TraceCheckSchedule bernilai 'LV-030' terdefinisi

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "ANNUAL"
	LeaveTypeSick    LeaveType = "SICK"
	LeaveTypeSpecial LeaveType = "SPECIAL"
)

type AttachmentDocType string

const (
	DocDoctorNote       AttachmentDocType = "DOCTOR_NOTE"
	DocStatementLetter  AttachmentDocType = "STATEMENT_LETTER"
	DocInvitation       AttachmentDocType = "INVITATION"
)

const TraceCheckSchedule = "LV-030"

type Attachment struct {
	DocType   AttachmentDocType `json:"doc_type"`
	FilePath  string            `json:"file_path"`
	CreatedAt time.Time         `json:"created_at"`
}

// Update LeaveRequest struct to include LeaveType and Attachments
// type LeaveRequest struct { ... LeaveType LeaveType; Attachments []Attachment ... }
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Submit dan tambahkan logika pemeriksaan jadwal tim di application layer

Memperbarui struct SubmitInput agar memuat LeaveType dan Attachments. Mengupdate method Submit pada Service untuk memetakan input jenis cuti dan lampiran ke entity domain. Menambahkan method CheckTeamSchedule(ctx context.Context, actorID string, start, end string) ([]domain.LeaveRequest, error) yang memanggil s.Store.FindApprovedOverlapping sesuai implementasi serviceTask LV-030 ('Periksa jadwal tim').

- SubmitInput menerima field LeaveType dan daftar Attachments
- Service.CheckTeamSchedule berhasil mengembalikan daftar cuti rekan yang bentrok menggunakan s.Store.FindApprovedOverlapping
- Format tanggal yang salah mengembalikan ErrBadDate

```go
type SubmitAttachmentInput struct {
	DocType  domain.AttachmentDocType `json:"doc_type"`
	FilePath string                   `json:"file_path"`
}

type SubmitInput struct {
	StartDate   string                  `json:"start_date"`
	EndDate     string                  `json:"end_date"`
	Reason      string                  `json:"reason"`
	LeaveType   domain.LeaveType        `json:"leave_type"`
	Attachments []SubmitAttachmentInput `json:"attachments"`
}

func (s Service) CheckTeamSchedule(ctx context.Context, actorID string, startDate, endDate string) ([]domain.LeaveRequest, error) {
	start, err1 := time.Parse(time.DateOnly, startDate)
	end, err2 := time.Parse(time.DateOnly, endDate)
	if err1 != nil || err2 != nil {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedOverlapping(ctx, actorID, start, end)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP periksa jadwal tim dan daftarkan rute baru

Menambahkan method handler `checkSchedule(w http.ResponseWriter, r *http.Request)` pada Handler untuk menangani permintaan GET `/api/leaves/team-schedule?start_date=...&end_date=...`. Handler membaca query parameter start_date dan end_date, memanggil `s.Service.CheckTeamSchedule`, dan mengembalikan data dalam format JSON respond(w, http.StatusOK, map[string]any{"data": items}). Mendaftarkan endpoint ini pada fungsi Register/Router handler.

- GET /api/leaves/team-schedule mengembalikan status 200 dan daftar rekan tim yang cuti
- Jika parameter tanggal kosong, mengembalikan status 400 BAD_REQUEST
- Menggunakan helper fail dan respond standar yang sudah ada

```go
func (h Handler) checkSchedule(w http.ResponseWriter, r *http.Request) {
	start := r.URL.Query().Get("start_date")
	end := r.URL.Query().Get("end_date")
	if start == "" || end == "" {
		respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", "start_date dan end_date wajib diisi."})
		return
	}
	overlapping, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": overlapping})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · checkTeamSchedule

Perbarui API client frontend untuk pengajuan cuti dan pemeriksaan jadwal tim

Memperbarui tipe `SubmitLeaveInput` dengan field opsional/wajib `leave_type` dan `attachments`. Menambahkan fungsi client `checkTeamSchedule(startDate: string, endDate: string)` untuk memanggil endpoint GET `/api/leaves/team-schedule`.

- Fungsi checkTeamSchedule tersedia dan mengembalikan Promise berisikan array LeaveRequest
- Payload submit leave mendukung tipe cuti dan daftar lampiran

```tsx
export interface LeaveAttachmentInput {
  doc_type: 'DOCTOR_NOTE' | 'STATEMENT_LETTER' | 'INVITATION';
  file_path: string;
}

export interface SubmitLeavePayload {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: 'ANNUAL' | 'SICK' | 'SPECIAL';
  attachments?: LeaveAttachmentInput[];
}

export async function checkTeamSchedule(startDate: string, endDate: string): Promise<LeaveRequest[]> {
  const res = await fetch(`/api/leaves/team-schedule?start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`);
  if (!res.ok) throw new Error('Gagal memeriksa jadwal tim');
  const json = await res.json();
  return json.data;
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS untuk pemilih jenis cuti, unggahan dokumen, dan panel jadwal tim

Menambahkan styling CSS pada leave.css untuk mendukung gateway jenis cuti (GW-LV-JENIS), area upload dokumen (LV-011 dokter, LV-012 surat keterangan, LV-013 undangan acara), dan tampilan daftar jadwal tim yang bentrok (LV-030). Kelas baru meliputi .leave-attachments, .leave-team-schedule, .leave-team-schedule__item, dan badge info pengingat.

- Class CSS .leave-team-schedule dan .leave-attachments terdefinisi di leave.css
- Tampilan form input dokumen dan daftar bentrok jadwal tim tampil rapi dan responsif

```css
.leave-team-schedule {
  background: #fbf8f0;
  border: 1px solid var(--color-pending);
  border-radius: var(--radius);
  padding: 12px;
  font-size: 0.875rem;
  display: grid;
  gap: 8px;
}
.leave-team-schedule__title {
  font-weight: 600;
  color: var(--color-pending);
  margin: 0;
}
.leave-team-schedule__list {
  margin: 0;
  padding-left: 20px;
}
.leave-attachments {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: #fcfcfc;
  border: 1px dashed var(--color-line);
  border-radius: 6px;
}
```

## S10 [ui] MODIFY frontend/features/leave/status.ts · LEAVE_TYPE_LABEL

Definisikan konstanta label untuk jenis cuti dan dokumen lampiran

Menambahkan peta label berbahasa Indonesia untuk jenis cuti (ANNUAL -> Cuti Tahunan, SICK -> Cuti Sakit, SPECIAL -> Cuti Khusus/Penting) dan jenis dokumen lampiran (DOCTOR_NOTE -> Surat Dokter, STATEMENT_LETTER -> Surat Keterangan, INVITATION -> Undangan Acara) untuk digunakan pada form dan list.

- LEAVE_TYPE_LABEL dan DOC_TYPE_LABEL diekspor dari status.ts
- Setiap enum jenis cuti dan lampiran memiliki label Bahasa Indonesia yang sesuai

```typescript
export const LEAVE_TYPE_LABEL = {
  ANNUAL: "Cuti Tahunan",
  SICK: "Cuti Sakit",
  SPECIAL: "Cuti Khusus",
} as const;

export const DOC_TYPE_LABEL = {
  DOCTOR_NOTE: "Surat Dokter (LV-011)",
  STATEMENT_LETTER: "Surat Keterangan (LV-012)",
  INVITATION: "Undangan Acara (LV-013)",
} as const;
```

## S11 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui LeaveRequestForm dengan pemilihan jenis cuti, upload dokumen, dan preview jadwal rekan tim

Memperbarui komponen formulir pengajuan cuti:
1. Tambahkan state `leaveType` ('ANNUAL' | 'SICK' | 'SPECIAL') (GW-LV-JENIS).
2. Saat `startDate` dan `endDate` terisi secara valid, jalankan serviceTask LV-030 dengan memanggil `checkTeamSchedule(startDate, endDate)` dan tampilkan daftar rekan tim yang sedang cuti pada tanggal tersebut (catatan BPMN: tidak menolak pengajuan, hanya menampilkan).
3. Tampilkan input dokumen lampiran (LV-011, LV-012, LV-013) sesuai jenis cuti atau pilihan inklusif pengguna (GW-LV-DOK-SPLIT / GW-LV-DOK-JOIN):
   - Untuk SICK: sediakan input surat dokter (LV-011).
   - Untuk SPECIAL: sediakan input surat keterangan (LV-012) atau undangan acara (LV-013).
4. Sertakan `leave_type` dan `attachments` pada payload `submitLeaveRequest`.

- Pemilihan jenis cuti (ANNUAL, SICK, SPECIAL) tersedia dan terkirim saat submit
- Jadwal rekan tim yang overlap ditampilkan secara non-blocking saat tanggal dipilih (LV-030)
- Input lampiran dokumen muncul sesuai jenis cuti (LV-011 / LV-012 / LV-013)

```tsx
  const [leaveType, setLeaveType] = useState<'ANNUAL' | 'SICK' | 'SPECIAL'>('ANNUAL');
  const [teamSchedule, setTeamSchedule] = useState<LeaveRequest[]>([]);
  const [docPath, setDocPath] = useState('');

  useEffect(() => {
    if (startDate && endDate && endDate >= startDate) {
      checkTeamSchedule(startDate, endDate)
        .then(setTeamSchedule)
        .catch(() => setTeamSchedule([]));
    }
  }, [startDate, endDate]);

  // Di dalam JSX sebelum submit button:
  {teamSchedule.length > 0 && (
    <div className="leave-team-schedule" role="status">
      <p className="leave-team-schedule__title">Jadwal Rekan Tim (LV-030):</p>
      <ul className="leave-team-schedule__list">
        {teamSchedule.map((t) => (
          <li key={t.id}>{t.employeeName} ({t.startDate} s.d. {t.endDate})</li>
        ))}
      </ul>
    </div>
  )}
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
      <option value="ANNUAL">Cuti Tahunan</option>
      <option value="SICK">Cuti Sakit</option>
      <option value="SPECIAL">Cuti Khusus</option>
    </select>
  </label>
```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan jenis cuti pada tabel daftar permohonan cuti

Menambahkan kolom 'Jenis' pada tabel riwayat permohonan cuti (`LeaveList`) untuk menampilkan jenis cuti (Cuti Tahunan, Cuti Sakit, Cuti Khusus) menggunakan label dari status.ts.

- Kolom 'Jenis' muncul di header tabel dan menampilkan jenis cuti setiap baris permohonan

```tsx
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
// ... di dalam map tbody:
<tr key={r.id}>
  {showEmployee && <td>{r.employeeName}</td>}
  <td>{LEAVE_TYPE_LABEL[r.leaveType as keyof typeof LEAVE_TYPE_LABEL] ?? r.leaveType ?? "Tahunan"}</td>
  <td>{formatRange(r.startDate, r.endDate)}</td>
  <td>{r.days}</td>
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · FindApprovedOverlapping

Tambahkan mock FindApprovedOverlapping pada leavetest.Store

Menambahkan metode `FindApprovedOverlapping(ctx context.Context, excludeEmployeeID string, start, end time.Time) ([]domain.LeaveRequest, error)` pada stub in-memory `leavetest.Store`. Metode ini menyaring cuti tersimpan di `s.Saved` yang memiliki status `StatusApproved`, bukan milik `excludeEmployeeID`, dan rentang tanggalnya bertumpukan dengan parameter `start` dan `end` (yaitu `r.StartDate <= end && r.EndDate >= start`).

- Metode `FindApprovedOverlapping` tersedia pada `*leavetest.Store`.
- Mengembalikan daftar permohonan cuti APPROVED milik rekan kerja yang rentang tanggalnya beririsan.
- Tidak mengembalikan permohonan milik `excludeEmployeeID` atau permohonan yang belum APPROVED.

```go
func (s *Store) FindApprovedOverlapping(_ context.Context, excludeEmployeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && r.EmployeeID != excludeEmployeeID && !r.StartDate.After(end) && !r.EndDate.Before(start) {
			out = append(out, r)
		}
	}
	return out, nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithLeaveTypeAndAttachments

Uji validasi pembuatan LeaveRequest dengan jenis cuti dan lampiran dokumen

Menambahkan unit test di `leave_request_test.go` untuk menguji penetapan `LeaveType` (ANNUAL, SICK, SPECIAL) dan lampiran dokumen pendukung (DOCTOR_NOTE, STATEMENT_LETTER, INVITATION) sesuai task BPMN (GW-LV-JENIS, LV-011, LV-012, LV-013). Memverifikasi pembuatan entitas sukses dengan lampiran valid dan memverifikasi error ketika jenis cuti tidak sesuai atau dokumen wajib tidak terpenuhi jika aturan validasi menuntutnya.

- Test memastikan `LeaveRequest` menyimpan `LeaveType` dan daftar `Attachments` dengan benar.
- Test memvalidasi penanganan jenis cuti 'ANNUAL', 'SICK', dan 'SPECIAL'.
- `go test ./backend/internal/leave/domain/...` berjalan sukses.

```go
func TestNewRequestWithLeaveTypeAndAttachments(t *testing.T) {
	att := []domain.Attachment{{
		DocType:   domain.DocDoctorNote,
		FilePath:  "/uploads/surat-dokter.pdf",
		CreatedAt: now,
	}}
	got, err := domain.NewRequestWithDetails(rina, day(17), day(19), "Sakit flu", domain.LeaveTypeSick, att, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != domain.LeaveTypeSick || len(got.Attachments) != 1 {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestCheckTeamSchedule

Uji fungsionalitas Service.CheckTeamSchedule dan Submit dengan jenis cuti

Menambahkan pengujian pada `service_test.go`: 1) `TestCheckTeamSchedule` yang memverifikasi bahwa `Service.CheckTeamSchedule` memanggil store dengan parsing tanggal yang benar dan mengembalikan cuti rekan kerja yang bentrok tanpa menolak pengajuan (LV-030). 2) `TestCheckTeamScheduleRejectsBadDates` saat parameter tanggal tidak valid. 3) Memperbarui pemanggilan submit untuk mencakup `LeaveType` dan `Attachments` pada payload `SubmitInput`.

- `CheckTeamSchedule` mengembalikan daftar cuti rekan yang disetujui pada rentang waktu yang sama.
- `CheckTeamSchedule` mengembalikan `ErrBadDate` jika format tanggal salah.
- Semua test di `application` lulus pengujian.

```go
func TestCheckTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
	}
	svc := service(store)
	got, err := svc.CheckTeamSchedule(context.Background(), "e-rina", "2026-11-17", "2026-11-19")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(got) != 1 || got[0].ID != "r0" {
		t.Fatalf("want [r0], got %+v", got)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestCheckTeamScheduleEndpoint

Uji endpoint GET /api/leaves/team-schedule pada HTTP handler

Menambahkan test case `TestCheckTeamScheduleEndpoint` di `handler_test.go` untuk memverifikasi endpoint HTTP pemeriksaan jadwal tim: 1) Berhasil mengembalikan status 200 dan daftar rekan kerja yang bertabrakan saat parameter `start_date` dan `end_date` valid. 2) Mengembalikan status 400 Bad Request jika query parameter `start_date` atau `end_date` kosong.

- Request GET dengan tanggal valid mengembalikan HTTP 200 beserta payload JSON `{ "data": [...] }`.
- Request GET tanpa parameter tanggal mengembalikan HTTP 400.
- Semua test pada `handler_test.go` berjalan sukses.

```go
func TestCheckTeamScheduleEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
	}
	h := server(store)
	code, body := call(t, h, "GET", "/api/leaves/team-schedule?start_date=2026-11-17&end_date=2026-11-19", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d: %v", code, body)
	}
	data := body["data"].([]any)
	if len(data) != 1 {
		t.Fatalf("want 1 item, got %d", len(data))
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Uji form pengajuan cuti dengan jenis cuti, unggah dokumen, dan periksa jadwal tim

Memperbarui unit test pada `leave-request-form.test.tsx` untuk: 1) Memverifikasi pemanggilan `checkTeamSchedule` saat rentang tanggal diisi, dan memastikan komponen menampilkan rekan yang cuti (LV-030). 2) Memverifikasi pemilihan jenis cuti (GW-LV-JENIS) seperti Cuti Sakit atau Cuti Khusus dan pengisian lampiran dokumen (LV-011, LV-012, LV-013). 3) Memverifikasi payload `submitLeaveRequest` mengirimkan `leave_type` dan `attachments` yang sesuai.

- Pengujian memastikan `checkTeamSchedule` terpanggil ketika `startDate` dan `endDate` terisi.
- Komponen menampilkan peringatan jadwal rekan tim yang bertabrakan tanpa menghalangi pengajuan tombol Ajukan.
- Payload pengiriman mencakup `leave_type` dan `attachments`.
- Seluruh test suite frontend vitest lolos tanpa error.

```tsx
it("checks team schedule and submits leave type with attachments", async () => {
  const checkSchedule = vi.spyOn(api, "checkTeamSchedule").mockResolvedValue([
    { id: "r2", employeeName: "Dimas", startDate: "2026-11-17", endDate: "2026-11-19" } as any,
  ]);
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as any);
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  expect(checkSchedule).toHaveBeenCalledWith("2026-11-17", "2026-11-19");
  expect(await screen.findByText(/Jadwal Rekan Tim/i)).toBeInTheDocument();

  await user.selectOptions(screen.getByLabelText(/Jenis Cuti/i), "SICK");
  await user.type(screen.getByLabelText("Alasan"), "Demam berdarah");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leave_type: "SICK",
    reason: "Demam berdarah",
  }));
});
```

## Risiko

- BPMN tidak mendefinisikan batasan apakah satu karyawan dapat berada dalam unit kerja/tim tertentu saat memeriksa jadwal tim (LV-030); saat ini query memeriksa seluruh karyawan lain tanpa filter departemen.
- Format penyimpanan fisik file upload dan mekanisme upload file dokumen (apakah multipart/form-data langsung ke backend atau upload terpisah ke object storage yang mengembalikan path/URL) belum didefinisikan secara eksplisit di BPMN.
- BPMN belum menspesifikasikan aturan validasi ketat apakah jenis cuti tertentu (misal cuti sakit) wajib menyertakan dokumen surat dokter atau boleh dikosongkan.
- Format dan mekanisme penyimpanan file lampiran asli (apakah upload binary multipart atau path/URL string terunggah) belum ditentukan secara spesifik dalam BPMN sehingga UI sementara menggunakan input path/link dokumen.
- BPMN tidak mendefinisikan batasan apakah LV-011, LV-012, dan LV-013 bersifat wajib (mandatory) sebelum submit atau opsional, sehingga validasi disesuaikan dengan kelonggaran jenis cuti.
- Apakah pengunggahan dokumen lampiran (LV-011, LV-012, LV-013) bersifat wajib jika karyawan memilih Cuti Sakit atau Cuti Khusus, ataukah bersifat opsional? BPMN belum menspesifikasikan validasi penolakan jika dokumen tidak diunggah.
