# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:08 UTC

## Ringkasan

Rencana ini mencakup penambahan aktivitas sistem 'Tandai di kalender tim' (LV-019) saat permohonan cuti disetujui, mencakup migrasi basis data, pembaruan usecase trace, endpoint handler, antarmuka tampilan kalender tim di frontend, gaya CSS, serta unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas 'Tandai di kalender tim' memerlukan entri event terpisah pada tabel leave_events atau cukup diwakili oleh status disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2 | - | S7 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | - | - | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S5, S6 | S7 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk memperbarui status dan constraint terkait kalender tim

**CREATE** `backend/migrations/000003_add_calendar_task.up.sql` · disimpulkan · 95%

Menambahkan file migrasi 000003_add_calendar_task.up.sql untuk memperbarui check constraint pada tabel leave_requests agar mendukung status transisi baru atau status operasional yang relevan bila diperlukan, atau menambahkan indeks/kolom penanda sinkronisasi kalender tim.

**Alasan:** Sesuai keputusan analis dan perubahan alur C1-C3, penambahan aktivitas sistem 'Tandai di kalender tim' memerlukan penyesuaian skema di database jika ada status baru atau field pendukung sebelum/sesudah cuti disetujui.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN IF NOT EXISTS calendar_marked_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_calendar_task.up.sql berhasil dieksekusi tanpa error terhadap schema saat ini
- Kolom calendar_marked_at atau status terkait tersedia pada tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Tambahkan konstanta trace tugas LV-019 dan perbarui penanganan cabang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Tambahkan konstanta TraceCalendar dengan nilai 'LV-019' untuk merepresentasikan tugas 'Tandai di kalender tim' pada diagram BPMN. Pastikan konstanta dan pemetaan trace untuk tugas persetujuan selaras dengan tugas otomatisasi kalender.

**Alasan:** Sesuai keputusan analis untuk C3 [usecase.automation] dan C1 [usecase.branch], tugas otomatis LV-019 perlu didefinisikan dalam domain untuk pelacakan jejak eksekusi (trace) aktivitas sistem.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' didefinisikan dan dapat diakses dari package domain.
- Kode domain terkompilasi tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Catat eksekusi event tugas LV-019 saat permintaan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1

Perbarui method Review pada Service untuk memicu pencatatan trace LV-019 (penandaan kalender tim otomatis) setelah keputusan persetujuan berhasil disimpan.

**Alasan:** Sesuai checklist state.transition dan C3, sistem harus mencatat event tugas LV-019 saat alur persetujuan dijalankan.

