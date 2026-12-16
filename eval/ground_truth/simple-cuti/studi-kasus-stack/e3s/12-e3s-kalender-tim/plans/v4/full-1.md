# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:58 UTC

## Ringkasan

Rencana ini menambahkan alur paralel setelah persetujuan cuti (cabang Disetujui) yang mencakup pencatatan cuti disetujui dan penandaan di kalender tim. Perubahan mencakup migrasi basis data kalender tim, modifikasi domain dan layanan untuk menangani jejak (trace) paralel, penambahan endpoint kalender, serta pembaruan antarmuka dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan data untuk 'Tandai di kalender tim' jika belum ada tabel khusus kalender di database?
- **Perlu dikonfirmasi**: Apakah tabel atau entitas khusus untuk kalender tim sudah tersedia di basis data, atau perlu dibuat tabel baru untuk menyimpan penandaan kalender tersebut?
- **Perlu dikonfirmasi**: Bagaimana format spesifik dari endpoint API untuk mengambil data kalender tim yang menampilkan cuti per tanggal untuk semua karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S7 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | - | S2 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S2, S3, S4, S5 | - | S10, S11 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S9 | S10, S12 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel entri kalender tim untuk cuti disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan migrasi 000003_team_calendar.up.sql untuk membuat tabel team_calendar_entries yang menyimpan tanggal cuti karyawan yang disetujui beserta referensi ke request_id dan employee_id.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas 'Tandai di kalender tim' (C4), kalender tim perlu menampilkan cuti yang disetujui per tanggal untuk semua karyawan.

```sql
CREATE TABLE team_calendar_entries (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date       DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_entries_date ON team_calendar_entries (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dijalankan tanpa error pada basis data Postgres.
- Tabel team_calendar_entries memiliki foreign key ke leave_requests(id) dan employees(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Perbarui SaveDecision untuk menyinkronkan status disetujui dan kalender tim dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Memperbarui fungsi SaveDecision pada backend/internal/leave/adapter/postgres/store.go agar jika keputusan berstatus APPROVED, entri kalender tim dibuat untuk setiap rentang tanggal cuti dalam transaksi database yang sama.

**Alasan:** Sesuai requirement stack C3 (state.sync_all), pencatatan cuti disetujui dan penandaan di kalender tim harus berada dalam satu transaksi atomik tanpa ada cabang yang tertinggal.

```go
if req.Status == "APPROVED" {
    _, err = tx.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, employee_id, date, created_at)
SELECT $1::uuid, $2, d::date, $3
FROM generate_series($4::date, $5::date, '1 day'::interval) d
ON CONFLICT (employee_id, date) DO NOTHING`,
        req.ID, req.EmployeeID, req.DecidedAt, req.StartDate, req.EndDate)
    if err != nil {
        return fmt.Errorf("insert team calendar entries: %w", err)
    }
}
```

**Kriteria penerimaan:**

- Jika req.Status adalah 'APPROVED', entri dibuat di team_calendar_entries untuk setiap tanggal dari start_date hingga end_date.
- Jika terjadi kegagalan saat memasukkan ke kalender tim, transaksi dibatalkan (rollback) dan update status permintaan cuti tidak tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Definisikan trace BPMN untuk penandaan kalender tim dan sediakan helper Traces

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Tambahkan konstanta TraceMarkCalendar = "LV-019" pada blok konstanta trace BPMN. Tambahkan method Traces() []string pada Decision agar keputusan persetujuan menghasilkan kedua trace tugas paralel (LV-003 Catat cuti disetujui dan LV-019 Tandai di kalender tim).

**Alasan:** Sesuai perubahan C3 dan C4, ketika permintaan cuti disetujui, alur membentuk stack XOR-AND di mana tugas LV-003 dan LV-019 dijalankan secara bersamaan.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)

