# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_manager_leave_prep.up.sql

Buat migrasi skema untuk peran HRD dan persiapan cuti atasan

Menambahkan nilai peran 'hr' ke CHECK constraint tabel employees, memperbarui CHECK status pada tabel leave_requests untuk mendukung status persiapan atau langkah alur baru, menambahkan kolom delegate_id (merujuk ke employees, penunjukan atasan pengganti pada LV-034), hr_verifier_id (merujuk ke employees, pelaksana verifikasi HRD pada LV-035), hr_note (catatan verifikasi HRD dengan batasan maksimal 300 karakter), dan hr_verified_at. Menambahkan constraint bahwa delegate_id tidak boleh sama dengan employee_id.

- Migrasi dapat dieksekusi tanpa error pada database PostgreSQL yang berada pada revisi 000002.
- Role 'hr' dapat disimpan pada tabel employees.
- Kolom delegate_id, hr_verifier_id, hr_note, dan hr_verified_at terbentuk pada leave_requests dengan batasan panjang hr_note <= 300 karakter dan delegate_id tidak boleh sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_delegate_not_self CHECK (delegate_id IS NULL OR delegate_id <> employee_id),
    ADD CONSTRAINT check_hr_note_length CHECK (char_length(hr_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_prep.down.sql

Buat migrasi rollback untuk persiapan cuti atasan dan peran HRD

Menghapus kolom tambahan (delegate_id, hr_verifier_id, hr_note, hr_verified_at) dan constraint terkait dari leave_requests, serta mengembalikan constraint tabel employees ke role ('employee', 'manager').

- Migrasi down dapat dijalankan dan mengembalikan struktur skema leave_requests dan employees ke kondisi revisi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_delegate_not_self,
    DROP CONSTRAINT IF EXISTS check_hr_note_length,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_note,
    DROP COLUMN IF EXISTS hr_verified_at;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemindaian data leave_requests dengan kolom delegasi dan verifikasi HRD

Perbarui konstanta selectRequest serta fungsi pemindaian baris di Store untuk membaca kolom baru: delegate_id, hr_verifier_id, hr_note, dan hr_verified_at ke struct domain.LeaveRequest. Perbarui juga fungsi Create dan tambahkan fungsi penyimpanan delegasi atasan (LV-034) dan verifikasi HRD (LV-035) yang menyertakan pencatatan leave_events.

- Query selectRequest berhasil membaca kolom delegate_id, hr_verifier_id, hr_note, dan hr_verified_at.
- Method AssignDelegate berhasil memperbarui delegate_id dan menambahkan rekaman audit di leave_events dalam satu transaksi.
- Method VerifyHR berhasil mencatat hr_verifier_id, hr_note, hr_verified_at, dan menulis ke leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.delegate_id, ''), COALESCE(r.hr_verifier_id, ''), r.hr_note, r.hr_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignDelegate(ctx context.Context, id, actorID, delegateID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_id = $2
WHERE id::text = $1 AND employee_id = $3 AND (delegate_id IS NULL OR delegate_id = '')`,
			id, delegateID, actorID)
		if err != nil { return fmt.Errorf("assign delegate: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, trace, "DELEGATE_ASSIGNED", map[string]string{"delegate_id": delegateID})
	})
}

func (s Store) VerifyHR(ctx context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verifier_id = $2, hr_note = $3, hr_verified_at = $4
WHERE id::text = $1 AND hr_verifier_id IS NULL`,
			id, hrID, note, verifiedAt)
		if err != nil { return fmt.Errorf("verify hr: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", map[string]string{"note": note})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi pemohon cuti dan model domain untuk peran atasan dan HRD

Perbarui domain.Role dengan menambahkan RoleHR = "hr". Perbarui fungsi domain.NewRequest agar menerima pemohon dengan RoleEmployee maupun RoleManager sesuai GW-LV-PEMOHON ("Atasan juga boleh mengajukan cuti"). Tambahkan field DelegateID, HRVerifierID, HRNote, dan HRVerifiedAt pada struct LeaveRequest. Buat konstanta trace baru jika dibutuhkan (TraceAssignDelegate = "LV-034", TraceVerifyHR = "LV-035") serta method pembantu domain untuk validasi penunjukan atasan pengganti (delegate bukan diri sendiri dan berstatus aktif/manajer) dan verifikasi HR (maksimal 300 karakter).

- Karyawan dengan peran RoleManager dapat membuat LeaveRequest baru tanpa mendapatkan ErrForbidden.
- Pengguna selain RoleEmployee dan RoleManager tetap ditolak dengan ErrForbidden.
- Struct LeaveRequest memuat field DelegateID, HRVerifierID, HRNote, dan HRVerifiedAt.

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHR       = "hr"
)

const (
	TraceAssignDelegate = "LV-034"
	TraceVerifyHR       = "LV-035"
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method penunjukan atasan pengganti dan verifikasi HRD pada Service aplikasi

Tambahkan method AssignDelegate (LV-034) dan VerifyHR (LV-035) ke dalam struct Service dan interface Store. AssignDelegate memvalidasi bahwa aktor adalah pemilik permintaan (pemohon yang berstatus atasan) dan delegateID yang ditunjuk bukan dirinya sendiri. VerifyHR memvalidasi bahwa aktor memiliki peran 'hr' dan panjang catatan maksimal 300 karakter sesuai NOTE-LV-035. Pastikan juga peninjauan LV-002 pada method Review memvalidasi bahwa jika pemohon adalah atasan, langkah LV-034 dan LV-035 sudah terlaksana.

- AssignDelegate menolak jika aktor bukan berstatus pemohon atasan atau menunjuk diri sendiri sebagai pengganti.
- VerifyHR menolak jika aktor bukan HRD atau note melebihi 300 karakter.
- Store.AssignDelegate dan Store.VerifyHR terpanggil dengan timestamp dan trace audit yang sesuai.

```go
func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	if actorID == delegateID {
		return domain.ErrConflict
	}
	return s.Store.AssignDelegate(ctx, requestID, actorID, delegateID, domain.TraceAssignDelegate)
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHR {
		return domain.ErrForbidden
	}
	if len([]rune(note)) > 300 {
		return domain.ErrReasonTooLong
	}
	return s.Store.VerifyHR(ctx, requestID, actorID, note, s.Now(), domain.TraceVerifyHR)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk penunjukan atasan pengganti dan verifikasi HRD

Tambahkan route POST /leave-requests/{id}/delegate dan POST /leave-requests/{id}/verify-hr pada mux di fungsi Register. Implementasikan fungsi handler assignDelegate untuk menangani payload JSON {"delegate_id": string} dan verifyHR untuk payload JSON {"note": string}. Pastikan handler membaca actor dari header otentikasi/konteks permintaan, memvalidasi input dengan decode(), memanggil use case Service yang sesuai, dan mengembalikan HTTP 200/204 atau kode status kegagalan yang tepat.

- POST /leave-requests/{id}/delegate mengembalikan HTTP 200 saat berhasil menunjuk delegasi atasan.
- POST /leave-requests/{id}/verify-hr mengembalikan HTTP 200 saat HRD berhasil memverifikasi pengajuan.
- Format respon error mengikuti format problem JSON standar sistem.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /leave-requests/{id}/delegate", h.assignDelegate)
	mux.HandleFunc("POST /leave-requests/{id}/verify-hr", h.verifyHR)
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct { DelegateID string `json:"delegate_id"` }
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignDelegate(r.Context(), actor(r), id, in.DelegateID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct { Note string `json:"note"` }
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.VerifyHR(r.Context(), actor(r), id, in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignDelegate

Perbarui klien API frontend untuk mendukung delegasi atasan dan verifikasi HRD

Perbarui tipe LeaveRequest di TypeScript dengan field delegate_id, hr_verifier_id, hr_note, dan hr_verified_at. Tambahkan fungsi assignDelegate(actorId: string, id: string, delegateId: string) untuk memanggil POST /leave-requests/${id}/delegate (LV-034), dan fungsi verifyHRLeaveRequest(actorId: string, id: string, note: string) untuk memanggil POST /leave-requests/${id}/verify-hr (LV-035).

- assignDelegate mengirimkan POST ke endpoint /leave-requests/${id}/delegate dengan header actorId dan payload delegate_id.
- verifyHRLeaveRequest mengirimkan POST ke endpoint /leave-requests/${id}/verify-hr dengan header actorId dan payload note.
- Interface LeaveRequest memiliki tipe untuk atribut delegate_id, hr_verifier_id, hr_note, dan hr_verified_at.

```ts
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

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui workspace cuti untuk mendukung peran HRD dan pengajuan oleh Atasan

Perbarui tampilan workspace agar mengenali peran 'hr' di samping 'manager' dan 'employee'. Izinkan Atasan (manager) untuk mengajukan cuti (GW-LV-PEMOHON: 'Atasan juga boleh mengajukan cuti') serta menunjuk atasan pengganti (LV-034). Tambahkan panel kerja khusus HRD (LV-035) untuk melakukan verifikasi cuti atasan.

- Pilihan login/aktor menampilkan label peran 'HRD' jika role karyawan adalah 'hr'.
- Pengguna dengan peran 'manager' dapat melihat form pengajuan cuti dan panel delegasi atasan pengganti.
- Pengguna dengan peran 'hr' melihat panel verifikasi cuti atasan.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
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
          <HRVerifyPanel actorId={actor.id} requests={requests} onVerified={reload} />
        ) : (
          <div className="leave-stack">
            <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
            {manager && (
              <>
                <DelegatePanel actorId={actor.id} requests={requests} employees={employees} onAssigned={reload} />
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              </>
            )}
          </div>
        )}
        <LeaveList title={manager || isHR ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager || isHR} />
      </div>
    )}
  </main>
);
```

## S9 [ui] CREATE frontend/features/leave/delegate-panel.tsx · DelegatePanel

Buat komponen panel penunjukan atasan pengganti (LV-034)

Buat komponen DelegatePanel untuk memungkinkan atasan yang mengajukan cuti memilih atasan pengganti dari daftar karyawan bertipe 'manager' selain dirinya sendiri, lalu memanggil fungsi assignDelegate(actorId, requestId, delegateId).

- Menampilkan daftar pengajuan cuti milik atasan yang belum memiliki delegateId.
- Daftar dropdown hanya menampilkan atasan (manager) lain dan tidak mencantumkan pemohon itu sendiri.
- Menampilkan pesan galat jika tombol tunjuk ditekan tanpa memilih pengganti.
- Memanggil API assignDelegate dan mengeksekusi onAssigned setelah berhasil.

```tsx
"use client";

