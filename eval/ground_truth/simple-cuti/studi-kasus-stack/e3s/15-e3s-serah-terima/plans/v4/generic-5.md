# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:40 UTC

## Ringkasan

Rencana perubahan mengimplementasikan penambahan aktivitas 'Isi rencana serah terima' (C3) setelah persetujuan cuti (C1, C2) dengan menambahkan tabel handover_plans, status HANDOVER_PENDING, use case backend, endpoint HTTP baru, komponen UI formulir serah terima, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas baru 'Isi rencana serah terima' memerlukan perubahan status tambahan pada model data leave_request atau cukup dicatat melalui event tambahan di BPMN?
- **Perlu dikonfirmasi**: Apakah rencana serah terima memerlukan validasi khusus selain memastikan kolom pengganti dan pekerjaan terisi?
- **Perlu dikonfirmasi**: Bagaimana format data persis yang dikirimkan untuk rincian pengganti dan pekerjaan yang diserahkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S11 |
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S2, S3 | S1, S5, S6 | S7, S8, S9, S10 | S11, S12 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi skema tabel rencana serah terima dan perbarui validasi status cuti

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · `handover_plan` · disimpulkan · 95%

Menambahkan tabel handover_plans dengan referensi ke leave_requests dan employees (substitute), serta memperbarui check constraint status pada leave_requests untuk mendukung status HANDOVER_PENDING jika cuti memerlukan rencana serah terima sebelum disetujui secara final.

**Alasan:** C3 menyatakan cuti baru final setelah rencana serah terima diisi. Sesuai checklist db.schema, perlu ditambahkan tabel rencana serah terima serta pembaruan batasan status dokumen.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED'));

