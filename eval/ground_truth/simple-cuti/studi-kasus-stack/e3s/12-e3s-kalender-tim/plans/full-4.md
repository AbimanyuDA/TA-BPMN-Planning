# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:56 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang persetujuan baru yang mengarah pada eksekusi paralel (XOR-AND stack) antara pencatatan cuti disetujui dan penandaan di kalender tim oleh sistem. Perubahan mencakup penyesuaian domain trace, use case, persistensi transaksi atomik, penyesuaian UI/CSS untuk umpan balik kalender tim, serta pembaruan unit dan integrasi test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Berapa ID trace BPMN spesifik yang diberikan untuk task 'Tandai di kalender tim'?
- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan data untuk 'Tandai di kalender tim' di dalam database?
- **Perlu dikonfirmasi**: Bagaimana tampilan spesifik dari kalender tim untuk menampilkan cuti per tanggal bagi semua karyawan?

## Langkah per service

### Backend

#### S1. Pastikan pencatatan keputusan cuti dan penandaan kalender tim tersimpan dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui atau pertahankan SaveDecision di backend/internal/leave/adapter/postgres/store.go agar eksekusi pembaruan status leave_requests dan pencatatan event ke leave_events dijalankan dalam satu transaksi pgx.BeginFunc yang atomik, memastikan hasil dari 'Catat cuti disetujui' dan 'Tandai di kalender tim' tersinkronisasi tanpa ada cabang yang terlewat.

**Alasan:** Sesuai keputusan C3 dan checklist state.sync_all, cabang paralel pada stack XOR-AND ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersamaan secara atomik dalam satu transaksi database.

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

- Pembaruan status leave_requests dan penambahan record leave_events berhasil dieksekusi di dalam blok pgx.BeginFunc yang sama.
- Jika salah satu query gagal, seluruh transaksi di-rollback dan tidak ada data parsial yang tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Tegaskan transisi status dokumen cuti menjadi APPROVED saat disetujui dan ditandai di kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Pastikan transisi status permintaan cuti saat disetujui bertransisi dari 'SUBMITTED' ke 'APPROVED' melalui klausul WHERE id::text = $1 AND status = 'SUBMITTED' pada query update dan status 'APPROVED' tercatat pada tabel peristiwa leave_events. Periksa bahwa transisi hanya dapat terjadi jika status awal adalah 'SUBMITTED', sehingga mencegah transisi ilegal atau duplikasi persetujuan/penandaan kalender.

**Alasan:** Memenuhi checklist state.transition untuk penambahan aktivitas C4 ('Tandai di kalender tim'), di mana dokumen cuti masuk ke status 'APPROVED' yang mengindikasikan persetujuan selesai dan masuk ke kalender tim, serta memastikan transisi keluar dari 'SUBMITTED'.

```go
// Memastikan transisi status dokumen hanya dari 'SUBMITTED' ke status keputusan ('APPROVED')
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
```

**Kriteria penerimaan:**

- Permintaan cuti hanya dapat bertransisi ke status 'APPROVED' jika status saat ini adalah 'SUBMITTED'.
- Pemanggilan SaveDecision untuk dokumen yang sudah berstatus 'APPROVED' atau status selain 'SUBMITTED' mengembalikan domain.ErrConflict.
- Status 'APPROVED' tersimpan pada leave_requests dan dicatat dalam leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta trace untuk tugas Tandai di kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S2

Menambahkan identifier konstanta trace BPMN baru `TraceCalendar = "LV-019"` (atau task penandaan kalender tim terkait) ke dalam domain agar pelacakan eksekusi paralel pada cabang persetujuan dapat dicatat.

**Alasan:** Sesuai keputusan analis untuk C1 dan C4, tugas 'Tandai di kalender tim' ditambahkan ke dalam proses domain saat status disetujui (LV-019).

```go
// BPMN element ids written to leave_events, so every stored change points back
// to the task that made it.
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

// Traces returns all BPMN task IDs executed for a decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta `TraceCalendar` terdefinisi dengan nilai `LV-019`.
- `Decision.Traces()` atau pemetaan trace mengembalikan kedua trace (`TraceApprove` dan `TraceCalendar`) untuk `DecisionApprove`.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Jalankan pencatatan blok paralel saat permintaan cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2

Modifikasi metode `Service.Review` agar saat keputusan disetujui (`DecisionApprove`), kedua task dalam blok paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') disimpan atau dieksekusi secara lengkap ke `Store`.

**Alasan:** Sesuai C3 (usecase.run_all) dan C4 (state.transition), seluruh cabang pada blok paralel stack XOR-AND harus dijalankan saat status disetujui.

```go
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
```

**Kriteria penerimaan:**

- Memanggil `Review` dengan keputusan `DecisionApprove` mencatat event dengan trace `TraceApprove` dan `TraceCalendar`.
- Jika salah satu penyimpanan trace gagal, error dikembalikan.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S5. Pastikan endpoint approve memicu alur persetujuan lengkap dengan kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 90%

Bergantung pada: S3, S4

Memastikan bahwa endpoint `approve` mengeksekusi usecase `Review` dengan parameter keputusan yang tepat sehingga pemicu otomatis kalender tim terakomodasi dalam proses approval.

**Alasan:** Sesuai keputusan analis pada C4 [api.trigger], pemanggilan aksi persetujuan via HTTP mentrigger usecase review yang mengeksekusi pencatatan kalender tim.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Request HTTP ke endpoint persetujuan berhasil mengembalikan status HTTP 200 dengan data entitas yang telah diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tampilkan notifikasi penandaan kalender tim pada hasil persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen LeaveReviewPanel (dan subkomponen ReviewItem di dalamnya) untuk menyertakan pesan atau indikator setelah permintaan disetujui bahwa cuti tersebut telah otomatis dicatat dan ditandai di kalender tim.

**Alasan:** Sesuai checklist ui.status dan analisis C4, antarmuka peninjauan perlu memberi kepastian visual kepada manajer bahwa sistem secara otomatis menandai jadwal cuti yang telah disetujui ke dalam kalender tim.

```tsx
// In frontend/features/leave/leave-review-panel.tsx
// Add feedback indicator upon successful approval
const [feedback, setFeedback] = useState<string | null>(null);

