# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mengoptimalkan pembacaan kalender tim yang menyaring status 'APPROVED' per rentang tanggal untuk seluruh karyawan.

- Migration up berjalan tanpa galat pada database postgres.
- Indeks idx_leave_requests_approved_dates terbentuk di tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_approved_dates ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim saat rollback

Menghapus indeks idx_leave_requests_approved_dates ketika migrasi 000003 di-rollback.

- Migration down berhasil dijalankan dan menghapus indeks idx_leave_requests_approved_dates tanpa galat.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedBetween

Tambahkan method ListApprovedBetween pada Store untuk kalender tim

Menambahkan fungsi ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada postgres.Store yang membaca data cuti berstatus 'APPROVED' di mana rentang cuti bersinggungan dengan rentang filter kalender.

- Method ListApprovedBetween mengembalikan daftar LeaveRequest dengan status APPROVED yang bersinggungan dengan tanggal from dan to.
- Method mengembalikan data kosong tanpa galat jika tidak ada cuti disetujui dalam rentang tanggal tersebut.

```go
func (s Store) ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("list team calendar: %w", err)
	}
	defer rows.Close()
	var list []domain.LeaveRequest
	for rows.Next() {
		req, err := scanRequest(rows)
		if err != nil {
			return nil, err
		}
		list = append(list, req)
	}
	return list, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Store

Perbarui interface Store dan tambahkan method TeamCalendar pada application.Service

Perbarui interface Store pada layer application dengan menambahkan kontrak ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error). Tambahkan method TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) pada Service yang memvalidasi otentikasi aktor (memastikan aktor terdaftar via s.actor), mem-parsing parameter tanggal ISO (YYYY-MM-DD), memastikan rentang tanggal valid (to >= from), dan memanggil Store.ListApprovedBetween.

- Interface Store memuat ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
- Service.TeamCalendar mengembalikan ErrBadDate bila format tanggal salah atau to sebelum from
- Service.TeamCalendar mengembalikan daftar cuti APPROVED dari Store bila parameter valid

```go
type Store interface {
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace domain.TraceEvent) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace domain.TraceEvent) error
	ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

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
	return s.Store.ListApprovedBetween(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · teamCalendar

Tambahkan endpoint HTTP GET /team-calendar pada handler

Daftarkan rute HTTP `GET /team-calendar` pada Handler (atau router) yang memanggil handler method `teamCalendar(w http.ResponseWriter, r *http.Request)`. Method ini mengambil query param `from` dan `to`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, dan mengembalikan JSON berformat `{"data": list}` dengan HTTP status 200 OK. Jika terjadi kesalahan validasi tanggal, kembalikan kesalahan via helper `fail(w, r, err)`.

- GET /team-calendar?from=YYYY-MM-DD&to=YYYY-MM-DD mengembalikan status HTTP 200 dan array JSON cuti berstatus APPROVED
- Request dengan parameter tanggal yang tidak valid menghasilkan respons error yang ditangani oleh fail(w, r, err)

```go
func (h Handler) Routes(mux *http.ServeMux) {
	mux.HandleFunc("GET /team-calendar", h.teamCalendar)
}

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	from := r.URL.Query().Get("from")
	to := r.URL.Query().Get("to")
	list, err := h.Service.TeamCalendar(r.Context(), actor(r), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · fetchTeamCalendar

Tambahkan fungsi fetchTeamCalendar pada API client TypeScript

Tambahkan fungsi `fetchTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` pada frontend/lib/api.ts yang memanggil endpoint `/team-calendar?from=${from}&to=${to}` menggunakan helper `api<LeaveRequest[]>` dengan method GET.

- Fungsi fetchTeamCalendar mengeksekusi request GET ke path /team-calendar dengan parameter query from dan to
- Kembalian Promise menghasilkan array of LeaveRequest

```ts
/** LV-019 Tandai di kalender tim */
export function fetchTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId, {
    method: "GET",
  });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

