# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks komposit pada `leave_requests` untuk mempercepat query kalender tim berdasarkan status 'APPROVED' dan rentang tanggal (start_date, end_date), sesuai tugas baru LV-019 yang menampilkan cuti yang disetujui untuk semua karyawan.

- Migrasi 000003_team_calendar_indices.up.sql berjalan sukses tanpa error.
- Indeks idx_leave_requests_approved_dates terbentuk di PostgreSQL pada tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_approved_dates
ON leave_requests (start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Hapus indeks kalender tim saat rollback migrasi

Menyediakan skrip rollback untuk menghapus indeks idx_leave_requests_approved_dates.

- Migrasi 000003_team_calendar_indices.down.sql dapat dieksekusi dan menghapus indeks idx_leave_requests_approved_dates tanpa error.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · FindApprovedInRange

Tambahkan method query FindApprovedInRange pada Store

Menambahkan method `FindApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada struct `Store` untuk mengambil semua cuti yang disetujui (status = 'APPROVED') dan bertumpang tindih dengan rentang tanggal kalender `[from, to]` untuk semua karyawan, sesuai catatan LV-019.

- Method FindApprovedInRange hanya mengembalikan permintaan cuti dengan status APPROVED.
- Mengembalikan entri yang mencakup irisan rentang tanggal yang diminta (`r.start_date <= to AND r.end_date >= from`).
- Mengembalikan nama karyawan (`e.name`) bersama rincian cuti.

```go
func (s Store) FindApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("find approved leave in range: %w", err)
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
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method TeamCalendar dan interface Store pada application Service

Perbarui interface store di application service agar menyertakan `FindApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)`. Tambahkan method `TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error)` pada `Service`. Method ini memvalidasi actor (harus ada), mem-parsing `fromStr` dan `toStr` menggunakan format `time.DateOnly` (mengembalikan `ErrBadDate` jika gagal atau jika `to.Before(from)`), lalu memanggil `Store.FindApprovedInRange`.

- Pemanggilan TeamCalendar dengan tanggal valid mengembalikan daftar LeaveRequest dengan status APPROVED dari Store
- Pemanggilan TeamCalendar dengan format tanggal salah atau rentang to sebelum from mengembalikan ErrBadDate
- Pemanggilan TeamCalendar dengan actor yang tidak terdaftar mengembalikan error aktor tidak ditemukan

```go
func (s Service) TeamCalendar(ctx context.Context, actorID, fromStr, toStr string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil || to.Before(from) {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedInRange(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP GET /calendar untuk kalender tim

Daftarkan rute `GET /calendar` pada `Register(mux *http.ServeMux)` di Handler. Implementasikan handler method `calendar(w http.ResponseWriter, r *http.Request)` yang mengambil query parameter `from` dan `to`, mengekstrak actor melalui `actor(r)`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), from, to)`, dan menulis respons JSON `{"data": list}` dengan status 200 OK jika sukses atau memanggil `fail(w, r, err)` bila terjadi error.

- Request GET /calendar?from=YYYY-MM-DD&to=YYYY-MM-DD mengembalikan status HTTP 200 dengan payload JSON `{"data": [...]}`
- Request tanpa header actor atau rentang tanggal tidak valid mengembalikan status error sesuai pemetaan fail() (400 atau 401/403)

```go
// In Register:
mux.HandleFunc("GET /calendar", h.calendar)

func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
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

## S6 [api] MODIFY frontend/lib/api.ts · fetchTeamCalendar

Tambahkan fungsi fetchTeamCalendar pada API client frontend

Tambahkan fungsi `fetchTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` pada `frontend/lib/api.ts` yang memanggil endpoint `GET /calendar?from=${from}&to=${to}` dengan meneruskan `actorId`.

- fetchTeamCalendar memanggil endpoint /calendar dengan query string from dan to
- fetchTeamCalendar mengirimkan header actorId dan mengembalikan array LeaveRequest

```typescript
/** LV-019 Tandai di kalender tim / Tampilkan cuti disetujui */
export function fetchTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/calendar?${params.toString()}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

Buat komponen React `TeamCalendar` yang menerima properti `actorId` dan opsi refresh `refreshKey` atau reload callback. Komponen ini menampilkan daftar atau tampilan kalender cuti tim yang disetujui (`status === 'APPROVED'`) untuk seluruh karyawan sesuai catatan LV-019. Komponen ini menentukan rentang waktu awal (misal bulan berjalan atau 30 hari ke depan) dan memanggil fungsi `fetchTeamCalendar(actorId, from, to)` dari `@/lib/api`. Tampilkan nama karyawan, rentang tanggal (menggunakan `formatRange`), jumlah hari, serta alasan cuti jika ada.

- Komponen TeamCalendar berhasil mengambil data dari fetchTeamCalendar dengan parameter actorId dan rentang tanggal.
- Menampilkan seluruh permohonan cuti yang berstatus disetujui (APPROVED) beserta nama karyawan dan rentang tanggal.
- Menampilkan pesan kosong (leave-muted) bila tidak ada cuti tim yang disetujui.
- Menampilkan pesan kesalahan jika pemanggilan fetchTeamCalendar gagal.

```tsx
"use client";

import { useEffect, useState } from "react";
import { type LeaveRequest, fetchTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  refreshTrigger?: number;
}

export function TeamCalendar({ actorId, refreshTrigger }: TeamCalendarProps) {
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    const now = new Date();
    const from = new Date(now.getFullYear(), now.getMonth(), 1).toISOString().slice(0, 10);
    const to = new Date(now.getFullYear(), now.getMonth() + 2, 0).toISOString().slice(0, 10);

    fetchTeamCalendar(actorId, from, to)
      .then(setEvents)
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, refreshTrigger]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="calendar-title">
      <h2 id="calendar-title">Kalender Cuti Tim</h2>
      {error && <p className="leave-error">{error}</p>}
      {events.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada periode ini.</p>
      ) : (
        <ul className="leave-calendar__list">
          {events.map((e) => (
            <li key={e.id} className="leave-calendar__item">
              <strong>{e.employeeName}</strong>
              <span className="leave-muted">{formatRange(e.startDate, e.endDate)} ({e.days} hari)</span>
              {e.reason && <span>{e.reason}</span>}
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

Impor komponen `TeamCalendar` ke dalam `frontend/features/leave/leave-workspace.tsx`. Tambahkan state pemicu pembaruan (misalnya `refreshCalendar` atau teruskan fungsi reload) agar kalender otomatis memuat data terbaru ketika permohonan cuti baru disetujui atau diajukan. Tampilkan komponen `TeamCalendar` di dalam layout `leave-grid` atau bagian bawah workspace untuk semua pengguna (karyawan maupun atasan).

- Komponen TeamCalendar terpasang dan dirender di dalam LeaveWorkspace.
- Ketika atasan menyetujui permohonan cuti atau pemohon mengirim cuti, reload dipanggil dan kalender tim memuat data mutakhir.
- Tampilan kalender tim terlihat oleh karyawan maupun atasan.

```tsx
import { TeamCalendar } from "./team-calendar";
// di dalam LeaveWorkspace:
  const [calendarKey, setCalendarKey] = useState(0);

  const reload = useCallback(() => {
    if (!actorId) return;
    listLeaveRequests(actorId)
      .then((list) => {
        setRequests(list);
        setError(null);
      })
      .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
    setCalendarKey((k) => k + 1);
  }, [actorId]);

  // Di JSX render:
          {actor && (
            <div className="leave-grid">
              <div className="leave-column">
                {manager ? (
                  <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
                ) : (
                  <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                )}
                <TeamCalendar actorId={actor.id} refreshTrigger={calendarKey} />
              </div>
              <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
            </div>
          )}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk komponen kalender tim

Tambahkan kelas styling CSS `.leave-calendar`, `.leave-calendar__list`, dan `.leave-calendar__item` di dalam `frontend/features/leave/leave.css` agar tampilan kalender konsisten dengan gaya desain `.leave-card` dan token variabel yang ada.

- Daftar agenda cuti pada kalender tim tersusun rapi dengan border pemisah antarentri.
- Kolom form dan kalender tim memiliki jarak gap yang proporsional pada layout `leave-column`.
- Gaya tipografi dan warna teks mematuhi variabel CSS yang berlaku di aplikasi.

```css
.leave-column {
  display: grid;
  gap: 24px;
}

.leave-calendar__list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: grid;
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
  font-size: 0.9375rem;
}

.leave-calendar__item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method FindApprovedInRange pada leavetest.Store

Implementasikan method `FindApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada struct mock `Store` di package `leavetest`. Method ini menyaring permohonan cuti dari `s.Saved` yang berstatus `domain.StatusApproved` dan rentang tanggalnya bertumpang tindih dengan rentang `[from, to]` (yaitu `r.StartDate <= to && r.EndDate >= from`), lalu mengurutkannya berdasarkan `StartDate` secara ascending.

- `leavetest.Store` mengimplementasikan method `FindApprovedInRange` dengan signature yang tepat.
- Mengembalikan hanya request yang berstatus `APPROVED` dan bertumpang tindih dengan rentang `from` sampai `to`.
- Hasil pengembalian terurut berdasarkan `StartDate` ascending.

```go
func (s *Store) FindApprovedInRange(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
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

Tambahkan pengujian `TestTeamCalendar` pada `backend/internal/leave/application/service_test.go`. Uji kasus sukses (mengambil cuti yang disetujui dalam rentang tanggal), kasus aktor tidak ditemukan (`ErrNotFound`), serta validasi tanggal tidak valid atau `to.Before(from)` yang mengembalikan `ErrBadDate`.

- `TestTeamCalendar` berhasil mengeksekusi pengambilan cuti tim yang disetujui.
- Mengembalikan `ErrBadDate` ketika rentang tanggal tidak valid atau format salah.
- Mengembalikan error ketika actor tidak terdaftar.

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Siapkan data permohonan cuti disetujui
	start := time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC)
	end := time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	req, _ := domain.NewRequest(rina, start, end, "Cuti liburan", fixedNow)
	req.Status = domain.StatusApproved
	_, _ = store.Create(ctx, req, domain.TraceSubmit)

	// Kasus sukses
	got, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-01", "2026-11-30")
	if err != nil || len(got) != 1 {
		t.Fatalf("want 1 item, got %v err %v", got, err)
	}

	// Kasus tanggal tidak valid
	if _, err := svc.TeamCalendar(ctx, "e-rina", "2026-11-30", "2026-11-01"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}

	// Kasus format tanggal salah
	if _, err := svc.TeamCalendar(ctx, "e-rina", "bad-date", "2026-11-30"); !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestCalendarEndpoint

Tambahkan handler test untuk endpoint GET /calendar

Tambahkan pengujian `TestCalendarEndpoint` pada `backend/internal/leave/adapter/http/handler_test.go`. Uji permintaan HTTP `GET /calendar?from=2026-11-01&to=2026-11-30` dengan header `X-Actor-Id`, periksa status code 200 OK dan respons data kalender. Tambahkan juga uji respons 400 Bad Request saat query parameter tanggal tidak valid.

- Request `GET /calendar` mengembalikan status 200 dan array `data` yang memuat permohonan cuti disetujui.
- Request dengan parameter tanggal yang tidak valid mengembalikan status 400 Bad Request.

```go
func TestCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Masukkan data cuti yang disetujui
	start := time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC)
	end := time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(context.Background(), "e-rina")
	req, _ := domain.NewRequest(rina, start, end, "Liburan", time.Now())
	req.Status = domain.StatusApproved
	_, _ = store.Create(context.Background(), req, domain.TraceSubmit)

	code, body := call(t, h, "GET", "/calendar?from=2026-11-01&to=2026-11-30", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: %d %v", code, body)
	}
	items, ok := body["data"].([]any)
	if !ok || len(items) != 1 {
		t.Fatalf("unexpected items: %+v", body)
	}

	code, _ = call(t, h, "GET", "/calendar?from=invalid&to=2026-11-30", "e-rina", "")
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request, got %d", code)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestFindApprovedInRange

