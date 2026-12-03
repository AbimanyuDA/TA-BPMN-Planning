# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:13 UTC

## Ringkasan

Rencana ini menambahkan alur persetujuan cuti baru (Disetujui) pada tinjauan cuti, penandaan otomatis pada kalender tim (LV-019), serta pembaruan antarmuka dan basis data terkait. Perlu diperjelas mekanisme pemanggilan pemicu API/pekerjaan otomatis kalender dan penanganan tugas 'Catat cuti disetujui' (C2).

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pemicu untuk tugas otomatis 'Tandai di kalender tim' (LV-019) belum ditentukan secara konsisten pada lapisan API/arsitektur trigger (apakah melalui event, background job, atau endpoint trigger khusus) sesuai dengan checklist item api.trigger.
- **Belum ada langkahnya**: What triggers it: a call from the previous step, a job or an event (untuk: Added "Tandai di kalender tim" (Sistem).)
- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan tabel database terpisah atau cukup dikueri langsung dari tabel leave_requests dengan status APPROVED?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S2, S3, S4 | S5 | S7 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3 | S6 | S7 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi view atau tabel pendukung kalender tim untuk cuti disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan berkas migrasi baru backend/migrations/000003_team_calendar.up.sql yang membuat view team_calendar_entries untuk memproyeksikan rentang tanggal cuti karyawan yang berstatus 'APPROVED' agar mempermudah query kalender tim per tanggal.

**Alasan:** Sesuai keputusan analis untuk C3 dan catatan diagram bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan. Mengikuti pola penamaan migrasi setelah 000002_demo_employees.

```sql
CREATE OR REPLACE VIEW team_calendar_entries AS
SELECT
    r.id AS request_id,
    r.employee_id,
    e.name AS employee_name,
    d::date AS calendar_date
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id
CROSS JOIN LATERAL generate_series(r.start_date::timestamp, r.end_date::timestamp, interval '1 day') AS d
WHERE r.status = 'APPROVED';

CREATE INDEX IF NOT EXISTS idx_leave_requests_approved_dates ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- File backend/migrations/000003_team_calendar.up.sql dapat dieksekusi tanpa sintaks error pada PostgreSQL.
- Query ke team_calendar_entries mengembalikan satu baris per tanggal cuti per karyawan hanya untuk request berstatus 'APPROVED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Tambahkan konstanta trace penandaan kalender dan validasi status keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Tambahkan konstanta TraceCalendar (LV-019) untuk tugas otomatis 'Tandai di kalender tim'. Pastikan domain.Decide memvalidasi transisi status ke StatusApproved saat decision adalah DecisionApprove dan memeriksa guard reviewer manager serta bukan pengajuan mandiri.

**Alasan:** Sesuai perubahan C1 dan C3 serta keputusan analis, elemen BPMN LV-019 perlu dicatat pada trace event dan domain harus mendukung status approved serta guard terkait.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

func (d Decision) Trace() string {
	if d == DecisionApprove {
		return TraceApprove
	}
	return TraceReject
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' didefinisikan
- domain.Decide mengembalikan LeaveRequest dengan status StatusApproved jika keputusan DecisionApprove
- domain.Decide menolak dengan ErrForbidden jika role bukan manager, dan ErrSelfReview jika reviewer sama dengan pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Picukan penandaan kalender tim secara langsung saat peninjauan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Perbarui method Review pada Service agar setelah menyimpan keputusan persetujuan cuti (TraceApprove / LV-003), service langsung mengeksekusi panggilan sinkron (in-process direct call / trigger) untuk menyimpan event otomatis penandaan kalender tim (TraceCalendar / LV-019) sebelum mengembalikan hasil.

**Alasan:** Mengimplementasikan mekanisme pemicu LV-019 (api.trigger) yang dipicu langsung secara berurutan oleh alur review cuti ketika persetujuan berhasil, tanpa memerlukan event broker eksternal.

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

- Pencatatan trace LV-019 dipanggil secara otomatis dan sinkron saat decision == domain.DecisionApprove
- Jika decision == domain.DecisionReject, trace LV-019 tidak dicatat
- Kegagalan pencatatan kalender mengembalikan error dan membatalkan hasil akhir Review

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Verifikasi dan hubungkan endpoint HTTP approve dengan penanganan use case

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3

Pastikan HTTP handler approve meneruskan permintaan ke method review dengan parameter domain.DecisionApprove, memicu alur persetujuan dan trace kalender di use case.

**Alasan:** Memenuhi checklist api.decision untuk memastikan HTTP adapter mengekspos aksi approve yang valid.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint approve berhasil memproses request dan memanggil Service.Review dengan domain.DecisionApprove
- Mengembalikan status HTTP 200 dengan payload data hasil keputusan jika berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S5. Sediakan tombol aksi persetujuan pada ReviewItem dalam panel tinjau cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S4

Perbarui ReviewItem pada komponen LeaveReviewPanel untuk menyertakan tombol aksi 'Setujui' yang memanggil API persetujuan cuti dan memicu callback onDecided setelah selesai.

**Alasan:** Sesuai keputusan analis dan perubahan C1 [ui.decision], pengambil keputusan memerlukan opsi antarmuka untuk menyetujui permintaan cuti.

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
    <li className="leave-review-item">
      <div>
        <p className="leave-review-item__title">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{request.reason}</p>
      </div>
      <div className="leave-review-item__actions">
        <button type="button" disabled={submitting} onClick={handleApprove}>
          Setujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol dengan label 'Setujui' tersedia pada setiap item permintaan cuti yang menunggu persetujuan.
- Mengklik tombol 'Setujui' memanggil fungsi approveLeaveRequest dengan parameter actorId dan request.id yang tepat.
- Callback onDecided dieksekusi setelah proses persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S6. Tampilkan bagian kalender tim untuk cuti yang disetujui pada workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S2, S3

Tambahkan elemen UI kalender tim di LeaveWorkspace yang menyaring dan menampilkan daftar cuti berstatus 'APPROVED' per rentang tanggal untuk seluruh karyawan.

**Alasan:** Sesuai perubahan C3 [ui.status] dan catatan diagram, kalender tim harus menampilkan informasi cuti yang sudah disetujui per tanggal untuk semua karyawan.

```tsx
const approvedRequests = requests.filter((r) => r.status === "APPROVED");

