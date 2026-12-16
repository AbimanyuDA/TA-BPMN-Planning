# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:26 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan cuti mendadak menggunakan tumpukan XOR-AND ke dalam alur permintaan cuti. Sistem secara otomatis mengevaluasi apakah pengajuan merupakan cuti mendadak (< 3 hari dari tanggal pengajuan), lalu mengarahkan ke tugas paralel pengisian alasan mendadak dan penunjukan rekan cadangan sebelum permintaan dapat ditinjau oleh atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S14, S15 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S13 | S14, S15, S16, S17, S18 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S15, S16, S17 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11, S12, S13 | S15, S16, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason, backup_employee_id, dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_urgent_leave.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL baru 000Third untuk mendukung alur cuti mendadak (XOR-AND stack). Migrasi menambahkan kolom urgent_reason (TEXT) dengan validasi panjang maksimal 300 karakter jika terisi, kolom backup_employee_id (TEXT REFERENCES employees(id)) dengan constraint tidak boleh sama dengan employee_id, serta memperbarui CHECK constraint pada status leave_requests untuk menyertakan status baru 'AWAITING_DETAILS' yang digunakan saat pengajuan cuti mendadak menunggu cabang paralel selesai.

**Alasan:** Sesuai perubahan C3, C4, dan C5 serta bukti migrasi baseline 000001_leave_requests.up.sql (E12), cuti mendadak memerlukan penyimpanan alasan mendadak (LV-023) dan rekan cadangan (LV-024) serta status tunggu hingga kedua cabang paralel selesai sebelum masuk peninjauan atasan.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_DETAILS', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT leave_requests_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave.up.sql berhasil dijalankan pada PostgreSQL.
- Status 'AWAITING_DETAILS' dapat disimpan di tabel leave_requests.
- Kolom urgent_reason menolak teks lebih dari 300 karakter.
- Kolom backup_employee_id menolak foreign key yang tidak terdaftar di employees atau sama dengan employee_id pemohon.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom urgent_reason, backup_employee_id, dan constraint status pada leave_requests

**CREATE** `backend/migrations/000003_urgent_leave.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi rollback untuk 000003_urgent_leave. Menghapus kolom backup_employee_id dan urgent_reason, serta mengembalikan CHECK constraint status leave_requests ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Memastikan setiap berkas migrasi schema memiliki pasangan up dan down sesuai konvensi repositori (E46, E47).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_backup_not_self,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave.down.sql berhasil dijalankan dan mengembalikan skema leave_requests ke versi baseline.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Implementasikan fungsi pembaruan alasan mendadak dan rekan cadangan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Tambahkan method SaveUrgentReason dan SetBackupEmployee pada Store di backend/internal/leave/adapter/postgres/store.go. Kedua fungsi mengeksekusi UPDATE terisolasi dalam transaksi database (pgx.BeginFunc), memeriksa apakah status permintaan masih 'AWAITING_DETAILS', mencatat event ke leave_events menggunakan helper event() dengan trace masing-masing 'LV-023' dan 'LV-024', serta mengubah status permintaan menjadi 'SUBMITTED' apabila kedua field (urgent_reason dan backup_employee_id) sudah lengkap.

**Alasan:** Sesuai pola Store.SaveDecision (E35) dan Store.Create (E5), setiap aksi mutasi status/data leave_requests dilakukan dalam transaksi pgx dan mencatat audit trail di leave_events. Logika sinkronisasi XOR-AND stack (C3) memastikan status beralih ke SUBMITTED (siap ditinjau atasan) saat kedua cabang terpenuhi.

```go
func (s Store) SaveUrgentReason(ctx context.Context, id, actorID, reason, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = $2,
    status = CASE WHEN backup_employee_id IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_DETAILS'`, id, reason, actorID)
		if err != nil { return fmt.Errorf("save urgent reason: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, trace, "AWAITING_DETAILS", map[string]any{"urgent_reason": reason})
	})
}

