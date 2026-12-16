# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Migrasi skema database untuk mendukung peran HRD dan alur cuti atasan

Menambahkan nilai peran 'hr' ke dalam batasan tabel `employees`. Menambahkan kolom pada tabel `leave_requests`: `delegate_id` (merujuk ke `employees(id)` untuk atasan pengganti pada LV-034), `hr_verifier_id` (merujuk ke `employees(id)` untuk verifikator HRD pada LV-035), `hr_note` (catatan HRD, maksimal 300 karakter), serta `hr_verified_at` (waktu verifikasi). Memperbarui batasan status `leave_requests` jika diperlukan alur verifikasi antara atau tetap mempertahankan status yang relevan.

- Migrasi 000003_manager_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Role 'hr' dapat disimpan di tabel employees.
- Kolom delegate_id, hr_verifier_id, hr_note, dan hr_verified_at tersedia pada tabel leave_requests.
- Penyimpanan hr_note yang lebih dari 300 karakter ditolak oleh database constraint.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_hr_note_length CHECK (char_length(hr_note) <= 300);

```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Rollback migrasi alur cuti atasan dan peran HRD

Menghapus kolom `delegate_id`, `hr_verifier_id`, `hr_note`, `hr_verified_at` beserta batasan `check_hr_note_length` dari tabel `leave_requests`. Mengembalikan batasan peran pada tabel `employees` ke 'employee' dan 'manager'.

- Migrasi 000003_manager_leave_flow.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests dan employees ke kondisi semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hr_note_length,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL di Store untuk membaca dan menulis data delegasi serta verifikasi HRD

Perbarui `selectRequest` konstanta untuk membaca `delegate_id`, `hr_verifier_id`, `hr_note`, dan `hr_verified_at`. Tambahkan method pada `Store` untuk mencatat penunjukan pengganti (`SetDelegate` untuk LV-034) dan pencatatan verifikasi HRD (`VerifyHR` untuk LV-035) beserta pencatatan ke `leave_events` di dalam transaksi database.

- selectRequest memuat nilai delegasi dan verifikasi HRD dari basis data.
- SetDelegate memperbarui delegate_id pada permintaan cuti dan mencatat entri leave_events dalam satu transaksi.
- VerifyHR memperbarui hr_verifier_id, hr_note, hr_verified_at dan mencatat entri leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.delegate_id, ''), COALESCE(r.hr_verifier_id, ''), r.hr_note, r.hr_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SetDelegate(ctx context.Context, reqID, delegateID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET delegate_id = $2 WHERE id::text = $1`, reqID, delegateID)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("set delegate: %w", err) }
		return event(ctx, tx, reqID, actorID, trace, "DELEGATE_ASSIGNED", map[string]string{"delegate_id": delegateID})
	})
}

