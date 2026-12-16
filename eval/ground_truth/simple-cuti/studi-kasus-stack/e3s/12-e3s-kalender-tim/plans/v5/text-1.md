# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk kalender tim pada permohonan cuti yang disetujui

Menambahkan migrasi SQL baru (000003_team_calendar_index.up.sql) yang membuat indeks pada tabel leave_requests untuk kolom status, start_date, dan end_date untuk mempercepat kueri kalender tim pada cuti yang berstatus 'APPROVED'.

- Migrasi 000003_team_calendar_index.up.sql dapat dieksekusi tanpa galat pada database postgres
- Indeks idx_leave_requests_approved_calendar terbentuk di tabel leave_requests

```sql
CREATE INDEX idx_leave_requests_approved_calendar
ON leave_requests (start_date, end_date)
WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim saat migrasi rollback

Menambahkan migrasi rollback 000003_team_calendar_index.down.sql untuk menghapus indeks idx_leave_requests_approved_calendar jika migrasi dibatalkan.

- Migrasi 000003_team_calendar_index.down.sql dapat dieksekusi dan berhasil menghapus indeks idx_leave_requests_approved_calendar

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · FindApprovedBetween

Tambahkan method query untuk mengambil data kalender cuti yang disetujui

Menambahkan fungsi FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada Store di store.go. Kueri ini mengambil semua pengajuan cuti berstatus 'APPROVED' yang bersinggungan dengan rentang tanggal yang diminta (start_date <= to AND end_date >= from), diurutkan berdasarkan start_date.

- FindApprovedBetween mengembalikan daftar permohonan cuti dengan status APPROVED yang bertransisi atau berada dalam rentang from dan to
- Kueri menyertakan nama karyawan dari join tabel employees
- Mengembalikan slice kosong (bukan error) jika tidak ada cuti yang disetujui di rentang tersebut

```go
func (s Store) FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("find approved leave requests: %w", err)
	}
	defer rows.Close()
	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := scanRequest(rows, &req); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Store

Perbarui interface Store dan tambahkan method TeamCalendar pada application.Service

Perbarui interface Store di backend/internal/leave/application/service.go agar mendefinisikan method FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error). Tambahkan struct input CalendarInput { From string; To string } dan method TeamCalendar(ctx context.Context, actorID string, in CalendarInput) ([]domain.LeaveRequest, error) pada application.Service. Method memvalidasi bahwa actor terdaftar, mem-parse tanggal 'from' dan 'to' menggunakan format time.DateOnly (mengembalikan ErrBadDate jika parsing gagal atau from > to), dan memanggil Store.FindApprovedBetween.

- Store interface pada backend/internal/leave/application/service.go memiliki FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)
- Service.TeamCalendar mengembalikan error jika actorID tidak valid
- Service.TeamCalendar mengembalikan ErrBadDate jika tanggal 'from' atau 'to' tidak valid atau from > to
- Service.TeamCalendar memanggil Store.FindApprovedBetween dan mengembalikan daftar pengajuan cuti yang disetujui

```go
type CalendarInput struct {
	From string `json:"from"`
	To   string `json:"to"`
}

// TeamCalendar is LV-019 (Tandai di kalender tim).
func (s Service) TeamCalendar(ctx context.Context, actorID string, in CalendarInput) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	from, err1 := time.Parse(time.DateOnly, in.From)
	to, err2 := time.Parse(time.DateOnly, in.To)
	if err1 != nil || err2 != nil || from.After(to) {
		return nil, ErrBadDate
	}
	return s.Store.FindApprovedBetween(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · teamCalendar

Tambahkan endpoint HTTP GET /team-calendar pada handler

Daftarkan route `GET /team-calendar` pada method `Register(mux *http.ServeMux)` dan implementasikan method `teamCalendar(w http.ResponseWriter, r *http.Request)`. Handler membaca query parameter `from` dan `to`, memanggil `h.Service.TeamCalendar(r.Context(), actor(r), in)`, menangani error dengan `fail(w, r, err)`, dan merespons data dalam format JSON `{"data": requests}` dengan status 200 OK.

- Route GET /team-calendar terdaftar pada http.ServeMux
- Memanggil GET /team-calendar dengan parameter from & to yang valid mengembalikan status 200 dan daftar JSON data cuti
- Memanggil GET /team-calendar dengan parameter tanggal yang tidak valid mengembalikan status HTTP 400 (ErrBadDate)

```go
mux.HandleFunc("GET /team-calendar", h.teamCalendar)

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	in := application.CalendarInput{
		From: r.URL.Query().Get("from"),
		To:   r.URL.Query().Get("to"),
	}
	items, err := h.Service.TeamCalendar(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi getTeamCalendar pada API client frontend

Tambahkan fungsi `getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]>` pada file frontend/lib/api.ts. Fungsi ini memanggil endpoint `/team-calendar?from=${from}&to=${to}` menggunakan helper `api<LeaveRequest[]>` yang sudah ada.

- Fungsi getTeamCalendar diekspor dari frontend/lib/api.ts
- Memanggil endpoint /team-calendar dengan query params from dan to serta header actorId yang sesuai

```ts
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/team-calendar?${params.toString()}`, actorId);
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

