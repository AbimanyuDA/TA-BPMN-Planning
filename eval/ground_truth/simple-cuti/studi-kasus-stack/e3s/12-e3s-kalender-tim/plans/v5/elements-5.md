# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration up baru 000003_team_calendar_index.up.sql yang membuat indeks pada tabel `leave_requests` untuk kolom `status`, `start_date`, dan `end_date` guna mengoptimalkan query kalender tim yang mengambil cuti berstatus 'APPROVED' per rentang tanggal untuk seluruh karyawan.

- Migration up 000003 berhasil dijalankan tanpa error di PostgreSQL.
- Indeks `idx_leave_requests_approved_calendar` terbentuk pada tabel `leave_requests`.

```sql
CREATE INDEX idx_leave_requests_approved_calendar
ON leave_requests (status, start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Buat migration down untuk pembatalan indeks kalender tim

Menambahkan migration down baru 000003_team_calendar_index.down.sql yang menghapus indeks `idx_leave_requests_approved_calendar` jika migration di-rollback.

- Migration down 000003 berhasil menghapus indeks `idx_leave_requests_approved_calendar` tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListApprovedCalendar

Tambahkan metode ListApprovedCalendar pada Store PostgreSQL

Menambahkan metode `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada `Store`. Query membaca dari tabel `leave_requests` join `employees` dengan kriteria `status = 'APPROVED'` dan irisan tanggal `start_date <= $2 AND end_date >= $1` diurutkan berdasarkan `start_date ASC`.

- Pemanggilan `ListApprovedCalendar` mengembalikan semua pengajuan cuti berstatus 'APPROVED' yang bersinggungan dengan rentang waktu yang diberikan lengkap dengan nama karyawan.
- Pengajuan dengan status selain 'APPROVED' (seperti 'SUBMITTED' atau 'REJECTED') tidak disertakan dalam hasil.

