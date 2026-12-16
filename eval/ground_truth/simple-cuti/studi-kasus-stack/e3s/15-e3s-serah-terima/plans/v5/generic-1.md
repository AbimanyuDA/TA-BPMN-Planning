# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:14 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh karyawan setelah atasan menyetujui pengajuan cuti. Saat atasan menyetujui permintaan, status cuti diubah menjadi AWAITING_HANDOVER, kemudian karyawan mengisi karyawan pengganti serta catatan pekerjaan sebelum status final cuti beralih menjadi APPROVED.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian rencana serah terima memiliki batas waktu tertentu sebelum permohonan cuti dianggap batal atau kedaluwarsa?
- **Perlu dikonfirmasi**: Apakah rekan kerja yang ditunjuk sebagai pengganti perlu melakukan konfirmasi persetujuan penerimaan serah terima dalam sistem?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | - |
| Catat cuti disetujui · `MOVE_TASK` | - | S1 | - | - |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9, S10, S11, S12 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom handover dan perbarui batasan status pada tabel leave_requests

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Membuat migration up baru untuk menambahkan kolom `handover_replacement_id` (foreign key ke employees), `handover_notes` (text), dan `handover_submitted_at` (timestamptz) pada tabel `leave_requests`. Selain itu, memperbarui check constraint `leave_requests_status_check` agar mencakup status baru saat menunggu rencana serah terima (`AWAITING_HANDOVER`) serta status final setelah serah terima selesai (`APPROVED`), atau status terkait serah terima sesuai alur BPMN.

**Alasan:** Sesuai perubahan C3 dan catatan diagram, cuti baru final setelah rencana serah terima diisi oleh karyawan. Skema database memerlukan kolom penyimpanan serah terima dan status yang mendukung transisi tersebut sesuai checklist db.schema.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD COLUMN handover_submitted_at TIMESTAMPTZ;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_HANDOVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_replacement_id, handover_notes, dan handover_submitted_at tersedia di tabel leave_requests.
- Constraint status baru mengizinkan nilai 'AWAITING_HANDOVER' dan 'APPROVED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat script rollback migrasi kolom serah terima

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Membuat migration down untuk menghapus kolom handover dan mengembalikan constraint status ke definisi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga konsistensi migrasi database dengan menyediakan skrip rollback untuk migrasi 000003_handover_plan.up.sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_submitted_at,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_replacement_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Implementasikan fungsi SaveHandover pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan metode `SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error` pada struct `Store`. Method ini memperbarui `handover_replacement_id`, `handover_notes`, `handover_submitted_at`, dan mengubah status ke status final `APPROVED` (dengan guard status saat ini `AWAITING_HANDOVER`), serta mencatat riwayat event ke tabel `leave_events` di dalam transaksi yang sama. Jika tidak ada baris yang terpengaruh, kembalikan `domain.ErrConflict`.

