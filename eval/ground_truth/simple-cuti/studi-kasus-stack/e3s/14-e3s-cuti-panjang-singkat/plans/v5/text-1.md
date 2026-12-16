# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi database untuk alur baru cuti, role HRD, dan kolom pendukung

Menambahkan peran 'hrd' pada batasan CHECK tabel `employees`, menambahkan kolom-kolom baru pada `leave_requests` untuk menampung data dari percabangan lama cuti (apakah rekan terdampak, pekerjaan berjalan, verifikasi HRD beserta catatan dan verifikatornya, penunjukan pengganti tugas, pemberitahuan rekan, dan serah terima pekerjaan), serta memperluas nilai status yang diizinkan untuk mencakup status perantara sebelum persetujuan atasan.

- Migrasi 000003_extended_leave_flow.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' valid untuk disimpan ke dalam tabel employees.
- CHECK constraint check_substitute_not_requester menolak substitute_id yang bernilai sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN work_handed_over BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_PREPARATION', 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'));
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback untuk perubahan alur cuti

Menyediakan skrip rollback untuk menghapus kolom-kolom baru pada `leave_requests`, mengembalikan CHECK constraint status ke nilai awal ('SUBMITTED', 'APPROVED', 'REJECTED'), dan mengembalikan CHECK constraint role `employees` ke ('employee', 'manager').

- Migrasi 000003_extended_leave_flow.down.sql berhasil mengeksekusi rollback dan mengembalikan skema tabel employees dan leave_requests ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_requester;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS rekan_terdampak,
    DROP COLUMN IF EXISTS pekerjaan_berjalan,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_notified,
    DROP COLUMN IF EXISTS work_handed_over;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui pemindaian row dan penyimpanan data leave request dengan kolom baru

Perbarui query SELECT, INSERT pada fungsi Create/Update dan fungsi pembantu scan() agar membaca dan menulis kolom-kolom baru: rekan_terdampak, pekerjaan_berjalan, hrd_verifier_id, hrd_verified_at, substitute_id, team_notified, dan work_handed_over.

- Pemanggilan query SELECT leave_requests berhasil memetakan semua field baru ke struct domain.LeaveRequest tanpa pgx Scan error.

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(
		&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.RekanTerdampak, &r.PekerjaanBerjalan, &r.HRDVerifierID, &r.HRDVerifiedAt,
		&r.SubstituteID, &r.TeamNotified, &r.WorkHandedOver,
	)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain, status, peran, dan aturan validasi untuk alur verifikasi cuti

Tambahkan konstanta RoleHRD ('hrd'), status-status baru ('PENDING_PREPARATION', 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'PENDING_REVIEW'), dan trace ID untuk LV-015, LV-016, LV-017, LV-018. Perluas struct LeaveRequest dengan kolom rekan_terdampak, pekerjaan_berjalan, hrd_verifier_id, hrd_verified_at, substitute_id, team_notified, dan work_handed_over. Sesuaikan NewRequest untuk menerima rekanTerdampak dan pekerjaanBerjalan, serta menentukan status awal: jika lama cuti > 5 hari maka status awal PENDING_HRD (atau menunggu HR & penunjukan pengganti); jika cuti <= 5 hari dan membutuhkan pemberitahuan/serah terima maka PENDING_PREPARATION, jika tidak ada kondisi yang terpenuhi maka langsung PENDING_REVIEW. Tambahkan method domain untuk verifikasi HRD (VerifyHRD), penunjukan pengganti (AssignSubstitute), pemberitahuan tim (NotifyTeam), dan serah terima (HandoverWork), serta batasan LV-016 bahwa substitute_id tidak boleh sama dengan employee_id dan verifikasi LV-015 wajib dilakukan oleh RoleHRD.

