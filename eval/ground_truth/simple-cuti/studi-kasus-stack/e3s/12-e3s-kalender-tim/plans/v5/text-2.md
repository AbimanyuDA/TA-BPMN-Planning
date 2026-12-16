# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel `leave_requests` untuk mengoptimalkan pembacaan kalender cuti bersama/tim (LV-019) yang memfilter status 'APPROVED' dalam rentang tanggal tertentu.

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi
- Indeks `idx_leave_requests_approved_dates` terbuat pada tabel `leave_requests`

```sql
CREATE INDEX idx_leave_requests_approved_dates ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim

Menyediakan rollback migrasi untuk menghapus indeks `idx_leave_requests_approved_dates`.

- Migrasi 000003_team_calendar_index.down.sql berhasil mengeksekusi rollback dan menghapus indeks

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListApprovedCalendar

Tambah method query untuk kalender cuti tim

Menambahkan method `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada `Store`. Query mengambil seluruh cuti berstatus 'APPROVED' di mana rentang tanggal cuti bersinggungan dengan rentang filter (`start_date <= $2 AND end_date >= $1`), menggabungkan data pemohon dari tabel `employees` dan diurutkan berdasarkan `start_date ASC`.

- Method ListApprovedCalendar mengembalikan semua permintaan cuti dengan status 'APPROVED' yang beririsan dengan rentang tanggal yang diberikan
- Permintaan dengan status 'SUBMITTED' atau 'REJECTED' tidak ikut terambil
- Data terurut berdasarkan start_date secara menaik

```go
func (s Store) ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("query calendar leaves: %w", err)
	}
	defer rows.Close()

	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(
			&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days,
			&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt,
		); err != nil {
			return nil, fmt.Errorf("scan calendar row: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method TeamCalendar pada usecase Service dan perbarui interface Store

Menambahkan method `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada antarmuka Store di layer usecase. Menambahkan method `TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada struct `Service`. Method ini memastikan aktor terautentikasi (memanggil `s.actor(ctx, actorID)`), mem-parsing `fromStr` dan `toStr` menggunakan format `time.DateOnly` (kembalikan `ErrBadDate` jika format salah atau jika `to.Before(from)`), lalu memanggil `s.Store.ListApprovedCalendar(ctx, from, to)`.

- Store interface mendefinisikan ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
- Service.TeamCalendar mengembalikan ErrBadDate jika parameter tanggal tidak valid atau to < from
- Service.TeamCalendar mengembalikan error jika actorID tidak valid
- Service.TeamCalendar mengembalikan daftar cuti domain.LeaveRequest dari store ketika parameter valid

```go
type Store interface {
	// ... method lainnya
	ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

// TeamCalendar is LV-019 (Kalender tim cuti disetujui).
func (s Service) TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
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

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan route dan handler teamCalendar pada HTTP adapter

Menambahkan route `GET /calendar` pada `Register(mux *http.ServeMux)` dan implementasi method `teamCalendar(w http.ResponseWriter, r *http.Request)`. Handler mengambil query parameter `from` dan `to` (jika kosong, gunakan default rentang bulan berjalan atau validasi ketersediaannya), memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, menangani error dengan `fail(w, r, err)`, dan mengembalikan daftar cuti dalam format JSON `{"data": leaves}` dengan HTTP status 200.

- Endpoint GET /calendar terdaftar pada HTTP mux
- Permintaan GET /calendar tanpa actor header atau format tanggal salah mengembalikan kode status HTTP sesuai (401/400)
- Permintaan valid mengembalikan status 200 OK beserta list data cuti berstatus APPROVED dalam envelope {"data": ...}

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... route lainnya
	mux.HandleFunc("GET /calendar", h.teamCalendar)
}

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

Tambahkan fungsi pemanggilan API kalender tim pada frontend client

Menambahkan fungsi client `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` di `frontend/lib/api.ts` yang memanggil endpoint `GET /calendar?from=${from}&to=${to}` menggunakan helper `api<LeaveRequest[]>`.

- Fungsi getTeamCalendar diekspor dari frontend/lib/api.ts
- Memanggil GET /calendar dengan query string from dan to serta header identitas actorId
- Mengembalikan Promise yang me-resolve array LeaveRequest