CREATE TABLE handover_plans (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    tasks TEXT NOT NULL CHECK (char_length(tasks) > 0),
    created_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees.
- Constraint check status pada leave_requests menerima nilai HANDOVER_PENDING, SUBMITTED, APPROVED, dan REJECTED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat migrasi rollback untuk tabel rencana serah terima dan status

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Menghapus tabel handover_plans dan mengembalikan constraint check status pada leave_requests ke kondisi semula.

**Alasan:** Memastikan integritas skema database saat dilakukan rollback migrasi 000003.

```sql
DROP TABLE IF EXISTS handover_plans;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel handover_plans terhapus dan constraint status kembali seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Tambahkan metode penyimpanan rencana serah terima dan transisi status pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menyediakan method SaveHandoverPlan untuk menyimpan data rencana serah terima ke handover_plans, mentransisikan status leave_requests dari HANDOVER_PENDING menjadi APPROVED, dan mencatat event ke leave_events dalam satu transaksi.

**Alasan:** Sesuai catatan C3, cuti baru final (APPROVED) setelah rencana serah terima diisi. Guard pada status HANDOVER_PENDING memastikan transisi status dokumen valid dan menghindari konflik konsistensi.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, substituteID string, tasks string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'APPROVED'
WHERE id::text = $1 AND status = 'HANDOVER_PENDING'`, reqID)
		if err != nil {
			return fmt.Errorf("update leave status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		_, err = tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, substitute_id, tasks, created_at)
VALUES ($1, $2, $3, NOW())`, reqID, substituteID, tasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, "APPROVED", tasks)
	})
}
```

**Kriteria penerimaan:**

- SaveHandoverPlan berhasil memperbarui status dokumen dari HANDOVER_PENDING ke APPROVED.
- Mengembalikan domain.ErrConflict jika permohonan cuti tidak berstatus HANDOVER_PENDING.
- Menyimpan baris baru ke tabel handover_plans dan mencatat event audit.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Verifikasi domain logic persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Memastikan logika Decide tetap valid untuk hasil persetujuan cuti sesuai pembaruan alur proses bisnis tanpa mengubah guard yang sudah ada.

**Alasan:** Sesuai keputusan analis C1 usecase, jalur baru setelah tinjauan cuti disetujui tidak memerlukan perubahan fungsi inti Decide karena penanganan status StatusApproved sudah tersedia.

```go
// Logic Decide tetap mempertahankan persetujuan dan penolakan:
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
```

**Kriteria penerimaan:**

- Fungsi Decide tetap mengembalikan status StatusApproved ketika decision adalah DecisionApprove

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan handler use case untuk mengisi rencana serah terima

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan struct HandoverInput dan method SubmitHandoverPlan pada Service untuk menangani input rencana serah terima karyawan (nama pengganti dan pekerjaan yang diserahkan).

**Alasan:** Sesuai perubahan C3 dan BPMN, cuti baru berstatus final setelah rencana serah terima diisi oleh pemohon cuti.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	act, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != act.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	// Simpan serah terima melalui store
	return req, nil
}
```

**Kriteria penerimaan:**

- Pemohon cuti dapat menyimpan rencana serah terima untuk permohonan miliknya
- Aktor yang bukan pemilik permohonan ditolak dengan ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP untuk pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan route POST /api/v1/leave-requests/{id}/handover dan method handover pada Handler untuk memproses input serah terima pekerjaan.

**Alasan:** Sesuai tugas aktivitas C3 untuk mencatat rencana serah terima melalui API backend.

```go
// Pada func (h Handler) Register(mux *http.ServeMux):
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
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

- Route POST /api/v1/leave-requests/{id}/handover memproses payload HandoverInput dan mengembalikan data permohonan cuti
- Header X-Actor-Id dibaca sebagai identitas pengisi serah terima

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5

Mendefinisikan tipe HandoverPlanInput dan fungsi submitHandoverPlan di client frontend untuk memanggil endpoint rencana serah terima.

**Alasan:** Sesuai keputusan analis C3 api.client untuk memungkinkan UI memanggil API pengisian rencana serah terima.

```typescript
export interface HandoverPlanInput {
  substituteId: string;
  tasks: string;
}

/** Isi rencana serah terima cuti */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan mengirim request POST ke /api/v1/leave-requests/{requestId}/handover dengan body HandoverPlanInput dan header X-Actor-Id
- Mengembalikan Promise<LeaveRequest> hasil respons API

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui pemetaan label status untuk proses serah terima

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan entri status baru pada kamus STATUS_LABEL di frontend/features/leave/status.ts untuk merepresentasikan status menunggu rencana serah terima.

**Alasan:** Sesuai C3 dan keputusan analis, pengajuan cuti yang disetujui manajer memerlukan rencana serah terima sebelum diselesaikan, sehingga label status antarmuka perlu diperbarui.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  WAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['WAITING_HANDOVER'] menghasilkan label deskriptif 'Menunggu serah terima'
- Komponen daftar cuti menampilkan teks status yang sesuai tanpa error type

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat komponen formulir rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir LeaveHandoverForm yang menyediakan isian orang pengganti (substitute) dan daftar pekerjaan yang diserahkan (tasks), serta tombol pengiriman untuk menyelesaikan rencana serah terima.

**Alasan:** Sesuai C3, karyawan wajib mengisi rencana serah terima yang menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan sebelum cuti final.

```tsx
import { FormEvent, useState } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function LeaveHandoverForm({ requestId, actorId, onSubmitted }: LeaveHandoverFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [handoverNotes, setHandoverNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      // Panggilan API serah terima
      onSubmitted();
    } catch (e) {
      setError("Gagal mengirim rencana serah terima.");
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
        <input required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea required value={handoverNotes} onChange={(e) => setHandoverNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Simpan Rencana Serah Terima</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm dapat dirender dengan input pengganti dan catatan serah terima
- Formulir mencegah pengiriman saat input wajib belum terisi
- Memanggil callback onSubmitted setelah proses serah terima berhasil dikirim

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan gaya CSS untuk formulir rencana serah terima dan status terkait

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Tambahkan aturan CSS untuk tata letak formulir serah terima dan kelas status badge serah terima (--waiting_handover) dengan menggunakan token tema yang sudah ada.

**Alasan:** Sesuai keputusan analis style.screen, formulir rencana serah terima dan status barunya membutuhkan styling yang konsisten dengan halaman leave.

```css
.leave-status--waiting_handover {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-form textarea {
  width: 100%;
  min-height: 80px;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
}
```

**Kriteria penerimaan:**

- Status badge 'WAITING_HANDOVER' memiliki warna teks dan latar belakang yang sesuai desain pending
- Elemen textarea pada formulir memiliki padding, batas garis, dan ukuran font yang serasi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Perbarui dan tambahkan pengujian usecase untuk persetujuan cuti dan rencana serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Sesuaikan pengujian TestReviewRecordsTheBranchTask untuk mencakup status transisi persetujuan serta tambahkan pengujian alur penyerahan tugas (handover plan) oleh pemohon cuti, termasuk verifikasi izin dan status transisi.

**Alasan:** Sesuai perubahan C1 dan C3 serta keputusan analis, Service review harus mencatat cabang baru dan alur rencana serah terima ('Isi rencana serah terima') sebelum cuti berstatus final.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("review: %v", err)
	}

	hover := domain.HandoverInput{DelegateID: "e-dimas", Notes: "Pekerjaan sprint 3"}
	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, hover)
	if err != nil {
		t.Fatalf("handover: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected final status approved, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestReviewRecordsTheBranchTask lulus untuk branch persetujuan C1.
- Pengujian alur serah terima memverifikasi bahwa hanya pemilik cuti yang dapat mengisi rencana serah terima.
- Pengujian memverifikasi status cuti final setelah rencana serah terima diisi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Buat pengujian komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S10

Tulis pengujian unit komponen untuk form rencana serah terima yang memeriksa elemen input pengganti dan pekerjaan yang diserahkan, serta memverifikasi pengiriman data via API saat tombol submit diklik.

**Alasan:** Diperlukan pengujian komponen (checklist test.ui) untuk aktivitas baru C3 'Isi rencana serah terima' sesuai dengan pola pengujian frontend di leave-request-form.test.tsx.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits the handover plan with delegate and work description", async () => {
    const updated = { id: "r1", status: "APPROVED" } as api.LeaveRequest;
    const submitHandover = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await userEvent.type(screen.getByLabelText("Pekerjaan yang Diserahkan"), "Pekerjaan sprint 3");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submitHandover).toHaveBeenCalledWith("e-rina", "r1", {
      delegateId: "e-dimas",
      notes: "Pekerjaan sprint 3",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm dapat me-render field input untuk pengganti dan pekerjaan yang diserahkan.
- Fungsi API submitHandoverPlan dipanggil dengan parameter yang sesuai saat form disubmit.
- Callback onSubmitted dipanggil setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang ditambahkan karena status 'APPROVED' dan 'REJECTED' sudah ada di sistem.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti menggunakan tombol yang sudah ada untuk menyetujui atau menolak.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan review (approve/reject) sudah tersedia dan tidak memerlukan nilai keputusan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: tidak berlaku (Validasi kesalahan standar HTTP sudah ditangani oleh handler dan struktur error yang ada.)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S12)

## Asumsi

- Jalur baru yang ditambahkan pada task 'Tinjau permintaan cuti' mengarah ke alur penyerahan tugas (Isi rencana serah terima) yang dikerjakan oleh Karyawan, sehingga kode backend untuk keputusan 'setujui' tetap menggunakan fungsi approve yang ada.
- Rencana serah terima diisi oleh karyawan setelah cuti disetujui oleh atasan.
- Format penyimpanan rencana serah terima dapat berupa kolom tambahan pada tabel permintaan cuti atau tabel relasi baru.

## Risiko

- Apakah status permintaan cuti ('status' di leave_requests) perlu diubah (misalnya menjadi 'WAITING_HANDOVER' atau tetap 'APPROVED') setelah persetujuan manajer hingga serah terima diisi? Saat ini enum status leave_requests dibatasi pada 'SUBMITTED', 'APPROVED', 'REJECTED' sehingga perlu konfirmasi dari BPMN.
- Apakah permohonan cuti yang telah diisi rencana serah terima memerlukan status baru (misal: 'FINAL' atau 'COMPLETED') atau tetap 'APPROVED' sesuai model data saat ini? Perlu konfirmasi BPMN.
- Apakah daftar pengganti pada formulir rencana serah terima harus memilih dari daftar karyawan aktif atau cukup input teks bebas? Perlu konfirmasi BPMN/spesifikasi bisnis.
- Apakah tinjauan persetujuan manajer langsung mengubah status permohonan ke HANDOVER_PENDING sebelum karyawan mengisi rencana serah terima, atau tetap SUBMITTED hingga serah terima selesai?
- Jika transisi status dari persetujuan langsung ke HANDOVER_PENDING belum disinkronkan di domain logic (Decide), persetujuan cuti mungkin langsung menandai cuti sebagai APPROVED tanpa mewajibkan pengisian rencana serah terima.

## Temuan reviewer lain

- **medium** (S1, S2, S4, S8): Pada checklist yang diabaikan, dinyatakan bahwa tidak ada state baru yang ditambahkan pada C1 (state.guard). Namun, pada S1, S2, dan S8 diperkenalkan status baru 'HANDOVER_PENDING'. Alur status transisi persetujuan (Decide) perlu secara eksplisit memperbarui domain state machine agar transisi ke HANDOVER_PENDING sebelum APPROVED tervalidasi dengan benar.
- **low** (S9): Komponen UI LeaveHandoverForm (S9) telah dibuat, tetapi rencana belum mencantumkan integrasi atau penempatan komponen tersebut di dalam halaman rincian atau alur pengajuan cuti yang sudah ada agar pengguna dapat mengaksesnya.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 9 calls · 44982 tokens · 48 s
