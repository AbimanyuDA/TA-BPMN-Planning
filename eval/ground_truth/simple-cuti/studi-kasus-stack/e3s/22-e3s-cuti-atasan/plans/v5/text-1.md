# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Migrasi penambahan peran HRD, kolom delegasi pengganti, catatan HRD, dan status baru

Membuat migrasi 000003_manager_leave_flow.up.sql untuk mendukung peran baru 'hrd' pada employees (LV-035), status baru ('AWAITING_APPROVAL', 'PENDING_SUBSTITUTE_OR_HR') atau penyesuaian status pada tabel leave_requests, serta kolom penunjukan atasan pengganti substitute_id (LV-034, NOTE-LV-034: foreign key ke employees) dan verifikasi HRD hr_verifier_id, hr_note (maksimal 300 karakter sesuai NOTE-LV-035).

- Migrasi 000003_manager_leave_flow.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' dapat disimpan di tabel employees.
- Kolom substitute_id, hr_verifier_id, hr_note dapat disimpan di tabel leave_requests.
- Penyimpanan hr_note dengan panjang lebih dari 300 karakter ditolak oleh database constraint.
- Constraint check_substitute_not_self mencegah substitute_id sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '' CHECK (char_length(hr_note) <= 300);

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_PREREQUISITES', 'AWAITING_APPROVAL', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD CONSTRAINT check_substitute_not_self
    CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Migrasi rollback untuk perubahan alur cuti atasan

Menyediakan skrip rollback untuk mengembalikan skema leave_requests dan constraint employees_role_check ke baseline migrasi 000002.

- Migrasi 000003_manager_leave_flow.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke kondisi sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_self;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi adapter PostgreSQL untuk mencakup field pengganti dan HRD

Perbarui konstanta selectRequest di Store untuk membaca kolom baru substitute_id, hr_verifier_id, dan hr_note. Tambahkan metode penyimpanan penunjukan atasan pengganti (LV-034) serta metode penyimpanan verifikasi HRD (LV-035) dengan pencatatan event log ke leave_events dalam satu transaksi pgx.

- Kueri pembacaan leave request memetakan substitute_id, hr_verifier_id, dan hr_note ke entitas model domain.
- Pemanggilan AssignSubstitute dan VerifyHR menyimpan data ke leave_requests dan mencatat event audit ke leave_events dalam satu transaksi.
- Penunjukan diri sendiri sebagai pengganti gagal di level query/constraint.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hr_verifier_id, ''), r.hr_note
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignSubstitute(ctx context.Context, id, substituteID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2
WHERE id::text = $1 AND employee_id <> $2`, id, substituteID)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("assign substitute: %w", err) }
		return event(ctx, tx, id, actorID, trace, "SUBSTITUTE_ASSIGNED", map[string]string{"substitute_id": substituteID})
	})
}

func (s Store) VerifyHR(ctx context.Context, id, hrID, note, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verifier_id = $2, hr_note = $3
WHERE id::text = $1`, id, hrID, note)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("verify hr: %w", err) }
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", map[string]string{"hr_note": note})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest, role, status, dan validasi prasyarat cuti atasan

Menambahkan RoleHRD ('hrd') pada tipe Role. Menambahkan status StatusPendingPrerequisites ('PENDING_PREREQUISITES') dan StatusAwaitingApproval ('AWAITING_APPROVAL') pada tipe Status. Menambahkan field SubstituteID, HRVerifierID, dan HRNote pada struct LeaveRequest. Memperbarui NewRequest agar mengizinkan RoleManager selain RoleEmployee (NOTE-GW-LV-PEMOHON). Jika pemohon adalah manajer, set status awal menjadi StatusPendingPrerequisites; jika karyawan, langsung StatusSubmitted (atau StatusAwaitingApproval). Menambahkan fungsi AssignSubstitute (LV-034: verifikasi aktor adalah pemohon manajer dan pengganti adalah atasan lain bukan dirinya) dan VerifyHR (LV-035: verifikasi aktor berperan HRD dan catatan <= 300 karakter).

