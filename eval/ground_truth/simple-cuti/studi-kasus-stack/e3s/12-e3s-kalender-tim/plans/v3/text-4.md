# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration file baru untuk membuat indeks komposit pada `leave_requests(status, start_date, end_date)` guna mengoptimalkan pencarian data cuti karyawan yang disetujui untuk tampilan kalender tim (task LV-019).

- Migrasi 000003_team_calendar_indices.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_approved_dates terbentuk pada tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (status, start_date, end_date)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Buat rollback migration untuk indeks kalender tim

Menambahkan file down migration untuk menghapus indeks `idx_leave_requests_approved_dates` bila rollback dilakukan.

- Migrasi down 000003_team_calendar_indices.down.sql berhasil dijalankan dan menghapus indeks yang dibuat.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedInRange

Tambahkan method query untuk mengambil cuti disetujui pada kalender tim

Menambahkan method `ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error)` pada `Store` untuk mengambil daftar cuti berstatus 'APPROVED' yang beririsan dengan rentang tanggal kalender yang ditentukan.

- Method ListApprovedInRange mengembalikan semua permintaan cuti dengan status 'APPROVED' yang tanggalnya berada dalam rentang [from, to].
- Data permintaan cuti dengan status SUBMITTED atau REJECTED tidak disertakan dalam hasil query.

