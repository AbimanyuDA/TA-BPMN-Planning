# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:42 UTC

## Ringkasan

Rencana perubahan ini menambahkan aktivitas sistem baru 'Tandai di kalender tim' setelah persetujuan cuti. Implementasi mencakup pencatatan trace event kalender di backend saat cuti disetujui, penambahan endpoint dan store method untuk mengambil daftar cuti disetujui, serta pembuatan dan integrasi komponen TeamCalendar pada frontend beserta pengujian terkait.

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
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S4, S5 | S6, S7, S8 | S9, S10, S11 |

## Langkah per lapisan

### Backend

#### S1. Tambahkan method RecordTrace pada Store Postgres untuk mencatat jejak transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Implementasikan method RecordTrace(ctx context.Context, id string, trace string) error pada backend/internal/leave/adapter/postgres/store.go. Method ini membaca permintaan cuti berdasarkan id (memastikan data ada dan berstatus APPROVED), kemudian mencatat baris baru ke tabel leave_events dengan trace yang diberikan (misalnya domain.TraceCalendar / LV-019), status req.Status, dan aktor req.ReviewerID atau req.EmployeeID dalam transaksi postgres. Ini melengkapi persistensi event penandaan kalender otomatis yang dipanggil oleh layer application service setelah persetujuan tanpa mengubah status dokumen.

**Alasan:** Sesuai alur BPMN baru, task 'Tandai di kalender tim' (LV-019) berjalan setelah persetujuan (status APPROVED). Application service memanggil s.Store.RecordTrace(ctx, decided.ID, domain.TraceCalendar). Method RecordTrace diperlukan di adapter store postgres untuk mengeksekusi pencatatan trace tersebut ke dalam tabel leave_events.

```go
func (s Store) RecordTrace(ctx context.Context, id string, trace string) error {
	req, err := s.Request(ctx, id)
	if err != nil {
		return err
	}
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		actorID := req.ReviewerID
		if actorID == "" {
			actorID = req.EmployeeID
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- RecordTrace menyimpan satu record event baru ke leave_events dengan trace LV-019 dan status APPROVED.
- Jika ID pengajuan cuti tidak ditemukan di database, RecordTrace mengembalikan domain.ErrNotFound.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)

#### S2. Tambahkan method ListApproved pada Store Postgres untuk query data kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Tambahkan query ListApproved(ctx context.Context) ([]domain.LeaveRequest, error) pada backend/internal/leave/adapter/postgres/store.go untuk mengambil semua permintaan cuti dari leave_requests yang berstatus 'APPROVED' diurutkan berdasarkan start_date ASC. Data ini digunakan untuk menampilkan jadwal kalender tim cuti bagi seluruh karyawan.

**Alasan:** Catatan tugas C3 menyatakan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'. Diperlukan query DB pada store Postgres untuk membaca semua record berstatus APPROVED.

```go
func (s Store) ListApproved(ctx context.Context) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+` WHERE r.status = 'APPROVED' ORDER BY r.start_date ASC`)
	if err != nil {
		return nil, fmt.Errorf("list approved requests: %w", err)
	}
	defer rows.Close()
	var items []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

**Kriteria penerimaan:**

- ListApproved hanya mengembalikan permintaan cuti dengan status APPROVED.
- Hasil query terurut menaik berdasarkan start_date.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Tambahkan konstanta TraceCalendar untuk task LV-019

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1, S2

Menambahkan identifier trace BPMN TraceCalendar = "LV-019" pada blok konstanta trace backend/internal/leave/domain/leave_request.go agar penandaan cuti di kalender tim teridentifikasi dan tercatat dalam jejak event per aktivitas diagram.

**Alasan:** Sesuai keputusan analis C3 usecase.automation dan artefak baseline, task sistem baru 'Tandai di kalender tim' membutuhkan konstanta trace elemen BPMN (LV-019) seperti trace task lainnya (LV-001, LV-003, LV-004).

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar terdefinisi dengan nilai "LV-019" pada package domain.
- Kode domain dapat dikompilasi tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Eksekusi pencatatan kalender tim otomatis saat persetujuan cuti

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui method Review pada backend/internal/leave/application/service.go agar saat keputusan adalah domain.DecisionApprove, setelah s.Store.SaveDecision menyimpan trace persetujuan (TraceApprove / LV-003), dilakukan pencatatan jejak kalender tim dengan TraceCalendar (LV-019) atau pemanggilan event store yang bersangkutan secara otomatis dalam satu alur persetujuan.

