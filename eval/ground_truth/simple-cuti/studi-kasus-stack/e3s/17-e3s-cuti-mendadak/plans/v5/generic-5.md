# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:26 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak dengan menambahkan cabang otomatis (kurang dari 3 hari), dua user task paralel bagi pemohon untuk mengisi alasan mendadak dan menunjuk rekan cadangan, serta sinkronisasi sebelum atasan dapat meninjau permohonan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian alasan mendadak dan penunjukan rekan cadangan harus diselesaikan sebelum status permohonan beralih ke 'Menunggu keputusan' bagi atasan, atau apakah keduanya dapat diisi bersamaan langsung pada form pengajuan awal?
- **Perlu dikonfirmasi**: Apakah rekan cadangan harus memiliki peran (role) tertentu (misalnya sesama 'employee') atau atasan/manager juga dapat ditunjuk sebagai rekan cadangan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S12 | S15, S16, S17 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S15, S16, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason dan backup_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru 000003_urgent_leave_details.up.sql untuk menambahkan kolom `urgent_reason` bertipe TEXT dengan batasan panjang maksimal 300 karakter (CHECK char_length(urgent_reason) <= 300) dan kolom `backup_employee_id` bertipe TEXT yang mereferensikan `employees(id)`. Tambahkan constraint CHECK agar `backup_employee_id` tidak sama dengan `employee_id` (rekan cadangan bukan pemohon).

**Alasan:** Sesuai aktivitas baru 'Tulis alasan cuti mendadak' (C3, LV-023) dan 'Tunjuk rekan cadangan' (C4), data alasan mendadak dan ID rekan cadangan harus disimpan di dalam relasi tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave_details.up.sql berhasil dieksekusi tanpa galat pada database postgres.
- Kolom urgent_reason menolak nilai teks yang memiliki panjang lebih dari 300 karakter.
- Kolom backup_employee_id memvalidasi relasi foreign key ke tabel employees dan menolak input yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom urgent_reason dan backup_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.down.sql` · disimpulkan · 95%

Buat migrasi down 000003_urgent_leave_details.down.sql untuk mencabut constraint check_backup_not_requester serta menghapus kolom backup_employee_id dan urgent_reason dari tabel leave_requests.

**Alasan:** Menjaga integritas rollback skema migrasi database sesuai konvensi migrations golang-migrate yang ada di repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan struktur leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store Create dan query penyimpan data untuk kolom urgent_reason dan backup_employee_id

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui method `Create` dan query terkait pada struct `Store` agar mengikutsertakan kolom `urgent_reason` dan `backup_employee_id` saat melakukan INSERT atau UPDATE permintaan cuti, serta scanning data yang membaca entitas LeaveRequest.

**Alasan:** Menghubungkan atribut baru domain LeaveRequest ke kolom yang baru ditambahkan pada migrasi database postgres.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.UrgentReason, req.BackupEmployeeID,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Method Create pada Store menyimpan field UrgentReason dan BackupEmployeeID ke database.
- Query membaca kembali nilai UrgentReason dan BackupEmployeeID tanpa merusak query scanning yang sudah ada.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas LeaveRequest dengan pengecekan kelengkapan cuti mendadak dan guard peninjauan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan field UrgentReason (*string) dan BackupEmployeeID (*string) pada LeaveRequest. Menambahkan konstanta error ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupMustBeOther, dan ErrUrgentDetailsIncomplete. Menambahkan konstanta trace TraceUrgentReason = "LV-023" dan TraceAssignBackup = "LV-024". Menambahkan method IsUrgent(now time.Time) bool yang mengevaluasi apakah StartDate kurang dari 3 hari dari pengajuan (now). Menambahkan method SetUrgentReason dan SetBackupEmployee yang memastikan hanya pemohon yang dapat mengisi, alasan wajib diisi & maks 300 karakter, dan rekan cadangan bukan pemohon. Memperbarui fungsi Decide agar memvalidasi guard: jika permohonan bersifat mendadak, permintaan tidak boleh ditinjau (mengembalikan ErrUrgentDetailsIncomplete) sebelum UrgentReason dan BackupEmployeeID keduanya telah terisi (memenuhi join/merge [R2]).

**Alasan:** Mengakomodasi percabangan XOR 'Cuti mendadak?' (C1, C2), pengisian alasan mendadak (C3), pemilihan rekan cadangan (C4), serta menegakkan guard pada merge [R2] sebelum 'Tinjau permintaan cuti' dapat dijalankan oleh atasan.

```go
var (
	ErrUrgentReasonRequired   = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong    = errors.New("urgent reason exceeds 300 characters")
	ErrBackupMustBeOther      = errors.New("backup employee must be another employee")
	ErrUrgentDetailsIncomplete = errors.New("urgent leave requires reason and backup before review")
)