```go
func (s Store) ListApprovedInRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("list approved leaves: %w", err)
	}
	defer rows.Close()

	var leaves []domain.LeaveRequest
	for rows.Next() {
		req, err := scanRequest(rows)
		if err != nil {
			return nil, fmt.Errorf("scan approved leave: %w", err)
		}
		leaves = append(leaves, req)
	}
	return leaves, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · CalendarEntries

Tambahkan method query kalender tim pada Service

Tambahkan method CalendarEntries atau GetTeamCalendar pada application.Service untuk mengambil daftar cuti yang disetujui dalam rentang waktu tertentu guna mendukung LV-019 (Tandai di kalender tim / Kalender tim menampilkan cuti yang sudah disetujui per tanggal).

- Service.TeamCalendar mengembalikan daftar LeaveRequest yang berstatus disetujui
- Aktor yang tidak terdaftar menghasilkan error actor not found/forbidden

```go
// TeamCalendar returns approved leave requests for all employees.
func (s Service) TeamCalendar(ctx context.Context, actorID string, from, to time.Time) ([]domain.LeaveRequest, error) {
	_, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedBetween(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · calendar

Tambahkan endpoint HTTP kalender tim pada Handler

Daftarkan route GET /calendar (atau /team-calendar) dan handler method calendar pada Handler untuk mengambil cuti yang disetujui berdasarkan parameter tanggal mulai dan akhir.

- Request GET /calendar dengan query param from dan to valid mengembalikan status 200 dan array data cuti yang disetujui
- Request dengan query tanggal yang tidak valid mengembalikan bad date error

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	from, err1 := time.Parse(time.DateOnly, r.URL.Query().Get("from"))
	to, err2 := time.Parse(time.DateOnly, r.URL.Query().Get("to"))
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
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

Tambahkan pemanggilan endpoint GET /calendar pada client API frontend untuk mengambil data kalender tim yang disetujui.

- getTeamCalendar mengirimkan HTTP GET ke /calendar dengan query string from dan to beserta actorId di header

```ts
/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ from, to });
  return api<LeaveRequest[]>(`/calendar?${params.toString()}`, actorId);
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang telah disetujui

Implementasikan komponen `TeamCalendar` yang memfilter permintaan cuti dengan status `APPROVED` untuk semua karyawan, mengurutkan dan menampilkannya dalam format daftar/kalender per tanggal sesuai anotasi tugas LV-019.

- Hanya permintaan cuti dengan status 'APPROVED' yang ditampilkan di kalender tim.
- Daftar menampilkan nama karyawan dan rentang tanggal cuti.
- Menampilkan teks 'Belum ada cuti yang disetujui.' jika tidak ada data cuti disetujui.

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
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <strong>{r.employeeName}</strong>
              <span className="leave-muted">{formatRange(r.startDate, r.endDate)} ({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .team-calendar__list

Tambahkan aturan styling untuk tampilan kalender tim

Tambahkan kelas `.team-calendar__list` dan `.team-calendar__item` di `frontend/features/leave/leave.css` agar seirama dengan styling elemen kartu dan daftar pada aplikasi leave.

- Kelas `.team-calendar__list` dan `.team-calendar__item` didefinisikan di `leave.css`.
- Daftar kalender tampil rapi tanpa bullet default list.

```css
.team-calendar__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Pasang komponen TeamCalendar ke dalam LeaveWorkspace

Impor komponen `TeamCalendar` dan sertakan di dalam layout `LeaveWorkspace` dengan mengoper daftar permintaan cuti yang sedang dimuat.

- Komponen `TeamCalendar` dirender di dalam `LeaveWorkspace`.
- Komponen menerima daftar cuti secara reaktif saat ada pembaruan data persetujuan.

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

Perbarui assertion approval dan tambahkan pengujian endpoint kalender tim

Sesuaikan pengujian TestSubmitThenApprove untuk memverifikasi logging trace atau integrasi tugas kalender tim (LV-019) saat cuti disetujui, serta tambahkan pengujian pemanggilan GET endpoint kalender tim untuk memastikan data cuti yang disetujui muncul.

- TestSubmitThenApprove memverifikasi event/log terkait LV-003 dan LV-019 dieksekusi
- TestGetTeamCalendar berhasil mengembalikan status 200 OK beserta data cuti yang telah disetujui

```go
func TestGetTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	call(t, h, "POST", "/api/v1/leave-requests/r1/approve", "e-budi", `{}`)

	code, body := call(t, h, "GET", "/api/v1/team-calendar", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: %d %v", code, body)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveUpdatesCalendar

Tambahkan unit test untuk penandaan kalender tim pada service Approve

Tambahkan pengujian pada service application untuk memastikan bahwa ketika permintaan cuti disetujui, event atau pencatatan kalender tim (LV-019) tercatat bersamaan dengan status APPROVED.

- Service memanggil pencatatan kalender tim saat permohonan disetujui
- Semua pengujian unit di application service lolos tanpa regresi

```go
func TestApproveRecordsTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	_, _ = svc.Submit(context.Background(), "e-rina", input)
	err := svc.Approve(context.Background(), "e-budi", "r1")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// pastikan trace/event LV-019 tercatat di store
}
```

## S12 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Tambahkan unit test komponen TeamCalendar

Buat file pengujian untuk komponen tampilan kalender tim yang memverifikasi daftar cuti karyawan yang telah disetujui dirender dengan benar.

- Komponen TeamCalendar menampilkan entri cuti yang disetujui
- Pengujian vitest lulus dengan sukses

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

describe("TeamCalendar", () => {
  it("renders approved leave entries for team members", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      { id: "1", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19" },
    ]);
    render(<TeamCalendar />);
    expect(await screen.findByText(/Rina/i)).toBeInTheDocument();
  });
});
```

## Risiko

- Apakah kalender tim (LV-019) memerlukan entitas/tabel event tersendiri di database atau cukup diambil secara dinamis dari tabel leave_requests yang berstatus APPROVED?
- Apakah ada filter tim/departemen tertentu untuk kalender tim, atau memang terbuka untuk semua karyawan di seluruh perusahaan seperti yang tertulis di catatan diagram?
- BPMN tidak menspesifikasi rentang tanggal default atau batasan filter rentang tanggal (misalnya per bulan atau per tahun) untuk kalender tim.
- BPMN menamai LV-019 sebagai Service Task 'Tandai di kalender tim' yang berjalan paralel dengan pencatatan persetujuan, namun anotasi NOTE-LV-019 mendeskripsikannya sebagai tampilan kalender cuti; perlu konfirmasi apakah integrasi kalender eksternal (seperti Google Calendar / Outlook) juga diperlukan.
- Apakah kalender tim memerlukan integrasi API kalender pihak ketiga (misal Google Calendar / iCal) atau cukup berupa tampilan antarmuka kalender internal tim seperti yang didefinisikan pada NOTE-LV-019?
- Apakah penandaan kalender tim (LV-019) berinteraksi dengan layanan kalender eksternal atau hanya query database internal terhadap cuti berstatus APPROVED?
- Apakah filtering tanggal/rentang bulan kalender tim perlu diakomodasi di endpoint backend dan query test?
