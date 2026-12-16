# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Migrasikan skema basis data untuk mendukung verifikasi HRD dan atasan pengganti

Buat file migrasi baru untuk memperbarui skema: 1) Tambahkan peran 'hrd' pada check constraint role tabel employees; 2) Tambahkan kolom substitute_manager_id (nullable, FK ke employees), hrd_verifier_id (nullable, FK ke employees), hrd_note (TEXT DEFAULT ''), dan hrd_verified_at (TIMESTAMPTZ) pada tabel leave_requests; 3) Tambahkan batasan check panjang karakter hrd_note tidak melebihi 300 karakter; 4) Perbarui check constraint status di tabel leave_requests jika diperlukan status paralel/tinjauan tambahan atau validasi bahwa substitute_manager_id bukan employee_id pemohon (substitute_manager_id <> employee_id).

- Migrasi 000003_manager_leave_flow.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' diizinkan di tabel employees.
- Kolom substitute_manager_id, hrd_verifier_id, hrd_note, dan hrd_verified_at tersimpan pada tabel leave_requests.
- Constraint mencegah substitute_manager_id bernilai sama dengan employee_id pemohon.
- Constraint menolak catatan verifikasi HRD yang memiliki panjang karakter lebih dari 300.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_manager_id IS NULL OR substitute_manager_id <> employee_id),
    ADD CONSTRAINT check_hrd_note_len CHECK (char_length(hrd_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Buat migrasi rollback untuk perubahan alur cuti atasan

Buat file migrasi rollback untuk membalikkan penambahan kolom pada leave_requests dan mengembalikan check constraint role tabel employees.

- Migrasi 000003_manager_leave_flow.down.sql berhasil dijalankan tanpa error saat rollback.
- Struktur tabel leave_requests dan employees kembali seperti pada migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hrd_note_len,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS substitute_manager_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui query dan adapter PostgreSQL untuk penunjukan pengganti dan verifikasi HRD

Perbarui konstanta selectRequest di Store untuk membaca kolom substitute_manager_id, hrd_verifier_id, hrd_note, dan hrd_verified_at. Tambahkan method AssignSubstitute(ctx, reqID, substituteID, actorID, trace) untuk menangani user task LV-034 dan VerifyByHRD(ctx, reqID, verifierID, note, trace) untuk menangani LV-035. Pastikan setiap method mencatat audit log/event pada tabel leave_events menggunakan fungsi helper event() yang sudah ada di dalam satu transaksi.

- Store.AssignSubstitute memperbarui substitute_manager_id dan menambahkan baris ke leave_events dalam satu transaksi.
- Store.AssignSubstitute mengembalikan domain.ErrConflict jika id permintaan cuti tidak ditemukan atau employee_id bukan pemohon.
- Store.VerifyByHRD memperbarui hrd_verifier_id, hrd_note, dan hrd_verified_at serta menambahkan entri leave_events.
- selectRequest menyertakan substitute_manager_id, hrd_verifier_id, hrd_note, dan hrd_verified_at.

```go
func (s Store) AssignSubstitute(ctx context.Context, id, substituteID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2
WHERE id::text = $1 AND employee_id = $3`,
			id, substituteID, actorID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SUBSTITUTE_ASSIGNED", map[string]string{"substitute_id": substituteID})
	})
}