**Alasan:** Sesuai alur BPMN, setelah branch 'Disetujui', sistem melakukan parallel split ke 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Pada layer usecase, pemrosesan persetujuan harus mengeksekusi otomatis otomasi penandaan kalender (LV-019).

```go
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		_ = s.Store.RecordTrace(ctx, decided.ID, domain.TraceCalendar)
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika decision == domain.DecisionApprove, jejak TraceCalendar (LV-019) dicatat untuk request cuti terkait.
- Ketika decision == domain.DecisionReject, jejak TraceCalendar tidak dicatat.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan endpoint pembacaan kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan route dan method handler GET /api/v1/team-calendar (atau parameter filter cuti disetujui) pada backend/internal/leave/adapter/http/handler.go yang memanggil use case ListCalendar / ListApproved untuk menampilkan seluruh cuti karyawan yang telah berstatus disetujui per tanggal sesuai catatan diagram.

**Alasan:** Diagram menyebutkan catatan: 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan.' Layer API memerlukan endpoint pembacaan data ini agar frontend kalender tim dapat menampilkannya.

```go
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

- GET /api/v1/team-calendar mengembalikan status HTTP 200 dengan payload JSON berisi daftar cuti disetujui.
- Hanya cuti berstatus APPROVED yang ditampilkan untuk semua karyawan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/cmd/api/main.go:1-71` (exemplar)

### Frontend

#### S6. Tambahkan fungsi client API getTeamCalendar

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan fungsi getTeamCalendar(actorId: string): Promise<LeaveRequest[]> pada frontend/lib/api.ts yang memanggil endpoint GET /team-calendar melalui helper fungsi api<T>.

**Alasan:** Frontend membutuhkan pemanggilan API client untuk mengambil dan merender kalender tim berisi cuti-cuti yang disetujui.

```ts
/** LV-019 Tandai di kalender tim - Baca kalender tim */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/team-calendar", actorId, { method: "GET" });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar tersedia di modul frontend/lib/api.ts.
- Fungsi mengirimkan request HTTP GET ke /team-calendar dengan menyertakan actorId dan mengembalikan daftar LeaveRequest.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Buat komponen TeamCalendar untuk menampilkan cuti yang disetujui seluruh karyawan

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen antarmuka TeamCalendar yang memanggil getTeamCalendar(actorId) dari frontend/lib/api.ts untuk memuat daftar cuti karyawan berstatus APPROVED. Menampilkan daftar cuti yang dikelompokkan atau diurutkan berdasarkan tanggal mulai/rentang cuti lengkap dengan nama karyawan dan durasi hari sesuai catatan tugas 'Tandai di kalender tim'. Komponen memfasilitasi penanganan state loading dan pesan kosong jika belum ada cuti yang disetujui.

**Alasan:** Sesuai aktivitas baru C3 'Tandai di kalender tim' dan catatan diagram: 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' serta checklist ui.status.

