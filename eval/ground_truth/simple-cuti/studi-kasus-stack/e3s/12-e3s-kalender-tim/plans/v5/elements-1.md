# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan file migrasi 000003_team_calendar_index.up.sql yang membuat indeks pada tabel leave_requests untuk kolom status dan rentang tanggal (start_date, end_date) dengan filter status = 'APPROVED'. Hal ini mendukung query kalender tim untuk menampilkan cuti yang disetujui per rentang tanggal secara efisien.

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_calendar terdaftar pada tabel leave_requests di PostgreSQL.

```sql
CREATE INDEX idx_leave_requests_calendar
ON leave_requests (start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Buat rollback migrasi indeks kalender tim

Menambahkan file migrasi 000003_team_calendar_index.down.sql yang menghapus indeks idx_leave_requests_calendar saat dilakukan rollback migrasi.

- Migrasi down berhasil menghapus indeks idx_leave_requests_calendar tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan metode ListApprovedInDateRange pada Store postgres

Menambahkan fungsi ListApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) ke dalam Store. Fungsi ini mengeksekusi query untuk mengambil semua data leave_requests dengan status 'APPROVED' yang rentang tanggalnya beririsan dengan periode [from, to] (r.start_date <= to AND r.end_date >= from), di-join dengan tabel employees untuk mendapatkan nama karyawan, diurutkan berdasarkan start_date.

- Metode ListApprovedInDateRange mengembalikan daftar permohonan cuti yang berstatus 'APPROVED' dalam rentang tanggal yang diminta.
- Permohonan cuti yang berstatus 'SUBMITTED' atau 'REJECTED' tidak ikut terambil.
- Nama karyawan (EmployeeName) terisi melalui hasil join dengan tabel employees.

```go
func (s Store) ListApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED'
	  AND r.start_date <= $2
	  AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("query approved leaves: %w", err)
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
			return nil, fmt.Errorf("scan approved leave: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Store

Perbarui interface Store dan tambahkan method TeamCalendar pada Service

Menambahkan metode `ListApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada interface Store di package application. Menambahkan metode `TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada struct `Service`. Metode ini memverifikasi aktor melalui `s.actor(ctx, actorID)`, memvalidasi dan mem-parsing parameter rentang tanggal `fromStr` dan `toStr` menggunakan format `time.DateOnly` (mengembalikan `ErrBadDate` jika parsing gagal atau `from` berada setelah `to`), lalu memanggil `s.Store.ListApprovedInDateRange(ctx, from, to)`.

- Interface Store di backend/internal/leave/application/service.go memuat ListApprovedInDateRange
- Pemanggilan TeamCalendar dengan format tanggal yang salah atau 'to' sebelum 'from' mengembalikan ErrBadDate
- Pemanggilan TeamCalendar dengan actor yang valid meneruskan query rentang tanggal ke Store dan mengembalikan daftar LeaveRequest dengan status APPROVED

```go
type Store interface {
	// existing methods...
	ListApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
}

// TeamCalendar implements LV-019 (Tandai di kalender tim).
func (s Service) TeamCalendar(ctx context.Context, actorID string, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil || to.Before(from) {
		return nil, ErrBadDate
	}
	return s.Store.ListApprovedInDateRange(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · teamCalendar

Tambahkan endpoint HTTP GET /team-calendar pada Handler

Menambahkan route `GET /team-calendar` ke routing handler dan mengaitkannya ke fungsi `h.teamCalendar(w http.ResponseWriter, r *http.Request)`. Fungsi ini mengambil query parameter `from` dan `to`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, dan menuliskan respons status 200 OK dalam format JSON `{"data": items}`. Jika terjadi kesalahan, panggil fungsi pembantu `fail(w, r, err)`.

- Permintaan GET /team-calendar?from=YYYY-MM-DD&to=YYYY-MM-DD dengan header actor valid mengembalikan 200 OK dengan daftar cuti berstatus APPROVED dalam field 'data'
- Permintaan dengan parameter tanggal yang tidak valid menghasilkan HTTP 400 sesuai mapping fail(w, r, ErrBadDate)

```go
// In Routes() registration:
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

Tambahkan fungsi client API getTeamCalendar

Menambahkan fungsi `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` pada modul `frontend/lib/api.ts` yang memanggil endpoint `GET /team-calendar?from=${from}&to=${to}` menggunakan wrapper helper `api<LeaveRequest[]>`.

- Fungsi getTeamCalendar memicu request HTTP GET ke /team-calendar dengan query param from dan to yang sesuai serta header actorId
- Mengembalikan Promise array LeaveRequest yang sudah disetujui

```ts
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [style] MODIFY frontend/features/leave/leave.css · .leave-calendar

Tambahkan aturan styling untuk komponen Kalender Tim

Menambahkan styling CSS untuk komponen kalender tim (`.leave-calendar`, `.leave-calendar__filter`, `.leave-calendar__item`, `.leave-calendar__dates`, dan `.leave-calendar__dates-inputs`) pada `frontend/features/leave/leave.css` agar konsisten dengan gaya kartu dan input formulir yang sudah ada di aplikasi.

- Kelas `.leave-calendar` dan turunannya terdefinisi di `leave.css`.
- Komponen kalender tim terformat rapi sesuai tema desain sistem (warna line, ink-muted, dan padding konsisten).

```css
.leave-calendar {
  display: grid;
  gap: var(--space);
}

.leave-calendar__filter {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
}

.leave-calendar__dates-inputs {
  display: flex;
  gap: 12px;
}

.leave-calendar__dates-inputs label {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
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
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
}

.leave-calendar__item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
```

## S8 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

Membuat komponen React `TeamCalendar` yang menerima prop `actorId: string` dan `reloadTrigger?: number`. Komponen ini memiliki state untuk filter tanggal `from` dan `to` (secara default rentang bulan berjalan atau 30 hari ke depan), memanggil API client `getTeamCalendar(actorId, from, to)`, serta menampilkan daftar cuti berstatus APPROVED untuk semua karyawan per rentang tanggal beserta nama karyawan, durasi hari, dan rentang tanggal.

- Komponen `TeamCalendar` memanggil `getTeamCalendar` dengan `actorId`, `from`, dan `to`.
- Menampilkan daftar cuti yang disetujui dengan nama karyawan, jumlah hari, dan tanggal.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui pada rentang yang dipilih.

```tsx
"use client";

import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  reloadTrigger?: number;
}

