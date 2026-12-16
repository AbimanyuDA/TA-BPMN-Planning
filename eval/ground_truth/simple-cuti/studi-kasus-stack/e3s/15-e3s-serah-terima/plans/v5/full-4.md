# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:10 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan paralel baru setelah persetujuan cuti, di mana persetujuan atasan mencatat status HANDOVER_PENDING dan mewajibkan karyawan mengisi rencana serah terima tugas sebelum pengajuan berstatus APPROVED secara final. Perubahan mencakup migrasi database untuk kolom serah terima, logika usecase dan domain baru, endpoint API serah terima, antarmuka formulir serah terima di frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian rencana serah terima dapat dilakukan bersamaan (paralel) sebelum atasan menyetujui, ataukah harus menunggu persetujuan atasan terlebih dahulu sebelum form serah terima terbuka bagi Karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S13, S14, S15 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10, S11, S12 | S16, S17, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom serah terima dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat migrasi SQL baru untuk memperbarui check constraint status tabel `leave_requests` agar mendukung status peralihan `HANDOVER_PENDING` (status yang menunggu pengisian rencana serah terima sebelum disetujui secara final), serta menambahkan kolom `handover_colleague_id` (FOREIGN KEY ke `employees(id)`) dan `handover_tasks` (TEXT).

**Alasan:** Sesuai perubahan C3 dan C4, saat pengajuan disetujui atasan, alur masuk ke blok paralel di mana karyawan wajib mengisi rencana serah terima dan cuti baru berstatus final setelah rencana diisi. Diperlukan status penampung seperti `HANDOVER_PENDING` pada tabel `leave_requests` serta kolom penyimpanan data serah terima.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_colleague_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_colleague_id dan handover_tasks ditambahkan ke tabel leave_requests.
- Constraint status baru mengizinkan nilai 'HANDOVER_PENDING'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback serah terima pada leave_requests

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat file rollback SQL untuk mengembalikan modifikasi skema yang dilakukan pada migrasi 000003_handover_plan.up.sql dengan menghapus kolom handover_colleague_id dan handover_tasks serta mengembalikan check constraint status seperti semula.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki pasangan down migration sesuai standar project untuk rollback database.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
    DROP COLUMN handover_tasks,
    DROP COLUMN handover_colleague_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui query scan dan tambahkan SaveHandoverPlan pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Perbarui pemetaan SELECT pada adapter PostgreSQL untuk membaca `handover_colleague_id` dan `handover_tasks`. Tambahkan method `SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error` yang memperbarui status menjadi `APPROVED` serta menyimpan rincian serah terima jika status sebelumnya adalah `HANDOVER_PENDING`, sekaligus mencatat event di tabel `leave_events`.

