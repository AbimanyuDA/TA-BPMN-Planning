# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:30 UTC

## Ringkasan

Rencana ini menambahkan blok paralel XOR-AND saat pengajuan cuti disetujui, mencakup pencatatan persetujuan dan penandaan cuti pada kalender tim (LV-019). Perubahan mencakup migrasi basis data tabel kalender tim, modifikasi domain dan service untuk mencatat entri kalender secara atomik, penyediaan endpoint GET /team-calendar, serta penambahan visualisasi kalender tim pada antarmuka frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist 'ACTIVITY_ADDED:LV-019 api.trigger' belum ditangani dalam rencana langkah dan tidak diberikan kepastian trigger API/eksekusi untuk aktivitas sistem 'Tandai di kalender tim'. Rencana harus secara eksplisit mendokumentasikan pemicu task ini pada layer API atau alur use case.
- **Belum ada langkahnya**: What triggers it: a call from the previous step, a job or an event (untuk: Added "Tandai di kalender tim" (Sistem).)

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | - | S1, S3, S4, S5 | S7, S8 | S10, S11, S12, S13 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5 | S6, S7, S8, S9 | S10, S11, S13, S14 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi tabel team_calendar_entries

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 100%

Menambahkan migrasi skema untuk tabel `team_calendar_entries` yang merekam pemesanan kalender tim saat cuti disetujui. Tabel memiliki kolom id, request_id (FK ke leave_requests), employee_id (FK ke employees), date, dan created_at, serta indeks unik pada (employee_id, date) atau indeks pencarian berdasarkan tanggal.

**Alasan:** Sesuai aktivitas baru 'Tandai di kalender tim' dan catatan BPMN 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' serta checklist db.result.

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

- Migrasi 000003_team_calendar.up.sql berhasil dieksekusi tanpa error di database postgres.
- Tabel team_calendar_entries terbentuk dengan foreign key ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk sinkronisasi kalender tim secara atomik

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi metode `SaveDecision` di `Store` agar ketika `req.Status == domain.StatusApproved`, entri penanggalan untuk rentang tanggal cuti dimasukkan ke tabel `team_calendar_entries` menggunakan generator `generate_series` di dalam transaksi database yang sama (bersama pembaruan `leave_requests` dan `leave_events`).

**Alasan:** Memenuhi checklist state.sync_all dari C3 (XOR-AND stack: 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus tersimpan bersamaan dalam satu transaksi atomik).

```go
if req.Status == domain.StatusApproved {
	_, err = tx.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, employee_id, date, created_at)
SELECT $1::uuid, $2, d::date, $3
FROM generate_series($4::date, $5::date, interval '1 day') AS d
ON CONFLICT (employee_id, date) DO NOTHING`,
		req.ID, req.EmployeeID, req.DecidedAt, req.StartDate, req.EndDate,
	)
	if err != nil {
		return fmt.Errorf("mark team calendar: %w", err)
	}
}
```

**Kriteria penerimaan:**

- Saat pengajuan cuti berstatus APPROVED disimpan, record pada tabel team_calendar_entries bertambah sejumlah hari cuti antara start_date dan end_date.
- Pembaruan status leave_requests, pencatatan event audit, dan penandaan team_calendar_entries berada dalam satu transaksi commit/rollback.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Definisikan konstanta trace TraceCalendar dan struktur TeamCalendarEntry

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Tambahkan konstanta TraceCalendar = "LV-019" pada konstanta trace elemen BPMN. Definisikan tipe struct TeamCalendarEntry (ID, RequestID, EmployeeID, EmployeeName, Date) yang merepresentasikan data cuti yang disetujui pada kalender tim. Pastikan status cuti dan transisi pada Decide tetap menjaga guard status SUBMITTED.

**Alasan:** Sesuai aktivitas baru LV-019 'Tandai di kalender tim' dan transisi XOR-AND stack (C3, C4), setiap rekaman perubahan proses mencatat trace ID BPMN, dan entitas domain kalender tim diperlukan untuk membaca hasil persetujuan cuti.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

type TeamCalendarEntry struct {
	ID           int64  `json:"id"`
	RequestID    string `json:"requestId"`
	EmployeeID   string `json:"employeeId"`
	EmployeeName string `json:"employeeName,omitempty"`
	Date         string `json:"date"`
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai LV-019 tersedia di package domain.
- Struct TeamCalendarEntry tersedia dengan field ID, RequestID, EmployeeID, EmployeeName, dan Date.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui Service.Review dan Store interface untuk eksekusi cabang paralel dan pembacaan kalender

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Tambahkan metode TeamCalendar(ctx context.Context) ([]domain.TeamCalendarEntry, error) ke dalam interface Store. Pada Service.Review, pastikan keputusan 'setujui' (domain.DecisionApprove) mengevaluasi guard status pending (SUBMITTED) dan memicu otomasi 'Tandai di kalender tim' secara atomik bersama 'Catat cuti disetujui' via Store.SaveDecision. Tambahkan pula metode TeamCalendar(ctx context.Context, actorID string) pada Service untuk validasi aktor sebelum membaca data kalender tim.

**Alasan:** XOR-AND stack mewajibkan seluruh cabang (Catat cuti disetujui dan Tandai di kalender tim) dipicu bersamaan saat atasan menyetujui permintaan, dan pembacaan kalender tim memerlukan query data dari Store yang diawali verifikasi identitas aktor.

```go
type Store interface {
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	List(ctx context.Context, actor domain.Employee) ([]domain.LeaveRequest, error)
	Employee(ctx context.Context, id string) (domain.Employee, error)
	TeamCalendar(ctx context.Context) ([]domain.TeamCalendarEntry, error)
}

