# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_manager_leave_flow.up.sql

Buat migrasi database untuk penambahan peran HRD, kolom pengganti, dan verifikasi cuti atasan

Menambahkan peran 'hrd' pada tabel employees, menambahkan kolom substitute_id (merujuk ke employees) dan hrd_id serta hrd_note (maksimal 300 karakter) pada tabel leave_requests, serta memperbarui constraint CHECK terkait peran dan catatan HRD.

- Peran 'hrd' valid untuk disimpan di tabel employees
- Kolom substitute_id, hrd_id, hrd_note, dan hrd_verified_at berhasil dibuat pada leave_requests
- Upaya menetapkan substitute_id yang sama dengan employee_id ditolak oleh constraint check_substitute_not_self
- hrd_note dengan panjang lebih dari 300 karakter ditolak oleh constraint check_hrd_note_length

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_hrd_note_length CHECK (char_length(hrd_note) <= 300);
```

## S2 [db] CREATE backend/migrations/000003_manager_leave_flow.down.sql

Buat migrasi rollback untuk perubahan alur cuti atasan

Menghapus kolom substitute_id, hrd_id, hrd_note, hrd_verified_at, constraint terkait pada leave_requests, serta mengembalikan constraint role pada employees.

- Migrasi down berhasil dieksekusi tanpa error
- Skema database kembali ke kondisi sebelum migrasi 000003

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hrd_note_length,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query SQL dan fungsi Store untuk membaca serta memperbarui data pengganti dan verifikasi HRD

Perbarui konstanta selectRequest agar memuat kolom substitute_id, hrd_id, hrd_note, dan hrd_verified_at. Tambahkan fungsi AssignSubstitute (LV-034) untuk mencatat atasan pengganti dan VerifyByHRD (LV-035) untuk mencatat verifikasi dan catatan HRD bersamaan dengan pencatatan leave_events.

- selectRequest mengembalikan nilai substitute_id, hrd_id, hrd_note, dan hrd_verified_at
- AssignSubstitute memperbarui substitute_id dan mencatat event audit ke leave_events dalam satu transaksi
- AssignSubstitute gagal jika substitute_id sama dengan employee_id pemohon
- VerifyByHRD memperbarui hrd_id, hrd_note, hrd_verified_at dan mencatat event audit ke leave_events dalam satu transaksi

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hrd_id, ''), r.hrd_note, r.hrd_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AssignSubstitute(ctx context.Context, reqID, substituteID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2
WHERE id::text = $1 AND employee_id <> $2`,
			reqID, substituteID)
		if err != nil || tag.RowsAffected() == 0 {
			return fmt.Errorf("assign substitute: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}

func (s Store) VerifyByHRD(ctx context.Context, reqID, hrdID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_id = $2, hrd_note = $3, hrd_verified_at = $4
WHERE id::text = $1`,
			reqID, hrdID, note, verifiedAt)
		if err != nil || tag.RowsAffected() == 0 {
			return fmt.Errorf("verify hrd: %w", err)
		}
		return event(ctx, tx, reqID, hrdID, trace, "HRD_VERIFIED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui validasi domain NewRequest untuk mengizinkan peran Manager dan perbarui model LeaveRequest

Perbarui validasi NewRequest agar mengizinkan pemohon dengan peran RoleManager selain RoleEmployee sesuai GW-LV-PEMOHON ("Pemohon seorang atasan? Atasan juga boleh mengajukan cuti"). Tambahkan konstanta RoleHRD ('hrd'), field SubstituteID, HRDID, HRDNote, dan HRDVerifiedAt pada struct LeaveRequest, konstanta error ErrSelfSubstitute, ErrHRDNoteTooLong, ErrNotManager, serta fungsi validasi AssignSubstitute dan VerifyHRD.

- Karyawan dan atasan (manager) dapat membuat LeaveRequest tanpa mendapatkan ErrForbidden.
- RoleHRD terdefinisi sebagai nilai role yang valid.
- Struct LeaveRequest memiliki field SubstituteID, HRDID, HRDNote, dan HRDVerifiedAt.

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHRD      = "hrd"
	MaxHRDNoteLength = 300
)

var (
	ErrSelfSubstitute = errors.New("cannot appoint self as substitute")
	ErrHRDNoteTooLong = errors.New("hrd note exceeds maximum length")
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

Tambahkan method AssignSubstitute dan VerifyHRD pada application Service

Perbarui interface Store pada layer application untuk menyertakan AssignSubstitute dan VerifyByHRD. Tambahkan method AssignSubstitute (LV-034) untuk memvalidasi bahwa aktor adalah atasan pemohon, pengganti bukan diri sendiri dan berstatus manager, lalu memanggil Store.AssignSubstitute. Tambahkan method VerifyHRD (LV-035) untuk memvalidasi bahwa aktor adalah pengguna berperan HRD dan catatan tidak melebihi 300 karakter, lalu memanggil Store.VerifyByHRD.

- AssignSubstitute menolak jika aktor menunjuk dirinya sendiri atau menunjuk pengganti yang bukan bertipe manager.
- VerifyHRD menolak aktor yang bukan memiliki role HRD dengan ErrForbidden.
- VerifyHRD menolak catatan yang lebih dari 300 karakter dengan ErrHRDNoteTooLong.

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

type VerifyHRDInput struct {
	Note string `json:"note"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actor.ID || substituteID == actor.ID {
		return domain.ErrSelfSubstitute
	}
	sub, err := s.actor(ctx, substituteID)
	if err != nil || sub.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	return s.Store.AssignSubstitute(ctx, requestID, substituteID, actor.ID, "LV-034")
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	if len([]rune(note)) > domain.MaxHRDNoteLength {
		return domain.ErrHRDNoteTooLong
	}
	return s.Store.VerifyByHRD(ctx, requestID, actor.ID, note, s.Now(), "LV-035")
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan rute HTTP untuk assign-substitute dan verify-hrd

Tambahkan pendaftaran rute POST /leave-requests/{id}/substitute dan POST /leave-requests/{id}/verify-hrd pada Register. Implementasikan handler assignSubstitute dan verifyHRD yang membaca actor dari context, mendecode body JSON, memanggil Service.AssignSubstitute dan Service.VerifyHRD, lalu merespons dengan JSON atau error HTTP yang sesuai.

- POST /leave-requests/{id}/substitute memanggil h.Service.AssignSubstitute dan mengembalikan status 200 saat berhasil.
- POST /leave-requests/{id}/verify-hrd memanggil h.Service.VerifyHRD dan mengembalikan status 200 saat berhasil.
- Error validasi menghasilkan status HTTP 400 atau 403 sesuai pemetaan error di fail().

```go
mux.HandleFunc("POST /leave-requests/{id}/substitute", h.assignSubstitute)
mux.HandleFunc("POST /leave-requests/{id}/verify-hrd", h.verifyHRD)

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), id, in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in application.VerifyHRDInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.VerifyHRD(r.Context(), actor(r), id, in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · assignSubstituteLeaveRequest

Tambahkan fungsi client API frontend untuk penunjukan atasan pengganti dan verifikasi HRD

Perbarui tipe LeaveRequest untuk mencakup substitute_id, hrd_id, hrd_note, dan hrd_verified_at. Tambahkan fungsi assignSubstituteLeaveRequest (LV-034) untuk memanggil POST /leave-requests/${id}/substitute dan verifyHRDLeaveRequest (LV-035) untuk memanggil POST /leave-requests/${id}/verify-hrd.

- assignSubstituteLeaveRequest mengirimkan request POST ke path /leave-requests/{id}/substitute dengan payload substitute_id.
- verifyHRDLeaveRequest mengirimkan request POST ke path /leave-requests/{id}/verify-hrd dengan payload note.

```ts
/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteLeaveRequest(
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
export function verifyHRDLeaveRequest(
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

Buat komponen panel penunjukan atasan pengganti

Implementasikan komponen UI ManagerSubstitutePanel untuk userTask LV-034 'Tunjuk atasan pengganti'. Komponen ini menampilkan daftar permintaan cuti yang diajukan oleh atasan yang sedang aktif (actorId) dengan status SUBMITTED dan belum memiliki substitute_id. Menyediakan dropdown pilihan atasan lain (karyawan dengan role 'manager' selain pemohon) dan tombol 'Tunjuk Pengganti' yang memanggil API assignSubstituteLeaveRequest.

- Komponen hanya menampilkan permintaan cuti milik atasan aktif dengan status SUBMITTED yang belum memiliki substitute_id.
- Dropdown atasan pengganti hanya memuat atasan lain (bukan dirinya sendiri).
- Setelah pemanggilan assignSubstituteLeaveRequest berhasil, callback onAssigned dipanggil untuk memuat ulang data.

```tsx
"use client";

import { useState } from "react";
import { Employee, LeaveRequest, assignSubstituteLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface ManagerSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  managers: Employee[];
  onAssigned: () => void;
}

export function ManagerSubstitutePanel({ actorId, requests, managers, onAssigned }: ManagerSubstitutePanelProps) {
  const unassigned = requests.filter((r) => r.employeeId === actorId && r.status === "SUBMITTED" && !r.substitute_id);
  const availableManagers = managers.filter((m) => m.id !== actorId);
  const [substitutes, setSubstitutes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  if (unassigned.length === 0) return null;

  async function handleAssign(requestId: string) {
    const substituteId = substitutes[requestId] || availableManagers[0]?.id;
    if (!substituteId) return;
    setError(null);
    setBusy(requestId);
    try {
      await assignSubstituteLeaveRequest(actorId, requestId, substituteId);
      onAssigned();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Atasan Pengganti</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <ul className="leave-review">
        {unassigned.map((r) => (
          <li key={r.id} className="leave-review__item">
            <div>
              <p className="leave-review__who">{formatRange(r.startDate, r.endDate)} ({r.days} hari)</p>
              <p>{r.reason}</p>
            </div>
            <div className="leave-substitute__action">
              <select
                value={substitutes[r.id] ?? availableManagers[0]?.id ?? ""}
                onChange={(e) => setSubstitutes({ ...substitutes, [r.id]: e.target.value })}
              >
                {availableManagers.map((m) => (
                  <option key={m.id} value={m.id}>{m.name}</option>
                ))}
              </select>
              <button
                type="button"
                className="leave-button"
                disabled={busy === r.id || availableManagers.length === 0}
                onClick={() => handleAssign(r.id)}
              >
                {busy === r.id ? "Menyimpan..." : "Tunjuk Pengganti"}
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

Buat komponen panel verifikasi cuti atasan oleh HRD

Implementasikan komponen UI HRDVerificationPanel untuk userTask LV-035 'Verifikasi cuti atasan'. Komponen ini menampilkan daftar permohonan cuti dari atasan (pemohon dengan peran manager) yang statusnya SUBMITTED dan belum diverifikasi HRD (hrd_verified_at kosong). Menyediakan textarea input catatan maksimal 300 karakter sesuai batasan BPMN, tombol 'Verifikasi Cuti', dan memanggil API verifyHRDLeaveRequest.

- Textarea catatan HRD membatasi input maksimal 300 karakter (maxLength={300}).
- Menampilkan daftar cuti yang statusnya SUBMITTED dan belum diverifikasi HRD (hrd_verified_at kosong).
- Setelah pemanggilan verifyHRDLeaveRequest berhasil, onVerified dipanggil untuk memperbarui data tampilan.

```tsx
"use client";

import { useState } from "react";
import { LeaveRequest, verifyHRDLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface HRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HRDVerificationPanel({ actorId, requests, onVerified }: HRDVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED" && !r.hrd_verified_at);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    const note = notes[requestId] || "";
    if (note.length > 300) {
      setError("Catatan HRD maksimal 300 karakter.");
      return;
    }
    setError(null);
    setBusy(requestId);
    try {
      await verifyHRDLeaveRequest(actorId, requestId, note);
      onVerified();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi HRD gagal disimpan.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Cuti Atasan</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan cuti yang memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
                {r.substitute_id && <p className="leave-muted">Pengganti telah ditunjuk</p>}
              </div>
              <label htmlFor={`hrd-note-${r.id}`} className="leave-review__note">
                Catatan HRD (maks 300 karakter)
              </label>
              <textarea
                id={`hrd-note-${r.id}`}
                rows={2}
                maxLength={300}
                value={notes[r.id] ?? ""}
                onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })}
              />
              <button
                type="button"
                className="leave-button"
                disabled={busy === r.id}
                onClick={() => handleVerify(r.id)}
              >
                {busy === r.id ? "Memproses..." : "Verifikasi Cuti"}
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

Perbarui tabel riwayat permintaan cuti untuk menampilkan info atasan pengganti dan verifikasi HRD

Perbarui komponen LeaveList dengan menambahkan kolom atau penanda terkait atasan pengganti dan catatan/status verifikasi HRD pada setiap baris permintaan cuti, sehingga pengguna dapat melihat data baru yang disimpan oleh alur atasan.

- Tabel memiliki kolom indikator status pengganti dan catatan HRD.
- Menampilkan status terverifikasi atau catatan HRD bila tersedia, dan fallback '—' bila kosong.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Catatan HRD</th>
                    <th scope="col">Catatan Review</th>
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
                      <td className="leave-muted">{r.substitute_id ? "Ditunjuk" : "—"}</td>
                      <td className="leave-muted">{r.hrd_note || (r.hrd_verified_at ? "Terverifikasi" : "—")}</td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan alur pengajuan cuti atasan, penunjukan pengganti, dan peran HRD pada LeaveWorkspace

Perbarui LeaveWorkspace: 1) Di dropdown 'Masuk sebagai', tampilkan peran 'HRD' jika role karyawan adalah 'hrd'. 2) Izinkan peran manager juga menampilkan form pengajuan cuti (sesuai GW-LV-PEMOHON 'Atasan juga boleh mengajukan cuti') sekaligus panel penunjukan atasan pengganti (ManagerSubstitutePanel) dan panel review bawahan. 3) Tampilkan HRDVerificationPanel ketika pengguna yang masuk memiliki role 'hrd'.

- Dropdown 'Masuk sebagai' menampilkan opsi dengan label 'HRD' bagi karyawan berrole hrd.
- Pengguna dengan peran 'manager' dapat melihat form pengajuan cuti dan panel penunjukan atasan pengganti.
- Pengguna dengan peran 'hrd' melihat panel verifikasi HRD.
- Data permintaan cuti dapat diperbarui setelah submit pengajuan, verifikasi HRD, atau penunjukan atasan pengganti.

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const isManager = actor?.role === "manager";
      const isHRD = actor?.role === "hrd";
      const managers = employees.filter((e) => e.role === "manager");

      const roleLabel = (role: string) => {
        if (role === "manager") return "Atasan";
        if (role === "hrd") return "HRD";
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
              <div className="leave-forms-stack">
                {isHRD && (
                  <HRDVerificationPanel actorId={actor.id} requests={requests} onVerified={reload} />
                )}
                {isManager && (
                  <>
                    <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
                    <ManagerSubstitutePanel actorId={actor.id} requests={requests} managers={managers} onAssigned={reload} />
                    <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                  </>
                )}
                {!isManager && !isHRD && (
                  <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
                )}
              </div>
              <LeaveList
                title={isManager || isHRD ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={isManager || isHRD}
              />
            </div>
          )}
        </main>
      );
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk susunan form majemuk dan tombol aksi atasan pengganti

Tambahkan utility styling `.leave-forms-stack` dan `.leave-substitute__action` pada `leave.css` untuk merapikan tata letak beberapa panel (panel form, verifikasi, dan penunjukan atasan pengganti) pada grid antarmuka cuti.

- Panel-panel di kolom sebelah kiri memiliki jarak vertikal 24px yang rapi.
- Dropdown pemilihan atasan pengganti dan tombol 'Tunjuk Pengganti' tersusun berdampingan secara responsif.

```css
.leave-forms-stack {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.leave-substitute__action {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.leave-substitute__action select {
  flex: 1;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung data HRD, AssignSubstitute, dan VerifyByHRD

Perbarui `NewStore` untuk menyertakan karyawan HRD (misal `e-siti` dengan role `RoleHRD`) dan atasan lain (misal `e-andi` dengan role `RoleManager`). Tambahkan method `AssignSubstitute(ctx, reqID, substituteID, actorID, trace)` dan `VerifyByHRD(ctx, reqID, hrdID, note, verifiedAt, trace)` pada `*Store` agar memenuhi interface `application.Store` yang baru, mencatat mutasi pada `s.Saved[reqID]` dan riwayat pada `s.Log`.

- `*leavetest.Store` mengimplementasikan method `AssignSubstitute` dan `VerifyByHRD` dengan signature yang sesuai `application.Store`.
- `s.Log` mencatat event dengan trace yang dikirimkan saat `AssignSubstitute` dan `VerifyByHRD` dipanggil.
- `NewStore()` menyediakan entitas berrole HRD dan Manager untuk kebutuhan pengujian alur atasan.

```go
func (s *Store) AssignSubstitute(_ context.Context, reqID, substituteID, actorID, trace string) error {
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	r.SubstituteID = substituteID
	s.Saved[reqID] = r
	s.Log = append(s.Log, Event{reqID, trace})
	return nil
}

func (s *Store) VerifyByHRD(_ context.Context, reqID, hrdID, note string, verifiedAt time.Time, trace string) error {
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

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestOnlyEmployeesSubmit

Perbarui unit test domain untuk mengizinkan pengajuan cuti oleh atasan

Perbarui pengujian `TestOnlyEmployeesSubmit` menjadi pengujian yang memverifikasi bahwa atasan (RoleManager) sekarang dapat mengajukan cuti (GW-LV-PEMOHON). Hapus atau sesuaikan ekspektasi `ErrForbidden` untuk pengajuan oleh `budi` (RoleManager), dan pastikan bahwa peran lain (seperti HRD) ditolak dengan `ErrForbidden`.

- Pengujian memverifikasi bahwa `NewRequest` berhasil membuat `LeaveRequest` ketika diajukan oleh pemohon dengan `RoleManager`.
- Pengujian memverifikasi bahwa `NewRequest` menghasilkan `ErrForbidden` jika peran bukan `RoleEmployee` dan bukan `RoleManager`.

```go
func TestManagerCanSubmit(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti liburan", now)
	if err != nil {
		t.Fatalf("manager should be able to submit leave: %v", err)
	}
	if got.EmployeeID != budi.ID || got.Status != StatusSubmitted {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}

func TestHRDCannotSubmit(t *testing.T) {
	hrd := Employee{ID: "e-hrd", Name: "HRD User", Role: RoleHRD}
	if _, err := NewRequest(hrd, day(17), day(17), "x", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HRD, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestAssignSubstituteAndVerifyHRD

Tambahkan unit test application service untuk penunjukan atasan pengganti dan verifikasi HRD

Tambahkan test function baru di `service_test.go` untuk menguji: 1) `AssignSubstitute`: memastikan penunjukan berhasil dengan trace `LV-034`, menolak jika pengganti adalah diri sendiri (`ErrSelfSubstitute`), dan menolak jika pengganti bukan manager (`ErrForbidden`). 2) `VerifyHRD`: memastikan verifikasi HRD berhasil dengan trace `LV-035`, menolak jika aktor bukan HRD (`ErrForbidden`), dan menolak jika panjang catatan melebihi 300 karakter (`ErrHRDNoteTooLong`).

- `TestAssignSubstitute` memverifikasi pencegahan penunjukan diri sendiri dan pencatatan trace `LV-034`.
- `TestVerifyHRD` memverifikasi pencegahan aktor non-HRD, pencegahan catatan > 300 karakter, dan pencatatan trace `LV-035`.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	ctx := context.Background()
	req, _ := s.Submit(ctx, "e-budi", input)

	// Error self substitute
	if err := s.AssignSubstitute(ctx, "e-budi", req.ID, "e-budi"); !errors.Is(err, domain.ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}

	// Success assign
	store.People["e-andi"] = domain.Employee{ID: "e-andi", Name: "Andi", Role: domain.RoleManager}
	if err := s.AssignSubstitute(ctx, "e-budi", req.ID, "e-andi"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-034" {
		t.Fatalf("expected trace LV-034, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestAssignSubstituteAndVerifyHRDHTTP

Tambahkan pengujian handler HTTP untuk rute penunjukan pengganti dan verifikasi HRD

Tambahkan skenario pengujian pada `handler_test.go` yang memanggil endpoint `POST /leave-requests/{id}/substitute` (LV-034) dan `POST /leave-requests/{id}/verify-hrd` (LV-035). Uji respons status 200 OK saat payload valid, serta kode status error saat payload atau hak akses tidak valid.

- `POST /leave-requests/{id}/substitute` menghasilkan status 200 OK ketika dipanggil oleh atasan pemohon dengan `substitute_id` atasan lain.
- `POST /leave-requests/{id}/verify-hrd` menghasilkan status 200 OK ketika dipanggil oleh pengguna berrole HRD.

```go
func TestSubstituteAndVerifyEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-andi"] = domain.Employee{ID: "e-andi", Name: "Andi", Role: domain.RoleManager}
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-andi"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/verify-hrd", "e-siti", `{"note":"Verified OK"}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd: want 200, got %d", code)
	}
}
```

## S17 [test] CREATE frontend/features/leave/manager-substitute-panel.test.tsx

Buat unit test komponen UI ManagerSubstitutePanel

Buat file pengujian untuk komponen `ManagerSubstitutePanel` yang memverifikasi bahwa: 1) Hanya menampilkan permohonan cuti atasan aktif yang berstatus SUBMITTED dan belum memiliki atasan pengganti. 2) Opsi dropdown atasan pengganti tidak mencakup pemohon cuti itu sendiri. 3) Mengklik tombol 'Tunjuk Pengganti' memanggil `assignSubstituteLeaveRequest` dengan ID pemohon, ID permohonan cuti, dan ID pengganti.

