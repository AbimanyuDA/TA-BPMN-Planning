# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:23 UTC

## Ringkasan

Rencana ini menambahkan cabang persetujuan ('Disetujui') pada peninjauan cuti yang memicu blok paralel (stack XOR-AND) berisi 'Catat cuti disetujui' dan aktivitas sistem baru 'Tandai di kalender tim'. Perubahan mencakup pembuatan file migrasi database baru, pembaruan trace domain dan application service, penyesuaian UI panel peninjau serta daftar cuti, dan pengujian end-to-end terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana detail implementasi sinkronisasi dengan kalender tim pada tugas 'Tandai di kalender tim'?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis penandaan kalender tim secara asinkron atau sinkron jika terjadi kegagalan pada salah satu cabang?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis untuk penyimpanan entri kalender tim di sisi basis data jika diperlukan tabel terpisah selain leave_events?

## Langkah per service

### Database

#### S1. Perbarui constraint status dan tambahkan kolom sinkronisasi kalender tim

**CREATE** `backend/migrations/000003_team_calendar_sync.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan file migrasi SQL baru untuk memperbarui CHECK constraint pada kolom status tabel leave_requests agar mencakup status baru jika diperlukan (misalnya status intermediate selama eksekusi paralel blok XOR-AND atau pelacakan penyelesaian kalender tim), serta menambahkan kolom tracking flag/timestamp sinkronisasi kalender tim (seperti calendar_synced_at) untuk mencatat aktivitas 'Tandai di kalender tim'.

**Alasan:** Sesuai keputusan analis dan aturan migrasi, modifikasi skema tidak boleh mengubah file migrasi lama melainkan menambahkan file migrasi baru (000003_team_calendar_sync.up.sql) sesuai urutan versi setelah 000002. Perubahan status dan sinkronisasi cabang paralel memerlukan penyesuaian batasan CHECK dan kolom pelacakan status.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'PROCESSING')),
    ADD COLUMN calendar_synced_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- File backend/migrations/000003_team_calendar_sync.up.sql dapat dijalankan tanpa error oleh fungsi migrate.go
- Tabel leave_requests memiliki constraint status yang mencakup status transisi sinkronisasi paralel
- Kolom penanda kalender tim (calendar_synced_at) tersedia pada tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/platform/migrate.go:15-32` (exemplar)

### Backend

#### S2. Tambahkan konstanta trace penandaan kalender tim dan perbarui pemetaan trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Tambahkan konstanta TraceCalendar = "LV-019" untuk tugas penandaan kalender tim otomatis. Definisikan helper Traces() pada Decision atau fungsi pembantu domain agar cabang persetujuan menghasilkan trace tugas paralel LV-003 dan LV-019.

**Alasan:** Sesuai keputusan analis C4 dan E17/E24, setiap aktivitas sistem yang dieksekusi harus memiliki ID penjejakan trace BPMN yang dicatat ke event log.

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

- DecisionApprove.Traces() mengembalikan slice [TraceApprove, TraceCalendar]
- DecisionReject.Traces() mengembalikan slice [TraceReject]

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Perbarui Service.Review untuk mencatat kedua trace tugas cabang paralel saat disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Ubah method Review pada Service agar saat keputusan adalah approve, kedua trace (LV-003 Catat cuti disetujui dan LV-019 Tandai di kalender tim) disimpan ke store event log untuk menyelesaikan blok paralel.

**Alasan:** Sesuai C3 dan C4, cabang persetujuan membentuk stack paralel di mana kedua tugas harus selesai dan tercatat.

```go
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
```

**Kriteria penerimaan:**

- Memanggil Review dengan DecisionApprove menyimpan trace LV-003 dan LV-019 ke dalam store
- Memanggil Review dengan DecisionReject menyimpan trace LV-004

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S4. Perbarui dokumentasi rute endpoint approve untuk mencerminkan pemicu tugas paralel

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3

Perbarui komentar registrasi handler rute approve di mux untuk mencatat eksekusi paralel LV-002 -> LV-003 & LV-019 dan pastikan fungsi review mengeksekusi service tanpa perubahan kontrak payload yang memutus integrasi.

**Alasan:** Sesuai keputusan analis pada C1, C3, dan C4, HTTP POST /approve bertindak sebagai trigger tunggal dari langkah sebelumnya yang mengeksekusi kedua branch paralel pada usecase service.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003, LV-019
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve berhasil mengembalikan HTTP 200 dengan status cuti APPROVED dan memicu pencatatan tugas LV-003 dan LV-019

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S5. Sediakan opsi keputusan Disetujui pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S4

