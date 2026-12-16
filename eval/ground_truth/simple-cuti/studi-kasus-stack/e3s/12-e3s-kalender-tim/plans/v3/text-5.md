# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat migrasi indeks untuk mendukung pencarian kalender tim

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mengoptimalkan kueri cuti yang disetujui (APPROVED) pada rentang tanggal kalender tim.

- Migrasi 000003_team_calendar_indices.up.sql dapat dieksekusi tanpa galat pada database PostgreSQL
- Indeks idx_leave_requests_approved_dates terbentuk di tabel leave_requests dengan filter status 'APPROVED'

```sql
CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date)
    WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Buat migrasi rollback untuk indeks kalender tim

Menyediakan instruksi drop index untuk indeks kalender tim saat dilakukan migrasi rollback.

- Migrasi 000003_team_calendar_indices.down.sql berhasil dijalankan dan menghapus indeks idx_leave_requests_approved_dates tanpa galat

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedInRange

Tambahkan method query untuk mengambil data cuti yang disetujui dalam rentang tanggal

Tambahkan method ListApprovedInRange (atau sejenisnya) pada Store postgres untuk mengambil cuti karyawan berstatus 'APPROVED' yang beririsan dengan rentang tanggal tertentu, join dengan tabel employees untuk nama karyawan.

- Method ListApprovedInRange mengembalikan daftar permohonan cuti yang statusnya APPROVED dan beririsan dengan parameter tanggal start dan end
- Error kueri ditangani dan dibungkus dengan keterangan error yang sesuai konteks

```go
func (s Store) ListApprovedInRange(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED'
	  AND r.start_date <= $2
	  AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, start, end)
	if err != nil {
		return nil, fmt.Errorf("query approved leaves: %w", err)
	}
	defer rows.Close()
	return scanRequests(rows)
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · CalendarService

Tambahkan method atau query kalender tim pada application service

Tambahkan method TeamCalendar pada Service untuk mendukung LV-019 (Tandai di kalender tim / Kalender tim menampilkan cuti yang sudah disetujui per tanggal). Method ini memanggil store untuk mengambil semua permintaan cuti berstatus approved.

- Method TeamCalendar mengembalikan daftar LeaveRequest dengan status approved dari store.
- Aktor yang tidak valid akan mengembalikan error otorisasi/aktor.

```go
// TeamCalendar retrieves all approved leaves for the team calendar (LV-019).
func (s Service) TeamCalendar(ctx context.Context, actorID string) ([]domain.LeaveRequest, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	return s.Store.ApprovedRequests(ctx)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · calendar

Tambahkan endpoint HTTP handler untuk kalender tim

Daftarkan rute GET /calendar (atau /leave-requests/calendar) dan buat fungsi handler calendar untuk melayani LV-019, mengembalikan daftar cuti yang telah disetujui dalam bentuk JSON.

- Request GET ke endpoint kalender mengembalikan status HTTP 200 dengan payload JSON berisi daftar cuti disetujui.
- Error otentikasi/internal ditangani menggunakan helper fail.

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	items, err := h.Service.TeamCalendar(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan client function getTeamCalendar untuk kalender tim

Tambahkan pemanggilan client API getTeamCalendar yang melakukan fetch ke endpoint kalender tim.

- getTeamCalendar memanggil fungsi helper api dengan path /calendar dan method GET.
- Mengembalikan Promise bertipe LeaveRequest[].

```ts
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/calendar", actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Buat komponen UI TeamCalendar yang menerima daftar permintaan cuti (LeaveRequest[]), memfilter permintaan dengan status 'APPROVED' sesuai anotasi LV-019/NOTE-LV-019 ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'), dan menampilkannya dalam format daftar per tanggal.

