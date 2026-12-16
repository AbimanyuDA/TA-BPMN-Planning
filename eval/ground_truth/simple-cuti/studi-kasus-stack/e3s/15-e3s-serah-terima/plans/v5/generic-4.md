# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:20 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima tugas (handover) oleh karyawan setelah permintaan cuti disetujui atasan, sesuai perubahan BPMN. Perubahan mencakup migrasi database untuk kolom handover dan status baru, penambahan use case dan endpoint REST untuk submit handover, integrasi form handover pada antarmuka frontend, serta penambahan unit test backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada BPMN terdapat catatan eksplisit: 'Cuti baru final setelah rencana ini diisi' dan join paralel [R2] menunggu kedua cabang ('Catat cuti disetujui' dan 'Isi rencana serah terima') selesai sebelum menuju 'Lihat keputusan cuti'. Namun, rencana ini hanya menetapkan status 'HANDOVER_SUBMITTED' tanpa memastikan bagaimana status akhir 'APPROVED' (final) dicapai setelah serah terima selesai, atau bagaimana status cuti yang sebenarnya difinalisasi saat kedua cabang selesai.
- **Perlu dikonfirmasi**: Apakah rekan kerja yang ditunjuk sebagai pengganti perlu memberikan konfirmasi/persetujuan atas serah terima tersebut sebelum cuti dinyatakan final?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom handover dan perbarui check constraint status cuti

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Membuat migrasi 000003_handover_plan.up.sql untuk menambahkan kolom handover_replacement_id (referensi ke tabel employees) dan handover_tasks (teks) ke tabel leave_requests. Migrasi ini juga memperbarui CHECK constraint status pada leave_requests untuk mengizinkan status baru 'HANDOVER_SUBMITTED' (atau status terkait serah terima) di samping 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Alasan:** Sesuai keputusan C3 db.schema dan kebutuhan tugas baru 'Isi rencana serah terima', cuti baru berstatus final setelah rencana serah terima diisi. Perubahan ini memerlukan kolom penyimpanan data serah terima dan pembaruan constraint validitas status di database.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'HANDOVER_SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom handover_replacement_id dan handover_tasks terpasang di leave_requests dengan foreign key ke employees.
- Constraint status menerima nilai baru tanpa mematahkan status lama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom handover dan pembaruan check constraint status cuti

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Membuat migrasi rollback 000003_handover_plan.down.sql untuk mengembalikan constraint status ke ('SUBMITTED', 'APPROVED', 'REJECTED') dan menghapus kolom handover_replacement_id serta handover_tasks dari leave_requests.

**Alasan:** Setiap skrip migrasi up memerlukan pasangan down yang simetris sesuai pola migrasi pada backend/migrations.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_replacement_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa galat saat rollback migrasi.
- Skema leave_requests kembali ke struktur sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambah method SaveHandover dan sesuaikan query pembacaan pada store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error pada struct Store. Method ini menjalankan transaksi pgx untuk memperbarui leave_requests (handover_replacement_id, handover_tasks, dan status baru jika rencana serah terima telah dilengkapi) dengan memvalidasi id dan status pengajuan, serta mencatat event serah terima pada leave_events menggunakan helper event(...). Memperbarui juga query select/scan pada store.go agar membaca kolom handover_replacement_id dan handover_tasks.

**Alasan:** Implementasi penyimpanan data serah terima dan transisi status di adapter postgres sesuai checklist db.schema dan alur tugas 'Isi rencana serah terima'.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_replacement_id = $2, handover_tasks = $3, status = $4
WHERE id::text = $1 AND (status = 'SUBMITTED' OR status = 'APPROVED')`,
			req.ID, req.HandoverReplacementID, req.HandoverTasks, req.Status)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandover menyimpan handover_replacement_id, handover_tasks, dan status ke dalam tabel leave_requests.
- Mencatat row ke leave_events dengan trace dan status terkini.
- Mengembalikan domain.ErrConflict jika baris tidak ditemukan atau status tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambah status, trace, error, dan method domain untuk rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta StatusHandoverSubmitted ('HANDOVER_SUBMITTED') dan TraceHandover ('LV-005' atau trace serah terima) ke tipe Status. Menambahkan error domain ErrHandoverTasksRequired, ErrHandoverReplacementRequired, ErrNotOwner, serta properti HandoverReplacementID dan HandoverTasks pada struct LeaveRequest. Menambahkan method/fungsi domain SubmitHandoverPlan yang memeriksa bahwa pengaju adalah pemilik permintaan (req.EmployeeID == actor.ID), status permintaan berada pada SUBMITTED atau APPROVED (sesuai alur paralel setelah persetujuan atasan), serta replacement ID dan rincian pekerjaan terisi tidak kosong.

**Alasan:** Diagram proses menambahkan user task 'Isi rencana serah terima' (C3) setelah split persetujuan. Sesuai migrasi 000003_handover_plan.up.sql, status 'HANDOVER_SUBMITTED' dimasukkan ke dalam CHECK constraint tabel dan Store.SaveHandover. Entitas LeaveRequest dan domain logic perlu mengizinkan transisi ini.

```go
const (
	StatusHandoverSubmitted Status = "HANDOVER_SUBMITTED"
	TraceHandover           = "LV-005"
)

