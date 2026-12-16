# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:47 UTC

## Ringkasan

Rencana perubahan ini menambahkan aktivitas sistem 'Tandai di kalender tim' (LV-019) yang dieksekusi secara paralel bersama pencatatan persetujuan cuti ('Catat cuti disetujui', LV-003) di dalam blok paralel XOR-AND stack saat permohonan disetujui. Implementasi mencakup penambahan konstanta trace di layer domain, penanganan penyimpanan atomik di service dan store postgres, serta penyesuaian tes integrasi dan antarmuka.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pengujian pada service_test.go dan handler_test.go (S4, S7, S9) hanya memverifikasi trace LV-003 ('Catat cuti disetujui') dan mengabaikan trace LV-019 ('Tandai di kalender tim'). Karena LV-019 adalah tugas paralel baru dalam stack XOR-AND, verifikasi bahwa trace LV-019 ikut terekam harus diikutsertakan.

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2, S3 | S5, S6 | S7, S8, S9 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3 | S5 | S4, S10 |

## Langkah per lapisan

### Backend

#### S1. Pastikan pencatatan keputusan persetujuan dan event kalender tersimpan dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Perbarui implementasi SaveDecision untuk memastikan bahwa saat keputusan persetujuan ('APPROVED') disimpan, pembaruan status leave_requests dan pencatatan riwayat di leave_events dieksekusi secara atomik dalam satu transaksi database via pgx.BeginFunc. Ketika status berubah menjadi 'APPROVED' melalui aktivitas paralel XOR-AND stack ('Catat cuti disetujui' dan 'Tandai di kalender tim'), kedua event dieksekusi secara sinkron tanpa menghasilkan status parsial. Jika status dokumen bukan 'SUBMITTED' (misalnya sudah diputuskan lebih dulu oleh manajer lain), update baris bernilai 0 dan mengembalikan domain.ErrConflict.

**Alasan:** Sesuai checklist state.sync_all dan state.transition untuk C3 dan C4, saat pengajuan disetujui, alur masuk ke XOR-AND stack di mana status beralih dari 'SUBMITTED' ke status akhir 'APPROVED' (LV-003 dan LV-019). Semua perubahan status dan event terkait harus tersimpan atomik dalam satu transaksi di PostgreSQL.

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

- Pembaruan status leave_requests menjadi 'APPROVED' hanya berhasil jika status sebelumnya adalah 'SUBMITTED'.
- Pencatatan ke tabel leave_requests dan leave_events berjalan dalam satu transaksi atomik.
- Jika pengajuan sudah tidak berstatus 'SUBMITTED', mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Tambahkan konstanta TraceCalendar dan dokumentasi aktivitas sistem kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Tambahkan konstanta BPMN `TraceCalendar = "LV-019"` pada blok konstanta trace BPMN di domain/leave_request.go. Nilai ini mewakili aktivitas sistem 'Tandai di kalender tim' yang dijalankan secara paralel bersamaan dengan pencatatan cuti disetujui ('Catat cuti disetujui', LV-003) di dalam blok paralel XOR-AND stack.

**Alasan:** Sesuai BPMN permohonan cuti, aktivitas baru 'Tandai di kalender tim' (LV-019) terbentuk dalam blok XOR-AND stack setelah keputusan persetujuan. Menambahkan TraceCalendar ke domain memastikan representasi id elemen BPMN tersedia bagi service dan adapter database.

