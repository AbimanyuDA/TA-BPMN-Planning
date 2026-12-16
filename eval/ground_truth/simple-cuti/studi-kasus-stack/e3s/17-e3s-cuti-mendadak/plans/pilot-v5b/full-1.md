# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:01 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak dengan percabangan otomatis (XOR) dan pemenuhan tugas paralel (AND stack) untuk mengisi alasan serta menunjuk rekan cadangan. Rencana mencakup migrasi basis data, logika domain, endpoint API, antarmuka pengguna, dan rangkaian pengujian yang komprehensif tanpa melanggar batasan proses bisnis.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian alasan cuti mendadak harus diselesaikan bersamaan dengan penunjukan rekan cadangan dalam satu form gabungan atau sebagai dua aksi terpisah di antarmuka pengguna?
- **Perlu dikonfirmasi**: Apakah rekan cadangan harus memiliki departemen atau peran yang sama dengan pemohon, atau bebas memilih karyawan manapun selain dirinya sendiri?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S16 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S13 | S17, S18, S19, S20 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S18, S21, S22, S23 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11, S12, S13 | S18, S24, S25 |

## Langkah per lapisan

### Database

#### S1. Tambah skema pendukung cuti mendadak dan status penantian pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Membuat migration up 000003 untuk memperbarui batasan status pada leave_requests dengan menambahkan 'PENDING_DETAILS', menambahkan kolom 'urgent_reason' (maksimal 300 karakter), kolom 'backup_employee_id' yang berelasi ke employees(id), serta constraint bahwa backup_employee_id tidak boleh sama dengan employee_id.

**Alasan:** Sesuai aturan bisnis pada C1-C5, cuti mendadak membutuhkan pengisian alasan mendadak (maks 300 karakter) dan penunjukan rekan cadangan (karyawan lain). Permintaan cuti yang masuk ke blok paralel harus menunggu dalam status PENDING_DETAILS sebelum lengkap dan beralih ke SUBMITTED untuk ditinjau atasan.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('PENDING_DETAILS', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR (char_length(urgent_reason) BETWEEN 1 AND 300)),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT leave_requests_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan ke tabel leave_requests
- Status 'PENDING_DETAILS' dapat disimpan tanpa melanggar check constraint status
- Penyimpanan backup_employee_id yang sama dengan employee_id ditolak oleh constraint leave_requests_backup_not_self
- Penyimpanan urgent_reason lebih dari 300 karakter ditolak oleh check constraint

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat rollback skema pendukung cuti mendadak pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Membuat migration down 000003 untuk menghapus kolom urgent_reason, backup_employee_id, dan mengembalikan check constraint status hanya untuk ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi up memerlukan berkas rollback down yang simetris sesuai konvensi repositori database migrations.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_backup_not_self;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS backup_employee_id;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS urgent_reason;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan skema leave_requests seperti semula
- Status 'PENDING_DETAILS' ditolak oleh check constraint setelah migrasi di-rollback

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan method persistensi untuk melengkapi data alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan method pada Store untuk memperbarui alasan mendadak (SaveUrgentReason) dan rekan cadangan (SaveBackupEmployee), serta sinkronisasi status ke 'SUBMITTED' saat kedua field telah terisi lengkap dalam transaksi terisolasi.

**Alasan:** Mendukung eksekusi task paralel 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'. Setelah kedua cabang terpenuhi, permintaan cuti berpindah dari PENDING_DETAILS ke SUBMITTED agar muncul pada antrean 'Tinjau permintaan cuti'.

