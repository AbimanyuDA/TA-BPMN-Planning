# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:15 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak dan blok paralel XOR-AND (pengisian alasan mendadak dan penunjukan rekan cadangan) saat tanggal mulai kurang dari 3 hari dari tanggal pengajuan. Perubahan mencakup penambahan migrasi skema database baru (status PENDING_INFO, kolom alasan mendadak, dan rekan cadangan), penyesuaian domain dan service untuk penanganan sinkronisasi cabang paralel hingga status menjadi SUBMITTED, pembukaan endpoint API terkait, serta antarmuka dan form input pendukung di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah rekan cadangan harus memiliki departemen/posisi yang sama dengan pemohon, atau cukup karyawan mana saja asalkan bukan pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S5, S6 | - | S15, S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S17, S18 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S19, S20, S21 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S12, S14 | S22, S23, S24 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S12, S13, S14 | S25, S26, S27 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom cuti mendadak, rekan cadangan, dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_add_urgent_leave_and_stack.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Membuat migrasi PostgreSQL 000003_add_urgent_leave_and_stack.up.sql untuk memperbarui tabel leave_requests. Menambahkan status 'PENDING_INFO' ke constraint status (CHECK (status IN ('PENDING_INFO', 'SUBMITTED', 'APPROVED', 'REJECTED'))). Menambahkan kolom urgent_reason (TEXT dengan CHECK char_length <= 300) dan backup_employee_id (TEXT REFERENCES employees(id)). Menambahkan constraint CHECK bahwa backup_employee_id <> employee_id.

**Alasan:** Sesuai BPMN dan checklist db.schema / state.sync_all, cabang cuti mendadak memerlukan status perantara sebelum masuk ke peninjauan serta penyimpanan alasan mendadak (maks 300 karakter) dan rekan cadangan (karyawan lain).

```sql
ALTER TABLE leave_requests
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('PENDING_INFO', 'SUBMITTED', 'APPROVED', 'REJECTED')),
  ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
  ADD COLUMN backup_employee_id TEXT REFERENCES employees(id),
  ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi dapat dieksekusi tanpa error di database postgres.
- Status 'PENDING_INFO' diizinkan pada tabel leave_requests.
- urgent_reason dibatasi maksimal 300 karakter.
- backup_employee_id tidak boleh sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom cuti mendadak, rekan cadangan, dan kembalikan batasan status pada leave_requests

**CREATE** `backend/migrations/000003_add_urgent_leave_and_stack.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Membuat file migrasi rollback 000003_add_urgent_leave_and_stack.down.sql untuk menghapus kolom backup_employee_id, urgent_reason, constraint check_backup_not_requester, dan mengembalikan constraint status ke ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Memastikan integritas skema migrasi jika rollback diperlukan sesuai pola migrasi sebelumnya di backend/migrations/.

```sql
ALTER TABLE leave_requests
  DROP CONSTRAINT check_backup_not_requester,
  DROP COLUMN backup_employee_id,
  DROP COLUMN urgent_reason,
  DROP CONSTRAINT leave_requests_status_check,
  ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down dapat dieksekusi tanpa error dan mengembalikan skema leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan fungsi SaveUrgentReason pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan metode SaveUrgentReason(ctx context.Context, id, employeeID, reason string, trace string) error pada struct Store. Memperbarui leave_requests.urgent_reason dengan memvalidasi kepemilikan oleh pemohon dan memastikan status masih 'PENDING_INFO'. Jika kolom backup_employee_id sudah terisi, ubah status permintaan menjadi 'SUBMITTED' (sinkronisasi XOR-AND selesai). Catat event trace 'LV-023' ke leave_events dalam satu transaksi.

**Alasan:** Menjalankan aktivitas 'Tulis alasan cuti mendadak' (C4), menyimpan alasan mendadak dan mengecek apakah seluruh cabang paralel selesai (state.sync_all / C3).

```go
func (s Store) SaveUrgentReason(ctx context.Context, id, empID, reason, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = $2,
    status = CASE WHEN backup_employee_id IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'PENDING_INFO'`, id, reason, empID)
		if err != nil {
			return fmt.Errorf("save urgent reason: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, empID, trace, "PENDING_INFO", reason)
	})
}
```

**Kriteria penerimaan:**

- urgent_reason berhasil diperbarui di leave_requests untuk request yang berstatus 'PENDING_INFO' dan employee_id yang sesuai.
- Jika backup_employee_id sudah diisi, status berubah menjadi 'SUBMITTED'.
- Event LV-023 berhasil dicatat ke leave_events.
- Mengembalikan domain.ErrConflict jika id tidak ditemukan atau status bukan 'PENDING_INFO'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan fungsi SaveBackupEmployee pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan metode SaveBackupEmployee(ctx context.Context, id, employeeID, backupID string, trace string) error pada struct Store. Memperbarui leave_requests.backup_employee_id untuk request yang bersangkutan dan berstatus 'PENDING_INFO'. Jika kolom urgent_reason sudah terisi, ubah status permintaan menjadi 'SUBMITTED' (sinkronisasi XOR-AND selesai). Catat event trace 'LV-024' ke leave_events dalam satu transaksi.

**Alasan:** Menjalankan aktivitas 'Tunjuk rekan cadangan' (C5), menyimpan data rekan pengganti dan mengecek apakah seluruh cabang paralel selesai (state.sync_all / C3).

```go
func (s Store) SaveBackupEmployee(ctx context.Context, id, empID, backupID, trace string) error {
	if empID == backupID {
		return fmt.Errorf("backup employee cannot be requester")
	}
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL AND urgent_reason <> '' THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'PENDING_INFO'`, id, backupID, empID)
		if err != nil {
			return fmt.Errorf("save backup employee: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, empID, trace, "PENDING_INFO", backupID)
	})
}
```

**Kriteria penerimaan:**

- backup_employee_id berhasil disimpan jika id sesuai dan status 'PENDING_INFO'.
- Permintaan ditolak jika backupID sama dengan empID.
- Jika urgent_reason sudah ada, status otomatis berubah menjadi 'SUBMITTED'.
- Event LV-024 tercatat ke leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui domain LeaveRequest dengan status PENDING_INFO, field mendadak, serta validasi dan trace baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan status StatusPendingInfo = "PENDING_INFO" dan konstanta trace TraceUrgentReason = "LV-023", TraceBackupEmployee = "LV-024". Menambahkan field UrgentReason (*string/string) dan BackupEmployeeID (*string/string) pada struct LeaveRequest. Menambahkan konstanta batas karakter MaxUrgentReasonLength = 300 serta error domain ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupCannotBeRequester. Memperbarui NewRequest untuk mengevaluasi kondisi cuti mendadak: jika selisih tanggal mulai dikurangi tanggal pengajuan (dihitung berbasis tanggal lokal atau truncated date) kurang dari 3 hari, status permintaan adalah StatusPendingInfo, jika 3 hari atau lebih maka StatusSubmitted. Memperbarui CanReview / Decide agar menolak peninjauan bila status bukan StatusSubmitted (misalnya masih StatusPendingInfo).

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5 serta diagram alur baru, pengajuan dengan selisih tanggal mulai < 3 hari masuk jalur cuti mendadak dan berstatus PENDING_INFO (menunggu kelengkapan alasan mendadak dan rekan cadangan), dan tidak boleh ditinjau sampai kedua cabang selesai.

```go
const (
	StatusPendingInfo Status = "PENDING_INFO"
	StatusSubmitted   Status = "SUBMITTED"
	StatusApproved    Status = "APPROVED"
	StatusRejected    Status = "REJECTED"
)