- Status dan peran baru sesuai dengan migrasi SQL.
- LV-016 menolak jika substitute_id == employee_id dengan error yang sesuai.
- LV-015 menolak jika aktor bukan RoleHRD.
- NewRequest mengatur status awal yang tepat berdasarkan lama cuti (> 5 hari) dan flag rekan_terdampak/pekerjaan_berjalan.

```go
const (
	RoleHRD Role = "hrd"

	StatusPendingPreparation Status = "PENDING_PREPARATION"
	StatusPendingHRD         Status = "PENDING_HRD"
	StatusPendingSubstitute   Status = "PENDING_SUBSTITUTE"
	StatusPendingReview      Status = "PENDING_REVIEW"

	TraceHRDVerify     = "LV-015"
	TraceAssignSub     = "LV-016"
	TraceNotifyTeam    = "LV-017"
	TraceHandoverWork  = "LV-018"
)

func (r *LeaveRequest) VerifyHRD(actor Employee, now time.Time) error {
	if actor.Role != RoleHRD { return ErrForbidden }
	if r.HRDVerifiedAt != nil { return ErrAlreadyVerified }
	r.HRDVerifierID = &actor.ID
	r.HRDVerifiedAt = &now
	if r.SubstituteID != nil { r.Status = StatusPendingReview }
	return nil
}

func (r *LeaveRequest) AssignSubstitute(actor Employee, subID string) error {
	if subID == r.EmployeeID { return ErrSubstituteIsRequester }
	r.SubstituteID = &subID
	if r.HRDVerifiedAt != nil { r.Status = StatusPendingReview }
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase method untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan serah terima tugas

Perbarui SubmitInput untuk menyertakan RekanTerdampak dan PekerjaanBerjalan (boolean). Tambahkan method baru pada Service: VerifyHRD(ctx, actorID, requestID), AssignSubstitute(ctx, actorID, requestID, substituteID), NotifyTeam(ctx, actorID, requestID), dan HandoverWork(ctx, actorID, requestID). Masing-masing memuat aktor dan leave request terkait, menjalankan validasi domain method, dan menyimpan perubahan ke Store bersama trace ID masing-masing (LV-015, LV-016, LV-017, LV-018).

- Submit menyimpan nilai rekan_terdampak dan pekerjaan_berjalan.
- VerifyHRD hanya berhasil jika dipanggil oleh karyawan dengan role 'hrd'.
- AssignSubstitute menolak jika subID sama dengan pemohon cuti.
- Setiap mutasi mencatat trace event yang bersesuaian ke audit/event store.

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekan_terdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaan_berjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Get(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.VerifyHRD(actor, s.Now()); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Update(ctx, req, domain.TraceHRDVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Get(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.AssignSubstitute(actor, subID); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Update(ctx, req, domain.TraceAssignSub)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, pemberitahuan rekan, dan serah terima pekerjaan

Tambahkan route handler baru pada func Register(mux *http.ServeMux):
- POST /api/v1/leave-requests/{id}/verify-hrd (LV-015)
- POST /api/v1/leave-requests/{id}/assign-substitute (LV-016)
- POST /api/v1/leave-requests/{id}/notify-team (LV-017)
- POST /api/v1/leave-requests/{id}/handover-work (LV-018)
Implementasikan handler terkait dengan mengekstrak actorID melalui actor(r), request ID dari path, payload bila diperlukan (misal substitute_id untuk LV-016), serta tangani pemetaan domain error baru ke respons HTTP problem yang sesuai.

- Endpoint POST baru terdaftar dan dapat diakses dengan header X-Actor-Id.
- Error validasi atau otorisasi menghasilkan HTTP status code yang sesuai (400 Bad Request / 403 Forbidden).
- Respons sukses mengembalikan data leave request yang sudah diperbarui.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSub) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)       // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover-work", h.handoverWork)   // LV-018
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignSub(w http.ResponseWriter, r *http.Request) {
	var in struct { SubstituteID string `json:"substitute_id"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui klien API TypeScript dengan field dan pemanggilan endpoint baru