Buat komponen `TeamCalendar` yang menerima properti `{ actorId: string }`. Komponen ini memiliki kontrol filter rentang tanggal (default dari hari pertama bulan saat ini hingga hari terakhir bulan saat ini dalam format YYYY-MM-DD). Komponen memanggil `fetchTeamCalendar(actorId, from, to)` dari `@/lib/api` saat pertama kali dipasang atau ketika filter rentang tanggal berubah. Tampilkan daftar cuti karyawan yang disetujui dalam bentuk tabel atau daftar kalender tim, mencakup nama karyawan, rentang tanggal (menggunakan `formatRange`), jumlah hari cuti, serta badge status 'Disetujui'. Berikan pesan fallback jika belum ada cuti yang disetujui dalam rentang waktu yang dipilih, serta penanganan error pesan bila fetch gagal.

- Komponen TeamCalendar merender judul 'Kalender Tim' dan input filter rentang tanggal (dari dan sampai).
- Memanggil fetchTeamCalendar dengan parameter actorId, from, dan to.
- Menampilkan baris cuti yang disetujui untuk semua karyawan yang mencakup kolom nama karyawan, tanggal, hari, dan label status 'Disetujui'.
- Menampilkan teks 'Tidak ada cuti yang disetujui pada periode ini.' ketika data kosong.

```tsx
"use client";

import { useEffect, useState } from "react";
import { fetchTeamCalendar, type LeaveRequest } from "@/lib/api";
import { formatRange, STATUS_LABEL } from "./status";

interface TeamCalendarProps {
  actorId: string;
}

export function TeamCalendar({ actorId }: TeamCalendarProps) {
  const today = new Date();
  const firstDay = new Date(Date.UTC(today.getFullYear(), today.getMonth(), 1)).toISOString().slice(0, 10);
  const lastDay = new Date(Date.UTC(today.getFullYear(), today.getMonth() + 1, 0)).toISOString().slice(0, 10);

  const [from, setFrom] = useState(firstDay);
  const [to, setTo] = useState(lastDay);
  const [items, setItems] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to || to < from) return;
    fetchTeamCalendar(actorId, from, to)
      .then((data) => { setItems(data); setError(null); })
      .catch(() => setError("Gagal memuat kalender tim."));
  }, [actorId, from, to]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <div className="leave-calendar__header">
        <h2 id="team-calendar-title">Kalender Tim</h2>
        <div className="leave-calendar__filter">
          <label>Dari <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>Sampai <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {items.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada periode ini.</p>
      ) : (
        <div className="leave-table-wrap">
          <table className="leave-table">
            <thead><tr><th scope="col">Karyawan</th><th scope="col">Tanggal</th><th scope="col">Hari</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id}>
                  <td>{r.employeeName}</td>
                  <td>{formatRange(r.startDate, r.endDate)}</td>
                  <td>{r.days}</td>
                  <td><span className="leave-status leave-status--approved">{STATUS_LABEL.APPROVED}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Sertakan komponen TeamCalendar ke dalam LeaveWorkspace

Impor `TeamCalendar` dari `./team-calendar` dan letakkan di dalam `LeaveWorkspace` di bawah grid pengajuan/pemeriksaan (`.leave-grid`) agar dapat dilihat oleh semua pengguna (baik yang berperan sebagai karyawan maupun atasan/manager). Ketika persetujuan atau pengajuan berhasil di-submit (callback `reload`), `TeamCalendar` dapat di-trigger untuk me-refresh data atau menerima pembaruan state.

- TeamCalendar dirender pada LeaveWorkspace untuk semua peran aktor (karyawan maupun manajer).
- Kalender menampilkan data terbaru saat terjadi perubahan permintaan cuti atau pergantian aktor.

```tsx
import { TeamCalendar } from "./team-calendar";