var (
	ErrHandoverTasksRequired       = errors.New("handover tasks are required")
	ErrHandoverReplacementRequired = errors.New("handover replacement is required")
	ErrNotOwner                    = errors.New("only the requester can submit handover plan")
)

func (r LeaveRequest) SubmitHandover(actor Employee, replacementID, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrNotOwner
	}
	if r.Status != StatusSubmitted && r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	tasks = strings.TrimSpace(tasks)
	replacementID = strings.TrimSpace(replacementID)
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverTasksRequired
	}
	if replacementID == "" {
		return LeaveRequest{}, ErrHandoverReplacementRequired
	}
	next := r
	next.HandoverReplacementID = replacementID
	next.HandoverTasks = tasks
	next.Status = StatusHandoverSubmitted
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki kolom HandoverReplacementID dan HandoverTasks
- Pemanggilan SubmitHandover oleh karyawan selain pemilik mengembalikan ErrNotOwner
- Pemanggilan SubmitHandover dengan tasks atau replacementID kosong mengembalikan error validasi
- Status berubah menjadi StatusHandoverSubmitted saat validasi sukses

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan implementasikan use case SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error pada interface Store di package application. Menambahkan struct HandoverInput (ReplacementID, Tasks). Menambahkan method SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) pada struct Service yang memvalidasi keberadaan actor, memuat request dari Store, memvalidasi karyawan pengganti melalui Store.Employee(ctx, in.ReplacementID), memanggil domain SubmitHandover, dan menyimpannya melalui Store.SaveHandover.

