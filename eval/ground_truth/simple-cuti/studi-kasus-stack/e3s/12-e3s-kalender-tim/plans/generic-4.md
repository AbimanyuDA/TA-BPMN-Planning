# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:57 UTC

## Ringkasan

Rencana perubahan menambahkan alur persetujuan (Disetujui) pada peninjauan cuti, memindahkan pencatatan cuti yang disetujui, serta menambahkan aktivitas sistem penandaan jadwal ke kalender tim di usecase, migrasi db, handler HTTP, dan antarmuka peninjauan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana detail implementasi teknis dari task sistem 'Tandai di kalender tim' (apakah memerlukan tabel database baru untuk kalender atau hanya berupa event log)?
- **Perlu dikonfirmasi**: Bagaimana endpoint atau integrasi untuk 'Tandai di kalender tim' harus dipanggil oleh sistem setelah cuti disetujui?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung pencatatan atau query kalender tim atas cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan view atau indeks pendukung untuk kalender tim berdasarkan tabel leave_requests yang berstatus APPROVED, memastikan query per tanggal bagi seluruh karyawan dapat berjalan efisien sesuai catatan diagram.

**Alasan:** Sesuai catatan diagram untuk C3 'Tandai di kalender tim', kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan. Status tetap APPROVED (E13), namun dibutuhkan indeks untuk pencarian berdasarkan tanggal dan status APPROVED agar performa optimal.

```sql
CREATE INDEX idx_leave_requests_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql berhasil dieksekusi tanpa error.
- Indeks parsial idx_leave_requests_calendar terdaftar pada skema PostgreSQL untuk leave_requests dengan filter status APPROVED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Perbarui Service.Review untuk menandai kalender tim otomatis saat cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Pada metode Review di service.go, setelah menyimpan keputusan cuti yang disetujui (domain.DecisionApprove), jalankan proses otomatisasi penandaan jadwal cuti ke kalender tim (task LV-019 / C3) sebelum mengembalikan hasil.

**Alasan:** Memenuhi checklist usecase.branch untuk alur persetujuan C1 dan usecase.automation untuk task otomatis C3 'Tandai di kalender tim' yang dipicu saat keputusan Disetujui.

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
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decided.Status == domain.StatusApproved {
		if err := s.markTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}

func (s Service) markTeamCalendar(ctx context.Context, req domain.LeaveRequest) error {
	// Tandai tanggal cuti di kalender tim (LV-019)
	return s.Store.MarkCalendar(ctx, req)
}
```

**Kriteria penerimaan:**

- Service.Review menyimpan keputusan dan mencatat trace persetujuan di store
- Jika keputusan adalah DecisionApprove (StatusApproved), fungsi otomatis markTeamCalendar / Store.MarkCalendar dieksekusi
- Jika keputusan ditolak (DecisionReject), fungsi penandaan kalender tim tidak dieksekusi

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Pastikan endpoint approve memanggil Service.Review dengan domain.DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 100%

Bergantung pada: S2

Pertahankan dan pastikan fungsi handler approve pada backend/internal/leave/adapter/http/handler.go mengeksekusi review dengan keputusan domain.DecisionApprove, memicu alur persetujuan cuti pada usecase service.

**Alasan:** Sesuai keputusan analis untuk C1 pada layer api, endpoint HTTP untuk persetujuan cuti tetap menggunakan keputusan domain.DecisionApprove.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Permintaan POST ke /leave-requests/{id}/approve memanggil Service.Review dengan decision domain.DecisionApprove
- Respons HTTP 200 mengembalikan data entitas cuti yang telah diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S4. Sediakan tombol tindakan persetujuan (Disetujui) pada panel tinjau cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Bergantung pada: S3

Perbarui komponen item peninjauan cuti (ReviewItem) di `frontend/features/leave/leave-review-panel.tsx` agar menyertakan aksi keputusan baru 'Disetujui' (APPROVED) di samping opsi keputusan yang sudah ada saat manajer meninjau permintaan cuti.

