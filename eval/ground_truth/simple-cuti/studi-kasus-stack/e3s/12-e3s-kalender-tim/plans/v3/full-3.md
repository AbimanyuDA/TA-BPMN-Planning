# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:05 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru yang mengarah ke blok paralel (XOR-AND stack), mencakup tugas pencatatan persetujuan dan penandaan cuti pada kalender tim. Rencana mencakup penambahan tabel migrasi kalender tim, penyesuaian domain dan use case untuk trace paralel, pembaruan transaksi database, serta integrasi UI dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penyimpanan spesifik untuk pencatatan kalender tim jika memerlukan tabel basis data terpisah?
- **Perlu dikonfirmasi**: Bagaimana struktur tabel atau penyimpanan untuk 'Tandai di kalender tim' jika belum didefinisikan secara spesifik di migrasi sebelumnya?
- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tampilan khusus berbentuk grid kalender bulanan atau cukup daftar tanggal terstruktur di dalam antarmuka?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S7 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | - | S2, S5 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S2, S4, S5 | - | S10, S11 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S3 | S4, S5, S6 | S8, S9 | S11 |

## Langkah per lapisan

### Database

#### S3. Buat migrasi tabel team_calendar untuk mencatat jadwal cuti per tanggal

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Membuat skema tabel team_calendar dengan referensi ke leave_requests dan employees beserta unique constraint per (employee_id, date) untuk menyimpan hari-hari cuti karyawan yang telah disetujui.

**Alasan:** Mendukung penambahan aktivitas 'Tandai di kalender tim' pada stack paralel untuk menampilkan cuti yang disetujui per tanggal untuk semua karyawan.

```sql
CREATE TABLE team_calendar (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date        DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar (date);
```

**Kriteria penerimaan:**

- Tabel team_calendar terbentuk dengan foreign key ke leave_requests dan employees
- Constraint UNIQUE (employee_id, date) mencegah duplikasi tanggal cuti untuk karyawan yang sama
- Index pada kolom date tersedia untuk pencarian kalender per tanggal

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Terapkan state guard untuk keputusan persetujuan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memastikan guard transisi status untuk keputusan 'Disetujui' (APPROVED) diperiksa secara eksplisit sebelum atau saat pembaruan, yaitu memastikan status asal adalah 'SUBMITTED' dan atribut peninjau valid, mengembalikan error domain.ErrConflict jika kondisi guard transisi tidak terpenuhi.

**Alasan:** Sesuai checklist state.guard untuk ADD_BRANCH, transisi menuju 'APPROVED' harus memiliki guard yang jelas memastikan dokumen berada dalam status awal yang diizinkan (SUBMITTED) dan tidak dapat ditinjau ulang jika sudah diputuskan.

```go
if req.Status == "APPROVED" && req.ReviewerID == "" {
	return fmt.Errorf("reviewer required: %w", domain.ErrConflict)
}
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
```

**Kriteria penerimaan:**

- Upaya menyetujui permintaan cuti yang statusnya bukan 'SUBMITTED' mengembalikan domain.ErrConflict
- Penyimpanan keputusan dengan status 'APPROVED' tanpa reviewer_id ditolak
- Status berhasil diperbarui menjadi 'APPROVED' jika status awal adalah 'SUBMITTED'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Sinkronisasi pencatatan cuti disetujui dan pengisian kalender tim dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Memperbarui implementasi SaveDecision dalam transaksi basis data pgx.BeginFunc yang sama agar ketika req.Status bernilai 'APPROVED', entri tanggal cuti dimasukkan ke tabel team_calendar dari start_date hingga end_date bersamaan dengan pembaruan status leave_requests dan audit event.

**Alasan:** Sesuai checklist state.sync_all, hasil dari kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan secara atomik dalam satu transaksi basis data.

```go
if req.Status == "APPROVED" {
	_, err = tx.Exec(ctx, `
INSERT INTO team_calendar (request_id, employee_id, date)
SELECT $1, $2, d::date
FROM generate_series($3::date, $4::date, '1 day'::interval) AS d
ON CONFLICT (employee_id, date) DO NOTHING`,
		req.ID, req.EmployeeID, req.StartDate, req.EndDate)
	if err != nil {
		return fmt.Errorf("mark team calendar: %w", err)
	}
}
```

**Kriteria penerimaan:**

- Jika transaksi gagal pada saat penulisan ke team_calendar, status cuti tidak berubah menjadi 'APPROVED'
- Semua rentang tanggal dari start_date hingga end_date tersimpan di team_calendar saat permintaan disetujui
- Status 'APPROVED', event audit, dan kalender tim tersimpan bersamaan tanpa inkonsistensi

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Tambahkan konstanta TraceCalendar, guard percabangan blok paralel, dan fungsi Traces

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Definisikan konstanta TraceCalendar = "LV-019" untuk aktivitas 'Tandai di kalender tim'. Perbarui evaluasi Decide untuk memastikan guard percabangan XOR (DecisionApprove) memvalidasi status dokumen yang valid sebelum masuk ke blok paralel, serta tambahkan method Traces() pada Decision yang mengembalikan daftar trace paralel ([LV-003, LV-019] untuk approve).