func (s Store) VerifyHR(ctx context.Context, reqID, hrID, note, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET hr_verifier_id = $2, hr_note = $3, hr_verified_at = NOW() WHERE id::text = $1`, reqID, hrID, note)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("verify hr: %w", err) }
		return event(ctx, tx, reqID, hrID, trace, "HR_VERIFIED", map[string]string{"hr_note": note})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui aturan pembuatan permintaan cuti dan entitas LeaveRequest untuk atasan dan HRD

Perbarui definisi peran (tambahkan RoleHR = 'hr') dan perbarui NewRequest agar membolehkan karyawan dengan peran RoleEmployee maupun RoleManager untuk mengajukan cuti (sesuai gateway GW-LV-PEMOHON dan anotasi NOTE-GW-LV-PEMOHON). Tambahkan field baru pada LeaveRequest: DelegateID (string), HRVerifierID (string), HRNote (string), dan HRVerifiedAt (*time.Time). Tambahkan fungsi domain untuk validasi penunjukan atasan pengganti (LV-034): penunjuk harus pemohon cuti yang berperan manager, pengganti harus manager dan tidak boleh dirinya sendiri. Tambahkan fungsi domain untuk verifikasi HRD (LV-035): pemverifikasi harus berperan hr, panjang catatan HRD maksimal 300 karakter.

- NewRequest berhasil membuat permintaan cuti ketika Employee memiliki peran 'manager' maupun 'employee'.
- Pengguna dengan peran selain 'employee' dan 'manager' (misalnya 'hr') ditolak dengan ErrForbidden saat memanggil NewRequest.
- Struct LeaveRequest memuat field DelegateID, HRVerifierID, HRNote, dan HRVerifiedAt.

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHR       = "hr"
	MaxHRNoteLength = 300
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	Status       Status
	ReviewerID   string
	ReviewNote   string
	DelegateID   string
	HRVerifierID string
	HRNote       string
	HRVerifiedAt *time.Time
	CreatedAt    time.Time
	DecidedAt    *time.Time
}

func NewRequest(emp Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if emp.Role != RoleEmployee && emp.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	return LeaveRequest{EmployeeID: emp.ID, EmployeeName: emp.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method AssignDelegate dan VerifyHR pada usecase Service

Tambahkan method AssignDelegate(ctx context.Context, actorID, reqID, delegateID string) (domain.LeaveRequest, error) untuk mengeksekusi langkah LV-034: memverifikasi bahwa actor adalah pemohon cuti dan merupakan manager, delegateID adalah manager yang berbeda dengan actor, dan memanggil s.Store.SetDelegate. Tambahkan method VerifyHR(ctx context.Context, actorID, reqID, note string) (domain.LeaveRequest, error) untuk LV-035: memverifikasi bahwa actor berstatus peran 'hr', panjang note <= 300 karakter, dan memanggil s.Store.VerifyHR.

- AssignDelegate menolak jika actorID bukan pembuat permintaan atau bukan manager.
- AssignDelegate menolak jika delegateID sama dengan actorID atau delegate bukan manager.
- VerifyHR menolak jika actor bukan berstatus peran 'hr' atau note melebihi 300 karakter.
- Pemanggilan sukses menyimpan perubahan delegasi dan verifikasi HR melalui store.

```go
type AssignDelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

type VerifyHRInput struct {
	Note string `json:"note"`
}

func (s Service) AssignDelegate(ctx context.Context, actorID, reqID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	if actor.ID == delegateID { return errors.New("cannot delegate to self") }
	delegate, err := s.actor(ctx, delegateID)
	if err != nil { return err }
	if delegate.Role != domain.RoleManager { return errors.New("delegate must be a manager") }
	return s.Store.SetDelegate(ctx, reqID, delegateID, actorID, "ASSIGN_DELEGATE")
}

func (s Service) VerifyHR(ctx context.Context, actorID, reqID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHR { return domain.ErrForbidden }
	if len([]rune(note)) > domain.MaxHRNoteLength { return errors.New("note too long") }
	return s.Store.VerifyHR(ctx, reqID, actorID, note, "HR_VERIFY")
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Tambahkan endpoint HTTP untuk penunjukan atasan pengganti dan verifikasi HRD

Daftarkan dua endpoint baru pada Handler.Register: POST /leave-requests/{id}/delegate (ditangani oleh h.assignDelegate untuk LV-034) dan POST /leave-requests/{id}/verify-hr (ditangani oleh h.verifyHR untuk LV-035). Implementasikan handler helper decode dan eksekusi usecase Service.AssignDelegate dan Service.VerifyHR dengan format response JSON baku.

- Endpoint POST /leave-requests/{id}/delegate berhasil memproses input delegate_id dan mengembalikan HTTP 200.
- Endpoint POST /leave-requests/{id}/verify-hr berhasil memproses input note dan mengembalikan HTTP 200.
- Request dengan payload tidak valid mengembalikan status 400 Bad Request.

```go
mux.HandleFunc("POST /leave-requests/{id}/delegate", h.assignDelegate)
mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	var in application.AssignDelegateInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignDelegate(r.Context(), actor(r), reqID, in.DelegateID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "OK"})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	var in application.VerifyHRInput
	if !decode(w, r, &in) { return }
	if err := h.Service.VerifyHR(r.Context(), actor(r), reqID, in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "OK"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignDelegate

Tambahkan fungsi client API frontend untuk menunjuk pengganti dan verifikasi HRD

Perbarui interface LeaveRequest di TypeScript untuk menyertakan properti opsional/nullable: delegate_id, hr_verifier_id, hr_note, dan hr_verified_at. Tambahkan fungsi client `assignDelegate(actorId: string, id: string, delegateId: string): Promise<void>` dan `verifyHRLeaveRequest(actorId: string, id: string, note: string): Promise<void>`.

- Tipe LeaveRequest di TypeScript memiliki field delegate_id, hr_verifier_id, hr_note, dan hr_verified_at.
- Fungsi assignDelegate memanggil endpoint POST /leave-requests/${id}/delegate dengan header actorId yang sesuai.
- Fungsi verifyHRLeaveRequest memanggil endpoint POST /leave-requests/${id}/verify-hr dengan payload note.

```tsx
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  reviewer_id?: string;
  review_note?: string;
  delegate_id?: string;
  hr_verifier_id?: string;
  hr_note?: string;
  hr_verified_at?: string | null;
  created_at: string;
  decided_at?: string | null;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignDelegate(actorId: string, id: string, delegateId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}

/** LV-035 Verifikasi cuti atasan oleh HRD */
export function verifyHRLeaveRequest(actorId: string, id: string, note: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-delegate-modal.tsx · LeaveDelegateModal

Buat komponen modal atau dialog penunjukan atasan pengganti (LV-034)

Buat komponen formulir `LeaveDelegateModal` untuk langkah LV-034 'Tunjuk atasan pengganti'. Komponen ini menerima daftar karyawan `employees`, ID aktor pemohon `actorId`, ID pengajuan cuti `requestId`, callback `onAssigned`, dan callback `onClose`. Formulir menampilkan pilihan atasan pengganti dari daftar karyawan yang memiliki peran 'manager' dan bukan aktor saat ini (sesuai aturan NOTE-LV-034: 'Atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti, bukan dirinya'). Saat formulir dikirimkan, panggil `assignDelegate(actorId, requestId, delegateId)` dari `frontend/lib/api.ts` dan tangani error.

- Hanya manajer selain aktor sendiri yang muncul dalam opsi pilihan pengganti.
- Mengirim payload ke endpoint penunjukan pengganti melalui client function `assignDelegate`.
- Menampilkan pesan kesalahan jika pengiriman gagal atau jika belum ada atasan pengganti yang dipilih.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { type Employee, assignDelegate, APIError } from "@/lib/api";

interface LeaveDelegateModalProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onAssigned: () => void;
  onClose: () => void;
}

export function LeaveDelegateModal({ actorId, requestId, employees, onAssigned, onClose }: LeaveDelegateModalProps) {
  const eligibleManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
  const [delegateId, setDelegateId] = useState(eligibleManagers[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!delegateId) {
      setError("Pilih atasan pengganti terlebih dahulu.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await assignDelegate(actorId, requestId, delegateId);
      onAssigned();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="delegate-modal-title">
      <div className="leave-card leave-modal">
        <h2 id="delegate-modal-title">Tunjuk Atasan Pengganti</h2>
        <p className="leave-muted">Pilih atasan lain yang akan menggantikan tugas Anda selama cuti.</p>
        <form onSubmit={submit} className="leave-form">
          <label>
            Atasan Pengganti
            <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} required>
              {eligibleManagers.map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
          </label>
          {error && <p className="leave-error" role="alert">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={busy}>Batal</button>
            <button type="submit" className="leave-button" disabled={busy || !delegateId}>{busy ? "Menyimpan..." : "Tunjuk Pengganti"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen `LeaveHRPanel` untuk langkah LV-035 'Verifikasi cuti atasan'. Komponen ini menampilkan daftar cuti yang diajukan oleh karyawan berperan atasan (`manager`) yang belum diverifikasi HR (`!request.hr_verified_at`). Setiap item menyediakan input textarea catatan HRD dengan batas maksimal 300 karakter (sesuai NOTE-LV-035: 'Dilakukan oleh pengguna berperan HRD. HRD boleh menulis catatan, paling banyak 300 karakter'). Menjalankan verifikasi dengan memanggil `verifyHRLeaveRequest(actorId, request.id, note)` dari client API.

- Panel hanya menampilkan pengajuan cuti yang belum diverifikasi HR (`!r.hr_verified_at`).
- Formulir membatasi input catatan HR maksimal 300 karakter sesuai NOTE-LV-035.
- Memanggil client API `verifyHRLeaveRequest` dan menyegarkan data melalui callback `onVerified` saat berhasil.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pendingHR = requests.filter((r) => !r.hr_verified_at && r.status === "SUBMITTED");

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi Cuti Atasan (HRD)</h2>
      {pendingHR.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan cuti atasan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHR.map((req) => (
            <HRVerifyItem key={req.id} actorId={actorId} request={req} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function HRVerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState(request.hr_note || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function verify() {
    setError(null);
    if (note.length > 300) {
      setError("Catatan HRD maksimal 300 karakter.");
      return;
    }
    setBusy(true);
    try {
      await verifyHRLeaveRequest(actorId, request.id, note);
      onVerified();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi gagal disimpan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employee_name} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.start_date, request.end_date)}</p>
        <p>{request.reason}</p>
        {request.delegate_id && <p className="leave-muted">Pengganti ID: {request.delegate_id}</p>}
      </div>
      <label htmlFor={`hr-note-${request.id}`} className="leave-review__note">
        Catatan HRD (opsional, maks 300 karakter)
      </label>
      <textarea
        id={`hr-note-${request.id}`}
        rows={2}
        maxLength={300}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="button" className="leave-button" onClick={verify} disabled={busy}>
        {busy ? "Memproses..." : "Verifikasi HRD"}
      </button>
    </li>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel LeaveList untuk menampilkan kolom pengganti dan catatan HRD

Perbarui komponen `LeaveList` untuk menampilkan kolom 'Pengganti' dan 'Verifikasi HRD' atau catatan HRD pada tabel pengajuan cuti, serta perbarui pembacaan properti objek `LeaveRequest` (mendukung casing `employee_name`/`employeeName`, `start_date`/`startDate`, `review_note`/`reviewNote`, `delegate_id`, `hr_note`). Jika pengguna yang sedang melihat adalah atasan pemohon yang belum menunjuk pengganti (`!r.delegate_id`), sediakan tombol aksi untuk membuka modal penunjukan pengganti.

- Kolom 'Pengganti' dan 'Catatan' menampilkan informasi penunjukan pengganti (`delegate_id`) dan catatan evaluasi/HRD.
- Menyediakan tombol pemicu 'Tunjuk Pengganti' bagi pemohon jika pengajuannya belum memiliki delegasi.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  onAssignDelegate?: (requestId: string) => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, onAssignDelegate }: LeaveListProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {requests.length === 0 ? (
        <p className="leave-muted">Belum ada permintaan cuti.</p>
      ) : (
        <div className="leave-table-wrap">
          <table className="leave-table">
            <thead>
              <tr>
                {showEmployee && <th scope="col">Karyawan</th>}
                <th scope="col">Tanggal</th>
                <th scope="col">Hari</th>
                <th scope="col">Status</th>
                <th scope="col">Pengganti</th>
                <th scope="col">Catatan</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((r) => {
                const needsDelegate = !r.delegate_id && (r.employee_id === actorId || (r as any).employeeId === actorId);
                return (
                  <tr key={r.id}>
                    {showEmployee && <td>{r.employee_name || (r as any).employeeName}</td>}
                    <td>{formatRange(r.start_date || (r as any).startDate, r.end_date || (r as any).endDate)}</td>
                    <td>{r.days}</td>
                    <td>
                      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                        {STATUS_LABEL[r.status as keyof typeof STATUS_LABEL] || r.status}
                      </span>
                    </td>
                    <td>
                      {r.delegate_id ? (
                        <span>{r.delegate_id}</span>
                      ) : needsDelegate && onAssignDelegate ? (
                        <button type="button" className="leave-button-link" onClick={() => onAssignDelegate(r.id)}>
                          Tunjuk Pengganti
                        </button>
                      ) : (
                        <span className="leave-muted">—</span>
                      )}
                    </td>
                    <td className="leave-muted">
                      {r.review_note || (r as any).reviewNote || r.hr_note || "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan alur pengajuan atasan

Perbarui halaman utama `LeaveWorkspace` untuk: (1) mendukung opsi dropdown peran HRD (`e.role === 'hr' ? 'HRD' : e.role === 'manager' ? 'Atasan' : 'Karyawan'`); (2) mengizinkan atasan (`manager`) untuk mengajukan cuti dengan menampilkan `LeaveRequestForm` di samping `LeaveReviewPanel` atau menambahkan tab/toggle pengajuan cuti bagi atasan (sesuai gateway GW-LV-PEMOHON & NOTE-GW-LV-PEMOHON: 'Atasan juga boleh mengajukan cuti'); (3) merender komponen `LeaveHRPanel` jika aktor yang aktif adalah HRD (`actor.role === 'hr'`); (4) mengintegrasikan `LeaveDelegateModal` saat atasan perlu menunjuk pengganti untuk cuti yang diajukannya.

- Dropdown 'Masuk sebagai' menampilkan opsi pengguna dengan label peran HRD, Atasan, dan Karyawan.
- Jika aktor aktif adalah HRD, komponen `LeaveHRPanel` ditampilkan.
- Jika aktor aktif adalah Atasan, formulir pengajuan cuti (`LeaveRequestForm`) dan panel tinjauan (`LeaveReviewPanel`) keduanya dapat diakses.
- Modal penunjukan delegasi dapat dibuka dan ditutup setelah delegasi berhasil disimpan.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { LeaveDelegateModal } from "./leave-delegate-modal";

export function LeaveWorkspace() {
  // ... state declarations ...
  const [delegateTargetId, setDelegateTargetId] = useState<string | null>(null);
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHR = actor?.role === "hr";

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
                {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hr" ? "HRD" : "Karyawan"})
              </option>
            ))}
          </select>
        </label>
      </header>

      {actor && (
        <div className="leave-grid">
          {isHR ? (
            <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />
          ) : isManager ? (
            <div className="leave-stack">
              <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
              <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
            </div>
          ) : (
            <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
          )}
          <LeaveList
            title={isHR ? "Semua pengajuan cuti" : isManager ? "Semua permintaan" : "Permintaan saya"}
            requests={requests}
            showEmployee={isManager || isHR}
            actorId={actor.id}
            onAssignDelegate={(reqId) => setDelegateTargetId(reqId)}
          />
        </div>
      )}

      {delegateTargetId && (
        <LeaveDelegateModal
          actorId={actor!.id}
          requestId={delegateTargetId}
          employees={employees}
          onAssigned={() => { setDelegateTargetId(null); reload(); }}
          onClose={() => setDelegateTargetId(null)}
        />
      )}
    </main>
  );
}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk tata letak stack, modal delegasi, dan tombol link

Tambahkan selector kelas CSS baru pada `frontend/features/leave/leave.css`:
1. `.leave-stack`: tumpukan layout vertikal fleksibel (`display: flex; flex-direction: column; gap: 24px;`).
2. `.leave-modal-backdrop` & `.leave-modal`: backdrop gelap transparan dan kartu modal di tengah layar untuk dialog penunjukan atasan pengganti.
3. `.leave-modal__actions`: pembungkus tombol aksi modal dengan penjajaran kanan.
4. `.leave-button--secondary`: gaya tombol alternatif (batal/sekunder) menggunakan border dan warna latar lembut.
5. `.leave-button-link`: tombol dengan gaya teks bergaris bawah untuk aksi langsung pada baris tabel.

- Modal backdrop menutupi layar dengan overlay semi-transparan.
- Komponen kartu modal tampil rapi di tengah viewport.
- Tombol aksi sekunder dan link tabel sesuai dengan tema desain Simple Cuti.

```css
.leave-stack {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 50;
}

.leave-modal {
  max-width: 480px;
  width: 100%;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}

.leave-button--secondary {
  background: transparent;
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.leave-button--secondary:hover {
  background: var(--color-line);
}

.leave-button-link {
  background: none;
  border: none;
  padding: 0;
  color: var(--color-accent);
  text-decoration: underline;
  cursor: pointer;
  font-size: 0.875rem;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui unit test domain untuk mengizinkan peran atasan dan menguji validasi delegasi serta verifikasi HRD

Perbarui pengujian TestOnlyEmployeesSubmit karena sekarang pemohon dengan peran manager diizinkan mengajukan cuti (GW-LV-PEMOHON). Tambahkan test case untuk memastikan NewRequest berhasil untuk peran RoleManager dan gagal untuk peran RoleHR. Tambahkan unit test untuk validasi penunjukan atasan pengganti (LV-034): penunjuk harus atasan pemohon, pengganti tidak boleh diri sendiri, pengganti harus manajer. Tambahkan unit test untuk verifikasi HRD (LV-035): pemverifikasi harus HRD dan catatan tidak boleh melebihi batas 300 karakter.

- Test `TestManagersCanAlsoSubmit` lulus memvalidasi peran manager dapat mengajukan permohonan cuti
- Pemohon dengan peran HR ditolak dengan `ErrForbidden`

```go
func TestManagersCanAlsoSubmit(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("manager submit should succeed: %v", err)
	}
	if got.EmployeeID != budi.ID {
		t.Fatalf("want budi ID, got %s", got.EmployeeID)
	}
	hr := Employee{ID: "e-siti", Name: "Siti", Role: RoleHR}
	if _, err := NewRequest(hr, day(17), day(19), "Cuti liburan", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HR, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock in-memory store untuk mendukung peran HRD, method SetDelegate, dan VerifyHR

Perbarui `NewStore` untuk menyertakan karyawan contoh dengan peran `RoleHR` (misalnya `e-siti` sebagai HRD) dan atasan kedua (misalnya `e-joko` sebagai manager) agar skenario delegasi antar atasan dapat diuji. Tambahkan implementasi method `SetDelegate(ctx context.Context, reqID, delegateID, actorID, trace string) error` dan `VerifyHR(ctx context.Context, reqID, hrID, note, trace string) error` pada struct `Store` mock yang mencatat mutasi pada `s.Saved` dan event ke `s.Log`.

- `leavetest.Store` mengimplementasikan method `SetDelegate` dan `VerifyHR`
- Setiap pemanggilan mencatat event ke `s.Log` dan memperbarui state pada `s.Saved`

```go
func (s *Store) SetDelegate(_ context.Context, reqID, delegateID, actorID, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok { return domain.ErrNotFound }
	r.DelegateID = delegateID
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) VerifyHR(_ context.Context, reqID, hrID, note, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok { return domain.ErrNotFound }
	r.HRVerifierID = hrID
	r.HRNote = note
	now := time.Now()
	r.HRVerifiedAt = &now
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · service

Tambahkan unit test usecase Service untuk penunjukan delegasi atasan dan verifikasi HRD

Tulis pengujian pada `service_test.go` untuk method `AssignDelegate` dan `VerifyHR`. Skenario uji untuk `AssignDelegate`: aktor bukan manajer harus ditolak, manajer menunjuk dirinya sendiri harus ditolak, delegasi yang ditunjuk bukan manajer harus ditolak, penunjukan yang valid berhasil memperbarui delegasi dan menulis trace. Skenario uji untuk `VerifyHR`: aktor bukan HRD harus ditolak, catatan lebih dari 300 karakter harus ditolak, verifikasi yang valid berhasil mencatat verifikator dan menulis trace.

- Unit test memverifikasi penolakan delegasi diri sendiri dan delegasi non-manager
- Unit test memverifikasi otorisasi HRD dan batas karakter catatan pada verifikasi HRD

```go
func TestAssignDelegateAndVerifyHR(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-joko"] = domain.Employee{ID: "e-joko", Name: "Joko", Role: domain.RoleManager}
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHR}
	svc := service(store)

	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil { t.Fatalf("submit: %v", err) }

	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-budi")
	if err == nil { t.Fatal("want error assigning self as delegate") }

	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-joko")
	if err != nil { t.Fatalf("valid delegate assign failed: %v", err) }

	err = svc.VerifyHR(context.Background(), "e-budi", req.ID, "OK")
	if !errors.Is(err, domain.ErrForbidden) { t.Fatalf("want ErrForbidden for non-HR, got %v", err) }

	err = svc.VerifyHR(context.Background(), "e-siti", req.ID, "Disetujui secara prinsip")
	if err != nil { t.Fatalf("verify HR failed: %v", err) }
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan integration test HTTP handler untuk endpoint penunjukan pengganti dan verifikasi HRD

Tambahkan test function baru `TestManagerLeaveFlowWithDelegateAndHRVerify` pada `handler_test.go`. Uji alur lengkap: atasan (`e-budi`) mengajukan cuti (POST /api/v1/leave-requests), atasan menunjuk atasan lain sebagai pengganti (POST /api/v1/leave-requests/{id}/delegate), HRD (`e-siti`) memverifikasi cuti dengan catatan (POST /api/v1/leave-requests/{id}/verify-hr), dan atasan lain menyetujui pengajuan tersebut. Verifikasi respons HTTP kode status 200 OK dan log mutasi data.

- Panggilan HTTP ke endpoint /delegate dan /verify-hr mengembalikan HTTP 200
- Data permintaan cuti dalam memori memuat nilai delegate_id dan hr_verifier_id

```go
func TestManagerLeaveFlowWithDelegateAndHRVerify(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-joko"] = domain.Employee{ID: "e-joko", Name: "Joko", Role: domain.RoleManager}
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHR}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-joko"}`)
	if code != http.StatusOK { t.Fatalf("delegate: %d", code) }

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{"note":"Dokumen lengkap"}`)
	if code != http.StatusOK { t.Fatalf("verify-hr: %d", code) }
}
```

## S17 [test] CREATE frontend/features/leave/leave-delegate-modal.test.tsx

Buat unit test komponen LeaveDelegateModal untuk penunjukan atasan pengganti

Buat unit test React Testing Library untuk komponen `LeaveDelegateModal`. Pastikan modal merender daftar pilihan yang hanya memuat atasan lain (bukan aktor saat ini, dan hanya yang memiliki peran 'manager'). Simulasikan pengiriman formulir dengan atasan pengganti yang dipilih dan verifikasi pemanggilan `assignDelegate(actorId, requestId, delegateId)` serta pemanggilan callback `onAssigned`.

- Pilihan atasan pengganti tidak menampilkan nama pemohon sendiri atau karyawan non-manager
- Fungsi `assignDelegate` dipanggil dengan parameter yang benar saat tombol simpan diklik

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegateModal } from "./leave-delegate-modal";

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegateModal", () => {
  const employees: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-joko", name: "Joko", role: "manager" },
    { id: "e-rina", name: "Rina", role: "employee" },
  ];

  it("filters out non-managers and the actor, then submits chosen delegate", async () => {
    const assign = vi.spyOn(api, "assignDelegate").mockResolvedValue({ status: "OK" });
    const onAssigned = vi.fn();
    render(<LeaveDelegateModal actorId="e-budi" requestId="r1" employees={employees} onAssigned={onAssigned} onClose={vi.fn()} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByText("Rina")).not.toBeInTheDocument();
    expect(screen.queryByText("Budi")).not.toBeInTheDocument();
    expect(screen.getByText("Joko")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));
    expect(assign).toHaveBeenCalledWith("e-budi", "r1", "e-joko");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test komponen LeaveHRPanel untuk verifikasi cuti atasan

Buat unit test React Testing Library untuk komponen `LeaveHRPanel`. Pastikan komponen merender daftar cuti yang belum diverifikasi HR (`!r.hr_verified_at`). Uji validasi input catatan jika melebihi 300 karakter (harus menampilkan pesan error dan tidak memanggil API). Uji submit yang valid dan pastikan `verifyHRLeaveRequest(actorId, requestId, note)` dipanggil dengan benar.

- Panel menampilkan item pengajuan cuti yang belum diverifikasi HRD
- Pemanggilan `verifyHRLeaveRequest` dilakukan dengan actor ID, request ID, dan catatan yang dimasukkan

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  const pendingRequest: api.LeaveRequest = {
    id: "r-m1", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-20T00:00:00Z", endDate: "2026-11-22T00:00:00Z",
    days: 3, reason: "Urusan keluarga", status: "SUBMITTED",
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("submits verification with note", async () => {
    const verify = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ status: "OK" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-siti" requests={[pendingRequest]} onVerified={onVerified} />);

    const textarea = screen.getByRole("textbox");
    await userEvent.type(textarea, "Disetujui HRD");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));

    expect(verify).toHaveBeenCalledWith("e-siti", "r-m1", "Disetujui HRD");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit (misal: 'WAITING_HR' atau 'WAITING_DELEGATE') pada status enum leave_requests saat proses paralel LV-034 dan LV-035 berjalan; status apa yang harus dicatat pada leave_requests selama menunggu tinjauan atasan (LV-002)?
- BPMN tidak menspesifikasikan apakah HRD berhak menolak secara langsung pada tahap LV-035 atau hanya sebatas memberikan verifikasi/catatan.
- BPMN tidak menjelaskan apakah LV-034 (Tunjuk atasan pengganti) dan LV-035 (Verifikasi cuti atasan) harus keduanya selesai sebelum LV-002 (Tinjau permintaan cuti) dapat dijalankan dalam status database tertentu, atau apakah peninjauan diizinkan berjalan paralel jika status tetap 'submitted'.
- Apakah atasan yang mengajukan cuti harus menunjuk atasan pengganti pada saat formulir pengajuan pertama kali dikirimkan atau boleh ditunjuk setelahnya selama masa tunggu verifikasi?
- Apakah persetujuan akhir (LV-002) untuk cuti atasan dilakukan oleh atasan dari manajer tersebut atau oleh atasan pengganti yang telah ditunjuk?
- BPMN memodelkan parallel join (GW-LV-SIAP-JOIN) antara penunjukan atasan pengganti dan verifikasi HRD sebelum peninjauan atasan (LV-002), namun belum mendefinisikan secara eksplisit apakah peninjauan di LV-002 wajib ditolak oleh sistem jika delegasi belum dipilih atau verifikasi HRD belum selesai.
