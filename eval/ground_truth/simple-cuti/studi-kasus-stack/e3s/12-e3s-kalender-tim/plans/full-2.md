# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:55 UTC

## Ringkasan

Rencana ini mengimplementasikan alur paralel (AND split/join) setelah persetujuan permohonan cuti, yang mencatat persetujuan cuti dan menambahkan entri ke kalender tim secara atomik dalam database serta merekam trace aktivitas BPMN terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah task sistem "Tandai di kalender tim" perlu dicatat sebagai trace event terpisah di tabel leave_events?
- **Perlu dikonfirmasi**: Bagaimana struktur kolom yang tepat untuk tabel team_calendar menurut spesifikasi sistem?
- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tabel basis data terpisah atau cukup menggunakan query berbasis rentang tanggal cuti yang disetujui?

## Langkah per service

### Database

#### S2. Buat migrasi tabel team_calendar

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · `team_calendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan migrasi 000003_team_calendar.up.sql untuk membuat tabel team_calendar yang menyimpan entri kalender tim saat cuti disetujui, terhubung ke leave_requests dan employees.

**Alasan:** Sesuai aturan migrasi baru dan checklist state.sync_all serta state.transition, tabel baru dibuat dalam migrasi baru bernomor urut berikutnya (setelah 000002) untuk mencatat cuti pada kalender tim.

```sql
CREATE TABLE team_calendar (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id),
    employee_id TEXT NOT NULL REFERENCES employees (id),
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_date >= start_date)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dijalankan tanpa error di postgres.
- Tabel team_calendar terbentuk dengan foreign key ke leave_requests(id) dan employees(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk menyisipkan entri team_calendar saat disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Memperluas transaksi pgx.BeginFunc pada SaveDecision sehingga jika status permohonan yang disimpan adalah APPROVED, maka entri kalender tim dimasukkan ke dalam tabel team_calendar di dalam transaksi yang sama.

**Alasan:** Memenuhi checklist state.sync_all agar pencatatan cuti disetujui dan penandaan kalender tim tersimpan secara atomik dalam satu transaksi database.

```go
if req.Status == "APPROVED" {
    _, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, start_date, end_date, created_at)
VALUES ($1, $2, $3, $4, $5)`,
        req.ID, req.EmployeeID, req.StartDate, req.EndDate, req.DecidedAt)
    if err != nil {
        return fmt.Errorf("insert team calendar: %w", err)
    }
}
return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
```

**Kriteria penerimaan:**

- Ketika keputusan disimpan dengan status APPROVED, baris baru ditambahkan ke tabel team_calendar.
- Jika penyimpanan ke team_calendar gagal, seluruh transaksi di rollback termasuk pembaruan status leave_requests.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Definisikan trace konstanta task BPMN kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Tambahkan konstanta TraceCalendar (LV-019) pada daftar BPMN element ids untuk merepresentasikan task otomatisasi 'Tandai di kalender tim'.

**Alasan:** Sesuai keputusan analis dan konvensi penjejakan BPMN di leave_request.go (LV-001, LV-003, LV-004), setiap task yang mencatat perubahan memiliki trace id.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019' di domain package.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Jalankan penandaan kalender tim saat permintaan cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Perbarui method Review pada Service agar saat keputusan adalah DecisionApprove (blok paralel XOR-AND stack), sistem mencatat keputusan persetujuan dan sekaligus memicu pencatatan/penandaan di kalender tim dengan trace TraceCalendar.

**Alasan:** Sesuai perubahan C3 dan C4, persetujuan cuti membentuk blok paralel yang mengharuskan 'Catat cuti disetujui' dan 'Tandai di kalender tim' dijalankan setelah keputusan disetujui.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.SaveDecision(ctx, decided, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Saat decision == DecisionApprove, task persetujuan (LV-003) dan penandaan kalender (LV-019) keduanya tercatat.
- Saat decision == DecisionReject, hanya keputusan penolakan (LV-004) yang tercatat.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Pastikan handler HTTP approve memicu eksekusi service review dengan DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Pastikan endpoint handler HTTP approve memanggil method review dengan domain.DecisionApprove yang memicu alur paralel persetujuan dan kalender pada service layer.

**Alasan:** Sesuai keputusan analis pada C4 api.trigger, persetujuan cuti melalui endpoint HTTP approve memicu pemrosesan otomatis di usecase.

```go
// approve triggers the review workflow for approval, executing both record approval and mark calendar branches.
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Panggilan HTTP POST approve mengeksekusi s.Service.Review dengan DecisionApprove.
- Response mengembalikan HTTP 200 OK dengan payload data permintaan cuti yang telah disetujui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui LeaveReviewPanel untuk menampilkan status dan hasil pemrosesan cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Tambahkan pesan umpan balik atau indikator konfirmasi di komponen LeaveReviewPanel/ReviewItem setelah peninjau menyetujui permintaan, mengonfirmasi bahwa cuti telah disetujui dan ditandai di kalender tim.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist ui.status, pengguna memerlukan konfirmasi visual saat cuti disetujui dan langkah otomatis menandai kalender tim telah dijalankan.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);

  const handleDecided = (request: LeaveRequest, outcome: "APPROVED" | "REJECTED") => {
    if (outcome === "APPROVED") {
      setSuccessMessage(`Cuti ${request.employeeName} disetujui dan ditandai di kalender tim.`);
    }
    onDecided(request);
  };

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {successMessage && <div className="leave-banner success" role="status">{successMessage}</div>}
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={(req, outcome) => handleDecided(req, outcome)} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Setelah menekan tombol 'Setujui', muncul notifikasi bahwa cuti disetujui dan ditandai pada kalender tim.
- Komponen tetap menampilkan daftar permintaan berstatus SUBMITTED yang belum diproses oleh pengguna.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S7. Perbarui TestSubmitThenApprove untuk memverifikasi log event cabang paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Perbarui ekspektasi verifikasi event log pada `TestSubmitThenApprove` agar memvalidasi kedua trace cabang paralel setelah disetujui, yaitu trace approval LV-003 ('Catat cuti disetujui') dan trace sistem LV-019 ('Tandai di kalender tim').

