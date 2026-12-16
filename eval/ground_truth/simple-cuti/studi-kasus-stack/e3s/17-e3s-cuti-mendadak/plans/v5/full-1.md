# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:46 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak (< 3 hari sebelum tanggal mulai) menggunakan gateway XOR yang mengarah ke blok paralel untuk penulisan alasan mendadak dan penunjukan rekan cadangan. Rencana mencakup penambahan migrasi database, model domain, use case, endpoint API, komponen UI, serta pengujian end-to-end pada backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT pada layer state.guard belum tercakup dalam penugasan langkah mana pun. Walaupun evaluasi domain disebutkan dalam S4, guard eksplisit untuk transisi status atau outcome percabangan status mesin alur kerja belum ditandai secara formal dalam checklist implementasi state.
- **Belum ada langkahnya**: Guard for the new outcome (untuk: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).)
- **Perlu dikonfirmasi**: Apakah status pengajuan untuk cuti mendadak tetap SUBMITTED dengan atribut khusus (is_urgent), atau menggunakan status tunggu khusus (misal WAITING_DETAILS) sampai user task 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diselesaikan?
- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak dapat langsung diisi bersamaan pada form awal pengajuan jika tanggal mulai kurang dari 3 hari, ataukah harus selalu berupa langkah terpisah setelah pengajuan dibuat?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S15, S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S15 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S15, S16, S17, S18 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S14 | S16, S17, S19 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12, S13, S14 | S16, S17, S20 |

## Langkah per lapisan

### Database

#### S1. Tambah migrasi database skema cuti mendadak dan blok paralel

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL up bernomor 000003_emergency_leave.up.sql. Migrasi ini memperbarui check constraint `leave_requests_status_check` pada tabel `leave_requests` untuk mengizinkan status baru `AWAITING_EMERGENCY_DETAILS`. Tambahkan kolom `urgent_reason TEXT` (dibatasi 1 sampai 300 karakter via CHECK constraint) dan kolom `backup_employee_id TEXT REFERENCES employees(id)` dengan CHECK constraint bahwa `backup_employee_id <> employee_id`.

**Alasan:** Sesuai dengan keputusan analis dan catatan BPMN: alasan mendadak maksimal 300 karakter (C4), rekan cadangan adalah karyawan lain bukan pemohon (C5), dan status AWAITING_EMERGENCY_DETAILS untuk sinkronisasi blok paralel XOR-AND (C3).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_DETAILS', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT,
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_urgent_reason_len
    CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_backup_not_self
    CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom urgent_reason dan backup_employee_id terbentuk di tabel leave_requests
- Status 'AWAITING_EMERGENCY_DETAILS' dapat disimpan tanpa melanggar check constraint
- Constraint menolak pengisian urgent_reason > 300 karakter
- Constraint menolak backup_employee_id yang sama dengan employee_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Tambah rollback migrasi skema cuti mendadak

