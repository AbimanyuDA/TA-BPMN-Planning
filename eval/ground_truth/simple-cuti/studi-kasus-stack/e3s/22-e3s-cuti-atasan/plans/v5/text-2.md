# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Buat migrasi skema untuk peran HRD, status pengajuan baru, dan atribut pengganti/verifikasi HR

Perbarui constraint pada tabel `employees` agar peran mencakup 'hrd' sesuai lane LANE-LV-HR dan LV-035. Tambahkan kolom pendukung di `leave_requests` untuk atasan pengganti (LV-034), verifikator HRD (LV-035), catatan verifikasi HRD maksimal 300 karakter (NOTE-LV-035), dan perbarui check constraint status untuk mendukung status peninjauan atasan ('PENDING_HANDOVER_AND_VERIFICATION', 'PENDING_REVIEW' atau ekuivalen untuk alur split-join LV-034 dan LV-035).

- Migrasi 000003_manager_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Constraint role di employees menerima 'hrd'.
- Kolom substitute_id, hr_verifier_id, hr_note, dan hr_verified_at tersimpan pada leave_requests.
- Catatan verifikasi HRD lebih dari 300 karakter ditolak oleh database constraint hr_note_length.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ;

ALTER TABLE leave_requests ADD CONSTRAINT hr_note_length CHECK (char_length(hr_note) <= 300);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_PREPARATION', 'SUBMITTED_READY', 'APPROVED', 'REJECTED'));
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Buat migrasi rollback skema alur cuti atasan

Menyediakan rollback script yang mengembalikan kolom dan constraint pada tabel `leave_requests` dan `employees` ke kondisi migrasi 000002.

- File 000003_manager_leave_flow.down.sql berhasil dijalankan dan mengembalikan struktur skema ke keadaan sebelumnya.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS hr_note_length;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verified_at;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper pembacaan leave request

Perbarui query konstan `selectRequest` dan fungsi scan untuk membaca kolom baru `substitute_id`, `hr_verifier_id`, `hr_note`, dan `hr_verified_at`. Sertakan pengecekan nilai null/COALESCE sesuai exemplar.

- Pembacaan entitas domain.LeaveRequest dari database mengisi data substitute_id, hr_verifier_id, hr_note, dan hr_verified_at.
- Kueri berjalan tanpa scanning mismatch error.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hr_verifier_id, ''), r.hr_note, r.hr_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Sesuaikan Store.Create untuk menyimpan field awal alur atasan dan event audit

Perbarui `Store.Create` agar dapat menyimpan status awal dinamis (misalnya 'SUBMITTED' untuk karyawan biasa atau 'PENDING_PREPARATION' jika pemohon adalah atasan) dan mencatat event pembuatan request ke `leave_events` secara transaksional.

- Data permintaan cuti baru berhasil tersimpan bersama status dan substitute_id bila diisi.
- Event audit baru tercatat di tabel leave_events dalam transaksi yang sama.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, substitute_id, created_at)
VALUES ($1, $2, $3, $4, $5, $6, NULLIF($7, ''), $8)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.SubstituteID, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

## S5 [db] MODIFY backend/internal/leave/adapter/postgres/store.go

Tambahkan method Store.AssignSubstitute dan Store.VerifyHR

Implementasikan method `AssignSubstitute(ctx context.Context, reqID, actorID, substituteID, trace string) error` untuk LV-034 dan `VerifyHR(ctx context.Context, reqID, hrdID, note, trace string, verifiedAt time.Time) error` untuk LV-035. Pastikan masing-masing melakukan pengecekan status saat UPDATE dan mencatat riwayat ke `leave_events` dalam satu transaksi database.

- Method AssignSubstitute mengupdate substitute_id dan mencatat event audit.
- Method VerifyHR mengupdate hr_verifier_id, hr_note, dan hr_verified_at serta mencatat event audit.
- Mengembalikan domain.ErrConflict jika ID permintaan cuti tidak ditemukan.

```go
func (s Store) AssignSubstitute(ctx context.Context, reqID, actorID, substituteID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2
WHERE id::text = $1 AND employee_id = $3`,
			reqID, substituteID, actorID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBSTITUTE_ASSIGNED", map[string]string{"substitute_id": substituteID})
	})
}

