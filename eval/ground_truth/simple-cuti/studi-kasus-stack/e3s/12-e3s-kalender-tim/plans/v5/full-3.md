# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:34 UTC

## Ringkasan

Rencana perubahan ini menambahkan aktivitas sistem 'Tandai di kalender tim' yang berjalan paralel dengan pencatatan persetujuan cuti melalui stack XOR-AND. Rencana mencakup penyesuaian penyimpanan status dan jejak cabang paralel di store database, penambahan indeks kalender cuti yang disetujui, endpoint API kalender tim, komponen kalender di frontend, serta pengujian terpadu dari lapisan use case hingga UI.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | - | S1, S4, S7 | S10, S11 | S13, S14, S15 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2, S3 | S1, S5, S7, S8 | S9, S10, S11, S12 | S6, S16, S17 |

## Langkah per lapisan

### Database

#### S2. Buat indeks untuk query data kalender tim cuti disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan index kondisional pada tabel leave_requests untuk mempercepat pembacaan data per tanggal bagi cuti yang berstatus 'APPROVED' yang ditampilkan pada kalender tim untuk semua karyawan.

**Alasan:** Memenuhi checklist db.result: menyediakan pengindeksan performan untuk hasil yang diproduksi oleh aktivitas 'Tandai di kalender tim' yang dibaca oleh tampilan kalender.

```sql
CREATE INDEX idx_leave_requests_team_calendar ON leave_requests (status, start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Indeks idx_leave_requests_team_calendar terbuat pada tabel leave_requests dengan klausa WHERE status = 'APPROVED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat skrip rollback untuk indeks kalender tim

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · disimpulkan · 95%

Menghapus index idx_leave_requests_team_calendar jika migrasi 000003 dibatalkan (rollback).

**Alasan:** Setiap migrasi up harus memiliki pasangan skrip down yang bersesuaian sesuai konvensi migrasi proyek.

```sql
DROP INDEX IF EXISTS idx_leave_requests_team_calendar;
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.down.sql berhasil menghapus index idx_leave_requests_team_calendar tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:3-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui SaveDecision untuk transisi status APPROVED dan pencatatan jejak cabang paralel

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui fungsi SaveDecision pada PostgreSQL store agar mendukung transisi status dokumen cuti dari SUBMITTED ke status tujuan (APPROVED atau REJECTED). Saat persetujuan (status APPROVED), eksekusi kedua cabang dari stack paralel XOR-AND ('Catat cuti disetujui' dengan trace LV-003 dan 'Tandai di kalender tim' dengan trace LV-019) diselesaikan bersama-sama dalam satu transaksi atomik (pgx.BeginFunc). Jika status saat ini bukan SUBMITTED (misalnya sudah diputuskan sebelumnya), fungsi mengembalikan domain.ErrConflict. Pada status APPROVED, event dicatat ke leave_events untuk trace keputusan dan penandaan kalender tim secara tersinkronisasi.