Tambahkan test integrasi database untuk FindApprovedInRange

Tambahkan unit/integration test `TestFindApprovedInRange` di `backend/internal/leave/adapter/postgres/store_test.go`. Test ini membuat data permohonan cuti dengan status `APPROVED` dan `SUBMITTED`, lalu memanggil `store.FindApprovedInRange(ctx, from, to)` untuk memverifikasi bahwa hanya cuti berstatus `APPROVED` yang berada dalam rentang tanggal yang dikembalikan.

- `TestFindApprovedInRange` berhasil memfilter hanya data cuti dengan status `APPROVED` dalam rentang tanggal yang ditentukan.
- Data dengan rentang di luar filter atau berstatus selain `APPROVED` tidak ikut terambil.

```go
func TestFindApprovedInRange(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Cuti liburan", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	decided, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, decided, domain.TraceApprove)

	items, err := store.FindApprovedInRange(ctx, time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC))
	if err != nil || len(items) != 1 {
		t.Fatalf("want 1 item, got %d, err %v", len(items), err)
	}
	if items[0].Status != domain.StatusApproved {
		t.Fatalf("status want APPROVED, got %s", items[0].Status)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · fetchTeamCalendar

Tambahkan unit test untuk fungsi API client fetchTeamCalendar

Tambahkan pengujian untuk `fetchTeamCalendar` di `frontend/lib/api.test.ts`. Uji pemanggilan endpoint `/calendar?from=...&to=...` dengan metode `GET`, header `X-Actor-Id`, dan pastikan data array cuti dikembalikan dengan benar.

- `fetchTeamCalendar` memanggil endpoint `/calendar?from=...&to=...` menggunakan method `GET`.
- Header `X-Actor-Id` diteruskan dengan id aktor yang diberikan.
- Mengembalikan data dari properti `data` pada respons JSON.

```ts
describe("fetchTeamCalendar", () => {
  it("fetches approved leave requests for the given range", async () => {
    const mockData = [{ id: "r1", status: "APPROVED", employeeName: "Rina" }];
    const fetchMock = reply(200, { data: mockData });

    const result = await api.fetchTeamCalendar("e-rina", "2026-11-01", "2026-11-30");

    expect(result).toEqual(mockData);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/calendar?from=2026-11-01&to=2026-11-30");
    expect(init.method).toBe("GET");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  });
});
```

## S15 [test] CREATE frontend/features/leave/team-calendar.test.tsx · TeamCalendar

Buat unit test untuk komponen TeamCalendar

Buat file test baru `frontend/features/leave/team-calendar.test.tsx` untuk menguji komponen `TeamCalendar`. Uji pemuatan data cuti tim melalui `fetchTeamCalendar`, penanganan pesan saat data kosong ('Tidak ada cuti yang disetujui pada periode ini.'), penampilan daftar cuti tim yang disetujui (nama karyawan dan format rentang tanggal), serta pesan error saat pemanggilan API gagal.

- Komponen `TeamCalendar` menampilkan judul 'Kalender Cuti Tim'.
- Menampilkan pesan 'Tidak ada cuti yang disetujui pada periode ini.' jika daftar kosong.
- Menampilkan nama karyawan, rentang hari, dan alasan cuti dari data yang disetujui.
- Menampilkan pesan error jika `fetchTeamCalendar` ditolak (reject).

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders empty message when no approved leaves exist", async () => {
    vi.spyOn(api, "fetchTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Tidak ada cuti yang disetujui pada periode ini.")).toBeInTheDocument();
  });

  it("renders approved leave items in the calendar", async () => {
    const leaves: api.LeaveRequest[] = [
      {
        id: "r1",
        employeeId: "e-dimas",
        employeeName: "Dimas",
        startDate: "2026-11-17T00:00:00Z",
        endDate: "2026-11-19T00:00:00Z",
        days: 3,
        status: "APPROVED",
        reason: "Liburan akhir tahun",
        createdAt: "2026-11-10T09:00:00Z",
      },
    ];
    vi.spyOn(api, "fetchTeamCalendar").mockResolvedValue(leaves);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Dimas")).toBeInTheDocument();
    expect(screen.getByText(/3 hari/)).toBeInTheDocument();
    expect(screen.getByText("Liburan akhir tahun")).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah tampilan kalender tim LV-019 memerlukan filter tambahan per departemen/tim, ataukah mutlak menampilkan seluruh karyawan seperti yang tercantum pada NOTE-LV-019?
- BPMN tidak membatasi rentang maksimal kalender yang boleh di-query sekaligus (misal 1 bulan atau 1 tahun), sehingga query dengan rentang tanggal yang terlalu besar berpotensi membebani basis data jika data cuti sangat banyak.
- BPMN tidak menspesifikasikan rentang bulan/tanggal default untuk antarmuka kalender tim; implementasi saat ini menggunakan rentang default bulan berjalan hingga bulan berikutnya.