func (s Store) SetBackupEmployee(ctx context.Context, id, actorID, backupID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_DETAILS'`, id, backupID, actorID)
		if err != nil { return fmt.Errorf("set backup employee: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, trace, "AWAITING_DETAILS", map[string]any{"backup_employee_id": backupID})
	})
}
```

**Kriteria penerimaan:**

- SaveUrgentReason berhasil memperbarui kolom urgent_reason dan mencatat leave_events dengan trace LV-023.
- SetBackupEmployee berhasil memperbarui kolom backup_employee_id dan mencatat leave_events dengan trace LV-024.
- Jika kedua data telah terisi, status permintaan cuti otomatis beralih menjadi 'SUBMITTED'.
- Pengubahan ditolak dengan domain.ErrConflict jika pemohon bukan pemilik atau status bukan 'AWAITING_DETAILS'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui model domain LeaveRequest, konstanta status, trace, dan logika NewRequest untuk cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan StatusAwaitingDetails ('AWAITING_DETAILS'), TraceUrgentReason ('LV-023'), TraceBackup ('LV-024'), serta konstanta MaxUrgentReasonLength = 300. Tambahkan field UrgentReason *string dan BackupEmployeeID *string ke struct LeaveRequest. Perbarui NewRequest: jika selisih waktu antara start dan tanggal pengajuan (now) kurang dari 3 hari (start.Sub(truncateDate(now)) < 3*24*time.Hour), status awal diset menjadi StatusAwaitingDetails; jika tidak, diset ke StatusSubmitted. Tambahkan validasi ValidateUrgentReason(reason string) dan ValidateBackup(request LeaveRequest, actorID, backupID string) yang menolak bila pemohon menunjuk dirinya sendiri (ErrSelfBackup).

**Alasan:** Sesuai BPMN dan keputusan analis untuk C1, C2, C3, C4, dan C5, gateway cuti mendadak memeriksa apakah tanggal mulai < 3 hari dari tanggal pengajuan. Jika ya, pengajuan harus menunggu cabang paralel selesai (AWAITING_DETAILS). Validasi alasan cuti mendadak (max 300 karakter) dan rekan cadangan (tidak boleh pemohon sendiri) wajib ditegakkan di layer domain.

```go
const (
	StatusAwaitingDetails Status = "AWAITING_DETAILS"
	TraceUrgentReason            = "LV-023"
	TraceBackup                  = "LV-024"
	MaxUrgentReasonLength        = 300
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds maximum length")
	ErrSelfBackup           = errors.New("backup employee cannot be the applicant")
)

func IsUrgent(start, now time.Time) bool {
	return start.Sub(time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())) < 72*time.Hour
}

// Pada NewRequest:
status := StatusSubmitted
if IsUrgent(start, now) {
	status = StatusAwaitingDetails
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusAwaitingDetails jika tanggal mulai < 3 hari dari tanggal pengajuan.
- NewRequest menghasilkan status StatusSubmitted jika tanggal mulai >= 3 hari dari tanggal pengajuan.
- ValidateUrgentReason mengembalikan error jika kosong atau melebihi 300 karakter.
- ValidateBackup mengembalikan ErrSelfBackup jika ID rekan cadangan sama dengan ID pemohon.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method usecase SaveUrgentReason dan AssignBackupEmployee

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan menambahkan method SaveUrgentReason(ctx context.Context, id, actorID, reason, trace string) error dan SetBackupEmployee(ctx context.Context, id, actorID, backupID, trace string) error. Tambahkan method pada Service: SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error dan AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) error. Di Review, pastikan request yang berstatus StatusAwaitingDetails ditolak dengan domain.ErrConflict atau status error yang sesuai karena cabang paralel belum selesai.

**Alasan:** Sesuai keputusan analis untuk C3, C4, dan C5, kedua task paralel LV-023 dan LV-024 memerlukan method usecase tersendiri untuk mencatat aksi masing-masing pemohon dan memvalidasi aktor sebelum memanggil store. Review juga harus menolak pengajuan cuti yang belum lengkap.

