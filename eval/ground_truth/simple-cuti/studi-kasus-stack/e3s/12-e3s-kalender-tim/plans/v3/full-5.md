# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:07 UTC

## Ringkasan

Rencana perubahan menambahkan cabang persetujuan dengan stack paralel (AND) yang mencakup pencatatan cuti disetujui dan penandaan otomatis pada kalender tim. Langkah-langkah mencakup penambahan tabel migrasi kalender tim, penyesuaian domain/usecase/store untuk transaksi atomik kedua aktivitas paralel, integrasi API, antarmuka kalender tim, serta pembaruan unit dan integration test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana tugas sistem "Tandai di kalender tim" diimplementasikan secara teknis di dalam backend?
- **Perlu dikonfirmasi**: Bagaimana struktur tabel untuk kalender tim disimpan di basis data?
- **Perlu dikonfirmasi**: Bagaimana struktur kolom detail untuk tabel kalender tim jika memerlukan informasi tambahan di luar tanggal dan ID karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S3, S4, S5 | S6 | S8 |
| Catat cuti disetujui · `MOVE_TASK` | - | S1, S4 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S1, S4 | - | S8, S9 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2 | S3, S4, S5 | S7 | S8 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi tabel kalender tim untuk menyimpan jadwal cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 100%

Menambahkan berkas migrasi baru 000003_team_calendar.up.sql untuk membuat tabel team_calendar yang menyimpan entri tanggal cuti karyawan per tanggal beserta foreign key ke leave_requests dan employees.

**Alasan:** Sesuai aktivitas C4 ('Tandai di kalender tim'), sistem harus menyimpan tanggal cuti karyawan yang disetujui agar dapat dilihat oleh seluruh karyawan.

```sql
CREATE TABLE team_calendar (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date        DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (date);
```

**Kriteria penerimaan:**

- Tabel team_calendar terbentuk dengan kolom id, request_id, employee_id, date, dan created_at.
- Foreign key ke leave_requests(id) dan employees(id) tervalidasi dengan baik.
- Constraint UNIQUE (employee_id, date) mencegah duplikasi entri pada tanggal yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Validasi guard status dan sinkronkan pencatatan cuti disetujui dengan penandaan kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui SaveDecision pada Store untuk memvalidasi guard status keputusan (hanya APPROVED atau REJECTED dari status SUBMITTED) dan ketika status adalah APPROVED, masukkan seluruh rentang tanggal ke dalam tabel team_calendar secara atomik dalam satu transaksi database.

**Alasan:** Memenuhi guard untuk outcome 'Disetujui' (state.guard) serta memastikan kedua cabang paralel cuti yang disetujui ('Catat cuti disetujui' dan 'Tandai di kalender tim') tersimpan bersama tanpa parsial commit (state.sync_all).

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	if req.Status != "APPROVED" && req.Status != "REJECTED" {
		return fmt.Errorf("invalid status transition guard: %s", req.Status)
	}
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
		if req.Status == "APPROVED" {
			_, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, date)