import { useState } from "react";
import { type Employee, type LeaveRequest, APIError, assignDelegate } from "@/lib/api";

export function DelegatePanel({ actorId, requests, employees, onAssigned }: {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}) {
  const pendingDelegation = requests.filter((r) => r.employeeId === actorId && !r.delegateId && r.status === "SUBMITTED");
  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
  const [selectedDelegate, setSelectedDelegate] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (pendingDelegation.length === 0) return null;

  async function handleAssign(requestId: string) {
    const delegateId = selectedDelegate[requestId];
    if (!delegateId) { setError("Pilih atasan pengganti."); return; }
    setBusy(true);
    setError(null);
    try {
      await assignDelegate(actorId, requestId, delegateId);
      onAssigned();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
    } finally { setBusy(false); }
  }

  return (
    <section className="leave-card" aria-labelledby="delegate-panel-title">
      <h2 id="delegate-panel-title">Tunjuk Atasan Pengganti</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <ul className="leave-review">
        {pendingDelegation.map((req) => (
          <li key={req.id} className="leave-review__item">
            <p>{req.reason} ({req.days} hari)</p>
            <select
              value={selectedDelegate[req.id] || ""}
              onChange={(e) => setSelectedDelegate({ ...selectedDelegate, [req.id]: e.target.value })}
            >
              <option value="">Pilih atasan pengganti...</option>
              {managers.map((m) => (<option key={m.id} value={m.id}>{m.name}</option>))}
            </select>
            <button className="leave-button" disabled={busy} onClick={() => handleAssign(req.id)}>Tunjuk</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S10 [ui] CREATE frontend/features/leave/hr-verify-panel.tsx · HRVerifyPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen HRVerifyPanel untuk aktor HRD guna meninjau dan memverifikasi pengajuan cuti atasan yang belum diverifikasi, dengan catatan verifikasi opsional maksimal 300 karakter sesuai NOTE-LV-035.

- Menampilkan daftar permohonan yang belum diverifikasi HRD (hrVerifierId kosong/null).
- Membatasi input catatan HRD maksimal 300 karakter.
- Memanggil verifyHRLeaveRequest dan memperbarui data melalui callback onVerified.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, APIError, verifyHRLeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

export function HRVerifyPanel({ actorId, requests, onVerified }: {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}) {
  const unverified = requests.filter((r) => !r.hrVerifierId && r.status === "SUBMITTED");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) { setError("Catatan paling banyak 300 karakter."); return; }
    setBusy(true);
    setError(null);
    try {
      await verifyHRLeaveRequest(actorId, requestId, note);
      onVerified();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memverifikasi permintaan cuti.");
    } finally { setBusy(false); }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
                <p className="leave-muted">{formatRange(req.startDate, req.endDate)}</p>
                <p>{req.reason}</p>
              </div>
              <label className="leave-review__note">Catatan HRD (maks 300 karakter)</label>
              <textarea
                maxLength={300}
                rows={2}
                value={notes[req.id] || ""}
                onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
              />
              <button className="leave-button" disabled={busy} onClick={() => handleVerify(req.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi catatan HRD pada daftar pengajuan cuti

Perbarui komponen LeaveList agar kolom catatan menampilkan catatan atasan dan catatan HRD jika ada (sesuai NOTE-LV-007 dan NOTE-LV-035).

- Tabel cuti menampilkan hrNote di samping reviewNote bila tersedia.
- Bila hrNote kosong, tampilan tidak rusak dan tetap menampilkan reviewNote atau strip (—).

```tsx
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td className="leave-muted">
        <div>{r.reviewNote || "—"}</div>
        {r.hrNote && <div className="leave-note-hr"><small>HR: {r.hrNote}</small></div>}
      </td>
    </tr>
  ))}
</tbody>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk susunan form atasan dan catatan HRD

Tambahkan selector .leave-stack untuk menata form pengajuan dan panel delegasi bertumpuk secara rapi, serta .leave-note-hr untuk membedakan gaya visual catatan HRD di dalam tabel permintaan cuti.

- Komponen di dalam .leave-stack memiliki jarak pemisah 24px secara vertikal.
- Catatan HRD (.leave-note-hr) berukuran 0.8125rem dan miring (italic).

```css
.leave-stack {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.leave-note-hr {
  margin-top: 4px;
  color: var(--color-ink-muted);
  font-size: 0.8125rem;
  font-style: italic;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui pengujian pengajuan cuti domain untuk mengizinkan peran atasan

Ubah TestOnlyEmployeesSubmit menjadi TestSubmitAllowedRoles atau perbarui assertion agar Atasan (budi dengan RoleManager) diizinkan membuat permintaan cuti sesuai GW-LV-PEMOHON ("Atasan juga boleh mengajukan cuti"). Tambahkan juga pengujian bahwa peran lain (seperti peran HRD) tetap ditolak dengan ErrForbidden saat memanggil NewRequest.

- TestOnlyAllowedRolesSubmit lulus saat dijalankan dengan go test ./backend/internal/leave/domain/...
- NewRequest berhasil mengembalikan objek domain.LeaveRequest saat dipanggil dengan karyawan berstatus RoleManager
- NewRequest mengembalikan error domain.ErrForbidden saat dipanggil dengan peran RoleHR

```go
func TestOnlyAllowedRolesSubmit(t *testing.T) {
	// Manager is now allowed to submit
	if _, err := NewRequest(budi, day(17), day(17), "Acara keluarga", now); err != nil {
		t.Fatalf("manager should be allowed to submit, got %v", err)
	}

	hr := Employee{ID: "e-siti", Name: "Siti", Role: RoleHR}
	if _, err := NewRequest(hr, day(17), day(17), "x", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HR, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock Store leavetest untuk mendukung penunjukan atasan pengganti dan verifikasi HRD

Tambahkan entitas HRD pada NewStore (misalnya ID e-siti dengan peran RoleHR), serta implementasikan method AssignDelegate dan VerifyHR pada *leavetest.Store agar memenuhi interface Store yang dibutuhkan oleh application.Service saat unit test.

- leavetest.NewStore memiliki karyawan bertipe RoleHR ('e-siti')
- Method AssignDelegate dan VerifyHR terdefinisi pada *leavetest.Store dan mencatat Trace ke s.Log ('LV-034' dan 'LV-035')

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) AssignDelegate(_ context.Context, id, actorID, delegateID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.DelegateID = delegateID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) VerifyHR(_ context.Context, id, hrID, note string, verifiedAt time.Time, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRVerifierID = hrID
	r.HRNote = note
	r.HRVerifiedAt = &verifiedAt
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go

Tambahkan pengujian usecase Service untuk alur persiapan cuti atasan (LV-034 dan LV-035)

Tambahkan pengujian TestAssignDelegate dan TestVerifyHR pada package application. Uji bahwa penunjukan atasan pengganti (LV-034) hanya boleh dilakukan oleh atasan pemohon dengan memilih atasan lain (bukan dirinya sendiri, ErrConflict jika menunjuk diri sendiri), serta verifikasi HRD (LV-035) hanya boleh dilakukan oleh pengguna berstatus RoleHR dan menolak catatan di atas 300 karakter dengan ErrReasonTooLong.

- Pengujian TestAssignDelegateValidatesRules memverifikasi bahwa penunjukan diri sendiri mengembalikan domain.ErrConflict
- Pengujian TestVerifyHRValidatesRoleAndNoteLength memverifikasi bahwa aktor non-HR ditolak dengan domain.ErrForbidden dan catatan lebih dari 300 karakter ditolak dengan domain.ErrReasonTooLong
- Seluruh pengujian pada service_test.go lulus saat dijalankan dengan go test ./backend/internal/leave/application/...

```go
func TestAssignDelegateValidatesRules(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Cannot delegate to self
	err := svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict when delegating to self, got %v", err)
	}

	// Non-manager cannot delegate
	err = svc.AssignDelegate(context.Background(), "e-rina", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-manager, got %v", err)
	}
}

func TestVerifyHRValidatesRoleAndNoteLength(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Non-HR cannot verify
	err := svc.VerifyHR(context.Background(), "e-budi", req.ID, "ok")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-hr, got %v", err)
	}

	// Note > 300 chars rejected
	longNote := strings.Repeat("a", 301)
	err = svc.VerifyHR(context.Background(), "e-siti", req.ID, longNote)
	if !errors.Is(err, domain.ErrReasonTooLong) {
		t.Fatalf("want ErrReasonTooLong, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambahkan pengujian HTTP handler untuk endpoint POST delegate dan verify-hr

Tambahkan fungsi uji TestAssignDelegateEndpoint dan TestVerifyHREndpoint pada handler_test.go untuk memverifikasi pemanggilan rute POST /leave-requests/{id}/delegate dan POST /leave-requests/{id}/verify-hr, memeriksa status kode respon HTTP 200/204 serta penanganan error saat otorisasi gagal.

- POST /leave-requests/{id}/delegate mengembalikan status 200 OK saat dipanggil dengan kredensial atasan yang valid
- POST /leave-requests/{id}/verify-hr mengembalikan status 200 OK saat dipanggil dengan kredensial HRD yang valid
- Semua pengujian handler lulus saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...

```go
func TestAssignDelegateAndVerifyHREndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit by manager: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// LV-034: Tunjuk atasan pengganti
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-budi2"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate: want 200, got %d", code)
	}

	// LV-035: Verifikasi cuti atasan oleh HR
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{"note":"Dokumen lengkap"}`)
	if code != http.StatusOK {
		t.Fatalf("verify hr: want 200, got %d", code)
	}
}
```

## S17 [test] CREATE frontend/features/leave/delegate-panel.test.tsx

Buat pengujian komponen DelegatePanel untuk penunjukan atasan pengganti (LV-034)

Tulis suite pengujian Vitest + React Testing Library untuk DelegatePanel. Verifikasi bahwa daftar pilihan atasan pengganti hanya menampilkan atasan selain aktor sendiri (NOTE-LV-034), memunculkan pesan validasi jika belum memilih, dan memanggil fungsi assignDelegate ketika tombol konfirmasi ditekan.

- Tes memverifikasi bahwa atasan pemohon tidak muncul dalam opsi pilihan pengganti
- Tes memverifikasi pemanggilan assignDelegate dengan parameter actorId, requestId, dan delegateId
- Pengujian berhasil dieksekusi dengan npm test

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DelegatePanel } from "./delegate-panel";

const req: api.LeaveRequest = {
  id: "r-mgr",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti tahunan",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-budi", name: "Budi", role: "manager" },
  { id: "e-agus", name: "Agus", role: "manager" },
  { id: "e-rina", name: "Rina", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("DelegatePanel", () => {
  it("excludes self from delegate options and calls assignDelegate", async () => {
    const assignSpy = vi.spyOn(api, "assignDelegate").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<DelegatePanel actorId="e-budi" requests={[req]} employees={employees} onAssigned={onAssigned} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByText("Budi")).not.toBeInTheDocument();
    expect(screen.getByText("Agus")).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-agus");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk/i }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-mgr", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/hr-verify-panel.test.tsx

Buat pengujian komponen HRVerifyPanel untuk verifikasi cuti atasan oleh HRD (LV-035)

Tulis suite pengujian Vitest + React Testing Library untuk HRVerifyPanel. Verifikasi bahwa panel menampilkan daftar pengajuan cuti yang belum diverifikasi, memvalidasi batasan panjang catatan maksimal 300 karakter sesuai NOTE-LV-035, dan memanggil verifyHRLeaveRequest saat tombol verifikasi diklik.

- Tes memverifikasi pesan kesalahan muncul saat catatan melebihi 300 karakter dan API tidak dipanggil
- Tes memverifikasi pemanggilan verifyHRLeaveRequest dengan actorId, requestId, dan isi catatan saat form valid
- Pengujian berhasil dieksekusi dengan npm test

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HRVerifyPanel } from "./hr-verify-panel";

const unverifiedReq: api.LeaveRequest = {
  id: "r-mgr",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti tahunan",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("HRVerifyPanel", () => {
  it("rejects note longer than 300 chars without calling api", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest");
    render(<HRVerifyPanel actorId="e-siti" requests={[unverifiedReq]} onVerified={vi.fn()} />);

    const textarea = screen.getByRole("textbox");
    await userEvent.type(textarea, "a".repeat(301));
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(screen.getByRole("alert")).toHaveTextContent("Catatan paling banyak 300 karakter.");
    expect(verifySpy).not.toHaveBeenCalled();
  });

  it("verifies leave request successfully", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<HRVerifyPanel actorId="e-siti" requests={[unverifiedReq]} onVerified={onVerified} />);

    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-siti", "r-mgr", "");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035) mengubah status utama pengajuan (misalnya status transisi baru sebelum 'SUBMITTED' atau tetap 'SUBMITTED')? BPMN tidak menentukan status perantara baru secara eksplisit.
- Apakah verifikasi HRD (LV-035) dapat menolak pengajuan cuti secara langsung atau hanya menyediakan catatan sebelum peninjauan atasan (LV-002)?
- BPMN tidak mendefinisikan apakah penunjukan atasan pengganti (LV-034) dibatasi hanya pada atasan di departemen/divisi yang sama atau atasan manapun di dalam sistem.
- BPMN tidak mendefinisikan batas waktu (SLA) jika verifikasi HRD (LV-035) atau penunjukan delegasi (LV-034) belum diselesaikan sementara tanggal cuti sudah tiba.
- Apakah verifikasi HRD (LV-035) juga memungkinkan HRD untuk menolak permohonan cuti atasan, atau hanya sekadar verifikasi dokumen/catatan sebelum ditinjau manajer tingkat atas?
- Bagaimana jika di suatu departemen tidak ada atasan (manager) lain selain pemohon sendiri yang tersedia untuk dipilih sebagai pengganti pada langkah LV-034?
- Apakah penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035) harus selesai sebelum peninjauan LV-002 dapat dilakukan oleh atasan kedua, atau apakah peninjau LV-002 otomatis merupakan atasan yang ditunjuk pada LV-034? Saat ini BPMN menggabungkan alur dengan parallel join (GW-LV-SIAP-JOIN) sebelum LV-002.
- Apakah HRD memiliki opsi untuk menolak pengajuan pada tahap LV-035, atau hanya mencatat verifikasi dan memberikan catatan opsional?
