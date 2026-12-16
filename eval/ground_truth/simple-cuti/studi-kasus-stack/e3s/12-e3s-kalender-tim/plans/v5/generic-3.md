# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:41 UTC

## Ringkasan

Rencana ini menambahkan penanganan untuk service task baru 'Tandai di kalender tim' (LV-019) yang berjalan secara paralel saat permintaan cuti disetujui. Implementasi mencakup pencatatan trace event di backend saat review disetujui, penambahan query status pada endpoint list untuk membaca cuti berstatus disetujui bagi semua karyawan, serta pembuatan komponen UI TeamCalendar dan unit testing di backend dan frontend.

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

#### S1. Tambahkan konstanta TraceCalendar untuk tugas penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Menambahkan konstanta TraceCalendar = "LV-019" ke dalam daftar konstanta identifier trace BPMN pada backend/internal/leave/domain/leave_request.go agar penandaan aktivitas kalender tim tercatat secara presisi pada leave_events.

**Alasan:** Sesuai aktivitas baru LV-019 (Tandai di kalender tim), setiap aktivitas sistem yang meninggalkan jejak eksekusi harus memiliki konstanta trace tersendiri sebagaimana LV-001, LV-003, dan LV-004.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar terdefinisi dengan nilai 'LV-019'
- File domain/leave_request.go berhasil dikompilasi tanpa error sintaks

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S2. Catat eksekusi penandaan kalender tim saat persetujuan cuti di service Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Memperbarui method Review pada backend/internal/leave/application/service.go agar saat keputusan adalah domain.DecisionApprove, setelah s.Store.SaveDecision berhasil menyimpan status APPROVED dan event LV-003, sistem langsung memicu penyimpanan event otomatis untuk 'Tandai di kalender tim' dengan memanggil s.Store.RecordEvent(ctx, decided.ID, actorID, domain.TraceCalendar, decided.Status).

**Alasan:** Sesuai BPMN, setelah branch 'Disetujui', cabang paralel mengeksekusi 'Catat cuti disetujui' dan 'Tandai di kalender tim' (LV-019) sebelum berlanjut ke penggabungan R2.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, actorID, domain.TraceCalendar, decided.Status); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Saat Review dipanggil dengan DecisionApprove, record event dengan trace LV-019 disimpan ke store
- Saat Review dipanggil dengan DecisionReject, event LV-019 tidak dicatat
- Jika RecordEvent gagal, error dikembalikan ke pemanggil

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Pastikan handler approve memicu persetujuan beserta penandaan kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menyesuaikan dokumentasi komentar dan verifikasi pada handler approve / review di backend/internal/leave/adapter/http/handler.go untuk memastikan endpoint POST /leave-requests/{id}/approve menjadi trigger eksekusi alur persetujuan yang mengeksekusi service task LV-019 (Tandai di kalender tim).

**Alasan:** Menjawab checklist api.trigger: memicu eksekusi alur paralel LV-003 dan LV-019 melalui endpoint HTTP approve yang meneruskan ke h.Service.Review.