```go
type Store interface {
	// ... existing methods
	SaveUrgentReason(ctx context.Context, id, actorID, reason, trace string) error
	SetBackupEmployee(ctx context.Context, id, actorID, backupID, trace string) error
}

func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error {
	reason = strings.TrimSpace(reason)
	if reason == "" { return domain.ErrUrgentReasonRequired }
	if len([]rune(reason)) > domain.MaxUrgentReasonLength { return domain.ErrUrgentReasonTooLong }
	return s.Store.SaveUrgentReason(ctx, requestID, actorID, reason, domain.TraceUrgentReason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID == backupID { return domain.ErrSelfBackup }
	if _, err := s.Store.Employee(ctx, backupID); err != nil { return err }
	return s.Store.SetBackupEmployee(ctx, requestID, actorID, backupID, domain.TraceBackup)
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason memvalidasi alasan tidak kosong dan <= 300 karakter lalu memanggil Store.SaveUrgentReason.
- AssignBackup menolak jika backupID sama dengan actorID/pemohon dan memverifikasi keberadaan rekan cadangan melalui Store.Employee.
- Review menolak permintaan jika statusnya masih AWAITING_DETAILS.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute endpoint HTTP untuk alasan cuti mendadak dan rekan cadangan beserta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Tambahkan route 'POST /api/v1/leave-requests/{id}/urgent-reason' dan 'POST /api/v1/leave-requests/{id}/backup' pada Handler.Register. Buat handler method submitUrgentReason dan assignBackup yang mendecode request body, mengekstrak path parameter id dan X-Actor-Id, lalu memanggil method usecase service yang bersangkutan. Daftarkan pemetaan error domain baru di tabel failures: domain.ErrUrgentReasonRequired dan domain.ErrUrgentReasonTooLong ke HTTP 422 dengan kode 'INVALID_URGENT_REASON', dan domain.ErrSelfBackup ke HTTP 422 dengan kode 'INVALID_BACKUP'.

**Alasan:** Sesuai BPMN dan keputusan analis untuk C3, C4, dan C5, kedua cabang paralel dapat diakses secara mandiri oleh pemohon melalui endpoint HTTP masing-masing.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)

// Pada failures:
{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak wajib diisi."}},
{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak maksimal 300 karakter."}},
{domain.ErrSelfBackup, http.StatusUnprocessableEntity, problem{"INVALID_BACKUP", "Rekan cadangan harus karyawan lain, bukan pemohon."}},

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in struct{ Reason string `json:"reason"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Urgent reason recorded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason memanggil SubmitUrgentReason dan mengembalikan 200 OK jika valid.
- POST /api/v1/leave-requests/{id}/backup memanggil AssignBackup dan mengembalikan 200 OK jika valid.
- Gagal validasi alasan mendadak mengembalikan HTTP 422 dengan kode INVALID_URGENT_REASON.
- Gagal validasi rekan cadangan (pemohon sendiri) mengembalikan HTTP 422 dengan kode INVALID_BACKUP.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend submitUrgentReason dan assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Perbarui interface LeaveRequest di frontend/lib/api.ts untuk menyertakan properti opsional urgentReason?: string, backupEmployeeId?: string, dan status 'AWAITING_DETAILS'. Ekspor fungsi submitUrgentReason(actorId: string, id: string, reason: string): Promise<void> dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void> yang memanggil rute POST /leave-requests/{id}/urgent-reason dan POST /leave-requests/{id}/backup menggunakan fungsi pembantu api().

**Alasan:** Sesuai keputusan analis untuk C3, C4, dan C5, komponen UI frontend memerlukan fungsi client helper bertipe data kuat untuk memanggil endpoint API cabang paralel.

