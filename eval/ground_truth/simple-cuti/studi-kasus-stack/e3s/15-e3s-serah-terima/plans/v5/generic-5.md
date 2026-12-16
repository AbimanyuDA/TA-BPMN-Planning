# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:22 UTC

## Ringkasan

Rencana ini menambahkan fitur 'Isi rencana serah terima' (C3) setelah persetujuan cuti melalui penambahan kolom database, usecase dan endpoint baru untuk penyerahan tugas serah terima, komponen formulir UI, serta pengujian terkait. Alur paralel antara pencatatan persetujuan dan pengisian serah terima ditangani dengan transisi status dari APPROVED menuju status final setelah serah terima dilengkapi.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengganti yang ditunjuk perlu memberikan konfirmasi/persetujuan atas tugas yang diserahkan sebelum cuti dinyatakan final?
- **Perlu dikonfirmasi**: Apakah ada batas waktu (SLA) bagi karyawan untuk mengisi rencana serah terima setelah cuti disetujui atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S12 | S13, S14, S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom serah terima dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Membuat migrasi database untuk menambahkan kolom `handover_replacement_id` (merujuk ke tabel employees) dan `handover_tasks` ke dalam tabel `leave_requests`. Memperbarui check constraint kolom status agar dapat menampung status baru seperti 'APPROVED' (atau menunggu rencana serah terima) dan 'COMPLETED' / status final lainnya sesuai kebutuhan alur.

**Alasan:** Sesuai dengan perubahan C3 dan catatan BPMN, karyawan harus mengisi rencana serah terima (siapa pengganti dan tugas yang diserahkan) agar cuti menjadi final setelah disetujui atasan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'FINAL'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error pada database PostgreSQL.
- Tabel leave_requests memiliki kolom handover_replacement_id dan handover_tasks.
- Check constraint kolom status memperbolehkan nilai baru seperti FINAL.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Kembalikan perubahan skema serah terima dan batasan status

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Membuat migrasi rollback untuk menghapus kolom handover_replacement_id dan handover_tasks, serta mengembalikan check constraint status tabel leave_requests ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga integritas manajemen migrasi skema database sehingga perubahan dapat di-rollback dengan bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN handover_tasks,
    DROP COLUMN handover_replacement_id;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_handover_plan.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan fungsi SaveHandover untuk menyimpan rencana serah terima

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan metode `SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error` pada `Store`. Metode ini memperbarui kolom `handover_replacement_id`, `handover_tasks`, dan `status` ke status final (misal 'FINAL') di tabel `leave_requests` hanya jika status sebelumnya adalah status persetujuan yang menunggu serah terima (misal 'APPROVED'). Jika tidak ada baris yang terpengaruh, kembalikan `domain.ErrConflict`. Selain itu, catat event ke tabel `leave_events` di dalam transaksi yang sama.

**Alasan:** Sesuai keputusan analis untuk memodifikasi store postgres (SaveHandover) guna menyimpan rencana serah terima dan riwayat event.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_replacement_id = $3, handover_tasks = $4
WHERE id::text = $1 AND status = 'APPROVED'`,
			req.ID, req.Status, req.HandoverReplacementID, req.HandoverTasks)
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

- Metode SaveHandover berhasil memperbarui data permintaan cuti jika statusnya saat ini adalah 'APPROVED'.
- Mengembalikan domain.ErrConflict jika id tidak ditemukan atau status bukan 'APPROVED'.
- Menyimpan event serah terima di leave_events dalam satu transaksi database yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui model domain LeaveRequest dan tambahkan status final serta validasi serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta status `StatusFinal = "FINAL"` dan trace `TraceHandover = "LV-005"` (atau konstanta identifikasi aktivitas serah terima). Tambahkan field `HandoverReplacementID string` dan `HandoverTasks string` pada struct `LeaveRequest`. Definisikan error domain `ErrHandoverRequired` atau validasi serah terima yang memastikan pengisi serah terima adalah pemilik permohonan cuti (`req.EmployeeID == actor.ID`), status permohonan saat ini adalah `StatusApproved`, serta nilai `replacementID` dan `tasks` tidak boleh kosong. Buat method domain `CompleteHandover(actor Employee, replacementID, tasks string) (LeaveRequest, error)` yang mengembalikan `LeaveRequest` dengan status `StatusFinal`.

**Alasan:** Sesuai aturan BPMN pada C3 dan keputusan analis, cuti yang disetujui (status APPROVED) harus melewati pengisian rencana serah terima oleh karyawan pemohon sebelum statusnya menjadi final (FINAL).

```go
const (
	StatusFinal Status = "FINAL"
	TraceHandover = "LV-005"
)

