# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Tambah kolom jenis cuti dan tabel lampiran dokumen pengajuan cuti

Buat migrasi SQL baru (000003_leave_types_and_attachments.up.sql) untuk menambahkan kolom leave_type pada tabel leave_requests dengan nilai default 'tahunan' dan batasan CHECK ('tahunan', 'khusus'). Buat tabel baru leave_attachments untuk menyimpan lampiran dokumen pengajuan cuti khusus (jenis dokumen: surat dokter, surat keterangan, undangan acara) yang merujuk pada tabel leave_requests.

- Kolom leave_type berhasil ditambahkan ke leave_requests dengan nilai default 'tahunan'.
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests dan check constraint untuk doc_type.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus'));

CREATE TABLE leave_attachments (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('surat_dokter', 'surat_keterangan', 'undangan_acara')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL
);
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Rollback kolom jenis cuti dan tabel lampiran dokumen

Buat migrasi down untuk menghapus tabel leave_attachments dan kolom leave_type dari tabel leave_requests.

- Perintah migrate down untuk migrasi versi 3 berhasil dieksekusi tanpa error.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store.Create dan query SELECT untuk menyertakan leave_type dan query rekan cuti

Perbarui konstanta selectRequest dan metode Create di Store agar menyertakan kolom leave_type saat insert dan read. Tambahkan fungsi FindApprovedPeersOnDates untuk LV-030 (memeriksa jadwal tim) yang mengambil daftar cuti rekan kerja berstatus 'APPROVED' yang bersinggungan tanggalnya.

- Insert pengajuan baru berhasil menyimpan nilai leave_type.
- Metode FindApprovedPeersOnDates mengembalikan cuti berstatus APPROVED milik pegawai lain yang tanggalnya beririsan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at, r.leave_type
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// FindApprovedPeersOnDates implements LV-030: checks approved overlapping leaves
func (s Store) FindApprovedPeersOnDates(ctx context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest + `
WHERE r.employee_id <> $1 AND r.status = 'APPROVED'
  AND r.start_date <= $3 AND r.end_date >= $2`, employeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved peers: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveType

Definisikan tipe dan validasi LeaveType serta field pada entitas LeaveRequest

Tambahkan tipe LeaveType dengan nilai LeaveTypeTahunan ('tahunan') dan LeaveTypeKhusus ('khusus'). Tambahkan konstanta error ErrInvalidLeaveType. Perbarui struct LeaveRequest agar memiliki field LeaveType string. Perbarui fungsi NewRequest untuk menerima parameter leaveType string dan memvalidasinya (hanya boleh 'tahunan' atau 'khusus', default ke 'tahunan' jika kosong).

- LeaveTypeTahunan bernilai 'tahunan' dan LeaveTypeKhusus bernilai 'khusus'.
- NewRequest menghasilkan ErrInvalidLeaveType jika jenis cuti bukan 'tahunan' atau 'khusus'.
- NewRequest mengatur default jenis cuti ke 'tahunan' jika kosong.

```go
type LeaveType string

const (
	LeaveTypeTahunan LeaveType = "tahunan"
	LeaveTypeKhusus  LeaveType = "khusus"
)

var ErrInvalidLeaveType = errors.New("leave type is invalid")

// Pada LeaveRequest tambahkan field LeaveType
type LeaveRequest struct {
	// ... field yang sudah ada
	LeaveType string `json:"leave_type"`
}

// Update NewRequest signature dan validasi
func NewRequest(employee Employee, start, end time.Time, reason, leaveType string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == "" {
		leaveType = string(LeaveTypeTahunan)
	}
	if leaveType != string(LeaveTypeTahunan) && leaveType != string(LeaveTypeKhusus) {
		return LeaveRequest{}, ErrInvalidLeaveType
	}
	// ... validasi tanggal dan alasan
	return LeaveRequest{
		// ...
		LeaveType:    leaveType,
		CreatedAt:    now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput, Service.Submit, dan tambahkan query CheckTeamSchedule

Perbarui SubmitInput untuk menyertakan field LeaveType string. Perbarui metode Submit untuk meneruskan in.LeaveType ke domain.NewRequest. Tambahkan metode CheckTeamSchedule(ctx context.Context, actorID string, reqID string) ([]domain.LeaveRequest, error) yang memanggil s.Store.FindApprovedPeersOnDates untuk memverifikasi rekan kerja yang sedang cuti pada tanggal yang sama tanpa membatalkan pengajuan (LV-030).

- Submit menerima input leave_type dan berhasil menyimpan permintaan cuti dengan leave_type.
- CheckTeamSchedule memanggil FindApprovedPeersOnDates di Store dan mengembalikan daftar cuti rekan yang disetujui.

```go
type SubmitInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
	Reason    string `json:"reason"`
	LeaveType string `json:"leave_type"`
}