// ... di dalam komponen LeaveWorkspace:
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
              <div className="leave-calendar-container">
                <TeamCalendar key={`${actor.id}-${requests.length}`} actorId={actor.id} />
              </div>
            </>
          )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style CSS untuk kalender tim

Tambahkan aturan CSS untuk `.leave-calendar-container`, `.leave-calendar`, `.leave-calendar__header`, dan `.leave-calendar__filter` pada file `frontend/features/leave/leave.css`. Atur tata letak header filter agar rapi berdampingan menggunakan Flexbox atau Grid, dan berikan margin atas pada `.leave-calendar-container` agar terpisah dengan jelas dari `.leave-grid`.

- Selector CSS .leave-calendar-container, .leave-calendar__header, dan .leave-calendar__filter terdefinisi di leave.css.
- Layout kalender tim tampil rapi dengan margin pemisah 32px di bawah grid pengajuan cuti.
- Input filter tanggal tampil berdampingan dan responsif.

```css
.leave-calendar-container {
  margin-top: 32px;
}

.leave-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  margin-bottom: 20px;
}

.leave-calendar__filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  font-size: 0.875rem;
}

.leave-calendar__filter label {
  display: flex;
  align-items: center;
  gap: 6px;
}

.leave-calendar__filter input[type="date"] {
  width: auto;
  padding: 4px 8px;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.ListApprovedBetween

Tambahkan method mock ListApprovedBetween pada test Store

Implementasikan method `ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada `leavetest.Store` agar memenuhi interface `application.Store` yang baru diubah. Method ini memfilter entri di `s.Saved` yang memiliki `Status == domain.StatusApproved` dan rentang cutinya bersinggungan dengan rentang `from` sampai `to` (`r.StartDate <= to` dan `r.EndDate >= from`), lalu mengurutkan hasilnya berdasarkan `StartDate` secara ascending.

- `leavetest.Store` mengimplementasikan interface `application.Store` secara lengkap
- `ListApprovedBetween` menyaring request berstatus APPROVED dalam rentang tanggal dan mengurutkannya berdasarkan `StartDate`

```go
func (s *Store) ListApprovedBetween(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

## S11 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedBetween

Uji query ListApprovedBetween pada integrasi postgres Store

Tambahkan fungsi test `TestListApprovedBetween(t *testing.T)` pada `store_test.go` untuk memverifikasi bahwa `store.ListApprovedBetween` hanya mengembalikan permintaan cuti yang berstatus 'APPROVED' dan berada/bersinggungan dalam rentang filter tanggal. Pastikan permintaan yang berstatus selain 'APPROVED' (misalnya SUBMITTED atau REJECTED) atau yang berada di luar rentang tanggal tidak dimasukkan ke dalam hasil query.

- `TestListApprovedBetween` berhasil mengeksekusi query dan mengembalikan cuti dengan status 'APPROVED'
- Cuti yang belum disetujui atau di luar rentang tanggal diabaikan

```go
func TestListApprovedBetween(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")
	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Liburan", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	app, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, app, domain.TraceApprove)
	from := time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC)
	to := time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)
	got, err := store.ListApprovedBetween(ctx, from, to)
	if err != nil || len(got) != 1 || got[0].ID != created.ID {
		t.Fatalf("want 1 approved request, got %v: %+v", err, got)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestTeamCalendar

Uji method TeamCalendar pada application.Service

Tambahkan unit test untuk `TeamCalendar` pada `backend/internal/leave/application/service_test.go`. Uji kasus sukses saat aktor terdaftar dan rentang tanggal valid (mengembalikan daftar permintaan cuti berstatus approved), kasus gagal ketika format tanggal tidak valid atau `to < from` (mengembalikan `ErrBadDate`), serta kasus gagal ketika aktor tidak ditemukan (mengembalikan `domain.ErrNotFound`).

- `TeamCalendar` mengembalikan data cuti approved ketika tanggal dan aktor valid
- `TeamCalendar` menolak tanggal terbalik atau format salah dengan `ErrBadDate`
- `TeamCalendar` menolak aktor yang tidak dikenal dengan `domain.ErrNotFound`

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}
	list, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil || len(list) != 1 {
		t.Fatalf("want 1 item, got %v (len %d)", err, len(list))
	}
	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Uji endpoint GET /team-calendar pada handler HTTP

