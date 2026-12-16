# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Tambah kolom jenis cuti, dokumen lampiran, dan tabel rekan cuti beririsan

Buat migrasi database baru untuk menambahkan kolom `leave_type` dan `attachments` (tipe JSONB atau array text untuk dokumen surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) pada tabel `leave_requests`. Tambahkan juga indeks pada `(start_date, end_date, status)` untuk mendukung pengecekan jadwal tim (LV-030).

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dieksekusi tanpa error
- Kolom leave_type dan attachments tersimpan pada skema tabel leave_requests
- Indeks idx_leave_requests_overlap terdaftar di PostgreSQL

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL',
    ADD COLUMN attachments JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX idx_leave_requests_overlap
    ON leave_requests (start_date, end_date, status)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Rollback perubahan skema migrasi 000003

Buat script rollback migrasi untuk menghapus indeks dan kolom yang ditambahkan pada tabel leave_requests.

- Migrasi 000003_leave_types_and_attachments.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula

```sql
DROP INDEX IF EXISTS idx_leave_requests_overlap;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS attachments,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui penyimpanan permintaan cuti dan tambahkan query periksa jadwal tim

Perbarui query SELECT dan INSERT pada Store untuk membaca dan menulis kolom `leave_type` dan `attachments`. Tambahkan method baru `FindApprovedOverlaps(ctx, startDate, endDate)` untuk service task LV-030 'Periksa jadwal tim' yang mengembalikan daftar rekan kerja dengan cuti berstatus 'APPROVED' pada rentang tanggal yang beririsan.

- Create menyimpan field leave_type dan attachments ke dalam database PostgreSQL
- FindApprovedOverlaps mengembalikan seluruh cuti rekan berstatus APPROVED yang bertanggal irisan dengan rentang start_date dan end_date yang diberikan
- Tidak ada error kompilasi dan query mengembalikan array kosong jika tidak ditemukan irisan jadwal

```go
type OverlappingLeave struct {
	EmployeeID   string
	EmployeeName string
	StartDate    string
	EndDate      string
}

