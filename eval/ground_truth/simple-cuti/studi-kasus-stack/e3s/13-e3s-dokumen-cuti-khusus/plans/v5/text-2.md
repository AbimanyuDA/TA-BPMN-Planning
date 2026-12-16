# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom `leave_type` pada tabel `leave_requests` dengan nilai default 'tahunan' dan CHECK constraint `leave_type IN ('tahunan', 'khusus')`. Membuat tabel baru `leave_attachments` untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, undangan acara) yang diunggah saat permohonan cuti khusus (LV-011, LV-012, LV-013), lengkap dengan foreign key ke `leave_requests`.

- Migrasi 000003 up berhasil dijalankan tanpa error pada skema postgres
- Tabel leave_requests memiliki kolom leave_type dengan batasan nilai 'tahunan' atau 'khusus'
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL
);
```

## S2 [db] CREATE backend/migrations/000003_add_leave_type_and_attachments.down.sql

Buat rollback skema migrasi 000003

Menghapus tabel `leave_attachments` dan menghapus kolom `leave_type` dari `leave_requests`.

- Migrasi 000003 down berhasil dieksekusi dan mengembalikan skema ke state 000002

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store untuk mendukung leave_type, lampiran dokumen, dan pengecekan jadwal tim (LV-030)

Perbarui `selectRequest` dan `Create` di `backend/internal/leave/adapter/postgres/store.go` untuk menyimpan dan membaca `leave_type`. Tambahkan penyimpanan attachment ke tabel `leave_attachments` dalam transaksi `Create`. Tambahkan method `FindColleagueApprovedLeaves(ctx, startDate, endDate, requesterID)` untuk memenuhi kebutuhan task LV-030 (menampilkan rekan yang cutinya sudah disetujui di rentang tanggal yang sama).

- Query Create menyimpan nilai leave_type dan lampiran terkait ke PostgreSQL dalam satu transaksi
- Query selectRequest membaca nilai leave_type
- Method FindColleagueApprovedLeaves hanya mengembalikan permohonan cuti berstatus 'APPROVED' milik karyawan lain yang bersinggungan tanggalnya

```go
func (s Store) FindColleagueApprovedLeaves(ctx context.Context, start, end time.Time, requesterID string) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest + `
	WHERE r.status = 'APPROVED'
	  AND r.employee_id <> $1
	  AND r.start_date <= $3 AND r.end_date >= $2`,
		requesterID, start, end,
	)
	if err != nil {
		return nil, fmt.Errorf("find colleague leaves: %w", err)
	}
	defer rows.Close()
	var list []domain.LeaveRequest
	for rows.Next() {
		req, err := scanRequest(rows)
		if err != nil {
			return nil, err
		}
		list = append(list, req)
	}
	return list, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model LeaveRequest dan validasi NewRequest untuk jenis cuti dan lampiran

Tambahkan tipe `LeaveType` ('tahunan', 'khusus'), `AttachmentType` ('surat_dokter', 'surat_keterangan', 'undangan_acara'), struct `Attachment`, dan error baru seperti `ErrInvalidLeaveType`, `ErrAttachmentRequired`. Perbarui fungsi `NewRequest` agar menerima parameter `leaveType string` dan `attachments []AttachmentInput`. Jika `leaveType` bernilai 'khusus', pastikan minimal satu lampiran valid disertakan sesuai aturan BPMN (GW-LV-JENIS, GW-LV-DOK-SPLIT: LV-011, LV-012, LV-013). Jika jenis adalah 'tahunan', lampiran tidak diwajibkan.

- LeaveType hanya boleh bernilai 'tahunan' atau 'khusus', mengembalikan ErrInvalidLeaveType jika lainnya.
- Jika leave_type == 'khusus' dan attachments kosong, NewRequest mengembalikan ErrAttachmentRequired.
- Struct LeaveRequest memuat field LeaveType dan Attachments []Attachment.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

type AttachmentType string

const (
	AttachmentSuratDokter     AttachmentType = "surat_dokter"
	AttachmentSuratKeterangan AttachmentType = "surat_keterangan"
	AttachmentUndanganAcara   AttachmentType = "undangan_acara"
)