Tambahkan unit test `TestTeamCalendarEndpoint(t *testing.T)` pada `backend/internal/leave/adapter/http/handler_test.go`. Uji pemanggilan `GET /team-calendar?from=2026-11-01&to=2026-11-30` dengan header aktor yang valid mengembalikan HTTP 200 OK dengan payload `{"data": [...]}`. Uji juga pemanggilan dengan rentang tanggal yang invalid mengembalikan error HTTP (misalnya 400 Bad Request atau 422 Unprocessable Entity).

- Request `GET /team-calendar` dengan parameter valid mengembalikan HTTP 200 dan daftar data cuti
- Request dengan rentang tanggal salah mengembalikan status error yang sesuai via `fail(w, r, err)`

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}
	h := server(store)
	code, body := call(t, h, "GET", "/team-calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
	data, ok := body["data"].([]any)
	if !ok || len(data) != 1 {
		t.Fatalf("want array of 1 item, got %v", body["data"])
	}
}
```

## S14 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test untuk komponen TeamCalendar

Buat pengujian komponen `TeamCalendar` menggunakan Vitest dan React Testing Library di file `frontend/features/leave/team-calendar.test.tsx`. Pengujian meliputi: pemanggilan `fetchTeamCalendar` saat komponen dirender dengan rentang tanggal default, penampilan daftar cuti yang disetujui (nama karyawan, durasi hari, badge status), serta penampilan pesan fallback saat tidak ada cuti yang disetujui.

- `fetchTeamCalendar` dipanggil saat komponen dimuat
- Daftar cuti yang disetujui ditampilkan pada tabel/daftar kalender
- Pesan fallback ditampilkan jika data kosong

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave items from fetchTeamCalendar", async () => {
    const mockData = [{
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
      days: 3, reason: "Acara", status: "APPROVED" as const, createdAt: "2026-11-10T00:00:00Z"
    }];
    const fetchSpy = vi.spyOn(api, "fetchTeamCalendar").mockResolvedValue(mockData);
    render(<TeamCalendar actorId="e-rina" />);
    expect(fetchSpy).toHaveBeenCalled();
    await waitFor(() => {
      expect(screen.getByText("Kalender Tim")).toBeInTheDocument();
      expect(screen.getByText("Rina")).toBeInTheDocument();
    });
  });

  it("shows empty state when no leave is approved", async () => {
    vi.spyOn(api, "fetchTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);
    await waitFor(() => {
      expect(screen.getByText("Tidak ada cuti yang disetujui pada periode ini.")).toBeInTheDocument();
    });
  });
});
```

## Risiko

- BPMN tidak menjelaskan apakah tampilan kalender tim memerlukan entitas/tabel khusus atau cukup dibaca langsung melalui agregasi status APPROVED dari tabel leave_requests.
- Apakah kalender tim mengizinkan filter divisi/departemen tertentu atau seluruh karyawan perusahaan secara global tanpa batas jumlah (pagination)?
- Berapa batas rentang tanggal maksimum (misal: maksimal 1 tahun) yang diperbolehkan dalam satu kali kueri kalender tim?
- Apakah kalender tim perlu mendukung navigasi visual berupa grid kalender bulanan per tanggal selain tampilan daftar/tabel data cuti yang disetujui?
- Apakah kalender tim memerlukan batasan rentang tanggal maksimal (misalnya maksimal 3 bulan atau 1 tahun) untuk menghindari query data approved dalam rentang yang terlalu lebar?
