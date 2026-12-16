# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:18 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh karyawan setelah permintaan cuti disetujui atasan. Saat disetujui, status berubah menjadi AWAITING_HANDOVER, kemudian karyawan mengisi rekan pengganti dan pekerjaan yang diserahkan melalui formulir baru untuk memfinalkan status menjadi APPROVED.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah nama pengganti harus dipilih dari daftar karyawan aktif (referensi foreign key ke tabel employees) atau berupa teks bebas?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | - |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk serah terima dan status cuti baru

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Perbarui CHECK constraint status pada tabel `leave_requests` untuk mengizinkan status baru yang mendukung alur serah terima ('AWAITING_HANDOVER' atau status transisi terkait jika persetujuan membutuhkan serah terima sebelum final). Tambahkan kolom untuk serah terima pekerjaan pada tabel `leave_requests`, yaitu `handover_to` (TEXT REFERENCES employees(id)) dan `handover_tasks` (TEXT). Alternatifnya buat tabel/kolom yang menampung informasi serah terima sesuai catatan proses.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas baru C3 (Isi rencana serah terima), rencana serah terima wajib mencatat siapa yang menggantikan dan tugas yang diserahkan sebelum cuti berstatus final.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql dapat dijalankan dengan sukses di atas migrasi 000002.
- Kolom handover_to dan handover_tasks tersedia pada tabel leave_requests.
- Status 'AWAITING_HANDOVER' valid dan dapat disimpan pada leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk serah terima dan status cuti

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Sediakan skrip rollback untuk menghapus kolom handover_to dan handover_tasks serta mengembalikan CHECK constraint status pada `leave_requests` ke nilai awal.

**Alasan:** Setiap migrasi up harus memiliki padanan down.sql untuk mendukung rollback skema basis data.

```sql
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_tasks;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS handover_to;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error setelah migrasi up diterapkan.
- Kolom handover_to dan handover_tasks terhapus dari tabel leave_requests.
- Constraint status kembali ke SUBMITTED, APPROVED, REJECTED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Tambahkan method penyimpanan rencana serah terima pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Implementasikan method `SaveHandoverPlan(ctx context.Context, id string, handoverTo string, tasks string, trace string) error` pada postgres Store. Fungsi ini mengeksekusi UPDATE pada `leave_requests` untuk mengisi `handover_to`, `handover_tasks`, serta memperbarui status menjadi 'APPROVED' jika rencana serah terima sudah diisi, serta mencatat entri audit event ke `leave_events`.

**Alasan:** Mendukung proses penyimpanan langkah 'Isi rencana serah terima' (C3) ke dalam basis data postgres di dalam transaksi yang sama dengan pencatatan audit log.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id string, handoverTo string, tasks string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_to = $2, handover_tasks = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			id, handoverTo, tasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, handoverTo, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan memperbarui baris leave_requests dengan handover_to dan handover_tasks.
- Memverifikasi status sebelumnya berada pada kondisi menunggu serah terima dan menolak jika status tidak sesuai dengan ErrConflict.
- Mencatat rekaman event ke tabel leave_events dalam satu transaksi DB.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status cuti, model serah terima, dan validasi transisi rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta status StatusAwaitingHandover = "AWAITING_HANDOVER" dan TraceHandover = "LV-005" (atau trace identifier serah terima). Perbarui konstanta Status dan struct LeaveRequest dengan kolom HandoverTo dan HandoverTasks. Perbarui fungsi domain Decide agar saat keputusan adalah DecisionApprove, status berubah menjadi StatusAwaitingHandover (karena cuti baru final menjadi APPROVED setelah pengisian serah terima). Tambahkan fungsi domain SubmitHandover(req LeaveRequest, actor Employee, handoverTo string, tasks string) (LeaveRequest, error) yang memastikan status pengajuan adalah AWAITING_HANDOVER, aktor adalah pemohon cuti (actor.ID == req.EmployeeID), handoverTo dan tasks tidak kosong, serta mengubah status menjadi StatusApproved.

**Alasan:** Sesuai alur BPMN, jika disetujui atasan, alur masuk ke split serah terima; catatan proses menyatakan cuti baru final setelah rencana serah terima diisi oleh karyawan. Status perantara AWAITING_HANDOVER dibutuhkan sebelum menjadi APPROVED.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"
)

const TraceHandover = "LV-005"

var (
	ErrHandoverRequired = errors.New("handover substitute and tasks are required")
)

func (req LeaveRequest) ApplyHandover(actor Employee, handoverTo, tasks string) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrNotPending
	}
	handoverTo = strings.TrimSpace(handoverTo)
	tasks = strings.TrimSpace(tasks)
	if handoverTo == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := req
	next.HandoverTo = handoverTo
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field HandoverTo dan HandoverTasks
- Decide dengan DecisionApprove mengubah status cuti menjadi StatusAwaitingHandover
- ApplyHandover mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan
- ApplyHandover mengembalikan ErrNotPending jika status saat ini bukan StatusAwaitingHandover
- ApplyHandover mengembalikan ErrHandoverRequired jika pengganti atau rincian pekerjaan kosong

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Tambahkan method SubmitHandover pada Service dan perbarui interface Store

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface application.Store dengan menambahkan method `SaveHandoverPlan(ctx context.Context, id string, handoverTo string, tasks string, trace string) error`. Buat struct HandoverInput yang memuat HandoverTo dan Tasks. Implementasikan method `Service.SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` yang memvalidasi aktor, membaca permintaan dari store, menjalankan fungsi transisi domain ApplyHandover, dan menyimpannya melalui Store.SaveHandoverPlan.

**Alasan:** Service mengoordinasikan eksekusi use case 'Isi rencana serah terima' (C3) sebelum status final APPROVED dicatat dan memanggil persistence layer.

```go
type HandoverInput struct {
	HandoverTo string `json:"handoverTo"`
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
	next, err := req.ApplyHandover(actor, in.HandoverTo, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandoverPlan(ctx, requestID, next.HandoverTo, next.HandoverTasks, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return next, nil
}
```

**Kriteria penerimaan:**

- Interface Store mencakup method SaveHandoverPlan
- Service.SubmitHandover memanggil Store.SaveHandoverPlan saat validasi domain terpenuhi
- Service.SubmitHandover mengembalikan LeaveRequest dengan status APPROVED dan data handover terisi

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan route `POST /api/v1/leave-requests/{id}/handover` pada `Handler.Register` dan buat method `submitHandover(w http.ResponseWriter, r *http.Request)`. Handler membaca payload JSON berupa `application.HandoverInput`, memanggil `h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)`, menangani error domain yang dipetakan pada fungsi fail (ErrHandoverRequired menjadi 400 Bad Request, ErrConflict menjadi 409 Conflict, ErrForbidden menjadi 403 Forbidden), dan merespons dengan JSON 200 OK jika berhasil.

**Alasan:** Menyediakan endpoint HTTP untuk karyawan menyelesaikan aktivitas pengisian rencana serah terima.

```go
// pada Register():
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover)

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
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

