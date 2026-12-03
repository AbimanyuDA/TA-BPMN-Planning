# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:09 UTC

## Ringkasan

Rencana ini menambahkan penanganan untuk tugas sistem baru 'Tandai di kalender tim' (LV-019) saat permohonan cuti disetujui, mencakup migrasi database, konstanta trace domain, orkestrasi di service review, pembaruan UI kalender tim, serta unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Perubahan C2 (MOVE_TASK: 'Catat cuti disetujui') tidak ditangani sama sekali dalam langkah-langkah implementasi. Urutan pemanggilan atau eksekusi antara 'Catat cuti disetujui' dan tugas baru 'Tandai di kalender tim' belum diatur secara eksplisit.
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk kalender tim yang menampilkan cuti yang sudah disetujui per tanggal?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5 | S6 | S7 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung pencatatan event penandaan kalender tim

**CREATE** `backend/migrations/000003_calendar_event_support.up.sql` · disimpulkan · 90%

Menambahkan migrasi baru setelah 000002_demo_employees untuk mendukung pencatatan event/metadata baru pada penandaan kalender tim. Karena leave_events mengikat actor_id ke employees (id), dan 'Tandai di kalender tim' dilakukan oleh Sistem, pastikan relasi atau kolom mendukung entitas sistem atau membuat akun sistem default jika dibutuhkan, atau melonggarkan actor_id jika diperlukan untuk aktor sistem.

**Alasan:** Sesuai keputusan analis C3 dan aturan migrasi, schema changes harus dibuat pada file migrasi baru (000003) dan tidak mengubah migrasi lama 000001_leave_requests.up.sql.

```sql
ALTER TABLE leave_events ALTER COLUMN actor_id DROP NOT NULL;
-- Atau menambahkan entitas sistem ke employees jika dibutuhkan
INSERT INTO employees (id, name, role) VALUES ('system', 'System', 'employee') ON CONFLICT DO NOTHING;
```

**Kriteria penerimaan:**

- File migrasi backend/migrations/000003_calendar_event_support.up.sql dapat dieksekusi tanpa error.
- Aktivitas otomatis sistem dapat mencatat riwayat event ke tabel leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk dukungan event kalender

**CREATE** `backend/migrations/000003_calendar_event_support.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback untuk perubahan skema migrasi 000003.

**Alasan:** Setiap file migrasi up membutuhkan file migrasi down yang sesuai dalam struktur migrasi proyek.

```sql
DELETE FROM employees WHERE id = 'system';
ALTER TABLE leave_events ALTER COLUMN actor_id SET NOT NULL;
```

**Kriteria penerimaan:**

- File migrasi backend/migrations/000003_calendar_event_support.down.sql dapat dieksekusi dan mengembalikan perubahan skema.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S3. Definisikan konstanta trace BPMN untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1, S2

Tambahkan konstanta TraceMarkCalendar dengan nilai 'LV-019' ke dalam blok trace BPMN di domain/leave_request.go agar setiap pencatatan log event merujuk ke elemen BPMN tugas otomatis 'Tandai di kalender tim'.

**Alasan:** Sesuai dengan konvensi penelusuran BPMN pada domain (E17), setiap aktivitas memiliki konstanta trace (misal TraceSubmit LV-001, TraceApprove LV-003). Penambahan aktivitas baru LV-019 memerlukan pendefinisian konstanta TraceMarkCalendar.

```go
const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceMarkCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceMarkCalendar terdefinisi di package domain dengan nilai 'LV-019'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Jalankan otomatisasi penandaan kalender tim saat cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Di dalam method Review pada Service, setelah keputusan persetujuan berhasil disimpan (SaveDecision), jalankan langkah otomatisasi penandaan kalender tim dengan mencatat event TraceMarkCalendar (LV-019) jika keputusan adalah DecisionApprove.

**Alasan:** Sesuai aktivitas otomatis 'Tandai di kalender tim' (LV-019) yang terjadi setelah cuti disetujui (C3), use case bertanggung jawab mengorkestrasi pencatatan tugas otomatis tersebut setelah SaveDecision berhasil dilakukan.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceMarkCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika keputusan adalah DecisionApprove, tugas TraceMarkCalendar (LV-019) dicatat pada riwayat event permintaan cuti.
- Ketika keputusan adalah DecisionReject, TraceMarkCalendar tidak dijalankan atau dicatat.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Trigger penandaan kalender tim melalui endpoint approve permintaan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Tegaskan pemicu (trigger) eksekusi tugas penandaan kalender tim: panggilan POST /leave-requests/{id}/approve oleh manajer memicu Service.Review secara sinkron. Dokumentasikan dan pastikan alur HTTP handler meneruskan keputusan DecisionApprove ke layer use case yang kemudian mengeksekusi otomatisasi kalender tim.