**Alasan:** Mendukung pembacaan data serah terima dan eksekusi transaksi database untuk tugas 'Isi rencana serah terima' (C4) yang menjadi penyelesai blok paralel (C3) sebelum status pengajuan menjadi final APPROVED.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_colleague_id = $3, handover_tasks = $4
WHERE id::text = $1 AND status = 'HANDOVER_PENDING'`,
			req.ID, req.Status, req.HandoverColleagueID, req.HandoverTasks)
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

- Query scan pada Store membaca nilai handover_colleague_id dan handover_tasks dari tabel leave_requests.
- SaveHandoverPlan memperbarui baris leave_requests dengan status HANDOVER_PENDING menjadi APPROVED.
- SaveHandoverPlan mengembalikan domain.ErrConflict jika status saat ini bukan HANDOVER_PENDING.
- Record baru tersimpan di tabel leave_events dalam satu transaksi transaksi database.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status domain, trace LV-005, fungsi Decide, dan guard setelah blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui konstanta status domain dengan menambahkan StatusHandoverPending ("HANDOVER_PENDING") dan trace TraceHandover ("LV-005"). Modifikasi struct LeaveRequest untuk memuat HandoverColleagueID (*string) dan HandoverTasks (string). Sesuaikan fungsi Decide agar saat keputusan adalah DecisionApprove, status LeaveRequest berubah menjadi StatusHandoverPending (bukan StatusApproved) sehingga masuk ke blok paralel serah terima. Implementasikan guard usecase.after_block: fungsi SubmitHandoverPlan menolak transisi dan penyelesaian jika pengajuan belum berstatus StatusHandoverPending (menolak status SUBMITTED atau selain HANDOVER_PENDING), memastikan status final APPROVED hanya tercapai jika rencana serah terima telah diisi secara lengkap setelah persetujuan atasan dicatat.

**Alasan:** Sesuai C3 dan C4, ketika cuti disetujui, alur masuk ke stack paralel XOR-AND. Cabang 'Catat cuti disetujui' mencatat persetujuan namun pengajuan cuti menunggu cabang 'Isi rencana serah terima' (status HANDOVER_PENDING). Pengajuan tidak boleh beralih ke status final APPROVED (join R2) sebelum rencana serah terima diisi oleh karyawan.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusHandoverPending Status = "HANDOVER_PENDING"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

const TraceHandover = "LV-005"

// Pada struct LeaveRequest:
// HandoverColleagueID *string `json:"handoverColleagueId,omitempty"`
// HandoverTasks       string  `json:"handoverTasks"`

// Di dalam Decide:
switch decision {
case DecisionApprove:
	next.Status = StatusHandoverPending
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

- domain.Decide dengan DecisionApprove menghasilkan LeaveRequest berstatus StatusHandoverPending
- domain.Decide dengan DecisionReject tetap menghasilkan LeaveRequest berstatus StatusRejected dan memvalidasi catatan penolakan
- Tersedia konstanta TraceHandover bernilai 'LV-005'
- Struct LeaveRequest memiliki field HandoverColleagueID (*string) dan HandoverTasks (string)

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan error sentinel dan domain logic SubmitHandoverPlan untuk penyelesaian cabang serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Definisikan error sentinel ErrHandoverRequired dan ErrSelfHandover. Implementasikan fungsi domain SubmitHandoverPlan(req LeaveRequest, actor Employee, colleagueID, tasks string) (LeaveRequest, error). Fungsi ini memverifikasi bahwa: (1) aktor adalah pemilik pengajuan cuti (req.EmployeeID == actor.ID, jika tidak return ErrForbidden), (2) status pengajuan saat ini adalah StatusHandoverPending (jika bukan, return ErrNotPending sesuai guard usecase.after_block), (3) rekan pengganti dan uraian pekerjaan tidak kosong (jika kosong return ErrHandoverRequired), dan (4) rekan pengganti bukan karyawan itu sendiri (colleagueID != actor.ID, jika sama return ErrSelfHandover). Setelah valid, fungsi mengembalikan salinan LeaveRequest dengan status StatusApproved, HandoverColleagueID terisi, dan HandoverTasks terisi.

**Alasan:** Memenuhi aturan bisnis aktivitas 'Isi rencana serah terima' (C4) dan memastikan pengajuan hanya beralih ke APPROVED (join paralel R2) ketika rencana serah terima telah diisi dengan rekan kerja yang valid dan bukan diri sendiri.

```go
var (
	ErrHandoverRequired = errors.New("handover tasks and colleague are required")
	ErrSelfHandover     = errors.New("cannot handover to yourself")
)

func SubmitHandoverPlan(req LeaveRequest, actor Employee, colleagueID, tasks string) (LeaveRequest, error) {
	if req.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusHandoverPending {
		return LeaveRequest{}, ErrNotPending
	}
	colleagueID = strings.TrimSpace(colleagueID)
	tasks = strings.TrimSpace(tasks)
	if colleagueID == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	if colleagueID == actor.ID {
		return LeaveRequest{}, ErrSelfHandover
	}
	next := req
	next.HandoverColleagueID = &colleagueID
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- SubmitHandoverPlan mengembalikan ErrForbidden jika actor.ID != req.EmployeeID
- SubmitHandoverPlan mengembalikan ErrNotPending jika req.Status != StatusHandoverPending (guard sebelum blok selesai)
- SubmitHandoverPlan mengembalikan ErrSelfHandover jika colleagueID == actor.ID
- SubmitHandoverPlan mengembalikan ErrHandoverRequired jika colleagueID atau tasks berupa string kosong
- SubmitHandoverPlan mengembalikan LeaveRequest dengan StatusApproved saat data valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S6. Perbarui interface Store dan tambahkan method usecase SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface application.Store dengan menambahkan SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error. Tambahkan tipe input struct HandoverInput { ColleagueID string `json:"colleagueId"`; Tasks string `json:"tasks"` }. Implementasikan method Service.SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) yang mengambil identitas actor, memvalidasi keberadaan colleagueID di Store.Employee, memuat req dari Store.Request, memanggil domain.SubmitHandoverPlan, dan menyimpannya melalui Store.SaveHandoverPlan dengan trace domain.TraceHandover.

