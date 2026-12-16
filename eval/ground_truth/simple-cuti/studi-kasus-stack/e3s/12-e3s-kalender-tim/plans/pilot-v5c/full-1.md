# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:08 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan blok paralel stack XOR-AND ketika cuti disetujui, mencakup pencatatan cuti disetujui dan penandaan kalender tim secara atomik dalam satu transaksi di backend. Di frontend, dibuat komponen TeamCalendar untuk menampilkan data cuti seluruh karyawan yang berstatus APPROVED pada antarmuka LeaveWorkspace.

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
| Catat cuti disetujui · `STACK_FORMED` | S1, S2, S4 | S5, S6, S7 | S8, S9, S10 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S3 | S5, S6, S7 | S8, S10 |

## Langkah per lapisan

### Backend

#### S1. Pastikan penyimpanan status APPROVED dan penandaan kalender atomik dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui SaveDecision untuk memastikan bahwa transisi status permintaan cuti dari 'SUBMITTED' ke status tujuan (khususnya 'APPROVED' pada cabang persetujuan) dan event audit terkait dieksekusi secara atomik menggunakan pgx.BeginFunc. Karena kalender tim membaca data langsung dari record cuti yang berstatus 'APPROVED', tidak diperlukan status intermediate tambahan: transisi ke 'APPROVED' sekaligus menandai ketersediaan di kalender tim secara atomik. Jika ada kondisi konflik (misalnya status sudah bukan 'SUBMITTED' karena telah diputuskan pihak lain), kembalikan domain.ErrConflict.

**Alasan:** Sesuai alur BPMN baru C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED: Tandai di kalender tim), eksekusi kedua cabang ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersamaan secara atomik tanpa inkonsistensi data (state.sync_all), serta memastikan transisi status ke APPROVED (state.transition) hanya terjadi dari status SUBMITTED.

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

- Update pada leave_requests dan insert ke leave_events berjalan dalam satu blok transaksi pgx.BeginFunc.
- Transisi status hanya diperbolehkan dari status 'SUBMITTED'; jika baris tidak ditemukan atau status telah berubah, fungsi mengembalikan domain.ErrConflict.
- Ketika status berubah menjadi 'APPROVED', data cuti langsung aktif dan dapat dibaca oleh kalender tim.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Pastikan guard dan eksekusi seluruh cabang paralel pada Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Memperbarui dokumentasi dan memastikan fungsi Review mengevaluasi guard status SUBMITTED dan aturan reviewer bukan pemohon sendiri melalui domain.Decide, lalu menjalankan penyimpanan hasil keputusan ke store yang mengeksekusi kedua cabang blok paralel (LV-003 pencatatan cuti disetujui dan LV-019 penandaan kalender tim) secara atomik.

**Alasan:** Memenuhi checklist usecase.guard dan usecase.run_all pada stack XOR-AND C3 untuk memastikan bahwa keputusan persetujuan hanya dapat dilakukan saat kondisi valid dan menjalankan semua cabang paralel secara tuntas.

```go
// Review is LV-002 (Tinjau permintaan cuti). When approved, it enters the
// parallel stack executing both LV-003 and LV-019 atomically via SaveDecision.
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

- Permintaan selain status SUBMITTED ditolak dengan domain.ErrNotPending
- Peninjauan oleh pemohon sendiri ditolak dengan domain.ErrSelfReview
- Persetujuan memicu Store.SaveDecision dengan trace domain.TraceApprove dan status APPROVED

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S3. Tambah konstanta trace untuk task menandai kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1

Menambahkan konstanta TraceCalendar = "LV-019" pada blok konstanta trace BPMN di leave_request.go agar penandaan kalender tim dapat dilacak sesuai konvensi elemen BPMN yang ada pada domain.

**Alasan:** Sesuai keputusan analis untuk task LV-019 (C4, usecase.automation), setiap task BPMN memiliki konstanta trace unik untuk keperluan audit dan pelacakan transisi.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- domain.TraceCalendar terdefinisi sebagai 'LV-019'
- Kode domain dapat dikompilasi tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Pastikan respons keputusan review mengembalikan data cuti yang telah diperbarui

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2

Memverifikasi dan memastikan method review pada Handler mengembalikan objek LeaveRequest yang lengkap dengan status (APPROVED/REJECTED), reviewer_id, review_note, dan decided_at dalam payload respons HTTP 200 JSON data. Hal ini memenuhi kebutuhan pembacaan hasil pasca eksekusi blok paralel stack XOR-AND.

**Alasan:** Memenuhi checklist api.read untuk C3 agar screen atau client yang memanggil endpoint persetujuan (/api/v1/leave-requests/{id}/approve) menerima field hasil eksekusi blok paralel secara langsung.

```go
func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve mengembalikan HTTP 200 dengan payload data berisi status 'APPROVED'
- Field reviewer_id, review_note, dan decided_at terisi pada respons JSON

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S5. Buat komponen kalender tim untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Buat komponen TeamCalendar yang menyaring daftar permintaan cuti dengan status 'APPROVED' dan mengelompokkan atau menampilkannya berdasarkan rentang tanggal untuk seluruh karyawan sesuai catatan diagram pada task 'Tandai di kalender tim' (LV-019). Komponen menerima prop requests berupa array LeaveRequest dan merender daftar tanggal cuti dan nama karyawan yang disetujui.