**Alasan:** Sesuai keputusan arsitektur C3, service layer memvalidasi aturan bisnis terkait rencana serah terima dan menghubungkannya dengan Store.SaveHandover yang disediakan oleh layer DB.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if _, err := s.Store.Employee(ctx, in.ReplacementID); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.ReplacementID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandover(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Interface Store di package application memiliki method SaveHandover
- Service.SubmitHandover menolak jika replacement employee tidak ditemukan
- Service.SubmitHandover memanggil Store.SaveHandover dengan trace serah terima

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan rute 'POST /api/v1/leave-requests/{id}/handover' pada method Register Handler. Membuat method handler handover(w http.ResponseWriter, r *http.Request) yang mendecode body JSON ke application.HandoverInput, memanggil Service.SubmitHandover dengan actor header dan parameter path id, menangani mapping error ke HTTP status code yang sesuai (400 untuk validasi, 403 untuk ErrNotOwner, 404 untuk not found, 409 untuk conflict), dan mengembalikan HTTP 200 dengan data request yang diperbarui.

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka pengguna untuk mengirimkan data rencana serah terima sesuai spesifikasi C3 checklist api.endpoint dan api.errors.

```go
// In Register:
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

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

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar pada mux
- Request tanpa body valid mengembalikan HTTP 400 Bad Request
- Request dari karyawan yang bukan pemilik permohonan mengembalikan HTTP 403 Forbidden
- Pengisian rencana serah terima yang berhasil mengembalikan HTTP 200 dengan data terbaru

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambah tipe HandoverInput dan fungsi submitHandoverPlan di API client frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Mendefinisikan interface HandoverInput dengan properti replacementId (string) dan tasks (string). Menambahkan field handoverReplacementId dan handoverTasks (opsional string) pada tipe LeaveRequest. Menambahkan fungsi helper submitHandoverPlan(actorId: string, requestId: string, input: HandoverInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/{requestId}/handover melalui fungsi utilitas api<LeaveRequest>.

**Alasan:** Memenuhi checklist api.client agar komponen antarmuka pengguna (UI) dapat memanggil endpoint pengisian rencana serah terima.

```ts
export interface HandoverInput {
  replacementId: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe HandoverInput dan fungsi submitHandoverPlan diekspor dari frontend/lib/api.ts
- submitHandoverPlan melakukan request HTTP POST ke /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id yang sesuai
- submitHandoverPlan mengembalikan promise LeaveRequest dengan struktur data yang valid

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan label status HANDOVER_SUBMITTED pada kamus STATUS_LABEL

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan entri status 'HANDOVER_SUBMITTED' ke objek STATUS_LABEL di frontend/features/leave/status.ts dengan label 'Rencana Serah Terima Terkirim'. Hal ini memastikan komponen LeaveList dan tampilan lainnya menampilkan status ini dengan benar.

**Alasan:** Perubahan BPMN C3 memperkenalkan status transisi serah terima tugas (HANDOVER_SUBMITTED). Kamus STATUS_LABEL di frontend perlu mengenali status ini sesuai kontrak API.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  HANDOVER_SUBMITTED: "Rencana Serah Terima Terkirim",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL["HANDOVER_SUBMITTED"] mengembalikan 'Rencana Serah Terima Terkirim'
- Komponen LeaveList merender teks label yang benar saat status bernilai HANDOVER_SUBMITTED

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat komponen LeaveHandoverForm untuk pengisian rencana serah terima tugas

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen form React LeaveHandoverForm di frontend/features/leave/leave-handover-form.tsx. Komponen ini menerima props: actorId, requestId, employees, dan onSubmitted. Form menyaring daftar employees agar aktor sendiri tidak muncul sebagai pilihan pengganti. Saat form disubmit, form memvalidasi bahwa pengganti dan pekerjaan tidak kosong, lalu memanggil fungsi submitHandoverPlan dari @/lib/api dan meneruskan hasilnya ke callback onSubmitted.

**Alasan:** Sesuai user task baru C3 'Isi rencana serah terima' (Karyawan), aktor pemohon harus mengisi rekan pengganti dan pekerjaan yang diserahterimakan.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, APIError, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, requestId, employees, onSubmitted }: LeaveHandoverFormProps) {
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const eligible = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!replacementId || tasks.trim() === "") {
      setError("Pengganti dan rincian pekerjaan wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const updated = await submitHandoverPlan(actorId, requestId, { replacementId, tasks: tasks.trim() });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-handover" onSubmit={handleSubmit} aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima</h2>
      <label>
        Rekan Pengganti
        <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)} required>
          <option value="">Pilih pengganti...</option>
          {eligible.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} required maxLength={1000} />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <div className="leave-handover__actions">
        <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Rencana"}</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Aktor sendiri tidak muncul di daftar pilihan rekan pengganti
- Menampilkan pesan error jika pengganti atau deskripsi pekerjaan kosong
- Memanggil API submitHandoverPlan dengan parameter yang tepat saat disubmit
- Memanggil onSubmitted ketika penyimpanan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Integrasikan LeaveHandoverForm ke dalam LeaveWorkspace untuk pengajuan yang membutuhkan serah terima

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memodifikasi frontend/features/leave/leave-workspace.tsx untuk mengimpor LeaveHandoverForm. Mencari pengajuan cuti milik aktor pemohon (r.employeeId === actorId) yang telah disetujui atasan namun belum memiliki rencana serah terima (atau berstatus SUBMITTED/APPROVED tanpa data handover). Jika ditemukan, komponen LeaveHandoverForm ditampilkan di workspace agar karyawan dapat langsung mengisi rencana serah terima, dan memanggil reload() pada callback onSubmitted.

**Alasan:** Menjawab temuan review bahwa LeaveHandoverForm belum terpasang di layar utama pengajuan cuti. Sesuai alur BPMN, setelah cuti disetujui, karyawan pemohon harus mengisi rencana serah terima sebelum alur selesai.

```tsx
// Import komponen serah terima
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam LeaveWorkspace:
const pendingHandover = requests.find(
  (r) => r.employeeId === actorId && (r.status === "APPROVED" || r.status === "SUBMITTED") && !r.handoverTasks
);

// Di dalam return JSX (kolom/area workspace karyawan):
{pendingHandover && (
  <LeaveHandoverForm
    actorId={actorId}
    requestId={pendingHandover.id}
    employees={employees}
    onSubmitted={reload}
  />
)}
```