```ts
/** LV-019 Kalender cuti tim yang disetujui */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

Membuat komponen UI `TeamCalendar` yang memuat dan menampilkan cuti yang disetujui (`status === 'APPROVED'`) untuk seluruh karyawan dalam rentang tanggal (default bulan berjalan) berdasarkan LV-019 dan NOTE-LV-019. Memanggil `getTeamCalendar(actorId, from, to)` dari `@/lib/api`. Menyediakan pemilih bulan/filter tanggal dan menampilkan daftar atau kisi jadwal cuti tim beserta nama karyawan, rentang tanggal, dan durasi hari.

- Komponen TeamCalendar berhasil memanggil getTeamCalendar dengan actorId dan rentang tanggal from/to.
- Menampilkan daftar cuti yang disetujui mencakup nama karyawan dan rentang tanggal.
- Menampilkan pesan 'Tidak ada cuti tim pada periode ini.' ketika data kosong.
- Menampilkan pesan error saat pemanggilan API gagal.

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
  const firstDay = new Date(Date.UTC(now.getFullYear(), now.getMonth(), 1)).toISOString().slice(0, 10);
  const lastDay = new Date(Date.UTC(now.getFullYear(), now.getMonth() + 1, 0)).toISOString().slice(0, 10);

  const [from, setFrom] = useState(firstDay);
  const [to, setTo] = useState(lastDay);
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to) return;
    getTeamCalendar(actorId, from, to)
      .then(setLeaves)
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to]);

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <div className="team-calendar__header">
        <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
        <div className="team-calendar__filters">
          <label>Dari <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>Sampai <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {leaves.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti tim pada periode ini.</p>
      ) : (
        <ul className="team-calendar__list">
          {leaves.map((l) => (
            <li key={l.id} className="team-calendar__item">
              <span className="team-calendar__name">{l.employeeName}</span>
              <span className="team-calendar__dates">{formatRange(l.startDate, l.endDate)} ({l.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan TeamCalendar pada LeaveWorkspace

Mengimpor dan merender komponen `TeamCalendar` ke dalam layout `LeaveWorkspace` di bawah grid utama pengajuan cuti dan review/list, sehingga baik karyawan maupun atasan dapat melihat kalender cuti tim yang telah disetujui (LV-019).

- Komponen TeamCalendar terpasang pada halaman /cuti di bawah tampilan leave-grid.
- Komponen menerima prop actorId dari aktor yang sedang aktif terpilih.
- Halaman tetap berfungsi normal baik saat pengguna bertindak sebagai Karyawan maupun Atasan.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace setelah div.leave-grid:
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
              <TeamCalendar actorId={actor.id} />
            </>
          )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk komponen kalender tim

Menambahkan class styling CSS untuk `.team-calendar`, `.team-calendar__header`, `.team-calendar__filters`, `.team-calendar__list`, dan `.team-calendar__item` di `frontend/features/leave/leave.css` agar konsisten dengan desain kartu leave (`.leave-card`).

- Class CSS .team-calendar dan elemen pendukungnya tersimpan dan terdefinisi di leave.css.
- Filter tanggal dan daftar entri kalender cuti tertata rapi secara fleksibel responsif.

```css
.team-calendar {
  margin-top: 24px;
}

.team-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  margin-bottom: var(--space);
}

.team-calendar__filters {
  display: flex;
  gap: 12px;
  font-size: 0.875rem;
}

.team-calendar__filters label {
  display: flex;
  align-items: center;
  gap: 6px;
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
  gap: 8px;
}

.team-calendar__item {
  display: flex;
  justify-content: space-between;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.9375rem;
}

.team-calendar__name {
  font-weight: 600;
}

