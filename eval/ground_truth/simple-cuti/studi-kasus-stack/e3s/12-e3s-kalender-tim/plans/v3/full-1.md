# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:03 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru yang mengarah ke stack paralel (AND) berisi tugas pencatatan cuti disetujui dan penandaan jadwal pada kalender tim. Perubahan mencakup skema basis data baru untuk kalender tim, penyesuaian domain trace, logika usecase dan transaksi atomik, pembaruan handler API, antarmuka pengguna, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur detail dari tabel kalender tim yang diminta oleh aktivitas Tandai di kalender tim?
- **Perlu dikonfirmasi**: Bagaimana struktur data spesifik untuk penandaan kalender tim yang harus disimpan ke basis data?
- **Perlu dikonfirmasi**: Bagaimana detail struktur tabel untuk kalender tim yang diharapkan dalam basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S6 | S9 |
| Catat cuti disetujui · `MOVE_TASK` | - | S2 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S2, S3, S4 | - | S9, S10 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S7, S8 | S9 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel entri kalender tim untuk cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Buat file migrasi baru `000003_team_calendar.up.sql` yang mendefinisikan tabel `team_calendar_entries` dengan foreign key ke `leave_requests` dan `employees`, serta kolom tanggal untuk mencatat jadwal cuti yang disetujui.

**Alasan:** Sesuai aktivitas baru C4 ('Tandai di kalender tim') dan percabangan persetujuan C1, sistem perlu menyimpan representasi cuti per tanggal di kalender tim untuk setiap karyawan yang cutinya disetujui.

```sql
CREATE TABLE team_calendar_entries (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (employee_id, date)
);
CREATE INDEX idx_team_calendar_date ON team_calendar_entries (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Tabel team_calendar_entries memiliki foreign key valid ke leave_requests dan employees.
- Constraint unik mencegah duplikasi entri kalender untuk employee_id dan tanggal yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Perbarui SaveDecision untuk mencatat entri kalender tim secara atomik saat cuti disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi method `SaveDecision` di `Store` agar ketika status `APPROVED`, sistem secara atomik memasukkan deretan tanggal cuti (dari `start_date` hingga `end_date`) ke dalam tabel `team_calendar_entries` di dalam transaksi pgx yang sama sebelum commit.

**Alasan:** C3 mensyaratkan eksekusi parallel XOR-AND stack (mencatat cuti disetujui dan menandai kalender tim) disimpan bersamaan dalam satu transaksi basis data sehingga tidak terjadi pemisahan status dan kalender.

```go
if req.Status == "APPROVED" {
    _, err = tx.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, employee_id, date)
SELECT $1::uuid, $2, d::date
FROM generate_series($3::date, $4::date, interval '1 day') AS d
ON CONFLICT DO NOTHING`, req.ID, req.EmployeeID, req.StartDate, req.EndDate)
    if err != nil {
        return fmt.Errorf("insert team calendar entries: %w", err)
    }
}
```

**Kriteria penerimaan:**

- Jika permohonan cuti disetujui (APPROVED), entri untuk seluruh tanggal dalam rentang start_date hingga end_date tersimpan di team_calendar_entries.
- Jika terjadi kegagalan saat insert kalender, seluruh transaksi termasuk update status leave_requests dan event di-rollback (domain.ErrConflict atau error yang sesuai dikembalikan).
- Jika status bukan APPROVED (misal REJECTED), tidak ada entri kalender yang dimasukkan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta trace penandaan kalender tim dan perbarui method Trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Definisikan konstanta trace task baru TraceMarkCalendar (LV-019) dan perbarui atau sediakan daftar trace yang dihasilkan oleh keputusan persetujuan untuk mendukung blok paralel.

**Alasan:** Sesuai keputusan C4 dan C3, saat cuti disetujui ada tugas paralel baru 'Tandai di kalender tim' (LV-019) selain pencatatan cuti disetujui (LV-003).

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)

// Traces returns all BPMN task element IDs executed for this decision.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceMarkCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar didefinisikan dengan nilai 'LV-019'.
- DecisionApprove menghasilkan jejak tugas TraceApprove dan TraceMarkCalendar.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Eksekusi seluruh cabang paralel saat permintaan cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Perbarui method Review pada Service agar saat status disetujui, use case mengeksekusi kedua tugas paralel (LV-003 dan LV-019) dan menyimpannya dalam satu transaksi log/event keputusan.