// TeamCalendar reads approved leaves for all employees.
func (s Service) TeamCalendar(ctx context.Context, actorID string) ([]domain.TeamCalendarEntry, error) {
	if _, err := s.actor(ctx, actorID); err != nil {
		return nil, err
	}
	return s.Store.TeamCalendar(ctx)
}
```

**Kriteria penerimaan:**

- Interface Store memiliki definisi metode TeamCalendar(ctx context.Context) ([]domain.TeamCalendarEntry, error).
- Service.Review mengeksekusi SaveDecision yang mencakup penandaan kalender tim secara atomik ketika keputusan disetujui.
- Service.TeamCalendar memverifikasi keberadaan aktor sebelum mengembalikan data kalender tim dari Store.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Daftarkan endpoint GET /team-calendar dan handler pembacaan kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4

Tambahkan rute GET /team-calendar pada method Register di struct Handler. Implementasikan handler method calendar(w http.ResponseWriter, r *http.Request) yang mengambil actor dari header (menggunakan fungsi pembantu actor(r)), memanggil Service.TeamCalendar(r.Context(), actor(r)), dan mengembalikan data dalam JSON { "data": entries } dengan kode status HTTP 200 OK atau memanggil fail(w, r, err) jika terjadi galat.

**Alasan:** Mengimplementasikan API endpoint untuk membaca hasil rekaman cuti yang disetujui dari cabang 'Tandai di kalender tim' (LV-019) bagi seluruh pengguna terautentikasi.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /leave-requests", h.list)
	mux.HandleFunc("POST /leave-requests", h.submit)
	mux.HandleFunc("POST /leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("GET /team-calendar", h.calendar)
}

func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	entries, err := h.Service.TeamCalendar(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": entries})
}
```

**Kriteria penerimaan:**

- Handler mendaftarkan rute GET /team-calendar ke HTTP ServeMux.
- Panggilan ke GET /team-calendar dengan X-Actor-Id yang valid mengembalikan HTTP 200 dengan payload JSON berformat { "data": [...] }.
- Panggilan tanpa aktor valid mengembalikan respons galat sesuai konvensi fail(w, r, err).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Tambahkan tipe antarmuka TeamCalendarEntry dan fungsi client getTeamCalendar

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S3, S4

Ekspor tipe antarmuka TeamCalendarEntry yang memuat field id: number, requestId: string, employeeId: string, employeeName?: string, dan date: string. Implementasikan fungsi client getTeamCalendar(actorId: string): Promise<TeamCalendarEntry[]> yang memanggil endpoint /team-calendar via fungsi pembantu api<TeamCalendarEntry[]>().

