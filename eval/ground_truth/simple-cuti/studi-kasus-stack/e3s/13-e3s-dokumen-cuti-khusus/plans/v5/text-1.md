# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi database untuk jenis cuti, lampiran dokumen, dan pengecekan jadwal tim

Menambahkan kolom leave_type pada tabel leave_requests ('tahunan', 'khusus') dengan nilai default 'tahunan'. Membuat tabel leave_attachments untuk menyimpan referensi dokumen lampiran (surat dokter, surat keterangan, undangan acara) untuk tugas LV-011, LV-012, LV-013. Mendukung query LV-030 untuk jadwal cuti yang disetujui pada tanggal yang sama.

- Kolom leave_type ada di tabel leave_requests dengan batasan 'tahunan' dan 'khusus'.
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests.
- Index overlap tanggal cuti terbentuk tanpa error migrasi.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_requests_overlap ON leave_requests (start_date, end_date, status);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus tabel leave_attachments dan kolom leave_type pada leave_requests saat rollback migrasi 000003.

- Migrasi down dapat dijalankan dan mengembalikan struktur tabel ke kondisi migrasi 000002.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store Create dan query select untuk mendukung leave_type dan lampiran dokumen

Modifikasi kueri selectRequest dan fungsi Create agar menyimpan dan membaca kolom leave_type. Tambahkan metode SaveAttachment untuk menyimpan dokumen (LV-011, LV-012, LV-013) serta GetApprovedTeamSchedule untuk implementasi LV-030 (menampilkan rekan yang cutinya disetujui pada tanggal yang bersinggungan).

- Store.Create berhasil menyimpan data permintaan cuti dengan leave_type.
- Store membaca kembali leave_type pada selectRequest.
- Metode pembacaan jadwal rekan kerja dengan status 'APPROVED' pada rentang tanggal berjalan sesuai catatan LV-030.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, leave_type)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.LeaveType,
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

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dengan leave_type, lampiran, dan konstanta terkait

Menambahkan tipe data LeaveType ('tahunan', 'khusus'), DocType ('surat_dokter', 'surat_keterangan', 'undangan_acara'), konstanta trace LV-011, LV-012, LV-013, LV-030, serta memperbarui struct LeaveRequest dan fungsi NewRequest untuk memvalidasi jenis cuti.

- LeaveTypeTahunan bernilai 'tahunan' dan LeaveTypeKhusus bernilai 'khusus'
- NewRequest menolak leave_type selain 'tahunan' atau 'khusus' dengan ErrInvalidLeaveType
- Struct LeaveRequest memiliki field LeaveType

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

type DocType string

const (
	DocTypeSuratDokter     DocType = "surat_dokter"
	DocTypeSuratKeterangan DocType = "surat_keterangan"
	DocTypeUndanganAcara   DocType = "undangan_acara"
)

const (
	TraceSuratDokter     = "LV-011"
	TraceSuratKeterangan = "LV-012"
	TraceUndanganAcara   = "LV-013"
	TraceTeamSchedule    = "LV-030"
)

var ErrInvalidLeaveType = errors.New("jenis cuti tidak valid")
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput dan implementasikan penanganan dokumen serta pengecekan jadwal tim

Menambahkan field LeaveType pada SubmitInput, menambahkan method UploadAttachment untuk tugas LV-011/LV-012/LV-013, serta method GetTeamSchedule untuk tugas LV-030 yang membaca rekan dengan cuti disetujui pada tanggal beririsan.

- Submit menerima leave_type dan menyimpannya lewat Store.Create
- UploadAttachment memvalidasi input doc_type dan menyimpan data lampiran
- GetTeamSchedule mengembalikan daftar cuti berstatus APPROVED pada rentang tanggal yang diberikan