func (s Store) VerifyByHRD(ctx context.Context, id, hrdID, note string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verifier_id = $2, hrd_note = $3, hrd_verified_at = NOW()
WHERE id::text = $1`,
			id, hrdID, note)
		if err != nil {
			return fmt.Errorf("verify hrd: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "HRD_VERIFIED", map[string]string{"hrd_note": note})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi pemohon cuti dan struktur LeaveRequest untuk mendukung manajer dan verifikasi HRD

Perbarui domain model cuti: 1) Tambahkan konstanta RoleHRD = "hrd", TraceAssignSubstitute = "LV-034", dan TraceVerifyHRD = "LV-035"; 2) Tambahkan field SubstituteManagerID (*string), HRDVerifierID (*string), HRDNote (string), dan HRDVerifiedAt (*time.Time) pada struct LeaveRequest; 3) Perbarui NewRequest agar mengizinkan employee.Role == RoleManager selain RoleEmployee (karena GW-LV-PEMOHON menyatakan atasan juga boleh mengajukan cuti); 4) Buat fungsi domain AssignSubstitute(req LeaveRequest, actor Employee, substitute Employee) (LeaveRequest, error) yang memvalidasi bahwa req diajukan oleh actor (yang merupakan manager), substitute memiliki role manager, dan substitute.ID != actor.ID; 5) Buat fungsi domain VerifyHRD(req LeaveRequest, actor Employee, note string, now time.Time) (LeaveRequest, error) yang memvalidasi role HRD (actor.Role == RoleHRD) dan panjang note <= 300 karakter.

- NewRequest tidak lagi menolak Employee dengan role 'manager'
- AssignSubstitute menolak jika actor bukan pemohon, bukan manager, atau substitute adalah pemohon sendiri
- VerifyHRD menolak jika actor bukan berstatus 'hrd' atau note memiliki lebih dari 300 karakter

```go
const (
	RoleHRD = "hrd"
	TraceAssignSubstitute = "LV-034"
	TraceVerifyHRD = "LV-035"
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// ... sisa validasi start, end, days, reason tetap sama
}

func AssignSubstitute(req LeaveRequest, actor Employee, substitute Employee) error {
	if actor.Role != RoleManager || req.EmployeeID != actor.ID {
		return ErrForbidden
	}
	if substitute.Role != RoleManager || substitute.ID == actor.ID {
		return ErrInvalidSubstitute
	}
	return nil
}

func VerifyHRD(actor Employee, note string) error {
	if actor.Role != RoleHRD {
		return ErrForbidden
	}
	if len([]rune(strings.TrimSpace(note))) > 300 {
		return ErrNoteTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method use case untuk menunjuk atasan pengganti dan verifikasi HRD

Perbarui interface Store atau method pada Service untuk: 1) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error yang mengambil actor dan substitute via s.actor(ctx, ...), mengambil LeaveRequest via s.Store.Request(ctx, requestID), mengecek aturan domain AssignSubstitute, lalu memanggil s.Store.AssignSubstitute; 2) VerifyHRD(ctx context.Context, actorID, requestID, note string) error yang memvalidasi actor HRD via domain.VerifyHRD dan memanggil s.Store.VerifyByHRD.

- AssignSubstitute sukses memanggil store ketika manajer menunjuk manajer lain sebagai pengganti cutinya
- VerifyHRD sukses memanggil store ketika actor berstatus HRD dengan catatan valid <= 300 karakter
- Gagal dengan error domain yang sesuai bila aturan otorisasi/validasi dilanggar

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	substitute, err := s.actor(ctx, substituteID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if err := domain.AssignSubstitute(req, actor, substitute); err != nil {
		return err
	}
	return s.Store.AssignSubstitute(ctx, requestID, substituteID, actorID, domain.TraceAssignSubstitute)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if err := domain.VerifyHRD(actor, note); err != nil {
		return err
	}
	return s.Store.VerifyByHRD(ctx, requestID, actorID, note, domain.TraceVerifyHRD)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP untuk penunjukan pengganti dan verifikasi HRD

Daftarkan rute baru pada Register(mux *http.ServeMux): POST /leave-requests/{id}/substitute dan POST /leave-requests/{id}/verify-hrd. Buat handler method assignSubstitute(w, r) yang mendecode request body {"substitute_id": string} dan memanggil Service.AssignSubstitute. Buat handler method verifyHRD(w, r) yang mendecode request body {"note": string} dan memanggil Service.VerifyHRD.

- POST /leave-requests/{id}/substitute dengan payload substitute_id berhasil dieksekusi dan mengembalikan status 200
- POST /leave-requests/{id}/verify-hrd dengan payload note berhasil dieksekusi dan mengembalikan status 200
- Mengembalikan status error HTTP sesuai saat decoding gagal atau use case mengembalikan error

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /leave-requests/{id}/verify-hrd", h.verifyHRD)
}

type substituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignSubstituteManager

Tambahkan fungsi client API frontend untuk penunjukan atasan pengganti dan verifikasi HRD

Perbarui type LeaveRequest dengan field opsional substitute_manager_id, hrd_verifier_id, hrd_note, hrd_verified_at. Tambahkan fungsi client assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{status: string}> yang memanggil POST /leave-requests/${id}/substitute dan verifyLeaveRequestHRD(actorId: string, id: string, note: string): Promise<{status: string}> yang memanggil POST /leave-requests/${id}/verify-hrd.

- Fungsi assignSubstitute mengirim POST ke /leave-requests/:id/substitute dengan body substitute_id
- Fungsi verifyLeaveRequestHRD mengirim POST ke /leave-requests/:id/verify-hrd dengan body note
- Headers actorId dan penanganan response sesuai standar wrapper api() yang ada

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignSubstitute(
  actorId: string,
  id: string,
  substituteId: string
): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequestHRD(
  actorId: string,
  id: string,
  note: string
): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/manager-substitute-panel.tsx · ManagerSubstitutePanel

Buat komponen panel penunjukan atasan pengganti untuk cuti manajer (LV-034)

Buat komponen ManagerSubstitutePanel yang merender daftar pengajuan cuti milik manajer yang sedang login (actorId) yang belum memiliki atasan pengganti (substitute_manager_id). Komponen menyediakan dropdown daftar manajer lain (tidak boleh memilih dirinya sendiri sesuai batasan substitute.id !== actor.id) dan tombol konfirmasi untuk memanggil client API assignSubstitute(actorId, request.id, substituteId). Komponen menangani loading state dan menampilkan pesan kesalahan bila request API gagal.

- Hanya pengajuan cuti yang diajukan oleh aktor manajer dan belum memiliki substitute_manager_id yang ditampilkan.
- Dropdown tidak memuat opsi untuk memilih diri sendiri sebagai pengganti.
- Menekan tombol menunjuk atasan pengganti memanggil endpoint /leave-requests/{id}/substitute dan menjalankan callback onAssigned.

```tsx
"use client";

import { useState } from "react";
import { Employee, LeaveRequest, assignSubstitute } from "@/lib/api";
import { formatRange } from "./status";

interface ManagerSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: () => void;
}

export function ManagerSubstitutePanel({ actorId, requests, managers, onAssigned }: ManagerSubstitutePanelProps) {
  const unassigned = requests.filter((r) => r.employeeId === actorId && !r.substitute_manager_id);
  const availableManagers = managers.filter((m) => m.id !== actorId);
  const [selectedSubstitute, setSelectedSubstitute] = useState<Record<string, string>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleAssign(requestId: string) {
    const substituteId = selectedSubstitute[requestId] || availableManagers[0]?.id;
    if (!substituteId) return;
    setLoadingId(requestId);
    setError(null);
    try {
      await assignSubstitute(actorId, requestId, substituteId);
      onAssigned();
    } catch (e: any) {
      setError(e.message || "Gagal menunjuk atasan pengganti");
    } finally {
      setLoadingId(null);
    }
  }

  if (unassigned.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="substitute-panel-title">
      <h2 id="substitute-panel-title">Tunjuk Atasan Pengganti</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {unassigned.map((req) => (
          <li key={req.id} className="leave-review__item">
            <div>
              <p className="leave-muted">{formatRange(req.startDate, req.endDate)} ({req.days} hari)</p>
              <p>{req.reason}</p>
            </div>
            <div className="leave-form">
              <select
                value={selectedSubstitute[req.id] || availableManagers[0]?.id || ""}
                onChange={(e) => setSelectedSubstitute({ ...selectedSubstitute, [req.id]: e.target.value })}
              >
                {availableManagers.map((m) => (
                  <option key={m.id} value={m.id}>{m.name}</option>
                ))}
              </select>
              <button type="button" className="leave-button" disabled={loadingId === req.id || availableManagers.length === 0} onClick={() => handleAssign(req.id)}>
                {loadingId === req.id ? "Menyimpan..." : "Tunjuk Pengganti"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S9 [ui] CREATE frontend/features/leave/hrd-verification-panel.tsx · HRDVerificationPanel

Buat komponen panel verifikasi HRD untuk alur cuti atasan (LV-035)

Buat komponen HRDVerificationPanel khusus bagi aktor dengan peran HRD ('hrd'). Komponen menampilkan daftar permohonan cuti atasan yang membutuhkan verifikasi HRD (misalnya yang belum diverifikasi / hrd_verified_at masih kosong). Setiap item menampilkan informasi pemohon, durasi cuti, input catatan (textarea hrd_note) dengan batas maksimal 300 karakter beserta counter karakter, tombol verifikasi yang memanggil client API verifyLeaveRequestHRD(actorId, request.id, note), serta penanganan pesan error.

- Panel merender daftar permintaan cuti atasan yang belum diverifikasi oleh HRD (hrd_verified_at kosong).
- Kolom catatan membatasi input maksimal 300 karakter sesuai batasan LV-035.
- Mengklik tombol Verifikasi memanggil verifyLeaveRequestHRD dan memicu callback reload onVerified.

```tsx
"use client";

import { useState } from "react";
import { LeaveRequest, verifyLeaveRequestHRD } from "@/lib/api";
import { formatRange } from "./status";

interface HRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HRDVerificationPanel({ actorId, requests, onVerified }: HRDVerificationPanelProps) {
  const pending = requests.filter((r) => !r.hrd_verified_at && r.status === "SUBMITTED");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) {
      setError("Catatan HRD tidak boleh lebih dari 300 karakter.");
      return;
    }
    setLoadingId(requestId);
    setError(null);
    try {
      await verifyLeaveRequestHRD(actorId, requestId, note);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Verifikasi HRD gagal disimpan");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-panel-title">
      <h2 id="hrd-panel-title">Verifikasi Cuti Atasan</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
                <p className="leave-muted">{formatRange(req.startDate, req.endDate)}</p>
                <p>{req.reason}</p>
              </div>
              <label htmlFor={`hrd-note-${req.id}`} className="leave-review__note">
                Catatan HRD (maksimal 300 karakter)
              </label>
              <textarea
                id={`hrd-note-${req.id}`}
                rows={2}
                maxLength={300}
                value={notes[req.id] || ""}
                onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
              />
              <button
                type="button"
                className="leave-button"
                disabled={loadingId === req.id}
                onClick={() => handleVerify(req.id)}
              >
                {loadingId === req.id ? "Menyimpan..." : "Verifikasi"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui alur kerja LeaveWorkspace untuk mendukung peran HRD dan formulir cuti atasan (GW-LV-PEMOHON, LV-034, LV-035)

Perbarui LeaveWorkspace: 1) Tambahkan opsi label peran HRD ('HRD') pada dropdown pemilihan aktor ('Masuk sebagai'); 2) Berdasarkan GW-LV-PEMOHON ('Atasan juga boleh mengajukan cuti'), izinkan manajer merender LeaveRequestForm untuk mengajukan cuti sendiri selain panel review; 3) Tampilkan ManagerSubstitutePanel jika aktor adalah manajer yang memiliki permohonan cuti yang belum ditunjuk atasan penggantinya (LV-034); 4) Tampilkan HRDVerificationPanel bila aktor memiliki role 'hrd' (LV-035); 5) Berikan data manajer yang relevan ke komponen pendukung.

