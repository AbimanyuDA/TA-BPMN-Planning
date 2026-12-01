# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:58 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang persetujuan baru pada proses peninjauan cuti beserta tugas otomatisasi sistem untuk menandai cuti di kalender tim. Langkah-langkah mencakup penambahan migrasi indeks database, pembaruan metode store, penambahan trace identifier domain, eksekusi otomasi pada use case service review, serta pembaruan unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah kegagalan saat menandai kalender tim harus menggagalkan seluruh proses persetujuan cuti atau dicatat sebagai log error terpisah?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung pencatatan kalender tim untuk cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan tabel atau indeks pendukung kalender tim untuk pencarian cuti berstatus 'APPROVED' per rentang tanggal (start_date, end_date), guna memfasilitasi penandaan dan visualisasi kalender tim.

**Alasan:** Perubahan C3 menambahkan aktivitas sistem 'Tandai di kalender tim' dengan catatan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'. Indeks pada tabel leave_requests yang mencakup status APPROVED dan rentang tanggal diperlukan untuk performa query kalender.

```sql
CREATE INDEX idx_leave_requests_approved_calendar
ON leave_requests (start_date, end_date)
WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dieksekusi tanpa error.
- Indeks idx_leave_requests_approved_calendar terbentuk pada tabel leave_requests untuk baris berstatus 'APPROVED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk indeks kalender tim

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · disimpulkan · 95%

Menghapus indeks idx_leave_requests_approved_calendar jika migrasi di-rollback.

**Alasan:** Mengikuti konvensi migrasi proyek di mana setiap up.sql memiliki down.sql.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_calendar;
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.down.sql dapat dieksekusi dan menghapus indeks idx_leave_requests_approved_calendar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method query cuti disetujui untuk kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method pada Store untuk mengambil daftar cuti berstatus 'APPROVED' dalam rentang tanggal tertentu untuk ditampilkan pada kalender tim.

**Alasan:** Catatan C3 mensyaratkan kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan. Diperlukan query database yang efisien pada Store adapter.

```go
func (s Store) ApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
		ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("approved in range: %w", err)
	}
	defer rows.Close()

	var items []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, fmt.Errorf("scan leave request: %w", err)
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

**Kriteria penerimaan:**

- Store memiliki method ApprovedInDateRange.
- Query mengembalikan hanya cuti dengan status 'APPROVED' yang bersinggungan dengan rentang tanggal yang diminta.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Tambahkan konstanta TraceCalendar dan perbarui konstanta trace BPMN

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan trace identifier untuk aktivitas otomatisasi 'Tandai di kalender tim' (LV-019) dan mendokumentasikan peran trace baru dalam siklus persetujuan cuti.

**Alasan:** Diagram BPMN menambahkan task 'Tandai di kalender tim' (LV-019) pada alur cuti yang disetujui. Sesuai konvensi trace elemen BPMN di domain, setiap task yang mencatat perubahan harus memiliki konstanta trace tersendiri.

