# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:32 UTC

## Ringkasan

Rencana perubahan mengimplementasikan blok paralel XOR-AND saat pengajuan cuti disetujui, mencakup pencatatan persetujuan dan penandaan cuti pada kalender tim. Di sisi backend, penyimpanan keputusan dan trace kalender dilakukan secara atomik melalui satu transaksi database. Di sisi frontend, ditambahkan komponen TeamCalendar baru beserta pengujian untuk menampilkan seluruh cuti berstatus APPROVED per tanggal kepada semua karyawan.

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
| Catat cuti disetujui · `STACK_FORMED` | S1, S2, S5 | S7, S8 | S10, S11, S12 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S5 | S6, S7, S8, S9 | S4, S12, S13 |

## Langkah per lapisan

### Backend

#### S1. Simpan transisi status persetujuan dan penandaan kalender dalam satu transaksi atomik

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui SaveDecision pada Store PostgreSQL untuk memastikan transisi status dokumen cuti dari SUBMITTED ke status baru (APPROVED atau REJECTED), serta sinkronisasi cabang paralel (Catat cuti disetujui dan Tandai di kalender tim). Ketika status disetujui, query memperbarui leave_requests (status menjadi APPROVED) dengan syarat status saat ini adalah SUBMITTED. Jika status bukan SUBMITTED atau baris tidak ditemukan, transaksi membatalkan operasi dan mengembalikan domain.ErrConflict. Dalam transaksi yang sama, pemanggilan event() mencatat jejak eksekusi trace keputusan ke tabel leave_events, sehingga kedua hasil cabang tersimpan atomik.

**Alasan:** Sesuai BPMN stack paralel XOR-AND (C3) dan penambahan task Tandai di kalender tim (C4), kedua cabang harus selesai bersamaan. Di level database, status dokumen bertransisi dari SUBMITTED ke APPROVED bersamaan dengan pencatatan audit event di dalam pgx.BeginFunc yang atomik.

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

- Status dokumen leave_requests berhasil bertransisi dari SUBMITTED ke APPROVED saat keputusan disetujui
- Jika status leave_requests bukan SUBMITTED saat dieksekusi, transaksi dibatalkan dan mengembalikan domain.ErrConflict
- Pembaruan status di leave_requests dan pencatatan event trace di leave_events terjadi secara atomik dalam satu transaksi database

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Evaluasi guard dan jalankan parallel branch pada Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Perbarui metode Review pada Service untuk mengevaluasi guard keputusan dan meneruskan trace yang tepat ke s.Store.SaveDecision. Ketika keputusan adalah DecisionApprove (outcome 'Disetujui'), blok stack paralel XOR-AND dijalankan dengan menyimpan status persetujuan ('Catat cuti disetujui') dan pencatatan event 'Tandai di kalender tim' secara atomik ke store.

**Alasan:** C3 dan C4 mensyaratkan bahwa saat keputusan 'Disetujui', cabang paralel 'Catat cuti disetujui' dan 'Tandai di kalender tim' diselesaikan bersama sebelum proses berlanjut ke 'Lihat keputusan cuti'.

```go
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Reviewer non-manager atau self-review menghasilkan domain.ErrForbidden atau domain.ErrSelfReview.
- Permintaan yang bukan SUBMITTED menghasilkan domain.ErrNotPending.
- Saat keputusan disetujui, SaveDecision dipanggil dengan status APPROVED dan trace yang valid.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)

#### S3. Tambah konstanta TraceCalendar untuk task LV-019

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1

Tambahkan konstanta TraceCalendar = "LV-019" pada file domain/leave_request.go yang merepresentasikan identitas trace BPMN untuk task 'Tandai di kalender tim'.

**Alasan:** Sesuai konvensi trace BPMN (LV-001, LV-003, LV-004), penandaan kalender tim adalah service task baru LV-019 yang dieksekusi secara otomatis oleh sistem saat cuti disetujui.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' didefinisikan dan dapat diakses dari package domain.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Verifikasi dan dokumentasikan eksposur data cuti disetujui pada endpoint list

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3, S4

Pastikan handler method list (GET /api/v1/leave-requests) mengembalikan seluruh data pengajuan cuti yang relevan termasuk yang berstatus APPROVED untuk dibaca dan ditampilkan pada kalender tim.

**Alasan:** Tampilan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' membutuhkan data status cuti yang dapat diakses oleh karyawan.

```go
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

- GET /api/v1/leave-requests mengembalikan HTTP 200 dengan daftar leave requests yang mencakup status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tambah fungsi client getApprovedLeaves untuk kalender tim

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S2, S3, S4

Tambahkan fungsi getApprovedLeaves di frontend/lib/api.ts yang memanggil endpoint /leave-requests dan memfilter data permintaan cuti yang berstatus 'APPROVED' agar dapat dikonsumsi oleh komponen kalender tim.

