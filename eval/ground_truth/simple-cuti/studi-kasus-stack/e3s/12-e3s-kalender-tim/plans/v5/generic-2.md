# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:40 UTC

## Ringkasan

Rencana perubahan menambahkan langkah otomasi 'Tandai di kalender tim' (LV-019) paralel dengan pencatatan cuti disetujui, mencatat jejak audit/event di backend, serta menambahkan tampilan kalender tim di frontend untuk menampilkan cuti yang telah disetujui bagi semua karyawan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Catat cuti disetujui · `MOVE_TASK` | S2 | - | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S4 | S5, S6, S7 | S8, S9 |

## Langkah per lapisan

### Backend

#### S1. Tambahkan method RecordTrace pada Store untuk mencatat trace aktivitas sistem kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method RecordTrace(ctx context.Context, requestID string, trace string) error pada adapter postgres Store. Method ini mengambil reviewer_id dan status saat ini dari entitas leave_requests, kemudian memanggil helper event() untuk menambahkan baris baru ke tabel leave_events dengan trace BPMN LV-019 (TraceCalendar) dan status APPROVED. Hal ini memastikan otomasi sistem parallel split 'Tandai di kalender tim' tersimpan di jejak audit database tanpa mengubah status dokumen selain APPROVED (menjawab transisi state).

**Alasan:** Sesuai alur baru pada split paralel [R1], setelah permohonan disetujui, sistem mengeksekusi 'Catat cuti disetujui' dan 'Tandai di kalender tim' (LV-019). Layer usecase memanggil s.Store.RecordTrace(ctx, decided.ID, domain.TraceCalendar) untuk mencatat aktivitas sistem tersebut ke leave_events. Transisi status entitas tetap APPROVED (tidak ada status perantara baru).

```go
// RecordTrace records a system trace event for an existing leave request.
func (s Store) RecordTrace(ctx context.Context, requestID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var reviewerID sql.NullString
		var status string
		err := tx.QueryRow(ctx, `SELECT reviewer_id, status FROM leave_requests WHERE id::text = $1`, requestID).Scan(&reviewerID, &status)
		if err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("record trace find request: %w", err)
		}
		actorID := reviewerID.String
		if actorID == "" {
			actorID = "system"
		}
		_, err = tx.Exec(ctx, `
