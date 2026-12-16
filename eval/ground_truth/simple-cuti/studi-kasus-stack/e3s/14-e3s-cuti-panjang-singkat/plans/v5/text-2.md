# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi skema untuk alur verifikasi cuti panjang dan koordinasi cuti singkat

Menambahkan peran 'hrd' ke dalam constraint check tabel employees sesuai LANE-LV-HR dan NOTE-LV-015. Menambahkan kolom relasi pengganti dan status/tahap baru pada tabel leave_requests: hr_reviewer_id (FK ke employees), substitute_id (FK ke employees), notified_team (boolean default false), handoff_notes (text default ''), serta memperbarui batasan status jika diperlukan untuk mendukung tahapan sebelum peninjauan atasan.

- Migrasi 000003_extended_leave_flow.up.sql dapat dijalankan dengan sukses pada database PostgreSQL
- Pengguna dengan role 'hrd' dapat dimasukkan ke tabel employees
- Kolom substitute_id, hr_reviewer_id, hr_verified_at, notified_team, dan handoff_notes tersedia pada tabel leave_requests
- Constraint check_substitute_not_applicant mencegah substitute_id sama dengan employee_id

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handoff_notes TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_applicant CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback untuk alur verifikasi cuti panjang dan cuti singkat

Mengembalikan perubahan skema tabel leave_requests dan employees ke kondisi sebelum migrasi 000003 dijalankan.

- File 000003_extended_leave_flow.down.sql dapat dieksekusi tanpa error untuk membatalkan migrasi 000003

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_applicant,
    DROP COLUMN IF EXISTS handoff_notes,
    DROP COLUMN IF EXISTS notified_team,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_reviewer_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui mapping query dan fungsi scan Store PostgreSQL dengan field baru

Menyesuaikan query select dan fungsi pembantu scan() di postgres/store.go agar memetakan kolom baru (substitute_id, hr_reviewer_id, hr_verified_at, notified_team, handoff_notes) ke struct domain.LeaveRequest.

- Fungsi scan() dapat membaca dan memetakan kolom substitute_id, hr_reviewer_id, hr_verified_at, notified_team, dan handoff_notes tanpa scan error
- Seluruh pemanggilan query leave_requests menyertakan kolom baru sesuai urutan scan

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(
		&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.SubstituteID, &r.HRReviewerID, &r.HRVerifiedAt, &r.NotifiedTeam, &r.HandoffNotes,
	)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan konstanta proses untuk mendukung verifikasi HRD, pengganti, dan notifikasi tim

Tambahkan konstanta RoleHRD ('hrd'), konstanta trace baru (TraceHRVerify = 'LV-015', TraceSubstitute = 'LV-016', TraceNotify = 'LV-017', TraceHandoff = 'LV-018'), error baru (ErrSameSubstitute, ErrHRRoleRequired, ErrInvalidState), serta tambahkan field pada struct LeaveRequest: SubstituteID (*string), HRReviewerID (*string), HRVerifiedAt (*time.Time), NotifiedTeam (bool), HandoffNotes (string). Tambahkan juga metode domain untuk memvalidasi penunjukan pengganti tugas (LV-016, tidak boleh diri sendiri sesuai NOTE-LV-016), verifikasi HRD (LV-015), notifikasi rekan satu tim (LV-017), dan catatan titip pekerjaan (LV-018).

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace BPMN LV-015, LV-016, LV-017, LV-018 terdefinisi
- Field SubstituteID, HRReviewerID, HRVerifiedAt, NotifiedTeam, dan HandoffNotes tersedia pada domain.LeaveRequest

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit     = "LV-01"
	TraceHRVerify   = "LV-015"
	TraceSubstitute = "LV-016"
	TraceNotify     = "LV-017"
	TraceHandoff    = "LV-018"
	TraceApprove    = "LV-003"
	TraceReject     = "LV-004"
)

var (
	ErrSameSubstitute = errors.New("pengganti tidak boleh diri sendiri")
	ErrHRRequired     = errors.New("hanya HRD yang dapat memverifikasi")
)

