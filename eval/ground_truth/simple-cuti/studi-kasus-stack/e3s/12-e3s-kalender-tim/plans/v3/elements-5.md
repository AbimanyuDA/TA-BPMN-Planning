# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mengoptimalkan pembacaan cuti yang disetujui (APPROVED) pada rentang tanggal kalender tim.

- Migrasi 000003_team_calendar_indices.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_calendar tercipta di tabel leave_requests untuk baris berstatus APPROVED.

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Hapus indeks kalender tim pada rollback migrasi

Menambahkan skrip pembatalan (down migration) untuk menghapus indeks idx_leave_requests_calendar jika migrasi di-rollback.

- Migrasi 000003_team_calendar_indices.down.sql berhasil mengeksekusi DROP INDEX tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListCalendarEntries

Tambahkan method query kalender cuti yang disetujui pada Store

Menambahkan method ListCalendarEntries (atau query pendukung kalender) pada Store untuk mengambil daftar leave request berstatus APPROVED dalam rentang tanggal tertentu beserta nama karyawan.

- Method ListCalendarEntries mengembalikan semua cuti berstatus APPROVED yang beririsan dengan rentang tanggal yang diminta.
- Data karyawan (nama) ikut terambil melalui relasi JOIN employees.

```go
func (s Store) ListCalendarEntries(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("list calendar entries: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · CalendarEntry

Tambahkan model entitas kalender tim dan konstanta trace LV-019

Definisikan tipe entitas atau data untuk kalender tim (misalnya CalendarEntry) serta trace/action baru untuk menandai kalender setelah cuti disetujui, sesuai tugas sistem LV-019.

- Model CalendarEntry memiliki atribut request_id, employee_id, employee_name, start_date, dan end_date
- Tersedia fungsi pemetaan NewCalendarEntry dari domain LeaveRequest yang disetujui

```go
const (
	TraceMarkCalendar = "MARK_CALENDAR"
)

type CalendarEntry struct {
	RequestID    string    `json:"request_id"`
	EmployeeID   string    `json:"employee_id"`
	EmployeeName string    `json:"employee_name"`
	StartDate    time.Time `json:"start_date"`
	EndDate      time.Time `json:"end_date"`
}