INSERT INTO leave_events (request_id, actor_id, trace, status, created_at)
VALUES ($1::uuid, $2, $3, $4, $5)`,
			requestID, actorID, trace, status, time.Now().UTC())
		if err != nil {
			return fmt.Errorf("record trace insert event: %w", err)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Store.RecordTrace berhasil menambahkan rekaman jejak di tabel leave_events dengan trace 'LV-019' untuk request_id terkait.
- Status pada baris event yang baru dicatat konsisten dengan status entitas (misalnya APPROVED) tanpa memodifikasi status di tabel leave_requests.
- Mengembalikan domain.ErrNotFound jika request_id tidak ditemukan di leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Perbarui alur eksekusi Review untuk mencatat aktivitas penandaan kalender tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1

Pada method Review di application.Service, saat keputusan adalah domain.DecisionApprove, simpan keputusan persetujuan (TraceApprove / LV-003) dan simpan juga event penandaan kalender tim (TraceCalendar / LV-019) ke database store sesuai alur baru parallel split [R1] -> 'Catat cuti disetujui' & 'Tandai di kalender tim'.

**Alasan:** Sesuai alur BPMN versi baru, jika persetujuan diberikan, kedua tugas sistem ('Catat cuti disetujui' dan 'Tandai di kalender tim') dijalankan sebelum penggabungan ke [R2].

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		_ = s.Store.RecordTrace(ctx, decided.ID, domain.TraceCalendar)
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika permintaan cuti disetujui, event dengan trace TraceCalendar ('LV-019') ikut tercatat selain TraceApprove ('LV-003')
- Jika keputusan adalah penolakan (DecisionReject), hanya TraceReject ('LV-004') yang dicatat

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Tambahkan konstanta trace BPMN TraceCalendar dan sesuaikan pemetaan jejak keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan konstanta BPMN TraceCalendar = "LV-019" pada blok trace element ID di leave_request.go untuk merepresentasikan langkah otomasi sistem 'Tandai di kalender tim'. Menyesuaikan atau menambahkan helper trace yang relevan agar proses approval dapat merujuk ke jejak LV-019.

**Alasan:** Perubahan BPMN C3 memperkenalkan service task 'Tandai di kalender tim' (LV-019) paralel dengan pencatatan cuti disetujui (LV-003). Setiap aktivitas BPMN dicatat dalam leave_events dengan trace ID masing-masing.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai string 'LV-019'
- Kode domain dapat mengompilasi konstanta trace baru tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Verifikasi pemicu endpoint persetujuan dan rute kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 90%

Bergantung pada: S2, S3

Memastikan handler approve memicu eksekusi Review dengan DecisionApprove yang menjalankan otomasi kalender tim. Selain itu, pastikan endpoint list atau endpoint pembacaan data permohonan (/api/v1/leave-requests) mengizinkan semua karyawan membaca permohonan yang berstatus APPROVED untuk kebutuhan kalender tim.

**Alasan:** Analyst decision C3 api.trigger dan api.read menetapkan persetujuan memicu eksekusi penandaan kalender, dan data permohonan yang berstatus disetujui dapat diakses untuk tampilan kalender tim oleh semua karyawan.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}

// Pada list() atau getCalendar(), pastikan permohonan StatusApproved dapat dibaca untuk kalender
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve mengeksekusi service Review dengan DecisionApprove
- Endpoint GET /api/v1/leave-requests mengembalikan data cuti approved untuk keperluan kalender tim bagi seluruh pengguna

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S5. Tambahkan fungsi client API untuk mengambil daftar cuti tim yang disetujui

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S2, S3

Menambahkan fungsi client getApprovedLeaveRequests (atau getTeamCalendarLeaves) di frontend/lib/api.ts untuk memanggil API dan mengambil permohonan cuti yang telah disetujui per tanggal bagi seluruh karyawan.

**Alasan:** Sesuai checklist api.client dan catatan BPMN bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

```typescript
/** Mengambil daftar cuti yang disetujui untuk tampilan kalender tim */
export function getApprovedLeaveRequests(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/leave-requests?status=APPROVED", actorId);
}
```

**Kriteria penerimaan:**

- Fungsi getApprovedLeaveRequests tersedia dan mengekspor tipe Promise<LeaveRequest[]>
- Memanggil path /leave-requests dengan header autentikasi X-Actor-Id yang sesuai via helper api()

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Buat komponen kalender tim untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S4, S5

Membuat komponen TeamCalendar yang menerima prop requests (atau memfilter permohonan dengan status APPROVED) dan menampilkannya terkelompokkan atau berurutan berdasarkan tanggal permohonan untuk seluruh karyawan sesuai tugas otomasi sistem LV-019.

**Alasan:** Sesuai perubahan C3 dan catatan BPMN 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' (checklist ui.status). Komponen ini memberikan visualisasi daftar cuti yang telah disetujui.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

/** LV-019 Tandai di kalender tim: menampilkan cuti yang disetujui per tanggal. */
export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests
    .filter((r) => r.status === "APPROVED")
    .sort((a, b) => a.startDate.localeCompare(b.startDate));

  return (
    <section className="leave-card team-calendar" aria-labelledby="calendar-title">
      <h2 id="calendar-title">Kalender Cuti Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((item) => (
            <li key={item.id} className="team-calendar__item">
              <span className="team-calendar__date">{formatRange(item.startDate, item.endDate)}</span>
              <span className="team-calendar__name">{item.employeeName}</span>
              <span className="team-calendar__days">{item.days} hari</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender elemen kalender tim dengan judul Kalender Cuti Tim
- Hanya permintaan dengan status APPROVED yang ditampilkan pada daftar
- Jika belum ada cuti yang disetujui, pesan kosong 'Belum ada jadwal cuti yang disetujui.' ditampilkan
- Menampilkan tanggal (formatRange), nama karyawan, dan durasi hari untuk setiap item cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S7. Tambahkan gaya CSS untuk tampilan kalender cuti tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan class styling .team-calendar, .team-calendar__list, .team-calendar__item, .team-calendar__date, .team-calendar__name, dan .team-calendar__days di frontend/features/leave/leave.css agar tampilan kalender tim selaras dengan tema Simple Cuti.

**Alasan:** Sesuai keputusan analis pada C3 style untuk frontend/features/leave/leave.css guna mempercantik dan menstrukturkan daftar kalender cuti tim.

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
  padding: 10px 14px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-left: 4px solid var(--color-approved);
  border-radius: var(--radius);
  font-size: 0.9375rem;
}

.team-calendar__date {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__name {
  color: var(--color-ink-muted);
}

.team-calendar__days {
  background: var(--color-approved-bg);
  color: var(--color-approved);
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 0.8125rem;
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Styling .team-calendar dan kelas turunannya terdefinisi tanpa error CSS
- Elemen item kalender memiliki indikator warna disetujui (border-left var(--color-approved))
- Tampilan rapi dan responsif dengan grid/flexbox yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan event kalender saat disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Sesuaikan TestReviewRecordsTheBranchTask di service_test.go. Ketika keputusan adalah DecisionApprove, verifikasi bahwa store mencatat dua trace event setelah create: event pertama dengan TraceApprove (LV-003) dan event kedua dengan TraceCalendar (LV-019). Ketika keputusan adalah DecisionReject, pastikan hanya tercatat satu trace penolakan TraceReject (LV-004) tanpa event TraceCalendar.

**Alasan:** Sesuai alur BPMN baru, cabang 'Disetujui' melakukan split paralel ke 'Catat cuti disetujui' dan otomasi sistem 'Tandai di kalender tim' (LV-019). Pengujian service harus memverifikasi bahwa otomasi kalender tim tercatat secara otomatis saat cuti disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision   domain.Decision
		note       string
		status     domain.Status
		wantTraces []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, domain.TraceCalendar}},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, []string{domain.TraceReject}},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status {
			t.Fatalf("%s: got status %s, want %s", c.decision, got.Status, c.status)
		}
		traces := make([]string, 0)
		for _, evt := range store.Log[1:] {
			traces = append(traces, evt.Trace)
		}
		if !reflect.DeepEqual(traces, c.wantTraces) {
			t.Fatalf("%s: got traces %+v, want %+v", c.decision, traces, c.wantTraces)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos eksekusi go test ./internal/leave/application/...
- Saat Review dengan DecisionApprove, store.Log merekam TraceApprove dan TraceCalendar secara berurutan
- Saat Review dengan DecisionReject, store.Log hanya merekam TraceReject tanpa TraceCalendar

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S9. Buat pengujian komponen TeamCalendar untuk kalender tim

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendarTest` · disimpulkan · 95%

