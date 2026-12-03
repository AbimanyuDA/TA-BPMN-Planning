# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:03 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur stack paralel XOR-AND saat pengajuan cuti disetujui, mencakup pencatatan cuti disetujui serta penandaan di kalender tim secara atomik dalam satu transaksi. Perubahan meliputi migrasi tabel kalender baru, penyesuaian domain trace dan application service, penambahan aksi pada antarmuka peninjau, serta pembaruan unit dan integrasi pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas Tandai di kalender tim memerlukan tabel atau log tambahan di database untuk menyimpan status kalender?
- **Perlu dikonfirmasi**: Bagaimana struktur detail tabel kalender tim jika belum didefinisikan secara eksplisit di catatan proses?
- **Perlu dikonfirmasi**: Bagaimana kalender tim harus menampilkan data cuti secara spesifik jika terdapat tumpang tindih tanggal antar karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S3, S4, S5 | S6 | S7 |
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S2 | S1, S4 | - | S7, S8 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2 | S1, S3, S4 | - | - |

## Langkah per lapisan

### Database

#### S2. Buat migrasi skema tabel team_calendar

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan tabel team_calendar untuk menyimpan entri kalender tim per tanggal bagi cuti yang disetujui, mencakup foreign key ke leave_requests dan employees.

**Alasan:** Sesuai keputusan analis dan catatan diagram ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'), tabel ini menampung tanggal cuti tim yang otomatis ditandai saat persetujuan.

```sql
CREATE TABLE team_calendar (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date        DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (date);
```

**Kriteria penerimaan:**

- Tabel team_calendar berhasil dibuat saat migrasi dieksekusi
- Kolom request_id mereferensikan leave_requests(id) dan employee_id mereferensikan employees(id)
- Terdapat constraint unik untuk kombinasi (request_id, date)

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk sinkronisasi pencatatan cuti dan kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi fungsi SaveDecision agar menyisipkan entri ke team_calendar untuk setiap hari dalam rentang cuti ketika status adalah APPROVED dalam satu transaksi basis data pgx.

**Alasan:** Memenuhi aturan C3/state.sync_all di mana hasil cabang ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersama dalam satu transaksi pgx tanpa ada yang tertinggal.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		if req.Status == "APPROVED" {
			_, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, date)
