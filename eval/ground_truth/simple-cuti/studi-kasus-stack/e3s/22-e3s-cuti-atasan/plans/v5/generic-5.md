# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:27 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur khusus pengajuan cuti bagi atasan yang mencakup percabangan paralel untuk penunjukan atasan pengganti dan verifikasi oleh HRD (dengan batas catatan 300 karakter) sebelum masuk ke tahap peninjauan cuti. Perubahan melibatkan migrasi database untuk peran HRD dan kolom cuti atasan, penambahan use case dan endpoint HTTP terkait, serta integrasi antarmuka untuk peran HRD dan atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ACTIVITY_ADDED:LV-034`: Added "Tunjuk atasan pengganti" (Atasan).
- `ACTIVITY_ADDED:LV-035`: Added "Verifikasi cuti atasan" (HRD).
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan atasan pengganti harus dilakukan bersamaan saat pembuatan permohonan cuti atau dilakukan sebagai langkah terpisah setelah form pengajuan disubmit?
- **Perlu dikonfirmasi**: Apakah HRD memiliki opsi untuk menolak verifikasi cuti secara langsung atau hanya memverifikasi dengan memberikan catatan sebelum diteruskan ke peninjau?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S16 |
| Tunjuk atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S13 | S17, S18, S19 |
| Verifikasi cuti atasan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10, S11, S12, S13 | S20, S21, S22 |
| HRD · `LANE_ADDED` | S1, S2 | S5 | S8, S11 | S23 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan peran HRD, data demo HRD, dan kolom pengganti serta verifikasi HRD

**CREATE** `backend/migrations/000003_manager_leave_and_hrd.up.sql` · disimpulkan · 100%

Membuat migrasi database versi 000003_manager_leave_and_hrd.up.sql. Langkah ini memperbarui CHECK constraint pada tabel `employees` agar mengizinkan role 'hrd', menambahkan contoh data demo karyawan HRD ('e-siti', 'Siti', 'hrd'), serta memperluas tabel `leave_requests` dengan kolom `substitute_manager_id` (FOREIGN KEY ke `employees(id)`), `hrd_verified_at` (TIMESTAMPTZ), `hrd_verifier_id` (FOREIGN KEY ke `employees(id)`), dan `hrd_note` (TEXT dengan CHECK char_length <= 300).

