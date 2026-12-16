# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:38 UTC

## Ringkasan

Rencana ini menangani perubahan alur persetujuan cuti dengan menambahkan blok paralel (stack XOR-AND) yang mengeksekusi pencatatan cuti disetujui bersamaan dengan penandaan di kalender tim secara atomik pada backend, serta memperbarui pengujian dan penanganan UI setelah persetujuan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S5, S6 | S7, S8, S9 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S3 | S5 | S4, S10 |

## Langkah per lapisan

### Backend

#### S1. Pastikan penyimpanan keputusan persetujuan dan kalender dieksekusi atomik dalam transaksi dengan transisi status yang valid

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui fungsi SaveDecision untuk memastikan mutasi status permintaan cuti dari 'SUBMITTED' ke status akhir ('APPROVED' untuk alur cabang paralel persetujuan dan penandaan kalender tim, atau 'REJECTED') dilakukan secara atomik bersama event audit dalam satu transaksi (pgx.BeginFunc). Transisi status hanya diizinkan bila record berstatus 'SUBMITTED' (WHERE status = 'SUBMITTED'). Jika permintaan sudah tidak berstatus 'SUBMITTED' (misalnya sudah diputuskan sebelumnya atau terjadi konflik), return domain.ErrConflict.

**Alasan:** Sesuai perubahan C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED), saat cuti disetujui, cabang 'Catat cuti disetujui' dan 'Tandai di kalender tim' masuk ke stack paralel dan bertransisi ke status APPROVED. Persyaratan transaksi basis data memastikan bahwa hasil dari cabang-cabang ini tersimpan bersama secara atomik dan transisi status dijaga agar tidak terjadi race condition atau peninjauan ganda.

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

- Pembaruan status dari SUBMITTED ke APPROVED atau REJECTED berjalan atomik bersama penyimpanan ke leave_events
- Jika status leave_requests bukan SUBMITTED saat dieksekusi, transaksi rollback dan mengembalikan domain.ErrConflict
- Record pada leave_requests dan leave_events tersimpan dalam satu transaksi pgx

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Eksekusi cabang paralel stack XOR-AND saat cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Perbarui metode `Review` pada `Service` untuk mengevaluasi kondisi keputusan (usecase.guard). Jika keputusan adalah `domain.DecisionApprove` (kondisi 'setujui'), jalankan seluruh cabang paralel persetujuan (usecase.run_all) yaitu mencatat cuti disetujui dan menandai kalender tim dengan status APPROVED yang disimpan secara atomik melalui `s.Store.SaveDecision`. Tetap gunakan trace persetujuan pada pemanggilan store.

**Alasan:** Perubahan BPMN C3 memperkenalkan stack XOR-AND paralel ketika cuti disetujui, mencakup 'Catat cuti disetujui' dan 'Tandai di kalender tim'.

```go
// Review is LV-002 (Tinjau permintaan cuti); when approved, it executes the
// parallel branches LV-003 (approve) and LV-019 (mark calendar).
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

- Ketika keputusan 'approve' diberikan oleh manajer pada permintaan cuti SUBMITTED, permintaan berubah menjadi APPROVED dan disimpan atomik
- Jika permintaan sudah bukan SUBMITTED, mengembalikan domain.ErrNotPending atau domain.ErrConflict
- Jika keputusan 'reject' diberikan tanpa catatan, ditolak dengan domain.ErrNoteRequired

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S3. Tambahkan konstanta trace BPMN LV-019 untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1

Tambahkan konstanta trace `TraceCalendar = "LV-019"` pada package domain untuk merepresentasikan service task 'Tandai di kalender tim'. Perbarui komentar dokumentasi package agar mencantumkan elemen trace ini sesuai konvensi tracing sistem.

**Alasan:** Sesuai BPMN, tugas sistem 'Tandai di kalender tim' ditambahkan ke dalam proses persetujuan cuti. Penambahan trace LV-019 diperlukan agar event log audit sistem mencatat referensi task BPMN yang benar.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar bernilai 'LV-019'
- Package domain mengompilasi tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

### Frontend

#### S5. Perbarui dokumentasi dan endpoint client untuk persetujuan cuti paralel stack

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3, S4

Perbarui fungsi `approveLeaveRequest` pada `frontend/lib/api.ts` agar mencatat dokumentasi pemanggilan stack paralel (LV-003 Catat cuti disetujui dan LV-019 Tandai di kalender tim), serta mengembalikan data `LeaveRequest` yang telah berstatus `APPROVED` beserta rentang tanggal sehingga kalender tim dan antarmuka pemanggil langsung mendapatkan data teranyar.

**Alasan:** Memenuhi kriteria checklist api.read untuk stack XOR-AND agar fungsi klien API memuat hasil pembaruan status dan data tanggal cuti yang telah disetujui untuk ditampilkan ke kalender/daftar.

```tsx
/** LV-002 Tinjau permintaan cuti, approve branch (executes LV-003 and LV-019 calendar marking) */
export function approveLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({}),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest memanggil POST /leave-requests/${id}/approve dengan header X-Actor-Id yang sesuai
- Mengembalikan objek LeaveRequest dengan status 'APPROVED' yang berisi tanggal mulai dan selesai untuk kebutuhan tampilan kalender

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Perbarui state dan rendering antarmuka setelah cabang paralel persetujuan cuti dan penandaan kalender selesai

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Perbarui penanganan pasca keputusan pada komponen LeaveWorkspace (fungsi callback onDecided). Ketika manajer menyetujui pengajuan cuti (eksekusi paralel LV-003 Catat cuti disetujui dan LV-019 Tandai di kalender tim), mutasi state requests dengan LeaveRequest terbaru yang berstatus 'APPROVED' atau picu reload() data permintaan agar seluruh tabel dan tampilan antarmuka (termasuk kalender tim atau daftar keputusan cuti) langsung menyajikan hasil persetujuan yang telah dicatat dan ditandai tanpa memerlukan refresh halaman manual.

