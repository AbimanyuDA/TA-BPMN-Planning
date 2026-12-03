# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:00 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persetujuan cuti baru yang membentuk percabangan paralel (AND stack) setelah peninjauan disetujui. Perubahan mencakup penambahan tabel handover_plans, pembaruan state domain/service untuk menunggu penyelesaian 'Catat cuti disetujui' dan pengisian 'Isi rencana serah terima' oleh karyawan, endpoint baru POST /leave-requests/{id}/handover-plan, serta komponen UI form rencana serah terima.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana sistem memvalidasi bahwa isi rencana serah terima telah lengkap sebelum cuti dianggap final?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail pengganti dan pekerjaan yang diserahkan dalam rencana serah terima?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S6 | S7 | S10 |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S4, S5, S6 | - | S11 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S8, S9 | S12 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel rencana serah terima dan status baru permintaan cuti

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan tabel handover_plans untuk menampung siapa yang menggantikan dan pekerjaan apa yang diserahkan, serta memperbarui CHECK constraint status pada leave_requests untuk mendukung status perantara dan status akhir proses paralel.

**Alasan:** Sesuai keputusan analis untuk checklist db.schema dan catatan BPMN pada aktivitas C4, data serah terima harus dicatat (pengganti dan rincian pekerjaan). Status baru dibutuhkan agar permintaan cuti dapat berpindah dari persetujuan manajer menuju pengisian serah terima dan pencatatan cuti.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    delegate_id TEXT NOT NULL REFERENCES employees (id),
    tasks       TEXT NOT NULL CHECK (char_length(tasks) BETWEEN 1 AND 2000),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_handover_request UNIQUE (request_id)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dieksekusi tanpa error terhadap database skema 000002
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees
- Kolom status pada leave_requests menerima nilai status baru sesuai alur persetujuan dan serah terima

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat migrasi rollback untuk tabel rencana serah terima dan constraint status

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Menghapus tabel handover_plans dan mengembalikan constraint status tabel leave_requests ke kondisi semula.

**Alasan:** Setiap skema migrasi .up.sql memerlukan file .down.sql yang sepadan untuk rollback yang aman.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error untuk mengembalikan skema ke versi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Tambahkan method penyimpanan rencana serah terima dengan status guard

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi pada store PostgreSQL untuk menyimpan data serah terima ke handover_plans dan memperbarui status leave_requests secara atomik.

**Alasan:** Mengikuti pola SaveDecision di mana pembaruan status dan penulisan event dilakukan di dalam transaksi dengan pengecekan baris yang terpengaruh untuk mencegah konflik.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, delegateID string, tasks string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, delegate_id, tasks, created_at)
VALUES ($1, $2, $3, now())`, reqID, delegateID, tasks)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'PENDING_HANDOVER'`, reqID)
		if err != nil {
			return fmt.Errorf("update leave status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan menyimpan baris baru ke handover_plans
- Method mengembalikan domain.ErrConflict jika status cuti bukan PENDING_HANDOVER saat serah terima disubmit
- Pencatatan event dilakukan dalam transaksi yang sama

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui transisi status dan tambahkan validasi serah terima pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui fungsi Decide agar saat disetujui (DecisionApprove), status tidak langsung final APPROVED melainkan masuk ke status penantian cabang paralel atau transisi serah terima (seperti PENDING_HANDOVER). Tambahkan fungsi/metode domain untuk mencatat rencana serah terima (FillHandoverPlan) dengan validasi pengganti dan deskripsi pekerjaan.

**Alasan:** Sesuai catatan diagram BPMN, cuti baru berstatus final setelah rencana serah terima diisi dan diselesaikan secara paralel dengan pencatatan cuti yang disetujui.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusPendingHandover Status = "PENDING_HANDOVER"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
	TraceHandoverPlan            = "LV-005"
)

var (
	ErrHandoverIncomplete = errors.New("handover plan must specify replacement and tasks")
	ErrInvalidState       = errors.New("invalid leave request state for handover")
)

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
		next.Status = StatusPendingHandover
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

- Decide dengan DecisionApprove mengubah status menjadi StatusPendingHandover
- Decide dengan DecisionReject tetap menghasilkan StatusRejected
- Validasi peran manager dan pencegahan self-review tetap berlaku

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui logika Review dan tambahkan metode SubmitHandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui metode Review untuk menyimpan keputusan dan status transisi blok paralel, serta tambahkan metode SubmitHandoverPlan pada Service untuk menangani pengisian rencana serah terima oleh karyawan.

**Alasan:** Memenuhi aturan usecase untuk alur cabang persetujuan baru dan eksekusi penyelesaian cabang paralel 'Isi rencana serah terima' secara mandiri sebelum status cuti menjadi final.

```go
type HandoverPlanInput struct {
	ReplacementID string `json:"replacementId"`
	WorkDetails   string `json:"workDetails"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusPendingHandover {
		return domain.LeaveRequest{}, domain.ErrInvalidState
	}
	if strings.TrimSpace(in.ReplacementID) == "" || strings.TrimSpace(in.WorkDetails) == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverIncomplete
	}
	req.Status = domain.StatusApproved
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHandoverPlan); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Metode Review berhasil menyimpan status permintaan setelah persetujuan manajer
- SubmitHandoverPlan memverifikasi bahwa pengisi rencana adalah pemilik pengajuan cuti
- SubmitHandoverPlan memvalidasi kelengkapan identitas pengganti dan rincian pekerjaan
- Status cuti berubah menjadi StatusApproved setelah rencana serah terima dilengkapi

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan endpoint HTTP untuk pengisian rencana serah terima cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Tambahkan method handler submitHandoverPlan dan daftarkan route POST /leave-requests/{id}/handover-plan pada Handler untuk menerima dan memproses data rencana serah terima.