// Pada Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}

// CheckTeamSchedule implements LV-030
func (s Service) CheckTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.FindApprovedPeersOnDates(ctx, actorID, start, end)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan error ErrInvalidLeaveType dan endpoint pemeriksaan jadwal tim LV-030

Tambahkan mapping ErrInvalidLeaveType pada daftar failures dengan kode HTTP 400 Bad Request dan pesan masalah yang relevan. Daftarkan endpoint baru `GET /leave-requests/peers` atau penanganan pemeriksaan rekan cuti untuk memfasilitasi LV-030.

- Request dengan jenis cuti invalid mengembalikan 400 dengan code 'INVALID_LEAVE_TYPE'.
- GET /leave-requests/peers mengembalikan data daftar rekan kerja cuti berstatus APPROVED pada rentang tanggal.

```go
// Pada failures mapping:
{domain.ErrInvalidLeaveType, http.StatusBadRequest, problem{"INVALID_LEAVE_TYPE", "Jenis cuti tidak valid."}},

// Tambahkan route dan handler peersOnSchedule
func (h Handler) Register(mux *http.ServeMux) {
	// route yang sudah ada...
	mux.HandleFunc("GET /leave-requests/peers", h.checkPeers)
}

func (h Handler) checkPeers(w http.ResponseWriter, r *http.Request) {
	startStr := r.URL.Query().Get("start_date")
	endStr := r.URL.Query().Get("end_date")
	start, err1 := time.Parse(time.DateOnly, startStr)
	end, err2 := time.Parse(time.DateOnly, endStr)
	if err1 != nil || err2 != nil {
		respond(w, http.StatusBadRequest, problem{"BAD_DATE", "Format tanggal tidak valid."})
		return
	}
	peers, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": peers})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequestInput, tipe LeaveRequest, dan tambahkan fungsi fetchTeamSchedule

Tambahkan field opsional `leave_type?: 'tahunan' | 'khusus'` pada LeaveRequestInput dan `leave_type: 'tahunan' | 'khusus'` pada interface LeaveRequest di TypeScript client. Tambahkan fungsi `fetchTeamSchedule(actorId: string, startDate: string, endDate: string)` untuk memanggil endpoint rekan cuti LV-030.

- submitLeaveRequest dapat mengirimkan properti leave_type.
- fetchTeamSchedule memanggil endpoint /leave-requests/peers dengan parameter start_date dan end_date yang benar.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: 'tahunan' | 'khusus';
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  leave_type: 'tahunan' | 'khusus';
  // ... field lainnya
}

/** LV-030 Periksa jadwal tim */
export function fetchTeamSchedule(actorId: string, startDate: string, endDate: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/leave-requests/peers?start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`, actorId);
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan pemilihan jenis cuti dan input lampiran dokumen cuti khusus

Perbarui komponen formulir pengajuan cuti (LV-001, GW-LV-JENIS, GW-LV-DOK-SPLIT, LV-011, LV-012, LV-013) untuk mendukung pemilihan jenis cuti ('tahunan' atau 'khusus'). Jika jenis cuti adalah 'khusus', tampilkan opsi checklist/input berkas untuk dokumen pendukung: 'surat_dokter' (LV-011), 'surat_keterangan' (LV-012), dan 'undangan_acara' (LV-013). Kirimkan nilai leave_type ke fungsi submitLeaveRequest.

- Pengguna dapat memilih jenis cuti antara 'Tahunan' dan 'Khusus'.
- Formulir menyertakan pilihan dokumen (surat dokter, surat keterangan, undangan acara) saat jenis cuti 'Khusus' dipilih.
- submitLeaveRequest dipanggil dengan payload yang menyertakan leave_type ('tahunan' atau 'khusus').

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [docTypes, setDocTypes] = useState<string[]>([]);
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
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        leave_type: leaveType
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setLeaveType("tahunan");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan jenis cuti pada tabel daftar permintaan cuti

Perbarui LeaveList untuk menambahkan kolom 'Jenis' pada tabel permintaan cuti sehingga pemohon dan atasan dapat melihat apakah permohonan merupakan cuti tahunan atau cuti khusus.

- Kolom header 'Jenis' tampil di tabel permintaan cuti.
- Setiap baris menampilkan label 'Tahunan' atau 'Khusus' sesuai nilai r.leave_type.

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
      <td><span className="leave-type-tag">{r.leave_type === "khusus" ? "Khusus" : "Tahunan"}</span></td>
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

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jadwal rekan tim yang bersinggungan dan jenis cuti pada panel peninjauan atasan

