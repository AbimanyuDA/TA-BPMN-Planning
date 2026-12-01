# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:54 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur paralel baru (AND stack) setelah keputusan 'Disetujui' pada proses permintaan cuti, yang mencakup tugas 'Catat cuti disetujui' dan penambahan aktivitas otomatis 'Tandai di kalender tim'. Perubahan mencakup skrip migrasi database baru, modifikasi transaksi penyimpanan data, pembaruan use case service serta pengujian trace domain.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan atau integrasi untuk tugas sistem 'Tandai di kalender tim' pada tingkat basis data dan backend?
- **Perlu dikonfirmasi**: Bagaimana struktur tabel basis data untuk 'Tandai di kalender tim' secara spesifik jika membutuhkan tabel terpisah dari leave_events?
- **Perlu dikonfirmasi**: Apakah penandaan kalender tim memerlukan tabel basis data khusus atau cukup menggunakan data dari leave_requests dan leave_events yang sudah ada?

## Langkah per service

### Database

#### S2. Buat migrasi tabel team_calendar_events untuk penandaan cuti pada kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan berkas migrasi baru 000003_team_calendar_events.up.sql untuk membuat tabel team_calendar_events yang mencatat event kalender tim saat cuti disetujui, mencakup foreign key ke leave_requests dan employees.

**Alasan:** Sesuai aktivitas baru C4 'Tandai di kalender tim' dan paralel stack C3, hasil persetujuan cuti harus tersimpan di kalender tim dengan relasi ke data cuti yang relevan.

```sql
CREATE TABLE team_calendar_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (end_date >= start_date)
);
CREATE INDEX idx_team_calendar_events_dates ON team_calendar_events (start_date, end_date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql berhasil dieksekusi tanpa galat pada database postgres.
- Tabel team_calendar_events terbentuk dengan kolom dan foreign key yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat migrasi rollback untuk tabel team_calendar_events

**CREATE** `backend/migrations/000003_team_calendar_events.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan berkas migrasi rollback 000003_team_calendar_events.down.sql untuk menghapus tabel team_calendar_events jika migrasi dibatalkan.

**Alasan:** Setiap skrip migrasi up memerlukan skrip down yang bersesuaian guna menjaga reversibilitas skema.

```sql
DROP TABLE IF EXISTS team_calendar_events;
```

**Kriteria penerimaan:**

- Skrip rollback 000003_team_calendar_events.down.sql dapat dieksekusi untuk menghapus tabel team_calendar_events secara bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Simpan transisi status cuti dan penandaan kalender tim secara atomik dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi fungsi SaveDecision pada store postgres agar mengeksekusi transisi status cuti dari SUBMITTED ke status baru (APPROVED atau REJECTED), mencatat entri team_calendar_events apabila status adalah APPROVED, dan mencatat audit event dalam satu transaksi tx atomik.