Perbarui tipe data `LeaveRequest` pada `frontend/lib/api.ts` agar menyertakan rekan_terdampak, pekerjaan_berjalan, hrd_verifier_id, hrd_verified_at, substitute_id, team_notified, work_handed_over, dan status baru. Tambahkan fungsi API helper untuk memanggil endpoint verifikasi HRD (`verifyHRD`), penunjukan pengganti (`assignSubstitute`), notifikasi tim (`notifyTeam`), dan serah terima pekerjaan (`handoverWork`).

- Tipe `LeaveRequest` mencakup semua field baru sesuai migrasi.
- Fungsi client API mengirimkan HTTP request dengan method POST dan header X-Actor-Id yang benar.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'PENDING_PREPARATION' | 'PENDING_HRD' | 'PENDING_SUBSTITUTE' | 'PENDING_REVIEW' | 'APPROVED' | 'REJECTED';
  rekan_terdampak: boolean;
  pekerjaan_berjalan: boolean;
  hrd_verifier_id?: string | null;
  hrd_verified_at?: string | null;
  substitute_id?: string | null;
  team_notified: boolean;
  work_handed_over: boolean;
}

export async function verifyHRD(id: string, actorId: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/verify-hrd`, { method: 'POST', headers: { 'X-Actor-Id': actorId } });
}

export async function assignSubstitute(id: string, substituteId: string, actorId: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/assign-substitute`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status cuti untuk status-status baru

Perbarui objek STATUS_LABEL di frontend/features/leave/status.ts agar memetakan status-status alur cuti baru: PENDING_PREPARATION ('Persiapan'), PENDING_HRD ('Verifikasi HRD'), PENDING_SUBSTITUTE ('Penunjukan Pengganti'), dan PENDING_REVIEW ('Menunggu Persetujuan Atasan').

- Objek STATUS_LABEL mencakup kunci 'PENDING_PREPARATION', 'PENDING_HRD', 'PENDING_SUBSTITUTE', dan 'PENDING_REVIEW'.
- Tidak ada error type mismatch saat me-render status baru pada tabel permintaan cuti.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_PREPARATION: "Persiapan",
  PENDING_HRD: "Verifikasi HRD",
  PENDING_SUBSTITUTE: "Penunjukan Pengganti",
  PENDING_REVIEW: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk varian status baru dan form input tambahan

Tambahkan selector class CSS pada frontend/features/leave/leave.css untuk status badge baru (.leave-status--pending_preparation, .leave-status--pending_hrd, .leave-status--pending_substitute, .leave-status--pending_review) serta penataan gaya checkbox / opsi pada form cuti dan aksi tugas HR/karyawan.

- Badge untuk status PENDING_HRD, PENDING_SUBSTITUTE, PENDING_PREPARATION, dan PENDING_REVIEW memiliki gaya warna yang sesuai dengan tema pending.
- Komponen checkbox pengajuan cuti tertata rapi.

```css
.leave-status--pending_preparation,
.leave-status--pending_hrd,
.leave-status--pending_substitute,
.leave-status--pending_review {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-form__checkboxes {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
}

.leave-action-group {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan opsi kondisi cuti singkat pada form pengajuan cuti

Perbarui LeaveRequestForm untuk menyertakan dua checkbox saat lama cuti <= 5 hari (atau relevan): 'Rekan satu tim terdampak' (rekan_terdampak) dan 'Ada pekerjaan berjalan yang perlu dititipkan' (pekerjaan_berjalan). Kirimkan nilai ini ke pemanggilan submitLeaveRequest.

- Form menampilkan input checkbox untuk 'Rekan terdampak' dan 'Pekerjaan berjalan'.
- Data 'rekan_terdampak' dan 'pekerjaan_berjalan' dikirimkan ke fungsi submitLeaveRequest saat form disubmit.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [rekanTerdampak, setRekanTerdampak] = useState(false);
  const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        rekan_terdampak: rekanTerdampak,
        pekerjaan_berjalan: pekerjaanBerjalan,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setRekanTerdampak(false);
      setPekerjaanBerjalan(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // Di dalam JSX render tambahkan checkbox rekanTerdampak & pekerjaanBerjalan
```

## S11 [ui] CREATE frontend/features/leave/leave-hrd-panel.tsx · LeaveHrdPanel

Buat panel verifikasi cuti untuk HRD (LV-015)

Buat komponen LeaveHrdPanel yang menyaring permintaan cuti berstatus 'PENDING_HRD' (atau lama cuti > 5 hari yang belum diverifikasi HRD: hrd_verified_at == null). Sediakan tombol 'Verifikasi HRD' yang memanggil API verifyHRD(request.id, actorId).

- Panel menampilkan daftar cuti yang memerlukan verifikasi HRD.
- Menekan tombol verifikasi memanggil endpoint verifyHRD dan memperbarui daftar setelah berhasil.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRD, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveHrdPanel({ actorId, requests, onUpdated }: LeaveHrdPanelProps) {
  const pending = requests.filter((r) => !r.hrd_verified_at && (r.status === "PENDING_HRD" || r.days > 5));
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await verifyHRD(id, actorId);
      onUpdated();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi gagal");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employee_name} · {r.days} hari</p>
              <p className="leave-muted">{formatRange(r.start_date, r.end_date)}</p>
              <p>{r.reason}</p>
              <button type="button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>
                {busyId === r.id ? "Memproses..." : "Verifikasi Cuti"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S12 [ui] CREATE frontend/features/leave/leave-tasks-panel.tsx · LeaveTasksPanel

Buat panel aksi penunjukan pengganti tugas dan tugas persiapan pemohon (LV-016, LV-017, LV-018)

Buat komponen LeaveTasksPanel untuk: 1) Atasan menunjuk karyawan lain sebagai pengganti tugas (LV-016) jika substitute_id masih kosong pada cuti panjang; 2) Pemohon menyelesaikan 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) jika cuti memerlukan hal tersebut.