**Alasan:** Service bertindak sebagai application usecase handler untuk menyelesaikan cabang serah terima pada stack paralel dan memvalidasi ketersediaan rekan pengganti dalam basis data.

```go
type HandoverInput struct {
	ColleagueID string `json:"colleagueId"`
	Tasks       string `json:"tasks"`
}

// Di Store interface:
// SaveHandoverPlan(ctx context.Context, req domain.LeaveRequest, trace string) error

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if _, err := s.Store.Employee(ctx, in.ColleagueID);
l		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	completed, err := domain.SubmitHandoverPlan(req, actor, in.ColleagueID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandoverPlan(ctx, completed, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return completed, nil
}
```

**Kriteria penerimaan:**

- Store interface memuat signature SaveHandoverPlan
- Service.SubmitHandover menolak rekan pengganti yang tidak ditemukan di Store dengan domain.ErrNotFound
- Service.SubmitHandover memanggil Store.SaveHandoverPlan dengan trace domain.TraceHandover dan mengembalikan LeaveRequest dengan status APPROVED

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/handover dan mapping error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5, S6

Di method Handler.Register, tambahkan rute `POST /api/v1/leave-requests/{id}/handover`. Buat method Handler.handover(w http.ResponseWriter, r *http.Request) yang mendecode HandoverInput dari body JSON, memanggil Service.SubmitHandover dengan actor dari header X-Actor-Id dan request id dari path parameter. Jika terjadi kesalahan, panggil helper fail(w, r, err) yang memetakan error: ErrHandoverRequired dan ErrSelfHandover ke HTTP 422 (Unprocessable Entity), ErrForbidden ke HTTP 403, ErrNotPending / ErrConflict ke HTTP 409, dan ErrNotFound ke HTTP 404. Bila berhasil, kembalikan HTTP 200 dengan payload `{"data": updated}`.

**Alasan:** Menyediakan endpoint HTTP yang aman bagi karyawan untuk menyelesaikan user task 'Isi rencana serah terima' (C4) pada alur paralel (C3).

```go
// Di Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)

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

- Route POST /api/v1/leave-requests/{id}/handover terdaftar pada router HTTP
- Request tanpa actor header atau bukan pemilik pengajuan mengembalikan HTTP 403
- Pengajuan cuti yang belum berstatus HANDOVER_PENDING mengembalikan HTTP 409
- Input tidak valid (rekan kerja diri sendiri atau kosong) mengembalikan HTTP 422
- Pengisian serah terima yang berhasil mengembalikan HTTP 200 beserta data status APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequest dan buat fungsi API client submitHandoverPlan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5, S6

Perbarui type LeaveStatus pada frontend/lib/api.ts untuk menyertakan status 'HANDOVER_PENDING'. Tambahkan field handover_colleague_id?: string | null dan handover_tasks?: string pada interface LeaveRequest. Buat interface HandoverInput { colleagueId: string; tasks: string; }. Buat dan ekspor fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest>` yang memanggil helper `api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify(input) })`.

**Alasan:** Komponen UI frontend memerlukan kontrak type TypeScript dan fungsi API client untuk memanggil endpoint rencana serah terima yang baru dibuat.

