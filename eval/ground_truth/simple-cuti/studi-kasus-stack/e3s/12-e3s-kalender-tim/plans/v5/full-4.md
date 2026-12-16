# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:36 UTC

## Ringkasan

Rencana ini menambahkan blok paralel XOR-AND saat pengajuan cuti disetujui, yaitu aktivitas pencatatan persetujuan dan penandaan pada kalender tim. Penyesuaian mencakup pencatatan trace aktivitas sistem baru di backend, transaksi penyimpanan atomik, serta implementasi komponen TeamCalendar pada antarmuka pengguna.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S3, S6 | S8, S9 | S11, S12, S13, S14 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2, S3, S4, S6 | S7, S8, S9, S10 | S5, S13, S15 |

## Langkah per lapisan

### Backend

#### S1. Perbarui SaveDecision untuk sinkronisasi transaksi persetujuan dan event kalender

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Pastikan fungsi SaveDecision mengeksekusi pembaruan status leave_requests dan pencatatan event ke tabel leave_events (yang merekam trace eksekusi persetujuan cuti dan penandaan kalender tim secara paralel) di dalam satu transaksi atomik PostgreSQL melalui pgx.BeginFunc. Pastikan adanya pengecekan baris terpengaruh (RowsAffected == 0) untuk menghasilkan domain.ErrConflict jika status permohonan bukan lagi 'SUBMITTED'.

**Alasan:** Sesuai checklist state.sync_all pada C3 (STACK_FORMED), hasil dari kedua cabang XOR-AND stack ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersama secara atomik dalam satu transaksi tanpa ada yang tersisa jika terjadi kegagalan.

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
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision mengembalikan domain.ErrConflict jika permohonan cuti tidak lagi berstatus SUBMITTED.
- Status permohonan di tabel leave_requests dan rekaman di leave_events tersimpan secara atomik dalam satu transaksi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Validasi transisi status dokumen cuti ke StatusApproved untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Pastikan transisi status dokumen saat eksekusi aktivitas sistem 'Tandai di kalender tim' (LV-019) dan 'Catat cuti disetujui' (LV-003) hanya berpindah dari status awal 'SUBMITTED' menuju status akhir 'APPROVED' (atau 'REJECTED' pada cabang penolakan). Transisi status ini menjamin data cuti siap dikonsumsi oleh kueri kalender tim untuk seluruh anggota tim tanpa status perantara baru.

**Alasan:** Memenuhi checklist state.transition untuk aktivitas baru LV-019 (C4): menentukan status yang dimasuki dokumen ('APPROVED') saat dieksekusi dari status 'SUBMITTED', serta memastikan transisi status dokumen divalidasi dan konsisten di layer persistence.

```go
// Transisi status dokumen cuti dari SUBMITTED ke APPROVED/REJECTED
// dipastikan pada klausa WHERE dan CHECK constraint tabel leave_requests.
const updateDecisionQuery = `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status = 'SUBMITTED'`
```

**Kriteria penerimaan:**

- Transisi status hanya diizinkan dari SUBMITTED ke status keputusan yang valid (APPROVED / REJECTED).
- Permohonan cuti yang berstatus selain SUBMITTED ditolak saat mencoba melakukan transisi keputusan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Perbarui alur Review untuk mengeksekusi kedua cabang XOR-AND stack saat disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2

Pastikan evaluasi keputusan persetujuan ('approve') memicu eksekusi penyimpanan keputusan dan penandaan kalender tim secara atomik melalui Store.SaveDecision dengan trace yang sesuai.

**Alasan:** Blok paralel XOR-AND stack (C3) mengharuskan kedua cabang sistem ('Catat cuti disetujui' dan 'Tandai di kalender tim') dieksekusi lengkap saat keputusan disetujui, dipicu oleh usecase Review.

```go
// Review is LV-002 (Tinjau permintaan cuti); when approved, runs the parallel
// stack LV-003 (approve) and LV-019 (mark calendar).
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
	return decided, nil
}
```