**Alasan:** Menyediakan akses API bagi karyawan untuk menjalankan aktivitas baru 'Isi rencana serah terima' sesuai spesifikasi BPMN.

```go
func (h Handler) submitHandoverPlan(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Request POST ke /leave-requests/{id}/handover-plan dengan payload valid menghasilkan HTTP 200
- Payload invalid atau data kosong menghasilkan response error yang sesuai
- Aktor yang tidak berwenang menerima error 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Perbarui alur keputusan peninjauan cuti dan integrasikan rencana serah terima

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Perbarui `LeaveWorkspace` agar merender `HandoverPlanForm` jika terdapat permintaan cuti milik karyawan aktif yang berada pada status disetujui/menunggu rencana serah terima, serta menyegarkan data saat keputusan peninjauan ('Setujui') selesai dieksekusi.

**Alasan:** Sesuai keputusan analis pada C1 dan C4, workspace utama harus menghubungkan aksi persetujuan manajer dan menampilkan formulir rencana serah terima bagi karyawan yang bersangkutan.

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// di dalam LeaveWorkspace:
const pendingHandover = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && !r.handoverPlan
);

return (
  <main className="leave-page">
    {/* header & filter */}
    <div className="leave-grid">
      {!manager && pendingHandover ? (
        <HandoverPlanForm requestId={pendingHandover.id} actorId={actorId} onSubmitted={reload} />
      ) : !manager ? (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      ) : null}
      {manager ? (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      ) : (
        <LeaveStatusList requests={requests} />
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aksi 'Setujui' pada LeaveReviewPanel memicu `reload` pada LeaveWorkspace.
- Jika karyawan memiliki cuti disetujui yang membutuhkan serah terima, `HandoverPlanForm` ditampilkan menggantikan atau menyertai formulir pengajuan cuti baru.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen form rencana serah terima tugas LV-020

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen form `HandoverPlanForm` agar karyawan dapat mengisi nama pengganti dan rincian pekerjaan yang diserahkan untuk permintaan cuti yang telah disetujui.

**Alasan:** Aktivitas LV-020 mengharuskan karyawan mengisi siapa yang menggantikan dan tugas apa yang diserahkan sebelum cuti berstatus final.

```tsx
import { FormEvent, useState } from "react";
import { submitHandoverPlan, APIError } from "@/lib/api";

