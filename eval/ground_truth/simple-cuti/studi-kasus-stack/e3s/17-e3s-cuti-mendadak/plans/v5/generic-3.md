# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:22 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan cuti mendadak (< 3 hari dari pengajuan) beserta dua tugas paralel pelengkapnya: pengisian alasan cuti mendadak (maksimal 300 karakter) dan penunjukan rekan cadangan (selain pemohon). Perubahan mencakup migrasi database, model domain dan validasi use case, endpoint HTTP, komponen antarmuka pengguna formulir cuti mendadak, serta unit/komponen test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada BPMN, alur penggabungan paralel [R2] mengharuskan kedua tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' selesai sebelum permintaan cuti dapat ditinjau oleh Atasan pada tahap 'Tinjau permintaan cuti'. Rencana implementasi tidak memiliki mekanisme atau guard status (pada domain/usecase/state) untuk mencegah Atasan meninjau atau menyetujui pengajuan cuti mendadak yang belum melengkapi alasan maupun rekan cadangan.
- **Perlu dikonfirmasi**: Apakah penulisan alasan mendadak dan penunjukan rekan cadangan dapat diisi bersamaan dalam satu langkah UI atau harus diselesaikan sebagai langkah terpisah di workspace pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S13, S14 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S12 | S14, S15, S16, S17 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S14, S15, S16, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason dan backup_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.up.sql` · disimpulkan · 100%

Menambahkan kolom `urgent_reason` dengan batasan panjang antara 1 sampai 300 karakter (bila terisi), kolom `backup_employee_id` yang mereferensikan tabel `employees(id)`, serta CHECK constraint `chk_backup_not_requester` untuk memastikan rekan cadangan bukan merupakan pemohon sendiri.

**Alasan:** Sesuai spesifikasi BPMN dan kontrak analisis, aktivitas baru 'Tulis alasan cuti mendadak' (C3) membutuhkan penyimpanan alasan mendadak maksimal 300 karakter, dan 'Tunjuk rekan cadangan' (C4) membutuhkan relasi foreign key ke karyawan rekan cadangan selain pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan ke leave_requests.
- Constraint panjang urgent_reason menolak string lebih dari 300 karakter.
- Constraint chk_backup_not_requester menolak input jika backup_employee_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom cuti mendadak

**CREATE** `backend/migrations/000003_urgent_leave_details.down.sql` · disimpulkan · 100%

Menghapus constraint `chk_backup_not_requester`, kolom `backup_employee_id`, dan kolom `urgent_reason` dari tabel `leave_requests` saat migrasi dibatalkan.

**Alasan:** Menjaga skrip migrasi reversibel sesuai konvensi project file up/down migration.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan tanpa error dan menghapus kolom urgent_reason serta backup_employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Simpan urgent_reason dan backup_employee_id saat Create, serta tambahkan SaveUrgentReason dan SaveBackupEmployee

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui `Store.Create` agar melakukan insert untuk kolom `urgent_reason` dan `backup_employee_id`. Tambahkan implementasi method `SaveUrgentReason(ctx context.Context, id, reason string) error` dan `SaveBackupEmployee(ctx context.Context, id, backupID string) error` pada `Store` yang mengeksekusi UPDATE dan mencatat riwayat event.

**Alasan:** Lapisan application service memanggil `Store.SaveUrgentReason` dan `Store.SaveBackupEmployee` untuk memperbarui pengajuan cuti secara terpisah pada aktivitas C3 dan C4.

```go
func (s Store) SaveUrgentReason(ctx context.Context, id, reason string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = $2
WHERE id::text = $1 AND status = 'SUBMITTED'`, id, reason)
		if err != nil {
			return fmt.Errorf("save urgent reason: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}

func (s Store) SaveBackupEmployee(ctx context.Context, id, backupID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2
WHERE id::text = $1 AND status = 'SUBMITTED'`, id, backupID)
		if err != nil {
			return fmt.Errorf("save backup employee: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Store.SaveUrgentReason berhasil mengupdate kolom urgent_reason saat pengajuan masih berstatus SUBMITTED.
- Store.SaveBackupEmployee berhasil mengupdate kolom backup_employee_id saat pengajuan masih berstatus SUBMITTED.
- Jika pengajuan tidak ditemukan atau status bukan SUBMITTED, mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan evaluasi cuti mendadak dan metode domain alasan serta rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui domain LeaveRequest dengan menambahkan field UrgentReason, BackupEmployeeID, dan IsUrgent (atau pengecekan IsUrgentLeave). Pada NewRequest, lakukan pengecekan apakah tanggal mulai kurang dari 3 hari setelah tanggal pengajuan (now). Tambahkan method domain SetUrgentReason(reason string, actor Employee) dengan validasi wajib diisi dan maksimal 300 karakter, serta AssignBackupColleague(backupID string, actor Employee) dengan validasi bahwa backupID bukan pemohon sendiri dan actor adalah pemohon. Definisikan error domain terkait: ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupCannotBeSelf.

**Alasan:** Sesuai keputusan analisis untuk C1, C2, C3, dan C4, evaluasi XOR gateway Cuti Mendadak dilakukan secara otomatis di backend berdasarkan perbandingan tanggal pengajuan dan tanggal mulai (< 3 hari). Domain model juga membutuhkan validasi invariant untuk alasan cuti mendadak (1-300 karakter) dan penunjukan rekan cadangan yang bukan diri sendiri.

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupCannotBeSelf   = errors.New("backup colleague cannot be the requester")
)

func IsUrgentLeave(start, now time.Time) bool {
	target := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, start.Location())
	curr := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	return target.Sub(curr) < 3*24*time.Hour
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
	r.UrgentReason = reason
	return nil
}

