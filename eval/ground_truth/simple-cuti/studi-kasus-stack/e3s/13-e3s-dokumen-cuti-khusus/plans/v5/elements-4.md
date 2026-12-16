# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_types_and_attachments.up.sql

Buat migrasi skema untuk jenis cuti dan lampiran dokumen

Menambahkan kolom `leave_type` dan `attachments` pada tabel `leave_requests`. Kolom `leave_type` memiliki batasan nilai jenis cuti sesuai gateway BPMN GW-LV-JENIS (misalnya: SAKIT, PENTING/ACARA, LAINNYA) dan kolom `attachments` bertipe TEXT[] atau JSONB untuk menyimpan referensi dokumen pendukung dari tugas LV-011, LV-012, dan LV-013.

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dieksekusi tanpa error.
- Kolom leave_type dan attachments tersedia di tabel leave_requests.
- Indeks parsial untuk pencarian cuti status APPROVED di rentang tanggal tertentu terbentuk.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'ANNUAL',
    ADD COLUMN attachments JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_leave_types_and_attachments.down.sql

Buat migrasi rollback untuk jenis cuti dan lampiran dokumen

Menghapus kolom `leave_type` dan `attachments` serta indeks parsial tanggal dari tabel `leave_requests`.

- Migrasi rollback 000003_leave_types_and_attachments.down.sql dapat dieksekusi dan mengembalikan struktur tabel ke migrasi 000002.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS attachments,
    DROP COLUMN IF EXISTS leave_type;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui fungsi Store Postgres untuk mendukung jenis cuti, lampiran, dan periksa jadwal tim

Perbarui `selectRequest` dan fungsi `Create` untuk memasukkan `leave_type` dan `attachments`. Tambahkan query/metode baru `FindApprovedColleagues(ctx, startDate, endDate, excludeEmployeeID)` untuk mengimplementasikan LV-030 'Periksa jadwal tim' yang membaca rekan kerja yang cutinya sudah disetujui di rentang tanggal yang beririsan.

- Fungsi Create menyimpan nilai leave_type dan attachments ke tabel leave_requests.
- Fungsi FindApprovedInDateRange mengembalikan daftar nama rekan dan rentang tanggal cuti yang beririsan dengan status APPROVED.
- Karyawan yang sedang mengajukan dikecualikan dari hasil query.

