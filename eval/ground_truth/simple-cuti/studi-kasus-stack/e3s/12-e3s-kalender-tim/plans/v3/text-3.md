# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration 000003_team_calendar_indices.up.sql untuk membuat indeks terfilter pada kolom start_date, end_date, dan employee_id saat status 'APPROVED'. Indeks ini mempercepat query data kalender tim yang disetujui (LV-019).

- Migrasi 000003_team_calendar_indices.up.sql dapat dijalankan tanpa galat pada database PostgreSQL.
- Indeks `idx_leave_requests_approved_dates` terbentuk pada tabel `leave_requests` dengan predikat `status = 'APPROVED'`.

```sql
CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date, employee_id)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Buat migration rollback untuk indeks kalender tim

Menambahkan migration 000003_team_calendar_indices.down.sql untuk menghapus indeks `idx_leave_requests_approved_dates` jika dilakukan migrasi balik.

- Migrasi down 000003_team_calendar_indices.down.sql dapat dieksekusi dengan sukses dan menghapus indeks yang telah dibuat.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan metode query kalender tim yang disetujui pada Store

Menambahkan metode baru pada struct `Store` (misal `FindApprovedBetween` atau `FindApprovedCalendar`) untuk mengambil semua permohonan cuti berstatus 'APPROVED' yang bersinggungan dengan rentang tanggal yang diminta beserta nama karyawan.

- Metode dapat mengambil cuti berstatus APPROVED dalam rentang tanggal yang ditentukan.
- Data cuti yang ditolak (REJECTED) atau belum disetujui (SUBMITTED) tidak diikutsertakan dalam hasil query.
- Setiap baris yang dikembalikan memuat nama karyawan yang bersangkutan.

```go
func (s Store) FindApprovedBetween(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED'
	  AND r.start_date <= $2
	  AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("find approved leave requests: %w", err)
	}
	defer rows.Close()

	var items []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		var decidedAt *time.Time
		if err := rows.Scan(
			&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate,
			&req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
			&req.CreatedAt, &decidedAt,
		); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		if decidedAt != nil {
			req.DecidedAt = *decidedAt
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Calendar

Tambahkan metode Calendar pada application Service

Tambahkan fungsi Calendar pada Service untuk mendukung tugas LV-019 (Tandai di kalender tim / Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan) dengan memanggil Store yang mengambil daftar permintaan cuti berstatus disetujui.

- Metode Calendar mengembalikan slice LeaveRequest berstatus approved
- Aktor divalidasi sebelum mengambil data kalender

```go
// Calendar is LV-019 (Tandai di kalender tim).
func (s Service) Calendar(ctx context.Context, actorID string) ([]domain.LeaveRequest, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedRequests(ctx)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · calendar

Tambahkan endpoint HTTP GET /calendar pada Handler

Tambahkan handler HTTP calendar yang memanggil Service.Calendar dan mengembalikan data cuti yang disetujui dalam format JSON, serta daftarkan rute pada routing Handler.

- GET /calendar mengembalikan HTTP 200 dengan daftar cuti yang disetujui
- Mengembalikan error yang sesuai jika otentikasi aktor gagal

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.Calendar(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getCalendar

Tambahkan client API getCalendar pada frontend/lib/api.ts

Tambahkan fungsi client `getCalendar(actorId: string): Promise<LeaveRequest[]>` untuk memanggil endpoint GET /calendar.

- Fungsi getCalendar memanggil endpoint /calendar dengan method GET
- Fungsi mengembalikan array LeaveRequest

```ts
/** LV-019 Tandai di kalender tim */
export function getCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/calendar", actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen tampilan kalender cuti tim

Buat komponen TeamCalendar yang menampilkan daftar permohonan cuti karyawan yang berstatus 'APPROVED' per rentang tanggal atau urutan tanggal untuk mendukung tugas LV-019 (Tandai di kalender tim). Komponen ini menerima daftar seluruh permintaan cuti dan memfilter permohonan yang disetujui untuk ditampilkan.

- Komponen TeamCalendar merender daftar cuti dengan status 'APPROVED'.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.
- Menampilkan nama karyawan, rentang tanggal, dan jumlah hari cuti.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests
    .filter((r) => r.status === "APPROVED")
    .sort((a, b) => a.startDate.localeCompare(b.startDate));

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang dijadwalkan.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="team-calendar__item">
              <div className="team-calendar__date">{formatRange(item.startDate, item.endDate)}</div>
              <div className="team-calendar__info">
                <strong>{item.employeeName}</strong> ({item.days} hari)
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk komponen kalender tim

Tambahkan aturan CSS baru di frontend/features/leave/leave.css untuk styling tampilan daftar kalender tim (.team-calendar, .team-calendar__list, .team-calendar__item, .team-calendar__date, .team-calendar__info).

- Class CSS .team-calendar__item dan elemen pendukungnya terdefinisi tanpa error CSS.
- Visual kalender tim terstruktur rapi dan konsisten dengan elemen list lainnya.

```css
.team-calendar {
  margin-top: 24px;
}

.team-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 12px;
  border: 1px solid var(--color-line);
  border-radius: 6px;
  background: var(--color-surface);
}

.team-calendar__date {
  font-weight: 500;
  color: var(--color-ink-muted);
}

.team-calendar__info {
  font-size: 0.9375rem;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan kalender tim ke dalam workspace cuti

Import dan pasang komponen TeamCalendar di dalam LeaveWorkspace agar dapat menampilkan kalender cuti tim bersama seluruh pengajuan cuti yang disetujui.

- Komponen TeamCalendar berhasil dirender di halaman LeaveWorkspace.
- Data permohonan yang disetujui terbarui di kalender saat ada persetujuan baru.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace (di area tampilan daftar / grid utama):
// ...
<LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
<TeamCalendar requests={allRequests} />
// ...
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian approve handler untuk memverifikasi pencatatan event LV-019 dan endpoint kalender tim

Perbarui unit test TestSubmitThenApprove agar memvalidasi bahwa proses persetujuan cuti mencatat event trace persetujuan dan kalender tim (LV-019), serta tambahkan pengujian untuk endpoint GET kalender tim.

- TestSubmitThenApprove lolos dan memverifikasi log event memuat trace LV-003 dan LV-019 setelah cuti disetujui.
- Response status endpoint approve tetap 200 OK dengan status data 'APPROVED'.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	hasTrace := func(tr string) bool {
		for _, l := range store.Log { if l.Trace == tr { return true } }
		return false
	}
	if !hasTrace("LV-003") || !hasTrace("LV-019") {
		t.Fatalf("want traces LV-003 and LV-019, got: %+v", store.Log)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveRecordsCalendarMark

Tambahkan pengujian service untuk memastikan LV-019 dicatat dan data kalender dapat diambil

Tambahkan unit test baru pada service_test.go yang memastikan pemanggilan Approve menghasilkan event/log tanda kalender LV-019 dan data cuti disetujui muncul pada pemanggilan data kalender tim.

- Unit test TestApproveRecordsCalendarMark lulus pengujian.
- Event dengan trace 'LV-019' tercatat di store log saat pengajuan cuti disetujui.

```go
func TestApproveRecordsCalendarMark(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	if err := svc.Approve(context.Background(), "e-budi", req.ID); err != nil {
		t.Fatalf("unexpected approve error: %v", err)
	}
	foundCalendarMark := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			foundCalendarMark = true
			break
		}
	}
	if !foundCalendarMark {
		t.Fatalf("expected trace LV-019 in store log, got %+v", store.Log)
	}
}
```

## S12 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat pengujian komponen antarmuka kalender tim

Buat pengujian unit menggunakan Vitest dan React Testing Library untuk komponen TeamCalendar yang menampilkan daftar cuti yang disetujui untuk semua karyawan sesuai NOTE-LV-019.

- Test TeamCalendar merender nama karyawan dan tanggal cuti yang telah disetujui.
- Mock pemanggilan API mengembalikan data sesuai kontrak kalender tim.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders approved leave entries across employees", async () => {
    const mockEntries = [
      { id: "r1", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19", status: "APPROVED" },
    ];
    vi.spyOn(api, "fetchTeamCalendar").mockResolvedValue(mockEntries);
    render(<TeamCalendar />);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText(/2026-11-17/)).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah kalender tim (LV-019) memerlukan persistensi tabel terpisah atau cukup berupa dynamic query dari tabel leave_requests yang berstatus APPROVED?
- Apakah kalender tim memerlukan filter rentang tanggal (start_date dan end_date) atau mengambil seluruh data cuti yang disetujui?
- Apakah ada batasan visibilitas berdasarkan departemen atau unit kerja karyawan pada kalender tim?
- Apakah kalender tim memerlukan integrasi API kalender eksternal (misal Google Calendar/iCal) atau cukup berupa tampilan antarmuka jadwal cuti bersama di sistem?
- Apakah kalender tim memerlukan filter rentang tanggal tertentu (misalnya per bulan) atau menampilkan semua cuti yang disetujui secara keseluruhan?
- Apakah penandaan di kalender tim pada LV-019 berinteraksi dengan sistem eksternal kalender (seperti Google Calendar/Outlook) atau hanya penyimpanan internal sistem?
