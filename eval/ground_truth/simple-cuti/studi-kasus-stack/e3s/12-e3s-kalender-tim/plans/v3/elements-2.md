# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan indeks pada kolom status, start_date, dan end_date di tabel leave_requests untuk mempercepat pencarian data cuti yang disetujui (APPROVED) berdasarkan rentang tanggal kalender.

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_approved_calendar terbentuk pada tabel leave_requests dengan kondisi WHERE status = 'APPROVED'.

```sql
CREATE INDEX idx_leave_requests_approved_calendar ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim pada rollback

Menghapus indeks idx_leave_requests_approved_calendar jika migrasi dibatalkan/di-rollback.

- Migrasi 000003_team_calendar_index.down.sql berhasil dieksekusi dan menghapus indeks idx_leave_requests_approved_calendar.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedCalendar

Tambahkan method query untuk mengambil cuti kalender tim

Menambahkan method ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) pada Store untuk membaca data cuti karyawan berstatus APPROVED yang beririsan dengan rentang tanggal kalender.

- Method ListApprovedCalendar mengembalikan semua entri cuti berstatus APPROVED dalam rentang tanggal yang diminta.
- Entri cuti yang berstatus selain APPROVED tidak ikut termuat.

```go
func (s Store) ListApprovedCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("query calendar leave requests: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := scanRequest(rows, &req); err != nil {
			return nil, err
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service.TeamCalendar

Tambahkan method TeamCalendar pada application service

Tambahkan method pada application Service untuk mengambil daftar cuti yang telah disetujui dalam rentang tanggal tertentu atau secara keseluruhan untuk kalender tim sesuai tugas LV-019.

- Method Service.TeamCalendar mengembalikan daftar domain.LeaveRequest dengan status disetujui
- Error dikembalikan jika pemanggilan ke Store mengalami kegagalan

```go
// TeamCalendar retrieves approved leave requests for the team calendar (LV-019).
func (s Service) TeamCalendar(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	return s.Store.ListApprovedBetween(ctx, from, to)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.teamCalendar

Tambahkan endpoint HTTP handler untuk kalender tim

Tambahkan handler HTTP baru pada struct Handler untuk melayani permintaan kalender tim yang menampilkan cuti yang sudah disetujui per tanggal bagi semua karyawan.

- Endpoint merespons 200 OK dengan list cuti yang disetujui saat parameter tanggal valid
- Endpoint merespons error Bad Request / ErrBadDate saat format tanggal salah

```go
func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	fromStr := r.URL.Query().Get("from")
	toStr := r.URL.Query().Get("to")
	from, err1 := time.Parse(time.DateOnly, fromStr)
	to, err2 := time.Parse(time.DateOnly, toStr)
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	events, err := h.Service.TeamCalendar(r.Context(), from, to)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": events})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan client API frontend untuk kalender tim

Tambahkan fungsi pemanggil API di frontend/lib/api.ts untuk mengambil data kalender tim berdasarkan rentang tanggal.

- Fungsi getTeamCalendar mengirimkan request GET ke endpoint kalender tim dengan query param from dan to
- Mengembalikan daftar LeaveRequest bertipe Promise

```typescript
/** LV-019 Tandai di kalender tim */
export function getTeamCalendar(actorId: string, from: string, to: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/calendar?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`, actorId, {
    method: "GET",
  });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Buat komponen React `TeamCalendar` yang menerima daftar cuti `requests: LeaveRequest[]`. Filter data cuti yang berstatus `APPROVED` dan tampilkan nama karyawan serta rentang tanggalnya dalam bentuk daftar kalender tim sesuai catatan tugas LV-019.