**Alasan:** Sesuai keputusan analis untuk C3, pengujian HTTP handler harus memastikan seluruh tugas cabang paralel terekam dan konsisten dalam event log saat permintaan disetujui.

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
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Handler test memastikan approval menghasilkan status HTTP 200 dan status APPROVED.
- Event log di in-memory store bertambah menjadi 3 item (submit LV-001, LV-003, dan LV-019).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi eksekusi cabang paralel dan trace LV-019

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Sesuaikan `TestReviewRecordsTheBranchTask` agar memverifikasi bahwa ketika keputusan adalah approve, service mencatat jejak aktivitas LV-003 dan LV-019 ('Tandai di kalender tim').

**Alasan:** Perubahan C4 menambahkan aktivitas sistem 'Tandai di kalender tim' (LV-019) yang dieksekusi bersamaan dengan pencatatan approval.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, domain.TraceMarkCalendar}},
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
			t.Fatalf("%s: got %s want %s", c.decision, got.Status, c.status)
		}
		for i, tr := range c.traces {
			if store.Log[1+i].Trace != tr {
				t.Fatalf("%s: expected trace %s at pos %d, got %+v", c.decision, tr, 1+i, store.Log)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- Kasus persetujuan (DecisionApprove) mencatat trace LV-003 dan LV-019 secara berurutan dalam store.Log.
- Kasus penolakan (DecisionReject) tetap hanya mencatat trace penolakan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard baru yang diperlukan karena status yang digunakan tetap APPROVED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Keputusan "Disetujui" sudah ada di antarmuka peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (API untuk keputusan setujui sudah ada dan tidak ada nilai keputusan baru yang ditambahkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang untuk setujui sudah dicakup oleh pengujian yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)

## Asumsi

- Task sistem "Tandai di kalender tim" berjalan otomatis setelah persetujuan dan tidak memerlukan interaksi pengguna baru di antarmuka.
- Tabel team_calendar diperlukan untuk mencatat entri kalender tim saat cuti disetujui.
- Penyimpanan paralel dilakukan dalam satu fungsi transaksi database yang sama agar tercapai sifat atomik.
- Tugas sistem LV-019 dijalankan secara otomatis setelah persetujuan cuti berhasil dicatat.

## Risiko

- Apakah penandaan kalender tim memerlukan integrasi atau tabel khusus di luar event store saat ini? Pertanyaan ini perlu dikonfirmasi pada diagram BPMN dan spesifikasi integrasi kalender.
- Penyisipan entri kalender tim berada dalam transaksi yang sama di database; pastikan skema dan constraint tabel team_calendar tidak menyebabkan rollback pada permohonan yang valid

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 8 calls · 38556 tokens · 54 s