func (s Store) VerifyHR(ctx context.Context, reqID, hrID, note, trace string, at time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verifier_id = $2, hr_note = $3, hr_verified_at = $4
WHERE id::text = $1`,
			reqID, hrID, note, at)
		if err != nil {
			return fmt.Errorf("verify hr: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, hrID, trace, "HR_VERIFIED", map[string]string{"hr_note": note})
	})
}
```

## S6 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model untuk mendukung peran HRD, status pengajuan baru, dan inisialisasi cuti atasan

Tambahkan konstanta peran `RoleHRD = "hrd"`, status baru `StatusPendingPreparation = "PENDING_PREPARATION"` dan `StatusSubmittedReady = "SUBMITTED_READY"`, serta trace `TraceAssignSubstitute = "LV-034"` dan `TraceVerifyHR = "LV-035"`. Perbarui field `LeaveRequest` dengan `SubstituteID`, `HRVerifierID`, `HRNote`, dan `HRVerifiedAt`. Perbarui fungsi `NewRequest` agar menerima peran `RoleEmployee` maupun `RoleManager`. Jika pemohon adalah manajer, status awal request diset ke `StatusPendingPreparation`, sedangkan jika karyawan biasa langsung `StatusSubmitted`. Tambahkan validasi error baru `ErrHRNoteTooLong` jika catatan HRD melebihi 300 karakter.

- Pengajuan cuti oleh employee menghasilkan LeaveRequest dengan status 'SUBMITTED'
- Pengajuan cuti oleh manager menghasilkan LeaveRequest dengan status 'PENDING_PREPARATION'
- Pengajuan cuti oleh role di luar employee dan manager menolak dengan ErrForbidden

```go
const (
	RoleHRD = "hrd"
	StatusPendingPreparation = "PENDING_PREPARATION"
	StatusSubmittedReady = "SUBMITTED_READY"
	TraceAssignSubstitute = "LV-034"
	TraceVerifyHR = "LV-035"
	MaxHRNoteLength = 300
)

var ErrHRNoteTooLong = errors.New("hr note too long")

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }

	status := StatusSubmitted
	if employee.Role == RoleManager {
		status = StatusPendingPreparation
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, CreatedAt: now,
	}, nil
}
```

## S7 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · AssignSubstitute

Tambahkan domain logic untuk penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035)

Tambahkan fungsi domain `AssignSubstitute(req LeaveRequest, actor Employee, substitute Employee) (LeaveRequest, error)` untuk LV-034 yang memvalidasi bahwa aktor adalah pemilik request (pemohon), status request adalah `StatusPendingPreparation`, pengganti memiliki role `RoleManager`, dan pengganti bukan pemohon sendiri (NOTE-LV-034). Jika sudah diverifikasi HR (`req.HRVerifierID != ""`), ubah status menjadi `StatusSubmittedReady`. Tambahkan juga fungsi `VerifyHR(req LeaveRequest, verifier Employee, note string, now time.Time) (LeaveRequest, error)` untuk LV-035 yang memvalidasi peran HRD (`RoleHRD`), panjang catatan maksimal 300 karakter (NOTE-LV-035), dan jika pengganti sudah ditunjuk (`req.SubstituteID != ""`), ubah status menjadi `StatusSubmittedReady`. Pada `Decide`, pastikan jika pemohon adalah manajer, request harus berstatus `StatusSubmittedReady` sebelum disetujui/ditolak (LV-002).

- Atasan tidak bisa menunjuk dirinya sendiri sebagai pengganti dan menolak jika role bukan manager
- HRD gagal verifikasi jika catatan melebihi 300 karakter
- Status request berubah menjadi 'SUBMITTED_READY' hanya ketika penunjukan pengganti dan verifikasi HR keduanya telah terpenuhi

```go
func AssignSubstitute(req LeaveRequest, actor Employee, sub Employee) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID || actor.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if sub.Role != RoleManager || sub.ID == actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusPendingPreparation {
		return LeaveRequest{}, ErrConflict
	}
	req.SubstituteID = sub.ID
	if req.HRVerifierID != "" {
		req.Status = StatusSubmittedReady
	}
	return req, nil
}

func VerifyHR(req LeaveRequest, verifier Employee, note string, now time.Time) (LeaveRequest, error) {
	if verifier.Role != RoleHRD {
		return LeaveRequest{}, ErrForbidden
	}
	if len([]rune(note)) > MaxHRNoteLength {
		return LeaveRequest{}, ErrHRNoteTooLong
	}
	if req.Status != StatusPendingPreparation {
		return LeaveRequest{}, ErrConflict
	}
	req.HRVerifierID = verifier.ID
	req.HRNote = note
	req.HRVerifiedAt = &now
	if req.SubstituteID != "" {
		req.Status = StatusSubmittedReady
	}
	return req, nil
}
```

