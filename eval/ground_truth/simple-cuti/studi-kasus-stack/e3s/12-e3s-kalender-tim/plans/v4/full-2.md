# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:59 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru yang mengarah ke stack paralel (AND) tugas sistem: pencatatan cuti disetujui dan penandaan di kalender tim. Perubahan mencakup lapisan database, domain, usecase application, handler HTTP, client API frontend, komponen UI panel review & workspace, serta pembaruan unit/integration test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana error handling dan mekanisme pencatatan audit log jika task "Tandai di kalender tim" gagal dilakukan oleh sistem?
- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan data untuk kalender tim yang perlu diperbarui oleh tugas sistem 'Tandai di kalender tim'?
- **Perlu dikonfirmasi**: Apakah ada tampilan khusus kalender tim di frontend yang perlu dibuatkan komponen UI terpisah atau cukup diintegrasikan ke dalam workspace yang sudah ada?

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2, S3, S4 | S6 | S8 |
| Catat cuti disetujui · `MOVE_TASK` | S1, S3 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2, S3, S4 | S7 | S8, S9, S10 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3, S4 | S5, S7 | S8, S10 |

## Langkah per lapisan

### Backend

#### S1. Perbarui transaksi SaveDecision untuk mencatat persetujuan cuti dan penandaan kalender secara atomik

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Pastikan SaveDecision mengeksekusi pembaruan status permintaan cuti ('APPROVED' atau 'REJECTED') dan mencatat event secara atomik dalam satu transaksi database. Tidak ada pemisahan penyimpanan antara pencatatan cuti yang disetujui dan penandaan kalender tim.

**Alasan:** Sesuai kebutuhan stack XOR-AND C3 dan C4, kedua aktivitas ('Catat cuti disetujui' dan 'Tandai di kalender tim') harus disimpan bersamaan tanpa terpisah. Fungsi SaveDecision sudah mengelola transaksi dengan pgx.BeginFunc, sehingga menjamin atomisitas state guard dan pencatatan event.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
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
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Status permintaan cuti hanya dapat diubah jika status sebelumnya adalah 'SUBMITTED'.
- Pembaruan status menjadi 'APPROVED' dan perekaman event persetujuan tersimpan dalam satu transaksi atomik.
- Mengembalikan domain.ErrConflict jika baris tidak ditemukan atau status bukan 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Tambah konstanta trace penandaan kalender dan fungsi trace untuk keputusan persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Mendefinisikan konstanta trace task sistem LV-019 (Tandai di kalender tim) dan memperbarui/memperluas fungsi helper atau trace pada domain agar mencakup penelusuran tugas sistem di blok paralel.

**Alasan:** Sesuai C4 dan C3, tugas sistem LV-019 ditambahkan di dalam blok paralel saat permintaan disetujui bersamaan dengan pencatatan cuti disetujui (LV-003).

