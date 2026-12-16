# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada cuti yang disetujui

Menambahkan file migrasi 000003_team_calendar_index.up.sql yang membuat indeks pada tabel leave_requests untuk mempercepat pencarian data cuti berstatus APPROVED berdasarkan rentang tanggal (start_date, end_date), sesuai kebutuhan task LV-019 (Tandai di kalender tim).

- Migrasi 000003_team_calendar_index.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Indeks idx_leave_requests_approved_dates terbentuk pada tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_approved_dates ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Buat rollback migrasi untuk indeks kalender tim

Menambahkan file rollback migrasi 000003_team_calendar_index.down.sql untuk menghapus indeks idx_leave_requests_approved_dates jika migrasi dibatalkan.

- Skrip rollback 000003_team_calendar_index.down.sql berhasil dijalankan dan menghapus indeks idx_leave_requests_approved_dates.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan method query kalender tim pada Store

Menambahkan method ListApprovedBetween atau sejenisnya pada struct Store untuk mengambil daftar permohonan cuti yang telah disetujui (status APPROVED) yang beririsan dengan rentang tanggal kalender yang diminta.

- Method ListApprovedBetween mengembalikan daftar domain.LeaveRequest berstatus APPROVED dalam rentang tanggal yang diberikan.
- Query mengecualikan data dengan status selain APPROVED.

