# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:11 UTC

## Ringkasan

Rencana perubahan mencakup penyesuaian alur persetujuan cuti (hasil 'Disetujui'), penataan ulang pencatatan cuti yang disetujui, serta penambahan otomatisasi sistem untuk menandai jadwal di kalender tim. Implementasi melibatkan penambahan migrasi tabel kalender baru, metode penyimpanan, pembaruan domain dan service review, serta penyesuaian unit test pengujian cabang keputusan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist 'C3 test.flow' dikesampingkan dengan alasan alur sudah tercakup, padahal penambahan tugas sistem baru 'Tandai di kalender tim' memerlukan pengujian integrasi alur kerja baru untuk memastikan persistensi entri kalender dipanggil dengan benar saat cuti disetujui.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Tests |
|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | S6 |
| Catat cuti disetujui · `MOVE_TASK` | - | S5 | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2 | S3, S5 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung penandaan kalender tim dari cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan tabel atau relasi event/kalender untuk menyimpan data penandaan cuti karyawan yang telah disetujui (status APPROVED) agar kalender tim dapat menampilkan jadwal cuti semua karyawan per tanggal sesuai catatan diagram C3.

**Alasan:** Sesuai aktivitas C3 'Tandai di kalender tim', sistem memerlukan penyimpanan status/data kalender bagi cuti yang berstatus 'APPROVED' per rentang tanggal karyawan.

```sql
CREATE TABLE team_calendar_entries (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees(id),
    date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar_entries(date);
```

**Kriteria penerimaan:**

- Tabel team_calendar_entries terbuat setelah migrasi dijalankan.
- Setiap entri mereferensikan request_id valid dan employee_id yang valid.
- Indeks pada kolom date tersedia untuk pencarian kalender tim secara efisien.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk tabel kalender tim

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · disimpulkan · 95%

Menghapus tabel team_calendar_entries saat rollback dilakukan.

**Alasan:** Mengikuti konvensi migrasi proyek yang menyediakan pasangan up.sql dan down.sql.

```sql
DROP TABLE IF EXISTS team_calendar_entries;
```

**Kriteria penerimaan:**

- Tabel team_calendar_entries terhapus bersih saat migrasi down dieksekusi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S3. Tambahkan method persistensi penandaan kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method pada Store untuk memasukkan entri kalender tim untuk permintaan cuti yang telah berpindah ke status APPROVED untuk seluruh tanggal dalam rentang start_date hingga end_date.

**Alasan:** Mengimplementasikan penandaan cuti di kalender tim pada lapisan database setelah status cuti disetujui (APPROVED), memenuhi checklist transisi status C3.