var (
	ErrHandoverEmpty = errors.New("handover replacement and tasks are required")
)

func (r LeaveRequest) CompleteHandover(actor Employee, replacementID, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	replacementID = strings.TrimSpace(replacementID)
	tasks = strings.TrimSpace(tasks)
	if replacementID == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverEmpty
	}
	next := r
	next.Status = StatusFinal
	next.HandoverReplacementID = replacementID
	next.HandoverTasks = tasks
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusFinal didefinisikan dengan nilai string 'FINAL'.
- Method CompleteHandover menolak eksekusi jika aktor bukan pemohon cuti dengan ErrForbidden.
- Method CompleteHandover menolak jika status awal bukan StatusApproved.
- Method CompleteHandover menolak jika pengganti atau pekerjaan bernilai kosong.
- Method CompleteHandover menghasilkan objek LeaveRequest dengan status StatusFinal serta field serah terima terisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Tambahkan method usecase SubmitHandover dan perbarui Store interface

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface `Store` pada package `application` dengan menambahkan method `SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error`. Buat struct `HandoverInput` dengan field `ReplacementID string` dan `Tasks string`. Tambahkan method `SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` pada `Service` untuk memuat data aktor dan request, memanggil `req.CompleteHandover`, dan menyimpan perubahannya melalui `s.Store.SaveHandover` menggunakan trace serah terima.

**Alasan:** Menerapkan logika bisnis pemenuhan tugas user task 'Isi rencana serah terima' (C3) pada lapisan aplikasi sebelum disimpan ke database oleh Store.

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Tasks         string `json:"tasks"`
}