## S8 [usecase] MODIFY backend/internal/leave/application/service.go · AssignSubstitute

Implementasikan application service AssignSubstitute dan VerifyHR

Definisikan input DTO `AssignSubstituteInput{SubstituteID string}` dan `VerifyHRInput{Note string}`. Tambahkan method `AssignSubstitute(ctx context.Context, actorID, requestID string, in AssignSubstituteInput) (domain.LeaveRequest, error)` dan `VerifyHR(ctx context.Context, actorID, requestID string, in VerifyHRInput) (domain.LeaveRequest, error)`. Service memuat data aktor, target request, dan entitas terkait, mengeksekusi fungsi domain logic, lalu memperbarui database via Store methods yang sesuai dalam transaksi.

- Service.AssignSubstitute memanggil domain validation dan store untuk menyimpan atasan pengganti
- Service.VerifyHR memanggil domain validation dan store untuk mencatat catatan verifikasi dan waktu verifikasi

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

type VerifyHRInput struct {
	Note string `json:"note"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID string, in AssignSubstituteInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	sub, err := s.actor(ctx, in.SubstituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, sub)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.AssignSubstitute(ctx, reqID, actorID, sub.ID, domain.TraceAssignSubstitute); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) VerifyHR(ctx context.Context, actorID, reqID string, in VerifyHRInput) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.VerifyHR(req, hr, in.Note, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.VerifyHR(ctx, reqID, actorID, in.Note, domain.TraceVerifyHR, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

## S9 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan rute endpoint HTTP untuk penunjukan pengganti dan verifikasi HR

Perbarui `Register` di `Handler` untuk menambahkan rute `POST /leave-requests/{id}/substitute` ke method `assignSubstitute` dan `POST /leave-requests/{id}/verify-hr` ke method `verifyHR`. Implementasikan kedua handler method tersebut dengan membaca actor header, men-decode request body JSON, meneruskan ke Service, dan mengembalikan HTTP 200 OK dengan format envelope `{"data": ...}` atau respon error standar.

- POST /leave-requests/{id}/substitute menerima substitute_id dan mengembalikan 200 OK dengan objek permohonan yang diperbarui
- POST /leave-requests/{id}/verify-hr menerima note dan mengembalikan 200 OK
- Request dengan payload atau id tidak valid mengembalikan format problem JSON standar

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	var in application.VerifyHRInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S10 [api] MODIFY frontend/lib/api.ts · assignSubstitute

Tambahkan fungsi client API frontend untuk penunjukan atasan pengganti dan verifikasi HR

Perbarui type `LeaveRequest` di `frontend/lib/api.ts` agar memiliki field `substitute_id?: string`, `hr_verifier_id?: string`, `hr_note?: string`, dan `hr_verified_at?: string`. Tambahkan fungsi `assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest>` dan `verifyHR(actorId: string, id: string, note: string): Promise<LeaveRequest>` sesuai konvensi exemplar.

- Fungsi assignSubstitute melakukan POST ke /leave-requests/:id/substitute dengan payload substitute_id
- Fungsi verifyHR melakukan POST ke /leave-requests/:id/verify-hr dengan payload note

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyHR(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S11 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status cuti

Tambahkan entri untuk status baru `PENDING_PREPARATION` ('Menunggu Penunjukan & Verifikasi') dan `SUBMITTED_READY` ('Siap Ditinjau') ke dalam kamus `STATUS_LABEL` sesuai definisi status baru dari usecase dan database.

- STATUS_LABEL memetakan status PENDING_PREPARATION dan SUBMITTED_READY ke teks bahasa Indonesia yang informatif tanpa error type TypeScript.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_PREPARATION: "Menunggu Penunjukan & Verifikasi",
  SUBMITTED_READY: "Siap Ditinjau",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S12 [style] MODIFY frontend/features/leave/leave.css · .leave-status

Tambahkan styling badge status baru dan aksi verifikasi/penunjukan

Tambahkan kelas styling `.leave-status--pending_preparation` dan `.leave-status--submitted_ready` pada `leave.css`, serta styling untuk elemen form seleksi atasan pengganti dan panel verifikasi HR.

- Badge dengan status PENDING_PREPARATION dan SUBMITTED_READY memiliki visual warna latar dan teks yang jelas dan tidak merusak tata letak tabel.

```css
.leave-status--pending_preparation {
  color: #7c4a03;
  background: #fef3c7;
}

.leave-status--submitted_ready {
  color: #1e40af;
  background: #dbeafe;
}

.leave-action-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}
```

## S13 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti untuk HRD (LV-035)

Buat komponen `LeaveHRPanel` untuk pengguna dengan peran HRD (`hrd`). Menampilkan daftar pengajuan cuti yang berstatus `PENDING_PREPARATION` yang belum diverifikasi oleh HR (`!r.hr_verifier_id`). Komponen menyediakan form input catatan verifikasi (maksimal 300 karakter sesuai NOTE-LV-035) dan tombol aksi untuk memanggil `verifyHR`.

- HRD dapat melihat daftar permohonan atasan yang berstatus PENDING_PREPARATION dan belum diverifikasi HR.
- Input teks catatan HRD dibatasi maksimal 300 karakter.
- Mengklik tombol verifikasi memanggil endpoint verifyHR dan memperbarui data.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHR } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_PREPARATION" && !r.hr_verifier_id);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await verifyHR(actorId, id, notes[id] || "");
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? <p className="leave-muted">Tidak ada permintaan menanti verifikasi.</p> : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p>{r.employeeName} · {formatRange(r.startDate, r.endDate)} ({r.days} hari)</p>
              <textarea maxLength={300} placeholder="Catatan HRD (maks 300 karakter)" value={notes[r.id] || ""} onChange={(e) => setNotes({...notes, [r.id]: e.target.value})} />
              <button className="leave-button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S14 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui filter peninjauan cuti atasan (LV-002)

Ubah filter daftar yang menunggu peninjauan manajer. Permintaan cuti yang harus ditinjau adalah: pengajuan karyawan biasa berstatus `SUBMITTED`, atau pengajuan cuti atasan lain yang telah siap ditinjau berstatus `SUBMITTED_READY`. Pastikan manajer tidak dapat meninjau permintaannya sendiri (`r.employeeId !== actorId`).

- Permintaan dengan status SUBMITTED dan SUBMITTED_READY milik karyawan/atasan lain muncul di panel review.
- Permintaan pemohon sendiri tidak muncul dalam daftar review.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter(
    (r) => (r.status === "SUBMITTED" || r.status === "SUBMITTED_READY") && r.employeeId !== actorId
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

## S15 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Dukung peran HRD dan alur penunjukan atasan pengganti (LV-034 & LV-035)

Perbarui `LeaveWorkspace` untuk: (1) mendukung opsi peran HRD pada switcher peran, (2) mengizinkan atasan mengajukan cuti menggunakan `LeaveRequestForm` (NOTE-GW-LV-PEMOHON), (3) menampilkan UI penunjukan atasan pengganti bagi atasan yang permohonannya masih `PENDING_PREPARATION` dan belum menunjuk pengganti (`!substitute_id`), dan (4) menampilkan `LeaveHRPanel` jika aktor adalah HRD (`role === 'hrd'`).

- Pengguna dapat memilih aktor dengan role 'hrd' dari dropdown aktor.
- Atasan dapat melihat form pengajuan cuti dan opsi penunjukan pengganti jika terdapat pengajuannya yang berstatus PENDING_PREPARATION.
- HRD melihat panel verifikasi cuti atasan.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { assignSubstitute } from "@/lib/api";

// di dalam LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const managerManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
const myPendingPrep = requests.find((r) => r.employeeId === actorId && r.status === "PENDING_PREPARATION" && !r.substitute_id);

// saat render panel kontrol:
{isHRD && <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />}
{isManager && (
  <>
    <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
    {myPendingPrep && (
      <div className="leave-card">
        <h3>Tunjuk Atasan Pengganti (LV-034)</h3>
        <select onChange={(e) => assignSubstitute(actor.id, myPendingPrep.id, e.target.value).then(reload)} defaultValue="">
          <option value="" disabled>Pilih manajer pengganti...</option>
          {managerManagers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
      </div>
    )}
    <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
  </>
)}
```