const (
	TraceUrgentReason = "LV-023"
	TraceAssignBackup = "LV-024"
)

func (r LeaveRequest) IsUrgent(now time.Time) bool {
	// Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan
	startDateOnly := time.Date(r.StartDate.Year(), r.StartDate.Month(), r.StartDate.Day(), 0, 0, 0, 0, r.StartDate.Location())
	nowDateOnly := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	return startDateOnly.Sub(nowDateOnly) < 3*24*time.Hour
}

func (r *LeaveRequest) SetUrgentReason(actor Employee, reason string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return ErrUrgentReasonRequired
	}
	if len([]rune(reason)) > 300 {
		return ErrUrgentReasonTooLong
	}
	r.UrgentReason = &reason
	return nil
}

func (r *LeaveRequest) SetBackupEmployee(actor Employee, backupID string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if backupID == "" || backupID == r.EmployeeID {
		return ErrBackupMustBeOther
	}
	r.BackupEmployeeID = &backupID
	return nil
}
```

**Kriteria penerimaan:**

- IsUrgent menghasilkan true jika selisih StartDate dan now kurang dari 3 hari, dan false jika 3 hari atau lebih.
- SetUrgentReason menolak aktor selain pemohon (ErrForbidden), string kosong/spasi (ErrUrgentReasonRequired), atau teks > 300 karakter (ErrUrgentReasonTooLong).
- SetBackupEmployee menolak penunjukan diri sendiri atau string kosong (ErrBackupMustBeOther) dan selain pemohon (ErrForbidden).
- Decide menolak peninjauan jika IsUrgent(now) bernilai true tetapi UrgentReason == nil atau BackupEmployeeID == nil dengan mengembalikan ErrUrgentDetailsIncomplete.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Tambah method SubmitUrgentReason dan AssignBackup pada application.Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S3

Menambahkan method `SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error)` dan `AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) (domain.LeaveRequest, error)` pada struct `Service`. Method memeriksa aktor dan keberadaan permohonan cuti, memanggil validasi domain, lalu menyimpan pembaruan ke store dan mencatat event trace masing-masing (`TraceUrgentReason` / LV-023 dan `TraceAssignBackup` / LV-024).

**Alasan:** Menjalankan business logic usecase untuk aktivitas karyawan dalam mengisi alasan mendadak dan menunjuk rekan cadangan pada proses cuti mendadak.

```go
func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SetUrgentReason(actor, reason); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, req, domain.TraceUrgentReason); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SetBackupEmployee(actor, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, req, domain.TraceAssignBackup); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason memvalidasi alasan mendadak dan mencatat trace event LV-023.
- AssignBackup memvalidasi rekan cadangan dan mencatat trace event LV-024.
- Hanya pemohon cuti yang dapat memanggil SubmitUrgentReason dan AssignBackup pada permintaan tersebut.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Daftarkan endpoint HTTP dan mapping error untuk alasan cuti mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Mendaftarkan rute baru pada Handler.Register: `POST /api/v1/leave-requests/{id}/urgent-reason` yang dilayani oleh method `submitUrgentReason`, dan `POST /api/v1/leave-requests/{id}/backup` yang dilayani oleh `assignBackup`. Menambahkan mapping error pada slice `failures`: `domain.ErrUrgentReasonRequired` -> 422 (INVALID_URGENT_REASON), `domain.ErrUrgentReasonTooLong` -> 422 (URGENT_REASON_TOO_LONG), `domain.ErrBackupMustBeOther` -> 422 (INVALID_BACKUP_EMPLOYEE), dan `domain.ErrUrgentDetailsIncomplete` -> 422 (URGENT_DETAILS_INCOMPLETE).