- Mux menerima request POST /api/v1/leave-requests/{id}/handover
- Request dengan body valid mengembalikan HTTP 200 dan data LeaveRequest terbaru
- Error validasi atau authorization mengembalikan kode status HTTP yang sesuai (400, 403, 409)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambahkan tipe HandoverPlanInput dan fungsi submitHandoverPlan pada client API frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Definisikan type `HandoverPlanInput` dengan field `handoverTo: string` dan `tasks: string`. Buat fungsi export `submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest>` yang memanggil method POST ke path `/leave-requests/${requestId}/handover` menggunakan helper `api<LeaveRequest>`.

**Alasan:** Memfasilitasi pemanggilan endpoint serah terima dari layar antarmuka pengguna.

```typescript
export interface HandoverPlanInput {
  handoverTo: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  requestId: string,
  input: HandoverPlanInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Interface HandoverPlanInput diekspor di frontend/lib/api.ts
- submitHandoverPlan memanggil endpoint POST /leave-requests/${requestId}/handover dengan payload yang sesuai
- Mengembalikan data LeaveRequest hasil decode promise API

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui STATUS_LABEL untuk mendukung status AWAITING_HANDOVER

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL dengan menambahkan pemetaan status baru 'AWAITING_HANDOVER' menjadi label deskriptif 'Menunggu Serah Terima'. Hal ini memastikan tampilan tabel dan komponen status dapat menampilkan badge status permintaan yang telah disetujui atasan namun masih menunggu pengisian rencana serah terima.

**Alasan:** Sesuai BPMN dan perubahan C3, setelah permohonan disetujui, alur memasuki tugas 'Isi rencana serah terima' dengan status permohonan AWAITING_HANDOVER sebelum final menjadi APPROVED.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Menunggu Serah Terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_HANDOVER'] menghasilkan nilai 'Menunggu Serah Terima'
- TypeScript mengonfirmasi tipe Record<LeaveStatus, string> cocok dengan union LeaveStatus yang memuat AWAITING_HANDOVER

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat komponen LeaveHandoverForm untuk pengisian rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir React `LeaveHandoverForm` yang menerima props `actorId: string`, `request: LeaveRequest`, `employees: Employee[]`, dan `onSubmitted: (updated: LeaveRequest) => void`. Form menyediakan dropdown pilihan rekan kerja pengganti (`handoverTo`, menyaring diri aktor sendiri) serta textarea uraian pekerjaan yang diserahkan (`tasks`). Menjalankan validasi input di sisi klien dan memanggil `submitHandoverPlan` saat disubmit.

**Alasan:** Diperlukan untuk task user baru 'Isi rencana serah terima' (Karyawan) di mana karyawan mencantumkan siapa penggantinya dan pekerjaan apa yang diserahkan.

```tsx
import { useState, type FormEvent } from "react";
import { APIError, submitHandoverPlan, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, request, employees, onSubmitted }: LeaveHandoverFormProps) {
  const [handoverTo, setHandoverTo] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!handoverTo || !tasks.trim()) {
      setError("Pengganti dan daftar pekerjaan serah terima wajib diisi.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, {
        handoverTo,
        tasks: tasks.trim(),
      });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={handleSubmit}>
      <h3>Rencana Serah Terima Cuti</h3>
      <p className="leave-muted">Permintaan telah disetujui. Lengkapi serah terima untuk finalisasi cuti.</p>
      <label>
        Pengganti
        <select value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)} required>
          <option value="">Pilih rekan kerja...</option>
          {candidates.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea rows={3} required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Rencana Serah Terima"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender opsi karyawan selain actorId
- Form tidak mengirimkan request ke API jika pengganti atau rincian pekerjaan kosong
- Memanggil API submitHandoverPlan dan menjalankan callback onSubmitted saat berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Integrasikan LeaveHandoverForm ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Modifikasi komponen `LeaveWorkspace` untuk menyaring permintaan cuti milik aktor aktif (`actorId === r.employeeId`) yang berstatus `AWAITING_HANDOVER`. Jika ada permintaan berstatus tersebut, render komponen `LeaveHandoverForm` dengan melewatkan data permintaan cuti, daftar karyawan, dan callback mutasi pembaruan state requests.

**Alasan:** Menjawab issue review sebelumnya di mana pemohon cuti tidak memiliki cara di antarmuka untuk mengisi formulir rencana serah terima ketika status permohonan telah disetujui dan menunggu serah terima.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam komponen LeaveWorkspace:
  const pendingHandover = requests.find(
    (r) => r.employeeId === actorId && r.status === "AWAITING_HANDOVER"
  );

  function handleHandoverSubmitted(updated: LeaveRequest) {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  }

// Pada blok JSX kolom kerja karyawan (sebelum atau di atas LeaveRequestForm):
  {pendingHandover && (
    <LeaveHandoverForm
      actorId={actorId}
      request={pendingHandover}
      employees={employees}
      onSubmitted={handleHandoverSubmitted}
    />
  )}
```

**Kriteria penerimaan:**

- Saat ada permohonan berstatus AWAITING_HANDOVER milik user aktif, LeaveHandoverForm ditampilkan di layar
- Setelah serah terima berhasil disubmit, daftar request di-update dan form serah terima tertutup secara otomatis

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Tambahkan gaya visual untuk badge status serah terima dan formulir serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10

Tambahkan styling untuk variasi badge `.leave-status--awaiting_handover` menggunakan variabel warna token `--color-pending` dan `--color-pending-bg`. Tambahkan tata letak grid dan spacing untuk `.leave-handover-form` serta penataan teks pendukungnya.

**Alasan:** Mendukung penyajian badge status 'Menunggu Serah Terima' pada tabel daftar cuti serta layout responsif untuk form serah terima.

```css
.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 24px;
}

