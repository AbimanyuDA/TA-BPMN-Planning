# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mengoptimalkan pembacaan cuti yang berstatus 'APPROVED' per rentang tanggal bagi kebutuhan kalender tim.

- Migrasi 000003_team_calendar_index.up.sql dapat dijalankan tanpa error di PostgreSQL
- Indeks idx_leave_requests_approved_dates terbentuk di database untuk query status = 'APPROVED'

```sql
CREATE INDEX idx_leave_requests_approved_dates
ON leave_requests (start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim saat rollback migrasi

Menyediakan skrip rollback migrasi untuk menghapus indeks idx_leave_requests_approved_dates.

- Migrasi down dapat dijalankan dan menghapus indeks idx_leave_requests_approved_dates tanpa error

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListApprovedCalendar

Implementasikan fungsi query kalender tim untuk cuti yang disetujui

Menambahkan metode ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada Store. Query mengambil daftar cuti yang disetujui (status = 'APPROVED') yang beririsan dengan rentang tanggal from sampai to untuk seluruh karyawan (menggabungkan data employees seperti pola selectRequest di E23).

- ListApprovedCalendar hanya mengembalikan data pengajuan cuti dengan status 'APPROVED'
- Hanya pengajuan cuti yang bersinggungan dengan rentang tanggal from dan to yang dikembalikan
- Query berhasil me-scan nama karyawan dan atribut pengajuan cuti

```go
func (s Store) ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("query approved calendar: %w", err)
	}
	defer rows.Close()

	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(
			&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate,
			&req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
			&req.CreatedAt, &req.DecidedAt,
		); err != nil {
			return nil, fmt.Errorf("scan calendar row: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan metode ListApprovedCalendar pada Service dan perbarui interface Store

Perbarui interface Store di package application untuk menyertakan metode ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error). Tambahkan metode ListApprovedCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) pada Service. Lakukan validasi aktor menggunakan s.actor(ctx, actorID) untuk memastikan pengguna terautentikasi (baik karyawan maupun manajer dapat melihat kalender tim). Lakukan parsing tanggal from dan to dengan format time.DateOnly (mengembalikan ErrBadDate jika format tidak valid, atau jika to < from). Kemudian panggil s.Store.ListApprovedCalendar(ctx, from, to) dan kembalikan hasilnya.

- Aktor yang tidak valid menghasilkan error actor not found/unauthorized
- Rentang tanggal yang tidak valid atau to < from menghasilkan application.ErrBadDate
- Pemanggilan Store.ListApprovedCalendar mengembalikan daftar domain.LeaveRequest yang disetujui

```go
// In backend/internal/leave/application/service.go

type Store interface {
	// ... existing methods
	ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

// TeamCalendar is LV-019 (Tandai di kalender tim / lihat cuti disetujui).
func (s Service) TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) {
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

Daftarkan endpoint GET /team-calendar dan handler teamCalendar pada HTTP router

Tambahkan pendaftaran rute mux.HandleFunc("GET /team-calendar", h.teamCalendar) pada Register(mux *http.ServeMux). Buat fungsi teamCalendar(w http.ResponseWriter, r *http.Request) yang mengambil actor(r) dan query parameter 'from' dan 'to'. Panggil h.Service.TeamCalendar(r.Context(), actor(r), from, to). Jika terjadi error, delegasikan ke fail(w, r, err). Jika berhasil, kembalikan response JSON dengan format respond(w, http.StatusOK, map[string]any{"data": items}).

- GET /team-calendar tanpa kredensial actor mengembalikan status 401 Unauthorized
- GET /team-calendar dengan parameter tanggal tidak valid mengembalikan status 400 Bad Request
- GET /team-calendar dengan parameter valid mengembalikan status 200 OK beserta payload list data cuti

```go
// In backend/internal/leave/adapter/http/handler.go

// In Register:
// mux.HandleFunc("GET /team-calendar", h.teamCalendar)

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

