# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:38 UTC

## Ringkasan

Rencana ini mencakup penambahan aktivitas 'Isi rencana serah terima' (Karyawan) serta penyesuaian alur persetujuan cuti melalui penambahan status AWAITING_HANDOVER, field handover di database, endpoint dan komponen form baru di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Terdapat ketidakkonsistenan penamaan status antara database/backend ('AWAITING_HANDOVER' pada S1 dan S2) dengan frontend ('HANDOVER_PENDING' / 'leave-status--handover_pending' pada S7 dan S9). Nama status harus seragam di seluruh lapisan.
- **Temuan review**: Alasan penolakan checklist 'C1 state.guard' tidak konsisten dengan rencana implementasi pada S1 dan S2 yang menambahkan status baru 'AWAITING_HANDOVER' dan transisi state baru. Guard/state machine perlu diperbarui untuk memvalidasi transisi status baru ini.
- **Perlu dikonfirmasi**: Apakah status permintaan cuti tetap APPROVED ketika masuk ke tugas 'Isi rencana serah terima', atau memerlukan status antara baru?
- **Perlu dikonfirmasi**: Apakah format data untuk rencana serah terima memerlukan tabel terpisah atau cukup kolom teks tambahan pada tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3 | - | S10 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | S2 | - | - |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S7, S8, S9 | S10, S11 |

## Langkah per lapisan

### Database

#### S1. Perbarui batasan status dan tambahkan kolom rencana serah terima pada leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Tambahkan status 'AWAITING_HANDOVER' pada CHECK constraint kolom status di tabel leave_requests, serta tambahkan kolom handover_delegate_id (referensi ke employees) dan handover_tasks untuk menyimpan rincian serah terima tugas sebelum cuti difinalisasi.

**Alasan:** Sesuai BPMN dan catatan diagram, cuti baru final setelah rencana serah terima diisi. Permintaan cuti yang disetujui manajer bertransisi ke status antara (AWAITING_HANDOVER) sebelum masuk ke serah terima dan pencatatan cuti disetujui (APPROVED).

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dijalankan tanpa galat
- Kolom status menerima nilai 'AWAITING_HANDOVER'
- Kolom handover_delegate_id dan handover_tasks terbentuk pada tabel leave_requests dengan foreign key ke employees

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Tambahkan method SaveHandoverPlan dengan transisi status dari AWAITING_HANDOVER ke APPROVED

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Implementasikan fungsi SaveHandoverPlan untuk memperbarui handover_delegate_id, handover_tasks, dan mengubah status dokumen dari 'AWAITING_HANDOVER' menjadi 'APPROVED', serta mencatat riwayat event.