**Alasan:** Menyediakan endpoint API REST dan translasi status HTTP / kode JSON problem yang konsisten dengan baseline aplikasi untuk langkah LV-023 dan LV-024.

```go
// Pada Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)

// Pada failures slice:
{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak wajib diisi."}},
{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
{domain.ErrBackupMustBeOther, http.StatusUnprocessableEntity, problem{"INVALID_BACKUP_EMPLOYEE", "Rekan cadangan harus karyawan lain, bukan pemohon."}},
{domain.ErrUrgentDetailsIncomplete, http.StatusUnprocessableEntity, problem{"URGENT_DETAILS_INCOMPLETE", "Permintaan cuti mendadak belum melengkapi alasan atau rekan cadangan."}},

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in struct{ Reason string `json:"reason"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in struct{ BackupEmployeeID string `json:"backupEmployeeId"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason memproses request dan mengembalikan 200 OK dengan entitas yang diperbarui.
- POST /api/v1/leave-requests/{id}/backup memproses request dan mengembalikan 200 OK dengan entitas yang diperbarui.
- Validasi domain yang gagal dipetakan ke HTTP status 422 dengan kode error yang tepat (INVALID_URGENT_REASON, URGENT_REASON_TOO_LONG, INVALID_BACKUP_EMPLOYEE, URGENT_DETAILS_INCOMPLETE).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui model LeaveRequest di frontend dan sediakan helper client submitUrgentReason & assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S4, S5

Menambahkan properti opsional `urgentReason?: string` dan `backupEmployeeId?: string` pada antarmuka type `LeaveRequest`. Mengekspor fungsi helper API `submitUrgentReason(actorId: string, requestId: string, reason: string): Promise<LeaveRequest>` dan `assignBackupEmployee(actorId: string, requestId: string, backupEmployeeId: string): Promise<LeaveRequest>`.

**Alasan:** Menghubungkan komponen form frontend React dengan endpoint API backend.

```ts
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
  urgentReason?: string;
  backupEmployeeId?: string;
}

/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, requestId: string, reason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, requestId: string, backupEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- Type LeaveRequest memuat field urgentReason dan backupEmployeeId opsional.
- submitUrgentReason mengirimkan request POST ke path /api/v1/leave-requests/:id/urgent-reason dengan payload { reason } dan header X-Actor-Id.
- assignBackupEmployee mengirimkan request POST ke path /api/v1/leave-requests/:id/backup dengan payload { backupEmployeeId } dan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen UrgentReasonForm untuk pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form React UrgentReasonForm yang menerima properti actorId, requestId, dan onSubmitted. Komponen menyediakan textarea dengan batasan maxLength 300 karakter untuk menginput alasan mendadak (LV-023), menghitung karakter yang diketik, memvalidasi bahwa input tidak boleh kosong sebelum mengirim, dan memanggil helper API submitUrgentReason(actorId, requestId, reason). Menampilkan pesan error dari APIError bila terjadi kegagalan dan mendisinfeksi tombol saat pengiriman berlangsung.

**Alasan:** Sesuai aktivitas BPMN C3 (LV-023: 'Tulis alasan cuti mendadak') dan catatan 'Alasan mendadak wajib diisi, paling banyak 300 karakter', formulir mandiri ini dibutuhkan agar pemohon dapat melengkapi alasan cuti mendadak pada jalur paralel [R1].