Buat komponen React `TeamCalendar` yang menerima properti `actorId: string` dan event `refreshKey?: number | string`. Komponen menyediakan input rentang tanggal (`from` dan `to`, default bulan berjalan atau 30 hari ke depan) dan memanggil API `getTeamCalendar(actorId, from, to)` dari `@/lib/api`. Menampilkan daftar pengajuan cuti yang disetujui untuk semua karyawan (nama karyawan, rentang tanggal mulai-selesai, jumlah hari) sesuai catatan NOTE-LV-019 (Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan).

- Komponen merender judul 'Kalender Cuti Tim', filter rentang tanggal (dari dan sampai), dan daftar event cuti.
- Setiap item kalender menampilkan nama karyawan, rentang tanggal, dan jumlah hari cuti.
- Jika data cuti kosong, menampilkan pesan 'Tidak ada cuti yang disetujui pada rentang ini.'.

```tsx
import { useEffect, useState } from "react";
import { type LeaveRequest, getTeamCalendar } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  refreshKey?: number | string;
}

export function TeamCalendar({ actorId, refreshKey }: TeamCalendarProps) {
  const now = new Date();
  const initialFrom = new Date(now.getFullYear(), now.getMonth(), 1).toISOString().slice(0, 10);
  const initialTo = new Date(now.getFullYear(), now.getMonth() + 1, 0).toISOString().slice(0, 10);
  const [from, setFrom] = useState(initialFrom);
  const [to, setTo] = useState(initialTo);
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId || !from || !to) return;
    getTeamCalendar(actorId, from, to)
      .then((data) => { setEvents(data); setError(null); })
      .catch(() => setError("Kalender tim tidak dapat dimuat."));
  }, [actorId, from, to, refreshKey]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <div className="leave-calendar__header">
        <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
        <div className="leave-calendar__dates">
          <label>Dari <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>Sampai <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        </div>
      </div>
      {error && <p className="leave-error">{error}</p>}
      {events.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti yang disetujui pada rentang ini.</p>
      ) : (
        <ul className="leave-calendar__list">
          {events.map((item) => (
            <li key={item.id} className="leave-calendar__item">
              <strong>{item.employeeName}</strong>
              <span className="leave-muted">{formatRange(item.startDate, item.endDate)} ({item.days} hari)</span>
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

Impor `TeamCalendar` dan tampilkan di bawah grid formulir/panel review dan daftar permintaan cuti di dalam `LeaveWorkspace`. Teruskan `actorId={actor.id}` dan `refreshKey` (atau panggil ulang reload saat ada submit/approval baru) agar kalender tim langsung terbarui saat cuti disetujui.

- Halaman `/cuti` menampilkan komponen kalender tim untuk semua aktor (baik peran karyawan maupun atasan).
- Ketika permintaan cuti disetujui oleh manajer, kalender tim memperbarui data cuti yang disetujui.

```tsx
import { TeamCalendar } from "./team-calendar";

// di dalam fungsi LeaveWorkspace:
  return (
    <main className="leave-page">
      {/* ... header dan error tetap ... */}
      {actor && (
        <div className="leave-layout">
          <div className="leave-grid">
            {manager ? (
              <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
            ) : (
              <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
            )}
            <LeaveList title={manager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager} />
          </div>
          <TeamCalendar actorId={actor.id} refreshKey={requests.length} />
        </div>
      )}
    </main>
  );
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk tampilan kalender tim dan pembungkus layout cuti

Tambahkan selector `.leave-layout`, `.leave-calendar`, `.leave-calendar__header`, `.leave-calendar__dates`, `.leave-calendar__list`, dan `.leave-calendar__item` pada file `leave.css` agar tampilan kalender tim selaras dengan kartu cuti lainnya (`.leave-card`).

- Header kalender tim dan input filter tanggal tertata rapi secara horizontal pada layar besar.
- Item daftar kalender memiliki latar belakang yang serasi (`--color-page`) dan radius seragam dengan kartu lainnya.
- Tata letak halaman tidak bertabrakan antara grid form/list dan kalender tim.

```css
.leave-layout {
  display: grid;
  gap: 32px;
}

.leave-calendar {
  display: grid;
  gap: 16px;
}

.leave-calendar__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.leave-calendar__dates {
  display: flex;
  gap: 12px;
}

.leave-calendar__dates label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 10px;
}

.leave-calendar__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.9375rem;
}
```

## S10 [test] MODIFY backend/internal/leave/leavetest/store.go · FindApprovedBetween

Implementasikan FindApprovedBetween pada in-memory mock store

