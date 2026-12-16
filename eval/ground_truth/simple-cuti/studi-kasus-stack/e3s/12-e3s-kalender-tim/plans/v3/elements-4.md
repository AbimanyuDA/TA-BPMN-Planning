# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_index.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration file 000003_team_calendar_index.up.sql untuk membuat index pada tabel leave_requests berdasarkan status APPROVED serta rentang tanggal (start_date, end_date), guna mengoptimalkan query kalender tim.

- Migrasi 000003_team_calendar_index.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_approved_calendar terbentuk di tabel leave_requests.

```sql
CREATE INDEX idx_leave_requests_approved_calendar ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_index.down.sql

Hapus indeks kalender tim pada rollback migrasi

Menambahkan migration file 000003_team_calendar_index.down.sql untuk menghapus indeks idx_leave_requests_approved_calendar.

- Migrasi rollback 000003_team_calendar_index.down.sql berhasil dieksekusi dan menghapus indeks terkait.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedByDateRange

Tambahkan method query cuti disetujui untuk kalender tim di Postgres Store

Menambahkan method ListApprovedByDateRange pada struct Store untuk mengambil daftar permohonan cuti dengan status APPROVED yang bersinggungan dengan rentang tanggal yang diberikan.

- Method ListApprovedByDateRange hanya mengembalikan data leave_requests dengan status APPROVED.
- Semua permohonan cuti yang bersinggungan dengan parameter rentang tanggal start dan end dikembalikan secara berurutan berdasarkan start_date.

```go
func (s Store) ListApprovedByDateRange(ctx context.Context, start, end string) ([]domain.LeaveRequest, error) {
	query := selectRequest + `
	WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
	ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, start, end)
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

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Review

Perbarui Service.Review untuk menandai kalender tim saat cuti disetujui

Perbarui alur Review di Service saat keputusan adalah DecisionApprove. Sesuai task LV-019 (Tandai di kalender tim) setelah persetujuan (GW-LV-SETUJU-SPLIT / JOIN), panggil metode penyimpanan atau pencatatan kalender tim (atau Store.MarkCalendar / update kalender) jika keputusan adalah disetujui.

- Ketika keputusan review adalah approve, sistem menandai atau mencatat permohonan cuti ke kalender tim.
- Jika operasi penandaan kalender gagal, fungsi Review mengembalikan error terkait.
- Jika keputusan bukan approve, proses penandaan kalender tidak dipanggil.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.MarkCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

## S5 [api] MODIFY frontend/lib/api.ts · getCalendarLeaveRequests

Tambahkan fungsi API client untuk mengambil data kalender cuti tim

Tambahkan fungsi client `getCalendarLeaveRequests` di api.ts untuk mendukung pemanggilan endpoint kalender cuti yang menampilkan cuti yang sudah disetujui per tanggal bagi seluruh karyawan sesuai LV-019.

- Fungsi `getCalendarLeaveRequests` terdefinisi dan memanggil endpoint GET /calendar dengan menyertakan actorId.
- Tipe kembalian sesuai dengan daftar LeaveRequest.

```typescript
/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui */
export function getCalendarLeaveRequests(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/calendar", actorId, { method: "GET" });
}
```

## S6 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang telah disetujui

Buat komponen UI TeamCalendar yang menerima daftar cuti (requests) dan merender daftar tanggal/jadwal cuti karyawan yang berstatus APPROVED sesuai catatan BPMN tugas LV-019.

- Komponen TeamCalendar merender heading 'Kalender Tim'.
- Hanya permintaan dengan status APPROVED yang muncul dalam daftar kalender tim.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approvedRequests = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approvedRequests.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approvedRequests.map((r) => (
            <li key={r.id} className="leave-calendar__item">
              <span className="leave-calendar__dates">{formatRange(r.startDate, r.endDate)}</span>
              <span className="leave-calendar__who">{r.employeeName} ({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-workspace.tsx

Tampilkan TeamCalendar di dalam workspace cuti

Impor TeamCalendar dan masukkan ke dalam layout LeaveWorkspace agar karyawan dan manajer dapat melihat cuti tim yang telah disetujui.

- Komponen TeamCalendar dimuat dan dirender di dalam halaman workspace cuti.
- TeamCalendar menerima daftar pengajuan cuti yang tersedia.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam render return LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-sidebar">
    <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
    <TeamCalendar requests={allRequests} />
  </div>
  <div className="leave-main">
    {/* panels */}
  </div>
</div>
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-calendar

Tambahkan aturan styling untuk komponen kalender tim

Tambahkan class CSS untuk .leave-calendar, .leave-calendar__list, .leave-calendar__item, dan variasinya untuk mendukung tampilan kalender tim.

- Class CSS .leave-calendar dan turunannya terdefinisi tanpa konflik gaya.
- Daftar item kalender tim memiliki pemisah garis dan tipografi yang konsisten dengan tema yang ada.

```css
.leave-calendar {
  display: grid;
  gap: 16px;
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
  flex-direction: column;
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-line);
}