**Alasan:** Menyediakan kontrak pemanggilan API kalender tim bagi komponen antarmuka frontend (TeamCalendar) agar dapat memuat daftar tanggal cuti yang telah disetujui.

```typescript
export interface TeamCalendarEntry {
  id: number;
  requestId: string;
  employeeId: string;
  employeeName?: string;
  date: string;
}

/** LV-019 Tandai di kalender tim - baca kalender tim */
export function getTeamCalendar(actorId: string): Promise<TeamCalendarEntry[]> {
  return api<TeamCalendarEntry[]>("/team-calendar", actorId);
}
```

**Kriteria penerimaan:**

- Tipe TeamCalendarEntry didefinisikan dan diekspor dengan struktur yang sesuai.
- Fungsi getTeamCalendar memanggil endpoint GET /team-calendar menggunakan pembungkus api() dengan menyertakan actorId.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui seluruh karyawan

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Buat komponen `TeamCalendar` yang memanggil `getTeamCalendar(actorId)` dan menampilkan daftar tanggal serta karyawan yang cutinya telah disetujui (LV-019). Komponen mengelompokkan entri per tanggal atau menampilkannya dalam tabel terurut, menangani indikator pemuatan (loading) dan penanganan galat.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.status] dan C3 [ui.result], komponen ini menampilkan hasil dari service task 'Tandai di kalender tim' yang mencatat cuti yang sudah disetujui per tanggal untuk semua karyawan.

```tsx
"use client";

import { useEffect, useState } from "react";
import { getTeamCalendar, type TeamCalendarEntry } from "@/lib/api";

interface TeamCalendarProps {
  actorId: string;
  refreshTrigger?: number;
}

export function TeamCalendar({ actorId, refreshTrigger }: TeamCalendarProps) {
  const [entries, setEntries] = useState<TeamCalendarEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    setError(null);
    getTeamCalendar(actorId)
      .then((data) => setEntries(data))
      .catch(() => setError("Kalender tim tidak dapat dimuat."))
      .finally(() => setLoading(false));
  }, [actorId, refreshTrigger]);

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {loading && <p className="leave-muted">Memuat kalender...</p>}
      {error && <p className="leave-error" role="alert">{error}</p>}
      {!loading && entries.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui pada kalender.</p>
      ) : (
        <div className="leave-table-wrap">
          <table className="leave-table">
            <thead>
              <tr>
                <th scope="col">Tanggal</th>
                <th scope="col">Karyawan</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((item) => (
                <tr key={`${item.requestId}-${item.date}-${item.employeeId}`}>
                  <td>{item.date}</td>
                  <td>{item.employeeName ?? item.employeeId}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Kalender Tim'.
- Memanggil getTeamCalendar dengan actorId saat dimuat atau saat refreshTrigger berubah.
- Menampilkan baris tanggal dan nama karyawan untuk setiap cuti yang disetujui.
- Menampilkan pesan kosong jika tidak ada entri kalender.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S8. Integrasikan TeamCalendar ke dalam LeaveWorkspace dan perbarui data saat cuti diputuskan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Tambahkan komponen `TeamCalendar` ke tata letak `LeaveWorkspace` (di kolom kedua bersama `LeaveList` dan `LeaveReviewPanel`). Tambahkan state pemicu pembaruan kalender (misalnya `calendarVersion`) yang di-increment di `reload` atau callback `onDecided` agar kalender tim otomatis tersegarkan ketika atasan menyetujui cuti.

**Alasan:** Sesuai checklist ui.result (C3) dan flow BPMN, layar perlu merefleksikan hasil dari cabang paralel 'Catat cuti disetujui' dan 'Tandai di kalender tim' secara terkoordinasi dan ter-refresh begitu keputusan selesai dibuat.

```tsx
import { TeamCalendar } from "./team-calendar";

// di dalam LeaveWorkspace:
const [calendarVersion, setCalendarVersion] = useState(0);

const reload = useCallback(() => {
  if (!actorId) return;
  listLeaveRequests(actorId)
    .then((list) => {
      setRequests(list);
      setError(null);
      setCalendarVersion((v) => v + 1);
    })
    .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
}, [actorId]);