- Komponen merender judul 'Kalender Tim'.
- Hanya permintaan dengan status APPROVED yang ditampilkan dalam daftar.
- Menampilkan nama karyawan, rentang tanggal, dan jumlah hari cuti.
- Menampilkan teks 'Belum ada cuti yang disetujui.' bila daftar kosong.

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
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <span className="team-calendar__who">{r.employeeName}</span>
              <span className="team-calendar__dates">{formatRange(r.startDate, r.endDate)} ({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .team-calendar

Tambahkan gaya CSS untuk tampilan kalender tim

Tambahkan selector class .team-calendar, .team-calendar__list, .team-calendar__item, .team-calendar__who, dan .team-calendar__dates ke dalam file leave.css mengikuti token gaya dan pola CSS yang sudah ada.

- Class CSS .team-calendar__list, .team-calendar__item, .team-calendar__who, dan .team-calendar__dates tersedia dan terdefinisi dengan rapi.
- Border pemisah pada item kalender tidak muncul pada elemen terakhir.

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
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.team-calendar__item:last-child {
  border-bottom: 0;
}

.team-calendar__who {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__dates {
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Sematkan TeamCalendar pada halaman utama pengelolaan cuti

Impor TeamCalendar dari ./team-calendar dan letakkan komponen tersebut di dalam LeaveWorkspace sehingga tim dapat melihat daftar cuti yang telah disetujui oleh manajer.

- Komponen TeamCalendar berhasil diimpor dan dirender di dalam LeaveWorkspace.
- Daftar cuti otomatis terbarui ketika ada permintaan cuti yang disetujui.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam render return LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-grid__sidebar">
    <LeaveRequestForm actorId={actor.id} onSubmitted={handleSubmitted} />
    <TeamCalendar requests={allRequests} />
  </div>
  <div className="leave-grid__main">
    {/* panels */}
  </div>
</div>
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui assertion TestSubmitThenApprove dan tambahkan pengujian endpoint kalender tim

Sesuaikan ekspektasi event log pada TestSubmitThenApprove karena persetujuan cuti kini memicu aktivitas paralel tanda kalender tim (LV-019) selain pencatatan persetujuan (LV-003). Tambahkan juga pengujian pemanggilan GET /api/v1/team-calendar untuk memastikan cuti yang disetujui muncul di kalender.

- TestSubmitThenApprove memverifikasi pencatatan event LV-003 dan LV-019 setelah persetujuan cuti
- Endpoint GET /api/v1/team-calendar merespons 200 OK dengan daftar cuti yang disetujui

```go
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}

	code, body = call(t, h, "GET", "/api/v1/team-calendar", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("team calendar: %d %v", code, body)
	}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveRecordsCalendarEntry

Tambahkan unit test untuk pemrosesan kalender tim saat persetujuan cuti

Tambahkan test case pada service_test.go yang memverifikasi bahwa method Approve pada Service mencatat jejak trace LV-019 (atau mengupdate kalender tim) dan method GetTeamCalendar mengembalikan entri cuti yang disetujui untuk semua karyawan.

- Pengujian memastikan pemanggilan Approve membuat entri yang dapat diambil oleh GetTeamCalendar
- Semua pengujian pada backend/internal/leave/application lulus tanpa error

```go
func TestApproveUpdatesTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Approve(context.Background(), "e-budi", req.ID, ApproveInput{Notes: "ok"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	events, err := svc.GetTeamCalendar(context.Background(), "e-rina")
	if err != nil || len(events) == 0 {
		t.Fatalf("expected calendar entries, got %v, err: %v", events, err)
	}
}
```

## S12 [test] CREATE frontend/features/leave/team-calendar.test.tsx

Buat pengujian komponen antarmuka kalender tim

Buat berkas tes unit untuk komponen kalender tim guna memastikan daftar cuti yang telah disetujui dirender dengan benar per tanggal untuk semua karyawan sesuai NOTE-LV-019.

- Komponen TeamCalendar berhasil memanggil getTeamCalendar dan merender data cuti karyawan yang disetujui
- Tes lulus saat dijalankan dengan vitest

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

describe("TeamCalendar", () => {
  it("renders approved leave entries for employees", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      { id: "r1", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19", status: "APPROVED" }
    ]);
    render(<TeamCalendar actorId="e-rina" />);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
  });
});
```

## Risiko

- BPMN mendefinisikan task LV-019 sebagai Service Task 'Tandai di kalender tim' paralel dengan 'Catat cuti disetujui'. Perlu dipastikan apakah penandaan kalender tim membutuhkan tabel/entitas persistensi tersendiri (misalnya integrasi kalender eksternal atau tabel calendar_events) atau cukup membaca leave_requests yang berstatus APPROVED.
- BPMN tidak menspesifikasikan apakah kalender tim memerlukan rentang tanggal tertentu (misalnya query filter bulan/tahun) atau menampilkan seluruh cuti yang disetujui.
- BPMN menyebutkan LV-019 sebagai service task 'Tandai di kalender tim'. Apakah sistem memerlukan sinkronisasi kalender eksternal (misal Google Calendar / Outlook iCal) atau cukup representasi tampilan UI kalender tim di aplikasi?
- Apakah kalender tim memerlukan filter berdasarkan rentang bulan/tahun tertentu saat memuat entri cuti, karena BPMN belum merinci parameter query untuk LV-019?