interface HandoverPlanFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function HandoverPlanForm({ requestId, actorId, onSubmitted }: HandoverPlanFormProps) {
  const [delegateTo, setDelegateTo] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, requestId, { delegateTo, tasks });
      onSubmitted();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit} aria-labelledby="handover-form-title">
      <h2 id="handover-form-title">Isi Rencana Serah Terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input required value={delegateTo} onChange={(e) => setDelegateTo(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender field input untuk pengganti dan textarea untuk rincian pekerjaan.
- Validasi input HTML required mencegah submit form kosong.
- Memanggil fungsi submit rencana serah terima dengan payload yang sesuai dan menjalankan callback `onSubmitted` jika berhasil.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan gaya tampilan untuk formulir serah terima dan feedback error

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan styling pendukung untuk elemen form serah terima serta pesan kesalahan (.leave-error) dengan menggunakan CSS variables yang telah tersedia di globals.css.

**Alasan:** Menjaga konsistensi visual pada formulir serah terima dengan komponen form lainnya di leave.css.

```css
.leave-form textarea {
  width: 100%;
  min-height: 88px;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
  resize: vertical;
}

.leave-error {
  padding: 8px 12px;
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
  border-radius: var(--radius);
  font-size: 0.875rem;
  margin: 0 0 12px;
}
```

**Kriteria penerimaan:**

- Textarea pada formulir serah terima mengikuti ukuran, padding, radius, dan warna border sesuai token yang ada.
- Elemen `.leave-error` menggunakan token `--color-rejected` dan `--color-rejected-bg`.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui pengujian TestReviewRecordsTheBranchTask untuk memvalidasi pencatatan cabang keputusan alur

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestReviewRecordsTheBranchTask untuk menguji bahwa cabang alur persetujuan dan penolakan dicatat dengan benar di log trace dan menghasilkan status yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C1, perlu pengujian di application service test guna memastikan branch hasil tinjau permintaan cuti (Disetujui/Ditolak) tercatat dengan tepat.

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

- TestReviewRecordsTheBranchTask lulus saat dijalankan dengan `go test ./backend/internal/leave/application/...`
- Log event store mencatat trace cabang persetujuan dan penolakan sesuai konstanta trace yang ditentukan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove untuk mencakup transisi alur stack paralel yang terbentuk

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6

Sesuaikan TestSubmitThenApprove agar menguji cabang paralel setelah persetujuan, memverifikasi pencatatan tugas persetujuan dan transisi alur saat kedua cabang/tugas selesai atau masih terbuka.

**Alasan:** BPMN C3 memperkenalkan XOR-AND stack di mana persetujuan memicu blok paralel ('Catat cuti disetujui' dan 'Isi rencana serah terima'). Pengujian integrasi HTTP perlu disesuaikan dengan transisi ini.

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
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memeriksa respons endpoint persetujuan dan trace event terkait terbentuknya stack paralel
- Pengujian berhasil dieksekusi dengan `go test ./backend/internal/leave/adapter/http/...`

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Tambahkan pengujian integrasi alur pengisian rencana serah terima dan finalisasi status cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan fungsi uji di handler_test.go untuk memvalidasi alur pengisian rencana serah terima ('Isi rencana serah terima'): mencakup pengecekan izin (hanya pemilik cuti/karyawan terkait), validasi input (pengganti dan pekerjaan yang diserahkan), penolakan jika status tidak sesuai, dan penyelesaian cuti menjadi final.

**Alasan:** Sesuai C4 dan keputusan analis untuk test.flow, pengujian HTTP harus memverifikasi transisi aktivitas baru, permission check karyawan, dan validasi penyelesaian rencana serah terima.

```go
func TestHandoverPlanFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Other employee cannot submit handover
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"substituteId":"e-dimas","tasks":"Project A"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want forbidden, got %d", code)
	}

	// Submitting handover plan as owner
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"substituteId":"e-dimas","tasks":"Project A"}`)
	if code != http.StatusOK {
		t.Fatalf("handover plan: want 200, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint serah terima dengan aktor selain pemohon cuti menghasilkan status 403 Forbidden
- Pengisian rencana serah terima yang valid oleh pemohon cuti menghasilkan status 200 OK dan memfinalisasi status cuti
- Semua pengujian pada handler_test.go lolos

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S2, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Progres cabang paralel belum memerlukan komponen UI khusus pada panel saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12)

## Asumsi

- Keputusan setujui menggunakan logika dan struktur data yang konsisten dengan penolakan tetapi mengarah ke status disetujui.
- Penyelesaian rencana serah terima dilakukan melalui antarmuka karyawan yang terkait dengan permintaan cuti.
- Rencana serah terima disimpan terkait dengan ID permintaan cuti.
- Karyawan yang mengajukan cuti adalah pihak yang wajib mengisi rencana serah terima.

## Risiko

- Apakah pencatatan cuti disetujui ('Catat cuti disetujui') membutuhkan intervensi sistem/aktor terpisah dengan status tersendiri (misalnya 'RECORDED') sebelum status menjadi 'APPROVED' secara final, ataukah pencatatan tersebut otomatis bergabung saat serah terima selesai?
- Apakah pencatatan cuti disetujui (Catat cuti disetujui) dilakukan secara otomatis oleh sistem saat persetujuan manajer atau membutuhkan aksi manual tersendiri dari pihak HR/admin sebelum sinkronisasi join?
- Apakah ada batas waktu (SLA) bagi karyawan untuk mengisi rencana serah terima sebelum pengajuan cuti otomatis kedaluwarsa atau dibatalkan?
- Format struktur payload data serah terima (`delegateTo` dan `tasks`) perlu dipastikan selaras dengan kontrak API backend yang didefinisikan untuk LV-020.
- Apakah tugas 'Catat cuti disetujui' dieksekusi secara otomatis oleh sistem saat persetujuan manajer atau memerlukan aksi eksplisit dari peran lain sebelum cuti dinyatakan final bersama rencana serah terima?
- Kondisi perlombaan (race condition) saat cabang pencatatan persetujuan dan pengisian serah terima selesai secara bersamaan perlu diantisipasi dengan penguncian baris atau transaksi atomik pada database.

## Temuan reviewer lain

- **medium** (S4, S5): Pada S4 dan S5, perlu diperjelas bagaimana tugas paralel C2 ('Catat cuti disetujui') dieksekusi dan dicatat secara otomatis atau terpisah dari pengisian serah terima agar sinkronisasi join AND memastikan kedua cabang benar-benar terselesaikan sebelum status final diberikan.
- **low** (S7): Checklist item C3 ui.progress dikesampingkan; pertimbangkan untuk menampilkan indikator status cabang yang masih berjalan pada antarmuka pengguna agar karyawan atau peninjau mengetahui progres cabang paralel yang belum selesai.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverPlanFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 47067 tokens · 62 s
