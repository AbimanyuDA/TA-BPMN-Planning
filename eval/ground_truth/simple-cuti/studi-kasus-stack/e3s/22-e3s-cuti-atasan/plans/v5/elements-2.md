# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Tambah kolom dan constraint untuk alur cuti atasan serta peran HRD

Buat migrasi skema database baru untuk mendukung penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035). Perbarui check constraint role pada tabel `employees` agar mencakup peran 'hrd'. Tambahkan kolom `replacement_manager_id` (merujuk ke employees, tidak boleh sama dengan employee_id), `hr_reviewer_id` (merujuk ke employees), `hr_review_note` (maksimal 300 karakter), dan `hr_verified_at` ke tabel `leave_requests`. Perbarui CHECK constraint status pada `leave_requests` jika diperlukan status baru (atau tetap simpan status transisi sesuai domain).

- Migrasi 000003_manager_leave_flow.up.sql dapat dieksekusi tanpa error.
- Constraint check_replacement_not_self menolak nilai replacement_manager_id yang sama dengan employee_id.
- Constraint check_hr_review_note_len menolak hr_review_note dengan panjang lebih dari 300 karakter.
- Tabel employees menerima role 'hrd'.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN replacement_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_review_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_replacement_not_self CHECK (replacement_manager_id IS NULL OR replacement_manager_id <> employee_id),
    ADD CONSTRAINT check_hr_review_note_len CHECK (char_length(hr_review_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Buat script rollback migrasi alur cuti atasan

Menghapus constraint dan kolom yang ditambahkan pada migrasi 000003_manager_leave_flow.up.sql serta mengembalikan CHECK constraint role pada tabel employees.

- Migrasi 000003_manager_leave_flow.down.sql dapat dieksekusi tanpa error dan mengembalikan skema seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hr_review_note_len,
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_review_note,
    DROP COLUMN IF EXISTS hr_reviewer_id,
    DROP COLUMN IF EXISTS replacement_manager_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan tambahkan method simpan penunjukan pengganti serta verifikasi HRD

Perbarui konstanta query `selectRequest` untuk membaca `replacement_manager_id`, `hr_reviewer_id`, `hr_review_note`, dan `hr_verified_at`. Tambahkan method `SaveReplacementManager` untuk menyelesaikan LV-034 dan `SaveHRVerification` untuk menyelesaikan LV-035 dengan pencatatan audit log `event` dalam satu transaksi database.

- Query selectRequest membaca 4 field baru tanpa error scan.
- Method SaveHRVerification mengupdate hr_reviewer_id, hr_review_note, dan hr_verified_at serta menuliskan ke leave_events dalam satu transaksi.
- Conflict (ErrConflict) dikembalikan jika verifikasi HRD sudah pernah dilakukan sebelumnya.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.replacement_manager_id, ''), COALESCE(r.hr_reviewer_id, ''), r.hr_review_note, r.hr_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHRVerification(ctx context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_reviewer_id = $2, hr_review_note = $3, hr_verified_at = $4
WHERE id::text = $1 AND hr_reviewer_id IS NULL`,
			id, hrID, note, verifiedAt)
		if err != nil { return fmt.Errorf("save hr verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", note)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · RoleHRD

Perbarui model domain LeaveRequest dan validasi aturan bisnis alur atasan & HRD

Tambahkan konstanta RoleHRD = "hrd" ke tipe Role. Pada struct LeaveRequest, tambahkan field ReplacementManagerID string, HRReviewerID string, HRReviewNote string, dan HRVerifiedAt *time.Time. Tambahkan error domain ErrSelfReplacement, ErrNotManager, ErrInvalidRole, ErrHRNoteTooLong. Ubah NewRequest agar memperbolehkan pemohon dengan RoleEmployee atau RoleManager (sesuai GW-LV-PEMOHON). Buat fungsi AssignReplacementManager (LV-034) untuk memvalidasi bahwa pemohon adalah atasan, pengganti adalah atasan lain dan bukan diri sendiri. Buat fungsi VerifyByHR (LV-035) untuk memvalidasi bahwa reviewer adalah HRD dan catatan verifikasi maksimal 300 karakter.

- NewRequest berhasil dibuat oleh karyawan atau manajer (RoleEmployee & RoleManager).
- AssignReplacement menolak jika pengganti sama dengan pemohon atau bukan berstatus RoleManager.
- VerifyHR menolak jika actor bukan RoleHRD atau panjang catatan > 300 karakter.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

var (
	ErrSelfReplacement = errors.New("replacement manager cannot be self")
	ErrNotManager      = errors.New("employee is not a manager")
	ErrHRNoteTooLong   = errors.New("hr note exceeds 300 characters")
)

func AssignReplacement(req LeaveRequest, actor Employee, replacement Employee) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID || actor.Role != RoleManager {
		return req, ErrForbidden
	}
	if replacement.ID == actor.ID || replacement.Role != RoleManager {
		return req, ErrSelfReplacement
	}
	req.ReplacementManagerID = replacement.ID
	return req, nil
}

func VerifyHR(req LeaveRequest, hr Employee, note string, now time.Time) (LeaveRequest, error) {
	if hr.Role != RoleHRD {
		return req, ErrForbidden
	}
	if len([]rune(note)) > 300 {
		return req, ErrHRNoteTooLong
	}
	req.HRReviewerID = hr.ID
	req.HRReviewNote = note
	req.HRVerifiedAt = &now
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method AssignReplacement dan VerifyHR pada application Service serta interface Store

Perbarui interface Store pada application layer agar menyertakan SaveReplacementManager(ctx, id, replacementID, trace) dan SaveHRVerification(ctx, id, hrID, note, verifiedAt, trace). Tambahkan method AssignReplacement(ctx context.Context, actorID, requestID, replacementID string) (domain.LeaveRequest, error) untuk menjalankan LV-034. Tambahkan method VerifyHR(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) untuk menjalankan LV-035.

- Service.AssignReplacement memanggil SaveReplacementManager pada Store dengan trace penunjukan atasan pengganti.
- Service.VerifyHR memanggil SaveHRVerification pada Store dengan trace verifikasi HRD dan mencatat timestamp verifikasi.

```go
type Store interface {
	// ... existing methods
	SaveReplacementManager(ctx context.Context, id, replacementID, trace string) error
	SaveHRVerification(ctx context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error
}

func (s Service) AssignReplacement(ctx context.Context, actorID, reqID, repID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	replacement, err := s.actor(ctx, repID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignReplacement(req, actor, replacement)
	if err != nil { return domain.LeaveRequest{}, err }
	err = s.Store.SaveReplacementManager(ctx, req.ID, replacement.ID, "LV-034")
	return updated, err
}

func (s Service) VerifyHR(ctx context.Context, actorID, reqID, note string) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.VerifyHR(req, hr, note, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	err = s.Store.SaveHRVerification(ctx, req.ID, hr.ID, note, *updated.HRVerifiedAt, "LV-035")
	return updated, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk penunjukan pengganti dan verifikasi HRD

Pada Handler.Register, tambahkan routing POST /leave-requests/{id}/assign-replacement dan POST /leave-requests/{id}/verify-hr. Implementasikan method assignReplacement yang mendekode body JSON `{"replacement_manager_id": string}` dan memanggil Service.AssignReplacement. Implementasikan method verifyHR yang mendekode body JSON `{"note": string}` dan memanggil Service.VerifyHR. Tangani error domain (ErrSelfReplacement, ErrHRNoteTooLong) dengan status HTTP 400 Bad Request atau 403 Forbidden.

- POST /leave-requests/{id}/assign-replacement mengembalikan status 200 dengan payload data permintaan cuti yang telah diperbarui.
- POST /leave-requests/{id}/verify-hr mengembalikan status 200 dan menyimpan catatan verifikasi.
- Request gagal mengembalikan status HTTP 400 jika catatan HRD > 300 karakter atau jika atasan menunjuk dirinya sendiri.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /leave-requests/{id}/assign-replacement", h.assignReplacement)
	mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)
}

func (h Handler) assignReplacement(w http.ResponseWriter, r *http.Request) {
	var in struct { ReplacementManagerID string `json:"replacement_manager_id"` }
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	res, err := h.Service.AssignReplacement(r.Context(), actor(r), id, in.ReplacementManagerID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	var in struct { Note string `json:"note"` }
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	res, err := h.Service.VerifyHR(r.Context(), actor(r), id, in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignReplacementManager

Tambahkan fungsi client API frontend untuk penunjukan atasan pengganti dan verifikasi HRD

Perbarui type LeaveRequest untuk menyertakan field replacement_manager_id, hr_reviewer_id, hr_review_note, dan hr_verified_at. Tambahkan fungsi client `assignReplacementManager(actorId: string, id: string, replacementManagerId: string)` untuk memanggil POST /leave-requests/{id}/assign-replacement (LV-034). Tambahkan fungsi client `verifyHRLeaveRequest(actorId: string, id: string, note: string)` untuk memanggil POST /leave-requests/{id}/verify-hr (LV-035).

- assignReplacementManager memanggil POST ke endpoint /leave-requests/:id/assign-replacement dengan payload replacement_manager_id.
- verifyHRLeaveRequest memanggil POST ke endpoint /leave-requests/:id/verify-hr dengan payload note.

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignReplacementManager(actorId: string, id: string, replacementManagerId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-replacement`, actorId, {
    method: "POST",
    body: JSON.stringify({ replacement_manager_id: replacementManagerId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyHRLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya kartu dan form untuk aksi penunjukan atasan pengganti dan verifikasi HRD

Tambahkan selector CSS untuk komponen form penunjukan atasan pengganti dan panel verifikasi HRD, termasuk badge status verifikasi HR, counter karakter catatan verifikasi (maks 300), dan styling layout tambahan pada panel review.

- Class .leave-action-card, .leave-char-count, dan .leave-badge-info tersedia di leave.css
- Komponen form penunjukan pengganti dan verifikasi HR tampil rapi sesuai desain desain Simple Cuti

```css
.leave-action-card {
  display: grid;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  margin-top: 12px;
}

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: -4px;
}

.leave-badge-info {
  display: inline-block;
  font-size: 0.8125rem;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-line);
  color: var(--color-ink);
}
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti atasan untuk HRD (LV-035)

Implementasikan komponen `LeaveHRPanel` khusus untuk pengguna dengan peran HRD (`RoleHRD = 'hrd'`). Panel ini menampilkan daftar permohonan cuti dari atasan yang belum diverifikasi HR (`!request.hr_verified_at`). Pengguna HRD dapat mengisi catatan opsional/wajib maksimal 300 karakter dan menekan tombol verifikasi yang memanggil fungsi client API `verifyHRLeaveRequest(actorId, request.id, note)`.

- Komponen hanya menampilkan permohonan yang belum diverifikasi HR (`!hr_verified_at`)
- Field catatan membatasi input maksimal 300 karakter dengan atribut maxLength={300}
- Menekan tombol 'Verifikasi Cuti' memanggil `verifyHRLeaveRequest` dan menjalankan `onVerified`

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRLeaveRequest } from "@/lib/api";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => !r.hr_verified_at && r.status === "SUBMITTED");
  const [note, setNote] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setError(null);
    setSubmitting(id);
    try {
      await verifyHRLeaveRequest(actorId, id, note[id] || "");
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi permintaan cuti.");
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi Cuti Atasan</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti atasan yang menunggu verifikasi HR.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
              <p>{req.reason}</p>
              <textarea
                maxLength={300}
                rows={2}
                placeholder="Catatan verifikasi (maks 300 karakter)"
                value={note[req.id] || ""}
                onChange={(e) => setNote({ ...note, [req.id]: e.target.value })}
              />
              <p className="leave-char-count">{(note[req.id] || "").length}/300</p>
              <button
                type="button"
                className="leave-button"
                disabled={submitting === req.id}
                onClick={() => handleVerify(req.id)}
              >
                {submitting === req.id ? "Memproses..." : "Verifikasi Cuti"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan info pengganti atasan, verifikasi HR, dan form tunjuk pengganti (LV-034)

Perbarui `LeaveList` agar menampilkan status penunjukan atasan pengganti (`replacement_manager_id`) dan status verifikasi HR (`hr_verified_at`, `hr_review_note`). Untuk atasan yang sedang melihat permintaannya sendiri (`actor.role === 'manager' && r.employeeId === actor.id`), jika belum menunjuk atasan pengganti (`!r.replacement_manager_id`), tampilkan dropdown pemilihan atasan lain (bukan dirinya) dan tombol 'Tunjuk Pengganti' yang memanggil API `assignReplacementManager`.

- Kolom 'Pengganti' dan 'Verifikasi HR' tampil di tabel permintaan cuti
- Atasan pemohon yang belum memilih pengganti dapat memilih dari daftar atasan lain dan menyimpannya via `assignReplacementManager`
- Atasan tidak dapat memilih dirinya sendiri sebagai pengganti

```tsx
// In LeaveList props and rows:
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actor?: Employee;
  managers?: Employee[];
  onUpdated?: () => void;
}

// Inside table headers:
<th scope="col">Pengganti</th>
<th scope="col">Verifikasi HR</th>

// Inside row render:
<td>
  {r.replacement_manager_id ? (
    managers?.find((m) => m.id === r.replacement_manager_id)?.name || r.replacement_manager_id
  ) : actor?.id === r.employeeId && actor.role === "manager" ? (
    <ReplacementSelector request={r} actorId={actor.id} managers={managers?.filter((m) => m.id !== actor.id) || []} onAssigned={onUpdated} />
  ) : (
    <span className="leave-muted">—</span>
  )}
</td>
<td>
  {r.hr_verified_at ? (
    <span className="leave-badge-info" title={r.hr_review_note || "Terverifikasi"}>Terverifikasi</span>
  ) : (
    <span className="leave-muted">Belum</span>
  )}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan alur cuti atasan pada LeaveWorkspace

Perbarui `LeaveWorkspace` agar mengenali peran 'hrd' pada dropdown ganti aktor (menampilkan label 'HRD' jika role 'hrd'). Jika aktor yang dipilih adalah HRD, tampilkan komponen `LeaveHRPanel`. Izinkan atasan (`manager`) untuk mengajukan cuti dengan menampilkan `LeaveRequestForm` selain `LeaveReviewPanel` (sesuai gateway GW-LV-PEMOHON). Teruskan daftar atasan ke `LeaveList` untuk mendukung pemilihan atasan pengganti.

- Dropdown 'Masuk sebagai' memuat karyawan berstatus HRD dengan label '(HRD)'
- Atasan dapat melihat form pengajuan cuti (`LeaveRequestForm`) sekaligus panel review (`LeaveReviewPanel`)
- Pengguna HRD melihat panel verifikasi cuti (`LeaveHRPanel`) dan daftar semua cuti

```tsx
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const managers = employees.filter((e) => e.role === "manager");

// In actor select option:
<option key={e.id} value={e.id}>
  {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
</option>

// In grid body:
{actor && (
  <div className="leave-grid">
    <div>
      {isHRD && <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />}
      {isManager && <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />}
      {!isHRD && <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />}
    </div>
    <LeaveList
      title={isHRD || isManager ? "Semua permintaan" : "Permintaan saya"}
      requests={requests}
      showEmployee={isHRD || isManager}
      actor={actor}
      managers={managers}
      onUpdated={reload}
    />
  </div>
)}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui pengujian domain NewRequest agar mengizinkan atasan mengajukan cuti dan tambahkan pengujian penunjukan pengganti serta verifikasi HRD

Sesuaikan pengujian lama TestOnlyEmployeesSubmit karena berdasarkan GW-LV-PEMOHON sekarang atasan (RoleManager) diizinkan mengajukan cuti, sedangkan role di luar employee/manager (misal RoleHRD) tetap ditolak dengan ErrForbidden. Tambahkan test case baru untuk validasi AssignReplacement (LV-034): hanya pemohon yang berstatus manager yang dapat menunjuk, tidak boleh menunjuk diri sendiri (ErrSelfReplacement), dan pengganti harus berstatus manager. Tambahkan test case baru untuk VerifyHR (LV-035): hanya pengguna berstatus HRD (RoleHRD) yang dapat memverifikasi, dan catatan tidak boleh melebihi 300 karakter (ErrHRNoteTooLong).

- `go test ./backend/internal/leave/domain/...` berjalan sukses tanpa kegagalan.
- Pemohon dengan peran RoleManager berhasil membuat LeaveRequest baru.
- Pemohon selain karyawan/atasan ditolak saat mengajukan cuti.
- `AssignReplacement` menolak penunjukan diri sendiri atau non-manager dengan `ErrSelfReplacement`.
- `VerifyHR` menolak aktor non-HRD dengan `ErrForbidden` dan menolak catatan > 300 karakter dengan `ErrHRNoteTooLong`.

```go
func TestNewRequestAllowsManager(t *testing.T) {
	req, err := NewRequest(budi, day(17), day(19), "Cuti tahunan", now)
	if err != nil {
		t.Fatalf("manager should be allowed to submit: %v", err)
	}
	if req.EmployeeID != budi.ID {
		t.Fatalf("expected employee id %s, got %s", budi.ID, req.EmployeeID)
	}
}

func TestAssignReplacementGuards(t *testing.T) {
	m2 := Employee{ID: "e-siti", Name: "Siti", Role: RoleManager}
	req := LeaveRequest{ID: "r1", EmployeeID: budi.ID, Status: StatusSubmitted}
	// Self replacement rejected
	if _, err := AssignReplacement(req, budi, budi); !errors.Is(err, ErrSelfReplacement) {
		t.Fatalf("want ErrSelfReplacement, got %v", err)
	}
	// Replacement must be manager
	if _, err := AssignReplacement(req, budi, rina); !errors.Is(err, ErrSelfReplacement) {
		t.Fatalf("want ErrSelfReplacement for non-manager, got %v", err)
	}
	// Success
	updated, err := AssignReplacement(req, budi, m2)
	if err != nil || updated.ReplacementManagerID != m2.ID {
		t.Fatalf("unexpected assign result: %v %+v", err, updated)
	}
}

func TestVerifyHRGuards(t *testing.T) {
	hrd := Employee{ID: "e-hr", Name: "HR Admin", Role: RoleHRD}
	req := LeaveRequest{ID: "r1", EmployeeID: budi.ID, Status: StatusSubmitted}
	if _, err := VerifyHR(req, budi, "ok", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-hrd, got %v", err)
	}
	longNote := strings.Repeat("a", 301)
	if _, err := VerifyHR(req, hrd, longNote, now); !errors.Is(err, ErrHRNoteTooLong) {
		t.Fatalf("want ErrHRNoteTooLong, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method mock SaveReplacementManager dan SaveHRVerification serta data HRD pada leavetest.Store

Perbarui `leavetest.Store` agar mengimplementasikan interface `application.Store` yang baru. Tambahkan karyawan berstatus HRD (misal `e-dewi` dengan role `domain.RoleHRD`) dan atasan kedua (misal `e-siti` dengan role `domain.RoleManager`) ke dalam inisialisasi `NewStore`. Tambahkan method `SaveReplacementManager(ctx context.Context, id, replacementID, trace string) error` dan `SaveHRVerification(ctx context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error` yang memperbarui data memori `Saved` dan mencatat event ke `Log`.

- `leavetest.Store` mengimplementasikan seluruh method pada `application.Store` tanpa error kompilasi.
- `SaveReplacementManager` memperbarui `ReplacementManagerID` dan mencatat trace `LV-034` ke `Log`.
- `SaveHRVerification` memperbarui atribut HR dan mencatat trace `LV-035` ke `Log`.

```go
// In NewStore People map:
"e-siti": {ID: "e-siti", Name: "Siti", Role: domain.RoleManager},
"e-dewi": {ID: "e-dewi", Name: "Dewi", Role: domain.RoleHRD},

func (s *Store) SaveReplacementManager(_ context.Context, id, replacementID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.ReplacementManagerID = replacementID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) SaveHRVerification(_ context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRReviewerID = hrID
	r.HRReviewNote = note
	r.HRVerifiedAt = &verifiedAt
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go

Tambahkan pengujian usecase AssignReplacement dan VerifyHR pada Service

Tambahkan fungsi uji `TestAssignReplacement` dan `TestVerifyHR` pada application package. Pada `TestAssignReplacement`, verifikasi bahwa atasan dapat menunjuk manajer lain sebagai pengganti, data tersimpan, dan trace event tercatat sebagai `LV-034`. Pada `TestVerifyHR`, verifikasi bahwa HRD dapat memverifikasi permintaan, menyimpan catatan verifikasi, dan mencatat trace event `LV-035`.

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- `AssignReplacement` berhasil memvalidasi aktor atasan pengganti dan mencatat event trace `LV-034`.
- `VerifyHR` berhasil memvalidasi peran HRD dan mencatat event trace `LV-035`.

```go
func TestAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Manager submits leave request
	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	updated, err := svc.AssignReplacement(context.Background(), "e-budi", req.ID, "e-siti")
	if err != nil {
		t.Fatalf("assign replacement: %v", err)
	}
	if updated.ReplacementManagerID != "e-siti" {
		t.Fatalf("want e-siti, got %s", updated.ReplacementManagerID)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-034" {
		t.Fatalf("want LV-034 trace, got %+v", store.Log)
	}
}

func TestVerifyHR(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	updated, err := svc.VerifyHR(context.Background(), "e-dewi", req.ID, "Disetujui HRD")
	if err != nil {
		t.Fatalf("verify hr: %v", err)
	}
	if updated.HRReviewNote != "Disetujui HRD" || updated.HRReviewerID != "e-dewi" {
		t.Fatalf("unexpected hr verification data: %+v", updated)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-035" {
		t.Fatalf("want LV-035 trace, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambahkan pengujian HTTP handler untuk endpoint assign replacement dan verify HR

Tambahkan pengujian HTTP untuk rute `POST /leave-requests/{id}/assign-replacement` dan `POST /leave-requests/{id}/verify-hr`. Uji alur sukses: aktor manager menunjuk manager lain mengembalikan HTTP 200 OK dengan field `replacement_manager_id`, aktor HRD memverifikasi dengan catatan mengembalikan HTTP 200 OK. Uji juga skenario gagal: aktor menunjuk diri sendiri mengembalikan HTTP 400 Bad Request, aktor non-HR memverifikasi cuti mengembalikan HTTP 403 Forbidden.

- `go test ./backend/internal/leave/adapter/http/...` lulus semua pengujian.
- Pemanggilan endpoint `POST /leave-requests/{id}/assign-replacement` merespons 200 OK jika valid dan 400 jika menunjuk diri sendiri.
- Pemanggilan endpoint `POST /leave-requests/{id}/verify-hr` merespons 403 Forbidden jika bukan HRD dan 200 OK jika verifikasi valid.

```go
func TestAssignReplacementAndVerifyHREndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Assign replacement to self -> fail
	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacement_manager_id":"e-budi"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for self replacement, got %d", code)
	}

	// Assign replacement to Siti -> ok
	code, body = call(t, h, "POST", "/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacement_manager_id":"e-siti"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}

	// Verify by non-HR -> fail
	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/verify-hr", "e-rina", `{"note":"ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hr, got %d", code)
	}

	// Verify by HR -> ok
	code, body = call(t, h, "POST", "/leave-requests/"+id+"/verify-hr", "e-dewi", `{"note":"Disetujui HRD"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test untuk komponen LeaveHRPanel (LV-035)

Buat file pengujian untuk komponen `LeaveHRPanel` menggunakan Vitest dan React Testing Library. Uji bahwa panel hanya menampilkan daftar permintaan berstatus SUBMITTED yang belum diverifikasi HR (`!r.hr_verified_at`). Uji pemanggilan API `verifyHRLeaveRequest` saat tombol verifikasi diklik bersama catatan (maksimal 300 karakter), dan verifikasi bahwa callback `onVerified` dipanggil.

- Pengujian pada `leave-hr-panel.test.tsx` berjalan sukses dengan Vitest.
- Daftar hanya menampilkan cuti atasan yang belum diverifikasi HR (`!hr_verified_at`).
- `verifyHRLeaveRequest` dipanggil dengan parameter `actorId`, `id`, dan `note` yang sesuai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const sample: api.LeaveRequest = {
  id: "r-mgr",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti atasan",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("renders unverified requests and submits verification with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ ...sample, hr_review_note: "Catatan HR" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-dewi" requests={[sample]} onVerified={onVerified} />);

    expect(screen.getByText("Budi · 3 hari")).toBeInTheDocument();
    const textarea = screen.getByPlaceholderText("Catatan verifikasi (maks 300 karakter)");
    await userEvent.type(textarea, "Catatan HR");
    await userEvent.click(screen.getByRole("button", { name: /verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-dewi", "r-mgr", "Catatan HR");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah verifikasi HRD (LV-035) dapat menolak/mereject pengajuan atau hanya bersifat catatan verifikasi tanpa mengubah status akhir menjadi REJECTED?
- Apakah penunjukan atasan pengganti (LV-034) memerlukan persetujuan/konfirmasi dari atasan pengganti yang ditunjuk sebelum cuti dapat disetujui?
- BPMN memodelkan parallelGateway GW-LV-SIAP-SPLIT dan GW-LV-SIAP-JOIN antara penunjukan pengganti dan verifikasi cuti oleh HRD, namun BPMN tidak menyebutkan secara spesifik apakah tinjauan manajer utama (LV-002) harus diblokir hingga kedua task ini selesai atau apakah ada urutan tertentu antara LV-034 dan LV-035.
- Apakah atasan pengganti yang ditunjuk pada LV-034 harus memberikan konfirmasi/persetujuan khusus sebelum cuti atasan diajukan ke tahap berikutnya?
- Apakah verifikasi HRD (LV-035) harus selesai sebelum atau sesudah atasan menunjuk atasan pengganti (LV-034), mengingat keduanya berada dalam parallel split GW-LV-SIAP-SPLIT?
- Apakah verifikasi HRD (LV-035) dan penunjukan atasan pengganti (LV-034) harus diselesaikan sebelum persetujuan akhir cuti atasan (LV-003) diizinkan, atau dapat dieksekusi secara independen?
- Apakah atasan pengganti yang ditunjuk harus memberikan konfirmasi penerimaan penunjukan sebelum permohonan cuti diproses lebih lanjut?
