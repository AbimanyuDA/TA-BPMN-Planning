# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:21 UTC

## Ringkasan

Rencana ini mengimplementasikan alur percabangan persetujuan cuti yang diikuti eksekusi paralel antara pencatatan cuti disetujui (LV-003) dan penandaan kalender tim secara otomatis oleh sistem (LV-019). Perubahan mencakup layer domain, usecase/service, adapter database, dokumentasi API, UI, serta unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penyimpanan data kalender tim diimplementasikan untuk tugas 'Tandai di kalender tim'?
- **Perlu dikonfirmasi**: Bagaimana pastinya sistem menampilkan sinkronisasi antara 'Catat cuti disetujui' dan 'Tandai di kalender tim' di sisi backend?
- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan komponen antarmuka pengguna khusus atau cukup dicatat dalam event log?

## Langkah per service

### Backend

#### S1. Perbarui pencatatan event atau simpan perubahan status persetujuan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sesuaikan method SaveDecision atau tambahkan pencatatan event LV-019 pada tabel leave_events saat permintaan cuti disetujui dan aktivitas penandaan kalender berlangsung.

**Alasan:** Sesuai keputusan analis untuk aktivitas C4 ('Tandai di kalender tim'), pencatatan riwayat event cuti di tabel leave_events perlu mendukung penelusuran status/event yang ditandai oleh sistem atau reviewer.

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

- Record pada leave_requests berhasil diperbarui menjadi status yang sesuai ('APPROVED')
- Event terkait persetujuan dan penandaan tercatat pada tabel leave_events tanpa terjadi error transaksi

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Tambahkan konstanta trace LV-019 dan method Traces pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Mendefinisikan konstanta trace TraceMarkCalendar = 'LV-019' untuk tugas sistem 'Tandai di kalender tim'. Menambahkan method Traces() pada domain.Decision yang mengembalikan daftar jejak tugas: [TraceApprove, TraceMarkCalendar] saat keputusan disetujui, dan [TraceReject] saat ditolak.

**Alasan:** Sesuai perubahan BPMN C1, C3, dan C4, tugas LV-019 berjalan paralel bersama Catat cuti disetujui (LV-003) saat permintaan disetujui.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)

// Traces returns all trace identifiers associated with this decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceMarkCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta domain.TraceMarkCalendar bernilai 'LV-019'
- Pemanggilan DecisionApprove.Traces() mengembalikan slice ["LV-003", "LV-019"]
- Pemanggilan DecisionReject.Traces() mengembalikan slice ["LV-004"]

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Eksekusi penyimpanan jejak paralel LV-019 dan LV-003 pada Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Memperbarui metode Service.Review agar memicu penyimpanan jejak untuk seluruh tugas paralel yang dikembalikan oleh decision.Traces(). Ketika cuti disetujui, panggilan API review memicu eksekusi sinkron untuk mencatat jejak LV-003 (Catat cuti disetujui) dan LV-019 (Tandai di kalender tim).

**Alasan:** Memenuhi checklist api.trigger dan koordinasi tugas paralel usecase. Review dipanggil dari endpoint approve yang secara sinkron memicu penyimpanan jejak kedua cabang paralel ke Store.

```go
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	for _, tr := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, tr); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Service.Review menyimpan jejak TraceApprove dan TraceMarkCalendar saat keputusan adalah DecisionApprove
- Service.Review hanya menyimpan TraceReject saat keputusan adalah DecisionReject
- Jika penyimpanan salah satu jejak gagal, Service.Review mengembalikan error

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S4. Perbarui dokumentasi rute endpoint approve untuk merefleksikan pemicu LV-019

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3

Memperbarui komentar rute POST /api/v1/leave-requests/{id}/approve pada method Register untuk mendokumentasikan bahwa endpoint persetujuan memicu eksekusi tugas paralel LV-003 dan tugas otomatis LV-019.

**Alasan:** Memenuhi api.trigger dan dokumentasi routing yang sejalan dengan komentar handler pada kode yang ada (LV-002 -> LV-003, LV-019).

```go
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003, LV-019
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve mendokumentasikan pemanggilan cabang paralel LV-003 dan LV-019
- Handler approve tetap memanggil h.review dengan domain.DecisionApprove

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S5. Tampilkan notifikasi status penandaan kalender tim setelah persetujuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S4

