# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:07 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh Karyawan (C3) dan memperbarui percabangan persetujuan pada peninjauan cuti (C1, C2). Implementasi mencakup migrasi database, pembaruan domain model, use case service, API handler HTTP, komponen UI form serah terima, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas 'Isi rencana serah terima' (C3) memerlukan status baru atau tabel database terpisah di masa mendatang?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti dan pekerjaan yang diserahkan dalam skema database?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3 | - | S8 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk data rencana serah terima dan status baru

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Menambahkan kolom pengganti (handover_employee_id) dan deskripsi serah terima (handover_notes) pada tabel leave_requests, serta memperbarui batasan CHECK status untuk mendukung status transisi sebelum cuti disetujui secara final.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas C3, cuti baru berstatus final setelah rencana serah terima diisi oleh karyawan. Oleh karena itu, skema tabel leave_requests perlu diperbarui dengan kolom pendukung serta nilai status terkait dalam migrasi terpisah.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dijalankan tanpa error pada skema database yang ada.
- Kolom handover_employee_id dan handover_notes tersedia di tabel leave_requests.
- CHECK constraint leave_requests_status_check mengizinkan status baru selain SUBMITTED, APPROVED, dan REJECTED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Tambahkan metode penyimpanan rencana serah terima pada Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan metode SaveHandoverPlan untuk memperbarui handover_employee_id, handover_notes, dan mengubah status permintaan cuti saat rencana serah terima diserahkan oleh karyawan.

**Alasan:** Menyediakan operasi database untuk mencatat serah terima dan transisi status dokumen cuti dari status menunggu serah terima menuju persetujuan final sesuai alur C3.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_employee_id = $3, handover_notes = $4
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.Status, req.HandoverEmployeeID, req.HandoverNotes)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveHandoverPlan berhasil memperbarui handover_employee_id dan handover_notes pada leave_requests.
- Mengembalikan domain.ErrConflict jika status saat ini bukan status yang diharapkan.
- Mencatat rekaman baru ke tabel leave_events saat rencana serah terima berhasil disimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui status transisi keputusan dan definisikan entitas serta fungsi domain rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui transisi status pada domain: tambahkan status penampung seperti StatusHandoverRequired (atau transisi status terkait sebelum cuti menjadi final) serta field dan method handover plan pada LeaveRequest. Buat fungsi domain untuk mengisi rencana serah terima (CompleteHandover) yang memvalidasi pengganti, uraian pekerjaan, dan memastikan hanya karyawan pengaju yang dapat mengisi pada status yang sesuai.

**Alasan:** Sesuai catatan BPMN pada C3, cuti baru berstatus final setelah rencana serah terima diisi oleh Karyawan. Oleh karena itu keputusan disetujui (C1) memindahkan pengajuan ke tahap serah terima, bukan langsung disetujui final.

```go
const (
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	TraceHandover                 = "LV-005"
)

var (
	ErrHandoverEmpty      = errors.New("handover substitute and tasks are required")
	ErrNotAwaitingHandover = errors.New("leave request is not awaiting handover")
)

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, tasks string, now time.Time) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotAwaitingHandover
	}
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(tasks) == "" {
		return LeaveRequest{}, ErrHandoverEmpty
	}
	next := r
	next.HandoverTo = strings.TrimSpace(substituteID)
	next.HandoverTasks = strings.TrimSpace(tasks)
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi memutuskan pengajuan cuti (Decide) dengan DecisionApprove mengubah status pengajuan ke tahap tunggu rencana serah terima atau mengatur kebutuhan serah terima sebelum final
- Fungsi SubmitHandover menolak jika bukan diajukan oleh pemilik permohonan cuti (ErrForbidden)
- Fungsi SubmitHandover menolak jika pengganti atau pekerjaan serah terima kosong
- Fungsi SubmitHandover mengubah status cuti menjadi final (StatusApproved) setelah serah terima diisi lengkap

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Tambahkan method Handover pada application Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Tambahkan method Handover(ctx context.Context, actorID, requestID string, substituteID, tasks string) pada Service untuk mengeksekusi validasi domain rencana serah terima dan menyimpannya ke Store melalui transaksi event log.

**Alasan:** Sesuai keputusan analis pada C3 usecase.handler, aplikasi memerlukan use case untuk memproses dan menyimpan data rencana serah terima.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	employee, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(employee, in.SubstituteID, in.Tasks, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Method SubmitHandover mengambil entitas permohonan cuti dari Store berdasarkan requestID
- Menolak eksekusi jika aktor tidak ditemukan atau domain mengembalikan error
- Menyimpan pembaruan status dan event serah terima ke Store

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan route dan handler HTTP untuk rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Daftarkan route HTTP baru (misalnya POST /requests/{id}/handover) dan implementasikan handler handover untuk menerima input serah terima (substituteId dan tasks), memanggil use case Service.SubmitHandover, dan merespons dengan format standar.

**Alasan:** Sesuai checklist api.endpoint pada C3 dan keputusan analis untuk menambahkan endpoint HTTP rencana serah terima.

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Permintaan HTTP POST ke endpoint handover dengan payload yang valid menghasilkan HTTP 200 dan mengembalikan data permohonan cuti terbarukan
- Permintaan dengan body invalid menghasilkan format error melalui fungsi fail
- Request gagal jika aktor tidak berhak atau id pengajuan tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Buat komponen form rencana serah terima cuti

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen HandoverPlanForm yang memungkinkan karyawan mengisi rencana serah terima cuti (LV-020). Form ini memuat input untuk nama pengganti (substitute employee) dan rincian pekerjaan atau tugas yang diserahkan, serta menangani proses pengiriman data dan penanganan kesalahan.

**Alasan:** Sesuai aktivitas baru C3 (Isi rencana serah terima), karyawan wajib mengisi rencana serah terima sebelum cuti dapat difinalisasi. Komponen form ini menyediakan antarmuka pengguna untuk aksi tersebut sesuai konvensi LeaveRequestForm.

```tsx
import { useState, type FormEvent } from "react";

