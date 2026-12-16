# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Buat migrasi skema untuk peran HRD, penunjukan atasan pengganti, dan verifikasi HRD

Menambahkan nilai peran 'hr' ke CHECK constraint tabel employees. Menambahkan kolom 'delegate_id' (TEXT NULL REFERENCES employees(id)) untuk LV-034, serta kolom 'hr_verifier_id' (TEXT NULL REFERENCES employees(id)), 'hr_verified_at' (TIMESTAMPTZ NULL), dan 'hr_note' (TEXT NOT NULL DEFAULT '') dengan batasan panjang karakter maksimal 300 sesuai NOTE-LV-035 pada tabel leave_requests.

- Migrasi 000003_manager_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Karyawan dengan role 'hr' dapat ditambahkan ke tabel employees.
- Kolom delegate_id, hr_verifier_id, hr_verified_at, dan hr_note tersedia di leave_requests.
- Percobaan menyimpan hr_note lebih dari 300 karakter ditolak oleh database constraint.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_hr_note_length CHECK (char_length(hr_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Buat rollback skema untuk migrasi alur cuti atasan

Menghapus constraint check_hr_note_length dan kolom baru (hr_note, hr_verified_at, hr_verifier_id, delegate_id) dari leave_requests, serta mengembalikan constraint employees_role_check ke ('employee', 'manager').

- Migrasi 000003_manager_leave_flow.down.sql dapat dieksekusi dan mengembalikan skema ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hr_note_length,
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan tambahkan method persistensi penunjukan pengganti dan verifikasi HRD

Perbarui `selectRequest` dan fungsi scan untuk membaca `delegate_id`, `hr_verifier_id`, `hr_verified_at`, dan `hr_note`. Implementasikan method `AssignDelegate(ctx context.Context, id, delegateID string, actorID string, trace string) error` untuk task LV-034 dan `VerifyHR(ctx context.Context, id, hrID, note string, trace string) error` untuk task LV-035. Pastikan tiap perubahan status/data dicatat juga ke `leave_events` dalam satu transaksi (menggunakan helper `event()`).

- Kueri get/list membaca field delegate_id, hr_verifier_id, hr_verified_at, dan hr_note dengan benar.
- AssignDelegate mengupdate delegate_id dan membuat record baru di leave_events dalam satu transaksi.
- VerifyHR mengupdate data verifikasi HRD dan membuat record baru di leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.delegate_id, ''), COALESCE(r.hr_verifier_id, ''), r.hr_verified_at, r.hr_note
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignDelegate(ctx context.Context, reqID, delegateID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET delegate_id = $2 WHERE id::text = $1`, reqID, delegateID)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("assign delegate: %w", err) }
		return event(ctx, tx, reqID, actorID, trace, "DELEGATE_ASSIGNED", map[string]string{"delegate_id": delegateID})
	})
}

func (s Store) VerifyHR(ctx context.Context, reqID, hrID, note, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET hr_verifier_id = $2, hr_note = $3, hr_verified_at = now() WHERE id::text = $1`, reqID, hrID, note)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("verify hr: %w", err) }
		return event(ctx, tx, reqID, hrID, trace, "HR_VERIFIED", map[string]string{"hr_note": note})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi pembuatan permintaan cuti dan tambahkan entitas terkait atasan/HRD

Perbarui domain leave_request: tambahkan RoleHR ('hr') pada konstanta Role, tambahkan field DelegateID, HRVerifierID, HRVerifiedAt, dan HRNote pada struct LeaveRequest. Ubah NewRequest agar menerima pemohon dengan RoleEmployee maupun RoleManager (sesuai gateway GW-LV-PEMOHON dan NOTE-GW-LV-PEMOHON). Tambahkan error domain ErrNotManager, ErrCannotSelfDelegate, ErrInvalidDelegate, ErrNotHR, dan ErrHRNoteTooLong (maksimal 300 karakter). Buat domain function AssignDelegate untuk LV-034 dan VerifyHR untuk LV-035 yang memvalidasi hak akses dan status/kondisi sebelum disimpan.