**Alasan:** Memenuhi checklist ui.result untuk STACK_FORMED dan C4 (Tandai di kalender tim). Catatan BPMN menetapkan bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

```tsx
import type { LeaveRequest } from '@/lib/api';
import { formatRange } from './status';

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === 'APPROVED');
  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <span className="team-calendar__name">{r.employeeName}</span>
              <span className="team-calendar__dates">{formatRange(r.startDate, r.endDate)}</span>
              <span className="team-calendar__days">({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender judul 'Kalender Tim'.
- Menampilkan hanya permintaan cuti yang berstatus APPROVED.
- Menampilkan nama karyawan, rentang tanggal formatRange, dan jumlah hari untuk setiap cuti yang disetujui.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S6. Tampilkan TeamCalendar pada LeaveWorkspace dan perbarui data setelah keputusan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Impor TeamCalendar di LeaveWorkspace dan tampilkan pada grid workspace. Pastikan bahwa setelah aksi persetujuan atau penolakan pada LeaveReviewPanel selesai, fungsi reload dipanggil sehingga data permintaan cuti tersegarkan dan mencerminkan perubahan status APPROVED pada kalender tim.

**Alasan:** Menghubungkan komponen kalender tim ke halaman kerja cuti utama (/cuti) dan memastikan tampilan kalender tim diperbarui (refreshed) seketika setelah cabang persetujuan dijalankan.

```tsx
import { TeamCalendar } from './team-calendar';

// di dalam render LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    {manager && (
      <LeaveReviewPanel
        actorId={actorId}
        requests={requests}
        onDecided={reload}
      />
    )}
  </div>
  <div className="leave-grid__content">
    <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
    <TeamCalendar requests={requests} />
  </div>
</div>
```

**Kriteria penerimaan:**

- TeamCalendar dirender di dalam LeaveWorkspace dan menerima prop requests.
- Pemanggilan onDecided dari LeaveReviewPanel memicu refresh/reload sehingga kalender tim langsung menampilkan cuti yang baru disetujui.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Tambahkan gaya visual untuk komponen kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Tambahkan style CSS untuk kelas team-calendar, team-calendar__list, team-calendar__item, team-calendar__name, team-calendar__dates, dan team-calendar__days pada berkas leave.css mengikuti variabel CSS dan palet tema yang sudah ada.

**Alasan:** Memberikan tata letak dan penataan visual yang rapi dan konsisten dengan komponen leave-card lainnya untuk tampilan kalender cuti tim.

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
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  font-size: 0.875rem;
}

.team-calendar__name {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__dates {
  color: var(--color-ink-muted);
}

.team-calendar__days {
  font-size: 0.75rem;
  color: var(--color-accent);
}
```

**Kriteria penerimaan:**

- Kelas team-calendar dan sub-elemennya memiliki gaya layout yang konsisten dengan tema desain.
- Item cuti tim tersusun secara rapi menggunakan list tanpa bullet dan latar belakang bernuansa netral.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S8. Perbarui unit test service review untuk memvalidasi eksekusi atomik cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk memverifikasi bahwa ketika permintaan disetujui, alur masuk ke blok paralel stack XOR-AND. Pastikan trace event tercatat dengan benar untuk keputusan persetujuan dan verifikasi bahwa jika Store.SaveDecision mengembalikan error (misalnya ErrConflict), seluruh operasi review digagalkan dan mengembalikan error tanpa perubahan parsial.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4, pengujian service review harus memvalidasi eksekusi cabang paralel baru dan memastikan kegagalan pada salah satu cabang (SaveDecision conflict) membatalkan seluruh proses.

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

	store := leavetest.NewStore()
	store.FailWithConflict = true
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict on parallel save failure, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status APPROVED dan trace LV-003 pada persetujuan.
- TestReviewRecordsTheBranchTask memverifikasi status REJECTED dan trace LV-004 pada penolakan.
- TestReviewRecordsTheBranchTask memverifikasi pengembalian ErrConflict saat Store.SaveDecision gagal.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S9. Perbarui pengujian integrasi HTTP handler untuk persetujuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui fungsi TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go untuk memastikan endpoint POST /api/v1/leave-requests/{id}/approve berhasil memproses alur persetujuan yang melewati blok stack XOR-AND dan mengembalikan status 200 OK dengan status cuti APPROVED serta memvalidasi pencatatan event log yang dihasilkan.

**Alasan:** Sesuai keputusan C3 test.existing, alur persetujuan pada handler_test.go perlu diverifikasi untuk memastikan respon status 200 OK dan data status APPROVED setelah melalui stack XOR-AND.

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