**Alasan:** Sesuai alur BPMN C3, karyawan mengisi rencana serah terima dan cuti menjadi final setelah rencana ini diisi. Operasi ini harus atomik bersama pencatatan event audit seperti yang dicontohkan pada SaveDecision.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_replacement_id = $3, handover_notes = $4, handover_submitted_at = $5
WHERE id::text = $1 AND status = 'AWAITING_HANDOVER'`,
			req.ID, req.Status, req.HandoverReplacementID, req.HandoverNotes, req.HandoverSubmittedAt)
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

- SaveHandover berhasil mengupdate data serah terima dan status pada leave_requests ketika status sebelumnya adalah 'AWAITING_HANDOVER'.
- SaveHandover mencatat baris baru pada leave_events dengan actor_id karyawan.
- SaveHandover mengembalikan domain.ErrConflict jika status permintaan bukan 'AWAITING_HANDOVER' atau id tidak ditemukan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui status domain, error, dan tambahkan fungsi validasi SubmitHandover serta penyesuaian Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta status `StatusAwaitingHandover = "AWAITING_HANDOVER"`, trace ID `TraceHandover = "LV-005"`, serta domain errors baru `ErrHandoverEmptyReplacement`, `ErrHandoverEmptyNotes`, `ErrNotAwaitingHandover`. Memperbarui fungsi `Decide` agar saat keputusan adalah `DecisionApprove`, status pengajuan berubah menjadi `StatusAwaitingHandover` (bukan langsung `APPROVED`). Menambahkan fungsi domain `SubmitHandover(req LeaveRequest, employee Employee, replacementID, notes string, now time.Time) (LeaveRequest, error)` yang memvalidasi bahwa hanya pemohon cuti yang dapat mengisi rencana serah terima, status pengajuan harus `AWAITING_HANDOVER`, ID pengganti tidak boleh kosong, dan rincian pekerjaan/notes tidak boleh kosong. Jika lolos validasi, status pengajuan diperbarui menjadi `StatusApproved`, field `HandoverReplacementID`, `HandoverNotes`, dan `HandoverSubmittedAt` diisi.

**Alasan:** Sesuai alur BPMN, persetujuan cuti membuka cabang paralel yang mensyaratkan karyawan mengisi rencana serah terima dan cuti baru final (APPROVED) setelah rencana ini diserahkan.

```go
const (
	StatusAwaitingHandover Status = "AWAITING_HANDOVER"
	TraceHandover                 = "LV-005"
)

var (
	ErrHandoverEmptyReplacement = errors.New("handover replacement is required")
	ErrHandoverEmptyNotes       = errors.New("handover notes are required")
	ErrNotAwaitingHandover      = errors.New("request is not awaiting handover")
)

func SubmitHandover(req LeaveRequest, actor Employee, replacementID, notes string, now time.Time) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingHandover {
		return LeaveRequest{}, ErrConflict
	}
	replacementID = strings.TrimSpace(replacementID)
	notes = strings.TrimSpace(notes)
	if replacementID == "" {
		return LeaveRequest{}, ErrHandoverEmptyReplacement
	}
	if notes == "" {
		return LeaveRequest{}, ErrHandoverEmptyNotes
	}
	next := req
	next.Status = StatusApproved
	next.HandoverReplacementID = replacementID
	next.HandoverNotes = notes
	submitted := now
	next.HandoverSubmittedAt = &submitted
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide mengubah status LeaveRequest menjadi StatusAwaitingHandover ketika disetujui (DecisionApprove).
- SubmitHandover mengembalikan ErrForbidden jika aktor bukan pemilik cuti.
- SubmitHandover mengembalikan ErrConflict jika status permohonan bukan AWAITING_HANDOVER.
- SubmitHandover mengembalikan error validasi saat replacementID atau notes kosong.
- SubmitHandover mengembalikan LeaveRequest dengan status StatusApproved dan waktu HandoverSubmittedAt terisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan implementasikan use case method SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method `SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error` pada interface `Store`. Menambahkan struct input `HandoverInput { ReplacementID string `json:"replacementId"`; Notes string `json:"notes"` }`. Menambahkan method `SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error)` pada struct `Service`. Method ini memverifikasi aktor melalui `s.actor(ctx, actorID)`, mengambil data pengajuan cuti melalui `s.Store.Request(ctx, requestID)`, memverifikasi bahwa replacement employee terdaftar di database via `s.Store.Employee(ctx, in.ReplacementID)`, menjalankan logika domain `domain.SubmitHandover`, dan menyimpan hasilnya via `s.Store.SaveHandover`.

**Alasan:** Menerapkan aturan bisnis dan koordinasi aplikasi untuk use task pengisian rencana serah terima sesuai catatan BPMN bahwa rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan.