const (
	TraceSubmit         = "LV-001"
	TraceUrgentReason   = "LV-023"
	TraceBackupEmployee = "LV-024"
	TraceApprove        = "LV-003"
	TraceReject         = "LV-004"
	MaxUrgentReasonLength = 300
)

var (
	ErrUrgentReasonRequired     = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong      = errors.New("alasan cuti mendadak paling banyak 300 karakter")
	ErrBackupCannotBeRequester = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func IsUrgent(start, now time.Time) bool {
	startDate := time.Date(start.Year(), start.Month(), start.Day(), 0, 0, 0, 0, start.Location())
	nowDate := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, start.Location())
	return startDate.Sub(nowDate) < 3*24*time.Hour
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan startDate < 3 hari dari tanggal submit menghasilkan request berstatus PENDING_INFO
- Pengajuan cuti dengan startDate >= 3 hari dari tanggal submit menghasilkan request berstatus SUBMITTED
- Peninjauan cuti pada permintaan berstatus PENDING_INFO ditolak dengan error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method ProvideUrgentReason serta AssignBackup pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan SaveUrgentReason(ctx context.Context, id, empID, reason, trace string) error dan SaveBackupEmployee(ctx context.Context, id, empID, backupID, trace string) error ke interface Store. Menambahkan method ProvideUrgentReason(ctx context.Context, actorID, requestID, reason string) error pada struct Service yang memvalidasi hak akses aktor (karyawan pemohon), validasi panjang/keberadaan alasan sesuai domain, dan memanggil Store.SaveUrgentReason dengan trace LV-023. Menambahkan method AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) error yang memvalidasi bahwa backupEmployeeID bukan aktor sendiri, rekan cadangan ada di daftar karyawan, dan memanggil Store.SaveBackupEmployee dengan trace LV-024.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 serta implementasi Store postgres yang telah dibuat di layer db, usecase application memerlukan kontrak interface dan method service untuk menjalankan alur penyelesaian blok paralel pada cuti mendadak.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveUrgentReason(ctx context.Context, id, empID, reason, trace string) error
	SaveBackupEmployee(ctx context.Context, id, empID, backupID, trace string) error
}

