# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti, lampiran berkas, dan query tumpang tindih jadwal

Menambahkan kolom `leave_type` pada tabel `leave_requests` dengan nilai default 'tahunan' dan CHECK constraint ('tahunan', 'khusus'). Menambahkan tabel `leave_attachments` untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, undangan acara) yang diunggah saat cuti khusus (LV-011, LV-012, LV-013).

- Kolom leave_type berhasil ditambahkan ke leave_requests dengan batasan 'tahunan' atau 'khusus'.
- Tabel leave_attachments dibuat dengan foreign key ke leave_requests(id) dan constraint jenis dokumen yang valid.
- Index dibuat untuk optimasi pengecekan jadwal tim pada LV-030.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('sakit', 'urusan_resmi', 'acara_keluarga')),
    file_path  TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_leave_requests_overlap ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat rollback skema migrasi jenis cuti dan lampiran

Menghapus tabel `leave_attachments`, index tumpang tindih, dan kolom `leave_type` pada tabel `leave_requests`.

- Migrasi dapat di-rollback tanpa error dan mengembalikan skema ke versi 000002.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store untuk mendukung tipe cuti, lampiran, dan query periksa jadwal rekan tim (LV-030)

Modifikasi `selectRequest` dan fungsi `Create` untuk menyertakan `leave_type`. Tambahkan method `SaveAttachment(ctx context.Context, reqID string, kind string, filePath string) error` untuk menyimpan berkas lampiran LV-011, LV-012, LV-013, serta method `FindOverlappingApproved(ctx context.Context, excludeEmployeeID string, start, end time.Time) ([]domain.LeaveRequest, error)` untuk memenuhi kebutuhan task LV-030 (memeriksa cuti rekan kerja yang disetujui pada tanggal yang sama).

- Query pembuatan cuti menyimpan field leave_type ke database.
- Method FindOverlappingApproved mengembalikan daftar cuti berstatus APPROVED milik rekan kerja di rentang tanggal yang bersinggungan.
- Method untuk menyimpan referensi attachment dapat dieksekusi secara idempotent dalam transaksi jika diperlukan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) FindOverlappingApproved(ctx context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
WHERE r.status = 'APPROVED' AND r.employee_id <> $1
  AND r.start_date <= $3 AND r.end_date >= $2`, employeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	// scan fields into LeaveRequest including leave_type
	return res, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dengan tipe cuti dan lampiran serta validasi NewRequest

Menambahkan tipe LeaveType ('tahunan', 'khusus'), AttachmentKind ('sakit', 'urusan_resmi', 'acara_keluarga'), serta konstanta trace untuk LV-011, LV-012, LV-013, LV-030. Perbarui struct LeaveRequest dan signature NewRequest untuk menerima jenis cuti ('tahunan' sebagai default bila kosong) serta memvalidasi jika cuti khusus wajib memiliki tipe yang sah.

- LeaveRequest memiliki field LeaveType string/LeaveType
- NewRequest menolak jenis cuti selain tahunan dan khusus dengan ErrInvalidLeaveType
- Konstanta trace BPMN tersedia untuk LV-011, LV-012, LV-013, dan LV-030

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

const (
	TraceUploadMedical    = "LV-011"
	TraceUploadLetter     = "LV-012"
	TraceUploadInvitation = "LV-013"
	TraceCheckSchedule    = "LV-030"
)

var ErrInvalidLeaveType = errors.New("invalid leave type")

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, now time.Time) (LeaveRequest, error) {
	if leaveType == "" {
		leaveType = LeaveTypeTahunan
	}
	if leaveType != LeaveTypeTahunan && leaveType != LeaveTypeKhusus {
		return LeaveRequest{}, ErrInvalidLeaveType
	}
	// existing validation...
	req.LeaveType = leaveType
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method UploadAttachment dan CheckSchedule pada application.Service serta perbarui SubmitInput

Perbarui `SubmitInput` untuk menerima field `LeaveType string`. Perbarui `Submit` untuk meneruskan jenis cuti ke domain `NewRequest`. Tambahkan method `UploadAttachment(ctx context.Context, actorID, reqID, kind, filePath string) error` untuk menangani user task LV-011, LV-012, LV-013 (hanya oleh pemohon cuti yang bersangkutan dan status SUBMITTED). Tambahkan method `CheckSchedule(ctx context.Context, actorID, reqID string) ([]domain.LeaveRequest, error)` untuk mengeksekusi service task LV-030 yang memanggil `Store.FindOverlappingApproved` tanpa membatalkan pengajuan.

- Submit menerima LeaveType dan menyimpannya ke database
- UploadAttachment memvalidasi kepemilikan actor dan menyimpan lampiran via Store.SaveAttachment
- CheckSchedule mengembalikan daftar cuti rekan kerja yang APPROVED pada rentang tanggal yang sama sesuai catatan NOTE-LV-030

```go
type SubmitInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
	Reason    string `json:"reason"`
	LeaveType string `json:"leave_type"`
}