## S16 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui unit test domain untuk mendukung inisialisasi cuti atasan dan memvalidasi alur penunjukan pengganti serta verifikasi HRD

Sesuaikan `TestOnlyEmployeesSubmit` karena kini atasan (`RoleManager`) diizinkan mengajukan cuti (menghasilkan status `PENDING_PREPARATION` sesuai NOTE-GW-LV-PEMOHON). Tambahkan pengujian bahwa peran selain employee dan manager (seperti `RoleHRD`) tetap menghasilkan `ErrForbidden`. Tambahkan test case untuk fungsi domain baru `AssignSubstitute` (LV-034: penunjukan pengganti oleh pemohon sendiri, penolakan jika menunjuk diri sendiri, penolakan pengganti bukan manager, dan transisi ke `SUBMITTED_READY` jika HR sudah memverifikasi) serta `VerifyHR` (LV-035: validasi peran HRD, pembatasan catatan maksimal 300 karakter sesuai NOTE-LV-035 dengan `ErrHRNoteTooLong`, dan transisi ke `SUBMITTED_READY` jika atasan pengganti sudah ditunjuk).

- Test `TestManagerCanSubmitAndInitiatesPendingPreparation` lulus dengan status `PENDING_PREPARATION`.
- Test pembuatan pengajuan oleh pengguna HRD ditolak dengan `ErrForbidden`.
- `AssignSubstitute` menolak penunjukan diri sendiri dengan `ErrForbidden`.
- `VerifyHR` menolak catatan lebih dari 300 karakter dengan `ErrHRNoteTooLong`.
- Status berubah menjadi `SUBMITTED_READY` ketika kedua langkah LV-034 dan LV-035 telah terpenuhi.