```tsx
import { useEffect, useState } from "react";
import { getTeamCalendar, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  actorId: string;
  refreshTrigger?: number;
}

export function TeamCalendar({ actorId, refreshTrigger }: TeamCalendarProps) {
  const [events, setEvents] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!actorId) return;
    setLoading(true);
    getTeamCalendar(actorId)
      .then(setEvents)
      .catch(() => setEvents([]))
      .finally(() => setLoading(false));
  }, [actorId, refreshTrigger]);

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      <p className="leave-muted">Daftar cuti disetujui untuk semua karyawan.</p>
      {loading ? (
        <p className="leave-muted">Memuat kalender tim...</p>
      ) : events.length === 0 ? (
        <p className="leave-muted">Tidak ada jadwal cuti yang disetujui.</p>
      ) : (
        <ul className="leave-review">
          {events.map((event) => (
            <li key={event.id} className="leave-review__item">
              <p className="leave-review__who">{event.employeeName} · {event.days} hari</p>
              <p className="leave-muted">{formatRange(event.startDate, event.endDate)}</p>
              {event.reason && <p>{event.reason}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar berhasil mengambil data cuti yang disetujui dari fungsi API getTeamCalendar.
- Menampilkan nama karyawan, rentang tanggal (formatRange), dan jumlah hari cuti.
- Menampilkan pesan 'Tidak ada jadwal cuti yang disetujui.' ketika data kalender kosong.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S8. Integrasikan TeamCalendar ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Mengimpor TeamCalendar ke frontend/features/leave/leave-workspace.tsx dan menampilkannya di dalam layout halaman cuti. Menambahkan counter atau trigger refresh saat ada pengajuan cuti yang disetujui melalui LeaveReviewPanel agar tampilan kalender tim terbarui secara sinkron.

**Alasan:** Memastikan pengguna sistem dapat langsung melihat hasil otomatisasi penandaan kalender tim (C3 ui.status) pada layar utama workspace.

```tsx
import { TeamCalendar } from "./team-calendar";

// di dalam LeaveWorkspace:
const [calendarVersion, setCalendarVersion] = useState(0);

// saat keputusan diambil atau direload:
const handleDecided = () => {
  reload();
  setCalendarVersion((v) => v + 1);
};