func NewCalendarEntry(req LeaveRequest) CalendarEntry {
	return CalendarEntry{
		RequestID:    req.ID,
		EmployeeID:   req.EmployeeID,
		EmployeeName: req.EmployeeName,
		StartDate:    req.StartDate,
		EndDate:      req.EndDate,
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Review

Perbarui alur persetujuan cuti untuk memanggil penandaan kalender tim (LV-019) dan sediakan query kalender

Perbarui interface Store dan implementasi Service.Review sehingga jika keputusan adalah persetujuan (approve), sistem memanggil penyimpanan entri ke kalender tim sesuai tugas LV-019. Tambahkan method TeamCalendar untuk membaca data kalender tim yang disetujui per rentang tanggal.

- Persetujuan cuti (Review dengan DecisionApprove) otomatis memicu MarkCalendar pada Store
- Method TeamCalendar memanggil Store.TeamCalendar dengan rentang tanggal yang diberikan

```go
// In Store interface, add:
// MarkCalendar(ctx context.Context, entry domain.CalendarEntry) error
// TeamCalendar(ctx context.Context, from, to time.Time) ([]domain.CalendarEntry, error)

if decision == domain.DecisionApprove {
	entry := domain.NewCalendarEntry(decided)
	if err := s.Store.MarkCalendar(ctx, entry); err != nil {
		return domain.LeaveRequest{}, err
	}
}

func (s Service) TeamCalendar(ctx context.Context, from, to time.Time) ([]domain.CalendarEntry, error) {
	return s.Store.TeamCalendar(ctx, from, to)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan HTTP handler endpoint untuk kalender tim

Tambahkan route dan handler teamCalendar pada Handler HTTP untuk mengambil daftar cuti yang telah disetujui pada kalender tim berdasarkan parameter rentang tanggal.

- GET /calendar (atau path kalender yang dikonfigurasi) mengembalikan HTTP 200 dengan daftar entri kalender tim
- Query parameter tanggal yang tidak valid menghasilkan penanganan error yang sesuai

```go
func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	fromStr := r.URL.Query().Get("from")
	toStr := r.URL.Query().Get("to")
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	entries, err := h.Service.TeamCalendar(r.Context(), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": entries})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi pemanggilan API kalender tim pada frontend client

Definisikan tipe CalendarEntry dan fungsi getTeamCalendar pada lib client frontend untuk mengambil data kalender tim dari backend.

- Fungsi getTeamCalendar memanggil endpoint GET /calendar dengan query string from dan to
- Respons diparsing sebagai array dari CalendarEntry

```tsx
export interface CalendarEntry {
  request_id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
}

/** LV-019 Tandai di kalender tim - baca kalender */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<CalendarEntry[]> {
  return api<CalendarEntry[]>(`/calendar?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`, actorId, {
    method: "GET",
  });
}
```

## S8 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Buat komponen TeamCalendar yang menerima daftar permintaan cuti (requests), menyaring permohonan dengan status APPROVED, lalu menampilkannya dikelompokkan atau diurutkan berdasarkan tanggal beserta nama karyawan untuk memenuhi tugas sistem LV-019.

- Komponen TeamCalendar merender elemen section dengan heading 'Kalender Tim'.
- Hanya permintaan cuti berstatus 'APPROVED' yang ditampilkan dalam daftar kalender tim.
- Menampilkan pesan 'Tidak ada cuti yang disetujui pada kalender.' apabila tidak ada cuti berstatus disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approvedRequests = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approvedRequests.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada kalender.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approvedRequests.map((item) => (
            <li key={item.id} className="leave-calendar__item">
              <span className="leave-calendar__date">{formatRange(item.startDate, item.endDate)}</span>
              <span className="leave-calendar__name">{item.employeeName}</span>
              <span className="leave-calendar__days">({item.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-calendar

Tambahkan gaya tampilan untuk kalender tim

Tambahkan aturan CSS baru untuk komponen kalender tim (.leave-calendar, .leave-calendar__list, .leave-calendar__item, .leave-calendar__date, .leave-calendar__name) agar selaras dengan estetika tampilan kartu cuti yang ada.

- Kelas `.leave-calendar__list` dan `.leave-calendar__item` diterapkan dengan padding dan border separator yang tepat.
- Item terakhir pada `.leave-calendar__item` tidak memiliki border bawah.
- Gaya kalender konsisten menggunakan variabel CSS yang ada seperti `var(--color-line)` dan `var(--color-ink)`.

```css
.leave-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-calendar__item:last-child {
  border-bottom: 0;
}

.leave-calendar__date {
  font-weight: 600;
  color: var(--color-ink);
}

.leave-calendar__name {
  color: var(--color-ink-muted);
}

.leave-calendar__days {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian TestSubmitThenApprove untuk memverifikasi pencatatan event LV-019

Sesuaikan ekspektasi event log pada TestSubmitThenApprove agar mencakup langkah LV-019 (Tandai di kalender tim) yang berjalan setelah atau bersamaan dengan persetujuan permintaan cuti (LV-003).

- TestSubmitThenApprove berhasil dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Pengujian memvalidasi bahwa event dengan Trace LV-019 tercatat di store log setelah proses approve.

```go
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveMarksTeamCalendar

Tambahkan unit test persetujuan yang menandai cuti di kalender tim

Tambahkan test case pada service_test.go untuk memastikan pemanggilan service Approve mencatat event dengan Trace LV-019 (Tandai di kalender tim).

- Unit test TestApproveMarksTeamCalendar berhasil lulus saat menjalankan go test ./backend/internal/leave/application/...
- Store log memverifikasi keberadaan entri dengan Trace 'LV-019'.

```go
func TestApproveMarksTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	err = svc.Approve(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("approve failed: %v", err)
	}
	hasCalendarTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected trace LV-019 in log, got %+v", store.Log)
	}
}
```

## Risiko

- Apakah 'Tandai di kalender tim' membutuhkan entitas/tabel kalender tersendiri atau cukup membaca view/query data cuti yang sudah berstatus APPROVED?
- Apakah ada integrasi kalender pihak ketiga (misalnya Google Calendar atau Outlook) yang dimaksud oleh LV-019, atau hanya internal view database aplikasi?
- BPMN tidak menjelaskan apakah penandaan kalender tim (LV-019) disimpan pada tabel terpisah atau cukup berupa query agregat status 'APPROVED' dari tabel permintaan cuti yang sudah ada.
- BPMN tidak merinci bagaimana sinkronisasi dilakukan jika ada pembatalan cuti yang telah disetujui.
- Bagaimana struktur data integrasi kalender tim ke depannya jika diperlukan tampilan visual kalender bulanan (grid bulanan) alih-alih daftar cuti disetujui per tanggal?
- BPMN tidak merinci format struktur data kalender tim atau apakah kalender tim memerlukan integrasi sistem eksternal; implementasi saat ini diasumsikan berupa pencatatan trace log internal LV-019.