```tsx
export type LeaveStatus = "SUBMITTED" | "HANDOVER_PENDING" | "APPROVED" | "REJECTED";

export interface HandoverInput {
  colleagueId: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveStatus mendukung nilai 'HANDOVER_PENDING'
- Interface LeaveRequest memiliki field serah terima
- submitHandoverPlan melakukan POST ke /leave-requests/${id}/handover dengan payload JSON dan header X-Actor-Id

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Integrasikan HandoverPlanForm dan panel tugas serah terima pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7, S8

Modifikasi komponen LeaveWorkspace agar menampilkan bagian tugas serah terima aktif bagi karyawan yang sedang login ketika terdapat pengajuan milik karyawan dengan status 'HANDOVER_PENDING'. Tambahkan section 'Perlu Serah Terima' (atau tampilkan formulir HandoverPlanForm untuk setiap permintaan berstatus HANDOVER_PENDING milik actorId) dan pass props `employees` serta callback `reload` saat serah terima berhasil disubmit. Dengan demikian pengguna dapat melihat progres status dan mengisi rencana serah terima langsung di antarmuka.

**Alasan:** Menjawab temuan review bahwa komponen HandoverPlanForm belum dipasang di antarmuka, serta memenuhi checklist ui.progress untuk memperlihatkan cabang yang masih berjalan (menunggu rencana serah terima).

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// Di dalam LeaveWorkspace:
const pendingHandover = requests.filter(
  (r) => r.status === "HANDOVER_PENDING" && r.employeeId === actorId
);

// Render di dalam grid/workspace karyawan:
{pendingHandover.length > 0 && (
  <section className="leave-card leave-handover-panel" aria-labelledby="leave-handover-title">
    <h2 id="leave-handover-title">Perlu Rencana Serah Terima</h2>
    <ul className="leave-handover-list">
      {pendingHandover.map((req) => (
        <li key={req.id} className="leave-handover-item">
          <p className="leave-muted">
            Cuti tanggal: {formatRange(req.startDate, req.endDate)} ({req.days} hari)
          </p>
          <HandoverPlanForm
            actorId={actorId}
            request={req}
            employees={employees}
            onSubmitted={reload}
          />
        </li>
      ))}
    </ul>
  </section>
)}
```

**Kriteria penerimaan:**

- Ketika terdapat cuti karyawan berstatus HANDOVER_PENDING, panel 'Perlu Rencana Serah Terima' ditampilkan di layar.
- Komponen HandoverPlanForm menerima daftar karyawan dan memperbarui data cuti (reload) setelah formulir diserahkan.
- Jika tidak ada cuti berstatus HANDOVER_PENDING milik actor, panel tidak ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui pemetaan STATUS_LABEL dengan status HANDOVER_PENDING

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui kamus STATUS_LABEL dalam status.ts untuk memetakan status 'HANDOVER_PENDING' ke label 'Menunggu serah terima'. Nilai ini digunakan oleh tabel pengajuan cuti dan komponen panel untuk menampilkan status permintaan cuti yang sedang menunggu pengisian rencana serah terima.

**Alasan:** Sesuai alur BPMN baru dan keputusan analis C4 [ui.status_label], permintaan cuti yang telah disetujui atasan memasuki tahap paralel pengisian rencana serah terima dengan status 'HANDOVER_PENDING' sebelum final disetujui.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  HANDOVER_PENDING: "Menunggu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci HANDOVER_PENDING dengan nilai teks 'Menunggu serah terima'.
- Komponen yang menggunakan STATUS_LABEL menampilkan label yang benar untuk status HANDOVER_PENDING tanpa galat tipe TypeScript.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen HandoverPlanForm untuk pengisian rencana serah terima

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen formulir `HandoverPlanForm` yang menerima props `actorId`, `request`, `employees`, dan callback `onSubmitted`. Komponen menyaring daftar karyawan agar tidak menyertakan actorId (karyawan pemohon), menyediakan input select rekan pengganti dan textarea untuk rincian pekerjaan yang diserahkan. Saat disubmit, komponen memvalidasi bahwa kedua bidang terisi, memanggil helper API `submitHandoverPlan(actorId, request.id, { colleagueId, tasks })`, menangani galat dengan menampilkan pesan error, dan memanggil `onSubmitted(updated)` setelah berhasil.