```go
func (s Store) CompleteUrgentDetails(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = COALESCE($2, urgent_reason),
    backup_employee_id = COALESCE($3, backup_employee_id),
    status = CASE 
        WHEN COALESCE($2, urgent_reason) IS NOT NULL AND COALESCE($3, backup_employee_id) IS NOT NULL THEN 'SUBMITTED'
        ELSE status
    END
WHERE id::text = $1 AND status = 'PENDING_DETAILS'`, req.ID, req.UrgentReason, req.BackupEmployeeID)
		if err != nil { return fmt.Errorf("update urgent details: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Permintaan cuti berstatus PENDING_DETAILS dapat mengupdate urgent_reason dan backup_employee_id
- Status berubah menjadi SUBMITTED secara otomatis ketika kedua nilai (urgent_reason dan backup_employee_id) sudah tidak NULL
- Mencatat leave_events baru setelah perubahan detail cuti mendadak disimpan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain cuti untuk mendukung status, validasi, dan kelengkapan cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status StatusPendingDetails ('PENDING_DETAILS'), konstanta TraceUrgentReason ('LV-023') dan TraceBackupEmployee ('LV-024'), error domain ErrBackupSelf, ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrNotPendingDetails, serta field UrgentReason (*string) dan BackupEmployeeID (*string) pada struct LeaveRequest. Menambahkan method IsMendadak(start, now time.Time) bool yang mengembalikan true jika start.Sub(now) < 3*24*time.Hour (sesuai aturan gateway GW-LV-MENDADAK: tanggal mulai kurang dari 3 hari setelah tanggal pengajuan). Memperbarui NewRequest agar menginisialisasi status StatusPendingDetails apabila pengajuan tergolong mendadak, atau StatusSubmitted bila tidak mendadak. Menambahkan method validasi domain untuk pengisian alasan mendadak (wajib diisi, <= 300 karakter) dan penunjukan rekan cadangan (karyawan lain, tidak boleh pemohon sendiri).

**Alasan:** Sesuai keputusan analis pada C1, C2, C3, C4, dan C5 serta diagram BPMN, gateway keputusan 'Cuti mendadak?' mengarahkan ke status penantian PENDING_DETAILS saat pengajuan kurang dari 3 hari dari pengajuan (split XOR-AND stack), dan melarang penunjukan diri sendiri atau alasan kosong/terlalu panjang.

```go
const StatusPendingDetails Status = "PENDING_DETAILS"
const (
	TraceUrgentReason = "LV-023"
	TraceBackupEmployee = "LV-024"
)
var (
	ErrBackupSelf = errors.New("backup employee cannot be the applicant")
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong = errors.New("urgent reason exceeds 300 characters")
	ErrNotPendingDetails = errors.New("request is not pending urgent details")
)
func IsMendadak(start, now time.Time) bool {
	// kurang dari 3 hari setelah tanggal pengajuan
	return start.Before(now.Truncate(24*time.Hour).Add(3 * 24 * time.Hour))
}
```

**Kriteria penerimaan:**

- StatusPendingDetails bernilai string 'PENDING_DETAILS'.
- IsMendadak mengembalikan true jika tanggal mulai kurang dari 3 hari sejak tanggal pengajuan (now).
- NewRequest menghasilkan status StatusPendingDetails jika IsMendadak bernilai true, dan StatusSubmitted jika false.
- Error ErrBackupSelf dikembalikan jika backup employee sama dengan ID pemohon.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method use case untuk pemenuhan cuti mendadak dan guard review

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan method CompleteUrgentDetails(ctx context.Context, req domain.LeaveRequest, trace string) error pada interface Store. Menambahkan method usecase SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) dan AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) (domain.LeaveRequest, error), serta SubmitUrgentDetails(ctx context.Context, actorID, requestID string, in UrgentDetailsInput) (domain.LeaveRequest, error). Memastikan hanya pemohon asli yang dapat melengkapi alasan mendadak dan rekan cadangan pada pengajuan berstatus PENDING_DETAILS. Memperbarui Review agar menolak pengajuan dengan ErrNotSubmitted jika status masih PENDING_DETAILS (guard setelah XOR-AND stack selesai).

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5, masing-masing cabang paralel atau pemenuhan detail mendadak harus diterapkan melalui application service dan dicatat trace event-nya (LV-023 dan LV-024). Task review (LV-002) harus menolak permohonan yang belum lengkap.

```go
type UrgentDetailsInput struct {
	UrgentReason     *string `json:"urgentReason"`
	BackupEmployeeID *string `json:"backupEmployeeId"`
}

func (s Service) SubmitUrgentDetails(ctx context.Context, actorID, requestID string, in UrgentDetailsInput) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actorID { return domain.LeaveRequest{}, domain.ErrForbidden }
	if req.Status != domain.StatusPendingDetails { return domain.LeaveRequest{}, domain.ErrNotPendingDetails }
	if in.BackupEmployeeID != nil && *in.BackupEmployeeID == actorID {
		return domain.LeaveRequest{}, domain.ErrBackupSelf
	}
	if in.UrgentReason != nil {
		r := strings.TrimSpace(*in.UrgentReason)
		if r == "" { return domain.LeaveRequest{}, domain.ErrUrgentReasonRequired }
		if len([]rune(r)) > 300 { return domain.LeaveRequest{}, domain.ErrUrgentReasonTooLong }
		req.UrgentReason = &r
	}
	if in.BackupEmployeeID != nil { req.BackupEmployeeID = in.BackupEmployeeID }
	trace := domain.TraceUrgentReason
	if in.BackupEmployeeID != nil && in.UrgentReason == nil { trace = domain.TraceBackupEmployee }
	if err := s.Store.CompleteUrgentDetails(ctx, req, trace); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Request(ctx, requestID)
}
```

**Kriteria penerimaan:**

- SubmitUrgentDetails menolak jika actorID bukan pemohon (ErrForbidden).
- SubmitUrgentDetails menolak jika status bukan PENDING_DETAILS (ErrNotPendingDetails).
- Penunjukan rekan cadangan menolak jika backup ID sama dengan actorID (ErrBackupSelf).
- Alasan mendadak diverifikasi wajib diisi dan maksimal 300 karakter.
- Review menolak pengajuan jika status bukan SUBMITTED (menolak PENDING_DETAILS).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan HTTP endpoints dan error mapping untuk pengisian alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Menambahkan rute HTTP baru pada Handler.Register:
- POST /api/v1/leave-requests/{id}/urgent-reason
- POST /api/v1/leave-requests/{id}/backup
- POST /api/v1/leave-requests/{id}/urgent-details
Membuat method handler untuk membaca body request, memvalidasi input, dan memanggil Service.SubmitUrgentDetails. Menambahkan entri pada daftar failures untuk memetakan ErrBackupSelf (422, 'BACKUP_SELF'), ErrUrgentReasonRequired (422, 'URGENT_REASON_REQUIRED'), ErrUrgentReasonTooLong (422, 'URGENT_REASON_TOO_LONG'), dan ErrNotPendingDetails (409, 'INVALID_STATUS').

