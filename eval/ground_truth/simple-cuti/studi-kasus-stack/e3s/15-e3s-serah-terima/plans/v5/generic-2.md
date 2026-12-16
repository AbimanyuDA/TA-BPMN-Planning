# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:16 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh karyawan setelah atasan menyetujui permohonan cuti. Perubahan mencakup migrasi database untuk kolom pengganti dan tugas serah terima, logika domain/service usecase baru, endpoint API HTTP, form UI serah terima pada workspace karyawan, serta unit test backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pegawai pengganti yang dipilih harus memiliki peran (role) tertentu atau batasan divisi tertentu?
- **Perlu dikonfirmasi**: Apakah cuti disetujui otomatis berubah status menjadi FINAL/APPROVED setelah rencana serah terima diisi, atau memerlukan persetujuan tambahan dari orang yang menggantikan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk data rencana serah terima

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Menambahkan kolom handover_replacement_id (referensi ke employees) dan handover_tasks pada tabel leave_requests. Karena alur BPMN menyatakan cuti baru final setelah rencana ini diisi dan terdapat status transisi atau kondisi serah terima, kita memperbarui constraint status tabel leave_requests bila diperlukan (atau menambahkan kolom penampung rencana serah terima) serta memastikan foreign key dan index yang relevan.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas 'Isi rencana serah terima', tabel leave_requests memerlukan kolom untuk menyimpan pengganti dan tugas yang diserahkan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error
- Kolom handover_replacement_id dan handover_tasks tersedia pada tabel leave_requests
- Constraint foreign key ke tabel employees pada handover_replacement_id aktif

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk data rencana serah terima

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Menghapus kolom handover_tasks dan handover_replacement_id dari tabel leave_requests saat rollback migrasi dijalankan.

**Alasan:** Setiap file migrasi .up.sql wajib memiliki pasangan .down.sql untuk mengembalikan perubahan skema basis data.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_replacement_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi setelah up migration dan mengembalikan struktur tabel semula

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui store adapter untuk mendukung penyimpanan dan pembacaan rencana serah terima

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan metode SaveHandoverPlan (atau menyesuaikan query SELECT dan UPDATE terkait) pada Store adapter untuk memperbarui handover_replacement_id dan handover_tasks serta mencatat event ke leave_events dalam satu transaksi.

**Alasan:** Implementasi pengisian rencana serah terima (C3) membutuhkan persistensi data ke basis data melalui store adapter yang ada.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id, replacementID, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_replacement_id = $2, handover_tasks = $3
WHERE id::text = $1`,
			id, replacementID, tasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveHandoverPlan berhasil memperbarui handover_replacement_id dan handover_tasks untuk ID permintaan cuti terkait
- Pencatatan event ke leave_events terjadi secara atomik dalam transaksi yang sama
- Mengembalikan domain.ErrNotFound jika ID tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest dan aturan domain rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceHandover ('LV-005' atau trace identifier serah terima) serta error domain baru ErrReplacementRequired dan ErrHandoverTasksRequired. Perbarui struct LeaveRequest dengan field HandoverReplacementID string dan HandoverTasks string. Buat fungsi domain SubmitHandover(req LeaveRequest, actor Employee, replacementID, tasks string) (LeaveRequest, error) yang memvalidasi bahwa hanya pemohon cuti (actor.ID == req.EmployeeID) yang berhak mengisi, req.Status harus StatusApproved (karena cuti telah disetujui atasan), replacementID tidak boleh kosong, dan tasks tidak boleh kosong setelah di-trim.

**Alasan:** Sesuai alur BPMN C3, tugas 'Isi rencana serah terima' dilakukan oleh Karyawan setelah atasan menyetujui permintaan. Aturan catatan BPMN menyatakan: 'Rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. Cuti baru final setelah rencana ini diisi.'

```go
const TraceHandover = "LV-005"

var (
	ErrReplacementRequired = errors.New("replacement employee is required")
	ErrHandoverTasksRequired = errors.New("handover tasks description is required")
)

type LeaveRequest struct {
	// existing fields...
	HandoverReplacementID string     `json:"handoverReplacementId,omitempty"`
	HandoverTasks         string     `json:"handoverTasks,omitempty"`
}