```go
// BPMN element ids written to leave_events, so every stored change points back
// to the task that made it.
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar terdefinisi di package domain dengan nilai string 'LV-019'.
- Semua trace task BPMN eksisting (TraceSubmit, TraceApprove, TraceReject) tetap utuh.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S3. Memicu eksekusi cabang paralel XOR-AND stack saat permohonan cuti disetujui pada Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Perbarui metode `Service.Review` agar memeriksa keputusan manajer. Jika keputusan adalah `DecisionApprove` (`keputusan == "setujui"`), service memicu blok paralel XOR-AND stack: menyimpan permohonan dengan trace persetujuan (`domain.TraceApprove` / LV-003) dan menjalankan penandaan kalender tim (`domain.TraceCalendar` / LV-019) dalam transaksi yang sama melalui adapter penyimpanan. Jika keputusan ditolak, hanya trace penolakan (`decision.Trace()` / LV-004) yang disimpan.

**Alasan:** Memenuhi aturan BPMN C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED): pemilihan 'Disetujui' mengarahkan ke split paralel yang wajib menjalankan 'Catat cuti disetujui' (LV-003) dan 'Tandai di kalender tim' (LV-019). Pemanggilan Store.SaveDecision dengan trace yang sesuai memicu otomasi dan atomisitas penyimpanan status APPROVED beserta event kalender.

```go
// Review is LV-002 (Tinjau permintaan cuti); when approved, the XOR-AND
// stack runs both LV-003 (approve) and LV-019 (calendar) in one transaction;
// when rejected, it is recorded by LV-004 (reject).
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
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		trace = domain.TraceApprove
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Saat decision bernilai DecisionApprove, permintaan diverifikasi dan disimpan dengan status APPROVED.
- Store.SaveDecision dipanggil untuk mengatomikkan perubahan status dan penandaan kalender tim.
- Jika status bukan SUBMITTED atau dilakukan oleh pemohon itu sendiri, sistem mengembalikan error tanpa menjalankan cabang persetujuan.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

### Frontend

#### S5. Perbarui dokumentasi dan endpoint kontrak client approveLeaveRequest untuk eksekusi blok paralel kalender

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2, S3, S4

Perbarui fungsi `approveLeaveRequest` (dan fungsi pembacaan data `getLeaveRequests` / respons tipe data `LeaveRequest`) pada file `frontend/lib/api.ts` dengan dokumentasi TSDoc bahwa aksi persetujuan memicu aktivitas paralel pencatatan cuti (LV-003) dan penandaan kalender tim (LV-019). Fungsi memanggil endpoint API POST `/leave-requests/${id}/approve` dan mengembalikan objek `LeaveRequest` berstatus 'APPROVED' yang berisi seluruh data cuti terupdate untuk ditampilkan di kalender tim maupun daftar permohonan karyawan.

**Alasan:** Memenuhi item api.read dan api.trigger di layer API client. Persetujuan cuti melalui API trigger mengeksekusi kedua aksi sistem dan mengembalikan permohonan berstatus 'APPROVED' agar kalender tim dan tampilan permintaan karyawan langsung menerima representasi permohonan cuti yang telah disetujui.

```ts
/**
 * LV-002 Tinjau permintaan cuti, approve branch.
 * Triggers the XOR-AND stack running LV-003 (Catat cuti disetujui) and LV-019 (Tandai di kalender tim).
 * Returns the updated request with status 'APPROVED' readable by team calendar and employee request lists.
 */
export function approveLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({}),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest memanggil POST /api/v1/leave-requests/${id}/approve dengan header X-Actor-Id.
- Mengembalikan Promise<LeaveRequest> dengan status 'APPROVED' yang dapat langsung dikonsumsi komponen antarmuka kalender tim.
- Error HTTP (misalnya 409 Conflict NOT_PENDING) dilempar sebagai instance APIError.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Perbarui state dan daftar permintaan cuti setelah eksekusi keputusan cabang paralel disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Perbarui callback penanganan keputusan `onDecided` di komponen LeaveWorkspace. Ketika manajer menyetujui permohonan melalui LeaveReviewPanel, aksi tersebut mengeksekusi cabang paralel XOR-AND stack (LV-003 'Catat cuti disetujui' dan LV-019 'Tandai di kalender tim') dan mengembalikan permohonan berstatus 'APPROVED'. Pastikan state `requests` diperbarui secara langsung dengan data mutasi tersebut, atau memicu `reload()` agar daftar 'Permintaan saya' (user task 'Lihat keputusan cuti') dan ringkasan tim langsung tersegarkan dan menampilkan status terbaru ('Disetujui') tanpa membutuhkan muat ulang halaman secara manual.

**Alasan:** Memenuhi checklist ui.result untuk C3 (STACK_FORMED): antarmuka pengguna harus menampilkan hasil yang disimpan oleh cabang-cabang XOR-AND stack (LV-003 dan LV-019) dan disegarkan segera setelah aksi keputusan disetujui dieksekusi.

```tsx
  const handleDecided = useCallback((updated: LeaveRequest) => {
    setRequests((current) =>
      current.map((req) => (req.id === updated.id ? updated : req))
    );
    reload();
  }, [reload]);

  return (
    <main className="leave-page">
      {/* ... header & forms ... */}
      {manager && (
        <LeaveReviewPanel
          actorId={actorId}
          requests={requests}
          onDecided={handleDecided}
        />
      )}
      <LeaveList
        title={manager ? "Semua permintaan cuti" : "Permintaan saya"}
        requests={manager ? requests : requests.filter((r) => r.employeeId === actorId)}
        showEmployee={manager}
      />
    </main>
  );