**Alasan:** Memenuhi aktivitas BPMN baru 'Isi rencana serah terima' (Karyawan, C4) dan checklist ui.screen sesuai keputusan analis.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, APIError, type LeaveRequest, type Employee } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function HandoverPlanForm({ actorId, request, employees, onSubmitted }: HandoverPlanFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const availableColleagues = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!colleagueId || !tasks.trim()) {
      setError("Rekan pengganti dan pekerjaan wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { colleagueId, tasks });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-handover-form" onSubmit={handleSubmit}>
      <h4>Isi rencana serah terima</h4>
      {error && <p className="leave-error">{error}</p>}
      <label htmlFor={`colleague-${request.id}`}>
        Rekan Kerja Pengganti
        <select
          id={`colleague-${request.id}`}
          required
          value={colleagueId}
          onChange={(e) => setColleagueId(e.target.value)}
        >
          <option value="">-- Pilih Rekan --</option>
          {availableColleagues.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label htmlFor={`tasks-${request.id}`}>
        Pekerjaan yang Diserahkan
        <textarea
          id={`tasks-${request.id}`}
          required
          rows={3}
          value={tasks}
          onChange={(e) => setTasks(e.target.value)}
        />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Rencana Serah Terima"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan pengganti tidak menampilkan karyawan yang sedang aktif login (actorId).
- Formulir menolak submit jika rekan pengganti belum dipilih atau deskripsi tugas kosong.
- submitHandoverPlan dipanggil dengan actorId, id permintaan, serta payload colleagueId dan tasks yang benar.
- onSubmitted dipanggil dengan objek permintaan cuti yang diperbarui setelah respons berhasil diterima.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/lib/api.ts:63-65` (baseline)

#### S12. Tambahkan gaya CSS untuk form serah terima dan status tag HANDOVER_PENDING

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11

Tambahkan aturan CSS pada leave.css untuk kelas `.leave-handover-form`, elemen input di dalamnya, pembungkus `.leave-handover-panel`, `.leave-handover-list`, `.leave-handover-item`, serta tag status `.leave-status--handover_pending`. Gunakan variabel warna dan jarak yang telah didefinisikan dalam tokens globals.css (--color-pending, --color-pending-bg, --space, --radius, --color-line).

**Alasan:** Memenuhi checklist style.screen untuk penataan gaya formulir dan status baru serah terima agar konsisten dengan antarmuka yang ada.

```css
.leave-handover-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-handover-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-handover-item {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
}

.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}

.leave-handover-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-status--handover_pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Formulir serah terima dan kontainer item memiliki jarak visual dan border sesuai token tema.
- Elemen dengan kelas .leave-status--handover_pending menampilkan latar --color-pending-bg dan teks --color-pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S13. Perbarui ekspektasi status persetujuan pada TestReviewRecordsTheBranchTask dan uji cabang persetujuan versus penolakan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S9

Perbarui tabel test case pada TestReviewRecordsTheBranchTask agar DecisionApprove menghasilkan status domain.StatusHandoverPending (bukan StatusApproved) dengan trace domain.TraceApprove, sedangkan DecisionReject menghasilkan domain.StatusRejected dengan trace domain.TraceReject. Hal ini memverifikasi bahwa persetujuan mengarahkan pengajuan ke stack paralel serah terima (HANDOVER_PENDING) alih-alih langsung final disetujui.

**Alasan:** Perubahan BPMN C3 membentuk XOR-AND stack di mana persetujuan atasan ('Catat cuti disetujui') berjalan paralel dengan serah terima ('Isi rencana serah terima'), sehingga status permintaan pasca persetujuan adalah StatusHandoverPending.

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

- TestReviewRecordsTheBranchTask lolos pengujian tanpa error.
- DecisionApprove memverifikasi status berubah menjadi HANDOVER_PENDING dan trace tersimpan adalah LV-003.
- DecisionReject memverifikasi status berubah menjadi REJECTED dan trace tersimpan adalah LV-004.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S14. Perbarui ekspektasi respons endpoint approve pada TestSubmitThenApprove

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S9

Ubah ekspektasi status payload pada respons HTTP persetujuan di TestSubmitThenApprove dari 'APPROVED' menjadi 'HANDOVER_PENDING' setelah endpoint POST /api/v1/leave-requests/{id}/approve dipanggil.

**Alasan:** Dengan terbentuknya XOR-AND stack (C3), persetujuan atasan mencatat persetujuan ke log (LV-003) namun mengubah status cuti ke HANDOVER_PENDING sembari menunggu selesainya cabang rencana serah terima.

```go
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "HANDOVER_PENDING" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi status HTTP 200 dan body data.status bernilai HANDOVER_PENDING.
- Event log pada store mencatat tepat 2 trace ('LV-001' pengajuan dan 'LV-003' persetujuan).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Sesuaikan mock hasil persetujuan pada pengujian komponen LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S9

Perbarui unit test pada leave-review-panel.test.tsx ('approves without a note') agar spy approveLeaveRequest mengembalikan LeaveRequest dengan status 'HANDOVER_PENDING' sesuai kontrak baru setelah peninjauan cuti disetujui.

**Alasan:** Setelah perubahan stack paralel (C3), aksi persetujuan menghasilkan status 'HANDOVER_PENDING' sebelum serah terima diselesaikan.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "HANDOVER_PENDING" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian unit komponen LeaveReviewPanel lulus uji tanpa kegagalan assertion.
- Mock mengembalikan status HANDOVER_PENDING dan onDecided terpanggil sesuai interaksi pengguna.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Tambahkan unit test Service.SubmitHandover pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Buat fungsi unit test TestSubmitHandoverPlan untuk menguji eksekusi usecase Service.SubmitHandover. Pengujian harus mencakup: (1) berhasil mengisi serah terima saat status HANDOVER_PENDING dan mengubah status menjadi APPROVED dengan trace LV-005, (2) penolakan jika aktor bukan pemilik pengajuan cuti (ErrForbidden), (3) penolakan jika status bukan HANDOVER_PENDING (ErrNotPending), (4) penolakan jika rekan serah terima adalah diri sendiri (ErrSelfHandover), dan (5) penolakan jika rekan pengganti tidak terdaftar (ErrNotFound).

**Alasan:** Sesuai aturan BPMN C4 dan catatan diagram, karyawan pemilik cuti harus mengisi rencana serah terima dan cuti baru final (APPROVED) setelah rencana ini diisi.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Sukses
	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, application.HandoverInput{
		ColleagueID: "e-dimas",
		Tasks:       "Handle tiket support",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || *got.HandoverColleagueID != "e-dimas" || got.HandoverTasks != "Handle tiket support" {
		t.Fatalf("unexpected result: %+v", got)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want LV-005 event, got %+v", store.Log)
	}

	// Bukan pemilik cuti
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", created.ID, application.HandoverInput{ColleagueID: "e-rina", Tasks: "Tugas"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi transisi status dari HANDOVER_PENDING menjadi APPROVED dengan event trace LV-005.
- Pengujian memverifikasi penolakan akses jika aktor bukan pemilik pengajuan cuti.
- Pengujian memverifikasi penolakan jika rekan pengganti tidak valid atau sama dengan diri sendiri.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Tambahkan pengujian HTTP handler untuk endpoint POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan unit/integration test TestHandoverEndpoint pada handler_test.go untuk menguji endpoint serah terima HTTP. Meliputi: (1) skenario berhasil (HTTP 200) dengan payload rekan dan pekerjaan serah terima serta pengecekan status menjadi APPROVED, (2) skenario penolakan HTTP 409 jika status pengajuan belum disetujui/masih SUBMITTED atau sudah APPROVED, (3) skenario validasi HTTP 422 jika rekan serah terima kosong atau rekan adalah diri sendiri, dan (4) skenario HTTP 403 jika aktor bukan karyawan pemilik cuti.

**Alasan:** Memastikan pemetaan HTTP status dan kode error API untuk endpoint serah terima bekerja sesuai kontrak handler dan domain.

```go
func TestHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// Gagal: belum disetujui (masih SUBMITTED)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"colleagueId":"e-dimas","tasks":"Tugas"}`)
	if code != http.StatusConflict {
		t.Fatalf("want 409 Conflict, got %d", code)
	}

	// Setujui oleh atasan -> HANDOVER_PENDING
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Gagal: handover ke diri sendiri
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"colleagueId":"e-rina","tasks":"Tugas"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 Unprocessable Entity, got %d", code)
	}

	// Sukses
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"colleagueId":"e-dimas","tasks":"Tugas A"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want 200 APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler mengembalikan status 200 OK dan data status APPROVED saat serah terima berhasil dikirim.
- Handler mengembalikan status 409 Conflict jika status permintaan bukan HANDOVER_PENDING.
- Handler mengembalikan status 422 jika input serah terima tidak valid atau ditujukan ke diri sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S18. Buat komponen test untuk HandoverPlanForm

**CREATE** `frontend/features/leave/handover-plan-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Buat file test frontend/features/leave/handover-plan-form.test.tsx untuk memverifikasi fungsionalitas komponen HandoverPlanForm. Pengujian mencakup: (1) opsi dropdown rekan kerja tidak menyertakan diri sendiri (actorId), (2) validasi form jika rekan kerja belum dipilih atau pekerjaan kosong, (3) pemanggilan submitHandoverPlan dengan parameter yang sesuai saat tombol kirim diklik, dan (4) pemanggilan callback onSubmitted setelah submit berhasil.

**Alasan:** Memastikan antarmuka pengisian serah terima mematuhi batasan bahwa karyawan tidak boleh menyerahkan tugas kepada dirinya sendiri dan seluruh isian wajib terisi sebelum dikirim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HandoverPlanForm } from "./handover-plan-form";

const req: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "HANDOVER_PENDING",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("HandoverPlanForm", () => {
  it("excludes the current actor from colleague options", () => {
    render(<HandoverPlanForm actorId="e-rina" request={req} employees={employees} onSubmitted={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
  });

  it("submits the colleague and tasks successfully", async () => {
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...req, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<HandoverPlanForm actorId="e-rina" request={req} employees={employees} onSubmitted={onSubmitted} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByLabelText(/Pekerjaan yang Diserahkan/i), "Support tiket");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Rencana Serah Terima/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { colleagueId: "e-dimas", tasks: "Support tiket" });
    expect(onSubmitted).toHaveBeenCalledWith(expect.objectContaining({ status: "APPROVED" }));
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan rekan kerja tidak menampilkan opsi rekan dengan ID yang sama dengan actorId.
- submitHandoverPlan dipanggil dengan actorId, request ID, colleagueId, dan tasks yang diinput.
- Callback onSubmitted dipanggil dengan objek pengajuan yang telah diperbarui statusnya menjadi APPROVED.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Aturan guard untuk keputusan persetujuan (reviewer harus manajer, tidak boleh meninjau cuti sendiri, dan status harus SUBMITTED/Menunggu) sudah diterapkan di domain.Decide dan tidak memerlukan guard baru untuk percabangan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Pilihan keputusan persetujuan ('Setujui') sudah tersedia pada antarmuka peninjauan LeaveReviewPanel di frontend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (/api/v1/leave-requests/{id}/approve dengan domain.DecisionApprove) sudah diimplementasikan di handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika eksekusi percabangan keputusan 'setujui' sudah ada di domain.Decide dan application.Service.Review; integrasi transisi blok paralel (stack XOR-AND dan penanganan status/aktivitas serah terima) direncanakan dalam tugas terkait C2, C3, dan C4.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk percabangan persetujuan telah tercakup pada unit test handler (handler_test.go), usecase service (service_test.go), dan pengujian panel peninjauan di frontend.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.ui`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S18)

