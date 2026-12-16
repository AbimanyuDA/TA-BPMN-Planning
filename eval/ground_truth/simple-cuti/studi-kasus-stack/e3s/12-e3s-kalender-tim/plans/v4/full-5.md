# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:01 UTC

## Ringkasan

Rencana ini menambahkan alur cabang persetujuan cuti yang diikuti blok paralel (XOR-AND stack), mencakup tugas pencatatan persetujuan cuti dan penandaan otomatis pada kalender tim. Implementasi mencakup migrasi tabel baru `team_calendar_events`, penyesuaian domain dan use case untuk melacak tugas paralel, integrasi endpoint HTTP, pembaruan antarmuka untuk manajer/karyawan, serta pengujian end-to-end.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Tandai di kalender tim"). · τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas Tandai di kalender tim memerlukan tabel atau log khusus selain pencatatan event pada leave_events?
- **Perlu dikonfirmasi**: Bagaimana struktur tabel atau penyimpanan spesifik untuk data kalender tim yang menampilkan cuti per tanggal untuk semua karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S8 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S2, S3 | S1, S5 | - | S10, S11 |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S9 | S10, S12 |

## Langkah per lapisan

### Database

#### S2. Buat tabel team_calendar_events untuk mencatat kalender cuti

**CREATE** `backend/migrations/000003_team_calendar_events.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menambahkan migrasi skema basis data baru yang membuat tabel `team_calendar_events` untuk mencatat jadwal cuti tim yang telah disetujui, terhubung ke `leave_requests` dan `employees`.

**Alasan:** C4 menambahkan tugas 'Tandai di kalender tim' yang menampilkan cuti yang disetujui per tanggal untuk semua karyawan. Tabel ini diperlukan agar data kalender tersimpan dan dapat disinkronkan dalam satu transaksi saat persetujuan.

```sql
CREATE TABLE team_calendar_events (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CHECK (end_date >= start_date)
);
CREATE INDEX idx_team_calendar_dates ON team_calendar_events (start_date, end_date);
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Foreign key ke `leave_requests` dan `employees` terpasang dengan valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat script rollback migrasi team_calendar_events

**CREATE** `backend/migrations/000003_team_calendar_events.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Menyediakan file rollback untuk menghapus tabel `team_calendar_events` jika migrasi dibatalkan.

**Alasan:** Mengikuti konvensi penomoran dan pairing migrasi up/down yang ada pada direktori backend/migrations.

```sql
DROP TABLE IF EXISTS team_calendar_events;
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar_events.down.sql berhasil menghapus tabel team_calendar_events tanpa menyisakan relasi yang rusak.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk menyinkronkan status persetujuan dan event kalender dalam satu transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Modifikasi method `SaveDecision` untuk mengeksekusi insert ke `team_calendar_events` jika keputusan adalah `APPROVED`, di dalam transaksi database yang sama dengan update `leave_requests` dan event audit.

**Alasan:** Sesuai C3 dan C4, pencatatan cuti yang disetujui dan penandaan di kalender tim berada di dalam blok paralel (stack XOR-AND) yang keduanya harus selesai dan disimpan secara bersamaan (state.sync_all).

```go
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
INSERT INTO team_calendar_events (request_id, employee_id, start_date, end_date, created_at)
VALUES ($1, $2, $3, $4, $5)`, req.ID, req.EmployeeID, req.StartDate, req.EndDate, req.DecidedAt)
    if err != nil {
        return fmt.Errorf("insert calendar event: %w", err)
    }
}
return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
```

**Kriteria penerimaan:**

- Ketika req.Status adalah 'APPROVED', entri dibuat di team_calendar_events dan leave_requests berstatus 'APPROVED' dalam transaksi yang sama.
- Jika salah satu query gagal, seluruh transaksi di-rollback sehingga tidak ada perubahan status tanpa pencatatan kalender.
- Ketika req.Status adalah 'REJECTED', tidak ada data yang dimasukkan ke team_calendar_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S4. Perbarui konstanta trace BPMN dan model domain untuk penandaan kalender tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceCalendar (LV-019) dan perbarui metode Traces() pada Decision untuk mengembalikan trace cabang paralel persetujuan cuti dan penandaan kalender tim, serta tambahkan properti CalendarMarked pada LeaveRequest.

**Alasan:** Sesuai perubahan C1 dan C4, tugas baru LV-019 (Tandai di kalender tim) berjalan saat cuti disetujui bersamaan dengan LV-003, sehingga trace BPMN dan status hasil penandaan perlu didefinisikan di domain.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

type LeaveRequest struct {
	ID             string     `json:"id"`
	EmployeeID     string     `json:"employee_id"`
	EmployeeName   string     `json:"employee_name"`
	StartDate      time.Time  `json:"start_date"`
	EndDate        time.Time  `json:"end_date"`
	Days           int        `json:"days"`
	Reason         string     `json:"reason"`
	Status         Status     `json:"status"`
	ReviewerID     string     `json:"reviewer_id,omitempty"`
	ReviewNote     string     `json:"review_note"`
	CalendarMarked bool       `json:"calendar_marked"`
	CreatedAt      time.Time  `json:"created_at"`
	DecidedAt      *time.Time `json:"decided_at,omitempty"`
}

func (d Decision) Traces() []string {
	if d == DecisionApprove {
		return []string{TraceApprove, TraceCalendar}
	}
	return []string{TraceReject}
}
```

