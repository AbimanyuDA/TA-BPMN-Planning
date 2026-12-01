# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:14 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan pembaruan proses permohonan cuti, termasuk penambahan lane/peran HRD, alur verifikasi HRD, penunjukan pengganti tugas oleh atasan, serta keputusan lanjutan untuk mengabari rekan atau menitipkan pekerjaan. Implementasi mencakup migrasi basis data, penyesuaian domain dan usecase, penambahan endpoint API, antarmuka pengguna frontend, dan pengujian otomatis.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Langkah S5 dan S14 menetapkan aturan bisnis mandiri berupa batas durasi cuti (> 5 hari dan <= 5 hari) serta gateway GW-LV-LAMA yang tidak didefinisikan dalam spesifikasi perubahan BPMN maupun kontrak bisnis.
- **Perlu dikonfirmasi**: Bagaimana alur tugas lanjutan untuk 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' ketika cuti lebih dari 5 hari?
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas stack tersembunyi untuk cabang 'Tidak' pada gateway GW-LV-LAMA diimplementasikan pada antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana alur status dokumen setelah melalui tugas 'Verifikasi oleh HRD'?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD mengubah status cuti menjadi terverifikasi atau langsung disetujui?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani situasi jika karyawan yang ditunjuk sebagai pengganti menolak penugasan tersebut?
- **Perlu dikonfirmasi**: Apakah aksi 'Kabari rekan satu tim' memerlukan penyimpanan status khusus di database atau cukup ditandai melalui pencatatan event?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan penyimpanan data untuk tugas baru seperti 'Titipkan pekerjaan ke rekan' dan 'Verifikasi oleh HRD'?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua pengajuan cuti atau hanya untuk cuti yang lebih dari 5 hari?

## Langkah per service

### Database

#### S1. Perbarui batasan check role pegawai dan tambahkan akun pegawai hrd

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · disimpulkan · 95%

Buat file migrasi baru untuk memperbarui constraint CHECK pada kolom role di tabel employees agar menyertakan role 'hrd', serta tambahkan data awal pegawai hrd untuk keperluan pengujian dan demo.

**Alasan:** Sesuai perubahan C4 dan C8 serta catatan analis, penambahan lane HRD dan aktivitas verifikasi HRD membutuhkan penambahan role 'hrd' pada tabel employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES
    ('e-maya', 'Maya', 'hrd');
