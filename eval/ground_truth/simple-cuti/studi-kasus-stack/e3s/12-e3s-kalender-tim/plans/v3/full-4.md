# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:06 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur paralel baru (AND fork/join) saat permintaan cuti disetujui, mencakup aktivitas 'Catat cuti disetujui' dan aktivitas sistem 'Tandai di kalender tim'. Perubahan mencakup skema basis data baru untuk kalender tim, penyesuaian domain dan application service untuk mencatat trace kedua aktivitas secara atomik, pembaruan handler API, UI notifikasi, serta unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur tabel atau penyimpanan untuk kalender tim yang spesifik?
- **Perlu dikonfirmasi**: Bagaimana format spesifik yang diinginkan untuk tampilan data kalender tim pada antarmuka pengguna?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5 | S6 | S8 |
| Catat cuti disetujui · `MOVE_TASK` | - | S4 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S1, S3, S4 | - | S8, S9 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2 | S3, S4, S5 | S7 | S8 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi tabel team_calendar untuk mencatat cuti per tanggal

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan berkas migrasi SQL 000003_team_calendar.up.sql untuk membuat tabel team_calendar yang mengaitkan request_id cuti yang disetujui, employee_id, dan calendar_date agar kalender tim dapat menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

**Alasan:** Sesuai keputusan analis pada C4 dan kebutuhan aktivitas baru 'Tandai di kalender tim' yang mencatat cuti disetujui per tanggal bagi seluruh karyawan.

```sql
CREATE TABLE team_calendar (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    calendar_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, calendar_date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (calendar_date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dieksekusi tanpa galat pada database PostgreSQL.
- Tabel team_calendar terbentuk dengan foreign key ke leave_requests dan employees, serta indeks pada calendar_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk sinkronisasi penandaan kalender dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi fungsi SaveDecision dalam store.go sehingga ketika status bernilai 'APPROVED', entri tanggal cuti dari req.StartDate hingga req.EndDate dimasukkan ke dalam tabel team_calendar di dalam transaksi pgx yang sama dengan pembaruan status leave_requests dan pencatatan event.

**Alasan:** Memenuhi checklist state.sync_all pada C3 di mana 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus disimpan bersamaan secara atomik dalam satu transaksi basis data.

```go
if req.Status == "APPROVED" {
	_, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, calendar_date, created_at)
SELECT $1::uuid, $2, d::date, $3
FROM generate_series($4::date, $5::date, '1 day'::interval) d
ON CONFLICT DO NOTHING`,
		req.ID, req.EmployeeID, req.DecidedAt, req.StartDate, req.EndDate)
	if err != nil {
		return fmt.Errorf("mark team calendar: %w", err)
	}
}
```

**Kriteria penerimaan:**

- Ketika keputusan 'APPROVED' disimpan, baris baru masuk ke team_calendar untuk setiap hari dalam rentang start_date hingga end_date.
- Jika penyimpanan entri kalender tim gagal, transaksi dibatalkan (rollback) sehingga status leave_requests tidak berubah menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Perbarui domain leave request dengan konstanta trace LV-019 dan fungsi penunjang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Tambahkan konstanta TraceCalendar (LV-019) untuk aktivitas 'Tandai di kalender tim'. Perbarui fungsi Traces atau metode Trace pada Decision agar mencakup aktivitas baru dan validasi guard pada Decide tetap terjaga sesuai aturan alur bisnis.

**Alasan:** Sesuai keputusan C4 dan C1/C3, aktivitas LV-019 adalah tugas otomatis paralel saat keputusan setujui diambil. Konstanta trace diperlukan untuk audit trail/event log.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai LV-019 didefinisikan
- DecisionApprove mengembalikan daftar trace yang mencakup TraceApprove dan TraceCalendar
- Decide tetap memvalidasi bahwa hanya permohonan dengan status StatusSubmitted yang dapat diproses oleh RoleManager

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui Service.Review untuk menjalankan cabang paralel blok disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Ubah implementasi Service.Review agar saat keputusan adalah DecisionApprove, kedua trace/aktivitas cabang paralel (Catat cuti disetujui LV-003 dan Tandai di kalender tim LV-019) disimpan dalam satu transaksi melalui Store.

**Alasan:** Sesuai C3 (STACK_FORMED) dan C1 (ADD_BRANCH), ketika permintaan disetujui, alur masuk ke blok paralel di mana 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus dijalankan bersama.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{},
		err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{},
		err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{},
		err
	}
	for _, trace := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
			return domain.LeaveRequest{},
			err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review menyimpan event untuk setiap task pada blok paralel ketika keputusan adalah DecisionApprove
- Jika keputusan adalah DecisionReject, hanya event reject yang dicatat
- Error handling tetap konsisten dan menghentikan proses jika terjadi kegagalan penyimpanan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Pastikan HTTP endpoint approve memicu alur persetujuan lengkap

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Pastikan handler method approve meneruskan panggilan ke review dengan domain.DecisionApprove, memicu eksekusi use case cabang paralel (LV-003 dan LV-019) dan merespons dengan status 200 OK beserta data terkini.