- Aktor dengan peran 'hrd' ditampilkan dengan label 'HRD' di pemilih akun.
- Aktor dengan peran 'manager' dapat melihat form pengajuan cuti serta panel penunjukan pengganti jika memiliki cuti aktif.
- Aktor dengan peran 'hrd' dapat melihat panel verifikasi cuti atasan.

```tsx
import { HRDVerificationPanel } from "./hrd-verification-panel";
import { ManagerSubstitutePanel } from "./manager-substitute-panel";

// di dalam LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const hrd = actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager");

  // Pada render select actor:
  // {employees.map((e) => (
  //   <option key={e.id} value={e.id}>
  //     {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
  //   </option>
  // ))}

  return (
    <main className="leave-page">
      {/* ... header ... */}
      {actor && (
        <div className="leave-grid">
          <div className="leave-stack">
            {hrd && <HRDVerificationPanel actorId={actor.id} requests={requests} onVerified={reload} />}
            {manager && (
              <>
                <ManagerSubstitutePanel actorId={actor.id} requests={requests} managers={managers} onAssigned={reload} />
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              </>
            )}
            {!hrd && <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />}
          </div>
          <LeaveList
            title={hrd || manager ? "Semua permintaan" : "Permintaan saya"}
            requests={requests}
            showEmployee={manager || hrd}
          />
        </div>
      )}
    </main>
  );
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi atasan pengganti dan verifikasi HRD pada daftar cuti

Perbarui komponen LeaveList untuk menampilkan kolom tambahan atau metadata terkait 'Pengganti' dan 'Verifikasi HRD' (jika ada nilai substitute_manager_id atau hrd_verified_at dan hrd_note) pada baris tabel cuti ketika detail karyawan ditampilkan.


```tsx
                  <tr>
                    {showEmployee && <th scope=
```

## S12 [style] MODIFY frontend/features/leave/leave.css · .leave-stack

Tambahkan gaya layout untuk penumpukan panel di kolom workspace

Tambahkan utility class .leave-stack untuk mengelola susunan vertikal jika satu lane (misalnya manajer) memiliki beberapa panel (form cuti, penunjukan atasan pengganti, dan panel review/persetujuan).

- Class .leave-stack merender panel-panel dalam susunan grid vertikal dengan spasi konsisten 24px.

```css
.leave-stack {
  display: grid;
  gap: 24px;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestGuardsAndRoles

Perbarui unit test domain untuk pengajuan manajer, penunjukan pengganti, dan verifikasi HRD

Perbarui test suite domain: 1) Ubah TestOnlyEmployeesSubmit atau tambahkan pengujian bahwa manajer sekarang diizinkan mengajukan cuti (GW-LV-PEMOHON) melalui NewRequest(budi, ...), sedangkan peran yang tidak sah (misal RoleHRD jika HRD dilarang mengajukan atau peran lain) ditolak; 2) Tambahkan unit test untuk domain.AssignSubstitute yang memverifikasi skenario sukses (manajer menunjuk manajer lain), penolakan jika pemohon bukan manajer atau bukan pemilik cuti (ErrForbidden), penolakan jika pengganti bukan manajer atau pengganti adalah diri sendiri (ErrInvalidSubstitute); 3) Tambahkan unit test untuk domain.VerifyHRD yang memverifikasi skenario sukses oleh actor RoleHRD dengan catatan valid (<= 300 karakter), penolakan jika bukan HRD (ErrForbidden), dan penolakan jika catatan lebih dari 300 karakter (ErrNoteTooLong).