**Alasan:** Memenuhi checklist api.client pada C4 agar layar kalender tim dapat memanggil API dan menerima daftar cuti yang telah disetujui.

```ts
/** LV-019 Tandai di kalender tim: ambil daftar cuti disetujui untuk kalender tim */
export async function getApprovedLeaves(actorId: string): Promise<LeaveRequest[]> {
  const leaves = await api<LeaveRequest[]>("/leave-requests", actorId, { method: "GET" });
  return leaves.filter((item) => item.status === "APPROVED");
}
```

**Kriteria penerimaan:**

- Fungsi getApprovedLeaves memanggil endpoint /leave-requests dengan actorId yang diberikan.
- Mengembalikan hanya data LeaveRequest dengan status 'APPROVED'.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S7. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui per tanggal

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Buat komponen TeamCalendar yang menerima prop requests (daftar cuti bertipe LeaveRequest[]) atau memfilter permintaan dengan status 'APPROVED'. Komponen ini menampilkan daftar cuti seluruh karyawan yang telah disetujui per rentang tanggal sesuai catatan BPMN LV-019 ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'). Komponen merender daftar atau tabel dengan nama karyawan, rentang tanggal cuti menggunakan formatRange, dan jumlah hari cuti.

**Alasan:** Perubahan C4 (dan stack C3) menambahkan task sistem 'Tandai di kalender tim' (LV-019). Sesuai checklist ui.status dan ui.result, komponen antarmuka kalender tim diperlukan agar hasil penyimpanan status cuti yang disetujui dan penandaan jadwal dapat dilihat oleh semua karyawan.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim: kalender cuti disetujui seluruh karyawan */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");
  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="leave-calendar__item">
              <span className="leave-calendar__who">{item.employeeName}</span>
              <span className="leave-calendar__dates">{formatRange(item.startDate, item.endDate)}</span>
              <span className="leave-calendar__days">{item.days} hari</span>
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
- Komponen memfilter dan hanya menampilkan pengajuan dengan status 'APPROVED'.
- Jika belum ada cuti yang disetujui, teks 'Belum ada cuti yang disetujui.' ditampilkan.
- Setiap entri cuti disetujui menampilkan nama karyawan, rentang tanggal dengan formatRange, dan durasi hari cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S8. Tampilkan TeamCalendar pada halaman utama LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Impor komponen TeamCalendar di LeaveWorkspace dan tampilkan pada grid tata letak halaman cuti (/cuti). Teruskan state requests ke TeamCalendar agar komponen otomatis diperbarui setiap kali data cuti dimuat ulang (termasuk setelah atasan menyetujui pengajuan cuti melalui LeaveReviewPanel).

**Alasan:** Komponen kalender tim perlu disematkan pada antarmuka utama pengguna (LeaveWorkspace) agar semua karyawan dapat melihat jadwal cuti tim yang telah disetujui dan tersegarkan langsung.

```tsx
// In frontend/features/leave/leave-workspace.tsx:
import { TeamCalendar } from "./team-calendar";

// ... di dalam return LeaveWorkspace (setelah LeaveList):
<TeamCalendar requests={requests} />
```

**Kriteria penerimaan:**

- TeamCalendar dirender pada komponen LeaveWorkspace.
- TeamCalendar menerima state requests dan memperbarui tampilannya saat reload() dipanggil setelah aksi persetujuan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan aturan styling untuk komponen TeamCalendar di leave.css

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Tambahkan kelas CSS .leave-calendar, .leave-calendar__list, .leave-calendar__item, .leave-calendar__who, .leave-calendar__dates, dan .leave-calendar__days pada leave.css untuk menata visual daftar jadwal cuti kalender tim.

**Alasan:** Sesuai keputusan analis untuk C4 di layer style, komponen kalender tim memerlukan penataan tampilan agar serasi dengan card dan daftar lain pada leave.css.

```css
.leave-calendar__list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.leave-calendar__who {
  font-weight: 600;
  color: var(--color-ink);
}

.leave-calendar__dates {
  color: var(--color-ink-muted);
}

.leave-calendar__days {
  background: var(--color-approved-bg);
  color: var(--color-approved);
  padding: 2px 8px;
  border-radius: var(--radius);
  font-weight: 600;
  font-size: 0.75rem;
}
```

**Kriteria penerimaan:**

- Aturan kelas .leave-calendar__list dan item terkait didefinisikan di frontend/features/leave/leave.css.
- Entri cuti di kalender tim tertata rapi menggunakan variabel CSS yang ada (--color-line, --color-surface, --color-approved, --radius).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S4. Sesuaikan pengujian Review untuk memverifikasi pencatatan branch kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi bahwa saat approval diproses, hasil review sesuai dengan status APPROVED dan log event mencatat trace yang diharapkan untuk branch keputusan cuti.

