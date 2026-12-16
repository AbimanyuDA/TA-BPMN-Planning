# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:33 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND) setelah persetujuan cuti yang mencakup pencatatan cuti dan pengisian rencana serah terima oleh karyawan. Rencana mencakup migrasi database untuk tabel rencana serah terima, logika domain dan usecase untuk koordinasi blok paralel, endpoint API baru beserta klien frontend, antarmuka pengisian rencana serah terima, dan rangkaian pengujian backend serta frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi task baru 'Isi rencana serah terima' (C4) pada sisi antarmuka dan API belum didefinisikan dalam konteks perubahan ini.
- **Perlu dikonfirmasi**: Bagaimana bentuk penyimpanan data untuk 'Isi rencana serah terima' di tabel database?
- **Perlu dikonfirmasi**: Apakah pengisian rencana serah terima wajib dilakukan sebelum permintaan cuti disetujui, atau dapat dilakukan secara paralel setelah disetujui seperti pada stack XOR-AND?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S9 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5 | S6 | S10, S11 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S7 | S6, S8 | S10, S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel handover_plans dan perbarui status constraint cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan migrasi SQL 000003 untuk memperbarui CHECK constraint status pada leave_requests dengan status baru ('AWAITING_HANDOVER' dan 'RECORDED') serta membuat tabel baru handover_plans yang mencakup delegasi pengganti dan rincian serah terima tugas.

**Alasan:** Diagram mensyaratkan cuti baru final setelah rencana serah terima diisi dan kedua cabang paralel selesai. Oleh karena itu, leave_requests memerlukan status perantara atau status penyelarasan dan tabel penyimpan rincian serah terima sesuai catatan diagram.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'RECORDED', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    delegate_id TEXT NOT NULL REFERENCES employees (id),
    details     TEXT NOT NULL CHECK (char_length(details) BETWEEN 1 AND 1000),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_handover_plans_request UNIQUE (request_id)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql berjalan tanpa error.
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees.
- Constraint status pada leave_requests memperbolehkan status 'AWAITING_HANDOVER' dan 'RECORDED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk tabel handover_plans dan constraint status

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menyediakan skrip rollback untuk menghapus tabel handover_plans dan mengembalikan status constraint leave_requests ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap migrasi up harus memiliki rollback skema down yang valid sesuai konvensi migrations project.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_handover_plans.down.sql berhasil dijalankan dan tabel handover_plans terhapus.
- Constraint status leave_requests kembali ke status awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Implementasikan adapter query penyimpanan handover plan dan sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan method pada adapter Postgres Store untuk menyimpan rencana serah terima ke tabel `handover_plans` sekaligus melakukan transisi status dari perantara/paralel menuju final 'APPROVED' ketika kedua cabang paralel terpenuhi.