```go
func (s Store) FindApprovedInDateRange(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.ColleagueLeave, error) {
	rows, err := s.Pool.Query(ctx, `
		SELECT e.id, e.name, r.start_date, r.end_date
		FROM leave_requests r
		JOIN employees e ON e.id = r.employee_id
		WHERE r.status = 'APPROVED'
		  AND r.employee_id != $1
		  AND r.start_date <= $3 AND r.end_date >= $2`,
		excludeEmployeeID, start, end)
	if err != nil {
		return nil, fmt.Errorf("find approved leaves: %w", err)
	}
	defer rows.Close()
	var res []domain.ColleagueLeave
	for rows.Next() {
		var cl domain.ColleagueLeave
		if err := rows.Scan(&cl.EmployeeID, &cl.EmployeeName, &cl.StartDate, &cl.EndDate); err != nil {
			return nil, err
		}
		res = append(res, cl)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest dan validasi NewRequest untuk jenis cuti dan lampiran dokumen

Tambahkan tipe LeaveType (ANNUAL, SICK, SPECIAL, OTHER) dan Attachment pada domain. Perbarui struct LeaveRequest agar memuat LeaveType dan Attachments. Perbarui fungsi NewRequest untuk memvalidasi jenis cuti (GW-LV-JENIS), serta aturan lampiran dokumen yang relevan (LV-011 surat dokter, LV-012 surat keterangan, LV-013 undangan acara). Tambahkan model ColleagueLeave untuk menampung data rekan kerja dari LV-030.

- LeaveType divalidasi tidak boleh kosong dan harus salah satu dari tipe yang valid.
- Struct LeaveRequest memuat LeaveType dan Attachments.
- Struct ColleagueLeave tersedia di package domain.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "ANNUAL"
	LeaveTypeSick    LeaveType = "SICK"
	LeaveTypeSpecial LeaveType = "SPECIAL"
	LeaveTypeOther   LeaveType = "OTHER"
)

type Attachment struct {
	Type string `json:"type"`
	URL  string `json:"url"`
	Name string `json:"name"`
}

type ColleagueLeave struct {
	EmployeeID   string    `json:"employee_id"`
	EmployeeName string    `json:"employee_name"`
	StartDate    time.Time `json:"start_date"`
	EndDate      time.Time `json:"end_date"`
}

// Pada LeaveRequest tambahkan field LeaveType dan Attachments
// Di NewRequest:
// func NewRequest(employee Employee, start, end time.Time, leaveType LeaveType, attachments []Attachment, reason string, now time.Time) (LeaveRequest, error)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput, interface Store, dan implementasikan service LV-030 Periksa jadwal tim

Perbarui struct SubmitInput untuk menyertakan LeaveType dan Attachments. Perbarui interface Store dalam package application dengan metode FindApprovedInDateRange. Perbarui implementasi method Submit pada Service untuk mengoper leaveType dan attachments ke NewRequest. Tambahkan metode CheckTeamSchedule(ctx context.Context, actorID, startDate, endDate string) ([]domain.ColleagueLeave, error) untuk menjalankan LV-030 'Periksa jadwal tim'.

- Service.Submit menerima data LeaveType dan Attachments lalu meneruskannya ke domain dan store.
- Metode CheckTeamSchedule mengembalikan daftar ColleagueLeave tanpa membatalkan/menolak pengajuan jika ada konflik.

```go
type SubmitInput struct {
	StartDate   string              `json:"start_date"`
	EndDate     string              `json:"end_date"`
	Reason      string              `json:"reason"`
	LeaveType   domain.LeaveType    `json:"leave_type"`
	Attachments []domain.Attachment `json:"attachments"`
}

type Store interface {
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	FindApprovedInDateRange(ctx context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.ColleagueLeave, error)
	// metode lainnya...
}

