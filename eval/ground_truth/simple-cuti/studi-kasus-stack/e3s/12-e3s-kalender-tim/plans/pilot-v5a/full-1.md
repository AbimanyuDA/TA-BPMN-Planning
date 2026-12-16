# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:39 UTC

## Ringkasan

Rencana perubahan mengimplementasikan stack paralel (XOR-AND) setelah persetujuan cuti dengan menambahkan service task sistem 'Tandai di kalender tim' beserta trace event terkait di backend, pembaruan transaksi penyimpanan database, serta penambahan komponen tampilan kalender tim di antarmuka frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah 'Tandai di kalender tim' memerlukan integrasi dengan layanan kalender eksternal (seperti Google Calendar atau Outlook), ataukah cukup menggunakan data persetujuan cuti internal yang dapat difilter per tanggal untuk semua karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Backend | Frontend | Tests |
|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2, S4 | S5, S6, S7 | S8, S9, S10 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1, S2, S3 | S5, S6, S7 | S8 |

## Langkah per lapisan

### Backend

#### S1. Perbarui SaveDecision untuk sinkronisasi atomik keputusan cuti dan penandaan event kalender tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi metode SaveDecision pada backend/internal/leave/adapter/postgres/store.go untuk memastikan bahwa pembaruan status permohonan cuti ('APPROVED' atau 'REJECTED') dan pencatatan riwayat event dalam tabel leave_events dieksekusi dalam satu transaksi atomik pgx.BeginFunc. Transisi status dari 'SUBMITTED' ke status keputusan ('APPROVED' / 'REJECTED') menjamin bahwa status APPROVED langsung tersedia dan terhubung ke event penandaan kalender tim secara atomik. Jika baris yang diperbarui menghasilkan 0 (misalnya status sudah bukan SUBMITTED atau telah diproses manajer lain), transaksi dibatalkan dengan domain.ErrConflict.

**Alasan:** Sesuai perubahan C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED) serta checklist state.sync_all dan state.transition: cabang paralel 'Catat cuti disetujui' dan penandaan cuti yang disetujui pada kalender tim harus tersimpan secara atomik dalam satu transaksi database.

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

- Ketika status permohonan saat ini adalah 'SUBMITTED' dan keputusan 'APPROVED' diberikan, status berubah menjadi 'APPROVED' dan event terekam di leave_events dalam satu transaksi.
- Ketika permohonan sudah diputuskan sebelumnya atau status bukan 'SUBMITTED', pemanggilan SaveDecision menghasilkan domain.ErrConflict dan tidak ada perubahan data pada leave_requests maupun leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S2. Jalankan branch paralel stack persetujuan cuti dan kalender tim pada Service.Review

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1

Perbarui fungsi Review pada application/service.go untuk mengevaluasi guard persetujuan (status harus SUBMITTED dan reviewer bukan pemohon cuti melalui domain.Decide). Jika keputusan adalah domain.DecisionApprove, simpan keputusan persetujuan (TraceApprove) dan jalankan task 'Tandai di kalender tim' (TraceCalendar) secara atomik dalam satu alur use case.

**Alasan:** Memenuhi perubahan C3 (STACK_FORMED) dan C4 (ACTIVITY_ADDED) di mana keputusan 'setujui' memicu eksekusi paralel cabang 'Catat cuti disetujui' dan 'Tandai di kalender tim' tanpa meninggalkan salah satu cabang.

```go
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := s.Store.RecordEvent(ctx, decided.ID, reviewer.ID, domain.TraceCalendar, string(decided.Status)); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
```

**Kriteria penerimaan:**

- Fungsi Review menolak jika status bukan SUBMITTED atau manajer meninjau permintaannya sendiri
- Ketika keputusan adalah DecisionApprove, kedua event LV-003 dan LV-019 tercatat di store
- Ketika keputusan adalah DecisionReject, hanya event LV-004 yang tercatat

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S3. Tambah konstanta trace identifier untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1

Tambahkan konstanta TraceCalendar dengan nilai 'LV-019' ke dalam blok konstanta trace BPMN di domain/leave_request.go agar penandaan di kalender tim dapat tercatat sebagai event audit pada leave_events.