var (
	ErrInvalidLeaveType    = errors.New("invalid leave type")
	ErrAttachmentRequired  = errors.New("attachment is required for special leave")
)

type Attachment struct {
	Type     AttachmentType `json:"type"`
	FilePath string         `json:"filePath"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput, Service.Submit, dan tambahkan GetScheduleConflicts untuk jadwal tim (LV-030)

Perbarui `SubmitInput` untuk menyertakan `LeaveType string` dan `Attachments []AttachmentInput`. Di `Service.Submit`, teruskan nilai tersebut ke `domain.NewRequest` dan simpan melalui `s.Store.Create`. Tambahkan method `GetScheduleConflicts(ctx context.Context, actorID, requestID string) ([]domain.LeaveRequest, error)` atau method pembantu untuk memeriksa rekan yang telah disetujui cutinya di tanggal yang sama sesuai task LV-030 dan NOTE-LV-030.

- Service.Submit menerima input jenis cuti dan daftar lampiran serta meneruskannya ke domain.NewRequest.
- Service menyediakan fungsi untuk memanggil FindColleagueApprovedLeaves guna memeriksa jadwal rekan yang cutinya disetujui pada tanggal yang sama.

```go
type AttachmentInput struct {
	Type     string `json:"type"`
	FilePath string `json:"filePath"`
}

type SubmitInput struct {
	StartDate   string            `json:"startDate"`
	EndDate     string            `json:"endDate"`
	Reason      string            `json:"reason"`
	LeaveType   string            `json:"leaveType"`
	Attachments []AttachmentInput `json:"attachments"`
}

func (s Service) TeamScheduleConflicts(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.FindColleagueApprovedLeaves(ctx, start, end, actorID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Perbarui Handler HTTP untuk mendukung payload jenis cuti dan endpoint cek jadwal rekan (LV-030)

Daftarkan pemetaan error baru di `failures` (seperti `domain.ErrInvalidLeaveType` -> StatusBadRequest 'INVALID_LEAVE_TYPE', `domain.ErrAttachmentRequired` -> StatusBadRequest 'ATTACHMENT_REQUIRED'). Tambahkan route `GET /leave-requests/{id}/team-schedule` atau sertakan daftar konflik rekan saat atasan meninjau permintaan cuti tahunan.

- Pengajuan cuti khusus tanpa lampiran menghasilkan response HTTP 400 Bad Request dengan code ATTACHMENT_REQUIRED.
- Error jenis cuti yang tidak valid menghasilkan HTTP 400 Bad Request dengan code INVALID_LEAVE_TYPE.
- Endpoint handler dapat mengembalikan data konflik jadwal tim rekan kerja.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"INVALID_LEAVE_TYPE", "Jenis cuti tidak valid."}},
	{domain.ErrAttachmentRequired, http.StatusBadRequest, problem{"ATTACHMENT_REQUIRED", "Lampiran dokumen wajib diunggah untuk cuti khusus."}},
	// existing failures...
}

// handler get conflicts: h.Service.TeamScheduleConflicts(r.Context(), actor(r), req.StartDate, req.EndDate)
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe data TypeScript dan fungsi API frontend untuk pengajuan cuti dan jadwal tim

Perbarui antarmuka `LeaveRequestInput` di `frontend/lib/api.ts` dengan menambahkan `leaveType: 'tahunan' | 'khusus'` dan `attachments?: Array<{ type: 'surat_dokter' | 'surat_keterangan' | 'undangan_acara'; filePath: string }>`. Tambahkan fungsi `getTeamScheduleConflicts(actorId: string, requestId: string): Promise<LeaveRequest[]>` untuk memanggil endpoint jadwal tim rekan (LV-030).

- submitLeaveRequest mengirimkan body dengan properti leaveType dan attachments.
- Tersedia fungsi getTeamScheduleConflicts untuk mengambil daftar cuti rekan kerja.

```ts
export interface LeaveAttachmentInput {
  type: 'surat_dokter' | 'surat_keterangan' | 'undangan_acara';
  filePath: string;
}

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType: 'tahunan' | 'khusus';
  attachments?: LeaveAttachmentInput[];
}

export function getTeamScheduleConflicts(actorId: string, requestId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/leave-requests/${requestId}/team-schedule`, actorId);
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan pilihan jenis cuti dan input lampiran dokumen

