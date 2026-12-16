# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks komposit pada tabel leave_requests untuk mengoptimalkan pembacaan kalender tim (status APPROVED beserta rentang start_date dan end_date). Karena data cuti disetujui sudah tersimpan di leave_requests dengan status 'APPROVED', penandaan kalender tim LV-019 dilayani dengan query rentang tanggal yang cepat.

- Migrasi 000003_team_calendar_index.up.sql dapat dijalankan tanpa error di PostgreSQL
- Indeks idx_leave_requests_approved_dates terbentuk di database

```sql
CREATE INDEX idx_leave_requests_approved_dates ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim saat rollback migrasi

Menghapus indeks idx_leave_requests_approved_dates jika migrasi 000003 di-rollback.

- Migrasi 000003_team_calendar_index.down.sql berhasil mengeksekusi DROP INDEX tanpa error

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · FindApprovedByDateRange

Tambahkan method FindApprovedByDateRange pada Store untuk kalender tim

Menambahkan method FindApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada postgres.Store yang mengeksekusi kueri leave_requests berstatus APPROVED yang beririsan dengan rentang waktu [from, to], bergabung dengan tabel employees untuk mendapatkan nama pemohon (NOTE-LV-019).

- Method FindApprovedByDateRange mengembalikan daftar cuti berstatus 'APPROVED' yang beririsan dengan rentang tanggal yang diminta
- Cuti yang ditolak ('REJECTED') atau belum diputuskan ('SUBMITTED') tidak ikut termuat

```go
func (s Store) FindApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("find approved leaves: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(
			&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days,
			&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt,
		); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method TeamCalendar dan Store interface FindApprovedByDateRange pada usecase

