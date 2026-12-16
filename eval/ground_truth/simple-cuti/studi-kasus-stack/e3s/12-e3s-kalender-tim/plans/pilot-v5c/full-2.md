# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:10 UTC

## Ringkasan

Rencana perubahan ini menambahkan blok paralel XOR-AND saat pengajuan cuti disetujui, yang terdiri dari pencatatan persetujuan dan tugas baru 'Tandai di kalender tim'. Perubahan mencakup skema basis data baru untuk tabel kalender tim, modifikasi transaksi penyimpanan keputusan persetujuan, penambahan endpoint GET /team-calendar, serta komponen UI kalender tim dan pengujiannya.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penandaan di kalender tim memerlukan integrasi kalender eksternal (misal Google Calendar / Outlook) atau cukup tampilan kalender internal di dalam aplikasi?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | - | S1, S4, S5, S6 | S7, S8, S9 | S11, S12, S13, S14 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5, S6 | S7, S8, S9, S10 | S11, S12, S15 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi tabel team_calendar_entries untuk menyimpan jadwal cuti tim yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 100%

Buat file migrasi 000003_team_calendar.up.sql yang mendefinisikan tabel `team_calendar_entries` untuk menyimpan tanggal cuti disetujui bagi setiap karyawan. Tabel memiliki relasi foreign key ke `leave_requests(id)` dengan ON DELETE CASCADE dan `employees(id)`. Berikan constraint UNIQUE `(employee_id, date)` untuk menghindari duplikasi tanggal cuti bagi karyawan yang sama, serta buat index pada kolom `date` untuk mempercepat query pencarian rentang tanggal kalender tim.

**Alasan:** Sesuai dengan perubahan C4 (ACTIVITY_ADDED 'Tandai di kalender tim'), sistem perlu menyimpan jadwal cuti yang sudah disetujui per tanggal untuk semua karyawan. Skema baru ini memenuhi checklist db.result.

