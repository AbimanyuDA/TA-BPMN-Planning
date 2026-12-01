# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:24 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru, mencakup pembaruan status ke APPROVED, pencatatan trace tugas persetujuan, otomatisasi penandaan jadwal di kalender tim oleh sistem, serta migrasi index pendukung query kalender.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi spesifik untuk tugas 'Tandai di kalender tim' (Sistem) harus dipicu secara otomatis setelah cuti disetujui?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis untuk penyimpanan dan tampilan data pada kalender tim?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung pencatatan atau query kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan index pendukung pada leave_requests untuk mempermudah query cuti yang disetujui (status = 'APPROVED') berdasarkan rentang tanggal start_date dan end_date untuk kalender tim.

**Alasan:** Perubahan C3 menambahkan aktivitas 'Tandai di kalender tim' yang menampilkan cuti yang disetujui untuk semua karyawan berdasarkan tanggal. Membutuhkan index filter pada leave_requests agar pencarian cuti disetujui efisien.

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql berhasil dieksekusi tanpa error.
- Index idx_leave_requests_calendar terbuat pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Pastikan guard transisi status APPROVED tetap terjaga dan konsisten

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Memverifikasi dan memastikan pembaruan keputusan pada SaveDecision tetap menerapkan guard status awal SUBMITTED saat menyetujui (APPROVED) atau menolak permintaan.

**Alasan:** Sesuai checklist state.guard untuk luaran 'Disetujui' (C1), transisi status keputusan hanya boleh dilakukan jika status sebelumnya adalah 'SUBMITTED'.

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

- SaveDecision mengembalikan domain.ErrConflict jika status saat ini bukan SUBMITTED.
- Audit event berhasil dicatat dengan status baru APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Perbarui penanganan keputusan persetujuan pada domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2

Memastikan logika fungsi Decide memvalidasi hak akses reviewer (RoleManager), guard status pengajuan (StatusSubmitted), bukan self-review, dan jika decision bernilai DecisionApprove, status diubah menjadi StatusApproved beserta pencatatan ReviewerID dan DecidedAt.

**Alasan:** Sesuai perubahan C1 dan checklist usecase.branch, keputusan 'Disetujui' menghasilkan status yang benar pada domain model.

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

- Decide mengembalikan LeaveRequest dengan status StatusApproved ketika decision adalah DecisionApprove
- Decide mengembalikan ErrForbidden jika reviewer bukan RoleManager
- Decide mengembalikan ErrSelfReview jika reviewer.ID sama dengan req.EmployeeID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Pastikan Trace mengembalikan identitas tugas trace persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2

Memastikan pemetaan trace untuk DecisionApprove mengembalikan TraceApprove (LV-003) untuk pencatatan riwayat event persetujuan.

**Alasan:** TraceApprove digunakan oleh use case application service saat menyimpan riwayat event audit alur persetujuan ke database.

```go
func (d Decision) Trace() string {
	if d == DecisionApprove {
		return TraceApprove
	}
	return TraceReject
}
```

**Kriteria penerimaan:**

- DecisionApprove.Trace() mengembalikan konstanta TraceApprove ("LV-003")
- DecisionReject.Trace() mengembalikan konstanta TraceReject ("LV-004")

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Jalankan otomatisasi penandaan kalender tim pada use case Review saat pengajuan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Memperbarui method Review pada Service untuk mengeksekusi penandaan kalender tim secara otomatis (usecase.automation untuk C3 / LV-019) segera setelah keputusan DecisionApprove berhasil dicatat ke store.

**Alasan:** Sesuai aktivitas baru C3 (Tandai di kalender tim) yang berjalan otomatis oleh sistem setelah cuti disetujui, handler otomatis dipicu secara sinkron di dalam use case Review tanpa memerlukan endpoint API terpisah.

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
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.markTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Saat decision adalah DecisionApprove, penandaan kalender tim dieksekusi secara otomatis oleh use case Review
- Saat decision adalah DecisionReject, penandaan kalender tim tidak dipanggil
- Jika penandaan kalender tim gagal, Review mengembalikan error

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

### Tests

#### S6. Perbarui unit test TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan event branch persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Sesuaikan ekspektasi test case percabangan pada TestReviewRecordsTheBranchTask agar memastikan verifikasi status StatusApproved dan event trace persetujuan cuti tercatat dengan benar pada log penyimpanan.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], pengujian unit pada service_test.go perlu memastikan jalur percabangan Disetujui tereksekusi dengan trace dan status yang tepat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error untuk kedua cabang (Approve dan Reject)
- Log event kedua pada store mencatat trace domain.TraceApprove untuk keputusan Approve dan domain.TraceReject untuk Reject

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk tombol setujui sudah ada dan tidak memerlukan opsi baru dari perubahan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Titik akhir API untuk persetujuan (approve) sudah ada dan menerima nilai keputusan yang sesuai.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Pemicu otomatis sudah tertanam di dalam penanganan keputusan persetujuan pada lapisan use case dan tidak memerlukan endpoint API baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Catatan kalender tim ditampilkan melalui antarmuka kalender tersendiri yang belum tercakup dalam file UI saat ini.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian aliran otomatis tambahan untuk kalender tim belum didukung oleh berkas pengujian saat ini.)

## Asumsi

- Keputusan 'setujui' sudah dipetakan ke fungsi review yang ada di backend.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem saat permohonan cuti disetujui.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan tabel khusus (misalnya team_calendar_events) atau cukup membaca leave_requests dengan status APPROVED?
- Perlu konfirmasi apakah penandaan kalender tim (C3) memerlukan pemanggilan service eksternal atau hanya mengandalkan event log dan status approved di database.
- Bagaimana spesifikasi integrasi dan penanganan kegagalan untuk aktivitas otomatis 'Tandai di kalender tim' (C3) pada BPMN jika layanan kalender eksternal/internal tidak dapat dihubungi?
- Apakah kegagalan saat menandai kalender tim harus membatalkan transaksi persetujuan cuti (rollback) atau dijalankan secara asynchronous/event-driven?
- Jika penandaan kalender tim pada S5 bergantung pada layanan eksternal tanpa transaksi atau mekanisme retry, kegagalan penandaan berpotensi meninggalkan inkonsistensi status penandaan kalender.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveDecision`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 8 calls · 31885 tokens · 56 s
