# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks kalender tim untuk pencarian cuti disetujui

Menambahkan indeks komposit pada tabel leave_requests untuk mempercepat query kalender tim berdasarkan status APPROVED dan rentang tanggal (start_date, end_date).

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi tanpa error
- Indeks idx_leave_requests_calendar terdaftar di tabel leave_requests

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim

Menghapus indeks idx_leave_requests_calendar saat rollback migrasi.

- Migrasi 000003_team_calendar_index.down.sql berhasil dijalankan dan menghapus indeks

```sql
DROP INDEX IF EXISTS idx_leave_requests_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.ListApprovedByDateRange

Tambahkan metode query cuti yang disetujui per rentang tanggal

Implementasikan fungsi ListApprovedByDateRange pada Store untuk mengambil daftar permohonan cuti berstatus APPROVED yang beririsan dengan rentang tanggal kalender tertentu.

- Metode ListApprovedByDateRange mengembalikan daftar cuti dengan status APPROVED dalam rentang tanggal yang diminta
- Mengembalikan error yang sesuai jika eksekusi query PostgreSQL gagal

```go
func (s Store) ListApprovedByDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + ` WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1 ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("list approved leave requests: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt, &req.DecidedAt); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Review

Perbarui alur persetujuan cuti untuk mendukung penandaan kalender tim

Perbarui fungsi Review pada Service sehingga ketika keputusan adalah persetujuan (domain.DecisionApprove), proses paralel atau pencatatan kalender tim (LV-019: 'Tandai di kalender tim') dijalankan bersamaan/setelah status keputusan disimpan.

- Ketika permintaan cuti disetujui (DecisionApprove), pemanggilan penandaan kalender tim LV-019 berhasil dijalankan.
- Ketika keputusan adalah penolakan (DecisionReject), penandaan kalender tim tidak dijalankan.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.MarkTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

## S5 [api] CREATE backend/internal/leave/adapter/http/calendar_handler.go · teamCalendar

Buat endpoint API untuk membaca data kalender tim cuti karyawan

Menambahkan HTTP handler baru untuk mengembalikan data cuti yang telah disetujui per tanggal bagi seluruh karyawan sesuai kebutuhan task LV-019 (Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan).

- Endpoint GET untuk kalender tim merespons status 200 OK dengan daftar cuti yang disetujui.
- Mengembalikan error yang sesuai jika aktor tidak memiliki izin atau terjadi kesalahan internal.

```go
package http

import (
	"net/http"
)

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	events, err := h.Service.TeamCalendar(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": events})
}
```

## S6 [api] MODIFY frontend/lib/api.ts · getTeamCalendar

Tambahkan fungsi client API frontend untuk kalender tim

Tambahkan fungsi getTeamCalendar pada lib/api.ts untuk memanggil endpoint kalender tim.

- Fungsi getTeamCalendar mengirimkan request GET ke endpoint '/team-calendar' dengan header actorId yang sesuai.
- Mengembalikan daftar LeaveRequest yang telah disetujui.

```typescript
/** LV-019 Tandai di kalender tim - Ambil jadwal cuti tim yang disetujui */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/team-calendar", actorId, { method: "GET" });
}
```

## S7 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Tampilkan kalender cuti tim untuk permintaan yang sudah disetujui

Buat komponen TeamCalendar yang menerima daftar cuti (requests), menyaring permintaan yang berstatus APPROVED, dan menampilkannya terurut berdasarkan tanggal mulai untuk semua karyawan sesuai catatan LV-019.

- Hanya permintaan cuti dengan status APPROVED yang muncul di dalam kalender tim.
- Menampilkan nama karyawan, rentang tanggal, dan jumlah hari untuk setiap entri cuti yang disetujui.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests
    .filter((r) => r.status === "APPROVED")
    .sort((a, b) => a.startDate.localeCompare(b.startDate));

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <div className="team-calendar__date">{formatRange(r.startDate, r.endDate)}</div>
              <div className="team-calendar__person">{r.employeeName} ({r.days} hari)</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .team-calendar__list

Tambahkan gaya CSS untuk tampilan kalender tim

Tambahkan kelas gaya .team-calendar__list, .team-calendar__item, .team-calendar__date, dan .team-calendar__person di leave.css untuk mendukung rendering komponen kalender tim.

- Elemen kalender tim tertata rapi sesuai layout token variabel CSS yang sudah ada.
- Item kalender terakhir tidak memiliki garis bawah pemisah (border-bottom: 0).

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

.team-calendar__date {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__person {
  color: var(--color-ink-muted);
}
```

## S9 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveMarksCalendarAndRecordsTrace

Tambah unit test untuk verifikasi penandaan kalender saat persetujuan cuti

Tambahkan skenario pengujian pada Service.Approve untuk memastikan bahwa ketika permintaan cuti disetujui, event atau trace terkait penandaan di kalender tim (LV-019) tercatat ke dalam log/store sesuai alur percabangan paralel sistem.

- TestApproveMarksCalendarAndRecordsTrace lulus saat dijalankan dengan `go test ./backend/internal/leave/application/...`
- store.Log memuat entri dengan Trace bernilai 'LV-019' setelah eksekusi Approve

```go
func TestApproveMarksCalendarAndRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	approved, err := svc.Approve(context.Background(), "e-budi", got.ID)
	if err != nil {
		t.Fatalf("approve failed: %v", err)
	}
	if approved.Status != domain.StatusApproved {
		t.Fatalf("want status APPROVED, got %v", approved.Status)
	}

	hasCalendarTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("want LV-019 in store.Log, got %+v", store.Log)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui assertion TestSubmitThenApprove untuk mencakup trace kalender

Sesuaikan pengujian TestSubmitThenApprove di handler_test.go agar memeriksa bertambahnya log trace dari task LV-019 ('Tandai di kalender tim') selain LV-003 saat endpoint approve dipanggil.

- TestSubmitThenApprove berhasil lolos tanpa kegagalan assertion `unexpected events`
- Trace 'LV-019' terverifikasi ada di dalam store.Log pada endpoint POST /api/v1/leave-requests/{id}/approve

```go
	// ... pemanggilan call approve tetap sama ...
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	// Memastikan log mencakup LV-003 dan LV-019
	traces := make(map[string]bool)
	for _, l := range store.Log {
		traces[l.Trace] = true
	}
	if !traces["LV-003"] || !traces["LV-019"] {
		t.Fatalf("missing expected traces LV-003 or LV-019: %+v", store.Log)
	}
```

## Risiko

- BPMN tidak menspesifikasikan apakah 'Tandai di kalender tim' memerlukan tabel eksternal kalender khusus (misal integrasi Google/Outlook Calendar atau tabel terpisah team_calendar_entries) atau hanya berupa query view/read-model terhadap cuti berstatus APPROVED.
- BPMN tidak menjelaskan apakah penandaan kalender tim (LV-019) mengintegrasikan layanan pihak ketiga (seperti Google Calendar/Outlook) atau hanya menyimpan entri kalender internal di database Simple Cuti.
- BPMN tidak mendefinisikan penanganan kegagalan jika penandaan kalender tim gagal ketika status cuti sudah disimpan.
- Apakah kalender tim memerlukan integrasi API khusus/eksternal kalender (misal Google Calendar/iCal) atau cukup agregasi UI dari data permintaan cuti yang berstatus disetujui?
- Apakah tugas penandaan kalender tim (LV-019) dieksekusi secara sinkron atau asinkron di dalam sistem belum dispesifikasikan secara detail pada model proses BPMN.
