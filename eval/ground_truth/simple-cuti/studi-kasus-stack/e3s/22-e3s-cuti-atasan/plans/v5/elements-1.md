# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Migrasi skema database untuk peran HRD dan penunjukan atasan pengganti serta verifikasi HRD

Menambahkan peran 'hrd' ke dalam constraint check tabel employees. Menambahkan kolom 'replacement_id' (merujuk ke employees, dengan check tidak boleh sama dengan employee_id), 'hrd_id' (merujuk ke employees), 'hrd_note' (dengan batasan maksimal 300 karakter), dan 'hrd_verified_at' pada tabel leave_requests.

- Kolom replacement_id, hrd_id, hrd_note, dan hrd_verified_at terbentuk pada tabel leave_requests.
- Role 'hrd' valid untuk tabel employees.
- Constraint replacement_id <> employee_id menolak jika employee_id sama dengan replacement_id.
- Constraint hrd_note menolak string dengan panjang lebih dari 300 karakter.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT leave_requests_replacement_check CHECK (replacement_id IS NULL OR replacement_id <> employee_id),
    ADD CONSTRAINT leave_requests_hrd_note_check CHECK (char_length(hrd_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Rollback migrasi alur cuti atasan dan verifikasi HRD

Menghapus kolom replacement_id, hrd_id, hrd_note, hrd_verified_at, constraint terkait pada leave_requests, dan mengembalikan constraint role pada employees ke ('employee', 'manager').

- Migrasi dapat di-rollback tanpa error dan struktur tabel kembali seperti migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_hrd_note_check,
    DROP CONSTRAINT IF EXISTS leave_requests_replacement_check,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS replacement_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan implementasikan fungsi update untuk penunjukan pengganti serta verifikasi HRD

Perbarui konstanta selectRequest agar menyertakan kolom replacement_id, hrd_id, hrd_note, dan hrd_verified_at. Tambahkan method AssignReplacement (LV-034) untuk menyimpan replacement_id dan method VerifyHRD (LV-035) untuk menyimpan hrd_id, hrd_note, dan hrd_verified_at dalam transaksi disertai pencatatan leave_events.

- Kueri selectRequest mengembalikan data lengkap termasuk kolom penunjukan atasan pengganti dan verifikasi HRD.
- AssignReplacement memperbarui replacement_id jika request valid dan membuat leave_events baru.
- Pembaruan gagal dan mengembalikan domain.ErrConflict jika id cuti tidak cocok atau sudah ditunjuk sebelumnya.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.replacement_id, ''), COALESCE(r.hrd_id, ''), r.hrd_note, r.hrd_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignReplacement(ctx context.Context, reqID, actorID, replacementID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET replacement_id = $2
WHERE id::text = $1 AND employee_id = $3 AND (replacement_id IS NULL OR replacement_id = '')`,
			reqID, replacementID, actorID)
		if err != nil { return fmt.Errorf("assign replacement: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, actorID, trace, "REPLACEMENT_ASSIGNED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi pemohon cuti dan entitas LeaveRequest untuk mendukung manajer dan verifikasi HRD

Perbarui konstanta peran agar mencakup RoleHRD = "hrd". Ubah fungsi NewRequest agar pemohon yang memiliki peran RoleEmployee atau RoleManager diizinkan mengajukan cuti (GW-LV-PEMOHON). Tambahkan field ReplacementID, HRDID, HRDNote, dan HRDVerifiedAt ke dalam struct LeaveRequest. Buat konstanta trace baru TraceAssignReplacement = "LV-034" dan TraceVerifyHRD = "LV-035". Tambahkan error domain ErrSameReplacement jika pemohon memilih dirinya sendiri sebagai pengganti, ErrNotManager jika pengganti yang ditunjuk bukan atasan/manajer, dan ErrHRDNoteTooLong jika catatan HRD melebihi 300 karakter.

- Pengguna dengan RoleManager berhasil membuat pengajuan cuti via NewRequest tanpa ErrForbidden
- Pengguna dengan selain RoleEmployee dan RoleManager ditolak dengan ErrForbidden
- Struct LeaveRequest memuat ReplacementID, HRDID, HRDNote, dan HRDVerifiedAt

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHRD      = "hrd"

	TraceAssignReplacement = "LV-034"
	TraceVerifyHRD         = "LV-035"
	MaxHRDNoteLength       = 300
)

var (
	ErrSameReplacement = errors.New("replacement cannot be the same employee")
	ErrHRDNoteTooLong  = errors.New("hrd note exceeds 300 characters")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	// ... existing days & reason validation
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

Tambahkan method AssignReplacement dan VerifyHRD pada application Service

Perbarui interface Store pada package application dengan AssignReplacement(ctx, reqID, actorID, replacementID, trace string) error dan VerifyHRD(ctx, reqID, hrdID, note, trace string, verifiedAt time.Time) error. Tambahkan input struct AssignReplacementInput { ReplacementID string } dan VerifyHRDInput { Note string }. Implementasikan method AssignReplacement: memverifikasi bahwa actor adalah pemohon cuti, replacementID bukan actorID, replacement adalah seorang manager, lalu memanggil Store.AssignReplacement. Implementasikan method VerifyHRD: memverifikasi actor berstatus HRD, memvalidasi panjang note <= 300 karakter, lalu memanggil Store.VerifyHRD.

- AssignReplacement menolak jika actorID == in.ReplacementID dengan domain.ErrSameReplacement
- AssignReplacement menolak jika replacement bukan RoleManager dengan domain.ErrForbidden
- VerifyHRD menolak jika actor bukan RoleHRD dengan domain.ErrForbidden
- VerifyHRD menolak jika in.Note melebihi 300 karakter dengan domain.ErrHRDNoteTooLong
- VerifyHRD dan AssignReplacement sukses memanggil method store yang bersesuaian

```go
type AssignReplacementInput struct {
	ReplacementID string `json:"replacement_id"`
}

type VerifyHRDInput struct {
	Note string `json:"note"`
}

func (s Service) AssignReplacement(ctx context.Context, actorID, reqID string, in AssignReplacementInput) error {
	if actorID == in.ReplacementID {
		return domain.ErrSameReplacement
	}
	repl, err := s.actor(ctx, in.ReplacementID)
	if err != nil {
		return err
	}
	if repl.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	return s.Store.AssignReplacement(ctx, reqID, actorID, in.ReplacementID, domain.TraceAssignReplacement)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID string, in VerifyHRDInput) error {
	hrd, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if hrd.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	if len([]rune(in.Note)) > domain.MaxHRDNoteLength {
		return domain.ErrHRDNoteTooLong
	}
	return s.Store.VerifyHRD(ctx, reqID, actorID, in.Note, domain.TraceVerifyHRD, s.Now())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP untuk menunjuk atasan pengganti dan verifikasi HRD

Daftarkan rute POST /leave-requests/{id}/replacement dan POST /leave-requests/{id}/verify-hrd pada Handler.Register. Tambahkan handler method assignReplacement dan verifyHRD yang membaca path parameter id, mem-parsing JSON payload ke DTO terkait di package application, memanggil service usecase, dan mengembalikan status 200 OK atau penanganan error domain yang sesuai.

- POST /leave-requests/{id}/replacement memanggil Service.AssignReplacement dengan actor dan payload ID pengganti
- POST /leave-requests/{id}/verify-hrd memanggil Service.VerifyHRD dengan actor dan catatan verifikasi
- Respons status HTTP 200 OK dikembalikan jika berhasil, dan fail(w, r, err) dipanggil jika usecase menghasilkan error

```go
mux.HandleFunc("POST /leave-requests/{id}/replacement", h.assignReplacement)
mux.HandleFunc("POST /leave-requests/{id}/verify-hrd", h.verifyHRD)

func (h Handler) assignReplacement(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.AssignReplacementInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignReplacement(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.VerifyHRDInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.VerifyHRD(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignReplacement

Tambahkan fungsi client API untuk penunjukan atasan pengganti dan verifikasi cuti HRD

Perbarui type LeaveRequest pada api.ts agar memuat field replacement_id, hrd_id, hrd_note, dan hrd_verified_at. Tambahkan fungsi assignReplacement(actorId: string, id: string, replacementId: string): Promise<{ status: string }> (LV-034) dan verifyHRDLeaveRequest(actorId: string, id: string, note: string): Promise<{ status: string }> (LV-035).

- assignReplacement mengirim request POST ke /leave-requests/${id}/replacement dengan body { replacement_id }
- verifyHRDLeaveRequest mengirim request POST ke /leave-requests/${id}/verify-hrd dengan body { note }
- Type LeaveRequest pada api.ts mencakup kolom replacement_id, hrd_id, hrd_note, dan hrd_verified_at

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignReplacement(actorId: string, id: string, replacementId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/replacement`, actorId, {
    method: "POST",
    body: JSON.stringify({ replacement_id: replacementId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyHRDLeaveRequest(actorId: string, id: string, note: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-replacement-panel.tsx · LeaveReplacementPanel

Buat komponen panel penunjukan atasan pengganti (LV-034)

Buat komponen LeaveReplacementPanel untuk pengguna berperan atasan (manager) yang mengajukan cuti agar dapat memilih atasan lain sebagai pengganti (LV-034). Komponen memfilter pengajuan milik aktor yang belum memiliki atasan pengganti (!r.replacementId), menyediakan daftar pilihan atasan lain (e.role === 'manager' dan e.id !== actorId), memanggil assignReplacement, dan memicu onAssigned callback.

- Menampilkan daftar cuti milik atasan (actorId) yang masih berstatus SUBMITTED dan belum memiliki replacementId.
- Dropdown atasan pengganti hanya memuat manajer lain dan mengecualikan diri atasan itu sendiri.
- Tombol simpan memanggil assignReplacement dan memicu refresh pengajuan.

```tsx
"use client";

import { useState } from "react";
import { type Employee, type LeaveRequest, assignReplacement, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveReplacementPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveReplacementPanel({ actorId, requests, managers, onAssigned }: LeaveReplacementPanelProps) {
  const unassigned = requests.filter((r) => r.employeeId === actorId && !r.replacementId && r.status === "SUBMITTED");
  const otherManagers = managers.filter((m) => m.id !== actorId && m.role === "manager");

  if (unassigned.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-replacement-title">
      <h2 id="leave-replacement-title">Tunjuk atasan pengganti</h2>
      <ul className="leave-review">
        {unassigned.map((r) => (
          <ReplacementItem key={r.id} actorId={actorId} request={r} managers={otherManagers} onAssigned={onAssigned} />
        ))}
      </ul>
    </section>
  );
}

function ReplacementItem({ actorId, request, managers, onAssigned }: { actorId: string; request: LeaveRequest; managers: Employee[]; onAssigned: () => void }) {
  const [selected, setSelected] = useState(managers[0]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      await assignReplacement(actorId, request.id, selected);
      onAssigned();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk atasan pengganti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{formatRange(request.startDate, request.endDate)} · {request.days} hari</p>
        <p className="leave-muted">{request.reason}</p>
      </div>
      <div className="leave-form">
        <label>
          Atasan pengganti
          <select value={selected} onChange={(e) => setSelected(e.target.value)}>
            {managers.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </label>
        {error && <p role="alert" className="leave-error">{error}</p>}
        <button type="button" className="leave-button" disabled={busy || !selected} onClick={submit}>
          Simpan Pengganti
        </button>
      </div>
    </li>
  );
}
```

## S9 [ui] CREATE frontend/features/leave/leave-hrd-panel.tsx · LeaveHRDPanel

Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

Buat komponen LeaveHRDPanel untuk aktor dengan peran 'hrd'. Menampilkan daftar pengajuan cuti yang diajukan oleh atasan yang belum diverifikasi oleh HRD (hrd_verified_at null/kosong), input textarea catatan maksimal 300 karakter, dan tombol Verifikasi yang memanggil verifyHRDLeaveRequest.

- Menampilkan daftar cuti yang menunggu verifikasi HRD.
- Membatasi input catatan HRD maksimal 300 karakter.
- Memanggil verifyHRDLeaveRequest saat tombol verifikasi diklik dan me-reload data.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRDLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRDPanel({ actorId, requests, onVerified }: LeaveHRDPanelProps) {
  const pending = requests.filter((r) => !r.hrdVerifiedAt && r.status === "SUBMITTED");

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi Cuti Atasan</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada cuti atasan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <HRDItem key={r.id} actorId={actorId} request={r} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function HRDItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function verify() {
    if (note.length > 300) {
      setError("Catatan HRD maksimal 300 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await verifyHRDLeaveRequest(actorId, request.id, note);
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
      <label className="leave-review__note">
        Catatan HRD (maksimal 300 karakter)
        <textarea rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <button type="button" className="leave-button" disabled={busy} onClick={verify}>
        Verifikasi
      </button>
    </li>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel LeaveList untuk menampilkan status verifikasi HRD dan atasan pengganti

Tambahkan kolom atau keterangan catatan HRD dan pengganti pada tabel pengajuan cuti, serta tampilkan status verifikasi bila relevan.

- Kolom tabel menampilkan info atasan pengganti dan status verifikasi HRD jika ada.
- Catatan review dan catatan HRD ditampilkan pada daftar cuti.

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
                <th scope="col">Status</th>
                <th scope="col">Pengganti / HRD</th>
                <th scope="col">Catatan</th>
              </tr>
            </thead>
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
                    {r.replacementId ? `Pengganti: ${r.replacementId}` : ""}
                    {r.hrdVerifiedAt ? ` · Terverifikasi HRD` : ""}
                    {!r.replacementId && !r.hrdVerifiedAt ? "—" : ""}
                  </td>
                  <td className="leave-muted">{r.hrdNote || r.reviewNote || "—"}</td>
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

Perbarui LeaveWorkspace untuk mendukung peran HRD dan alur cuti atasan

Perbarui label role di dropdown pemilihan aktor untuk menyertakan 'HRD' bagi pengguna ber-role 'hrd'. Berikan kemampuan mengajukan cuti bagi atasan (GW-LV-PEMOHON) sekaligus panel penunjukan atasan pengganti (LV-034). Untuk peran 'hrd', tampilkan panel verifikasi HRD (LV-035).

- Dropdown 'Masuk sebagai' menampilkan opsi HRD jika pegawai memiliki role 'hrd'.
- Atasan (manager) dapat mengajukan cuti dan melihat panel penunjukan pengganti untuk pengajuannya.
- Pengguna dengan peran HRD melihat panel verifikasi cuti atasan (LeaveHRDPanel).

```tsx
import { LeaveHRDPanel } from "./leave-hrd-panel";
import { LeaveReplacementPanel } from "./leave-replacement-panel";

// di dalam LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  const roleLabel = (r: string) => {
    if (r === "manager") return "Atasan";
    if (r === "hrd") return "HRD";
    return "Karyawan";
  };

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
                {e.name} ({roleLabel(e.role)})
              </option>
            ))}
          </select>
        </label>
      </header>
      {error && <p role="alert" className="leave-error leave-error--page">{error}</p>}
      {actor && (
        <div className="leave-grid">
          <div className="leave-grid__col">
            {isHRD ? (
              <LeaveHRDPanel actorId={actor.id} requests={requests} onVerified={reload} />
            ) : (
              <>
                <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                {isManager && (
                  <>
                    <LeaveReplacementPanel actorId={actor.id} requests={requests} managers={employees} onAssigned={reload} />
                    <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
                  </>
                )}
              </>
            )}
          </div>
          <LeaveList title={isHRD || isManager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={isHRD || isManager} />
        </div>
      )}
    </main>
  );
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tata letak untuk kolom formulir dan panel verifikasi

Tambahkan aturan CSS .leave-grid__col untuk menampung beberapa form/panel secara vertikal pada kolom kiri leave-grid.

- Elemen .leave-grid__col menumpuk komponen di kolom grid dengan jarak rapi (gap 24px).

```css
.leave-grid__col {
  display: grid;
  gap: 24px;
  align-content: start;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui unit test domain untuk mengizinkan manager mengajukan cuti dan tolak role HRD

Perbarui fungsi TestOnlyEmployeesSubmit (atau ubah menjadi TestWhoCanSubmit) untuk menguji gateway GW-LV-PEMOHON. Pastikan bahwa pemohon berstatus manager (budi) kini berhasil membuat permintaan cuti (tidak lagi mengembalikan domain.ErrForbidden), sedangkan pemohon berstatus hrd mengembalikan domain.ErrForbidden.

- Pengajuan cuti oleh employee (rina) dan manager (budi) melalui NewRequest berhasil tanpa error.
- Pengajuan cuti oleh employee ber-role RoleHRD mengembalikan domain.ErrForbidden.

```go
func TestWhoCanSubmit(t *testing.T) {
	// Manager is now allowed to submit
	if _, err := NewRequest(budi, day(17), day(19), "Cuti tahunan", now); err != nil {
		t.Fatalf("manager should be allowed to submit, got %v", err)
	}
	hrd := Employee{ID: "e-hrd", Name: "Dewi", Role: RoleHRD}
	if _, err := NewRequest(hrd, day(17), day(19), "Cuti", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("hrd should be forbidden to submit, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method AssignReplacement dan VerifyHRD serta data HRD pada leavetest.Store

Perbarui leavetest.Store agar mengimplementasikan interface Store yang diperbarui di usecase application. Tambahkan user HRD ('e-dewi' dengan RoleHRD) dan manager kedua ('e-siti' dengan RoleManager) ke NewStore. Implementasikan method AssignReplacement dan VerifyHRD untuk memperbarui field ReplacementID, HRDID, HRDNote, HRDVerifiedAt pada Saved[reqID] serta mencatat Event pada Log.

- leavetest.Store memenuhi interface application.Store yang baru.
- Pemanggilan AssignReplacement dan VerifyHRD menyimpan data pada map Saved dan menambahkan catatan pada Log.

```go
func (s *Store) AssignReplacement(_ context.Context, reqID, actorID, replacementID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	r.ReplacementID = replacementID
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) VerifyHRD(_ context.Context, reqID, hrdID, note, trace string, verifiedAt time.Time) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRDID = hrdID
	r.HRDNote = note
	r.HRDVerifiedAt = &verifiedAt
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestAssignReplacementAndVerifyHRD

Tambahkan pengujian usecase untuk penunjukan pengganti dan verifikasi HRD

Tambahkan unit test baru TestAssignReplacement dan TestVerifyHRD pada package application. Uji skenario valid dan invalid: penunjukan diri sendiri sebagai pengganti (ErrSameReplacement), penunjukan pengganti bukan manager (ErrForbidden), verifikasi oleh non-HRD (ErrForbidden), verifikasi dengan note melebihi 300 karakter (ErrHRDNoteTooLong), dan verifikasi sukses mencatat trace LV-034 dan LV-035.

- AssignReplacement menolak pengganti yang sama dengan aktor pemohon.
- AssignReplacement menolak pengganti yang bukan manager.
- VerifyHRD menolak aktor yang bukan HRD.
- VerifyHRD menolak catatan lebih dari 300 karakter.
- Skenario sukses mencatat trace LV-034 dan LV-035 pada log store.

```go
func TestAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	// setup existing request for manager budi
	r, _ := s.Submit(context.Background(), "e-budi", input)

	err := s.AssignReplacement(context.Background(), "e-budi", r.ID, AssignReplacementInput{ReplacementID: "e-budi"})
	if !errors.Is(err, domain.ErrSameReplacement) {
		t.Fatalf("want ErrSameReplacement, got %v", err)
	}

	err = s.AssignReplacement(context.Background(), "e-budi", r.ID, AssignReplacementInput{ReplacementID: "e-rina"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-manager replacement, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReplacementAndHRDEndpoints

Tambahkan endpoint integration test untuk POST replacement dan verify-hrd

Tambahkan fungsi pengujian TestAssignReplacementEndpoint dan TestVerifyHRDEndpoint pada handler_test.go. Uji pemanggilan POST /api/v1/leave-requests/{id}/replacement dengan actor manager dan POST /api/v1/leave-requests/{id}/verify-hrd dengan actor HRD, verifikasi HTTP response code 200 OK dan log trace.

- POST /api/v1/leave-requests/{id}/replacement mengembalikan status 200 OK jika pengganti valid.
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 OK jika aktor HRD dan note <= 300 karakter.

```go
func TestAssignReplacementEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleManager}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/replacement", "e-budi", `{"replacement_id":"e-siti"}`)
	if code != http.StatusOK {
		t.Fatalf("assign replacement: %d %v", code, body)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-replacement-panel.test.tsx

Buat unit test komponen LeaveReplacementPanel

Buat pengujian komponen LeaveReplacementPanel menggunakan React Testing Library dan Vitest. Verifikasi bahwa daftar atasan lain yang tersedia ditampilkan pada pilihan, tombol submit memanggil API assignReplacement dengan parameter yang benar, dan callback onAssigned dipanggil setelah berhasil.

- Panel merender pengajuan atasan yang belum memiliki atasan pengganti.
- Hanya manajer lain (bukan diri sendiri) yang muncul sebagai opsi pilihan pengganti.
- Mengklik tombol penunjukan memanggil assignReplacement dan memicu callback onAssigned.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReplacementPanel } from "./leave-replacement-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReplacementPanel", () => {
  const managers = [
    { id: "e-budi", name: "Budi", role: "manager" as const },
    { id: "e-siti", name: "Siti", role: "manager" as const },
  ];
  const requests = [{
    id: "r1", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Cuti", status: "SUBMITTED" as const, createdAt: "2026-11-10T09:00:00Z"
  }];

  it("submits replacement manager", async () => {
    const assign = vi.spyOn(api, "assignReplacement").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<LeaveReplacementPanel actorId="e-budi" requests={requests} managers={managers} onAssigned={onAssigned} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan|tunjuk/i }));
    expect(assign).toHaveBeenCalledWith("e-budi", "r1", "e-siti");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-hrd-panel.test.tsx

Buat unit test komponen LeaveHRDPanel

Buat pengujian komponen LeaveHRDPanel menggunakan React Testing Library dan Vitest. Uji skenario: menampilkan daftar cuti atasan yang belum diverifikasi HRD, menolak catatan lebih dari 300 karakter di sisi klien, dan memanggil verifyHRDLeaveRequest saat verifikasi berhasil.

- Menampilkan daftar cuti yang belum diverifikasi HRD.
- Menolak pengiriman jika catatan melebihi 300 karakter dengan pesan peringatan yang sesuai.
- Memanggil verifyHRDLeaveRequest dan memicu onVerified ketika tombol Verifikasi diklik.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDPanel } from "./leave-hrd-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDPanel", () => {
  const reqs = [{
    id: "r1", employeeId: "e-budi", employeeName: "Budi",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Cuti atasan", status: "SUBMITTED" as const, createdAt: "2026-11-10T09:00:00Z"
  }];

  it("validates note length and submits verification", async () => {
    const verify = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<LeaveHRDPanel actorId="e-dewi" requests={reqs} onVerified={onVerified} />);

    const user = userEvent.setup();
    const textarea = screen.getByRole("textbox");
    await user.type(textarea, "Catatan HRD disetujui");
    await user.click(screen.getByRole("button", { name: /verifikasi/i }));

    expect(verify).toHaveBeenCalledWith("e-dewi", "r1", "Catatan HRD disetujui");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah verifikasi HRD (LV-035) memiliki status khusus tersendiri pada kolom status atau hanya mengisi metadata hrd_id, hrd_note, dan hrd_verified_at sebelum disetujui/ditinjau? BPMN tidak merinci perubahan enum status.
- BPMN tidak menjelaskan apakah penunjukan atasan pengganti (LV-034) dan verifikasi HRD (LV-035) harus selesai sebelum persetujuan akhir (LV-002/LV-003) atau apakah penolakan HRD dimungkinkan.
- BPMN tidak membatasi apakah penunjukan atasan pengganti wajib ditunjuk sebelum pengajuan dapat diverifikasi oleh HRD (keduanya berada dalam parallel gateway split GW-LV-SIAP-SPLIT).
- Apakah atasan dapat menunjuk pengganti sebelum atau sesudah mengajukan cuti? BPMN memodelkannya setelah GW-LV-PEMOHON secara paralel dengan verifikasi HRD; di UI penunjukan pengganti dilakukan segera setelah form permohonan disubmit.
- Bagaimana bila tidak ada atasan lain di sistem untuk dijadikan atasan pengganti?
- Apakah atasan pengganti yang ditunjuk harus memberikan konfirmasi/persetujuan atas penunjukan dirinya sebelum verifikasi HRD dilakukan, atau penunjukan berlaku otomatis?
- Apakah verifikasi HRD (LV-035) dan penunjukan atasan pengganti (LV-034) memiliki urutan tertentu, atau keduanya dapat berjalan independen secara paralel sebelum pengajuan masuk ke peninjauan?