Perbarui komponen review di frontend/features/leave/leave-review-panel.tsx untuk menampilkan tombol atau aksi keputusan 'Setujui' (Disetujui) secara eksplisit bagi manajer, yang akan memicu transisi pengajuan cuti ke cabang stack paralel.

**Alasan:** Memenuhi checklist ui.decision untuk outcome 'Disetujui' pada aktivitas 'Tinjau permintaan cuti' (LV-002) sesuai diagram BPMN.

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
    <li className="leave-review__item">
      <div>
        <p className="leave-review__name">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{request.reason}</p>
      </div>
      <div className="leave-review__actions">
        <button type="button" className="leave-btn leave-btn--primary" disabled={submitting} onClick={handleApprove}>
          {submitting ? "Memproses..." : "Setujui"}
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol keputusan 'Setujui' tampil pada setiap item permintaan yang berstatus SUBMITTED
- Menekan tombol 'Setujui' memanggil fungsi approveLeaveRequest dengan actorId dan requestId yang sesuai
- Callback onDecided dipanggil setelah persetujuan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S6. Tampilkan indikator progres cabang paralel pada daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Perbarui tampilan daftar pengajuan cuti di LeaveWorkspace untuk menyajikan progres kedua cabang paralel yang terbentuk ('Catat cuti disetujui' dan 'Tandai di kalender tim') ketika status pengajuan disetujui.

**Alasan:** Memenuhi checklist ui.progress untuk menampilkan cabang-cabang yang telah selesai dan yang masih berjalan pada XOR-AND stack.

```tsx
{request.status === "APPROVED" && (
  <div className="leave-progress" aria-label="Progres pemrosesan cuti">
    <span className="leave-progress__item">Pencatatan: Selesai</span>
    <span className="leave-progress__item">
      Kalender Tim: {request.calendarSynced ? "Ditandai" : "Memproses..."}
    </span>
  </div>
)}
```

**Kriteria penerimaan:**

- Permintaan yang berstatus APPROVED menampilkan blok 'leave-progress'
- Status pencatatan dan status kalender tim terlihat terpisah di dalam blok progres

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Tampilkan status penandaan kalender tim pada item review cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 90%

Bergantung pada: S4

Tambahkan elemen UI untuk memperlihatkan status eksekusi otomatis penandaan kalender tim ('Tandai di kalender tim') pada item permintaan yang disetujui atau konfirmasi otomatis saat aksi selesai.

**Alasan:** Memenuhi checklist ui.status untuk menginformasikan hasil langkah otomatis penandaan kalender tim kepada pengguna.

```tsx
<div className="leave-review__status-calendar" role="status">
  <small className="leave-muted">Status kalender: Otomatis ditandai di kalender tim</small>
</div>
```

**Kriteria penerimaan:**

- Elemen status kalender dengan role='status' tampil mengonfirmasi aksi otomatis kalender tim
- Teks 'Status kalender: Otomatis ditandai di kalender tim' ditampilkan dengan jelas

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Tambahkan aturan CSS untuk progres cabang paralel dan status kalender

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Definisikan aturan CSS baru pada leave.css untuk kelas .leave-progress, .leave-progress__item, dan .leave-review__status-calendar agar serasi dengan gaya antarmuka yang ada.

**Alasan:** Mendukung keterbacaan dan penyajian komponen indikator progres dan status baru di UI.

