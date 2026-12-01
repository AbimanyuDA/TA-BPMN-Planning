# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:25 UTC

## Ringkasan

Rencana ini mengimplementasikan penambahan cabang persetujuan cuti dan aktivitas otomatis penandaan kalender tim melalui migrasi indeks database, penyesuaian domain trace, logika usecase pada service Review, serta pembaruan unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah aktivitas 'Tandai di kalender tim' memerlukan tabel database terpisah atau cukup dicatat melalui event log?
- **Perlu dikonfirmasi**: Bagaimana struktur data dan penyimpanan untuk kalender tim yang menampilkan cuti per tanggal untuk semua karyawan?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung kalender tim dan event transisi cuti disetujui

**CREATE** `backend/migrations/000003_team_calendar_and_status.up.sql` · disimpulkan · 95%

Menambahkan indeks query untuk memfasilitasi pencarian cuti APPROVED per rentang tanggal untuk semua karyawan pada kalender tim, serta memastikan transisi status dokumen tetap konsisten.

**Alasan:** Sesuai aktivitas C3 'Tandai di kalender tim', sistem perlu menampilkan data cuti disetujui per tanggal untuk seluruh karyawan. Karena status dokumen tetap APPROVED, indeks pada status dan rentang tanggal (start_date, end_date) dibutuhkan untuk efisiensi kalender tim.

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_and_status.up.sql dapat dijalankan tanpa error.
- Query pencarian permintaan cuti APPROVED per tanggal kalender menggunakan indeks idx_leave_requests_calendar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Tambahkan method query kalender tim berdasarkan status APPROVED dan rentang tanggal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method untuk mengambil daftar cuti yang berstatus APPROVED dalam rentang tanggal tertentu untuk ditampilkan pada kalender tim.

**Alasan:** Mendukung kebutuhan 'Tandai di kalender tim' yang menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

```go
func (s Store) ApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+` WHERE r.status = 'APPROVED' AND r.end_date >= $1 AND r.start_date <= $2 ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var reqs []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, err
		}
		reqs = append(reqs, req)
	}
	return reqs, rows.Err()
}
```

**Kriteria penerimaan:**

- ApprovedInDateRange mengembalikan semua permintaan cuti dengan status APPROVED yang bertransisi ke dalam kalender tim pada rentang waktu yang diberikan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta trace BPMN LV-019 untuk aktivitas menandai kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui file backend/internal/leave/domain/leave_request.go dengan menambahkan konstanta TraceMarkCalendar = "LV-019" yang merepresentasikan aktivitas otomatis 'Tandai di kalender tim'.

**Alasan:** Perubahan BPMN C3 memperkenalkan aktivitas 'Tandai di kalender tim' dengan elemen ID LV-019 yang perlu dicatat dalam trace event saat cuti disetujui.

```go
// BPMN element ids written to leave_events, so every stored change points back
// to the task that made it.
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar didefinisikan dengan nilai LV-019
- Kode domain terkompilasi tanpa kesalahan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Eksekusi otomatis penandaan kalender tim saat persetujuan cuti pada application service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1, S2

Modifikasi method Review pada backend/internal/leave/application/service.go agar saat keputusan adalah domain.DecisionApprove, sistem secara otomatis mengeksekusi penandaan kalender tim (usecase automation) dan mencatat trace event TraceMarkCalendar ke store.

**Alasan:** Aktivitas C3 'Tandai di kalender tim' bersifat otomatis (sistem) dan dipicu langsung setelah persetujuan cuti (C1, C2) tanpa intervensi manual tambahan.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceMarkCalendar, s.Now()); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Method Review menyimpan keputusan cuti melalui Store.SaveDecision
- Jika decision bernilai DecisionApprove, handler mengeksekusi penandaan kalender tim dengan mencatat trace TraceMarkCalendar
- Jika decision bernilai DecisionReject, penandaan kalender tim tidak dijalankan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

### Tests

#### S5. Perbarui pengujian TestReviewRecordsTheBranchTask untuk mencatat trace percabangan Disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Sesuaikan pengujian TestReviewRecordsTheBranchTask pada service_test.go agar memvalidasi trace task dan status saat keputusan Approve dan Reject dieksekusi oleh service.

**Alasan:** Perubahan alur C1 menambahkan cabang 'Disetujui' yang mengarah ke task baru dalam BPMN. Pengujian unit layer application perlu memastikan trace task yang sesuai tersimpan dalam log riwayat event.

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

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error (`go test ./backend/internal/leave/application/...`)
- Pencatatan trace domain.TraceApprove dan domain.TraceReject terverifikasi dengan benar pada log penyimpanan mock

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Status permintaan cuti tetap menggunakan status APPROVED yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' sudah ada pada panel peninjauan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk persetujuan cuti sudah ada dan tidak memerlukan nilai keputusan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Picu untuk menandai kalender tim terjadi secara internal saat permintaan cuti disetujui melalui API review yang sudah ada.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Belum ada UI khusus kalender tim yang didefinisikan dalam lingkup perubahan ini.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian aliran otomatisasi kalender tim belum memerlukan perubahan kode uji baru karena fungsionalitas UI kalender belum diimplementasikan.)

## Asumsi

- Aktivitas otomatis 'Tandai di kalender tim' direpresentasikan melalui trace task baru yang dicatat di sisi backend bersamaan dengan pencatatan cuti disetujui.
- Penandaan pada kalender tim dilakukan secara otomatis oleh sistem saat persetujuan cuti berhasil dicatat.

## Risiko

- Apakah penandaan kalender tim (LV-005) membutuhkan pemanggilan service/kalender eksternal atau hanya penyimpanan data dan event trace terpisah?
- Perilaku error handling dan mekanisme retry saat kegagalan otomatisasi 'Tandai di kalender tim' (C3) belum dispesifikasikan di kontrak BPMN.
- Apakah penandaan di kalender tim memerlukan status dokumen baru (misal: 'CALENDAR_MARKED') atau event terpisah pada leave_events setelah transisi 'APPROVED'?
- Apakah kalender tim memerlukan integrasi eksternal ke provider kalender tertentu atau cukup tercermin melalui query status APPROVED pada database internal?
- Pastikan eksekusi otomatis penandaan kalender tim terbungkus dalam transaksi yang sama dengan persetujuan cuti agar status tetap konsisten jika terjadi kegagalan.

## Temuan reviewer lain

- **medium** (S4): Langkah S4 menangani pemindahan dan eksekusi 'Catat cuti disetujui' (C2) dan penandaan kalender (C3), namun urutan eksekusi terhadap invisible stack tasks belum dirinci secara eksplisit pada application service.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 8 calls · 29609 tokens · 38 s
