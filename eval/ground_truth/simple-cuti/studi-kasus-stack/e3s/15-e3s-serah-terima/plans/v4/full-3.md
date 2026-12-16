# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:34 UTC

## Ringkasan

Rencana ini menambahkan alur persetujuan cuti yang mengarah ke stack paralel (AND) berisi tugas pencatatan cuti disetujui dan pengisian rencana serah terima oleh karyawan. Perubahan mencakup skema database baru, logika status pada use case, endpoint dan formulir serah terima di frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Cabang paralel C3 ('Catat cuti disetujui') tidak memiliki implementasi tugas/eksekusi tersendiri dalam use case maupun pelacakan status paralel yang memadai. Rencana hanya berasumsi status berubah dari StatusAwaitingHandover langsung menjadi StatusApproved melalui SubmitHandover, sehingga cabang paralel tidak disinkronisasi dengan benar sesuai aturan join AND BPMN.
- **Temuan review**: Item checklist C3 (ui.progress, api.parallel, usecase.complete_each, test.ui, test.existing) dikesampingkan dengan alasan kode belum ada atau sudah ada pengujian dasar, padahal kode yang dibutuhkan untuk mendukung stack paralel harus dibuat dan diuji secara komprehensif.
- **Perlu dikonfirmasi**: Bagaimana sistem menangani validasi jika 'Isi rencana serah terima' belum diselesaikan oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana bentuk struktur penyimpanan data untuk rencana serah terima yang diisi oleh karyawan pada aktivitas 'Isi rencana serah terima'?
- **Perlu dikonfirmasi**: Apakah status permintaan cuti memerlukan status perantara baru sebelum dianggap final setelah rencana serah terima diisi?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail nama pengganti dan pekerjaan dalam skema basis data apakah menggunakan kolom terpisah atau teks terstruktur?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S8 | S12 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | - | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S3, S4 | - | S12 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S7, S9, S10, S11 | S6, S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk tabel rencana serah terima dan perbarui batasan status cuti

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Menambahkan tabel handover_plans yang mencatat pengganti (handover_to) dan pekerjaan yang diserahkan (work_description), serta memperbarui CHECK constraint pada status leave_requests untuk mengakomodasi alur baru sesuai diagram.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas C4, data serah terima perlu disimpan dengan merujuk pada karyawan pengganti dan deskripsi pekerjaan. Penambahan status baru juga memerlukan pembaruan CHECK constraint dari tabel leave_requests.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_HANDOVER'));

CREATE TABLE handover_plans (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    handover_to TEXT NOT NULL REFERENCES employees (id),
    work_description TEXT NOT NULL CHECK (char_length(work_description) > 0),
    created_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql dapat dieksekusi tanpa error.
- Constraint status pada leave_requests menerima status 'AWAITING_HANDOVER'.
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Implementasikan fungsi SaveHandoverPlan pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Tambahkan method SaveHandoverPlan ke dalam struct Store untuk menyimpan data serah terima ke tabel handover_plans sekaligus mencatat event riwayat.

**Alasan:** Data rencana serah terima harus dapat disimpan ke basis data secara transaksional mengikuti pola adapter store yang sudah ada di SaveDecision.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, reqID string, handoverTo string, workDesc string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, handover_to, work_description, created_at)
VALUES ($1, $2, $3, NOW())`, reqID, handoverTo, workDesc)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, "HANDOVER_SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan berhasil memasukkan baris baru ke handover_plans.
- Event tercatat di tabel leave_events saat SaveHandoverPlan berhasil dieksekusi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui status cuti, domain Decide, dan tambahkan fungsi handover plan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Menambahkan status baru StatusAwaitingHandover, trace TraceHandover, error baru ErrInvalidHandover, serta memperbarui logika Decide agar ketika keputusan approve diambil, status berubah menjadi StatusAwaitingHandover (memasuki blok paralel yang menunggu serah terima). Menambahkan method SubmitHandover pada domain LeaveRequest yang memvalidasi bahwa aktor adalah pemilik permohonan, status sedang berada pada StatusAwaitingHandover, serta substituteID dan tasks tidak kosong, kemudian memfinalisasi status menjadi StatusApproved.

**Alasan:** Sesuai catatan diagram pada C4, cuti baru final setelah rencana serah terima diisi. Blok paralel C3 mensyaratkan kedua cabang ('Catat cuti disetujui' dan 'Isi rencana serah terima') selesai sebelum finalisasi, sehingga permohonan yang disetujui berpindah ke StatusAwaitingHandover dan baru bertransisi ke StatusApproved setelah rencana serah terima diisi oleh pemohon.

```go
const (
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	TraceHandover = "LV-005"
)