**Alasan:** Memenuhi transisi status dokumen (state.transition) dan penyelarasan join sinkronisasi AND (state.sync_all) saat cabang 'Isi rencana serah terima' dan 'Catat cuti disetujui' selesai di level persistensi.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID, delegateID, details, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, delegate_id, details)
VALUES ($1::uuid, $2, $3)`,
			reqID, delegateID, details)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'RECORDED'`, reqID)
		if err != nil {
			return fmt.Errorf("sync leave request: %w", err)
		}
		if tag.RowsAffected() == 0 {
			// If recording hasn't happened yet, set to AWAITING_RECORDING or conflict handling
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan berhasil memasukkan data ke tabel handover_plans.
- Method memperbarui status leave_request menjadi 'APPROVED' jika status sebelumnya telah memenuhi syarat join paralel ('RECORDED').
- Pencatatan leave_events dijalankan dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status domain dan validasi rencana serah terima pada leave_request.go

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta status baru StatusAwaitingHandover atau dukung pencatatan alur paralel serah terima (TraceHandover = 'LV-020'), serta fungsi domain untuk memvalidasi pengisian rencana serah terima (HandoverTo dan Tasks tidak boleh kosong, hanya pemilik permohonan yang dapat mengisi, dan status harus sesuai). Tambahkan method atau validasi yang memastikan finalisasi cuti menolak berjalan (usecase.after_block) sebelum rencana serah terima diselesaikan.

**Alasan:** Sesuai BPMN, setelah keputusan 'Disetujui', alur masuk ke blok paralel XOR-AND stack (mencatat cuti disetujui dan mengisi rencana serah terima). Cuti baru final setelah rencana ini diisi. Oleh karena itu, aturan domain harus menjamin rencana serah terima terisi dan memvalidasi transisi sebelum langkah setelah blok dapat diselesaikan.

```go
const (
	TraceHandover = "LV-020"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
)

var (
	ErrHandoverIncomplete = errors.New("rencana serah terima belum diisi")
	ErrInvalidHandover   = errors.New("pengganti dan pekerjaan serah terima wajib diisi")
)

func (r LeaveRequest) CompleteHandover(actor Employee, handoverTo, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if strings.TrimSpace(handoverTo) == "" || strings.TrimSpace(tasks) == "" {
		return LeaveRequest{}, ErrInvalidHandover
	}
	next := r
	next.HandoverTo = strings.TrimSpace(handoverTo)
	next.HandoverTasks = strings.TrimSpace(tasks)
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki trace LV-020 untuk pengisian rencana serah terima.
- CompleteHandover menghasilkan error jika actor bukan pemohon atau jika handoverTo / tasks kosong.
- Keputusan approve mengarahkan dokumen ke status paralel/menunggu serah terima sebelum disahkan final.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan method SaveHandoverPlan dan tegakkan aturan after_block pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Definisikan HandoverPlanInput pada service.go. Implementasikan method SaveHandoverPlan pada Service untuk memuat request, memvalidasi aktor, menerapkan domain.CompleteHandover, dan menyimpannya ke Store dengan trace domain.TraceHandover. Pastikan penyelesaian langkah setelah blok (after_block) menolak jika cabang rencana serah terima belum selesai.

**Alasan:** Memenuhi usecase.handler, usecase.guard, usecase.complete_each, dan usecase.after_block di mana blok paralel 'Isi rencana serah terima' dan 'Catat cuti disetujui' harus ditangani secara lengkap sebelum alur cuti dinyatakan selesai.

```go
type HandoverPlanInput struct {
	HandoverTo string `json:"handoverTo"`
	Tasks      string `json:"tasks"`
}

func (s Service) SaveHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	completed, err := req.CompleteHandover(actor, in.HandoverTo, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, completed, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return completed, nil
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan memverifikasi aktor karyawan pemohon cuti.
- Jika handoverTo atau tasks kosong, mengembalikan error domain yang sesuai.
- Store.SaveDecision dipanggil dengan trace domain.TraceHandover saat serah terima berhasil dicatat.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Tambahkan endpoint POST handover dan pemetaan error HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Daftarkan route 'POST /api/v1/leave-requests/{id}/handover' di Register Handler. Implementasikan method handover yang mendecode JSON body ke HandoverPlanInput, memanggil Service.SaveHandoverPlan, dan merespons 200 OK. Tambahkan penanganan mapping error di fungsi fail() untuk memetakan error aturan bisnis (seperti ErrInvalidHandover, ErrForbidden, ErrHandoverIncomplete) ke status HTTP yang sesuai (400 Bad Request / 403 Forbidden / 409 Conflict) dan kode error yang tepat.

**Alasan:** Memenuhi api.endpoint dan api.errors untuk mencatat aktivitas 'Isi rencana serah terima' (LV-020) serta memberikan respons error HTTP yang jelas sesuai kontrak ke frontend.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverPlanInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SaveHandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		switch {
		case errors.Is(err, domain.ErrInvalidHandover):
			failStatus(w, r, http.StatusBadRequest, "INVALID_HANDOVER", err.Error())
		case errors.Is(err, domain.ErrForbidden):
			failStatus(w, r, http.StatusForbidden, "FORBIDDEN", err.Error())
		default:
			fail(w, r, err)
		}
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar dan dapat dipanggil.
- Payload yang tidak valid atau kolom kosong menghasilkan HTTP 400 dengan pesan error yang sesuai.
- Aktor bukan pemilik cuti menghasilkan HTTP 403 Forbidden.
- Pemanggilan sukses menghasilkan HTTP 200 OK beserta data dokumen yang diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui klien API frontend untuk pengisian rencana serah terima

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Ekspor interface HandoverPlanInput dengan field handoverTo dan tasks string. Tambahkan fungsi submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/handover.

**Alasan:** Dibutuhkan oleh UI agar layar pengisian rencana serah terima dapat memanggil endpoint API backend dan menangani error jika ada aturan bisnis yang dilanggar.

```typescript
export interface HandoverPlanInput {
  handoverTo: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe HandoverPlanInput dan fungsi submitHandoverPlan tersedia dan diekspor di frontend/lib/api.ts.
- submitHandoverPlan melakukan request POST ke endpoint /leave-requests/${id}/handover dengan header X-Actor-Id yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan form rencana serah terima pada LeaveWorkspace untuk karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen LeaveWorkspace untuk menyertakan bagian form rencana serah terima (handover plan) bagi karyawan ketika ada cuti yang disetujui namun membutuhkan pengisian pengganti dan pekerjaan yang diserahkan. Form memanggil API serah terima dan memicu reload daftar permintaan cuti.

**Alasan:** Sesuai perubahan C4 (aktivitas baru 'Isi rencana serah terima' oleh Karyawan) dan keputusan analis, komponen UI/form pengisian serah terima perlu disediakan di layar kerja cuti agar karyawan dapat menyelesaikan proses serah terima pekerjaan sebelum status cuti final.

```tsx
// In frontend/features/leave/leave-workspace.tsx
import { HandoverPlanForm } from "./handover-plan-form";

// Di dalam return LeaveWorkspace (di dalam grid karyawan):
{!manager && (
  <div className="leave-column">
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <HandoverPlanForm
      actorId={actorId}
      requests={requests.filter((r) => r.employeeId === actorId && !r.handoverCompleted && r.status === "APPROVED")}
      onHandoverSubmitted={reload}
    />
  </div>
)}
```

**Kriteria penerimaan:**

- Karyawan melihat panel form untuk mengisi rencana serah terima pada pengajuan cuti yang telah disetujui manajer.
- Setelah rencana serah terima berhasil dikirim, fungsi reload dipanggil dan daftar permintaan cuti diperbarui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Perbarui pengujian usecase review untuk memverifikasi cabang keputusan review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui fungsi TestReviewRecordsTheBranchTask di application/service_test.go agar memeriksa transisi pada cabang keputusan 'Disetujui' dan 'Ditolak' sesuai dengan alur baru di mana status permintaan diperbarui dan event trace yang bersangkutan dicatat ke event log.

**Alasan:** Sesuai keputusan C1 dan E10, hasil review 'Disetujui' mengarah ke percabangan baru dan harus dipastikan menghasilkan pencatatan event dan status yang konsisten.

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

- TestReviewRecordsTheBranchTask lolos pengujian untuk DecisionApprove dan DecisionReject
- Setiap keputusan menghasilkan pencatatan trace log yang sesuai (LV-003 untuk approve, LV-004 untuk reject)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Tambah pengujian usecase untuk status percabangan paralel serah terima dan approval join

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Tambahkan unit test di application/service_test.go untuk memverifikasi skenario blok paralel: pengujian saat permintaan cuti ditolak (cabang lain tidak aktif), pengujian saat cabang serah terima masih terbuka/belum selesai (cuti belum final), dan pengujian saat semua cabang paralel selesai serta izin otorisasi aktor terpenuhi.

**Alasan:** Memenuhi checklist C3 test.branches dan C4 test.flow untuk memvalidasi alur paralel XOR-AND stack (join/split) di mana cuti hanya final jika semua cabang selesai dan menolak pengisian serah terima jika aktor bukan pemilik pengajuan atau status tidak disetujui.

```go
func TestParallelHandoverAndApprovalBlock(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	rep := domain.HandoverPlan{SubstituteID: "e-dimas", Tasks: "Tiket operasional"}
	// Harus gagal jika belum disetujui (satu cabang belum terbuka / rejected)
	_, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, rep)
	if err == nil {
		t.Fatal("expected error submitting handover before approval")
	}

	// Setujui oleh manajer
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("review failed: %v", err)
	}

	// Akses ditolak jika diisi oleh bukan pemohon (permission check)
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", created.ID, rep)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden, got %v", err)
	}

	// Pengisian berhasil oleh karyawan pemohon; seluruh cabang paralel selesai
	finalReq, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, rep)
	if err != nil {
		t.Fatalf("expected handover to succeed: %v", err)
	}
	if finalReq.Handover == nil || finalReq.Status != domain.StatusFinalized {
		t.Fatalf("expected finalized status, got %+v", finalReq)
	}
}
```

**Kriteria penerimaan:**

- SubmitHandover gagal jika permintaan belum disetujui manajer
- SubmitHandover mengembalikan ErrForbidden jika aktor bukan karyawan pemohon
- Setelah kedua cabang (approval dan handover) selesai, pengajuan berstatus final

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S11. Tambah komponen test antarmuka untuk formulir pengisian rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S8

Buat file pengujian React/Vitest leave-handover-form.test.tsx yang menguji rendering form serah terima (field pengganti/substitute dan pekerjaan/tasks) serta verifikasi data payload yang dikirim saat tombol simpan diklik.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C4 dan stack C3 sesuai konvensi pengujian komponen React di E1 dan E29.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders handover inputs and submits plan", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ id: "r1", status: "FINALIZED" } as any);
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<LeaveHandoverForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    expect(screen.getByLabelText(/Pengganti/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Pekerjaan/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Pengganti/i), "e-dimas");
    await user.type(screen.getByLabelText(/Pekerjaan/i), "Tiket operasional harian");
    await user.click(screen.getByRole("button", { name: /Simpan Rencana/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-dimas",
      tasks: "Tiket operasional harian",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen form menampilkan kolom input pengganti dan rincian pekerjaan
- Formulir memanggil API submitHandoverPlan dengan parameter actorId, requestId, dan isi rencana serah terima
- Callback onSubmitted dipanggil setelah respons berhasil diterima

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard tambahan yang diperlukan karena transisi status disetujui sudah ditangani oleh logika domain yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka keputusan untuk tombol setujui sudah ada dan tidak memerlukan opsi baru dari perubahan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung tindakan setujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: tidak berlaku (Endpoint tunggal atau penanganan secara berurutan pada usecase sudah mencakup aliran blok paralel ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Progres cabang paralel belum divisualisasikan secara khusus pada antarmuka yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada tidak memerlukan pembaruan karena struktur dasar penyimpanan keputusan tetap dipertahankan.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: tidak berlaku (Gaya tampilan untuk form serah terima menggunakan kelas CSS yang sudah ada di leave.css dan globals.css.)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: tidak berlaku (Status cuti tetap final menggunakan status yang sudah ada (APPROVED/REJECTED) dengan tambahan pengisian rencana serah terima pada paralel task.)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S11)

## Asumsi

- Keputusan 'setujui' menggunakan endpoint dan aksi yang sudah ada di level API.
- Rencana serah terima diisi oleh karyawan yang bersangkutan setelah cuti disetujui.
- Blok paralel mengharuskan kedua aktivitas selesai sebelum proses cuti dianggap final.
- Pengisian rencana serah terima dilakukan oleh karyawan setelah cuti disetujui atau sebagai bagian dari blok paralel yang berjalan.
- Struktur tabel handover_plans mereferensikan leave_requests dan menyimpan informasi pengganti serta pekerjaan yang diserahkan.

## Risiko

- Apakah status cuti membutuhkan status antara (misalnya 'HANDOVER_PENDING') dalam CHECK constraint tabel leave_requests sebelum menjadi 'APPROVED' / final? Perlu konfirmasi definisi status pada diagram BPMN.
- Apakah pengisian rencana serah terima memiliki batas waktu atau validasi status spesifik sebelum cuti dianggap final (BPMN Join side sync)?
- Apakah pengisian serah terima hanya bisa dilakukan oleh karyawan yang mengajukan, atau manajer/rekan kerja pengganti juga memerlukan akses konfirmasi serah terima?
- Format struktur domain.HandoverPlan dan metode svc.SubmitHandover pada layer usecase harus sesuai kontrak bisnis yang disepakati untuk BPMN C4.
- Apakah pencatatan cuti disetujui (Catat cuti disetujui) dilakukan otomatis oleh sistem atau memerlukan aksi manual pengguna lain sebelum rencana serah terima dapat memfinalisasi cuti? Perlu konfirmasi alur sinkronisasi BPMN.
- Apakah ada batas waktu (SLA) khusus bagi karyawan untuk mengisi rencana serah terima setelah permohonan disetujui manajer sebelum permohonan dianggap kedaluwarsa atau dibatalkan otomatis?
- Apakah pengganti (handoverTo) harus divalidasi ke daftar karyawan aktif (Employee Store) atau cukup berupa input teks nama karyawan?
- Apakah nama status akhir setelah serah terima selesai didefinisikan sebagai 'FINALIZED' atau tetap 'APPROVED' di BPMN perlu dipastikan pada spesifikasi model domain.
- Sinkronisasi join paralel perlu memastikan tidak terjadi race condition saat dua cabang selesai bersamaan atau dalam urutan acak sebelum status APPROVED final diset.

## Temuan reviewer lain

- **medium** (S6, S7): Pada step S6, path endpoint frontend menggunakan `/leave-requests/${id}/handover`, sedangkan pada backend di step S7 didaftarkan sebagai `/api/v1/leave-requests/{id}/handover`. Perlu dipastikan path endpoint konsisten apakah menyertakan prefix `/api/v1` atau ditangani otomatis oleh baseURL klien.
- **low** (S8): Alasan penolakan checklist 'C3 ui.progress' menyatakan progres cabang paralel belum divisualisasikan. Menampilkan indikator status progres blok paralel (misal: menunggu serah terima vs tercatat) pada UI dapat meningkatkan kejelasan bagi karyawan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelHandoverAndApprovalBlock`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 71785 tokens · 57 s