.team-calendar__dates {
  color: var(--color-ink-muted);
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan implementasi ListApprovedCalendar pada mock leavetest.Store

Menambahkan implementasi method `ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada struct `leavetest.Store` agar memenuhi kontrak interface `Store` baru di usecase service. Mengembalikan cuti dari map `s.Saved` yang berstatus `StatusApproved` ('APPROVED') dan bersinggungan dengan rentang `from` s.d. `to` (`r.StartDate <= to && r.EndDate >= from`), diurutkan berdasarkan `StartDate` secara ascending.

- Struct `leavetest.Store` mengimplementasikan method `ListApprovedCalendar`.
- Mengembalikan hanya permintaan cuti yang berstatus 'APPROVED' dan berada dalam rentang tanggal `from` dan `to`.
- Mengurutkan hasil berdasarkan tanggal mulai secara ascending.

```go
func (s *Store) ListApprovedCalendar(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

Uji usecase TeamCalendar untuk validasi tanggal dan pemfilteran cuti disetujui

Menambahkan fungsi pengujian unit `TestTeamCalendar(t *testing.T)` di `backend/internal/leave/application/service_test.go`. Uji memastikan: (1) pemanggilan dengan aktor yang tidak terdaftar menghasilkan `domain.ErrNotFound`, (2) format tanggal salah atau `to` sebelum `from` menghasilkan `ErrBadDate`, (3) permintaan cuti yang disetujui (APPROVED) berhasil diambil dan yang berstatus selain APPROVED diabaikan.

- Test `TestTeamCalendar` memverifikasi penolakan tanggal yang tidak valid dengan `ErrBadDate`.
- Test memastikan hanya cuti yang disetujui yang dikembalikan dalam rentang tanggal kalender.

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	r, _ := svc.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan"})
	_, _ = svc.Approve(ctx, "e-budi", r.ID)

	// Invalid dates
	if _, err := svc.TeamCalendar(ctx, "e-rina", "bad-date", "2026-11-20"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-20", "2026-11-10"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate on to < from, got %v", err)
	}

	// Success fetch
	list, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil || len(list) != 1 || list[0].Status != domain.StatusApproved {
		t.Fatalf("want 1 approved leave, got err=%v list=%+v", err, list)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Uji endpoint GET /calendar pada handler HTTP

Menambahkan test `TestTeamCalendarEndpoint(t *testing.T)` di `backend/internal/leave/adapter/http/handler_test.go`. Test memastikan pemanggilan `GET /calendar?from=2026-11-01&to=2026-11-30` dengan header `X-Actor-Id: e-rina` mengembalikan HTTP status 200 dengan payload JSON `{"data": [...]}` yang berisi daftar cuti disetujui, serta menguji respon error 422 saat parameter tanggal tidak valid.

- `GET /calendar?from=...&to=...` mengembalikan status 200 OK dan data array cuti disetujui.
- Bisa diakses oleh karyawan mana saja (e-dimas) untuk melihat cuti tim.

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Create & approve leave
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body = call(t, h, "GET", "/calendar?from=2026-11-01&to=2026-11-30", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("calendar status: %d %v", code, body)
	}
	data := body["data"].([]any)
	if len(data) != 1 {
		t.Fatalf("want 1 calendar entry, got %d", len(data))
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedCalendar

Uji method query ListApprovedCalendar pada Postgres Store

Menambahkan sub-pengujian di `TestCreateDecideAndTrace` atau fungsi baru `TestListApprovedCalendar` pada `backend/internal/leave/adapter/postgres/store_test.go`. Menguji bahwa `store.ListApprovedCalendar(ctx, from, to)` hanya membaca data permohonan berstatus 'APPROVED' dan mengabaikan status 'SUBMITTED' atau 'REJECTED' serta memverifikasi filter tanggal yang bersinggungan.

- Method `store.ListApprovedCalendar` mengembalikan list yang mencakup cuti yang disetujui dalam rentang tanggal.
- Permintaan yang berada di luar rentang tanggal tidak muncul dalam hasil query.

```go
	calFrom := time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC)
	calTo := time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)
	cal, err := store.ListApprovedCalendar(ctx, calFrom, calTo)
	if err != nil || len(cal) != 1 || cal[0].ID != created.ID {
		t.Fatalf("calendar: want 1 request %s, got %v %+v", created.ID, err, cal)
	}

	outOfRange, _ := store.ListApprovedCalendar(ctx, time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 12, 31, 0, 0, 0, 0, time.UTC))
	if len(outOfRange) != 0 {
		t.Fatalf("calendar out of range: want 0, got %d", len(outOfRange))
	}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · getTeamCalendar

Uji client getTeamCalendar pada api.test.ts

Menambahkan unit test untuk fungsi `getTeamCalendar(actorId, from, to)` di `frontend/lib/api.test.ts`. Memastikan pemanggilan fetch dilakukan ke path `/calendar?from=...&to=...`, metode HTTP GET, dan menyertakan header `X-Actor-Id`.

- `getTeamCalendar` memanggil URL dengan query parameter `from` dan `to` yang sesuai.
- Mengembalikan data array `LeaveRequest[]` dari field response JSON `data`.

```ts
  it("calls getTeamCalendar with date range and returns list", async () => {
    const mockData = [{ id: "r1", status: "APPROVED", employeeName: "Rina" }];
    const fetchMock = reply(200, { data: mockData });

    const res = await getTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

    expect(res).toEqual(mockData);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/calendar?from=2026-11-01&to=2026-11-30");
    expect(init.method).toBe("GET");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  });
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx · TeamCalendar

Buat unit test untuk komponen TeamCalendar

Membuat file test baru `frontend/features/leave/team-calendar.test.tsx` untuk menguji rendering komponen `TeamCalendar`. Menguji bahwa: (1) komponen memanggil `getTeamCalendar` dengan actorId dan rentang tanggal default bulan berjalan, (2) menampilkan daftar nama karyawan dan rentang tanggal cuti yang disetujui, (3) menampilkan pesan jika tidak ada cuti yang disetujui.

- Komponen `TeamCalendar` memuat dan menampilkan nama karyawan yang cutinya telah disetujui.
- Menampilkan pesan fallback ketika daftar cuti kosong.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leaves for the team", async () => {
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

    render(<TeamCalendar actorId="e-budi" />);

    expect(screen.getByRole("heading", { name: "Kalender Cuti Tim" })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Rina")).toBeInTheDocument();
    });
  });
});
```

## Risiko

- Apakah kalender tim memerlukan filter berdasarkan departemen/divisi tertentu, atau murni global untuk seluruh karyawan sesuai isi catatan NOTE-LV-019?
- Apakah batas rentang tanggal maksimum (misal: maksimal 1 tahun) perlu dibatasi pada query kalender tim untuk menghindari beban berlebih pada database jika klien meminta rentang tanggal yang terlalu panjang?
- Apakah kalender tim (LV-019) memiliki batasan jangka waktu query maksimum (misal: paling lama 1 tahun) agar tidak membebani performa database?