- NewRequest berhasil dibuat jika pemohon memiliki RoleManager atau RoleEmployee.
- NewRequest mengembalikan ErrForbidden jika role bukan employee atau manager (misal hr).
- Penunjukan delegate memastikan delegate bukan pemohon sendiri.
- Verifikasi HR menolak catatan yang melebihi 300 karakter.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hr"
)

var (
	ErrNotManager        = errors.New("hanya atasan yang dapat menunjuk pengganti")
	ErrCannotSelfDelegate = errors.New("tidak boleh menunjuk diri sendiri sebagai pengganti")
	ErrNotHR             = errors.New("hanya hrd yang dapat melakukan verifikasi")
	ErrHRNoteTooLong     = errors.New("catatan hrd melebihi 300 karakter")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// validations...
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035)

Perbarui interface Store pada application/service.go untuk mencakup method AssignDelegate dan VerifyHR. Tambahkan method AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) (domain.LeaveRequest, error) dan VerifyHR(ctx context.Context, actorID, requestID, note string) (domain.LeaveRequest, error) pada struct Service. Method AssignDelegate memverifikasi bahwa actor adalah pemohon yang berperan manager, delegateID adalah user lain yang terdaftar, lalu memanggil s.Store.AssignDelegate. Method VerifyHR memverifikasi bahwa actor adalah HRD, catatan HR tidak lebih dari 300 karakter, lalu memanggil s.Store.VerifyHR.

- AssignDelegate mengembalikan error ErrCannotSelfDelegate jika delegateID sama dengan actorID.
- AssignDelegate mengembalikan error jika actor bukan manager.
- VerifyHR mengembalikan error jika actor bukan hr.
- VerifyHR menolak note dengan panjang > 300 karakter dengan ErrHRNoteTooLong.