func (r *LeaveRequest) AssignBackup(actor Employee, backupID string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if backupID == "" || backupID == r.EmployeeID {
		return ErrBackupCannotBeSelf
	}
	r.BackupEmployeeID = backupID
	return nil
}
```

**Kriteria penerimaan:**

- IsUrgentLeave mengembalikan true jika selisih tanggal mulai dengan now kurang dari 3 hari kalender.
- SetUrgentReason menolak alasan kosong dengan ErrUrgentReasonRequired dan panjang > 300 karakter dengan ErrUrgentReasonTooLong.
- AssignBackup menolak penunjukan diri sendiri dengan ErrBackupCannotBeSelf.
- Hanya pemilik pengajuan (actor.ID == r.EmployeeID) yang dapat mengisi alasan cuti mendadak dan menunjuk rekan cadangan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Implementasikan service method SubmitUrgentReason dan AssignBackupColleague

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store bila diperlukan atau gunakan store method untuk update detail cuti mendadak. Tambahkan method SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) dan AssignBackupColleague(ctx context.Context, actorID, requestID, backupEmployeeID string) (domain.LeaveRequest, error) pada Service. Kedua method memuat aktor dan pengajuan cuti, memanggil method domain terkait, lalu menyimpan perubahannya.

**Alasan:** Sesuai keputusan analisis usecase untuk C3 dan C4, usecase handler diperlukan untuk mengorkestrasi pembaruan alasan cuti mendadak dan rekan cadangan oleh pemohon cuti.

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
	if err := s.Store.SaveUrgentReason(ctx, req.ID, req.UrgentReason); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) AssignBackupColleague(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// pastikan backup employee terdaftar
	if _, err := s.Store.Employee(ctx, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.AssignBackup(actor, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveBackupEmployee(ctx, req.ID, req.BackupEmployeeID); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason memvalidasi aktor dan mencatat alasan cuti mendadak untuk pengajuan terkait.
- AssignBackupColleague memverifikasi keberadaan rekan cadangan di Store dan mencegah pemohon memilih dirinya sendiri.
- Kedua service method mengembalikan domain.ErrForbidden jika actorID bukan pemohon dari requestID tersebut.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Daftarkan endpoint HTTP dan handler untuk alasan cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan rute HTTP POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup-colleague pada Handler.Register. Buat fungsi submitUrgentReason dan assignBackupColleague untuk mem-parsing request body JSON, memanggil s.Service, dan memetakan error domain baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupCannotBeSelf) ke HTTP status (400 Bad Request) pada pemetaan failures.

**Alasan:** Sesuai keputusan arsitektur dan analis API untuk C3 dan C4, HTTP adapter mengekspos endpoint pembaruan data cuti mendadak beserta penanganan error JSON.

```go
type urgentReasonInput struct {
	Reason string `json:"reason"`
}