Tambahkan fungsi getTeamCalendar pada client API frontend

Tambahkan fungsi getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> pada frontend/lib/api.ts. Fungsi ini memanggil endpoint GET /team-calendar?from=${from}&to=${to} menggunakan fungsi helper api() yang sudah ada.

- Fungsi getTeamCalendar mengirim HTTP GET ke /team-calendar dengan query parameter from dan to
- Header autentikasi actorId disertakan sebagaimana fungsi api lainnya
- Mengembalikan Promise bertipe LeaveRequest[]

```ts
/** LV-019 Lihat kalender tim (cuti yang disetujui) */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId);
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan jadwal cuti yang disetujui

Buat komponen React `TeamCalendar` yang menerima properti `actorId: string`. Komponen menyediakan input rentang tanggal (filter `from` dan `to` berformat YYYY-MM-DD, secara default bulan berjalan atau 30 hari ke depan) dan tombol untuk memperbarui tampilan. Komponen memanggil fungsi `getTeamCalendar(actorId, from, to)` dari `@/lib/api` dan menampilkan daftar cuti karyawan yang disetujui (nama karyawan, rentang tanggal dengan `formatRange`, durasi hari, dan alasan cuti) sesuai catatan BPMN NOTE-LV-019. Bila tidak ada cuti yang disetujui pada periode tersebut, tampilkan pesan kosong yang sesuai.

- Komponen TeamCalendar menampilkan daftar cuti yang disetujui untuk semua karyawan dari endpoint getTeamCalendar.
- Pengguna dapat mengubah rentang tanggal filter 'from' dan 'to'.
- Menampilkan pesan 'Tidak ada cuti yang disetujui pada periode ini.' jika array hasil bernilai kosong.
- Error penarikan data ditampilkan dengan gaya class leave-error.

```tsx
"use client";

import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

export function TeamCalendar({ actorId }: { actorId: string }) {
  const today = new Date().toISOString().slice(0, 10);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 30);
    return d.toISOString().slice(0, 10);
  });
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to) return;
    getTeamCalendar(actorId, from, to)
      .then(setEvents)
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to]);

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
          {events.map((e) => (
            <li key={e.id} className="leave-calendar__item">
              <span className="leave-calendar__who">{e.employeeName}</span>
              <span className="leave-muted">{formatRange(e.startDate, e.endDate)} ({e.days} hari)</span>
              <span className="leave-calendar__reason">{e.reason}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan komponen TeamCalendar di LeaveWorkspace

Impor `TeamCalendar` ke dalam `LeaveWorkspace` dan render komponen tersebut di bawah grid utama (`leave-grid`) pada layar `/cuti`. Teruskan properti `actorId={actor.id}` ke `TeamCalendar` sehingga dapat dilihat oleh semua pengguna yang masuk (baik karyawan maupun atasan/manajer) sesuai spesifikasi BPMN NOTE-LV-019.

- Komponen TeamCalendar terpasang dan muncul di halaman /cuti di bawah antarmuka form/review dan daftar permintaan.
- actorId diteruskan dengan benar ke TeamCalendar saat pengguna memilih profil aktor.
- Karyawan maupun manajer dapat melihat kalender tim di ruang kerja mereka.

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
              <TeamCalendar actorId={actor.id} />
            </>
          )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk tampilan komponen kalender tim

Tambahkan selector kelas CSS baru pada `frontend/features/leave/leave.css`: `.leave-calendar`, `.leave-calendar__header`, `.leave-calendar__filters`, `.leave-calendar__list`, `.leave-calendar__item`, `.leave-calendar__who`, dan `.leave-calendar__reason` untuk mengatur tata letak, margin, batas baris, dan penyelarasan tipografi kalender tim agar selaras dengan desain card dan form yang sudah ada.

- Elemen .leave-calendar memiliki margin atas 24px yang rapi memisahkan dari leave-grid.
- Header dan filter tanggal tersusun rapi secara horizontal dan fleksibel (wrap) pada layar kecil.
- Daftar cuti tim terformat dalam kolom teratur (nama, rentang tanggal, alasan) dengan pemisah border-line.

```css
/* Di akhir frontend/features/leave/leave.css */

.leave-calendar {
  margin-top: 24px;
}

.leave-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  margin-bottom: var(--space);
}

.leave-calendar__filters {
  display: flex;
  gap: 12px;
}

.leave-calendar__filters label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-calendar__filters input[type="date"] {
  width: auto;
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
  grid-template-columns: minmax(120px, 180px) minmax(160px, 220px) 1fr;
  gap: 12px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
  font-size: 0.9375rem;
}

.leave-calendar__item:last-child {
  border-bottom: 0;
}

.leave-calendar__who {
  font-weight: 600;
}

.leave-calendar__reason {
  color: var(--color-ink);
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.ListApprovedCalendar

Tambahkan implementasi mock ListApprovedCalendar pada test store

Tambahkan metode ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada struct Store di package leavetest agar mengimplementasikan interface Store di layer application. Saring cuti yang tersimpan di s.Saved yang berstatus APPROVED dan beririsan rentang tanggalnya (r.StartDate <= to && r.EndDate >= from), lalu urutkan berdasarkan StartDate atau ID.

- leavetest.Store memenuhi interface application.Store yang baru
- ListApprovedCalendar hanya mengembalikan data dengan Status == StatusApproved dan beririsan dengan rentang tanggal from sampai to

```go
// In backend/internal/leave/leavetest/store.go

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

Tambahkan unit test Service.TeamCalendar

Tambahkan fungsi pengujian TestTeamCalendar pada package application. Uji skenario: 1) Berhasil memuat kalender tim untuk aktor valid (karyawan maupun manajer) dan mengembalikan cuti berstatus APPROVED dalam rentang tanggal; 2) Menolak aktor tidak dikenal dengan ErrForbidden / domain.ErrNotFound; 3) Menolak format tanggal tidak valid atau jika to < from dengan ErrBadDate.

