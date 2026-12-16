# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_team_calendar_indices.up.sql

Buat indeks untuk query kalender tim pada leave_requests

Menambahkan migration up baru yang membuat indeks parsial pada tabel leave_requests untuk mempercepat pencarian rentang tanggal cuti yang berstatus 'APPROVED' (kalender tim).

- Migration up berjalan sukses pada PostgreSQL tanpa error
- Index `idx_leave_requests_team_calendar` terbentuk pada tabel leave_requests untuk baris berstatus APPROVED

```sql
CREATE INDEX idx_leave_requests_team_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

## S2 [db] CREATE backend/migrations/000003_team_calendar_indices.down.sql

Hapus indeks kalender tim saat rollback migration

Menambahkan migration down baru untuk menghapus indeks `idx_leave_requests_team_calendar` jika migration di-rollback.

- Migration down berhasil dijalankan dan menghapus index `idx_leave_requests_team_calendar`

```sql
DROP INDEX IF EXISTS idx_leave_requests_team_calendar;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · ListApprovedByDateRange

Tambahkan method query untuk mengambil cuti yang disetujui pada rentang tanggal kalender

Implementasikan fungsi query pada Store PostgreSQL untuk mengambil semua pengajuan cuti yang disetujui (status = 'APPROVED') yang tumpang tindih dengan rentang tanggal tertentu (start_date <= to AND end_date >= from) beserta nama karyawan.

- Store memiliki method ListApprovedInPeriod yang mengeksekusi kueri leave_requests berstatus APPROVED
- Hanya data dengan status APPROVED yang dikembalikan oleh query
- Error scanning atau koneksi database ditangani dan di-wrap dengan baik

```go
func (s Store) ListApprovedInPeriod(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	query := selectRequest + ` WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1 ORDER BY r.start_date ASC`
	rows, err := s.Pool.Query(ctx, query, from, to)
	if err != nil {
		return nil, fmt.Errorf("query team calendar: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		var req domain.LeaveRequest
		var reviewerID, decidedAt any
		if err := rows.Scan(&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days, &req.Reason, &req.Status, &reviewerID, &req.ReviewNote, &req.CreatedAt, &decidedAt); err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Review

Tandai kalender tim saat persetujuan cuti pada Review usecase

Perbarui method Review pada Service untuk memanggil penandaan kalender tim (LV-019) ketika keputusan adalah persetujuan (DecisionApprove). Sesuai perubahan BPMN, setelah persetujuan dialirkan melalui parallel gateway GW-LV-SETUJU-SPLIT ke service task LV-019.

- Ketika Review dipanggil dengan decision DecisionApprove, data kalender tim ditandai untuk rentang tanggal cuti yang disetujui
- Jika penandaan kalender tim gagal, Review mengembalikan error
- Ketika Review dipanggil dengan penolakan (Reject), pemanggilan penandaan kalender tim tidak dijalankan

```go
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
```

## S5 [api] MODIFY frontend/lib/api.ts · getCalendarEvents

Tambahkan endpoint client untuk mengambil data kalender tim

Tambahkan fungsi pemanggilan API frontend `getTeamCalendar` atau sejenisnya pada frontend/lib/api.ts untuk mendukung visualisasi cuti yang telah disetujui per tanggal untuk semua karyawan sesuai catatan LV-019.

- Fungsi getTeamCalendar mengirimkan request GET ke endpoint kalender dengan otentikasi actorId
- Fungsi mengembalikan array data cuti karyawan yang berstatus disetujui

```typescript
/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui */
export function getTeamCalendar(actorId: string, month: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>(`/calendar?month=${encodeURIComponent(month)}`, actorId, { method: "GET" });
}
```

## S6 [ui] CREATE frontend/features/leave/team-calendar.tsx · TeamCalendar

Buat komponen kalender tim untuk menampilkan cuti yang disetujui

Implementasikan komponen `TeamCalendar` yang memfilter pengajuan cuti dengan status `APPROVED` dan menampilkannya per tanggal / rentang tanggal beserta nama karyawan untuk semua anggota tim sesuai catatan tugas LV-019.

- Komponen `TeamCalendar` hanya me-render cuti dengan status `APPROVED`.
- Komponen menampilkan nama karyawan (`employeeName`), rentang tanggal (`formatRange`), dan jumlah hari (`days`).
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
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approvedRequests.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui di kalender.</p>
      ) : (
        <ul className="team-calendar__list">
          {approvedRequests.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <span className="team-calendar__who">{r.employeeName}</span>
              <span className="team-calendar__range">{formatRange(r.startDate, r.endDate)}</span>
              <span className="leave-muted">({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S7 [style] MODIFY frontend/features/leave/leave.css · .team-calendar

Tambahkan gaya CSS untuk tampilan kalender tim

Tambahkan aturan styling untuk `.team-calendar`, `.team-calendar__list`, `.team-calendar__item`, `.team-calendar__who`, dan `.team-calendar__range` agar konsisten dengan desain kartu dan tipografi fitur cuti.

- Daftar item kalender tim memiliki pemisah garis border dan layout flex yang rapi.
- Elemen teks menggunakan variabel warna yang telah ada (`--color-ink`, `--color-accent`, `--color-line`).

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
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
  font-size: 0.9375rem;
}

.team-calendar__item:last-child {
  border-bottom: 0;
}

.team-calendar__who {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__range {
  color: var(--color-accent);
}
```