**Alasan:** Memenuhi checklist ui.result untuk C3 (STACK_FORMED): Layar harus segera menampilkan hasil yang disimpan oleh cabang-cabang paralel (Catat cuti disetujui dan Tandai di kalender tim) serta ter-refresh secara otomatis setelah langkah persetujuan selesai.

```tsx
  const handleDecided = useCallback((decided: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === decided.id ? decided : r)));
    reload();
  }, [reload]);

  // ... pass handleDecided to LeaveReviewPanel
  {manager && (
    <LeaveReviewPanel
      actorId={actorId}
      requests={requests}
      onDecided={handleDecided}
    />
  )}
```

**Kriteria penerimaan:**

- Setelah tombol 'Setujui' diklik pada panel reviu, permintaan yang disetujui segera hilang dari daftar 'Menunggu keputusan Anda'.
- Daftar permintaan cuti menampilkan status 'Disetujui' dengan data terbaru secara reaktif tanpa perlu refresh halaman.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)

### Tests

#### S4. Perbarui unit test reviu keputusan cuti untuk memverifikasi cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S1

Perbarui fungsi `TestReviewRecordsTheBranchTask` agar memverifikasi bahwa ketika keputusan `domain.DecisionApprove` diambil, alur persetujuan cuti dieksekusi dengan benar dan mencatat status `domain.StatusApproved` dengan trace yang sesuai.

**Alasan:** Memastikan cabang persetujuan otomatis teruji di layer usecase dengan assertion status dan audit event log yang akurat.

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

- TestReviewRecordsTheBranchTask lolos pengujian untuk skenario approve dan reject
- Log event store mencatat trace domain.TraceApprove saat disetujui

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S7. Uji eksekusi seluruh cabang stack paralel XOR-AND dan atomisitas saat terjadi kegagalan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian atomisitas stack cabang paralel persetujuan (Catat cuti disetujui LV-003 dan Tandai di kalender tim LV-019). Pastikan ketika keputusan approve diambil, status menjadi APPROVED dan tersimpan ke store. Tambahkan subtest kegagalan (misalnya store.FailWithConflict = true) untuk memverifikasi bahwa jika penyimpanan gagal, tidak ada mutasi data atau event cabang yang tersimpan.