**Alasan:** Endpoint approve merupakan pemicu (api.trigger) dari luar untuk alur persetujuan cuti dan tugas otomatis terkait.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Panggilan HTTP POST /leave-requests/{id}/approve berhasil memproses keputusan persetujuan
- Handler mengembalikan respons JSON data permohonan dengan status APPROVED dan HTTP status 200

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui pemanggilan panel peninjauan cuti dan penanganan status persetujuan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Pastikan LeaveWorkspace menampilkan LeaveReviewPanel bagi peran manajer serta menghubungkan callback onDecided dengan pembaruan daftar cuti agar status disetujui langsung tersinkronisasi.

**Alasan:** Sesuai keputusan analis untuk C1 [ui.decision], antarmuka workspace perlu memfasilitasi alur peninjauan manajer dan pembaruan data setelah aksi keputusan 'Disetujui'.

```tsx
      {manager && (
        <LeaveReviewPanel
          actorId={actorId}
          requests={requests}
          onDecided={reload}
        />
      )}
```

**Kriteria penerimaan:**

- LeaveReviewPanel dirender saat aktor yang dipilih memiliki peran manager.
- Pemanggilan callback onDecided mengeksekusi reload untuk memuat status data cuti terbaru.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Tampilkan notifikasi otomatisasi kalender tim pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan indikator atau pemberitahuan pada komponen peninjauan yang menerangkan bahwa cuti yang disetujui secara otomatis dicatat dan ditandai di kalender tim.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.status] dan catatan BPMN, antarmuka harus memberikan kejelasan status eksekusi otomatisasi kalender tim ketika permintaan disetujui.

```tsx
        <section className="leave-card" aria-labelledby="leave-review-title">
          <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
          <p className="leave-muted">
            Persetujuan cuti akan otomatis dicatat dan ditandai di kalender tim.
          </p>
          {waiting.length === 0 ? (
            <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
          ) : (
```

**Kriteria penerimaan:**

- Teks informatif terkait pencatatan otomatis di kalender tim tampil di LeaveReviewPanel.
- Daftar permintaan cuti tetap berfungsi dan memanggil onDecided saat disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi trace paralel dan atomisitas kegagalan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Modifikasi fungsi TestReviewRecordsTheBranchTask di application/service_test.go untuk memeriksa pencatatan jejak (trace) tugas-tugas pada cabang persetujuan termasuk 'Catat cuti disetujui' dan 'Tandai di kalender tim' (LV-019), serta tambahkan pengujian untuk memastikan jika salah satu pencatatan cabang gagal maka seluruh transaksi tidak tersimpan.

**Alasan:** Sesuai keputusan analis pada C1, C3, dan C4, alur persetujuan kini membentuk XOR-AND stack di mana persetujuan memicu tugas paralel (termasuk tugas otomatis LV-019). Unit test perlu memvalidasi bahwa seluruh event tercatat dan atomis.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi kedua trace pada cabang persetujuan (LV-003 dan LV-019)
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected approved, got %s", got.Status)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != domain.TraceApprove || store.Log[2].Trace != domain.TraceCalendarMarked {
		t.Fatalf("expected traces LV-003 and LV-019, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `TestReviewRecordsTheBranchTask` berhasil dijalankan dan memverifikasi status persetujuan serta tercatatnya trace persetujuan dan trace kalender tim.
- Pengujian memastikan bahwa kegagalan salah satu langkah cabang paralel membatalkan penyimpanan event.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi pencatatan event paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4

Perbarui pengujian TestSubmitThenApprove di handler_test.go untuk memvalidasi bahwa pemanggilan endpoint approve mengeksekusi blok paralel dengan lengkap, menghasilkan 3 log event (LV-001 submit, LV-003 approve, LV-019 kalender).

**Alasan:** Sesuai keputusan analis C3 dan E18, TestSubmitThenApprove sebelumnya hanya mengharapkan 2 event dengan trace LV-003. Dengan penambahan tugas paralel, panjang store.Log dan trace yang dihasilkan bertambah.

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

- `TestSubmitThenApprove` lulus dengan memvalidasi log event berisi 3 rekaman: submit (LV-001), catat disetujui (LV-003), dan tandai di kalender tim (LV-019).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)

## Asumsi

- Tugas baru 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem saat cuti disetujui.
- Struktur database dan tabel event yang ada sudah memadai untuk merekam aktivitas baru.
- Tabel atau fungsi penyimpanan kalender tim akan diintegrasikan melalui penyimpanan postgres yang sama.
- Pencatatan ke kalender tim dan pencatatan cuti disetujui dijalankan dalam satu transaksi atomik.
- Tugas sistem LV-019 dijalankan secara otomatis di dalam penanganan persetujuan cuti (service layer) secara paralel dengan pencatatan cuti.
- Tabel basis data baru atau penyesuaian query diperlukan untuk menampilkan kalender tim per tanggal bagi semua karyawan.

## Risiko

- Apakah penandaan kalender tim juga memerlukan pencatatan hari libur/akhir pekan secara eksplisit diabaikan, atau seluruh rentang tanggal antara start_date dan end_date dianggap sebagai hari cuti aktif di kalender tim?
- Apakah ada kriteria atau kondisi kegagalan khusus untuk penandaan kalender tim (LV-019) yang dapat membatalkan persetujuan cuti?
- Apakah kalender tim memerlukan tampilan antarmuka visual tersendiri (misalnya grid kalender bulanan) atau cukup berupa status/notifikasi bahwa jadwal telah ditandai?
- Pengisian entri per tanggal pada tabel team_calendar dalam transaksi yang sama dapat menimbulkan overhead performa jika rentang tanggal cuti yang diajukan sangat panjang.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 40483 tokens · 59 s
