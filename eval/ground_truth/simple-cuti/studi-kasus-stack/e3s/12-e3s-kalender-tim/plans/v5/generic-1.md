# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:39 UTC

## Ringkasan

Rencana ini menambahkan langkah otomatis 'Tandai di kalender tim' saat cuti disetujui. Backend diperbarui untuk mencatat trace event LV-019 dan menyediakan daftar cuti yang disetujui, sementara frontend menambahkan komponen kalender tim untuk menampilkan jadwal cuti yang disetujui bagi semua karyawan.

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
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S4 | S5, S6, S7, S8 | S9, S10 |

## Langkah per lapisan

### Backend

#### S1. Tambahkan method RecordEvent pada Store postgres untuk mencatat event trace seperti LV-019

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Implementasikan method RecordEvent(ctx context.Context, requestID string, trace string) error pada Store postgres di backend/internal/leave/adapter/postgres/store.go. Method ini membaca permintaan cuti berdasarkan requestID untuk memperoleh reviewer_id/employee_id dan status terkini (misalnya APPROVED), kemudian menyisipkan baris baru ke tabel leave_events dengan trace LV-019 (TraceCalendar) dan status dokumen saat itu. Ini menyelesaikan transisi langkah penandaan kalender tim pada state store tanpa mengubah status dokumen dari APPROVED.

**Alasan:** Langkah usecase 'Eksekusi pencatatan penandaan kalender tim saat persetujuan cuti diproses' memanggil s.Store.RecordEvent(ctx, decided.ID, domain.TraceCalendar) untuk mencatat LV-019. Method ini menyediakan implementasi penyimpanan event trace ke PostgreSQL sesuai skema tabel leave_events dan mengonfirmasi transisi status dokumen tetap APPROVED.

```go
func (s Store) RecordEvent(ctx context.Context, requestID string, trace string) error {
	req, err := s.Request(ctx, requestID)
	if err != nil {
		return fmt.Errorf("record event get request: %w", err)
	}
	actorID := req.ReviewerID
	if actorID == "" {
		actorID = req.EmployeeID
	}
	_, err = s.Pool.Exec(ctx, `
INSERT INTO leave_events (request_id, actor_id, trace, status, created_at)
VALUES ($1::uuid, $2, $3, $4, now())`,
		requestID, actorID, trace, req.Status)
	if err != nil {
		return fmt.Errorf("record event: %w", err)
	}
	return nil
}
```

**Kriteria penerimaan:**

- Store.RecordEvent berhasil menyisipkan baris event pada tabel leave_events dengan trace LV-019 dan status permintaan terkini (APPROVED).
- Mengembalikan domain.ErrNotFound jika requestID tidak ditemukan di database.
- Status dari leave_requests tidak termodifikasi atau tetap berada pada status dokumen yang valid (APPROVED).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S2. Tambahkan konstanta trace identifier untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Tambahkan konstanta TraceCalendar = "LV-019" pada leave_request.go untuk merepresentasikan langkah sistem otomatis 'Tandai di kalender tim'.

**Alasan:** Sesuai BPMN elemen baru (C3), aktivitas sistem otomatis 'Tandai di kalender tim' membutuhkan penanda trace tersendiri agar audit event leave_events mencatat eksekusi tugas kalender.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar terdefinisi bernilai 'LV-019'.
- Dapat diimpor dan digunakan oleh layer usecase/application dan store.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Eksekusi pencatatan penandaan kalender tim saat persetujuan cuti diproses

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Perbarui method Review pada Service agar saat keputusan adalah DecisionApprove, setelah SaveDecision mencatat TraceApprove, sistem otomatis memicu langkah 'Tandai di kalender tim' dengan menyimpan trace event TraceCalendar (LV-019) ke store atau memanggil store.RecordCalendarMark.