```tsx
import { useState, type FormEvent } from "react";
import { submitUrgentReason, APIError, type LeaveRequest } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (req: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onSubmitted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await submitUrgentReason(actorId, requestId, trimmed);
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan mendadak.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form leave-urgent-box" onSubmit={submit}>
      <h3>Tulis Alasan Cuti Mendadak</h3>
      <textarea maxLength={300} required rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Alasan mendadak (maks. 300 karakter)" />
      <span className="leave-muted leave-char-count">{reason.length}/300</span>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Kirim Alasan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- UrgentReasonForm merender textarea dengan batas maxLength 300 karakter dan penghitung karakter.
- Submit dicegah dan menampilkan pesan error jika kolom alasan kosong.
- submitUrgentReason dipanggil dengan teks alasan yang sudah di-trim saat tombol Kirim Alasan diklik.
- onSubmitted dieksekusi dengan entitas LeaveRequest yang diperbarui setelah pemanggilan API berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Perbarui LeaveWorkspace untuk menampilkan form alasan mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui LeaveWorkspace agar memeriksa permintaan cuti berstatus SUBMITTED milik pemohon yang bersifat mendadak (kurang dari 3 hari dari tanggal pengajuan/createdAt) dan belum lengkap (urgentReason belum ada atau backupEmployeeId belum ada). Menampilkan kontainer form mendadak dengan komponen UrgentReasonForm dan LeaveBackupForm sesuai kelengkapan masing-masing tugas paralel.

**Alasan:** Mengimplementasikan alur paralel [R1] di mana pemohon cuti mendadak perlu menyelesaikan 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' di workspace antarmuka pengguna.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupForm } from "./leave-backup-form";

// Di dalam LeaveWorkspace:
  const myPendingUrgent = requests.filter((r) => {
    if (r.employeeId !== actorId || r.status !== "SUBMITTED") return false;
    const start = new Date(r.startDate).getTime();
    const created = new Date(r.createdAt).getTime();
    const isUrgent = (start - created) < 3 * 24 * 60 * 60 * 1000;
    return isUrgent && (!r.urgentReason || !r.backupEmployeeId);
  });

  // Di dalam JSX area kerja pemohon:
  {myPendingUrgent.map((req) => (
    <section key={req.id} className="leave-urgent-actions" aria-label="Kelengkapan Cuti Mendadak">
      {!req.urgentReason && (
        <UrgentReasonForm actorId={actorId} requestId={req.id} onSubmitted={reload} />
      )}
      {!req.backupEmployeeId && (
        <LeaveBackupForm actorId={actorId} requestId={req.id} employees={employees} onAssigned={reload} />
      )}
    </section>
  ))}
```

**Kriteria penerimaan:**

- Formulir alasan mendadak muncul jika permohonan pemohon bersifat mendadak dan belum memiliki urgentReason.
- Formulir rekan cadangan muncul jika permohonan pemohon bersifat mendadak dan belum memiliki backupEmployeeId.
- Setelah pembaruan tersimpan, pemanggilan reload memperbarui state daftar dan menghilangkan form yang telah selesai diisi.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui LeaveList untuk menampilkan label alasan mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui tabel daftar cuti di LeaveList dengan menambahkan kolom atau tampilan rincian untuk alasan cuti mendadak (urgentReason) dan rekan cadangan (backupEmployeeId). Memberikan label indikator badge 'Cuti Mendadak' atau menampilkan teks alasan mendadak serta id rekan cadangan jika data tersebut terisi pada entitas LeaveRequest.

**Alasan:** Memenuhi checklist ui.status_label untuk C3 dan C4 agar data alasan cuti mendadak dan penunjukan rekan cadangan dapat dibaca oleh pemohon pada daftar 'Permintaan saya' (LV-005) serta oleh atasan pada peninjauan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Rincian Mendadak</th>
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
      <td>
        {r.urgentReason || r.backupEmployeeId ? (
          <div className="leave-urgent-meta">
            {r.urgentReason && <span className="leave-urgent-badge" title={r.urgentReason}>Mendadak: {r.urgentReason}</span>}
            {r.backupEmployeeId && <span className="leave-backup-badge">Cadangan: {r.backupEmployeeId}</span>}
          </div>
        ) : (
          <span className="leave-muted">—</span>
        )}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom rincian mendadak menampilkan alasan cuti mendadak jika r.urgentReason terisi.