- TestSubmitThenApprove mengembalikan kode status HTTP 200 OK saat persetujuan cuti berhasil.
- Payload respon mengandung atribut status dengan nilai APPROVED.
- Audit log store mencatat tepat 2 event dengan trace LV-001 dan LV-003.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S10. Buat komponen test untuk TeamCalendar

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendar` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Buat unit test TeamCalendar di frontend/features/leave/team-calendar.test.tsx untuk memvalidasi rendering daftar cuti yang disetujui (APPROVED) untuk seluruh karyawan, memformat rentang tanggal dengan benar, serta menampilkan pesan kosong bila tidak ada cuti yang berstatus APPROVED.

**Alasan:** Memenuhi checklist item test.ui pada C3 dan C4 untuk menguji komponen layar baru TeamCalendar yang menampilkan hasil cuti disetujui dari cabang paralel stack XOR-AND.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LeaveRequest } from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const items: LeaveRequest[] = [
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
  {
    id: "r2",
    employeeId: "e-dimas",
    employeeName: "Dimas",
    startDate: "2026-11-20T00:00:00Z",
    endDate: "2026-11-21T00:00:00Z",
    days: 2,
    reason: "Liburan",
    status: "SUBMITTED",
    createdAt: "2026-11-10T09:00:00Z",
  },
];

describe("TeamCalendar", () => {
  it("renders only approved requests across employees", () => {
    render(<TeamCalendar requests={items} />);
    expect(screen.getByText("Rina")).toBeInTheDocument();
    expect(screen.queryByText("Dimas")).not.toBeInTheDocument();
    expect(screen.getByText("(3 hari)")).toBeInTheDocument();
  });

  it("renders empty state when there are no approved requests", () => {
    render(<TeamCalendar requests={[items[1]]} />);
    expect(screen.getByText("Belum ada cuti yang disetujui.")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- TeamCalendar hanya merender item permintaan cuti yang berstatus APPROVED.
- TeamCalendar menampilkan nama karyawan dan durasi hari untuk cuti yang disetujui.
- TeamCalendar menampilkan pesan 'Belum ada cuti yang disetujui.' ketika tidak ada data cuti dengan status APPROVED.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Sistem belum memiliki modul state machine terpisah; penjagaan transisi status cuti sudah diterapkan di usecase domain (Decide) yang memastikan permintaan berstatus SUBMITTED dan peninjau bukan pemohon sendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti (LeaveReviewPanel) sudah memiliki tombol aksi untuk menyetujui permintaan cuti ('Setujui').)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (approve) sudah tersedia pada handler HTTP (/api/v1/leave-requests/{id}/approve) dan konstanta domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk percabangan 'Disetujui' sudah diimplementasikan di domain.Decide dan Service.Review, sedangkan eksekusi blok paralel stack (Tandai di kalender tim) dicakup pada perubahan C3 dan C4.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang keputusan persetujuan cuti sudah ada di backend (TestReviewRecordsTheBranchTask, TestErrorsMapToStatusAndCode) dan frontend (LeaveReviewPanel test).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Task LV-019 adalah service task sistem yang dijalankan otomatis secara paralel saat keputusan persetujuan cuti ('Disetujui') dibuat pada endpoint review yang sudah ada; tidak membutuhkan endpoint trigger HTTP mandiri.)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Kalender tim membaca data cuti yang sudah disetujui langsung dari tabel leave_requests (status APPROVED, start_date, end_date), sehingga tidak memerlukan tabel atau kolom baru di database.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (LV-019 adalah tugas otomatis sistem tanpa UI tersendiri. Tampilan status keputusan cuti dikelola pada task LV-007 ('Lihat keputusan cuti').)
- `ACTIVITY_ADDED:LV-019` `api.read`: tidak berlaku (Endpoint pembacaan daftar cuti atau daftar persetujuan sudah tersedia melalui endpoint list leave_requests yang ada.)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Tidak memerlukan fungsi API client baru di frontend karena eksekusi dilakukan di sisi backend oleh sistem.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Implementasi cabang 'Disetujui' pada kode baseline sudah sepenuhnya mendukung alur persetujuan (LV-003) dan penggabungan dengan blok paralel baru (C3/C4) ditangani oleh perubahan terkait.
- Pemberian persetujuan cuti memicu penandaan kalender tim secara sinkron dalam transaksi penyimpanan keputusan persetujuan yang sama.
- Penandaan di kalender tim dieksekusi secara otomatis oleh backend bersamaan dengan pencatatan persetujuan cuti, memanfaatkan data durasi tanggal dan status APPROVED pada leave_requests.

## Risiko

- Apakah kueri kalender tim memerlukan indeks komposit baru pada tabel leave_requests (misal: status, start_date, end_date) untuk performa pembacaan rentang tanggal?
- Jika data cuti berstatus APPROVED dalam sistem bertambah banyak, pembacaan dan penyaringan cuti untuk seluruh karyawan di kalender tim pada sisi klien (frontend) dapat mempengaruhi performa render apabila tidak dipaginasi atau difilter berdasarkan rentang bulan/tahun.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.review`)
- item: a style step cannot address this checklist item (`ui.result`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 98512 tokens · 95 s