**Alasan:** Sesuai BPMN C3 dan C4, keputusan persetujuan masuk ke blok paralel XOR-AND stack yang mencakup 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Guard keputusan di domain harus menentukan trace paralel yang harus dijalankan.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

// Traces returns all BPMN task element IDs associated with the decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai LV-019.
- DecisionApprove.Traces() mengembalikan []string{TraceApprove, TraceCalendar}.
- DecisionReject.Traces() mengembalikan []string{TraceReject}.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui usecase Review untuk mengeksekusi dan memvalidasi seluruh cabang paralel secara atomik

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Modifikasi method Review pada Service agar mengevaluasi guard persetujuan (kondisi status dan keputusan) dan menjalankan seluruh cabang tugas pada blok paralel (pencatatan cuti disetujui dan penandaan kalender) dengan menyimpan seluruh trace yang dikembalikan dari decision.Traces() dalam satu alur penyimpanan.

**Alasan:** Sesuai C1, C2, dan C3, alur persetujuan membentuk blok paralel XOR-AND stack di mana tugas LV-003 dan LV-019 keduanya harus dijalankan secara lengkap saat keputusan disetujui.

```go
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Run all parallel tasks for the chosen branch
	for _, trace := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Jika decision adalah DecisionApprove, SaveDecision dipanggil untuk TraceApprove (LV-003) dan TraceCalendar (LV-019).
- Jika salah satu penyimpanan trace gagal, proses Review mengembalikan error.
- Logika usecase mengembalikan entitas LeaveRequest dengan status yang telah diperbarui.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Pastikan HTTP handler approve memicu usecase Review dengan keputusan DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Pertahankan dan pastikan handler HTTP approve mengarahkan request review dengan domain.DecisionApprove, yang menjadi trigger langsung dari API untuk mengeksekusi pencatatan cuti disetujui dan penandaan kalender tim secara otomatis.

**Alasan:** Mengimplementasikan checklist api.decision dan api.trigger untuk memastikan pemanggilan endpoint POST /leave-requests/{id}/approve mengeksekusi alur cabang persetujuan dan aktivitas otomatis baru.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint POST /approve memanggil h.review dengan domain.DecisionApprove.
- Response mengembalikan HTTP 200 OK dengan payload data cuti yang telah disetujui saat berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tambahkan tombol aksi persetujuan pada ReviewItem dalam LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan tombol aksi 'Setujui' di setiap item pengajuan yang berstatus SUBMITTED dan memanggil fungsi approveLeaveRequest dari api saat diklik, kemudian memicu callback onDecided.

**Alasan:** Sesuai checklist ui.decision dan keputusan analis C1, pengambil keputusan memerlukan kontrol antarmuka untuk menyetujui permintaan cuti.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [submitting, setSubmitting] = useState(false);
  async function handleApprove() {
    setSubmitting(true);
    try {
      await approveLeaveRequest(actorId, request.id);
      onDecided();
    } finally {
      setSubmitting(false);
    }
  }
  return (
    <li>
      <span>{request.employeeName} · {request.days} hari</span>
      <button type="button" disabled={submitting} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia pada daftar review permintaan cuti yang menunggu keputusan.
- Mengklik tombol 'Setujui' memanggil approveLeaveRequest(actorId, request.id) dan menjalankan callback onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Tampilkan bagian kalender cuti tim pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Menampilkan daftar atau tampilan kalender cuti yang disetujui (APPROVED) per tanggal untuk semua karyawan di layar utama LeaveWorkspace.

**Alasan:** Sesuai checklist ui.status dan keputusan analis C4 untuk menampilkan hasil dari aktivitas otomatis 'Tandai di kalender tim'.

```tsx
const approvedLeaves = requests.filter((r) => r.status === "APPROVED");