**Kriteria penerimaan:**

- LeaveHandoverForm ditampilkan ketika ada permintaan cuti milik aktor saat ini yang belum dilengkapi rencana serah terima
- Setelah form berhasil disubmit, daftar permintaan memuat ulang data terbaru via reload()

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Tambahkan aturan styling CSS untuk form rencana serah terima dan status badge

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10

Menambahkan styling CSS pada frontend/features/leave/leave.css untuk kelas .leave-handover, .leave-handover__actions, serta varian status badge .leave-status--handover_submitted menggunakan CSS tokens yang ada (--space, --color-pending, --color-pending-bg).

**Alasan:** Konsistensi visual tampilan form rencana serah terima dan status badge dengan komponen form dan status lain di aplikasi.

```css
.leave-handover {
  display: grid;
  gap: var(--space);
  margin-bottom: 24px;
}

.leave-handover__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.leave-status--handover_submitted {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Form .leave-handover memiliki layout grid dan spacing yang konsisten dengan .leave-card
- Status badge .leave-status--handover_submitted memiliki warna teks dan latar belakang penanda pending/in-progress

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Implementasikan mock method SaveHandover pada test store in-memory

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S11

Menambahkan method SaveHandover(ctx context.Context, r domain.LeaveRequest, trace string) error ke struct Store di package leavetest. Method ini memperbarui data permintaan cuti di map Saved dan mencatat event ke slice Log jika FailWithConflict bernilai false, atau mengembalikan domain.ErrConflict jika bernilai true, sesuai implementasi SaveDecision.

**Alasan:** Interface Store pada layer application menambahkan kontrak SaveHandover. Test double leavetest.Store harus mengimplementasikan method tersebut agar service_test.go dan handler_test.go dapat melakukan kompilasi dan pengujian.

```go
func (s *Store) SaveHandover(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	if _, ok := s.Saved[r.ID]; !ok {
		return domain.ErrNotFound
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store memenuhi interface application.Store
- SaveHandover menyimpan status dan data handover ke s.Saved serta mencatat trace ke s.Log

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Tambah unit test TestSubmitHandoverPlan untuk alur serah terima tugas pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Menulis fungsi pengujian TestSubmitHandoverPlan pada backend/internal/leave/application/service_test.go. Pengujian memvalidasi: 1) Karyawan pemohon berhasil mengisi rencana serah terima dengan karyawan pengganti yang valid, status berubah menjadi HANDOVER_SUBMITTED dan trace LV-005 tercatat; 2) Percobaan pengisian oleh selain pemohon ditolak dengan ErrNotOwner; 3) Pengganti tidak terdaftar mengembalikan ErrNotFound; 4) Rincian tugas kosong mengembalikan ErrHandoverTasksRequired.

**Alasan:** Memastikan use case SubmitHandover mengamankan validasi aktor pemilik permintaan, kelengkapan form serah terima, serta transisi status dan pencatatan jejak audit (trace LV-005) sesuai spesifikasi BPMN.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Hanya pemilik yang boleh mengisi
	_, err := svc.SubmitHandover(context.Background(), "e-dimas", created.ID, HandoverInput{
		ReplacementID: "e-dimas",
		Tasks:         "Pekerjaan sprint review",
	})
	if !errors.Is(err, domain.ErrNotOwner) {
		t.Fatalf("want ErrNotOwner, got %v", err)
	}

	// Pengisian berhasil oleh pemilik
	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{
		ReplacementID: "e-dimas",
		Tasks:         "Pekerjaan sprint review",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusHandoverSubmitted || got.HandoverReplacementID != "e-dimas" {
		t.Fatalf("unexpected updated req: %+v", got)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want LV-005 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitHandoverPlan lolos pengujian tanpa error
- Aktor bukan pemilik gagal dengan domain.ErrNotOwner
- Transisi status ke StatusHandoverSubmitted dan trace LV-005 tercatat di store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S11

Menulis pengujian unit komponen React LeaveHandoverForm menggunakan Vitest dan React Testing Library. Menguji: 1) Form merender pilihan karyawan selain aktor yang sedang login; 2) Validasi form saat field kosong menampilkan pesan error tanpa memanggil API; 3) Pemanggilan submitHandoverPlan dengan parameter actorId, requestId, replacementId, dan tasks yang sesuai saat form disubmit; 4) Pemanggilan onSubmitted callback saat API berhasil merespons; 5) Tampilan pesan error saat API mengembalikan error.

