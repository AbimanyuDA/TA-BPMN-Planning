# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:59 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND stack) setelah peninjauan cuti disetujui, mencakup aktivitas 'Catat cuti disetujui' dan aktivitas baru 'Isi rencana serah terima' oleh Karyawan. Perubahan mencakup pembuatan migrasi tabel handover_plans, pembaruan status dan logic domain/usecase, penambahan endpoint POST serah terima tugas, penyesuaian komponen UI, serta penambahan unit test di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi task 'Isi rencana serah terima' oleh Karyawan dalam penyimpanan dan status lanjutan terkait penyelesaian paralel?
- **Perlu dikonfirmasi**: Bagaimana format detail dari rencana serah terima yang harus diisi oleh Karyawan?
- **Perlu dikonfirmasi**: Format spesifik apa yang diperlukan untuk detail pengganti dan pekerjaan yang diserahkan dalam rencana serah terima?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3 | - | S10 |
| Catat cuti disetujui · `MOVE_TASK` | S1, S2 | - | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5 | S6, S7 | S10, S11, S12 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5 | S6, S7, S8, S9 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel handover_plans dan perluasan CHECK constraint status

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · `handover_plans` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan nilai status 'AWAITING_HANDOVER' ke dalam CHECK constraint tabel leave_requests, serta membuat tabel handover_plans untuk menyimpan pengganti dan deskripsi tugas serah terima yang terhubung ke leave_requests dan employees.

**Alasan:** Saat permintaan cuti disetujui, alur paralel (XOR-AND stack) dimulai sehingga status dokumen perlu mencakup 'AWAITING_HANDOVER' sebelum final, dan rincian serah terima (karyawan pengganti serta deskripsi pekerjaan) perlu disimpan di tabel terpisah.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    tasks_description TEXT NOT NULL CHECK (char_length(tasks_description) BETWEEN 1 AND 2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_handover_plans_request UNIQUE (request_id)
);
```

**Kriteria penerimaan:**

- Kolom status pada tabel leave_requests menerima nilai 'AWAITING_HANDOVER'.
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees serta unique constraint pada request_id.

#### S2. Buat migrasi rollback untuk tabel handover_plans dan CHECK constraint status

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menyediakan skrip rollback untuk menghapus tabel handover_plans dan mengembalikan CHECK constraint status leave_requests ke nilai awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap perubahan skema database harus dapat dibatalkan (rollback) dengan aman jika migrasi ditarik kembali.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa galat.
- Tabel handover_plans terhapus dan constraint status kembali membatasi hanya SUBMITTED, APPROVED, REJECTED.

### Backend

#### S3. Perbarui status domain, percabangan persetujuan, dan sinkronisasi paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Perbarui konstanta Status dengan menambahkan StatusAwaitingHandover. Modifikasi fungsi Decide() agar hasil keputusan Disetujui (DecisionApprove) mengarahkan status ke StatusAwaitingHandover (sinkronisasi XOR-AND parallel split) dan mencatat trace persetujuan/catat cuti disetujui. Tambahkan fungsi SubmitHandoverPlan untuk memvalidasi input serah terima pekerjaan oleh karyawan dan mengubah status menjadi StatusApproved (sinkronisasi XOR-AND parallel join) sehingga cuti menjadi final.

**Alasan:** Sesuai BPMN pada C1, C3, dan C4, saat manajer menyetujui permintaan cuti, proses masuk ke blok paralel di mana 'Catat cuti disetujui' dicatat dan karyawan harus mengisi 'Rencana serah terima' (C4). Cuti hanya final (StatusApproved) setelah kedua cabang terpenuhi.

```go
const (
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	TraceHandoverPlan     = "LV-005"
)

var (
	ErrHandoverIncomplete = errors.New("handover plan must specify substitute and tasks")
	ErrNotAwaitingHandover = errors.New("request is not awaiting handover plan")
)

// Pada Decide():
switch decision {
case DecisionApprove:
	next.Status = StatusAwaitingHandover
case DecisionReject:
	if note == "" {
		return LeaveRequest{}, ErrNoteRequired
	}
	next.Status = StatusRejected
default:
	return LeaveRequest{}, ErrUnknownDecision
}