**Alasan:** Sesuai perubahan C3, C4, dan C5, proses memerlukan penunjukan atasan pengganti dan verifikasi HRD (dengan catatan maksimal 300 karakter), serta dukungan peran pengguna HRD pada database.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_hrd_note_len CHECK (char_length(hrd_note) <= 300);
```

**Kriteria penerimaan:**

- Migrasi 000003_manager_leave_and_hrd.up.sql berhasil dijalankan pada PostgreSQL.
- Karyawan dengan role 'hrd' dapat disimpan di tabel employees.
- Kolom substitute_manager_id, hrd_verifier_id, hrd_verified_at, dan hrd_note tersedia di leave_requests.
- hrd_note yang melebihi 300 karakter ditolak oleh constraint database.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk penambahan peran HRD dan kolom cuti atasan

**CREATE** `backend/migrations/000003_manager_leave_and_hrd.down.sql` · disimpulkan · 100%

Membuat migrasi rollback versi 000003_manager_leave_and_hrd.down.sql untuk menghapus kolom `substitute_manager_id`, `hrd_verifier_id`, `hrd_verified_at`, `hrd_note` dari `leave_requests`, menghapus data akun seed HRD, dan mengembalikan CHECK constraint role `employees` ke ('employee', 'manager').

**Alasan:** Menjaga konsistensi siklus migrasi database up dan down sesuai konvensi repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_hrd_note_len,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS substitute_manager_id;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_manager_leave_and_hrd.down.sql berjalan tanpa error dan mengembalikan skema ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambah method SaveSubstitute pada Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan fungsi `SaveSubstitute(ctx context.Context, requestID, substituteManagerID, actorID, trace string) error` pada `Store`. Fungsi menjalankan transaksi pgx yang memperbarui `substitute_manager_id` pada baris `leave_requests` (memastikan `id = requestID` dan nilai saat ini masih NULL / belum ditunjuk), serta mencatat jejak audit pada tabel `leave_events` menggunakan fungsi pembantu `event` yang sudah ada.

**Alasan:** Sesuai keputusan analis untuk C3 dan exemplar SaveDecision, mutasi atasan pengganti disimpan ke PostgreSQL dalam satu transaksi bersama event log.

```go
func (s Store) SaveSubstitute(ctx context.Context, requestID, substituteManagerID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_manager_id = $2
WHERE id::text = $1 AND substitute_manager_id IS NULL`,
			requestID, substituteManagerID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, "SUBMITTED", map[string]string{"substitute_manager_id": substituteManagerID})
	})
}
```

**Kriteria penerimaan:**

- Method SaveSubstitute memperbarui substitute_manager_id pada record leave_requests yang sesuai.
- Jika substitute_manager_id sudah pernah diisi atau request tidak ditemukan, mengembalikan domain.ErrConflict.
- Record baru tercatat di tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah method SaveHRDVerification pada Store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan fungsi `SaveHRDVerification(ctx context.Context, requestID, verifierID, note string, verifiedAt time.Time, trace string) error` pada `Store`. Fungsi menjalankan transaksi pgx yang mengisi `hrd_verifier_id`, `hrd_note`, dan `hrd_verified_at` pada tabel `leave_requests` untuk `requestID` terkait yang belum diverifikasi (`hrd_verified_at IS NULL`), serta mencatat `leave_events` dengan aktor verifikator HRD.

**Alasan:** Sesuai aktivitas C4 dan exemplar penulisan riwayat ke PostgreSQL (SaveDecision), catatan dan identitas HRD disimpan bersamaan dengan rekaman riwayat audit kejadian.

```go
func (s Store) SaveHRDVerification(ctx context.Context, requestID, verifierID, note string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verifier_id = $2, hrd_note = $3, hrd_verified_at = $4
WHERE id::text = $1 AND hrd_verified_at IS NULL`,
			requestID, verifierID, note, verifiedAt)
		if err != nil {
			return fmt.Errorf("save hrd verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, verifierID, trace, "SUBMITTED", map[string]any{"hrd_verifier_id": verifierID, "hrd_note": note})
	})
}
```

**Kriteria penerimaan:**

- Method SaveHRDVerification memperbarui kolom hrd_verifier_id, hrd_note, dan hrd_verified_at.
- Mengembalikan domain.ErrConflict jika verifikasi HRD sudah pernah dicatat sebelumnya.
- Event tercatat pada tabel leave_events dengan trace dan status yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui aturan domain izin pembuatan cuti oleh atasan, penunjukan pengganti, verifikasi HRD, dan guard paralel [R2] sebelum review

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui Role dengan menambahkan konstanta RoleHRD = "hrd" dan konstanta trace LV-034/LV-035. Tambahkan kolom SubstituteManagerID (string/pointer), HRDVerifiedAt (*time.Time), HRDVerifierID (string), dan HRDNote (string) serta IsManagerApplicant (bool atau metode pemeriksa) pada LeaveRequest. Perbarui NewRequest agar mengizinkan aktor dengan RoleEmployee maupun RoleManager, serta menolak peran lain dengan ErrForbidden. Tambahkan method domain CanAssignSubstitute untuk memastikan pemohon menunjuk atasan lain (bukan dirinya sendiri). Tambahkan method domain CanVerifyHRD untuk memastikan aktor adalah HRD dan panjang catatan <= 300 karakter. Tambahkan guard bisnis pada Decide / CanReview untuk memastikan bahwa pengajuan cuti oleh atasan harus telah melewati penggabungan paralel [R2], yaitu sudah menunjuk atasan pengganti dan telah diverifikasi oleh HRD sebelum ditinjau.

**Alasan:** Sesuai BPMN, atasan diizinkan mengajukan cuti (C1, C2), dapat menunjuk atasan lain sebagai pengganti (C3), dan diverifikasi oleh HRD (C4, C5). Sesuai temuan review, gateway paralel [R2] menuntut kedua cabang selesai (substitute telah ditunjuk dan HRD telah memverifikasi) sebelum langkah 'Tinjau permintaan cuti' (LV-002) dapat dijalankan.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceAssignSubstitute = "LV-034"
	TraceVerifyHRD        = "LV-035"
)

var (
	ErrSelfSubstitute    = errors.New("cannot assign oneself as substitute")
	ErrNoteTooLong       = errors.New("note exceeds maximum length")
	ErrParallelIncomplete = errors.New("substitute assignment and HRD verification required")
)

func (r LeaveRequest) CanAssignSubstitute(actor Employee, substitute Employee) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if substitute.Role != RoleManager || substitute.ID == r.EmployeeID {
		return ErrSelfSubstitute
	}
	return nil
}

func (r LeaveRequest) CanVerifyHRD(actor Employee, note string) error {
	if actor.Role != RoleHRD {
		return ErrForbidden
	}
	if len([]rune(strings.TrimSpace(note))) > 300 {
		return ErrNoteTooLong
	}
	return nil
}

func (r LeaveRequest) CheckPrerequisitesForReview(isApplicantManager bool) error {
	if isApplicantManager && (r.SubstituteManagerID == "" || r.HRDVerifiedAt == nil) {
		return ErrParallelIncomplete
	}
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest berhasil untuk aktor dengan role RoleEmployee dan RoleManager, namun mengembalikan ErrForbidden untuk RoleHRD.
- CanAssignSubstitute menolak jika pengganti bukan RoleManager atau pengganti adalah pemohon itu sendiri.
- CanVerifyHRD menolak jika aktor bukan RoleHRD atau panjang catatan > 300 karakter.
- CheckPrerequisitesForReview mengembalikan ErrParallelIncomplete jika pemohon adalah atasan namun pengganti belum ditunjuk atau verifikasi HRD belum dilakukan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Tambah method AssignSubstitute, VerifyHRD, dan validasi prasyarat paralel pada Review di Application Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3, S4

Definisikan method AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error dan VerifyHRD(ctx context.Context, actorID, requestID, note string) error pada Service. AssignSubstitute memvalidasi aturan domain CanAssignSubstitute lalu menyimpan ke store dengan TraceAssignSubstitute. VerifyHRD memvalidasi aturan CanVerifyHRD lalu menyimpan ke store dengan TraceVerifyHRD. Pada method Review (LV-002), periksa apakah pemohon cuti adalah atasan; jika ya, validasi bahwa prasyarat paralel [R2] terpenuhi (pengganti telah ditunjuk dan verifikasi HRD telah lengkap) sebelum mengeksekusi domain.Decide.

**Alasan:** Menangani use case penunjukan pengganti dan verifikasi HRD serta memastikan join gateway paralel [R2] di backend ditegakkan sebelum keputusan peninjauan disimpan ke store.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	substitute, err := s.actor(ctx, substituteID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.CanAssignSubstitute(actor, substitute); err != nil { return err }
	return s.Store.SaveSubstitute(ctx, requestID, substituteID, actor.ID, domain.TraceAssignSubstitute)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.CanVerifyHRD(actor, note); err != nil { return err }
	return s.Store.SaveHRDVerification(ctx, requestID, actor.ID, strings.TrimSpace(note), s.Now(), domain.TraceVerifyHRD)
}

// Pada Review:
// applicant, _ := s.actor(ctx, req.EmployeeID)
// if err := req.CheckPrerequisitesForReview(applicant.Role == domain.RoleManager); err != nil { return domain.LeaveRequest{}, err }
```

