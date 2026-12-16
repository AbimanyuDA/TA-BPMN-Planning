# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:24 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak melalui percabangan eksklusif dan blok paralel (XOR-AND stack). Jika cuti diajukan kurang dari 3 hari, permintaan masuk ke status PENDING_EMERGENCY dan mengharuskan pengisian alasan mendadak serta penunjukan rekan cadangan sebelum dapat ditinjau oleh atasan. Rencana mencakup migrasi database, usecase/domain, endpoint HTTP, antarmuka pengguna, dan rangkaian pengujian unit/integrasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist 'ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT state.guard' terdaftar sebagai belum ditangani (unaddressed). Meskipun langkah S4 menyebutkan fungsi IsMendadak, aturan guard transisi status domain belum diformalkan atau dipetakan secara eksplisit sebagai pemenuhan checklist state.guard.
- **Belum ada langkahnya**: Guard for the new outcome (untuk: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).)
- **Perlu dikonfirmasi**: Apakah rekan cadangan harus memiliki peran (role) tertentu (misalnya hanya sesama employee), ataukah atasan juga diizinkan menjadi rekan cadangan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S15, S16 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S16, S17, S18 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S19, S20 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8, S9, S10, S12, S13 | S21, S22 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan kolom cuti mendadak dan pembaruan check constraint status

**CREATE** `backend/migrations/000003_urgent_leave.up.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL migrasi naik (up) untuk menambahkan kolom urgent_reason (VARCHAR(300)) dan backup_employee_id (TEXT REFERENCES employees(id)) pada tabel leave_requests. Perbarui check constraint status tabel leave_requests agar menyertakan status 'PENDING_EMERGENCY'. Tambahkan constraint check agar backup_employee_id tidak sama dengan employee_id pemohon.

**Alasan:** Dibutuhkan untuk mendukung persistensi data aktivitas 'Tulis alasan cuti mendadak' (C4) dan 'Tunjuk rekan cadangan' (C5), serta status penampung blok paralel cuti mendadak 'PENDING_EMERGENCY' (C3).

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason VARCHAR(300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_EMERGENCY', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD CONSTRAINT check_backup_not_self
    CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi
- Kolom urgent_reason dan backup_employee_id terbentuk di leave_requests
- Record dengan status PENDING_EMERGENCY dapat disimpan di database
- Mencoba mengisi backup_employee_id sama dengan employee_id memicu pelanggaran check_backup_not_self

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Migrasi rollback untuk kolom dan constraint cuti mendadak

**CREATE** `backend/migrations/000003_urgent_leave.down.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat file migrasi SQL rollback (down) untuk menghapus constraint check_backup_not_self, mengembalikan constraint status leave_requests menjadi hanya ('SUBMITTED', 'APPROVED', 'REJECTED'), serta mendrop kolom backup_employee_id dan urgent_reason dari tabel leave_requests.

**Alasan:** Memenuhi siklus migrasi yang simetris dan dapat di-rollback dengan aman.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_self;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa error setelah migrasi up
- Kolom backup_employee_id dan urgent_reason terhapus dari leave_requests
- Constraint status kembali menolak status PENDING_EMERGENCY

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Tambahkan method UpdateUrgentDetails pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Implementasikan method UpdateUrgentDetails(ctx context.Context, id, actorID string, urgentReason *string, backupEmployeeID *string, trace string) (domain.LeaveRequest, error) pada adapter postgres Store. Update record leave_requests dengan COALESCE untuk field yang diisi. Jika kedua kolom urgent_reason dan backup_employee_id telah terisi (not null), otomatis ubah status dari 'PENDING_EMERGENCY' menjadi 'SUBMITTED' (sinkronisasi blok paralel XOR-AND selesai). Pastikan hanya record dengan status PENDING_EMERGENCY dan employee_id == actorID yang dapat diperbarui. Tulis record event ke leave_events dalam satu transaksi.

**Alasan:** Mengimplementasikan interface Store untuk langkah 'Tulis alasan cuti mendadak' (trace LV-023) dan 'Tunjuk rekan cadangan' (trace LV-024) serta otomatisasi join merge paralel menuju status SUBMITTED.

```go
func (s Store) UpdateUrgentDetails(ctx context.Context, id, actorID string, urgentReason *string, backupEmployeeID *string, trace string) (domain.LeaveRequest, error) {
	var updated domain.LeaveRequest
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := `
UPDATE leave_requests
SET urgent_reason = COALESCE($3, urgent_reason),
    backup_employee_id = COALESCE($4, backup_employee_id),
    status = CASE
        WHEN COALESCE($3, urgent_reason) IS NOT NULL
         AND COALESCE($4, backup_employee_id) IS NOT NULL THEN 'SUBMITTED'
        ELSE status
    END