func (s Service) ProvideUrgentReason(ctx context.Context, actorID, id, reason string) error {
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return domain.ErrUrgentReasonRequired
	}
	if len([]rune(reason)) > domain.MaxUrgentReasonLength {
		return domain.ErrUrgentReasonTooLong
	}
	return s.Store.SaveUrgentReason(ctx, id, actorID, reason, domain.TraceUrgentReason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, id, backupID string) error {
	if actorID == backupID {
		return domain.ErrBackupCannotBeRequester
	}
	if _, err := s.Store.Employee(ctx, backupID); err != nil {
		return err
	}
	return s.Store.SaveBackupEmployee(ctx, id, actorID, backupID, domain.TraceBackupEmployee)
}
```

**Kriteria penerimaan:**

- Service.ProvideUrgentReason memvalidasi alasan tidak kosong dan <= 300 karakter lalu menyimpan alasan ke Store dengan trace LV-023
- Service.AssignBackup menolak bila backupID == actorID dengan ErrBackupCannotBeRequester
- Service.AssignBackup memverifikasi keberadaan rekan cadangan lalu memanggil Store.SaveBackupEmployee dengan trace LV-024

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route endpoint alasan cuti mendadak dan rekan cadangan beserta mapping error-nya

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Menambahkan rute 'POST /api/v1/leave-requests/{id}/urgent-reason' yang ditangani oleh method provideUrgentReason dan 'POST /api/v1/leave-requests/{id}/backup' yang ditangani oleh method assignBackup di Handler.Register. Membuat struct input urgentReasonInput { Reason string `json:"reason"` } dan backupInput { BackupEmployeeID string `json:"backupEmployeeId"` }. Menambahkan pemetaan error pada slice failures untuk ErrUrgentReasonRequired (422, INVALID_URGENT_REASON), ErrUrgentReasonTooLong (422, URGENT_REASON_TOO_LONG), dan ErrBackupCannotBeRequester (422, INVALID_BACKUP_EMPLOYEE).

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 untuk menyediakan API endpoint pengisian alasan mendadak dan rekan cadangan dengan penanganan error status HTTP yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.provideUrgentReason)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) provideUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in struct{ Reason string `json:"reason"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.ProvideUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in struct{ BackupEmployeeID string `json:"backupEmployeeId"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason berhasil mengembalikan HTTP 200 saat alasan valid diberikan
- POST /api/v1/leave-requests/{id}/urgent-reason mengembalikan HTTP 422 saat alasan kosong atau > 300 karakter
- POST /api/v1/leave-requests/{id}/backup mengembalikan HTTP 422 saat backupEmployeeId sama dengan actorId

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Tambahkan fungsi client API submitUrgentReason dan assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Menambahkan tipe data terkait di frontend serta mengekspor fungsi submitUrgentReason(actorId: string, id: string, reason: string): Promise<void> yang memanggil POST /leave-requests/{id}/urgent-reason dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void> yang memanggil POST /leave-requests/{id}/backup menggunakan fungsi pembantu api<T>.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 agar komponen UI frontend dapat mengirimkan alasan cuti mendadak dan menunjuk rekan cadangan ke backend API.

```typescript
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

- submitUrgentReason mengirim payload { reason } ke /api/v1/leave-requests/{id}/urgent-reason dengan header X-Actor-Id
- assignBackupEmployee mengirim payload { backupEmployeeId } ke /api/v1/leave-requests/{id}/backup dengan header X-Actor-Id

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tampilkan panel kelengkapan cuti mendadak dan progres blok paralel pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S7, S8

Memperbarui komponen LeaveWorkspace untuk menyaring pengajuan cuti milik pengguna saat ini (actorId) yang berstatus 'PENDING_INFO'. Jika ada pengajuan berstatus PENDING_INFO, tampilkan seksi kartu pemenuhan paralel yang memperlihatkan cabang mana yang sudah selesai dan cabang mana yang masih terbuka: status alasan cuti mendadak (sudah diisi atau form UrgentReasonForm) dan status penunjukan rekan cadangan (sudah dipilih atau form LeaveBackupAssignmentForm). Setelah formulir disubmit, trigger reload data pengajuan.

**Alasan:** Memenuhi ui.progress untuk C3: pengguna harus dapat melihat progres cabang mana yang sudah selesai dan mana yang masih perlu diselesaikan pada XOR-AND parallel stack sebelum permohonan diteruskan ke atasan.

```tsx
// Import komponen baru di leave-workspace.tsx:
// import { UrgentReasonForm } from "./urgent-reason-form";
// import { LeaveBackupAssignmentForm } from "./leave-backup-assignment-form";

  const pendingInfoRequests = requests.filter(
    (r) => r.status === "PENDING_INFO" && r.employeeId === actorId
  );

  // Di dalam JSX leave-grid:
  {pendingInfoRequests.length > 0 && (
    <section className="leave-card leave-urgent-stack" aria-labelledby="urgent-tasks-title">
      <h2 id="urgent-tasks-title">Kelengkapan Cuti Mendadak</h2>
      <p className="leave-muted">
        Pengajuan Anda termasuk cuti mendadak. Lengkapi kedua informasi berikut agar dapat ditinjau atasan.
      </p>
      {pendingInfoRequests.map((req) => (
        <div key={req.id} className="leave-urgent-item">
          <p className="leave-urgent-item__title">
            Pengajuan: {formatRange(req.startDate, req.endDate)} ({req.days} hari)
          </p>
          <div className="leave-parallel-branches">
            <div className="leave-branch-step">
              <h4>1. Alasan Cuti Mendadak</h4>
              {req.urgentReason ? (
                <p className="leave-step-done">✓ Sudah diisi: "{req.urgentReason}"</p>
              ) : (
                <UrgentReasonForm actorId={actorId} requestId={req.id} onSuccess={reload} />
              )}
            </div>
            <div className="leave-branch-step">
              <h4>2. Rekan Cadangan</h4>
              {req.backupEmployeeId ? (
                <p className="leave-step-done">
                  ✓ Sudah ditunjuk: {employees.find((e) => e.id === req.backupEmployeeId)?.name ?? req.backupEmployeeId}
                </p>
              ) : (
                <LeaveBackupAssignmentForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
              )}
            </div>
          </div>
        </div>
      ))}
    </section>
  )}
```

**Kriteria penerimaan:**

- Pengajuan dengan status PENDING_INFO milik pemohon menampilkan panel kelengkapan
- Cabang yang sudah terisi menampilkan indikator selesai (checklist/teks selesai)
- Cabang yang belum terisi menampilkan form yang relevan
- Setelah kedua cabang selesai, reload memindahkan status ke SUBMITTED sehingga panel kelengkapan hilang dan muncul di daftar Menunggu atasan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Perbarui label status cuti untuk PENDING_INFO

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan pemetaan label teks 'Menunggu Kelengkapan' untuk status 'PENDING_INFO' pada kamus STATUS_LABEL di frontend/features/leave/status.ts.

**Alasan:** Sesuai keputusan usecase dan db, status baru PENDING_INFO digunakan saat permintaan cuti bersifat mendadak. UI memerlukan label representatif untuk status ini agar tidak menghasilkan teks undefined saat dirender di tabel.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  PENDING_INFO: "Menunggu Kelengkapan",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL.PENDING_INFO menghasilkan teks 'Menunggu Kelengkapan'
- TypeScript mengompilasi file tanpa type error terkait Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen UrgentReasonForm untuk pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form React UrgentReasonForm yang menerima props actorId, requestId, dan onSuccess callback. Komponen menyediakan textarea untuk alasan cuti mendadak dengan batas maksimal 300 karakter, validasi teks tidak boleh kosong, tombol simpan, penanganan status loading saat pengiriman melalui fungsi submitUrgentReason, dan tampilan pesan error.

**Alasan:** Memenuhi tugas Karyawan 'Tulis alasan cuti mendadak' (LV-023) pada blok paralel XOR-AND stack (C4). Catatan diagram menetapkan alasan mendadak wajib diisi dan maksimal 300 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function UrgentReasonForm({ actorId, requestId, onSuccess }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan cuti mendadak paling banyak 300 karakter.");
      return;
    }
    setLoading(true);
    try {
      await submitUrgentReason(actorId, requestId, trimmed);
      setReason("");
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-urgent-form" onSubmit={handleSubmit}>
      <label htmlFor={`urgent-reason-${requestId}`} className="leave-form__label">
        Alasan Cuti Mendadak (maks. 300 karakter)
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
      <div className="leave-form__actions">
        <button type="submit" disabled={loading} className="leave-button">
          {loading ? "Menyimpan..." : "Simpan Alasan"}
        </button>
      </div>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maxLength 300 karakter
- Form menolak pengiriman string kosong atau whitespace
- Memanggil API submitUrgentReason dengan parameter actorId, requestId, dan reason
- Memanggil callback onSuccess saat API mengembalikan sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Tampilkan alasan mendadak dan nama rekan cadangan pada rincian LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S7, S8

Memperbarui tabel LeaveList untuk menampilkan kolom atau rincian tambahan bila data cuti mendadak (urgentReason dan backupEmployeeName / backupEmployeeId) terisi pada permohonan cuti.

**Alasan:** Sesuai keputusan analis ui.status_label untuk C4 dan C5: menampilkan alasan cuti mendadak dan rekan cadangan yang ditunjuk pada daftar rincian permohonan cuti.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                          {STATUS_LABEL[r.status] ?? r.status}
                        </span>
                      </td>
                      <td className="leave-muted">
                        <div>{r.reviewNote || "—"}</div>
                        {r.urgentReason && (
                          <div className="leave-urgent-meta">
                            <small>Alasan mendadak: {r.urgentReason}</small>
                          </div>
                        )}
                        {r.backupEmployeeName && (
                          <div className="leave-urgent-meta">
                            <small>Rekan cadangan: {r.backupEmployeeName}</small>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Status 'PENDING_INFO' dirender menggunakan class css dan label STATUS_LABEL yang sesuai
- Jika urgentReason ada pada request, teks alasan mendadak ditampilkan di baris rincian
- Jika backupEmployeeName ada pada request, nama rekan cadangan ditampilkan di baris rincian

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen LeaveBackupAssignmentForm untuk penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-assignment-form.tsx` · `LeaveBackupAssignmentForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form React LeaveBackupAssignmentForm yang menerima props actorId, requestId, employees (daftar karyawan), dan onSuccess callback. Komponen menampilkan elemen select untuk memilih rekan cadangan dari daftar karyawan, memfilter agar karyawan pemohon (actorId) tidak muncul sebagai pilihan, memvalidasi pilihan tidak kosong, mengirimkan penunjukan via assignBackupEmployee, dan menampilkan feedback error.

**Alasan:** Memenuhi tugas Karyawan 'Tunjuk rekan cadangan' (LV-024) pada blok paralel XOR-AND stack (C5). Catatan BPMN menegaskan bahwa rekan cadangan adalah karyawan lain, bukan pemohon.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupEmployee, type Employee } from "@/lib/api";

interface LeaveBackupAssignmentFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveBackupAssignmentForm({ actorId, requestId, employees, onSuccess }: LeaveBackupAssignmentFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setLoading(true);
    try {
      await assignBackupEmployee(actorId, requestId, backupId);
      setBackupId("");
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk rekan cadangan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-backup-form" onSubmit={handleSubmit}>
      <label htmlFor={`backup-select-${requestId}`} className="leave-form__label">
        Tunjuk Rekan Cadangan
      </label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {candidates.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name}
          </option>
        ))}
      </select>
      <div className="leave-form__actions">
        <button type="submit" disabled={loading} className="leave-button">
          {loading ? "Menyimpan..." : "Tunjuk Rekan"}
        </button>
      </div>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown hanya menampilkan rekan kerja selain pemohon (e.id !== actorId)
- Memanggil API assignBackupEmployee dengan parameter actorId, requestId, dan backupEmployeeId
- Memanggil callback onSuccess setelah berhasil menyimpan penunjukan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan gaya CSS untuk form alasan mendadak, penunjukan cadangan, dan indikator progres paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11, S12, S13

Menambahkan style selector untuk .leave-urgent-stack, .leave-parallel-branches, .leave-branch-step, .leave-urgent-form, .leave-backup-form, .leave-step-done, serta warna status .leave-status--pending_info dengan memanfaatkan CSS tokens dan variabel yang sudah ada di frontend/app/globals.css.

**Alasan:** Memenuhi style.screen untuk C4 dan C5 dengan konsistensi terhadap desain komponen form dan kartu pengajuan cuti yang ada.

```css
.leave-status--pending_info {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-urgent-stack {
  grid-column: 1 / -1;
  border-left: 4px solid var(--color-pending);
}

.leave-urgent-item {
  padding: var(--space) 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-urgent-item:last-child {
  border-bottom: none;
}

.leave-parallel-branches {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space);
  margin-top: 12px;
}

.leave-branch-step {
  background: var(--color-page);
  padding: var(--space);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-branch-step h4 {
  margin: 0 0 8px;
  font-size: 0.95rem;
}

.leave-step-done {
  margin: 0;
  color: var(--color-approved);
  font-weight: 500;
  font-size: 0.875rem;
}

.leave-urgent-form,
.leave-backup-form {
  display: grid;
  gap: 8px;
}

.leave-urgent-meta {
  margin-top: 4px;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Elemen .leave-status--pending_info memiliki warna latar dan font sesuai token pending
- Layout paralel menggunakan CSS grid responsif untuk form cabang
- Komponen form dan status selesai mengikuti styling palet desain yang ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Tambah unit test domain untuk evaluasi kondisi cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S5, S6

Menambahkan test case baru TestNewRequestUrgentEvaluation di backend/internal/leave/domain/leave_request_test.go untuk menguji fungsi IsUrgent dan pembentukan objek permintaan cuti melalui NewRequest. Pastikan jika tanggal mulai berjarak kurang dari 3 hari dari tanggal pengajuan (misal selisih 1 atau 2 hari), status yang dihasilkan adalah StatusPendingInfo (PENDING_INFO).

**Alasan:** Sesuai keputusan analis untuk C1, perlu pengujian domain untuk memvalidasi evaluasi kondisi cuti mendadak (< 3 hari) berdasarkan aturan bisnis.

```go
func TestNewRequestUrgentEvaluation(t *testing.T) {
	// Pengajuan hari ini (day 10), mulai cuti lusa (day 12) -> < 3 hari (mendadak)
	got, err := NewRequest(rina, day(12), day(14), "Urusan mendadak", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusPendingInfo {
		t.Fatalf("want status %s, got %s", StatusPendingInfo, got.Status)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestUrgentEvaluation lolos saat dijalankan dengan go test ./backend/internal/leave/domain/...
- NewRequest menghasilkan status PENDING_INFO ketika tanggal mulai berjarak kurang dari 3 hari dari waktu pengajuan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Tambah unit test alur service untuk cabang pengajuan cuti mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 97%

Bergantung pada: S5, S6

Menambahkan pengujian TestSubmitUrgentLeaveBranch pada service_test.go untuk memastikan Service.Submit menyimpan pengajuan dengan status PENDING_INFO dan trace LV-001 ketika tanggal mulai kurang dari 3 hari dari tanggal sekarang.

**Alasan:** Sesuai keputusan analis C1, verifikasi bahwa lapisan application mengenali cabang 'Mendadak' dan menyimpan request dalam status penantian kelengkapan data paralel.

```go
func TestSubmitUrgentLeaveBranch(t *testing.T) {
	store := leavetest.NewStore()
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Keluarga sakit"}
	got, err := service(store).Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusPendingInfo {
		t.Fatalf("want status %s, got %s", domain.StatusPendingInfo, got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace %s, got %+v", domain.TraceSubmit, store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitUrgentLeaveBranch berhasil dijalankan dan status yang tersimpan adalah PENDING_INFO.
- Event log pertama merekam trace LV-001 (TraceSubmit).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Pastikan test domain NewRequest menghasilkan status SUBMITTED untuk cuti non-mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 98%

Bergantung pada: S5

Memastikan dan memperjelas pengujian TestNewRequestCountsDaysInclusive bahwa tanggal mulai yang berjarak >= 3 hari dari waktu pengajuan (misal pengajuan tanggal 10 dan mulai tanggal 17) menghasilkan status StatusSubmitted tanpa memasuki cabang mendadak.

**Alasan:** Sesuai keputusan analis C2, menguji cabang default 'Tidak' di domain level.

```go
func TestNewRequestNonUrgentBranch(t *testing.T) {
	// Pengajuan day 10, mulai cuti day 17 (selisih 7 hari >= 3 hari)
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusSubmitted {
		t.Fatalf("want status %s, got %s", StatusSubmitted, got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memvalidasi bahwa selisih tanggal >= 3 hari menghasilkan status SUBMITTED secara langsung.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S18. Verifikasi alur service pengajuan cuti non-mendadak langsung berstatus SUBMITTED

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 98%

Bergantung pada: S5

Memastikan TestSubmitStoresTheRequestWithItsTrace di service_test.go menguji alur di mana cuti non-mendadak tersimpan langsung dengan status domain.StatusSubmitted dan siap ditinjau.

**Alasan:** Sesuai keputusan analis C2, memastikan alur normal non-mendadak langsung siap ditinjau oleh atasan.

```go
// Mengonfirmasi input pengajuan berjarak >= 3 hari menghasilkan StatusSubmitted
func TestSubmitNonUrgentPath(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("expected SUBMITTED, got %v", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Submit untuk tanggal >= 3 hari menghasilkan status domain.StatusSubmitted dan trace LV-001.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Tambah unit test untuk penyelesaian blok paralel XOR-AND cuti mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Menambahkan test case TestUrgentLeaveParallelBlock di service_test.go. Menguji permohonan cuti mendadak (berawal dari status PENDING_INFO): bila hanya alasan cuti mendadak diisi, status tetap PENDING_INFO dan atasan tidak dapat meninjau (ErrConflict / CanReview ditolak); bila hanya rekan cadangan ditunjuk, status tetap PENDING_INFO; setelah kedua cabang terpenuhi (alasan cuti mendadak terisi dan rekan cadangan ditunjuk), status berganti menjadi SUBMITTED dan dapat ditinjau oleh atasan.

**Alasan:** Membuktikan aturan bisnis BPMN R1->[Tulis alasan & Tunjuk rekan cadangan]->R2 bahwa semua cabang paralel harus selesai sebelum atasan dapat meninjau.

```go
func TestUrgentLeaveParallelBlock(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendesak"}
	req, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil || req.Status != domain.StatusPendingInfo { t.Fatalf("submit failed: %v", err) }

	// Atasan mencoba review sebelum cabang paralel selesai -> harus gagal
	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) { t.Fatalf("want ErrConflict, got %v", err) }

	// Isi satu cabang: alasan mendadak
	if err := svc.ProvideUrgentReason(context.Background(), "e-rina", req.ID, "Ada urusan keluarga darurat"); err != nil { t.Fatal(err) }

	// Masih satu cabang: belum bisa review
	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) { t.Fatalf("want ErrConflict, got %v", err) }

	// Isi cabang kedua: tunjuk rekan cadangan
	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-dimas"); err != nil { t.Fatal(err) }

	// Sekarang kedua cabang selesai, review oleh atasan berhasil
	reviewed, err := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || reviewed.Status != domain.StatusApproved { t.Fatalf("review failed: %v", err) }
}
```

**Kriteria penerimaan:**

- Peninjauan cuti ditolak saat permintaan masih dalam status PENDING_INFO.
- Setelah kedua use case ProvideUrgentReason dan AssignBackup dijalankan, status request menjadi SUBMITTED dan atasan berhasil melakukan peninjauan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Perbarui TestSubmitThenApprove pada HTTP handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Memastikan fixture payload `valid` di handler_test.go menggunakan tanggal mulai yang berjarak >= 3 hari dari waktu pengujian (misal 2026-11-17) agar alur pengajuan langsung berstatus SUBMITTED dan peninjauan /approve berhasil dengan status APPROVED tanpa terjebak di cabang paralel PENDING_INFO.

**Alasan:** Sesuai checklist test.existing untuk C3, pengujian alur submit langsung approve harus menggunakan jalur non-mendadak agar tidak gagal karena validasi status PENDING_INFO.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// valid payload memiliki selisih >= 3 hari dari tanggal berjalan test
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berjalan sukses dengan status HTTP 201 Created pada submit dan HTTP 200 OK dengan status APPROVED pada approve.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S21. Perbarui pengujian frontend untuk respons pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 96%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Menambahkan pengujian di frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi bahwa callback onSubmitted dipanggil dengan data permohonan yang dikembalikan oleh API, baik yang menghasilkan status SUBMITTED maupun PENDING_INFO.

**Alasan:** Sesuai keputusan analis C3 [test.ui], memastikan komponen form pengajuan cuti berinteraksi dengan API dan mengembalikan permohonan baru ke parent workspace.

```tsx
it("submits urgent leave request and triggers onSubmitted callback", async () => {
  const urgentReq = { id: "r2", status: "PENDING_INFO" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(urgentReq);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-11", "2026-11-12", "Darurat");

  expect(submit).toHaveBeenCalledWith("e-rina", { startDate: "2026-11-11", endDate: "2026-11-12", reason: "Darurat" });
  expect(onSubmitted).toHaveBeenCalledWith(urgentReq);
});
```

**Kriteria penerimaan:**

- Pengujian frontend LeaveRequestForm memverifikasi pemanggilan submitLeaveRequest dan callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S22. Tambah unit test service ProvideUrgentReason beserta validasi batas karakter dan aktor

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S14

Menambahkan TestProvideUrgentReason pada backend/internal/leave/application/service_test.go untuk menguji: (1) pengisian alasan cuti mendadak oleh aktor pemohon berhasil mencatat trace LV-023, (2) penolakan bila alasan kosong (domain.ErrUrgentReasonRequired), (3) penolakan bila alasan melebihi 300 karakter (domain.ErrUrgentReasonTooLong), dan (4) penolakan jika pemanggil bukan pemohon atau status bukan PENDING_INFO (domain.ErrConflict).

**Alasan:** Sesuai aturan diagram C4 'Alasan mendadak wajib diisi, paling banyak 300 karakter' dan checklist test.flow.

```go
func TestProvideUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendadak"}
	req, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Alasan kosong
	if err := svc.ProvideUrgentReason(context.Background(), "e-rina", req.ID, "   "); !errors.Is(err, domain.ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}

	// Alasan > 300 karakter
	longReason := strings.Repeat("a", 301)
	if err := svc.ProvideUrgentReason(context.Background(), "e-rina", req.ID, longReason); !errors.Is(err, domain.ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}

	// Sukses
	if err := svc.ProvideUrgentReason(context.Background(), "e-rina", req.ID, "Alasan valid"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian menolak alasan kosong dan alasan lebih dari 300 karakter dengan error domain yang tepat.
- Pengujian sukses mencatat alasan mendadak dan trace LV-023.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S23. Tambah integration test endpoint POST /api/v1/leave-requests/{id}/urgent-reason

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S14

Menambahkan pengujian HTTP untuk endpoint alasan mendadak pada handler_test.go: request sukses mengembalikan HTTP 200, alasan kosong atau > 300 karakter mengembalikan HTTP 422 dengan kode INVALID_URGENT_REASON atau URGENT_REASON_TOO_LONG.

**Alasan:** Sesuai keputusan analis C4 untuk menguji HTTP handler dan respons error mapping.

```go
func TestProvideUrgentReasonEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgent := `{"startDate":"2026-11-12","endDate":"2026-11-13","reason":"Mendadak"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgent)
	id := body["data"].(map[string]any)["id"].(string)

	// Sukses
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Keluarga sakit"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}

	// Kosong
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("want 422 INVALID_URGENT_REASON, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason menghasilkan 200 OK untuk payload valid.
- Mengembalikan 422 Unprocessable Entity saat alasan kosong atau melebihi batas panjang.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Buat component test untuk UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 97%

Bergantung pada: S14

Membuat file pengujian unit baru frontend/features/leave/urgent-reason-form.test.tsx menggunakan Vitest dan React Testing Library. Menguji rendering input alasan, validasi wajib diisi, pencegahan submit saat kosong, dan pemanggilan submitUrgentReason saat form diisi secara valid.

**Alasan:** Sesuai checklist test.ui untuk C4, menguji tampilan komponen UI dan data yang dikirimkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the urgent reason", async () => {
    const spy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Alasan Cuti Mendadak/i), "Keluarga sakit mendadak");
    await user.click(screen.getByRole("button", { name: /Simpan Alasan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit mendadak");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- UrgentReasonForm berhasil dirender dengan textarea dan tombol submit.
- submitUrgentReason dipanggil dengan argumen actorId, requestId, dan teks alasan yang sesuai.
- Callback onSuccess dipanggil setelah request berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S25. Tambah unit test service AssignBackup untuk penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S14

Menambahkan TestAssignBackup pada backend/internal/leave/application/service_test.go untuk menguji: (1) penunjukan rekan cadangan berhasil dan mencatat trace LV-024, (2) penolakan bila aktor menunjuk dirinya sendiri (domain.ErrBackupCannotBeRequester), dan (3) penolakan bila ID rekan cadangan tidak ditemukan di daftar karyawan.

**Alasan:** Sesuai aturan diagram C5 'Rekan cadangan adalah karyawan lain, bukan pemohon' dan checklist test.flow.

```go
func TestAssignBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendadak"}
	req, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Menunjuk diri sendiri -> ditolak
	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-rina"); !errors.Is(err, domain.ErrBackupCannotBeRequester) {
		t.Fatalf("want ErrBackupCannotBeRequester, got %v", err)
	}

	// Menunjuk rekan lain (e-dimas) -> berhasil
	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-dimas"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignBackup menolak penunjukan diri sendiri dengan domain.ErrBackupCannotBeRequester.
- AssignBackup berhasil jika rekan cadangan adalah karyawan lain dan mencatat trace LV-024.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S26. Tambah integration test endpoint POST /api/v1/leave-requests/{id}/backup

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S14

Menambahkan pengujian endpoint HTTP penunjukan rekan cadangan di handler_test.go: request sukses mengembalikan HTTP 200, dan pemilihan pemohon sendiri sebagai backup mengembalikan HTTP 422 dengan kode INVALID_BACKUP_EMPLOYEE.

**Alasan:** Sesuai keputusan analis C5 untuk menguji layer adapter HTTP dan mapping error domain ke HTTP response.

```go
func TestAssignBackupHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgent := `{"startDate":"2026-11-12","endDate":"2026-11-13","reason":"Mendadak"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgent)
	id := body["data"].(map[string]any)["id"].(string)

	// Sukses tunjuk e-dimas
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}

	// Error tunjuk diri sendiri
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP_EMPLOYEE" {
		t.Fatalf("want 422 INVALID_BACKUP_EMPLOYEE, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/backup mengembalikan status 200 saat rekan cadangan valid.
- Mengembalikan status 422 dengan kode INVALID_BACKUP_EMPLOYEE saat rekan cadangan adalah pemohon sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S27. Buat component test untuk LeaveBackupAssignmentForm

**CREATE** `frontend/features/leave/leave-backup-assignment-form.test.tsx` · disimpulkan · 97%

Bergantung pada: S14

Membuat file test baru frontend/features/leave/leave-backup-assignment-form.test.tsx. Menguji form pemilihan rekan cadangan: memastikan opsi dropdown memfilter pemohon (actorId tidak muncul di list opsi), dapat memilih rekan cadangan lain, dan mengeksekusi assignBackupEmployee saat form disubmit.

**Alasan:** Sesuai checklist test.ui untuk C5, memverifikasi perilaku UI penunjukan rekan cadangan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupAssignmentForm } from "./leave-backup-assignment-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupAssignmentForm", () => {
  it("excludes the requester and submits the chosen backup employee", async () => {
    const spy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    render(<LeaveBackupAssignmentForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Tunjuk Rekan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan tidak memuat nama pemohon (actorId).
- Pemanggilan assignBackupEmployee dilakukan dengan id rekan yang dipilih dan memicu callback onSuccess.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan dipilih secara manual oleh pengguna melalui layar UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Cabang 'Mendadak' ditentukan oleh sistem melalui perhitungan data tanggal pengajuan dan tanggal mulai, bukan melalui parameter keputusan yang dikirimkan oleh klien ke API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan selisih tanggal pengajuan dan tanggal mulai, bukan merupakan input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan 'Tidak' ditentukan oleh sistem berdasarkan tanggal cuti yang dikirim pada payload pengajuan yang sudah ada, tanpa perlu parameter/nilai enum keputusan baru pada payload API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4, S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S21)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S20)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S25, S26)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S27)

## Asumsi

- Perhitungan selisih 3 hari untuk cuti mendadak dihitung dari tanggal kalender pengajuan (created_at/now) terhadap tanggal mulai cuti (start_date).
- Perhitungan selisih hari untuk menentukan cuti mendadak (< 3 hari) dihitung berdasarkan perbandingan tanggal kalender (DateOnly) antara tanggal pengajuan dan tanggal mulai cuti.
- Perhitungan selisih 3 hari untuk menentukan cuti mendadak dihitung dari tanggal pengajuan (s.Now()) hingga startDate.
- Status Menunggu pada alur peninjauan Atasan hanya berlaku jika permohonan tidak mendadak atau jika semua cabang blok paralel pada permohonan mendadak sudah selesai.
- Pengisian alasan cuti mendadak dilakukan secara terpisah sebagai langkah user task tersendiri setelah pengajuan cuti terdeteksi sebagai cuti mendadak.
- Hanya pemohon cuti yang bersangkutan yang diizinkan untuk mengisi alasan cuti mendadak pada pengajuannya.
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil dari endpoint existing GET /api/v1/employees.
- Tugas LV-024 'Tunjuk rekan cadangan' dijalankan pada dokumen cuti mendadak yang sudah dibuat (berstatus menunggu kelengkapan mendadak).

## Risiko

- Apakah rekan cadangan harus berstatus aktif atau memiliki peran tertentu dalam tabel employees selain sekadar bukan pemohon?
- Apakah urutan pengisian antara 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' bebas dilakukan dalam urutan mana pun atau memiliki dependensi lebih lanjut?
- Apakah rekan cadangan harus memberikan konfirmasi/persetujuan kesediaan menjadi rekan cadangan sebelum pengajuan diteruskan ke atasan, ataukah penunjukan sepihak oleh pemohon sudah cukup sesuai alur BPMN?
- Bagaimana jika rekan cadangan yang dipilih sedang dalam periode cuti pada tanggal yang sama dengan pemohon?
- Bagaimana UI menangani skenario jika atasan langsung membuka halaman tinjau saat permintaan masih berstatus PENDING_INFO? (Saat ini peninjauan difilter hanya untuk SUBMITTED sehingga permintaan tertahan otomatis hingga kedua cabang selesai).
- Apakah permohonan cuti mendadak yang kelengkapannya (alasan mendadak atau rekan cadangan) belum diisi dalam jangka waktu tertentu dapat dibatalkan atau kedaluwarsa secara otomatis oleh sistem?
- Penanganan konkurensi saat pemohon mengisi alasan mendadak dan menunjuk rekan cadangan secara simultan harus dipastikan aman dalam transaksi database agar transisi status ke SUBMITTED tidak terlewat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveBackupEmployee`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-urgent-form`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentEvaluation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentLeaveBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUrgentLeaveParallelBlock`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestProvideUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestProvideUrgentReasonEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignBackup`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignBackupHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 118562 tokens · 140 s