.leave-calendar__item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.leave-calendar__dates {
  font-weight: 600;
  font-size: 0.875rem;
}

.leave-calendar__who {
  color: var(--color-ink-muted);
  font-size: 0.875rem;
}
```

## S9 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian TestSubmitThenApprove untuk memverifikasi pencatatan event kalender LV-019

Sesuaikan assertion pada TestSubmitThenApprove untuk memastikan bahwa setelah persetujuan cuti (approval), service task LV-019 ('Tandai di kalender tim') dijalankan secara paralel/bersama persetujuan sehingga log mencatat event LV-019 atau trace yang sesuai dari store.

- TestSubmitThenApprove berhasil dijalankan dan memverifikasi keberadaan trace LV-019 pada store.Log setelah proses approve.

```go
func TestSubmitThenApprove(t *testing.T) {
	// ... submit request ...
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	hasCalendarTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected LV-019 calendar entry in log, got: %+v", store.Log)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveMarksTeamCalendar

Tambahkan pengujian unit service untuk memastikan persetujuan memicu penandaan kalender tim

Tambahkan unit test baru TestApproveMarksTeamCalendar di application/service_test.go untuk memverifikasi pemanggilan method Approve menghasilkan penandaan pada kalender tim (LV-019) selain memperbarui status cuti menjadi APPROVED.

- Unit test TestApproveMarksTeamCalendar lolos ketika service.Approve dipanggil dan mencatat event trace LV-019 ke store.

```go
func TestApproveMarksTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	err = svc.Approve(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("unexpected approve error: %v", err)
	}
	found := false
	for _, log := range store.Log {
		if log.Trace == "LV-019" {
			found = true
			break
		}
	}
	if !found {
		t.Fatalf("expected trace LV-019 in store.Log, got %+v", store.Log)
	}
}
```

## Risiko

- BPMN mencantumkan task LV-019 'Tandai di kalender tim' tanpa rincian apakah kalender tim memerlukan tabel tersendiri atau cukup membaca view/query data cuti yang berstatus APPROVED.
- Apakah task LV-019 memerlukan integrasi layanan kalender pihak ketiga (seperti Google Calendar / Outlook) atau cukup pencatatan dalam data kalender internal sistem?
- Apakah pembatalan atau revisi cuti di masa depan akan memerlukan penghapusan/sinkronisasi ulang pada entri kalender tim?
- Apakah kalender tim memerlukan integrasi visual berbentuk kalender bulanan/grid hari (date picker/grid) atau cukup berupa daftar agenda rentang tanggal per karyawan?
- Apakah backend menyediakan endpoint terpisah untuk sinkronisasi kalender tim eksternal (misal iCal/Google Calendar) atau cukup memanfaatkan data dari daftar cuti yang ada?
- BPMN tidak merinci payload struktur data kalender tim atau apakah kegagalan sinkronisasi kalender harus membatalkan (rollback) status approval cuti.