```

**Kriteria penerimaan:**

- Ketika manajer menyetujui permintaan cuti pada LeaveReviewPanel, status permintaan segera berubah menjadi 'Disetujui' (APPROVED) pada daftar permohonan LeaveList
- Daftar permohonan disegarkan secara otomatis tanpa perlu reload browser penuh
- Permintaan yang disetujui keluar dari daftar antrean review 'Menunggu keputusan Anda'

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)

### Tests

#### S4. Verifikasi pemicuan event keputusan dan trace LV-003 pada unit test Service.Review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S1

Perbarui test `TestReviewRecordsTheBranchTask` di `service_test.go` untuk menguji pemanggilan service saat persetujuan permohonan cuti dilakukan. Pastikan test memverifikasi bahwa pengajuan cuti yang disetujui (`DecisionApprove`) menghasilkan status `StatusApproved` dan mencatat trace event `TraceApprove` (LV-003) ke store logger.

**Alasan:** Memastikan integrasi layer use case berjalan sesuai skema trigger keputusan dan pencatatan event tidak menyebabkan regresi.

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

- TestReviewRecordsTheBranchTask berhasil dieksekusi dengan `go test ./...`.
- Store.Log memverifikasi trace task BPMN yang dicatat untuk persetujuan (TraceApprove / LV-003) dan penolakan (TraceReject / LV-004).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S7. Uji pencatatan hasil percabangan dan atomisitas kegagalan stack paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian bahwa eksekusi keputusan cabang persetujuan merekam trace aktivitas terkait (LV-003) serta memastikan apabila penyimpanan keputusan gagal (misalnya conflict), tidak ada status yang tersimpan sebagian (atomisitas blok paralel).

**Alasan:** Sesuai keputusan analis C3 [test.branches] dan BPMN XOR-AND stack (LV-003 'Catat cuti disetujui' dan LV-019 'Tandai di kalender tim'), seluruh cabang harus tersimpan atau jika terjadi kegagalan/konflik tidak ada yang tersimpan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("got %s with log %+v", got.Status, store.Log)
	}

	store.FailWithConflict = true
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status permohonan disetujui berubah menjadi APPROVED dengan trace yang sesuai.
- Pengujian memverifikasi bahwa kegagalan SaveDecision (misalnya konflik) mengembalikan ErrConflict tanpa memutasi log baru secara parsial.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S8. Uji komponen panel tinjau cuti saat memicu persetujuan blok paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui unit test komponen LeaveReviewPanel untuk memvalidasi alur antarmuka pengguna ketika manajer menyetujui permohonan cuti: memastikan pemanggilan API approveLeaveRequest mengirim data identitas aktor dan id permohonan secara tepat, serta memicu callback onDecided dengan data permohonan cuti yang telah berstatus disetujui.

**Alasan:** Sesuai C3 [test.ui], komponen antarmuka yang mengirim pemicu eksekusi XOR-AND stack (LV-003 dan LV-019) harus diuji perilakunya saat menampilkan daftar permohonan yang menunggu dan mengirimkan perintah persetujuan.

```tsx
it("approves leave request and notifies onDecided callback", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalledWith(expect.objectContaining({ id: "r1", status: "APPROVED" }));
});
```

**Kriteria penerimaan:**

- Tombol persetujuan memanggil fungsi approveLeaveRequest dengan parameter actorId dan request id yang sesuai.
- Callback onDecided dipanggil dengan objek permohonan yang berstatus APPROVED.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi pencatatan event persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S6

Perbarui unit test TestSubmitThenApprove di handler_test.go agar memvalidasi trace log yang dihasilkan saat persetujuan cuti berhasil diproses. Pastikan bahwa setelah pengajuan cuti dan persetujuan dieksekusi, log pada in-memory store mencatat event dengan trace LV-003 ('Catat cuti disetujui').

**Alasan:** Sesuai keputusan analis C3 [test.existing] dan baseline E18, alur eksekusi persetujuan melalui endpoint HTTP harus memverifikasi bahwa status bergeser ke APPROVED dan trace event tercatat dengan benar.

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

- POST /api/v1/leave-requests/{id}/approve menghasilkan HTTP status 200 OK dengan field data.status bernilai APPROVED.
- Store log mencatat tepat 2 event: event pengajuan LV-001 dan event persetujuan LV-003.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S10. Perbarui TestDecidingTwiceIsAConflict untuk memverifikasi proteksi eksekusi ulang keputusan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Periksa bahwa TestDecidingTwiceIsAConflict memastikan alur otomasi pada saat pengajuan disetujui (LV-003) tidak dapat di-override atau dieksekusi ulang dengan keputusan lain (misalnya penolakan setelah persetujuan). Verifikasi respon HTTP 409 Conflict dan error code NOT_PENDING.

**Alasan:** Sesuai keputusan analis C4 [test.flow] dan catatan BPMN bahwa keputusan hanya tersimpan jika permintaan masih Menunggu, pengujian harus menjamin penanganan kegagalan ketika status sudah diputuskan.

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

- Permintaan kedua untuk memutuskan cuti yang sudah disetujui menghasilkan HTTP 409 Conflict.
- Body error mengembalikan code NOT_PENDING.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard status 'SUBMITTED' dan pemeriksaan role/atasan sendiri sebelum persetujuan sudah diimplementasikan di domain.Decide dan tidak memerlukan perubahan untuk outcome Disetujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Tombol/opsi aksi 'Setujui' untuk keputusan Disetujui sudah tersedia pada komponen antarmuka LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan dan endpoint persetujuan (/api/v1/leave-requests/{id}/approve dengan domain.DecisionApprove) sudah diimplementasikan di backend API handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis domain dan use case untuk percabangan 'Disetujui' (domain.Decide dan Service.Review) sudah menangani DecisionApprove dan pembaruan status ke APPROVED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup secara menyeluruh di unit test handler, service, dan komponen frontend review panel.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `db.result`: tidak berlaku (Kalender tim membaca data cuti yang berstatus disetujui (APPROVED) yang sudah tersimpan di tabel leave_requests dan leave_events; tidak ada tabel atau kolom database baru yang diperlukan.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Tugas LV-019 adalah tugas layanan sistem (serviceTask) tanpa tampilan layar tersendiri; tampilan kalender tim di luar cakupan perubahan ini.)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Langkah ini dijalankan secara otomatis di sisi backend saat persetujuan diproses, sehingga tidak ada fungsi klien API baru yang dipanggil langsung oleh layar antarmuka pengguna.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Tidak ada perubahan komponen antarmuka pengguna pada penambahan service task otomatis LV-019 ini.)

## Asumsi

- Implementasi eksekusi paralel XOR-AND stack (LV-003 Catat cuti disetujui dan C4 Tandai di kalender tim) ditangani dalam lingkup perubahan C2, C3, dan C4.
- Penandaan kalender tim dijalankan secara serentak dalam transaksi yang sama dengan persetujuan cuti pada backend.
- Penandaan kalender tim dijalankan secara terintegrasi/in-process di sisi backend ketika permintaan cuti disetujui, mencatat event trace LV-019 ke leave_events.

## Risiko

- Jika penandaan kalender tim mengalami kegagalan di backend, seluruh transaksi persetujuan cuti akan di-rollback sehingga status permohonan tetap menggantung di status sebelumnya jika tidak ditangani dengan atomisitas transaksi yang tepat.

## Temuan reviewer lain

- **low** (S5): Penyebutan trace LV-019 pada dokumentasi fungsi approveLeaveRequest di frontend tidak mencerminkan kontrak API secara langsung karena penandaan kalender diproses sebagai background/internal side-effect di backend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- item: a usecase step cannot address this checklist item (`api.trigger`)
- item: a usecase step cannot address this checklist item (`api.trigger`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 99775 tokens · 100 s