**Alasan:** Mengimplementasikan API layer untuk task LV-023 (Tulis alasan cuti mendadak) dan LV-024 (Tunjuk rekan cadangan) serta endpoint penyelesaian cabang paralel sesuai keputusan arsitektur.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-details", h.submitUrgentDetails)

func (h Handler) submitUrgentDetails(w http.ResponseWriter, r *http.Request) {
	var in application.UrgentDetailsInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitUrgentDetails(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/urgent-details berhasil mengembalikan data LeaveRequest terbaru dengan status 200 OK.
- Request dengan backup employee yang sama dengan pemohon mengembalikan status 422 dan code 'BACKUP_SELF'.
- Request dengan alasan mendadak melebihi 300 karakter mengembalikan status 422 dan code 'URGENT_REASON_TOO_LONG'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk melengkapi data cuti mendadak

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Menambahkan tipe UrgentDetailsInput dan fungsi client API submitUrgentDetails, submitUrgentReason, dan assignBackupEmployee pada frontend/lib/api.ts yang memanggil endpoint backend dengan menyertakan actorId dan id pengajuan.

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5 untuk kebutuhan interaksi UI form pemenuhan alasan mendadak dan penunjukan rekan cadangan.

```typescript
export interface UrgentDetailsInput {
  urgentReason?: string;
  backupEmployeeId?: string;
}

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

/** Selesaikan detail cuti mendadak */
export function submitUrgentDetails(actorId: string, id: string, input: UrgentDetailsInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/urgent-details`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitUrgentReason mengirim POST ke /api/v1/leave-requests/{id}/urgent-reason dengan payload { reason }.
- Fungsi assignBackupEmployee mengirim POST ke /api/v1/leave-requests/{id}/backup dengan payload { backupEmployeeId }.
- Fungsi submitUrgentDetails mengirim POST ke /api/v1/leave-requests/{id}/urgent-details dan mengembalikan data LeaveRequest.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan label status PENDING_DETAILS pada pemetaan STATUS_LABEL

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL pada frontend/features/leave/status.ts untuk memetakan nilai status baru 'PENDING_DETAILS' ke label bahasa Indonesia 'Menunggu Kelengkapan'. Hal ini memungkinkan badge status pada daftar pengajuan dan komponen panel menampilkan teks yang ramah pengguna.

**Alasan:** Sesuai migration 000003 dan pembaruan entitas domain, status cuti kini memiliki nilai baru 'PENDING_DETAILS' ketika pengajuan tergolong cuti mendadak dan masih menunggu alasan serta penunjukan rekan cadangan.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  PENDING_DETAILS: "Menunggu Kelengkapan",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_DETAILS'] bernilai 'Menunggu Kelengkapan'
- TypeScript tidak menghasilkan type error pada pengecekan Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Tambahkan panel progres dan pengisian kelengkapan cuti mendadak pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk mendeteksi pengajuan milik pengguna yang berstatus 'PENDING_DETAILS'. Tampilkan panel 'Kelengkapan Cuti Mendadak' yang menampilkan progres dari stack paralel: indikator apakah alasan mendadak sudah diisi dan apakah rekan cadangan sudah dipilih. Render UrgentReasonForm dan BackupEmployeeForm untuk setiap item yang belum lengkap, serta panggil reload data ketika salah satu form berhasil disimpan.

**Alasan:** Sesuai perubahan C3 (XOR-AND stack), ketika pengajuan terdeteksi mendadak, pemohon harus menyelesaikan kedua cabang paralel ('Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan') sebelum pengajuan berpindah ke status 'SUBMITTED' untuk dapat ditinjau oleh atasan.

```tsx
// Import komponen form baru di leave-workspace.tsx:
import { UrgentReasonForm } from "./urgent-reason-form";
import { BackupEmployeeForm } from "./backup-employee-form";

// Di dalam komponen LeaveWorkspace:
const pendingDetailsRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "PENDING_DETAILS"
);

// Pada JSX tampilan sebelum atau sesudah LeaveList:
{pendingDetailsRequests.length > 0 && (
  <section className="leave-card leave-urgent-panel" aria-labelledby="urgent-tasks-title">
    <h2 id="urgent-tasks-title">Lengkapi Permintaan Cuti Mendadak</h2>
    <p className="leave-muted">
      Pengajuan cuti mendadak memerlukan alasan dan rekan cadangan sebelum dapat ditinjau atasan.
    </p>
    <ul className="leave-urgent-list">
      {pendingDetailsRequests.map((req) => (
        <li key={req.id} className="leave-urgent-item">
          <div className="leave-urgent-header">
            <strong>{formatRange(req.startDate, req.endDate)}</strong> ({req.days} hari)
            <span className="leave-status leave-status--pending_details">Menunggu Kelengkapan</span>
          </div>
          <div className="leave-urgent-grid">
            <div className="leave-urgent-branch">
              <p className="leave-branch-status">
                1. Alasan: {req.urgentReason ? "✓ Sudah diisi" : "⚠ Belum diisi"}
              </p>
              <UrgentReasonForm
                actorId={actorId}
                requestId={req.id}
                initialReason={req.urgentReason || ""}
                onUpdated={reload}
              />
            </div>
            <div className="leave-urgent-branch">
              <p className="leave-branch-status">
                2. Rekan Cadangan: {req.backupEmployeeId ? "✓ Sudah dipilih" : "⚠ Belum dipilih"}
              </p>
              <BackupEmployeeForm
                actorId={actorId}
                requestId={req.id}
                employees={employees}
                initialBackupId={req.backupEmployeeId || ""}
                onUpdated={reload}
              />
            </div>
          </div>
        </li>
      ))}
    </ul>
  </section>
)}
```

**Kriteria penerimaan:**

- Panel 'Lengkapi Permintaan Cuti Mendadak' hanya tampil jika ada pengajuan milik pengguna yang berstatus PENDING_DETAILS
- Menampilkan status cabang alasan mendadak dan rekan cadangan secara jelas
- Form pengisian alasan mendadak dan form rekan cadangan ter-render dan memicu reload() setelah berhasil disubmit

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen UrgentReasonForm untuk mengakomodasi tugas pengguna 'Tulis alasan cuti mendadak'. Komponen ini menerima props requestId, actorId, initialReason, dan onUpdated callback. Menyediakan textarea dengan batasan maxLength 300, validasi karakter wajib diisi, serta memanggil fungsi API submitUrgentReason saat disubmit.

**Alasan:** Sesuai aktivitas BPMN C4 (LV-023), karyawan yang mengajukan cuti mendadak wajib menuliskan alasan dengan panjang maksimal 300 karakter sebelum pengajuan dapat ditinjau oleh atasan.

```tsx
import { useState, type FormEvent } from "react";
import { submitUrgentReason, type LeaveRequest, APIError } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  initialReason?: string;
  onUpdated: (req: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, initialReason = "", onUpdated }: UrgentReasonFormProps) {
  const [reason, setReason] = useState(initialReason);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan mendadak maksimal 300 karakter.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await submitUrgentReason(actorId, requestId, trimmed);
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan mendadak.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-urgent-subform" onSubmit={handleSubmit}>
      <label htmlFor={`urgent-reason-${requestId}`}>
        <strong>Alasan Cuti Mendadak</strong> (maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        required
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Jelaskan keperluan mendadak Anda..."
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>
        {loading ? "Menyimpan..." : "Simpan Alasan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki atribut maxLength bernilai 300 dan required
- Menampilkan pesan error jika alasan kosong atau melebihi 300 karakter
- Memanggil submitUrgentReason dengan actorId, requestId, dan reason yang diisi
- Memanggil callback onUpdated setelah respons berhasil diterima

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Tampilkan kolom rekan cadangan dan detail cuti mendadak pada tabel permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveList untuk menampilkan kolom rekan cadangan (Rekan Cadangan) di header dan baris tabel jika data tersedia. Menampilkan nama rekan cadangan atau id jika ada, serta badge status PENDING_DETAILS yang sesuai.

**Alasan:** Sesuai checklist ui.status_label pada C5, daftar 'Permintaan saya' dan daftar peninjauan perlu menampilkan informasi rekan cadangan yang ditunjuk.

```tsx
// Di dalam leave-list.tsx
// Perbarui baris thead:
<th scope="col">Tanggal</th>
<th scope="col">Hari</th>
<th scope="col">Rekan Cadangan</th>
<th scope="col">Status</th>
<th scope="col">Catatan</th>

// Perbarui baris tbody:
<td>{formatRange(r.startDate, r.endDate)}</td>
<td>{r.days}</td>
<td>{r.backupEmployeeName || r.backupEmployeeId || "—"}</td>
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status] || r.status}
  </span>