func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceMarkCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar bernilai 'LV-019'
- Pemanggilan DecisionApprove.Traces() mengembalikan slice ["LV-003", "LV-019"]
- Pemanggilan DecisionReject.Traces() mengembalikan slice ["LV-004"]

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Jalankan pencatatan cuti disetujui dan penandaan kalender tim pada usecase Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Perbarui method Review pada Service agar menyimpan trace untuk setiap tugas dalam cabang keputusan (memanggil Store.SaveDecision untuk setiap trace dari decision.Traces()). Tambahkan method GetTeamCalendar pada Service untuk membaca entri kalender cuti yang telah disetujui.

**Alasan:** C3 dan C4 mensyaratkan eksekusi semua cabang paralel secara otomatis saat cuti disetujui serta ketersediaan data kalender tim.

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
	for _, trace := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}

func (s Service) TeamCalendar(ctx context.Context) ([]domain.LeaveRequest, error) {
	return s.Store.ApprovedRequests(ctx)
}
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, Store.SaveDecision dipanggil untuk LV-003 dan LV-019
- Method TeamCalendar mengembalikan daftar cuti yang disetujui dari Store

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Sediakan endpoint GET kalender tim dan pastikan endpoint review/approve merespons hasil eksekusi

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4

Tambahkan method teamCalendar pada Handler yang memanggil Service.TeamCalendar dan mendaftarkannya pada routing HTTP (GET /team-calendar atau GET /calendar). Pastikan handler approve dan review tetap memproses keputusan dan mengembalikan payload data permintaan cuti.

**Alasan:** Menjawab temuan review sebelumnya: frontend membutuhkan endpoint HTTP backend untuk membaca data kalender tim yang menandai cuti disetujui per tanggal.

```go
func (h Handler) teamCalendar(w http.ResponseWriter, r *http.Request) {
	cal, err := h.Service.TeamCalendar(r.Context())
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": cal})
}

// Pada Routes(mux *http.ServeMux):
// mux.HandleFunc("GET /team-calendar", h.teamCalendar)
```

**Kriteria penerimaan:**

- Endpoint GET /team-calendar mengembalikan status 200 OK beserta data entri cuti tim
- Endpoint POST /leave-requests/{id}/approve memicu pemrosesan status disetujui dan mengembalikan data permintaan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Sediakan client helper frontend getTeamCalendar dan approveLeaveRequest

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Perbarui/tambahkan fungsi getTeamCalendar pada lib/api.ts untuk memanggil endpoint GET /team-calendar yang mengembalikan daftar permintaan cuti yang disetujui untuk tampilan kalender tim.

**Alasan:** Dibutuhkan fungsi frontend client untuk mengambil data kalender tim cuti disetujui sesuai catatan BPMN pada aktivitas LV-019.

```ts
/** LV-019 Tandai di kalender tim: ambil daftar cuti disetujui untuk kalender tim */
export function getTeamCalendar(actorId: string): Promise<LeaveRequest[]> {
  return api<LeaveRequest[]>("/team-calendar", actorId, { method: "GET" });
}

/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003 and LV-019) */
export function approveLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar mengirimkan request GET ke /team-calendar dengan actorId dan mengembalikan Promise<LeaveRequest[]>
- Fungsi approveLeaveRequest memanggil POST ke /leave-requests/{id}/approve

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Perbarui panel peninjauan cuti untuk mendukung aksi persetujuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan tombol aksi 'Setujui' pada item ulasan cuti di LeaveReviewPanel yang memanggil fungsi approveLeaveRequest dari api klien, menangani status pengiriman serta memicu callback onDecided setelah berhasil.

**Alasan:** Sesuai keputusan analis pada C1 dan item checklist ui.decision, manajer membutuhkan kontrol interaktif untuk menyetujui permintaan cuti.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [submitting, setSubmitting] = useState(false);
  async function handleApprove() {
    setSubmitting(true);
    try {
      await approveLeaveRequest(actorId, request.id);
      onDecided();
    } finally {
      setSubmitting(false);
    }
  }
  return (
    <li>
      <span>{request.employeeName} · {request.days} hari</span>
      <button type="button" disabled={submitting} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia pada item pengajuan cuti berstatus SUBMITTED
- Menekan tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan request.id yang tepat
- Callback onDecided dipanggil setelah permintaan persetujuan berhasil diselesaikan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Tambahkan fungsi pemanggilan API kalender tim

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 90%

Bergantung pada: S5, S6

Menambahkan fungsi getTeamCalendar pada lib api untuk mengambil entri cuti yang disetujui untuk tampilan kalender tim.

**Alasan:** Sesuai keputusan analis C4 untuk lapisan api.client, frontend membutuhkan fungsi klien untuk mengambil data kalender tim yang mencatat cuti karyawan yang disetujui.

```tsx
export interface CalendarEntry {
  id: string;
  employeeName: string;
  startDate: string;
  endDate: string;
}