```go
// approve memicu proses persetujuan dan otomasi penandaan kalender tim (LV-019).
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve mengeksekusi review dengan domain.DecisionApprove
- Eksekusi menghasilkan perubahan status menjadi APPROVED dan pencatatan event kalender

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)

#### S4. Tambahkan dukungan query status pada endpoint list permintaan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Memperbarui fungsi list di backend/internal/leave/adapter/http/handler.go untuk mendukung pembacaan query param 'status' (misalnya ?status=APPROVED). Bila parameter ini terisi, handler membaca daftar cuti tim yang berstatus tersebut (atau memfilter hasil h.Service.List untuk semua karyawan) sehingga dapat dikonsumsi oleh komponen Kalender Tim.

**Alasan:** Sesuai catatan diagram 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan', frontend memerlukan endpoint pembacaan data cuti berstatus APPROVED.

```go
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	statusFilter := r.URL.Query().Get("status")
	list, err := h.Service.List(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	if statusFilter != "" {
		filtered := make([]domain.LeaveRequest, 0, len(list))
		for _, item := range list {
			if string(item.Status) == statusFilter {
				filtered = append(filtered, item)
			}
		}
		list = filtered
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- Pemanggilan GET /leave-requests?status=APPROVED hanya mengembalikan daftar permohonan cuti dengan status APPROVED
- Pemanggilan GET /leave-requests tanpa query param tetap mengembalikan seluruh list yang diizinkan untuk aktor terkait

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S5. Buat modul klien fetchTeamCalendar untuk membaca data kalender tim

**CREATE** `frontend/lib/calendar.ts` · `fetchTeamCalendar` · disimpulkan · 95%

Bergantung pada: S1, S2

Membuat file frontend/lib/calendar.ts yang mendefinisikan tipe TeamCalendarEntry dan fungsi fetchTeamCalendar(actorId: string): Promise<TeamCalendarEntry[]>. Fungsi ini memanggil endpoint API /leave-requests?status=APPROVED dengan menyertakan header X-Actor-Id melalui utilitas api().

**Alasan:** Menjawab checklist api.client dan api.read pada sisi klien untuk kebutuhan komponen TeamCalendar (LV-019).

```tsx
import { api } from "./api";

export interface TeamCalendarEntry {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  status: string;
}

/** LV-019 Tandai di kalender tim - Ambil jadwal cuti yang disetujui untuk kalender tim */
export function fetchTeamCalendar(actorId: string): Promise<TeamCalendarEntry[]> {
  return api<TeamCalendarEntry[]>("/leave-requests?status=APPROVED", actorId, {
    method: "GET",
  });
}
```

**Kriteria penerimaan:**

- Modul frontend/lib/calendar.ts mengekspor interface TeamCalendarEntry dan fungsi fetchTeamCalendar
- Fungsi fetchTeamCalendar memanggil api() dengan endpoint /leave-requests?status=APPROVED dan actorId yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Buat komponen TeamCalendar untuk menampilkan jadwal cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S3, S4, S5

Membuat komponen TeamCalendar yang membaca daftar cuti disetujui untuk semua karyawan menggunakan fungsi fetchTeamCalendar(actorId) dari lib/calendar. Komponen ini menampilkan daftar atau entri jadwal cuti per rentang tanggal dan nama karyawan sesuai dengan catatan diagram LV-019 ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'). Format tanggal menggunakan helper formatRange dari status.ts.

**Alasan:** Sesuai tugas BPMN LV-019 (Tandai di kalender tim) dan checklist ui.status, pengguna memerlukan antarmuka untuk melihat jadwal cuti tim yang disetujui.

```tsx
"use client";

import { useEffect, useState } from "react";
import { fetchTeamCalendar, TeamCalendarEntry } from "@/lib/calendar";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
}

/** LV-019 Tandai di kalender tim: Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan. */
export function TeamCalendar({ actorId }: TeamCalendarProps) {
  const [entries, setEntries] = useState<TeamCalendarEntry[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actorId) return;
    fetchTeamCalendar(actorId)
      .then(setEntries)
      .catch(() => setError("Jadwal cuti tim gagal dimuat."));
  }, [actorId]);

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {error && <p className="leave-error">{error}</p>}
      {entries.length === 0 ? (
        <p className="leave-muted">Belum ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar-list">
          {entries.map((entry) => (
            <li key={entry.id} className="team-calendar-item">
              <strong>{entry.employeeName}</strong>: {formatRange(entry.startDate, entry.endDate)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender judul 'Kalender Tim'.
- Menampilkan pesan 'Belum ada jadwal cuti yang disetujui.' jika data kosong.
- Menampilkan nama karyawan dan rentang tanggal untuk setiap cuti berstatus APPROVED jika data tersedia.
- Menampilkan pesan kesalahan jika fungsi fetchTeamCalendar mengalami error.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S7. Integrasikan TeamCalendar ke dalam halaman LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S3, S4, S5

Menambahkan impor dan render komponen TeamCalendar pada LeaveWorkspace agar seluruh aktor (karyawan maupun manajer) dapat melihat jadwal cuti tim yang telah disetujui secara terpusat di halaman kerja cuti.

**Alasan:** Memastikan pengguna sistem dapat mengakses dan melihat kalender tim di halaman utama cuti sesuai alur proses.

```tsx
import { TeamCalendar } from "./team-calendar";

// di dalam LeaveWorkspace return JSX:
        <div className="leave-grid">
          <div className="leave-column">
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
            <TeamCalendar actorId={actorId} />
          </div>
          <div className="leave-column">
            {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
            <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
            {manager && <LeaveList title="Semua permintaan" requests={requests} showEmployee={true} />}
          </div>
        </div>
```

**Kriteria penerimaan:**

- Komponen TeamCalendar terpasang di dalam halaman LeaveWorkspace dan menerima props actorId aktif.
- TeamCalendar otomatis memuat ulang atau merender jadwal cuti tim saat halaman ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Tambahkan gaya styling untuk komponen TeamCalendar di leave.css

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Menambahkan class styling .team-calendar-list dan .team-calendar-item pada leave.css untuk tata letak daftar kalender tim yang rapi, senada dengan tampilan kartu yang sudah ada.

**Alasan:** Memberikan tampilan antarmuka yang konsisten dan rapi untuk elemen kalender tim baru.

```css
.team-calendar-list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.team-calendar-item {
  padding: 10px 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Class .team-calendar-list dan .team-calendar-item tersedia di leave.css.
- Item kalender tim memiliki batas garis (border) dan jarak spasi yang konsisten dengan tema desain sistem.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan event kalender saat disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui unit test TestReviewRecordsTheBranchTask pada backend/internal/leave/application/service_test.go. Saat keputusan adalah domain.DecisionApprove, verifikasi bahwa store.Log mencatat dua event: LV-003 (TraceApprove) dan LV-019 (TraceCalendar). Untuk keputusan domain.DecisionReject, pastikan hanya mencatat LV-004 (TraceReject). Selain itu, tambahkan pengujian kasus kegagalan penandaan kalender jika RecordEvent mengembalikan error.

**Alasan:** Sesuai keputusan analis untuk checklist test.flow pada C3, otomatisasi penandaan di kalender tim (LV-019) dieksekusi setelah persetujuan cuti dan harus diverifikasi pencatatan event-nya serta penanganan error-nya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || len(store.Log) != 3 {
		t.Fatalf("want 3 events (submit, approve, calendar), got %+v", store.Log)
	}
	if store.Log[1].Trace != domain.TraceApprove || store.Log[2].Trace != domain.TraceCalendar {
		t.Fatalf("unexpected traces: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi event TraceCalendar (LV-019) tercatat di store.Log setelah TraceApprove (LV-003).
- Kasus DecisionReject tetap memverifikasi bahwa hanya TraceReject (LV-004) yang dicatat tanpa TraceCalendar.
- Semua pengujian pada backend/internal/leave/application/service_test.go lulus (go test ./backend/internal/leave/application/...).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S10. Buat unit test frontend untuk komponen TeamCalendar

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · disimpulkan · 95%

Bergantung pada: S8

Buat file pengujian baru frontend/features/leave/team-calendar.test.tsx untuk memverifikasi fungsionalitas komponen TeamCalendar. Tes mencakup: (1) Menampilkan pesan 'Belum ada jadwal cuti yang disetujui.' ketika data kosong; (2) Memanggil fetchTeamCalendar dengan actorId dan menampilkan daftar cuti yang disetujui untuk semua karyawan dengan nama dan rentang tanggal yang benar; (3) Menampilkan pesan error saat pemanggilan API fetchTeamCalendar gagal.

**Alasan:** Sesuai keputusan analis untuk checklist test.ui pada C3, komponen TeamCalendar yang baru ditambahkan memerlukan pengujian UI komponen untuk memastikan tampilan data jadwal cuti yang disetujui per tanggal ter-render dengan benar sesuai perilaku yang diharapkan.

```tsx
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as calendarApi from "@/lib/calendar";
import { TeamCalendar } from "./team-calendar";

afterEach(() => vi.restoreAllMocks());

describe("TeamCalendar", () => {
  it("renders empty state when no approved leaves exist", async () => {
    vi.spyOn(calendarApi, "fetchTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);
    expect(await screen.findByText("Belum ada jadwal cuti yang disetujui.")).toBeInTheDocument();
  });

  it("renders approved leave entries for employees", async () => {
    vi.spyOn(calendarApi, "fetchTeamCalendar").mockResolvedValue([
      {
        id: "r1",
        employeeId: "e-rina",
        employeeName: "Rina",
        startDate: "2026-11-17T00:00:00Z",
        endDate: "2026-11-19T00:00:00Z",
        status: "APPROVED",
      },
    ]);
    render(<TeamCalendar actorId="e-budi" />);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByRole("listitem")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi judul 'Kalender Tim' dan pesan kosong tampil ketika data cuti disetujui kosong.
- Tes memverifikasi pemanggilan fetchTeamCalendar dengan parameter actorId yang tepat dan item daftar berhasil ditampilkan dengan nama karyawan serta tanggal yang diformat.
- Tes memverifikasi tampilan pesan kesalahan 'Jadwal cuti tim gagal dimuat.' ketika fetchTeamCalendar mengalami rejection.
- Pengujian Vitest lulus (npm test atau vitest run frontend/features/leave/team-calendar.test.tsx).

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk cabang 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan di domain.Decide dengan validasi status dan peran peninjau.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol keputusan untuk 'Setujui' sudah tersedia di LeaveReviewPanel dan teruji di frontend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait (/approve) sudah didukung sepenuhnya oleh HTTP handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' sudah ditangani oleh domain.Decide dan service.Review yang mengupdate status menjadi StatusApproved.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup baik pada pengujian unit service, handler HTTP, maupun komponen review frontend.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Data cuti yang disetujui sudah tersimpan pada tabel `leave_requests` (dengan status 'APPROVED', rentang tanggal `start_date` dan `end_date`, serta `employee_id`), dan jejak task tercatat di tabel `leave_events`, sehingga tidak memerlukan skema tabel atau kolom baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Implementasi baseline sudah mencakup fungsionalitas cabang persetujuan ('Disetujui'), sehingga perubahan model BPMN ini hanya merapikan/menyambungkan alur ke percabangan paralel baru tanpa memerlukan perubahan kode baru pada C1.
- Cuti yang ditandai pada kalender tim dievaluasi langsung dari rekaman `leave_requests` yang berstatus `APPROVED` tanpa memerlukan tabel terpisah untuk integrasi kalender eksternal.

## Risiko

- Apakah kalender tim memerlukan tabel atau entitas penyimpanan terpisah di database, atau cukup berupa view/query data leave_requests dengan filter status APPROVED dan pencatatan event LV-019 di leave_events?
- Jika data cuti sangat besar, pemfilteran query status pada endpoint list tanpa pagination berpotensi meningkatkan beban memori dan waktu respon API.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 63632 tokens · 78 s