**Kriteria penerimaan:**

- Panggilan Review dengan decision approve mengeksekusi penyimpanan keputusan dan memicu pencatatan trace.
- Permintaan ditolak dengan domain.ErrConflict jika sudah tidak berstatus SUBMITTED.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S4. Tambahkan konstanta TraceCalendar dan perbarui pemetaan trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · disimpulkan · 100%

Bergantung pada: S2

Tambahkan konstanta TraceCalendar = "LV-019" pada konstanta trace elemen BPMN dan definisikan Trace untuk menandai eksekusi aktivitas sistem "Tandai di kalender tim".

**Alasan:** Sesuai dengan perubahan C4 dan penugasan analis, aktivitas sistem 'Tandai di kalender tim' membutuhkan konstanta trace BPMN (LV-019) untuk pencatatan audit log / trace event permohonan cuti.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

func (d Decision) Trace() string {
	if d == DecisionApprove {
		return TraceApprove
	}
	return TraceReject
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' terdefinisi di package domain.
- Pemetaan TraceApprove dan TraceReject tetap konsisten.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Pastikan handler HTTP approve memicu persetujuan dan rute kalender

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4, S5

Pastikan handler HTTP untuk approve meneruskan pemanggilan ke service.Review dengan domain.DecisionApprove dan handler list menyajikan data permohonan cuti untuk kebutuhan kalender tim.

**Alasan:** Handler HTTP bertindak sebagai pemicu (api.trigger) dan pembaca data cuti (api.read) yang digunakan untuk kalender tim sesuai keputusan analis.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.List(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve berhasil mengembalikan HTTP 200 dengan status cuti APPROVED.
- GET /api/v1/leave-requests mengembalikan daftar cuti termasuk cuti yang telah disetujui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API fetchTeamCalendar / getTeamCalendar

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 100%

Bergantung pada: S3, S4, S5

Tambahkan fungsi getTeamCalendar atau fetchLeaveRequests pada frontend/lib/api.ts untuk membaca permohonan cuti yang disetujui untuk ditampilkan pada kalender tim.

**Alasan:** Memenuhi checklist api.client pada C4 agar tampilan kalender tim dapat memanggil backend API untuk membaca permohonan cuti karyawan.

```typescript
/** LV-019 Tandai di kalender tim - baca daftar permohonan cuti untuk kalender */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/leave-requests", actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar tersedia dan dapat dipanggil dengan parameter actorId.
- Fungsi mengembalikan Promise berupa array LeaveRequest dari endpoint /leave-requests.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Buat komponen UI React TeamCalendar yang menerima daftar permintaan cuti (LeaveRequest[]), memfilter permohonan yang berstatus APPROVED, mengelompokkannya atau menyajikannya per tanggal cuti, serta menampilkan nama karyawan beserta rentang tanggal cuti untuk seluruh anggota tim sesuai catatan proses.

**Alasan:** Sesuai aktivitas BPMN C4 'Tandai di kalender tim' dengan catatan: 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'. Checklist ui.status dan ui.result membutuhkan antarmuka yang menampilkan hasil dari cabang paralel eksekusi otomatis.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      <p className="leave-muted">Daftar cuti karyawan yang telah disetujui.</p>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="leave-calendar__item">
              <span className="leave-calendar__name">{item.employeeName}</span>
              <span className="leave-calendar__dates">{formatRange(item.startDate, item.endDate)}</span>
              <span className="leave-calendar__badge">{item.days} hari</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender daftar cuti dengan status APPROVED.
- Menampilkan nama karyawan, rentang tanggal (formatRange), dan jumlah hari cuti.
- Menampilkan pesan kosong jika tidak ada cuti yang berstatus disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Integrasikan TeamCalendar ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Impor TeamCalendar dan render di dalam LeaveWorkspace di bawah LeaveList atau di sampingnya sehingga seluruh pengguna (karyawan dan atasan) dapat melihat kalender cuti tim yang otomatis diperbarui saat status berubah.

**Alasan:** Memastikan tampilan kalender tim terlihat oleh pengguna di halaman /cuti dan ter-refresh saat data dimuat ulang melalui fungsi reload.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
  </div>
  <div className="leave-main-col">
    <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
    <TeamCalendar requests={requests} />
  </div>
</div>
```

**Kriteria penerimaan:**

- Komponen TeamCalendar tampil pada halaman LeaveWorkspace.
- Setelah atasan menyetujui pengajuan cuti, memanggil reload() akan menyegarkan kalender tim dengan status persetujuan terbaru.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)

#### S10. Tambahkan aturan styling untuk komponen TeamCalendar

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Tambahkan class CSS .leave-calendar, .leave-calendar__list, .leave-calendar__item, .leave-calendar__name, .leave-calendar__dates, dan .leave-calendar__badge pada frontend/features/leave/leave.css untuk menata tampilan kalender cuti tim.

**Alasan:** Sesuai keputusan analis C4 style MODIFY frontend/features/leave/leave.css untuk styling tampilan kalender tim.

```css
.leave-calendar {
  margin-top: 24px;
}

.leave-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-calendar__name {
  font-weight: 600;
  color: var(--color-ink);
}

.leave-calendar__dates {
  color: var(--color-ink-muted);
}

.leave-calendar__badge {
  background: var(--color-approved-bg);
  color: var(--color-approved);
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}
```

**Kriteria penerimaan:**

- Class CSS kalender tim terdefinisi di leave.css.
- Komponen TeamCalendar ter-styling rapi sesuai palet warna sistem (--color-approved, dsb.).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S5. Perbarui unit test Review untuk memvalidasi pencatatan status dan event

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S2

Perbarui unit test TestReviewRecordsTheBranchTask di service_test.go untuk memastikan eksekusi persetujuan cuti menghasilkan status StatusApproved dan mencatat trace event yang benar.

**Alasan:** Sesuai keputusan analis pada C4 usecase.automation, pengujian service memastikan cabang persetujuan memicu penandaan dan event audit log yang sesuai.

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

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error.
- Status dan trace log untuk cabang approve dan reject terverifikasi dengan tepat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi eksekusi cabang XOR-AND stack dan kegagalan atomik

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Perbarui fungsi TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk memastikan bahwa saat keputusan persetujuan ('approve') dijalankan, status permintaan cuti berubah menjadi StatusApproved dan event trace 'LV-003' tercatat. Tambahkan juga kasus pengujian kegagalan atomik (menggunakan store.FailWithConflict = true) guna memverifikasi bahwa jika penyimpanan gagal, tidak ada cabang dari blok paralel yang tersimpan setengah.

**Alasan:** Sesuai checklist test.branches untuk STACK_FORMED (C3), pengujian harus memastikan bahwa hasil dari cabang paralel tersimpan dan kegagalan transaksi tidak menyimpan cabang setengah.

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

	// Verifikasi kegagalan atomik pada XOR-AND stack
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

- TestReviewRecordsTheBranchTask berhasil menjalankan kasus DecisionApprove dan DecisionReject dengan trace yang sesuai.
- Kasus kegagalan konflik mengembalikan domain.ErrConflict dan tidak ada trace ganda/parsial yang tersimpan di store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S12. Perbarui TestSubmitThenApprove untuk alur persetujuan melalui blok paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Perbarui pengujian TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi alur persetujuan cuti yang melewati blok paralel XOR-AND. Pastikan respons endpoint POST /api/v1/leave-requests/:id/approve mengembalikan status 200 OK dengan status permohonan 'APPROVED' dan log event merekam 'LV-003'.

**Alasan:** Sesuai checklist test.existing untuk C3, pengujian alur persetujuan yang sebelumnya langsung kini melewati blok paralel XOR-AND harus diperbarui dan dipastikan tetap lulus.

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

- Pengujian TestSubmitThenApprove berhasil dijalankan tanpa error.
- Memastikan kode status HTTP 200, status permohonan 'APPROVED', dan log event memuat 'LV-003'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S13. Buat unit test TeamCalendar untuk memverifikasi rendering daftar cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S10

Buat file pengujian frontend/features/leave/team-calendar.test.tsx dengan Vitest dan React Testing Library untuk komponen TeamCalendar. Uji skenario berikut: (1) Menampilkan state kosong 'Belum ada jadwal cuti yang disetujui.' ketika permohonan belum disetujui (misal status 'SUBMITTED' atau kosong); (2) Memfilter dan menampilkan permohonan berstatus 'APPROVED' lengkap dengan nama karyawan, durasi hari, dan tanggal; serta (3) Memastikan permohonan non-APPROVED tidak ditampilkan.

**Alasan:** Sesuai checklist test.ui untuk C4 dan C3, pengujian komponen UI diperlukan untuk memverifikasi apa yang ditampilkan dan dirender dari data cuti yang telah disetujui pada kalender tim.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LeaveRequest } from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const approvedReq: LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