</td>
<td className="leave-muted">{r.reviewNote || "—"}</td>
```

**Kriteria penerimaan:**

- Tabel memiliki kolom Rekan Cadangan
- Menampilkan r.backupEmployeeName atau fallback '—' bila tidak ada rekan cadangan
- Badge status menampilkan label yang sesuai dari STATUS_LABEL untuk PENDING_DETAILS

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/backup-employee-form.tsx` · `BackupEmployeeForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen BackupEmployeeForm untuk tugas pengguna 'Tunjuk rekan cadangan'. Form menerima daftar rekan kerja (hanya karyawan selain pemohon sendiri), requestId, actorId, initialBackupId, dan onUpdated callback. Menyediakan select dropdown untuk memilih rekan pengganti dan memanggil fungsi API assignBackupEmployee saat disubmit.

**Alasan:** Sesuai aktivitas BPMN C5 (LV-024) dan aturan bisnis bahwa rekan cadangan harus merupakan karyawan lain dan bukan pemohon itu sendiri.

```tsx
import { useState, type FormEvent } from "react";
import { assignBackupEmployee, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface BackupEmployeeFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  initialBackupId?: string;
  onUpdated: (req: LeaveRequest) => void;
}

export function BackupEmployeeForm({ actorId, requestId, employees, initialBackupId = "", onUpdated }: BackupEmployeeFormProps) {
  const [backupId, setBackupId] = useState(initialBackupId);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await assignBackupEmployee(actorId, requestId, backupId);
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-urgent-subform" onSubmit={handleSubmit}>
      <label htmlFor={`backup-emp-${requestId}`}>
        <strong>Tunjuk Rekan Cadangan</strong>
      </label>
      <select
        id={`backup-emp-${requestId}`}
        required
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {candidates.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name}
          </option>
        ))}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading || !backupId}>
        {loading ? "Menyimpan..." : "Tunjuk Rekan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pilihan rekan tidak menampilkan pemohon sendiri (actorId)
- Memanggil assignBackupEmployee saat form dikirimkan
- Menampilkan pesan kesalahan jika terjadi error saat memanggil API
- Memanggil onUpdated setelah rekan cadangan berhasil ditunjuk

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan gaya visual untuk form dan panel progres cuti mendadak

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8, S9, S10, S11, S12

Perbarui leave.css untuk menambahkan tata letak kartu kelengkapan cuti mendadak (.leave-urgent-panel, .leave-urgent-list, .leave-urgent-grid, .leave-urgent-branch, .leave-urgent-subform) dan styling badge status untuk .leave-status--pending_details menggunakan token warna yang konsisten dengan tema desain.

**Alasan:** Memastikan antarmuka form pengisian alasan mendadak dan rekan cadangan selaras dengan tampilan Simple Cuti yang sudah ada serta token CSS pada globals.css.

```css
.leave-status--pending_details {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-urgent-panel {
  margin-bottom: 24px;
  border-left: 4px solid var(--color-pending);
}

.leave-urgent-list {
  list-style: none;
  padding: 0;
  margin: 16px 0 0;
  display: grid;
  gap: 16px;
}

.leave-urgent-item {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
  background: var(--color-surface);
}

.leave-urgent-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.leave-urgent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px;
  margin-top: 12px;
}

.leave-urgent-branch {
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-branch-status {
  font-weight: 600;
  font-size: 0.875rem;
  margin-bottom: 8px;
}

.leave-urgent-subform {
  display: grid;
  gap: 8px;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--pending_details memiliki latar belakang dan warna teks sesuai token CSS --color-pending-bg dan --color-pending
- Layout grid panel cuti mendadak responsif pada tampilan seluler maupun desktop

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah unit test untuk aturan evaluasi cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan test function TestIsMendadak di backend/internal/leave/domain/leave_request_test.go untuk menguji fungsi IsMendadak(start, now). Pengujian memvalidasi bahwa pengajuan dengan tanggal mulai kurang dari 3 hari dari tanggal pengajuan menghasilkan true (Mendadak), sedangkan selisih 3 hari atau lebih menghasilkan false (Tidak mendadak).

**Alasan:** Sesuai keputusan gateway GW-LV-MENDADAK pada C1 bahwa cuti mendadak berlaku bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan.

```go
func TestIsMendadak(t *testing.T) {
	base := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	cases := []struct {
		name  string
		start time.Time
		want  bool
	}{
		{"same day", time.Date(2026, 11, 10, 0, 0, 0, 0, time.UTC), true},
		{"2 days later", time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), true},
		{"exactly 3 days later", time.Date(2026, 11, 13, 0, 0, 0, 0, time.UTC), false},
		{"7 days later", time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := IsMendadak(c.start, base); got != c.want {
				t.Fatalf("start %v: want %v, got %v", c.start, c.want, got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- IsMendadak mengembalikan true untuk tanggal mulai H+0, H+1, dan H+2 dari tanggal pengajuan
- IsMendadak mengembalikan false untuk tanggal mulai H+3 atau lebih

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S15. Tambah test service untuk pengajuan cabang cuti mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan test TestSubmitMendadakBranch pada application service untuk memverifikasi bahwa pengajuan cuti dengan tanggal mulai berjarak kurang dari 3 hari menghasilkan status PENDING_DETAILS dan mencatat event LV-001.

**Alasan:** Memverifikasi cabang 'Mendadak' dari keputusan Cuti Mendadak pada level Application Service sesuai spesifikasi flow C1.

```go
func TestSubmitMendadakBranch(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Pengajuan H+1 (mendadak)
	in := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak keluarga"}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusPendingDetails {
		t.Fatalf("want status %s, got %s", domain.StatusPendingDetails, got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one %s event, got %+v", domain.TraceSubmit, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Permintaan cuti mendadak yang disimpan memiliki status PENDING_DETAILS
- Event jejak TraceSubmit (LV-001) tersimpan di audit log

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Verifikasi test cabang tidak mendadak tetap menghasilkan SUBMITTED

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Memastikan TestSubmitStoresTheRequestWithItsTrace menggunakan tanggal mulai yang berjarak 3 hari atau lebih dari tanggal pengajuan service (default mock time) sehingga memicu cabang 'Tidak' dan menghasilkan status SUBMITTED langsung.

**Alasan:** Memvalidasi cabang 'Tidak' dari gateway GW-LV-MENDADAK untuk memastikan alur reguler tetap menghasilkan status SUBMITTED.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	// input startDate="2026-11-17" vs now="2026-11-10" -> selisih 7 hari (tidak mendadak)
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

- Pengajuan cuti yang berjarak 3 hari atau lebih menghasilkan status SUBMITTED
- Event LV-001 tercatat pada store log

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Tambah unit test domain untuk kelengkapan stack paralel cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Menambahkan unit test TestUrgentLeaveBlock di leave_request_test.go untuk memvalidasi kondisi stack paralel: ketika salah satu cabang masih belum selesai dan ketika kedua cabang telah selesai (alasan mendadak terisi dan rekan cadangan terpilih).

**Alasan:** Sesuai checklist C3 (test.branches) untuk menguji kondisi stack paralel di level domain.

```go
func TestUrgentLeaveBlock(t *testing.T) {
	urgentStart := now.Add(24 * time.Hour)
	req, err := NewRequest(rina, urgentStart, urgentStart.Add(24*time.Hour), "Alasan awal", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusPendingDetails {
		t.Fatalf("expected %s, got %s", StatusPendingDetails, req.Status)
	}
	if req.UrgentReason != nil || req.BackupEmployeeID != nil {
		t.Fatalf("details should initially be nil")
	}
}
```

**Kriteria penerimaan:**

- Pengajuan mendadak diinisialisasi dengan status StatusPendingDetails
- Field UrgentReason dan BackupEmployeeID bernilai nil pada inisialisasi awal

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S18. Tambah test service untuk pengisian bertahap kedua cabang paralel dan guard review

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Menambahkan test TestUrgentLeaveBranches pada backend/internal/leave/application/service_test.go untuk menguji: (1) atasan tidak bisa meninjau jika status masih PENDING_DETAILS (mengembalikan ErrNotSubmitted), (2) pengisian alasan mendadak saja masih menyisakan status PENDING_DETAILS, (3) pengisian rekan cadangan berikutnya menyelesaikan stack dan mengubah status menjadi SUBMITTED, sehingga pengajuan dapat ditinjau oleh atasan.

**Alasan:** Memverifikasi aturan XOR-AND stack C3 di mana semua cabang paralel harus selesai sebelum dapat beralih ke 'Tinjau permintaan cuti'.

```go
func TestUrgentLeaveBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Darurat",
	})
	if err != nil { t.Fatalf("submit: %v", err) }

	// Guard: atasan tidak boleh mereview jika masih PENDING_DETAILS
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrNotSubmitted) {
		t.Fatalf("want ErrNotSubmitted when pending details, got %v", err)
	}

	// Cabang 1: Tulis alasan cuti mendadak
	req1, err := svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, "Ada keperluan mendesak")
	if err != nil { t.Fatalf("urgent reason: %v", err) }
	if req1.Status != domain.StatusPendingDetails {
		t.Fatalf("status should still be PENDING_DETAILS, got %s", req1.Status)
	}

	// Cabang 2: Tunjuk rekan cadangan (menyelesaikan parallel stack)
	req2, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil { t.Fatalf("assign backup: %v", err) }
	if req2.Status != domain.StatusSubmitted {
		t.Fatalf("status should transition to SUBMITTED, got %s", req2.Status)
	}

	// Sekarang review diizinkan
	reviewed, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || reviewed.Status != domain.StatusApproved {
		t.Fatalf("review failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Review ditolak dengan ErrNotSubmitted saat pengajuan berstatus PENDING_DETAILS
- Status tetap PENDING_DETAILS jika hanya salah satu cabang paralel yang selesai
- Status bertransisi ke SUBMITTED setelah kedua cabang paralel selesai
- Review berhasil dilakukan setelah status menjadi SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui test submit-then-approve agar menggunakan tanggal non-mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Menyesuaikan payload `valid` atau tanggal pada TestSubmitThenApprove di handler_test.go agar tanggal mulai berjarak >= 3 hari dari tanggal server, memastikan pengajuan langsung berstatus SUBMITTED dan dapat disetujui tanpa terhalang stack PENDING_DETAILS.

**Alasan:** Sesuai checklist test.existing untuk mengadaptasi pengujian alur yang ada terhadap perubahan alur percabangan baru.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Payload valid berjarak 7 hari (2026-11-17 s.d. 2026-11-19 terhadap now 2026-11-10)
	// sehingga berstatus SUBMITTED langsung dan langsung dapat disetujui
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	if body["data"].(map[string]any)["status"] != "SUBMITTED" {
		t.Fatalf("want status SUBMITTED, got %v", body["data"].(map[string]any)["status"])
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

- Pengajuan cuti non-mendadak menghasilkan status SUBMITTED
- Persetujuan atasan atas pengajuan SUBMITTED berhasil dengan status APPROVED dan event LV-003 tercatat

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Buat component test untuk panel progres kelengkapan cuti mendadak

**CREATE** `frontend/features/leave/urgent-leave-panel.test.tsx` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S13

Membuat file test baru frontend/features/leave/urgent-leave-panel.test.tsx untuk memverifikasi tampilan panel kelengkapan cuti mendadak pada workspace: menampilkan indikator kelengkapan alasan dan rekan cadangan, serta hanya muncul untuk permintaan yang berstatus PENDING_DETAILS.

**Alasan:** Sesuai checklist test.ui untuk C3 guna memverifikasi rendering indikator kedua cabang paralel cuti mendadak pada antarmuka pengguna.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { UrgentReasonForm } from "./urgent-reason-form";
import { BackupEmployeeForm } from "./backup-employee-form";

describe("Urgent Leave Sub-components", () => {
  it("renders forms for missing reason and backup employee", () => {
    render(
      <div>
        <UrgentReasonForm actorId="e-rina" requestId="r1" onUpdated={() => {}} />
        <BackupEmployeeForm actorId="e-rina" requestId="r1" employees={[{ id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }]} onUpdated={() => {}} />
      </div>
    );
    expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Tunjuk Rekan Cadangan/i)).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen form alasan dan form rekan cadangan ter-render dengan label dan elemen interaktif yang benar
- Elemen input dapat menerima interaksi pengguna

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Tambah unit test validasi dan autorisasi pada pengisian alasan mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S13

Menambahkan unit test TestSubmitUrgentReason pada application service untuk memvalidasi: (1) alasan mendadak kosong ditolak dengan ErrUrgentReasonRequired, (2) alasan melebihi 300 karakter ditolak dengan ErrUrgentReasonTooLong, (3) pengisian oleh selain pemohon ditolak dengan ErrForbidden, dan (4) pengisian yang valid berhasil menyimpan alasan dan mencatat trace LV-023.

**Alasan:** Memverifikasi batasan BPMN pada aktivitas 'Tulis alasan cuti mendadak' (alasan wajib diisi, maksimal 300 karakter, dilakukan oleh Karyawan pemohon).

```go
func TestSubmitUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"})

	// Error: blank reason
	_, err := svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, "   ")
	if !errors.Is(err, domain.ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Error: > 300 chars
	_, err = svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, strings.Repeat("a", 301))
	if !errors.Is(err, domain.ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// Error: actor bukan pemohon
	_, err = svc.SubmitUrgentReason(context.Background(), "e-dimas", created.ID, "Alasan valid")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Success: simpan alasan dan trace LV-023
	got, err := svc.SubmitUrgentReason(context.Background(), "e-rina", created.ID, "Alasan valid")
	if err != nil || got.UrgentReason == nil || *got.UrgentReason != "Alasan valid" {
		t.Fatalf("unexpected result: %v %+v", err, got)
	}
}
```

**Kriteria penerimaan:**

- Alasan kosong menghasilkan error domain.ErrUrgentReasonRequired
- Alasan > 300 karakter menghasilkan error domain.ErrUrgentReasonTooLong
- Aktor bukan pemohon menghasilkan error domain.ErrForbidden
- Pengisian valid berhasil menyimpan alasan cuti mendadak

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S22. Tambah integration test untuk endpoint HTTP alasan mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan test TestUrgentReasonEndpoint di handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/urgent-reason terhadap skenario: penolakan jika alasan kosong (422, URGENT_REASON_REQUIRED), penolakan jika melebihi 300 karakter (422, URGENT_REASON_TOO_LONG), dan keberhasilan menyimpan data (200 OK).

**Alasan:** Sesuai checklist test.flow untuk memvalidasi endpoint HTTP baru dan pemetaan kode error responsnya.

```go
func TestUrgentReasonEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentPayload := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat"}`
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentPayload)
	id := created["data"].(map[string]any)["id"].(string)

	// Empty reason -> 422
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "URGENT_REASON_REQUIRED" {
		t.Fatalf("want 422 URGENT_REASON_REQUIRED, got %d %v", code, body)
	}

	// > 300 chars -> 422
	tooLong := fmt.Sprintf(`{"reason":"%s"}`, strings.Repeat("x", 301))
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", tooLong)
	if code != http.StatusUnprocessableEntity || body["code"] != "URGENT_REASON_TOO_LONG" {
		t.Fatalf("want 422 URGENT_REASON_TOO_LONG, got %d %v", code, body)
	}

	// Success -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Ada urusan darurat keluarga"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request dengan alasan kosong menerima HTTP 422 dan code 'URGENT_REASON_REQUIRED'
- Request dengan alasan > 300 karakter menerima HTTP 422 dan code 'URGENT_REASON_TOO_LONG'
- Request valid menerima HTTP 200 OK dengan payload data yang diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S23. Buat component test untuk form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat file test baru frontend/features/leave/urgent-reason-form.test.tsx untuk memverifikasi komponen UrgentReasonForm: (1) validasi frontend saat alasan kosong atau melebihi 300 karakter tanpa memanggil API, dan (2) pemanggilan submitUrgentReason dengan parameter yang benar saat disubmit.

**Alasan:** Sesuai checklist test.ui untuk memastikan komponen UI pengisian alasan cuti mendadak memvalidasi input dan mengirim data sesuai kontrak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the urgent reason", async () => {
    const updated = { id: "r1", urgentReason: "Keluarga sakit" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onUpdated = vi.fn();
    const user = userEvent.setup();

    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onUpdated={onUpdated} />);
    await user.type(screen.getByRole("textbox"), "Keluarga sakit");
    await user.click(screen.getByRole("button", { name: /simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit");
    expect(onUpdated).toHaveBeenCalledWith(updated);
  });

  it("prevents submit when empty", async () => {
    const submit = vi.spyOn(api, "submitUrgentReason");
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onUpdated={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan/i }));

    expect(screen.getByRole("alert")).toHaveTextContent("Alasan mendadak wajib diisi.");
    expect(submit).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan error dan tidak memanggil API bila textarea kosong
- Komponen memanggil API submitUrgentReason dengan actorId, requestId, dan teks alasan saat form valid
- Callback onUpdated dipanggil dengan hasil kembalian API

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S24. Tambah unit test validasi dan autorisasi penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S13

Menambahkan test TestAssignBackup di backend/internal/leave/application/service_test.go untuk memvalidasi: (1) penunjukan diri sendiri ditolak dengan ErrBackupSelf, (2) pengubahan oleh orang lain selain pemohon ditolak dengan ErrForbidden, dan (3) penunjukan rekan kerja lain yang valid berhasil disimpan dan mencatat trace LV-024.

**Alasan:** Memverifikasi aturan BPMN pada 'Tunjuk rekan cadangan' (rekan cadangan adalah karyawan lain, bukan pemohon).

```go
func TestAssignBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"})

	// Error: rekan cadangan adalah diri sendiri
	_, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}

	// Error: aktor bukan pemohon
	_, err = svc.AssignBackup(context.Background(), "e-budi", created.ID, "e-dimas")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Success: menunjuk Dimas
	got, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || got.BackupEmployeeID == nil || *got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected result: %v %+v", err, got)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai rekan cadangan menghasilkan ErrBackupSelf
- Aktor bukan pemohon menghasilkan ErrForbidden
- Penunjukan rekan lain berhasil menyimpan BackupEmployeeID

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S25. Buat component test untuk form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/backup-employee-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat file test baru frontend/features/leave/backup-employee-form.test.tsx untuk memverifikasi komponen BackupEmployeeForm: (1) opsi rekan cadangan tidak memuat pemohon sendiri, (2) validasi bila belum memilih rekan cadangan, dan (3) pemanggilan fungsi API assignBackupEmployee saat form disubmit.

**Alasan:** Sesuai checklist test.ui untuk memastikan penunjukan rekan cadangan mematuhi aturan bahwa pemohon tidak dapat dipilih dan payload terkirim akurat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { BackupEmployeeForm } from "./backup-employee-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("BackupEmployeeForm", () => {
  it("excludes the applicant from candidate options and submits selected backup", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assign = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(updated);
    const onUpdated = vi.fn();
    const user = userEvent.setup();

    render(<BackupEmployeeForm actorId="e-rina" requestId="r1" employees={employees} onUpdated={onUpdated} />);

    // Pemohon (Rina) tidak boleh muncul sebagai opsi
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /simpan/i }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onUpdated).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak menampilkan nama pemohon yang sedang login
- Pemilihan kandidat yang valid memanggil assignBackupEmployee dengan actorId, requestId, dan backupEmployeeId yang sesuai
- Callback onUpdated dieksekusi setelah submit berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Percabangan 'Mendadak' tidak menerima input keputusan terpisah melalui payload API; dievaluasi otomatis dari atribut tanggal pengajuan yang dikirim saat pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Cuti mendadak?' dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai cuti dan tanggal pengajuan, bukan merupakan keputusan manual yang dipilih oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Kondisi percabangan dihitung oleh sistem pada backend berdasarkan data tanggal pengajuan (start_date vs created_at), sehingga tidak ada parameter pilihan eksplisit dari API endpoint yang perlu diterima.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S19)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S18, S21, S22)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S8, S11)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S18, S24)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S25)

## Asumsi

- Evaluasi 'kurang dari 3 hari setelah tanggal pengajuan' dihitung dari selisih hari kalender antara tanggal sekarang (s.Now()) dan StartDate pengajuan cuti.
- Perhitungan 'kurang dari 3 hari' dihitung berdasarkan selisih hari kalender antara tanggal pengajuan (created_at) dan tanggal mulai cuti (start_date).
- Jika pengajuan bukan cuti mendadak (tanggal mulai >= 3 hari setelah tanggal pengajuan), permintaan langsung berstatus SUBMITTED dan dapat ditinjau oleh atasan.
- Pengisian alasan cuti mendadak dilakukan oleh karyawan pemohon yang sama dengan yang membuat pengajuan.
- Formulir cuti mendadak ditampilkan setelah pengajuan cuti awal terdeteksi mendadak (< 3 hari sebelum tanggal mulai).
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil menggunakan endpoint GET /api/v1/employees yang sudah tersedia.

## Risiko

- Apakah rekan cadangan perlu memberikan konfirmasi persetujuan terlebih dahulu sebelum permintaan diteruskan ke atasan? Pada BPMN saat ini pemohon langsung menunjuk rekan cadangan tanpa langkah persetujuan rekan cadangan.
- Apakah batas waktu pengajuan cuti mendadak dihitung menggunakan kalender kerja (working days) atau kalender masehi biasa (24 jam x 3 hari)? Saat ini dihitung 3 x 24 jam murni sesuai catatan diagram.
- Apakah rekan cadangan harus memiliki departemen atau role yang sama dengan pemohon cuti? Diagram hanya menyatakan karyawan lain dan bukan pemohon.
- Apakah pemohon diizinkan mengubah kembali alasan cuti mendadak atau rekan cadangan yang telah diisi sebelum pengajuan disetujui/ditolak oleh atasan?
- Jika batas waktu penyerahan detail cuti mendadak tidak didefinisikan dalam BPMN, permohonan dapat menggantung dalam status PENDING_DETAILS tanpa batas waktu. Perlu konfirmasi apakah ada mekanisme otomatis pembatalan atau SLA pengisian detail.
- Perlu memastikan sinkronisasi waktu dan zona waktu (time zone) konsisten antara pengajuan dan tanggal mulai saat mengevaluasi kondisi kurang dari 3 hari

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentDetails`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestIsMendadak`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitMendadakBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestUrgentLeaveBlock`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUrgentLeaveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUrgentReasonEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignBackup`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 113812 tokens · 137 s