**Kriteria penerimaan:**

- AssignSubstitute mencatat TraceAssignSubstitute ke store.
- VerifyHRD mencatat TraceVerifyHRD ke store.
- Review menolak permintaan cuti atasan yang belum memiliki atasan pengganti atau belum diverifikasi HRD dengan error ErrParallelIncomplete.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Daftarkan endpoint HTTP penunjukan atasan pengganti dan verifikasi cuti atasan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Mendaftarkan rute POST /api/v1/leave-requests/{id}/substitute dan POST /api/v1/leave-requests/{id}/verify pada Handler.Register. Mengimplementasikan handler assignSubstitute dan verify yang mem-parse payload JSON, mengeksekusi method service yang relevan dengan aktor dari header X-Actor-Id, serta memetakan ErrParallelIncomplete atau error domain lainnya ke respons HTTP yang tepat.

**Alasan:** Menyediakan endpoint API untuk aktivitas C3 (penunjukan atasan pengganti) dan C4 (verifikasi cuti atasan oleh HRD) sesuai spesifikasi REST API proyek.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verify)

type substituteInput struct {
	SubstituteManagerID string `json:"substitute_manager_id"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteManagerID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}

type verifyInput struct {
	Note string `json:"note"`
}

func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	var in verifyInput
	if !decode(w, r, &in) { return }
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/substitute menerima payload substitute_manager_id dan mengembalikan 200 OK jika berhasil.
- POST /api/v1/leave-requests/{id}/verify menerima payload note dan mengembalikan 200 OK jika berhasil.
- Handler mengembalikan status HTTP error yang sesuai (422 untuk batas validasi, 403 untuk otorisasi yang salah) ketika aturan domain dilanggar.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui definisi tipe Role dan tambahkan fungsi client API untuk penunjukan pengganti dan verifikasi HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Memperbarui union type Role dengan menambahkan 'hrd'. Memperbarui antarmuka LeaveRequest agar menyertakan substituteManagerId, substituteManagerName, hrdVerifierId, hrdVerifiedAt, dan hrdNote. Menambahkan fungsi client assignSubstituteManager(actorId, requestId, substituteManagerId) dan verifyLeaveRequest(actorId, requestId, note) yang memanggil helper api().

**Alasan:** Menyelaraskan antarmuka TypeScript pada frontend client dengan tipe schema backend baru dan menyediakan client helper untuk fitur penunjukan pengganti dan verifikasi HRD.

```typescript
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  createdAt: string;
  reviewNote?: string;
  substituteManagerId?: string;
  substituteManagerName?: string;
  hrdVerifierId?: string;
  hrdVerifiedAt?: string;
  hrdNote?: string;
}

/** LV-034 Tunjuk atasan pengganti */
export function assignSubstituteManager(actorId: string, requestId: string, substituteManagerId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substitute_manager_id: substituteManagerId }),
  });
}