**CREATE** `backend/migrations/000003_emergency_leave.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL down bernomor 000003_emergency_leave.down.sql untuk mengembalikan perubahan skema: menghapus constraint `leave_requests_backup_not_self` dan `leave_requests_urgent_reason_len`, menghapus kolom `backup_employee_id` dan `urgent_reason`, serta mengembalikan constraint status `leave_requests_status_check` ke daftar nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga integritas rollback migrasi database skema PostgreSQL agar konsisten dengan migrasi versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_backup_not_self,
    DROP CONSTRAINT IF EXISTS leave_requests_urgent_reason_len,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error
- Tabel leave_requests kembali ke skema migrasi 000001/000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Postgres Store untuk menyimpan data cabang paralel dan guard sinkronisasi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Perbarui implementasi `Store` pada adapter postgres: (1) Perbarui method `Create` agar menyertakan kolom `urgent_reason` dan `backup_employee_id` serta status awal dari `req.Status`. (2) Implementasikan `SaveUrgentReason(ctx, id, actorID, reason)`: update `urgent_reason` dengan guard `WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'`, dan secara atomik perbarui status menjadi `'SUBMITTED'` jika `backup_employee_id IS NOT NULL`. Catat audit log pada `leave_events` dengan trace `LV-001-URGENT`. (3) Implementasikan `SaveBackupEmployee(ctx, id, actorID, backupID)`: update `backup_employee_id` dengan guard `WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'`, dan secara atomik perbarui status menjadi `'SUBMITTED'` jika `urgent_reason IS NOT NULL AND urgent_reason <> ''`. Catat audit log pada `leave_events` dengan trace `LV-001-BACKUP`. Jika query tidak menghasilkan baris terpengaruh (RowsAffected == 0), kembalikan `domain.ErrConflict`.

**Alasan:** Memastikan guard transisi status dan sinkronisasi blok paralel XOR-AND (R2): status hanya beralih ke SUBMITTED (siap direview) setelah kedua cabang selesai terisi (state.sync_all, state.transition, db.schema).

```go
func (s Store) SaveUrgentReason(ctx context.Context, id, actorID, reason string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var newStatus string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET urgent_reason = $2,
    status = CASE WHEN backup_employee_id IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'
RETURNING status`, id, reason).Scan(&newStatus)
		if errors.Is(err, pgx.ErrNoRows) {
			return domain.ErrConflict
		}
		if err != nil { return fmt.Errorf("save urgent reason: %w", err) }
		return event(ctx, tx, id, actorID, "LV-001-URGENT", domain.Status(newStatus), map[string]string{"urgentReason": reason})
	})
}

func (s Store) SaveBackupEmployee(ctx context.Context, id, actorID, backupID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var newStatus string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL AND urgent_reason <> '' THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'
RETURNING status`, id, backupID).Scan(&newStatus)
		if errors.Is(err, pgx.ErrNoRows) {
			return domain.ErrConflict
		}
		if err != nil { return fmt.Errorf("save backup employee: %w", err) }
		return event(ctx, tx, id, actorID, "LV-001-BACKUP", domain.Status(newStatus), map[string]string{"backupEmployeeId": backupID})
	})
}
```

**Kriteria penerimaan:**

- SaveUrgentReason berhasil mengupdate urgent_reason dan mencatat event dengan trace 'LV-001-URGENT'
- SaveBackupEmployee berhasil mengupdate backup_employee_id dan mencatat event dengan trace 'LV-001-BACKUP'
- Jika kedua cabang sudah terisi, status otomatis bertransisi menjadi 'SUBMITTED'
- Jika salah satu cabang belum terisi, status tetap 'AWAITING_EMERGENCY_DETAILS'
- Operasi ditolak dengan ErrConflict jika status dokumen bukan 'AWAITING_EMERGENCY_DETAILS'

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan evaluasi percabangan cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct LeaveRequest dengan field UrgentReason dan BackupEmployeeID. Tambahkan error domain ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf, dan ErrNotAwaitingEmergency. Perbarui fungsi NewRequest agar mengevaluasi IsMendadak(start, now): jika true, status awal diset menjadi StatusAwaitingEmergencyDetails; jika false, status tetap StatusSubmitted. Tambahkan method domain ValidateUrgentReason(reason string) error dan ValidateBackup(requesterID, backupID string) error.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5, sistem menentukan apakah pengajuan merupakan cuti mendadak (< 3 hari dari tanggal pengajuan). Jika mendadak, kasus masuk ke blok paralel menunggu alasan darurat dan rekan cadangan.

```go
var (
	ErrUrgentReasonRequired = errors.New("alasan mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan mendadak maksimal 300 karakter")
	ErrBackupRequired        = errors.New("rekan cadangan wajib dipilih")
	ErrBackupSelf            = errors.New("rekan cadangan tidak boleh diri sendiri")
	ErrNotAwaitingEmergency  = errors.New("permintaan tidak dalam status pengisian cuti mendadak")
)

type LeaveRequest struct {
	ID               string    `json:"id"`
	EmployeeID       string    `json:"employeeId"`
	EmployeeName     string    `json:"employeeName"`
	StartDate        time.Time `json:"startDate"`
	EndDate          time.Time `json:"endDate"`
	Days             int       `json:"days"`
	Reason           string    `json:"reason"`
	Status           Status    `json:"status"`
	UrgentReason     *string   `json:"urgentReason,omitempty"`
	BackupEmployeeID *string   `json:"backupEmployeeId,omitempty"`
	CreatedAt        time.Time `json:"createdAt"`
}

// Pada NewRequest:
status := StatusSubmitted
if IsMendadak(start, now) {
	status = StatusAwaitingEmergencyDetails
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusAwaitingEmergencyDetails bila start date kurang dari 3 hari dari now
- NewRequest menghasilkan status StatusSubmitted bila start date 3 hari atau lebih dari now
- Validasi menolak alasan mendadak kosong atau lebih dari 300 karakter
- Validasi menolak rekan cadangan yang sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui interface Store dan Service untuk mendukung cabang paralel cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store pada package application dengan method SaveUrgentReason(ctx context.Context, id, actorID, reason string) error dan SaveBackupEmployee(ctx context.Context, id, actorID, backupID string) error. Pada Service, tambahkan method SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error dan AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) error. Pastikan verifikasi bahwa pemohon hanya dapat mengisi permintaannya sendiri dan status permintaan adalah AWAITING_EMERGENCY_DETAILS. Pada Review, pastikan permintaan yang berstatus AWAITING_EMERGENCY_DETAILS ditolak untuk ditinjau.

**Alasan:** Mendukung eksekusi masing-masing cabang paralel secara independen serta menjaga sinkronisasi status hingga kedua cabang lengkap sebelum permintaan dapat ditinjau oleh atasan.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveUrgentReason(ctx context.Context, id, actorID, reason string) error
	SaveBackupEmployee(ctx context.Context, id, actorID, backupID string) error
}

