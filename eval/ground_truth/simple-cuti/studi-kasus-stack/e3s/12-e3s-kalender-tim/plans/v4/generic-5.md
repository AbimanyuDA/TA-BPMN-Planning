# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:04 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti untuk mencakup cabang keputusan 'Disetujui', pemindahan tugas pencatatan, dan penambahan tugas otomatis sistem 'Tandai di kalender tim'. Perubahan mencakup penyesuaian domain logic, penambahan konstanta trace BPMN baru, eksekusi otomatis pada usecase service, serta pembaruan unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tabel penyimpanan terpisah di basis data atau cukup menampilkan data dari tabel leave_requests dengan status APPROVED?

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Tests |
|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S2 | S5 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S3, S4 | S5 |

## Langkah per lapisan

### Backend

#### S1. Tambahkan method persistensi pencatatan event kalender tim pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method RecordCalendarSync pada PostgreSQL Store untuk mencatat trace aktivitas sistem penandaan kalender tim ke tabel leave_events tanpa mengubah state status dokumen leave_request yang sudah disetujui (APPROVED).

**Alasan:** Sesuai keputusan arsitektur dan catatan BPMN C3, tugas otomatis penandaan kalender tim adalah aktivitas pasca-persetujuan (status dokumen tetap 'APPROVED') yang mencatat audit log/trace event tanpa memperkenalkan status transisi baru pada leave_requests.

```go
func (s Store) RecordCalendarSync(ctx context.Context, reqID string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_events (request_id, actor_id, trace, status, created_at)
VALUES ($1::uuid, $2, $3, 'APPROVED', NOW())`,
			reqID, actorID, trace)
		if err != nil {
			return fmt.Errorf("record calendar sync event: %w", err)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- RecordCalendarSync berhasil menyisipkan baris baru ke leave_events dengan trace aktivitas kalender dan status APPROVED
- Status dokumen leave_requests tidak termutasi atau berubah dari APPROVED saat sinkronisasi kalender dicatat

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Perbarui logika peninjauan untuk cabang keputusan Disetujui

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Sesuaikan implementasi domain.Decide untuk memastikan penanganan status persetujuan sesuai perubahan alur BPMN, tetap memvalidasi prasyarat (bukan self-review, role manager, status submitted) dan mengembalikan request dengan status StatusApproved.

**Alasan:** Sesuai keputusan analis untuk C1 [usecase.branch], domain.Decide menangani transisi untuk cabang 'Disetujui'. Berdasarkan E11 dan E17, verifikasi bahwa penanganan DecisionApprove menetapkan status ke StatusApproved dan mengisi metadata peninjau.

```go
func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Panggilan Decide dengan DecisionApprove mengubah status LeaveRequest menjadi StatusApproved
- Peninjau bukan manager atau peninjau yang me-review permohonan sendiri mengembalikan error sesuai kontrak
- Field ReviewerID dan DecidedAt terisi dengan data peninjau dan waktu sekarang

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Tambahkan konstanta trace BPMN untuk penandaan di kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Definisikan trace konstanta baru TraceCalendar ('LV-019') untuk menandai tugas otomatis 'Tandai di kalender tim' pada tabel jejak audit / riwayat permohonan cuti.

**Alasan:** E17 dan E25 mendefinisikan trace konstanta BPMN agar setiap perubahan merujuk ke elemen tugas yang menjalankannya. C3 menambahkan tugas sistem 'Tandai di kalender tim' (LV-019).

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019' di domain package

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Otomasi tugas 'Tandai di kalender tim' setelah permohonan cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Di method Service.Review, tambahkan pencatatan otomatis event atau pemrosesan kalender tim (TraceCalendar LV-019) ketika keputusan adalah DecisionApprove setelah persetujuan berhasil disimpan.

**Alasan:** Sesuai keputusan analis pada C3 [usecase.automation], tugas LV-019 dijalankan secara otomatis oleh sistem langsung setelah persetujuan cuti berhasil di usecase.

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

- Ketika keputusan Review adalah DecisionApprove, proses mencatat trace LV-019 (TraceCalendar)
- Ketika keputusan Review adalah DecisionReject, trace LV-019 tidak dieksekusi
- Service.Review mengembalikan domain.LeaveRequest yang disetujui dan error nil jika kedua operasi berhasil

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

### Tests

#### S5. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi trace branching dan penambahan task tandai di kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3, S4

Perbarui unit test TestReviewRecordsTheBranchTask pada service_test.go agar menguji bahwa saat keputusan peninjauan adalah Approve (Disetujui), seluruh event log atau trace yang dihasilkan mencakup aktivitas pencatatan persetujuan dan aktivitas sistem 'Tandai di kalender tim' (LV-019), sesuai alur baru.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 serta evidence E10, pencatatan branch keputusan persetujuan dan eksekusi task LV-019 perlu diverifikasi di level service test saat review disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi log event untuk trace cabang keputusan Disetujui (C1) dan task LV-019 (C3)
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("approve: unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want %s, got %s", domain.StatusApproved, got.Status)
	}
	hasCalendarTrace := false
	for _, ev := range store.Log {
		if ev.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected trace LV-019 in store.Log, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus saat dijalankan dengan `go test ./backend/internal/leave/application`
- Log event pada store memverifikasi adanya trace LV-019 ketika permohonan cuti disetujui

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Status dan transisi yang ada sudah menangani alur persetujuan tanpa memerlukan guard tambahan pada state.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk tombol setujui sudah tersedia di komponen peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada dan tidak memerlukan perubahan pada nilai yang diizinkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem (service task) langsung setelah persetujuan berhasil di lapisan usecase, bukan dipicu oleh panggilan HTTP eksternal baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Catatan pada diagram menyebutkan kalender tim menampilkan cuti yang sudah disetujui, namun layar antarmuka kalender belum didefinisikan dalam lingkup perubahan ini.)
- `ACTIVITY_ADDED:LV-019` `api.read`: tidak berlaku (Tidak ada endpoint baca baru yang diperlukan karena kalender tim membaca data dari daftar cuti yang sudah disetujui yang sudah didukung.)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Karena tugas ini sepenuhnya otomatis oleh sistem pada sisi backend, frontend tidak memerlukan klien API baru.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Tidak ada komponen antarmuka pengguna baru yang diubah atau ditambahkan pada layar peninjauan cuti terkait tugas sistem ini.)

## Asumsi

- Keputusan 'setujui' menggunakan endpoint dan fungsi keputusan peninjauan yang sudah ada di backend.
- Tugas otomatis 'Tandai di kalender tim' dijalankan di dalam layanan backend sebagai bagian dari alur persetujuan cuti.
- Pencatatan event untuk tugas baru dapat menggunakan fungsi trace atau pencatatan log event yang sudah ada di domain.

## Risiko

- Apakah tugas 'Tandai di kalender tim' (LV-019) memerlukan entitas kalender eksternal atau hanya sekadar event trace pada penyimpanan cuti saat ini?
- Apakah penandaan kalender tim memerlukan tabel proyeksi khusus (misal team_calendar_events) untuk query rentang tanggal kalender, ataukah cukup memanfaatkan query langsung terhadap tabel leave_requests bertatus APPROVED?
- Kegagalan saat sinkronisasi kalender tim di service review perlu ditangani secara idempotent agar tidak membatalkan atau menduplikasi persetujuan cuti jika terjadi retry.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::RecordCalendarSync`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 30503 tokens · 41 s