- Komponen `TeamCalendar` hanya merender item permintaan cuti dengan status `APPROVED`.
- Menampilkan nama karyawan, rentang tanggal formatRange, dan jumlah hari.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");
  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar-list">
          {approved.map((r) => (
            <li key={r.id} className="leave-calendar-item">
              <span className="leave-calendar-item__who">{r.employeeName}</span>
              <span className="leave-muted">{formatRange(r.startDate, r.endDate)} ({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk tampilan kalender tim

Tambahkan class CSS `.leave-calendar-list`, `.leave-calendar-item`, dan `.leave-calendar-item__who` ke dalam `frontend/features/leave/leave.css` mengikuti gaya desain komponen review dan list yang sudah ada.

- Class CSS `.leave-calendar-list` dan `.leave-calendar-item` terdefinisi di `leave.css`.
- Setiap item kalender memiliki garis pemisah border-bottom kecuali item terakhir.

```css
.leave-calendar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
}

.leave-calendar-item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.leave-calendar-item__who {
  font-weight: 600;
  color: var(--color-ink);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan TeamCalendar ke dalam LeaveWorkspace

Impor `TeamCalendar` ke dalam `leave-workspace.tsx` dan tampilkan di grid layout bersama form pengajuan, review panel, dan daftar riwayat cuti.

- Komponen `TeamCalendar` dipanggil dalam `LeaveWorkspace` dengan prop `requests`.
- Halaman tetap menampilkan layout grid tanpa error.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam render return LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-col-side">
    <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
    <TeamCalendar requests={requests} />
  </div>
  <div className="leave-col-main">
    {/* panels */}
  </div>
</div>
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveMarksCalendar

Tambah pengujian unit untuk eksekusi LV-019 saat persetujuan cuti

Tambahkan unit test di service_test.go untuk memverifikasi bahwa saat permohonan cuti disetujui, event atau trace terkait LV-019 ('Tandai di kalender tim') dicatat bersamaan dengan trace persetujuan sesuai gateway paralel GW-LV-SETUJU-SPLIT / GW-LV-SETUJU-JOIN.

- TestApproveMarksCalendar berhasil dijalankan dan lulus saat Service.Approve memicu trace LV-019
- store.Log memuat pencatatan eksekusi aktivitas LV-019

```go
func TestApproveMarksCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	got, err := svc.Approve(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("approve failed: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED, got %v", got.Status)
	}
	hasCalendarTrace := false
	for _, log := range store.Log {
		if log.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected trace LV-019 in log, got %+v", store.Log)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui assertion log event persetujuan pada handler_test.go

Perbarui TestSubmitThenApprove untuk memperhitungkan pencatatan aktivitas task kalender tim LV-019 yang dijalankan bersamaan dengan persetujuan cuti.

- TestSubmitThenApprove lulus saat memanggil endpoint approve
- Assert memeriksa keberadaan trace 'LV-019' tanpa gagal karena perubahan jumlah log

```go
	// Verifikasi setelah POST /api/v1/leave-requests/{id}/approve
	var traces []string
	for _, l := range store.Log {
		traces = append(traces, l.Trace)
	}
	hasApprove := false
	hasCalendar := false
	for _, tr := range traces {
		if tr == "LV-003" { hasApprove = true }
		if tr == "LV-019" { hasCalendar = true }
	}
	if !hasApprove || !hasCalendar {
		t.Fatalf("want traces LV-003 and LV-019, got: %+v", traces)
	}
```

## Risiko

- BPMN tidak menspesifikasikan apakah 'Tandai di kalender tim' memerlukan integrasi dengan layanan kalender eksternal (seperti Google Calendar atau Microsoft Outlook) atau cukup berupa entitas query kalender internal berbasis data cuti yang sudah disetujui.
- Apakah LV-019 memerlukan integrasi ke penyedia kalender eksternal (misalnya Google Calendar / Outlook API) atau hanya sebatas query dan penyimpanan kalender internal di database aplikasi?
- Apakah kalender tim memerlukan endpoint API khusus untuk data kalender atau cukup mengambil data dari daftar cuti yang sudah ada di workspace?
- Apakah penandaan kalender tim (LV-019) memerlukan entitas/tabel basis data tersendiri untuk kalender atau hanya berupa event log/proyeksi per tanggal?
