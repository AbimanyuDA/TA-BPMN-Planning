# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mengoptimalkan pembacaan cuti yang telah disetujui (APPROVED) berdasarkan rentang tanggal kalender.

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_team_calendar terdaftar pada skema tabel leave_requests di PostgreSQL.

```sql
CREATE INDEX idx_leave_requests_team_calendar ON leave_requests (status, start_date, end_date);
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Buat rollback migrasi untuk indeks kalender tim

Menghapus indeks idx_leave_requests_team_calendar pada rollback migrasi.

- Migrasi 000003_team_calendar_index.down.sql berhasil mengeksekusi DROP INDEX tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_team_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedInRange

Tambahkan method query kalender tim pada Store Postgres

Menambahkan method ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada Store untuk membaca seluruh cuti yang berstatus 'APPROVED' yang bersinggungan dengan rentang tanggal yang diminta beserta data karyawan.

- Method ListApprovedInRange mengembalikan daftar permintaan cuti berstatus APPROVED dalam rentang tanggal yang ditentukan.
- Permintaan cuti berstatus SUBMITTED atau REJECTED tidak diikutsertakan.
- Error pembacaan database dikembalikan dengan konteks yang jelas.

```go
func (s Store) ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("query team calendar: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		req, err := scanRequest(rows)
		if err != nil {
			return nil, fmt.Errorf("scan calendar request: %w", err)
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Store

Perbarui interface Store dan tambahkan method TeamCalendar pada Service

Perbarui interface Store pada package application agar mendefinisikan method ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error). Tambahkan method TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) pada Service untuk mengecek keberadaan actor (semua karyawan/aktor yang valid berhak melihat kalender tim), memvalidasi format tanggal from dan to menggunakan time.DateOnly (mengembalikan ErrBadDate jika salah), dan memanggil Store.ListApprovedInRange.

- Store interface memiliki method ListApprovedInRange.
- Service.TeamCalendar mengembalikan domain.ErrBadDate jika query string from atau to bukan format tanggal yyyy-mm-dd yang valid atau to sebelum from.
- Service.TeamCalendar mengembalikan error jika actorID tidak terdaftar.
- Service.TeamCalendar mengembalikan data []domain.LeaveRequest yang berstatus APPROVED dari Store.

```go
type Store interface {
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace domain.TraceType) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace domain.TraceType) error
	Employee(ctx context.Context, id string) (domain.Employee, error)
	ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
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
	return s.Store.ListApprovedInRange(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint teamCalendar dan registrasikan route GET /team-calendar

Tambahkan method teamCalendar(w http.ResponseWriter, r *http.Request) pada Handler yang membaca query param 'from' dan 'to', memanggil Service.TeamCalendar(r.Context(), actor(r), from, to), dan mengembalikan response JSON {"data": reqs}. Daftarkan route GET /team-calendar pada method Routes/Register di Handler.

- Request GET /team-calendar?from=2026-05-01&to=2026-05-31 dengan header otentikasi yang valid merespons HTTP 200 dengan daftar cuti disetujui.
- Request GET /team-calendar dengan parameter tanggal yang tidak valid menghasilkan HTTP 400 sesuai pemetaan fail(w, r, ErrBadDate).

```go
func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	from := r.URL.Query().Get("from")
	to := r.URL.Query().Get("to")
	calendar, err := h.Service.TeamCalendar(r.Context(), actor(r), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": calendar})
}

// Pada registrasi router handler (misal RegisterRoutes / Routes):
// mux.HandleFunc("GET /team-calendar", h.teamCalendar)
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi client API getTeamCalendar

Tambahkan fungsi export getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> di frontend/lib/api.ts yang memanggil endpoint GET /team-calendar?from=${from}&to=${to}.

- getTeamCalendar mengirimkan HTTP GET ke /team-calendar dengan query params from dan to.
- Mengembalikan daftar LeaveRequest dari field data.

```ts
/** LV-019 Tandai di kalender tim - baca cuti yang disetujui */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang telah disetujui

Buat komponen TeamCalendar yang menerima props `actorId: string` dan opsional callback `refreshKey?: number`. Komponen menentukan rentang tanggal kalender (default misalnya awal bulan ini hingga akhir bulan depan atau rentang tanggal yang dipilih) dan memanggil API `getTeamCalendar(actorId, from, to)`. Tampilkan daftar atau tabel per tanggal yang berisi nama karyawan, rentang tanggal cuti, durasi hari cuti, dan alasan cuti. Tangani state loading dan error pemuatan kalender.

- Komponen merender judul 'Kalender Cuti Tim'
- Memanggil getTeamCalendar dengan actorId dan parameter tanggal yang valid
- Menampilkan daftar cuti karyawan yang berstatus disetujui
- Menampilkan pesan ketika tidak ada cuti yang disetujui dalam rentang tanggal

```tsx
"use client";

