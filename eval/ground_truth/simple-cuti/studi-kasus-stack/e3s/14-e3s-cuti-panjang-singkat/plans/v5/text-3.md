# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_long_leave_workflow.up.sql

Buat migrasi SQL untuk role HRD dan atribut alur cuti baru

Menambahkan peran 'hrd' ke dalam constraint check tabel `employees`. Menambahkan kolom pada tabel `leave_requests`: `delegate_id` (mereferensikan `employees(id)` untuk penunjukan pengganti tugas pada LV-016), `hr_verifier_id` (mereferensikan `employees(id)` untuk verifikasi HRD pada LV-015), `hr_verified_at` (timestamptz), `notified_teammates` (boolean, default false untuk LV-017), serta `delegated_tasks` (boolean, default false untuk LV-018). Menambahkan check constraint bahwa `delegate_id` tidak boleh sama dengan `employee_id` sesuai dengan aturan NOTE-LV-016.

- Migrasi 000003_long_leave_workflow.up.sql berhasil dieksekusi tanpa error.
- Constraint role pada employees menerima nilai 'hrd'.
- Constraint pada leave_requests menolak jika delegate_id sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN notified_teammates BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegated_tasks BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT leave_requests_delegate_check CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_long_leave_workflow.down.sql

Buat migrasi rollback untuk penambahan alur cuti baru

Menghapus kolom delegate_id, hr_verifier_id, hr_verified_at, notified_teammates, dan delegated_tasks dari tabel `leave_requests`, serta mengembalikan constraint role tabel `employees` ke ('employee', 'manager').

- Migrasi 000003_long_leave_workflow.down.sql berhasil mengeksekusi rollback dan mengembalikan skema awal.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_delegate_check,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS notified_teammates,
    DROP COLUMN IF EXISTS delegated_tasks;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui fungsi scan dan query adapter postgres untuk membaca dan menyimpan kolom alur baru

Perbarui fungsi `scan` di `store.go` agar memetakan kolom `delegate_id`, `hr_verifier_id`, `hr_verified_at`, `notified_teammates`, dan `delegated_tasks`. Sesuaikan query `SELECT` yang memanggil `scan` untuk menyertakan kolom-kolom baru tersebut. Tambahkan method pembaruan verifikasi HRD (`VerifyHR`), penunjukan pengganti (`AssignDelegate`), dan update flag tugas tim (`UpdateChecklist`) dalam transaksi yang mencatat ke `leave_events`.

- Fungsi scan membaca 17 kolom dari baris hasil query database.
- Semua query SELECT pada leave_requests menyertakan kolom alur cuti baru.
- Pencatatan event pada `leave_events` tetap berjalan pada tiap mutasi status/alur.

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.DelegateID, &r.HRVerifierID, &r.HRVerifiedAt, &r.NotifiedTeammates, &r.DelegatedTasks)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest, peran RoleHRD, konstanta trace, dan aturan validasi alur cuti baru

Menambahkan `RoleHRD Role = "hrd"` dan konstanta trace untuk tugas BPMN baru: `TraceVerifyHR = "LV-015"`, `TraceAssignDelegate = "LV-016"`, `TraceNotifyTeammates = "LV-017"`, `TraceDelegateTasks = "LV-018"`. Menambahkan error domain baru `ErrNotHRD`, `ErrDelegateIsRequester`, `ErrRequestNotSubmitted`, `ErrLongLeaveRequirementNotMet`. Menambahkan field pada `LeaveRequest`: `DelegateID *string`, `HRVerifierID *string`, `HRVerifiedAt *time.Time`, `NotifiedTeammates bool`, dan `DelegatedTasks bool`. Menambahkan fungsi domain: `VerifyHR(actor Employee, now time.Time)` yang memastikan actor adalah HRD dan status masih SUBMITTED; `AssignDelegate(actor Employee, delegate Employee)` yang memastikan actor adalah manajer dan delegate bukan pemohon; serta method `CanReview()` yang memeriksa jika lama cuti > 5 hari, verifikasi HRD dan penunjukan delegate sudah selesai.

- RoleHRD bertipe Role dan bernilai string 'hrd'.
- Method VerifyHR menolak jika actor bukan HRD dan mengembalikan ErrNotHRD.
- Method AssignDelegate menolak jika delegateID sama dengan EmployeeID dan mengembalikan ErrDelegateIsRequester.
- Entitas LeaveRequest memuat field DelegateID, HRVerifierID, HRVerifiedAt, NotifiedTeammates, dan DelegatedTasks.