```go
func TestManagerCanSubmitAndInitiatesPendingPreparation(t *testing.T) {
	req, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusPendingPreparation {
		t.Fatalf("want status %s, got %s", StatusPendingPreparation, req.Status)
	}
}

func TestHRDCannotSubmitLeave(t *testing.T) {
	hrd := Employee{ID: "e-hrd", Name: "HR Staff", Role: RoleHRD}
	if _, err := NewRequest(hrd, day(17), day(19), "Cuti", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}

func TestAssignSubstituteAndVerifyHRTransitionsToReady(t *testing.T) {
	req, _ := NewRequest(budi, day(17), day(19), "Cuti", now)
	otherManager := Employee{ID: "e-mgr2", Name: "Manager 2", Role: RoleManager}
	hrd := Employee{ID: "e-hrd", Name: "HR Staff", Role: RoleHRD}

	// Cannot substitute self
	if _, err := AssignSubstitute(req, budi, budi); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for self substitute, got %v", err)
	}

	withSub, err := AssignSubstitute(req, budi, otherManager)
	if err != nil || withSub.SubstituteID != otherManager.ID || withSub.Status != StatusPendingPreparation {
		t.Fatalf("unexpected state after sub: %+v", withSub)
	}

	ready, err := VerifyHR(withSub, hrd, "Catatan ok", now)
	if err != nil || ready.Status != StatusSubmittedReady || ready.HRVerifierID != hrd.ID {
		t.Fatalf("want StatusSubmittedReady, got %+v", ready)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan data dummy HRD dan implementasi mock method AssignSubstitute dan VerifyHR pada in-memory test store

Perbarui `NewStore` untuk menyertakan karyawan dengan peran HRD (`domain.RoleHRD`). Tambahkan method `AssignSubstitute(ctx context.Context, reqID, actorID, substituteID, trace string) error` dan `VerifyHR(ctx context.Context, reqID, hrID, note, trace string, at time.Time) error` pada `leavetest.Store`. Pastikan kedua method memperbarui state di `s.Saved` dan menambahkan entri ke `s.Log` dengan trace id masing-masing (`LV-034` dan `LV-035`).

- `leavetest.Store` memiliki data karyawan HRD (`e-hrd`) dengan peran `RoleHRD`.
- `AssignSubstitute` berhasil mencatat event dengan trace `LV-034`.
- `VerifyHR` berhasil mencatat event dengan trace `LV-035`.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleManager},
			"e-hrd":   {ID: "e-hrd", Name: "HRD Staff", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) AssignSubstitute(_ context.Context, reqID, actorID, substituteID, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	r.SubstituteID = substituteID
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) VerifyHR(_ context.Context, reqID, hrID, note, trace string, at time.Time) error {
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRVerifierID = hrID
	r.HRNote = note
	r.HRVerifiedAt = &at
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}
```