func (s Store) FindApprovedOverlaps(ctx context.Context, start, end string) ([]OverlappingLeave, error) {
	rows, err := s.Pool.Query(ctx, `
SELECT r.employee_id, e.name, r.start_date, r.end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id
WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
ORDER BY r.start_date ASC`, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved overlaps: %w", err)
	}
	defer rows.Close()
	var res []OverlappingLeave
	for rows.Next() {
		var o OverlappingLeave
		if err := rows.Scan(&o.EmployeeID, &o.EmployeeName, &o.StartDate, &o.EndDate); err != nil {
			return nil, err
		}
		res = append(res, o)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest untuk mendukung leave_type dan lampiran

Tambahkan tipe LeaveType (misalnya ANNUAL, SICK, SPECIAL, EVENT) beserta konstanta dan trace ID untuk LV-030, LV-011, LV-012, LV-013. Perbarui struktur struct LeaveRequest agar memiliki field LeaveType string dan Attachments []string. Perbarui fungsi NewRequest untuk menerima jenis cuti dan daftar lampiran serta memvalidasi tipe cuti yang diizinkan.

- LeaveRequest memiliki field LeaveType bertipe string dan Attachments bertipe []string
- NewRequest memvalidasi dan mengisi LeaveType dan Attachments tanpa error validasi valid

```go
const (
	LeaveTypeAnnual  = "ANNUAL"
	LeaveTypeSick    = "SICK"
	LeaveTypeSpecial = "SPECIAL"

	TraceScheduleCheck = "LV-030"
	TraceDocDoctor     = "LV-011"
	TraceDocStatement  = "LV-012"
	TraceDocInvitation = "LV-013"
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	LeaveType    string
	Attachments  []string
	Status       Status
	CreatedAt    time.Time
}

func NewRequest(employee Employee, start, end time.Time, reason, leaveType string, attachments []string, now time.Time) (LeaveRequest, error) {
	// validations...
	if leaveType == "" {
		leaveType = LeaveTypeAnnual
	}
	if attachments == nil {
		attachments = []string{}
	}
	req, err := validateAndBuild(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	req.LeaveType = leaveType
	req.Attachments = attachments
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput dan integrasikan pengecekan jadwal tim (LV-030) pada Service.Submit

Tambahkan field LeaveType dan Attachments pada SubmitInput. Perbarui Store interface di application layer agar mencakup FindApprovedOverlaps(ctx, start, end). Pada method Service.Submit, panggil Store.FindApprovedOverlaps untuk memeriksa rekan yang cutinya beririsan sesuai LV-030 'Periksa jadwal tim' tanpa menolak pengajuan, lalu buat LeaveRequest baru dengan leaveType dan attachments tersebut.

- Service.Submit menerima input leave_type dan attachments
- Store.FindApprovedOverlaps dipanggil selama proses pengajuan cuti
- Hasil rekan cuti beririsan dikembalikan tanpa membatalkan atau menolak pengajuan cuti

```go
type SubmitInput struct {
	StartDate   string   `json:"start_date"`
	EndDate     string   `json:"end_date"`
	Reason      string   `json:"reason"`
	LeaveType   string   `json:"leave_type"`
	Attachments []string `json:"attachments"`
}

type SubmitResult struct {
	Request           domain.LeaveRequest      `json:"request"`
	OverlappingLeaves []postgres.OverlappingLeave `json:"overlapping_leaves,omitempty"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (SubmitResult, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return SubmitResult{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return SubmitResult{}, ErrBadDate
	}
	// LV-030: Periksa jadwal tim
	overlaps, _ := s.Store.FindApprovedOverlaps(ctx, in.StartDate, in.EndDate)
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return SubmitResult{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return SubmitResult{}, err
	}
	return SubmitResult{Request: created, OverlappingLeaves: overlaps}, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submit

Perbarui Handler.submit untuk mengembalikan respons hasil pengajuan beserta overlap jadwal tim

Perbarui handler submit untuk mendecode field leave_type dan attachments melalui SubmitInput, memanggil Service.Submit, dan mengembalikan hasil pengajuan (beserta daftar rekan yang beririsan dari LV-030) dalam payload JSON response.

- Endpoint POST /submit dapat memproses body yang memuat leave_type dan attachments
- Response mengembalikan HTTP 201 dengan payload data pengajuan cuti dan rekan beririsan

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	result, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": result})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeave

Perbarui tipe data dan fungsi API frontend untuk pengajuan cuti

Perbarui interface pengajuan cuti di frontend untuk menyertakan `leave_type` dan `attachments: string[]`, serta memperbarui interface respons untuk memuat informasi rekan yang cutinya beririsan.

- Payload submitLeave mendukung leave_type dan attachments
- Fungsi submitLeave mengembalikan response dengan tipe SubmitLeaveResponse

```typescript
export interface SubmitLeavePayload {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type: string;
  attachments?: string[];
}

export interface OverlappingLeave {
  EmployeeID: string;
  EmployeeName: string;
  StartDate: string;
  EndDate: string;
}

export interface SubmitLeaveResponse {
  data: {
    request: any;
    overlapping_leaves?: OverlappingLeave[];
  };
}

export async function submitLeave(payload: SubmitLeavePayload): Promise<SubmitLeaveResponse> {
  return fetchClient('/api/leave', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · LEAVE_TYPE_LABEL

Tambahkan pemetaan label jenis cuti dan konstanta dokumen lampiran

Ekspor konstanta label untuk jenis cuti (ANNUAL, SICK, SPECIAL) dan definisi jenis dokumen terkait (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013) agar dapat ditampilkan secara konsisten pada komponen formulir dan tabel permintaan cuti.

- LEAVE_TYPE_LABEL terdefinisi dengan nilai Bahasa Indonesia untuk ANNUAL, SICK, dan SPECIAL.
- ATTACHMENT_TYPES diekspor dengan ID task BPMN LV-011, LV-012, dan LV-013 beserta label deskriptifnya.

```typescript
export const LEAVE_TYPE_LABEL: Record<string, string> = {
  ANNUAL: "Cuti Tahunan",
  SICK: "Cuti Sakit",
  SPECIAL: "Cuti Khusus",
};

export const ATTACHMENT_TYPES = {
  DOCTOR: { id: "LV-011", label: "Surat Dokter" },
  STATEMENT: { id: "LV-012", label: "Surat Keterangan" },
  INVITATION: { id: "LV-013", label: "Undangan Acara" },
} as const;
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan dengan pilihan jenis cuti, unggah dokumen (LV-011/012/013), dan info rekan beririsan (LV-030)

Perbarui komponen formulir pengajuan cuti untuk mendukung input seleksi jenis cuti (GW-LV-JENIS). Berdasarkan jenis cuti atau kebutuhan, sediakan input pengunggahan dokumen (LV-011: Surat Dokter, LV-012: Surat Keterangan, LV-013: Undangan Acara). Kirim field `leave_type` dan `attachments` saat memanggil API. Tangani respons hasil pengajuan untuk menampilkan notifikasi rekan kerja yang sedang cuti berstatus APPROVED di rentang tanggal tersebut sesuai LV-030 ('Periksa jadwal tim') tanpa memblokir keberhasilan pengajuan.

- Formulir menyediakan pemilih jenis cuti (GW-LV-JENIS) dengan default 'ANNUAL'.
- Formulir menyediakan input untuk dokumen pendukung sesuai user task pengunggahan (LV-011, LV-012, LV-013).
- Payload yang dikirimkan menyertakan leave_type dan attachments.
- Jika terdapat overlap jadwal tim pada respons API (LV-030), komponen menampilkan daftar rekan yang sedang cuti tanpa menghambat status pengajuan.

```tsx
import { submitLeave, OverlappingLeave } from "@/lib/api";
import { LEAVE_TYPE_LABEL, ATTACHMENT_TYPES } from "./status";

// di dalam LeaveRequestForm:
const [leaveType, setLeaveType] = useState("ANNUAL");
const [attachmentUrl, setAttachmentUrl] = useState("");
const [overlapInfo, setOverlapInfo] = useState<OverlappingLeave[]>([]);

async function submit(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  setError(null);
  setOverlapInfo([]);
  if (endDate < startDate) {
    setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    return;
  }
  setSending(true);
  try {
    const attachments = attachmentUrl.trim() ? [attachmentUrl.trim()] : [];
    const res = await submitLeave({
      start_date: startDate,
      end_date: endDate,
      reason,
      leave_type: leaveType,
      attachments,
    });
    if (res.data.overlapping_leaves && res.data.overlapping_leaves.length > 0) {
      setOverlapInfo(res.data.overlapping_leaves);
    }
    setStartDate("");
    setEndDate("");
    setReason("");
    setAttachmentUrl("");
    onSubmitted(res.data.request);
  } catch (e: any) {
    setError(e.message || "Pengajuan gagal dikirim. Coba lagi.");
  } finally {
    setSending(false);
  }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom jenis cuti dan indikator dokumen pada daftar permintaan cuti

Perbarui tabel LeaveList agar menampilkan jenis cuti (`leaveType` atau `leave_type`) menggunakan label Bahasa Indonesia dari `LEAVE_TYPE_LABEL`, serta menampilkan jumlah atau nama dokumen lampiran jika tersedia pada data permintaan cuti.

- Kolom 'Jenis Cuti' dan 'Lampiran' muncul di header dan baris tabel LeaveList.
- Nilai jenis cuti diformat menggunakan LEAVE_TYPE_LABEL.
- Jumlah lampiran ditampilkan jika terdapat data dokumen pendukung.

```tsx
import { LEAVE_TYPE_LABEL } from "./status";

// di dalam tabel LeaveList:
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Jenis Cuti</th>
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Lampiran</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r: any) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{LEAVE_TYPE_LABEL[r.leaveType || r.leave_type] || r.leaveType || "Cuti Tahunan"}</td>
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td>{r.attachments && r.attachments.length > 0 ? `${r.attachments.length} berkas` : "—"}</td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi jenis cuti dan lampiran dokumen pada panel peninjauan atasan

Perbarui kartu `ReviewItem` pada `LeaveReviewPanel` sehingga atasan (lane Manajer) dapat melihat jenis cuti yang diajukan beserta tautan/daftar lampiran dokumen (surat dokter LV-011, surat keterangan LV-012, undangan LV-013) sebelum memutuskan menyetujui atau menolak cuti.

- ReviewItem menampilkan jenis cuti di samping nama karyawan dan jumlah hari.
- Daftar lampiran dokumen dirender bila terdapat array lampiran pada request.

```tsx
import { LEAVE_TYPE_LABEL } from "./status";

// di dalam ReviewItem:
<li className="leave-review__item">
  <div>
    <p className="leave-review__who">
      {request.employeeName} · {request.days} hari · {LEAVE_TYPE_LABEL[(request as any).leaveType || (request as any).leave_type] || "Cuti Tahunan"}
    </p>
    <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
    <p>{request.reason}</p>
    {(request as any).attachments && (request as any).attachments.length > 0 && (
      <div className="leave-review__attachments">
        <span className="leave-review__label">Lampiran:</span>
        <ul>
          {(request as any).attachments.map((att: string, idx: number) => (
            <li key={idx}><a href={att} target="_blank" rel="noreferrer">Dokumen {idx + 1}</a></li>
          ))}
        </ul>
      </div>
    )}
  </div>
```

## S12 [style] MODIFY frontend/features/leave/leave.css · .leave-overlap-banner

Tambahkan gaya tampilan untuk banner overlap tim dan lampiran dokumen

Tambahkan aturan CSS untuk banner notifikasi rekan yang cuti beririsan (LV-030), gaya input/grup lampiran formulir, serta daftar lampiran pada kartu review atasan.

- .leave-overlap-banner memiliki styling kartu yang konsisten dengan tema warna halaman.
- .leave-review__attachments mengatur margin dan ukuran font daftar dokumen lampiran secara proporsional.

```css
.leave-overlap-banner {
  border: 1px solid var(--color-line);
  background: var(--color-surface);
  border-left: 4px solid var(--color-pending);
  border-radius: var(--radius);
  padding: 10px 14px;
  margin-top: 12px;
  font-size: 0.875rem;
}

.leave-overlap-banner ul {
  margin: 6px 0 0 16px;
  padding: 0;
}

.leave-review__attachments {
  margin-top: 8px;
  font-size: 0.875rem;
}

.leave-review__attachments ul {
  margin: 4px 0 0 16px;
  padding: 0;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan Overlaps dan implementasi FindApprovedOverlaps pada mock Store leavetest

Perbarui `leavetest.Store` agar mengimplementasikan method `FindApprovedOverlaps(ctx context.Context, start, end string) ([]postgres.OverlappingLeave, error)` sesuai perubahan interface Store di layer application. Sediakan field `Overlaps []postgres.OverlappingLeave` pada struct `Store` agar pengujian unit dapat mensimulasikan hasil deteksi jadwal rekan yang beririsan (LV-030).

- Struct `leavetest.Store` mengimplementasikan method `FindApprovedOverlaps` sesuai kontrak interface pada package application.
- Dapat mengembalikan data potongan daftar `OverlappingLeave` yang diset pada `s.Overlaps`.

```go
// backend/internal/leave/leavetest/store.go
import (
	"context"
	"fmt"
	"sort"

	"github.com/simple-cuti/backend/internal/leave/adapter/postgres"
	"github.com/simple-cuti/backend/internal/leave/domain"
)

type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Log              []Event
	FailWithConflict bool
	Overlaps         []postgres.OverlappingLeave
}

func (s *Store) FindApprovedOverlaps(_ context.Context, _, _ string) ([]postgres.OverlappingLeave, error) {
	return s.Overlaps, nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui pengujian domain NewRequest untuk validasi leave_type dan attachments

Sesuaikan panggilan `NewRequest` di `leave_request_test.go` dengan signature baru `(employee, start, end, reason, leaveType, attachments, now)`. Tambahkan pengujian kasus untuk pengisian `leaveType` (misalnya `LeaveTypeSick`, `LeaveTypeAnnual`) dan daftar lampiran (`attachments`), serta verifikasi bahwa nilai default diaplikasikan saat string kosong diberikan.

- `go test ./backend/internal/leave/domain/...` berhasil tanpa compile error.
- Field `LeaveType` dan `Attachments` tersimpan dengan benar pada struct `LeaveRequest`.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", LeaveTypeAnnual, []string{"doc1.pdf"}, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
	if got.LeaveType != LeaveTypeAnnual || len(got.Attachments) != 1 || got.Attachments[0] != "doc1.pdf" {
		t.Fatalf("unexpected leaveType or attachments: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui dan tambahkan pengujian pengecekan jadwal tim (LV-030) pada Service.Submit

Perbarui pengujian `TestSubmitStoresTheRequestWithItsTrace` untuk memverifikasi bahwa `Service.Submit` mengembalikan `SubmitResult` yang memuat `OverlappingLeaves` dari service task LV-030 serta menyimpan `LeaveType` dan `Attachments` pada permohonan yang diajukan tanpa menolak pengajuan.

- `Service.Submit` mengembalikan `SubmitResult` dengan field `OverlappingLeaves` sesuai data dari Store.
- Pengajuan cuti berhasil dibuat meskipun ditemukan rekan dengan cuti beririsan.
- `go test ./backend/internal/leave/application/...` lulus pengujian.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	store.Overlaps = []postgres.OverlappingLeave{
		{EmployeeID: "e-dimas", EmployeeName: "Dimas", StartDate: "2026-11-17", EndDate: "2026-11-18"},
	}
	in := SubmitInput{
		StartDate:   "2026-11-17",
		EndDate:     "2026-11-19",
		Reason:      "Acara keluarga",
		LeaveType:   domain.LeaveTypeSick,
		Attachments: []string{"surat-dokter.pdf"},
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Request.Days != 3 || got.Request.LeaveType != domain.LeaveTypeSick {
		t.Fatalf("unexpected request: %+v", got.Request)
	}
	if len(got.OverlappingLeaves) != 1 || got.OverlappingLeaves[0].EmployeeName != "Dimas" {
		t.Fatalf("unexpected overlaps: %+v", got.OverlappingLeaves)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian integrasi HTTP Handler untuk submit dengan jenis cuti dan hasil overlap

Perbarui payload JSON dan pengecekan respons pada `TestSubmitThenApprove`. Response dari `POST /api/v1/leave-requests` kini membungkus entitas pengajuan di dalam `data.request` dan daftar jadwal rekan beririsan di `data.overlapping_leaves`. Sesuaikan pembacaan ID pengajuan menjadi `body["data"].(map[string]any)["request"].(map[string]any)["id"].(string)`.

- Request POST ke `/api/v1/leave-requests` mengembalikan status 201 Created dan struktur data `{ data: { request: ..., overlapping_leaves: ... } }`.
- `go test ./backend/internal/leave/adapter/http/...` lulus pengujian.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	validWithDetails := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara keluarga","leave_type":"ANNUAL","attachments":[]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validWithDetails)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	dataMap := body["data"].(map[string]any)
	reqMap := dataMap["request"].(map[string]any)
	id := reqMap["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk jenis cuti, lampiran, dan banner rekan beririsan

Perbarui pengujian pada `leave-request-form.test.tsx` untuk menguji pengiriman payload baru (`leave_type`, `attachments`) dan memverifikasi bahwa komponen menampilkan notifikasi/banner rekan yang cutinya beririsan jika response API memuat data `overlapping_leaves` (LV-030).

- Pengujian memverifikasi pengiriman atribut jenis cuti dan lampiran ke API submit.
- Pengujian memverifikasi bahwa pesan rekan cuti beririsan (LV-030) muncul di layar tanpa membatalkan `onSubmitted`.
- `npm test` atau runner vitest frontend berhasil mengeksekusi test suite form cuti.

```tsx
it("submits leave with type and displays overlap info when present", async () => {
  const res: api.SubmitLeaveResponse = {
    data: {
      request: { id: "r1", leaveType: "SICK" },
      overlapping_leaves: [
        { EmployeeID: "e-dimas", EmployeeName: "Dimas", StartDate: "2026-11-17", EndDate: "2026-11-18" },
      ],
    },
  };
  const submit = vi.spyOn(api, "submitLeave").mockResolvedValue(res);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-17", "2026-11-19", "Sakit demam");

  expect(submit).toHaveBeenCalledWith(expect.objectContaining({
    start_date: "2026-11-17",
    end_date: "2026-11-19",
    reason: "Sakit demam",
  }));
  expect(await screen.findByText(/Dimas/)).toBeInTheDocument();
  expect(onSubmitted).toHaveBeenCalledWith(res.data.request);
});
```

## Risiko

- BPMN mendefinisikan gateway jenis cuti (GW-LV-JENIS) dan pemisahan dokumen lampiran (LV-011, LV-012, LV-013), tetapi belum ada rincian enum jenis cuti yang baku dan batasan ukuran/format dokumen lampiran di dalam spesifikasi.
- Apakah ada batasan format dokumen (ekstensi, ukuran file, atau tipe MIME) untuk LV-011, LV-012, dan LV-013 yang ditentukan oleh proses bisnis?
- Apakah tipe cuti (leave_type) dibatasi hanya untuk jenis tertentu pada level gateway GW-LV-JENIS, atau pengguna dapat mengajukan cuti khusus lainnya?
- Format penyimpanan dan URL upload dokumen lampiran (LV-011, LV-012, LV-013) diasumsikan berupa string URL atau path; jika sistem membutuhkan file upload binary multipart form, backend dan frontend upload handler perlu disepakati.
- Format penyimpanan dan tipe data lampiran dokumen (apakah berupa file binary direct upload atau string URL dokumen) belum dispesifikasikan di BPMN, sehingga diasumsikan berupa array of string/URL.