WHERE id::text = $1 AND employee_id = $2 AND status = 'PENDING_EMERGENCY'
RETURNING id::text, employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id`
		var uReason, bID *string
		if err := tx.QueryRow(ctx, query, id, actorID, urgentReason, backupEmployeeID).Scan(
			&updated.ID, &updated.EmployeeID, &updated.StartDate, &updated.EndDate,
			&updated.Days, &updated.Reason, &updated.Status, &updated.CreatedAt, &uReason, &bID,
		); err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return domain.ErrConflict
			}
			return err
		}
		if uReason != nil { updated.UrgentReason = *uReason }
		if bID != nil { updated.BackupEmployeeID = *bID }
		return event(ctx, tx, updated.ID, actorID, trace, updated.Status, updated)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("update urgent details: %w", err)
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- UpdateUrgentDetails hanya mengizinkan pengubahan jika permintaan berstatus PENDING_EMERGENCY dan actorID sesuai dengan employee_id pemohon
- Jika salah satu field baru diisi, status tetap PENDING_EMERGENCY
- Jika kedua field urgent_reason dan backup_employee_id sudah terisi, status otomatis bertransisi ke SUBMITTED
- Setiap eksekusi mencatat baris baru pada leave_events dengan trace dan status terkini

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status, field, konstanta trace, dan pembuatan permintaan cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan StatusPendingEmergency = "PENDING_EMERGENCY", field UrgentReason dan BackupEmployeeID pada struct LeaveRequest, konstanta trace LV-023 (TraceUrgentReason) dan LV-024 (TraceAssignBackup), serta error domain terkait (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupIsSelf). Perbarui NewRequest agar menggunakan fungsi guard IsMendadak(start, now). Jika pengajuan cuti mendadak, inisialisasi status menjadi StatusPendingEmergency; jika tidak, tetap StatusSubmitted.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, dan C4, gateway GW-LV-MENDADAK mengevaluasi apakah cuti diajukan kurang dari 3 hari dari tanggal mulai. Jika ya, pengajuan memasuki blok paralel dengan status PENDING_EMERGENCY hingga kedua cabang (alasan mendadak dan rekan cadangan) selesai.

```go
const (
	StatusSubmitted        Status = "SUBMITTED"
	StatusPendingEmergency Status = "PENDING_EMERGENCY"
	StatusApproved         Status = "APPROVED"
	StatusRejected         Status = "REJECTED"

	TraceSubmit       = "LV-001"
	TraceUrgentReason = "LV-023"
	TraceAssignBackup = "LV-024"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupIsSelf         = errors.New("backup employee cannot be the applicant")
)

// Pada NewRequest:
status := StatusSubmitted
if IsMendadak(start, now) {
	status = StatusPendingEmergency
}
```

**Kriteria penerimaan:**

- StatusPendingEmergency terdefinisi sebagai 'PENDING_EMERGENCY'
- NewRequest menghasilkan StatusPendingEmergency ketika IsMendadak(start, now) bernilai true
- NewRequest menghasilkan StatusSubmitted ketika IsMendadak(start, now) bernilai false

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method SubmitUrgentReason serta AssignBackup

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store untuk memuat method UpdateUrgentDetails(ctx context.Context, id, actorID string, urgentReason *string, backupEmployeeID *string, trace string) (domain.LeaveRequest, error). Tambahkan method SubmitUrgentReason dan AssignBackup pada Service. Pastikan hanya pemilik pengajuan (actorID == req.EmployeeID) yang dapat mengisi dan permintaan masih berstatus StatusPendingEmergency. Validasi panjang alasan mendadak maksimal 300 karakter dan rekan cadangan bukan diri pemohon sendiri. Pastikan Review menolak permintaan yang belum berstatus SUBMITTED (sehingga peninjauan ditolak selama masih PENDING_EMERGENCY).

**Alasan:** Menjalankan aktivitas LV-023 ('Tulis alasan cuti mendadak') dan LV-024 ('Tunjuk rekan cadangan') sebagai usecase terpisah pada blok paralel, serta memblokir atasan meninjau cuti sebelum statusnya kembali ke SUBMITTED.

```go
func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return domain.LeaveRequest{}, domain.ErrUrgentReasonRequired
	}
	if len([]rune(reason)) > 300 {
		return domain.LeaveRequest{}, domain.ErrUrgentReasonTooLong
	}
	return s.Store.UpdateUrgentDetails(ctx, requestID, actorID, &reason, nil, domain.TraceUrgentReason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	if actorID == backupID {
		return domain.LeaveRequest{}, domain.ErrBackupIsSelf
	}
	return s.Store.UpdateUrgentDetails(ctx, requestID, actorID, nil, &backupID, domain.TraceAssignBackup)
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason mengembalikan error domain.ErrUrgentReasonRequired jika alasan kosong
- SubmitUrgentReason mengembalikan error domain.ErrUrgentReasonTooLong jika alasan > 300 karakter
- AssignBackup mengembalikan domain.ErrBackupIsSelf jika backupID sama dengan actorID
- Store.UpdateUrgentDetails dipanggil dengan parameter trace yang sesuai (LV-023 atau LV-024)
- Review menolak pengajuan yang masih dalam status PENDING_EMERGENCY

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP untuk pengisian alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Daftarkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup pada Handler.Register. Tambahkan method submitUrgentReason dan assignBackup pada Handler, termasuk mapping error domain.ErrUrgentReasonRequired, domain.ErrUrgentReasonTooLong, dan domain.ErrBackupIsSelf ke kode status HTTP dan format respons yang sesuai di fail().

**Alasan:** Mengekspos API HTTP yang memungkinkan pengguna menyelesaikan kedua aktivitas paralel cuti mendadak LV-023 dan LV-024 secara independen.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)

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