```sql
CREATE TABLE team_calendar_entries (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date        DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_team_calendar_employee_date UNIQUE (employee_id, date)
);

CREATE INDEX idx_team_calendar_date ON team_calendar_entries (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Tabel team_calendar_entries terbentuk dengan kolom id, request_id, employee_id, date, dan created_at.
- Constraint unik pada pasangan (employee_id, date) dan indeks pada kolom date terbentuk dengan benar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk mengeksekusi transisi status APPROVED dan penandaan kalender tim secara atomik

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui method `SaveDecision` di `backend/internal/leave/adapter/postgres/store.go`. Di dalam transaksi atomik `pgx.BeginFunc`: (1) Jalankan transisi status dokumen leave_requests dari 'SUBMITTED' ke status baru ('APPROVED' atau 'REJECTED'), menolak dan mengembalikan `domain.ErrConflict` jika status dokumen saat ini bukan 'SUBMITTED'; (2) Jika status yang dimasuki adalah 'APPROVED', lakukan penandaan kalender tim dengan melakukan INSERT ke tabel `team_calendar_entries` untuk semua tanggal dari `req.StartDate` hingga `req.EndDate` menggunakan PostgreSQL `generate_series`, serta mencatat event audit terpisah dengan trace `domain.TraceCalendar` ('LV-019') atau menyertakannya bersama event keputusan; (3) Tulis event log keputusan ke tabel `leave_events` dengan trace `TraceApprove` ('LV-003') atau `TraceReject` ('LV-004'). Jika salah satu operasi gagal, seluruh transaksi di-rollback.

**Alasan:** Sesuai dengan perubahan C3 (STACK_FORMED: XOR-AND stack) dan C4 (ACTIVITY_ADDED), cabang 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus dieksekusi secara atomik dalam satu transaksi database tanpa parsial berhasil. Dokumen bertransisi keluar dari status 'SUBMITTED' dan masuk ke status 'APPROVED'. Hal ini menyelesaikan checklist state.sync_all dan state.transition.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		if req.Status == domain.StatusApproved {
			_, err = tx.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, employee_id, date, created_at)
SELECT $1::uuid, $2, d::date, $4
FROM generate_series($3::date, $5::date, interval '1 day') AS d
ON CONFLICT (employee_id, date) DO NOTHING`, req.ID, req.EmployeeID, req.StartDate, req.DecidedAt, req.EndDate)
		if err != nil {
				return fmt.Errorf("mark team calendar: %w", err)
			}
			if err := event(ctx, tx, req.ID, req.ReviewerID, domain.TraceCalendar, req.Status, req); err != nil {
				return err
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Status dokumen pada tabel leave_requests bertransisi dari 'SUBMITTED' ke 'APPROVED' saat disetujui.
- Permintaan ditolak dengan domain.ErrConflict apabila dokumen tidak berada dalam status 'SUBMITTED'.
- Setiap hari dari StartDate sampai EndDate tercatat di team_calendar_entries saat persetujuan berhasil.
- Event log untuk persetujuan (TraceApprove) dan penandaan kalender (TraceCalendar) tersimpan secara atomik dalam transaksi yang sama.
- Jika penambahan entri kalender tim gagal, perubahan status permohonan dibatalkan (rollback).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Implementasikan method CalendarEntries pada Store PostgreSQL untuk membaca entri kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Tambahkan method `CalendarEntries(ctx context.Context, start, end string) ([]domain.TeamCalendarEntry, error)` pada struct `Store` di `backend/internal/leave/adapter/postgres/store.go`. Method ini melakukan query JOIN antara `team_calendar_entries` dan `employees` untuk mengambil `id`, `request_id`, `employee_id`, `name AS employee_name`, `date`, dan `created_at`. Query mendukung filter opsional `date >= $1` (jika start diisi) dan `date <= $2` (jika end diisi), diurutkan berdasarkan `date ASC, employee_name ASC`.

**Alasan:** Sesuai kebutuhan C4 dan kontrak Store interface di layer application, data kalender tim yang dihasilkan oleh service task 'Tandai di kalender tim' harus dapat dibaca kembali untuk ditampilkan kepada seluruh karyawan.

```go
func (s Store) CalendarEntries(ctx context.Context, start, end string) ([]domain.TeamCalendarEntry, error) {
	query := `
SELECT c.id, c.request_id::text, c.employee_id, e.name, c.date::text, c.created_at
FROM team_calendar_entries c
JOIN employees e ON e.id = c.employee_id
WHERE ($1 = '' OR c.date >= $1::date)
  AND ($2 = '' OR c.date <= $2::date)
ORDER BY c.date ASC, e.name ASC`
	rows, err := s.Pool.Query(ctx, query, start, end)
	if err != nil {
		return nil, fmt.Errorf("list calendar entries: %w", err)
	}
	defer rows.Close()
	var entries []domain.TeamCalendarEntry
	for rows.Next() {
		var item domain.TeamCalendarEntry
		if err := rows.Scan(&item.ID, &item.RequestID, &item.EmployeeID, &item.EmployeeName, &item.Date, &item.CreatedAt); err != nil {
			return nil, fmt.Errorf("scan calendar entry: %w", err)
		}
		entries = append(entries, item)
	}
	return entries, rows.Err()
}
```

**Kriteria penerimaan:**

- Method CalendarEntries mengembalikan slice domain.TeamCalendarEntry beserta nama karyawan.
- Filter tanggal start dan end diterapkan dengan benar saat parameter disediakan.
- Mengembalikan slice kosong (bukan nil) jika belum ada data entri cuti yang disetujui.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S4. Tambah konstanta trace BPMN untuk penandaan kalender tim dan perbarui model/metode terkait

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceCalendar = "LV-019" yang merepresentasikan elemen BPMN service task 'Tandai di kalender tim'. Definisikan juga tipe TeamCalendarEntry sebagai representasi domain untuk item kalender tim yang disetujui (memuat RequestID, EmployeeID, EmployeeName, Date).

**Alasan:** Sesuai BPMN, task 'Tandai di kalender tim' ditambahkan (LV-019) dan berjalan bersama pencatatan persetujuan. Identifier trace dibutuhkan agar setiap penandaan pada leave_events dan entri audit merujuk ke elemen BPMN yang tepat.

```go
// BPMN element ids written to leave_events...
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

type TeamCalendarEntry struct {
	ID           int64     `json:"id"`
	RequestID    string    `json:"requestId"`
	EmployeeID   string    `json:"employeeId"`
	EmployeeName string    `json:"employeeName"`
	Date         string    `json:"date"`
	CreatedAt    time.Time `json:"createdAt"`
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' terdefinisi di package domain.
- Struktur TeamCalendarEntry tersedia di domain untuk digunakan pada use case dan presenter kalender tim.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Service.Review dan Store interface untuk menjalankan seluruh cabang stack paralel

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store di package application untuk menyertakan method CalendarEntries(ctx context.Context, start, end string) ([]domain.TeamCalendarEntry, error). Pada method Service.Review, pastikan keputusan dievaluasi (guard status dan peran melalui domain.Decide) dan Store.SaveDecision dipanggil, yang secara atomik menjalankan pencatatan cuti disetujui dan penandaan entri di team_calendar_entries. Tambahkan method Service.TeamCalendar(ctx context.Context, actorID, start, end string) ([]domain.TeamCalendarEntry, error) untuk membaca kalender tim bagi seluruh karyawan.

**Alasan:** Sesuai C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED), saat keputusan adalah 'approve', kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') dijalankan secara atomik. Service juga menyediakan logika pembacaan kalender tim untuk semua karyawan.

```go
type Store interface {
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	List(ctx context.Context, actorID string, isManager bool) ([]domain.LeaveRequest, error)
	CalendarEntries(ctx context.Context, start, end string) ([]domain.TeamCalendarEntry, error)
}

func (s Service) TeamCalendar(ctx context.Context, actorID, start, end string) ([]domain.TeamCalendarEntry, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	return s.Store.CalendarEntries(ctx, start, end)
}
```

**Kriteria penerimaan:**

- Service.Review mengevaluasi keputusan dan memanggil Store.SaveDecision dengan trace domain.TraceApprove saat approve.
- Service.TeamCalendar mengautentikasi aktor dan mengembalikan daftar domain.TeamCalendarEntry dari store.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Tambahkan route dan handler HTTP listCalendar untuk membaca entri kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5

Daftarkan route GET /team-calendar pada method Handler.Register. Tambahkan method Handler.listCalendar yang menerima query parameter 'start' dan 'end' (format YYYY-MM-DD), memanggil h.Service.TeamCalendar(r.Context(), actor(r), start, end), dan mengembalikan daftar entri kalender tim dengan status HTTP 200 OK dalam format JSON {"data": [...]}.

**Alasan:** Task 'Tandai di kalender tim' membutuhkan endpoint HTTP agar antarmuka pengguna dapat menampilkan cuti yang sudah disetujui untuk semua karyawan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /leave-requests", h.list)
	mux.HandleFunc("POST /leave-requests", h.submit)
	mux.HandleFunc("POST /leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("GET /team-calendar", h.listCalendar)
}

func (h Handler) listCalendar(w http.ResponseWriter, r *http.Request) {
	start := r.URL.Query().Get("start")
	end := r.URL.Query().Get("end")
	entries, err := h.Service.TeamCalendar(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": entries})
}
```

**Kriteria penerimaan:**

- Route GET /team-calendar terdaftar pada HTTP handler.
- Panggilan GET /team-calendar mengembalikan daftar entri kalender tim yang telah disetujui dengan status 200 OK.
- Panggilan tanpa header X-Actor-Id valid mengembalikan respons error yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Tambahkan tipe TeamCalendarEntry dan fungsi client getTeamCalendar

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5

Definisikan tipe TypeScript TeamCalendarEntry ({ id: number; requestId: string; employeeId: string; employeeName: string; date: string; createdAt: string }). Tambahkan fungsi getTeamCalendar(actorId: string, params?: { start?: string; end?: string }): Promise<TeamCalendarEntry[]> yang memanggil endpoint /team-calendar melalui helper api<T>().

**Alasan:** Layar frontend memerlukan fungsi client API bertipe aman untuk mengambil data kalender tim yang telah ditandai.

```ts
export interface TeamCalendarEntry {
  id: number;
  requestId: string;
  employeeId: string;
  employeeName: string;
  date: string;
  createdAt: string;
}

/** LV-019 Tandai di kalender tim / Baca kalender cuti bersama */
export function getTeamCalendar(
  actorId: string,
  params?: { start?: string; end?: string }
): Promise<TeamCalendarEntry[]> {
  const query = new URLSearchParams();
  if (params?.start) query.set("start", params.start);
  if (params?.end) query.set("end", params.end);
  const qs = query.toString() ? `?${query.toString()}` : "";
  return api<TeamCalendarEntry[]>(`/team-calendar${qs}`, actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Tipe TeamCalendarEntry diekspor di frontend/lib/api.ts.
- Fungsi getTeamCalendar mengirim request GET ke /team-calendar dengan menyertakan query params dan header X-Actor-Id.
- Fungsi mengembalikan array TeamCalendarEntry dari properti data respons.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen TeamCalendarView untuk menampilkan cuti yang disetujui per tanggal bagi semua karyawan

**CREATE** `frontend/features/leave/team-calendar-view.tsx` · `TeamCalendarView` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Implementasikan komponen React TeamCalendarView yang menerima prop actorId. Komponen memanggil fungsi client getTeamCalendar(actorId) saat pertama kali dimuat dan setiap kali dipicu penyegaran (misalnya via reload trigger / props refreshKey). Komponen mengelompokkan entri cuti berdasarkan tanggal dan menampilkannya dalam format kalender daftar terstruktur, lengkap dengan nama karyawan dan tanggal cuti. Saat data kosong, tampilkan pesan 'Belum ada jadwal cuti tim'.

**Alasan:** Sesuai perubahan C3, C4, dan catatan diagram BPMN: 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan.' Komponen ini melayani checklist ui.status dan ui.result untuk menampilkan hasil eksekusi blok paralel 'Tandai di kalender tim'.

```tsx
"use client";

import { useState, useEffect } from "react";
import { getTeamCalendar, type TeamCalendarEntry } from "@/lib/api";

interface TeamCalendarViewProps {
  actorId: string;
  refreshKey?: number;
}

export function TeamCalendarView({ actorId, refreshKey }: TeamCalendarViewProps) {
  const [entries, setEntries] = useState<TeamCalendarEntry[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    getTeamCalendar(actorId)
      .then(setEntries)
      .catch(() => setEntries([]))
      .finally(() => setLoading(false));
  }, [actorId, refreshKey]);

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {loading ? (
        <p className="leave-muted">Memuat kalender...</p>
      ) : entries.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti tim.</p>
      ) : (
        <ul className="leave-calendar-list">
          {entries.map((entry) => (
            <li key={entry.id} className="leave-calendar-item">
              <span className="leave-calendar-date">{entry.date}</span>
              <span className="leave-calendar-name">{entry.employeeName}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Kalender Tim' dan memanggil getTeamCalendar dengan actorId pengguna saat ini.
- Menampilkan pesan 'Belum ada jadwal cuti tim.' jika tidak ada entri cuti yang disetujui.
- Menampilkan daftar tanggal dan nama karyawan untuk setiap entri cuti tim yang disetujui jika data tersedia.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Integrasikan TeamCalendarView ke dalam LeaveWorkspace dan segarkan saat keputusan diambil

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Impor TeamCalendarView pada leave-workspace.tsx. Tambahkan state refreshCounter untuk memicu pembaruan data kalender tim secara otomatis setiap kali ada permohonan yang disetujui atau daftar permohonan cuti dimuat ulang melalui reload(). Masukkan <TeamCalendarView actorId={actorId} refreshKey={calendarVersion} /> ke dalam layout tampilan permohonan cuti agar dapat dilihat oleh semua peran (baik manajer maupun karyawan).

**Alasan:** Sesuai C3 (ui.result: layar yang menampilkan apa yang disimpan cabang blok paralel, diperbarui setelah step) dan C4 (catatan: 'untuk semua karyawan'), kalender tim harus terlihat di workspace dan otomatis diperbarui setelah manajer menyetujui cuti.

```tsx
import { TeamCalendarView } from "./team-calendar-view";

// di dalam LeaveWorkspace:
const [calendarVersion, setCalendarVersion] = useState(0);

const reload = useCallback(() => {
  if (!actorId) return;
  listLeaveRequests(actorId)
    .then((list) => {
      setRequests(list);
      setError(null);
    })
    .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
  setCalendarVersion((v) => v + 1);
}, [actorId]);

// di dalam render JSX (misalnya di kolom bawah atau samping formulir/tabel):
<TeamCalendarView actorId={actorId} refreshKey={calendarVersion} />
```

**Kriteria penerimaan:**

- Komponen TeamCalendarView tampil di layar LeaveWorkspace (/cuti) bagi semua karyawan.
- Ketika manajer menyetujui permintaan cuti (onDecided / reload dipanggil), kalender tim otomatis melakukan refresh dan memuat entri tanggal baru.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)

#### S10. Tambahkan gaya CSS untuk tampilan kalender tim di leave.css

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Tambahkan selector kelas CSS baru pada frontend/features/leave/leave.css untuk .leave-calendar-list, .leave-calendar-item, .leave-calendar-date, dan .leave-calendar-name guna mendukung tampilan rapi kartu kalender tim selaras dengan desain leave-card yang sudah ada.

**Alasan:** Elemen baru TeamCalendarView membutuhkan penataan gaya yang konsisten dengan tema dan variabel desain token pada leave.css dan globals.css.

```css
.leave-calendar-list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-calendar-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-calendar-date {
  font-weight: 600;
  color: var(--color-accent);
}

.leave-calendar-name {
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Item kalender tim tersusun rapi dengan background card dan spacing yang konsisten sesuai token CSS.
- Tanggal cuti terlihat menonjol dengan warna accent (--color-accent).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S11. Perbarui mock Store leavetest dengan dukungan calendar entries dan trace paralel

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10

Perbarui struct leavetest.Store agar memenuhi Store interface application yang telah diperbarui. Tambahkan field Calendar []domain.TeamCalendarEntry dan method CalendarEntries(ctx context.Context, start, end string) ([]domain.TeamCalendarEntry, error). Pada method SaveDecision, jika status req adalah domain.StatusApproved, catat entri domain.TeamCalendarEntry untuk setiap tanggal dalam rentang [req.StartDate, req.EndDate] ke dalam slice Calendar dan tambahkan event TraceCalendar (LV-019) ke s.Log di samping TraceApprove (LV-003). Pastikan jika FailWithConflict true, tidak ada Calendar atau Log baru yang ditambahkan.

**Alasan:** Usecase dan handler membutuhkan implementasi mock Store di memory untuk memverifikasi eksekusi cabang paralel XOR-AND stack (Catat cuti disetujui dan Tandai di kalender tim) dan endpoint query kalender tim.

```go
type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Log              []Event
	Calendar         []domain.TeamCalendarEntry
	FailWithConflict bool
}

func (s *Store) CalendarEntries(_ context.Context, start, end string) ([]domain.TeamCalendarEntry, error) {
	out := make([]domain.TeamCalendarEntry, 0, len(s.Calendar))
	for _, c := range s.Calendar {
		if (start == "" || c.Date >= start) && (end == "" || c.Date <= end) {
			out = append(out, c)
		}
	}
	return out, nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan application.Store interface
- SaveDecision menambahkan entri kalender tim dan event trace LV-019 saat status domain.StatusApproved
- CalendarEntries menyaring berdasarkan rentang parameter start dan end bila diberikan

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Uji eksekusi atomik cabang stack paralel dan query kalender tim di service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10

Perbarui TestReviewRecordsTheBranchTask pada service_test.go untuk menguji bahwa pada keputusan persetujuan (domain.DecisionApprove), kedua cabang dalam XOR-AND stack berhasil dieksekusi: status cuti berubah menjadi APPROVED dan entri kalender tim dibuat untuk tanggal-tanggal cuti. Uji juga bahwa kegagalan/konflik di Store saat review membatalkan seluruh operasi tanpa menghasilkan status atau entri kalender tim yang tersimpan sebagian. Uji juga pemanggilan svc.TeamCalendar untuk mengambil entri kalender tim.

**Alasan:** Sesuai checklist test.branches dan test.flow, perlu memastikan bahwa kedua tugas cabang paralel tersimpan bersamaan saat disetujui, dan kegagalan pada salah satu cabang membatalkan operasi secara atomik.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected review error: %v", err)
	}
	if got.Status != domain.StatusApproved || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("got status %s, trace %v", got.Status, store.Log)
	}
	entries, err := svc.TeamCalendar(context.Background(), "e-rina", "", "")
	if err != nil || len(entries) == 0 {
		t.Fatalf("expected calendar entries, got: %v", entries)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi tersimpannya keputusan APPROVED dan entri kalender tim
- TestReviewRecordsTheBranchTask memverifikasi rollback jika terjadi konflik penyimpanan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S13. Perbarui TestSubmitThenApprove dan uji endpoint GET /team-calendar pada handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Sesuaikan TestSubmitThenApprove di handler_test.go untuk menguji alur integrasi HTTP yang sekarang mencakup pembentukan kalender tim pasca persetujuan. Setelah request disetujui via POST /api/v1/leave-requests/{id}/approve dengan status 200 OK, lakukan request GET /api/v1/team-calendar sebagai aktor 'e-rina' dan verifikasi response berstatus 200 OK dengan entri kalender tim yang sesuai.

**Alasan:** Memenuhi checklist test.existing untuk mengadaptasi pengujian alur persetujuan eksisting yang kini melewati blok paralel XOR-AND stack.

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

	code, body = call(t, h, "GET", "/api/v1/team-calendar", "e-rina", "")
	if code != http.StatusOK || len(body["data"].([]any)) == 0 {
		t.Fatalf("calendar: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil memanggil POST /leave-requests/{id}/approve dan menghasilkan status APPROVED
- Panggilan lanjutan ke GET /team-calendar mengembalikan status HTTP 200 OK dan data entri kalender tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S14. Perbarui LeaveReviewPanel test untuk menguji callback persetujuan yang memicu pembaruan stack paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Perbarui unit test LeaveReviewPanel di leave-review-panel.test.tsx untuk memvalidasi interaksi tombol 'Setujui' yang memicu penyelesaian blok paralel XOR-AND stack. Verifikasi bahwa ketika tombol 'Setujui' diklik, fungsi approveLeaveRequest dipanggil dengan actorId dan requestId yang benar, dan callback onDecided dipanggil sehingga memicu refresh tampilan dan pembaruan kalender tim di komponen induk (LeaveWorkspace).

**Alasan:** Memenuhi checklist C3 test.ui: pengujian komponen layar peninjauan terhadap interaksi tombol persetujuan dan apa yang dikirimkannya ke backend dalam rangka memicu eksekusi blok cabang paralel.

```tsx
it("approves request and triggers onDecided callback for stack update", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalledTimes(1);
});
```

**Kriteria penerimaan:**

- Memverifikasi tombol 'Setujui' memanggil approveLeaveRequest dengan parameter yang valid
- Memverifikasi callback onDecided dipanggil tepat satu kali setelah persetujuan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S15. Buat unit test untuk komponen TeamCalendarView

**CREATE** `frontend/features/leave/team-calendar-view.test.tsx` · disimpulkan · 100%

Bergantung pada: S10

Buat file pengujian team-calendar-view.test.tsx menggunakan Vitest dan React Testing Library untuk menguji komponen TeamCalendarView. Uji skenario berikut: (1) Render keadaan kosong menampilkan 'Belum ada jadwal cuti tim.' saat API getTeamCalendar mengembalikan array kosong; (2) Memanggil getTeamCalendar dengan actorId yang diteruskan; (3) Menampilkan daftar tanggal dan nama karyawan untuk setiap entri cuti yang disetujui ketika getTeamCalendar mengembalikan data; (4) Memuat ulang data saat refreshKey berubah.

**Alasan:** Memenuhi checklist C4 test.ui untuk memastikan komponen tampilan kalender tim menampilkan data cuti yang disetujui per tanggal bagi semua karyawan dengan benar.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendarView } from "./team-calendar-view";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendarView", () => {
  it("renders empty state when there are no approved leave entries", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendarView actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Belum ada jadwal cuti tim.")).toBeInTheDocument();
    });
  });

  it("renders team calendar entries for approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([
      { id: 1, requestId: "r1", employeeId: "e-rina", employeeName: "Rina", date: "2026-11-17", createdAt: "2026-11-10T09:00:00Z" },
    ]);
    render(<TeamCalendarView actorId="e-budi" />);

    await waitFor(() => {
      expect(screen.getByText("2026-11-17")).toBeInTheDocument();
      expect(screen.getByText("Rina")).toBeInTheDocument();
    });
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi tampilan 'Belum ada jadwal cuti tim.' pada keadaan data kosong
- Pengujian memverifikasi render tanggal dan nama karyawan saat terdapat entri kalender tim
- Pengujian memverifikasi pemanggilan getTeamCalendar dengan actorId yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui' / DecisionApprove) sudah diimplementasikan di domain.Decide dengan validasi status StatusSubmitted, pengecekan peran RoleManager, dan pencegahan self-review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti (tombol 'Setujui') sudah tersedia pada LeaveReviewPanel dan memanggil endpoint approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan dan endpoint untuk persetujuan cuti sudah ada melalui route approve dan domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang persetujuan sudah diimplementasikan pada domain.Decide dan Service.Review; cabang parallel baru (C2, C3, C4) ditangani dalam perubahan terpisah.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah lengkap tercakup di backend (TestReviewRecordsTheBranchTask, TestErrorsMapToStatusAndCode) dan frontend (LeaveReviewPanel test).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S11, S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `db.result`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S15)

