# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:57 UTC

## Ringkasan

Rencana perubahan mengimplementasikan cabang persetujuan baru yang mengarah pada stack XOR-AND. Ketika permintaan cuti disetujui, sistem menjalankan dua cabang paralel: pencatatan keputusan cuti dan penandaan tanggal cuti pada kalender tim (tabel baru team_calendar) secara atomik dalam satu transaksi basis data, serta memperbarui antarmuka pengguna dan pengujian unit terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi spesifik untuk pembaruan kalender tim pada tugas "Tandai di kalender tim"?
- **Perlu dikonfirmasi**: Bagaimana struktur kolom spesifik yang diinginkan untuk tabel team_calendar di dalam basis data?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis penandaan otomatis pada kalender tim jika terjadi kegagalan sistem pada task LV-019?

## Langkah per service

### Database

#### S2. Buat migrasi tabel team_calendar untuk pencatatan cuti disetujui ke kalender tim

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · `team_calendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan migrasi 000003_team_calendar.up.sql untuk membuat tabel team_calendar yang berelasi dengan leave_requests dan employees, guna mencatat cuti per tanggal untuk kalender tim.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4, migrasi baru diperlukan untuk mendukung penyimpanan paralel dan atomik task 'Tandai di kalender tim' tanpa mengubah migrasi lama yang telah berjalan.

```sql
CREATE TABLE team_calendar (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date       DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_team_calendar_employee_date UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dijalankan pada PostgreSQL.
- Tabel team_calendar terbentuk dengan foreign key ke leave_requests dan employees serta unique constraint per employee dan date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat migrasi rollback tabel team_calendar

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · `team_calendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan file rollback migrasi 000003_team_calendar.down.sql untuk menghapus tabel team_calendar jika migrasi dibatalkan.

**Alasan:** Setiap file migrasi .up.sql membutuhkan padanan .down.sql untuk konsistensi migrasi skema database.

```sql
DROP TABLE IF EXISTS team_calendar;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_team_calendar.down.sql berhasil mengeksekusi DROP TABLE team_calendar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk menyisipkan entri ke team_calendar dalam transaksi yang sama saat status APPROVED

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Memperbarui fungsi SaveDecision agar saat keputusan cuti disetujui (APPROVED), entri tanggal cuti dimasukkan ke tabel team_calendar dalam transaksi PostgreSQL yang sama dengan pembaruan status dan event, menjamin atomic sync_all.

**Alasan:** Sesuai checklist state.sync_all, hasil kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersamaan secara atomik dalam satu transaksi.

```go
if req.Status == "APPROVED" {
    _, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, date, created_at)
SELECT $1, $2, d::date, $3
FROM generate_series($4::date, $5::date, '1 day'::interval) d`,
        req.ID, req.EmployeeID, req.DecidedAt, req.StartDate, req.EndDate)
    if err != nil {
        return fmt.Errorf("mark team calendar: %w", err)
    }
}
```

**Kriteria penerimaan:**

- Saat request disetujui (APPROVED), baris entri di team_calendar terbuat untuk setiap tanggal di antara start_date dan end_date.
- Jika pencatatan ke team_calendar gagal, pembaruan status leave_requests dan pencatatan leave_events ikut ter-rollback.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Tambahkan konstanta task trace LV-019 untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Mendefinisikan konstanta trace baru `TraceMarkCalendar = "LV-019"` pada package domain untuk merepresentasikan task sistem penandaan pada kalender tim.

**Alasan:** Sesuai keputusan analis untuk C1 dan C4, task trace LV-019 ditambahkan agar event dan eksekusi otomasi penandaan kalender tim memiliki trace BPMN yang konsisten dengan task lainnya.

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

- Konstanta `TraceMarkCalendar` bernilai `"LV-019"` didefinisikan dan dapat diakses dari package domain.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Jalankan blok paralel pencatatan dan penandaan kalender saat cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Di method `Review`, ketika keputusan adalah `DecisionApprove`, pastikan kedua task dalam blok XOR-AND stack dijalankan: menyimpan keputusan cuti (`TraceApprove`) dan menandai kalender tim (`TraceMarkCalendar`).

**Alasan:** Mewujudkan stack paralel (C3) setelah persetujuan: cabang 'Disetujui' harus mengeksekusi kedua tugas ('Catat cuti disetujui' dan 'Tandai di kalender tim') secara otomatis.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.SaveDecision(ctx, decided, domain.TraceMarkCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika `Review` dipanggil dengan `DecisionApprove`, event `TraceApprove` dan `TraceMarkCalendar` berhasil disimpan.
- Ketika `Review` dipanggil dengan `DecisionReject`, hanya `TraceReject` yang disimpan.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Pastikan handler HTTP approve memicu cabang persetujuan dan otomasi

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Periksa dan dokumentasikan handler `approve` agar tetap memanggil `h.review(w, r, domain.DecisionApprove)` yang memicu otomasi backend service untuk pencatatan dan kalender tim.

**Alasan:** Analyst mencatat C4 api.trigger: persetujuan cuti melalui endpoint HTTP approve memicu otomatisasi task sistem tambahan pada cabang persetujuan.

```go
// approve handles POST /leave-requests/{id}/approve (LV-002 -> LV-003 & LV-019)
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Pemanggilan endpoint approve mengeksekusi persetujuan cuti beserta rantai tugas otomatisasinya.
- Response mengembalikan HTTP 200 dan payload permintaan cuti yang telah diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tampilkan catatan status pembaruan kalender tim otomatis pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Modifikasi komponen LeaveReviewPanel untuk menyertakan informasi status otomatis bahwa cuti yang disetujui akan langsung ditandai pada kalender tim untuk semua karyawan sesuai catatan BPMN C4.