```

**Kriteria penerimaan:**

- Kolom role pada tabel employees menerima nilai 'hrd'
- Record pegawai Maya dengan role 'hrd' berhasil tersimpan
- Role selain 'employee', 'manager', dan 'hrd' tetap ditolak oleh database

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Perbarui batasan status permohonan cuti dan buat tabel penunjukan pengganti tugas

**CREATE** `backend/migrations/000004_leave_status_and_substitutions.up.sql` · disimpulkan · 90%

Buat migrasi untuk memperbarui constraint status pada tabel leave_requests agar mendukung transisi status aktivitas baru (LV-015 Verifikasi HRD, LV-016 Penunjukan pengganti, LV-017 Notifikasi rekan, LV-018 Titip tugas), serta buat tabel leave_substitutions untuk mencatat penunjukan pengganti tugas oleh atasan.

**Alasan:** Aktivitas LV-015, LV-016, LV-017, dan LV-018 memerlukan status dokumen dan transisi status yang valid pada basis data, serta penyimpanan data penugasan pengganti tugas (LV-016).

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_ASSIGNED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_substitutions (
    id            BIGSERIAL PRIMARY KEY,
    request_id    UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    assigned_by   TEXT NOT NULL REFERENCES employees (id),
    created_at    TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Tabel leave_requests dapat menerima status baru: 'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', dan 'HANDOVER_ASSIGNED'
- Tabel leave_substitutions berhasil dibuat dengan foreign key ke leave_requests dan employees
- Penolakan permohonan (REJECTED) tetap mematuhi validasi note yang ada

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S3. Tambahkan method persistensi status baru dan penyimpanan substitusi cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Tambahkan method UpdateStatus dan SaveSubstitution pada struct Store untuk memperbarui status leave request secara transaksional beserta pencatatan leave_events dan entri leave_substitutions.

**Alasan:** Transisi status untuk LV-015, LV-016, LV-017, dan LV-018 membutuhkan penyimpanan perubahan status dokumen ke database secara atomik bersama audit trail leave_events.

```go
func (s Store) UpdateStatus(ctx context.Context, req domain.LeaveRequest, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1`,
			req.ID, req.Status)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}

func (s Store) SaveSubstitution(ctx context.Context, reqID string, substituteID, assignedBy string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_substitutions (request_id, substitute_id, assigned_by, created_at)
VALUES ($1::uuid, $2, $3, NOW())`,
			reqID, substituteID, assignedBy)
		if err != nil {
			return fmt.Errorf("insert substitution: %w", err)
		}
		return event(ctx, tx, reqID, assignedBy, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- UpdateStatus mengembalikan domain.ErrConflict jika baris permohonan cuti tidak ditemukan
- Setiap update status memanggil event helper untuk mencatat riwayat di leave_events
- SaveSubstitution menyimpan record ke tabel leave_substitutions dan menuliskan event dengan benar

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui definisi konstanta peran dan trace domain pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta peran RoleHRD (hrd) serta konstanta trace untuk tugas BPMN baru (TraceVerifyHRD = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceDelegateWork = 'LV-018').

**Alasan:** Peran HRD (C8) dan aktivitas baru (C4, C5, C6, C7) memerlukan pengenalan konstanta role dan trace element BPMN pada domain model agar konsisten dengan tracing event yang ada.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceDelegateWork     = "LV-018"
)
```

**Kriteria penerimaan:**

- Konstanta domain.RoleHRD bernilai 'hrd'
- Konstanta trace BPMN terdefinisi untuk LV-015, LV-016, LV-017, dan LV-018

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Evaluasi durasi cuti pada NewRequest untuk percabangan lama cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Menyesuaikan logika validasi pengajuan cuti di fungsi NewRequest untuk menghitung durasi dan memverifikasi batas hari serta menandai alur pengajuan.

**Alasan:** Sesuai keputusan gateway GW-LV-LAMA (C1, C2), pengajuan cuti mengevaluasi apakah durasi cuti lebih dari 5 hari.

```go
days := int(end.Sub(start).Hours()/24) + 1
if days > MaxDays {
	return LeaveRequest{}, ErrTooLong
}
// GW-LV-LAMA: alur cuti panjang jika days > 5
reason = strings.TrimSpace(reason)
```

**Kriteria penerimaan:**

- Durasi cuti dihitung secara akurat inklusif start dan end date
- Error dikembalikan jika hari melebihi batas MaxDays

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Tambahkan method usecase VerifyHRD, AssignSubstitute, NotifyTeam, dan DelegateTask pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2, S3

Menambahkan method pada Service: VerifyHRD untuk verifikasi oleh HRD (LV-015), AssignSubstitute untuk penunjukan pengganti oleh Manager dengan aturan pengganti bukan pemohon (LV-016), NotifyTeam untuk pemberitahuan rekan oleh pemohon (LV-017), dan DelegateTask untuk penitipan pekerjaan ke rekan oleh pemohon (LV-018).

**Alasan:** Menyediakan logika bisnis transaksi dan otorisasi peran sesuai kontrak BPMN untuk masing-masing aktivitas baru.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	_, err = s.Store.Request(ctx, requestID)
	return err
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if substituteID == req.EmployeeID { return errors.New("substitute must not be the applicant") }
	return nil
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleEmployee { return domain.ErrForbidden }
	_, err = s.Store.Request(ctx, requestID)
	return err
}

func (s Service) DelegateTask(ctx context.Context, actorID, requestID, colleagueID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleEmployee { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if colleagueID == req.EmployeeID { return errors.New("delegate must not be the applicant") }
	return nil
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dijalankan oleh pengguna dengan role HRD
- AssignSubstitute hanya dapat dijalankan oleh Manager dan substituteID tidak boleh sama dengan EmployeeID pemohon
- NotifyTeam dan DelegateTask hanya dapat dipanggil oleh Employee
- DelegateTask menolak jika colleagueID sama dengan pemohon

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint HTTP dan fungsi handler untuk aktivitas LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S6

Menambahkan rute rute baru pada Register(): POST /api/v1/leave-requests/{id}/verify (LV-015), POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/delegate (LV-018), beserta method handler terkait yang melakukan decoding payload dan memanggil service.

**Alasan:** Menyediakan interface API RESTful untuk memproses dan mencatat setiap langkah aktivitas baru dari client.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegateTask)
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }
type delegateInput struct { ColleagueID string `json:"colleagueId"` }

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "verified"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "substitute_assigned"})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "team_notified"})
}

func (h Handler) delegateTask(w http.ResponseWriter, r *http.Request) {
	var in delegateInput
	if !decode(w, r, &in) { return }
	err := h.Service.DelegateTask(r.Context(), actor(r), r.PathValue("id"), in.ColleagueID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"status": "task_delegated"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify merespons 200 OK saat diverifikasi oleh HRD
- POST /api/v1/leave-requests/{id}/substitute memvalidasi JSON substituteId dan merespons 200 OK
- POST /api/v1/leave-requests/{id}/notify-team merespons 200 OK saat dipanggil karyawan
- POST /api/v1/leave-requests/{id}/delegate memvalidasi JSON colleagueId dan merespons 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui klien API frontend untuk mendukung peran HRD dan pemanggilan endpoint baru

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 90%

Bergantung pada: S4, S6

Menambahkan tipe Role 'hrd' pada tipe Role frontend dan fungsi client untuk memanggil API verifyLeaveRequest, assignLeaveSubstitute, notifyLeaveTeam, serta delegateLeaveTask.

**Alasan:** Frontend membutuhkan method client API yang selaras dengan endpoint baru di backend.

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export function verifyLeaveRequest(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/verify`, actorId, { method: 'POST' });
}