return (
  <main className="leave-page">
    {/* ...header... */}
    <div className="leave-grid">
      {/* ...form & review... */}
      <section className="leave-card" aria-labelledby="team-calendar-title">
        <h2 id="team-calendar-title">Kalender Tim</h2>
        {approvedLeaves.length === 0 ? (
          <p className="leave-muted">Belum ada cuti yang disetujui.</p>
        ) : (
          <ul className="leave-calendar-list">
            {approvedLeaves.map((item) => (
              <li key={item.id}>
                <strong>{item.employeeName}</strong>: {item.startDate.slice(0, 10)} s/d {item.endDate.slice(0, 10)} ({item.days} hari)
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Kalender tim merender semua pengajuan cuti yang berstatus 'APPROVED' beserta nama karyawan dan rentang tanggal.
- Menampilkan pesan kosong jika tidak ada cuti yang disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan gaya tampilan untuk kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 85%

Bergantung pada: S8

Menambahkan kelas CSS untuk penataan tampilan komponen daftar kalender cuti tim pada leave.css.

**Alasan:** Mendukung penyajian visual komponen status kalender tim yang baru ditambahkan agar selaras dengan desain leave.css yang sudah ada.

```css
.leave-calendar-list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 8px;
}

.leave-calendar-list li {
  padding: 10px 12px;
  background: var(--color-surface, #fff);
  border: 1px solid var(--color-border, #e2e8f0);
  border-radius: 6px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Elemen .leave-calendar-list tertata rapi sesuai gaya kartu dan spasi yang konsisten di leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S10. Perbarui unit test service untuk memverifikasi eksekusi cabang paralel dan trace persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Modifikasi fungsi pengujian TestReviewRecordsTheBranchTask untuk memvalidasi alur 'Disetujui' yang menjalankan blok paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim'). Pastikan log jejak (trace events) memuat event pencatatan persetujuan dan event kalender tim, serta uji skenario atomisitas transaksi di mana kegagalan penyimpanan kalender membatalkan seluruh proses.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 (checklist test.branches), perubahan alur persetujuan menjadi blok paralel (stack XOR-AND) memerlukan pengujian unit pada service layer guna memastikan semua task paralel berhasil dicatat dan transaksi bersifat atomik.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// ... setup store & service ...
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want %s, got %s", domain.StatusApproved, got.Status)
	}
	// Pastikan kedua event cabang paralel dicatat (LV-003 dan trace kalender tim)
	if len(store.Log) < 3 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("expected parallel branch traces, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error menggunakan go test ./backend/internal/leave/application/...
- Pengujian memverifikasi bahwa status permohonan berubah menjadi APPROVED dan event cabang paralel tercatat di store.Log.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui integration test HTTP handler untuk alur approve yang melewati blok paralel dan tugas kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Perbarui TestSubmitThenApprove pada handler_test.go agar memeriksa jumlah dan tipe trace event yang dicatat oleh store setelah panggilan endpoint /approve berhasil, memperhitungkan penambahan otomatis 'Tandai di kalender tim'.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 (checklist test.existing dan test.flow), penambahan aktivitas sistem kalender tim dalam blok paralel persetujuan mengubah ekspektasi event yang tersimpan dari sebelumnya hanya 2 event (submit + approve) menjadi mencakup tugas kalender tim.

```go
func TestSubmitThenApprove(t *testing.T) {
	// ... setup and submit request ...
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	// Memastikan event pencatatan persetujuan dan event kalender tim keduanya tercatat
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events after parallel flow: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil lolos dengan assertions terhadap respons HTTP 200 dan status APPROVED.
- store.Log memvalidasi eksekusi tugas penandaan kalender tim selain pencatatan persetujuan cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S11)

## Asumsi

- Tugas baru 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel saat cuti disetujui.
- Tabel basis data untuk kalender tim sudah ada atau ditangani dalam skema terkait.
- Pencatatan ke kalender tim dan pencatatan cuti disetujui menggunakan penyimpanan yang sama dalam transaksi tunggal.
- Tugas Tandai di kalender tim dijalankan secara otomatis oleh sistem segera setelah keputusan persetujuan selesai.
- Kalender tim dapat diakses melalui antarmuka workspace cuti yang ada.

## Risiko

- Apakah konflik jadwal (misalnya karyawan sudah memiliki entri cuti yang disetujui pada tanggal yang sama) harus membatalkan persetujuan atau dilewati dengan ON CONFLICT DO NOTHING?
- Apakah Store.SaveDecision sudah mendukung penyimpanan beberapa trace dalam satu transaksi basis data atau memerlukan pembaruan kontrak interface pada layer data?
- Apakah penandaan kalender tim memiliki batas toleransi kegagalan (retry/kompensasi) atau harus menggagalkan persetujuan cuti secara keseluruhan jika layanan eksternal/kalender tidak merespons?
- Apakah ada pengecualian hari libur atau akhir pekan saat menandai kalender tim, ataukah semua hari dalam rentang start_date hingga end_date harus ditandai?
- Apakah penandaan kalender tim memerlukan entitas/tabel khusus tersendiri di masa mendatang, atau cukup dicatat sebagai event log LV-019?
- Potensi konflik kunci unik pada tabel team_calendar jika seorang karyawan memiliki pengajuan cuti yang saling tumpang tindih pada rentang tanggal yang sama.

## Temuan reviewer lain

- **medium** (S8): Langkah S8 menampilkan kalender cuti tim di antarmuka, tetapi rencana belum mendefinisikan API endpoint atau query service untuk mengambil data kalender tim dari backend ke frontend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 11 calls · 53048 tokens · 107 s