- Atasan melihat opsi memilih pengganti untuk permohonan cuti > 5 hari, dengan daftar karyawan tanpa nama pemohon sendiri.
- Pemohon melihat tombol aksi untuk memberi kabar rekan tim (LV-017) dan menitipkan pekerjaan (LV-018) jika kondisi terpenuhi.

```tsx
"use client";

import { useState } from "react";
import { type Employee, type LeaveRequest, assignSubstitute, notifyTeam, handoverWork } from "@/lib/api";

interface LeaveTasksPanelProps {
  actor: Employee;
  requests: LeaveRequest[];
  employees: Employee[];
  onUpdated: () => void;
}

export function LeaveTasksPanel({ actor, requests, employees, onUpdated }: LeaveTasksPanelProps) {
  const [subId, setSubId] = useState<Record<string, string>>({});
  const isManager = actor.role === "manager";

  // LV-016: Atasan menunjuk pengganti tugas jika cuti > 5 hari dan belum ada substitute_id
  const needSubstitute = isManager
    ? requests.filter((r) => r.days > 5 && !r.substitute_id && r.employee_id !== actor.id)
    : [];

  // LV-017 & LV-018: Pemohon menyelesaikan notifikasi rekan / titip pekerjaan
  const myPrep = !isManager
    ? requests.filter((r) => r.employee_id === actor.id && ((r.rekan_terdampak && !r.team_notified) || (r.pekerjaan_berjalan && !r.work_handed_over)))
    : [];

  if (needSubstitute.length === 0 && myPrep.length === 0) return null;

  return (
    <section className="leave-card">
      <h2>Tugas Menunggu Tindakan</h2>
      {needSubstitute.map((r) => (
        <div key={r.id} className="leave-review__item">
          <p>Tunjuk pengganti untuk {r.employee_name} ({r.days} hari)</p>
          <div className="leave-action-group">
            <select value={subId[r.id] || ""} onChange={(e) => setSubId({ ...subId, [r.id]: e.target.value })}>
              <option value="">Pilih pengganti...</option>
              {employees.filter((e) => e.id !== r.employee_id).map((e) => (
                <option key={e.id} value={e.id}>{e.name}</option>
              ))}
            </select>
            <button type="button" disabled={!subId[r.id]} onClick={async () => { await assignSubstitute(r.id, subId[r.id], actor.id); onUpdated(); }}>
              Simpan Pengganti
            </button>
          </div>
        </div>
      ))}
      {myPrep.map((r) => (
        <div key={r.id} className="leave-review__item">
          <p>Persiapan cuti ({r.days} hari)</p>
          {r.rekan_terdampak && !r.team_notified && (
            <button type="button" onClick={async () => { await notifyTeam(r.id, actor.id); onUpdated(); }}>Kabari Rekan Satu Tim</button>
          )}
          {r.pekerjaan_berjalan && !r.work_handed_over && (
            <button type="button" onClick={async () => { await handoverWork(r.id, actor.id); onUpdated(); }}>Titipkan Pekerjaan ke Rekan</button>
          )}
        </div>
      ))}
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui filter permintaan cuti yang menunggu keputusan atasan (LV-002)

Sesuaikan filter peninjauan atasan agar memeriksa status PENDING_REVIEW (atau SUBMITTED untuk backward compatibility) dan memastikan atasan tidak meninjau permintaannya sendiri.

- Permintaan dengan status 'PENDING_REVIEW' tampil pada panel keputusan atasan.
- Permintaan milik atasan sendiri tidak ditampilkan dalam daftar tunggu keputusan.

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter(
    (r) => (r.status === "PENDING_REVIEW" || r.status === "SUBMITTED") && r.employee_id !== actorId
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

## S14 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan panel-panel alur verifikasi baru ke dalam LeaveWorkspace

Perbarui komponen LeaveWorkspace untuk mendukung peran 'hrd' pada pemilih aktor ('Masuk sebagai'), menampilkan LeaveHrdPanel jika aktor adalah HRD, menampilkan LeaveTasksPanel untuk tugas penunjukan pengganti atau persiapan rekan, dan menyelaraskan rendering grid.

- Dropdown 'Masuk sebagai' menampilkan opsi pengguna dengan label peran HRD bila ada.
- Saat memilih pengguna dengan peran HRD, LeaveHrdPanel ditampilkan.
- Saat memilih pengguna manajer atau karyawan yang memiliki tugas persiapan, LeaveTasksPanel ditampilkan sesuai wewenang.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHR = actor?.role === "hrd";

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
                {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
              </option>
            ))}
          </select>
        </label>
      </header>

      {error && <p role="alert" className="leave-error leave-error--page">{error}</p>}

      {actor && (
        <div className="leave-grid">
          <div>
            {isHR && <LeaveHrdPanel actorId={actor.id} requests={requests} onUpdated={reload} />}
            {manager && <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />}
            {!manager && !isHR && <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />}
            <LeaveTasksPanel actor={actor} requests={requests} employees={employees} onUpdated={reload} />
          </div>
          <LeaveList title={manager || isHR ? "Semua permintaan" : "Permintaan saya"} requests={requests} showEmployee={manager || isHR} />
        </div>
      )}
    </main>
  );
```

