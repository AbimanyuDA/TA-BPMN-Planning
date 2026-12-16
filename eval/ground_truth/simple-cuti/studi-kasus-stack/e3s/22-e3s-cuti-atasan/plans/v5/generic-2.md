# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:19 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur pengajuan cuti untuk atasan dengan percabangan baru. Jika pemohon adalah atasan, pengajuan masuk ke jalur paralel yang memerlukan penunjukan atasan pengganti dan verifikasi dari HRD (maksimal 300 karakter) sebelum dapat ditinjau oleh atasan lain. Implementasi mencakup migrasi database untuk kolom delegasi dan verifikasi HRD beserta peran 'hrd', perbaruan logika use case/domain guard, penambahan endpoint API terkait, antarmuka form/panel delegasi dan verifikasi HRD, serta rangkaian pengujian backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah status permintaan cuti saat diajukan oleh atasan langsung berstatus SUBMITTED atau memerlukan status baru untuk menunggu penyelesaian 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan'?
- **Perlu dikonfirmasi**: Apakah atasan pengganti harus memberikan konfirmasi/persetujuan sebelum verifikasi cuti selesai dan masuk ke peninjauan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15, S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S17, S18 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S14 | S19, S20, S21 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S11, S12, S13, S14 | S22, S23, S24 |
| HRD · `LANE_ADDED` | S1, S2 | - | S8, S11 | S25 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk penambahan peran HRD, kolom delegasi, dan kolom verifikasi HRD

**CREATE** `backend/migrations/000003_manager_leave_and_hrd.up.sql` · disimpulkan · 100%

Menambahkan enum nilai 'hrd' pada batasan employees_role_check, menambahkan kolom delegate_id yang merujuk ke tabel employees, menambahkan kolom hrd_verifier_id (referensi ke employees), hrd_verified_at, dan hrd_note dengan check constraint maksimal 300 karakter pada tabel leave_requests, serta menyisipkan data seed akun demo HRD ('e-hrd', 'Siti HRD', 'hrd').

**Alasan:** Mendukung penambahan aktor dengan lane HRD (C5), penyimpanan data atasan pengganti pada aktivitas 'Tunjuk atasan pengganti' (C3), dan verifikasi atasan oleh HRD beserta catatan maksimal 300 karakter (C4).

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_hrd_note_check CHECK (char_length(hrd_note) <= 300);

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error sintaks
- Role 'hrd' dapat disimpan pada tabel employees
- Kolom delegate_id, hrd_verifier_id, hrd_verified_at, dan hrd_note terbentuk di tabel leave_requests
- Penyisipan catatan hrd_note lebih dari 300 karakter memicu pelanggaran CHECK constraint

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat skrip rollback migrasi peran HRD, delegasi, dan verifikasi HRD

**CREATE** `backend/migrations/000003_manager_leave_and_hrd.down.sql` · disimpulkan · 100%

Menghapus akun demo HRD dari tabel employees, mendrop constraint dan kolom hrd_note, hrd_verified_at, hrd_verifier_id, dan delegate_id pada tabel leave_requests, serta mengembalikan constraint employees_role_check ke nilai semula ('employee', 'manager').

**Alasan:** Menjaga konsistensi siklus migrasi database migrate down untuk membatalkan perubahan migrasi versi 000003.