func (s Service) CheckSchedule(ctx context.Context, actorID, reqID string) ([]domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil {
		return nil, err
	}
	return s.Store.FindOverlappingApproved(ctx, req.EmployeeID, req.StartDate, req.EndDate)
}

func (s Service) UploadAttachment(ctx context.Context, actorID, reqID, kind, filePath string) error {
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	return s.Store.SaveAttachment(ctx, reqID, kind, filePath)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui HTTP Handler untuk endpoint upload attachment dan pengecekan jadwal cuti tim (LV-030)

Daftarkan route baru pada Handler.Register: `POST /leave-requests/{id}/attachments` untuk menangani pengunggahan berkas/metadata lampiran (LV-011, LV-012, LV-013) dan `GET /leave-requests/{id}/team-schedule` untuk melihat jadwal rekan kerja yang overlap (LV-030). Tambahkan mapping error `domain.ErrInvalidLeaveType` ke HTTP 400 Bad Request pada `failures`.

- POST /leave-requests/{id}/attachments berhasil mengembalikan status 201 Created saat payload valid
- GET /leave-requests/{id}/team-schedule mengembalikan status 200 OK beserta list cuti rekan kerja yang beririsan
- ErrInvalidLeaveType mengembalikan kode HTTP 400 Bad Request

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /leave-requests/{id}/attachments", h.uploadAttachment)
	mux.HandleFunc("GET /leave-requests/{id}/team-schedule", h.teamSchedule)
}

type uploadAttachmentInput struct {
	Kind     string `json:"kind"`
	FilePath string `json:"file_path"`
}

func (h Handler) uploadAttachment(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in uploadAttachmentInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.UploadAttachment(r.Context(), actor(r), id, in.Kind, in.FilePath); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"status": "uploaded"})
}

func (h Handler) teamSchedule(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	schedule, err := h.Service.CheckSchedule(r.Context(), actor(r), id)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": schedule})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui interface klien frontend untuk mendukung jenis cuti, upload lampiran, dan periksa jadwal tim

Perbarui type `LeaveRequestInput` dan `LeaveRequest` dengan field `leave_type: 'tahunan' | 'khusus'`. Tambahkan fungsi API `uploadLeaveAttachment(actorId: string, requestId: string, kind: 'sakit' | 'urusan_resmi' | 'acara_keluarga', filePath: string): Promise<void>` dan `fetchTeamSchedule(actorId: string, requestId: string): Promise<LeaveRequest[]>`.

- LeaveRequestInput mendukung field leave_type ('tahunan' | 'khusus')
- Fungsi uploadLeaveAttachment mengirimkan POST ke /leave-requests/{id}/attachments
- Fungsi fetchTeamSchedule mengirimkan GET ke /leave-requests/{id}/team-schedule

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
}

export interface LeaveAttachmentInput {
  kind: 'sakit' | 'urusan_resmi' | 'acara_keluarga';
  file_path: string;
}

/** LV-011, LV-012, LV-013 Unggah lampiran berkas cuti */
export function uploadLeaveAttachment(actorId: string, requestId: string, input: LeaveAttachmentInput): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/attachments`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-030 Periksa jadwal tim rekan kerja */
export function fetchTeamSchedule(actorId: string, requestId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/leave-requests/${requestId}/team-schedule`, actorId, { method: "GET" });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan unggah lampiran berkas

Perbarui komponen LeaveRequestForm agar pengguna dapat memilih `leave_type` ('tahunan' atau 'khusus'). Ketika memilih 'khusus', tampilkan opsi checklist jenis lampiran yang dibutuhkan (lampiran sakit / LV-011, lampiran urusan resmi / LV-012, lampiran acara keluarga / LV-013) beserta input file/path dokumen terkait. Setelah permintaan cuti tersimpan via submitLeaveRequest, lakukan iterasi untuk mengunggah masing-masing lampiran dokumen terpilih melalui `uploadLeaveAttachment` sebelum memanggil `onSubmitted`.