type Store interface {
	// ... existing methods ...
	SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error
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
	finalized, err := req.CompleteHandover(actor, in.ReplacementID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveHandover(ctx, finalized, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return finalized, nil
}
```

**Kriteria penerimaan:**

- Interface Store mencakup method SaveHandover sesuai kontrak implementasi DB.
- SubmitHandover mengembalikan error bila aktor atau permintaan cuti tidak ditemukan.
- SubmitHandover memanggil req.CompleteHandover dan menyimpan hasilnya dengan trace serah terima.
- SubmitHandover mengembalikan LeaveRequest berstatus FINAL saat berhasil.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route HTTP dan handler submitHandover untuk pengisian serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Daftarkan endpoint `POST /api/v1/leave-requests/{id}/handover` pada `Handler.Register`. Buat method `submitHandover(w http.ResponseWriter, r *http.Request)` yang mendecode request body ke struct `application.HandoverInput`, memanggil `h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)`, dan mengembalikan response JSON status 200 dengan data hasil permohonan, atau memanggil `fail(w, r, err)` jika terjadi error validasi/konflik.

**Alasan:** Menyediakan endpoint REST API bagi pengguna untuk menyelesaikan user task 'Isi rencana serah terima' (C3).

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.submitHandover)
}

func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	done, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": done})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover terdaftar pada ServeMux.
- Request dengan JSON tidak valid atau decode gagal ditolak.
- Request yang berhasil mengembalikan HTTP 200 dengan data leave request yang telah diperbarui.
- Request gagal (misal bukan pemilik, bukan status APPROVED) mengembalikan response error terformat via fail.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API submitHandoverPlan dan interface HandoverInput

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Definisikan tipe/interface `HandoverInput` yang memiliki field `replacementId: string` dan `tasks: string`. Tambahkan fungsi `submitHandoverPlan(actorId: string, requestId: string, input: HandoverInput): Promise<LeaveRequest>` yang memanggil helper `api<LeaveRequest>("/leave-requests/" + requestId + "/handover", actorId, { method: "POST", body: JSON.stringify(input) })`.

**Alasan:** Memungkinkan layar UI memanggil endpoint serah terima baru pada API backend untuk menyelesaikan tahapan C3.

```typescript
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

- Tipe HandoverInput diekspor dengan properti replacementId dan tasks bertipe string.
- Fungsi submitHandoverPlan memanggil endpoint POST /api/v1/leave-requests/{id}/handover dengan header X-Actor-Id yang sesuai.
- Fungsi submitHandoverPlan mengembalikan promise dengan tipe LeaveRequest.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui pemetaan label status permohonan cuti untuk serah terima dan final

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts agar mencakup status APPROVED dengan label 'Menunggu serah terima' dan status FINAL dengan label 'Disetujui' (atau 'Selesai disetujui'), serta pertahankan label untuk SUBMITTED dan REJECTED.

**Alasan:** Sesuai alur BPMN baru C3, setelah manajer menyetujui, permohonan berstatus APPROVED yang menandakan menunggu rencana serah terima diisi oleh pemohon. Setelah diisi, permohonan menjadi FINAL.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus | "FINAL", string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Menunggu serah terima",
  FINAL: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['APPROVED'] menghasilkan 'Menunggu serah terima'
- STATUS_LABEL['FINAL'] menghasilkan 'Disetujui'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Buat komponen formulir rencana serah terima (HandoverPlanForm)

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen HandoverPlanForm yang menerima properti actorId, request, employees, dan onSubmitted. Komponen menyajikan dropdown pilihan karyawan pengganti (mengecualikan aktor pemohon) dan textarea rincian tugas yang diserahkan. Saat disubmit, validasi bahwa pengganti dan pekerjaan tidak kosong, lalu panggil submitHandoverPlan dari @/lib/api dan teruskan hasilnya ke onSubmitted.

**Alasan:** Memenuhi aktivitas pengguna baru 'Isi rencana serah terima' (C3) pada jalur Karyawan di mana rencana menyebut siapa pengganti dan tugas apa yang diserahkan.

```tsx
import { FormEvent, useState } from "react";
import { APIError, submitHandoverPlan, type Employee, type LeaveRequest } from "@/lib/api";

interface HandoverPlanFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function HandoverPlanForm({ actorId, request, employees, onSubmitted }: HandoverPlanFormProps) {
  const [replacementId, setReplacementId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const peers = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!replacementId || !tasks.trim()) {
      setError("Pengganti dan rincian pekerjaan wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const updated = await submitHandoverPlan(actorId, request.id, { replacementId, tasks });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={submit}>
      <h3>Isi Rencana Serah Terima</h3>
      <p className="leave-muted">Permintaan cuti telah disetujui. Lengkapi serah terima agar cuti final.</p>
      <label>
        Karyawan Pengganti
        <select required value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
          <option value="">-- Pilih Pengganti --</option>
          {peers.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required rows={3} value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Kirim Rencana Serah Terima"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan pengganti tidak memunculkan nama karyawan pemohon itu sendiri
- Form menolak pengiriman dan menampilkan error jika pengganti atau rincian pekerjaan kosong
- Pemanggilan submitHandoverPlan mengirim replacementId dan tasks dengan sukses serta memanggil onSubmitted

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Pasang formulir HandoverPlanForm pada LeaveWorkspace untuk permohonan berstatus APPROVED milik aktor

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk menyaring permohonan cuti milik aktor (r.employeeId === actorId) yang berstatus 'APPROVED'. Render komponen HandoverPlanForm pada workspace untuk setiap permohonan yang membutuhkan rencana serah terima tersebut, dengan callback onSubmitted yang memperbarui state list requests atau memanggil reload().

**Alasan:** Menjawab temuan review: HandoverPlanForm harus dirender di layar utama agar karyawan dapat melihat dan mengisi formulir serah terima ketika cuti telah disetujui.

```tsx
import { HandoverPlanForm } from "./handover-plan-form";

// Di dalam render LeaveWorkspace:
const pendingHandovers = requests.filter(
  (r) => r.employeeId === actorId && r.status === "APPROVED"
);

// Tampilkan di area aksi/workspace karyawan:
{pendingHandovers.map((req) => (
  <HandoverPlanForm
    key={req.id}
    actorId={actorId}
    request={req}
    employees={employees}
    onSubmitted={reload}
  />
))}
```

**Kriteria penerimaan:**

- HandoverPlanForm muncul jika pemohon memiliki pengajuan dengan status APPROVED
- HandoverPlanForm tidak muncul untuk pengajuan yang berstatus SUBMITTED, REJECTED, atau FINAL
- Setelah rencana serah terima berhasil dikirim, formulir hilang karena status berubah menjadi FINAL dan reload dipanggil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveList untuk menampilkan kolom informasi serah terima

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Tambahkan kolom 'Serah Terima' pada header dan baris tabel di LeaveList. Tampilkan identitas pengganti dan rincian pekerjaan (atau placeholder '—' jika belum ada serah terima), serta pastikan badge status menggunakan pemetaan STATUS_LABEL yang diperbarui.

**Alasan:** Sesuai alur 'Lihat keputusan cuti', daftar permohonan cuti menampilkan status dan data hasil serah terima.

```tsx
@@ -18,6 +18,7 @@ export function LeaveList({ title, requests, showEmployee }: LeaveListProps) {
                     <th scope="col">Tanggal</th>
                     <th scope="col">Hari</th>
                     <th scope="col">Status</th>
+                    <th scope="col">Serah Terima</th>
                     <th scope="col">Catatan</th>
                   </tr>
                 </thead>
@@ -29,6 +30,11 @@ export function LeaveList({ title, requests, showEmployee }: LeaveListProps) {
                       <td>
                         <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] ?? r.status}</span>
                       </td>
+                      <td className="leave-muted">
+                        {r.handoverTasks ? (
+                          <span title={r.handoverTasks}>{r.handoverReplacementId ?? "Tercatat"}</span>
+                        ) : ("—")}
+                      </td>
                       <td className="leave-muted">{r.reviewNote || "—"}</td>
                     </tr>
                   ))}