## S15 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock Store leavetest untuk mendukung role HRD dan method Update/Get

Tambahkan pengguna dengan role HRD (misalnya 'e-sari' dengan nama Sari dan domain.RoleHRD) pada peta People di NewStore(). Pastikan mock Store mengimplementasikan method Get(ctx, id) (atau alias untuk Request) dan Update(ctx, req, trace) yang mencatat trace event dan mengembalikan objek LeaveRequest yang diperbarui sesuai dengan kontrak yang dipanggil oleh layer application Service.

- Store.People memiliki entitas 'e-sari' dengan role domain.RoleHRD
- Pemanggilan Store.Get(ctx, id) berhasil mengambil data yang tersimpan
- Pemanggilan Store.Update(ctx, req, trace) memperbarui state di Store.Saved dan menambahkan trace event ke Store.Log

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-sari":  {ID: "e-sari", Name: "Sari", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) Get(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) Update(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S16 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestBranchingAndActions

Perbarui unit test domain untuk pengujian percabangan durasi cuti dan aksi verifikasi

Perbarui atau tambahkan unit test di domain/leave_request_test.go untuk menguji: (1) NewRequest dengan durasi > 5 hari mendapatkan status PENDING_HRD (atau menunggu HR/substitute), (2) NewRequest dengan durasi <= 5 hari dan rekan_terdampak/pekerjaan_berjalan aktif berstatus PENDING_PREPARATION, (3) NewRequest dengan durasi <= 5 hari tanpa persiapan langsung berstatus PENDING_REVIEW, (4) VerifyHRD menolak jika aktor bukan HRD (ErrForbidden) dan menolak verifikasi ulang (ErrAlreadyVerified), (5) AssignSubstitute menolak pemohon sebagai penggantinya sendiri (ErrSubstituteIsRequester) sesuai NOTE-LV-016.

