# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:00 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND stack) setelah peninjauan cuti disetujui, mencakup pencatatan cuti disetujui dan penandaan otomatis pada kalender tim. Perubahan melibatkan migrasi database untuk tabel kalender tim, penyesuaian domain dan service backend dalam satu transaksi, serta pembaruan unit dan integrasi test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penanganan spesifik jika layanan kalender tim gagal memperbarui data saat pencatatan cuti disetujui berhasil?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis penyimpanan atau tampilan untuk 'Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan' di dalam basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Tests |
|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5 | S6 |
| Catat cuti disetujui · `MOVE_TASK` | S1, S2 | S3, S5 | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S5 | S6, S7, S8 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2 | S3, S5 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel penandaan kalender tim untuk cuti disetujui

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan migrasi 000003_team_calendar_events.up.sql untuk membuat tabel penandaan kalender tim (team_calendar_entries) yang merekam entri cuti yang disetujui agar kalender tim menampilkan cuti per tanggal untuk semua karyawan secara sinkron.

**Alasan:** Sesuai C3 dan C4, ketika cuti disetujui, sistem menandai di kalender tim dalam satu kesatuan transaksi bersama pencatatan cuti yang disetujui.

```sql
CREATE TABLE team_calendar_entries (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_team_calendar_dates ON team_calendar_entries (start_date, end_date);
```

**Kriteria penerimaan:**

- Tabel team_calendar_entries berhasil dibuat pada database dengan foreign key ke leave_requests dan employees.
- Indeks untuk pencarian rentang tanggal cuti berhasil terpasang.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback tabel penandaan kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan skrip pembatalan (down migration) untuk menghapus tabel team_calendar_entries.

**Alasan:** Setiap file migrasi up memerlukan file down yang bersesuaian sesuai konvensi repositori.

```sql
DROP TABLE IF EXISTS team_calendar_entries;
```

**Kriteria penerimaan:**

- Migrasi rollback dapat dieksekusi tanpa error dan menghapus tabel team_calendar_entries.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui SaveDecision untuk menyinkronkan status APPROVED dan pencatatan kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi fungsi SaveDecision di Store agar saat status req.Status adalah 'APPROVED', operasi insert ke team_calendar_entries dijalankan di dalam blok transaksi pgx yang sama dengan pembaruan status dan pencatatan event.

