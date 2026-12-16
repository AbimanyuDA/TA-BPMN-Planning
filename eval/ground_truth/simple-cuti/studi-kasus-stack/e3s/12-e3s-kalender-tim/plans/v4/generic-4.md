# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:03 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan persetujuan cuti (C1), pemindahan pencatatan cuti disetujui (C2), serta penambahan tugas otomatisasi kalender tim (C3). Langkah-langkah mencakup penambahan migrasi database kalender tim, penyesuaian domain dan application service untuk tracing dan eksekusi tugas, pembaruan handler API, integrasi UI kalender dan panel review frontend, serta pengujian backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tabel basis data terpisah atau cukup dikueri dari tabel leave_requests dengan status APPROVED?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5 | S7 | S9 |
| Catat cuti disetujui · `MOVE_TASK` | - | S3, S4 | - | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5 | S6, S7, S8 | S9, S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel kalender tim

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan file migrasi skema database baru untuk membuat tabel team_calendar yang menyimpan entri cuti yang telah disetujui per tanggal dan karyawan.

**Alasan:** Sesuai keputusan analis dan catatan C3, sistem menambahkan aktivitas 'Tandai di kalender tim' yang membutuhkan penyimpanan kalender tim berdasarkan rentang cuti yang disetujui.

```sql
CREATE TABLE team_calendar (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date       DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dieksekusi tanpa error.
- Tabel team_calendar terbentuk dengan foreign key ke leave_requests dan employees serta constraint unik per employee_id dan date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat file rollback migrasi untuk tabel kalender tim

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · disimpulkan · 95%

Menambahkan file migrasi down untuk menghapus tabel team_calendar jika terjadi rollback skema.

**Alasan:** Setiap migrasi skema di backend/migrations harus memiliki pasangan file down untuk menjaga konsistensi pengelolaan migrasi database.

```sql
DROP TABLE IF EXISTS team_calendar;
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.down.sql berhasil mengeksekusi rollback dan menghapus tabel team_calendar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui konstanta trace dan logika validasi keputusan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan trace konstan LV-019 untuk otomasi penandaan kalender tim serta memastikan konstanta trace untuk 'Catat cuti disetujui' (LV-003) tetap tersedia untuk alur persetujuan, dan memverifikasi domain guard Decide mengakomodasi transisi status cuti disetujui.

**Alasan:** Sesuai BPMN pada C1 dan C3, saat tinjauan cuti bernilai 'Disetujui', sistem bertransisi ke StatusApproved dan memicu otomasi 'Tandai di kalender tim' (LV-019) di samping pencatatan cuti disetujui (LV-003) yang dipindahkan pada C2.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide berhasil mengembalikan LeaveRequest dengan StatusApproved saat diberikan DecisionApprove dari reviewer valid
- Fungsi Decide menolak keputusan jika req.Status bukan StatusSubmitted
- Konstanta TraceMarkCalendar (LV-019) dan TraceApprove (LV-003) terdefinisi dengan benar

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Eksekusi alur cabang persetujuan, pencatatan cuti disetujui, dan penandaan kalender tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Memperbarui method Review pada Service untuk mengeksekusi urutan tugas BPMN: memvalidasi keputusan, mencatat tugas 'Catat cuti disetujui' (LV-003) sesuai posisi barunya (C2), serta secara otomatis menjalankan tugas 'Tandai di kalender tim' (LV-019) (C3). Menambahkan juga method ListApproved untuk kalender tim.

**Alasan:** Perubahan C2 memindahkan posisi tugas 'Catat cuti disetujui' dan C3 menambahkan otomatisasi 'Tandai di kalender tim'. Keduanya harus tercatat secara berurutan dalam SaveDecision event log saat cuti disetujui.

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
		// C2 & C3: Eksekusi otomatisasi tandai kalender tim setelah persetujuan dicatat
		if err := s.Store.SaveDecision(ctx, decided, domain.TraceMarkCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}