**Alasan:** Sesuai diagram BPMN, cabang 'Disetujui' melakukan split paralel: mencatat persetujuan cuti dan menandai di kalender tim sebelum pengajuan cuti dianggap selesai ditinjau.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika manager menyetujui pengajuan, event trace LV-019 tercatat di samping trace LV-003.
- Ketika manager menolak pengajuan, trace LV-019 tidak tercatat.
- Persetujuan tetap gagal jika langkah penyimpanan kalender/event menghasilkan error.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perluas handler list atau tambahkan dukungan filter cuti kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 90%

Bergantung pada: S2, S3

Sesuaikan handler HTTP list atau endpoint kalender agar karyawan maupun manajer dapat membaca seluruh data permintaan cuti berstatus APPROVED untuk ditampilkan pada kalender tim sesuai catatan diagram ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan').

**Alasan:** Karyawan membutuhkan akses data cuti yang telah disetujui oleh seluruh karyawan untuk mengisi kalender tim.

```go
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	statusFilter := r.URL.Query().Get("status")
	list, err := h.Service.ListApprovedCalendar(r.Context(), actor(r), statusFilter)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- Endpoint list mengembalikan daftar pengajuan cuti yang telah disetujui untuk seluruh anggota tim saat dipanggil dengan filter kalender atau status APPROVED.
- Mengembalikan format respons JSON { "data": [...] } dengan status 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `frontend/lib/api.ts:41-52` (exemplar)

### Frontend

#### S5. Tambahkan fungsi client API untuk mengambil cuti kalender tim

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S2, S3

Tambahkan fungsi getApprovedLeaveCalendar pada frontend/lib/api.ts yang memanggil endpoint GET /leave-requests?status=APPROVED untuk mendapatkan daftar pengajuan cuti yang sudah disetujui untuk ditampilkan pada kalender tim.

**Alasan:** Layar kalender tim membutuhkan fungsi client API terstandar untuk memuat data pengajuan cuti yang disetujui oleh seluruh karyawan.

```typescript
/** Mengambil daftar cuti yang disetujui untuk kalender tim (semua karyawan) */
export function getApprovedLeaveCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/leave-requests?status=APPROVED", actorId, {
    method: "GET",
  });
}
```

**Kriteria penerimaan:**

- Fungsi getApprovedLeaveCalendar dapat dipanggil dengan actorId dan mengembalikan Promise<LeaveRequest[]>.
- Request dikirim ke /api/v1/leave-requests?status=APPROVED dengan header yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S4, S5

Buat komponen React TeamCalendar yang memanggil getApprovedLeaveCalendar saat dimuat dan saat props refreshTrigger berubah. Tampilkan daftar jadwal cuti yang disetujui per tanggal dan nama karyawan untuk seluruh anggota tim sesuai catatan diagram proses ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'). Sediakan penanganan status loading, kosong, dan error.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist ui.status, penambahan task sistem 'Tandai di kalender tim' memerlukan antarmuka agar pengguna dapat melihat cuti karyawan yang telah disetujui.

```tsx
"use client";

import { useEffect, useState } from "react";
import { getApprovedLeaveCalendar, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  refreshTrigger?: number;
}