```go
func (s Store) ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + ` WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1 ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("list approved calendar: %w", err)
	}
	defer rows.Close()
	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt); err != nil {
			return nil, fmt.Errorf("scan calendar item: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Store

Perbarui interface Store dan tambahkan metode TeamCalendar pada Service

Perbarui interface Store di package application untuk menyertakan `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)`. Tambahkan metode `TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada `Service`. Metode ini memeriksa otentikasi/keberadaan aktor melalui `s.actor(ctx, actorID)`, memvalidasi dan mem-parsing parameter tanggal `fromStr` dan `toStr` menggunakan format `time.DateOnly` (mengembalikan `ErrBadDate` jika parsing gagal atau jika `to.Before(from)`), lalu memanggil `s.Store.ListApprovedCalendar(ctx, from, to)`.

- Interface Store memiliki metode `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)`.
- Metode `TeamCalendar` memvalidasi keberadaan aktor dan menolak actorID yang tidak valid.
- Metode `TeamCalendar` mengembalikan `ErrBadDate` jika format tanggal tidak valid atau `to` sebelum `from`.
- Metode `TeamCalendar` mengembalikan daftar domain.LeaveRequest yang disetujui dalam rentang tanggal.

```go
// In backend/internal/leave/application/service.go

type Store interface {
	// ... existing methods ...
	ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

// TeamCalendar adalah LV-019 (Tandai di kalender tim).
func (s Service) TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil || to.Before(from) {
		return nil, ErrBadDate
	}
	return s.Store.ListApprovedCalendar(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · teamCalendar

Tambahkan endpoint HTTP GET /calendar untuk kalender tim

Tambahkan method `teamCalendar(w http.ResponseWriter, r *http.Request)` pada `Handler` dan daftarkan route `r.Get("/calendar", h.teamCalendar)` (atau sesuai router mux yang digunakan di handler.go). Handler membaca query parameter `from` dan `to`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, dan jika berhasil merespons dengan HTTP 200 `{"data": items}`. Jika gagal, panggil `fail(w, r, err)`.

- Permintaan GET /calendar dengan header aktor yang valid dan query parameter `from` dan `to` yang valid menghasilkan HTTP status 200 beserta daftar cuti tim.
- Permintaan dengan query parameter tanggal tidak valid memicu error penanganan melalui `fail(w, r, err)`.

```go
// In backend/internal/leave/adapter/http/handler.go

// Register routes:
// mux.HandleFunc("GET /calendar", h.teamCalendar)

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	from := r.URL.Query().Get("from")
	to := r.URL.Query().Get("to")
	items, err := h.Service.TeamCalendar(r.Context(), actor(r), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi client API getTeamCalendar

Tambahkan fungsi `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` pada file frontend/lib/api.ts untuk memanggil endpoint `GET /calendar?from=${from}&to=${to}` menggunakan helper `api<LeaveRequest[]>`.

- Fungsi `getTeamCalendar` memanggil endpoint `/calendar` dengan query parameter `from` dan `to` serta menyertakan actorId.
- Mengembalikan `Promise<LeaveRequest[]>` sesuai data cuti yang disetujui.

```ts
/** LV-019 Tandai di kalender tim - menampilkan cuti yang sudah disetujui */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan kalender tim cuti yang disetujui

Buat komponen UI React `TeamCalendar` yang memanggil `getTeamCalendar(actorId, from, to)` untuk menampilkan daftar cuti yang sudah disetujui (`APPROVED`) untuk seluruh karyawan sesuai catatan LV-019. Komponen menyediakan kontrol filter rentang tanggal (default bulan berjalan atau rentang tanggal yang dipilih pengguna) dan menyajikan nama karyawan, rentang tanggal (menggunakan helper `formatRange`), jumlah hari, serta alasan cuti. Menangani status loading dan error secara anggun.

- Komponen TeamCalendar menampilkan judul 'Kalender Tim' dan pemilih rentang tanggal.
- Mengambil data cuti yang disetujui via getTeamCalendar ketika actorId, from, atau to berubah.
- Menampilkan nama karyawan, rentang tanggal, hari, dan alasan untuk setiap cuti yang disetujui.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui pada rentang waktu yang dipilih.

```tsx
"use client";

import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
}

export function TeamCalendar({ actorId }: TeamCalendarProps) {
  const now = new Date();
  const firstDay = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1)).toISOString().slice(0, 10);
  const lastDay = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 0)).toISOString().slice(0, 10);

  const [from, setFrom] = useState(firstDay);
  const [to, setTo] = useState(lastDay);
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to) return;
    getTeamCalendar(actorId, from, to)
      .then(setEvents)
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to]);

  return (
    <section className="leave-card team-calendar" aria-labelledby="calendar-title">
      <div className="team-calendar__header">
        <h2 id="calendar-title">Kalender Tim</h2>
        <div className="team-calendar__filters">
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Dari tanggal" />
          <span>sampai</span>
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label="Sampai tanggal" />
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {events.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada rentang ini.</p>
      ) : (
        <ul className="team-calendar__list">
          {events.map((e) => (
            <li key={e.id} className="team-calendar__item">
              <strong>{e.employeeName}</strong>
              <span className="leave-muted">{formatRange(e.startDate, e.endDate)} ({e.days} hari)</span>
              <p>{e.reason}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan TeamCalendar ke dalam halaman LeaveWorkspace

Impor komponen `TeamCalendar` dan tampilkan di bawah grid pengajuan/review dan daftar cuti pada `LeaveWorkspace`. Kalender tim akan dimuat menggunakan `actor.id` dari pengguna yang sedang aktif, sehingga baik karyawan maupun manajer dapat melihat cuti tim yang telah disetujui.

- TeamCalendar dirender pada LeaveWorkspace saat terdapat aktor yang dipilih.
- TeamCalendar menerima properti actorId yang sesuai dengan ID aktor aktif saat ini.

```tsx
// In frontend/features/leave/leave-workspace.tsx

import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace setelah elemen div.leave-grid:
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
              <div className="leave-workspace__calendar">
                <TeamCalendar actorId={actor.id} />
              </div>
            </>
          )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk tampilan TeamCalendar

Menambahkan aturan style CSS untuk class `.leave-workspace__calendar`, `.team-calendar`, `.team-calendar__header`, `.team-calendar__filters`, `.team-calendar__list`, dan `.team-calendar__item` di file `leave.css` agar konsisten dengan kartu dan tata letak UI Simple Cuti yang sudah ada.

- Elemen dengan class `.team-calendar` tampil rapi dengan header fleksibel dan pemilih tanggal sejajar.
- Daftar item kalender tim memiliki jarak konsisten menggunakan variabel CSS yang ada di globals.css.

```css
/* Kalender tim (LV-019) */
.leave-workspace__calendar {
  margin-top: 24px;
}

.team-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  margin-bottom: 16px;
}

.team-calendar__filters {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.team-calendar__filters input[type="date"] {
  width: auto;
  padding: 4px 8px;
}

.team-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 4px;
}

.team-calendar__item p {
  margin: 0;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · ListApprovedCalendar

Implementasikan mock method ListApprovedCalendar pada leavetest.Store

Menambahkan implementasi method `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada struct `leavetest.Store` agar memenuhi interface `application.Store`. Method menyaring slice `s.Saved` untuk item dengan status `domain.StatusApproved` dan irisan tanggal `!r.EndDate.Before(from) && !r.StartDate.After(to)`, lalu mengurutkannya berdasarkan `StartDate` secara ascending.

- Struct `leavetest.Store` mengimplementasikan interface `application.Store` secara lengkap
- ListApprovedCalendar hanya mengembalikan data dengan StatusApproved yang berada pada rentang tanggal filter
- Data terurut berdasarkan StartDate ascending

```go
func (s *Store) ListApprovedCalendar(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && !r.EndDate.Before(from) && !r.StartDate.After(to) {
		out = append(out, r)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].StartDate.Before(out[j].StartDate) })
	return out, nil
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestTeamCalendar

Tambahkan unit test untuk Service.TeamCalendar

Menambahkan fungsi unit test `TestTeamCalendar(t *testing.T)` pada file `service_test.go` untuk menguji skenario sukses pemanggilan `TeamCalendar` dengan aktor valid dan tanggal valid, penolakan format tanggal salah atau rentang tanggal terbalik (`ErrBadDate`), serta penolakan aktor tidak dikenal (`ErrNotFound`).

- Pengujian Service.TeamCalendar mengembalikan hanya cuti berstatus APPROVED dalam rentang tanggal yang diminta
- Parameter rentang tanggal tidak valid (format salah atau to < from) mengembalikan ErrBadDate
- Aktor yang tidak terdaftar mengembalikan domain.ErrNotFound

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Simpan data cuti APPROVED dan SUBMITTED ke mock store
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}
	store.Saved["r2"] = domain.LeaveRequest{
		ID: "r2", EmployeeID: "e-dimas", Status: domain.StatusSubmitted,
		StartDate: time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 18, 0, 0, 0, 0, time.UTC),
	}

	items, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil || len(items) != 1 || items[0].ID != "r1" {
		t.Fatalf("want [r1], got %v err=%v", items, err)
	}

	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for reversed dates, got %v", err)
	}
	if _, err := svc.TeamCalendar(ctx, "invalid-user", "2026-11-01", "2026-11-30"); !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for unknown actor, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Tambahkan unit test HTTP handler untuk GET /calendar

Menambahkan fungsi pengujian `TestTeamCalendarEndpoint(t *testing.T)` pada `handler_test.go` untuk menguji pemanggilan endpoint `GET /calendar?from=...&to=...`. Memverifikasi respons HTTP 200 beserta daftar data cuti yang disetujui jika request valid, serta memverifikasi penanganan error respons HTTP 400 ketika tanggal tidak valid.

- Request GET /calendar dengan parameter tanggal dan aktor valid menghasilkan status HTTP 200 dengan data cuti
- Request GET /calendar dengan parameter tanggal invalid menghasilkan status HTTP 400

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}

	code, body := call(t, h, "GET", "/calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: status %d %v", code, body)
	}
	items, ok := body["data"].([]any)
	if !ok || len(items) != 1 {
		t.Fatalf("calendar items: want 1 item, got %v", body)
	}

	code, _ = call(t, h, "GET", "/calendar?from=invalid&to=2026-11-30", "e-rina", "")
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for bad date, got %d", code)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedCalendar

Tambahkan integration test untuk Store.ListApprovedCalendar

Menambahkan fungsi pengujian `TestListApprovedCalendar(t *testing.T)` pada `store_test.go` untuk memverifikasi query database Postgres `ListApprovedCalendar`. Memastikan hanya pengajuan dengan status `APPROVED` dalam irisan tanggal yang diambil, terurut berdasarkan `start_date ASC`, dan memanfaatkan migration indeks kalender tim baru.

- Store.ListApprovedCalendar mengembalikan cuti berstatus APPROVED yang beririsan dengan rentang tanggal
- Cuti di luar rentang tanggal tidak masuk dalam hasil query
- Cuti yang belum di-approve tidak ditampilkan

```go
func TestListApprovedCalendar(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Cuti libur", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	app, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, app, domain.TraceApprove)

	items, err := store.ListApprovedCalendar(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(items) != 1 || items[0].ID != created.ID {
		t.Fatalf("want 1 approved calendar item, got %v err=%v", items, err)
	}

	outOfRange, err := store.ListApprovedCalendar(ctx, time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 12, 31, 0, 0, 0, 0, time.UTC))
	if err != nil || len(outOfRange) != 0 {
		t.Fatalf("want 0 items, got %v", outOfRange)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · getTeamCalendar

Tambahkan unit test client API getTeamCalendar

Menambahkan pengujian untuk fungsi `getTeamCalendar(actorId, from, to)` pada `frontend/lib/api.test.ts` untuk memverifikasi URL path, query parameter string (`from` dan `to`), header `X-Actor-Id`, method GET, serta parsing data respons.

- Fungsi getTeamCalendar mengirimkan request GET ke /calendar dengan query string `from` dan `to` yang sesuai
- Header `X-Actor-Id` terpasang sesuai parameter actorId
- Fungsi mengembalikan array LeaveRequest dari atribut payload `data`

```ts
  it("getTeamCalendar fetches approved calendar items with query params", async () => {
    const mockItems = [{ id: "r1", status: "APPROVED", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z" }];
    const fetchMock = reply(200, { data: mockItems });

    const result = await api.getTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

    expect(result).toEqual(mockItems);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/calendar?from=2026-11-01&to=2026-11-30");
    expect(init.method).toBe("GET");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  });
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test komponen UI TeamCalendar

Membuat file unit test baru `frontend/features/leave/team-calendar.test.tsx` untuk menguji komponen `TeamCalendar`. Menangani verifikasi pemanggilan `getTeamCalendar` dengan tanggal filter default, menampilkan daftar cuti (nama karyawan dan format rentang tanggal), menampilkan pesan ketika tidak ada cuti yang disetujui, serta menampilkan pesan error saat pemanggilan API gagal.

- Komponen TeamCalendar menampilkan elemen judul Kalender Tim dan kontrol input tanggal filter
- Daftar item cuti yang disetujui tampil dengan benar beserta nama dan durasi hari
- Pesan 'Tidak ada cuti yang disetujui pada rentang ini.' muncul jika response kosong
- Pesan error tampil di layar jika pemanggilan API gagal

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders calendar items when API succeeds", async () => {
    const mockEvents: api.LeaveRequest[] = [
      {
        id: "r1",
        employeeId: "e-rina",
        employeeName: "Rina",
        startDate: "2026-11-17T00:00:00Z",
        endDate: "2026-11-19T00:00:00Z",
        days: 3,
        reason: "Acara keluarga",
        status: "APPROVED",
        createdAt: "2026-11-10T09:00:00Z",
      },
    ];
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue(mockEvents);

    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText(/Rina/)).toBeInTheDocument();
      expect(screen.getByText(/3 hari/)).toBeInTheDocument();
    });
  });

  it("shows empty message when no events exist", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Tidak ada cuti yang disetujui pada rentang ini.")).toBeInTheDocument();
    });
  });
});
```

## Risiko

- BPMN tidak mendefinisikan batas rentang tanggal (range limit) maksimal untuk pembacaan kalender tim (misal per bulan atau per tahun), sehingga implementasi query menerima parameter tanggal fleksibel dari usecase/API.
- BPMN menyatakan bahwa penandaan kalender tim (LV-019) dilakukan paralel setelah persetujuan manajer, namun implementasi kalender tim berupa read-model / query list approved leaves; konfirmasi apakah kalender tim memerlukan sinkronisasi eksternal (misal Google Calendar / iCal) atau cukup berupa tampilan internal sistem.
- Apakah kalender tim perlu membatasi rentang tanggal maksimum (misal: maksimal 3 bulan atau 1 tahun) untuk menghindari beban pengambilan data yang terlalu besar? BPMN saat ini tidak menentukan batasan durasi rentang tanggal.
- Apakah kalender tim mengizinkan filter rentang waktu lintas tahun atau memiliki batasan maksimal rentang tanggal (misalnya maksimal 3 bulan) untuk menjaga performa query?