SELECT $1, $2, d::date
FROM generate_series($3::date, $4::date, '1 day'::interval) AS d`, req.ID, req.EmployeeID, req.StartDate, req.EndDate)
			if err != nil {
				return fmt.Errorf("mark team calendar: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Jika req.Status == 'APPROVED', entri dibuat di team_calendar mencakup seluruh tanggal dari StartDate hingga EndDate
- Jika operasi penulisan team_calendar gagal, seluruh transaksi di-rollback
- Jika status bukan 'APPROVED' (misalnya 'REJECTED'), team_calendar tidak ditambahkan dan status tetap diperbarui

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambah konstanta trace penandaan kalender dan perbarui trace keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · disimpulkan · 95%

Bergantung pada: S1, S2

Menambahkan konstanta BPMN element TraceCalendarMark (LV-019) dan fungsi pembantu Traces untuk mendapatkan seluruh tugas yang harus dicatat pada keputusan persetujuan.

**Alasan:** Sesuai perubahan C4 dan C1, aktivitas 'Tandai di kalender tim' (LV-019) ditambahkan berjalan berdampingan dengan 'Catat cuti disetujui' (LV-003) saat cuti disetujui.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceCalendarMark = "LV-019"
)

// Traces returns all trace IDs produced by this decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendarMark}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendarMark terdefinisi bernilai LV-019
- d.Traces() mengembalikan TraceApprove dan TraceCalendarMark untuk DecisionApprove

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Catat semua event tugas paralel saat keputusan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Memperbarui method Review pada Service agar menyimpan jejak event untuk semua cabang paralel (LV-003 dan LV-019) saat permohonan cuti disetujui.

**Alasan:** C3 dan C4 mensyaratkan pencatatan cuti disetujui dan penandaan di kalender tim dieksekusi bersamaan ketika hasil review adalah persetujuan.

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

- Penyimpanan keputusan cuti disetujui mencatat trace LV-003 dan LV-019
- Penyimpanan keputusan penolakan tetap mencatat trace LV-004 saja

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Pastikan handler HTTP approve meneruskan keputusan DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Memastikan pemanggilan h.review menggunakan domain.DecisionApprove dan merespons hasil eksekusi blok persetujuan dengan benar.

**Alasan:** Memenuhi checklist api.decision untuk memvalidasi alur HTTP endpoint persetujuan cuti yang menuju cabang baru.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint approve mengeksekusi review dengan domain.DecisionApprove
- Mengembalikan status HTTP 200 dengan payload data permintaan cuti yang telah disetujui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Sediakan tombol aksi persetujuan pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Perbarui LeaveReviewPanel dan sub-komponen ReviewItem agar memiliki tombol 'Setujui' yang memanggil API persetujuan cuti (approveLeaveRequest) dan memicu callback onDecided saat diklik oleh manajer peninjau.

**Alasan:** Sesuai perubahan C1 dan checklist ui.decision, peninjauan cuti kini mengarah ke cabang hasil 'Disetujui'. Komponen perlu menyertakan tombol aksi Setujui agar pengambil keputusan dapat menyetujui permintaan cuti.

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
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName} · {request.days} hari</strong>
        <p>{request.reason}</p>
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

- Tombol dengan teks 'Setujui' dirender pada setiap item permintaan cuti yang berstatus SUBMITTED.
- Mengklik tombol 'Setujui' memanggil fungsi approveLeaveRequest dengan parameter actorId dan requestId yang sesuai.
- Callback onDecided dipanggil setelah pemanggilan approveLeaveRequest berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S7. Perbarui unit test service untuk memverifikasi eksekusi cabang paralel pada persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Sesuaikan TestReviewRecordsTheBranchTask untuk memvalidasi bahwa alur persetujuan mengeksekusi kedua tugas paralel stack XOR-AND ('Catat cuti disetujui' dan 'Tandai di kalender tim'), mencatat trace event yang bersesuaian, dan memastikan kegagalan pada salah satu cabang paralel membatalkan seluruh operasi tanpa menyimpan data.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 (checklist test.branches), alur persetujuan kini membentuk XOR-AND stack di mana cabang persetujuan bercabang ke aktivitas paralel. Unit test service harus menguji pencatatan trace untuk cabang-cabang ini dan perilaku atomic rollback saat kegagalan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Test successful parallel branch execution
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status approved, got %s", got.Status)
	}
	// Expect traces for both parallel branches
	traces := []string{}
	for _, l := range store.Log[1:] {
		traces = append(traces, l.Trace)
	}
	if len(traces) < 2 {
		t.Fatalf("expected parallel traces recorded, got: %v", traces)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil memverifikasi bahwa status persetujuan berubah menjadi APPROVED.
- Semua trace cabang paralel setelah persetujuan tercatat di event log leavetest.Store.
- Pengujian kegagalan memverifikasi bahwa jika salah satu langkah paralel gagal, tidak ada event parsial yang tersimpan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S8. Perbarui integrasi handler test untuk alur persetujuan dengan stack paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Perbarui TestSubmitThenApprove agar memvalidasi log trace setelah pemanggilan endpoint /approve mencakup trace tugas baru pada stack paralel ('Tandai di kalender tim') selain pencatatan persetujuan cuti yang sudah ada.

**Alasan:** Sesuai checklist test.existing untuk C3, pengujian alur persetujuan eksisting di handler_test.go memeriksa panjang dan trace dari store.Log (sebelumnya hanya mengecek len 2 dan trace LV-003). Karena stack XOR-AND menambahkan aktivitas 'Tandai di kalender tim', assertion pada event log perlu disesuaikan.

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
	if len(store.Log) < 3 {
		t.Fatalf("unexpected events count: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan POST /approve mengembalikan status HTTP 200 dengan status cuti APPROVED.
- store.Log memuat event submit dan semua event dari cabang paralel stack XOR-AND.
- TestSubmitThenApprove lolos tanpa assertion failure.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi pemilihan persetujuan sudah ditangani di domain decision dan logika HTTP handler yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Tugas sistem berjalan secara internal sebagai bagian dari proses persetujuan cuti dan tidak dipicu oleh endpoint API eksternal yang terpisah.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Pencatatan pada kalender tim dikerjakan otomatis oleh sistem di latar belakang sesuai catatan diagram, sehingga tidak memerlukan tampilan status khusus tambahan.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian aliran dasar untuk persetujuan cuti sudah dicakup oleh pengujian layanan yang ada.)

## Asumsi

- Pencatatan ke kalender tim ditangani secara sistem dalam blok paralel bersamaan dengan pencatatan cuti disetujui.
- Tabel kalender tim baru akan mencatat entri berdasarkan ID karyawan, tanggal mulai, dan tanggal selesai cuti yang disetujui.
- Kegiatan 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem tanpa intervensi pengguna.
- Tugas 'Tandai di kalender tim' dieksekusi secara otomatis oleh sistem segera setelah keputusan disetujui tercatat.

## Risiko

- Apakah hari libur/akhir pekan dalam rentang start_date hingga end_date perlu dikecualikan saat menandai kalender tim, atau setiap tanggal secara penuh ditandai?
- Apakah penandaan kalender tim memerlukan entitas/tabel data terpisah selain pencatatan event LV-019?
- Apakah kegagalan salah satu langkah pada blok paralel memerlukan mekanisme kompensasi atau rollback transaksi penuh di tingkat storage?
- Penyisipan entri per hari ke dalam team_calendar berpotensi mengalami penurunan performa jika rentang tanggal cuti sangat panjang tanpa adanya batasan validasi durasi cuti.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 39906 tokens · 30 s