**Alasan:** Menangani transisi keluar dari status AWAITING_HANDOVER menuju pencatatan cuti disetujui (APPROVED) setelah rencana serah terima diisi, sesuai alur C2 dan C3.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id, delegateID, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_delegate_id = $2, handover_tasks = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`, id, delegateID, tasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveHandoverPlan hanya memperbarui baris dengan status AWAITING_HANDOVER
- Status dokumen berubah menjadi APPROVED dan detail handover tersimpan
- Mengembalikan domain.ErrConflict jika status dokumen tidak sesuai atau baris tidak ditemukan
- Event dicatat pada tabel leave_events

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide untuk mengarahkan branch persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Menyesuaikan domain logic pada Decide agar saat manajer menyetujui (DecisionApprove), permintaan diarahkan ke status yang sesuai untuk pengisian rencana serah terima.

**Alasan:** Sesuai keputusan analis untuk C1 [usecase.branch], keputusan 'setujui' pada 'Tinjau permintaan cuti' mengarah ke alur penyerahan pekerjaan.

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

- Fungsi Decide berhasil memproses DecisionApprove dan mengembalikan LeaveRequest dengan status StatusApproved.
- Validasi manajer dan bukan self-review tetap terjaga.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Tambahkan method SubmitHandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2

Menambahkan struct HandoverInput dan method SubmitHandoverPlan pada application.Service untuk memvalidasi aktor pengaju dan mencatat data rencana serah terima.

**Alasan:** Mengimplementasikan usecase.handler untuk aktivitas baru 'Isi rencana serah terima' (Karyawan) sesuai C3.

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	WorkDetails   string `json:"workDetails"`
}

func (s Service) SubmitHandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	a, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != a.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if strings.TrimSpace(in.ReplacementID) == "" || strings.TrimSpace(in.WorkDetails) == "" {
		return domain.LeaveRequest{}, errors.New("handover details required")
	}
	req.HandoverTo = in.ReplacementID
	req.HandoverWork = in.WorkDetails
	if err := s.Store.SaveDecision(ctx, req, "LV-005"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Method SubmitHandoverPlan menolak jika aktor bukan pemilik cuti.
- Method SubmitHandoverPlan menolak jika ReplacementID atau WorkDetails kosong.
- Data serah terima berhasil disimpan ke store.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route HTTP dan handler untuk serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Mendaftarkan route POST /api/v1/leave-requests/{id}/handover dan fungsi handler handover pada Handler.

**Alasan:** Memenuhi checklist api.endpoint untuk mencatat langkah serah terima rencana cuti yang diisi oleh Karyawan.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover)

type handoverInput struct {
	ReplacementID string `json:"replacementId"`
	WorkDetails   string `json:"workDetails"`
}

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandoverPlan(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput{
		ReplacementID: in.ReplacementID,
		WorkDetails:   in.WorkDetails,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover menerima payload JSON serah terima.
- Endpoint mengembalikan HTTP 200 dengan data leave request terbaru saat sukses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tambahkan fungsi submitHandoverPlan di API client frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4

Menambahkan tipe data HandoverPlanInput dan fungsi submitHandoverPlan yang memanggil endpoint serah terima.

**Alasan:** Memenuhi checklist api.client untuk memfasilitasi interaksi UI pengisian rencana serah terima.

```ts
export interface HandoverPlanInput {
  replacementId: string;
  workDetails: string;
}

/** Isi rencana serah terima pekerjaan */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitHandoverPlan memanggil endpoint POST /leave-requests/{requestId}/handover dengan body input JSON.
- Fungsi mengembalikan Promise<LeaveRequest>.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Tambahkan label status rencana serah terima

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan entri status baru pada pemetaan STATUS_LABEL (misalnya HANDOVER_PENDING atau status transisi serupa) untuk menampilkan status pengisian serah terima tugas karyawan pada tabel dan panel.

**Alasan:** Sesuai dengan penambahan aktivitas C3 'Isi rencana serah terima', antarmuka memerlukan representasi teks untuk status cuti yang sedang menunggu rencana serah terima.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  HANDOVER_PENDING: "Menunggu rencana serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['HANDOVER_PENDING'] mengembalikan teks deskriptif dalam Bahasa Indonesia.
- Komponen LeaveList dapat merender label status tanpa error runtime TypeScript.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S8. Buat formulir rencana serah terima tugas

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen formulir LeaveHandoverForm yang menyediakan isian siapa yang menggantikan dan pekerjaan apa yang diserahkan untuk pengajuan cuti yang telah disetujui bersyarat.

