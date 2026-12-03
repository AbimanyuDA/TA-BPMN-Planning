# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:57 UTC

## Ringkasan

Rencana ini menambahkan alur persetujuan cuti baru yang mengarah ke blok paralel (AND join/split) yang mencakup pencatatan cuti yang disetujui dan pengisian rencana serah terima oleh karyawan. Rencana mencakup migrasi basis data, domain logic, use case, endpoint HTTP baru, komponen UI form serah terima, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C3 'api.parallel' dikesampingkan dengan alasan belum membutuhkan endpoint paralel terpisah, padahal blok paralel baru memerlukan endpoint rute HTTP yang didaftarkan ke router/mux agar handler serah terima pada S6 dapat diakses oleh pemanggil.
- **Perlu dikonfirmasi**: Apakah catatan wajib diisi ketika keputusan disetujui pada jalur baru ini?
- **Perlu dikonfirmasi**: Bagaimana detail penyimpanan data untuk rencana serah terima pada tugas baru 'Isi rencana serah terima'?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail pengganti dan pekerjaan pada rencana serah terima di tingkat basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S7 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | - | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S3, S4 | - | S10 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6 | S8, S9 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi tabel handover_plans dan perbarui status cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan migrasi 000003_handover_plans.up.sql untuk memperbarui check constraint status pada leave_requests agar mencakup status baru ('HANDOVER_PENDING' untuk blok paralel/sync status sebelum final 'APPROVED'), dan membuat tabel handover_plans yang mencatat pengganti (handover_employee_id) serta uraian tugas (tasks_description).

**Alasan:** Sesuai keputusan analis dan catatan diagram C4, cuti baru final disetujui setelah rencana serah terima diisi secara paralel. Perlu tabel handover_plans untuk menyimpan data serah terima dan pembaruan check constraint status di leave_requests.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    handover_employee_id TEXT NOT NULL REFERENCES employees (id),
    tasks_description TEXT NOT NULL CHECK (char_length(tasks_description) > 0),
    submitted_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql dapat dijalankan tanpa error di database postgres.
- Status 'HANDOVER_PENDING' dapat disimpan ke dalam tabel leave_requests.
- Tabel handover_plans terbuat dengan foreign key valid ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback 000003_handover_plans.down.sql

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback down migration untuk menghapus tabel handover_plans dan mengembalikan constraint status pada leave_requests ke kondisi semula.

**Alasan:** Konsistensi dengan konvensi proyek migrations yang selalu menyertakan file up dan down berpasangan.

```sql
DROP TABLE IF EXISTS handover_plans;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_handover_plans.down.sql berjalan sukses dan mengembalikan skema ke revisi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui aturan domain persetujuan, serah terima, dan validasi join blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Perbarui fungsi domain untuk mencatat status persetujuan, penyelesaian cabang serah terima (SubmitHandover), dan guard sebelum finalisasi status (Finalize atau evaluasi status akhir) agar langkah setelah blok paralel menolak diproses jika cabang 'Catat cuti disetujui' dan 'Isi rencana serah terima' belum selesai.

**Alasan:** Perubahan BPMN C3 dan C4 mensyaratkan cuti baru final setelah rencana serah terima diisi di samping persetujuan manajer. Domain harus memvalidasi kelengkapan kedua cabang paralel sebelum melangkah ke proses setelah blok.

```go
var (
	ErrNotOwner            = errors.New("only requester can submit handover")
	ErrInvalidHandoverPlan = errors.New("handover plan must not be empty")
	ErrParallelIncomplete  = errors.New("parallel branches not completed")
)

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrNotOwner
	}
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(tasks) == "" {
		return LeaveRequest{}, ErrInvalidHandoverPlan
	}
	next := r
	next.HandoverDone = true
	next.SubstituteID = substituteID
	next.HandoverTasks = tasks
	return next, nil
}

func (r LeaveRequest) EnsureJoinReady() error {
	if r.Status != StatusApproved || !r.HandoverDone {
		return ErrParallelIncomplete
	}
	return nil
}
```

**Kriteria penerimaan:**

- Fungsi SubmitHandover mengembalikan error ErrNotOwner jika pemanggil bukan pemilik permohonan
- Fungsi SubmitHandover mengembalikan error ErrInvalidHandoverPlan jika substituteID atau tasks kosong
- EnsureJoinReady menolak dengan ErrParallelIncomplete jika Status != StatusApproved atau HandoverDone masih false

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S4. Tambahkan method use case untuk pengisian rencana serah terima dan guard join blok paralel

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Menambahkan struct HandoverInput dan method SubmitHandover pada Service untuk mengeksekusi penyelesaian cabang serah terima dan memeriksa sinkronisasi blok paralel sebelum finalisasi.

**Alasan:** Sesuai checklist usecase.branch, usecase.handler, usecase.complete_each, dan usecase.after_block, aplikasi perlu menyediakan method untuk memproses submit rencana serah terima dan memverifikasi kelengkapan semua cabang paralel sebelum mengeksekusi langkah setelah blok join.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.SubstituteID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandover(ctx, updated); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) CompleteHandoverAndJoin(ctx context.Context, req domain.LeaveRequest) error {
	return req.EnsureJoinReady()
}
```