Perbarui ReviewItem di LeaveReviewPanel untuk memanggil fetchTeamSchedule(actorId, request.startDate, request.endDate) saat memuat item review (LV-030). Tampilkan daftar rekan kerja yang sudah disetujui cutinya di tanggal yang sama sebagai informasi bagi manajer, serta tampilkan label jenis cuti pengajuan.

- fetchTeamSchedule dipanggil dengan parameter actorId, startDate, dan endDate permintaan cuti.
- Jika ada rekan dengan cuti disetujui pada tanggal tersebut, daftar nama rekan ditampilkan di bawah detail permohonan.
- Label jenis cuti ('Tahunan' atau 'Khusus') ditampilkan pada rincian permohonan yang ditinjau.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [peers, setPeers] = useState<LeaveRequest[]>([]);

  useEffect(() => {
    fetchTeamSchedule(actorId, request.startDate, request.endDate)
      .then(setPeers)
      .catch(() => {});
  }, [actorId, request.startDate, request.endDate]);

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">
          {request.employeeName} · {request.days} hari ({request.leave_type === "khusus" ? "Khusus" : "Tahunan"})
        </p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
        {peers.length > 0 && (
          <div className="leave-review__peers">
            <p className="leave-review__peers-title">Rekan yang cuti pada tanggal ini:</p>
            <ul>
              {peers.map((p) => (
                <li key={p.id}>{p.employeeName} ({formatRange(p.startDate, p.endDate)})</li>
              ))}
            </ul>
          </div>
        )}
      </div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk tag jenis cuti, opsi lampiran, dan jadwal rekan tim

Tambahkan selector CSS untuk kelas .leave-type-tag, kontainer opsi lampiran khusus (.leave-form__attachments), serta blok info rekan kerja yang bentrok (.leave-review__peers) agar konsisten dengan desain Simple Cuti.

- Kelas .leave-type-tag dan .leave-form__attachments terdefinisi dan dapat diaplikasikan pada formulir cuti.
- Kelas .leave-review__peers memiliki background dan teks yang rapi dan kontras sesuai tema aplikasi.