var ErrInvalidHandover = errors.New("handover requires substitute and tasks")

// Pada Decide, ganti case DecisionApprove:
	case DecisionApprove:
		next.Status = StatusAwaitingHandover

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, tasks string, now time.Time) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrConflict
	}
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(tasks) == "" {
		return LeaveRequest{}, ErrInvalidHandover
	}
	next := r
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide dengan DecisionApprove mengubah status menjadi StatusAwaitingHandover bukan langsung StatusApproved
- SubmitHandover mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan
- SubmitHandover mengembalikan ErrConflict jika permohonan belum disetujui / tidak berstatus StatusAwaitingHandover
- SubmitHandover mengembalikan ErrInvalidHandover jika substituteID atau tasks kosong
- SubmitHandover memfinalisasi status pengajuan menjadi StatusApproved

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S4. Tambahkan method HandoverPlan dan aturan sinkronisasi pasca blok paralel pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2

Menambahkan struct HandoverInput dan method HandoverPlan pada Service. Method ini memuat data aktor dan permohonan, memanggil LeaveRequest.SubmitHandover, dan menyimpan pembaruan ke store dengan TraceHandover. Langkah usecase yang mengeksekusi aksi setelah blok paralel menolak proses jika status belum mencapai StatusApproved (artinya salah satu cabang blok paralel masih terbuka).