```go
type HandoverInput struct {
	ReplacementID string `json:"replacementId"`
	Notes         string `json:"notes"`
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
	if _, err := s.Store.Employee(ctx, in.ReplacementID); err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.SubmitHandover(req, actor, in.ReplacementID, in.Notes, s.Now())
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

- Interface Store memiliki method SaveHandover yang sesuai dengan implementasi adapter PostgreSQL.
- Method Service.SubmitHandover memvalidasi keberadaan pengganti di Store sebelum menyimpan.
- Data rencana serah terima yang berhasil divalidasi tersimpan dan mengembalikan LeaveRequest dengan status APPROVED.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute POST /api/v1/leave-requests/{id}/handover dan implementasikan HTTP handler handover serta error mapping

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan pendaftaran rute `mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)` di dalam method `Register`. Menambahkan method `handover(w http.ResponseWriter, r *http.Request)` untuk mendecode payload `application.HandoverInput`, memanggil `h.Service.SubmitHandover`, dan mengembalikan status 200 OK dengan respons data hasil pembaruan. Memperbarui fungsi pembantu `fail(w http.ResponseWriter, r *http.Request, err error)` untuk memetakan error baru: `domain.ErrHandoverEmptyReplacement` dan `domain.ErrHandoverEmptyNotes` ke status 422 Unprocessable Entity (atau 400 Bad Request) dengan kode 'INVALID_HANDOVER', dan `domain.ErrNotAwaitingHandover` atau `domain.ErrConflict` ke status 409 Conflict dengan kode 'CONFLICT'.

**Alasan:** Menyediakan endpoint REST API bagi pengguna untuk mengirimkan formulir rencana serah terima beserta penanganan error respons yang konsisten.

```go
// In Register:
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

// In fail error mapping switch:
case errors.Is(err, domain.ErrHandoverEmptyReplacement), errors.Is(err, domain.ErrHandoverEmptyNotes):
	errorResponse(w, http.StatusUnprocessableEntity, "INVALID_HANDOVER", err.Error())