- Formulir menampilkan pilihan jenis cuti 'Tahunan' dan 'Khusus'.
- Ketika 'Khusus' dipilih, form menampilkan kontrol unggahan dokumen untuk surat dokter (sakit), surat keterangan (urusan resmi), dan undangan acara (acara keluarga).
- Setelah pengajuan cuti berhasil dibuat, berkas dokumen yang terisi terunggah via `uploadLeaveAttachment`.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [attachments, setAttachments] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leave_type: leaveType });
      if (leaveType === "khusus") {
        for (const [kind, path] of Object.entries(attachments)) {
          if (path.trim()) {
            await uploadLeaveAttachment(actorId, created.id, {
              kind: kind as "sakit" | "urusan_resmi" | "acara_keluarga",
              file_path: path.trim()
            });
          }
        }
      }
      setStartDate("");
      setEndDate("");
      setReason("");
      setAttachments({});
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jadwal tim yang bentrok pada panel peninjauan atasan (LV-030)

Perbarui komponen ReviewItem pada LeaveReviewPanel untuk memanggil endpoint tim bentrok (`fetchTeamSchedule`) untuk pengajuan yang sedang ditinjau. Tampilkan daftar rekan kerja yang sudah disetujui cutinya pada rentang tanggal yang sama beserta keterangannya sesuai instruksi NOTE-LV-030 ("Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan."). Tampilkan juga jenis cuti yang diajukan oleh pemohon.