export async function getTeamCalendar(actorId: string): Promise<CalendarEntry[]> {
  return api<CalendarEntry[]>("/calendar", actorId);
}
```

**Kriteria penerimaan:**

- Fungsi getTeamCalendar diekspor dan mengirimkan GET request ke endpoint /calendar dengan header aktor yang sesuai
- Mengembalikan data daftar entri kalender cuti yang disetujui

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tampilkan bagian kalender tim di ruang kerja cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Menghubungkan pemanggilan getTeamCalendar di LeaveWorkspace untuk memuat data kalender tim secara berkala/reload dan merendernya dalam antarmuka ruang kerja.

**Alasan:** Sesuai keputusan analis pada C4 dan checklist ui.status serta catatan diagram, sistem menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan pada kalender tim.

```tsx
const [calendar, setCalendar] = useState<CalendarEntry[]>([]);

const reload = useCallback(() => {
  if (!actorId) return;
  listLeaveRequests(actorId)
    .then((list) => { setRequests(list); setError(null); })
    .catch(() => setError("Permintaan cuti tidak dapat dimuat."));
  getTeamCalendar(actorId)
    .then(setCalendar)
    .catch(() => {});
}, [actorId]);

// Render kalender tim di dalam antarmuka workspace
<section className="leave-card leave-calendar" aria-labelledby="calendar-title">
  <h2 id="calendar-title">Kalender Tim</h2>
  <ul>
    {calendar.map((item) => (
      <li key={item.id}>{item.employeeName} ({item.startDate} s/d {item.endDate})</li>
    ))}
  </ul>
</section>
```

**Kriteria penerimaan:**

- Komponen LeaveWorkspace mengambil dan menampilkan data kalender tim saat aktor aktif berubah atau data diperbarui
- Menampilkan daftar cuti yang disetujui sesuai catatan diagram untuk semua karyawan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi trace paralel persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7, S8, S9

Perbarui tabel test case TestReviewRecordsTheBranchTask agar memverifikasi bahwa ketika keputusan berupa Disetujui (domain.DecisionApprove), log jejak peristiwa merekam kedua aktivitas paralel: 'Catat cuti disetujui' (domain.TraceApprove / LV-003) dan 'Tandai di kalender tim' (LV-019), serta memastikan penolakan tetap hanya mencatat satu jejak.

**Alasan:** Sesuai perubahan C1, C3, dan C4, alur persetujuan kini membentuk stack XOR-AND paralel yang mewajibkan pencatatan kedua cabang secara atomik (Catat cuti disetujui dan Tandai di kalender tim).

```go
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, "LV-019"}},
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
		if len(store.Log)-1 != len(c.traces) {
			t.Fatalf("%s: got %d trace events, want %d", c.decision, len(store.Log)-1, len(c.traces))
		}
		for i, tr := range c.traces {
			if store.Log[1+i].Trace != tr {
				t.Fatalf("%s: event[%d] got %s, want %s", c.decision, i, store.Log[1+i].Trace, tr)
			}
		}
	}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi eksekusi domain.DecisionApprove menghasilkan trace LV-003 dan LV-019 pada store log
- TestReviewRecordsTheBranchTask memverifikasi eksekusi domain.DecisionReject menghasilkan trace penolakan seperti semula
- Semua pengujian unit service_test.go berhasil dijalankan tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove untuk memverifikasi trace kedua cabang paralel pada integrasi HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Perbarui assertion pada TestSubmitThenApprove agar memeriksa bahwa pemanggilan endpoint /approve menghasilkan 3 event log di leavetest.Store (submit, catat cuti disetujui, dan tandai di kalender tim).

