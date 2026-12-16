# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration UP 000003 yang membuat indeks pada tabel `leave_requests` untuk mempercepat query kalender tim berdasarkan status 'APPROVED' dan rentang tanggal (start_date, end_date).

- Migration file 000003_team_calendar_indices.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_calendar terbentuk di tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (status, start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Buat rollback migration untuk indeks kalender tim

Menambahkan migration DOWN 000003 untuk menghapus indeks `idx_leave_requests_calendar` jika rollback dilakukan.

- Migration file 000003_team_calendar_indices.down.sql berhasil dijalankan untuk rollback.
- Indeks idx_leave_requests_calendar berhasil dihapus.

```sql
DROP INDEX IF EXISTS idx_leave_requests_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListApprovedByRange

Implementasikan metode ListApprovedByRange pada Store

Menambahkan fungsi query pada postgres `Store` untuk mengambil daftar cuti berstatus APPROVED dalam rentang tanggal tertentu beserta nama karyawan dari tabel `employees`.

- Fungsi ListApprovedByRange mengembalikan semua cuti yang berstatus APPROVED yang bertumpukan dengan rentang `from` hingga `to`.
- Error scanning ditangani dan di-wrap sesuai konvensi Store.

```go
func (s Store) ListApprovedByRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`, to, from)
	if err != nil {
		return nil, fmt.Errorf("query approved leaves: %w", err)
	}
	defer rows.Close()

	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		var revID string
		if err := rows.Scan(
			&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate,
			&req.Days, &req.Reason, &req.Status, &revID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt,
		); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		req.ReviewerID = revID
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · CalendarEntries

Tambah query kalender tim pada application service

Menambahkan metode CalendarEntries ke Service untuk mendukung tugas sistem LV-019 (Tandai di kalender tim / kalender menampilkan cuti yang sudah disetujui untuk semua karyawan).

- Metode CalendarEntries memverifikasi keberadaan aktor yang melakukan permintaan
- Mengembalikan daftar leave request dengan status approved dari store

```go
// CalendarEntries returns approved leaves for team calendar (LV-019).
func (s Service) CalendarEntries(ctx context.Context, actorID string) ([]domain.LeaveRequest, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedRequests(ctx)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · calendar

Tambah endpoint HTTP untuk kalender cuti tim

Menambahkan route dan method calendar pada HTTP Handler untuk melayani endpoint GET /calendar.

- Endpoint GET /calendar terdaftar pada routing Handler
- Mengembalikan HTTP 200 dengan payload json {"data": entries} saat sukses
- Mengembalikan respons kesalahan yang sesuai jika otentikasi/aktor tidak valid

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	entries, err := h.Service.CalendarEntries(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": entries})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · fetchCalendarEntries

Tambah fungsi client API kalender tim

Menambahkan pemanggilan API fetchCalendarEntries untuk mengambil data kalender cuti tim.

- Fungsi fetchCalendarEntries memanggil endpoint GET /calendar dengan menyertakan actorId
- Mengembalikan Promise berupa array LeaveRequest

```ts
/** LV-019 Tandai di kalender tim */
export function fetchCalendarEntries(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/calendar", actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Buat komponen React TeamCalendar yang memfilter daftar permohonan cuti untuk hanya menyertakan status APPROVED, mengurutkannya berdasarkan tanggal mulai, dan menampilkannya sebagai daftar/kalender tim yang memuat nama karyawan serta rentang tanggal.

- Komponen TeamCalendar hanya menampilkan item dengan status APPROVED.
- Menampilkan pesan 'Belum ada cuti yang disetujui.' ketika tidak ada cuti berstatus APPROVED.
- Menampilkan nama karyawan dan rentang tanggal untuk setiap cuti yang disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests
    .filter((r) => r.status === "APPROVED")
    .sort((a, b) => a.startDate.localeCompare(b.startDate));

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="team-calendar__item">
              <span className="team-calendar__who">{item.employeeName}</span>
              <span className="team-calendar__dates">{formatRange(item.startDate, item.endDate)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan komponen TeamCalendar ke dalam LeaveWorkspace

Impor TeamCalendar dan render di dalam LeaveWorkspace di bawah LeaveList atau di kolom terkait agar seluruh karyawan dapat melihat kalender tim cuti yang disetujui.

- Komponen TeamCalendar terpasang di LeaveWorkspace dan menerima data requests.
- Saat ada cuti yang baru disetujui, kalender tim otomatis terbarukan.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-sidebar">
    <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
    <TeamCalendar requests={allRequests} />
  </div>
  {/* panel lainnya */}
</div>
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .team-calendar

Tambahkan aturan CSS styling untuk TeamCalendar

Tambahkan class CSS .team-calendar, .team-calendar__list, .team-calendar__item, .team-calendar__who, dan .team-calendar__dates sesuai panduan desain dan token variabel CSS yang sudah ada.

- Styling .team-calendar selaras dengan token warna dan spasi leave.css.
- Daftar kalender tim tersusun rapi tanpa bullet default dan memiliki pembatas antar elemen.

```css
.team-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--color-line);
}

.team-calendar__item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.team-calendar__who {
  font-weight: 600;
}

.team-calendar__dates {
  color: var(--color-ink-muted);
  font-size: 0.875rem;
}
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP approve dan tambahkan pengujian endpoint kalender tim

Sesuaikan `TestSubmitThenApprove` agar memverifikasi pencatatan trace `LV-019` di samping `LV-003` setelah persetujuan cuti (perubahan parallel gateway GW-LV-SETUJU-SPLIT / LV-019). Tambahkan fungsi pengujian baru `TestTeamCalendar` untuk menguji pemanggilan endpoint kalender tim.

- TestSubmitThenApprove lolos verifikasi trace LV-003 dan LV-019 dalam event log
- TestTeamCalendar memverifikasi pemanggilan GET /api/v1/team-calendar mengembalikan status HTTP 200 OK beserta data entri cuti yang disetujui

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body = call(t, h, "GET", "/api/v1/team-calendar", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: %d %v", code, body)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go

Tambahkan unit test untuk query kalender tim pada Service

Tambahkan unit test `TestApproveLogsCalendarEventAndFetchesCalendar` di `service_test.go` untuk memverifikasi eksekusi persetujuan cuti mencatat event trace LV-019 dan service query TeamCalendar mengembalikan cuti yang telah disetujui.

- `go test ./backend/internal/leave/application/...` berjalan sukses tanpa error
- Memastikan entri cuti yang berstatus disetujui muncul pada hasil TeamCalendar

```go
func TestApproveLogsCalendarEvent(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	_, err = svc.Approve(context.Background(), "e-budi", req.ID, ApproveInput{})
	if err != nil {
		t.Fatalf("approve: %v", err)
	}
	cal, err := svc.TeamCalendar(context.Background(), "e-rina")
	if err != nil || len(cal) == 0 {
		t.Fatalf("want calendar items, got %v (err: %v)", cal, err)
	}
}
```

## S12 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test komponen kalender tim frontend

Tulis pengujian Vitest dan React Testing Library untuk komponen TeamCalendar yang menampilkan daftar/entri cuti yang disetujui untuk semua karyawan sesuai catatan NOTE-LV-019.

- Pengujian Vitest me-render data kalender tim yang disetujui dan memverifikasi nama karyawan serta tanggal cuti tampil
- Tes berjalan sukses dengan `vitest run frontend/features/leave/team-calendar.test.tsx`

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave entries across team members", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      { id: "r1", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19", days: 3 }
    ]);
    render(<TeamCalendar actorId="e-budi" />);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText(/2026-11-17/)).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah service task LV-019 memerlukan tabel kalender eksternal atau sinkronisasi ke sistem kalender pihak ketiga (misal Google Calendar/Outlook) daripada hanya membaca langsung dari database leave_requests?
- Apakah kalender tim memerlukan rentang filter tanggal tertentu (seperti bulan/tahun) atau selalu mengembalikan semua cuti yang telah disetujui?
- BPMN tidak mendefinisikan batas rentang waktu tampilan kalender tim (apakah hanya bulan berjalan, masa mendatang, atau seluruh riwayat permohonan).
- Format representasi visual kalender tim (apakah tabel per tanggal, view grid bulanan, atau daftar timeline) belum dispesifikasi detail pada BPMN selain anotasi NOTE-LV-019.