## S18 [test] MODIFY backend/internal/leave/application/service_test.go

Tambahkan unit test application service untuk penunjukan atasan pengganti (LV-034) dan verifikasi HR (LV-035)

Tulis test case pada `service_test.go` yang menguji `Service.AssignSubstitute` dan `Service.VerifyHR`. Pastikan service memvalidasi kepemilikan dan hak akses (hanya pemohon yang dapat menunjuk atasan pengganti, hanya HRD yang dapat melakukan verifikasi), menolak catatan verifikasi HRD yang melampaui 300 karakter, dan mencatat event audit trace `LV-034` dan `LV-035` pada log store.

- Test `TestAssignSubstituteAndVerifyHRSuccess` berhasil melewati alur submit pengajuan manajer -> penunjukan pengganti -> verifikasi HRD.
- Status akhir pengajuan berubah menjadi `SUBMITTED_READY`.
- Store log merekam trace `LV-034` dan `LV-035`.

```go
func TestAssignSubstituteAndVerifyHRSuccess(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	created, err := svc.Submit(ctx, "e-budi", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Libur kerja",
	})
	if err != nil || created.Status != domain.StatusPendingPreparation {
		t.Fatalf("submit manager leave: %v %+v", err, created)
	}

	// LV-034: Tunjuk atasan pengganti
	afterSub, err := svc.AssignSubstitute(ctx, "e-budi", created.ID, AssignSubstituteInput{SubstituteID: "e-siti"})
	if err != nil || afterSub.SubstituteID != "e-siti" {
		t.Fatalf("assign substitute error: %v %+v", err, afterSub)
	}

	// LV-035: Verifikasi HRD
	afterHR, err := svc.VerifyHR(ctx, "e-hrd", created.ID, VerifyHRInput{Note: "Dokumen lengkap"})
	if err != nil || afterHR.Status != domain.StatusSubmittedReady {
		t.Fatalf("verify hr error: %v %+v", err, afterHR)
	}

	// Verifikasi trace tersimpan di log store
	if len(store.Log) < 3 || store.Log[1].Trace != domain.TraceAssignSubstitute || store.Log[2].Trace != domain.TraceVerifyHR {
		t.Fatalf("expected LV-034 and LV-035 traces, got %+v", store.Log)
	}
}
```

## S19 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambahkan endpoint integration test untuk rute substitute dan verify-hr

Tambahkan integration test HTTP pada `handler_test.go` untuk rute `POST /leave-requests/{id}/substitute` dan `POST /leave-requests/{id}/verify-hr`. Uji skenario sukses di mana manajer menunjuk pengganti (`e-siti`), HRD melakukan verifikasi dengan catatan, dan respons JSON mengembalikan status kode HTTP 200 dengan payload yang telah terbarui.

- Panggilan `POST /api/v1/leave-requests/{id}/substitute` menghasilkan status 200 OK.
- Panggilan `POST /api/v1/leave-requests/{id}/verify-hr` menghasilkan status 200 OK dan status pengajuan menjadi `SUBMITTED_READY`.

```go
func TestManagerLeaveFullFlowHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// 1. Submit by manager
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// 2. Assign substitute (LV-034)
	subBody := `{"substitute_id":"e-siti"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", subBody)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d %v", code, body)
	}

	// 3. Verify HR (LV-035)
	hrBody := `{"note":"Semua tugas aman."}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", hrBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "SUBMITTED_READY" {
		t.Fatalf("verify hr: %d %v", code, body)
	}
}
```

## S20 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL untuk memvalidasi kolom baru dan method Store.AssignSubstitute serta Store.VerifyHR