- Kolom rincian mendadak menampilkan id rekan cadangan jika r.backupEmployeeId terisi.
- Menampilkan tanda strip ('—') bila permohonan merupakan cuti reguler atau belum memiliki rincian mendadak.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen LeaveBackupForm untuk pemilihan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form React LeaveBackupForm yang menerima properti actorId, requestId, employees, dan onAssigned. Menyediakan elemen select dropdown yang memfilter daftar rekan kerja sehingga pemohon (actorId) tidak muncul sebagai pilihan. Memvalidasi bahwa dropdown harus dipilih sebelum submit, dan memanggil helper API assignBackupEmployee(actorId, requestId, backupEmployeeId) untuk menunjuk rekan cadangan (LV-024). Menampilkan pesan error bila gagal serta menonaktifkan kontrol saat pengiriman.

**Alasan:** Sesuai aktivitas BPMN C4 (LV-024: 'Tunjuk rekan cadangan') dan catatan 'Rekan cadangan adalah karyawan lain, bukan pemohon', diperlukan formulir UI khusus untuk memilih rekan cadangan pada jalur paralel pengajuan mendadak.

```tsx
import { useState, type FormEvent } from "react";
import { assignBackupEmployee, APIError, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onAssigned: (req: LeaveRequest) => void;
}

export function LeaveBackupForm({ actorId, requestId, employees, onAssigned }: LeaveBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await assignBackupEmployee(actorId, requestId, backupId);
      onAssigned(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form leave-urgent-box" onSubmit={submit}>
      <h3>Tunjuk Rekan Cadangan</h3>
      <select value={backupId} onChange={(e) => setBackupId(e.target.value)} required>
        <option value="">-- Pilih Rekan Cadangan --</option>
        {candidates.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Tunjuk Rekan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pilihan karyawan mengecualikan nama pemohon saat ini (actorId).
- Form menolak submit dan menampilkan error jika belum ada rekan yang dipilih.
- assignBackupEmployee dipanggil dengan requestId dan backupEmployeeId yang dipilih saat formulir disubmit.
- onAssigned dipanggil dengan data LeaveRequest hasil kembalian backend.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S12. Tambah aturan CSS untuk form dan label cuti mendadak serta rekan cadangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Menambahkan kelas styling pada frontend/features/leave/leave.css untuk .leave-urgent-actions, .leave-urgent-box, .leave-char-count, .leave-urgent-meta, .leave-urgent-badge, dan .leave-backup-badge. Menggunakan token tema dan variabel CSS yang sudah tersedia seperti --color-surface, --color-line, --color-pending, --color-pending-bg, --radius, dan --space.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C3 (LV-023) dan C4 (LV-024) agar komponen form dan indikator badge tertata rapi serta konsisten dengan desain sistem yang ada.

```css
.leave-urgent-actions {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-bottom: var(--space);
}

.leave-urgent-box {
  border: 1px solid var(--color-line);
  border-left: 4px solid var(--color-pending);
}

.leave-char-count {
  display: block;
  font-size: 0.75rem;
  text-align: right;
  margin-top: -8px;
  margin-bottom: 8px;
}

.leave-urgent-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.8125rem;
}

.leave-urgent-badge {
  background: var(--color-pending-bg);
  color: var(--color-pending);
  padding: 2px 6px;
  border-radius: var(--radius);
  display: inline-block;
}