```go
func (s Store) ListApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("query approved leaves: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service.TeamCalendar

Tambahkan method query TeamCalendar pada application service

Tambahkan method TeamCalendar pada struct Service untuk mengambil daftar cuti yang telah disetujui (StatusApproved) berdasarkan rentang tanggal atau secara keseluruhan untuk kebutuhan kalender tim (LV-019).

- Method TeamCalendar mengembalikan daftar leave request dengan status approved pada rentang tanggal yang diberikan.
- Mengembalikan error jika aktor tidak ditemukan/tidak valid.

```go
// TeamCalendar is LV-019 (Tandai di kalender tim).
func (s Service) TeamCalendar(ctx context.Context, actorID string, from, to time.Time) ([]domain.LeaveRequest, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedRequests(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.calendar

Tambahkan HTTP handler untuk endpoint kalender tim

Tambahkan endpoint handler HTTP GET /calendar (atau query cuti yang disetujui) pada Handler yang memanggil Service.TeamCalendar dan mendaftarkannya pada routing HTTP.

- Endpoint GET /calendar mengembalikan HTTP 200 dengan daftar cuti berstatus approved.
- Format respon konsisten dengan pola respond(w, http.StatusOK, map[string]any{"data": ...}).

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	from, _ := time.Parse(time.DateOnly, q.Get("from"))
	to, _ := time.Parse(time.DateOnly, q.Get("to"))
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

Tambahkan fungsi getTeamCalendar pada frontend client API untuk mengambil data kalender cuti tim dari backend.

- Fungsi getTeamCalendar mengirimkan request GET ke endpoint `/calendar` dengan header identitas actorId.
- Mengembalikan Promise array LeaveRequest.

```ts
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string, from?: string, to?: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams();
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return api<LeaveRequest[]>(`/calendar${qs}`, actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Buat komponen React `TeamCalendar` yang menerima daftar pengajuan cuti dan menampilkan cuti berstatus APPROVED untuk semua karyawan per rentang tanggal sesuai anotasi tugas LV-019.

- Komponen mengecualikan cuti dengan status selain APPROVED.
- Komponen menampilkan nama karyawan, rentang tanggal cuti, dan durasi hari.
- Komponen menampilkan pesan kosong jika tidak ada cuti yang disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="leave-calendar__item">
              <div className="leave-calendar__dates">{formatRange(item.startDate, item.endDate)}</div>
              <div className="leave-calendar__details">
                <strong>{item.employeeName}</strong> &middot; {item.days} hari
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-calendar

Tambahkan gaya visual untuk kalender tim

Tambahkan class CSS `.leave-calendar`, `.leave-calendar__list`, `.leave-calendar__item`, `.leave-calendar__dates`, dan `.leave-calendar__details` pada leave.css untuk mendukung tampilan komponen kalender tim.

- Tersedia selektor .leave-calendar, .leave-calendar__list, .leave-calendar__item, .leave-calendar__dates, dan .leave-calendar__details di leave.css.
- Styling konsisten dengan variabel CSS bawaan seperti --color-line dan --color-ink.

```css
.leave-calendar {
  margin-top: var(--space);
}

.leave-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-calendar__item:last-child {
  border-bottom: 0;
}

.leave-calendar__dates {
  font-weight: 600;
  color: var(--color-ink);
}

.leave-calendar__details {
  color: var(--color-ink-muted);
  font-size: 0.875rem;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan kalender tim ke dalam workspace cuti

Impor komponen `TeamCalendar` dan render di dalam `LeaveWorkspace` sehingga karyawan dan atasan dapat melihat daftar cuti tim yang telah disetujui.

- Komponen TeamCalendar ter-render di halaman workspace cuti.
- Data permintaan cuti diteruskan ke TeamCalendar dan terbarui saat ada cuti yang disetujui.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam render return LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-grid__sidebar">
    <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
    <TeamCalendar requests={allRequests} />
  </div>
  <div className="leave-grid__main">
    {/* panels */}
  </div>
</div>
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui assertion log event dan tambahkan pengujian endpoint kalender tim

Sesuaikan TestSubmitThenApprove untuk memverifikasi bahwa persetujuan mencatat trace cuti disetujui LV-003 dan tugas penandaan kalender tim LV-019 (atau jumlah log yang dihasilkan dari proses paralel split-join), serta tambahkan test case untuk endpoint kalender tim (GET /api/v1/team-calendar).

- TestSubmitThenApprove lulus saat dijalankan dengan go test ./adapter/http/...
- Store event log mencatat jejak trace LV-003 dan LV-019
- Endpoint GET /api/v1/team-calendar mengembalikan status HTTP 200 OK beserta data cuti yang disetujui

```go
func TestSubmitThenApprove(t *testing.T) {
	// ... existing submit & approve steps ...
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}

	// Pastikan event LV-003 dan LV-019 tercatat
	hasLV003 := false
	hasLV019 := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-003" { hasLV003 = true }
		if evt.Trace == "LV-019" { hasLV019 = true }
	}
	if !hasLV003 || !hasLV019 {
		t.Fatalf("missing LV-003 or LV-019 traces: %+v", store.Log)
	}

	// Uji pembacaan kalender tim
	code, body = call(t, h, "GET", "/api/v1/team-calendar", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("get calendar: %d %v", code, body)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveExecutesCalendarMarking

Tambahkan unit test persetujuan cuti dan penandaan kalender tim pada application service

Tambahkan pengujian pada service_test.go untuk memastikan fungsi persetujuan (Approve) mengeksekusi penandaan kalender tim dengan trace LV-019 dan query daftar kalender tim mengembalikan cuti yang berstatus disetujui.

- TestApproveRecordsCalendarMarkingTrace lulus verifikasi go test ./application/...
- Trace LV-019 terdaftar di log store setelah proses Approve berhasil

```go
func TestApproveRecordsCalendarMarkingTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	err = svc.Approve(context.Background(), "e-budi", created.ID, "Disetujui")
	if err != nil {
		t.Fatalf("unexpected approve error: %v", err)
	}
	hasTrace := false
	for _, l := range store.Log {
		if l.Trace == "LV-019" {
			hasTrace = true
			break
		}
	}
	if !hasTrace {
		t.Fatalf("expected trace LV-019 in store log, got %+v", store.Log)
	}
}
```

## S12 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat unit test komponen TeamCalendar untuk menampilkan cuti yang disetujui

Buat file test frontend/features/leave/team-calendar.test.tsx untuk menguji rendering komponen TeamCalendar, memastikan pemanggilan API kalender tim dan penampilan data cuti karyawan yang telah disetujui untuk seluruh tim.

- Test suite TeamCalendar lulus saat dieksekusi dengan vitest
- Memverifikasi pemanggilan fungsi API getTeamCalendar dan penampilan entri cuti yang berstatus disetujui

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave entries for team members", async () => {
    const mockEntries = [
      { id: "r1", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19", status: "APPROVED" }
    ];
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue(mockEntries);

    render(<TeamCalendar actorId="e-budi" />);

    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText(/2026-11-17/)).toBeInTheDocument();
  });
});
```

## Risiko

- BPMN tidak menspesifikasikan batasan rentang tanggal maksimum untuk query kalender tim (apakah per bulan, per kuartal, atau bebas).
- Apakah LV-019 merupakan sinkronisasi ke kalender eksternal (misalnya Google Calendar / Outlook via webhook/integration) atau sekadar pembacaan data cuti disetujui pada antarmuka kalender internal tim?
- Apakah kalender tim memerlukan integrasi API kalender eksternal (misal Google Calendar/Outlook) atau cukup tampilan kalender internal aplikasi cuti?
- Format representasi data kalender tim (apakah per rentang tanggal atau dipecah per hari individual) belum dispesifikasikan secara detail pada BPMN selain catatan deskriptif NOTE-LV-019.