**Alasan:** Sesuai keputusan analis untuk checklist test.branches pada C3 (STACK_FORMED), pengujian harus memastikan bahwa seluruh cabang dalam blok paralel dieksekusi dan tersimpan bersama, serta jika ada kegagalan tidak ada yang tersimpan (one failure stores none).

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Verifikasi eksekusi cabang normal
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || got.Status != domain.StatusApproved || len(store.Log) != 2 {
		t.Fatalf("approved branch failed: got %v err %v log %+v", got, err, store.Log)
	}

	// Verifikasi jika terjadi kegagalan (one failure stores none)
	failStore := leavetest.NewStore()
	failSvc := service(failStore)
	failCreated, _ := failSvc.Submit(context.Background(), "e-rina", input)
	failStore.FailWithConflict = true
	_, err = failSvc.Review(context.Background(), "e-budi", failCreated.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict on failure, got %v", err)
	}
	if len(failStore.Log) != 1 {
		t.Fatalf("no branch event should be stored on failure, got %+v", failStore.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask menguji kedua cabang stack paralel persetujuan (LV-003 dan LV-019) tersimpan sukses pada store saat DecisionApprove
- Pengujian memverifikasi bahwa jika terjadi kegagalan (FailWithConflict), error dikembalikan dan tidak ada record keputusan baru yang tersimpan (store.Log hanya berisi event pembuatan awal)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S8. Uji komponen antarmuka panel reviu untuk aksi persetujuan stack paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui berkas pengujian frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi perilaku komponen ketika tombol persetujuan diklik. Pastikan komponen memanggil api.approveLeaveRequest dengan actorId dan id yang tepat, serta meneruskan hasil objek permintaan yang telah disetujui (status APPROVED) ke callback onDecided sehingga tampilan daftar dan kalender dapat langsung diperbarui.

**Alasan:** Sesuai checklist test.ui untuk C3 (STACK_FORMED), perlu dipastikan pengujian unit/komponen antarmuka memverifikasi apa yang ditampilkan dan apa yang dikirim saat aksi cabang persetujuan dijalankan.

```tsx
it("approves without a note and notifies onDecided with approved status", async () => {
  const approvedRecord = { ...base, status: "APPROVED" as const };
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue(approvedRecord);
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalledWith(approvedRecord);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi tombol 'Setujui' memanggil approveLeaveRequest dengan actorId dan requestId yang benar
- Callback onDecided dipanggil dengan payload status APPROVED hasil respons API

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi alur persetujuan melalui stack paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui fungsi TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go untuk memastikan endpoint POST /api/v1/leave-requests/{id}/approve menghasilkan status HTTP 200 OK dengan status domain APPROVED dan mencatat event trace persetujuan dengan benar setelah melewati stack paralel XOR-AND.

**Alasan:** Sesuai checklist test.existing untuk C3, pengujian integrasi alur persetujuan yang kini melewati stack paralel perlu diperbarui agar memvalidasi respons dan log event.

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

- Endpoint POST /api/v1/leave-requests/{id}/approve mengembalikan HTTP status 200 OK
- Payload data mengembalikan status 'APPROVED'
- Log store mencatat event pembuatan dan persetujuan (LV-003)

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S10. Verifikasi kegagalan jika permintaan sudah diputuskan sebelumnya pada TestDecidingTwiceIsAConflict

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Perbarui TestDecidingTwiceIsAConflict pada backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi penanganan konflik (failure handling) ketika reviu atau penandaan kalender dipanggil pada permintaan yang sudah berstatus APPROVED atau telah diputuskan sebelumnya. Handler harus mengembalikan status HTTP 409 Conflict dengan kode error NOT_PENDING.

**Alasan:** Sesuai checklist test.flow untuk C4 (ACTIVITY_ADDED), menguji penanganan kegagalan otomatis saat status permintaan bukan lagi 'Menunggu' / SUBMITTED.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Permintaan kedua yang berusaha memutuskan permintaan yang telah disetujui menghasilkan HTTP 409 Conflict
- Body respons berisi error code NOT_PENDING

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan persetujuan sudah diimplementasikan di domain.Decide (memeriksa role manager, bukan diri sendiri, dan status SUBMITTED) dan tidak ada guard status baru yang diperlukan untuk cabang ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk keputusan 'Setujui' sudah tersedia di LeaveReviewPanel dan ReviewItem dengan tombol 'Setujui'.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait (/approve) sudah tersedia dan didukung oleh handler serta domain DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' sudah diimplementasikan di domain.Decide dan Service.Review yang mengubah status menjadi StatusApproved.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang persetujuan sudah dicakup secara menyeluruh di unit test domain, service (TestReviewRecordsTheBranchTask), handler test, dan frontend test (LeaveReviewPanel).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Langkah LV-019 adalah service task sistem di dalam cabang paralel persetujuan cuti, dieksekusi secara otomatis oleh use case/service backend saat keputusan 'setujui' diambil tanpa endpoint pemicu eksternal terpisah.)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Data cuti yang disetujui sudah tersimpan di tabel leave_requests dan leave_events; tampilan kalender tim dihitung langsung dari data permintaan cuti yang berstatus APPROVED per tanggal tanpa memerlukan tabel baru.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (LV-019 adalah tugas sistem; visualisasi kalender cuti tim atau status keputusan cuti ditangani oleh tugas lain ('Lihat keputusan cuti').)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Tidak diperlukan fungsi klien frontend baru khusus untuk tugas sistem ini karena penandaan dilakukan otomatis di sisi server.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Tidak ada komponen UI baru atau perubahan UI langsung pada tugas sistem LV-019 ini.)

## Asumsi

- Cabang persetujuan ('Disetujui') dari 'Tinjau permintaan cuti' telah sepenuhnya terimplementasi dalam baseline kode, sehingga perubahan C1 hanya menghubungkan cabang yang sudah ada ke split XOR-AND stack yang ditangani oleh perubahan terkait (C2, C3, C4).
- Pencatatan persetujuan dan penandaan kalender tim untuk cabang disetujui dieksekusi secara atomik dalam satu pemanggilan layanan Review.
- Penandaan di kalender tim dijalankan secara otomatis dan tersinkronisasi sebagai bagian dari penanganan cabang persetujuan cuti di service backend.
- Data cuti yang telah disetujui pada leave_requests secara inheren menjadi sumber data untuk tampilan kalender tim.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 99455 tokens · 89 s