func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingEmergencyDetails { return domain.ErrNotAwaitingEmergency }
	reason = strings.TrimSpace(reason)
	if reason == "" { return domain.ErrUrgentReasonRequired }
	if len([]rune(reason)) > 300 { return domain.ErrUrgentReasonTooLong }
	return s.Store.SaveUrgentReason(ctx, requestID, actorID, reason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingEmergencyDetails { return domain.ErrNotAwaitingEmergency }
	if backupID == actorID { return domain.ErrBackupSelf }
	if _, err := s.Store.Employee(ctx, backupID); err != nil { return err }
	return s.Store.SaveBackupEmployee(ctx, requestID, actorID, backupID)
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason berhasil jika actorID sesuai pemohon dan status permintaan AWAITING_EMERGENCY_DETAILS
- SubmitUrgentReason gagal dengan ErrUrgentReasonRequired jika alasan kosong atau ErrUrgentReasonTooLong jika > 300 karakter
- AssignBackup gagal dengan ErrBackupSelf jika backupID sama dengan actorID
- Review mengembalikan error jika pengajuan masih dalam status AWAITING_EMERGENCY_DETAILS

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambah endpoint HTTP untuk pengisian alasan cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Daftarkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup pada mux Handler.Register. Tambahkan method submitUrgentReason dan assignBackup. Tambahkan pemetaan domain error baru pada daftar slice failures: ErrUrgentReasonRequired dan ErrUrgentReasonTooLong ke 422 UNPROCESSABLE_ENTITY / BAD_REQUEST, ErrBackupSelf ke 422 BACKUP_SELF, serta ErrNotAwaitingEmergency ke 409 CONFLICT.

**Alasan:** Menyediakan akses HTTP bagi klien untuk menyelesaikan masing-masing cabang dari blok paralel cuti mendadak sesuai spesifikasi API.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type urgentReasonInput struct { UrgentReason string `json:"urgentReason"` }
type backupInput struct { BackupEmployeeID string `json:"backupEmployeeId"` }

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in urgentReasonInput
	if !decode(w, r, &in) { return }
	if err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.UrgentReason); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Alasan mendadak berhasil disimpan"})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in backupInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Rekan cadangan berhasil ditunjuk"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason memanggil SubmitUrgentReason dan mengembalikan HTTP 200 jika berhasil
- POST /api/v1/leave-requests/{id}/backup memanggil AssignBackup dan mengembalikan HTTP 200 jika berhasil
- Penunjukan diri sendiri sebagai rekan cadangan mengembalikan HTTP 422 dengan kode error yang sesuai
- Pengisian cabang pada permintaan yang bukan status AWAITING_EMERGENCY_DETAILS mengembalikan HTTP 409 Conflict

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui client API frontend untuk mendukung endpoint blok paralel cuti mendadak

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Perbarui type LeaveRequest dengan field opsional urgentReason?: string dan backupEmployeeId?: string. Tambahkan fungsi submitUrgentReason(actorId: string, id: string, urgentReason: string): Promise<void> dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void>.

**Alasan:** Menghubungkan layar frontend antarmuka pengguna dengan endpoint HTTP backend baru untuk melengkapi cabang alasan mendadak dan penunjukan rekan cadangan.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "AWAITING_EMERGENCY_DETAILS" | "APPROVED" | "REJECTED";
  urgentReason?: string;
  backupEmployeeId?: string;
  createdAt: string;
}

/** Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, urgentReason: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ urgentReason }),
  });
}

/** Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitUrgentReason mengirimkan POST ke /api/v1/leave-requests/{id}/urgent-reason dengan payload { urgentReason }
- Fungsi assignBackupEmployee mengirimkan POST ke /api/v1/leave-requests/{id}/backup dengan payload { backupEmployeeId }
- Tipe LeaveRequest mencakup status baru AWAITING_EMERGENCY_DETAILS serta properti urgentReason dan backupEmployeeId

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tampilkan indikator progres paralel dan form kelengkapan cuti mendadak

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` untuk mendeteksi pengajuan milik pemohon (`r.employeeId === actorId`) yang berstatus `'AWAITING_EMERGENCY_DETAILS'`. Tampilkan kartu status progres paralel yang memperlihatkan cabang mana yang sudah selesai dan mana yang masih tertunda (`urgentReason` dan `backupEmployeeId`). Jika cabang belum lengkap, tampilkan komponen `UrgentReasonForm` dan/atau `LeaveBackupForm` agar pemohon dapat melengkapinya.

**Alasan:** Menjawab C3 (ui.progress) pada blok paralel XOR-AND stack di mana pengguna perlu melihat progres dari dua cabang paralel (alasan mendadak & rekan cadangan) dan dapat menyelesaikannya secara terpisah.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupForm } from "./leave-backup-form";

// Di dalam return LeaveWorkspace (di kolom atau baris sebelum/sesudah form utama):
const pendingEmergencyRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_DETAILS"
);

{pendingEmergencyRequests.length > 0 && (
  <section className="leave-card leave-emergency-card" aria-label="Kelengkapan Cuti Mendadak">
    <h2>Kelengkapan Cuti Mendadak</h2>
    <p className="leave-muted">Pengajuan cuti mendadak memerlukan kelengkapan berikut sebelum dapat ditinjau:</p>
    <ul className="leave-emergency-list">
      {pendingEmergencyRequests.map((req) => (
        <li key={req.id} className="leave-emergency-item">
          <p><strong>Periode:</strong> {formatRange(req.startDate, req.endDate)} ({req.days} hari)</p>
          <div className="leave-emergency-branches">
            <div className="leave-branch-item">
              <span>Alasan Mendadak: {req.urgentReason ? "✓ Selesai" : "⏳ Menunggu diisi"}</span>
              {!req.urgentReason && (
                <UrgentReasonForm actorId={actorId} requestId={req.id} onSuccess={reload} />
              )}
            </div>
            <div className="leave-branch-item">
              <span>Rekan Cadangan: {req.backupEmployeeId ? "✓ Ditunjuk" : "⏳ Menunggu dipilih"}</span>
              {!req.backupEmployeeId && (
                <LeaveBackupForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
              )}
            </div>
          </div>
        </li>
      ))}
    </ul>
  </section>
)}
```

**Kriteria penerimaan:**

- Pengajuan cuti berstatus AWAITING_EMERGENCY_DETAILS menampilkan progres cabang alasan dan rekan cadangan
- Form alasan hanya muncul jika urgentReason belum terisi
- Form rekan cadangan hanya muncul jika backupEmployeeId belum terisi
- Setelah kedua cabang tersimpan, status terupdate (SUBMITTED) dan card kelengkapan mendadak hilang setelah reload

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S9. Pastikan atasan hanya meninjau pengajuan yang sudah berstatus SUBMITTED

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Pastikan filter daftar review atasan pada `LeaveReviewPanel` tetap hanya mengambil pengajuan dengan `status === 'SUBMITTED'` (tidak menyertakan `AWAITING_EMERGENCY_DETAILS`). Selain itu, jika pengajuan memiliki `urgentReason` atau `backupEmployeeId`, tampilkan detail tersebut pada kartu tinjauan agar atasan dapat melihat alasan mendadak dan rekan cadangan yang ditunjuk sebelum memberi keputusan.

**Alasan:** Sesuai alur BPMN, 'Tinjau permintaan cuti' hanya boleh dimulai setelah seluruh cabang paralel selesai (merging gateway R2 selesai dan status menjadi SUBMITTED) atau bila tidak mendadak (R3). Data alasan mendadak dan rekan cadangan harus terlihat oleh atasan saat mereview.

```tsx
// Di dalam komponen ReviewItem pada frontend/features/leave/leave-review-panel.tsx:
<p>{request.reason}</p>
{request.urgentReason && (
  <p className="leave-review__urgent">
    <strong>Alasan Mendadak:</strong> {request.urgentReason}
  </p>
)}
{request.backupEmployeeId && (
  <p className="leave-review__backup">
    <strong>Rekan Cadangan:</strong> ID {request.backupEmployeeId}
  </p>
)}
```

**Kriteria penerimaan:**

- Pengajuan dengan status AWAITING_EMERGENCY_DETAILS tidak muncul di panel review atasan
- Pengajuan berstatus SUBMITTED menampilkan alasan mendadak dan rekan cadangan jika data tersebut ada

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Perbarui pemetaan label status untuk AWAITING_EMERGENCY_DETAILS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Tambahkan entri untuk status 'AWAITING_EMERGENCY_DETAILS' pada objek `STATUS_LABEL` dengan teks representasi berbahasa Indonesia (misal 'Perlu Kelengkapan Mendadak'). Status ini menandakan pengajuan cuti mendadak yang masih memerlukan pengisian alasan mendadak dan/atau penunjukan rekan cadangan.

**Alasan:** Sesuai keputusan arsitektur dan checklist ui.status_label pada C4, status enum baru yang ditambahkan di database dan backend perlu memiliki label deskriptif di frontend agar tabel dan komponen daftar dapat merendernya dengan baik tanpa runtime error.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_EMERGENCY_DETAILS: "Perlu Kelengkapan Mendadak",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_DETAILS'] menghasilkan string 'Perlu Kelengkapan Mendadak'
- TypeScript tidak memberikan error type mismatch saat mengakses STATUS_LABEL dengan status AWAITING_EMERGENCY_DETAILS

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `UrgentReasonForm` yang menerima props `actorId`, `requestId`, dan callback `onSuccess`. Komponen menyediakan textarea untuk memasukkan alasan mendadak dengan validasi frontend: wajib diisi dan maksimal 300 karakter. Saat dikirimkan, panggil `submitUrgentReason(actorId, requestId, reason)` dari `@/lib/api`. Tampilkan pesan error jika submisi gagal.

**Alasan:** Menjawab perubahan C4 (aktivitas baru 'Tulis alasan cuti mendadak'). Catatan diagram mewajibkan alasan mendadak diisi dan paling banyak 300 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason, APIError } from "@/lib/api";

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
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan mendadak paling banyak 300 karakter.");
      return;
    }
    setSending(true);
    try {
      await submitUrgentReason(actorId, requestId, trimmed);
      setReason("");
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan mendadak.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-urgent-subform" onSubmit={submit}>
      <label htmlFor={`urgent-reason-${requestId}`}>
        Alasan Cuti Mendadak (maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={2}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Tuliskan alasan mengapa cuti ini mendadak..."
        required
      />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>
        {sending ? "Menyimpan..." : "Simpan Alasan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak submisi jika textarea kosong atau hanya spasi
- Form membatasi teks tidak melebihi 300 karakter
- Memanggil API `submitUrgentReason` dengan parameter actorId, requestId, dan alasan yang benar
- Memanggil `onSuccess` setelah API berhasil merespons

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen `LeaveBackupForm` yang menerima props `actorId`, `requestId`, `employees`, dan callback `onSuccess`. Komponen merender dropdown karyawan yang menyaring pemohon (`actorId`), sehingga pemohon tidak dapat memilih dirinya sendiri sebagai rekan cadangan. Memanggil fungsi client `assignBackupEmployee(actorId, requestId, backupId)` saat formulir dikirimkan.

**Alasan:** Menjawab perubahan C5 (aktivitas baru 'Tunjuk rekan cadangan'). Diagram dan aturan bisnis mewajibkan rekan cadangan adalah karyawan lain dan bukan pemohon.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupEmployee, APIError, type Employee } from "@/lib/api";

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

  const candidateList = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    if (backupId === actorId) {
      setError("Rekan cadangan tidak boleh diri sendiri.");
      return;
    }
    setSending(true);
    try {
      await assignBackupEmployee(actorId, requestId, backupId);
      setBackupId("");
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-urgent-subform" onSubmit={submit}>
      <label htmlFor={`backup-select-${requestId}`}>Tunjuk Rekan Cadangan</label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {candidateList.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name}
          </option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>
        {sending ? "Menyimpan..." : "Tunjuk Rekan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown tidak memuat karyawan yang sedang login (`actorId`)
- Form memvalidasi bahwa pilihan rekan cadangan telah dipilih sebelum kirim
- Memanggil API `assignBackupEmployee` dengan payload `backupEmployeeId` yang valid
- Memanggil callback `onSuccess` saat penyimpanan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tampilkan rekan cadangan dan detail cuti mendadak di tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui komponen `LeaveList` untuk menambahkan kolom atau keterangan rekan cadangan dan status mendadak pada baris pengajuan cuti. Jika pengajuan berstatus 'AWAITING_EMERGENCY_DETAILS', tampilkan badge status yang sesuai menggunakan `STATUS_LABEL` serta tandai kolom catatan/keterangan bila rekan cadangan atau alasan mendadak sudah/belum dilengkapi.

**Alasan:** Menjawab C5 checklist ui.status_label: menampilkan data rekan cadangan dan status proses pada daftar 'Permintaan saya' dan tabel pengajuan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Rekan Cadangan</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>{r.backupEmployeeId || "—"}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status] ?? r.status}
        </span>
      </td>
      <td className="leave-muted">{r.urgentReason ? `[Mendadak] ${r.reviewNote || ""}` : (r.reviewNote || "—")}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel memiliki kolom Rekan Cadangan dan merender r.backupEmployeeId atau strip bila kosong
- Badge status menampilkan label 'Perlu Kelengkapan Mendadak' bila status adalah AWAITING_EMERGENCY_DETAILS
- Keterangan mendadak terlihat pada daftar

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan gaya styling untuk formulir dan indikator progres cuti mendadak

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13

Tambahkan aturan CSS pada `frontend/features/leave/leave.css` untuk kelas `.leave-urgent-subform`, `.leave-emergency-card`, `.leave-emergency-branches`, `.leave-branch-item`, serta status badge `.leave-status--awaiting_emergency_details`. Gunakan token warna yang sudah ada seperti `--color-pending`, `--color-pending-bg`, `--radius`, dan `--space`.

**Alasan:** Menjawab checklist style.screen pada C4 dan C5 agar komponen form dan kartu progres baru tampil selaras dengan desain aplikasi dan token tema yang sudah ada.

```css
.leave-emergency-card {
  margin-top: var(--space);
  border-left: 4px solid var(--color-pending);
}

.leave-emergency-list {
  list-style: none;
  padding: 0;
  margin: var(--space) 0 0;
  display: grid;
  gap: var(--space);
}

.leave-emergency-branches {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--space);
  margin-top: 8px;
}

.leave-branch-item {
  background: var(--color-pending-bg);
  padding: 12px;
  border-radius: var(--radius);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-urgent-subform {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-status--awaiting_emergency_details {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas `.leave-status--awaiting_emergency_details` menerapkan warna latar `--color-pending-bg` dan teks `--color-pending`
- Tata letak `.leave-emergency-branches` dan `.leave-branch-item` tertata rapi dan responsif
- Elemen formulir menggunakan font dan radius bawaan tema

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Tambah unit test domain untuk evaluasi percabangan cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8, S9

Menambahkan pengujian TestNewRequestMendadakBranch pada `backend/internal/leave/domain/leave_request_test.go` untuk memvalidasi: (1) evaluasi gateway cuti mendadak saat selisih hari kalender antara tanggal mulai dan tanggal pengajuan kurang dari 3 hari menghasilkan status `StatusAwaitingEmergencyDetails`, (2) evaluasi saat selisih hari 3 hari atau lebih menghasilkan status `StatusSubmitted` (cabang tidak mendadak), dan (3) fungsi helper `IsMendadak` berjalan sesuai batas hari.

**Alasan:** Sesuai keputusan BPMN GW-LV-MENDADAK (C1, C2) dan checklist test.branches, cabang mendadak (< 3 hari) dan cabang normal (>= 3 hari) harus terverifikasi pada level domain.

```go
func TestNewRequestMendadakBranch(t *testing.T) {
	submissionTime := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	// Cuti mendadak: start 2026-11-12 (< 3 hari kalender dari 2026-11-10)
	urgentReq, err := NewRequest(rina, time.Date(2026, 11, 12, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 13, 0, 0, 0, 0, time.UTC), "Darurat", submissionTime)
	if err != nil || urgentReq.Status != StatusAwaitingEmergencyDetails {
		t.Fatalf("want StatusAwaitingEmergencyDetails, got err=%v status=%v", err, urgentReq.Status)
	}

	// Cuti tidak mendadak: start 2026-11-13 (>= 3 hari kalender)
	normalReq, err := NewRequest(rina, time.Date(2026, 11, 13, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC), "Normal", submissionTime)
	if err != nil || normalReq.Status != StatusSubmitted {
		t.Fatalf("want StatusSubmitted, got err=%v status=%v", err, normalReq.Status)
	}
}
```

**Kriteria penerimaan:**

- `TestNewRequestMendadakBranch` berhasil pass.
- Pengajuan < 3 hari menghasilkan status `StatusAwaitingEmergencyDetails`.
- Pengajuan >= 3 hari menghasilkan status `StatusSubmitted`.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S16. Tambah unit test service untuk alur cuti mendadak dan blok paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S14

Menambahkan pengujian alur lengkap pada `backend/internal/leave/application/service_test.go`: (1) pengajuan cuti < 3 hari tersimpan dengan status `StatusAwaitingEmergencyDetails`, (2) review cuti ditolak jika status masih `StatusAwaitingEmergencyDetails`, (3) pengisian alasan mendadak diverifikasi (panjang teks <= 300, tidak kosong, actor harus pemohon), (4) penunjukan rekan cadangan diverifikasi (tidak boleh diri sendiri, rekan harus valid), dan (5) ketika salah satu cabang selesai status tetap `AWAITING_EMERGENCY_DETAILS`, namun setelah kedua cabang selesai status berpindah menjadi `SUBMITTED` dan dapat ditinjau oleh atasan.

**Alasan:** Memenuhi checklist test.branches dan test.flow untuk XOR-AND stack (C1, C3, C4, C5), menguji sinkronisasi merge blok paralel ketika satu cabang selesai vs seluruh cabang selesai.

```go
func TestSubmitMendadakFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	in := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"}
	req, err := svc.Submit(ctx, "e-rina", in)
	if err != nil || req.Status != domain.StatusAwaitingEmergencyDetails {
		t.Fatalf("submit: %v %+v", err, req)
	}

	if _, err := svc.Review(ctx, "e-budi", req.ID, domain.DecisionApprove, ""); err == nil {
		t.Fatal("want error reviewing uncompleted emergency request, got nil")
	}

	if err := svc.SubmitUrgentReason(ctx, "e-dimas", req.ID, "Alasan"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for wrong actor, got %v", err)
	}
	if err := svc.AssignBackup(ctx, "e-rina", req.ID, "e-rina"); !errors.Is(err, domain.ErrBackupSelf) {
		t.Fatalf("want ErrBackupSelf, got %v", err)
	}

	_ = svc.SubmitUrgentReason(ctx, "e-rina", req.ID, "Keluarga darurat")
	_ = svc.AssignBackup(ctx, "e-rina", req.ID, "e-dimas")
}
```

**Kriteria penerimaan:**

- Tes memverifikasi `SubmitUrgentReason` dan `AssignBackup` menolak akses jika aktor bukan pemilik pengajuan.
- Tes memverifikasi penunjukan rekan cadangan menolak `ErrBackupSelf` saat memilih diri sendiri.
- Tes memverifikasi `Review` ditolak sebelum kedua cabang paralel diselesaikan.
- `go test ./backend/internal/leave/application/...` lolos tanpa kegagalan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S17. Sesuaikan tes integrasi existing dan uji endpoint HTTP cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S14

Perbarui `TestSubmitThenApprove` pada `backend/internal/leave/adapter/http/handler_test.go` agar menggunakan tanggal pengajuan non-mendadak (>= 3 hari) sehingga jalur langsung ke peninjauan tetap valid. Tambahkan `TestEmergencyEndpoints` untuk menguji POST `/api/v1/leave-requests/{id}/urgent-reason` dan POST `/api/v1/leave-requests/{id}/backup`: pengujian respon 200 saat valid, 422 saat aturan bisnis dilanggar (rekan cadangan diri sendiri atau alasan kosong), dan 403 saat diakses bukan oleh pemohon.

**Alasan:** Sesuai checklist test.existing dan test.flow, integrasi existing harus diperbaiki terhadap percabangan baru, dan endpoint REST baru harus diuji perilakunya.

```go
func TestEmergencyEndpoints(t *testing.T) {
	h := server(leavetest.NewStore())
	urgentIn := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentIn)
	if code != http.StatusCreated {
		t.Fatalf("create urgent: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"urgentReason":"Keluarga sakit"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- `TestSubmitThenApprove` berjalan sukses dengan tanggal >= 3 hari.
- Endpoint `/urgent-reason` mengembalikan 200 OK untuk input valid dan 422 untuk input kosong atau > 300 karakter.
- Endpoint `/backup` mengembalikan 422 jika backupEmployeeId sama dengan actor.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S18. Buat test komponen UI LeaveWorkspace untuk integrasi blok paralel cuti mendadak

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · `LeaveWorkspaceEmergencyStackTest` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8, S9

Menulis pengujian unit dan integrasi UI pada `frontend/features/leave/leave-workspace.test.tsx` untuk memverifikasi tampilan dan interaksi layar utama (`LeaveWorkspace`) ketika terdapat pengajuan cuti mendadak: (1) bagian 'Kelengkapan Cuti Mendadak' hanya muncul untuk pengajuan berstatus `AWAITING_EMERGENCY_DETAILS`, (2) jika `urgentReason` belum terisi, form alasan mendadak tampil; jika sudah terisi, indikator status 'Selesai' tampil, (3) jika `backupEmployeeId` belum dipilih, form rekan cadangan tampil; jika sudah terpilih, indikator status 'Ditunjuk' tampil, dan (4) jika semua kelengkapan sudah selesai atau status bukan `AWAITING_EMERGENCY_DETAILS`, kartu kelengkapan tidak ditampilkan.

**Alasan:** Memenuhi checklist STACK_FORMED test.ui untuk menguji komponen layar utama (`LeaveWorkspace`) yang mengintegrasikan kedua cabang paralel dan menangani status masing-masing cabang.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

describe("LeaveWorkspace Emergency Stack", () => {
  it("shows emergency completion card when request is AWAITING_EMERGENCY_DETAILS", () => {
    const requests: api.LeaveRequest[] = [{
      id: "r-urg",
      employeeId: "e-rina",
      employeeName: "Rina",
      startDate: "2026-11-11T00:00:00Z",
      endDate: "2026-11-12T00:00:00Z",
      days: 2,
      reason: "Darurat",
      status: "AWAITING_EMERGENCY_DETAILS",
      createdAt: "2026-11-10T09:00:00Z",
    }];

    render(<LeaveWorkspace actorId="e-rina" employees={mockEmployees} initialRequests={requests} />);

    expect(screen.getByRole("region", { name: "Kelengkapan Cuti Mendadak" })).toBeInTheDocument();
    expect(screen.getByLabelText(/Alasan Cuti Mendadak/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Tunjuk Rekan Cadangan/i)).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Bagian 'Kelengkapan Cuti Mendadak' dirender saat ada pengajuan pemohon dengan status `AWAITING_EMERGENCY_DETAILS`.
- Form pengisian alasan dan penunjukan rekan cadangan tampil jika cabang belum lengkap.
- Form tidak muncul jika status pengajuan sudah `SUBMITTED`, `APPROVED`, atau `REJECTED`.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Buat unit test komponen UI UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 100%

Bergantung pada: S14

Menulis pengujian unit berbasis Vitest dan Testing Library pada `frontend/features/leave/urgent-reason-form.test.tsx`. Menguji: (1) pemanggilan submit ditolak dan error ditampilkan jika alasan kosong, (2) pembatasan input hingga 300 karakter, (3) pemanggilan fungsi API `submitUrgentReason` dengan parameter actorId, requestId, dan alasan yang di-trim, serta (4) pemanggilan callback `onSuccess` setelah pengiriman berhasil.

**Alasan:** Sesuai checklist test.ui untuk activity baru C4 ("Tulis alasan cuti mendadak").

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits trimmed reason and triggers onSuccess", async () => {
    const spy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    const input = screen.getByLabelText(/Alasan Cuti Mendadak/i);
    await userEvent.type(input, "Keluarga sakit mendadak");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Alasan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit mendadak");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form tidak memanggil API bila alasan kosong atau hanya spasi.
- API `submitUrgentReason` dipanggil dengan nilai teks yang benar.
- `onSuccess` terpanggil setelah response sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S20. Buat unit test komponen UI LeaveBackupForm

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · `LeaveBackupFormTest` · disimpulkan · 100%

Bergantung pada: S14

Menulis pengujian unit berbasis Vitest dan Testing Library pada `frontend/features/leave/leave-backup-form.test.tsx`. Menguji: (1) dropdown pemilihan rekan cadangan menyaring pemohon (`actorId`) sehingga pemohon tidak dapat memilih dirinya sendiri, (2) validasi submit tanpa memilih rekan menghasilkan pesan error, (3) pemanggilan fungsi API `assignBackupEmployee` dengan actorId, requestId, dan backupEmployeeId yang dipilih, serta (4) pemanggilan callback `onSuccess` saat berhasil.

**Alasan:** Sesuai checklist test.ui untuk activity baru C5 ("Tunjuk rekan cadangan").

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

afterEach(() => vi.restoreAllMocks());

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

describe("LeaveBackupForm", () => {
  it("filters out the requester and assigns selected backup", async () => {
    const spy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    render(<LeaveBackupForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSuccess={onSuccess} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText(/Tunjuk Rekan Cadangan/i), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Rekan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak mencantumkan nama dan ID pemohon (`actorId`).
- Pemanggilan `assignBackupEmployee` menerima argumen yang sesuai.
- `onSuccess` dieksekusi setelah penunjukan sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan perbandingan tanggal mulai dan tanggal pengajuan (< 3 hari), bukan dipilih secara manual oleh pengguna melalui form UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Cabang XOR ini tidak menerima input keputusan eksplisit dari klien API; backend mengevaluasi kondisi secara langsung berdasarkan start_date dan waktu pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' adalah jalur default/skip otomatis dari gateway eksklusif yang dievaluasi langsung oleh sistem berdasarkan tanggal mulai cuti dan tanggal pengajuan, sehingga tidak memerlukan guard state terpisah di luar logika domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan apakah cuti termasuk 'Mendadak' atau 'Tidak' dievaluasi secara otomatis oleh sistem dari tanggal pengajuan dan tanggal mulai, bukan melalui pilihan manual yang dipilih oleh pengguna di antarmuka UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Nilai keputusan 'Tidak' tidak dikirimkan sebagai payload endpoint keputusan terpisah oleh klien karena dievaluasi oleh sistem pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S20)

## Asumsi

- Perhitungan 3 hari dihitung secara kalender dari tanggal pengajuan (now) ke tanggal mulai cuti (start_date).
- Perhitungan selisih 3 hari untuk menentukan cuti mendadak dihitung dari tanggal mulai cuti dikurangi tanggal pengajuan (created_at).
- Jika pengajuan bukan cuti mendadak (>= 3 hari setelah tanggal pengajuan), alur langsung masuk ke status menunggu peninjauan atasan seperti semula.
- Perhitungan selisih hari mendadak menggunakan zona waktu lokal sistem saat waktu pengajuan dicatat.
- Pengisian alasan cuti mendadak dilakukan oleh karyawan pemohon segera setelah pengajuan terdeteksi mendadak atau pada saat berstatus menunggu pelengkapan data.
- Daftar karyawan untuk dipilih sebagai rekan cadangan dapat diambil melalui endpoint GET /api/v1/employees yang sudah tersedia.
- Data rekan cadangan disimpan pada baris permintaan cuti yang sama di tabel leave_requests melalui kolom backup_employee_id.

## Risiko

- Apakah pengisian alasan mendadak dan rekan cadangan harus dapat dibatalkan atau memiliki batas waktu kedaluwarsa jika karyawan pemohon tidak kunjung melengkapinya?
- Apakah rekan cadangan harus menyatakan persetujuannya (acceptance) sebelum pengajuan diteruskan ke manajer, atau cukup hanya ditunjuk oleh pemohon?
- Apakah penunjukan rekan cadangan memerlukan konfirmasi/persetujuan dari karyawan yang ditunjuk sebelum permohonan dapat ditinjau oleh atasan, atau cukup penunjukan sepihak oleh pemohon cuti?
- Apakah alasan cuti mendadak dan penunjukan rekan cadangan boleh diperbarui kembali selama permintaan masih berstatus AWAITING_EMERGENCY_DETAILS sebelum permintaan berpindah ke status SUBMITTED?
- Apakah nama karyawan rekan cadangan perlu di-resolve langsung dari list employees di UI agar tidak hanya menampilkan employee ID pada tabel dan kartu peninjauan?
- Apakah atasan memerlukan indikasi visual khusus (misalnya badge 'Cuti Mendadak') di panel peninjauan cuti selain keterangan teks alasan mendadak?
- Apakah penunjukan rekan cadangan yang berstatus cuti pada rentang waktu yang sama perlu divalidasi dan ditolak oleh sistem, atau hanya sebatas bukan diri sendiri sesuai catatan diagram?
- Kondisi perlombaan (race condition) saat pengisian alasan cuti dan rekan cadangan dilakukan secara bersamaan dari dua tab atau request paralel perlu dipastikan terkunci secara atomik agar pembaruan status ke 'SUBMITTED' tidak terlewat.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/internal/leave/domain/cuti_mendadak.go`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-urgent-form`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestMendadakBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitMendadakFlow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestEmergencyEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 165099 tokens · 197 s