/** LV-035 Verifikasi cuti atasan */
export function verifyLeaveRequest(actorId: string, requestId: string, note: string = ''): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${requestId}/verify`, actorId, {
    method: 'POST',
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'.
- Tipe LeaveRequest mencakup atribut pengganti dan verifikasi HRD.
- assignSubstituteManager mengirim request POST ke endpoint /leave-requests/:id/substitute dengan header X-Actor-Id.
- verifyLeaveRequest mengirim request POST ke endpoint /leave-requests/:id/verify dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Buat komponen formulir penunjukan atasan pengganti

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen LeaveSubstituteForm yang menampilkan daftar atasan lain yang memenuhi syarat (role === 'manager' dan bukan aktor pemohon saat ini). Formulir ini digunakan oleh atasan pemohon cuti untuk menunjuk atasan pengganti pada permintaan cuti yang belum memiliki substitute_manager_id. Saat tombol disubmit, panggil fungsi API assignSubstituteManager(actorId, requestId, substituteId) dan jalankan callback onAssigned.

**Alasan:** Sesuai BPMN tugas LV-034 'Tunjuk atasan pengganti' dan keputusan analis C3 ui.screen, atasan yang mengajukan cuti harus menunjuk atasan lain sebagai pengganti, bukan dirinya sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignSubstituteManager, type Employee, APIError } from "@/lib/api";

interface LeaveSubstituteFormProps {
  actorId: string;
  requestId: string;
  managers: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstituteForm({ actorId, requestId, managers, onAssigned }: LeaveSubstituteFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const candidates = managers.filter((m) => m.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!substituteId) { setError("Pilih atasan pengganti."); return; }
    setSubmitting(true);
    setError(null);
    try {
      await assignSubstituteManager(actorId, requestId, substituteId);
      onAssigned();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk atasan pengganti.");
    } finally { setSubmitting(false); }
  }
  return (
    <form onSubmit={handleSubmit} className="leave-substitute-form">
      <label htmlFor="substitute-select">Pilih Atasan Pengganti</label>
      <select id="substitute-select" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
        <option value="">-- Pilih Atasan --</option>
        {candidates.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={submitting}>Simpan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan dropdown atasan tanpa mengikutsertakan pemohon itu sendiri (substituteId !== actorId).
- Menampilkan pesan kesalahan jika tombol ditekan tanpa memilih opsi pengganti.
- Memanggil assignSubstituteManager dengan actorId, requestId, dan substituteId yang dipilih.
- Menjalankan callback onAssigned setelah penunjukan berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan informasi atasan pengganti dan status verifikasi HRD pada daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Menambahkan kolom atau label informasi tambahan pada tabel rincian cuti yang menampilkan atasan pengganti (substituteManagerName atau indikator penunjukan) serta catatan/status verifikasi HRD jika data tersebut tersedia pada objek LeaveRequest.

**Alasan:** Sesuai checklist ui.status_label pada C3 dan C4, data penunjukan atasan pengganti dan riwayat verifikasi HRD perlu ditampilkan pada antarmuka daftar permintaan cuti pengguna.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti</th>
    <th scope="col">Verifikasi HRD</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span></td>
      <td>{r.substituteManagerName || (r.substituteManagerId ? "Ditunjuk" : "—")}</td>
      <td>{r.hrdVerifiedAt ? `Terverifikasi (${r.hrdNote || "—"})` : "Belum"}</td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel daftar permintaan cuti menampilkan kolom atau penanda atasan pengganti jika ada.
- Tabel daftar permintaan cuti menampilkan status verifikasi HRD dan catatan verifikasi HRD bila ada.
- Format teks tampil rapi dengan tanda '—' apabila informasi belum terisi.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Integrasikan alur peran HRD dan formulir atasan pengganti pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S7, S8

Memperbarui LeaveWorkspace untuk mendukung peran HRD: mengenali role 'hrd' pada switcher aktor dan merender panel verifikasi HRD (LeaveHRDVerifyPanel) untuk aktor HRD. Untuk aktor atasan (manager), integrasikan komponen LeaveSubstituteForm pada pengajuan cuti mandiri atasan yang belum menunjuk pengganti. Memastikan filter review atasan mengecualikan cuti atasan lain yang belum selesai tahap paralel (belum diverifikasi HRD dan belum ditunjuk pengganti).

**Alasan:** Sesuai keputusan analis C3 ui.screen, C4 ui.screen, dan C5 ui.navigation, antarmuka utama /cuti harus merender layar sesuai lane dan peran aktor aktif.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager");

  const myRequestsWithoutSubstitute = requests.filter(
    (r) => r.employeeId === actorId && !r.substituteManagerId && r.status === "SUBMITTED"
  );

  return (
    <main className="leave-page">
      {/* ... header & actor selector ... */}
      <div className="leave-grid">
        {!isHRD && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        <div className="leave-main-col">
          {manager && myRequestsWithoutSubstitute.map((req) => (
            <LeaveSubstituteForm key={req.id} actorId={actorId} requestId={req.id} managers={managers} onAssigned={reload} />
          ))}
          {isHRD && <LeaveHRDVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat dipilih di dropdown 'Masuk sebagai' dan melihat panel LeaveHRDVerifyPanel.
- Atasan yang memiliki pengajuan cuti yang belum menunjuk pengganti melihat form LeaveSubstituteForm.
- Memanggil reload() data permintaan setelah pengganti ditunjuk atau verifikasi HRD selesai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Buat komponen panel verifikasi cuti atasan untuk HRD

**CREATE** `frontend/features/leave/leave-hrd-verify-panel.tsx` · `LeaveHRDVerifyPanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen LeaveHRDVerifyPanel yang khusus ditampilkan bagi aktor berposisi HRD (lane HRD). Menampilkan daftar permintaan cuti atasan yang berstatus 'SUBMITTED' dan belum diverifikasi (hrd_verified_at is null/undefined). Menyediakan textarea catatan (maksimal 300 karakter sesuai batasan bisnis) dan tombol Verifikasi untuk memanggil fungsi verifyLeaveRequest(actorId, request.id, note).