.leave-handover-form select,
.leave-handover-form textarea {
  width: 100%;
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Elemen dengan kelas .leave-status--awaiting_handover memiliki latar kuning/oranye pending dan warna teks yang kontras sesuai variabel tokens
- Form serah terima memiliki margin dan spacing vertikal yang rapi di dalam kolom workspace

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Implementasikan method SaveHandoverPlan pada test double leavetest.Store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S11

Perbarui mock in-memory Store pada leavetest/store.go agar mengimplementasikan interface application.Store yang baru ditambahkan. Tambahkan method `SaveHandoverPlan(ctx context.Context, id string, handoverTo string, tasks string, trace string) error`. Di dalamnya periksa apakah `FailWithConflict` bernilai true (kembalikan `domain.ErrConflict`), periksa keberadaan ID di map `s.Saved`, verifikasi bahwa status request saat ini adalah `domain.StatusAwaitingHandover` (jika bukan, kembalikan `domain.ErrConflict`), lalu perbarui field `HandoverTo`, `HandoverTasks`, dan ubah `Status` menjadi `domain.StatusApproved`, serta catat event ke `s.Log`.

**Alasan:** Service interface Store memerlukan `SaveHandoverPlan`. Agar pengujian unit pada service_test dan handler_test yang menggunakan leavetest.Store dapat menguji alur pengisian rencana serah terima tanpa Postgres nyata, test double leavetest.Store harus mengimplementasikan method tersebut.

```go
func (s *Store) SaveHandoverPlan(_ context.Context, id, handoverTo, tasks, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if r.Status != domain.StatusAwaitingHandover {
		return domain.ErrConflict
	}
	r.HandoverTo = handoverTo
	r.HandoverTasks = tasks
	r.Status = domain.StatusApproved
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan interface application.Store secara lengkap termasuk SaveHandoverPlan
- SaveHandoverPlan mengubah status permohonan di map Saved menjadi StatusApproved dan mencatat trace serah terima di slice Log
- SaveHandoverPlan mengembalikan ErrConflict jika FailWithConflict diaktifkan atau status permohonan bukan StatusAwaitingHandover

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S13. Tambahkan unit test alur SubmitHandover pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan unit test `TestSubmitHandoverPlan(t *testing.T)` pada `backend/internal/leave/application/service_test.go`. Uji skenario sukses di mana pemohon cuti ('e-rina') mengisi rencana serah terima pada pengajuan yang berstatus AWAITING_HANDOVER, memastikan status akhir menjadi APPROVED dan trace event `LV-005` tercatat. Uji skenario otorisasi di mana orang lain ('e-dimas') mencoba mengisi serah terima dan ditolak dengan `domain.ErrForbidden`. Uji skenario penolakan validasi jika `handoverTo` atau `tasks` kosong (`domain.ErrHandoverRequired`), serta skenario penolakan jika permohonan belum berada pada status AWAITING_HANDOVER (`domain.ErrNotPending`).

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.flow, service test harus memverifikasi transisi serah terima tugas, otorisasi pemilik permohonan, dan validasi kondisi status permohonan.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	ctx := context.Background()
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(ctx, "e-rina", input)
	// Atasan menyetujui, berpindah ke AWAITING_HANDOVER
	decided, err := svc.Review(ctx, "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || decided.Status != domain.StatusAwaitingHandover {
		t.Fatalf("review: want AWAITING_HANDOVER, got %v (%s)", err, decided.Status)
	}

	// Percobaan oleh aktor bukan pemohon ditolak
	_, err = svc.SubmitHandover(ctx, "e-dimas", created.ID, HandoverInput{HandoverTo: "e-dimas", Tasks: "Tugas harian"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pengisian berhasil oleh pemohon
	got, err := svc.SubmitHandover(ctx, "e-rina", created.ID, HandoverInput{HandoverTo: "e-dimas", Tasks: "Tugas harian"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.HandoverTo != "e-dimas" || got.HandoverTasks != "Tugas harian" {
		t.Fatalf("unexpected result: %+v", got)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want trace %s, got %+v", domain.TraceHandover, store.Log)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` berjalan sukses tanpa error
- Pemilik permohonan cuti dapat menyelesaikan pengisian serah terima dan status cuti berubah menjadi StatusApproved
- Aktor bukan pemilik permohonan menghasilkan domain.ErrForbidden
- Input pengganti atau tugas yang kosong menghasilkan domain.ErrHandoverRequired

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Tambahkan integration test endpoint serah terima pada handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan test function `TestHandoverEndpoint(t *testing.T)` pada `backend/internal/leave/adapter/http/handler_test.go`. Uji panggilan HTTP `POST /api/v1/leave-requests/{id}/handover` dengan header `X-Actor-Id: e-rina` setelah permohonan disetujui atasan. Verifikasi status respon 200 OK dan body respon data memuat status `APPROVED`, `handoverTo`, dan `handoverTasks`. Tambahkan pula pengujian error mapping: aktor lain mengembalikan 403 Forbidden, payload JSON tanpa field wajib mengembalikan 400 Bad Request, dan panggilan kedua saat cuti sudah berstatus APPROVED mengembalikan 409 Conflict.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.flow, handler_test harus menguji endpoint HTTP handover baru, verifikasi mapping error HTTP status code, serta pemenuhan kontrak API.

```go
func TestHandoverEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Pengganti dan tugas wajib diisi
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"handoverTo":"","tasks":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("blank handover: want 400, got %d", code)
	}

	// Bukan pemohon ditolak
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"handoverTo":"e-dimas","tasks":"Serah terima tiket"}`)
	if code != http.StatusForbidden {
		t.Fatalf("other actor: want 403, got %d", code)
	}

	// Pemohon berhasil mengisi rencana serah terima
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"handoverTo":"e-dimas","tasks":"Serah terima tiket"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover success: want 200 APPROVED, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Panggilan POST ke /api/v1/leave-requests/{id}/handover oleh pemohon berhasil dan mengembalikan HTTP 200 dengan status cuti APPROVED
- Panggilan dengan payload kosong mengembalikan HTTP 400
- Panggilan oleh selain pemohon cuti mengembalikan HTTP 403

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S11