**Kriteria penerimaan:**

- Service.SubmitHandover memvalidasi actor dan memanggil method domain SubmitHandover
- Service.SubmitHandover menyimpan perubahan melalui Store
- Service memblokir eksekusi lanjutan jika EnsureJoinReady mengembalikan ErrParallelIncomplete

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui handler persetujuan cuti untuk memastikan keputusan approve diteruskan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Memastikan handler HTTP approve pada adapter memanggil peninjauan dengan domain.DecisionApprove.

**Alasan:** Memenuhi checklist api.decision agar endpoint persetujuan cuti memproses cabang approve yang mengarah ke pemecahan paralel XOR-AND stack.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- POST /leave-requests/{id}/approve memanggil review dengan nilai domain.DecisionApprove
- Mengembalikan status 200 OK dengan payload keputusan jika review berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

#### S6. Tambahkan handler HTTP untuk submit rencana serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan method handover pada HTTP handler untuk mendecode payload HandoverInput, memanggil Service.SubmitHandover, dan merespons dengan hasil permohonan yang diperbarui.

**Alasan:** Sesuai checklist api.endpoint, diperlukan endpoint untuk mencatat rencana serah terima yang memvalidasi masukan dan menghubungkan ke use case terkait.

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint handover dengan JSON valid memanggil Service.SubmitHandover
- Menghasilkan HTTP 400 jika JSON tidak valid atau field wajib kosong
- Menghasilkan HTTP 200 dengan objek data cuti saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Sediakan tombol aksi persetujuan pada panel tinjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen review cuti pada `LeaveReviewPanel` agar menampilkan tombol 'Setujui' yang memanggil fungsi persetujuan (`approveLeaveRequest`) dan memicu callback `onDecided` saat ditekan oleh manager.

**Alasan:** Sesuai keputusan C1 dan checklist ui.decision, manager memerlukan kontrol antarmuka langsung untuk menyetujui permintaan cuti.

```tsx
async function handleApprove(requestId: string) {
  try {
    await approveLeaveRequest(actorId, requestId);
    onDecided();
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Gagal menyetujui permintaan.");
  }
}

// Pada ReviewItem:
<div className="leave-review__actions">
  <button type="button" className="leave-button" onClick={() => handleApprove(request.id)}>
    Setujui
  </button>
</div>
```

**Kriteria penerimaan:**

- Tombol 'Setujui' tersedia pada item permintaan cuti yang berstatus SUBMITTED dan bukan milik manager yang bersangkutan.
- Menekan tombol 'Setujui' mengeksekusi approveLeaveRequest dengan actorId dan id permintaan, lalu memanggil onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen form rencana serah terima tugas karyawan

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S6

Implementasikan form pengisian rencana serah terima (`HandoverPlanForm`) yang memuat input siapa yang menggantikan (handoverTo) dan pekerjaan apa yang diserahkan (tasks). Tangani state pengiriman form dan error handling sesuai konvensi LeaveRequestForm.

**Alasan:** BPMN C4 menambahkan aktivitas 'Isi rencana serah terima' (LV-020) bagi karyawan agar cuti dapat diselesaikan.

