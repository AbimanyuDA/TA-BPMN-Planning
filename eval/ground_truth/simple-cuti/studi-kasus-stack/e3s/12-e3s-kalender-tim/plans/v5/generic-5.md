# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:43 UTC

## Ringkasan

Rencana ini menambahkan penandaan cuti di kalender tim sebagai task paralel sistem saat cuti disetujui, mencakup pencatatan trace event LV-019 di backend, endpoint pembacaan cuti yang disetujui, serta komponen kalender tim di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan integrasi eksternal (misal Google Calendar atau iCal feed) atau cukup berupa tampilan antarmuka web kalender tim internal?

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S4 | S5, S6, S7, S8 | S9, S10 |

## Langkah per lapisan

### Backend

#### S1. Tambahkan method RecordEvent dan ListApproved pada Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Tambahkan implementasi method RecordEvent(ctx, requestID, actorID, trace) pada struct Store di backend/internal/leave/adapter/postgres/store.go agar trace eksekusi task paralel 'Tandai di kalender tim' (LV-019) dapat dicatat ke tabel leave_events dengan status permintaan saat ini (APPROVED). Sediakan pula query ListApproved(ctx) untuk membaca daftar pengajuan cuti berstatus APPROVED beserta nama karyawan yang dibutuhkan oleh kalender tim.

**Alasan:** Sesuai dengan perubahan pada usecase service (Service.Review) yang mencatat trace domain.TraceMarkCalendar (LV-019) melalui s.Store.RecordEvent dan endpoint kalender tim yang memanggil ListApproved, Store adapter postgres harus menyediakan kedua operasi database tersebut.