```go
func (s Store) MarkTeamCalendar(ctx context.Context, req domain.LeaveRequest) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, employee_id, date)
SELECT $1, $2, d::date
FROM generate_series($3::date, $4::date, '1 day'::interval) d
ON CONFLICT (request_id, date) DO NOTHING`,
			req.ID, req.EmployeeID, req.StartDate, req.EndDate)
		if err != nil {
			return fmt.Errorf("mark team calendar: %w", err)
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Method MarkTeamCalendar memasukkan setiap tanggal dari rentang cuti ke tabel team_calendar_entries.
- Tidak terjadi error duplikasi bila method dipanggil lebih dari sekali untuk request_id yang sama (idempoten).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Perbarui logika keputusan peninjauan untuk hasil persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sesuaikan implementasi fungsi `Decide` di package domain untuk memastikan transisi status ke `StatusApproved` saat `DecisionApprove` dipilih oleh manajer, mempertahankan validasi status pending dan pencatatan reviewer serta waktu persetujuan.

**Alasan:** Sesuai perubahan C1 dan keputusan analis, cabang persetujuan pada 'Tinjau permintaan cuti' harus memvalidasi kondisi dan menetapkan status permintaan menjadi disetujui.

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

- Fungsi Decide menghasilkan status StatusApproved ketika decision adalah DecisionApprove dan reviewer adalah RoleManager
- Fungsi Decide mengembalikan error jika reviewer bukan manager atau me-review pengajuannya sendiri

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Otomatisasi penandaan kalender tim dan penyesuaian alur persetujuan cuti

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui method `Review` pada `Service` untuk mengeksekusi otomatisasi tugas sistem 'Tandai di kalender tim' (LV-019/C3) dan memastikan alur 'Catat cuti disetujui' (C2) berjalan sesuai urutan saat keputusan persetujuan disetujui (`DecisionApprove`).

**Alasan:** Menjawab kebutuhan usecase.automation dan perubahan C2/C3 di mana sistem secara otomatis menandai di kalender tim untuk cuti yang disetujui sebagai bagian dari orkestrasi di layer application service.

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
		if err := s.Store.MarkTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, method Review memanggil otomatisasi penandaan kalender tim
- Ketika keputusan adalah DecisionReject, kalender tim tidak ditandai
- Keputusan cuti berhasil disimpan sebelum atau selaras dengan alur pencatatan kalender tim

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

### Tests

#### S6. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan cabang keputusan persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Perbarui dan pastikan fungsi pengujian TestReviewRecordsTheBranchTask menjalankan pengujian cabang persetujuan (DecisionApprove) yang menghasilkan status StatusApproved serta event trace yang sesuai (domain.TraceApprove) pada store mock.

**Alasan:** Sesuai keputusan analis pada C1 dan checklist test.branches, pengujian unit pada service_test.go harus memastikan cabang persetujuan (Disetujui) tercatat dan mengembalikan status yang benar beserta trace auditnya.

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

- Pengujian TestReviewRecordsTheBranchTask lolos dan mengevaluasi kasus branch domain.DecisionApprove dan domain.DecisionReject
- Trace audit store.Log mencatat domain.TraceApprove saat permohonan disetujui
- Hasil status permintaan cuti terverifikasi menjadi domain.StatusApproved saat disetujui

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Status dan aturan alur data sudah dicakup oleh domain logic dan migrasi database yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti untuk tombol setujui sudah tersedia dan tidak memerlukan opsi tambahan di luar tombol persetujuan yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada dan tidak memerlukan perubahan nilai yang diizinkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Penandaan kalender dipicu secara internal oleh sistem sebagai bagian dari alur persetujuan permintaan cuti yang sudah ada, bukan melalui endpoint API baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Catatan diagram menyatakan kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan, yang merupakan bagian dari fitur tampilan kalender atau daftar yang sudah ada.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian aliran untuk pencatatan dan persetujuan sudah tercakup secara menyeluruh dalam pengujian service dan handler yang ada.)

## Asumsi

- Keputusan setujui pada tugas peninjauan menggunakan aksi dan nilai keputusan yang sudah didukung pada level API dan domain.
- Tugas 'Tandai di kalender tim' (LV-019) dijalankan secara otomatis di dalam backend ketika sebuah permintaan cuti disetujui, tanpa memerlukan perubahan pada antarmuka pengguna atau endpoint API baru.

## Risiko

- Apakah penandaan di kalender tim (C3) memerlukan penyimpanan riwayat terpisah atau cukup mengandalkan query langsung ke permintaan cuti berstatus APPROVED per rentang tanggal?
- Apakah transisi dan penandaan 'Tandai di kalender tim' dilakukan secara asinkron melalui event handler atau sinkron langsung saat transisi status menjadi APPROVED?
- Apakah kegagalan saat menandai kalender tim harus membatalkan seluruh transaksi persetujuan cuti (rollback) atau ditangani secara asynchronous/idempotent?
- Kegagalan penulisan pada tabel team_calendar_entries saat proses review dapat menyebabkan inkonsistensi jika tidak dibungkus dalam transaksi database yang sama dengan pencatatan cuti disetujui.

## Temuan reviewer lain

- **medium** (S5): Langkah S5 menggabungkan logika alur C2 ('Catat cuti disetujui') dan C3 ('Tandai di kalender tim') di dalam service `Review`, namun tidak menjelaskan detail penanganan transaksi atomik jika persistensi kalender tim gagal.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.MarkTeamCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 31894 tokens · 87 s