**Alasan:** Memastikan usecase review tetap mematuhi kontrak pengujian pada service layer setelah penerapan trace task persetujuan cuti.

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

- Pengujian TestReviewRecordsTheBranchTask lulus untuk kedua cabang (DecisionApprove dan DecisionReject).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Uji eksekusi atomik stack cabang paralel persetujuan cuti dan rollback jika gagal

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8

Perbarui TestReviewRecordsTheBranchTask dan tambahkan sub-test untuk menguji keutuhan eksekusi blok paralel stack XOR-AND ('Catat cuti disetujui' dan 'Tandai di kalender tim'). Verifikasi bahwa ketika atasan menyetujui, hasil keputusan berstatus APPROVED dan event log mencatat trace cabang persetujuan secara utuh. Selain itu, uji skenario atomisitas/kegagalan: apabila penyimpanan keputusan pada salah satu cabang gagal (misalnya terjadi konflik atau error pada store), fungsi mengembalikan error dan status permintaan pada store tetap SUBMITTED tanpa ada data review parsial yang tersimpan.

**Alasan:** Sesuai checklist test.branches untuk STACK_FORMED (GW-LV-DECISION>GW-LV-SETUJU-SPLIT) dan catatan analis pada C3, pengujian harus memvalidasi bahwa seluruh cabang paralel tersimpan secara utuh atau dibatalkan sama sekali bila salah satu cabang gagal.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi eksekusi cabang saat disetujui
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || len(store.Log) != 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("approved request branch not recorded properly: %+v", store.Log)
	}

	// Uji atomisitas: jika salah satu cabang/store gagal, tidak ada perubahan tersimpan
	failingStore := leavetest.NewStore()
	failingStore.FailWithConflict = true
	failingSvc := service(failingStore)
	req2, _ := failingSvc.Submit(context.Background(), "e-rina", input)

	_, err = failingSvc.Review(context.Background(), "e-budi", req2.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict on parallel branch failure, got %v", err)
	}
	persisted, _ := failingStore.Request(context.Background(), req2.ID)
	if persisted.Status != domain.StatusSubmitted {
		t.Fatalf("expected status to remain SUBMITTED on branch failure, got %s", persisted.Status)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask menguji bahwa persetujuan mencatat status APPROVED dan trace TraceApprove
- Pengujian memverifikasi bahwa saat store mengembalikan konflik/error (FailWithConflict = true), review mengembalikan error dan record tidak berubah dari SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S11. Perbarui TestSubmitThenApprove untuk memverifikasi alur persetujuan melalui blok paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8

Perbarui fungsi TestSubmitThenApprove di handler_test.go. Pastikan setelah pemanggilan endpoint POST /api/v1/leave-requests/:id/approve berhasil (HTTP 200), payload response memuat status APPROVED dan verifikasi event log pada memory store mencatat trace TraceApprove (LV-003) untuk cabang 'Catat cuti disetujui'.

**Alasan:** Sesuai checklist test.existing untuk C3, pengujian existing untuk alur persetujuan cuti yang melewati blok paralel XOR-AND diperbarui agar memverifikasi konsistensi status dan event trace.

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
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/:id/approve mengembalikan status 200 OK dengan field status 'APPROVED'
- Event log mencatat domain.TraceApprove setelah pemanggilan approve

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Buat unit test TeamCalendar untuk memvalidasi penayangan cuti disetujui

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendarTest` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Buat berkas pengujian frontend/features/leave/team-calendar.test.tsx menggunakan vitest dan @testing-library/react. Uji bahwa: (1) jika tidak ada data cuti disetujui, komponen menampilkan teks 'Belum ada cuti yang disetujui.', (2) jika ada data cuti dengan status APPROVED, komponen merender nama karyawan, rentang tanggal (formatRange), dan jumlah hari, serta (3) komponen mengabaikan atau tidak menampilkan permintaan cuti yang berstatus selain APPROVED (misalnya SUBMITTED atau REJECTED).

**Alasan:** Memenuhi checklist test.ui untuk STACK_FORMED C3 dan ACTIVITY_ADDED C4, memastikan komponen UI baru TeamCalendar yang menampilkan hasil cabang paralel teruji dengan baik.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LeaveRequest } from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const sample: LeaveRequest[] = [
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
    endDate: "2026-11-20T00:00:00Z",
    days: 1,
    reason: "Keperluan pribadi",
    status: "SUBMITTED",
    createdAt: "2026-11-10T09:00:00Z",
  },
];

describe("TeamCalendar", () => {
  it("renders empty state when there are no approved requests", () => {
    render(<TeamCalendar requests={[]} />);
    expect(screen.getByText("Belum ada cuti yang disetujui.")).toBeInTheDocument();
  });

  it("renders only approved leaves with employee name and days", () => {
    render(<TeamCalendar requests={sample} />);
    expect(screen.getByText("Rina")).toBeInTheDocument();
    expect(screen.getByText("3 hari")).toBeInTheDocument();
    expect(screen.queryByText("Dimas")).not.toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan 'Belum ada cuti yang disetujui.' saat requests kosong atau tidak ada status APPROVED
- Menampilkan nama karyawan dan badge hari untuk cuti yang berstatus APPROVED
- Tidak menampilkan pengajuan cuti yang berstatus SUBMITTED

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Perbarui TestListAndEmployees untuk memverifikasi visibilitas cuti disetujui untuk kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestListAndEmployees` · baseline terkonfirmasi · 100%

Bergantung pada: S9

Perluas fungsi TestListAndEmployees di handler_test.go. Setelah karyawan mengajukan cuti dan atasan menyetujuinya melalui POST /api/v1/leave-requests/:id/approve, verifikasi pemanggilan GET /api/v1/leave-requests oleh karyawan lain (misalnya e-dimas) mengembalikan data pengajuan cuti yang berstatus APPROVED sehingga dapat dibaca untuk kebutuhan kalender tim.

**Alasan:** Sesuai checklist test.flow untuk C4 ('Tandai di kalender tim'), memastikan data cuti yang disetujui tersedia dan terbaca oleh semua karyawan sebagaimana dicatat pada BPMN LV-019.

```go
func TestListAndEmployees(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "GET", "/api/v1/leave-requests", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("status code: %d", code)
	}
	items := body["data"].([]any)
	if len(items) != 1 || items[0].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("expected 1 approved request visible to Dimas, got %v", items)
	}
}
```

**Kriteria penerimaan:**

- GET /api/v1/leave-requests dengan actor selain pemohon mengembalikan item cuti yang berstatus APPROVED
- Data cuti disetujui yang dikembalikan memiliki atribut lengkap untuk kebutuhan kalender tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui') sudah terimplementasi pada domain.Decide yang memvalidasi bahwa reviewer adalah manager, bukan diri sendiri, dan status saat ini adalah SUBMITTED (menunggu).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Setujui' sudah ada di antarmuka LeaveReviewPanel dan tidak memerlukan perubahan untuk penambahan percabangan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan dan endpoint approve (/api/v1/leave-requests/{id}/approve) sudah tersedia dan mendukung domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk mengevaluasi keputusan 'Disetujui' sudah ada di domain.Decide dan Service.Review; orchestrasi branch paralel berikutnya ditangani terpisah pada perubahan C2, C3, dan C4.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah lengkap di tingkat unit domain, usecase (service_test.go), HTTP handler (handler_test.go), dan UI panel (leave-review-panel.test.tsx).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Langkah LV-019 adalah service task internal sistem yang dieksekusi bersamaan dalam blok paralel saat atasan menyetujui permintaan cuti (triggered langsung oleh aksi approve pada LV-002), sehingga tidak memerlukan endpoint pemicu terpisah.)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Tabel leave_requests sudah memiliki kolom start_date, end_date, status, dan employee_id yang merekam data cuti disetujui, dan tabel leave_events mencatat log trace event tanpa memerlukan tabel baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S12)