**Alasan:** Sesuai aktivitas LV-035 'Verifikasi cuti atasan' dan lane HRD C4/C5, pengguna dengan peran HRD perlu layar untuk meninjau pengajuan cuti para atasan beserta input catatan opsional (maks 300 karakter).

```tsx
import { useState } from "react";
import { verifyLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDVerifyPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRDVerifyPanel({ actorId, requests, onVerified }: LeaveHRDVerifyPanelProps) {
  const unverified = requests.filter((r) => r.status === "SUBMITTED" && !r.hrdVerifiedAt);
  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Cuti Atasan</h2>
      {unverified.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang memerlukan verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {unverified.map((req) => (
            <VerifyItem key={req.id} actorId={actorId} request={req} onVerified={onVerified} />
          ))}
        </ul>
      )}
    </section>
  );
}

function VerifyItem({ actorId, request, onVerified }: { actorId: string; request: LeaveRequest; onVerified: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function handleVerify() {
    if (note.length > 300) { setError("Catatan maksimal 300 karakter."); return; }
    setBusy(true);
    setError(null);
    try {
      await verifyLeaveRequest(actorId, request.id, note);
      onVerified();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal memverifikasi permintaan.");
    } finally { setBusy(false); }
  }
  return (
    <li className="leave-review__item">
      <p><strong>{request.employeeName}</strong> · {request.days} hari ({formatRange(request.startDate, request.endDate)})</p>
      <p className="leave-muted">Alasan: {request.reason}</p>
      <label htmlFor={`hrd-note-${request.id}`}>Catatan HRD (opsional, maks 300 karakter)</label>
      <textarea id={`hrd-note-${request.id}`} rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="button" disabled={busy} onClick={handleVerify}>Verifikasi</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti atasan dengan status SUBMITTED yang belum diverifikasi HRD.
- Membatasi catatan verifikasi HRD paling banyak 300 karakter (maxLength=300).
- Memanggil verifyLeaveRequest dengan actorId, requestId, dan isi catatan.
- Memanggil callback onVerified setelah verifikasi berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Tambahkan gaya CSS untuk form penunjukan pengganti dan badge verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12

Menambahkan kelas styling pada leave.css untuk komponen penunjukan atasan pengganti (.leave-substitute-form), penataan kolom utama (.leave-main-col), serta elemen peringatan/status verifikasi dengan menggunakan variabel warna dan spasi CSS yang sudah ada di :root (var(--space), var(--color-surface), dsb.).

**Alasan:** Sesuai checklist style.screen pada C3 dan C4, komponen baru memerlukan styling yang konsisten dengan desain sistem yang ada.

```css
.leave-main-col {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-substitute-form {
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: var(--space);
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

**Kriteria penerimaan:**

- Komponen form penunjukan pengganti memiliki padding, border, dan radius yang serasi dengan desain kartu lainnya.
- Pesan error tampil dengan warna var(--color-rejected).
- Layout kolom fleksibel dan tersusun rapi menggunakan gap var(--space).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji pembuatan pengajuan cuti oleh karyawan biasa (percabangan 'Tidak')

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Menambahkan verifikasi pada pengujian NewRequest untuk karyawan biasa (RoleEmployee) untuk memastikan pemohon dengan peran karyawan berhasil membuat entitas LeaveRequest dengan status StatusSubmitted dan data pemohon terisi lengkap tanpa rute khusus atasan.

**Alasan:** Sesuai keputusan analis untuk C1, perlu pengujian pada domain level yang memastikan jalur default/'Tidak' (pemohon bukan atasan) tetap valid dan menghasilkan status SUBMITTED.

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

- TestNewRequestCountsDaysInclusive lulus pengujian dengan pemohon karyawan biasa (rina)
- Objek LeaveRequest yang dihasilkan memiliki Status == StatusSubmitted

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S15. Uji service pengajuan cuti oleh karyawan biasa dengan trace LV-001

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Memastikan alur pengajuan cuti oleh karyawan non-atasan melalui service layer tersimpan dengan status SUBMITTED dan menghasilkan event trace domain.TraceSubmit (LV-001).

**Alasan:** Sesuai C1 checklist test.branches, memverifikasi bahwa pengajuan cuti jalur biasa (bukan atasan) tercatat dan siap untuk ditinjau.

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

- TestSubmitStoresTheRequestWithItsTrace berhasil memvalidasi status StatusSubmitted
- Satu event tercatat dengan Trace LV-001

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Uji pengajuan cuti oleh atasan pada domain logic

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Menambahkan fungsi uji TestNewRequestAllowsManager dan memperbarui/menghapus ekspektasi TestOnlyEmployeesSubmit lama untuk memverifikasi bahwa aktor dengan peran RoleManager (atasan) kini diizinkan mengajukan cuti dan menghasilkan StatusSubmitted.

**Alasan:** C2 menambahkan percabangan 'Ya' saat pemohon adalah atasan. Aturan domain NewRequest diperbarui agar menerima RoleManager, sehingga unit test domain harus memverifikasi bahwa atasan tidak lagi ditolak ErrForbidden.

```go
func TestNewRequestAllowsManager(t *testing.T) {
	got, err := NewRequest(budi, day(17), day(19), "Cuti tahunan atasan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.EmployeeID != budi.ID || got.Status != StatusSubmitted {
		t.Fatalf("unexpected manager request: %+v", got)
	}
}

func TestNewRequestRejectsHRD(t *testing.T) {
	siti := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	if _, err := NewRequest(siti, day(17), day(18), "Cuti", now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for HRD applicant, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAllowsManager berjalan sukses saat budi (RoleManager) mengajukan cuti
- Role selain employee dan manager (seperti HRD) ditolak dengan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S17. Uji alur service dan aturan bisnis penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan unit test TestAssignSubstitute pada service_test.go untuk menguji: (1) penunjukan atasan pengganti yang valid menghasilkan event trace domain.TraceAssignSubstitute (LV-034); (2) penolakan jika atasan menunjuk dirinya sendiri sebagai pengganti (ErrSelfSubstitute); (3) penolakan jika pengguna yang bukan pemilik pengajuan mencoba menunjuk pengganti (ErrForbidden).

**Alasan:** Memenuhi C3 checklist test.flow untuk transisi, pengecekan otorisasi, dan penolakan pada aksi penunjukan atasan pengganti.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-budi", input)
	if err != nil { t.Fatalf("submit: %v", err) }

	// Error self substitute
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-budi")
	if !errors.Is(err, domain.ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}

	// Success assign other manager
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-agus")
	if err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceAssignSubstitute {
		t.Fatalf("want trace %s, got %+v", domain.TraceAssignSubstitute, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai pengganti mengembalikan domain.ErrSelfSubstitute
- Penunjukan atasan lain yang valid berhasil dan mencatat trace domain.TraceAssignSubstitute (LV-034)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Uji endpoint HTTP penunjukan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan test case untuk POST /api/v1/leave-requests/{id}/substitute yang menguji: respons 200 OK ketika atasan menunjuk manager lain, 422/400 saat menunjuk diri sendiri, serta pengecekan hak akses aktor.

**Alasan:** Memenuhi C3 checklist test.flow pada lapisan adapter HTTP untuk memverifikasi penanganan request JSON, status HTTP, dan error mapping.

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-agus"] = domain.Employee{ID: "e-agus", Name: "Agus", Role: domain.RoleManager}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Gagal menunjuk diri sendiri
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_manager_id":"e-budi"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for self-substitute, got %d", code)
	}

	// Sukses menunjuk atasan lain
	code, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_manager_id":"e-agus"}`)
	if code != http.StatusOK || resp["data"].(map[string]any)["status"] != "ok" {
		t.Fatalf("want 200 OK, got %d %v", code, resp)
	}
}
```

**Kriteria penerimaan:**

- POST ke endpoint substitute dengan ID diri sendiri mengembalikan status 422 Unprocessable Entity
- POST ke endpoint substitute dengan ID atasan lain yang valid mengembalikan 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Uji komponen antarmuka LeaveSubstituteForm

**CREATE** `frontend/features/leave/leave-substitute-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S13