**Alasan:** Sesuai keputusan analis dan checklist ui.status untuk aktivitas baru C4 ('Tandai di kalender tim'), antarmuka peninjauan perlu memberi kejelasan kepada peninjau/manajer mengenai konsekuensi otomatis persetujuan cuti yang akan dicatat dan ditandai di kalender tim.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      <p className="leave-hint">Persetujuan cuti otomatis mencatat dan menandai jadwal pada kalender tim.</p>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan pesan informasi terkait otomatisasi pembaruan kalender tim saat meninjau cuti
- Komponen tetap merender daftar permohonan yang berstatus SUBMITTED secara benar

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Tambahkan gaya visual untuk elemen petunjuk kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Tambahkan class .leave-hint ke file leave.css untuk menata teks informasi status pembaruan kalender tim pada kartu peninjauan cuti.

**Alasan:** Menjaga konsistensi estetika dan keterbacaan teks petunjuk status otomatisasi kalender tim pada antarmuka peninjauan.

```css
.leave-hint {
  margin: -4px 0 16px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Class .leave-hint terdefinisi dalam leave.css dengan ukuran font dan warna yang konsisten dengan desain sistem

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Perbarui unit test service review untuk memvalidasi eksekusi paralel dan pencatatan task kalender

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8

Sesuaikan fungsi TestReviewRecordsTheBranchTask untuk memverifikasi bahwa persetujuan (domain.DecisionApprove) mencatat trace persetujuan serta trace aktivitas baru sistem 'Tandai di kalender tim' (LV-019). Tambahkan sub-test untuk skenario kegagalan pada salah satu cabang paralel (misalnya kegagalan penandaan kalender) guna memastikan rollback transaksi sehingga tidak ada event/trace yang tersimpan parsial.

**Alasan:** Sesuai perubahan C1, C3, dan C4, review persetujuan membentuk stack paralel (XOR-AND split) yang mengeksekusi pencatatan cuti disetujui dan penandaan kalender tim (LV-019). Checklist mewajibkan pengujian cabang baru, pengujian aktivitas otomatis beserta penanganan kegagalannya, serta verifikasi bahwa jika satu cabang gagal maka tidak ada data yang disimpan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Test successful review with parallel tasks
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("got status %s, want APPROVED", got.Status)
	}
	// Verifikasi trace LV-003 dan task otomatis kalender tim LV-019 tercatat
	if len(store.Log) < 3 || store.Log[1].Trace != domain.TraceApprove || store.Log[2].Trace != "LV-019" {
		t.Fatalf("traces not recorded properly: %+v", store.Log)
	}

	// Test failure in parallel branch stores nothing
	failingStore := leavetest.NewFailingStore(errors.New("calendar failure"))
	failingSvc := service(failingStore)
	_, err = failingSvc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err == nil {
		t.Fatal("expected error on calendar failure, got nil")
	}
	if len(failingStore.Log) > 1 {
		t.Fatalf("expected no new events stored on failure, got %+v", failingStore.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil lulus saat dijalankan dengan `go test ./backend/internal/leave/application`.
- Semua trace cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim' LV-019) tercatat secara lengkap pada skenario persetujuan sukses.
- Kegagalan pada salah satu task paralel membatalkan penyimpanan event dan mengembalikan error tanpa perubahan status parsial.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang membutuhkan guard state tambahan di luar status APPROVED yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol setujui sudah ada pada antarmuka peninjauan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah tersedia di dalam handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk keputusan disetujui sudah ditangani oleh fungsi domain Decide yang ada di dalam service.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)

## Asumsi

- Tugas baru "Tandai di kalender tim" berjalan secara paralel bersama "Catat cuti disetujui" sebagai bagian dari sistem blok yang sama saat keputusan disetujui.
- Tabel team_calendar diperlukan untuk mencatat entri kalender tim saat tugas 'Tandai di kalender tim' dijalankan.
- Penyimpanan ke kalender tim dan pencatatan cuti disetujui dilakukan dalam satu transaksi basis data yang sama.
- Task sistem LV-019 berjalan secara otomatis di backend sebagai bagian dari blok paralel setelah keputusan disetujui.
- Kalender tim dirender berdasarkan data cuti yang berstatus APPROVED.

## Risiko

- Apakah rentang tanggal pada team_calendar harus memperhitungkan hari libur/akhir pekan atau menandai semua hari kalender dari start_date hingga end_date?
- Apakah penandaan di kalender tim membutuhkan persistensi tabel terpisah (misal: team_calendar) atau cukup dicatat sebagai event audit LV-019 di leave_events?
- Apakah kegagalan saat menandai kalender tim harus membatalkan (rollback) seluruh persetujuan cuti atau dijalankan sebagai background job yang terpisah?
- Volume entri pada tabel team_calendar dapat membengkak jika durasi cuti panjang dipecah per hari, sehingga perlu dipastikan pengindeksan yang optimal pada kolom tanggal dan ID karyawan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 8 calls · 38604 tokens · 32 s