SELECT $1::uuid, $2, d::date
FROM generate_series($3::date, $4::date, '1 day'::interval) AS d`, req.ID, req.EmployeeID, req.StartDate, req.EndDate)
			if err != nil {
				return fmt.Errorf("insert team calendar: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Status keputusan selain APPROVED atau REJECTED ditolak oleh guard sebelum transaksi dieksekusi.
- Saat req.Status == 'APPROVED', entri dibuat di leave_requests dan team_calendar dalam transaksi tx yang sama.
- Jika insert ke team_calendar gagal, seluruh transaksi di-rollback dan status tetap SUBMITTED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta trace untuk tugas penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Definisikan konstanta trace `TraceCalendar = "LV-019"` di paket domain agar aktivitas otomatis 'Tandai di kalender tim' dapat dilacak dalam audit log / riwayat leave_events sejalan dengan BPMN.

**Alasan:** Sesuai keputusan analis untuk C4 [usecase.automation] dan konvensi penelusuran BPMN pada domain (E17), setiap aktivitas memiliki konstanta trace unik.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar bernilai 'LV-019' terdefinisi.
- Kode domain dapat dikompilasi tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui alur eksekusi keputusan review untuk memicu pencatatan cuti dan kalender tim secara paralel

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Pada `Service.Review`, pastikan guard keputusan disetujui (`DecisionApprove`) mengeksekusi kedua cabang dari stack XOR-AND secara atomik: mencatat persetujuan cuti dan menandai kalender tim (`TraceCalendar`) secara bersamaan.

**Alasan:** Memenuhi C3 [usecase.guard, usecase.run_all] dan C4 [usecase.automation] dengan memastikan jika keputusan disetujui, use case mengeksekusi kedua cabang paralel dari stack baru.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.MarkCalendar(ctx, decided, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, baik pencatatan keputusan maupun penandaan kalender tim dipanggil.
- Jika penandaan kalender gagal, error dikembalikan dan status/transaksi tidak dibiarkan tidak konsisten.
- Ketika keputusan adalah DecisionReject, kalender tim tidak ditandai.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Pastikan endpoint persetujuan memicu proses review persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Verifikasi dan pertahankan endpoint `approve` yang memanggil `h.review(w, r, domain.DecisionApprove)`, memastikan trigger API persetujuan cuti mengeksekusi cabang disetujui beserta alur stack paralelnya.

**Alasan:** Sesuai checklist [api.decision] dan [api.trigger], endpoint HTTP POST/PUT approve bertindak sebagai pemicu alur cabang disetujui dan automasi kalender.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Permintaan HTTP ke handler approve berhasil mengeksekusi review dengan domain.DecisionApprove.
- Response HTTP mengembalikan status 200 OK dengan payload data permintaan cuti yang diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Pastikan aksi persetujuan tersedia di panel review cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Periksa dan pertahankan alur peninjauan di komponen LeaveReviewPanel agar manajer dapat memilih aksi persetujuan ('Disetujui') dengan memanggil fungsi approveLeaveRequest saat meninjau permohonan yang berstatus SUBMITTED.

**Alasan:** Sesuai keputusan C1 dan checklist ui.decision, antarmuka peninjauan harus menyediakan tombol/aksi eksplisit untuk outcome 'Disetujui'.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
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

- Tombol 'Setujui' ditampilkan untuk setiap item permohonan berstatus SUBMITTED yang bukan diajukan oleh aktor saat ini.
- Mengklik tombol 'Setujui' memicu eksekusi approveLeaveRequest dan menjalankan callback onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S7. Buat komponen kalender tim untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Bergantung pada: S5

Buat komponen TeamCalendar yang menerima daftar permintaan cuti (LeaveRequest[]), memfilter permohonan dengan status APPROVED, lalu menampilkan jadwal cuti per tanggal untuk semua karyawan.

**Alasan:** Sesuai tugas sistem C4 'Tandai di kalender tim' dan checklist ui.status, pengguna memerlukan antarmuka untuk melihat jadwal cuti yang sudah disetujui untuk semua karyawan.

```tsx
import type { LeaveRequest } from "@/lib/api";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="team-calendar-list">
          {approved.map((item) => (
            <li key={item.id} className="team-calendar-item">
              <strong>{item.employeeName}</strong>: {item.startDate.slice(0, 10)} s/d {item.endDate.slice(0, 10)} ({item.days} hari)
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar hanya merender permohonan dengan status APPROVED.
- Menampilkan nama karyawan serta rentang tanggal mulai dan selesai dari cuti yang disetujui.
- Menampilkan pesan kosong jika belum ada cuti yang disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S8. Perbarui unit test service review untuk memvalidasi eksekusi paralel dan trace cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan trace task pada cabang persetujuan yang kini melewati blok paralel (C2/C3: Catat cuti disetujui LV-003 dan C4: Tandai di kalender tim LV-019). Tambahkan juga pengujian bahwa jika salah satu pencatatan/cabang paralel gagal, maka seluruh operasi rollback/gagal dan tidak ada state parsial yang tersimpan.

**Alasan:** Sesuai keputusan analis untuk C1, C3, dan C4, review dengan keputusan Disetujui kini mengeksekusi stack paralel (LV-003 dan LV-019). Pengujian service layer harus memastikan kedua task tercatat dan integritas transaksi terjamin jika salah satu gagal.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Case approve kini mencatat trace LV-003 dan LV-019 pada blok paralel
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED, got %s", got.Status)
	}
	// Verifikasi trace cabang paralel LV-003 dan LV-019 tercatat di store.Log
	traces := []string{store.Log[1].Trace, store.Log[2].Trace}
	if !slices.Contains(traces, "LV-003") || !slices.Contains(traces, "LV-019") {
		t.Fatalf("expected parallel traces LV-003 and LV-019, got: %v", traces)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memeriksa bahwa keputusan DecisionApprove mencatat event trace untuk kedua task paralel (LV-003 dan LV-019)
- Pengujian memverifikasi penolakan tetap menghasilkan trace penolakan tunggal
- Pengujian memverifikasi kegagalan simpan pada salah satu task paralel menggagalkan proses review secara keseluruhan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Perbarui integration test handler persetujuan cuti untuk memverifikasi pencatatan event paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Perbarui TestSubmitThenApprove di handler_test.go agar memeriksa jumlah dan nilai trace log event yang dihasilkan saat request disetujui (LV-001 saat submit, diikuti oleh LV-003 dan LV-019 saat approve).

**Alasan:** Dengan terbentuknya stack paralel XOR-AND pada C3 dan penambahan aktivitas LV-019 pada C4, pemanggilan endpoint /approve kini menghasilkan 2 event trace (LV-003 dan LV-019), sehingga ekspektasi log event handler test harus disesuaikan dari sebelumnya panjang 2 menjadi panjang 3.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestSubmitThenApprove berhasil menjalankan alur submit lalu approve dengan HTTP status 200
- store.Log memuat 3 event: event pengajuan (LV-001) dan kedua event cabang paralel persetujuan (LV-003 dan LV-019)

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)

## Asumsi

- Outcome disetujui menggunakan alur persetujuan yang sudah ada di sistem.
- Tugas baru "Tandai di kalender tim" dijalankan secara otomatis oleh sistem saat cuti disetujui.
- Penandaan kalender tim diimplementasikan sebagai bagian dari penyimpanan data persetujuan cuti di tingkat basis data dan usecase.
- Struktur tabel dan penyimpanan log atau status mendukung pencatatan ganda dalam satu transaksi database.
- Tabel migrasi baru mengikuti penomoran urut berikutnya setelah migrasi terakhir.
- Kalender tim diakses dan diperbarui secara otomatis oleh sistem saat keputusan persetujuan selesai dicatat.

## Risiko

- Apakah rentang tanggal cuti pada kalender tim memperhitungkan hari libur/akhir pekan secara eksplisit atau seluruh hari antara start_date dan end_date dianggap sebagai cuti?
- Apakah penandaan kalender tim harus disimpan dalam satu transaksi basis data yang sama dengan penyimpanan keputusan persetujuan, atau dapat dilakukan melalui event/job asinkron jika terjadi kegagalan sistem kalender?
- Apakah kalender tim memerlukan integrasi tampilan kalender grid visual bulanan atau cukup daftar kronologis cuti per tanggal belum dispesifikasikan di BPMN.
- Apakah rentang tanggal cuti yang ditandai pada kalender tim harus mengabaikan hari libur nasional atau akhir pekan, atau mencakup seluruh tanggal kalender kalender secara linier?
- Kegagalan penulisan rentang tanggal pada tabel team_calendar dapat menggagalkan seluruh transaksi persetujuan cuti jika rentang tanggal sangat panjang atau terjadi konflik konkurensi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 46559 tokens · 102 s