**Alasan:** Memenuhi checklist test.ui untuk memverifikasi fungsionalitas komponen form serah terima baru yang dibuat untuk perubahan C3.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("filters out the current actor from replacement options", () => {
    render(<LeaveHandoverForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
  });

  it("submits the handover plan when filled", async () => {
    const user = userEvent.setup();
    const updated = { id: "r1", status: "HANDOVER_SUBMITTED" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();

    render(<LeaveHandoverForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={onSubmitted} />);

    await user.selectOptions(screen.getByLabelText("Rekan Pengganti"), "e-dimas");
    await user.type(screen.getByLabelText(/pekerjaan/i), "Backlog sprint 12");
    await user.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Backlog sprint 12" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen mengecualikan user pemohon dari daftar rekan pengganti
- Form memanggil submitHandoverPlan dengan data input yang sesuai
- Callback onSubmitted dipanggil dengan objek leave request hasil pembaruan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Alur pencabangan 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan oleh guard pemeriksaan peran manajer, bukan pengaju sendiri, serta status pengajuan yang masih SUBMITTED pada fungsi Decide (backend/internal/leave/domain/leave_request.go).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol keputusan untuk menyetujui permintaan cuti ('Setujui') sudah tersedia pada komponen peninjauan (LeaveReviewPanel) di frontend/features/leave/leave-review-panel.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan untuk persetujuan (DecisionApprove / 'approve') beserta endpoint '/api/v1/leave-requests/{id}/approve' sudah ada pada backend/internal/leave/adapter/http/handler.go.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk keputusan 'setujui' sudah didukung penuh oleh domain.Decide dan Service.Review yang memproses DecisionApprove dan mengarahkan status ke tahap selanjutnya.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah dicakup secara komprehensif pada service_test.go, handler_test.go, dan leave-review-panel.test.tsx.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan percabangan C1 pada gateway XOR hanya menghubungkan keputusan persetujuan yang sudah ada ke alur paralel (split serah terima) yang penanganan teknisnya ditangani oleh perubahan terkait C2 dan C3.
- Karyawan hanya dapat mengisi rencana serah terima pada pengajuan miliknya sendiri setelah disetujui atasan.
- Rekan pengganti yang dipilih harus merupakan karyawan aktif yang terdaftar di sistem.

## Risiko

- Apakah karyawan pengganti (handover_replacement_id) harus memiliki peran tertentu (misalnya sesama 'employee') atau tidak boleh diri sendiri, perlu dipastikan kembali pada spesifikasi BPMN.
- Apakah pengisian rencana serah terima dilakukan sebelum persetujuan manajer selesai atau dapat dilakukan paralel dengan status khusus (misalnya HANDOVER_SUBMITTED sebelum APPROVED menjadi final) perlu konfirmasi konsistensi di tingkat usecase dan BPMN.
- Pada diagram BPMN terdapat percabangan paralel antara 'Catat cuti disetujui' dan 'Isi rencana serah terima'. Diperlukan kepastian apakah status akhir permohonan setelah rencana serah terima diisi tetap 'HANDOVER_SUBMITTED' atau otomatis menjadi 'APPROVED' jika persetujuan atasan telah tercatat.
- Kapan LeaveHandoverForm ditampilkan di workspace (apakah berupa modal, card terpisah, atau terintegrasi di baris daftar cuti) perlu diselaraskan dengan tata letak leave-workspace.tsx tanpa mengganggu tampilan bagi peran manajer.
- Jika penggabungan status antara persetujuan manajer dan pengisian serah terima tidak dimodelkan dengan jelas, permintaan cuti dapat menggantung pada status serah terima tanpa pernah menjadi berstatus disetujui secara final.

## Temuan reviewer lain

- **medium** (S4, S10): Langkah S4 menyebutkan status permintaan dapat berada pada SUBMITTED atau APPROVED untuk mengisi serah terima, padahal diagram BPMN menegaskan pengisian rencana serah terima hanya terjadi setelah keputusan persetujuan ('Disetujui') dari atasan pada gateway split R1. Memperbolehkan status SUBMITTED memungkinkan karyawan mengisi serah terima sebelum ada persetujuan atasan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::StatusHandoverSubmitted`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-handover`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store.SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 82339 tokens · 113 s