```go
func (s Store) RecordEvent(ctx context.Context, requestID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		req, err := scan(tx.QueryRow(ctx, selectRequest+` WHERE r.id::text = $1`, requestID))
		if err != nil {
			return err
		}
		return event(ctx, tx, requestID, actorID, trace, req.Status, req)
	})
}

func (s Store) ListApproved(ctx context.Context) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+` WHERE r.status = 'APPROVED' ORDER BY r.start_date ASC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var list []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, err
		}
		list = append(list, req)
	}
	return list, rows.Err()
}
```

**Kriteria penerimaan:**

- Store.RecordEvent berhasil menyimpan event baru ke leave_events dengan trace LV-019 dan status APPROVED.
- Store.ListApproved mengembalikan semua pengajuan cuti yang berstatus APPROVED berurutan berdasarkan start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S2. Tambah konstanta trace BPMN LV-019 untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan konstanta TraceMarkCalendar = "LV-019" pada konstanta trace BPMN agar eksekusi task paralel 'Tandai di kalender tim' dapat dicatat ke riwayat kejadian (leave_events).

**Alasan:** Perubahan BPMN C3 menambahkan service task sistem 'Tandai di kalender tim' (LV-019) yang berjalan secara paralel saat cuti disetujui, sesuai konvensi tracing LV-001, LV-003, dan LV-004.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar didefinisikan dengan nilai "LV-019" di package domain.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Perbarui Service.Review untuk mencatat trace LV-019 penandaan kalender tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1

Pada Service.Review, saat keputusan adalah domain.DecisionApprove, simpan keputusan persetujuan dan catat trace otomatis penandaan kalender tim (domain.TraceMarkCalendar) ke event log atau panggil metode pencatatan event terkait.

**Alasan:** Sesuai BPMN, setelah keputusan 'Disetujui', terjadi parallel split ke 'Catat cuti disetujui' (LV-003) dan 'Tandai di kalender tim' (LV-019). Sistem mengeksekusi kedua langkah pencatatan ini secara otomatis.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		_ = s.Store.RecordEvent(ctx, decided.ID, reviewer.ID, domain.TraceMarkCalendar)
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Persetujuan cuti menyimpan keputusan dengan trace LV-003 dan mencatat event dengan trace LV-019.
- Penolakan cuti tetap hanya mencatat trace LV-004 tanpa memicu LV-019.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Sediakan endpoint pembacaan kalender cuti tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Bergantung pada: S2, S3

Menambahkan metode handler (misalnya calendar atau filter pada list) untuk melayani GET /leave-requests/calendar atau GET /calendar yang mengembalikan daftar pengajuan cuti berstatus APPROVED untuk seluruh karyawan yang dapat diakses oleh pengguna terautentikasi.

**Alasan:** Sesuai catatan BPMN pada task LV-019: 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'. Dibutuhkan endpoint pembacaan untuk data kalender tersebut.

```go
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.ListApproved(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- Endpoint GET /calendar atau GET /leave-requests?status=APPROVED merespons HTTP 200 dengan daftar cuti berstatus APPROVED.
- Mengembalikan data seluruh karyawan tanpa dibatasi hanya pada employee yang login.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S5. Tambah fungsi client getTeamCalendarLeaves pada frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S2, S3

Menambahkan fungsi getTeamCalendarLeaves(actorId: string): Promise<LeaveRequest[]> di frontend/lib/api.ts yang memanggil endpoint pembacaan data cuti yang disetujui.

**Alasan:** Dibutuhkan fungsi client frontend untuk mendukung tampilan kalender tim membaca daftar cuti disetujui yang disediakan API.

```tsx
/** LV-019 Tandai di kalender tim - baca daftar cuti disetujui untuk kalender tim */
export function getTeamCalendarLeaves(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/calendar", actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendarLeaves tersedia dan memanggil endpoint API kalender tim dengan method GET.
- Mengembalikan Promise berisi daftar LeaveRequest.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui seluruh karyawan

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S4, S5

Membuat komponen React TeamCalendar yang memanggil getTeamCalendarLeaves(actorId) dari lib/api.ts untuk mengambil daftar pengajuan cuti berstatus APPROVED. Menampilkan data cuti yang disetujui per tanggal bagi seluruh karyawan sesuai catatan diagram LV-019. Menampilkan nama karyawan, rentang tanggal (menggunakan formatRange), jumlah hari, dan alasan cuti. Mengakomodasi status loading, pesan saat tidak ada cuti yang disetujui, serta penanganan error pembacaan.

**Alasan:** Sesuai aktivitas baru BPMN C3 (LV-019 'Tandai di kalender tim' dengan catatan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan') dan keputusan analis ui.status untuk membuat komponen UI kalender tim.

```tsx
"use client";

import { useEffect, useState } from "react";
import { getTeamCalendarLeaves, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
}

export function TeamCalendar({ actorId }: TeamCalendarProps) {
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    setError(null);
    getTeamCalendarLeaves(actorId)
      .then((data) => setEvents(data))
      .catch(() => setError("Kalender tim tidak dapat dimuat."))
      .finally(() => setLoading(false));
  }, [actorId]);

  return (
    <section className="leave-card team-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Cuti Tim</h2>
      {loading && <p className="leave-muted">Memuat kalender tim...</p>}
      {error && <p className="leave-error">{error}</p>}
      {!loading && !error && events.length === 0 && (
        <p className="leave-muted">Belum ada cuti yang disetujui di kalender.</p>
      )}
      {!loading && !error && events.length > 0 && (
        <ul className="team-calendar__list">
          {events.map((item) => (
            <li key={item.id} className="team-calendar__item">
              <div className="team-calendar__date">{formatRange(item.startDate, item.endDate)}</div>
              <div className="team-calendar__info">
                <strong>{item.employeeName}</strong> ({item.days} hari)
                {item.reason && <span className="team-calendar__reason"> — {item.reason}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender judul 'Kalender Cuti Tim'
- Memanggil getTeamCalendarLeaves dengan actorId yang aktif saat dimuat
- Menampilkan daftar cuti yang disetujui mencakup rentang tanggal, nama karyawan, dan durasi hari
- Menampilkan pesan fallback ketika belum ada cuti yang disetujui

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S7. Integrasikan komponen TeamCalendar ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S4, S5

Mengimpor TeamCalendar di frontend/features/leave/leave-workspace.tsx dan merendernya di dalam layout workspace cuti agar semua pengguna (karyawan maupun manajer) dapat melihat jadwal cuti tim yang telah disetujui.

**Alasan:** Sesuai alur BPMN, kalender tim menampilkan cuti yang disetujui untuk semua karyawan. Komponen TeamCalendar yang baru dibuat harus ditempatkan pada layar kerja utama (/cuti) agar dapat diakses pengguna.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace (pada kolom atau bagian grid workspace):
<div className="leave-workspace-layout">
  <TeamCalendar actorId={actorId} />
</div>
```

**Kriteria penerimaan:**

- Komponen TeamCalendar terpasang di LeaveWorkspace dan menerima prop actorId
- Kalender cuti tim muncul di halaman /cuti untuk pengguna yang sedang aktif

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/cuti/page.tsx:3-5` (exemplar)

#### S8. Tambahkan gaya CSS untuk komponen TeamCalendar

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Menambahkan styling CSS untuk kelas .team-calendar, .team-calendar__list, .team-calendar__item, .team-calendar__date, .team-calendar__info, dan .team-calendar__reason di frontend/features/leave/leave.css menggunakan token warna dan variabel yang sudah tersedia di frontend/app/globals.css.

**Alasan:** Mendukung tampilan komponen TeamCalendar yang baru dibuat agar konsisten dengan gaya kartu, tipografi, dan warna status aplikasi yang didefinisikan pada leave.css dan globals.css.

```css
.team-calendar {
  margin-top: 24px;
}

.team-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.team-calendar__item {
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border-left: 4px solid var(--color-approved);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.team-calendar__date {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-approved);
}

.team-calendar__info {
  font-size: 0.9375rem;
  color: var(--color-ink);
}

.team-calendar__reason {
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Item kalender cuti tim memiliki batas kiri dengan warna aksen disetujui (--color-approved)
- Daftar tanggal dan teks informasi cuti tersusun rapi dengan spasi dan tipografi sesuai desain leave.css

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan trace kalender tim LV-019

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Sesuaikan fungsi pengujian TestReviewRecordsTheBranchTask pada backend/internal/leave/application/service_test.go agar memeriksa pencatatan trace otomatis penandaan kalender tim (domain.TraceMarkCalendar atau 'LV-019') saat pengajuan cuti disetujui (domain.DecisionApprove). Pastikan pada kasus DecisionApprove, store.Log mencatat trace LV-003 dan LV-019, sedangkan pada DecisionReject hanya mencatat trace penolakan (LV-004).

**Alasan:** Sesuai keputusan analis pada C3 checklist test.flow dan flow BPMN aktivitas paralel 'Tandai di kalender tim' (LV-019) setelah persetujuan manajer, eksekusi persetujuan harus mencatat trace penandaan kalender tim ke log event pengajuan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove, domain.TraceMarkCalendar}},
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
		for i, trace := range c.traces {
			if store.Log[i].Trace != trace {
				t.Fatalf("%s: event[%d] got %s, want %s", c.decision, i, store.Log[i].Trace, trace)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error (PASS).
- Pencatatan persetujuan (DecisionApprove) menghasilkan log event yang mencakup domain.TraceSubmit, domain.TraceApprove, dan domain.TraceMarkCalendar ('LV-019').
- Pencatatan penolakan (DecisionReject) hanya menghasilkan domain.TraceSubmit dan domain.TraceReject ('LV-004').

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S10. Buat unit test TeamCalendar untuk memverifikasi tampilan daftar cuti tim yang disetujui

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendarTest` · disimpulkan · 100%

Bergantung pada: S8

Buat file pengujian frontend/features/leave/team-calendar.test.tsx menggunakan React Testing Library dan Vitest untuk menguji komponen TeamCalendar. Pengujian mencakup: (1) Menampilkan status loading saat pengambilan data, (2) Menampilkan pesan saat tidak ada cuti tim yang disetujui, (3) Menampilkan daftar cuti yang disetujui untuk semua karyawan beserta rentang tanggal, nama, durasi hari, dan alasannya sesuai catatan diagram LV-019, dan (4) Menampilkan pesan kesalahan jika pemanggilan getTeamCalendarLeaves gagal.

**Alasan:** Sesuai keputusan analis C3 checklist test.ui dan eviden E1/E31, komponen TeamCalendar yang baru ditambahkan wajib memiliki pengujian komponen UI untuk memverifikasi data yang diambil dari endpoint kalender dan dirender ke layar.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const approvedLeaves: api.LeaveRequest[] = [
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

describe("TeamCalendar", () => {
  it("renders approved leaves for all employees", async () => {
    vi.spyOn(api, "getTeamCalendarLeaves").mockResolvedValue(approvedLeaves);
    render(<TeamCalendar actorId="e-budi" />);

    expect(await screen.findByText(/Rina/)).toBeInTheDocument();
    expect(screen.getByText(/3 hari/)).toBeInTheDocument();
    expect(screen.getByText(/Acara keluarga/)).toBeInTheDocument();
  });

  it("renders empty state when there are no approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendarLeaves").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Belum ada cuti yang disetujui di kalender.")).toBeInTheDocument();
  });

  it("renders error message on API failure", async () => {
    vi.spyOn(api, "getTeamCalendarLeaves").mockRejectedValue(new Error("Network error"));
    render(<TeamCalendar actorId="e-rina" />);

    expect(await screen.findByText("Kalender tim tidak dapat dimuat.")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Semua test case dalam TeamCalendar berjalan sukses tanpa kegagalan (PASS).
- Daftar cuti disetujui menampilkan nama karyawan, hari, dan alasan dengan benar.
- Status error dan status data kosong tertangani dan teruji dengan pesan yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (memeriksa reviewer adalah manager, bukan diri sendiri, dan status saat ini SUBMITTED) sudah terimplementasi sepenuhnya di domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Komponen UI peninjauan (LeaveReviewPanel) sudah memiliki tombol dan penanganan untuk opsi 'Setujui' (DecisionApprove).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (/api/v1/leave-requests/{id}/approve dan domain.DecisionApprove) sudah tersedia dan terdefinisi dengan lengkap.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' sudah ada di domain.Decide dan Service.Review, di mana status diubah menjadi StatusApproved dan trace LV-003 dicatat.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang persetujuan sudah tercakup lengkap pada unit test domain, service (TestReviewRecordsTheBranchTask), handler HTTP, dan komponen UI (leave-review-panel.test.tsx).)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Cuti yang disetujui sudah tersimpan di tabel leave_requests dengan status APPROVED dan rentang tanggal (start_date, end_date), serta riwayat di leave_events, sehingga tidak membutuhkan tabel atau kolom baru di database.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Implementasi baseline sudah mengantisipasi cabang 'Disetujui' dengan fungsionalitas approve yang lengkap; perubahan BPMN ini hanya meresmikan alur percabangan XOR 'Disetujui' ke split paralel yang akan ditangani oleh perubahan terpisah (C2 dan C3).
- Tampilan kalender tim membaca langsung dari data pengajuan cuti yang berstatus APPROVED dari semua karyawan tanpa perlu sinkronisasi ke layanan kalender pihak ketiga eksternal.
- Pelaksanaan langkah 'Tandai di kalender tim' dilakukan secara otomatis bersamaan dengan pencatatan status APPROVED dalam transaksi persetujuan.

## Risiko

- Perlu dipastikan apakah Store sudah menyediakan metode RecordEvent atau ListApproved, atau apakah perubahan Store/repository ditangani sepenuhnya oleh grup layer database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordEvent`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::calendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendarLeaves`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 59075 tokens · 65 s