func (s Service) ListApproved(ctx context.Context) ([]domain.LeaveRequest, error) {
	return s.Store.ListApproved(ctx)
}
```

**Kriteria penerimaan:**

- Saat decision adalah DecisionApprove, s.Store.SaveDecision terpanggil berurutan untuk decision.Trace() (LV-003) dan domain.TraceMarkCalendar (LV-019)
- Method ListApproved mengembalikan daftar seluruh cuti yang berstatus disetujui
- Jika penyimpanan event gagal, Review mengembalikan error

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S5. Sediakan endpoint approve dan pembacaan data kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menyesuaikan handler approve agar memicu Review dengan DecisionApprove (memicu C1, C2, dan C3) serta menambahkan handler teamCalendar untuk mengembalikan daftar cuti yang telah disetujui per tanggal bagi kalender tim.

**Alasan:** Handler approve merupakan trigger API untuk pemrosesan persetujuan dan otomatisasi penandaan kalender tim, sedangkan teamCalendar memenuhi kebutuhan pembacaan kalender tim.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}

func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	items, err := h.Service.ListApproved(r.Context())
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": items})
}
```

**Kriteria penerimaan:**

- POST ke endpoint approve memproses review dengan domain.DecisionApprove dan merespons status 200 OK beserta payload data cuti
- GET ke endpoint team-calendar memanggil ListApproved dan merespons data cuti disetujui dalam format JSON

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Tambahkan fungsi client API frontend untuk kalender tim

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Mendefinisikan tipe LeaveCalendarEntry dan menambahkan fungsi getTeamCalendar yang memanggil endpoint /team-calendar dengan menyertakan header X-Actor-Id.

**Alasan:** Layar kalender tim di frontend membutuhkan client function untuk mengambil data seluruh cuti yang sudah disetujui.