Perbarui `TestCreateDecideAndTrace` atau tambahkan `TestManagerLeavePersistenceAndTrace` pada `store_test.go` untuk menguji interaksi nyata dengan skema database migrasi `000003_manager_leave_flow`. Pastikan `AssignSubstitute` dan `VerifyHR` memperbarui kolom `substitute_id`, `hr_verifier_id`, `hr_note`, `hr_verified_at` di tabel `leave_requests`, serta mencatat trace `LV-034` dan `LV-035` di tabel `leave_events` secara transaksional.

- Pengujian database berhasil menyimpan kolom `substitute_id`, `hr_verifier_id`, dan `hr_note`.
- Event pada tabel `leave_events` memuat entri dengan trace `LV-034` dan `LV-035`.

```go
func TestManagerLeavePersistenceAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)

	// Insert additional manager & hrd for testing if needed
	_, _ = pool.Exec(ctx, `INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'manager'), ('e-hrd', 'HR User', 'hrd') ON CONFLICT DO NOTHING`)

	budi, _ := store.Employee(ctx, "e-budi")
	req, _ := domain.NewRequest(budi, day(17), day(19), "Cuti tahunan", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}

	if err := store.AssignSubstitute(ctx, created.ID, budi.ID, "e-siti", domain.TraceAssignSubstitute); err != nil {
		t.Fatalf("assign substitute: %v", err)
	}

	if err := store.VerifyHR(ctx, created.ID, "e-hrd", "Verifikasi disetujui", domain.TraceVerifyHR, now); err != nil {
		t.Fatalf("verify hr: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.SubstituteID != "e-siti" || loaded.HRVerifierID != "e-hrd" || loaded.HRNote != "Verifikasi disetujui" {
		t.Fatalf("loaded mismatch: %+v", loaded)
	}
}
```

## S21 [test] MODIFY frontend/lib/api.test.ts

Tambahkan unit test untuk pemanggilan API client assignSubstitute dan verifyHR

Tambahkan test suite di `api.test.ts` untuk memverifikasi bahwa `assignSubstitute` dan `verifyHR` memanggil endpoint yang tepat (`/leave-requests/${id}/substitute` dan `/leave-requests/${id}/verify-hr`), menggunakan metode HTTP POST, menyertakan header `X-Actor-Id`, dan mengirim body JSON yang sesuai.

- Test `assignSubstitute` memverifikasi URL `/api/v1/leave-requests/r1/substitute` dan payload JSON `{ substitute_id: 'e-budi' }`.
- Test `verifyHR` memverifikasi URL `/api/v1/leave-requests/r1/verify-hr` dan payload JSON `{ note: 'OK' }`.

```ts
import { assignSubstitute, verifyHR } from "./api";

describe("assignSubstitute & verifyHR client api", () => {
  it("assignSubstitute sends POST to /leave-requests/:id/substitute with body", async () => {
    const fetchMock = reply(200, { data: { id: "r1", substitute_id: "e-budi" } });
    const res = await assignSubstitute("e-mgr", "r1", "e-budi");

    expect(res).toEqual({ id: "r1", substitute_id: "e-budi" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/substitute");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ substitute_id: "e-budi" });
    expect(init.headers["X-Actor-Id"]).toBe("e-mgr");
  });

  it("verifyHR sends POST to /leave-requests/:id/verify-hr with note", async () => {
    const fetchMock = reply(200, { data: { id: "r1", hr_verifier_id: "e-hrd", hr_note: "OK" } });
    const res = await verifyHR("e-hrd", "r1", "OK");

    expect(res).toEqual({ id: "r1", hr_verifier_id: "e-hrd", hr_note: "OK" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/verify-hr");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ note: "OK" });
  });
});
```

## S22 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test untuk komponen LeaveHRPanel

Buat file test baru `leave-hr-panel.test.tsx` untuk menguji rendering dan interaksi pada komponen `LeaveHRPanel`. Pastikan komponen: (1) hanya merender pengajuan dengan status `PENDING_PREPARATION` yang belum memiliki `hr_verifier_id`, (2) menampilkan pesan kosong jika tidak ada pengajuan menanti verifikasi, (3) membatasi input catatan hingga 300 karakter, dan (4) memanggil `verifyHR` dengan id pengajuan dan isi catatan ketika tombol 'Verifikasi' diklik.