```tsx
/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason mengirimkan request POST ke /api/v1/leave-requests/{id}/urgent-reason dengan payload { reason } dan header X-Actor-Id.
- assignBackupEmployee mengirimkan request POST ke /api/v1/leave-requests/{id}/backup dengan payload { backupEmployeeId } dan header X-Actor-Id.
- Type LeaveRequest di frontend mendukung status 'AWAITING_DETAILS', serta field urgentReason dan backupEmployeeId.

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui label status cuti untuk menyertakan status AWAITING_DETAILS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Tambahkan entri untuk status baru 'AWAITING_DETAILS' pada objek konstanta STATUS_LABEL di frontend/features/leave/status.ts dengan teks 'Menunggu Kelengkapan' agar antarmuka dapat menampilkan label status yang sesuai saat permintaan berada di cabang paralel stack XOR-AND.

**Alasan:** Sesuai perubahan C3, C4, dan C5 serta implementasi model domain dan db, permintaan cuti mendadak berada pada status 'AWAITING_DETAILS' selama alasan mendadak dan rekan cadangan belum dilengkapi.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  AWAITING_DETAILS: "Menunggu Kelengkapan",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL.AWAITING_DETAILS bernilai 'Menunggu Kelengkapan'
- TypeScript tidak menghasilkan error pengetikan terhadap LeaveStatus

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Integrasikan formulir cabang paralel cuti mendadak ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Modifikasi frontend/features/leave/leave-workspace.tsx untuk mencari permintaan cuti milik pemohon yang berstatus 'AWAITING_DETAILS'. Jika ada, tampilkan panel tugas paralel yang berisi UrgentReasonForm (jika `urgentReason` belum diisi) dan LeaveBackupForm (jika `backupEmployeeId` belum diisi) dengan callback `reload()` saat salah satu form selesai.

**Alasan:** Menyediakan tampilan progres dan form eksekusi bagi aktor pemohon untuk menyelesaikan cabang-cabang paralel yang masih tertunda pada stack XOR-AND.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupForm } from "./leave-backup-form";

// Di dalam LeaveWorkspace, setelah deklarasi filter requests pemohon:
const pendingDetails = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_DETAILS"
);

// Pada blok render workspace karyawan:
{pendingDetails.map((req) => (
  <section key={req.id} className="leave-card leave-urgent-section">
    <h2>Lengkapi Pengajuan Cuti Mendadak</h2>
    <p className="leave-muted">Pengajuan untuk tanggal {formatRange(req.startDate, req.endDate)} memerlukan kelengkapan berikut:</p>
    {!req.urgentReason && (
      <UrgentReasonForm actorId={actorId} requestId={req.id} onSuccess={reload} />
    )}
    {!req.backupEmployeeId && (
      <LeaveBackupForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
    )}
  </section>
))}
```

**Kriteria penerimaan:**

- Tampil form pengisian alasan mendadak jika permintaan berstatus AWAITING_DETAILS dan belum ada urgentReason
- Tampil form penunjukan rekan cadangan jika permintaan berstatus AWAITING_DETAILS dan belum ada backupEmployeeId
- Setelah kedua form dikirim, fungsi reload dipanggil sehingga status terbarukan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir UrgentReasonForm di frontend/features/leave/urgent-reason-form.tsx. Komponen ini menerima props `actorId`, `requestId`, dan callback `onSuccess`. Komponen menyediakan textarea untuk mengisi alasan cuti mendadak dengan batasan maksimal 300 karakter, memvalidasi input tidak kosong, dan memanggil fungsi `submitUrgentReason(actorId, requestId, reason)` dari API saat form disubmit.