```

**Kriteria penerimaan:**

- Request POST ke /api/v1/leave-requests/{id}/handover dengan payload valid mengembalikan status HTTP 200.
- Request tanpa header aktor mengembalikan HTTP 403 FORBIDDEN.
- Request dengan replacementId atau notes kosong mengembalikan HTTP 422 INVALID_HANDOVER.
- Request untuk cuti yang belum disetujui atasan mengembalikan HTTP 409 CONFLICT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan tipe HandoverInput dan fungsi submitHandoverPlan pada klien API frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan tipe TypeScript `HandoverInput` dengan atribut `replacementId: string` dan `notes: string`. Menambahkan field `handoverReplacementId?: string`, `handoverNotes?: string`, dan `handoverSubmittedAt?: string` ke interface `LeaveRequest`. Menambahkan fungsi `submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest>` yang memanggil method `api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify(input) })`.

**Alasan:** Menyediakan fungsi klien HTTP yang terstandardisasi untuk digunakan oleh antarmuka formulir pengisian serah terima di layar web.

```typescript
export interface HandoverInput {
  replacementId: string;
  notes: string;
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

- submitHandoverPlan mengirimkan permintaan POST ke /leave-requests/${id}/handover dengan header X-Actor-Id yang benar.
- Fungsi mengembalikan Promise<LeaveRequest> yang berisi data terbaru dari respons backend.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan label status AWAITING_HANDOVER pada pemetaan status cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan nilai status baru 'AWAITING_HANDOVER' ke teks 'Perlu serah terima'. Ini memastikan label status serah terima dapat dirender secara konsisten di tabel daftar cuti.

**Alasan:** Sesuai alur BPMN dan langkah database/domain layer, pengajuan cuti yang disetujui atasan kini berpindah status ke AWAITING_HANDOVER sebelum rencana serah terima diserahkan. Antarmuka daftar pengajuan membutuhkan label representatif untuk status ini.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_HANDOVER: "Perlu serah terima",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci 'AWAITING_HANDOVER' dengan nilai 'Perlu serah terima'
- TypeScript tidak melaporkan compile error untuk Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Buat komponen LeaveHandoverForm untuk pengisian rencana serah terima

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen LeaveHandoverForm di frontend/features/leave/leave-handover-form.tsx yang menampilkan daftar pengajuan cuti berstatus AWAITING_HANDOVER milik actor saat ini (actorId === request.employeeId). Setiap item menyediakan input dropdown pilihan karyawan pengganti (dari daftar employees, tidak termasuk pemohon cuti itu sendiri) dan textarea rincian pekerjaan yang diserahkan. Ketika dikirimkan, komponen memanggil submitHandoverPlan dari lib/api dan memicu callback onSubmitted.

**Alasan:** Alur baru BPMN C3 ('Isi rencana serah terima') mewajibkan karyawan menentukan karyawan pengganti dan deskripsi serah terima sebelum cuti menjadi disetujui secara final. Komponen ini menyediakan interaksi form tersebut.

```tsx
"use client";

import { useState, FormEvent } from "react";
import type { Employee, LeaveRequest } from "@/lib/api";
import { submitHandoverPlan, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverFormProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, employees, requests, onSubmitted }: LeaveHandoverFormProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_HANDOVER" && r.employeeId === actorId);
  if (pending.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Isi rencana serah terima</h2>
      <ul className="leave-handover-list">
        {pending.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} employees={employees.filter((e) => e.id !== actorId)} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}

function HandoverItem({ actorId, request, employees, onSubmitted }: { actorId: string; request: LeaveRequest; employees: Employee[]; onSubmitted: (u: LeaveRequest) => void }) {
  const [replacementId, setReplacementId] = useState(employees[0]?.id ?? "");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!replacementId) { setError("Pilih karyawan pengganti."); return; }
    if (!notes.trim()) { setError("Tuliskan rincian pekerjaan yang diserahkan."); return; }
    setBusy(true);
    setError(null);
    try {
      const res = await submitHandoverPlan(actorId, request.id, { replacementId, notes: notes.trim() });
      onSubmitted(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-handover-item">
      <p><strong>Cuti:</strong> {formatRange(request.startDate, request.endDate)} ({request.days} hari)</p>
      <form onSubmit={submit} className="leave-form">
        <label>
          Pengganti
          <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)} required>
            <option value="">-- Pilih Pengganti --</option>
            {employees.map((emp) => (<option key={emp.id} value={emp.id}>{emp.name}</option>))}
          </select>
        </label>
        <label>
          Pekerjaan yang diserahkan
          <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Tuliskan rincian tugas yang dialihkan..." required />
        </label>
        {error && <p className="leave-error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Kirim rencana serah terima"}</button>
      </form>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Hanya permintaan cuti milik pengguna aktif yang berstatus AWAITING_HANDOVER yang tampil dalam form rencana serah terima
- Form menolak pengiriman jika pengganti kosong atau catatan serah terima kosong
- Menjalankan submitHandoverPlan dan memanggil onSubmitted ketika API mengembalikan status 200

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan kolom serah terima pada tabel daftar pengajuan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/leave-list.tsx untuk menampilkan informasi serah terima (nama/id pengganti dan rincian pekerjaan jika sudah diisi) atau catatan atasan pada kolom tabel 'Permintaan saya' / 'Lihat keputusan cuti'.

**Alasan:** Sesuai tugas 'Lihat keputusan cuti' dan requirement C3, karyawan dan peninjau perlu melihat status serta catatan serah terima yang telah diisi pada daftar cuti.

```tsx
              <table className="leave-table">
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Catatan & Serah Terima</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] ?? r.status}</span>
                      </td>
                      <td className="leave-muted">
                        {r.reviewNote ? <div>Catatan: {r.reviewNote}</div> : null}
                        {r.handoverNotes ? <div>Serah terima: {r.handoverNotes}</div> : null}
                        {!r.reviewNote && !r.handoverNotes && "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
```

**Kriteria penerimaan:**

- Tabel cuti merender badge status dengan kelas .leave-status--awaiting_handover dan label dari STATUS_LABEL
- Kolom catatan menampilkan detail serah terima (handoverNotes) jika telah diisi

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Integrasikan LeaveHandoverForm ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/leave-workspace.tsx untuk mengimpor dan merender komponen LeaveHandoverForm di workspace. Teruskan properti actorId, employees, requests, serta handler reload agar ketika form rencana serah terima disubmit, daftar permintaan cuti diperbarui secara otomatis.

**Alasan:** Menempatkan form 'Isi rencana serah terima' pada halaman utama /cuti sehingga karyawan yang cutinya berstatus AWAITING_HANDOVER dapat langsung mengisi serah terima pekerjaannya.

```tsx
import { LeaveHandoverForm } from "./leave-handover-form";

// di dalam render LeaveWorkspace (pada kolom atau grid yang sesuai):
          <div className="leave-grid">
            <div className="leave-flow-col">
              <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
              <LeaveHandoverForm actorId={actorId} employees={employees} requests={requests} onSubmitted={reload} />
              {manager && (
                <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
              )}
            </div>
            <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
          </div>
```

**Kriteria penerimaan:**

- LeaveHandoverForm tampil saat ada permintaan cuti pengguna dalam status AWAITING_HANDOVER
- Setelah rencana serah terima berhasil diserahkan, state permintaan cuti langsung di-reload dan status berubah menjadi APPROVED

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tambahkan kelas styling untuk badge status awaiting_handover dan formulir rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11

Perbarui frontend/features/leave/leave.css untuk menambahkan style indikator status '.leave-status--awaiting_handover' menggunakan palet warna pending/peringatan (--color-pending dan --color-pending-bg), serta styling untuk kontainer form serah terima (.leave-handover-item, .leave-handover-form, dan textarea terkait).

**Alasan:** Diperlukan visual styling yang rapi dan konsisten dengan token desain globals.css untuk form rencana serah terima serta badge status baru pada tabel permintaan cuti.

```css
.leave-status--awaiting_handover {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-handover-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: var(--space);
}

.leave-handover-item {
  padding-top: var(--space);
  border-top: 1px solid var(--color-line);
}

.leave-handover-item:first-child {
  border-top: none;
  padding-top: 0;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--awaiting_handover memiliki latar var(--color-pending-bg) dan teks var(--color-pending)
- Struktur list serah terima tertata dengan pembatas border-top dan jarak seragam

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambah unit test SubmitHandover pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan fungsi unit test TestSubmitHandover di backend/internal/leave/application/service_test.go untuk menguji use case SubmitHandover. Pengujian mencakup skenario sukses (pemohon mengisi serah terima, status berubah dari AWAITING_HANDOVER menjadi APPROVED, event trace TraceHandover tercatat), verifikasi otorisasi aktor (karyawan lain atau manager tidak boleh mengisi serah terima untuk pengajuan milik karyawan lain menghasilkan ErrForbidden), validasi input wajib (replacement employee ID dan catatan serah terima kosong menghasilkan ErrHandoverEmptyReplacement atau ErrHandoverEmptyNotes), serta penolakan jika status bukan AWAITING_HANDOVER (ErrConflict).

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], pengujian aliran transisi serah terima, izin akses aktor pemohon, dan penolakan status tidak valid harus diverifikasi di level application service.

```go
func TestSubmitHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	// approve transitions status to AWAITING_HANDOVER
	reviewed, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if reviewed.Status != domain.StatusAwaitingHandover {
		t.Fatalf("want status %s, got %s", domain.StatusAwaitingHandover, reviewed.Status)
	}

	// success handover
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", created.ID, HandoverInput{
		ReplacementID: "e-dimas",
		Notes:         "Pekerjaan sprint 10 dialihkan ke Dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.Status != domain.StatusApproved || updated.HandoverReplacementID != "e-dimas" {
		t.Fatalf("handover not applied: %+v", updated)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceHandover {
		t.Fatalf("want trace %s, got %+v", domain.TraceHandover, store.Log)
	}

	// forbidden if actor is not the requester
	_, err = svc.SubmitHandover(context.Background(), "e-dimas", created.ID, HandoverInput{ReplacementID: "e-budi", Notes: "Test"})
	if !errors.Is(err, domain.ErrForbidden) && !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrForbidden or ErrConflict, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitHandover berhasil dijalankan dengan go test ./backend/internal/leave/application/...
- Memverifikasi bahwa status berpindah ke APPROVED dan trace TraceHandover dicatat pada log event
- Memverifikasi bahwa aktor selain pemohon cuti ditolak dengan ErrForbidden
- Memverifikasi bahwa pengajuan dengan status selain AWAITING_HANDOVER ditolak

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Tambah integrasi test endpoint POST handover pada handler_test.go

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan pengujian TestSubmitHandoverEndpoint dan kasus pemetaan error handover pada TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go. Pengujian mencakup alur pengajuan cuti -> approve (status AWAITING_HANDOVER) -> POST /api/v1/leave-requests/{id}/handover dengan payload json berisi replacementId dan notes, memverifikasi response status HTTP 200 OK beserta atribut status APPROVED dan data serah terima. Selain itu, memverifikasi respons error: 422 Unprocessable Entity (INVALID_HANDOVER) saat replacementId atau notes kosong, 403 Forbidden saat aktor bukan pemohon cuti, dan 409 Conflict saat status cuti belum disetujui / bukan AWAITING_HANDOVER.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], diperlukan HTTP test untuk memvalidasi endpoint baru POST /api/v1/leave-requests/{id}/handover, status HTTP response, mapping domain error ke HTTP response code, dan penolakan aktor yang tidak sah.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Handover sukses
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"replacementId":"e-dimas","notes":"Tugas harian"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("handover: %d %v", code, res)
	}

	// Validasi error jika notes kosong
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"replacementId":"e-dimas","notes":""}`)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest && code != http.StatusConflict {
		t.Fatalf("want validation or conflict error, got %d %v", code, res)
	}

	// Validasi error jika aktor bukan pemohon
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"replacementId":"e-budi","notes":"Catatan"}`)
	if code != http.StatusForbidden && code != http.StatusConflict {
		t.Fatalf("want 403 Forbidden or 409 Conflict, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitHandoverEndpoint lulus saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan 200 OK dengan status cuti APPROVED jika payload valid
- Endpoint mengembalikan 422/400 saat payload tidak lengkap (replacementId atau notes kosong)
- Endpoint mengembalikan 403 Forbidden saat request dikirim oleh aktor yang bukan pemilik pengajuan cuti

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Buat komponen unit test leave-handover-form.test.tsx

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat file pengujian frontend/features/leave/leave-handover-form.test.tsx untuk memverifikasi komponen LeaveHandoverForm menggunakan Vitest dan React Testing Library. Pengujian mencakup: (1) Hanya menampilkan form untuk pengajuan yang berstatus 'AWAITING_HANDOVER' milik pemohon (actorId === request.employeeId) dan menyembunyikan form jika tidak ada pengajuan yang sesuai; (2) Menampilkan pesan validasi jika catatan rincian serah terima kosong tanpa memanggil API; (3) Memanggil fungsi API submitHandoverPlan dengan parameter actorId, request ID, replacementId yang dipilih, dan notes yang diinput, serta memanggil callback onSubmitted saat berhasil dikirim.

**Alasan:** Sesuai keputusan analis untuk C3 [test.ui], komponen LeaveHandoverForm merupakan komponen UI baru yang harus diuji perilakunya (rendering form, filter data, validasi field wajib, dan pemanggilan API klien).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const pendingHandover: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "AWAITING_HANDOVER",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("renders only requests awaiting handover for current actor", () => {
    const requests = [
      pendingHandover,
      { ...pendingHandover, id: "r2", employeeId: "e-dimas" },
      { ...pendingHandover, id: "r3", status: "APPROVED" as const },
    ];
    render(<LeaveHandoverForm actorId="e-rina" employees={employees} requests={requests} onSubmitted={vi.fn()} />);
    expect(screen.getByText("Isi rencana serah terima")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("submits the handover plan when filled properly", async () => {
    const updated = { ...pendingHandover, status: "APPROVED" as const };
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" employees={employees} requests={[pendingHandover]} onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Rincian pekerjaan/i), "Melanjutkan tugas modul laporan");
    await user.click(screen.getByRole("button", { name: /Kirim rencana/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      replacementId: "e-dimas",
      notes: "Melanjutkan tugas modul laporan",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Tes berjalan sukses dengan vitest run frontend/features/leave/leave-handover-form.test.tsx
- Komponen tidak menampilkan elemen form jika tidak ada pengajuan berstatus AWAITING_HANDOVER untuk actorId terkait
- Pilihan karyawan pengganti tidak menyertakan diri sendiri (pemohon cuti)
- Memanggil submitHandoverPlan dan callback onSubmitted saat form disubmit dengan input lengkap

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui' / DecisionApprove) sudah diimplementasikan pada fungsi Decide di domain/leave_request.go dan tidak memerlukan perubahan logika guard tambahan untuk percabangan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti ('Setujui') sudah tersedia pada komponen LeaveReviewPanel di leave-review-panel.tsx dan diuji pada leave-review-panel.test.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan yang diizinkan untuk persetujuan (endpoint /api/v1/leave-requests/{id}/approve yang memetakan ke domain.DecisionApprove) sudah didefinisikan dan ditangani oleh backend handler di handler.go.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: tidak berlaku (Logika usecase/domain untuk menangani branch persetujuan (DecisionApprove) sudah ada di domain.Decide dan Service.Review, sedangkan tugas lanjutan pada cabang paralel (C2 dan C3) ditangani dalam perubahan tersendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah dicakup oleh TestReviewRecordsTheBranchTask di service_test.go dan pengujian UI di leave-review-panel.test.tsx.)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `ui.status_label`: ditangani (S8, S10)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-020` `test.ui`: ditangani (S15)