```css
.leave-type-tag {
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 500;
  color: var(--color-ink-muted);
  text-transform: capitalize;
}

.leave-form__attachments {
  display: grid;
  gap: 8px;
  padding: 10px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px dashed var(--color-line);
}

.leave-review__peers {
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-size: 0.875rem;
}

.leave-review__peers-title {
  font-weight: 600;
  margin-bottom: 4px;
}

.leave-review__peers ul {
  margin: 0;
  padding-left: 18px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui pengujian domain NewRequest untuk validasi dan penanganan LeaveType

Perbarui pemanggilan `NewRequest` pada pengujian unit domain agar menyertakan parameter `leaveType` (misalnya `string(LeaveTypeTahunan)` atau string kosong). Tambahkan pengujian untuk memastikan nilai default `LeaveTypeTahunan` diterapkan saat `leaveType` kosong, serta pastikan `ErrInvalidLeaveType` dikembalikan ketika `leaveType` bukan 'tahunan' atau 'khusus'.

- Pengujian unit `TestNewRequestCountsDaysInclusive`, `TestNewRequestRejectsBadInput`, dan `TestOnlyEmployeesSubmit` dapat terkompilasi dan lulus.
- `NewRequest` mengembalikan `ErrInvalidLeaveType` saat `leaveType` tidak valid.

```go
func TestNewRequestLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", "khusus", now)
	if err != nil || got.LeaveType != "khusus" {
		t.Fatalf("want khusus, got %v (%v)", got.LeaveType, err)
	}
	_, err = NewRequest(rina, day(17), day(19), "Acara keluarga", "invalid_type", now)
	if !errors.Is(err, ErrInvalidLeaveType) {
		t.Fatalf("want ErrInvalidLeaveType, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · FindApprovedPeersOnDates

Tambahkan mock FindApprovedPeersOnDates pada leavetest.Store

Implementasikan metode `FindApprovedPeersOnDates(ctx context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error)` pada struct `leavetest.Store` untuk mendukung pengujian usecase dan handler LV-030 secara in-memory.

- Objek `leavetest.Store` mengimplementasikan metode `FindApprovedPeersOnDates`.
- Mengembalikan daftar cuti rekan yang disetujui (`domain.StatusApproved`) pada rentang tanggal yang bersinggungan dan mengecualikan pemohon.

```go
func (s *Store) FindApprovedPeersOnDates(_ context.Context, employeeID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.EmployeeID != employeeID && r.Status == domain.StatusApproved &&
			!r.StartDate.After(end) && !r.EndDate.Before(start) {
			out = append(out, r)
		}
	}
	return out, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestCheckTeamSchedule

Tambahkan pengujian unit service untuk CheckTeamSchedule dan pengajuan dengan LeaveType

Perbarui `input` fixture di `service_test.go` agar menyertakan `LeaveType: "tahunan"`. Tambahkan unit test `TestCheckTeamSchedule` untuk memverifikasi metode `Service.CheckTeamSchedule` memanggil store dan mengembalikan cuti rekan kerja berstatus APPROVED tanpa mengubah status pengajuan cuti (LV-030).

- Unit test `TestSubmitStoresTheRequestWithItsTrace` dan `TestSubmitRejectsBadDates` tetap lulus.
- Metode `CheckTeamSchedule` mengembalikan daftar rekan kerja yang cutinya bersinggungan dan disetujui.

```go
func TestCheckTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-dimas", Status: domain.StatusApproved,
		StartDate: fixedNow, EndDate: fixedNow.AddDate(0, 0, 2),
	}
	peers, err := s.CheckTeamSchedule(context.Background(), "e-rina", fixedNow, fixedNow.AddDate(0, 0, 1))
	if err != nil || len(peers) != 1 {
		t.Fatalf("want 1 peer, got %v (err: %v)", len(peers), err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestCheckPeersSchedule

Tambahkan pengujian endpoint GET /leave-requests/peers pada HTTP handler

Tambahkan fungsi uji `TestCheckPeersSchedule` pada `handler_test.go` untuk memverifikasi respons `GET /leave-requests/peers` mengembalikan HTTP 200 dengan data rekan kerja yang cuti, serta memverifikasi HTTP 400 bila format tanggal salah.

- Endpoint `GET /leave-requests/peers` merespons HTTP 200 OK dengan payload rekan cuti.
- Permintaan dengan format tanggal tidak valid mengembalikan HTTP 400 BAD_DATE.

```go
func TestCheckPeersSchedule(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-dimas", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}
	code, body := call(t, h, "GET", "/leave-requests/peers?start_date=2026-11-17&end_date=2026-11-19", "e-rina", "")
	if code != http.StatusOK || len(body["data"].([]any)) != 1 {
		t.Fatalf("checkPeers: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · TestLeaveReviewPanelWithPeers

Perbarui pengujian LeaveReviewPanel untuk menampilkan jadwal rekan tim

Perbarui objek tiruan (mock) `fetchTeamSchedule` di `leave-review-panel.test.tsx` untuk mengembalikan daftar rekan kerja yang cuti dan uji bahwa teks rekan yang sedang cuti tampil pada komponen peninjauan (LV-030). Tambahkan field `leave_type` pada objek dummy `base`.

- Seluruh pengujian unit di `leave-review-panel.test.tsx` lulus.
- Komponen menampilkan daftar rekan tim yang bentrok jika `fetchTeamSchedule` mengembalikan data.

```tsx
it("displays overlapping team peers when available", async () => {
  vi.spyOn(api, "fetchTeamSchedule").mockResolvedValue([
    { ...base, id: "r9", employeeName: "Dimas" },
  ]);
  render(<LeaveReviewPanel actorId="e-budi" requests={[{ ...base, leave_type: "tahunan" }]} onDecided={vi.fn()} />);
  expect(await screen.findByText(/Rekan yang cuti pada tanggal ini:/)).toBeInTheDocument();
  expect(screen.getByText(/Dimas/)).toBeInTheDocument();
});
```

## Risiko

- Format penyimpanan file lampiran (lokasi file path / blob object storage) belum dispesifikasikan dalam BPMN.
- BPMN mendefinisikan user task LV-011, LV-012, LV-013 untuk mengunggah dokumen (surat dokter, surat keterangan, undangan acara) di gateway inklusif GW-LV-DOK-SPLIT, namun payload upload file (multipart form data atau API upload endpoint khusus) belum ditentukan secara spesifik dalam rancangan integrasi HTTP.
- Format payload file upload sebenarnya (multipart/form-data vs JSON file_path) belum didefinisikan secara rinci pada BPMN; saat ini UI mengasumsikan input dokumen berbasis tipe dokumen yang dipilih.
- Apakah pengunggahan fisik file lampiran (surat dokter, keterangan, undangan) pada LV-011, LV-012, LV-013 harus diverifikasi lewat multipart form upload di backend atau cukup berupa metadata referensi pada rilis awal?