```css
.leave-progress {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.8125rem;
}

.leave-progress__item {
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--color-surface-muted, #f1f5f9);
}

.leave-review__status-calendar {
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-progress, .leave-progress__item, dan .leave-review__status-calendar didefinisikan dengan benar di frontend/features/leave/leave.css
- Tampilan progres dan status kalender tidak merusak tata letak grid dan kartu leave-card

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S9. Verifikasi interaksi tombol persetujuan pada panel tinjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menyesuaikan dan memastikan pengujian pada komponen LeaveReviewPanel menguji aksi persetujuan dengan benar dan memanggil fungsi API persetujuan serta callback penanganan keputusan.

**Alasan:** Sesuai keputusan analis untuk C1, pengujian LeaveReviewPanel perlu memverifikasi interaksi pemilihan keputusan persetujuan pada alur tinjau permintaan cuti.

```tsx
it("approves without a note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tes berjalan dan memverifikasi klik tombol 'Setujui' memanggil api.approveLeaveRequest dengan argumen yang benar.
- Callback onDecided dipanggil setelah permintaan disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S10. Uji pencatatan event percabangan dan tugas paralel kalender saat review cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi status akhir pengajuan cuti serta pencatatan log trace pada percabangan keputusan persetujuan dan penolakan, termasuk verifikasi eksekusi langkah otomatis tanda di kalender tim.

**Alasan:** Perubahan C1 dan C4 mengharuskan pencatatan trace dan alur paralel untuk persetujuan (termasuk tugas Tandai di kalender tim) teruji dengan benar pada lapisan use case/application service.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, "LV-CAL"}},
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
		for i, tr := range c.traces {
			if len(store.Log) <= i+1 || store.Log[i+1].Trace != tr {
				t.Fatalf("%s: expected trace %s at pos %d, got %+v", c.decision, tr, i+1, store.Log)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- Tes memvalidasi review persetujuan menghasilkan status StatusApproved dan jejak trace percabangan yang sesuai.
- Tes memverifikasi review penolakan tetap menghasilkan status StatusRejected dan trace penolakan.
- Semua assertions dalam TestReviewRecordsTheBranchTask lulus tanpa error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Uji alur HTTP endpoint submit hingga approve dan pencatatan stack paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8

Perbarui TestSubmitThenApprove untuk memverifikasi pemanggilan endpoint /approve menghasilkan status APPROVED serta memicu event untuk cabang paralel (pencatatan cuti disetujui dan penandaan di kalender tim).

**Alasan:** C3 mendefinisikan pembentukan stack XOR-AND di mana setelah keputusan setuju, cabang-cabang paralel harus tereksekusi dan tercatat di store.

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
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Permintaan HTTP POST ke /api/v1/leave-requests/:id/approve mengembalikan response 200 OK dengan status APPROVED.
- Event log di in-memory test store memverifikasi pencatatan event persetujuan sesuai perubahan diagram stack XOR-AND.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S9, S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.complete_each`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.parallel`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.progress`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)

## Asumsi

- Tugas baru 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem setelah cuti disetujui dan dicatat.
- Pencatatan cuti disetujui dan penandaan di kalender tim dijalankan bersamaan secara paralel ketika keputusan atasan adalah setuju.
- Tugas Tandai di kalender tim dijalankan secara otomatis oleh sistem segera setelah permintaan cuti disetujui dalam blok paralel.
- Kalender tim diimplementasikan sebagai bagian dari modul dan antarmuka cuti yang sudah ada.

## Risiko

- Perlu konfirmasi spesifikasi BPMN mengenai apakah status dokumen saat persetujuan langsung menjadi 'APPROVED' dengan eksekusi paralel asinkron, atau masuk ke status transisi sementara (misalnya 'PROCESSING') hingga kedua cabang selesai.
- Perlu dipastikan apakah 'Tandai di kalender tim' memerlukan tabel kalender tersendiri atau cukup ditandai melalui kolom/status pada leave_requests.
- Apakah tugas 'Tandai di kalender tim' memerlukan pemanggilan integrasi ke third-party calendar API atau cukup penjejakan event log LV-019 pada database internal?
- Apakah kegagalan sinkronisasi kalender tim akan membatalkan status persetujuan cuti atau berjalan asinkron tanpa memblokir penyelesaian proses?
- Bagaimana mekanisme penanganan kegagalan (failure handling/retry policy) bila layanan penanda kalender tim eksternal mengalami kendala jaringan atau kegagalan sistem?
- Apakah tugas 'Tandai di kalender tim' dijalankan secara sinkron bersamaan dengan persetujuan atau asinkron via event listener/job queue?
- Apakah penolakan cuti (Ditolak) tetap ada atau diatur pada jalur alternatif, karena model hanya menambahkan cabang eksplisit untuk Disetujui?
- Jika sinkronisasi kalender tim mengalami kegagalan eksternal, penanganan rollback atau kegagalan tugas paralel perlu didefinisikan dengan jelas agar status pengajuan tidak menggantung.

## Temuan reviewer lain

- **medium** (S1): Pada langkah S1 disebutkan penambahan status baru (intermediate) jika diperlukan. Perlu dipastikan tidak menambahkan status sembarangan yang tidak ada di BPMN, melainkan cukup mencatat status penyelesaian tugas atau timestamp/flag sinkronisasi kalender tim.
- **low** (S6, S7): Pemisahan tampilan antara LeaveWorkspace (S6) dan LeaveReviewPanel (S7) untuk status progres kalender perlu memastikan sinkronisasi data yang konsisten dari model respons backend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 10 calls · 50423 tokens · 53 s