## Asumsi

- Implementasi cabang 'Disetujui' pada baseline sudah memenuhi transisi keputusan menuju blok paralel XOR-AND yang direncanakan pada perubahan terkait (C2, C3, C4).
- Eksekusi 'Tandai di kalender tim' dan 'Catat cuti disetujui' dijalankan secara sinkron dalam pemanggilan Review saat keputusan adalah persetujuan (Setujui).
- Data cuti yang disetujui dapat diagregasikan langsung dari tabel leave_requests berstatus APPROVED atau dicatat sebagai event kalender tim saat persetujuan berlangsung.

## Risiko

- Apakah endpoint GET /team-calendar mewajibkan parameter rentang tanggal 'start' dan 'end' atau diperbolehkan bernilai kosong untuk mengembalikan semua entri kalender tim?
- Apakah pembacaan kalender tim dibatasi hanya untuk karyawan pada divisi/departemen yang sama, atau berlaku global untuk seluruh karyawan perusahaan sesuai catatan BPMN?
- Query generate_series untuk rentang tanggal pengajuan cuti yang panjang berpotensi menambah overhead transaksi saat approval jika tidak dibatasi.
- Penandaan UNIQUE (employee_id, date) perlu memastikan penanganan konflik yang bersih jika ada rekurensi pengajuan cuti pada tanggal yang sama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::CalendarEntries`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.listCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 104009 tokens · 117 s