import { useEffect, useState } from "react";
import { getTeamCalendar, type LeaveRequest } from "@/lib/api";

interface TeamCalendarProps {
  actorId: string;
  refreshKey?: number;
}

export function TeamCalendar({ actorId, refreshKey }: TeamCalendarProps) {
  const [calendar, setCalendar] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Default rentang tanggal (30 hari sebelum hingga 60 hari mendatang)
  const now = new Date();
  const from = new Date(now.getFullYear(), now.getMonth(), 1).toISOString().slice(0, 10);
  const to = new Date(now.getFullYear(), now.getMonth() + 2, 0).toISOString().slice(0, 10);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    getTeamCalendar(actorId, from, to)
      .then((data) => {
        setCalendar(data);
        setError(null);
      })
      .catch(() => setError("Kalender tim tidak dapat dimuat."))
      .finally(() => setLoading(false));
  }, [actorId, from, to, refreshKey]);

  return (
    <section className="leave-card leave-team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {loading && <p className="leave-muted">Memuat kalender...</p>}
      {error && <p className="leave-error">{error}</p>}
      {!loading && calendar.length === 0 ? (
        <p className="leave-muted">Tidak ada jadwal cuti yang disetujui pada periode ini.</p>
      ) : (
        <ul className="team-calendar-list">
          {calendar.map((item) => (
            <li key={item.id} className="team-calendar-item">
              <strong>{item.employeeName}</strong>
              <span className="leave-muted">{item.startDate} s/d {item.endDate} ({item.days} hari)</span>
              <p>{item.reason}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan TeamCalendar ke dalam LeaveWorkspace

Impor TeamCalendar dari `./team-calendar` dan pasang komponen tersebut di dalam layout LeaveWorkspace di bawah grid pengajuan/daftar permintaan agar dapat diakses oleh semua karyawan dan atasan. Kirimkan actorId dan state pemicu reload sehingga kalender otomatis diperbarui saat permintaan disetujui atau diajukan.

- Komponen TeamCalendar terpasang dan muncul di LeaveWorkspace saat actor dipilih
- Muncul untuk pengguna berstatus karyawan maupun atasan
- Menerima pembaruan ketika cuti disetujui atau diajukan

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return komponen LeaveWorkspace:
  return (
    <main className="leave-page">
      {/* ... header dan error ... */}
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
          <div className="leave-calendar-section">
            <TeamCalendar actorId={actor.id} />
          </div>
        </>
      )}
    </main>
  );
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS pendukung tampilan kalender tim

Tambahkan selector styling `.leave-calendar-section`, `.leave-team-calendar`, `.team-calendar-list`, dan `.team-calendar-item` pada `leave.css` agar tampilan kalender konsisten dengan kartu dan font pada workspace cuti.

- Kelas `.leave-calendar-section` memberikan jarak atas margin yang proporsional
- Elemen list item di dalam `.team-calendar-list` memiliki pembatas garis antar item

```css
.leave-calendar-section {
  margin-top: 32px;
}

.leave-team-calendar {
  display: grid;
  gap: 16px;
}

.team-calendar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar-item {
  display: grid;
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
}

.team-calendar-item:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.team-calendar-item p {
  margin: 0;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · ListApprovedInRange

Tambahkan implementasi ListApprovedInRange pada in-memory leavetest.Store

Implementasikan method ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada `*leavetest.Store` agar memenuhi interface `application.Store`. Method menyaring `s.Saved` untuk item dengan status APPROVED yang bersinggungan dengan rentang `from` dan `to` (r.StartDate <= to && r.EndDate >= from), diurutkan berdasarkan `r.StartDate` menaik.

- `*leavetest.Store` mengimplementasikan method `ListApprovedInRange` dan memenuhi interface `application.Store`.
- Mengembalikan hanya permintaan cuti berstatus APPROVED dalam rentang tanggal yang diminta.

```go
func (s *Store) ListApprovedInRange(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

Tambahkan unit test TeamCalendar pada application service test

Tambahkan fungsi test `TestTeamCalendar(t *testing.T)` dan `TestTeamCalendarValidation(t *testing.T)` pada `service_test.go`. Uji bahwa `TeamCalendar` memvalidasi tanggal (format YYYY-MM-DD dan to >= from menghasilkan ErrBadDate jika salah), memvalidasi keberadaan actor, dan mengembalikan data cuti approved yang tersimpan dalam rentang tersebut.

- `go test ./backend/internal/leave/application` lolos pengujian.
- TeamCalendar mengembalikan hanya cuti berstatus APPROVED.
- Format tanggal salah atau tanggal to < from mengembalikan ErrBadDate.

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	start := time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC)
	end := time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved, StartDate: start, EndDate: end}
	store.Saved["r2"] = domain.LeaveRequest{ID: "r2", EmployeeID: "e-dimas", Status: domain.StatusSubmitted, StartDate: start, EndDate: end}

	got, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(got) != 1 || got[0].ID != "r1" {
		t.Fatalf("want [r1], got %+v", got)
	}

	_, err = svc.TeamCalendar(ctx, "e-rina", "invalid", "2026-11-30")
	if !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Tambahkan unit test HTTP handler untuk GET /team-calendar

Tambahkan test function `TestTeamCalendarEndpoint(t *testing.T)` pada `handler_test.go` untuk menguji route `GET /team-calendar`. Verifikasi pemanggilan dengan query parameter `from` dan `to` mengembalikan status 200 beserta JSON payload `{"data": [...]}`, dan pengujian dengan format tanggal tidak valid mengembalikan status 400/422.

- `go test ./backend/internal/leave/adapter/http` lolos pengujian.
- Request GET /team-calendar menghasilkan status 200 OK dengan field `data` berisi daftar cuti approved.

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC),
	}

	code, body := call(t, h, "GET", "/team-calendar?from=2026-11-01&to=2026-11-30", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("teamCalendar: status %d %v", code, body)
	}
	items, ok := body["data"].([]any)
	if !ok || len(items) != 1 {
		t.Fatalf("expected 1 item, got %+v", body)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedInRange

Tambahkan test integrasi Store Postgres untuk ListApprovedInRange

Tambahkan pengujian `TestListApprovedInRange(t *testing.T)` pada `store_test.go` untuk memverifikasi query database Postgres `ListApprovedInRange` mengembalikan cuti berstatus APPROVED yang bersinggungan dengan rentang tanggal dan mengabaikan cuti yang ditolak/masih diajukan.

- `ListApprovedInRange` berhasil memuat baris dengan status APPROVED yang bersinggungan rentang tanggal dari database Postgres.
- Semua relasi nama karyawan terisi dengan benar pada entitas LeaveRequest.

```go
func TestListApprovedInRange(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Cuti", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	decided, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, decided, domain.TraceApprove)

	list, err := store.ListApprovedInRange(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(list) != 1 {
		t.Fatalf("want 1 item, got %d (err: %v)", len(list), err)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · getTeamCalendar

Tambahkan unit test untuk fungsi getTeamCalendar pada api.test.ts

Tambahkan unit test di `frontend/lib/api.test.ts` untuk memverifikasi pemanggilan `getTeamCalendar(actorId, from, to)`. Pastikan parameter query string `from` dan `to` dikirimkan secara benar ke URL `/team-calendar?from=...&to=...` dan header `X-Actor-Id` disertakan.

- Test `getTeamCalendar` di `frontend/lib/api.test.ts` berjalan sukses.
- Header `X-Actor-Id` dan query string url `from` & `to` terverifikasi sesuai.

```typescript
  it("calls GET /team-calendar with date range and actor", async () => {
    const mockData = [{ id: "r1", status: "APPROVED", startDate: "2026-11-17", endDate: "2026-11-19" }];
    const fetchMock = reply(200, { data: mockData });

    const res = await getTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

    expect(res).toEqual(mockData);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/team-calendar?from=2026-11-01&to=2026-11-30");
    expect(init.method).toBe("GET");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  });
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test untuk komponen TeamCalendar

Buat file test `frontend/features/leave/team-calendar.test.tsx` untuk menguji rendering komponen `TeamCalendar`. Uji bahwa data cuti tim yang disetujui ditampilkan (nama karyawan, tanggal, durasi hari), serta periksa penanganan kondisi kosong (empty state) dan pesan error bila API gagal.

- Komponen TeamCalendar berhasil dirender dan menampilkan data jadwal cuti yang diterima dari API.
- Menampilkan pesan 'Tidak ada jadwal cuti yang disetujui pada periode ini.' ketika data kosong.
- Test lulus saat dieksekusi dengan vitest.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave requests", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      {
        id: "r1",
        employeeId: "e-rina",
        employeeName: "Rina",
        startDate: "2026-11-17",
        endDate: "2026-11-19",
        days: 3,
        reason: "Acara keluarga",
        status: "APPROVED",
        createdAt: "2026-11-10T09:00:00Z",
      },
    ]);

    render(<TeamCalendar actorId="e-budi" />);

    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText(/3 hari/)).toBeInTheDocument();
  });

  it("shows empty message when no approved requests exist", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);
    expect(await screen.findByText("Tidak ada jadwal cuti yang disetujui pada periode ini.")).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah kalender tim memerlukan entitas/tabel event kalender tersendiri atau cukup melakukan proyeksi langsung secara realtime dari tabel leave_requests berstatus APPROVED?
- BPMN tidak mendefinisikan batasan maksimal rentang tanggal kalender tim yang dapat diambil sekaligus (misalnya dibatasi maksimal 1 tahun atau 3 bulan).
- Apakah kalender tim memerlukan filter interaktif berdasarkan departemen/divisi atau cukup menampilkan seluruh cuti approved untuk semua karyawan seperti yang tertulis di catatan LV-019?