- TestManagerCanSubmit berhasil tanpa error ketika manajer mengajukan cuti
- AssignSubstitute menolak jika pengganti adalah diri sendiri atau bukan manajer dengan ErrInvalidSubstitute
- VerifyHRD menolak jika aktor bukan HRD dengan ErrForbidden dan menolak catatan > 300 karakter dengan ErrNoteTooLong

```go
func TestManagerCanSubmit(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("manager should be allowed to submit: %v", err)
	}
	if got.EmployeeID != budi.ID || got.Status != StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestAssignSubstituteRules(t *testing.T) {
	manager2 := Employee{ID: "e-ani", Name: "Ani", Role: RoleManager}
	req := LeaveRequest{ID: "r1", EmployeeID: budi.ID, Status: StatusSubmitted}

	if err := AssignSubstitute(req, budi, manager2); err != nil {
		t.Fatalf("valid substitute failed: %v", err)
	}
	if err := AssignSubstitute(req, budi, budi); !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute for self, got %v", err)
	}
	if err := AssignSubstitute(req, budi, rina); !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute for non-manager, got %v", err)
	}
}

func TestVerifyHRDRules(t *testing.T) {
	hrd := Employee{ID: "e-hrd", Name: "HRD Staff", Role: RoleHRD}
	if err := VerifyHRD(hrd, "Disetujui secara HRD"); err != nil {
		t.Fatalf("valid hrd verify failed: %v", err)
	}
	if err := VerifyHRD(budi, "Catatan"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-hrd, got %v", err)
	}
	longNote := strings.Repeat("a", 301)
	if err := VerifyHRD(hrd, longNote); !errors.Is(err, ErrNoteTooLong) {
		t.Fatalf("want ErrNoteTooLong, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock in-memory Store leavetest untuk mendukung penunjukan pengganti dan verifikasi HRD

Perbarui `leavetest.NewStore()` dan method pada `leavetest.Store`: 1) Tambahkan entitas aktor HRD (misal ID `e-hrd`, Nama `Siti`, Role `domain.RoleHRD`) dan manajer kedua (misal ID `e-agus`, Nama `Agus`, Role `domain.RoleManager`) ke People; 2) Implementasikan method `AssignSubstitute(ctx context.Context, id, substituteID, actorID, trace string) error` yang memperbarui `substitute_manager_id` pada `s.Saved[id]` dan menambahkan Event ke `s.Log`; 3) Implementasikan method `VerifyByHRD(ctx context.Context, id, hrdID, note, trace string) error` yang memperbarui data verifikasi HRD pada `s.Saved[id]` dan menambahkan Event ke `s.Log`.

- `leavetest.Store` mengimplementasikan method AssignSubstitute dan VerifyByHRD
- Pemanggilan AssignSubstitute dan VerifyByHRD mencatat trace yang bersesuaian ke `s.Log`
- `NewStore` menyediakan entitas peran HRD dan manajer tambahan untuk skenario pengujian

```go
func (s *Store) AssignSubstitute(_ context.Context, id, substituteID, actorID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.SubstituteManagerID = &substituteID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) VerifyByHRD(_ context.Context, id, hrdID, note, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HRDVerifierID = &hrdID
	r.HRDNote = note
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestAssignSubstituteAndVerifyHRD

Tambah unit test service untuk alur penunjukan pengganti dan verifikasi HRD

Tambahkan pengujian di `service_test.go`: 1) `TestAssignSubstituteStoresTrace` yang memverifikasi bahwa ketika manajer menunjuk pengganti untuk cutinya, service berhasil memanggil store dan mencatat event trace `LV-034`; 2) `TestAssignSubstituteRejectsInvalid` yang memverifikasi error ketika penunjukan melanggar aturan; 3) `TestVerifyHRDStoresTrace` yang memverifikasi bahwa ketika aktor HRD memverifikasi cuti, service berhasil memanggil store dengan trace `LV-035` dan mencatat catatan HRD.