type backupColleagueInput struct {
	BackupEmployeeID string `json:"backupEmployeeId"`
}

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in urgentReasonInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) assignBackupColleague(w http.ResponseWriter, r *http.Request) {
	var in backupColleagueInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.AssignBackupColleague(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason menerima JSON { "reason": string } dan mengembalikan 200 OK dengan data permintaan yang diperbarui.
- POST /api/v1/leave-requests/{id}/backup-colleague menerima JSON { "backupEmployeeId": string } dan mengembalikan 200 OK.
- Validasi input yang melanggar batasan (alasan kosong / > 300 karakter, atau rekan adalah pemohon) mengembalikan HTTP 400 Bad Request dengan kode kesalahan yang jelas.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client frontend untuk alasan cuti mendadak dan rekan cadangan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Tambahkan fungsi submitUrgentReason(actorId: string, requestId: string, reason: string): Promise<LeaveRequest> dan assignBackupColleague(actorId: string, requestId: string, backupEmployeeId: string): Promise<LeaveRequest> di frontend/lib/api.ts menggunakan fungsi pembantu api<LeaveRequest>.

**Alasan:** Klien frontend membutuhkan fungsi SDK pemanggil API untuk aktivitas user task 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'.

```tsx
/** Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, requestId: string, reason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** Tunjuk rekan cadangan */
export function assignBackupColleague(actorId: string, requestId: string, backupEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/backup-colleague`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason memanggil POST /api/v1/leave-requests/{requestId}/urgent-reason dengan payload reason.
- assignBackupColleague memanggil POST /api/v1/leave-requests/{requestId}/backup-colleague dengan payload backupEmployeeId.
- Mengembalikan Promise<LeaveRequest> yang sesuai dan melempar APIError jika backend mengembalikan error status.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen UrgentReasonForm untuk pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen form React yang memungkinkan Karyawan (pemohon) mengisi alasan cuti mendadak. Form memvalidasi bahwa teks alasan wajib diisi dan maksimal 300 karakter (menggunakan atribut maxLength={300} serta validasi state string length). Memanggil submitUrgentReason(actorId, requestId, reason) pada saat form dikirimkan, menangani tampilan pesan kesalahan dari APIError, dan memicu callback onCompleted ketika alasan berhasil disimpan.

**Alasan:** Sesuai aktivitas baru C3 'Tulis alasan cuti mendadak' dengan catatan 'Alasan mendadak wajib diisi, paling banyak 300 karakter'.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { submitUrgentReason, APIError, LeaveRequest } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onCompleted: (updated: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onCompleted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan cuti mendadak maksimal 300 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await submitUrgentReason(actorId, requestId, trimmed);
      onCompleted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Tulis alasan cuti mendadak</h3>
      <label>
        Alasan mendadak (maks. 300 karakter)
        <textarea rows={3} maxLength={300} required value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>Simpan Alasan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen UrgentReasonForm menampilkan textarea dengan batasan 300 karakter
- Form menolak pengiriman bila alasan kosong atau hanya spasi
- Memanggil submitUrgentReason dan onCompleted saat pengisian berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Integrasikan form tugas cuti mendadak ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Memodifikasi LeaveWorkspace untuk menampilkan form tugas pelengkap cuti mendadak (UrgentReasonForm jika r.urgentReason belum ada, dan LeaveBackupAssignmentForm jika r.backupEmployeeId belum ada) pada pengajuan berstatus mendadak milik aktor (r.employeeId === actorId && r.isUrgent && r.status === 'SUBMITTED'). Meneruskan fungsi reload ke callback onCompleted agar workspace memuat pembaruan status.

**Alasan:** Sesuai alur paralel BPMN R1 di mana pemohon cuti mendadak harus menulis alasan cuti mendadak dan menunjuk rekan cadangan.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupAssignmentForm } from "./leave-backup-assignment-form";

// Di dalam komponen LeaveWorkspace:
const pendingTasks = requests.filter(
  (r) => r.employeeId === actorId && r.status === "SUBMITTED" && r.isUrgent && (!r.urgentReason || !r.backupEmployeeId)
);

// Pada kolom formulir sisi karyawan:
{pendingTasks.map((req) => (
  <div key={req.id} className="leave-urgent-tasks">
    <p className="leave-urgent-title">Lengkapi pengajuan cuti mendadak ({formatRange(req.startDate, req.endDate)})</p>
    {!req.urgentReason && (
      <UrgentReasonForm actorId={actorId} requestId={req.id} onCompleted={reload} />
    )}
    {!req.backupEmployeeId && (
      <LeaveBackupAssignmentForm actorId={actorId} requestId={req.id} employees={employees} onCompleted={reload} />
    )}
  </div>
))}
```

**Kriteria penerimaan:**

- Form pengisian alasan mendadak tampil jika urgentReason belum diisi pada cuti mendadak
- Form penunjukan rekan cadangan tampil jika backupEmployeeId belum diisi pada cuti mendadak
- Form hilang atau tersembunyi setelah data berhasil diisi dan reload selesai

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan indikator cuti mendadak dan info rekan cadangan pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Memodifikasi LeaveList untuk menampilkan indikator cuti mendadak (label/tag 'Mendadak') serta informasi rekan cadangan (jika terisi) dan alasan mendadak pada baris tabel pengajuan cuti.

**Alasan:** Sesuai kebutuhan tampilan catatan dan status pada task 'Lihat keputusan cuti' serta checklist ui.status_label untuk data aktivitas cuti mendadak.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Cadangan</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>
        {formatRange(r.startDate, r.endDate)}
        {r.isUrgent && <span className="leave-tag--urgent">Mendadak</span>}
      </td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td>{r.backupEmployeeName || r.backupEmployeeId || "—"}</td>
      <td className="leave-muted">{r.urgentReason ? `[Alasan: ${r.urgentReason}] ` : ""}{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel permintaan cuti menampilkan tag Mendadak untuk pengajuan cuti yang mendadak
- Kolom cadangan menampilkan nama/ID rekan cadangan yang ditunjuk jika ada

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen LeaveBackupAssignmentForm untuk penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-assignment-form.tsx` · `LeaveBackupAssignmentForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen form React yang menyajikan elemen select/dropdown daftar karyawan yang memenuhi syarat untuk ditunjuk sebagai rekan cadangan. Form menyaring daftar karyawan agar tidak memuat pemohon sendiri (actorId !== colleague.id). Memvalidasi bahwa rekan cadangan telah dipilih, memanggil assignBackupColleague(actorId, requestId, backupEmployeeId), serta memicu callback onCompleted ketika rekan cadangan berhasil disimpan.

**Alasan:** Sesuai aktivitas baru C4 'Tunjuk rekan cadangan' dengan catatan 'Rekan cadangan adalah karyawan lain, bukan pemohon'.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { assignBackupColleague, APIError, Employee, LeaveRequest } from "@/lib/api";

interface LeaveBackupAssignmentFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onCompleted: (updated: LeaveRequest) => void;
}

export function LeaveBackupAssignmentForm({ actorId, requestId, employees, onCompleted }: LeaveBackupAssignmentFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const eligibleColleagues = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId || backupId === actorId) {
      setError("Pilih rekan cadangan yang bukan diri sendiri.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await assignBackupColleague(actorId, requestId, backupId);
      onCompleted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Tunjuk rekan cadangan</h3>
      <label>
        Rekan cadangan
        <select required value={backupId} onChange={(e) => setBackupId(e.target.value)}>
          <option value="">-- Pilih rekan cadangan --</option>
          {eligibleColleagues.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>Tunjuk Cadangan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown hanya menampilkan rekan kerja selain pemohon (actorId)
- Form tidak dapat disubmit tanpa memilih rekan cadangan
- Memanggil assignBackupColleague dan meneruskan hasil ke callback onCompleted

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan aturan styling untuk container form cuti mendadak dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11

Menambahkan aturan CSS pada leave.css untuk kelas .leave-urgent-tasks, .leave-urgent-title, dan .leave-tag--urgent. Memanfaatkan variabel token global seperti var(--space), var(--color-line), var(--radius), dan var(--color-pending) untuk konsistensi visual pada form pengisian alasan dan pemilihan rekan cadangan.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C3 (LV-023) dan C4 (LV-024) menggunakan token dan pola styling yang sudah ada di aplikasi.

```css
.leave-urgent-tasks {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: var(--space);
  padding: var(--space);
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-urgent-title {
  font-weight: 600;
  color: var(--color-pending);
  margin: 0 0 8px;
}

.leave-tag--urgent {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 6px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 4px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Container .leave-urgent-tasks memiliki styling yang rapi dan konsisten dengan token desain
- Badge atau teks penanda .leave-tag--urgent menggunakan warna token pending yang telah ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji evaluasi domain cuti mendadak dan non-mendadak pada NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan unit test domain untuk memastikan fungsi NewRequest atau IsUrgentLeave mengevaluasi kondisi cuti mendadak secara benar: cuti diklasifikasikan sebagai mendadak jika tanggal mulai kurang dari 3 hari dari tanggal pengajuan, dan sebaliknya diklasifikasikan bukan cuti mendadak jika selisih tanggal mulai >= 3 hari.

**Alasan:** Sesuai keputusan arsitektur C1 dan C2 serta checklist test.branches untuk menguji percabangan kondisi cuti mendadak (GW-LV-MENDADAK) pada layer domain.

```go
func TestNewRequestUrgentEvaluation(t *testing.T) {
	// Lebih dari atau sama dengan 3 hari -> bukan mendadak
	nonUrgent, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if nonUrgent.IsUrgent {
		t.Fatalf("expected not urgent for start date 7 days ahead")
	}

	// Kurang dari 3 hari dari pengajuan (now = day 10, start = day 12 -> 2 hari) -> mendadak
	urgent, err := NewRequest(rina, day(12), day(13), "Urusan darurat", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !urgent.IsUrgent {
		t.Fatalf("expected urgent for start date < 3 days")
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan bahwa tanggal mulai < 3 hari dari tanggal pengajuan menghasilkan pengajuan berstatus atau bertanda cuti mendadak
- Pengujian memastikan bahwa tanggal mulai >= 3 hari dari tanggal pengajuan menghasilkan pengajuan normal (bukan cuti mendadak)
- go test ./backend/internal/leave/domain/... lolos tanpa kegagalan

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S14. Uji service usecase SubmitUrgentReason dan AssignBackupColleague

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan pengujian service di backend/internal/leave/application/service_test.go untuk menguji pemanggilan usecase SubmitUrgentReason dan AssignBackupColleague, termasuk penolakan saat aktor tidak berhak dan keberhasilan pembaruan data di store.

**Alasan:** Sesuai checklist test.flow dan test.branches untuk memastikan alur usecase penulisan alasan mendadak dan penunjukan rekan cadangan bekerja dengan benar pada service layer.

```go
func TestSubmitUrgentReasonAndAssignBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendesak"}
	created, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}

	// SubmitUrgentReason sukses
	updated, err := svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, "Keluarga sakit keras")
	if err != nil || updated.UrgentReason != "Keluarga sakit keras" {
		t.Fatalf("urgent reason error: %v, got %+v", err, updated)
	}

	// AssignBackupColleague sukses dan gagal jika menunjuk diri sendiri
	_, err = svc.AssignBackupColleague(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrBackupCannotBeSelf) {
		t.Fatalf("want ErrBackupCannotBeSelf, got %v", err)
	}
	updated, err = svc.AssignBackupColleague(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || updated.BackupEmployeeID != "e-dimas" {
		t.Fatalf("backup colleague error: %v, got %+v", err, updated)
	}
}
```

**Kriteria penerimaan:**

- Service SubmitUrgentReason berhasil memperbarui alasan mendadak
- Service AssignBackupColleague berhasil menunjuk rekan kerja lain
- Service AssignBackupColleague mengembalikan error domain.ErrBackupCannotBeSelf jika pemohon menunjuk diri sendiri
- go test ./backend/internal/leave/application/... lolos tanpa kegagalan

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Uji aturan domain SetUrgentReason dan AssignBackup pada LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan pengujian domain untuk SetUrgentReason (validasi wajib diisi, maksimal 300 karakter, hanya boleh diisi pemohon) dan AssignBackup (validasi rekan cadangan tidak boleh kosong, tidak boleh diri sendiri, hanya boleh diset oleh pemohon).

**Alasan:** Memverifikasi business rule BPMN C3 ('Alasan mendadak wajib diisi, paling banyak 300 karakter') dan C4 ('Rekan cadangan adalah karyawan lain, bukan pemohon') pada entitas domain.

```go
func TestUrgentReasonAndBackupColleagueDomainRules(t *testing.T) {
	req, _ := NewRequest(rina, day(12), day(13), "Darurat", now)

	if err := req.SetUrgentReason(budi, "Alasan"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.SetUrgentReason(rina, "   "); !errors.Is(err, ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}
	if err := req.SetUrgentReason(rina, strings.Repeat("a", 301)); !errors.Is(err, ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}
	if err := req.AssignBackup(rina, rina.ID); !errors.Is(err, ErrBackupCannotBeSelf) {
		t.Fatalf("want ErrBackupCannotBeSelf, got %v", err)
	}
	if err := req.AssignBackup(rina, "e-dimas"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- SetUrgentReason menolak aktor selain pemohon dengan ErrForbidden
- SetUrgentReason menolak alasan kosong dengan ErrUrgentReasonRequired
- SetUrgentReason menolak alasan lebih dari 300 karakter dengan ErrUrgentReasonTooLong
- AssignBackup menolak penunjukan diri sendiri dengan ErrBackupCannotBeSelf

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S16. Uji endpoint HTTP submit alasan cuti mendadak dan tunjuk rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan tes endpoint HTTP untuk rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup-colleague di handler_test.go untuk menguji respons status code 200 OK untuk kasus sukses dan 400 Bad Request untuk pelanggaran validasi batas 300 karakter serta pemilihan diri sendiri sebagai rekan cadangan.

**Alasan:** Sesuai checklist test.flow dan keputusan analis untuk menguji kontrak HTTP endpoint dan pemetaan error.

```go
func TestUrgentLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentBody := `{"startDate":"2026-11-12","endDate":"2026-11-13","reason":"Darurat"}`
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentBody)
	id := created["data"].(map[string]any)["id"].(string)

	// Test submit urgent reason success
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Perlu tindakan darurat"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}

	// Test assign backup self fails
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup-colleague", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request, got %d", code)
	}

	// Test assign backup success
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup-colleague", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason menghasilkan status 200 OK saat input valid
- POST /api/v1/leave-requests/{id}/backup-colleague menghasilkan status 400 Bad Request ketika backupEmployeeId sama dengan pemohon
- POST /api/v1/leave-requests/{id}/backup-colleague menghasilkan status 200 OK ketika backupEmployeeId adalah rekan lain
- go test ./backend/internal/leave/adapter/http/... lolos

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen UI UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat tes Vitest / React Testing Library untuk komponen UrgentReasonForm guna memverifikasi rendering formulir, validasi textarea maksimal 300 karakter, error handling saat kosong, serta pemanggilan API submitUrgentReason dengan parameter yang tepat.

**Alasan:** Sesuai checklist test.ui untuk memastikan perilaku form pengisian alasan cuti mendadak bekerja sesuai spesifikasi BPMN C3.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the urgent reason as the actor and calls onCompleted", async () => {
    const updated = { id: "r1", urgentReason: "Keluarga sakit" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onCompleted = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onCompleted={onCompleted} />);

    await userEvent.type(screen.getByRole("textbox"), "Keluarga sakit");
    await userEvent.click(screen.getByRole("button", { name: /simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit");
    expect(onCompleted).toHaveBeenCalledWith(updated);
  });

  it("shows an error if the reason is empty", async () => {
    const submit = vi.spyOn(api, "submitUrgentReason");
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onCompleted={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /simpan/i }));
    expect(screen.getByText(/alasan cuti mendadak wajib diisi/i)).toBeInTheDocument();
    expect(submit).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Test memastikan pemanggilan api.submitUrgentReason dengan actorId, requestId, dan reason yang sesuai
- Test memvalidasi penolakan submit jika input alasan kosong
- Test memverifikasi onCompleted terpanggil dengan data respons permintaan cuti yang diperbarui
- npm test atau vitest run frontend/features/leave/urgent-reason-form.test.tsx sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S18. Buat unit test komponen UI LeaveBackupAssignmentForm

**CREATE** `frontend/features/leave/leave-backup-assignment-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat tes Vitest / React Testing Library untuk komponen LeaveBackupAssignmentForm guna memverifikasi opsi dropdown hanya menampilkan rekan kerja lain (bukan diri pemohon), validasi pilihan wajib diisi, serta pemanggilan API assignBackupColleague.

**Alasan:** Sesuai checklist test.ui untuk memastikan form penunjukan rekan cadangan memenuhi aturan BPMN C4.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupAssignmentForm } from "./leave-backup-assignment-form";

afterEach(() => vi.restoreAllMocks());

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

describe("LeaveBackupAssignmentForm", () => {
  it("does not include the actor in the options and submits selected colleague", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assign = vi.spyOn(api, "assignBackupColleague").mockResolvedValue(updated);
    const onCompleted = vi.fn();
    render(<LeaveBackupAssignmentForm actorId="e-rina" requestId="r1" employees={employees} onCompleted={onCompleted} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /tunjuk/i }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onCompleted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pilihan select tidak menampilkan pemohon (actorId)
- Pemanggilan api.assignBackupColleague dipanggil dengan parameter actorId, requestId, dan backupId yang dipilih
- Callback onCompleted dipanggil setelah submit berhasil
- npm test atau vitest run frontend/features/leave/leave-backup-assignment-form.test.tsx sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis dari perbandingan tanggal mulai dan tanggal pengajuan pada pengajuan cuti, bukan melalui transisi status dengan guard eksplisit terpisah pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Berdasarkan BPMN, pemilihan cabang cuti mendadak dievaluasi secara otomatis dari data tanggal (kurang dari 3 hari), bukan pilihan manual pengguna di layar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Penentuan apakah cuti mendadak tidak dikirimkan sebagai payload keputusan dari API oleh klien, melainkan dihitung langsung dari tanggal pengajuan dan tanggal mulai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' adalah default outcome pada XOR gateway sistem yang dievaluasi secara otomatis dari data tanggal pengajuan dan tanggal mulai, bukan transisi terpisah dengan guard state tersendiri.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal pengajuan dan tanggal mulai, sehingga tidak ada pilihan manual di UI untuk pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Keputusan branching dievaluasi oleh sistem di backend berdasarkan tanggal input, bukan melalui payload keputusan eksplisit pada API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S14, S15, S16)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S14, S15, S16)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S18)

## Asumsi

- Perhitungan selisih 3 hari didasarkan pada perbandingan tanggal kalender antara tanggal pengajuan (created_at/now) dan tanggal mulai (start_date).
- Perhitungan selisih 3 hari untuk cuti mendadak dihitung dari selisih hari kalender antara tanggal pengajuan (now) dan tanggal mulai cuti (start_date).
- Pengajuan cuti mendadak dapat diidentifikasi berdasarkan selisih tanggal mulai dan tanggal pengajuan kurang dari 3 hari.
- Form pengisian alasan mendadak muncul pada workspace pemohon segera setelah pengajuan terdeteksi mendadak.
- Daftar karyawan untuk dipilih sebagai rekan cadangan diambil menggunakan endpoint GET /api/v1/employees yang sudah ada.
- Form penunjukan rekan cadangan ditampilkan kepada pemohon pada proses pengajuan cuti berstatus mendadak sebelum diteruskan untuk ditinjau atasan.

## Risiko

- Apakah pengisian alasan mendadak dan penunjukan rekan cadangan dilakukan dalam panggilan API terpisah setelah pengajuan awal dibuat, atau disimpan langsung dalam transaksi pembuatan pengajuan cuti awal jika terdeteksi mendadak? Perlu konfirmasi usecase/BPMN untuk alur penyimpanan parsial vs bersamaan.
- Apakah pengajuan cuti mendadak memerlukan status perantara baru (misalnya WAITING_URGENT_INFO) sebelum dapat ditinjau oleh atasan, ataukah status SUBMITTED tetap digunakan dengan pencegahan persetujuan sebelum alasan dan rekan cadangan terisi?
- Jika backend belum menyertakan mapping nama rekan cadangan pada respon list pengajuan, daftar hanya dapat menampilkan ID rekan cadangan kecuali dikaitkan dengan relasi employee.
- Apakah pengajuan cuti mendadak memerlukan kedua langkah (alasan mendadak dan penunjukan rekan cadangan) selesai secara lengkap sebelum atasan dapat melakukan review, atau atasan diizinkan meninjau sebelum pengisian selesai jika terjadi keadaan darurat luar biasa?
- BPMN memiliki parallel merge [R2] sebelum atasan dapat meninjau: perlu dipastikan apakah atasan dicegah meninjau di level service / database jika cuti mendadak belum melengkapi alasan atau rekan cadangan.
- Jika tidak ada validasi prasyarat sebelum tinjauan atasan, pengajuan cuti mendadak yang belum dilengkapi alasan atau rekan cadangan berisiko langsung diproses atau disetujui atasan.

## Temuan reviewer lain

- **medium** (S3): Pada Store.Create di S3, kolom urgent_reason dan backup_employee_id ikut disimpan saat pembuatan permintaan cuti awal, padahal dalam BPMN pengisian alasan mendadak dan rekan cadangan dilakukan pada tugas terpisah setelah pengajuan cuti dibuat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitUrgentReason`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentEvaluation`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestUrgentReasonAndBackupColleagueDomainRules`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentReasonAndAssignBackup`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUrgentLeaveEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 128131 tokens · 141 s
