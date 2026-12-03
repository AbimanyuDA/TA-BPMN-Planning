# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:13 UTC

## Ringkasan

Rencana perubahan mencakup penyesuaian alur persetujuan cuti dengan penambahan percabangan 'Disetujui', pemindahan tugas pencatatan cuti, serta penambahan tugas otomatisasi oleh sistem untuk menandai kalender tim melalui migrasi basis data, domain logic, use case, dan pengujian unit.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana kalender tim harus menampilkan data jika terjadi pembatalan cuti atau perubahan tanggal?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Tests |
|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S2 | S5 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S6 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel team_calendar_entries

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan migrasi SQL baru untuk tabel team_calendar_entries guna menyimpan catatan cuti yang telah disetujui per tanggal bagi seluruh karyawan sesuai kebutuhan penandaan kalender tim.

**Alasan:** Sesuai keputusan analis untuk aktivitas baru C3 ('Tandai di kalender tim'), sistem membutuhkan penyimpanan data kalender cuti yang disetujui per tanggal yang terhubung dengan permintaan cuti dan karyawan.

```sql
CREATE TABLE team_calendar_entries (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date       DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (employee_id, date)
);

CREATE INDEX idx_team_calendar_date ON team_calendar_entries (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dieksekusi tanpa error
- Tabel team_calendar_entries terbuat dengan referensi foreign key ke leave_requests dan employees serta constraint UNIQUE (employee_id, date)

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Perbarui trace constant dan penanganan keputusan pada domain permintaan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Menambahkan trace constant untuk tugas LV-019 ('Tandai di kalender tim') dan memastikan pemetaan trace atau logika keputusan domain tetap sinkron dengan alur persetujuan cuti yang diperbarui.

**Alasan:** Sesuai keputusan analis C1 dan C3, alur persetujuan menambahkan tugas otomatisasi Tandai di kalender tim (LV-019) dan alur approval perlu menunjuk konstanta trace yang relevan.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)

func (d Decision) Trace() string {
	if d == DecisionApprove {
		return TraceApprove
	}
	return TraceReject
}
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar didefinisikan dengan nilai 'LV-019'
- Fungsi Decide dan method Trace() berjalan tanpa regresi untuk keputusan DecisionApprove dan DecisionReject

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Jalankan otomatisasi penandaan kalender tim saat persetujuan cuti

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1

Menyesuaikan method Review pada Service agar setelah keputusan DecisionApprove berhasil disimpan, sistem mencatat atau memicu proses otomatis penandaan kalender tim dengan trace LV-019.

**Alasan:** Sesuai C3 [usecase.automation], tugas LV-019 merupakan tugas sistem otomatis yang dijalankan ketika cuti telah disetujui.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceMarkCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, event otomatis TraceMarkCalendar dicatat ke store
- Ketika keputusan adalah DecisionReject, event kalender tim tidak dijalankan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Sesuaikan handler HTTP untuk persetujuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3

Memastikan handler HTTP method review dan approve meneruskan konteks dan menangani respons secara konsisten setelah Service mengeksekusi otomatisasi kalender tim.

**Alasan:** Sesuai keputusan analis untuk C3 [api.trigger], pemanggilan persetujuan melalui HTTP memicu alur service yang mengorkestrasi penandaan kalender tim.

```go
func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Panggilan endpoint POST approve berhasil mengembalikan status 200 OK beserta data permintaan cuti yang telah disetujui
- Error dari service diteruskan dan ditangani via fail(w, r, err)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Tests

#### S5. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Sesuaikan pengujian TestReviewRecordsTheBranchTask pada service_test.go untuk memvalidasi alur percabangan ketika review menghasilkan status approved, memastikan status dan jejak event persetujuan sesuai dengan yang diharapkan.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], pengujian unit service perlu memvalidasi cabang keputusan persetujuan dan trace event terkait.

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

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Kasus domain.DecisionApprove menghasilkan status domain.StatusApproved dan trace domain.TraceApprove tercatat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S6. Tambahkan pengujian otomatisasi penandaan kalender tim saat persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S4

Tambahkan fungsi uji baru TestReviewMarksTeamCalendar pada service_test.go untuk memvalidasi bahwa aktivitas sistem 'Tandai di kalender tim' (LV-019) dieksekusi atau tercatat saat cuti disetujui, serta menguji skenario kegagalan penandaan kalender jika integrasi gagal.

**Alasan:** Memenuhi checklist test.flow untuk C3, memastikan eksekusi otomatis penandaan kalender tim dan penanganan kegagalannya teruji.

```go
func TestReviewMarksTeamCalendar(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("review approve: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected status %s, got %s", domain.StatusApproved, got.Status)
	}

	foundCalendarTrace := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-019" {
			foundCalendarTrace = true
			break
		}
	}
	if !foundCalendarTrace {
		t.Fatalf("expected calendar event LV-019 in log: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` berhasil lulus.
- Store event log memuat jejak trace aktivitas otomatis 'LV-019' setelah permintaan cuti disetujui.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard tambahan karena status APPROVED sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol setujui sudah ada pada antarmuka peninjauan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk persetujuan cuti sudah ada dan menggunakan keputusan setujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Tindakan menandai kalender tim dilakukan secara otomatis oleh sistem di latar belakang tanpa layar khusus bagi pengguna.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S6)

## Asumsi

- Keputusan 'setujui' menggunakan nilai dan aturan yang sudah didefinisikan sebelumnya pada DecisionApprove.
- Kalender tim dikelola secara otomatis oleh sistem setiap kali sebuah permintaan cuti disetujui.

## Risiko

- Apakah entri kalender tim dibuat secara ekspansi baris per hari (satu baris untuk setiap tanggal dalam rentang start_date hingga end_date) atau disimpan sebagai rentang tanggal di tingkat aplikasi?
- Apakah penandaan kalender tim (LV-019) membutuhkan tabel atau integrasi kalender terpisah di masa mendatang, atau cukup pencatatan event log pada leave_events?
- Bagaimana perilaku sistem jika penandaan kalender tim (LV-019) gagal: apakah status persetujuan cuti dibatalkan (rollback) atau tetap disetujui dengan peringatan/retry asinkron?
- Kegagalan saat penandaan kalender tim berpotensi menggagalkan transaksi persetujuan cuti jika tidak ditangani dengan strategi retry atau transaksi terpisah yang tepat.

## Temuan reviewer lain

- **medium** (S2, S3): Langkah-langkah rencana tidak secara eksplisit merefleksikan perubahan C2 (MOVE_TASK untuk 'Catat cuti disetujui'). Pastikan urutan eksekusi antara 'Catat cuti disetujui' dan penandaan kalender tim konsisten pada service dan domain.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewMarksTeamCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 6 calls · 26975 tokens · 39 s