```tsx
import { FormEvent, useState } from "react";
import { APIError, submitHandoverPlan } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function HandoverPlanForm({ actorId, requestId, onSubmitted }: HandoverPlanFormProps) {
  const [handoverTo, setHandoverTo] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, requestId, { handoverTo, tasks });
      onSubmitted();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input type="text" required value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm dapat menerima actorId, requestId, dan callback onSubmitted.
- Form menyediakan input untuk pengganti (handoverTo) dan rincian pekerjaan (tasks).
- Menampilkan pesan galat saat pengiriman gagal dan memanggil onSubmitted saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan aturan styling untuk form rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Perbarui file stylesheet `leave.css` dengan aturan spesifik untuk tata letak input form serah terima serta pemanfaatan token variabel CSS global yang sudah ada.

**Alasan:** Sesuai checklist style.screen, komponen layar baru memerlukan styling konsisten dengan elemen form dan kartu cuti lainnya.

```css
.handover-plan-form {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.handover-plan-form textarea {
  min-height: 96px;
  resize: vertical;
  font: inherit;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
}
```

**Kriteria penerimaan:**

- Field formulir rencana serah terima menggunakan variabel desain yang ada (--space, --radius, --color-line).
- Area teks (textarea) dapat disesuaikan ukurannya secara vertikal dan memiliki tata letak yang rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui pengujian HTTP handler untuk memeriksa konflik keputusan dan status cabang persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Sesuaikan pengujian TestDecidingTwiceIsAConflict di backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi transisi keputusan approve dan penolakan konflik sesuai cabang alur persetujuan baru.

**Alasan:** Sesuai keputusan analis C1 dan C3, pengujian pada handler HTTP perlu memastikan bahwa cabang persetujuan berjalan semestinya dan percobaan keputusan ganda tetap menghasilkan respon konflik HTTP 409 NOT_PENDING.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve failed: got %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestDecidingTwiceIsAConflict lulus saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Permintaan approve berhasil terlebih dahulu kemudian permintaan reject mengembalikan status 409 dengan code NOT_PENDING.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S11. Tambahkan skenario pengujian error untuk alur pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Tambahkan test cases di dalam TestErrorsMapToStatusAndCode untuk endpoint pengisian rencana serah terima (handover), mencakup validasi otorisasi peran/karyawan dan payload input.

**Alasan:** Sesuai keputusan analis C4 [test.flow], TestErrorsMapToStatusAndCode harus mencakup verifikasi permission check dan validasi error untuk aktivitas baru 'Isi rencana serah terima'.

```go
		{"manager submits", "POST", "/api/v1/leave-requests", "e-budi", valid, http.StatusForbidden, "FORBIDDEN"},
		{"employee approves", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"missing request", "POST", "/api/v1/leave-requests/nope/approve", "e-budi", `{}`, http.StatusNotFound, "NOT_FOUND"},
		{"manager fills handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-budi", `{"delegateId":"e-dimas","notes":"Tugas harian"}`, http.StatusForbidden, "FORBIDDEN"},
		{"handover invalid delegate", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"delegateId":"","notes":""}`, http.StatusBadRequest, "BAD_REQUEST"},
```

**Kriteria penerimaan:**

- Pengujian TestErrorsMapToStatusAndCode mencakup endpoint handover untuk skenario forbidden dan bad request.
- Semua skenario pengujian error pada handler HTTP lulus saat dijalankan dengan go test.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan atasan sudah ditangani oleh fungsi domain yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: tidak berlaku (Endpoint persetujuan dan pengisian rencana belum membutuhkan endpoint paralel terpisah.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Progres cabang belum ditampilkan secara terpisah pada antarmuka saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Tes yang ada sudah mencakup alur persetujuan dasar.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S11)

## Asumsi

- Keputusan setujui menggunakan nilai 'approve' seperti yang sudah ada pada domain decision.
- Tugas baru 'Isi rencana serah terima' dan paralel stack akan ditangani oleh perubahan terpisah dari analis lain.
- Perubahan struktur proses C3 dan penambahan tugas baru ditangani secara bertahap.
- Logika basis data saat ini sudah memadai untuk mendukung status permintaan cuti.
- Rencana serah terima disimpan terkait dengan ID permintaan cuti.
- Form rencana serah terima memerlukan masukan nama pengganti dan deskripsi pekerjaan.

## Risiko

- Apakah ada batas waktu (deadline) pengisian rencana serah terima sebelum pengajuan cuti otomatis kedaluwarsa atau dibatalkan?
- Apakah pengganti serah terima (handover_employee_id) boleh sama dengan pemohon cuti (employee_id) atau perlu validasi tambahan di level BPMN/domain?
- Bagaimana sinkronisasi status akhir pada database jika kedua cabang paralel (pencatatan cuti disetujui dan pengisian serah terima) selesai tidak berurutan? Perlu konfirmasi definisi status akhir pada diagram BPMN (apakah memerlukan status intermediate baru seperti AWAITING_HANDOVER).
- Apakah karyawan pengganti harus dipilih dari daftar karyawan aktif di sistem atau cukup berupa teks bebas nama pengganti?
- Apakah urutan penyelesaian antara persetujuan manajer ('Catat cuti disetujui') dan pengisian serah terima ('Isi rencana serah terima') dibatasi secara sekuensial atau murni independen/paralel dalam BPMN?
- Bagaimana mekanisme notifikasi atau pemicu transisi otomatis saat kedua cabang paralel (approve dan handover) telah selesai dipenuhi?
- Race condition saat cabang 'Catat cuti disetujui' dan 'Isi rencana serah terima' diselesaikan secara bersamaan menuju join gateway jika konkurensi tidak dikunci pada layer database/domain.

## Temuan reviewer lain

- **medium** (S8): Komponen UI HandoverPlanForm pada S8 dibuat tetapi tidak ada langkah yang mendaftarkannya atau menampilkannya di halaman/view karyawan yang relevan saat status cuti berada pada HANDOVER_PENDING.
- **low** (S1, S3): Penamaan status 'HANDOVER_PENDING' ditentukan secara mandiri pada rencana; pastikan sinkronisasi penamaan status dan representasi state join disepakati sesuai kontrak sistem.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 56199 tokens · 82 s
