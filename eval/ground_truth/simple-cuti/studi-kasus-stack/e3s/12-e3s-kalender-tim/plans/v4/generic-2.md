# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:02 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan penambahan cabang persetujuan pada proses tinjau cuti serta tugas otomatisasi sistem untuk menandai kalender tim. Langkah-langkah mencakup penambahan tabel migrasi kalender tim, penyesuaian domain dan application service, penambahan aksi HTTP/UI untuk persetujuan, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format spesifik atau struktur data untuk penyimpanan entri kalender tim?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S9 | S11 |
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2, S3 | S1, S5, S6, S7 | S8, S10 | S11, S12 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi tabel pencatatan kalender tim untuk cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan skrip migrasi baru 000003_team_calendar_events.up.sql (sesuai konvensi penomoran setelah 000002) untuk membuat tabel team_calendar_entries yang mereferensikan request_id dan menyimpan rentang tanggal cuti yang telah disetujui.

**Alasan:** Meskipun analis menyarankan MODIFY pada migrasi 000001, aturan migrasi mensyaratkan bahwa migrasi yang sudah ada tidak boleh diubah secara in-place melainkan harus dibuat dalam migrasi baru bernomor urut berikutnya (setelah 000002).

```sql
CREATE TABLE team_calendar_entries (
    id         BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    start_date DATE NOT NULL,
    end_date   DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (end_date >= start_date)
);
CREATE INDEX idx_team_calendar_dates ON team_calendar_entries (start_date, end_date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Foreign key terikat ke tabel leave_requests(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat migrasi rollback untuk tabel kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.down.sql` · disimpulkan · 95%

Menambahkan berkas rollback 000003_team_calendar_events.down.sql untuk menghapus tabel team_calendar_entries.

**Alasan:** Sesuai konvensi folder backend/migrations yang selalu memiliki pasangan .up.sql dan .down.sql.

```sql
DROP TABLE IF EXISTS team_calendar_entries;
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan dan menghapus tabel team_calendar_entries secara bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S1. Tambahkan metode repository untuk mencatat entri kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi RecordCalendarEntry pada Store untuk memasukkan record kalender tim saat cuti disetujui.

**Alasan:** Mendukung eksekusi tugas 'Tandai di kalender tim' pada layer adapter PostgreSQL mengikuti pola SaveDecision.

```go
func (s Store) RecordCalendarEntry(ctx context.Context, reqID string, start, end time.Time) error {
	_, err := s.Pool.Exec(ctx, `
INSERT INTO team_calendar_entries (request_id, start_date, end_date, created_at)
VALUES ($1, $2, $3, NOW())`,
		reqID, start, end)
	if err != nil {
		return fmt.Errorf("record calendar entry: %w", err)
	}
	return nil
}
```

**Kriteria penerimaan:**

- Metode RecordCalendarEntry berhasil menyimpan baris baru ke tabel team_calendar_entries.
- Mengembalikan error yang dibungkus jika query gagal dieksekusi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Perbarui guard dan transisi status untuk keputusan persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1

Perbarui fungsi Decide di domain model untuk memastikan validasi guard tetap sesuai aturan saat keputusan DecisionApprove dieksekusi, serta mempertahankan transisi status permintaan ke StatusApproved.

**Alasan:** Sesuai checklist state.guard dan perubahan C1, alur 'Tinjau permintaan cuti' menghasilkan cabang persetujuan yang bertransisi ke status disetujui hanya bila requester bukan reviewer dan status awal SUBMITTED.

```go
func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrForbidden jika reviewer bukan RoleManager
- Decide mengembalikan ErrSelfReview jika req.EmployeeID == reviewer.ID
- Decide mengembalikan ErrNotPending jika req.Status bukan StatusSubmitted
- Decide mengembalikan LeaveRequest dengan StatusApproved saat decision adalah DecisionApprove

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Jalankan otomatisasi penandaan kalender saat keputusan disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui metode Review pada application Service agar saat keputusan adalah DecisionApprove, layanan mengeksekusi otomatisasi penandaan kalender tim (LV-019) selain menyimpan keputusan dan event trace.

**Alasan:** Sesuai checklist usecase.branch dan usecase.automation, cabang persetujuan memicu penandaan kalender tim secara otomatis sebelum atau saat pencatatan selesai.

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
	if decision == domain.DecisionApprove {
		if err := s.Store.MarkTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review menyimpan keputusan dengan trace yang sesuai
- Service.Review memanggil penandaan kalender tim saat decision == domain.DecisionApprove
- Service.Review mengembalikan error bila penyimpanan atau penandaan kalender gagal

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Perbarui HTTP handler approve sebagai pemicu alur persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Pastikan handler HTTP approve mendelegasikan pemanggilan review dengan domain.DecisionApprove untuk mengeksekusi alur persetujuan dan otomasi tugas LV-019.

**Alasan:** Sesuai checklist api.decision dan api.trigger, endpoint approve memvalidasi input dan memicu use case persetujuan serta otomasi sistem.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- POST ke endpoint approve memproses keputusan domain.DecisionApprove
- Merespons HTTP 200 dengan data leave request yang sudah disetujui jika sukses

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

#### S7. Sertakan data kalender tim atau status persetujuan pada respon list

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Pastikan handler list mengembalikan daftar pengajuan cuti yang memuat status APPROVED agar dapat ditampilkan pada kalender tim untuk semua karyawan.

**Alasan:** Sesuai checklist api.read, layar kalender tim memerlukan data cuti yang telah disetujui dari endpoint pembacaan.

```go
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.List(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- Endpoint list mengembalikan data cuti dengan status APPROVED berserta tanggalnya
- Respon list dapat dikonsumsi oleh tampilan kalender tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S8. Tambahkan fungsi client approveLeaveRequest di frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Bergantung pada: S5

Tambahkan fungsi approveLeaveRequest untuk memanggil endpoint persetujuan cuti melalui client API frontend.

**Alasan:** Sesuai checklist api.client, frontend membutuhkan fungsi klien untuk memicu aksi persetujuan dan pembaruan kalender tim.

```ts
/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003) */
export function approveLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest memanggil POST /leave-requests/:id/approve dengan header X-Actor-Id
- Mengembalikan Promise<LeaveRequest> saat pemanggilan berhasil

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Sediakan tombol aksi persetujuan pada panel tinjau cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Pastikan komponen review menyajikan tombol 'Setujui' yang memanggil fungsi approveLeaveRequest ketika diklik oleh manajer, memperbarui status menjadi 'APPROVED' dan memicu callback onDecided.