export function TeamCalendar({ actorId, reloadTrigger }: TeamCalendarProps) {
  const today = new Date().toISOString().slice(0, 10);
  const nextMonth = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(nextMonth);
  const [items, setItems] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to || to < from) return;
    getTeamCalendar(actorId, from, to)
      .then((data) => {
        setItems(data);
        setError(null);
      })
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to, reloadTrigger]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      <div className="leave-calendar__dates-inputs">
        <label>Dari <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label>Sampai <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {items.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada periode ini.</p>
      ) : (
        <ul className="leave-calendar__list">
          {items.map((r) => (
            <li key={r.id} className="leave-calendar__item">
              <strong>{r.employeeName}</strong> · {r.days} hari ({formatRange(r.startDate, r.endDate)})
              {r.reason && <span className="leave-muted">{r.reason}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan TeamCalendar ke dalam LeaveWorkspace

Mengimpor komponen `TeamCalendar` ke dalam `LeaveWorkspace` dan menampilkannya di bagian bawah grid atau di samping daftar cuti sehingga dapat dilihat oleh semua karyawan dan atasan. Selain itu, pemicu pembaruan (seperti counter atau trigger saat reload) diteruskan ke `TeamCalendar` agar data kalender diperbarui saat permintaan disetujui atau diajukan.

- Komponen `TeamCalendar` muncul di halaman `/cuti` saat aktor telah dipilih.
- Ketika manager menyetujui permintaan cuti (`onDecided` memicu `reload`), kalender tim otomatis melakukan refresh data.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam fungsi LeaveWorkspace:
const [calendarVersion, setCalendarVersion] = useState(0);

const reload = useCallback(() => {
  if (!actorId) return;
  setCalendarVersion((v) => v + 1);
  listLeaveRequests(actorId)
    .then((list) => {
      setRequests(list);
      setError(null);
    })
    .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
}, [actorId]);

// Pada return JSX:
// Di dalam <main className="leave-page"> setelah <div className="leave-grid">:
<div style={{ marginTop: "24px" }}>
  <TeamCalendar actorId={actor.id} reloadTrigger={calendarVersion} />
</div>
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · ListApprovedInDateRange

Implementasikan ListApprovedInDateRange pada test double leavetest.Store

Menambahkan metode ListApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada struct Store di package leavetest. Filter Saved requests yang berstatus StatusApproved ('APPROVED') dan memiliki rentang tanggal beririsan dengan [from, to] (r.StartDate <= to && r.EndDate >= from). Urutkan berdasarkan StartDate sebelum dikembalikan.

- leavetest.Store mengimplementasikan interface application.Store secara penuh termasuk ListApprovedInDateRange
- Hanya permintaan dengan status domain.StatusApproved yang beririsan dengan rentang tanggal yang dikembalikan
- Hasil terurut berdasarkan StartDate secara ascending

```go
func (s *Store) ListApprovedInDateRange(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

Tambahkan unit test untuk Service.TeamCalendar

Menambahkan unit test TestTeamCalendar pada package application. Uji skenario validasi: aktor tidak dikenal mengembalikan ErrNotFound, format tanggal salah atau to sebelum from mengembalikan ErrBadDate, dan permintaan yang valid mengembalikan data cuti APPROVED yang difilter dengan benar.

- Test gagal jika aktor tidak valid tidak menghasilkan domain.ErrNotFound
- Test gagal jika tanggal invalid atau to < from tidak menghasilkan ErrBadDate
- Test berhasil saat parameter valid diberikan

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Unknown actor
	if _, err := svc.TeamCalendar(ctx, "unknown", "2026-11-01", "2026-11-30"); !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound, got %v", err)
	}

	// Bad dates
	if _, err := svc.TeamCalendar(ctx, "e-rina", "bad-date", "2026-11-30"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for to before from, got %v", err)
	}

	// Success
	items, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(items) != 0 {
		t.Fatalf("want 0 items, got %d", len(items))
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarHandler

Tambahkan pengujian HTTP handler untuk GET /team-calendar

Menambahkan fungsi TestTeamCalendarHandler pada handler_test.go. Uji pemanggilan GET /api/v1/leave-requests/team-calendar atau /team-calendar (sesuai registrasi route handler) dengan query parameter from dan to, pastikan mengembalikan status 200 OK dengan format JSON {"data": [...]}. Pastikan pula input tanggal tidak valid mengembalikan status 422 Unprocessable Entity.

- call GET /team-calendar dengan from dan to yang valid dan actor valid mengembalikan HTTP 200 dengan properti data
- call GET /team-calendar dengan format tanggal salah mengembalikan HTTP 422

```go
func TestTeamCalendarHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "GET", "/team-calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("expected 200, got %d: %v", code, body)
	}
	if _, ok := body["data"]; !ok {
		t.Fatalf("expected data in body: %v", body)
	}

	badCode, _ := call(t, h, "GET", "/team-calendar?from=invalid&to=2026-11-30", "e-rina", "")
	if badCode != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 for bad date, got %d", badCode)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestListApprovedInDateRange

Tambahkan integration test untuk Store.ListApprovedInDateRange

Menambahkan pengujian TestListApprovedInDateRange di store_test.go menggunakan koneksi database pengujian (connect(t)). Simpan permohonan cuti baru, setujui (status APPROVED), simpan permohonan lain yang berstatus SUBMITTED atau REJECTED, lalu panggil ListApprovedInDateRange dengan rentang tanggal yang sesuai. Verifikasi bahwa hanya data yang berstatus APPROVED dan beririsan dengan tanggal yang dikembalikan.

- Fungsi mengembalikan hanya permohonan yang berstatus APPROVED dalam rentang tanggal
- EmployeeName terisi dengan benar melalui JOIN ke tabel employees
- Permohonan di luar rentang tanggal atau dengan status SUBMITTED/REJECTED tidak dimasukkan ke dalam hasil

```go
func TestListApprovedInDateRange(t *testing.T) {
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

	items, err := store.ListApprovedInDateRange(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(items) != 1 {
		t.Fatalf("expected 1 approved item, got %d (err: %v)", len(items), err)
	}
	if items[0].EmployeeName != "Rina" {
		t.Fatalf("expected employeeName Rina, got %s", items[0].EmployeeName)
	}
}
```

## S14 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test untuk komponen TeamCalendar

Membuat file tes unit frontend/features/leave/team-calendar.test.tsx menggunakan vitest dan react-testing-library. Mengetes rendering komponen TeamCalendar, pemanggilan API getTeamCalendar dengan parameter actorId, from, dan to, serta penampilan daftar cuti yang disetujui (nama karyawan dan durasi hari) atau pesan kosong bila tidak ada data.

- Komponen merender judul 'Kalender Tim' dan input tanggal
- Daftar cuti disetujui menampilkan nama karyawan dan rentang tanggal dengan benar
- Pesan kosong ditampilkan jika tidak ada data cuti yang disetujui
- Penanganan error API menampilkan pesan kesalahan yang ramah pengguna

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave entries from api", async () => {
    const mockData: api.LeaveRequest[] = [{
      id: "r1",
      employeeId: "e-rina",
      employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z",
      endDate: "2026-11-19T00:00:00Z",
      days: 3,
      reason: "Liburan",
      status: "APPROVED",
      createdAt: "2026-11-10T00:00:00Z"
    }];
    const spy = vi.spyOn(api, "getTeamCalendar").mockResolvedValue(mockData);
    render(<TeamCalendar actorId="e-budi" />);

    expect(await screen.findByText(/Rina/)).toBeInTheDocument();
    expect(spy).toHaveBeenCalledWith("e-budi", expect.any(String), expect.any(String));
  });

  it("shows empty message when no leaves are approved", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);
    expect(await screen.findByText("Tidak ada cuti yang disetujui pada periode ini.")).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah kalender tim memerlukan entitas penyimpanan terpisah (tabel tersendiri) atau cukup membaca leave_requests berstatus APPROVED yang sudah ada secara realtime?
- BPMN tidak menspesifikasikan batas maksimum rentang tanggal (from - to) yang dapat diminta oleh pengguna dalam satu query kalender tim, sehingga perlu diperjelas apakah perlu pembatasan periode maksimum (misalnya maksimal 1 tahun).
- Apakah semua karyawan berhak melihat alasan cuti (reason) milik karyawan lain di kalender tim, ataukah hanya nama dan tanggal cutinya saja?
- Apakah kalender tim memerlukan filter per departemen/divisi atau selalu menampilkan cuti seluruh karyawan perusahaan tanpa batasan organisasi?