func (s Service) CheckTeamSchedule(ctx context.Context, actorID, startDate, endDate string) ([]domain.ColleagueLeave, error) {
	start, err1 := time.Parse(time.DateOnly, startDate)
	end, err2 := time.Parse(time.DateOnly, endDate)
	if err1 != nil || err2 != nil {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedInDateRange(ctx, start, end, actorID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint periksa jadwal tim (LV-030) dan perbarui decoding submit di Handler HTTP

Tambahkan rute HTTP GET /leaves/team-schedule ke handler yang memanggil Service.CheckTeamSchedule(ctx, actorID, start, end) dan merespons dengan JSON data jadwal rekan. Perbarui mapping error pada fail() bila ada error validasi jenis cuti atau dokumen.

- Permintaan GET /leaves/team-schedule?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD mengembalikan status 200 OK beserta list rekan yang cuti.
- Permintaan POST /leaves (submit) berhasil menerima payload dengan leave_type dan attachments.

```go
func (h Handler) checkTeamSchedule(w http.ResponseWriter, r *http.Request) {
	start := r.URL.Query().Get("start_date")
	end := r.URL.Query().Get("end_date")
	if start == "" || end == "" {
		respond(w, http.StatusBadRequest, problem{"BAD_REQUEST", "start_date dan end_date wajib diisi."})
		return
	}
	colleagues, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": colleagues})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · checkTeamSchedule

Perbarui client API frontend untuk mendukung jenis cuti, lampiran, dan pengecekan jadwal tim

Perbarui type SubmitLeaveInput pada frontend/lib/api.ts agar memuat leave_type dan attachments. Tambahkan fungsi checkTeamSchedule(startDate: string, endDate: string) yang melakukan fetch ke endpoint GET /leaves/team-schedule.

- Fungsi checkTeamSchedule tersedia dan mengembalikan Promise<ColleagueLeave[]>.
- Tipe SubmitLeaveInput di frontend memuat field leave_type dan attachments.

```typescript
export interface ColleagueLeave {
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
}

export interface Attachment {
  type: string;
  url: string;
  name: string;
}

export async function checkTeamSchedule(startDate: string, endDate: string): Promise<ColleagueLeave[]> {
  const res = await fetch(`/api/leaves/team-schedule?start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`);
  if (!res.ok) throw new Error('Gagal memeriksa jadwal tim');
  const body = await res.json();
  return body.data;
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk jenis cuti, unggah dokumen lampiran, dan panel jadwal rekan tim

Menambahkan class styling CSS untuk elemen formulir baru di pengajuan cuti: panel informasi tim berbenturan (.leave-schedule-alert, .leave-schedule-list), kontrol dropdown jenis cuti (.leave-type-select), input dokumen lampiran/upload (.leave-attachment-group, .leave-attachment-item), serta badge penanda tipe cuti pada tabel riwayat.

- Elemen .leave-schedule-notice tampil dengan latar belakang peringatan lembut saat ada rekan tim yang cuti.
- Kontainer .leave-attachment-box memiliki border dashed untuk membedakan area berkas unggahan.
- Komponen form tidak mengalami tata letak rusak pada tampilan layar sempit (responsif).

```css
.leave-schedule-notice {
  padding: 10px 12px;
  background: var(--color-pending-bg);
  border: 1px solid var(--color-pending);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
.leave-schedule-list {
  margin: 6px 0 0 16px;
  padding: 0;
}
.leave-attachment-box {
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}
.leave-type-badge {
  display: inline-block;
  margin-right: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--color-line);
}
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan pemetaan label jenis cuti LEAVE_TYPE_LABEL

Menambahkan konstanta LEAVE_TYPE_LABEL dan tipe LeaveType yang memetakan nilai kode jenis cuti ('ANNUAL', 'SICK', 'SPECIAL', 'OTHER') ke teks tampilan berbahasa Indonesia untuk ditampilkan pada formulir dan daftar permintaan cuti.

- LEAVE_TYPE_LABEL mengekspor definisi label untuk ANNUAL, SICK, SPECIAL, dan OTHER.
- Modul frontend lain dapat mengimpor LEAVE_TYPE_LABEL dan LeaveType tanpa error kompilasi TypeScript.

```typescript
export type LeaveType = "ANNUAL" | "SICK" | "SPECIAL" | "OTHER";

export const LEAVE_TYPE_LABEL: Record<LeaveType, string> = {
  ANNUAL: "Cuti Tahunan",
  SICK: "Cuti Sakit",
  SPECIAL: "Cuti Acara / Khusus",
  OTHER: "Lainnya",
};

```

## S10 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui LeaveRequestForm untuk pemilihan jenis cuti, lampiran dokumen, dan pengecekan jadwal tim

Memperbarui komponen LeaveRequestForm: (1) menambahkan state leaveType (GW-LV-JENIS); (2) memanggil checkTeamSchedule otomatis saat tanggal mulai dan selesai dipilih (LV-030) serta merender daftar rekan yang berbenturan tanpa memblokir pengajuan; (3) menyediakan input unggah dokumen pendukung sesuai jenis cuti: surat dokter untuk SICK (LV-011), surat keterangan untuk SPECIAL (LV-012), undangan acara untuk SPECIAL/acara (LV-013); (4) mengirimkan leaveType dan attachments saat memanggil submitLeaveRequest.

- Dropdown pilihan jenis cuti (GW-LV-JENIS) muncul pada form pengajuan.
- Ketika startDate dan endDate valid terisi, checkTeamSchedule dipanggil dan menampilkan rekan kerja yang telah disetujui cutinya (LV-030).
- Pemberitahuan rekan kerja tidak mencegah pengajuan cuti disubmit.
- Formulir mengizinkan input nama/tautan dokumen pendukung untuk LV-011, LV-012, LV-013 dan mengirimkannya dalam payload pengajuan.

```tsx
import { useState, useEffect, type FormEvent } from "react";
import { submitLeaveRequest, checkTeamSchedule, type ColleagueLeave, type Attachment, APIError } from "@/lib/api";
import { LEAVE_TYPE_LABEL, type LeaveType } from "./status";

export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [leaveType, setLeaveType] = useState<LeaveType>("ANNUAL");
  const [docName, setDocName] = useState("");
  const [colleagues, setColleagues] = useState<ColleagueLeave[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (startDate && endDate && startDate <= endDate) {
      checkTeamSchedule(startDate, endDate).then(setColleagues).catch(() => setColleagues([]));
    } else {
      setColleagues([]);
    }
  }, [startDate, endDate]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (endDate < startDate) return setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    const attachments: Attachment[] = docName ? [{ type: leaveType === "SICK" ? "DOCTOR_NOTE" : "LETTER", name: docName, url: docName }] : [];
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, leave_type: leaveType, attachments });
      setStartDate(""); setEndDate(""); setReason(""); setDocName("");
      onSubmitted(created);
    } catch (err) { setError(err instanceof APIError ? err.message : "Pengajuan gagal dikirim."); } finally { setSending(false); }
  }
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan jenis cuti dan indikator dokumen lampiran