- POST /api/v1/leave-requests/{id}/urgent-reason memanggil Service.SubmitUrgentReason dan mengembalikan HTTP 200 dengan data yang diperbarui
- POST /api/v1/leave-requests/{id}/backup memanggil Service.AssignBackup dan mengembalikan HTTP 200 dengan data yang diperbarui
- Error validasi menghasilkan status HTTP 400 Bad Request atau 422 Unprocessable Entity sesuai konvensi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API submitUrgentReason dan assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Perbarui tipe data LeaveRequest pada frontend/lib/api.ts untuk mencakup status 'PENDING_EMERGENCY', urgentReason, dan backupEmployeeId. Tambahkan fungsi client submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<LeaveRequest> yang memanggil endpoint backend terkait.

**Alasan:** Menyediakan fungsi klien HTTP berjenis TypeScript yang dapat dipanggil oleh komponen antarmuka pengguna untuk menyelesaikan tugas paralel LV-023 dan LV-024.

```tsx
/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason mengirim POST ke /leave-requests/${id}/urgent-reason dengan payload JSON { reason }
- assignBackupEmployee mengirim POST ke /leave-requests/${id}/backup dengan payload JSON { backupEmployeeId }
- Tipe LeaveRequest menyertakan status 'PENDING_EMERGENCY' serta properti urgentReason dan backupEmployeeId opsional

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tampilkan progres cabang paralel dan formulir pelengkap cuti mendadak

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk menyaring permintaan cuti aktor yang berstatus PENDING_EMERGENCY. Tampilkan panel pelengkap cuti mendadak yang merinci progres dua cabang paralel (alasan mendadak dan rekan cadangan). Tampilkan status selesai (✓ Selesai) atau belum diisi/dipilih. Jika cabang belum selesai, tampilkan UrgentReasonForm dan/atau LeaveBackupForm secara inline. Teruskan callback reload agar daftar diperbarui saat salah satu cabang tersimpan.

**Alasan:** Sesuai alur BPMN C3, stack XOR-AND cuti mendadak memerlukan kedua cabang (Tulis alasan cuti mendadak dan Tunjuk rekan cadangan) selesai sebelum maju ke peninjauan. Pemohon perlu melihat status kemajuan cabang yang masih terbuka atau sudah selesai dan mengisi kekurangannya.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupForm } from "./leave-backup-form";
import { formatRange } from "./status";

// Di dalam komponen LeaveWorkspace:
const pendingEmergencyRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "PENDING_EMERGENCY"
);

// Pada JSX di bawah LeaveRequestForm:
{pendingEmergencyRequests.map((req) => (
  <section key={req.id} className="leave-card leave-urgent-progress" aria-labelledby={`urgent-progress-${req.id}`}>
    <h3 id={`urgent-progress-${req.id}`}>Lengkapi Pengajuan Cuti Mendadak</h3>
    <p className="leave-muted">Periode: {formatRange(req.startDate, req.endDate)}</p>
    <ul className="leave-checklist">
      <li className={req.urgentReason ? "is-done" : "is-pending"}>
        Alasan cuti mendadak: {req.urgentReason ? "✓ Selesai" : "Belum diisi"}
      </li>
      <li className={req.backupEmployeeId ? "is-done" : "is-pending"}>
        Rekan cadangan: {req.backupEmployeeId ? "✓ Selesai" : "Belum dipilih"}
      </li>
    </ul>
    {!req.urgentReason && (
      <UrgentReasonForm actorId={actorId} requestId={req.id} onSaved={reload} />
    )}
    {!req.backupEmployeeId && (
      <LeaveBackupForm actorId={actorId} requestId={req.id} employees={employees} onSaved={reload} />
    )}
  </section>
))}
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak pemohon dengan status PENDING_EMERGENCY merender panel progres kelengkapan.
- Status penyelesaian masing-masing cabang ditampilkan secara jelas (selesai vs belum selesai).
- Formulir alasan mendadak dan formulir rekan cadangan hanya ditampilkan jika field terkait belum terisi pada rekaman permintaan.
- Menyelesaikan salah satu form memanggil reload dan memperbarui status progres.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Daftarkan label status PENDING_EMERGENCY pada pemetaan label status

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui pemetaan STATUS_LABEL pada frontend/features/leave/status.ts untuk memetakan status PENDING_EMERGENCY ke label ramah pengguna 'Lengkapi Data Mendadak'. Pemetaan ini digunakan oleh tabel pengajuan (LeaveList) dan panel status di antarmuka pengguna.

**Alasan:** Sesuai checklist ui.status_label untuk C4 dan C5, status baru PENDING_EMERGENCY memerlukan label tampilan yang konsisten dan representasi teks yang jelas pada daftar antarmuka.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_EMERGENCY: "Lengkapi Data Mendadak",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_EMERGENCY'] bernilai 'Lengkapi Data Mendadak'.
- TypeScript mengizinkan properti PENDING_EMERGENCY tanpa error tipe pada objek Record<LeaveStatus, string>.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Tampilkan data alasan mendadak dan rekan cadangan pada daftar riwayat cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui komponen LeaveList pada frontend/features/leave/leave-list.tsx untuk menampilkan informasi data tambahan cuti mendadak (alasan cuti mendadak dan rekan cadangan) di bawah baris atau kolom catatan/detail saat tersedia, serta memastikan lencana status status--pending_emergency menggunakan label dari STATUS_LABEL.

**Alasan:** Sesuai checklist ui.status_label untuk C4 dan C5, daftar dan panel yang menampilkan rekaman cuti perlu memperlihatkan data dari langkah-langkah baru yang telah diisi pemohon.

```tsx
// Pada tbody LeaveList di dalam pemetaan requests.map((r) => ...):
<tr key={r.id}>
  {showEmployee && <td>{r.employeeName}</td>}
  <td>{formatRange(r.startDate, r.endDate)}</td>
  <td>{r.days}</td>
  <td>
    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
      {STATUS_LABEL[r.status]}
    </span>
  </td>
  <td className="leave-muted">
    {r.reviewNote && <div>Catatan Atasan: {r.reviewNote}</div>}
    {r.urgentReason && <div>Alasan Mendadak: {r.urgentReason}</div>}
    {r.backupEmployeeId && <div>Cadangan ID: {r.backupEmployeeId}</div>}
    {!r.reviewNote && !r.urgentReason && !r.backupEmployeeId && "—"}
  </td>