**Kriteria penerimaan:**

- Konstanta TraceCalendar bernilai 'LV-019' terdefinisi.
- Method DecisionApprove.Traces() mengembalikan slice [TraceApprove, TraceCalendar].
- DecisionReject.Traces() mengembalikan slice [TraceReject].
- LeaveRequest memiliki field CalendarMarked bernilai boolean.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Jalankan cabang paralel dan otomasi kalender tim pada Review service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S1, S2, S3

Perbarui method Review() pada Service agar menyimpan keputusan untuk setiap trace task yang dihasilkan (LV-003 dan LV-019) secara atomik serta menyetel CalendarMarked menjadi true saat disetujui.

**Alasan:** Sesuai spesifikasi C1, C3, dan C4, saat permintaan disetujui, sistem harus mengeksekusi kedua cabang paralel (LV-003 dan LV-019) dan menyimpan hasilnya.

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
	if decision == domain.DecisionApprove {
		decided.CalendarMarked = true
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

- Jika decision adalah DecisionApprove, SaveDecision dipanggil untuk TraceApprove (LV-003) dan TraceCalendar (LV-019).
- LeaveRequest yang dikembalikan memiliki CalendarMarked bernilai true saat disetujui.
- Jika salah satu penyimpanan trace gagal, proses review mengembalikan error.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui HTTP handler untuk memproses persetujuan cuti dan mengembalikan data hasil penandaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Pastikan handler approve dan review mengembalikan data LeaveRequest lengkap termasuk flag CalendarMarked saat disetujui.

**Alasan:** Handler HTTP meneruskan aksi persetujuan ke usecase dan mengembalikan status termutakhir kepada pemanggil API.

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

- Endpoint POST /leave-requests/{id}/approve memicu review dengan DecisionApprove.
- Response JSON mengandung data LeaveRequest dengan field calendar_marked.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui tipe LeaveRequest dan fungsi klien approveLeaveRequest di frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Tambahkan field calendar_marked pada tipe LeaveRequest dan buat/perbarui fungsi approveLeaveRequest untuk memanggil endpoint persetujuan cuti.

**Alasan:** Memungkinkan layar frontend membaca status bahwa cuti telah ditandai di kalender tim serta melakukan aksi persetujuan.

```tsx
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewer_id?: string;
  review_note: string;
  calendar_marked: boolean;
  created_at: string;
  decided_at?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003 & LV-019) */
export function approveLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequest memiliki properti calendar_marked: boolean.
- Fungsi approveLeaveRequest mengirim request POST ke /leave-requests/${id}/approve dan mengembalikan Promise<LeaveRequest>.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Sediakan tombol aksi persetujuan Disetujui pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Perbarui komponen LeaveReviewPanel dan ReviewItem untuk memastikan aksi 'Disetujui' (tombol Setujui) tersedia bagi manajer saat meninjau pengajuan cuti yang berstatus SUBMITTED, memanggil endpoint approveLeaveRequest serta memperbarui callback onDecided.

**Alasan:** Sesuai perubahan C1 pada BPMN, aktivitas 'Tinjau permintaan cuti' menghasilkan outcome 'Disetujui' yang mengarah ke eksekusi stack paralel berikutnya.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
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
        <strong>{request.employeeName}</strong> · {request.days} hari
      </div>
      <button type="button" disabled={submitting} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia untuk setiap item cuti yang menunggu keputusan.
- Mengklik 'Setujui' memanggil approveLeaveRequest dengan ID aktor dan ID permohonan yang sesuai.
- Callback onDecided terpanggil setelah aksi persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Tampilkan status kalender tim pada permohonan cuti yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6, S7

Perbarui tampilan workspace cuti agar permohonan yang berstatus disetujui (APPROVED) menampilkan status atau indikator bahwa cuti telah ditandai pada kalender tim untuk semua karyawan.

**Alasan:** Sesuai C4 dan checklist ui.status, sistem mengeksekusi 'Tandai di kalender tim' secara otomatis setelah persetujuan, sehingga UI perlu menampilkan keterangan kalender tim pada status item cuti.

```tsx
{requests.map((req) => (
  <div key={req.id} className="leave-status-row">
    <span>{req.employeeName} ({req.days} hari)</span>
    <span className={`status-badge status-${req.status.toLowerCase()}`}>
      {req.status === "APPROVED" ? "Disetujui · Ditandai di kalender tim" : req.status}
    </span>
  </div>
))}
```

**Kriteria penerimaan:**

- Permohonan dengan status APPROVED menampilkan teks indikator 'Ditandai di kalender tim'.
- Daftar permohonan memuat data terbaru setelah reload atau peninjauan selesai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan tugas cabang paralel persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S8, S9

Perbarui tabel test case dan asersi pada TestReviewRecordsTheBranchTask agar mencakup pencatatan seluruh tugas dalam blok paralel persetujuan ('Catat cuti disetujui' dan 'Tandai di kalender tim' LV-019), serta memastikan penolakan tetap mencatat trace penolakan.

**Alasan:** Perubahan C1, C3, dan C4 membentuk stack XOR-AND di mana persetujuan memicu tugas paralel. Pengujian unit pada application service harus memastikan setiap trace cabang paralel terekam dalam log store setelah proses Review.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		traces   []string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, []string{"LV-003", "LV-019"}},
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
			if store.Log[1+i].Trace != tr {
			t.Fatalf("%s: log[%d] got trace %s, want %s", c.decision, 1+i, store.Log[1+i].Trace, tr)
			}
		}
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi status persetujuan menghasilkan status APPROVED dan mencatat trace LV-003 serta LV-019 pada leavetest.Store
- Pengujian memverifikasi status penolakan tetap mencatat trace penolakan sesuai kontrak domain
- Semua pengujian unit service_test.go lulus tanpa error

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove untuk memvalidasi log aktivitas cabang paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SETUJU-SPLIT

Bergantung pada: S5

Perbarui asersi log pada TestSubmitThenApprove di handler_test.go agar memeriksa keberadaan log event dari kedua tugas paralel (LV-003 dan LV-019) setelah endpoint persetujuan dipanggil.

**Alasan:** Perubahan C3 mengubah alur eksekusi persetujuan menjadi blok paralel. Pengujian integrasi handler harus memverifikasi bahwa endpoint /approve memicu pencatatan aktivitas cabang paralel secara lengkap.

```go
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-003" || store.Log[2].Trace != "LV-019" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
```

**Kriteria penerimaan:**

- Pengujian TestSubmitThenApprove berhasil lolos dengan 3 event log tercatat (LV-001 saat submit, LV-003 dan LV-019 saat approve)
- Response status HTTP tetap 200 OK dengan field status bernilai APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Tambahkan pengujian penanganan pasca-persetujuan pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan test case pada leave-review-panel.test.tsx untuk memverifikasi pemanggilan fungsi persetujuan dan pembaruan callback onDecided ketika manajer menyetujui permintaan cuti.

**Alasan:** Perubahan C4 menambahkan tugas otomatis 'Tandai di kalender tim' setelah persetujuan. Komponen review UI perlu diuji untuk memastikan aksi persetujuan tetap berjalan dengan benar dan memicu alur yang diharapkan.

```tsx
  it("triggers onDecided with approved status when approve button is clicked", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalledWith({ ...base, status: "APPROVED" });
  });
