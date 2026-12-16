# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration file 000003_team_calendar_index.up.sql yang membuat indeks parsial pada tabel leave_requests untuk status 'APPROVED' dengan kolom start_date dan end_date guna mendukung query kalender tim.

- Migration up berjalan tanpa error pada PostgreSQL
- Indeks idx_leave_requests_approved_calendar terdaftar pada skema tabel leave_requests

```sql
CREATE INDEX idx_leave_requests_approved_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim saat rollback

Menambahkan migration file 000003_team_calendar_index.down.sql untuk menghapus indeks idx_leave_requests_approved_calendar saat rollback migrasi.

- Migration down berhasil dijalankan dan menghapus indeks idx_leave_requests_approved_calendar tanpa error

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedByDateRange

Tambahkan method query kalender tim di postgres store

Menambahkan method ListApprovedByDateRange pada struct Store untuk mengambil daftar permohonan cuti dengan status 'APPROVED' yang beririsan dengan rentang tanggal kalender (dari tanggal mulai filter hingga tanggal akhir filter), lengkap dengan relasi nama karyawan.

- ListApprovedByDateRange hanya mengembalikan data dengan status 'APPROVED'
- Daftar cuti mencakup seluruh cuti yang rentang tanggalnya bertabrakan/beririsan dengan parameter from dan to
- Query mengeksekusi pgx scan tanpa runtime panic dan memetakan EmployeeName dari relasi employees

```go
func (s Store) ListApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("list approved leave requests: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service.TeamCalendar

Tambahkan method TeamCalendar pada application service dan interface Store

Perbarui interface Store di package application untuk menyertakan `ListApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` sesuai implementasi adapter postgres. Tambahkan method `TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada `Service` yang memvalidasi bahwa aktor terautentikasi (semua karyawan diizinkan melihat kalender tim), mem-parsing parameter tanggal `from` dan `to` (format `time.DateOnly`), memastikan rentang valid (`!to.Before(from)`), lalu memanggil `s.Store.ListApprovedByDateRange`.

- Service memanggil s.Store.ListApprovedByDateRange dengan parameter tanggal yang sudah ter-parse.
- Mengembalikan ErrBadDate jika format tanggal salah atau to sebelum from.
- Mengembalikan error jika actorID tidak valid.

```go
// Tambahkan pada interface Store:
// ListApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)

// TeamCalendar adalah LV-019 (Tandai di kalender tim).
func (s Service) TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil || to.Before(from) {
		return nil, ErrBadDate
	}
	return s.Store.ListApprovedByDateRange(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.teamCalendar

Tambahkan endpoint HTTP GET /team-calendar pada handler

Tambahkan route `GET /team-calendar` pada registrasi route di handler HTTP. Buat method `teamCalendar(w http.ResponseWriter, r *http.Request)` yang membaca query parameter `from` dan `to`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, dan mengembalikan daftar cuti yang disetujui dengan format JSON `{"data": requests}` atau mengembalikan error via `fail(w, r, err)`.

- GET /team-calendar mengembalikan status 200 OK beserta payload {"data": [...]} ketika query parameter from dan to valid.
- GET /team-calendar merespon status 400 ketika query parameter tanggal tidak valid.

```go
// Pada Routes/Register:
// mux.HandleFunc("GET /team-calendar", h.teamCalendar)

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	from := r.URL.Query().Get("from")
	to := r.URL.Query().Get("to")
	items, err := h.Service.TeamCalendar(r.Context(), actor(r), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	if items == nil {
		items = []domain.LeaveRequest{}
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi client getTeamCalendar di frontend API library

Tambahkan fungsi `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` di `frontend/lib/api.ts` yang memanggil endpoint `GET /team-calendar?from=${from}&to=${to}` menggunakan helper `api<LeaveRequest[]>`.

- Fungsi getTeamCalendar memanggil GET /team-calendar dengan query params from dan to serta header identitas actorId.
- Mengembalikan Promise array LeaveRequest.

```ts
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui per tanggal

Buat komponen `TeamCalendar` yang menerima properti `actorId` dan `reloadKey` (opsional untuk memicu pembaruan data). Komponen ini menyediakan input rentang tanggal (`from` dan `to` dengan nilai awal bulan berjalan: tanggal 1 hingga akhir bulan), memanggil fungsi `getTeamCalendar(actorId, from, to)` dari `@/lib/api`, dan menampilkan daftar atau tabel cuti yang disetujui untuk semua karyawan. Tampilkan nama karyawan, rentang tanggal permohonan, durasi hari, dan alasan cuti. Tangani status memuat (loading) dan pesan error bila pengambilan data gagal.

- Komponen TeamCalendar merender heading 'Kalender tim' dan kontrol filter tanggal mulai (from) serta tanggal selesai (to).
- Memanggil getTeamCalendar dengan actorId, from, dan to yang aktif.
- Menampilkan daftar cuti karyawan yang disetujui dengan nama karyawan, rentang tanggal, durasi hari, dan alasan.
- Menampilkan pesan 'Tidak ada cuti yang disetujui pada periode ini.' ketika data kosong.

```tsx
import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  reloadKey?: number;
}

export function TeamCalendar({ actorId, reloadKey }: TeamCalendarProps) {
  const now = new Date();
  const firstDay = new Date(Date.UTC(now.getFullYear(), now.getMonth(), 1)).toISOString().slice(0, 10);
  const lastDay = new Date(Date.UTC(now.getFullYear(), now.getMonth() + 1, 0)).toISOString().slice(0, 10);
  const [from, setFrom] = useState(firstDay);
  const [to, setTo] = useState(lastDay);
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to) return;
    getTeamCalendar(actorId, from, to)
      .then((data) => { setEvents(data); setError(null); })
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to, reloadKey]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="calendar-title">
      <div className="leave-calendar__header">
        <h2 id="calendar-title">Kalender tim</h2>
        <div className="leave-calendar__filters">
          <label>Dari <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>Sampai <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {events.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada periode ini.</p>
      ) : (
        <ul className="leave-calendar__list">
          {events.map((ev) => (
            <li key={ev.id} className="leave-calendar__item">
              <strong>{ev.employeeName}</strong>
              <span className="leave-muted">{formatRange(ev.startDate, ev.endDate)} ({ev.days} hari)</span>
              <span>{ev.reason}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan TeamCalendar pada LeaveWorkspace untuk semua karyawan

Impor komponen `TeamCalendar` ke dalam `leave-workspace.tsx`. Tambahkan state `calendarKey` (atau picu update saat fungsi `reload` dipanggil) sehingga saat pengajuan cuti baru disetujui, kalender tim ikut dimuat ulang secara otomatis. Tempatkan `<TeamCalendar actorId={actor.id} reloadKey={calendarKey} />` di dalam tampilan `LeaveWorkspace` agar dapat dilihat oleh semua peran (baik 'employee' maupun 'manager') sesuai catatan BPMN LV-019.

- Komponen TeamCalendar terpasang pada LeaveWorkspace dan dirender untuk user dengan role manager maupun employee.
- Saat aksi persetujuan (approve) pada LeaveReviewPanel selesai dijalankan dan memicu reload(), TeamCalendar ikut menyegarkan datanya.

```tsx
import { TeamCalendar } from "./team-calendar";
// ... di dalam LeaveWorkspace
  const [calendarKey, setCalendarKey] = useState(0);

  const reload = useCallback(() => {
    if (!actorId) return;
    setCalendarKey((k) => k + 1);
    listLeaveRequests(actorId)
      .then((list) => {
        setRequests(list);
        setError(null);
      })
      .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
  }, [actorId]);

// ... di dalam return JSX setelah leave-grid:
      {actor && (
        <>
          <div className="leave-grid">
            {manager ? (
              <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
            ) : (
              <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
            )}
            <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
          </div>
          <TeamCalendar actorId={actor.id} reloadKey={calendarKey} />
        </>
      )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS styling untuk TeamCalendar

Tambahkan styling kelas `.leave-calendar`, `.leave-calendar__header`, `.leave-calendar__filters`, `.leave-calendar__list`, dan `.leave-calendar__item` di `frontend/features/leave/leave.css` agar tampilan kalender konsisten dengan komponen `leave-card`, penataan grid/flex, jarak (spacing), batas (border), dan tipografi yang sudah ada pada aplikasi.

- Elemen dengan kelas .leave-calendar memiliki margin atas pemisah dari leave-grid.
- Filter tanggal pada kalender tertata rapi secara horizontal dan responsif.
- Item pada kalender tim tersusun teratur dengan pemisah border garis bawah yang sesuai variabel tema (--color-line).

```css
.leave-calendar {
  margin-top: 24px;
}

.leave-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.leave-calendar__filters {
  display: flex;
  gap: 12px;
  align-items: center;
  font-size: 0.875rem;
}

.leave-calendar__filters label {
  display: flex;
  align-items: center;
  gap: 6px;
}

.leave-calendar__filters input[type="date"] {
  width: auto;
  padding: 4px 8px;
}

.leave-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: grid;
  grid-template-columns: minmax(140px, 200px) minmax(180px, 260px) minmax(0, 1fr);
  gap: 12px;
  align-items: baseline;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
  font-size: 0.9375rem;
}

.leave-calendar__item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · ListApprovedByDateRange

Implementasikan ListApprovedByDateRange pada test store

Tambahkan method ListApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada *leavetest.Store agar memenuhi interface application.Store yang baru. Method ini menyaring s.Saved untuk permintaan dengan status domain.StatusApproved yang beririsan dengan [from, to] (r.StartDate <= to && r.EndDate >= from) dan mengurutkannya berdasarkan StartDate.

- leavetest.Store mengimplementasikan interface application.Store secara lengkap
- ListApprovedByDateRange hanya mengembalikan cuti berstatus APPROVED dalam rentang tanggal yang bersinggungan

```go
func (s *Store) ListApprovedByDateRange(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && !r.StartDate.After(to) && !r.EndDate.Before(from) {
			out = append(out, r)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].StartDate.Before(out[j].StartDate) })
	return out, nil
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestTeamCalendar

Tambahkan pengujian Service.TeamCalendar

Tambahkan pengujian unit TestTeamCalendar pada package application untuk memverifikasi LV-019. Uji bahwa aktor yang tidak valid mengembalikan domain.ErrNotFound, format tanggal tidak valid atau to < from mengembalikan ErrBadDate, serta pengembalian data cuti APPROVED berhasil diambil dari store.

- Aktor tidak terdaftar mengembalikan error domain.ErrNotFound
- Rentang tanggal tidak valid atau format salah mengembalikan ErrBadDate
- Permintaan valid mengembalikan daftar cuti disetujui dari Store

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Unknown actor
	if _, err := svc.TeamCalendar(ctx, "unknown", "2026-11-01", "2026-11-30"); !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound, got %v", err)
	}

	// Invalid date range
	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}

	// Success fetch
	list, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(list) != 0 {
		t.Fatalf("expected empty list, got %d", len(list))
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Tambahkan pengujian HTTP GET /team-calendar

Tambahkan fungsi test TestTeamCalendarEndpoint pada handler_test.go untuk memverifikasi endpoint GET /team-calendar. Tes mencakup: verifikasi pemanggilan tanpa actor mengembalikan 401 Unauthorized, query parameter tidak valid mengembalikan 400 Bad Request, dan pemanggilan sukses mengembalikan JSON { data: [...] } dengan status 200 OK.

- Request tanpa header X-Actor-Id menghasilkan status HTTP 401
- Request dengan parameter tanggal tidak valid menghasilkan HTTP 400
- Request valid mengembalikan HTTP 200 dengan struktur JSON { "data": [...] }

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Missing actor
	code, _ := call(t, h, "GET", "/api/v1/team-calendar?from=2026-11-01&to=2026-11-30", "", "")
	if code != http.StatusUnauthorized {
		t.Fatalf("want 401, got %d", code)
	}

	// Bad dates
	code, _ = call(t, h, "GET", "/api/v1/team-calendar?from=invalid&to=2026-11-30", "e-rina", "")
	if code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d", code)
	}

	// Success
	code, body := call(t, h, "GET", "/api/v1/team-calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
	if _, ok := body["data"]; !ok {
		t.Fatalf("missing data key in response: %v", body)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedByDateRange

Tambahkan pengujian integrasi ListApprovedByDateRange pada postgres store

Tambahkan fungsi test TestListApprovedByDateRange di backend/internal/leave/adapter/postgres/store_test.go yang memverifikasi query database mengembalikan cuti berstatus 'APPROVED' yang tanggalnya beririsan dengan filter from/to, serta mengabaikan permohonan berstatus 'SUBMITTED' atau 'REJECTED'.

- Store.ListApprovedByDateRange mengembalikan baris yang berstatus APPROVED dan beririsan dengan rentang tanggal
- Data dengan status bukan APPROVED tidak ikut terambil

```go
func TestListApprovedByDateRange(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC), "Liburan", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	decided, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, decided, domain.TraceApprove)

	items, err := store.ListApprovedByDateRange(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(items) != 1 {
		t.Fatalf("want 1 item, got %d, err %v", len(items), err)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · getTeamCalendar

Tambahkan unit test untuk fungsi getTeamCalendar

Tambahkan test suite/case di frontend/lib/api.test.ts untuk menguji getTeamCalendar. Pastikan fungsi memanggil fetch dengan URL `/api/v1/team-calendar?from=...&to=...`, metode GET, dan header `X-Actor-Id` yang sesuai.

- getTeamCalendar mengirim request GET ke URL yang memuat query from dan to
- Header X-Actor-Id diteruskan ke request fetch
- Mengembalikan data hasil parsing JSON

```ts
it("fetches team calendar for the date range as the actor", async () => {
  const fetchMock = reply(200, { data: [{ id: "r1", status: "APPROVED" }] });
  const { getTeamCalendar } = await import("./api");

  const result = await getTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

  expect(result).toEqual([{ id: "r1", status: "APPROVED" }]);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/team-calendar?from=2026-11-01&to=2026-11-30");
  expect(init.method).toBe("GET");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test untuk komponen TeamCalendar

Buat file test team-calendar.test.tsx untuk memverifikasi rendering komponen TeamCalendar. Tes mencakup: menampilkan judul 'Kalender tim', memanggil getTeamCalendar dengan actorId dan tanggal awal/akhir default, menampilkan daftar cuti yang disetujui jika ada data, menampilkan pesan 'Tidak ada cuti yang disetujui pada periode ini.' jika kosong, serta menangani error bila API gagal.

- Komponen TeamCalendar menampilkan judul 'Kalender tim'
- Data cuti yang dikembalikan API berhasil dirender di layar
- State kosong menampilkan pesan 'Tidak ada cuti yang disetujui pada periode ini.'
- Kegagalan API memicu tampilan pesan error

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders calendar and displays approved leave events", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      {
        id: "r1",
        employeeId: "e-rina",
        employeeName: "Rina",
        startDate: "2026-11-17T00:00:00Z",
        endDate: "2026-11-19T00:00:00Z",
        days: 3,
        reason: "Liburan",
        status: "APPROVED",
        createdAt: "2026-11-10T09:00:00Z",
      },
    ]);

    render(<TeamCalendar actorId="e-rina" />);

    expect(screen.getByRole("heading", { name: "Kalender tim" })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Rina")).toBeInTheDocument();
      expect(screen.getByText(/Liburan/)).toBeInTheDocument();
    });
  });
});
```

## Risiko

- Apakah kalender tim memerlukan entitas/tabel khusus kalender tersendiri atau cukup membaca view/query dinamis dari leave_requests yang berstatus APPROVED seperti yang diimplementasikan saat ini?
- Format rentang tanggal default (apabila query parameter from/to tidak diisi) belum didefinisikan dalam BPMN, sehingga untuk saat ini query params from dan to wajib disertakan.