</tr>
```

**Kriteria penerimaan:**

- Kolom status menampilkan label 'Lengkapi Data Mendadak' bila status permintaan adalah PENDING_EMERGENCY.
- Jika urgentReason atau backupEmployeeId tersedia, informasinya ditampilkan pada kolom catatan/detail pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen formulir alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir UrgentReasonForm pada frontend/features/leave/urgent-reason-form.tsx dengan prop actorId, requestId, dan onSaved. Formulir menyediakan textarea untuk input alasan cuti mendadak dengan validasi wajib diisi dan maksimal 300 karakter. Saat dikirim, fungsi memanggil submitUrgentReason dari lib/api.ts dan memicu callback onSaved ketika berhasil.

**Alasan:** Sesuai aktivitas baru C4 'Tulis alasan cuti mendadak' (LV-023) dengan catatan diagram bahwa alasan mendadak wajib diisi dan paling banyak 300 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason, type LeaveRequest, APIError } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSaved: (request: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onSaved }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan mendadak paling banyak 300 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await submitUrgentReason(actorId, requestId, trimmed);
      onSaved(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-urgent-form" onSubmit={handleSubmit}>
      <label className="leave-urgent-form__label" htmlFor={`urgent-reason-${requestId}`}>
        Alasan Cuti Mendadak (wajib, maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Tuliskan alasan mengapa cuti diajukan mendadak..."
        required
      />
      <div className="leave-urgent-form__footer">
        <small className="leave-muted">{reason.length}/300</small>
        <button type="submit" disabled={submitting}>
          {submitting ? "Menyimpan..." : "Simpan Alasan"}
        </button>
      </div>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 300 karakter dan atribut required.
- Menolak pengiriman jika alasan kosong atau spasi saja dengan menampilkan pesan error validasi.
- Memanggil client API submitUrgentReason dengan parameter actorId, requestId, dan reason.
- Memanggil callback onSaved dengan payload pembaruan setelah permintaan API berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S12. Buat komponen formulir penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir LeaveBackupForm pada frontend/features/leave/leave-backup-form.tsx yang menerima prop actorId, requestId, employees, dan onSaved. Formulir merender dropdown pilihan rekan cadangan dengan memfilter daftar karyawan sehingga pemohon sendiri (actorId) dikecualikan. Saat dikirim, formulir memanggil assignBackupEmployee dan memicu onSaved.

**Alasan:** Sesuai aktivitas baru C5 'Tunjuk rekan cadangan' (LV-024) dengan aturan bahwa rekan cadangan adalah karyawan lain, bukan pemohon.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupEmployee, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSaved: (request: LeaveRequest) => void;
}

export function LeaveBackupForm({ actorId, requestId, employees, onSaved }: LeaveBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const peers = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    if (backupId === actorId) {
      setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await assignBackupEmployee(actorId, requestId, backupId);
      onSaved(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan rekan cadangan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-backup-form" onSubmit={handleSubmit}>
      <label className="leave-backup-form__label" htmlFor={`backup-${requestId}`}>
        Tunjuk Rekan Cadangan
      </label>
      <select
        id={`backup-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {peers.map((peer) => (
          <option key={peer.id} value={peer.id}>
            {peer.name} ({peer.role})
          </option>
        ))}
      </select>
      <button type="submit" disabled={submitting || !backupId}>
        {submitting ? "Menyimpan..." : "Tunjuk Cadangan"}
      </button>
      {error && <p className="leave-error">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan tidak memuat nama pemohon (actorId) dalam daftar dropdown.
- Pengiriman formulir tanpa memilih rekan cadangan menampilkan pesan validasi error.
- Memanggil client API assignBackupEmployee dengan parameter actorId, requestId, dan backupId.
- Memanggil callback onSaved setelah mutasi penunjukan rekan cadangan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan aturan styling untuk kartu progres, form alasan mendadak, dan form rekan cadangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12

Tambahkan kelas CSS .leave-urgent-progress, .leave-checklist, .leave-urgent-form, .leave-backup-form, serta badge status .leave-status--pending_emergency pada frontend/features/leave/leave.css. Gunakan token variabel CSS dari globals.css seperti --color-line, --color-pending, --color-pending-bg, --color-approved, dan --space.

**Alasan:** Sesuai kebutuhan tampilan untuk formulir C4 dan C5 serta penampil progres paralel C3 agar konsisten dengan antarmuka dan tema Simple Cuti.

```css
.leave-urgent-progress {
  border-left: 4px solid var(--color-pending);
  margin-bottom: var(--space);
}

.leave-checklist {
  list-style: none;
  padding: 0;
  margin: var(--space) 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-checklist li.is-done {
  color: var(--color-approved);
  font-weight: 600;
}

.leave-checklist li.is-pending {
  color: var(--color-pending);
}

.leave-urgent-form,
.leave-backup-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: var(--space);
  padding-top: var(--space);
  border-top: 1px solid var(--color-line);
}

.leave-urgent-form__footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.leave-status--pending_emergency {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas .leave-urgent-progress menampilkan aksen garis tepi kiri berwarna kuning/pending.
- Status item pada checklist menunjukkan warna hijau/approved saat selesai dan kuning/pending saat belum selesai.
- Formulir alasan mendadak dan rekan cadangan memiliki layout terpisah yang rapi dengan pembatas garis atas.
- Lencana status leave-status--pending_emergency memiliki warna latar dan teks sesuai token pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah pengujian percabangan cuti mendadak pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan fungsi pengujian TestSubmitMendadakBranch pada backend/internal/leave/application/service_test.go untuk memverifikasi bahwa pengajuan dengan selisih waktu kurang dari 3 hari dari waktu pengajuan menghasilkan status PENDING_EMERGENCY dan mencatat trace LV-001.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], perubahan alur menambahkan gate cuti mendadak ketika tanggal mulai kurang dari 3 hari setelah pengajuan.

```go
func TestSubmitMendadakBranch(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Pengajuan H+1 (< 3 hari) dikategorikan mendadak
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	got, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusPendingEmergency {
		t.Fatalf("want status %s, got %s", domain.StatusPendingEmergency, got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitMendadakBranch berhasil lulus saat dieksekusi dengan `go test ./internal/leave/application`.
- Status dari permintaan cuti yang diajukan < 3 hari terverifikasi adalah StatusPendingEmergency.
- Store mencatat trace TraceSubmit (LV-001) pada log event.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Perbarui unit test domain untuk memverifikasi cabang bukan mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Memperbarui atau melengkapi pengujian di backend/internal/leave/domain/leave_request_test.go untuk memastikan fungsi domain NewRequest mengembalikan status StatusSubmitted jika tanggal mulai >= 3 hari dari waktu pengajuan (cabang 'Tidak'), dan StatusPendingEmergency jika < 3 hari.

**Alasan:** Menjalankan keputusan analis C2 [test.branches] guna memastikan evaluasi guard IsMendadak pada lapisan domain menghasilkan status yang sesuai spesifikasi flow.

```go
func TestNewRequestCutiMendadakBranching(t *testing.T) {
	// >= 3 hari: StatusSubmitted
	reg, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil || reg.Status != StatusSubmitted {
		t.Fatalf("want StatusSubmitted, got status %v err %v", reg.Status, err)
	}
	// < 3 hari: StatusPendingEmergency (misal tanggal mulai = day(11), now = day(10))
	urg, err := NewRequest(rina, day(11), day(12), "Urusan keluarga", now)
	if err != nil || urg.Status != StatusPendingEmergency {
		t.Fatalf("want StatusPendingEmergency, got status %v err %v", urg.Status, err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./internal/leave/domain` berhasil lulus tanpa error.
- Pengajuan >= 3 hari menghasilkan status SUBMITTED.
- Pengajuan < 3 hari menghasilkan status PENDING_EMERGENCY.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Uji kelengkapan cabang paralel sebelum peninjauan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Menambahkan skenario uji pada backend/internal/leave/application/service_test.go untuk memastikan bahwa pada cuti biasa peninjauan langsung diizinkan, sedangkan pada cuti mendadak peninjauan ditolak jika salah satu cabang belum selesai dan baru diizinkan saat kedua cabang (alasan mendadak & rekan cadangan) selesai.

**Alasan:** Memenuhi checklist test.branches untuk XOR-AND stack (C3) dan cabang 'Tidak' (C2) sesuai catatan perancangan.

```go
func TestUrgentLeaveParallelCompletionBeforeReview(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	req, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Belum selesai cabang: review harus ditolak
	_, err := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err == nil {
		t.Fatal("want error reviewing pending emergency leave, got nil")
	}

	// Selesaikan salah satu cabang (alasan mendadak saja)
	req, _ = svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "Alasan valid")
	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err == nil {
		t.Fatal("want error reviewing leave with only 1 branch completed")
	}

	// Selesaikan cabang kedua (rekan cadangan)
	req, _ = svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-dimas")
	if req.Status != domain.StatusSubmitted {
		t.Fatalf("want status SUBMITTED after both branches done, got %s", req.Status)
	}
	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("review should succeed after both branches done, got: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi status permintaan cuti mendadak bertransisi menjadi SUBMITTED hanya setelah alasan mendadak dan rekan cadangan diisi.
- Panggilan Review gagal jika status pengajuan masih PENDING_EMERGENCY.
- Panggilan Review berhasil setelah kedua data paralel dilengkapi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S17. Perbarui pengujian UI form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Memperbarui pengujian di frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi pemanggilan submitLeaveRequest saat cuti mendadak dan pengembalian respons dengan status PENDING_EMERGENCY.

**Alasan:** Sesuai checklist test.ui untuk C3: memverifikasi bahwa respons pengajuan cuti mendadak ditangani dengan baik oleh form pengajuan dan callback onSubmitted.

```tsx
  it("handles urgent leave response with PENDING_EMERGENCY status", async () => {
    const urgentResp = { id: "r-urg", status: "PENDING_EMERGENCY" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(urgentResp);
    const onSubmitted = vi.fn();
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

    await fill("2026-11-11", "2026-11-12", "Urusan mendadak");

    expect(submit).toHaveBeenCalledWith("e-rina", {
      startDate: "2026-11-11",
      endDate: "2026-11-12",
      reason: "Urusan mendadak",
    });
    expect(onSubmitted).toHaveBeenCalledWith(urgentResp);
  });
```

**Kriteria penerimaan:**

- `npm test frontend/features/leave/leave-request-form.test.tsx` berhasil lulus.
- Spion submitLeaveRequest menerima parameter tanggal dan alasan dengan benar.
- Callback onSubmitted terpanggil dengan objek request berstatus PENDING_EMERGENCY.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S18. Sesuaikan pengujian alur pengajuan dan persetujuan HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Menyesuaikan `TestSubmitThenApprove` pada backend/internal/leave/adapter/http/handler_test.go dengan memastikan payload pengajuan tanggal berada >= 3 hari dari tanggal berjalan agar langsung berstatus SUBMITTED dan dapat disetujui tanpa terhambat blok paralel cuti mendadak.

**Alasan:** Sesuai checklist test.existing untuk C3: tes eksisting alur submit-lalu-approve perlu dipastikan tetap valid pada cabang 'Tidak' (cuti normal).

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Pastikan payload valid menggunakan tanggal >= 3 hari dari waktu sistem
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	status := body["data"].(map[string]any)["status"].(string)
	if status != "SUBMITTED" {
		t.Fatalf("want SUBMITTED, got %s", status)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `go test ./internal/leave/adapter/http -run TestSubmitThenApprove` berhasil lulus.
- Permintaan dibuat dengan status SUBMITTED dan dapat langsung disetujui manajer.
- Log event mencatat trace LV-001 dan LV-003 secara berurutan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S19. Tambah unit test pengisian alasan cuti mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan TestSubmitUrgentReason pada backend/internal/leave/application/service_test.go untuk menguji pengisian alasan mendadak: validasi wajib diisi, validasi string melebihi 300 karakter, verifikasi bahwa hanya pemohon yang dapat mengisi, serta pencatatan trace event TraceUrgentReason (LV-023).

**Alasan:** Sesuai checklist test.flow untuk C4: menguji alur transisi aktivitas baru 'Tulis alasan cuti mendadak', pemeriksaan hak akses, dan batas 300 karakter.

```go
func TestSubmitUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"}
	req, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Alasan kosong ditolak
	_, err := svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "   ")
	if !errors.Is(err, domain.ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Lebih dari 300 karakter ditolak
	longReason := strings.Repeat("a", 301)
	_, err = svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, longReason)
	if !errors.Is(err, domain.ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// Sukses mengisi alasan
	updated, err := svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "Ada keperluan keluarga mendesak")
	if err != nil || updated.UrgentReason != "Ada keperluan keluarga mendesak" {
		t.Fatalf("failed to submit valid reason: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi penolakan alasan kosong dengan ErrUrgentReasonRequired.
- Pengujian memverifikasi penolakan alasan > 300 karakter dengan ErrUrgentReasonTooLong.
- Alasan valid berhasil disimpan dan menghasilkan trace TraceUrgentReason (LV-023).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Buat komponen tes form alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 95%

Bergantung pada: S13

Membuat file tes frontend/features/leave/urgent-reason-form.test.tsx untuk memverifikasi rendering komponen UrgentReasonForm, validasi batas karakter dan teks wajib diisi, serta pemanggilan API submitUrgentReason saat submit.

**Alasan:** Sesuai checklist test.ui untuk C4: menguji tampilan komponen form alasan mendadak dan payload yang dikirim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits urgent reason and triggers onSaved", async () => {
    const updated = { id: "r1", urgentReason: "Keluarga sakit" } as api.LeaveRequest;
    const submitSpy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onSaved = vi.fn();
    const user = userEvent.setup();

    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSaved={onSaved} />);

    const textarea = screen.getByRole("textbox");
    await user.type(textarea, "Keluarga sakit");
    await user.click(screen.getByRole("button", { name: /simpan|kirim/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit");
    expect(onSaved).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- `npm test frontend/features/leave/urgent-reason-form.test.tsx` berhasil lulus.
- Komponen merender textarea dengan batas maksimal 300 karakter.
- submitUrgentReason dipanggil dengan argumen yang tepat saat formulir disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S21. Tambah integration test endpoint penunjukan rekan cadangan dan alasan mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan skenario pada backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/backup dan POST /api/v1/leave-requests/{id}/urgent-reason, termasuk penolakan saat pemohon menunjuk dirinya sendiri sebagai rekan cadangan (error ErrBackupIsSelf / BACKUP_IS_SELF).

**Alasan:** Sesuai checklist test.flow untuk C5: menguji transisi endpoint HTTP penunjukan rekan cadangan dan aturan bisnis bahwa rekan cadangan tidak boleh pemohon sendiri.

```go
func TestAssignBackupAndUrgentReasonEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentBody := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Mendesak"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentBody)
	id := body["data"].(map[string]any)["id"].(string)

	// Menunjuk diri sendiri harus ditolak
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "BACKUP_IS_SELF" {
		t.Fatalf("want BACKUP_IS_SELF, got %d %v", code, res)
	}

	// Menunjuk rekan lain berhasil
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- `go test ./internal/leave/adapter/http -run TestAssignBackup` berhasil lulus.
- Penunjukan rekan cadangan dengan employeeId milik pemohon sendiri mengembalikan status HTTP 422 Unprocessable Entity dengan kode error BACKUP_IS_SELF.
- Penunjukan rekan cadangan yang valid berhasil dengan status HTTP 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Buat komponen tes form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · `LeaveBackupFormTest` · disimpulkan · 95%

Bergantung pada: S13

Membuat file tes frontend/features/leave/leave-backup-form.test.tsx untuk menguji rendering daftar karyawan (dengan memfilter pemohon sendiri keluar dari opsi), validasi input, dan pemanggilan assignBackupEmployee saat submit.

**Alasan:** Sesuai checklist test.ui untuk C5: memverifikasi fungsionalitas komponen antarmuka penunjukan rekan cadangan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupForm", () => {
  it("excludes the actor from options and calls assignBackupEmployee on submit", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assignSpy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(updated);
    const onSaved = vi.fn();
    const user = userEvent.setup();

    render(
      <LeaveBackupForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSaved={onSaved} />
    );

    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
    expect(screen.getByText(/Dimas/)).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /simpan|tunjuk/i }));

    expect(assignSpy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSaved).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- `npm test frontend/features/leave/leave-backup-form.test.tsx` berhasil lulus.
- Dropdown pilihan rekan cadangan tidak memuat nama pemohon (e-rina).
- Pemanggilan fungsi API assignBackupEmployee dieksekusi dengan actorId, requestId, dan backupId yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem dari tanggal mulai dan tanggal pengajuan, bukan input manual/pilihan yang dipilih pengguna pada layar formulir.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan 'Mendadak' dihitung otomatis oleh logika domain/sistem berdasarkan data tanggal pengajuan dan tanggal mulai, bukan merupakan enum nilai keputusan yang dikirim melalui request payload API oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' langsung mengarah ke status eksisting (SUBMITTED) menuju peninjauan atasan tanpa memerlukan transisi status khusus atau state guard baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan perbandingan tanggal mulai dan tanggal pengajuan ('kurang dari 3 hari setelah tanggal pengajuan'), sehingga tidak ada input/opsi manual yang dipilih oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint atau parameter payload keputusan baru pada API karena penentuan cabang 'Tidak' dilakukan secara otomatis oleh sistem dari tanggal pengajuan dan tanggal mulai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S18)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S22)

## Asumsi

- Perhitungan selisih hari untuk 'kurang dari 3 hari setelah tanggal pengajuan' didasarkan pada perbandingan kalender antara tanggal pengajuan (now) dan tanggal mulai cuti (start_date).
- Perhitungan selisih 3 hari untuk cuti mendadak dihitung dari tanggal kalender pengajuan (now) ke tanggal mulai cuti (start_date).
- Pengajuan cuti yang diajukan dengan tanggal mulai kurang dari 3 hari dari tanggal pembuatan langsung dikenali sebagai cuti mendadak oleh sistem.
- Kedua cabang paralel dapat diselesaikan secara independen oleh karyawan pemohon dalam urutan bebas sebelum status berubah menjadi siap ditinjau oleh atasan.
- Pengisian alasan cuti mendadak dilakukan oleh karyawan pemilik pengajuan setelah pengajuan awal terdeteksi sebagai cuti mendadak.
- Data pengajuan cuti berstatus menunggu kelengkapan cuti mendadak hingga kedua cabang paralel (alasan mendadak dan rekan cadangan) selesai.
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil melalui endpoint pegawai yang sudah tersedia (/api/v1/employees).

## Risiko

- Apakah tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diselesaikan dalam dua pemanggilan API/transaksi terpisah atau bisa diselesaikan sekaligus oleh pemohon saat pengajuan?
- Bagaimana penanganan batas waktu (timeout/cancellation) jika pemohon tidak kunjung mengisi alasan mendadak atau menunjuk rekan cadangan saat permintaan berada dalam status PENDING_EMERGENCY?
- Bagaimana penanganan pembatalan cuti jika karyawan tidak menyelesaikan salah satu cabang paralel (alasan mendadak atau rekan cadangan) dalam batas waktu tertentu?
- Apakah ada kriteria tertentu bagi rekan cadangan selain bukan diri pemohon sendiri (misalnya rekan dalam departemen atau unit kerja yang sama)?
- Jika pengguna merefresh halaman sebelum mengisi salah satu cabang, formulir harus tetap dapat mengidentifikasi cabang mana yang telah selesai berdasarkan field req.urgentReason dan req.backupEmployeeId dari API.
- Perhitungan selisih 'kurang dari 3 hari' dapat terpengaruh oleh perbedaan zona waktu antara server aplikasi dan basis data jika waktu pengajuan dan tanggal mulai tidak dinormalisasi.
- Kondisi balapan (race condition) saat kedua cabang paralel diisi bersamaan dapat terjadi jika konkurensi pada pembaruan status tidak dikelola dalam transaksi atau penguncian baris.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/internal/leave/domain/cuti_mendadak.go`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateUrgentDetails`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-urgent-progress`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitMendadakBranch`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignBackup`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 154662 tokens · 174 s