Tambahkan method `FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada struct `Store` di leavetest. Method menyaring data `s.Saved` yang memiliki status `domain.StatusApproved` dan rentang tanggalnya bersinggungan dengan `from` dan `to` (yakni `req.StartDate.Before(to.AddDate(0, 0, 1)) && !req.EndDate.Before(from)` atau setara dengan `req.StartDate <= to && req.EndDate >= from`), diurutkan berdasarkan `StartDate` lalu `ID`.

- Store di package leavetest mengimplementasikan application.Store termasuk FindApprovedBetween.
- Mengembalikan hanya permintaan cuti berstatus domain.StatusApproved yang bersinggungan dengan rentang waktu yang diberikan.

```go
func (s *Store) FindApprovedBetween(_ context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	out := []domain.LeaveRequest{}
	for _, r := range s.Saved {
		if r.Status == domain.StatusApproved && !r.StartDate.After(to) && !r.EndDate.Before(from) {
			out = append(out, r)
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].StartDate.Equal(out[j].StartDate) {
			return out[i].ID < out[j].ID
		}
		return out[i].StartDate.Before(out[j].StartDate)
	})
	return out, nil
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestTeamCalendar

Tambahkan unit test untuk method TeamCalendar pada application service

Tambahkan fungsi test `TestTeamCalendar(t *testing.T)` dan skenario validasi tanggal gagal `TestTeamCalendarRejectsBadDates(t *testing.T)`. Verifikasi bahwa aktor tak dikenal mengembalikan `ErrForbidden`/`ErrNotFound`, tanggal yang invalid atau `from > to` mengembalikan `ErrBadDate`, dan pemanggilan valid mengembalikan daftar cuti yang disetujui.

- TeamCalendar mengembalikan ErrBadDate saat format tanggal salah atau from > to.
- TeamCalendar mengembalikan data cuti yang disetujui pada rentang tanggal yang bersesuaian.

```go
func TestTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	ctx := context.Background()
	req, _ := s.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"})
	_, _ = s.Approve(ctx, "e-budi", req.ID)

	got, err := s.TeamCalendar(ctx, "e-dimas", CalendarInput{From: "2026-11-01", To: "2026-11-30"})
	if err != nil || len(got) != 1 {
		t.Fatalf("want 1 approved request, got %v (%v)", got, err)
	}

	_, err = s.TeamCalendar(ctx, "e-dimas", CalendarInput{From: "2026-11-30", To: "2026-11-01"})
	if !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate for inverted range, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestTeamCalendarEndpoint

Tambahkan pengujian HTTP handler untuk GET /team-calendar

Tambahkan unit test `TestTeamCalendarEndpoint(t *testing.T)` pada `handler_test.go`. Uji endpoint `GET /team-calendar?from=2026-11-01&to=2026-11-30` dengan header `X-Actor-Id`, verifikasi bahwa response berstatus 200 OK dengan format body `{"data": [...]}` dan berisi cuti yang disetujui. Uji juga kasus kegagalan ketika rentang tanggal tidak valid (mengembalikan HTTP 422 BAD_DATE).

- Panggilan GET /team-calendar dengan parameter tanggal valid merespons HTTP 200 dan data list.
- Panggilan dengan tanggal invalid mengembalikan kode error 422.

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body = call(t, h, "GET", "/team-calendar?from=2026-11-01&to=2026-11-30", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: %d %v", code, body)
	}
	data := body["data"].([]any)
	if len(data) != 1 {
		t.Fatalf("want 1 item in calendar, got %d", len(data))
	}
}
```

## S13 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test komponen TeamCalendar

Buat file pengujian `frontend/features/leave/team-calendar.test.tsx` menggunakan `@testing-library/react` dan Vitest. Uji skenario: memanggil `getTeamCalendar` dengan actorId dan rentang tanggal default, menampilkan daftar karyawan yang cuti beserta tanggal dan jumlah hari, menampilkan pesan kosong ketika tidak ada cuti yang disetujui, dan menampilkan pesan error ketika pemanggilan API gagal.

- Komponen merender judul 'Kalender Cuti Tim' dan memanggil API getTeamCalendar.
- Daftar cuti disetujui menampilkan nama karyawan dan durasi hari.
- Kondisi kosong dan kondisi error tertangani serta terverifikasi dalam pengujian.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const approved: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara keluarga", status: "APPROVED", createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("loads and renders approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([approved]);
    render(<TeamCalendar actorId="e-dimas" />);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText(/3 hari/)).toBeInTheDocument();
  });

  it("shows empty message when no leaves approved", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-dimas" />);
    expect(await screen.findByText("Tidak ada cuti yang disetujui pada rentang ini.")).toBeInTheDocument();
  });
});
```

## Risiko

- NOTE-LV-019 menyatakan bahwa kalender tim menampilkan cuti untuk semua karyawan, namun BPMN tidak menspesifikasikan batasan rentang tanggal kalender (apakah per bulan, per kuartal, atau bebas dipilih).
- BPMN tidak menspesifikasikan batas maksimal rentang tanggal kalender (misalnya batas per bulan atau per tahun); query kalender tanpa paginasi dapat membebani server jika rentang waktu yang diminta terlalu panjang.
- BPMN tidak menspesifikasikan apakah kalender tim harus disajikan dalam format grid bulanan kalender visual atau daftar agenda terurut per tanggal; implementasi saat ini menggunakan format agenda tanggal terfilter dengan rentang waktu.