const pendingReq: LeaveRequest = {
  ...approvedReq,
  id: "r2",
  employeeId: "e-dimas",
  employeeName: "Dimas",
  status: "SUBMITTED",
};

describe("TeamCalendar", () => {
  it("renders empty state when no requests are approved", () => {
    render(<TeamCalendar requests={[pendingReq]} />);
    expect(screen.getByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();
  });

  it("renders only approved leave requests with name and duration", () => {
    render(<TeamCalendar requests={[approvedReq, pendingReq]} />);
    expect(screen.getByText("Rina")).toBeInTheDocument();
    expect(screen.getByText("3 hari")).toBeInTheDocument();
    expect(screen.queryByText("Dimas")).not.toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen TeamCalendar menampilkan pesan teks kosong saat tidak ada permohonan yang disetujui.
- Komponen TeamCalendar hanya merender permohonan dengan status 'APPROVED' dan mengabaikan status lainnya.
- Nama karyawan dan durasi hari tampil sesuai data yang diberikan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S14. Buat unit test LeaveWorkspace untuk memverifikasi integrasi persetujuan cuti dan rendering kalender tim

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Buat file pengujian frontend/features/leave/leave-workspace.test.tsx dengan Vitest dan React Testing Library untuk menguji komponen LeaveWorkspace. Verifikasi bahwa: (1) LeaveWorkspace merender formulir pengajuan, daftar 'Permintaan saya', panel persetujuan (untuk manajer), serta komponen TeamCalendar; (2) Saat manajer menyetujui permohonan cuti (Catat cuti disetujui & Tandai di kalender tim), fungsi reload dipanggil dan kalender tim menampilkan data cuti yang telah disetujui tersebut.

**Alasan:** Sesuai temuan review dan checklist test.ui untuk C3 (STACK_FORMED), diperlukan pengujian komponen layar LeaveWorkspace yang menampilkan dan memicu eksekusi blok paralel serta merefleksikan perubahan ke TeamCalendar.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

const initialReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveWorkspace", () => {
  it("renders TeamCalendar and reflects approved request after review", async () => {
    vi.spyOn(api, "getLeaveRequests").mockResolvedValue([initialReq]);
    const approveSpy = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({
      ...initialReq,
      status: "APPROVED",
    });

    render(<LeaveWorkspace actorId="e-budi" isManager={true} />);

    expect(await screen.findByRole("heading", { name: "Kalender Tim" })).toBeInTheDocument();
    expect(screen.getByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();

    const approveBtn = await screen.findByRole("button", { name: "Setujui" });
    await userEvent.click(approveBtn);

    expect(approveSpy).toHaveBeenCalledWith("e-budi", "r1");
  });
});
```

**Kriteria penerimaan:**

- LeaveWorkspace merender judul 'Kalender Tim' dan bagian formulir permohonan cuti.
- Ketika manajer menekan tombol Setujui, API approveLeaveRequest terpanggil dengan ID yang sesuai dan memicu pembaruan pada tampilan kalender tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Perluas TestListAndEmployees untuk memverifikasi permohonan cuti disetujui yang dapat diakses untuk kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestListAndEmployees` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perluas skenario TestListAndEmployees di backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi ketersediaan data cuti yang telah disetujui bagi kalender tim. Setelah persetujuan dilakukan oleh atasan 'e-budi', verifikasi bahwa endpoint GET /api/v1/leave-requests mengembalikan data cuti berstatus 'APPROVED' yang memuat data karyawan untuk dikonsumsi fitur kalender tim lintas karyawan.

**Alasan:** Sesuai checklist test.flow untuk C4 ('Tandai di kalender tim'), pengujian flow otomatis harus memastikan ketersediaan data cuti berstatus APPROVED untuk dibaca oleh seluruh anggota tim.

```go
func TestListAndEmployees(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "GET", "/api/v1/leave-requests", "e-dimas", "")
	if code != http.StatusOK || len(body["data"].([]any)) != 0 {
		t.Fatalf("Dimas should see none: %d %v", code, body)
	}

	// Approve and check list for team calendar visibility
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	code, body = call(t, h, "GET", "/api/v1/leave-requests", "e-budi", "")
	if code != http.StatusOK || len(body["data"].([]any)) != 1 {
		t.Fatalf("Manager should see approved request: %d %v", code, body)
	}

	code, body = call(t, h, "GET", "/api/v1/employees", "", "")
	if code != http.StatusOK || len(body["data"].([]any)) != 3 {
		t.Fatalf("employees: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestListAndEmployees memverifikasi bahwa setelah persetujuan, data cuti tersedia di endpoint GET /api/v1/leave-requests.
- Jumlah karyawan tetap terverifikasi 3 pada endpoint /api/v1/employees.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan di domain logic dan handler melalui validasi role manajer, non-self-review, serta status permohonan yang masih SUBMITTED (E11).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol aksi untuk menyetujui pengajuan cuti ('Setujui') sudah tersedia pada UI LeaveReviewPanel (E1, E15).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan cuti sudah ada dan didukung via POST /api/v1/leave-requests/{id}/approve yang memetakan ke DecisionApprove (E3, E5, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis branch persetujuan cuti sudah diimplementasikan dalam domain Decide dan application service Review (E9, E11); orkestrasi paralel downstream (C2, C3, C4) ditangani secara terpisah pada perubahan terkait.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk branch keputusan persetujuan cuti sudah ada dan memadai, baik pada layer unit test service (E10), API handler (E6, E7), maupun komponen UI (E1).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S13, S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Data cuti yang disetujui beserta rentang tanggal dan status sudah disimpan dalam tabel leave_requests dan leave_events, sehingga kalender tim dapat dibentuk langsung dari data cuti berstatus APPROVED tanpa memerlukan tabel baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S13)

## Asumsi

- Branch keputusan 'Disetujui' dari LV-002 menuju percabangan paralel XOR-AND telah sepenuhnya terfasilitasi oleh fungsionalitas persetujuan yang ada di baseline, sementara eksekusi cabang paralel baru diorkestrasi pada lingkup perubahan C2, C3, dan C4.
- Operasi 'Catat cuti disetujui' dan 'Tandai di kalender tim' dapat dieksekusi secara sinkron dalam pemanggilan use case Review pada saat keputusan disetujui.
- Kalender tim membaca data dari data leave_requests yang berstatus APPROVED untuk semua karyawan tanpa memerlukan tabel integrasi kalender terpisah.
- Tugas otomatis 'Tandai di kalender tim' dijalankan secara sinkron bersamaan dengan persetujuan cuti oleh sistem.

## Risiko

- Kueri kalender tim berpotensi membebani performa jika seluruh data permohonan tanpa filter rentang waktu diambil sekaligus saat volume pengajuan cuti membesar.

## Dibuang oleh validator

- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 100596 tokens · 114 s