## Asumsi

- Perubahan alur spesifik ke percabangan XOR-AND paralel (transisi status ke serah terima, sinkronisasi join, dan aktivitas serah terima) ditangani pada item perubahan terkait (C2, C3, C4).
- Persetujuan dari atasan mencatat cabang persetujuan sistem secara otomatis, namun permintaan cuti belum final sampai karyawan menyelesaikan tugas 'Isi rencana serah terima'.
- Pengisian rencana serah terima dilakukan oleh Karyawan pemilik pengajuan setelah atasan menyetujui atau saat proses paralel berjalan menuju persetujuan final.
- Data rekan pengganti diambil dari daftar karyawan yang sudah ada melalui endpoint employees yang sudah tersedia.

## Risiko

- Apakah rekan kerja yang ditunjuk sebagai pengganti pada 'Isi rencana serah terima' harus divalidasi tidak boleh diri sendiri atau memiliki peran/divisi tertentu di BPMN?
- Apakah ada batas waktu (timeout/SLA) bagi karyawan untuk mengisi rencana serah terima setelah cuti disetujui atasan sebelum permohonan dibatalkan otomatis?
- Apakah rekan kerja yang ditunjuk sebagai pengganti serah terima memerlukan konfirmasi penerimaan pekerjaan sebelum cuti berstatus final APPROVED?
- Komponen induk seperti LeaveWorkspace atau LeaveList perlu merender HandoverPlanForm ketika status permintaan adalah HANDOVER_PENDING dan milik karyawan yang bersangkutan.
- Apakah ada batasan waktu (deadline/SLA) antara waktu persetujuan cuti oleh atasan dan batas maksimal karyawan harus mengisi rencana serah terima sebelum pengajuan kedaluwarsa?
- Apakah rekan kerja yang ditunjuk sebagai pengganti (handover colleague) harus memberikan konfirmasi penerimaan tugas serah terima di sistem, ataukah pengisian oleh pemohon cuti sudah cukup untuk memfinalisasi persetujuan cuti?
- Jika terdapat pengajuan lama yang statusnya masih aktif saat migrasi, pastikan tidak ada transisi yang tertahan tanpa data serah terima.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::SubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-handover-form`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 120644 tokens · 162 s