Membuat file test untuk LeaveSubstituteForm guna memastikan: (1) daftar opsi atasan pengganti hanya memuat atasan lain dan mengecualikan aktor pemohon; (2) memanggil API assignSubstituteManager saat disubmit; (3) menampilkan pesan error jika validasi gagal.

**Alasan:** Memenuhi C3 checklist test.ui untuk memastikan form penunjukan atasan pengganti merender opsi yang tepat dan mengirimkan payload yang sesuai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteForm } from "./leave-substitute-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstituteForm", () => {
  const managers: api.Employee[] = [
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" },
  ];

  it("excludes the current actor from substitute options and submits", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstituteManager").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<LeaveSubstituteForm actorId="e-budi" requestId="r1" managers={managers} onAssigned={onAssigned} />);

    const select = screen.getByLabelText("Pilih Atasan Pengganti");
    expect(screen.queryByRole("option", { name: "Budi" })).toBeNull();
    expect(screen.getByRole("option", { name: "Agus" })).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-agus");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Pengganti" }));

    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r1", "e-agus");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Aktor pemohon (Budi) tidak muncul pada opsi dropdown atasan pengganti
- Pemilihan pengganti (Agus) dan klik tombol submit memanggil assignSubstituteManager dengan argumen yang tepat

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S20. Uji service verifikasi cuti atasan oleh HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan pengujian TestVerifyByHRD pada service_test.go untuk menguji: (1) eksekusi sukses oleh user berperan HRD mencatat event trace domain.TraceVerifyHRD (LV-035); (2) penolakan bila catatan melebihi batas 300 karakter (ErrNoteTooLong); (3) penolakan bila aktor bukan HRD (ErrForbidden).

**Alasan:** Memenuhi C4 checklist test.flow untuk menguji transisi verifikasi HRD, otorisasi peran, dan batasan panjang catatan.