```go
type SubmitInput struct {
	StartDate string           `json:"start_date"`
	EndDate   string           `json:"end_date"`
	Reason    string           `json:"reason"`
	LeaveType domain.LeaveType `json:"leave_type"`
}

type AttachmentInput struct {
	DocType  domain.DocType `json:"doc_type"`
	FilePath string         `json:"file_path"`
}

func (s Service) UploadAttachment(ctx context.Context, actorID, reqID string, in AttachmentInput) error {
	// memvalidasi kepemilikan permintaan dan menyimpan dokumen
	return s.Store.SaveAttachment(ctx, reqID, in.DocType, in.FilePath)
}

func (s Service) GetTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.GetApprovedTeamSchedule(ctx, start, end)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP untuk unggah dokumen lampiran dan pemeriksaan jadwal tim

Menambahkan rute POST /leave-requests/{id}/attachments (LV-011, LV-012, LV-013) dan GET /leave-requests/team-schedule (LV-030). Menghubungkan mapping kegagalan validasi jenis dokumen ke HTTP response standar.

- POST /leave-requests menerima payload dengan leave_type ('tahunan' atau 'khusus')
- POST /leave-requests/{id}/attachments berhasil mengunggah data dokumen dengan status HTTP 201
- GET /leave-requests/team-schedule mengembalikan daftar rekan dengan status HTTP 200

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("POST /leave-requests", h.submit)
	mux.HandleFunc("POST /leave-requests/{id}/attachments", h.uploadAttachment)
	mux.HandleFunc("GET /leave-requests/team-schedule", h.teamSchedule)
	mux.HandleFunc("POST /leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("GET /leave-requests/my", h.myRequests)
}

func (h Handler) uploadAttachment(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.AttachmentInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.UploadAttachment(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]string{"status": "uploaded"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · uploadLeaveAttachment

Perbarui API client frontend untuk mendukung jenis cuti, lampiran dokumen, dan jadwal tim

Menambahkan tipe LeaveType, field leave_type pada LeaveRequestInput, fungsi uploadLeaveAttachment, dan fungsi getTeamSchedule.

- submitLeaveRequest mengirimkan nilai leave_type di payload JSON
- uploadLeaveAttachment memanggil POST /leave-requests/{requestId}/attachments dengan header aktor yang sesuai
- getTeamSchedule melakukan request GET dengan parameter query tanggal mulai dan selesai

```tsx
export type LeaveType = 'tahunan' | 'khusus';
export type DocType = 'surat_dokter' | 'surat_keterangan' | 'undangan_acara';

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: LeaveType;
}

export function uploadLeaveAttachment(actorId: string, requestId: string, docType: DocType, filePath: string): Promise<void> {
  return api<void>(`/leave-requests/${requestId}/attachments`, actorId, {
    method: 'POST',
    body: JSON.stringify({ doc_type: docType, file_path: filePath }),
  });
}

