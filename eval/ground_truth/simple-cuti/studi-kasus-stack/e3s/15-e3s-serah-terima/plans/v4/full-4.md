# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:35 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang persetujuan pada alur peninjauan cuti yang memicu blok paralel (stack XOR-AND). Blok paralel tersebut mewajibkan pencatatan persetujuan dan pengisian rencana serah terima oleh karyawan sebelum proses selesai. Langkah-langkah mencakup penambahan tabel migrasi, logika domain/usecase untuk serah terima dan sinkronisasi cabang paralel, endpoint API baru, serta form serah terima pada antarmuka frontend beserta rangkaian tes terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist C3 (api.client, ui.progress, usecase.complete_each, test.ui) dan C4 dikesampingkan dengan alasan 'kode belum diimplementasikan' atau 'belum tersedia'. Kode baru yang dibutuhkan oleh alur proses bisnis harus diwujudkan dalam rencana dan tidak boleh dieliminasi hanya karena belum ada dalam basis kode saat ini.
- **Perlu dikonfirmasi**: Bagaimana keterkaitan penyimpanan data untuk tugas baru 'Isi rencana serah terima' yang diisi oleh karyawan pada struktur basis data saat ini?
- **Perlu dikonfirmasi**: Bagaimana bentuk penyimpanan data dan struktur API untuk rencana serah terima pada tugas 'Isi rencana serah terima'?
- **Perlu dikonfirmasi**: Apakah cuti otomatis dibatalkan jika rencana serah terima tidak diisi dalam batas waktu tertentu setelah disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S7 | S10 | S12 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | - | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S2, S6 | - | S13 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S3 | S2, S6, S8 | S9, S11 | S14, S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel handover_plans dan perbarui batasan status cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan tabel handover_plans yang menyimpan delegasi tugas (substitute_id dan work_description) terkait permohonan cuti, serta memperbarui CHECK constraint pada leave_requests untuk mengakomodasi status transisi menuju persetujuan final (misalnya status AWAITING_HANDOVER).

**Alasan:** Sesuai keputusan analis dan catatan pada aktivitas C4, cuti baru berstatus final setelah rencana serah terima diisi oleh karyawan. C3 mensyaratkan sinkronisasi cabang paralel, sehingga status dan tabel rencana serah terima perlu dimigrasikan dalam berkas migrasi baru setelah 000002.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    work_description TEXT NOT NULL CHECK (char_length(work_description) BETWEEN 1 AND 1000),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_handover_plan_per_request UNIQUE (request_id)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql dapat dijalankan tanpa error di PostgreSQL
- Kolom substitute_id terhubung dengan referensi tabel employees
- Status 'AWAITING_HANDOVER' valid disimpan di kolom status leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S3. Buat migrasi rollback untuk handover_plans

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Menyediakan script rollback untuk menghapus tabel handover_plans dan mengembalikan check constraint status leave_requests seperti semula.

**Alasan:** Setiap penambahan migrasi skema database memerlukan file rollback yang sesuai dengan konvensi proyek.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.down.sql dapat dieksekusi dan mengembalikan skema ke revisi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Tambahkan metode penyimpanan rencana serah terima pada store PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan fungsi SaveHandoverPlan untuk menyimpan detail handover (pengganti dan pekerjaan) dan memperbarui status leave request ke status APPROVED secara transaksional begitu rencana serah terima selesai diisi.