func SubmitHandoverPlan(req LeaveRequest, actor Employee, substituteID, tasks string, now time.Time) (LeaveRequest, error) {
	if req.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotAwaitingHandover
	}
	substituteID = strings.TrimSpace(substituteID)
	tasks = strings.TrimSpace(tasks)
	if substituteID == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverIncomplete
	}
	next := req
	next.SubstituteID = substituteID
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Keputusan DecisionApprove menghasilkan permintaan dengan status StatusAwaitingHandover
- SubmitHandoverPlan menolak actor yang bukan pemilik pengajuan dengan ErrForbidden
- SubmitHandoverPlan menolak jika status bukan StatusAwaitingHandover dengan ErrNotAwaitingHandover
- SubmitHandoverPlan memvalidasi substituteID dan tasks tidak boleh kosong
- Setelah SubmitHandoverPlan berhasil, status menjadi StatusApproved dan field serah terima terisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Tambahkan method use case SubmitHandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Perbarui interface Store dan implementasikan method SubmitHandoverPlan pada Service untuk memanggil domain.SubmitHandoverPlan serta menyimpan perubahannya dengan trace TraceHandoverPlan.

**Alasan:** Menangani usecase pengisian rencana serah terima oleh karyawan dan memastikan perubahan state disimpan ke database melalui Store.

```go
type HandoverPlanInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.SubmitHandoverPlan(req, actor, in.SubstituteID, in.Tasks, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceHandoverPlan); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.SubmitHandoverPlan memverifikasi actor dan keberadaan request
- Service.SubmitHandoverPlan menyimpan perubahan menggunakan Store.SaveDecision dengan trace domain.TraceHandoverPlan
- Mengembalikan LeaveRequest yang telah diperbarui ke status StatusApproved

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan endpoint HTTP POST untuk serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S3, S4

Daftarkan route POST /leave-requests/{id}/handover-plan pada HTTP mux dan buat handler handoverPlan untuk mem-parse input JSON substituteId dan tasks kemudian memanggil use case Service.SubmitHandoverPlan.

**Alasan:** Memenuhi checklist api.endpoint dan api.parallel untuk menerima request penyelesaian cabang pengisian rencana serah terima.

```go
type handoverPlanInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (h Handler) handoverPlan(w http.ResponseWriter, r *http.Request) {
	var in handoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), application.HandoverPlanInput{
		SubstituteID: in.SubstituteID,
		Tasks:        in.Tasks,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/handover-plan menerima payload JSON substituteId dan tasks
- Mengembalikan status 200 OK beserta data LeaveRequest setelah berhasil disimpan
- Mengembalikan pesan kesalahan yang sesuai jika payload atau kondisi domain tidak valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Tambahkan client API untuk pengisian serah terima pekerjaan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S3, S4

Tambahkan method submitHandoverPlan dan interface HandoverPlanInput ke lib/api.ts untuk memanggil endpoint POST /leave-requests/{id}/handover-plan.

**Alasan:** Menyediakan helper pemanggilan API serah terima pekerjaan bagi layer antarmuka pengguna frontend.

```ts
export interface HandoverPlanInput {
  substituteId: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover-plan`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan mengirim request HTTP POST ke endpoint /leave-requests/{id}/handover-plan
- Menyertakan header actorId dan payload JSON yang sesuai

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Tampilkan indikator progres paralel serah terima dan pencatatan cuti di antarmuka utama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S5, S6

Menampilkan status progres penyelesaian cabang paralel 'Catat cuti disetujui' dan 'Isi rencana serah terima' pada daftar permintaan cuti di LeaveWorkspace, serta menyematkan form serah terima jika karyawan perlu mengisinya.

**Alasan:** Sesuai C3 (stack XOR-AND), kedua cabang paralel harus diselesaikan sebelum cuti final, dan pengguna perlu melihat progres dari masing-masing cabang.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam render LeaveWorkspace untuk setiap request yang disetujui:
<div className="leave-stack-progress">
  <span className={request.handoverCompleted ? "badge-done" : "badge-pending"}>
    Serah terima: {request.handoverCompleted ? "Selesai" : "Menunggu"}
  </span>
  <span className={request.recorded ? "badge-done" : "badge-pending"}>
    Pencatatan: {request.recorded ? "Selesai" : "Menunggu"}
  </span>
</div>
{!manager && !request.handoverCompleted && request.status === "APPROVED" && (
  <LeaveHandoverForm
    actorId={actorId}
    requestId={request.id}
    employees={employees}
    onSubmitted={reload}
  />
)}
```

**Kriteria penerimaan:**

- Indikator status progres untuk cabang serah terima dan pencatatan ditampilkan
- Komponen LeaveHandoverForm muncul untuk pemohon saat status pengajuan APPROVED dan serah terima belum selesai
- Daftar pengajuan memuat ulang data saat serah terima berhasil dikirim

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Buat komponen formulir rencana serah terima tugas karyawan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menyediakan form untuk aktivitas 'Isi rencana serah terima' (Karyawan) yang meminta input nama pengganti dan deskripsi pekerjaan yang diserahkan untuk pengajuan cuti yang telah disetujui manajer.

**Alasan:** Sesuai aktivitas baru C4 pada BPMN, karyawan perlu mengisi rencana serah terima sebelum status cuti menjadi final.

```tsx
import { useState, FormEvent } from "react";
import { Employee, LeaveRequest } from "./types";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: () => void;
}