export function TeamCalendar({ actorId, refreshTrigger }: TeamCalendarProps) {
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    getApprovedLeaveCalendar(actorId)
      .then((data) => {
        setEvents(data);
        setError(null);
      })
      .catch(() => setError("Kalender tim tidak dapat dimuat."))
      .finally(() => setLoading(false));
  }, [actorId, refreshTrigger]);

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {loading ? (
        <p className="leave-muted">Memuat jadwal kalender...</p>
      ) : error ? (
        <p className="leave-error">{error}</p>
      ) : events.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar__list">
          {events.map((ev) => (
            <li key={ev.id} className="team-calendar__item">
              <span className="team-calendar__date">{formatRange(ev.startDate, ev.endDate)}</span>
              <span className="team-calendar__name">{ev.employeeName}</span>
              <span className="team-calendar__days">({ev.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender heading 'Kalender Cuti Tim'
- Memanggil getApprovedLeaveCalendar(actorId) dan menampilkan daftar cuti berstatus APPROVED dengan nama karyawan, rentang tanggal, dan jumlah hari
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui dan pesan error jika pemanggilan gagal

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S7. Integrasikan TeamCalendar ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S4, S5

Impor TeamCalendar dan tempatkan di dalam LeaveWorkspace di grid antarmuka cuti sehingga baik karyawan maupun manajer dapat melihat kalender tim yang diperbarui saat permintaan cuti baru diajukan atau disetujui.

**Alasan:** Pengguna di halaman /cuti perlu melihat kalender tim sesuai catatan diagram yang menetapkan bahwa kalender menampilkan cuti yang disetujui untuk semua karyawan.

```tsx
import { TeamCalendar } from "./team-calendar";

// di dalam LeaveWorkspace JSX:
return (
  <main className="leave-page">
    {/* header & filter actor */}
    <div className="leave-grid">
      <div className="leave-sidebar">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <TeamCalendar actorId={actorId} refreshTrigger={requests.length} />
      </div>
      <div className="leave-main">
        {manager && (
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
        )}
        <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- TeamCalendar ditampilkan di halaman LeaveWorkspace
- TeamCalendar otomatis memuat ulang data ketika daftar requests diperbarui (reload)

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Tambahkan aturan CSS untuk TeamCalendar pada leave.css

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Tambahkan style untuk kelas `.team-calendar`, `.team-calendar__list`, `.team-calendar__item`, `.team-calendar__date`, `.team-calendar__name`, dan `.team-calendar__days` untuk menyelaraskan tata letak kalender tim dengan kartu leave-card yang sudah ada.

**Alasan:** Menjaga konsistensi visual komponen TeamCalendar yang baru dengan elemen leave-card dan sistem variabel warna yang telah didefinisikan pada E2 dan E55.

```css
.team-calendar {
  margin-top: 24px;
}

.team-calendar__list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  font-size: 0.875rem;
}

.team-calendar__date {
  font-weight: 600;
  color: var(--color-ink);
}

.team-calendar__name {
  color: var(--color-accent);
  font-weight: 500;
}

.team-calendar__days {
  color: var(--color-ink-muted);
  margin-left: auto;
}
```

**Kriteria penerimaan:**

- Komponen kalender tim memiliki jarak margin dan tata letak daftar item yang rapi
- Item kalender menggunakan variabel desain yang konsisten (--color-page, --radius, --color-ink, dsb.)

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan trace kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Perbarui unit test TestReviewRecordsTheBranchTask di application/service_test.go untuk menguji langkah sistem otomatis 'Tandai di kalender tim' (LV-019). Ketika keputusan yang diambil adalah DecisionApprove, pastikan bahwa store.Log mencatat trace LV-003 (TraceApprove) dan trace LV-019 (TraceCalendar). Sementara itu, ketika keputusan adalah DecisionReject, pastikan hanya trace LV-004 (TraceReject) yang dicatat.

**Alasan:** Sesuai keputusan analis dan diagram proses C3 (ACTIVITY_ADDED: Tandai di kalender tim), eksekusi persetujuan cuti memicu pencatatan trace LV-019 secara otomatis di samping LV-003. Pengujian alur (test.flow) perlu memastikan langkah otomatis ini terekam dengan benar pada log event.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove, domain.TraceCalendar}},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, []string{domain.TraceSubmit, domain.TraceReject}},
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
		if len(store.Log) != len(c.traces) {
			t.Fatalf("%s: got %d events, want %d: %+v", c.decision, len(store.Log), len(c.traces), store.Log)
		}
		for i, tr := range c.traces {
			if store.Log[i].Trace != tr {
				t.Errorf("%s: event[%d] = %s, want %s", c.decision, i, store.Log[i].Trace, tr)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan (PASS) saat 'go test ./backend/internal/leave/application/...' dieksekusi.
- Store event log mencatat TraceCalendar (LV-019) setelah TraceApprove (LV-003) ketika pengajuan cuti disetujui.
- Store event log tidak mencatat TraceCalendar ketika pengajuan cuti ditolak (DecisionReject).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S10. Buat pengujian komponen TeamCalendar untuk memverifikasi daftar kalender cuti

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · disimpulkan · 100%

Bergantung pada: S8

Buat berkas unit test Vitest untuk komponen TeamCalendar di frontend/features/leave/team-calendar.test.tsx. Uji skenario: 1) Menampilkan pesan kosong 'Belum ada jadwal cuti yang disetujui.' ketika data API kosong; 2) Memanggil getApprovedLeaveCalendar dengan actorId dan merender daftar tanggal cuti, nama karyawan, dan durasi hari saat API mengembalikan data pengajuan cuti yang disetujui; 3) Menampilkan pesan error saat panggilan API gagal.

**Alasan:** Sesuai checklist test.ui dan keputusan analis untuk C3, komponen baru TeamCalendar yang menampilkan jadwal cuti seluruh karyawan harus memiliki pengujian komponen komprehensif yang menguji status rendering dan pemanggilan API klien.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const approvedReq: api.LeaveRequest = {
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

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders empty state when there are no approved requests", async () => {
    vi.spyOn(api, "getApprovedLeaveCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();
  });

  it("renders approved leave requests list", async () => {
    vi.spyOn(api, "getApprovedLeaveCalendar").mockResolvedValue([approvedReq]);
    render(<TeamCalendar actorId="e-budi" />);

    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText("(3 hari)")).toBeInTheDocument();
  });

  it("renders error message on fetch failure", async () => {
    vi.spyOn(api, "getApprovedLeaveCalendar").mockRejectedValue(new Error("Network error"));
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Kalender tim tidak dapat dimuat.")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Pengujian Vitest pada frontend/features/leave/team-calendar.test.tsx berhasil dijalankan tanpa error.
- Komponen terverifikasi memanggil getApprovedLeaveCalendar dengan parameter actorId yang tepat.
- Tampilan teks loading, pesan kosong, pesan error, serta nama karyawan dan durasi hari terverifikasi dengan benar di DOM.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk transisi persetujuan (kondisi status SUBMITTED, bukan self-review, dan peran manager) sudah diimplementasikan di domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi keputusan persetujuan ('Setujui') sudah ada di LeaveReviewPanel frontend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint persetujuan (/api/v1/leave-requests/{id}/approve) sudah tersedia dan valid.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis domain dan use case untuk percabangan 'Disetujui' (DecisionApprove) sudah diimplementasikan dalam domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk percabangan persetujuan sudah lengkap pada backend (TestReviewRecordsTheBranchTask) dan frontend (LeaveReviewPanel test).)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Tabel leave_requests dan leave_events yang sudah ada dengan status APPROVED dan rekaman trace event sudah mencukupi untuk menyimpan data tanggal, karyawan, dan trace tanpa memerlukan tabel atau kolom database baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Implementasi baseline sudah mencakup fungsionalitas cabang 'Disetujui' dari LV-002, dan penyesuaian lanjutan untuk split/parallel service task ditangani secara terpisah oleh perubahan C2 dan C3.
- Cuti yang telah berstatus APPROVED pada tabel leave_requests secara langsung merepresentasikan entri kalender tim untuk rentang tanggal mulai hingga selesai.
- Langkah sistem 'Tandai di kalender tim' dijalankan bersamaan dalam satu alur persetujuan di service layer dan dicatat ke dalam leave_events dengan trace LV-019.

## Risiko

- Apakah penandaan kalender tim hanya berupa filter status APPROVED dari data leave_requests yang ada, ataukah memerlukan entitas tabel terpisah untuk integrasi kalender eksternal di masa depan?
- Apakah kalender tim memerlukan filter bulan/tahun tertentu jika jumlah pengajuan cuti yang disetujui bertambah banyak seiring waktu?

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::RecordEvent`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getApprovedLeaveCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 59204 tokens · 73 s