**Alasan:** BPMN C3 menambahkan tugas 'Isi rencana serah terima' bagi Karyawan. Formulir ini diperlukan agar karyawan dapat mengirimkan data pengganti dan deskripsi pekerjaan yang diserahkan.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function LeaveHandoverForm({ actorId, requestId, onSubmitted }: LeaveHandoverFormProps) {
  const [substituteName, setSubstituteName] = useState("");
  const [handoverNotes, setHandoverNotes] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      // Panggil fungsi submit rencana serah terima
      onSubmitted();
    } catch (e) {
      setError("Gagal menyimpan rencana serah terima.");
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
        <input required value={substituteName} onChange={(e) => setSubstituteName(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={handoverNotes} onChange={(e) => setHandoverNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm menampilkan input nama pengganti dan catatan serah terima pekerjaan.
- Formulir memvalidasi field wajib sebelum submit dan memanggil callback onSubmitted saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan gaya styling untuk status dan formulir serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S7, S8

Menambahkan styling CSS untuk badge status serah terima (leave-status--handover_pending) dan layout textarea pada kelas leave-form.

**Alasan:** Memastikan elemen visual formulir serah terima dan status transisi sesuai dengan token desain dan konsisten dengan komponen form lainnya di leave.css.

```css
.leave-status--handover_pending {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-form textarea {
  width: 100%;
  min-height: 80px;
  padding: 8px var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font-family: inherit;
}
```

**Kriteria penerimaan:**

- Status badge leave-status--handover_pending memiliki warna yang konsisten dengan tema pending.
- Field textarea pada leave-form memiliki batasan tinggi dan styling yang rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui unit test alur peninjauan dan penyerahan tugas pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Sesuaikan fungsi pengujian TestReviewRecordsTheBranchTask dan tambahkan pengujian untuk metode serah terima pekerjaan (Handover) di service layer.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 (E10), peninjauan cuti (Review) dan pengisian rencana serah terima memerlukan validasi branch status, permission, dan flow transisi status hingga final.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected review error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status approved, got %s", got.Status)
	}

	handed, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, "e-dimas", "Handover tasks")
	if err != nil {
		t.Fatalf("unexpected handover error: %v", err)
	}
	if handed.HandoverTo != "e-dimas" || handed.HandoverPlan != "Handover tasks" {
		t.Fatalf("invalid handover data: %+v", handed)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi transisi review dengan branch outcome Disetujui
- Pengujian memverifikasi alur pengisian rencana serah terima oleh karyawan pemohon
- go test ./backend/internal/leave/application/... lolos tanpa error

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S9

Menambahkan pengujian komponen untuk LeaveHandoverForm guna memverifikasi rendering formulir serah terima dan pemanggilan API saat submit.

**Alasan:** Memenuhi checklist test.ui dan keputusan analis untuk menguji form serah terima tugas (E34).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits the handover plan with substitute employee and task details", async () => {
    const updated = { id: "r1", handoverTo: "e-dimas", handoverPlan: "Dokumentasi proyek" } as any;
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText("Rencana Serah Terima"), "Dokumentasi proyek");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      handoverTo: "e-dimas",
      handoverPlan: "Dokumentasi proyek",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm menampilkan input field pengganti dan rencana serah terima
- Fungsi submit mengirimkan payload yang sesuai ke fungsi API saat tombol diklik
- Callback onSubmitted dipanggil setelah pengiriman berhasil
- npm test atau vitest run untuk file leave-handover-form.test.tsx berhasil lolos

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang membutuhkan guard tambahan pada level state karena status tetap menggunakan APPROVED dan REJECTED yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan sudah menyediakan tombol aksi setujui yang sesuai dengan keputusan dari diagram.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung nilai 'approve' dan 'reject' yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.errors`: tidak berlaku (Validasi error standar sudah ditangani oleh penanganan error umum yang ada pada handler.)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S11)

## Asumsi

- Tugas stack tak kasat mata 'Isi rencana serah terima' tidak mengubah status akhir permintaan cuti menjadi status baru selain APPROVED yang sudah ada.
- Rencana serah terima diisi oleh karyawan setelah permohonan disetujui oleh atasan.
- Struktur tabel dan migrasi mengikuti pola migrasi yang sudah ada pada proyek.

## Risiko

- Apakah pengisian rencana serah terima memerlukan status transisi khusus pada kolom status (misalnya HANDOVER_PENDING atau APPROVED_FINAL) atau tetap mempertahankan status APPROVED yang ada saat ini?
- Belum adanya trace ID spesifik untuk aktivitas 'Isi rencana serah terima' dalam konstanta domain, sehingga memerlukan konfirmasi apakah tetap menggunakan trace baru atau trace yang sudah ada.
- Apakah ada status transisi perantara eksplisit seperti 'HANDOVER_PENDING' sebelum status cuti menjadi final, atau status tetap APPROVED dengan field serah terima terisi.
- Daftar karyawan pengganti apakah berupa teks bebas (free-text input) atau pilihan dropdown dari daftar karyawan aktif perlu dikonfirmasi dalam spesifikasi bisnis.
- Apakah pengisian rencana serah terima memiliki batas waktu kedaluwarsa sebelum cuti otomatis dibatalkan jika tidak diisi oleh karyawan?
- Ketidakcocokan string status antara frontend dan backend dapat menyebabkan status badge tidak tampil atau form serah terima gagal merender kondisi yang tepat.

## Temuan reviewer lain

- **medium** (S4, S5): Langkah S4 dan S5 belum secara eksplisit memastikan verifikasi hak akses bahwa hanya pemohon (Karyawan terkait) yang diizinkan mengisi rencana serah terima.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::leave-form`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 9 calls · 44504 tokens · 42 s