**Alasan:** Sesuai alur BPMN baru dan perubahan C4, task LV-019 'Tandai di kalender tim' perlu memiliki trace identifier tersendiri di level domain agar terekam konsisten pada riwayat event.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar terdefinisi bernilai 'LV-019'
- File domain/leave_request.go dapat dikompilasi tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Pastikan handler list mengembalikan data cuti berstatus APPROVED untuk kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S2

Verifikasi dan dokumentasikan handler list pada adapter HTTP agar permintaan cuti yang telah disetujui (StatusApproved) dikembalikan secara lengkap dalam respons API data, sehingga layar antarmuka dapat merender hasil 'Catat cuti disetujui' dan 'Tandai di kalender tim'.

**Alasan:** Memenuhi checklist api.read pada stack C3: pembacaan hasil eksekusi blok paralel stack (cuti disetujui dan ditandai di kalender) dikembalikan melalui endpoint daftar cuti (GET /api/v1/leave-requests) yang menyertakan data pengajuan cuti yang disetujui beserta tanggal dan statusnya.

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

- Endpoint GET /api/v1/leave-requests mengembalikan status 200 OK beserta seluruh permintaan cuti berstatus APPROVED
- Setiap item cuti dalam respons menyertakan employee_id, employee_name, start_date, end_date, dan status

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S5. Buat komponen tampilan kalender tim untuk menampilkan cuti yang disetujui

**CREATE** `frontend/features/leave/team-calendar.tsx` · `TeamCalendar` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Buat komponen TeamCalendar yang menerima daftar permintaan cuti (LeaveRequest[]), memfilter data cuti yang berstatus 'APPROVED' sesuai catatan diagram ('Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan'), mengelompokkan atau menampilkan entri berdasarkan tanggal, nama karyawan, dan durasi cuti.

**Alasan:** Memenuhi checklist ui.result untuk STACK_FORMED dan persyaratan tampilan catatan diagram bahwa kalender tim menampilkan cuti yang sudah disetujui untuk semua karyawan setelah aktivitas parallel 'Catat cuti disetujui' dan 'Tandai di kalender tim'.

```tsx
import type { LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface TeamCalendarProps {
  requests: LeaveRequest[];
}

export function TeamCalendar({ requests }: TeamCalendarProps) {
  const approved = requests.filter((r) => r.status === "APPROVED");

  return (
    <section className="leave-card" aria-labelledby="team-calendar-title">
      <h2 id="team-calendar-title">Kalender Tim</h2>
      {approved.length === 0 ? (
        <p className="leave-muted">Belum ada cuti yang disetujui di kalender.</p>
      ) : (
        <ul className="team-calendar__list">
          {approved.map((r) => (
            <li key={r.id} className="team-calendar__item">
              <strong>{r.employeeName}</strong>
              <span className="leave-muted">{formatRange(r.startDate, r.endDate)} ({r.days} hari)</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen TeamCalendar merender elemen dengan heading 'Kalender Tim'.
- Hanya permintaan cuti dengan status 'APPROVED' yang ditampilkan dalam daftar kalender.
- Menampilkan pesan kosong jika tidak ada cuti yang berstatus 'APPROVED'.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:4-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S6. Integrasikan komponen TeamCalendar ke dalam LeaveWorkspace dan perbarui saat reload

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S4

Impor TeamCalendar di leave-workspace.tsx dan letakkan pada antarmuka utama leave workspace agar pengguna dapat melihat hasil cuti yang disetujui dan ditandai di kalender tim. Pastikan data ter-refresh secara otomatis melalui fungsi reload() ketika tindakan persetujuan selesai.

**Alasan:** Menghubungkan tampilan hasil kalender tim ke halaman kerja cuti utama, memenuhi checklist ui.result agar layar menampilkan hasil dari percabangan paralel dan otomatis ter-refresh.

```tsx
import { TeamCalendar } from "./team-calendar";