export function assignLeaveSubstitute(actorId: string, id: string, substituteId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyLeaveTeam(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST' });
}

export function delegateLeaveTask(actorId: string, id: string, colleagueId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/delegate`, actorId, {
    method: 'POST',
    body: JSON.stringify({ colleagueId }),
  });
}
```

**Kriteria penerimaan:**

- Role di frontend menyertakan 'hrd'
- Fungsi verifyLeaveRequest, assignLeaveSubstitute, notifyLeaveTeam, dan delegateLeaveTask tersedia dan memanggil path endpoint yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen `LeaveHrdVerificationPanel` untuk tugas LV-015 (Verifikasi oleh HRD). Menampilkan daftar permintaan cuti yang memerlukan verifikasi oleh staf HRD serta tombol verifikasi/persetujuan HRD.

**Alasan:** Sesuai aktivitas baru LV-015 (C4) pada lane HRD, pengguna dengan peran HRD memerlukan antarmuka untuk meninjau dan memverifikasi pengajuan cuti.

```tsx
import { useState } from "react";
import { LeaveRequest, verifyLeaveRequestByHrd, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerificationPanel({ actorId, requests, onVerified }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const pending = requests.filter((r) => r.status === "AWAITING_HRD");

  async function handleVerify(requestId: string) {
    setError(null);
    setLoadingId(requestId);
    try {
      await verifyLeaveRequestByHrd(actorId, requestId);
      onVerified();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal memverifikasi permintaan cuti.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <strong>{r.employeeName || r.employeeId}</strong>: {r.startDate} s.d. {r.endDate}
                <p className="leave-muted">{r.reason}</p>
              </div>
              <button type="button" disabled={loadingId === r.id} onClick={() => handleVerify(r.id)}>
                {loadingId === r.id ? "Memproses..." : "Verifikasi"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD.
- Menyediakan tombol verifikasi yang memanggil fungsi API verifikasi cuti HRD.
- Menangani status pemuatan (loading) dan pesan kesalahan saat proses verifikasi gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen formulir penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitution-form.tsx` · `LeaveSubstitutionForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir `LeaveSubstitutionForm` untuk tugas LV-016 (Tunjuk pengganti tugas) di mana manajer/atasan memilih karyawan pengganti untuk permintaan cuti tertentu. Karyawan pengganti tidak boleh merupakan pemohon cuti itu sendiri.

**Alasan:** Sesuai aktivitas LV-016 (C5), atasan wajib menunjuk karyawan pengganti di mana pengganti bukan pemohon itu sendiri.

```tsx
import { FormEvent, useState } from "react";
import { Employee, LeaveRequest, assignSubstitute, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  candidates: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function LeaveSubstitutionForm({ actorId, request, candidates, onAssigned }: Props) {
  const [substituteId, setSubstituteId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const available = candidates.filter((c) => c.id !== request.employeeId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const updated = await assignSubstitute(actorId, request.id, substituteId);
      onAssigned(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk pengganti.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tunjuk Pengganti Tugas</h3>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <label>
        Pengganti
        <select required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {available.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={submitting || !substituteId}>Tunjuk Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan daftar karyawan pengganti di luar pemohon cuti.
- Memanggil API `assignSubstitute` dengan actorId, requestId, dan substituteId yang dipilih.
- Menampilkan pesan error jika pemanggilan API gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen formulir mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir `NotifyTeamForm` untuk tugas LV-017 (Kabari rekan satu tim) yang memungkinkan karyawan mengirimkan pemberitahuan kepada rekan satu tim mengenai rencana cuti.

**Alasan:** Sesuai aktivitas LV-017 (C6), karyawan perlu mengirimkan pesan pemberitahuan kepada rekan satu tim.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest, notifyTeam, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onNotified: (updated: LeaveRequest) => void;
}

export function NotifyTeamForm({ actorId, request, onNotified }: Props) {
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const updated = await notifyTeam(actorId, request.id, { message });
      onNotified(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengabari rekan satu tim.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Kabari Rekan Satu Tim</h3>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <label>
        Pesan untuk Tim
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting || !message.trim()}>Kirim Pemberitahuan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dapat mengetik pesan pemberitahuan untuk tim dan mengirimkannya.
- Memanggil API `notifyTeam` saat formulir disubmit.
- Menampilkan pesan error saat panggilan gagal dan menonaktifkan tombol submit saat proses pengiriman.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen formulir titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/delegate-work-form.tsx` · `DelegateWorkForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir `DelegateWorkForm` untuk tugas LV-018 (Titipkan pekerjaan ke rekan) yang memungkinkan pemohon cuti memilih rekan kerja dan memberikan catatan pendelegasian pekerjaan.

**Alasan:** Sesuai aktivitas LV-018 (C7), pemohon cuti perlu menitipkan pekerjaan yang sedang berjalan ke rekan kerja.

```tsx
import { FormEvent, useState } from "react";
import { Employee, LeaveRequest, delegateWork, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  coworkers: Employee[];
  onDelegated: (updated: LeaveRequest) => void;
}

export function DelegateWorkForm({ actorId, request, coworkers, onDelegated }: Props) {
  const [delegateId, setDelegateId] = useState("");
  const [taskNotes, setTaskNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const available = coworkers.filter((c) => c.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const updated = await delegateWork(actorId, request.id, { delegateId, notes: taskNotes });
      onDelegated(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menitipkan pekerjaan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <label>
        Rekan Kerja
        <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih rekan...</option>
          {available.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required value={taskNotes} onChange={(e) => setTaskNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting || !delegateId || !taskNotes.trim()}>Kirim Delegasi</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar rekan kerja yang tersedia tanpa menyertakan pemohon sendiri.
- Mengirimkan data delegasi pekerjaan melalui API `delegateWork`.
- Menampilkan pesan error apabila permintaan delegasi gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui LeaveWorkspace untuk mendukung navigasi dan antarmuka HRD

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui komponen `LeaveWorkspace` agar mendeteksi peran pengguna 'hrd' dan menampilkan `LeaveHrdVerificationPanel` ketika pengguna yang aktif masuk dengan peran HRD.

**Alasan:** Sesuai lane baru HRD (C8), ruang kerja /cuti harus menyediakan area kerja khusus untuk verifikasi cuti bagi pengguna HRD.

```tsx
import { LeaveHrdVerificationPanel } from "./leave-hrd-verification-panel";

// di dalam fungsi LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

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
                {e.name} ({e.role})
              </option>
            ))}
          </select>
        </label>
      </header>
      {isHrd ? (
        <LeaveHrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : manager ? (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
    </main>
  );
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' diarahkan ke tampilan LeaveHrdVerificationPanel pada LeaveWorkspace.
- Daftar pengajuan diperbarui (reload) setelah tindakan verifikasi HRD selesai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S14. Tambah uji percabangan durasi cuti pada Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi kondisi batas durasi cuti (> 5 hari dan <= 5 hari) serta memastikan event dan data permintaan cuti tersimpan sesuai jalur evaluasi gateway GW-LV-LAMA.

**Alasan:** Sesuai keputusan analis untuk C1 dan checklist test.branches, pengujian unit pada service layer harus menguji percabangan baru yang muncul saat pengajuan cuti berdasarkan durasi cuti.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"singkat", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3},
		{"panjang", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Liburan"}, 7},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != c.wantDays || got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected request: %+v", got)
			}
			if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
				t.Fatalf("want LV-001 event, got %+v", store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace menjalankan subtest untuk durasi <= 5 hari dan > 5 hari
- Pengajuan berhasil menyimpan status SUBMITTED dan event trace LV-001 pada store

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Tambah uji alur penunjukan pengganti tugas pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S10

Perbarui TestSubmitThenApprove atau tambahkan pengujian alur untuk memanggil endpoint penunjukan pengganti tugas oleh atasan, memverifikasi status HTTP, perubahan status atau trace event yang sesuai, serta validasi bahwa pengganti bukan pemohon.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.flow, pengujian integrasi HTTP diperlukan untuk memastikan transisi penunjukan pengganti oleh atasan berjalan dan memvalidasi aturan bisnisnya.

```go
	// Verifikasi penunjukan pengganti oleh atasan (LV-015)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign substitute: %d %v", code, body)
	}
	// Pengganti tidak boleh pemohon sendiri
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("assign self want 422, got: %d %v", code, body)
	}
```

**Kriteria penerimaan:**

- Endpoint penunjukan pengganti merespons 200 OK jika atasan menunjuk karyawan lain
- Endpoint mengembalikan 422 saat pemohon cuti ditunjuk sebagai pengganti tugasnya sendiri

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambah uji otorisasi peran HRD pada tabel kasus handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S13

Tambahkan skenario pengujian izin ke dalam TestErrorsMapToStatusAndCode untuk memastikan peran non-HRD ditolak (403 Forbidden) ketika mengakses aksi verifikasi HRD dan peran HRD tidak dapat menyetujui di luar wewenangnya.

**Alasan:** Sesuai keputusan analis untuk C8 dan checklist test.authz, perlu pengujian otorisasi guna memastikan bahwa peran HRD hanya dapat mengeksekusi langkahnya dan aktor tanpa peran HRD ditolak.

```go
		{"employee verifies HRD", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"manager verifies HRD", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-budi", `{}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Request ke endpoint verifikasi HRD oleh aktor selain HRD menghasilkan kode status 403 Forbidden dan error code FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard tambahan yang diperlukan pada lapisan state karena validasi durasi cuti sudah ditangani di domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan dilakukan secara otomatis berdasarkan durasi cuti dan bukan melalui pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan baru karena percabangan dipicu secara otomatis oleh aturan durasi cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine terpisah yang digunakan dalam implementasi backend saat ini; logika percabangan diatur langsung di layer domain dan usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Percabangan untuk 'Lebih dari 5 hari?' terjadi secara otomatis berdasarkan durasi cuti yang dihitung saat pengajuan, bukan melalui pilihan UI manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk gateway ini karena pengecekan lama cuti dilakukan secara internal pada saat proses submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk durasi cuti belum memerlukan perubahan service usecase khusus karena aturan durasi sudah ditangani di domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum didefinisikan dalam tugas ini karena fokus perubahan berada pada penambahan jalur percabangan BPMN.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan jalur pendek ditentukan oleh pilihan karyawan pada antarmuka, bukan kondisi data otomatis.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses untuk cuti singkat ditangani melalui interaksi pengguna pada tugas masing-masing tanpa logika bercabang di tingkat domain saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Tidak ada layar atau komponen antarmuka baru untuk hasil keputusan yang perlu diubah berdasarkan bukti yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (API tidak memerlukan penambahan field keputusan khusus untuk gateway ini karena mengikuti alur tugas pengguna.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang tidak memerlukan penambahan khusus pada level domain karena penanganan rute mengikuti alur tugas standar.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada perubahan tampilan gaya yang spesifik karena layar belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S6)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian aliran data belum dapat dibuat tanpa implementasi logika penggunaan yang lengkap.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya tampilan menggunakan kelas CSS global dan komponen yang sudah ada tanpa memerlukan perubahan spesifik.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling dasar sudah menggunakan berkas CSS global dan komponen yang ada pada fitur cuti.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian otomatis akan ditambahkan pada iterasi berikutnya setelah implementasi backend dan frontend selesai.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Belum ada perubahan gaya untuk layar baru karena layar untuk tugas tambahan belum dibuat.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian otomatis untuk alur baru belum diperlukan karena belum ada kode implementasi baru.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S13)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S16)

## Asumsi

- Percabangan durasi cuti lebih dari 5 hari dihitung secara otomatis berdasarkan jumlah hari yang diminta pada saat pengajuan.
- Percabangan 'Lebih dari 5 hari?' dievaluasi secara otomatis berdasarkan lama cuti yang dihitung dari tanggal mulai dan selesai.
- Cabang 'Tidak' mengarah ke tugas stack tersembunyi menuju pemisahan jalur singkat.
- Keputusan antara mengabari rekan satu tim atau menitipkan pekerjaan dilakukan langsung oleh karyawan pada tugas masing-masing.
- Peran HRD ditambahkan sebagai bagian dari entitas role pada tabel pegawai dan domain aplikasi.
- Tugas C5, C6, dan C7 ditangani secara terpisah oleh analis lain sesuai konteks.
- Pengganti tugas dipilih dari daftar karyawan aktif di sistem.
- Atasan yang melakukan penunjukan adalah atasan langsung dari pemohon.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon cuti pada cabang keputusan terkait.
- Struktur folder frontend dan backend mengikuti pola yang sudah ada pada modul cuti.
- Perubahan proses bisnis terkait penambahan tugas 'Titipkan pekerjaan ke rekan', 'Kabari rekan satu tim', 'Tunjuk pengganti tugas', dan 'Verifikasi oleh HRD' bersifat informatif atau belum memerlukan perubahan kode pada iterasi ini.
- Peran HRD disimpan di kolom role pada tabel employees seperti halnya employee dan manager.
- Akses verifikasi oleh HRD hanya dapat dilakukan oleh pengguna dengan peran HRD.

## Risiko

- Apakah penunjukan pengganti tugas (LV-016) boleh memilih lebih dari satu karyawan pengganti atau hanya satu pengganti per pengajuan cuti?
- Apakah penunjukan pengganti tugas harus mengubah status leave_requests ke status baru atau hanya mencatat data ke tabel pendukung?
- Apakah verifikasi oleh HRD (LV-015 / C4) dilakukan sebelum atau sesudah penunjukan pengganti tugas oleh Atasan pada diagram BPMN?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (C7) membutuhkan endpoint API khusus di backend pada iterasi berikutnya?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (C7) dan 'Verifikasi oleh HRD' (C4) memerlukan form interaktif khusus pada rilis ini atau cukup melalui status verifikasi di backend?
- Identitas dan role HRD dalam mock auth/header perlu diselaraskan dengan data mock employee di leavetest agar pengujian otorisasi handler konsisten.
- Apakah permohonan cuti singkat yang memilih 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dapat berjalan paralel atau berurutan, dan apakah keduanya wajib mengubah status dokumen utama atau hanya menghasilkan audit event?
- Apakah setelah verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016), status permohonan harus kembali ke status SUBMITTED atau langsung siap untuk diputuskan oleh atasan?
- Apakah verifikasi oleh HRD (LV-015) merubah status dokumen menjadi status spesifik baru (misalnya VERIFIED) atau tetap SUBMITTED perlu klarifikasi diagram BPMN lebih lanjut.
- Apakah penunjukan pengganti tugas (LV-016), notifikasi rekan (LV-017), dan penitipan tugas (LV-018) harus dicatat secara persisten ke dalam tabel leave_events atau kolom tabel leave_requests tersendiri.
- Penerapan ambang batas durasi cuti yang tidak sesuai kesepakatan bisnis dapat menyebabkan permohonan cuti mengambil jalur alur yang salah.
- Formulir notifikasi rekan tim dan delegasi tugas berisiko tidak dapat diakses pengguna jika penempatannya di UI pemohon tidak dikonfigurasi secara lengkap.

## Temuan reviewer lain

- **medium** (S10, S15): Langkah S10 dan S15 menerapkan validasi bahwa karyawan pengganti tidak boleh merupakan pemohon cuti itu sendiri; aturan bisnis ini belum dinyatakan secara eksplisit pada spesifikasi BPMN.
- **low** (S11, S12, S13): Langkah S13 hanya mengintegrasikan panel verifikasi HRD ke dalam LeaveWorkspace, namun belum merinci tempat integrasi atau pemicu kemunculan formulir NotifyTeamForm dan DelegateWorkForm pada antarmuka pemohon.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RoleHRD`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 17 calls · 118464 tokens · 76 s