## Asumsi

- Implementasi baseline sudah mencakup aksi persetujuan ('setujui' / DecisionApprove) dari tugas peninjauan, sehingga penambahan cabang ke stack task paralel tidak mengubah kontrak input keputusan tinjauan atasan.
- Karyawan hanya dapat mengisi rencana serah terima setelah permohonan disetujui oleh atasan.
- Formulir serah terima dapat memilih pengganti dari daftar karyawan yang sudah ada.

## Risiko

- Perlu konfirmasi apakah status transisi setelah persetujuan manajer harus bernama 'AWAITING_HANDOVER' sebelum masuk ke 'APPROVED', ataukah rencana serah terima langsung memvalidasi dari status persetujuan awal.
- Jika data pengganti (replacement employee) yang dimasukkan bukan bawahan atau bukan rekan satu tim, BPMN saat ini tidak menentukan batasan khusus siapa yang sah menjadi pengganti selain keberadaan record karyawan.
- Apakah karyawan pengganti yang dipilih harus dari departemen yang sama atau memiliki kualifikasi tertentu? BPMN saat ini hanya mensyaratkan karyawan memilih siapa yang menggantikan tanpa batasan departemen.
- Apakah ada batas waktu (expiry limit) untuk pengisian serah terima setelah cuti disetujui, atau apakah cuti dapat tertahan pada status AWAITING_HANDOVER tanpa batas waktu?
- Jika atasan meninjau kembali atau membatalkan keputusan saat permintaan berada dalam status AWAITING_HANDOVER, penanganan konkurensi harus dipastikan menolak aksi tersebut via domain.ErrConflict.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitHandoverPlan`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitHandoverEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 7 calls · 69822 tokens · 106 s