Perbarui formulir pengajuan cuti (LV-001) agar mendukung pemilihan jenis cuti ('tahunan' atau 'khusus') sesuai gateway GW-LV-JENIS. Jika jenis cuti yang dipilih adalah 'khusus', sediakan pilihan dokumen lampiran yang dapat diunggah atau diisi (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) sesuai gateway inklusif GW-LV-DOK-SPLIT. Tambahkan validasi sisi klien agar jika memilih jenis 'khusus', minimal satu lampiran harus dipilih dan jalur file/tautan dokumen diisi sebelum form dikirimkan melalui submitLeaveRequest.

- Form menyediakan input seleksi jenis cuti antara 'tahunan' dan 'khusus'.
- Form menampilkan opsi pilihan jenis lampiran (surat dokter, surat keterangan, undangan acara) dan input berkas lampiran ketika jenis cuti bernilai 'khusus'.
- Validasi error muncul jika pengguna memilih cuti khusus namun tidak mengisi berkas dokumen lampiran.
- Pemanggilan submitLeaveRequest menyertakan leaveType dan attachments sesuai input formulir.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [attType, setAttType] = useState<"surat_dokter" | "surat_keterangan" | "undangan_acara">("surat_dokter");
  const [filePath, setFilePath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (leaveType === "khusus" && !filePath.trim()) {
      setError("Dokumen lampiran wajib diisi untuk cuti khusus.");
      return;
    }
    setSending(true);
    try {
      const attachments = leaveType === "khusus" ? [{ type: attType, filePath: filePath.trim() }] : [];
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leaveType, attachments });
      setStartDate(""); setEndDate(""); setReason(""); setFilePath(""); setLeaveType("tahunan");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally { setSending(false); }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jadwal tim rekan yang telah disetujui pada panel review atasan

Perbarui komponen ReviewItem pada panel peninjauan atasan (LV-002) untuk menjalankan pengecekan jadwal tim (LV-030). Saat item permohonan dimuat, jika jenis cuti adalah 'tahunan', panggil getTeamScheduleConflicts untuk mengambil daftar rekan yang cutinya sudah disetujui pada rentang tanggal yang sama. Tampilkan daftar jadwal rekan tersebut sebagai informasi pendukung (bukan penolakan otomatis sesuai NOTE-LV-030). Jika jenis cuti adalah 'khusus', tampilkan daftar lampiran dokumen (surat dokter, surat keterangan, atau undangan acara) yang diunggah pemohon.

- ReviewItem memanggil getTeamScheduleConflicts untuk permintaan cuti tahunan.
- Komponen menampilkan daftar nama rekan dan rentang tanggal cuti mereka yang bersamaan jika ditemukan konflik jadwal.
- Keberadaan konflik jadwal tidak memblokir tombol persetujuan atau penolakan permohonan (sesuai NOTE-LV-030).
- Permintaan cuti tetap dapat disetujui atau ditolak secara normal.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [conflicts, setConflicts] = useState<LeaveRequest[]>([]);
  useEffect(() => {
    if (request.leaveType === "tahunan" || !request.leaveType) {
      getTeamScheduleConflicts(actorId, request.id)
        .then(setConflicts)
        .catch(() => {});
    }
  }, [actorId, request.id, request.leaveType]);

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari ({request.leaveType || "tahunan"})</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {conflicts.length > 0 && (
          <div className="leave-conflict-warning">
            <p className="leave-conflict-title">Rekan lain yang sedang cuti pada tanggal ini (LV-030):</p>
            <ul>{conflicts.map((c) => (<li key={c.id}>{c.employeeName} ({formatRange(c.startDate, c.endDate)})</li>))}</ul>
          </div>
        )}
      </div>
      {/* existing textarea and action buttons */}
    </li>
  );
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tambahkan kolom jenis cuti pada tabel riwayat cuti

Perbarui tabel LeaveList pada tampilan 'Permintaan saya' / 'Semua permintaan' (LV-007) dengan menambahkan kolom 'Jenis Cuti' untuk menampilkan apakah permohonan tersebut bertipe cuti 'Tahunan' atau 'Khusus'.