**Alasan:** Sesuai perubahan C1 pada proses 'Tinjau permintaan cuti' yang memiliki cabang 'Disetujui', manajer membutuhkan tombol aksi di antarmuka untuk menyetujui permintaan cuti.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  async function handleApprove() {
    await approveLeaveRequest(actorId, request.id);
    onDecided();
  }

  return (
    <li>
      <span>{request.employeeName} · {request.days} hari</span>
      <button type="button" onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Terdapat tombol dengan teks 'Setujui' untuk setiap permintaan cuti yang berstatus SUBMITTED
- Menekan tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan request.id yang sesuai
- Callback onDecided dipanggil setelah proses persetujuan selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tampilkan status penandaan kalender tim pada daftar cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6, S7, S8

Perbarui tampilan workspace agar permintaan cuti yang telah disetujui (status APPROVED) menampilkan badge atau keterangan status bahwa cuti telah ditandai di kalender tim.

**Alasan:** Sesuai C3 (Tandai di kalender tim) dan checklist ui.status, pengguna perlu melihat indikator status bahwa cuti yang disetujui sudah otomatis tercatat/ditandai di kalender tim.

```tsx
<section className="leave-card">
  <h2>Daftar Cuti</h2>
  <ul>
    {requests.map((req) => (
      <li key={req.id}>
        <span>{req.employeeName} ({req.startDate} - {req.endDate})</span>
        {req.status === "APPROVED" && (
          <span className="leave-badge-calendar">Ditandai di kalender tim</span>
        )}
      </li>
    ))}
  </ul>
</section>
```

**Kriteria penerimaan:**

- Permintaan dengan status 'APPROVED' menampilkan teks atau label 'Ditandai di kalender tim'
- Label tidak tampil pada permintaan yang berstatus selain 'APPROVED'

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk mencakup alur LV-019 dan cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Sesuaikan ekspektasi trace pada TestReviewRecordsTheBranchTask untuk memvalidasi aktivitas penandaan di kalender tim (LV-019) dan alur persetujuan saat manajer menyetujui permintaan cuti.

**Alasan:** Perubahan C1 menambahkan cabang persetujuan dan C3 menambahkan aktivitas otomatis penandaan pada kalender tim (LV-019) yang dijalankan saat cuti disetujui, sehingga log event dan trace harus diuji kesesuaiannya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceSubmit, domain.TraceApprove, "LV-019"}},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, []string{domain.TraceSubmit, domain.TraceReject}},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status {
			t.Fatalf("%s: got %s, want %s", c.decision, got.Status, c.status)
		}
		for i, tr := range c.traces {
			if store.Log[i].Trace != tr {
				t.Fatalf("%s: event[%d] got %s, want %s", c.decision, i, store.Log[i].Trace, tr)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dieksekusi tanpa error
- Persetujuan cuti menghasilkan event audit yang memuat trace LV-019 untuk penandaan kalender tim
- Penolakan cuti tetap menghasilkan event penolakan sesuai cabang tanpa trace LV-019

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Tambahkan pengujian UI pada LeaveReviewPanel saat menyetujui permintaan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui atau tambahkan pengujian unit di frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi pemanggilan API saat aksi persetujuan dilakukan pada panel review.

**Alasan:** Perubahan C3 mengharuskan peninjauan alur penyetujuan cuti pada UI untuk memastikan komponen me-render dan mengirimkan permintaan persetujuan dengan benar.

```tsx
  it("approves leave request and invokes callback", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Tes berjalan sukses dan memverifikasi interaksi tombol 'Setujui'
- Fungsi approveLeaveRequest dipanggil dengan actorId dan requestId yang tepat
- Callback onDecided dipanggil setelah proses persetujuan selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S12)

## Asumsi

- Keputusan 'setujui' menggunakan nilai dan penanganan yang sudah ada pada domain decision approve.
- Kalender tim dikelola secara otomatis oleh sistem saat status permintaan cuti berubah menjadi disetujui.
- Seluruh karyawan dapat melihat kalender tim yang mencakup cuti yang sudah disetujui per tanggal.

## Risiko

- Apakah entri kalender tim harus dibuat dalam transaksi basis data yang sama dengan SaveDecision atau secara asynchronous/terpisah melalui event worker?
- Apakah penandaan kalender tim (LV-019) memerlukan model entitas kalender tersendiri atau cukup memanfaatkan query status APPROVED pada data permintaan cuti?
- Format detail kalender tim (apakah perlu integrasi view kalender bulanan penuh atau cukup label status) belum didefinisikan secara eksplisit di BPMN
- Bagaimana penanganan kegagalan sistem kalender tim jika servis eksternal atau penyimpanan kalender mengalami gangguan (apakah membatalkan transaksi atau asinkron/retry)?
- Kegagalan penandaan kalender tim pada level database perlu ditangani agar transaksi persetujuan cuti tetap konsisten atau mengembalikan pesan error yang jelas.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.RecordCalendarEntry`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 35156 tokens · 26 s