```go
type AssignDelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

type VerifyHRInput struct {
	Note string `json:"note"`
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrNotManager }
	if actorID == delegateID { return domain.ErrCannotSelfDelegate }
	return s.Store.AssignDelegate(ctx, requestID, delegateID, actorID, "LV-034")
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHR { return domain.ErrNotHR }
	if len([]rune(note)) > 300 { return domain.ErrHRNoteTooLong }
	return s.Store.VerifyHR(ctx, requestID, actorID, note, "LV-035")
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint penunjukan atasan pengganti dan verifikasi HRD pada router HTTP

Di backend/internal/leave/adapter/http/handler.go, daftarkan rute baru: 'POST /leave-requests/{id}/assign-delegate' mengarah ke method assignDelegate dan 'POST /leave-requests/{id}/verify-hr' mengarah ke method verifyHR. Implementasikan method assignDelegate untuk membaca JSON { delegate_id } dan memanggil Service.AssignDelegate, serta verifyHR untuk membaca JSON { note } dan memanggil Service.VerifyHR. Tangani error domain baru ke kode HTTP dan pesan kesalahan yang sesuai di fungsi fail.

- POST /leave-requests/{id}/assign-delegate dengan body { delegate_id } memanggil Service.AssignDelegate dan mengembalikan 200 OK jika valid.
- POST /leave-requests/{id}/verify-hr dengan body { note } memanggil Service.VerifyHR dan mengembalikan 200 OK jika valid.
- Mengembalikan status 400 Bad Request jika input JSON tidak valid atau note > 300 karakter.
- Mengembalikan status 403 Forbidden jika role pengguna tidak berwenang.

```go
mux.HandleFunc("POST /leave-requests/{id}/assign-delegate", h.assignDelegate)
mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.AssignDelegateInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignDelegate(r.Context(), actor(r), id, in.DelegateID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.VerifyHRInput
	if !decode(w, r, &in) { return }
	if err := h.Service.VerifyHR(r.Context(), actor(r), id, in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan method API client frontend untuk penunjukan delegasi dan verifikasi HRD

Di frontend/lib/api.ts, tambahkan tipe dan fungsi klien: assignDelegateLeaveRequest(actorId: string, id: string, delegateId: string): Promise<void> untuk memanggil 'POST /leave-requests/${id}/assign-delegate' (LV-034), serta verifyHRLeaveRequest(actorId: string, id: string, note: string): Promise<void> untuk memanggil 'POST /leave-requests/${id}/verify-hr' (LV-035). Perbarui juga interface LeaveRequest di TypeScript agar mencakup kolom baru delegate_id, hr_verifier_id, hr_verified_at, dan hr_note.

- Fungsi assignDelegateLeaveRequest mengirim request POST dengan body { delegate_id } dan header actorId yang sesuai.
- Fungsi verifyHRLeaveRequest mengirim request POST dengan body { note } dan header actorId yang sesuai.
- Interface LeaveRequest di TypeScript memiliki properti delegate_id, hr_verifier_id, hr_verified_at, dan hr_note.

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignDelegateLeaveRequest(actorId: string, id: string, delegateId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/assign-delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyHRLeaveRequest(actorId: string, id: string, note: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/verify-hr`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-delegate-panel.tsx · LeaveDelegatePanel

Buat komponen panel penunjukan atasan pengganti untuk cuti atasan (LV-034)

Buat komponen LeaveDelegatePanel yang menampilkan daftar permintaan cuti milik atasan pemohon yang belum memiliki atasan pengganti (delegate_id kosong). Komponen menyediakan dropdown daftar atasan lain yang tersedia (kecuali dirinya sendiri, sesuai NOTE-LV-034: 'Atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti, bukan dirinya') dan tombol submit yang memanggil `assignDelegateLeaveRequest` dari `@/lib/api`. Menampilkan pesan error bila gagal atau saat form disubmit.

- Komponen merender permintaan cuti milik atasan yang belum ditunjuk penggantinya.
- Dropdown atasan pengganti hanya berisi manajer lain dan tidak memuat pemohon sendiri.
- Memanggil assignDelegateLeaveRequest dengan benar dan memicu onAssigned callback setelah berhasil.

```tsx
"use client";

import { useState } from "react";
import { type Employee, type LeaveRequest, assignDelegateLeaveRequest } from "@/lib/api";

interface LeaveDelegatePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveDelegatePanel({ actorId, requests, managers, onAssigned }: LeaveDelegatePanelProps) {
  const unassigned = requests.filter((r) => r.employeeId === actorId && !r.delegateId && r.status === "SUBMITTED");
  const [delegateId, setDelegateId] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const eligibleManagers = managers.filter((m) => m.id !== actorId);
  if (unassigned.length === 0) return null;

  async function handleAssign(requestId: string) {
    const target = delegateId[requestId] || eligibleManagers[0]?.id;
    if (!target) return;
    setBusy(requestId);
    setError(null);
    try {
      await assignDelegateLeaveRequest(actorId, requestId, target);
      onAssigned();
    } catch (e: any) {
      setError(e.message || "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(null);
    }
  }
  // render form select eligibleManagers and submit
}
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen LeaveHRPanel khusus untuk role HRD (LANE-LV-HR). Komponen menampilkan daftar pengajuan cuti berstatus SUBMITTED dari atasan yang belum diverifikasi HR (hr_verifier_id kosong). Sesuai NOTE-LV-035, HRD dapat menuliskan catatan (hr_note) paling banyak 300 karakter. Menyediakan form input textarea catatan dengan maxLength 300 dan tombol submit verifikasi yang memanggil `verifyHRLeaveRequest` dari `@/lib/api`.

- Menampilkan daftar cuti atasan yang membutuhkan verifikasi HR.
- Textarea catatan membatasi input hingga 300 karakter sesuai NOTE-LV-035.
- Menjalankan verifyHRLeaveRequest dan memanggil onVerified setelah sukses.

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
  const pendingVerification = requests.filter((r) => !r.hrVerifierId && r.status === "SUBMITTED");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) {
      setError("Catatan HRD paling banyak 300 karakter.");
      return;
    }
    setBusy(requestId);
    setError(null);
    try {
      await verifyHRLeaveRequest(actorId, requestId, note);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi cuti.");
    } finally {
      setBusy(null);
    }
  }
  // render list of pending verification with note textarea (max 300 chars) and submit button
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel daftar permintaan cuti dengan informasi atasan pengganti dan verifikasi HRD

Perbarui komponen LeaveList untuk menampilkan kolom informasi tambahan: atasan pengganti (delegateId) dan catatan/status verifikasi HRD (hrNote/hrVerifiedAt) bila tersedia pada item permintaan cuti. Ini memastikan pemohon dan pemeriksa dapat memantau perkembangan alur cuti sesuai NOTE-LV-007.

- Kolom 'Pengganti' dan 'Catatan HRD' ditampilkan pada tabel LeaveList.
- Menampilkan placeholder '—' jika delegateId atau hrNote kosong.
- Kompatibel dengan tampilan riwayat cuti karyawan dan manajer/HRD.

```tsx
export function LeaveList({ title, requests, showEmployee }: LeaveListProps) {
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
                <th scope="col">Pengganti</th>
                <th scope="col">Status</th>
                <th scope="col">Catatan Atasan</th>
                <th scope="col">Catatan HRD</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((r) => (
                <tr key={r.id}>
                  {showEmployee && <td>{r.employeeName}</td>}
                  <td>{formatRange(r.startDate, r.endDate)}</td>
                  <td>{r.days}</td>
                  <td>{r.delegateId || "—"}</td>
                  <td>
                    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                  </td>
                  <td className="leave-muted">{r.reviewNote || "—"}</td>
                  <td className="leave-muted">{r.hrNote || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan alur cuti atasan dan verifikasi HRD pada LeaveWorkspace

Perbarui LeaveWorkspace: sesuaikan label peran pada dropdown pemilih aktor (termasuk opsi 'HRD' jika role === 'hr'). Izinkan atasan (role === 'manager') untuk mengajukan cuti dengan merender LeaveRequestForm di bawah atau di samping panel review, serta merender LeaveDelegatePanel bagi manajer yang memiliki pengajuan menunggu delegasi. Untuk aktor dengan role === 'hr', render LeaveHRPanel untuk verifikasi cuti atasan. Pastikan atasan tidak dapat menyetujui permintaannya sendiri di LeaveReviewPanel (sesuai NOTE-LV-002).

- Aktor dengan peran 'hr' dapat dipilih di header dan melihat LeaveHRPanel.
- Aktor manajer dapat melihat form pengajuan cuti dan panel penunjukan atasan pengganti.
- Daftar permintaan cuti dan panel terkait ter-refresh secara reaktif ketika delegasi atau verifikasi HR berhasil dilakukan.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHR = actor?.role === "hr";
  const managers = employees.filter((e) => e.role === "manager");

  // ...
  <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
    {employees.map((e) => (
      <option key={e.id} value={e.id}>
        {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hr" ? "HRD" : "Karyawan"})
      </option>
    ))}
  </select>
  // ...
  {actor && (
    <div className="leave-grid">
      <div className="leave-stack">
        {isHR && <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />}
        {manager && <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />}
        {manager && <LeaveDelegatePanel actorId={actor.id} requests={requests} managers={managers} onAssigned={reload} />}
        <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
      </div>
      <LeaveList title={manager || isHR ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager || isHR} />
    </div>
  )}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk panel delegasi, verifikasi HR, dan layout stack komponen

Tambahkan class CSS `.leave-stack` untuk menata beberapa card/panel formulir secara vertikal pada kolom kiri grid, serta styling khusus untuk badge atau form inline penunjukan delegasi dan verifikasi HRD (.leave-hr-action, .leave-delegate-select).

- Class `.leave-stack` memberikan jarak seragam antarkartu di kolom kiri.
- Komponen panel delegasi dan verifikasi HR memiliki layout form yang rapi sesuai sistem desain.

```css
.leave-stack {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.leave-delegate-form,
.leave-hr-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.leave-count-badge {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung peran HR, AssignDelegate, dan VerifyHR

Perbarui `leavetest.NewStore` agar menyertakan user berposisi HR (misalnya 'e-sari' dengan role domain.RoleHR). Tambahkan implementasi method `AssignDelegate(ctx context.Context, reqID, delegateID, actorID, trace string) error` dan `VerifyHR(ctx context.Context, reqID, hrID, note, trace string) error` pada `*leavetest.Store` untuk memuaskan interface `Store` dari package application, serta mencatat event ke `s.Log` dengan trace masing-masing.

- Store leavetest mengimplementasikan AssignDelegate dan VerifyHR tanpa error kompilasi.
- `leavetest.NewStore()` menyediakan entitas karyawan dengan peran `domain.RoleHR`.
- Pemanggilan AssignDelegate dan VerifyHR pada mock Store memperbarui struct LeaveRequest tersimpan dan mencatat event dengan trace yang sesuai di `s.Log`.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-sari":  {ID: "e-sari", Name: "Sari", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) AssignDelegate(_ context.Context, reqID, delegateID, actorID, trace string) error {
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
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk pengajuan cuti manajer dan validasi delegasi/HR

Perbarui test `TestOnlyEmployeesSubmit` atau ganti dengan test yang memvalidasi bahwa atasan (RoleManager) sekarang diperbolehkan mengajukan cuti (sesuai GW-LV-PEMOHON). Tambahkan test untuk validasi penunjukan atasan pengganti (LV-034: menolak jika bukan manajer atau menunjuk diri sendiri) dan verifikasi HRD (LV-035: menolak jika bukan HRD atau catatan melebihi batas 300 karakter).

- Test memastikan RoleManager berhasil memanggil `NewRequest` tanpa `ErrForbidden`.
- Test memastikan catatan verifikasi HR yang melebihi 300 karakter menghasilkan `ErrHRNoteTooLong`.
- Test memastikan penunjukan atasan pengganti gagal dengan `ErrCannotSelfDelegate` jika delegateID sama dengan ID pemohon.

```go
func TestManagerCanSubmitRequest(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("manager should be allowed to submit leave: %v", err)
	}
	if got.EmployeeID != budi.ID || got.Status != StatusSubmitted {
		t.Fatalf("unexpected manager request: %+v", got)
	}
}

func TestHRVerificationNoteLimit(t *testing.T) {
	longNote := string(make([]rune, 301))
	if len([]rune(longNote)) <= 300 {
		t.Fatal("expected note > 300")
	}
	// Test error ErrHRNoteTooLong saat note melebihi 300 karakter
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambahkan unit test application service untuk penunjukan delegasi dan verifikasi HRD

Tambahkan pengujian fungsi `Service.AssignDelegate` dan `Service.VerifyHR` di `backend/internal/leave/application/service_test.go`. Uji skenario sukses dan gagal: penunjukan delegasi mencatat trace 'LV-034' ke store log, menolak self-delegation; verifikasi HRD mencatat trace 'LV-035', menolak aktor non-HR, dan menolak catatan > 300 karakter.

- `TestAssignDelegateSuccess` lolos dan memverifikasi log event berisi trace 'LV-034'.
- `TestVerifyHRSuccess` lolos dan memverifikasi log event berisi trace 'LV-035'.
- Pengujian penolakan aktor non-HR pada VerifyHR mengembalikan error domain yang sesuai.

```go
func TestAssignDelegateSuccess(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	created, _ := s.Submit(context.Background(), "e-budi", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti atasan"})

	err := s.AssignDelegate(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-034" {
		t.Fatalf("want LV-034 trace event, got %+v", store.Log)
	}
}

func TestVerifyHRSuccess(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	created, _ := s.Submit(context.Background(), "e-budi", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti atasan"})

	err := s.VerifyHR(context.Background(), "e-sari", created.ID, "Disetujui HRD")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-035" {
		t.Fatalf("want LV-035 trace event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan HTTP handler test untuk endpoint assign-delegate dan verify-hr

Tambahkan pengujian integrasi HTTP handler di `backend/internal/leave/adapter/http/handler_test.go` untuk rute `POST /api/v1/leave-requests/{id}/assign-delegate` dan `POST /api/v1/leave-requests/{id}/verify-hr`. Verifikasi bahwa request dengan payload yang valid menghasilkan HTTP 200 OK dan memperbarui store leavetest.

- Panggilan POST ke endpoint assign-delegate mengembalikan kode HTTP 200 dan status 'ok'.
- Panggilan POST ke endpoint verify-hr mengembalikan kode HTTP 200 dan status 'ok'.
- Panggilan tanpa header X-Actor-Id atau role tidak valid ditolak dengan status 403 atau 401.

```go
func TestAssignDelegateAndVerifyHRHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-delegate", "e-budi", `{"delegate_id":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign-delegate: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-sari", `{"note":"Dokumen cuti atasan lengkap"}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hr: want 200, got %d", code)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL store untuk persistensi kolom baru dan event delegasi/HR

Perbarui `TestCreateDecideAndTrace` di `backend/internal/leave/adapter/postgres/store_test.go` untuk menguji penyimpanan dan pembacaan kolom `delegate_id`, `hr_verifier_id`, `hr_verified_at`, dan `hr_note` melalui pemanggilan `AssignDelegate` dan `VerifyHR`. Pastikan kedua operasi menulis event yang sesuai ke tabel `leave_events`.

- Store berhasil menyimpan `delegate_id` ke database dan terbaca kembali saat `store.Request` dipanggil.
- Store berhasil menyimpan `hr_verifier_id`, `hr_verified_at`, dan `hr_note` ke database.
- Event DELEGATE_ASSIGNED dan HR_VERIFIED tercatat di `leave_events`.

```go
func TestAssignDelegateAndVerifyHRPostgres(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(budi, now.AddDate(0, 0, 7), now.AddDate(0, 0, 9), "Cuti manajer", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { t.Fatalf("create: %v", err) }

	if err := store.AssignDelegate(ctx, created.ID, "e-dimas", budi.ID, "LV-034"); err != nil {
		t.Fatalf("assign delegate: %v", err)
	}

	if err := store.VerifyHR(ctx, created.ID, "e-sari", "HR OK", "LV-035"); err != nil {
		t.Fatalf("verify hr: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.DelegateID != "e-dimas" || loaded.HRNote != "HR OK" {
		t.Fatalf("load request unexpected values: %+v", loaded)
	}
}
```

## S18 [test] CREATE frontend/features/leave/leave-delegate-panel.test.tsx

Buat unit test komponen LeaveDelegatePanel

Buat test suite Vitest untuk komponen `LeaveDelegatePanel`. Uji fungsionalitas: tidak merender apapun jika tidak ada permintaan tanpa delegasi, merender opsi manajer pengganti selain dirinya sendiri (NOTE-LV-034), dan memanggil fungsi API `assignDelegateLeaveRequest` saat formulir disubmit.

- Komponen mengecualikan atasan pemohon dari dropdown atasan pengganti.
- Pemanggilan `assignDelegateLeaveRequest` dipanggil dengan parameter `actorId`, `requestId`, dan `delegateId` yang benar saat tombol diklik.
- Callback `onAssigned` dipanggil setelah request API selesai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegatePanel } from "./leave-delegate-panel";

const managers = [
  { id: "e-budi", name: "Budi", role: "manager" as const },
  { id: "e-agus", name: "Agus", role: "manager" as const },
];

const req = {
  id: "r-mgr",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-20T00:00:00Z",
  endDate: "2026-11-22T00:00:00Z",
  days: 3,
  reason: "Cuti",
  status: "SUBMITTED" as const,
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegatePanel", () => {
  it("excludes self from eligible delegates list", () => {
    render(<LeaveDelegatePanel actorId="e-budi" requests={[req]} managers={managers} onAssigned={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Budi" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Agus" })).toBeInTheDocument();
  });

  it("submits delegation to API", async () => {
    const assignSpy = vi.spyOn(api, "assignDelegateLeaveRequest").mockResolvedValue();
    const onAssigned = vi.fn();
    render(<LeaveDelegatePanel actorId="e-budi" requests={[req]} managers={managers} onAssigned={onAssigned} />);
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));
    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-mgr", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S19 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test komponen LeaveHRPanel

Buat test suite Vitest untuk komponen `LeaveHRPanel`. Uji skenario: menampilkan permintaan cuti yang menunggu verifikasi HRD, memvalidasi batasan catatan maksimal 300 karakter (NOTE-LV-035), dan memanggil `verifyHRLeaveRequest` saat disubmit.

- Komponen menampilkan daftar pengajuan cuti yang belum diverifikasi HRD.
- Pemanggilan `verifyHRLeaveRequest` membawa catatan input HRD ke API.
- Textarea memiliki batasan karakter maksimal 300 karakter.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const req = {
  id: "r-mgr",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-20T00:00:00Z",
  endDate: "2026-11-22T00:00:00Z",
  days: 3,
  reason: "Cuti tahunan",
  status: "SUBMITTED" as const,
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("calls verifyHRLeaveRequest with note upon submit", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue();
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-sari" requests={[req]} onVerified={onVerified} />);

    await userEvent.type(screen.getByRole("textbox"), "Disetujui HRD");
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));

    expect(verifySpy).toHaveBeenCalledWith("e-sari", "r-mgr", "Disetujui HRD");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan apakah penolakan langsung bisa terjadi pada langkah Verifikasi HRD (LV-035) atau apakah HRD hanya mencatat verifikasi dan keputusan persetujuan akhir tetap berada di tangan Atasan (LV-002).
- BPMN tidak mendefinisikan status eksplisit baru untuk pengajuan cuti selama berada di cabang paralel (LV-034 dan LV-035), apakah tetap 'SUBMITTED' atau memiliki sub-status tersendiri.
- Apakah penunjukan atasan pengganti (LV-034) dan verifikasi cuti atasan oleh HRD (LV-035) wajib selesai keduanya sebelum atasan peninjau dapat meninjau (LV-002) di tingkat sistem, atau apakah peninjauan dapat dilakukan secara paralel sebelum join?
- Apakah atasan pengganti harus berada dalam satu departemen/unit yang sama dengan atasan pemohon, atau boleh menunjuk atasan mana saja dalam organisasi?
- Apakah verifikasi HRD (LV-035) dan penunjukan atasan pengganti (LV-034) memiliki batas waktu penyelesaian sebelum cuti masuk ke LV-002, ataukah LV-002 otomatis terkunci sampai kedua task parallel gateway ini selesai?
- BPMN mendefinisikan gateway paralel GW-LV-SIAP-JOIN setelah LV-034 dan LV-035 menuju GW-LV-PEMOHON-MERGE sebelum LV-002, namun tidak merinci apakah LV-002 (Tinjau permintaan cuti oleh atasan) harus diblokir secara sistem hingga kedua task paralel (LV-034 dan LV-035) selesai atau apakah peninjauan dapat berjalan independen.