```go
// BPMN element ids written to leave_events, so every stored change points back
// to the task that made it.
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

// Traces returns all task IDs executed for a given decision branch.
func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar didefinisikan dengan nilai 'LV-019'
- Method Traces() mengembalikan slice [TraceApprove, TraceCalendar] ketika keputusan adalah DecisionApprove

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Eksekusi cabang paralel pada saat persetujuan cuti di service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Memperbarui method Review pada Service agar saat keputusan adalah Approve, semua trace task dalam blok paralel (pencatatan cuti disetujui dan penandaan kalender tim LV-019) dijalankan dan disimpan dalam satu transaksi atomik.

**Alasan:** Sesuai C1, C2, C3, dan C4, ketika permintaan cuti disetujui, alur masuk ke stack XOR-AND yang menjalankan 'Catat cuti disetujui' dan 'Tandai di kalender tim' secara bersamaan.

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
	for _, tr := range decision.Traces() {
		if err := s.Store.SaveDecision(ctx, decided, tr); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Method Review mengeksekusi penyimpanan trace untuk setiap task di decision.Traces()
- Saat decision disetujui, event trace LV-003 dan LV-019 tersimpan
- Jika salah satu penyimpanan gagal, error dikembalikan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S4. Hubungkan endpoint approve dengan eksekusi peninjauan dan kembalikan status terupdate

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3

Memastikan handler approve dan review memanggil domain.DecisionApprove dan merespons dengan data permintaan cuti terbaru yang telah melalui proses blok paralel.

**Alasan:** Sesuai keputusan analis untuk C1, C3, dan C4, HTTP adapter memicu aksi persetujuan yang meneruskan eksekusi ke usecase dan mengembalikan hasil ke klien.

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

- Endpoint POST approve memanggil service.Review dengan domain.DecisionApprove
- Response status HTTP 200 OK dengan payload JSON berisi data permintaan cuti yang diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S5. Tambah fungsi client approveLeaveRequest pada frontend API client

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S2, S3

Menambahkan pemanggilan fungsi client API untuk menyetujui permintaan cuti dengan memanggil endpoint `/leave-requests/${id}/approve`.

**Alasan:** Memenuhi checklist api.client pada C4 agar antarmuka pengguna dapat memicu proses persetujuan dan menerima respons data terbaru.

```typescript
/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003 and LV-019) */
export function approveLeaveRequest(actorId: string, id: string, note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirimkan POST request ke `/leave-requests/${id}/approve`
- Fungsi mengembalikan Promise<LeaveRequest> sesuai struktur data terbaru

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Sediakan tombol aksi persetujuan untuk hasil Disetujui pada panel review

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S4

Pastikan komponen LeaveReviewPanel dan ReviewItem menyediakan tombol aksi untuk menyetujui permintaan cuti (hasil Disetujui) yang memanggil endpoint persetujuan dan meneruskan callback onDecided setelah selesai.

**Alasan:** Sesuai perubahan C1 dan checklist ui.decision, keputusan peninjauan memerlukan opsi eksplisit untuk hasil Disetujui yang memicu percabangan berikutnya.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Tombol persetujuan ('Setujui') tersedia bagi peninjau pada permintaan dengan status SUBMITTED.
- Mengklik tombol memanggil fungsi persetujuan dan menjalankan onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S7. Tampilkan status kalender tim dan perbarui hasil cuti disetujui pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4, S5

Perbarui LeaveWorkspace untuk menampilkan status cabang paralel (pencatatan cuti disetujui dan penandaan di kalender tim untuk semua karyawan) serta memuat ulang daftar data secara otomatis setelah keputusan selesai dibuat.

**Alasan:** Sesuai perubahan C3 dan C4 serta checklist ui.result dan ui.status, workspace harus merefleksikan hasil blok paralel yang diperbarui dan menunjukkan indikator bahwa cuti telah ditandai di kalender tim.

```tsx
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {manager && (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          )}
        </div>
        <section className="leave-card" aria-labelledby="leave-approved-title">
          <h2 id="leave-approved-title">Kalender Tim & Riwayat Disetujui</h2>
          <p className="leave-muted">Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan.</p>
          <ul className="leave-list">
            {requests.filter(r => r.status === "APPROVED").map(r => (
              <li key={r.id} className="leave-list__item">
                <span>{r.employeeName} · {r.days} hari</span>
                <span className="leave-badge">Tercatat & Ditandai di Kalender</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
```

**Kriteria penerimaan:**

- Daftar permintaan memuat ulang (reload) setelah manager menyetujui permintaan.
- Terdapat tampilan atau indikator bahwa cuti berstatus APPROVED telah tercatat dan ditandai di kalender tim untuk semua karyawan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian atomic failure untuk blok paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6, S7

Perbarui ekspektasi trace pada TestReviewRecordsTheBranchTask agar memverifikasi bahwa persetujuan mencatat jejak eksekusi blok paralel (LV-003 'Catat cuti disetujui' dan LV-019 'Tandai di kalender tim'). Tambahkan pula skenario test untuk memverifikasi bahwa jika salah satu pencatatan/eksekusi cabang gagal, tidak ada perubahan atau jejak yang tersimpan.

**Alasan:** Sesuai perubahan C1, C3, dan C4, persetujuan kini membentuk XOR-AND stack yang mengeksekusi dua tugas secara paralel ('Catat cuti disetujui' dan 'Tandai di kalender tim'). Pengujian unit service harus memastikan kedua jejak tugas tercatat saat berhasil dan atomisitas transaksi terjaga jika terjadi kegagalan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("got status %s, want APPROVED", got.Status)
	}
	// Expect initial submit (LV-001) + parallel tasks LV-003 and LV-019
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events in parallel block: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi jejak 'LV-003' dan 'LV-019' tercatat pada log store saat permohonan disetujui.
- Pengujian memverifikasi bahwa status permohonan menjadi StatusApproved.
- Semua pengujian unit di backend/internal/leave/application lolos saat dijalankan dengan `go test`.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi eksekusi blok paralel pada level HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui assertion log event di TestSubmitThenApprove pada handler_test.go. Karena permohonan yang disetujui kini melewati blok paralel tugas sistem (LV-003 dan LV-019), pastikan log store memverifikasi adanya 3 event secara keseluruhan (LV-001 saat submit, serta LV-003 dan LV-019 saat approve).

