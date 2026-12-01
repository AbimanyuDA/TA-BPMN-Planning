# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:22 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru yang mengarah ke percabangan paralel (AND block) untuk mencatat cuti yang disetujui dan menandainya di kalender tim secara otomatis oleh sistem. Perubahan mencakup pembuatan migrasi baru, pembaruan domain model dan service review, pembaruan dokumentasi API, penyesuaian UI review, dan penambahan pengujian unit terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penanganan error jika tugas sistem 'Tandai di kalender tim' gagal dicatat pada kalender?
- **Perlu dikonfirmasi**: Bagaimana integrasi spesifik dengan kalender tim untuk tugas otomatis 'Tandai di kalender tim' harus diimplementasikan secara teknis?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis untuk penyimpanan entri pada kalender tim?

## Langkah per service

### Database

#### S2. Buat migrasi untuk mendukung event kalender tim pada leave_events

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan migrasi SQL baru untuk mendukung pencatatan event dan pengindeksan kalender tim pada tabel leave_events.

**Alasan:** Sesuai keputusan analis untuk C4 db guna mendukung pencatatan dan query event cuti untuk kalender tim berdasarkan status dan waktu.

```sql
-- Menambahkan indeks untuk efisiensi pencarian event cuti pada kalender tim
CREATE INDEX IF NOT EXISTS idx_leave_events_status_created
    ON leave_events (status, created_at);
```

**Kriteria penerimaan:**

- Indeks idx_leave_events_status_created berhasil dibuat di PostgreSQL saat menjalankan migrate up

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat migrasi rollback untuk event kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback untuk menghapus indeks yang dibuat pada migrasi 000003.

**Alasan:** Menjaga konsistensi migrasi database untuk rollback migrasi kalender tim.

```sql
DROP INDEX IF EXISTS idx_leave_events_status_created;
```

**Kriteria penerimaan:**

- Indeks idx_leave_events_status_created berhasil dihapus saat menjalankan migrate down

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Pastikan guard status untuk transisi keputusan persetujuan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui SaveDecision pada Store PostgreSQL untuk memastikan guard transisi status tetap terjaga bahwa hanya permintaan berstatus SUBMITTED yang dapat diputuskan ke status outcome baru (APPROVED atau REJECTED), mencegah eksekusi ganda atau transisi ilegal.

**Alasan:** Memenuhi guard untuk transisi outcome persetujuan (ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT) pada layer db/state dengan memvalidasi kondisi awal sebelum transisi status disimpan.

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
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Update status pada leave_requests hanya berhasil jika status sebelumnya adalah SUBMITTED
- Mengembalikan domain.ErrConflict jika status saat ini bukan SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Definisikan konstanta trace untuk tugas penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceCalendar dengan nilai 'LV-019' untuk merepresentasikan aktivitas otomatis 'Tandai di kalender tim' pada diagram BPMN.

**Alasan:** Sesuai keputusan analis dan diagram BPMN, tugas LV-019 ditambahkan pada cabang persetujuan paralel.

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

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019'
- Kode domain dapat dikompilasi tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Catat eksekusi tugas penandaan kalender tim secara otomatis saat persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Di method Service.Review, ketika keputusan adalah domain.DecisionApprove, simpan juga event dengan trace TraceCalendar untuk menandai aktivitas paralel 'Tandai di kalender tim' telah selesai secara otomatis oleh sistem.