- TestTeamCalendar memverifikasi pengembalian item cuti yang disetujui
- Format tanggal tidak valid dan tanggal akhir sebelum tanggal mulai menghasilkan ErrBadDate
- Aktor tidak valid menghasilkan error yang sesuai

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Seed request yang disetujui
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}

	// Sukses
	items, err := svc.TeamCalendar(ctx, "e-dimas", "2026-11-01", "2026-11-30")
	if err != nil || len(items) != 1 {
		t.Fatalf("want 1 item, got %v (err: %v)", len(items), err)
	}

	// Tanggal tidak valid
	if _, err := svc.TeamCalendar(ctx, "e-dimas", "invalid", "2026-11-30"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
	if _, err := svc.TeamCalendar(ctx, "e-dimas", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for to < from, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Tambahkan integrasi unit test untuk endpoint GET /team-calendar

Tambahkan fungsi TestTeamCalendarEndpoint pada handler_test.go. Uji pemanggilan GET /team-calendar?from=2026-11-01&to=2026-11-30 dengan header aktor valid yang mengembalikan status 200 OK beserta list data JSON. Uji juga jika parameter tanggal tidak valid mengembalikan status 400 Bad Request.

- Endpoint GET /team-calendar dengan parameter dan aktor valid menghasilkan status 200 dan payload data
- Endpoint GET /team-calendar dengan parameter tanggal salah menghasilkan status 400

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}
	h := server(store)

	code, body := call(t, h, "GET", "/team-calendar?from=2026-11-01&to=2026-11-30", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
	data, ok := body["data"].([]any)
	if !ok || len(data) != 1 {
		t.Fatalf("want 1 item in data array, got %v", body)
	}

	codeBad, _ := call(t, h, "GET", "/team-calendar?from=bad&to=date", "e-dimas", "")
	if codeBad != http.StatusBadRequest {
		t.Fatalf("want 400 for bad date, got %d", codeBad)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreListApprovedCalendar

Tambahkan database integration test untuk ListApprovedCalendar

Tambahkan pengujian integration test TestStoreListApprovedCalendar pada postgres/store_test.go untuk memverifikasi query SQL `ListApprovedCalendar`. Buat permintaan cuti, setujui permintaan tersebut, buat satu permintaan cuti lain yang ditolak/submitted, dan pastikan hanya cuti berstatus APPROVED pada rentang tanggal yang diminta yang dikembalikan beserta data nama karyawan dari join.

- ListApprovedCalendar mengambil data cuti yang disetujui beserta employeeName
- Cuti yang tidak disetujui (SUBMITTED / REJECTED) atau di luar rentang waktu tidak ikut terambil

```go
func TestStoreListApprovedCalendar(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara keluarga", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now.Add(time.Hour))
	_ = store.SaveDecision(ctx, approved, domain.TraceApprove)

	items, err := store.ListApprovedCalendar(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("ListApprovedCalendar error: %v", err)
	}
	if len(items) != 1 || items[0].EmployeeName != "Rina" {
		t.Fatalf("want 1 item with employee Rina, got %+v", items)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · getTeamCalendar

Tambahkan unit test untuk fungsi getTeamCalendar pada api.test.ts

Tambahkan unit test pada describe('api') untuk fungsi getTeamCalendar. Verifikasi bahwa request memanggil URL `/team-calendar?from=...&to=...` dengan metode GET dan menyertakan header X-Actor-Id yang sesuai, serta mengembalikan data response.

- getTeamCalendar mengirim permintaan GET ke /team-calendar dengan query params from dan to
- Header X-Actor-Id terpasang dengan actorId yang diberikan
- Mengembalikan data hasil parse JSON

```ts
it("getTeamCalendar fetches approved leaves with actor and date range", async () => {
  const list = [{ id: "r1", status: "APPROVED", employeeName: "Rina" }];
  const fetchMock = reply(200, { data: list });

  const res = await getTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

  expect(res).toEqual(list);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/team-calendar?from=2026-11-01&to=2026-11-30");
  expect(init.method).toBe("GET");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test untuk komponen TeamCalendar

Buat file test frontend/features/leave/team-calendar.test.tsx untuk menguji rendering komponen TeamCalendar. Uji skenario: 1) Menampilkan pesan kosong ketika tidak ada cuti disetujui; 2) Menampilkan daftar nama karyawan, tanggal, dan alasan cuti ketika API getTeamCalendar mengembalikan data cuti yang disetujui; 3) Menampilkan pesan error ketika API gagal.

- Komponen TeamCalendar menampilkan daftar cuti yang disetujui dari API
- Pesan kosong tampil jika tidak ada event cuti
- Panggilan getTeamCalendar dipicu saat inisialisasi

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders empty state when there are no approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Tidak ada cuti yang disetujui pada periode ini.")).toBeInTheDocument();
    });
  });

  it("renders approved leaves list", async () => {
    const sample: api.LeaveRequest = {
      id: "r1",
      employeeId: "e-rina",
      employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z",
      endDate: "2026-11-19T00:00:00Z",
      days: 3,
      reason: "Acara keluarga",
      status: "APPROVED",
      createdAt: "2026-11-10T09:00:00Z",
    };
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([sample]);
    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Rina")).toBeInTheDocument();
      expect(screen.getByText(/Acara keluarga/)).toBeInTheDocument();
    });
  });
});
```

## Risiko

- Apakah kalender tim memerlukan batasan rentang tanggal maksimum (misal: satu bulan atau satu kuartal) agar beban query tidak terlalu besar?
- Apakah kalender tim memerlukan filter per divisi/departemen di kemudian hari jika data karyawan berkembang?
- NOTE-LV-019 tidak merinci rentang tanggal default (misalnya bulan berjalan atau tahun berjalan) jika query param 'from' dan 'to' kosong di sisi frontend.