type LeaveRequest struct {
	ID           string     `json:"id"`
	EmployeeID   string     `json:"employee_id"`
	EmployeeName string     `json:"employee_name"`
	StartDate    time.Time  `json:"start_date"`
	EndDate      time.Time  `json:"end_date"`
	Days         int        `json:"days"`
	Reason       string     `json:"reason"`
	Status       Status     `json:"status"`
	ReviewerID   *string    `json:"reviewer_id,omitempty"`
	ReviewNote   *string    `json:"review_note,omitempty"`
	CreatedAt    time.Time  `json:"created_at"`
	DecidedAt    *time.Time `json:"decided_at,omitempty"`
	SubstituteID *string    `json:"substitute_id,omitempty"`
	HRReviewerID *string    `json:"hr_reviewer_id,omitempty"`
	HRVerifiedAt *time.Time `json:"hr_verified_at,omitempty"`
	NotifiedTeam bool       `json:"notified_team"`
	HandoffNotes string     `json:"handoff_notes"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan metode use case untuk alur cuti panjang (HRD & Pengganti) dan cuti singkat (Notifikasi & Serah Terima)

Tambahkan metode HRVerify (LV-015, hanya boleh dieksekusi oleh pengguna dengan RoleHRD), AssignSubstitute (LV-016, memvalidasi bahwa substitute_id bukan pemohon itu sendiri), NotifyTeam (LV-017, menandai notified_team = true), dan RecordHandoff (LV-018, mencatat handoff_notes). Setiap use case memanggil Store untuk memperbarui record dan menulis entri riwayat pada leave_events dengan trace ID masing-masing.

- HRVerify menolak pengguna jika actor.Role bukan RoleHRD
- AssignSubstitute menolak jika substitute_id sama dengan employee_id pemohon
- NotifyTeam dan RecordHandoff memperbarui state dan menulis event trace yang sesuai

```go
func (s Service) HRVerify(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.VerifyHR(ctx, requestID, actor.ID, s.Now(), domain.TraceHRVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	req, err := s.Store.Find(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID == substituteID { return domain.ErrSameSubstitute }
	return s.Store.SetSubstitute(ctx, requestID, substituteID, domain.TraceSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	return s.Store.SetNotifiedTeam(ctx, requestID, true, domain.TraceNotify)
}

func (s Service) RecordHandoff(ctx context.Context, actorID, requestID, notes string) error {
	return s.Store.SetHandoffNotes(ctx, requestID, notes, domain.TraceHandoff)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan catatan pendelegasian

Tambahkan endpoint baru di mux: POST /api/v1/leave-requests/{id}/hr-verify, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handoff. Implementasikan fungsi handler masing-masing dengan membaca actor dari header X-Actor-Id, mendecode payload json jika ada, meneruskan ke application.Service, dan memetakan error domain baru di daftar failure.

- Endpoint POST /api/v1/leave-requests/{id}/hr-verify merespons 200 OK jika berhasil
- Endpoint POST /api/v1/leave-requests/{id}/substitute menolak bila substitute_id sama dengan pemohon
- Semua error domain baru terpetakan ke status HTTP dan problem code yang sesuai

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/hr-verify", h.hrVerify) // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam) // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handoff", h.handoff) // LV-018
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}

func (h Handler) hrVerify(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := h.Service.HRVerify(r.Context(), actor(r), id); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe TypeScript LeaveRequest dan tambahkan fungsi pemanggil API untuk alur baru

Perbarui antarmuka LeaveRequest di frontend/lib/api.ts untuk menyertakan substitute_id, hr_reviewer_id, hr_verified_at, notified_team, dan handoff_notes. Tambahkan fungsi API klien: verifyLeaveByHR(id), assignLeaveSubstitute(id, substituteId), notifyTeamLeave(id), dan recordLeaveHandoff(id, notes).

- Interface LeaveRequest memiliki properti substitute_id, hr_reviewer_id, hr_verified_at, notified_team, dan handoff_notes
- Fungsi verifyLeaveByHR, assignLeaveSubstitute, notifyTeamLeave, dan recordLeaveHandoff tersedia dan mengirimkan header X-Actor-Id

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
  substitute_id?: string | null;
  hr_reviewer_id?: string | null;
  hr_verified_at?: string | null;
  notified_team: boolean;
  handoff_notes: string;
}

export const verifyLeaveByHR = (id: string, actorId: string) =>
  client.post(`/api/v1/leave-requests/${id}/hr-verify`, {}, { headers: { 'X-Actor-Id': actorId } });

export const assignLeaveSubstitute = (id: string, substituteId: string, actorId: string) =>
  client.post(`/api/v1/leave-requests/${id}/substitute`, { substitute_id: substituteId }, { headers: { 'X-Actor-Id': actorId } });
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__actions

Tambahkan gaya CSS untuk form tindakan cuti panjang dan cuti singkat

Menambahkan kelas CSS utilitas pada `frontend/features/leave/leave.css` untuk menangani formulir tindakan inline pada item peninjauan maupun item alur cuti baru: elemen grup input/tombol (`.leave-action-group`), badge informasi status verifikasi/pengganti (`.leave-pill`), serta status styling untuk alur koordinasi tim dan verifikasi HRD.

- Kelas `.leave-action-group`, `.leave-pill`, dan `.leave-pill--done` tersedia di `leave.css`.
- Komponen UI dapat menggunakannya tanpa error styling atau pergeseran layout yang rusak.

```css
.leave-action-group {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.leave-pill {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--color-page);
  color: var(--color-ink-muted);
  border: 1px solid var(--color-line);
}

.leave-pill--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
  border-color: var(--color-approved);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review agar mendukung penunjukan pengganti tugas oleh atasan

Memperbarui `ReviewItem` dan `LeaveReviewPanel` di `frontend/features/leave/leave-review-panel.tsx`. Jika pengajuan memiliki durasi lebih dari 5 hari (`request.days > 5`), atasan diwajibkan atau difasilitasi untuk menunjuk pengganti tugas (`substitute_id`) sebelum atau saat persetujuan sesuai BPMN LV-016 dan NOTE-LV-016 (pengganti tidak boleh diri sendiri/pemohon). Menggunakan daftar karyawan yang tersedia untuk memilih pengganti dan memanggil `assignLeaveSubstitute` dari API.

- Pada permintaan cuti > 5 hari, formulir penunjukan pengganti tugas ditampilkan.
- Pilihan pengganti tugas mengecualikan pemohon cuti itu sendiri.
- Pemanggilan `assignLeaveSubstitute` berhasil memperbarui pengganti tugas.

```tsx
import { type Employee, type LeaveRequest, approveLeaveRequest, rejectLeaveRequest, assignLeaveSubstitute } from "@/lib/api";

// Menambahkan prop employees ke ReviewItem & LeaveReviewPanel
// Pada ReviewItem, jika request.days > 5 && !request.substitute_id:
const validSubstitutes = employees.filter((e) => e.id !== request.employee_id);
const [substituteId, setSubstituteId] = useState(request.substitute_id || "");

async function handleAssignSubstitute() {
  if (!substituteId) return;
  await assignLeaveSubstitute(request.id, substituteId, actorId);
  onDecided();
}
```

## S10 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti untuk HRD (LV-015)

Membuat komponen antarmuka `LeaveHRPanel` untuk lane HRD (LANE-LV-HR, LV-015, NOTE-LV-015). Menampilkan daftar permohonan cuti lebih dari 5 hari (`request.days > 5`) yang statusnya masih diajukan dan belum diverifikasi HR (`!request.hr_verified_at`). Pengguna HRD dapat menekan tombol 'Verifikasi HRD' yang memanggil `verifyLeaveByHR(request.id, actorId)` lalu menyegarkan data.

- Komponen `LeaveHRPanel` menampilkan daftar cuti > 5 hari yang belum diverifikasi HR.
- Mengklik 'Verifikasi HRD' mengeksekusi `verifyLeaveByHR` dan memanggil `onVerified`.
- Komponen menangani state loading/disabled saat verifikasi sedang berlangsung.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyLeaveByHR } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const waiting = requests.filter((r) => r.days > 5 && !r.hr_verified_at && r.status === "SUBMITTED");
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setBusyId(id);
    try {
      await verifyLeaveByHR(id, actorId);
      onVerified();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi Cuti Panjang (HRD)</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan cuti yang memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employee_name} · {r.days} hari</p>
              <p className="leave-muted">{formatRange(r.start_date, r.end_date)}</p>
              <p>{r.reason}</p>
              <button type="button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)} className="leave-button">
                {busyId === r.id ? "Memverifikasi..." : "Verifikasi HRD"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] CREATE frontend/features/leave/leave-coordination-panel.tsx · LeaveCoordinationPanel

Buat komponen panel koordinasi cuti singkat untuk pemohon (LV-017, LV-018)

Membuat komponen antarmuka `LeaveCoordinationPanel` untuk pemohon (LANE-LV-EMPLOYEE). Untuk pengajuan dengan durasi <= 5 hari yang berstatus SUBMITTED, karyawan dapat: (1) Mengabari rekan satu tim (LV-017) melalui tombol aksi yang memicu `notifyTeamLeave`, dan (2) Menitipkan pekerjaan ke rekan (LV-018) dengan mengisi catatan pendelegasian yang memicu `recordLeaveHandoff`.

- Panel tampil untuk pemohon yang memiliki pengajuan cuti <= 5 hari berstatus SUBMITTED.
- Tombol 'Kabari Rekan Satu Tim' mengirimkan request notifikasi tim (LV-017).
- Form titip pekerjaan menyimpan catatan serah terima (LV-018).

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, notifyTeamLeave, recordLeaveHandoff } from "@/lib/api";

export function LeaveCoordinationPanel({ actorId, requests, onUpdated }: { actorId: string; requests: LeaveRequest[]; onUpdated: () => void }) {
  const pending = requests.filter((r) => r.employee_id === actorId && r.days <= 5 && r.status === "SUBMITTED");
  const [notes, setNotes] = useState<Record<string, string>>({});

  if (pending.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="coord-title">
      <h2 id="coord-title">Koordinasi Cuti Singkat</h2>
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item">
            <p className="leave-review__who">{r.days} hari ({r.reason})</p>
            <div className="leave-action-group">
              <button type="button" disabled={r.notified_team} onClick={async () => { await notifyTeamLeave(r.id, actorId); onUpdated(); }}>
                {r.notified_team ? "Rekan Sudah Dikabari ✓" : "Kabari Rekan Satu Tim"}
              </button>
            </div>
            <div className="leave-action-group">
              <input placeholder="Titipkan pekerjaan ke rekan..." defaultValue={r.handoff_notes} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
              <button type="button" onClick={async () => { await recordLeaveHandoff(r.id, notes[r.id] ?? r.handoff_notes, actorId); onUpdated(); }}>
                Simpan Pendelegasian
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan koordinasi tim

Memperbarui `LeaveWorkspace` di `frontend/features/leave/leave-workspace.tsx`: (1) Mendeteksi apakah aktor memiliki peran `hrd` selain `manager` dan `employee`; (2) Menampilkan label 'HRD' pada dropdown pemilih pengguna; (3) Me-render `LeaveHRPanel` jika aktor adalah HRD; (4) Me-render `LeaveCoordinationPanel` dan `LeaveRequestForm` jika aktor adalah karyawan; (5) Meneruskan daftar `employees` ke `LeaveReviewPanel` untuk keperluan penunjukan pengganti tugas oleh atasan.

- Dropdown 'Masuk sebagai' memuat pilihan karyawan dengan peran HRD.
- Saat berpindah ke akun HRD, tampilan menampilkan `LeaveHRPanel` dan daftar semua permintaan.
- Saat berpindah ke akun Atasan, `LeaveReviewPanel` menerima daftar `employees`.
- Saat akun Karyawan aktif, form pengajuan dan panel koordinasi cuti singkat ditampilkan berdampingan.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { LeaveCoordinationPanel } from "./leave-coordination-panel";

// Di dalam LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

// Pada dropdown aktor:
<option key={e.id} value={e.id}>
  {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
</option>

// Pada bagian render grid:
<div className="leave-grid">
  {isHRD ? (
    <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />
  ) : isManager ? (
    <LeaveReviewPanel actorId={actor.id} requests={requests} employees={employees} onDecided={reload} />
  ) : (
    <>
      <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
      <LeaveCoordinationPanel actorId={actor.id} requests={requests} onUpdated={reload} />
    </>
  )}
  <LeaveList title={isHRD || isManager ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={isHRD || isManager} />
</div>
```

## S13 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel LeaveList untuk menampilkan kolom informasi pengganti dan verifikasi HRD

Menambahkan visualisasi informasi pengganti tugas (`substitute_id`), catatan pendelegasian (`handoff_notes`), dan indikator verifikasi HRD (`hr_verified_at`) pada tabel `LeaveList`. Pengajuan yang memiliki pengganti atau catatan handoff menampilkannya di dalam kolom atau badge khusus.

- Pengajuan cuti > 5 hari menampilkan badge status verifikasi HRD.
- Catatan handoff pekerjaan ditampilkan jika ada.
- Tabel tetap rapi pada lebar layar standar.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
  {r.days > 5 && (
    <span className={`leave-pill ${r.hr_verified_at ? "leave-pill--done" : ""}`}>
      {r.hr_verified_at ? "HRD ✓" : "Menunggu HRD"}
    </span>
  )}
</td>
<td className="leave-muted">
  {r.review_note || "—"}
  {r.handoff_notes && <div><small>Titip: {r.handoff_notes}</small></div>}
</td>
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung verifikasi HR, penunjukan pengganti, notifikasi, dan catatan handoff

Perbarui NewStore() untuk memasukkan karyawan dengan peran HRD (misalnya 'e-sari' dengan nama 'Sari' dan peran RoleHRD). Tambahkan implementasi metode Find, VerifyHR, SetSubstitute, SetNotifiedTeam, dan SetHandoffNotes pada struct Store di leavetest agar mock store dapat digunakan pada pengujian unit service dan handler yang memanggil operasi alur cuti baru.

- Metode Find, VerifyHR, SetSubstitute, SetNotifiedTeam, dan SetHandoffNotes dapat dipanggil pada leavetest.Store tanpa error.
- Event tercatat pada s.Log dengan trace ID yang sesuai ketika fungsi mutasi dipanggil.
- Daftar People di NewStore memuat user dengan RoleHRD.

```go
func (s *Store) VerifyHR(_ context.Context, id, reviewerID string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRReviewerID = &reviewerID
	r.HRVerifiedAt = &at
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) SetSubstitute(_ context.Context, id, subID, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.SubstituteID = &subID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) SetNotifiedTeam(_ context.Context, id string, notified bool, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.NotifiedTeam = notified
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) SetHandoffNotes(_ context.Context, id, notes, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HandoffNotes = notes
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) Find(ctx context.Context, id string) (domain.LeaveRequest, error) { return s.Request(ctx, id) }
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestExtendedLeaveFlow

Tambah unit test untuk use case verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan handoff

Tambahkan skenario pengujian pada backend/internal/leave/application/service_test.go:
1. HRVerify berhasil jika aktor adalah HRD (LV-015), dan menolak jika aktor bukan HRD (menghasilkan domain.ErrForbidden).
2. AssignSubstitute berhasil menunjuk karyawan lain (LV-016), dan menolak jika penunjukannya adalah pemohon itu sendiri (menghasilkan domain.ErrSameSubstitute sesuai NOTE-LV-016).
3. NotifyTeam berhasil mencatat trace LV-017 dan mengubah flag NotifiedTeam.
4. RecordHandoff berhasil mencatat trace LV-018 dan menyimpan catatan serah terima pekerjaan.

- TestExtendedLeaveFlow lulus pengujian `go test ./internal/leave/application/...`.
- HRVerify menolak pemanggil yang bukan HRD dengan error ErrForbidden.
- AssignSubstitute menolak ID pengganti yang sama dengan pemohon pengajuan cuti.

```go
func TestExtendedLeaveFlow(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hr"] = domain.Employee{ID: "e-hr", Name: "HR Admin", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Libur panjang"})

	if err := svc.HRVerify(context.Background(), "e-rina", req.ID); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HR, got %v", err)
	}
	if err := svc.HRVerify(context.Background(), "e-hr", req.ID); err != nil {
		t.Fatalf("HRVerify: %v", err)
	}
	if err := svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-rina"); !errors.Is(err, domain.ErrSameSubstitute) {
		t.Fatalf("want ErrSameSubstitute, got %v", err)
	}
	if err := svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-dimas"); err != nil {
		t.Fatalf("AssignSubstitute: %v", err)
	}
	if err := svc.NotifyTeam(context.Background(), "e-rina", req.ID); err != nil {
		t.Fatalf("NotifyTeam: %v", err)
	}
	if err := svc.RecordHandoff(context.Background(), "e-rina", req.ID, "Tugas modul A diserahkan"); err != nil {
		t.Fatalf("RecordHandoff: %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveEndpoints

Tambah integration test endpoint HTTP alur cuti baru

Tambahkan pengujian endpoint HTTP di handler_test.go untuk POST /api/v1/leave-requests/{id}/hr-verify, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handoff. Verifikasi bahwa header X-Actor-Id diperiksa dengan benar dan mengembalikan status code 200 OK saat berhasil.

- Keempat endpoint mengembalikan response 200 OK dengan payload {"ok": true}.
- Pengujian `go test ./internal/leave/adapter/http/...` berhasil tanpa kegagalan.

```go
func TestExtendedLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hr"] = domain.Employee{ID: "e-hr", Name: "Sari", Role: domain.RoleHRD}
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/hr-verify", "e-hr", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hr-verify want 200, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute want 200, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("notify-team want 200, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handoff", "e-rina", `{"notes":"Delegasi tugas"}`)
	if code != http.StatusOK {
		t.Fatalf("handoff want 200, got %d", code)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat unit test untuk komponen LeaveHRPanel

Buat berkas pengujian frontend baru `frontend/features/leave/leave-hr-panel.test.tsx` untuk memvalidasi komponen `LeaveHRPanel`:
1. Menampilkan permohonan cuti > 5 hari yang berstatus SUBMITTED dan belum diverifikasi HR (`!r.hr_verified_at`).
2. Tidak menampilkan permohonan yang berdurasi <= 5 hari atau sudah diverifikasi HR.
3. Memanggil fungsi `verifyLeaveByHR` dengan parameter ID cuti dan ID aktor saat tombol 'Verifikasi HRD' ditekan.

- LeaveHRPanel hanya menampilkan item cuti dengan days > 5 dan hr_verified_at kosong.
- Klik tombol Verifikasi HRD memanggil verifyLeaveByHR dengan argumen r1 dan e-hr.
- Callback onVerified dipanggil setelah aksi verifikasi sukses.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const reqLong: api.LeaveRequest = {
  id: "r1", employee_id: "e-rina", employee_name: "Rina",
  start_date: "2026-11-17T00:00:00Z", end_date: "2026-11-25T00:00:00Z",
  days: 9, reason: "Liburan", status: "SUBMITTED",
  notified_team: false, handoff_notes: ""
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("renders unverified requests > 5 days and verifies on click", async () => {
    const verifyMock = vi.spyOn(api, "verifyLeaveByHR").mockResolvedValue({} as any);
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-hr" requests={[reqLong]} onVerified={onVerified} />);

    expect(screen.getByText(/Rina · 9 hari/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi HRD" }));
    expect(verifyMock).toHaveBeenCalledWith("r1", "e-hr");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-coordination-panel.test.tsx

Buat unit test untuk komponen LeaveCoordinationPanel

Buat berkas pengujian frontend baru `frontend/features/leave/leave-coordination-panel.test.tsx` untuk memvalidasi komponen `LeaveCoordinationPanel`:
1. Menampilkan daftar pengajuan cuti milik pengguna yang sedang aktif (actorId) dengan durasi <= 5 hari dan berstatus SUBMITTED.
2. Tombol 'Kabari Rekan Satu Tim' memanggil `notifyTeamLeave` (LV-017).
3. Form input catatan titip tugas dan tombol 'Simpan Pendelegasian' memanggil `recordLeaveHandoff` (LV-018).

- Tombol Kabari Rekan Satu Tim memanggil notifyTeamLeave dengan request ID dan actorId yang tepat.
- Menyimpan catatan pendelegasian memanggil recordLeaveHandoff dengan input teks yang diketikkan.
- onUpdated dipanggil setelah aksi-aksi tersebut dijalankan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveCoordinationPanel } from "./leave-coordination-panel";

const reqShort: api.LeaveRequest = {
  id: "r2", employee_id: "e-rina", employee_name: "Rina",
  start_date: "2026-11-17T00:00:00Z", end_date: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara keluarga", status: "SUBMITTED",
  notified_team: false, handoff_notes: ""
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveCoordinationPanel", () => {
  it("triggers notifyTeamLeave and recordLeaveHandoff", async () => {
    const notifyMock = vi.spyOn(api, "notifyTeamLeave").mockResolvedValue({} as any);
    const handoffMock = vi.spyOn(api, "recordLeaveHandoff").mockResolvedValue({} as any);
    const onUpdated = vi.fn();
    render(<LeaveCoordinationPanel actorId="e-rina" requests={[reqShort]} onUpdated={onUpdated} />);

    await userEvent.click(screen.getByRole("button", { name: "Kabari Rekan Satu Tim" }));
    expect(notifyMock).toHaveBeenCalledWith("r2", "e-rina");

    await userEvent.type(screen.getByPlaceholderText("Titipkan pekerjaan ke rekan..."), "Kirim invoice");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Pendelegasian" }));
    expect(handoffMock).toHaveBeenCalledWith("r2", "Kirim invoice", "e-rina");
  });
});
```

## Risiko

- BPMN tidak mendefinisikan secara eksplisit status transisi pengajuan cuti selama tahap verifikasi HRD / penunjukan pengganti tugas atau kabari tim sebelum mencapai persetujuan atasan (LV-002).
- Kriteria kondisi aliran GW-LV-SINGKAT-SPLIT ('rekan_terdampak' dan 'pekerjaan_berjalan') tidak dijelaskan detail apakah berupa input form dari pemohon atau evaluasi otomatis.
- Kapan batas gateway percabangan inklusif (GW-LV-SINGKAT-SPLIT: rekan_terdampak dan pekerjaan_berjalan) dievaluasi belum memiliki spesifikasi form input pada BPMN apakah ditentukan oleh sistem atau diisi oleh karyawan saat pengajuan awal.
- Kondisi pemisahan gateway GW-LV-SINGKAT-SPLIT memiliki ekspresi formal 'rekan_terdampak' dan 'pekerjaan_berjalan' yang belum didefinisikan apakah diinput oleh pengguna saat pengajuan cuti awal atau ditentukan secara opsional saat koordinasi tim.
- BPMN tidak membatasi urutan eksekusi cabang paralel verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016), sehingga antarmuka harus mengizinkan salah satu diselesaikan terlebih dahulu.
- BPMN memiliki inclusive gateway (GW-LV-SINGKAT-SPLIT) dengan kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan', namun BPMN tidak menspesifikasikan bagaimana sistem menentukan apakah kondisi tersebut bernilai true secara otomatis atau melalui input form pengajuan cuti awal.