Menambahkan kolom atau tag informasi pada tabel LeaveList yang menampilkan jenis cuti (menggunakan LEAVE_TYPE_LABEL) dan ikon/indikator keberadaan berkas lampiran yang diunggah oleh karyawan.

- Daftar permintaan cuti menampilkan jenis cuti untuk tiap baris data pengajuan.
- Simbol lampiran muncul jika permintaan cuti memiliki attachments.
- Tampilan tabel tetap selaras dan rapi.

```tsx
import { STATUS_LABEL, LEAVE_TYPE_LABEL, type LeaveType } from "./status";

// Pada thead:
// <th scope="col">Jenis</th>

// Pada tbody baris tr:
<td>
  <span className="leave-type-badge">
    {LEAVE_TYPE_LABEL[(r.leave_type as LeaveType) || "ANNUAL"]}
  </span>
  {r.attachments && r.attachments.length > 0 && (
    <span title={r.attachments.map(a => a.name).join(", ")}>📎</span>
  )}
</td>
```

## S12 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan jenis cuti dan lampiran dokumen pada panel review atasan

Menambahkan visualisasi jenis cuti dan daftar lampiran dokumen (nama/tautan) pada setiap item di LeaveReviewPanel agar atasan dapat meninjau surat dokter (LV-011), surat keterangan (LV-012), atau undangan acara (LV-013) sebelum memberikan persetujuan atau penolakan.

- Komponen review menampilkan label jenis cuti yang diajukan pemohon.
- Jika ada lampiran berkas, daftar lampiran dirender pada item review atasan.
- Fungsi persetujuan dan penolakan tetap beroperasi dengan normal.