Perbarui komponen LeaveReviewPanel untuk menangani dan menampilkan feedback atau pesan status terkait penandaan otomatis pada kalender tim ketika manajer menyetujui permintaan cuti.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.status], pengguna perlu melihat kepastian atau status bahwa aktivitas sistem 'Tandai di kalender tim' telah diproses setelah cuti disetujui.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const [calendarNotice, setCalendarNotice] = useState<string | null>(null);
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);

  const handleDecided = async (decision: DecisionPayload) => {
    await onDecided(decision);
    if (decision.status === "APPROVED") {
      setCalendarNotice("Cuti disetujui dan telah ditandai di kalender tim.");
    }
  };

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {calendarNotice && (
        <div className="leave-notice leave-notice--success" role="status">
          {calendarNotice}
        </div>
      )}
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={handleDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Pesan konfirmasi bahwa kalender tim telah diperbarui muncul setelah manajer menyetujui pengajuan cuti.
- Daftar permintaan yang menunggu keputusan tetap diperbarui dengan benar sesuai data terkini.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S6. Tambahkan gaya visual untuk notifikasi status kalender

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Tambahkan kelas CSS .leave-notice dan .leave-notice--success untuk merender banner/pesan konfirmasi kalender tim dengan kontras dan tata letak yang sesuai.

**Alasan:** Mendukung penambahan elemen status di LeaveReviewPanel agar informasi otomatisasi kalender terlihat jelas oleh pengguna.

```css
.leave-notice {
  padding: 12px 16px;
  border-radius: 6px;
  font-size: 0.875rem;
  margin-bottom: 16px;
}

.leave-notice--success {
  background-color: var(--color-surface-success, #e6f4ea);
  color: var(--color-text-success, #137333);
  border: 1px solid var(--color-border-success, #ceead6);
}
```

**Kriteria penerimaan:**

- Elemen dengan class .leave-notice dan .leave-notice--success memiliki padding, margin, dan warna yang konsisten dengan tema aplikasi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S7. Perbarui pengujian TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan tugas percabangan dan kalender

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui TestReviewRecordsTheBranchTask agar memverifikasi bahwa persetujuan (domain.DecisionApprove) mencatat log jejak trace yang sesuai dengan alur percabangan dan tugas otomatis kalender (LV-019) serta tugas pencatatan cuti yang disetujui.

**Alasan:** Sesuai keputusan analis untuk C1 dan C4, pengujian TestReviewRecordsTheBranchTask perlu diperbarui untuk memastikan keputusan persetujuan mencatat percabangan paralel tugas baru serta aktivitas LV-019 (Tandai di kalender tim) di log store.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision   domain.Decision
		note       string
		status     domain.Status
		wantTraces []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, "LV-019"}},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, []string{domain.TraceReject}},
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
		for i, tr := range c.wantTraces {
			if len(store.Log) <= i+1 || store.Log[i+1].Trace != tr {
				t.Fatalf("%s: want trace %s at pos %d, got %+v", c.decision, tr, i+1, store.Log)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error saat go test dijalankan pada package backend/internal/leave/application
- Persetujuan cuti (domain.DecisionApprove) memverifikasi pencatatan trace LV-019 dan trace persetujuan di store.Log
- Penolakan cuti (domain.DecisionReject) tetap mencatat trace penolakan yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang diperkenalkan; status tetap menggunakan 'APPROVED' dan 'REJECTED'.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi 'Setujui' sudah ada di antarmuka peninjauan cuti dan tidak memerlukan opsi baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Titik akhir API untuk persetujuan (approve) sudah ada dan tidak memerlukan nilai keputusan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan pen sinkronan paralel tambahan karena status permintaan tetap menggunakan mekanisme yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan 'setujui' sudah tertangani oleh logika peninjauan yang ada di domain.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.complete_each`: tidak berlaku (Tugas paralel dikelola secara otomatis dalam satu aliran setelah persetujuan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.parallel`: tidak berlaku (Endpoint API yang ada sudah mencukupi untuk menangani proses persetujuan cuti.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.progress`: tidak berlaku (Antarmuka pengguna saat ini belum memerlukan indikator progres paralel yang rumit karena proses sistem berjalan otomatis di latar belakang.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang sudah dicakup oleh uji yang ada pada penanganan keputusan cuti.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S7)

## Asumsi

- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel saat cuti disetujui.
- Penambahan tugas sistem 'Tandai di kalender tim' dan 'Catat cuti disetujui' dijalankan secara paralel setelah keputusan disetujui tanpa memerlukan perubahan antarmuka manual yang besar.
- Tugas Tandai di kalender tim dijalankan secara otomatis oleh sistem setiap kali sebuah pengajuan cuti disetujui.

## Risiko

- Apakah tugas 'Tandai di kalender tim' (LV-019) membutuhkan penyimpanan data kalender ke tabel khusus tersendiri atau cukup dicatat sebagai jejak event audit di leave_events?
- Apakah kegagalan saat menandai kalender tim harus membatalkan seluruh transaksi persetujuan cuti (rollback)?
- Apakah penandaan kalender tim terjadi secara sinkron sehingga UI langsung mendapat konfirmasi sukses, atau asinkron di latar belakang yang membutuhkan polling/indikator proses terpisah?
- Apakah tugas 'Tandai di kalender tim' (LV-019) di masa mendatang memerlukan integrasi sistem kalender eksternal (misal Google Calendar/Outlook) melalui background worker/event bus terpisah, atau cukup pencatatan audit log di Store secara sinkron?
- Jika penandaan kalender tim memerlukan integrasi layanan eksternal di masa depan, eksekusi sinkron di dalam usecase Service.Review dapat meningkatkan latensi respons atau memicu inkonsistensi status.

## Temuan reviewer lain

- **medium** (S3): Pada S3, tugas 'Tandai di kalender tim' dijalankan secara sinkron bersamaan dengan penyimpanan jejak, namun belum ada penanganan kegagalan parsial jika integrasi/penandaan kalender gagal secara teknis sementara keputusan persetujuan telah tersimpan.
- **low** (S4, S5): Langkah S4 hanya memperbarui komentar/dokumentasi rute pada handler tanpa memverifikasi apakah response payload API perlu mengembalikan status/hasil eksekusi tugas kalender ke klien frontend (S5).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)
- item: a usecase step cannot address this checklist item (`api.trigger`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 10 calls · 47325 tokens · 61 s