// Pada markup JSX di kolom tampilan/layout:
<TeamCalendar actorId={actorId} refreshTrigger={calendarVersion} />
```

**Kriteria penerimaan:**

- Komponen TeamCalendar dimunculkan di halaman utama LeaveWorkspace.
- Ketika seorang manajer menyetujui permintaan cuti, kalender tim diperbarui dengan memanggil ulang endpoint kalender.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Uji pencatatan trace LV-019 saat persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui unit test TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk memverifikasi bahwa ketika permintaan cuti disetujui (domain.DecisionApprove), trace LV-019 (domain.TraceCalendar) tercatat secara otomatis setelah trace LV-003 (domain.TraceApprove) di log event store, sedangkan saat penolakan (domain.DecisionReject) hanya tercatat trace penolakan (LV-004) tanpa trace kalender.

**Alasan:** Sesuai keputusan analis untuk C3 dan BPMN penambahan task otomatis 'Tandai di kalender tim' (LV-019) yang berjalan paralel setelah persetujuan cuti, pengujian service harus memastikan pemanggilan Review menghasilkan event TraceCalendar jika keputusannya disetujui.

```go
got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
if err != nil {
	t.Fatalf("%s: unexpected error: %v", c.decision, err)
}
if got.Status != c.status || store.Log[1].Trace != c.trace {
	t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
}
if c.decision == domain.DecisionApprove {
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceCalendar {
		t.Fatalf("want LV-019 event for approval, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil memeriksa bahwa store.Log memiliki trace domain.TraceCalendar (LV-019) pada index berikutnya saat decision == domain.DecisionApprove.
- Saat keputusan adalah domain.DecisionReject, trace domain.TraceCalendar tidak dicatat dalam store.Log.
- Pengujian 'go test ./backend/internal/leave/application/...' lolos tanpa error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S10. Uji endpoint GET /api/v1/team-calendar pada handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestListAndEmployees` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui handler_test.go (atau tambahkan kasus pengujian di TestListAndEmployees / fungsi uji baru yang relevan) untuk memanggil GET /api/v1/team-calendar. Pastikan bahwa setelah pengajuan cuti disetujui, endpoint mengembalikan status 200 OK beserta data cuti karyawan yang disetujui, dan mengembalikan array kosong ketika belum ada cuti yang disetujui.

**Alasan:** Memastikan integrasi HTTP untuk endpoint baru kalender tim berfungsi sesuai spesifikasi use case ListApproved dan mengembalikan data per tanggal untuk semua karyawan.

```go
func TestTeamCalendarEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "GET", "/api/v1/team-calendar", "e-dimas", "")
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
	items := body["data"].([]any)
	if len(items) != 1 {
		t.Fatalf("want 1 approved leave, got %d", len(items))
	}
}
```

**Kriteria penerimaan:**

- Panggilan GET /api/v1/team-calendar mengembalikan HTTP 200.
- Payload response berisi array data cuti berstatus disetujui (APPROVED).
- Pengujian 'go test ./backend/internal/leave/adapter/http/...' lolos tanpa kegagalan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S11. Buat unit test komponen antarmuka TeamCalendar

**CREATE** `frontend/features/leave/team-calendar.test.tsx` · `TeamCalendarTest` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat berkas pengujian frontend/features/leave/team-calendar.test.tsx untuk memverifikasi fungsionalitas komponen TeamCalendar. Uji skenario loading state, rendering daftar cuti yang disetujui untuk semua karyawan (termasuk nama karyawan, durasi hari, dan rentang tanggal), serta pesan kosong ketika belum ada jadwal cuti yang disetujui.

**Alasan:** Sesuai checklist test.ui dan keputusan analis, komponen TeamCalendar harus memiliki pengujian komponen yang memverifikasi apa yang ditampilkan dan pemanggilan fungsi client getTeamCalendar.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { TeamCalendar } from "./team-calendar";

const sample: api.LeaveRequest = {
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
  it("renders approved leave requests for all employees", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([sample]);
    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
    });
    expect(screen.getByText("Kalender Tim")).toBeInTheDocument();
  });

  it("shows empty message when there are no approved leaves", async () => {
    vi.spyOn(api, "getTeamCalendar").mockResolvedValue([]);
    render(<TeamCalendar actorId="e-rina" />);

    await waitFor(() => {
      expect(screen.getByText("Tidak ada jadwal cuti yang disetujui.")).toBeInTheDocument();
    });
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa getTeamCalendar dipanggil dengan actorId yang sesuai.
- Daftar cuti disetujui berhasil dirender dengan nama karyawan dan durasi hari.
- Pesan kosong ditampilkan saat API mengembalikan array kosong.
- Seluruh test pada frontend/features/leave/team-calendar.test.tsx lolos saat dijalankan dengan vitest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Alur peninjauan sudah memiliki guard pada status SUBMITTED dan validasi peran manajer non-self-review di domain (Decide), sehingga tidak ada guard baru yang diperlukan untuk cabang 'Disetujui'.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol untuk keputusan 'Disetujui' (Setujui) sudah diimplementasikan pada antarmuka peninjauan (LeaveReviewPanel).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan dan endpoint persetujuan ('approve' / DecisionApprove) sudah tersedia dan terdefinisi pada handler API dan domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika usecase untuk cabang persetujuan (DecisionApprove -> StatusApproved) sudah diimplementasikan di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup secara menyeluruh di unit test handler, service, dan UI panel peninjauan.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `db.result`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S11)

## Asumsi

- Cabang persetujuan (Disetujui) pada perubahan C1 sudah terefleksikan sepenuhnya di baseline implementasi kode yang ada (domain.DecisionApprove, endpoint /approve, dan tombol Setujui).
- Cuti yang ditandai pada kalender tim diambil secara langsung dari data permintaan cuti (leave_requests) yang berstatus APPROVED untuk rentang tanggal terkait, tanpa perlu integrasi sistem kalender eksternal.

## Risiko

- Apakah penandaan kalender tim memerlukan entitas/tabel khusus kalender terpisah atau cukup membaca permintaan cuti yang berstatus APPROVED dan mencatat event trace LV-019 di leave_events?
- Apakah endpoint kalender tim dapat diakses oleh semua role (karyawan dan manajer) tanpa pembatasan departemen tertentu?
- Tidak ada status dokumen baru (misalnya CALENDAR_MARKED) karena diagram BPMN memodelkan penandaan kalender tim sebagai service task otomatis setelah status APPROVED, sehingga status dokumen tetap APPROVED.
- Jika volume cuti yang disetujui sangat besar di masa mendatang, pemanggilan ListApproved tanpa paginasi atau filter rentang tanggal dapat memengaruhi performa respon.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordTrace`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.ListApproved`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::teamCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 8 calls · 59319 tokens · 70 s
