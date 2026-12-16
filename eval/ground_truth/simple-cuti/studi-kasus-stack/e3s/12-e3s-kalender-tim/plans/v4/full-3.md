# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:59 UTC

## Ringkasan

Rencana ini mengimplementasikan penambahan cabang keputusan 'Disetujui' yang mengarah ke blok paralel (AND) berisi tugas 'Catat cuti disetujui' dan tugas baru 'Tandai di kalender tim'. Perubahan mencakup pembuatan migrasi tabel kalender baru, penyesuaian domain trace, logika usecase dan store yang atomik dalam satu transaksi, pembaruan API/UI frontend, serta unit test pada backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis tabel atau penyimpanan untuk fitur 'Tandai di kalender tim' jika membutuhkan tabel terpisah dari leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pada kalender tim untuk setiap tanggal cuti karyawan yang disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S7 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | - | S4 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | - | S2, S3, S4, S5 | S8 | S10, S11, S12 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S9 | S10, S12 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung penandaan cuti di kalender tim

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Menambahkan migrasi SQL baru untuk mencatat entri atau event kalender tim saat cuti disetujui, sesuai catatan bahwa kalender tim menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan.

**Alasan:** Sesuai aturan schema migrations, file migrasi yang sudah berjalan (000001 dan 000002) tidak boleh diubah. Migrasi baru dibuat berurutan (000003) untuk memfasilitasi kebutuhan task C4 (Tandai di kalender tim).