**Alasan:** Menjawab checklist api.trigger untuk LV-019: tugas penandaan kalender tim dipicu secara langsung (sinkron) oleh pemanggilan endpoint persetujuan cuti (approve) dari handler HTTP yang meneruskannya ke usecase Review.

```go
// approve triggers the review workflow with DecisionApprove,
// which automatically triggers the calendar marking task (LV-019).
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint POST persetujuan cuti meneruskan permintaan ke Service.Review dengan DecisionApprove sebagai pemicu alur otomatisasi kalender tim.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tampilkan bagian kalender tim untuk cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan visualisasi atau daftar kalender tim pada komponen LeaveWorkspace yang menampilkan daftar cuti berstatus disetujui (APPROVED) per tanggal untuk semua karyawan.

**Alasan:** Sesuai keputusan analis untuk C3 (ui.status) dan catatan diagram BPMN bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

```tsx
const approvedRequests = requests.filter((r) => r.status === "APPROVED");

return (
  <main className="leave-page">
    {/* ... header and existing layout ... */}
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approvedRequests.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui.</p>
      ) : (
        <ul className="leave-calendar-list">
          {approvedRequests.map((req) => (
            <li key={req.id}>
              <strong>{req.employeeName ?? req.employeeId}</strong>: {req.startDate} s/d {req.endDate} ({req.reason})
            </li>
          ))}
        </ul>
      )}
    </section>
  </main>
);
```

**Kriteria penerimaan:**

- Bagian 'Kalender Tim' muncul pada halaman LeaveWorkspace (/cuti).
- Hanya permintaan cuti dengan status APPROVED yang ditampilkan dalam daftar kalender tim.
- Jika belum ada cuti yang disetujui, teks 'Belum ada cuti yang disetujui.' ditampilkan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S7. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan tugas LV-019 saat disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Sesuaikan assertion di TestReviewRecordsTheBranchTask agar memastikan trace task LV-019 ('Tandai di kalender tim') terekam di store event log ketika permintaan cuti disetujui.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], pengujian unit pada service_test.go harus memastikan aktivitas otomatis Tandai di kalender tim (LV-019) dieksekusi dan dicatat saat cuti berstatus Disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, "LV-019"},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Pengujian unit TestReviewRecordsTheBranchTask berjalan sukses tanpa error.
- Saat branch DecisionApprove dijalankan, store.Log memuat trace task 'LV-019'.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan status baru atau guard state tambahan pada tingkat database atau entitas selain dari status APPROVED yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk tombol setujui sudah ada pada panel peninjauan cuti dan tidak memerlukan opsi keputusan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk persetujuan cuti sudah ada dan menggunakan keputusan setujui yang sama.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Cabang logika untuk keputusan setujui sudah terimplementasi di dalam domain dan use case.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang setujui sudah tercakup dalam pengujian unit yang ada.)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S7)

## Asumsi

- Perubahan C1 dan C3 (penambahan tugas sistem 'Tandai di kalender tim') ditangani oleh perubahan proses lain pada lapisan backend/frontend yang berkaitan dengan kalender.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem segera setelah keputusan 'Setujui' dicatat.

## Risiko

- Apakah tugas sistem 'Tandai di kalender tim' memerlukan status dokumen baru pada leave_requests (seperti CALENDAR_MARKED) atau status tetap APPROVED dan hanya mencatat entri riwayat pada leave_events?
- Apakah penandaan kalender tim memerlukan integrasi API kalender eksternal atau hanya pencatatan event log internal?
- Apakah kalender tim memerlukan komponen interaktif tampilan tanggal bulanan (full calendar) atau cukup daftar entri cuti yang disetujui per tanggal?
- Bagaimana penanganan kegagalan jika service kalender eksternal atau penyimpanan kalender gagal menandai tanggal cuti (apakah membatalkan persetujuan atau dicatat sebagai retry task)?
- Apakah penandaan kalender tim (LV-019) memerlukan integrasi dengan layanan/sistem kalender eksternal atau cukup pencatatan event log internal?
- Jika actor_id dilonggarkan tanpa validasi yang tepat, integritas referensial log riwayat event cuti bisa terganggu jika diisi data sembarangan.
- Perubahan urutan proses pada C2 yang terlewat berpotensi memicu urutan eksekusi event log yang tidak sesuai dengan alur BPMN terbaru.

## Temuan reviewer lain

- **medium** (S1): Pada S1, rencana masih ambigu mengenai cara penanganan aktor 'Sistem' pada kolom actor_id di leave_events (apakah membuat akun sistem default atau membuat kolom nullable), yang dapat menyebabkan inkonsistensi foreign key.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceMarkCalendar`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 9 calls · 35621 tokens · 92 s