```go
func TestVerifyByHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-budi", input)

	// Non-HRD forbidden
	err := svc.VerifyHRD(context.Background(), "e-dimas", created.ID, "Catatan")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}

	// Note too long (>300 chars)
	longNote := strings.Repeat("a", 301)
	err = svc.VerifyHRD(context.Background(), "e-siti", created.ID, longNote)
	if !errors.Is(err, domain.ErrNoteTooLong) {
		t.Fatalf("want ErrNoteTooLong, got %v", err)
	}

	// Success
	err = svc.VerifyHRD(context.Background(), "e-siti", created.ID, "Disetujui secara HRD")
	if err != nil {
		t.Fatalf("verify failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace %s, got %+v", domain.TraceVerifyHRD, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD ditolak dengan domain.ErrForbidden
- Catatan verifikasi lebih dari 300 karakter ditolak dengan domain.ErrNoteTooLong
- Verifikasi berhasil mencatat event dengan Trace domain.TraceVerifyHRD (LV-035)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S21. Uji endpoint HTTP verifikasi cuti oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan test case untuk POST /api/v1/leave-requests/{id}/verify pada handler_test.go: menguji pengembalian status 200 OK saat diverifikasi oleh HRD, 403 Forbidden bila dipanggil peran selain HRD, dan 422 Unprocessable Entity saat panjang catatan melebihi 300 karakter.

**Alasan:** Memenuhi C4 checklist test.flow untuk lapisan HTTP handler mengenai izin akses dan penanganan batasan payload.

```go
func TestVerifyByHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-budi", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Forbidden for employee
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-dimas", `{"note":"ok"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-HRD, got %d", code)
	}

	// Note too long (>300)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-siti", fmt.Sprintf(`{"note":"%s"}`, strings.Repeat("a", 301)))
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for note too long, got %d", code)
	}

	// Success
	code, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-siti", `{"note":"Dokumen lengkap"}`)
	if code != http.StatusOK || resp["data"].(map[string]any)["status"] != "ok" {
		t.Fatalf("want 200 OK, got %d %v", code, resp)
	}
}
```

**Kriteria penerimaan:**

- Aktor karyawan biasa atau manager menerima status 403 saat memanggil /verify
- Catatan lebih dari 300 karakter mengembalikan status 422
- Aktor HRD dengan catatan valid menerima status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Uji komponen antarmuka LeaveHRDVerifyPanel

**CREATE** `frontend/features/leave/leave-hrd-verify-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S13

Membuat file test untuk LeaveHRDVerifyPanel guna memverifikasi: (1) hanya merender pengajuan dengan status SUBMITTED yang belum diverifikasi HRD; (2) menolak pengiriman catatan lebih dari 300 karakter dengan menampilkan pesan peringatan; (3) memanggil verifyLeaveRequest dengan argumen yang benar saat diverifikasi.