- Komponen tidak menampilkan baris permohonan jika permohonan bukan milik `actorId` atau sudah memiliki `substitute_id`.
- Dropdown pengganti tidak menampilkan nama pemohon yang sedang login.
- Pemanggilan tombol aksi men-trigger `assignSubstituteLeaveRequest` dan callback `onAssigned`.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ManagerSubstitutePanel } from "./manager-substitute-panel";

const managers: api.Employee[] = [
  { id: "e-budi", name: "Budi", role: "manager" },
  { id: "e-andi", name: "Andi", role: "manager" },
];
const req: api.LeaveRequest = {
  id: "r1", employeeId: "e-budi", employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Libur", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("ManagerSubstitutePanel", () => {
  it("assigns substitute manager", async () => {
    const spy = vi.spyOn(api, "assignSubstituteLeaveRequest").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<ManagerSubstitutePanel actorId="e-budi" requests={[req]} managers={managers} onAssigned={onAssigned} />);

    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Pengganti/i }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "e-andi");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/hrd-verification-panel.test.tsx

Buat unit test komponen UI HRDVerificationPanel

Buat file pengujian untuk komponen `HRDVerificationPanel` yang memverifikasi bahwa: 1) Menampilkan daftar permohonan yang belum diverifikasi HRD (`hrd_verified_at` kosong). 2) Menolak verifikasi jika catatan melebihi batas 300 karakter sesuai BPMN LV-035. 3) Mengklik tombol verifikasi memanggil `verifyHRDLeaveRequest` dengan catatan yang dimasukkan.

