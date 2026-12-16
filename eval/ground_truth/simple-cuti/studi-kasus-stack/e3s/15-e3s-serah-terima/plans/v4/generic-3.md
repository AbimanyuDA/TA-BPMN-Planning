# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:39 UTC

## Ringkasan

Rencana perubahan menambahkan aktivitas pengisian rencana serah terima oleh karyawan serta pembaruan alur persetujuan cuti. Rencana mencakup penambahan tabel handover_plans, pembaruan domain dan service di backend, pembuatan endpoint HTTP, serta antarmuka formulir di frontend beserta unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi task baru 'Isi rencana serah terima' oleh Karyawan terhadap pemanggilan API atau perubahan status pada backend?
- **Perlu dikonfirmasi**: Apakah rencana serah terima memerlukan validasi khusus terhadap siapa yang dipilih sebagai pengganti?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail pekerjaan yang diserahkan dalam basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S2 | - | S8 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S3, S4 | S5, S6, S7 | S9, S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel rencana serah terima cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · `handover_plans` · disimpulkan · 95%

Menambahkan tabel `handover_plans` yang mereferensikan `leave_requests` dan `employees` (pengganti), serta mencakup deskripsi pekerjaan yang diserahkan. Selain itu, perbarui batasan CHECK status pada `leave_requests` jika status baru diperkenalkan.

**Alasan:** Sesuai perubahan C3 dan catatan diagram, cuti baru final setelah karyawan mengisi rencana serah terima yang menyebutkan siapa yang menggantikan dan pekerjaan apa yang diserahkan.