Perbarui interface Store pada package application dengan method `FindApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` sesuai implementasi store db. Tambahkan method `TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada `Service` untuk mendukung LV-019 (NOTE-LV-019: Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan). Method memvalidasi keberadaan actor melalui `s.actor(ctx, actorID)`, mem-parsing parameter `from` dan `to` (format time.DateOnly, mengembalikan `ErrBadDate` jika format salah atau jika `to` sebelum `from`), lalu memanggil `s.Store.FindApprovedByDateRange`.

- Memanggil s.actor() untuk memastikan actorID valid dan terdaftar.
- Mengembalikan ErrBadDate jika parameter from atau to gagal di-parse sebagai YYYY-MM-DD atau to < from.
- Mengembalikan daftar []domain.LeaveRequest dengan status APPROVED dari Store.FindApprovedByDateRange.

```go
type Store interface {
	// ... existing methods ...
	FindApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

// TeamCalendar is LV-019 (Tandai di kalender tim / lihat cuti disetujui per tanggal).
func (s Service) TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil || to.Before(from) {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedByDateRange(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route GET /calendar dan handler teamCalendar pada HTTP Handler

Tambahkan route `mux.HandleFunc("GET /calendar", h.teamCalendar)` pada `Handler.Register`. Buat method `teamCalendar(w http.ResponseWriter, r *http.Request)` yang mengambil query parameter `from` dan `to` (default rentang bulan berjalan jika kosong atau validasi date), memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, menangani error dengan `fail(w, r, err)`, dan mengembalikan response JSON `{"data": list}` dengan status 200 OK.

- GET /calendar memanggil h.Service.TeamCalendar dengan actorID dari header.
- Mengembalikan 200 OK dengan payload {"data": [...]} ketika parameter valid.
- Mengembalikan HTTP 400 Bad Request jika format tanggal tidak valid via fail().

```go
// In Register(mux *http.ServeMux):
mux.HandleFunc("GET /calendar", h.teamCalendar)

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

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi getTeamCalendar pada client API frontend

Tambahkan fungsi client `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` di `frontend/lib/api.ts`. Fungsi ini melakukan pemanggilan GET ke `/calendar?from=${from}&to=${to}` dengan header aktor yang sesuai dan mengembalikan daftar `LeaveRequest[]`.

- Fungsi getTeamCalendar memanggil endpoint GET /calendar dengan query string from dan to.
- Mengembalikan Promise bertipe LeaveRequest[].

```ts
/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui per tanggal */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui per tanggal

Buat komponen React `TeamCalendar` yang menerima properti `actorId: string` dan opsional trigger reload/timestamp. Komponen ini memilih rentang tanggal default (misalnya bulan berjalan atau 30 hari ke depan) dengan kontrol input tanggal 'from' dan 'to', lalu memanggil fungsi API `getTeamCalendar(actorId, from, to)` untuk menampilkan daftar karyawan yang sedang cuti beserta rentang tanggal cuti yang telah disetujui (NOTE-LV-019). Tampilkan status loading, penanganan error, serta pesan kosong jika tidak ada cuti yang disetujui dalam rentang tanggal yang dipilih.

- Komponen TeamCalendar merender heading 'Kalender Tim'.
- Memanggil getTeamCalendar dengan parameter actorId, from, dan to sesuai input tanggal.
- Menampilkan nama karyawan, rentang tanggal yang diformat dengan formatRange, dan jumlah hari cuti yang disetujui.
- Menampilkan pesan fallback ketika daftar kosong atau saat pemanggilan API gagal.

```tsx
"use client";

import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

export function TeamCalendar({ actorId, refreshKey }: { actorId: string; refreshKey?: number }) {
  const now = new Date();
  const firstDay = new Date(Date.UTC(now.getFullYear(), now.getMonth(), 1)).toISOString().slice(0, 10);
  const lastDay = new Date(Date.UTC(now.getFullYear(), now.getMonth() + 2, 0)).toISOString().slice(0, 10);

  const [from, setFrom] = useState(firstDay);
  const [to, setTo] = useState(lastDay);
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to || to < from) return;
    getTeamCalendar(actorId, from, to)
      .then((data) => { setLeaves(data); setError(null); })
      .catch(() => setError("Gagal memuat kalender tim."));
  }, [actorId, from, to, refreshKey]);

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <div className="leave-calendar-header">
        <h2 id="team-calendar-title">Kalender Tim</h2>
        <div className="leave-calendar-filters">
          <label>Dari: <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>Sampai: <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {leaves.length === 0 ? (
        <p className="leave-muted">Tidak ada jadwal cuti disetujui pada periode ini.</p>
      ) : (
        <ul className="leave-calendar-list">
          {leaves.map((item) => (
            <li key={item.id} className="leave-calendar-item">
              <span className="leave-calendar-item__who">{item.employeeName}</span>
              <span className="leave-calendar-item__range">{formatRange(item.startDate, item.endDate)} ({item.days} hari)</span>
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

Impor komponen `TeamCalendar` ke dalam `leave-workspace.tsx`. Tambahkan state reload tracker (counter atau refreshKey) yang bertambah setiap kali `reload()` dipanggil (ketika pengajuan berhasil dibuat atau atasan mengambil keputusan persetujuan/penolakan). Pasang `<TeamCalendar actorId={actor.id} refreshKey={refreshKey} />` di bawah layout grid utama workspace sehingga dapat dilihat oleh semua karyawan dan manajer.

- Komponen TeamCalendar dirender baik untuk role employee maupun manager.
- Ketika permintaan cuti disetujui oleh atasan (melalui onDecided), refreshKey terpicu dan kalender tim memperbarui datanya secara reaktif.

```tsx
import { TeamCalendar } from "./team-calendar";

export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState("");
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  // ...
  const reload = useCallback(() => {
    if (!actorId) return;
    listLeaveRequests(actorId)
      .then((list) => {
        setRequests(list);
        setError(null);
        setRefreshKey((k) => k + 1);
      })
      .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
  }, [actorId]);
  // ...
  return (
    <main className="leave-page">
      {/* ... header and error ... */}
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
            <TeamCalendar actorId={actor.id} refreshKey={refreshKey} />
          </div>
        </>
      )}
    </main>
  );
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk komponen TeamCalendar pada leave.css

Tambahkan kelas styling CSS untuk mendukung elemen kalender tim: `.leave-calendar-section`, `.leave-calendar-header`, `.leave-calendar-filters`, `.leave-calendar-list`, `.leave-calendar-item`, `.leave-calendar-item__who`, dan `.leave-calendar-item__range`. Pastikan tata letak responsif, serasi dengan desain kartu `.leave-card` yang ada.

- Komponen TeamCalendar memiliki margin pemisah dari grid atas melalui .leave-calendar-section.
- Header dan filter tanggal tersusun rapi berdampingan dan membungkus dengan flex-wrap pada layar sempit.
- Item daftar kalender menampilkan nama pemohon dan rentang tanggal dengan kontras dan padding yang sesuai.

```css
.leave-calendar-section {
  margin-top: 24px;
}

.leave-calendar-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.leave-calendar-filters {
  display: flex;
  gap: 12px;
  align-items: center;
}

.leave-calendar-filters label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-calendar-filters input[type="date"] {
  width: auto;
  padding: 4px 8px;
}

.leave-calendar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}

.leave-calendar-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  border: 1px solid var(--color-line);
}

.leave-calendar-item__who {
  font-weight: 600;
  color: var(--color-ink);
}

.leave-calendar-item__range {
  color: var(--color-ink-muted);
  font-size: 0.875rem;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · FindApprovedByDateRange

Implementasikan FindApprovedByDateRange pada test double leavetest.Store

Tambahkan method FindApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada struct Store di package leavetest. Method ini memfilter data cuti di `s.Saved` yang berstatus `domain.StatusApproved` dan tanggalnya beririsan dengan rentang [from, to] (r.StartDate <= to && r.EndDate >= from), lalu mengembalikan hasilnya terurut berdasarkan start_date.

- Store leavetest memenuhi interface application.Store termasuk FindApprovedByDateRange.
- Hanya permintaan dengan status domain.StatusApproved dan rentang tanggal beririsan dengan [from, to] yang dikembalikan.

```go
func (s *Store) FindApprovedByDateRange(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

## S11 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestFindApprovedByDateRange

Uji FindApprovedByDateRange pada postgres.Store

Tambahkan fungsi test TestFindApprovedByDateRange pada store_test.go. Buat data pengajuan cuti yang disetujui (APPROVED), ditolak (REJECTED), dan menunggu (SUBMITTED) dengan tanggal yang beririsan maupun tidak beririsan dengan rentang filter. Panggil FindApprovedByDateRange dan verifikasi bahwa hanya pengajuan APPROVED dalam irisan rentang tanggal yang dikembalikan dengan nama pemohon yang terisi.

- TestFindApprovedByDateRange lolos ketika dijalankan dengan TEST_DATABASE_URL.
- Kueri mengembalikan data cuti APPROVED dan memuat EmployeeName pemohon.

```go
func TestFindApprovedByDateRange(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Liburan", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, approved, domain.TraceApprove)

	list, err := store.FindApprovedByDateRange(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(list) != 1 || list[0].EmployeeName != "Rina" {
		t.Fatalf("find approved: err=%v list=%+v", err, list)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestTeamCalendar

Uji validasi dan pengambilan kalender tim pada application.Service

Tambahkan pengujian untuk method TeamCalendar pada service_test.go: memverifikasi bahwa actor yang tidak valid menolak dengan ErrNotFound, format tanggal salah atau rentang tanggal terbalik (to < from) menghasilkan ErrBadDate, serta pemanggilan valid mengembalikan daftar cuti yang disetujui dari Store.

- Aktor tak terdaftar menghasilkan domain.ErrNotFound.
- Tanggal tidak valid atau 'to' sebelum 'from' menghasilkan ErrBadDate.
- Parameter valid memanggil Store.FindApprovedByDateRange tanpa error.

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	_, err := svc.TeamCalendar(ctx, "e-unknown", "2026-11-01", "2026-11-30")
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound, got %v", err)
	}

	_, err = svc.TeamCalendar(ctx, "e-rina", "bad-date", "2026-11-30")
	if !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for invalid format, got %v", err)
	}

	_, err = svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01")
	if !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for reversed range, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Uji endpoint GET /calendar pada HTTP handler

Tambahkan test function TestTeamCalendarEndpoint pada handler_test.go. Uji request GET /calendar tanpa aktor (401), dengan parameter tanggal tidak valid (400 atau 422), dan dengan query parameter valid ?from=2026-11-01&to=2026-11-30 yang mengembalikan status 200 OK beserta envelope JSON { "data": [...] }.

- GET /calendar tanpa header aktor mengembalikan status 401 Unauthorized.
- GET /calendar dengan aktor terdaftar dan parameter valid mengembalikan status 200 OK dengan field data.

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, _ := call(t, h, "GET", "/calendar?from=2026-11-01&to=2026-11-30", "", "")
	if code != http.StatusUnauthorized {
		t.Fatalf("no actor: want 401, got %d", code)
	}

	code, body := call(t, h, "GET", "/calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: want 200, got %d %v", code, body)
	}
	if _, ok := body["data"]; !ok {
		t.Fatalf("calendar: missing data field in %v", body)
	}
}
```

## S14 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Uji rendering dan interaksi komponen TeamCalendar

Buat unit test komponen TeamCalendar menggunakan Vitest dan React Testing Library. Verifikasi bahwa getTeamCalendar dipanggil saat komponen dimuat, pesan kosong ditampilkan jika tidak ada cuti yang disetujui, entri cuti disetujui ditampilkan bersama nama karyawan dan rentang tanggal jika data tersedia, serta penanganan error tampil jika panggilan API gagal.

- Komponen TeamCalendar berhasil merender item cuti dengan nama karyawan yang sesuai.
- Menampilkan pesan 'Tidak ada jadwal cuti disetujui pada periode ini.' ketika daftar kosong.
- getTeamCalendar dipanggil dengan actorId dan parameter tanggal.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leaves for team members", async () => {
    const leaves: api.LeaveRequest[] = [{
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
      days: 3, reason: "Acara", status: "APPROVED", createdAt: "2026-11-10T09:00:00Z",
    }];
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue(leaves);

    render(<TeamCalendar actorId="e-dimas" />);
    await waitFor(() => expect(screen.getByText("Rina")).toBeInTheDocument());
  });

  it("shows empty message when no leaves are found", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-dimas" />);
    await waitFor(() => expect(screen.getByText("Tidak ada jadwal cuti disetujui pada periode ini.")).toBeInTheDocument());
  });
});
```

## Risiko

- BPMN tidak mendefinisikan apakah kalender tim memerlukan entitas/tabel data terpisah ataukah cukup membaca entitas leave_requests yang berstatus APPROVED.
- NOTE-LV-019 tidak menspesifikasikan batasan maksimal rentang tanggal untuk query kalender tim, sehingga rentang yang terlalu lebar berpotensi membebani performa query jika tidak dibatasi.
- Apakah kalender tim perlu membatasi rentang pencarian maksimal (misal tidak boleh lebih dari 1 tahun) atau default-nya murni ditentukan oleh frontend?
- Apakah kalender tim perlu membatasi rentang pencarian maksimum (misalnya maksimal 90 hari atau 1 tahun) agar tidak membebani basis data jika parameter 'from' dan 'to' terpaut sangat jauh?