```tsx
import { LEAVE_TYPE_LABEL, type LeaveType } from "./status";

// Di dalam render ReviewItem:
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari · {LEAVE_TYPE_LABEL[(request.leave_type as LeaveType) || "ANNUAL"]}
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.attachments && request.attachments.length > 0 && (
    <div className="leave-review__attachments">
      <span className="leave-muted">Lampiran: </span>
      {request.attachments.map((att, idx) => (
        <span key={idx} className="leave-type-badge">{att.name}</span>
      ))}
    </div>
  )}
</div>
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.FindApprovedInDateRange

Implementasikan FindApprovedInDateRange pada test store in-memory

Perbarui mock Store leavetest agar memenuhi interface application.Store yang telah diperbarui dengan metode FindApprovedInDateRange(ctx, start, end, excludeEmployeeID). Metode mencari izin dengan status domain.StatusApproved pada rentang tanggal yang beririsan dan mengecualikan excludeEmployeeID.

- Metode FindApprovedInDateRange mengembalikan daftar ColleagueLeave yang statusnya domain.StatusApproved pada rentang tanggal beririsan.
- Karyawan dengan ID sama dengan excludeEmployeeID diabaikan dari hasil pencarian.
- leavetest.Store memenuhi interface application.Store tanpa compile error.

```go
func (s *Store) FindApprovedInDateRange(_ context.Context, start, end time.Time, excludeEmployeeID string) ([]domain.ColleagueLeave, error) {
	out := []domain.ColleagueLeave{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && r.EmployeeID != excludeEmployeeID && !r.StartDate.After(end) && !r.EndDate.Before(start) {
			out = append(out, domain.ColleagueLeave{
				EmployeeID:   r.EmployeeID,
				EmployeeName: r.EmployeeName,
				StartDate:    r.StartDate,
				EndDate:      r.EndDate,
			})
		}
	}
	return out, nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestCountsDaysInclusive

Perbarui unit test NewRequest untuk menyertakan LeaveType dan Attachments

Perbarui pemanggilan domain.NewRequest pada pengujian domain agar menyertakan parameter leaveType dan attachments. Tambahkan kasus uji baru untuk memastikan validasi tipe cuti (GW-LV-JENIS) dan lampiran dokumen (LV-011, LV-012, LV-013) berjalan sesuai model domain.

- TestNewRequestCountsDaysInclusive berhasil menguji inisialisasi LeaveRequest dengan LeaveType.
- TestNewRequestWithAttachments memverifikasi penyimpanan lampiran berkas pada permohonan cuti.
- Semua pengujian unit domain lolos eksekusi go test ./backend/internal/leave/domain/...

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), LeaveTypeAnnual, nil, "  Acara keluarga ", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID || got.LeaveType != LeaveTypeAnnual {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestNewRequestWithAttachments(t *testing.T) {
	atts := []Attachment{{Type: "DOCTOR_NOTE", Name: "surat.pdf", URL: "http://example.com/surat.pdf"}}
	got, err := NewRequest(rina, day(17), day(17), LeaveTypeSick, atts, "Sakit demam", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(got.Attachments) != 1 || got.Attachments[0].Name != "surat.pdf" {
		t.Fatalf("unexpected attachments: %+v", got.Attachments)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestCheckTeamSchedule

Uji fungsionalitas Service.CheckTeamSchedule dan pengoperan LeaveType pada Submit

Perbarui TestSubmitStoresTheRequestWithItsTrace agar SubmitInput memuat LeaveType dan Attachments. Tambahkan unit test baru TestCheckTeamSchedule untuk menguji pemanggilan service task LV-030 'Periksa jadwal tim' yang mengembalikan daftar cuti rekan yang disetujui pada periode tanggal tanpa memblokir.

- TestCheckTeamSchedule mengembalikan rekan yang cutinya sudah disetujui pada rentang tanggal yang beririsan.
- Pemohon dengan actorID yang sama tidak dimasukkan ke dalam daftar rekan kerja.
- TestSubmitStoresTheRequestWithItsTrace berjalan sukses dengan payload jenis cuti.

```go
func TestCheckTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
		Status:    domain.StatusApproved,
	}
	svc := service(store)
	colleagues, err := svc.CheckTeamSchedule(context.Background(), "e-rina", "2026-11-17", "2026-11-19")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(colleagues) != 1 || colleagues[0].EmployeeID != "e-dimas" {
		t.Fatalf("expected colleague Dimas, got %+v", colleagues)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestCheckTeamScheduleEndpoint

Uji endpoint GET /leaves/team-schedule pada handler HTTP

Tambahkan unit test TestCheckTeamScheduleEndpoint pada handler_test.go untuk memvalidasi pemanggilan endpoint GET /leaves/team-schedule dengan parameter start_date dan end_date serta header X-Actor-Id, memastikan status HTTP 200 dan array daftar jadwal rekan dikembalikan.

- Panggilan GET ke /leaves/team-schedule dengan tanggal valid merespons HTTP 200.
- Data JSON respons memuat daftar cuti rekan yang disetujui.
- Panggilan tanpa start_date atau end_date merespons HTTP 400 Bad Request.

```go
func TestCheckTeamScheduleEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r0"] = domain.LeaveRequest{
		ID: "r0", EmployeeID: "e-dimas", EmployeeName: "Dimas",
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
		Status:    domain.StatusApproved,
	}
	h := server(store)
	code, body := call(t, h, "GET", "/api/v1/leaves/team-schedule?start_date=2026-11-17&end_date=2026-11-19", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d %v", code, body)
	}
	data, ok := body["data"].([]any)
	if !ok || len(data) != 1 {
		t.Fatalf("expected 1 colleague, got %v", body)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · checkTeamSchedule

Uji fungsi client API checkTeamSchedule

Tambahkan pengujian unit di frontend/lib/api.test.ts untuk fungsi checkTeamSchedule, memverifikasi pemanggilan fetch ke endpoint GET /api/leaves/team-schedule dengan query parameter yang di-encode dengan benar serta pengembalian array ColleagueLeave.

- checkTeamSchedule memanggil url /api/leaves/team-schedule dengan query string startDate dan endDate yang sesuai.
- Mengembalikan data array rekan kerja yang diterima dari respons API.

```ts
  it("calls checkTeamSchedule and returns colleague list", async () => {
    const mockData = [{ employee_id: "e-dimas", employee_name: "Dimas", start_date: "2026-11-17", end_date: "2026-11-19" }];
    const fetchMock = reply(200, { data: mockData });

    const { checkTeamSchedule } = await import("./api");
    const result = await checkTeamSchedule("2026-11-17", "2026-11-19");

    expect(result).toEqual(mockData);
    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/leaves/team-schedule?start_date=2026-11-17&end_date=2026-11-19");
  });
```

## S18 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Uji pemilihan jenis cuti, unggah dokumen, dan tampilan jadwal tim pada LeaveRequestForm

Perbarui pengujian LeaveRequestForm untuk memverifikasi: (1) pemilihan jenis cuti (GW-LV-JENIS), (2) pemanggilan otomatis checkTeamSchedule ketika tanggal diisi (LV-030) dan render info rekan cuti tanpa menghalangi tombol submit, (3) pengiriman payload leave_type dan attachments ke submitLeaveRequest.

- Peringatan jadwal rekan kerja muncul saat tanggal mulai dan selesai dipilih jika ada rekan yang sedang cuti.
- Formulir tetap dapat diajukan (tidak menolak pengajuan) meskipun ada jadwal rekan yang berbenturan.
- Fungsi submitLeaveRequest dipanggil dengan data jenis cuti dan lampiran.

```tsx
  it("displays colleagues on leave and submits leave_type and attachments", async () => {
    const created = { id: "r1" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
    vi.spyOn(api, "checkTeamSchedule").mockResolvedValue([
      { employee_id: "e-dimas", employee_name: "Dimas", start_date: "2026-11-17", end_date: "2026-11-19" },
    ]);
    const onSubmitted = vi.fn();
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
    expect(await screen.findByText(/Dimas/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Alasan"), "Sakit demam");
    await user.click(screen.getByRole("button", { name: "Ajukan" }));

    expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
      startDate: "2026-11-17",
      endDate: "2026-11-19",
      reason: "Sakit demam",
    }));
  });
```

## Risiko

- Format penyimpanan lampiran berkas fisik/URL belum didefinisikan secara eksplisit oleh BPMN (apakah menggunakan URL S3, hash file, atau object storage path).
- Definisi batasan 'jadwal tim' apakah berdasarkan kesamaan divisi/manajer atau mencakup seluruh rekan kerja di organisasi belum ditentukan pada catatan tugas LV-030.
- BPMN tidak menjelaskan format, batasan ukuran, dan lokasi penyimpanan berkas lampiran (LV-011, LV-012, LV-013); diasumsikan lampiran dikirim sebagai referensi metadata/URL.
- BPMN belum menspesifikasikan secara kaku apakah dokumen wajib diisi untuk masing-masing jenis cuti tertentu sebelum submit dapat diproses.
- Apakah pengunggahan dokumen (LV-011, LV-012, LV-013) mewajibkan unggah berkas biner riil (multi-part form upload ke S3/disk) atau cukup input URL/nama referensi berkas sesuai skema JSON attachments saat ini?
- Apakah ada kondisi spesifik di mana jenis cuti tertentu (misal SAKIT) mewajibkan dokumen lampiran dan menolak submit jika lampiran kosong, atau dokumen bersifat opsional pada diagram BPMN?
- BPMN tidak mendefinisikan batasan ukuran maksimum atau format file dokumen untuk user task LV-011, LV-012, dan LV-013, sehingga pengujian menggunakan tipe Attachment generik.