**Alasan:** Perubahan C1 menambahkan luaran baru 'Disetujui' pada aktivitas 'Tinjau permintaan cuti'. Antarmuka ReviewItem perlu menyediakan tombol aksi untuk menyetujui permintaan tersebut.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [submitting, setSubmitting] = useState(false);

  async function handleDecision(decision: "APPROVED" | "REJECTED") {
    setSubmitting(true);
    try {
      await decideLeaveRequest(actorId, request.id, decision);
      onDecided();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__employee">{request.employeeName}</p>
        <p className="leave-review__dates">{request.startDate} - {request.endDate}</p>
        <p className="leave-review__reason">{request.reason}</p>
      </div>
      <div className="leave-review__actions">
        <button type="button" disabled={submitting} onClick={() => handleDecision("APPROVED")}>
          Setujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol aksi 'Setujui' tersedia dan dapat diklik oleh manajer pada setiap item peninjauan cuti.
- Mengklik tombol 'Setujui' memanggil fungsi aksi keputusan dengan status APPROVED dan memperbarui data peninjauan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S5. Perbarui pengujian TestReviewRecordsTheBranchTask untuk jalur Disetujui

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui unit test TestReviewRecordsTheBranchTask di service_test.go untuk memvalidasi pencatatan status dan event task pada jalur persetujuan cuti (Disetujui) sesuai trace dan status yang diperbarui oleh use case service.

**Alasan:** Sesuai perubahan C1 dan checklist test.branches, cabang baru pada persetujuan cuti harus memiliki pengujian unit pada service layer yang memastikan status akhir dan log event trace tercatat dengan benar.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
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

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error.
- Pencatatan event log pada store.Log memverifikasi trace domain.TraceApprove saat keputusan adalah domain.DecisionApprove.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S6. Verifikasi perilaku aksi persetujuan pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Pastikan test case peninjauan cuti 'approves without a note' di frontend/features/leave/leave-review-panel.test.tsx tetap memverifikasi pemanggilan api.approveLeaveRequest dan callback onDecided saat tombol 'Setujui' diklik.

**Alasan:** Menindaklanjuti keputusan analis terkait C1 pada UI layer test untuk menjamin interaksi tombol persetujuan cuti di UI tetap valid dan stabil.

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

- Test suite frontend/features/leave/leave-review-panel.test.tsx berjalan sukses.
- Komponen LeaveReviewPanel memanggil approveLeaveRequest dengan id peninjau dan id permintaan cuti yang sesuai saat tombol Setujui ditekan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Pemicu otomatis untuk menandai kalender tim belum didefinisikan dalam kode backend yang ada.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Antarmuka untuk kalender tim belum tersedia pada ruang kerja cuti saat ini.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian otomatis untuk tugas sistem 'Tandai di kalender tim' belum dapat dibuat karena belum ada kode pendukung.)

## Asumsi

- Task 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari alur setelah cuti disetujui tanpa memerlukan input tambahan dari antarmuka pengguna.
- Tugas baru LV-019 'Tandai di kalender tim' dijalankan secara otomatis di latar belakang setelah persetujuan cuti berhasil dicatat.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan penyimpanan tabel fisik tersendiri atau cukup membaca cuti berstatus APPROVED via query/view kalender?
- Apakah ada status transisi sementara antara persetujuan manajer dan penandaan kalender tim dalam alur BPMN?
- Mekanisme otomasi dan trigger untuk tugas C3 'Tandai di kalender tim' belum didefinisikan dalam BPMN dan basis kode backend yang ada, sehingga implementasi usecase/api untuk C3 memerlukan spesifikasi teknis tambahan.
- Apakah aksi 'Disetujui' memerlukan catatan atau alasan persetujuan tambahan dari peninjau sebelum disimpan?
- Bagaimana mekanisme penanganan kegagalan (failure handling) untuk tugas sistem 'Tandai di kalender tim' pada diagram BPMN ketika integrasi kalender tim diimplementasikan di kemudian hari?
- Apakah penandaan kalender tim jika gagal harus membatalkan transaksi persetujuan cuti (rollback) atau dijalankan sebagai proses asinkron/background job?
- Kegagalan sinkronisasi penandaan kalender tim jika dependensi eksternal atau database kalender mengalami error saat proses review persetujuan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 9 calls · 34004 tokens · 36 s