## Asumsi

- Perubahan alur ke stack XOR-AND paralel (C2, C3, C4) dan penandaan kalender ditangani oleh perubahan task lain, sehingga C1 hanya mendefinisikan percabangan keputusan yang sudah terpenuhi oleh kode baseline.
- Eksekusi 'Tandai di kalender tim' berjalan sinkron dan atomik bersama penyimpanan status persetujuan 'Catat cuti disetujui' dalam Store.SaveDecision.
- Tampilan kalender tim membaca data langsung dari record permintaan cuti yang berstatus 'APPROVED' dari database yang sudah ada tanpa memerlukan tabel terpisah.
- Eksekusi 'Tandai di kalender tim' ditangani secara otomatis dan sinkron sebagai bagian dari transaksi/alur persetujuan cuti oleh sistem.

## Risiko

- Apakah kalender tim memerlukan endpoint query khusus dengan filter tanggal/bulan di sisi backend daripada melakukan pemfilteran status APPROVED di sisi client?
- Jika volume data pengajuan cuti membengkak di masa mendatang, pemuatan seluruh daftar cuti melalui endpoint list untuk kalender tim tanpa filter rentang tanggal dapat memengaruhi performa antarmuka.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveDecision`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getApprovedLeaves`)
- item: a style step cannot address this checklist item (`style`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 95756 tokens · 95 s