**Alasan:** Sesuai aktivitas baru LV-023 'Tulis alasan cuti mendadak', pemohon wajib mengisi alasan cuti mendadak dengan batas maksimal 300 karakter.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { submitUrgentReason } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function UrgentReasonForm({ actorId, requestId, onSuccess }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (reason.trim() === "") {
      setError("Alasan mendadak wajib diisi.");
      return;
    }
    setSending(true);
    try {
      await submitUrgentReason(actorId, requestId, reason);
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tulis alasan cuti mendadak</h3>
      <label>
        Alasan Cuti Mendadak (maks. 300 karakter)
        <textarea rows={3} maxLength={300} required value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="leave-form__counter">{reason.length}/300</div>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Alasan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak pengiriman jika alasan kosong atau melebihi 300 karakter
- Memanggil submitUrgentReason dengan parameter actorId, requestId, dan reason
- Memanggil onSuccess callback setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tampilkan informasi alasan cuti mendadak dan rekan cadangan pada daftar permintaan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tabel pada frontend/features/leave/leave-list.tsx untuk menampilkan data rekan cadangan dan badge/keterangan alasan cuti mendadak pada kolom status atau detail catatan per baris permintaan.

**Alasan:** Sesuai checklist ui.status_label untuk C4 dan C5, daftar permintaan cuti pemohon perlu menampilkan rincian alasan cuti mendadak dan penunjukan rekan cadangan.

```tsx
<tr key={r.id}>
  {showEmployee && <td>{r.employeeName}</td>}
  <td>{formatRange(r.startDate, r.endDate)}</td>
  <td>{r.days}</td>
  <td>
    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
      {STATUS_LABEL[r.status]}
    </span>
    {r.backupEmployeeName && (
      <div className="leave-muted" style={{ fontSize: "0.75rem" }}>Cadangan: {r.backupEmployeeName}</div>
    )}
  </td>
  <td className="leave-muted">
    {r.urgentReason ? <span><strong>Mendadak:</strong> {r.urgentReason}<br/></span> : null}
    {r.reviewNote || "—"}
  </td>
</tr>
```

**Kriteria penerimaan:**

- Kolom status merender label status baru 'Menunggu Kelengkapan' saat status bernilai AWAITING_DETAILS
- Alasan cuti mendadak dan rekan cadangan tampil pada tabel daftar permintaan jika terisi

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen pemilihan rekan cadangan untuk cuti mendadak

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveBackupForm di frontend/features/leave/leave-backup-form.tsx yang menerima props `actorId`, `requestId`, `employees`, dan `onSuccess`. Komponen merender dropdown select daftar karyawan yang memfilter agar pemohon (actorId) tidak dapat dipilih sendiri, lalu mengeksekusi `assignBackupEmployee(actorId, requestId, backupEmployeeId)` saat disubmit.

**Alasan:** Sesuai aktivitas LV-024 'Tunjuk rekan cadangan', rekan cadangan harus karyawan lain dan bukan pemohon sendiri.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { assignBackupEmployee, type Employee } from "@/lib/api";

interface LeaveBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveBackupForm({ actorId, requestId, employees, onSuccess }: LeaveBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih salah satu rekan cadangan.");
      return;
    }
    setSending(true);
    try {
      await assignBackupEmployee(actorId, requestId, backupId);
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tunjuk rekan cadangan</h3>
      <label>
        Rekan Cadangan
        <select required value={backupId} onChange={(e) => setBackupId(e.target.value)}>
          <option value="">-- Pilih Rekan --</option>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rekan Cadangan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown rekan cadangan mengecualikan pemohon saat ini (actorId)
- Memanggil assignBackupEmployee saat form dikirimkan
- Menjalankan callback onSuccess ketika berhasil menyimpan rekan cadangan

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Tambahkan kelas styling untuk status AWAITING_DETAILS dan komponen pelengkap cuti mendadak

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8, S9, S10, S11, S12

Perbarui frontend/features/leave/leave.css untuk menambahkan style status badge `.leave-status--awaiting_details` yang menggunakan token warna pending (--color-pending dan --color-pending-bg) serta style pendukung untuk form tugas mendadak (.leave-urgent-section, .leave-badge).

**Alasan:** Daftar cuti dan kartu penugasan memerlukan visualisasi status dan layout penulisan alasan serta penunjukan rekan cadangan sesuai desain token yang sudah ada.

```css
.leave-status--awaiting_details {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-urgent-section {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-bottom: var(--space);
}

.leave-form__counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

**Kriteria penerimaan:**

- Elemen dengan class .leave-status--awaiting_details memiliki background dan warna teks sesuai variabel CSS pending
- Form detail mendadak memiliki jarak dan tata letak yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah unit test evaluasi cabang cuti mendadak dan cuti biasa di domain LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Perbarui suite test domain di backend/internal/leave/domain/leave_request_test.go dengan menambahkan pengujian untuk fungsi IsUrgent dan logika NewRequest. Pastikan pengajuan dengan selisih waktu kurang dari 3 hari (72 jam) dari tanggal pengajuan menghasilkan status StatusAwaitingDetails (cabang 'Mendadak'), sedangkan selisih 3 hari atau lebih menghasilkan status StatusSubmitted (cabang 'Tidak'). Sertakan juga verifikasi batasan panjang alasan cuti mendadak dan penolakan penunjukan pemohon sendiri sebagai rekan cadangan.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C3, logika percabangan 'Cuti mendadak?' dievaluasi otomatis di tingkat domain dan menentukan apakah entitas berstatus SUBMITTED atau AWAITING_DETAILS.

```go
func TestNewRequestUrgentEvaluation(t *testing.T) {
	// Kurang dari 3 hari -> StatusAwaitingDetails (Mendadak)
	urgentReq, err := NewRequest(rina, day(12), day(13), "Urusan mendadak", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if urgentReq.Status != StatusAwaitingDetails {
		t.Fatalf("want StatusAwaitingDetails, got %v", urgentReq.Status)
	}

	// 3 hari atau lebih -> StatusSubmitted (Tidak mendadak)
	normalReq, err := NewRequest(rina, day(17), day(19), "Liburan", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if normalReq.Status != StatusSubmitted {
		t.Fatalf("want StatusSubmitted, got %v", normalReq.Status)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestUrgentEvaluation memverifikasi bahwa tanggal mulai kurang dari 3 hari menghasilkan StatusAwaitingDetails.
- TestNewRequestUrgentEvaluation memverifikasi bahwa tanggal mulai 3 hari atau lebih menghasilkan StatusSubmitted.
- Semua unit test di package domain lolos tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S15. Perbarui unit test alur cuti mendadak dan tugas cabang paralel pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Perbarui backend/internal/leave/application/service_test.go untuk menguji: (1) alur Submit cuti mendadak yang menghasilkan permintaan berstatus AWAITING_DETAILS; (2) pemanggilan SubmitUrgentReason yang memvalidasi panjang string (maksimal 300 karakter) dan mencatat trace LV-023; (3) pemanggilan AssignBackup yang menolak rekan cadangan yang merupakan pemohon sendiri (ErrSelfBackup) serta mencatat trace LV-024; dan (4) verifikasi bahwa Review menolak permintaan yang masih AWAITING_DETAILS dan berhasil setelah kedua tugas selesai sehingga status menjadi SUBMITTED.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, C4, dan C5, alur paralel (XOR-AND stack) harus diuji kelengkapannya: validasi tugas mendadak, tugas backup, transisi status hingga siap ditinjau atasan.

```go
func TestUrgentLeaveWorkflowAndTasks(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Darurat"}
	req, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil || req.Status != domain.StatusAwaitingDetails {
		t.Fatalf("submit urgent: err %v, status %s", err, req.Status)
	}

	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-rina"); !errors.Is(err, domain.ErrSelfBackup) {
		t.Fatalf("want ErrSelfBackup, got %v", err)
	}
	if err := svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "  "); !errors.Is(err, domain.ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}
	_ = svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "Keluarga sakit keras")
	_ = svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-dimas")
}
```

**Kriteria penerimaan:**

- Service Submit untuk tanggal < 3 hari menghasilkan status AWAITING_DETAILS.
- AssignBackup menolak diri sendiri dengan domain.ErrSelfBackup.
- SubmitUrgentReason menolak alasan kosong dan alasan lebih dari 300 karakter.
- Log event mencatat trace LV-023 dan LV-024 dengan benar.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Perbarui unit test endpoint HTTP untuk pengisian alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Perbarui backend/internal/leave/adapter/http/handler_test.go dengan skenario pengujian endpoint POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup. Uji pemetaan status code HTTP 422 untuk kesalahan alasan kosong/terlalu panjang (INVALID_URGENT_REASON) dan rekan cadangan diri sendiri (INVALID_BACKUP). Uji otorisasi aktor dan pastikan TestSubmitThenApprove yang ada menggunakan tanggal non-mendadak (>= 3 hari) agar langsung SUBMITTED dan dapat disetujui.

**Alasan:** Sesuai keputusan analis untuk C3, C4, dan C5, endpoint HTTP baru harus memiliki test coverage lengkap untuk mapping error, payload validation, serta kompatibilitas dengan flow approval yang ada.

```go
func TestUrgentEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentIn := `{"startDate":"2026-11-12","endDate":"2026-11-13","reason":"Darurat"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentIn)
	id := body["data"].(map[string]any)["id"].(string)

	// Test self-backup rejected
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP" {
		t.Fatalf("self backup: want 422 INVALID_BACKUP, got %d %v", code, body)
	}

	// Test empty urgent reason rejected
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("blank reason: want 422 INVALID_URGENT_REASON, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST ke endpoint backup dengan backupEmployeeId sama dengan pemohon mengembalikan status 422 INVALID_BACKUP.
- POST ke endpoint urgent-reason dengan teks kosong mengembalikan status 422 INVALID_URGENT_REASON.
- Existing TestSubmitThenApprove berjalan sukses untuk cuti biasa.
- Request valid mengembalikan status 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Buat file frontend/features/leave/urgent-reason-form.test.tsx yang menguji komponen UrgentReasonForm menggunakan vitest dan @testing-library/react. Verifikasi bahwa form menampilkan textarea dengan batas 300 karakter dan counter, menampilkan pesan error jika textarea disubmit kosong, dan memanggil submitUrgentReason(actorId, requestId, reason) lalu menjalankan callback onSuccess saat input valid.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui], komponen form pengisian alasan cuti mendadak memerlukan pengujian antarmuka untuk memastikan validasi sisi klien dan pemanggilan fungsi API berjalan sesuai kontrak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("validates empty input and submits valid reason", async () => {
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue();
    const onSuccess = vi.fn();
    const user = userEvent.setup();

    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    const textarea = screen.getByLabelText(/Alasan Cuti Mendadak/i);
    await user.type(textarea, "Ada keluarga yang sakit mendadak");
    await user.click(screen.getByRole("button", { name: /Simpan Alasan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Ada keluarga yang sakit mendadak");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- UrgentReasonForm memanggil submitUrgentReason dengan parameter actorId, requestId, dan reason.
- Callback onSuccess dipanggil setelah request API selesai.
- Error ditampilkan ke pengguna jika API gagal atau alasan kosong.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S18. Buat unit test komponen LeaveBackupForm

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · `LeaveBackupFormTest` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Buat file frontend/features/leave/leave-backup-form.test.tsx untuk menguji komponen LeaveBackupForm. Pastikan dropdown opsi karyawan tidak menyertakan actorId (pemohon tidak dapat memilih dirinya sendiri), menampilkan pesan error jika disubmit tanpa memilih rekan, dan memanggil assignBackupEmployee(actorId, requestId, backupId) serta onSuccess saat form disubmit.

**Alasan:** Sesuai keputusan analis untuk C5 [test.ui], komponen pemilihan rekan cadangan memerlukan pengujian antarmuka untuk memvalidasi filter kandidat rekan cadangan dan integrasi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupForm", () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  ];

  it("excludes the applicant from choices and submits backup", async () => {
    const assign = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue();
    const onSuccess = vi.fn();
    const user = userEvent.setup();

    render(<LeaveBackupForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />);
    expect(screen.queryByText("Rina")).not.toBeInTheDocument();
    expect(screen.getByText("Dimas")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/Rekan Cadangan/i), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Simpan Rekan Cadangan/i }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown pemilihan rekan cadangan tidak menampilkan opsi nama pemohon (actorId).
- Komponen memanggil assignBackupEmployee dengan argumen actorId, requestId, dan backupEmployeeId terpilih.
- Callback onSuccess dipanggil setelah penyimpanan berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Proyek belum memiliki direktori atau modul state machine khusus (state folder kosong), logika transisi dan validasi langsung dikelola pada domain dan usecase service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan apakah cuti bersifat 'Mendadak' ditentukan secara otomatis oleh sistem berdasarkan perbandingan tanggal mulai dan tanggal pengajuan, bukan pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Cabang XOR 'Cuti mendadak?' dievaluasi otomatis dari atribut tanggal pengajuan dan tanggal mulai yang sudah dikirim; API tidak menerima parameter keputusan mendadak tersendiri.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Percabangan 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan perbandingan antara tanggal mulai dan tanggal pengajuan, bukan melalui transisi status terpisah atau guard eksplisit tersendiri.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis dari selisih tanggal pengajuan dan tanggal mulai, bukan merupakan pilihan input manual bagi pemohon pada form antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan khusus atau payload pilihan nilai untuk cabang 'Tidak' karena dihitung secara otomatis oleh sistem dari data pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S18)

## Asumsi

- Evaluasi cuti mendadak dihitung dari selisih hari kalender antara tanggal mulai cuti (start_date) dengan waktu pengajuan dibuat (now/created_at).
- Perhitungan selisih hari untuk menentukan cuti mendadak dihitung dari selisih kalender antara tanggal pengajuan (s.Now()) dan start_date (kurang dari 3 hari tergolong mendadak, sebaliknya 3 hari atau lebih masuk cabang 'Tidak').
- Pada jalur 'Tidak', permintaan cuti tetap berstatus SUBMITTED sehingga langsung siap ditinjau oleh atasan pada tugas 'Tinjau permintaan cuti' seperti pada baseline.
- Tanggal pengajuan dihitung berdasarkan tanggal hari ini saat pengajuan dibuat (now).
- Cuti mendadak teridentifikasi saat pengajuan jika selisih tanggal mulai kurang dari 3 hari dari tanggal pengajuan.
- Formulir pengisian alasan cuti mendadak dapat diselesaikan oleh pemohon cuti secara paralel bersamaan dengan penunjukan rekan cadangan sebelum permintaan dapat ditinjau oleh atasan.
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil dari endpoint yang sudah ada yaitu GET /api/v1/employees.
- Form penunjukan rekan cadangan akan memfilter agar nama pemohon yang sedang login tidak muncul dalam daftar pilihan atau dicegah saat disubmit.

## Risiko

- Apakah pembatalan pengajuan cuti mendadak diizinkan ketika permintaan masih tertahan di status AWAITING_DETAILS jika salah satu cabang paralel belum selesai?
- Apakah penentuan rekan cadangan mensyaratkan atasan yang sama atau departemen yang sama selain hanya bukan diri sendiri?
- Jika zona waktu browser karyawan dan server berbeda, evaluasi tanggal mulai kurang dari 3 hari dari pengajuan berpotensi memiliki perbedaan perhitungan batas hari (midnight cut-off); disarankan normalisasi timezone menggunakan UTC/lokal server.
- Perlu dipastikan apakah pengajuan cuti yang berstatus AWAITING_DETAILS dapat dibatalkan oleh pemohon sebelum kedua task paralel selesai, karena BPMN belum mendefinisikan event pembatalan (LV-Cancel).
- Apakah nama rekan cadangan (backup employee name) tersedia langsung dalam response GET /leave-requests atau perlu di-resolve di frontend melalui daftar karyawan employees?
- Apakah penentuan batas cuti mendadak kurang dari 3 hari dihitung berdasarkan 72 jam kalender persis atau hari kerja operasional kantor?
- Potensi race condition saat dua aksi paralel (pengisian alasan dan penunjukan rekan cadangan) disubmit secara bersamaan jika penanganan status akhir di database tidak menggunakan isolasi transaksi atau penguncian baris yang memadai.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentEvaluation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUrgentLeaveWorkflowAndTasks`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUrgentEndpointsAndReviewBlock`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 109705 tokens · 112 s