- Tabel permintaan cuti menampilkan kolom baru 'Jenis'.
- Baris permohonan menampilkan label 'Tahunan' atau 'Khusus' sesuai nilai leaveType.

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
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td><span className="leave-type-badge">{r.leaveType === "khusus" ? "Khusus" : "Tahunan"}</span></td>
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style CSS untuk peringatan konflik jadwal tim dan jenis cuti

Tambahkan aturan CSS baru pada `frontend/features/leave/leave.css` untuk kelas `.leave-conflict-warning`, `.leave-conflict-title`, dan `.leave-type-badge` agar tampilan jadwal rekan kerja (LV-030) pada panel review dan label jenis cuti pada form serta tabel terstruktur dengan rapi dan konsisten dengan tema desain Simple Cuti.

- Elemen dengan class .leave-conflict-warning memiliki background, border, dan padding yang sesuai.
- Badge jenis cuti .leave-type-badge memiliki ukuran font dan warna yang konsisten dengan desain sistem.

```css
.leave-conflict-warning {
  margin-top: 10px;
  padding: 8px 12px;
  background: var(--color-pending-bg);
  border: 1px solid var(--color-pending);
  border-radius: 6px;
  font-size: 0.8125rem;
}

.leave-conflict-title {
  font-weight: 600;
  margin-bottom: 4px;
  color: var(--color-pending);
}

.leave-type-badge {
  display: inline-block;
  text-transform: capitalize;
  font-weight: 500;
  color: var(--color-ink);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui pengujian domain LeaveRequest untuk jenis cuti dan kewajiban lampiran

Perbarui pemanggilan `NewRequest` pada berkas `leave_request_test.go` agar menyertakan parameter `leaveType` dan `attachments`. Tambahkan kasus uji baru: pengajuan dengan `leaveType` tidak valid menghasilkan `ErrInvalidLeaveType`, pengajuan cuti tipe `khusus` tanpa lampiran menghasilkan `ErrAttachmentRequired`, dan pengajuan cuti tipe `khusus` dengan lampiran valid berhasil dibuat.

- Pengujian unit domain berhasil dijalankan (`go test ./backend/internal/leave/domain/...`).
- `NewRequest` mengembalikan `ErrInvalidLeaveType` ketika tipe bukan tahunan atau khusus.
- `NewRequest` mengembalikan `ErrAttachmentRequired` ketika tipe khusus dibuat tanpa lampiran.
- `NewRequest` berhasil membuat instans untuk tipe tahunan tanpa lampiran dan tipe khusus dengan lampiran.

```go
func TestNewRequestValidatesLeaveTypeAndAttachments(t *testing.T) {
	cases := []struct {
		name      string
		leaveType domain.LeaveType
		atts      []domain.AttachmentInput
		wantErr   error
	}{
		{"invalid leave type", "invalid", nil, domain.ErrInvalidLeaveType},
		{"khusus without attachments", domain.LeaveTypeKhusus, nil, domain.ErrAttachmentRequired},
		{"khusus with valid attachment", domain.LeaveTypeKhusus, []domain.AttachmentInput{{Type: string(domain.AttachmentSuratDokter), FilePath: "/docs/med.pdf"}}, nil},
		{"tahunan without attachment", domain.LeaveTypeTahunan, nil, nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := domain.NewRequest(rina, day(17), day(19), "Alasan valid", now, string(c.leaveType), c.atts)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · FindColleagueApprovedLeaves

Tambahkan implementasi FindColleagueApprovedLeaves pada test double Store

Perbarui struct mock `Store` di `backend/internal/leave/leavetest/store.go` dengan menambahkan method `FindColleagueApprovedLeaves(ctx context.Context, start, end time.Time, requesterID string) ([]domain.LeaveRequest, error)`. Method ini memfilter data `Saved` untuk mencari cuti berstatus `APPROVED` milik karyawan selain `requesterID` yang memiliki rentang tanggal beririsan.

- Method `FindColleagueApprovedLeaves` tersedia pada `leavetest.Store`.
- Mengembalikan cuti rekan dengan status `APPROVED` yang rentang tanggalnya bertabrakan dan tidak menyertakan cuti milik `requesterID`.
- Kompatibel dengan pemanggilan `TeamScheduleConflicts` pada application service.

```go
func (s *Store) FindColleagueApprovedLeaves(_ context.Context, start, end time.Time, requesterID string) ([]domain.LeaveRequest, error) {
	var conflicts []domain.LeaveRequest
	for _, r := range s.Saved {
		if r.EmployeeID != requesterID && r.Status == domain.StatusApproved {
			if !r.StartDate.After(end) && !r.EndDate.Before(start) {
				conflicts = append(conflicts, r)
			}
		}
	}
	return conflicts, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithLeaveTypeAndAttachments

Perbarui pengujian Application Service untuk jenis cuti dan jadwal tim rekan

Perbarui `input` pengujian di `service_test.go` agar menyertakan `LeaveType: "tahunan"`. Tambahkan unit test baru `TestSubmitSpecialLeaveValidation` untuk memverifikasi validasi lampiran pada cuti khusus saat `Service.Submit` dipanggil. Tambahkan pengujian `TestTeamScheduleConflicts` untuk memverifikasi bahwa `TeamScheduleConflicts` (LV-030) memanggil store dan mengembalikan daftar rekan yang telah disetujui cutinya pada tanggal yang sama.

- Pengujian unit application service lulus (`go test ./backend/internal/leave/application/...`).
- `Service.Submit` berhasil menyimpan permohonan cuti khusus beserta lampirannya.
- `Service.TeamScheduleConflicts` mengembalikan konflik rekan kerja yang relevan sesuai task LV-030.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputSpecial := SubmitInput{
		StartDate:   "2026-11-17",
		EndDate:     "2026-11-19",
		Reason:      "Sakit",
		LeaveType:   "khusus",
		Attachments: []AttachmentInput{{Type: "surat_dokter", FilePath: "/files/med.pdf"}},
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputSpecial)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != "khusus" || len(got.Attachments) != 1 {
		t.Fatalf("unexpected saved request: %+v", got)
	}
}

func TestTeamScheduleConflicts(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Simpan satu permohonan yang sudah disetujui untuk dimas
	start, end := time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-dimas", Status: domain.StatusApproved, StartDate: start, EndDate: end}
	conflicts, err := svc.TeamScheduleConflicts(context.Background(), "e-rina", start, end)
	if err != nil || len(conflicts) != 1 {
		t.Fatalf("want 1 conflict, got %d (err: %v)", len(conflicts), err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler untuk jenis cuti, validasi lampiran, dan jadwal tim

Perbarui payload pengujian `valid` pada `handler_test.go` agar menyertakan `leaveType: "tahunan"`. Tambahkan pengujian pengiriman cuti khusus tanpa lampiran yang menghasilkan respon `400 Bad Request` dengan kode `ATTACHMENT_REQUIRED`. Tambahkan pengujian pemanggilan endpoint `GET /api/v1/leave-requests/{id}/team-schedule` untuk memverifikasi respon daftar jadwal rekan cuti (LV-030).

- Pengujian unit HTTP handler lulus (`go test ./backend/internal/leave/adapter/http/...`).
- Pengajuan cuti khusus tanpa lampiran ditolak dengan HTTP 400 dan error code `ATTACHMENT_REQUIRED`.
- Endpoint jadwal tim mengembalikan HTTP 200 dengan daftar jadwal rekan yang sesuai.

```go
func TestSubmitSpecialLeaveRequiresAttachment(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","attachments":[]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusBadRequest || body["code"] != "ATTACHMENT_REQUIRED" {
		t.Fatalf("want 400 ATTACHMENT_REQUIRED, got %d %v", code, body)
	}
}

func TestGetTeamScheduleConflicts(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Seed request yang disetujui
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusSubmitted}
	code, _ := call(t, h, "GET", "/api/v1/leave-requests/r1/team-schedule", "e-budi", "")
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui unit test form pengajuan cuti untuk jenis cuti dan lampiran dokumen

Perbarui `leave-request-form.test.tsx` untuk menguji alur form baru. Periksa bahwa nilai default `leaveType` adalah 'tahunan' dan dikirimkan saat submit. Tambahkan test case ketika memilih jenis 'khusus', kolom dokumen lampiran (surat dokter / surat keterangan / undangan acara) muncul dan divalidasi tidak boleh kosong sebelum submit. Verifikasi panggilan `submitLeaveRequest` mengirimkan objek dengan `leaveType: 'khusus'` dan array `attachments` yang dipilih.

- Pengujian unit Vitest pada `leave-request-form.test.tsx` lulus.
- Form menolak pengiriman cuti bertipe 'khusus' tanpa lampiran dokumen dengan memunculkan pesan peringatan.
- Pengajuan berhasil mengirimkan payload lengkap dengan jenis cuti dan lampiran.

```tsx
it("validates attachment required when leaveType is khusus", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit flu");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Dokumen lampiran wajib diisi untuk cuti khusus.");
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText("Tautan/Jalur Dokumen"), "/uploads/surat-dokter.pdf");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "khusus",
    attachments: [{ type: "surat_dokter", filePath: "/uploads/surat-dokter.pdf" }],
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe("LeaveReviewPanel")

Perbarui unit test panel review atasan untuk menampilkan jadwal tim rekan

Perbarui `leave-review-panel.test.tsx` untuk menguji pemanggilan `getTeamScheduleConflicts` pada item peninjauan cuti tahunan (LV-030). Tambahkan pengujian bahwa jika terdapat rekan yang cutinya sudah disetujui pada rentang tanggal yang sama, daftar rekan tersebut ditampilkan pada komponen peringatan konflik (`.leave-conflict-warning`), namun tombol persetujuan dan penolakan tetap dapat digunakan (tidak menolak pengajuan secara otomatis sesuai NOTE-LV-030).

- Pengujian unit Vitest pada `leave-review-panel.test.tsx` lulus.
- Komponen memanggil `getTeamScheduleConflicts` saat menampilkan permohonan cuti bertipe tahunan.
- Daftar rekan yang berkonflik ditampilkan dengan jelas dan tidak memblokir tombol aksi manajer.

```tsx
it("fetches and displays team schedule conflicts for annual leave", async () => {
  const conflicts: api.LeaveRequest[] = [{
    id: "r2",
    employeeId: "e-dimas",
    employeeName: "Dimas",
    startDate: "2026-11-17T00:00:00Z",
    endDate: "2026-11-19T00:00:00Z",
    days: 3,
    reason: "Liburan",
    status: "APPROVED",
    createdAt: "2026-11-09T09:00:00Z",
    leaveType: "tahunan",
  }];
  vi.spyOn(api, "getTeamScheduleConflicts").mockResolvedValue(conflicts);

  render(<LeaveReviewPanel actorId="e-budi" requests={[{ ...base, leaveType: "tahunan" }]} onDecided={vi.fn()} />);

  expect(await screen.findByText(/Rekan lain yang sedang cuti pada tanggal ini/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Setujui" })).toBeEnabled();
});
```

## Risiko

- Format penyimpanan dan batasan ukuran berkas untuk dokumen lampiran (surat dokter, surat keterangan, undangan) belum dispesifikasikan di BPMN, sehingga diasumsikan hanya path berkas yang disimpan di basis data.
- Format penyimpanan dan mekanisme pengunggahan file fisik dokumen lampiran (apakah presigned URL S3 atau multipart form-data terpisah) belum dispesifikasikan di BPMN, sehingga diasumsikan file_path string dikirimkan setelah proses upload mandiri.
- BPMN mendefinisikan gateway inklusif GW-LV-DOK-SPLIT dengan tiga jenis lampiran (surat dokter, surat keterangan, undangan acara), namun BPMN tidak menjelaskan apakah seorang karyawan diperbolehkan mengunggah lebih dari satu lampiran sekaligus untuk satu pengajuan khusus atau harus salah satu saja.
- Jika format tanggal atau zona waktu yang dikirim ke service task jadwal tim (LV-030) berbeda antara frontend dan backend, query perbandingan tanggal dapat menghasilkan false positive atau false negative pada pengecekan konflik cuti rekan.