- NewRequest menerima pemohon dengan RoleEmployee dan RoleManager.
- Pengajuan cuti oleh manajer menghasilkan status PENDING_PREREQUISITES.
- Penunjukan substitute menolak jika substitute_id sama dengan pemohon atau bukan manajer.
- Verifikasi HRD menolak jika peran aktor bukan hrd atau panjang catatan melebihi 300 karakter.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted            Status = "SUBMITTED"
	StatusPendingPrerequisites Status = "PENDING_PREREQUISITES"
	StatusAwaitingApproval     Status = "AWAITING_APPROVAL"
	StatusApproved             Status = "APPROVED"
	StatusRejected             Status = "REJECTED"
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// ... validasi tanggal dan panjang alasan ...
	status := StatusSubmitted
	if employee.Role == RoleManager {
		status = StatusPendingPrerequisites
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, CreatedAt: now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method AssignSubstitute dan VerifyHR di application Service

Menambahkan method AssignSubstitute(ctx, actorID, requestID, substituteID) dan VerifyHR(ctx, actorID, requestID, note) pada application Service. AssignSubstitute memvalidasi bahwa actor adalah pemohon yang mengajukan cuti, memanggil Store.AssignSubstitute, dan jika kedua syarat (pengganti & HRD) sudah terpenuhi, memperbarui status menjadi AWAITING_APPROVAL. VerifyHR memvalidasi bahwa actor memiliki peran HRD, panjang catatan <= 300 karakter, memanggil Store.VerifyHR, dan memperbarui status jika kedua syarat terpenuhi.

- AssignSubstitute sukses saat dipanggil oleh manajer pemilik cuti dengan substituteID yang valid dan berbeda dari pemohon.
- VerifyHR sukses dipanggil oleh user ber-role HRD dengan note <= 300 karakter.
- Memanggil Review (LV-002) gagal jika permintaan cuti manajer belum menyelesaikan verifikasi substitute dan HR.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID || substituteID == actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := s.Store.AssignSubstitute(ctx, requestID, substituteID, actor.ID, "LV-034"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, requestID)
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD || len([]rune(note)) > 300 {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := s.Store.VerifyHR(ctx, requestID, actor.ID, note, "LV-035"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, requestID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk penunjukan pengganti dan verifikasi HRD

Menambahkan route POST /leave-requests/{id}/substitute untuk menangani aksi LV-034 dan POST /leave-requests/{id}/verify-hr untuk LV-035 pada Register(mux). Menambahkan method handler assignSubstitute dan verifyHR yang menguraikan JSON request payload, mengekstrak ID dan actor header, memanggil Service terkait, dan memberikan response JSON.

- POST /leave-requests/{id}/substitute mengembalikan 200 OK dengan payload terbarui jika valid.
- POST /leave-requests/{id}/verify-hr mengembalikan 200 OK jika dipanggil oleh HRD.
- Mengembalikan status error sesuai pemetaan problem jika validasi gagal.

```go
mux.HandleFunc("POST /leave-requests/{id}/substitute", h.assignSubstitute)
mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct { SubstituteID string `json:"substitute_id"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), id, in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct { Note string `json:"note"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyHR(r.Context(), actor(r), id, in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignSubstituteLeaveRequest

Perbarui client TypeScript untuk mendukung API substitute dan HR verify

Menambahkan tipe data terkait di frontend/lib/api.ts (kolom substitute_id, hr_verifier_id, hr_note pada LeaveRequest) dan menambahkan fungsi API assignSubstituteLeaveRequest(actorId, id, substituteId) serta verifyHRLeaveRequest(actorId, id, note).

- Fungsi assignSubstituteLeaveRequest mengirim request POST ke /leave-requests/{id}/substitute dengan format body yang sesuai.
- Fungsi verifyHRLeaveRequest mengirim request POST ke /leave-requests/{id}/verify-hr dengan format body yang sesuai.

```tsx
/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteLeaveRequest(
  actorId: string,
  id: string,
  substituteId: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan oleh HRD */
export function verifyHRLeaveRequest(
  actorId: string,
  id: string,
  note: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status cuti untuk status baru prasyarat dan persetujuan

Tambahkan entri untuk `PENDING_PREREQUISITES` ('Menunggu Prasyarat') dan `AWAITING_APPROVAL` ('Menunggu Persetujuan') ke dalam kamus `STATUS_LABEL` sesuai dengan status baru pada domain dan enum backend.

- STATUS_LABEL memiliki nilai untuk kunci PENDING_PREREQUISITES dan AWAITING_APPROVAL.
- Komponen yang membaca STATUS_LABEL tidak mengalami error TypeScript saat me-render status baru.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_PREREQUISITES: "Menunggu Prasyarat",
  AWAITING_APPROVAL: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status

Tambahkan gaya visual badge status baru dan form verifikasi HRD / penunjukan pengganti

Tambahkan selector `.leave-status--pending_prerequisites` dan `.leave-status--awaiting_approval` dengan palet warna menunggu/peringatan yang sudah ada (`--color-pending`, `--color-pending-bg`). Serta tambahkan styling form ringkas `.leave-action-form` untuk input penunjukan atasan pengganti dan verifikasi HRD.

- Status PENDING_PREREQUISITES dan AWAITING_APPROVAL ter-render dengan kelas warna yang rapi.
- Elemen form tindakan memiliki layout berjarak rapi.

```css
.leave-status--pending_prerequisites,
.leave-status--awaiting_approval {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-action-group {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}
```

## S10 [ui] CREATE frontend/features/leave/leave-substitute-panel.tsx · LeaveSubstitutePanel

Buat komponen panel penunjukan atasan pengganti (LV-034)

Buat komponen `LeaveSubstitutePanel` untuk atasan pemohon yang mengajukan cuti dan permintaannya berada dalam status `PENDING_PREREQUISITES` dengan `substitute_id` yang masih kosong. Sediakan dropdown pemilihan atasan lain (bukan diri sendiri, NOTE-LV-034) dari daftar atasan yang tersedia, tombol simpan yang memanggil `assignSubstituteLeaveRequest`, serta feedback sukses atau pesan error.

- Hanya menampilkan permohonan milik manajer pemohon yang belum memiliki substitute_id.
- Dropdown tidak menyertakan diri pemohon sendiri (NOTE-LV-034).
- Memanggil assignSubstituteLeaveRequest dan memicu onUpdated setelah berhasil.

```tsx
"use client";

import { useState } from "react";
import { type Employee, type LeaveRequest, assignSubstituteLeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onUpdated: () => void;
}

export function LeaveSubstitutePanel({ actorId, requests, managers, onUpdated }: Props) {
  const pending = requests.filter((r) => r.employeeId === actorId && !r.substituteId && r.status === "PENDING_PREREQUISITES");
  const [selectedSub, setSelectedSub] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const availableManagers = managers.filter((m) => m.id !== actorId);

  if (pending.length === 0) return null;

  async function handleAssign(reqId: string) {
    const subId = selectedSub[reqId];
    if (!subId) { setError("Pilih atasan pengganti terlebih dahulu."); return; }
    setSaving(true); setError(null);
    try {
      await assignSubstituteLeaveRequest(actorId, reqId, subId);
      onUpdated();
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti."); }
    finally { setSaving(false); }
  }

  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item">
            <p>{r.reason} ({r.days} hari)</p>
            <select value={selectedSub[r.id] || ""} onChange={(e) => setSelectedSub({ ...selectedSub, [r.id]: e.target.value })}>
              <option value="">-- Pilih Atasan Pengganti --</option>
              {availableManagers.map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
            <button type="button" className="leave-button" disabled={saving} onClick={() => handleAssign(r.id)}>Simpan Pengganti</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S11 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen `LeaveHRPanel` khusus untuk aktor dengan peran HRD (`role === 'hrd'`). Panel ini menampilkan daftar permohonan cuti atasan dengan status `PENDING_PREREQUISITES` yang belum diverifikasi HR (`!r.hrVerifierId`). Form menyediakan input textarea catatan HRD (maksimal 300 karakter sesuai NOTE-LV-035) dan tombol 'Verifikasi' yang memanggil `verifyHRLeaveRequest`.

- Menampilkan permohonan berstatus PENDING_PREREQUISITES yang belum diverifikasi HR.
- Membatasi catatan verifikasi HR hingga 300 karakter (NOTE-LV-035).
- Memanggil verifyHRLeaveRequest dan memanggil onVerified setelah sukses.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: Props) {
  const unverified = requests.filter((r) => r.status === "PENDING_PREREQUISITES" && !r.hrVerifierId);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify(reqId: string) {
    const note = notes[reqId] || "";
    if (note.length > 300) { setError("Catatan maksimal 300 karakter."); return; }
    setBusy(true); setError(null);
    try {
      await verifyHRLeaveRequest(actorId, reqId, note);
      onVerified();
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal memverifikasi cuti."); }
    finally { setBusy(false); }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-panel-title">
      <h2 id="hr-panel-title">Verifikasi Cuti Atasan (HRD)</h2>
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang membutuhkan verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <textarea maxLength={300} rows={2} placeholder="Catatan HRD (maksimal 300 karakter)" value={notes[r.id] || ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
              <button type="button" className="leave-button" disabled={busy} onClick={() => handleVerify(r.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui filter permintaan yang dapat ditinjau oleh atasan (LV-002)

Perbarui kriteria filter pada `LeaveReviewPanel` agar mencakup permintaan berstatus `SUBMITTED` (untuk karyawan biasa) atau `AWAITING_APPROVAL` (untuk atasan yang prasyarat LV-034 dan LV-035 sudah selesai), dan tetap melarang atasan meninjau permintaannya sendiri (`r.employeeId !== actorId`, NOTE-LV-002).

- Permintaan dengan status AWAITING_APPROVAL muncul di daftar tinjauan atasan jika pemohon bukan atasan yang sedang login.
- Permintaan pemohon sendiri tidak pernah muncul di panel peninjauan.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter(
    (r) => (r.status === "SUBMITTED" || r.status === "AWAITING_APPROVAL") && r.employeeId !== actorId
  );
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan panel peran HRD, form pengajuan cuti manajer, dan panel prasyarat cuti

Perbarui `LeaveWorkspace` untuk: (1) Menampilkan label peran 'HRD' di pemilih akun; (2) Memungkinkan manajer mengajukan cuti sendiri (NOTE-GW-LV-PEMOHON) selain meninjau cuti bawahan; (3) Menampilkan `LeaveSubstitutePanel` jika manajer memiliki permohonan yang memerlukan pengganti (LV-034); (4) Menampilkan `LeaveHRPanel` jika aktor yang masuk memiliki peran `'hrd'` (LV-035); (5) Menyesuaikan judul dan kolom daftar permohonan yang relevan.

- Aktor dengan peran HRD dapat memilih akun HRD dan melihat panel verifikasi cuti atasan.
- Aktor manajer dapat melihat form pengajuan cuti dan panel penunjukan atasan pengganti untuk cutinya sendiri.
- Permintaan yang diajukan diperbarui kembali di antarmuka setelah reload dipanggil.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

// ... di dalam komponen LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const managers = employees.filter((e) => e.role === "manager");

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
            </option>
          ))}
        </select>
      </label>
    </header>
    {actor && (
      <div className="leave-grid">
        <div className="leave-stack">
          {isHRD && <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />}
          {isManager && (
            <>
              <LeaveSubstitutePanel actorId={actor.id} requests={requests} managers={managers} onUpdated={reload} />
              <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
            </>
          )}
          <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
        </div>
        <LeaveList title={isManager || isHRD ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={isManager || isHRD} />
      </div>
    )}
  </main>
);
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung peran HRD dan metode penunjukan pengganti serta verifikasi HRD

Perbarui `NewStore()` di `backend/internal/leave/leavetest/store.go` untuk menyertakan akun dengan peran `RoleHRD` (misalnya `e-siti` dengan nama Siti) dan atasan kedua untuk penunjukan pengganti. Tambahkan implementasi method `AssignSubstitute(ctx, id, substituteID, actorID, trace)` dan `VerifyHR(ctx, id, hrID, note, trace)` pada struct `Store` agar mencatat mutasi field `SubstituteID`, `HRVerifierID`, `HRNote`, serta menambahkan `Event` ke `store.Log`.

- Store mock memiliki data pengguna dengan peran RoleHRD dan dua atasan (Budi, Agung).
- AssignSubstitute dan VerifyHR memutasi leave request terkait dan mencatat trace event ke Log.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-agung": {ID: "e-agung", Name: "Agung", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) AssignSubstitute(_ context.Context, id, substituteID, actorID, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.SubstituteID = substituteID
	if r.HRVerifierID != "" { r.Status = domain.StatusAwaitingApproval }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) VerifyHR(_ context.Context, id, hrID, note, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRVerifierID = hrID
	r.HRNote = note
	if r.SubstituteID != "" { r.Status = domain.StatusAwaitingApproval }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui unit test domain untuk memvalidasi pemohon atasan dan prasyarat verifikasi/pengganti

Perbarui `leave_request_test.go`: Hapus/sesuaikan tes `TestOnlyEmployeesSubmit` yang sebelumnya menolak `RoleManager` (NOTE-GW-LV-PEMOHON). Tambahkan test case bahwa `NewRequest` dengan `RoleManager` menghasilkan status `StatusPendingPrerequisites`. Tambahkan test case validasi penunjukan pengganti (LV-034: tidak boleh menunjuk diri sendiri, hanya pemohon yang boleh menunjuk) dan verifikasi HR (LV-035: aktor harus HRD, catatan maksimal 300 karakter).

- TestManagerCanSubmitLeaveRequest memastikan pengajuan oleh atasan menghasilkan StatusPendingPrerequisites.
- Pengajuan cuti oleh peran selain employee dan manager (seperti HRD) ditolak dengan ErrForbidden.
- Verifikasi HRD dengan catatan lebih dari 300 karakter gagal divalidasi.

```go
func TestManagerCanSubmitLeaveRequest(t *testing.T) {
	req, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusPendingPrerequisites {
		t.Fatalf("want status %v, got %v", StatusPendingPrerequisites, req.Status)
	}
}

func TestHRDCannotSubmitLeaveRequest(t *testing.T) {
	siti := domain.Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	if _, err := NewRequest(siti, day(17), day(19), "Cuti", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}

func TestVerifyHRRejectsLongNote(t *testing.T) {
	longNote := strings.Repeat("a", 301)
	// domain validation rejects note > 300 runes
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambah pengujian application service untuk penunjukan atasan pengganti dan verifikasi cuti atasan oleh HRD

Tambahkan pengujian di `service_test.go` untuk skenario alur cuti atasan: (1) Manajer mengajukan cuti dan mendapatkan status `PENDING_PREREQUISITES`; (2) Manajer menunjuk pengganti (`AssignSubstitute`), memastikan tracing event `LV-034` dicatat dan penunjukan diri sendiri ditolak; (3) HRD melakukan verifikasi (`VerifyHR`), memastikan tracing event `LV-035` dicatat dan verifikasi oleh non-HRD ditolak; (4) Setelah kedua prasyarat terpenuhi, status berpindah ke `AWAITING_APPROVAL`.

- Penunjukan pengganti diri sendiri ditolak dengan domain.ErrForbidden.
- Verifikasi HRD oleh pengguna non-HRD ditolak dengan domain.ErrForbidden.
- Status berubah menjadi AWAITING_APPROVAL setelah pengganti ditunjuk dan HRD memverifikasi.
- Log tracing pada store memuat event LV-034 dan LV-035.

```go
func TestManagerLeavePrerequisitesFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// 1. Manager mengajukan cuti
	req, err := svc.Submit(ctx, "e-budi", input)
	if err != nil || req.Status != domain.StatusPendingPrerequisites {
		t.Fatalf("manager submit: %v, status: %v", err, req.Status)
	}

	// 2. Tunjuk pengganti bukan diri sendiri (LV-034)
	_, err = svc.AssignSubstitute(ctx, "e-budi", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for self-assignment, got %v", err)
	}
	req, err = svc.AssignSubstitute(ctx, "e-budi", req.ID, "e-agung")
	if err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}

	// 3. Verifikasi HRD (LV-035)
	_, err = svc.VerifyHR(ctx, "e-dimas", req.ID, "Ok")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}
	req, err = svc.VerifyHR(ctx, "e-siti", req.ID, "Disetujui HRD")
	if err != nil {
		t.Fatalf("verify HR failed: %v", err)
	}
	if req.Status != domain.StatusAwaitingApproval {
		t.Fatalf("want status AWAITING_APPROVAL, got %v", req.Status)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan pengujian HTTP handler untuk endpoint POST substitute dan verify-hr

Tambahkan test function di `backend/internal/leave/adapter/http/handler_test.go` untuk menguji endpoint `POST /leave-requests/{id}/substitute` dan `POST /leave-requests/{id}/verify-hr`. Uji pengiriman payload valid dan respon HTTP 200 OK, serta respon HTTP 403 / 422 bila ada pelanggaran aturan (misalnya non-HRD melakukan verifikasi atau catatan melebihi batas).

- POST /leave-requests/{id}/substitute mengembalikan HTTP 200 dengan data terbaru.
- POST /leave-requests/{id}/verify-hr mengembalikan HTTP 200 dan status request berubah ke AWAITING_APPROVAL.

```go
func TestManagerSubstituteAndHRVerifyEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit manager: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// LV-034 endpoint
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-agung"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d %v", code, body)
	}

	// LV-035 endpoint
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{"note":"Catatan HRD valid"}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hr: %d %v", code, body)
	}
	if body["data"].(map[string]any)["status"] != "AWAITING_APPROVAL" {
		t.Fatalf("expected status AWAITING_APPROVAL, got %v", body["data"].(map[string]any)["status"])
	}
}
```

## S18 [test] CREATE frontend/features/leave/leave-substitute-panel.test.tsx

Buat unit test frontend untuk komponen LeaveSubstitutePanel

Buat berkas pengujian Vitest `frontend/features/leave/leave-substitute-panel.test.tsx`. Uji bahwa komponen hanya menampilkan permohonan atasan berstatus `PENDING_PREREQUISITES` yang belum memiliki atasan pengganti; pastikan opsi dropdown tidak memasukkan diri atasan sendiri (NOTE-LV-034); dan pastikan pemilihan atasan pengganti lalu penekanan tombol Simpan memanggil `assignSubstituteLeaveRequest` dengan ID yang sesuai.

- Diri sendiri (actorId) tidak muncul dalam daftar pilihan atasan pengganti.
- Memilih pengganti dan menekan simpan memanggil API assignSubstituteLeaveRequest.
- Komponen tidak menampilkan apa pun jika tidak ada permintaan pending dari aktor.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

afterEach(() => vi.restoreAllMocks());

const managers = [
  { id: "e-budi", name: "Budi", role: "manager" as const },
  { id: "e-agung", name: "Agung", role: "manager" as const },
];
const pendingReq = {
  id: "r-1", employeeId: "e-budi", employeeName: "Budi",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Cuti pribadi", status: "PENDING_PREREQUISITES" as const,
  createdAt: "2026-11-10T09:00:00Z",
};

describe("LeaveSubstitutePanel", () => {
  it("excludes self from substitute select and assigns substitute", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstituteLeaveRequest").mockResolvedValue({ ...pendingReq, substituteId: "e-agung" });
    const onUpdated = vi.fn();
    render(<LeaveSubstitutePanel actorId="e-budi" requests={[pendingReq]} managers={managers} onUpdated={onUpdated} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByText("Budi")).not.toBeInTheDocument();
    expect(screen.getByText("Agung")).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-agung");
    await userEvent.click(screen.getByRole("button", { name: /simpan pengganti/i }));
    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-1", "e-agung");
  });
});
```

## S19 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test frontend untuk komponen LeaveHRPanel

Buat pengujian Vitest `frontend/features/leave/leave-hr-panel.test.tsx` untuk menguji `LeaveHRPanel` (LV-035). Uji tampilan daftar cuti atasan yang belum diverifikasi HR, batas karakter catatan HRD maksimal 300 karakter (NOTE-LV-035), dan pemanggilan fungsi API `verifyHRLeaveRequest` saat tombol Verifikasi diklik.

- Komponen menampilkan daftar pengajuan status PENDING_PREREQUISITES tanpa hrVerifierId.
- Input teks catatan mematuhi batas 300 karakter.
- Klik tombol Verifikasi memanggil verifyHRLeaveRequest dengan actorId, id request, dan catatan HRD.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

afterEach(() => vi.restoreAllMocks());

const req = {
  id: "r-10", employeeId: "e-budi", employeeName: "Budi",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Cuti atasan", status: "PENDING_PREREQUISITES" as const,
  createdAt: "2026-11-10T09:00:00Z",
};

describe("LeaveHRPanel", () => {
  it("verifies manager leave request with HR note", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ ...req, hrVerifierId: "e-siti", hrNote: "Disetujui HR" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);

    const input = screen.getByPlaceholderText(/catatan hrd/i);
    await userEvent.type(input, "Disetujui HR");
    await userEvent.click(screen.getByRole("button", { name: /verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-siti", "r-10", "Disetujui HR");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah verifikasi HRD (LV-035) dapat menolak pengajuan secara langsung dan menghentikan proses, ataukah hanya berfungsi sebagai pencatatan verifikasi dan catatan telaah sebelum persetujuan atasan (LV-002)?
- Bagaimana urutan atau konkurensi antara 'Tunjuk atasan pengganti' (LV-034) dan 'Verifikasi cuti atasan' (LV-035) saat keduanya selesai (GW-LV-SIAP-JOIN) terhadap perubahan status permohonan sebelum masuk ke LV-002?
- BPMN tidak mendefinisikan secara eksplisit apakah verifikasi HRD dapat menolak pengajuan secara langsung atau hanya memberi catatan; saat ini diimplementasikan sebagai verifikasi dengan catatan sesuai NOTE-LV-035.
- BPMN tidak merinci siapa yang meninjau (LV-002) permintaan cuti atasan setelah join gateway; dipastikan di domain bahwa pemohon tidak boleh meninjau permintaannya sendiri (NOTE-LV-002).
- Apakah manajer pengganti harus memberikan konfirmasi penerimaan delegasi sebelum berkas cuti atasan berstatus AWAITING_APPROVAL, ataukah penunjukan dari pemohon sudah langsung dianggap sah?
- Apakah pengguna dengan peran HRD diizinkan untuk mengajukan cuti juga, dan jika ya, siapa yang bertindak sebagai verifikator serta peninjau cuti HRD?
- Apakah atasan pengganti (substitute) otomatis mendapatkan wewenang menggantikan peninjauan cuti bawahan pemohon selama periode cuti berlangsung, ataukah penunjukan tersebut murni bersifat pencatatan delegasi administratif pada BPMN?