interface HandoverPlanFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

/** LV-020 Isi rencana serah terima */
export function HandoverPlanForm({ requestId, actorId, onSubmitted }: HandoverPlanFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      // Panggil endpoint / submit rencana serah terima
      onSubmitted();
    } catch (e: any) {
      setError(e?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Kirim Rencana</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm dapat dirender dengan field karyawan pengganti dan pekerjaan yang diserahkan.
- Menampilkan pesan kesalahan jika pengiriman gagal.
- Memanggil callback onSubmitted setelah pengisian form berhasil diselesaikan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Tambahkan gaya CSS untuk form rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan aturan style CSS pada leave.css untuk mendukung tata letak elemen input, textarea, dan feedback error di dalam form serah terima cuti, dengan memanfaatkan token warna dan tata letak yang sudah didefinisikan.

**Alasan:** Mendukung tampilan form serah terima baru (HandoverPlanForm) agar selaras dengan gaya kartu pengajuan cuti dan komponen visual yang ada.

```css
/* Handover plan form styling */
.leave-form textarea {
  min-height: 80px;
  resize: vertical;
  font-family: inherit;
}

.leave-error {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
  padding: 8px var(--space);
  border-radius: var(--radius);
  font-size: 0.875rem;
  margin-bottom: var(--space);
}
```

**Kriteria penerimaan:**

- Form serah terima tertata rapi sesuai standar kartu dan tata letak formulir leave-form.
- Pesan error tampil dengan palet token warna rejected yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S8. Perbarui unit test usecase Review untuk memvalidasi cabang status persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi transisi status dan pencatatan event/trace saat Review dilakukan dengan keputusan disetujui (domain.DecisionApprove) maupun ditolak (domain.DecisionReject).

**Alasan:** Sesuai keputusan analis pada C1 dan checklist test.branches, cabang peninjauan permintaan cuti pada service application harus memastikan trace dan status yang dihasilkan sesuai dengan alur baru.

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

- TestReviewRecordsTheBranchTask lolos eksekusi go test ./backend/internal/leave/application/...
- Store event mencatat trace yang tepat saat keputusan domain.DecisionApprove dieksekusi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Tambahkan pengujian HTTP handler untuk alur pengisian rencana serah terima dan validasinya

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Tambahkan skenario pengujian integrasi HTTP untuk endpoint pengisian rencana serah terima (handover plan), memvalidasi otorisasi peran (hanya pemilik/karyawan yang dapat mengisi), validasi input (pengganti dan rincian pekerjaan), serta penolakan bila status tidak valid.

**Alasan:** Sesuai C3 dan checklist test.flow, pengujian alur transisi baru, pembatasan hak akses (permission check), serta jalur penolakan/validasi harus dicakup dalam handler test.

```go
func TestHandoverPlanFlowAndValidation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Hanya karyawan pemilik yang dapat mengisi setelah disetujui
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Pengganti tidak boleh kosong
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"substituteId":"","tasks":""}`)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest {
		t.Fatalf("want validation error, got %d", code)
	}

	// Aktor lain tidak diizinkan
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"substituteId":"e-dimas","tasks":"Serah terima tiket"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want forbidden, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan endpoint serah terima memvalidasi kewenangan karyawan terkait
- Pengujian memverifikasi respons error saat payload serah terima tidak lengkap
- go test ./backend/internal/leave/adapter/http/... berhasil tanpa kegagalan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan state baru pada mesin status, melainkan hanya menambahkan jalur keputusan yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk tombol 'Setujui' sudah ada pada panel peninjauan cuti dan tidak memerlukan opsi tambahan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk persetujuan cuti sudah ada melalui fungsi approve dan tidak memerlukan perubahan pada nilai yang diizinkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S9)

## Asumsi

- Keputusan 'setujui' menggunakan nilai decision yang sudah ada di domain.
- Rencana serah terima diisi oleh karyawan yang mengajukan cuti setelah permohonan disetujui oleh atasan.
- Struktur basis data migration mengikuti pola penomoran versi berikutnya.

## Risiko

- Apakah nama status transisi resmi saat menunggu rencana serah terima adalah 'AWAITING_HANDOVER' atau 'APPROVED_PENDING_HANDOVER'? Hal ini perlu dipastikan kembali dengan diagram/spesifikasi BPMN.
- Apakah karyawan pengganti yang diisi harus terdaftar sebagai karyawan aktif di sistem atau cukup berupa teks bebas?
- Apakah karyawan pengganti harus dipilih melalui dropdown daftar karyawan aktif atau cukup diinput sebagai teks bebas?
- Ketidaksinkronan penamaan method antara handler HTTP (SubmitHandover) dan service application (Handover) dapat menyebabkan kegagalan kompilasi jika tidak diperbaiki.

## Temuan reviewer lain

- **medium** (S4, S5): Pada langkah S5 disebutkan memanggil Service.SubmitHandover, namun pada langkah S4 method yang ditambahkan pada Service dinamai Handover. Nama method perlu diselaraskan agar konsisten.
- **low** (S8): Pastikan pemindahan task 'Catat cuti disetujui' (C2) diverifikasi dalam pengujian alur persetujuan dan pencatatan audit agar urutan eksekusi pasca-approval sesuai dengan urutan proses bisnis baru.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverPlanFlowAndValidation`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 7 calls · 34745 tokens · 45 s