- Komponen memvalidasi batasan 300 karakter pada catatan verifikasi sebelum memanggil API.
- Komponen memanggil `verifyHRDLeaveRequest` dan menjalankan callback `onVerified` setelah aksi verifikasi sukses.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HRDVerificationPanel } from "./hrd-verification-panel";

const req: api.LeaveRequest = {
  id: "r1", employeeId: "e-budi", employeeName: "Budi",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Libur", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("HRDVerificationPanel", () => {
  it("verifies leave request with note", async () => {
    const spy = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<HRDVerificationPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);

    await userEvent.click(screen.getByRole("button", { name: /Verifikasi Cuti/i }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r1", "");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit (state enum) untuk LV-034 dan LV-035, apakah ada status perantara sebelum peninjauan akhir atau tetap berstatus SUBMITTED.
- BPMN tidak menjelaskan apakah penunjukan atasan pengganti dan verifikasi HRD harus selesai sebelum peninjauan manager lain atau apakah alur paralel GW-LV-SIAP-JOIN langsung menuju peninjauan standar.
- BPMN tidak menjelaskan apakah penunjukan pengganti (LV-034) dan verifikasi HRD (LV-035) harus selesai sebelum peninjauan cuti (LV-002) dapat disetujui, atau apakah status cuti perlu dibedakan saat kedua tugas paralel tersebut sedang berjalan.
- Apakah penunjukan atasan pengganti (LV-034) dan verifikasi cuti atasan (LV-035) harus diselesaikan sebelum atasan lain/sistem dapat memutuskan permohonan cuti atasan (GW-LV-SIAP-JOIN), atau dapat dilakukan secara paralel tanpa memblokir penolakan/persetujuan awal?
- BPMN tidak mendefinisikan secara eksplisit apakah review persetujuan akhir (LV-003) harus menunggu hingga kedua jalur paralel (penunjukan atasan pengganti LV-034 dan verifikasi HRD LV-035) selesai dilakukan sebelum atasan dapat menyetujui/menolak.