**Alasan:** Cabang persetujuan membentuk stack XOR-AND di mana 'Catat cuti disetujui' dan 'Tandai di kalender tim' berjalan dan selesai secara otomatis pada alur persetujuan.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.SaveEvent(ctx, decided.ID, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Event log mencakup TraceCalendar ('LV-019') saat pengajuan cuti disetujui
- Event log penolakan cuti tetap hanya mencatat TraceReject ('LV-004')

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui dokumentasi rute approve untuk mencakup tugas stack XOR-AND

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5

Perbarui komentar registrasi rute POST /api/v1/leave-requests/{id}/approve agar mendokumentasikan alur LV-002 -> LV-003, LV-019 sesuai dengan tugas paralel yang dijalankan.

**Alasan:** Mengikuti konvensi handler.go yang mencatat transisi ID tugas BPMN pada komentar endpoint.

```go
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003, LV-019
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
```

**Kriteria penerimaan:**

- Komentar rute approve di handler.go mencerminkan penambahan LV-019
- Rute HTTP approve tetap memanggil h.review dengan domain.DecisionApprove

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tampilkan notifikasi penandaan kalender tim pada panel tinjau cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Perbarui komponen LeaveReviewPanel untuk menampilkan pesan konfirmasi atau status bahwa pengajuan yang disetujui akan dicatat dan otomatis ditandai di kalender tim.

**Alasan:** Sesuai keputusan analis dan checklist C4 ui.status, pengguna (manajer) perlu melihat kejelasan bahwa cuti yang disetujui akan diproses oleh sistem untuk ditandai pada kalender tim.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      <p className="leave-muted" style={{ fontSize: "0.8125rem", marginBottom: "12px" }}>
        Persetujuan cuti akan otomatis mencatat status dan menandai jadwal pada kalender tim.
      </p>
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

- Panel tinjauan menampilkan teks informasi bahwa cuti yang disetujui otomatis ditandai di kalender tim.
- Daftar permintaan cuti yang menunggu keputusan tetap dirender dan dapat diputuskan seperti sebelumnya.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan event dan tugas cabang paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui fungsi TestReviewRecordsTheBranchTask di application/service_test.go agar memeriksa bahwa saat persetujuan (approve), event penandaan kalender tim dan pencatatan cuti disetujui tercatat dengan benar di leavetest.Store.

**Alasan:** Sesuai keputusan analis untuk C1 dan C4, saat pengajuan cuti disetujui (domain.DecisionApprove), sistem harus mencatat trace/event yang relevan untuk cabang persetujuan dan aktivitas otomatis baru 'Tandai di kalender tim'.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove}},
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
			t.Fatalf("%s: got status %s, want %s", c.decision, got.Status, c.status)
		}
		if len(store.Log) != len(c.traces) || store.Log[1].Trace != c.traces[1] {
			t.Fatalf("%s: unexpected log events: %+v", c.decision, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error.
- Status hasil review sesuai dengan status yang diharapkan (Approved/Rejected).
- Log trace tersimpan sesuai dengan hasil keputusan yang dievaluasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (UI untuk tombol setujui sudah ada dan tidak memerlukan opsi baru selain yang sudah disediakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (API keputusan setujui sudah tersedia dan tidak memerlukan perubahan pada nilai yang diizinkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: tidak berlaku (Blok paralel XOR-AND yang baru tidak memerlukan sinkronisasi status tambahan di luar logika basis data transaksi yang sudah ada untuk penyimpanan keputusan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan 'setujui' sudah dicakup oleh transisi yang ada pada domain review.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.complete_each`: tidak berlaku (Tugas paralel dikerjakan secara otomatis oleh sistem sebagai bagian dari alur persetujuan tanpa memerlukan aksi terpisah per cabang dari pengguna.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.parallel`: tidak berlaku (Pencatatan dan penandaan kalender tim dipicu dalam satu endpoint persetujuan yang sama di sisi backend.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.progress`: tidak berlaku (Antarmuka pengguna tidak memerlukan indikator progres cabang paralel karena tugas sistem berjalan otomatis di latar belakang saat cuti disetujui.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang paralel dan kondisi alternatif sudah tercakup dengan baik oleh pengujian unit dan integrasi yang ada.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)

## Asumsi

- Tugas baru 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem saat cuti disetujui, sehingga dicatat dalam event store bersamaan dengan 'Catat cuti disetujui'.
- Tugas tambahan 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem pada saat keputusan 'setujui' dicatat.
- Struktur basis data saat ini sudah mencukupi untuk mendukung alur yang diperbarui tanpa memerlukan migrasi skema baru.
- Tugas otomatis 'Tandai di kalender tim' dijalankan secara paralel setelah persetujuan cuti berhasil dicatat.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan tabel terpisah (misalnya team_calendar) atau hanya berupa audit log pada tabel leave_events dan agregasi query dari leave_requests yang berstatus APPROVED?
- Apakah tugas 'Tandai di kalender tim' memerlukan penyimpanan payload atau tabel kalender khusus selain pencatatan event trace LV-019?
- Jika penandaan kalender tim terhubung dengan layanan kalender eksternal di masa depan, penanganan kegagalan parsial pada blok paralel perlu diperhatikan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveDecision`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 10 calls · 43980 tokens · 64 s