Buat file test `frontend/features/leave/leave-handover-form.test.tsx` untuk menguji komponen `LeaveHandoverForm`. Test harus mencakup: 1) rendering elemen pilihan rekan kerja pengganti (kecuali aktor pemohon) dan textarea tugas; 2) validasi input sisi klien jika form disubmit tanpa memilih pengganti atau tanpa mengisi pekerjaan serah terima, memastikan alert error ditampilkan dan API tidak dipanggil; 3) pemanggilan fungsi `submitHandoverPlan` dengan argumen yang benar saat form diisi secara valid serta callback `onSubmitted` dipanggil dengan respon hasil perbaruan.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.ui, komponen form baru untuk pengisian serah terima wajib memiliki component test yang menguji tampilan, validasi klien, dan integrasi dengan API call.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const sampleRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover substitute and tasks", async () => {
    const user = userEvent.setup();
    const updated = { ...sampleRequest, status: "APPROVED" as const, handoverTo: "e-dimas", handoverTasks: "Monitoring server" };
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();

    render(<LeaveHandoverForm actorId="e-rina" request={sampleRequest} employees={employees} onSubmitted={onSubmitted} />);

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Monitoring server");
    await user.click(screen.getByRole("button", { name: /kirim|simpan|serah/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", { handoverTo: "e-dimas", tasks: "Monitoring server" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Test suite vitest pada leave-handover-form.test.tsx lulus tanpa kegagalan
- Form menampilkan opsi pengganti dari daftar karyawan selain aktor sendiri
- Submit yang sukses memanggil submitHandoverPlan dan meneruskan permohonan yang diperbarui ke onSubmitted

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Alur transisi dan guard untuk keputusan persetujuan ('setujui') sudah diimplementasikan di domain/usecase yang memeriksa status SUBMITTED dan peran manajer tanpa perlu penambahan guard state baru untuk C1.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti sudah tersedia di komponen LeaveReviewPanel ('Setujui') dan sudah memanggil endpoint persetujuan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (DecisionApprove / 'approve') sudah ada dan diizinkan pada handler serta domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk keputusan 'setujui' (DecisionApprove) sudah diimplementasikan dalam fungsi Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup dalam rangkaian pengujian yang ada (misal TestReviewRecordsTheBranchTask dan pengujian LeaveReviewPanel).)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12, S13, S14)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S15)

