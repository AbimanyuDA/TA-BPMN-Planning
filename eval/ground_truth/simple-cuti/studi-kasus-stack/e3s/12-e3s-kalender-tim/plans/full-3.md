# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:55 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti dengan percabangan paralel baru (XOR-AND stack) yang mencakup 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Perubahan mencakup pembuatan file migrasi database baru, pembaruan domain dan service logic untuk mengeksekusi kedua trace task secara atomik, penyesuaian UI review panel dan badge kalender di workspace, serta penambahan unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pencatatan ke kalender tim memerlukan tabel basis data terpisah atau cukup menggunakan event log yang ada?
- **Perlu dikonfirmasi**: Bagaimanakah struktur tabel untuk 'Tandai di kalender tim' pada basis data?
- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tabel database terpisah atau cukup menggunakan query dari tabel leave_requests yang berstatus disetujui?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung pencatatan kalender dan audit event

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan migrasi 000003_team_calendar_events.up.sql. Walaupun tabel leave_requests dan leave_events sudah fleksibel untuk status 'APPROVED', jika penandaan kalender tim memerlukan entitas/indeks atau schema terpisah, atau jika skema migrasi baru diperlukan sesuai aturan schema migration, pastikan migrasi baru dibuat tanpa memodifikasi 000001_leave_requests.up.sql. Jika hanya memastikan dukungan event LV-019 pada leave_events, buat indeks pendukung query kalender tim berdasarkan rentang tanggal cuti yang disetujui.

**Alasan:** Sesuai aturan, migrasi yang sudah berjalan tidak boleh diubah (000001_leave_requests.up.sql sudah ada). Kebutuhan menampilkan cuti yang disetujui per tanggal pada kalender tim memerlukan indeks performa pada leave_requests(status, start_date, end_date) atau tabel kalender.