.leave-backup-badge {
  background: var(--color-page);
  color: var(--color-ink-muted);
  padding: 2px 6px;
  border-radius: var(--radius);
  display: inline-block;
}
```

**Kriteria penerimaan:**

- Kontainer .leave-urgent-actions menampilkan susunan kartu form mendadak dengan jarak konsisten.
- Badge .leave-urgent-badge dan .leave-backup-badge memiliki warna latar dan tipografi sesuai token CSS yang ada.
- Penghitung karakter .leave-char-count tampil di sudut kanan bawah textarea.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambah pengujian unit domain untuk penentuan kondisi cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan test case pada backend/internal/leave/domain/leave_request_test.go untuk menguji fungsi NewRequest atau method evaluasi cuti mendadak. Kasus uji mencakup pengajuan dengan tanggal mulai < 3 hari dari waktu pengajuan (mendadak bernilai true / cabang 'Mendadak') dan tanggal mulai >= 3 hari dari waktu pengajuan (mendadak bernilai false / cabang 'Tidak').

**Alasan:** Sesuai catatan BPMN pada keputusan XOR 'Cuti mendadak?': cuti tergolong mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan. Unit test domain memastikan evaluasi kondisi ini presisi.

```go
func TestNewRequestUrgentEvaluation(t *testing.T) {
	// Pengajuan now = 2026-11-10
	// Kasus 1: Mendadak (< 3 hari, mulai 2026-11-12)
	urgentReq, err := NewRequest(rina, day(12), day(13), "Mendadak sakit", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !urgentReq.IsUrgent(now) {
		t.Fatalf("expected urgent to be true")
	}

	// Kasus 2: Tidak mendadak (>= 3 hari, mulai 2026-11-13)
	normalReq, err := NewRequest(rina, day(13), day(15), "Acara terencana", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if normalReq.IsUrgent(now) {
		t.Fatalf("expected urgent to be false")
	}
}
```

**Kriteria penerimaan:**

- Test lulus saat tanggal mulai berjarak kurang dari 3 hari dan IsUrgent menghasilkan true
- Test lulus saat tanggal mulai berjarak 3 hari atau lebih dan IsUrgent menghasilkan false

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S14. Tambah pengujian usecase Service.Submit untuk percabangan pengajuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan pengujian pada service_test.go untuk memverifikasi eksekusi Service.Submit pada pengajuan mendadak dan non-mendadak, memastikan keduanya tersimpan dengan trace pengajuan yang benar (domain.TraceSubmit / LV-001) dan status awal domain.StatusSubmitted.

**Alasan:** Memastikan logika usecase Submit menyimpan permohonan ke dalam Store dan mencatat event trace pengajuan dengan tepat baik untuk kondisi mendadak maupun tidak mendadak.

```go
func TestSubmitStoresUrgentAndNonUrgentBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Kasus cuti non-mendadak (>= 3 hari)
	normalInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan terencana"}
	gotNormal, err := svc.Submit(context.Background(), "e-rina", normalInput)
	if err != nil || gotNormal.Status != domain.StatusSubmitted {
		t.Fatalf("normal submit failed: %v, %+v", err, gotNormal)
	}

	// Kasus cuti mendadak (< 3 hari dari sekarang)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Urusan darurat"}
	gotUrgent, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil || gotUrgent.Status != domain.StatusSubmitted {
		t.Fatalf("urgent submit failed: %v, %+v", err, gotUrgent)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak dan non-mendadak berhasil disimpan dengan status domain.StatusSubmitted
- Masing-masing pengajuan menghasilkan event trace domain.TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Tambah unit test service untuk pengisian alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menguji pemanggilan SubmitUrgentReason dan AssignBackup pada application.Service. Menutupi skenario sukses serta validasi penolakan saat: aktor bukan pemohon (ErrForbidden), alasan mendadak kosong (ErrUrgentReasonRequired), alasan mendadak lebih dari 300 karakter (ErrUrgentReasonTooLong), dan rekan cadangan adalah diri pemohon sendiri (ErrBackupMustBeOther). Memverifikasi pencatatan trace LV-023 dan LV-024.

**Alasan:** Menjamin pemenuhan checklist test.flow pada layer aplikasi usecase sesuai aturan bisnis diagram BPMN pada tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'.

```go
func TestUrgentReasonAndAssignBackupService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"})
	if err != nil { t.Fatalf("submit: %v", err) }

	// Submit alasan mendadak valid
	reason := "Keluarga sakit mendadak"
	updated, err := svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, reason)
	if err != nil || updated.UrgentReason == nil || *updated.UrgentReason != reason {
		t.Fatalf("submit urgent reason failed: %v", err)
	}

	// Penolakan jika rekan cadangan adalah pemohon sendiri
	_, err = svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrBackupMustBeOther) {
		t.Fatalf("want ErrBackupMustBeOther, got %v", err)
	}

	// Penunjukan rekan cadangan valid (e-dimas)
	updated, err = svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || updated.BackupEmployeeID == nil || *updated.BackupEmployeeID != "e-dimas" {
		t.Fatalf("assign backup failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason menyimpan alasan mendadak dan mencatat trace event domain.TraceUrgentReason
- AssignBackup menolak penunjukan diri sendiri dengan domain.ErrBackupMustBeOther
- AssignBackup dengan ID karyawan lain berhasil dan mencatat trace event domain.TraceAssignBackup
- Aktor bukan pemohon ditolak dengan domain.ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Tambah HTTP handler test untuk endpoint alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menguji endpoint HTTP 'POST /api/v1/leave-requests/{id}/urgent-reason' dan 'POST /api/v1/leave-requests/{id}/backup' pada backend/internal/leave/adapter/http/handler_test.go. Memverifikasi status HTTP 200 OK saat input valid, status 422 dengan kode 'INVALID_URGENT_REASON' saat alasan kosong, 'URGENT_REASON_TOO_LONG' saat alasan > 300 karakter, dan 'INVALID_BACKUP_EMPLOYEE' saat menunjuk diri sendiri, serta status 403 saat diakses oleh aktor yang tidak berwenang.

**Alasan:** Memastikan checklist test.flow terpenuhi untuk seluruh lapisan handler HTTP dan mapping error yang didefinisikan pada handler.go.

```go
func TestUrgentAndBackupEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Alasan mendadak kosong -> 422 INVALID_URGENT_REASON
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":""}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("want 422 INVALID_URGENT_REASON, got %d %v", code, res)
	}

	// Backup pemohon sendiri -> 422 INVALID_BACKUP_EMPLOYEE
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_BACKUP_EMPLOYEE" {
		t.Fatalf("want 422 INVALID_BACKUP_EMPLOYEE, got %d %v", code, res)
	}

	// Berhasil mengisi alasan mendadak dan rekan cadangan
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Urusan keluarga darurat"}`)
	if code != http.StatusOK { t.Fatalf("urgent-reason: want 200, got %d", code) }
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK { t.Fatalf("backup: want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- Mengembalikan status 422 INVALID_URGENT_REASON ketika alasan mendadak kosong
- Mengembalikan status 422 INVALID_BACKUP_EMPLOYEE ketika backup adalah pemohon sendiri
- Mengembalikan status 200 OK ketika alasan mendadak dan backup valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 95%

Bergantung pada: S12

Menambahkan test suite untuk komponen UrgentReasonForm menggunakan vitest dan @testing-library/react. Menguji validasi form (mencegah submit jika textarea kosong), pemanggilan fungsi API submitUrgentReason dengan parameter yang benar, penanganan pesan error dari APIError, serta disable button saat proses submit sedang berlangsung.

**Alasan:** Memenuhi checklist test.ui untuk komponen form pengisian alasan cuti mendadak baru.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("calls submitUrgentReason with trimmed text", async () => {
    const mockReq = { id: "r1", urgentReason: "Sakit mendadak" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(mockReq);
    const onSubmitted = vi.fn();

    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);
    const user = userEvent.setup();
    await user.type(screen.getByRole("textbox"), "Sakit mendadak");
    await user.click(screen.getByRole("button", { name: "Kirim Alasan" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Sakit mendadak");
    expect(onSubmitted).toHaveBeenCalledWith(mockReq);
  });

  it("shows error message if empty input is submitted", async () => {
    const submit = vi.spyOn(api, "submitUrgentReason");
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Kirim Alasan" }));

    expect(screen.getByText("Alasan cuti mendadak wajib diisi.")).toBeInTheDocument();
    expect(submit).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menolak pengiriman alasan kosong dan menampilkan teks pesan validasi
- Form memanggil submitUrgentReason dengan actorId, requestId, dan teks alasan saat input valid
- Callback onSubmitted dipanggil dengan data respons permintaan yang diperbarui

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S18. Buat unit test komponen LeaveBackupForm

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · `LeaveBackupFormTest` · disimpulkan · 95%

Bergantung pada: S12

Menambahkan test suite untuk komponen LeaveBackupForm menggunakan vitest dan @testing-library/react. Menguji penyaringan daftar karyawan (tidak memunculkan aktor pemohon di dropdown pilihan), penolakan submit jika dropdown belum dipilih, serta pemanggilan API assignBackupEmployee dengan argumen yang tepat saat form disubmit.

**Alasan:** Memenuhi checklist test.ui untuk interaksi dan validasi UI komponen penunjukan rekan cadangan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

afterEach(() => vi.restoreAllMocks());

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

describe("LeaveBackupForm", () => {
  it("excludes the actor from candidate dropdown list", () => {
    render(<LeaveBackupForm actorId="e-rina" requestId="r1" employees={employees} onAssigned={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
  });

  it("submits the chosen backup employee", async () => {
    const mockReq = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assign = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(mockReq);
    const onAssigned = vi.fn();

    render(<LeaveBackupForm actorId="e-rina" requestId="r1" employees={employees} onAssigned={onAssigned} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: "Tunjuk Rekan" }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalledWith(mockReq);
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak menampilkan nama pemohon sebagai pilihan rekan cadangan
- Form memanggil assignBackupEmployee saat pengguna memilih rekan dan menekan tombol submit
- Callback onAssigned dipanggil dengan data respons permintaan yang diperbarui

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan apakah cuti bersifat mendadak dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui pilihan manual pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau parameter API keputusan baru yang dikirim oleh pengguna karena penentuan kondisi mendadak dilakukan secara otomatis di backend.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan apakah cuti mendadak ('Mendadak' atau 'Tidak') dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan merupakan input/opsi manual dari pengguna pada UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Cabang XOR ini dievaluasi secara otomatis berdasarkan data tanggal pengajuan dan tanggal mulai, bukan payload keputusan manual yang dikirimkan melalui API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S18)

## Asumsi

- Perhitungan selisih 3 hari antara tanggal pengajuan dan tanggal mulai dihitung berbasis tanggal kalender (date diff) terhadap waktu pengajuan (CreatedAt).
- Perhitungan selisih 3 hari antara tanggal mulai dan tanggal pengajuan menggunakan selisih hari kalender murni (start_date - created_at >= 3 hari).
- Pengisian alasan cuti mendadak hanya dapat dilakukan oleh karyawan pemilik permohonan cuti (pemohon).
- Pengisian alasan mendadak dilakukan setelah pengajuan awal dibuat (sebagai bagian dari cabang paralel pengajuan cuti mendadak).
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil menggunakan endpoint GET /api/v1/employees yang sudah tersedia.

## Risiko

- Apakah pengisian alasan mendadak dan penunjukan rekan cadangan dapat dilakukan secara bertahap saat status permintaan masih berupa DRAFT/SUBMITTED, atau apakah pengajuan cuti mendadak wajib mengisi kedua data tersebut sebelum beralih ke peninjauan?
- Kapan join gateway [R2] menandai status permintaan siap ditinjau Atasan (misalnya transisi ke status siap ditinjau hanya jika kedua task cabang paralel selesai) belum dinyatakan secara eksplisit dalam enum status terpisah pada BPMN.
- Bila karyawan tidak pernah mengisi alasan cuti mendadak atau rekan cadangan, apakah ada batas waktu (timeout) sebelum pengajuan dibatalkan atau dapat di-override oleh atasan.
- Jika zona waktu browser dan backend berbeda dalam menghitung selisih 3 hari untuk penentuan cuti mendadak, apakah patokan batas waktu dihitung murni berdasarkan tanggal kalender (YYYY-MM-DD) atau durasi tepat 72 jam sejak waktu pembuatan pengajuan?
- Jika nama lengkap rekan cadangan tidak disertakan dalam relasi payload API leave-requests, LeaveList hanya akan menampilkan backupEmployeeId; pertimbangkan apakah backend perlu menyertakan backupEmployeeName di masa mendatang.
- Jika data karyawan (daftar rekan) belum dimuat dengan lengkap di antarmuka, pemilihan rekan cadangan dapat terhambat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitUrgentReason`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentEvaluation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitStoresUrgentAndNonUrgentBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUrgentReasonAndAssignBackupService`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUrgentAndBackupEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 139341 tokens · 148 s