- Komponen menampilkan pesan 'Tidak ada permintaan menanti verifikasi.' saat tidak ada data yang relevan.
- Pengguna dapat mengetik catatan dan memanggil API `verifyHR` dengan argumen yang benar.
- Callback `onVerified` dipanggil setelah verifikasi berhasil.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const baseRequest: api.LeaveRequest = {
  id: "r-m1",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti penting",
  status: "PENDING_PREPARATION",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("renders empty message when no requests need HR verification", () => {
    render(<LeaveHRPanel actorId="e-hrd" requests={[]} onVerified={vi.fn()} />);
    expect(screen.getByText("Tidak ada permintaan menanti verifikasi.")).toBeInTheDocument();
  });

  it("submits verification note when clicking verify button", async () => {
    const verifySpy = vi.spyOn(api, "verifyHR").mockResolvedValue({ ...baseRequest, hr_verifier_id: "e-hrd" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-hrd" requests={[baseRequest]} onVerified={onVerified} />);

    const textarea = screen.getByPlaceholderText("Catatan HRD (maks 300 karakter)");
    await userEvent.type(textarea, "Disetujui dari sisi HRD");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r-m1", "Disetujui dari sisi HRD");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## S23 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui unit test LeaveReviewPanel untuk memvalidasi pengajuan berstatus SUBMITTED_READY

Perbarui `leave-review-panel.test.tsx` untuk memastikan daftar tinjauan manajer kini juga menampilkan pengajuan atasan lain yang sudah siap ditinjau (`status: 'SUBMITTED_READY'`), selain pengajuan biasa yang berstatus `SUBMITTED`, dan tetap menyaring permohonan milik manajer yang sedang aktif sendiri.

- Permintaan dengan status `SUBMITTED_READY` dari staf selain aktor manajer ditampilkan pada list item.
- Permintaan dengan status `PENDING_PREPARATION` tidak ditampilkan pada panel peninjauan keputusan manajer.
- Permintaan milik manajer sendiri yang berstatus `SUBMITTED_READY` tetap diabaikan/disaring.

```tsx
  it("lists requests with SUBMITTED and SUBMITTED_READY status from other employees", () => {
    const requests = [
      base,
      { ...base, id: "r-ready", employeeId: "e-siti", employeeName: "Siti", status: "SUBMITTED_READY" as const },
      { ...base, id: "r-prep", employeeId: "e-siti", status: "PENDING_PREPARATION" as const },
      { ...base, id: "r-own", employeeId: "e-budi", status: "SUBMITTED_READY" as const },
    ];
    render(<LeaveReviewPanel actorId="e-budi" requests={requests} onDecided={vi.fn()} />);

    // r1 (SUBMITTED, rina) and r-ready (SUBMITTED_READY, siti) should be listed
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
    expect(screen.getByText("Siti · 3 hari")).toBeInTheDocument();
  });
```

## Risiko

- Apakah verifikasi HRD pada LV-035 dapat menolak pengajuan secara langsung, atau apakah penolakan hanya dapat dilakukan oleh atasan pada GW-LV-DECISION?
- Bagaimana transisi status detail ketika salah satu dari LV-034 atau LV-035 selesai lebih dulu sebelum mencapai GW-LV-SIAP-JOIN?
- BPMN tidak mendefinisikan secara eksplisit apakah penolakan oleh HRD (verifikasi gagal) diperbolehkan pada LV-035 atau apakah verifikasi HRD hanya berupa konfirmasi dan catatan.
- BPMN tidak mengatur batas waktu maksimal untuk penunjukan atasan pengganti atau verifikasi HRD sebelum permohonan kedaluwarsa.
- Apakah atasan pengganti yang ditunjuk (LV-034) harus menerima/menyetujui penunjukan tersebut sebelum alur berlanjut ke GW-LV-SIAP-JOIN, ataukah penunjukan bersifat langsung aktif tanpa konfirmasi pengganti?
- Apakah atasan pengganti yang ditunjuk pada LV-034 dibatasi pada manajer dalam departemen/unit yang sama, atau bebas menunjuk seluruh pengguna dengan role manajer di perusahaan?
- Apakah verifikasi HRD pada LV-035 dapat menolak langsung pengajuan cuti atasan secara independen sebelum ditinjau manajer pada LV-002, ataukah HRD hanya berwenang memberikan catatan verifikasi?