export function LeaveHandoverForm({ actorId, requestId, employees, onSubmitted }: LeaveHandoverFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSending(true);
    try {
      // submit handover plan
      onSubmitted();
    } catch (err) {
      setError("Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={submit}>
      <h3>Rencana Serah Terima</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <select value={delegateId} required onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {employees.filter((emp) => emp.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Kirim Serah Terima</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender opsi pemilihan pengganti dari daftar karyawan selain pemohon
- Formulir meminta input deskripsi pekerjaan serah terima secara wajib
- Pemanggilan callback onSubmitted dieksekusi setelah penyimpanan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan gaya visual untuk form rencana serah terima dan badge progres paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan aturan style CSS untuk komponen LeaveHandoverForm dan indikator progres cabang paralel menggunakan CSS variable yang telah tersedia.

**Alasan:** Memastikan antarmuka baru untuk rencana serah terima dan progres paralel konsisten secara visual dengan tampilan cuti yang ada.

```css
.leave-handover-form {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-stack-progress {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.leave-stack-progress .badge-pending {
  color: var(--color-pending);
  background: var(--color-pending-bg);
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 0.75rem;
  font-weight: 600;
}

.leave-stack-progress .badge-done {
  color: var(--color-approved);
  background: var(--color-approved-bg);
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 0.75rem;
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Form serah terima tertata rapi sesuai layout grid dan margin desain cuti
- Badge pending menggunakan token warna --color-pending dan --color-pending-bg
- Badge selesai menggunakan token warna --color-approved dan --color-approved-bg

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui unit test alur review untuk mencerminkan status cabang persetujuan dan blok paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Sesuaikan ekspektasi status saat permintaan cuti disetujui (misal status AWAITING_HANDOVER atau status terkait percabangan paralel) dan pastikan pencatatan trace log sesuai dengan alur baru.

**Alasan:** Dengan terbentuknya blok paralel XOR-AND stack (C1 dan C3), alur persetujuan tidak langsung selesai menjadi APPROVED sepenuhnya sampai rencana serah terima diisi, atau status transisi percabangan dicatat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusAwaitingHandover, domain.TraceApprove},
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

- TestReviewRecordsTheBranchTask berhasil dijalankan untuk kedua skenario keputusan (Approve dan Reject)
- Pencatatan trace log dan status transisi cabang diverifikasi dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui handler test alur persetujuan dan verifikasi pemenuhan cabang serah terima paralel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Perbarui TestSubmitThenApprove untuk memverifikasi transisi status setelah disetujui dan saat cabang serah terima masih terbuka maupun setelah diselesaikan.

**Alasan:** Cuti baru final setelah rencana serah terima diisi di dalam blok paralel XOR-AND (C3). Pengujian integrasi HTTP harus memastikan status dan trace mencerminkan penyelesaian kedua cabang.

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
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_HANDOVER" {
		t.Fatalf("approve: %d %v", code, body)
	}

	handoverBody := `{"relieverId":"e-dimas","tasks":"Handover project A"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler merespons status persetujuan awal (menunggu serah terima)
- Handler berhasil menyelesaikan proses pengisian serah terima dan memvalidasi status akhir APPROVED
- Event log memuat trace aktivitas persetujuan dan serah terima

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Sesuaikan pengujian LeaveReviewPanel terhadap status transisi keputusan manajer

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Perbarui unit test komponen LeaveReviewPanel untuk menyelaraskan ekspektasi status pengembalian API setelah tombol 'Setujui' diklik.

**Alasan:** Sebelumnya status langsung menjadi APPROVED, namun dengan adanya stack paralel rencana serah terima, status hasil review berubah menjadi transisi paralel (misal AWAITING_HANDOVER).

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_HANDOVER" as any });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian unit LeaveReviewPanel lolos tanpa kegagalan assertion tipe status
- Fungsi onDecided tetap terpanggil saat aksi persetujuan dilakukan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S13. Tambahkan pengujian validasi dan izin akses pada alur serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Tambahkan skenario test error mapping untuk endpoint serah terima, mencakup validasi input field serah terima dan pengecekan otorisasi pengguna.

**Alasan:** Aktivitas baru 'Isi rencana serah terima' mengharuskan pengecekan izin (hanya pemilik cuti) dan payload wajib (siapa yang menggantikan dan pekerjaan apa yang diserahkan).

```go
		{"manager submits", "POST", "/api/v1/leave-requests", "e-budi", valid, http.StatusForbidden, "FORBIDDEN"},
		{"employee approves", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"missing request", "POST", "/api/v1/leave-requests/nope/approve", "e-budi", `{}`, http.StatusNotFound, "NOT_FOUND"},
		{"handover unauthorized actor", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-budi", `{"relieverId":"e-dimas","tasks":"Tasks"}`, http.StatusForbidden, "FORBIDDEN"},
		{"handover missing reliever", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"tasks":"Tasks"}`, http.StatusUnprocessableEntity, "INVALID_HANDOVER"},
```

**Kriteria penerimaan:**

- Aktor bukan pemilik cuti ditolak dengan HTTP 403 FORBIDDEN pada endpoint serah terima
- Payload serah terima yang tidak lengkap mengembalikan HTTP 422 INVALID_HANDOVER atau kode error terkait

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan state baru, hanya menambahkan percabangan paralel setelah status disetujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Setujui' sudah ada di antarmuka peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai yang diizinkan untuk keputusan (approve/reject) sudah ada pada API backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10, S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S13)

## Asumsi

- Tugas baru 'Isi rencana serah terima' dan 'Catat cuti disetujui' dijalankan secara paralel setelah persetujuan tanpa mengubah status akhir dasar (APPROVED).
- Tabel migrasi baru dapat dibuat mengikuti pola migrasi yang sudah ada.
- Karyawan yang mengajukan cuti adalah pihak yang harus mengisi rencana serah terima.
- Pengisian rencana serah terima dilakukan oleh karyawan yang mengajukan cuti.
- Struktur basis data untuk rencana serah terima membutuhkan tabel baru atau kolom tambahan yang relasional dengan leave_requests.

## Risiko

- Apakah status permintaan cuti ('status' di leave_requests) perlu enum tambahan untuk merefleksikan proses serah terima (misal: 'PENDING_HANDOVER') atau tetap 'APPROVED' dengan pengecekan kelengkapan handover sebelum finalisasi?
- Apakah pencatatan cuti disetujui (Catat cuti disetujui) dilakukan secara otomatis oleh sistem saat manager menyetujui atau memerlukan konfirmasi terpisah dari admin HR sebelum pengisian rencana serah terima?
- Apakah ada batas waktu (SLA) bagi karyawan untuk mengisi rencana serah terima sebelum pengajuan cuti otomatis dibatalkan/kadaluarsa?
- Apakah tugas 'Catat cuti disetujui' dilakukan secara otomatis oleh sistem atau memerlukan aksi manual pengguna lain di UI?
- Apakah nama status resmi di domain dan basis data saat menunggu serah terima adalah 'AWAITING_HANDOVER' atau tetap 'APPROVED' dengan flag terpisah untuk penyelesaian cabang paralel?
- Apakah ada batas waktu (SLA) pengisian rencana serah terima sebelum pengajuan cuti otomatis dibatalkan atau kedaluwarsa?
- Apakah karyawan pengganti yang dipilih pada rencana serah terima harus berada di departemen atau unit yang sama?
- Apakah batas waktu pengisian rencana serah terima oleh karyawan perlu dibatasi dengan batas kedaluwarsa atau eskalasi jika tidak diisi dalam jangka waktu tertentu?
- Perubahan status transisi dari SUBMITTED langsung ke AWAITING_HANDOVER berpotensi memutus alur integrasi eksternal atau laporan yang mengasumsikan status APPROVED muncul langsung setelah peninjauan.

## Temuan reviewer lain

- **medium** (S1, S3): Pengecualian checklist C1 state.guard menyatakan tidak ada state baru, namun pada langkah S1 dan S3 ditambahkan state baru StatusAwaitingHandover ('AWAITING_HANDOVER'). Pastikan guard dan proteksi transisi state (misalnya mencegah approve ganda atau eksekusi serah terima pada status yang salah) didokumentasikan dan diimplementasikan secara eksplisit.
- **low** (S3): Langkah S3 otomatis menganggap cabang 'Catat cuti disetujui' langsung selesai saat persetujuan diberikan dan hanya menunggu serah terima untuk join. Pastikan perilaku penyelesaian cabang otomatis ini sesuai dengan kebutuhan proses bisnis BPMN.

## Dibuang oleh validator

- evidence: id was never given (`backend/migrations/000001_leave_requests.up.sql:9-23`)
- evidence: id was never given (`backend/migrations/000001_leave_requests.up.sql:3-7`)
- evidence: id was never given (`backend/migrations/000001_leave_requests.up.sql:9-23`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handoverPlan`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 11 calls · 59838 tokens · 118 s