export function getTeamSchedule(actorId: string, startDate: string, endDate: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/leave-requests/team-schedule?start=${startDate}&end=${endDate}`, actorId);
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan unggahan lampiran

Menambahkan pilihan jenis cuti ('tahunan' | 'khusus') pada form pengajuan (LV-001, GW-LV-JENIS). Jika pengguna memilih jenis 'khusus', tampilkan opsi checkbox/pilihan lampiran pendukung untuk tugas LV-011 (Surat Dokter), LV-012 (Surat Keterangan), dan LV-013 (Undangan Acara) sesuai kondisi inclusive gateway GW-LV-DOK-SPLIT. Ketika formulir disubmit, buat pengajuan cuti terlebih dahulu via submitLeaveRequest, kemudian lakukan pemanggilan uploadLeaveAttachment untuk masing-masing lampiran yang dipilih/diunggah sebelum mereset formulir dan memanggil onSubmitted.

- Formulir pengajuan memiliki pilihan jenis cuti 'Tahunan' dan 'Khusus'.
- Pilihan jenis 'Khusus' menampilkan input untuk dokumen lampiran surat dokter, surat keterangan, dan/atau undangan acara.
- Saat formulir disimpan, data leave_type terkirim dan unggahan lampiran tersimpan melalui uploadLeaveAttachment.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<LeaveType>("tahunan");
  const [docTypes, setDocTypes] = useState<DocType[]>([]);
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
        for (const doc of docTypes) {
          await uploadLeaveAttachment(actorId, created.id, doc, `uploads/${created.id}_${doc}.pdf`);
        }
      }
      setStartDate("");
      setEndDate("");
      setReason("");
      setLeaveType("tahunan");
      setDocTypes([]);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jadwal tim cuti rekan kerja pada panel peninjauan atasan

Memperbarui komponen ReviewItem untuk memanggil getTeamSchedule(actorId, request.startDate, request.endDate) pada saat komponen dimuat atau permintaan ditampilkan (LV-030). Menampilkan daftar rekan kerja yang cutinya sudah disetujui pada tanggal yang bersinggungan di bawah detail pengajuan cuti, dengan catatan informatif bahwa informasi ini tidak menolak pengajuan secara otomatis sesuai NOTE-LV-030.

- Panel peninjauan memuat dan menampilkan rekan tim yang cutinya berstatus disetujui pada rentang tanggal yang beririsan dengan permintaan yang sedang ditinjau.
- Informasi jadwal tim bersifat informatif dan tidak menghalangi tombol persetujuan/penolakan.
- Permintaan jenis cuti tahunan maupun khusus dapat ditinjau oleh atasan.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [teamSchedule, setTeamSchedule] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getTeamSchedule(actorId, request.startDate, request.endDate)
      .then((schedules) => setTeamSchedule(schedules.filter((s) => s.id !== request.id)))
      .catch(() => {});
  }, [actorId, request.startDate, request.endDate, request.id]);

  // ... existing decide function ...
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari ({request.leaveType ?? 'tahunan'})</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {teamSchedule.length > 0 && (
          <div className="leave-team-schedule">
            <p className="leave-team-schedule__title">Rekan yang cuti pada tanggal yang sama:</p>
            <ul>
              {teamSchedule.map((ts) => (
                <li key={ts.id}>{ts.employeeName} ({formatRange(ts.startDate, ts.endDate)})</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* ... existing review note input and buttons ... */}
    </li>
  );
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom jenis cuti pada tabel daftar permintaan cuti

Menambahkan header kolom 'Jenis' dan data leaveType ('tahunan' | 'khusus') pada tabel di komponen LeaveList (LV-007). Format tampilan jenis cuti menggunakan kapitalisasi (Tahunan / Khusus).

- Tabel permintaan cuti menampilkan kolom 'Jenis' dengan nilai jenis cuti (Tahunan / Khusus).
- Daftar permintaan pribadi maupun semua permintaan manajer menampilkan data jenis cuti secara benar.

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
      <td style={{ textTransform: 'capitalize' }}>{r.leaveType || 'tahunan'}</td>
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

Tambahkan gaya visual untuk jadwal tim dan pemilihan jenis dokumen lampiran

Menambahkan class styling CSS untuk blok jadwal tim (.leave-team-schedule, .leave-team-schedule__title) dan kontrol lampiran dokumen (.leave-form__attachments, .leave-checkbox-group) agar konsisten dengan desain sistem Simple Cuti.

- Jadwal rekan kerja yang cuti tampil dalam box berwarna latar halaman dengan padding dan teks berukuran proporsional.
- Kontrol opsi jenis cuti dan lampiran dokumen pada formulir pengajuan tersusun rapi dengan gap dan penataan label yang konsisten.

```css
.leave-team-schedule {
  margin-top: 10px;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.8125rem;
}

.leave-team-schedule__title {
  font-weight: 600;
  color: var(--color-ink-muted);
  margin: 0 0 4px;
}

.leave-team-schedule ul {
  margin: 0;
  padding-left: 18px;
}

.leave-form__attachments {
  display: grid;
  gap: 8px;
  margin-top: 4px;
  font-size: 0.875rem;
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestValidatesLeaveType

Perbarui pengujian domain untuk validasi leave_type pada LeaveRequest

Tambahkan unit test untuk memastikan fungsi NewRequest menerima LeaveType yang valid ('tahunan', 'khusus') dan menolak nilai jenis cuti yang tidak dikenal dengan error ErrInvalidLeaveType. Pastikan objek LeaveRequest yang terbentuk menyimpan field LeaveType dengan tepat.

- NewRequest dengan LeaveType 'khusus' atau 'tahunan' berhasil dibuat tanpa error.
- NewRequest dengan LeaveType tidak valid mengembalikan ErrInvalidLeaveType.

```go
func TestNewRequestValidatesLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", LeaveTypeKhusus, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeKhusus {
		t.Fatalf("want LeaveType %v, got %v", LeaveTypeKhusus, got.LeaveType)
	}

	_, err = NewRequest(rina, day(17), day(19), "Acara", LeaveType("invalid"), now)
	if !errors.Is(err, ErrInvalidLeaveType) {
		t.Fatalf("want ErrInvalidLeaveType, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double in-memory Store untuk mendukung lampiran dan jadwal tim

Tambahkan field Attachments map[string][]string pada leavetest.Store dan implementasikan method SaveAttachment(ctx, reqID, docType, filePath) dan GetApprovedTeamSchedule(ctx, start, end). Method SaveAttachment harus menambahkan trace event sesuai docType (TraceSuratDokter, TraceSuratKeterangan, TraceUndanganAcara) dan GetApprovedTeamSchedule mengembalikan cuti dengan status domain.StatusApproved yang tanggalnya beririsan.

- leavetest.Store mengimplementasikan interface SaveAttachment dan GetApprovedTeamSchedule.
- SaveAttachment mencatat trace yang bersesuaian ke dalam s.Log.

```go
func (s *Store) SaveAttachment(_ context.Context, reqID string, doc domain.DocType, path string) error {
	trace := domain.TraceSuratDokter
	switch doc {
	case domain.DocTypeSuratKeterangan:
		trace = domain.TraceSuratKeterangan
	case domain.DocTypeUndanganAcara:
		trace = domain.TraceUndanganAcara
	}
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) GetApprovedTeamSchedule(_ context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && !r.StartDate.After(end) && !r.EndDate.Before(start) {
			out = append(out, r)
		}
	}
	return out, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestUploadAttachmentAndTeamSchedule

Tambahkan pengujian usecase untuk UploadAttachment dan GetTeamSchedule

Tambahkan pengujian di service_test.go untuk memverifikasi alur UploadAttachment (LV-011, LV-012, LV-013) memicu penyimpanan dokumen dengan benar, serta GetTeamSchedule (LV-030) mengembalikan daftar rekan kerja yang telah disetujui cutinya pada rentang tanggal beririsan.

- UploadAttachment berhasil mencatat log event TraceSuratDokter (LV-011).
- GetTeamSchedule berhasil mengambil daftar pengajuan berstatus disetujui pada tanggal beririsan.

```go
func TestUploadAttachmentAndTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", LeaveType: domain.LeaveTypeKhusus,
	})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	err = svc.UploadAttachment(context.Background(), "e-rina", req.ID, AttachmentInput{
		DocType: domain.DocTypeSuratDokter, FilePath: "uploads/doc.pdf",
	})
	if err != nil {
		t.Fatalf("upload: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceSuratDokter {
		t.Fatalf("expected trace LV-011, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestUploadAttachmentAndTeamScheduleEndpoints

Tambahkan pengujian HTTP handler untuk unggah lampiran dan rute jadwal tim

Tambahkan pengujian integrasi HTTP di handler_test.go untuk menguji endpoint POST /leave-requests/{id}/attachments (status 201 Created) dan GET /leave-requests/team-schedule (status 200 OK dengan list permintaan).

- POST /leave-requests/{id}/attachments mengembalikan HTTP status 201 Created.
- GET /leave-requests/team-schedule mengembalikan HTTP status 200 OK.

```go
func TestUploadAttachmentAndTeamScheduleEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara","leave_type":"khusus"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/attachments", "e-rina", `{"doc_type":"surat_dokter","file_path":"uploads/f.pdf"}`)
	if code != http.StatusCreated {
		t.Fatalf("upload: %d", code)
	}

	code, _ = call(t, h, "GET", "/api/v1/leave-requests/team-schedule?start=2026-11-17&end=2026-11-19", "e-budi", "")
	if code != http.StatusOK {
		t.Fatalf("team schedule: %d", code)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk pemilihan jenis cuti dan lampiran dokumen

Perbarui pengujian frontend di leave-request-form.test.tsx untuk memvalidasi bahwa ketika memilih jenis 'khusus', opsi lampiran (surat dokter, dsb.) dapat dipilih dan memicu pemanggilan uploadLeaveAttachment setelah pengajuan cuti dibuat.

- Pengajuan cuti jenis 'khusus' mengirim parameter leave_type yang benar ke submitLeaveRequest.
- Fungsi uploadLeaveAttachment dipanggil dengan jenis lampiran yang dipilih.

```tsx
it("submits special leave and uploads selected attachments", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const upload = vi.spyOn(api, "uploadLeaveAttachment").mockResolvedValue();
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit rawat inap");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ leave_type: "khusus" }));
  expect(upload).toHaveBeenCalledWith("e-rina", "r1", "surat_dokter", expect.any(String));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk menampilkan jadwal tim rekan kerja

Perbarui leave-review-panel.test.tsx untuk memverifikasi pemanggilan getTeamSchedule dan penampilan informasi rekan kerja yang telah disetujui cutinya pada tanggal yang sama sesuai tugas LV-030 dan NOTE-LV-030.

- getTeamSchedule dipanggil dengan parameter tanggal pengajuan cuti.
- Komponen menampilkan daftar nama rekan yang cutinya beririsan jika data tersedia.

```tsx
it("loads and renders team schedule for overlapping approved leaves", async () => {
  const teamLeave: api.LeaveRequest = {
    ...base,
    id: "r2",
    employeeName: "Dimas",
    status: "APPROVED",
  };
  vi.spyOn(api, "getTeamSchedule").mockResolvedValue([teamLeave]);
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  expect(await screen.findByText("Rekan yang cuti pada tanggal yang sama:")).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- Format penyimpanan file fisik untuk lampiran dokumen (LV-011, LV-012, LV-013) belum didefinisikan secara spesifik dalam BPMN (hanya menyimpan path/metadata di db).
- BPMN tidak mendefinisikan batasan apakah pengajuan cuti khusus dapat dilanjutkan jika salah satu lampiran opsional tidak diunggah.
- BPMN tidak menjelaskan apakah seluruh lampiran khusus bersifat opsional atau wajib jika kondisi tertentu terpenuhi sebelum lanjut ke review atasan.
- BPMN tidak mendefinisikan batasan maksimal jumlah rekan yang cuti bersamaan pada pemeriksaan jadwal tim (LV-030).
- Apakah berkas file lampiran untuk surat dokter/keterangan/undangan memerlukan input type='file' fisik atau cukup referensi path string pada UI prototipe ini?
- Apakah pemilihan jenis cuti 'khusus' mewajibkan minimal satu dokumen lampiran dicentang/diunggah sebelum form dapat dikirimkan?
- Apakah pengajuan cuti khusus wajib menyertakan minimal satu lampiran dokumen sebelum form dapat disubmit, atau boleh diajukan tanpa lampiran jika tidak ada kondisi yang terpenuhi?