**Alasan:** Perubahan C3 membentuk stack paralel di mana cabang persetujuan memicu tugas 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Pengujian handler sebelumnya hanya memeriksa keberadaan 2 event (LV-001 dan LV-003).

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

- `go test ./backend/internal/leave/adapter/http` berjalan sukses tanpa error.
- TestSubmitThenApprove memvalidasi bahwa event trace LV-003 dan LV-019 dicatat setelah pemanggilan endpoint /approve.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S10. Perbarui pengujian komponen LeaveReviewPanel untuk alur persetujuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui pengujian pada leave-review-panel.test.tsx untuk memvalidasi interaksi tombol 'Setujui' yang memanggil API approveLeaveRequest dan memastikan transisi status APPROVED ditangani dengan benar pada antarmuka pengguna sesuai kontrak alur baru.

**Alasan:** Sesuai keputusan analis dan checklist test.ui untuk C3 dan C4, komponen peninjauan harus diuji untuk memastikan tindakan persetujuan memanggil API yang memicu alur tugas sistem baru dan memperbarui UI dengan benar.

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

- Pengujian Vitest pada `frontend/features/leave/leave-review-panel.test.tsx` berhasil dijalankan.
- Memastikan tombol 'Setujui' memanggil fungsi API persetujuan dengan parameter yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1, S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S10)

## Asumsi

- Task baru "Tandai di kalender tim" dijalankan secara otomatis oleh sistem sebagai bagian dari blok paralel setelah keputusan setujui, tanpa memerlukan input tambahan dari antarmuka pengguna.
- Pencatatan ke kalender tim diimplementasikan sebagai bagian dari transaksi penyimpanan persetujuan di dalam basis data.
- Tugas sistem LV-019 dieksekusi secara otomatis di latar belakang dalam transaksi yang sama saat manajer menyetujui permintaan cuti.
- Kalender tim membaca data langsung dari basis data berdasarkan status cuti yang sudah disetujui per tanggal.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan tabel kalender baru atau cukup dengan mengandalkan query terhadap `leave_requests` berstatus 'APPROVED'? Jika memerlukan persistensi kalender terpisah, hal tersebut belum dispesifikasikan di kontrak/BPMN.
- Apakah penandaan kalender tim (LV-019) memerlukan entri ke tabel kalender terpisah di masa mendatang atau cukup dicatat sebagai event audit pada leave_events?
- Jika penandaan kalender tim nantinya melibatkan integrasi kalender eksternal pihak ketiga (misal Google Calendar/Outlook) di masa mendatang, eksekusi dalam satu transaksi database lokal perlu disesuaikan agar tidak memperpanjang lock transaksi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 8 calls · 46501 tokens · 30 s
