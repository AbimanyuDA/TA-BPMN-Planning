# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:01 UTC

## Ringkasan

Rencana ini menambahkan tabel dan adapter migrasi untuk penandaan kalender tim (C3), serta mengintegrasikan trace event LV-019 ke dalam Service.Review dan pengujian terkait. Namun, perpindahan tugas 'Catat cuti disetujui' (C2) belum ditangani dalam langkah-langkah implementasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Perubahan C2 (MOVE_TASK: 'Catat cuti disetujui') tidak memiliki langkah penanganan maupun justifikasi checklist, sehingga alur pemindahan tugas ini belum tercakup dalam rencana implementasi.
- **Perlu dikonfirmasi**: Apakah pencatatan 'Tandai di kalender tim' memerlukan entri baru pada tabel leave_events dengan trace khusus (misal LV-019), atau cukup ditangani secara internal oleh layanan kalender?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Tests |
|---|---|---|---|
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S5 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel penandaan kalender tim untuk cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar_marks.up.sql` · disimpulkan · 95%

Menambahkan skrip migrasi baru 000003_team_calendar_marks.up.sql untuk mencatat data penandaan kalender tim bagi permintaan cuti yang berstatus APPROVED, menghubungkan request_id ke tabel leave_requests.

**Alasan:** Sesuai aktivitas baru 'Tandai di kalender tim' (C3) dengan catatan 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'. Diperlukan penyimpanan persisten untuk data kalender tersebut tanpa mengubah migrasi lama.

```sql
CREATE TABLE team_calendar_entries (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    marked_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_team_calendar_request UNIQUE (request_id)
);
CREATE INDEX idx_team_calendar_entries_request ON team_calendar_entries(request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_marks.up.sql dapat dijalankan tanpa error di PostgreSQL
- Tabel team_calendar_entries memiliki foreign key ke leave_requests(id) dan constraint unik pada request_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Tambahkan metode MarkCalendar pada PostgreSQL adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method MarkCalendar pada Store untuk menyimpan entri kalender tim ke tabel team_calendar_entries setelah leave request berstatus APPROVED.

**Alasan:** Mendukung eksekusi task otomatis sistem 'Tandai di kalender tim' pada layer database.

```go
func (s Store) MarkCalendar(ctx context.Context, requestID string, markedAt time.Time) error {
	_, err := s.Pool.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, marked_at)
VALUES ($1::uuid, $2)
ON CONFLICT (request_id) DO NOTHING`,
		requestID, markedAt)
	if err != nil {
		return fmt.Errorf("mark team calendar: %w", err)
	}
	return nil
}
```

**Kriteria penerimaan:**

- Metode MarkCalendar berhasil menyisipkan baris baru ke dalam team_calendar_entries
- Pemanggilan id yang sudah ada tidak memunculkan duplicate key error (idempotent)

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta TraceCalendar untuk otomatisasi penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2

Mendefinisikan konstanta trace `TraceCalendar = "LV-019"` di domain leave_request agar dapat dicatat saat proses penandaan di kalender tim dieksekusi secara otomatis oleh sistem.

**Alasan:** Sesuai konvensi penomoran trace pada E17, setiap service task atau event yang dieksekusi memiliki identifier trace BPMN tersendiri.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai string 'LV-019'.
- Paket backend/internal/leave/domain dapat dikompilasi tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Integrasikan otomatisasi penandaan kalender tim pada persetujuan cuti di Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Di method Review(), setelah keputusan cuti disetujui (decision == domain.DecisionApprove) disimpan via Store.SaveDecision, lakukan langkah otomatisasi penandaan kalender tim (LV-019) dengan mencatat event TraceCalendar ke event log penyimpanan atau memanggil handler kalender jika tersedia.

**Alasan:** Sesuai keputusan analis untuk C3 [usecase.automation], langkah LV-019 'Tandai di kalender tim' dijalankan otomatis oleh sistem di layer usecase saat cuti disetujui.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, trace LV-019 tercatat di penyimpanan event setelah SaveDecision.
- Ketika keputusan adalah DecisionReject, trace LV-019 tidak dieksekusi/dicatat.
- Service.Review mengembalikan data leave request yang telah disetujui.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

### Tests

#### S5. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan event LV-019 saat disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S3, S4

Sesuaikan pengujian pada TestReviewRecordsTheBranchTask di application/service_test.go agar memeriksa pencatatan trace event 'LV-019' (Tandai di kalender tim) ketika permintaan cuti disetujui (domain.DecisionApprove), serta memverifikasi log event yang dihasilkan sesuai dengan alur baru.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.flow, penambahan aktivitas otomatis 'Tandai di kalender tim' memerlukan verifikasi bahwa trace LV-019 tercatat di audit log ketika cuti disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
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
			t.Fatalf("%s: got status %s want %s", c.decision, got.Status, c.status)
		}
		if len(store.Log) != len(c.traces) {
			t.Fatalf("%s: expected %d events, got %d: %+v", c.decision, len(c.traces), len(store.Log), store.Log)
		}
		for i, trace := range c.traces {
			if store.Log[i].Trace != trace {
				t.Fatalf("%s: event[%d] got %s, want %s", c.decision, i, store.Log[i].Trace, trace)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa kegagalan (go test ./backend/internal/leave/application/...)
- Pengujian memvalidasi bahwa event LV-019 tercatat di store.Log saat keputusan domain.DecisionApprove diproses
- Pengujian memvalidasi bahwa penolakan cuti (domain.DecisionReject) tidak mencatat event LV-019

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang membutuhkan pengaman state khusus; status tetap menggunakan APPROVED yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi 'Setujui' sudah ada pada antarmuka peninjauan dan tidak memerlukan tombol baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada dan tidak ada nilai keputusan baru yang ditambahkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk keputusan 'setuju' sudah ada di domain dan service layer.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup dalam test yang ada.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Langkah LV-019 dijalankan secara otomatis oleh sistem di dalam usecase/service sebagai bagian dari proses persetujuan, bukan dipicu secara eksternal melalui endpoint API baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Kalender tim merupakan komponen sistem yang menampilkan data secara langsung berdasarkan status yang ada tanpa memerlukan status UI tambahan khusus untuk interaksi pengguna.)
- `ACTIVITY_ADDED:LV-019` `api.read`: tidak berlaku (Tidak ada endpoint baca baru yang diperlukan karena data cuti yang disetujui sudah dikembalikan melalui struktur data yang ada.)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Tugas 'Tandai di kalender tim' dikerjakan sepenuhnya oleh sistem secara otomatis, sehingga frontend klien tidak perlu memanggil fungsi API khusus untuk tugas ini.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Komponen UI peninjauan tidak mengalami perubahan interaksi tombol atau alur input pengguna terkait penandaan kalender tim.)

## Asumsi

- Perubahan C1 menambahkan jalur dan tugas sistem baru pada alur yang sudah ada, tetapi aksi UI dan API dasar untuk persetujuan cuti tidak berubah.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis di dalam backend service saat keputusan 'setujui' berhasil disimpan.
- Pencatatan event atau penandaan kalender dapat menggunakan jejak (trace) atau logika internal yang sejalan dengan pola event yang sudah ada di domain.

## Risiko

- Apakah penandaan kalender tim (LV-019) memerlukan integrasi API kalender eksternal (misal Google Calendar/Outlook) atau hanya pencatatan status dan event internal di database aplikasi?
- Apakah penandaan kalender tim perlu di-rollback/dihapus jika ada proses pembatalan cuti di masa mendatang? Belum didefinisikan dalam BPMN.
- Data penandaan kalender tim berisiko tidak tersimpan ke database jika pemanggilan method MarkCalendar terlewat saat mengeksekusi Service.Review.
- Inkonsistensi urutan eksekusi tugas persetujuan cuti akibat perpindahan tugas 'Catat cuti disetujui' (C2) yang belum diimplementasikan.

## Temuan reviewer lain

- **medium** (S2, S4): Langkah S2 mengimplementasikan method MarkCalendar pada store adapter, tetapi S4 hanya mencatat trace event TraceCalendar tanpa memanggil MarkCalendar secara eksplisit untuk menyimpan entri ke tabel baru.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.MarkCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 30399 tokens · 32 s