```

**Kriteria penerimaan:**

- Test case memverifikasi tombol Setujui memanggil api.approveLeaveRequest dengan actorId dan requestId yang sesuai
- Callback onDecided dipanggil dengan data permintaan yang diperbarui
- Semua pengujian pada leave-review-panel.test.tsx lulus

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.sync_all`: ditangani (S1, S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk keputusan disetujui sudah ditangani oleh fungsi domain yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.run_all`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.read`: tidak berlaku (Tidak ada penambahan endpoint baca baru karena data hasil simpan menggunakan struktur data yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.result`: tidak berlaku (Tidak ada perubahan layar UI yang menampilkan hasil blok paralel secara langsung selain pembaruan daftar status yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.ui`: tidak berlaku (Komponen antarmuka peninjauan tidak mengalami perubahan struktur render selain alur persetujuan standar yang sudah diuji.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S12)

## Asumsi

- Keputusan disetujui menggunakan alur dan status yang sudah ada pada domain.
- Tindakan Tandai di kalender tim dijalankan secara otomatis di sisi sistem dalam transaksi yang sama saat persetujuan dicatat.
- Sistem kalender tim diimplementasikan sebagai bagian dari layanan penyimpanan dan pencatatan event cuti yang sudah ada.
- Tugas sistem LV-019 berjalan otomatis tanpa memerlukan intervensi pengguna melalui layar terpisah.

## Risiko

- Apakah penandaan kalender tim perlu mendukung pembatalan cuti atau penghapusan jadwal di masa mendatang jika ada perubahan status lanjutan dari BPMN?
- Kegagalan penulisan pada tabel `team_calendar_events` di dalam transaksi yang sama akan membatalkan seluruh proses persetujuan cuti, pastikan integritas relasi foreign key ke tabel employees/leave_requests terpenuhi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 10 calls · 56919 tokens · 56 s