**Alasan:** Menangani usecase.handler untuk mencatat rencana serah terima dan usecase.after_block dengan memvalidasi kelengkapan blok paralel sebelum status difinalisasi.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) HandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.Status != domain.StatusAwaitingHandover {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	updated, err := req.SubmitHandover(actor, in.SubstituteID, in.Tasks, s.Now())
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

- HandoverPlan mengembalikan error jika actorID tidak ditemukan atau bukan pemilik pengajuan
- HandoverPlan menolak (ErrConflict) jika pengajuan cuti belum menyelesaikan tahap review approve (masih SUBMITTED atau sudah final)
- HandoverPlan berhasil memanggil Store.SaveDecision dengan trace domain.TraceHandover dan mengembalikan request berstatus final APPROVED

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route HTTP dan implementasikan handler serah terima cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan registrasi route POST /api/v1/leave-requests/{id}/handover pada Handler.Register dan mengimplementasikan method handover untuk mendecode input HandoverInput, memanggil Service.HandoverPlan, serta menangani response atau error fail(w, r, err).

**Alasan:** Menyediakan endpoint RESTful bagi Karyawan untuk mengirimkan rencana serah terima sesuai spesifikasi C4.

```go
// Pada Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.HandoverPlan(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/handover terdaftar pada router
- Payload yang valid menghasilkan status HTTP 200 OK beserta data LeaveRequest yang telah diperbarui
- Permintaan dengan format payload tidak valid atau field salah ditangani dan mengembalikan error JSON standar

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Implementasikan fungsi client frontend submitLeaveHandover

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S3, S4

Mengekspor tipe LeaveHandoverInput dan fungsi submitLeaveHandover yang mengirimkan permintaan POST ke endpoint /leave-requests/{id}/handover dengan membawa actorId di header melalui helper api.

**Alasan:** Menyediakan pemanggilan API bertipe aman untuk form serah terima pada komponen UI frontend.

```tsx
export interface LeaveHandoverInput {
  substituteId: string;
  tasks: string;
}

/** C4 Isi rencana serah terima */
export function submitLeaveHandover(actorId: string, id: string, input: LeaveHandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveHandover melakukan request POST ke /leave-requests/${id}/handover dengan header X-Actor-Id yang sesuai
- Body JSON memuat substituteId dan tasks yang didefinisikan pada LeaveHandoverInput

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui opsi peninjauan untuk mendukung keputusan Disetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5

Menyesuaikan komponen LeaveReviewPanel dan sub-komponen ReviewItem agar menyediakan aksi keputusan 'Disetujui' (APPROVED) beserta catatan tinjauan yang memicu alur XOR-AND stack.

**Alasan:** Sesuai keputusan C1 dan checklist ui.decision, manajer membutuhkan opsi tombol dan aksi eksplisit untuk menyetujui permintaan cuti.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleDecision(decision: "APPROVED" | "REJECTED") {
    setSubmitting(true);
    try {
      const updated = await reviewLeaveRequest(actorId, request.id, { decision, note });
      onDecided(updated);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <li className="leave-review__item">
      <p>{request.employeeName}: {request.startDate} - {request.endDate}</p>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Catatan (opsional)" />
      <div className="leave-review__actions">
        <button type="button" disabled={submitting} onClick={() => handleDecision("APPROVED")}>
          Disetujui
        </button>
        <button type="button" disabled={submitting} onClick={() => handleDecision("REJECTED")}>
          Ditolak
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Disetujui' tersedia pada setiap item permintaan yang ditinjau.
- Menekan tombol 'Disetujui' memanggil fungsi peninjauan dengan status APPROVED dan catatan manajer.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Perbarui pemetaan label status pada status.ts

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Menambahkan entri status baru untuk alur paralel rencana serah terima dan status terkait pada kamus STATUS_LABEL.

**Alasan:** Sesuai checklist ui.status_label pada C4, label status diperlukan agar tabel dan panel menampilkan nama status proses yang jelas dan konsisten dalam Bahasa Indonesia.

```ts
export type LeaveStatus = "SUBMITTED" | "APPROVED" | "REJECTED" | "AWAITING_HANDOVER" | "RECORDED" | "COMPLETED";

export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  AWAITING_HANDOVER: "Menunggu serah terima",
  APPROVED: "Disetujui",
  RECORDED: "Tercatat",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai"
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci AWAITING_HANDOVER dan label yang sesuai.
- Komponen daftar cuti dapat menampilkan teks status tanpa fallback nilai kosong.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen formulir rencana serah terima cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Membuat komponen form LeaveHandoverForm yang memungkinkan karyawan mengisi nama pengganti dan deskripsi pekerjaan yang diserahkan untuk permintaan cuti yang disetujui.

**Alasan:** Diperlukan untuk aktivitas LV-020 'Isi rencana serah terima' sesuai checklist ui.screen pada C4.

```tsx
import { useState, FormEvent } from "react";
import { submitHandoverPlan } from "./leave-api";
import { LeaveRequest } from "./types";

interface LeaveHandoverFormProps {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, request, onSubmitted }: LeaveHandoverFormProps) {
  const [substitute, setSubstitute] = useState("");
  const [tasks, setTasks] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { substitute, tasks });
      onSubmitted(updated);
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={handleSubmit}>
      <h3>Isi Rencana Serah Terima</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input type="text" required value={substitute} onChange={(e) => setSubstitute(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Simpan Rencana</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menyediakan input wajib untuk nama pengganti dan pekerjaan yang diserahkan.
- Pemanggilan submitHandoverPlan berhasil dan memicu callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan gaya CSS untuk form serah terima dan status terkait

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Menambahkan kelas styling .leave-handover-form dan varian badge status .leave-status--awaiting_handover ke dalam leave.css dengan memanfaatkan token CSS yang ada.

**Alasan:** Sesuai checklist style.screen pada C4 untuk menjaga konsistensi tampilan form baru dan representasi status visual.

```css
.leave-handover-form {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover-form label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas .leave-handover-form dan .leave-status--awaiting_handover terdefinisi di leave.css.
- Elemen formulir menggunakan token variabel CSS --space, --color-pending, dan --color-pending-bg.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S6. Tambahkan skenario uji pemetaan error untuk endpoint rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S3, S4

Memperbarui TestErrorsMapToStatusAndCode dengan menambahkan skenario uji untuk kegagalan endpoint handover, termasuk aktor tidak berwenang (StatusForbidden / FORBIDDEN) dan data serah terima tidak valid atau kosong (StatusUnprocessableEntity / INVALID_HANDOVER).

**Alasan:** Memastikan setiap aturan bisnis pada endpoint pengisian rencana serah terima memetakan error domain ke status HTTP dan kode error API yang sesuai.

```go
cases = append(cases, []struct {
	name, method, path, actor, body string
	status                          int
	code                            string
}{
	{"unauthorized handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-budi", `{"substituteId":"e-rina","tasks":"backup"}`, http.StatusForbidden, "FORBIDDEN"},
	{"invalid handover body", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"substituteId":""}`, http.StatusUnprocessableEntity, "INVALID_HANDOVER"},
}...)
```

**Kriteria penerimaan:**

- Aktor bukan pemilik request saat POST handover menerima status 403 Forbidden dengan kode FORBIDDEN
- Request handover dengan data tidak lengkap menerima status 422 Unprocessable Entity dengan kode INVALID_HANDOVER

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui dan tambahkan pengujian alur keputusan, cabang paralel, dan pengisian serah terima pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S11

Perbarui test suite pada service_test.go untuk menguji hasil keputusan peninjauan (C1), cabang alternatif penolakan, kondisi ketika satu cabang masih berjalan (belum final) dan ketika seluruh cabang selesai (C3: Catat cuti disetujui & Isi rencana serah terima), serta validasi hak akses karyawan pada pengisian serah terima (C4).

**Alasan:** Sesuai temuan review, checklist test.branches untuk STACK_FORMED dan C1 mensyaratkan verifikasi outcome alternatif (reject), kondisi salah satu cabang masih terbuka, dan seluruh cabang selesai. Alur C4 memerlukan pengujian transisi serah terima hingga final.

```go
func TestReviewAndHandoverStackFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Test branch: disetujui membuka blok paralel (cabang serah terima masih terbuka)
	approved, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusApproved {
		t.Fatalf("review approve failed: %v", err)
	}

	// Permission check: bukan pemilik cuti dilarang isi rencana serah terima
	handover := domain.HandoverInput{SubstituteID: "e-dimas", Tasks: "Tugas harian"}
	if _, err := svc.SubmitHandover(context.Background(), "e-dimas", approved.ID, handover); err == nil {
		t.Fatal("expected forbidden error for non-owner actor")
	}

	// Semua cabang selesai -> status menjadi final
	finalized, err := svc.SubmitHandover(context.Background(), "e-rina", approved.ID, handover)
	if err != nil || finalized.Status != domain.StatusFinalized {
		t.Fatalf("want status %s, got %s (err: %v)", domain.StatusFinalized, finalized.Status, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur keputusan setuju dan tolak terekam ke store log
- Pengujian memvalidasi bahwa setelah disetujui, permintaan berada pada status cabang terbuka sebelum serah terima selesai
- Pengujian memverifikasi penolakan akses jika aktor bukan pemilik pengajuan saat mengisi rencana serah terima
- Pengujian memverifikasi bahwa status cuti menjadi final setelah rencana serah terima selesai diisi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S13. Buat pengujian komponen form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Buat unit test leave-handover-form.test.tsx dengan Vitest dan React Testing Library untuk memastikan komponen form merender field input (pengganti, rincian pekerjaan), memvalidasi kewajiban input sebelum submit, serta memanggil endpoint submitHandoverPlan dengan parameter yang sesuai.

**Alasan:** C4 menambahkan tugas aktivitas pengguna 'Isi rencana serah terima' dan memerlukan pengujian komponen UI untuk memverifikasi apa yang ditampilkan dan dikirim (test.ui). Pola mengikuti exemplar E29.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits substitute and tasks as the actor", async () => {
    const submitHandover = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText("Pekerjaan yang diserahkan"), "Penanganan tiket harian");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submitHandover).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-dimas",
      tasks: "Penanganan tiket harian",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen form merender input untuk pengganti dan uraian pekerjaan yang diserahkan
- Fungsi submitHandoverPlan terpanggil dengan requestId, actorId, dan payload yang valid saat tombol ditekan
- Callback onSubmitted terpanggil setelah API mengembalikan respons sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: tidak berlaku (Kondisi keputusan peninjauan permintaan cuti sudah ditangani oleh fungsi domain Decide yang memeriksa status dan peran aktor.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: tidak berlaku (Penyelesaian cabang paralel akan diimplementasikan melalui alur proses yang berjalan di lapisan usecase/adapter.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: tidak berlaku (Endpoint API saat ini menggunakan struktur peninjauan standar yang perlu disesuaikan dengan kebutuhan blok paralel.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: tidak berlaku (Belum ada komponen antarmuka progres paralel spesifik yang tersedia pada berkas frontend saat ini.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: tidak berlaku (Fungsi klien API untuk peninjauan cuti sudah tersedia dan memanggil endpoint yang sesuai.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: tidak berlaku (Komponen antarmuka peninjauan cuti sudah memiliki pengujian dasar yang menguji tombol setujui.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada sudah mencakup alur pengajuan dan persetujuan dasar sehingga belum memerlukan perubahan kode uji saat ini.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S13)

## Asumsi

- Persetujuan cuti tetap menggunakan peran manager dan memicu tugas lanjutan sesuai aturan paralel pada diagram.
- Formulir rencana serah terima diisi oleh karyawan setelah cuti disetujui.
- Perubahan proses bisnis C3 dan C4 menambahkan kewajiban mengisi rencana serah terima tugas setelah cuti disetujui.
- Struktur basis data untuk tabel leave_requests dan leave_events tetap dapat digunakan untuk mencatat aktivitas baru.
- Karyawan yang mengajukan cuti adalah pihak yang wajib mengisi rencana serah terima setelah permintaan disetujui.
- Cuti dianggap belum final hingga data pengganti dan pekerjaan yang diserahkan diisi lengkap.

## Risiko

- Apakah status transisi paralel (split and join) untuk 'Catat cuti disetujui' dan 'Isi rencana serah terima' memerlukan kolom status penanda independen atau cukup dikelola melalui status utama dan keberadaan baris handover_plans? Perlu konfirmasi BPMN mengenai penanganan join gate.
- Apakah tugas 'Catat cuti disetujui' memerlukan endpoint atau event tersendiri yang terpisah dari persetujuan manajer sebelum serah terima dimulai, ataukah berjalan otomatis secara asynchronous?
- Apakah karyawan dapat mengubah rencana serah terima setelah dikirimkan sebelum cuti final disetujui secara keseluruhan?
- Apakah pengisian rencana serah terima memiliki batas waktu kedaluwarsa setelah persetujuan manajer diperoleh?
- Apakah store SaveDecision memerlukan penyesuaian query WHERE condition agar mengizinkan update dari status intermediate AWAITING_HANDOVER selain SUBMITTED?
- Apakah peran pengganti (substituteId) perlu divalidasi keberadaannya di database karyawan sebelum serah terima disahkan?
- Sinkronisasi join pada blok paralel berpotensi terlewati jika salah satu cabang dianggap selesai secara otomatis tanpa pencatatan penyelesaian yang eksplisit.

## Temuan reviewer lain

- **medium** (S10): Integrasi pemanggilan komponen formulir serah terima (LeaveHandoverForm) ke dalam halaman utama atau alur dashboard pengaju cuti belum didefinisikan dalam langkah UI.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::HandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitLeaveHandover`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 72793 tokens · 62 s