- Test memastikan durasi cuti > 5 hari mengarahkan status awal ke PENDING_HRD
- Test memvalidasi penunjukan diri sendiri sebagai pengganti mengembalikan domain.ErrSubstituteIsRequester
- Test memvalidasi verifikasi HRD oleh peran non-HRD mengembalikan domain.ErrForbidden
- Test memvalidasi bahwa setelah pengganti ditunjuk dan verifikasi HRD selesai, status berubah menjadi PENDING_REVIEW

```go
func TestNewRequestBranchingLamaCuti(t *testing.T) {
	sari := domain.Employee{ID: "e-sari", Name: "Sari", Role: domain.RoleHRD}
	// Cuti panjang > 5 hari (misal 6 hari)
	reqPanjang, err := domain.NewRequest(rina, day(1), day(6), "Liburan panjang", now, false, false)
	if err != nil || reqPanjang.Days != 6 || reqPanjang.Status != domain.StatusPendingHRD {
		t.Fatalf("want PENDING_HRD, got status %v (days %d, err %v)", reqPanjang.Status, reqPanjang.Days, err)
	}

	// LV-016: Pengganti tidak boleh diri sendiri
	if err := reqPanjang.AssignSubstitute(budi, rina.ID); !errors.Is(err, domain.ErrSubstituteIsRequester) {
		t.Fatalf("want ErrSubstituteIsRequester, got %v", err)
	}
	_ = reqPanjang.AssignSubstitute(budi, "e-dimas")

	// LV-015: Verifikasi hanya boleh oleh HRD
	if err := reqPanjang.VerifyHRD(budi, now); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}
	if err := reqPanjang.VerifyHRD(sari, now); err != nil {
		t.Fatalf("verify HRD failed: %v", err)
	}
	if reqPanjang.Status != domain.StatusPendingReview {
		t.Fatalf("want PENDING_REVIEW after substitute and HRD verification, got %v", reqPanjang.Status)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceLeaveFlowExtensions

Perbarui unit test application service untuk endpoint alur perpanjangan cuti

Sesuaikan TestSubmitStoresTheRequestWithItsTrace untuk menerima input struct baru SubmitInput dengan flag RekanTerdampak dan PekerjaanBerjalan. Tambahkan test case untuk VerifyHRD dan AssignSubstitute guna memastikan trace LV-015 dan LV-016 tercatat pada event log Store.

- TestSubmitStoresTheRequestWithItsTrace dapat dikompilasi dengan SubmitInput baru
- Pemanggilan svc.AssignSubstitute mencatat event log trace LV-016
- Pemanggilan svc.VerifyHRD mencatat event log trace LV-015
- Status akhir setelah kedua tugas selesai adalah PENDING_REVIEW

```go
func TestServiceVerifyHRDAndAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Cuti 6 hari (> 5 hari)
	in := SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-15", Reason: "Keperluan mendesak"}
	req, err := svc.Submit(ctx, "e-rina", in)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	// Assign substitute (LV-016)
	_, err = svc.AssignSubstitute(ctx, "e-budi", req.ID, "e-dimas")
	if err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}

	// Verify HRD (LV-015)
	updated, err := svc.VerifyHRD(ctx, "e-sari", req.ID)
	if err != nil {
		t.Fatalf("verify HRD failed: %v", err)
	}
	if updated.Status != domain.StatusPendingReview {
		t.Fatalf("want PENDING_REVIEW, got %v", updated.Status)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-016" || store.Log[2].Trace != "LV-015" {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S18 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveFlowEndpoints

Perbarui integration test HTTP handler untuk alur verifikasi HRD dan penunjukan pengganti

Tambahkan test function TestExtendedLeaveFlowEndpoints di handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hrd dan POST /api/v1/leave-requests/{id}/assign-substitute. Pastikan bahwa aktor non-HRD ditolak saat memanggil verify-hrd (403 Forbidden), penunjukan requester sendiri ditolak (422 Unprocessable Entity), dan setelah keduanya sukses oleh aktor yang berhak, atasan dapat menyetujui di endpoint approve (LV-003).

- Endpoint assign-substitute mengembalikan status 422 jika substitute_id sama dengan employee_id pemohon
- Endpoint verify-hrd mengembalikan status 403 jika aktor bukan HRD
- Endpoint verify-hrd berhasil dengan status 200 saat dipanggil oleh HRD ('e-sari')
- Status cuti berganti menjadi PENDING_REVIEW setelah verifikasi selesai

```go
func TestExtendedLeaveFlowEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Submit cuti 6 hari (> 5 hari)
	bodyLong := `{"start_date":"2026-11-10","end_date":"2026-11-15","reason":"Liburan panjang"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyLong)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, res) }
	id := res["data"].(map[string]any)["id"].(string)

	// LV-016: Assign substitute ke requester sendiri ditolak
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substitute_id":"e-rina"}`)
	if code != http.StatusUnprocessableEntity { t.Fatalf("want 422 for self-substitution, got %d", code) }

	// Assign pengganti valid
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK { t.Fatalf("assign substitute failed: %d", code) }

	// LV-015: Non-HRD verify ditolak
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-budi", `{}`)
	if code != http.StatusForbidden { t.Fatalf("want 403 for non-HRD, got %d", code) }

	// HRD verify valid
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-sari", `{}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "PENDING_REVIEW" {
		t.Fatalf("verify-hrd failed: %d %v", code, res)
	}
}
```

## S19 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form pengajuan cuti dengan opsi rekan terdampak dan pekerjaan berjalan

Perbarui leave-request-form.test.tsx untuk memverifikasi bahwa checkbox 'Rekan satu tim terdampak' dan 'Ada pekerjaan berjalan yang perlu dititipkan' dapat dipilih oleh pemohon, dan nilainya dikirimkan sebagai `rekan_terdampak` dan `pekerjaan_berjalan` saat memanggil API submitLeaveRequest.

- Test memvalidasi bahwa interaksi pemilihan checkbox 'Rekan satu tim terdampak' mengubah state
- Fungsi submitLeaveRequest dipanggil dengan field rekan_terdampak: true dan pekerjaan_berjalan: false

```tsx
it("mengirim opsi rekan terdampak dan serah terima tugas jika dipilih", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-18");
  await user.type(screen.getByLabelText("Alasan"), "Urusan keluarga");
  await user.click(screen.getByLabelText(/rekan satu tim terdampak/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-18",
    reason: "Urusan keluarga",
    rekan_terdampak: true,
    pekerjaan_berjalan: false,
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

## S20 [test] CREATE frontend/features/leave/leave-hrd-panel.test.tsx

Buat unit test untuk komponen panel verifikasi cuti HRD (LV-015)

Buat file pengujian frontend/features/leave/leave-hrd-panel.test.tsx yang menguji rendering daftar permintaan cuti yang memerlukan verifikasi HRD (status PENDING_HRD atau cuti > 5 hari yang belum diverifikasi) dan memastikan penekanan tombol 'Verifikasi Cuti' memanggil fungsi verifyHRD dengan ID cuti dan actorId yang tepat.

- LeaveHrdPanel menampilkan informasi pemohon dan jumlah hari cuti yang membutuhkan verifikasi HRD
- Mengklik tombol 'Verifikasi Cuti' memanggil API verifyHRD dengan id request dan actorId HRD
- Callback onUpdated dipanggil setelah verifikasi API berhasil diselesaikan

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdPanel } from "./leave-hrd-panel";

const sample: api.LeaveRequest = {
  id: "r-long",
  employee_id: "e-rina",
  employee_name: "Rina",
  start_date: "2026-11-10T00:00:00Z",
  end_date: "2026-11-17T00:00:00Z",
  days: 8,
  reason: "Cuti tahunan panjang",
  status: "PENDING_HRD",
  rekan_terdampak: false,
  pekerjaan_berjalan: false,
  team_notified: false,
  work_handed_over: false,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHrdPanel", () => {
  it("merender permintaan cuti yang membutuhkan verifikasi HRD dan mengeksekusi verifikasi", async () => {
    const verifyMock = vi.spyOn(api, "verifyHRD").mockResolvedValue({ ...sample, hrd_verified_at: "2026-11-10T10:00:00Z" });
    const onUpdated = vi.fn();
    render(<LeaveHrdPanel actorId="e-sari" requests={[sample]} onUpdated={onUpdated} />);

    expect(screen.getByText(/Rina · 8 hari/)).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: "Verifikasi Cuti" });
    await userEvent.click(btn);

    expect(verifyMock).toHaveBeenCalledWith("r-long", "e-sari");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## Risiko

- Kapan kondisi `rekan_terdampak` dan `pekerjaan_berjalan` dievaluasi pada gateway GW-LV-SINGKAT-SPLIT dan apakah input tersebut diisi oleh pemohon saat pengajuan awal (LV-001) atau ditentukan oleh sistem/manajer belum dijelaskan secara eksplisit pada BPMN.
- BPMN tidak mendefinisikan secara spesifik apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) dilakukan secara opsional atau bergantung secara independen pada masing-masing kondisi percabangan inclusive gateway.
- BPMN tidak mendefinisikan secara eksplisit apakah kedua tugas LV-017 dan LV-018 wajib selesai bersamaan jika kedua kondisi terpenuhi pada inclusive gateway GW-LV-SINGKAT-SPLIT sebelum transisi ke LV-002.
- BPMN tidak menjelaskan apakah penunjukan pengganti tugas (LV-016) boleh diubah/direvisi setelah ditetapkan sebelum persetujuan manajer di LV-002.
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) dapat dilakukan dalam urutan bebas karena paralel gateway, atau harus salah satu terlebih dahulu? Kode UI mengasumsikan keduanya dapat dilakukan secara independen sebelum status naik ke PENDING_REVIEW.
- Apakah pengguna dengan peran HRD juga boleh mengajukan permohonan cuti untuk dirinya sendiri? UI saat ini menampilkan LeaveHrdPanel jika login sebagai HRD.
- Pada gateway inclusive GW-LV-SINGKAT-SPLIT, jika pemohon tidak mencentang 'rekan_terdampak' maupun 'pekerjaan_berjalan', alur langsung bergabung ke GW-LV-SINGKAT-JOIN tanpa task LV-017 / LV-018; pastikan status langsung menjadi PENDING_REVIEW agar tidak macet di PENDING_PREPARATION.