- Jadwal rekan tim yang beririsan ditampilkan di bawah rincian pengajuan pada ReviewItem.
- Informasi jadwal tim yang bentrok tidak memblokir tombol Setujui atau Tolak.
- Label jenis cuti ditampilkan jelas pada rincian permintaan.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [overlapping, setOverlapping] = useState<LeaveRequest[]>([]);
  const noteId = `note-${request.id}`;

  useEffect(() => {
    fetchTeamSchedule(actorId, request.id)
      .then(setOverlapping)
      .catch(() => {});
  }, [actorId, request.id]);

  // inside render:
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari · {request.leave_type === "khusus" ? "Cuti Khusus" : "Cuti Tahunan"}
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {overlapping.length > 0 && (
          <div className="leave-review__overlap">
            <strong>Jadwal cuti rekan tim di tanggal yang sama:</strong>
            <ul>
              {overlapping.map((o) => (
                <li key={o.id}>{o.employeeName} ({formatRange(o.startDate, o.endDate)})</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* rest of form */}
    </li>
  );
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom jenis cuti pada tabel daftar permintaan cuti

Perbarui tabel pada komponen LeaveList untuk menambahkan header dan kolom 'Jenis Cuti' (Cuti Tahunan / Cuti Khusus). Hal ini memastikan karyawan dan atasan dapat melihat jenis cuti yang diajukan sesuai data `leave_type`.

- Tabel memiliki kolom header 'Jenis'.
- Nilai jenis cuti 'Tahunan' atau 'Khusus' ditampilkan pada setiap baris permintaan.

```tsx
export function LeaveList({ title, requests, showEmployee }: LeaveListProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {requests.length === 0 ? (
        <p className="leave-muted">Belum ada permintaan cuti.</p>
      ) : (
        <div className="leave-table-wrap">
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
                  <td>{r.leave_type === "khusus" ? "Khusus" : "Tahunan"}</td>
                  <td>{formatRange(r.startDate, r.endDate)}</td>
                  <td>{r.days}</td>
                  <td>
                    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                  </td>
                  <td className="leave-muted">{r.reviewNote || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk pilihan jenis cuti, lampiran form, dan peringatan overlap jadwal tim

Tambahkan selector class CSS pada frontend/features/leave/leave.css: `.leave-form__type` untuk grup pemilihan radio/select jenis cuti, `.leave-form__attachments` untuk kontainer unggah lampiran dokumen, dan `.leave-review__overlap` untuk panel peringatan rekan kerja cuti beririsan pada kartu review.

- Kotak unggahan lampiran berpenampilan teratur dengan border dashed dan background kontras.
- Blok jadwal rekan tim beririsan (`.leave-review__overlap`) menggunakan warna aksen informasi/peringatan (pending-bg dan pending color).

```css
.leave-form__type {
  display: grid;
  gap: 8px;
  margin-bottom: 8px;
}

.leave-form__attachments {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px dashed var(--color-line);
}

.leave-review__overlap {
  margin-top: 10px;
  padding: 10px 12px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-review__overlap ul {
  margin: 6px 0 0;
  padding-left: 18px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui pengujian unit domain untuk validasi LeaveType

Perbarui pemanggilan fungsi NewRequest pada test suite domain agar menyertakan parameter leaveType (LeaveTypeTahunan atau LeaveTypeKhusus). Tambahkan kasus uji tabel untuk memverifikasi penolakan tipe cuti yang tidak valid dengan domain.ErrInvalidLeaveType.

- TestNewRequestCountsDaysInclusive berhasil memverifikasi default/set LeaveTypeTahunan.
- TestNewRequestValidatesLeaveType memverifikasi bahwa pengajuan dengan leaveType di luar 'tahunan' dan 'khusus' ditolak dengan ErrInvalidLeaveType.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", LeaveTypeTahunan, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.LeaveType != LeaveTypeTahunan {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestNewRequestValidatesLeaveType(t *testing.T) {
	_, err := NewRequest(rina, day(17), day(19), "Acara", LeaveType("cuti_lain"), now)
	if !errors.Is(err, ErrInvalidLeaveType) {
		t.Fatalf("want ErrInvalidLeaveType, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double leavetest.Store dengan dukungan lampiran berkas dan periksa jadwal cuti tim

Tambahkan slice Attachments pada leavetest.Store dan implementasikan method SaveAttachment serta FindOverlappingApproved untuk mencocokkan kontrak interface Store yang dibutuhkan oleh Service.

- leavetest.Store mengimplementasikan method SaveAttachment dan FindOverlappingApproved tanpa error kompilasi.
- FindOverlappingApproved mengembalikan daftar pengajuan yang berstatus APPROVED dan memiliki rentang tanggal beririsan dari karyawan lain.

```go
type AttachmentRecord struct {
	RequestID, Kind, FilePath string
}

type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Attachments      []AttachmentRecord
	Log              []Event
	FailWithConflict bool
}

func (s *Store) SaveAttachment(_ context.Context, reqID, kind, filePath string) error {
	s.Attachments = append(s.Attachments, AttachmentRecord{reqID, kind, filePath})
	return nil
}

func (s *Store) FindOverlappingApproved(_ context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	var res []domain.LeaveRequest
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && r.EmployeeID != employeeID && !r.StartDate.After(end) && !r.EndDate.Before(start) {
			res = append(res, r)
		}
	}
	return res, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestUploadAttachmentAndCheckSchedule

Tambah pengujian unit application Service untuk UploadAttachment dan CheckSchedule

Perbarui pengujian Submit yang ada dengan LeaveType dan tambahkan test case baru untuk memverifikasi fungsionalitas UploadAttachment (LV-011, LV-012, LV-013) serta CheckSchedule (LV-030).

- UploadAttachment berhasil menyimpan berkas ke store untuk actor pemohon dan mengembalikan domain.ErrForbidden jika actor berbeda.
- CheckSchedule berhasil mengembalikan daftar rekan kerja yang sudah disetujui cutinya pada rentang tanggal yang beririsan.

```go
func TestUploadAttachment(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", LeaveType: "khusus"})

	err := svc.UploadAttachment(context.Background(), "e-rina", created.ID, "sakit", "/tmp/doc.pdf")
	if err != nil {
		t.Fatalf("upload attachment failed: %v", err)
	}
	if len(store.Attachments) != 1 || store.Attachments[0].Kind != "sakit" {
		t.Fatalf("unexpected attachments: %+v", store.Attachments)
	}

	err = svc.UploadAttachment(context.Background(), "e-dimas", created.ID, "sakit", "/tmp/doc.pdf")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for other actor, got %v", err)
	}
}

func TestCheckScheduleOverlap(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	store.Saved["r0"] = domain.LeaveRequest{ID: "r0", EmployeeID: "e-dimas", Status: domain.StatusApproved, StartDate: fixedNow.AddDate(0, 0, 7), EndDate: fixedNow.AddDate(0, 0, 9)}
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Tahunan", LeaveType: "tahunan"})

	overlaps, err := svc.CheckSchedule(context.Background(), "e-rina", created.ID)
	if err != nil || len(overlaps) != 1 {
		t.Fatalf("want 1 overlapping leave, got %v (%+v)", err, overlaps)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestUploadAttachmentAndTeamScheduleEndpoints

Tambah integration test HTTP Handler untuk upload attachment dan team-schedule

Tambahkan test case pada handler_test.go untuk menguji endpoint `POST /leave-requests/{id}/attachments` (LV-011, LV-012, LV-013) dan `GET /leave-requests/{id}/team-schedule` (LV-030).

- POST /leave-requests/{id}/attachments mengembalikan HTTP 201 saat dipanggil oleh pemohon dengan payload yang valid.
- GET /leave-requests/{id}/team-schedule mengembalikan HTTP 200 beserta daftar cuti tim yang tumpang tindih.

```go
func TestUploadAttachmentAndTeamScheduleEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Sakit","leave_type":"khusus"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments", "e-rina", `{"kind":"sakit","file_path":"/path/surat-dokter.pdf"}`)
	if code != http.StatusCreated {
		t.Fatalf("upload attachment: got %d, want 201", code)
	}

	code, body = call(t, h, "GET", "/api/v1/leave-requests/"+id+"/team-schedule", "e-budi", "")
	if code != http.StatusOK {
		t.Fatalf("team schedule: got %d, want 200", code)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk memilih jenis cuti dan mengunggah lampiran dokumen

Perbarui pengujian LeaveRequestForm untuk memverifikasi pemilihan jenis cuti 'khusus' beserta input lampiran dokumen (LV-011, LV-012, LV-013), dan memastikan api.uploadLeaveAttachment dipanggil dengan jenis lampiran yang sesuai.

- LeaveRequestForm mengirimkan payload leave_type 'khusus' saat dipilih.
- api.uploadLeaveAttachment dipanggil dengan kind dan file_path yang sesuai sebelum onSubmitted dipanggil.

```tsx
it("submits leave_type khusus and uploads attachment documents", async () => {
  const created = { id: "r1", leave_type: "khusus" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const upload = vi.spyOn(api, "uploadLeaveAttachment").mockResolvedValue();
  const onSubmitted = vi.fn();
  const user = userEvent.setup();

  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit rawat inap");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");

  const doctorInput = screen.getByLabelText("Surat Dokter");
  await user.type(doctorInput, "/docs/surat-dokter.pdf");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Sakit rawat inap",
    leave_type: "khusus",
  });
  expect(upload).toHaveBeenCalledWith("e-rina", "r1", {
    kind: "sakit",
    file_path: "/docs/surat-dokter.pdf",
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk menampilkan jadwal tim yang bentrok (LV-030)

Perbarui pengujian LeaveReviewPanel untuk melakukan mock terhadap `fetchTeamSchedule` dan memverifikasi bahwa daftar rekan tim yang cuti di tanggal yang sama ditampilkan pada kartu review tanpa menghalangi aksi persetujuan.

- api.fetchTeamSchedule dipanggil saat komponen me-render permintaan cuti yang menunggu peninjauan.
- Nama rekan tim yang beririsan jadwalnya dirender pada layar di dalam elemen review item.

```tsx
it("fetches and displays overlapping team schedules for requests under review", async () => {
  const overlapping: api.LeaveRequest[] = [
    { ...base, id: "r99", employeeName: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-18T00:00:00Z", status: "APPROVED" },
  ];
  vi.spyOn(api, "fetchTeamSchedule").mockResolvedValue(overlapping);
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  expect(await screen.findByText(/Jadwal cuti rekan tim di tanggal yang sama/i)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN mendefinisikan gateway inklusif GW-LV-DOK-SPLIT dengan kondisi lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga, namun tidak merinci mekanisme penyimpanan biner dokumen (hanya path file/metadata di database).
- BPMN tidak mendefinisikan secara eksplisit apakah lampiran wajib diunggah sebelum pengajuan diteruskan ke atasan (LV-002) atau dapat menyusul setelah pengajuan dibuat.
- BPMN tidak membatasi format file dan ukuran maksimum dokumen lampiran pada tugas LV-011, LV-012, dan LV-013.
- BPMN tidak menspesifikasikan apakah berkas lampiran cuti khusus wajib diisi semuanya atau cukup salah satu yang relevan; saat ini UI mengizinkan unggah lampiran opsional sesuai jenis dokumen yang dipilih pemohon.