**Alasan:** Menangani checklist state.transition dan state.sync_all agar siklus hidup entitas berpindah dari SUBMITTED menuju status akhir serta penandaan di kalender tim dan pencatatan cuti disetujui selalu tersimpan bersama-sama tanpa inkonsistensi data jika terjadi kegagalan.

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
		if req.Status == "APPROVED" {
			_, err = tx.Exec(ctx, `
INSERT INTO team_calendar_events (request_id, employee_id, start_date, end_date, created_at)
VALUES ($1, $2, $3, $4, $5)`,
				req.ID, req.EmployeeID, req.StartDate, req.EndDate, req.DecidedAt)
			if err != nil {
				return fmt.Errorf("insert team calendar event: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Jika req.Status adalah APPROVED, leave_requests beralih status ke APPROVED, baris baru masuk ke team_calendar_events, dan event tercatat dalam satu transaksi.
- Jika operasi insert ke team_calendar_events gagal, seluruh transaksi di-rollback sehingga status leave_requests tetap SUBMITTED.
- Jika req.Status bukan APPROVED (misal REJECTED), tidak ada baris yang dimasukkan ke team_calendar_events dan transisi status tetap berhasil dijalankan.
- Upaya transisi untuk permohonan yang bukan berstatus SUBMITTED menghasilkan domain.ErrConflict.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Jalankan pencatatan cuti dan penandaan kalender secara berurutan saat disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Modifikasi method Review pada Service agar ketika keputusan adalah DecisionApprove, simpan riwayat keputusan cuti (LV-003) dan simpan jejak/event penandaan kalender tim (LV-019) sebagai eksekusi blok paralel.

**Alasan:** C3 dan C4 mensyaratkan terbentuknya XOR-AND stack di mana persetujuan memicu blok paralel yang harus menyelesaikan pencatatan cuti dan penandaan kalender tim.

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

- Ketika keputusan Review adalah DecisionApprove, kedua task LV-003 dan LV-019 tercatat di store.
- Ketika keputusan Review adalah DecisionReject, hanya event penolakan yang dicatat tanpa LV-019.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Tambahkan konstanta trace untuk tugas penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S3

Menambahkan konstanta TraceCalendar (LV-019) pada daftar trace task BPMN di package domain.

**Alasan:** Sesuai keputusan analis dan diagram BPMN baru, aktivitas LV-019 ditambahkan dan perlu dicatat ke log/event dengan trace ID terkait.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019'.
- Dapat diakses oleh package application saat mencatat event penandaan kalender.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui dokumentasi komentar pada handler approve

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 90%

Bergantung pada: S4, S5

Memperbarui dokumentasi method approve untuk menjelaskan bahwa endpoint memicu alur persetujuan beserta penandaan kalender otomatis sesuai pembaruan proses.

**Alasan:** Analis mencatat modifikasi pada adapter HTTP approve untuk memperjelas pemicu alur persetujuan dan penandaan kalender otomatis.

```go
// approve memicu proses persetujuan cuti dan penandaan kalender tim secara otomatis.
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Handler approve tetap memanggil h.review dengan domain.DecisionApprove.
- Dokumentasi mencerminkan alur pemicu penandaan kalender otomatis.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tampilkan status penandaan kalender tim pada daftar permintaan cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Perbarui LeaveWorkspace untuk menyertakan indikasi/informasi status bahwa cuti yang telah disetujui telah ditandai pada kalender tim. Tambahkan komponen atau tampilan visual daftar jadwal cuti kalender tim untuk permintaan dengan status disetujui (APPROVED) agar pengguna dapat melihat hasil otomatisasi penandaan kalender sesuai catatan diagram.

**Alasan:** Sesuai keputusan analis pada C4 ui.status dan catatan diagram C4 ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'), antarmuka /cuti perlu memperlihatkan informasi bahwa cuti yang disetujui telah ditandai pada kalender tim.

```tsx
const approvedLeaves = requests.filter((r) => r.status === "APPROVED");

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      <div className="leave-stack">
        {manager && (
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
        )}
        <section className="leave-card" aria-labelledby="team-calendar-title">
          <h2 id="team-calendar-title">Kalender Tim (Cuti Disetujui)</h2>
          {approvedLeaves.length === 0 ? (
            <p className="leave-muted">Belum ada cuti yang ditandai di kalender tim.</p>
          ) : (
            <ul className="leave-list">
              {approvedLeaves.map((leave) => (
                <li key={leave.id} className="leave-list__item">
                  <span>{leave.startDate} s/d {leave.endDate}</span>
                  <span className="leave-badge leave-badge--success">Ditandai di Kalender</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dapat melihat daftar cuti yang telah disetujui beserta status bahwa cuti tersebut telah ditandai di kalender tim pada halaman LeaveWorkspace.
- Jika belum ada cuti yang disetujui, ditampilkan pesan 'Belum ada cuti yang ditandai di kalender tim.'.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi eksekusi paralel pencatatan cuti dan penandaan kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Modifikasi fungsi pengujian TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk memvalidasi bahwa saat permintaan disetujui (domain.DecisionApprove), kedua tugas paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') tercatat dalam log trace peristiwa atau bahwa seluruh cabang tersimpan secara atomik. Tambahkan skenario kegagalan salah satu cabang paralel untuk memastikan tidak ada perubahan/trace yang tersimpan parsial jika terjadi kegagalan.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 serta checklist test.branches dan test.flow, pengujian pada service application harus memastikan pembentukan XOR-AND stack mengeksekusi kedua cabang saat disetujui, dan atomisitas dipertahankan apabila salah satu cabang gagal.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi kedua tugas paralel (catat cuti dan tandai kalender) terekam saat disetujui
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status approved, got %s", got.Status)
	}
	// Cek keberadaan trace untuk kedua cabang stack paralel
	hasRecord := false
	hasCalendar := false
	for _, evt := range store.Log {
		if evt.Trace == domain.TraceApprove {
			hasRecord = true
		}
		if evt.Trace == domain.TraceCalendarMark {
			hasCalendar = true
		}
	}
	if !hasRecord || !hasCalendar {
		t.Fatalf("want both parallel tasks recorded, got log: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status permintaan berubah menjadi APPROVED saat disetujui.
- TestReviewRecordsTheBranchTask memverifikasi log peristiwa mencakup kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim').
- Pengujian memastikan bahwa jika salah satu proses gagal, tidak ada rekaman parsial yang tersimpan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Belum ada lapisan state terpisah yang digunakan dalam arsitektur saat ini; logika transisi ditangani langsung di domain dan database.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol aksi 'Setujui' sudah ada di antarmuka pengulas cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai yang diizinkan untuk keputusan setujui sudah didukung melalui endpoint yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Cabang logika untuk keputusan disetujui sudah ditangani oleh fungsi Decide dan Review di usecase.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup dalam test suite yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk percabangan keputusan sudah ditangani oleh fungsi domain yang ada, sehingga tidak memerlukan perubahan guard baru.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)

## Asumsi

- Penambahan tugas sistem 'Tandai di kalender tim' dijalankan secara otomatis bersamaan dengan pencatatan cuti disetujui tanpa memerlukan perubahan pada antarmuka pengguna untuk interaksi manual.
- Tabel kalender tim atau pencatatan event kalender sudah didukung oleh struktur penyimpanan data saat ini.
- Operasi penyimpanan paralel dijalankan dalam satu transaksi basis data yang sama.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel setelah keputusan 'setujui'.
- Kalender tim membaca data dari status cuti yang sudah disetujui per tanggal.

## Risiko

- Apakah pembatalan atau revisi permohonan cuti yang telah disetujui di masa depan memerlukan mekanisme sinkronisasi penghapusan atau pembaruan entri pada team_calendar_events?
- Apakah kegagalan saat mencatat penandaan kalender tim (LV-019) harus membatalkan (rollback) seluruh persetujuan cuti atau dicatat secara asynchronous melalui background worker?
- Potensi inkonsistensi data jika pengisian tabel team_calendar_events gagal di luar transaksi atomik persetujuan cuti.
- Tampilan UI dapat mengalami desinkronisasi jika data status event kalender belum tersedia di response DTO permintaan cuti.

## Temuan reviewer lain

- **medium** (S6, S7): Pada langkah S7, UI menampilkan indikator penandaan kalender tim langsung pada daftar permintaan cuti disetujui, namun tidak ada endpoint API baru atau modifikasi serializer backend yang didefinisikan untuk mengembalikan status kalender tersebut ke frontend.
- **low** (S4): Langkah S4 menyebutkan eksekusi blok paralel dilakukan secara berurutan dalam satu service call, yang secara semantik BPMN AND valid selama kedua cabang diselesaikan sebelum join, namun penamaan dan pemodelan transaksinya perlu dipastikan tetap konsisten dengan batas konkurensi domain.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 10 calls · 44332 tokens · 49 s