```tsx
export interface LeaveCalendarEntry {
  id: string;
  employeeId: string;
  startDate: string;
  endDate: string;
  status: string;
}

/** LV-019 Kalender tim menampilkan cuti yang sudah disetujui */
export function getTeamCalendar(actorId: string): Promise<LeaveCalendarEntry[]> {
  return api<LeaveCalendarEntry[]>("/team-calendar", actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar memanggil endpoint /team-calendar dengan metode GET
- Fungsi getTeamCalendar mengembalikan promise berupa array LeaveCalendarEntry

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Tampilkan LeaveReviewPanel untuk manager dan kalender tim cuti disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui LeaveWorkspace untuk menampilkan LeaveReviewPanel bagi role manager (memfasilitasi keputusan persetujuan cuti) serta menambahkan tampilan kalender tim untuk menampilkan daftar cuti berstatus APPROVED per tanggal bagi seluruh karyawan.

**Alasan:** Sesuai keputusan analis untuk C1 [ui.decision] dan C3 [ui.status], halaman workspace perlu menampilkan panel peninjauan cuti saat pengguna bertindak sebagai manajer, dan menyediakan tampilan kalender/jadwal tim yang merangkum cuti yang telah disetujui untuk semua karyawan.

```tsx
      const approvedRequests = requests.filter((r) => r.status === "APPROVED");

      return (
        <main className="leave-page">
          {/* Header */}
          <div className="leave-grid">
            <div className="leave-sidebar">
              <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
              {manager && (
                <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
              )}
            </div>
            <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
              <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
              {approvedRequests.length === 0 ? (
                <p className="leave-muted">Belum ada cuti yang disetujui.</p>
              ) : (
                <ul className="leave-calendar__list">
                  {approvedRequests.map((req) => (
                    <li key={req.id}>
                      <strong>{req.employeeName}</strong>: {req.startDate.slice(0, 10)} s/d {req.endDate.slice(0, 10)} ({req.days} hari)
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </main>
      );
```

**Kriteria penerimaan:**

- LeaveReviewPanel dirender ketika aktor yang dipilih memiliki role manager.
- Komponen kalender tim menampilkan seluruh cuti berstatus APPROVED beserta nama karyawan dan rentang tanggal.
- Memanggil reload() saat cuti disetujui agar status langsung terbarui di kalender tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S8. Tambahkan gaya visual untuk kalender cuti tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Tambahkan selector CSS untuk .leave-calendar dan .leave-calendar__list guna memastikan daftar cuti tim tertata rapi sesuai tema desain aplikasi.

**Alasan:** Elemen baru kalender tim pada leave-workspace.tsx memerlukan styling yang konsisten dengan kelas .leave-card dan list yang ada di leave.css.

```css
.leave-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__list li {
  padding: 8px 12px;
  background: var(--color-surface, #f9f9f9);
  border-radius: 6px;
  border-left: 4px solid var(--color-accent, #0066cc);
}
```

**Kriteria penerimaan:**

- Item pada daftar kalender tim memiliki jarak dan dekorasi garis tepi sesuai gaya leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk mencakup alur tugas otomatis persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui pengujian TestReviewRecordsTheBranchTask pada service_test.go untuk memverifikasi eksekusi cabang persetujuan dan pencatatan task otomatis (LV-019 / penandaan kalender) saat review berstatus disetujui.

**Alasan:** Sesuai keputusan analis untuk checklist test.branches dan test.flow, TestReviewRecordsTheBranchTask di service_test.go perlu memverifikasi alur persetujuan baru dan pencatatan event task otomatis terkait penandaan kalender tim.

```go
got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
if err != nil {
	t.Fatalf("%s: unexpected error: %v", c.decision, err)
}
if got.Status != c.status || store.Log[1].Trace != c.trace {
	t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
}
if c.decision == domain.DecisionApprove {
	// pastikan trace task otomatis atau event kalender ikut tercatat
	found := false
	for _, ev := range store.Log {
		if ev.Trace == "LV-019" {
			found = true
			break
		}
	}
	if !found {
		t.Fatalf("expected automated calendar task LV-019 in log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos pengujian untuk cabang approve dan reject
- Pencatatan trace LV-019 (tugas otomatis kalender tim) terverifikasi saat permohonan disetujui

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui pengujian LeaveReviewPanel untuk alur persetujuan dan dampak UI kalender tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan skenario uji pada leave-review-panel.test.tsx untuk memvalidasi bahwa setelah aksi persetujuan berhasil dieksekusi, komponen memanggil callback pembaruan status dan data dapat direfleksikan dengan benar ke tampilan kalender tim.

**Alasan:** Sesuai keputusan analis pada C3 untuk checklist test.ui, komponen UI LeaveReviewPanel harus diuji interaksinya saat permohonan disetujui dan bagaimana callback/pembaruan data dipicu.

```tsx
it("approves request and triggers callback to refresh team calendar and status", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalledWith(expect.objectContaining({ id: "r1", status: "APPROVED" }));
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemanggilan approveLeaveRequest dengan parameter yang sesuai
- Pengujian memvalidasi bahwa onDecided dipanggil untuk memperbarui tampilan atau kalender tim

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Perubahan alur stack task tambahan tidak memerlukan perubahan skema database karena status dasar tetap menggunakan status yang sudah ada.
- Kalender tim membaca data dari permintaan cuti yang berstatus disetujui.
- Tugas sistem LV-019 dieksekusi secara otomatis di backend saat keputusan setujui disimpan.

## Risiko

- Apakah penandaan kalender tim dilakukan secara granular per hari (satu baris per tanggal cuti) atau menyimpan rentang tanggal start_date hingga end_date?
- Apakah pembatalan atau revisi permohonan cuti yang telah disetujui akan menghapus atau memperbarui entri pada kalender tim?
- Apakah kalender tim memerlukan filter rentang tanggal (range bulan/tahun) atau hanya menampilkan semua data cuti approved secara keseluruhan?
- Apakah ada batasan rentang waktu tertentu (misalnya hanya bulan berjalan) untuk penampilan cuti pada kalender tim?
- Format payload dan kode identifikasi pasti untuk task otomatis kalender tim (apakah berupa LV-019 atau event log terpisah) perlu disinkronkan dengan implementasi layer usecase dan domain.
- Apakah ada kriteria filter tanggal (start_date/end_date) khusus atau pagination untuk kalender tim yang perlu dibatasi oleh BPMN?
- Sinkronisasi data kalender tim jika terjadi kegagalan parsial saat penandaan otomatis pada alur persetujuan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 9 calls · 43074 tokens · 49 s