## S8 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui asersi log event persetujuan untuk menyertakan pencatatan kalender LV-019

Sesuaikan ekspektasi store.Log pada TestSubmitThenApprove. Dengan penambahan service task paralel LV-019 ('Tandai di kalender tim'), proses persetujuan mencatat trace LV-019 di samping event persetujuan LV-003.

- TestSubmitThenApprove memverifikasi bahwa endpoint approve menghasilkan trace LV-019 pada store log
- Pengujian berhasil dan lulus tanpa kegagalan assertion store.Log

```go
func TestSubmitThenApprove(t *testing.T) {
	// ... submit request ...
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 3 {
		t.Fatalf("want at least 3 events, got %+v", store.Log)
	}
	hasCalendarTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected trace LV-019 in log: %+v", store.Log)
	}
}
```

## S9 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveRecordsCalendarEntry

Tambahkan pengujian unit service untuk memastikan pencatatan kalender tim saat cuti disetujui

Buat fungsi pengujian baru di application/service_test.go yang memvalidasi eksekusi Approve() pada permohonan cuti menghasilkan penandaan kalender tim (task LV-019).

- TestApproveRecordsCalendarEntry memverifikasi bahwa pemanggilan Approve mencatat event dengan trace LV-019
- Pengujian service_test.go lolos secara keseluruhan

```go
func TestApproveRecordsCalendarEntry(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}

	approved, err := svc.Approve(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("unexpected approve error: %v", err)
	}
	if approved.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED status, got %s", approved.Status)
	}

	hasTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			hasTrace = true
			break
		}
	}
	if !hasTrace {
		t.Fatalf("expected calendar event LV-019, got: %+v", store.Log)
	}
}
```

## Risiko

- Apakah tugas LV-019 'Tandai di kalender tim' membutuhkan persistensi entitas kalender/event eksternal tersendiri atau cukup membaca langsung data cuti berstatus APPROVED dari tabel leave_requests?
- Apakah penandaan kalender tim (LV-019) berupa integrasi kalender eksternal (misal Google Calendar / iCal) atau sekadar query / tabel proyeksi internal berdasarkan status cuti yang sudah Approved?
- Apakah kalender tim perlu disajikan dalam format grid kalender bulanan interaktif atau daftar agenda cuti disetujui sudah mencukupi kebutuhan pengguna?
- Format representasi atau struktur data entri kalender tim belum didefinisikan secara eksplisit dalam BPMN selain catatan deskriptif bahwa kalender menampilkan cuti per tanggal untuk semua karyawan.