async function handleApprove(requestId: string) {
  await approveLeaveRequest(actorId, requestId);
  setFeedback("Cuti disetujui dan telah ditandai di kalender tim.");
  onDecided();
}

// Render inside LeaveReviewPanel:
{feedback && (
  <p className="leave-status-notice" role="status">
    {feedback}
  </p>
)}
```

**Kriteria penerimaan:**

- Setelah aksi 'Setujui' berhasil dijalankan, pesan yang menyatakan cuti disetujui dan ditandai pada kalender tim ditampilkan ke layar.
- Komponen tetap merender daftar permohonan yang menunggu tanpa mengganggu interaksi form lainnya.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S7. Tambahkan gaya visual untuk notifikasi status kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Tambahkan selector class CSS .leave-status-notice untuk menampilkan banner atau pesan status konfirmasi kalender tim dengan gaya yang selaras dengan tema sistem.

**Alasan:** Menjamin tampilan status aksi penandaan kalender terlihat jelas, konsisten, dan rapi pada antarmuka peninjauan cuti.

```css
.leave-status-notice {
  margin-bottom: 16px;
  padding: 10px 14px;
  background-color: var(--color-surface-success, #e6f4ea);
  color: var(--color-ink-success, #137333);
  border-radius: 6px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Class .leave-status-notice terdefinisi dengan baik tanpa merusak styling leave-card atau leave-header yang sudah ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi trace task paralel pada persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perbarui TestReviewRecordsTheBranchTask pada service_test.go agar memeriksa bahwa ketika keputusan disetujui (domain.DecisionApprove), trace event yang tercatat mencakup task paralel yang dihasilkan ('LV-003' dan 'LV-019').

**Alasan:** Sesuai keputusan analis untuk C1 dan E10, cabang persetujuan kini membentuk stack paralel dengan penambahan task otomasi 'Tandai di kalender tim' sehingga event trace saat review disetujui harus memvalidasi kedua event.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision   domain.Decision
		note       string
		status     domain.Status
		wantTraces []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove, "LV-019"}},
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
		if len(store.Log) != len(c.wantTraces) {
			t.Fatalf("%s: got %d logs, want %d: %+v", c.decision, len(store.Log), len(c.wantTraces), store.Log)
		}
		for i, trace := range c.wantTraces {
			if store.Log[i].Trace != trace {
				t.Fatalf("%s: log[%d] trace = %s, want %s", c.decision, i, store.Log[i].Trace, trace)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi keberadaan trace event 'LV-019' bersamaan dengan 'LV-003' saat permohonan disetujui.
- Test tetap memverifikasi alur penolakan hanya mencatat trace penolakan ('LV-004').

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi trace task paralel LV-003 dan LV-019

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui pengujian TestSubmitThenApprove pada handler_test.go untuk memastikan bahwa setelah persetujuan, store mencatat 3 event (submit LV-001, catat cuti disetujui LV-003, dan tandai di kalender tim LV-019).

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 serta E18, alur persetujuan mengeksekusi kedua branch dalam stack paralel, sehingga event log harus memverifikasi LV-003 dan LV-019 secara lengkap.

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

- TestSubmitThenApprove berhasil lolos dengan memastikan total panjang log adalah 3.
- store.Log[1].Trace diverifikasi bernilai 'LV-003' dan store.Log[2].Trace bernilai 'LV-019'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan pada state guard karena status 'APPROVED' sudah ada sebelumnya.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol keputusan 'Setujui' sudah ada di antarmuka peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai yang diizinkan untuk keputusan 'setujui' sudah ada pada API backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan 'setujui' sudah ditangani oleh logika aturan domain yang ada pada proses peninjauan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)

## Asumsi

- Task sistem 'Tandai di kalender tim' akan dicatat menggunakan ID trace baru di dalam event log sistem.
- Tabel kalender tim atau pencatatan kalender sudah tersedia atau ditangani di dalam transaksi penyimpanan yang sama.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari cabang paralel setelah cuti disetujui.
- Penyimpanan data kalender tim menggunakan struktur basis data yang sudah ada atau dicatat melalui event log proses cuti.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan tabel database kalender tersendiri atau cukup direpresentasikan dari query terhadap leave_requests berstatus APPROVED?
- Apakah tugas 'Tandai di kalender tim' memerlukan integrasi sistem eksternal/layanan kalender pihak ketiga di masa mendatang, ataukah cukup dicatat sebagai event/log internal BPMN pada `leave_events`?
- Apakah kalender tim memerlukan tampilan antarmuka terpisah (seperti halaman/komponen kalender bulanan) atau cukup berupa notifikasi status konfirmasi di panel tinjauan?
- Apakah kalender tim memerlukan tabel tersendiri atau cukup memanfaatkan query terhadap leave_requests dengan status 'APPROVED' sesuai catatan diagram?
- Jika penandaan kalender tim melibatkan integrasi eksternal (misal: kalender pihak ketiga) di masa depan, kegagalan jaringan perlu dimitigasi agar tidak membatalkan transaksi persetujuan tanpa mekanisme retry.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 10 calls · 44693 tokens · 47 s