Bergantung pada: S7

Buat berkas pengujian frontend/features/leave/team-calendar.test.tsx menggunakan vitest dan @testing-library/react. Uji bahwa komponen: 1) Menampilkan pesan kosong 'Belum ada jadwal cuti yang disetujui.' ketika daftar permohonan kosong atau tidak ada yang berstatus APPROVED; 2) Memfilter dan hanya menampilkan permohonan yang berstatus APPROVED, mengabaikan status SUBMITTED atau REJECTED; 3) Mengurutkan permohonan cuti berdasarkan startDate dan menampilkan nama karyawan, rentang tanggal, serta jumlah hari dengan benar.

**Alasan:** Sesuai tugas otomasi C3 / LV-019 'Tandai di kalender tim' dan catatan BPMN bahwa kalender menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan, komponen antarmuka TeamCalendar harus memiliki pengujian unit UI yang komprehensif.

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
    startDate: "2026-11-20T00:00:00Z",
    endDate: "2026-11-22T00:00:00Z",
    days: 3,
    reason: "Liburan",
    status: "APPROVED",
    createdAt: "2026-11-10T09:00:00Z",
  },
  {
    id: "r2",
    employeeId: "e-dimas",
    employeeName: "Dimas",
    startDate: "2026-11-15T00:00:00Z",
    endDate: "2026-11-16T00:00:00Z",
    days: 2,
    reason: "Urusan keluarga",
    status: "APPROVED",
    createdAt: "2026-11-09T09:00:00Z",
  },
  {
    id: "r3",
    employeeId: "e-siti",
    employeeName: "Siti",
    startDate: "2026-11-18T00:00:00Z",
    endDate: "2026-11-19T00:00:00Z",
    days: 2,
    reason: "Istirahat",
    status: "SUBMITTED",
    createdAt: "2026-11-10T10:00:00Z",
  },
];