```sql
DELETE FROM employees WHERE id = 'e-hrd';

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_hrd_note_check,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Perintah migrate down untuk migrasi 000003 berjalan sukses tanpa error
- Struktur tabel leave_requests dan batasan role pada employees kembali seperti migrasi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan AssignDelegate untuk mencatat delegasi atasan dan transisi dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method AssignDelegate pada struct Store PostgreSQL. Memastikan pembaruan hanya berjalan ketika status pengajuan adalah 'SUBMITTED' dan delegate_id masih kosong (kondisi transisi state dokumen masuk/keluar pada branch delegasi), mengupdate delegate_id pemohon, serta mencatat event audit trace LV-034 dengan status DELEGATE_ASSIGNED dalam satu transaksi database.

**Alasan:** Memenuhi checklist db.schema dan state.transition untuk aktivitas LV-034 ('Tunjuk atasan pengganti'), memastikan status pengajuan tetap dijaga dan konkurensi terlindungi.

```go
// AssignDelegate records the delegated manager (LV-034).
func (s Store) AssignDelegate(ctx context.Context, requestID string, actorID string, delegateID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_id = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'SUBMITTED' AND delegate_id IS NULL`,
			requestID, delegateID, actorID)
		if err != nil {
			return fmt.Errorf("assign delegate: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, "DELEGATE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom delegate_id berhasil diupdate untuk pengajuan yang berstatus SUBMITTED
- Mengembalikan domain.ErrConflict jika permohonan sudah memiliki delegate_id atau status bukan SUBMITTED
- Satu baris baru tersimpan di tabel leave_events dengan trace 'LV-034' dan status 'DELEGATE_ASSIGNED'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveHRDVerification untuk mencatat verifikasi HRD dan transisi dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method SaveHRDVerification pada struct Store PostgreSQL. Memverifikasi pengajuan yang berstatus 'SUBMITTED' dan belum diverifikasi HRD (hrd_verifier_id IS NULL) sebagai bagian dari state transition gate parallel, mengupdate hrd_verifier_id, hrd_note, dan hrd_verified_at, serta menyimpan entri riwayat trace LV-035 dengan status HRD_VERIFIED dalam transaksi terisolasi.

**Alasan:** Memenuhi checklist db.schema dan state.transition untuk aktivitas LV-035 ('Verifikasi cuti atasan'), memastikan verifikasi hanya terjadi pada dokumen yang menunggu verifikasi.

```go
// SaveHRDVerification records HRD verification (LV-035).
func (s Store) SaveHRDVerification(ctx context.Context, requestID string, verifierID string, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verifier_id = $2, hrd_note = $3, hrd_verified_at = $4
WHERE id::text = $1 AND status = 'SUBMITTED' AND hrd_verifier_id IS NULL`,
			requestID, verifierID, note, verifiedAt)
		if err != nil {
			return fmt.Errorf("save hrd verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, verifierID, trace, "HRD_VERIFIED", nil)
	})
}
```

**Kriteria penerimaan:**

- Kolom hrd_verifier_id, hrd_note, dan hrd_verified_at berhasil diupdate jika record berstatus SUBMITTED
- Mengembalikan domain.ErrConflict jika verifikasi sudah pernah dilakukan atau status bukan SUBMITTED
- Satu baris baru tersimpan di tabel leave_events dengan trace 'LV-035' dan status 'HRD_VERIFIED'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui peran, error domain, konstanta trace, dan aturan penunjukan delegasi serta verifikasi HRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4

Menambahkan RoleHRD ('hrd'), TraceDelegate ('LV-034'), TraceVerifyHRD ('LV-035'), serta error domain ErrSelfDelegation, ErrNotManager, ErrNoteTooLong, dan ErrPrerequisitesNotMet. Memperbarui NewRequest agar mengizinkan aktor dengan peran RoleEmployee atau RoleManager (pemohon selain keduanya ditolak dengan ErrForbidden). Menambahkan method AssignDelegate untuk memvalidasi bahwa delegasi hanya dilakukan oleh pemohon yang bersangkutan pada status SUBMITTED, delegasi bukan diri sendiri, dan delegat berkedudukan RoleManager. Menambahkan method VerifyByHRD untuk memvalidasi bahwa aktor adalah RoleHRD, status masih SUBMITTED, dan panjang catatan HRD tidak melebihi 300 karakter. Menambahkan aturan transisi/guard pada peninjauan (Decide): jika pemohon cuti adalah seorang atasan (RoleManager), peninjauan cuti [R2] hanya boleh dilakukan jika tugas paralel delegasi (delegate_id terisi) dan verifikasi HRD (hrd_verified_at terisi) keduanya telah terpenuhi; bila belum terpenuhi kembalikan ErrPrerequisitesNotMet.

**Alasan:** Diagram BPMN mengizinkan atasan mengajukan cuti (C2). Untuk pengajuan atasan, alur terpecah menjadi paralel penunjukan pengganti (LV-034) dan verifikasi HRD (LV-035) sebelum bergabung kembali di [R2] menuju peninjauan cuti (LV-002). State transition guard harus menjamin peninjauan ditolak sampai kedua kondisi terpenuhi.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit    = "LV-001"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
	TraceDelegate  = "LV-034"
	TraceVerifyHRD = "LV-035"
)

var (
	ErrSelfDelegation       = errors.New("cannot delegate to self")
	ErrNotManager           = errors.New("delegate must be a manager")
	ErrNoteTooLong          = errors.New("note exceeds maximum length")
	ErrPrerequisitesNotMet  = errors.New("manager leave requires delegate and hrd verification")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee && employee.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	// existing validation
}

func (r LeaveRequest) AssignDelegate(actor Employee, delegate Employee) error {
	if actor.ID != r.EmployeeID || actor.Role != RoleManager || r.Status != StatusSubmitted {
		return ErrForbidden
	}
	if delegate.ID == actor.ID { return ErrSelfDelegation }
	if delegate.Role != RoleManager { return ErrNotManager }
	return nil
}

func (r LeaveRequest) VerifyByHRD(actor Employee, note string) error {
	if actor.Role != RoleHRD || r.Status != StatusSubmitted { return ErrForbidden }
	if len([]rune(note)) > 300 { return ErrNoteTooLong }
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest menerima pemohon dengan RoleEmployee dan RoleManager, serta menolak peran lain dengan ErrForbidden
- AssignDelegate menolak penunjukan diri sendiri dengan ErrSelfDelegation dan menolak karyawan non-atasan dengan ErrNotManager
- VerifyByHRD menolak pengguna non-HRD dengan ErrForbidden dan menolak catatan lebih dari 300 karakter dengan ErrNoteTooLong
- Decide menolak pengajuan cuti atasan yang belum memiliki delegat atau belum diverifikasi HRD dengan ErrPrerequisitesNotMet

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Implementasikan use case AssignDelegate, VerifyHRD, dan validasi prasyarat pada Review

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S3, S4

Menambahkan method AssignDelegate(ctx, actorID, requestID, delegateID) dan VerifyHRD(ctx, actorID, requestID, note string) pada application.Service. AssignDelegate memuat data pemohon, delegat, dan data request dari store, memvalidasi domain rules melalui LeaveRequest.AssignDelegate, lalu memanggil s.Store.AssignDelegate dengan TraceDelegate ('LV-034'). VerifyHRD memuat aktor dan request, memvalidasi domain rules melalui LeaveRequest.VerifyByHRD, lalu memanggil s.Store.SaveHRDVerification dengan TraceVerifyHRD ('LV-035'). Pada Review, periksa apakah pemohon asli memiliki peran RoleManager; jika ya, pastikan delegate_id dan hrd_verified_at telah terisi sebelum memanggil domain.Decide.

**Alasan:** Menghubungkan adapter HTTP dengan domain dan store postgres untuk eksekusi langkah LV-034 dan LV-035 serta menegakkan guard transisi paralel join [R2] sebelum proses review dieksekusi.

```go
func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	delegate, err := s.actor(ctx, delegateID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.AssignDelegate(actor, delegate); err != nil { return err }
	return s.Store.AssignDelegate(ctx, requestID, actorID, delegateID, domain.TraceDelegate)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.VerifyByHRD(actor, note); err != nil { return err }
	return s.Store.SaveHRDVerification(ctx, requestID, actorID, note, s.Now(), domain.TraceVerifyHRD)
}
```

**Kriteria penerimaan:**

- AssignDelegate berhasil menyimpan penunjukan atasan pengganti dan mencatat event audit LV-034
- VerifyHRD berhasil memvalidasi peran HRD, menyimpan verifikasi dan catatan, serta mencatat event audit LV-035
- Review menolak pengajuan cuti manajer yang belum melewati delegasi atau verifikasi HRD

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Daftarkan rute endpoint HTTP untuk penunjukan atasan pengganti dan verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Menambahkan routing POST /api/v1/leave-requests/{id}/delegate dan POST /api/v1/leave-requests/{id}/verify-hrd pada Register(mux). Menambahkan method handler assignDelegate dengan struktur payload delegateInput (field DelegateID) dan method verifyHRD dengan struktur verifyHRDInput (field Note). Memvalidasi input wajib pada masing-masing handler dan memetakan error domain (ErrSelfDelegation, ErrNotManager, ErrNoteTooLong, ErrPrerequisitesNotMet) ke status HTTP 400 Bad Request, ErrForbidden ke 403 Forbidden, dan ErrConflict ke 409 Conflict.

**Alasan:** Menyediakan antarmuka REST API untuk user task LV-034 (Tunjuk atasan pengganti) dan LV-035 (Verifikasi cuti atasan).

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate)   // LV-034
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)     // LV-035