**Alasan:** Sesuai C3 dan analis layer test, pengujian integrasi yang ada harus diperbarui untuk mencakup event dari kedua cabang paralel pada proses persetujuan.

```go
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi respons status HTTP 200 dan data status 'APPROVED'
- Panjang store.Log setelah persetujuan berjumlah 3 dengan trace LV-001 (submit), LV-003 (catat cuti), dan LV-019 (kalender tim)

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Perbarui unit test LeaveReviewPanel untuk memvalidasi alur konfirmasi persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9

Perbarui atau tambahkan skenario pengujian pada describe('LeaveReviewPanel') untuk memastikan komponen menangani aksi persetujuan serta memastikan pemanggilan API persetujuan berjalan sesuai kontrak alur sistem baru.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui], pengujian komponen antarmuka memastikan aksi persetujuan pada LeaveReviewPanel memanggil API persetujuan dengan benar.

```tsx
  it("calls approve API and invokes onDecided callback on approval", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    const approveBtn = screen.getByRole("button", { name: "Setujui" });
    await userEvent.click(approveBtn);

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian memverifikasi tombol 'Setujui' memanggil approveLeaveRequest dengan parameter ID aktor dan ID permintaan yang tepat
- Callback onDecided dipanggil setelah pemanggilan API selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk pilihan persetujuan sudah ditangani secara langsung oleh logika keputusan yang ada pada alur tinjauan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: tidak berlaku (Tampilan antarmuka untuk hasil persetujuan sudah ditangani oleh komponen panel tinjauan cuti yang ada dan diperbarui secara otomatis.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: tidak berlaku (Pengujian komponen antarmuka yang ada sudah memadai untuk aksi tombol setujui tanpa memerlukan perubahan tambahan pada struktur tes UI.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S12)

## Asumsi

- Pencatatan kalender tim dikerjakan secara otomatis oleh sistem saat keputusan disetujui.
- Struktur database mengikuti pola migrasi yang sudah ada pada proyek.
- Pencatatan ke kalender tim dilakukan secara otomatis oleh sistem dalam transaksi basis data yang sama dengan pencatatan cuti disetujui.
- Struktur basis data untuk tabel event dan log penelusuran sudah mendukung pencatatan event paralel.
- Tugas sistem LV-019 "Tandai di kalender tim" dijalankan secara otomatis di sisi backend ketika keputusan setujui diproses.
- Kalender tim menggunakan basis data yang sama dengan permintaan cuti untuk menampilkan cuti yang berstatus disetujui.

## Risiko

- Apakah rentang tanggal di kalender tim mencakup hari libur/akhir pekan secara otomatis atau hanya rentang kalender murni (generate_series) perlu dikonfirmasi dengan aturan bisnis/BPMN.
- Apakah penandaan kalender tim (LV-019) memerlukan entri tabel kalender khusus yang terpisah dari tabel leave_events dan leave_requests, atau cukup diwakili oleh pencatatan event trace LV-019?
- Format payload respon backend untuk endpoint kalender tim (/calendar) belum didefinisikan secara eksplisit dalam kontrak BPMN, sehingga diasumsikan menyajikan daftar cuti yang disetujui.
- Apakah penandaan kalender tim (LV-019) memerlukan entri model terpisah di database kalender atau cukup query terhadap permintaan cuti yang berstatus APPROVED per tanggal?
- Pencatatan trace berulang dengan SaveDecision di Service.Review berpotensi menimbulkan multiple writes atau konflik transaksi jika SaveDecision juga melakukan perubahan status entitas.

## Temuan reviewer lain

- **medium** (S6, S8): Terdapat duplikasi langkah pada berkas frontend/lib/api.ts antara langkah S6 dan S8 untuk fungsi getTeamCalendar.
- **low** (S4, S5): Pada langkah S4, Service.TeamCalendar disebutkan dipanggil di S5 tetapi didefinisikan sebagai GetTeamCalendar di S4. Pastikan penamaan method konsisten di layer application dan adapter HTTP.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::teamCalendar`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::getTeamCalendar`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 10 calls · 57318 tokens · 58 s