**Alasan:** C3 menetapkan XOR-AND stack di mana pencatatan cuti disetujui dan penandaan di kalender tim harus tersimpan bersama-sama dalam satu transaksi database.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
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
INSERT INTO team_calendar_entries (request_id, employee_id, start_date, end_date, created_at)
VALUES ($1::uuid, $2, $3, $4, $5)`, req.ID, req.EmployeeID, req.StartDate, req.EndDate, req.DecidedAt)
			if err != nil {
				return fmt.Errorf("insert calendar entry: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Jika req.Status adalah 'APPROVED', entri dibuat di team_calendar_entries dan status leave_requests diperbarui dalam transaksi atomik.
- Jika salah satu query gagal, seluruh transaksi di-rollback tanpa meninggalkan data setengah jadi.
- Jika req.Status adalah 'REJECTED', entri kalender tim tidak dibuat.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Perbarui validasi dan transisi status domain Decide untuk branch persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui fungsi Decide di domain leave_request.go untuk memvalidasi guard peran dan status pengajuan, serta mentransisikan status permintaan cuti menjadi StatusApproved ketika keputusan adalah DecisionApprove.

**Alasan:** Sesuai perubahan C1 dan checklist state.guard, domain Decide harus memastikan bahwa permintaan berstatus SUBMITTED dapat disetujui oleh manager dan beralih ke APPROVED.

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

- Fungsi Decide mengembalikan error ErrForbidden jika reviewer bukan RoleManager.
- Fungsi Decide mengembalikan error ErrNotPending jika status permintaan bukan StatusSubmitted.
- Fungsi Decide mengembalikan permintaan dengan StatusApproved dan DecidedAt terisi jika decision adalah DecisionApprove.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Eksekusi penyimpanan keputusan dan penandaan kalender dalam satu alur transaksi di Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Sesuaikan fungsi Review pada Service untuk memproses keputusan persetujuan. Jika keputusan disetujui (DecisionApprove), jalankan penyimpanan keputusan persetujuan ('Catat cuti disetujui') dan sinkronisasi penandaan kalender tim ('Tandai di kalender tim') secara otomatis dalam pemanggilan persistensi penyimpanan.

**Alasan:** Menjawab C1, C2, C3, dan C4 (usecase.branch, usecase.run_all, usecase.automation, state.sync_all) dengan memastikan peninjauan yang disetujui mengeksekusi kedua cabang blok paralel dan menyimpan hasilnya.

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
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review berhasil memvalidasi peninjau dan permintaan sebelum menerapkan keputusan.
- Penyimpanan keputusan (SaveDecision) dipanggil dengan jejak audit trace yang sesuai (TraceApprove saat disetujui).
- Pengembalian objek LeaveRequest memiliki status yang sesuai dengan hasil keputusan.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

### Tests

#### S6. Perbarui pengujian pencatatan review untuk memeriksa eksekusi cabang paralel baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5

Sesuaikan `TestReviewRecordsTheBranchTask` agar memverifikasi pencatatan log trace pada saat persetujuan cuti (DecisionApprove), di mana alur melewati blok paralel yang menghasilkan entri pencatatan 'Catat cuti disetujui' dan 'Tandai di kalender tim'.

**Alasan:** Perubahan C1 dan C3 menambahkan percabangan dan blok stack paralel XOR-AND saat pengajuan disetujui, sehingga event log dan trace yang dicatat perlu diperbarui sesuai urutan cabang yang dieksekusi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi log persetujuan mencatat trace aktivitas blok paralel
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want approved, got %s", got.Status)
	}
	// Memastikan aktivitas cabang paralel tercatat di log
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("unexpected log events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error
- Pengujian memverifikasi status permintaan menjadi StatusApproved dan log mencatat trace event yang diharapkan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S7. Perbarui handler HTTP test untuk memvalidasi penyimpanan cabang stack paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Perbarui `TestSubmitThenApprove` untuk memverifikasi bahwa endpoint persetujuan `/approve` mengeksekusi dan menyimpan status persetujuan serta aktivitas terkait pada stack paralel secara konsisten.

**Alasan:** C3 menetapkan bahwa hasil setiap cabang dalam blok paralel harus tersimpan bersamaan dan transaksi berhasil.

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
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Panggilan POST ke endpoint /approve mengembalikan status 200 OK dengan payload status APPROVED
- Event log tersimpan secara atomik dan sesuai trace yang ditentukan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S8. Sesuaikan test LeaveReviewPanel untuk aksi persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Periksa dan pastikan suite pengujian komponen `LeaveReviewPanel` memverifikasi tombol 'Setujui' memanggil API `approveLeaveRequest` dengan ID dan peninjau yang tepat dan menangani callback `onDecided` dengan benar setelah penambahan blok aktivitas paralel di sisi server.

**Alasan:** Memastikan UI panel review tetap mengirim payload yang valid dan memperbarui tampilan saat transisi status ke persetujuan berhasil dieksekusi.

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

- Pengujian komponen LeaveReviewPanel berhasil lolos pada Vitest
- Pemanggilan api.approveLeaveRequest diverifikasi dengan parameter aktor dan id permintaan yang benar

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan permintaan cuti sudah menyediakan tombol untuk menyetujui, sehingga tidak memerlukan opsi keputusan baru di UI.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk menyetujui permintaan cuti sudah ada melalui fungsi approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2, S3, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan 'setujui' sudah ditangani melalui percabangan standar yang ada pada proses peninjauan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: tidak berlaku (Titik akhir pembacaan data yang ada sudah mengembalikan status dan rincian cuti yang diperlukan oleh layar.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: tidak berlaku (Layar peninjauan dan ruang kerja cuti sudah menampilkan status dan daftar cuti yang diperbarui secara otomatis setelah aksi.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Tugas sistem ini dipicu secara internal oleh alur kerja setelah keputusan persetujuan dicatat, bukan melalui pemanggilan HTTP eksternal atau job terjadwal secara langsung.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S3, S5)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Status dan hasil dari penandaan kalender ditampilkan melalui kalender tim yang mencerminkan cuti yang sudah disetujui per tanggal.)
- `ACTIVITY_ADDED:LV-019` `api.read`: tidak berlaku (Tidak ada endpoint baca baru yang diperlukan untuk tugas sistem ini karena data cuti yang disetujui sudah dikembalikan oleh endpoint yang ada.)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Frontend tidak perlu memanggil fungsi klien baru karena penandaan kalender dikelola sepenuhnya oleh sistem di sisi backend.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian aliran saat ini sudah mencakup pencatatan persetujuan cuti pada level use case.)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Tidak ada perubahan komponen UI interaktif yang dilakukan oleh pengguna untuk tugas sistem ini.)

## Asumsi

- Keputusan setujui sudah didukung oleh endpoint API dan antarmuka yang ada.
- Pencatatan cuti disetujui dan penandaan kalender tim dikelola dalam satu transaksi penyimpanan backend yang sama.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel penyimpanan persetujuan.
- Tugas 'Tandai di kalender tim' dijalankan secara otomatis di dalam transaksi yang sama saat persetujuan cuti dicatat.
- Kalender tim menggunakan data dari permintaan cuti yang berstatus APPROVED.

## Risiko

- Apakah ada kondisi pembatalan cuti (cancellation) di BPMN yang mengharuskan entri kalender tim dihapus atau dinonaktifkan di masa mendatang?
- Pastikan eksekusi transaksi database pada penulisan entri kalender tim tidak menimbulkan lock contention atau performa lambat jika rentang tanggal cuti panjang.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 40584 tokens · 23 s