## Asumsi

- Cabang persetujuan menuju stack task/split serah terima menggunakan aksi persetujuan yang sudah ada di baseline, sedangkan perubahan alur paralel/serah terima ditangani pada change terkait (C2/C3).
- Setelah atasan menyetujui, cuti masuk ke status antara (misalnya AWAITING_HANDOVER) dan baru beralih menjadi APPROVED/final setelah pengisian rencana serah terima selesai.

## Risiko

- Apakah status setelah persetujuan atasan langsung berubah menjadi AWAITING_HANDOVER hingga serah terima diisi oleh karyawan, ataukah persetujuan dan serah terima dapat dilakukan tanpa urutan serial ketat di tingkat status DB? Perlu konfirmasi BPMN mengenai penamaan status transisi.
- Apakah karyawan pengganti (handover_to) harus diverifikasi bahwa ia aktif dan bukan karyawan pemohon itu sendiri sebelum rencana serah terima disimpan?
- Apakah rencana serah terima dapat direvisi atau dibatalkan setelah diserahkan oleh karyawan jika terjadi kekeliruan tugas?
- Apakah atasan memerlukan tampilan khusus untuk melihat detail rencana serah terima yang telah diisi karyawan setelah disetujui, ataukah cukup ditampilkan dalam catatan riwayat/tabel?
- Bagaimana jika karyawan memilih rekan pengganti yang juga sedang mengajukan cuti pada rentang tanggal yang bertabrakan? Belum ada aturan validasi bentrok jadwal pengganti di BPMN.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submitHandover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store.SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 83522 tokens · 127 s