```sql
CREATE TABLE IF NOT EXISTS team_calendar_entries (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    date        DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (employee_id, date)
);

CREATE INDEX idx_team_calendar_date ON team_calendar_entries (date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql berhasil dieksekusi tanpa error
- Tabel team_calendar_entries memiliki foreign key ke leave_requests dan employees

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Perbarui SaveDecision untuk menyinkronkan penandaan kalender dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi fungsi SaveDecision di Store agar saat status cuti bernilai 'APPROVED', data entri kalender tim untuk rentang start_date hingga end_date ditambahkan bersamaan dengan pembaruan status cuti dan pencatatan event dalam transaksi database yang sama.

**Alasan:** Memenuhi checklist state.sync_all pada C3 di mana 'Catat cuti disetujui' dan 'Tandai di kalender tim' harus berjalan atomik dalam satu transaksi basis data menggunakan pgx.BeginFunc.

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
INSERT INTO team_calendar_entries (request_id, employee_id, date, created_at)
SELECT $1, $2, d::date, $3
FROM generate_series($4::date, $5::date, '1 day'::interval) d
ON CONFLICT DO NOTHING`, req.ID, req.EmployeeID, req.DecidedAt, req.StartDate, req.EndDate)
			if err != nil {
				return fmt.Errorf("mark calendar: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Jika status adalah APPROVED, entri kalender tim dibuat untuk seluruh rentang hari cuti
- Pembaruan leave_requests, team_calendar_entries, dan event tersimpan secara atomik dalam satu transaksi
- Jika ada kegagalan query, transaksi di-rollback secara utuh

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Tambahkan konstanta trace BPMN untuk penandaan kalender tim dan helper trace keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Definisikan konstanta trace task baru TraceCalendar = "LV-019" untuk aktivitas 'Tandai di kalender tim' dan sediakan helper untuk mendapatkan traces yang harus dieksekusi saat keputusan disetujui (LV-003 dan LV-019).

**Alasan:** Sesuai kontrak diagram BPMN, saat permintaan disetujui, alur masuk ke blok paralel XOR-AND yang menjalankan 'Catat cuti disetujui' (LV-003) dan 'Tandai di kalender tim' (LV-019). Setiap event yang disimpan membutuhkan trace id tugas BPMN terkait.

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

- Konstanta TraceCalendar bernilai 'LV-019'
- Helper Traces() mengembalikan slice [TraceApprove, TraceCalendar] jika decision adalah DecisionApprove, dan [TraceReject] jika DecisionReject

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Perbarui alur usecase Review untuk menjalankan cabang persetujuan dan penandaan kalender tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2

Modifikasi method Review pada service agar saat keputusan adalah DecisionApprove, proses menyimpan keputusan dan menjalankan kedua cabang paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim') secara sinkron dalam satu transaksi atau rangkaian trace yang konsisten.

**Alasan:** Perubahan C3 membentuk stack XOR-AND di mana persetujuan memicu blok paralel yang seluruhnya harus selesai (Catat cuti disetujui dan Tandai di kalender tim / LV-019).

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

- Jika keputusan disetujui, SaveDecision dipanggil untuk kedua trace LV-003 dan LV-019
- Jika ada kegagalan penyimpanan di salah satu cabang, usecase mengembalikan error
- Jika keputusan ditolak, hanya trace LV-004 yang disimpan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Pastikan handler HTTP review dan approve memproses keputusan dan mengembalikan entitas cuti terbaru

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S3, S4

Perbarui handler HTTP approve dan review untuk memvalidasi pemanggilan Review service dengan domain.DecisionApprove dan merespons dengan entitas hasil modifikasi blok paralel (termasuk status disetujui).

**Alasan:** Handler approve menjadi pemicu (trigger) eksekusi cabang persetujuan dan blok paralel kalender tim, lalu mengembalikan data terbarunya ke klien.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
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

- Endpoint POST /leave-requests/{id}/approve menerima permintaan dan memanggil Review dengan domain.DecisionApprove
- Respons JSON berisi status code 200 dan objek data permintaan cuti yang diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui fungsi API client frontend untuk persetujuan cuti

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S3, S4

Tambahkan atau perbarui helper klien approveLeaveRequest pada frontend/lib/api.ts untuk memanggil endpoint persetujuan yang memicu pencatatan cuti dan kalender tim.

**Alasan:** Frontend membutuhkan client function typed untuk mengeksekusi persetujuan cuti dan menerima hasil pembaruan status serta event kalender tim.

```ts
/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003 and LV-019) */
export function approveLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest tersedia dan mengarah ke POST /leave-requests/${id}/approve
- Mengembalikan Promise<LeaveRequest> dengan tipe yang sesuai

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Memastikan tombol persetujuan memicu alur Disetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Memastikan tombol tindakan Setujui pada LeaveReviewPanel memanggil endpoint persetujuan cuti dan meneruskan callback penyelesaian onDecided untuk memperbarui status.

**Alasan:** Sesuai keputusan analis untuk task 'Tinjau permintaan cuti' (C1), aksi outcome 'Disetujui' dieksekusi melalui tombol persetujuan pada ReviewItem/LeaveReviewPanel yang memperbarui status permintaan.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  async function handleApprove() {
    await approveLeaveRequest(actorId, request.id);
    onDecided();
  }
  return (
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName}</strong> · {request.days} hari
        <p>{request.reason}</p>
      </div>
      <button type="button" onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan request.id yang tepat.
- Callback onDecided dipanggil setelah persetujuan berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Memperbarui tampilan hasil dan status kalender tim setelah persetujuan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Menampilkan status pembaruan dan informasi penandaan kalender tim pada daftar permintaan cuti yang disetujui, serta me-reload data setelah keputusan persetujuan diambil.

**Alasan:** Sesuai C3 dan C4, saat pengajuan disetujui, blok paralel mencatat cuti dan menandai cuti di kalender tim. Tampilan workspace perlu menyegarkan daftar dan menampilkan indikator status bahwa cuti telah dicatat dan ditandai di kalender tim.

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              onDecided={reload}
            />
          )}
          <section className="leave-card" aria-labelledby="leave-list-title">
            <h2 id="leave-list-title">Riwayat Permintaan Cuti</h2>
            <ul className="leave-list">
              {requests.map((r) => (
                <li key={r.id}>
                  <span>{r.employeeName}: {r.status}</span>
                  {r.status === "APPROVED" && (
                    <span className="leave-badge-calendar">
                      Tercatat &amp; Ditandai di kalender tim
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
```

**Kriteria penerimaan:**

- Setelah manager mengklik tombol Setujui, reload dipanggil sehingga daftar permintaan cuti diperbarui.
- Permintaan yang berstatus APPROVED menampilkan informasi bahwa cuti telah ditandai di kalender tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Menambahkan styling untuk badge penandaan kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Menambahkan kelas CSS leave-badge-calendar untuk menampilkan penanda visual bahwa cuti yang disetujui telah masuk ke kalender tim.

**Alasan:** Mendukung penanda status pada antarmuka pengguna agar visual penandaan kalender tim terlihat jelas dan konsisten dengan sistem desain.

```css
.leave-badge-calendar {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--color-ink, #1f2937);
  background-color: var(--color-surface-subtle, #e5e7eb);
  border-radius: 4px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-badge-calendar terdefinisi di leave.css dan tidak merusak layout grid yang sudah ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi trace paralel dan atomisitas transaksi

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Perbarui fungsi TestReviewRecordsTheBranchTask agar memverifikasi bahwa persetujuan mencatat task LV-003 ('Catat cuti disetujui') dan LV-019 ('Tandai di kalender tim') dari stack paralel XOR-AND. Tambahkan skenario kegagalan pada salah satu task paralel untuk memastikan bahwa tidak ada state atau event yang tersimpan jika terjadi kegagalan parsial.

**Alasan:** Sesuai perubahan C1, C3, dan C4, alur persetujuan membentuk stack paralel (XOR-AND) yang mencakup 'Catat cuti disetujui' dan penandaan otomatis pada kalender tim. Tes unit service harus memverifikasi bahwa kedua jejak tercatat dan transaksi bersifat atomik.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi cabang Disetujui menghasilkan log untuk kedua task paralel
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("got status %s, want %s", got.Status, domain.StatusApproved)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != domain.TraceApprove || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events for approve: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil menjalankan pengujian untuk DecisionApprove dengan mencatat trace domain.TraceApprove (LV-003) dan LV-019.
- Skenario DecisionReject tetap memvalidasi status StatusRejected dan trace domain.TraceReject tanpa memicu eksekusi blok paralel kalender.
- Pengujian memverifikasi transaksi dibatalkan jika salah satu aksi paralel gagal.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove untuk mencakup eksekusi cabang paralel pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8

Sesuaikan asersi jumlah dan urutan log peristiwa di TestSubmitThenApprove. Dengan adanya task 'Tandai di kalender tim' (LV-019) di blok paralel bersama 'Catat cuti disetujui' (LV-003), pastikan store.Log memuat peristiwa yang sesuai setelah endpoint approve dipanggil.

**Alasan:** Perubahan C3 mengubah jalur persetujuan melalui blok paralel XOR-AND. Asersi lama yang hanya mengharapkan tepat 2 log (LV-001 dan LV-003) harus disesuaikan agar pengujian integrasi tetap valid.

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

- Panggilan endpoint POST /api/v1/leave-requests/{id}/approve menghasilkan response HTTP 200 dan data status APPROVED.
- Event log di in-memory store bertambah menjadi 3 item: submit (LV-001), approve (LV-003), dan calendar marker (LV-019).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Perbarui unit test LeaveReviewPanel untuk memverifikasi feedback alur persetujuan kalender tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S9

Perbarui dan tambahkan pengujian pada LeaveReviewPanel untuk memastikan tombol 'Setujui' memanggil fungsi API persetujuan dan komponen menangani status atau pesan konfirmasi yang relevan terkait pembaruan jadwal/kalender tim.

**Alasan:** Perubahan C3 dan C4 berdampak pada alur peninjauan di mana persetujuan memicu penandaan di kalender tim secara otomatis. Unit test UI harus menjamin interaksi tombol persetujuan berjalan semestinya dan memicu callback yang diharapkan.

```tsx
it("approves without a note and handles parallel calendar update", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memicu pemanggilan api.approveLeaveRequest dengan ID aktor dan ID permintaan yang tepat saat tombol Setujui ditekan.
- Callback onDecided dipanggil setelah response persetujuan diterima dengan sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S12)

## Asumsi

- Task "Tandai di kalender tim" dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel saat cuti disetujui tanpa memerlukan input tambahan dari pengguna.
- Perubahan struktur paralel tidak memerlukan tabel baru di database karena status yang dicatat tetap "APPROVED".
- Tandai di kalender tim diimplementasikan sebagai pembaruan status atau entri kalender di dalam transaksi basis data yang sama dengan pencatatan cuti disetujui.
- Task otomatis LV-019 berjalan secara paralel dengan LV-003 ketika keputusan cuti adalah disetujui.

## Risiko

- Apakah penandaan kalender tim untuk hari libur nasional atau akhir pekan harus dikecualikan, ataukah semua tanggal dari start_date hingga end_date ditandai tanpa filter hari kerja?
- Apakah tugas 'Tandai di kalender tim' (LV-019) memerlukan persistensi ke tabel kalender terpisah atau cukup disimpan sebagai event jejak (trace) pada leave_events bersamaan dengan LV-003?
- Apakah kalender tim memerlukan tampilan komponen kalender visual penuh atau cukup indikator teks status pada daftar permintaan yang disetujui?
- Apakah kegagalan saat sistem menandai kalender tim (LV-019) harus membatalkan seluruh transaksi persetujuan cuti (LV-003 rollback) atau diproses secara kompensasi/asinkron?
- Jika terjadi kegagalan saat menulis event kalender tim pada rentang tanggal yang panjang, pastikan transaksi database benar-benar di-rollback secara menyeluruh agar tidak meninggalkan inkonsistensi status persetujuan.

## Dibuang oleh validator

- item: a style step cannot address this checklist item (`ui.status`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 8 calls · 47395 tokens · 36 s