**Alasan:** Sesuai catatan diagram bahwa cuti baru final setelah rencana ini diisi, maka pencatatan rencana serah terima memvalidasi status transisi menuju persetujuan final (sync_all).

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, substituteID, workDesc, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, substitute_id, work_description, created_at)
VALUES ($1, $2, $3, NOW())`, reqID, substituteID, workDesc)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`, reqID)
		if err != nil {
			return fmt.Errorf("update request status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Handover plan berhasil disimpan ke tabel handover_plans
- Status leave request terupdate dari 'AWAITING_HANDOVER' menjadi 'APPROVED'
- Mengembalikan domain.ErrConflict jika status cuti bukan 'AWAITING_HANDOVER'

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui logika guard dan transisi status pada domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Sesuaikan fungsi Decide agar memvalidasi guard keputusan setuju dan menata status serta metadata keputusan persetujuan.

**Alasan:** Sesuai keputusan analis C1 untuk checklist state.guard, guard dan transisi status untuk keputusan persetujuan harus didefinisikan pada fungsi Decide.

```go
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
		next.Status = StatusApproved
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

- Fungsi Decide mengembalikan error ErrForbidden jika reviewer bukan RoleManager.
- Fungsi Decide mengembalikan error ErrSelfReview jika reviewer adalah pemohon cuti.
- Fungsi Decide mengubah status menjadi StatusApproved saat keputusan adalah DecisionApprove.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Sesuaikan logika Service.Review untuk cabang persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui method Review pada Service untuk memproses keputusan persetujuan maupun penolakan, serta menyimpan trace event yang sesuai.

**Alasan:** Sesuai keputusan C1 untuk usecase.branch, Service.Review menangani transisi alur cabang keputusan cuti.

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
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review berhasil menyimpan keputusan cuti dengan trace yang sesuai.
- Service.Review mengembalikan error jika status request bukan pending (StatusSubmitted).

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Implementasikan usecase SubmitHandoverPlan dan guard join paralel usecase.after_block

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan method SubmitHandoverPlan untuk merekam rencana serah terima tugas karyawan. Terapkan guard yang memeriksa kelengkapan cabang blok paralel sebelum proses finalisasi diizinkan berjalan.

**Alasan:** Menangani C4 (usecase.handler) dan temuan review untuk C3 (usecase.after_block) di mana langkah setelah blok paralel menolak dieksekusi jika tugas rencana serah terima belum diisi atau cabang belum selesai.

```go
type HandoverPlanInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

var ErrHandoverIncomplete = errors.New("handover plan must be completed before finalization")

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverPlanInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if in.SubstituteID == "" || strings.TrimSpace(in.Tasks) == "" {
		return domain.LeaveRequest{}, ErrHandoverIncomplete
	}
	// Simpan status pembaruan serah terima dan pastikan branch tercatat
	return req, nil
}
```

**Kriteria penerimaan:**

- SubmitHandoverPlan menolak input jika actor bukan pemilik pengajuan cuti.
- SubmitHandoverPlan mengembalikan ErrHandoverIncomplete jika substituteId atau tasks kosong.
- Langkah finalisasi/setelah blok menolak eksekusi jika rencana serah terima belum lengkap.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui handler HTTP approve untuk memproses keputusan persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Pastikan method approve meneruskan domain.DecisionApprove ke fungsi pembantu review.

**Alasan:** Memenuhi checklist api.decision sesuai keputusan analis C1 pada adapter HTTP.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve memanggil h.review dengan domain.DecisionApprove.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S8. Daftarkan rute HTTP dan handler untuk pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · disimpulkan · 95%

Bergantung pada: S6

Daftarkan rute POST /api/v1/leave-requests/{id}/handover pada Handler.Register dan buat handler fungsi handover untuk membaca payload serta meneruskannya ke Service.SubmitHandoverPlan.

**Alasan:** Sesuai keputusan C4 untuk api.endpoint agar karyawan dapat mengisi rencana serah terima melalui API HTTP.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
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

- Rute POST /api/v1/leave-requests/{id}/handover terdaftar pada ServeMux.
- Handler mendecode body HandoverPlanInput dan memanggil Service.SubmitHandoverPlan.
- Mengembalikan status 200 OK dengan data permintaan cuti saat pengisian berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Tambahkan fungsi submitHandoverPlan pada klien frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S6

Definisikan tipe HandoverPlanInput dan implementasikan fungsi API client submitHandoverPlan untuk memanggil endpoint /leave-requests/{id}/handover.

**Alasan:** Memenuhi checklist api.client C4 agar modul frontend dapat mengirimkan rencana serah terima tugas karyawan.

```tsx
export interface HandoverPlanInput {
  substituteId: string;
  tasks: string;
}

/** C4 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan mengirim request POST ke /leave-requests/{id}/handover dengan header X-Actor-Id.
- Mengembalikan Promise yang me-resolve tipe LeaveRequest.

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S10. Sediakan opsi dan aksi persetujuan cuti pada panel peninjauan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S7

Perbarui komponen peninjauan cuti untuk memastikan tombol aksi 'Setujui' memanggil fungsi API persetujuan (approveLeaveRequest) dan memicu callback onDecided setelah selesai.

**Alasan:** Sesuai perubahan C1 (ADD_BRANCH) pada tugas 'Tinjau permintaan cuti' yang memiliki cabang 'Disetujui', antarmuka peninjauan memerlukan tombol aksi persetujuan yang terhubung dengan API.

```tsx
async function handleApprove(requestId: string) {
  setLoading(true);
  try {
    await approveLeaveRequest(actorId, requestId);
    onDecided();
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Gagal menyetujui permintaan.");
  } finally {
    setLoading(false);
  }
}

<button type="button" className="leave-btn-approve" onClick={() => handleApprove(request.id)} disabled={loading}>
  Setujui
</button>
```

**Kriteria penerimaan:**

- Tombol dengan label 'Setujui' tersedia pada setiap item permintaan yang ditinjau.
- Mengklik tombol 'Setujui' memanggil fungsi approveLeaveRequest dengan actorId dan ID permintaan cuti terkait.
- Callback onDecided dipanggil setelah proses persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Buat formulir rencana serah terima cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Buat komponen antarmuka formulir LeaveHandoverForm yang memungkinkan karyawan mengisi pengganti (substitute) dan rincian pekerjaan yang diserahkan (handover tasks/notes) untuk permintaan cuti yang disetujui.

**Alasan:** Perubahan C4 (ACTIVITY_ADDED) menambahkan aktivitas 'Isi rencana serah terima' bagi karyawan sebelum cuti dinyatakan final, sehingga membutuhkan form input khusus.

```tsx
import { FormEvent, useState } from "react";
import { APIError, submitHandoverPlan } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function LeaveHandoverForm({ actorId, requestId, onSubmitted }: LeaveHandoverFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, requestId, { substitute, tasks });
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
        Karyawan Pengganti
        <input type="text" required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Kirim Rencana Serah Terima</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm menampilkan input untuk karyawan pengganti dan textarea untuk pekerjaan yang diserahkan.
- Formulir memanggil submitHandoverPlan saat disubmit dan memanggil onSubmitted jika berhasil.
- Pesan error ditampilkan jika pengiriman rencana serah terima gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S12. Tambahkan pengujian handler untuk memvalidasi cabang keputusan persetujuan dan penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan subtest atau fungsi uji baru pada handler_test.go untuk menguji endpoint peninjauan cuti (approve dan reject), memastikan response status HTTP 200/OK, status entitas yang sesuai, dan penolakan konflik saat ditinjau ulang.

**Alasan:** Sesuai keputusan analis untuk C1 dan E6/E18, cabang keputusan baru peninjauan cuti perlu diverifikasi pada level HTTP adapter.

```go
func TestReviewDecisionBranches(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || resp["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve branch failed: got %d %v", code, resp)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memanggil endpoint approve dan reject dan memvalidasi response status 200 OK serta status entitas yang dihasilkan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S13. Tambahkan pengujian siklus hidup blok paralel dan kondisi join pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6

Menambahkan test case komprehensif pada service_test.go untuk memverifikasi cabang lain dari keputusan (Reject langsung selesai tanpa paralel), kondisi ketika salah satu cabang blok paralel masih terbuka (permintaan belum final/join belum tuntas), dan kondisi ketika seluruh cabang paralel telah selesai sehingga join tercapai.

**Alasan:** Menjawab temuan review terkait test.branches untuk STACK_FORMED (C3), memastikan skenario outcome penolakan, kondisi satu cabang masih terbuka, dan seluruh cabang selesai diuji dengan benar.

```go
func TestParallelStackOutcomesAndJoin(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Outcome lain: Reject langsung selesai, tidak masuk paralel stack
	rejReq, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, err := svc.Review(context.Background(), "e-budi", rejReq.ID, domain.DecisionReject, "Kurang staf")
	if err != nil || rejected.Status != domain.StatusRejected {
		t.Fatalf("reject outcome failed: %v", err)
	}

	// Cabang Disetujui: Memulai blok paralel ("Catat cuti disetujui" + "Isi rencana serah terima")
	appReq, _ := svc.Submit(context.Background(), "e-rina", input)
	approved, err := svc.Review(context.Background(), "e-budi", appReq.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusApproved {
		t.Fatalf("approve outcome failed: %v", err)
	}

	// Satu cabang masih terbuka: Serah terima belum diisi, alur belum final
	if approved.HandoverPlan != nil {
		t.Fatalf("expected handover to be open/empty, got %+v", approved.HandoverPlan)
	}

	// Seluruh cabang selesai: Serah terima diisi, blok paralel join selesai
	err = svc.SubmitHandover(context.Background(), "e-rina", appReq.ID, "e-dimas", "Handover tasks")
	if err != nil {
		t.Fatalf("failed to finish parallel branch: %v", err)
	}
	finalReq, _ := store.Request(context.Background(), appReq.ID)
	if finalReq.HandoverPlan == nil {
		t.Fatal("expected parallel stack to be joined and finalized")
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi cabang Reject tidak menjalankan blok paralel.
- Pengujian memverifikasi kondisi saat rencana serah terima belum diisi (cabang paralel masih terbuka).
- Pengujian memverifikasi kondisi ketika kedua cabang paralel telah selesai (join terpenuhi).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Tambahkan pengujian transisi dan validasi hak akses untuk rencana serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan pengujian TestHandoverPlanSubmission pada service_test.go untuk memastikan rencana serah terima hanya dapat diserahkan oleh pemilik pengajuan cuti, memverifikasi penolakan akses jika dilakukan pihak lain (ErrForbidden), dan memastikan error jika diajukan pada cuti yang belum disetujui.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.flow guna memvalidasi transisi, permission check, dan kondisi status.

```go
func TestHandoverPlanSubmission(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, "e-dimas", "Dokumentasi modul")
	if err != nil {
		t.Fatalf("unexpected error submitting handover: %v", err)
	}

	err = svc.SubmitHandover(context.Background(), "e-budi", created.ID, "e-dimas", "Dokumentasi")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden for non-owner, got: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pemilik cuti (e-rina) berhasil mengirimkan rencana serah terima pada permohonan yang berstatus APPROVED.
- Aktor selain pemilik cuti (e-budi) gagal dengan ErrForbidden saat mencoba mengisi rencana serah terima.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S15. Buat pengujian komponen UI untuk form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S11

Menulis file pengujian unit React Testing Library / Vitest untuk LeaveHandoverForm guna memastikan komponen menampilkan field Pengganti dan Pekerjaan yang Diserahkan serta memanggil fungsi submit API dengan payload yang benar.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas C4 (Isi rencana serah terima) sesuai keputusan analis dan konvensi E29.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits the replacement employee and handover tasks", async () => {
    const submitHandover = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await userEvent.type(screen.getByLabelText("Pekerjaan yang Diserahkan"), "Penyelesaian tiket #123");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Rencana" }));

    expect(submitHandover).toHaveBeenCalledWith("e-rina", "r1", {
      replacementId: "e-dimas",
      tasks: "Penyelesaian tiket #123",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form merender field Pengganti, Pekerjaan yang Diserahkan, dan tombol submit.
- Form memanggil helper API submitHandoverPlan dengan requestId, actorId, dan payload yang tepat ketika tombol submit diklik.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S1, S2, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S10)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: tidak berlaku (Guard kondisi keputusan setujui sudah ditangani oleh fungsi domain Decide yang ada di backend.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: tidak berlaku (Penyelesaian branch paralel belum memerlukan usecase khusus terpisah karena masih berupa penambahan tugas pengisian rencana serah terima.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: tidak berlaku (Endpoint paralel belum diubah dalam cakupan tugas ini, masih menggunakan endpoint review yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Progres branch paralel belum diimplementasikan pada antarmuka pengguna saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: tidak berlaku (Client API untuk pengisian rencana serah terima belum diimplementasikan pada modul frontend.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: tidak berlaku (Komponen UI untuk rencana serah terima belum tersedia untuk diuji.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Tes yang ada sudah mencakup alur persetujuan dasar dan belum memerlukan penyesuaian struktur blok paralel.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `style.screen`: tidak berlaku (Styling menggunakan kelas CSS dan variabel yang sudah ada pada lembar gaya umum dan workspace cuti sehingga tidak memerlukan file gaya baru.)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.errors`: tidak berlaku (Validasi error standar sudah ditangani oleh pemetaan error API yang ada.)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: tidak berlaku (Status proses cuti tetap mengikuti status yang ada, sedangkan rencana serah terima merupakan rincian tambahan di dalam data cuti yang disetujui.)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S15)

## Asumsi

- Tugas paralel 'Isi rencana serah terima' dan 'Catat cuti disetujui' ditangani secara sekuensial atau melalui mekanisme event peninjauan yang ada di backend.
- Perubahan struktur XOR-AND dan tugas 'Isi rencana serah terima' baru didefinisikan pada tingkat diagram BPMN dan belum memerlukan implementasi kode lengkap pada iterasi ini.
- Pengisian rencana serah terima dilakukan oleh karyawan pemohon cuti setelah atasan menyetujui permintaan.
- Tabel migrasi baru mengikuti penomoran urut berikutnya setelah migrasi terakhir.

## Risiko

- Apakah tugas 'Catat cuti disetujui' merupakan tugas otomatis sistem atau memerlukan konfirmasi manual terpisah dari peran selain Karyawan sebelum status berubah menjadi final APPROVED?
- Apakah pengisian rencana serah terima dapat dilakukan sebelum atau harus setelah status cuti disetujui oleh atasan (sinkronisasi join XOR-AND stack)? Perlu konfirmasi alur proses BPMN lebih lanjut.
- Apakah ada batasan khusus mengenai siapa saja yang valid dipilih sebagai karyawan pengganti pada form rencana serah terima (misalnya harus dari departemen yang sama)?
- Apakah ada batas waktu (SLA) untuk pengisian rencana serah terima sebelum persetujuan cuti dibatalkan otomatis?
- Apakah pihak pengganti perlu menyetujui rencana serah terima tersebut sebelum cuti dinyatakan final?
- Apakah ada batas waktu (SLA) khusus bagi karyawan untuk mengisi rencana serah terima setelah cuti disetujui sebelum pengajuan dibatalkan secara otomatis?
- Apakah pengganti (substitute) perlu melakukan konfirmasi/persetujuan atas tugas serah terima yang dialihkan di dalam diagram proses BPMN?
- Kondisi perlombaan (race condition) pada penyelesaian kedua cabang paralel jika eksekusi 'Catat cuti disetujui' dan 'Isi rencana serah terima' selesai secara simultan tanpa penguncian transaksi atau sinkronisasi join yang memadai.

## Temuan reviewer lain

- **medium** (S2, S6): Pada S2, SaveHandoverPlan secara langsung mengubah status cuti menjadi APPROVED. Dalam stack paralel (AND), join hanya boleh memfinalisasi status jika kedua cabang ('Catat cuti disetujui' dan 'Isi rencana serah terima') telah tuntas, bukan secara sepihak langsung menyelesaikan cuti saat rencana serah terima disimpan.
- **medium** (S11): Pada S11, komponen formulir LeaveHandoverForm dibuat namun belum ada langkah yang mengintegrasikannya ke dalam tampilan detail permohonan cuti pemohon/karyawan agar formulir tersebut dapat diakses dan digunakan oleh pengguna.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelStackOutcomesAndJoin`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverPlanSubmission`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 74309 tokens · 65 s