```go
// BPMN element ids written to leave_events, so every stored change points back
// to the task that made it.
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019'.
- Paket domain dapat di-compile tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Jalankan otomatisasi penandaan kalender tim saat permohonan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 90%

Bergantung pada: S1, S2, S3

Modifikasi metode Service.Review agar mencatat event otomatisasi task 'Tandai di kalender tim' (LV-019) ke store ketika keputusan persetujuan (DecisionApprove) diambil.

**Alasan:** Task C3 'Tandai di kalender tim' adalah aktivitas sistem otomatis yang harus dijalankan saat alur persetujuan cuti disetujui.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.LogEvent(ctx, decided.ID, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika decision adalah DecisionApprove, task TraceCalendar (LV-019) dicatat pada riwayat event store.
- Ketika decision adalah DecisionReject, TraceCalendar tidak dipanggil.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Pastikan endpoint approve memicu alur persetujuan lengkap dengan otomasi kalender

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Memastikan handler approve meneruskan permintaan ke Service.Review yang mengeksekusi otomatisasi kalender tim, serta memastikan respon dan penanganan error tetap konsisten.

**Alasan:** Sesuai checklist api.trigger, pemanggilan endpoint persetujuan (approve) menjadi trigger utama untuk alur persetujuan cuti dan eksekusi tugas otomatisasi penandaan kalender tim.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- HTTP POST ke endpoint review approve berhasil mengembalikan status 200 OK beserta data permintaan yang telah diperbarui.
- Pemanggilan handler memicu service layer untuk mencatat persetujuan dan event kalender tim.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Tests

#### S7. Perbarui unit test TestReviewRecordsTheBranchTask untuk mencakup event flow kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui fungsi `TestReviewRecordsTheBranchTask` agar memeriksa pencatatan trace event pada cabang keputusan Disetujui (C1) dan memastikan event otomatis 'Tandai di kalender tim' (C3) tercatat dalam log trace.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3, pengujian pada service_test.go harus memverifikasi bahwa alur review disetujui menghasilkan pencatatan branch task yang benar serta mencatat aktivitas otomatis kalender tim pada event store.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove, domain.TraceCalendarMark}},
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
			t.Fatalf("%s: got status %s want %s", c.decision, got.Status, c.status)
		}
		for i, expectedTrace := range c.traces {
			if len(store.Log) <= i || store.Log[i].Trace != expectedTrace {
				t.Fatalf("%s: expected trace %s at %d, got %+v", c.decision, expectedTrace, i, store.Log)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa kegagalan (pass).
- Pengujian memverifikasi status permintaan cuti sesuai keputusan (Approved atau Rejected).
- Log event pada mock store memverifikasi pencatatan event task kalender setelah persetujuan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol setujui sudah ada dan tidak ada perubahan pada antarmuka pengguna untuk pilihan keputusan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada pada handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika penggunaan cabang sudah dicakup langsung di dalam domain layer fungsi Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Tugas 'Tandai di kalender tim' berjalan secara otomatis di sistem (Sistem lane) tanpa memerlukan tampilan status baru bagi pengguna.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S7)

## Asumsi

- Keputusan disetujui menggunakan fungsi peninjauan yang sudah ada di dalam sistem backend.
- Penandaan pada kalender tim dilakukan secara otomatis di latar belakang oleh sistem saat permintaan cuti disetujui.
- ID trace untuk tugas baru 'Tandai di kalender tim' mengikuti penomoran BPMN yaitu LV-019.

## Risiko

- Apakah tugas 'Tandai di kalender tim' memerlukan status transisi khusus (misalnya 'CALENDAR_MARKED' / 'RECORDED') atau cukup tetap berstatus 'APPROVED' dengan catatan terpisah?
- Bagaimana aturan penanganan konkurensi atau idempotensi jika 'Tandai di kalender tim' gagal dijalankan setelah keputusan persetujuan disimpan?
- Apakah tugas 'Tandai di kalender tim' membutuhkan integrasi ke sistem kalender eksternal atau hanya sekadar logging event pada sistem saat ini?
- Apakah kegagalan saat menandai kalender tim membatalkan persetujuan cuti (rollback) atau ditangani secara asinkron dengan mekanisme retry?
- Jika pencatatan kalender dan perubahan status tidak berada dalam satu transaksi atomik di service layer, kegagalan sistem dapat menyebabkan inkonsistensi data.

## Temuan reviewer lain

- **medium** (S4, S5): Perubahan C2 (MOVE_TASK: Pemindahan 'Catat cuti disetujui') tidak secara eksplisit diuraikan penanganannya di use case/service layer pada langkah implementasi (S4-S6), pastikan urutan eksekusi antara 'Catat cuti disetujui' dan 'Tandai di kalender tim' telah sesuai dengan alur BPMN yang baru.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.ApprovedCalendarEvents`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.approve`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 6 calls · 26830 tokens · 40 s