```

**Kriteria penerimaan:**

- Kolom Serah Terima muncul pada tabel daftar pengajuan cuti
- Jika request memiliki handoverTasks, tampilkan identitas serah terima, jika tidak tampilkan tanda strip ('—')
- Label status permohonan ditampilkan sesuai kamus STATUS_LABEL

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tambahkan aturan CSS untuk formulir rencana serah terima dan status badge baru

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11

Tambahkan styling kelas .leave-handover-form (tata letak grid dan gap) serta styling badge status .leave-status--final dan .leave-status--approved di frontend/features/leave/leave.css dengan memanfaatkan token CSS yang telah ada.

**Alasan:** Menyediakan visualisasi serasi untuk formulir serah terima dan pembedaan status 'Menunggu serah terima' (approved) dan 'Disetujui' (final).

```css
.leave-handover-form {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-handover-form select,
.leave-handover-form textarea {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
  font: inherit;
}

.leave-status--approved {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--final {
  background: var(--color-approved-bg);
  color: var(--color-approved);
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Formulir serah terima memiliki layout rapi dengan jarak sesuai variabel --space
- Badge .leave-status--approved menggunakan tema warna pending
- Badge .leave-status--final menggunakan tema warna approved dengan font-weight 600

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambahkan method SaveHandover pada test double Store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S12

Perbarui mock in-memory Store pada leavetest untuk mengimplementasikan interface application.Store yang baru dengan method SaveHandover(ctx context.Context, r domain.LeaveRequest, trace string) error. Jika r.Status bukan domain.StatusApproved (atau jika FailWithConflict aktif), kembalikan domain.ErrConflict. Bila berhasil, perbarui record di s.Saved dan rekam event ke s.Log.

**Alasan:** Usecase dan handler test menggunakan leavetest.Store. Penambahan method SaveHandover di Store interface memerlukan mock ini diimplementasikan agar suite test dapat menguji alur serah terima.

```go
func (s *Store) SaveHandover(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	curr, ok := s.Saved[r.ID]
	if !ok {
		return domain.ErrNotFound
	}
	if curr.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Store leavetest memenuhi kontrak application.Store termasuk SaveHandover
- SaveHandover mengembalikan ErrConflict jika permohonan belum disetujui (StatusApproved) atau flag FailWithConflict aktif
- Event serah terima tercatat pada s.Log dengan trace yang sesuai

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Uji usecase SubmitHandover untuk transisi status, izin aktor, dan validasi data serah terima

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan unit test TestSubmitHandover di backend/internal/leave/application/service_test.go. Uji skenario sukses: pemohon cuti mengisi pengganti dan rincian pekerjaan pada permohonan berstatus APPROVED, memastikan status bertransisi ke FINAL dan trace LV-005 tercatat di log event. Uji juga skenario gagal: aktor bukan pemohon (domain.ErrForbidden), permohonan belum disetujui (domain.ErrNotPending), serta isian pengganti atau tugas kosong (domain.ErrHandoverEmpty).

**Alasan:** Sesuai keputusan analis dan checklist test.flow untuk C3, pengujian alur pengisian rencana serah terima harus memverifikasi transisi status, pengecekan hak akses pemohon, dan penolakan data tidak valid.

```go
func TestSubmitHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Aktor lain tidak boleh mengisi serah terima
	_, err := svc.SubmitHandover(context.Background(), "e-dimas", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Deploy doc"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pemohon berhasil submit serah terima -> status FINAL
	done, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{ReplacementID: "e-dimas", Tasks: "Deploy doc"})
	if err != nil || done.Status != domain.StatusFinal || done.HandoverReplacementID != "e-dimas" {
		t.Fatalf("unexpected handover result: %v, %+v", err, done)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want LV-005 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Test memastikan SubmitHandover berhasil mengubah status permohonan menjadi FINAL dan mengisi field serah terima
- Test memverifikasi error ErrForbidden jika aktor bukan pemilik cuti
- Test memverifikasi trace LV-005 tercatat di log event store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan fungsi pengujian TestSubmitHandoverEndpoint di backend/internal/leave/adapter/http/handler_test.go. Uji skenario sukses pengiriman rencana serah terima yang mengembalikan HTTP 200 OK beserta data status FINAL. Uji skenario error seperti data serah terima kosong (HTTP 422), permohonan yang belum APPROVED (HTTP 409), dan upaya pengisian oleh bukan pemohon (HTTP 403).

**Alasan:** Memenuhi checklist test.flow untuk menguji endpoint HTTP handler yang baru ditambahkan pada C3 dan memastikan pemetaan status kode HTTP dan error code sesuai spesifikasi sistem.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Bukan pemohon -> 403 FORBIDDEN
	code, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"replacementId":"e-dimas","tasks":"Tasks"}`)
	if code != http.StatusForbidden || resp["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, resp)
	}

	// Pemohon submit serah terima valid -> 200 OK dengan status FINAL
	code, resp = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"replacementId":"e-dimas","tasks":"Handover notes"}`)
	if code != http.StatusOK || resp["data"].(map[string]any)["status"] != "FINAL" {
		t.Fatalf("want 200 FINAL, got %d %v", code, resp)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan 200 OK dan status FINAL saat request valid
- Endpoint mengembalikan 403 FORBIDDEN saat dipanggil oleh user yang bukan pemohon
- Endpoint mengembalikan status error yang sesuai (422 / 409) pada input tidak valid atau status permohonan belum APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Buat pengujian komponen UI HandoverPlanForm

**CREATE** `frontend/features/leave/handover-plan-form.test.tsx` · `HandoverPlanFormTest` · disimpulkan · 100%

Bergantung pada: S12

Buat file test frontend/features/leave/handover-plan-form.test.tsx untuk memvalidasi interaksi formulir HandoverPlanForm. Pengujian harus mencakup: (1) Menampilkan daftar karyawan selain pemohon cuti pada dropdown pengganti; (2) Mencegah submit saat pengganti atau rincian pekerjaan kosong dengan pesan peringatan; (3) Memanggil fungsi API submitHandoverPlan dengan parameter actorId, requestId, replacementId, dan tasks yang benar saat data lengkap disubmit, serta memicu callback onSubmitted.

**Alasan:** Memenuhi checklist test.ui untuk C3: memastikan komponen formulir serah terima menampilkan data dengan tepat, mencegah submit tidak lengkap, dan meneruskan panggilan ke API client.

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
  reason: "Acara",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("HandoverPlanForm", () => {
  it("excludes the actor from the replacement dropdown options", () => {
    render(<HandoverPlanForm actorId="e-rina" request={req} employees={employees} onSubmitted={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
  });

  it("submits the handover plan and calls onSubmitted", async () => {
    const updated = { ...req, status: "FINAL" as const, handoverReplacementId: "e-dimas", handoverTasks: "Tugas harian" };
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<HandoverPlanForm actorId="e-rina" request={req} employees={employees} onSubmitted={onSubmitted} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Tugas harian");
    await userEvent.click(screen.getByRole("button", { name: /simpan|kirim/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { replacementId: "e-dimas", tasks: "Tugas harian" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm merender opsi dropdown karyawan pengganti tanpa menyertakan pemohon itu sendiri
- Pemberitahuan error muncul jika submit dilakukan saat form belum diisi lengkap
- submitHandoverPlan dipanggil dengan argumen yang benar saat form dikirimkan
- Callback onSubmitted dipanggil dengan data permohonan cuti terbaru

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Pemeriksaan guard untuk cabang persetujuan sudah diimplementasikan di domain.Decide dengan validasi peran manager, bukan peninjauan sendiri, dan status SUBMITTED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan alur aksi persetujuan 'Setujui' sudah tersedia pada komponen LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' serta endpoint POST /api/v1/leave-requests/{id}/approve sudah didukung oleh HTTP handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk keputusan persetujuan sudah ada di domain.Decide dan Service.Review, sedangkan penanganan lanjutan split paralel R1/serah-terima ditangani dalam perubahan C2 dan C3.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang persetujuan sudah ada di LeaveReviewPanel test, handler_test, dan service_test.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S16)

## Asumsi

- Perubahan C1 menambahkan cabang BPMN 'Disetujui' menuju routing split serah terima (R1), di mana implementasi keputusan persetujuan dari sisi antarmuka, API, domain, dan pengujian sudah mencakup hasil persetujuan tersebut pada baseline.
- Perubahan status turunan, transisi ke tugas serah terima, dan pembaruan skema database dikelola secara terpisah dalam lingkup perubahan C2 dan C3.
- Pilihan pengganti (replacement) dapat dipilih dari daftar karyawan yang sudah ada di sistem.
- Status cuti setelah persetujuan atasan beralih ke status perantara (misal: AWAITING_HANDOVER) sebelum karyawan mengisi rencana serah terima hingga akhirnya menjadi APPROVED/FINAL.

## Risiko

- Apakah nama status final setelah pengisian serah terima disepakati sebagai 'FINAL' atau tetap 'APPROVED' dengan status perantara seperti 'HANDOVER_PENDING' di BPMN? Perlu konfirmasi definisi status workflow.
- Apakah karyawan pengganti (replacementId) harus divalidasi keberadaannya di database sebelum serah terima disimpan, atau cukup mengandalkan foreign key database?
- Apakah karyawan dapat mengubah rencana serah terima setelah berhasil dikirimkan atau status FINAL mengunci permohonan secara permanen?
- Apakah nama karyawan pengganti (handoverReplacementName) dikembalikan langsung oleh API query leave requests atau UI perlu memetakan ID pengganti ke daftar employees yang ada di state?
- Jika pengguna tidak segera mengisi rencana serah terima, permohonan cuti akan tetap menggantung pada status APPROVED tanpa mencapai status final.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::StatusFinal`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::submitHandover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store.SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitHandoverEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 9 calls · 84929 tokens · 122 s