return (
  <main className="leave-page">
    {/* ... header ... */}
    <div className="leave-grid">
      {/* ... panel pengajuan & review ... */}
      <section className="leave-card" aria-labelledby="team-calendar-title">
        <h2 id="team-calendar-title">Kalender Tim</h2>
        {approvedRequests.length === 0 ? (
          <p className="leave-muted">Belum ada cuti yang disetujui.</p>
        ) : (
          <ul className="leave-calendar-list">
            {approvedRequests.map((item) => (
              <li key={item.id} className="leave-calendar-item">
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

- Bagian 'Kalender Tim' ditampilkan pada halaman antarmuka /cuti.
- Hanya permintaan cuti dengan status APPROVED yang muncul di dalam daftar kalender tim.
- Setiap entri cuti menampilkan nama karyawan serta rentang tanggal mulai dan selesai.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S7. Perbarui unit test service review untuk memverifikasi jejak tugas otomatis kalender pada persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Sesuaikan `TestReviewRecordsTheBranchTask` di `service_test.go` untuk memverifikasi trace task otomatis yang ditambahkan/dieksekusi saat persetujuan cuti (misalnya penambahan jejak otomatis LV-019 untuk kalender tim), serta memastikan urutan event pada store log sesuai dengan alur baru.

**Alasan:** Sesuai keputusan analis untuk checklist test.branches dan test.flow, pengujian pada service review perlu menguji cabang keputusan persetujuan dan verifikasi pencatatan tugas otomatis kalender tim saat permohonan disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi cabang persetujuan merekam trace keputusan dan trace otomatis kalender (LV-019)
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("approve: unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected status %s, got %s", domain.StatusApproved, got.Status)
	}
	// Memastikan trace persetujuan dan trace otomatis kalender tercatat di store log
	hasCalendarTrace := false
	for _, ev := range store.Log {
		if ev.Trace == "LV-019" {
			hasCalendarTrace = true
			break
		}
	}
	if !hasCalendarTrace {
		t.Fatalf("expected calendar event LV-019 in log, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Test `TestReviewRecordsTheBranchTask` berhasil dijalankan (`go test ./backend/internal/leave/application/...`).
- Log event pada store mencatat event tugas otomatis 'Tandai di kalender tim' (LV-019) ketika keputusan adalah approve.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: belum ditangani
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S7)

## Asumsi

- Keputusan setujui tidak memerlukan catatan wajib, berbeda dengan penolakan.
- Tugas LV-019 dijalankan secara otomatis oleh sistem di latar belakang setelah cuti disetujui.
- Kalender tim menampilkan data berdasarkan permintaan cuti yang berstatus APPROVED.

## Risiko

- Apakah entri kalender tim perlu disimpan sebagai tabel terpisah yang diisi melalui event/pekerjaan latar belakang saat status berubah menjadi 'APPROVED', atau cukup diproyeksikan secara dinamis melalui view dari tabel leave_requests?
- Apakah tugas otomatis 'Tandai di kalender tim' (LV-019) perlu memanggil integrasi layanan eksternal (misal Google Calendar/Outlook) atau cukup berupa pencatatan event internal di store?
- Format visual kalender (tampilan grid bulanan vs daftar tanggal) belum dispesifikasikan dalam diagram BPMN selain catatan deskriptif daftar cuti per tanggal.
- Panggilan sinkron langsung pada service.go::Review untuk menandai kalender tim dapat menimbulkan masalah reliabilitas transaksi jika penyimpanan log kalender gagal setelah status cuti disetujui.
- Perubahan posisi tugas 'Catat cuti disetujui' dapat menyebabkan inkonsistensi riwayat trace jika urutan eksekusi tidak diuji secara menyeluruh.

## Temuan reviewer lain

- **medium** (S2, S3): Perubahan C2 (MOVE_TASK untuk 'Catat cuti disetujui') tidak memiliki langkah implementasi yang secara eksplisit memindahkan dan memvalidasi urutan eksekusi tugas pencatatan tersebut di use case atau domain.

## Dibuang oleh validator

- item: a usecase step cannot address this checklist item (`api.trigger`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 9 calls · 37252 tokens · 101 s