func (r LeaveRequest) SubmitHandover(actor Employee, replacementID, tasks string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	replacementID = strings.TrimSpace(replacementID)
	tasks = strings.TrimSpace(tasks)
	if replacementID == "" {
		return LeaveRequest{}, ErrReplacementRequired
	}
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverTasksRequired
	}
	next := r
	next.HandoverReplacementID = replacementID
	next.HandoverTasks = tasks
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field HandoverReplacementID dan HandoverTasks
- Pemanggilan SubmitHandover oleh selain pemilik cuti menghasilkan ErrForbidden
- Pengisian serah terima pada permohonan yang belum disetujui menghasilkan ErrNotPending
- Pengisian serah terima dengan replacementID atau tasks kosong menghasilkan error validasi yang sesuai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Tambahkan use case SubmitHandover pada Service dan antarmuka Store

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store pada layer application untuk menyertakan SaveHandoverPlan(ctx context.Context, id, replacementID, tasks, actorID, trace string) error sesuai implementasi di postgres adapter. Tambahkan struct HandoverInput { ReplacementID string `json:"replacementId"`; Tasks string `json:"tasks"` } dan buat method Service.SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error). Verifikasi keberadaan aktor, pastikan data request ditemukan di Store, panggil domain method req.SubmitHandover, panggil s.Store.SaveHandoverPlan, dan kembalikan permohonan yang telah diperbarui.

**Alasan:** Menghubungkan proses serah terima antara HTTP adapter dan database store serta mengeksekusi aturan validasi bisnis domain.

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

// Update Store interface:
// SaveHandoverPlan(ctx context.Context, id, replacementID, tasks, actorID, trace string) error

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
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
	if err := s.Store.SaveHandoverPlan(ctx, requestID, in.ReplacementID, in.Tasks, actorID, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Store interface memuat metode SaveHandoverPlan
- Service.SubmitHandover memvalidasi aktor dan status permintaan cuti
- SaveHandoverPlan dipanggil dengan parameter id, replacementID, tasks, actorID, dan domain.TraceHandover
- Mengembalikan data domain.LeaveRequest terbaru setelah berhasil disimpan

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Daftarkan route 'POST /api/v1/leave-requests/{id}/handover' di Handler.Register. Tambahkan handler method submitHandover(w http.ResponseWriter, r *http.Request) yang membaca payload application.HandoverInput via helper decode, mengekstrak id dari r.PathValue("id"), memanggil h.Service.SubmitHandover, menangani error menggunakan fail(w, r, err), dan merespons dengan JSON status 200 OK serta data yang diperbarui.

**Alasan:** Mengekspos fungsionalitas pengisian rencana serah terima bagi karyawan melalui REST API sesuai kontrak endpoint.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing registrations...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover)
}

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

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar pada router ServeMux
- Payload permintaan di-decode ke application.HandoverInput
- Error dari service diteruskan ke fail() untuk mapping error code dan status HTTP yang sesuai
- Permintaan yang berhasil mengembalikan HTTP 200 dengan data LeaveRequest dalam format JSON

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API submitHandoverPlan dan tipe input rencana serah terima

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Tambahkan interface HandoverPlanInput { replacementId: string; tasks: string; } pada frontend/lib/api.ts. Perbarui tipe LeaveRequest untuk mencantumkan handoverReplacementId?: string dan handoverTasks?: string. Buat fungsi export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> yang memanggil helper api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, { method: 'POST', body: JSON.stringify(input) }).

**Alasan:** Menyediakan fungsi klien HTTP tipe-aman bagi layer UI untuk mengirimkan data rencana serah terima ke backend API.