// Pada bagian render (kolom kedua .leave-grid):
<TeamCalendar actorId={actorId} refreshTrigger={calendarVersion} />
```

**Kriteria penerimaan:**

- Komponen TeamCalendar tampil pada halaman /cuti untuk semua peran.
- Ketika seorang atasan menyetujui cuti melalui panel peninjauan, TeamCalendar secara otomatis memuat ulang entri kalender tim terbaru.
- Daftar cuti pribadi dan kalender tim menampilkan data yang sinkron setelah keputusan disetujui.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S9. Tambahkan aturan CSS untuk komponen kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S7, S8

Tambahkan styling kelas `.leave-calendar` pada `leave.css` agar konsisten dengan kartu dan tabel lain pada desain antarmuka cuti.

**Alasan:** Menjaga konsistensi visual komponen `TeamCalendar` dengan elemen desain eksisting di `leave.css`.

```css
.leave-calendar {
  margin-top: 24px;
}

.leave-calendar .leave-table td:first-child {
  font-weight: 500;
  white-space: nowrap;
}
```

**Kriteria penerimaan:**

- Elemen kalender tim memiliki jarak margin vertikal yang proporsional sesuai variabel desain.
- Tampilan tabel tanggal kalender tim rapi dan konsisten dengan tabel daftar cuti.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S10. Perbarui mock Store leavetest untuk mendukung TeamCalendar dan simulasi kegagalan

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Tambahkan field Calendar []domain.TeamCalendarEntry dan FailCalendar error ke dalam struct Store di paket leavetest. Perbarui metode SaveDecision agar saat r.Status == domain.StatusApproved menambahkan entri tanggal untuk rentang r.StartDate hingga r.EndDate ke dalam Calendar, atau mengembalikan error jika FailCalendar disetel. Implementasikan metode TeamCalendar(ctx context.Context) ([]domain.TeamCalendarEntry, error) pada *Store untuk memenuhi antarmuka Store pada layer usecase.

**Alasan:** Service review memerlukan antarmuka Store.TeamCalendar dan atomisitas penyimpanan keputusan dan kalender tim. Mock Store pada paket leavetest harus menyediakan implementasi metode ini agar pengujian service dan handler dapat memverifikasi cabang paralel XOR-AND stack (C3, C4) dan penanganan kegagalannya.

```go
type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Calendar         []domain.TeamCalendarEntry
	Log              []Event
	FailWithConflict bool
	FailCalendar     error
}