- Service.AssignSubstitute memanggil store dengan trace 'LV-034' saat sukses
- Service.VerifyHRD memanggil store dengan trace 'LV-035' saat sukses
- Pencatatan trace pada audit log terverifikasi di leavetest.Store

```go
func TestAssignSubstituteStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	
	req, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	err = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-agus")
	if err != nil {
		t.Fatalf("assign substitute: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceAssignSubstitute {
		t.Fatalf("want TraceAssignSubstitute LV-034, got %+v", store.Log)
	}
}

func TestVerifyHRDStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	err := svc.VerifyHRD(context.Background(), "e-hrd", req.ID, "Terverifikasi")
	if err != nil {
		t.Fatalf("verify hrd: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want TraceVerifyHRD LV-035, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubstituteAndVerifyHRDEndpoints

Tambah HTTP handler test untuk endpoint substitute dan verify-hrd

Tambahkan pengujian integration handler HTTP: 1) `TestAssignSubstituteEndpoint`: buat permohonan cuti oleh manajer, panggil POST `/leave-requests/{id}/substitute` dengan header X-Actor-Id aktor manajer dan payload JSON `{"substitute_id":"e-agus"}`, periksa response code 200 OK dan log trace `LV-034`; 2) `TestVerifyHRDEndpoint`: panggil POST `/leave-requests/{id}/verify-hrd` dengan aktor HRD dan payload JSON `{"note":"Dokumen lengkap"}`, periksa response code 200 OK dan log trace `LV-035`; 3) Verifikasi penolakan (misal status 403 Forbidden atau 422 Unprocessable Entity) jika aktor bukan HRD saat memanggil verify-hrd.

- POST /leave-requests/{id}/substitute mengembalikan HTTP 200 untuk input valid
- POST /leave-requests/{id}/verify-hrd mengembalikan HTTP 200 dan memverifikasi trace LV-035
- Header X-Actor-Id dibaca dan divalidasi otorisasinya

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"substitute_id":"e-agus"}`
	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/substitute", "e-budi", payload)
	if code != http.StatusOK {
		t.Fatalf("assign substitute: status %d", code)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-034" {
		t.Fatalf("want LV-034 trace, got %+v", store.Log)
	}
}

func TestVerifyHRDEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"note":"Disetujui"}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: status %d", code)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-035" {
		t.Fatalf("want LV-035 trace, got %+v", store.Log)
	}
}
```

## S17 [test] CREATE frontend/features/leave/manager-substitute-panel.test.tsx

Buat unit test komponen ManagerSubstitutePanel

Buat file test Vitest/Testing Library untuk menguji `ManagerSubstitutePanel`: 1) Memastikan komponen merender daftar cuti manajer yang belum memiliki atasan pengganti dan tidak menampilkan pengajuan milik manajer lain atau yang sudah memiliki pengganti; 2) Memastikan opsi dropdown atasan pengganti tidak menyertakan manajer yang sedang login (diri sendiri); 3) Menguji pemanggilan `api.assignSubstitute` dengan parameter `(actorId, requestId, substituteId)` saat tombol konfirmasi diklik, dan trigger callback `onAssigned`; 4) Menampilkan pesan error jika pemanggilan API gagal.

- ManagerSubstitutePanel hanya merender permintaan cuti pemohon yang belum memiliki substitute_manager_id
- Dropdown tidak mengizinkan pemilihan actorId sendiri sebagai pengganti
- Klik konfirmasi memanggil assignSubstitute dan onAssigned

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ManagerSubstitutePanel } from "./manager-substitute-panel";

const managers = [
  { id: "e-budi", name: "Budi", role: "manager" as const },
  { id: "e-agus", name: "Agus", role: "manager" as const },
];

const req: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-budi",
  employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Cuti",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("ManagerSubstitutePanel", () => {
  it("assigns another manager as substitute", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(
      <ManagerSubstitutePanel
        actorId="e-budi"
        requests={[req]}
        managers={managers}
        onAssigned={onAssigned}
      />
    );

    const submitBtn = screen.getByRole("button", { name: /Tunjuk|Pilih|Simpan/i });
    await userEvent.click(submitBtn);

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/hrd-verification-panel.test.tsx

Buat unit test komponen HRDVerificationPanel

Buat file test Vitest/Testing Library untuk menguji `HRDVerificationPanel`: 1) Memastikan komponen merender daftar cuti yang belum diverifikasi HRD (`!hrd_verified_at`); 2) Memastikan textarea catatan HRD menerima input dan membatasi/menolak input lebih dari 300 karakter; 3) Menguji pemanggilan `api.verifyLeaveRequestHRD` dengan parameter `(actorId, requestId, note)` saat tombol verifikasi diklik, dan trigger callback `onVerified`; 4) Menampilkan pesan bila daftar kosong.

- HRDVerificationPanel memanggil verifyLeaveRequestHRD dengan actorId, requestId, dan isi catatan
- Validasi catatan lebih dari 300 karakter menampilkan pesan error dan membatalkan pemanggilan API
- Callback onVerified dipanggil setelah verifikasi berhasil

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HRDVerificationPanel } from "./hrd-verification-panel";

const req: api.LeaveRequest = {
  id: "r1",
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

describe("HRDVerificationPanel", () => {
  it("verifies leave request with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<HRDVerificationPanel actorId="e-hrd" requests={[req]} onVerified={onVerified} />);

    const noteInput = screen.getByRole("textbox");
    await userEvent.type(noteInput, "Verifikasi disetujui");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r1", "Verifikasi disetujui");
    expect(onVerified).toHaveBeenCalled();
  });

  it("prevents submission if note exceeds 300 characters", async () => {
    render(<HRDVerificationPanel actorId="e-hrd" requests={[req]} onVerified={vi.fn()} />);
    const noteInput = screen.getByRole("textbox");
    await userEvent.type(noteInput, "a".repeat(301));
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(screen.getByText(/300 karakter/i)).toBeInTheDocument();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit (misal 'AWAITING_SUBSTITUTE' atau 'HRD_VERIFIED') atau apakah verifikasi HRD dan penunjukan atasan pengganti harus selesai sebelum status berubah menjadi 'APPROVED' / 'REJECTED'.
- BPMN tidak menjelaskan apa yang terjadi jika HRD menolak/tidak memverifikasi cuti atasan (apakah ada jalur penolakan oleh HRD atau hanya catatan verifikasi).
- Apakah verifikasi HRD dan penunjukan atasan pengganti wajib selesai keduanya sebelum pengajuan cuti atasan beralih ke status siap ditinjau atau disetujui? BPMN memodelkannya dengan fork-join paralel (GW-LV-SIAP-SPLIT dan GW-LV-SIAP-JOIN), namun status perantara belum dispesifikasikan secara eksplisit.
- Apakah verifikasi HRD (LV-035) harus dilakukan sebelum atau sesudah penunjukan atasan pengganti (LV-034), atau keduanya dapat diselesaikan secara independen sebelum alur berlanjut ke persetujuan akhir?
- Apakah atasan pengganti yang ditunjuk (LV-034) harus memberikan persetujuan eksplisit sebelum permohonan diteruskan atau otomatis berlaku setelah dipilih?
- Apakah verifikasi HRD (LV-035) merupakan syarat wajib sebelum status cuti atasan dapat berubah menjadi APPROVED pada parallel gateway join (GW-LV-SIAP-JOIN)?