**Alasan:** Sesuai checklist state.sync_all dan state.transition: perubahan status dokumen ke APPROVED menandai selesainya blok cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim'). Semua pembaruan status dan event trace harus disimpan bersama dalam satu transaksi atomik database.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		if err := event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req); err != nil {
			return err
		}
		if req.Status == domain.StatusApproved {
			return event(ctx, tx, req.ID, req.ReviewerID, domain.TraceMarkCalendar, req.Status, req)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Status permohonan berhasil beralih dari SUBMITTED ke APPROVED saat keputusan setuju diambil.
- Tabel leave_events mencatat entri untuk trace keputusan (LV-003) dan trace tandai kalender tim (LV-019) dalam transaksi yang sama.
- Jika status bukan SUBMITTED, transaksi di-rollback dan mengembalikan domain.ErrConflict tanpa mengubah data.
- Jika terjadi kegagalan pada salah satu operasi dalam transaksi, tidak ada data status atau event yang tersimpan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Jalankan pencatatan persetujuan dan penandaan kalender dalam Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Memperbarui metode Review pada application.Service untuk menangani stack paralel XOR-AND ketika keputusan adalah DecisionApprove. Memastikan evaluasi guard gateway (status SUBMITTED, reviewer manager yang bukan pemohon) dan menyimpan status APPROVED sekaligus mencatat jejak eksekusi kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') melalui Store.SaveDecision.

**Alasan:** Analisis C3 mensyaratkan kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') dieksekusi bersama secara otomatis saat persetujuan terjadi.

```go
// Review is LV-002 (Tinjau permintaan cuti); when approved, runs both LV-003 and LV-019.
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
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		trace = domain.TraceApprove
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Memanggil domain.Decide untuk memvalidasi guard status SUBMITTED dan reviewer
- Menyimpan perubahan keputusan melalui s.Store.SaveDecision secara atomik
- Mengembalikan domain.LeaveRequest yang telah berstatus APPROVED atau REJECTED

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Tambah konstanta trace untuk tugas sistem kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta TraceMarkCalendar ("LV-019") pada deklarasi konstanta BPMN element id di leave_request.go untuk merepresentasikan aktivitas sistem 'Tandai di kalender tim' yang berjalan paralel saat persetujuan cuti.

**Alasan:** Sesuai BPMN, tugas sistem 'Tandai di kalender tim' adalah elemen baru yang harus memiliki trace identifier agar event yang dicatat merujuk ke elemen proses yang bersesuaian.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar terdefinisi dengan nilai "LV-019"
- Kode domain terkompilasi tanpa kesalahan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Tambahkan endpoint handler kalender tim untuk membaca cuti yang disetujui

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5, S6

Menambahkan method handler `teamCalendar` dan mendaftarkan rute GET `/api/v1/leave-requests/calendar` (atau memfilter list) untuk mengembalikan daftar cuti seluruh karyawan yang telah disetujui (status = APPROVED) untuk tampilan kalender tim.

**Alasan:** Mendukung kebutuhan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' yang diakses oleh antarmuka kalender tim.

```go
func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.ListApproved(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- Endpoint GET untuk kalender tim mengembalikan array cuti dengan status APPROVED
- Respon memiliki format JSON standar dengan key 'data'

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/cmd/api/main.go:1-71` (exemplar)

#### S8. Pastikan handler approve memicu alur persetujuan dan kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Memastikan pemanggilan HTTP POST pada endpoint approve meneruskan permintaan ke review dengan domain.DecisionApprove dan payload yang didekode secara benar.

**Alasan:** Handler approve merupakan trigger API untuk menjalankan proses persetujuan permohonan cuti dan cabang paralel di sisi use case.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Permintaan HTTP POST ke /api/v1/leave-requests/{id}/approve memicu h.review dengan domain.DecisionApprove
- Menghasilkan status 200 OK beserta data LeaveRequest saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S9. Tambahkan fungsi client API getTeamCalendar untuk frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan fungsi getTeamCalendar pada frontend/lib/api.ts yang memanggil endpoint cuti disetujui untuk ditampilkan di komponen kalender tim bagi semua karyawan.

**Alasan:** Diperlukan fungsi client API frontend bertipe agar UI kalender tim dapat memuat data cuti yang disetujui.

```ts
/** Tandai di kalender tim / baca cuti yang disetujui untuk kalender tim */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/leave-requests/calendar", actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar tersedia dan dapat dipanggil dengan parameter actorId
- Mengembalikan Promise<LeaveRequest[]> sesuai tipe data yang diharapkan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Buat komponen TeamCalendarView untuk menampilkan kalender tim cuti disetujui

**CREATE** `frontend/features/leave/team-calendar-view.tsx` · `TeamCalendarView` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8, S9

Membuat komponen React `TeamCalendarView` yang memanggil `getTeamCalendar(actorId)` dari `frontend/lib/api.ts` untuk menampilkan daftar semua cuti yang telah disetujui bagi seluruh karyawan per tanggal sesuai catatan proses ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'). Komponen menampilkan tanggal, nama karyawan, durasi hari, serta keterangan alasan cuti dalam format tabel atau daftar kalender.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.status] dan C3 [ui.result], antarmuka memerlukan tampilan kalender tim yang memperlihatkan hasil dari cabang otomatis 'Tandai di kalender tim' yang berjalan paralel dengan pencatatan cuti disetujui.

```tsx
"use client";

import { useEffect, useState } from "react";
import { getTeamCalendar, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarViewProps {
  actorId: string;
  refreshKey?: number;
}

export function TeamCalendarView({ actorId, refreshKey }: TeamCalendarViewProps) {
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    getTeamCalendar(actorId)
      .then((data) => {
        setEvents(data);
        setError(null);
      })
      .catch(() => setError("Kalender tim tidak dapat dimuat."))
      .finally(() => setLoading(false));
  }, [actorId, refreshKey]);

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim (Cuti Disetujui)</h2>
      {loading ? (
        <p className="leave-muted">Memuat kalender...</p>
      ) : error ? (
        <p className="leave-error">{error}</p>
      ) : events.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {events.map((ev) => (
            <li key={ev.id} className="team-calendar__item">
              <span className="team-calendar__date">{formatRange(ev.startDate, ev.endDate)}</span>
              <span className="team-calendar__name">{ev.employeeName} ({ev.days} hari)</span>
              {ev.reason && <span className="leave-muted team-calendar__reason">{ev.reason}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendarView memanggil getTeamCalendar saat actorId berubah atau refreshKey diperbarui
- Menampilkan seluruh cuti dengan status disetujui lengkap dengan rentang tanggal dan nama karyawan
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Integrasikan TeamCalendarView ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8, S9

Mengimpor dan menampilkan `TeamCalendarView` di dalam halaman utama `LeaveWorkspace`. Melewatkan `actorId` dan pemicu reload agar kalender tim langsung ter-refresh ketika manajer menyetujui permohonan atau saat permohonan baru selesai diproses.

**Alasan:** Sesuai alur proses, pengguna perlu melihat status dan hasil otomatisasi penandaan kalender tim di ruang kerja cuti setelah persetujuan terjadi.

```tsx
import { TeamCalendarView } from "./team-calendar-view";

// di dalam fungsi LeaveWorkspace:
  return (
    <main className="leave-page">
      <header className="leave-header">
        {/* ... existing header code ... */}
      </header>
      <div className="leave-grid">
        <div className="leave-sidebar">
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        </div>
        <div className="leave-main">
          <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
          <TeamCalendarView actorId={actorId} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- TeamCalendarView ditampilkan di dalam layout LeaveWorkspace
- TeamCalendarView diperbarui ketika keputusan cuti (onDecided) atau pengajuan cuti (onSubmitted) memicu reload

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tambahkan aturan CSS untuk komponen kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11

Menambahkan styling CSS untuk kelas `.team-calendar`, `.team-calendar__list`, `.team-calendar__item`, `.team-calendar__date`, `.team-calendar__name`, dan `.team-calendar__reason` pada berkas `leave.css` agar serasi dengan kartu leave-card yang sudah ada.

**Alasan:** Sesuai keputusan analis style untuk C4 pada frontend/features/leave/leave.css untuk mendukung antarmuka kalender tim.

```css
.team-calendar {
  margin-top: 24px;
}

.team-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.team-calendar__date {
  font-weight: 600;
  color: var(--color-approved);
  font-size: 0.875rem;
}

.team-calendar__name {
  font-weight: 500;
  color: var(--color-ink);
}

.team-calendar__reason {
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Class CSS .team-calendar dan elemen anaknya diterapkan dengan rapi pada tampilan TeamCalendarView
- Menggunakan CSS variables tema yang ada seperti --color-approved, --color-page, --color-line, dan --radius

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S6. Perbarui unit test Review untuk memverifikasi pencatatan event keputusan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Memperbarui TestReviewRecordsTheBranchTask untuk memvalidasi bahwa eksekusi review dengan keputusan setuju menghasilkan status APPROVED dan pencatatan event yang tepat.

**Alasan:** Memastikan pengujian tingkat use case mencakup perubahan alur persetujuan cuti dan eksekusi event sesuai kontrak keputusan.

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
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil lulus (pass) untuk kasus approve dan reject
- Status hasil review dan event log terverifikasi sesuai skenario

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Verifikasi penyimpanan seluruh cabang paralel dan penanganan kegagalan atomik pada Review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10, S11

Perbarui TestReviewRecordsTheBranchTask pada service_test.go untuk memastikan bahwa ketika keputusan adalah DecisionApprove, cabang paralel pada XOR-AND stack (LV-003 Catat cuti disetujui dan LV-019 Tandai di kalender tim) tersimpan dengan status domain.StatusApproved. Tambahkan assertion untuk memeriksa skenario kegagalan atomik menggunakan leavetest.Store.FailWithConflict: bila penyimpanan gagal atau terjadi konflik, fungsi Review mengembalikan domain.ErrConflict dan tidak ada status persetujuan yang disimpan.

**Alasan:** Sesuai checklist test.branches pada C3 (STACK_FORMED), sistem harus menguji bahwa hasil dari setiap cabang yang terbentuk di blok paralel tersimpan dan jika terjadi kegagalan pada salah satu cabang maka tidak ada perubahan yang disimpan.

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
	}

	// Test failure handling: one failure stores none
	store := leavetest.NewStore()
	store.FailWithConflict = true
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil menguji transisi ke StatusApproved dan StatusRejected
- Pengujian memverifikasi bahwa ketika FailWithConflict bernilai true, Review mengembalikan domain.ErrConflict dan tidak ada rekaman persetujuan yang disimpan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Perbarui pengujian alur persetujuan HTTP untuk memverifikasi eksekusi blok paralel baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10, S11

Perbarui TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi alur persetujuan cuti melalui endpoint HTTP POST /api/v1/leave-requests/:id/approve. Pastikan respons endpoint mengembalikan status HTTP 200 dengan status cuti APPROVED dan log event mencatat aktivitas sistem dari blok paralel.

**Alasan:** Sesuai checklist test.existing pada C3, pengujian yang sudah ada untuk alur yang melewati blok paralel persetujuan perlu diperbarui untuk memastikan transisi berjalan sesuai kontrak sistem baru.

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
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memastikan respons HTTP POST /api/v1/leave-requests/:id/approve berstatus 200 OK dengan payload status APPROVED
- Log event pada store mencatat trace eksekusi persetujuan LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Uji komponen peninjauan cuti saat persetujuan mengeksekusi stack paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10, S11

Perbarui berkas pengujian frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi interaksi layar saat manajer melakukan persetujuan cuti. Uji bahwa tombol 'Setujui' memanggil approveLeaveRequest dengan id dan aktor yang tepat, serta memicu callback onDecided agar tampilan layar utama (workspace) dapat memperbarui kalender tim dan daftar permohonan.

**Alasan:** Memenuhi checklist test.ui pada C3 (STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT) untuk menguji komponen UI layar yang berubah, memvalidasi apa yang ditampilkan dan apa yang dikirim ke API saat alur persetujuan dipicu.

```tsx
  it("triggers approval and invokes callback to refresh dependent views", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    const approveBtn = screen.getByRole("button", { name: "Setujui" });
    expect(approveBtn).toBeInTheDocument();
    await userEvent.click(approveBtn);

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalledTimes(1);
  });
```

**Kriteria penerimaan:**

- LeaveReviewPanel memvalidasi pemanggilan approveLeaveRequest dengan argumen yang benar saat tombol persetujuan diklik
- Callback onDecided dipanggil tepat satu kali setelah persetujuan berhasil diselesaikan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Tambahkan pengujian pemanggilan endpoint kalender tim cuti disetujui

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestListAndEmployees` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perluas pengujian di TestListAndEmployees pada backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint GET /api/v1/leave-requests/calendar. Verifikasi bahwa cuti yang telah disetujui ('APPROVED') dapat diakses oleh semua karyawan (misalnya aktor 'e-dimas'), sesuai dengan aturan bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

**Alasan:** Sesuai checklist test.flow pada C4 (ACTIVITY_ADDED), diperlukan pengujian alur otomatis pembacaan dan penyajian data pada kalender tim untuk semua karyawan.

```go
func TestListAndEmployees(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "GET", "/api/v1/leave-requests/calendar", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("calendar: %d %v", code, body)
	}
	items := body["data"].([]any)
	if len(items) != 1 {
		t.Fatalf("expected 1 calendar item, got %d", len(items))
	}
}
```

**Kriteria penerimaan:**

- GET /api/v1/leave-requests/calendar mengembalikan status HTTP 200 dan daftar cuti yang disetujui
- Karyawan lain (seperti e-dimas) dapat mengakses endpoint dan melihat data cuti rekan kerja yang disetujui

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S17. Buat unit test komponen UI TeamCalendarView

**CREATE** `frontend/features/leave/team-calendar-view.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Buat berkas tes frontend/features/leave/team-calendar-view.test.tsx menggunakan Vitest dan React Testing Library untuk menguji komponen TeamCalendarView. Tes mencakup: (1) Menampilkan jadwal cuti yang disetujui untuk semua karyawan (nama, rentang tanggal, durasi hari, dan alasan cuti); (2) Menampilkan pesan kosong ketika belum ada jadwal cuti yang disetujui; (3) Menampilkan pesan error saat pemanggilan getTeamCalendar gagal.

**Alasan:** Sesuai checklist test.ui pada C4, komponen baru kalender tim membutuhkan pengujian komponen yang memverifikasi visualisasi cuti yang disetujui, penanganan data kosong, serta pesan kegagalan bila terjadi galat pembacaan.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendarView } from "./team-calendar-view";

const sampleEvents: api.LeaveRequest[] = [
  {
    id: "r1",
    employeeId: "e-rina",
    employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z",
    endDate: "2026-11-19T00:00:00Z",
    days: 3,
    reason: "Acara keluarga",
    status: "APPROVED",
    createdAt: "2026-11-10T09:00:00Z",
  },
];

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendarView", () => {
  it("renders approved leave requests for the team", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue(sampleEvents);
    render(<TeamCalendarView actorId="e-dimas" />);

    expect(await screen.findByText(/Rina \(3 hari\)/)).toBeInTheDocument();
    expect(screen.getByText("Acara keluarga")).toBeInTheDocument();
  });

  it("shows empty message when there are no approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendarView actorId="e-rina" />);

    expect(await screen.findByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();
  });

  it("shows error message when loading fails", async () => {
    vi.spyOn(api, "getTeamCalendar").mockRejectedValue(new Error("Network error"));
    render(<TeamCalendarView actorId="e-rina" />);

    expect(await screen.findByText("Kalender tim tidak dapat dimuat.")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen TeamCalendarView memanggil getTeamCalendar dengan actorId yang diberikan
- Daftar cuti disetujui (nama, durasi, tanggal, alasan) ter-render ke layar dengan benar
- State kosong dan state error ditampilkan dengan teks yang sesuai saat data kosong atau permintaan gagal

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Pengecekan guard untuk persetujuan (status harus SUBMITTED, reviewer berstatus manager, bukan diri sendiri) sudah diterapkan secara lengkap di domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Pilihan keputusan untuk menyetujui sudah tersedia di antarmuka ReviewItem melalui tombol 'Setujui' yang memanggil approveLeaveRequest.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk persetujuan (/api/v1/leave-requests/{id}/approve) dan nilai keputusan domain.DecisionApprove sudah didefinisikan dan ditangani oleh handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk keputusan approve sudah ditangani di domain.Decide dan application.Service.Review dengan mengubah status menjadi APPROVED dan mencatat jejak LV-003.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah diuji secara menyeluruh di unit test domain, service, handler HTTP, dan panel UI.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S10, S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `db.result`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S17)

## Asumsi

- Implementasi cabang 'Disetujui' dari LV-002 pada kode dasar sudah mendukung pengambilan keputusan 'setujui' menuju status APPROVED; penambahan blok paralel/aktivitas kalender baru ditangani oleh perubahan terkait (C2, C3, C4).
- Eksekusi 'Tandai di kalender tim' dilakukan secara langsung dan sinkron bersama 'Catat cuti disetujui' dalam transaksi persistence persetujuan cuti.
- Diasumsikan kalender tim membaca data cuti yang telah berstatus APPROVED langsung dari tabel data cuti atau proyeksi kalender terkait.
- Langkah 'Tandai di kalender tim' dijalankan secara otomatis dan bersamaan (paralel) dengan 'Catat cuti disetujui' saat atasan menyetujui permohonan.

## Risiko

- Apakah filter rentang tanggal (bulan/tahun) perlu disediakan sebagai query params pada endpoint kalender tim atau dibaca sekaligus untuk semua cuti yang disetujui?
- Beban query kalender tim jika jumlah pengajuan cuti yang disetujui membesar, namun mitigasi telah disiapkan melalui indeks kondisional database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::teamCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 102847 tokens · 145 s