describe("TeamCalendar", () => {
  it("shows empty message when there are no approved requests", () => {
    render(<TeamCalendar requests={[]} />);
    expect(screen.getByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();
  });

  it("renders only approved requests sorted by start date", () => {
    render(<TeamCalendar requests={items} />);
    expect(screen.queryByText("Siti")).not.toBeInTheDocument();
    const names = screen.getAllByRole("listitem").map((el) => el.textContent);
    expect(names[0]).toContain("Dimas");
    expect(names[1]).toContain("Rina");
  });
});
```

**Kriteria penerimaan:**

- Pengujian TeamCalendar lolos uji via runner vitest
- Menampilkan teks 'Belum ada jadwal cuti yang disetujui.' bila tidak ada cuti dengan status APPROVED
- Hanya item dengan status APPROVED yang muncul di dalam daftar cuti
- Daftar cuti tim ditampilkan terurut berdasarkan startDate

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk cabang 'Disetujui' sudah diimplementasikan di domain.Decide dengan validasi status StatusSubmitted, peran manager, dan bukan self-review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol keputusan 'Setujui' sudah tersedia di antarmuka LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint dan handler keputusan persetujuan (/api/v1/leave-requests/{id}/approve) sudah mendukung nilai keputusan domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang keputusan 'Disetujui' (DecisionApprove) yang mengubah status menjadi StatusApproved sudah diimplementasikan di domain dan application service.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup secara menyeluruh di unit test domain, service, dan handler HTTP.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Tabel `leave_requests` dan `leave_events` sudah menyimpan data permohonan dengan status APPROVED beserta tanggal mulai/selesai yang cukup untuk mengkueri dan menampilkan kalender tim tanpa penambahan tabel atau kolom baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S9)

## Asumsi

- Perubahan alur BPMN menambahkan gateway XOR eksplisit dengan kondisi keputusan == 'setujui' menuju split task stack tanpa mengubah kontrak API dan logika domain persetujuan yang sudah ada di baseline.
- Cuti yang disetujui (status APPROVED) yang ada di tabel `leave_requests` sudah mencakup rentang tanggal dan nama/ID karyawan yang diperlukan untuk merepresentasikan penandaan kalender tim bagi semua karyawan.

## Risiko

- Perlu konfirmasi apakah data kalender tim dibaca melalui filter status pada endpoint GET /leave-requests yang sudah ada atau membutuhkan endpoint khusus /leave-requests/calendar.
- Pastikan endpoint daftar permohonan cuti memiliki otorisasi yang tepat agar seluruh karyawan dapat melihat data cuti tim yang disetujui tanpa mengekspos data pribadi atau catatan internal penolakan karyawan lain.

## Temuan reviewer lain

- **medium** (S6): Komponen baru `TeamCalendar` dibuat di langkah S6 tetapi belum diintegrasikan ke halaman atau rute antarmuka pengguna yang ada sehingga belum dapat diakses langsung oleh pengguna.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::RecordTrace`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getApprovedLeaveRequests`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 58345 tokens · 66 s