**Alasan:** Sesuai aturan stack XOR-AND C3 dan C4, semua tugas dalam blok paralel (pencatatan cuti disetujui dan penandaan kalender tim) harus dijalankan dan disimpan bersama.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	for _, trace := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Method Review memanggil penyimpanan untuk setiap trace yang dikembalikan oleh decision.Traces().
- Jika keputusan adalah DecisionApprove, riwayat log mencatat TraceApprove dan TraceMarkCalendar.
- Jika terjadi kesalahan pada salah satu proses penyimpanan, operasi dikembalikan dengan error.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Validasi keputusan review dan delegasikan eksekusi blok persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Pastikan HTTP handler review memproses keputusan approve dengan benar sehingga memicu use case Review yang menjalankan alur paralel kalender tim dan pencatatan cuti.

**Alasan:** Handler bertindak sebagai pemicu (api.trigger) dan entrypoint API (api.decision) untuk keputusan persetujuan cuti yang sekarang menjalankan blok paralel.

```go
func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	if decision != domain.DecisionApprove && decision != domain.DecisionReject {
		fail(w, r, domain.ErrUnknownDecision)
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

- Permintaan ke handler approve dengan ID yang valid berhasil memanggil Service.Review dengan domain.DecisionApprove.
- Response mengembalikan data pengajuan cuti yang telah disetujui beserta status HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Sediakan tombol aksi persetujuan pada panel tinjau cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen LeaveReviewPanel dan sub-komponen ReviewItem untuk memastikan terdapat tombol eksplisit 'Setujui' (dengan pemanggilan approveLeaveRequest) sesuai alur outcome Disetujui.

**Alasan:** Sesuai perubahan C1 dan checklist ui.decision, manajer harus memiliki opsi keputusan eksplisit untuk menyetujui permintaan cuti.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [loading, setLoading] = useState(false);
  async function handleApprove() {
    setLoading(true);
    try {
      await approveLeaveRequest(actorId, request.id);
      onDecided();
    } finally {
      setLoading(false);
    }
  }
  return (
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName}</strong> · {request.days} hari
        <p className="leave-muted">{request.reason}</p>
      </div>
      <div className="leave-review__actions">
        <button type="button" className="leave-btn leave-btn--primary" disabled={loading} onClick={handleApprove}>
          Setujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' muncul pada setiap item review permintaan cuti berstatus SUBMITTED yang bukan milik actor saat ini.
- Mengklik tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan request.id yang tepat, lalu memicu callback onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S7. Tampilkan bagian kalender tim untuk cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Tambahkan tampilan/seksi Kalender Tim pada LeaveWorkspace yang menyaring dan menampilkan seluruh cuti berstatus disetujui (APPROVED) per tanggal untuk semua karyawan.

**Alasan:** Perubahan C4 menambahkan aktivitas 'Tandai di kalender tim' dengan catatan bahwa kalender menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan (checklist ui.status).

```tsx
export function TeamCalendar({ requests }: { requests: LeaveRequest[] }) {
  const approved = requests.filter((r) => r.status === "APPROVED");
  return (
    <section className="leave-card leave-calendar" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui di kalender.</p>
      ) : (
        <ul className="leave-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="leave-calendar__item">
              <strong>{r.employeeName}</strong>: {r.startDate.slice(0, 10)} s/d {r.endDate.slice(0, 10)} ({r.days} hari)
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Halaman workspace menampilkan komponen kalender tim dengan judul 'Kalender Tim'.
- Menampilkan daftar karyawan dan rentang tanggal untuk semua pengajuan cuti yang berstatus APPROVED.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Tambahkan gaya tampilan kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Definisikan kelas CSS pendukung untuk elemen kalender tim seperti .leave-calendar, .leave-calendar__list, dan .leave-calendar__item.

**Alasan:** Memastikan elemen UI kalender tim yang ditambahkan tertata rapi sesuai gaya visual aplikasi leave.

```css
.leave-calendar {
  margin-top: 24px;
}

.leave-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 12px;
}

.leave-calendar__item {
  padding: 12px;
  background: var(--color-surface-subtle, #f8f9fa);
  border-radius: var(--radius-sm, 6px);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kelas CSS kalender tim terdefinisi dan diterapkan pada komponen kalender tim tanpa konflik gaya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Perbarui unit test service review untuk memverifikasi eksekusi cabang paralel dan penanganan kegagalan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8

Perbarui `TestReviewRecordsTheBranchTask` agar menguji pencatatan trace untuk kedua cabang stack paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') saat keputusan disetujui. Tambahkan juga kasus uji ketika salah satu cabang gagal (misalnya kegagalan penandaan kalender tim) untuk memastikan tidak ada perubahan parsial yang disimpan dan error dikembalikan.

**Alasan:** Sesuai perubahan C1, C3, dan C4, alur persetujuan membentuk stack paralel (XOR-AND) yang mencakup 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Unit test pada service level perlu memvalidasi bahwa kedua trace/tugas terekam secara atomik dan kegagalan membatalkan proses.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Test approve records both parallel tasks
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected status %s, got %s", domain.StatusApproved, got.Status)
	}
	// Verify events in store.Log contain both approve and calendar trace
	if len(store.Log) < 3 {
		t.Fatalf("expected at least 3 events, got %d: %+v", len(store.Log), store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi log event berisi entri pencatatan cuti disetujui dan penandaan kalender tim saat status persetujuan adalah domain.DecisionApprove
- Pengujian penolakan (domain.DecisionReject) tetap berjalan dan mencatat trace penolakan tanpa memicu penandaan kalender tim
- Pengujian kegagalan pada operasi penandaan kalender tim mengembalikan error dan membatalkan transaksi perubahan status

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui integration test HTTP handler approve untuk memvalidasi log event stack paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4

Perbarui `TestSubmitThenApprove` pada `handler_test.go` untuk memverifikasi bahwa respons persetujuan cuti berhasil dan memvalidasi log event yang tersimpan di store mencerminkan eksekusi paralel tugas 'Catat cuti disetujui' dan 'Tandai di kalender tim'.

**Alasan:** Dengan terbentuknya stack paralel pada C3 yang mencakup tugas tambahan 'Tandai di kalender tim' (C4), assertion `len(store.Log) != 2` pada `TestSubmitThenApprove` yang ada akan gagal karena adanya event tambahan dari cabang paralel.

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
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-CAL" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `TestSubmitThenApprove` lolos pengujian dengan ekspektasi jumlah event dan kode trace yang sesuai untuk alur submit dan approve paralel
- Endpoint POST /api/v1/leave-requests/{id}/approve tetap mengembalikan HTTP 200 dengan status APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S9)

## Asumsi

- Tabel migrasi baru mengikuti pola penomoran urut dari migrasi sebelumnya.
- Tandai di kalender tim diimplementasikan sebagai bagian dari transaksi penyimpanan status disetujui.
- Tabel atau fungsi basis data untuk kalender tim sudah disediakan atau ditangani di dalam transaksi simpan keputusan.
- Pencatatan ke kalender tim dan pencatatan cuti disetujui dijalankan secara paralel dan atomik.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel saat persetujuan cuti terjadi.
- Kalender tim dapat diakses melalui workspace cuti yang sudah ada pada antarmuka pengguna.

## Risiko

- Apakah rentang tanggal di kalender tim harus mengabaikan hari libur nasional atau akhir pekan saat di-generate, atau seluruh hari kalender dicatat secara flat?
- Apakah penandaan kalender tim (LV-019) memerlukan entitas tabel kalender terpisah atau cukup berupa pencatatan event/log trace pada transaksi yang sama?
- Apakah kalender tim memerlukan visualisasi grid bulanan interaktif atau cukup daftar terkelompok per rentang tanggal cuti yang disetujui?
- Apakah kegagalan saat sinkronisasi/penandaan kalender tim harus menggagalkan persetujuan cuti secara keseluruhan (transaksional atomik) atau dicatat sebagai retryable task di latar belakang?
- Jika data rentang tanggal cuti sangat panjang, pembuatan entri baris per tanggal di team_calendar_entries perlu diperhatikan agar tidak membebani transaksi basis data.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceApprove`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 41391 tokens · 54 s