```sql
CREATE TABLE handover_plans (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    delegate_id TEXT NOT NULL REFERENCES employees (id),
    tasks_note  TEXT NOT NULL CHECK (char_length(tasks_note) BETWEEN 1 AND 1000),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_handover_request UNIQUE (request_id)
);

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql berhasil dijalankan pada database postgres.
- Tabel handover_plans terbuat dengan foreign key ke leave_requests dan employees.
- Status PENDING_HANDOVER dapat disimpan pada tabel leave_requests tanpa error constraint violation.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Perbarui logika domain pengajuan cuti untuk keputusan peninjauan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sesuaikan implementasi domain Decide untuk memastikan validasi peran manager, pencegahan self-review, dan perubahan status pengajuan cuti (SUBMITTED -> APPROVED atau REJECTED) tetap konsisten dengan model BPMN C1.

**Alasan:** Sesuai keputusan analis C1, jalur setelah disetujui ditambahkan namun aturan domain keputusan peninjauan tetap mempertahankan aturan persetujuan dan penolakan yang ada pada E11 dan E17.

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

- Decide mengembalikan ErrForbidden jika reviewer bukan RoleManager
- Decide mengembalikan ErrSelfReview jika reviewer.ID sama dengan req.EmployeeID
- Decide mengembalikan ErrNotPending jika status req bukan StatusSubmitted
- Decide menghasilkan status StatusApproved saat keputusan DecisionApprove
- Decide mengembalikan ErrNoteRequired jika DecisionReject tanpa catatan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Tambahkan method SubmitHandover dan input struct pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1

Definisikan HandoverInput dan tambahkan method SubmitHandover pada Service untuk memvalidasi delegasi dan deskripsi pekerjaan serah terima dari pemilik cuti, lalu menyimpannya melalui Store.

**Alasan:** BPMN C3 menambahkan aktivitas 'Isi rencana serah terima' (Karyawan) di mana cuti baru final setelah rencana ini diisi. Logic usecase handler ini menyimpan data delegasi dan pekerjaan serah terima.

```go
type HandoverInput struct {
	DelegateID string `json:"delegateId"`
	Tasks      string `json:"tasks"`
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
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	in.DelegateID = strings.TrimSpace(in.DelegateID)
	in.Tasks = strings.TrimSpace(in.Tasks)
	if in.DelegateID == "" || in.Tasks == "" {
		return domain.LeaveRequest{}, domain.ErrInvalidInput
	}
	req.DelegateID = in.DelegateID
	req.HandoverTasks = in.Tasks
	if err := s.Store.SaveHandover(ctx, req); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- SubmitHandover mengembalikan error jika actorID tidak terdaftar atau bukan pemilik pengajuan cuti
- SubmitHandover memvalidasi DelegateID dan Tasks tidak boleh kosong dan mengembalikan domain.ErrInvalidInput jika kosong
- SubmitHandover berhasil menyimpan data ke Store dan mengembalikan entitas LeaveRequest yang telah diperbarui

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S4. Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/handover dan pemetaan error API

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Tambahkan pendaftaran rute POST /api/v1/leave-requests/{id}/handover pada Handler.Register, buat method handler.handover untuk membaca body JSON dan mengeksekusi service, serta perbarui helper fail() untuk memetakan error aturan bisnis serah terima (ErrInvalidInput -> 400 INVALID_INPUT, ErrForbidden -> 403 FORBIDDEN, ErrNotFound -> 404 NOT_FOUND).

**Alasan:** Memenuhi checklist api.endpoint dan api.errors untuk menangani interaksi HTTP serta mendefinisikan kode error dan HTTP status bagi UI saat validasi aturan serah terima gagal.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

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

// Error mapping in fail helper:
// domain.ErrInvalidInput -> 400 (INVALID_INPUT: "Rencana serah terima tidak lengkap")
// domain.ErrForbidden    -> 403 (FORBIDDEN: "Hanya pemohon yang dapat mengisi serah terima")
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/handover dapat dipanggil dan mengembalikan status 200 OK beserta data leave request saat valid
- Mengembalikan HTTP 400 dengan error code INVALID_INPUT jika DelegateID atau Tasks kosong
- Mengembalikan HTTP 403 dengan error code FORBIDDEN jika actor bukan pemilik pengajuan cuti
- Mengembalikan HTTP 404 dengan error code NOT_FOUND jika pengajuan cuti tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `frontend/lib/api.ts:41-52` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S5. Tambahkan tipe HandoverInput dan fungsi submitHandoverPlan pada API client

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3

Definisikan tipe HandoverInput dan fungsi submitHandoverPlan untuk memanggil endpoint POST /api/v1/leave-requests/{id}/handover menggunakan helper api().

**Alasan:** Menyediakan fungsi klien frontend yang dipanggil oleh layar UI pengisian serah terima sesuai checklist api.client dan konvensi exemplar E27/E28.

```ts
export interface HandoverInput {
  delegateId: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan mengirim request POST ke /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id
- Request body berisi serialisasi JSON dari HandoverInput (delegateId dan tasks)
- Mengembalikan Promise yang me-resolve data LeaveRequest atau me-reject instance APIError saat respon gagal

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Buat komponen form rencana serah terima tugas

**CREATE** `frontend/features/leave/handover-form.tsx` · `HandoverForm` · disimpulkan · 95%

Bergantung pada: S4, S5

Membuat komponen HandoverForm agar karyawan dapat mengisi siapa penggantinya dan pekerjaan apa yang diserahkan untuk permintaan cuti yang telah disetujui.

**Alasan:** Sesuai aktivitas baru C3 'Isi rencana serah terima' (Karyawan), serah terima harus menyebutkan pengganti dan pekerjaan yang diserahkan sebelum cuti berstatus final.

```tsx
import { FormEvent, useState } from "react";

interface HandoverFormProps {
  requestId: string;
  onSubmitHandover: (requestId: string, data: { delegateId: string; tasks: string }) => Promise<void>;
}

export function HandoverForm({ requestId, onSubmitHandover }: HandoverFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSending(true);
    try {
      await onSubmitHandover(requestId, { delegateId, tasks });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={submit}>
      <h3>Rencana Serah Terima</h3>
      {error && <div className="leave-error">{error}</div>}
      <label>
        Karyawan Pengganti
        <input required value={delegateId} onChange={(e) => setDelegateId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverForm dapat menerima input karyawan pengganti dan deskripsi pekerjaan yang diserahkan
- Form melakukan validasi input wajib terisi sebelum memanggil callback onSubmitHandover
- Menampilkan pesan error saat pengiriman form rencana serah terima gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S7. Tambahkan gaya CSS untuk form serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan styling CSS untuk kelas `.leave-handover-form` dan elemen input pendukung di dalam modul cuti sesuai token desain yang ada.

**Alasan:** Form rencana serah terima membutuhkan tata letak dan jarak antar kolom yang konsisten dengan form pengajuan cuti yang sudah ada.

```css
.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-handover-form textarea {
  min-height: 80px;
  resize: vertical;
}

.leave-error {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
  padding: 8px 12px;
  border-radius: var(--radius);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Form rencana serah terima memiliki layout vertikal dengan jarak antar elemen berbasis variabel `--space`
- Komponen error menggunakan token warna `--color-rejected` dan `--color-rejected-bg`

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S8. Perbarui pengujian branch review untuk alur persetujuan baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Perbarui unit test TestReviewRecordsTheBranchTask untuk memvalidasi branch persetujuan cuti yang menuju ke status dan trace baru setelah pemisahan alur serah terima.

**Alasan:** Sesuai keputusan analis untuk C1 dan checklist test.branches, pengujian harus memverifikasi transisi branch approval dan jejak trace event pada application service.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusHandoverPending, domain.TraceApprove},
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

- TestReviewRecordsTheBranchTask lolos eksekusi untuk kedua cabang (Approve dan Reject).
- Trace log pada store mencatat event branch persetujuan dengan benar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Tambahkan pengujian service untuk alur dan hak akses pengisian rencana serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Tambahkan fungsi pengujian baru di service_test.go untuk menguji fungsi SubmitHandover: validasi izin aktor (hanya pemilik pengajuan), transisi status menuju APPROVED saat diserahkan, serta penolakan jika permohonan bukan dalam status yang siap diserahterimakan.

**Alasan:** Memenuhi checklist test.flow untuk menguji transisi state serah terima, pemeriksaan hak akses pengaju cuti, serta penolakan kondisi yang tidak valid.

```go
func TestSubmitHandoverPlanFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Other actor cannot submit handover
	_, err := svc.SubmitHandover(context.Background(), "e-dimas", created.ID, "e-dimas", "Task handover")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden, got %v", err)
	}

	// Owner submits handover successfully
	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, "e-dimas", "Task handover")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.HandoverTo != "e-dimas" {
		t.Fatalf("unexpected state after handover: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik pengajuan ditolak dengan domain.ErrForbidden.
- Pemilik pengajuan berhasil mengisi rencana serah terima dan status cuti berubah menjadi domain.StatusApproved.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Buat unit test komponen untuk form rencana serah terima

**CREATE** `frontend/features/leave/handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S7

Buat pengujian komponen handover-form.test.tsx menggunakan React Testing Library dan Vitest untuk menguji render input nama pengganti dan rincian pekerjaan, serta payload pengiriman data ke API.

**Alasan:** Memenuhi checklist test.ui dan rekomendasi analis untuk memastikan UI pengisian serah terima menampilkan form input yang tepat dan mengirim data sesuai kontrak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverForm } from "./handover-form";

afterEach(() => vi.restoreAllMocks());

describe("HandoverForm", () => {
  it("submits the replacement employee and handover tasks", async () => {
    const updated = { id: "r1", status: "APPROVED" } as api.LeaveRequest;
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<HandoverForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText("Rincian Pekerjaan"), "Dokumentasi sprint");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", {
      replacementId: "e-dimas",
      tasks: "Dokumentasi sprint",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- HandoverForm merender field Pengganti dan Rincian Pekerjaan beserta tombol submit.
- submitHandoverPlan dipanggil dengan actorId, requestId, dan payload input yang benar ketika tombol diklik.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Status dan transisi data yang ada sudah mencukupi kebutuhan peninjauan cuti tanpa memerlukan state guard tambahan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti sudah memiliki tombol untuk menyetujui dan menolak permintaan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan persetujuan sudah tersedia pada handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: tidak berlaku (Status dokumen tidak bertambah baru karena proses ini melengkapi langkah pada status yang sudah ada (disetujui).)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S10)

## Asumsi

- Pencatatan event persetujuan cuti menggunakan TraceApprove yang sudah ada di domain.
- Rencana serah terima diisi oleh karyawan setelah permohonan disetujui atasan.
- Pengganti dan pekerjaan yang diserahkan disimpan sebagai teks atau referensi dalam data terstruktur.

## Risiko

- Apakah status saat permintaan cuti disetujui manajer langsung berpindah ke 'PENDING_HANDOVER' sebelum serah terima diisi, atau tetap 'SUBMITTED' hingga rencana serah terima selesai?
- Apakah ada batasan khusus mengenai siapa saja karyawan yang berhak menjadi pengganti (delegate) dalam rencana serah terima?
- Apakah pengisian rencana serah terima dilakukan sebelum persetujuan manajer atau sesudah persetujuan diberikan (karena diagram menyatakan cuti baru final setelah rencana ini diisi)? Hal ini perlu klarifikasi pada spesifikasi alur BPMN.
- Apakah daftar pengganti pada rencana serah terima harus berupa dropdown karyawan aktif atau teks bebas perlu dikonfirmasi dalam diagram/kontrak BPMN.
- Apakah karyawan pengganti pada form serah terima harus divalidasi ke daftar karyawan aktif atau boleh sembarang teks/ID perlu dipastikan dengan BPMN.
- Apakah pengisian rencana serah terima memerlukan status pengajuan baru (misalnya HANDOVER_PENDING) atau dilakukan sebelum/sesudah status APPROVED menjadi final?
- Apakah ada batas waktu (deadline) pengisian rencana serah terima sebelum pengajuan cuti dibatalkan otomatis?
- Jika status cuti yang valid untuk serah terima belum distandarisasi antara backend domain logic dan status dokumen saat ini, pengajuan serah terima berisiko ditolak oleh validasi state.

## Temuan reviewer lain

- **medium** (S1): Langkah S1 menyebutkan kemungkinan memperbarui batasan CHECK status pada leave_requests, sementara checklist C3 menyatakan tidak ada penambahan status baru. Hal ini menimbulkan potensi ketidakkonsistenan status yang harus diverifikasi.
- **low** (S6): Komponen HandoverForm dibuat pada S6, namun belum dijelaskan halaman atau view induk mana yang akan me-render komponen form ini agar dapat diakses oleh pengguna secara end-to-end.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlanFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 9 calls · 48675 tokens · 56 s