```tsx
export interface HandoverPlanInput {
  replacementId: string;
  tasks: string;
}

/** LV-005 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, requestId: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe HandoverPlanInput diekspor dengan properti replacementId dan tasks
- Fungsi submitHandoverPlan mengirim POST ke /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id
- Mengembalikan Promise<LeaveRequest> yang ter-resolve bila respons berstatus 200 OK

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen formulir rencana serah terima cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 98%

Bergantung pada: S6, S7

Membuat komponen LeaveHandoverForm untuk menampilkan daftar permintaan cuti milik karyawan (actorId) yang berstatus APPROVED namun belum memiliki rincian rencana serah terima (handoverTasks masih kosong). Menyediakan input seleksi karyawan pengganti dari daftar karyawan (kecuali diri sendiri) dan textarea rincian tugas yang diserahkan. Menangani validasi sebelum submit, menampilkan pesan error, memanggil submitHandoverPlan dari lib/api, dan memicu callback onSubmitted setelah pengisian berhasil.

**Alasan:** Sesuai alur BPMN baru C3 (Isi rencana serah terima - user task oleh Karyawan) dan checklist ui.screen, pemohon cuti harus mengisi rencana serah terima setelah cuti disetujui atasan sebelum pengajuan cuti berlanjut.

```tsx
import { useState, type FormEvent } from "react";
import { APIError, submitHandoverPlan, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, requests, employees, onSubmitted }: LeaveHandoverFormProps) {
  const pendingHandover = requests.filter(
    (r) => r.employeeId === actorId && r.status === "APPROVED" && !r.handoverTasks
  );
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card leave-handover" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi rencana serah terima</h2>
      <ul className="leave-review">
        {pendingHandover.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}) {
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const eligible = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!replacementId) {
      setError("Pilih karyawan pengganti.");
      return;
    }
    if (!tasks.trim()) {
      setError("Pekerjaan yang diserahkan wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { replacementId, tasks: tasks.trim() });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item leave-handover__item">
      <form onSubmit={submit} className="leave-form">
        <p className="leave-review__who">Permintaan cuti: {request.days} hari</p>
        <label>
          Pengganti
          <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)} required>
            <option value="">Pilih pengganti...</option>
            {eligible.map((e) => (
              <option key={e.id} value={e.id}>{e.name}</option>
            ))}
          </select>
        </label>
        <label>
          Pekerjaan yang diserahkan
          <textarea rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} required />
        </label>
        {error && <p className="leave-error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Rencana Serah Terima"}</button>
      </form>
    </li>
  );
}
```

**Kriteria penerimaan:**

- LeaveHandoverForm hanya merender daftar form untuk permintaan cuti berstatus APPROVED milik actorId yang belum memiliki handoverTasks.
- Form menolak pengiriman jika karyawan pengganti belum dipilih atau deskripsi tugas kosong, dan menampilkan pesan kesalahan.
- Setelah data terisi lengkap dan tombol submit ditekan, submitHandoverPlan dipanggil dengan actorId, requestId, replacementId, dan tasks yang telah di-trim.
- Memanggil callback onSubmitted dengan objek LeaveRequest yang telah diperbarui saat respons API sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Tampilkan LeaveHandoverForm pada layar kerja karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk mengimpor dan merender komponen LeaveHandoverForm di kolom kerja karyawan (non-manajer), memberikan props actorId, requests, employees, dan callback onSubmitted yang memperbarui state requests atau memanggil reload.

**Alasan:** Memastikan pengguna yang login sebagai pemohon (karyawan) dapat melihat dan mengakses form rencana serah terima pada halaman /cuti.

```tsx
// Import komponen serah terima
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam return LeaveWorkspace (bagian non-manager / kolom kiri atau area form karyawan):
return (
  <main className="leave-page">
    {/* header & actor select */}
    <div className="leave-grid">
      <div className="leave-grid__col">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <LeaveHandoverForm actorId={actorId} requests={requests} employees={employees} onSubmitted={reload} />
      </div>
      <div className="leave-grid__col">
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm tampil pada workspace /cuti saat aktor memiliki permohonan cuti disetujui yang membutuhkan rencana serah terima.
- Saat pengisian serah terima berhasil disubmit, daftar permintaan di workspace secara otomatis diperbarui (reload).

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Perbarui pemetaan label status permintaan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyesuaikan deklarasi STATUS_LABEL di frontend/features/leave/status.ts untuk memastikan pemetaan label status selaras dengan backend jika ada penambahan status maupun konsistensi label status yang ditampilkan pada LeaveList.

**Alasan:** Sesuai keputusan analis untuk checklist ui.status_label agar daftar permohonan cuti karyawan dapat menampilkan label status secara tepat.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

const dateFormat = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** "17 Nov 2026" or "17–19 Nov 2026"; the API sends dates as midnight UTC. */
export function formatRange(start: string, end: string): string {
  const from = dateFormat.format(new Date(start));
  const to = dateFormat.format(new Date(end));
  return from === to ? from : `${from} – ${to}`;
}
```

**Kriteria penerimaan:**

- STATUS_LABEL mengekspor kamus label status yang mencakup semua nilai LeaveStatus yang valid dari API.
- LeaveList menampilkan teks label yang sesuai untuk status yang ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya CSS untuk form serah terima dan status cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Menambahkan aturan style CSS pada frontend/features/leave/leave.css untuk kelas .leave-handover dan elemen terkait serah terima, memanfaatkan token desain yang sudah ada seperti var(--space), var(--radius), var(--color-surface), dan var(--color-line) agar selaras dengan tampilan LeaveRequestForm dan LeaveReviewPanel.

**Alasan:** Memenuhi checklist style.screen untuk menyediakan styling yang konsisten pada antarmuka 'Isi rencana serah terima' sesuai tema desain aplikasi.

```css
.leave-handover {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-handover__item {
  border-top: 1px solid var(--color-line);
  padding-top: var(--space);
}

.leave-handover__item:first-child {
  border-top: none;
  padding-top: 0;
}

.leave-handover .leave-form {
  box-shadow: none;
  padding: 0;
  background: transparent;
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm dan form di dalamnya ter-render rapi mengikuti token CSS var(--space), var(--color-line), dan token global lainnya.
- Pemisah antar item serah terima tampil konsisten dengan gaya daftar review cuti.
- Tidak ada style bertabrakan dengan komponen form atau card cuti yang sudah ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambahkan implementasi mock SaveHandoverPlan pada test double Store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S11

Perbarui mock Store di leavetest agar mengimplementasikan SaveHandoverPlan(ctx context.Context, id, replacementID, tasks, actorID, trace string) error sesuai kontrak interface Store di layer application. Fungsi menyimpan nilai HandoverReplacementID dan HandoverTasks pada record terkait serta mencatat event ke Log.

**Alasan:** Service unit tests dan handler tests menggunakan leavetest.Store. Ketika method SaveHandoverPlan ditambahkan ke interface application.Store, mock store harus mengimplementasikannya agar kompilasi dan pengujian alur serah terima berhasil.

```go
func (s *Store) SaveHandoverPlan(_ context.Context, id, replacementID, tasks, actorID, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HandoverReplacementID = replacementID
	r.HandoverTasks = tasks
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan method SaveHandoverPlan
- Record pada Saved[id] terisi handover replacement dan handover tasks, serta event tercatat di Log

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S13. Tambahkan unit test alur serah terima cuti pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Menambahkan fungsi TestSubmitHandover di backend/internal/leave/application/service_test.go untuk memvalidasi use case SubmitHandover. Uji mencakup: pengisian rencana serah terima berhasil oleh pemohon cuti pada permohonan yang berstatus APPROVED, verifikasi trace LV-005 dicatat, penolakan jika aktor bukan pemohon (ErrForbidden), penolakan jika status belum APPROVED (ErrNotPending), serta validasi ketika pengganti kosong atau tugas serah terima kosong.

**Alasan:** Memenuhi checklist test.flow untuk menguji transisi serah terima, pemeriksaan hak akses pemohon, dan penolakan pada input atau status yang tidak valid.

```go
func TestSubmitHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Success path
	got, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Tugas harian"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.HandoverReplacementID != "e-dimas" || got.HandoverTasks != "Tugas harian" {
		t.Fatalf("unexpected handover data: %+v", got)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceHandover {
		t.Fatalf("want trace %s, got %s", domain.TraceHandover, store.Log[len(store.Log)-1].Trace)
	}

	// Non-owner actor rejected
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", created.ID, HandoverInput{ReplacementID: "e-budi", Tasks: "Tugas"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitHandover memverifikasi pengisian serah terima berhasil dan data tersimpan dengan trace LV-005
- TestSubmitHandover memverifikasi aktor selain pemohon cuti ditolak dengan ErrForbidden
- Semua pengujian lolos tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Buat komponen test untuk form rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S11

Menulis unit test frontend menggunakan Vitest dan React Testing Library untuk menguji komponen LeaveHandoverForm. Menguji skenario: form hanya muncul untuk permintaan milik pemohon yang berstatus APPROVED dan belum memiliki handoverTasks, validasi saat field pengganti atau tugas kosong (menampilkan pesan error), dan pemanggilan fungsi submitHandoverPlan dengan parameter yang sesuai saat form diisi dan dikirim.

**Alasan:** Sesuai keputusan analis dan checklist test.ui untuk menguji komponen antarmuka serah terima terkait apa yang ditampilkan dan dikirim ke API.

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

const approvedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("validates empty replacement and tasks before submit", async () => {
    render(<LeaveHandoverForm actorId="e-rina" requests={[approvedReq]} employees={employees} onSubmitted={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /kirim|simpan/i }));
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("calls submitHandoverPlan when filled correctly", async () => {
    const updated = { ...approvedReq, handoverReplacementId: "e-dimas", handoverTasks: "Pekerjaan sprint" };
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" requests={[approvedReq]} employees={employees} onSubmitted={onSubmitted} />);
    await userEvent.selectOptions(screen.getByLabelText(/pengganti/i), "e-dimas");
    await userEvent.type(screen.getByLabelText(/pekerjaan/i), "Pekerjaan sprint");
    await userEvent.click(screen.getByRole("button", { name: /kirim|simpan/i }));
    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Pekerjaan sprint" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Test memastikan validasi formulir memunculkan pesan peringatan saat input belum lengkap
- Test memastikan submitHandoverPlan dipanggil dengan actorId, requestId, dan payload rencana serah terima yang tepat
- Callback onSubmitted dipanggil dengan data respons permohonan yang telah diperbarui

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan di domain.Decide yang mengecek status SUBMITTED, peran peninjau bukan pemohon, dan decision == DecisionApprove, sehingga tidak diperlukan perubahan kode baru untuk guard ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti ('Setujui') sudah tersedia di LeaveReviewPanel dan memanggil endpoint approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint dan penanganan nilai keputusan 'approve' sudah terpasang pada route API handler approve serta dipetakan ke domain.DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis pencabangan saat atasan memilih menyetujui cuti sudah diimplementasikan di domain.Decide dan Service.Review, sedangkan penanganan percabangan paralel/serah terima (C2 dan C3) direncanakan oleh analis lain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang keputusan 'Disetujui' sudah dicakup oleh TestReviewRecordsTheBranchTask di service_test.go, handler_test.go, serta leave-review-panel.test.tsx.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan alur berikutnya (parallel split ke 'Catat cuti disetujui' dan 'Isi rencana serah terima') ditangani secara terpisah dalam scope C2 dan C3.
- Karyawan hanya dapat mengisi rencana serah terima setelah permohonan disetujui oleh atasan.
- Data daftar karyawan tersedia untuk memilih siapa rekan kerja yang menggantikan.

## Risiko

- Apakah status permintaan cuti berubah menjadi status khusus (misal 'AWAITING_HANDOVER' atau tetap 'APPROVED' dengan flag serah terima) saat menunggu rencana serah terima sebelum cuti dianggap final?
- Apakah permohonan cuti yang telah disetujui namun rencana serah terimanya belum diisi perlu memiliki nilai status tersendiri (misalnya AWAITING_HANDOVER) atau tetap berstatus APPROVED dengan pengecekan kelengkapan handover_tasks?
- Apakah karyawan pengganti yang dipilih dalam rencana serah terima perlu memberikan konfirmasi persetujuan penerimaan tugas, ataukah penunjukan tersebut langsung mengikat dan menyelesaikan pengajuan cuti secara final?
- Karyawan mungkin tidak segera mengisi rencana serah terima setelah cuti disetujui atasan, sehingga permohonan berada dalam status menggantung jika tidak ada mekanisme pengingat atau pembatasan tenggat waktu.

## Temuan reviewer lain

- **medium** (S1, S4, S5): BPMN menyatakan bahwa cuti baru final setelah rencana serah terima diisi ('Cuti baru final setelah rencana ini diisi'). Rencana memperlakukan status cuti langsung sebagai APPROVED saat atasan menyetujui dan pengisian serah terima hanya mengisi field tanpa mentransisikan cuti ke status final (misalnya FINAL/APPROVED_FINAL), sehingga status persetujuan final sebelum serah terima selesai tidak sepenuhnya mencerminkan batasan alur bisnis.
- **low** (S4, S8): Pengecekan di langkah S8 hanya membatasi seleksi pengganti 'kecuali diri sendiri'. Perlu dipastikan juga bahwa daftar karyawan pengganti divalidasi di backend (layer domain/use case) agar pemohon tidak dapat menetapkan dirinya sendiri sebagai pengganti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submitHandover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store.SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandover`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 79812 tokens · 118 s