type delegateInput struct {
	DelegateID string `json:"delegate_id"`
}

type verifyHRDInput struct {
	Note string `json:"note"`
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in delegateInput
	if !decode(w, r, &in) { return }
	if in.DelegateID == "" { fail(w, r, errors.New("delegate_id is required")); return }
	if err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": true})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in verifyHRDInput
	if !decode(w, r, &in) { return }
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/delegate mengembalikan 200 OK saat berhasil dan 400 jika delegat diri sendiri atau bukan manager
- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK saat aktor HRD dan 403 jika aktor bukan HRD
- Semua error bisnis yang terpicu dipetakan ke kode status HTTP yang semantik

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui definisi tipe Role, model LeaveRequest, dan tambahkan fungsi klien API delegasi serta verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 100%

Bergantung pada: S5, S6

Memperbarui tipe Role untuk mendukung nilai peran baru 'hrd'. Memperluas interface LeaveRequest dengan atribut delegate_id, hrd_verifier_id, hrd_verified_at, dan hrd_note. Menambahkan fungsi helper client: assignDelegate(actorId: string, requestId: string, delegateId: string): Promise<boolean> untuk task LV-034 dan verifyLeaveRequestHRD(actorId: string, requestId: string, note: string): Promise<boolean> untuk task LV-035 yang mengirimkan request POST ke backend dengan header X-Actor-Id.

**Alasan:** Frontend memerlukan pengetikan TypeScript yang konsisten terhadap penambahan peran HRD dan pemanggilan endpoint backend yang baru dibuat.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: Status;
  createdAt: string;
  reviewNote?: string;
  delegate_id?: string | null;
  hrd_verifier_id?: string | null;
  hrd_verified_at?: string | null;
  hrd_note?: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignDelegate(actorId: string, requestId: string, delegateId: string): Promise<boolean> {
  return api<boolean>(`/leave-requests/${requestId}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequestHRD(actorId: string, requestId: string, note: string): Promise<boolean> {
  return api<boolean>(`/leave-requests/${requestId}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'
- Fungsi assignDelegate memanggil endpoint /api/v1/leave-requests/{id}/delegate dengan header X-Actor-Id dan body JSON delegate_id
- Fungsi verifyLeaveRequestHRD memanggil endpoint /api/v1/leave-requests/{id}/verify-hrd dengan header X-Actor-Id dan body JSON note

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Buat komponen form penunjukan atasan pengganti (LV-034)

**CREATE** `frontend/features/leave/delegate-form.tsx` · `DelegateForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyediakan form untuk atasan yang sedang mengajukan cuti agar dapat memilih atasan pengganti dari daftar karyawan yang memiliki peran 'manager' (selain dirinya sendiri). Memanggil helper API assignDelegate saat form disubmit.

**Alasan:** Sesuai aktivitas baru 'Tunjuk atasan pengganti' (C3) pada BPMN di mana atasan yang mengajukan cuti harus menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignDelegate, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface DelegateFormProps {
  actorId: string;
  request: LeaveRequest;
  managers: Employee[];
  onAssigned: () => void;
}

export function DelegateForm({ actorId, request, managers, onAssigned }: DelegateFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const availableManagers = managers.filter((m) => m.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!delegateId) { setError("Pilih atasan pengganti."); return; }
    setBusy(true);
    try {
      await assignDelegate(actorId, request.id, delegateId);
      onAssigned();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk atasan pengganti.");
    } finally { setBusy(false); }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tunjuk Atasan Pengganti</h3>
      <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} required>
        <option value="">-- Pilih Atasan --</option>
        {availableManagers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>Simpan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown atasan pengganti hanya menampilkan pengguna berposisi manager dan tidak menyertakan pemohon sendiri.
- Mengirimkan id atasan terpilih ke endpoint assignDelegate saat disubmit.
- Menampilkan pesan error apabila penunjukan gagal atau delegateId belum dipilih.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui utilitas status untuk menampilkan informasi delegasi dan verifikasi HRD

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 90%

Bergantung pada: S7, S8

Menambahkan helper untuk mendeskripsikan ringkasan status tambahan terkait apakah pengajuan memerlukan/sudah memiliki penunjukan atasan pengganti dan status verifikasi HRD.

**Alasan:** Mendukung penanda status pada antarmuka daftar pengajuan cuti sesuai C3 dan C4.

```ts
export function getVerificationStatusText(req: { delegate_id?: string | null; hrd_verifier_id?: string | null; isManagerRequest?: boolean }): string {
  if (!req.isManagerRequest) return "";
  const parts: string[] = [];
  if (!req.delegate_id) parts.push("Belum ada pengganti");
  if (!req.hrd_verifier_id) parts.push("Belum verifikasi HRD");
  return parts.length > 0 ? parts.join(", ") : "Terverifikasi & Pengganti Siap";
}
```

**Kriteria penerimaan:**

- Fungsi helper mengembalikan teks penanda status delegasi dan verifikasi HRD dengan tepat.
- Konstanta STATUS_LABEL yang ada tetap berfungsi tanpa breaking changes.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Integrasikan peran HRD, form delegasi pengganti, dan panel verifikasi HRD di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyesuaikan LeaveWorkspace untuk mengenali peran 'hrd', merender LeaveHRDVerificationPanel jika login sebagai HRD, serta merender DelegateForm jika aktor adalah atasan yang memiliki permohonan cuti aktif tanpa atasan pengganti.

**Alasan:** Mengimplementasikan penyesuaian alur kerja antarmuka untuk lane baru HRD (C5), penunjukan atasan pengganti (C3), dan verifikasi cuti atasan (C4).

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager");

  // Request milik atasan aktif yang belum menunjuk pengganti
  const pendingDelegationReq = requests.find((r) => r.employeeId === actorId && r.status === "SUBMITTED" && !r.delegate_id);

  return (
    <main className="leave-page">
      {/* header selector role/actor */}
      <div className="leave-grid">
        <div>
          {actor?.role !== "hrd" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {manager && pendingDelegationReq && (
            <DelegateForm actorId={actorId} request={pendingDelegationReq} managers={managers} onAssigned={reload} />
          )}
        </div>
        <div>
          {isHRD && <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} showEmployee={false} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat panel verifikasi cuti atasan (LeaveHRDVerificationPanel).
- Aktor atasan yang memiliki pengajuan cuti berstatus SUBMITTED tanpa delegate_id melihat komponen DelegateForm.
- Peralihan aktor memicu pembaruan tampilan sesuai peran yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen panel verifikasi cuti atasan oleh HRD (LV-035)

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Menyediakan panel untuk aktor berposisi HRD yang menampilkan daftar pengajuan cuti dari atasan yang belum diverifikasi HRD (hrd_verifier_id masih kosong). HRD dapat memasukkan catatan (maksimal 300 karakter) dan memverifikasi pengajuan melalui pemanggilan verifyLeaveRequestHRD.

**Alasan:** Sesuai aktivitas baru 'Verifikasi cuti atasan' (C4) dan lane HRD (C5) pada BPMN di mana pengguna HRD memverifikasi cuti dengan catatan paling banyak 300 karakter.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onVerified }: LeaveHRDVerificationPanelProps) {
  const unverified = requests.filter((r) => !r.hrd_verifier_id && r.status === "SUBMITTED");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleVerify(requestId: string) {
    setError(null);
    setBusy(true);
    try {
      await verifyLeaveRequestHRD(actorId, requestId, notes[requestId] || "");
      onVerified();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal memverifikasi cuti.");
    } finally { setBusy(false); }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi Cuti Atasan (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti atasan yang menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <textarea maxLength={300} placeholder="Catatan HRD (maks 300 karakter)" value={notes[r.id] || ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
              <button type="button" disabled={busy} onClick={() => handleVerify(r.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar pengajuan cuti yang berstatus SUBMITTED dan belum diverifikasi HRD.
- Input teks catatan HRD dibatasi maksimal 300 karakter.
- Memanggil verifyLeaveRequestHRD dengan actorId, requestId, dan catatan verifikasi saat tombol ditekan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Tampilkan informasi verifikasi HRD dan atasan pengganti pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S7, S8

Memperbarui tabel daftar cuti untuk menyertakan keterangan status pengganti dan verifikasi HRD atau catatan HRD jika ada.

**Alasan:** Sesuai kebutuhan pengawasan status pengajuan cuti oleh karyawan maupun atasan pada langkah 'Lihat keputusan cuti' dan daftar pengajuan cuti.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                        {r.hrd_verified_at && <span className="leave-badge-hrd">HRD OK</span>}
                      </td>
                      <td className="leave-muted">
                        {r.reviewNote || (r.hrd_note ? `HRD: ${r.hrd_note}` : "—")}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Tabel LeaveList menampilkan indikator jika permohonan telah diverifikasi HRD.
- Kolom catatan memuat catatan HRD jika catatan review penolakan belum ada.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan gaya visual untuk badge HRD dan elemen form delegasi

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11, S12, S13

Menambahkan styling CSS untuk badge verifikasi HRD pada LeaveList dan jarak elemen form penunjukan delegasi sesuai desain token sistem yang ada.

**Alasan:** Menjaga konsistensi gaya visual aplikasi dengan token yang telah didefinisikan pada globals.css.

```css
.leave-badge-hrd {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 6px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-form select {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  font-family: var(--font-body);
  margin-bottom: var(--space);
}
```

**Kriteria penerimaan:**

- Badge HRD memiliki warna dan padding yang selaras dengan tema yang ada.
- Dropdown form delegasi tertata rapi sesuai layout leave-form.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Validasi pembuatan permintaan cuti untuk pemohon non-atasan (karyawan)

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Perbarui atau pastikan unit test TestNewRequestCountsDaysInclusive memvalidasi bahwa pembuatan pengajuan cuti oleh karyawan biasa (peran_pemohon RoleEmployee) berhasil mengembalikan status SUBMITTED dan field pemohon sesuai.

**Alasan:** Sesuai keputusan C1 [test.branches], cabang 'Tidak' dieksekusi ketika pemohon bukan atasan dan langsung menghasilkan permohonan berstatus SUBMITTED.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive lulus pengujian ketika employee memiliki RoleEmployee.
- Status hasil permintaan adalah StatusSubmitted dengan jumlah hari yang dihitung inklusif.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Uji cabang pengajuan cuti karyawan biasa pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi bahwa pengajuan cuti oleh karyawan biasa (e-rina) tersimpan dengan trace LV-001 dan siap untuk ditinjau tanpa langkah delegasi.

**Alasan:** Sesuai BPMN dan keputusan C1 [test.branches], alur cabang 'Tidak' langsung mengarah ke peninjauan cuti (R3 -> Tinjau permintaan cuti).

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti oleh karyawan e-rina menghasilkan satu event dengan TraceSubmit (LV-001).
- Data permintaan cuti tersimpan dengan status SUBMITTED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Uji pembuatan permohonan cuti oleh atasan di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Hapus atau perbarui TestOnlyEmployeesSubmit yang sebelumnya melarang manager mengajukan cuti, dan tambahkan TestNewRequestAllowsManager yang memvalidasi bahwa atasan (budi, RoleManager) diizinkan membuat permintaan cuti.

**Alasan:** Keputusan analis C2 [test.branches] menyatakan atasan juga boleh mengajukan cuti (peran_pemohon == 'atasan').

```go
func TestNewRequestAllowsManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti tahunan atasan", now)
	if err != nil {
		t.Fatalf("manager should be allowed to submit leave: %v", err)
	}
	if got.EmployeeID != budi.ID || got.Status != StatusSubmitted {
		t.Fatalf("unexpected leave request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan aktor RoleManager berhasil dibuat tanpa error ErrForbidden.
- Permintaan memiliki EmployeeID sesuai ID atasan dan status StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S18. Uji pengajuan cuti oleh atasan di application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Tambahkan pengujian TestSubmitByManager pada service_test.go untuk memvalidasi bahwa manajer (e-budi) berhasil mengajukan cuti melalui application service dan mencatat event TraceSubmit (LV-001).

**Alasan:** Sesuai keputusan C2 [test.branches], service harus mendukung pengajuan cuti oleh aktor dengan peran manager.

```go
func TestSubmitByManager(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-budi", input)
	if err != nil {
		t.Fatalf("unexpected error when manager submits: %v", err)
	}
	if got.EmployeeID != "e-budi" || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected manager request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service.Submit dengan actorID atasan (e-budi) mengembalikan permintaan cuti tanpa error.
- Event LV-001 tercatat di Store.Log.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Uji aturan penunjukan atasan pengganti pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S14

Tambahkan method uji TestAssignDelegate untuk memeriksa aturan delegasi: pemohon menunjuk atasan lain sebagai pengganti (berhasil mencatat trace LV-034), penolakan jika menunjuk diri sendiri (ErrSelfDelegation), dan penolakan jika delegat bukan manager (ErrNotManager).

**Alasan:** C3 [test.flow] menambahkan task Tunjuk atasan pengganti dengan aturan atasan menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```go
func TestAssignDelegate(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Sukses menunjuk manager lain
	err := svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-agus")
	if err != nil {
		t.Fatalf("assign delegate failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceDelegate {
		t.Fatalf("want trace LV-034, got %s", store.Log[len(store.Log)-1].Trace)
	}

	// Tolak jika menunjuk diri sendiri
	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-budi")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}

	// Tolak jika delegat bukan manager
	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-rina")
	if !errors.Is(err, domain.ErrNotManager) {
		t.Fatalf("want ErrNotManager, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- svc.AssignDelegate sukses mencatat trace TraceDelegate (LV-034) jika delegat adalah manager lain.
- svc.AssignDelegate mengembalikan ErrSelfDelegation jika delegat sama dengan pemohon.
- svc.AssignDelegate mengembalikan ErrNotManager jika delegat bukan RoleManager.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S20. Uji endpoint HTTP penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan TestAssignDelegateEndpoint pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/delegate dengan skenario sukses (200 OK) dan skenario penolakan delegasi diri sendiri atau payload kosong.

**Alasan:** Sesuai keputusan C3 [test.flow] untuk memvalidasi endpoint HTTP delegasi dan penanganan error domain.

```go
func TestAssignDelegateEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Sukses delegasi ke manager lain
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-agus"}`)
	if code != http.StatusOK || res["data"] != true {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}

	// Tolak delegasi diri sendiri (400 Bad Request)
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-budi", `{"delegate_id":"e-budi"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for self delegation, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST ke /api/v1/leave-requests/{id}/delegate mengembalikan 200 OK saat delegasi valid.
- POST mengembalikan 400 Bad Request saat mencoba mendelegasikan ke diri sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Uji komponen DelegateForm di antarmuka frontend

**CREATE** `frontend/features/leave/delegate-form.test.tsx` · `DelegateFormTest` · disimpulkan · 95%

Bergantung pada: S14

Buat unit test komponen DelegateForm untuk memastikan daftar atasan yang dapat dipilih tidak menyertakan pemohon sendiri, dan pemanggilan API assignDelegate dilakukan saat formulir disubmit.

**Alasan:** Sesuai keputusan C3 [test.ui], komponen UI penunjukan pengganti harus menguji apa yang ditampilkan dan dikirimkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DelegateForm } from "./delegate-form";

afterEach(() => vi.restoreAllMocks());

describe("DelegateForm", () => {
  const req: api.LeaveRequest = {
    id: "r1", employee_id: "e-budi", employee_name: "Budi",
    start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
    reason: "Cuti", status: "SUBMITTED", created_at: "2026-11-10T09:00:00Z"
  };
  const managers: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" },
  ];

  it("excludes the current actor from options and submits chosen delegate", async () => {
    const assignSpy = vi.spyOn(api, "assignDelegate").mockResolvedValue(true);
    const onAssigned = vi.fn();
    render(<DelegateForm actorId="e-budi" request={req} managers={managers} onAssigned={onAssigned} />);

    const options = screen.getAllByRole("option");
    expect(options.map(o => o.textContent)).not.toContain("Budi");
    expect(options.map(o => o.textContent)).toContain("Agus");

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-agus");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Pengganti" }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan atasan tidak memuat nama aktor pemohon.
- Submisi formulir memanggil assignDelegate dengan actorId, requestId, dan delegateId yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji verifikasi cuti atasan oleh HRD pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S14

Tambahkan method uji TestVerifyHRD pada service_test.go untuk memeriksa verifikasi HRD: berhasil dicatat dengan trace LV-035 jika aktor berkedudukan HRD, ditolak jika aktor bukan HRD (ErrForbidden), dan ditolak jika catatan melebihi 300 karakter (ErrNoteTooLong).

**Alasan:** C4 [test.flow] menambahkan task Verifikasi cuti atasan yang hanya boleh dilakukan HRD dengan catatan maksimal 300 karakter.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-budi", input)

	// Sukses verifikasi oleh HRD
	err := svc.VerifyHRD(context.Background(), "e-hrd", req.ID, "Catatan verifikasi disetujui")
	if err != nil {
		t.Fatalf("verify hrd failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace LV-035, got %s", store.Log[len(store.Log)-1].Trace)
	}

	// Gagal jika bukan HRD
	err = svc.VerifyHRD(context.Background(), "e-dimas", req.ID, "Bukan HRD")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Gagal jika catatan > 300 karakter
	longNote := strings.Repeat("a", 301)
	err = svc.VerifyHRD(context.Background(), "e-hrd", req.ID, longNote)
	if !errors.Is(err, domain.ErrNoteTooLong) {
		t.Fatalf("want ErrNoteTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- VerifyHRD sukses mencatat trace TraceVerifyHRD (LV-035) saat dipanggil oleh aktor HRD.
- VerifyHRD mengembalikan ErrForbidden jika aktor bukan HRD.
- VerifyHRD mengembalikan ErrNoteTooLong jika catatan melebihi 300 karakter.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S23. Uji endpoint HTTP verifikasi cuti atasan oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan TestVerifyHRDEndpoint pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hrd: respons sukses 200 OK untuk HRD, penolakan 403 Forbidden untuk non-HRD, dan 400 Bad Request jika catatan melebihi 300 karakter.

**Alasan:** Sesuai keputusan C4 [test.flow] untuk memverifikasi kontrak HTTP dan pemetaan error verifikasi HRD.

```go
func TestVerifyHRDEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Sukses HRD verifikasi
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"note":"Dokumen valid"}`)
	if code != http.StatusOK || res["data"] != true {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}

	// Non-HRD ditolak (403)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{"note":"ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK untuk aktor peran HRD.
- POST mengembalikan 403 Forbidden jika aktor bukan HRD.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Uji komponen panel verifikasi cuti atasan oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Buat file pengujian komponen LeaveHRDVerificationPanel untuk memastikan daftar cuti yang belum diverifikasi ditampilkan dengan benar, pembatasan panjang textarea catatan, serta pemanggilan verifyLeaveRequestHRD saat tombol verifikasi ditekan.

**Alasan:** Sesuai keputusan C4 [test.ui], menguji komponen panel verifikasi HRD terkait apa yang ditampilkan dan dikirimkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  const unverified: api.LeaveRequest = {
    id: "r1", employee_id: "e-budi", employee_name: "Budi",
    start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
    reason: "Cuti atasan", status: "SUBMITTED", created_at: "2026-11-10T09:00:00Z"
  };

  it("renders unverified requests and submits verification with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue(true);
    const onVerified = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-hrd" requests={[unverified]} onVerified={onVerified} />);

    expect(screen.getByText(/Budi/)).toBeInTheDocument();
    const textarea = screen.getByPlaceholderText(/Catatan HRD/i);
    await userEvent.type(textarea, "Disetujui oleh HRD");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r1", "Disetujui oleh HRD");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHRDVerificationPanel merender data pengajuan cuti yang belum diverifikasi.
- Pemanggilan verifikasi memanggil fungsi verifyLeaveRequestHRD dengan id aktor, id permohonan, dan catatan HRD.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Uji otorisasi dan isolasi tugas panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui leave-review-panel.test.tsx untuk memverifikasi bahwa panel persetujuan peninjauan cuti (LeaveReviewPanel) tetap dikhususkan untuk manajer dan tidak menampilkan pengajuan milik diri sendiri atau peran yang tidak berhak.

**Alasan:** Sesuai keputusan C5 [test.authz] untuk memverifikasi batasan otorisasi peran.

```tsx
describe("LeaveReviewPanel authorization and filtering", () => {
  it("lists only requests waiting and excludes manager's own request", () => {
    const requests = [
      base,
      { ...base, id: "r2", status: "APPROVED" as const },
      { ...base, id: "r3", employee_id: "e-budi" },
    ];
    render(<LeaveReviewPanel actorId="e-budi" requests={requests} onDecided={vi.fn()} />);

    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memfilter pengajuan milik sendiri (employee_id == actorId) dan pengajuan yang statusnya bukan menunggu.
- Hanya daftar yang relevan yang dirender.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' adalah default outcome otomatis berdasarkan evaluasi sistem terhadap peran pemohon (peran_pemohon != 'atasan'), sehingga tidak membutuhkan state guard terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem dari data pengguna/karyawan yang login, bukan merupakan pilihan input manual oleh pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload API baru untuk memilih cabang 'Tidak' karena keputusan percabangan ditentukan otomatis berdasarkan peran aktor pada sesi/data pemohon.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: tidak berlaku (Proyek belum memiliki layer state terpisah (state directory kosong), dan logika transisi ditangani langsung di domain/usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan atribut peran pemohon (peran_pemohon == 'atasan'), bukan opsi yang dipilih secara manual oleh pengguna pada UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Keputusan cabang tidak dikirimkan sebagai payload keputusan tersendiri oleh pengguna melalui API, melainkan dievaluasi dari profil/peran aktor yang melakukan pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S3, S5, S6)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S4, S5, S6)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S10, S13)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S24)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S25)

## Asumsi

- Pengajuan cuti oleh karyawan biasa tetap menghasilkan status awal SUBMITTED dan langsung dapat ditinjau oleh atasan seperti pada baseline.
- Nilai peran 'atasan' pada BPMN dipetakan langsung ke RoleManager ('manager') yang ada pada sistem saat ini.
- Bila pengaju cuti adalah atasan, permintaan akan berada dalam status persiapan/tunggu penunjukan dan verifikasi sebelum dilanjutkan ke peninjauan cuti.
- Atasan pengganti yang dipilih harus memiliki peran 'manager' di database.
- Form penunjukan atasan pengganti hanya muncul kepada atasan yang bersangkutan setelah cutinya diajukan.
- Peran HRD direpresentasikan sebagai 'hrd' di kolom role tabel employees.
- Verifikasi HRD berjalan paralel dengan penunjukan atasan pengganti pada pengajuan cuti yang diajukan oleh seorang atasan.
- Sistem menggunakan nilai role 'hrd' pada kolom role di tabel employees untuk merepresentasikan lane HRD.
- Aplikasi frontend menggunakan switcher aktor (X-Actor-Id) untuk memilih pengguna dan menentukan lane yang aktif berdasarkan role pengguna.

## Risiko

- Apakah pengajuan cuti oleh atasan menggunakan status status khusus (misalnya PENDING_PARALLEL) atau tetap SUBMITTED dengan guard join paralel dievaluasi dari keberadaan delegate_id dan hrd_verifier_id sebelum diizinkan masuk ke tahap Tinjau Permintaan Cuti?
- Apakah atasan pengganti yang ditunjuk harus memiliki role 'manager' atau bisa siapa saja selain dirinya sendiri? Implementasi db constraint saat ini memvalidasi foreign key ke tabel employees.
- Bagaimana urutan peninjauan LV-002 dieksekusi jika pemohon adalah atasan: apakah peninjau cuti adalah atasan pengganti yang ditunjuk (delegate_id) atau atasan lain yang berwenang? Saat ini aturan hanya mensyaratkan atasan tidak boleh meninjau permintaannya sendiri.
- BPMN memodelkan parallel split untuk 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' sebelum merge ke 'Tinjau permintaan cuti'. Jika pengajuan ditinjau sebelum kedua tugas selesai, apakah sistem perlu menolak (guard) peninjauan hingga kedua kolom terisi?
- Bagaimana jika seorang atasan yang mengajukan cuti tidak menunjuk atasan pengganti sebelum batas waktu tertentu? Apakah sistem memerlukan pembatalan otomatis atau tetap menunggu penunjukan tanpa batas waktu?
- Apakah pengajuan cuti oleh atasan baru dapat disetujui setelah kedua langkah (penunjukan delegasi dan verifikasi HRD) selesai, atau apakah peninjau cuti dapat menyetujui secara paralel sebelum verifikasi selesai? Pada implementasi pengujian diasumsikan penggabungan R2 menunggu keduanya selesai sesuai flow BPMN.
- Apakah pengajuan cuti oleh atasan memerlukan penolakan langsung di tingkat HRD pada aktivitas verifikasi cuti, ataukah HRD hanya dapat mencatat catatan verifikasi tanpa opsi menolak permohonan sebelum masuk ke peninjauan atasan pengganti?
- Jika pengajuan cuti diajukan oleh atasan namun tidak ada atasan lain yang tersedia dalam sistem untuk ditunjuk sebagai pengganti, alur paralel pengajuan akan terhenti (stuck). Perlu dipertimbangkan aturan bisnis di BPMN untuk penanganan ketiadaan atasan pengganti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::AssignDelegate`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRDVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::leave_request`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestAllowsManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitByManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignDelegate`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignDelegateEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 151758 tokens · 150 s