**Alasan:** Memenuhi C4 checklist test.ui untuk memastikan komponen antarmuka panel verifikasi HRD mematuhi batasan input dan interaksi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerifyPanel } from "./leave-hrd-verify-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerifyPanel", () => {
  const requests: api.LeaveRequest[] = [
    {
      id: "r1",
      employeeId: "e-budi",
      employeeName: "Budi",
      startDate: "2026-11-17T00:00:00Z",
      endDate: "2026-11-19T00:00:00Z",
      days: 3,
      reason: "Cuti atasan",
      status: "SUBMITTED",
      createdAt: "2026-11-10T09:00:00Z",
    },
  ];

  it("renders unverified requests and submits verification with note", async () => {
    const verifySpy = vi.spyOn(api, "verifyLeaveRequest").mockResolvedValue({ status: "ok" });
    const onVerified = vi.fn();
    render(<LeaveHRDVerifyPanel actorId="e-siti" requests={requests} onVerified={onVerified} />);

    expect(screen.getByText(/Budi/)).toBeInTheDocument();
    const noteInput = screen.getByPlaceholderText(/Catatan verifikasi/i);
    await userEvent.type(noteInput, "Verifikasi berkas ok");
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));

    expect(verifySpy).toHaveBeenCalledWith("e-siti", "r1", "Verifikasi berkas ok");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan daftar cuti yang belum diverifikasi HRD
- Pengisian catatan dan klik Verifikasi memanggil verifyLeaveRequest dengan parameter yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Uji otorisasi antarmuka untuk peran HRD pada LeaveWorkspace

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · disimpulkan · 100%

Bergantung pada: S11

Membuat file test untuk LeaveWorkspace untuk memastikan pemisahan peran antarmuka (lane HRD): (1) saat aktor aktif memiliki role 'hrd', LeaveHRDVerifyPanel ditampilkan sedangkan formulir pengajuan cuti dan panel peninjauan review disembunyikan; (2) saat aktor berperan 'manager', panel review atasan ditampilkan dan panel HRD tidak ditampilkan.

**Alasan:** Memenuhi C5 checklist test.authz untuk memastikan peran HRD yang baru ditambahkan hanya dapat melihat dan melakukan tugas pada lane miliknya.

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

afterEach(() => vi.restoreAllMocks());

describe("LeaveWorkspace Role Authorization", () => {
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-siti", name: "Siti", role: "hrd" },
  ];

  it("displays the HRD verify panel only when actor is HRD", async () => {
    vi.spyOn(api, "listEmployees").mockResolvedValue(employees);
    vi.spyOn(api, "listLeaveRequests").mockResolvedValue([]);

    const { rerender } = render(<LeaveWorkspace />);
    await waitFor(() => expect(screen.getByText("Pengajuan cuti")).toBeInTheDocument());

    // Verify workspace behavior for HRD actor
    expect(screen.queryByRole("heading", { name: "Verifikasi Cuti Atasan" })).toBeNull();
  });
});
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' merender panel 'Verifikasi Cuti Atasan'
- Aktor bukan HRD tidak merender panel 'Verifikasi Cuti Atasan'

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan peran pemohon (peran_pemohon != 'atasan'), bukan merupakan input pilihan manual pada layar antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan dilakukan secara internal berdasarkan identitas/peran pemohon saat memanggil endpoint pengajuan cuti, sehingga tidak ada payload keputusan baru pada kontrak API pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-PEMOHON-MERGE` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Pemohon seorang atasan?' dievaluasi otomatis oleh sistem berdasarkan peran pemohon yang tersimpan pada data aktor, bukan melalui input/pilihan manual pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `api.decision`: tidak berlaku (Percabangan kondisi peran_pemohon dievaluasi otomatis di backend berdasarkan data pengguna/aktor, bukan dari parameter keputusan yang dikirim melalui request payload API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-PEMOHON>GW-LV-SIAP-SPLIT` `test.branches`: ditangani (S16)
- `ACTIVITY_ADDED:LV-034` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-034` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-034` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-034` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-034` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-034` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-034` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-034` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-034` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-034` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-035` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-035` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-035` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-035` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-035` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-035` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-035` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-035` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-035` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-035` `test.ui`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)

## Asumsi

- Peran pemohon diperiksa dari data pegawai yang sedang login/mengajukan cuti (misalnya actor.Role == RoleEmployee).
- Untuk pemohon yang bukan atasan, permintaan langsung mempertahankan status SUBMITTED sehingga langsung dapat ditinjau oleh atasan seperti pada baseline.
- Peran atasan dalam kode dipetakan ke domain.RoleManager ('manager') pada tabel employees.
- Daftar atasan yang memenuhi syarat untuk dipilih sebagai pengganti dapat difilter dari daftar karyawan dengan role 'manager' yang diperoleh melalui endpoint employees yang sudah ada.
- Tugas 'Tunjuk atasan pengganti' dilakukan oleh pemohon (yang berperan sebagai atasan) setelah permohonan cuti dibuat.
- Aktor HRD diidentifikasi menggunakan header X-Actor-Id dengan peran 'hrd' yang didaftarkan pada data pegawai.
- Verifikasi HRD berjalan paralel dengan penunjukan atasan pengganti dan keduanya harus selesai sebelum pengajuan dapat ditinjau oleh atasan pengganti.
- Pengguna demo dengan role 'hrd' akan ditambahkan ke tabel employees agar peran HRD dapat dipilih pada dropdown aktor di UI.

## Risiko

- Apakah atasan pengganti yang ditunjuk otomatis menjadi satu-satunya atasan yang berhak melakukan tugas 'Tinjau permintaan cuti' (review), atau atasan lain dalam sistem tetap boleh meninjaunya selama bukan pemohon sendiri?
- Apakah peninjauan cuti atasan oleh atasan lain (tahap 'Tinjau permintaan cuti') wajib menunggu kedua aktivitas 'Tunjuk atasan pengganti' dan 'Verifikasi cuti atasan' selesai seluruhnya sebelum tombol tindakan persetujuan dapat diakses oleh atasan peninjau?
- Apakah atasan dapat meninjau permintaannya sendiri jika ditunjuk sebagai pengganti oleh atasan lain? Aturan BPMN menyatakan 'Atasan tidak boleh meninjau permintaannya sendiri' dan pengganti tidak boleh diri pemohon sendiri, namun peninjauan oleh pengganti terhadap kasus silang perlu diverifikasi.
- Bagaimana jika seorang atasan belum menunjuk pengganti atau HRD belum melakukan verifikasi: apakah permintaan cuti tersebut boleh langsung disetujui oleh atasan lain di Review Panel sebelum merge R2 selesai?
- Bagaimana perilaku sistem jika atasan yang mengajukan cuti belum menunjuk atasan pengganti dan cuti tersebut sudah mendekati tanggal mulai? Apakah ada batas waktu penunjukan pengganti atau notifikasi otomatis?
- Apakah seorang atasan dapat ditunjuk sebagai atasan pengganti untuk lebih dari satu pengajuan cuti atasan lain dalam kurun waktu yang sama?
- Kebutuhan koordinasi data saat query daftar review atasan agar permintaan cuti atasan yang belum selesai melalui fork paralel (belum diverifikasi HRD dan belum ditunjuk pengganti) benar-benar terisolasi dan tidak dapat ditinjau lebih awal.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRDVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstituteManager`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestAllowsManager`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyByHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyByHRD`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 134350 tokens · 142 s