```go
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, domain.TraceCalendar); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Ketika decision bernilai DecisionApprove, event TraceCalendar tercatat.
- Ketika decision bernilai DecisionReject, event TraceCalendar tidak tercatat.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Pastikan handler HTTP memicu alur persetujuan dan automasi kalender

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S2, S3

Periksa dan pertahankan delegasi pemanggilan h.review dengan domain.DecisionApprove pada endpoint approve agar mengeksekusi automasi penandaan kalender melalui usecase service.

**Alasan:** Sesuai checklist api.trigger, endpoint approve menjadi pemicu (trigger) langsung dari langkah peninjauan untuk mengeksekusi usecase service yang menangani automasi kalender tim.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- HTTP POST ke endpoint persetujuan memanggil Service.Review dengan DecisionApprove.
- Response mengembalikan HTTP 200 dan data permohonan yang disetujui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S5. Tampilkan bagian kalender tim untuk cuti yang telah disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S4

Perbarui LeaveWorkspace untuk menyaring permintaan cuti dengan status disetujui ('APPROVED') bagi seluruh karyawan dan render daftar/bagian kalender tim per tanggal di antarmuka.

**Alasan:** Sesuai aktivitas baru C3 'Tandai di kalender tim', diagram mencatat bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan. Bagian ini memenuhi checklist ui.status.

```tsx
      const approvedLeaves = requests.filter((r) => r.status === "APPROVED");

      return (
        <main className="leave-page">
          {/* ... existing header and forms ... */}
          <section className="leave-card leave-calendar" aria-labelledby="leave-calendar-title">
            <h2 id="leave-calendar-title">Kalender Tim (Cuti Disetujui)</h2>
            {approvedLeaves.length === 0 ? (
              <p className="leave-muted">Belum ada cuti yang disetujui.</p>
            ) : (
              <ul className="leave-calendar__list">
                {approvedLeaves.map((item) => {
                  const emp = employees.find((e) => e.id === item.employeeId);
                  return (
                    <li key={item.id} className="leave-calendar__item">
                      <strong>{emp ? emp.name : item.employeeId}</strong>: {item.startDate} s/d {item.endDate}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </main>
      );
```

**Kriteria penerimaan:**

- Bagian kalender tim menampilkan seluruh permohonan cuti yang berstatus 'APPROVED'.
- Nama karyawan dan rentang tanggal (mulai s/d selesai) ditampilkan secara jelas untuk setiap cuti yang disetujui.
- Pesan kosong ('Belum ada cuti yang disetujui.') muncul apabila tidak ada data berstatus 'APPROVED'.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S6. Tambahkan gaya tampilan kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Tambahkan selector CSS untuk kelas .leave-calendar, .leave-calendar__list, dan .leave-calendar__item agar konsisten dengan kartu dan tata letak leave-card.

**Alasan:** Komponen kalender tim yang baru ditambahkan di leave-workspace.tsx membutuhkan aturan visual CSS yang selaras dengan kelas desain eksisting.

```css
.leave-calendar {
  margin-top: 24px;
}

.leave-calendar__list {
  list-style: none;
  padding: 0;
  margin: 12px 0 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-calendar__item {
  padding: 8px 12px;
  background: var(--color-surface, #fff);
  border: 1px solid var(--color-border, #e2e8f0);
  border-radius: 6px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Item kalender tim tersusun dengan rapi dengan border dan margin konsisten.
- Tidak terdapat konflik gaya dengan elemen leave-card lainnya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S7. Perbarui TestReviewRecordsTheBranchTask untuk mencakup alur tugas LV-019 pada persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Modifikasi fungsi pengujian TestReviewRecordsTheBranchTask di service_test.go untuk memvalidasi bahwa saat persetujuan (approve), alur cabang yang baru dan eksekusi tugas otomatis 'Tandai di kalender tim' (LV-019) tercatat ke dalam log trace event.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 serta checklist test.branches dan test.flow, pengujian unit usecase/service harus memverifikasi bahwa cabang persetujuan dan task otomatis LV-019 tercatat dengan benar pada store log saat review bernilai Disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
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
			t.Fatalf("%s: got status %s want %s", c.decision, got.Status, c.status)
		}
		for i, trace := range c.traces {
			if store.Log[1+i].Trace != trace {
				t.Fatalf("%s: at event %d got %s want %s", c.decision, 1+i, store.Log[1+i].Trace, trace)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestReviewRecordsTheBranchTask berjalan sukses (pass).
- Persetujuan cuti menghasilkan status StatusApproved dan memverifikasi trace domain.TraceApprove serta LV-019 pada store log.
- Penolakan cuti tetap berjalan dan menghasilkan trace domain.TraceReject tanpa memanggil LV-019.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka untuk tombol setujui sudah ada dan tidak memerlukan opsi keputusan baru di luar yang sudah didukung.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung 'approve' dan 'reject' sehingga tidak ada nilai baru yang perlu ditambahkan pada API.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S7)

## Asumsi

- Perubahan alur proses pada tugas 'Tinjau permintaan cuti' menggunakan struktur keputusan 'setujui' yang sudah ada pada sistem backend.
- Tugas LV-019 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem segera setelah manajer menyetujui permintaan cuti.
- Kalender tim menggunakan data dari permintaan cuti dengan status APPROVED.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan status transisi eksplisit baru di dokumen cuti (misalnya 'SCHEDULED') atau hanya status penanda kolom (calendar_marked_at) sementara status akhir tetap 'APPROVED'?
- Apakah tugas otomatis 'Tandai di kalender tim' memerlukan integrasi ke penyedia kalender pihak ketiga atau cukup dicatat sebagai event status internal dalam database?
- Apakah penanganan kegagalan untuk 'Tandai di kalender tim' (LV-019) membatalkan seluruh transaksi persetujuan cuti atau dicatat secara asinkron/retry?
- Potensi perbedaan urutan eksekusi tugas otomatis jika proses pencatatan cuti disetujui dan penandaan kalender tidak diurutkan sesuai aliran BPMN yang diperbarui.

## Temuan reviewer lain

- **medium** (S1): Langkah S1 belum secara spesifik mendefinisikan perubahan skema apa yang dibutuhkan (kolom flag sinkronisasi, status baru, atau constraint). Pastikan tidak menambahkan status baru secara sepihak jika bisnis/BPMN tidak mendefinisikan status baru.
- **low** (S2, S3): Perubahan C2 ('Catat cuti disetujui' yang dipindahkan posisinya) belum secara eksplisit dirinci urutan eksekusinya relatif terhadap tugas sistem kalender tim di lapisan usecase.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a style step cannot address this checklist item (`ui.status`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 7 calls · 29987 tokens · 27 s