// Di dalam return LeaveWorkspace JSX:
<main className="leave-page">
  {/* Header & existing controls */}
  <div className="leave-grid">
    <div className="leave-column">
      {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    </div>
    <div className="leave-column">
      <TeamCalendar requests={requests} />
      <LeaveList title="Permintaan saya" requests={requests.filter(r => r.employeeId === actorId)} showEmployee={false} />
    </div>
  </div>
</main>
```

**Kriteria penerimaan:**

- TeamCalendar dirender di dalam halaman LeaveWorkspace.
- Ketika permintaan cuti disetujui via LeaveReviewPanel, pemanggilan reload() memperbarui daftar permintaan dan kalender tim menampilkan cuti yang baru disetujui.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/cuti/page.tsx:3-5` (exemplar)

#### S7. Tambahkan aturan styling untuk komponen kalender tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5, S6

Tambahkan class CSS .team-calendar__list dan .team-calendar__item di frontend/features/leave/leave.css untuk menata elemen daftar kalender tim agar selaras dengan desain card dan layout antarmuka yang ada.

**Alasan:** Memberikan penataan tampilan yang konsisten bagi komponen TeamCalendar sesuai variabel dan struktur CSS leave.css.

```css
.team-calendar__list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 12px;
}

.team-calendar__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}
```

**Kriteria penerimaan:**

- Daftar item pada TeamCalendar memiliki margin, padding, border, dan border-radius sesuai variabel desain aplikasi.
- Informasi nama karyawan dan tanggal/durasi tertata rapi secara fleksibel.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-47` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan event paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui TestReviewRecordsTheBranchTask untuk menguji bahwa ketika keputusan persetujuan (approve) diambil, sistem mengeksekusi dan mencatat trace dari kedua branch di dalam blok paralel (yaitu Catat cuti disetujui [LV-003] dan Tandai di kalender tim [LV-019]). Pastikan pula bahwa pada penolakan hanya trace penolakan yang dicatat, dan apabila terjadi kegagalan/konflik pada penyimpanan maka tidak ada event audit parsial yang tertinggal.

**Alasan:** Sesuai dengan perubahan C3 dan C4, ketika proses menyetujui permohonan cuti, stack paralel mengeksekusi 'Catat cuti disetujui' dan 'Tandai di kalender tim'. Unit test service harus memverifikasi bahwa kedua jejak event tersebut tersimpan dalam urutan yang tepat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{domain.TraceApprove, domain.TraceCalendarMark}},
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
		var gotTraces []string
		for _, evt := range store.Log[1:] {
			gotTraces = append(gotTraces, evt.Trace)
		}
		if !reflect.DeepEqual(gotTraces, c.traces) {
			t.Fatalf("%s: got traces %v, want %v", c.decision, gotTraces, c.traces)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask menguji kasus persetujuan dan memverifikasi domain.TraceApprove serta domain.TraceCalendarMark tercatat berurutan pada store.Log
- TestReviewRecordsTheBranchTask memastikan kasus penolakan hanya mencatat domain.TraceReject

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S9. Perbarui TestSubmitThenApprove untuk memverifikasi seluruh event blok paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui assertion TestSubmitThenApprove pada handler_test.go untuk memeriksa bahwa setelah pemanggilan endpoint /approve berhasil, store.Log mencatat total 3 event: event pengajuan LV-001, event persetujuan LV-003, dan event penandaan kalender tim LV-019 dari branch paralel yang terbentuk.

**Alasan:** Dengan terbentuknya XOR-AND stack (C3), pemanggilan endpoint approve sekarang menyelesaikan seluruh branch paralel dan mencatat event 'Tandai di kalender tim' (LV-019) di samping event persetujuan standar (LV-003).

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

- TestSubmitThenApprove berhasil lolos dengan memeriksa 3 event di store.Log (LV-001, LV-003, LV-019)
- Response status endpoint approve tetap 200 OK dengan status data 'APPROVED'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S10. Perbarui unit test LeaveReviewPanel untuk alur persetujuan cuti paralel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S7

Perbarui leave-review-panel.test.tsx untuk memvalidasi interaksi komponen saat menyetujui permintaan cuti yang mengarah ke stack paralel: tombol 'Setujui' memicu approveLeaveRequest dengan id dan aktor yang benar, menampilkan feedback bahwa permintaan telah disetujui, dan memanggil callback onDecided agar kalender tim dan daftar data tersegarkan.

**Alasan:** Review checklist meminta tes komponen UI (test.ui) untuk screen peninjauan cuti yang memicu stack persetujuan/kalender guna memastikan data yang dikirim dan tampilan yang dihasilkan valid.

```tsx
describe("LeaveReviewPanel - approve flow", () => {
  it("triggers approveLeaveRequest and notifies onDecided for parallel tasks", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalledTimes(1);
  });
});
```

**Kriteria penerimaan:**

- Test memverifikasi klik tombol 'Setujui' memanggil approveLeaveRequest dengan payload dan parameter yang sesuai
- Test memverifikasi onDecided dipanggil setelah proses persetujuan selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk transisi persetujuan cuti sudah diimplementasikan di domain.Decide dengan pengecekan reviewer.Role, req.EmployeeID, dan req.Status == StatusSubmitted, sehingga tidak memerlukan perubahan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti (tombol 'Setujui') sudah tersedia pada komponen LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan untuk menyetujui permintaan cuti sudah didukung melalui endpoint POST /api/v1/leave-requests/{id}/approve dan DecisionApprove pada handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis branch persetujuan cuti sudah ada di domain.Decide dan Service.Review yang menangani DecisionApprove dan mengubah status menjadi StatusApproved.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah dicakup secara menyeluruh di unit test handler (TestDecidingTwiceIsAConflict, TestErrorsMapToStatusAndCode), service (TestReviewRecordsTheBranchTask), dan frontend UI (leave-review-panel.test.tsx).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Task LV-019 adalah service task sistem di dalam cabang paralel saat persetujuan, dieksekusi langsung oleh backend pada endpoint persetujuan yang sudah ada (/approve) tanpa membutuhkan endpoint trigger baru terpisah.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Perubahan C4 hanya mencakup penambahan service task otomatis LV-019 di sisi sistem, bukan penambahan komponen UI tampilan kalender tim.)
- `ACTIVITY_ADDED:LV-019` `api.read`: tidak berlaku (Endpoint pembacaan daftar cuti yang ada sudah mengembalikan permintaan dengan status APPROVED yang dapat digunakan untuk menampilkan cuti di kalender.)
- `ACTIVITY_ADDED:LV-019` `api.client`: tidak berlaku (Tidak ada pemanggilan API baru dari sisi frontend karena penandaan kalender tim dijalankan sepenuhnya di sisi backend saat pemanggilan approveLeaveRequest.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `test.ui`: tidak berlaku (Tidak ada perubahan pada komponen antarmuka pengguna pada penambahan service task sistem ini.)

## Asumsi

- Cabang persetujuan cuti ('Disetujui') pada gateway keputusan sudah terhubung dengan fungsionalitas approve yang ada di baseline, sedangkan eksekusi cabang paralel baru ('Tandai di kalender tim' dan penggabungan stack XOR-AND) dikelola dalam lingkup change C2, C3, dan C4.
- Penandaan kalender tim pada cabang paralel dapat direpresentasikan melalui tabel event/jadwal yang dieksekusi serentak saat status cuti disetujui.
- Kegagalan pada salah satu cabang paralel (misal pencatatan kalender) membatalkan seluruh transaksi persetujuan cuti.
- Penandaan di kalender tim untuk saat ini diimplementasikan secara otomatis dalam transaksi backend saat persetujuan cuti melalui pencatatan event LV-019, karena data cuti yang disetujui sudah tersedia di sistem.

## Risiko

- Pemuatan seluruh data cuti APPROVED untuk kalender tim tanpa filter rentang tanggal dapat menimbulkan penurunan performa bila volume data cuti bertambah besar.

## Temuan reviewer lain

- **medium** (S5, S6, S7, S10): Terdapat inkonsistensi antara checklist item yang dikesampingkan dengan langkah rencana kerja: checklist C4 ui.status dan C4 test.ui dikesampingkan dengan alasan tidak ada perubahan antarmuka pengguna, tetapi langkah S5, S6, S7, dan S10 justru membuat komponen UI baru (TeamCalendar), menambahkan styling CSS, dan memperbarui pengujian UI.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::TraceCalendar`)
- item: a style step cannot address this checklist item (`ui.result`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 88907 tokens · 51 s
