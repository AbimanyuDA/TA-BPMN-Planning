# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti, lampiran berkas, dan query bentrok jadwal

Menambahkan kolom leave_type pada tabel leave_requests ('tahunan', 'khusus') dengan nilai default 'tahunan'. Membuat tabel leave_attachments untuk menyimpan berkas lampiran yang diunggah karyawan (jenis berkas: 'surat_dokter', 'surat_keterangan', 'undangan_acara', sesuai LV-011, LV-012, LV-013) dengan relasi ke leave_requests. Menambahkan indeks untuk mempercepat pemeriksaan jadwal bentrok rekan kerja (LV-030).

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dieksekusi tanpa error.
- Kolom leave_type ada di tabel leave_requests dan membatasi input hanya 'tahunan' atau 'khusus'.
- Tabel leave_attachments terbuat dengan constraint relasi ke leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_leave_requests_overlap ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback skema untuk jenis cuti dan lampiran berkas

Menghapus tabel leave_attachments dan kolom leave_type pada leave_requests serta index idx_leave_requests_overlap.

- Migrasi 000003_leave_types_and_attachments.down.sql berhasil mengeksekusi rollback dan mengembalikan skema seperti versi 000002.

```sql
DROP INDEX IF EXISTS idx_leave_requests_overlap;
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store untuk mendukung leave_type, simpan lampiran, dan periksa jadwal tim bentrok

Perbarui selectRequest dan metode Create() pada Store postgres untuk menyertakan kolom leave_type dan menyisipkan entri lampiran (leave_attachments) jika ada dalam satu transaksi. Tambahkan fungsi/metode FindOverlappingApprovedLeaves(ctx, startDate, endDate, excludeEmployeeID) untuk query LV-030 guna menampilkan rekan satu tim yang cutinya sudah berstatus APPROVED pada rentang tanggal yang sama.

- Metode Create menyimpan nilai leave_type dan row ke tabel leave_attachments jika ada.
- Metode FindApprovedOverlaps berhasil mengambil daftar rekan yang cutinya APPROVED pada tanggal tumpang tindih.
- Tidak menyertakan pengajuan dari karyawan itu sendiri dalam daftar bentrok.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) FindApprovedOverlaps(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.OverlappingLeave, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
WHERE r.status = 'APPROVED'
  AND r.employee_id <> $1
  AND r.start_date <= $3 AND r.end_date >= $2`, excludeEmployeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find overlapping approved leaves: %w", err)
	}
	defer rows.Close()
	var res []domain.OverlappingLeave
	for rows.Next() {
		var o domain.OverlappingLeave
		if err := rows.Scan(&o.ID, &o.EmployeeID, &o.EmployeeName, &o.StartDate, &o.EndDate); err != nil {
			return nil, err
		}
		res = append(res, o)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain dan konstanta untuk mendukung jenis cuti dan lampiran berkas

Definisikan tipe LeaveType ('tahunan', 'khusus'), DocType ('surat_dokter', 'surat_keterangan', 'undangan_acara'), struct Attachment, dan struct OverlappingLeave. Tambahkan error domain baru: ErrInvalidLeaveType, ErrAttachmentRequired, ErrInvalidDocType. Perbarui NewRequest() untuk menerima jenis cuti dan daftar lampiran; jika leave_type == 'khusus', wajib memiliki minimal 1 lampiran valid (sesuai split/join GW-LV-DOK-SPLIT ke LV-011, LV-012, LV-013). Tambahkan trace constants untuk LV-011, LV-012, LV-013, LV-030.

- LeaveTypeTahunan bernilai 'tahunan' dan LeaveTypeKhusus bernilai 'khusus'.
- NewRequest menghasilkan ErrAttachmentRequired jika jenis cuti khusus diajukan tanpa lampiran berkas.
- Struct OverlappingLeave tersedia untuk menampung data rekan kerja yang cutinya bertabrakan (LV-030).

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

type DocType string

const (
	DocSuratDokter     DocType = "surat_dokter"
	DocSuratKeterangan DocType = "surat_keterangan"
	DocUndanganAcara   DocType = "undangan_acara"
)

type Attachment struct {
	DocType  DocType `json:"doc_type"`
	FilePath string  `json:"file_path"`
}

type OverlappingLeave struct {
	ID           string    `json:"id"`
	EmployeeID   string    `json:"employee_id"`
	EmployeeName string    `json:"employee_name"`
	StartDate    time.Time `json:"start_date"`
	EndDate      time.Time `json:"end_date"`
}

var (
	ErrInvalidLeaveType  = errors.New("invalid leave type")
	ErrAttachmentRequired = errors.New("attachment required for special leave")
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput, Service.Submit, dan tambahkan GetOverlappingLeaves untuk LV-030

Perbarui struct SubmitInput dengan field LeaveType (string) dan Attachments ([]domain.Attachment). Pada Service.Submit, validasi dan teruskan leave_type serta lampiran ke domain.NewRequest dan Store.Create. Tambahkan method GetOverlappingLeaves(ctx, startDate, endDate, excludeEmployeeID) yang memanggil Store.FindApprovedOverlaps untuk mendukung pemeriksaan jadwal tim rekan kerja (LV-030).

- SubmitInput menerima leave_type dan daftar lampiran attachments.
- CheckScheduleOverlap mem-parse tanggal dan mengembalikan daftar rekan kerja yang cutinya disetujui pada periode tersebut.
- Unit test pada service_test.go mengonfirmasi pemanggilan Create dengan leave_type dan lampiran yang sesuai.

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	Reason      string              `json:"reason"`
	LeaveType   string              `json:"leave_type"`
	Attachments []domain.Attachment `json:"attachments,omitempty"`
}

func (s Service) CheckScheduleOverlap(ctx context.Context, startStr, endStr, excludeEmployeeID string) ([]domain.OverlappingLeave, error) {
	start, err1 := time.Parse(time.DateOnly, startStr)
	end, err2 := time.Parse(time.DateOnly, endStr)
	if err1 != nil || err2 != nil {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedOverlaps(ctx, start, end, excludeEmployeeID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui HTTP handler untuk mapping error baru dan daftarkan endpoint periksa jadwal overlap

Tambahkan error mapping pada tabel failures untuk ErrInvalidLeaveType dan ErrAttachmentRequired ke HTTP 400 Bad Request. Daftarkan endpoint GET /leave-requests/schedule-overlaps yang memanggil Service.CheckScheduleOverlap dengan query parameter start_date dan end_date untuk LV-030.

- Request cuti khusus tanpa berkas lampiran menghasilkan status 400 dengan kode ATTACHMENT_REQUIRED.
- Endpoint GET /leave-requests/schedule-overlaps mengembalikan status 200 dan daftar rekan kerja yang bentrok.
- Pengajuan cuti tahunan dan khusus ter-decode dan diteruskan dengan benar melalui POST /leave-requests.

```go
failures = append(failures, []failure{
	{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"INVALID_LEAVE_TYPE", "Jenis cuti tidak valid."}},
	{domain.ErrAttachmentRequired, http.StatusBadRequest, problem{"ATTACHMENT_REQUIRED", "Lampiran berkas wajib diunggah untuk cuti khusus."}},
}...)

// Pada Register(mux *http.ServeMux):
mux.HandleFunc("GET /leave-requests/schedule-overlaps", h.scheduleOverlaps)

func (h Handler) scheduleOverlaps(w http.ResponseWriter, r *http.Request) {
	start := r.URL.Query().Get("start_date")
	end := r.URL.Query().Get("end_date")
	overlaps, err := h.Service.CheckScheduleOverlap(r.Context(), start, end, actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": overlaps})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui interface request dan fungsi API frontend untuk mendukung jenis cuti, lampiran, dan periksa jadwal

Perbarui type LeaveRequestInput untuk menyertakan `leave_type: 'tahunan' | 'khusus'` dan `attachments?: Array<{ doc_type: 'surat_dokter' | 'surat_keterangan' | 'undangan_acara'; file_path: string }>`. Buat interface OverlappingLeave dan tambahkan fungsi `checkScheduleOverlaps(actorId: string, startDate: string, endDate: string): Promise<OverlappingLeave[]>` yang memanggil endpoint GET /leave-requests/schedule-overlaps.

- LeaveRequestInput mendukung opsi leave_type dan daftar lampiran attachments.
- Fungsi checkScheduleOverlaps mengirimkan query parameter start_date dan end_date dengan header x-actor-id.
- Type definitions selaras dengan skema database dan response Go handler.

```ts
export interface LeaveAttachmentInput {
  doc_type: 'surat_dokter' | 'surat_keterangan' | 'undangan_acara';
  file_path: string;
}

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: 'tahunan' | 'khusus';
  attachments?: LeaveAttachmentInput[];
}

export interface OverlappingLeave {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
}

export function checkScheduleOverlaps(actorId: string, startDate: string, endDate: string): Promise<OverlappingLeave[]> {
  return api<OverlappingLeave[]>(`/leave-requests/schedule-overlaps?start_date=${startDate}&end_date=${endDate}`, actorId);
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk pilihan jenis cuti, unggah lampiran, dan panel jadwal rekan bentrok

Tambahkan kelas styling CSS di frontend/features/leave/leave.css untuk mendukung field jenis cuti (GW-LV-JENIS), opsi dokumen lampiran berkas (GW-LV-DOK-SPLIT, LV-011, LV-012, LV-013), indikator jenis cuti pada tabel/daftar, serta komponen peringatan/tampilan daftar bentrok jadwal rekan kerja (LV-030).

- Kelas `.leave-form__attachments`, `.leave-form__attachment-item`, `.leave-overlap-alert`, dan `.leave-badge` didefinisikan di frontend/features/leave/leave.css tanpa merusak tampilan CSS lainnya.

```css
/* Jenis cuti & Lampiran (LV-011, LV-012, LV-013) */
.leave-form__attachments {
  display: grid;
  gap: 8px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px dashed var(--color-line);
}

.leave-form__attachment-item {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}

/* Tampilan bentrok jadwal rekan kerja (LV-030) */
.leave-overlap-alert {
  margin: 8px 0;
  padding: 10px 12px;
  background: var(--color-pending-bg);
  border: 1px solid var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
  color: var(--color-pending);
}

.leave-overlap-alert ul {
  margin: 4px 0 0 16px;
  padding: 0;
}

.leave-badge {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  font-size: 0.75rem;
  border-radius: 4px;
  background: var(--color-line);
  color: var(--color-ink-muted);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan pilihan jenis cuti dan input berkas lampiran

Perbarui komponen LeaveRequestForm agar karyawan dapat memilih jenis cuti ('tahunan' atau 'khusus') sesuai GW-LV-JENIS. Jika jenis 'khusus' dipilih, tampilkan pilihan berkas lampiran sesuai GW-LV-DOK-SPLIT (LV-011 'surat_dokter', LV-012 'surat_keterangan', LV-013 'undangan_acara'). Validasi bahwa setidaknya satu lampiran harus diisi jika memilih cuti khusus sebelum mengirim payload ke submitLeaveRequest.

- Formulir menyertakan select/input untuk jenis cuti ('tahunan' dan 'khusus'). Default bernilai 'tahunan'.
- Jika jenis cuti 'khusus' dipilih, input berkas untuk surat dokter, surat keterangan, dan undangan acara ditampilkan.
- Jika cuti khusus disubmit tanpa mengisi salah satu lampiran, proses submit dicegah dan pesan error validasi ditampilkan.
- Saat pengiriman berhasil, payload yang dikirim ke submitLeaveRequest menyertakan `leave_type` dan `attachments`.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [suratDokter, setSuratDokter] = useState("");
  const [suratKeterangan, setSuratKeterangan] = useState("");
  const [undanganAcara, setUndanganAcara] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    const attachments: Array<{ doc_type: "surat_dokter" | "surat_keterangan" | "undangan_acara"; file_path: string }> = [];
    if (leaveType === "khusus") {
      if (suratDokter.trim()) attachments.push({ doc_type: "surat_dokter", file_path: suratDokter.trim() });
      if (suratKeterangan.trim()) attachments.push({ doc_type: "surat_keterangan", file_path: suratKeterangan.trim() });
      if (undanganAcara.trim()) attachments.push({ doc_type: "undangan_acara", file_path: undanganAcara.trim() });
      if (attachments.length === 0) {
        setError("Minimal satu lampiran wajib diunggah untuk cuti khusus.");
        return;
      }
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leave_type: leaveType, attachments });
      setStartDate(""); setEndDate(""); setReason(""); setSuratDokter(""); setSuratKeterangan(""); setUndanganAcara("");
      onSubmitted(created);
    } catch (e) { setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi."); }
    finally { setSending(false); }
  }
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jadwal rekan kerja yang bentrok pada item peninjauan cuti atasan

Perbarui komponen ReviewItem di frontend/features/leave/leave-review-panel.tsx agar memanggil `checkScheduleOverlaps` untuk memeriksa jadwal cuti rekan kerja yang sudah disetujui pada rentang tanggal yang sama (LV-030). Tampilkan daftar rekan kerja yang cutinya beririsan jika ada, serta tampilkan jenis cuti pengajuan tersebut. Catat sesuai NOTE-LV-030 bahwa keberadaan cuti beririsan tidak otomatis menolak pengajuan.

- ReviewItem menampilkan badge jenis cuti ('Cuti Khusus' / 'Cuti Tahunan').
- Untuk pengajuan cuti, komponen memuat daftar bentrok jadwal rekan kerja dengan memanggil `checkScheduleOverlaps`.
- Jika ada rekan yang cutinya disetujui di tanggal yang sama, daftar nama dan tanggal cuti rekan ditampilkan sebagai peringatan tanpa memblokir tombol Setujui atau Tolak.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [overlaps, setOverlaps] = useState<OverlappingLeave[]>([]);
  const noteId = `note-${request.id}`;

  useEffect(() => {
    if (request.leaveType === "tahunan") {
      checkScheduleOverlaps(actorId, request.startDate, request.endDate)
        .then(setOverlaps)
        .catch(() => {});
    }
  }, [actorId, request.startDate, request.endDate, request.leaveType]);

  // ... existing decide function ...

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari
          <span className="leave-badge">{request.leaveType === "khusus" ? "Cuti Khusus" : "Cuti Tahunan"}</span>
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {overlaps.length > 0 && (
          <div className="leave-overlap-alert">
            <strong>Jadwal bentrok:</strong> {overlaps.length} rekan sedang cuti di periode ini:
            <ul>
              {overlaps.map((o) => (
                <li key={o.id}>{o.employee_name} ({formatRange(o.start_date, o.end_date)})</li>
              ))}
            </ul>
          </div>
        )}
      </div>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan jenis cuti pada tabel riwayat permintaan cuti

Perbarui tabel LeaveList pada frontend/features/leave/leave-list.tsx untuk menambahkan kolom 'Jenis' atau menampilkan label jenis cuti ('Tahunan'/'Khusus') pada setiap baris permintaan cuti.

- Kolom 'Jenis' muncul pada header tabel `LeaveList`.
- Setiap baris menampilkan jenis cuti ('Tahunan' atau 'Khusus') sesuai dengan data properti `leaveType` pada objek request.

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
      <td><span className="leave-badge">{r.leaveType === "khusus" ? "Khusus" : "Tahunan"}</span></td>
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

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk validasi jenis cuti dan lampiran berkas

Perbarui pemanggilan fungsi NewRequest pada file test domain agar menyertakan parameter jenis cuti dan lampiran dokumen sesuai perubahan model domain. Tambahkan skenario pengetesan untuk jenis cuti khusus: jika jenis cuti 'khusus' diajukan tanpa lampiran berkas, NewRequest harus mengembalikan ErrAttachmentRequired. Tambahkan juga kasus uji untuk jenis cuti yang tidak valid (ErrInvalidLeaveType). Pastikan pengajuan cuti khusus dengan setidaknya satu lampiran valid berhasil dibuat.

- Semua panggilan NewRequest yang ada diperbarui dengan menyertakan leave_type dan lampiran dokumen.
- Pengujian memverifikasi bahwa pengajuan cuti khusus tanpa lampiran mengembalikan domain.ErrAttachmentRequired.
- Pengujian memverifikasi bahwa pengajuan cuti khusus dengan satu atau lebih lampiran valid berhasil dibuat.

```go
func TestNewRequestLeaveTypesAndAttachments(t *testing.T) {
	// Cuti tahunan tanpa lampiran valid
	reqTahunan, err := NewRequest(rina, day(17), day(19), "Liburan", LeaveTypeTahunan, nil, now)
	if err != nil || reqTahunan.LeaveType != LeaveTypeTahunan {
		t.Fatalf("cuti tahunan valid gagal: %v", err)
	}

	// Cuti khusus tanpa lampiran harus ditolak
	_, err = NewRequest(rina, day(17), day(19), "Sakit keras", LeaveTypeKhusus, nil, now)
	if !errors.Is(err, ErrAttachmentRequired) {
		t.Fatalf("want ErrAttachmentRequired, got %v", err)
	}

	// Cuti khusus dengan lampiran valid
	attachments := []Attachment{{DocType: DocSuratDokter, FilePath: "/docs/surat.pdf"}}
	reqKhusus, err := NewRequest(rina, day(17), day(19), "Sakit keras", LeaveTypeKhusus, attachments, now)
	if err != nil || len(reqKhusus.Attachments) != 1 {
		t.Fatalf("cuti khusus dengan lampiran gagal: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store leavetest untuk mendukung query bentrok jadwal

Perbarui in-memory Store pada paket leavetest agar mengimplementasikan metode FindApprovedOverlaps(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.OverlappingLeave, error). Metode ini menyaring daftar permintaan cuti berstatus APPROVED di map Saved yang rentang tanggalnya beririsan dengan [start, end] dan bukan milik excludeEmployeeID.

- Store leavetest memiliki metode FindApprovedOverlaps dengan tanda tangan yang sesuai kontrak interface store.
- Metode hanya mengembalikan entri dengan status domain.StatusApproved dan employee_id yang berbeda dari excludeEmployeeID serta rentang tanggal beririsan.

```go
func (s *Store) FindApprovedOverlaps(_ context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.OverlappingLeave, error) {
	var res []domain.OverlappingLeave
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && r.EmployeeID != excludeEmployeeID {
			if !r.StartDate.After(end) && !r.EndDate.Before(start) {
				emp := s.People[r.EmployeeID]
				res = append(res, domain.OverlappingLeave{
					ID:           r.ID,
					EmployeeID:   r.EmployeeID,
					EmployeeName: emp.Name,
					StartDate:    r.StartDate,
					EndDate:      r.EndDate,
				})
			}
		}
	}
	return res, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui pengujian service pengajuan dan tambahkan pengujian CheckScheduleOverlap

Perbarui variabel input pada service_test.go agar menyertakan LeaveType ('tahunan'). Tambahkan fungsi pengujian TestCheckScheduleOverlap untuk memverifikasi LV-030: simpan cuti berstatus APPROVED milik karyawan lain di store leavetest, lalu panggil Service.CheckScheduleOverlap dan pastikan data bentrok berhasil dikembalikan dengan benar tanpa menimbulkan penolakan.

- Unit test pengajuan cuti yang ada berhasil dijalankan dengan input jenis cuti baru.
- TestCheckScheduleOverlap berhasil menemukan cuti rekan kerja berstatus APPROVED yang bertabrakan pada rentang tanggal pengajuan.
- TestCheckScheduleOverlap mengabaikan cuti milik pemohon itu sendiri (excludeEmployeeID).

```go
func TestCheckScheduleOverlap(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Simpan pengajuan cuti Dimas yang sudah approved
	store.Saved["r-dimas"] = domain.LeaveRequest{
		ID:         "r-dimas",
		EmployeeID: "e-dimas",
		StartDate:  time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
		EndDate:    time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC),
		Status:     domain.StatusApproved,
	}

	overlaps, err := svc.CheckScheduleOverlap(context.Background(), "2026-11-17", "2026-11-19", "e-rina")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(overlaps) != 1 || overlaps[0].EmployeeID != "e-dimas" {
		t.Fatalf("expected overlap with dimas, got %+v", overlaps)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk validasi jenis cuti, lampiran, dan endpoint schedule-overlaps

Perbarui payload submit di TestSubmitThenApprove untuk menyertakan jenis cuti 'tahunan'. Tambahkan fungsi pengujian TestScheduleOverlapsEndpoint yang memanggil GET /api/v1/leave-requests/schedule-overlaps?start_date=2026-11-17&end_date=2026-11-19 dengan header X-Actor-Id, lalu memastikan respons mengembalikan status 200 OK beserta daftar rekan kerja yang cutinya bentrok (LV-030). Tambahkan pula uji error response 400 Bad Request jika jenis cuti tidak valid atau cuti khusus tanpa lampiran.

- Endpoint GET /api/v1/leave-requests/schedule-overlaps teruji mengembalikan 200 OK dan data overlap yang sesuai.
- Pengujian HTTP handler memvalidasi error 400 Bad Request ketika pengajuan cuti khusus tidak menyertakan lampiran berkas.

```go
func TestScheduleOverlapsEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	store.Saved["r-dimas"] = domain.LeaveRequest{
		ID:         "r-dimas",
		EmployeeID: "e-dimas",
		StartDate:  time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
		EndDate:    time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC),
		Status:     domain.StatusApproved,
	}

	code, body := call(t, h, "GET", "/api/v1/leave-requests/schedule-overlaps?start_date=2026-11-17&end_date=2026-11-19", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d: %v", code, body)
	}
	data := body["data"].([]any)
	if len(data) != 1 {
		t.Fatalf("expected 1 overlap, got %d", len(data))
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api

Perbarui unit test lib/api.ts untuk fungsi checkScheduleOverlaps

Tambahkan unit test di frontend/lib/api.test.ts untuk menguji pemanggilan fungsi `checkScheduleOverlaps`. Pastikan fungsi melakukan HTTP GET ke `/leave-requests/schedule-overlaps?start_date=...&end_date=...` dengan header `X-Actor-Id` dan mengembalikan array data objek OverlappingLeave.

- Fungsi checkScheduleOverlaps teruji memanggil URL yang tepat dengan query parameter start_date dan end_date.
- Header X-Actor-Id terkirim sesuai dengan parameter actorId yang diberikan.

```typescript
import { checkScheduleOverlaps } from "./api";

it("calls schedule-overlaps endpoint with dates and actor header", async () => {
  const fetchMock = reply(200, {
    data: [{ id: "r2", employee_id: "e-dimas", employee_name: "Dimas", start_date: "2026-11-18", end_date: "2026-11-20" }],
  });

  const overlaps = await checkScheduleOverlaps("e-rina", "2026-11-17", "2026-11-19");

  expect(overlaps).toHaveLength(1);
  expect(overlaps[0].employee_name).toBe("Dimas");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/schedule-overlaps?start_date=2026-11-17&end_date=2026-11-19");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui pengujian LeaveRequestForm untuk jenis cuti dan unggah lampiran berkas

Perbarui unit test LeaveRequestForm untuk memverifikasi pemilihan jenis cuti 'khusus'. Uji bahwa jika jenis cuti 'khusus' dipilih namun tidak ada berkas dokumen (surat dokter / keterangan / undangan acara) yang diisi, form menampilkan pesan error tanpa memanggil API. Uji pula bahwa saat jenis 'khusus' dipilih dan lampiran diisi, submitLeaveRequest dipanggil dengan payload yang menyertakan array attachments yang valid.

- Test memastikan form menolak pengajuan cuti khusus yang tidak melampirkan berkas.
- Test memastikan form berhasil mengirim leave_type dan lampiran dokumen saat cuti khusus diisi dengan benar.

```tsx
it("requires at least one attachment when special leave is selected", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Minimal satu lampiran wajib diunggah untuk cuti khusus.");
  expect(submit).not.toHaveBeenCalled();
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk menampilkan jadwal rekan yang bentrok

Tambahkan skenario pengujian pada frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi LV-030. Mock fungsi `api.checkScheduleOverlaps` agar mengembalikan daftar rekan kerja yang jadwal cutinya beririsan, render komponen dengan permintaan cuti tahunan, dan verifikasi bahwa elemen alert bentrok jadwal muncul dengan nama rekan terkait serta tombol persetujuan tetap dapat diklik tanpa menolak pengajuan.

- Komponen teruji menampilkan pesan peringatan bentrok jadwal beserta nama rekan kerja ketika checkScheduleOverlaps mengembalikan data.
- Komponen memverifikasi bahwa pengajuan tetap dapat disetujui meskipun ada jadwal yang bentrok.

```tsx
it("displays overlapping colleagues on review item without blocking approval", async () => {
  const overlaps = [{
    id: "r2",
    employee_id: "e-dimas",
    employee_name: "Dimas",
    start_date: "2026-11-18T00:00:00Z",
    end_date: "2026-11-19T00:00:00Z",
  }];
  vi.spyOn(api, "checkScheduleOverlaps").mockResolvedValue(overlaps);
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const reqWithTahunan = { ...base, leaveType: "tahunan" as const };

  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithTahunan]} onDecided={vi.fn()} />);

  expect(await screen.findByText(/Jadwal bentrok:/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
});
```

## Risiko

- BPMN tidak mendefinisikan batasan format dan ukuran file lampiran untuk LV-011, LV-012, dan LV-013, serta apakah semua lampiran bersifat wajib jika kondisi terpenuhi.
- BPMN menyebutkan 'Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama' pada LV-030, namun definisi 'rekan tim' tidak memiliki struktur relasi departemen/tim di skema employees saat ini (semua employee dianggap berada dalam lingkup jadwal yang sama).
- Format penyimpanan fisik/unggah file dokumen untuk file_path (misal S3 / local multipart storage) belum dispesifikasikan dalam BPMN, sehingga untuk saat ini endpoint menerima referensi path string yang telah diunggah.
- BPMN memodelkan GW-LV-DOK-SPLIT sebagai inclusive gateway dengan kondisi masing-masing jenis dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga). Apakah formulir perlu membatasi format dan ukuran file lampiran sebelum diunggah?
- Apakah pemeriksaan jadwal rekan kerja yang bentrok (LV-030) hanya berlaku untuk satu departemen/tim atau seluruh perusahaan? BPMN tidak merinci kriteria keanggotaan tim.