func (s *Store) SaveDecision(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	if s.FailCalendar != nil {
		return s.FailCalendar
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	if r.Status == domain.StatusApproved {
		for d := r.StartDate; !d.After(r.EndDate); d = d.AddDate(0, 0, 1) {
			s.Calendar = append(s.Calendar, domain.TeamCalendarEntry{
				RequestID:    r.ID,
				EmployeeID:   r.EmployeeID,
				EmployeeName: r.EmployeeName,
				Date:         d.Format("2006-01-02"),
			})
		}
	}
	return nil
}

func (s *Store) TeamCalendar(_ context.Context) ([]domain.TeamCalendarEntry, error) {
	return s.Calendar, nil
}
```

**Kriteria penerimaan:**

- Store di leavetest mengimplementasikan usecase.Store termasuk metode TeamCalendar
- SaveDecision mencatat entri tanggal ke Calendar saat status disetujui (domain.StatusApproved)
- SaveDecision mengembalikan s.FailCalendar jika disetel untuk simulasi kegagalan atomik

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi cabang paralel dan atomisitas kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Perbarui TestReviewRecordsTheBranchTask di service_test.go untuk menguji hasil dari kedua cabang paralel pada blok XOR-AND saat cuti disetujui ('Catat cuti disetujui' dan 'Tandai di kalender tim' LV-019). Verifikasi bahwa Store.TeamCalendar mengembalikan entri cuti yang disetujui. Tambahkan sub-test untuk memverifikasi bahwa jika terjadi kegagalan pada cabang kalender tim (FailCalendar), status permintaan tidak tersimpan parsial dan mengembalikan error.

**Alasan:** Memenuhi checklist test.branches dan test.flow pada C3 dan C4 dengan memastikan kedua cabang paralel tersimpan ketika disetujui dan tidak ada data parsial yang tersimpan ketika salah satu cabang gagal.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
		if c.decision == domain.DecisionApprove {
			cal, err := svc.TeamCalendar(context.Background(), "e-budi")
			if err != nil || len(cal) == 0 {
				t.Fatalf("expected calendar entries after approval, got %v (err: %v)", cal, err)
			}
		}
	}

	t.Run("branch failure aborts entire approval", func(t *testing.T) {
		store := leavetest.NewStore()
		store.FailCalendar = errors.New("calendar disk error")
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
		if err == nil {
			t.Fatal("expected error when calendar branch fails, got nil")
		}
		current, _ := store.Request(context.Background(), created.ID)
		if current.Status != domain.StatusSubmitted {
			t.Fatalf("status must remain SUBMITTED on failure, got %s", current.Status)
		}
	})
}
```

**Kriteria penerimaan:**

- Saat keputusan disetujui, entri kalender tim untuk karyawan tersebut berhasil dibaca via TeamCalendar
- Pencatatan trace domain.TraceApprove tetap tercatat pada log kejadian
- Jika penyimpanan kalender gagal, transaksi ditolak dan status permintaan tetap SUBMITTED tanpa rekaman approved

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S12. Perbarui TestSubmitThenApprove untuk memverifikasi endpoint GET /team-calendar setelah persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8

Perbarui fungsi TestSubmitThenApprove di handler_test.go. Setelah memanggil POST /api/v1/leave-requests/{id}/approve dengan hasil 200 OK dan status 'APPROVED', panggil endpoint baru GET /team-calendar sebagai aktor manajer/karyawan (misalnya 'e-budi'). Verifikasi bahwa endpoint mengembalikan HTTP 200 OK dengan daftar entri tanggal kalender cuti yang baru disetujui.

**Alasan:** C3 memodifikasi alur persetujuan cuti menjadi blok paralel XOR-AND yang menandai kalender tim. Pengujian integrasi HTTP handler yang ada perlu disesuaikan untuk memvalidasi ketersediaan data kalender tim yang dihasilkan.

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
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}

	code, body = call(t, h, "GET", "/team-calendar", "e-budi", "")
	if code != http.StatusOK {
		t.Fatalf("get team calendar: %d %v", code, body)
	}
	entries, ok := body["data"].([]any)
	if !ok || len(entries) == 0 {
		t.Fatalf("expected non-empty team calendar entries, got %v", body)
	}
}
```

**Kriteria penerimaan:**

- Permintaan approve mengembalikan HTTP 200 dengan status APPROVED
- Panggilan GET /team-calendar mengembalikan HTTP 200 OK dengan payload berisi entri data kalender tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S13. Perbarui pengujian UI LeaveReviewPanel untuk memverifikasi pemanggilan aksi persetujuan yang memicu blok paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Perbarui pengujian unit LeaveReviewPanel di leave-review-panel.test.tsx untuk memvalidasi bahwa antarmuka peninjauan cuti mengirimkan aksi persetujuan ke API (approveLeaveRequest) dan memanggil callback onDecided. Verifikasi bahwa payload permintaan terkirim sesuai dengan aktor atasan dan ID cuti yang disetujui.

**Alasan:** Memenuhi checklist test.ui untuk C3 pada layar yang memicu transisi ke dalam XOR-AND stack (Catat cuti disetujui dan Tandai di kalender tim) ketika atasan menyetujui cuti.

```tsx
  it("approves leave request and triggers onDecided callback for parallel branch execution", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    const approveBtn = screen.getByRole("button", { name: "Setujui" });
    expect(approveBtn).toBeInTheDocument();
    await userEvent.click(approveBtn);

    expect(approve).toHaveBeenCalledTimes(1);
    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalledTimes(1);
  });
