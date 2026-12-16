# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Migrasi penambahan kolom dan constraint untuk alur cuti atasan

Menambahkan peran 'hrd' pada check constraint tabel `employees`. Menambahkan status baru pada `leave_requests`: 'PENDING_SUBSTITUTE_AND_VERIFICATION', 'PENDING_VERIFICATION', 'PENDING_SUBSTITUTE' (atau status tracking paralel yang sesuai dengan proses BPMN LV-034 dan LV-035). Menambahkan kolom `substitute_id` (FOREIGN KEY ke `employees(id)`), `hrd_reviewer_id` (FOREIGN KEY ke `employees(id)`), `hrd_review_note` (VARCHAR(300)), dan `verified_at` (TIMESTAMPTZ). Menambahkan check constraint bahwa `substitute_id <> employee_id` dan panjang `hrd_review_note <= 300`.

- Migrasi 000003_manager_leave_flow.up.sql berhasil dijalankan tanpa error.
- Karyawan dengan role 'hrd' dapat disimpan di tabel employees.
- Kolom substitute_id, hrd_reviewer_id, hrd_review_note, dan verified_at tersedia di leave_requests dengan constraint yang sesuai.
- Percobaan memasukkan substitute_id yang sama dengan employee_id akan ditolak oleh constraint.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN ('SUBMITTED', 'PENDING_SUBSTITUTE_AND_VERIFICATION', 'PENDING_VERIFICATION', 'PENDING_SUBSTITUTE', 'APPROVED', 'REJECTED')
);

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_review_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_hrd_review_note_len CHECK (char_length(hrd_review_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Migrasi rollback untuk skema alur cuti atasan

Menghapus kolom substitute_id, hrd_reviewer_id, hrd_review_note, verified_at dan mengembalikan constraint status serta constraint role ke skema awal.

- Migrasi 000003_manager_leave_flow.down.sql sukses dieksekusi mengembalikan skema leave_requests dan employees ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hrd_review_note_len,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS verified_at,
    DROP COLUMN IF EXISTS hrd_review_note,
    DROP COLUMN IF EXISTS hrd_reviewer_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan implementasikan metode pembacaan serta pembaruan alur atasan

Perbarui `selectRequest` untuk memetakan kolom baru (`substitute_id`, `hrd_reviewer_id`, `hrd_review_note`, `verified_at`). Tambahkan fungsi persistence baru di Store: `AssignSubstitute` untuk menyimpan penunjukan atasan pengganti (LV-034) beserta event audit, dan `VerifyLeaveByHRD` untuk mencatat verifikasi dan catatan HRD (LV-035) beserta event audit dalam satu transaksi.

- selectRequest membaca seluruh kolom baru dari tabel leave_requests.
- AssignSubstitute memperbarui kolom substitute_id dan status serta menulis riwayat ke leave_events dalam transaksi database.
- Upaya menetapkan substitute_id yang sama dengan employee_id menghasilkan domain.ErrConflict atau error constraint.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hrd_reviewer_id, ''), r.hrd_review_note, r.verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignSubstitute(ctx context.Context, id, substituteID string, newStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2, status = $3
WHERE id::text = $1 AND employee_id <> $2`,
			id, substituteID, newStatus)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, substituteID, trace, newStatus, nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui aturan domain pembuatan dan validasi status permohonan cuti atasan

Perbarui domain model agar mendukung peran RoleHRD ('hrd') dan status baru ('PENDING_SUBSTITUTE_AND_VERIFICATION', 'PENDING_VERIFICATION', 'PENDING_SUBSTITUTE'). Perbarui fungsi NewRequest agar mengizinkan pemohon dengan RoleEmployee dan RoleManager. Jika pemohon adalah atasan (RoleManager), status awal di-set ke StatusPendingSubstituteAndVerification, sedangkan karyawan biasa (RoleEmployee) tetap StatusSubmitted. Tambahkan fungsi domain AssignSubstitute (LV-034: memastikan aktor adalah pemohon atasan itu sendiri, substituteID bukan dirinya, substitute adalah atasan, dan mengubah status ke PENDING_VERIFICATION atau SUBMITTED tergantung status verifikasi) dan VerifyLeave (LV-035: memastikan aktor adalah HRD, panjang catatan <= 300 karakter, dan mengubah status ke PENDING_SUBSTITUTE atau SUBMITTED tergantung status penunjukan pengganti).

- Pengajuan cuti oleh aktor dengan RoleManager berhasil dibuat dengan status PENDING_SUBSTITUTE_AND_VERIFICATION.
- Pengajuan cuti oleh aktor dengan RoleEmployee tetap menghasilkan status SUBMITTED.
- Pengajuan cuti oleh peran lain (misal HRD) ditolak dengan ErrForbidden.

```go
const (
	RoleHRD = "hrd"
	StatusPendingSubstituteAndVerification = "PENDING_SUBSTITUTE_AND_VERIFICATION"
	StatusPendingVerification = "PENDING_VERIFICATION"
	StatusPendingSubstitute = "PENDING_SUBSTITUTE"
	TraceAssignSubstitute = "LV-034"
	TraceVerifyLeave = "LV-035"
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// ... validasi tanggal, durasi, dan reason tetap ...
	status := StatusSubmitted
	if employee.Role == RoleManager {
		status = StatusPendingSubstituteAndVerification
	}
	return LeaveRequest{
		EmployeeID: employee.ID,
		EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, CreatedAt: now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · AssignSubstitute

Tambahkan usecase AssignSubstitute dan VerifyLeave pada application service

Perbarui interface Store pada layer application untuk memasukkan AssignSubstitute dan VerifyLeaveByHRD yang telah dibuat di postgres store. Tambahkan method AssignSubstitute(ctx, actorID, requestID, substituteID) pada struct Service yang memeriksa bahwa actorID adalah pemohon yang mengajukan, substituteID bukan actorID, substituteID berkedudukan manager, serta memanggil Store.AssignSubstitute. Tambahkan method VerifyLeave(ctx, actorID, requestID, note) yang memvalidasi actorID memiliki role 'hrd', note tidak melebihi 300 karakter, dan memanggil Store.VerifyLeaveByHRD. Jika kedua syarat (pengganti & verifikasi) sudah terpenuhi, status permintaan beralih ke SUBMITTED (GW-LV-SIAP-JOIN / GW-LV-PEMOHON-MERGE).

- AssignSubstitute gagal jika substituteID sama dengan actorID atau bukan manager.
- VerifyLeave gagal jika actor bukan berkedudukan 'hrd' atau panjang catatan melebihi 300 karakter.
- Status berubah menjadi SUBMITTED saat kedua aksi (LV-034 dan LV-035) telah selesai dilakukan.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	substitute, err := s.actor(ctx, substituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	if substitute.Role != domain.RoleManager || substitute.ID == actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
	newStatus := domain.StatusPendingVerification
	if req.Status == domain.StatusPendingSubstitute {
		newStatus = domain.StatusSubmitted
	}
	if err := s.Store.AssignSubstitute(ctx, requestID, substituteID, newStatus, domain.TraceAssignSubstitute); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, requestID)
}

func (s Service) VerifyLeave(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	if len([]rune(note)) > 300 { return domain.LeaveRequest{}, domain.ErrTooLong }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	newStatus := domain.StatusPendingSubstitute
	if req.Status == domain.StatusPendingVerification {
		newStatus = domain.StatusSubmitted
	}
	if err := s.Store.VerifyLeaveByHRD(ctx, requestID, actor.ID, note, newStatus, domain.TraceVerifyLeave); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, requestID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Tambahkan endpoint HTTP untuk penunjukan pengganti dan verifikasi HRD

Daftarkan dua rute HTTP baru di method Register: POST /leave-requests/{id}/assign-substitute dan POST /leave-requests/{id}/verify. Tambahkan handler assignSubstitute yang membaca body JSON { "substitute_id": string }, memanggil s.Service.AssignSubstitute, dan mengembalikan HTTP 200 dengan payload permintaan yang diperbarui. Tambahkan handler verify yang membaca body JSON { "note": string }, memanggil s.Service.VerifyLeave, dan mengembalikan HTTP 200.

- POST /leave-requests/{id}/assign-substitute mengembalikan 200 OK dengan data cuti terbarui saat payload valid.
- POST /leave-requests/{id}/verify mengembalikan 200 OK dengan data cuti terbarui saat payload valid.
- Permintaan ditolak dengan status error HTTP yang sesuai (400 atau 403) jika validasi gagal.

```go
mux.HandleFunc("POST /leave-requests/{id}/assign-substitute", h.assignSubstitute)
mux.HandleFunc("POST /leave-requests/{id}/verify", h.verify)

type assignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

type verifyLeaveInput struct {
	Note string `json:"note"`
}

func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	var in verifyLeaveInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyLeave(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignSubstitute

Tambahkan fungsi client API frontend untuk penunjukan atasan pengganti dan verifikasi HRD

Perbarui interface LeaveRequest dengan field tambahan (substitute_id, hrd_reviewer_id, hrd_review_note, verified_at). Tambahkan fungsi assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> yang memanggil POST /leave-requests/{id}/assign-substitute. Tambahkan fungsi verifyLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> yang memanggil POST /leave-requests/{id}/verify.

- Fungsi assignSubstitute melakukan POST ke /leave-requests/{id}/assign-substitute membawa substitute_id.
- Fungsi verifyLeaveRequest melakukan POST ke /leave-requests/{id}/verify membawa note verifikasi HRD.

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status untuk mencakup status alur cuti atasan

Perbarui objek STATUS_LABEL di frontend/features/leave/status.ts agar mengenali status baru yang ditambahkan pada migration dan domain: 'PENDING_SUBSTITUTE_AND_VERIFICATION', 'PENDING_VERIFICATION', dan 'PENDING_SUBSTITUTE'. Berikan label teks berbahasa Indonesia yang jelas untuk antarmuka pengguna.

- STATUS_LABEL memiliki kunci untuk 'PENDING_SUBSTITUTE_AND_VERIFICATION', 'PENDING_VERIFICATION', dan 'PENDING_SUBSTITUTE'.
- Tipe LeaveStatus di frontend/lib/api.ts terpetakan secara lengkap tanpa error TypeScript.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu Persetujuan",
  PENDING_SUBSTITUTE_AND_VERIFICATION: "Menunggu Pengganti & HRD",
  PENDING_VERIFICATION: "Menunggu HRD",
  PENDING_SUBSTITUTE: "Menunggu Pengganti",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status

Tambahkan gaya CSS untuk lencana status alur cuti atasan dan form penunjukan/verifikasi

Tambahkan class CSS pendukung status baru: `.leave-status--pending_substitute_and_verification`, `.leave-status--pending_verification`, dan `.leave-status--pending_substitute` agar badge status memiliki warna dan gaya yang serasi dengan desain tema yang ada. Tambahkan styling untuk form atau panel penunjukan pengganti dan verifikasi HRD (`.leave-substitute-form`, `.leave-verify-panel`, counter karakter catatan).

- Lencana status dengan nilai baru memiliki warna teks dan latar belakang yang kontras sesuai palet tema.
- Komponen aksi penunjukan atasan pengganti dan form verifikasi memiliki jarak dan tata letak yang konsisten dengan .leave-card.

```css
.leave-status--pending_substitute_and_verification,
.leave-status--pending_verification,
.leave-status--pending_substitute {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-action-card {
  display: grid;
  gap: var(--space);
  margin-bottom: var(--space);
}

.leave-action-card textarea {
  resize: vertical;
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

## S10 [ui] CREATE frontend/features/leave/leave-substitute-form.tsx · LeaveSubstituteForm

Buat komponen form penunjukan atasan pengganti (LV-034)

Buat komponen `LeaveSubstituteForm` untuk menangani user task LV-034 ('Tunjuk atasan pengganti'). Komponen ini ditampilkan bagi pemohon berstatus manajer/atasan yang memiliki permintaan cuti berstatus `PENDING_SUBSTITUTE_AND_VERIFICATION` atau `PENDING_SUBSTITUTE`. Menampilkan daftar pilihan atasan lain (role 'manager' dan id tidak sama dengan actorId). Saat disubmit, memanggil `assignSubstitute(actorId, request.id, selectedSubstituteId)` dari `frontend/lib/api.ts` dan memicu callback reload/onAssigned.

- Pilihan atasan pengganti tidak mencantumkan akun pemohon itu sendiri (substituteId != actorId).
- Hanya pengguna dengan role 'manager' yang muncul di daftar pilihan pengganti.
- Pemanggilan assignSubstitute berhasil mengirim request ke backend dan memanggil onAssigned.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { type Employee, type LeaveRequest, assignSubstitute, APIError } from "@/lib/api";

interface LeaveSubstituteFormProps {
  actorId: string;
  request: LeaveRequest;
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstituteForm({ actorId, request, managers, onAssigned }: LeaveSubstituteFormProps) {
  const eligibleManagers = managers.filter((m) => m.id !== actorId && m.role === "manager");
  const [substituteId, setSubstituteId] = useState(eligibleManagers[0]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) return;
    setError(null);
    setSaving(true);
    try {
      await assignSubstitute(actorId, request.id, substituteId);
      onAssigned();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk atasan pengganti.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="leave-card leave-action-card" onSubmit={submit}>
      <h3>Tunjuk Atasan Pengganti (LV-034)</h3>
      <p className="leave-muted">Pilih atasan lain sebagai pengganti tugas selama cuti.</p>
      <label>
        Atasan Pengganti
        <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
          <option value="">-- Pilih Atasan --</option>
          {eligibleManagers.map((m) => (
            <option key={m.id} value={m.id}>{m.name}</option>
          ))}
        </select>
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={saving || !substituteId}>
        {saving ? "Menyimpan..." : "Simpan Pengganti"}
      </button>
    </form>
  );
}
```

## S11 [ui] CREATE frontend/features/leave/leave-hrd-verification-panel.tsx · LeaveHrdVerificationPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen `LeaveHrdVerificationPanel` untuk tugas LV-035 ('Verifikasi cuti atasan'). Menampilkan daftar permohonan cuti dari atasan yang membutuhkan verifikasi HRD (status `PENDING_SUBSTITUTE_AND_VERIFICATION` atau `PENDING_VERIFICATION`). Menyediakan textarea catatan verifikasi dengan batasan maksimal 300 karakter sesuai aturan catatan BPMN, serta tombol verifikasi yang memanggil `verifyLeaveRequest(actorId, request.id, note)` dari `frontend/lib/api.ts`.

- Komponen hanya menampilkan permohonan dengan status PENDING_SUBSTITUTE_AND_VERIFICATION atau PENDING_VERIFICATION.
- Input catatan verifikasi dibatasi maksimal 300 karakter sesuai catatan BPMN.
- Tombol verifikasi memanggil verifyLeaveRequest dan memperbarui antarmuka.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerificationPanel({ actorId, requests, onVerified }: LeaveHrdVerificationPanelProps) {
  const pending = requests.filter(
    (r) => r.status === "PENDING_SUBSTITUTE_AND_VERIFICATION" || r.status === "PENDING_VERIFICATION"
  );

  return (
    <section className="leave-card" aria-labelledby="hrd-panel-title">
      <h2 id="hrd-panel-title">Verifikasi Cuti Atasan (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <HrdVerifyItem key={r.id} actorId={actorId} request={r} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function HrdVerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify() {
    if (note.length > 300) {
      setError("Catatan tidak boleh melebihi 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await verifyLeaveRequest(actorId, request.id, note);
      onVerified();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memverifikasi cuti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
      </div>
      <label htmlFor={`hrd-note-${request.id}`}>Catatan HRD (maks. 300 karakter)</label>
      <textarea id={`hrd-note-${request.id}`} rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="leave-char-count">{note.length} / 300</div>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" className="leave-button" onClick={handleVerify} disabled={busy}>
        {busy ? "Memproses..." : "Verifikasi Cuti"}
      </button>
    </li>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan alur pengajuan cuti bagi atasan

Perbarui komponen utama antarmuka `LeaveWorkspace`: perbarui opsi dropdown pemilihan aktor dengan menampilkan role HRD ('HRD') di samping Atasan dan Karyawan. Sesuai gateway BPMN GW-LV-PEMOHON 'Pemohon seorang atasan? Atasan juga boleh mengajukan cuti', atasan kini juga dapat mengakses `LeaveRequestForm` untuk mengajukan cuti miliknya sendiri selain meninjau cuti karyawan. Tambahkan form `LeaveSubstituteForm` bagi atasan yang permohonan cutinya masih membutuhkan penunjukan pengganti (`PENDING_SUBSTITUTE_AND_VERIFICATION` atau `PENDING_SUBSTITUTE`). Untuk pengguna dengan role 'hrd', tampilkan `LeaveHrdVerificationPanel`.

- Pengguna dengan role HRD dapat dipilih pada dropdown 'Masuk sebagai'.
- Pengguna dengan role HRD melihat LeaveHrdVerificationPanel untuk tugas LV-035.
- Pengguna dengan role Atasan dapat mengajukan cuti (LeaveRequestForm) dan menunjuk atasan pengganti (LeaveSubstituteForm) saat memiliki permohonan berstatus PENDING_SUBSTITUTE_AND_VERIFICATION / PENDING_SUBSTITUTE.
- Atasan tetap dapat meninjau cuti karyawan seperti alur sebelumnya.

```tsx
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

const pendingSubstituteRequest = requests.find(
  (r) => r.employeeId === actor?.id && (r.status === "PENDING_SUBSTITUTE_AND_VERIFICATION" || r.status === "PENDING_SUBSTITUTE")
);

// Di dalam return JSX:
<select value={actorId} onChange={(e) => setActorId(e.target.value)}>
  {employees.map((e) => (
    <option key={e.id} value={e.id}>
      {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
    </option>
  ))}
</select>

{actor && (
  <div className="leave-grid">
    <div className="leave-grid__actions">
      {isHrd && (
        <LeaveHrdVerificationPanel actorId={actor.id} requests={requests} onVerified={reload} />
      )}
      {isManager && (
        <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
      )}
      {pendingSubstituteRequest && isManager && (
        <LeaveSubstituteForm actorId={actor.id} request={pendingSubstituteRequest} managers={employees} onAssigned={reload} />
      )}
      {!isHrd && (
        <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
      )}
    </div>
    <LeaveList title={isHrd || isManager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={isHrd || isManager} />
  </div>
)}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk mengizinkan manajer mengajukan cuti dan memvalidasi batas peran

Perbarui TestOnlyEmployeesSubmit (atau ganti namanya menjadi TestNewRequestRoleValidation) agar merefleksikan perubahan aturan bisnis: RoleEmployee dan RoleManager kini diizinkan mengajukan cuti (GW-LV-PEMOHON). Buat pengetesan eksplisit bahwa pengajuan cuti oleh manajer menghasilkan status PENDING_SUBSTITUTE_AND_VERIFICATION, sedangkan pengajuan oleh karyawan biasa tetap berstatus SUBMITTED. Tambahkan pengujian bahwa peran lain (seperti RoleHRD) tetap ditolak dengan ErrForbidden.

- `go test ./backend/internal/leave/domain` berhasil lolos tanpa kegagalan pada `TestOnlyEmployeesSubmit` lama.
- Pemohon dengan peran `RoleManager` berhasil membuat permohonan dengan status awal `PENDING_SUBSTITUTE_AND_VERIFICATION`.
- Pemohon dengan peran `RoleHRD` ditolak dengan `ErrForbidden`.

```go
func TestNewRequestRolePermissions(t *testing.T) {
	reqEmp, err := NewRequest(rina, day(17), day(19), "Acara", now)
	if err != nil || reqEmp.Status != StatusSubmitted {
		t.Fatalf("employee request failed: %v, status: %v", err, reqEmp.Status)
	}

	reqMgr, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil || reqMgr.Status != StatusPendingSubstituteAndVerification {
		t.Fatalf("manager request failed: %v, status: %v", err, reqMgr.Status)
	}

	hrdUser := Employee{ID: "e-hrd", Name: "HRD User", Role: RoleHRD}
	if _, err := NewRequest(hrdUser, day(17), day(19), "Libur", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HRD, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock in-memory store untuk mendukung peran HRD dan alur penunjukan pengganti serta verifikasi

Perbarui mock `leavetest.Store`: tambahkan pegawai berkedudukan manajer lain (misal `e-manager2`) dan HRD (`e-hrd` dengan role `domain.RoleHRD`). Tambahkan implementasi method `AssignSubstitute(ctx context.Context, id, substituteID string, newStatus string, trace string) error` dan `VerifyLeaveByHRD(ctx context.Context, id, reviewerID, note, newStatus, trace string) error` pada `leavetest.Store` agar dapat digunakan dalam pengujian unit application service dan HTTP handler.

- `leavetest.Store` mengimplementasikan method `AssignSubstitute` dan `VerifyLeaveByHRD`.
- `leavetest.NewStore()` menyediakan entitas pegawai dengan role `domain.RoleHRD` dan minimal dua akun manajer untuk pengujian penunjukan pengganti.
- `go test ./backend/internal/leave/leavetest` dapat dikompilasi tanpa error ketidakcocokan interface.

```go
func (s *Store) AssignSubstitute(_ context.Context, id, substituteID, newStatus, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.SubstituteID = substituteID
	r.Status = newStatus
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) VerifyLeaveByHRD(_ context.Context, id, reviewerID, note, newStatus, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRDReviewerID = reviewerID
	r.HRDReviewNote = note
	r.Status = newStatus
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambahkan unit test alur usecase penunjukan atasan pengganti dan verifikasi HRD

Tambahkan test function baru di service_test.go:
1. `TestManagerSubmitInitiatesPendingSubstituteAndVerification`: memverifikasi pengajuan oleh manajer menghasilkan status `PENDING_SUBSTITUTE_AND_VERIFICATION`.
2. `TestAssignSubstitute`: memverifikasi hanya pemohon manajer yang dapat menunjuk manajer lain (bukan dirinya sendiri) sebagai pengganti (LV-034). Jika verifikasi HRD belum dilakukan, status menjadi `PENDING_VERIFICATION`; jika sudah diverifikasi sebelumnya, status bergabung menjadi `SUBMITTED` (GW-LV-SIAP-JOIN).
3. `TestVerifyLeaveByHRD`: memverifikasi hanya aktor HRD yang dapat melakukan verifikasi, panjang catatan maksimal 300 karakter (menolak jika >300 karakter dengan ErrTooLong). Jika pengganti sudah ditunjuk, status bergabung menjadi `SUBMITTED`.

- `go test ./backend/internal/leave/application` berhasil mengeksekusi semua test case.
- Penunjukan pengganti menolak pengganti dengan ID yang sama dengan pemohon atau bukan manajer.
- Verifikasi HRD menolak catatan yang panjangnya melebihi 300 karakter dengan error yang sesuai.
- Setelah kedua tahapan (LV-034 dan LV-035) selesai, status akhir permintaan menjadi `SUBMITTED`.

```go
func TestAssignSubstituteAndVerifyParallel(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Budi (manajer) mengajukan cuti
	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil || req.Status != domain.StatusPendingSubstituteAndVerification {
		t.Fatalf("manager submit failed: %v, status: %s", err, req.Status)
	}

	// Budi menunjuk manajer lain (LV-034)
	req, err = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-manager2")
	if err != nil || req.Status != domain.StatusPendingVerification {
		t.Fatalf("assign substitute failed: %v, status: %s", err, req.Status)
	}

	// HRD memverifikasi cuti dengan catatan valid (LV-035)
	req, err = svc.VerifyLeave(context.Background(), "e-hrd", req.ID, "Disetujui HRD")
	if err != nil || req.Status != domain.StatusSubmitted {
		t.Fatalf("verify failed: %v, status: %s", err, req.Status)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan endpoint integration test untuk POST /leave-requests/{id}/assign-substitute dan POST /leave-requests/{id}/verify

Tambahkan test case HTTP handler untuk menguji endpoint baru:
1. Pengujian `POST /leave-requests/{id}/assign-substitute`: memastikan aktor mengirim JSON `{"substitute_id":"e-manager2"}`, menghasilkan status HTTP 200 dengan payload permintaan yang diperbarui.
2. Pengujian `POST /leave-requests/{id}/verify`: memastikan aktor HRD mengirim JSON `{"note":"Ok"}`, menghasilkan HTTP 200, dan menolak aktor non-HRD dengan HTTP 403 (ErrForbidden).

- `go test ./backend/internal/leave/adapter/http` lolos tanpa kegagalan.
- Endpoint penunjukan pengganti mengembalikan HTTP 200 saat diberikan data valid.
- Endpoint verifikasi HRD mengembalikan HTTP 200 untuk peran HRD dan HTTP 403 saat diakses oleh karyawan biasa.

```go
func TestAssignSubstituteAndVerifyEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substitute_id":"e-manager2"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != domain.StatusPendingVerification {
		t.Fatalf("assign substitute: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{"note":"Semua sesuai SOP"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != domain.StatusSubmitted {
		t.Fatalf("verify: %d %v", code, body)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-substitute-form.test.tsx

Buat unit test komponen LeaveSubstituteForm

Buat unit test React testing library untuk komponen `LeaveSubstituteForm` (LV-034):
1. Menampilkan dropdown daftar atasan yang tersedia (hanya manager lain, tidak termasuk pemohon).
2. Memanggil `assignSubstitute(actorId, request.id, substituteId)` saat form disubmit dan memanggil callback `onAssigned`.
3. Menampilkan pesan error jika pemanggilan API gagal.

- Test memastikan hanya atasan lain yang muncul pada pilihan atasan pengganti.
- Test memverifikasi fungsi `assignSubstitute` dipanggil dengan parameter `actorId`, `requestId`, dan `substituteId`.
- `npm test` atau `vitest run frontend/features/leave/leave-substitute-form.test.tsx` lolos dengan sukses.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteForm } from "./leave-substitute-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstituteForm", () => {
  const managers = [
    { id: "e-budi", name: "Budi", role: "manager" as const },
    { id: "e-siti", name: "Siti", role: "manager" as const },
  ];
  const req = { id: "r1", employeeId: "e-budi", status: "PENDING_SUBSTITUTE_AND_VERIFICATION" } as api.LeaveRequest;

  it("submits the chosen substitute", async () => {
    const assign = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...req, status: "PENDING_VERIFICATION" });
    const onAssigned = vi.fn();
    render(<LeaveSubstituteForm actorId="e-budi" request={req} managers={managers} onAssigned={onAssigned} />);

    await userEvent.click(screen.getByRole("button", { name: /Tunjuk/i }));
    expect(assign).toHaveBeenCalledWith("e-budi", "r1", "e-siti");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-hrd-verification-panel.test.tsx

Buat unit test komponen LeaveHrdVerificationPanel

Buat unit test React testing library untuk komponen `LeaveHrdVerificationPanel` (LV-035):
1. Menampilkan daftar permohonan yang berstatus `PENDING_SUBSTITUTE_AND_VERIFICATION` atau `PENDING_VERIFICATION`.
2. Memvalidasi bahwa catatan maksimal 300 karakter sebelum disubmit.
3. Memanggil `verifyLeaveRequest(actorId, request.id, note)` saat tombol verifikasi diklik dan memicu callback `onVerified`.

- Daftar permohonan memfilter hanya permohonan cuti yang membutuhkan verifikasi HRD.
- Input catatan membatasi panjang input tidak melebihi 300 karakter.
- Fungsi `verifyLeaveRequest` dipanggil dengan parameter yang benar.
- Pengujian pada file ini lolos tanpa error.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHrdVerificationPanel", () => {
  const req = {
    id: "r1",
    employeeId: "e-budi",
    employeeName: "Budi",
    days: 2,
    status: "PENDING_VERIFICATION" as const,
  } as api.LeaveRequest;

  it("verifies leave request with note", async () => {
    const verify = vi.spyOn(api, "verifyLeaveRequest").mockResolvedValue({ ...req, status: "SUBMITTED" });
    const onVerified = vi.fn();
    render(<LeaveHrdVerificationPanel actorId="e-hrd" requests={[req]} onVerified={onVerified} />);

    await userEvent.type(screen.getByRole("textbox"), "Disetujui HRD");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verify).toHaveBeenCalledWith("e-hrd", "r1", "Disetujui HRD");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak menjelaskan secara rinci status transisi perantara saat salah satu cabang paralel (LV-034 atau LV-035) telah selesai namun cabang lainnya belum selesai sebelum GW-LV-SIAP-JOIN.
- BPMN tidak menjelaskan apakah HRD dapat menolak secara langsung pada tahap verifikasi (LV-035) atau hanya mengisi catatan verifikasi dan meneruskan ke peninjauan berikutnya.
- Apakah atasan yang ditunjuk sebagai atasan pengganti pada tugas LV-034 harus memberikan persetujuan penerimaan tugas pengganti terlebih dahulu sebelum permohonan cuti diproses lebih lanjut, ataukah penunjukan tersebut bersifat mutlak/otomatis berlaku?
- Apakah staf HRD diperbolehkan menolak permohonan cuti atasan pada tugas LV-035, ataukah kewenangan HRD hanya melakukan verifikasi dan membubuhkan catatan konfirmasi?
- Apakah atasan pengganti yang ditunjuk perlu memberikan konfirmasi persetujuan penerimaan tugas sebelum cuti diproses, atau penunjukan berlaku langsung seketika? Pada BPMN saat ini, LV-034 hanya berupa penunjukan satu arah oleh pemohon atasan.
- BPMN tidak mendefinisikan batasan apakah HRD boleh menolak cuti pada tahap verifikasi (LV-035). Implementasi saat ini mengasumsikan HRD hanya melakukan verifikasi dengan catatan opsional/wajib tanpa opsi penolakan langsung (penolakan tetap dilakukan pada tahap tinjauan akhir oleh atasan/approval).