```go
const (
	RoleHRD Role = "hrd"
	TraceVerifyHR       = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotify         = "LV-017"
	TraceDelegateTasks  = "LV-018"
)

var (
	ErrNotHRD              = errors.New("only HRD can verify")
	ErrDelegateIsRequester = errors.New("delegate cannot be requester")
	ErrRequirementNotMet   = errors.New("leave prerequisites not met")
)

func (r *LeaveRequest) VerifyHR(actor Employee, now time.Time) error {
	if actor.Role != RoleHRD { return ErrNotHRD }
	if r.Status != StatusSubmitted { return ErrInvalidStatus }
	r.HRVerifierID = &actor.ID
	r.HRVerifiedAt = &now
	return nil
}

func (r *LeaveRequest) AssignDelegate(actor Employee, delegateID string) error {
	if actor.Role != RoleManager { return ErrForbidden }
	if delegateID == r.EmployeeID { return ErrDelegateIsRequester }
	r.DelegateID = &delegateID
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui application Service untuk menangani verifikasi HRD, penetapan pengganti, checklist rekan kerja, dan validasi prasyarat review

Menambahkan method baru pada `Service`: `VerifyHR(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error)`, `AssignDelegate(ctx context.Context, actorID string, requestID string, delegateID string) (domain.LeaveRequest, error)`, dan `UpdateChecklist(ctx context.Context, actorID string, requestID string, notifiedTeammates *bool, delegatedTasks *bool) (domain.LeaveRequest, error)`. Memperbarui method `Review(ctx, actorID, requestID, decision, note)` agar jika `req.Days > 5`, sistem memastikan `req.HRVerifierID != nil` dan `req.DelegateID != nil` sebelum manajer menyetujui/menolak, mengembalikan `domain.ErrRequirementNotMet` jika belum lengkap.

- Service.VerifyHR memanggil store untuk mencatat hr_verifier_id dan trace LV-015.
- Service.AssignDelegate memanggil store untuk mencatat delegate_id dan trace LV-016.
- Service.Review menolak eksekusi review jika lama cuti > 5 hari namun verifikasi HRD atau penunjukan delegasi belum dilakukan.

```go
func (s Service) VerifyHR(ctx context.Context, actorID, reqID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Find(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.VerifyHR(actor, s.Now()); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.VerifyHR(ctx, req.ID, actor.ID, s.Now(), domain.TraceVerifyHR)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, reqID, delegateID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Find(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.AssignDelegate(actor, delegateID); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.AssignDelegate(ctx, req.ID, delegateID, domain.TraceAssignDelegate)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint API HTTP untuk alur verifikasi HRD, delegasi, dan checklist tim

Menambahkan route HTTP pada `Handler.Register`: `POST /api/v1/leave-requests/{id}/verify-hr` (memanggil `h.verifyHR`), `POST /api/v1/leave-requests/{id}/assign-delegate` (memanggil `h.assignDelegate`), dan `PATCH /api/v1/leave-requests/{id}/checklist` (memanggil `h.updateChecklist`). Menambahkan struct payload input `assignDelegateInput` dan `checklistInput`. Menambahkan mapping error baru ke tabel `failures`: `domain.ErrNotHRD` -> 403 Forbidden, `domain.ErrDelegateIsRequester` -> 422 Unprocessable Entity, `domain.ErrRequirementNotMet` -> 409 Conflict.

- POST /api/v1/leave-requests/{id}/verify-hr memanggil Service.VerifyHR dengan header actor.
- POST /api/v1/leave-requests/{id}/assign-delegate menerima JSON delegate_id dan memvalidasi via Service.AssignDelegate.
- Kegagalan domain ErrNotHRD menghasilkan HTTP 403, ErrDelegateIsRequester menghasilkan HTTP 422, dan ErrRequirementNotMet menghasilkan HTTP 409.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-delegate", h.assignDelegate)
	mux.HandleFunc("PATCH /api/v1/leave-requests/{id}/checklist", h.checklist)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type assignDelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui interface data dan client API frontend untuk mendukung endpoint alur verifikasi cuti baru

Perbarui interface `LeaveRequest` di `frontend/lib/api.ts` agar menyertakan `delegate_id?: string | null`, `hr_verifier_id?: string | null`, `hr_verified_at?: string | null`, `notified_teammates?: boolean`, dan `delegated_tasks?: boolean`. Tambahkan fungsi API helper: `verifyHR(actorId: string, requestId: string): Promise<LeaveRequest>`, `assignDelegate(actorId: string, requestId: string, delegateId: string): Promise<LeaveRequest>`, dan `updateChecklist(actorId: string, requestId: string, input: { notified_teammates?: boolean; delegated_tasks?: boolean }): Promise<LeaveRequest>`.

- Interface LeaveRequest memuat properti delegate_id, hr_verifier_id, hr_verified_at, notified_teammates, dan delegated_tasks.
- Fungsi verifyHR mengirim POST ke /api/v1/leave-requests/{id}/verify-hr dengan header X-Actor-Id.
- Fungsi assignDelegate mengirim POST ke /api/v1/leave-requests/{id}/assign-delegate membawa JSON delegate_id.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  delegate_id?: string | null;
  hr_verifier_id?: string | null;
  hr_verified_at?: string | null;
  notified_teammates: boolean;
  delegated_tasks: boolean;
}

export async function verifyHR(actorId: string, id: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/verify-hr`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}

export async function assignDelegate(actorId: string, id: string, delegateId: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/assign-delegate`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk verifikasi HRD, penetapan pengganti, checklist rekan, dan badge checklist

Tambahkan class CSS baru pada `frontend/features/leave/leave.css` untuk mendukung panel HRD (`.leave-hr-panel`), kartu aksi penunjukan pengganti (`.leave-delegate-select`), daftar checklist persiapan cuti singkat pemohon (`.leave-checklist`), dan indikator badge/chip verifikasi cuti (`.leave-badge`, `.leave-badge--done`).

- Class CSS `.leave-checklist`, `.leave-badge`, `.leave-badge--done`, dan `.leave-field-group` tersedia di leave.css.
- Komponen form dan list dapat menampilkan styling checklist dan badge tanpa error layout.

```css
.leave-checklist {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-checklist label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}

.leave-badge {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-line);
  color: var(--color-ink-muted);
}

.leave-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-field-group {
  display: grid;
  gap: 6px;
  margin: 8px 0;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review manajer untuk penunjukan pengganti cuti panjang dan validasi prasyarat sebelum persetujuan

Perbarui `ReviewItem` dan `LeaveReviewPanel` di `frontend/features/leave/leave-review-panel.tsx`. Terima properti daftar `employees` untuk memilih rekan kerja sebagai pengganti tugas (LV-016). Jika permintaan cuti > 5 hari, tampilkan dropdown pilihan pengganti (bukan pemohon sendiri sesuai NOTE-LV-016) beserta tombol simpan pengganti yang memanggil `assignDelegate`. Tampilkan indikator status verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016), serta nonaktifkan tombol 'Setujui' jika cuti > 5 hari dan prasyarat tersebut belum dipenuhi.

- Jika request.days > 5, manajer dapat memilih karyawan lain sebagai pengganti (LV-016) dan memanggil assignDelegate.
- Pemohon tidak muncul dalam opsi pemilihan pengganti tugas (NOTE-LV-016).
- Tombol persetujuan ('Setujui') tidak dapat diklik atau dicegah jika request.days > 5 namun belum diverifikasi HRD atau belum ditunjuk pengganti.

```tsx
import { useState } from "react";
import { type Employee, type LeaveRequest, approveLeaveRequest, rejectLeaveRequest, assignDelegate } from "@/lib/api";

// Pada ReviewItemProps tambahkan employees: Employee[]
// Di dalam ReviewItem:
const [delegateId, setDelegateId] = useState(request.delegate_id ?? "");
const isLongLeave = request.days > 5;
const canApprove = !isLongLeave || (Boolean(request.hr_verifier_id) && Boolean(request.delegate_id));

// Handler untuk assignDelegate:
async function handleAssignDelegate() {
  if (!delegateId) return;
  setBusy(true);
  try {
    const updated = await assignDelegate(actorId, request.id, delegateId);
    onDecided(updated);
  } catch (e: any) {
    setError(e.message || "Gagal menunjuk pengganti.");
  } finally {
    setBusy(false);
  }
}
```

## S10 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen LeaveHRPanel untuk verifikasi HRD pada pengajuan cuti panjang

Buat komponen baru `LeaveHRPanel` di `frontend/features/leave/leave-hr-panel.tsx`. Komponen ini merender daftar permintaan cuti berstatus `SUBMITTED` dengan durasi `days > 5` yang belum diverifikasi HRD (`hr_verifier_id == null`). Komponen menyediakan tombol 'Verifikasi' yang memanggil `verifyHR(actorId, request.id)` (LV-015). Setelah verifikasi berhasil, panggil callback `onVerified`.

- Komponen LeaveHRPanel merender permintaan cuti berstatus SUBMITTED dengan days > 5 yang belum memiliki hr_verifier_id.
- Mengklik tombol 'Verifikasi' memanggil verifyHR dengan actorId dan id permintaan cuti.
- Setelah sukses, callback onVerified dipanggil untuk memuat ulang data.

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
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pending = requests.filter((r) => r.status === "SUBMITTED" && r.days > 5 && !r.hr_verifier_id);

  async function handleVerify(id: string) {
    setError(null);
    setBusyId(id);
    try {
      await verifyHR(actorId, id);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Verifikasi gagal. Coba lagi.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD (&gt; 5 Hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti panjang yang perlu diverifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employee_name} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.start_date, r.end_date)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" className="leave-button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>
                {busyId === r.id ? "Memverifikasi..." : "Verifikasi Pengajuan"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan checklist rekan, info pengganti, dan status verifikasi HRD

Perbarui `LeaveList` di `frontend/features/leave/leave-list.tsx`. Untuk pemohon pada cuti singkat (<= 5 hari) berstatus SUBMITTED, tampilkan checklist interaktif untuk LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') yang memanggil `updateChecklist`. Tampilkan kolom/informasi baru pada tabel: Pengganti (`delegate_id`), verifikasi HRD (`hr_verifier_id`), dan catatan checklist.

- Kolom delegasi dan status verifikasi HRD ditampilkan untuk pengajuan cuti > 5 hari.
- Pemohon dengan cuti <= 5 hari dapat mencentang checklist rekan satu tim (LV-017) dan titipan pekerjaan (LV-018).
- Perubahan checklist memicu panggilan API updateChecklist.

```tsx
import { updateChecklist, type LeaveRequest } from "@/lib/api";

// Tambahkan kolom 'Delegasi / HRD' pada thead & tbody:
// Di tbody mapping:
<td>
  {r.days > 5 ? (
    <div className="leave-muted" style={{ fontSize: "0.8125rem" }}>
      <span>HRD: {r.hr_verifier_id ? "✓ Diverifikasi" : "Belum"}</span><br />
      <span>Pengganti: {r.delegate_id ?? "Belum ditunjuk"}</span>
    </div>
  ) : (
    r.employee_id === actorId && r.status === "SUBMITTED" ? (
      <div className="leave-checklist">
        <label><input type="checkbox" checked={r.notified_teammates} onChange={(e) => updateChecklist(actorId, r.id, { notified_teammates: e.target.checked }).then(onReload)} /> Kabari rekan tim</label>
        <label><input type="checkbox" checked={r.delegated_tasks} onChange={(e) => updateChecklist(actorId, r.id, { delegated_tasks: e.target.checked }).then(onReload)} /> Titip pekerjaan</label>
      </div>
    ) : (
      <span className="leave-muted">Cuti singkat</span>
    )
  )}
</td>
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan integrasi panel baru

Perbarui `frontend/features/leave/leave-workspace.tsx` untuk mengenali peran HRD (`actor.role === 'hrd'`). Jika peran yang dipilih adalah HRD, tampilkan komponen `LeaveHRPanel` dan daftar semua permintaan cuti. Berikan opsi peran 'HRD' pada dropdown pemilih aktor. Teruskan `employees` dan callback `reload` ke `LeaveReviewPanel` dan `LeaveList`.

- Dropdown 'Masuk sebagai' menampilkan opsi peran HRD untuk karyawan dengan role hrd.
- Saat aktor HRD dipilih, panel LeaveHRPanel ditampilkan menggantikan form permohonan / panel manajer.
- Data permintaan cuti dapat dimuat ulang setelah aksi verifikasi atau review selesai.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";

// Di dalam LeaveWorkspace:
const isHRD = actor?.role === "hrd";
const manager = actor?.role === "manager";

// Label opsi actor select:
<option key={e.id} value={e.id}>
  {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
</option>

// Render dalam leave-grid:
{isHRD ? (
  <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />
) : manager ? (
  <LeaveReviewPanel actorId={actor.id} requests={requests} employees={employees} onDecided={reload} />
) : (
  <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
)}
<LeaveList title={manager || isHRD ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager || isHRD} actorId={actor.id} onReload={reload} />
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung pengujian verifikasi HRD, penetapan delegasi, dan checklist

Perbarui `leavetest.NewStore` agar menyertakan akun karyawan dengan role HRD (misal `e-siti` dengan nama 'Siti' dan `Role: domain.RoleHRD`). Tambahkan method mock pada `Store`: `VerifyHR(ctx context.Context, id, verifierID string, now time.Time, trace string) (domain.LeaveRequest, error)`, `AssignDelegate(ctx context.Context, id, delegateID string, trace string) (domain.LeaveRequest, error)`, dan `UpdateChecklist(ctx context.Context, id string, notified, delegated *bool, trace string) (domain.LeaveRequest, error)` yang memutakhirkan state di `s.Saved` dan mencatat event trace ke `s.Log`.

- Store leavetest menyediakan data karyawan dengan role HRD.
- Method VerifyHR dan AssignDelegate memperbarui data di leavetest.Store dan mencatat event dengan trace yang sesuai.
- Semua pengujian unit backend yang mengandalkan mock leavetest dapat mengompilasi dan mengeksekusi method baru.

```go
func (s *Store) VerifyHR(_ context.Context, id, verifierID string, now time.Time, trace string) (domain.LeaveRequest, error) {
	r, ok := s.Saved[id]
	if !ok { return domain.LeaveRequest{}, domain.ErrNotFound }
	r.HRVerifierID = &verifierID
	r.HRVerifiedAt = &now
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}

func (s *Store) AssignDelegate(_ context.Context, id, delegateID string, trace string) (domain.LeaveRequest, error) {
	r, ok := s.Saved[id]
	if !ok { return domain.LeaveRequest{}, domain.ErrNotFound }
	r.DelegateID = &delegateID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRulesAndDelegation

Tambah unit test domain untuk verifikasi HRD dan penunjukan pengganti tugas

Tambahkan unit test di `leave_request_test.go` untuk memverifikasi logika bisnis baru: (1) `VerifyHR` hanya berhasil bila dilakukan oleh aktor ber-role HRD (`ErrNotHRD` bila bukan HRD) dan status masih `SUBMITTED`; (2) `AssignDelegate` hanya bisa dilakukan oleh manajer dan menolak pemohon menjadi penggantinya sendiri (`ErrDelegateIsRequester` sesuai NOTE-LV-016); (3) `CanReview` atau prasyarat cuti panjang menolak persetujuan jika durasi > 5 hari belum memiliki HR verifier atau delegate.

- Aktor non-HRD yang mencoba VerifyHR menghasilkan ErrNotHRD.
- Penunjukan pemohon sebagai pengganti dirinya sendiri di AssignDelegate menghasilkan ErrDelegateIsRequester.
- Verifikasi berhasil menetapkan HRVerifierID dan HRVerifiedAt pada objek LeaveRequest.

```go
func TestVerifyHRRequiresHRDRole(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(7), "Liburan panjang", now)
	if err := req.VerifyHR(budi, now); !errors.Is(err, ErrNotHRD) {
		t.Fatalf("want ErrNotHRD, got %v", err)
	}
	siti := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	if err := req.VerifyHR(siti, now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HRVerifierID == nil || *req.HRVerifierID != siti.ID {
		t.Fatalf("hr verifier not set")
	}
}

func TestAssignDelegateCannotBeRequester(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(7), "Liburan panjang", now)
	if err := req.AssignDelegate(budi, rina.ID); !errors.Is(err, ErrDelegateIsRequester) {
		t.Fatalf("want ErrDelegateIsRequester, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestLongLeaveWorkflowPrerequisites

Tambah unit test service untuk alur cuti panjang dan validasi review

Tambahkan unit test di `service_test.go` untuk menguji: (1) `VerifyHR` memanggil store dengan trace `LV-015`; (2) `AssignDelegate` memanggil store dengan trace `LV-016`; (3) Pada cuti berdurasi > 5 hari, pemanggilan `Review` gagal dengan `domain.ErrRequirementNotMet` jika belum diverifikasi HR atau belum ditunjuk pengganti; (4) Setelah verifikasi HR dan penunjukan pengganti selesai, persetujuan cuti berhasil.

- Cuti > 5 hari tidak dapat di-approve sebelum HR verification dan delegate assignment lengkap.
- Pemanggilan VerifyHR dan AssignDelegate menghasilkan entri event log dengan trace domain.TraceVerifyHR (LV-015) dan domain.TraceAssignDelegate (LV-016).
- Setelah kedua prasyarat terpenuhi, Review dengan persetujuan berhasil dijalankan.

```go
func TestLongLeaveRequiresHRAndDelegateBeforeApproval(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Pulang kampung"}
	req, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil { t.Fatalf("submit failed: %v", err) }

	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrRequirementNotMet) {
		t.Fatalf("want ErrRequirementNotMet, got %v", err)
	}

	_, _ = svc.VerifyHR(context.Background(), "e-siti", req.ID)
	_, _ = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-dimas")
	approved, err := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusApproved {
		t.Fatalf("expected approval success: %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestVerifyHRAndAssignDelegateEndpoints

Tambah endpoint HTTP test untuk verifikasi HRD, assign delegate, dan checklist

Tambahkan test di `handler_test.go` untuk memanggil endpoint `POST /api/v1/leave-requests/{id}/verify-hr` oleh akun HRD, `POST /api/v1/leave-requests/{id}/assign-delegate` oleh manajer, dan verifikasi bahwa jika user tanpa role HRD memanggil verify-hr akan menerima 403 Forbidden. Pastikan juga jika delegate sama dengan pemohon akan mengembalikan 422 Unprocessable Entity.

- Pemanggilan POST verify-hr oleh aktor non-HRD merespons dengan status HTTP 403.
- Pemanggilan POST assign-delegate dengan ID pemohon sendiri merespons dengan status HTTP 422.
- Pemanggilan valid merespons HTTP 200 dan mengembalikan objek LeaveRequest yang terbarui.

```go
func TestVerifyHRAndAssignDelegateAPI(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longLeave := `{"start_date":"2026-11-10","end_date":"2026-11-18","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longLeave)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-delegate", "e-budi", `{"delegate_id":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for self-delegation, got %d", code)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · apiTest

Tambah unit test untuk fungsi API verifyHR, assignDelegate, dan updateChecklist

Perbarui `frontend/lib/api.test.ts` untuk menguji fungsi client API: `verifyHR`, `assignDelegate`, dan `updateChecklist`. Pastikan fungsi memanggil method POST/PATCH dengan path URL yang tepat, menyertakan header `X-Actor-Id`, dan payload JSON yang sesuai.

- verifyHR memanggil endpoint POST /api/v1/leave-requests/:id/verify-hr.
- assignDelegate mengirimkan body JSON { delegate_id }.
- updateChecklist mengirimkan PATCH /api/v1/leave-requests/:id/checklist.

```ts
describe("new leave workflow API", () => {
  it("calls verifyHR with actor header and POST method", async () => {
    const fetchMock = reply(200, { data: { id: "r1", hr_verifier_id: "e-siti" } });
    const res = await api.verifyHR("e-siti", "r1");
    expect(res.hr_verifier_id).toBe("e-siti");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/verify-hr");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-siti");
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx · LeaveHRPanelTest

Buat unit test untuk komponen LeaveHRPanel

Buat file test `frontend/features/leave/leave-hr-panel.test.tsx` untuk menguji komponen `LeaveHRPanel`. Pastikan komponen: (1) hanya merender permintaan cuti dengan durasi > 5 hari yang belum diverifikasi HR; (2) memicu `verifyHR` dan memanggil `onVerified` saat tombol verifikasi diklik; (3) menampilkan pesan jika tidak ada antrean verifikasi.

- LeaveHRPanel hanya menampilkan cuti SUBMITTED > 5 hari yang belum diverifikasi.
- Klik tombol Verifikasi memicu fungsi API verifyHR dengan actorId dan requestId yang benar.
- Callback onVerified dipanggil setelah verifikasi selesai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const reqs = [
  { id: "r1", employee_name: "Rina", days: 6, status: "SUBMITTED", hr_verifier_id: null },
  { id: "r2", employee_name: "Dimas", days: 3, status: "SUBMITTED", hr_verifier_id: null },
] as any;

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("filters only submitted requests > 5 days without verifier", () => {
    render(<LeaveHRPanel actorId="e-siti" requests={reqs} onVerified={vi.fn()} />);
    expect(screen.getByText(/Rina · 6 hari/)).toBeInTheDocument();
    expect(screen.queryByText(/Dimas · 3 hari/)).not.toBeInTheDocument();
  });

  it("verifies leave request when button is clicked", async () => {
    const spy = vi.spyOn(api, "verifyHR").mockResolvedValue({ id: "r1" } as any);
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-siti" requests={reqs} onVerified={onVerified} />);
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Pengajuan" }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r1");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelTest

Perbarui unit test LeaveReviewPanel untuk validasi prasyarat penunjukan pengganti

Perbarui `frontend/features/leave/leave-review-panel.test.tsx` untuk menguji bahwa pada pengajuan cuti > 5 hari: (1) Tombol persetujuan dinonaktifkan (disabled) jika `hr_verifier_id` atau `delegate_id` belum ada; (2) Dropdown delegasi merender daftar karyawan selain pemohon; (3) Pemilihan pengganti memicu pemanggilan `assignDelegate`.

- Tombol persetujuan cuti panjang berstatus disabled saat delegate_id atau hr_verifier_id kosong.
- Tombol persetujuan cuti panjang aktif saat kedua prasyarat telah terpenuhi.

```tsx
it("disables approve button for long leave if prerequisites not met", () => {
  const longReq = { ...base, days: 7, hr_verifier_id: null, delegate_id: null };
  render(<LeaveReviewPanel actorId="e-budi" requests={[longReq]} employees={[]} onDecided={vi.fn()} />);
  const approveBtn = screen.getByRole("button", { name: "Setujui" });
  expect(approveBtn).toBeDisabled();
});

it("enables approve button for long leave once verified and delegated", () => {
  const readyReq = { ...base, days: 7, hr_verifier_id: "e-siti", delegate_id: "e-dimas" };
  render(<LeaveReviewPanel actorId="e-budi" requests={[readyReq]} employees={[]} onDecided={vi.fn()} />);
  const approveBtn = screen.getByRole("button", { name: "Setujui" });
  expect(approveBtn).not.toBeDisabled();
});
```

## Risiko

- Kondisi gateway inklusif GW-LV-SINGKAT-SPLIT menggunakan ekspresi `rekan_terdampak` dan `pekerjaan_berjalan` yang sumber nilainya (apakah input saat pengajuan LV-001 atau evaluasi sistem) belum dispesifikasikan secara detail pada catatan BPMN.
- BPMN tidak mendefinisikan perubahan status eksplisit (state machine) untuk pengajuan selama masa antara (misal: 'PENDING_HR', 'PENDING_DELEGATE') sebelum mencapai 'LV-002: Tinjau permintaan cuti'.
- BPMN mendefinisikan gateway inklusif untuk LV-017 dan LV-018 berdasarkan kondisi rekan_terdampak dan pekerjaan_berjalan, namun diagram tidak mendefinisikan secara spesifik apakah penyelesaian kedua checklist ini memblokir review manajer atau bersifat opsional bagi karyawan.
- BPMN memiliki inclusive gateway untuk alur cuti singkat dengan kondisi rekan_terdampak dan pekerjaan_berjalan, namun diagram tidak mendefinisikan apakah checklist ini memblokir review atasan jika salah satunya bernilai false. Implementasi saat ini mengizinkan atasan melanjutkan review untuk cuti singkat.
- BPMN mendefinisikan gateway inklusif GW-LV-SINGKAT-SPLIT dengan kondisi rekan_terdampak dan pekerjaan_berjalan, namun kriteria kondisi kapan bernilai true tidak dispesifikasikan dalam diagram sehingga diimplementasikan sebagai checklist opsional oleh pemohon cuti.
- BPMN tidak menjelaskan apakah penolakan (Reject) oleh manajer pada cuti panjang memerlukan prasyarat verifikasi HRD dan penunjukan delegasi selesai terlebih dahulu, atau atasan dapat langsung menolak tanpa menunggu HRD.