```

**Kriteria penerimaan:**

- Tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan requestId yang tepat
- onDecided dipanggil setelah penyelesaian persetujuan untuk menyegarkan tampilan komponen lain

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S14. Buat pengujian komponen antarmuka TeamCalendar

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S9

Buat berkas pengujian komponen antarmuka team-calendar.test.tsx untuk memvalidasi tampilan kalender tim. Uji kasus: (1) state kosong jika belum ada entri kalender tim, (2) render tabel entri kalender berisi tanggal dan nama/ID karyawan saat data tersedia, dan (3) penanganan galat saat getTeamCalendar gagal.

**Alasan:** Memenuhi checklist test.ui untuk C4 dengan memverifikasi apa yang ditampilkan dan diambil oleh komponen antarmuka baru TeamCalendar.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders empty state when there are no approved leave entries", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Belum ada cuti yang disetujui pada kalender.")).toBeInTheDocument();
  });

  it("renders calendar entries per date and employee", async () => {
    const mockEntries: api.TeamCalendarEntry[] = [
      { id: 1, requestId: "r1", employeeId: "e-rina", employeeName: "Rina", date: "2026-11-17" },
      { id: 2, requestId: "r1", employeeId: "e-rina", employeeName: "Rina", date: "2026-11-18" },
    ];
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue(mockEntries);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("2026-11-17")).toBeInTheDocument();
    expect(screen.getByText("2026-11-18")).toBeInTheDocument();
    expect(screen.getAllByText("Rina")).toHaveLength(2);
  });

  it("shows error message when fetching fails", async () => {
    vi.spyOn(api, "getTeamCalendar").mockRejectedValue(new Error("Network error"));
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Kalender tim tidak dapat dimuat.");
  });
});
```

**Kriteria penerimaan:**

- Menampilkan pesan 'Belum ada cuti yang disetujui pada kalender.' jika daftar entri kosong
- Menampilkan kolom tanggal dan nama karyawan untuk setiap entri cuti yang disetujui
- Menampilkan alert galat 'Kalender tim tidak dapat dimuat.' ketika panggilan API gagal

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Kondisi keputusan 'Disetujui' (keputusan == 'setujui') sudah divalidasi dan ditangani oleh guard domain yang memeriksa status SUBMITTED, peran manajer, dan bukan peninjauan sendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Setujui' sudah tersedia pada LeaveReviewPanel di frontend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan untuk menyetujui sudah diizinkan dan ditangani oleh endpoint approve serta konstanta domain DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang keputusan persetujuan sudah diimplementasikan di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah dicakup dalam LeaveReviewPanel test, handler_test, dan service_test.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10, S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: belum ditangani
- `ACTIVITY_ADDED:LV-019` `db.result`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S13, S14)

## Asumsi

- Perubahan alur ke paralel stack (C2, C3, C4) dan penambahan 'Tandai di kalender tim' ditangani oleh tiket atau analis lain sesuai rincian konteks.
- Implementasi baseline sudah mencakup aksi dan pencatatan keputusan persetujuan ('Setujui') dari LV-002 menuju pencatatan persetujuan.
- Eksekusi paralel 'Catat cuti disetujui' dan 'Tandai di kalender tim' dapat dijalankan secara sinkron dalam satu transaksi database pada service backend saat atasan menyetujui permohonan cuti.
- Penandaan kalender tim dieksekusi secara otomatis oleh backend dalam alur persetujuan cuti (Review) dan disimpan dalam basis data.
- Data kalender dapat diakses oleh seluruh karyawan yang melihat kalender tim.

## Risiko

- Perlu dipastikan apakah hari libur kerja/akhir pekan dihitung terpisah atau seluruh rentang tanggal dalam start_date sampai end_date langsung ditandai pada kalender tim.
- Apakah endpoint pembacaan kalender tim (/team-calendar) membutuhkan filter rentang tanggal (start_date dan end_date) saat data bertambah banyak, atau tetap menampilkan seluruh data cuti yang telah disetujui?
- Jika transaksi atomik penyimpanan keputusan dan entri kalender tim pada basis data mengalami penurunan performa untuk rentang cuti yang panjang, eksekusi cabang paralel dapat memperlambat respons peninjauan cuti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a usecase step cannot address this checklist item (`api.trigger`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::calendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 103724 tokens · 118 s