```sql
CREATE INDEX IF NOT EXISTS idx_leave_requests_calendar
ON leave_requests (status, start_date, end_date)
WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql dapat dieksekusi tanpa error.
- Query cuti untuk kalender tim berdasarkan status APPROVED dan rentang tanggal dapat memanfaatkan index baru.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Simpan hasil keputusan dan pencatatan kalender dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Memperbarui fungsi SaveDecision di Store agar eksekusi atomic transaksi (pgx.BeginFunc) memastikan perubahan status 'APPROVED' / 'Catat cuti disetujui' dan penandaan event kalender (trace baru) terekam secara bersamaan dalam transaksi yang sama.

**Alasan:** Memenuhi checklist state.sync_all pada stack XOR-AND: 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus disimpan bersamaan secara atomik tanpa ada yang tertinggal.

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

- Transaksi rollback sepenuhnya jika salah satu operasi pembaruan status atau perekaman event gagal.
- Status berhasil diperbarui ke APPROVED dan event trace persetujuan tersimpan dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta TraceCalendar dan perbarui jejak audit untuk task Tandai di kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Definisikan konstanta trace BPMN baru TraceCalendar = "LV-019" (Tandai di kalender tim) di package domain serta sediakan method atau helper Traces() yang mengembalikan daftar task audit saat persetujuan, sehingga kedua task dalam percabangan paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') tercatat.

**Alasan:** Sesuai keputusan analis dan C4 [usecase.automation], task otomatis baru 'Tandai di kalender tim' (LV-019) dieksekusi saat status cuti disetujui bersamaan dengan pencatatan cuti disetujui (LV-003).

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

// Traces returns all BPMN task traces executed for this decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019'.
- DecisionApprove menghasilkan jejak audit untuk TraceApprove ('LV-003') dan TraceCalendar ('LV-019').

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui Service.Review untuk mengeksekusi kedua branch paralel pada keputusan approve

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Modifikasi method Review pada Service agar saat keputusan adalah 'approve', kedua task paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') disimpan / dicatat ke event log melalui SaveDecision untuk setiap trace (TraceApprove dan TraceCalendar) atau memanggil trace list dari domain.

**Alasan:** Sesuai checklist [usecase.branch], [usecase.guard], dan [usecase.run_all], keputusan approve bertindak sebagai guard yang memicu stack XOR-AND paralel, sehingga kedua task harus tereksekusi seluruhnya.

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

- Ketika keputusan adalah DecisionApprove, Store.SaveDecision dipanggil untuk TraceApprove dan TraceCalendar.
- Ketika keputusan adalah DecisionReject, Store.SaveDecision hanya dipanggil untuk TraceReject.
- Jika salah satu penyimpanan gagal, Service.Review mengembalikan error yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Pastikan HTTP endpoint approve memicu alur review dengan keputusan domain.DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Verifikasi dan pertahankan integrasi endpoint approve() yang memanggil review() dengan domain.DecisionApprove, memicu eksekusi usecase Service.Review yang menjalankan blok paralel pencatatan cuti dan kalender tim.

**Alasan:** Sesuai keputusan analis [api.decision] dan [api.trigger], pemanggilan HTTP endpoint approve menjadi pemicu (trigger) alur sistem untuk menandai kalender tim serta mencatat persetujuan cuti.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint POST untuk approve meneruskan domain.DecisionApprove ke method review().
- Response status HTTP 200 OK dengan payload data permintaan cuti yang telah disetujui jika sukses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Sediakan tombol aksi persetujuan untuk alur Disetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen item peninjauan cuti di LeaveReviewPanel agar menampilkan tombol aksi 'Setujui' yang memanggil API persetujuan cuti dan mentrigger callback onDecided saat diklik.

**Alasan:** Sesuai keputusan analis dan perubahan C1 (checklist ui.decision), peninjau memerlukan opsi aksi 'Setujui' untuk memutuskan permintaan cuti yang berlanjut ke cabang pencatatan dan penandaan kalender secara paralel.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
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
    <li className="leave-review__item">
      <div>
        <p className="leave-review__title">{request.employeeName} · {request.days} hari</p>
        <p className="leave-review__meta">{request.reason}</p>
      </div>
      <div className="leave-review__actions">
        <button type="button" disabled={submitting} onClick={handleApprove}>
          Setujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia pada setiap item permintaan berstatus SUBMITTED untuk aktor manajer.
- Mengklik tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan request.id yang sesuai.
- Callback onDecided terpanggil setelah aksi persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S7. Tampilkan indikator status kalender tim pada daftar cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S5

Tambahkan elemen visual atau badge pada workspace daftar cuti yang menampilkan bahwa permintaan berstatus APPROVED telah ditandai di kalender tim.

**Alasan:** Memenuhi kebutuhan C4 (checklist ui.status) agar pengguna mengetahui dampak dari langkah otomatis 'Tandai di kalender tim' pada cuti yang telah disetujui.

```tsx
{request.status === "APPROVED" && (
  <span className="leave-badge leave-badge--calendar" title="Ditandai di kalender tim">
    Ditandai di kalender tim
  </span>
)}
```

**Kriteria penerimaan:**

- Setiap item cuti yang berstatus APPROVED menampilkan label atau badge 'Ditandai di kalender tim'.
- Pengguna dapat melihat status penandaan kalender tim secara jelas pada daftar cuti di LeaveWorkspace.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Tambahkan penataan gaya untuk badge status kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Tambahkan kelas gaya `.leave-badge--calendar` di `frontend/features/leave/leave.css` untuk memberi aksen visual yang konsisten bagi item yang sudah tercatat di kalender tim.

**Alasan:** Mendukung keterbacaan status otomatis dari aktivitas penandaan kalender tim pada antarmuka pengguna.

```css
.leave-badge--calendar {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 500;
  border-radius: 4px;
  background-color: var(--color-surface-subtle, #e6fffa);
  color: var(--color-accent, #00776b);
}
```

**Kriteria penerimaan:**

- Kelas `.leave-badge--calendar` terdefinisi dan tidak merusak layout komponen yang ada di leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Perbarui unit test Review untuk memverifikasi eksekusi cabang paralel dan trace task baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8

Sesuaikan TestReviewRecordsTheBranchTask untuk memeriksa bahwa saat keputusan disetujui (domain.DecisionApprove), kedua task dalam blok paralel XOR-AND tercatat ('Catat cuti disetujui' dengan trace LV-003 dan 'Tandai di kalender tim' dengan trace LV-019). Tambahkan juga pengujian atomisitas transaksi di mana kegagalan pada salah satu cabang paralel menggagalkan keseluruhan penyimpanan log dan state.

**Alasan:** Sesuai keputusan analis pada C1, C3, dan C4 serta pemodelan BPMN baru, persetujuan cuti kini bercabang secara paralel ke pencatatan cuti dan penandaan di kalender tim. Unit test pada layer application service perlu menguji penyimpanan trace untuk kedua task paralel dan memastikan konsistensi penanganan error.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Pengujian verifikasi trace task paralel saat disetujui
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want %s, got %s", domain.StatusApproved, got.Status)
	}

	// Memastikan kedua task paralel (LV-003 dan LV-019) tercatat di log
	traces := []string{store.Log[1].Trace, store.Log[2].Trace}
	if traces[0] != domain.TraceApprove || traces[1] != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status permintaan berubah menjadi APPROVED
- Log event memuat trace 'LV-003' (Catat cuti disetujui) dan 'LV-019' (Tandai di kalender tim) secara berurutan
- Test kasus penolakan (domain.DecisionReject) tetap memverifikasi trace tunggal untuk penolakan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)

## Asumsi

- Task otomatis 'Tandai di kalender tim' dieksekusi secara otomatis oleh sistem saat permohonan disetujui tanpa memerlukan input manual dari pengguna.
- Tabel kalender tim atau logika pencatatan kalender akan diintegrasikan dalam transaksi penyimpanan keputusan cuti yang disetujui.
- Task Tandai di kalender tim (LV-019) dijalankan secara otomatis di backend ketika keputusan cuti adalah disetujui.

## Risiko

- Apakah 'Tandai di kalender tim' membutuhkan tabel terpisah (misalnya team_calendar) atau cukup membaca leave_requests yang berstatus APPROVED dengan event trace LV-019?
- Apakah penandaan di kalender tim memerlukan integrasi eksternal atau penyimpanan terpisah di tabel kalender khusus selain pencatatan event audit trace LV-019?
- Apakah penandaan di kalender tim memiliki status kegagalan terpisah (misal: kalender eksternal sinkronisasi gagal), atau dianggap selalu berhasil secara atomik bersama pencatatan persetujuan cuti?
- Apakah kegagalan saat sinkronisasi kalender tim (LV-019) harus membatalkan status approval secara keseluruhan (rollback transaksi) atau dicatat sebagai status parsial/retryable async?
- Jika penandaan di kalender tim melibatkan integrasi eksternal atau dependensi pihak ketiga di masa mendatang, kegagalan kalender dapat membatalkan persetujuan cuti jika berada dalam transaksi basis data yang sama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 8 calls · 40075 tokens · 38 s
